"""El borrador que pasa del editor a la web. Todo es inventado."""
import copy
import json
import sys
import tempfile
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(RAIZ / "scripts"))
import borrador  # noqa: E402

BIEN = json.loads((RAIZ / "integracion/ejemplo.json").read_text(encoding="utf-8"))
EXCLUIDA = "Esta frase se quitó del vídeo, a petición del invitado"


class Borrador(unittest.TestCase):
    def con(self, **cambios):
        b = copy.deepcopy(BIEN)
        b.update(cambios)
        return b

    def errores(self, b):
        return " | ".join(borrador.comprobar(b)[0])

    def test_el_ejemplo_es_correcto(self):
        self.assertEqual(borrador.comprobar(BIEN)[0], [])

    def test_formato(self):
        self.assertIn("falta «titulo»", self.errores({k: v for k, v in BIEN.items() if k != "titulo"}))
        self.assertIn("sobra «ruta_original»", self.errores(self.con(ruta_original="C:/privado/grabacion.mp4")))
        self.assertIn("estado", self.errores(self.con(estado="publicado")), "el editor no puede dar nada por publicado")
        self.assertIn("version", self.errores(self.con(version=2)))
        self.assertIn("tipo incorrecto", self.errores(self.con(revision="3")))

    def test_lo_excluido_no_se_cuela_en_ningun_texto(self):
        srt = BIEN["transcripcion"]["srt"]
        partida = srt + "\n61\n00:09:50,000 --> 00:09:52,000\nEsta frase se quitó\n\n62\n00:09:52,000 --> 00:09:54,000\ndel vídeo a petición del invitado\n"
        casos = {"transcripción": self.con(transcripcion={"srt": partida}), "resumen": self.con(resumen=f"Resumen. {EXCLUIDA}."),
                 "título alternativo": self.con(titulos_alternativos=[EXCLUIDA.upper()]), "instagram": self.con(redes=[{"red": "instagram", "texto": EXCLUIDA}]),
                 "fragmento": self.con(fragmentos=[{"t_ini_s": 1, "t_fin_s": 5, "titulo": EXCLUIDA}]), "capítulo": self.con(capitulos=[{"t_s": 0, "titulo": EXCLUIDA}])}
        for donde, b in casos.items():
            self.assertIn("se decidió excluir", self.errores(b), donde)
        self.assertNotIn("petición del invitado", json.dumps(BIEN, ensure_ascii=False), "el archivo no contiene la frase excluida")

    def test_sin_cesion_firmada_no_se_publica(self):
        b = copy.deepcopy(BIEN)
        b["participantes"][0]["cesion_firmada"] = False
        self.assertIn("Persona Ejemplo", self.errores(b))

    def test_tiempos(self):
        self.assertIn("capítulos", self.errores(self.con(capitulos=[{"t_s": 0, "titulo": "Uno"}, {"t_s": 99999, "titulo": "Dos"}])))
        self.assertIn("fragmento", self.errores(self.con(fragmentos=[{"t_ini_s": 50, "t_fin_s": 40, "titulo": "Al revés"}])))

    def test_avisa_si_nadie_lo_ha_revisado(self):
        self.assertIn("nadie ha revisado", " ".join(borrador.comprobar(self.con(estado="generado"))[1]))

    def test_se_crea_desde_lo_que_genera_el_editor_sin_escribir_en_su_carpeta(self):
        with tempfile.TemporaryDirectory() as t:
            ep = Path(t) / "99 Debate Inventado"
            (ep / "montaje/subtitulos").mkdir(parents=True)
            (ep / "montaje/youtube.json").write_text(json.dumps({"titulos": ["Título uno", "Título dos"], "descripcion": "Resumen del episodio.\n\nCapítulos:\n0:00 Uno",
                                                                 "capitulos": [{"t_s": 0.0, "titulo": "Uno"}, {"t_s": 65.4, "titulo": "Dos"}], "etiquetas": ["a"]}), encoding="utf-8")
            (ep / "montaje/subtitulos/99 - Video completo.srt").write_text(BIEN["transcripcion"]["srt"], encoding="utf-8")
            antes = sorted((p.as_posix(), p.stat().st_mtime_ns) for p in ep.rglob("*"))
            b = borrador.crear(ep)
            self.assertEqual(antes, sorted((p.as_posix(), p.stat().st_mtime_ns) for p in ep.rglob("*")))
        self.assertEqual((b["ref"], b["titulo"], b["resumen"], b["capitulos"][1]["t_s"], b["estado"]), ("99-debate-inventado", "Título uno", "Resumen del episodio.", 65, "generado"))
        self.assertEqual(borrador.comprobar(b)[0], ["borrador.participantes: tiene 0 elementos"], "los participantes hay que ponerlos antes de publicar")
        b["participantes"] = BIEN["participantes"]
        self.assertEqual(borrador.comprobar(b)[0], [])


if __name__ == "__main__":
    unittest.main()
