-- SOMA · Supabase · paso 7: avisos fiables, papelera, roles, registro, copia de seguridad y episodios
-- Ejecutar UNA vez en Supabase → SQL Editor, después del paso 6. No hay que cambiar nada antes de ejecutarlo.
-- Es seguro ejecutarlo dos veces. Para volver atrás: 007_deshacer.sql
--
-- Qué hace:
--   1. Cierra los permisos por defecto: lo que no se permite expresamente queda prohibido.
--   2. Avisos por email que no se pierden: quedan apuntados, se comprueba si salieron y se reintentan.
--      Si llegan muchos a la vez, uno solo con el resumen (Resend gratis: 100 correos al día).
--      En las candidaturas el correo ya NO lleva datos personales: pueden revelar ideología o religión.
--   3. Límite antispam por persona y por conexión, no por el total: una avalancha no bloquea a una marca.
--   4. Papelera de 30 días, registro de quién hace qué y dos niveles de acceso (admin y editor).
--   5. Copia de seguridad de todo desde el panel, y estado de salud.
--   6. Episodios: ocultar, título y resumen propios y subtítulos revisados, con borrador y publicación.

-- ---------- 1. Cerrado por defecto ----------
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;
revoke all on public.patrocinios, public.mensajes from anon, authenticated;
grant insert (nombre, empresa, email, web, modalidad, objetivo, presupuesto, mensaje, novedades, privacidad) on public.patrocinios to anon;
grant insert (tipo, motivo, nombre, email, mensaje, datos, mayor_edad, privacidad) on public.mensajes to anon;

