// SOMA — datos en vivo de YouTube.
// Lee data/youtube.json (lo regenera cada día la tarea automática de GitHub)
// y actualiza el último debate, las visualizaciones y los suscriptores.
// Si el archivo no está o falla, la web muestra las cifras escritas en el HTML.

(function () {
  function compact(n) {
    if (n >= 1e6) return (n / 1e6).toFixed(1).replace('.', ',').replace(',0', '') + ' M';
    if (n >= 1e3) return Math.round(n / 1e3) + ' K';
    return String(n);
  }
  function full(n) {
    return n.toString().replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  }

  function apply(data) {
    // Suscriptores y visualizaciones totales del canal
    var ch = data.channel || {};
    document.querySelectorAll('[data-channel]').forEach(function (el) {
      var v = ch[el.getAttribute('data-channel')];
      if (typeof v !== 'number') return;
      el.textContent = el.getAttribute('data-channel') === 'subscribers' ? full(v) : compact(v);
    });
    document.querySelectorAll('[data-show-when]').forEach(function (el) {
      if (typeof ch[el.getAttribute('data-show-when')] === 'number') el.hidden = false;
    });

    // Visualizaciones de cada episodio destacado
    var vids = data.videos || {};
    document.querySelectorAll('[data-views]').forEach(function (el) {
      var v = vids[el.getAttribute('data-views')];
      if (v && typeof v.views === 'number') el.textContent = compact(v.views);
    });

    // Último debate
    if (data.latest && data.latest.id) {
      var player = document.getElementById('latest-player');
      if (player && !player.querySelector('iframe')) {
        player.setAttribute('data-id', data.latest.id);
        if (data.latest.title) player.setAttribute('data-title', data.latest.title);
        var poster = player.querySelector('.player-poster');
        if (poster) {
          var fallback = poster.src;
          poster.onerror = function () { poster.onerror = null; poster.src = fallback; };
          poster.src = 'https://i.ytimg.com/vi/' + encodeURIComponent(data.latest.id) + '/hqdefault.jpg';
        }
        var btn = player.querySelector('.player-btn');
        if (btn && data.latest.title) btn.setAttribute('aria-label', 'Reproducir: ' + data.latest.title);
      }
      var t = document.getElementById('latest-title');
      if (t && data.latest.title) { t.textContent = data.latest.title; t.hidden = false; }
    }

    // Fecha de actualización
    var up = document.getElementById('updated');
    if (up && data.updated) {
      var d = new Date(data.updated);
      if (!isNaN(d)) up.textContent = 'Cifras del canal actualizadas el ' + d.toLocaleDateString('es-ES', { day: 'numeric', month: 'long', year: 'numeric' }) + '.';
    }
  }

  // Reproductor ligero: el vídeo de YouTube solo se carga al pulsar
  var lp = document.getElementById('latest-player');
  if (lp) lp.addEventListener('click', function (e) {
    if (!e.target.closest('.player-btn')) return;
    var f = document.createElement('iframe');
    f.src = 'https://www.youtube-nocookie.com/embed/' + encodeURIComponent(lp.getAttribute('data-id')) + '?autoplay=1&rel=0';
    f.title = lp.getAttribute('data-title') || 'Último debate de SOMA';
    f.allow = 'accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture; web-share';
    f.referrerPolicy = 'strict-origin-when-cross-origin';
    f.allowFullscreen = true;
    lp.innerHTML = '';
    lp.appendChild(f);
    f.focus();
  });

  fetch('data/youtube.json', { cache: 'no-cache' })
    .then(function (r) { return r.ok ? r.json() : null; })
    .then(function (data) { if (data) apply(data); })
    .catch(function () { /* se quedan las cifras del HTML */ });

  // Si una miniatura de YouTube no carga, se oculta para no dejar un hueco roto
  document.querySelectorAll('.ep-thumb').forEach(function (img) {
    function drop() { img.remove(); }
    if (img.complete && img.naturalWidth === 0) drop(); else img.addEventListener('error', drop);
  });

  // Año del pie
  var y = document.getElementById('year');
  if (y) y.textContent = new Date().getFullYear();

  // ---------- Fichas del equipo ----------
  var lastOpener = null;
  document.querySelectorAll('[data-open]').forEach(function (btn) {
    btn.addEventListener('click', function () {
      var dlg = document.getElementById(btn.getAttribute('data-open'));
      if (!dlg || typeof dlg.showModal !== 'function') return;
      lastOpener = btn;
      dlg.showModal();
      document.body.classList.add('modal-open');
      var inner = dlg.querySelector('.profile-text'); if (inner) inner.scrollTop = 0;
      var box = dlg.querySelector('.profile-inner'); if (box) box.scrollTop = 0;
    });
  });
  document.querySelectorAll('dialog.profile').forEach(function (dlg) {
    dlg.querySelectorAll('[data-close]').forEach(function (b) { b.addEventListener('click', function () { dlg.close(); }); });
    dlg.addEventListener('click', function (e) { if (e.target === dlg) dlg.close(); });
    dlg.addEventListener('close', function () {
      document.body.classList.remove('modal-open');
      if (lastOpener) lastOpener.focus();
    });
  });

  // ---------- Formulario comercial ----------
  var form = document.getElementById('contact-form');
  if (!form) return;
  var status = document.getElementById('form-status');
  var submit = document.getElementById('form-submit');
  var done = document.getElementById('form-done');
  var again = document.getElementById('form-again');
  var modalidad = document.getElementById('f-modalidad');
  var loadedAt = Date.now();
  var CONTACT = 'equipoprogramasoma@gmail.com';
  // Clave pública (publishable) de Supabase: puede estar en la web; la tabla solo admite añadir filas
  var SUPABASE_KEY = 'sb_publishable_SZeQQURUCEq1MMIDZheNJg_YTOcNGaw';
  var SUBMIT_LABEL = submit.innerHTML;

  // Los botones de las tarjetas preseleccionan su modalidad
  document.querySelectorAll('[data-modalidad]').forEach(function (a) {
    a.addEventListener('click', function () {
      var v = a.getAttribute('data-modalidad');
      if (done && !done.hidden) reset();
      modalidad.value = v;
      setError(modalidad, '');
      // tras el desplazamiento, el foco va al primer campo
      setTimeout(function () { document.getElementById('f-nombre').focus({ preventScroll: true }); }, 450);
    });
  });

  function setError(field, msg) {
    var err = document.getElementById('e-' + field.id.replace('f-', ''));
    if (err) err.textContent = msg;
    if (msg) field.setAttribute('aria-invalid', 'true'); else field.removeAttribute('aria-invalid');
  }

  var EMAIL_RE = /^[^\s@]+@[^\s@]+\.[^\s@]{2,}$/;
  var URL_RE = /^(https?:\/\/)?([\w-]+\.)+[a-z]{2,}(\/\S*)?$/i;

  function check(field) {
    var v = (field.value || '').trim();
    var msg = '';
    switch (field.name) {
      case 'nombre': if (v.length < 2) msg = 'Indica tu nombre y apellidos.'; break;
      case 'empresa': if (v.length < 2) msg = 'Indica la empresa o marca.'; break;
      case 'email': if (!v) msg = 'Indica tu correo electrónico.'; else if (!EMAIL_RE.test(v)) msg = 'Revisa el correo: parece incompleto.'; break;
      case 'web': if (v && !URL_RE.test(v)) msg = 'Revisa la dirección web (por ejemplo, tumarca.com).'; break;
      case 'modalidad': if (!v) msg = 'Elige una modalidad de patrocinio.'; break;
      case 'objetivo': if (!v) msg = 'Elige el objetivo principal.'; break;
      case 'mensaje': if (v.length < 10) msg = 'Cuéntanos un poco más sobre tu propuesta (mínimo 10 caracteres).'; break;
      case 'privacidad': if (!field.checked) msg = 'Necesitamos tu consentimiento para poder responderte.'; break;
    }
    setError(field, msg);
    return !msg;
  }

  var checked = ['f-nombre', 'f-empresa', 'f-email', 'f-web', 'f-modalidad', 'f-objetivo', 'f-mensaje', 'f-privacidad']
    .map(function (id) { return document.getElementById(id); });

  checked.forEach(function (f) {
    f.addEventListener('blur', function () { if (f.value || f.getAttribute('aria-invalid')) check(f); });
    f.addEventListener('input', function () { if (f.getAttribute('aria-invalid')) check(f); });
    f.addEventListener('change', function () { if (f.getAttribute('aria-invalid')) check(f); });
  });

  function setStatus(msg, isError) {
    status.textContent = msg;
    status.classList.toggle('is-error', !!isError);
  }

  function setLoading(on) {
    submit.disabled = on;
    form.setAttribute('aria-busy', on ? 'true' : 'false');
    submit.innerHTML = on ? '<span class="spinner" aria-hidden="true"></span> Enviando…' : SUBMIT_LABEL;
  }

  function showDone() {
    form.hidden = true;
    done.hidden = false;
    done.focus();
  }

  function reset() {
    form.reset();
    checked.forEach(function (f) { setError(f, ''); });
    setStatus('');
    done.hidden = true;
    form.hidden = false;
    loadedAt = Date.now();
  }
  if (again) again.addEventListener('click', function () { reset(); document.getElementById('f-nombre').focus(); });

  form.addEventListener('submit', function (e) {
    e.preventDefault();
    setStatus('');

    var firstBad = null;
    checked.forEach(function (f) { if (!check(f) && !firstBad) firstBad = f; });
    if (firstBad) {
      setStatus('Revisa los campos marcados.', true);
      firstBad.focus();
      return;
    }

    // Antispam: campo trampa relleno o envío en menos de 3 segundos → se descarta sin avisar al bot
    var trap = form.querySelector('[name="_gotcha"]');
    if ((trap && trap.value) || Date.now() - loadedAt < 3000) { showDone(); return; }

    var web = document.getElementById('f-web');
    if (web.value && !/^https?:\/\//i.test(web.value.trim())) web.value = 'https://' + web.value.trim();

    var val = function (id) { var v = document.getElementById(id).value.trim(); return v || null; };
    var payload = {
      nombre: val('f-nombre'),
      empresa: val('f-empresa'),
      email: val('f-email'),
      web: val('f-web'),
      modalidad: val('f-modalidad'),
      objetivo: val('f-objetivo'),
      presupuesto: val('f-presupuesto'),
      mensaje: val('f-mensaje'),
      privacidad: document.getElementById('f-privacidad').checked,
      novedades: document.getElementById('f-novedades').checked
    };

    setLoading(true);
    var ctrl = window.AbortController ? new AbortController() : null;
    var timer = ctrl && setTimeout(function () { ctrl.abort(); }, 15000);

    fetch(form.action, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json', apikey: SUPABASE_KEY, Prefer: 'return=minimal' },
      body: JSON.stringify(payload),
      signal: ctrl ? ctrl.signal : undefined
    })
      .then(function (r) {
        setLoading(false);
        if (r.ok) { showDone(); return; }
        setStatus('No hemos podido enviar tu solicitud. Inténtalo de nuevo o escríbenos a ' + CONTACT + '.', true);
      })
      .catch(function () {
        setLoading(false);
        setStatus('No hay conexión o el servidor no responde. Inténtalo de nuevo o escríbenos a ' + CONTACT + '.', true);
      })
      .then(function () { if (timer) clearTimeout(timer); });
  });
})();
