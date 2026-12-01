"""Envio IndexNow a partir da VPS (o envio pelos Cloudflare Workers recebe 429).

Para cada host em INDEXNOW_HOSTS lê robots.txt -> sitemaps, compara com o estado salvo
(url -> lastmod) e envia só as URLs novas ou alteradas, em lotes, para api.indexnow.org.
A chave precisa estar publicada em https://<host>/<INDEXNOW_KEY>.txt.

Uso: python -m faculfora.indexnow            (um ciclo)
     python -m faculfora.indexnow --loop     (a cada INDEXNOW_SECONDS)
"""
from __future__ import annotations

import gzip
import json
import logging
import os
import re
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("faculfora.indexnow")
ENDPOINT = os.environ.get("INDEXNOW_ENDPOINT", "https://api.indexnow.org/indexnow")
UA = "faculfora-indexnow/1.0"
RE_ENTRY = re.compile(r"<(url|sitemap)>(.*?)</\1>", re.S)
RE_LOC = re.compile(r"<loc>\s*([^<\s]+)\s*</loc>")
RE_LM = re.compile(r"<lastmod>\s*([^<\s]+)\s*</lastmod>")


def _get(url: str, timeout: int = 60) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            data = r.read()
    except Exception as e:  # noqa: BLE001
        log.warning("GET %s falhou: %s", url, e)
        return ""
    if data[:2] == b"\x1f\x8b":
        data = gzip.decompress(data)
    return data.decode("utf-8", "replace")


def coletar(host: str, max_sitemaps: int = 200) -> dict[str, str]:
    robots = _get(f"https://{host}/robots.txt")
    fila = re.findall(r"(?im)^\s*sitemap:\s*(\S+)", robots) or [f"https://{host}/sitemap.xml"]
    fila = [(u, 0) for u in fila]
    vistos, urls = set(), {}
    while fila and len(vistos) < max_sitemaps:
        u, d = fila.pop(0)
        if u in vistos:
            continue
        vistos.add(u)
        for kind, body in RE_ENTRY.findall(_get(u)):
            m = RE_LOC.search(body)
            if not m:
                continue
            loc = m.group(1).replace("&amp;", "&")
            if kind == "sitemap":
                if d < 3:
                    fila.append((loc, d + 1))
            elif urllib.parse.urlsplit(loc).hostname == host:
                lm = RE_LM.search(body)
                urls[loc] = lm.group(1) if lm else ""
    return urls


def enviar(host: str, key: str, lote: list[str]) -> tuple[int, str]:
    body = json.dumps({"host": host, "key": key, "keyLocation": f"https://{host}/{key}.txt",
                       "urlList": lote}).encode()
    req = urllib.request.Request(ENDPOINT, data=body, method="POST",
                                 headers={"Content-Type": "application/json; charset=utf-8",
                                          "User-Agent": UA})
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return r.status, r.read(300).decode("utf-8", "replace")
    except urllib.error.HTTPError as e:
        return e.code, e.read(300).decode("utf-8", "replace")
    except Exception as e:  # noqa: BLE001
        return 0, str(e)


def ciclo(state_dir: Path) -> list[dict]:
    key = os.environ.get("INDEXNOW_KEY", "").strip()
    if not key:
        log.info("INDEXNOW_KEY não definido; nada a fazer")
        return []
    site = urllib.parse.urlsplit(os.environ.get("SITE_URL", "https://faculfora.com.br")).hostname
    hosts = [h.strip() for h in os.environ.get("INDEXNOW_HOSTS", site).split(",") if h.strip()]
    lote_max = int(os.environ.get("INDEXNOW_BATCH", "1000"))
    por_ciclo = int(os.environ.get("INDEXNOW_MAX_PER_RUN", "5000"))
    state_dir.mkdir(parents=True, exist_ok=True)
    res = []
    for host in hosts:
        sp = state_dir / f"{host}.json"
        try:
            seen = json.loads(sp.read_text())
        except Exception:  # noqa: BLE001
            seen = {}
        atual = coletar(host)
        pend = [u for u, lm in atual.items() if seen.get(u) != lm]
        pend.sort(key=lambda u: u.rstrip("/").count("/"))  # páginas de topo primeiro
        enviados, status, msg = 0, None, ""
        for i in range(0, min(len(pend), por_ciclo), lote_max):
            lote = pend[i:i + lote_max]
            status, msg = enviar(host, key, lote)
            if status not in (200, 202):
                break
            for u in lote:
                seen[u] = atual[u]
            enviados += len(lote)
            tmp = sp.with_suffix(".tmp")
            tmp.write_text(json.dumps(seen, separators=(",", ":")))
            os.replace(tmp, sp)
            time.sleep(2)
        r = {"host": host, "total": len(atual), "pendentes": len(pend), "enviados": enviados,
             "status": status, "msg": msg.strip()[:120], "em": time.strftime("%Y-%m-%dT%H:%M:%S")}
        log.info("IndexNow %s", r)
        res.append(r)
    (state_dir / "status.json").write_text(json.dumps(res, ensure_ascii=False, indent=1))
    return res


def main() -> int:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    state_dir = Path(os.environ.get("DATA_DIR", "data")).resolve() / "indexnow"
    if "--loop" in sys.argv:
        time.sleep(int(os.environ.get("INDEXNOW_DELAY", "300")))
        while True:
            try:
                ciclo(state_dir)
            except Exception:  # noqa: BLE001
                log.exception("ciclo IndexNow falhou")
            time.sleep(int(os.environ.get("INDEXNOW_SECONDS", "3600")))
    ciclo(state_dir)
    return 0


if __name__ == "__main__":
    sys.exit(main())
