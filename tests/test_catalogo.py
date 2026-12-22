"""Qué le pasa a la web cuando YouTube falla, cambia o quita vídeos. Sin red: la API se simula."""
import copy
import datetime as dt
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import youtube as yt  # noqa: E402

HOY = dt.date(2027, 1, 10)


def video(n, programa=True, **extra):
    return {"id": f"video-{n:05d}", "title": f"Programa número {n}", "published": f"2026-{n % 12 + 1:02d}-01", "seconds": 5000 if programa else 600,
            "views": 100 * n, "kind": "programa" if programa else "fragmento", "format": "especial" if programa else "", **extra}


def catalogo(cuantos=40):
    return yt.assign_slugs([video(n) for n in range(cuantos)])


def respuesta(v, **cambios):
    """Un vídeo como lo devuelve la API de YouTube."""
    d = {"id": v["id"], "snippet": {"title": v["title"], "publishedAt": v["published"] + "T17:00:00Z", "liveBroadcastContent": "none", "description": "",
                                    "thumbnails": {"medium": {"url": "https://i.ytimg.com/m.jpg"}, "maxres": {"url": "https://i.ytimg.com/x.jpg"}}},
         "contentDetails": {"duration": "PT1H23M20S"}, "statistics": {"viewCount": "123"}, "status": {"privacyStatus": "public", "embeddable": True}}
    for ruta, valor in cambios.items():
        nodo = d
        *camino, ultimo = ruta.split("__")
        for c in camino:
            nodo = nodo[c]
        nodo[ultimo] = valor
    return d


class Fusionar(unittest.TestCase):
    def test_un_video_retirado_sale_de_la_web(self):
        previos = catalogo()
        eps, bajas = yt.fusionar(previos, [e for e in copy.deepcopy(previos) if e["id"] != "video-00007"], HOY)
        fuera = next(e for e in eps if e["id"] == "video-00007")
        self.assertEqual((bajas, fuera["estado"], fuera["fuera_desde"]), (["video-00007"], "retirado", "2027-01-10"))

    def test_si_vuelve_todo_queda_como_estaba(self):
        previos = catalogo()
        slug = previos[7]["slug"]
        quitado, _ = yt.fusionar(previos, copy.deepcopy(previos[:7] + previos[8:]), HOY)
        vuelto, bajas = yt.fusionar(quitado, [video(n) for n in range(40)], HOY + dt.timedelta(days=3))
        e = next(e for e in vuelto if e["id"] == "video-00007")
        self.assertEqual((e["slug"], e.get("estado"), e.get("fuera_desde"), bajas), (slug, None, None, []))

    def test_a_los_siete_dias_solo_queda_la_direccion(self):
        previos = catalogo()
        quitado, _ = yt.fusionar(previos, copy.deepcopy(previos[1:]), HOY)
        despues, _ = yt.fusionar(quitado, copy.deepcopy(previos[1:]), HOY + dt.timedelta(days=7))
        e = next(e for e in despues if e["id"] == "video-00000")
        self.assertEqual(set(e), {"id", "slug", "estado", "fuera_desde"}, "no se guardan datos de vídeos que ya no están en YouTube")

    def test_la_direccion_de_un_retirado_no_se_reutiliza(self):
        previos = catalogo(3)
        quitado, _ = yt.fusionar(previos, copy.deepcopy(previos[1:]), HOY)
        nuevo = {**video(99), "title": previos[0]["title"]}
        eps, _ = yt.fusionar(quitado, copy.deepcopy(previos[1:]) + [nuevo], HOY)
        slugs = [e["slug"] for e in eps]
        self.assertEqual(len(slugs), len(set(slugs)))
        self.assertEqual(next(e for e in eps if e["id"] == nuevo["id"])["slug"], previos[0]["slug"] + "-2")

    def test_una_averia_no_vacia_el_catalogo(self):
        previos = catalogo()
        for nuevos in ([], previos[:10]):
            with self.assertRaises(yt.Incidencia):
                yt.fusionar(previos, copy.deepcopy(nuevos), HOY)

    def test_borrar_muchos_a_proposito_se_puede_confirmar(self):
        previos = catalogo()
        eps, bajas = yt.fusionar(previos, copy.deepcopy(previos[:10]), HOY, aceptar_bajas=True)
        self.assertEqual((len(bajas), len(eps)), (30, 40))

    def test_conservar_lo_que_youtube_quita(self):
        previos = catalogo()
        eps, bajas = yt.fusionar(previos, copy.deepcopy(previos[1:]), HOY, conservar={"video-00000"})
        e = next(e for e in eps if e["id"] == "video-00000")
        self.assertTrue(e["sin_youtube"] and e["title"] and "estado" not in e and "views" not in e)
        self.assertEqual(bajas, [])

    def test_cambiar_el_titulo_no_cambia_la_direccion(self):
        previos = catalogo()
        nuevos = copy.deepcopy(previos)
        nuevos[0] = {k: v for k, v in nuevos[0].items() if k != "slug"} | {"title": "Otro título"}
        eps, _ = yt.fusionar(previos, nuevos, HOY)
        e = next(e for e in eps if e["id"] == nuevos[0]["id"])
        self.assertEqual((e["title"], e["slug"]), ("Otro título", previos[0]["slug"]))


