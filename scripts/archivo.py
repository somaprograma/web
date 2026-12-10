#!/usr/bin/env python3
"""SOMA: archivo completo del canal con transcripciones.

Para cada programa completo del canal (40 minutos o más; no fragmentos ni shorts) guarda en data/videos/<id>.json:
  título, fecha exacta, duración, visualizaciones, descripción, capítulos y
  la transcripción con marcas de tiempo (subtítulos automáticos de YouTube en español).

Además completa data/episodios.json (todos los vídeos, con fecha exacta) y las miniaturas.

Necesita yt-dlp:   pip install yt-dlp
Uso:
  python scripts/archivo.py            solo los vídeos que aún no tienen transcripción
  python scripts/archivo.py --todo     vuelve a descargarlo todo
  python scripts/archivo.py --max 10   como mucho 10 vídeos nuevos en esta pasada

Las transcripciones son automáticas: pueden tener errores, sobre todo en nombres propios.
Si YouTube corta las peticiones (429 o "confirma que no eres un robot"), el script
se detiene sin romper nada; vuelve a lanzarlo más tarde y seguirá donde lo dejó.
"""
import argparse
import datetime as dt
import json
import re
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import youtube as yt  # noqa: E402  (reutiliza classify, miniaturas y rutas)

try:
    import yt_dlp
except ImportError:  # pragma: no cover
    sys.exit("Falta yt-dlp. Instálalo con:  pip install yt-dlp")

ROOT = yt.ROOT
VIDEOS = ROOT / "data" / "videos"
CHANNEL = f"https://www.youtube.com/@{yt.HANDLE}/videos"
OPTS = {
    "quiet": True, "no_warnings": True, "skip_download": True,
    "extractor_args": {"youtube": {"lang": ["es"]}},
}


def log(*a):
    print(*a, flush=True)


def list_channel():
    with yt_dlp.YoutubeDL({**OPTS, "extract_flat": True}) as ydl:
        info = ydl.extract_info(CHANNEL, download=False)
    # Solo programas completos (40 min o más): los vídeos cortos son fragmentos del mismo programa
    # y duplicarían los momentos en el buscador.
    return [e["id"] for e in info.get("entries") or [] if e.get("id") and (e.get("duration") or 0) >= yt.LONG_SECONDS]


def clean(text):
    text = re.sub(r"\s+", " ", (text or "").replace("\n", " ")).strip()
    return re.sub(r"\[(?:Música|Aplausos|Risas|Music|Applause)\]", "", text, flags=re.I).strip()


def json3_to_segments(data, max_words=22, max_gap=2.5):
    """Convierte subtítulos json3 en frases cortas: [[segundo, texto], ...]."""
    words = []  # (segundo, palabra)
    for ev in data.get("events", []):
        if "segs" not in ev:
            continue
        base = ev.get("tStartMs", 0)
        for s in ev["segs"]:
            txt = s.get("utf8", "")
            if not txt.strip():
                continue
            t = (base + s.get("tOffsetMs", 0)) / 1000
            for w in txt.split():
                words.append((t, w))
    segs, cur, start, last = [], [], 0.0, -99.0
    for t, w in words:
        if cur and (len(cur) >= max_words or t - last > max_gap or cur[-1].endswith((".", "?", "!"))):
            segs.append([int(start), clean(" ".join(cur))])
            cur = []
        if not cur:
            start = t
        cur.append(w)
        last = t
    if cur:
        segs.append([int(start), clean(" ".join(cur))])
    return [s for s in segs if s[1]]


def pick_caption(info):
    """Prefiere subtítulos subidos por el canal; si no, los automáticos en el idioma original del vídeo
    (español o catalán). Nunca usa traducciones automáticas."""
    manual = info.get("subtitles") or {}
    for lang in ("es", "es-ES", "es-419", "ca"):
        for f in manual.get(lang) or []:
            if f.get("ext") == "json3":
                return "manual", f["url"]
    auto = info.get("automatic_captions") or {}
    origs = [k for k in auto if k.endswith("-orig")]
    order = origs if origs else ["es", "ca"]  # '-orig' = idioma hablado; el resto son traducciones
    for lang in order:
        if lang.split("-")[0] not in ("es", "ca"):
            continue
        for f in auto.get(lang) or []:
            if f.get("ext") == "json3":
                return "auto", f["url"]
    return None, None


