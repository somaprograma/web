// SOMA — interacción de la web (sin librerías ni servicios de terceros).
// 1. Menú móvil · 2. Compartir · 3. Reproductor ligero y saltos a un momento · 4. Fichas (dialogs)
// 5. Archivo (buscador, filtros y búsqueda en transcripciones) · 6. Formularios que guardan en Supabase
// 7. Buscar dentro de un episodio · 8. Votación de temas · 9. Contador de visitas anónimo · 10. Imprimir

(function () {
  'use strict';
  var body = document.body;
  var SB_URL = body.getAttribute('data-supabase');
  var SB_KEY = body.getAttribute('data-key');
  var CONTACT = body.getAttribute('data-email') || 'contacto@somaprograma.com';

  function $(sel, root) { return (root || document).querySelector(sel); }
  function $all(sel, root) { return Array.prototype.slice.call((root || document).querySelectorAll(sel)); }
  // Minúsculas y sin tildes. Tiene que dar lo mismo que sin_acentos() en build.py, que prepara el índice del buscador.
  function norm(s) { return (s || '').toLowerCase().normalize('NFD').replace(/[̀-ͯ]/g, ''); }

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

  // ---------- 2. Compartir ----------
  // Menú nativo en el móvil (WhatsApp, etc.); en ordenador copia el enlace
  function shareLink(url, title, btn) {
    var done = function (msg) {
      if (!btn) return;
      if (!btn.getAttribute('data-label')) btn.setAttribute('data-label', btn.textContent);
      btn.textContent = msg;
      setTimeout(function () { if (btn.textContent === msg) btn.textContent = btn.getAttribute('data-label'); }, 2200);
    };
    if (navigator.share && /Mobi|Android|iPhone|iPad/i.test(navigator.userAgent)) {
      navigator.share({ title: title, url: url }).catch(function () { /* cancelado */ });
    } else if (navigator.clipboard) {
      navigator.clipboard.writeText(url).then(function () { done('¡Enlace copiado!'); }, function () { window.prompt('Copia este enlace:', url); });
    } else {
      window.prompt('Copia este enlace:', url);
    }
  }

  // ---------- 3. Reproductor ligero ----------
  // YouTube solo se carga cuando alguien pulsa reproducir (o un minuto concreto): antes no hay ninguna conexión con Google.
  function clockText(sec) {
    var h = Math.floor(sec / 3600), m = Math.floor(sec % 3600 / 60), s = sec % 60;
    return (h ? h + ':' + (m < 10 ? '0' : '') : '') + m + ':' + (s < 10 ? '0' : '') + s;
  }
  function playAt(player, start) {
    var f = document.createElement('iframe');
    f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(player.getAttribute('data-id')) +
      '?autoplay=1&rel=0' + (start ? '&start=' + start : '');
    f.title = player.getAttribute('data-title') || ($('#latest-title') && $('#latest-title').textContent) || 'Vídeo de SOMA';
    f.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
    f.referrerPolicy = 'strict-origin-when-cross-origin';
    f.allowFullscreen = true;
    player.innerHTML = '';
    player.appendChild(f);
    f.focus();
  }
  $all('.player[data-id]').forEach(function (player) {
    player.addEventListener('click', function (e) {
      var btn = e.target.closest('.player-btn');
      if (btn) playAt(player, +(btn.getAttribute('data-start') || 0));
    });
  });
  var epPlayer = $('#reproductor');
  var shareEp = $('#share-ep');
  var shareAt = 0;
  var setShare = function (sec) {
    shareAt = sec || 0;
    if (!shareEp) return;
    var label = shareAt ? 'Compartir desde ' + clockText(shareAt) : 'Compartir';
    shareEp.setAttribute('data-label', label);
    if (shareEp.textContent !== '¡Enlace copiado!') shareEp.textContent = label;
  };
  if (shareEp) shareEp.addEventListener('click', function () {
    var url = location.origin + location.pathname + (shareAt ? '?t=' + shareAt : '');
    var title = shareEp.getAttribute('data-share-title') + (shareAt ? ' (desde ' + clockText(shareAt) + ')' : '') + ' — SOMA';
    shareLink(url, title, shareEp);
  });
  if (epPlayer) {
    // Enlace a un momento (?t=123): el botón de reproducir empieza ahí
    var t0 = parseInt(new URLSearchParams(location.search).get('t'), 10);
    if (t0 > 0) {
      setShare(t0);
      var pb = $('.player-btn', epPlayer);
      if (pb) {
        pb.setAttribute('data-start', t0);
        pb.setAttribute('aria-label', 'Reproducir desde el minuto ' + clockText(t0));
        var badge = document.createElement('span');
        badge.className = 'player-from';
        badge.textContent = 'Desde ' + clockText(t0);
        pb.appendChild(badge);
      }
    }
    document.addEventListener('click', function (e) {
      var a = e.target.closest('[data-seek]');
      if (!a) return;
      e.preventDefault();
      var sec = +a.getAttribute('data-seek');
      history.replaceState(null, '', location.pathname + '?t=' + sec);
      setShare(sec);
      playAt(epPlayer, sec);
      epPlayer.scrollIntoView({ behavior: 'smooth', block: 'center' });
    });
  }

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
    var texts = items.map(function (li) { return norm(li.getAttribute('data-text')); });
    var order = 'date';  // así vienen ya ordenados en el HTML

    var run = function () {
      var words = norm(state.q).split(/\s+/).filter(Boolean);
      var shown = 0;
      items.forEach(function (li, i) {
        var ok = (!state.format || li.getAttribute('data-format') === state.format) &&
          (!state.full || li.getAttribute('data-kind') === 'programa') &&
          words.every(function (w) { return texts[i].indexOf(w) !== -1; });
        li.hidden = !ok;
        if (ok) shown++;
      });
      if (state.sort !== order) {
        order = state.sort;
        var frag = document.createDocumentFragment();
        items.slice().sort(function (a, b) {
          if (order === 'views') return (+b.getAttribute('data-views')) - (+a.getAttribute('data-views'));
          return (b.getAttribute('data-date') || '').localeCompare(a.getAttribute('data-date') || '');
        }).forEach(function (li) { frag.appendChild(li); });
        list.appendChild(frag);
      }
      count.textContent = shown + (shown === 1 ? ' vídeo' : ' vídeos');
      empty.hidden = shown !== 0 || !state.q;
      searchSaid(state.q);
      chips.forEach(function (c) { c.setAttribute('aria-pressed', c.getAttribute('data-filter-format') === state.format ? 'true' : 'false'); });
      var p = new URLSearchParams();
      if (state.q) p.set('q', state.q);
      if (state.format) p.set('formato', state.format);
      if (state.sort === 'views') p.set('orden', 'views');
      if (!state.full) p.set('todo', '1');
      if (params.get('dicho') === '1' && state.q) p.set('dicho', '1');
      history.replaceState(null, '', location.pathname + (p.toString() ? '?' + p : ''));
    };
    // Búsqueda dentro de lo dicho en los programas (ver write_search en build.py). Un índice de pocos KB, según las dos primeras
    // letras, dice en qué programas sale cada palabra; el texto de un programa solo se descarga para enseñar sus momentos.
    var said = $('#said'), saidList = $('#said-list'), saidCount = $('#said-count'), saidMore = $('#said-more');
    var PAGE = 6, files = {}, lastSaid = null, saidTimer = null;
    var getFile = function (name) {
      if (!files[name]) {
        files[name] = fetch('/data/buscador/' + name).then(function (r) {
          if (r.status === 404) return null;  // nadie ha dicho una palabra que empiece por esas letras
          if (!r.ok) throw new Error(r.status);
          return r.json();
        });
        files[name].catch(function () { delete files[name]; });
      }
      return files[name];
    };
    // En qué programas sale una palabra y cuántas veces: {programa: veces}. Con 3 letras o más vale cualquier final (impuest → impuestos)
    var wordHits = function (w, open) {
      return getFile('i-' + w.slice(0, 2) + '.json').then(function (shard) {
        var out = {};
        Object.keys(shard || {}).forEach(function (k) {
          if (open && w.length > 2 ? k.indexOf(w) !== 0 : k !== w) return;
          for (var i = 0; i < shard[k].length; i += 2) out[shard[k][i]] = (out[shard[k][i]] || 0) + shard[k][i + 1];
        });
        return out;
      });
    };
    var isWordChar = function (c) { return /[a-z0-9ñ]/.test(c || ''); };
    var findAll = function (hay, needle) {
      var out = [], i = hay.indexOf(needle);
      while (i !== -1) {
        // Empieza palabra; con dos letras («IA») tiene que ser la palabra entera
        if (!isWordChar(hay.charAt(i - 1)) && (needle.length > 2 || !isWordChar(hay.charAt(i + needle.length)))) out.push(i);
        i = hay.indexOf(needle, i + 1);
      }
      return out;
    };
    var highlight = function (el, text, needles) {
      // Resalta sin innerHTML: el texto viene de YouTube y se trata siempre como texto
      var nt = norm(text), spans = [], last = 0;
      needles.forEach(function (nd) { findAll(nt, nd).forEach(function (p) { spans.push([p, p + nd.length]); }); });
      spans.sort(function (a, b) { return a[0] - b[0]; });
      spans.forEach(function (sp) {
        if (sp[0] < last) return;
        el.appendChild(document.createTextNode(text.slice(last, sp[0])));
        var m = document.createElement('mark'); m.textContent = text.slice(sp[0], sp[1]); el.appendChild(m);
        last = sp[1];
      });
      el.appendChild(document.createTextNode(text.slice(last)));
    };
    // Pinta un programa con los momentos en los que se dice. Devuelve false si al leer el texto resulta que no sale (frases)
    var drawEpisode = function (ep, segs, needles) {
      var hits = segs.filter(function (s) { var n = norm(s[1]); return needles.some(function (nd) { return findAll(n, nd).length; }); });
      if (!hits.length) return false;
      var li = document.createElement('li'); li.className = 'said-ep';
      var h = document.createElement('h3'); var a = document.createElement('a');
      a.href = ep.u; a.textContent = ep.t; h.appendChild(a);
      var c = document.createElement('span'); c.className = 'said-n'; c.textContent = hits.length + (hits.length === 1 ? ' momento' : ' momentos');
      h.appendChild(c); li.appendChild(h);
      var ul = document.createElement('ul'); ul.className = 'said-moments';
      var addMoments = function (from, to) {
        hits.slice(from, to).forEach(function (seg) {
          var item = document.createElement('li'), link = document.createElement('a');
          link.href = ep.u + '?t=' + seg[0];
          var ts = document.createElement('span'); ts.className = 'ts'; ts.textContent = clockText(seg[0]);
          var q2 = document.createElement('span'); highlight(q2, seg[1], needles);
          link.appendChild(ts); link.appendChild(document.createTextNode(' ')); link.appendChild(q2);
          var sh = document.createElement('button'); sh.type = 'button'; sh.className = 'share-mini';
          sh.textContent = 'Compartir'; sh.setAttribute('aria-label', 'Compartir este momento (' + clockText(seg[0]) + ')');
          sh.addEventListener('click', function () {
            shareLink(location.origin + ep.u + '?t=' + seg[0], ep.t + ' (desde ' + clockText(seg[0]) + ') — SOMA', sh);
          });
          item.appendChild(link); item.appendChild(sh); ul.appendChild(item);
        });
      };
      addMoments(0, 3);
      li.appendChild(ul);
      if (hits.length > 3) {
        var more = document.createElement('button'); more.type = 'button'; more.className = 'said-more';
        more.textContent = 'Ver los ' + hits.length + ' momentos';
        more.addEventListener('click', function () { addMoments(3, hits.length); more.remove(); });
        li.appendChild(more);
      }
      saidList.appendChild(li);
      return true;
    };
    var searchSaid = function (raw) {
      clearTimeout(saidTimer);
      var needle = norm(raw).replace(/["«»]/g, '').replace(/\s+/g, ' ').trim();
      var words = needle.match(/[a-z0-9]{2,}/g) || [];
      saidMore.hidden = true;
      if (!words.length) { said.hidden = true; lastSaid = null; return; }
      if (needle === lastSaid) return;
      lastSaid = needle;
      said.hidden = false;
      saidList.textContent = '';
      saidCount.textContent = 'Buscando en las transcripciones…';
      saidTimer = setTimeout(function () { findSaid(raw.trim(), needle, words); }, 200);  // mientras se escribe no se descarga nada
    };
    var findSaid = function (raw, needle, words) {
      var phrase = needle.indexOf(' ') !== -1;
      // «only fans» también encuentra «onlyfans» (y al revés no hace falta: sin espacios ya coincide)
      var joined = needle.replace(/[^a-z0-9]/g, '');
      var needles = phrase ? [needle, joined] : [needle];
      var fail = function () { if (lastSaid === needle) { lastSaid = null; saidCount.textContent = 'No se ha podido cargar la búsqueda en transcripciones. Inténtalo de nuevo.'; } };
      Promise.all([getFile('episodios.json')].concat(
        words.map(function (w, i) { return wordHits(w, i === words.length - 1); }), phrase ? [wordHits(joined, true)] : []
      )).then(function (res) {
        if (lastSaid !== needle) return;
        var eps = res[0], first = res[1], extra = phrase ? res[res.length - 1] : {}, total = 0;
        var found = Object.keys(first).filter(function (k) { return res.slice(2, 1 + words.length).every(function (h) { return h[k]; }); });
        Object.keys(extra).forEach(function (k) { if (found.indexOf(k) === -1) found.push(k); });
        found.forEach(function (k) { total += first[k] || 0; });
        found.sort(function (a, b) { return (first[b] || 0) - (first[a] || 0) || a - b; });
        var none = 'Nadie lo ha dicho todavía en un programa (o la transcripción automática lo escribió de otra forma).';
        if (!phrase && found.length) {
          saidCount.textContent = '«' + raw + '» aparece ' + total + (total === 1 ? ' vez' : ' veces') + ' en ' + found.length + (found.length === 1 ? ' programa' : ' programas') + '.';
        } else if (!found.length) saidCount.textContent = none;
        var next = 0, drawn = 0;
        // Va leyendo programas hasta enseñar PAGE; en las frases se saltan los que tienen las palabras pero no juntas
        var step = function (want) {
          if (lastSaid !== needle) return;
          var batch = found.slice(next, next + PAGE);
          next += batch.length;
          return Promise.all(batch.map(function (k) { return getFile('t-' + eps[k].id + '.json'); })).then(function (list) {
            if (lastSaid !== needle) return;
            batch.forEach(function (k, i) { if (drawEpisode(eps[k], list[i] || [], needles)) { drawn++; want--; } });
            if (want > 0 && next < found.length) return step(want);
            saidMore.hidden = next >= found.length;
            if (phrase) saidCount.textContent = !drawn && next >= found.length ? none
              : '«' + raw + '» aparece en ' + drawn + (drawn === 1 ? ' programa' : ' programas') + (next < found.length ? ' de los ' + next + ' que hemos mirado.' : '.');
            if (params.get('dicho') === '1') { params.delete('dicho'); said.scrollIntoView({ block: 'start' }); }
          });
        };
        saidMore.onclick = function () { saidMore.hidden = true; step(PAGE).catch(fail); };
        return step(PAGE);
      }).catch(fail);
    };

    q.value = state.q; sort.value = state.sort; onlyFull.checked = state.full;
    var t;
    q.addEventListener('input', function () { clearTimeout(t); t = setTimeout(function () { state.q = q.value.trim(); run(); }, 250); });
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

    // Sin este script el envío pondría los datos en la dirección de la página: por eso el botón nace desactivado
    var nojs = $('.form-nojs', form);
    if (nojs) nojs.remove();
    submit.disabled = false;

    var setStatus = function (msg, isError) { status.textContent = msg; status.classList.toggle('is-error', !!isError); };
    // Si algo falla, la persona no pierde lo escrito: puede mandarlo desde su propio correo
    var setFail = function (msg) {
      var text = fields.filter(function (f) { return f.type !== 'checkbox' && f.value.trim(); }).map(function (f) {
        var l = $('label[for="' + f.id + '"]', form);
        return (l ? l.textContent.replace(/\([^)]*\)/g, '').trim() : f.name) + ': ' + f.value.trim();
      }).join('\n\n');
      var a = document.createElement('a');
      a.href = 'mailto:' + CONTACT + '?subject=' + encodeURIComponent('Desde la web: ' + document.title.split(' — ')[0]) +
        '&body=' + encodeURIComponent(text.length > 1200 ? text.slice(0, 1200) + '…' : text);
      a.textContent = 'Enviarlo desde mi correo';
      setStatus(msg + ' ', true);
      status.appendChild(a);
    };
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

      // Antispam. Campo trampa relleno: no se envía, pero se dice (a veces lo rellena el autocompletado de una persona real).
      var trap = $('[name="_gotcha"]', form);
      if (trap && trap.value) { setFail('No hemos podido enviarlo desde aquí.'); return; }
      // Envío en menos de 3 segundos: se espera lo que falta y se manda
      setLoading(true);
      setTimeout(send, Math.max(0, 3000 - (Date.now() - loadedAt)));
    });

    var send = function () {
      var payload = {}, datos = {};
      $all('input, select, textarea', form).forEach(function (f) {
        if (!f.name || f.name === '_gotcha') return;
        var v = f.type === 'checkbox' ? f.checked : (f.value.trim() || null);
        if (f.getAttribute('data-type') === 'url' && v && !/^https?:\/\//i.test(v)) v = 'https://' + v;
        if (f.name.indexOf('datos.') === 0) { if (v !== null) datos[f.name.slice(6)] = v; }
        else payload[f.name] = v;
      });
      if (Object.keys(datos).length) payload.datos = datos;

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
            setFail(limited ? 'Has enviado varios mensajes seguidos. Espera un rato o mándanoslo por correo.'
              : 'No hemos podido enviarlo. Inténtalo de nuevo o mándanoslo por correo.');
          });
        })
        .catch(function () { setLoading(false); setFail('No hay conexión o el servidor no responde. Inténtalo de nuevo o mándanoslo por correo.'); })
        .then(function () { if (timer) clearTimeout(timer); });
    };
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

  // ---------- 7. Buscar dentro de un episodio ----------
  var trq = $('#tr-q');
  if (trq) {
    var trBody = $('#tr-body'), trDetails = $('#tr-details'), trCount = $('#tr-count');
    var lines = $all('p', trBody).map(function (p) {
      var text = p.textContent.replace(/^\s*[\d:]+\s*/, '');
      return { p: p, ts: p.firstElementChild, text: text, n: norm(text) };
    });
    var paint = function (l, needle) {
      // reescribe el texto (con o sin resaltado) siempre como nodos de texto, nunca como HTML
      while (l.p.childNodes.length > 1) l.p.removeChild(l.p.lastChild);
      l.p.appendChild(document.createTextNode(' '));
      var hits = 0, last = 0, i = needle ? l.n.indexOf(needle) : -1;
      while (i !== -1) {
        l.p.appendChild(document.createTextNode(l.text.slice(last, i)));
        var m = document.createElement('mark'); m.textContent = l.text.slice(i, i + needle.length); l.p.appendChild(m);
        last = i + needle.length; i = l.n.indexOf(needle, last); hits++;
      }
      l.p.appendChild(document.createTextNode(l.text.slice(last)));
      return hits;
    };
    var marked = [];
    var tt;
    var trRun = function () {
      var needle = norm(trq.value.trim());
      marked.forEach(function (l) { paint(l, ''); });
      marked = [];
      if (needle.length < 2) { trCount.textContent = ''; lines.forEach(function (l) { l.p.hidden = false; }); return; }
      var hits = 0;
      lines.forEach(function (l) {
        var ok = l.n.indexOf(needle) !== -1;
        l.p.hidden = !ok;
        if (ok) { hits += paint(l, needle); marked.push(l); }
      });
      trDetails.open = true;
      trCount.textContent = hits ? hits + (hits === 1 ? ' vez' : ' veces') + '. Pulsa una marca de tiempo para ir a ese momento.' : 'No aparece en este episodio.';
    };
    trq.addEventListener('input', function () { clearTimeout(tt); tt = setTimeout(trRun, 200); });
  }

  // ---------- 8. Votación de temas ----------
  var vote = $('#vote-list');
  if (vote && SB_URL) {
    var vList = $('#vote-list'), vStatus = $('#vote-status');
    var voted = {}; // solo en memoria: no guardamos nada en tu navegador
    var rpc = function (fn, args) {
      return fetch(SB_URL + '/rest/v1/rpc/' + fn, {
        method: 'POST', headers: { 'Content-Type': 'application/json', apikey: SB_KEY }, body: JSON.stringify(args || {})
      }).then(function (r) { return r.json().then(function (b) { if (!r.ok) throw b; return b; }); });
    };
    var draw = function (rows) {
      vList.innerHTML = '';
      if (!rows.length) { vStatus.textContent = 'Ahora mismo no hay votación abierta. Vuelve pronto o propón un tema.'; return; }
      var max = Math.max.apply(null, rows.map(function (r) { return r.votos; }).concat([1]));
      rows.forEach(function (r) {
        var li = document.createElement('li'); li.className = 'vote-item';
        var bar = document.createElement('span'); bar.className = 'vote-bar'; bar.style.width = Math.round(100 * r.votos / max) + '%';
        var txt = document.createElement('div'); txt.className = 'vote-text';
        var h = document.createElement('h3'); h.textContent = r.titulo; txt.appendChild(h);
        if (r.descripcion) { var d = document.createElement('p'); d.textContent = r.descripcion; txt.appendChild(d); }
        var n = document.createElement('span'); n.className = 'vote-n'; n.textContent = r.votos + (r.votos === 1 ? ' voto' : ' votos');
        var b = document.createElement('button'); b.type = 'button'; b.className = 'btn ' + (voted[r.id] ? 'btn-line' : 'btn-gold');
        b.textContent = voted[r.id] ? 'Votado' : 'Votar'; b.disabled = !!voted[r.id];
        b.setAttribute('aria-label', (voted[r.id] ? 'Ya has votado: ' : 'Votar: ') + r.titulo);
        b.addEventListener('click', function () {
          b.disabled = true;
          rpc('votar', { p_tema: r.id }).then(function (rows2) {
            voted[r.id] = 1;
            vStatus.textContent = '¡Gracias! Tu voto cuenta.';
            draw(rows2);
          }).catch(function (err) {
            b.disabled = false;
            vStatus.textContent = err && /ya has votado/i.test(err.message || '') ? 'Ya has votado este tema hoy.' : 'No se ha podido registrar el voto. Inténtalo más tarde.';
          });
        });
        li.appendChild(bar); li.appendChild(txt); li.appendChild(n); li.appendChild(b); vList.appendChild(li);
      });
    };
    rpc('temas_votacion').then(function (rows) { vStatus.textContent = ''; draw(rows); }).catch(function () { vStatus.textContent = 'La votación no está disponible ahora mismo.'; });
  }

  // ---------- 9. Contador de visitas anónimo ----------
  // Sin cookies, sin guardar nada en tu dispositivo y sin IP: solo suma 1 a la página visitada y a la web de la que venías.
  // Respeta "No rastrear" (DNT) y Global Privacy Control.
  if (SB_URL && location.hostname === 'somaprograma.com' && location.pathname.indexOf('/admin/') !== 0 && navigator.doNotTrack !== '1' && !navigator.globalPrivacyControl) {
    var ref = '';
    try { var rh = new URL(document.referrer).hostname; if (rh && rh !== location.hostname) ref = rh.replace(/^www\./, ''); } catch (err) { ref = ''; }
    setTimeout(function () {
      fetch(SB_URL + '/rest/v1/rpc/contar_visita', {
        method: 'POST', keepalive: true,
        headers: { 'Content-Type': 'application/json', apikey: SB_KEY },
        body: JSON.stringify({ p_ruta: location.pathname.slice(0, 200), p_origen: ref.slice(0, 100) })
      }).catch(function () { /* si falla, no pasa nada */ });
    }, 1500);
  }

  // ---------- 10. Imprimir (dosier) ----------
  $all('[data-print]').forEach(function (b) { b.addEventListener('click', function () { window.print(); }); });
})();