-- ---------- Ajustes (el correo que recibe los avisos sale de la función anterior: no se escribe en GitHub) ----------
insert into privado.ajustes (clave, valor)
select 'aviso_para', coalesce(substring(pg_get_functiondef(p.oid) from '''to'', jsonb_build_array\(''([^'']+)''\)'), '')
from pg_proc p join pg_namespace n on n.oid = p.pronamespace
where n.nspname = 'public' and p.proname = 'avisar_email'
on conflict (clave) do nothing;
insert into privado.ajustes (clave, valor) values
  ('aviso_para', ''),
  ('aviso_de', 'Web de SOMA <avisos@somaprograma.com>'),
  ('avisos_por_hora', '12'),
  ('avisos_por_dia', '60')
on conflict (clave) do nothing;

create or replace function privado.ajuste(p_clave text) returns text
language sql stable security definer set search_path = public, pg_temp
as $$ select valor from privado.ajustes where clave = p_clave $$;

-- Huella de la conexión: hash irreversible con sal secreta. cf-connecting-ip lo pone Cloudflare y no se puede falsear;
-- x-forwarded-for sí, por eso solo se usa si falta la otra.
create or replace function privado.huella_conexion(p_extra text) returns text
language plpgsql stable security definer set search_path = public, extensions, pg_temp
as $$
declare
  h json := nullif(current_setting('request.headers', true), '')::json;
  ip text := coalesce(nullif(h ->> 'cf-connecting-ip', ''), nullif(split_part(coalesce(h ->> 'x-forwarded-for', ''), ',', 1), ''));
begin
  if ip is null then return null; end if;
  return encode(extensions.digest(trim(ip) || '|' || privado.ajuste('sal_votos') || '|' || p_extra, 'sha256'), 'hex');
end $$;

-- ---------- 2. Avisos por email ----------
create table if not exists privado.avisos (
  id       bigint generated always as identity primary key,
  creado   timestamptz not null default now(),
  tabla    text not null,                    -- mensajes, patrocinios o resumen
  fila     bigint not null default 0,        -- id de la solicitud; en un resumen, cuántas agrupa
  estado   text not null default 'pendiente' check (estado in ('pendiente', 'enviado', 'entregado', 'agrupado', 'fallido')),
  intentos int not null default 0,
  peticion bigint,                           -- id de la petición en pg_net
  ultimo   timestamptz,
  detalle  text not null default ''
);
create index if not exists avisos_estado on privado.avisos (estado, creado);

create or replace function privado.enviar_correo(p_asunto text, p_html text, p_responder text) returns bigint
language plpgsql security definer set search_path = public, extensions, pg_temp
as $$
declare
  k text;
  para text := privado.ajuste('aviso_para');
  cuerpo jsonb;
begin
  select decrypted_secret into k from vault.decrypted_secrets where name = 'resend_api_key' limit 1;
  if k is null then raise exception 'falta la clave de Resend'; end if;
  if coalesce(para, '') = '' then raise exception 'falta el correo que recibe los avisos (ajuste aviso_para)'; end if;
  cuerpo := jsonb_build_object('from', privado.ajuste('aviso_de'), 'to', to_jsonb(string_to_array(replace(para, ' ', ''), ',')),
                               'subject', left(p_asunto, 180), 'html', p_html);
  if p_responder is not null then cuerpo := cuerpo || jsonb_build_object('reply_to', p_responder); end if;
  return net.http_post(url := 'https://api.resend.com/emails', body := cuerpo,
    headers := jsonb_build_object('Authorization', 'Bearer ' || k, 'Content-Type', 'application/json'));
end $$;

create or replace function privado.html_aviso(p_titulo text, p_filas jsonb, p_pie text) returns text
language sql immutable set search_path = public, pg_temp
as $$
  select '<h2 style="font-family:Georgia,serif">' || public.esc_html(p_titulo) || '</h2>'
    || coalesce((select '<table style="font-family:Arial,sans-serif;font-size:14px">' || string_agg(
         '<tr><td style="padding:4px 12px 4px 0;color:#666;vertical-align:top"><b>' || public.esc_html(f ->> 0) || '</b></td><td style="padding:4px 0">'
         || replace(public.esc_html(f ->> 1), E'\n', '<br>') || '</td></tr>', '' order by n) || '</table>'
       from jsonb_array_elements(p_filas) with ordinality x(f, n)), '')
    || '<p style="color:#555;font-family:Arial,sans-serif;font-size:14px">' || p_pie || '</p>'
$$;

-- Manda un aviso pendiente. Si ya se han mandado muchos, lo deja para el resumen.
create or replace function privado.enviar_aviso(p_id bigint) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  a privado.avisos;
  p public.patrocinios;
  m public.mensajes;
  panel constant text := '<a href="https://somaprograma.com/admin/">Abrir el panel</a>';
  pet bigint;
begin
  select * into a from privado.avisos where id = p_id and estado = 'pendiente' for update skip locked;
  if not found then return; end if;
  if (select count(*) from privado.avisos where ultimo > now() - interval '1 hour') >= privado.ajuste('avisos_por_hora')::int
     or (select count(*) from privado.avisos where ultimo > now() - interval '24 hours') >= privado.ajuste('avisos_por_dia')::int then
    return;
  end if;

  if a.tabla = 'patrocinios' then
    select * into p from public.patrocinios where id = a.fila;
    if not found then update privado.avisos set estado = 'agrupado', detalle = 'la solicitud ya no existe' where id = a.id; return; end if;
    pet := privado.enviar_correo('Nueva solicitud de patrocinio: ' || p.empresa, privado.html_aviso('Nueva solicitud de patrocinio: ' || p.empresa,
      jsonb_build_array(jsonb_build_array('Nombre', p.nombre), jsonb_build_array('Empresa', p.empresa), jsonb_build_array('Correo', p.email),
        jsonb_build_array('Web', p.web), jsonb_build_array('Modalidad', p.modalidad), jsonb_build_array('Objetivo', p.objetivo),
        jsonb_build_array('Presupuesto', p.presupuesto), jsonb_build_array('Mensaje', p.mensaje)),
      'Responde a este correo para contestar directamente. ' || panel), p.email);
  else
    select * into m from public.mensajes where id = a.fila;
    if not found then update privado.avisos set estado = 'agrupado', detalle = 'la solicitud ya no existe' where id = a.id; return; end if;
    if m.tipo = 'participa' then
      pet := privado.enviar_correo('Nueva candidatura: ' || m.motivo, privado.html_aviso('Nueva candidatura', jsonb_build_array(jsonb_build_array('Quiere', m.motivo)),
        'Los datos están en el panel, no en este correo, porque pueden revelar su ideología o sus creencias. ' || panel), null);
    else
      pet := privado.enviar_correo('Nuevo mensaje de contacto: ' || m.motivo, privado.html_aviso('Nuevo mensaje de contacto: ' || m.motivo,
        jsonb_build_array(jsonb_build_array('Nombre', m.nombre), jsonb_build_array('Correo', m.email), jsonb_build_array('Mensaje', m.mensaje)),
        'Responde a este correo para contestar directamente. ' || panel), m.email);
    end if;
  end if;
  update privado.avisos set estado = 'enviado', intentos = intentos + 1, peticion = pet, ultimo = now(), detalle = '' where id = a.id;
end $$;

-- Al llegar una solicitud: primero se guarda, luego se apunta el aviso y después se intenta mandar.
-- Pase lo que pase con el correo, la solicitud queda guardada.
create or replace function public.avisar_email() returns trigger
language plpgsql security definer set search_path = public, pg_temp
as $$
declare a bigint;
begin
  insert into privado.avisos (tabla, fila) values (TG_TABLE_NAME, new.id) returning id into a;
  begin
    perform privado.enviar_aviso(a);
  exception when others then
    update privado.avisos set detalle = left(sqlerrm, 200), intentos = intentos + 1, ultimo = now() where id = a;
  end;
  return new;
exception when others then
  return new;
end $$;
revoke execute on function public.avisar_email() from public, anon, authenticated;

-- Cada 10 minutos: mira qué respondió Resend, reintenta lo que falló y agrupa si hay cola.
create or replace function privado.revisar_avisos() returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  cola int;
  n_part int; n_cont int; n_patr int;
  r record;
  pet bigint;
begin
  update privado.avisos a set
    estado = case when x.status_code between 200 and 299 then 'entregado'
                  when x.status_code between 400 and 499 and x.status_code <> 429 then 'fallido'  -- repetirlo daría el mismo error
                  else 'pendiente' end,
    detalle = case when x.status_code between 200 and 299 then ''
                   when x.status_code is not null then 'Resend respondió ' || x.status_code
                   else 'Resend no respondió' end
  from net._http_response x where a.estado = 'enviado' and x.id = a.peticion;
  update privado.avisos set estado = 'pendiente', detalle = 'sin respuesta' where estado = 'enviado' and ultimo < now() - interval '30 minutes';
  -- Un resumen que no salió: lo que agrupaba vuelve a la cola
  update privado.avisos h set estado = 'pendiente', intentos = h.intentos + 1, peticion = null, ultimo = now()
    from privado.avisos padre where padre.tabla = 'resumen' and padre.estado in ('pendiente', 'fallido') and padre.peticion is not null
     and h.tabla <> 'resumen' and h.estado = 'agrupado' and h.peticion = padre.peticion;
  update privado.avisos set estado = 'fallido', peticion = null where tabla = 'resumen' and estado in ('pendiente', 'fallido');
  update privado.avisos set estado = 'fallido' where estado = 'pendiente' and intentos >= 6;

  -- Primero los patrocinios, uno a uno
  for r in select id from privado.avisos where estado = 'pendiente' and tabla = 'patrocinios'
           and (ultimo is null or ultimo < now() - intentos * interval '10 minutes') order by id limit 5 loop
    begin
      perform privado.enviar_aviso(r.id);
    exception when others then
      update privado.avisos set detalle = left(sqlerrm, 200), intentos = intentos + 1, ultimo = now() where id = r.id;
    end;
  end loop;

  select count(*) into cola from privado.avisos where estado = 'pendiente' and tabla <> 'resumen';
  if cola > 3 then  -- hay cola: un solo correo con el recuento
    if (select count(*) from privado.avisos where tabla = 'resumen' and ultimo > now() - interval '1 hour') = 0 then
      select count(*) filter (where a.tabla = 'patrocinios'), count(*) filter (where m.tipo = 'participa'), count(*) filter (where m.tipo = 'contacto')
        into n_patr, n_part, n_cont
        from privado.avisos a left join public.mensajes m on a.tabla = 'mensajes' and m.id = a.fila
        where a.estado = 'pendiente' and a.tabla <> 'resumen';
      begin
        pet := privado.enviar_correo('Hay ' || cola || ' solicitudes nuevas en la web', privado.html_aviso('Hay ' || cola || ' solicitudes nuevas',
          jsonb_build_array(jsonb_build_array('Patrocinios', n_patr::text), jsonb_build_array('Candidaturas', n_part::text), jsonb_build_array('Contacto', n_cont::text)),
          'Han llegado muchas a la vez y las hemos agrupado. <a href="https://somaprograma.com/admin/">Abrir el panel</a>'), null);
        insert into privado.avisos (tabla, fila, estado, intentos, peticion, ultimo) values ('resumen', cola, 'enviado', 1, pet, now());
        update privado.avisos set estado = 'agrupado', peticion = pet where estado = 'pendiente' and tabla <> 'resumen';
      exception when others then
        update privado.avisos set detalle = left(sqlerrm, 200) where estado = 'pendiente' and tabla <> 'resumen';
      end;
    end if;
  else
    for r in select id from privado.avisos where estado = 'pendiente' and tabla = 'mensajes'
             and (ultimo is null or ultimo < now() - intentos * interval '10 minutes') order by id loop
      begin
        perform privado.enviar_aviso(r.id);
      exception when others then
        update privado.avisos set detalle = left(sqlerrm, 200), intentos = intentos + 1, ultimo = now() where id = r.id;
      end;
    end loop;
  end if;

  delete from privado.avisos where creado < now() - interval '90 days';
  delete from privado.envios where creado < now() - interval '24 hours';
end $$;

-- ---------- 3. Límite antispam ----------
create table if not exists privado.envios (creado timestamptz not null default now(), huella text not null);
create index if not exists envios_huella on privado.envios (huella, creado);
create index if not exists mensajes_creado on public.mensajes (creado);
create index if not exists patrocinios_creado on public.patrocinios (creado);

create or replace function public.limitar_envios() returns trigger
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  repetido boolean;
  por_email int;
  total int;
  h text := privado.huella_conexion('envio');
begin
  execute format('select exists (select 1 from public.%I where creado > now() - interval ''24 hours'' and lower(email) = lower($1) and mensaje = $2)', TG_TABLE_NAME)
    into repetido using new.email, new.mensaje;
  if repetido then return null; end if;  -- mismo mensaje enviado dos veces (doble clic, reintento): se da por recibido sin duplicarlo

  execute format('select count(*) filter (where lower(email) = lower($1)), count(*) from public.%I where creado > now() - interval ''1 hour''', TG_TABLE_NAME)
    into por_email, total using new.email;
  if por_email >= 3 or total >= 300
     or (h is not null and (select count(*) from privado.envios where huella = h and creado > now() - interval '1 hour') >= 20) then
    raise exception 'Demasiados envíos. Inténtalo más tarde.' using errcode = 'P0001';
  end if;
  if h is not null then insert into privado.envios (huella) values (h); end if;
  return new;
end $$;
revoke execute on function public.limitar_envios() from public, anon, authenticated;

-- ---------- 4. Roles, registro y papelera ----------
-- admin: todo. editor: agenda, votación, episodios y visitas; no ve datos personales ni patrocinios.
delete from privado.admins where email = 'tu_correo@ejemplo.com';  -- el ejemplo del paso 5, por si se ejecutó sin cambiarlo
alter table privado.admins add column if not exists rol text not null default 'admin';
do $$ begin
  alter table privado.admins add constraint admins_rol check (rol in ('admin', 'editor'));
exception when duplicate_object then null; end $$;

create or replace function privado.rol() returns text
language sql stable security definer set search_path = public, pg_temp
as $$
  select a.rol from privado.admins a where (auth.jwt() ->> 'role') = 'authenticated' and a.email = lower(auth.jwt() ->> 'email')
$$;
create or replace function public.es_admin() returns boolean
language sql stable security definer set search_path = public, pg_temp
as $$ select coalesce(privado.rol() = 'admin', false) $$;
create or replace function privado.exigir_admin() returns void
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  if not public.es_admin() then raise exception 'No autorizado' using errcode = '42501'; end if;
end $$;
create or replace function privado.exigir_equipo() returns void
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  if privado.rol() is null then raise exception 'No autorizado' using errcode = '42501'; end if;
end $$;

create table if not exists privado.registro (
  id      bigint generated always as identity primary key,
  cuando  timestamptz not null default now(),
  quien   text not null,
  accion  text not null,
  detalle text not null default '',
  antes   jsonb                              -- cómo estaba (solo contenido de la web, nunca datos personales)
);
create or replace function privado.apuntar(p_accion text, p_detalle text default '', p_antes jsonb default null) returns void
language sql security definer set search_path = public, pg_temp
as $$ insert into privado.registro (quien, accion, detalle, antes) values (coalesce(lower(auth.jwt() ->> 'email'), 'sistema'), p_accion, left(coalesce(p_detalle, ''), 300), p_antes) $$;

alter table public.mensajes    add column if not exists borrado timestamptz;
alter table public.patrocinios add column if not exists borrado timestamptz;

-- ---------- 5. Funciones del panel ----------
create or replace function public.panel_resumen() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
declare adm boolean := public.es_admin();
begin
  perform privado.exigir_equipo();
  return json_build_object(
    'rol', privado.rol(),
    'participa_nuevos',  case when adm then (select count(*) from mensajes where tipo = 'participa' and estado = 'nuevo' and borrado is null) end,
    'contacto_nuevos',   case when adm then (select count(*) from mensajes where tipo = 'contacto' and estado = 'nuevo' and borrado is null) end,
    'patrocinio_nuevos', case when adm then (select count(*) from patrocinios where estado = 'nuevo' and borrado is null) end,
    'visitas_7',  (select coalesce(sum(n), 0) from visitas where dia > current_date - 7),
    'visitas_30', (select coalesce(sum(n), 0) from visitas where dia > current_date - 30),
    'votos_30',   (select count(*) from votos where creado > now() - interval '30 days')
  );
end $$;

create or replace function public.panel_temas() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_equipo();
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
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  nid bigint;
  antes jsonb;
begin
  perform privado.exigir_equipo();
  if p_id is null then
    insert into temas_votacion (titulo, descripcion, activo, orden)
    values (trim(p_titulo), nullif(trim(coalesce(p_descripcion, '')), ''), coalesce(p_activo, true), coalesce(p_orden, 0))
    returning id into nid;
  else
    select to_jsonb(t) into antes from temas_votacion t where id = p_id;
    update temas_votacion set titulo = trim(p_titulo), descripcion = nullif(trim(coalesce(p_descripcion, '')), ''),
           activo = coalesce(p_activo, activo), orden = coalesce(p_orden, orden)
    where id = p_id returning id into nid;
  end if;
  perform privado.apuntar('Votación: guardar', p_titulo, antes);
  return nid;
end $$;

create or replace function public.panel_tema_borrar(p_id bigint) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare antes jsonb;
begin
  perform privado.exigir_equipo();
  select to_jsonb(t) || jsonb_build_object('votos', (select count(*) from votos where tema_id = t.id)) into antes from temas_votacion t where id = p_id;
  delete from temas_votacion where id = p_id;
  perform privado.apuntar('Votación: borrar', antes ->> 'titulo', antes);
end $$;

create or replace function public.panel_visitas(p_dias int default 30) returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
declare d int := least(greatest(coalesce(p_dias, 30), 1), 400);
begin
  perform privado.exigir_equipo();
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

create or replace function public.panel_agenda() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_equipo();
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
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  nid bigint;
  antes jsonb;
begin
  perform privado.exigir_equipo();
  if p_id is null then
    insert into agenda (titulo, tipo, inicio, horas, lugar, descripcion, url, cta, publicado)
    values (trim(p_titulo), p_tipo, p_inicio, coalesce(p_horas, 2), trim(coalesce(p_lugar, '')),
            trim(coalesce(p_descripcion, '')), trim(coalesce(p_url, '')), trim(coalesce(p_cta, '')), coalesce(p_publicado, true))
    returning id into nid;
  else
    select to_jsonb(a) into antes from agenda a where id = p_id;
    update agenda set titulo = trim(p_titulo), tipo = p_tipo, inicio = p_inicio, horas = coalesce(p_horas, 2),
           lugar = trim(coalesce(p_lugar, '')), descripcion = trim(coalesce(p_descripcion, '')),
           url = trim(coalesce(p_url, '')), cta = trim(coalesce(p_cta, '')), publicado = coalesce(p_publicado, true)
    where id = p_id returning id into nid;
  end if;
  perform privado.apuntar('Agenda: guardar', p_titulo, antes);
  return nid;
end $$;

create or replace function public.panel_agenda_borrar(p_id bigint) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare antes jsonb;
begin
  perform privado.exigir_equipo();
  select to_jsonb(a) into antes from agenda a where id = p_id;
  delete from agenda where id = p_id;
  perform privado.apuntar('Agenda: borrar', antes ->> 'titulo', antes);
end $$;

-- p_tipo: participa, contacto o patrocinio. p_estado: uno de los estados o 'papelera'. p_antes: para pedir los siguientes 100.
drop function if exists public.panel_mensajes(text, text);
create or replace function public.panel_mensajes(p_tipo text, p_estado text default null, p_antes bigint default null) returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then
    return coalesce((select json_agg(x order by x.id desc) from (
      select id, creado, estado, nota, nombre, email, mensaje, borrado,
             json_build_object('empresa', empresa, 'web', web, 'modalidad', modalidad, 'objetivo', objetivo,
                               'presupuesto', presupuesto, 'novedades', novedades) as datos, null::text as motivo
      from patrocinios
      where (borrado is not null) = (coalesce(p_estado, '') = 'papelera')
        and (p_estado is null or p_estado = 'papelera' or estado = p_estado) and (p_antes is null or id < p_antes)
      order by id desc limit 100) x), '[]'::json);
  end if;
  return coalesce((select json_agg(x order by x.id desc) from (
    select id, creado, estado, nota, nombre, email, mensaje, borrado, datos, motivo
    from mensajes
    where tipo = p_tipo and (borrado is not null) = (coalesce(p_estado, '') = 'papelera')
      and (p_estado is null or p_estado = 'papelera' or estado = p_estado) and (p_antes is null or id < p_antes)
    order by id desc limit 100) x), '[]'::json);
end $$;

create or replace function public.panel_marcar(p_tipo text, p_id bigint, p_estado text, p_nota text) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then
    update patrocinios set estado = p_estado, nota = left(coalesce(p_nota, ''), 2000) where id = p_id;
  else
    update mensajes set estado = p_estado, nota = left(coalesce(p_nota, ''), 2000) where id = p_id;
  end if;
  perform privado.apuntar('Solicitudes: marcar', p_tipo || ' nº ' || p_id || ' → ' || p_estado);
end $$;

-- La primera vez lo manda a la papelera (30 días). Si ya estaba en ella, lo borra del todo.
create or replace function public.panel_borrar_mensaje(p_tipo text, p_id bigint) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  t text := case when p_tipo = 'patrocinio' then 'patrocinios' else 'mensajes' end;
  ya boolean;
begin
  perform privado.exigir_admin();
  execute format('select borrado is not null from public.%I where id = $1', t) into ya using p_id;
  if ya is null then return; end if;
  if ya then execute format('delete from public.%I where id = $1', t) using p_id;
  else execute format('update public.%I set borrado = now() where id = $1', t) using p_id; end if;
  perform privado.apuntar(case when ya then 'Solicitudes: borrar del todo' else 'Solicitudes: a la papelera' end, p_tipo || ' nº ' || p_id);
end $$;

create or replace function public.panel_restaurar_mensaje(p_tipo text, p_id bigint) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_admin();
  if p_tipo = 'patrocinio' then update patrocinios set borrado = null where id = p_id;
  else update mensajes set borrado = null where id = p_id; end if;
  perform privado.apuntar('Solicitudes: recuperar', p_tipo || ' nº ' || p_id);
end $$;

create or replace function public.panel_actividad() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_admin();
  return coalesce((select json_agg(x order by x.id desc) from (
    select id, cuando, quien, accion, detalle, antes from privado.registro order by id desc limit 200) x), '[]'::json);
end $$;

-- Copia completa de los datos (sin claves). El panel la cifra antes de guardarla.
create or replace function public.panel_exportar() returns json
language plpgsql security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_admin();
  perform privado.apuntar('Copia de seguridad: descargar');
  return json_build_object(
    'formato', 'soma-copia', 'version', 1, 'fecha', now(),
    'tablas', json_build_object(
      'patrocinios',    (select coalesce(json_agg(t order by id), '[]') from patrocinios t),
      'mensajes',       (select coalesce(json_agg(t order by id), '[]') from mensajes t),
      'agenda',         (select coalesce(json_agg(t order by id), '[]') from agenda t),
      'temas_votacion', (select coalesce(json_agg(t order by id), '[]') from temas_votacion t),
      'votos',          (select coalesce(json_agg(json_build_object('id', id, 'tema_id', tema_id, 'creado', creado) order by id), '[]') from votos),  -- sin la huella
      'visitas',        (select coalesce(json_agg(t order by dia, ruta, origen), '[]') from visitas t),
      'episodios_web',  (select coalesce(json_agg(t order by id), '[]') from episodios_web t)));
end $$;

create or replace function public.panel_salud() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_equipo();
  return json_build_object(
    'base_mb', round(pg_database_size(current_database()) / 1048576.0, 1),
    'avisos_pendientes', (select count(*) from privado.avisos where estado in ('pendiente', 'enviado') and creado < now() - interval '30 minutes'),
    'avisos_fallidos', (select count(*) from privado.avisos where estado = 'fallido' and creado > now() - interval '30 days'),
    'avisos_error', (select detalle from privado.avisos where detalle <> '' order by id desc limit 1),
    'ultimo_aviso', (select max(ultimo) from privado.avisos where estado = 'entregado'),
    'ultima_solicitud', greatest((select max(creado) from mensajes), (select max(creado) from patrocinios)),
    'ultima_copia', (select max(cuando) from privado.registro where accion = 'Copia de seguridad: descargar'),
    'correos_hoy', (select count(*) from privado.avisos where ultimo > now() - interval '24 hours'),
    'solicitudes', (select count(*) from mensajes) + (select count(*) from patrocinios),
    'mas_antigua', least((select min(creado) from mensajes), (select min(creado) from patrocinios)));
end $$;

-- ---------- 6. Episodios ----------
-- Lo que el equipo decide sobre cada vídeo. «borrador» es lo que se está editando; la web solo ve «publicado».
create table if not exists public.episodios_web (
  id              text primary key check (id ~ '^[A-Za-z0-9_-]{11}$'),
  borrador        jsonb not null default '{}'::jsonb check (jsonb_typeof(borrador) = 'object' and pg_column_size(borrador) <= 4000),
  subtitulos      text check (char_length(subtitulos) <= 900000),
  publicado       jsonb,
  subtitulos_pub  text,
  actualizado     timestamptz not null default now(),
  actualizado_por text not null default '',
  publicado_el    timestamptz,
  publicado_por   text not null default ''
);
alter table public.episodios_web enable row level security;
revoke all on public.episodios_web from anon, authenticated;

create or replace function public.episodios_publico() returns json
language sql stable security definer set search_path = public, pg_temp
as $$
  -- De un episodio oculto solo se dice que lo está: ni título, ni resumen, ni subtítulos
  select coalesce(json_agg(case when (publicado ->> 'visible')::boolean
      then publicado || jsonb_build_object('id', id, 'subtitulos', subtitulos_pub is not null, 'publicado_el', publicado_el)
      else jsonb_build_object('id', id, 'visible', false) end order by id), '[]'::json)
  from episodios_web where publicado is not null
$$;
create or replace function public.episodio_subtitulos(p_id text) returns text
language sql stable security definer set search_path = public, pg_temp
as $$
  select subtitulos_pub from episodios_web
  where id = p_id and (publicado ->> 'visible')::boolean and (publicado ->> 'transcripcion')::boolean
$$;

create or replace function public.panel_episodios() returns json
language plpgsql stable security definer set search_path = public, pg_temp
as $$
begin
  perform privado.exigir_equipo();
  return coalesce((select json_agg(json_build_object('id', id, 'borrador', borrador, 'publicado', publicado, 'subtitulos', subtitulos is not null,
    'subtitulos_pub', subtitulos_pub is not null, 'pendiente', publicado is distinct from borrador or subtitulos is distinct from subtitulos_pub,
    'actualizado', actualizado, 'publicado_el', publicado_el)) from episodios_web), '[]'::json);
end $$;

-- p_subtitulos: null = no tocar; '' = quitarlos. p_publicar: false guarda un borrador; true lo manda a la web.
create or replace function public.panel_episodio_guardar(p_id text, p_datos jsonb, p_subtitulos text default null, p_publicar boolean default false) returns void
language plpgsql security definer set search_path = public, pg_temp
as $$
declare
  quien text := lower(auth.jwt() ->> 'email');
  antes jsonb;
  nuevo jsonb := jsonb_build_object(
    'visible',       coalesce((p_datos ->> 'visible')::boolean, true),         -- sale en la web
    'transcripcion', coalesce((p_datos ->> 'transcripcion')::boolean, true),   -- se enseña y se puede buscar lo que se dijo
    'conservar',     coalesce((p_datos ->> 'conservar')::boolean, false),      -- sigue en la web aunque YouTube lo quite
    'destacado',     coalesce((p_datos ->> 'destacado')::boolean, false),      -- sale primero en la portada
    'titulo', trim(coalesce(p_datos ->> 'titulo', '')), 'resumen', trim(coalesce(p_datos ->> 'resumen', '')));
begin
  perform privado.exigir_equipo();
  if char_length(nuevo ->> 'titulo') > 160 or char_length(nuevo ->> 'resumen') > 600 then
    raise exception 'El título admite 160 letras y el resumen 600.' using errcode = 'P0001';
  end if;
  if coalesce(p_subtitulos, '') <> '' and position('-->' in p_subtitulos) = 0 and p_subtitulos !~ '\d:\d\d:\d\d\.\d{3},\d' then
    raise exception 'Ese archivo no parece de subtítulos (.srt, .vtt o .sbv).' using errcode = 'P0001';
  end if;
  select publicado into antes from episodios_web where id = p_id;
  insert into episodios_web (id, borrador, subtitulos, actualizado_por) values (p_id, nuevo, nullif(p_subtitulos, ''), quien)
  on conflict (id) do update set borrador = excluded.borrador, actualizado = now(), actualizado_por = excluded.actualizado_por,
    subtitulos = case when p_subtitulos is null then episodios_web.subtitulos else nullif(p_subtitulos, '') end;
  if p_publicar then
    update episodios_web set publicado = borrador, subtitulos_pub = subtitulos, publicado_el = now(), publicado_por = quien where id = p_id;
  end if;
  perform privado.apuntar(case when p_publicar then 'Episodios: publicar' else 'Episodios: guardar borrador' end, p_id, antes);
end $$;

-- ---------- 7. Votos y visitas ----------
create or replace function public.votar(p_tema bigint)
returns table (id bigint, titulo text, descripcion text, votos bigint)
language plpgsql security definer set search_path = public, extensions, pg_temp
as $$
begin
  if not exists (select 1 from public.temas_votacion t where t.id = p_tema and t.activo) then
    raise exception 'Tema no disponible' using errcode = 'P0001';
  end if;
  if (select count(*) from public.votos where creado > now() - interval '1 hour') >= 600 then
    raise exception 'Demasiados votos. Inténtalo más tarde.' using errcode = 'P0001';
  end if;
  begin
    insert into public.votos (tema_id, huella) values (p_tema, coalesce(privado.huella_conexion(p_tema || '|' || current_date), 'sin-conexion|' || current_date));
  exception when unique_violation then
    raise exception 'Ya has votado este tema hoy.' using errcode = 'P0001';
  end;
  return query select * from public.temas_votacion();
end $$;

-- El contador nunca hace cola: si en un pico la fila está ocupada, esa visita no se cuenta y los formularios siguen libres.
create or replace function public.contar_visita(p_ruta text, p_origen text default '')
returns void
language plpgsql security definer set search_path = public, pg_temp set lock_timeout = '150ms'
as $$
declare
  r text := left(coalesce(p_ruta, ''), 200);
  o text := lower(left(coalesce(p_origen, ''), 100));
begin
  if r !~ '^/[A-Za-z0-9/_.-]*$' or r like '%//%' then return; end if;  -- «//otra-web.com» no pasa: en el panel sería un enlace a otra web
  if o !~ '^[a-z0-9.-]*$' then o := 'otro'; end if;
  if not exists (select 1 from public.visitas where dia = current_date and ruta = r and origen = o)
     and (select count(*) from public.visitas where dia = current_date) >= 3000 then
    return;
  end if;
  insert into public.visitas (dia, ruta, origen) values (current_date, r, o)
  on conflict (dia, ruta, origen) do update set n = public.visitas.n + 1 where public.visitas.n < 1000000;
exception when lock_not_available then
  return;
end $$;

-- ---------- 8. Permisos ----------
do $$
declare f text;
begin
  foreach f in array array[
    'panel_resumen()', 'panel_temas()', 'panel_tema_guardar(bigint, text, text, boolean, int)', 'panel_tema_borrar(bigint)', 'panel_visitas(int)',
    'panel_agenda()', 'panel_agenda_guardar(bigint, text, text, timestamp, numeric, text, text, text, text, boolean)', 'panel_agenda_borrar(bigint)',
    'panel_mensajes(text, text, bigint)', 'panel_marcar(text, bigint, text, text)', 'panel_borrar_mensaje(text, bigint)', 'panel_restaurar_mensaje(text, bigint)',
    'panel_actividad()', 'panel_exportar()', 'panel_salud()', 'panel_episodios()',
    'panel_episodio_guardar(text, jsonb, text, boolean)', 'es_admin()'] loop
    execute format('revoke execute on function public.%s from public, anon', f);
    execute format('grant execute on function public.%s to authenticated', f);
  end loop;
  foreach f in array array['episodios_publico()', 'episodio_subtitulos(text)', 'agenda_publica()', 'temas_votacion()', 'votar(bigint)', 'contar_visita(text, text)', 'ping()'] loop
    execute format('revoke execute on function public.%s from public, authenticated', f);
    execute format('grant execute on function public.%s to anon', f);
  end loop;
end $$;
revoke all on all tables in schema privado from public, anon, authenticated;
revoke execute on all functions in schema privado from public, anon, authenticated;

-- ---------- 9. Tareas programadas ----------
select cron.unschedule(jobid) from cron.job where jobname in ('revisar-avisos', 'vaciar-papelera');
select cron.schedule('revisar-avisos', '*/10 * * * *', $$ select privado.revisar_avisos() $$);
select cron.schedule('vaciar-papelera', '37 4 * * *', $$
  delete from public.patrocinios where borrado < now() - interval '30 days';
  delete from public.mensajes    where borrado < now() - interval '30 days';
  delete from privado.registro   where cuando < now() - interval '12 months';
$$);

-- Comprobación: «correo de avisos» debe decir sí. Si dice FALTA, ejecuta:
--   update privado.ajustes set valor = 'el-correo@del-equipo' where clave = 'aviso_para';
select case when privado.ajuste('aviso_para') <> '' then 'sí' else 'FALTA' end as "correo de avisos",
       (select count(*) from privado.admins where rol = 'admin') as administradores,
       (select count(*) from cron.job where jobname in ('revisar-avisos', 'vaciar-papelera', 'borrar-datos-antiguos', 'limpiar-votos-visitas')) as "tareas (deben ser 4)";
