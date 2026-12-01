"""Grupo 2 – Exterior: Portugal (InfoCursos), Canadá (StatCan), Austrália (CRICOS) e UNESCO (brasileiros no exterior)."""
from __future__ import annotations

import logging
import re
import zipfile
from collections import defaultdict

import pandas as pd

from .etl import _num, slugify

log = logging.getLogger("faculfora.intl")


# ======================================================================= Portugal – InfoCursos
def _ic_sheet(x, name):
    d = x.parse(name, header=None)
    hdr = next(i for i in range(15) if d.iloc[i].notna().sum() >= 6)
    d.columns = [str(c).strip() for c in d.iloc[hdr]]
    d = d.iloc[hdr + 1:]
    return d[d["CodigoCurso"].notna() & d["Estabelecimento"].notna()]


def load_infocursos(path, ano) -> dict:
    if not path:
        return {"cursos": [], "inst": [], "ano": None}
    x = pd.ExcelFile(path)
    key = ["CodigoEstabelecimento", "CodigoUnidadeOrganica", "CodigoCurso"]
    base = _ic_sheet(x, "Inscritos por Nacionalidade")
    base = base[base["Grau"].astype(str).str.match(r"^(Licenciatura|Mestrado ?Integrado)", case=False)]
    rows = {tuple(str(r[k]) for k in key): {
        "estab": str(r["Estabelecimento"]), "uo": str(r["UnidadeOrganica"]), "natureza": str(r["Natureza"]),
        "tipo": str(r["TipoEnsino"]), "curso": str(r["NomeCurso"]).strip(),
        "grau": "Mestrado integrado" if "ntegrado" in str(r["Grau"]) else "Licenciatura",
        "inscritos": _num(r["NumeroInscritos"])} for _, r in base.iterrows()}

    def merge(sheet, fields):
        try:
            d = _ic_sheet(x, sheet)
        except Exception as e:  # noqa: BLE001
            log.warning("InfoCursos %s: %s", sheet, e)
            return
        for _, r in d.iterrows():
            k = tuple(str(r[c]) for c in key)
            if k in rows:
                for dst, src in fields.items():
                    if src in r:
                        rows[k][dst] = _num(r[src])

    merge("Desemprego Registado", {"desemprego": "TaxaDesempregoRegistadoCurso", "diplomados": "NumeroDiplomadosCurso"})
    merge("Classificacoes Finais", {"nota_final": "NotaFinalMedia"})
    merge("Inscritos por Nacionalidade", {"estrangeiros": "NumeroEstrangeiros", "insc_nac": "NumeroInscritos"})
    merge("Percentil Entrada", {})
    merge("Taxa de Conclusao", {"conclusao": "PercentagemConclusaoTempoEsperado", "duracao": "DuracaoCurso"})
    allrows = list(rows.values())
    for r in allrows:
        r["pct_estr"] = (100 * r["estrangeiros"] / r["insc_nac"]) if r.get("estrangeiros") is not None and r.get("insc_nac") else None
        r["estab_slug"] = slugify(r["estab"])
    cursos = defaultdict(list)
    for r in allrows:
        cursos[slugify(r["curso"])].append(r)
    cur = []
    for sl, lst in cursos.items():
        if len(lst) < 2:
            continue
        des = [r["desemprego"] for r in lst if r.get("desemprego") is not None]
        lst.sort(key=lambda r: (r.get("desemprego") if r.get("desemprego") is not None else 99))
        cur.append({"slug": sl, "nome": lst[0]["curso"], "ofertas": lst, "n": len(lst),
                    "desemprego": sum(des) / len(des) if des else None,
                    "inscritos": sum(r["inscritos"] or 0 for r in lst)})
    cur.sort(key=lambda c: -c["inscritos"])
    inst = defaultdict(list)
    for r in allrows:
        inst[r["estab_slug"]].append(r)
    inst_l = [{"slug": k, "nome": v[0]["estab"], "natureza": v[0]["natureza"], "tipo": v[0]["tipo"],
               "cursos": sorted(v, key=lambda r: r["curso"]), "inscritos": sum(r["inscritos"] or 0 for r in v)}
              for k, v in inst.items()]
    inst_l.sort(key=lambda i: -i["inscritos"])
    log.info("InfoCursos %s: %d cursos, %d instituições", ano, len(cur), len(inst_l))
    return {"cursos": cur, "inst": inst_l, "ano": ano}


