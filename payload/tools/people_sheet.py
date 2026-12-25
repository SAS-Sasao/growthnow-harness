#!/usr/bin/env python3
"""people_sheet — ステークホルダー一覧（DOC-R12）と会議体一覧（DOC-R13）の Excel。

関係者ごとの部署・関心事・影響度などの詳細と、会議体ごとの出る人・決めることなどの詳細は、HTML・スライドに載せず
この Excel で管理する（オーナー指摘 101。2026-12-20）。業務要件定義書（DOC-R01）の 2-1 は体制図・関係図と要約の表だけ。

原本はそのまま（Excel は生成物）:
  docs/01-requirements/02-business/stakeholders.yaml  items（関係者）・meetings（会議体）・communication（会議体の外の連絡）
  docs/01-requirements/04-plan/plan.yaml               meetings（会議体の時期・ここで決めること。名前で突き合わせる）

列は名前が主。人の ID（SH-xx）は出さず、呼び名で出す（render_forms.flat。オーナー方針 2026-12-19）。全部の行が空の列は出さない。
"""
from __future__ import annotations

import pathlib

import doc_layout as DL
import people
import doc_style as ST
import render_forms

STAKEHOLDER_COLS = [("_name", "呼び名", 24), ("_person", "名前", 24), ("_side", "所属", 10), ("role", "役割", 22), ("dept", "部署", 22),
                    ("location", "場所", 22), ("count", "人数", 8), ("decides", "決めること", 48), ("_period", "参加する期間", 18),
                    ("interests", "関心事", 60), ("influence", "影響度", 9), ("interest", "関心度", 9), ("meetings", "出る会議体", 30),
                    ("contact", "連絡の手段", 20), ("_contact", "会議体の外の連絡", 44), ("reports_to", "報告する先", 20), ("open", "未決", 40),
                    ("note", "備考", 32)]   # 人の ID は出さない（呼び名で見せる。オーナー方針 2026-12-19。tests/tools/test_render_human.py）
# 名前は参画者の表（stakeholders.yaml の items の name）から引く。分からない人は「部署・役割（名前は未確認）」（オーナー 2026-12-25 10:00）。
# 連絡の手段は種類だけ（チャット・メール など）。メールアドレス・電話番号は書かない（.claude/rules/security.md の「人の名前」）
MEETING_COLS = [("name", "会議体", 26), ("purpose", "目的", 40), ("frequency", "頻度", 30), ("_phase", "時期", 24),
                ("attendees", "出る人", 44), ("_decides", "ここで決めること", 50), ("materials", "資料", 30),
                ("minutes", "議事録の置き場所", 30), ("_tool", "会議ツール", 20), ("_approval", "議事録の承認", 40),
                ("note", "備考", 36)]   # 会議ツール・議事録の承認は PJ 開始前の取り決め（tools/kickoff.py）。会議体の原本の tool が勝つ
ALWAYS = {"_name", "_person", "role", "influence", "interest", "name", "purpose", "frequency"}   # 空でも出す列（影響度・関心度は空なら原本に書く欄。プルダウンつき）
KINDS = {"stakeholders": ("ステークホルダー一覧", STAKEHOLDER_COLS), "meetings": ("会議体一覧", MEETING_COLS)}


