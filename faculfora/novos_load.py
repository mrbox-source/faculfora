"""Leitura das fontes dos serviços novos: Enade/IDD e indicadores de trajetória (evasão)."""
from __future__ import annotations

import logging
import re
import zipfile
from collections import defaultdict
from pathlib import Path

import pandas as pd

from .br_extra import _xlsx, titulo
from .etl import _num, slugify

log = logging.getLogger("faculfora.novos_load")


def _t(v) -> str:
    return "" if v is None or str(v).strip().lower() in ("", "nan", "none") else titulo(v)


def _col(d, pat):
    return next((c for c in d.columns if re.search(pat, c, re.I)), None)


def _clean_cols(d):
    d.columns = [re.sub(r"\s+", " ", str(c).replace("*", "")).strip() for c in d.columns]
    return d


# ======================================================================= Enade e IDD
def load_enade(files: list) -> dict:
    """co_curso -> último conceito Enade (com notas de formação geral e específica) e IDD."""
    cursos: dict[str, dict] = {}
    anos = set()
    for ano, kind, path in sorted(files, key=lambda x: (x[0], x[1] != "enade")):
        try:
            d = _clean_cols(_xlsx(path))
        except Exception as e:  # noqa: BLE001
            log.warning("Enade %s %s ignorado: %s", kind, ano, e)
            continue
        cc = _col(d, r"c[oó]digo do curso")
        if not cc:
            continue
        if kind == "enade":
            anos.add(ano)
            m = {k: _col(d, p) for k, p in {
                "area": r"[aá]rea de avalia", "co_area": r"c[oó]digo da [aá]rea", "grau": r"grau acad",
                "co_ies": r"c[oó]digo da ies", "ies": r"nome da ies", "sigla": r"sigla da ies", "cat": r"categoria adm",
                "mod": r"modalidade", "mun": r"munic[ií]pio do curso", "uf": r"sigla da uf",
                "insc": r"concluintes inscritos", "part": r"concluintes participantes",
                "fg": r"padronizada - fg", "ce": r"padronizada - ce", "cont": r"enade \(cont", "faixa": r"enade \(faixa"}.items()}
            for row in d.to_dict("records"):
                co = _num(row.get(cc))
                if co is None:
                    continue
                fx = str(row.get(m["faixa"], "")).strip()
                cursos.setdefault(str(int(co)), {}).update({
                    "ano": ano, "area": _t(row.get(m["area"], "")), "area_slug": slugify(str(row.get(m["area"], ""))),
                    "grau": str(row.get(m["grau"], "") or ""), "co_ies": str(int(_num(row.get(m["co_ies"])) or 0)),
                    "ies": _t(row.get(m["ies"], "")), "sigla": str(row.get(m["sigla"], "") or "").replace("nan", ""),
                    "cat": str(row.get(m["cat"], "") or ""), "ead": "dist" in str(row.get(m["mod"], "")).lower(),
                    "municipio": str(row.get(m["mun"], "") or ""), "uf": str(row.get(m["uf"], "") or "").strip(),
                    "inscritos": _num(row.get(m["insc"])), "participantes": _num(row.get(m["part"])),
                    "fg": _num(row.get(m["fg"])), "ce": _num(row.get(m["ce"])), "continuo": _num(row.get(m["cont"])),
                    "faixa": int(fx) if fx.isdigit() else None})
        else:
            ci, cf = _col(d, r"idd \(cont"), _col(d, r"idd \(faixa")
            for row in d.to_dict("records"):
                co = _num(row.get(cc))
                if co is None or str(int(co)) not in cursos:
                    continue
                fx = str(row.get(cf, "")).strip()
                cursos[str(int(co))].update({"idd": _num(row.get(ci)), "idd_faixa": int(fx) if fx.isdigit() else None,
                                             "idd_ano": ano})
    areas = defaultdict(list)
    for co, c in cursos.items():
        c["co"] = co
        if c.get("area_slug"):
            areas[c["area_slug"]].append(c)
    log.info("Enade: %d cursos, %d áreas, anos %s", len(cursos), len(areas), sorted(anos))
    return {"cursos": cursos, "areas": dict(areas), "anos": sorted(anos)}


# ======================================================================= Trajetória (evasão e conclusão)
KEEP = ["CO_IES", "NO_IES", "TP_CATEGORIA_ADMINISTRATIVA", "CO_CURSO", "NO_CURSO", "CO_UF", "CO_MUNICIPIO",
        "TP_GRAU_ACADEMICO", "TP_MODALIDADE_ENSINO", "CO_CINE_ROTULO", "NO_CINE_ROTULO", "NU_ANO_INGRESSO",
        "NU_ANO_REFERENCIA", "NU_PRAZO_INTEGRALIZACAO", "QT_INGRESSANTE", "QT_PERMANENCIA", "QT_CONCLUINTE",
        "QT_DESISTENCIA", "QT_FALECIDO", "TAP", "TCA", "TDA"]


