"""Lo que llega del panel a la web y los subtítulos. Sin red."""
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import panel  # noqa: E402
import subtitulos  # noqa: E402

SRT = "1\n00:00:01,000 --> 00:00:03,000\nHola a todos y bienvenidos\n\n2\n00:00:03,100 --> 00:00:05,000\n<i>a SOMA.</i> [Música]\n\n3\n00:00:09,000 --> 00:00:11,000\n- Hoy hablamos de impuestos\n"


class Panel(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        self.datos = {"agenda_publica": [], "temas_votacion": [], "episodios_publico": []}
        self.pedidos = []

    def tearDown(self):
        self.dir.cleanup()

    def llamar(self, fn, datos=None):
        self.pedidos.append(fn)
        r = self.datos[fn]
        if isinstance(r, Exception):
            raise r
        return r

    def correr(self):
        with mock.patch("builtins.print"):
            return panel.sincronizar(self.root, self.llamar)

    def test_guarda_agenda_y_votacion(self):
        self.datos.update(agenda_publica=[{"titulo": "Directo", "inicio": "2030-01-01T20:00"}, {"titulo": ""}], temas_votacion=[{"id": 1}])
        self.assertEqual(self.correr(), {"agenda": [{"titulo": "Directo", "inicio": "2030-01-01T20:00"}], "votacion": True, "episodios": []})

    def test_paso_7_sin_ejecutar(self):
        self.datos["episodios_publico"] = None  # Supabase responde 404
        self.assertEqual(self.correr()["episodios"], [])

    def test_si_supabase_falla_no_se_publica(self):
        """Un episodio ocultado no puede reaparecer porque la base de datos no conteste."""
        self.datos["episodios_publico"] = panel.SinPanel("caído")
        with self.assertRaises(panel.SinPanel):
            self.correr()
        self.assertFalse((self.root / "data/panel.json").exists())

    def test_subtitulos_aprobados_una_sola_vez(self):
        self.datos.update(episodios_publico=[{"id": "video-00001", "visible": True, "subtitulos": True, "publicado_el": "2027-01-01T00:00:00Z"}], episodio_subtitulos=SRT)
        self.correr()
        f = json.loads((self.root / "data/videos/video-00001.json").read_text(encoding="utf-8"))
        self.assertEqual((f["transcript_source"], f["transcript"]), ("soma", [[1, "Hola a todos y bienvenidos a SOMA."], [9, "Hoy hablamos de impuestos"]]))
        self.pedidos.clear()
        self.correr()
        self.assertNotIn("episodio_subtitulos", self.pedidos, "no se vuelve a descargar si no ha cambiado")

    def test_errores_de_red(self):
        def error(codigo):
            return urllib.error.HTTPError("u", codigo, "x", {}, None)
        with mock.patch("time.sleep"):
            with mock.patch("urllib.request.urlopen", side_effect=error(404)):
                self.assertIsNone(panel.llamar("nueva_funcion"))
            for fallo in (error(503), OSError("sin red")):
                with mock.patch("urllib.request.urlopen", side_effect=fallo), self.assertRaises(panel.SinPanel):
                    panel.llamar("agenda_publica")


class Subtitulos(unittest.TestCase):
    def test_tres_formatos(self):
        vtt = "WEBVTT\nKind: captions\n\n00:01.000 --> 00:03.000 align:start\nhola<00:00:01.500><c> a</c> todos\n\n00:03.000 --> 00:05.000\nhola a todos\ny bienvenidos\n"
        sbv = "0:00:01.000,0:00:03.000\nHola a todos\n\n0:00:03.500,0:00:05.000\nbienvenidos\n"
        self.assertEqual(subtitulos.convertir(SRT)[0], [1, "Hola a todos y bienvenidos a SOMA."])
        self.assertEqual(subtitulos.convertir(vtt), [[1, "hola a todos y bienvenidos"]], "sin repetir las líneas que arrastra YouTube")
        self.assertEqual(subtitulos.convertir(sbv), [[1, "Hola a todos bienvenidos"]])
        self.assertEqual(subtitulos.convertir("﻿" + SRT.replace("\n", "\r\n")), subtitulos.convertir(SRT), "archivos hechos en Windows")

    def test_avisos(self):
        bien = [[i * 10, "palabra " * 12] for i in range(360)]
        self.assertEqual(subtitulos.revisar(bien, 3600), [])
        self.assertIn("otro episodio", " ".join(subtitulos.revisar(bien, 1000)))
        self.assertIn("incompleta", " ".join(subtitulos.revisar(bien[:100], 3600)))
        self.assertIn("datos personales", " ".join(subtitulos.revisar(bien + [[3599, "llámame al 612 345 678 o a pepe@ejemplo.com"]], 3600)))
        self.assertIn("codificadas", " ".join(subtitulos.revisar([[0, "maÃ±ana"]])))
        self.assertTrue(subtitulos.revisar([]))


if __name__ == "__main__":
    unittest.main()
