#!/usr/bin/env python3
"""build_docs — docs/*.md から GitHub Pages 用の HTML を作る。

  uv run python bin/build_docs.py          # docs/*.html・docs/index.html・docs/search-index.json を書く
  uv run python bin/build_docs.py --check  # 書かずに、HTML と検索の索引が MD と合っているかだけ見る（CI 用）

MD が原本。HTML は生成物で、手で直さない。
"""
from __future__ import annotations

import argparse
import html
import json
import pathlib
import re
import sys
import unicodedata

import markdown

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
# 目次に並べる順（無いものは飛ばす。ここに無い MD は末尾に名前順）
ORDER = ["owner-decisions.md", "backlog.md", "lessons.md", "runbook.md", "guide-start.md", "guide-pj.md", "guide-req.md", "guide-design.md", "guide-build.md", "guide-infra.md", "guide-migration.md", "guide-ops.md", "rules.md", "deliverable-specs.md", "harness-design.md", "changelog.md"]
# 検索の結果で先に出す頁（手順の頁。ほかは ORDER の順で後ろ）
SEARCH_FIRST = ["runbook", "guide-start", "guide-pj", "guide-req", "guide-design", "guide-build", "guide-infra", "guide-migration", "guide-ops", "rules", "deliverable-specs", "harness-design"]
SNIPPET = 200  # 索引に入れる、節の本文の先頭の文字数
# 目次に h3 まで出す頁（手順と引く頁）
DEEP_TOC = {"runbook", "guide-req", "rules", "deliverable-specs"}
# 部品の枠の見出し。MD では <div class="check" markdown="1"> のように書く
BOXES = {"check": "人が確かめること", "auto": "AI が自動でやること"}

