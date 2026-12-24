"""Transforma os arquivos brutos em estruturas prontas para as páginas."""
from __future__ import annotations

import io
import logging
import re
import unicodedata
import zipfile
from pathlib import Path

import pandas as pd

from .taxonomy import BR_UFS, US_STATES, cip_info

log = logging.getLogger("faculfora.etl")
NA = ["NULL", "PrivacySuppressed", "", "NA"]


def _titulo(s: str) -> str:
    if s.upper() != s:
        return s
    keep = {"de", "da", "do", "das", "dos", "e", "em"}
    return " ".join(w.lower() if i and w.lower() in keep else w.capitalize() for i, w in enumerate(s.split()))


def slugify(s: str) -> str:
    s = unicodedata.normalize("NFKD", str(s)).encode("ascii", "ignore").decode()
    s = re.sub(r"[^a-zA-Z0-9]+", "-", s).strip("-").lower()
    return re.sub(r"-{2,}", "-", s)[:90] or "x"


def _num(v):
    if v is None or (isinstance(v, float) and pd.isna(v)) or v is pd.NA:
        return None
    try:
        f = float(v)
    except (TypeError, ValueError):
        return None
    return None if pd.isna(f) else f


def _first(cols, cands):
    return next((c for c in cands if c in cols), None)


def _read_zip_csv(zpath: Path, member_pat: str, usecols: set | None = None, **kw) -> pd.DataFrame:
    with zipfile.ZipFile(zpath) as z:
        names = [n for n in z.namelist() if re.search(member_pat, n, re.I) and n.lower().endswith(".csv")]
        if not names:
            raise FileNotFoundError(f"{member_pat} não encontrado em {zpath.name}: {z.namelist()[:20]}")
        name = sorted(names, key=len)[0]
        with z.open(name) as f:
            head = f.readline()
        sep = kw.pop("sep", ";" if head.count(b";") > head.count(b",") else ",")
        enc = kw.pop("encoding", "utf-8")
        with z.open(name) as f:
            uc = (lambda c: c.upper() in usecols) if usecols else None
            df = pd.read_csv(io.TextIOWrapper(f, encoding=enc, errors="replace"), sep=sep,
                             usecols=uc, na_values=NA, keep_default_na=True, low_memory=False, **kw)
    df.columns = [c.upper() for c in df.columns]
    return df


# =================================================================== EUA
INST_COLS = {
    "UNITID", "INSTNM", "CITY", "STABBR", "INSTURL", "PREDDEG", "HIGHDEG", "CONTROL", "ADM_RATE",
    "SATVR25", "SATVR75", "SATMT25", "SATMT75", "SAT_AVG", "ACTCM25", "ACTCM75", "UGDS", "UGDS_NRA",
    "TUITIONFEE_IN", "TUITIONFEE_OUT", "COSTT4_A", "C150_4", "RET_FT4", "MD_EARN_WNE_P10",
    "GRAD_DEBT_MDN", "CURROPER", "ALIAS",
}
CONTROL = {1: "Pública", 2: "Privada sem fins lucrativos", 3: "Privada com fins lucrativos"}


