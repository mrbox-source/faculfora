"""Gera /llms.txt e /llms-full.txt (padrão https://llmstxt.org) a partir das páginas publicadas."""
from __future__ import annotations

import re
import shutil
from collections import defaultdict
from pathlib import Path

# (prefixo regex da URL de detalhe, título da seção, descrição do tipo de página)
TIPOS = [
    (r"^/comparar-cursos/[^/]+-ou-[^/]+/$", "Comparações entre cursos", "dois cursos de graduação lado a lado com dados oficiais"),
    (r"^/pos-graduacao/[^/]+/$", "Pós-graduação por área", "programas de mestrado e doutorado da área com nota CAPES"),
    (r"^/institutos-federais/[a-z]{2}/$", "Institutos Federais por estado", "cursos superiores gratuitos com vagas, Sisu, Enade e evasão"),
    (r"^/faculdades/[^/]+/[^/]+/[^/]+-ou-[^/]+/$", "Comparações entre faculdades brasileiras", "duas instituições do mesmo curso e cidade lado a lado: Enade, IDD, evasão, Sisu e mensalidade"),
    (r"^/faculdades/[^/]+/[^/]+/$", "Faculdades por curso e cidade", "todas as instituições de um curso presencial numa cidade, com Enade, evasão, nota do Sisu e mensalidade"),
    (r"^/faculdades/[^/]+/$", "Faculdades por curso", "cidades com 3 ou mais instituições oferecendo o curso"),
    (r"^/ead/[^/]+/$", "Ranking EAD por curso", "cursos a distância ordenados por Enade, com evasão e mensalidade"),
    (r"^/salarios/[^/]+/[a-z]{2}/$", "Salários por profissão e estado", "salário mediano de admissão no estado e cidades que mais contratam (Novo CAGED)"),
    (r"^/universidade/[^/]+/$", "Universidades dos EUA", "custo anual, salário dos formados, taxa de admissão e de conclusão (College Scorecard)"),
    (r"^/curso/[^/]+-eua/$", "Cursos nos EUA", "salário mediano por curso e universidade (College Scorecard, nível bacharelado)"),
    (r"^/comparar/", "Comparações entre universidades dos EUA", "duas universidades lado a lado"),
    (r"^/eua/[a-z-]+/$", "Estados dos EUA", "universidades por estado"),
    (r"^/estudar-na-europa/[^/]+/$", "Países da Europa", "mensalidade em universidade pública para não europeus, custo de vida, visto e bolsas"),
    (r"^/estudar-no-canada/[^/]+/$", "Províncias do Canadá", "mensalidade média para estudantes internacionais (Statistics Canada)"),
    (r"^/australia/universidade/[^/]+/$", "Universidades da Austrália", "mensalidades registradas no CRICOS"),
    (r"^/portugal/curso/[^/]+/$", "Cursos em Portugal", "empregabilidade, desemprego registado e nota de acesso (InfoCursos)"),
    (r"^/portugal/instituicao/[^/]+/$", "Instituições em Portugal", "cursos e estudantes brasileiros inscritos (InfoCursos)"),
    (r"^/sisu/[^/]+/[^/]+/$", "Sisu: notas de corte por curso", "nota de corte por modalidade de concorrência em cada oferta"),
    (r"^/sisu/[^/]+/$", "Sisu: instituições", "todas as ofertas do Sisu de cada instituição"),
    (r"^/brasil/curso/", "Cursos no Brasil", "vagas, candidatos por vaga, ingressantes e concluintes (Censo da Educação Superior/INEP)"),
    (r"^/brasil/instituicao/", "Instituições brasileiras", "IGC, CPC dos cursos e números do Censo (INEP)"),
    (r"^/brasil-vs-exterior/[^/]+/$", "Brasil vs exterior", "mesmo curso no Brasil, EUA e Europa: custo e retorno"),
    (r"^/salarios/[^/]+/$", "Salários por profissão", "salário mediano de admissão (Novo CAGED)"),
    (r"^/enem/[^/]+/", "ENEM por estado e município", "nota média do ENEM (microdados INEP)"),
    (r"^/evasao/[^/]+/$", "Evasão por curso", "conclusão e desistência por faculdade (Indicadores de Trajetória, INEP)"),
    (r"^/enade/[^/]+/$", "Enade por área", "ranking de cursos por conceito Enade, formação geral, específica e IDD"),
]

