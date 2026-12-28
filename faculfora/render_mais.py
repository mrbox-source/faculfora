"""Serviços da terceira leva: faculdade por curso e cidade, comparações "X ou Y", ranking EAD, salário por
estado, histórico do Sisu, checagem no MEC, medicina no exterior, ENEM em Portugal, simulador do FIES e
"tenho direito ao ProUni/FIES?".

Todas as páginas por cidade/estado exigem um mínimo de dados (ex.: 3 instituições diferentes na cidade)
para não publicar páginas vazias."""
from __future__ import annotations

import datetime as dt
import json
import logging
import statistics
from collections import defaultdict
from pathlib import Path

import pandas as pd

from . import curadoria
from .etl import slugify

log = logging.getLogger("faculfora.render_mais")
ROOT = Path(__file__).resolve().parent.parent
MIN_IES_CIDADE = 3
MAX_COMPARACOES = 3000

UF_NOME = {"AC": "Acre", "AL": "Alagoas", "AP": "Amapá", "AM": "Amazonas", "BA": "Bahia", "CE": "Ceará", "DF": "Distrito Federal",
           "ES": "Espírito Santo", "GO": "Goiás", "MA": "Maranhão", "MT": "Mato Grosso", "MS": "Mato Grosso do Sul",
           "MG": "Minas Gerais", "PA": "Pará", "PB": "Paraíba", "PR": "Paraná", "PE": "Pernambuco", "PI": "Piauí",
           "RJ": "Rio de Janeiro", "RN": "Rio Grande do Norte", "RS": "Rio Grande do Sul", "RO": "Rondônia", "RR": "Roraima",
           "SC": "Santa Catarina", "SP": "São Paulo", "SE": "Sergipe", "TO": "Tocantins"}
PREP_UF = {"AC": "no", "AL": "em", "AP": "no", "AM": "no", "BA": "na", "CE": "no", "DF": "no", "ES": "no", "GO": "em", "MA": "no",
           "MT": "em", "MS": "em", "MG": "em", "PA": "no", "PB": "na", "PR": "no", "PE": "em", "PI": "no", "RJ": "no", "RN": "no",
           "RS": "no", "RO": "em", "RR": "em", "SC": "em", "SP": "em", "SE": "em", "TO": "no"}


def _med(v):
    v = [x for x in v if x is not None and not (isinstance(x, float) and pd.isna(x))]
    return statistics.median(v) if v else None


def _ed_key(e: str):
    a, _, b = str(e).partition("/")
    return (int(a) if a.isdigit() else 0, int(b) if b.isdigit() else 0)


# ======================================================================= enriquecimento
def enrich_mais(us: dict, br: dict, ex: dict):
    """Roda antes da renderização: histórico do Sisu nas ofertas e páginas de UF nos salários."""
    try:
        from .render_quarta import enrich_quarta
        enrich_quarta(br)
    except Exception:  # noqa: BLE001
        log.exception("enrich_quarta falhou")
    sisu = ex.get("sisu") or {}
    hist = (ex.get("sisu_hist") or {}).get("ofertas", {})
    ano = sisu.get("ano")
    for o in sisu.get("ofertas", []):
        h = [{"ed": e, "nota": n, "vagas": v, "insc": i} for e, n, _mn, v, i in hist.get((o["co"], o["turno"].title()), []) if n]
        if ano and o.get("nota_ac") and not any(x["ed"] == str(ano) for x in h):
            h.append({"ed": str(ano), "nota": o["nota_ac"], "vagas": o["vagas"], "insc": o["inscritos"], "atual": True})
        h.sort(key=lambda x: _ed_key(x["ed"]))
        o["hist"] = h if len(h) >= 2 else None
    # títulos únicos: ofertas do mesmo curso/instituição/turno em campi ou graus diferentes
    grupos = defaultdict(list)
    for o in sisu.get("ofertas", []):
        grupos[(o["curso"], o.get("sigla") or o["ies"], o["turno"])].append(o)
    for g in grupos.values():
        for o in g:
            o["tit_extra"] = ""
        if len(g) < 2:
            continue
        for campo in ("municipio", "grau", "campus"):
            for o in g:
                o["tit_extra"] = ", ".join(x for x in (o["tit_extra"], str(o.get(campo) or "")) if x)
            if len({o["tit_extra"] for o in g}) == len(g):
                break
        if len({o["tit_extra"] for o in g}) < len(g):
            for o in g:
                o["tit_extra"] += f", cód. {o['co']}"
    for c in sisu.get("cursos", []):
        by = defaultdict(list)
        for o in c["ofertas"]:
            for x in o.get("hist") or []:
                by[x["ed"]].append(x["nota"])
        c["tendencia"] = [{"ed": e, "mediana": _med(v), "n": len(v)} for e, v in sorted(by.items(), key=lambda kv: _ed_key(kv[0])) if len(v) >= 5] or None
    for x in (ex.get("salarios") or {}).values():
        x["uf_paginas"] = sorted([uf for uf, v in (x.get("ufs") or {}).items() if v["n"] >= 50 and uf in UF_NOME],
                                 key=lambda u: -x["ufs"][u]["n"])


