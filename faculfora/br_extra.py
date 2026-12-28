"""Grupo 1 – Brasil: Sisu, CPC/IGC (Enade), ProUni, FIES, salários (Novo CAGED) e ENEM."""
from __future__ import annotations

import io
import logging
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import pandas as pd

from .etl import _num, slugify
from .taxonomy import BR_UFS

log = logging.getLogger("faculfora.br_extra")
ROOT = Path(__file__).resolve().parent.parent

# Carreiras: prefixo do slug do curso (rótulo Cine) -> (profissão, famílias CBO 2002)
CARREIRAS = {
    "medicina": ("Médico(a)", ["2251", "2252", "2253"]),
    "direito": ("Advogado(a)", ["2410"]),
    "enfermagem": ("Enfermeiro(a)", ["2235"]),
    "psicologia": ("Psicólogo(a)", ["2515"]),
    "administracao": ("Administrador(a)", ["2521"]),
    "ciencias-contabeis": ("Contador(a)", ["2522"]),
    "ciencia-da-computacao": ("Profissional de TI", ["2124", "2122", "2123"]),
    "sistemas-de-informacao": ("Profissional de TI", ["2124", "2122", "2123"]),
    "engenharia-de-software": ("Profissional de TI", ["2124", "2122", "2123"]),
    "analise-e-desenvolvimento-de-sistemas": ("Profissional de TI", ["2124", "2122", "2123"]),
    "engenharia-civil": ("Engenheiro(a) civil", ["2142"]),
    "engenharia-eletrica": ("Engenheiro(a) eletricista", ["2143"]),
    "engenharia-mecanica": ("Engenheiro(a) mecânico(a)", ["2144"]),
    "engenharia-quimica": ("Engenheiro(a) químico(a)", ["2145"]),
    "engenharia-de-producao": ("Engenheiro(a) de produção", ["2149"]),
    "arquitetura-e-urbanismo": ("Arquiteto(a)", ["2141"]),
    "odontologia": ("Dentista", ["2232"]),
    "farmacia": ("Farmacêutico(a)", ["2234"]),
    "fisioterapia": ("Fisioterapeuta", ["2236"]),
    "nutricao": ("Nutricionista", ["2237"]),
    "medicina-veterinaria": ("Médico(a) veterinário(a)", ["2233"]),
    "jornalismo": ("Jornalista", ["2611"]),
    "publicidade-e-propaganda": ("Publicitário(a)", ["2531"]),
    "marketing": ("Profissional de marketing", ["2531"]),
    "ciencias-economicas": ("Economista", ["2512"]),
    "economia": ("Economista", ["2512"]),
    "pedagogia": ("Professor(a) / pedagogo(a)", ["2311", "2312"]),
    "educacao-fisica": ("Profissional de educação física", ["2241"]),
    "biomedicina": ("Biomédico(a)", ["2212"]),
    "agronomia": ("Engenheiro(a) agrônomo(a)", ["2221"]),
    "servico-social": ("Assistente social", ["2516"]),
    "estatistica": ("Estatístico(a)", ["2112"]),
    "matematica": ("Matemático(a)", ["2111"]),
    "fisica": ("Físico(a)", ["2131"]),
    "quimica": ("Químico(a)", ["2132"]),
    "ciencias-biologicas": ("Biólogo(a)", ["2211"]),
    "fonoaudiologia": ("Fonoaudiólogo(a)", ["2238"]),
    "gestao-de-recursos-humanos": ("Profissional de RH", ["2524"]),
    "design": ("Designer", ["2624"]),
}
# Piso legal em salários mínimos (admissões abaixo disso são registros de outra natureza, como residência ou
# erro de digitação, e distorcem medianas locais). Lei 3.999/1961: médicos e cirurgiões-dentistas, 3 SM.
PISO_SM = {"medicina": 3, "odontologia": 3}
CBO_KEEP = {c for _, cbos in CARREIRAS.values() for c in cbos}
UF_IBGE = {"11": "RO", "12": "AC", "13": "AM", "14": "RR", "15": "PA", "16": "AP", "17": "TO", "21": "MA", "22": "PI",
           "23": "CE", "24": "RN", "25": "PB", "26": "PE", "27": "AL", "28": "SE", "29": "BA", "31": "MG", "32": "ES",
           "33": "RJ", "35": "SP", "41": "PR", "42": "SC", "43": "RS", "50": "MS", "51": "MT", "52": "GO", "53": "DF"}


