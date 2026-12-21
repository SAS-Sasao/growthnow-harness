#!/usr/bin/env python3
"""build_docs — docs/*.md から GitHub Pages 用の HTML を作る。

  uv run python bin/build_docs.py          # docs/*.html と docs/index.html を書く
  uv run python bin/build_docs.py --check  # 書かずに、HTML が MD と合っているかだけ見る（CI 用）

MD が原本。HTML は生成物で、手で直さない。
"""
from __future__ import annotations

import argparse
import html
import pathlib
import re
import sys

import markdown

ROOT = pathlib.Path(__file__).resolve().parent.parent
DOCS = ROOT / "docs"
# 目次に並べる順（無いものは飛ばす。ここに無い MD は末尾に名前順）
ORDER = ["owner-decisions.md", "backlog.md", "lessons.md", "runbook.md", "guide-start.md", "guide-pj.md", "guide-req.md", "guide-design.md", "guide-build.md", "guide-infra.md", "guide-migration.md", "guide-ops.md", "harness-design.md", "changelog.md"]

CSS = """
:root{--bg:#ffffff;--text:#1d2430;--muted:#5b6573;--rule:#d5dae1;--accent:#1f5c7a;--code:#f2f4f7;--mark:#fff4d6}
@media (prefers-color-scheme:dark){:root{--bg:#14181e;--text:#e4e8ee;--muted:#9aa4b1;--rule:#2c333d;--accent:#7fb6d3;--code:#1c222a;--mark:#3a3220}}
*{box-sizing:border-box}
html{font-size:16px}
body{margin:0;background:var(--bg);color:var(--text);font-family:"BIZ UDPGothic","Noto Sans JP","Hiragino Sans","Yu Gothic UI",sans-serif;line-height:1.85}
a{color:var(--accent)}
a:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.wrap{display:grid;grid-template-columns:15rem minmax(0,46rem);gap:3rem;max-width:66rem;margin:0 auto;padding:2.5rem 1.5rem 5rem}
nav{position:sticky;top:1.5rem;align-self:start;font-size:.875rem;line-height:1.6;border-left:3px solid var(--accent);padding-left:1rem}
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
@media (max-width:52rem){.wrap{grid-template-columns:minmax(0,1fr);gap:1.5rem}nav{position:static}}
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
@media print{.term-copy{display:none}}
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
        f'<div class="wrap">\n<nav aria-label="目次">\n<a class="home" href="./index.html">GrowthNow ハーネス</a>\n{nav}\n</nav>\n'
        f"<main>\n{body}\n</main>\n</div>\n<script>{JS}</script>\n</body>\n</html>\n"
    )


def md_files() -> list[pathlib.Path]:
    found = {p.name: p for p in DOCS.glob("*.md")}
    first = [found.pop(n) for n in ORDER if n in found]
    return first + [found[n] for n in sorted(found)]


def build() -> dict[pathlib.Path, str]:
    out: dict[pathlib.Path, str] = {}
    entries = []
    for p in md_files():
        src = p.read_text(encoding="utf-8")
        # MD 同士のリンクは HTML へ
        src_html = re.sub(r"\]\((\./)?([\w.-]+)\.md(#[^)]*)?\)", lambda m: f"]({m.group(1) or ''}{m.group(2)}.html{m.group(3) or ''})", src)
        conv = markdown.Markdown(extensions=["tables", "fenced_code", "toc", "sane_lists"],
                                 extension_configs={"toc": {"toc_depth": "2-2", "slugify": lambda v, s: "s-" + re.sub(r"\W+", "-", v).strip("-")}})
        body = conv.convert(FENCE.sub(fence_to_html, src_html))
        nav = conv.toc if "<li>" in conv.toc else ""
        t = title_of(src, p.stem)
        out[DOCS / f"{p.stem}.html"] = page(t, nav, body)
        entries.append((p.stem, t, lead_of(src)))
    items = "\n".join(f'<li><a href="./{s}.html">{html.escape(t)}</a><p>{html.escape(d)}</p></li>' for s, t, d in entries)
    body = ('<h1>GrowthNow ハーネス</h1>\n<p class="meta">AI チーム（要件定義・設計・実装・インフラ）を案件のリポジトリに配る汎用版。'
            '原本は <a href="https://github.com/SAS-Sasao/growthnow-harness">リポジトリ</a> の docs/*.md。</p>\n'
            f'<ul class="docs">\n{items}\n</ul>')
    out[DOCS / "index.html"] = page("文書の一覧", "", body)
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