class Api(unittest.TestCase):
    def test_solo_entran_videos_publicos_y_terminados(self):
        v = video(1)
        self.assertIsNotNone(yt.ficha(respuesta(v)))
        self.assertIsNone(yt.ficha(respuesta(v, status__privacyStatus="unlisted")), "un vídeo oculto no se filtra a la web")
        self.assertIsNone(yt.ficha(respuesta(v, status__privacyStatus="private")))
        self.assertIsNone(yt.ficha(respuesta(v, snippet__liveBroadcastContent="upcoming")), "un estreno sin emitir tampoco")
        self.assertIsNone(yt.ficha(respuesta(v, contentDetails__duration="PT59S")), "los shorts no entran")

    def test_restriccion_de_edad_o_sin_insercion(self):
        self.assertTrue(yt.ficha(respuesta(video(1), contentDetails__contentRating={"ytRating": "ytAgeRestricted"}))["solo_youtube"])
        self.assertTrue(yt.ficha(respuesta(video(1), status__embeddable=False))["solo_youtube"])
        self.assertNotIn("solo_youtube", yt.ficha(respuesta(video(1))))

    def test_se_busca_por_identificador_permanente(self):
        pedidos = []

        def falso(recurso, clave, **p):
            pedidos.append((recurso, p))
            return {"channels": {"items": [{"snippet": {"customUrl": "@otro_nombre"}, "statistics": {"subscriberCount": "5", "viewCount": "9", "videoCount": "1"},
                                            "contentDetails": {"relatedPlaylists": {"uploads": "UU"}}}]},
                    "playlistItems": {"items": [{"contentDetails": {"videoId": "video-00001"}}]}, "videos": {"items": [respuesta(video(1))]}}[recurso]
        with mock.patch.object(yt, "api", falso):
            eps, canal = yt.leer_canal("clave", "UCcanal")
        self.assertEqual(pedidos[0][1]["id"], "UCcanal")
        self.assertNotIn("forHandle", pedidos[0][1])
        self.assertEqual((len(eps), canal["handle"]), (1, "otro_nombre"))

    def test_canal_suspendido(self):
        with mock.patch.object(yt, "api", lambda *a, **p: {"items": []}), self.assertRaises(yt.Incidencia):
            yt.leer_canal("clave", "UCcanal")

    def test_los_errores_no_ensenan_la_clave(self):
        err = urllib.error.HTTPError("https://x?key=CLAVE-SECRETA", 403, "quotaExceeded CLAVE-SECRETA", {}, None)
        with mock.patch("urllib.request.urlopen", side_effect=err), self.assertRaises(yt.Incidencia) as caso:
            yt.api("channels", "CLAVE-SECRETA", part="x")
        self.assertNotIn("CLAVE-SECRETA", str(caso.exception))
        self.assertIsNone(caso.exception.__cause__)


