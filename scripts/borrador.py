#!/usr/bin/env python3
"""SOMA: borradores de episodio que pasan del sistema de edición a la web (formato en integracion/README.md).

  python scripts/borrador.py validar borrador.json
      Comprueba el formato y lo que una persona debería mirar antes de publicar.
  python scripts/borrador.py crear CARPETA_DEL_EPISODIO borrador.json
      Lo prepara a partir de lo que ya genera el editor (montaje/youtube.json y montaje/subtitulos/… - Video completo.srt).
      Solo lee esa carpeta. Exclusiones y participantes se completan después a mano o desde el editor.

Después: panel → Episodios → el vídeo → «Subtítulos revisados o borrador del editor» → elegir el archivo → Publicar.
Un borrador nunca se publica solo ni se sube a GitHub (borradores/ está ignorada).
"""
import datetime as dt
import hashlib
import json
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from subtitulos import convertir, revisar  # noqa: E402
from youtube import slugify  # noqa: E402

ROOT = Path(__file__).resolve().parent.parent
ESQUEMA = json.loads((ROOT / "integracion/episodio-web.schema.json").read_text(encoding="utf-8"))
TIPOS = {"object": dict, "array": list, "string": str, "integer": int, "boolean": bool}


def errores_de_formato(dato, esquema=ESQUEMA, donde="borrador"):
    """Valida la parte de JSON Schema que usa nuestro esquema, para no depender de ninguna librería."""
    if "const" in esquema:
        return [] if dato == esquema["const"] else [f"{donde}: debe ser {esquema['const']!r}"]
    if "enum" in esquema:
        return [] if dato in esquema["enum"] else [f"{donde}: debe ser uno de {', '.join(esquema['enum'])}"]
    tipo = TIPOS[esquema["type"]]
    if not isinstance(dato, tipo) or (tipo is int and isinstance(dato, bool)):
        return [f"{donde}: tipo incorrecto"]
    out = []
    if tipo is dict:
        out += [f"{donde}: falta «{k}»" for k in esquema.get("required", []) if k not in dato]
        for k, v in dato.items():
            if k in esquema["properties"]:
                out += errores_de_formato(v, esquema["properties"][k], f"{donde}.{k}")
            else:
                out.append(f"{donde}: sobra «{k}»")
    elif tipo is list:
        if not esquema.get("minItems", 0) <= len(dato) <= esquema.get("maxItems", 10**9):
            out.append(f"{donde}: tiene {len(dato)} elementos")
        for i, v in enumerate(dato):
            out += errores_de_formato(v, esquema["items"], f"{donde}[{i}]")
    elif tipo is str:
        if not esquema.get("minLength", 0) <= len(dato) <= esquema.get("maxLength", 10**9):
            out.append(f"{donde}: tiene {len(dato)} letras")
        if "pattern" in esquema and not re.search(esquema["pattern"], dato):
            out.append(f"{donde}: no tiene el formato esperado")
    elif dato < esquema.get("minimum", dato) or dato > esquema.get("maximum", dato):
        out.append(f"{donde}: fuera de rango")
    return out


# ---------- Exclusiones ----------

def palabras(texto):
    import unicodedata
    plano = "".join(c for c in unicodedata.normalize("NFD", texto.lower()) if not "̀" <= c <= "ͯ")
    return re.findall(r"[a-z0-9]+", plano)


def huella(frase):
    """Cómo apunta el editor una frase excluida sin escribirla."""
    p = palabras(frase)
    return {"palabras": len(p), "huella": hashlib.sha256(" ".join(p).encode()).hexdigest()}


def exclusiones_coladas(texto, exclusiones):
    """Cuántas frases excluidas aparecen en un texto, comparando huellas de todas las secuencias de esa longitud."""
    p, coladas = palabras(texto), 0
    for n in {e["palabras"] for e in exclusiones}:
        buscadas = {e["huella"] for e in exclusiones if e["palabras"] == n}
        vistas = {hashlib.sha256(" ".join(p[i:i + n]).encode()).hexdigest() for i in range(len(p) - n + 1)}
        coladas += len(buscadas & vistas)
    return coladas


