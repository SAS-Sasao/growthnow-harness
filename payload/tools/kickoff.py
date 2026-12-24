#!/usr/bin/env python3
"""kickoff — PJ 開始前の取り決め（docs/00-project/kickoff.yaml）の空の見本・問いの一覧・検査。

  uv run python tools/kickoff.py init        # 空の見本を置く（あれば何もしない）
  uv run python tools/kickoff.py questions   # 決めていない問いを点検表の順に出す（PJ 管理チーム /pm-team の壁打ち）
  uv run python tools/kickoff.py check [--release req] [--today YYYY-MM-DD]   # 指摘があれば 1 で終わる
  uv run python tools/kickoff.py show        # 取り決めの状態の一覧

問いと点検は templates/checklists/pj-kickoff.yaml（オーナー指摘 backlog 116・124・125）。
- 値の正は 1 か所: kickoff.yaml には PJ 管理ツール・会議ツールの既定・議事録の承認・レビューの返す期限・開発方式を書く。
  文書の置き場所（plan.yaml）・会議体と体制（stakeholders.yaml）・社内の見積（estimate.yaml）は、そちらの原本の値を読むだけ
- 合意の単位（agreements）ごとに 状態（未確認・確認中・合意・対象外）・合意した日・相手（役割）・合意の期限・問合せの番号・対象外の理由
- 検査（spec_check の PK。重さは templates/standards/check-levels.yaml）:
  PK1 必須の問いの値が無い・対象外の理由が無い・決める人に名前も部署も無い / PK2 合意の期限を過ぎた未合意 /
  PK3 値を読む原本が無い / PK4 社内だけの値（利益率・リスク費）が客先向けの文書に出る / PK5 アジャイルなのに契約前の確認の空き
"""
from __future__ import annotations

import argparse
import datetime
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = "docs/00-project/kickoff.yaml"
CHECKLIST = "templates/checklists/pj-kickoff.yaml"
STATUSES = ("未確認", "確認中", "合意", "対象外")
DONE = ("合意", "対象外")
METHODS = ("ウォーターフォール", "アジャイル", "混在")
AGILE = ("アジャイル", "混在")
AGREEMENT_KEYS = ("status", "agreed_on", "agreed_with", "due", "inquiry", "reason")
ATTACH = "_kickoff"   # 原本の読み込み（render.sources）が PJ 計画の原本に添えるキー（PJ 計画書のコミュニケーションの節が読む）
MINUTES = (("author", "書く人"), ("within", "出す期限"), ("attach", "置き場所と知らせ方"), ("approver", "承認者"),
           ("approve_within", "承認の期限"), ("revise_within", "指摘があったときの再提出"), ("actions", "宿題の書き方"))


def load_checklist(root: pathlib.Path | None = None) -> dict:
    """案件の点検表（templates/checklists/pj-kickoff.yaml）、無ければ汎用版のもの。"""
    for base in ([root] if root else []) + [ROOT]:
        p = pathlib.Path(base) / CHECKLIST
        if p.exists():
            return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return {}


def blank(cl: dict) -> dict:
    """空の見本。合意の単位は点検表の groups の全部。"""
    return {
        "meta": {"title": "PJ 開始前の取り決め", "renders_to": [{"doc": "DOC-P19", "part": str(i)} for i in range(1, len(CHAPTERS) + 1)]},
        "agreements": {g: {"status": "未確認", "agreed_on": "", "agreed_with": "", "due": "", "inquiry": "", "reason": ""}
                       for g in (cl.get("groups") or {})},
        "method": {"choice": "", "reason": "", "scope": "", "agile_checks": []},
        "tools": {"pm": {"name": "", "use": [], "owner": ""}, "meeting": {"name": "", "note": ""}},
        "minutes": {"author": "", "within": "", "attach": "", "approver": "", "approve_within": "", "revise_within": "",
                    "actions": ""},
        "review": {"notify": "", "within": "", "overdue": ""},
    }


HEAD = ("# PJ 開始前の取り決め（tools/kickoff.py。問いは templates/checklists/pj-kickoff.yaml）\n"
        "# 値の正は 1 か所: 文書の置き場所は plan.yaml、会議体と体制は stakeholders.yaml、社内の見積は estimate.yaml に書く（ここは状態だけ）\n"
        "# agreements の status: 未確認 / 確認中 / 合意 / 対象外（対象外は reason が要る）。due は合意の期限、inquiry は問合せの番号\n")


