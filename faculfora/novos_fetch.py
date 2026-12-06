"""Download das fontes dos serviços novos (Enade/IDD, trajetória/evasão, municípios IBGE,
espera de visto dos EUA). Cada função falha de forma isolada."""
from __future__ import annotations

import datetime as dt
import json
import logging
import re
import ssl
import urllib.request
from pathlib import Path

from .fetch import UA, download, http_get

log = logging.getLogger("faculfora.novos_fetch")

INEP_RES = "https://download.inep.gov.br/educacao_superior/indicadores/resultados/{y}/{n}_{y}.xlsx"
TRAJ = "https://download.inep.gov.br/informacoes_estatisticas/indicadores_educacionais/indicadores_trajetoria_es_{a}-{b}.zip"
IBGE_MUN = "https://servicodados.ibge.gov.br/api/v1/localidades/municipios?view=nivelado"
VISA_URLS = [
    "https://travel.state.gov/content/travel/en/us-visas/visa-information-resources/global-visa-wait-times.html",
    "https://travel.state.gov/content/travel/resources/database/database.getVisaWaitTimes.html?cid=P142&aid=VisaWaitTimesHomePage",
]
POSTOS_BR = {"brasilia": "Brasília", "rio de janeiro": "Rio de Janeiro", "sao paulo": "São Paulo",
             "recife": "Recife", "porto alegre": "Porto Alegre"}


def enade(raw: Path) -> list[tuple[int, str, Path]]:
    """Conceito Enade e IDD das três edições mais recentes publicadas."""
    out, anos = [], []
    for y in range(dt.date.today().year, 2017, -1):
        got = {}
        for kind, names in (("enade", ("conceito_enade", "Conceito_Enade")), ("idd", ("IDD", "idd"))):
            for n in names:
                try:
                    got[kind] = download(INEP_RES.format(y=y, n=n), raw / "enade" / f"{kind}_{y}.xlsx")
                    break
                except Exception:  # noqa: BLE001
                    continue
        if "enade" in got:
            anos.append(y)
            out += [(y, k, p) for k, p in got.items()]
        if len(anos) >= 3:
            break
    return out


def trajetoria(raw: Path) -> Path | None:
    """Indicadores de trajetória por curso: a coorte de 10 anos mais recente (a de ingresso mais antigo
    permite ver a conclusão de cursos longos)."""
    hoje = dt.date.today().year
    for b in range(hoje, hoje - 4, -1):
        a = b - 9
        dest = raw / "trajetoria" / f"trajetoria_{a}_{b}.zip"
        try:
            return download(TRAJ.format(a=a, b=b), dest, timeout=3600)
        except Exception:  # noqa: BLE001
            continue
    return None


def ibge_municipios(raw: Path) -> dict:
    dest = raw / "ibge_municipios.json"
    if dest.exists() and dest.stat().st_size > 100_000:
        data = json.loads(dest.read_text())
    else:
        data = json.loads(http_get(IBGE_MUN, timeout=120))
        dest.write_text(json.dumps(data, ensure_ascii=False))
    out = {}
    for m in data:
        co = str(m.get("municipio-id") or m.get("id") or "")
        if co:
            out[co[:6]] = {"nome": m.get("municipio-nome") or m.get("nome"), "uf": m.get("UF-sigla")}
    return out


def _parse_espera(html: str) -> dict:
    """Extrai da tabela oficial as linhas dos cinco postos consulares no Brasil."""
    txt = re.sub(r"<script.*?</script>", " ", html, flags=re.S | re.I)
    rows = re.findall(r"<tr[^>]*>(.*?)</tr>", txt, flags=re.S | re.I)
    import unicodedata  # noqa: PLC0415
    norm = lambda s: unicodedata.normalize("NFKD", s).encode("ascii", "ignore").decode().lower().strip()  # noqa: E731
    out = {}
    for r in rows:
        cells = [re.sub(r"\s+", " ", re.sub(r"<[^>]+>", " ", c)).strip()
                 for c in re.findall(r"<t[dh][^>]*>(.*?)</t[dh]>", r, flags=re.S | re.I)]
        if len(cells) < 3:
            continue
        nome = norm(cells[0])
        for k, v in POSTOS_BR.items():
            if nome.startswith(k):
                out[v] = cells[1:6]
    m = re.search(r"Last updated:?\s*([0-9]{1,2}-[A-Za-z]{3,9}-[0-9]{4})", txt)
    return {"postos": out, "atualizado": m.group(1) if m else None} if out else {}


def visto_eua(raw: Path) -> dict:
    """Tempo de espera por entrevista nos consulados dos EUA no Brasil (Departamento de Estado).
    Guarda o último resultado válido; se a fonte bloquear o acesso, devolve o cache."""
    dest = raw / "visto_eua.json"
    ctx = ssl.create_default_context()
    for url in VISA_URLS:
        try:
            req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept": "text/html,*/*"})
            with urllib.request.urlopen(req, timeout=60, context=ctx) as r:
                html = r.read().decode("utf-8", "replace")
            d = _parse_espera(html)
            if d:
                d["coletado"] = dt.date.today().isoformat()
                d["fonte"] = url
                dest.write_text(json.dumps(d, ensure_ascii=False))
                return d
            log.warning("Visto EUA: tabela não encontrada em %s", url)
        except Exception as e:  # noqa: BLE001
            log.warning("Visto EUA: %s falhou: %s", url, e)
    if dest.exists():
        return json.loads(dest.read_text())
    return {}


def fetch_novos(raw: Path) -> dict:
    import os  # noqa: PLC0415
    from .fetch_extra import _try  # noqa: PLC0415
    if os.environ.get("FACULFORA_OFFLINE") == "1":
        g = lambda pat: sorted(raw.glob(pat))  # noqa: E731
        en = [(int(re.search(r"(\d{4})", p.name).group(1)), p.name.split("_")[0], p) for p in g("enade/*.xlsx")]
        tr = g("trajetoria/*.zip") or g("trajetoria/*.csv")
        mun = raw / "ibge_municipios.json"
        return {"enade": en, "trajetoria": tr[-1] if tr else None,
                "municipios": _try("IBGE", ibge_municipios, raw) if mun.exists() else {},
                "visto": json.loads((raw / "visto_eua.json").read_text()) if (raw / "visto_eua.json").exists() else {}}
    return {
        "enade": _try("Enade/IDD", enade, raw) or [],
        "trajetoria": _try("Trajetória", trajetoria, raw),
        "municipios": _try("IBGE municípios", ibge_municipios, raw) or {},
        "visto": _try("Visto EUA", visto_eua, raw) or {},
    }
