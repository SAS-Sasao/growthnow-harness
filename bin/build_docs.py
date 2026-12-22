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

import markdown

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
# 目次に並べる順（無いものは飛ばす。ここに無い MD は末尾に名前順）
ORDER = ["owner-decisions.md", "backlog.md", "lessons.md", "runbook.md", "guide-start.md", "guide-pj.md", "guide-req.md", "guide-design.md", "guide-build.md", "guide-infra.md", "guide-migration.md", "guide-ops.md", "harness-design.md", "changelog.md"]
# 検索の結果で先に出す頁（手順の頁。ほかは ORDER の順で後ろ）
SEARCH_FIRST = ["runbook", "guide-start", "guide-pj", "guide-req", "guide-design", "guide-build", "guide-infra", "guide-migration", "guide-ops", "harness-design"]
SNIPPET = 200  # 索引に入れる、節の本文の先頭の文字数

CSS = """
:root{--bg:#ffffff;--text:#1d2430;--muted:#5b6573;--rule:#d5dae1;--accent:#1f5c7a;--code:#f2f4f7;--mark:#fff4d6}
@media (prefers-color-scheme:dark){:root{--bg:#14181e;--text:#e4e8ee;--muted:#9aa4b1;--rule:#2c333d;--accent:#7fb6d3;--code:#1c222a;--mark:#3a3220}}
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;background:var(--bg);color:var(--text);font-family:"BIZ UDPGothic","Noto Sans JP","Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.85}
a{color:var(--accent)}
a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{display:grid;grid-template-columns:15rem minmax(0,46rem);gap:3rem;max-width:66rem;margin:0 auto;padding:2.5rem 1.5rem 5rem}
.side{position:sticky;top:1.5rem;align-self:start;min-width:0}
nav{font-size:.875rem;line-height:1.6;border-left:3px solid var(--accent);padding-left:1rem}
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
details{margin:3rem 0 1rem;padding-top:1rem;border-top:1px solid var(--rule)}
summary{cursor:pointer;font-weight:700}
nav .home{display:block;color:var(--muted);text-decoration:none;margin-bottom:.75rem}
nav ul{list-style:none;margin:0;padding:0}
nav li{margin:.35rem 0}
nav a{text-decoration:none;color:var(--text)}
nav a:hover{color:var(--accent)}
main h1{font-size:1.875rem;line-height:1.35;margin:0 0 1.5rem;font-weight:700}
main h2{font-size:1.375rem;margin:3rem 0 1rem;padding-top:1rem;border-top:1px solid var(--rule)}
main h3{font-size:1.0625rem;margin:2rem 0 .5rem}
p,li{max-width:40em}
table{border-collapse:collapse;width:100%;margin:1rem 0 1.5rem;font-size:.9375rem;line-height:1.6;display:block;overflow-x:auto}
th,td{border-bottom:1px solid var(--rule);padding:.5rem .75rem;text-align:left;vertical-align:top}
th{font-weight:700;border-bottom:2px solid var(--text);white-space:nowrap}
code{font-family:"BIZ UDGothic","Noto Sans Mono CJK JP",ui-monospace,monospace;font-size:.875em;background:var(--code);padding:.1em .35em;border-radius:3px}
pre{background:var(--code);padding:1rem 1.25rem;overflow-x:auto;line-height:1.55;border-radius:4px}
pre code{background:none;padding:0}
blockquote{margin:1rem 0;padding:.75rem 1rem;background:var(--mark);border-left:3px solid var(--accent)}
.meta{color:var(--muted);font-size:.875rem;margin-bottom:2rem}
.docs{list-style:none;padding:0}
.docs li{padding:1rem 0;border-bottom:1px solid var(--rule)}
.docs a{font-size:1.125rem;font-weight:700;text-decoration:none}
.docs p{margin:.25rem 0 0;color:var(--muted)}
main{min-width:0}
@media (max-width:52rem){.wrap{grid-template-columns:minmax(0,1fr);gap:1.5rem}.side{position:static}.search-panel{width:100%}}
@media (prefers-reduced-motion:reduce){*{scroll-behavior:auto}}
/* 狭い画面では、入口の表（runbook）と各頁の早見の表だけを詰めて、右端の列が隠れないようにする */
@media (max-width:52rem){
:is([id="s-PM-向け"]~table,[id="s-PM-が見る要点"]+table,[id="s-担当者の早見表"]+table){font-size:.8125rem}
:is([id="s-PM-向け"]~table,[id="s-PM-が見る要点"]+table,[id="s-担当者の早見表"]+table) :is(th,td){padding:.4rem .35rem;white-space:normal}
:is([id="s-PM-向け"]~table,[id="s-PM-が見る要点"]+table,[id="s-担当者の早見表"]+table) code{overflow-wrap:anywhere}
}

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
.term .ln{display:block;white-space:pre}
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
    var el = document.getElementById(decodeURIComponent(location.hash.slice(1)));
    if (el && el.tagName === 'DETAILS') { el.open = true; el.scrollIntoView(); }
  }
  window.addEventListener('hashchange', openTarget);
  openTarget();
})();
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
                                 extension_configs={"toc": {"toc_depth": "2-2", "slugify": lambda v, s: "s-" + re.sub(r"\W+", "-", v).strip("-")}})
        body = conv.convert(FENCE.sub(fence_to_html, src_html))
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
