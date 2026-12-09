# SOMA — Web

Web estática (HTML + CSS + JS, sin dependencias) de **SOMA — Una dosis de realidad en un mundo feliz**.

```
index.html              Página principal
privacidad/index.html   Aviso legal y privacidad
styles.css, b.css       Estilos
app.js                  Datos de YouTube, fichas, formulario
data/youtube.json       Cifras del canal (se regenera solo cada día)
scripts/update-youtube.mjs   Script que consulta la API de YouTube
.github/workflows/      Publicación automática y actualización diaria
```

## Probar en local

```bash
python3 -m http.server 8000   # y abre http://localhost:8000
```

## 1. Publicar en GitHub Pages

1. Sube este proyecto a un repositorio de GitHub (rama `main`).
2. En el repo: **Settings → Pages → Build and deployment → Source: GitHub Actions**.
3. Cada `push` a `main` publica la web (workflow *Publicar web*).

### Dominio propio (p. ej. `somaprograma.com`)

1. Crea un archivo `CNAME` en la raíz con solo el dominio: `somaprograma.com`.
2. En tu proveedor de dominio añade los registros DNS:
   - `A` para `@` → `185.199.108.153`, `185.199.109.153`, `185.199.110.153`, `185.199.111.153`
   - `CNAME` para `www` → `TU_USUARIO.github.io`
3. En **Settings → Pages** escribe el dominio y activa **Enforce HTTPS**.

## 2. Formulario de patrocinio (Supabase)

Las solicitudes se guardan en el proyecto de Supabase **soma-web**, tabla `patrocinios`.

- **Ver solicitudes:** Supabase → *Table Editor* → `patrocinios`.
- La web usa la clave pública (*publishable*), que está en `app.js`. La tabla solo
  permite **añadir** filas desde la web; leerlas requiere entrar en Supabase.
- El workflow *Mantener Supabase activo* llama cada hora a la función `ping()`
  para que el proyecto gratuito no se pause.
- Nunca pongas la clave secreta (`sb_secret_...`) en la web ni en el repositorio.

## 3. Datos de YouTube automáticos

Cada día el workflow *Datos de YouTube* actualiza `data/youtube.json`
(suscriptores, visualizaciones de los vídeos destacados y el último debate de más
de 3 minutos, que se reproduce en la portada) y vuelve a publicar la web.

1. En console.cloud.google.com crea un proyecto → **APIs y servicios → Biblioteca →
   YouTube Data API v3 → Habilitar**.
2. **Credenciales → Crear credenciales → Clave de API**. Restríngela a *YouTube Data API v3*.
3. En GitHub: **Settings → Secrets and variables → Actions → New repository secret**
   con nombre `YOUTUBE_API_KEY` y la clave como valor.
4. **Actions → Datos de YouTube → Run workflow** para lanzarlo la primera vez.

Para destacar otro vídeo en "Los más vistos", copia un bloque `<a class="ep">` en
`index.html`, cambia el ID y añade la miniatura en `img/ep/ID.jpg`
(`https://i.ytimg.com/vi/ID/maxresdefault.jpg`). El script detecta solo los `data-views`.

## 4. Aviso legal

Completa en `privacidad/index.html` los datos del titular: `[NOMBRE DEL TITULAR]`, `[NIF]` y `[DIRECCIÓN]`.
