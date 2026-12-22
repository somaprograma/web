-- Pruebas de la base de datos con personas inventadas. Se ejecutan en un Postgres local (ver tests/test_bd.py), nunca en Supabase.
-- Cada comprobación que falla detiene todo con un error que dice cuál es.
\set ON_ERROR_STOP on
set client_min_messages = notice;

create schema pruebas;
grant usage on schema pruebas to anon, authenticated;

-- Actúa como lo haría la API: con un rol, una conexión (IP) y, si ha entrado al panel, su correo
create function pruebas.soy(p_rol text, p_email text default null, p_ip text default '203.0.113.1') returns void language plpgsql as $$
begin
  perform set_config('request.headers', json_build_object('cf-connecting-ip', p_ip, 'x-forwarded-for', p_ip)::text, false);
  perform set_config('request.jwt.claims', json_build_object('role', p_rol, 'email', p_email)::text, false);
  perform set_config('role', p_rol, false);
end $$;
create function pruebas.dueno() returns void language plpgsql as $$ begin perform set_config('role', 'postgres', false); end $$;
create function pruebas.ok(p_que text, p_cond boolean) returns void language plpgsql as $$
begin
  if p_cond is not true then raise exception 'FALLA: %', p_que; end if;
  raise notice 'ok  %', p_que;
end $$;
create function pruebas.falla(p_que text, p_sql text, p_codigo text) returns void language plpgsql as $$
begin
  begin
    execute p_sql;
  exception when others then
    if sqlstate <> p_codigo then raise exception 'FALLA: % (error % en vez de %: %)', p_que, sqlstate, p_codigo, sqlerrm; end if;
    raise notice 'ok  %', p_que;
    return;
  end;
  raise exception 'FALLA: % (no dio error)', p_que;
end $$;
grant execute on all functions in schema pruebas to anon, authenticated;

create function pruebas.candidato(n int, p_ip text default null) returns void language plpgsql as $$
begin
  if p_ip is not null then perform set_config('request.headers', json_build_object('cf-connecting-ip', p_ip)::text, false); end if;
  insert into public.mensajes (tipo, motivo, nombre, email, mensaje, datos, mayor_edad, privacidad)
  values ('participa', 'Quiero ser uno de los 5', 'Persona Inventada ' || n, 'persona' || n || '@ejemplo.test', 'Mensaje inventado número ' || n,
          jsonb_build_object('postura', 'IDEOLOGIA-SECRETA'), true, true);
end $$;
create function pruebas.marca(n int) returns void language plpgsql as $$
begin
  insert into public.patrocinios (nombre, empresa, email, modalidad, objetivo, mensaje, privacidad)
  values ('Marca Inventada', 'Empresa ' || n, 'marca' || n || '@ejemplo.test', 'Mención', 'Ventas', 'Propuesta inventada ' || n, true);
end $$;
grant execute on all functions in schema pruebas to anon, authenticated;

insert into privado.admins (email, rol) values ('jefa@ejemplo.test', 'admin'), ('editor@ejemplo.test', 'editor') on conflict do nothing;
update privado.ajustes set valor = 'avisos@ejemplo.test' where clave = 'aviso_para';

-- ---------- Permisos ----------
do $$
declare t text; f text;
begin
  for t in select table_name from information_schema.tables where table_schema = 'public' order by 1 loop
    perform pruebas.ok('anon no tiene más permiso que añadir en ' || t,
      not has_table_privilege('anon', 'public.' || t, 'select') and not has_table_privilege('anon', 'public.' || t, 'update')
      and not has_table_privilege('anon', 'public.' || t, 'delete') and not has_table_privilege('anon', 'public.' || t, 'truncate')
      and not has_table_privilege('anon', 'public.' || t, 'insert'));
    perform pruebas.ok('un usuario con sesión tampoco puede tocar ' || t || ' directamente',
      not has_table_privilege('authenticated', 'public.' || t, 'select') and not has_table_privilege('authenticated', 'public.' || t, 'insert')
      and not has_table_privilege('authenticated', 'public.' || t, 'update') and not has_table_privilege('authenticated', 'public.' || t, 'delete'));
  end loop;
  select string_agg(p.proname, ', ' order by p.proname) into f from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'public' and has_function_privilege('anon', p.oid, 'execute');
  perform pruebas.ok('un visitante solo puede llamar a las funciones públicas (' || f || ')',
    f = 'agenda_publica, contar_visita, episodio_subtitulos, episodios_publico, ping, temas_votacion, votar');
  select string_agg(p.proname, ', ' order by p.proname) into f from pg_proc p join pg_namespace n on n.oid = p.pronamespace
   where n.nspname = 'privado' and (has_function_privilege('anon', p.oid, 'execute') or has_function_privilege('authenticated', p.oid, 'execute'));
  perform pruebas.ok('nada del esquema privado es accesible desde fuera', f is null);
