document.querySelectorAll('[data-filter]').forEach(function (inp) {
  var id = inp.getAttribute('data-filter');
  var t = document.getElementById(id), out = document.getElementById(id + '-n');
  var recs = t.querySelectorAll(':scope > tbody.rec'), total = recs.length;
  inp.addEventListener('input', function () {
    var q = inp.value.trim().toLowerCase(), n = 0;
    recs.forEach(function (r) {
      var hit = !q || r.textContent.toLowerCase().indexOf(q) >= 0;
      r.hidden = !hit; if (hit) n++;
    });
    out.textContent = q ? (total + ' 件中 ' + n + ' 件') : (total + ' 件');
  });
});
window.addEventListener('beforeprint', function () {   // 閉じた表（どこで決まったか）は、印刷では開いて刷る
  document.querySelectorAll('details.origins').forEach(function (d) { if (!d.open) { d.open = true; d.setAttribute('data-was-closed', ''); } });
});
window.addEventListener('afterprint', function () {
  document.querySelectorAll('details.origins[data-was-closed]').forEach(function (d) { d.open = false; d.removeAttribute('data-was-closed'); });
});
(function () {
  var figs = document.querySelectorAll('.fig, .cfig');
  if (!figs.length) return;
  var bar = document.createElement('div'), ov = document.createElement('div');
  bar.id = 'figBar'; ov.id = 'figOverlay';
  bar.setAttribute('role', 'toolbar'); bar.setAttribute('aria-label', '図の拡大・縮小');
  bar.innerHTML = '<span class="t" id="figTitle"></span>' +
    '<button type="button" data-z="-" aria-label="縮小">−<span class="l"> 縮小</span></button>' +
    '<button type="button" data-z="+" aria-label="拡大">＋<span class="l"> 拡大</span></button>' +
    '<button type="button" data-z="fit" aria-label="画面に合わせる">↔<span class="l"> 画面に合わせる</span></button>' +
    '<button type="button" data-z="1" aria-label="等倍">1:1<span class="l"> 等倍</span></button>' +
    '<span id="figPct">100%</span><span class="sp"></span>' +
    '<span class="hint">Esc・背景で閉じる / ＋・−・0 キー / Ctrl＋ホイール</span>' +
    '<button type="button" id="figClose" aria-label="閉じる">×<span class="l"> 閉じる</span></button>';
  document.body.appendChild(bar); document.body.appendChild(ov);
  var pct = bar.querySelector('#figPct'), ttl = bar.querySelector('#figTitle'), z = 100, base = 1000, cur = null, back = null;
  function natural(el) {
    var vb = el.viewBox && el.viewBox.baseVal;
    if (vb && vb.width) return vb.width;
    return el.naturalWidth || el.getBoundingClientRect().width || 1000;
  }
  function apply() {
    if (!cur) return;
    cur.style.width = Math.round(base * z / 100) + 'px';
    pct.textContent = z + '%';
  }
  function fitz() { return Math.max(25, Math.min(400, Math.floor((ov.clientWidth - 40) / base * 100))); }
  function fit() { z = fitz(); apply(); }
  function open(el, fig, opener) {
    ov.innerHTML = '';
    cur = el.cloneNode(true);
    cur.removeAttribute('style'); cur.removeAttribute('width'); cur.removeAttribute('height');
    cur.classList.remove('zoomable');
    var box = document.createElement('div');
    box.className = Array.prototype.filter.call(fig.classList, function (c) { return c !== 'fig'; }).join(' ');
    box.appendChild(cur);
    ov.appendChild(box);
    base = natural(el);
    var cap = fig.querySelector('figcaption, .fig-title');
    ttl.textContent = cap ? cap.textContent.replace(/^この図で分かること: */, '') : (el.getAttribute('alt') || el.getAttribute('aria-label') || '');
    ov.classList.add('on'); bar.classList.add('on');
    document.body.style.overflow = 'hidden';
    back = opener || null;
    z = fitz(); if (z < 60) z = 100;   // 狭い画面で合わせると字が読めないので、等倍で開いて横に送る
    if (z > 200) z = 200;              // 幅の狭い縦長の図（手引きのクラウドの章は幅 350）を幅いっぱいにすると 3 倍を超え、全体が見えない。開くときは 2 倍まで（「画面に合わせる」は幅いっぱい）
    apply();
    bar.querySelector('#figClose').focus();
  }
  function close() {
    if (!cur) return;
    ov.classList.remove('on'); bar.classList.remove('on');
    ov.innerHTML = ''; cur = null; document.body.style.overflow = '';
    if (back) back.focus();
  }
  function step(d) { z = d > 0 ? Math.min(z + 15, 400) : Math.max(z - 15, 25); apply(); }
  figs.forEach(function (f) {
    var el = f.querySelector('svg:not([aria-hidden="true"]), img');   // 記号だけを持つ隠れた svg は図ではない
    if (!el) return;
    var b = document.createElement('button');
    b.type = 'button'; b.className = 'fig-zoom'; b.textContent = '⤢ 拡大';
    b.setAttribute('aria-label', '図を拡大して開く');
    b.addEventListener('click', function (e) { e.stopPropagation(); open(el, f, b); });
    f.insertBefore(b, f.firstChild);   // 図の上の行（図の外）。図に重ねない
    el.classList.add('zoomable');
    el.addEventListener('click', function (e) {
      var a = e.target.closest('a');
      if (a && el.contains(a)) return;   // 図の中の ID のリンクはそのまま飛ぶ
      e.preventDefault();                // 図を包むリンク（手引きの画像）は飛ばずに拡大を開く
      open(el, f, b);
    });
  });
  bar.addEventListener('click', function (e) {
    var t = e.target.closest('button');
    if (!t) return;
    if (t.id === 'figClose') { close(); return; }
    var d = t.getAttribute('data-z');
    if (d === '+') step(1); else if (d === '-') step(-1); else if (d === 'fit') fit(); else { z = 100; apply(); }
  });
  ov.addEventListener('click', function (e) {
    if (e.target === ov) { close(); return; }
    if (e.target.closest('a')) close();   // 拡大の中のリンク: 閉じてから飛ぶ
  });
  ov.addEventListener('wheel', function (e) {
    if (!e.ctrlKey) return;
    e.preventDefault(); step(e.deltaY < 0 ? 1 : -1);
  }, { passive: false });
  document.addEventListener('keydown', function (e) {
    if (!cur) return;
    if (e.key === 'Escape') close();
    else if (e.key === '+' || e.key === '=') step(1);
    else if (e.key === '-') step(-1);
    else if (e.key === '0') { z = 100; apply(); }
  });
})();
(function () {
  var cur = null, touch = false;
  function off() {
    if (!cur) return;
    cur.svg.classList.remove('on');
    cur.svg.querySelectorAll('.near,.me').forEach(function (x) { x.classList.remove('near', 'me'); });
    cur = null;
  }
  function on(g) {
    if (cur && cur.g === g) return;
    off();
    var svg = g.closest('svg.dm'), id = g.getAttribute('data-doc'), ids = (g.getAttribute('data-near') || '').split(' ');
    svg.querySelectorAll('.dm-d').forEach(function (x) {
      var d = x.getAttribute('data-doc');
      if (d === id) x.classList.add('near', 'me'); else if (ids.indexOf(d) >= 0) x.classList.add('near');
    });
    svg.querySelectorAll('.dm-e').forEach(function (x) {
      if ((x.getAttribute('data-ends') || '').split(' ').indexOf(id) >= 0) x.classList.add('near');
    });
    svg.classList.add('on');
    cur = { svg: svg, g: g };
  }
  function doc(e) { return e.target.closest ? e.target.closest('svg.dm .dm-d') : null; }
  document.addEventListener('pointerdown', function (e) { touch = e.pointerType === 'touch'; }, true);
  document.addEventListener('mouseover', function (e) { if (touch) return; var g = doc(e); if (g) on(g); else off(); });
  document.addEventListener('focusin', function (e) { if (touch) return; var g = doc(e); if (g) on(g); else off(); });
  document.addEventListener('click', function (e) {
    if (!touch) return;
    var g = doc(e);
    if (!g) { off(); return; }
    if (cur && cur.g === g) return;
    e.preventDefault(); e.stopPropagation(); on(g);
  }, true);
})();
document.querySelectorAll('[data-pfilter]').forEach(function (bar) {
  var id = bar.getAttribute('data-pfilter');
  var t = document.getElementById(id), out = document.getElementById(id + '-n');
  var sel = bar.querySelector('select'), inp = bar.querySelector('input');
  var recs = t.querySelectorAll(':scope > tbody.rec'), total = recs.length;
  function run() {
    var p = sel ? sel.value : '', q = inp ? inp.value.trim().toLowerCase() : '', n = 0;
    recs.forEach(function (r) {
      var hit = (!p || (' ' + (r.getAttribute('data-proc') || '') + ' ').indexOf(' ' + p + ' ') >= 0) &&
                (!q || r.textContent.toLowerCase().indexOf(q) >= 0);
      r.hidden = !hit; if (hit) n++;
    });
    out.textContent = (p || q) ? (total + ' 件中 ' + n + ' 件') : (total + ' 件');
  }
  if (sel) sel.addEventListener('change', run);
  if (inp) inp.addEventListener('input', run);
});
