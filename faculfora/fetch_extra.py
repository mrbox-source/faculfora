"""Download das fontes adicionais (grupos 1 e 2). Cada função falha de forma isolada:
se uma fonte estiver fora do ar, o resto do site continua sendo gerado."""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import urllib.request
from pathlib import Path

from .fetch import download, find_links, http_get

log = logging.getLogger("faculfora.fetch_extra")


def _try(name, fn, *a):
    try:
        return fn(*a)
    except Exception as e:  # noqa: BLE001
        log.error("%s falhou: %s", name, e)
        return None


def _latest(urls: list[str]) -> list[str]:
    def year(u):
        y = re.findall(r"(20\d\d)", u.rsplit("/", 1)[-1])
        return int(y[0]) if y else 0
    return sorted(set(urls), key=year, reverse=True)


# ------------------------------------------------------------------ Sisu (MEC)
SISU_DOCS = "https://www.gov.br/mec/pt-br/sisu/documentos"


SISU_REL = "https://www.gov.br/mec/pt-br/assuntos/es/sisu/relatorios/"


def sisu(raw: Path) -> dict:
    try:
        links = find_links(SISU_DOCS, r"\.xlsx")
    except Exception as e:  # noqa: BLE001
        log.warning("Página de documentos do Sisu: %s", e)
        links = []
    log.info("Sisu: %d planilhas encontradas na página do MEC", len(links))
    if not links:
        try:
            h = http_get(SISU_DOCS).decode("utf-8", "replace")
            log.info("Sisu: página com %d bytes; título: %s", len(h), (re.findall(r"<title>(.*?)</title>", h, re.S) or ["?"])[0][:80])
        except Exception as e:  # noqa: BLE001
            log.info("Sisu: página inacessível (%s)", e)
    y0 = dt.date.today().year
    for y in range(y0, y0 - 3, -1):  # padrões conhecidos dos nomes de arquivo
        links += [f"{SISU_REL}portal-sisu-sisu-{y}-inscricoes-e-notas-de-corte.xlsx",
                  f"{SISU_REL}portal-sisu-{y}-vagas-ofertadas.xlsx"]
    out = {}
    for kind, pat in (("notas", r"inscricoes-e-notas-de-corte"), ("vagas", r"vagas-ofertadas\.xlsx")):
        for url in _latest([l for l in links if re.search(pat, l) and "semestre" not in l]):
            try:
                out[kind] = download(url, raw / "sisu" / url.rsplit("/", 1)[-1])
                break
            except Exception as e:  # noqa: BLE001
                log.warning("Sisu %s: %s", url, e)
    repo = Path(__file__).resolve().parent.parent / "data" / "sisu"  # cópia versionada (baixada pelo navegador)
    for kind in ("notas", "vagas"):
        if kind in out:
            continue
        cands = sorted((raw / "sisu").glob("*.xlsx")) + sorted(repo.glob("*.xlsx"))
        cands = [c for c in cands if (("notas" in c.name) == (kind == "notas"))]
        if cands:
            out[kind] = sorted(cands, key=lambda c: c.name)[-1]
            log.info("Sisu %s: usando arquivo local %s", kind, out[kind].name)
    return out


# ------------------------------------------------------------------ INEP: CPC / IGC
INDIC = "https://download.inep.gov.br/educacao_superior/indicadores/resultados/{y}/{n}_{y}.xlsx"


def inep_indicadores(raw: Path) -> dict:
    """IGC: edição mais recente. CPC: as três edições mais recentes (o Enade avalia cada
    área a cada três anos, então só juntando o ciclo completo todos os cursos aparecem)."""
    out = {"cpc_lista": []}
    for kind in ("CPC", "IGC"):
        for y in range(dt.date.today().year, 2018, -1):
            got = None
            for n in (kind, kind.lower()):
                try:
                    got = download(INDIC.format(y=y, n=n), raw / "indicadores" / f"{kind}_{y}.xlsx")
                    break
                except Exception:  # noqa: BLE001
                    continue
            if not got:
                continue
            if kind == "IGC":
                out["igc"], out["igc_ano"] = got, y
                break
            out["cpc_lista"].append((y, got))
            out.setdefault("cpc", got)
            out.setdefault("cpc_ano", y)
            if len(out["cpc_lista"]) >= 3:
                break
    return out


# ------------------------------------------------------------------ ENEM
ENEM_PAGE = "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/enem"


