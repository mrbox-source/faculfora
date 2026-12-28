"""Páginas dos serviços adicionais e enriquecimento das páginas existentes."""
from __future__ import annotations

import json
from collections import defaultdict

from . import europe
from .br_extra import CARREIRAS, carreira
from .etl import slugify

ISO_EUROPA = {"portugal": "Portugal", "alemanha": "Alemanha", "franca": "França", "espanha": "Espanha", "italia": "Itália",
              "irlanda": "Irlanda", "holanda": "Holanda", "austria": "Áustria", "belgica": "Bélgica", "suecia": "Suécia",
              "finlandia": "Finlândia", "noruega": "Noruega", "dinamarca": "Dinamarca", "polonia": "Polônia",
              "hungria": "Hungria", "republica-tcheca": "República Tcheca", "reino-unido": "Reino Unido"}


def enrich(us: dict, br: dict, ex: dict):
    """Anexa dados novos às estruturas já existentes (antes da renderização)."""
    sal, fies, prouni, ind, sisu = ex["salarios"], ex["fies"], ex["prouni"], ex["indicadores"], ex["sisu"]
    sisu_by_slug = {c["slug"]: c for c in sisu["cursos"]}
    # CPC por rótulo Cine (via código do curso)
    cpc_by_slug = defaultdict(list)
    ies_nome = {k: v for k, v in br.get("ies", {}).items()}
    for co, c in ind["cpc"].items():
        sl = br.get("curso_map", {}).get(co)
        if sl and c.get("cpc"):
            i = ies_nome.get(c["co_ies"], {})
            cpc_by_slug[sl].append({**c, "ies": i.get("nome", ""), "sigla": i.get("sigla", ""),
                                    "ies_slug": ies_slug(i) if i else None})
    for c in br["cursos"]:
        k, info = carreira(c["slug"])
        c["carreira"] = k
        c["salario"] = sal.get(k) if k else None
        c["fies"] = fies["por_slug"].get(c["slug"])
        c["prouni"] = prouni["por_curso"].get(c["slug"])
        top = sorted(cpc_by_slug.get(c["slug"], []), key=lambda x: (-(x["cpc"] or 0), -(x["enade"] or 0)))
        c["cpc_top"] = top[:20]
        c["cpc_5"] = sum(1 for x in top if x["cpc"] == 5)
        c["sisu"] = sisu_by_slug.get(c["slug"])
    uis = ex["uis"].get("por_pais", {}) if ex["uis"] else {}
    for p in europe.PAISES:
        p["brasileiros"] = uis.get(ISO_EUROPA.get(p["slug"], ""))
    us["brasileiros_eua"] = uis.get("Estados Unidos")
    try:
        from .render_novos import enrich_novos
        enrich_novos(us, br, ex)
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception("enrich_novos falhou")
    try:
        from .render_mais import enrich_mais
        enrich_mais(us, br, ex)
    except Exception:  # noqa: BLE001
        import logging
        logging.getLogger(__name__).exception("enrich_mais falhou")


def ies_slug(i: dict) -> str:
    return slugify(f"{i.get('sigla') or ''}-{i['nome']}") if i.get("sigla") else slugify(i["nome"])


