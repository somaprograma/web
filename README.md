# Web de SOMA · somaprograma.com

Web estática generada con Python (sin dependencias) y publicada en GitHub Pages.

> Si algo falla o llega un aviso de GitHub, abre [EMERGENCIA.md](EMERGENCIA.md).

## Cómo está organizada

| Carpeta / archivo | Qué contiene | ¿Quién lo edita? |
|---|---|---|
| `site.json` | Nombre, menú, redes, cifras de la portada, Supabase | A mano |
| `content/equipo.json` | Presentadores: bio, foto, redes | A mano |
| `content/apoyo.json` | Vías de apoyo (Patreon, miembros, tienda…) y su estado | A mano |
| `content/patrocinio.json` | Cifras para marcas, modalidades y logos de patrocinadores | A mano |
| `content/episodios-extra.json` | Vídeos antiguos que quieras forzar en el archivo | A mano |
| `content/temas.json` | Temas (`/temas/…`): nombre, intro, palabras clave; `incluir`/`excluir` corrigen a mano | A mano |
| `content/invitados.json` | Invitados (`/invitados/…`): nombre, cargo, nombres con los que aparece | A mano |
| Panel → Agenda (tabla Supabase `agenda`) | Próximas grabaciones, directos y estrenos (`/agenda/`). La web las recoge al publicarse (cada 3 h). `content/agenda.json` sigue valiendo como alternativa | Panel |
| `data/videos/<id>.json` | Descripción, capítulos y transcripción de cada programa (40 min o más) | `scripts/archivo.py` |
| `data/episodios.json`, `data/youtube.json`, `img/ep/` | Archivo de vídeos, cifras y miniaturas | Automático (cada día) |
| `src/pages/*.html` | Una página por archivo | A mano |
| `src/partials/*.html` | Piezas comunes (formularios, formatos, titular legal) | A mano |
| `src/layout.html` | Cabecera, pie y metadatos comunes | A mano |
| `styles.css`, `b.css`, `site.css`, `app.js`, `fonts/` | Diseño e interacción | A mano |
| `supabase/*.sql` | Base de datos de los formularios | A mano (SQL Editor) |
| `build.py` | Genera `_site/` | — |
| `scripts/youtube.py` | Actualiza los datos de YouTube | Automático |
| `scripts/archivo.py` | Descarga transcripciones y fechas exactas (necesita yt-dlp) | Automático o en local |

### Cambios habituales
- **Activar una vía de apoyo** (p. ej. miembros del canal): en `content/apoyo.json` pon su `url` y cambia `status` a `activo`. Con `patreon` y `substack` vuelven también sus enlaces del pie y el formulario de la newsletter.
- **Añadir un patrocinador**: en `content/patrocinio.json`, dentro de `sponsors`, añade `{"name": "...", "url": "...", "logo": "/img/sponsors/marca.png", "line": "..."}` y sube el logo a `img/sponsors/`.
- **Cambiar cifras de la portada**: `site.json` → `stats`.
- **Añadir una fecha a la agenda**: en `content/agenda.json` añade
  `{"inicio": "2027-01-20T19:00", "horas": 2, "tipo": "grabacion", "titulo": "...", "lugar": "...", "descripcion": "...", "url": "https://entradas…", "cta": "Conseguir entrada"}`
  (`tipo`: grabacion, directo, estreno o evento). Desaparece sola cuando pasa.
- **Votación**: en Supabase → Table Editor → `temas_votacion`, añade filas (`titulo`, `descripcion`, `activo`). Desactiva con `activo = false`.
- **Tema mal clasificado**: en `content/temas.json` añade el id del vídeo a `excluir` (o a `incluir`).
- **Ver visitas**: Supabase → SQL Editor → `select * from visitas_30_dias;` (y `origenes_30_dias`).
- **Ver candidaturas ordenadas**: Supabase → Table Editor → vista `casting`.
- **Página nueva**: crea `src/pages/nombre.html` con su cabecera `---` (title, description) y aparecerá en `/nombre/`.

### Probar en tu ordenador
```
python scripts/youtube.py     # opcional: refresca episodios
pip install -r scripts/requirements-archivo.txt && python scripts/archivo.py   # opcional: transcripciones nuevas
python build.py               # genera _site/
python -m http.server -d _site 8000   # abre http://localhost:8000
```

## Automatizaciones (GitHub Actions)
- **Publicar web**: en cada cambio en `main` genera la web, comprueba enlaces y publica.
- **Datos de YouTube**: cada día a las 05:17 UTC. Con el secreto `YOUTUBE_API_KEY` trae el archivo completo; sin él, los ~30 últimos vídeos.
  Después intenta bajar la transcripción de los programas nuevos. Si YouTube bloquea a GitHub, lánzalo en local (arriba).
- **PDF del dosier**: al publicar, Chrome genera `/dossier/soma-dossier.pdf` desde la página `/dossier/`.
- **Mantener Supabase activo**: visita cada hora para que el proyecto gratuito no se pause.
- **Dependabot**: propone actualizar las acciones cada mes.

## Formularios
Patrocinio → tabla `patrocinios`; Participa y Contacto → tabla `mensajes` (Supabase, UE).
Cada envío manda un aviso a equipoprogramasoma@gmail.com desde avisos@somaprograma.com (Resend).
La web solo puede **añadir** filas; para leerlas: Supabase → Table Editor. Ver `supabase/README.md`.

## Seguridad y privacidad
Sin cookies, sin nada guardado en el navegador, contador de visitas propio y anónimo (sin IP; respeta DNT/GPC), sin recursos de terceros (fuentes y miniaturas propias), CSP estricta,
acciones de GitHub fijadas por hash. Avisos de vulnerabilidades: `/.well-known/security.txt`.
Nunca subas claves secretas: el repositorio es público.

## Panel privado (/admin/)
Entrada con enlace al correo (Supabase Auth). Solo funciona para los correos de `privado.admins` (ver `supabase/005_panel.sql`).
Desde ahí: agenda, temas de votación, candidaturas de Participa (con estado y nota), mensajes de contacto, patrocinios y visitas.
