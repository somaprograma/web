-- SOMA · Supabase · paso 4
-- Ejecutar UNA vez en Supabase → SQL Editor (proyecto soma-web), después del paso 3.
-- Qué hace:
--   1. Votación de temas (página /vota/): tabla de temas que gestionáis vosotros y votos anónimos.
--   2. Contador de visitas propio, sin cookies ni IP (sustituye a Google Analytics y similares).
--   3. Vista "casting" para ordenar las candidaturas de Participa por tema, postura y disponibilidad.
--   4. Limpieza automática (huellas de voto a los 30 días, visitas a los 25 meses).
-- Es seguro ejecutarlo dos veces: no duplica nada.

create extension if not exists pgcrypto with schema extensions;

-- Esquema privado: no lo expone la API pública
create schema if not exists privado;
revoke all on schema privado from public, anon, authenticated;

-- Sal secreta para las huellas de voto (se genera sola, nadie necesita conocerla)
create table if not exists privado.ajustes (clave text primary key, valor text not null);
insert into privado.ajustes (clave, valor)
values ('sal_votos', encode(extensions.gen_random_bytes(32), 'hex'))
on conflict (clave) do nothing;

-- ---------- 1. Votación de temas ----------
-- Los temas los añadís desde Table Editor → temas_votacion (titulo, descripcion, activo = true).
create table if not exists public.temas_votacion (
  id          bigint generated always as identity primary key,
  creado      timestamptz not null default now(),
  titulo      text not null check (char_length(titulo) between 3 and 140),
  descripcion text check (char_length(descripcion) <= 400),
  activo      boolean not null default true,
  orden       int not null default 0
);
alter table public.temas_votacion enable row level security;
revoke all on public.temas_votacion from anon, authenticated;

create table if not exists public.votos (
  id      bigint generated always as identity primary key,
  creado  timestamptz not null default now(),
  tema_id bigint not null references public.temas_votacion (id) on delete cascade,
  huella  text,             -- hash irreversible (IP + sal secreta + tema + día); se borra a los 30 días
  unique (tema_id, huella)
);
create index if not exists votos_tema on public.votos (tema_id);
create index if not exists votos_creado on public.votos (creado);
alter table public.votos enable row level security;
revoke all on public.votos from anon, authenticated;

create or replace function public.temas_votacion()
returns table (id bigint, titulo text, descripcion text, votos bigint)
language sql stable security definer set search_path = public
as $$
  select t.id, t.titulo, t.descripcion, count(v.id) as votos
  from public.temas_votacion t
  left join public.votos v on v.tema_id = t.id
  where t.activo
  group by t.id
  order by count(v.id) desc, t.orden, t.id;
$$;

create or replace function public.votar(p_tema bigint)
returns table (id bigint, titulo text, descripcion text, votos bigint)
language plpgsql security definer set search_path = public, extensions
as $$
declare
  ip text;
  sal text;
  h text;
begin
  if not exists (select 1 from public.temas_votacion t where t.id = p_tema and t.activo) then
    raise exception 'Tema no disponible' using errcode = 'P0001';
  end if;
  if (select count(*) from public.votos where creado > now() - interval '1 hour') >= 600 then
    raise exception 'Demasiados votos. Inténtalo más tarde.' using errcode = 'P0001';
  end if;
  ip := split_part(coalesce(current_setting('request.headers', true)::json ->> 'x-forwarded-for', ''), ',', 1);
  select valor into sal from privado.ajustes where clave = 'sal_votos';
  h := encode(extensions.digest(ip || '|' || sal || '|' || p_tema || '|' || current_date, 'sha256'), 'hex');
  begin
    insert into public.votos (tema_id, huella) values (p_tema, h);
  exception when unique_violation then
    raise exception 'Ya has votado este tema hoy.' using errcode = 'P0001';
  end;
  return query select * from public.temas_votacion();
end $$;

revoke execute on function public.temas_votacion() from public;
revoke execute on function public.votar(bigint) from public;
grant execute on function public.temas_votacion() to anon;
grant execute on function public.votar(bigint) to anon;

-- ---------- 2. Contador de visitas (sin cookies, sin IP) ----------
create table if not exists public.visitas (
  dia    date not null default current_date,
  ruta   text not null,
  origen text not null default '',
  n      int  not null default 1,
  primary key (dia, ruta, origen)
);
alter table public.visitas enable row level security;
revoke all on public.visitas from anon, authenticated;

create or replace function public.contar_visita(p_ruta text, p_origen text default '')
returns void
language plpgsql security definer set search_path = public
as $$
declare
  r text := left(coalesce(p_ruta, ''), 200);
  o text := lower(left(coalesce(p_origen, ''), 100));
begin
  if r !~ '^/[A-Za-z0-9/_.-]*$' then return; end if;
  if o !~ '^[a-z0-9.-]*$' then o := 'otro'; end if;
  -- freno a abusos: como mucho 3000 combinaciones nuevas al día
  if not exists (select 1 from public.visitas where dia = current_date and ruta = r and origen = o)
     and (select count(*) from public.visitas where dia = current_date) >= 3000 then
    return;
  end if;
  insert into public.visitas (dia, ruta, origen) values (current_date, r, o)
  on conflict (dia, ruta, origen) do update set n = public.visitas.n + 1 where public.visitas.n < 1000000;
end $$;
revoke execute on function public.contar_visita(text, text) from public;
grant execute on function public.contar_visita(text, text) to anon;

-- Resumen para el equipo (Table Editor → visitas_30_dias, o en SQL: select * from visitas_30_dias;)
create or replace view public.visitas_30_dias with (security_invoker = on) as
  select ruta, sum(n) as visitas
  from public.visitas where dia > current_date - 30
  group by ruta order by visitas desc;
create or replace view public.origenes_30_dias with (security_invoker = on) as
  select coalesce(nullif(origen, ''), '(directo o buscador sin datos)') as origen, sum(n) as visitas
  from public.visitas where dia > current_date - 30
  group by 1 order by visitas desc;
revoke all on public.visitas_30_dias, public.origenes_30_dias from anon, authenticated;

-- ---------- 3. Casting: candidaturas de Participa ordenadas ----------
create or replace view public.casting with (security_invoker = on) as
  select creado, motivo, nombre, email,
         datos ->> 'postura'        as tema_o_postura,
         datos ->> 'lado'           as lado,
         datos ->> 'experiencia'    as experiencia,
         datos ->> 'disponibilidad' as disponibilidad,
         datos ->> 'lugar'          as lugar,
         datos ->> 'redes'          as redes,
         mensaje
  from public.mensajes
  where tipo = 'participa'
  order by creado desc;
revoke all on public.casting from anon, authenticated;

-- ---------- 4. Limpieza automática ----------
create extension if not exists pg_cron;
select cron.unschedule(jobid) from cron.job where jobname = 'limpiar-votos-visitas';
select cron.schedule('limpiar-votos-visitas', '27 4 * * *', $$
  update public.votos set huella = null where huella is not null and creado < now() - interval '30 days';
  delete from public.visitas where dia < current_date - interval '25 months';
$$);

-- Tema de ejemplo para comprobar que funciona (puedes borrarlo o desactivarlo luego)
insert into public.temas_votacion (titulo, descripcion)
select '¿Debería ser obligatorio votar?', 'Un tecnócrata contra cinco defensores del voto voluntario… o al revés.'
where not exists (select 1 from public.temas_votacion);

-- Comprobación: debe devolver el tema de ejemplo con 0 votos
select * from public.temas_votacion();
