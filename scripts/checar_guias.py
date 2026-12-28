"""Validação dos guias em data/guias antes do commit: cabeçalho, tamanho e links internos.

Uso: python3 scripts/checar_guias.py [--sitemap https://faculfora.com.br/sitemap.xml]
Sai com código 1 se algum guia tiver problema."""
import re
import sys
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from faculfora.guias_md import carregar  # noqa: E402

ok = True
urls = None
if "--sitemap" in sys.argv:
    try:
        idx = urllib.request.urlopen(sys.argv[sys.argv.index("--sitemap") + 1], timeout=30).read().decode()
        urls = set()
        for sm in re.findall(r"<loc>(.*?)</loc>", idx):
            urls |= {u.replace("https://faculfora.com.br", "") for u in re.findall(r"<loc>(.*?)</loc>", urllib.request.urlopen(sm, timeout=60).read().decode())}
    except Exception as e:  # noqa: BLE001
        print("aviso: sitemap indisponível:", e)
pasta = Path(__file__).resolve().parent.parent / "data" / "guias"
arquivos = {f.stem for f in pasta.glob("*.md") if not f.name.startswith("_")}
guias = carregar(pasta)
for falta in arquivos - {g["slug"] for g in guias}:
    print(f"ERRO {falta}: cabeçalho inválido (titulo/data)"); ok = False
for g in guias:
    if g["palavras"] < 500:
        print(f"ERRO {g['slug']}: só {g['palavras']} palavras (mínimo 500)"); ok = False
    if len(g["descricao"]) < 60:
        print(f"ERRO {g['slug']}: descrição curta"); ok = False
    if not g["fontes"]:
        print(f"ERRO {g['slug']}: sem fontes https"); ok = False
    for href in re.findall(r'href="(/[^"#]*)"', g["html"]):
        if urls is not None and href not in urls and not href.startswith("/guias/"):
            print(f"AVISO {g['slug']}: link interno {href} não está no sitemap")
print("OK" if ok else "FALHOU", len(guias), "guias")
sys.exit(0 if ok else 1)
