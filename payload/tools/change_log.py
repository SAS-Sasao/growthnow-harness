#!/usr/bin/env python3
"""change_log — 変更管理台帳（DOC-P18。原本は docs/00-project/changes.yaml）。管理の台帳の設計 2026-12-24 の 2 章。

  uv run python tools/change_log.py check            # 記入の欠け・判断の記録の欠け・起票の漏れを一覧にする（エラーがあれば終了コード 1）
  uv run python tools/change_log.py draft            # レビュー指摘表の「要望」と、範囲・費用を変える問合せの回答から、起票の案を出す
  uv run python tools/change_log.py draft --apply    # 案を台帳に足し、問合せの原本に変更管理の番号（cr）を書く

判断（承認・却下・保留）は人がする。draft は依頼の中身を写すだけで、影響・判断・契約の扱いは書かない。
起票の元は 2 つ:
  レビュー指摘表  取り込んだ台帳の、区分「要望」か対応方針「変更管理へ」の指摘で、対応内容に台帳にある CR の番号が無いもの
  問合せ          scope_change: true（回答で範囲か費用が変わる）で、cr が無いもの
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402

FILE = "docs/00-project/changes.yaml"
INQUIRIES = "docs/01-requirements/shared/inquiries.yaml"
KINDS = ["追加", "変更", "削除"]
DECISIONS = ["承認", "却下", "保留"]
CONTRACTS = ["範囲内", "追加費用"]
LISTS = {"change_kind": {"label": "変更の種類", "values": KINDS}, "change_decision": {"label": "変更の判断", "values": DECISIONS},
         "change_contract": {"label": "契約の扱い", "values": CONTRACTS}}
WAIT_DAYS = 14   # 起票から判断が無いまま知らせる日数
ID_RE = re.compile(r"^CR-\d{3,}$")
CR_IN_TEXT = re.compile(r"(?<![A-Za-z0-9])CR-\d{3,}")
HEAD = """# 変更管理台帳の原本（DOC-P18）。範囲・日程・費用を変える依頼を 1 件ずつ残す。tools/change_log.py draft が起票の案を足す。
# 影響（impact）を調べて書いてから判断する。判断（decision）・判断者・判断日・会議体・契約の扱いは人が決めて書く。
"""
META = {"title": "変更管理台帳", "renders_to": [{"doc": "DOC-P18", "part": "1"}]}


# ---------------------------------------------------------------- 読む
def _s(v) -> str:
    return str(v if v is not None else "").strip()


def _load(root: pathlib.Path, rel: str) -> dict:
    p = root / rel
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return d if isinstance(d, dict) else {}


def _items(doc) -> list[dict]:
    v = doc.get("items") if isinstance(doc, dict) else None
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def load(root: pathlib.Path) -> list[dict]:
    return _items(_load(root, FILE))


def _date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(_s(v).replace("/", "-"))
    except ValueError:
        return None


def _impact(r: dict) -> dict:
    v = r.get("impact")
    return v if isinstance(v, dict) else {}


def _has_impact(r: dict) -> bool:
    return any(_impact(r).get(k) not in (None, "", [], {}) for k in ("requirements", "documents", "effort_days", "schedule", "cost"))


def next_id(items: list[dict]) -> str:
    nums = [int(m.group(1)) for r in items if (m := re.match(r"^CR-(\d+)$", _s(r.get("id"))))]
    return f"CR-{max(nums, default=0) + 1:03d}"


# ---------------------------------------------------------------- 起票の元
def _doc_names(root: pathlib.Path) -> dict[str, str]:
    cat = _load(root, "docs/documents.yaml")
    return {_s(d.get("id")): _s(d.get("name")) for d in cat.get("documents") or [] if isinstance(d, dict)}


def candidates(root: pathlib.Path, today: dt.date | None = None) -> list[dict]:
    """台帳にまだ無い依頼の案。[{source, title, content, requested_by, raised_on, documents, cr（指摘表に書いてある番号）, inquiry}]。"""
    today = today or dt.date.today()
    items = load(root)
    have_ids = {_s(r.get("id")) for r in items}
    have_src = {_s(r.get("source")) for r in items}
    out: list[dict] = []
    folder = root / DP.OUT / DP.REVIEW_DIR / DP.REVIEW_LEDGERS
    if folder.is_dir():
        import review_sheet as RS
        names = _doc_names(root)
        for p in sorted(folder.glob("*.xlsx")):
            if p.name.startswith("~"):
                continue
            pr = RS.parse(p)
            if pr["error"]:
                continue
            m = re.search(r"DOC-[A-Z]\d+", p.name.removeprefix(DP.REVIEW_PREFIX))   # 台帳の名前の先頭は指摘表の ID
            did = m.group(0) if m else ""
            for r in pr["rows"]:
                if _s(r.get("category")) != "要望" and _s(r.get("policy")) != "変更管理へ":
                    continue
                written = CR_IN_TEXT.findall(_s(r.get("answer")))
                if any(x in have_ids for x in written):
                    continue
                src = f"{names.get(did) or p.stem}の指摘（第 {_s(r.get('round')) or '?'} 回 No {_s(r.get('no')) or '?'}）"
                if src in have_src:
                    continue
                what = _s(r.get("what"))
                out.append({"source": src, "title": what.split("\n")[0][:40], "content": what,
                            "requested_by": _s(r.get("by")), "raised_on": _date(r.get("raised")) or today,
                            "documents": [did] if did else [], "cr": written[0] if written else "", "inquiry": ""})
    for q in _items(_load(root, INQUIRIES)):
        iid = _s(q.get("id"))
        if q.get("scope_change") is not True or _s(q.get("cr")) in have_ids - {""}:
            continue
        src = f"問合せ {iid}"
        if src in have_src:
            continue
        ans = q.get("answer") if isinstance(q.get("answer"), dict) else {}
        out.append({"source": src, "title": _s(q.get("question")).split("\n")[0][:40],
                    "content": _s(ans.get("text")) or _s(q.get("question")),
                    "requested_by": _s(ans.get("by")) or "発注元", "raised_on": _date(ans.get("answered_on")) or today,
                    "documents": [], "cr": _s(q.get("cr")), "inquiry": iid})
    return out


# ---------------------------------------------------------------- 確かめる
def check_items(root: pathlib.Path, today: dt.date | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。level は error / warn。"""
    today = today or dt.date.today()
    out: list[tuple[str, str, str]] = []
    items = load(root)
    seen: set[str] = set()
    for i, r in enumerate(items, 1):
        rid = _s(r.get("id"))
        at = rid or f"{i} 行目"
        lack = [lab for k, lab in (("id", "番号"), ("raised_on", "起票日"), ("requested_by", "依頼元"), ("title", "件名"),
                                   ("reason", "理由"), ("kind", "種類")) if not _s(r.get(k))]
        if lack:
            out.append(("error" if set(lack) - {"理由"} else "warn", "CH1", f"{at}: {'・'.join(lack)}が無い"))
        if rid and not ID_RE.match(rid):
            out.append(("error", "CH2", f"{at}: 番号が CR-001 の形でない"))
        if rid and rid in seen:
            out.append(("error", "CH2", f"{at}: 番号が重なる"))
        seen.add(rid)
        for k, lab, values in (("kind", "種類", KINDS), ("decision", "判断", DECISIONS), ("contract", "契約の扱い", CONTRACTS)):
            if _s(r.get(k)) and _s(r.get(k)) not in values:
                out.append(("error", "CH3", f"{at}: {lab}「{_s(r.get(k))}」は選べる値（{'・'.join(values)}）に無い"))
        for k, lab in (("raised_on", "起票日"), ("decided_on", "判断日")):
            if _s(r.get(k)) and _date(r.get(k)) is None:
                out.append(("warn", "CH3", f"{at}: {lab}が日付でない"))
        dec = _s(r.get("decision"))
        if dec:
            miss = [lab for k, lab in (("decided_by", "判断者"), ("decided_on", "判断日"), ("meeting", "会議体")) if not _s(r.get(k))]
            if miss:
                out.append(("warn", "CH4", f"{at}: 判断（{dec}）の{'・'.join(miss)}が無い"))
        if dec == "承認":
            miss = ([] if _has_impact(r) else ["影響"]) + ([] if _s(r.get("contract")) else ["契約の扱い"])
            if miss:
                out.append(("warn", "CH4", f"{at}: 承認したのに{'・'.join(miss)}が無い"))
        raised = _date(r.get("raised_on"))
        if not dec and raised and (today - raised).days > WAIT_DAYS:
            out.append(("warn", "CH5", f"{at}: 起票から {(today - raised).days} 日たつのに判断が無い"))
        if _s(r.get("fixed_version")) and dec != "承認":
            out.append(("warn", "CH6", f"{at}: 承認していないのに反映した版がある"))
    for c in candidates(root, today):
        hint = f"（指摘表に書いた {c['cr']} が台帳に無い）" if c["cr"] else ""
        out.append(("warn", "CH7", f"{c['source']}: 変更管理台帳に起こしていない{hint}。tools/change_log.py draft で起票の案を出す"))
    return out