end $$;

select pruebas.soy('anon');
select pruebas.falla('un visitante no puede fijar la fecha (se saltaría el límite)', $$insert into patrocinios (nombre,empresa,email,modalidad,objetivo,mensaje,privacidad,creado) values ('a','b','a@b.co','x','y','mensaje largo',true,'2001-01-01')$$, '42501');
select pruebas.falla('un visitante no puede fijar el estado ni la nota interna', $$insert into mensajes (tipo,motivo,nombre,email,mensaje,privacidad,estado) values ('contacto','x','a','a@b.co','mensaje largo',true,'descartado')$$, '42501');
select pruebas.falla('un visitante no puede leer mensajes', 'select * from mensajes', '42501');
select pruebas.falla('un visitante no puede abrir el panel', 'select panel_resumen()', '42501');
select pruebas.falla('sin consentimiento no se guarda', $$insert into mensajes (tipo,motivo,nombre,email,mensaje,privacidad) values ('contacto','x','a','a@b.co','mensaje largo',false)$$, '23514');
select pruebas.falla('un menor no puede apuntarse', $$insert into mensajes (tipo,motivo,nombre,email,mensaje,privacidad,mayor_edad) values ('participa','x','a','a@b.co','mensaje largo',true,false)$$, '23514');

-- ---------- Roles ----------
select pruebas.soy('authenticated', 'intruso@ejemplo.test');
do $$
declare q text;
begin
  foreach q in array array['panel_resumen()', 'panel_temas()', 'panel_visitas()', 'panel_agenda()', $q$panel_mensajes('participa')$q$, 'panel_exportar()', 'panel_salud()',
      'panel_actividad()', 'panel_episodios()', $q$panel_borrar_mensaje('participa', 1)$q$, $q$panel_restaurar_mensaje('participa', 1)$q$, $q$panel_marcar('participa', 1, 'nuevo', '')$q$,
      $q$panel_tema_guardar(null, 'tema', '', true)$q$, 'panel_tema_borrar(1)', 'panel_agenda_borrar(1)',
      $q$panel_agenda_guardar(null, 'fecha', 'directo', '2030-01-01', 1, '', '', '', '', true)$q$,
      $q$panel_episodio_guardar('aaaaaaaaaaa', '{}', null, true)$q$] loop
    perform pruebas.falla('alguien con cuenta pero sin permiso no puede: ' || q, 'select ' || q, '42501');
  end loop;
end $$;
select pruebas.soy('authenticated', 'editor@ejemplo.test');
do $$
declare q text;
begin
  foreach q in array array[$q$panel_mensajes('participa')$q$, $q$panel_mensajes('patrocinio')$q$, 'panel_exportar()', 'panel_actividad()', $q$panel_borrar_mensaje('participa', 1)$q$,
      $q$panel_restaurar_mensaje('participa', 1)$q$, $q$panel_marcar('participa', 1, 'nuevo', '')$q$] loop
    perform pruebas.falla('un editor no llega a los datos personales: ' || q, 'select ' || q, '42501');
  end loop;
end $$;
select pruebas.ok('un editor ve el resumen sin contar solicitudes', (panel_resumen() ->> 'rol') = 'editor' and (panel_resumen() ->> 'participa_nuevos') is null);
select pruebas.ok('un editor puede añadir una fecha', panel_agenda_guardar(null, 'Directo de prueba', 'directo', '2030-01-01 20:00', 2, 'Barcelona', '', '', '', true) is not null);
select pruebas.ok('un editor puede añadir un tema', panel_tema_guardar(null, 'Tema de prueba', '', true) is not null);
-- Un token de visitante con el correo de la jefa no vale
select set_config('request.jwt.claims', '{"role":"anon","email":"jefa@ejemplo.test"}', false);
select pruebas.falla('el correo de una administradora sin sesión real no abre el panel', 'select panel_exportar()', '42501');

