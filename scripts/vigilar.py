#!/usr/bin/env python3
"""SOMA: comprueba que la web, los formularios, el dominio y el correo siguen en su sitio. Solo lee; no cambia nada.

  python scripts/vigilar.py rapido    cada hora: web en línea, formularios y datos cerrados
  python scripts/vigilar.py completo  cada día: además dominio, certificado, registros DNS y datos al día. Guarda data/vigilancia.json
  python scripts/vigilar.py avisar    termina con error si «completo» encontró algo nuevo (así GitHub manda un correo)

Cada problema avisa una vez, y se recuerda si sigue (cada día en «rapido», cada 7 días en «completo»).
Los resultados son públicos: nunca se escriben datos personales, claves ni detalles internos.
"""
import datetime as dt
import http.client
import json
import socket
import ssl
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SITE = json.loads((ROOT / "site.json").read_text(encoding="utf-8"))
ESPERADO = json.loads((ROOT / "content/vigilancia.json").read_text(encoding="utf-8"))
DOMINIO = SITE["url"].removeprefix("https://")
AHORA = dt.datetime.now(dt.timezone.utc)


def pedir(url, datos=None, cabeceras=None, seguir=True):
    """(código, cabeceras, cuerpo). Un error HTTP no es una excepción: es una respuesta."""
    class NoSeguir(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *a):
            return None
    abridor = urllib.request.build_opener(*([] if seguir else [NoSeguir]))
    req = urllib.request.Request(url, data=None if datos is None else json.dumps(datos).encode(),
                                 headers={"User-Agent": "Mozilla/5.0 (vigilancia de somaprograma.com)", "Content-Type": "application/json", **(cabeceras or {})})
    try:
        with abridor.open(req, timeout=20) as r:
            return r.status, r.headers, r.read()
    except urllib.error.HTTPError as err:
        return err.code, err.headers, err.read()


def supabase(ruta, datos=None):
    return pedir(SITE["supabase_url"] + ruta, datos, {"apikey": SITE["supabase_key"]})


def dns(nombre, tipo):
    """Registros DNS públicos, vía DNS sobre HTTPS."""
    codigo, _, cuerpo = pedir(f"https://cloudflare-dns.com/dns-query?name={nombre}&type={tipo}", cabeceras={"accept": "application/dns-json"})
    if codigo != 200:
        raise OSError(f"DNS {codigo}")
    return sorted(r["data"].replace('" "', "").strip('"').rstrip(".").lower() for r in json.loads(cuerpo).get("Answer", []) if r["type"] == {"A": 1, "NS": 2, "MX": 15, "TXT": 16}[tipo])


# ---------- Comprobaciones: devuelven una lista de (nivel, problema). nivel: mal | ojo ----------

def web():
    for ruta, texto in (("/", b"SOMA"), ("/episodios/", b"arch-list"), ("/patrocinio/", b"data-table"), ("/sitemap.xml", b"<urlset")):
        codigo, _, cuerpo = pedir(SITE["url"] + ruta)
        if codigo != 200 or texto not in cuerpo:
            return [("mal", f"La página {ruta} no se ve bien (código {codigo}).")]
    return []


def formularios():
    codigo, _, cuerpo = supabase("/rest/v1/rpc/ping", {})
    return [] if codigo == 200 and cuerpo.strip() == b"1" else [("mal", f"La base de datos de los formularios no responde (código {codigo}). La web ofrece enviar por correo mientras tanto.")]


def datos_cerrados():
    """Nadie sin sesión puede leer solicitudes ni crearse una cuenta. Pide cero filas: aunque se abriera por error, aquí no llegaría
    ningún dato. El mensaje no dice qué falla, porque estos registros son públicos."""
    abiertas = any(supabase(f"/rest/v1/{t}?select=id&limit=0")[0] == 200 for t in ("mensajes", "patrocinios"))
    codigo, _, cuerpo = supabase("/auth/v1/settings")
    altas = codigo == 200 and not json.loads(cuerpo).get("disable_signup")
    return [("mal", "Hay que revisar hoy mismo la configuración de Supabase: EMERGENCIA.md del repositorio, apartado «Supabase».")] if abiertas or altas else []


def redirecciones():
    out = []
    for origen in (f"http://{DOMINIO}/", f"https://www.{DOMINIO}/"):
        codigo, cab, _ = pedir(origen, seguir=False)
        if codigo not in (301, 308) or not (cab.get("Location") or "").startswith(SITE["url"]):
            out.append(("ojo", f"{origen} no lleva a la web (código {codigo})."))
    return out


def certificado(info):
    with socket.create_connection((DOMINIO, 443), timeout=20) as s, ssl.create_default_context().wrap_socket(s, server_hostname=DOMINIO) as t:
        hasta = dt.datetime.strptime(t.getpeercert()["notAfter"], "%b %d %H:%M:%S %Y %Z").replace(tzinfo=dt.timezone.utc)
    info["certificado_caduca"] = hasta.date().isoformat()
    dias = (hasta - AHORA).days
    return [("mal", f"El certificado HTTPS caduca en {dias} días y no se ha renovado.")] if dias < 14 else []


