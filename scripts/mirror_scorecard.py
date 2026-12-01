"""Baixa os zips do College Scorecard (rodando no GitHub Actions, nos EUA) para ./mirror.

O servidor de produção (Brasil) recebe 403 do ed.gov; por isso os arquivos são
espelhados como assets da release `scorecard-data` deste repositório.
"""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from faculfora.fetch import scorecard_files  # noqa: E402

out = Path("mirror")
files = scorecard_files(out)
if set(files) != {"institution", "fos"}:
    sys.exit(f"Download incompleto: {files}")
lines = []
for kind, path in files.items():
    fixed = out / {"institution": "Most-Recent-Cohorts-Institution.zip", "fos": "Most-Recent-Cohorts-Field-of-Study.zip"}[kind]
    path.replace(fixed)
    lines.append(f"{kind}={path.name}")
(out / "SOURCE.txt").write_text("\n".join(lines) + "\n")
print("\n".join(lines))
