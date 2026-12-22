-- SOMA · Supabase · paso 5: panel privado (somaprograma.com/admin/)
-- Ejecutar UNA vez en Supabase → SQL Editor, después de los pasos 3 y 4.
-- Qué hace:
--   1. Lista de administradores (solo esos correos pueden ver o tocar nada desde el panel).
--   2. Estado y nota en cada mensaje/solicitud (nuevo, contactado, seleccionado, descartado).
--   3. Funciones del panel: resumen, temas de votación, visitas, mensajes y patrocinios.
-- Es seguro ejecutarlo dos veces: no duplica nada.
--
-- IMPORTANTE: al final hay una línea para añadir tu correo. Cámbiala antes de ejecutar.
-- (El correo no se guarda en GitHub: solo en la base de datos.)

-- ---------- 1. Administradores ----------
create schema if not exists privado;
revoke all on schema privado from public, anon, authenticated;
create table if not exists privado.admins (email text primary key check (email = lower(email)));

create or replace function public.es_admin() returns boolean
language sql stable security definer set search_path = public
as $$
  select coalesce((auth.jwt() ->> 'role') = 'authenticated', false)
     and exists (select 1 from privado.admins a where a.email = lower(auth.jwt() ->> 'email'));
$$;
revoke execute on function public.es_admin() from public, anon;
grant execute on function public.es_admin() to authenticated;

create or replace function privado.exigir_admin() returns void
language plpgsql stable security definer set search_path = public
as $$
begin
  if not public.es_admin() then
    raise exception 'No autorizado' using errcode = '42501';
  end if;
end $$;
revoke execute on function privado.exigir_admin() from public, anon, authenticated;

-- ---------- 2. Estado y nota ----------
alter table public.mensajes    add column if not exists estado text not null default 'nuevo';
alter table public.mensajes    add column if not exists nota   text not null default '';
alter table public.patrocinios add column if not exists estado text not null default 'nuevo';
alter table public.patrocinios add column if not exists nota   text not null default '';
do $$ begin
  alter table public.mensajes add constraint mensajes_estado check (estado in ('nuevo','contactado','seleccionado','descartado'));
exception when duplicate_object then null; end $$;
do $$ begin
  alter table public.patrocinios add constraint patrocinios_estado check (estado in ('nuevo','contactado','seleccionado','descartado'));
exception when duplicate_object then null; end $$;
do $$ begin
  alter table public.mensajes add constraint mensajes_nota check (char_length(nota) <= 2000);
exception when duplicate_object then null; end $$;
do $$ begin
  alter table public.patrocinios add constraint patrocinios_nota check (char_length(nota) <= 2000);
exception when duplicate_object then null; end $$;

-- ---------- 3. Funciones del panel ----------
-- Todas comprueban que quien llama es administrador. A "anon" (la web pública) no se le da acceso.

create or replace function public.panel_resumen() returns json
language plpgsql stable security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  return json_build_object(
    'participa_nuevos', (select count(*) from mensajes where tipo = 'participa' and estado = 'nuevo'),
    'contacto_nuevos',  (select count(*) from mensajes where tipo = 'contacto' and estado = 'nuevo'),
    'patrocinio_nuevos',(select count(*) from patrocinios where estado = 'nuevo'),
    'visitas_7',  (select coalesce(sum(n), 0) from visitas where dia > current_date - 7),
    'visitas_30', (select coalesce(sum(n), 0) from visitas where dia > current_date - 30),
    'votos_30',   (select count(*) from votos where creado > now() - interval '30 days')
  );
end $$;

create or replace function public.panel_temas() returns json
language plpgsql stable security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  return coalesce((
    select json_agg(x order by x.activo desc, x.votos desc, x.orden, x.id) from (
      select t.id, t.titulo, coalesce(t.descripcion, '') as descripcion, t.activo, t.orden, t.creado,
             count(v.id) as votos,
             count(v.id) filter (where v.creado > now() - interval '7 days') as votos_7
      from temas_votacion t left join votos v on v.tema_id = t.id
      group by t.id
    ) x), '[]'::json);
end $$;