def init(root: pathlib.Path) -> pathlib.Path:
    p = pathlib.Path(root) / FILE
    if not p.exists():
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(HEAD + yaml.safe_dump(blank(load_checklist(root)), allow_unicode=True, sort_keys=False), encoding="utf-8")
    return p


def load(root: pathlib.Path) -> dict:
    p = pathlib.Path(root) / FILE
    if not p.exists():
        return {}
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return {"_broken": True}
    return d if isinstance(d, dict) else {}


def src_path(root: pathlib.Path, name: str) -> pathlib.Path | None:
    """ほかの原本の場所（docs/ の下で同じ名前の最初の 1 つ）。"""
    base = pathlib.Path(root) / "docs"
    hits = sorted(base.rglob(name)) if base.exists() else []
    return hits[0] if hits else None


def _dig(doc, path: str):
    cur = doc
    for k in [x for x in path.split(".") if x]:
        if not isinstance(cur, dict):
            return None
        cur = cur.get(k)
    return cur


def _read(root: pathlib.Path, name: str):
    p = src_path(root, name)
    if p is None:
        return None
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return {}


def value(root: pathlib.Path, doc: dict, key: str):
    """key の値。「ファイル名:節.項目」はその原本、ほかは kickoff.yaml の中。"""
    if ":" in key:
        name, _, path = key.partition(":")
        d = _read(root, name)
        return None if d is None else _dig(d, path)
    return _dig(doc, key)


def filled(v) -> bool:
    if v is None:
        return False
    if isinstance(v, str):
        return bool(v.strip())
    if isinstance(v, (list, dict)):
        return bool(v)
    return True


def _applies(item: dict, doc: dict) -> bool:
    when = item.get("when")
    return not when or str(_dig(doc, "method.choice") or "") in when


def _agreement(doc: dict, group: str) -> dict:
    a = (doc.get("agreements") or {}).get(group) if isinstance(doc.get("agreements"), dict) else None
    return a if isinstance(a, dict) else {}


def questions(doc: dict, cl: dict, root: pathlib.Path, *, all_items: bool = False) -> list[dict]:
    """決めていない問い（値が無く、単位が対象外でない）。all_items なら必須でない問いも。点検表の順。"""
    out = []
    for it in cl.get("items") or []:
        if not (it.get("required") or all_items) or not _applies(it, doc):
            continue
        if _agreement(doc, it.get("group", "")).get("status") == "対象外":
            continue
        if filled(value(root, doc, it.get("key", ""))):
            continue
        out.append(it)
    return out


def group_name(cl: dict, g: str) -> str:
    return str(((cl.get("groups") or {}).get(g) or {}).get("name") or g)


def _date(v) -> datetime.date | None:
    if isinstance(v, datetime.date):
        return v
    try:
        return datetime.date.fromisoformat(str(v).strip())
    except ValueError:
        return None