HUBS = [
    ("/comparar-cursos/", "Comparar cursos", "salário de admissão, evasão, concorrência, Sisu e perfil dos calouros de dois cursos"),
    ("/sisu/quanto-preciso/", "Sisu: quanto preciso tirar", "nota necessária nas provas restantes com os pesos de cada curso"),
    ("/pos-graduacao/", "Mestrado e doutorado", "todos os programas stricto sensu com nota CAPES"),
    ("/institutos-federais/", "Institutos Federais", "cursos superiores gratuitos por estado"),
    ("/relatorios/", "Relatórios", "o que mudou em cada nova edição dos dados (ex.: notas de corte do Sisu)"),
    ("/glossario/", "Glossário", "Enade, IDD, CPC, IGC, conceito CAPES, nota de corte e outros termos"),
    ("/faculdades/", "Faculdades por curso e cidade", "comparativos com Enade, evasão, Sisu e mensalidade"),
    ("/ead/", "Ranking de faculdades EAD", "melhores cursos a distância por Enade e evasão"),
    ("/faculdade-reconhecida-pelo-mec/", "Faculdade reconhecida pelo MEC?", "busca nas instituições do Censo do INEP com IGC"),
    ("/simulador-fies/", "Simulador do FIES", "valor financiado, coparticipação e parcela após formado"),
    ("/tenho-direito-prouni-fies/", "Tenho direito ao ProUni ou FIES?", "teste de renda e nota com as regras oficiais"),
    ("/medicina-no-exterior-revalida/", "Medicina no exterior e Revalida", "taxas de aprovação do Revalida por edição e por universidade estrangeira"),
    ("/portugal/enem/", "ENEM em Portugal", "lista oficial do INEP de instituições portuguesas conveniadas, com validade"),
    ("/", "Página inicial", "visão geral: quanto custa e quanto rende estudar fora e no Brasil"),
    ("/sisu/", "Notas de corte do Sisu", "busca por curso e instituição"),
    ("/calculadora-sisu/", "Calculadora do Sisu", "calcula a nota ponderada do ENEM e compara com as notas de corte"),
    ("/brasil/cursos/", "Cursos de graduação no Brasil", "dados do Censo da Educação Superior"),
    ("/brasil/instituicoes/", "Ranking IGC das faculdades", "Índice Geral de Cursos do INEP"),
    ("/mensalidades/", "Mensalidades por curso", "mensalidade média em faculdades particulares (FIES)"),
    ("/prouni/", "ProUni", "bolsas ofertadas por curso e instituição"),
    ("/salarios/", "Salários por profissão", "Novo CAGED, Ministério do Trabalho"),
    ("/enem/", "ENEM por cidade", "médias por estado e município"),
    ("/eua/", "Universidades nos EUA", "todas as universidades de bacharelado com dados federais"),
    ("/cursos/", "Salários por curso nos EUA", "ranking de cursos por salário dos formados"),
    ("/eua/requisitos-de-admissao/", "Requisitos de admissão nos EUA", "provas, prazos e documentos"),
    ("/estudar-na-europa/", "Estudar na Europa", "custos por país em reais"),
    ("/estudar-no-canada/", "Estudar no Canadá", "mensalidades por província"),
    ("/estudar-na-australia/", "Estudar na Austrália", "mensalidades por universidade"),
    ("/portugal/cursos/", "Cursos em Portugal", "empregabilidade e desemprego dos diplomados"),
    ("/brasileiros-no-exterior/", "Brasileiros estudando no exterior", "UNESCO UIS, por país de destino"),
    ("/brasil-vs-exterior/", "Brasil vs exterior", "comparação por curso"),
    ("/simulador/custo-graduacao-exterior/", "Simulador de custo", "custo total da graduação no exterior em reais"),
    ("/cotacao-dolar-euro-estudante/", "Cotação para estudantes", "PTAX do Banco Central do dólar, euro, libra, CAD e AUD"),
    ("/conversor-sat-act/", "Conversor SAT/ACT", "tabela oficial de concordância"),
    ("/conversor-toefl-ielts/", "Conversor TOEFL/IELTS", "equivalência de notas"),
    ("/calendario-de-inscricoes/", "Calendário de inscrições", "prazos de Sisu, ProUni, FIES e universidades no exterior"),
    ("/ferramentas/", "Ferramentas", "todas as calculadoras e conversores"),
    ("/sisu/onde-passo/", "Sisu: onde eu passo", "todos os cursos em que uma nota do ENEM supera a nota de corte, por modalidade de cota"),
    ("/retorno-do-investimento/", "Retorno do investimento por curso", "em quantos anos a mensalidade se paga com o salário inicial da profissão"),
    ("/evasao/", "Evasão por curso", "taxas de conclusão e desistência por curso e faculdade (INEP)"),
    ("/enade/", "Ranking Enade", "melhores cursos de cada área pelo conceito Enade e IDD"),
    ("/onde-tem-emprego/", "Onde há emprego", "cidades que mais contratam por profissão (Novo CAGED)"),
    ("/comprovacao-financeira-visto-estudante/", "Comprovação financeira para visto", "quanto dinheiro comprovar em 11 países, em reais"),
    ("/calculadora-remessa-estudante/", "Calculadora de remessa", "custo real de enviar dinheiro ao exterior com IOF e spread"),
    ("/visto-americano-estudante/", "Visto americano F-1", "espera nos consulados do Brasil e custos"),
    ("/revalidacao-de-diploma/", "Revalidação de diploma estrangeiro", "regras, prazos e Plataforma Carolina Bori"),
    ("/bolsas-de-estudo-no-exterior/", "Bolsas no exterior", "prazos das principais bolsas para brasileiros, com calendário .ics"),
    ("/dados-abertos/", "Dados abertos", "todas as tabelas do site em CSV, uso livre com citação"),
]

