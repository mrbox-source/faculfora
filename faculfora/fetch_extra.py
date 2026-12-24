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
            ok = False
            for u in (url.rstrip("/") + "/@@download/file", url):  # gov.br (Plone) serve o arquivo em /@@download/file
                try:
                    out[kind] = download(u, raw / "sisu" / url.rsplit("/", 1)[-1])
                    ok = True
                    break
                except Exception as e:  # noqa: BLE001
                    log.warning("Sisu %s: %s", u, e)
            if ok:
                break
    repo = Path(__file__).resolve().parent.parent / "data" / "sisu"  # cópia versionada (baixada pelo navegador)
    for kind in ("notas", "vagas"):
        if kind in out:
            continue
        cands = sorted((raw / "sisu").glob("*.xlsx")) + sorted(repo.glob("*.xlsx"))
        cands = [c for c in cands if (("notas" in c.name) == (kind == "notas"))]
        if cands:
            out[kind] = sorted(cands, key=lambda c: c.name)[-1]
            log.info("Sisu %s: usando arquivo local %s", kind, out[kind].name)
    conhecidos = [SISU_REL + n for n in (
        "portal-sisu-sisu-2024-inscricoes-e-notas-de-corte.xlsx", "portal-sisu-2023-2-inscricoes-e-notas-de-corte.xlsx",
        "portal-sisu-sisu-2023-1-inscricoes-e-notas-de-corte.xlsx", "portal-sisu-sisu-2022-2-inscricoes-e-notas-de-corte.xlsx",
        "portal-sisu-inscricoes-e-notas-de-corte-sisu-2022-1.xlsx", "portal-sisu-sisu-2021-2-inscricoes-e-notas-de-corte.xlsx",
        "portal-sisu-sisu-2021-1-inscricoes-e-nota-de-corte.xlsx", "portal-sisu-sisu-2020-2-inscricoes-e-notas-de-corte.xlsx",
        "portal-sisu-sisu-2020-1-inscricoes-e-notas-de-corte.xlsx", "portal-sisu-inscricoes-e-notas-de-corte-sisu-2019-2.xlsx",
        "portal-sisu-inscricoes-e-notas-de-corte-sisu-2019-1.xlsx")]
    out["historico"] = list(dict.fromkeys([l for l in links if re.search(r"inscric\w*-e-notas?-de-corte", l)] + conhecidos))
    return out


def _edicao(nome: str) -> str | None:
    m = re.search(r"(20\d\d)(?:[-_](\d))?", nome)
    if not m:
        return None
    return f"{m.group(1)}/{m.group(2)}" if m.group(2) else m.group(1)


def resumir_sisu(dest):
    """Planilha 'inscrições e notas de corte' -> uma linha por curso/turno (nota AC, nota mínima, vagas, inscritos)."""
    import pandas as pd  # noqa: PLC0415
    xl = pd.ExcelFile(dest)
    sh = next((x for x in xl.sheet_names if re.search(r"inscri|nota", x, re.I) and not re.search(r"dicion", x, re.I)),
              xl.sheet_names[-1])
    d = xl.parse(sh)
    if not any(re.search(r"CO_IES_CURSO|NOTA", str(c), re.I) for c in d.columns):
        for i in range(min(10, len(d))):  # cabeçalho fora da 1ª linha
            if any(re.search(r"CO_IES_CURSO", str(v), re.I) for v in d.iloc[i].values):
                d.columns = d.iloc[i].values
                d = d.iloc[i + 1:]
                break
    col = lambda pat: next((c for c in d.columns if re.search(pat, str(c), re.I)), None)  # noqa: E731
    cco, ctu, cno, cti, cds = col(r"^CO_IES_CURSO$|CO_IES_CURSO"), col(r"TURNO"), col(r"NOTA.?CORTE"), col(r"^TIPO_CONC"), (col(r"^DS_MOD") or col(r"DS_MOD"))
    cva, cin = col(r"QT_VAGAS"), col(r"QT_INSCRI")
    nota = pd.to_numeric(d[cno].astype(str).str.replace(",", ".", regex=False), errors="coerce")
    ac = d[cti].astype(str).str.strip().isin(["AC", "A0"]) if cti else False
    if cds:
        ac = ac | d[cds].astype(str).str.contains("ampla", case=False)
    ctp = col(r"^TP_MOD")
    if ctp:
        ac = ac | (d[ctp].astype(str).str.strip() == "A")
    x = pd.DataFrame({"co": pd.to_numeric(d[cco], errors="coerce"), "turno": d[ctu].astype(str).str.title() if ctu else "",
                      "nota": nota, "ac": ac,
                      "vagas": pd.to_numeric(d[cva], errors="coerce") if cva else 0,
                      "inscritos": pd.to_numeric(d[cin], errors="coerce") if cin else 0}).dropna(subset=["co"])
    g = x.groupby(["co", "turno"])
    r = pd.DataFrame({"nota_ac": x[x["ac"]].groupby(["co", "turno"])["nota"].max(), "nota_min": g["nota"].min(),
                      "vagas": g["vagas"].sum(), "inscritos": g["inscritos"].sum()}).reset_index()
    return r


