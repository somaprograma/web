// SOMA — panel privado (/admin/). Solo se carga en esa página.
// Entrada con enlace mágico de Supabase Auth; los permisos los comprueba la base de datos (privado.admins).
// La sesión se guarda en sessionStorage de esta pestaña (se borra al cerrarla). Nada de esto afecta a los visitantes.

(function () {
  'use strict';
  var body = document.body;
  var SB = body.getAttribute('data-supabase');
  var KEY = body.getAttribute('data-key');
  var STORE = 'soma-admin';
  var session = null;
  var current = 'resumen';

  function $(s, r) { return (r || document).querySelector(s); }
  function $all(s, r) { return Array.prototype.slice.call((r || document).querySelectorAll(s)); }
  function el(tag, attrs, kids) {
    var n = document.createElement(tag);
    if (attrs) Object.keys(attrs).forEach(function (k) {
      if (k === 'text') n.textContent = attrs[k];
      else if (k === 'class') n.className = attrs[k];
      else if (k.indexOf('on') === 0) n.addEventListener(k.slice(2), attrs[k]);
      else if (attrs[k] === true) n.setAttribute(k, '');
      else if (attrs[k] !== false && attrs[k] != null) n.setAttribute(k, attrs[k]);
    });
    (kids || []).forEach(function (c) { if (c != null) n.appendChild(typeof c === 'string' ? document.createTextNode(c) : c); });
    return n;
  }
  function num(n) { return String(n || 0).replace(/\B(?=(\d{3})+(?!\d))/g, '.'); }
  function fecha(s) {
    var d = new Date(s);
    return d.toLocaleDateString('es-ES', { day: 'numeric', month: 'short', year: 'numeric' }) + ' · ' +
      d.toLocaleTimeString('es-ES', { hour: '2-digit', minute: '2-digit' });
  }
  function status(msg, err) {
    var s = $('#adm-status');
    s.textContent = msg || '';
    s.classList.toggle('is-error', !!err);
  }

  // ---------- Sesión ----------
  function save(s) {
    session = s;
    try { if (s) sessionStorage.setItem(STORE, JSON.stringify(s)); else sessionStorage.removeItem(STORE); } catch (e) { /* sin almacenamiento: vale con memoria */ }
  }
  function fromAuth(d) {
    return { access_token: d.access_token, refresh_token: d.refresh_token,
      expires_at: Date.now() + (Number(d.expires_in) || 3600) * 1000, email: d.email || (d.user && d.user.email) || '' };
  }
  function emailFromToken(t) {
    try { return JSON.parse(atob(t.split('.')[1].replace(/-/g, '+').replace(/_/g, '/'))).email || ''; } catch (e) { return ''; }
  }

  function refresh() {
    if (!session || !session.refresh_token) return Promise.reject(new Error('sin sesión'));
    return fetch(SB + '/auth/v1/token?grant_type=refresh_token', {
      method: 'POST', headers: { 'Content-Type': 'application/json', apikey: KEY },
      body: JSON.stringify({ refresh_token: session.refresh_token })
    }).then(function (r) { if (!r.ok) throw new Error('caducada'); return r.json(); })
      .then(function (d) { save(fromAuth(d)); });
  }
  function token() {
    if (session && session.expires_at - Date.now() > 60000) return Promise.resolve(session.access_token);
    return refresh().then(function () { return session.access_token; });
  }

  function rpc(fn, args) {
    return token().then(function (t) {
      return fetch(SB + '/rest/v1/rpc/' + fn, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', apikey: KEY, Authorization: 'Bearer ' + t },
        body: JSON.stringify(args || {})
      });
    }).then(function (r) {
      if (r.status === 204) return null;
      return r.json().catch(function () { return null; }).then(function (b) {
        if (!r.ok) {
          var e = new Error((b && b.message) || ('Error ' + r.status));
          e.status = r.status; e.code = b && b.code;
          throw e;
        }
        return b;
      });
    });
  }

  function fail(e) {
    if (e && (e.code === '42501' || /autorizado/i.test(e.message))) {
      status('Tu correo no está en la lista de administradores. Pide que lo añadan en supabase/005_panel.sql.', true);
    } else if (e && /caducada|sin sesión|JWT/i.test(e.message)) {
      logout(true);
      $('#adm-login-status').textContent = 'La sesión ha caducado. Vuelve a pedir el enlace.';
    } else if (e && e.status === 404) {
      status('El panel aún no está activado en Supabase (falta ejecutar supabase/005_panel.sql).', true);
    } else {
      status('No se ha podido completar: ' + ((e && e.message) || 'sin conexión') + '.', true);
    }
  }

  function showApp() {
    $('#adm-login').hidden = true;
    $('#adm-app').hidden = false;
    $('#adm-user').textContent = 'Has entrado como ' + (session.email || 'administrador');
    show(current);
  }
  function logout(silent) {
    var t = session && session.access_token;
    save(null);
    if (t && !silent) fetch(SB + '/auth/v1/logout', { method: 'POST', headers: { apikey: KEY, Authorization: 'Bearer ' + t } }).catch(function () {});
    $('#adm-app').hidden = true;
    $('#adm-login').hidden = false;
    $('#adm-view').textContent = '';
  }

  // ---------- Entrada ----------
  $('#adm-login-form').addEventListener('submit', function (ev) {
    ev.preventDefault();
    var email = $('#adm-email').value.trim().toLowerCase();
    var st = $('#adm-login-status');
    if (!/^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(email)) { st.textContent = 'Escribe un correo válido.'; return; }
    var btn = ev.target.querySelector('button');
    btn.disabled = true;
    st.textContent = 'Enviando…';
    var back = location.origin + '/admin/';
    fetch(SB + '/auth/v1/otp?redirect_to=' + encodeURIComponent(back), {
      method: 'POST', headers: { 'Content-Type': 'application/json', apikey: KEY },
      body: JSON.stringify({ email: email, create_user: false })
    }).then(function (r) {
      btn.disabled = false;
      // Mismo mensaje exista o no la cuenta, para no revelar quién es administrador
      if (r.ok || r.status === 400 || r.status === 422) {
        st.textContent = 'Si ese correo tiene acceso, te acaba de llegar un enlace. Ábrelo en este mismo navegador (revisa también Spam).';
      } else if (r.status === 429) {
        st.textContent = 'Has pedido demasiados enlaces seguidos. Espera unos minutos.';
      } else {
        st.textContent = 'No se ha podido enviar el enlace (' + r.status + '). Inténtalo de nuevo.';
      }
    }).catch(function () { btn.disabled = false; st.textContent = 'Sin conexión. Inténtalo de nuevo.'; });
  });
  $('#adm-logout').addEventListener('click', function () { logout(false); });

  // ---------- Pestañas ----------
  $all('[data-tab]').forEach(function (b) {
    b.addEventListener('click', function () { show(b.getAttribute('data-tab')); });
  });
  function show(tab) {
    current = tab;
    $all('[data-tab]').forEach(function (b) { b.setAttribute('aria-selected', b.getAttribute('data-tab') === tab ? 'true' : 'false'); });
    status('Cargando…');
    var view = $('#adm-view');
    var job = tab === 'resumen' ? vResumen(view) : tab === 'temas' ? vTemas(view) : tab === 'agenda' ? vAgenda(view) : tab === 'visitas' ? vVisitas(view, 30) : vMensajes(view, tab, '');
    job.then(function () { status(''); }).catch(fail);
  }

  // ---------- Resumen ----------
  function vResumen(view) {
    return rpc('panel_resumen').then(function (d) {
      function card(n, label, tab) {
        return el('button', { type: 'button', class: 'adm-stat', onclick: function () { show(tab); } }, [
          el('strong', { text: num(n) }), el('span', { text: label })]);
      }
      view.textContent = '';
      view.appendChild(el('div', { class: 'adm-stats' }, [
        card(d.participa_nuevos, 'candidaturas nuevas', 'participa'),
        card(d.contacto_nuevos, 'mensajes nuevos', 'contacto'),
        card(d.patrocinio_nuevos, 'patrocinios nuevos', 'patrocinio'),
        card(d.visitas_7, 'visitas · 7 días', 'visitas'),
        card(d.visitas_30, 'visitas · 30 días', 'visitas'),
        card(d.votos_30, 'votos · 30 días', 'temas')
      ]));
    });
  }

  // ---------- Votación ----------
  function temaForm(t, onDone) {
    var tit = el('input', { type: 'text', id: 'tt-' + (t ? t.id : 'new'), maxlength: '140', required: true, value: t ? t.titulo : '' });
    var des = el('textarea', { id: 'td-' + (t ? t.id : 'new'), maxlength: '400', rows: '2' });
    des.value = t ? t.descripcion : '';
    var act = el('input', { type: 'checkbox', id: 'ta-' + (t ? t.id : 'new') });
    act.checked = t ? t.activo : true;
    var f = el('form', { class: 'form adm-form' }, [
      el('div', { class: 'field full' }, [el('label', { for: tit.id, text: 'Tema' }), tit]),
      el('div', { class: 'field full' }, [el('label', { for: des.id, text: 'Descripción (opcional)' }), des]),
      el('label', { class: 'adm-check full' }, [act, ' Visible en /vota/']),
      el('div', { class: 'full adm-actions' }, [el('button', { class: 'btn btn-gold adm-small', type: 'submit', text: t ? 'Guardar' : 'Añadir tema' })])
    ]);
    f.addEventListener('submit', function (ev) {
      ev.preventDefault();
      if (tit.value.trim().length < 3) { status('El tema necesita al menos 3 letras.', true); return; }
      status('Guardando…');
      rpc('panel_tema_guardar', { p_id: t ? t.id : null, p_titulo: tit.value, p_descripcion: des.value, p_activo: act.checked, p_orden: t ? t.orden : 0 })
        .then(function () { status('Guardado.'); onDone(); }).catch(fail);
    });
    return f;
  }
  function vTemas(view) {
    return rpc('panel_temas').then(function (list) {
      view.textContent = '';
      var reload = function () { vTemas(view).catch(fail); };
      view.appendChild(el('h2', { class: 'adm-h', text: 'Añadir un tema' }));
      view.appendChild(temaForm(null, reload));
      view.appendChild(el('h2', { class: 'adm-h', text: 'Temas (' + list.length + ')' }));
      if (!list.length) view.appendChild(el('p', { class: 'b-small', text: 'Todavía no hay temas.' }));
      var ul = el('ul', { class: 'adm-list' });
      list.forEach(function (t) {
        var edit = el('details', { class: 'adm-edit' }, [el('summary', { text: 'Editar' }), temaForm(t, reload)]);
        var toggle = el('button', { type: 'button', class: 'btn btn-line adm-small', text: t.activo ? 'Ocultar' : 'Mostrar',
          onclick: function () {
            rpc('panel_tema_guardar', { p_id: t.id, p_titulo: t.titulo, p_descripcion: t.descripcion, p_activo: !t.activo, p_orden: t.orden })
              .then(reload).catch(fail);
          } });
        var del = el('button', { type: 'button', class: 'btn btn-line adm-small adm-danger', text: 'Borrar',
          onclick: function () {
            if (!confirm('¿Borrar «' + t.titulo + '» y sus ' + t.votos + ' votos? No se puede deshacer.')) return;
            rpc('panel_tema_borrar', { p_id: t.id }).then(reload).catch(fail);
          } });
        ul.appendChild(el('li', { class: 'adm-item' + (t.activo ? '' : ' is-off') }, [
          el('div', { class: 'adm-item-head' }, [
            el('strong', { text: t.titulo }),
            el('span', { class: 'adm-badge', text: num(t.votos) + ' votos' + (t.votos_7 ? ' · +' + t.votos_7 + ' esta semana' : '') }),
            t.activo ? null : el('span', { class: 'adm-badge is-muted', text: 'oculto' })
          ]),
          t.descripcion ? el('p', { class: 'b-small', text: t.descripcion }) : null,
          el('div', { class: 'adm-actions' }, [toggle, del]),
          edit
        ]));
      });
      view.appendChild(ul);
    });
  }

  // ---------- Agenda ----------
  var TIPOS = [['grabacion', 'Grabación con público'], ['directo', 'Directo'], ['estreno', 'Estreno'], ['evento', 'Evento']];
  function agendaForm(ev, onDone) {
    var k = ev ? ev.id : 'new';
    function field(label, input, full) {
      return el('div', { class: 'field' + (full ? ' full' : '') }, [el('label', { for: input.id, text: label }), input]);
    }
    var tit = el('input', { type: 'text', id: 'at-' + k, maxlength: '140', required: true, value: ev ? ev.titulo : '' });
    var tipo = el('select', { id: 'ay-' + k }, TIPOS.map(function (t) { return el('option', { value: t[0], text: t[1] }); }));
    tipo.value = ev ? ev.tipo : 'grabacion';
    var ini = el('input', { type: 'datetime-local', id: 'ai-' + k, required: true, value: ev ? ev.inicio : '' });
    var hrs = el('input', { type: 'number', id: 'ah-' + k, min: '0.5', max: '24', step: '0.5', value: ev ? String(ev.horas) : '2' });
    var lug = el('input', { type: 'text', id: 'al-' + k, maxlength: '200', value: ev ? ev.lugar : '', placeholder: 'Ciudad, sala… o «YouTube»' });
    var des = el('textarea', { id: 'ad-' + k, maxlength: '600', rows: '2' });
    des.value = ev ? ev.descripcion : '';
    var url = el('input', { type: 'url', id: 'au-' + k, value: ev ? ev.url : '', placeholder: 'https://… (entradas, directo…)' });
    var cta = el('input', { type: 'text', id: 'ac-' + k, maxlength: '40', value: ev ? ev.cta : '', placeholder: 'Conseguir entradas' });
    var pub = el('input', { type: 'checkbox', id: 'ap-' + k });
    pub.checked = ev ? ev.publicado : true;
    var f = el('form', { class: 'form adm-form' }, [
      field('Título', tit, true), field('Tipo', tipo), field('Fecha y hora (Madrid)', ini),
      field('Duración (horas)', hrs), field('Lugar', lug), field('Descripción (opcional)', des, true),
      field('Enlace (opcional)', url), field('Texto del botón (opcional)', cta),
      el('label', { class: 'adm-check full' }, [pub, ' Visible en la web']),
      el('div', { class: 'full adm-actions' }, [el('button', { class: 'btn btn-gold adm-small', type: 'submit', text: ev ? 'Guardar' : 'Añadir fecha' })])
    ]);
    f.addEventListener('submit', function (e) {
      e.preventDefault();
      if (tit.value.trim().length < 3 || !ini.value) { status('Pon al menos el título y la fecha.', true); return; }
      if (url.value.trim() && !/^https:\/\/\S+$/.test(url.value.trim())) { status('El enlace debe empezar por https://', true); return; }
      status('Guardando…');
      rpc('panel_agenda_guardar', { p_id: ev ? ev.id : null, p_titulo: tit.value, p_tipo: tipo.value, p_inicio: ini.value,
        p_horas: Number(hrs.value) || 2, p_lugar: lug.value, p_descripcion: des.value, p_url: url.value.trim(), p_cta: cta.value, p_publicado: pub.checked })
        .then(function () { status('Guardado. Aparecerá en la web en la próxima publicación (como mucho en 3 horas).'); onDone(); }).catch(fail);
    });
    return f;
  }
  function vAgenda(view) {
    return rpc('panel_agenda').then(function (list) {
      view.textContent = '';
      var reload = function () { vAgenda(view).catch(fail); };
      view.appendChild(el('h2', { class: 'adm-h', text: 'Añadir una fecha' }));
      view.appendChild(agendaForm(null, reload));
      view.appendChild(el('h2', { class: 'adm-h', text: 'Fechas (' + list.length + ')' }));
      if (!list.length) view.appendChild(el('p', { class: 'b-small', text: 'Todavía no hay fechas.' }));
      var ul = el('ul', { class: 'adm-list' });
      list.forEach(function (ev) {
        var d = new Date(ev.inicio);
        var cuando = d.toLocaleDateString('es-ES', { weekday: 'short', day: 'numeric', month: 'short', year: 'numeric' }) + ' · ' + ev.inicio.slice(11, 16) + ' h';
        var tipoTxt = (TIPOS.filter(function (t) { return t[0] === ev.tipo; })[0] || ['', ''])[1];
        var del = el('button', { type: 'button', class: 'btn btn-line adm-small adm-danger', text: 'Borrar',
          onclick: function () {
            if (!confirm('¿Borrar «' + ev.titulo + '»?')) return;
            rpc('panel_agenda_borrar', { p_id: ev.id }).then(reload).catch(fail);
          } });
        ul.appendChild(el('li', { class: 'adm-item' + (ev.publicado && !ev.pasado ? '' : ' is-off') }, [
          el('div', { class: 'adm-item-head' }, [
            el('strong', { text: ev.titulo }),
            el('span', { class: 'adm-badge', text: tipoTxt }),
            ev.pasado ? el('span', { class: 'adm-badge is-muted', text: 'pasada' }) : null,
            ev.publicado ? null : el('span', { class: 'adm-badge is-muted', text: 'oculta' })
          ]),
          el('p', { class: 'b-small', text: cuando + (ev.lugar ? ' · ' + ev.lugar : '') }),
          el('div', { class: 'adm-actions' }, [del]),
          el('details', { class: 'adm-edit' }, [el('summary', { text: 'Editar' }), agendaForm(ev, reload)])
        ]));
      });
      view.appendChild(ul);
    });
  }

  // ---------- Candidaturas, contacto y patrocinio ----------
  var LABELS = { postura: 'Tema o postura', lado: 'Lado', experiencia: 'Experiencia', disponibilidad: 'Disponibilidad',
    lugar: 'Lugar', redes: 'Redes', empresa: 'Empresa', web: 'Web', modalidad: 'Modalidad', objetivo: 'Objetivo',
    presupuesto: 'Presupuesto', novedades: 'Quiere novedades' };
  var ESTADOS = [['nuevo', 'Nuevo'], ['contactado', 'Contactado'], ['seleccionado', 'Seleccionado'], ['descartado', 'Descartado']];

  function vMensajes(view, tipo, filtro) {
    return rpc('panel_mensajes', { p_tipo: tipo, p_estado: filtro || null }).then(function (list) {
      view.textContent = '';
      var reload = function () { vMensajes(view, tipo, sel.value).catch(fail); };
      var sel = el('select', { id: 'adm-filtro' }, [el('option', { value: '', text: 'Todos' })].concat(
        ESTADOS.map(function (e) { return el('option', { value: e[0], text: e[1] }); })));
      sel.value = filtro || '';
      sel.addEventListener('change', reload);
      var q = el('input', { type: 'search', id: 'adm-q', placeholder: 'Nombre, tema, lugar…' });
      view.appendChild(el('div', { class: 'form adm-filters' }, [
        el('div', { class: 'field' }, [el('label', { for: 'adm-filtro', text: 'Estado' }), sel]),
        el('div', { class: 'field' }, [el('label', { for: 'adm-q', text: 'Buscar' }), q])
      ]));
      var count = el('p', { class: 'b-small', role: 'status' });
      view.appendChild(count);
      var ul = el('ul', { class: 'adm-list' });
      var items = list.map(function (m) {
        var d = m.datos || {};
        var sub = [m.motivo, d.empresa, d.postura, d.lado].filter(Boolean).join(' · ');
        var rows = Object.keys(d).filter(function (k) { return d[k] !== null && d[k] !== ''; }).map(function (k) {
          var v = d[k] === true ? 'Sí' : d[k] === false ? 'No' : String(d[k]);
          return el('div', { class: 'adm-row' }, [el('dt', { text: LABELS[k] || k }), el('dd', { text: v })]);
        });
        var est = el('select', { id: 'es-' + m.id }, ESTADOS.map(function (e) { return el('option', { value: e[0], text: e[1] }); }));
        est.value = m.estado;
        var nota = el('textarea', { id: 'no-' + m.id, rows: '2', maxlength: '2000' });
        nota.value = m.nota || '';
        var save = el('button', { type: 'button', class: 'btn btn-gold adm-small', text: 'Guardar',
          onclick: function () {
            status('Guardando…');
            rpc('panel_marcar', { p_tipo: tipo, p_id: m.id, p_estado: est.value, p_nota: nota.value })
              .then(function () { status('Guardado.'); reload(); }).catch(fail);
          } });
        var del = el('button', { type: 'button', class: 'btn btn-line adm-small adm-danger', text: 'Borrar',
          onclick: function () {
            if (!confirm('¿Borrar el mensaje de ' + m.nombre + '? No se puede deshacer.')) return;
            rpc('panel_borrar_mensaje', { p_tipo: tipo, p_id: m.id }).then(reload).catch(fail);
          } });
        var asunto = tipo === 'participa' ? 'SOMA · Tu candidatura' : tipo === 'patrocinio' ? 'SOMA · Patrocinio' : 'SOMA · ' + (m.motivo || 'Tu mensaje');
        var li = el('li', { class: 'adm-item' }, [
          el('details', {}, [
            el('summary', {}, [
              el('span', { class: 'adm-badge is-' + m.estado, text: m.estado }),
              el('strong', { text: m.nombre }),
              sub ? el('span', { class: 'adm-sub', text: sub }) : null,
              el('span', { class: 'adm-date', text: fecha(m.creado) })
            ]),
            el('dl', { class: 'adm-dl' }, [
              el('div', { class: 'adm-row' }, [el('dt', { text: 'Correo' }), el('dd', {}, [
                el('a', { href: 'mailto:' + m.email + '?subject=' + encodeURIComponent(asunto), text: m.email })])])
            ].concat(rows)),
            el('p', { class: 'adm-msg', text: m.mensaje }),
            el('div', { class: 'form adm-form' }, [
              el('div', { class: 'field' }, [el('label', { for: est.id, text: 'Estado' }), est]),
              el('div', { class: 'field full' }, [el('label', { for: nota.id, text: 'Nota interna' }), nota]),
              el('div', { class: 'full adm-actions' }, [save, del])
            ])
          ])
        ]);
        li.setAttribute('data-text', [m.nombre, m.email, sub, m.mensaje, Object.keys(d).map(function (k) { return d[k]; }).join(' ')].join(' ').toLowerCase());
        ul.appendChild(li);
        return li;
      });
      function apply() {
        var s = q.value.trim().toLowerCase(), n = 0;
        items.forEach(function (li) { var ok = !s || li.getAttribute('data-text').indexOf(s) !== -1; li.hidden = !ok; if (ok) n++; });
        count.textContent = n === 1 ? '1 resultado' : n + ' resultados';
      }
      q.addEventListener('input', apply);
      apply();
      view.appendChild(ul);
    });
  }

  // ---------- Visitas ----------
  function vVisitas(view, dias) {
    return rpc('panel_visitas', { p_dias: dias }).then(function (d) {
      view.textContent = '';
      var sel = el('select', { id: 'adm-dias' }, [[7, '7 días'], [30, '30 días'], [90, '90 días'], [365, '1 año']].map(function (o) {
        return el('option', { value: String(o[0]), text: o[1] });
      }));
      sel.value = String(dias);
      sel.addEventListener('change', function () { status('Cargando…'); vVisitas(view, Number(sel.value)).then(function () { status(''); }).catch(fail); });
      view.appendChild(el('div', { class: 'form adm-filters' }, [el('div', { class: 'field' }, [el('label', { for: 'adm-dias', text: 'Periodo' }), sel])]));
      view.appendChild(el('p', { class: 'adm-total' }, [el('strong', { text: num(d.total) }), ' visitas en ' + d.dias + ' días']));

      var max = Math.max.apply(null, d.por_dia.map(function (x) { return x.n; }).concat([1]));
      var bars = el('div', { class: 'adm-bars', role: 'img', 'aria-label': 'Visitas por día' });
      d.por_dia.forEach(function (x) {
        var b = el('span', { title: x.dia + ': ' + x.n });
        b.style.height = Math.max(2, Math.round(x.n / max * 100)) + '%';
        bars.appendChild(b);
      });
      view.appendChild(bars);

      function table(title, rows, key) {
        var wrap = el('div', { class: 'table-wrap', tabindex: '0', role: 'region', 'aria-label': title });
        wrap.appendChild(el('table', { class: 'adm-table' }, [
          el('caption', { text: title }),
          el('thead', {}, [el('tr', {}, [el('th', { scope: 'col', text: key === 'ruta' ? 'Página' : 'De dónde vienen' }), el('th', { scope: 'col', text: 'Visitas' })])]),
          el('tbody', {}, rows.map(function (r) {
            var name = key === 'ruta' ? el('a', { href: r.ruta, target: '_blank', rel: 'noopener', text: r.ruta }) : r.origen;
            return el('tr', {}, [el('td', {}, [name]), el('td', { text: num(r.n) })]);
          }))
        ]));
        return wrap;
      }
      view.appendChild(el('div', { class: 'adm-cols' }, [table('Páginas más vistas', d.rutas, 'ruta'), table('Origen de las visitas', d.origenes, 'origen')]));
      view.appendChild(el('p', { class: 'b-small', text: 'Contador propio sin cookies: no cuenta a quien tiene activado «No rastrear», así que la cifra real es algo mayor.' }));
    });
  }

  // ---------- Arranque ----------
  var h = new URLSearchParams(location.hash.slice(1));
  if (h.get('access_token')) {
    save(fromAuth({ access_token: h.get('access_token'), refresh_token: h.get('refresh_token'), expires_in: h.get('expires_in'),
      email: emailFromToken(h.get('access_token')) }));
    history.replaceState(null, '', location.pathname);
  } else if (h.get('error_description') || h.get('error')) {
    $('#adm-login-status').textContent = /expired|invalid/i.test(h.get('error_description') || h.get('error_code') || '')
      ? 'El enlace ha caducado o ya se usó. Pide uno nuevo.' : 'No se ha podido entrar: ' + (h.get('error_description') || h.get('error'));
    history.replaceState(null, '', location.pathname);
  } else {
    try { session = JSON.parse(sessionStorage.getItem(STORE) || 'null'); } catch (e) { session = null; }
  }
  if (session) showApp();
})();