def carreira(slug: str):
    for k in sorted(CARREIRAS, key=len, reverse=True):
        if slug == k or slug.startswith(k + "-"):
            return k, CARREIRAS[k]
    return None, None


def titulo(s: str) -> str:
    s = str(s).strip()
    keep_lower = {"de", "da", "do", "das", "dos", "e", "em", "para", "a", "o"}
    words = s.lower().split()
    return " ".join(w if (i and w in keep_lower) else (w[:1].upper() + w[1:]) for i, w in enumerate(words))


def _xlsx(path, sheet_hint=None):
    x = pd.ExcelFile(path)
    sh = next((s for s in x.sheet_names if sheet_hint and re.search(sheet_hint, s, re.I)), None)
    if sh is None:
        sh = max(x.sheet_names, key=lambda s: x.parse(s, nrows=2).shape[1])
    d = x.parse(sh)
    d.columns = [str(c).strip() for c in d.columns]
    return d


# ======================================================================= Sisu
def load_sisu(files: dict) -> dict:
    if not files.get("notas"):
        return {"ofertas": [], "cursos": [], "ies": {}, "ano": None}
    n = _xlsx(files["notas"], r"inscri")
    pesos = {}
    if files.get("vagas"):
        v = _xlsx(files["vagas"], r"ades|vaga|oferta")
        pc = ["PESO_REDACAO", "PESO_LINGUAGENS", "PESO_MATEMATICA", "PESO_CIENCIAS_HUMANAS", "PESO_CIENCIAS_NATUREZA"]
        mc = ["NOTA_MINIMA_REDACAO", "NOTA_MINIMA_LINGUAGENS", "NOTA_MINIMA_MATEMATICA", "NOTA_MINIMA_CIENCIAS_HUMANAS",
              "NOTA_MINIMA_CIENCIAS_NATUREZA"]
        if set(pc) <= set(v.columns):
            for co, g in v.groupby("CO_IES_CURSO"):
                r = g.iloc[0]
                pesos[str(co)] = {"p": [_num(r[c]) or 1 for c in pc],
                                  "m": [_num(r.get(c)) or 0 for c in mc],
                                  "media_min": _num(r.get("NU_MEDIA_MINIMA_ENEM")),
                                  "semestres": _num(r.get("QT_SEMESTRE"))}
    ano = int(n["EDICAO"].dropna().iloc[0]) if "EDICAO" in n.columns else None
    n["TIPO_CONCORRENCIA"] = n["TIPO_CONCORRENCIA"].astype(str).str.strip()
    n["NU_NOTACORTE"] = pd.to_numeric(n["NU_NOTACORTE"], errors="coerce")
    ofertas, ies = [], {}
    used = set()
    for (co, turno), g in n.groupby(["CO_IES_CURSO", "DS_TURNO"]):
        r = g.iloc[0]
        ies_slug = slugify(f"{r['SG_IES']}-{r['NO_IES']}") if pd.notna(r["SG_IES"]) else slugify(r["NO_IES"])
        nome = titulo(r["NO_CURSO"])
        slug = f"{slugify(nome)}-{slugify(turno)}-{int(co)}"
        if slug in used:
            continue
        used.add(slug)
        ac = g[g["TIPO_CONCORRENCIA"].isin(["AC", "A0"]) | g["DS_MOD_CONCORRENCIA"].astype(str).str.contains("ampla", case=False)]
        nota_ac = _num(ac["NU_NOTACORTE"].max()) if len(ac) else None
        mods = [{"tipo": str(m["TIPO_CONCORRENCIA"]), "desc": str(m["DS_MOD_CONCORRENCIA"])[:300],
                 "vagas": int(m["QT_VAGAS_OFERTADAS"] or 0), "inscritos": int(m["QT_INSCRICAO"] or 0),
                 "nota": _num(m["NU_NOTACORTE"]), "bonus": _num(m.get("NU_PERCENTUAL_BONUS"))}
                for _, m in g.sort_values("NU_NOTACORTE", ascending=False).iterrows()]
        vagas = int(g["QT_VAGAS_OFERTADAS"].fillna(0).sum())
        insc = int(g["QT_INSCRICAO"].fillna(0).sum())
        o = {"co": str(int(co)), "slug": slug, "curso": nome, "curso_slug": slugify(nome), "turno": str(turno).title(),
             "grau": str(r["DS_GRAU"]), "ies": titulo(r["NO_IES"]), "sigla": str(r["SG_IES"]) if pd.notna(r["SG_IES"]) else "",
             "ies_slug": ies_slug, "co_ies": str(int(r["CO_IES"])), "campus": str(r["NO_CAMPUS"]),
             "municipio": str(r["NO_MUNICIPIO_CAMPUS"]), "uf": str(r["SG_UF_CAMPUS"]),
             "categoria": str(r["DS_CATEGORIA_ADM"]), "nota_ac": nota_ac,
             "nota_min": _num(g["NU_NOTACORTE"].min()), "nota_max": _num(g["NU_NOTACORTE"].max()),
             "vagas": vagas, "inscritos": insc, "conc": round(insc / vagas, 1) if vagas else None,
             "mods": mods, "pesos": pesos.get(str(int(co)))}
        ofertas.append(o)
        ies.setdefault(ies_slug, {"slug": ies_slug, "nome": o["ies"], "sigla": o["sigla"], "co_ies": o["co_ies"],
                                  "uf": o["uf"], "categoria": o["categoria"], "ofertas": []})["ofertas"].append(o)
    cursos = defaultdict(list)
    for o in ofertas:
        cursos[o["curso_slug"]].append(o)
    cur_list = []
    for sl, lst in cursos.items():
        lst.sort(key=lambda o: -(o["nota_ac"] or 0))
        notas = [o["nota_ac"] for o in lst if o["nota_ac"]]
        cur_list.append({"slug": sl, "nome": lst[0]["curso"], "ofertas": lst, "n": len(lst),
                         "vagas": sum(o["vagas"] for o in lst), "inscritos": sum(o["inscritos"] for o in lst),
                         "max": max(notas) if notas else None, "min": min(notas) if notas else None,
                         "media": sum(notas) / len(notas) if notas else None})
    cur_list.sort(key=lambda c: -c["inscritos"])
    for i in ies.values():
        i["ofertas"].sort(key=lambda o: -(o["nota_ac"] or 0))
    log.info("Sisu %s: %d ofertas, %d cursos, %d instituições", ano, len(ofertas), len(cur_list), len(ies))
    return {"ofertas": ofertas, "cursos": cur_list, "ies": ies, "ano": ano}