create or replace function public.panel_tema_guardar(p_id bigint, p_titulo text, p_descripcion text, p_activo boolean, p_orden int default 0)
returns bigint
language plpgsql security definer set search_path = public
as $$
declare nid bigint;
begin
  perform privado.exigir_admin();
  if p_id is null then
    insert into temas_votacion (titulo, descripcion, activo, orden)
    values (trim(p_titulo), nullif(trim(coalesce(p_descripcion, '')), ''), coalesce(p_activo, true), coalesce(p_orden, 0))
    returning id into nid;
  else
    update temas_votacion set titulo = trim(p_titulo), descripcion = nullif(trim(coalesce(p_descripcion, '')), ''),
           activo = coalesce(p_activo, activo), orden = coalesce(p_orden, orden)
    where id = p_id returning id into nid;
  end if;
  return nid;
end $$;

create or replace function public.panel_tema_borrar(p_id bigint) returns void
language plpgsql security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  delete from temas_votacion where id = p_id;
end $$;

create or replace function public.panel_visitas(p_dias int default 30) returns json
language plpgsql stable security definer set search_path = public
as $$
declare d int := least(greatest(coalesce(p_dias, 30), 1), 400);
begin
  perform privado.exigir_admin();
  return json_build_object(
    'dias', d,
    'total', (select coalesce(sum(n), 0) from visitas where dia > current_date - d),
    'por_dia', coalesce((select json_agg(x order by x.dia) from (
        select g::date as dia, coalesce(sum(v.n), 0) as n
        from generate_series(current_date - (d - 1), current_date, interval '1 day') g
        left join visitas v on v.dia = g::date group by g) x), '[]'::json),
    'rutas', coalesce((select json_agg(x) from (
        select ruta, sum(n) as n from visitas where dia > current_date - d
        group by ruta order by 2 desc limit 50) x), '[]'::json),
    'origenes', coalesce((select json_agg(x) from (
        select coalesce(nullif(origen, ''), '(directo)') as origen, sum(n) as n from visitas where dia > current_date - d
        group by 1 order by 2 desc limit 30) x), '[]'::json)
  );
end $$;

-- p_tipo: 'participa', 'contacto' o 'patrocinio'
create or replace function public.panel_mensajes(p_tipo text, p_estado text default null) returns json
language plpgsql stable security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then
    return coalesce((select json_agg(x order by x.creado desc) from (
      select id, creado, estado, nota, nombre, email, mensaje,
             json_build_object('empresa', empresa, 'web', web, 'modalidad', modalidad, 'objetivo', objetivo,
                               'presupuesto', presupuesto, 'novedades', novedades) as datos, null::text as motivo
      from patrocinios where p_estado is null or estado = p_estado
      order by creado desc limit 300) x), '[]'::json);
  end if;
  return coalesce((select json_agg(x order by x.creado desc) from (
    select id, creado, estado, nota, nombre, email, mensaje, datos, motivo
    from mensajes where tipo = p_tipo and (p_estado is null or estado = p_estado)
    order by creado desc limit 300) x), '[]'::json);
end $$;

create or replace function public.panel_marcar(p_tipo text, p_id bigint, p_estado text, p_nota text) returns void
language plpgsql security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then
    update patrocinios set estado = p_estado, nota = left(coalesce(p_nota, ''), 2000) where id = p_id;
  else
    update mensajes set estado = p_estado, nota = left(coalesce(p_nota, ''), 2000) where id = p_id;
  end if;
end $$;

create or replace function public.panel_borrar_mensaje(p_tipo text, p_id bigint) returns void
language plpgsql security definer set search_path = public
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then delete from patrocinios where id = p_id;
  else delete from mensajes where id = p_id; end if;
end $$;

do $$
declare f text;
begin
  foreach f in array array[
    'panel_resumen()', 'panel_temas()', 'panel_tema_guardar(bigint, text, text, boolean, int)',
    'panel_tema_borrar(bigint)', 'panel_visitas(int)', 'panel_mensajes(text, text)',
    'panel_marcar(text, bigint, text, text)', 'panel_borrar_mensaje(text, bigint)'] loop
    execute format('revoke execute on function public.%s from public, anon', f);
    execute format('grant execute on function public.%s to authenticated', f);
  end loop;
end $$;

-- ---------- 4. Tu correo (CÁMBIALO antes de ejecutar) ----------
-- Puedes añadir más personas del equipo repitiendo la línea con otro correo.
-- (Si se deja sin cambiar, no añade a nadie.)
insert into privado.admins (email)
select lower(correo) from (values ('TU_CORREO@ejemplo.com')) x(correo) where correo !~ '^TU.CORREO@' on conflict do nothing;

-- Comprobación: debe salir tu correo
select * from privado.admins;
