"""Compara el rendimiento de una o dos versiones de la web en un móvil simulado (4G lenta y procesador 4 veces más lento).

  python tests/medir.py _site                       mide la versión generada
  python tests/medir.py CARPETA_ANTES _site         compara dos
Todo en local: no carga la web publicada. Las cifras sirven para comparar, no como valor absoluto. Necesita Playwright.
"""
import gzip
import http.server
import json
import os
import statistics
import sys
import threading
from pathlib import Path

from playwright.sync_api import sync_playwright

BRAVE = r"C:\Program Files\BraveSoftware\Brave-Browser\Application\brave.exe"
VECES = int(os.environ.get("VECES", 5))
OBSERVAR = """window.__l=0;window.__c=0;window.__t=0;
new PerformanceObserver(l=>{for(const e of l.getEntries())__l=e.startTime}).observe({type:'largest-contentful-paint',buffered:true});
new PerformanceObserver(l=>{for(const e of l.getEntries())if(!e.hadRecentInput)__c+=e.value}).observe({type:'layout-shift',buffered:true});
new PerformanceObserver(l=>{for(const e of l.getEntries())__t+=Math.max(0,e.duration-50)}).observe({type:'longtask',buffered:true});"""


def servir(carpeta):
    class H(http.server.SimpleHTTPRequestHandler):
        def __init__(self, *a, **k):
            super().__init__(*a, directory=str(carpeta), **k)

        def log_message(self, *a):
            pass

        def do_GET(self):
            p = Path(self.translate_path(self.path.split("?")[0]))
            p = p / "index.html" if p.is_dir() else p
            if not p.exists():
                return self.send_error(404)
            datos, tipo = p.read_bytes(), self.guess_type(str(p))
            comprimir = p.suffix in (".html", ".css", ".js", ".json", ".xml", ".txt")
            datos = gzip.compress(datos, 6) if comprimir else datos
            self.send_response(200)
            self.send_header("Content-Type", tipo)
            self.send_header("Content-Length", str(len(datos)))
            self.send_header("Cache-Control", "max-age=600")
            if comprimir:
                self.send_header("Content-Encoding", "gzip")
            self.end_headers()
            try:
                self.wfile.write(datos)
            except OSError:
                pass

    class S(http.server.ThreadingHTTPServer):
        daemon_threads = True

        def handle_error(self, *a):
            pass
    s = S(("127.0.0.1", 0), H)
    threading.Thread(target=s.serve_forever, daemon=True).start()
    return f"http://127.0.0.1:{s.server_port}"


def medir(nav, base, ruta, buscar=None):
    cx = nav.new_context(viewport={"width": 390, "height": 844}, device_scale_factor=2, is_mobile=True, has_touch=True)
    cx.route(lambda u: not u.startswith(base), lambda r: r.fulfill(status=200, content_type="application/json", body="[]"))
    pg = cx.new_page()
    c = cx.new_cdp_session(pg)
    c.send("Network.enable")
    c.send("Network.emulateNetworkConditions", {"offline": False, "latency": 150, "downloadThroughput": 1.6e6 / 8, "uploadThroughput": 750e3 / 8})
    c.send("Emulation.setCPUThrottlingRate", {"rate": 4})
    total, n = [0], [0]
    c.on("Network.loadingFinished", lambda e: (total.__setitem__(0, total[0] + e["encodedDataLength"]), n.__setitem__(0, n[0] + 1)))
    pg.add_init_script(OBSERVAR)
    pg.goto(base + ruta, wait_until="load")
    pg.wait_for_timeout(1500)
    fcp, lcp, cls, tbt = pg.evaluate("[performance.getEntriesByName('first-contentful-paint')[0]?.startTime||0,__l,__c,__t]")
    r = {"FCP ms": fcp, "LCP ms": lcp, "CLS": cls, "bloqueo ms": tbt, "KB": total[0] / 1024, "peticiones": n[0]}
    if buscar:
        antes = total[0]
        pg.evaluate("window.__t=0")
        t0 = pg.evaluate("performance.now()")
        pg.locator("#arch-q").press_sequentially(buscar, delay=90)
        pg.wait_for_selector(".said-moments a", timeout=60000)
        r = {"resultados ms": pg.evaluate("performance.now()") - t0 - 90 * len(buscar), "KB": (total[0] - antes) / 1024}
        pg.wait_for_timeout(600)
        r["bloqueo ms"] = pg.evaluate("__t")
    cx.close()
    return r


def main(carpetas):
    versiones = [(Path(c).name if len(carpetas) == 1 else ("antes", "ahora")[i], servir(c), Path(c)) for i, c in enumerate(carpetas)]
    eps = json.loads((versiones[-1][2] / "data/episodios.json").read_text(encoding="utf-8"))
    programa = f"/episodios/{next(e['slug'] for e in eps if e['kind'] == 'programa')}/"
    pruebas = [("Portada", "/", None), ("Episodios", "/episodios/", None), ("Un programa", programa, None), ("Participa", "/participa/", None),
               ("Patrocinio", "/patrocinio/", None), ("Buscar «impuestos»", "/episodios/", "impuestos")]
    with sync_playwright() as pw:
        exe = os.environ.get("SOMA_NAVEGADOR") or (BRAVE if Path(BRAVE).exists() else None)
        nav = pw.chromium.launch(**({"executable_path": exe} if exe else {"channel": "chrome"}))
        for nombre, ruta, buscar in pruebas:
            print(f"\n{nombre}")
            medir(nav, versiones[0][1], ruta)  # calentamiento: la primera carga siempre sale peor
            tandas = [[medir(nav, base, ruta, buscar) for _, base, _ in versiones] for _ in range(VECES)]  # intercaladas, para repartir el ruido
            for i, (etiqueta, _, _) in enumerate(versiones):
                filas = [t[i] for t in tandas]
                print(f"  {etiqueta:6}", " · ".join(f"{k} {statistics.median(f[k] for f in filas):.{2 if k == 'CLS' else 0}f}" for k in filas[0]))
        nav.close()


if __name__ == "__main__":
    if not 2 <= len(sys.argv) <= 3:
        sys.exit(__doc__)
    main(sys.argv[1:])
