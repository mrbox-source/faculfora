"""Auditoria de rastreamento feita a cada build e redirecionamento de URLs que deixaram de existir.

- auditar(www): links internos quebrados, links que geram redirecionamento, páginas sem canonical,
  noindex no sitemap e títulos duplicados. O resultado vai para /status/auditoria.json.
- redirecionar_antigas(www, data_dir): toda URL já publicada que sumiu (curso que saiu do Sisu,
  cidade abaixo do mínimo etc.) ganha uma página de redirecionamento para a página-mãe existente,
  em vez de virar 404 no Google."""
from __future__ import annotations

import datetime as dt
import html as _html
import json
import logging
import re
from collections import defaultdict
from pathlib import Path

log = logging.getLogger("faculfora.auditoria")
SITE = "https://faculfora.com.br"
RE_SCRIPT = re.compile(r"<script.*?</script>", re.S)


def _existe(www: Path, p: str) -> bool:
    alvo = www / p.lstrip("/")
    return (alvo / "index.html").exists() if p.endswith("/") else alvo.exists()


def _paginas(www: Path):
    for f in www.rglob("index.html"):
        rel = str(f.parent.relative_to(www)).replace("\\", "/")
        yield ("/" if rel == "." else f"/{rel}/"), f


RE_A = re.compile(r'<a\s[^>]*?href="(/[^"#?]*)([^"]*)"([^>]*)>(.*?)</a>', re.S)


def corrigir_links(www: Path) -> int:
    """Remove o link (mantém o texto) quando aponta para uma página interna que não foi gerada nesta
    build (ex.: curso abaixo do mínimo de dados). Evita 404 para o Google e para o leitor."""
    total = 0
    cache: dict[str, bool] = {}

    def ok(p):
        if p not in cache:
            cache[p] = _existe(www, p) or "." in p.rsplit("/", 1)[-1] and (www / p.lstrip("/")).exists()
        return cache[p]

    for _, f in _paginas(www):
        h = f.read_text(encoding="utf-8", errors="replace")
        partes = re.split(r"(<script.*?</script>)", h, flags=re.S)
        mudou = 0

        def troca(m):
            nonlocal mudou
            if ok(m.group(1)):
                return m.group(0)
            mudou += 1
            return f"<span>{m.group(4)}</span>"
        for i in range(0, len(partes), 2):
            partes[i] = RE_A.sub(troca, partes[i])
        if mudou:
            f.write_text("".join(partes), encoding="utf-8")
            total += mudou
    log.info("Links para páginas inexistentes removidos: %d", total)
    return total


def auditar(www: Path, max_ex: int = 20) -> dict:
    quebrados, sem_barra, sem_canon, titulos = defaultdict(set), defaultdict(set), [], defaultdict(list)
    noindex, n = set(), 0
    for url, f in _paginas(www):
        if url.startswith("/embed/"):
            continue
        n += 1
        h = f.read_text(encoding="utf-8", errors="replace")
        if 'http-equiv="refresh"' in h:
            continue
        if '<meta name="robots" content="noindex' in h:
            noindex.add(url)
        else:
            t = re.search(r"<title>(.*?)</title>", h, re.S)
            if t:
                titulos[t.group(1).strip()].append(url)
            if '<link rel="canonical"' not in h:
                sem_canon.append(url)
        for href in set(re.findall(r'href="([^"]+)"', RE_SCRIPT.sub("", h))):
            if href.startswith(SITE):
                href = href[len(SITE):] or "/"
            if not href.startswith("/") or href.startswith("//"):
                continue
            base = href.split("#")[0].split("?")[0]
            if not base:
                continue
            if not _existe(www, base):
                quebrados[base].add(url)
            elif not base.endswith("/") and "." not in base.rsplit("/", 1)[-1]:
                sem_barra[base].add(url)
    sm = set()
    for x in www.glob("sitemap*.xml"):
        sm |= {u.replace(SITE, "") for u in re.findall(r"<loc>(.*?)</loc>", x.read_text()) if "sitemap" not in u}
    dup = {t: us for t, us in titulos.items() if len(us) > 1}
    ex = lambda d: {k: sorted(v)[:3] for k, v in list(d.items())[:max_ex]}  # noqa: E731
    r = {"data": dt.datetime.now().isoformat(timespec="minutes"), "paginas": n, "indexaveis": n - len(noindex),
         "links_quebrados": len(quebrados), "links_quebrados_ex": ex(quebrados),
         "links_sem_barra": len(sem_barra), "links_sem_barra_ex": ex(sem_barra),
         "sem_canonical": len(sem_canon), "sem_canonical_ex": sem_canon[:max_ex],
         "noindex_no_sitemap": len(sm & noindex), "sitemap_inexistentes": len({u for u in sm if not _existe(www, u)}),
         "titulos_duplicados": len(dup), "titulos_duplicados_ex": {k: v[:3] for k, v in list(dup.items())[:max_ex]}}
    log.info("Auditoria: %s", {k: v for k, v in r.items() if not k.endswith("_ex")})
    return r


def _stub(destino: str) -> str:
    d = _html.escape(destino)
    return (f'<!doctype html><html lang="pt-BR"><head><meta charset="utf-8"><title>Página movida – Faculfora</title>'
            f'<meta name="robots" content="noindex, follow"><link rel="canonical" href="{SITE}{d}">'
            f'<meta http-equiv="refresh" content="0; url={d}"></head><body><p>Esta página mudou. '
            f'<a href="{d}">Continue aqui</a>.</p></body></html>')


def redirecionar_antigas(www: Path, data_dir: Path) -> int:
    hist_f = data_dir / "urls_historico.txt"
    try:
        hist = set(hist_f.read_text().split())
    except Exception:  # noqa: BLE001
        hist = set()
    publicado = data_dir / "www"
    if publicado.exists():  # versão no ar: toda URL dela entra no histórico
        try:
            hist |= {u for u, _ in _paginas(publicado.resolve()) if not u.startswith("/embed/")}
        except Exception as e:  # noqa: BLE001
            log.warning("leitura da versão publicada: %s", e)
    atuais = {u for u, _ in _paginas(www) if not u.startswith("/embed/")}
    n = 0
    for u in sorted(hist - atuais):
        if not u.startswith("/") or ".." in u or "//" in u or not u.endswith("/"):
            continue
        p = u.rstrip("/").rsplit("/", 1)[0] + "/"
        while p != "/" and not _existe(www, p):
            p = p.rstrip("/").rsplit("/", 1)[0] + "/"
        alvo = www / u.strip("/") / "index.html"
        try:
            alvo.parent.mkdir(parents=True, exist_ok=True)
            alvo.write_text(_stub(p), encoding="utf-8")
            n += 1
        except Exception as e:  # noqa: BLE001
            log.warning("redirecionamento %s: %s", u, e)
    stubs = {u for u, f in _paginas(www) if 'http-equiv="refresh"' in f.read_text(encoding="utf-8", errors="replace")[:600]}
    try:
        hist_f.write_text("\n".join(sorted(hist | (atuais - stubs))) + "\n")
    except Exception as e:  # noqa: BLE001
        log.warning("histórico de URLs: %s", e)
    log.info("URLs antigas redirecionadas: %d", n)
    return n
