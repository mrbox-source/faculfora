"""Agrega ProUni e FIES (dadosabertos.mec.gov.br, protegido por Cloudflare: o servidor
não consegue baixar). Baixe os CSVs pelo navegador e rode:

    python scripts/prepare_mec.py prouni_pda_2025.csv relatorio_dados_abertos_oferta_12022_15072022.csv

Gera data/prouni.csv e data/fies.csv (pequenos), versionados no repositório.
"""
import re
import sys
from pathlib import Path

import pandas as pd

OUT = Path(__file__).resolve().parent.parent / "data"


def num(s):
    s = str(s).strip().replace("R$", "").replace(" ", "")
    if not s or s in ("-", "nan"):
        return None
    s = s.replace(".", "").replace(",", ".") if "," in s else s
    try:
        return float(s)
    except ValueError:
        return None


def prouni(path):
    d = pd.read_csv(path, sep=";", encoding="utf-8", dtype=str,
                    usecols=["ANO_CONCESSAO_BOLSA", "CODIGO_EMEC_IES_BOLSA", "NOME_IES_BOLSA", "MUNICIPIO_CAMPUS",
                             "TIPO_BOLSA", "MODALIDADE_ENSINO_BOLSA", "NOME_CURSO_BOLSA", "UF_BENEFICIARIO"])
    d["INTEGRAL"] = d["TIPO_BOLSA"].str.contains("INTEGRAL", case=False, na=False).astype(int)
    d["EAD"] = d["MODALIDADE_ENSINO_BOLSA"].str.contains("DIST", case=False, na=False).astype(int)
    g = (d.groupby(["ANO_CONCESSAO_BOLSA", "CODIGO_EMEC_IES_BOLSA", "NOME_IES_BOLSA", "NOME_CURSO_BOLSA"], dropna=False)
         .agg(bolsas=("INTEGRAL", "size"), integrais=("INTEGRAL", "sum"), ead=("EAD", "sum"),
              uf=("UF_BENEFICIARIO", lambda s: s.mode().iloc[0] if len(s.mode()) else ""))
         .reset_index())
    g.columns = ["ano", "co_ies", "ies", "curso", "bolsas", "integrais", "ead", "uf"]
    g.to_csv(OUT / "prouni.csv", index=False)
    print("prouni:", len(d), "bolsas ->", len(g), "linhas")


def fies(path):
    d = pd.read_csv(path, sep=";", encoding="latin-1", dtype=str)
    d.columns = [c.strip() for c in d.columns]
    sem = [c for c in d.columns if re.match(r"^\d+ Semestre Bruto$", c)]
    vals = d[sem].map(num)
    d["semestre_medio"] = vals.mean(axis=1, skipna=True)
    d["mensalidade"] = d["semestre_medio"] / 6
    d["valor_total"] = d["Valor bruto do curso"].map(num)
    keep = d[["Ano", "Semestre", "Código e-MEC da IES", "Nome da IES", "UF do Local de Oferta",
              "Município do Local de Oferta", "Código do Curso", "Nome do Curso", "Turno", "Grau",
              "Conceito", "mensalidade", "valor_total"]].copy()
    keep.columns = ["ano", "semestre", "co_ies", "ies", "uf", "municipio", "co_curso", "curso", "turno", "grau",
                    "conceito", "mensalidade", "valor_total"]
    keep = keep[keep["mensalidade"].notna() & (keep["mensalidade"] > 50)]
    keep["mensalidade"] = keep["mensalidade"].round(2)
    keep.to_csv(OUT / "fies.csv", index=False)
    print("fies:", len(keep), "ofertas")


if __name__ == "__main__":
    OUT.mkdir(exist_ok=True)
    for p in sys.argv[1:]:
        (prouni if "prouni" in p.lower() else fies)(p)