CSS = """
:root{--bg:#ffffff;--text:#1b2430;--muted:#5a6472;--rule:#d4dae1;--head:#f3f5f8;--accent:#1f5c7a;--code:#f2f4f7;--mark:#fff4d6;
--human:#a8321f;--human-bg:#fdf3f1;--ai:#2f6b4f;--ai-bg:#f1f7f4;--cc:#8a5a00}
@media (prefers-color-scheme:dark){:root{--bg:#14181e;--text:#e4e8ee;--muted:#9aa4b1;--rule:#2f3743;--head:#1b212a;--accent:#8cc0dd;--code:#1f2630;--mark:#3a3220;
--human:#f39a8d;--human-bg:#291c1d;--ai:#8ccfab;--ai-bg:#17231e;--cc:#e3b866}}
*{box-sizing:border-box}
html{font-size:16px;scroll-padding-top:1rem}
body{margin:0;background:var(--bg);color:var(--text);font-family:"BIZ UDPGothic","BIZ UDPゴシック","Noto Sans JP","Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.8;line-break:strict;overflow-wrap:break-word}
a{color:var(--accent);text-underline-offset:.2em}
a:focus-visible,summary:focus-visible,.tbl:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{display:grid;grid-template-columns:14rem minmax(0,1fr);gap:2.5rem;max-width:86rem;margin:0 auto;padding:2rem 1.5rem 5rem}
.side{position:sticky;top:1.5rem;align-self:start;min-width:0}
nav{font-size:.875rem;line-height:1.55;border-left:3px solid var(--accent);padding-left:1rem;max-height:calc(100vh - 8rem);overflow-y:auto}
.search{position:relative;margin-bottom:1rem;font-size:.875rem;line-height:1.5}
.search label{display:block;color:var(--muted);font-size:.75rem;margin-bottom:.25rem}
.search input{width:100%;font:inherit;font-size:1rem;color:var(--text);background:var(--bg);border:1px solid var(--muted);border-radius:4px;padding:.35rem .6rem}
.search input:focus-visible{outline:2px solid var(--accent);outline-offset:1px}
.search-panel{position:absolute;z-index:10;left:0;top:100%;width:min(28rem,calc(100vw - 3rem));max-height:70vh;overflow-y:auto;margin-top:.25rem;background:var(--bg);border:1px solid var(--muted);border-radius:4px;box-shadow:0 6px 20px rgba(0,0,0,.25)}
.search-status{margin:0;padding:.4rem .75rem;color:var(--muted);font-size:.75rem}
.search-panel ul{list-style:none;margin:0;padding:0}
.search-panel li{margin:0;max-width:none;border-top:1px solid var(--rule)}
.search-panel a{display:block;padding:.5rem .75rem;text-decoration:none;color:var(--text)}
.search-panel a:hover,.search-panel a[aria-selected="true"]{background:var(--code)}
.search-panel a[aria-selected="true"]{box-shadow:inset 3px 0 0 var(--accent)}
.search-page{display:block;color:var(--muted);font-size:.75rem}
.search-head{display:block;font-weight:700;color:var(--accent)}
.search-text{display:block;font-size:.8125rem;overflow-wrap:anywhere}
.search mark{background:var(--mark);color:inherit;font-weight:700}
details{margin:2rem 0 1rem;padding-top:.75rem;border-top:1px solid var(--rule)}
summary{cursor:pointer;font-weight:700}
nav .home{display:block;color:var(--muted);text-decoration:none;margin-bottom:.75rem}
nav ul{list-style:none;margin:0;padding:0}
nav li{margin:.3rem 0}
nav ul ul{padding-left:.9rem;font-size:.8125rem}
nav a{text-decoration:none;color:var(--text)}
nav ul ul a{color:var(--muted)}
nav a:hover{color:var(--accent)}
main{min-width:0}
main h1{font-size:1.75rem;line-height:1.4;margin:0 0 1rem}
main h2{font-size:1.375rem;line-height:1.45;margin:3rem 0 1rem;padding-top:1.25rem;border-top:2px solid var(--rule)}
main h3{font-size:1.1875rem;line-height:1.5;margin:2.5rem 0 .75rem}
main h4{font-size:1rem;line-height:1.5;margin:1.75rem 0 .5rem}
h1,h2,h3,h4,th{word-break:auto-phrase}
p,li{max-width:42em}
/* 表は本文の幅より広く使う。短い列は折り返さず、文の列に幅を与え、入らなければ横にスクロールする */
.tbl{overflow-x:auto;margin:1rem 0 1.5rem}
table{border-collapse:collapse;width:auto;min-width:min(100%,42rem);font-size:.9375rem;line-height:1.65}
th,td{border-bottom:1px solid var(--rule);padding:.5rem .75rem;text-align:left;vertical-align:top}
th{background:var(--head);border-bottom:2px solid var(--muted);white-space:nowrap}
td li,td p{max-width:none}
.cw{min-width:15em}
.cw.xl{min-width:24em}
.n1 tr>:nth-child(1),.n2 tr>:nth-child(2),.n3 tr>:nth-child(3),.n4 tr>:nth-child(4),.n5 tr>:nth-child(5),.n6 tr>:nth-child(6){white-space:nowrap}
code{font-family:"BIZ UDGothic","BIZ UDゴシック","Noto Sans Mono CJK JP",ui-monospace,monospace;font-size:.875em;background:var(--code);padding:.1em .35em;border-radius:3px;overflow-wrap:anywhere}
code.nw{white-space:nowrap}
code.cc{color:var(--cc);font-weight:700}
pre{background:var(--code);padding:1rem 1.25rem;overflow-x:auto;line-height:1.55;border-radius:4px}
pre code{background:none;padding:0;overflow-wrap:normal}
blockquote{margin:1rem 0;padding:.75rem 1rem;background:var(--mark);border-left:3px solid var(--accent)}
/* 手順。順番のある作業だけに番号の線を使う */
.steps ol{list-style:none;counter-reset:step;margin:1rem 0 1.25rem;padding:0}
.steps li{counter-increment:step;position:relative;padding:.1rem 0 .85rem 2.75rem;max-width:48em}
.steps li::before{content:counter(step);position:absolute;left:0;top:.1rem;width:1.75rem;height:1.75rem;display:flex;align-items:center;justify-content:center;border:2px solid var(--accent);border-radius:50%;color:var(--accent);font-size:.875rem;font-weight:700;line-height:1}
.steps li:not(:last-child)::after{content:"";position:absolute;left:calc(.875rem - 1px);top:2rem;bottom:.1rem;width:2px;background:var(--rule)}
/* 人が確かめること（赤）と AI が自動でやること（緑）。色の意味は構成の図とそろえる */
.check,.auto{margin:1rem 0;max-width:48em;padding:.7rem 1rem;border-radius:6px}
.check{border:2px solid var(--human);background:var(--human-bg)}
.auto{border-left:3px solid var(--ai);border-radius:0;background:var(--ai-bg);font-size:.9375rem}
.box-title{margin:0;font-size:.875rem;font-weight:700}
.check .box-title{color:var(--human)}
.auto .box-title{color:var(--ai)}
.check ul,.auto ul{margin:.25rem 0 0;padding-left:1.25rem}
.check p:not(.box-title),.auto p:not(.box-title){margin:.25rem 0 0}
.scene{color:var(--muted);margin:.25rem 0 .75rem}
.lead{font-size:1.0625rem}
/* 補足と経緯は、手順の本文より小さく、閉じておく */
details.note,details.history{margin:.75rem 0;padding:0;border:0;font-size:.875rem}
details.note>summary,details.history>summary{font-weight:400;color:var(--muted)}
details.note[open],details.history[open]{border-left:2px solid var(--rule);padding-left:.9rem}
.note pre,.note .term pre{font-size:.8125rem}
.th-human{color:var(--human)}.th-ai{color:var(--ai)}
.meta{color:var(--muted);font-size:.875rem;margin-bottom:2rem}
.docs{list-style:none;padding:0}
.docs li{padding:1rem 0;border-bottom:1px solid var(--rule)}
.docs a{font-size:1.125rem;font-weight:700;text-decoration:none}
.docs p{margin:.25rem 0 0;color:var(--muted)}
@media (max-width:52rem){.wrap{grid-template-columns:minmax(0,1fr);gap:1.5rem;padding:1.25rem 1rem 4rem}.side{position:static}.search-panel{width:100%}nav{max-height:none}nav ul ul{display:none}}
/* 狭い画面: 4 列までの表は 1 行を縦に積む。それより多い列は横にスクロールする */
@media (max-width:40rem){
.cw,.cw.xl{min-width:13em}
.tbl.stack table,.tbl.stack tbody,.tbl.stack tr,.tbl.stack td{display:block;width:auto;min-width:0}
.tbl.stack thead{display:none}
.tbl.stack tr{border-bottom:2px solid var(--rule);padding:.6rem 0}
.tbl.stack td{border:0;padding:.1rem 0;white-space:normal}
.tbl.stack td:first-child{font-weight:700}
.tbl.stack td[data-label]:not(:first-child)::before{content:attr(data-label);display:block;margin-top:.35rem;font-size:.75rem;font-weight:700;color:var(--muted)}
.tbl.stack .cw,.tbl.stack .cw.xl{min-width:0}
.tbl.stack code.nw{white-space:normal}
}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto}}

.term{margin:1.25rem 0 1.5rem;border-radius:6px;overflow:hidden;border:1px solid #232a33;background:#11161c;color:#d8dee6}
.term-bar{display:flex;align-items:center;gap:.6rem;padding:.4rem .75rem;background:#1a2129;border-bottom:1px solid #232a33;font-size:.75rem;line-height:1.4}
.term-kind{font-weight:700;letter-spacing:.02em}
.term-shell .term-kind{color:#8fb8de}
.term-claude .term-kind{color:#e3b866}
.term-where{color:#8b96a3}
.term-copy{margin-left:auto;font:inherit;font-size:.75rem;color:#c3ccd6;background:transparent;border:1px solid #3a4452;border-radius:4px;padding:.15rem .6rem;cursor:pointer}
.term-copy:hover{border-color:#8b96a3;color:#fff}
.term-copy:focus-visible{outline:2px solid #8fb8de;outline-offset:1px}
.term-copy.done{color:#9fd3a6;border-color:#5d8f66}
.term pre{margin:0;background:transparent;border-radius:0;padding:.85rem 1rem;line-height:1.65;font-size:.875rem}
.term code{background:none;padding:0;color:inherit;font-size:inherit}
.term .ln,.file .ln{display:block;white-space:pre}
.term-shell .cmd::before{content:"$ ";color:#8fb8de;user-select:none}
.term-claude .cmd::before{content:"> ";color:#e3b866;font-weight:700;user-select:none}
.term .cont{padding-left:1.15em}
.term .cm{color:#7d8794}
.term .ph{color:#f0c987}
.file{margin:1.25rem 0 1.5rem;border:1px solid var(--rule);border-radius:6px;overflow:hidden}
.file-bar{display:flex;align-items:center;gap:.6rem;padding:.35rem .75rem;border-bottom:1px solid var(--rule);font-size:.75rem;color:var(--muted);background:var(--code)}
.file-bar .term-copy{color:var(--muted);border-color:var(--rule)}
.file pre{margin:0;border-radius:0}
.legend{display:flex;flex-wrap:wrap;gap:1rem;font-size:.8125rem;color:var(--muted);margin:-.5rem 0 1.5rem}
.legend span::before{content:"";display:inline-block;width:.7rem;height:.7rem;border-radius:2px;margin-right:.35rem;vertical-align:-1px}
.legend .k-shell::before{background:#8fb8de}
.legend .k-claude::before{background:#e3b866}
@media print{.term-copy,.search{display:none}}
"""


