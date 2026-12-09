// SOMA — interacción de la web (sin librerías ni servicios de terceros).
// 1. Menú móvil · 2. Datos en vivo de YouTube · 3. Reproductor ligero · 4. Fichas (dialogs)
// 5. Archivo de episodios (buscador y filtros) · 6. Formularios que guardan en Supabase

(function () {
  'use strict';
  var body = document.body;
  var SB_URL = body.getAttribute('data-supabase');
  var SB_KEY = body.getAttribute('data-key');
  var CONTACT = body.getAttribute('data-email') || 'equipoprogramasoma@gmail.com';

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  function compact(n) {
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace('.', ',').replace(',0', '') + ' M';
    if (n >= 1e3) return Math.round(n / 1e3) + ' K';
    return String(n);
  }
  function full(n) { return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.'); }

  // ---------- 1. Menú móvil ----------
  var menuBtn = $('.menu-btn');
  var menu = $('#menu');
  if (menuBtn && menu) {
    var setMenu = function (open) {
      menuBtn.setAttribute('aria-expanded', open ? 'true' : 'false');
      menu.hidden = !open;
      body.classList.toggle('menu-open', open);
    };
    menuBtn.addEventListener('click', function () { setMenu(menu.hidden); });
    menu.addEventListener('click', function (e) { if (e.target.closest('a')) setMenu(false); });
    document.addEventListener('keydown', function (e) { if (e.key === 'Escape' && !menu.hidden) { setMenu(false); menuBtn.focus(); } });
    window.addEventListener('resize', function () { if (window.innerWidth > 900 && !menu.hidden) setMenu(false); });
  }

  // ---------- 2. Datos en vivo de YouTube ----------
  function applyYoutube(data) {
    var ch = data.channel || {};
    $all('[data-channel]').forEach(function (el) {
      var k = el.getAttribute('data-channel');
      if (typeof ch[k] === 'number') el.textContent = k === 'subscribers' ? full(ch[k]) : compact(ch[k]);
    });
    var vids = data.videos || {};
    $all('[data-views]').forEach(function (el) {
      var v = vids[el.getAttribute('data-views')];
      if (v && typeof v.views === 'number') el.textContent = compact(v.views);
    });
    var up = $('#updated');
    if (up && data.updated) {
      var d = new Date(data.updated);
      if (!isNaN(d)) up.textContent = 'Cifras del canal actualizadas el ' + d.toLocaleDateString('es-ES', { day: 'numeric', month: 'long', year: 'numeric' }) + '.';
    }
  }
  if ($('[data-channel], [data-views], #updated')) {
    fetch('/data/youtube.json', { cache: 'no-cache' })
      .then(function (r) { return r.ok ? r.json() : null; })
      .then(function (d) { if (d) applyYoutube(d); })
      .catch(function () { /* se quedan las cifras del HTML */ });
  }

  // ---------- 3. Reproductor ligero ----------
  var lp = $('#latest-player');
  if (lp) lp.addEventListener('click', function (e) {
    if (!e.target.closest('.player-btn')) return;
    var f = document.createElement('iframe');
    f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(lp.getAttribute('data-id')) + '?autoplay=1&rel=0';
    f.title = ($('#latest-title') && $('#latest-title').textContent) || 'Último debate de SOMA';
    f.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
    f.referrerPolicy = 'strict-origin-when-cross-origin';
    f.allowFullscreen = true;
    lp.innerHTML = '';
    lp.appendChild(f);
    f.focus();
  });

  // Miniatura rota: se oculta
  $all('.ep-thumb').forEach(function (img) {
    function drop() { img.style.visibility = 'hidden'; }
    if (img.complete && img.naturalWidth === 0) drop(); else img.addEventListener('error', drop);
  });

  // ---------- 4. Fichas (dialogs) ----------
  var lastOpener = null;
  $all('[data-open]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var dlg = document.getElementById(btn.getAttribute('data-open'));
      if (!dlg || typeof dlg.showModal !== 'function') return;
      lastOpener = btn;
      dlg.showModal();
      body.classList.add('modal-open');
      var box = $('.profile-inner', dlg) || $('.fx-inner', dlg); if (box) box.scrollTop = 0;
    });
  });
  $all('dialog.profile').forEach(function (dlg) {
    $all('[data-close]', dlg).forEach(function (b) { b.addEventListener('click', function () { dlg.close(); }); });
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener('close', function () { body.classList.remove('modal-open'); if (lastOpener) lastOpener.focus(); });
  });

  // ---------- 5. Archivo de episodios ----------
  var list = $('#arch-list');
  if (list) {
    var items = $all('.arch-item', list);
    var q = $('#arch-q'), sort = $('#arch-sort'), onlyFull = $('#arch-full');
    var count = $('#arch-count'), empty = $('#arch-empty');
    var chips = $all('[data-filter-format]');
    var params = new URLSearchParams(location.search);
    var state = { q: params.get('q') || '', format: params.get('formato') || '', sort: params.get('orden') === 'views' ? 'views' : 'date', full: params.get('todo') !== '1' };
    var norm = function (s) { return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); };

    var run = function () {
      var words = norm(state.q).split(/\s+/).filter(Boolean);
      var shown = 0;
      var sorted = items.slice().sort(function (a, b) {
        if (state.sort === 'views') return (+b.getAttribute('data-views')) - (+a.getAttribute('data-views'));
        return (b.getAttribute('data-date') || '').localeCompare(a.getAttribute('data-date') || '');
      });
      sorted.forEach(function (li) {
        var text = norm(li.getAttribute('data-text'));
        var ok = (!state.format || li.getAttribute('data-format') === state.format) &&
          (!state.full || li.getAttribute('data-kind') === 'programa') &&
          words.every(function (w) { return text.indexOf(w) !== -1; });
        li.hidden = !ok;
        if (ok) shown++;
        list.appendChild(li);
      });
      count.textContent = shown + (shown === 1 ? ' vídeo' : ' vídeos');
      empty.hidden = shown !== 0;
      chips.forEach(function (c) { c.setAttribute('aria-pressed', c.getAttribute('data-filter-format') === state.format ? 'true' : 'false'); });
      var p = new URLSearchParams();
      if (state.q) p.set('q', state.q);
      if (state.format) p.set('formato', state.format);
      if (state.sort === 'views') p.set('orden', 'views');
      if (!state.full) p.set('todo', '1');
      history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : ''));
    };
    q.value = state.q; sort.value = state.sort; onlyFull.checked = state.full;
    var t;
    q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { state.q = q.value.trim(); run(); }, 120); });
    sort.addEventListener('change', function () { state.sort = sort.value; run(); });
    onlyFull.addEventListener('change', function () { state.full = onlyFull.checked; run(); });
    chips.forEach(function (c) { c.addEventListener('click', function () { state.format = c.getAttribute('data-filter-format'); if (state.format) { state.full = true; onlyFull.checked = true; } run(); }); });
    run();
  }

  // ---------- 6. Formularios (Supabase) ----------
  var EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  var URL_RE = /^(https?:\/\/)?([\w-]+\.)+[a-z]{2,}(\/\S*)?$/i;

  function fieldError(field, msg) {
    var wrap = field.closest('.field');
    var err = wrap && $('.field-error', wrap);
    if (err) { if (!err.id) err.id = 'e-' + (field.id || field.name.replace(/\W/g, '')); err.textContent = msg; field.setAttribute('aria-describedby', err.id); }
    if (msg) field.setAttribute('aria-invalid', 'true'); else field.removeAttribute('aria-invalid');
  }

  function validate(field) {
    var v = (field.value || '').trim();
    var bad = false;
    if (field.type === 'checkbox') bad = field.required && !field.checked;
    else if (field.required && !v) bad = true;
    else if (v && field.minLength > 0 && v.length < field.minLength) bad = true;
    else if (v && field.type === 'email' && !EMAIL_RE.test(v)) bad = true;
    else if (v && field.getAttribute('data-type') === 'url' && !URL_RE.test(v)) bad = true;
    fieldError(field, bad ? (field.getAttribute('data-msg') || 'Revisa este campo.') : '');
    return !bad;
  }

  $all('form[data-table]').forEach(function (form) {
    var table = form.getAttribute('data-table');
    var status = $('.form-status', form);
    var submit = $('button[type="submit"]', form);
    var done = form.nextElementSibling && form.nextElementSibling.classList.contains('form-done') ? form.nextElementSibling : null;
    var label = submit.innerHTML;
    var loadedAt = Date.now();
    var fields = $all('input:not([type="hidden"]):not([name="_gotcha"]), select, textarea', form);

    fields.forEach(function (f) {
      f.addEventListener('blur', function () { if (f.value || f.getAttribute('aria-invalid')) validate(f); });
      ['input', 'change'].forEach(function (ev) { f.addEventListener(ev, function () { if (f.getAttribute('aria-invalid')) validate(f); }); });
    });

    var setStatus = function (msg, isError) { status.textContent = msg; status.classList.toggle('is-error', !!isError); };
    var setLoading = function (on) {
      submit.disabled = on;
      form.setAttribute('aria-busy', on ? 'true' : 'false');
      submit.innerHTML = on ? '<span class="spinner" aria-hidden="true"></span> Enviando…' : label;
    };
    var showDone = function () { form.hidden = true; if (done) { done.hidden = false; done.focus(); } };
    var reset = function () { form.reset(); fields.forEach(function (f) { fieldError(f, ''); }); setStatus(''); if (done) done.hidden = true; form.hidden = false; loadedAt = Date.now(); };
    if (done) { var again = $('[data-again]', done); if (again) again.addEventListener('click', function () { reset(); fields[0].focus(); }); }

    form.addEventListener('submit', function (e) {
      e.preventDefault();
      setStatus('');
      var firstBad = null;
      fields.forEach(function (f) { if (!validate(f) && !firstBad) firstBad = f; });
      if (firstBad) { setStatus('Revisa los campos marcados.', true); firstBad.focus(); return; }

      // Antispam: campo trampa relleno o envío en menos de 3 segundos → se descarta en silencio
      var trap = $('[name="_gotcha"]', form);
      if ((trap && trap.value) || Date.now() - loadedAt < 3000) { showDone(); return; }

      var payload = {}, datos = {};
      $all('input, select, textarea', form).forEach(function (f) {
        if (!f.name || f.name === '_gotcha') return;
        var v = f.type === 'checkbox' ? f.checked : (f.value.trim() || null);
        if (f.getAttribute('data-type') === 'url' && v && !/^https?:\/\//i.test(v)) v = 'https://' + v;
        if (f.name.indexOf('datos.') === 0) { if (v !== null) datos[f.name.slice(6)] = v; }
        else payload[f.name] = v;
      });
      if (Object.keys(datos).length) payload.datos = datos;

      setLoading(true);
      var ctrl = window.AbortController ? new AbortController() : null;
      var timer = ctrl && setTimeout(function () { ctrl.abort(); }, 15000);
      fetch(SB_URL + '/rest/v1/' + table, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json', apikey: SB_KEY, Prefer: 'return=minimal' },
        body: JSON.stringify(payload),
        signal: ctrl ? ctrl.signal : undefined
      })
        .then(function (r) {
          setLoading(false);
          if (r.ok) { showDone(); return; }
          return r.json().catch(function () { return {}; }).then(function (b) {
            var limited = b && /demasiad/i.test(b.message || '');
            setStatus(limited
              ? 'Has enviado varios mensajes seguidos. Espera un rato o escríbenos a ' + CONTACT + '.'
              : 'No hemos podido enviarlo. Inténtalo de nuevo o escríbenos a ' + CONTACT + '.', true);
          });
        })
        .catch(function () { setLoading(false); setStatus('No hay conexión o el servidor no responde. Inténtalo de nuevo o escríbenos a ' + CONTACT + '.', true); })
        .then(function () { if (timer) clearTimeout(timer); });
    });
  });

  // Enlaces que preseleccionan una opción del formulario (modalidad / motivo)
  $all('[data-modalidad], [data-motivo]').forEach(function (a) {
    a.addEventListener('click', function () {
      var sel = a.hasAttribute('data-modalidad') ? $('select[name="modalidad"]') : $('select[name="motivo"]');
      if (!sel) return;
      var form = sel.closest('form');
      if (form && form.hidden) { var d = form.nextElementSibling; if (d) d.hidden = true; form.hidden = false; }
      sel.value = a.getAttribute('data-modalidad') || a.getAttribute('data-motivo');
      fieldError(sel, '');
      setTimeout(function () { var first = form && $('input:not([type="hidden"]), textarea', form); if (first) first.focus({ preventScroll: true }); }, 450);
    });
  });
})();
