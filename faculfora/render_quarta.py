"""Quarta leva: Sisu do ano/resultado do ENEM, comparador de cursos, perfil dos ingressantes, pós-graduação
(CAPES), institutos federais, "quanto preciso tirar", relatórios automáticos por edição, glossário, favoritos
e tabelas incorporáveis."""
from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
from collections import defaultdict

from . import agenda, curadoria
from .br_extra import carreira
from .etl import slugify

log = logging.getLogger("faculfora.render_quarta")

UF_NOME = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
           "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul",
           "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí",
           "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima",
           "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins"}

GLOSSARIO = [
    ("Enade", "enade", "Exame Nacional de Desempenho dos Estudantes, prova do INEP feita pelos formandos de cada curso a cada três anos. O resultado vira o Conceito Enade, de 1 a 5."),
    ("IDD", "idd", "Indicador de Diferença entre os Desempenhos Observado e Esperado. Compara a nota dos formandos no Enade com a nota que tiveram no ENEM ao entrar: mede quanto o curso acrescentou. Vai de 1 a 5."),
    ("CPC", "cpc", "Conceito Preliminar de Curso, nota de 1 a 5 do INEP que combina Enade, IDD, corpo docente (titulação e regime de trabalho) e a percepção dos alunos sobre o curso."),
    ("IGC", "igc", "Índice Geral de Cursos, nota de 1 a 5 da instituição inteira: média dos CPCs da graduação ponderada pelas matrículas, somada às notas da pós-graduação avaliadas pela CAPES."),
    ("Conceito CAPES", "conceito-capes", "Nota de 3 a 7 que a CAPES atribui a cada programa de mestrado e doutorado na avaliação quadrienal. 6 e 7 indicam padrão internacional; abaixo de 3 o programa é descredenciado."),
    ("Taxa de desistência (evasão)", "evasao", "Percentual de quem entrou no curso em determinado ano e abandonou, trancou ou mudou de curso até o ano de referência. Calculada pelo INEP nos Indicadores de Trajetória."),
    ("Taxa de conclusão (TCA)", "tca", "Percentual dos ingressantes de um ano que concluíram o curso até o ano de referência (Indicadores de Trajetória do INEP)."),
    ("Nota de corte", "nota-de-corte", "Menor nota com que um candidato foi aprovado numa modalidade de concorrência de um curso no Sisu. Muda a cada edição, conforme a concorrência."),
    ("Ampla concorrência (AC)", "ampla-concorrencia", "Vagas do Sisu disputadas por todos os candidatos, sem reserva de cotas."),
    ("Cotas (Lei 12.711/2012)", "cotas", "Reserva de vagas em instituições federais para quem cursou o ensino médio em escola pública, com subdivisões por renda, cor ou raça, deficiência e quilombolas."),
    ("Peso", "peso", "Multiplicador que cada curso aplica a cada prova do ENEM no Sisu. Um peso maior em matemática, por exemplo, faz essa nota contar mais na média."),
    ("Média ponderada", "media-ponderada", "Soma das notas multiplicadas pelos pesos, dividida pela soma dos pesos. É a nota que o Sisu compara com a nota de corte."),
    ("TRI", "tri", "Teoria de Resposta ao Item, método do ENEM que dá notas diferentes para o mesmo número de acertos conforme a coerência das respostas."),
    ("ProUni", "prouni", "Programa Universidade para Todos: bolsas integrais e parciais em faculdades privadas para estudantes de baixa renda, selecionados pela nota do ENEM."),
    ("FIES", "fies", "Fundo de Financiamento Estudantil: financiamento da mensalidade em faculdades privadas, pago depois da formatura, sem juros reais na modalidade Fies."),
    ("Lista de espera", "lista-de-espera", "Etapa do Sisu em que quem não foi aprovado na chamada regular manifesta interesse em continuar concorrendo à vaga da primeira opção."),
    ("Bacharelado, licenciatura e tecnológico", "graus", "Os três graus da graduação: o bacharelado forma para o mercado em geral; a licenciatura forma professores; o tecnológico é mais curto (2 a 3 anos) e focado numa área profissional."),
    ("EAD", "ead", "Educação a distância: graduação com aulas majoritariamente online e encontros em polos. O diploma tem a mesma validade do presencial."),
    ("Polo EAD", "polo", "Unidade física cadastrada no MEC onde o aluno de curso a distância faz provas e atividades presenciais."),
    ("Censo da Educação Superior", "censo", "Levantamento anual do INEP com todos os cursos de graduação do Brasil: vagas, candidatos, ingressantes, matrículas e concluintes."),
    ("Novo CAGED", "caged", "Registro mensal do Ministério do Trabalho com as admissões e demissões com carteira assinada, incluindo o salário de contratação."),
    ("Revalida", "revalida", "Exame do INEP para revalidar diplomas de medicina obtidos no exterior, em duas etapas: prova teórica e prova de habilidades clínicas."),
    ("Mestrado profissional", "mestrado-profissional", "Mestrado voltado à prática profissional, com o mesmo valor legal do acadêmico. Costuma ser pago em instituições privadas."),
    ("Instituto Federal", "instituto-federal", "Instituição federal de educação profissional e superior: oferece cursos técnicos, tecnológicos, licenciaturas e bacharelados gratuitos."),
]