def build_extra(s, us: dict, br: dict, ex: dict) -> list:
    idx = []
    fx = s.ctx["fx"]
    sisu, ind, prouni, fies, sal, enem = ex["sisu"], ex["indicadores"], ex["prouni"], ex["fies"], ex["salarios"], ex["enem"]
    ano_sisu, ano_ind = sisu.get("ano"), ind.get("ano")

    # ------------------------------------------------ Instituições brasileiras (hub)
    insts = []
    sisu_by_co = {i["co_ies"]: i for i in sisu["ies"].values()}
    cpc_by_ies = defaultdict(list)
    for k, c in ind["cpc"].items():
        cpc_by_ies[c["co_ies"]].append({**c, "curso_slug": br.get("curso_map", {}).get(k)})
    for co, i in br.get("ies", {}).items():
        sl = ies_slug(i)
        igc = ind["igc"].get(co)
        cursos_cpc = sorted(cpc_by_ies.get(co, []), key=lambda x: -(x["cpc"] or 0))
        insts.append({**i, "slug": sl, "igc": igc, "cpc": cursos_cpc, "sisu": sisu_by_co.get(co),
                      "prouni": prouni["por_ies"].get(co, []), "fies": sorted(fies["por_ies"].get(co, []), key=lambda x: x["curso"])})
    seen = set()
    for i in sorted(insts, key=lambda i: -i["matriculas"]):
        if i["slug"] in seen:
            i["slug"] = f"{i['slug']}-{i['co']}"
        seen.add(i["slug"])
    inst_by_co = {i["co"]: i for i in insts}
    br["ies_url"] = {}
    for i in insts:
        if i["matriculas"] < 50 and not i["igc"] and not i["sisu"]:
            continue
        br["ies_url"][i["co"]] = f"/brasil/instituicao/{i['slug']}/"
        s.page(f"/brasil/instituicao/{i['slug']}/", "br_instituicao.html", 0.5, i=i, ano_ind=ano_ind, ano_sisu=ano_sisu,
               ano_prouni=prouni["ano"], ano_fies=fies["ano"])
        idx.append({"t": f"{i['sigla'] + ' – ' if i['sigla'] else ''}{i['nome']}", "u": f"/brasil/instituicao/{i['slug']}/", "k": i["uf"]})
    ranking = sorted([i for i in insts if i["igc"] and i["igc"].get("igc")], key=lambda i: -i["igc"]["igc"])
    s.page("/brasil/instituicoes/", "br_instituicoes.html", 0.8, insts=ranking, ano_ind=ano_ind)

    # ------------------------------------------------ Sisu
    if sisu["ofertas"]:
        for o in sisu["ofertas"]:
            inst = inst_by_co.get(o["co_ies"])
            cpc = ind["cpc"].get(o["co"])
            s.page(f"/sisu/{o['ies_slug']}/{o['slug']}/", "sisu_oferta.html", 0.6, o=o, inst=inst, cpc=cpc, ano=ano_sisu,
                   ano_ind=ano_ind, br_slug=br.get("curso_map", {}).get(o["co"]))
        for i in sisu["ies"].values():
            s.page(f"/sisu/{i['slug']}/", "sisu_ies.html", 0.6, i=i, ano=ano_sisu, inst=inst_by_co.get(i["co_ies"]))
            idx.append({"t": f"Notas de corte Sisu {i['sigla'] or i['nome']}", "u": f"/sisu/{i['slug']}/", "k": "Sisu"})
        for c in sisu["cursos"]:
            s.page(f"/sisu/curso/{c['slug']}/", "sisu_curso.html", 0.7, c=c, ano=ano_sisu)
            idx.append({"t": f"Nota de corte {c['nome']} (Sisu)", "u": f"/sisu/curso/{c['slug']}/", "k": "Sisu"})
        s.page("/sisu/", "sisu_index.html", 0.9, cursos=sisu["cursos"], ies=sorted(sisu["ies"].values(), key=lambda i: i["nome"]),
               ano=ano_sisu, top=sorted([o for o in sisu["ofertas"] if o["nota_ac"]], key=lambda o: -o["nota_ac"])[:30])
        ofertas_js = [{"t": f"{o['curso']} – {o['sigla'] or o['ies']} ({o['turno']}, {o['municipio']}/{o['uf']})",
                       "u": f"/sisu/{o['ies_slug']}/{o['slug']}/", "c": o["nota_ac"],
                       "p": o["pesos"]["p"] if o["pesos"] else [1, 1, 1, 1, 1]} for o in sisu["ofertas"]]
        (s.out / "sisu").mkdir(exist_ok=True)
        (s.out / "sisu" / "ofertas.json").write_text(json.dumps(ofertas_js, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    s.page("/calculadora-sisu/", "calc_sisu.html", 0.9, ano=ano_sisu, tem=bool(sisu["ofertas"]))

    # ------------------------------------------------ Salários, mensalidades, ProUni
    if sal:
        uniq = {v["slug"]: v for v in sal.values()}
        lst = sorted(uniq.values(), key=lambda x: -x["mediana"])
        br_by_car = defaultdict(list)
        for c in br["cursos"]:
            if c.get("salario"):
                br_by_car[c["salario"]["slug"]].append(c)
        s.page("/salarios/", "salarios_index.html", 0.8, lst=lst)
        for x in lst:
            s.page(f"/salarios/{x['slug']}/", "salario.html", 0.6, x=x, cursos=br_by_car.get(x["slug"], []))
            idx.append({"t": f"Salário de {x['profissao']}", "u": f"/salarios/{x['slug']}/", "k": "Salário"})
    if fies["por_slug"]:
        nomes = {c["slug"]: c["nome"] for c in br["cursos"]}
        lst = sorted([{"slug": k, "nome": nomes.get(k, k.replace('-', ' ').capitalize()), **v} for k, v in fies["por_slug"].items() if v["n"] >= 5],
                     key=lambda x: -x["mediana"])
        s.page("/mensalidades/", "mensalidades.html", 0.8, lst=lst, ano=fies["ano"], br_slugs=set(nomes))
    if prouni["por_curso"]:
        nomes = {c["slug"]: c["nome"] for c in br["cursos"]}
        lst = sorted([{"slug": k, "nome": nomes.get(k, k.replace('-', ' ').capitalize()), **v} for k, v in prouni["por_curso"].items()],
                     key=lambda x: -x["bolsas"])[:150]
        s.page("/prouni/", "prouni.html", 0.7, lst=lst, ano=prouni["ano"], br_slugs=set(nomes))

    # ------------------------------------------------ ENEM
    if enem["municipios"]:
        s.page("/enem/", "enem_index.html", 0.8, e=enem)
        for u in enem["ufs"]:
            s.page(f"/enem/{u['slug']}/", "enem_uf.html", 0.6, u=u, ano=enem["ano"])
            used = set()
            for m in u["municipios"]:
                sl = m["slug"] if m["slug"] not in used else f"{m['slug']}-{m['co']}"
                used.add(sl)
                m["url"] = f"/enem/{u['slug']}/{sl}/"
        for u in enem["ufs"]:
            for m in u["municipios"]:
                s.page(m["url"], "enem_municipio.html", 0.4, mu=m, u=u, ano=enem["ano"], total=len(enem["municipios"]),
                       noindex=m["n"] < 1000)
            idx.append({"t": f"Nota média do ENEM em {u['nome']}", "u": f"/enem/{u['slug']}/", "k": "ENEM"})

    # ------------------------------------------------ Portugal (InfoCursos)
    pt = ex["infocursos"]
    if pt["cursos"]:
        s.page("/portugal/cursos/", "pt_index.html", 0.8, pt=pt)
        for c in pt["cursos"]:
            s.page(f"/portugal/curso/{c['slug']}/", "pt_curso.html", 0.6, c=c, ano=pt["ano"])
            idx.append({"t": f"{c['nome']} em Portugal", "u": f"/portugal/curso/{c['slug']}/", "k": "Portugal"})
        for i in pt["inst"]:
            s.page(f"/portugal/instituicao/{i['slug']}/", "pt_inst.html", 0.5, i=i, ano=pt["ano"])
            idx.append({"t": i["nome"], "u": f"/portugal/instituicao/{i['slug']}/", "k": "Portugal"})

    # ------------------------------------------------ Canadá
    ca = ex["statcan"]
    if ca:
        s.page("/estudar-no-canada/", "ca_index.html", 0.9, ca=ca, bras=ex["uis"].get("por_pais", {}).get("Canadá") if ex["uis"] else None)
        for p in ca["prov"]:
            if p["geo"] != "Canada":
                s.page(f"/estudar-no-canada/{p['slug']}/", "ca_prov.html", 0.6, p=p, ca=ca)
        idx.append({"t": "Estudar no Canadá", "u": "/estudar-no-canada/", "k": "País"})

    # ------------------------------------------------ Austrália
    au = ex["cricos"]
    if au:
        s.page("/estudar-na-australia/", "au_index.html", 0.9, au=au, bras=ex["uis"].get("por_pais", {}).get("Austrália") if ex["uis"] else None)
        for u in au["unis"]:
            s.page(f"/australia/universidade/{u['slug']}/", "au_uni.html", 0.5, u=u)
            idx.append({"t": u["nome"], "u": f"/australia/universidade/{u['slug']}/", "k": "Austrália"})
        idx.append({"t": "Estudar na Austrália", "u": "/estudar-na-australia/", "k": "País"})

    # ------------------------------------------------ UNESCO
    if ex["uis"]:
        s.page("/brasileiros-no-exterior/", "uis.html", 0.8, uis=ex["uis"])

    # ------------------------------------------------ Ferramentas (grupo 3)
    s.page("/ferramentas/", "ferramentas.html", 0.7)
    s.page("/conversor-sat-act/", "conv_sat.html", 0.7)
    s.page("/conversor-toefl-ielts/", "conv_toefl.html", 0.7)
    s.page("/calendario-de-inscricoes/", "calendario.html", 0.8)
    req = sorted([u for u in us["unis"] if u["sat"] or u["act"]], key=lambda u: -((u["sat"][0] + u["sat"][1]) / 2 if u["sat"] else 0))
    s.page("/eua/requisitos-de-admissao/", "requisitos.html", 0.7, unis=req)
    # Brasil x exterior por carreira
    us_by_isced = defaultdict(list)
    for c in us["courses"]:
        if c["isced"]:
            us_by_isced[c["isced"]].append(c)
    pt_by_slug = {c["slug"]: c for c in pt["cursos"]} if pt["cursos"] else {}
    comps = []
    for c in br["cursos"]:
        if not c.get("carreira") or c["slug"] != c["carreira"]:
            continue
        eua = sorted(us_by_isced.get(c["isced"], []), key=lambda x: -x["formados"])[:1]
        ptc = pt_by_slug.get(c["slug"]) or next((v for k, v in pt_by_slug.items() if k.startswith(c["slug"])), None)
        ca_val = None
        if ca:
            nat = next((p for p in ca["prov"] if p["geo"] == "Canada"), None)
            ca_val = nat
        comps.append({"c": c, "eua": eua[0] if eua else None, "pt": ptc, "ca": ca_val})
    for x in comps:
        s.page(f"/brasil-vs-exterior/{x['c']['slug']}/", "bvx.html", 0.7, x=x, paises=europe.PAISES)
        idx.append({"t": f"{x['c']['nome']}: Brasil ou exterior?", "u": f"/brasil-vs-exterior/{x['c']['slug']}/", "k": "Comparação"})
    s.page("/brasil-vs-exterior/", "bvx_index.html", 0.8, comps=comps)
    idx += [{"t": "Calculadora de nota do Sisu", "u": "/calculadora-sisu/", "k": "Ferramenta"},
            {"t": "Conversor SAT ↔ ACT", "u": "/conversor-sat-act/", "k": "Ferramenta"},
            {"t": "Conversor TOEFL ↔ IELTS", "u": "/conversor-toefl-ielts/", "k": "Ferramenta"},
            {"t": "Calendário de inscrições", "u": "/calendario-de-inscricoes/", "k": "Ferramenta"}]
    return idx