def check(doc: dict, cl: dict, root: pathlib.Path, *, today: str | None = None, release: str | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。level は warn か error（release を付けると PK1・PK2・PK3・PK5 もエラー）。"""
    level = "error" if release else "warn"
    out: list[tuple[str, str, str]] = []
    if not doc:
        return [(level, "PK1", f"{FILE} が無い（tools/kickoff.py init で空の見本を置き、/pm-team の壁打ちで埋める）")]
    groups = cl.get("groups") or {}
    for g in groups:
        a = _agreement(doc, g)
        if a.get("status") == "対象外" and not filled(a.get("reason")):
            out.append((level, "PK1", f"{group_name(cl, g)}: 対象外にした理由（agreements.{g}.reason）が無い"))
        elif a.get("status") not in STATUSES:
            out.append((level, "PK1", f"{group_name(cl, g)}: 合意の状態（agreements.{g}.status）が {'・'.join(STATUSES)} のどれでもない"))
    today_ = _date(today) or datetime.date.today()
    for g in groups:
        a = _agreement(doc, g)
        if not filled(a.get("due")):
            continue
        due = _date(a.get("due"))
        if due is None:
            out.append((level, "PK1", f"{group_name(cl, g)}: 合意の期限（agreements.{g}.due）が日付（YYYY-MM-DD）でない（{a.get('due')}）"))
        elif a.get("status") not in DONE and due < today_:
            inq = f"。問合せ {a['inquiry']}" if filled(a.get("inquiry")) else "。問合せの番号が無い（inquiries に起こして番号を書く）"
            out.append((level, "PK2", f"{group_name(cl, g)}: 合意の期限 {due.isoformat()} を過ぎたが {a.get('status') or '未確認'}{inq}"))
    choice = _join(_dig(doc, "method.choice"))
    if choice and choice not in METHODS:
        out.append((level, "PK1", f"開発方式（method.choice）が {'・'.join(METHODS)} のどれでもない（{choice}）"))
    if choice in AGILE and _agreement(doc, "method").get("status") != "対象外":
        done = {str(x.get("no")) for x in _dig(doc, "method.agile_checks") or [] if isinstance(x, dict) and filled(x.get("result"))}
        left = [a for a in cl.get("agile_checks") or [] if str(a.get("no")) not in done]
        if left:
            out.append((level, "PK5", f"開発方式が{choice}なのに、契約前の確認の 9 項目のうち {len(left)} 項目に結果が無い（"
                                      + "・".join(f"{a['no']} {a['item']}" for a in left) + "。method.agile_checks の no と result）"))
    missing_src: set[str] = set()
    for it in questions(doc, cl, root):
        key = it.get("key", "")
        if key == "method.agile_checks":   # 9 項目の空きは PK5 が数える
            continue
        if ":" in key and src_path(root, key.partition(":")[0]) is None:
            missing_src.add(key.partition(":")[0])
            continue
        out.append((level, "PK1", f"{it['id']} {group_name(cl, it.get('group', ''))}: 未記入（{key}）。問いは tools/kickoff.py questions"))
    if _agreement(doc, "members").get("status") != "対象外":
        for who in member_gaps(root):
            out.append((level, "PK1", f"体制の参画者: 決めることのある {who} に名前も部署も無い（stakeholders.yaml の items の name か dept）"))
    for name in sorted(missing_src):
        out.append((level, "PK3", f"値を読む原本 {name} が無い（その原本を作ってから取り決めを書く）"))
    return out


def _join(v) -> str:
    if isinstance(v, list):
        return "・".join(str(x) for x in v if filled(x))
    return "" if v is None else str(v).strip()


def tool_rows(doc: dict) -> list[dict]:
    """使うツールの行（PJ 計画書のコミュニケーション・PJ 運営ガイドライン）。[{kind, name, use, owner}]。"""
    tl = doc.get("tools") if isinstance(doc.get("tools"), dict) else {}
    out = []
    for key, kind in (("pm", "PJ 管理ツール"), ("meeting", "会議ツール")):
        x = tl.get(key) if isinstance(tl.get(key), dict) else {}
        if filled(x.get("name")):
            out.append({"kind": kind, "name": _join(x.get("name")), "use": _join(x.get("use") or x.get("note")),
                        "owner": _join(x.get("owner"))})
    return out


def minutes_rows(doc: dict) -> list[dict]:
    """議事録の承認の行。[{item, rule}]。"""
    m = doc.get("minutes") if isinstance(doc.get("minutes"), dict) else {}
    return [{"item": lab, "rule": _join(m.get(k))} for k, lab in MINUTES if filled(m.get(k))]


def meeting_tool(doc: dict) -> str:
    """会議ツールの既定（会議体の原本の tool が無い会議体に使う）。"""
    x = ((doc.get("tools") or {}).get("meeting") if isinstance(doc.get("tools"), dict) else None) or {}
    return _join(x.get("name")) if isinstance(x, dict) else ""


def approval_text(doc: dict) -> str:
    """議事録の承認の 1 文（会議体一覧の列）。承認者と期限・再提出。決めていなければ空。"""
    m = doc.get("minutes") if isinstance(doc.get("minutes"), dict) else {}
    if not filled(m.get("approver")):
        return ""
    s = f"{_join(m.get('approver'))}が承認"
    if filled(m.get("approve_within")):
        s += f"（{_join(m.get('approve_within'))}）"
    if filled(m.get("revise_within")):
        s += f"。指摘は{_join(m.get('revise_within'))}に直して再提出"
    return s


def attach(srcs: dict) -> dict:
    """原本の読み込み（{相対パス: 中身}）で、取り決めがあれば PJ 計画の原本に ATTACH で添える（PJ 計画書の節が読む。原本は 1 つのまま）。"""
    k = srcs.get(FILE)
    if not isinstance(k, dict) or not k or k.get("_broken"):
        return srcs
    for rel, doc in srcs.items():
        if pathlib.PurePosixPath(rel).name == "plan.yaml" and isinstance(doc, dict) and not doc.get("_broken"):
            srcs[rel] = {**doc, ATTACH: k}
    return srcs


def member_gaps(root: pathlib.Path) -> list[str]:
    """決めることのある参画者で、名前（name）も部署（dept）も無い人の呼び名。"""
    st = _read(root, "stakeholders.yaml") or {}
    out = []
    for it in st.get("items") or [] if isinstance(st, dict) else []:
        if isinstance(it, dict) and filled(it.get("decides")) and not (filled(it.get("name")) or filled(it.get("dept"))):
            out.append(str(it.get("label") or it.get("role") or it.get("id") or "?"))
    return out


def exposure(root: pathlib.Path) -> list[tuple[str, str, str]]:
    """PK4 社内だけの値（利益率の言い方・予備費・リスクの積み・原価・提示額の目安・利益の金額）が、客先向けの生成物
    （deliverables/ の、名前が _ で始まるファイルとフォルダを除くもの）に出ている。見積の原本がある案件だけ。"""
    import estimate
    import spec_check
    est = _read(root, "estimate.yaml")
    if not isinstance(est, dict) or not est:
        return []
    base = sum(r["amount"] or 0 for r in estimate.plan_by_phase(est, _read(root, "plan.yaml") or {})) or None
    values = estimate.internal_values(est, base)
    out_dir = pathlib.Path(root) / "deliverables"
    res = []
    for p in sorted(out_dir.rglob("*")) if out_dir.is_dir() else []:
        if not p.is_file() or p.suffix not in (".html", ".pptx", ".docx", ".xlsx") or p.name.startswith(("_", "~$")):
            continue
        rel = p.relative_to(out_dir)
        if any(x.startswith("_") for x in rel.parts[:-1]):
            continue
        text = spec_check._out_text(p)
        hits = [w for w in estimate.PRICE_WORDS if w in text]
        hits += [f"{v:,}" for v in sorted(values) if re.search(rf"(?<![\d,.])({re.escape(f'{v:,}')}|{v})(?![\d,])", text)]
        if hits:
            res.append(("error", "PK4", f"deliverables/{rel.as_posix()}: 客先向けの文書に社内だけの値が出ている（{'・'.join(dict.fromkeys(hits))}）。"
                                        "利益率・原価・予備費とリスクの積みは社内用の見積内訳（DOC-P90）にだけ出す"))
    return res


# ---------------------------------------------------------------- PJ 運営ガイドライン（社内向けの HTML。目録の章ごとに 1 つずつ）
# 章立ては、実務の PJ 運営ガイド（体制・進め方・文書管理・コミュニケーション・レビュー・ツール）の章のうち、開始前の取り決めで決まるもの。
# 値は原本から引くだけ（取り決め・PJ 計画の文書の置き場所・会議体の原本）。ほかの運営の決め事は PJ 計画書の第 4 部を参照する
CHAPTERS = (("method", "開発方式と進め方"), ("tools", "使うツール"), ("documents", "文書の置き場所"), ("meetings", "会議体と議事録"),
            ("review", "成果物のレビュー"), ("agreements", "取り決めの合意の状態"))
NOT_YET = "まだ決めていない（PJ 開始前の取り決めの原本 {f} の {k}。PJ 管理チームの壁打ちで決める）"
SOURCE_RULE = ("文書の原本（要件・設計・計画の YAML）は Git のリポジトリが正で、共有の場に置く Excel・PowerPoint・PDF は原本から作った生成物である。"
               "共有の場の文書に入った指摘や直しは原本に戻して作り直す。WBS も原本（PJ 計画の wbs）が正で、"
               "共有の場の WBS の Excel を直したときは開発側の PM が原本に戻す")


def _empty(esc, s: str) -> str:
    return f'<p class="empty">{esc(s)}</p>'


def guide_html(keys: list[str], doc: dict, data: dict, esc, table) -> str:
    """PJ 運営ガイドラインの章の本文（見出しは目録の章の名前）。keys は章のキー（CHAPTERS）。data は原本（stem → 中身）。"""
    out = []
    data = data if isinstance(data, dict) else {}
    plan = data.get("plan") if isinstance(data.get("plan"), dict) else {}
    st = data.get("stakeholders") if isinstance(data.get("stakeholders"), dict) else {}
    for k in keys:
        if k == "method":
            m = doc.get("method") if isinstance(doc.get("method"), dict) else {}
            if not filled(m.get("choice")):
                out.append(_empty(esc, NOT_YET.format(f=FILE, k="method")))
                continue
            s = f"開発方式は{_join(m.get('choice'))}とする。理由: {_join(m.get('reason')) or '—'}"
            if filled(m.get("scope")):
                s += f"。アジャイルで進める範囲: {_join(m.get('scope'))}"
            out.append(f"<p>{esc(s)}</p>")
            out.append(f"<p>{esc('工程・入口と出口・環境は PJ 計画書の第 5 部（開発計画）に従う')}</p>")
        elif k == "tools":
            rows = tool_rows(doc)
            out.append(table([{"区分": r["kind"], "ツール": r["name"], "使い方": r["use"], "環境": r["owner"]} for r in rows]) if rows
                       else _empty(esc, NOT_YET.format(f=FILE, k="tools")))
        elif k == "documents":
            mg = plan.get("management") if isinstance(plan.get("management"), dict) else {}
            place = (mg.get("documents") or {}).get("place") if isinstance(mg.get("documents"), dict) else None
            rows = [r for r in place if isinstance(r, dict)] if isinstance(place, list) else []
            out.append(table([{"共有の場": r.get("name"), "置き場所": r.get("where"), "置き方": r.get("how"), "知らせ方": r.get("notify")}
                              for r in rows]) if rows else _empty(esc, "まだ決めていない（PJ 計画の management.documents.place）"))
            out.append(f"<p>{esc(SOURCE_RULE)}</p>")
        elif k == "meetings":
            ms = [m for m in st.get("meetings") or [] if isinstance(m, dict)]
            tool = meeting_tool(doc)
            out.append(table([{"会議体": m.get("name"), "頻度": m.get("frequency") or m.get("cadence"), "会議ツール": m.get("tool") or tool,
                               "議事録の置き場所": m.get("minutes")} for m in ms]) if ms
                       else _empty(esc, "まだ決めていない（会議体の原本 stakeholders.yaml の meetings）"))
            mr = minutes_rows(doc)
            out.append(table([{"議事録": r["item"], "決め": r["rule"]} for r in mr]) if mr
                       else _empty(esc, NOT_YET.format(f=FILE, k="minutes")))
        elif k == "review":
            r = doc.get("review") if isinstance(doc.get("review"), dict) else {}
            if not any(filled(r.get(x)) for x in ("notify", "within", "overdue")):
                out.append(_empty(esc, NOT_YET.format(f=FILE, k="review")))
                continue
            w = r.get("within")
            w = f"{w} 営業日以内" if isinstance(w, (int, float)) and not isinstance(w, bool) else _join(w)
            out.append(table([{"項目": "提出の連絡", "決め": _join(r.get("notify"))}, {"項目": "指摘を返す期限", "決め": w},
                              {"項目": "期限を過ぎたとき", "決め": _join(r.get("overdue"))}]))
            out.append(f"<p>{esc('指摘の記録と直し方は PJ 計画書の第 4 部（客先レビューの指摘）に従う')}</p>")
        elif k == "agreements":
            ag = doc.get("agreements") if isinstance(doc.get("agreements"), dict) else {}
            names = {g: (v or {}).get("name", g) for g, v in (load_checklist().get("groups") or {}).items()}
            out.append(table([{"取り決め": names.get(g, g), "状態": a.get("status"), "合意した日": a.get("agreed_on"),
                               "相手": a.get("agreed_with"), "合意の期限": a.get("due"), "問合せ": a.get("inquiry"),
                               "対象外の理由": a.get("reason")} for g, a in ag.items() if isinstance(a, dict)]))
    return "".join(out)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("cmd", choices=["init", "questions", "check", "show"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--release")
    ap.add_argument("--today")
    ap.add_argument("--all", action="store_true", help="questions: 必須でない問いも出す")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    cl = load_checklist(root)
    if a.cmd == "init":
        p = init(root)
        print(f"取り決めの原本: {p.relative_to(root).as_posix()}")
        return 0
    doc = load(root)
    if a.cmd == "questions":
        qs = questions(doc, cl, root, all_items=a.all)
        for q in qs:
            print(f"{q['id']}\t{group_name(cl, q.get('group', ''))}\t{q.get('question', '')}")
        print(f"決めていない問い: {len(qs)} 件")
        return 0
    if a.cmd == "show":
        for g in cl.get("groups") or {}:
            ag = _agreement(doc, g)
            print(f"{group_name(cl, g)}\t{ag.get('status', '')}\t{ag.get('agreed_on', '')}\t{ag.get('due', '')}\t{ag.get('inquiry', '')}")
        return 0
    res = (check(doc, cl, root, today=a.today or datetime.date.today().isoformat(), release=a.release) if doc else []) + exposure(root)
    for lv, code, msg in res:
        print(f"{'エラー' if lv == 'error' else '警告'}\t{code}\t{msg}")
    print(f"取り決めの検査: {len(res)} 件")
    return 1 if res else 0


if __name__ == "__main__":
    sys.exit(main())
