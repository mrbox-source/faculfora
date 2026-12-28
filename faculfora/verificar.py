"""Verificação pós-publicação: consulta TODAS as URLs da sitemap no servidor local (nginx) e uma
amostra pelo endereço público (Cloudflare), e corrige o que não responde bem.

Correções automáticas:
- 404/410: a URL sai da sitemap e ganha um redirecionamento para a página-mãe existente;
- 3xx: a sitemap passa a apontar para o destino final (ou a URL sai, se o destino não responder 200);
- 5xx/timeout: nova tentativa; se persistir, a URL sai da sitemap até a próxima publicação;
- 200 sem canonical própria ou com noindex: sai da sitemap.
Relatório em /status/verificacao.json. Uso: python -m faculfora.verificar"""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import random
import re
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .auditoria import _existe, _stub

log = logging.getLogger("faculfora.verificar")
SITE = os.environ.get("SITE_URL", "https://faculfora.com.br").rstrip("/")
LOCAL = os.environ.get("VERIFICAR_LOCAL", "http://127.0.0.1:8000")
HOST = SITE.split("://", 1)[1]


class _SemRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):  # noqa: D401
        return None


_opener = urllib.request.build_opener(_SemRedirect)


def _get(base: str, path: str, host: bool, tentativas: int = 3) -> dict:
    url = base + path
    for i in range(tentativas):
        req = urllib.request.Request(url, headers={"User-Agent": "FaculforaVerificador/1.0", **({"Host": HOST} if host else {})})
        try:
            with _opener.open(req, timeout=20) as r:
                corpo = r.read(200_000).decode("utf-8", "replace")
                return {"status": r.status, "corpo": corpo, "xrobots": r.headers.get("X-Robots-Tag") or ""}
        except urllib.error.HTTPError as e:
            if e.code in (301, 302, 307, 308):
                return {"status": e.code, "location": e.headers.get("Location", "")}
            if e.code >= 500 and i + 1 < tentativas:
                time.sleep(2 * (i + 1))
                continue
            return {"status": e.code}
        except Exception as e:  # noqa: BLE001
            if i + 1 < tentativas:
                time.sleep(2 * (i + 1))
                continue
            return {"status": 0, "erro": str(e)[:120]}
    return {"status": 0}


def _avaliar(path: str, r: dict) -> str | None:
    st = r["status"]
    if st == 200:
        c = r.get("corpo", "")
        if '<meta name="robots" content="noindex' in c or "noindex" in r.get("xrobots", ""):
            return "noindex"
        m = re.search(r'<link rel="canonical" href="([^"]+)"', c)
        if m and m.group(1) != SITE + path:
            return "canonical_diferente"
        if 'http-equiv="refresh"' in c[:800]:
            return "redirecionamento_html"
        return None
    if st in (301, 302, 307, 308):
        return "redirecionamento"
    if st in (404, 410):
        return "nao_encontrada"
    if st >= 500 or st == 0:
        return "erro_servidor"
    return f"http_{st}"


def verificar(www: Path, workers: int = 16, amostra_publica: int = 300) -> dict:
    www = www.resolve()
    mapas = sorted(www.glob("sitemap-*.xml"))
    urls = []
    for m in mapas:
        urls += [u.replace(SITE, "") or "/" for u in re.findall(r"<loc>(.*?)</loc>", m.read_text(encoding="utf-8"))]
    t0 = time.time()
    with ThreadPoolExecutor(workers) as ex:
        res = dict(zip(urls, ex.map(lambda p: _get(LOCAL, p, True), urls)))
    problemas = {p: (_avaliar(p, r), r) for p, r in res.items()}
    problemas = {p: v for p, v in problemas.items() if v[0]}
    # amostra pelo endereço público (CDN): detecta erros de Cloudflare/HTTPS
    pub = random.sample(urls, min(amostra_publica, len(urls)))
    with ThreadPoolExecutor(8) as ex:
        res_pub = dict(zip(pub, ex.map(lambda p: _get(SITE, p, False), pub)))
    pub_ruins = {p: r["status"] for p, r in res_pub.items() if r["status"] != 200}

    # correções
    remover, trocar, stubs = set(), {}, 0
    for p, (tipo, r) in problemas.items():
        if tipo == "redirecionamento":
            loc = r.get("location", "")
            dest = loc.replace(SITE, "") if loc.startswith(SITE) or loc.startswith("/") else None
            if dest and dest != p and _get(LOCAL, dest, True)["status"] == 200:
                trocar[p] = dest
            else:
                remover.add(p)
        elif tipo == "nao_encontrada":
            remover.add(p)
            if not _existe(www, p) and p.endswith("/") and ".." not in p:
                mae = p.rstrip("/").rsplit("/", 1)[0] + "/"
                while mae != "/" and not _existe(www, mae):
                    mae = mae.rstrip("/").rsplit("/", 1)[0] + "/"
                try:
                    (www / p.strip("/")).mkdir(parents=True, exist_ok=True)
                    (www / p.strip("/") / "index.html").write_text(_stub(mae), encoding="utf-8")
                    stubs += 1
                except Exception as e:  # noqa: BLE001
                    log.warning("stub %s: %s", p, e)
        else:  # noindex, canonical divergente, refresh, erro persistente
            remover.add(p)
    if remover or trocar:
        vistos = set()
        for m in mapas:
            x = m.read_text(encoding="utf-8")

            def sub(mt):
                p = mt.group(2).replace(SITE, "") or "/"
                if p in remover:
                    return ""
                if p in trocar:
                    p = trocar[p]
                if p in vistos:
                    return ""
                vistos.add(p)
                return mt.group(1) + SITE + p + mt.group(3)
            x = re.sub(r"(\s*<url>\s*<loc>)(.*?)(</loc>.*?</url>)", sub, x, flags=re.S)
            m.write_text(x, encoding="utf-8")
    tipos = {}
    for tipo, _ in problemas.values():
        tipos[tipo] = tipos.get(tipo, 0) + 1
    rel = {"data": dt.datetime.now().isoformat(timespec="minutes"), "urls": len(urls), "segundos": round(time.time() - t0),
           "ok": len(urls) - len(problemas), "problemas": tipos,
           "exemplos": {p: v[0] for p, v in list(problemas.items())[:40]},
           "removidas_da_sitemap": len(remover), "trocadas_na_sitemap": len(trocar), "redirecionamentos_criados": stubs,
           "amostra_publica": len(pub), "amostra_publica_ruins": pub_ruins}
    (www / "status").mkdir(exist_ok=True)
    (www / "status" / "verificacao.json").write_text(json.dumps(rel, ensure_ascii=False, indent=1), encoding="utf-8")
    log.info("Verificação: %s", {k: v for k, v in rel.items() if k != "exemplos"})
    return rel


def main():
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
    data = Path(os.environ.get("DATA_DIR", "/data"))
    www = data / "www"
    # espera o nginx responder (logo após o boot)
    for _ in range(30):
        if _get(LOCAL, "/healthz", True, 1)["status"] == 200:
            break
        time.sleep(2)
    verificar(www, amostra_publica=int(os.environ.get("VERIFICAR_AMOSTRA", "300")))


if __name__ == "__main__":
    main()
