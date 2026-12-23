"""La copia de seguridad del panel se puede abrir y restaurar de verdad.

Recorre el camino completo con datos inventados: base con nuestros SQL y datos «difíciles» → panel_exportar() como
administradora → cifrado igual que admin.js → scripts/abrir-copia.html la descifra y genera el SQL → ese SQL se ejecuta
en una base vacía → la copia que sale de ahí es idéntica a la original. Después se ejecuta otra vez para comprobar que
restaurar dos veces no duplica nada.

Necesita SOMA_PSQL (como tests/test_bd.py) y Playwright con Chromium o Brave (como tests/test_navegador.py).
"""
import json
import re
import tempfile
import unittest
from pathlib import Path

from test_bd import PSQL, RAIZ, psql

try:
    import os
    from playwright.sync_api import sync_playwright
    from test_navegador import BRAVE

    def lanzar():
        pw = sync_playwright().start()
        ruta = os.environ.get("SOMA_NAVEGADOR") or (BRAVE if Path(BRAVE).exists() else None)
        return pw, pw.chromium.launch(**({"executable_path": ruta} if ruta else {"channel": "chrome"}))
except Exception:  # sin Playwright
    lanzar = None

DATOS = r"""
insert into privado.admins (email, rol) values ('jefa@ejemplo.test', 'admin') on conflict do nothing;
insert into public.temas_votacion (titulo, descripcion, activo) values ('¿Impuestos o robo?', 'Con «comillas» y ''apóstrofos''', true), ('Tema $copia$ raro', null, false);
insert into public.votos (tema_id, huella, creado) select id, 'h' || g, now() - (g || ' hours')::interval from public.temas_votacion, generate_series(1, 3) g;
insert into public.agenda (titulo, tipo, inicio, lugar, url) values ('Grabación en directo', 'directo', '2027-01-15 19:30', 'Barcelona', 'https://somaprograma.com/agenda/');
alter table public.mensajes disable trigger user;
alter table public.patrocinios disable trigger user;
insert into public.mensajes (tipo, motivo, nombre, email, mensaje, datos, mayor_edad, privacidad, nota)
values ('participa', 'Quiero ser uno de los 5', 'Persona Inventada', 'persona@ejemplo.test', E'Línea 1\nLínea 2 con emoji 🎙️ y $copia$ y $$', '{"postura": "liberal", "n": 3}', true, true, 'nota interna'),
       ('contacto', 'Prensa', 'Otra Persona', 'otra@ejemplo.test', '=SUMA(A1) parece una fórmula', '{}', null, true, '');
insert into public.patrocinios (nombre, empresa, email, modalidad, objetivo, mensaje, privacidad)
values ('Marca Inventada', 'Empresa «Uno»', 'marca@ejemplo.test', 'Mención', 'Ventas', 'Propuesta inventada', true);
update public.mensajes set borrado = now() where email = 'otra@ejemplo.test';
alter table public.mensajes enable trigger user;
alter table public.patrocinios enable trigger user;
insert into public.visitas (dia, ruta, origen, n) values (current_date, '/', 'google.com', 12), (current_date - 1, '/episodios/', '', 3);
insert into public.episodios_web (id, borrador, subtitulos, publicado, subtitulos_pub, publicado_por)
values ('abcdefghijk', '{"visible": false, "titulo": "Oculto"}', E'1\n00:00:01,000 --> 00:00:02,000\nHola', '{"visible": false}', null, 'jefa@ejemplo.test');
"""

EXPORTAR = """select pruebas_soy();
select public.panel_exportar()::jsonb::text;"""

SOY = """insert into privado.admins (email, rol) values ('jefa@ejemplo.test', 'admin') on conflict do nothing;
create or replace function public.pruebas_soy() returns void language plpgsql as $$
begin
  perform set_config('request.jwt.claims', '{"role": "authenticated", "email": "jefa@ejemplo.test"}', false);
end $$;"""

CIFRAR = Path(RAIZ / "admin.js").read_text(encoding="utf-8")


