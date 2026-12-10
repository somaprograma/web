#!/usr/bin/env python3
"""SOMA: actualiza los datos de YouTube que usa la web.

Genera:
  data/episodios.json  lista de vídeos largos (sin shorts), del más nuevo al más antiguo
  data/youtube.json    cifras del canal y último debate (lo lee app.js en el navegador)
  img/ep/<id>.jpg      miniaturas descargadas, para no cargar imágenes de Google en la web

Modos:
  - Con YOUTUBE_API_KEY: archivo completo y cifras exactas (API oficial de YouTube).
  - Sin clave: lee la pestaña pública de vídeos (los ~30 últimos) y conserva los anteriores.

Uso: python scripts/youtube.py
Solo usa la librería estándar de Python.
"""
import datetime as dt
import json
import os
import re
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
DATA = ROOT / "data"
THUMBS = ROOT / "img" / "ep"
KEY = os.environ.get("YOUTUBE_API_KEY", "").strip()
HANDLE = os.environ.get("YOUTUBE_HANDLE", SITE["youtube_handle"])
MIN_SECONDS = 181  # los shorts duran 3 minutos como máximo
LONG_SECONDS = 40 * 60  # a partir de aquí se considera programa completo
UA = {"User-Agent": "Mozilla/5.0 (SOMA web updater)", "Accept-Language": "es-ES", "Cookie": "CONSENT=YES+1"}
NOW = dt.datetime.now(dt.timezone.utc)