# ======================================================================= dados por curso ofertado
def _fies_por_curso() -> dict:
    p = ROOT / "data" / "fies.csv"
    if not p.exists():
        return {}
    d = pd.read_csv(p, dtype={"co_curso": str})
    d = d[d["mensalidade"] >= 300]
    return {str(k).split(".")[0]: float(v) for k, v in d.groupby("co_curso")["mensalidade"].median().items()}


def _linhas(br: dict, ex: dict) -> list:
    nv = ex.get("novos") or {}
    en = (nv.get("enade") or {}).get("cursos", {})
    tr = (nv.get("trajetoria") or {}).get("por_curso", {})
    ind = ex.get("indicadores") or {}
    cpc, igc = ind.get("cpc", {}), ind.get("igc", {})
    sisu_co = defaultdict(list)
    for o in (ex.get("sisu") or {}).get("ofertas", []):
        if o.get("nota_ac"):
            sisu_co[o["co"]].append(o)
    fies = _fies_por_curso()
    ies_url = br.get("ies_url", {})
    out = []
    for r in br.get("instancias", []):
        e, t, c, g = en.get(r["co"]) or {}, tr.get(r["co"]) or {}, cpc.get(r["co"]) or {}, igc.get(r["co_ies"]) or {}
        so = sorted(sisu_co.get(r["co"], []), key=lambda o: o["nota_ac"])
        out.append({**r, "enade": e.get("faixa"), "enade_cont": e.get("continuo"), "enade_ano": e.get("ano"),
                    "idd": e.get("idd_faixa"), "cpc": c.get("cpc"), "igc": int(g["faixa"]) if g.get("faixa") else None,
                    "tca": t.get("tca"), "tda": t.get("tda"), "mensalidade": fies.get(r["co"]),
                    "sisu": so[0]["nota_ac"] if so else None,
                    "sisu_url": f"/sisu/{so[0]['ies_slug']}/{so[0]['slug']}/" if so else None,
                    "url": ies_url.get(r["co_ies"]), "ies_id": slugify(r["sigla"] or r["ies"])[:40] or r["co_ies"]})
    return out


def _ordem(r):
    return (-(r["enade"] or 0), -(r["enade_cont"] or 0), -(r["ing"] or 0))


def _resumo_ies(rows: list) -> dict:
    """Agrega as ofertas de uma instituição (num curso e cidade) numa linha."""
    r0 = max(rows, key=lambda r: r["ing"])
    return {"ies": r0["ies"], "sigla": r0["sigla"], "co_ies": r0["co_ies"], "ies_id": r0["ies_id"], "url": r0["url"],
            "rede": r0["rede"], "gratuito": any(r["gratuito"] for r in rows), "n": len(rows),
            "graus": sorted({r["grau"] for r in rows if r["grau"]}),
            "vagas": sum(r["vagas"] for r in rows), "inscritos": sum(r["inscritos"] for r in rows),
            "ing": sum(r["ing"] for r in rows), "mat": sum(r["mat"] for r in rows), "conc": sum(r["conc"] for r in rows),
            "enade": max((r["enade"] for r in rows if r["enade"]), default=None),
            "enade_cont": max((r["enade_cont"] for r in rows if r["enade_cont"] is not None), default=None),
            "idd": max((r["idd"] for r in rows if r["idd"]), default=None),
            "cpc": max((r["cpc"] for r in rows if r["cpc"]), default=None), "igc": r0["igc"],
            "tda": _med([r["tda"] for r in rows]), "tca": _med([r["tca"] for r in rows]),
            "mensalidade": _med([r["mensalidade"] for r in rows]),
            "sisu": min((r["sisu"] for r in rows if r["sisu"]), default=None),
            "sisu_url": next((r["sisu_url"] for r in rows if r["sisu_url"]), None)}


