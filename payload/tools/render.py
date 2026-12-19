#!/usr/bin/env python3
"""render — 原本の YAML を、文書の目録（docs/documents.yaml）の様式に流し込んで人が読む形を作る。

  python tools/render.py                  # docs/rendered/ に 文書ごとの HTML・Word（docx）・Excel・目次を書く（Git で管理する）
  python tools/render.py --check          # docs/rendered/ が原本の YAML と合っているか（合わなければ終了コード 1）
  python tools/render.py --root R --out O # テスト用

- 様式のファイル（Word・Excel）に流し込む文書は tools/render_forms.py が作る。公的な様式は templates/public/、
  案件の様式は docs/templates/（対応表は docs/templates/templates.yaml。同じ文書の id なら案件の様式が勝つ）
- 生成物は毎回同じ中身にする。「原本の日付」は原本の YAML の最終コミット日（コミット前は「未コミット」）

- どの YAML がどの文書のどの章になるかは、各 YAML の meta.renders_to が決める（harness-design §5）
- meta の無い YAML は、目録の expects（想定）で章に入れ、目次に「meta なし」と出す
- 目次（out/index.html）には、文書の一覧と逆向きの目次（文書 → 章 → 元の YAML）を出す
- HTML の色はテーマ（明るい・暗い）に追従する変数で描く。全体図（architecture.yaml）は SVG
- Word は python-docx で同じ構成を出す。全体図は Word に入れない（HTML を見る）
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import pathlib
import subprocess
import sys

import yaml

import render_forms

ROOT = pathlib.Path(__file__).resolve().parent.parent
SOURCE_DIRS = ("docs/00-project", "docs/01-requirements", "docs/02-design")
CATALOG = "docs/documents.yaml"
OUT = "docs/rendered"

TITLES = {
    "rfp-items.yaml": "RFP 項目一覧", "intake.yaml": "入力の整理表", "requests.yaml": "要望一覧",
    "glossary.yaml": "用語集", "stakeholders.yaml": "ステークホルダー一覧", "scope.yaml": "スコープ定義・未決",
    "inquiries.yaml": "問合せ一覧", "business-requirements.yaml": "業務要件", "functional-requirements.yaml": "機能要件",
    "nonfunctional-requirements.yaml": "非機能要件", "architecture.yaml": "アーキテクチャ", "tech-stack.yaml": "技術スタック",
    "plan.yaml": "PJ 計画", "risks.yaml": "課題・リスク管理表", "estimate.yaml": "見積もり", "functions.yaml": "機能一覧",
    "screens.yaml": "画面一覧", "batches.yaml": "バッチ一覧", "reports.yaml": "帳票一覧", "interfaces.yaml": "外部 IF 一覧",
    "crud.yaml": "CRUD マトリックス", "modules.yaml": "モジュール構成", "decisions.yaml": "決定の記録",
}
# 項目名の日本語の見出し（無いものはキーのまま出す）
LABELS = {
    "id": "ID", "name": "名前", "title": "題名", "text": "本文", "kind": "種類", "source": "出典", "route": "行き先",
    "handling": "扱い", "reason": "理由", "requests": "要望", "target_roles": "対象", "process": "業務フロー",
    "problem": "問題", "change": "変えること", "as_is": "今", "to_be": "これから", "system_scope": "システムの範囲",
    "br": "業務要件", "fn": "機能要件", "nf": "非機能要件", "inputs": "入力", "outputs": "出力", "rules": "決まり",
    "volume": "量", "roles": "使う人", "exceptions": "例外", "category": "区分", "requirement": "要件",
    "target": "目標値", "measure": "測り方", "layer": "層", "choice": "選んだもの", "rejected": "捨てた案",
    "candidates": "候補", "question": "問い", "proposal": "推す案", "blocks": "止まるもの", "stage": "段",
    "due": "期限", "status": "状態", "answer": "回答", "reflected_to": "反映先", "term": "用語",
    "definition": "定義", "avoid": "避ける言い方", "customer_terms": "発注元の言い方", "maps_to": "対応するもの",
    "role": "役割", "inquiry": "問合せ", "decided_by": "決定", "decision": "決めたこと", "decided_on": "決めた日",
    "basis": "根拠", "affects": "影響する ID", "supersedes": "置き換えた決定", "owner": "担当", "response": "対応",
    "impact": "影響", "likelihood": "起こりやすさ", "effort_days": "工数（人日）", "assumptions": "前提",
    "wbs": "WBS", "task": "作業", "start": "開始", "end": "終了", "priority": "優先度", "description": "説明",
    "purpose": "目的", "terms": "用語", "context": "文脈", "depends_on": "依存", "next": "次", "screens": "画面",
    "apis": "API", "batches": "バッチ", "module": "モジュール", "steps": "手順", "actor": "誰が", "by": "誰が",
    "step": "手順", "tech": "技術", "default": "既定", "overview": "概要", "sizing": "規模", "item": "項目",
    "value": "値", "constraints": "制約", "in_scope": "対象", "out_of_scope": "対象外", "open": "未決",
    "team": "体制", "schedule": "日程", "change_control": "変更管理", "who": "誰", "loc": "場所", "file": "ファイル",
    "to": "行き先", "from": "元", "note": "注記", "count": "件数", "after": "後", "requester": "依頼した人",
    "trigger": "きっかけ", "sort": "並び", "when": "いつ", "meetings": "会議体", "peak": "ピーク", "where": "どこで",
    "kpi": "指標", "continuity": "業務の継続", "phase": "フェーズ", "dept": "部署", "location": "場所",
    "decides": "決めること", "interests": "関心", "related": "関連", "days": "日数", "per": "単位", "what": "何を",
    "frequency": "頻度", "items": "項目", "duty": "役目", "attendees": "出る人", "ref": "参照", "gate": "関門",
    "unit": "単位", "how": "どう", "states": "状態", "of": "対象", "order": "順", "transitions": "状態の遷移",
    "date": "日付", "examples": "例", "rfp": "RFP", "transitions_note": "遷移の注記", "communication": "連絡の方法",
    "processes": "業務フロー", "method": "方法", "fn_count": "機能の数", "coefficients": "係数",
    "common_assumptions": "共通の前提", "assumed_total": "仮の合計", "dates": "日付", "decides_here": "ここで決めること",
    "deliverables": "成果物", "milestones": "マイルストーン", "quality": "品質", "subject": "状態を持つ単位",
    "deliverable": "成果物", "cadence": "頻度", "members": "出る人", "minutes": "議事録", "reviews": "レビュー",
    "from_candidate": "元の候補", "yes": "当てはまる例", "no": "当てはまらない例",
}
CSS = """
:root{--bg:#fbfbf8;--bg2:#f1f2ee;--bg3:#e6e9e2;--text:#1d2420;--muted:#5d6862;--border:#d5d9d3;--accent:#2f6b4f}
@media (prefers-color-scheme:dark){:root{--bg:#161a18;--bg2:#202623;--bg3:#2a312d;--text:#e6ebe7;--muted:#9aa59f;--border:#38403b;--accent:#7cc4a0}}
body{margin:0;background:var(--bg);color:var(--text);font:15px/1.7 "Noto Sans JP","Hiragino Sans",sans-serif}
main{max-width:1180px;margin:0 auto;padding:32px 20px}
h1{font-size:24px;margin:0 0 6px}h2{font-size:18px;margin:36px 0 8px;padding-bottom:4px;border-bottom:2px solid var(--border)}
h3{font-size:15px;margin:22px 0 4px}h4{font-size:14px;margin:14px 0 4px;color:var(--muted)}
.meta,.src{color:var(--muted);font-size:13px}a{color:var(--accent)}
.cover{border:1px solid var(--border);background:var(--bg2);padding:16px 20px;margin:0 0 20px}
.cover dl{display:grid;grid-template-columns:8em 1fr;gap:2px 12px;margin:8px 0 0;font-size:14px}.cover dt{color:var(--muted)}
.toc ol{margin:4px 0 0 1.2em;padding:0}.empty{color:var(--muted);font-style:italic}
.table-wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;font-size:13px;margin:4px 0 8px}
th,td{border:1px solid var(--border);padding:6px 8px;vertical-align:top;text-align:left}
th{background:var(--bg2);white-space:nowrap}td.id{white-space:nowrap;font-weight:700}
figure{margin:12px 0}figcaption{color:var(--muted);font-size:13px}
tr.sub>td{background:var(--bg2);padding:6px 8px 8px 24px}.sub-title{margin:0 0 4px;color:var(--muted);font-size:12px}
tr.sub table{font-size:12px;margin:0}
"""


# ---------------------------------------------------------------- 読み込み
def load(path: pathlib.Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return {"_broken": True}


def sources(root: pathlib.Path) -> dict[str, dict]:
    out = {}
    for d in SOURCE_DIRS:
        base = root / d
        if base.exists():
            for p in sorted(base.rglob("*.yaml")):
                rel = str(p.relative_to(root))
                if not rel.startswith("docs/00-project/runs/"):   # 実行の記録は文書の元ではない
                    out[rel] = load(p)
    return out


def assign(catalog: dict, srcs: dict[str, dict]) -> tuple[dict, set[str]]:
    """{(doc, part): [rel]} と、meta が無く目録の想定で入れた YAML の集合。

    様式のファイルに流し込む文書（form のある文書）は、いつも目録の想定（expects）で章に入れる（同じ原本の別の見せ方のため）。
    想定のパスに無いときは、同じファイル名の原本を使う（古い置き方の原本でも流し込めるように。置き場所は spec_check の M3 が見る）。
    """
    parts: dict[tuple[str, str], list[str]] = {}
    no_meta: set[str] = set()
    expects: dict[str, list[tuple[str, str]]] = {}
    by_name: dict[str, list[str]] = {}
    for rel in srcs:
        by_name.setdefault(pathlib.PurePosixPath(rel).name, []).append(rel)

    def real(e: str) -> str | None:
        if e in srcs:
            return e
        stage = pathlib.PurePosixPath(e).parts[:2]   # 同じ段（docs/01-requirements など）の中だけで探す
        same = [r for r in by_name.get(pathlib.PurePosixPath(e).name, []) if pathlib.PurePosixPath(r).parts[:2] == stage]
        return same[0] if len(same) == 1 else None
    for d in catalog.get("documents") or []:
        for p in d.get("parts") or []:
            for e in p.get("expects") or []:
                if d.get("form"):
                    rel = real(e)
                    if rel:
                        parts.setdefault((d["id"], str(p["part"])), []).append(rel)
                else:
                    expects.setdefault(e, []).append((d["id"], str(p["part"])))
    for rel, doc in srcs.items():
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if isinstance(meta, dict) and meta.get("renders_to"):
            targets = [(t.get("doc"), str(t.get("part"))) for t in meta["renders_to"] if isinstance(t, dict)]
        else:
            targets = [t for e, ts in expects.items() if real(e) == rel for t in ts]
            if targets:
                no_meta.add(rel)
        for t in targets:
            parts.setdefault(t, []).append(rel)
    return parts, no_meta


def source_date(root: pathlib.Path) -> str:
    """生成物に書く「原本の日付」。原本にコミットしていない変更があれば今日、無ければ原本の最終コミット日。

    今日の日付をいつも使うと、原本を変えていないのに作り直すたびに差分が出る。--check は日付と版を比べない。
    """
    paths = ["--", *SOURCE_DIRS, CATALOG, "docs/templates", "project.yaml"]
    st = subprocess.run(["git", "-C", str(root), "status", "--porcelain", *paths], capture_output=True, text=True)
    if st.returncode != 0:
        return "未コミット"
    if st.stdout.strip():
        return dt.date.today().isoformat()
    r = subprocess.run(["git", "-C", str(root), "log", "-1", "--format=%cs", *paths], capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "未コミット"


def version(root: pathlib.Path, stage: str) -> str:
    prefixes = {"要件定義": ["req"], "設計": ["spec"]}.get(stage, ["req", "spec"])

    def git(*a):
        r = subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)
        return r.stdout.split() if r.returncode == 0 else []
    here = [t for t in git("tag", "--points-at", "HEAD") if t.split("/")[0] in prefixes]
    if here:
        return f"{here[0]}（承認済み）"
    latest = []
    for pf in prefixes:
        latest += git("tag", "-l", f"{pf}/*", "--sort=-v:refname")[:1]
    return "作業中" + (f"（最新の承認: {', '.join(latest)}）" if latest else "（まだ承認していない）")


# ---------------------------------------------------------------- HTML
def esc(v) -> str:
    return html.escape(str(v))


def cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return "<br>".join(cell(x) for x in v)
    if isinstance(v, dict):
        return "<br>".join(f"{esc(LABELS.get(str(k), k))}: {cell(x)}" for k, x in v.items())
    return esc(v)


def columns(rows: list[dict]) -> list[str]:
    cols: list[str] = []
    for r in rows:
        for k in r:
            if k not in cols:
                cols.append(k)
    return cols


def is_rows(v) -> bool:
    """dict のリスト（入れ子の表にする値）か。"""
    return isinstance(v, list) and len(v) > 0 and all(isinstance(x, dict) for x in v)


def table(rows: list[dict]) -> str:
    """行の表。入れ子の表（状態の遷移など、dict のリスト）は 1 つのセルに詰めず、その行の下に小さな表で出す。"""
    nested = [c for c in columns(rows) if any(is_rows(r.get(c)) for r in rows)]
    cols = [c for c in columns(rows) if c not in nested]
    head = "".join(f"<th>{esc(LABELS.get(str(c), c))}</th>" for c in cols)
    body = []
    for r in rows:
        body.append("<tr>" + "".join(f'<td class="{"id" if c == "id" else ""}">{cell(r.get(c))}</td>' for c in cols) + "</tr>")
        for c in nested:
            v = r.get(c)
            if is_rows(v):
                body.append(f'<tr class="sub"><td colspan="{len(cols)}"><p class="sub-title">{esc(r.get("id", ""))} の{esc(LABELS.get(str(c), c))}</p>{table(v)}</td></tr>')
            elif v not in (None, [], ""):
                body.append(f'<tr class="sub"><td colspan="{len(cols)}">{esc(LABELS.get(str(c), c))}: {cell(v)}</td></tr>')
    return f'<div class="table-wrap"><table><thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table></div>'


def diagram_model(doc: dict) -> tuple[list[dict], list[dict]] | None:
    """architecture.yaml の diagram（layers・flows）。無ければ items の layer から層ごとに並べる。"""
    dg = doc.get("diagram") if isinstance(doc, dict) else None
    if isinstance(dg, dict) and dg.get("layers"):
        return [l for l in dg["layers"] if isinstance(l, dict)], [f for f in dg.get("flows") or [] if isinstance(f, dict)]
    layers: dict[str, list[dict]] = {}
    for it in (doc.get("items") or []) if isinstance(doc, dict) else []:
        if isinstance(it, dict) and it.get("layer"):
            label = str(it.get("name") or it.get("choice") or "").removeprefix("案:").strip()
            layers.setdefault(str(it["layer"]), []).append({"id": it.get("id"), "name": f"{it.get('id')} {label}"})
    if not layers:
        return None
    return [{"id": k, "name": k, "components": v} for k, v in layers.items()], []


def wrap(text: str, n: int, lines: int = 2) -> list[str]:
    out = [text[i:i + n] for i in range(0, len(text), n)][:lines]
    if len(text) > n * lines:
        out[-1] = out[-1][:-1] + "…"
    return out


def svg_diagram(doc: dict, title: str) -> str:
    model = diagram_model(doc)
    if not model:
        return ""
    layers, flows = model
    derived = not (isinstance(doc.get("diagram"), dict) and doc["diagram"].get("layers"))
    W, LW, BAND, GAP = 1120, 150, 96, 14
    pos: dict[str, tuple[float, float, float]] = {}
    body = []
    for li, layer in enumerate(layers):
        y = 20 + li * (BAND + GAP)
        comps = [c for c in layer.get("components") or [] if isinstance(c, dict)]
        body.append(f'<rect x="10" y="{y}" width="{W - 20}" height="{BAND}" fill="var(--bg2)" stroke="var(--border)"/>')
        for k, line in enumerate(wrap(str(layer.get("name", "")), 9)):
            body.append(f'<text x="22" y="{y + 40 + k * 18}" font-size="13" font-weight="700" fill="var(--text)">{esc(line)}</text>')
        n = max(len(comps), 1)
        bw = min(220, (W - LW - 30 - GAP * (n - 1)) / n)
        for ci, c in enumerate(comps):
            x = LW + ci * (bw + GAP)
            body.append(f'<rect x="{x:.0f}" y="{y + 16}" width="{bw:.0f}" height="{BAND - 32}" rx="3" fill="var(--bg)" stroke="var(--accent)"/>')
            label = str(c.get("name", c.get("id", "")))
            per = max(int(bw // 13), 4)
            lines = wrap(label, per) + ([f"（{c['tech']}）"] if c.get("tech") else [])
            for k, line in enumerate(lines[:3]):
                body.append(f'<text x="{x + 8:.0f}" y="{y + 36 + k * 16}" font-size="12" fill="var(--text)">{esc(line[:per])}</text>')
            pos[str(c.get("id"))] = (x + bw / 2, y + 16, y + BAND - 16)
    for f in flows:
        a, b = pos.get(str(f.get("from"))), pos.get(str(f.get("to")))
        if not a or not b:
            continue
        down = b[1] >= a[1]
        y1, y2 = (a[2], b[1]) if down else (a[1], b[2])
        body.append(f'<line x1="{a[0]:.0f}" y1="{y1}" x2="{b[0]:.0f}" y2="{y2}" stroke="var(--accent)" stroke-width="1.5" marker-end="url(#arr)"/>')
        if f.get("label"):
            body.append(f'<text x="{(a[0] + b[0]) / 2 + 6:.0f}" y="{(y1 + y2) / 2:.0f}" font-size="11" fill="var(--muted)">{esc(f["label"])}</text>')
    H = 20 + len(layers) * (BAND + GAP)
    names = "・".join(str(l.get("name")) for l in layers)
    return (f'<figure><svg viewBox="0 0 {W} {H}" role="img" aria-label="{esc(title)}の全体図。層: {esc(names)}" '
            f'style="width:100%;height:auto;max-width:{W}px">'
            '<defs><marker id="arr" viewBox="0 0 10 10" refX="9" refY="5" markerWidth="7" markerHeight="7" orient="auto">'
            '<path d="M0,0 L10,5 L0,10 z" fill="var(--accent)"/></marker></defs>'
            + "".join(body) + '</svg><figcaption>' + esc(title) + ('の全体図（diagram が無いため items の層ごとに並べただけ。流れは描いていない。'
                                         'architecture.yaml に diagram の layers・flows を書くと流れつきで描く）' if derived
                                         else 'の全体図（原本の diagram の層と流れから生成）') + '</figcaption></figure>')


def body_html(rel: str, doc: dict) -> str:
    if not isinstance(doc, dict) or doc.get("_broken"):
        return '<p class="empty">YAML が読めない（spec-check の Y1 を見る）</p>'
    out = []
    if pathlib.PurePosixPath(rel).name == "architecture.yaml":
        out.append(svg_diagram(doc, TITLES["architecture.yaml"]))
    for key, val in doc.items():
        if key in ("meta", "diagram"):
            continue
        label = "" if key == "items" else f"<h4>{esc(LABELS.get(key, key))}</h4>"
        if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
            out.append(label + table(val))
        else:
            out.append(label + f"<p>{cell(val)}</p>")
    return "".join(out)


def page(title: str, body: str) -> str:
    return (f'<!DOCTYPE html><html lang="ja"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width">'
            f"<title>{esc(title)}</title><style>{CSS}</style></head><body><main>{body}</main></body></html>")


def title_of(rel: str, doc: dict) -> str:
    meta = doc.get("meta") if isinstance(doc, dict) else None
    if isinstance(meta, dict) and meta.get("title"):
        return str(meta["title"])
    return TITLES.get(pathlib.PurePosixPath(rel).name, pathlib.PurePosixPath(rel).stem)


def document_html(d: dict, parts: dict, srcs: dict, no_meta: set, project: dict, ver: str, today: str) -> str:
    toc = "".join(f'<li><a href="#p{esc(p["part"])}">{esc(p["name"])}</a></li>' for p in d.get("parts") or [])
    out = [f'<h1>{esc(d["name"])}</h1>',
           '<section class="cover"><dl>'
           f'<dt>案件</dt><dd>{esc(project.get("name", ""))}</dd>'
           f'<dt>版</dt><dd>{esc(ver)}</dd><dt>原本の日付</dt><dd>{today}</dd>'
           f'<dt>様式</dt><dd>{esc(d.get("template", ""))}</dd>'
           '<dt>注意</dt><dd>生成物。直すときは原本の YAML を直す</dd></dl></section>',
           f'<nav class="toc"><h2>目次</h2><ol>{toc}</ol></nav>']
    for p in d.get("parts") or []:
        out.append(f'<h2 id="p{esc(p["part"])}">{esc(p["part"])}. {esc(p["name"])}</h2>')
        rels = parts.get((d["id"], str(p["part"])), [])
        if not rels:
            exp = "・".join(p.get("expects") or []) or "なし"
            out.append(f'<p class="empty">元になる YAML がまだ無い（想定: {esc(exp)}）</p>')
        for rel in rels:
            note = "（meta なし。目録の想定で入れた）" if rel in no_meta else ""
            out.append(f'<h3>{esc(title_of(rel, srcs[rel]))}</h3><p class="src">原本: {esc(rel)}{note}</p>')
            out.append(body_html(rel, srcs[rel]))
    return page(d["name"], "".join(out))


# ---------------------------------------------------------------- Word
def text_of(v) -> str:
    if v is None:
        return ""
    if isinstance(v, list):
        return "\n".join(text_of(x) for x in v)
    if isinstance(v, dict):
        return "\n".join(f"{LABELS.get(k, k)}: {text_of(x)}" for k, x in v.items())
    return str(v)


def document_docx(d: dict, parts: dict, srcs: dict, no_meta: set, project: dict, ver: str, today: str, path: pathlib.Path) -> None:
    from docx import Document
    doc = Document()
    doc.add_heading(d["name"], level=0)
    for k, v in (("案件", project.get("name", "")), ("版", ver), ("原本の日付", today), ("様式", d.get("template", "")),
                 ("注意", "生成物。直すときは原本の YAML を直す")):
        doc.add_paragraph(f"{k}: {v}")
    doc.add_heading("目次", level=1)
    for p in d.get("parts") or []:
        doc.add_paragraph(f"{p['part']}. {p['name']}")
    for p in d.get("parts") or []:
        doc.add_heading(f"{p['part']}. {p['name']}", level=1)
        rels = parts.get((d["id"], str(p["part"])), [])
        if not rels:
            doc.add_paragraph("元になる YAML がまだ無い（想定: " + ("・".join(p.get("expects") or []) or "なし") + "）")
        for rel in rels:
            src = srcs[rel]
            doc.add_heading(title_of(rel, src), level=2)
            doc.add_paragraph("原本: " + rel + ("（meta なし。目録の想定で入れた）" if rel in no_meta else ""))
            if not isinstance(src, dict) or src.get("_broken"):
                doc.add_paragraph("YAML が読めない")
                continue
            if pathlib.PurePosixPath(rel).name == "architecture.yaml" and diagram_model(src):
                doc.add_paragraph("全体図は HTML 版にある（Word には入れていない）")
            for key, val in src.items():
                if key in ("meta", "diagram"):
                    continue
                if key != "items":
                    doc.add_heading(LABELS.get(key, key), level=3)
                if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
                    cols = columns(val)
                    if len(cols) <= 6:
                        t = doc.add_table(rows=1, cols=len(cols))
                        t.style = "Table Grid"
                        for j, c in enumerate(cols):
                            t.rows[0].cells[j].text = LABELS.get(c, c)
                        for r in val:
                            cells = t.add_row().cells
                            for j, c in enumerate(cols):
                                cells[j].text = text_of(r.get(c))
                    else:   # 列が多いと Word では読めないので、1 件ずつ「項目 | 値」の表にする
                        for r in val:
                            doc.add_paragraph(str(r.get("id", "")), style="Heading 4")
                            t = doc.add_table(rows=0, cols=2)
                            t.style = "Table Grid"
                            for c in cols:
                                if c != "id" and r.get(c) not in (None, "", []):
                                    cells = t.add_row().cells
                                    cells[0].text, cells[1].text = LABELS.get(c, c), text_of(r.get(c))
                else:
                    doc.add_paragraph(text_of(val))
    cp = doc.core_properties
    cp.title, cp.author, cp.last_modified_by = d["name"], render_forms.GENERATOR, render_forms.GENERATOR
    cp.created = cp.modified = cp.last_printed = render_forms.stamp(today)
    cp.revision = 1
    doc.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))


# ---------------------------------------------------------------- Excel（問合せ一覧）
def inquiries_xlsx(doc: dict, out: pathlib.Path, today: str = "") -> None:
    from openpyxl import Workbook
    from openpyxl.styles import Alignment, Font, PatternFill
    cols = [("id", "ID", 10), ("kind", "種類", 12), ("question", "問い", 48), ("proposal", "推す案", 36),
            ("source", "出典", 14), ("blocks", "止まるもの", 14), ("stage", "段", 8), ("due", "回答期限", 12),
            ("status", "状態", 10), ("answer", "回答", 40), ("reflected_to", "反映先", 14)]
    wb = Workbook()
    ws = wb.active
    ws.title = "問合せ一覧"
    for j, (_, label, width) in enumerate(cols, 1):
        c = ws.cell(row=1, column=j, value=label)
        c.font = Font(bold=True)
        c.fill = PatternFill("solid", fgColor="E8ECE6")
        ws.column_dimensions[c.column_letter].width = width
    for i, it in enumerate([x for x in (doc.get("items") or []) if isinstance(x, dict)], 2):
        for j, (key, _, _) in enumerate(cols, 1):
            v = it.get(key)
            if isinstance(v, list):
                v = ", ".join(map(str, v))
            elif isinstance(v, dict):
                v = v.get("text", "")
            ws.cell(row=i, column=j, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    ws.freeze_panes = "B2"
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(out)
    render_forms.fix_zip(out, render_forms.stamp(today))


# ---------------------------------------------------------------- 全体
def render(root: pathlib.Path, out: pathlib.Path, today: str | None = None) -> dict:
    today = today or source_date(root)
    catalog, notes = render_forms.load_catalog(root)
    proj = load(root / "project.yaml") if (root / "project.yaml").exists() else {}
    project = proj.get("project", {}) if isinstance(proj, dict) else {}
    srcs = sources(root)
    parts, no_meta = assign(catalog, srcs)
    out.mkdir(parents=True, exist_ok=True)
    written, rows, warnings, forms = [], [], [f"目録: {n}" for n in notes], {}
    helpers = {"text_of": text_of, "columns": columns, "labels": LABELS}
    for d in catalog.get("documents") or []:
        used = any(parts.get((d["id"], str(p["part"]))) for p in d.get("parts") or [])
        if not used:
            continue
        ver = version(root, d.get("stage", ""))
        files = []
        fmts = d.get("formats") or ["html"]
        form = d.get("form") if isinstance(d.get("form"), dict) else None
        if "html" in fmts:
            name = f"{d['id']}.html"
            (out / name).write_text(document_html(d, parts, srcs, no_meta, project, ver, today), encoding="utf-8")
            files.append(name)
        if form:
            tpl = render_forms.form_path(root, ROOT, str(form.get("file", "")))
            name = f"{d['id']}.{form.get('kind', 'docx')}"
            if tpl is None:
                warnings.append(f"{d['id']}: 様式のファイル {form.get('file')} が無い（作らなかった）")
            else:
                ctx = {"name": project.get("name", ""), "customer": project.get("customer", ""), "date": today,
                       "date_ja": jdate(today), "version": ver, "template": form.get("file", "")}
                res = render_forms.fill(form, tpl, d, parts, srcs, no_meta, ctx, out / name, helpers)
                warnings += [f"{d['id']}: {w}" for w in res.pop("warnings", [])]
                if not res.pop("skipped", False):
                    files.append(name)
                    forms[d["id"]] = res
        elif "docx" in fmts:
            name = f"{d['id']}.docx"
            document_docx(d, parts, srcs, no_meta, project, ver, today, out / name)
            files.append(name)
        if "xlsx" in fmts and not form:
            for rel in [r for p in d.get("parts") or [] for r in parts.get((d["id"], str(p["part"])), [])]:
                if rel.endswith("inquiries.yaml") and isinstance(srcs[rel], dict) and not srcs[rel].get("_broken"):
                    name = f"{d['id']}.xlsx"
                    inquiries_xlsx(srcs[rel], out / name, today)
                    files.append(name)
        written.append((d, files))
        for p in d.get("parts") or []:
            rels = parts.get((d["id"], str(p["part"])), [])
            rows.append((d["name"], f'{p["part"]}. {p["name"]}', rels))
    orphans = sorted(set(srcs) - {r for rs in parts.values() for r in rs})
    docs_list = "".join(
        f'<li>{esc(d["name"])}（{esc(d["id"])}）: ' + "・".join(f'<a href="{esc(f)}">{esc(f.rsplit(".", 1)[1])}</a>' for f in fs)
        + (f'<span class="meta">　様式: {esc(d["form"].get("file", ""))}</span>' if isinstance(d.get("form"), dict) else "") + "</li>"
        for d, fs in written) or "<li>まだ無い</li>"
    rev = "".join(
        f"<tr><td>{esc(a)}</td><td>{esc(b)}</td><td>" + ("<br>".join(esc(r) + ("（meta なし）" if r in no_meta else "") for r in rels)
                                                           or '<span class="empty">元が無い</span>') + "</td></tr>"
        for a, b, rels in rows)
    idx = (f'<h1>文書の一覧</h1><p class="meta">案件: {esc(project.get("name", ""))}・原本の日付: {today}・目録: {CATALOG}'
           f'（案件の様式: {render_forms.LOCAL_CATALOG}）</p>'
           f"<h2>文書</h2><ul>{docs_list}</ul>"
           '<p class="meta">生成物。直すときは原本の YAML を直して <code>uv run python tools/render.py</code> で作り直す。'
           "様式のファイルに流し込んだ文書の出典と加工した旨は、各ファイルの末尾（Excel は「出典と生成」のシート）にある。</p>"
           '<h2>逆向きの目次（文書 → 章 → 元の YAML）</h2><div class="table-wrap"><table><thead><tr><th>文書</th><th>章</th><th>元の YAML</th></tr></thead>'
           f"<tbody>{rev}</tbody></table></div>"
           "<h2>どの文書にも入っていない YAML</h2>"
           + ("<ul>" + "".join(f"<li>{esc(o)}</li>" for o in orphans) + "</ul>" if orphans else "<p>無い</p>")
           + "<h2>様式との食い違い（警告）</h2>"
           + ("<ul>" + "".join(f"<li>{esc(w)}</li>" for w in warnings) + "</ul>" if warnings else "<p>無い</p>"))
    (out / "index.html").write_text(page("文書の一覧", idx), encoding="utf-8")
    made = {"index.html", *(f for _, fs in written for f in fs)}
    for old in out.iterdir():   # 目録から消えた文書の古い生成物を消す（Git で管理するため）
        if old.is_file() and old.suffix in (".html", ".docx", ".xlsx") and old.name not in made:
            old.unlink()
    return {"documents": [(d["id"], fs) for d, fs in written], "no_meta": sorted(no_meta), "orphans": orphans,
            "warnings": warnings, "forms": forms}


def jdate(date: str) -> str:
    try:
        d = dt.datetime.strptime(date, "%Y-%m-%d")
        return f"{d.year}年{d.month}月{d.day}日"
    except ValueError:
        return date


def check(root: pathlib.Path, out: pathlib.Path) -> list[str]:
    """out の生成物が、いま作り直したものと同じか。版（タグで変わる）と原本の日付は比べない。違うものの一覧。"""
    import tempfile
    with tempfile.TemporaryDirectory() as tmp:
        fresh = pathlib.Path(tmp)
        render(root, fresh)
        want = {p.name for p in fresh.iterdir()}
        have = {p.name for p in out.iterdir()} if out.exists() else set()
        if not out.exists():   # まだ 1 度も作っていない（作ったばかりの案件）。チームの最後の段で作ってコミットする
            return []
        diffs = [f"無い: {n}" for n in sorted(want - have)] + [f"原本に無い（古い）: {n}" for n in sorted(have - want)]
        for n in sorted(want & have):
            if render_forms.text_of_file(fresh / n) != render_forms.text_of_file(out / n):
                diffs.append(f"中身が違う: {n}")
    return diffs


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--out", default=None)
    ap.add_argument("--check", action="store_true", help="作り直さず、docs/rendered/ が原本と合っているかだけ見る")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    out = pathlib.Path(a.out) if a.out else root / OUT
    if a.check:
        if not out.exists():
            print(f"render --check: {OUT}/ がまだ無い（各チームの最後の段で render.py を回してコミットする）。照合しない")
            return 0
        diffs = check(root, out)
        if diffs:
            print(f"render --check: {out.relative_to(root) if out.is_relative_to(root) else out} が原本と合わない（{len(diffs)} 件）。"
                  "`uv run python tools/render.py` で作り直してコミットする")
            for x in diffs:
                print(f"  - {x}")
            return 1
        print("render --check: 生成物は原本と合っている")
        return 0
    res = render(root, out)
    n = sum(len(fs) for _, fs in res["documents"])
    print(f"render: {out.relative_to(root) if out.is_relative_to(root) else out}/ に {len(res['documents'])} 文書（{n} ファイル）と目次を書いた"
          f"・meta なし {len(res['no_meta'])} 件・どの文書にも入らない YAML {len(res['orphans'])} 件・様式との食い違い {len(res['warnings'])} 件")
    for k, v in res["forms"].items():
        print(f"  {k}: " + "・".join(f"{a} {b}" for a, b in v.items()))
    for w in res["warnings"]:
        print(f"  警告: {w}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