-- ---------- Avisos ----------
select pruebas.soy('anon', null, '203.0.113.10');
select pruebas.marca(1);
select pruebas.dueno();
select pruebas.ok('un patrocinio avisa con los datos y para responder directamente',
  (select body ->> 'reply_to' = 'marca1@ejemplo.test' and body ->> 'html' like '%Propuesta inventada 1%' and body -> 'to' = '["avisos@ejemplo.test"]' from net.http_request_queue order by id desc limit 1));
select pruebas.soy('anon', null, '203.0.113.11');
select pruebas.candidato(1);
select pruebas.dueno();
select pruebas.ok('el aviso de una candidatura no lleva nombre, correo, mensaje ni ideología',
  (select body::text !~* 'inventad|ejemplo\.test"[^]]*reply|IDEOLOGIA|persona1' and body ->> 'reply_to' is null from net.http_request_queue order by id desc limit 1));
insert into net._http_response (id, status_code) select peticion, 200 from privado.avisos where fila = 1 and tabla = 'patrocinios';
insert into net._http_response (id, status_code) select peticion, 429 from privado.avisos where tabla = 'mensajes';
select privado.revisar_avisos();
select pruebas.ok('un aviso aceptado queda como entregado', (select estado = 'entregado' from privado.avisos where tabla = 'patrocinios' and fila = 1));
select pruebas.ok('si Resend está saturado (429), el aviso vuelve a la cola', (select estado = 'pendiente' and detalle like '%429%' from privado.avisos where tabla = 'mensajes'));
update privado.avisos set ultimo = now() - interval '2 hours' where tabla = 'mensajes';
select privado.revisar_avisos();
select pruebas.ok('y se reintenta solo', (select estado = 'enviado' and intentos = 2 from privado.avisos where tabla = 'mensajes'));
insert into net._http_response (id, status_code) select peticion, 403 from privado.avisos where tabla = 'mensajes';
select privado.revisar_avisos();
select pruebas.ok('un error de configuración (403) no se repite y queda a la vista', (select estado = 'fallido' from privado.avisos where tabla = 'mensajes'));

delete from vault.secrets;
select pruebas.soy('anon', null, '203.0.113.12');
select pruebas.marca(2);
select pruebas.dueno();
select pruebas.ok('sin clave de Resend la solicitud se guarda igual', exists (select 1 from patrocinios where empresa = 'Empresa 2'));
select pruebas.ok('y el fallo queda anotado', (select detalle like '%clave de Resend%' from privado.avisos where tabla = 'patrocinios' and fila = (select id from patrocinios where empresa = 'Empresa 2')));
insert into vault.secrets values ('resend_api_key', 'otra-clave-de-mentira');
alter table privado.avisos rename to avisos_rota;
select pruebas.soy('anon', null, '203.0.113.13');
select pruebas.marca(3);
select pruebas.dueno();
alter table privado.avisos_rota rename to avisos;
select pruebas.ok('aunque se rompa todo el sistema de avisos, la solicitud se guarda', exists (select 1 from patrocinios where empresa = 'Empresa 3'));

-- ---------- Avalancha ----------
delete from privado.avisos; delete from net.http_request_queue;
do $$ begin
  perform pruebas.soy('anon');
  for i in 100..159 loop perform pruebas.candidato(i, '198.51.100.' || (i - 99)); end loop;
end $$;
select pruebas.marca(4);
select pruebas.dueno();
select pruebas.ok('60 candidaturas en una hora: se guardan todas', (select count(*) = 60 from mensajes where email ~ '^persona1\d\d@'));
select pruebas.ok('y una marca puede escribir en plena avalancha', exists (select 1 from patrocinios where empresa = 'Empresa 4'));
select pruebas.ok('sin mandar 60 correos', (select count(*) <= 12 from net.http_request_queue));
delete from net.http_request_queue;
select privado.revisar_avisos();
select pruebas.ok('el resto llega en un solo resumen', (select count(*) = 1 from net.http_request_queue where body ->> 'subject' like 'Hay % solicitudes nuevas%') and (select count(*) = 0 from privado.avisos where estado = 'pendiente'));
insert into net._http_response (id, status_code) select peticion, 500 from privado.avisos where tabla = 'resumen';
select privado.revisar_avisos();
select pruebas.ok('si el resumen falla, lo agrupado vuelve a la cola', (select count(*) >= 40 from privado.avisos where estado = 'pendiente'));