JS = """
document.querySelectorAll('[data-copy]').forEach(function (b) {
  b.addEventListener('click', function () {
    var box = b.closest('.term, .file');
    var lines = Array.prototype.map.call(box.querySelectorAll('.ln'), function (l) { return l.getAttribute('data-text'); });
    var text = lines.filter(function (t) { return t !== null; }).join('\\n');
    var done = function () { b.textContent = 'コピーした'; b.classList.add('done');
      setTimeout(function () { b.textContent = 'コピー'; b.classList.remove('done'); }, 1600); };
    if (navigator.clipboard) { navigator.clipboard.writeText(text).then(done); }
    else { var t = document.createElement('textarea'); t.value = text; document.body.appendChild(t); t.select();
      document.execCommand('copy'); t.remove(); done(); }
  });
});
"""

# 文書内検索。索引（search-index.json）は箱に触れたときに 1 回だけ読む。外部のライブラリは使わない
SEARCH_BOX = (
    '<div class="search" role="search"><label for="q">文書内検索</label>'
    '<input id="q" type="search" placeholder="例: 改訂・議事録" autocomplete="off" role="combobox" '
    'aria-autocomplete="list" aria-expanded="false" aria-controls="q-list">'
    '<div class="search-panel" hidden><p class="search-status" role="status"></p>'
    '<ul id="q-list" role="listbox" aria-label="検索の結果"></ul></div></div>'
)

