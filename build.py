#!/usr/bin/env python3
"""SOMA: genera la web estática en _site/.

Estructura:
  site.json            configuración global (nombre, redes, menú, Supabase, cifras)
  content/*.json       contenido editable (equipo, vías de apoyo, patrocinio)
  data/*.json          datos automáticos (YouTube)
  src/layout.html      plantilla común (cabecera, pie, metadatos, seguridad)
  src/pages/*.html     una página por archivo, con cabecera de datos entre '---'
  src/partials/*.html  trozos reutilizables ({% include nombre %})
  img/ fonts/ *.css app.js   se copian tal cual

Plantillas:
  {{ clave }}              valor de la página o de site.json (admite site.stats.x)
  {% include nombre %}     inserta src/partials/nombre.html
  {% componente args %}    HTML generado en Python (ver COMPONENTES)

Uso: python build.py            (BASE_URL opcional, por defecto la de site.json)
Solo usa la librería estándar de Python.
"""
import datetime as dt
import hashlib
import html
import json
import os
import re
import shutil
from pathlib import Path

ROOT = Path(__file__).resolve().parent
OUT = ROOT / "_site"
SRC = ROOT / "src"
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
BASE_URL = (os.environ.get("BASE_URL") or SITE["url"]).rstrip("/")
if BASE_URL.startswith("http://"):
    BASE_URL = "https://" + BASE_URL[len("http://"):]