def enem(raw: Path):
    links = [l for l in find_links(ENEM_PAGE, r"microdados_enem_\d{4}\.zip")]
    for url in _latest(links)[:2]:
        dest = raw / "enem" / url.rsplit("/", 1)[-1]
        try:
            p = download(url, dest, timeout=3600)
            for old in (raw / "enem").glob("microdados_enem_*.zip"):
                if old != p:
                    old.unlink()
            return p
        except Exception as e:  # noqa: BLE001
            log.warning("ENEM %s: %s", url, e)
    cached = sorted((raw / "enem").glob("microdados_enem_*.zip"))
    return cached[-1] if cached else None


# ------------------------------------------------------------------ Novo CAGED (salários de admissão)
CAGED_FTP = "ftp://ftp.mtps.gov.br/pdet/microdados/NOVO%20CAGED/"


def _ftp_list(url: str) -> list[str]:
    with urllib.request.urlopen(url, timeout=120) as r:
        txt = r.read().decode("latin-1", "replace")
    return [line.split()[-1] for line in txt.splitlines() if line.strip()]


def caged(raw: Path, cbo_keep: set[str], months: int = 12) -> Path | None:
    """Baixa os últimos `months` meses do Novo CAGED e guarda só as admissões das
    famílias CBO de interesse (arquivo pequeno por mês, em cache)."""
    import py7zr  # noqa: PLC0415
    import pandas as pd  # noqa: PLC0415

    folder = raw / "caged"
    folder.mkdir(parents=True, exist_ok=True)
    years = sorted([y for y in _ftp_list(CAGED_FTP) if re.fullmatch(r"20\d\d", y)], reverse=True)[:2]
    comps = []
    for y in years:
        comps += [m for m in _ftp_list(f"{CAGED_FTP}{y}/") if re.fullmatch(r"20\d{4}", m)]
    comps = sorted(set(comps), reverse=True)[:months]
    for comp in comps:
        cache = folder / f"adm2_{comp}.csv.gz"
        base = folder / f"base_{comp}.csv.gz"
        if cache.exists() and base.exists():
            continue
        files = _ftp_list(f"{CAGED_FTP}{comp[:4]}/{comp}/")
        mov = next((f for f in files if f.upper().startswith("CAGEDMOV")), None)
        if not mov:
            continue
        z = folder / mov
        with urllib.request.urlopen(f"{CAGED_FTP}{comp[:4]}/{comp}/{mov}", timeout=1800) as r, open(z, "wb") as f:
            while chunk := r.read(1 << 20):
                f.write(chunk)
        tmp = folder / "tmp"
        with py7zr.SevenZipFile(z) as a:
            a.extractall(tmp)
        txt = next(tmp.rglob("*.txt"))
        parts, bases = [], []
        for ch in pd.read_csv(txt, sep=";", dtype=str, chunksize=500_000, encoding="utf-8", encoding_errors="replace"):
            ch.columns = [_norm(c) for c in ch.columns]
            ch = ch[ch["saldomovimentacao"] == "1"]
            sal = pd.to_numeric(ch["salario"].str.replace(",", ".", regex=False), errors="coerce")
            hrs = pd.to_numeric(ch["horascontratuais"].str.replace(",", ".", regex=False), errors="coerce")
            ok = (sal >= 500) & (sal <= 150000) & (hrs >= 30)
            if "unidadesalariocodigo" in ch.columns:
                ok &= ch["unidadesalariocodigo"].isin(["5", "05"])
            grau = ch["graudeinstrucao"] if "graudeinstrucao" in ch.columns else pd.Series("", index=ch.index)
            mun = ch["municipio"] if "municipio" in ch.columns else pd.Series("", index=ch.index)
            # referência: admissões de quem tem ensino médio completo (7) ou superior completo (9), todas as ocupações
            for g in ("7", "9"):
                sel = ok & (grau == g)
                if sel.any():
                    bases.append(pd.DataFrame({"grau": g, "salario": sal[sel]}).sample(frac=0.2, random_state=1))
            cbo4 = ch["cbo2002ocupacao"].str[:4]
            keep = ok & cbo4.isin(cbo_keep)
            parts.append(pd.DataFrame({"cbo4": cbo4[keep], "uf": ch["uf"][keep], "municipio": mun[keep],
                                       "grau": grau[keep], "salario": sal[keep]}))
        pd.concat(parts).to_csv(cache, index=False)
        (pd.concat(bases) if bases else pd.DataFrame(columns=["grau", "salario"])).to_csv(base, index=False)
        z.unlink()
        for p in sorted(tmp.rglob("*"), reverse=True):
            p.unlink() if p.is_file() else p.rmdir()
        tmp.rmdir()
        log.info("CAGED %s processado", comp)
    keep = sorted(folder.glob("adm2_*.csv.gz"), reverse=True)
    for old in keep[months:] + sorted(folder.glob("base_*.csv.gz"), reverse=True)[months:] + list(folder.glob("adm_*.csv.gz")):
        if keep or not old.name.startswith("adm_"):
            old.unlink()
    return folder if keep or list(folder.glob("adm_*.csv.gz")) else None