SEARCH_JS = r"""
(function () {
  var box = document.querySelector('.search');
  if (!box) return;
  var input = box.querySelector('input'), panel = box.querySelector('.search-panel');
  var status = box.querySelector('.search-status'), list = box.querySelector('ul');
  var index = null, loading = null, active = -1, MAX = 20;
  function fold(s) { return s.normalize('NFKC').toLowerCase(); }
  function load() {
    if (!loading) loading = fetch('./search-index.json')
      .then(function (r) { if (!r.ok) throw new Error(r.status); return r.json(); })
      .then(function (d) { index = d; render(); })
      .catch(function () { loading = null; panel.hidden = false; status.textContent = '索引を読めない。公開の頁か、HTTP で開いた頁で使う。'; });
  }
  // text を el に入れ、q に当たる所を <mark> にする
  function put(el, text, q) {
    var i = fold(text).indexOf(q);
    if (i < 0 || fold(text).length !== text.length) { el.textContent = text; return el; }
    var m = document.createElement('mark'); m.textContent = text.slice(i, i + q.length);
    el.append(text.slice(0, i), m, text.slice(i + q.length));
    return el;
  }
  function span(cls, text, q) { var s = document.createElement('span'); s.className = cls; return put(s, text, q); }
  function around(text, q) {
    var i = fold(text).indexOf(q), from = i > 30 ? i - 30 : 0;
    return (from ? '…' : '') + text.slice(from, from + 90) + (text.length > from + 90 ? '…' : '');
  }
  function close() { panel.hidden = true; active = -1; input.setAttribute('aria-expanded', 'false'); input.removeAttribute('aria-activedescendant'); }
  function select(n) {
    var links = list.querySelectorAll('a');
    if (!links.length) return;
    active = (n + links.length) % links.length;
    links.forEach(function (a, i) { a.setAttribute('aria-selected', i === active ? 'true' : 'false'); });
    input.setAttribute('aria-activedescendant', links[active].id);
    links[active].scrollIntoView({ block: 'nearest' });
  }
  function render() {
    var q = fold(input.value.trim());
    list.textContent = ''; active = -1;
    if (!q || !index) { close(); return; }
    var hits = [];
    index.forEach(function (e, n) {
      var rank = fold(e.h).indexOf(q) >= 0 ? 0 : fold(e.t).indexOf(q) >= 0 ? 1 : fold(e.x).indexOf(q) >= 0 ? 2 : -1;
      if (rank >= 0) hits.push({ e: e, rank: rank, n: n });
    });
    hits.sort(function (a, b) { return a.rank - b.rank || a.n - b.n; });
    hits.slice(0, MAX).forEach(function (h, i) {
      var li = document.createElement('li'), a = document.createElement('a');
      li.setAttribute('role', 'presentation');
      a.id = 'q-hit-' + i; a.setAttribute('role', 'option'); a.setAttribute('aria-selected', 'false');
      a.href = './' + h.e.p + '.html' + (h.e.a ? '#' + encodeURIComponent(h.e.a) : '');
      a.append(span('search-page', h.e.t, q), span('search-head', h.e.h || '（頁の冒頭）', q), span('search-text', around(h.e.x, q), q));
      a.addEventListener('click', close);
      li.append(a); list.append(li);
    });
    status.textContent = !hits.length ? '一致なし' : hits.length > MAX ? '一致 ' + hits.length + ' 件（上の ' + MAX + ' 件を表示）' : '一致 ' + hits.length + ' 件';
    panel.hidden = false; input.setAttribute('aria-expanded', 'true');
  }
  input.addEventListener('focus', function () { load(); render(); });
  input.addEventListener('input', function () { load(); render(); });
  input.addEventListener('keydown', function (ev) {
    if (ev.isComposing || ev.keyCode === 229) return;  // 日本語の変換の確定では飛ばない
    if (ev.key === 'ArrowDown') { ev.preventDefault(); select(active + 1); }
    else if (ev.key === 'ArrowUp') { ev.preventDefault(); select(active < 0 ? -1 : active - 1); }
    else if (ev.key === 'Enter') { var links = list.querySelectorAll('a'); if (links.length) { ev.preventDefault(); links[active < 0 ? 0 : active].click(); } }
    else if (ev.key === 'Escape') { close(); }
  });
  document.addEventListener('click', function (ev) { if (!box.contains(ev.target)) close(); });
  box.addEventListener('focusout', function (ev) { if (ev.relatedTarget && !box.contains(ev.relatedTarget)) close(); });
})();
// 折りたたみ（details）の中を指すアンカーで来たら開く
(function () {
  function openTarget() {
    var el = document.getElementById(decodeURIComponent(location.hash.slice(1))), found = false;
    for (var p = el; p; p = p.parentElement) { if (p.tagName === 'DETAILS') { p.open = true; found = true; } }
    if (found) el.scrollIntoView();
  }
  window.addEventListener('hashchange', openTarget);
  openTarget();
})();
// はみ出す表はキーボードで横に動かせるようにする
document.querySelectorAll('.tbl').forEach(function (t) {
  if (t.scrollWidth > t.clientWidth) { t.tabIndex = 0; t.setAttribute('role', 'region'); t.setAttribute('aria-label', '横にスクロールできる表'); }
});
"""

