#!/usr/bin/env python3
"""SOMA: actualiza los datos de YouTube que usa la web (API oficial, con la clave YOUTUBE_API_KEY).

Genera:
  data/episodios.json  catálogo de vídeos largos (sin shorts), del más nuevo al más antiguo
  data/youtube.json    cifras del canal y último programa
  data/videos/<id>.json  descripción y capítulos de cada programa (la transcripción la pone scripts/transcripcion.py)
  img/ep/<id>.jpg      miniaturas propias (y img/ep-hd/ para los programas)

Reglas para no depender de YouTube:
  - El canal se busca por su identificador permanente, no por el @nombre, que puede cambiar.
  - Si un vídeo deja de ser público, la web lo retira (también su transcripción). A los 7 días se borran sus archivos.
    Si vuelve antes, todo queda como estaba. Su dirección no se reutiliza nunca.
  - Si desaparecen muchos de golpe o YouTube no devuelve nada, se entiende que es una avería o un bloqueo:
    no se cambia nada y el proceso termina con error para que GitHub avise por correo.
    Si de verdad habéis borrado muchos: Actions → Datos de YouTube → Run workflow → «Aceptar las bajas».
  - Para mantener en la web un vídeo que YouTube ha quitado: content/episodios-estado.json → "conservar" (o el panel).

Uso: python scripts/youtube.py      Solo usa la librería estándar de Python.
"""
import datetime as dt
import json
import os
import re
import sys
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
MIN_SECONDS = 181  # los shorts duran 3 minutos como máximo
LONG_SECONDS = 40 * 60  # a partir de aquí se considera programa completo
DIAS_GRACIA = 7  # días antes de borrar los archivos de un vídeo retirado
MAX_BAJAS = 3  # bajas simultáneas que se aceptan sin preguntar (o el 5 % del catálogo, si es más)
RECIENTES = 12  # programas a los que se les vuelve a mirar la miniatura


class Incidencia(RuntimeError):
    """Los datos de YouTube no son de fiar: no se toca nada."""


# ---------- API ----------

def pedir(url, intentos=3, espera=5):
    """Descarga con reintentos. Los fallos del cliente (4xx) no se repiten: no se arreglan solos."""
    for i in range(intentos):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": "somaprograma.com"})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read()
        except urllib.error.HTTPError as err:
            if err.code < 500 or i == intentos - 1:
                raise Incidencia(f"YouTube responde con el error {err.code}") from None
        except OSError as err:
            if i == intentos - 1:
                raise Incidencia(f"Sin conexión con YouTube ({err.__class__.__name__})") from None
        time.sleep(espera * (i + 1))


def api(recurso, clave, **params):
    query = urllib.parse.urlencode({**params, "key": clave})
    return json.loads(pedir(f"https://www.googleapis.com/youtube/v3/{recurso}?{query}"))


def leer_canal(clave, canal_id):
    """Devuelve (vídeos públicos, cifras del canal)."""
    items = api("channels", clave, part="snippet,statistics,contentDetails", id=canal_id).get("items") or []
    if not items:
        raise Incidencia("YouTube no encuentra el canal (¿suspendido o restringido?)")
    ch, ids, token = items[0], [], None
    subidas = ch["contentDetails"]["relatedPlaylists"]["uploads"]
    while True:
        extra = {"pageToken": token} if token else {}
        page = api("playlistItems", clave, part="contentDetails", playlistId=subidas, maxResults=50, **extra)
        ids += [i["contentDetails"]["videoId"] for i in page.get("items", [])]
        token = page.get("nextPageToken")
        if not token:
            break
    videos = []
    for i in range(0, len(ids), 50):
        videos += api("videos", clave, part="snippet,contentDetails,statistics,status", id=",".join(ids[i:i + 50])).get("items", [])
    st = ch["statistics"]
    canal = {
        "subscribers": None if st.get("hiddenSubscriberCount") else int(st.get("subscriberCount", 0)),
        "views": int(st.get("viewCount", 0)), "videos": int(st.get("videoCount", 0)),
        "handle": (ch["snippet"].get("customUrl") or "").lstrip("@"),
    }
    return [e for e in map(ficha, videos) if e], canal


def ficha(v):
    """Convierte un vídeo de la API en una entrada del catálogo. None si no va en la web."""
    if v["status"]["privacyStatus"] != "public" or v["snippet"].get("liveBroadcastContent", "none") != "none":
        return None  # ocultos, privados y estrenos sin publicar nunca salen
    secs = iso_seconds(v["contentDetails"].get("duration"))
    if secs < MIN_SECONDS:
        return None
    titulo = v["snippet"]["title"].strip()
    kind, fmt = classify(titulo, secs)
    e = {"id": v["id"], "title": titulo, "published": v["snippet"]["publishedAt"][:10], "published_at": v["snippet"]["publishedAt"],
         "seconds": secs, "views": int(v["statistics"].get("viewCount", 0)), "kind": kind, "format": fmt}
    # Estos vídeos no se pueden reproducir dentro de la web: el botón lleva a YouTube
    if v["contentDetails"].get("contentRating", {}).get("ytRating") == "ytAgeRestricted" or not v["status"].get("embeddable", True):
        e["solo_youtube"] = True
    e["_miniaturas"] = {k: t["url"] for k, t in (v["snippet"].get("thumbnails") or {}).items()}
    e["_descripcion"] = (v["snippet"].get("description") or "").strip()
    return e


