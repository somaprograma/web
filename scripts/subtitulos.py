#!/usr/bin/env python3
"""SOMA: convierte subtítulos (.srt, .vtt o .sbv) en la transcripción que usa la web: [[segundo, frase], …].

Los subtítulos salen de dos sitios, los dos propios:
  - el sistema de edición (montaje/subtitulos/… - Video completo.srt), que es la versión buena;
  - YouTube Studio → Subtítulos → ⋮ → Descargar.
No se descargan de YouTube con programas automáticos: sus condiciones no lo permiten.

Uso para comprobar un archivo:  python scripts/subtitulos.py archivo.srt [duración en segundos]
"""
import html
import re
import sys
from pathlib import Path

T = r"(?:(\d+):)?(\d{1,2}):(\d{2})[.,](\d{3})"
FLECHA = re.compile(rf"^\s*{T}\s*-->\s*{T}")
SBV = re.compile(rf"^\s*{T},{T}\s*$")
CORREO = re.compile(r"[\w.+-]+@[\w-]+\.\w{2,}")
TELEFONO = re.compile(r"(?<!\d)(?:\+34[ .-]?)?[6789]\d{2}[ .-]?\d{3}[ .-]?\d{3}(?!\d)")


def _seg(h, m, s, ms):
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000


def leer(texto):
    """Lista de (inicio, fin, texto). Quita etiquetas, [Música] y las líneas que YouTube repite de un subtítulo al siguiente."""
    cues, actual, ultima = [], None, ""
    for linea in texto.lstrip("﻿").replace("\r\n", "\n").replace("\r", "\n").split("\n"):
        m = FLECHA.match(linea) or SBV.match(linea)
        if m:
            actual = [_seg(*m.groups()[:4]), _seg(*m.groups()[4:]), []]
            cues.append(actual)
            continue
        if not linea.strip():
            actual = None
            continue
        if actual is None:  # número de subtítulo, cabecera WEBVTT, notas
            continue
        limpia = html.unescape(re.sub(r"<[^>]*>", "", linea))
        limpia = re.sub(r"[\[(](?:música|aplausos|risas|music|applause|laughter)[\])]|>>+", " ", limpia, flags=re.I)
        limpia = re.sub(r"\s+", " ", limpia).strip(" -–")
        if limpia and limpia != ultima:
            actual[2].append(limpia)
            ultima = limpia
    return [(a, b, " ".join(t)) for a, b, t in cues if t]


def agrupar(cues, max_palabras=22, max_hueco=2.5):
    """Une subtítulos cortos en frases, para que se puedan leer y buscar."""
    out, frase, inicio, fin = [], [], 0.0, None
    for a, b, texto in cues:
        if frase and (a - fin > max_hueco or len(frase) >= max_palabras or frase[-1][-1] in ".?!…"):
            out.append([int(inicio), " ".join(frase)])
            frase = []
        if not frase:
            inicio = a
        frase += texto.split()
        fin = b
    if frase:
        out.append([int(inicio), " ".join(frase)])
    return out


def convertir(texto):
    return agrupar(leer(texto))


def revisar(frases, duracion=0):
    """Avisos para quien tiene que aprobar la transcripción. Lista vacía = no se ve nada raro."""
    if not frases:
        return ["No hay ninguna frase: ¿es un archivo de subtítulos?"]
    avisos, texto = [], " ".join(t for _, t in frases)
    if duracion:
        if frases[-1][0] > duracion + 5:
            avisos.append("Los tiempos pasan del final del vídeo: puede ser de otro episodio.")
        elif frases[-1][0] < duracion * 0.85:
            avisos.append(f"Se acaba en el minuto {frases[-1][0] // 60} y el vídeo dura {duracion // 60}: puede estar incompleta.")
        if len(texto.split()) < duracion / 60 * 40:
            avisos.append("Hay muy poco texto para lo que dura el vídeo.")
    if "�" in texto or "Ã" in texto:
        avisos.append("Hay letras mal codificadas (tildes rotas).")
    datos = sorted(set(CORREO.findall(texto) + TELEFONO.findall(texto)))
    if datos:
        avisos.append("Puede haber datos personales: " + ", ".join(datos[:5]))
    return avisos


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    fr = convertir(Path(sys.argv[1]).read_text(encoding="utf-8", errors="replace"))
    print(f"{len(fr)} frases, {sum(len(t.split()) for _, t in fr)} palabras")
    print("\n".join("AVISO: " + a for a in revisar(fr, int(sys.argv[2]) if len(sys.argv) > 2 else 0)) or "Sin avisos.")
