"""Download das fontes públicas com cache em disco (DATA_DIR/raw)."""
from __future__ import annotations

import datetime as dt
import io
import json
import logging
import os
import re
import ssl
import time
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

log = logging.getLogger("faculfora.fetch")
UA = "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/131.0 Safari/537.36"
# download.inep.gov.br serve a cadeia de certificados incompleta (falta o intermediário),
# então para esse host público de dados abertos a verificação é desativada.
INSECURE_HOSTS = {"download.inep.gov.br"}


def _ctx(url: str):
    if urlparse(url).hostname in INSECURE_HOSTS:
        c = ssl.create_default_context()
        c.check_hostname = False
        c.verify_mode = ssl.CERT_NONE
        return c
    return None


def http_get(url: str, timeout: int = 120) -> bytes:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "*/*"})
    last = None
    for attempt in range(3):
        try:
            with urllib.request.urlopen(req, timeout=timeout, context=_ctx(url)) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            log.warning("GET %s falhou (%s), tentativa %d", url, e, attempt + 1)
            time.sleep(3 * (attempt + 1))
    raise RuntimeError(f"Falha ao baixar {url}: {last}")


def download(url: str, dest: Path, timeout: int = 900) -> Path:
    """Baixa para dest se ainda não existir (nome do arquivo versionado pela fonte)."""
    if dest.exists() and dest.stat().st_size > 0:
        return dest
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    log.info("Baixando %s", url)
    with urllib.request.urlopen(req, timeout=timeout, context=_ctx(url)) as r, open(tmp, "wb") as f:
        while True:
            chunk = r.read(1 << 20)
            if not chunk:
                break
            f.write(chunk)
    tmp.rename(dest)
    return dest


def find_links(page_url: str, pattern: str) -> list[str]:
    """Procura URLs (em href ou em qualquer lugar do HTML/JS) que casem com pattern."""
    html = http_get(page_url).decode("utf-8", "replace")
    urls = set(re.findall(r'https?://[^\s"\'<>()]+', html)) | set(re.findall(r'href="([^"]+)"', html))
    return sorted(u for u in urls if re.search(pattern, u, re.I))


# ---------------------------------------------------------------- College Scorecard
SCORECARD_PAGE = "https://collegescorecard.ed.gov/data/"
MIRROR = os.environ.get("SCORECARD_MIRROR", "https://github.com/mrbox-source/faculfora/releases/download/scorecard-data/")
# Usados quando a página (renderizada por JavaScript) não expõe os links no HTML.
SCORECARD_DEFAULT = {
    "Institution": "https://ed-public-download.scorecard.network/downloads/Most-Recent-Cohorts-Institution_11022026.zip",
    "Field-of-Study": "https://ed-public-download.scorecard.network/downloads/Most-Recent-Cohorts-Field-of-Study_10152026.zip",
}


def scorecard_files(raw: Path) -> dict[str, Path]:
    out = {}
    try:
        links = find_links(SCORECARD_PAGE, r"Most-Recent-Cohorts-.*\.zip")
    except Exception as e:  # noqa: BLE001
        log.error("Página do Scorecard indisponível: %s", e)
        links = []
    for kind, pat in (("institution", "Institution"), ("fos", "Field-of-Study")):
        cands = [l for l in links if pat in l and l.startswith("http")]
        cands = sorted(cands, key=lambda u: re.findall(r"_(\d{8})\.zip", u)[-1][4:] + re.findall(r"_(\d{8})\.zip", u)[-1][:4]
                       if re.findall(r"_(\d{8})\.zip", u) else "", reverse=True)
        for url in cands + [SCORECARD_DEFAULT[pat]]:
            try:
                out[kind] = download(url, raw / "scorecard" / url.rsplit("/", 1)[-1])
                break
            except Exception as e:  # noqa: BLE001
                log.error("Scorecard %s: %s", url, e)
        if kind not in out:  # espelho no GitHub (o ed.gov bloqueia IPs fora dos EUA)
            try:
                src = dict(l.split("=", 1) for l in http_get(MIRROR + "SOURCE.txt", timeout=60).decode().split() if "=" in l)
                name = src.get(kind)
                if name:
                    fixed = {"institution": "Most-Recent-Cohorts-Institution.zip", "fos": "Most-Recent-Cohorts-Field-of-Study.zip"}[kind]
                    out[kind] = download(MIRROR + fixed, raw / "scorecard" / name)
                    log.info("Scorecard %s via espelho GitHub (%s)", kind, name)
            except Exception as e:  # noqa: BLE001
                log.error("Espelho Scorecard: %s", e)
        if kind not in out:  # usa a versão mais recente já baixada
            cached = sorted((raw / "scorecard").glob(f"*{pat}*.zip"), key=lambda p: p.stat().st_mtime)
            if cached:
                out[kind] = cached[-1]
    return out