KINDS = {"bash": "shell", "sh": "shell", "shell": "shell", "claude": "claude", "json": "file", "yaml": "file", "text": "file"}
FENCE = re.compile(r"^```(\w+)(?:[ \t]+(.+?))?[ \t]*\n(.*?)^```[ \t]*$", re.M | re.S)


def _mark(text: str) -> str:
    """行の中の {プレースホルダ} と末尾のコメントに色を付ける（中身は HTML エスケープ済みで受け取る）。"""
    text = re.sub(r"(\{[^{}\s]+\})", r'<span class="ph">\1</span>', text)
    return re.sub(r"(\s#\s.*)$", r'<span class="cm">\1</span>', text)


def fence_to_html(m: re.Match) -> str:
    lang, where, body = m.group(1), (m.group(2) or "").strip(), m.group(3).rstrip("\n")
    kind = KINDS.get(lang)
    if kind is None:
        return m.group(0)
    rows, cont = [], False
    for raw in body.split("\n"):
        esc = html.escape(raw)
        if kind == "file":
            rows.append(f'<span class="ln" data-text="{html.escape(raw, quote=True)}">{esc or " "}</span>')
            continue
        if raw.lstrip().startswith("#"):
            rows.append(f'<span class="ln cm" data-text="{html.escape(raw, quote=True)}">{esc}</span>')
            cont = False
            continue
        cls = "cont" if cont else "cmd"
        # コピーする文字には行末のコメントを入れない
        copy = re.sub(r"\s+#\s.*$", "", raw)
        rows.append(f'<span class="ln {cls}" data-text="{html.escape(copy, quote=True)}">{_mark(esc)}</span>')
        cont = raw.rstrip().endswith("\\")
    code = "".join(rows)
    btn = '<button type="button" class="term-copy" data-copy>コピー</button>'
    if kind == "file":
        label = html.escape(where or lang)
        return f'\n<figure class="file"><div class="file-bar"><span>{label}</span>{btn}</div><pre><code>{code}</code></pre></figure>\n'
    name = "ターミナル" if kind == "shell" else "Claude Code"
    whr = f'<span class="term-where">{html.escape(where)}</span>' if where else ""
    aria = f'{name}{"（" + where + "）" if where else ""}で実行する'
    return (f'\n<figure class="term term-{kind}" aria-label="{html.escape(aria, quote=True)}"><div class="term-bar">'
            f'<span class="term-kind">{name}</span>{whr}{btn}</div><pre><code>{code}</code></pre></figure>\n')