def load_us(files: dict) -> dict:
    if not files.get("institution"):
        log.error("Sem dados do College Scorecard")
        return {"unis": [], "courses": [], "states": [], "compare": []}
    inst = _read_zip_csv(files["institution"], r"Most-Recent-Cohorts-Institution", INST_COLS)
    for c in INST_COLS - set(inst.columns):
        inst[c] = pd.NA
    inst = inst[(pd.to_numeric(inst["PREDDEG"], errors="coerce") == 3)]
    if inst["CURROPER"].notna().any():
        inst = inst[pd.to_numeric(inst["CURROPER"], errors="coerce").fillna(1) == 1]
    inst["UGDS"] = pd.to_numeric(inst["UGDS"], errors="coerce")
    inst = inst[inst["UGDS"].fillna(0) >= 300].copy()
    inst = inst.sort_values("UGDS", ascending=False)

    # ---- slugs únicos
    used, slugs = set(), []
    for _, r in inst.iterrows():
        s = slugify(r["INSTNM"])
        if s in used:
            s = f"{s}-{str(r['STABBR']).lower()}"
        if s in used:
            s = f"{s}-{int(r['UNITID'])}"
        used.add(s)
        slugs.append(s)
    inst["SLUG"] = slugs

    # ---- Field of Study (bacharelado)
    fos = pd.DataFrame()
    if files.get("fos"):
        fos = _read_zip_csv(files["fos"], r"Field-of-Study", None, dtype={"CIPCODE": str})
        fos = fos[pd.to_numeric(fos["CREDLEV"], errors="coerce") == 3].copy()
        cols = set(fos.columns)
        e1 = _first(cols, ["EARN_MDN_1YR", "EARN_MDN_HI_1YR"])
        e4 = _first(cols, ["EARN_MDN_4YR", "EARN_MDN_5YR", "EARN_MDN_HI_2YR"])
        d = _first(cols, ["DEBT_ALL_STGP_EVAL_MDN", "DEBT_ALL_STGP_ANY_MDN", "DEBT_ALL_PP_EVAL_MDN"])
        en = _first(cols, ["EARN_MDN_4YR_NAT"])
        cnt = _first(cols, ["IPEDSCOUNT2", "IPEDSCOUNT1"])
        fos["E1"] = pd.to_numeric(fos[e1], errors="coerce") if e1 else pd.NA
        fos["E4"] = pd.to_numeric(fos[e4], errors="coerce") if e4 else pd.NA
        fos["DEBT"] = pd.to_numeric(fos[d], errors="coerce") if d else pd.NA
        fos["ENAT"] = pd.to_numeric(fos[en], errors="coerce") if en else pd.NA
        fos["CNT"] = pd.to_numeric(fos[cnt], errors="coerce") if cnt else pd.NA
        fos["CIP4"] = fos["CIPCODE"].astype(str).str.replace(".", "", regex=False).str.zfill(4).str[:4]
        fos = fos[fos["UNITID"].isin(inst["UNITID"])]

    # ---- cursos (CIP4)
    courses, cip_slug = [], {}
    if len(fos):
        desc = fos.groupby("CIP4")["CIPDESC"].first().to_dict()
        used_c = set()
        for cip4, g in fos.groupby("CIP4"):
            if g["UNITID"].nunique() < 5:
                continue
            nome, isced = cip_info(cip4, desc.get(cip4))
            s = slugify(nome)
            if s in used_c:
                s = f"{s}-{cip4}"
            used_c.add(s)
            cip_slug[cip4] = s
        meta = inst.set_index("UNITID")
        for cip4, s in cip_slug.items():
            g = fos[fos["CIP4"] == cip4].merge(
                meta[["SLUG", "INSTNM", "STABBR", "CITY", "TUITIONFEE_OUT", "COSTT4_A", "ADM_RATE", "CONTROL"]],
                left_on="UNITID", right_index=True, how="left", suffixes=("_F", ""))
            g["TUITIONFEE_OUT"] = pd.to_numeric(g["TUITIONFEE_OUT"], errors="coerce")
            g["RATIO"] = g["E4"] / g["TUITIONFEE_OUT"]
            nome, isced = cip_info(cip4, desc.get(cip4))
            rows = []
            for _, r in g.iterrows():
                rows.append({
                    "slug": r["SLUG"], "nome": r["INSTNM"], "uf": r["STABBR"], "cidade": r["CITY"],
                    "e1": _num(r["E1"]), "e4": _num(r["E4"]), "debt": _num(r["DEBT"]),
                    "tuition": _num(r["TUITIONFEE_OUT"]), "ratio": _num(r["RATIO"]),
                    "adm": _num(r["ADM_RATE"]), "cnt": _num(r["CNT"]),
                    "control": CONTROL.get(int(r["CONTROL"])) if _num(r["CONTROL"]) else None,
                })
            by_ratio = sorted([x for x in rows if x["ratio"]], key=lambda x: -x["ratio"])[:20]
            by_earn = sorted([x for x in rows if x["e4"]], key=lambda x: -x["e4"])[:20]
            e4s = g["E4"].dropna()
            courses.append({
                "cip4": cip4, "slug": s, "nome": nome, "isced": isced, "desc_en": str(desc.get(cip4, "")).rstrip("."),
                "n_unis": int(g["UNITID"].nunique()), "formados": int(g["CNT"].fillna(0).sum()),
                "e4_mediana": _num(e4s.median()) if len(e4s) else None,
                "e4_p75": _num(e4s.quantile(.75)) if len(e4s) else None,
                "e4_nat": _num(g["ENAT"].dropna().median()) if g["ENAT"].notna().any() else None,
                "e1_mediana": _num(g["E1"].dropna().median()) if g["E1"].notna().any() else None,
                "debt_mediana": _num(g["DEBT"].dropna().median()) if g["DEBT"].notna().any() else None,
                "tuition_mediana": _num(g["TUITIONFEE_OUT"].dropna().median()) if g["TUITIONFEE_OUT"].notna().any() else None,
                "top_ratio": by_ratio, "top_earn": by_earn,
                "estados": g["STABBR"].value_counts().head(8).to_dict(),
            })
        courses.sort(key=lambda c: -c["formados"])

    # ---- universidades
    unis = []
    fos_by_uni = {k: v for k, v in fos.groupby("UNITID")} if len(fos) else {}
    for _, r in inst.iterrows():
        progs = []
        g = fos_by_uni.get(r["UNITID"])
        if g is not None:
            for _, p in g.sort_values("CNT", ascending=False).iterrows():
                if p["CIP4"] not in cip_slug:
                    continue
                nome, _ = cip_info(p["CIP4"], p["CIPDESC"])
                progs.append({"slug": cip_slug[p["CIP4"]], "nome": nome, "e1": _num(p["E1"]),
                              "e4": _num(p["E4"]), "debt": _num(p["DEBT"]), "cnt": _num(p["CNT"])})
        url = str(r["INSTURL"]) if pd.notna(r["INSTURL"]) else None
        if url and not url.startswith("http"):
            url = "https://" + url
        sat = None
        if _num(r["SATVR25"]) and _num(r["SATMT25"]):
            sat = (int(r["SATVR25"] + r["SATMT25"]), int(r["SATVR75"] + r["SATMT75"])) if _num(r["SATVR75"]) and _num(r["SATMT75"]) else None
        unis.append({
            "unitid": int(r["UNITID"]), "slug": r["SLUG"], "nome": r["INSTNM"], "cidade": r["CITY"],
            "uf": r["STABBR"], "estado": US_STATES.get(r["STABBR"], r["STABBR"]), "url": url,
            "control": CONTROL.get(int(r["CONTROL"])) if _num(r["CONTROL"]) else None,
            "adm": _num(r["ADM_RATE"]), "sat": sat, "sat_avg": _num(r["SAT_AVG"]),
            "act": (int(r["ACTCM25"]), int(r["ACTCM75"])) if _num(r["ACTCM25"]) and _num(r["ACTCM75"]) else None,
            "ugds": _num(r["UGDS"]), "nra": _num(r["UGDS_NRA"]),
            "tuition_in": _num(r["TUITIONFEE_IN"]), "tuition": _num(r["TUITIONFEE_OUT"]),
            "cost": _num(r["COSTT4_A"]), "grad": _num(r["C150_4"]), "ret": _num(r["RET_FT4"]),
            "earn10": _num(r["MD_EARN_WNE_P10"]), "debt": _num(r["GRAD_DEBT_MDN"]),
            "progs": progs,
        })

    # ---- estados
    states = []
    for uf, nome in US_STATES.items():
        lst = [u for u in unis if u["uf"] == uf]
        if lst:
            states.append({"uf": uf, "nome": nome, "slug": slugify(nome), "unis": lst})

    # ---- comparações: universidades seletivas e grandes
    elite = [u for u in unis if u["adm"] is not None and (u["ugds"] or 0) >= 2500 and u["tuition"]]
    elite = sorted(elite, key=lambda u: u["adm"])[:60]
    compare = []
    for i, a in enumerate(elite):
        for b in elite[i + 1:]:
            x, y = sorted([a, b], key=lambda u: u["slug"])
            compare.append((x, y))

    return {"unis": unis, "courses": courses, "states": states, "compare": compare, "elite": elite}


