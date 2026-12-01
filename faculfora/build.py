"""Pipeline completo: baixa dados -> ETL -> gera site -> publica (troca atômica de symlink).

Uso:  python -m faculfora.build            (DATA_DIR padrão /data)
"""
from __future__ import annotations

import logging
import os
import shutil
import sys
import time
from pathlib import Path

from .etl import load_br, load_us
from .fetch import fetch_all
from .render import build_site

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s: %(message)s")
log = logging.getLogger("faculfora.build")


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

    build_dir = data / f"build-{int(time.time())}"
    n = build_site(build_dir, us, br, {"usd": src["usd"], "eur": src["eur"], "ppp": src["ppp"]})

    www = data / "www"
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