# ======================================================================= CPC / IGC
def load_indicadores(files: dict) -> dict:
    out = {"cpc": {}, "igc": {}, "ano": files.get("cpc_ano") or files.get("igc_ano")}
    lista = files.get("cpc_lista") or ([(files.get("cpc_ano"), files["cpc"])] if files.get("cpc") else [])
    for ano_cpc, arq in sorted(lista, key=lambda x: x[0] or 0):  # o mais recente sobrescreve
        try:
            _load_cpc(arq, ano_cpc, out)
        except Exception as e:  # noqa: BLE001
            log.warning("CPC %s ignorado: %s", ano_cpc, e)
    if files.get("igc"):
        _load_igc(files["igc"], out)
    log.info("Indicadores: %d CPC, %d IGC", len(out["cpc"]), len(out["igc"]))
    return out


def _load_cpc(path, ano_cpc, out):
    if True:
        d = _xlsx(path, r"^cpc")
        col = lambda pat: next((c for c in d.columns if re.search(pat, c, re.I)), None)  # noqa: E731
        cc, ci, ca, cm, cu = col(r"c[oó]digo do curso"), col(r"c[oó]digo da ies"), col(r"[aá]rea de avalia"), col(r"munic[ií]pio do curso"), col(r"sigla da uf")
        ce, cf, cmod = col(r"conceito enade \(cont"), col(r"cpc \(faixa"), col(r"modalidade")
        for _, r in d.iterrows():
            co = _num(r[cc])
            if co is None:
                continue
            out["cpc"][str(int(co))] = {"area": titulo(r[ca]), "municipio": str(r[cm]), "uf": str(r[cu]),
                                        "enade": _num(r[ce]), "cpc": _num(r[cf]) if str(r[cf]).strip() not in ("SC", "nan") else None,
                                        "co_ies": str(int(_num(r[ci]) or 0)),
                                        "ead": "distância" in str(r[cmod]).lower(), "ano": ano_cpc}


