-- SOMA · Supabase · paso 1 (YA EJECUTADO el 9-dic-2026; se guarda como referencia)
create table public.patrocinios (
  id          bigint generated always as identity primary key,
  creado      timestamptz not null default now(),
  nombre      text not null check (char_length(nombre) between 1 and 120),
  empresa     text not null check (char_length(empresa) between 1 and 120),
  email       text not null check (char_length(email) <= 160 and email ~ '^[^@\s]+@[^@\s]+\.[^@\s]+$'),
  web         text check (char_length(web) <= 200),
  modalidad   text not null check (char_length(modalidad) <= 80),
  objetivo    text not null check (char_length(objetivo) <= 80),
  presupuesto text check (char_length(presupuesto) <= 80),
  mensaje     text not null check (char_length(mensaje) between 10 and 3000),
  novedades   boolean not null default false,
  privacidad  boolean not null check (privacidad)
);
alter table public.patrocinios enable row level security;
grant insert (nombre, empresa, email, web, modalidad, objetivo, presupuesto, mensaje, novedades, privacidad)
  on public.patrocinios to anon;
create policy "La web puede enviar solicitudes"
  on public.patrocinios for insert to anon with check (true);
create function public.ping() returns int language sql stable as $$ select 1 $$;
revoke execute on function public.ping() from public;
grant execute on function public.ping() to anon;
