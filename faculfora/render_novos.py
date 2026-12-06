"""Serviços novos: Sisu "onde passo", retorno do investimento, onde há emprego, dados abertos,
evasão, revalidação, visto americano, comprovação financeira, remessa, Enade e bolsas."""
from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
from collections import defaultdict

import pandas as pd

from . import curadoria, europe

log = logging.getLogger("faculfora.render_novos")

COTAS = ["AC", "LI_EP", "LB_EP", "LI_PPI", "LB_PPI", "LI_PP", "LB_PP", "LI_I", "LB_I", "LI_Q", "LB_Q", "LI_PCD", "LB_PCD"]


# ======================================================================= enriquecimento (antes da renderização)
def enrich_novos(us: dict, br: dict, ex: dict):
    nv = ex.get("novos") or {}
    tr, en = nv.get("trajetoria") or {}, nv.get("enade") or {}
    resumo = tr.get("resumo", {})
    for c in br["cursos"]:
        c["evasao"] = resumo.get(c["slug"])
    # instituições brasileiras: evasão e Enade por curso
    en_by_ies = defaultdict(list)
    for x in (en.get("cursos") or {}).values():
        en_by_ies[x["co_ies"]].append(x)
    for co, i in br.get("ies", {}).items():
        ev = sorted(tr.get("por_ies", {}).get(co, []), key=lambda x: -x["ingressantes"])
        i["evasao"] = ev[:60]
        i["enade"] = sorted(en_by_ies.get(co, []), key=lambda x: (-(x.get("faixa") or 0), x["area"]))[:80]
    # países: comprovação financeira
    comp = {c["slug"]: c for c in curadoria.COMPROVACAO}
    for p in europe.PAISES:
        p["comprovacao"] = comp.get(p["slug"])
    # salários: nomes de municípios
    mun = nv.get("municipios") or {}
    for x in (ex.get("salarios") or {}).values():
        for m in x.get("municipios", []):
            info = mun.get(m["co"][:6]) or {}
            m["nome"], m["uf"] = info.get("nome") or m["co"], info.get("uf") or ""


# ======================================================================= páginas
def _fx(s, moeda):
    fx = s.ctx["fx"]
    return (fx.get(moeda) or {}).get("valor")


