"""Uso: python3 scripts/checar_links.py <pasta www>  — imprime a auditoria de rastreamento."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from faculfora.auditoria import auditar  # noqa: E402

r = auditar(Path(sys.argv[1]).resolve())
print(json.dumps(r, ensure_ascii=False, indent=1))
sys.exit(1 if r["links_quebrados"] or r["sem_canonical"] or r["noindex_no_sitemap"] or r["sitemap_inexistentes"] else 0)