def montar(base):
    for orden in (f"drop database if exists {base} with (force)", f"create database {base}"):
        r = psql("postgres", orden)
        assert r.returncode == 0, r.stderr
    pasos = [RAIZ / "tests/bd/supabase_simulado.sql"] + sorted(p for p in (RAIZ / "supabase").glob("0*.sql") if "deshacer" not in p.name)
    for p in pasos:
        sql = re.sub(r"(?m)^create extension if not exists pg_(net|cron).*$", "", p.read_text(encoding="utf-8"))
        r = psql(base, sql)
        assert r.returncode == 0, f"{p.name}: {r.stderr[-600:]}"
    r = psql(base, SOY)
    assert r.returncode == 0, r.stderr


def exportar(base):
    r = psql(base, EXPORTAR)
    assert r.returncode == 0, r.stderr
    copia = json.loads(r.stdout.strip().splitlines()[-1])
    copia.pop("fecha")
    return copia


def funcion_cifrar():
    # La misma función que usa el panel, sacada de admin.js para no tener dos versiones
    ini = CIFRAR.index("  function b64(buf)")
    fin = CIFRAR.index("  function copiaForm(")
    return CIFRAR[ini:fin]


@unittest.skipUnless(PSQL and lanzar, "sin SOMA_PSQL o sin Playwright no se puede probar la copia")
class Copia(unittest.TestCase):
    def test_copia_cifrada_se_abre_y_se_restaura(self):
        montar("soma_copia_a")
        r = psql("soma_copia_a", DATOS)
        self.assertEqual(r.returncode, 0, r.stderr[-600:])
        original = exportar("soma_copia_a")
        self.assertEqual(len(original["tablas"]["mensajes"]), 2)
        self.assertEqual(len(original["tablas"]["votos"]), 6)

        frase = "una frase larga de prueba 🔑"
        with tempfile.TemporaryDirectory() as tmp:
            pw, nav = lanzar()
            try:
                pag = nav.new_page(accept_downloads=True)
                pag.goto((RAIZ / "scripts/abrir-copia.html").as_uri())
                cifrada = pag.evaluate("([codigo, texto, frase]) => { const f = new Function(codigo + '; return cifrar;')(); return f(texto, frase); }",
                                       [funcion_cifrar(), json.dumps({**original, "fecha": "2026-12-23T10:00:00Z"}), frase])
                archivo = Path(tmp) / "copia.json"
                archivo.write_text(cifrada, encoding="utf-8")

                # Con una frase equivocada no se abre
                pag.set_input_files("#archivo", str(archivo))
                pag.fill("#frase", "otra frase cualquiera")
                pag.click("#f [type=submit]")
                pag.wait_for_function("() => document.querySelector('#estado').className === 'mal'", timeout=60000)
                self.assertIn("no es correcta", pag.text_content("#estado"))

                pag.fill("#frase", frase)
                pag.click("#f [type=submit]")
                pag.wait_for_function("() => /Se abre bien/.test(document.querySelector('#estado').textContent)", timeout=60000)
                with pag.expect_download() as d:
                    pag.click("#sql")
                sql = Path(d.value.path()).read_text(encoding="utf-8")
                with pag.expect_download() as d:
                    pag.click("#csv")
                csv = Path(d.value.path()).read_text(encoding="utf-8-sig")
            finally:
                nav.close()
                pw.stop()

        self.assertIn("'=SUMA(A1)", csv, "la hoja de cálculo no debe ejecutar fórmulas")

        montar("soma_copia_b")
        for vez in (1, 2):  # restaurar dos veces no duplica nada
            r = psql("soma_copia_b", sql)
            self.assertEqual(r.returncode, 0, f"restauración {vez}: {r.stderr[-800:]}")
            restaurada = exportar("soma_copia_b")
            for tabla, filas in original["tablas"].items():
                self.assertEqual(restaurada["tablas"][tabla], filas, f"{tabla} no coincide tras restaurar {vez} vez/veces")

        # Lo que se añade después de restaurar sigue numerándose sin chocar
        r = psql("soma_copia_b", "insert into public.temas_votacion (titulo) values ('Nuevo tras restaurar') returning id;")
        self.assertEqual(r.returncode, 0, r.stderr)


if __name__ == "__main__":
    unittest.main()