def _load_igc(path, out):
    if True:
        d = _xlsx(path, r"^igc$")
        col = lambda pat: next((c for c in d.columns if re.search(pat, c, re.I)), None)  # noqa: E731
        ci, cc, cf, cn = col(r"c[oó]digo da ies"), col(r"igc \(cont"), col(r"igc \(faixa"), col(r"n.? de cursos")
        for _, r in d.iterrows():
            co = _num(r[ci])
            if co is None:
                continue
            out["igc"][str(int(co))] = {"igc": _num(r[cc]), "faixa": _num(r[cf]), "cursos_cpc": _num(r[cn]) if cn else None}


# ======================================================================= ProUni / FIES (data/ do repositório)
def load_prouni() -> dict:
    p = ROOT / "data" / "prouni.csv"
    if not p.exists():
        return {"por_ies": {}, "por_curso": {}, "ano": None}
    d = pd.read_csv(p, dtype={"co_ies": str})
    por_ies, por_curso = defaultdict(list), defaultdict(lambda: {"bolsas": 0, "integrais": 0, "ies": 0})
    for _, r in d.iterrows():
        por_ies[str(r["co_ies"])].append({"curso": str(r["curso"]), "bolsas": int(r["bolsas"]), "integrais": int(r["integrais"]),
                                          "ead": int(r["ead"])})
        k = slugify(r["curso"])
        por_curso[k]["bolsas"] += int(r["bolsas"])
        por_curso[k]["integrais"] += int(r["integrais"])
        por_curso[k]["ies"] += 1
    for v in por_ies.values():
        v.sort(key=lambda x: -x["bolsas"])
    return {"por_ies": dict(por_ies), "por_curso": dict(por_curso), "ano": int(d["ano"].max()) if len(d) else None}


def load_fies(curso_map: dict) -> dict:
    p = ROOT / "data" / "fies.csv"
    if not p.exists():
        return {"por_ies": {}, "por_slug": {}, "ano": None}
    d = pd.read_csv(p, dtype={"co_ies": str, "co_curso": str})
    d = d[d["mensalidade"] >= 300]  # descarta valores claramente inconsistentes
    d["slug"] = d["co_curso"].map(lambda c: curso_map.get(str(c)))
    d["slug"] = d["slug"].fillna(d["curso"].map(lambda c: slugify(titulo(c))))
    por_slug = {}
    for sl, g in d.groupby("slug"):
        m = g["mensalidade"]
        por_slug[sl] = {"mediana": float(m.median()), "p25": float(m.quantile(.25)), "p75": float(m.quantile(.75)),
                        "n": int(len(g)),
                        "ufs": {uf: float(x["mensalidade"].median()) for uf, x in g.groupby("uf") if len(x) >= 3},
                        "baratas": [{"ies": titulo(r["ies"]), "municipio": r["municipio"], "uf": r["uf"],
                                     "mensalidade": float(r["mensalidade"])}
                                    for _, r in g.sort_values("mensalidade").drop_duplicates(["ies", "municipio"]).head(10).iterrows()]}
    por_ies = defaultdict(list)
    for _, r in d.iterrows():
        por_ies[str(r["co_ies"])].append({"curso": titulo(r["curso"]), "municipio": r["municipio"], "turno": str(r["turno"]).title(),
                                          "mensalidade": float(r["mensalidade"]), "slug": r["slug"]})
    return {"por_ies": dict(por_ies), "por_slug": por_slug, "ano": int(d["ano"].max()) if len(d) else None}


