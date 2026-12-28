"""Pipeline completo: baixa dados -> ETL -> gera site -> publica (troca atômica de symlink).

Uso:  python -m faculfora.build            (DATA_DIR padrão /data)
"""
from __future__ import annotations

import logging
import json
import os
import shutil
import sys
import time
from pathlib import Path

from . import br_extra, fotos, intl
from .etl import load_br, load_us
from .fetch import fetch_all
from .fetch_extra import fetch_extra
from .render import build_site
from .render_extra import enrich

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("faculfora.build")


def _safe(name, fn, default, *a):
    try:
        return fn(*a)
    except Exception:  # noqa: BLE001
        log.exception("%s: erro ao processar", name)
        return default


def load_extra(data: Path, br: dict) -> dict:
    raw = data / "raw"
    f = fetch_extra(raw, br_extra.CBO_KEEP)
    ic = f["infocursos"] or (None, None)
    return {
        "sisu": _safe("Sisu", br_extra.load_sisu, {"ofertas": [], "cursos": [], "ies": {}, "ano": None}, f["sisu"]),
        "indicadores": _safe("CPC/IGC", br_extra.load_indicadores, {"cpc": {}, "igc": {}, "ano": None}, f["indicadores"]),
        "prouni": _safe("ProUni", br_extra.load_prouni, {"por_ies": {}, "por_curso": {}, "ano": None}),
        "fies": _safe("FIES", br_extra.load_fies, {"por_ies": {}, "por_slug": {}, "ano": None}, br.get("curso_map", {})),
        "salarios": _safe("CAGED", br_extra.load_salarios, {}, f["caged"]),
        "enem": _safe("ENEM", br_extra.load_enem, {"municipios": [], "ufs": [], "ano": None}, f["enem"]),
        "infocursos": _safe("InfoCursos", intl.load_infocursos, {"cursos": [], "inst": [], "ano": None}, *ic),
        "statcan": _safe("StatCan", intl.load_statcan, {}, f["statcan"]),
        "cricos": _safe("CRICOS", intl.load_cricos, {}, f["cricos"]),
        "uis": _safe("UIS", intl.load_uis, {}, f["uis"]),
        "novos": _novos(raw, br, f),
        "capes": _safe("CAPES", br_extra.load_capes, {}, f.get("capes")),
        "caged_mensal": _safe("CAGED mensal", br_extra.load_caged_mensal, {}, f["caged"]),
        "sisu_hist": _safe("Sisu histórico", br_extra.load_sisu_hist, {"ofertas": {}, "edicoes": []}, (f.get("sisu") or {}).get("historico_dir")),
    }


def _novos(raw: Path, br: dict, f: dict) -> dict:
    from . import novos_load  # noqa: PLC0415
    from .novos_fetch import fetch_novos  # noqa: PLC0415
    try:
        n = fetch_novos(raw)
    except Exception:  # noqa: BLE001
        log.exception("Fontes novas falharam")
        n = {"enade": [], "trajetoria": None, "municipios": {}, "visto": {}}
    return {
        "enade": _safe("Enade", novos_load.load_enade, {"cursos": {}, "areas": {}, "anos": []}, n["enade"]),
        "trajetoria": _safe("Trajetória", novos_load.load_trajetoria, {}, n["trajetoria"], br.get("curso_map", {})),
        "municipios": n.get("municipios") or {},
        "visto": n.get("visto") or {},
        "salario_ref": _safe("Salário de referência", br_extra.load_salario_ref, {}, f["caged"]),
    }


def main() -> int:
    data = Path(os.environ.get("DATA_DIR", "/data")).resolve()
    data.mkdir(parents=True, exist_ok=True)
    t0 = time.time()
    src = fetch_all(data)
    log.info("Fontes: %s", {k: (str(v) if not isinstance(v, dict) else v) for k, v in src.items()})
    us = load_us(src["scorecard"])
    log.info("EUA: %d universidades, %d cursos, %d comparações", len(us["unis"]), len(us["courses"]), len(us["compare"]))
    br = load_br(*src["inep"])
    log.info("Brasil: %d cursos (ano %s)", len(br["cursos"]), br["ano"])
    if not us["unis"] and not br["cursos"]:
        log.error("Nenhum dado carregado; mantendo a versão publicada.")
        return 1

    ex = load_extra(data, br)
    try:
        enrich(us, br, ex)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao enriquecer páginas")

    try:
        fotos.preparar(data, offline=bool(os.environ.get("FACULFORA_OFFLINE")))
    except Exception:  # noqa: BLE001
        log.exception("Falha ao preparar fotos")
    if not os.environ.get("FACULFORA_OFFLINE"):
        try:
            from . import sentinela  # noqa: PLC0415
            ex["sentinela"] = sentinela.verificar(data)
        except Exception:  # noqa: BLE001
            log.exception("Sentinela falhou")
    else:
        p = data / "sentinela.json"
        ex["sentinela"] = __import__("json").loads(p.read_text()) if p.exists() else {}
    build_dir = data / f"build-{int(time.time())}"
    fx = {k: src[k] for k in ("usd", "eur", "ppp", "cad", "aud", "gbp")}
    n = build_site(build_dir, us, br, fx, extra=ex)

    try:
        from . import auditoria
        n_red = auditoria.redirecionar_antigas(build_dir, data)
        n_fix = auditoria.corrigir_links(build_dir)
        aud = auditoria.auditar(build_dir)
        aud["redirecionadas"] = n_red
        aud["links_removidos"] = n_fix
        (build_dir / "status").mkdir(exist_ok=True)
        (build_dir / "status" / "auditoria.json").write_text(json.dumps(aud, ensure_ascii=False, indent=1))
    except Exception:  # noqa: BLE001
        log.exception("auditoria falhou")

    # trava de segurança: uma fonte fora do ar não pode derrubar metade do site
    ult = data / "ultimo_total.txt"
    try:
        antes = int(ult.read_text().strip())
    except Exception:  # noqa: BLE001
        antes = 0
    www = data / "www"
    if antes and n < 0.8 * antes and (www.exists() or www.is_symlink()) and not os.environ.get("FORCE_PUBLISH"):
        log.error("Build com %d páginas contra %d da anterior: mantida a versão publicada", n, antes)
        shutil.rmtree(build_dir, ignore_errors=True)
        return 1
    ult.write_text(str(n))

    tmp = data / "www.tmp"
    if tmp.is_symlink() or tmp.exists():
        tmp.unlink()
    os.symlink(build_dir, tmp)
    os.replace(tmp, www)
    for old in data.glob("build-*"):
        if old != build_dir:
            shutil.rmtree(old, ignore_errors=True)
    log.info("Publicado %d páginas em %.0fs", n, time.time() - t0)
    return 0


if __name__ == "__main__":
    sys.exit(main())