# ======================================================================= páginas
def build_mais(s, us: dict, br: dict, ex: dict) -> list:
    idx = []
    hoje = dt.date.today()
    linhas = _linhas(br, ex)
    br["_linhas_mais"] = linhas
    nome_curso = {c["slug"]: c["nome"] for c in br.get("cursos", [])}
    ano_censo = br.get("ano")
    ano_enade = max((r["enade_ano"] for r in linhas if r["enade_ano"]), default=None)
    nv = ex.get("novos") or {}
    tr = nv.get("trajetoria") or {}
    fonte = {"censo": ano_censo, "enade": ano_enade, "ingresso": tr.get("ingresso"), "ref": tr.get("ref"),
             "sisu": (ex.get("sisu") or {}).get("ano"), "fies": (ex.get("fies") or {}).get("ano")}

    # cursos EAD aparecem no Censo uma vez por município de polo: junta por código do curso
    ead_por_co = {}
    for r in linhas:
        if not r["ead"]:
            continue
        x = ead_por_co.get(r["co"])
        if x is None:
            ies_i = br.get("ies", {}).get(r["co_ies"]) or {}
            ead_por_co[r["co"]] = {**r, "polos": 1, "municipio": ies_i.get("municipio") or r["municipio"], "uf": ies_i.get("uf") or r["uf"]}
        else:
            x["polos"] += 1
            for k in ("vagas", "inscritos", "ing", "mat", "conc"):
                x[k] += r[k]
    ead_rows = list(ead_por_co.values())
    ead_cnt = defaultdict(int)
    for r in ead_rows:
        if r["enade"] or r["tda"] is not None:
            ead_cnt[r["slug"]] += 1
    ead_ok = {k for k, v in ead_cnt.items() if v >= 5}

    # ---------------------------------------------- 1 + 4. curso x cidade e comparações "X ou Y"
    pres = defaultdict(lambda: defaultdict(list))  # slug -> (cidade) -> linhas
    for r in linhas:
        if not r["ead"] and r["municipio"] and r["uf"] in UF_NOME:
            pres[r["slug"]][(r["municipio"], r["uf"])].append(r)
    hub, comparacoes = defaultdict(list), []
    for slug, cidades in pres.items():
        nome = nome_curso.get(slug)
        if not nome:
            continue
        for (mun, uf), rows in cidades.items():
            por_ies = defaultdict(list)
            for r in rows:
                por_ies[r["co_ies"]].append(r)
            if len(por_ies) < MIN_IES_CIDADE:
                continue
            ies = sorted((_resumo_ies(v) for v in por_ies.values()), key=_ordem)
            cid = slugify(f"{mun}-{uf}")
            url = f"/faculdades/{slug}/{cid}/"
            pub = [i for i in ies if i["rede"] == "Pública"]
            st = {"n": len(ies), "publicas": len(pub), "gratuitas": sum(1 for i in ies if i["gratuito"]),
                  "vagas": sum(i["vagas"] for i in ies), "ing": sum(i["ing"] for i in ies),
                  "inscritos": sum(i["inscritos"] for i in ies),
                  "melhor": next((i for i in ies if i["enade"]), None),
                  "mensalidade": _med([i["mensalidade"] for i in ies]),
                  "mens_min": min((i["mensalidade"] for i in ies if i["mensalidade"]), default=None),
                  "tda": _med([i["tda"] for i in ies]),
                  "sisu_min": min((i["sisu"] for i in ies if i["sisu"]), default=None),
                  "com_enade": sum(1 for i in ies if i["enade"])}
            st["conc"] = round(st["inscritos"] / st["vagas"], 1) if st["vagas"] else None
            cid_info = {"mun": mun, "uf": uf, "slug": cid, "url": url}
            # pares para comparação: as maiores instituições com algum indicador
            top = sorted([i for i in ies if i["enade"] or i["tda"] is not None], key=lambda i: -i["ing"])[:3 if len(ies) >= 5 else 2]
            pares = []
            for a_i in range(len(top)):
                for b_i in range(a_i + 1, len(top)):
                    a, b = sorted((top[a_i], top[b_i]), key=lambda i: i["ies_id"])
                    if a["ies_id"] == b["ies_id"]:
                        continue
                    pares.append({"a": a, "b": b, "url": f"{url}{a['ies_id']}-ou-{b['ies_id']}/", "peso": a["ing"] + b["ing"]})
            hub[slug].append({**cid_info, "st": st, "ies": ies, "pares": pares})
            comparacoes += [{**p, "slug": slug, "nome": nome, "cid": cid_info, "pagina": url} for p in pares]
    comparacoes.sort(key=lambda p: -p["peso"])
    comparacoes = comparacoes[:MAX_COMPARACOES]
    ok_pares = {p["url"] for p in comparacoes}
    n_cidades = 0
    for slug, cidades in hub.items():
        nome = nome_curso[slug]
        cidades.sort(key=lambda c: -c["st"]["ing"])
        for c in cidades:
            c["pares"] = [p for p in c["pares"] if p["url"] in ok_pares]
            outras = [x for x in cidades if x["uf"] == c["uf"] and x["slug"] != c["slug"]][:12]
            fraca = not c["st"]["com_enade"] and c["st"]["tda"] is None
            s.page(c["url"], "faculdade_cidade.html", 0.5, c=c, nome=nome, slug=slug, outras=outras, fonte=fonte,
                   ead_ok=slug in ead_ok, noindex=fraca)
            s.page(f"/embed{c['url']}", "embed_cidade.html", 0, sitemap=False, c=c, nome=nome)
            n_cidades += 1
        s.page(f"/faculdades/{slug}/", "faculdade_curso.html", 0.6, nome=nome, slug=slug, cidades=cidades, fonte=fonte)
        idx.append({"t": f"Faculdade de {nome} por cidade", "u": f"/faculdades/{slug}/", "k": "Faculdades"})
        for c in cidades[:30]:
            idx.append({"t": f"{nome} em {c['mun']} ({c['uf']})", "u": c["url"], "k": "Faculdades"})
    lista = sorted(({"slug": k, "nome": nome_curso[k], "n": len(v), "ing": sum(c["st"]["ing"] for c in v)} for k, v in hub.items()),
                   key=lambda x: -x["ing"])
    if lista:
        s.page("/faculdades/", "faculdades_index.html", 0.8, lista=lista, fonte=fonte, n_cidades=n_cidades)
    def _comparaveis(a, b):
        n = sum(1 for k in ("enade", "idd", "tda", "sisu", "cpc") if a.get(k) is not None and b.get(k) is not None)
        if (a["mensalidade"] or a["rede"] == "Pública") and (b["mensalidade"] or b["rede"] == "Pública"):
            n += 1
        return n
    for p in comparacoes:
        s.page(p["url"], "faculdade_comparar.html", 0.4, p=p, fonte=fonte, noindex=_comparaveis(p["a"], p["b"]) < 3)
    log.info("Faculdades por cidade: %d páginas, %d cursos, %d comparações", n_cidades, len(lista), len(comparacoes))

    # ---------------------------------------------- 5. ranking EAD
    ead = defaultdict(list)
    for r in ead_rows:
        ead[r["slug"]].append(r)
    ead_l = []
    for slug, rows in ead.items():
        nome = nome_curso.get(slug)
        com = [r for r in rows if r["enade"] or r["tda"] is not None]
        if not nome or len(com) < 5:
            continue
        rows = sorted(rows, key=_ordem)
        st = {"n": len(rows), "ing": sum(r["ing"] for r in rows), "tda": _med([r["tda"] for r in rows]),
              "com_enade": sum(1 for r in rows if r["enade"]),
              "bons": sum(1 for r in rows if (r["enade"] or 0) >= 4), "mensalidade": _med([r["mensalidade"] for r in rows])}
        pres_tda = _med([r["tda"] for c in pres.get(slug, {}).values() for r in c])
        ead_l.append({"slug": slug, "nome": nome, "st": st, "rows": rows[:300], "pres_tda": pres_tda})
    ead_l.sort(key=lambda x: -x["st"]["ing"])
    for x in ead_l:
        s.page(f"/ead/{x['slug']}/", "ead_curso.html", 0.5, x=x, fonte=fonte, tem_cidade=x["slug"] in hub)
        idx.append({"t": f"Melhores faculdades EAD de {x['nome']}", "u": f"/ead/{x['slug']}/", "k": "EAD"})
    if ead_l:
        s.page("/ead/", "ead_index.html", 0.8, lista=ead_l, fonte=fonte)
        idx.append({"t": "Ranking de faculdades EAD", "u": "/ead/", "k": "EAD"})

    # ---------------------------------------------- 2. salário por profissão e estado
    sal = ex.get("salarios") or {}
    n_sal = 0
    for x in sal.values():
        for uf in x.get("uf_paginas") or []:
            v = x["ufs"][uf]
            cidades = [m for m in x.get("municipios", []) if m.get("uf") == uf][:15]
            outros = sorted(([u, x["ufs"][u]] for u in x["uf_paginas"]), key=lambda kv: -kv[1]["mediana"])
            s.page(f"/salarios/{x['slug']}/{uf.lower()}/", "salario_uf.html", 0.5, x=x, uf=uf, uf_nome=UF_NOME[uf],
                   prep=PREP_UF[uf], v=v, cidades=cidades, outros=outros, noindex=v["n"] < 100)
            n_sal += 1
            idx.append({"t": f"Salário de {x['profissao']} {PREP_UF[uf]} {UF_NOME[uf]}", "u": f"/salarios/{x['slug']}/{uf.lower()}/", "k": "Salário"})
    log.info("Salário por UF: %d páginas", n_sal)

    # ---------------------------------------------- 8. faculdade é reconhecida pelo MEC?
    ies_l = []
    igc = (ex.get("indicadores") or {}).get("igc", {})
    n_cur = defaultdict(set)
    for r in linhas:
        n_cur[r["co_ies"]].add(r["co"])
    n_cur = {k: len(v) for k, v in n_cur.items()}
    for co, i in br.get("ies", {}).items():
        g = igc.get(co) or {}
        ies_l.append([i["nome"], i.get("sigla") or "", i.get("uf") or "", i.get("municipio") or "", co,
                      int(g["faixa"]) if g.get("faixa") else None, n_cur.get(co, i.get("ofertas", 0)), br.get("ies_url", {}).get(co) or "", i.get("rede", "")])
    if ies_l:
        (s.out / "dados").mkdir(parents=True, exist_ok=True)
        (s.out / "dados" / "instituicoes-mec.json").write_text(json.dumps(ies_l, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
        s.page("/faculdade-reconhecida-pelo-mec/", "mec_consulta.html", 0.8, n=len(ies_l), fonte=fonte,
               n_igc=sum(1 for x in ies_l if x[5]))
        idx.append({"t": "Faculdade é reconhecida pelo MEC? Consulte", "u": "/faculdade-reconhecida-pelo-mec/", "k": "Ferramenta"})

    # ---------------------------------------------- 9 + 10. FIES e ProUni
    sm, rg = curadoria.SALARIO_MINIMO, curadoria.REGRAS
    s.page("/simulador-fies/", "simulador_fies.html", 0.8, sm=sm, rg=rg, fies=ex.get("fies") or {})
    s.page("/tenho-direito-prouni-fies/", "elegibilidade.html", 0.8, sm=sm, rg=rg)
    idx += [{"t": "Simulador do FIES: parcela e saldo devedor", "u": "/simulador-fies/", "k": "Ferramenta"},
            {"t": "Tenho direito ao ProUni ou ao FIES?", "u": "/tenho-direito-prouni-fies/", "k": "Ferramenta"}]

    # ---------------------------------------------- 6. medicina no exterior e Revalida
    rv = curadoria.REVALIDA_NUM
    med = next((c for c in br.get("cursos", []) if c["slug"] == "medicina"), None)
    s.page("/medicina-no-exterior-revalida/", "medicina_exterior.html", 0.8, rv=rv, med=med,
           med_cidades=len(hub.get("medicina", [])), rev=curadoria.REVALIDACAO)
    idx.append({"t": "Medicina no exterior e Revalida: taxa de aprovação", "u": "/medicina-no-exterior-revalida/", "k": "Revalida"})

    # ---------------------------------------------- 7. ENEM em Portugal
    ep = curadoria.ENEM_PORTUGAL
    insts = (ex.get("infocursos") or {}).get("inst", [])
    lista_pt = []
    for nome, ini, fim in ep.get("lista", []):
        base = slugify(nome.split(" – ")[0].split(" (")[0])
        match = [i for i in insts if slugify(i["nome"]).startswith(base)][:6]
        vig = None
        if fim:
            d_, m_, a_ = fim.split("/")
            vig = dt.date(int(a_), int(m_), int(d_)) >= hoje
        lista_pt.append({"nome": nome, "ini": ini, "fim": fim, "vigente": vig, "inst": match})
    if lista_pt:
        s.page("/portugal/enem/", "enem_portugal.html", 0.8, lista=lista_pt, ep=ep, pt_ano=(ex.get("infocursos") or {}).get("ano"))
        idx.append({"t": "Universidades de Portugal que aceitam o ENEM (lista oficial)", "u": "/portugal/enem/", "k": "Portugal"})
    return idx