-- ---------- Límites ----------
select pruebas.soy('anon', null, '192.0.2.50');
insert into mensajes (tipo, motivo, nombre, email, mensaje, privacidad) values ('contacto', 'Otra cosa', 'Ana', 'ana@ejemplo.test', 'Doble clic en enviar', true);
insert into mensajes (tipo, motivo, nombre, email, mensaje, privacidad) values ('contacto', 'Otra cosa', 'Ana', 'ANA@ejemplo.test', 'Doble clic en enviar', true);
select pruebas.dueno();
select pruebas.ok('un mensaje enviado dos veces se guarda una', (select count(*) = 1 from mensajes where mensaje = 'Doble clic en enviar'));
select pruebas.soy('anon', null, '192.0.2.50');
insert into mensajes (tipo, motivo, nombre, email, mensaje, privacidad) values ('contacto', 'x', 'Ana', 'ana@ejemplo.test', 'Segundo mensaje', true), ('contacto', 'x', 'Ana', 'ana@ejemplo.test', 'Tercer mensaje', true);
select pruebas.falla('el cuarto mensaje en una hora del mismo correo se frena', $$insert into mensajes (tipo, motivo, nombre, email, mensaje, privacidad) values ('contacto', 'x', 'Ana', 'ana@ejemplo.test', 'Cuarto mensaje', true)$$, 'P0001');
do $$ begin
  for i in 200..216 loop perform pruebas.candidato(i); end loop;
end $$;
select pruebas.falla('una misma conexión no puede mandar más de 20 en una hora aunque cambie de correo', 'select pruebas.candidato(299)', 'P0001');
select pruebas.candidato(300, '192.0.2.51');
select pruebas.dueno();
select pruebas.ok('pero otra conexión sí puede', exists (select 1 from mensajes where email = 'persona300@ejemplo.test'));
select pruebas.ok('la dirección IP no se guarda', not exists (select 1 from privado.envios where huella like '%192.0.2%') and (select bool_and(huella ~ '^[0-9a-f]{64}$') from privado.envios));

-- ---------- Papelera y registro ----------
select pruebas.soy('authenticated', 'jefa@ejemplo.test');
select set_config('pruebas.id', (panel_mensajes('contacto') -> 0 ->> 'id'), false);
select panel_borrar_mensaje('contacto', current_setting('pruebas.id')::bigint);
select pruebas.ok('lo borrado sale de la lista', panel_mensajes('contacto')::text not like '%"id":' || current_setting('pruebas.id') || ',%');
select pruebas.ok('y está en la papelera', panel_mensajes('contacto', 'papelera')::text like '%"id":' || current_setting('pruebas.id') || ',%');
select panel_restaurar_mensaje('contacto', current_setting('pruebas.id')::bigint);
select pruebas.ok('se puede recuperar', panel_mensajes('contacto')::text like '%"id":' || current_setting('pruebas.id') || ',%');
select panel_borrar_mensaje('contacto', current_setting('pruebas.id')::bigint);
select panel_borrar_mensaje('contacto', current_setting('pruebas.id')::bigint);
select pruebas.ok('borrar desde la papelera es definitivo', panel_mensajes('contacto', 'papelera')::text not like '%"id":' || current_setting('pruebas.id') || ',%');
select pruebas.ok('queda anotado quién lo hizo', panel_actividad()::text like '%jefa@ejemplo.test%borrar del todo%');
select pruebas.ok('el registro no guarda datos personales', panel_actividad()::text !~* 'persona\d|marca\d|IDEOLOGIA|inventad');
select pruebas.ok('se pueden pedir más de 100 por tandas', json_array_length(panel_mensajes('participa')) <= 100 and json_array_length(panel_mensajes('participa', null, (panel_mensajes('participa') -> 10 ->> 'id')::bigint)) > 0);
select pruebas.ok('la copia trae todas las tablas', (select count(*) = 7 from json_object_keys(panel_exportar() -> 'tablas')));
select pruebas.ok('la copia no incluye claves ni la sal secreta', panel_exportar()::text !~* 'clave-de-mentira|sal_votos|huella');
select pruebas.ok('salud: cuenta los avisos fallidos y la última copia', (panel_salud() ->> 'ultima_copia') is not null and (panel_salud() ->> 'avisos_fallidos') is not null);

