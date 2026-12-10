#!/usr/bin/env python3
"""Comprueba que todos los enlaces y recursos internos de _site existen. Sale con error si falta alguno."""
import re
import sys
from pathlib import Path

SITE = Path(__file__).resolve().parent.parent / "_site"
bad = []
for page in SITE.rglob("*.html"):
    text = page.read_text(encoding="utf-8")
    for url in re.findall(r'(?:href|src)="(/[^"#?]*)', text):
        if url.startswith("//"):
            continue
        target = SITE / url.lstrip("/")
        if url.endswith("/"):
            target = target / "index.html"
        if url == "/dossier/soma-dossier.pdf":
            continue  # se genera en GitHub Actions después de build.py (Chrome sin ventana)
        if not target.exists():
            bad.append(f"{page.relative_to(SITE)} → {url}")
    for fid in re.findall(r'href="#([\w-]+)"', text):
        if f'id="{fid}"' not in text:
            bad.append(f"{page.relative_to(SITE)} → #{fid} (ancla sin destino)")
if bad:
    print("Enlaces rotos:\n  " + "\n  ".join(sorted(set(bad))))
    sys.exit(1)
print("Enlaces internos correctos.")
