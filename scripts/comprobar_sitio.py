#!/usr/bin/env python3
"""Última barrera antes de publicar: si algo de esto falla, GitHub no publica y la web sigue como estaba.

  - Los enlaces y archivos internos existen.
  - Están las páginas imprescindibles y el dominio.
  - No desaparecen de golpe muchas páginas respecto a lo que hay en línea (se compara con _sitemap_previo.xml, que guarda
    scripts/indexnow.py). Si es a propósito: Actions → Publicar web → Run workflow → «Aceptar las bajas».
  - Cabe en GitHub Pages (1 GB).
"""
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITIO = ROOT / "_site"
NECESARIAS = ["index.html", "404.html", "CNAME", ".nojekyll", "sitemap.xml", "robots.txt", ".well-known/security.txt", "app.js", "admin.js"] + [
    f"{p}/index.html" for p in ("episodios", "temas", "invitados", "equipo", "participa", "patrocinio", "contacto", "prensa", "agenda", "apoya",
                                "dossier", "admin", "privacidad", "aviso-legal", "cookies", "accesibilidad")]


def enlaces_rotos(sitio):
    malos = set()
    for pagina in sitio.rglob("*.html"):
        texto = pagina.read_text(encoding="utf-8")
        for url in re.findall(r'(?:href|src|srcset)="(/[^"#?]*)', texto):
            if url.startswith("//") or url == "/dossier/soma-dossier.pdf":  # el PDF lo genera después GitHub Actions
                continue
            destino = sitio / url.lstrip("/")
            if not (destino / "index.html" if url.endswith("/") else destino).exists():
                malos.add(f"{pagina.relative_to(sitio).as_posix()} → {url}")
        for ancla in re.findall(r'href="#([\w-]+)"', texto):
            if f'id="{ancla}"' not in texto:
                malos.add(f"{pagina.relative_to(sitio).as_posix()} → #{ancla} (no existe en la página)")
    return sorted(malos)


def paginas_perdidas(antes, ahora):
    def urls(xml):
        return set(re.findall(r"<loc>([^<]+)</loc>", xml))
    viejas = urls(antes)
    perdidas = sorted(viejas - urls(ahora))
    return perdidas if len(perdidas) > max(5, len(viejas) * 5 // 100) else []


def comprobar(sitio=SITIO, previo=ROOT / "_sitemap_previo.xml", aceptar_bajas=False):
    errores = ["Enlace roto: " + e for e in enlaces_rotos(sitio)]
    errores += [f"Falta {n}" for n in NECESARIAS if not (sitio / n).exists()]
    if not errores and (sitio / "CNAME").read_text(encoding="utf-8").strip() != "somaprograma.com":
        errores.append("El archivo CNAME no tiene el dominio: la web se quedaría sin dirección.")
    if previo.exists() and (sitio / "sitemap.xml").exists() and not aceptar_bajas:
        perdidas = paginas_perdidas(previo.read_text(encoding="utf-8"), (sitio / "sitemap.xml").read_text(encoding="utf-8"))
        if perdidas:
            errores.append(f"Desaparecerían {len(perdidas)} páginas de golpe, entre ellas {', '.join(perdidas[:3])}")
    mb = sum(p.stat().st_size for p in sitio.rglob("*") if p.is_file()) / 1048576
    if mb > 950:
        errores.append(f"La web ocupa {mb:.0f} MB y GitHub Pages admite 1024.")
    return errores, mb


if __name__ == "__main__":
    fallos, tam = comprobar(aceptar_bajas=os.environ.get("ACEPTAR_BAJAS", "").lower() == "true")
    if fallos:
        sys.exit("No se publica:\n  " + "\n  ".join(fallos[:40]))
    print(f"Web correcta: {tam:.0f} MB de 1024.")
