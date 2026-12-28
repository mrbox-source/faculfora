"""Renderização das páginas estáticas com Jinja2."""
from __future__ import annotations

import datetime as dt
import json
import logging
import os
import shutil
from collections import defaultdict
from pathlib import Path

import hashlib
import math
import re

from jinja2 import Environment, FileSystemLoader, Undefined, select_autoescape

from . import europe, fotos
from .taxonomy import ISCED_PT

log = logging.getLogger("faculfora.render")
ROOT = Path(__file__).resolve().parent.parent
MESES = ["janeiro", "fevereiro", "março", "abril", "maio", "junho", "julho", "agosto",
         "setembro", "outubro", "novembro", "dezembro"]


def _none(v):
    return v is None or isinstance(v, Undefined) or (isinstance(v, float) and math.isnan(v))


def fmt_num(v, dec=0):
    if _none(v):
        return "—"
    s = f"{v:,.{dec}f}"
    return s.replace(",", "X").replace(".", ",").replace("X", ".")


def fmt_data(iso):
    if not iso:
        return "—"
    d = dt.date.fromisoformat(str(iso)[:10])
    return f"{d.day} de {MESES[d.month - 1]} de {d.year}"


_RE_SCRIPT = re.compile(r"<(script|style)[^>]*>.*?</\1>", re.S | re.I)
_RE_TAG = re.compile(r"<[^>]+>")
_RE_VOLATIL = re.compile(r"\d|" + "|".join(MESES), re.I)


def fingerprint(html: str) -> str:
    """Impressão digital do conteúdo, ignorando números e datas (câmbio diário),
    para que o lastmod do sitemap só mude quando o texto da página muda de fato."""
    t = _RE_SCRIPT.sub(" ", html)
    t = _RE_TAG.sub(" ", t)
    t = _RE_VOLATIL.sub("", t)
    t = " ".join(t.split())
    return hashlib.sha1(t.encode("utf-8")).hexdigest()[:16]


class Site:
    def __init__(self, out: Path, ctx: dict):
        self.out = out
        self.ctx = ctx
        self.urls: list[tuple[str, float]] = []
        self.fp: dict[str, str] = {}
        self.titles: dict[str, str] = {}
        self.noindex: set[str] = set()
        try:  # datas de revisão da build anterior (mesma impressão digital => mesma data)
            self.prev = json.loads((out.parent / "lastmod.json").read_text())
        except Exception:  # noqa: BLE001
            self.prev = {}
        self.env = Environment(loader=FileSystemLoader(ROOT / "templates"),
                               autoescape=select_autoescape(["html", "xml"]),
                               trim_blocks=True, lstrip_blocks=True)
        usd, eur, ppp = ctx["usd"]["valor"], ctx["eur"]["valor"], ctx["ppp"]["valor"]
        f = self.env.filters
        f["num"] = fmt_num
        f["usd"] = lambda v: "—" if _none(v) else "US$ " + fmt_num(v)
        f["eur"] = lambda v: "—" if _none(v) else fmt_num(v) + " €"
        f["brl"] = lambda v: "—" if _none(v) else "R$ " + fmt_num(v * usd)
        f["eur_brl"] = lambda v: "—" if _none(v) else "R$ " + fmt_num(v * eur)
        f["reais"] = lambda v, d=0: "—" if _none(v) else "R$ " + fmt_num(v, d)
        f["fx_brl"] = lambda v, m: "—" if _none(v) else "R$ " + fmt_num(v * ctx["fx"][m]["valor"])
        f["nota"] = lambda v: "—" if _none(v) else fmt_num(v, 2)
        f["ppp"] = lambda v: "—" if _none(v) else "R$ " + fmt_num(v * ppp)
        f["pct"] = lambda v, d=0: "—" if _none(v) else fmt_num(v * 100, d) + "%"
        f["pct100"] = lambda v, d=1: "—" if _none(v) else fmt_num(v, d) + "%"
        f["data"] = fmt_data
        def anos(v):
            if _none(v):
                return "—"
            r = round(v, 1)
            txt = fmt_num(r, 0 if r == int(r) else 1)
            return txt + (" ano" if r < 2 else " anos")
        f["anos"] = anos
        self.env.globals.update(ctx)
        self.env.globals["isced_pt"] = ISCED_PT

    # Índice enxuto: variações geradas em série (pares de comparação, recortes por estado) continuam
    # acessíveis pela navegação, mas não vão para o índice dos buscadores.
    ENXUTO = [re.compile(p) for p in (
        r"^/comparar/[^/]+-vs-[^/]+/$",
        r"^/faculdades/[^/]+/[^/]+/[^/]+-ou-[^/]+/$",
        r"^/salarios/[^/]+/[a-z]{2}/$",
    )]

    def page(self, url: str, tpl: str, prio: float = 0.6, sitemap: bool = True, noindex: bool = False, **kw):
        if not noindex and any(p.match(url) for p in self.ENXUTO):
            noindex = True
        """noindex=True: página útil para quem navega, mas com dados insuficientes para o índice dos
        buscadores (fica fora do sitemap, com meta robots noindex,follow)."""
        html = self.env.get_template(tpl).render(url=url, noindex=noindex, **kw)
        path = self.out / url.strip("/") / "index.html" if url.endswith("/") else self.out / url.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        fp = fingerprint(html)
        old = self.prev.get(url)
        rev = old[1] if old and old[0] == fp else self.ctx["hoje"]
        html = html.replace("@@REVISADO@@", fmt_data(rev))
        path.write_text(html, encoding="utf-8")
        self.fp[url] = fp
        if noindex:
            self.noindex.add(url)
            sitemap = False
        mt = re.search(r"<title>(.*?)</title>", html, re.S)
        if mt:
            self.titles[url] = " ".join(mt.group(1).split()).replace("&amp;", "&").replace("&#39;", "'").replace("&quot;", '"')
        if sitemap:
            self.urls.append((url, prio))


