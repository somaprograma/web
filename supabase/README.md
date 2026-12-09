# Supabase (proyecto `soma-web`)

Scripts SQL de la base de datos, en orden. Se ejecutan a mano en **Supabase → SQL Editor**.

| Archivo | Estado | Qué hace |
|---|---|---|
| `001_patrocinios.sql` | ✅ ejecutado (9-dic-2026) | Tabla `patrocinios`, permisos (la web solo puede añadir) y función `ping()` |
| `002_avisos.sql` | ✅ ejecutado (9-dic-2026) | Aviso por email con Resend (la clave está en Vault como `resend_api_key`) |
| `003_mensajes_limites_retencion.sql` | ⏳ pendiente | Tabla `mensajes` (Participa y Contacto), aviso genérico, límite antispam y borrado a 24 meses |

Nunca pongas claves secretas en estos archivos: el repositorio es público.
La clave `sb_publishable_...` que usa la web sí es pública por diseño.