def _width(fragment: str) -> float:
    """HTML の断片の表示の幅（全角を 1 字と数える）。"""
    text = html.unescape(re.sub(r"<[^>]+>", "", fragment)).strip()
    return sum(1 if unicodedata.east_asian_width(c) in "WFA" else 0.55 for c in text)


def table_to_html(m: re.Match) -> str:
    """表を横に動かせる枠で包み、列の長さから「折り返さない列」と「幅を与える列」を決める。"""
    inner = m.group(1)
    rows = [re.findall(r"<t([hd])([^>]*)>(.*?)</t\1>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", inner, re.S)]
    if not rows or not rows[0]:
        return m.group(0)
    head, body_rows = rows[0], rows[1:]
    n = len(head)
    widest = [max((_width(r[i][2]) for r in body_rows if i < len(r)), default=0) for i in range(n)]
    short = [f"n{i + 1}" for i, w in enumerate(widest[:6]) if w <= 11]
    labels = [html.escape(html.unescape(re.sub(r"<[^>]+>", "", c[2])).strip(), quote=True) for c in head]

    def row(rm: re.Match) -> str:
        i = -1

        def cell(cm: re.Match) -> str:
            nonlocal i
            i += 1
            attrs, content = cm.group(1), cm.group(2)
            if i < n and widest[i] > 24:
                content = f'<div class="cw{" xl" if widest[i] > 70 else ""}">{content}</div>'
            if 3 <= n <= 4 and i < n:
                attrs += f' data-label="{labels[i]}"'
            return f"<td{attrs}>{content}</td>"

        return re.sub(r"<td([^>]*)>(.*?)</td>", cell, rm.group(0), flags=re.S)

    inner = re.sub(r"<tr[^>]*>.*?</tr>", row, inner, flags=re.S)
    cls = f' class="{" ".join(short)}"' if short else ""
    return f'<div class="tbl{" stack" if n <= 4 else ""}">\n<table{cls}>{inner}</table>\n</div>'


