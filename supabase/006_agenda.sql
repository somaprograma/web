-- SOMA · Supabase · paso 6: agenda gestionable desde el panel (/admin/ → Agenda)
-- Ejecutar UNA vez en Supabase → SQL Editor, después del paso 5.
-- Qué hace:
--   1. Tabla "agenda" (grabaciones con público, directos, estrenos y eventos).
--   2. Función pública agenda_publica(): la usa la web al publicarse para pintar /agenda/ y los .ics.
--   3. Funciones del panel para añadir, editar y borrar fechas (solo administradores).
-- Es seguro ejecutarlo dos veces: no duplica nada.

create table if not exists public.agenda (
  id          bigint generated always as identity primary key,
  creado      timestamptz not null default now(),
  titulo      text not null check (char_length(titulo) between 3 and 140),
  tipo        text not null default 'grabacion' check (tipo in ('grabacion', 'directo', 'estreno', 'evento')),
  inicio      timestamp not null,               -- hora de Madrid, sin zona (la web la trata como hora local)
  horas       numeric(4,1) not null default 2 check (horas > 0 and horas <= 24),
  lugar       text not null default '' check (char_length(lugar) <= 200),
  descripcion text not null default '' check (char_length(descripcion) <= 600),
  url         text not null default '' check (url = '' or url ~ '^https://[^\s]+$'),
  cta         text not null default '' check (char_length(cta) <= 40),
  publicado   boolean not null default true
);
alter table public.agenda enable row level security;
revoke all on public.agenda from anon, authenticated;

-- Pública: solo fechas publicadas que no han terminado
create or replace function public.agenda_publica() returns json
language sql stable security definer set search_path = public
as $$
  select coalesce(json_agg(x order by x.inicio), '[]'::json) from (
    select id, titulo, tipo, to_char(inicio, 'YYYY-MM-DD"T"HH24:MI') as inicio, horas::float as horas,
           lugar, descripcion, url, cta
    from agenda
    where publicado and inicio + make_interval(mins => (horas * 60)::int) >= (now() at time zone 'Europe/Madrid')
  ) x;
$$;
revoke execute on function public.agenda_publica() from public;
grant execute on function public.agenda_publica() to anon, authenticated;

-- Panel
create or replace function public.panel_agenda() returns json
language plpgsql stable security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  return coalesce((select json_agg(x order by x.inicio desc) from (
    select id, titulo, tipo, to_char(inicio, 'YYYY-MM-DD"T"HH24:MI') as inicio, horas::float as horas,
           lugar, descripcion, url, cta, publicado,
           inicio + make_interval(mins => (horas * 60)::int) < (now() at time zone 'Europe/Madrid') as pasado
    from agenda order by inicio desc limit 200) x), '[]'::json);
end $$;

create or replace function public.panel_agenda_guardar(
  p_id bigint, p_titulo text, p_tipo text, p_inicio timestamp, p_horas numeric,
  p_lugar text, p_descripcion text, p_url text, p_cta text, p_publicado boolean)
returns bigint
language plpgsql security definer set search_path = public
as $$
declare nid bigint;
begin
  perform privado.exigir_admin();
  if p_id is null then
    insert into agenda (titulo, tipo, inicio, horas, lugar, descripcion, url, cta, publicado)
    values (trim(p_titulo), p_tipo, p_inicio, coalesce(p_horas, 2), trim(coalesce(p_lugar, '')),
            trim(coalesce(p_descripcion, '')), trim(coalesce(p_url, '')), trim(coalesce(p_cta, '')), coalesce(p_publicado, true))
    returning id into nid;
  else
    update agenda set titulo = trim(p_titulo), tipo = p_tipo, inicio = p_inicio, horas = coalesce(p_horas, 2),
           lugar = trim(coalesce(p_lugar, '')), descripcion = trim(coalesce(p_descripcion, '')),
           url = trim(coalesce(p_url, '')), cta = trim(coalesce(p_cta, '')), publicado = coalesce(p_publicado, true)
    where id = p_id returning id into nid;
  end if;
  return nid;
end $$;

create or replace function public.panel_agenda_borrar(p_id bigint) returns void
language plpgsql security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  delete from agenda where id = p_id;
end $$;

revoke execute on function public.panel_agenda() from public, anon;
revoke execute on function public.panel_agenda_guardar(bigint, text, text, timestamp, numeric, text, text, text, text, boolean) from public, anon;
revoke execute on function public.panel_agenda_borrar(bigint) from public, anon;
grant execute on function public.panel_agenda() to authenticated;
grant execute on function public.panel_agenda_guardar(bigint, text, text, timestamp, numeric, text, text, text, text, boolean) to authenticated;
grant execute on function public.panel_agenda_borrar(bigint) to authenticated;

-- Comprobación: debe devolver [] (todavía no hay fechas)
select public.agenda_publica();