def build_novos(s, us: dict, br: dict, ex: dict) -> list:
    idx = []
    nv = ex.get("novos") or {}
    sisu, sal, fies = ex["sisu"], ex["salarios"], ex["fies"]
    tr, en = nv.get("trajetoria") or {}, nv.get("enade") or {}
    hoje = dt.date.today()

    # ---------------------------------------------- 1. Sisu: onde eu passo
    if sisu.get("ofertas"):
        js = []
        for o in sisu["ofertas"]:
            cortes = {}
            for m in o["mods"]:
                t = "AC" if m["tipo"] in ("AC", "A0") or "ampla" in m["desc"].lower() else m["tipo"]
                if t in COTAS and m["nota"]:
                    cortes[t] = max(cortes.get(t, 0), round(m["nota"], 2))
            if not cortes:
                continue
            pz = o["pesos"] or {}
            js.append({"u": f"/sisu/{o['ies_slug']}/{o['slug']}/", "t": f"{o['curso']} – {o['sigla'] or o['ies']}",
                       "l": f"{o['turno']} · {o['municipio']}/{o['uf']}", "uf": o["uf"], "q": o["curso_slug"],
                       "p": pz.get("p") or [1, 1, 1, 1, 1], "m": pz.get("m") or [0, 0, 0, 0, 0],
                       "mm": pz.get("media_min") or 0, "c": cortes})
        (s.out / "sisu").mkdir(exist_ok=True)
        (s.out / "sisu" / "onde-passo.json").write_text(json.dumps(js, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        s.page("/sisu/onde-passo/", "sisu_onde.html", 0.9, ano=sisu.get("ano"), n=len(js),
               ufs=sorted({o["uf"] for o in sisu["ofertas"]}))
        idx.append({"t": "Sisu: em quais cursos eu passaria?", "u": "/sisu/onde-passo/", "k": "Ferramenta"})

    # ---------------------------------------------- 2. Retorno do investimento
    ref = nv.get("salario_ref") or {}
    sem_by_slug = defaultdict(list)
    for o in sisu.get("ofertas", []):
        if o.get("pesos") and o["pesos"].get("semestres"):
            sem_by_slug[o["curso_slug"]].append(o["pesos"]["semestres"])
    roi = []
    for c in br["cursos"]:
        f, x = fies["por_slug"].get(c["slug"]), c.get("salario")
        # só cursos que levam diretamente à profissão (evita, por ex., licenciatura de matemática -> matemático)
        if not f or not x or f.get("n", 0) < 5 or c.get("carreira") != c["slug"]:
            continue
        sem = sem_by_slug.get(c["slug"]) or sem_by_slug.get(c.get("carreira") or "")
        anos = round(statistics.median(sem) / 2, 1) if sem else None
        anos_est = anos is None
        anos = anos or 4.0
        custo = f["mediana"] * 12 * anos
        base = ref.get("7")
        ganho = x["mediana"] - base if base else None
        meses = custo / ganho if ganho and ganho > 0 else None
        roi.append({"slug": c["slug"], "nome": c["nome"], "mensalidade": f["mediana"], "anos": anos, "anos_est": anos_est,
                    "custo": custo, "salario": x["mediana"], "profissao": x["profissao"], "sal_slug": x["slug"],
                    "ganho": ganho, "meses": meses, "evasao": (c.get("evasao") or {}).get("tda")})
    roi.sort(key=lambda r: (r["meses"] is None, r["meses"] or 0))
    if roi:
        s.page("/retorno-do-investimento/", "roi.html", 0.9, lst=roi, ref=ref, ano_fies=fies.get("ano"))
        idx.append({"t": "Retorno do investimento por curso", "u": "/retorno-do-investimento/", "k": "Ferramenta"})

    # ---------------------------------------------- 3. Onde há emprego
    if sal:
        uniq = {v["slug"]: v for v in sal.values() if v.get("municipios")}
        if uniq:
            s.page("/onde-tem-emprego/", "empregos.html", 0.8, lst=sorted(uniq.values(), key=lambda v: -v["n"]))
            idx.append({"t": "Onde há mais vagas por profissão", "u": "/onde-tem-emprego/", "k": "Emprego"})

    # ---------------------------------------------- 5. Evasão
    if tr.get("resumo"):
        nomes = {c["slug"]: c["nome"] for c in br["cursos"]}
        res = sorted(tr["resumo"].values(), key=lambda r: -r["ingressantes"])
        for r in res:
            r["nome_br"] = nomes.get(r["slug"], r["nome"])
            s.page(f"/evasao/{r['slug']}/", "evasao_curso.html", 0.6, r=r, ingresso=tr["ingresso"], ref=tr["ref"],
                   tem_br=r["slug"] in nomes)
            idx.append({"t": f"Evasão em {r['nome_br']}", "u": f"/evasao/{r['slug']}/", "k": "Evasão"})
        s.page("/evasao/", "evasao_index.html", 0.8, lst=res, ingresso=tr["ingresso"], ref=tr["ref"])

    # ---------------------------------------------- 10. Enade
    if en.get("areas"):
        areas = []
        for sl, lst in en["areas"].items():
            ok = [x for x in lst if x.get("faixa")]
            if len(ok) < 5:
                continue
            ok.sort(key=lambda x: (-(x.get("continuo") or 0)))
            areas.append({"slug": sl, "nome": ok[0]["area"], "n": len(ok), "ano": max(x["ano"] for x in ok),
                          "n5": sum(1 for x in ok if x["faixa"] == 5), "lista": ok})
        areas.sort(key=lambda a: a["nome"])
        for a in areas:
            s.page(f"/enade/{a['slug']}/", "enade_area.html", 0.6, a=a)
            idx.append({"t": f"Enade {a['nome']}: melhores cursos", "u": f"/enade/{a['slug']}/", "k": "Enade"})
        s.page("/enade/", "enade_index.html", 0.8, areas=areas, anos=en.get("anos", []))

    # ---------------------------------------------- 6. Revalidação
    s.page("/revalidacao-de-diploma/", "revalidacao.html", 0.7, r=curadoria.REVALIDACAO)
    idx.append({"t": "Revalidação de diploma estrangeiro", "u": "/revalidacao-de-diploma/", "k": "Guia"})

    # ---------------------------------------------- 7. Visto americano
    v = dict(nv.get("visto") or {})
    if v.get("postos"):
        v["postos"] = {k: [_pt_espera(x) for x in c] for k, c in v["postos"].items()}
    s.page("/visto-americano-estudante/", "visto_eua.html", 0.8, v=v, taxas=curadoria.VISTO_EUA_TAXAS,
           usd=_fx(s, "usd"))
    idx.append({"t": "Visto de estudante americano (F-1)", "u": "/visto-americano-estudante/", "k": "Guia"})

    # ---------------------------------------------- 8. Comprovação financeira
    comp = []
    for c in curadoria.COMPROVACAO:
        taxa = _fx(s, c["moeda"])
        total = (c["valor"] * (c["meses"] if c["periodo"] == "mes" else 1)) if c["valor"] else None
        comp.append({**c, "total": total, "total_brl": total * taxa if total and taxa else None, "taxa": taxa,
                     "total_alt": c["valor_alt"] * c["meses"] if c.get("valor_alt") else None})
    s.page("/comprovacao-financeira-visto-estudante/", "comprovacao.html", 0.8, lst=comp, rev=curadoria.REVISADO)
    idx.append({"t": "Quanto dinheiro comprovar para o visto de estudante", "u": "/comprovacao-financeira-visto-estudante/", "k": "Guia"})

    # ---------------------------------------------- 9. Remessa
    s.page("/calculadora-remessa-estudante/", "remessa.html", 0.8, iof=curadoria.IOF)
    idx.append({"t": "Calculadora de remessa para estudar fora", "u": "/calculadora-remessa-estudante/", "k": "Ferramenta"})

    # ---------------------------------------------- 11. Bolsas
    for b in curadoria.BOLSAS:
        d = dt.date.fromisoformat(b["proximo"] if b["prazo"] < hoje.isoformat() else b["prazo"])
        b["alvo"], b["estimado"] = d, b["prazo"] < hoje.isoformat()
    bolsas = sorted(curadoria.BOLSAS, key=lambda b: b["alvo"])
    s.page("/bolsas-de-estudo-no-exterior/", "bolsas.html", 0.9, lst=bolsas, rev=curadoria.REVISADO)
    _ics(s, bolsas)
    idx.append({"t": "Bolsas de estudo no exterior: prazos", "u": "/bolsas-de-estudo-no-exterior/", "k": "Bolsas"})

    # ---------------------------------------------- 4. Dados abertos (por último: usa tudo acima)
    arquivos = _dados(s, us, br, ex, roi, comp)
    s.page("/dados-abertos/", "dados.html", 0.7, arquivos=arquivos)
    idx.append({"t": "Dados abertos para download (CSV)", "u": "/dados-abertos/", "k": "Dados"})
    return idx


def _pt_espera(t: str) -> str:
    import re  # noqa: PLC0415
    t = (t or "").strip()
    if t.upper() in ("NA", "N/A", ""):
        return "não informado"
    if re.search(r"closed|no appointments|emergency", t, re.I):
        return "sem vagas regulares"
    t = re.sub(r"(\d+(?:\.\d+)?)\s*Months?", lambda m: m.group(1).replace(".", ",") + (" mês" if m.group(1) in ("1", "0.5") else " meses"), t, flags=re.I)
    t = re.sub(r"(\d+)\s*Weeks?", lambda m: m.group(1) + (" semana" if m.group(1) == "1" else " semanas"), t, flags=re.I)
    t = re.sub(r"(\d+)\s*(?:Calendar\s*)?Days?", lambda m: m.group(1) + (" dia" if m.group(1) == "1" else " dias"), t, flags=re.I)
    return t.replace("< ", "menos de ").replace("<", "menos de ")


def _ics(s, bolsas):
    site = s.ctx["site_url"]
    agora = dt.datetime.utcnow().strftime("%Y%m%dT%H%M%SZ")
    esc = lambda t: t.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")  # noqa: E731
    ev = []
    for b in bolsas:
        d = b["alvo"]
        nota = " (data estimada pelo calendário habitual; confirme no site oficial)" if b["estimado"] else ""
        ev += ["BEGIN:VEVENT", f"UID:{b['slug']}-{d:%Y}@{site.split('//')[-1]}", f"DTSTAMP:{agora}",
               f"DTSTART;VALUE=DATE:{d:%Y%m%d}", f"DTEND;VALUE=DATE:{d + dt.timedelta(days=1):%Y%m%d}",
               f"SUMMARY:{esc('Prazo: ' + b['nome'])}", f"DESCRIPTION:{esc(b['nivel'] + '. ' + b['cobre'] + nota)}",
               f"URL:{b['url']}", "BEGIN:VALARM", "TRIGGER:-P14D", "ACTION:DISPLAY", f"DESCRIPTION:{esc('Faltam 2 semanas: ' + b['nome'])}",
               "END:VALARM", "END:VEVENT"]
    cal = ["BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//Faculfora//Bolsas//PT", "CALSCALE:GREGORIAN",
           "X-WR-CALNAME:Prazos de bolsas no exterior (Faculfora)"] + ev + ["END:VCALENDAR"]
    (s.out / "bolsas-de-estudo.ics").write_text("\r\n".join(cal) + "\r\n", encoding="utf-8")


def _flat(rows):
    return [{k: v for k, v in r.items() if v is None or isinstance(v, (str, int, float, bool))} for r in rows]


def _dados(s, us, br, ex, roi, comp) -> list:
    pasta = s.out / "dados"
    pasta.mkdir(exist_ok=True)
    nv = ex.get("novos") or {}
    tabelas = [
        ("universidades-eua", "Universidades dos EUA (College Scorecard)", _flat(us["unis"])),
        ("cursos-brasil", "Cursos de graduação no Brasil por rótulo Cine (Censo INEP)", _flat(br["cursos"])),
        ("sisu-notas-de-corte", "Notas de corte do Sisu por oferta (ampla concorrência)",
         [{k: o[k] for k in ("co", "curso", "turno", "grau", "ies", "sigla", "municipio", "uf", "categoria", "nota_ac",
                             "nota_min", "nota_max", "vagas", "inscritos")} for o in ex["sisu"].get("ofertas", [])]),
        ("salarios-por-profissao", "Salário mediano de admissão por profissão (Novo CAGED)",
         _flat({v["slug"]: v for v in (ex["salarios"] or {}).values()}.values())),
        ("mensalidades-fies", "Mensalidade média por curso em faculdades particulares (FIES)",
         [{"curso": k, **v} for k, v in ex["fies"].get("por_slug", {}).items()]),
        ("enem-municipios", "Nota média do ENEM por município (INEP)", _flat(ex["enem"].get("municipios", []))),
        ("europa-custos", "Custo de estudar em 17 países da Europa (curado)", _flat(europe.PAISES)),
        ("retorno-do-investimento", "Retorno do investimento por curso", _flat(roi)),
        ("evasao-por-curso", "Taxas de conclusão e desistência por curso e instituição (INEP)",
         _flat(list((nv.get("trajetoria") or {}).get("por_curso", {}).values()))),
        ("enade-por-curso", "Conceito Enade e IDD por curso (INEP)", _flat(list((nv.get("enade") or {}).get("cursos", {}).values()))),
        ("comprovacao-financeira-visto", "Comprovação financeira para visto de estudante por país", _flat(comp)),
    ]
    out = []
    for slug, titulo, rows in tabelas:
        if not rows:
            continue
        d = pd.DataFrame(rows)
        p = pasta / f"{slug}.csv"
        d.to_csv(p, index=False, encoding="utf-8")
        out.append({"slug": slug, "titulo": titulo, "linhas": len(d), "colunas": list(d.columns)[:12],
                    "kb": max(1, p.stat().st_size // 1024)})
    return out