STATIC = ["img", "fonts", "data", "styles.css", "b.css", "site.css", "app.js", "CNAME"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def load(name, default):
    p = ROOT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


EQUIPO = load("content/equipo.json", [])
APOYO = load("content/apoyo.json", {"vias": [], "gratis": []})
PATROCINIO = load("content/patrocinio.json", {})
EPISODIOS = load("data/episodios.json", [])
EXTRA_EPS = load("content/episodios-extra.json", [])
_seen = {e["id"] for e in EPISODIOS}
EPISODIOS += [e for e in EXTRA_EPS if e["id"] not in _seen]
EPISODIOS.sort(key=lambda e: (e.get("published") or "0000", e["id"]), reverse=True)

esc = html.escape

# ---------- utilidades ----------

def compact(n):
    if not isinstance(n, (int, float)):
        return ""
    if n >= 1e6:
        return f"{n / 1e6:.1f}".replace(".", ",").replace(",0", "") + " M"
    if n >= 1e3:
        return f"{round(n / 1e3)} K"
    return str(n)


def fecha(iso, approx=False):
    if not iso:
        return ""
    d = dt.date.fromisoformat(iso[:10])
    txt = f"{MONTHS[d.month - 1]} de {d.year}" if approx else f"{d.day} de {MONTHS[d.month - 1]} de {d.year}"
    return txt


def duracion(secs):
    h, m = divmod(round((secs or 0) / 60), 60)
    return f"{h} h {m:02d} min" if h else f"{m} min"


def thumb(ep_id):
    local = ROOT / "img" / "ep" / f"{ep_id}.jpg"
    return f"/img/ep/{ep_id}.jpg" if local.exists() else "/img/mesa3.jpg"


FORMAT_NAMES = {"1v5": "1 contra 5", "1v1": "Cara a cara", "entrevista": "Entrevista", "especial": "Especial"}


def yt_url(ep_id):
    return f"https://www.youtube.com/watch?v={ep_id}"


# ---------- componentes ----------

def ep_card(e, show_views=True, show_date=False):
    fmt = FORMAT_NAMES.get(e.get("format") or "", "")
    meta = [x for x in [fmt, duracion(e.get("seconds")) if e.get("seconds") else "",
                        fecha(e.get("published"), True) if show_date else ""] if x]
    views = f'<span class="b-ep-views"><strong data-views="{esc(e["id"])}">{compact(e.get("views"))}</strong> visualizaciones</span>' if show_views and e.get("views") else ""
    return (
        f'<a class="ep" href="{yt_url(e["id"])}" target="_blank" rel="noopener">'
        f'<img class="ep-thumb" src="{thumb(e["id"])}" alt="" loading="lazy" width="320" height="180">'
        f'<span class="b-ep-body">'
        f'<span class="ep-meta">{esc(" · ".join(meta))}</span>'
        f'<span class="b-ep-title">{esc(e["title"])}</span>{views}</span></a>'
    )


def c_episodes_latest(n="3"):
    eps = [e for e in EPISODIOS if e.get("kind") == "programa"][: int(n)]
    return '<div class="b-eps">' + "".join(ep_card(e) for e in eps) + "</div>"


def c_episodes_top(n="3"):
    eps = sorted((e for e in EPISODIOS if e.get("kind") == "programa"), key=lambda e: e.get("views") or 0, reverse=True)[: int(n)]
    return '<div class="b-eps">' + "".join(ep_card(e) for e in eps) + "</div>"


def c_archive(_=""):
    items = []
    for e in EPISODIOS:
        fmt = e.get("format") or ""
        items.append(
            f'<li class="arch-item" data-kind="{esc(e.get("kind", ""))}" data-format="{esc(fmt)}" '
            f'data-views="{e.get("views") or 0}" data-date="{esc(e.get("published") or "")}" '
            f'data-text="{esc(e["title"].lower())}">{ep_card(e, show_date=True)}</li>'
        )
    n_prog = sum(1 for e in EPISODIOS if e.get("kind") == "programa")
    chips = "".join(
        f'<button type="button" class="chip" data-filter-format="{k}" aria-pressed="false">{v}</button>'
        for k, v in FORMAT_NAMES.items()
    )
    return f"""
<div class="arch-tools" role="search">
  <label class="visually-hidden" for="arch-q">Buscar en el archivo</label>
  <input id="arch-q" class="arch-q" type="search" placeholder="Busca un tema o un invitado…" autocomplete="off">
  <div class="arch-row">
    <div class="chips" aria-label="Filtrar por formato">
      <button type="button" class="chip" data-filter-format="" aria-pressed="true">Todos</button>{chips}
    </div>
    <div class="arch-opts">
      <label class="check"><input type="checkbox" id="arch-full" checked> <span>Solo programas completos</span></label>
      <label class="visually-hidden" for="arch-sort">Ordenar</label>
      <select id="arch-sort" class="arch-sort">
        <option value="date">Más recientes</option>
        <option value="views">Más vistos</option>
      </select>
    </div>
  </div>
  <p class="b-small" id="arch-count" aria-live="polite">{n_prog} programas</p>
</div>
<ul class="arch-list" id="arch-list">{''.join(items)}</ul>
<p class="arch-empty b-small" id="arch-empty" hidden>Nada coincide con esa búsqueda. Prueba con otra palabra.</p>
"""


def c_stats(_=""):
    s = SITE["stats"]
    subs = f'{s["subscribers"]:,}'.replace(",", ".")
    return f"""<div class="wrap b-stats">
    <div class="stat"><span class="stat-num">{s['views_year']}</span><span class="stat-label">visualizaciones en un año</span></div>
    <div class="stat"><span class="stat-num">{s['attention']}</span><span class="stat-label">de atención media</span></div>
    <div class="stat"><span class="stat-num" data-channel="subscribers">{subs}</span><span class="stat-label">suscriptores</span></div>
    <div class="stat"><span class="stat-num">{s['monthly_viewers']}</span><span class="stat-label">espectadores al mes</span></div>
  </div>"""


def c_latest_id(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    return esc(e["id"]) if e else "bVz9KoMUSQ4"


def c_latest_title(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    return esc(e["title"]) if e else ""


def c_latest_poster(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    if e and (ROOT / "img" / "ep" / f"{e['id']}.jpg").exists():
        return f"/img/ep/{e['id']}.jpg"
    return "/img/mesa3.jpg"


def socials_html(pairs):
    return '<div class="socials">' + "".join(
        f'<a class="social" href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a>' for n, u in pairs
    ) + "</div>"


def c_team_cards(_=""):
    out = []
    for m in EQUIPO:
        out.append(
            f'<button type="button" class="member" data-open="perfil-{m["id"]}" aria-haspopup="dialog">'
            f'<img src="{m["photo"]}" width="900" height="1125" loading="lazy" alt="Retrato de {esc(m["name"])}">'
            f'<span class="member-body"><span class="member-name">{esc(m["name"])}</span>'
            f'<span class="member-role">{esc(m["role"])}</span>'
            f'<span class="b-more">Conocer más <span aria-hidden="true">→</span></span></span></button>'
        )
    return '<div class="team-grid">' + "".join(out) + "</div>"


CLOSE_SVG = '<svg width="20" height="20" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" aria-hidden="true"><path d="M6 6l12 12M18 6L6 18"/></svg>'


def c_team_dialogs(_=""):
    out = []
    for m in EQUIPO:
        bio = "".join(f"<li>{esc(b)}</li>" for b in m["bio"])
        out.append(f"""<dialog class="profile" id="perfil-{m['id']}" aria-labelledby="perfil-{m['id']}-t">
  <div class="profile-inner b-profile">
    <img class="profile-photo" src="{m['photo']}" width="900" height="1125" alt="" loading="lazy">
    <div class="profile-text">
      <p class="b-label">{esc(m['alias'])}</p>
      <h3 class="profile-name" id="perfil-{m['id']}-t">{esc(m['name'])}</h3>
      <p class="profile-role">{esc(m['role'])}</p>
      <ul class="b-bio">{bio}</ul>
      {socials_html(m['socials'])}
    </div>
  </div>
  <button type="button" class="profile-close" data-close autofocus aria-label="Cerrar {esc(m['name'])}">{CLOSE_SVG}</button>
</dialog>""")
    return "\n".join(out)


def c_team_full(_=""):
    out = []
    for m in EQUIPO:
        bio = "".join(f"<li>{esc(b)}</li>" for b in m["bio"])
        out.append(f"""<article class="person" id="{m['id']}">
  <img class="person-photo" src="{m['photo']}" width="900" height="1125" alt="Retrato de {esc(m['name'])}" loading="lazy">
  <div class="person-text">
    <p class="b-label">{esc(m['alias'])}</p>
    <h2 class="person-name">{esc(m['name'])}</h2>
    <p class="profile-role">{esc(m['role'])}</p>
    <ul class="b-bio">{bio}</ul>
    {socials_html(m['socials'])}
  </div>
</article>""")
    return '<div class="people">' + "".join(out) + "</div>"


def c_support(which="todas"):
    vias = [v for v in APOYO["vias"] if v["status"] in ("activo", "pronto")]
    if which == "activas":
        vias = [v for v in vias if v["status"] == "activo"]
    out = []
    for v in vias:
        soon = v["status"] == "pronto" or not v.get("url")
        badge = '<span class="b-badge b-badge-soft">Muy pronto</span>' if soon else ""
        cta = (f'<span class="support-cta is-soon" aria-disabled="true">Disponible muy pronto</span>' if soon else
               f'<a class="support-cta" href="{esc(v["url"])}" target="_blank" rel="noopener">{esc(v["cta"])} <span aria-hidden="true">→</span></a>')
        out.append(f'<li class="support-card{" is-soon" if soon else ""}"><h3>{esc(v["name"])} {badge}</h3><p>{v["line"]}</p>{cta}</li>')
    return '<ul class="support-grid">' + "".join(out) + "</ul>"


def c_support_free(_=""):
    return '<ul class="b-ticks">' + "".join(f"<li>{esc(x)}</li>" for x in APOYO.get("gratis", [])) + "</ul>"


def c_why(_=""):
    return '<ul class="b-why">' + "".join(
        f'<li><span class="b-why-num">{n}</span><span>{t}</span></li>' for n, t in PATROCINIO.get("why", [])
    ) + "</ul>"


def c_offers(_=""):
    out = []
    for o in PATROCINIO.get("offers", []):
        badge = ' <span class="b-badge">Recomendado</span>' if o.get("featured") else ""
        out.append(
            f'<li class="b-offer{" is-featured" if o.get("featured") else ""}">'
            f'<img class="b-offer-logo" src="/img/emblem-128.png" alt="" width="44" height="44" loading="lazy">'
            f'<div class="b-offer-text"><h3>{esc(o["name"])}{badge}</h3><p>{esc(o["line"])}</p></div>'
            f'<a class="offer-cta" href="#solicitud" data-modalidad="{esc(o["name"])}">{esc(o["cta"])} <span aria-hidden="true">→</span></a></li>'
        )
    return '<ul class="b-offers">' + "".join(out) + "</ul>"


def c_offer_options(_=""):
    return "".join(f"<option>{esc(o['name'])}</option>" for o in PATROCINIO.get("offers", []))


def c_sponsors(_=""):
    sp = PATROCINIO.get("sponsors", [])
    if not sp:
        return ""
    cards = "".join(
        f'<li class="sponsor"><a href="{esc(s["url"])}" target="_blank" rel="sponsored noopener">'
        f'<img src="{esc(s["logo"])}" alt="{esc(s["name"])}" loading="lazy"><span>{esc(s.get("line", ""))}</span></a></li>'
        for s in sp
    )
    return f'<h3 class="b-sub">Han confiado en SOMA</h3><ul class="sponsors">{cards}</ul>'


def c_sponsor_note(_=""):
    return esc(PATROCINIO.get("note", ""))


def socials_in(group):
    """Redes de site.json de un grupo (redes/podcast/apoyo). Las que no tienen url no se muestran."""
    return [s for s in SITE["socials"] if s.get("url") and (not group or s.get("group") == group)]


def ext_link(s, cls=""):
    c = f' class="{cls}"' if cls else ""
    return f'<a{c} href="{esc(s["url"])}" target="_blank" rel="noopener me">{esc(s["name"])}</a>'


def c_footer_socials(group=""):
    return " · ".join(ext_link(s) for s in socials_in(group.strip() or "apoyo"))


FOOTER_TITLES = {"redes": "Síguenos", "podcast": "Escúchanos"}


def c_footer_col(group):
    group = group.strip()
    items = socials_in(group)
    if not items:
        return ""
    return f'<div><p class="footer-h">{FOOTER_TITLES.get(group, group)}</p>' + "".join(ext_link(s) for s in items) + "</div>"


def c_follow(_=""):
    """Bloque de portada: plataformas de podcast y redes sociales."""
    parts = []
    for group, title in (("podcast", "Escúchanos en podcast"), ("redes", "Síguenos en redes")):
        items = socials_in(group)
        if items:
            parts.append(f'<div class="follow-group"><h3 class="b-sub">{title}</h3><div class="chips">'
                         + "".join(ext_link(s, "chip chip-link") for s in items) + "</div></div>")
    if not parts:
        return ""
    return ('<section id="siguenos" class="wrap section b-section" aria-labelledby="siguenos-h">'
            '<div class="b-head"><h2 id="siguenos-h" class="h2">Escucha y sigue a SOMA</h2>'
            '<p class="b-small">En audio para el camino y en vídeo corto para el día a día</p></div>'
            '<div class="follow">' + "".join(parts) + "</div></section>")


def c_same_as(_=""):
    return json.dumps([s["url"] for s in socials_in("")], ensure_ascii=False)


def c_year(_=""):
    return str(dt.date.today().year)


def c_today(_=""):
    d = dt.date.today()
    return f"{MONTHS[d.month - 1]} de {d.year}"


COMPONENTES = {
    "episodes_latest": c_episodes_latest, "episodes_top": c_episodes_top, "archive": c_archive,
    "stats": c_stats, "latest_id": c_latest_id, "latest_title": c_latest_title, "latest_poster": c_latest_poster,
    "team_cards": c_team_cards, "team_dialogs": c_team_dialogs, "team_full": c_team_full,
    "support": c_support, "support_free": c_support_free, "why": c_why, "offers": c_offers,
    "offer_options": c_offer_options, "sponsors": c_sponsors, "sponsor_note": c_sponsor_note,
    "footer_socials": c_footer_socials, "footer_col": c_footer_col, "follow": c_follow, "same_as": c_same_as,
    "year": c_year, "today": c_today,
}

# ---------- motor de plantillas ----------

def lookup(ctx, key):
    cur = ctx
    for part in key.split("."):
        if isinstance(cur, dict) and part in cur:
            cur = cur[part]
        else:
            return None
    return cur


def render(text, ctx, depth=0):
    if depth > 8:
        raise RecursionError("Inclusiones anidadas demasiado profundas")

    def tag(m):
        name, _, arg = m.group(1).strip().partition(" ")
        if name == "include":
            p = SRC / "partials" / f"{arg.strip()}.html"
            return render(p.read_text(encoding="utf-8"), ctx, depth + 1)
        if name not in COMPONENTES:
            raise KeyError(f"Componente desconocido: {name}")
        return COMPONENTES[name](arg.strip()) if arg.strip() else COMPONENTES[name]()

    text = re.sub(r"\{%\s*(.+?)\s*%\}", tag, text)

    def var(m):
        v = lookup(ctx, m.group(1).strip())
        if v is None:
            raise KeyError(f"Variable sin valor: {m.group(1)}")
        return str(v)

    return re.sub(r"\{\{\s*([\w.]+)\s*\}\}", var, text)


def parse_page(path):
    raw = path.read_text(encoding="utf-8")
    meta = {}
    if raw.startswith("---"):
        _, head, raw = raw.split("---", 2)
        for line in head.strip().splitlines():
            k, _, v = line.partition(":")
            meta[k.strip()] = v.strip()
    return meta, raw


def asset_version(name):
    p = ROOT / name
    return hashlib.sha256(p.read_bytes()).hexdigest()[:10] if p.exists() else "0"


def nav_html(current):
    out = []
    for item in SITE["nav"]:
        cur = ' aria-current="page"' if item["href"] == current else ""
        out.append(f'<a href="{item["href"]}"{cur}>{esc(item["label"])}</a>')
    return "".join(out)


def csp():
    sb = SITE["supabase_url"]
    return "; ".join([
        "default-src 'self'",
        "script-src 'self'",
        "style-src 'self' 'unsafe-inline'",
        "img-src 'self' data:",
        "font-src 'self'",
        f"connect-src 'self' {sb}",
        "frame-src https://www.youtube-nocookie.com",
        "form-action 'self' https://somaprograma.substack.com",
        "base-uri 'self'",
        "object-src 'none'",
        "upgrade-insecure-requests",
    ])


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for item in STATIC:
        src = ROOT / item
        if src.is_dir():
            shutil.copytree(src, OUT / item)
        elif src.exists():
            shutil.copy2(src, OUT / item)

    layout = (SRC / "layout.html").read_text(encoding="utf-8")
    versions = {"styles": asset_version("styles.css"), "b": asset_version("b.css"), "site": asset_version("site.css"),
                "app": asset_version("app.js"), "fonts": asset_version("fonts/fonts.css")}
    pages = []
    for path in sorted((SRC / "pages").glob("*.html")):
        meta, body = parse_page(path)
        slug = path.stem
        url = "/" if slug == "index" else ("/404.html" if slug == "404" else f"/{slug}/")
        ctx = {
            "site": SITE, "page": meta, "base_url": BASE_URL, "url": url,
            "canonical": BASE_URL + url, "csp": csp(), "v": versions,
            "robots": meta.get("robots", "index, follow"),
            "og_image": BASE_URL + meta.get("image", "/img/og.jpg"),
            "nav": nav_html(url), "body_class": meta.get("body_class", "b"),
            "title": meta.get("title", SITE["name"]), "description": meta.get("description", SITE["tagline"]),
        }
        ctx["content"] = render(body, ctx)
        page_html = render(layout, ctx)
        dest = OUT / ("index.html" if slug == "index" else ("404.html" if slug == "404" else f"{slug}/index.html"))
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page_html, encoding="utf-8")
        if slug != "404" and "noindex" not in ctx["robots"]:
            pages.append((url, meta.get("priority", "0.6")))

    today = dt.date.today().isoformat()
    urls = "".join(f"  <url><loc>{BASE_URL}{u}</loc><lastmod>{today}</lastmod><priority>{p}</priority></url>\n" for u, p in pages)
    (OUT / "sitemap.xml").write_text(f'<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n{urls}</urlset>\n', encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n", encoding="utf-8")
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
    (OUT / ".well-known").mkdir()
    (OUT / ".well-known" / "security.txt").write_text(
        f"Contact: mailto:{SITE['email']}\nExpires: {expires}\nPreferred-Languages: es, en\n"
        f"Canonical: {BASE_URL}/.well-known/security.txt\nPolicy: {BASE_URL}/privacidad/#seguridad\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    print(f"Web generada en {OUT} · {len(pages)} páginas indexables · {len(EPISODIOS)} vídeos · {BASE_URL}")


if __name__ == "__main__":
    build()