# ======================================================================= Salários (Novo CAGED)
def load_salarios(folder: Path | None) -> dict:
    if not folder:
        return {}
    files = sorted(Path(folder).glob("adm2_*.csv.gz")) or sorted(Path(folder).glob("adm_*.csv.gz"))
    if not files:
        return {}
    d = pd.concat([pd.read_csv(f, dtype={"cbo4": str, "uf": str, "municipio": str, "grau": str}) for f in files])
    comps = [re.search(r"(\d{6})", f.name).group(1) for f in files]
    periodo = (comps[0], comps[-1])
    out, feitos = {}, {}
    for k, (prof, cbos) in CARREIRAS.items():
        if prof in feitos:
            out[k] = out[feitos[prof]] if feitos[prof] in out else None
            if out[k] is None:
                del out[k]
            continue
        feitos[prof] = k
        from . import curadoria  # noqa: PLC0415
        piso = PISO_SM.get(k, 1) * float(curadoria.SALARIO_MINIMO.get("valor") or 1621)
        g = d[d["cbo4"].isin(cbos) & (d["salario"] >= piso)]
        if len(g) < 30:
            continue
        ufs = {}
        for uf, x in g.groupby("uf"):
            sg = UF_IBGE.get(str(uf).split(".")[0])
            if sg and len(x) >= 20:
                ufs[sg] = {"mediana": float(x["salario"].median()), "n": int(len(x))}
        muni = []
        if "municipio" in g.columns:
            for mu, x in g.groupby("municipio"):
                if len(x) >= 20:
                    muni.append({"co": str(mu).split(".")[0], "n": int(len(x)), "mediana": float(x["salario"].median())})
            muni.sort(key=lambda m: -m["n"])
        sup = g[g["grau"].isin(["9", "10", "11", "80"])] if "grau" in g.columns else g.iloc[0:0]
        out[k] = {"slug": k, "profissao": prof, "mediana": float(g["salario"].median()), "p25": float(g["salario"].quantile(.25)),
                  "municipios": muni[:40], "n_municipios": len(muni),
                  "mediana_superior": float(sup["salario"].median()) if len(sup) >= 30 else None,
                  "p75": float(g["salario"].quantile(.75)), "n": int(len(g)), "ufs": ufs, "piso": piso,
                  "periodo": f"{periodo[0][4:]}/{periodo[0][:4]} a {periodo[1][4:]}/{periodo[1][:4]}"}
    log.info("Salários CAGED: %d carreiras", len(out))
    return out


def load_salario_ref(folder: Path | None) -> dict:
    """Salário mediano de admissão de quem tem ensino médio completo (7) e superior completo (9), todas as ocupações."""
    bases = sorted(Path(folder).glob("base_*.csv.gz")) if folder else []
    if not bases:
        return {}
    b = pd.concat([pd.read_csv(f, dtype={"grau": str}) for f in bases])
    comps = [re.search(r"(\d{6})", f.name).group(1) for f in bases]
    out = {g: float(b[b["grau"] == g]["salario"].median()) for g in ("7", "9") if (b["grau"] == g).sum() >= 100}
    if out:
        out["periodo"] = f"{comps[0][4:]}/{comps[0][:4]} a {comps[-1][4:]}/{comps[-1][:4]}"
    return out


