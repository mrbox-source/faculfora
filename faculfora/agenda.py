"""Agenda automática: prazos de Sisu, ProUni, FIES, ENEM, candidaturas no exterior e bolsas.

Cada evento tem as datas confirmadas por edital (por ano) e uma regra para projetar as edições
futuras. A cada build o site recalcula a próxima ocorrência: se o edital do ano ainda não saiu,
projeta a data a partir da última confirmada (mesmo dia da semana, mesma semana do ano) e marca
como "estimada". Para atualizar, basta acrescentar a data confirmada em data/curadoria.json (agenda_confirmados)."""
from __future__ import annotations

import datetime as dt

from . import curadoria

# slug -> {ano: (início, fim)} confirmados em editais / sites oficiais (em data/curadoria.json)
CONFIRMADOS = {k: dict(v) for k, v in curadoria.CONFIRMADOS.items()}

EVENTOS = [
    # Brasil
    {"slug": "sisu", "nome": "Sisu: inscrições", "grupo": "Brasil", "url": "https://acessounico.mec.gov.br/sisu", "onde": "Portal Acesso Único"},
    {"slug": "enem-resultado", "nome": "ENEM: divulgação das notas", "grupo": "Brasil", "tipico": ("01-16", "01-16"), "url": "https://enem.inep.gov.br/participante", "onde": "Página do Participante (INEP)"},
    {"slug": "sisu-resultado", "nome": "Sisu: resultado da chamada regular", "grupo": "Brasil", "url": "https://acessounico.mec.gov.br/sisu", "onde": "Portal Acesso Único"},
    {"slug": "sisu-espera", "nome": "Sisu: manifestação na lista de espera", "grupo": "Brasil", "tipico": ("01-29", "02-02"), "url": "https://acessounico.mec.gov.br/sisu", "onde": "Portal Acesso Único"},
    {"slug": "prouni-1", "nome": "ProUni 1º semestre: inscrições", "grupo": "Brasil", "url": "https://acessounico.mec.gov.br/prouni", "onde": "Portal Acesso Único"},
    {"slug": "fies-1", "nome": "FIES 1º semestre: inscrições", "grupo": "Brasil", "url": "https://acessounico.mec.gov.br/fies", "onde": "Portal Acesso Único"},
    {"slug": "prouni-2", "nome": "ProUni 2º semestre: inscrições", "grupo": "Brasil", "tipico": ("07-07", "07-10"), "url": "https://acessounico.mec.gov.br/prouni", "onde": "Portal Acesso Único"},
    {"slug": "fies-2", "nome": "FIES 2º semestre: inscrições", "grupo": "Brasil", "tipico": ("07-14", "07-17"), "url": "https://acessounico.mec.gov.br/fies", "onde": "Portal Acesso Único"},
    {"slug": "enem-inscricao", "nome": "ENEM: inscrições", "grupo": "Brasil", "tipico": ("05-26", "06-06"), "url": "https://www.gov.br/inep/pt-br/areas-de-atuacao/avaliacao-e-exames-educacionais/enem", "onde": "INEP"},
    {"slug": "enem-provas", "nome": "ENEM: provas (dois domingos)", "grupo": "Brasil", "regra": "enem", "url": "https://www.gov.br/inep/pt-br/areas-de-atuacao/avaliacao-e-exames-educacionais/enem", "onde": "INEP"},
    # Exterior
    {"slug": "commonapp", "nome": "EUA: abertura do Common App", "grupo": "Exterior", "fixo": ("08-01", "08-01"), "url": "https://www.commonapp.org/", "onde": "Common App"},
    {"slug": "eua-early", "nome": "EUA: Early Decision / Early Action", "grupo": "Exterior", "fixo": ("11-01", "11-15"), "url": "https://www.commonapp.org/", "onde": "site de cada universidade"},
    {"slug": "eua-regular", "nome": "EUA: Regular Decision", "grupo": "Exterior", "fixo": ("01-01", "01-15"), "url": "https://www.commonapp.org/", "onde": "site de cada universidade"},
    {"slug": "ucas-outubro", "nome": "Reino Unido (UCAS): Oxford, Cambridge, Medicina", "grupo": "Exterior", "fixo": ("10-15", "10-15"), "url": "https://www.ucas.com/", "onde": "UCAS"},
    {"slug": "ucas-janeiro", "nome": "Reino Unido (UCAS): demais cursos", "grupo": "Exterior", "url": "https://www.ucas.com/", "onde": "UCAS"},
    {"slug": "uniassist-inverno", "nome": "Alemanha: semestre de inverno (uni-assist)", "grupo": "Exterior", "fixo": ("07-15", "07-15"), "url": "https://www.uni-assist.de/", "onde": "uni-assist"},
    {"slug": "uniassist-verao", "nome": "Alemanha: semestre de verão (uni-assist)", "grupo": "Exterior", "fixo": ("01-15", "01-15"), "url": "https://www.uni-assist.de/", "onde": "uni-assist"},
    {"slug": "canada", "nome": "Canadá: candidaturas para setembro", "grupo": "Exterior", "fixo": ("10-01", "02-01"), "url": "https://www.educanada.ca/", "onde": "site de cada universidade"},
]


