# faculfora.com.br

Portal pSEO em português sobre **quanto custa e quanto rende estudar fora** (EUA, Europa) comparado com o Brasil, gerado a partir de dados públicos e gratuitos.

## Fontes
| Fonte | Uso | Atualização |
|---|---|---|
| College Scorecard (U.S. Dept. of Education) | universidades, mensalidades, admissão, salários por curso (CIP) | API oficial api.data.gov (mensal; requer `SCORECARD_API_KEY` gratuita). Os zips do ed.gov retornam 403 para IPs de datacenter |
| INEP – Censo da Educação Superior | cursos no Brasil (Cine Brasil), vagas, concorrência, IES | zip mais recente lido da página do INEP |
| Banco Central – PTAX (Olinda) | USD e EUR → BRL | diária |
| Banco Mundial – PPC | poder de compra | anual |
| MEC – Sisu (gov.br/mec/pt-br/sisu/documentos) | notas de corte, pesos | anual |
| INEP – CPC/IGC, ENEM | qualidade dos cursos, notas por município | anual |
| MEC – ProUni, FIES (dadosabertos.mec.gov.br, atrás de Cloudflare) | bolsas, mensalidades | manual: `scripts/prepare_mec.py` → `data/` |
| MTE – Novo CAGED (FTP) | salário de admissão por profissão | mensal |
| InfoCursos (PT), StatCan (CA), CRICOS (AU), UNESCO UIS | exterior | anual/mensal |
| Eurydice / DAAD / Campus France / DGES… | guias por país (curadoria em `faculfora/europe.py`) | manual |

Ponte EUA ↔ Brasil: CIP 4 dígitos → ISCED-F 2013 (= `CO_CINE_AREA_DETALHADA` do INEP), em `faculfora/taxonomy.py`.

## Páginas geradas
`/universidade/{slug}/`, `/curso/{slug}-eua/`, `/comparar/{a}-vs-{b}/`, `/eua/{estado}/`,
`/estudar-na-europa/{pais}/`, `/brasil/curso/{slug}/`, `/brasil/curso/{slug}/{uf}/`,
`/simulador/custo-graduacao-exterior/`, sitemap, robots, ads.txt.

## Rodar
```bash
docker build -t faculfora . && docker run -p 8000:8000 -v faculfora:/data faculfora
```
O container serve `/data/www` com nginx (porta 8000) e regenera tudo a cada 24 h (`REBUILD_SECONDS`).

Teste offline com dados sintéticos:
```bash
python tests/make_fixtures.py _test && FACULFORA_OFFLINE=1 DATA_DIR=_test python -m faculfora.build
```

## Variáveis de ambiente
| Variável | Exemplo | Função |
|---|---|---|
| `SCORECARD_API_KEY` | chave de https://api.data.gov/signup/ | dados dos EUA (obrigatória em servidor) |
| `SITE_URL` | `https://faculfora.com.br` | canonical e sitemap |
| `ADSENSE_CLIENT` | `ca-pub-1234567890123456` | ativa AdSense (Auto ads) e gera `ads.txt` |
| `ADSENSE_SLOT` | `1234567890` | blocos manuais nas páginas (opcional) |
| `GA_ID` | `G-XXXXXXX` | Google Analytics 4 (opcional) |
| `CONTATO_EMAIL` | `contato@faculfora.com.br` | e-mail das páginas de contato/privacidade |

## IndexNow

`faculfora/indexnow.py` roda em loop dentro do container (a cada `INDEXNOW_SECONDS`, padrão 3600):
lê os sitemaps de cada host em `INDEXNOW_HOSTS` (padrão: o host de `SITE_URL`), envia para
api.indexnow.org só as URLs novas ou com `lastmod` alterado e guarda o estado em `$DATA_DIR/indexnow/`
(`status.json` tem o último resultado). A chave (`INDEXNOW_KEY`) é publicada em `/<chave>.txt`.
Variáveis opcionais: `INDEXNOW_BATCH` (1000), `INDEXNOW_MAX_PER_RUN` (5000), `INDEXNOW_DELAY` (300 s).

## Deploy automático

Cada push no ramo `main` dispara um deploy no EasyPanel (webhook do GitHub para o gatilho de implantação do serviço).
Mudanças só em `data/curadoria.json` nem precisam de deploy: o servidor baixa o arquivo do GitHub a cada atualização diária.