# ======================================================================= ENEM por município
def load_enem(zpath: Path | None) -> dict:
    if not zpath:
        return {"municipios": [], "ufs": [], "ano": None}
    ano = int(re.findall(r"(\d{4})", Path(zpath).name)[0])
    notas = ["NU_NOTA_CN", "NU_NOTA_CH", "NU_NOTA_LC", "NU_NOTA_MT", "NU_NOTA_REDACAO"]
    import subprocess  # noqa: PLC0415

    def _open(z, member):
        """Os zips do ENEM usam Deflate64, que o zipfile do Python não lê: usa o `unzip` do sistema."""
        try:
            info = z.getinfo(member)
            if info.compress_type in (zipfile.ZIP_STORED, zipfile.ZIP_DEFLATED):
                return z.open(member)
        except KeyError:
            pass
        proc = subprocess.Popen(["unzip", "-p", str(zpath), member], stdout=subprocess.PIPE)
        return proc.stdout

    with zipfile.ZipFile(zpath) as z:
        csvs = [n for n in z.namelist() if n.lower().endswith(".csv")]
        name = next((n for n in csvs if "RESULTADO" in n.upper()), None) or next(
            (n for n in csvs if "MICRODADOS_ENEM" in n.upper()), None)
        if not name:
            log.error("ENEM: CSV não encontrado em %s", csvs[:10])
            return {"municipios": [], "ufs": [], "ano": None}
        f = _open(z, name)
        head = f.readline().decode("latin-1")
        f.close()
        sep = ";" if head.count(";") > head.count(",") else ","
        cols = [c.strip().strip('"') for c in head.strip().split(sep)]
        need = ["CO_MUNICIPIO_ESC", "NO_MUNICIPIO_ESC", "SG_UF_ESC", "TP_DEPENDENCIA_ADM_ESC"] + notas
        use = [c for c in need if c in cols]
        if "CO_MUNICIPIO_ESC" not in use:
            log.error("ENEM: colunas da escola ausentes (%s)", cols[:40])
            return {"municipios": [], "ufs": [], "ano": None}
        acc = {}
        f = _open(z, name)
        if True:
            for ch in pd.read_csv(io.TextIOWrapper(f, encoding="latin-1"), sep=sep, usecols=use, chunksize=400_000,
                                  dtype={"CO_MUNICIPIO_ESC": str}):
                ch = ch.dropna(subset=["CO_MUNICIPIO_ESC"] + [c for c in notas if c in ch.columns])
                if not len(ch):
                    continue
                ch["MEDIA"] = ch[[c for c in notas if c in ch.columns]].mean(axis=1)
                ch["PUB"] = ch["TP_DEPENDENCIA_ADM_ESC"].isin([1, 2, 3]) if "TP_DEPENDENCIA_ADM_ESC" in ch else False
                for (co, nome, uf, pub), g in ch.groupby(["CO_MUNICIPIO_ESC", "NO_MUNICIPIO_ESC", "SG_UF_ESC", "PUB"]):
                    a = acc.setdefault(co, {"nome": nome, "uf": uf, "n": 0, "s": [0.0] * 6, "pub": [0, 0.0], "priv": [0, 0.0]})
                    a["n"] += len(g)
                    for i, c in enumerate(notas + ["MEDIA"]):
                        if c in g:
                            a["s"][i] += float(g[c].sum())
                    k = "pub" if pub else "priv"
                    a[k][0] += len(g)
                    a[k][1] += float(g["MEDIA"].sum())
    mun = []
    for co, a in acc.items():
        if a["n"] < 30 or a["uf"] not in BR_UFS:
            continue
        m = [s / a["n"] for s in a["s"]]
        mun.append({"co": co, "nome": a["nome"], "uf": a["uf"], "slug": slugify(a["nome"]), "n": a["n"],
                    "cn": m[0], "ch": m[1], "lc": m[2], "mt": m[3], "red": m[4], "media": m[5],
                    "pub": a["pub"][1] / a["pub"][0] if a["pub"][0] >= 10 else None, "n_pub": a["pub"][0],
                    "priv": a["priv"][1] / a["priv"][0] if a["priv"][0] >= 10 else None, "n_priv": a["priv"][0]})
    mun.sort(key=lambda m: -m["media"])
    ufs = []
    for uf, nome in BR_UFS.items():
        lst = [m for m in mun if m["uf"] == uf]
        if not lst:
            continue
        n = sum(m["n"] for m in lst)
        ufs.append({"uf": uf, "nome": nome, "slug": uf.lower(), "n": n, "municipios": lst,
                    "media": sum(m["media"] * m["n"] for m in lst) / n})
    ufs.sort(key=lambda u: -u["media"])
    for i, m in enumerate(mun, 1):
        m["rank"] = i
    log.info("ENEM %d: %d municípios", ano, len(mun))
    return {"municipios": mun, "ufs": ufs, "ano": ano}


# ======================================================================= Sisu: histórico de notas de corte
def load_sisu_hist(pasta) -> dict:
    """{(co, turno): [(edição, nota AC, nota mínima, vagas, inscritos), ...]} de todas as edições anteriores
    resumidas (servidor) ou versionadas no repositório (data/sisu/historico)."""
    pastas = [Path(pasta)] if pasta else []
    pastas.append(ROOT / "data" / "sisu" / "historico")
    arqs = {}
    for p in pastas:
        if p and p.exists():
            for f in sorted(p.glob("*.csv.gz")):
                arqs.setdefault(f.name, f)
    out = defaultdict(list)
    eds = []
    for nome, f in sorted(arqs.items()):
        try:
            d = pd.read_csv(f)
        except Exception as e:  # noqa: BLE001
            log.warning("Sisu histórico %s: %s", nome, e)
            continue
        ed = str(d["edicao"].iloc[0]) if len(d) else nome.split(".")[0].replace("-", "/")
        eds.append(ed)
        for r in d.itertuples(index=False):
            if pd.isna(r.co):
                continue
            out[(str(int(r.co)), str(r.turno).strip().title())].append(
                (ed, None if pd.isna(r.nota_ac) else float(r.nota_ac), None if pd.isna(r.nota_min) else float(r.nota_min),
                 int(r.vagas or 0) if not pd.isna(r.vagas) else 0, int(r.inscritos or 0) if not pd.isna(r.inscritos) else 0))
    log.info("Sisu histórico: %d edições, %d ofertas", len(eds), len(out))
    return {"ofertas": dict(out), "edicoes": sorted(set(eds))}