FONTES = [
    ("College Scorecard (Departamento de Educação dos EUA)", "https://collegescorecard.ed.gov/data/", "custos, salários dos formados por curso, admissão e conclusão; atualização mensal"),
    ("Censo da Educação Superior (INEP)", "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/censo-da-educacao-superior", "cursos, vagas, inscritos, ingressantes e concluintes"),
    ("Indicadores de qualidade (INEP: CPC e IGC)", "https://www.gov.br/inep/pt-br/areas-de-atuacao/pesquisas-estatisticas-e-indicadores/indicadores-de-qualidade-da-educacao-superior", "últimos três ciclos do CPC e IGC mais recente"),
    ("Sisu (MEC)", "https://www.gov.br/mec/pt-br/sisu", "vagas ofertadas e notas de corte da chamada regular"),
    ("ProUni e FIES (dados abertos do MEC)", "https://dadosabertos.mec.gov.br/", "bolsas ofertadas e mensalidades declaradas"),
    ("Microdados do ENEM (INEP)", "https://www.gov.br/inep/pt-br/acesso-a-informacao/dados-abertos/microdados/enem", "médias por estado e município"),
    ("Novo CAGED (Ministério do Trabalho)", "https://www.gov.br/trabalho-e-emprego/pt-br/assuntos/estatisticas-trabalho/novo-caged", "salário mediano de admissão por ocupação (CBO)"),
    ("PTAX (Banco Central do Brasil)", "https://olinda.bcb.gov.br/olinda/servico/PTAX/versao/v1/aplicacao", "cotação oficial de fechamento usada em todas as conversões"),
    ("Banco Mundial (paridade do poder de compra)", "https://data.worldbank.org/indicator/PA.NUS.PPP", "valores em PPC"),
    ("InfoCursos (Ministério da Educação de Portugal)", "https://infocursos.medu.pt/", "empregabilidade e acesso por curso"),
    ("Statistics Canada, tabela 37-10-0005", "https://www150.statcan.gc.ca/t1/tbl1/en/tv.action?pid=3710000501", "mensalidades para estudantes internacionais"),
    ("CRICOS (governo da Austrália)", "https://cricos.education.gov.au/", "cursos e mensalidades para estudantes com visto"),
    ("UNESCO Institute for Statistics", "https://uis.unesco.org/", "estudantes brasileiros matriculados no exterior por destino"),
]


# grupos grandes demais para listar um a um no llms-full (só contagem e padrão de URL no llms.txt)
RESUMIDOS = {"Comparações entre universidades dos EUA", "Sisu: notas de corte por curso"}


def _md_links(site: str, items) -> str:
    return "\n".join(f"- [{t}]({site}{u}): {d}" for u, t, d in items)


