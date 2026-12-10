#!/usr/bin/env python3
"""SOMA: enlaza cada episodio de YouTube con su versión en pódcast (Spotify y Apple Podcasts).

Lee el feed RSS del pódcast (Spotify for Creators) y el directorio público de Apple Podcasts,
empareja por título y guarda data/podcast.json:  {"<id de YouTube>": {"spotify": url, "apple": url}}

Uso: python scripts/podcast.py      Solo usa la librería estándar de Python.
"""
import difflib
import json
import re
import sys
import unicodedata
import urllib.request
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
RSS = "https://anchor.fm/s/1081c2d30/podcast/rss"
APPLE_ID = "1834959592"
UA = {"User-Agent": "Mozilla/5.0 (SOMA web updater)"}


def get(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=30) as r:
        return r.read()


def norm(t):
    t = unicodedata.normalize("NFKD", (t or "").lower()).encode("ascii", "ignore").decode()
    t = re.sub(r"[‡#★*]\s*\d+\b", " ", t)  # numeraciones del título
    return re.sub(r"[^a-z0-9]+", " ", t).strip()


def best(title, candidates, cutoff=0.72):
    """Devuelve la URL del candidato con el título más parecido (o None)."""
    n = norm(title)
    scored = [(difflib.SequenceMatcher(None, n, norm(t)).ratio(), u) for t, u in candidates]
    scored.sort(reverse=True)
    return scored[0][1] if scored and scored[0][0] >= cutoff else None


def main():
    eps = json.loads((ROOT / "data" / "episodios.json").read_text(encoding="utf-8"))
    spotify, apple = [], []
    try:
        root = ET.fromstring(get(RSS))
        for item in root.iter("item"):
            title, link = item.findtext("title"), item.findtext("link")
            if title and link:
                spotify.append((title, link.strip()))
    except Exception as err:  # noqa: BLE001
        print("RSS no disponible:", err, file=sys.stderr)
    try:
        data = json.loads(get(f"https://itunes.apple.com/lookup?id={APPLE_ID}&entity=podcastEpisode&limit=200&country=es"))
        apple = [(r["trackName"], r["trackViewUrl"].split("&uo=")[0].split("?uo=")[0] if "trackViewUrl" in r else "")
                 for r in data.get("results", []) if r.get("wrapperType") == "podcastEpisode"]
        apple = [(t, u) for t, u in apple if u]
    except Exception as err:  # noqa: BLE001
        print("Apple Podcasts no disponible:", err, file=sys.stderr)
    if not spotify and not apple:
        print("Sin datos de pódcast: no cambio nada.")
        return 0

    out_file = ROOT / "data" / "podcast.json"
    out = json.loads(out_file.read_text(encoding="utf-8")) if out_file.exists() else {}
    manual_file = ROOT / "content" / "podcast-manual.json"
    manual = json.loads(manual_file.read_text(encoding="utf-8")) if manual_file.exists() else {}

    def by_fragment(frag, candidates):
        f = norm(frag)
        return next((u for t, u in candidates if f in norm(t)), None)

    for e in eps:
        if e.get("kind") != "programa":
            continue
        links = dict(out.get(e["id"], {}))
        if e["id"] in manual:
            s, a = by_fragment(manual[e["id"]], spotify), by_fragment(manual[e["id"]], apple)
        else:
            s, a = best(e["title"], spotify), best(e["title"], apple)
        if s:
            links["spotify"] = s
        if a:
            links["apple"] = a
        if links:
            out[e["id"]] = links
    out_file.write_text(json.dumps(out, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"{len(spotify)} episodios en Spotify, {len(apple)} en Apple. {len(out)} programas enlazados.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