# ======================================================================= CAPES: pós-graduação
GRAU_CAPES = {"MESTRADO": "Mestrado", "DOUTORADO": "Doutorado", "MESTRADO/DOUTORADO": "Mestrado e doutorado",
              "MESTRADO PROFISSIONAL": "Mestrado profissional", "DOUTORADO PROFISSIONAL": "Doutorado profissional",
              "MESTRADO PROFISSIONAL/DOUTORADO PROFISSIONAL": "Mestrado e doutorado profissionais"}


def load_capes(path) -> dict:
    """Programas de pós-graduação stricto sensu em funcionamento, com o conceito CAPES (3 a 7)."""
    if not path:
        return {}
    d = pd.read_csv(path, sep=";", encoding="latin-1", dtype=str, on_bad_lines="skip")
    d.columns = [c.strip().upper() for c in d.columns]
    if "DS_SITUACAO_PROGRAMA" in d:
        d = d[d["DS_SITUACAO_PROGRAMA"].str.upper().str.strip() == "EM FUNCIONAMENTO"]
    ano = int(pd.to_numeric(d["AN_BASE"], errors="coerce").max()) if "AN_BASE" in d else None
    progs = []
    for r in d.to_dict("records"):
        nota = pd.to_numeric(r.get("CD_CONCEITO_PROGRAMA"), errors="coerce")
        if pd.isna(nota):
            continue
        area = titulo(str(r.get("NM_AREA_AVALIACAO") or "")).strip()
        progs.append({"cod": r.get("CD_PROGRAMA_IES"), "nome": titulo(str(r.get("NM_PROGRAMA_IES") or "")),
                      "area": area, "area_slug": slugify(area), "grande": titulo(str(r.get("NM_GRANDE_AREA_CONHECIMENTO") or "")),
                      "emec": str(r.get("CD_ENTIDADE_EMEC") or "").split(".")[0], "sigla": r.get("SG_ENTIDADE_ENSINO") or "",
                      "ies": titulo(str(r.get("NM_ENTIDADE_ENSINO") or "")),
                      "rede": "Pública" if str(r.get("DS_DEPENDENCIA_ADMINISTRATIVA", "")).upper().startswith("P\u00daB") else "Privada",
                      "uf": r.get("SG_UF_PROGRAMA") or "", "municipio": titulo(str(r.get("NM_MUNICIPIO_PROGRAMA_IES") or "")),
                      "modalidade": "Profissional" if str(r.get("NM_MODALIDADE_PROGRAMA", "")).upper().startswith("PROF") else "Acadêmico",
                      "grau": GRAU_CAPES.get(str(r.get("NM_GRAU_PROGRAMA", "")).upper().strip(), titulo(str(r.get("NM_GRAU_PROGRAMA") or ""))),
                      "doutorado": "DOUTORADO" in str(r.get("NM_GRAU_PROGRAMA", "")).upper(),
                      "nota": int(nota), "inicio": r.get("AN_INICIO_PROGRAMA")})
    log.info("CAPES %s: %d programas", ano, len(progs))
    return {"ano": ano, "programas": progs}


# ======================================================================= CAGED: série mensal (boletim automático)
def load_caged_mensal(folder) -> dict:
    """Mediana de admissão por profissão em cada competência baixada: base dos boletins mensais."""
    if not folder:
        return {}
    files = sorted(Path(folder).glob("adm2_*.csv.gz"))
    from . import curadoria  # noqa: PLC0415
    sm = float(curadoria.SALARIO_MINIMO.get("valor") or 1621)
    out = {}
    for f in files:
        comp = re.search(r"(\d{6})", f.name).group(1)
        d = pd.read_csv(f, dtype={"cbo4": str}, usecols=lambda c: c in ("cbo4", "salario"))
        mes = {"total": int(len(d))}
        vistos = set()
        for k, (prof, cbos) in CARREIRAS.items():
            if prof in vistos:
                continue
            vistos.add(prof)
            g = d[d["cbo4"].isin(cbos) & (d["salario"] >= PISO_SM.get(k, 1) * sm)]["salario"]
            if len(g) >= 30:
                mes[k] = {"profissao": prof, "mediana": float(g.median()), "n": int(len(g))}
        out[comp] = mes
    return out