# ---------------------------------------------------------------- 起票の案
def _row(cid: str, c: dict) -> dict:
    return {"id": cid, "raised_on": c["raised_on"], "requested_by": c["requested_by"], "title": c["title"], "content": c["content"],
            "reason": "", "kind": "", "impact": {"requirements": [], "documents": c["documents"], "effort_days": "",
                                                  "schedule": "", "cost": ""},
            "decision": "", "decided_by": "", "decided_on": "", "meeting": "", "contract": "", "fixed_version": "",
            "source": c["source"]}


def _dump(d: dict) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)


def draft(root: pathlib.Path, apply: bool, today: dt.date | None = None) -> list[dict]:
    """起票の案（番号を振った行）。apply なら台帳に足し、問合せの原本に番号を書く。"""
    items = load(root)
    rows, links = [], []
    for c in candidates(root, today):
        cid = c["cr"] if c["cr"] and not any(_s(r.get("id")) == c["cr"] for r in items + rows) else next_id(items + rows)
        rows.append(_row(cid, c))
        if c["inquiry"]:
            links.append((c["inquiry"], cid))
    if not apply or not rows:
        return rows
    path = root / FILE
    if items:
        text = append_rows(path.read_text(encoding="utf-8"), "items", rows)
    else:
        text = HEAD + _dump({"meta": META, "items": rows})
    yaml.safe_load(text)   # 壊していないか
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    if links:
        q = root / INQUIRIES
        t = q.read_text(encoding="utf-8")
        for iid, cid in links:
            try:
                t = set_fields(t, "items", iid, {"cr": cid})
            except ValueError as e:
                print(f"問合せ {iid} に番号を書けない（手で cr: {cid} を足す）: {e}")
        yaml.safe_load(t)
        q.write_text(t.rstrip("\n") + "\n", encoding="utf-8")
    return rows