def iso_seconds(iso):
    m = re.match(r"P(?:(\d+)D)?T?(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", iso or "")
    d, h, mi, s = (int(x or 0) for x in m.groups()) if m else (0, 0, 0, 0)
    return d * 86400 + h * 3600 + mi * 60 + s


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


# ---------- Catálogo ----------

def slugify(text, max_len=80):
    """'1 COMUNISTA vs 5 LIBERALES | Eduardo Garzón' -> '1-comunista-vs-5-liberales-eduardo-garzon'."""
    t = unicodedata.normalize("NFKD", text.lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"[^a-z0-9]+", "-", t).strip("-")
    if len(t) > max_len:
        t = t[:max_len].rsplit("-", 1)[0]
    return t or "episodio"


def assign_slugs(eps, reservados=()):
    """Cada vídeo conserva su dirección (/episodios/<slug>/) aunque cambie el título en YouTube."""
    used = set(reservados)
    pendientes = []
    for e in eps:
        if e.get("slug") and e["slug"] not in used:
            used.add(e["slug"])
        else:
            pendientes.append(e)
    for e in sorted(pendientes, key=lambda e: (e.get("published") or "9999", e["id"])):
        base, n = slugify(e["title"]), 2
        slug = base
        while slug in used:
            slug, n = f"{base}-{n}", n + 1
        e["slug"] = slug
        used.add(slug)
    return eps


