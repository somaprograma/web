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
STATIC = ["img", "fonts", "styles.css", "b.css", "site.css", "app.js", "admin.js", "CNAME", "google3571464fc2f93fd7.html"]
MONTHS = ["enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto",
          "septiembre", "octubre", "noviembre", "diciembre"]


def load(name, default):
    p = ROOT / name
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default


EQUIPO = load("content/equipo.json", [])
APOYO = load("content/apoyo.json", {"vias": [], "gratis": []})
PATROCINIO = load("content/patrocinio.json", {})
YT_LIVE = load("data/youtube.json", {})
ESTAD = load("data/estadisticas.json", {})  # YouTube Analytics (scripts/estadisticas.py); si falta, cifras a mano
TEMAS = load("content/temas.json", [])
INVITADOS = load("content/invitados.json", [])
AGENDA = load("content/agenda.json", [])
PODCAST = load("data/podcast.json", {})
# Lo que decide el equipo desde /admin/ (agenda y episodios). Lo descarga scripts/panel.py; aquí no se usa la red.
PANEL = load("data/panel.json", {})
AGENDA_REMOTA = PANEL.get("agenda", [])
_corr = load("content/correcciones.json", {})
CORRECCIONES = [(re.compile(a), b) for a, b in _corr.get("reglas", [])]
TITULOS = [(re.compile(a), b) for a, b in _corr.get("titulos", [])]


def corregir(text, reglas=CORRECCIONES):
    for pat, rep in reglas:
        text = pat.sub(rep, text)
    return text


def limpiar_descripcion(text):
    """Quita lo que en la web sobra: el enlace a nosotros mismos, marcas de formato (**, ###, ---) y tiempos sin rellenar (00:XX)."""
    out = []
    for ln in (text or "").splitlines():
        if "somaprograma.com" in ln or re.match(r"\W*\d{1,2}:XX", ln) or re.fullmatch(r"\s*[-_*]{3,}\s*", ln):
            continue
        out.append(re.sub(r"^\s*#{1,6}\s+", "", ln.replace("**", "")))
    return "\n".join(out).strip()


def catalogo():
    """Separa los episodios que se publican de los retirados (no están en YouTube, o el equipo los ha ocultado)."""
    manual = load("content/episodios-estado.json", {})
    panel = {p["id"]: p for p in PANEL.get("episodios", [])}
    ocultos = set(manual.get("ocultar", [])) | {i for i, p in panel.items() if not p.get("visible", True)}
    activos, retirados = [], []
    for e in load("data/episodios.json", []):
        if e.get("estado") == "retirado" or e["id"] in ocultos:
            retirados.append(e)
            continue
        p = panel.get(e["id"], {})
        activos.append({**e, "title": p.get("titulo") or corregir(e["title"], TITULOS), "resumen": p.get("resumen", ""),
                        "destacado": p.get("destacado", False), "transcripcion": p.get("transcripcion", True)})
    activos.sort(key=lambda e: (e.get("published") or "0000", e["id"]), reverse=True)
    return activos, retirados


EPISODIOS, RETIRADOS = catalogo()
VIDEO_DATA = {}
for _e in EPISODIOS:
    _d = load(f"data/videos/{_e['id']}.json", None)
    if _d:
        _d["description"] = limpiar_descripcion(_d.get("description"))
        _d["transcript"] = [[_s, corregir(_t)] for _s, _t in _d.get("transcript", [])] if _e["transcripcion"] else []
        VIDEO_DATA[_e["id"]] = _d


def _slugify(text, max_len=80):
    import unicodedata
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    return (t[:max_len].rsplit("-", 1)[0] if len(t) > max_len else t) or "episodio"


esc = html.escape
try:
    from PIL import Image  # opcional: portadas ligeras para el móvil
except ImportError:
    Image = None
POSTERS_MD = {}

# ---------- utilidades ----------

def compact(n):
    if not isinstance(n, (int, float)):
        return ""
    if n >= 1e6:
        return f"{n / 1e6:.1f}".replace(".", ",").replace(",0", "") + " M"
    if n >= 1e3:
        return f"{round(n / 1e3)} K"
    return str(n)


# ---------- SEO ----------
SIGLAS = {"IA", "OF", "SOMA", "LGTBI", "LGBTI", "ONG", "UE", "EEUU", "PSOE", "PP", "VOX", "ADN", "OTAN", "ONU", "CIS",
          "PIB", "IVA", "IRPF", "TV", "DJ", "EE", "UU", "TDAH", "TEA", "ETA", "IRA", "USA", "UK", "CEO", "IVE"}
EMOJI_RE = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\u200b-\u200f\u2060-\u206f\ufe0f]")


def clean_title(t):
    """Título para buscadores e IA: sin símbolos de numeración (‡7, ★3, #8), menciones ni emojis, y sin mayúsculas gritadas."""
    t = re.sub(r"[‡★]\s*\d*", "", t)
    t = re.sub(r"^\s*#\d+\s*", "", t)
    t = re.sub(r"\s*@(\w+)", lambda m: "" if m.group(1).lower() in TEAM_HANDLES else
               " " + (handle_name(m.group(1)) or re.sub(r"(?i)(\d+|ytb|oficial)$", "", m.group(1))), t)
    t = sin_gritos(EMOJI_RE.sub("", t)).strip()
    # Mayúscula al principio, tras «|» y en la pregunta que sigue a dos puntos (en español, tras «:» va minúscula)
    t = re.sub(r"(^[\"“]?[¿¡]?|\|\s*[\"“]?[¿¡]?|:\s*[\"“]?[¿¡])([a-záéíóúüñàèòïç])", lambda m: m.group(1) + m.group(2).upper(), t)
    return re.sub(r"\s+", " ", t).strip(" |·-")


NOMBRES = {"onlyfans": "OnlyFans", "youtube": "YouTube", "tiktok": "TikTok", "instagram": "Instagram", "españa": "España",
           "europa": "Europa", "cataluña": "Cataluña", "catalunya": "Catalunya", "soma": "SOMA", "occidente": "Occidente",
           "yassine": "Yassine", "roma gallardo": "Roma Gallardo", "carles tamayo": "Carles Tamayo", "willyrex": "Willyrex",
           "eduardo garzon": "Eduardo Garzón", "garzon": "Garzón"}


TEAM_HANDLES = {u.rstrip("/").rsplit("/", 1)[-1].lstrip("@").lower()
                for m in load("content/equipo.json", []) for _, u in m.get("socials", [])} | {"somaprograma"}


def handle_name(handle):
    """@JuanSotoIvarsYtb → «Juan Soto Ivars» si es un invitado conocido; si no, nada."""
    h = handle.lower()
    for g in INVITADOS:
        if any(a.replace(" ", "").lower() in h for a in [g["name"]] + g.get("match", []) if len(a) > 5):
            return g["name"]
    return ""


def sin_gritos(t):
    """Pasa a minúsculas las palabras escritas enteras en mayúsculas (salvo siglas) y recupera los nombres propios."""
    t = re.sub(r"\b[A-ZÁÉÍÓÚÜÑÀÈÒÏÇ]{2,}\b", lambda m: m.group(0) if m.group(0) in SIGLAS else m.group(0).lower(), t)
    t = re.sub(r"(?<=[a-záéíóúüñ] )[AYOEU](?= [a-záéíóúüñ])", lambda m: m.group(0).lower(), t)
    nombres = dict(NOMBRES)
    for g in INVITADOS:  # «SILVIA ORRIOLS» → «Silvia Orriols»
        for alias in [g["name"]] + g.get("match", []):
            if " " in alias:
                nombres[alias.lower()] = alias
    pat = r"\b(" + "|".join(re.escape(k) for k in sorted(nombres, key=len, reverse=True)) + r")\b"
    return re.sub(pat, lambda m: nombres.get(m.group(0).lower(), m.group(0)) if m.group(0).islower() or m.group(0).isupper()
                  or m.group(0).lower() == "soma" else m.group(0), t, flags=re.I)


