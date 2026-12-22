"""Pruebas en un navegador de verdad, contra el servidor falso de tests/servidor.py. Necesitan Playwright (ver tests/README.md)."""
import json
import os
import re
import sys
import time
import unittest
import urllib.parse
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from servidor import RAIZ, Servidor  # noqa: E402

try:
    from playwright.sync_api import sync_playwright
except ImportError:
    sync_playwright = None

BRAVE = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
SITIO = RAIZ / "_site"


def una(patron):
    """Primera página de un tipo: /episodios/x/, /temas/x/…"""
    return next("/" + p.parent.relative_to(SITIO).as_posix() + "/" for p in sorted(SITIO.glob(patron)))


@unittest.skipUnless(sync_playwright and SITIO.exists(), "hace falta Playwright y haber ejecutado build.py")
class Navegador(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.pw = sync_playwright().start()
        opciones = {"executable_path": os.environ.get("SOMA_NAVEGADOR") or BRAVE} if os.environ.get("SOMA_NAVEGADOR") or Path(BRAVE).exists() else {"channel": "chrome"}
        cls.nav = cls.pw.chromium.launch(**opciones)

    @classmethod
    def tearDownClass(cls):
        cls.nav.close()
        cls.pw.stop()

    def setUp(self):
        self.srv = Servidor().arrancar()
        self.fuera, self.errores = [], []

    def tearDown(self):
        self.ctx.close()
        self.srv.shutdown()
        self.srv.server_close()

    def abrir(self, ruta, ancho=390, **contexto):
        self.ctx = self.nav.new_context(viewport={"width": ancho, "height": 844}, locale="es-ES", **contexto)
        self.ctx.route("**/*", self.solo_local)
        self.pag = self.ctx.new_page()
        self.pag.on("pageerror", lambda e: self.errores.append(str(e)))
        self.pag.on("console", lambda m: self.errores.append(m.text) if m.type == "error" and "503" not in m.text and "400" not in m.text else None)
        self.pag.goto(self.srv.url + ruta)
        return self.pag

    def solo_local(self, route):
        """Nada sale a internet: lo que no es nuestro se apunta y se corta."""
        if route.request.url.startswith((self.srv.url, "data:", "blob:")):
            route.continue_()
        else:
            self.fuera.append(route.request.url)
            route.fulfill(status=200, content_type="text/html", body="")

    def esperar(self, condicion, segundos=8):
        """Espera desde aquí: la política de seguridad de la web (CSP) no deja a Playwright evaluar textos en la página."""
        fin = time.time() + segundos
        while not condicion():
            if time.time() > fin:
                self.fail("no ha pasado a tiempo lo que se esperaba")
            time.sleep(0.05)

    # ---------- Páginas ----------
    def test_paginas_sin_errores_ni_desbordes(self):
        rutas = ["/"] + [f"/{p.stem}/" for p in (RAIZ / "src/pages").glob("*.html") if p.stem not in ("index", "404")]
        rutas += [una("episodios/*/index.html"), una("temas/*/index.html"), una("invitados/*/index.html"), "/no-existe/"]
        self.abrir("/")
        for ruta in rutas:
            for ancho in (320, 390, 1280):
                self.pag.set_viewport_size({"width": ancho, "height": 844})
                self.pag.goto(self.srv.url + ruta)
                sobra = self.pag.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")
                self.assertLessEqual(sobra, 0, f"{ruta} se sale {sobra} px a {ancho} px de ancho")
        self.assertEqual([e for e in self.errores if "404" not in e], [])
        self.assertEqual(self.fuera, [], "al cargar una página no se debe conectar con nadie de fuera")

    def test_menu_movil_con_teclado(self):
        p = self.abrir("/")
        p.locator(".menu-btn").focus()
        p.keyboard.press("Enter")
        self.assertTrue(p.locator("#menu").is_visible())
        p.keyboard.press("Escape")
        self.assertFalse(p.locator("#menu").is_visible())
        self.assertTrue(p.evaluate("document.activeElement.classList.contains('menu-btn')"), "el foco vuelve al botón")

    # ---------- Vídeo ----------
    def test_youtube_solo_al_pulsar(self):
        ruta = next("/" + p.parent.relative_to(SITIO).as_posix() + "/" for p in sorted(SITIO.glob("episodios/*/index.html"))
                    if 'id="reproductor"' in p.read_text(encoding="utf-8") and 'class="chapters"' in p.read_text(encoding="utf-8"))
        p = self.abrir(ruta)
        self.assertEqual(self.fuera, [])
        p.locator(".chapters a.ts").nth(1).click()
        p.wait_for_selector("#reproductor iframe")
        src = p.locator("#reproductor iframe").get_attribute("src")
        self.assertRegex(src, r"^https://www\.youtube-nocookie\.com/embed/[\w-]{11}\?autoplay=1&rel=0&start=\d+$")

    # ---------- Buscador ----------
    def test_buscar_en_lo_dicho(self):
        p = self.abrir("/episodios/?q=libertad&dicho=1", 1280)
        p.wait_for_selector(".said-moments a")
        self.assertRegex(p.locator("#said-count").inner_text(), r"«libertad» aparece \d+ veces en \d+ programas")
        self.assertRegex(p.locator(".said-moments a").first.get_attribute("href"), r"^/episodios/.+/\?t=\d+$")
        self.assertIn("libertad", p.locator(".said-moments mark").first.inner_text().lower())
        antes = p.locator(".said-ep").count()
        p.locator("#said-more").click()
        self.esperar(lambda: p.locator(".said-ep").count() > antes)
        p.locator("#arch-q").fill("palabrainexistente")
        self.esperar(lambda: p.locator("#said-count").inner_text().startswith("Nadie"))

    # ---------- Formularios ----------
    def rellenar_contacto(self, p):
        p.locator("#c-nombre").fill("Ana Prueba")
        p.locator("#c-email").fill("ana@ejemplo.test")
        p.locator("#c-motivo").select_option(index=1)
        p.locator("#c-mensaje").fill("Mensaje de prueba con tildes: ¿qué tal?")
        p.locator("[name=privacidad]").check()

    def test_contacto(self):
        p = self.abrir("/contacto/")
        self.rellenar_contacto(p)
        p.locator("form[data-table] button[type=submit]").click()  # en menos de 3 segundos: espera, pero llega
        p.wait_for_selector(".form-done:visible", timeout=8000)
        self.assertEqual(self.srv.envios, [("mensajes", {"tipo": "contacto", "nombre": "Ana Prueba", "email": "ana@ejemplo.test", "motivo": "Prensa y medios",
                                                         "mensaje": "Mensaje de prueba con tildes: ¿qué tal?", "privacidad": True})])

    def test_participa(self):
        p = self.abrir("/participa/")
        p.locator("#pa-motivo").select_option(index=2)
        p.locator("#pa-nombre").fill("Ana Prueba")
        p.locator("#pa-email").fill("ana@ejemplo.test")
        p.locator("#pa-mensaje").fill("Quiero participar en el debate")
        p.locator("form[data-table] button[type=submit]").click()
        self.assertEqual(self.srv.envios, [], "sin mayoría de edad ni consentimiento no se envía")
        p.locator("[name=mayor_edad]").check()
        p.locator("[name=privacidad]").check()
        p.locator("form[data-table] button[type=submit]").click()
        p.wait_for_selector(".form-done:visible", timeout=8000)
        self.assertTrue(self.srv.envios[0][1]["mayor_edad"])

    def test_patrocinio(self):
        p = self.abrir("/patrocinio/")
        for campo, valor in (("nombre", "Ana"), ("empresa", "Marca Prueba"), ("email", "ana@marca.test"), ("web", "marca.test"), ("mensaje", "Queremos patrocinar un programa")):
            p.locator(f"#p-{campo}").fill(valor)
        p.locator("#p-modalidad").select_option(index=1)
        p.locator("#p-objetivo").select_option(index=1)
        p.locator("[name=privacidad]").check()
        p.locator("form[data-table] button[type=submit]").click()
        p.wait_for_selector(".form-done:visible", timeout=8000)
        tabla, d = self.srv.envios[0]
        self.assertEqual((tabla, d["empresa"], d["web"], d["novedades"]), ("patrocinios", "Marca Prueba", "https://marca.test", False))

    def test_si_falla_no_se_pierde_lo_escrito(self):
        p = self.abrir("/contacto/")
        self.rellenar_contacto(p)
        self.srv.modo = "caido"
        p.locator("form[data-table] button[type=submit]").click()
        p.wait_for_selector(".form-status a", timeout=8000)
        correo = urllib.parse.unquote(p.locator(".form-status a").get_attribute("href"))
        self.assertTrue(correo.startswith("mailto:contacto@somaprograma.com"))
        self.assertIn("Mensaje de prueba con tildes: ¿qué tal?", correo)
        self.assertFalse(p.locator(".form-done").is_visible())
        self.assertEqual(p.locator("#c-mensaje").input_value(), "Mensaje de prueba con tildes: ¿qué tal?")
        self.srv.modo = "normal"
        p.locator("form[data-table] button[type=submit]").click()
        p.wait_for_selector(".form-done:visible", timeout=8000)

    def test_campo_trampa_no_finge_haber_enviado(self):
        p = self.abrir("/contacto/")
        self.rellenar_contacto(p)
        p.evaluate("document.querySelector('[name=_gotcha]').value = 'autocompletado'")
        p.locator("form[data-table] button[type=submit]").click()
        p.wait_for_selector(".form-status a")
        self.assertFalse(p.locator(".form-done").is_visible())
        self.assertEqual(self.srv.envios, [])

    def test_sin_javascript_no_salen_datos(self):
        p = self.abrir("/contacto/", java_script_enabled=False)
        self.assertTrue(p.locator("form[data-table] button[type=submit]").is_disabled())
        time.sleep(4.5)
        self.assertTrue(p.locator(".form-nojs").is_visible())
        self.assertFalse(any("nombre=" in r for r in self.srv.rutas))

    # ---------- Panel ----------
    def entrar(self, rol="admin", extra=None):
        self.srv.respuestas.update({
            "panel_resumen": {"rol": rol, "participa_nuevos": 2 if rol == "admin" else None, "contacto_nuevos": 0 if rol == "admin" else None,
                              "patrocinio_nuevos": 1 if rol == "admin" else None, "visitas_7": 10, "visitas_30": 40, "votos_30": 0},
            "panel_mensajes": [{"id": 7, "creado": "2026-12-01T10:00:00Z", "estado": "nuevo", "nota": "", "nombre": "<img src=x onerror=alert(1)>", "email": "a@b.test",
                                "mensaje": "<script>alert(1)</script>", "datos": {"postura": "x"}, "motivo": "Quiero ser uno de los 5"}],
            "panel_visitas": {"dias": 30, "total": 3, "por_dia": [{"dia": "2026-12-01", "n": 3}], "rutas": [{"ruta": "//otra-web.test/", "n": 2}, {"ruta": "/temas/", "n": 1}], "origenes": []},
            "panel_salud": {"base_mb": 30.5, "avisos_pendientes": 0, "avisos_fallidos": 3, "avisos_error": "Resend respondió 403", "ultimo_aviso": None, "ultima_solicitud": None,
                            "ultima_copia": None, "correos_hoy": 0, "solicitudes": 3, "mas_antigua": None},
            "panel_actividad": [], "panel_episodios": [], "panel_episodio_guardar": None, **(extra or {})})
        p = self.abrir("/admin/", 1280)
        p.evaluate("""() => sessionStorage.setItem('soma-admin', JSON.stringify({access_token: 'x.y.z', refresh_token: 'r', expires_at: Date.now() + 3600000, email: 'jefa@ejemplo.test'}))""")
        p.reload()
        p.wait_for_selector(".adm-stats")
        return p

    def test_panel_pide_entrar(self):
        p = self.abrir("/admin/", 1280)
        self.assertTrue(p.locator("#adm-login").is_visible())
        self.assertFalse(p.locator("#adm-app").is_visible())
        self.assertEqual(self.srv.llamadas, [])

    def test_panel_trata_todo_como_texto(self):
        p = self.entrar()
        p.locator("[data-tab=participa]").click()
        p.wait_for_selector(".adm-item")
        self.assertIn("<img src=x", p.locator(".adm-item strong").first.inner_text())
        self.assertEqual(p.locator(".adm-item img, .adm-item script").count(), 0)
        p.locator("[data-tab=visitas]").click()
        p.wait_for_selector(".adm-table")
        self.assertEqual(p.locator(".adm-table a").evaluate_all("l => l.map(a => a.getAttribute('href'))"), ["/temas/"], "una ruta que lleva a otra web no debe ser un enlace")

    def test_panel_editor_no_ve_datos_personales(self):
        p = self.entrar("editor")
        visibles = p.locator("[data-tab]:visible").evaluate_all("l => l.map(b => b.dataset.tab)")
        self.assertEqual(visibles, ["resumen", "temas", "episodios", "agenda", "visitas", "salud"])

    def test_panel_salud_avisa(self):
        p = self.entrar()
        p.locator("[data-tab=salud]").click()
        p.wait_for_selector(".adm-salud")
        self.assertIn("Hay un problema", p.locator(".adm-total").inner_text())
        self.assertIn("Resend respondió 403", p.locator(".adm-salud.is-mal").all_inner_texts()[0] + p.locator(".adm-salud.is-mal").all_inner_texts()[-1])

    def test_panel_episodio(self):
        p = self.entrar()
        p.locator("[data-tab=episodios]").click()
        p.wait_for_selector(".adm-item summary")
        p.locator(".adm-item summary").first.click()
        p.locator(".adm-form input[type=file]").set_input_files({"name": "x.srt", "mimeType": "text/plain", "buffer": "1\n00:00:01,000 --> 00:00:02,000\nLlámame al 612 345 678\n".encode()})
        self.esperar(lambda: "teléfono" in p.locator(".adm-form [role=status]").inner_text())
        p.locator(".adm-form textarea").fill("Resumen nuevo")
        p.on("dialog", lambda d: d.accept())
        p.get_by_role("button", name="Publicar en la web").click()
        self.esperar(lambda: p.locator("#adm-status").inner_text().startswith("Publicado"))
        args = dict(self.srv.llamadas)["panel_episodio_guardar"]
        self.assertTrue(args["p_publicar"] and "612" in args["p_subtitulos"])
        self.assertEqual(args["p_datos"], {"titulo": "", "resumen": "Resumen nuevo", "visible": True, "transcripcion": True, "destacado": False, "conservar": False})

    def test_panel_lee_el_borrador_del_editor(self):
        borrador = json.loads((RAIZ / "integracion/ejemplo.json").read_text(encoding="utf-8"))
        p = self.entrar()
        p.locator("[data-tab=episodios]").click()
        p.wait_for_selector("#ep-q")
        p.locator(".adm-item summary").first.click()
        p.on("dialog", lambda d: d.accept())
        cargar = lambda b: p.locator(".adm-form input[type=file]").set_input_files({"name": "borrador.json", "mimeType": "application/json", "buffer": json.dumps(b).encode()})
        borrador["participantes"][0]["cesion_firmada"] = False
        cargar(borrador)
        self.esperar(lambda: "falta la cesión" in p.locator(".adm-form [role=status]").inner_text())
        p.get_by_role("button", name="Publicar en la web").click()
        self.esperar(lambda: "No se puede publicar" in p.locator("#adm-status").inner_text())
        self.assertNotIn("panel_episodio_guardar", dict(self.srv.llamadas))
        borrador["participantes"][0]["cesion_firmada"] = True
        cargar(borrador)
        self.esperar(lambda: "revisado por Editora Ejemplo" in p.locator(".adm-form [role=status]").inner_text())
        p.get_by_role("button", name="Publicar en la web").click()
        self.esperar(lambda: p.locator("#adm-status").inner_text().startswith("Publicado"))
        args = dict(self.srv.llamadas)["panel_episodio_guardar"]
        self.assertEqual((args["p_datos"]["titulo"], args["p_subtitulos"]), (borrador["titulo"], borrador["transcripcion"]["srt"]))

    def test_panel_no_funciona_dentro_de_otra_web(self):
        p = self.abrir("/__otra-web", 1280)
        self.esperar(lambda: len(p.frames) > 1 and p.frames[1].url.endswith("/admin/") and p.frames[1].evaluate("document.readyState") == "complete"
                     and not p.frames[1].locator("body").inner_text().strip())


if __name__ == "__main__":
    unittest.main(verbosity=2)
