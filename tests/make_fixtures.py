"""Gera arquivos falsos no formato das fontes reais para testar o pipeline offline."""
import io, random, sys, zipfile
from pathlib import Path
random.seed(1)
root = Path(sys.argv[1] if len(sys.argv) > 1 else "_test") / "raw"
(root / "scorecard").mkdir(parents=True, exist_ok=True); (root / "inep").mkdir(parents=True, exist_ok=True)
states = ["CA", "NY", "MA", "TX", "FL"]
cols = ["UNITID","INSTNM","CITY","STABBR","INSTURL","PREDDEG","HIGHDEG","CONTROL","ADM_RATE","SATVR25","SATVR75","SATMT25","SATMT75","SAT_AVG","ACTCM25","ACTCM75","UGDS","UGDS_NRA","TUITIONFEE_IN","TUITIONFEE_OUT","COSTT4_A","C150_4","RET_FT4","MD_EARN_WNE_P10","GRAD_DEBT_MDN","CURROPER","EXTRA1"]
rows = [",".join(cols)]
for i in range(80):
    rows.append(",".join(str(x) for x in [100000+i, f'"University {i} of Test"', "Boston", random.choice(states), f"www.u{i}.edu", 3, 4, random.choice([1,2]), round(random.uniform(.04,.9),4), 600, 720, 620, 780, 1350, 28, 33, random.randint(500,30000), round(random.random()*.15,4), 12000, random.randint(25000,62000), random.randint(40000,85000), round(random.random(),4), .9, random.choice([55000, 80000, "PrivacySuppressed"]), 20000, 1, "x"]))
rows.append(",".join(str(x) for x in [999999,"Small College","X","CA","",3,3,1,"NULL","NULL","NULL","NULL","NULL","NULL","NULL","NULL",100,"NULL","NULL","NULL","NULL","NULL","NULL","NULL","NULL",1,"x"]))
with zipfile.ZipFile(root/"scorecard"/"Most-Recent-Cohorts-Institution_11022026.zip","w") as z:
    z.writestr("Most-Recent-Cohorts-Institution.csv", "\n".join(rows))
fcols = ["UNITID","OPEID6","INSTNM","CONTROL","MAIN","CIPCODE","CIPDESC","CREDLEV","CREDDESC","IPEDSCOUNT1","IPEDSCOUNT2","DEBT_ALL_STGP_EVAL_MDN","EARN_MDN_1YR","EARN_MDN_4YR","EARN_MDN_4YR_NAT"]
fr = [",".join(fcols)]
cips = [("1107","Computer Science."),("5202","Business Administration, Management and Operations."),("5138","Registered Nursing."),("2201","Law."),("4506","Economics."),("1499","Engineering, Other.")]
for i in range(80):
    for cip, d in random.sample(cips, 4):
        for lev in (3, 5):
            fr.append(",".join(str(x) for x in [100000+i, 1, f'"University {i} of Test"', 1, 1, cip, f'"{d}"', lev, "Bachelor", 50, random.randint(10,400), 25000, random.choice([50000,62000,"PrivacySuppressed"]), random.choice([70000,90000,110000,"PrivacySuppressed"]), 85000]))
with zipfile.ZipFile(root/"scorecard"/"Most-Recent-Cohorts-Field-of-Study_10152026.zip","w") as z:
    z.writestr("Most-Recent-Cohorts-Field-of-Study.csv", "\n".join(fr))
# INEP
cc = ["NU_ANO_CENSO","NO_REGIAO","SG_UF","NO_MUNICIPIO","TP_REDE","CO_IES","NO_CURSO","CO_CURSO","TP_NIVEL_ACADEMICO","TP_GRAU_ACADEMICO","TP_MODALIDADE_ENSINO","CO_CINE_ROTULO","NO_CINE_ROTULO","CO_CINE_AREA_DETALHADA","NO_CINE_AREA_DETALHADA","NO_CINE_AREA_GERAL","QT_VG_TOTAL","QT_INSCRITO_TOTAL","QT_ING","QT_MAT","QT_CONC","CO_MUNICIPIO","QT_ING_FEM","QT_ING_MASC","QT_ING_18_24","QT_ING_25_29","QT_ING_30_34","QT_ING_NOTURNO","QT_ING_PROCESCPUBLICA","QT_ING_RESERVA_VAGA","QT_ING_FIES","QT_ING_PROUNII","QT_ING_PRETA","QT_ING_PARDA","QT_ING_BRANCA"]
cr = [";".join(cc)]
rot = [("0614C01","Ciência da computação","0614","Ciência da computação"),("0421D01","Direito","0421","Direito"),("0912M01","Medicina","0912","Medicina"),("0413A01","Administração","0413","Gestão e administração")]
for k in range(600):
    r = random.choice(rot); uf = random.choice(["SP","RJ","MG","BA","RS"])
    cr.append(";".join(str(x) for x in [2025,"Sudeste",uf,{"SP":"São Paulo","RJ":"Rio de Janeiro","MG":"Belo Horizonte","BA":"Salvador","RS":"Porto Alegre"}[uf],random.choice([1,2]),random.randint(1,40),r[1].upper(),k,1,1,random.choice([1,2]),r[0],r[1],r[3] and r[2],r[3],"Área geral",random.randint(20,300),random.randint(20,3000),random.randint(10,200),random.randint(50,900),random.randint(5,150),{"SP":3550308,"RJ":3304557,"MG":3106200,"BA":2927408,"RS":4314902}[uf]]+[random.randint(0,60) for _ in range(13)]))
ic = ["CO_IES","NO_IES","SG_IES","TP_ORGANIZACAO_ACADEMICA"]
ir = [";".join(ic)] + [f"{i};Universidade Federal Teste {i};UFT{i};{4 if i % 7 == 0 else 1}" for i in range(1,41)]
with zipfile.ZipFile(root/"inep"/"microdados_censo_educacao_superior_2025.zip","w") as z:
    z.writestr("microdados_censo_educacao_superior_2025/dados/MICRODADOS_CADASTRO_CURSOS_2025.CSV", "\n".join(cr).encode("latin-1"))
    z.writestr("microdados_censo_educacao_superior_2025/dados/MICRODADOS_ED_SUP_IES_2025.CSV", "\n".join(ir).encode("latin-1"))
print("ok")