def sisu_historico(raw: Path, links: list, atual: Path | None) -> Path | None:
    """Notas de corte (ampla concorrência) de todas as edições anteriores publicadas, uma linha por
    curso/turno/edição. Cada planilha é baixada e resumida uma vez só (cache por edição)."""
    import pandas as pd  # noqa: PLC0415
    pasta = raw / "sisu" / "historico"
    pasta.mkdir(parents=True, exist_ok=True)
    feitos = []
    vistos = set()
    for url in links:
        nome = url.rstrip("/").rsplit("/", 1)[-1]
        ed = _edicao(nome)
        if not ed or ed in vistos or (atual and nome == atual.name):
            continue
        vistos.add(ed)
        resumo = pasta / f"{ed.replace('/', '-')}.csv.gz"
        if resumo.exists():
            feitos.append(resumo)
            continue
        dest = pasta / nome
        try:
            try:
                download(url.rstrip("/") + "/@@download/file", dest, timeout=900)
            except Exception:  # noqa: BLE001
                download(url, dest, timeout=900)
            r = resumir_sisu(dest)
            r["edicao"] = ed
            r.to_csv(resumo, index=False)
            feitos.append(resumo)
            log.info("Sisu histórico %s: %d cursos", ed, len(r))
        except Exception as e:  # noqa: BLE001
            log.warning("Sisu histórico %s: %s", ed, e)
        finally:
            dest.unlink(missing_ok=True)
    return pasta if feitos else None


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
    out = {}
    tag = dt.date.today().strftime("%Y%m")
    kinds = (("courses", r"courses"), ("institutions", r"institutions"), ("locations", r"course locations"))
    try:
        meta = json.loads(http_get("https://data.gov.au/data/api/3/action/package_show?id=cricos"))
        for res in meta["result"]["resources"]:
            name = res.get("name", "").strip().lower()
            fmt = (res.get("format") or "").lower()
            if "csv" not in name and fmt != "csv":
                continue
            for kind, pat in kinds:
                if kind not in out and re.fullmatch(r"cricos " + pat + r"(\.csv)?", name):
                    try:
                        out[kind] = download(res["url"], raw / "cricos" / f"{kind}_{tag}.csv")
                    except Exception as e:  # noqa: BLE001
                        log.warning("CRICOS %s: %s", kind, e)
    except Exception as e:  # noqa: BLE001
        log.warning("CRICOS: %s", e)
    for kind, _ in kinds:  # sem download novo: usa a cópia mais recente já baixada
        if kind not in out:
            old = sorted((raw / "cricos").glob(f"{kind}_*.csv"))
            if old:
                out[kind] = old[-1]
                log.info("CRICOS %s: usando cópia local %s", kind, old[-1].name)
    return out


# ------------------------------------------------------------------ CAPES (pós-graduação stricto sensu)
CAPES_PKG = "2021-a-2024-programas-da-pos-graduacao-stricto-sensu-no-brasil"


def capes(raw: Path):
    """CSV mais recente de programas de pós-graduação (dados abertos CAPES); usa a cópia local se falhar."""
    pasta = raw / "capes"
    pasta.mkdir(parents=True, exist_ok=True)
    try:
        meta = json.loads(http_get(f"https://dadosabertos.capes.gov.br/api/3/action/package_show?id={CAPES_PKG}", timeout=60))
        res = [r for r in meta["result"]["resources"]
               if (r.get("format") or "").lower() == "csv" and re.search(r"prog-(\d{4})", r.get("url", ""))]
        res.sort(key=lambda r: re.search(r"prog-(\d{4})", r["url"]).group(1))
        if res:
            url = res[-1]["url"]
            dest = pasta / url.rsplit("/", 1)[-1]
            if not dest.exists():
                download(url, dest, timeout=300)
    except Exception as e:  # noqa: BLE001
        log.warning("CAPES: %s", e)
    arqs = sorted(pasta.glob("*prog-*.csv"))
    return arqs[-1] if arqs else None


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
        "sisu": _sisu_com_historico(raw),
        "indicadores": _try("CPC/IGC", inep_indicadores, raw) or {},
        "enem": _try("ENEM", enem, raw),
        "caged": _try("CAGED", caged, raw, cbo_keep, int(os.environ.get("CAGED_MESES", "6"))),
        "infocursos": _try("InfoCursos", infocursos, raw) or (None, None),
        "statcan": _try("StatCan", statcan, raw),
        "cricos": _try("CRICOS", cricos, raw) or {},
        "capes": _try("CAPES", capes, raw),
        "uis": _try("UIS", uis_brasileiros, raw) or [],
    }


def _sisu_com_historico(raw: Path) -> dict:
    f = _try("Sisu", sisu, raw) or {}
    f["historico_dir"] = _try("Sisu histórico", sisu_historico, raw, f.get("historico") or [], f.get("notas"))
    return f


def _offline(raw: Path) -> dict:
    g = lambda pat: next(iter(sorted(raw.glob(pat))), None)  # noqa: E731
    uis = raw / "uis_brasileiros.json"
    return {
        "sisu": {**{k: v for k, v in (("notas", g("sisu/*notas*.xlsx")), ("vagas", g("sisu/*vagas*.xlsx"))) if v},
                 "historico_dir": raw / "sisu" / "historico" if (raw / "sisu" / "historico").exists() else None},
        "indicadores": {k: v for k, v in (("cpc", g("indicadores/CPC_*.xlsx")), ("igc", g("indicadores/IGC_*.xlsx"))) if v},
        "enem": g("enem/*.zip"),
        "caged": raw / "caged" if (raw / "caged").exists() else None,
        "infocursos": (g("infocursos/*.xlsx"), 2026),
        "statcan": g("statcan/*.zip"),
        "capes": g("capes/*prog-*.csv"),
        "cricos": {k: v for k, v in (("courses", g("cricos/courses*.csv")), ("institutions", g("cricos/institutions*.csv")),
                                     ("locations", g("cricos/locations*.csv"))) if v},
        "uis": json.loads(uis.read_text()).get("records", []) if uis.exists() else [],
    }