def _norm(s: str) -> str:
    import unicodedata  # noqa: PLC0415
    return unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()


# ------------------------------------------------------------------ Portugal: InfoCursos
def infocursos(raw: Path):
    for y in range(dt.date.today().year, dt.date.today().year - 3, -1):
        url = f"https://infocursos.medu.pt/Infocursos_{y}.xlsx"
        try:
            return download(url, raw / "infocursos" / f"Infocursos_{y}.xlsx"), y
        except Exception:  # noqa: BLE001
            continue
    cached = sorted((raw / "infocursos").glob("*.xlsx"))
    return (cached[-1], int(re.findall(r"\d{4}", cached[-1].name)[0])) if cached else (None, None)


# ------------------------------------------------------------------ Canadá: Statistics Canada
def statcan(raw: Path):
    url = "https://www150.statcan.gc.ca/n1/tbl/csv/37100005-eng.zip"
    dest = raw / "statcan" / f"37100005_{dt.date.today():%Y%m}.zip"
    try:
        return download(url, dest)
    except Exception as e:  # noqa: BLE001
        log.warning("StatCan: %s", e)
        cached = sorted((raw / "statcan").glob("*.zip"))
        return cached[-1] if cached else None


# ------------------------------------------------------------------ Austrália: CRICOS
def cricos(raw: Path) -> dict:
    meta = json.loads(http_get("https://data.gov.au/data/api/3/action/package_show?id=cricos"))
    out = {}
    tag = dt.date.today().strftime("%Y%m")
    for res in meta["result"]["resources"]:
        name = res.get("name", "")
        for kind, label in (("courses", "CRICOS Courses.csv"), ("institutions", "CRICOS Institutions.csv"),
                            ("locations", "CRICOS Course Locations.csv")):
            if name.strip() == label:
                out[kind] = download(res["url"], raw / "cricos" / f"{kind}_{tag}.csv")
    return out


# ------------------------------------------------------------------ UNESCO UIS
def uis_brasileiros(raw: Path):
    url = ("https://api.uis.unesco.org/api/public/data/indicators?indicator=26508&start=2015"
           "&geoUnitType=NATIONAL&indicatorMetadata=false")
    dest = raw / "uis_brasileiros.json"
    try:
        data = json.loads(http_get(url, timeout=120))
        dest.write_text(json.dumps(data))
    except Exception as e:  # noqa: BLE001
        log.warning("UIS: %s", e)
        if not dest.exists():
            return None
        data = json.loads(dest.read_text())
    return data.get("records", [])


def fetch_extra(raw: Path, cbo_keep: set[str]) -> dict:
    import os  # noqa: PLC0415
    if os.environ.get("FACULFORA_OFFLINE") == "1":
        return _offline(raw)
    return {
        "sisu": _try("Sisu", sisu, raw) or {},
        "indicadores": _try("CPC/IGC", inep_indicadores, raw) or {},
        "enem": _try("ENEM", enem, raw),
        "caged": _try("CAGED", caged, raw, cbo_keep, int(os.environ.get("CAGED_MESES", "6"))),
        "infocursos": _try("InfoCursos", infocursos, raw) or (None, None),
        "statcan": _try("StatCan", statcan, raw),
        "cricos": _try("CRICOS", cricos, raw) or {},
        "uis": _try("UIS", uis_brasileiros, raw) or [],
    }


def _offline(raw: Path) -> dict:
    g = lambda pat: next(iter(sorted(raw.glob(pat))), None)  # noqa: E731
    uis = raw / "uis_brasileiros.json"
    return {
        "sisu": {k: v for k, v in (("notas", g("sisu/*notas*.xlsx")), ("vagas", g("sisu/*vagas*.xlsx"))) if v},
        "indicadores": {k: v for k, v in (("cpc", g("indicadores/CPC_*.xlsx")), ("igc", g("indicadores/IGC_*.xlsx"))) if v},
        "enem": g("enem/*.zip"),
        "caged": raw / "caged" if (raw / "caged").exists() else None,
        "infocursos": (g("infocursos/*.xlsx"), 2026),
        "statcan": g("statcan/*.zip"),
        "cricos": {k: v for k, v in (("courses", g("cricos/courses*.csv")), ("institutions", g("cricos/institutions*.csv")),
                                     ("locations", g("cricos/locations*.csv"))) if v},
        "uis": json.loads(uis.read_text()).get("records", []) if uis.exists() else [],
    }