# =================================================================== BRASIL (INEP)
CURSO_COLS = {
    "NU_ANO_CENSO", "SG_UF", "NO_MUNICIPIO", "TP_REDE", "TP_CATEGORIA_ADMINISTRATIVA", "CO_IES",
    "NO_CURSO", "CO_CURSO", "TP_NIVEL_ACADEMICO", "TP_GRAU_ACADEMICO", "TP_MODALIDADE_ENSINO",
    "CO_CINE_ROTULO", "NO_CINE_ROTULO", "CO_CINE_AREA_DETALHADA", "NO_CINE_AREA_DETALHADA",
    "NO_CINE_AREA_GERAL", "QT_VG_TOTAL", "QT_INSCRITO_TOTAL", "QT_ING", "QT_MAT", "QT_CONC",
    "IN_GRATUITO", "CO_MUNICIPIO",
}
# perfil dos ingressantes (somas por curso; só as colunas presentes no arquivo são usadas)
PERFIL_COLS = [
    "QT_ING_FEM", "QT_ING_MASC", "QT_ING_DIURNO", "QT_ING_NOTURNO",
    "QT_ING_0_17", "QT_ING_18_24", "QT_ING_25_29", "QT_ING_30_34", "QT_ING_35_39", "QT_ING_40_49", "QT_ING_50_59", "QT_ING_60_MAIS",
    "QT_ING_BRANCA", "QT_ING_PRETA", "QT_ING_PARDA", "QT_ING_AMARELA", "QT_ING_INDIGENA", "QT_ING_CORND",
    "QT_ING_DEFICIENTE", "QT_ING_NACESTRANG", "QT_ING_FINANC", "QT_ING_FIES", "QT_ING_PROUNII", "QT_ING_PROUNIP",
    "QT_ING_RESERVA_VAGA", "QT_ING_PROCESCPUBLICA", "QT_ING_PROCESCPRIVADA", "QT_ING_ENEM", "QT_ING_VESTIBULAR",
    "QT_ING_APOIO_SOCIAL", "QT_ING_ATIV_EXTRACURRICULAR",
]