def code_to_html(m: re.Match) -> str:
    """行の中の code。Claude Code で打つもの（/ で始まる）に印を付け、短いものは折り返さない。"""
    text = html.unescape(m.group(1))
    cls = (["cc"] if re.match(r"/[a-z]", text) else []) + (["nw"] if len(text) <= 28 else [])
    return f'<code class="{" ".join(cls)}">{m.group(1)}</code>' if cls else m.group(0)


def decorate(body: str) -> str:
    """MD から作った本文に、表の形・部品の見出し・code の印を足す。"""
    body = re.sub(r"<table>(.*?)</table>", table_to_html, body, flags=re.S)
    for name, label in BOXES.items():
        body = body.replace(f'<div class="{name}">', f'<div class="{name}">\n<p class="box-title">{label}</p>')
    return re.sub(r"(?<!<pre>)<code>([^<]*)</code>", code_to_html, body)


def title_of(md: str, fallback: str) -> str:
    m = re.search(r"^# (.+)$", md, re.M)
    return m.group(1).strip() if m else fallback


def lead_of(md: str) -> str:
    """見出しと表の後の、最初の段落を一覧の説明に使う。"""
    for block in re.split(r"\n\s*\n", md):
        b = block.strip()
        if b and not b.startswith(("#", "|", "```", "-", ">", "<")):
            return re.sub(r"[`*]|\[([^\]]+)\]\([^)]+\)", r"\1", b.replace("\n", ""))[:120]
    return ""


def page(title: str, nav: str, body: str) -> str:
    return (
        '<!DOCTYPE html>\n<html lang="ja">\n<head>\n<meta charset="utf-8">\n'
        '<meta name="viewport" content="width=device-width,initial-scale=1">\n'
        f"<title>{html.escape(title)} — GrowthNow ハーネス</title>\n<style>{CSS}</style>\n</head>\n<body>\n"
        f'<div class="wrap">\n<div class="side">\n{SEARCH_BOX}\n<nav aria-label="目次">\n<a class="home" href="./index.html">GrowthNow ハーネス</a>\n{nav}\n</nav>\n</div>\n'
        f"<main>\n{body}\n</main>\n</div>\n<script>{JS}{SEARCH_JS}</script>\n</body>\n</html>\n"
    )


# 節の区切り: h2・h3 と、id を持つ折りたたみ（details の summary を見出しとして扱う）
SECTION = re.compile(r'<h[23] id="([^"]*)">(.*?)</h[23]>|<details id="([^"]*)"[^>]*>\s*<summary>(.*?)</summary>', re.S)


def plain(fragment: str) -> str:
    """HTML の断片を、検索に使う 1 行の文字にする。"""
    s = re.sub(r'<h1[^>]*>.*?</h1>|<div class="(?:term|file)-bar">.*?</div>', " ", fragment, flags=re.S)  # 題と枠の見出し（コピーの釦）は入れない
    s = re.sub(r'<span class="ln|</t[dh]>|<br\s*/?>', r" \g<0>", s)  # 行と欄がつながらないようにする
    return re.sub(r"\s+", " ", html.unescape(re.sub(r"<[^>]+>", "", s))).strip()


