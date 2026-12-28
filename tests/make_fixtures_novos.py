"""Fixtures dos serviços novos (Enade/IDD, trajetória, CAGED com município, IBGE, visto, Sisu real do repo)."""
import gzip, io, json, random, shutil, sys, zipfile
from pathlib import Path
import openpyxl
import pandas as pd
random.seed(2)
root = Path(sys.argv[1] if len(sys.argv) > 1 else "_test") / "raw"
ROOT = Path(__file__).resolve().parent.parent
# Sisu real do repositório
(root / "sisu").mkdir(parents=True, exist_ok=True)
for f in (ROOT / "data" / "sisu").glob("*.xlsx"):
    n = "notas" if "inscri" in f.name else "vagas"
    shutil.copy(f, root / "sisu" / f"sisu_{n}.xlsx")
# Enade + IDD
(root / "enade").mkdir(parents=True, exist_ok=True)
hdr = ["Ano","Código da Área","Área de Avaliação","Grau Acadêmico","Código da IES","Nome da IES*","Sigla da IES*","Organização Acadêmica","Categoria Administrativa","Código do Curso","Modalidade de Ensino","Código do Município**","Município do Curso**","Sigla da UF** ","Nº de Concluintes Inscritos","Nº  de Concluintes Participantes","Nota Bruta - FG","Nota Padronizada - FG","Nota Bruta - CE","Nota Padronizada - CE","Conceito Enade (Contínuo)","Conceito Enade (Faixa)","CEBAS"]
areas = [("12","DIREITO"),("5","MEDICINA"),("4004","CIÊNCIA DA COMPUTAÇÃO (BACHARELADO)")]
rows = []
for co in range(0, 600, 3):
    a = random.choice(areas); c = round(random.uniform(1, 5), 3)
    rows.append([2023, a[0], a[1], "Bacharelado", random.randint(1, 40), "UNIVERSIDADE TESTE", "UT", "Universidade", "Pública Federal", co, "Educação Presencial", 3550308, "São Paulo", "SP", 50, 40, 50, round(c, 2), 45, round(c, 2), c, min(5, int(c) + 1), "-"])
pd.DataFrame(rows, columns=hdr).to_excel(root / "enade" / "enade_2023.xlsx", index=False)
ih = [" Ano"," Código da Área"," Área de Avaliação"," Código da IES"," Nome da IES"," Sigla da IES"," Organização Acadêmica"," Categoria Administrativa"," Código do Curso"," Modalidade de Ensino"," Código do Município"," Município do Curso"," Sigla da UF"," Nº de Concluintes Inscritos"," Nº de Concluintes Participantes"," Nº part Enem"," Proporção"," Nota Bruta - IDD"," IDD (Contínuo)"," IDD (Faixa)","CEBAS"]
pd.DataFrame([[2023,0,0,0,0,0,0,0,r[9],0,0,0,0,0,0,0,0,1.0,2.5,3,"-"] for r in rows], columns=ih).to_excel(root / "enade" / "idd_2023.xlsx", index=False)
# Trajetória (zip com xlsx, linhas de título antes do cabeçalho)
(root / "trajetoria").mkdir(parents=True, exist_ok=True)
cols = ["CO_IES","NO_IES","TP_CATEGORIA_ADMINISTRATIVA","TP_ORGANIZACAO_ACADEMICA","CO_CURSO","NO_CURSO","CO_REGIAO","CO_UF","CO_MUNICIPIO","TP_GRAU_ACADEMICO","TP_MODALIDADE_ENSINO","CO_CINE_ROTULO","NO_CINE_ROTULO","NU_ANO_INGRESSO","NU_ANO_REFERENCIA","NU_PRAZO_INTEGRALIZACAO","QT_INGRESSANTE","QT_PERMANENCIA","QT_CONCLUINTE","QT_DESISTENCIA","QT_FALECIDO","TAP","TCA","TDA","TCAN","TADA"]
rot = {"0614C01": "Ciência da computação", "0421D01": "Direito", "0912M01": "Medicina", "0413A01": "Administração"}
wb = openpyxl.Workbook(); ws = wb.active
ws.append(["INDICADORES DE TRAJETÓRIA"]); ws.append([]); ws.append(cols)
for co in range(600):
    r = random.choice(list(rot)); ing = random.randint(20, 300)
    for ref in (2024, 2025):
        tca = random.uniform(20, 70); tda = random.uniform(20, 70)
        ws.append([random.randint(1, 40), "UNIVERSIDADE TESTE", random.choice([1, 4, 5]), 1, co, rot[r].upper(), 3, 35, 3550308, 1, random.choice([1, 2]), r, rot[r], 2016, ref, 5, ing, 0, 0, 0, 0, round(100 - tca - tda, 2), round(tca, 2), round(tda, 2), 0, 0])