def fetch_video(ydl, vid):
    info = ydl.extract_info(f"https://www.youtube.com/watch?v={vid}", download=False)
    source, url = pick_caption(info)
    segments = []
    if url:
        url = re.sub(r"[&?]tlang=[^&]*", "", url)  # sin traducción automática: idioma original
        raw = ydl.urlopen(url).read().decode("utf-8")
        segments = json3_to_segments(json.loads(raw))
    up = info.get("upload_date") or ""
    published = f"{up[:4]}-{up[4:6]}-{up[6:8]}" if len(up) == 8 else None
    chapters = [[int(c["start_time"]), c["title"].strip()] for c in info.get("chapters") or []]
    return {
        "id": vid,
        "title": (info.get("title") or "").strip(),
        "published": published,
        "seconds": int(info.get("duration") or 0),
        "views": int(info.get("view_count") or 0),
        "description": (info.get("description") or "").strip(),
        "chapters": chapters,
        "transcript_source": source,
        "transcript": segments,
        "fetched": dt.date.today().isoformat(),
    }


def merge_episodes(records):
    ep_file = ROOT / "data" / "episodios.json"
    eps = json.loads(ep_file.read_text(encoding="utf-8")) if ep_file.exists() else []
    by_id = {e["id"]: e for e in eps}
    for r in records:
        kind, fmt = yt.classify(r["title"], r["seconds"])
        e = by_id.setdefault(r["id"], {"id": r["id"]})
        e.update({"title": r["title"], "seconds": r["seconds"], "kind": kind, "format": fmt})
        if r["published"]:
            e["published"] = r["published"]
            e.pop("approx", None)
        if r["views"] >= (e.get("views") or 0):
            e["views"] = r["views"]
    eps = sorted(by_id.values(), key=lambda e: (e.get("published") or "", e["id"]), reverse=True)
    yt.assign_slugs(eps)
    yt.download_thumbs(eps)
    ep_file.write_text(json.dumps(eps, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return eps


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--todo", action="store_true", help="vuelve a descargar también los que ya existen")
    ap.add_argument("--max", type=int, default=0, help="máximo de vídeos por pasada (0 = sin límite)")
    ap.add_argument("--pausa", type=float, default=2.0, help="segundos entre vídeos")
    args = ap.parse_args()

    VIDEOS.mkdir(parents=True, exist_ok=True)
    ids = list_channel()
    log(f"{len(ids)} programas completos en el canal.")
    pending = [v for v in ids if args.todo or not (VIDEOS / f"{v}.json").exists()]
    if args.max:
        pending = pending[: args.max]
    log(f"{len(pending)} por descargar.")

    done, failed = 0, 0
    with yt_dlp.YoutubeDL(OPTS) as ydl:
        for i, vid in enumerate(pending, 1):
            try:
                rec = fetch_video(ydl, vid)
            except Exception as err:  # noqa: BLE001
                msg = str(err)
                log(f"  [{i}/{len(pending)}] {vid} ERROR: {msg[:160]}")
                failed += 1
                if re.search(r"429|robot|bot\b|Sign in", msg, re.I):
                    log("YouTube está limitando las peticiones. Paro aquí; vuelve a lanzarlo más tarde.")
                    break
                continue
            (VIDEOS / f"{vid}.json").write_text(json.dumps(rec, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
            done += 1
            log(f"  [{i}/{len(pending)}] {vid} · {len(rec['transcript'])} frases · {rec['title'][:60]}")
            time.sleep(args.pausa)

    records = [json.loads(p.read_text(encoding="utf-8")) for p in sorted(VIDEOS.glob("*.json"))]
    eps = merge_episodes(records)
    with_text = sum(1 for r in records if r["transcript"])
    log(f"Hecho: {done} nuevos, {failed} con error. {len(records)} vídeos guardados, {with_text} con transcripción. "
        f"episodios.json: {len(eps)} vídeos.")
    return 0 if failed == 0 else 1


if __name__ == "__main__":
    sys.exit(main())
