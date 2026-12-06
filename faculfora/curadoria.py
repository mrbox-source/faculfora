"""Dados curados de fontes oficiais que não têm arquivo aberto para download:
comprovação financeira para visto de estudante, IOF, bolsas internacionais, revalidação
de diplomas e taxas do visto americano. Revisar REVISADO a cada atualização."""
from __future__ import annotations

REVISADO = "dezembro de 2026"

# ------------------------------------------------------------------ comprovação financeira (visto de estudante)
# valor: quantia de custo de vida a comprovar; periodo: "mes" (por mês) ou "ano" (por ano letivo);
# meses: quantos meses o valor mensal cobre na comprovação do 1º ano; moeda: código PTAX.
COMPROVACAO = [
    {"slug": "alemanha", "pais": "Alemanha", "moeda": "eur", "valor": 992, "periodo": "mes", "meses": 12,
     "regra": "Conta bloqueada (Sperrkonto) com € 11.904 para o primeiro ano; a liberação é de € 992 por mês.",
     "mensalidade": False, "fonte": "Auswärtiges Amt (Ministério das Relações Exteriores da Alemanha)",
     "url": "https://www.auswaertiges-amt.de/en/sperrkonto/388600"},
    {"slug": "franca", "pais": "França", "moeda": "eur", "valor": 877.5, "periodo": "mes", "meses": 12,
     "regra": "Recursos de pelo menos € 877,50 por mês (47% do SMIC bruto) para pedidos feitos a partir de 1º/8/2026.",
     "mensalidade": True, "fonte": "France-Visas / Service-Public.fr (CESEDA, art. R. 422-2)",
     "url": "https://www.service-public.gouv.fr/particuliers/vosdroits/F2231"},
    {"slug": "espanha", "pais": "Espanha", "moeda": "eur", "valor": 600, "periodo": "mes", "meses": 12,
     "regra": "100% do IPREM mensal (€ 600 em 2026) por mês de estadia.",
     "mensalidade": True, "fonte": "Ministério de Assuntos Exteriores da Espanha (medios económicos 2026)",
     "url": "https://www.exteriores.gob.es/"},
    {"slug": "italia", "pais": "Itália", "moeda": "eur", "valor": 10179.85, "periodo": "ano", "meses": 12,
     "regra": "€ 10.179,85 por ano acadêmico (circular do MUR para 2026/27 e 2027/28).",
     "mensalidade": True, "fonte": "Ministério das Relações Exteriores da Itália / MUR",
     "url": "https://www.esteri.it/"},
    {"slug": "portugal", "pais": "Portugal", "moeda": "eur", "valor": 920, "periodo": "mes", "meses": 12,
     "regra": "Referência: salário mínimo português (€ 920 por mês em 2026). Estudantes de países da CPLP, como o Brasil, "
              "podem apresentar termo de responsabilidade em vez de extrato.",
     "mensalidade": True, "fonte": "Portal de Vistos do MNE (Portaria 1563/2007; DL 139/2025)",
     "url": "https://vistos.mne.gov.pt/pt/vistos-nacionais/legislacao-nacional"},
    {"slug": "irlanda", "pais": "Irlanda", "moeda": "eur", "valor": 10000, "periodo": "ano", "meses": 12,
     "regra": "Acesso imediato a € 10.000 por ano de curso (cursos de mais de 8 meses), além da anuidade paga.",
     "mensalidade": True, "fonte": "Irish Immigration Service Delivery",
     "url": "https://www.irishimmigration.ie/coming-to-study-in-ireland/information-on-student-finances/"},
    {"slug": "holanda", "pais": "Holanda", "moeda": "eur", "valor": 1130.77, "periodo": "mes", "meses": 12,
     "regra": "Norma de estudo do IND: € 1.130,77 por mês em 2026 (universidade ou HBO), 12 meses.",
     "mensalidade": True, "fonte": "IND – Serviço de Imigração e Naturalização",
     "url": "https://ind.nl/en/required-amounts-income-requirements"},
    {"slug": "reino-unido", "pais": "Reino Unido", "moeda": "gbp", "valor": 1203, "valor_alt": 1570, "alt": "Londres",
     "periodo": "mes", "meses": 9,
     "regra": "£ 1.203 por mês fora de Londres ou £ 1.570 em Londres, até 9 meses (pedidos a partir de 30/11/2026), "
              "além da anuidade ainda não paga.",
     "mensalidade": True, "fonte": "GOV.UK – Student visa: money you need",
     "url": "https://www.gov.uk/student-visa/money"},
    {"slug": "canada", "pais": "Canadá", "moeda": "cad", "valor": 23448, "periodo": "ano", "meses": 12,
     "regra": "CA$ 23.448 de custo de vida para 1 pessoa (fora do Quebec), pedidos a partir de 1º/9/2026, "
              "mais a anuidade do 1º ano e a passagem.",
     "mensalidade": True, "fonte": "IRCC – Proof of financial support",
     "url": "https://www.canada.ca/en/immigration-refugees-citizenship/services/study-canada/study-permit/get-documents/financial-support.html"},
    {"slug": "australia", "pais": "Austrália", "moeda": "aud", "valor": 29710, "periodo": "ano", "meses": 12,
     "regra": "A$ 29.710 de custo de vida por 12 meses, mais a anuidade e A$ 2.000 de passagem.",
     "mensalidade": True, "fonte": "Department of Home Affairs – Student visa (subclass 500)",
     "url": "https://immi.homeaffairs.gov.au/visas/getting-a-visa/visa-listing/student-500"},
    {"slug": "eua", "pais": "Estados Unidos", "moeda": "usd", "valor": None, "periodo": "ano", "meses": 12,
     "regra": "Não há valor fixo: o formulário I-20 da universidade informa o custo total do 1º ano "
              "(anuidade + moradia + despesas), que deve ser comprovado.",
     "mensalidade": True, "fonte": "U.S. Department of State / Study in the States",
     "url": "https://studyinthestates.dhs.gov/"},
]