bio = io.BytesIO(); wb.save(bio)
with zipfile.ZipFile(root / "trajetoria" / "trajetoria_2016_2025.zip", "w", zipfile.ZIP_DEFLATED) as z:
    z.writestr("indicadores_trajetoria_educacao_superior_2016_2025.xlsx", bio.getvalue())
# CAGED com município e grau
(root / "caged").mkdir(parents=True, exist_ok=True)
cbos = ["2251", "2410", "2124", "2521", "2235"]
d = pd.DataFrame({"cbo4": [random.choice(cbos) for _ in range(5000)], "uf": [random.choice(["35", "33", "31"]) for _ in range(5000)],
                  "municipio": [random.choice(["355030", "330455", "310620", "999999"]) for _ in range(5000)],
                  "grau": [random.choice(["9", "7", "10"]) for _ in range(5000)], "salario": [random.uniform(1500, 20000) for _ in range(5000)]})
d.to_csv(root / "caged" / "adm2_202509.csv.gz", index=False)
pd.DataFrame({"grau": ["7"] * 500 + ["9"] * 500, "salario": [random.uniform(1500, 2500) for _ in range(500)] + [random.uniform(3000, 6000) for _ in range(500)]}).to_csv(root / "caged" / "base_202509.csv.gz", index=False)
# IBGE e visto
json.dump([{"municipio-id": 3550308, "municipio-nome": "São Paulo", "UF-sigla": "SP"}, {"municipio-id": 3304557, "municipio-nome": "Rio de Janeiro", "UF-sigla": "RJ"},
           {"municipio-id": 3106200, "municipio-nome": "Belo Horizonte", "UF-sigla": "MG"}] * 2000, open(root / "ibge_municipios.json", "w"))
json.dump({"postos": {"São Paulo": ["NA", "1 Month", "< 0.5 Month", "< 0.5 Month"], "Brasília": ["NA", "2 Months", "< 0.5 Month", "1 Month"]}, "atualizado": "21-OCT-2026", "coletado": "2026-12-06"}, open(root / "visto_eua.json", "w"))
print("ok")

# CAPES
import random as _r
(root / "capes").mkdir(parents=True, exist_ok=True)
_h = "AN_BASE;NM_GRANDE_AREA_CONHECIMENTO;NM_AREA_AVALIACAO;CD_ENTIDADE_EMEC;SG_ENTIDADE_ENSINO;NM_ENTIDADE_ENSINO;DS_DEPENDENCIA_ADMINISTRATIVA;SG_UF_PROGRAMA;NM_MUNICIPIO_PROGRAMA_IES;NM_MODALIDADE_PROGRAMA;CD_PROGRAMA_IES;NM_PROGRAMA_IES;NM_GRAU_PROGRAMA;CD_CONCEITO_PROGRAMA;AN_INICIO_PROGRAMA;DS_SITUACAO_PROGRAMA"
_rows = [_h]
for _i in range(120):
    _a = _r.choice(["DIREITO", "MEDICINA I", "CIÊNCIA DA COMPUTAÇÃO", "ADMINISTRAÇÃO PÚBLICA E DE EMPRESAS, CIÊNCIAS CONTÁBEIS E TURISMO"])
    _rows.append(f"2024;CIÊNCIAS;{_a};{_r.randint(1,40)};UFT{_i%40};UNIVERSIDADE FEDERAL TESTE {_i%40};{_r.choice(['PÚBLICA','PRIVADA'])};{_r.choice(['SP','RJ','MG'])};CIDADE;{_r.choice(['ACADÊMICO','PROFISSIONAL'])};{1000+_i}P1;PROGRAMA {_i};{_r.choice(['MESTRADO','MESTRADO/DOUTORADO','DOUTORADO'])};{_r.randint(3,7)};2010;EM FUNCIONAMENTO")
(root / "capes" / "br-capes-colsucup-prog-2024-2025-12-01.csv").write_text("\n".join(_rows), encoding="latin-1")

# segunda competência do CAGED (boletim mensal)
_d2 = d.copy()
_d2["salario"] = _d2["salario"] * 1.03
_d2.to_csv(root / "caged" / "adm2_202510.csv.gz", index=False)
