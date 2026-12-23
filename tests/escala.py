"""¿Aguanta la web con cientos de episodios? La genera con un catálogo inventado y mide tamaños y tiempos.

  python tests/escala.py 100 500 1000
Los episodios se inventan repitiendo la proporción real (30 % programas con transcripción, 70 % fragmentos). No toca _site.
"""
import gzip
import json
import random
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_web import RAIZ, generar  # noqa: E402


def inventar(total):
    reales = [json.loads(p.read_text(encoding="utf-8")) for p in sorted((RAIZ / "data/videos").glob("*.json"))]
    azar = random.Random(1)

    def preparar(d):
        eps = []
        for n in range(total):
            prog = n % 10 < 3
            r = azar.choice(reales)
            e = {"id": f"inv{n:08d}", "title": f"{r['title'][:70]} ({n})", "published": f"20{26 + n // 200}-{n // 17 % 12 + 1:02d}-{n % 28 + 1:02d}", "seconds": r["seconds"] if prog else 600,
                 "views": azar.randrange(500, 900000), "kind": "programa" if prog else "fragmento", "format": "especial" if prog else "", "slug": f"episodio-inventado-{n}"}
            eps.append(e)
            if prog:
                tr = r["transcript"][:]
                azar.shuffle(tr)
                (d / f"data/videos/{e['id']}.json").write_text(json.dumps({**r, "id": e["id"], "transcript": [[s, t] for (s, _), (_, t) in zip(r["transcript"], tr)]}), encoding="utf-8")
        # Los tres vídeos que las páginas nombran por su id tienen que existir
        fijos = [e for e in json.loads((d / "data/episodios.json").read_text(encoding="utf-8")) if e["id"] in ("hgm_R3h7EBw", "nuoqayea2zA") or e.get("format") == "1v5"]
        (d / "data/episodios.json").write_text(json.dumps(eps + fijos), encoding="utf-8")
    return preparar


def kb(p):
    datos = p.read_bytes()
    return f"{len(datos) / 1024:.0f} KB ({len(gzip.compress(datos, 6)) / 1024:.0f} comprimido)"


for total in [int(x) for x in sys.argv[1:]] or [100, 500, 1000]:
    with tempfile.TemporaryDirectory() as t:
        t0 = time.time()
        sitio = generar(Path(t) / "web", inventar(total))
        seg = time.time() - t0
        busc = sitio / "data/buscador"
        indices = sorted(busc.glob("i-*.json"), key=lambda p: p.stat().st_size)
        archivos = [p for p in sitio.rglob("*") if p.is_file()]
        print(f"\n{total} vídeos ({sum(1 for _ in busc.glob('t-*.json'))} con transcripción)")
        print(f"  generar la web: {seg:.0f} s · {len(archivos)} archivos · {sum(p.stat().st_size for p in archivos) / 1048576:.0f} MB")
        print(f"  página de episodios: {kb(sitio / 'episodios/index.html')} · portada: {kb(sitio / 'index.html')} · sitemap: {kb(sitio / 'sitemap.xml')}")
        print(f"  buscador: índice mayor {kb(indices[-1])}, mediano {kb(indices[len(indices) // 2])} · todo junto serían {sum(p.stat().st_size for p in busc.iterdir()) / 1048576:.0f} MB")