class Proceso(unittest.TestCase):
    def setUp(self):
        self.dir = tempfile.TemporaryDirectory()
        self.root = Path(self.dir.name)
        (self.root / "data/videos").mkdir(parents=True)
        self.previos = catalogo()
        self.escribir("data/episodios.json", self.previos)
        self.canal = {"subscribers": 1, "views": 1, "videos": 40, "handle": "somaprograma"}

    def tearDown(self):
        self.dir.cleanup()

    def escribir(self, ruta, datos):
        (self.root / ruta).write_text(json.dumps(datos, ensure_ascii=False), encoding="utf-8")

    def leer(self, ruta):
        return json.loads((self.root / ruta).read_text(encoding="utf-8"))

    def nuevos(self, menos=(), desc="0:00 Inicio\n1:00 Segundo\n2:00 Tercero"):
        return [{**{k: v for k, v in e.items() if k != "slug"}, "_descripcion": desc, "_miniaturas": {"medium": "u", "maxres": "u"}} for e in self.previos if e["id"] not in menos]

    def correr(self, nuevos, dia=HOY, imagen=b"i" * 2000):
        with mock.patch("builtins.print"):
            return yt.actualizar(nuevos, self.canal, self.root, dt.datetime(dia.year, dia.month, dia.day, tzinfo=dt.timezone.utc), bajar=lambda u: imagen)

    def test_la_transcripcion_de_un_retirado_se_borra_a_los_siete_dias(self):
        """El fallo de diciembre de 2026: un programa ocultado en YouTube volvía a la web con todo su texto."""
        self.escribir("data/videos/video-00003.json", {"id": "video-00003", "transcript": [[0, "lo que dijo el invitado"]]})
        self.correr(self.nuevos(menos={"video-00003"}))
        self.assertTrue((self.root / "data/videos/video-00003.json").exists(), "se guarda unos días por si vuelve")
        self.assertEqual(next(e for e in self.leer("data/episodios.json") if e["id"] == "video-00003")["estado"], "retirado")
        self.correr(self.nuevos(menos={"video-00003"}), HOY + dt.timedelta(days=8))
        self.assertFalse((self.root / "data/videos/video-00003.json").exists())
        self.assertFalse((self.root / "img/ep/video-00003.jpg").exists())
        self.assertNotIn("Programa número 3\"", (self.root / "data/episodios.json").read_text(encoding="utf-8"))
        self.assertNotIn("video-00003", self.leer("data/youtube.json")["videos"])

    def test_una_averia_no_escribe_nada(self):
        antes = (self.root / "data/episodios.json").read_bytes()
        with self.assertRaises(yt.Incidencia):
            self.correr([])
        self.assertEqual((self.root / "data/episodios.json").read_bytes(), antes)
        self.assertFalse((self.root / "data/youtube.json").exists())

    def test_descripcion_y_capitulos_sin_tocar_la_transcripcion(self):
        self.escribir("data/videos/video-00005.json", {"id": "video-00005", "transcript": [[0, "texto revisado"]], "transcript_source": "soma"})
        self.correr(self.nuevos())
        f = self.leer("data/videos/video-00005.json")
        self.assertEqual((f["transcript"], f["transcript_source"], len(f["chapters"])), ([[0, "texto revisado"]], "soma", 3))
        self.assertEqual(self.leer("data/videos/video-00006.json")["transcript"], [], "un programa nuevo entra sin transcripción: la aprueba una persona")

    def test_la_miniatura_nueva_sustituye_a_la_vieja(self):
        self.correr(self.nuevos(), imagen=b"a" * 2000)
        self.correr(self.nuevos(), imagen=b"b" * 2000)
        reciente = self.leer("data/episodios.json")[0]["id"]
        self.assertEqual((self.root / f"img/ep-hd/{reciente}.jpg").read_bytes()[:1], b"b")

    def test_sin_datos_internos_en_el_catalogo(self):
        self.correr(self.nuevos())
        self.assertFalse(any(k.startswith("_") for e in self.leer("data/episodios.json") for k in e))


class Capitulos(unittest.TestCase):
    def test_formatos_que_usais(self):
        casos = {
            "00:00 Uno\n01:30 Dos\n1:02:03 Tres": [[0, "Uno"], [90, "Dos"], [3723, "Tres"]],
            "00:00 - 01:47 | Intro\n01:48 - 02:42 | Dos\n03:00 – Tres": [[0, "Intro"], [108, "Dos"], [180, "Tres"]],
            "⏱️ 00:00 **Uno**\n• 02:00 — Dos\n(03:00) Tres": [[0, "Uno"], [120, "Dos"], [180, "Tres"]],
            "02:30 – Empieza\n05:00 – Sigue\n07:00 – Más": [[0, "Inicio"], [150, "Empieza"], [300, "Sigue"], [420, "Más"]],
        }
        for desc, bien in casos.items():
            self.assertEqual(yt.capitulos(desc, 5000), bien)

    def test_descarta_lo_que_no_vale(self):
        self.assertEqual(yt.capitulos("00:00 Uno\n00:XX Dos\n00:XX Tres", 5000), [], "índice sin rellenar")
        self.assertEqual(yt.capitulos("00:00 A\n01:00 B\n02:00 C\n99:00 Pasa del final", 600), [[0, "A"], [60, "B"], [120, "C"]])


if __name__ == "__main__":
    unittest.main()
