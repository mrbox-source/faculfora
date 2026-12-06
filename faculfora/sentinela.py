"""Sentinela das fontes curadas: uma vez por semana o servidor abre as páginas oficiais de onde vêm os
valores digitados à mão (comprovação financeira, bolsas, calendário, IOF, taxas de visto) e verifica:
- se o valor usado no site ainda aparece na página oficial;
- se a página mudou desde a última verificação;
- se surgiram datas ou anos novos (sinal de edital ou ciclo novo).
O resultado fica em $DATA_DIR/sentinela.json e na página /status/fontes/ (fora do sitemap)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
import re
import urllib.request
from pathlib import Path

from . import agenda, curadoria
from .fetch import UA, _ctx

log = logging.getLogger("faculfora.sentinela")
MESES = r"(?:janeiro|fevereiro|março|abril|maio|junho|julho|agosto|setembro|outubro|novembro|dezembro|January|February|March|April|May|June|July|August|September|October|November|December)"


def _variantes(v: float) -> list[str]:
    inteiro = abs(v - round(v)) < 1e-9
    base = f"{v:,.0f}" if inteiro else f"{v:,.2f}"
    out = {base, base.replace(",", "."), base.replace(",", "")}
    if not inteiro:
        out |= {base.replace(",", "X").replace(".", ",").replace("X", "."), f"{v:.2f}".replace(".", ","),
                f"{v:.2f}", f"{v:.1f}".replace(".", ","), f"{v:.1f}"}
    return sorted(out)


def fontes() -> list[dict]:
    out = []
    for c in curadoria.COMPROVACAO:
        if c.get("valor"):
            tot = c["valor"] * c["meses"] if c["periodo"] == "mes" else None
            procura = _variantes(c["valor"]) + (_variantes(tot) if tot else []) + (_variantes(c["valor_alt"]) if c.get("valor_alt") else [])
            out.append({"id": f"comprovacao-{c['slug']}", "grupo": "Comprovação financeira", "nome": c["pais"], "url": c["url"],
                        "valor": c["valor"], "procura": procura})
    for b in curadoria.BOLSAS:
        out.append({"id": f"bolsa-{b['slug']}", "grupo": "Bolsas", "nome": b["nome"], "url": b["url"], "valor": b["prazo"]})
    for nome, val, _, url in curadoria.VISTO_EUA_TAXAS:
        out.append({"id": f"visto-{val}", "grupo": "Visto EUA", "nome": nome, "url": url, "valor": val, "procura": _variantes(val)})
    out.append({"id": "iof", "grupo": "IOF", "nome": "Regulamento do IOF", "url": curadoria.IOF["url"], "valor": curadoria.IOF["aliquota"],
                "procura": ["3,5", "3,50"]})
    vistos = set()
    for e in agenda.EVENTOS:
        if e["url"] not in vistos:
            vistos.add(e["url"])
            out.append({"id": f"agenda-{e['slug']}", "grupo": "Calendário", "nome": e["onde"], "url": e["url"]})
    return out


def _texto(url: str) -> str:
    req = urllib.request.Request(url, headers={"User-Agent": UA, "Accept-Language": "pt-BR,pt;q=0.9,en;q=0.8"})
    with urllib.request.urlopen(req, timeout=30, context=_ctx(url)) as r:
        html = r.read(3_000_000).decode("utf-8", "replace")
    t = re.sub(r"<(script|style|noscript)[^>]*>.*?</\1>", " ", html, flags=re.S | re.I)
    t = re.sub(r"<[^>]+>", " ", t)
    import html as h  # noqa: PLC0415
    return re.sub(r"\s+", " ", h.unescape(t))


def verificar(data_dir: Path, forcar: bool = False, dias: int = 6) -> dict:
    path = data_dir / "sentinela.json"
    try:
        estado = json.loads(path.read_text())
    except Exception:  # noqa: BLE001
        estado = {"execucao": None, "fontes": {}}
    if not forcar and estado.get("execucao"):
        ult = dt.datetime.fromisoformat(estado["execucao"])
        if (dt.datetime.now() - ult).days < dias:
            return estado
    hoje = dt.date.today()
    anos_novos = {str(hoje.year + 1), str(hoje.year + 2)}
    for f in fontes():
        ant = estado["fontes"].get(f["id"], {})
        reg = {**{k: f[k] for k in ("grupo", "nome", "url")}, "valor": f.get("valor"), "verificado": hoje.isoformat()}
        try:
            t = _texto(f["url"])
            if len(t) < 500:
                raise ValueError("página vazia ou bloqueada")
            h = hashlib.sha1(re.sub(r"\d{1,2}:\d{2}|\d{4}-\d{2}-\d{2}T[\d:.]+", "", t).encode()).hexdigest()[:16]
            datas = sorted(set(re.findall(r"\b\d{1,2}(?:º)? (?:de )?" + MESES + r"(?: (?:de )?20\d\d)?\b", t)))[:40]
            reg.update({"status": "ok", "hash": h, "datas": datas,
                        "mudou": ant.get("mudou") if ant.get("hash") in (None, h) else hoje.isoformat(),
                        "anos_novos": sorted(a for a in anos_novos if a in t)})
            if f.get("procura"):
                reg["confere"] = any(v in t for v in f["procura"])
            novas = sorted(set(datas) - set(ant.get("datas", []))) if ant.get("datas") else []
            reg["datas_novas"] = novas[:10]
            if ant.get("hash") and ant.get("hash") != h:
                log.info("Sentinela: %s mudou", f["url"])
        except Exception as e:  # noqa: BLE001
            reg.update({"status": "inacessível", "erro": str(e)[:120], "mudou": ant.get("mudou"), "hash": ant.get("hash"),
                        "datas": ant.get("datas", [])})
        estado["fontes"][f["id"]] = reg
    estado["execucao"] = dt.datetime.now().isoformat(timespec="seconds")
    alertas = [x for x in estado["fontes"].values()
               if x.get("confere") is False or (x.get("mudou") and x["mudou"] >= (hoje - dt.timedelta(days=30)).isoformat())]
    estado["alertas"] = len(alertas)
    path.write_text(json.dumps(estado, ensure_ascii=False, indent=1))
    log.info("Sentinela: %d fontes verificadas, %d alertas", len(estado["fontes"]), len(alertas))
    return estado