def _semelhante(d: dt.date, ano: int) -> dt.date:
    """Mesma data no ano pedido, ajustada para cair no mesmo dia da semana (editais seguem a semana)."""
    try:
        alvo = d.replace(year=ano)
    except ValueError:
        alvo = d.replace(year=ano, day=28)
    delta = (d.weekday() - alvo.weekday() + 7) % 7
    if delta > 3:
        delta -= 7
    return alvo + dt.timedelta(days=delta)


def _domingos_enem(ano: int) -> tuple[dt.date, dt.date]:
    d = dt.date(ano, 11, 3)
    d += dt.timedelta(days=(6 - d.weekday()) % 7)
    return d, d + dt.timedelta(days=7)


def _ocorrencia(e: dict, ano: int) -> tuple[dt.date, dt.date, bool]:
    conf = CONFIRMADOS.get(e["slug"], {})
    if ano in conf:
        a, b = conf[ano]
        return dt.date.fromisoformat(a), dt.date.fromisoformat(b), False
    if e.get("regra") == "enem":
        a, b = _domingos_enem(ano)
        return a, b, True
    if e.get("fixo"):
        a, b = e["fixo"]
        ini = dt.date.fromisoformat(f"{ano}-{a}")
        fim = dt.date.fromisoformat(f"{ano + (1 if b < a else 0)}-{b}")
        return ini, fim, False
    if conf:
        ult = max(conf)
        a, b = (dt.date.fromisoformat(x) for x in conf[ult])
        ini = _semelhante(a, ano)
        return ini, ini + (b - a), True
    a, b = e["tipico"]
    return dt.date.fromisoformat(f"{ano}-{a}"), dt.date.fromisoformat(f"{ano}-{b}"), True


def proximos(hoje: dt.date | None = None) -> list[dict]:
    """Próxima ocorrência (em andamento ou futura) de cada evento, em ordem de data."""
    hoje = hoje or dt.date.today()
    eventos = EVENTOS + _bolsas()
    out = []
    for e in eventos:
        for ano in (hoje.year - 1, hoje.year, hoje.year + 1, hoje.year + 2):
            ini, fim, est = _ocorrencia(e, ano)
            if fim >= hoje:
                status = "aberto" if ini <= hoje else ("em breve" if (ini - hoje).days <= 30 else "previsto")
                out.append({**e, "inicio": ini, "fim": fim, "estimado": est, "status": status,
                            "dias": (ini - hoje).days, "ano_ciclo": ano})
                break
    out.sort(key=lambda x: (x["inicio"], x["nome"]))
    return out


def _bolsas() -> list[dict]:
    """Bolsas da curadoria viram eventos: o prazo confirmado vale para o seu ano; os seguintes são projetados."""
    ev = []
    for b in curadoria.BOLSAS:
        d = b["prazo"]
        CONFIRMADOS.setdefault(f"bolsa-{b['slug']}", {})[int(d[:4])] = (d, d)
        ev.append({"slug": f"bolsa-{b['slug']}", "nome": (b["nome"] if b["nome"].lower().startswith("bolsa") else f"Bolsa {b['nome']}") + ": prazo", "grupo": "Bolsas", "url": b["url"],
                   "onde": b["pais"], "bolsa": b})
    return ev


def ics(eventos: list[dict], site: str, nome: str) -> str:
    agora = dt.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    esc = lambda t: t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")  # noqa: E731
    host = site.split("//")[-1]
    linhas = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Faculfora//Agenda//PT", "CALSCALE:GREGORIAN",
              f"X-WR-CALNAME:{esc(nome)}", "X-PUBLISHED-TTL:P1D", "REFRESH-INTERVAL;VALUE=DURATION:P1D"]
    for e in eventos:
        nota = "Data estimada pelo calendário dos anos anteriores; confirme no site oficial. " if e["estimado"] else ""
        linhas += ["BEGIN:VEVENT", f"UID:{e['slug']}-{e['ano_ciclo']}@{host}", f"DTSTAMP:{agora}",
                   f"DTSTART;VALUE=DATE:{e['inicio']:%Y%m%d}", f"DTEND;VALUE=DATE:{e['fim'] + dt.timedelta(days=1):%Y%m%d}",
                   f"SUMMARY:{esc(e['nome'] + (' (estimado)' if e['estimado'] else ''))}",
                   f"DESCRIPTION:{esc(nota + 'Onde: ' + e['onde'] + '. ' + e['url'])}", f"URL:{e['url']}",
                   "BEGIN:VALARM", "TRIGGER:-P7D", "ACTION:DISPLAY", f"DESCRIPTION:{esc('Em 1 semana: ' + e['nome'])}", "END:VALARM",
                   "END:VEVENT"]
    linhas.append("END:VCALENDAR")
    return "\r\n".join(linhas) + "\r\n"
