"""Autoriza una vez el acceso de solo lectura a las estadísticas del canal y guarda los secretos en GitHub.

Uso:  python scripts/autorizar_youtube.py RUTA/client_secret_....json
- Abre el navegador: entra con la cuenta dueña del canal y elige el canal SOMA.
- Guarda YT_CLIENT_ID, YT_CLIENT_SECRET y YT_REFRESH_TOKEN como secretos del repositorio (con gh).
- No muestra ningún secreto por pantalla. Permiso: solo lectura de estadísticas (yt-analytics.readonly).
"""
import base64
import hashlib
import http.server
import json
import secrets
import subprocess
import sys
import urllib.parse
import urllib.request
import webbrowser

SCOPE = "https://www.googleapis.com/auth/yt-analytics.readonly"


def main(path):
    cfg = json.load(open(path, encoding="utf-8"))
    c = cfg.get("installed") or cfg.get("web")
    cid, csec = c["client_id"], c["client_secret"]

    verifier = secrets.token_urlsafe(64)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    state = secrets.token_urlsafe(16)
    result = {}

    class H(http.server.BaseHTTPRequestHandler):
        def do_GET(self):
            q = urllib.parse.parse_qs(urllib.parse.urlparse(self.path).query)
            if q.get("state", [""])[0] == state:
                result.update({k: v[0] for k, v in q.items()})
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.end_headers()
            ok = "code" in result
            self.wfile.write(("<h2>" + ("Listo. Ya puedes cerrar esta pestaña." if ok else "No se ha autorizado.") + "</h2>").encode())

        def log_message(self, *a):
            pass

    srv = http.server.HTTPServer(("127.0.0.1", 0), H)
    redirect = f"http://127.0.0.1:{srv.server_port}"
    url = "https://accounts.google.com/o/oauth2/v2/auth?" + urllib.parse.urlencode({
        "client_id": cid, "redirect_uri": redirect, "response_type": "code", "scope": SCOPE,
        "access_type": "offline", "prompt": "consent", "state": state,
        "code_challenge": challenge, "code_challenge_method": "S256",
    })
    print("Abriendo el navegador para autorizar… (si no se abre, copia esta dirección)\n" + url)
    webbrowser.open(url)
    while "code" not in result and "error" not in result:
        srv.handle_request()
    if "error" in result:
        sys.exit("Autorización cancelada: " + result["error"])

    body = urllib.parse.urlencode({
        "code": result["code"], "client_id": cid, "client_secret": csec, "redirect_uri": redirect,
        "grant_type": "authorization_code", "code_verifier": verifier,
    }).encode()
    with urllib.request.urlopen(urllib.request.Request("https://oauth2.googleapis.com/token", data=body), timeout=30) as r:
        tok = json.load(r)
    if "refresh_token" not in tok:
        sys.exit("Google no ha devuelto el permiso permanente. Vuelve a ejecutar el script.")

    # Comprobación: que el canal autorizado tenga datos
    req = urllib.request.Request(
        "https://youtubeanalytics.googleapis.com/v2/reports?ids=channel==MINE&metrics=views&startDate=2020-01-01&endDate=2030-01-01",
        headers={"Authorization": "Bearer " + tok["access_token"]})
    with urllib.request.urlopen(req, timeout=30) as r:
        rows = json.load(r).get("rows") or [[0]]
    print(f"Canal autorizado: {rows[0][0]:,} visualizaciones en total.".replace(",", "."))

    for name, val in (("YT_CLIENT_ID", cid), ("YT_CLIENT_SECRET", csec), ("YT_REFRESH_TOKEN", tok["refresh_token"])):
        subprocess.run(["gh", "secret", "set", name], input=val.encode(), check=True, capture_output=True)
        print("Secreto guardado en GitHub:", name)


if __name__ == "__main__":
    if len(sys.argv) != 2:
        sys.exit(__doc__)
    main(sys.argv[1])
