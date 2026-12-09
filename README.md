# Web de SOMA · somaprograma.com

Web estática generada con Python (sin dependencias) y publicada en GitHub Pages.

## Cómo está organizada

| Carpeta / archivo | Qué contiene | ¿Quién lo edita? |
|---|---|---|
| `site.json` | Nombre, menú, redes, cifras de la portada, Supabase | A mano |
| `content/equipo.json` | Presentadores: bio, foto, redes | A mano |
| `content/apoyo.json` | Vías de apoyo (Patreon, miembros, tienda…) y su estado | A mano |
| `content/patrocinio.json` | Cifras para marcas, modalidades y logos de patrocinadores | A mano |
| `content/episodios-extra.json` | Vídeos antiguos que quieras forzar en el archivo | A mano |
| `data/episodios.json`, `data/youtube.json`, `img/ep/` | Archivo de vídeos, cifras y miniaturas | Automático (cada día) |
| `src/pages/*.html` | Una página por archivo | A mano |
| `src/partials/*.html` | Piezas comunes (formularios, formatos, titular legal) | A mano |
| `src/layout.html` | Cabecera, pie y metadatos comunes | A mano |
| `styles.css`, `b.css`, `site.css`, `app.js`, `fonts/` | Diseño e interacción | A mano |
| `supabase/*.sql` | Base de datos de los formularios | A mano (SQL Editor) |
| `build.py` | Genera `_site/` | — |
| `scripts/youtube.py` | Actualiza los datos de YouTube | Automático |

### Cambios habituales
- **Activar una vía de apoyo** (p. ej. miembros del canal): en `content/apoyo.json` pon su `url` y cambia `status` a `activo`.
- **Añadir un patrocinador**: en `content/patrocinio.json`, dentro de `sponsors`, añade `{"name": "...", "url": "...", "logo": "/img/sponsors/marca.png", "line": "..."}` y sube el logo a `img/sponsors/`.
- **Cambiar cifras de la portada**: `site.json` → `stats`.
- **Página nueva**: crea `src/pages/nombre.html` con su cabecera `---` (title, description) y aparecerá en `/nombre/`.

### Probar en tu ordenador
```
python scripts/youtube.py     # opcional: refresca episodios
python build.py               # genera _site/
python -m http.server -d _site 8000   # abre http://localhost:8000
```

## Automatizaciones (GitHub Actions)
- **Publicar web**: en cada cambio en `main` genera la web, comprueba enlaces y publica.
- **Datos de YouTube**: cada día a las 05:17 UTC. Con el secreto `YOUTUBE_API_KEY` trae el archivo completo; sin él, los ~30 últimos vídeos.
- **Mantener Supabase activo**: visita cada hora para que el proyecto gratuito no se pause.
- **Dependabot**: propone actualizar las acciones cada mes.

## Formularios
Patrocinio → tabla `patrocinios`; Participa y Contacto → tabla `mensajes` (Supabase, UE).
Cada envío manda un aviso a equipoprogramasoma@gmail.com desde avisos@somaprograma.com (Resend).
La web solo puede **añadir** filas; para leerlas: Supabase → Table Editor. Ver `supabase/README.md`.

## Seguridad y privacidad
Sin cookies, sin analítica, sin recursos de terceros (fuentes y miniaturas propias), CSP estricta,
acciones de GitHub fijadas por hash. Avisos de vulnerabilidades: `/.well-known/security.txt`.
Nunca subas claves secretas: el repositorio es público.