def build_site(out: Path, us: dict, br: dict, fx: dict, extra: dict | None = None):
    if out.exists():
        shutil.rmtree(out)
    out.mkdir(parents=True)
    hoje = dt.date.today().isoformat()
    site_url = os.environ.get("SITE_URL", "https://faculfora.com.br").rstrip("/")
    from . import agenda
    try:
        from .novidades_auto import todas
        novidades = todas(out.parent, br, extra or {}, ROOT)
    except Exception:  # noqa: BLE001
        log.exception("novidades automáticas falharam")
        novidades = []
    try:
        from .guias_md import carregar as _guias
        guias_md = _guias()
    except Exception:  # noqa: BLE001
        log.exception("guias em Markdown falharam")
        guias_md = []
    ctx = {
        "novidades_recentes": novidades[:6], "guias_recentes": guias_md[:6],
        "agenda": agenda.proximos(),
        "site_url": site_url, "site_nome": "Faculfora", "hoje": hoje,
        "usd": fx["usd"], "eur": fx["eur"], "ppp": fx["ppp"], "fx": fx,
        "adsense_client": os.environ.get("ADSENSE_CLIENT", "").strip() or "ca-pub-9883148896057085",
        "adsense_slot": os.environ.get("ADSENSE_SLOT", "").strip(),
        "ga_id": os.environ.get("GA_ID", "").strip(),
        "google_verif": os.environ.get("GOOGLE_SITE_VERIFICATION", "").strip(),
        "bing_verif": os.environ.get("BING_SITE_VERIFICATION", "").strip(),
        "contato_email": os.environ.get("CONTATO_EMAIL", "contato@faculfora.com.br"),
        "ano_inep": br.get("ano"), "eu_revisado": europe.REVISADO,
    }
    try:
        ctx["fotos"] = fotos.publicar(out.parent, out)
    except Exception:  # noqa: BLE001
        log.exception("Falha ao publicar fotos")
        ctx["fotos"] = {}
    s = Site(out, ctx)

    unis, courses, states = us["unis"], us["courses"], us["states"]
    uni_by_slug = {u["slug"]: u for u in unis}
    br_by_isced = defaultdict(list)
    for c in br["cursos"]:
        br_by_isced[c["isced"]].append(c)
    us_by_isced = defaultdict(list)
    for c in courses:
        if c["isced"]:
            us_by_isced[c["isced"]].append(c)
    elite_slugs = {u["slug"] for u in us.get("elite", [])}
    compare_by_uni = defaultdict(list)
    for a, b in us["compare"]:
        compare_by_uni[a["slug"]].append((a, b))
        compare_by_uni[b["slug"]].append((a, b))

    # médias para o simulador
    def med(vals):
        vals = sorted(v for v in vals if v)
        return vals[len(vals) // 2] if vals else None
    sim_eua = {
        "publica": {"tuition": med(u["tuition"] for u in unis if u["control"] == "Pública"),
                    "cost": med(u["cost"] for u in unis if u["control"] == "Pública")},
        "privada": {"tuition": med(u["tuition"] for u in unis if u["control"] == "Privada sem fins lucrativos"),
                    "cost": med(u["cost"] for u in unis if u["control"] == "Privada sem fins lucrativos")},
    }

    # ---------------- páginas fixas
    s.page("/", "home.html", 1.0, courses=courses[:24], br_cursos=br["cursos"][:12], paises=europe.PAISES,
           elite=us.get("elite", [])[:12], n_unis=len(unis), n_courses=len(courses), n_br=len(br["cursos"]))
    s.page("/sobre/", "sobre.html", 0.3)
    s.page("/creditos-das-imagens/", "creditos.html", 0.2, lista=fotos.manifesto())
    s.page("/metodologia/", "metodologia.html", 0.4)
    s.page("/privacidade/", "privacidade.html", 0.2)
    s.page("/termos/", "termos.html", 0.2)
    s.page("/cookies/", "cookies.html", 0.2)
    s.page("/politica-editorial/", "politica_editorial.html", 0.3)
    s.page("/contato/", "contato.html", 0.2)
    s.page("/cotacao-dolar-euro-estudante/", "cotacao.html", 0.6)
    s.page("/404.html", "404.html", sitemap=False)
    sim_data = {"usd": fx["usd"]["valor"], "eur": fx["eur"]["valor"], "eua": sim_eua,
                "europa": [{"slug": p["slug"], "nome": p["nome"], "propina": (p["propina_min"] + p["propina_max"]) / 2,
                            "vida": (p["vida_min"] + p["vida_max"]) / 2} for p in europe.PAISES]}
    s.page("/simulador/custo-graduacao-exterior/", "simulador.html", 0.9, sim_json=json.dumps(sim_data))

    # ---------------- EUA
    s.page("/eua/", "eua_index.html", 0.9, states=states, courses=courses, elite=us.get("elite", [])[:30], n_unis=len(unis))
    for st in states:
        s.page(f"/eua/{st['slug']}/", "eua_estado.html", 0.6, st=st)
    for u in unis:
        cmp_ = compare_by_uni.get(u["slug"], [])[:12]
        similares = [x for x in states_lookup(states, u["uf"]) if x["slug"] != u["slug"]][:8]
        s.page(f"/universidade/{u['slug']}/", "universidade.html", 0.7 if u["slug"] in elite_slugs else 0.5,
               u=u, comparacoes=cmp_, similares=similares)
    s.page("/cursos/", "cursos_index.html", 0.8, courses=courses)
    for c in courses:
        s.page(f"/curso/{c['slug']}-eua/", "curso_eua.html", 0.7, c=c, br_rel=br_by_isced.get(c["isced"], [])[:6],
               us_rel=[x for x in us_by_isced.get(c["isced"], []) if x["slug"] != c["slug"]][:8])
    for a, b in us["compare"]:
        s.page(f"/comparar/{a['slug']}-vs-{b['slug']}/", "comparar.html", 0.4, a=a, b=b)

    # ---------------- Europa
    s.page("/estudar-na-europa/", "europa_index.html", 0.9, paises=europe.PAISES)
    for p in europe.PAISES:
        s.page(f"/estudar-na-europa/{p['slug']}/", "europa_pais.html", 0.8, p=p,
               outros=[x for x in europe.PAISES if x["slug"] != p["slug"]])

    # ---------------- Brasil
    s.page("/brasil/cursos/", "br_index.html", 0.8, cursos=br["cursos"])
    for c in br["cursos"]:
        s.page(f"/brasil/curso/{c['slug']}/", "br_curso.html", 0.6, c=c, us_rel=us_by_isced.get(c["isced"], [])[:6])
        for uf in c["ufs"]:
            if uf["top"] and uf["cursos"] >= 3:
                s.page(f"/brasil/curso/{c['slug']}/{uf['slug']}/", "br_curso_uf.html", 0.4, c=c, uf=uf)

    # ---------------- serviços adicionais (Sisu, Enade, ENEM, Portugal, Canadá, Austrália, ferramentas)
    extra_idx = []
    if extra is not None:
        from .render_extra import build_extra
        extra_idx = build_extra(s, us, br, extra)
        try:
            from .render_novos import build_novos
            extra_idx += build_novos(s, us, br, extra)
        except Exception:  # noqa: BLE001
            log.exception("Falha nos serviços novos")
        try:
            from .render_mais import build_mais
            extra_idx += build_mais(s, us, br, extra)
        except Exception:  # noqa: BLE001
            log.exception("Falha nos serviços da terceira leva")
        try:
            from .render_quarta import build_quarta
            extra_idx += build_quarta(s, us, br, extra)
        except Exception:  # noqa: BLE001
            log.exception("Falha nos serviços da quarta leva")

    # ---------------- busca, sitemap, robots, ads.txt, estáticos
    idx = ([{"t": c["nome"] + " nos EUA", "u": f"/curso/{c['slug']}-eua/", "k": "Curso EUA"} for c in courses]
           + [{"t": c["nome"] + " no Brasil", "u": f"/brasil/curso/{c['slug']}/", "k": "Curso Brasil"} for c in br["cursos"]]
           + [{"t": p["nome"], "u": f"/estudar-na-europa/{p['slug']}/", "k": "País"} for p in europe.PAISES]
           + extra_idx
           + [{"t": u["nome"], "u": f"/universidade/{u['slug']}/", "k": u["uf"]} for u in unis])
    (out / "busca.json").write_text(json.dumps(idx, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    try:
        from . import sentinela
        n_fontes = len(sentinela.fontes()) + 12  # páginas curadas + bases estruturadas (INEP, MEC, MTE, BCB...)
    except Exception:  # noqa: BLE001
        n_fontes = 12
    itens = novidades
    s.page("/novidades/", "novidades.html", 0.4, itens=itens, n_paginas=len(s.urls) + 1, n_fontes=n_fontes)
    write_sitemaps(out, site_url, s.urls, hoje, s.fp)
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nDisallow: /busca.json\nDisallow: /status/\n\nSitemap: {site_url}/sitemap.xml\n"
                                    f"# Resumo para modelos de linguagem: {site_url}/llms.txt\n")
    try:
        from . import llms
        llms.build(out, site_url, [u for u, _ in s.urls], {**ctx, "_titulos": s.titles})
    except Exception:  # noqa: BLE001
        log.exception("Falha ao gerar llms.txt")
    key = os.environ.get("INDEXNOW_KEY", "").strip()
    if re.fullmatch(r"[A-Za-z0-9-]{8,128}", key):
        (out / f"{key}.txt").write_text(key)
    if ctx["adsense_client"]:
        pub = ctx["adsense_client"].replace("ca-", "")
        (out / "ads.txt").write_text(f"google.com, {pub}, DIRECT, f08c47fec0942fa0\n")
    shutil.copytree(ROOT / "static", out / "static")
    for fav in ("favicon.ico", "favicon.svg"):
        if (ROOT / "static" / fav).exists():
            shutil.copy(ROOT / "static" / fav, out / fav)
    log.info("Site gerado: %d páginas", len(s.urls))
    log.info("Páginas indexáveis: %d de %d", len(s.urls), len(s.fp))
    return len(s.fp)  # total gerado (inclui noindex): base da trava de segurança da publicação


def states_lookup(states, uf):
    for st in states:
        if st["uf"] == uf:
            return st["unis"]
    return []


def write_sitemaps(out: Path, site_url: str, urls, hoje, fp=None):
    """Sitemaps por seção, com lastmod estável: a data só muda quando a impressão digital
    da página muda (estado guardado em lastmod.json ao lado das builds)."""
    fp = fp or {}
    state_path = out.parent / "lastmod.json"
    try:
        state = json.loads(state_path.read_text())
    except Exception:  # noqa: BLE001
        state = {}
    novo = {}
    for u, _ in urls:
        h = fp.get(u, "")
        old = state.get(u)
        novo[u] = old if old and old[0] == h else [h, hoje]
    tmp = state_path.with_suffix(".tmp")
    tmp.write_text(json.dumps(novo, separators=(",", ":")))
    os.replace(tmp, state_path)

    secoes = defaultdict(list)
    for u, p in urls:
        seg = u.strip("/").split("/")[0] or "home"
        seg = re.sub(r"[^a-z0-9-]", "", seg.lower().replace(".", "-")) or "outros"
        secoes[seg].append((u, p))
    for sec in [k for k, v in secoes.items() if len(v) < 50 and k != "geral"]:
        secoes["geral"].extend(secoes.pop(sec))
    chunk = 40000
    idx = []
    for sec in sorted(secoes):
        lst = secoes[sec]
        for i in range(0, len(lst), chunk):
            part = lst[i:i + chunk]
            name = f"sitemap-{sec}.xml" if len(lst) <= chunk else f"sitemap-{sec}-{i // chunk + 1}.xml"
            body = "".join(f"<url><loc>{site_url}{u}</loc><lastmod>{novo[u][1]}</lastmod>"
                           f"<priority>{p:.1f}</priority></url>" for u, p in part)
            (out / name).write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                    f'<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</urlset>')
            idx.append((name, max(novo[u][1] for u, _ in part)))
    body = "".join(f"<sitemap><loc>{site_url}/{n}</loc><lastmod>{lm}</lastmod></sitemap>" for n, lm in idx)
    (out / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n'
                                     f'<sitemapindex xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{body}</sitemapindex>')