def dominio(info):
    codigo, _, cuerpo = pedir(f"https://rdap.verisign.com/com/v1/domain/{DOMINIO}")
    if codigo != 200:
        return []
    d = json.loads(cuerpo)
    hasta = next(e["eventDate"] for e in d["events"] if e["eventAction"] == "expiration")[:10]
    info["dominio_caduca"] = hasta
    dias = (dt.date.fromisoformat(hasta) - AHORA.date()).days
    out = []
    if dias < 45:
        out.append(("mal" if dias < 21 else "ojo", f"El dominio caduca en {dias} días. Entra en el registrador y renuévalo."))
    if "client transfer prohibited" not in d.get("status", []):
        out.append(("ojo", "El dominio no está bloqueado contra traslados. Si no lo estáis trasladando vosotros, actívalo en el registrador."))
    return out


def registros():
    out = []
    for tipo, bien in ESPERADO["exactos"].items():
        hay = dns(DOMINIO, tipo)
        if hay != sorted(bien):
            out.append(("mal", f"Han cambiado los registros {tipo} del dominio. Si no habéis sido vosotros, entra ya en el registrador."))
    for nombre, trozo in ESPERADO["contienen"].items():
        if not any(trozo in x for x in dns(f"{nombre}.{DOMINIO}".removeprefix("@."), "TXT")):
            out.append(("ojo", f"Falta o ha cambiado el registro de correo «{nombre}»: los correos podrían ir a spam."))
    return out


def datos_al_dia():
    codigo, _, cuerpo = pedir(SITE["url"] + "/data/estado.json")
    if codigo != 200:
        return []  # versión de la web anterior a esta comprobación
    e, out = json.loads(cuerpo), []
    horas = {k: (AHORA - dt.datetime.fromisoformat(e[k])).total_seconds() / 3600 for k in ("generada", "youtube") if e.get(k)}
    if horas.get("generada", 0) > 24:
        out.append(("mal", f"La web no se publica desde hace {round(horas['generada'])} horas. Mira GitHub → Actions → Publicar web."))
    if horas.get("youtube", 0) > 96:
        out.append(("ojo", f"Los datos de YouTube no se actualizan desde hace {round(horas['youtube'] / 24)} días. Mira GitHub → Actions → Datos de YouTube."))
    return out


def canal():
    yt = json.loads((ROOT / "data/youtube.json").read_text(encoding="utf-8")) if (ROOT / "data/youtube.json").exists() else {}
    handle = (yt.get("channel") or {}).get("handle", "")
    return [("ojo", f"El canal de YouTube ahora se llama @{handle}. Cambia «youtube_handle» y su enlace en site.json.")] if handle and handle.lower() != SITE["youtube_handle"].lower() else []


# ---------- Proceso ----------

def revisar(pruebas, intentos=3, espera=20):
    """Repite lo que falla antes de darlo por malo: un corte de unos segundos no es una avería."""
    problemas = []
    for prueba in pruebas:
        for i in range(intentos):
            try:
                hallado = prueba()
            except (OSError, ValueError, KeyError, StopIteration, http.client.HTTPException) as err:
                hallado = [("ojo", f"No se ha podido comprobar «{getattr(prueba, '__name__', 'dominio').replace('_', ' ')}» ({err.__class__.__name__}).")]
            if not hallado or i == intentos - 1:
                break
            time.sleep(espera)
        problemas += hallado
    return problemas


def nuevos(problemas, avisados, cada):
    """Separa lo que hay que avisar ahora de lo ya avisado. Devuelve (textos nuevos, registro actualizado)."""
    ahora, registro, avisar = AHORA.isoformat(timespec="seconds"), {}, []
    for _, texto in problemas:
        clave = "".join(c for c in texto if not c.isdigit())  # «caduca en 40 días» y «en 39 días» son el mismo problema
        ultimo = avisados.get(clave)
        if ultimo and AHORA - dt.datetime.fromisoformat(ultimo) < cada:
            registro[clave] = ultimo
        else:
            registro[clave] = ahora
            avisar.append(texto)
    return avisar, registro


def leer(path):
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def main(modo):
    if modo == "rapido":
        estado = ROOT / ".vigilancia/estado.json"
        problemas = [p for p in revisar([web, formularios, datos_cerrados]) if p[0] == "mal"]
        avisar, registro = nuevos(problemas, leer(estado), dt.timedelta(hours=24))
        estado.parent.mkdir(exist_ok=True)
        estado.write_text(json.dumps(registro, ensure_ascii=False), encoding="utf-8")
        print("\n".join("PROBLEMA: " + t for _, t in problemas) or "Todo en línea.")
        return 1 if avisar else 0
    path = ROOT / "data/vigilancia.json"
    if modo == "avisar":
        pendientes = leer(path).get("avisar", [])
        print("\n".join("PROBLEMA: " + t for t in pendientes) or "Nada nuevo que avisar.")
        return 1 if pendientes else 0
    info = {}
    problemas = revisar([web, formularios, datos_cerrados, redirecciones, lambda: certificado(info), lambda: dominio(info), registros, datos_al_dia, canal])
    avisar, registro = nuevos(problemas, leer(path).get("avisados", {}), dt.timedelta(days=7))
    path.write_text(json.dumps({"fecha": AHORA.isoformat(timespec="seconds"), **info, "problemas": [{"nivel": n, "texto": t} for n, t in problemas],
                                "avisar": avisar, "avisados": registro}, ensure_ascii=False, indent=1, sort_keys=True) + "\n", encoding="utf-8")
    print("\n".join(f"[{n}] {t}" for n, t in problemas) or "Todo bien.", info)
    return 0


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("rapido", "completo", "avisar"):
        sys.exit(__doc__)
    sys.exit(main(sys.argv[1]))
