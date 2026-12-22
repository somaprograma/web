"""Sirve _site en local con un Supabase de mentira, para probar formularios y panel sin tocar nada real.

Por defecto las respuestas son inventadas y los envíos se guardan en memoria. Con PGRST_URL reenvía las peticiones a un
PostgREST local (base de datos de prueba) para probar el recorrido completo.

A mano:  python tests/servidor.py 8000      → http://127.0.0.1:8000 (los envíos se ven en la terminal)
"""
import functools
import http.server
import json
import os
import re
import sys
import threading
import urllib.error
import urllib.request
from pathlib import Path

RAIZ = Path(__file__).resolve().parent.parent
SUPABASE = json.loads((RAIZ / "site.json").read_text(encoding="utf-8"))["supabase_url"]


class Servidor(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, sitio=RAIZ / "_site", puerto=0, pgrst=None):
        super().__init__(("127.0.0.1", puerto), functools.partial(Peticion, directory=str(sitio)))
        self.pgrst = pgrst or os.environ.get("PGRST_URL")
        self.modo = "normal"       # normal · caido (error 503) · limite (demasiados envíos)
        self.envios = []           # [(tabla, datos)]
        self.llamadas = []         # [(función, argumentos)]
        self.rutas = []            # todas las direcciones pedidas
        self.respuestas = {"temas_votacion": [], "agenda_publica": [], "contar_visita": None, "votar": []}

    @property
    def url(self):
        return f"http://127.0.0.1:{self.server_port}"

    def handle_error(self, *a):
        pass  # el navegador corta conexiones al cambiar de página: no es un fallo

    def arrancar(self):
        threading.Thread(target=self.serve_forever, daemon=True).start()
        return self


class Peticion(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def responder(self, codigo, datos=None):
        cuerpo = b"" if datos is None and codigo in (201, 204) else json.dumps(datos).encode()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)

    def do_GET(self):
        self.server.rutas.append(self.path)
        if self.path == "/__otra-web":  # hace de web ajena que intenta meter el panel en un marco
            cuerpo = b'<!doctype html><iframe src="/admin/" width="800" height="600"></iframe>'
            self.send_response(200)
            self.send_header("Content-Type", "text/html")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            return self.wfile.write(cuerpo)
        ruta = Path(self.translate_path(self.path.split("?")[0]))
        if ruta.is_dir():
            ruta = ruta / "index.html"
        if ruta.suffix == ".html" or not ruta.exists():
            existe = ruta.exists()
            html = (ruta if existe else Path(self.directory) / "404.html").read_text(encoding="utf-8")
            cuerpo = html.replace(SUPABASE, self.server.url).replace("; upgrade-insecure-requests", "").encode()
            self.send_response(200 if existe else 404)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(cuerpo)))
            self.end_headers()
            self.wfile.write(cuerpo)
        else:
            super().do_GET()

    def do_POST(self):
        crudo = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        datos = json.loads(crudo or b"null")
        s, ruta = self.server, self.path.split("?")[0]
        if s.modo == "caido":
            return self.responder(503, {"message": "caído"})
        if ruta.startswith("/auth/v1/"):
            return self.responder(200, {})
        m = re.fullmatch(r"/rest/v1/(rpc/)?(\w+)", ruta)
        if not m:
            return self.responder(404, {})
        (s.llamadas if m[1] else s.envios).append((m[2], datos))
        if __name__ == "__main__":
            print(m[2], json.dumps(datos, ensure_ascii=False))
        if s.pgrst:
            return self.reenviar(s.pgrst + "/" + (m[1] or "") + m[2], crudo)
        if not m[1]:
            if s.modo == "limite":
                return self.responder(400, {"code": "P0001", "message": "Demasiados envíos. Inténtalo más tarde."})
            return self.responder(201)
        if m[2] not in s.respuestas:
            return self.responder(404, {"code": "PGRST202", "message": "no existe"})
        r = s.respuestas[m[2]]
        self.responder(200, r(datos) if callable(r) else r)

    def reenviar(self, url, crudo):
        cab = {"Content-Type": "application/json", "cf-connecting-ip": self.headers.get("x-prueba-ip", "203.0.113.5")}
        for k in ("Authorization", "Prefer"):
            if self.headers.get(k):
                cab[k] = self.headers[k]
        try:
            with urllib.request.urlopen(urllib.request.Request(url, data=crudo or b"{}", headers=cab, method="POST"), timeout=30) as r:
                codigo, cuerpo = r.status, r.read()
        except urllib.error.HTTPError as err:
            codigo, cuerpo = err.code, err.read()
        self.send_response(codigo)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(cuerpo)))
        self.end_headers()
        self.wfile.write(cuerpo)


if __name__ == "__main__":
    srv = Servidor(puerto=int(sys.argv[1]) if len(sys.argv) > 1 else 8000)
    print("Web de prueba en", srv.url, "· Ctrl+C para parar")
    srv.serve_forever()