# ---------------------------------------------------------------- College Scorecard API
# O CloudFront do ed.gov bloqueia IPs de datacenter (403) nos zips; a API oficial
# (api.data.gov) funciona. Chave gratuita: https://api.data.gov/signup/
API_URL = "https://api.data.gov/ed/collegescorecard/v1/schools.json"
API_FIELDS = {
    "UNITID": "id", "INSTNM": "school.name", "CITY": "school.city", "STABBR": "school.state",
    "INSTURL": "school.school_url", "PREDDEG": "school.degrees_awarded.predominant",
    "CONTROL": "school.ownership", "CURROPER": "school.operating",
    "ADM_RATE": "latest.admissions.admission_rate.overall",
    "SATVR25": "latest.admissions.sat_scores.25th_percentile.critical_reading",
    "SATVR75": "latest.admissions.sat_scores.75th_percentile.critical_reading",
    "SATMT25": "latest.admissions.sat_scores.25th_percentile.math",
    "SATMT75": "latest.admissions.sat_scores.75th_percentile.math",
    "SAT_AVG": "latest.admissions.sat_scores.average.overall",
    "ACTCM25": "latest.admissions.act_scores.25th_percentile.cumulative",
    "ACTCM75": "latest.admissions.act_scores.75th_percentile.cumulative",
    "UGDS": "latest.student.size", "UGDS_NRA": "latest.student.demographics.race_ethnicity.non_resident_alien",
    "TUITIONFEE_IN": "latest.cost.tuition.in_state", "TUITIONFEE_OUT": "latest.cost.tuition.out_of_state",
    "COSTT4_A": "latest.cost.attendance.academic_year", "C150_4": "latest.completion.completion_rate_4yr_150nt",
    "RET_FT4": "latest.student.retention_rate.four_year.full_time",
    "MD_EARN_WNE_P10": "latest.earnings.10_yrs_after_entry.median",
    "GRAD_DEBT_MDN": "latest.aid.median_debt.completers.overall",
}
FOS_COLS = ["UNITID", "INSTNM", "CONTROL", "CIPCODE", "CIPDESC", "CREDLEV", "IPEDSCOUNT2",
            "EARN_MDN_1YR", "EARN_MDN_4YR", "EARN_MDN_4YR_NAT", "DEBT_ALL_STGP_EVAL_MDN"]


def _g(d, path):
    for k in path.split("."):
        if not isinstance(d, dict):
            return None
        d = d.get(k)
    return d


def scorecard_api(raw: Path, key: str) -> dict[str, Path]:
    import csv
    import zipfile
    folder = raw / "scorecard"
    folder.mkdir(parents=True, exist_ok=True)
    tag = dt.date.today().strftime("%Y%m")
    zi, zf = folder / f"API-Institution_{tag}.zip", folder / f"API-Field-of-Study_{tag}.zip"
    if zi.exists() and zf.exists():
        return {"institution": zi, "fos": zf}
    inst_rows, fos_rows, page, total = [], [], 0, None
    fields = ",".join(list(API_FIELDS.values()) + ["latest.programs.cip_4_digit"])
    while True:
        q = (f"{API_URL}?api_key={key}&school.degrees_awarded.predominant=3&school.operating=1"
             f"&latest.student.size__range=300..&per_page=50&page={page}&fields={fields}")
        for attempt in range(6):
            try:
                j = json.loads(http_get(q, timeout=180))
                break
            except Exception as e:  # noqa: BLE001
                if "429" in str(e):
                    log.warning("API Scorecard: limite de requisições, aguardando 10 min")
                    time.sleep(600)
                elif attempt == 5:
                    raise
        total = j["metadata"]["total"]
        for r in j["results"]:
            inst_rows.append({c: r.get(f) for c, f in API_FIELDS.items()})
            for p in r.get("latest.programs.cip_4_digit") or []:
                fos_rows.append({
                    "UNITID": r.get("id"), "INSTNM": r.get("school.name"), "CONTROL": r.get("school.ownership"),
                    "CIPCODE": p.get("code"), "CIPDESC": p.get("title"), "CREDLEV": _g(p, "credential.level"),
                    "IPEDSCOUNT2": _g(p, "counts.ipeds_awards2"),
                    "EARN_MDN_1YR": _g(p, "earnings.1_yr.overall_median_earnings"),
                    "EARN_MDN_4YR": _g(p, "earnings.4_yr.overall_median_earnings"),
                    "EARN_MDN_4YR_NAT": _g(p, "earnings.4_yr.overall_median_earnings_national"),
                    "DEBT_ALL_STGP_EVAL_MDN": _g(p, "debt.staff_grad_plus.all.eval_inst.median"),
                })
        page += 1
        log.info("API Scorecard: página %d (%d/%d instituições)", page, len(inst_rows), total)
        if page * 50 >= total:
            break
    for path, cols, rows, name in ((zi, list(API_FIELDS), inst_rows, "Most-Recent-Cohorts-Institution.csv"),
                                   (zf, FOS_COLS, fos_rows, "Most-Recent-Cohorts-Field-of-Study.csv")):
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols)
        w.writeheader()
        w.writerows(rows)
        with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
            z.writestr(name, buf.getvalue())
    return {"institution": zi, "fos": zf}


