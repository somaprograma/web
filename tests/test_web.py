"""Genera la web en una carpeta temporal y comprueba lo que se publicaría. Sin red y sin tocar _site."""
import datetime as dt
import json
import re
import shutil
import subprocess
import sys
import tempfile
import unittest
import xml.etree.ElementTree as ET
from html.parser import HTMLParser
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import comprobar_sitio  # noqa: E402

WEB = "https://somaprograma.com"


def generar(destino, preparar=None):
    """Copia el proyecto, aplica cambios y ejecuta build.py. Devuelve la carpeta _site."""
    for nombre in ("content", "data", "src", "img", "fonts", "scripts"):
        shutil.copytree(RAIZ / nombre, destino / nombre, ignore=shutil.ignore_patterns("__pycache__"))
    for f in RAIZ.iterdir():
        if f.is_file() and f.suffix in (".py", ".json", ".css", ".js", ".html", ".key") or f.name == "CNAME":
            shutil.copy2(f, destino / f.name)
    if preparar:
        preparar(destino)
    r = subprocess.run([sys.executable, "build.py"], cwd=destino, capture_output=True, encoding="utf-8", errors="replace", env={**__import__("os").environ, "PYTHONUTF8": "1"})
    if r.returncode:
        raise AssertionError("build.py ha fallado:\n" + r.stderr[-1500:])
    return destino / "_site"


def leer(p):
    return p.read_text(encoding="utf-8")


def ld(html):
    return [json.loads(x) for x in re.findall(r'<script type="application/ld\+json">(.*?)</script>', html, re.S)]


