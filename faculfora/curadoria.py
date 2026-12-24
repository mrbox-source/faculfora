"""Dados curados de fontes oficiais sem arquivo aberto (comprovação financeira para visto, IOF, taxas do
visto americano, bolsas, revalidação e datas confirmadas da agenda).

Ficam em data/curadoria.json. A cada atualização diária o servidor baixa a versão mais recente desse
arquivo do GitHub (CURADORIA_URL): basta editar o JSON no repositório para o site mudar no dia seguinte,
sem novo deploy. Se o download falhar ou o arquivo vier inválido, usa a última cópia válida ou a do pacote."""
from __future__ import annotations

import json
import logging
import os
import urllib.request
from pathlib import Path

log = logging.getLogger("faculfora.curadoria")
LOCAL = Path(__file__).resolve().parent.parent / "data" / "curadoria.json"
URL = os.environ.get("CURADORIA_URL", "https://raw.githubusercontent.com/mrbox-source/faculfora/main/data/curadoria.json")
CHAVES = ("revisado", "agenda_confirmados", "comprovacao", "iof", "visto_eua_taxas", "bolsas", "revalidacao")


def _valido(d) -> bool:
    return isinstance(d, dict) and all(k in d for k in CHAVES) and isinstance(d["bolsas"], list) and len(d["comprovacao"]) >= 5


def _carregar() -> dict:
    base = json.loads(LOCAL.read_text(encoding="utf-8"))
    if os.environ.get("FACULFORA_OFFLINE"):
        return base
    cache = Path(os.environ.get("DATA_DIR", "/data")) / "curadoria.json"
    try:
        req = urllib.request.Request(URL, headers={"User-Agent": "faculfora-build", "Cache-Control": "no-cache"})
        with urllib.request.urlopen(req, timeout=20) as r:
            remoto = json.loads(r.read().decode("utf-8"))
        if _valido(remoto):
            try:
                cache.write_text(json.dumps(remoto, ensure_ascii=False), encoding="utf-8")
            except OSError:
                pass
            log.info("Curadoria: versão do GitHub (revisado %s)", remoto.get("revisado"))
            return remoto
        log.warning("Curadoria remota inválida; usando cópia local")
    except Exception as e:  # noqa: BLE001
        log.warning("Curadoria remota indisponível (%s)", e)
    try:
        c = json.loads(cache.read_text(encoding="utf-8"))
        if _valido(c):
            return c
    except Exception:  # noqa: BLE001
        pass
    return base


_D = _carregar()
try:  # chaves novas ausentes numa cópia remota/cache antiga: completa com a do pacote
    for _k, _v in json.loads(LOCAL.read_text(encoding="utf-8")).items():
        _D.setdefault(_k, _v)
except Exception:  # noqa: BLE001
    pass
REVISADO = _D["revisado"]
COMPROVACAO = _D["comprovacao"]
IOF = _D["iof"]
VISTO_EUA_TAXAS = [tuple(x) for x in _D["visto_eua_taxas"]]
BOLSAS = _D["bolsas"]
REVALIDACAO = {**_D["revalidacao"], "normas": [tuple(x) for x in _D["revalidacao"]["normas"]]}
CONFIRMADOS = {k: {int(y): tuple(v) for y, v in d.items()} for k, d in _D["agenda_confirmados"].items()}
SALARIO_MINIMO = _D.get("salario_minimo") or {"valor": 1621, "ano": 2026, "norma": ""}
REGRAS = _D.get("prouni_fies_regras") or {}
ENEM_PORTUGAL = _D.get("enem_portugal") or {"lista": []}
REVALIDA_NUM = _D.get("revalida_numeros") or {}
SISU_EDICAO = _D.get("sisu_edicao") or {}