def _med(v):
    v = [x for x in v if x is not None]
    return statistics.median(v) if v else None


def _ed_key(e):
    a, _, b = str(e).partition("/")
    return (int(a) if a.isdigit() else 0, int(b) if b.isdigit() else 0)


def build_quarta(s, us: dict, br: dict, ex: dict) -> list:
    idx = []
    hoje = dt.date.today()
    sisu = ex.get("sisu") or {}
    curso_map = br.get("curso_map", {})
    cursos = {c["slug"]: c for c in br.get("cursos", [])}
    perfil = br.get("perfil", {})
    nv = ex.get("novos") or {}
    traj = (nv.get("trajetoria") or {}).get("resumo", {})
    fies = (ex.get("fies") or {}).get("por_slug", {})
    sal = ex.get("salarios") or {}

    # Sisu por curso (slug do Censo): mediana das notas de corte AC
    sisu_slug = defaultdict(list)
    for o in sisu.get("ofertas", []):
        sl = curso_map.get(o["co"])
        if sl and o.get("nota_ac"):
            sisu_slug[sl].append(o["nota_ac"])

    def ficha(sl):
        c = cursos.get(sl)
        if not c:
            return None
        k, _ = carreira(sl)
        x = sal.get(k) if k == sl else None
        t = traj.get(sl) or {}
        p = perfil.get(sl) or {}
        notas = sisu_slug.get(sl, [])
        return {"slug": sl, "nome": c["nome"], "area": c.get("area_geral", ""), "grau": c.get("grau"),
                "vagas": c["vagas"], "ingressantes": c["ingressantes"], "matriculas": c["matriculas"],
                "concluintes": c["concluintes"], "conc": c["conc"], "pct_publica": c["pct_publica"], "pct_ead": c["pct_ead"],
                "cursos": c["cursos"], "tda": t.get("tda"), "tca": t.get("tca"),
                "salario": x["mediana"] if x else None, "contratacoes": x["n"] if x else None, "profissao": x["profissao"] if x else None,
                "mensalidade": (fies.get(sl) or {}).get("mediana"),
                "sisu": _med(notas), "sisu_n": len(notas), "perfil": _perfil(p)}

    # ------------------------------------------------ 2. comparador de cursos
    fichas = {sl: f for sl in cursos if (f := ficha(sl)) and f["ingressantes"] >= 300}
    (s.out / "dados").mkdir(parents=True, exist_ok=True)
    (s.out / "dados" / "cursos-comparar.json").write_text(json.dumps(
        {sl: {k: v for k, v in f.items()} for sl, f in fichas.items()}, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    pares = _pares(fichas)
    for a, b in pares:
        fa, fb = fichas[a], fichas[b]
        s.page(f"/comparar-cursos/{a}-ou-{b}/", "curso_comparar.html", 0.5, a=fa, b=fb, ano=br.get("ano"),
               outros=[p for p in pares if (a in p or b in p) and p != (a, b)][:8], nomes={k: v["nome"] for k, v in fichas.items()})
    if fichas:
        s.page("/comparar-cursos/", "cursos_comparar_index.html", 0.8, pares=pares, nomes={k: v["nome"] for k, v in fichas.items()},
               lista=sorted(fichas.values(), key=lambda f: f["nome"]))
        idx.append({"t": "Comparar cursos: salário, evasão, vagas e nota do Sisu", "u": "/comparar-cursos/", "k": "Ferramenta"})
        idx += [{"t": f"{fichas[a]['nome']} ou {fichas[b]['nome']}?", "u": f"/comparar-cursos/{a}-ou-{b}/", "k": "Comparar cursos"} for a, b in pares]
    log.info("Comparador de cursos: %d fichas, %d pares", len(fichas), len(pares))

    # ------------------------------------------------ 6. quanto preciso tirar
    if sisu.get("ofertas"):
        s.page("/sisu/quanto-preciso/", "sisu_quanto.html", 0.8, ano=sisu.get("ano"))
        idx.append({"t": "Sisu: quanto preciso tirar em cada prova?", "u": "/sisu/quanto-preciso/", "k": "Ferramenta"})

    # ------------------------------------------------ 1. Sisu do ano e resultado do ENEM
    ed = curadoria.SISU_EDICAO or {}
    ano_sisu = ed.get("ano") or (hoje.year + (1 if hoje.month >= 11 else 0))
    eventos = [e for e in agenda.proximos(hoje) if e["slug"] in ("enem-resultado", "sisu", "sisu-resultado", "sisu-espera", "prouni-1", "fies-1")
               and e["inicio"].year == ano_sisu]
    eventos.sort(key=lambda e: (e["inicio"], e["fim"]))
    disputados = sorted([c for c in sisu.get("cursos", []) if c.get("media") and c["n"] >= 10], key=lambda c: -c["media"])[:15]
    concorridos = sorted([o for o in sisu.get("ofertas", []) if o.get("vagas")], key=lambda o: -(o["inscritos"] / o["vagas"]))[:15]
    s.page(f"/sisu-{ano_sisu}/", "sisu_edicao.html", 0.9, ano=ano_sisu, ed=ed, eventos=eventos, base=sisu.get("ano"),
           n_ofertas=len(sisu.get("ofertas", [])), vagas=sum(o["vagas"] for o in sisu.get("ofertas", [])),
           disputados=disputados, concorridos=concorridos, edicoes=(ex.get("sisu_hist") or {}).get("edicoes", []))
    s.page(f"/resultado-enem-{ano_sisu - 1}/", "enem_resultado.html", 0.8, ano=ano_sisu - 1, ano_sisu=ano_sisu,
           ev=next((e for e in eventos if e["slug"] == "enem-resultado"), None), eventos=eventos, rg=curadoria.REGRAS, sm=curadoria.SALARIO_MINIMO)
    idx += [{"t": f"Sisu {ano_sisu}: datas, vagas e notas de corte", "u": f"/sisu-{ano_sisu}/", "k": "Sisu"},
            {"t": f"Resultado do ENEM {ano_sisu - 1}: o que fazer com a nota", "u": f"/resultado-enem-{ano_sisu - 1}/", "k": "ENEM"}]

    # ------------------------------------------------ 7. relatório automático da edição
    rels = []
    rel = _relatorio_sisu(sisu, ex.get("sisu_hist") or {}, curso_map, cursos)
    if rel:
        url = f"/relatorios/sisu-{rel['ano']}-notas-de-corte/"
        s.page(url, "relatorio_sisu.html", 0.7, r=rel)
        rels.append({"u": url, "t": rel["titulo"], "d": rel["resumo"], "o": f"{rel['ano']}-01"})
    meses = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto", "setembro", "outubro", "novembro", "dezembro"]
    cm = ex.get("caged_mensal") or {}
    comps = sorted(cm)
    for i in range(1, len(comps)):
        c, p_ = comps[i], comps[i - 1]
        a, b = cm[c], cm[p_]
        linhas_r = []
        for k, x in a.items():
            if k == "total" or k not in b:
                continue
            y = b[k]
            linhas_r.append({"slug": k, "profissao": x["profissao"], "mediana": x["mediana"], "n": x["n"], "antes": y["mediana"],
                             "n_antes": y["n"], "dif": 100 * (x["mediana"] / y["mediana"] - 1) if y["mediana"] else 0})
        if len(linhas_r) < 5:
            continue
        linhas_r.sort(key=lambda r: -r["mediana"])
        nome_mes = f"{meses[int(c[4:]) - 1]} de {c[:4]}"
        nome_ant = f"{meses[int(p_[4:]) - 1]} de {p_[:4]}"
        subiu = sum(1 for r in linhas_r if r["dif"] > 0)
        r = {"comp": c, "mes": nome_mes, "ant": nome_ant, "linhas": linhas_r, "subiu": subiu, "total": a.get("total"),
             "total_ant": b.get("total"), "maior": max(linhas_r, key=lambda r: r["dif"]), "menor": min(linhas_r, key=lambda r: r["dif"]),
             "topo": linhas_r[0]}
        url = f"/relatorios/salarios-de-admissao-{c[:4]}-{c[4:]}/"
        titulo = f"Salários de admissão em {nome_mes}: {subiu} de {len(linhas_r)} profissões pagaram mais que no mês anterior"
        s.page(url, "relatorio_caged.html", 0.6, r=r, titulo=titulo, prox=f"/relatorios/salarios-de-admissao-{comps[i+1][:4]}-{comps[i+1][4:]}/" if i + 1 < len(comps) else None,
               prev=f"/relatorios/salarios-de-admissao-{p_[:4]}-{p_[4:]}/" if i > 1 else None)
        rels.append({"u": url, "t": titulo, "d": f"Mediana de contratação de {len(linhas_r)} profissões de nível superior, Novo CAGED.", "o": f"{c[:4]}-{c[4:]}"})
        idx.append({"t": titulo, "u": url, "k": "Relatório"})
    if rels:
        rels.sort(key=lambda x: x["o"], reverse=True)
        s.page("/relatorios/", "relatorios_index.html", 0.6, itens=rels)
        if rel:
            idx.append({"t": rel["titulo"], "u": f"/relatorios/sisu-{rel['ano']}-notas-de-corte/", "k": "Relatório"})

    # ------------------------------------------------ 4. pós-graduação (CAPES)
    cp = ex.get("capes") or {}
    progs = cp.get("programas") or []
    if progs:
        ies_url = br.get("ies_url", {})
        for p in progs:
            p["url"] = ies_url.get(p["emec"])
        areas = defaultdict(list)
        for p in progs:
            areas[p["area_slug"]].append(p)
        lista = []
        for sl, lst in areas.items():
            lst.sort(key=lambda p: (-p["nota"], p["ies"]))
            dist = {n: sum(1 for p in lst if p["nota"] == n) for n in range(3, 8)}
            st = {"n": len(lst), "doutorado": sum(1 for p in lst if p["doutorado"]), "top": dist.get(6, 0) + dist.get(7, 0),
                  "publica": sum(1 for p in lst if p["rede"] == "Pública"), "dist": dist,
                  "ufs": sorted({p["uf"] for p in lst})}
            lista.append({"slug": sl, "nome": lst[0]["area"], "grande": lst[0]["grande"], "st": st})
            s.page(f"/pos-graduacao/{sl}/", "pos_area.html", 0.6, area=lst[0]["area"], slug=sl, progs=lst, st=st, ano=cp.get("ano"))
            idx.append({"t": f"Mestrado e doutorado em {lst[0]['area']}: notas CAPES", "u": f"/pos-graduacao/{sl}/", "k": "Pós-graduação"})
        lista.sort(key=lambda a: a["nome"])
        (s.out / "dados" / "pos-graduacao.json").write_text(json.dumps(
            [[p["nome"], p["sigla"], p["uf"], p["municipio"], p["grau"][:1] + ("P" if p["modalidade"] == "Profissional" else ""), p["nota"], p["area_slug"]]
             for p in progs], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        s.page("/pos-graduacao/", "pos_index.html", 0.8, areas=lista, n=len(progs), ano=cp.get("ano"),
               dist={n: sum(1 for p in progs if p["nota"] == n) for n in range(3, 8)})
        idx.append({"t": "Mestrado e doutorado: notas CAPES de todos os programas", "u": "/pos-graduacao/", "k": "Pós-graduação"})
        log.info("CAPES: %d programas em %d áreas", len(progs), len(lista))

    # ------------------------------------------------ 5. institutos federais
    linhas = br.get("_linhas_mais") or []
    ifs = [r for r in linhas if r.get("org") in (4, 5)]
    if ifs:
        por_uf = defaultdict(list)
        vistos = set()
        for r in sorted(ifs, key=lambda r: -r["ing"]):
            if r["ead"] and r["co"] in vistos:
                continue
            vistos.add(r["co"])
            por_uf[r["uf"]].append(r)
        resumo = []
        for uf, lst in por_uf.items():
            if uf not in UF_NOME or len(lst) < 5:
                continue
            lst.sort(key=lambda r: (r["municipio"], r["curso"]))
            st = {"n": len(lst), "vagas": sum(r["vagas"] for r in lst), "ing": sum(r["ing"] for r in lst),
                  "cidades": len({r["municipio"] for r in lst}), "inst": len({r["co_ies"] for r in lst}),
                  "grau": {g: sum(1 for r in lst if r["grau"] == g) for g in ("Tecnológico", "Licenciatura", "Bacharelado")}}
            resumo.append({"uf": uf, "nome": UF_NOME[uf], "st": st})
            s.page(f"/institutos-federais/{uf.lower()}/", "if_uf.html", 0.6, uf=uf, uf_nome=UF_NOME[uf], lst=lst, st=st, ano=br.get("ano"))
            idx.append({"t": f"Institutos Federais {('no' if uf in ('AC','AP','AM','CE','DF','ES','MA','PA','PI','PR','RJ','RN','RS','TO') else 'em')} {UF_NOME[uf]}: cursos superiores gratuitos", "u": f"/institutos-federais/{uf.lower()}/", "k": "Institutos Federais"})
        resumo.sort(key=lambda x: x["nome"])
        s.page("/institutos-federais/", "if_index.html", 0.8, ufs=resumo, ano=br.get("ano"),
               tot={"n": sum(x["st"]["n"] for x in resumo), "vagas": sum(x["st"]["vagas"] for x in resumo)})
        idx.append({"t": "Institutos Federais: cursos superiores gratuitos por estado", "u": "/institutos-federais/", "k": "Institutos Federais"})

    # ------------------------------------------------ 8. glossário
    s.page("/glossario/", "glossario.html", 0.6, termos=sorted(GLOSSARIO, key=lambda t: t[0].lower()))
    idx.append({"t": "Glossário: Enade, IDD, CPC, IGC, nota de corte e mais", "u": "/glossario/", "k": "Guia"})

    try:
        idx += build_guias(s, br, ex)
    except Exception:  # noqa: BLE001
        log.exception("Guias falharam")

    # ------------------------------------------------ 9. favoritos (só no navegador)
    s.page("/favoritos/", "favoritos.html", 0.1, noindex=True)
    return idx


def enrich_quarta(br: dict):
    """Antes da renderização: perfil dos ingressantes nas páginas de curso."""
    perfil = br.get("perfil", {})
    for c in br.get("cursos", []):
        c["perfil"] = _perfil(perfil.get(c["slug"]) or {})


def _perfil(p: dict) -> dict | None:
    ing = p.get("ing") or 0
    if ing < 100:
        return None
    pc = lambda k: (100 * p[k] / ing) if p.get(k) is not None else None  # noqa: E731
    idade = [("Até 17", pc("0_17")), ("18 a 24", pc("18_24")), ("25 a 29", pc("25_29")), ("30 a 34", pc("30_34")),
             ("35 a 39", pc("35_39")), ("40 ou mais", sum(v for v in (pc("40_49"), pc("50_59"), pc("60_mais")) if v) or None)]
    cor = [("Branca", pc("branca")), ("Parda", pc("parda")), ("Preta", pc("preta")), ("Amarela", pc("amarela")),
           ("Indígena", pc("indigena")), ("Não declarada", pc("cornd"))]
    return {"ing": ing, "fem": pc("fem"), "noturno": pc("noturno"), "escola_publica": pc("procescpublica"),
            "cotas": pc("reserva_vaga"), "fies": pc("fies"), "prouni": ((pc("prounii") or 0) + (pc("prounip") or 0)) if p.get("prounii") is not None else None,
            "financ": pc("financ"), "deficiencia": pc("deficiente"), "estrangeiros": pc("nacestrang"),
            "idade": [x for x in idade if x[1] is not None], "cor": [x for x in cor if x[1] is not None],
            "publica": 100 * p.get("ing_pub", 0) / ing}


def _pares(fichas: dict) -> list:
    """Pares que as pessoas realmente comparam: mesma área geral, entre os maiores cursos, mais pares clássicos."""
    classicos = [("medicina", "enfermagem"), ("direito", "administracao"), ("administracao", "ciencias-contabeis"),
                 ("ciencia-da-computacao", "sistemas-de-informacao"), ("ciencia-da-computacao", "engenharia-de-software"),
                 ("analise-e-desenvolvimento-de-sistemas", "ciencia-da-computacao"), ("psicologia", "pedagogia"),
                 ("engenharia-civil", "arquitetura-e-urbanismo"), ("medicina", "odontologia"), ("fisioterapia", "educacao-fisica"),
                 ("nutricao", "educacao-fisica"), ("farmacia", "biomedicina"), ("enfermagem", "fisioterapia"),
                 ("jornalismo", "publicidade-e-propaganda"), ("engenharia-mecanica", "engenharia-eletrica"),
                 ("engenharia-de-producao", "administracao"), ("medicina", "medicina-veterinaria"), ("direito", "psicologia")]
    out = []
    for a, b in classicos:
        if a in fichas and b in fichas:
            out.append(tuple(sorted((a, b))))
    por_area = defaultdict(list)
    for f in fichas.values():
        por_area[f["area"]].append(f)
    for lst in por_area.values():
        top = sorted(lst, key=lambda f: -f["ingressantes"])[:5]
        for i in range(len(top)):
            for j in range(i + 1, len(top)):
                out.append(tuple(sorted((top[i]["slug"], top[j]["slug"]))))
    return list(dict.fromkeys(out))[:150]


def _relatorio_sisu(sisu: dict, hist: dict, curso_map: dict, cursos: dict) -> dict | None:
    ano = sisu.get("ano")
    ho = hist.get("ofertas") or {}
    eds = sorted(hist.get("edicoes") or [], key=_ed_key)
    anteriores = [e for e in eds if _ed_key(e) < (int(ano or 0), 0)]
    if not ano or not anteriores:
        return None
    ant = anteriores[-1]
    if "/" not in ant:
        ant_anual = [ant]
    else:  # ano com duas edições: usa as duas do ano anterior
        ant_anual = [e for e in anteriores if e.startswith(ant.split("/")[0])]
    mud = []
    for o in sisu.get("ofertas", []):
        if not o.get("nota_ac"):
            continue
        h = [x for x in ho.get((o["co"], o["turno"].title()), []) if x[0] in ant_anual and x[1]]
        if not h:
            continue
        antes = max(x[1] for x in h)
        mud.append({**o, "antes": antes, "dif": o["nota_ac"] - antes})
    if len(mud) < 50:
        return None
    por_curso = defaultdict(list)
    for m in mud:
        sl = curso_map.get(m["co"])
        if sl in cursos:
            por_curso[sl].append(m["dif"])
    cursos_dif = sorted([{"slug": k, "nome": cursos[k]["nome"], "dif": statistics.median(v), "n": len(v)}
                         for k, v in por_curso.items() if len(v) >= 10], key=lambda x: -x["dif"])
    subiu = sum(1 for m in mud if m["dif"] > 0)
    med = statistics.median(m["dif"] for m in mud)
    return {"ano": ano, "ant": " e ".join(ant_anual), "n": len(mud), "subiu": subiu, "pct_subiu": 100 * subiu / len(mud), "mediana": med,
            "altas": sorted(mud, key=lambda m: -m["dif"])[:20], "quedas": sorted(mud, key=lambda m: m["dif"])[:20],
            "cursos_altas": cursos_dif[:10], "cursos_quedas": list(reversed(cursos_dif[-10:])),
            "titulo": f"Sisu {ano}: notas de corte {'subiram' if med > 0 else 'caíram'} em {100 * (subiu if med > 0 else len(mud) - subiu) / len(mud):.0f}% dos cursos",
            "resumo": f"Comparação de {len(mud):,} ofertas presentes no Sisu {ano} e no Sisu {' e '.join(ant_anual)}.".replace(",", ".")}


# ======================================================================= guias editoriais (com números calculados)
def build_guias(s, br: dict, ex: dict) -> list:
    cursos = br.get("cursos", [])
    if not cursos:
        return []
    nv = ex.get("novos") or {}
    en = (nv.get("enade") or {}).get("cursos", {})
    traj = (nv.get("trajetoria") or {}).get("resumo", {})
    linhas = br.get("_linhas_mais") or []
    sisu = ex.get("sisu") or {}
    pu = ex.get("prouni") or {}
    fies = ex.get("fies") or {}
    sm = curadoria.SALARIO_MINIMO
    rg = curadoria.REGRAS
    faixas = [v.get("faixa") for v in en.values() if v.get("faixa")]
    tda_pres = _med([r["tda"] for r in linhas if not r["ead"] and r.get("tda") is not None])
    tda_ead = _med([r["tda"] for r in linhas if r["ead"] and r.get("tda") is not None])
    pub = [r for r in linhas if not r["ead"] and r["rede"] == "Pública" and r.get("tda") is not None]
    pri = [r for r in linhas if not r["ead"] and r["rede"] == "Privada" and r.get("tda") is not None]
    ofertas = sisu.get("ofertas", [])
    rel = _relatorio_sisu(sisu, ex.get("sisu_hist") or {}, br.get("curso_map", {}), {c["slug"]: c for c in cursos})
    st = {
        "ano": br.get("ano"), "vagas": sum(c["vagas"] for c in cursos), "ing": sum(c["ingressantes"] for c in cursos),
        "enade_n": len(faixas), "enade_45": 100 * sum(1 for f in faixas if f >= 4) / len(faixas) if faixas else None,
        "enade_12": 100 * sum(1 for f in faixas if f <= 2) / len(faixas) if faixas else None,
        "tda_pres": tda_pres, "tda_ead": tda_ead, "tda_pub": _med([r["tda"] for r in pub]), "tda_pri": _med([r["tda"] for r in pri]),
        "tda_cursos": sorted([(v["tda"], k) for k, v in traj.items() if v.get("tda") is not None
                              and any(c["slug"] == k and c["ingressantes"] >= 2000 for c in cursos)]),
        "sisu_ano": sisu.get("ano"), "sisu_ofertas": len(ofertas), "sisu_vagas": sum(o["vagas"] for o in ofertas),
        "sisu_med": _med([o["nota_ac"] for o in ofertas if o.get("nota_ac")]), "rel": rel,
        "prouni_bolsas": sum(v["bolsas"] for v in (pu.get("por_curso") or {}).values()),
        "prouni_integrais": sum(v["integrais"] for v in (pu.get("por_curso") or {}).values()), "prouni_ano": pu.get("ano"),
        "fies_med": _med([v.get("mediana") for v in (fies.get("por_slug") or {}).values()]), "fies_ano": fies.get("ano"),
    }
    nomes = {c["slug"]: c["nome"] for c in cursos}
    st["tda_altos"] = [(nomes.get(k, k), t) for t, k in reversed(st["tda_cursos"][-5:]) if k in nomes]
    st["tda_baixos"] = [(nomes.get(k, k), t) for t, k in st["tda_cursos"][:5] if k in nomes]
    guias = [
        ("como-escolher-faculdade", "Como escolher uma faculdade: 7 critérios com dados oficiais", "guia_escolher.html"),
        ("sisu-passo-a-passo", "Sisu passo a passo: como escolher os cursos e aumentar suas chances", "guia_sisu.html"),
        ("prouni-ou-fies", "ProUni ou FIES: diferenças, quem tem direito e qual escolher", "guia_prouni_fies.html"),
        ("faculdade-ead-vale-a-pena", "Faculdade EAD vale a pena? O que os dados de evasão e Enade mostram", "guia_ead.html"),
    ]
    idx = []
    for sl, titulo, tpl in guias:
        s.page(f"/guias/{sl}/", tpl, 0.8, st=st, sm=sm, rg=rg, titulo=titulo, ed=curadoria.SISU_EDICAO or {})
        idx.append({"t": titulo, "u": f"/guias/{sl}/", "k": "Guia"})
    try:
        from .guias_md import carregar
        md = [g for g in carregar() if g["slug"] not in {x[0] for x in guias}]
    except Exception:  # noqa: BLE001
        log.exception("guias md")
        md = []
    for gd in md:
        if gd["palavras"] < 300:
            log.warning("Guia %s curto demais (%d palavras): não publicado", gd["slug"], gd["palavras"])
            continue
        s.page(f"/guias/{gd['slug']}/", "guia_md.html", 0.8, g=gd)
        idx.append({"t": gd["titulo"], "u": f"/guias/{gd['slug']}/", "k": "Guia"})
    s.page("/guias/", "guias_index.html", 0.8, guias=guias, md=[g for g in md if g["palavras"] >= 300])
    idx.append({"t": "Guias para escolher curso e faculdade", "u": "/guias/", "k": "Guia"})
    return idx