# ======================================================================= Canadá – StatCan 37-10-0005
CAMPOS_CA = {
    "Total, field of study": "Todas as áreas", "Education": "Educação",
    "Visual and performing arts, and communications technologies": "Artes visuais, cênicas e comunicação",
    "Humanities": "Humanidades", "Social and behavioural sciences, and legal studies": "Ciências sociais e estudos jurídicos",
    "Law": "Direito", "Business, management and public administration": "Administração e negócios",
    "Physical and life sciences and technologies": "Ciências físicas e biológicas",
    "Mathematics, computer and information sciences": "Matemática e computação", "Engineering": "Engenharia",
    "Architecture": "Arquitetura", "Agriculture, natural resources and conservation": "Agricultura e recursos naturais",
    "Medicine": "Medicina", "Other health, parks, recreation and fitness": "Outras áreas da saúde e esporte",
    "Dentistry": "Odontologia", "Nursing": "Enfermagem", "Pharmacy": "Farmácia", "Veterinary medicine": "Medicina veterinária",
    "Personal, protective and transportation services": "Serviços pessoais, segurança e transporte",
    "Optometry": "Optometria", "Other, field of study": "Outras áreas",
}
PROV_CA = {"Canada": "Canadá", "Newfoundland and Labrador": "Terra Nova e Labrador", "Prince Edward Island": "Ilha do Príncipe Eduardo",
           "Nova Scotia": "Nova Escócia", "New Brunswick": "Nova Brunswick", "Quebec": "Quebec", "Ontario": "Ontário",
           "Manitoba": "Manitoba", "Saskatchewan": "Saskatchewan", "Alberta": "Alberta", "British Columbia": "Colúmbia Britânica"}


def load_statcan(zpath) -> dict:
    if not zpath:
        return {}
    with zipfile.ZipFile(zpath) as z:
        name = next(n for n in z.namelist() if n.endswith(".csv") and "Meta" not in n)
        d = pd.read_csv(z.open(name))
    ano = sorted(d["REF_DATE"].unique())[-1]
    d = d[d["REF_DATE"] == ano]
    prov = []
    for geo, g in d.groupby("GEO"):
        if geo not in PROV_CA:
            continue
        campos = [{"campo": CAMPOS_CA.get(f, f), "valor": _num(v)} for f, v in zip(g["Field of study"], g["VALUE"])
                  if f != "Total, field of study" and _num(v)]
        tot = g[g["Field of study"] == "Total, field of study"]["VALUE"]
        prov.append({"geo": geo, "nome": PROV_CA[geo], "slug": slugify(PROV_CA[geo]), "total": _num(tot.iloc[0]) if len(tot) else None,
                     "campos": sorted(campos, key=lambda c: -c["valor"])})
    prov.sort(key=lambda p: (p["geo"] != "Canada", -(p["total"] or 0)))
    log.info("StatCan %s: %d províncias", ano, len(prov))
    return {"ano": ano, "prov": prov}


# ======================================================================= Austrália – CRICOS
CAMPOS_AU = {"01": "Ciências naturais e físicas", "02": "Tecnologia da informação", "03": "Engenharia e tecnologias",
             "04": "Arquitetura e construção", "05": "Agricultura e meio ambiente", "06": "Saúde", "07": "Educação",
             "08": "Gestão e comércio", "09": "Sociedade e cultura", "10": "Artes criativas",
             "11": "Alimentação, hotelaria e serviços", "12": "Programas mistos"}


def _money(s):
    s = str(s).replace("$", "").replace(",", "").strip()
    try:
        return float(s)
    except ValueError:
        return None