# ---------------------------------------------------------------- Excel（render.py から）
COLS = [("番号", 9, "id"), ("起票日", 11, "short"), ("依頼元", 12, "text"), ("件名と内容", 40, "text"), ("理由", 24, "text"),
        ("種類", 7, "short"), ("影響する要件", 18, "text"), ("影響する成果物", 18, "text"), ("工数（人日）", 8, "short"),
        ("日程への影響", 16, "text"), ("費用への影響", 16, "text"), ("判断", 7, "short"), ("判断者", 12, "text"), ("判断日", 11, "short"),
        ("会議体", 14, "text"), ("契約の扱い", 9, "short"), ("反映した版", 10, "short"), ("起票の元", 24, "text")]
KIND_COL, DECISION_COL, CONTRACT_COL = 6, 12, 16
SUM_COLS = [("判断", 14, "text"), ("件数", 9, "short"), ("工数（人日）の合計", 14, "short"), ("うち追加費用の件数", 14, "short")]


def _names_of(root: pathlib.Path | None) -> dict[str, str]:
    """ID → 人が読む名前（成果物・要件・関係者）。台帳に ID の羅列を出さない。"""
    if root is None:
        return {}
    out = dict(_doc_names(root))
    for p in sorted((root / "docs/01-requirements").glob("*/*.yaml")):
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        for r in _items(data):
            name = _s(r.get("name") or r.get("title"))
            if p.name == "stakeholders.yaml":
                name = _s(r.get("abbr") or r.get("label") or r.get("role"))
            if _s(r.get("id")) and name:
                out[_s(r.get("id"))] = name
    return out


def _n(v):
    try:
        x = float(v)
    except (TypeError, ValueError):
        return None
    return int(x) if x == int(x) else x