-- ---------- Conservación ----------
select pruebas.dueno();
insert into mensajes (tipo, motivo, nombre, email, mensaje, privacidad, creado) values ('contacto', 'x', 'Antiguo', 'antiguo@ejemplo.test', 'De hace tres años', true, now() - interval '3 years');
update mensajes set borrado = now() - interval '31 days' where email = 'persona300@ejemplo.test';
do $$ declare c text; begin
  for c in select command from cron.job where jobname in ('borrar-datos-antiguos', 'vaciar-papelera', 'limpiar-votos-visitas') loop execute c; end loop;
end $$;
select pruebas.ok('a los 24 meses se borra', not exists (select 1 from mensajes where email = 'antiguo@ejemplo.test'));
select pruebas.ok('la papelera se vacía a los 30 días', not exists (select 1 from mensajes where email = 'persona300@ejemplo.test'));

-- ---------- Episodios ----------
select pruebas.soy('authenticated', 'editor@ejemplo.test');
select panel_episodio_guardar('SECRETO-001', '{"titulo":"Título sin publicar"}', '1
00:00:01,000 --> 00:00:02,000
Texto sin publicar', false);
select pruebas.soy('anon');
select pruebas.ok('un borrador no se ve desde fuera', episodios_publico()::text = '[]' and episodio_subtitulos('SECRETO-001') is null);
select pruebas.soy('authenticated', 'editor@ejemplo.test');
select panel_episodio_guardar('SECRETO-001', '{"titulo":"Título aprobado","resumen":"Resumen"}', null, true);
select panel_episodio_guardar('SECRETO-001', '{"titulo":"Cambio posterior sin publicar"}');
select pruebas.soy('anon');
select pruebas.ok('la web ve lo último publicado, no lo que se está editando', (episodios_publico() -> 0 ->> 'titulo') = 'Título aprobado' and (episodios_publico() -> 0 ->> 'visible') = 'true'
  and episodio_subtitulos('SECRETO-001') like '%Texto sin publicar%');
select pruebas.soy('authenticated', 'editor@ejemplo.test');
select panel_episodio_guardar('SECRETO-001', '{"visible":false,"titulo":"Título que no debe salir"}', null, true);
select pruebas.soy('anon');
select pruebas.ok('de un episodio oculto no se da ni el título ni el texto', episodios_publico()::text = '[{"id": "SECRETO-001", "visible": false}]' and episodio_subtitulos('SECRETO-001') is null);
select pruebas.soy('authenticated', 'editor@ejemplo.test');
select pruebas.falla('no se acepta un identificador de vídeo raro', $$select panel_episodio_guardar('../../x', '{}', null, true)$$, '23514');
select pruebas.falla('no se acepta un archivo que no sea de subtítulos', $$select panel_episodio_guardar('SECRETO-001', '{}', '<script>')$$, 'P0001');

-- ---------- Votos y visitas ----------
select pruebas.soy('anon', null, '203.0.113.77');
select count(*) from votar((select (temas_votacion()).id limit 1));
select set_config('request.headers', '{"cf-connecting-ip":"203.0.113.77","x-forwarded-for":"9.9.9.9, 203.0.113.77"}', false);
select pruebas.falla('no se puede votar dos veces falseando la dirección', 'select * from votar((select (temas_votacion()).id limit 1))', 'P0001');
select contar_visita('//otra-web.test/entra', 'google.com'), contar_visita('/episodios/uno/', 'google.com'), contar_visita('/episodios/uno/', 'google.com'), contar_visita('/<script>', '');
select pruebas.dueno();
select pruebas.ok('el contador rechaza direcciones de otras webs y suma las buenas', (select count(*) = 1 and max(n) = 2 from visitas));

select 'TODAS LAS PRUEBAS DE LA BASE DE DATOS CORRECTAS' as resultado;
