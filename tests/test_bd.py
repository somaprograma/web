"""Monta la base de datos desde cero con nuestros SQL (001 a 007) y pasa tests/bd/pruebas.sql.

Necesita un Postgres de prueba. Se indica con SOMA_PSQL, el comando para conectarse como superusuario:
  SOMA_PSQL="psql -h localhost -U postgres"
Sin esa variable se omite. Nunca apuntes a Supabase: crea y borra una base llamada soma_prueba.
"""
import os
import re
import shlex
import subprocess
import unittest
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
PSQL = shlex.split(os.environ.get("SOMA_PSQL", ""))


def psql(base, sql):
    return subprocess.run([*PSQL, "-d", base, "-q", "-At", "-v", "ON_ERROR_STOP=1"], input=sql, capture_output=True, encoding="utf-8",
                          env={**os.environ, "PGCLIENTENCODING": "UTF8"})


@unittest.skipUnless(PSQL, "sin SOMA_PSQL no hay base de datos de prueba")
class BaseDeDatos(unittest.TestCase):
    def montar(self, *extra):
        for orden in ("drop database if exists soma_prueba with (force)", "create database soma_prueba"):
            r = psql("postgres", orden)
            self.assertEqual(r.returncode, 0, r.stderr)
        pasos = [RAIZ / "tests/bd/supabase_simulado.sql"] + sorted(p for p in (RAIZ / "supabase").glob("0*.sql") if "deshacer" not in p.name)
        for p in [*pasos, *extra]:
            # pg_net y pg_cron solo existen en Supabase: se usan los simulados
            sql = re.sub(r"(?m)^create extension if not exists pg_(net|cron).*$", "", p.read_text(encoding="utf-8"))
            r = psql("soma_prueba", sql)
            self.assertEqual(r.returncode, 0, f"{p.name}: {r.stderr[-600:]}")

    def test_permisos_avisos_y_limites(self):
        self.montar()
        r = psql("soma_prueba", (RAIZ / "tests/bd/pruebas.sql").read_text(encoding="utf-8"))
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        self.assertIn("TODAS LAS PRUEBAS DE LA BASE DE DATOS CORRECTAS", r.stdout)

    def test_se_puede_repetir_y_deshacer(self):
        s = RAIZ / "supabase"
        self.montar(s / "007_fiabilidad.sql", s / "007_deshacer.sql", *(next(s.glob(f"{n}_*.sql")) for n in ("003", "004", "005", "006")))


if __name__ == "__main__":
    unittest.main()