class Normal(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()
        cls.sitio = generar(Path(cls.tmp.name) / "web")
        cls.paginas = {"/" + p.relative_to(cls.sitio).as_posix().removesuffix("index.html"): leer(p) for p in cls.sitio.rglob("*.html") if p.name != "google3571464fc2f93fd7.html"}

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def test_se_puede_publicar(self):
        errores, mb = comprobar_sitio.comprobar(self.sitio, self.sitio / "no-existe")
        self.assertEqual(errores, [])
        self.assertLess(mb, 200)

    def test_la_guardia_para_una_web_rota(self):
        previo = self.sitio.parent / "previo.xml"
        muchas = "".join(f"<url><loc>{WEB}/episodios/viejo-{n}/</loc></url>" for n in range(30))
        previo.write_text(leer(self.sitio / "sitemap.xml").replace("</urlset>", muchas + "</urlset>"), encoding="utf-8")
        self.assertIn("30 páginas", comprobar_sitio.comprobar(self.sitio, previo)[0][0])
        self.assertEqual(comprobar_sitio.comprobar(self.sitio, previo, aceptar_bajas=True)[0], [])
        previo.write_text(leer(self.sitio / "sitemap.xml").replace("</urlset>", "<url><loc>https://x/una/</loc></url></urlset>"), encoding="utf-8")
        self.assertEqual(comprobar_sitio.comprobar(self.sitio, previo)[0], [], "que desaparezca una página suelta es normal")
        with tempfile.TemporaryDirectory() as t:
            copia = Path(t)
            (copia / "index.html").write_text('<a href="/no-existe/">x</a>', encoding="utf-8")
            errores = comprobar_sitio.comprobar(copia, copia / "nada")[0]
        self.assertTrue(any("Enlace roto" in e for e in errores) and any("Falta patrocinio" in e for e in errores))

    def test_sitemap_igual_a_lo_indexable(self):
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9", "v": "http://www.google.com/schemas/sitemap-video/1.1"}
        raiz = ET.parse(self.sitio / "sitemap.xml").getroot()
        urls = {u.text.removeprefix(WEB) for u in raiz.findall("s:url/s:loc", ns)}
        indexables = {u for u, h in self.paginas.items() if 'name="robots" content="index' in h and u != "/404.html"}
        self.assertEqual(urls, indexables)
        for v in raiz.findall("s:url/v:video", ns):
            for campo in ("thumbnail_loc", "title", "description", "player_loc"):
                self.assertTrue(v.findtext(f"v:{campo}", namespaces=ns), f"falta {campo} en un vídeo del sitemap")

    def test_titulos_y_descripciones(self):
        vistos = {}
        for url, h in self.paginas.items():
            if 'content="index' not in h:
                continue
            titulo, desc = re.search(r"<title>(.*?)</title>", h)[1], re.search(r'name="description" content="(.*?)"', h)[1]
            self.assertTrue(10 <= len(titulo) <= 120 and 40 <= len(desc) <= 200, f"{url}: título de {len(titulo)} y descripción de {len(desc)} letras")
            self.assertNotIn(titulo, vistos, f"{url} y {vistos.get(titulo)} tienen el mismo título")
            vistos[titulo] = url
            self.assertEqual(re.search(r'rel="canonical" href="(.*?)"', h)[1], WEB + url)
            self.assertEqual(len(re.findall(r"<h1[ >]", h)), 1, f"{url} debe tener un solo título principal")

    def test_datos_estructurados(self):
        videos = 0
        for url, h in self.paginas.items():
            for d in ld(h):
                if d.get("@type") != "VideoObject":
                    continue
                videos += 1
                self.assertTrue(all(d.get(k) for k in ("name", "description", "thumbnailUrl", "uploadDate", "embedUrl")), url)
                clips = [c["startOffset"] for c in d.get("hasPart", [])]
                self.assertEqual(clips, sorted(set(clips)), f"{url}: capítulos repetidos o desordenados")
                self.assertNotIn("isFamilyFriendly", d)
        self.assertGreater(videos, 100)

    def test_nada_de_terceros_ni_codigo_incrustado(self):
        class P(HTMLParser):
            def handle_starttag(p, tag, attrs):
                a = dict(attrs)
                self.assertFalse([k for k in a if k.startswith("on")], f"{p.url}: código dentro de <{tag}>")
                if tag == "script" and a.get("type") != "application/ld+json":
                    self.assertTrue((a.get("src") or "").startswith("/"), f"{p.url}: script de fuera o incrustado")
                if tag in ("img", "iframe", "source", "video", "audio") or (tag == "link" and a.get("rel") in ("stylesheet", "preload", "icon")):
                    ruta = a.get("src") or a.get("href") or a.get("srcset") or "/"
                    self.assertTrue(ruta.startswith("/"), f"{p.url}: carga {ruta}")
                if tag == "a" and a.get("target") == "_blank":
                    self.assertIn("noopener", a.get("rel", ""), f"{p.url}: enlace sin noopener")
        for url, h in self.paginas.items():
            p = P()
            p.url = url
            p.feed(h)
            csp = re.search(r'Content-Security-Policy" content="(.*?)"', h)[1]
            self.assertRegex(csp, r"script-src 'self';", url)
            self.assertIn("object-src 'none'", csp)

    def test_no_se_publica_nada_interno(self):
        self.assertEqual({p.name for p in (self.sitio / "data").iterdir()}, {"buscador", "episodios.json", "estado.json"})
        todo = "".join(leer(p) for p in self.sitio.rglob("*") if p.suffix in (".html", ".js", ".json", ".txt", ".xml") and "buscador" not in p.parts)
        for prohibido in ("equipoprogramasoma", "sb_secret", "service_role", "<Untitled Chapter", "00:XX", "somaprograma.substack.com/subscribe\" method"):
            self.assertNotIn(prohibido, todo)

    def test_security_txt(self):
        t = leer(self.sitio / ".well-known/security.txt")
        caduca = dt.datetime.fromisoformat(re.search(r"Expires: (.*)Z", t)[1]).replace(tzinfo=dt.timezone.utc)
        self.assertTrue(dt.timedelta(days=30) < caduca - dt.datetime.now(dt.timezone.utc) <= dt.timedelta(days=366))
        self.assertIn("Contact: mailto:contacto@somaprograma.com", t)

    def test_el_correo_publico_es_el_mismo_en_todas_partes(self):
        correos = {c for h in self.paginas.values() for c in re.findall(r"[\w.+-]+@[\w-]+\.\w{2,}", h) if not c.endswith((".png", ".jpg"))}
        self.assertEqual({c for c in correos if "soma" in c}, {"contacto@somaprograma.com"})

    def test_buscador_igual_en_python_y_en_javascript(self):
        node = shutil.which("node")
        if not node:
            self.skipTest("hace falta Node")
        frases = ["¿Qué ES la Ñ?", "Sílvia ORRIOLS: immigració", "pingüino, OnlyFans", "1 contra 5 — ¡sí!"]
        norm = re.search(r"function norm\(s\) \{.*?\}\n", leer(RAIZ / "app.js"), re.S)[0]
        js = json.loads(subprocess.run([node, "-e", f"{norm}; console.log(JSON.stringify({json.dumps(frases)}.map(norm)))"], capture_output=True, encoding="utf-8").stdout)
        import unicodedata
        py = ["".join(c for c in unicodedata.normalize("NFD", f.lower()) if not "̀" <= c <= "ͯ") for f in frases]
        self.assertEqual(js, py)


class Cambios(unittest.TestCase):
    """Un episodio retirado, uno oculto desde el panel, uno retocado, uno que solo se ve en YouTube y uno conservado sin YouTube."""
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory()

        def preparar(d):
            eps = json.loads(leer(d / "data/episodios.json"))
            progs = [e for e in eps if e["kind"] == "programa" and (d / f"data/videos/{e['id']}.json").exists() and json.loads(leer(d / f"data/videos/{e['id']}.json"))["transcript"]]
            cls.retirado, cls.oculto, cls.retocado, cls.solo_yt, cls.conservado = progs[:5]
            cls.palabra = "palabraunicadeprueba"
            for e in (cls.retirado, cls.oculto, cls.retocado):
                f = d / f"data/videos/{e['id']}.json"
                v = json.loads(leer(f))
                v["transcript"][0][1] = cls.palabra + " " + v["transcript"][0][1]
                f.write_text(json.dumps(v), encoding="utf-8")
            cls.retirado |= {"estado": "retirado", "fuera_desde": "2026-12-20"}
            cls.solo_yt["solo_youtube"] = True
            cls.conservado["sin_youtube"] = True
            (d / "data/episodios.json").write_text(json.dumps(eps), encoding="utf-8")
            (d / "data/panel.json").write_text(json.dumps({"agenda": [
                {"id": 1, "titulo": "Debate <b>en directo</b>", "tipo": "directo", "inicio": "2099-05-01T20:00", "horas": 2, "lugar": "Barcelona", "descripcion": "", "url": "", "cta": ""}],
                "votacion": False, "episodios": [{"id": cls.oculto["id"], "visible": False},
                                                 {"id": cls.retocado["id"], "visible": True, "transcripcion": False, "destacado": True, "titulo": "Título del panel", "resumen": "Resumen escrito por el equipo para la web, con más de setenta letras de largo."}]}), encoding="utf-8")
        cls.sitio = generar(Path(cls.tmp.name) / "web", preparar)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def pagina(self, e):
        return leer(self.sitio / "episodios" / e["slug"] / "index.html")

    def test_retirado_y_oculto_no_dejan_rastro(self):
        for e in (self.retirado, self.oculto):
            h = self.pagina(e)
            self.assertIn('content="noindex"', h)
            self.assertNotIn(e["title"], h)
            for otro in ("sitemap.xml", "llms.txt", "episodios/index.html", "index.html", "data/episodios.json"):
                self.assertNotIn(e["slug"], leer(self.sitio / otro), otro)
            self.assertFalse((self.sitio / f"img/ep/{e['id']}.jpg").exists() or (self.sitio / f"img/ep-hd/{e['id']}.jpg").exists())
            self.assertFalse((self.sitio / f"data/buscador/t-{e['id']}.json").exists())
            enlazan = [p for p in self.sitio.rglob("index.html") if f"/episodios/{e['slug']}/" in leer(p) and p.parent.name != e["slug"]]
            self.assertEqual(enlazan, [])

    def test_su_texto_no_se_puede_buscar(self):
        indice = self.sitio / f"data/buscador/i-{self.palabra[:2]}.json"
        self.assertNotIn(self.palabra, leer(indice) if indice.exists() else "")

    def test_cambios_del_panel(self):
        h = self.pagina(self.retocado)
        self.assertIn("<h1 class=\"ep-title\">Título del panel</h1>", h)
        self.assertIn('name="description" content="Resumen escrito por el equipo', h)
        self.assertNotIn("Leer la transcripción completa", h)
        self.assertNotIn(self.palabra, h)

    def test_solo_en_youtube(self):
        h = self.pagina(self.solo_yt)
        self.assertNotIn('id="reproductor"', h)
        self.assertIn(f'class="player-btn" href="https://www.youtube.com/watch?v={self.solo_yt["id"]}"', h)

    def test_conservado_aunque_youtube_lo_quite(self):
        h = self.pagina(self.conservado)
        self.assertNotIn("youtube.com/watch", h)
        self.assertNotIn("VideoObject", h)
        self.assertIn("Leer la transcripción completa", h)
        self.assertIn('content="index, follow"', h)

    def test_agenda_y_votacion(self):
        h = leer(self.sitio / "agenda/index.html")
        self.assertIn("Debate &lt;b&gt;en directo&lt;/b&gt;", h, "lo que se escribe en el panel es texto, no código")
        self.assertEqual(len(list((self.sitio / "agenda").glob("*.ics"))), 1)
        self.assertNotIn('href="/vota/"', leer(self.sitio / "index.html"), "sin temas abiertos no se invita a votar")


if __name__ == "__main__":
    unittest.main()
