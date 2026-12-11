-- SOMA · Supabase · paso 3
-- Ejecutar UNA vez en Supabase → SQL Editor (proyecto soma-web).
-- Qué hace:
--   1. Tabla "mensajes" para los formularios de Participa y Contacto.
--   2. Aviso por email genérico para patrocinios y mensajes (sustituye al anterior).
--   3. Límite antispam: máx. 3 envíos por correo y hora, y 40 por hora en total por tabla.
--   4. Borrado automático de datos con más de 24 meses (lo que dice la política de privacidad).
-- Es seguro ejecutarlo dos veces: no duplica nada.

-- ---------- 1. Tabla de mensajes ----------
create table if not exists public.mensajes (
  id          bigint generated always as identity primary key,
  creado      timestamptz not null default now(),
  tipo        text not null check (tipo in ('participa', 'contacto')),
  motivo      text not null check (char_length(motivo) <= 120),
  nombre      text not null check (char_length(nombre) between 1 and 120),
  email       text not null check (char_length(email) <= 160 and email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  mensaje     text not null check (char_length(mensaje) between 10 and 3000),
  datos       jsonb not null default '{}'::jsonb check (jsonb_typeof(datos) = 'object' and pg_column_size(datos) <= 4000),
  mayor_edad  boolean,
  privacidad  boolean not null check (privacidad),
  constraint participa_mayor_edad check (tipo <> 'participa' or mayor_edad is true)
);

alter table public.mensajes enable row level security;
revoke all on public.mensajes from anon, authenticated;
grant insert (tipo, motivo, nombre, email, mensaje, datos, mayor_edad, privacidad) on public.mensajes to anon;
drop policy if exists "La web puede enviar mensajes" on public.mensajes;
create policy "La web puede enviar mensajes" on public.mensajes for insert to anon with check (true);

-- ---------- 2. Aviso por email (genérico) ----------
-- pg_net es la extensión que llama a Resend; sin ella el aviso falla en silencio (pasó el 11-dic-2026)
create extension if not exists pg_net;
create or replace function public.avisar_email() returns trigger
language plpgsql security definer set search_path = public, extensions
as $$
declare
  k text;
  fila jsonb := to_jsonb(new) - 'id' - 'creado';
  filas text := '';
  r record;
  asunto text;
begin
  select decrypted_secret into k from vault.decrypted_secrets where name = 'resend_api_key' limit 1;
  if k is null then return new; end if;

  for r in select key, value from jsonb_each(fila) loop
    filas := filas || '<tr><td style="padding:4px 12px 4px 0;color:#666;vertical-align:top"><b>' || esc_html(r.key) || '</b></td><td style="padding:4px 0">'
      || replace(esc_html(case jsonb_typeof(r.value)
           when 'string' then r.value #>> '{}'
           when 'boolean' then case when r.value::text = 'true' then 'Sí' else 'No' end
           when 'null' then ''
           else r.value::text end), E'\n', '<br>') || '</td></tr>';
  end loop;

  asunto := case
    when TG_TABLE_NAME = 'patrocinios' then 'Nueva solicitud de patrocinio: ' || coalesce(fila ->> 'empresa', '')
    when fila ->> 'tipo' = 'participa' then 'Quiere participar: ' || coalesce(fila ->> 'nombre', '') || ' · ' || coalesce(fila ->> 'motivo', '')
    else 'Nuevo mensaje de contacto: ' || coalesce(fila ->> 'motivo', '')
  end;

  perform net.http_post(
    url := 'https://api.resend.com/emails',
    headers := jsonb_build_object('Authorization', 'Bearer ' || k, 'Content-Type', 'application/json'),
    body := jsonb_build_object(
      'from', 'Web de SOMA <avisos@somaprograma.com>',
      'to', jsonb_build_array('equipoprogramasoma@gmail.com'),
      'reply_to', new.email,
      'subject', left(asunto, 180),
      'html', '<h2 style="font-family:Georgia,serif">' || esc_html(asunto) || '</h2><table style="font-family:Arial,sans-serif;font-size:14px">'
        || filas || '</table><p style="color:#888;font-family:Arial,sans-serif;font-size:13px">Responde a este correo para contestar directamente.</p>'
    )
  );
  return new;
exception when others then
  return new;  -- si el email falla, el mensaje se guarda igualmente
end $$;
revoke execute on function public.avisar_email() from public, anon, authenticated;

drop trigger if exists aviso_email on public.patrocinios;
create trigger aviso_email after insert on public.patrocinios
  for each row execute function public.avisar_email();
drop trigger if exists aviso_email on public.mensajes;
create trigger aviso_email after insert on public.mensajes
  for each row execute function public.avisar_email();
drop function if exists public.avisar_patrocinio();

-- ---------- 3. Límite antispam ----------
create index if not exists patrocinios_email_creado on public.patrocinios (email, creado);
create index if not exists mensajes_email_creado on public.mensajes (email, creado);

create or replace function public.limitar_envios() returns trigger
language plpgsql security definer set search_path = public
as $$
declare
  por_email int;
  total int;
begin
  execute format('select count(*) filter (where lower(email) = lower($1)), count(*) from public.%I where creado > now() - interval ''1 hour''', TG_TABLE_NAME)
    into por_email, total using new.email;
  if por_email >= 3 or total >= 40 then
    raise exception 'Demasiados envíos. Inténtalo más tarde.' using errcode = 'P0001';
  end if;
  return new;
end $$;
revoke execute on function public.limitar_envios() from public, anon, authenticated;

drop trigger if exists limite on public.patrocinios;
create trigger limite before insert on public.patrocinios
  for each row execute function public.limitar_envios();
drop trigger if exists limite on public.mensajes;
create trigger limite before insert on public.mensajes
  for each row execute function public.limitar_envios();

-- ---------- 4. Borrado automático a los 24 meses ----------
create extension if not exists pg_cron;
select cron.unschedule(jobid) from cron.job where jobname = 'borrar-datos-antiguos';
select cron.schedule('borrar-datos-antiguos', '17 4 1 * *', $$
  delete from public.patrocinios where creado < now() - interval '24 months';
  delete from public.mensajes    where creado < now() - interval '24 months';
$$);

-- Comprobación: debe devolver las dos tablas con sus triggers
select event_object_table as tabla, trigger_name, action_timing
from information_schema.triggers
where event_object_schema = 'public' order by 1, 2;