def build(data: dict, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "",
          root: pathlib.Path | None = None) -> list[str]:
    """変更管理台帳の Excel（表紙・変更の一覧・判断ごとのまとめ・改版履歴・出典と生成）。起票が無くても空の表を作る。"""
    import design_books as DB
    from openpyxl.worksheet.datavalidation import DataValidation
    doc = data.get("changes") if isinstance(data.get("changes"), dict) else None
    if doc is None:
        return ["変更管理台帳: 原本（docs/00-project/changes.yaml）が無いので作らなかった"]
    rows = _items(doc)
    names = _names_of(root)
    nm = lambda v: "・".join(names.get(_s(x), _s(x)) for x in (v if isinstance(v, list) else [v]) if _s(x))  # noqa: E731
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), "")
    parts = {str(p.get("part")): p for p in d.get("parts") or [] if isinstance(p, dict)}
    body = []
    for r in rows:
        im = _impact(r)
        what = "\n".join(x for x in (_s(r.get("title")), _s(r.get("content"))) if x)
        if _s(r.get("content")).startswith(_s(r.get("title"))) and _s(r.get("content")):
            what = _s(r.get("content"))
        eff = _n(im.get("effort_days"))
        body.append([_s(r.get("id")), _s(r.get("raised_on")), nm(r.get("requested_by")), what, _s(r.get("reason")), _s(r.get("kind")),
                     nm(im.get("requirements")), nm(im.get("documents")), "" if eff is None else eff, _s(im.get("schedule")),
                     _s(im.get("cost")), _s(r.get("decision")), nm(r.get("decided_by")), _s(r.get("decided_on")), _s(r.get("meeting")),
                     _s(r.get("contract")), _s(r.get("fixed_version")), _s(r.get("source"))])
    bk.table(parts.get("1", {}).get("name") or "変更の一覧", parts.get("1", {}).get("lead") or "", COLS, body)
    summary = []
    for lab, key in [(x, x) for x in DECISIONS] + [("判断の前", "")]:
        hit = [r for r in rows if _s(r.get("decision")) == key]
        summary.append([lab, len(hit), sum(_n(_impact(r).get("effort_days")) or 0 for r in hit),
                        sum(1 for r in hit if _s(r.get("contract")) == "追加費用")])
    bk.table("判断ごとのまとめ", "判断ごとの件数と工数、追加費用になる件数を示す。判断の前の件数が残っていれば、次の会議体で決める。",
             SUM_COLS, summary)
    for sheet, values_ in ((bk.toc[0][1], body), (bk.toc[1][1], summary)):   # 工数と件数は数のまま（Excel で足せるように）
        for i, row in enumerate(values_, 5):
            for j, v in enumerate(row, 1):
                if isinstance(v, (int, float)):
                    bk.wb[sheet].cell(row=i, column=j).value = v
    ws = bk.wb[bk.toc[0][1]]
    for col, values in ((KIND_COL, KINDS), (DECISION_COL, DECISIONS), (CONTRACT_COL, CONTRACTS)):
        dv = DataValidation(type="list", formula1=f'"{",".join(values)}"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{ws.cell(row=5, column=col).coordinate}:{ws.cell(row=ws.max_row + 50, column=col).coordinate}")
    bk.finish(path, today, "本表は PJ 管理の変更管理台帳の原本から作った。判断と契約の扱いは、記録した会議体で決めたものである。")
    return []


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["check", "draft"])
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--apply", action="store_true")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    if a.cmd == "check":
        res = check_items(root)
        for lv, code, msg in res:
            print(f"{'エラー' if lv == 'error' else '警告'} {code} {msg}")
        print(f"check: {len(load(root))} 件。エラー {sum(1 for x in res if x[0] == 'error')}・警告 {sum(1 for x in res if x[0] == 'warn')}")
        return 1 if any(x[0] == "error" for x in res) else 0
    rows = draft(root, a.apply)
    if not rows:
        print("draft: 起票の案は無い")
        return 0
    print("| 番号 | 起票の元 | 件名 |\n|---|---|---|")
    for r in rows:
        print(f"| {r['id']} | {r['source']} | {r['title']} |")
    print(f"draft: {len(rows)} 件" + ("を台帳に足した。理由・種類・影響を書いてから判断する" if a.apply else "（--apply で台帳に足す）"))
    return 0


if __name__ == "__main__":
    sys.exit(main())
