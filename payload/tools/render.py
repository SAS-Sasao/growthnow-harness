#!/usr/bin/env python3
"""render — YAML の原本から人が読む形を作る（08 §8.8。Skill doc-render が使う）。

  python tools/render.py         # out/ に HTML（文書ごと + 目次）と 問合せ一覧の Excel を書く

HTML は cc-sier の ERP 文書と同じく、テーマ（明るい・暗い）に追従する色の変数で描く。
Word・PowerPoint の様式への流し込みは、様式を決めてから足す（GrowthNow の N53）。
"""
from __future__ import annotations

import html
import pathlib
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
TITLES = {
    "rfp-items.yaml": "RFP 項目一覧", "intake.yaml": "入力の整理表", "requests.yaml": "要望一覧",
    "glossary.yaml": "用語集", "stakeholders.yaml": "ステークホルダー一覧", "scope.yaml": "スコープ定義・未決",
    "inquiries.yaml": "問合せ一覧", "business-requirements.yaml": "業務要件", "functional-requirements.yaml": "機能要件",
    "nonfunctional-requirements.yaml": "非機能要件", "architecture.yaml": "システム構成", "plan.yaml": "PJ 計画",
    "risks.yaml": "課題・リスク管理表", "estimate.yaml": "見積もり", "functions.yaml": "機能一覧",
    "screens.yaml": "画面一覧", "batches.yaml": "バッチ一覧", "reports.yaml": "帳票一覧",
    "interfaces.yaml": "外部 IF 一覧", "crud.yaml": "CRUD マトリックス", "modules.yaml": "モジュール構成",
}
CSS = """
:root{--bg:#fbfbf8;--bg2:#f1f2ee;--text:#1d2420;--muted:#5d6862;--border:#d5d9d3;--accent:#2f6b4f}
@media (prefers-color-scheme:dark){:root{--bg:#161a18;--bg2:#202623;--text:#e6ebe7;--muted:#9aa59f;--border:#38403b;--accent:#7cc4a0}}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.7 "Noto Sans JP","Hiragino Sans",sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px}
h1{font-size:22px;margin:0 0 4px}h2{font-size:17px;margin:28px 0 8px;border-bottom:1px solid var(--border)}
.meta{color:var(--muted);font-size:13px}a{color:var(--accent)}
.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px}
th,td{border:1px solid var(--border);padding:6px 8px;vertical-align:top;text-align:left}
th{background:var(--bg2);white-space:nowrap}td.id{white-space:nowrap;font-weight:700}
"""


def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return "<br>".join(cell(x) for x in v)
    if isinstance(v, dict):
        return "<br>".join(f"{html.escape(str(k))}: {cell(x)}" for k, x in v.items())
    return html.escape(str(v))


def table(rows: list[dict]) -> str:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    head = "".join(f"<th>{html.escape(c)}</th>" for c in cols)
    body = "".join(
        "<tr>" + "".join(f'<td class="{"id" if c == "id" else ""}">{cell(r.get(c))}</td>' for c in cols) + "</tr>"
        for r in rows)
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table></div>'


def page(title: str, src: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{html.escape(title)}</title><style>{CSS}</style></head><body><main>"
            f'<h1>{html.escape(title)}</h1><p class="meta">原本: {html.escape(src)}（生成物。直すときは原本の YAML を直す）</p>'
            f"{body}</main></body></html>")


def render_doc(path: pathlib.Path) -> str:
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    parts = []
    for key, val in doc.items():
        if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
            parts.append(f"<h2>{html.escape(key)}</h2>{table(val)}")
        elif isinstance(val, list):
            parts.append(f"<h2>{html.escape(key)}</h2><p>{cell(val)}</p>")
        else:
            parts.append(f"<h2>{html.escape(key)}</h2><p>{cell(val)}</p>")
    return "".join(parts)


def inquiries_xlsx(src: pathlib.Path, out: pathlib.Path) -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    doc = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
    cols = [("id", "ID", 10), ("kind", "種類", 12), ("question", "問い", 48), ("proposal", "推す案", 36),
            ("source", "出典", 14), ("blocks", "止まるもの", 14), ("stage", "段", 8), ("due", "回答期限", 12),
            ("status", "状態", 10), ("answer", "回答", 40)]
    wb = Workbook()
    ws = wb.active
    ws.title = "問合せ一覧"
    for j, (_, label, width) in enumerate(cols, 1):
        c = ws.cell(row=1, column=j, value=label)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8ECE6")
        ws.column_dimensions[c.column_letter].width = width
    for i, it in enumerate(doc.get("items") or [], 2):
        for j, (key, _, _) in enumerate(cols, 1):
            v = it.get(key)
            if isinstance(v, list):
                v = ", ".join(map(str, v))
            elif isinstance(v, dict):
                v = v.get("text", "")
            ws.cell(row=i, column=j, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    wb.save(out)


def main() -> int:
    out = ROOT / "out"
    out.mkdir(exist_ok=True)
    links = []
    for d in ("docs/01-requirements", "docs/02-design"):
        for p in sorted((ROOT / d).glob("*.yaml")):
            title = TITLES.get(p.name, p.stem)
            name = f"{p.parent.name}-{p.stem}.html"
            (out / name).write_text(page(title, str(p.relative_to(ROOT)), render_doc(p)), encoding="utf-8")
            links.append(f'<li><a href="{name}">{html.escape(title)}</a>（{html.escape(str(p.relative_to(ROOT)))}）</li>')
    (out / "index.html").write_text(page("要件定義書・設計書", "docs/", f"<ul>{''.join(links) or '<li>まだ無い</li>'}</ul>"), encoding="utf-8")
    inq = ROOT / "docs/01-requirements/inquiries.yaml"
    if inq.exists():
        inquiries_xlsx(inq, out / "inquiries.xlsx")
    print(f"render: out/ に {len(links)} 文書を書いた" + ("（問合せ一覧の Excel も）" if inq.exists() else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