def fusionar(previos, nuevos, hoy, conservar=(), aceptar_bajas=False):
    """Une el catálogo guardado con lo que hoy es público en YouTube. Devuelve (catálogo, ids recién retirados)."""
    if not nuevos:
        raise Incidencia("YouTube no devuelve ningún vídeo")
    por_id = {e["id"]: e for e in previos}
    vistos = {e["id"] for e in nuevos}
    activos = [e for e in previos if e.get("estado") != "retirado" and not e.get("sin_youtube")]
    faltan = [e for e in activos if e["id"] not in vistos]
    bajas = [e for e in faltan if e["id"] not in conservar]
    limite = max(MAX_BAJAS, len(activos) * 5 // 100)
    if len(faltan) > limite and not aceptar_bajas:
        raise Incidencia(f"Han desaparecido {len(faltan)} vídeos de golpe (límite: {limite})")

    out = []
    for e in nuevos:
        slug = por_id.get(e["id"], {}).get("slug")
        out.append({**e, "slug": slug} if slug else dict(e))
    for e in previos:
        if e["id"] in vistos:
            continue
        if e["id"] in conservar and e.get("title"):
            quieto = {k: v for k, v in e.items() if k not in ("estado", "fuera_desde", "views")}
            out.append({**quieto, "sin_youtube": True})
        else:
            fuera = e.get("fuera_desde") or hoy.isoformat()
            retirado = {**e, "estado": "retirado", "fuera_desde": fuera}
            if (hoy - dt.date.fromisoformat(fuera)).days >= DIAS_GRACIA:  # solo queda la dirección, para no reutilizarla
                retirado = {k: retirado[k] for k in ("id", "slug", "estado", "fuera_desde")}
            retirado.pop("sin_youtube", None)
            out.append(retirado)
    reservados = {e["slug"] for e in out if e.get("estado") == "retirado"}
    assign_slugs([e for e in out if e.get("estado") != "retirado"], reservados)
    out.sort(key=lambda e: (e.get("published") or "", e["id"]), reverse=True)
    return out, [e["id"] for e in bajas]


def purgar(eps, hoy, root):
    """Borra del repositorio los archivos de los vídeos retirados hace más de DIAS_GRACIA días."""
    borrados = []
    for e in eps:
        if e.get("estado") != "retirado" or (hoy - dt.date.fromisoformat(e["fuera_desde"])).days < DIAS_GRACIA:
            continue
        for p in (root / "data/videos" / f"{e['id']}.json", root / "img/ep" / f"{e['id']}.jpg", root / "img/ep-hd" / f"{e['id']}.jpg"):
            if p.exists():
                p.unlink()
                borrados.append(p.name)
    return borrados


# ---------- Descripción y capítulos ----------

MARCA = re.compile(r"^\W*((?:\d{1,2}:)?\d{1,2}:\d{2})\)?(?:\s*[-–—]\s*(?:\d{1,2}:)?\d{1,2}:\d{2})?[\s\-–—:·|►▶*]*(.+)$")


def capitulos(desc, duracion):
    """Capítulos escritos en la descripción, con las reglas de YouTube: al menos 3, en orden y dentro del vídeo."""
    caps = []
    for linea in desc.splitlines():
        m = MARCA.match(linea.strip())
        if not m:
            continue
        seg = 0
        for parte in m[1].split(":"):
            seg = seg * 60 + int(parte)
        titulo = m[2].replace("**", "").strip()
        if titulo and seg < duracion and (not caps or seg > caps[-1][0]):
            caps.append([seg, titulo])
    if len(caps) < 3:
        return []
    return caps if caps[0][0] == 0 else [[0, "Inicio"]] + caps


def guardar_fichas(eps, root):
    """Descripción y capítulos de cada programa en data/videos/<id>.json. No toca la transcripción."""
    for e in eps:
        desc = e.pop("_descripcion", None)
        if desc is None or e.get("kind") != "programa":
            continue
        path = root / "data/videos" / f"{e['id']}.json"
        antes = leer(path, {"id": e["id"], "transcript": []})
        ahora = {**antes, "title": e["title"], "published": e["published"], "seconds": e["seconds"], "description": desc,
                 "chapters": capitulos(desc, e["seconds"])}
        if ahora != antes:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(json.dumps(ahora, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")


# ---------- Miniaturas ----------

def miniaturas(eps, root, bajar=pedir):
    """Guarda las miniaturas que faltan y refresca las de los programas recientes, por si las habéis cambiado."""
    recientes = {e["id"] for e in [x for x in eps if x.get("kind") == "programa"][:RECIENTES]}
    for e in eps:
        urls = e.pop("_miniaturas", None) or {}
        planes = [("ep", ("medium", "high"))]
        if e.get("kind") == "programa":
            planes.append(("ep-hd", ("maxres", "standard", "high")))
        for carpeta, tamanos in planes:
            path = root / "img" / carpeta / f"{e['id']}.jpg"
            if path.exists() and e["id"] not in recientes:
                continue
            for t in tamanos:
                if t not in urls:
                    continue
                try:
                    datos = bajar(urls[t])
                except Incidencia as err:
                    print("  miniatura no disponible", e["id"], t, err, file=sys.stderr)
                    continue
                path.parent.mkdir(parents=True, exist_ok=True)
                if len(datos) > 1500 and (not path.exists() or path.read_bytes() != datos):
                    path.write_bytes(datos)
                break


# ---------- Proceso ----------

def leer(path, defecto):
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else defecto


def ids_a_conservar(root):
    manual = leer(root / "content/episodios-estado.json", {}).get("conservar", [])
    panel = leer(root / "data/panel.json", {}).get("episodios", [])
    return set(manual) | {e["id"] for e in panel if e.get("conservar")}


def actualizar(nuevos, canal, root=ROOT, ahora=None, aceptar_bajas=False, bajar=pedir):
    ahora = ahora or dt.datetime.now(dt.timezone.utc)
    hoy, data = ahora.date(), root / "data"
    ep_file = data / "episodios.json"
    eps, bajas = fusionar(leer(ep_file, []), nuevos, hoy, ids_a_conservar(root), aceptar_bajas)
    miniaturas(eps, root, bajar)
    guardar_fichas(eps, root)
    borrados = purgar(eps, hoy, root)
    activos = [e for e in eps if e.get("estado") != "retirado"]
    data.mkdir(exist_ok=True)
    ep_file.write_text(json.dumps(eps, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    ultimo = next((e for e in activos if e["kind"] == "programa"), activos[0])
    (data / "youtube.json").write_text(json.dumps({
        "updated": ahora.isoformat(timespec="seconds"), "channel": canal,
        "latest": {k: ultimo.get(k) for k in ("id", "title", "published")},
        "videos": {e["id"]: {"views": e["views"]} for e in activos if e.get("views")},
    }, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"{len(activos)} vídeos ({sum(e['kind'] == 'programa' for e in activos)} programas).")
    if bajas:
        print("Retirados de la web porque ya no son públicos en YouTube:", ", ".join(bajas))
    if borrados:
        print("Archivos borrados de vídeos retirados:", ", ".join(borrados))
    return eps


def main():
    clave = os.environ.get("YOUTUBE_API_KEY", "").strip()
    if not clave:
        print("Sin YOUTUBE_API_KEY no se actualiza nada: la web sigue con los últimos datos guardados.")
        return 0
    try:
        nuevos, canal = leer_canal(clave, SITE["youtube_channel_id"])
        actualizar(nuevos, canal, aceptar_bajas=os.environ.get("ACEPTAR_BAJAS", "").lower() in ("1", "true", "si", "sí"))
    except Incidencia as err:
        print(f"INCIDENCIA: {err}. No he cambiado nada: la web conserva el catálogo anterior.", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
