"""La vigilancia avisa cuando toca, una vez y sin dar pistas a quien lea los registros públicos. Sin red."""
import datetime as dt
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
import vigilar  # noqa: E402


class Vigilar(unittest.TestCase):
    def con(self, respuestas):
        """Sustituye la red: {trozo de la dirección: (código, cuerpo)}"""
        def pedir(url, datos=None, cabeceras=None, seguir=True):
            for trozo, (codigo, cuerpo) in respuestas.items():
                if trozo in url:
                    return codigo, {}, cuerpo if isinstance(cuerpo, bytes) else json.dumps(cuerpo).encode()
            raise OSError("sin respuesta preparada para " + url)
        return mock.patch.object(vigilar, "pedir", pedir)

    def test_avisa_una_vez_y_recuerda_a_los_siete_dias(self):
        p, semana = [("mal", "El dominio caduca en 40 días.")], dt.timedelta(days=7)
        avisar, reg = vigilar.nuevos(p, {}, semana)
        self.assertEqual(avisar, ["El dominio caduca en 40 días."])
        avisar, reg = vigilar.nuevos([("mal", "El dominio caduca en 39 días.")], reg, semana)
        self.assertEqual(avisar, [], "el mismo problema un día después no vuelve a avisar")
        viejo = {k: (vigilar.AHORA - dt.timedelta(days=8)).isoformat() for k in reg}
        self.assertEqual(len(vigilar.nuevos(p, viejo, semana)[0]), 1)
        self.assertEqual(vigilar.nuevos([], reg, semana)[1], {}, "si se arregla y vuelve a pasar, avisa otra vez")

    def test_datos_abiertos(self):
        cerrado = {"/rest/v1/": (401, {}), "/auth/v1/settings": (200, {"disable_signup": True})}
        with self.con(cerrado):
            self.assertEqual(vigilar.datos_cerrados(), [])
        for cambio in ({"/rest/v1/patrocinios": (200, [])}, {"/auth/v1/settings": (200, {"disable_signup": False})}):
            with self.con({**cambio, **cerrado, **cambio}):
                (nivel, texto), = vigilar.datos_cerrados()
            self.assertEqual(nivel, "mal")
            self.assertNotRegex(texto.lower(), "patrocinio|mensajes|leer|cuenta", "el registro es público: no se dice qué está abierto")

    def test_formularios_caidos(self):
        with self.con({"ping": (503, b"")}):
            self.assertEqual(vigilar.formularios()[0][0], "mal")
        with self.con({"ping": (200, b"1")}):
            self.assertEqual(vigilar.formularios(), [])

    def test_registros_cambiados(self):
        def dns(nombre, tipo):
            return sorted(vigilar.ESPERADO["exactos"][tipo]) if tipo != "TXT" else ["v=spf1 include:zohomail.eu ~all", "v=dmarc1; p=none", "k=rsa; p=abc"]
        with mock.patch.object(vigilar, "dns", dns):
            self.assertEqual(vigilar.registros(), [])
        with mock.patch.object(vigilar, "dns", lambda n, t: ["6.6.6.6"] if t == "A" else dns(n, t)):
            self.assertIn("registros A", vigilar.registros()[0][1])

    def test_dominio_a_punto_de_caducar(self):
        def rdap(dias, estado=("client transfer prohibited",)):
            fecha = (vigilar.AHORA + dt.timedelta(days=dias)).isoformat()
            return {"rdap": (200, {"events": [{"eventAction": "expiration", "eventDate": fecha}], "status": list(estado)})}
        for dias, nivel in ((200, None), (30, "ojo"), (5, "mal")):
            with self.con(rdap(dias)):
                r = vigilar.dominio({})
            self.assertEqual(r[0][0] if r else None, nivel)
        with self.con(rdap(200, estado=())):
            self.assertIn("traslados", vigilar.dominio({})[0][1])

    def test_un_corte_breve_no_es_una_averia(self):
        veces = iter([[("mal", "x")], []])
        with mock.patch("time.sleep"):
            self.assertEqual(vigilar.revisar([lambda: next(veces)]), [])


if __name__ == "__main__":
    unittest.main()