def _traj_csv(path: Path) -> Path:
    """Converte (uma vez) a planilha de trajetória em CSV só com o último ano de acompanhamento."""
    cache = path.with_suffix(".ultimo.csv.gz")
    if cache.exists():
        return cache
    import openpyxl  # noqa: PLC0415
    with zipfile.ZipFile(path) as z:
        inner = next(n for n in z.namelist() if n.lower().endswith(".xlsx"))
        tmp = path.parent / "tmp_traj.xlsx"
        with z.open(inner) as src, open(tmp, "wb") as dst:
            while chunk := src.read(1 << 20):
                dst.write(chunk)
    wb = openpyxl.load_workbook(tmp, read_only=True, data_only=True)
    ws = max(wb.worksheets, key=lambda w: w.max_row or 0)
    header, idx, rows, max_ref = None, {}, [], 0
    for r in ws.iter_rows(values_only=True):
        if header is None:
            vals = [str(v).strip().upper() if v is not None else "" for v in r]
            if "CO_CURSO" in vals:
                header = vals
                idx = {c: vals.index(c) for c in KEEP if c in vals}
            continue
        ref = r[idx["NU_ANO_REFERENCIA"]] if "NU_ANO_REFERENCIA" in idx else None
        try:
            ref = int(ref)
        except (TypeError, ValueError):
            continue
        if ref < max_ref:
            continue
        if ref > max_ref:
            max_ref, rows = ref, []
        rows.append([r[i] for i in idx.values()])
    wb.close()
    tmp.unlink(missing_ok=True)
    pd.DataFrame(rows, columns=list(idx)).to_csv(cache, index=False)
    log.info("Trajetória: %d cursos no ano de referência %s", len(rows), max_ref)
    return cache


def load_trajetoria(path: Path | None, curso_map: dict) -> dict:
    if not path:
        return {}
    p = Path(path)
    d = pd.read_csv(p if p.suffix == ".csv" or p.name.endswith(".csv.gz") else _traj_csv(p), dtype=str)
    num = lambda c: pd.to_numeric(d[c].str.replace(",", ".", regex=False), errors="coerce") if c in d else None  # noqa: E731
    for c in ("QT_INGRESSANTE", "QT_CONCLUINTE", "QT_DESISTENCIA", "QT_PERMANENCIA", "TAP", "TCA", "TDA"):
        if c in d:
            d[c] = num(c)
    for c in ("TAP", "TCA", "TDA"):
        if c in d and d[c].max() is not None and d[c].max() <= 1.5:
            d[c] = d[c] * 100
    d = d[d["QT_INGRESSANTE"].fillna(0) >= 10]
    ingresso = int(pd.to_numeric(d["NU_ANO_INGRESSO"], errors="coerce").min()) if "NU_ANO_INGRESSO" in d else None
    ref = int(pd.to_numeric(d["NU_ANO_REFERENCIA"], errors="coerce").max()) if "NU_ANO_REFERENCIA" in d else None
    por_curso, por_ies, por_slug = {}, defaultdict(list), defaultdict(list)
    cat_pub = {"1", "2", "3"}
    for r in d.to_dict("records"):
        co = str(r.get("CO_CURSO", "")).split(".")[0]
        slug = curso_map.get(co) or slugify(str(r.get("NO_CINE_ROTULO", "")))
        x = {"co": co, "curso": _t(r.get("NO_CURSO", "")), "slug": slug, "rotulo": _t(r.get("NO_CINE_ROTULO", "")), "co_ies": str(r.get("CO_IES", "")).split(".")[0],
             "ies": _t(r.get("NO_IES", "")), "publica": str(r.get("TP_CATEGORIA_ADMINISTRATIVA", "")).split(".")[0] in cat_pub,
             "ead": str(r.get("TP_MODALIDADE_ENSINO", "")).split(".")[0] == "2",
             "ingressantes": int(r["QT_INGRESSANTE"]), "tca": r.get("TCA"), "tda": r.get("TDA"), "tap": r.get("TAP")}
        if x["tda"] is None or pd.isna(x["tda"]):
            continue
        por_curso[co] = x
        por_ies[x["co_ies"]].append(x)
        por_slug[slug].append(x)
    resumo = {}
    for slug, lst in por_slug.items():
        n = sum(x["ingressantes"] for x in lst)
        if n < 200:
            continue
        w = lambda k, sub: (sum(x[k] * x["ingressantes"] for x in sub) / s if (s := sum(x["ingressantes"] for x in sub)) else None)  # noqa: E731
        pub = [x for x in lst if x["publica"]]
        pri = [x for x in lst if not x["publica"]]
        resumo[slug] = {"slug": slug, "nome": next((x["rotulo"] for x in lst if x["rotulo"]), slug), "ingressantes": n, "cursos": len(lst),
                        "tca": w("tca", lst), "tda": w("tda", lst), "tap": w("tap", lst),
                        "tda_publica": w("tda", pub) if pub else None, "tda_privada": w("tda", pri) if pri else None,
                        "tda_ead": w("tda", [x for x in lst if x["ead"]]) or None,
                        "lista": sorted([x for x in lst if x["ingressantes"] >= 30], key=lambda x: (x["tda"], -x["ingressantes"]))}
    log.info("Trajetória: %d cursos, %d rótulos com resumo (coorte %s, ref. %s)", len(por_curso), len(resumo), ingresso, ref)
    return {"por_curso": por_curso, "por_ies": dict(por_ies), "resumo": resumo, "ingresso": ingresso, "ref": ref}
