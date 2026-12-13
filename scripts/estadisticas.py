"""Estadísticas privadas del canal (YouTube Analytics API) → data/estadisticas.json.

Necesita tres secretos (los pone scripts/autorizar_youtube.py una sola vez):
  YT_CLIENT_ID, YT_CLIENT_SECRET, YT_REFRESH_TOKEN
Sin ellos no hace nada y la web usa las cifras escritas a mano (site.json / content/patrocinio.json).

Cifras que calcula (últimos 365 días, con 2 días de retraso porque YouTube tarda en consolidar):
  - visualizaciones y horas vistas en el año
  - atención media en los programas completos (minutos)
  - % de la audiencia entre 18 y 44 años
  - % de visualizaciones desde fuera de España
"""
import datetime as dt
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "data" / "estadisticas.json"
API = "https://youtubeanalytics.googleapis.com/v2/reports"


def token():
    body = urllib.parse.urlencode({
        "client_id": os.environ["YT_CLIENT_ID"], "client_secret": os.environ["YT_CLIENT_SECRET"],
        "refresh_token": os.environ["YT_REFRESH_TOKEN"], "grant_type": "refresh_token",
    }).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=body), timeout=30) as r:
        return json.load(r)["access_token"]


def report(tok, **params):
    url = API + "?" + urllib.parse.urlencode({"ids": "channel==MINE", **params})
    req = urllib.request.Request(url, headers={"Authorization": "Bearer " + tok})
    with urllib.request.urlopen(req, timeout=60) as r:
        d = json.load(r)
    cols = [h["name"] for h in d.get("columnHeaders", [])]
    return [dict(zip(cols, row)) for row in d.get("rows", []) or []]


def main():
    if not all(os.environ.get(k) for k in ("YT_CLIENT_ID", "YT_CLIENT_SECRET", "YT_REFRESH_TOKEN")):
        print("Sin credenciales de YouTube Analytics: se mantienen las cifras escritas a mano.")
        return 0
    end = dt.date.today() - dt.timedelta(days=2)
    start = end - dt.timedelta(days=364)
    rng = {"startDate": start.isoformat(), "endDate": end.isoformat()}
    tok = token()

    total = report(tok, metrics="views,estimatedMinutesWatched", **rng)[0]

    ages = report(tok, metrics="viewerPercentage", dimensions="ageGroup", **rng)
    edad_18_44 = sum(a["viewerPercentage"] for a in ages if a["ageGroup"] in ("age18-24", "age25-34", "age35-44"))

    paises = report(tok, metrics="views", dimensions="country", sort="-views", maxResults=250, **rng)
    vistas_paises = sum(p["views"] for p in paises) or 1
    espana = sum(p["views"] for p in paises if p["country"] == "ES")
    top = [{"pais": p["country"], "pct": round(p["views"] / vistas_paises * 100, 1)} for p in paises[:8]]

    # Atención media en los programas completos (no en shorts ni clips)
    eps = json.loads((ROOT / "data" / "episodios.json").read_text(encoding="utf-8"))
    progs = [e["id"] for e in eps if e.get("kind") == "programa"][:200]
    atencion = None
    if progs:
        rows = report(tok, metrics="views,averageViewDuration", dimensions="video",
                      filters="video==" + ",".join(progs), maxResults=200, sort="-views", **rng)
        v = sum(r["views"] for r in rows)
        if v:
            atencion = sum(r["averageViewDuration"] * r["views"] for r in rows) / v  # media ponderada, en segundos

    data = {
        "actualizado": dt.date.today().isoformat(),
        "periodo": rng,
        "visualizaciones_ano": int(total["views"]),
        "horas_ano": int(total["estimatedMinutesWatched"] / 60),
        "atencion_min": round(atencion / 60) if atencion else None,
        "edad_18_44_pct": round(edad_18_44) if ages else None,
        "fuera_espana_pct": round(100 - espana / vistas_paises * 100) if paises else None,
        "paises": top,
    }
    OUT.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"Estadísticas: {data['visualizaciones_ano']} vis. y {data['horas_ano']} h en el año · "
          f"atención {data['atencion_min']} min · 18-44 {data['edad_18_44_pct']} % · fuera de España {data['fuera_espana_pct']} %")
    return 0


if __name__ == "__main__":
    sys.exit(main())