IES_COLS = {"CO_IES", "NO_IES", "SG_IES", "SG_UF_IES", "NO_MUNICIPIO_IES", "TP_CATEGORIA_ADMINISTRATIVA", "TP_ORGANIZACAO_ACADEMICA"}
GRAU = {1: "Bacharelado", 2: "Licenciatura", 3: "Tecnológico", 4: "Bacharelado e Licenciatura"}


def _int_ou_none(v):
    try:
        return int(float(v)) if pd.notna(v) else None
    except (TypeError, ValueError):
        return None


def _perfil_ingressantes(zpath: Path, rot_slug: dict) -> dict:
    with zipfile.ZipFile(zpath) as z:
        name = sorted([n for n in z.namelist() if re.search(r"CADASTRO_CURSOS", n, re.I) and n.lower().endswith(".csv")], key=len)[0]
        with z.open(name) as f:
            cols = [c.strip().strip('"').upper() for c in f.readline().decode("latin-1").strip().split(";")]
        pcols = [c for c in PERFIL_COLS if c in cols]
        if not pcols:
            return {}
        use = ["NO_CINE_ROTULO", "TP_REDE", "TP_NIVEL_ACADEMICO", "QT_ING"] + pcols
        acc = None
        with z.open(name) as f:
            for ch in pd.read_csv(io.TextIOWrapper(f, encoding="latin-1", errors="replace"), sep=";", chunksize=100_000,
                                  usecols=lambda c: c.upper() in use, low_memory=True):
                ch.columns = [c.upper() for c in ch.columns]
                if "TP_NIVEL_ACADEMICO" in ch:
                    ch = ch[pd.to_numeric(ch["TP_NIVEL_ACADEMICO"], errors="coerce") == 1]
                for c in ["QT_ING"] + pcols:
                    ch[c] = pd.to_numeric(ch[c], errors="coerce").fillna(0).astype("float32")
                ch["ING_PUB"] = ch["QT_ING"].where(pd.to_numeric(ch["TP_REDE"], errors="coerce") == 1, 0)
                g = ch.groupby("NO_CINE_ROTULO")[["QT_ING", "ING_PUB"] + pcols].sum()
                acc = g if acc is None else acc.add(g, fill_value=0)
    out = {}
    if acc is None:
        return out
    for rot, r in acc.iterrows():
        sl = rot_slug.get(str(rot).strip().lower())
        if sl and r["QT_ING"] >= 100:
            out[sl] = {"ing": int(r["QT_ING"]), "ing_pub": int(r["ING_PUB"]), **{c[7:].lower(): int(r[c]) for c in pcols}}
    return out


