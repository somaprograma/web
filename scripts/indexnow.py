"""Avisa a Bing (y con él a ChatGPT, Copilot, Yandex…) de las páginas nuevas, vía IndexNow.

Uso en la publicación:  python scripts/indexnow.py antes   → guarda el sitemap que hay en línea
                        python scripts/indexnow.py despues → envía las direcciones nuevas o con fecha cambiada
Sin cambios no envía nada. Nunca hace fallar la publicación."""
import json, pathlib, re, sys, urllib.request

ROOT = pathlib.Path(__file__).resolve().parent.parent
SITE = "https://somaprograma.com"
PREV = ROOT / "_sitemap_previo.xml"


def entries(xml):
    return dict(re.findall(r"<loc>([^<]+)</loc>(?:<lastmod>([^<]+)</lastmod>)?", xml))


def main(step):
    if step == "antes":
        try:
            PREV.write_text(urllib.request.urlopen(SITE + "/sitemap.xml", timeout=20).read().decode("utf-8"), encoding="utf-8")
        except Exception as e:
            print("No se pudo leer el sitemap publicado:", e)
        return
    key = (ROOT / "indexnow.key").read_text(encoding="utf-8").strip()
    old = entries(PREV.read_text(encoding="utf-8")) if PREV.exists() else None
    new = entries((ROOT / "_site" / "sitemap.xml").read_text(encoding="utf-8"))
    if old is None:
        print("Sin sitemap anterior: no se envía nada.")
        return
    urls = [u for u, m in new.items() if u not in old or (m and m != old[u])]
    if not urls:
        print("IndexNow: sin páginas nuevas.")
        return
    body = json.dumps({"host": "somaprograma.com", "key": key, "keyLocation": f"{SITE}/{key}.txt", "urlList": urls[:10000]}).encode()
    req = urllib.request.Request("https://api.indexnow.org/indexnow", data=body,
                                 headers={"Content-Type": "application/json; charset=utf-8"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r:
            print(f"IndexNow: {len(urls)} direcciones enviadas (HTTP {r.status}).")
    except Exception as e:
        print("IndexNow no respondió bien:", e)


if __name__ == "__main__":
    main(sys.argv[1] if len(sys.argv) > 1 else "")