def clean_text(desc):
    """Descripción de YouTube sin enlaces, menciones, hashtags ni emojis, en una sola línea."""
    lines = []
    for ln in (desc or "").splitlines():
        ln = sin_gritos(EMOJI_RE.sub("", re.sub(r"https?://\S+|[@#]\w+", "", ln))).strip(" -–·|👉:")
        if len(ln) > 3:
            lines.append(ln)
    text = re.sub(r"\s+", " ", " ".join(lines)).strip()
    return text[:1].upper() + text[1:]


def cut(text, n=155):
    return text if len(text) <= n else text[:n].rsplit(" ", 1)[0].rstrip(",;:") + "…"


def ld_script(obj):
    return '<script type="application/ld+json">' + json.dumps(obj, ensure_ascii=False).replace("</", "<\\/") + "</script>"


def crumbs_ld(*items):
    """Migas de pan para Google: [(nombre, url), …] empezando por la portada."""
    items = (("Inicio", "/"),) + items
    return {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": i + 1, "name": n, "item": BASE_URL + u} for i, (n, u) in enumerate(items)]}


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


def thumb_hd(ep_id):
    return f"/img/ep-hd/{ep_id}.jpg" if (ROOT / "img" / "ep-hd" / f"{ep_id}.jpg").exists() else thumb(ep_id)


FORMAT_NAMES = {"1v5": "1 contra 5", "1v1": "Cara a cara", "entrevista": "Entrevista", "especial": "Especial"}


def yt_url(ep_id):
    return f"https://www.youtube.com/watch?v={ep_id}"


def ep_url(e):
    return f"/episodios/{e['slug']}/"


def clock(sec):
    sec = int(sec or 0)
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def iso_duration(sec):
    sec = int(sec or 0)
    h, rest = divmod(sec, 3600)
    m, s = divmod(rest, 60)
    return f"PT{h}H{m}M{s}S" if h else f"PT{m}M{s}S"


def norm(text):
    import unicodedata
    return unicodedata.normalize("NFKD", (text or "").lower()).encode("ascii", "ignore").decode()


def mentions(text_norm, keywords):
    """¿Aparece alguna palabra clave? 'feminis*' admite cualquier final (feminismo, feministas…)."""
    for k in keywords:
        k = norm(k)
        tail = "" if k.endswith("*") else r"(?![a-z0-9])"
        if re.search(r"(?<![a-z0-9])" + re.escape(k.rstrip("*")) + tail, text_norm):
            return True
    return False


def ep_text(e):
    """Título + descripción + capítulos, normalizado, para clasificar por temas e invitados."""
    vd = VIDEO_DATA.get(e["id"], {})
    desc = vd.get("description", "")
    parts = [e["title"], desc[:450]]
    return norm(" \n ".join(parts))


EP_TEXT = {e["id"]: ep_text(e) for e in EPISODIOS}


def eps_for_topic(t):
    """Episodios de un tema: por palabras clave en título y comienzo de la descripción.
    En content/temas.json, "incluir" y "excluir" (ids de YouTube) corrigen a mano la clasificación."""
    inc, exc = set(t.get("incluir", [])), set(t.get("excluir", []))
    return [e for e in EPISODIOS if e["id"] in inc or (e["id"] not in exc and mentions(EP_TEXT[e["id"]], t["keywords"]))]


def eps_for_guest(g):
    return [e for e in EPISODIOS if mentions(norm(e["title"] + " " + VIDEO_DATA.get(e["id"], {}).get("description", "")[:600]),
                                              g.get("match") or [g["name"]])]


TOPIC_EPS = {t["id"]: eps_for_topic(t) for t in TEMAS}
GUEST_EPS = {g["slug"]: eps_for_guest(g) for g in INVITADOS}
EP_TOPICS, EP_GUESTS = {e["id"]: [] for e in EPISODIOS}, {e["id"]: [] for e in EPISODIOS}
for _t in TEMAS:
    for _e in TOPIC_EPS[_t["id"]]:
        EP_TOPICS[_e["id"]].append(_t)
for _g in INVITADOS:
    for _e in GUEST_EPS[_g["slug"]]:
        EP_GUESTS[_e["id"]].append(_g)
BY_ID = {e["id"]: e for e in EPISODIOS}


# ---------- componentes ----------

def ep_card(e, show_views=True, show_date=False):
    fmt = FORMAT_NAMES.get(e.get("format") or "", "")
    meta = [x for x in [fmt, duracion(e.get("seconds")) if e.get("seconds") else "",
                        fecha(e.get("published"), True) if show_date else ""] if x]
    views = f'<span class="b-ep-views"><strong>{compact(e.get("views"))}</strong> visualizaciones</span>' if show_views and e.get("views") else ""
    return (
        f'<a class="ep" href="{ep_url(e)}">'
        f'<img class="ep-thumb" src="{thumb(e["id"])}" alt="" loading="lazy" width="320" height="180">'
        f'<span class="b-ep-body">'
        f'<span class="ep-meta">{esc(" · ".join(meta))}</span>'
        f'<span class="b-ep-title">{esc(e["title"])}</span>{views}</span></a>'
    )


def c_episodes_latest(n="3"):
    eps = [e for e in EPISODIOS if e.get("kind") == "programa"][: int(n)]
    return '<div class="b-eps">' + "".join(ep_card(e) for e in eps) + "</div>"


def c_episodes_top(n="3"):
    """Los más vistos. Los marcados como «destacado» en el panel van primero."""
    eps = sorted((e for e in EPISODIOS if e.get("kind") == "programa"), key=lambda e: (e["destacado"], e.get("views") or 0), reverse=True)[: int(n)]
    return '<div class="b-eps">' + "".join(ep_card(e) for e in eps) + "</div>"


def archive_text(e):
    return " ".join([e["title"]] + [x["name"] for x in EP_TOPICS[e["id"]] + EP_GUESTS[e["id"]]]).lower()


def c_archive(_=""):
    items = []
    for e in EPISODIOS:
        fmt = e.get("format") or ""
        items.append(
            f'<li class="arch-item" data-kind="{esc(e.get("kind", ""))}" data-format="{esc(fmt)}" '
            f'data-views="{e.get("views") or 0}" data-date="{esc(e.get("published") or "")}" '
            f'data-text="{esc(archive_text(e))}">{ep_card(e, show_date=True)}</li>'
        )
    n_prog = sum(1 for e in EPISODIOS if e.get("kind") == "programa")
    chips = "".join(
        f'<button type="button" class="chip" data-filter-format="{k}" aria-pressed="false">{v}</button>'
        for k, v in FORMAT_NAMES.items()
    )
    return f"""
<div class="arch-tools" role="search">
  <label class="visually-hidden" for="arch-q">Buscar en el archivo</label>
  <input id="arch-q" class="arch-q" type="search" placeholder="Tema, invitado o palabra…" autocomplete="off">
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
<p class="arch-empty b-small" id="arch-empty" hidden>Ningún título coincide con esa búsqueda.</p>
<section class="said" id="said" hidden aria-labelledby="said-h">
  <h2 class="said-h" id="said-h">Dicho en los programas</h2>
  <p class="b-small" id="said-count" aria-live="polite"></p>
  <ol class="said-list" id="said-list"></ol>
  <p><button type="button" class="btn btn-line" id="said-more" hidden>Ver más programas</button></p>
  <p class="b-small said-note">Búsqueda en las transcripciones automáticas de {c_counts("transcritos")} programas. Pueden tener errores en nombres propios: si no encuentras algo, prueba con otra forma de escribirlo.</p>
</section>
"""


def big(n):
    """4662755 → '4,6 M' · 739100 → '739 K'."""
    if n >= 1e6:
        return f"{int(n / 1e5) / 10:.1f} M".replace(".", ",").replace(",0 M", " M")
    if n >= 1e3:
        return f"{int(n / 1e3)} K"
    return str(n)


def c_stats(_=""):
    s = SITE["stats"]
    subs = f'{(YT_LIVE.get("channel") or {}).get("subscribers") or s["subscribers"]:,}'.replace(",", ".")
    views = big(ESTAD["visualizaciones_ano"]) if ESTAD.get("visualizaciones_ano") else s["views_year"]
    att = f'{ESTAD["atencion_min"]} min' if ESTAD.get("atencion_min") else s["attention"]
    if ESTAD.get("horas_ano"):
        last = f'<span class="stat-num">{big(ESTAD["horas_ano"])}</span><span class="stat-label">horas vistas en un año</span>'
    else:
        last = f'<span class="stat-num">{s["monthly_viewers"]}</span><span class="stat-label">espectadores al mes</span>'
    return f"""<div class="wrap b-stats">
    <div class="stat"><span class="stat-num">{views}</span><span class="stat-label">visualizaciones en un año</span></div>
    <div class="stat"><span class="stat-num">{att}</span><span class="stat-label">de atención media</span></div>
    <div class="stat"><span class="stat-num">{subs}</span><span class="stat-label">suscriptores</span></div>
    <div class="stat">{last}</div>
  </div>"""


def c_latest_id(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    return esc(e["id"]) if e else "bVz9KoMUSQ4"


def c_latest_title(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    return esc(e["title"]) if e else ""


def c_latest_poster(_=""):
    e = next((e for e in EPISODIOS if e.get("kind") == "programa"), None)
    if e and (ROOT / "img" / "ep-hd" / f"{e['id']}.jpg").exists():
        return f"/img/ep-hd/{e['id']}.jpg"
    if e and (ROOT / "img" / "ep" / f"{e['id']}.jpg").exists():
        return f"/img/ep/{e['id']}.jpg"
    return "/img/mesa3.jpg"


def poster_img(src):
    """Portada del reproductor. En el móvil se sirve una versión ligera (WebP de 800 px) si Pillow está instalado."""
    img = f'<img class="player-poster" src="{src}" alt="" width="1280" height="720" fetchpriority="high">'
    if Image is None or not src.startswith("/img/ep-hd/"):
        return img
    md = "/img/ep-md/" + src.rsplit("/", 1)[1].replace(".jpg", ".webp")
    POSTERS_MD[src] = md
    return f'<picture><source media="(max-width: 600px)" type="image/webp" srcset="{md}">{img}</picture>'


def write_posters_md():
    """Crea en _site las portadas ligeras que han pedido las páginas."""
    for src, md in POSTERS_MD.items():
        out = OUT / md.lstrip("/")
        out.parent.mkdir(parents=True, exist_ok=True)
        with Image.open(ROOT / src.lstrip("/")) as im:
            im = im.convert("RGB")
            im.thumbnail((800, 800))
            im.save(out, "WEBP", quality=76, method=6)


def c_latest_poster_img(_=""):
    return poster_img(c_latest_poster())


def c_views_of(arg):
    """Visualizaciones de un vídeo (por id) o la suma de un formato de programa (p. ej. 1v5)."""
    eps = [e for e in EPISODIOS if e["id"] == arg or (e.get("kind") == "programa" and e.get("format") == arg)]
    n = sum((YT_LIVE.get("videos") or {}).get(e["id"], {}).get("views") and
            int(YT_LIVE["videos"][e["id"]]["views"]) or int(e.get("views") or 0) for e in eps)
    if not n:
        raise ValueError(f"views_of: sin datos para {arg}")
    return compact(n)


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


def via_activa(via_id):
    return any(v["id"] == via_id and v["status"] == "activo" for v in APOYO["vias"])


def c_newsletter(_=""):
    """Formulario de la newsletter: solo si está en 'activo' en content/apoyo.json."""
    return partial("newsletter") if via_activa("substack") else ""


def c_support(which="todas"):
    vias = [v for v in APOYO["vias"] if v["status"] in ("activo", "pronto")]
    if which == "activas":
        vias = [v for v in vias if v["status"] == "activo"]
        if not vias:
            return c_support_free()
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


def fecha_es(iso):
    try:
        d = dt.date.fromisoformat(iso[:10])
        return f"{d.day} de {MONTHS[d.month - 1]} de {d.year}"
    except (TypeError, ValueError):
        return ""


def live_tokens(text):
    """Sustituye {vistas_canal}, {programas}, {fecha_datos}, {atencion}, {edad_18_44}, {fuera_espana},
    {fecha_estudio} y {fuente_estudio} por los datos del día. Sin YouTube Analytics, usa las cifras escritas a mano."""
    views = (YT_LIVE.get("channel") or {}).get("views") or 0
    progs = sum(1 for e in EPISODIOS if e.get("kind") == "programa")
    st = SITE["stats"]
    vals = {
        "{vistas_canal}": "+" + big(views) if views else "—",
        "{programas}": str(progs),
        "{fecha_datos}": fecha_es(YT_LIVE.get("updated", "")),
        "{atencion}": f'{ESTAD["atencion_min"]} min' if ESTAD.get("atencion_min") else st["attention"],
        "{edad_18_44}": f'{ESTAD["edad_18_44_pct"]} %' if ESTAD.get("edad_18_44_pct") else st.get("age_18_44", "84 %"),
        "{fuera_espana}": f'{ESTAD["fuera_espana_pct"]} %' if ESTAD.get("fuera_espana_pct") else st.get("outside_spain", "64 %"),
        "{fecha_estudio}": fecha_es(ESTAD["actualizado"]) if ESTAD.get("actualizado") else st["stats_date"],
        "{fuente_estudio}": ("Atención media (programas completos), edad y país: YouTube Studio, últimos 365 días a "
                             + fecha_es(ESTAD["actualizado"]) + ".") if ESTAD.get("actualizado") else st["study_source"],
    }
    for k, v in vals.items():
        text = text.replace(k, v)
    return text


def c_why(_=""):
    return '<ul class="b-why">' + "".join(
        f'<li><span class="b-why-num">{live_tokens(n)}</span><span>{live_tokens(t)}</span></li>' for n, t in PATROCINIO.get("why", [])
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
    return esc(live_tokens(PATROCINIO.get("note", "")))


def socials_in(group):
    """Redes de site.json de un grupo (redes/podcast/apoyo). Las que no tienen url no se muestran."""
    # Las de "apoyo" (Patreon, Substack) solo salen si su vía está en "activo" en content/apoyo.json
    return [s for s in SITE["socials"] if s.get("url") and (not group or s.get("group") == group)
            and (s.get("group") != "apoyo" or via_activa(s["name"].lower()))]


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


def c_vota(que):
    """Enlaces a la votación: solo salen si hay algún tema abierto en el panel."""
    if not PANEL.get("votacion", True):
        return ""
    if que == "pie":
        return '<a href="/vota/">Vota el próximo debate</a>'
    return ('<li class="support-card"><h3>Vota</h3><p>Elige <strong>de qué hablamos</strong> en el próximo programa.</p>'
            '<a class="support-cta" href="/vota/">Ir a la votación <span aria-hidden="true">→</span></a></li>')


COMPONENTES = {
    "vota": c_vota,
    "episodes_latest": c_episodes_latest, "episodes_top": c_episodes_top, "archive": c_archive,
    "stats": c_stats, "latest_id": c_latest_id, "latest_title": c_latest_title, "latest_poster": c_latest_poster,
    "latest_poster_img": c_latest_poster_img, "views_of": c_views_of,
    "team_cards": c_team_cards, "team_dialogs": c_team_dialogs, "team_full": c_team_full,
    "support": c_support, "newsletter": c_newsletter, "support_free": c_support_free, "why": c_why, "offers": c_offers,
    "offer_options": c_offer_options, "sponsors": c_sponsors, "sponsor_note": c_sponsor_note,
    "footer_socials": c_footer_socials, "footer_col": c_footer_col, "follow": c_follow, "same_as": c_same_as,
    "year": c_year, "today": c_today,
}

# ---------- páginas generadas (episodios, temas, invitados, agenda) ----------

PLAY_SVG = '<svg width="30" height="30" viewBox="0 0 24 24" fill="currentColor"><path d="M8 5v14l11-7z"/></svg>'
TS_RE = re.compile(r"(?<![\d:])((?:\d{1,2}:)?\d{1,2}:\d{2})(?![\d:])")
URL_RE = re.compile(r"https?://[^\s<>\"]+")


def to_seconds(stamp):
    total = 0
    for p in stamp.split(":"):
        total = total * 60 + int(p)
    return total


def rich_description(text):
    """Descripción de YouTube → HTML seguro: enlaces externos y marcas de tiempo que saltan al momento."""
    out = []
    for para in re.split(r"\n\s*\n", text.strip()):
        safe = esc(para)
        safe = URL_RE.sub(lambda m: f'<a href="{m.group(0)}" target="_blank" rel="nofollow noopener">{m.group(0)}</a>', safe)
        safe = TS_RE.sub(lambda m: f'<a class="ts" href="?t={to_seconds(m.group(1))}" data-seek="{to_seconds(m.group(1))}">{m.group(1)}</a>', safe)
        out.append("<p>" + safe.replace("\n", "<br>") + "</p>")
    return "".join(out)


def player_html(e):
    poster, play = poster_img(thumb_hd(e["id"])), f'<span class="player-play" aria-hidden="true">{PLAY_SVG}</span>'
    if e.get("sin_youtube"):
        return (f'<div class="player ep-player">{poster}</div>'
                '<p class="b-small player-note">Este programa ya no está en YouTube. Puedes escucharlo en las plataformas de abajo.</p>')
    if e.get("solo_youtube"):  # con restricción de edad o sin permiso de inserción: dentro de la web no se reproduce
        return (f'<div class="player ep-player"><a class="player-btn" href="{yt_url(e["id"])}" target="_blank" rel="noopener" '
                f'aria-label="Ver en YouTube: {esc(e["title"])}">{poster}{play}</a></div>'
                '<p class="b-small player-note">YouTube solo permite ver este vídeo en su propia web.</p>')
    return (f'<div class="player ep-player" id="reproductor" data-id="{esc(e["id"])}" data-title="{esc(e["title"])}">'
            f'<button type="button" class="player-btn" aria-label="Reproducir: {esc(e["title"])}">{poster}{play}</button></div>')


def ep_topics(e):
    return EP_TOPICS[e["id"]]


def ep_guests(e):
    return EP_GUESTS[e["id"]]


def tags_html(e):
    links = [f'<a class="chip chip-link" href="/temas/{t["id"]}/">{esc(t["name"])}</a>' for t in ep_topics(e)]
    links += [f'<a class="chip chip-link" href="/invitados/{g["slug"]}/">{esc(g["name"])}</a>' for g in ep_guests(e)]
    return f'<div class="chips ep-tags" aria-label="Temas e invitados">{"".join(links)}</div>' if links else ""


def related(e, n=3):
    score = {}
    for t in ep_topics(e):
        for o in TOPIC_EPS[t["id"]]:
            if o["id"] != e["id"] and o.get("kind") == "programa":
                score[o["id"]] = score.get(o["id"], 0) + 1
    picks = sorted(score, key=lambda i: (-score[i], -(BY_ID[i].get("views") or 0)))[:n]
    if len(picks) < n:
        picks += [x["id"] for x in sorted(EPISODIOS, key=lambda x: -(x.get("views") or 0))
                  if x.get("kind") == "programa" and x["id"] != e["id"] and x["id"] not in picks][: n - len(picks)]
    return [BY_ID[i] for i in picks]


def podcast_buttons(e):
    links = PODCAST.get(e["id"], {})
    names = (("spotify", "Escuchar en Spotify"), ("apple", "Escuchar en Apple Podcasts"))
    return "".join(f'\n      <a class="btn btn-line" href="{esc(links[k])}" target="_blank" rel="noopener">{label}</a>'
                   for k, label in names if links.get(k))


TR_ORIGEN = {"auto": "Generada automáticamente: puede contener errores, sobre todo en nombres propios.",
             "manual": "Subtítulos del canal.", "soma": "Transcripción del equipo de SOMA."}


def retired_page(e):
    """Página de un episodio retirado: sin título, texto ni imagen, para no seguir difundiendo lo que se ha quitado."""
    body = f"""<section class="wrap page-hero">
  <nav class="crumbs" aria-label="Estás en"><a href="/episodios/">Episodios</a></nav>
  <h1 class="page-title">Este episodio ya no está disponible</h1>
  <p class="lead b-narrow">Se ha retirado de la web de SOMA. Puedes ver el resto en el <a href="/episodios/">archivo de episodios</a>.</p>
</section>
<section class="wrap section-tight"><h2 class="b-sub topic-sub">Últimos programas</h2>{c_episodes_latest("3")}</section>"""
    return ep_url(e), {"title": "Episodio no disponible — SOMA", "robots": "noindex",
                       "description": "Este episodio se ha retirado de la web de SOMA."}, body, ""


def episode_page(e):
    vd = VIDEO_DATA.get(e["id"], {})
    is_prog = e.get("kind") == "programa"
    fmt = FORMAT_NAMES.get(e.get("format") or "", "Programa" if is_prog else "Fragmento")
    facts = [x for x in [fecha(e.get("published")), duracion(e.get("seconds")),
                         f'{compact(e.get("views"))} visualizaciones' if e.get("views") else ""] if x]
    desc = vd.get("description") or ""
    ct = clean_title(e["title"])
    guests = [g["name"] for g in ep_guests(e)]
    texto = clean_text(e.get("resumen") or desc)
    if len(texto) >= 70:
        meta_desc = cut(texto)
    else:  # sin descripción útil en YouTube: se escribe una con lo que sabemos
        dur_txt = f" ({duracion(e.get('seconds'))})" if e.get("seconds") else ""
        extra = (" Míralo entero, con capítulos y transcripción." if vd.get("transcript")
                 else " Un momento de SOMA, el programa de debates entre posturas opuestas.")
        meta_desc = cut(f"{ct}{'' if ct[-1:] in '.?!' else '.'} {fmt} de SOMA{' con ' + ' y '.join(guests) if guests else ''}"
                        f"{dur_txt}.{extra}", 160)

    chapters = vd.get("chapters") or []
    chap_html = ""
    if chapters:
        chap_html = ('<section class="ep-box" aria-labelledby="cap-h"><h2 class="ep-h" id="cap-h">Capítulos</h2><ol class="chapters">'
                     + "".join(f'<li><a class="ts" href="?t={s}" data-seek="{s}">{clock(s)}</a> <span>{esc(t)}</span></li>' for s, t in chapters)
                     + "</ol></section>")

    tr = vd.get("transcript") if is_prog else None
    tr_html = ""
    if tr:
        lines = "".join(f'<p><a class="ts" href="?t={s}" data-seek="{s}">{clock(s)}</a> {esc(t)}</p>' for s, t in tr)
        tr_html = f"""<section class="ep-box ep-transcript" id="transcripcion" aria-labelledby="tr-h">
  <h2 class="ep-h" id="tr-h">Transcripción</h2>
  <p class="b-small">{TR_ORIGEN.get(vd.get("transcript_source"), TR_ORIGEN["auto"])} Pulsa una marca de tiempo para ir a ese momento.</p>
  <div class="tr-tools" role="search">
    <label class="visually-hidden" for="tr-q">Buscar en la transcripción</label>
    <input id="tr-q" class="arch-q tr-q" type="search" placeholder="Busca una palabra en este episodio…" autocomplete="off">
    <p class="b-small" id="tr-count" aria-live="polite"></p>
  </div>
  <details class="tr-details" id="tr-details"><summary>Leer la transcripción completa</summary>
    <div class="tr-body" id="tr-body">{lines}</div>
  </details>
</section>"""

    lead = f'<p class="lead ep-lead">{esc(e["resumen"])}</p>' if e.get("resumen") else ""
    ver = "" if e.get("sin_youtube") else f'\n      <a class="btn btn-line" href="{yt_url(e["id"])}" target="_blank" rel="noopener">Ver en YouTube</a>'
    rel = "".join(ep_card(x) for x in related(e))
    desc_html = (f'<section class="ep-box ep-desc" aria-labelledby="desc-h"><h2 class="ep-h" id="desc-h">Sobre este episodio</h2>'
                 f'{rich_description(desc)}</section>') if desc else ""

    body = f"""<article class="wrap episode">
  <nav class="crumbs" aria-label="Estás en"><a href="/episodios/">Episodios</a><span aria-hidden="true">›</span><span>{esc(fmt)}</span></nav>
  <header class="ep-head">
    <h1 class="ep-title">{esc(e['title'])}</h1>
    <p class="ep-facts">{' · '.join(facts)}</p>
    {lead}
  </header>
  <div class="ep-layout">
    <div class="ep-main">
      {player_html(e)}
      <p class="ep-actions"><button type="button" class="btn btn-gold" id="share-ep" data-share-title="{esc(e['title'])}">Compartir</button>{ver}{podcast_buttons(e)}
      <a class="btn btn-line" href="/participa/">Quiero participar</a></p>
      {tags_html(e)}
      {desc_html}
      {tr_html}
    </div>
    <aside class="ep-side">
      {chap_html}
      <section class="ep-box" aria-labelledby="rel-h"><h2 class="ep-h" id="rel-h">Sigue viendo</h2><div class="ep-related">{rel}</div></section>
    </aside>
  </div>
</article>"""

    ld = {
        "@context": "https://schema.org", "@type": "VideoObject", "name": ct,
        "description": (texto if len(texto) >= 70 else meta_desc)[:4900],
        "thumbnailUrl": [BASE_URL + thumb_hd(e["id"])],
        "uploadDate": e.get("published_at") or e.get("published"), "duration": iso_duration(e.get("seconds")),
        "embedUrl": f"https://www.youtube-nocookie.com/embed/{e['id']}", "url": BASE_URL + ep_url(e),
        "publisher": {"@type": "Organization", "name": "SOMA", "logo": {"@type": "ImageObject", "url": BASE_URL + "/img/emblem.png"}},
        "inLanguage": "es",
        "keywords": ", ".join([t["name"] for t in ep_topics(e)] + guests) or None,
        "actor": [{"@type": "Person", "name": n} for n in guests] or None,
    }
    if e.get("views"):
        ld["interactionStatistic"] = {"@type": "InteractionCounter", "interactionType": {"@type": "WatchAction"}, "userInteractionCount": e["views"]}
    if chapters:
        ends = [s for s, _ in chapters[1:]] + [e.get("seconds") or chapters[-1][0] + 60]
        ld["hasPart"] = [{"@type": "Clip", "name": t, "startOffset": s, "endOffset": end,
                          "url": f"{BASE_URL}{ep_url(e)}?t={s}"} for (s, t), end in zip(chapters, ends)]
    ld = {k: v for k, v in ld.items() if v is not None}
    video = None if e.get("sin_youtube") else ld
    head = (ld_script(ld) if video else "") + ld_script(crumbs_ld(("Episodios", "/episodios/"), (ct, ep_url(e))))
    meta = {"title": f"{ct} — SOMA" if len(ct) <= 58 else ct, "description": meta_desc, "lastmod": e.get("published"),
            "priority": "0.7" if is_prog else "0.4", "og_type": "video.other", "video": video}
    if (ROOT / "img" / "ep-hd" / f"{e['id']}.jpg").exists():
        meta["image"], meta["image_w"], meta["image_h"] = f"/img/ep-hd/{e['id']}.jpg", "1280", "720"
    elif (ROOT / "img" / "ep" / f"{e['id']}.jpg").exists():
        meta["image"], meta["image_w"], meta["image_h"] = f"/img/ep/{e['id']}.jpg", "320", "180"
    return ep_url(e), meta, body, head


def partial(name):
    """Inserta un parcial ya procesado (para páginas generadas, cuyo texto no pasa por el motor de plantillas)."""
    return render((SRC / "partials" / f"{name}.html").read_text(encoding="utf-8"), {"site": SITE, "base_url": BASE_URL})


def list_page_cards(eps):
    return '<div class="b-eps grid-eps">' + "".join(ep_card(x, show_date=True) for x in eps) + "</div>"


def topic_pages():
    pages, cards = [], []
    for t in sorted(TEMAS, key=lambda t: -len([x for x in TOPIC_EPS[t["id"]] if x.get("kind") == "programa"])):
        eps = TOPIC_EPS[t["id"]]
        progs = [x for x in eps if x.get("kind") == "programa"]
        if not progs:
            continue
        n = len(progs)
        cards.append(f'<li><a class="topic-card" href="/temas/{t["id"]}/"><span class="topic-name">{esc(t["name"])}</span>'
                     f'<span class="b-small">{n} {"programa" if n == 1 else "programas"}</span></a></li>')
        q = t.get("search") or t["keywords"][0]
        clips = [x for x in eps if x.get("kind") != "programa"]
        clips_html = (f'<h2 class="b-sub topic-sub">Fragmentos</h2>{list_page_cards(clips)}' if clips else "")
        body = f"""<section class="wrap page-hero">
  <nav class="crumbs" aria-label="Estás en"><a href="/temas/">Temas</a><span aria-hidden="true">›</span><span>{esc(t['name'])}</span></nav>
  <h1 class="page-title">{esc(t['name'])}</h1>
  <p class="lead b-narrow">{esc(t.get('intro', ''))}</p>
  <p><a class="btn btn-line" href="/episodios/?q={esc(q)}&amp;dicho=1">Buscar «{esc(q)}» en todo lo que se ha dicho</a></p>
</section>
<section class="wrap section-tight">
  <h2 class="b-sub topic-sub">Programas</h2>{list_page_cards(sorted(progs, key=lambda x: -(x.get('views') or 0)))}
  {clips_html}
</section>"""
        pages.append((f"/temas/{t['id']}/", {"title": f"Debates sobre {t['name'].lower()} — SOMA", "lastmod": last_date(progs + clips),
                                              "description": t.get("intro") or f"Todos los debates de SOMA sobre {t['name'].lower()}."}, body,
                       ld_script(crumbs_ld(("Temas", "/temas/"), (t["name"], f"/temas/{t['id']}/")))))
    body = f"""<section class="wrap page-hero">
  <p class="b-label">Explora</p>
  <h1 class="page-title">Temas</h1>
  <p class="lead b-narrow">Los debates de SOMA agrupados por tema. ¿Buscas algo concreto? En el <a href="/episodios/">archivo</a> puedes buscar cualquier palabra dentro de lo que se ha dicho en los programas.</p>
</section>
<section class="wrap section-tight"><ul class="topic-grid">{''.join(cards)}</ul></section>
{c_newsletter()}"""
    pages.append(("/temas/", {"title": "Temas — SOMA", "description": "Debates de SOMA por temas: política, economía, relaciones, feminismo, religión y más.", "priority": "0.8"}, body, ""))
    return pages


def guest_pages():
    pages, cards = [], []
    for g in sorted(INVITADOS, key=lambda g: norm(g["name"])):
        eps = GUEST_EPS[g["slug"]]
        if not eps:
            continue
        cards.append(f'<li><a class="topic-card" href="/invitados/{g["slug"]}/"><span class="topic-name">{esc(g["name"])}</span>'
                     f'<span class="b-small">{esc(g.get("role", ""))}</span></a></li>')
        links = "".join(f'<a class="social" href="{esc(u)}" target="_blank" rel="noopener">{esc(n)}</a>' for n, u in g.get("links", []))
        body = f"""<section class="wrap page-hero">
  <nav class="crumbs" aria-label="Estás en"><a href="/invitados/">Invitados</a><span aria-hidden="true">›</span><span>{esc(g['name'])}</span></nav>
  <h1 class="page-title">{esc(g['name'])}</h1>
  {f'<p class="lead b-narrow">{esc(g["role"])}</p>' if g.get('role') else ''}
  {f'<div class="socials">{links}</div>' if links else ''}
</section>
<section class="wrap section-tight">{list_page_cards(eps)}</section>"""
        person = {"@context": "https://schema.org", "@type": "ProfilePage", "url": f"{BASE_URL}/invitados/{g['slug']}/",
                  "mainEntity": {"@type": "Person", "name": g["name"], "jobTitle": g.get("role") or None,
                                 "sameAs": [u for _, u in g.get("links", [])] or None}}
        person["mainEntity"] = {k: v for k, v in person["mainEntity"].items() if v}
        titulos = ", ".join(f"«{cut(clean_title(x['title']), 60)}»" for x in eps[:2])
        pages.append((f"/invitados/{g['slug']}/", {"title": f"{g['name']} en SOMA: debates y entrevistas", "lastmod": last_date(eps),
                                                    "description": cut(f"{g['name']}{', ' + g['role'].lower() if g.get('role') else ''}, en SOMA: {titulos}. "
                                                                       "Vídeos completos, capítulos y transcripción.", 160)}, body,
                       person and ld_script(person) + ld_script(crumbs_ld(("Invitados", "/invitados/"), (g["name"], f"/invitados/{g['slug']}/")))))
    body = f"""<section class="wrap page-hero">
  <p class="b-label">Han pasado por la mesa</p>
  <h1 class="page-title">Invitados</h1>
  <p class="lead b-narrow">Quienes se han sentado a defender su postura en SOMA. ¿Quieres ser el siguiente? <a href="/participa/">Apúntate</a>.</p>
</section>
<section class="wrap section-tight"><ul class="topic-grid">{''.join(cards)}</ul></section>"""
    pages.append(("/invitados/", {"title": "Invitados — SOMA", "priority": "0.7", "lastmod": last_date(EPISODIOS),
                                  "description": cut("Economistas, científicos, periodistas y políticos que han debatido en SOMA: "
                                                     + ", ".join(g["name"] for g in INVITADOS[:5]) + " y más.", 160)}, body, ""))
    return pages


AGENDA_TYPES = {"grabacion": "Grabación con público", "directo": "Directo", "estreno": "Estreno", "evento": "Evento"}


def event_slug(ev):
    return _slugify(ev["inicio"][:10] + "-" + ev["titulo"], 60)


def upcoming_events():
    now = dt.datetime.now()
    out = []
    for ev in AGENDA + AGENDA_REMOTA:
        start = dt.datetime.fromisoformat(ev["inicio"])
        if start + dt.timedelta(hours=ev.get("horas", 2)) >= now:
            out.append((start, ev))
    return sorted(out, key=lambda x: x[0])


def ics(ev, start):
    end = start + dt.timedelta(hours=ev.get("horas", 2))
    f = "%Y%m%dT%H%M%S"
    uid = hashlib.sha1((ev["titulo"] + ev["inicio"]).encode()).hexdigest()[:16] + "@somaprograma.com"

    def txt(s):
        return s.replace("\\", "\\\\").replace(",", "\\,").replace(";", "\\;").replace("\n", "\\n")
    return "\r\n".join([
        "BEGIN:VCALENDAR", "VERSION:2.0", "PRODID:-//SOMA//Agenda//ES", "CALSCALE:GREGORIAN", "BEGIN:VEVENT",
        f"UID:{uid}", f"DTSTAMP:{dt.datetime.now(dt.timezone.utc).strftime(f)}Z",
        f"DTSTART;TZID=Europe/Madrid:{start.strftime(f)}", f"DTEND;TZID=Europe/Madrid:{end.strftime(f)}",
        f"SUMMARY:{txt('SOMA · ' + ev['titulo'])}", f"DESCRIPTION:{txt(ev.get('descripcion', ''))}",
        f"LOCATION:{txt(ev.get('lugar', ''))}", f"URL:{ev.get('url') or BASE_URL + '/agenda/'}",
        "END:VEVENT", "END:VCALENDAR", ""])


def c_agenda(_=""):
    evs = upcoming_events()
    if not evs:
        return ('<div class="agenda-empty"><p class="lead">Ahora mismo no hay fechas anunciadas.</p>'
                '<p class="b-small">' + ("Suscríbete a la newsletter y te avisaremos" if via_activa("substack") else "Síguenos en redes y te avisaremos")
                + ' de las próximas grabaciones con público, directos y estrenos.</p></div>')
    items = []
    for start, ev in evs:
        kind = AGENDA_TYPES.get(ev.get("tipo", ""), "")
        when = f"{start.day} de {MONTHS[start.month - 1]} de {start.year} · {start:%H:%M} h"
        link = (f'<a class="btn btn-gold" href="{esc(ev["url"])}" target="_blank" rel="noopener">{esc(ev.get("cta", "Más información"))}</a>'
                if ev.get("url") else "")
        place = " · " + esc(ev["lugar"]) if ev.get("lugar") else ""
        descr = f'<p>{esc(ev["descripcion"])}</p>' if ev.get("descripcion") else ""
        items.append(f"""<li class="agenda-item">
  <time class="agenda-date" datetime="{esc(ev['inicio'])}"><span class="agenda-day">{start.day}</span><span class="agenda-month">{MONTHS[start.month - 1][:3]}</span></time>
  <div class="agenda-body"><p class="ep-meta">{esc(kind)}</p><h2 class="agenda-title">{esc(ev['titulo'])}</h2>
  <p class="b-small">{when}{place}</p>{descr}
  <p class="ep-actions">{link}<a class="btn btn-line" href="/agenda/{event_slug(ev)}.ics" download>Añadir a mi calendario</a></p></div>
</li>""")
    return '<ul class="agenda-list">' + "".join(items) + "</ul>"


def c_topics_strip(n="8"):
    tops = sorted((t for t in TEMAS if TOPIC_EPS[t["id"]]), key=lambda t: -len(TOPIC_EPS[t["id"]]))[: int(n)]
    return '<div class="chips">' + "".join(f'<a class="chip chip-link" href="/temas/{t["id"]}/">{esc(t["name"])}</a>' for t in tops) + \
        '<a class="chip chip-link" href="/temas/">Todos los temas →</a></div>'


def c_dossier_top(n="5"):
    eps = sorted((e for e in EPISODIOS if e.get("kind") == "programa"), key=lambda e: -(e.get("views") or 0))[: int(n)]
    return '<ol class="dossier-top">' + "".join(
        f'<li><span>{esc(e["title"])}</span><strong>{compact(e.get("views"))}</strong></li>' for e in eps) + "</ol>"


def c_counts(what):
    progs = [e for e in EPISODIOS if e.get("kind") == "programa"]
    return {"programas": str(len(progs)), "videos": str(len(EPISODIOS)),
            "horas": str(round(sum(e.get("seconds") or 0 for e in progs) / 3600)),
            "invitados": str(sum(1 for g in INVITADOS if GUEST_EPS[g["slug"]])),
            "transcritos": str(sum(1 for e in progs if VIDEO_DATA.get(e["id"], {}).get("transcript")))}.get(what.strip(), "")


def last_date(eps):
    return max((e.get("published") or "" for e in eps), default="") or None


INDEXNOW_KEY = (ROOT / "indexnow.key").read_text(encoding="utf-8").strip() if (ROOT / "indexnow.key").exists() else ""


def c_site_ld(_=""):
    """Datos de SOMA para Google y las IA: organización, fundadores y sitio web."""
    team = load("content/equipo.json", [])
    org = {"@type": "Organization", "@id": BASE_URL + "/#org", "name": "SOMA", "alternateName": ["SOMA programa", "Programa SOMA"],
           "url": BASE_URL + "/", "logo": BASE_URL + "/img/emblem.png", "email": SITE["email"], "foundingDate": SITE["founded"],
           "description": "Programa de debate en YouTube y pódcast en español que enfrenta posturas opuestas sin filtros, "
                          "en formatos como 1 contra 5, cara a cara y entrevistas.",
           "founder": [{"@type": "Person", "name": m["name"], "jobTitle": m.get("role"),
                        "sameAs": [u for _, u in m.get("socials", [])]} for m in team],
           "sameAs": [s["url"] for s in socials_in("")],
           "knowsAbout": [t["name"] for t in TEMAS]}
    web = {"@type": "WebSite", "@id": BASE_URL + "/#web", "name": "SOMA", "url": BASE_URL + "/", "inLanguage": "es",
           "publisher": {"@id": BASE_URL + "/#org"}}
    return json.dumps({"@context": "https://schema.org", "@graph": [org, web]}, ensure_ascii=False).replace("</", "<\\/")


COMPONENTES["site_ld"] = c_site_ld


def llms_txt():
    """Resumen de la web para asistentes de IA (formato llms.txt)."""
    progs = [e for e in EPISODIOS if e.get("kind") == "programa"]
    team = load("content/equipo.json", [])
    out = [f"# SOMA", "", "> SOMA es un programa de debate en español (YouTube y pódcast) creado en julio de 2025. Enfrenta posturas opuestas "
           "sin filtros: su formato principal, «1 contra 5», sienta a un invitado frente a cinco personas que piensan lo contrario.",
           "", "Datos clave:",
           f"- Fundadores y conductores: " + "; ".join(f"{m['name']} ({m['role'].lower()})" for m in team),
           f"- Formatos: 1 contra 5, cara a cara, entrevistas y especiales",
           f"- {len(progs)} programas completos publicados; el último, el {fecha_es(last_date(progs) or '')}",
           f"- Canal de YouTube: https://www.youtube.com/@{SITE['youtube_handle']}",
           f"- Contacto: {SITE['email']}",
           "- Cada página de episodio incluye capítulos y la transcripción completa de lo que se dijo.",
           "", "## Secciones",
           f"- [Todos los episodios]({BASE_URL}/episodios/): archivo con buscador dentro de las transcripciones",
           f"- [Temas]({BASE_URL}/temas/): debates agrupados por tema",
           f"- [Invitados]({BASE_URL}/invitados/): quién ha pasado por SOMA",
           f"- [Quiénes somos]({BASE_URL}/equipo/)",
           f"- [Prensa]({BASE_URL}/prensa/): descripción, cifras y preguntas frecuentes",
           f"- [Participa]({BASE_URL}/participa/): cómo ser invitado o proponer un tema",
           f"- [Patrocinio]({BASE_URL}/patrocinio/)",
           "", "## Programas completos"]
    for e in sorted(progs, key=lambda x: x.get("published") or "", reverse=True):
        who = ", ".join(g["name"] for g in ep_guests(e))
        about = ", ".join(t["name"] for t in ep_topics(e))
        bits = [x for x in [e.get("published"), FORMAT_NAMES.get(e.get("format") or ""), who and f"con {who}", about and f"temas: {about}"] if x]
        out.append(f"- [{clean_title(e['title'])}]({BASE_URL}{ep_url(e)}): {'; '.join(bits)}")
    out += ["", "## Temas"] + [f"- [{t['name']}]({BASE_URL}/temas/{t['id']}/)" for t in TEMAS]
    return "\n".join(x for x in out if x != "> ") + "\n"


def sin_acentos(text):
    """Igual que norm() en app.js: minúsculas y sin tildes. Las dos tienen que dar lo mismo para que el buscador encuentre."""
    import unicodedata
    return "".join(c for c in unicodedata.normalize("NFD", text.lower()) if not "̀" <= c <= "ͯ")


def write_search(dest):
    """Buscador en lo dicho en los programas, en trozos pequeños para que siga siendo rápido con cientos de episodios:
      episodios.json   lista de programas; su posición es el número que usan los índices
      i-<xx>.json      palabras que empiezan por esas dos letras → [programa, veces, programa, veces, …]
      t-<id>.json      frases de un programa [[segundo, texto], …]; solo se descarga para enseñar sus momentos"""
    dest.mkdir(parents=True, exist_ok=True)
    eps = [e for e in EPISODIOS if e.get("kind") == "programa" and VIDEO_DATA.get(e["id"], {}).get("transcript")]
    index = {}

    def dump(name, data):
        (dest / name).write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")

    for i, e in enumerate(eps):
        tr, count = VIDEO_DATA[e["id"]]["transcript"], {}
        for _, text in tr:
            for w in re.findall(r"[a-z0-9]{2,}", sin_acentos(text)):
                count[w] = count.get(w, 0) + 1
        for w, n in count.items():
            index.setdefault(w[:2], {}).setdefault(w, []).extend((i, n))
        dump(f"t-{e['id']}.json", tr)
    for prefix, words in index.items():
        dump(f"i-{prefix}.json", words)
    dump("episodios.json", [{"id": e["id"], "u": ep_url(e), "t": e["title"], "d": e.get("published") or ""} for e in eps])
    return len(eps)


def c_dossier_offers(_=""):
    return '<ul class="dossier-offers">' + "".join(
        f'<li><strong>{esc(o["name"])}</strong><span>{esc(o["line"])}</span></li>' for o in PATROCINIO.get("offers", [])) + "</ul>"


COMPONENTES.update({"dossier_offers": c_dossier_offers, "agenda": c_agenda, "topics_strip": c_topics_strip, "dossier_top": c_dossier_top, "counts": c_counts})


def generated_pages():
    return [episode_page(e) for e in EPISODIOS] + [retired_page(e) for e in RETIRADOS] + topic_pages() + guest_pages()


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
        if item["href"] == current:
            cur = ' aria-current="page"'
        elif item["href"] != "/" and current.startswith(item["href"]):
            cur = ' aria-current="true"'
        else:
            cur = ""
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


def video_xml(ld):
    """Vídeo de la página para el sitemap. El reproductor se carga al pulsar (sin avisar antes a Google), así que hay que
    decirle al buscador qué vídeo hay: se rellena con los mismos datos que el VideoObject."""
    if not ld:
        return ""
    secs = sum(int(n or 0) * k for n, k in zip(re.match(r"PT(?:(\d+)H)?(\d+)M(\d+)S", ld["duration"]).groups(), (3600, 60, 1)))
    tags = [("thumbnail_loc", ld["thumbnailUrl"][0]), ("title", ld["name"]), ("description", cut(ld["description"], 2000)),
            ("player_loc", ld["embedUrl"]), ("duration", secs), ("publication_date", ld.get("uploadDate")),
            ("view_count", ld.get("interactionStatistic", {}).get("userInteractionCount"))]
    return "<video:video>" + "".join(f"<video:{k}>{esc(str(v))}</video:{k}>" for k, v in tags if v) + "</video:video>"


def ignorar_retirados(carpeta, nombres):
    """Las miniaturas de los episodios retirados tampoco se publican."""
    fuera = {e["id"] for e in RETIRADOS}
    return {n for n in nombres if Path(n).stem in fuera}


def build():
    if OUT.exists():
        shutil.rmtree(OUT)
    OUT.mkdir()
    for item in STATIC:
        src = ROOT / item
        if src.is_dir():
            shutil.copytree(src, OUT / item, ignore=ignorar_retirados)
        elif src.exists():
            shutil.copy2(src, OUT / item)

    layout = (SRC / "layout.html").read_text(encoding="utf-8")
    versions = {"styles": asset_version("styles.css"), "b": asset_version("b.css"), "site": asset_version("site.css"),
                "app": asset_version("app.js"), "admin": asset_version("admin.js"), "fonts": asset_version("fonts/fonts.css")}
    pages = []

    def emit(url, meta, body, head_extra="", raw=False):
        ctx = {
            "site": SITE, "page": meta, "base_url": BASE_URL, "url": url,
            "canonical": BASE_URL + url, "csp": csp(), "v": versions,
            "robots": meta.get("robots", "index, follow"),
            "og_image": BASE_URL + meta.get("image", "/img/og.jpg"), "og_type": meta.get("og_type", "website"),
            "og_w": meta.get("image_w", "1200"), "og_h": meta.get("image_h", "630"),
            "nav": nav_html(url), "body_class": meta.get("body_class", "b"), "head_extra": head_extra,
            "title": esc(meta.get("title", SITE["name"]), quote=True) if raw else meta.get("title", SITE["name"]),
            "description": esc(meta.get("description", SITE["tagline"]), quote=True) if raw else meta.get("description", SITE["tagline"]),
        }
        # Las páginas generadas (raw) no pasan por el motor: su texto viene de YouTube y podría contener {{ }} o {% %}
        ctx["content"] = body if raw else render(body, ctx)
        page_html = render(layout, ctx)
        dest = OUT / ("404.html" if url == "/404.html" else url.lstrip("/") + "index.html")
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_text(page_html, encoding="utf-8")
        if url != "/404.html" and "noindex" not in ctx["robots"]:
            lastmod = meta.get("lastmod") or (last_date(EPISODIOS) if url in ("/", "/episodios/") else None)
            pages.append((url, meta.get("priority", "0.6"), lastmod, meta.get("video")))

    for path in sorted((SRC / "pages").glob("*.html")):
        meta, body = parse_page(path)
        slug = path.stem
        url = "/" if slug == "index" else ("/404.html" if slug == "404" else f"/{slug}/")
        # "script: admin.js" en la cabecera de la página carga un JS propio (p. ej. el panel)
        head = ""
        if meta.get("script"):
            name = meta["script"].strip()
            head = f'<script src="/{name}?v={asset_version(name)}" defer></script>'
        emit(url, meta, body, head)
    for url, meta, body, head in generated_pages():
        emit(url, meta, body, head, raw=True)

    # Calendario (.ics) de cada fecha de la agenda
    for start, ev in upcoming_events():
        (OUT / "agenda").mkdir(exist_ok=True)
        (OUT / "agenda" / f"{event_slug(ev)}.ics").write_text(ics(ev, start), encoding="utf-8", newline="")

    write_posters_md()

    n_buscador = write_search(OUT / "data" / "buscador")
    # Lista de vídeos para el panel. La carpeta data/ no se publica entera: incluye lo retirado y lo que está en revisión.
    (OUT / "data" / "episodios.json").write_text(json.dumps(
        [{k: e.get(k) for k in ("id", "title", "slug", "published", "kind")} | {"transcrito": bool(VIDEO_DATA.get(e["id"], {}).get("transcript"))}
         for e in EPISODIOS], ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    # Estado de la web para la pestaña Salud del panel y para scripts/vigilar.py
    progs = [e for e in EPISODIOS if e.get("kind") == "programa"]
    (OUT / "data" / "estado.json").write_text(json.dumps({
        "generada": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"), "version": os.environ.get("GITHUB_SHA", "local")[:7],
        "youtube": YT_LIVE.get("updated"), "videos": len(EPISODIOS), "programas": len(progs),
        "sin_transcripcion": [e["id"] for e in progs if e["transcripcion"] and not VIDEO_DATA.get(e["id"], {}).get("transcript")],
        "vigilancia": {k: v for k, v in load("data/vigilancia.json", {}).items() if not k.startswith("avisa")}}, ensure_ascii=False), encoding="utf-8")

    # lastmod solo donde sabemos de verdad cuándo cambió (fecha del episodio más reciente de la página)
    urls = "".join(f"  <url><loc>{BASE_URL}{u}</loc>{f'<lastmod>{m}</lastmod>' if m else ''}<priority>{p}</priority>{video_xml(v)}</url>\n"
                   for u, p, m, v in pages)
    (OUT / "sitemap.xml").write_text('<?xml version="1.0" encoding="UTF-8"?>\n<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9" '
                                     f'xmlns:video="http://www.google.com/schemas/sitemap-video/1.1">\n{urls}</urlset>\n', encoding="utf-8")
    (OUT / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {BASE_URL}/sitemap.xml\n", encoding="utf-8")
    expires = (dt.datetime.now(dt.timezone.utc) + dt.timedelta(days=365)).strftime("%Y-%m-%dT00:00:00Z")
    (OUT / ".well-known").mkdir()
    (OUT / ".well-known" / "security.txt").write_text(
        f"Contact: mailto:{SITE['email']}\nExpires: {expires}\nPreferred-Languages: es, en\n"
        f"Canonical: {BASE_URL}/.well-known/security.txt\nPolicy: {BASE_URL}/privacidad/#seguridad\n", encoding="utf-8")
    (OUT / ".nojekyll").write_text("", encoding="utf-8")
    (OUT / "llms.txt").write_text(llms_txt(), encoding="utf-8")
    if INDEXNOW_KEY:
        (OUT / f"{INDEXNOW_KEY}.txt").write_text(INDEXNOW_KEY, encoding="utf-8")
    print(f"Web generada en {OUT} · {len(pages)} páginas indexables · {len(EPISODIOS)} vídeos · "
          f"{n_buscador} programas en el buscador · {len(RETIRADOS)} retirados · {BASE_URL}")


if __name__ == "__main__":
    build()
