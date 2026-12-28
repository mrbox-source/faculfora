"""Guias editoriais em Markdown (data/guias/*.md), publicados sem mexer no código.

Formato:
---
titulo: ...
descricao: ... (até 160 caracteres)
data: AAAA-MM-DD
atualizado: AAAA-MM-DD   (opcional)
fontes: Nome | https://...; Nome 2 | https://...
---
Texto em Markdown simples: ## e ### para títulos, parágrafos, listas com "- " ou "1. ",
**negrito**, [texto](/link/) e tabelas com "|".
"""
from __future__ import annotations

import html
import logging
import re
from pathlib import Path

log = logging.getLogger("faculfora.guias_md")
ROOT = Path(__file__).resolve().parent.parent


def _inline(t: str) -> str:
    t = html.escape(t, quote=False)
    t = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", t)
    t = re.sub(r"(?<![\w*])\*(?!\s)(.+?)(?<!\s)\*(?!\w)", r"<em>\1</em>", t)

    def link(m):
        url = m.group(2).strip()
        if not re.match(r"^(/|https://)", url):
            return m.group(1)
        ext = url.startswith("https://") and "faculfora.com.br" not in url
        return f'<a href="{html.escape(url)}"' + (' rel="nofollow noopener" target="_blank"' if ext else "") + f">{m.group(1)}</a>"
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", link, t)


def render_md(md: str) -> str:
    out, lst, tab, par = [], None, [], []

    def flush_par():
        if par:
            out.append("<p>" + _inline(" ".join(par)) + "</p>")
            par.clear()

    def flush_list():
        nonlocal lst
        if lst:
            out.append(f"<{lst[0]}>" + "".join(f"<li>{_inline(i)}</li>" for i in lst[1]) + f"</{lst[0]}>")
            lst = None

    def flush_tab():
        if tab:
            rows = [[c.strip() for c in r.strip().strip("|").split("|")] for r in tab if not re.match(r"^\s*\|?\s*:?-{2,}", r)]
            h = "".join(f"<th>{_inline(c)}</th>" for c in rows[0])
            b = "".join("<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in r) + "</tr>" for r in rows[1:])
            out.append(f'<div class="scroll"><table class="t"><thead><tr>{h}</tr></thead><tbody>{b}</tbody></table></div>')
            tab.clear()

    for line in md.splitlines():
        s = line.rstrip()
        if not s.strip():
            flush_par(); flush_list(); flush_tab()
            continue
        if s.lstrip().startswith("|"):
            flush_par(); flush_list(); tab.append(s)
            continue
        flush_tab()
        m = re.match(r"^(#{2,4})\s+(.*)", s)
        if m:
            flush_par(); flush_list()
            n = len(m.group(1))
            out.append(f"<h{n}>{_inline(m.group(2))}</h{n}>")
            continue
        m = re.match(r"^\s*(?:[-*]|(\d+)\.)\s+(.*)", s)
        if m:
            flush_par()
            tipo = "ol" if m.group(1) else "ul"
            if not lst or lst[0] != tipo:
                flush_list()
                lst = (tipo, [])
            lst[1].append(m.group(2))
            continue
        flush_list()
        par.append(s.strip())
    flush_par(); flush_list(); flush_tab()
    return "\n".join(out)


def carregar(pasta: Path | None = None) -> list:
    pasta = pasta or ROOT / "data" / "guias"
    guias = []
    for f in sorted(pasta.glob("*.md")):
        if f.name.startswith("_"):
            continue
        try:
            txt = f.read_text(encoding="utf-8")
            m = re.match(r"^---\s*\n(.*?)\n---\s*\n(.*)$", txt, re.S)
            if not m:
                raise ValueError("sem cabeçalho ---")
            meta = {}
            for ln in m.group(1).splitlines():
                if ":" in ln:
                    k, v = ln.split(":", 1)
                    meta[k.strip().lower()] = v.strip()
            fontes = []
            for item in (meta.get("fontes") or "").split(";"):
                if "|" in item:
                    n, u = item.split("|", 1)
                    if u.strip().startswith("https://"):
                        fontes.append((n.strip(), u.strip()))
            if not meta.get("titulo") or not re.match(r"\d{4}-\d{2}-\d{2}$", meta.get("data", "")):
                raise ValueError("titulo/data ausentes")
            guias.append({"slug": f.stem, "titulo": meta["titulo"], "descricao": meta.get("descricao", "")[:160],
                          "data": meta["data"], "atualizado": meta.get("atualizado") or meta["data"],
                          "html": render_md(m.group(2)), "fontes": fontes,
                          "palavras": len(re.findall(r"\w+", m.group(2)))})
        except Exception as e:  # noqa: BLE001
            log.warning("Guia %s ignorado: %s", f.name, e)
    guias.sort(key=lambda g: g["data"], reverse=True)
    return guias
