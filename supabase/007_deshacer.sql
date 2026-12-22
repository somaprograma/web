-- SOMA · Supabase · volver atrás del paso 7. No borra ninguna solicitud, voto ni fecha.
-- Orden: 1) ejecuta este archivo  2) vuelve a ejecutar 003, 004, 005 y 006 (al final de 005 no hace falta tocar el correo).
-- Lo que estaba en la papelera vuelve a verse. Se conservan (sin usarse) el registro, los avisos y los datos de episodios.

select cron.unschedule(jobid) from cron.job where jobname in ('revisar-avisos', 'vaciar-papelera');
drop function if exists public.panel_mensajes(text, text, bigint);
drop function if exists public.panel_restaurar_mensaje(text, bigint);
drop function if exists public.panel_actividad();
drop function if exists public.panel_exportar();
drop function if exists public.panel_salud();
drop function if exists public.panel_episodios();
drop function if exists public.panel_episodio_guardar(text, jsonb, text, boolean);
drop function if exists public.episodios_publico();
drop function if exists public.episodio_subtitulos(text);
