# Manual de emergencia de la web de SOMA

Qué hacer cuando llega un aviso o algo deja de funcionar. Cada apartado empieza por lo más rápido.
Los avisos llegan como correo de GitHub («Run failed») desde **Latido** (cada hora) o **Datos de YouTube** (cada día).

Antes de nada: mira GitHub → **Actions**, abre la ejecución en rojo y lee el paso que ha fallado. El mensaje dice qué pasa.

## La web no se ve o se ve mal

1. Abre https://somaprograma.com en el móvil con datos (no con el wifi de casa). Si se ve, era algo pasajero.
2. GitHub → Actions → **Publicar web**: si la última está en rojo, ábrela y lee el error.
3. Si una publicación reciente la ha estropeado, **vuelve a la versión anterior**:
   Actions → Publicar web → **Run workflow** → en «version» pega el código del último commit bueno (lo ves en la pestaña *Code → commits*, siete letras y números) → Run.
4. Para que nada la vuelva a cambiar mientras lo arregláis, **congélala**:
   Settings → Secrets and variables → Actions → pestaña **Variables** → New variable → nombre `WEB_CONGELADA`, valor `1`.
   Mientras exista, la web solo se publica a mano. Para descongelar, borra la variable.

## Los formularios no funcionan («La base de datos de los formularios no responde»)

La web ya ofrece a la gente enviar por correo mientras tanto: no se pierde nada.

1. Entra en https://supabase.com/dashboard → proyecto de SOMA. Si pone **Paused**, pulsa **Restore**. El plan gratuito se pausa si pasa una semana sin uso; Latido lo evita, pero si Latido estuvo parado puede ocurrir.
2. Si pone que está activo, mira https://status.supabase.com: si hay una avería general, solo queda esperar.
3. Cuando vuelva, comprueba en el panel (somaprograma.com/admin → Salud) que no hay avisos atascados.

## Supabase («Hay que revisar hoy mismo la configuración de Supabase»)

Significa una de dos cosas, las dos importantes:

- **Alguien sin sesión puede leer solicitudes.** Supabase → SQL Editor → ejecuta otra vez `supabase/007_fiabilidad.sql` (es seguro repetirlo: vuelve a cerrar los permisos).
- **Cualquiera puede crearse una cuenta.** Supabase → Authentication → Sign In / Providers → desactiva **Allow new users to sign up**. Las personas del panel se añaden a mano.

Si no fuisteis vosotros quienes lo cambiasteis, cambia también la contraseña de la cuenta de Supabase y revisa quién tiene acceso (Organization → Members).

## El dominio o el certificado

- **«El dominio caduca en N días»**: entra en el registrador del dominio y renuévalo. Si caduca, la web y el correo dejan de funcionar.
- **«Han cambiado los registros del dominio»**: si no habéis tocado nada, entra ya en el registrador, cambia la contraseña y revisa los registros DNS. Alguien podría estar desviando la web o el correo.
- **«El certificado HTTPS caduca»**: GitHub lo renueva solo. Si no lo hace: Settings → Pages → quita y vuelve a poner el dominio `somaprograma.com`, y marca **Enforce HTTPS** cuando aparezca.

## No llegan los avisos de solicitudes por correo

1. Panel → **Salud**: dice cuántos avisos están pendientes o han fallado y el último error.
2. Si el error habla de la clave o del dominio, entra en Resend (el servicio que manda los correos) y comprueba que el dominio sigue verificado.
3. Las solicitudes no se pierden aunque falle el correo: están en el panel.

## YouTube («bajas masivas» o la web no se actualiza)

- Si se borraron u ocultaron muchos vídeos a propósito: Actions → **Datos de YouTube** → Run workflow → marca «Aceptar las bajas».
- Si no fue a propósito, no hagas nada en la web: la web conserva lo que había. Revisa el canal.
- «La web no se publica desde hace N horas»: Actions → Publicar web, lee el error. Si es Supabase, publica a mano marcando «Publicar aunque Supabase no responda».

## Restaurar los datos desde una copia

Las copias se descargan cifradas desde el panel → Salud. Para abrirlas, abre `scripts/abrir-copia.html` (descárgalo del repositorio) en el navegador, elige el archivo y escribe la frase.
Desde ahí puedes bajar las solicitudes en Excel o un SQL para restaurarlo todo: Supabase → SQL Editor → pega el SQL → Run. Ejecutarlo dos veces no duplica nada.
