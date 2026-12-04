"""Fotos de licença livre (Wikimedia Commons) convertidas em WebP responsivo.

O manifesto `data/fotos.json` guarda, para cada foto, arquivo, autor, licença e links
(prova de licença). No build, cada original é baixado uma vez para $DATA_DIR/fotos/src/,
reduzido para WebP em 3 larguras e copiado para /img/ no site.
"""
from __future__ import annotations

import hashlib
import json
import logging
import os
import shutil
import time
import urllib.parse
import urllib.request
from pathlib import Path

log = logging.getLogger("faculfora.fotos")
ROOT = Path(__file__).resolve().parent.parent
MANIFESTO = ROOT / "data" / "fotos.json"
LARGURAS = (480, 960, 1600)
UA = "FaculforaBot/1.0 (https://faculfora.com.br; contato@faculfora.com.br)"


def manifesto() -> list[dict]:
    try:
        return json.loads(MANIFESTO.read_text(encoding="utf-8"))["fotos"]
    except Exception:  # noqa: BLE001
        log.exception("Manifesto de fotos ilegível")
        return []


def _id(f: dict) -> str:
    return f["slot"] + "-" + hashlib.sha1(f["arquivo"].encode()).hexdigest()[:6]


def preparar(data_dir: Path, offline: bool = False) -> None:
    """Baixa os originais que faltam e gera os WebP (idempotente)."""
    try:
        from PIL import Image
    except ImportError:
        log.warning("Pillow ausente: fotos ignoradas")
        return
    src_dir, out_dir = data_dir / "fotos" / "src", data_dir / "fotos" / "webp"
    src_dir.mkdir(parents=True, exist_ok=True)
    out_dir.mkdir(parents=True, exist_ok=True)
    for f in manifesto():
        fid = _id(f)
        if all((out_dir / f"{fid}-{w}.webp").exists() for w in LARGURAS):
            continue
        src = src_dir / f"{fid}.img"
        if not src.exists() or src.stat().st_size < 10_000:
            if offline:
                continue
            url = ("https://commons.wikimedia.org/wiki/Special:FilePath/"
                   + urllib.parse.quote(f["arquivo"]) + "?width=2000")
            try:
                req = urllib.request.Request(url, headers={"User-Agent": UA})
                with urllib.request.urlopen(req, timeout=120) as r, open(src, "wb") as fh:
                    shutil.copyfileobj(r, fh)
                time.sleep(1)
            except Exception as e:  # noqa: BLE001
                log.warning("Foto %s não baixada: %s", f["slot"], e)
                src.unlink(missing_ok=True)
                continue
        try:
            with Image.open(src) as im:
                im = im.convert("RGB")
                for w in LARGURAS:
                    alvo = im if im.width <= w else im.resize((w, round(im.height * w / im.width)), Image.LANCZOS)
                    alvo.save(out_dir / f"{fid}-{w}.webp", "WEBP", quality=74, method=6)
            log.info("Foto %s convertida", f["slot"])
        except Exception:  # noqa: BLE001
            log.exception("Falha ao converter %s", f["slot"])
    shutil.copy(MANIFESTO, data_dir / "fotos" / "LICENCAS.json")


def publicar(data_dir: Path, out: Path) -> dict[str, dict]:
    """Copia os WebP para out/img e devolve slot -> dados para os templates."""
    try:
        from PIL import Image
    except ImportError:
        return {}
    webp = data_dir / "fotos" / "webp"
    dest = out / "img"
    res = {}
    for f in manifesto():
        fid = _id(f)
        arqs = [(w, webp / f"{fid}-{w}.webp") for w in LARGURAS]
        if not all(p.exists() for _, p in arqs):
            continue
        dest.mkdir(parents=True, exist_ok=True)
        srcset = []
        for w, p in arqs:
            shutil.copy(p, dest / p.name)
            with Image.open(p) as im:
                srcset.append((im.width, f"/img/{p.name}"))
        with Image.open(arqs[1][1]) as im:
            wh = im.size
        res[f["slot"]] = {**f, "src": srcset[1][1], "w": wh[0], "h": wh[1],
                          "srcset": ", ".join(f"{u} {w}w" for w, u in srcset)}
    return res
