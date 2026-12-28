"""Registro automático de novidades: a cada build compara a versão de cada fonte oficial com a
anterior e, quando muda, registra a atualização (data/…/novidades_auto.json no volume do servidor)."""
from __future__ import annotations

import datetime as dt
import hashlib
import json
import logging
from pathlib import Path

from . import curadoria

log = logging.getLogger("faculfora.novidades_auto")

TEXTOS = {
    "censo": ("Dados", "Censo da Educação Superior {v} (INEP) carregado: cursos, vagas, candidatos e calouros atualizados.", "/brasil/cursos/"),
    "enade": ("Dados", "Conceito Enade e IDD {v} (INEP) incorporados às páginas de cursos e faculdades.", "/enade/"),
    "trajetoria": ("Dados", "Indicadores de trajetória do INEP (situação em {v}): taxas de desistência e conclusão atualizadas.", "/evasao/"),
    "sisu": ("Dados", "Sisu {v}: novas notas de corte, vagas e pesos.", "/sisu/"),
    "sisu_hist": ("Dados", "Histórico de notas de corte do Sisu ampliado: {v} edições.", "/sisu/"),
    "caged": ("Dados", "Salários de admissão atualizados com o Novo CAGED ({v}).", "/salarios/"),
    "capes": ("Dados", "Notas CAPES dos programas de mestrado e doutorado (ano-base {v}).", "/pos-graduacao/"),
    "enem": ("Dados", "Médias do ENEM {v} por município atualizadas.", "/enem/"),
    "prouni": ("Dados", "Bolsas do ProUni {v} atualizadas.", "/prouni/"),
    "fies": ("Dados", "Mensalidades informadas ao FIES ({v}) atualizadas.", "/mensalidades/"),
    "agenda": ("Calendário", "Datas oficiais conferidas e atualizadas no calendário de inscrições.", "/calendario-de-inscricoes/"),
    "valores": ("Revisão", "Valores de vistos, comprovação financeira, IOF e bolsas revisados nas fontes oficiais ({v}).", "/status/fontes/"),
}


def versoes(br: dict, ex: dict) -> dict:
    nv = ex.get("novos") or {}
    sal = next(iter((ex.get("salarios") or {}).values()), {}) or {}
    D = curadoria._D if hasattr(curadoria, "_D") else {}
    agenda = json.dumps(D.get("agenda_confirmados", {}), sort_keys=True)
    valores = json.dumps({k: D.get(k) for k in ("comprovacao", "iof", "visto_eua_taxas", "bolsas", "salario_minimo")}, sort_keys=True, default=str)
    v = {
        "censo": br.get("ano"),
        "enade": max((nv.get("enade") or {}).get("anos") or [0]) or None,
        "trajetoria": (nv.get("trajetoria") or {}).get("ref"),
        "sisu": (ex.get("sisu") or {}).get("ano"),
        "sisu_hist": len((ex.get("sisu_hist") or {}).get("edicoes") or []) or None,
        "caged": sal.get("periodo"),
        "capes": (ex.get("capes") or {}).get("ano"),
        "enem": (ex.get("enem") or {}).get("ano"),
        "prouni": (ex.get("prouni") or {}).get("ano"),
        "fies": (ex.get("fies") or {}).get("ano"),
        "agenda": hashlib.sha1(agenda.encode()).hexdigest()[:10],
        "valores": hashlib.sha1(valores.encode()).hexdigest()[:10],
    }
    return {k: x for k, x in v.items() if x}


def atualizar(data_dir: Path, br: dict, ex: dict) -> list:
    pv, pn = data_dir / "versoes.json", data_dir / "novidades_auto.json"
    try:
        antes = json.loads(pv.read_text())
    except Exception:  # noqa: BLE001
        antes = None
    try:
        itens = json.loads(pn.read_text())
    except Exception:  # noqa: BLE001
        itens = []
    agora = versoes(br, ex)
    hoje = dt.date.today().isoformat()
    if antes is not None:
        for k, v in agora.items():
            if k in TEXTOS and antes.get(k) != v:
                tipo, txt, url = TEXTOS[k]
                rev = (curadoria._D.get("revisado") if k == "valores" else v)
                itens.insert(0, {"data": hoje, "tipo": tipo, "texto": txt.format(v=rev), "url": url, "auto": True})
                log.info("Novidade automática: %s", k)
    try:
        pv.write_text(json.dumps(agora, ensure_ascii=False))
        pn.write_text(json.dumps(itens[:300], ensure_ascii=False))
    except Exception as e:  # noqa: BLE001
        log.warning("novidades_auto: %s", e)
    return itens


def todas(data_dir: Path, br: dict, ex: dict, root: Path) -> list:
    auto = atualizar(data_dir, br, ex)
    try:
        manuais = json.loads((root / "data" / "novidades.json").read_text(encoding="utf-8"))
    except Exception:  # noqa: BLE001
        manuais = []
    try:
        from .guias_md import carregar
        guias = [{"data": g["data"], "tipo": "Guia", "texto": f"Novo guia: {g['titulo']}.", "url": f"/guias/{g['slug']}/"} for g in carregar()]
    except Exception:  # noqa: BLE001
        guias = []
    vistos, out = set(), []
    for x in sorted(manuais + auto + guias, key=lambda x: x["data"], reverse=True):
        k = (x["data"], x["texto"])
        if k not in vistos:
            vistos.add(k)
            out.append(x)
    return out