def _tem_cadastro(z: Path) -> bool:
    try:
        with zipfile.ZipFile(z) as zz:
            return any(re.search(r"CADASTRO_CURSOS", n, re.I) and n.lower().endswith(".csv") for n in zz.namelist())
    except Exception:  # noqa: BLE001
        return False


def load_br(zpath: Path | None, ano: int | None) -> dict:
    if not zpath:
        return {"cursos": [], "ano": None, "curso_map": {}, "ies": {}}
    # A partir do Censo 2025 o INEP mudou o formato (tabelas "ces2025_microdados_tabela_*", sem os totais por curso).
    # Enquanto o novo formato não é suportado, usa a edição mais recente no formato antigo.
    if not _tem_cadastro(zpath):
        antigos = sorted([z for z in Path(zpath).parent.glob("*.zip") if z != zpath and _tem_cadastro(z)])
        if antigos:
            log.warning("INEP: %s está no formato novo; usando %s", Path(zpath).name, antigos[-1].name)
            zpath, ano = antigos[-1], None
    try:
        cur = _read_zip_csv(zpath, r"CADASTRO_CURSOS", CURSO_COLS, sep=";", encoding="latin-1",
                            dtype={"CO_CINE_ROTULO": str, "CO_CINE_AREA_DETALHADA": str, "CO_IES": str})
    except Exception as e:  # noqa: BLE001
        log.error("INEP cursos: %s", e)
        return {"cursos": [], "ano": None, "curso_map": {}, "ies": {}}
    try:
        ies = _read_zip_csv(zpath, r"(CADASTRO_IES|ED_SUP_IES)", IES_COLS, sep=";", encoding="latin-1",
                            dtype={"CO_IES": str}).drop_duplicates("CO_IES")
    except Exception as e:  # noqa: BLE001
        log.warning("INEP IES: %s", e)
        ies = pd.DataFrame(columns=list(IES_COLS))
    for c in IES_COLS - set(ies.columns):
        ies[c] = pd.NA
    if "NU_ANO_CENSO" in cur.columns and cur["NU_ANO_CENSO"].notna().any():
        ano = int(cur["NU_ANO_CENSO"].dropna().iloc[0])
    if "TP_NIVEL_ACADEMICO" in cur.columns:
        cur = cur[pd.to_numeric(cur["TP_NIVEL_ACADEMICO"], errors="coerce") == 1]
    cur = cur[cur["NO_CINE_ROTULO"].notna()].copy()
    for c in ["QT_VG_TOTAL", "QT_INSCRITO_TOTAL", "QT_ING", "QT_MAT", "QT_CONC", "TP_REDE", "TP_MODALIDADE_ENSINO", "TP_GRAU_ACADEMICO"]:
        cur[c] = pd.to_numeric(cur[c], errors="coerce") if c in cur.columns else 0
    cur["ISCED"] = cur.get("CO_CINE_AREA_DETALHADA", pd.Series(dtype=str)).astype(str).str.zfill(4).str[:4]
    cur = cur.merge(ies.drop(columns=["TP_CATEGORIA_ADMINISTRATIVA"], errors="ignore"), on="CO_IES", how="left")
    cur["IES"] = cur["NO_IES"].fillna("Instituição " + cur["CO_IES"].astype(str))

    cursos, used = [], set()
    for rot, g in cur.groupby("NO_CINE_ROTULO"):
        if len(g) < 5:
            continue
        nome = str(rot).strip()
        nome = nome[:1].upper() + nome[1:]
        s = slugify(nome)
        if s in used:
            s = f"{s}-{slugify(str(g['CO_CINE_ROTULO'].iloc[0]))}"
        used.add(s)

        def agg(df):
            vg, ins = df["QT_VG_TOTAL"].sum(), df["QT_INSCRITO_TOTAL"].sum()
            return {
                "cursos": int(len(df)), "vagas": int(vg), "inscritos": int(ins),
                "ingressantes": int(df["QT_ING"].sum()), "matriculas": int(df["QT_MAT"].sum()),
                "concluintes": int(df["QT_CONC"].sum()),
                "conc": round(ins / vg, 1) if vg else None,
                "pct_publica": round(100 * (df["TP_REDE"] == 1).mean(), 1),
                "pct_ead": round(100 * (df["TP_MODALIDADE_ENSINO"] == 2).mean(), 1),
            }

        def top_ies(df, n=25):
            t = (df.groupby(["IES", "SG_UF", "NO_MUNICIPIO", "TP_REDE", "TP_MODALIDADE_ENSINO"], dropna=False)
                 .agg(vagas=("QT_VG_TOTAL", "sum"), ing=("QT_ING", "sum"), mat=("QT_MAT", "sum"), conc=("QT_CONC", "sum"))
                 .reset_index().sort_values("mat", ascending=False).head(n))
            return [{"ies": r["IES"], "uf": r["SG_UF"], "mun": r["NO_MUNICIPIO"],
                     "rede": "Pública" if r["TP_REDE"] == 1 else "Privada",
                     "mod": "EAD" if r["TP_MODALIDADE_ENSINO"] == 2 else "Presencial",
                     "vagas": int(r["vagas"] or 0), "ing": int(r["ing"] or 0), "mat": int(r["mat"] or 0),
                     "conc": int(r["conc"] or 0)} for _, r in t.iterrows()]

        ufs = []
        for uf, gu in g.groupby("SG_UF"):
            if uf not in BR_UFS:
                continue
            ufs.append({"uf": uf, "nome": BR_UFS[uf], "slug": uf.lower(), **agg(gu),
                        "top": top_ies(gu, 40) if len(gu) >= 3 else None})
        ufs.sort(key=lambda u: -u["matriculas"])
        grau = g["TP_GRAU_ACADEMICO"].map(GRAU).value_counts().to_dict()
        cursos.append({
            "slug": s, "nome": nome, "isced": str(g["ISCED"].mode().iloc[0]),
            "area": str(g["NO_CINE_AREA_DETALHADA"].mode().iloc[0]) if "NO_CINE_AREA_DETALHADA" in g else "",
            "area_geral": str(g["NO_CINE_AREA_GERAL"].mode().iloc[0]) if "NO_CINE_AREA_GERAL" in g else "",
            "grau": grau, **agg(g), "top": top_ies(g), "ufs": ufs,
        })
    cursos.sort(key=lambda c: -c["matriculas"])

    # mapa código do curso (e-MEC) -> slug do rótulo Cine, e totais por instituição
    rot_slug = {c["nome"].lower(): c["slug"] for c in cursos}
    curso_map = {}
    if "CO_CURSO" in cur.columns:
        for co, rot in zip(cur["CO_CURSO"], cur["NO_CINE_ROTULO"]):
            sl = rot_slug.get(str(rot).strip().lower())
            if sl and pd.notna(co):
                curso_map[str(int(float(co)))] = sl
    ies_info = {}
    for co, g in cur.groupby("CO_IES"):
        r = ies[ies["CO_IES"] == co]
        r = r.iloc[0] if len(r) else None
        ies_info[str(co)] = {
            "co": str(co), "nome": (_titulo(str(r["NO_IES"])) if r is not None and pd.notna(r["NO_IES"]) else f"Instituição {co}"),
            "sigla": (str(r["SG_IES"]) if r is not None and pd.notna(r["SG_IES"]) else ""),
            "uf": (str(r["SG_UF_IES"]) if r is not None and pd.notna(r.get("SG_UF_IES")) else (g["SG_UF"].mode().iloc[0] if len(g["SG_UF"].mode()) else "")),
            "municipio": (str(r["NO_MUNICIPIO_IES"]) if r is not None and pd.notna(r.get("NO_MUNICIPIO_IES")) else ""),
            "rede": "Pública" if (g["TP_REDE"] == 1).mean() > .5 else "Privada",
            "ofertas": int(len(g)), "matriculas": int(g["QT_MAT"].sum()), "vagas": int(g["QT_VG_TOTAL"].sum()),
            "concluintes": int(g["QT_CONC"].sum()),
            "cursos_top": [{"slug": rot_slug.get(str(k).lower()), "nome": str(k), "mat": int(v)}
                           for k, v in g.groupby("NO_CINE_ROTULO")["QT_MAT"].sum().sort_values(ascending=False).head(30).items()],
        }
    # perfil dos ingressantes por curso (Cine rótulo): leitura separada, em blocos, para poupar memória
    perfil = {}
    try:
        perfil = _perfil_ingressantes(zpath, rot_slug)
    except Exception as e:  # noqa: BLE001
        log.warning("INEP perfil dos ingressantes: %s", e)
    # cada curso ofertado (código e-MEC), para páginas por cidade, comparações e EAD
    inst = []
    if "CO_CURSO" in cur.columns:
        for r in cur.to_dict("records"):
            co = r.get("CO_CURSO")
            sl = rot_slug.get(str(r.get("NO_CINE_ROTULO", "")).strip().lower())
            if pd.isna(co) or not sl:
                continue
            nome_c = r.get("NO_CURSO")
            inst.append({
                "co": str(int(float(co))), "slug": sl, "curso": _titulo(str(nome_c)) if pd.notna(nome_c) else "",
                "co_ies": str(r.get("CO_IES")), "ies": _titulo(str(r.get("IES"))),
                "sigla": str(r.get("SG_IES")) if pd.notna(r.get("SG_IES")) else "",
                "uf": str(r["SG_UF"]) if pd.notna(r.get("SG_UF")) else "",
                "municipio": str(r["NO_MUNICIPIO"]) if pd.notna(r.get("NO_MUNICIPIO")) else "",
                "co_mun": str(int(float(r["CO_MUNICIPIO"]))) if pd.notna(r.get("CO_MUNICIPIO")) else "",
                "rede": "Pública" if r.get("TP_REDE") == 1 else "Privada", "ead": r.get("TP_MODALIDADE_ENSINO") == 2,
                "org": _int_ou_none(r.get("TP_ORGANIZACAO_ACADEMICA")),
                "gratuito": r.get("IN_GRATUITO") in (1, "1", 1.0),
                "grau": GRAU.get(int(r["TP_GRAU_ACADEMICO"])) if pd.notna(r.get("TP_GRAU_ACADEMICO")) else "",
                **{k: int(r[c]) if pd.notna(r.get(c)) else 0 for k, c in (("vagas", "QT_VG_TOTAL"), ("inscritos", "QT_INSCRITO_TOTAL"),
                                                             ("ing", "QT_ING"), ("mat", "QT_MAT"), ("conc", "QT_CONC"))}})
    return {"cursos": cursos, "ano": ano, "curso_map": curso_map, "ies": ies_info, "instancias": inst, "perfil": perfil}
