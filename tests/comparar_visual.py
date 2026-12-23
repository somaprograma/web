"""Enseña qué ha cambiado a la vista entre dos versiones de la web.

  python tests/comparar_visual.py CARPETA_ANTES _site SALIDA
Hace la misma captura en las dos, en móvil y en ordenador, y guarda en SALIDA una imagen (antes | ahora | diferencia en rojo)
por cada página que haya cambiado más de un 0,1 %. Necesita Playwright y Pillow.
"""
import os
import sys
from pathlib import Path

from PIL import Image, ImageChops, ImageOps
from playwright.sync_api import sync_playwright

sys.path.insert(0, str(Path(__file__).resolve().parent))
from servidor import Servidor  # noqa: E402

BRAVE = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
PAGINAS = ["/", "/episodios/", "/temas/", "/temas/politica/", "/invitados/", "/equipo/", "/participa/", "/patrocinio/", "/contacto/", "/prensa/",
           "/apoya/", "/agenda/", "/vota/", "/dossier/", "/privacidad/", "/admin/"]


def main(antes, ahora, salida):
    salida.mkdir(parents=True, exist_ok=True)
    comunes = sorted({p.parent.name for p in (antes / "episodios").glob("*/index.html")} & {p.parent.name for p in (ahora / "episodios").glob("*/index.html")})
    paginas = PAGINAS + [f"/episodios/{s}/" for s in comunes[:: max(1, len(comunes) // 3)][:3]]
    servidores = [Servidor(sitio=antes).arrancar(), Servidor(sitio=ahora).arrancar()]
    exe = os.environ.get("SOMA_NAVEGADOR") or (BRAVE if Path(BRAVE).exists() else None)
    with sync_playwright() as pw:
        nav = pw.chromium.launch(**({"executable_path": exe} if exe else {"channel": "chrome"}))
        for ancho in (390, 1280):
            pag = nav.new_context(viewport={"width": ancho, "height": 900}, reduced_motion="reduce").new_page()
            for ruta in paginas:
                fotos = []
                for i, s in enumerate(servidores):
                    pag.goto(s.url + ruta)
                    pag.add_style_tag(content=".arch-item { content-visibility: visible !important }")  # para que la captura entera los pinte
                    alto = pag.evaluate("document.documentElement.scrollHeight")
                    for y in range(0, alto, 800):  # baja poco a poco para que carguen las imágenes perezosas
                        pag.evaluate(f"window.scrollTo(0, {y})")
                        pag.wait_for_timeout(30)
                    for _ in range(60):
                        if pag.evaluate("[...document.images].every(i => i.complete)"):
                            break
                        pag.wait_for_timeout(50)
                    pag.evaluate("window.scrollTo(0, 0)")
                    pag.wait_for_timeout(150)
                    f = salida / f"_{i}.png"
                    pag.screenshot(path=str(f), full_page=True)
                    fotos.append(Image.open(f).convert("RGB"))
                    fotos[-1].load()
                alto = max(f.height for f in fotos)
                a, b = (ImageOps.expand(f, (0, 0, 0, alto - f.height), "#444") for f in fotos)
                mascara = ImageChops.difference(a, b).convert("L").point(lambda v: 255 if v > 24 else 0)
                pct = 100 * sum(mascara.histogram()[255:]) / (ancho * alto)
                nombre = f"{ancho}{ruta.replace('/', '_')}"[:70]
                print(f"{ancho:5} {ruta[:60]:60} {pct:6.2f} %" + (f"  (alto {fotos[0].height} → {fotos[1].height})" if fotos[0].height != fotos[1].height else ""))
                if pct > 0.1:
                    lienzo = Image.new("RGB", (ancho * 3 + 40, alto), "#444")
                    lienzo.paste(a, (0, 0))
                    lienzo.paste(b, (ancho + 20, 0))
                    lienzo.paste(Image.composite(Image.new("RGB", b.size, "red"), b, mascara), (ancho * 2 + 40, 0))
                    lienzo.save(salida / f"{nombre}.png")
        nav.close()
    for i in (0, 1):
        (salida / f"_{i}.png").unlink(missing_ok=True)


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    main(*(Path(a).resolve() for a in sys.argv[1:]))
