#!/usr/bin/env python3
"""SOMA: trae a la web lo que el equipo decide en el panel (/admin/): agenda, votación abierta y episodios.

Escribe data/panel.json y, si hay subtítulos aprobados nuevos, la transcripción en data/videos/<id>.json.
build.py solo lee esos archivos: generar la web no depende de la red.

Si Supabase no responde termina con error y no se publica: así un episodio que habéis ocultado no puede reaparecer.
La web que ya está en línea sigue funcionando. Para publicar igualmente con los últimos datos guardados: SIN_PANEL=1.

Uso: python scripts/panel.py      Solo usa la librería estándar de Python.
"""
import json
import os
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from subtitulos import convertir  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))


class SinPanel(RuntimeError):
    pass


def llamar(funcion, datos=None, intentos=3, espera=5):
    """Llama a una función pública de Supabase. None si todavía no existe (paso SQL sin ejecutar)."""
    req = urllib.request.Request(f"{SITE['supabase_url']}/rest/v1/rpc/{funcion}", data=json.dumps(datos or {}).encode(), method="POST",
                                 headers={"apikey": SITE["supabase_key"], "Content-Type": "application/json"})
    for i in range(intentos):
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return json.load(r)
        except urllib.error.HTTPError as err:
            if err.code == 404:
                return None
            fallo = f"error {err.code}"
        except (OSError, ValueError) as err:
            fallo = err.__class__.__name__
        if i < intentos - 1:
            time.sleep(espera * (i + 1))
    raise SinPanel(f"Supabase no responde bien a {funcion} ({fallo})")


def sincronizar(root=ROOT, llamar=llamar):
    agenda = [e for e in llamar("agenda_publica") or [] if e.get("titulo") and e.get("inicio")]
    votacion = bool(llamar("temas_votacion"))
    episodios = llamar("episodios_publico") or []
    nuevas = []
    for p in episodios:
        path = root / "data/videos" / f"{p['id']}.json"
        if not p.get("subtitulos") or not p.get("visible", True):
            continue
        ficha = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"id": p["id"]}
        if ficha.get("panel") == p["publicado_el"]:
            continue
        texto = llamar("episodio_subtitulos", {"p_id": p["id"]})
        if not texto:
            continue
        ficha.update(transcript=convertir(texto), transcript_source="soma", panel=p["publicado_el"])
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(ficha, ensure_ascii=False, separators=(",", ":")) + "\n", encoding="utf-8")
        nuevas.append(p["id"])
    datos = {"agenda": agenda, "votacion": votacion, "episodios": episodios}
    (root / "data").mkdir(exist_ok=True)
    (root / "data/panel.json").write_text(json.dumps(datos, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print(f"Panel: {len(agenda)} fechas, votación {'abierta' if votacion else 'cerrada'}, {len(episodios)} episodios con cambios"
          + (f", transcripciones nuevas: {', '.join(nuevas)}" if nuevas else "") + ".")
    return datos


if __name__ == "__main__":
    if os.environ.get("SIN_PANEL", "").lower() in ("1", "true"):
        print("SIN_PANEL: se usan los últimos datos guardados del panel.")
        sys.exit(0)
    try:
        sincronizar()
    except SinPanel as err:
        sys.exit(f"{err}. No se publica nada: la web sigue como está. Se volverá a intentar sola.")