def comprobar(b):
    """(errores, avisos). Con errores no se debe publicar; los avisos los decide una persona."""
    errores = errores_de_formato(b)
    if errores:
        return errores, []
    avisos, dur, frases = [], b["duracion_s"], convertir(b["transcripcion"]["srt"])
    tiempos = [c["t_s"] for c in b["capitulos"]]
    if tiempos and (tiempos[0] != 0 or tiempos != sorted(set(tiempos)) or tiempos[-1] >= dur):
        errores.append("Los capítulos deben empezar en 0, ir en orden y no pasar del final.")
    if any(f["t_fin_s"] <= f["t_ini_s"] or f["t_fin_s"] > dur for f in b.get("fragmentos", [])):
        errores.append("Hay un fragmento con tiempos imposibles.")
    # Se unen los subtítulos seguidos: una frase excluida puede quedar partida entre dos
    textos = {"la transcripción": " ".join(t for _, t in frases), "el título": b["titulo"], "el resumen": b["resumen"]}
    textos.update({f"el título alternativo {i + 1}": t for i, t in enumerate(b.get("titulos_alternativos", []))})
    textos.update({f"el capítulo «{c['titulo'][:30]}»": c["titulo"] for c in b["capitulos"]})
    textos.update({f"el fragmento {i + 1}": f["titulo"] for i, f in enumerate(b.get("fragmentos", []))})
    textos.update({f"el texto para {r['red']}": r["texto"] for r in b.get("redes", [])})
    for donde, texto in textos.items():
        if exclusiones_coladas(texto, b["exclusiones"]):
            errores.append(f"Algo que se decidió excluir aparece en {donde}.")
    sin_firma = [p["nombre"] for p in b["participantes"] if p["papel"] != "presentador" and not p["cesion_firmada"]]
    if sin_firma:
        errores.append("Falta la cesión de imagen firmada de: " + ", ".join(sin_firma))
    avisos += revisar(frases, dur)
    if b["estado"] == "generado":
        avisos.append("Textos escritos por la máquina que nadie ha revisado todavía.")
    temas = {t["id"] for t in json.loads((ROOT / "content/temas.json").read_text(encoding="utf-8"))}
    raros = set(b.get("temas", [])) - temas
    if raros:
        avisos.append("Temas que no existen en la web: " + ", ".join(sorted(raros)))
    if b.get("patrocinio"):
        avisos.append("Lleva publicidad: comprueba que en el vídeo y en la descripción se identifica como tal.")
    return errores, avisos


def crear(carpeta):
    """Borrador a partir de las salidas actuales del editor. No escribe nada en su carpeta."""
    montaje = Path(carpeta) / "montaje"
    yt = json.loads((montaje / "youtube.json").read_text(encoding="utf-8"))
    srt = next(iter(sorted((montaje / "subtitulos").glob("* - Video completo.srt"))), None)
    if not srt or not yt.get("titulos"):
        raise SystemExit("Faltan los títulos o los subtítulos del vídeo completo en montaje/.")
    texto = srt.read_text(encoding="utf-8")
    frases = convertir(texto)
    resumen = yt.get("descripcion", "").split("\n\n")[0].strip()
    return {
        "esquema": "soma.episodio-web", "version": 1, "ref": slugify(Path(carpeta).name), "revision": 1,
        "generado": dt.datetime.now(dt.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"), "duracion_s": frases[-1][0] + 5 if frases else 1,
        "titulo": yt["titulos"][0][:160], "titulos_alternativos": [t[:160] for t in yt["titulos"][1:]], "resumen": resumen[:600],
        "etiquetas": [e[:60] for e in yt.get("etiquetas", [])][:20], "participantes": [],
        "capitulos": [{"t_s": int(c["t_s"]), "titulo": c["titulo"][:140]} for c in yt.get("capitulos", [])],
        "transcripcion": {"srt": texto, "idioma": "es"}, "exclusiones": [], "estado": "generado",
    }


if __name__ == "__main__":
    if len(sys.argv) == 3 and sys.argv[1] == "validar":
        mal, mirar = comprobar(json.loads(Path(sys.argv[2]).read_text(encoding="utf-8")))
        print("\n".join([f"ERROR: {e}" for e in mal] + [f"MIRAR: {a}" for a in mirar]) or "Correcto.")
        sys.exit(1 if mal else 0)
    if len(sys.argv) == 4 and sys.argv[1] == "crear":
        Path(sys.argv[3]).write_text(json.dumps(crear(sys.argv[2]), ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
        print("Creado", sys.argv[3], "· completa participantes y exclusiones y pásale «validar».")
        sys.exit(0)
    sys.exit(__doc__)
