"""図の拡大・縮小の部品（CSS と JS）。1 か所に置き、2 つの頁の作り手が同じものを読む。

- 案件の文書の HTML（tools/render.py）: `<figure class="fig">` の中のインラインの SVG
- 汎用版の手引きの頁（bin/build_docs.py）: `<p class="fig"><a href="図.svg"><img …></a></p>` の画像と、
  MD に直に書いたインラインの SVG（`<div class="cfig">` の中の `<svg class="fig">`。図の色は `.cfig` の下に書いた CSS で付く）

操作: 図の上の行の右端のボタンか図を押すと全画面で開き、縮小・拡大・画面に合わせる・等倍、
キーボードの ＋・−・0・Esc、Ctrl＋ホイールで動かす。印刷では部品を隠す。外部のファイルは読まない。
図の中のリンク（SVG の ID のリンク）は押せるまま。図を包むリンク（手引きの画像）は、JavaScript が動くときは飛ばずに拡大を開く
（動かないときは今まで通り図のファイルを開く）。
"""
from __future__ import annotations


def css(*, button_bg: str, border: str, bar: str) -> str:
    """拡大の部品の CSS。頁ごとに違う色だけを引数で受ける（--bg・--muted・--accent はどちらの頁にもある）。

    button_bg: ボタンの地の色 / border: ボタンの枠の色 / bar: 全画面の上の帯の色（白い字を載せる。明暗で変えない）
    """
    return (
        "/* 図の拡大・縮小: 右上のボタンか図を押すと全画面で開く。\n"
        "   ボタンは図の上の行の右端に置く（図に重ねない。重ねると図の右上の見出しを隠した。2026-12-21） */\n"
        ".fig{position:relative}\n"
        ".fig-zoom{display:block;width:max-content;margin:-.3rem 0 .35rem auto;cursor:pointer;font:inherit;font-size:12px;font-weight:700;\n"
        f"background:{button_bg};border:1px solid {border};color:var(--muted);border-radius:4px;padding:.15rem .6rem}}\n"
        ".fig-zoom:hover,.fig-zoom:focus-visible{border-color:var(--accent);color:var(--accent)}\n"
        ".zoomable{cursor:zoom-in}\n"
        "#figOverlay{position:fixed;inset:46px 0 0 0;z-index:9999;display:none;background:var(--bg);overflow:auto;padding:16px 20px}\n"
        "#figOverlay.on{display:block}\n"
        "#figOverlay svg,#figOverlay img{display:block;margin:0 auto;height:auto;max-width:none !important}\n"
        "#figBar{position:fixed;top:0;left:0;right:0;height:46px;z-index:10000;display:none;align-items:center;gap:.5rem;\n"
        f"padding:0 1rem;background:{bar};color:#fff}}\n"
        "#figBar.on{display:flex}\n"
        "#figBar button{white-space:nowrap;background:transparent;border:1px solid rgba(255,255,255,.45);color:#fff;border-radius:4px;padding:.2rem .7rem;\n"
        "font:inherit;font-size:12.5px;font-weight:700;cursor:pointer}\n"
        "#figBar button:hover,#figBar button:focus-visible{background:rgba(255,255,255,.16)}\n"
        "#figBar .t{font-size:13px;font-weight:700;overflow:hidden;text-overflow:ellipsis;white-space:nowrap;max-width:40vw}\n"
        "#figBar .sp{flex:1}#figBar .hint{font-size:11.5px;opacity:.8}\n"
        "#figPct{font-size:12.5px;font-weight:700;min-width:3.2rem;text-align:center}\n"
        "@media (max-width:640px){#figBar .hint,#figBar .t,#figBar .l{display:none}#figBar{gap:.35rem;padding:0 .5rem}"
        "#figBar button{padding:.2rem .55rem;font-size:15px}}\n"
        "@media print{.fig-zoom,#figOverlay,#figBar{display:none !important}}\n"
    )


JS = """// 図の拡大・縮小（tools/fig_zoom.py）。図の中の ID のリンクは押せるまま
(function () {
  // 図の入れ物: .fig（案件の文書の figure・手引きの画像の段落）と .cfig（手引きのインラインの SVG）。入れ物ではない svg.fig は中に図が無いので飛ばす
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
    // 図の色を入れ物の class の下に書いた頁（手引きの .cfig）でも同じ色で見えるよう、入れ物の class（.fig を除く）を写した箱に入れる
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
"""