def load_cricos(files: dict) -> dict:
    if not files.get("courses"):
        return {}
    c = pd.read_csv(files["courses"], dtype=str)
    c = c[(c["Course Level"].str.contains("Bachelor", na=False)) & (c["Expired"].str.strip() != "Yes")]
    inst = pd.read_csv(files["institutions"], dtype=str) if files.get("institutions") else pd.DataFrame()
    loc = pd.read_csv(files["locations"], dtype=str) if files.get("locations") else pd.DataFrame()
    city = {}
    if len(loc):
        for code, g in loc.groupby("CRICOS Course Code"):
            city[code] = ", ".join(sorted({f"{a} ({b})" for a, b in zip(g["Location City"].fillna(""), g["Location State"].fillna(""))})[:3])
    unis = {}
    for _, r in c.iterrows():
        weeks = _num(r["Duration (Weeks)"]) or 0
        tuition = _money(r["Tuition Fee"])
        anual = tuition / (weeks / 52) if tuition and weeks >= 26 else None
        campo = str(r["Field of Education 1 Broad Field"])[:2]
        code = r["CRICOS Provider Code"]
        u = unis.setdefault(code, {"code": code, "nome": r["Institution Name"], "slug": slugify(r["Institution Name"]), "cursos": []})
        u["cursos"].append({"nome": r["Course Name"], "campo": CAMPOS_AU.get(campo, "Outros"),
                            "area": re.sub(r"^\d+\s*-\s*", "", str(r["Field of Education 1 Narrow Field"])),
                            "semanas": weeks, "anos": round(weeks / 52, 1) if weeks else None, "tuition": tuition,
                            "anual": anual, "total": _money(r["Estimated Total Course Cost"]), "local": city.get(r["CRICOS Course Code"], "")})
    if len(inst):
        for _, r in inst.iterrows():
            u = unis.get(r["CRICOS Provider Code"])
            if u:
                u.update({"tipo": r.get("Institution Type"), "site": r.get("Website"), "estado": r.get("Postal Address State")})
    lst = [u for u in unis.values() if len(u["cursos"]) >= 3]
    for u in lst:
        a = sorted(x["anual"] for x in u["cursos"] if x["anual"])
        u["mediana"] = a[len(a) // 2] if a else None
        u["cursos"].sort(key=lambda x: (x["campo"], x["nome"]))
    lst.sort(key=lambda u: -len(u["cursos"]))
    campos = defaultdict(list)
    for u in lst:
        for x in u["cursos"]:
            if x["anual"]:
                campos[x["campo"]].append(x["anual"])
    camp = [{"campo": k, "slug": slugify(k), "mediana": sorted(v)[len(v) // 2], "n": len(v)} for k, v in campos.items()]
    camp.sort(key=lambda x: -x["mediana"])
    log.info("CRICOS: %d instituições com bacharelado", len(lst))
    return {"unis": lst, "campos": camp}


# ======================================================================= UNESCO – brasileiros no exterior
PAISES_ISO = {"USA": "Estados Unidos", "PRT": "Portugal", "DEU": "Alemanha", "FRA": "França", "ESP": "Espanha",
              "ITA": "Itália", "GBR": "Reino Unido", "CAN": "Canadá", "AUS": "Austrália", "ARG": "Argentina",
              "CHL": "Chile", "URY": "Uruguai", "PRY": "Paraguai", "BOL": "Bolívia", "IRL": "Irlanda",
              "NLD": "Holanda", "BEL": "Bélgica", "CHE": "Suíça", "AUT": "Áustria", "SWE": "Suécia",
              "NOR": "Noruega", "DNK": "Dinamarca", "FIN": "Finlândia", "POL": "Polônia", "HUN": "Hungria",
              "CZE": "República Tcheca", "JPN": "Japão", "KOR": "Coreia do Sul", "CHN": "China", "NZL": "Nova Zelândia",
              "MEX": "México", "COL": "Colômbia", "PER": "Peru", "CUB": "Cuba", "RUS": "Rússia", "ISR": "Israel",
              "ARE": "Emirados Árabes", "TUR": "Turquia", "ZAF": "África do Sul", "GRC": "Grécia", "LUX": "Luxemburgo",
              "SVK": "Eslováquia", "SVN": "Eslovênia", "EST": "Estônia", "LTU": "Lituânia", "LVA": "Letônia",
              "ROU": "Romênia", "BGR": "Bulgária", "HRV": "Croácia", "CYP": "Chipre", "MLT": "Malta", "ISL": "Islândia",
              "IND": "Índia", "MYS": "Malásia", "SGP": "Singapura", "THA": "Tailândia", "SAU": "Arábia Saudita",
              "QAT": "Catar", "VEN": "Venezuela", "ECU": "Equador", "CRI": "Costa Rica", "PAN": "Panamá"}


def load_uis(records: list) -> dict:
    if not records:
        return {}
    best = {}
    for r in records:
        if r.get("value") is None:
            continue
        g = r["geoUnit"]
        if g not in best or r["year"] > best[g]["year"]:
            best[g] = r
    lst = [{"iso": g, "pais": PAISES_ISO.get(g, g), "n": int(r["value"]), "ano": r["year"]}
           for g, r in best.items() if r["value"] and r["value"] >= 20]
    lst.sort(key=lambda x: -x["n"])
    return {"paises": lst, "por_pais": {x["pais"]: x for x in lst}, "total": sum(x["n"] for x in lst)}