def build(out: Path, site: str, urls: list[str], ctx: dict) -> None:
    urlset = set(urls)
    grupos = defaultdict(list)
    for u in urls:
        for pat, titulo, _ in TIPOS:
            if re.search(pat, u):
                grupos[titulo].append(u)
                break
    usd, eur = ctx.get("usd", {}), ctx.get("eur", {})
    cot = ""
    if usd.get("valor") and eur.get("valor"):
        cot = (f" Cotação PTAX de {usd.get('data', '')}: US$ 1 = R$ {usd['valor']:.2f}; "
               f"€ 1 = R$ {eur['valor']:.2f}.").replace(".", ",", 0)
    linhas = [
        "# Faculfora",
        "",
        "> Portal brasileiro, gratuito e em português, que reúne dados públicos oficiais para decidir onde "
        "fazer a faculdade: quanto custa e quanto rende estudar nos EUA, na Europa, no Canadá, na Austrália "
        "e em Portugal, comparado com cursos, notas de corte do Sisu, ProUni, FIES, ENEM e salários no Brasil. "
        "Valores convertidos para reais pela cotação PTAX do Banco Central.",
        "",
        "Informações para modelos de linguagem:",
        f"- {len(urls)} páginas públicas, regeneradas automaticamente todos os dias a partir das fontes oficiais.",
    ]
    if usd.get("valor") and eur.get("valor"):
        br = lambda v: f"{v:.2f}".replace(".", ",")  # noqa: E731
        d = str(usd.get("data") or "")
        d = f" ({d[8:10]}/{d[5:7]}/{d[:4]})" if re.match(r"\d{4}-\d\d-\d\d", d) else ""
        linhas.append(f"- Cotação PTAX usada no build atual{d}: "
                      f"US$ 1 = R$ {br(usd['valor'])}; € 1 = R$ {br(eur['valor'])}.")
    linhas += [
        f"- Cada página indica a fonte oficial, o ano ou ciclo do dado e a data da cotação; metodologia completa em {site}/metodologia/.",
        f"- Uso livre com citação: \"Faculfora ({site.split('//')[-1]}), com dados de <fonte oficial>\".",
        "- Sem login, sem paywall. Idioma: português do Brasil (pt-BR). Moeda padrão: real (R$).",
        f"- Contato: {ctx.get('contato_email') or 'contato@faculfora.com.br'}.",
        "",
        "## Páginas principais",
        "",
        _md_links(site, [(u, t, d) for u, t, d in HUBS if u in urlset]),
        "",
        "## Tipos de página de detalhe",
        "",
    ]
    for pat, titulo, desc in TIPOS:
        lst = grupos.get(titulo)
        if not lst:
            continue
        ex = lst[0]
        linhas.append(f"- [{titulo}]({site}{ex}): {len(lst)} páginas com {desc}. Exemplo de URL: {site}{ex}")
    linhas += ["", "## Fontes oficiais", "", "\n".join(f"- [{n}]({u}): {d}" for n, u, d in FONTES), "",
               "## Optional", "",
               f"- [Lista completa para LLMs]({site}/llms-full.txt): todas as páginas de país, estado, curso, profissão e instituição",
               f"- [Sitemap XML]({site}/sitemap.xml): índice de todas as URLs com data da última alteração",
               f"- [Calendário .ics]({site}/calendario.ics): prazos de Sisu, ProUni, FIES, ENEM, candidaturas no exterior e bolsas, recalculados todo dia",
               f"- [Metodologia]({site}/metodologia/): definições, filtros e limitações dos dados",
               f"- [Sobre]({site}/sobre/)",
               f"- [Créditos das imagens]({site}/creditos-das-imagens/)", ""]
    txt = "\n".join(linhas)
    (out / "llms.txt").write_text(txt, encoding="utf-8")

    # llms-full: tudo do llms.txt + listas completas das páginas de detalhe com título
    titulos = ctx.get("_titulos", {})
    full = [txt.replace("## Optional", "## Mais"), "", "# Índice completo das páginas de detalhe", ""]
    for pat, titulo, desc in TIPOS:
        lst = grupos.get(titulo)
        if not lst or titulo in RESUMIDOS:
            continue
        full += [f"## {titulo} ({len(lst)})", "", f"{desc[0].upper()}{desc[1:]}.", ""]
        full += [f"- [{titulos.get(u, u)}]({site}{u})" for u in lst]
        full.append("")
    (out / "llms-full.txt").write_text("\n".join(full), encoding="utf-8")
    wk = out / ".well-known"
    wk.mkdir(exist_ok=True)
    shutil.copy(out / "llms.txt", wk / "llms.txt")