# ------------------------------------------------------------------ IOF e remessa
IOF = {
    "aliquota": 3.5,
    "texto": "Desde 2025, remessas de pessoa física para o exterior, inclusive para pagar curso ou manter estudante, "
             "pagam IOF de 3,5% (Decreto 6.306/2007, art. 15-B, com a redação dos decretos de 2025). Não há alíquota "
             "reduzida para educação.",
    "fonte": "Decreto nº 6.306/2007 (Regulamento do IOF)",
    "url": "https://www.planalto.gov.br/ccivil_03/_ato2007-2010/2007/decreto/d6306.htm",
}

# ------------------------------------------------------------------ visto americano (F-1)
VISTO_EUA_TAXAS = [
    ("Taxa MRV (pedido de visto F/J/M)", 185, "usd", "https://travel.state.gov/content/travel/en/us-visas/visa-information-resources/fees/fees-visa-services.html"),
    ("Taxa SEVIS I-901 (F-1)", 350, "usd", "https://www.fmjfee.com/"),
]

# ------------------------------------------------------------------ bolsas internacionais
# prazo: data do último ciclo confirmado (fonte oficial); proximo: estimativa do próximo ciclo pelo calendário habitual.
BOLSAS = [
    {"slug": "chevening", "nome": "Chevening", "pais": "Reino Unido", "nivel": "Mestrado (1 ano)",
     "cobre": "Anuidade, mensalidade de manutenção, passagens e visto",
     "abre": "agosto", "prazo": "2026-10-06", "proximo": "2027-10-05", "ciclo": "2027/28",
     "url": "https://www.chevening.org/scholarship/brazil/"},
    {"slug": "fulbright", "nome": "Fulbright Brasil", "pais": "Estados Unidos", "nivel": "Doutorado-sanduíche, professores e pesquisadores",
     "cobre": "Bolsa mensal, passagens, seguro-saúde e taxas de visto (varia por programa)",
     "abre": "maio/junho", "prazo": "2026-08-02", "proximo": "2027-08-02", "ciclo": "2027/28",
     "url": "https://fulbright.org.br/bolsas-para-brasileiros/"},
    {"slug": "daad-doutorado", "nome": "DAAD – Doutorado na Alemanha", "pais": "Alemanha", "nivel": "Doutorado pleno, cotutela e sanduíche",
     "cobre": "Bolsa mensal, seguro-saúde e auxílio-viagem",
     "abre": "julho", "prazo": "2026-09-03", "proximo": "2027-09-03", "ciclo": "início em outubro de 2027",
     "url": "https://www.daad.org.br/pt/"},
    {"slug": "daad-mestrado-artes", "nome": "DAAD – Pós-graduação em artes, música e arquitetura", "pais": "Alemanha",
     "nivel": "Mestrado", "cobre": "Bolsa mensal, passagem e seguro-saúde",
     "abre": "junho", "prazo": "2026-10-15", "proximo": "2027-10-15", "ciclo": "2027/28",
     "url": "https://www.daad.org.br/pt/"},
    {"slug": "eiffel", "nome": "Bolsa de Excelência Eiffel", "pais": "França", "nivel": "Mestrado e doutorado",
     "cobre": "Mensalidade de manutenção, passagem, seguro e atividades culturais",
     "abre": "outubro (candidatura feita pela universidade francesa)", "prazo": "2026-11-18", "proximo": "2027-11-17",
     "ciclo": "2027/28 (prazos internos variam por universidade)",
     "url": "https://www.campusfrance.org/en/eiffel-scholarship-program-of-excellence"},
    {"slug": "campus-france", "nome": "Campus France – candidatura a graduação e mestrado", "pais": "França",
     "nivel": "Graduação e mestrado (não é bolsa, mas abre o processo)", "cobre": "Isenções e bolsas oferecidas pelas instituições",
     "abre": "outubro", "prazo": "2026-12-14", "proximo": "2027-12-14", "ciclo": "2027/28",
     "url": "https://www.bresil.campusfrance.org/"},
    {"slug": "erasmus-mundus", "nome": "Erasmus Mundus (mestrados conjuntos)", "pais": "União Europeia",
     "nivel": "Mestrado em 2 ou mais países", "cobre": "Até € 1.400 por mês, anuidade, viagem e visto",
     "abre": "outubro", "prazo": "2027-01-15", "proximo": "2027-01-15", "ciclo": "2027/28 (cada mestrado tem seu prazo, em geral de outubro a janeiro)",
     "url": "https://www.eacea.ec.europa.eu/scholarships/erasmus-mundus-catalogue_en"},
    {"slug": "mext-graduacao", "nome": "MEXT – Graduação no Japão", "pais": "Japão", "nivel": "Graduação, escola técnica e cursos profissionalizantes",
     "cobre": "Anuidade, bolsa mensal (¥ 117.000) e passagens",
     "abre": "junho", "prazo": "2026-06-26", "proximo": "2027-06-25", "ciclo": "início em abril de 2027",
     "url": "https://www.br.emb-japan.go.jp/itpr_pt/informativo_bolsas.html"},
    {"slug": "mext-pesquisa", "nome": "MEXT – Pesquisa (pós-graduação) no Japão", "pais": "Japão", "nivel": "Mestrado e doutorado",
     "cobre": "Anuidade, bolsa mensal e passagens",
     "abre": "maio", "prazo": "2026-05-22", "proximo": "2027-05-21", "ciclo": "início em abril de 2027 (prazo varia por consulado)",
     "url": "https://www.br.emb-japan.go.jp/itpr_pt/informativo_bolsas.html"},
]

# ------------------------------------------------------------------ revalidação de diplomas
REVALIDACAO = {
    "normas": [
        ("Resolução CNE/CES nº 1, de 25 de julho de 2022", "regras de revalidação (graduação) e reconhecimento (mestrado e doutorado)"),
        ("Portaria MEC nº 1.151, de 19 de junho de 2023", "procedimentos e uso obrigatório da Plataforma Carolina Bori"),
    ],
    "prazo_dias": 180,
    "painel": "https://www.gov.br/mec/pt-br/assuntos/noticias",
    "plataforma": "https://plataformacarolinabori.mec.gov.br/",
    "servico": "https://www.gov.br/pt-br/servicos/reconhecer-ou-revalidar-diploma-de-curso-superior-obtido-no-exterior",
    "revalida": "https://www.gov.br/inep/pt-br/areas-de-atuacao/avaliacao-e-exames-educacionais/revalida",
}