def get(url, headers=None, timeout=30):
    req = urllib.request.Request(url, headers=headers or UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return r.read()


def iso_seconds(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    if not m:
        return 0
    d, h, mi, s = (int(x or 0) for x in m.groups())
    return d * 86400 + h * 3600 + mi * 60 + s


def clock_seconds(text):
    parts = [int(p) for p in text.split(":") if p.isdigit()]
    total = 0
    for p in parts:
        total = total * 60 + p
    return total


def classify(title, seconds):
    """Devuelve (tipo, formato). tipo: programa | fragmento. formato: 1v5 | 1v1 | entrevista | especial | ''."""
    t = title.lower()
    kind = "programa" if seconds >= LONG_SECONDS else "fragmento"
    if re.search(r"\b1\s+[^|:]{1,60}?\b(?:vs\.?|contra)\s+5\b", t):
        fmt = "1v5"
    elif re.search(r"\b(?:1|un|una)\s+[^|:]{1,60}?\b(?:vs\.?|contra)\s+(?:1|un|una)\b", t):
        fmt = "1v1"
    elif re.match(r"\s*[#★]\s*\d+", t):
        fmt = "entrevista"
    else:
        fmt = "especial" if kind == "programa" else ""
    return kind, fmt


def relative_to_date(text):
    """'hace 3 d' / 'hace 2 sem.' / 'hace 1 m' / 'hace 1 a' -> fecha aproximada."""
    m = re.search(r"(\d+)\s*(min|h|d|sem|m|a)", text or "")
    if not m:
        return None
    n, u = int(m.group(1)), m.group(2)
    days = {"min": 0, "h": 0, "d": n, "sem": 7 * n, "m": 30 * n, "a": 365 * n}[u]
    return (NOW - dt.timedelta(days=days)).date().isoformat()


def compact_to_int(text):
    """'3,6 K' -> 3600, '1,2 M' -> 1200000, '911' -> 911."""
    m = re.search(r"([\d.,]+)\s*([KM])?", (text or "").replace("\xa0", " "))
    if not m:
        return None
    num = float(m.group(1).replace(".", "").replace(",", "."))
    return int(num * {"K": 1e3, "M": 1e6}.get(m.group(2), 1))


# ---------- Modo API ----------
def api(path, **params):
    params["key"] = KEY
    url = "https://www.googleapis.com/youtube/v3/" + path + "?" + urllib.parse.urlencode(params)
    return json.loads(get(url, headers={"User-Agent": UA["User-Agent"]}))


def from_api():
    ch = api("channels", part="statistics,contentDetails", forHandle=HANDLE)["items"][0]
    st = ch["statistics"]
    uploads = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    ids, token = [], None
    while True:
        params = {"part": "contentDetails", "playlistId": uploads, "maxResults": 50}
        if token:
            params["pageToken"] = token
        page = api("playlistItems", **params)
        ids += [i["contentDetails"]["videoId"] for i in page["items"]]
        token = page.get("nextPageToken")
        if not token:
            break
    eps = []
    for i in range(0, len(ids), 50):
        res = api("videos", part="snippet,contentDetails,statistics", id=",".join(ids[i:i + 50]))
        for v in res["items"]:
            secs = iso_seconds(v["contentDetails"]["duration"])
            if secs < MIN_SECONDS or v["snippet"].get("liveBroadcastContent") != "none":
                continue
            kind, fmt = classify(v["snippet"]["title"], secs)
            eps.append({
                "id": v["id"], "title": v["snippet"]["title"].strip(),
                "published": v["snippet"]["publishedAt"][:10], "seconds": secs,
                "views": int(v["statistics"].get("viewCount", 0)), "kind": kind, "format": fmt,
            })
    channel = {
        "subscribers": None if st.get("hiddenSubscriberCount") else int(st["subscriberCount"]),
        "views": int(st["viewCount"]), "videos": int(st["videoCount"]),
    }
    return eps, channel, True


# ---------- Modo sin clave ----------
def from_public_page(previous):
    html = get(f"https://www.youtube.com/@{HANDLE}/videos").decode("utf-8", "ignore")
    m = re.search(r"var ytInitialData = (\{.*?\});</script>", html, re.S)
    if not m:
        raise RuntimeError("No se encuentra ytInitialData (¿página de consentimiento?)")
    data = json.loads(m.group(1))
    found = []

    def walk(o):
        if isinstance(o, dict):
            if "lockupViewModel" in o:
                found.append(o["lockupViewModel"])
                return
            for v in o.values():
                walk(v)
        elif isinstance(o, list):
            for v in o:
                walk(v)

    walk(data)
    prev = {e["id"]: e for e in previous}
    eps = []
    for lv in found:
        vid = lv.get("contentId")
        meta = lv.get("metadata", {}).get("lockupMetadataViewModel", {})
        title = (meta.get("title") or {}).get("content", "").strip()
        rows = meta.get("metadata", {}).get("contentMetadataViewModel", {}).get("metadataRows", [])
        parts = [p.get("text", {}).get("content", "") for r in rows for p in r.get("metadataParts", [])]
        dur = re.search(r'"thumbnailBadgeViewModel":\s*\{"text":\s*"([\d:]+)"', json.dumps(lv))
        if not vid or not title or not dur:
            continue
        secs = clock_seconds(dur.group(1))
        if secs < MIN_SECONDS:
            continue
        rel = next((p for p in parts if p.startswith("hace")), "")
        views_txt = next((p for p in reversed(parts) if re.match(r"^[\d.,]+(\s|\xa0)?[KM]?$", p.strip())), "")
        old = prev.get(vid, {})
        kind, fmt = classify(title, secs)
        eps.append({
            "id": vid, "title": title,
            "published": old.get("published") if old.get("published") and not old.get("approx") else relative_to_date(rel),
            "approx": not (old.get("published") and not old.get("approx")),
            "seconds": secs, "views": compact_to_int(views_txt) or old.get("views", 0),
            "kind": kind, "format": fmt,
        })
    # Conserva los episodios antiguos que ya no salen en la página
    seen = {e["id"] for e in eps}
    eps += [e for e in previous if e["id"] not in seen]
    return eps, None, False


def slugify(text, max_len=80):
    """'1 COMUNISTA vs 5 LIBERALES | Eduardo Garzón' -> '1-comunista-vs-5-liberales-eduardo-garzon'."""
    import unicodedata
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    if len(t) > max_len:
        t = t[:max_len].rsplit("-", 1)[0]
    return t or "episodio"


def assign_slugs(eps, previous=()):
    """Cada vídeo conserva su dirección (/episodios/<slug>/) aunque cambie el título en YouTube."""
    old = {e["id"]: e.get("slug") for e in previous if e.get("slug")}
    used = set()
    for e in sorted(eps, key=lambda e: (e.get("published") or "9999", e["id"])):
        slug = e.get("slug") or old.get(e["id"])
        if not slug or slug in used:
            base = slugify(e["title"])
            slug, n = base, 2
            while slug in used:
                slug, n = f"{base}-{n}", n + 1
        e["slug"] = slug
        used.add(slug)
    return eps


def download_thumbs(eps):
    THUMBS.mkdir(parents=True, exist_ok=True)
    # Versión grande (1280×720) de los programas, para la imagen al compartir en redes y WhatsApp
    hd = THUMBS.parent / "ep-hd"
    hd.mkdir(parents=True, exist_ok=True)
    for e in eps:
        path = hd / f"{e['id']}.jpg"
        if e.get("kind") != "programa" or path.exists():
            continue
        for size in ("maxresdefault", "sddefault", "hqdefault"):
            try:
                data = get(f"https://i.ytimg.com/vi/{e['id']}/{size}.jpg")
                if len(data) > 5000:  # YouTube devuelve una imagen gris diminuta si no existe ese tamaño
                    path.write_bytes(data)
                    break
            except Exception:  # noqa: BLE001
                continue
    for e in eps:
        path = THUMBS / f"{e['id']}.jpg"
        if path.exists():
            continue
        for size in ("mqdefault", "hqdefault"):
            try:
                path.write_bytes(get(f"https://i.ytimg.com/vi/{e['id']}/{size}.jpg"))
                break
            except Exception as err:  # noqa: BLE001
                print("  miniatura no disponible", e["id"], size, err, file=sys.stderr)


def main():
    DATA.mkdir(exist_ok=True)
    ep_file, yt_file = DATA / "episodios.json", DATA / "youtube.json"
    previous = json.loads(ep_file.read_text(encoding="utf-8")) if ep_file.exists() else []
    old_yt = json.loads(yt_file.read_text(encoding="utf-8")) if yt_file.exists() else {}

    if KEY:
        eps, channel, exact = from_api()
    else:
        print("Sin YOUTUBE_API_KEY: uso la página pública (30 últimos vídeos).")
        eps, channel, exact = from_public_page(previous)
        channel = old_yt.get("channel") or {"subscribers": SITE["stats"]["subscribers"], "views": None, "videos": None}

    eps.sort(key=lambda e: (e.get("published") or "", e["id"]), reverse=True)
    assign_slugs(eps, previous)
    download_thumbs(eps)
    ep_file.write_text(json.dumps(eps, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")

    latest = next((e for e in eps if e["kind"] == "programa"), eps[0] if eps else None)
    yt = {
        "updated": NOW.isoformat(timespec="seconds") if exact else old_yt.get("updated"),
        "channel": channel,
        "latest": {"id": latest["id"], "title": latest["title"], "published": latest["published"]} if latest else None,
        "videos": {e["id"]: {"views": e["views"]} for e in eps if e.get("views")},
    }
    yt_file.write_text(json.dumps(yt, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(eps)} vídeos ({sum(e['kind'] == 'programa' for e in eps)} programas). Modo {'API' if exact else 'público'}.")


if __name__ == "__main__":
    main()