def sections(page_name: str, title: str, body: str) -> list[dict[str, str]]:
    """1 頁の索引。冒頭（見出しの前）と、節ごとに {p: 頁, t: 頁名, a: アンカー, h: 見出し, x: 本文の先頭}。"""
    marks = list(SECTION.finditer(body))
    heads = [("", "", 0)] + [(m.group(1) or m.group(3), plain(m.group(2) or m.group(4)), m.end()) for m in marks]
    ends = [m.start() for m in marks] + [len(body)]
    return [{"p": page_name, "t": title, "a": a, "h": h, "x": plain(body[start:end])[:SNIPPET]}
            for (a, h, start), end in zip(heads, ends)]


def index_json(pages: dict[str, list[dict[str, str]]]) -> str:
    """1 節 1 行の JSON（差分が読めるように）。手順の頁を先に並べる。"""
    names = [n for n in SEARCH_FIRST if n in pages] + [n for n in pages if n not in SEARCH_FIRST]
    rows = [json.dumps(e, ensure_ascii=False, separators=(",", ":")) for n in names for e in pages[n]]
    return "[\n" + ",\n".join(rows) + "\n]\n"


def md_files() -> list[pathlib.Path]:
    found = {p.name: p for p in DOCS.glob("*.md")}
    first = [found.pop(n) for n in ORDER if n in found]
    return first + [found[n] for n in sorted(found)]


def build() -> dict[pathlib.Path, str]:
    out: dict[pathlib.Path, str] = {}
    entries = []
    index: dict[str, list[dict[str, str]]] = {}
    for p in md_files():
        src = p.read_text(encoding="utf-8")
        # MD 同士のリンクは HTML へ
        src_html = re.sub(r"\]\((\./)?([\w.-]+)\.md(#[^)]*)?\)", lambda m: f"]({m.group(1) or ''}{m.group(2)}.html{m.group(3) or ''})", src)
        conv = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists", "md_in_html"],
                                 extension_configs={"toc": {"toc_depth": "2-3" if p.stem in DEEP_TOC else "2-2", "slugify": lambda v, s: "s-" + re.sub(r"\W+", "-", v).strip("-")}})
        body = decorate(conv.convert(FENCE.sub(fence_to_html, src_html)))
        nav = conv.toc if "<li>" in conv.toc else ""
        t = title_of(src, p.stem)
        out[DOCS / f"{p.stem}.html"] = page(t, nav, body)
        index[p.stem] = sections(p.stem, t, body)
        entries.append((p.stem, t, lead_of(src)))
    items = "\n".join(f'<li><a href="./{s}.html">{html.escape(t)}</a><p>{html.escape(d)}</p></li>' for s, t, d in entries)
    body = ('<h1>GrowthNow ハーネス</h1>\n<p class="meta">AI チーム（要件定義・設計・実装・インフラ）を案件のリポジトリに配る汎用版。'
            '原本は <a href="https://github.com/SAS-Sasao/growthnow-harness">リポジトリ</a> の docs/*.md。</p>\n'
            f'<ul class="docs">\n{items}\n</ul>')
    out[DOCS / "index.html"] = page("文書の一覧", "", body)
    out[DOCS / "search-index.json"] = index_json(index)
    return out


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--check", action="store_true")
    a = ap.parse_args()
    files = build()
    stale = [p for p, s in files.items() if not p.exists() or p.read_text(encoding="utf-8") != s]
    if a.check:
        for p in stale:
            print(f"古い: {p.relative_to(ROOT)}（uv run python bin/build_docs.py で作り直す）")
        print(f"build_docs: {len(files)} 件中 {len(stale)} 件が古い")
        return 1 if stale else 0
    for p, s in files.items():
        p.write_text(s, encoding="utf-8")
    print(f"build_docs: {len(files)} 件を書いた（うち変わったもの {len(stale)} 件）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