def _rows(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _ids(v) -> list[str]:
    return [str(x) for x in (v if isinstance(v, list) else [v]) if x not in (None, "")]


def empty(v) -> bool:
    return v is None or v == "" or v == [] or v == {}


def stakeholder_rows(st: dict | None, side_of=None) -> list[dict]:
    """関係者の行。呼び名は label → role。会議体の外の連絡は communication で from・to に出る行（相手と何を）。"""
    import kickoff
    st = st if isinstance(st, dict) else {}
    comm = _rows(st.get("communication"))
    out = []
    for it in _rows(st.get("items")):
        sid = str(it.get("id") or "")
        contact = []
        for c in comm:
            frm, to = _ids(c.get("from")), _ids(c.get("to"))
            what = str(c.get("what") or "").strip()
            if sid and sid in frm:
                contact.append(f"→ {render_forms.flat(to)}: {what}")
            if sid and sid in to:
                contact.append(f"← {render_forms.flat(frm)}: {what}")
        per = it.get("period") if isinstance(it.get("period"), dict) else {}
        span = "〜".join(str(per.get(k) or "") for k in ("from", "to")) if per else ""
        out.append({**it, "_name": it.get("label") or it.get("role") or sid, "_person": kickoff.person_name(it),
                    "_side": it.get("side") or (side_of(it) if side_of else ""), "_period": span if span.strip("〜") else "",
                    "_contact": contact})
    return out


def meeting_rows(st: dict | None, plan: dict | None, ko: dict | None = None) -> list[dict]:
    """会議体の行。関係者の原本の meetings を先に、PJ 計画の meetings にだけある会議体を後に。時期・ここで決めることは PJ 計画から。
    ko は PJ 開始前の取り決め（会議ツールの既定と議事録の承認。無ければ列は空で出ない）。"""
    import kickoff
    ko = ko if isinstance(ko, dict) else {}
    tool, approval = kickoff.meeting_tool(ko), kickoff.approval_text(ko)
    who = {}   # 出る人は「名前（呼び名）」で名前が主。名前の分からない人は「呼び名（名前は未確認）」、人数のある集まりは呼び名だけ
    for it in kickoff._items(st if isinstance(st, dict) else {}):
        call = str(it.get("label") or it.get("role") or it.get("id") or "")
        if it.get("id"):
            who[str(it["id"])] = (f"{kickoff.person_name(it)}（{call}）" if kickoff.has_name(it) else call if kickoff.is_group(it)
                                  else f"{call}（名前は未確認）")
    sm = _rows((st or {}).get("meetings") if isinstance(st, dict) else None)
    pm = _rows((plan or {}).get("meetings") if isinstance(plan, dict) else None)
    by_plan = {str(m.get("name") or "").strip(): m for m in pm}
    names = [str(m.get("name") or "").strip() for m in sm]
    out = []
    for m in sm + [m for m in pm if str(m.get("name") or "").strip() not in names]:
        p = by_plan.get(str(m.get("name") or "").strip(), {})
        att = m.get("attendees") if "attendees" in m else p.get("attendees") or p.get("members")
        att = "・".join(str(who.get(str(x), x)) for x in att) if isinstance(att, list) else att   # 並びは「・」でつなぐ（前からの見せ方）
        out.append({**p, **m, "attendees": att, "_phase": p.get("phase"), "_decides": p.get("decides_here"),
                    "frequency": m.get("frequency") or p.get("frequency"),
                    "_tool": m.get("tool") or tool, "_approval": approval})
    return out


def columns(kind: str, rows: list[dict]) -> list[tuple[str, str, int]]:
    return [c for c in KINDS[kind][1] if c[0] in ALWAYS or any(not empty(r.get(c[0])) for r in rows)]


FICTIONAL_NOTE = "この一覧の人の名前は架空である（公開の見本。実在の人ではない）"


def build(kind: str, data: dict, out: pathlib.Path, today: str = "", d: dict | None = None, lists: dict | None = None,
          side_of=None) -> list[str]:
    """kind: stakeholders か meetings。data は原本（stem → 中身。stakeholders・plan）。返すのは警告。原本に行が無ければ作らない。"""
    from openpyxl import Workbook
    from openpyxl.styles import Alignment
    st, plan = data.get("stakeholders"), data.get("plan")
    rows = stakeholder_rows(st, side_of) if kind == "stakeholders" else meeting_rows(st, plan, data.get("kickoff"))
    title, _ = KINDS[kind]
    if not rows:
        return [f"{title}の元になる行が原本に無い（stakeholders.yaml の {'items' if kind == 'stakeholders' else 'meetings'}）"]
    cols = columns(kind, rows)
    wb = Workbook()
    ST.excel_workbook(wb)
    ws = wb.active
    ws.title = title
    for j, (_, label, width) in enumerate(cols, 1):
        c = ws.cell(row=1, column=j, value=label)
        ws.column_dimensions[c.column_letter].width = width
    for i, r in enumerate(rows, 2):
        for j, (key, _, _) in enumerate(cols, 1):
            v = r.get(key)
            if isinstance(v, list) and v and not all(isinstance(x, str) and people.SH_ID.fullmatch(x.strip()) for x in v):
                v = "\n".join(render_forms.flat(x) or "" for x in v)   # 文の並び（決めること・関心事など）は 1 行に 1 つ
            else:
                v = render_forms.flat(v)   # 人の ID の並びは呼び名（「・」でつなぐ）
            ws.cell(row=i, column=j, value=v).alignment = Alignment(wrap_text=True, vertical="top")
    d = d or {}
    lay = DL.merged_layout(d.get("layout"), ws.title)
    last = max(ws.max_row, 2)
    ST.excel_table(ws, 1, 1, ws.max_row, len(cols), id_col=1)
    ws.auto_filter.ref = f"A1:{ws.cell(row=1, column=len(cols)).column_letter}{last}"   # 見出しで絞り込む
    DL.fit_rows(ws, 1, last, None, lay)
    warns = DL.apply_col_widths(ws, lay, (1, 1))
    DL.print_setup(ws, (1, 1), ST.excel_page(lay), freeze="B2")
    warns += render_forms.apply_lists(wb, ws, d.get("lists"), (1, 1), 2, last, {"lists": lists or {}})
    meta = (st or {}).get("meta") if isinstance(st, dict) else None
    if isinstance(meta, dict) and str(meta.get("names") or "").strip() == "fictional":   # 架空の印は作った一覧にも出す（独立レビュー G6）
        ws.cell(row=last + 2, column=1, value=FICTIONAL_NOTE)
        ws.oddHeader.center.text = FICTIONAL_NOTE
    if render_forms.REVISIONS is not None:   # 改版履歴のシート（全部の Excel の成果物に）
        render_forms.revision_sheet(wb, render_forms.REVISIONS)
    render_forms.finish_book(wb, lay)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(out)
    render_forms.fix_zip(out, render_forms.stamp(today))
    return warns
