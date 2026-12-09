-- SOMA · Supabase · paso 2 (YA EJECUTADO el 9-dic-2026; se guarda como referencia)
-- Antes: select vault.create_secret('<clave de Resend>', 'resend_api_key');  (la clave NUNCA va en el repo)
-- El aviso de esta versión lo sustituye 003 por uno genérico (avisar_email).
create extension if not exists pg_net;
create or replace function public.esc_html(t text) returns text
language sql immutable as $$
  select replace(replace(replace(coalesce(nullif(t, ''), '—'), '&', '&amp;'), '<', '&lt;'), '>', '&gt;')
$$;
revoke execute on function public.esc_html(text) from public, anon, authenticated;
-- (función avisar_patrocinio y trigger aviso_email: ver historial; los reemplaza 003)