# ---------------------------------------------------------------- INEP
INEP_PAGE = "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-da-educacao-superior"


def inep_zip(raw: Path) -> tuple[Path | None, int | None]:
    try:
        links = find_links(INEP_PAGE, r"microdados.*superior.*\d{4}\.zip")
    except Exception as e:  # noqa: BLE001
        log.error("Página do INEP indisponível: %s", e)
        links = []
    links = sorted(set(links), key=lambda u: re.findall(r"(\d{4})\.zip", u)[0], reverse=True)
    for url in links[:2]:
        year = int(re.findall(r"(\d{4})\.zip", url)[0])
        try:
            return download(url, raw / "inep" / url.rsplit("/", 1)[-1], timeout=1800), year
        except Exception as e:  # noqa: BLE001
            log.error("Falha INEP %s: %s", url, e)
    cached = sorted((raw / "inep").glob("*.zip"))
    if cached:
        y = re.findall(r"(\d{4})\.zip", cached[-1].name)
        return cached[-1], int(y[0]) if y else None
    return None, None


# ---------------------------------------------------------------- BCB PTAX
def ptax(moeda: str = "USD") -> dict:
    hoje = dt.date.today()
    ini = hoje - dt.timedelta(days=12)
    url = (
        "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/odata/"
        "CotacaoMoedaPeriodo(moeda=@moeda,dataInicial=@dataInicial,dataFinalCotacao=@dataFinalCotacao)"
        f"?@moeda='{moeda}'&@dataInicial='{ini:%m-%d-%Y}'&@dataFinalCotacao='{hoje:%m-%d-%Y}'"
        "&$format=json&$select=cotacaoVenda,dataHoraCotacao,tipoBoletim"
    )
    data = json.loads(http_get(url, timeout=60))["value"]
    fech = [v for v in data if v.get("tipoBoletim") == "Fechamento"] or data
    last = fech[-1]
    return {"valor": float(last["cotacaoVenda"]), "data": last["dataHoraCotacao"][:10]}


# ---------------------------------------------------------------- World Bank PPP
def ppp_brasil() -> dict:
    for ind in ("PA.NUS.PRVT.PP", "PA.NUS.PPP"):
        try:
            url = f"https://api.worldbank.org/v2/country/BRA/indicator/{ind}?format=json&mrnev=1"
            j = json.loads(http_get(url, timeout=30))
            row = j[1][0]
            if row.get("value"):
                return {"valor": float(row["value"]), "ano": row["date"], "indicador": ind}
        except Exception as e:  # noqa: BLE001
            log.warning("PPP %s falhou: %s", ind, e)
    return {}


def cached_json(path: Path, fn, fallback):
    """Executa fn(); em caso de erro usa o último valor salvo; senão fallback."""
    try:
        v = fn()
        if v:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(v))
            return v
    except Exception as e:  # noqa: BLE001
        log.error("Falha em %s: %s", path.name, e)
    if path.exists():
        return json.loads(path.read_text())
    return fallback


def fetch_all(data_dir: Path) -> dict:
    raw = data_dir / "raw"
    offline = os.environ.get("FACULFORA_OFFLINE") == "1"
    res: dict = {}
    if offline:
        sc = raw / "scorecard"
        res["scorecard"] = {
            "institution": next(iter(sorted(sc.glob("*Institution*"))), None),
            "fos": next(iter(sorted(sc.glob("*Field-of-Study*"))), None),
        }
        inep = sorted((raw / "inep").glob("*.zip"))
        res["inep"] = (inep[-1], 2024) if inep else (None, None)
    else:
        key = os.environ.get("SCORECARD_API_KEY", "").strip()
        res["scorecard"] = {}
        if key:
            try:
                res["scorecard"] = scorecard_api(raw, key)
            except Exception as e:  # noqa: BLE001
                log.error("API Scorecard falhou: %s", e)
        if not res["scorecard"]:
            res["scorecard"] = scorecard_files(raw)
        res["inep"] = inep_zip(raw)
    fb_usd = {"valor": 5.4, "data": None}
    res["usd"] = fb_usd if offline else cached_json(raw / "ptax_usd.json", lambda: ptax("USD"), fb_usd)
    fb_eur = {"valor": 6.2, "data": None}
    res["eur"] = fb_eur if offline else cached_json(raw / "ptax_eur.json", lambda: ptax("EUR"), fb_eur)
    fb_ppp = {"valor": 2.5, "ano": None, "indicador": None}
    res["ppp"] = fb_ppp if offline else cached_json(raw / "ppp.json", ppp_brasil, fb_ppp)
    return res
