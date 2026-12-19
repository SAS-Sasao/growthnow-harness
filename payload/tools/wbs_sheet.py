#!/usr/bin/env python3
"""wbs_sheet — WBS の Excel（DOC-P02。自前の様式）。原本は plan.yaml の wbs（形は schemas.md の「詳細な WBS」）。

PJ 計画書の WBS は大日程（schedule の上の段）だけを持ち、作業の細かい分解と予実はこの Excel で持つ（2026-12-20 オーナー指摘）。

シート:
- フェーズごとのシート（L1 = schedule の一番上の段。どのシートも L1 の列を全部の行に書く）
  列: No.・段・L1 フェーズ・領域（アプリ・インフラ・共通）・L2 作業範囲・L3 タスク・L4 成果物・L5 作業・担当・状況（プルダウン）・
      予定の開始・予定の終了・実績の開始・実績の終了・遅延（日）。右に日単位の線表（月・週・日の見出し）
  - 段の見せ方: L1〜L4（と領域）は、上の行と同じ値なら字を白にして隠す（条件付き書式。値は全部の行に入れるので、絞り込み・並べ替えに耐える。
    上の行が絞り込みで隠れているときは隠さない）。L5 は毎行出す
  - L1〜L4 の行は下の L5 の行のまとめを数式で持つ（予定・実績の開始 = 最小、終了 = 最大、状況 = まとめ、遅延 = 最大）
  - L5 に分けない成果物は、L5 の列が「一括」の 1 行（その行で予実を持つ）
  - 遅延: 遅れなしは空白。終わった作業は 実績の終了 − 予定の終了、終わっていない作業は今日が予定の終了を過ぎたら 今日 − 予定の終了。
    暦日か営業日かは「休日」のシートで切り替える（既定は暦日）
  - 線表: 1 行の上の段 = 予定、下の段 = 実績（条件付き書式で日付から描く。日付を直せば伸び縮みする）。
    予定の終了を過ぎた実績は赤、終わっていないのに予定の終了を過ぎた日は上の段を橙。土日と休日は薄い網、今日の列は薄い橙
- 集計: フェーズ別・状況別・領域別・担当別の件数と完了の割合、担当別の遅れ、レビューと指摘の修正の件数、予定と実績の累計（週ごと）。
  数式で各フェーズのシートを数える（L5 の行 = 段が 5）。グラフ付き
- 休日: 遅延の数え方（暦日・営業日）と休日の一覧

使い方:
  render.py が目録の xlsx: wbs の文書（DOC-P02）を作るときに build() を呼ぶ
  uv run python tools/wbs_sheet.py --sample out.xlsx     # 見本（templates/sheets/sample-wbs.yaml）から作る
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import doc_layout as DL  # noqa: E402
import doc_style as ST  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
SAMPLE = HERE / "templates/sheets/sample-wbs.yaml"

DEFAULT_STEPS = ["作成", "内部レビュー", "内部指摘の修正", "客先レビュー", "客先指摘の修正"]
DEFAULT_SPLIT = {"作成": 5, "内部レビュー": 1, "内部指摘の修正": 1, "客先レビュー": 2, "客先指摘の修正": 1}
ONE_ROW = "一括"          # L5 に分けない成果物の行の L5
STATUSES = ["未着手", "作業中", "レビュー中", "完了", "保留"]
AREAS = ["アプリ", "インフラ", "共通"]
DELAY_MODES = ["暦日", "営業日"]
DEFAULT_LISTS = {
    "wbs_status": {"label": "WBS の状態", "values": STATUSES},
    "wbs_area": {"label": "WBS の領域", "values": AREAS},
    "delay_count": {"label": "遅延の数え方", "values": DELAY_MODES},
}
RESERVED = {"集計", "休日", "出典と生成", DL.LIST_SHEET}

# 列（1 から）。左の表の列と、線表の最初の列
COLS = [("no", "No.", 5), ("level", "段", 4.5), ("L1", "L1 フェーズ", 10), ("area", "領域", 7), ("L2", "L2 作業範囲", 10),
        ("L3", "L3 タスク", 16), ("L4", "L4 成果物", 16), ("L5", "L5 作業", 12), ("by", "担当", 12), ("status", "状況", 9),
        ("ps", "予定の開始", 11.5), ("pe", "予定の終了", 11.5), ("as", "実績の開始", 11.5), ("ae", "実績の終了", 11.5),
        ("delay", "遅延（日）", 6.5)]
C = {k: i for i, (k, _, _) in enumerate(COLS, 1)}
TEXT_KEYS = ("L1", "area", "L2", "L3", "L4", "L5", "by")
PATH_KEYS = ("L1", "area", "L2", "L3", "L4")     # 上の行と同じなら隠す列（左から順に、そこまでの値がすべて同じとき）
G0 = len(COLS) + 1                                # 線表の最初の列
HEAD = 3                                          # 左の表の見見出しの行（線表の日の行）
FIRST = HEAD + 1
SPARE = 200                                       # 数式・入力規則・条件付き書式を、最終行のあとこの行数まで付ける（行を足しても効く）
DAY_W = 3.4                                       # 日の列の幅（2 桁の日が 10pt で入る幅。2.9 では 22〜30 日が「#」になった）
MAX_TEXT_W = 36                                   # 左の表の文の列の幅の上限（超えたら折り返す）
DATE_FMT = "yyyy/m/d"
NAME_HOLIDAYS = "休日一覧"
NAME_MODE = "遅延の数え方"


# ---------------------------------------------------------------- 原本 → 行
def to_date(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    m = re.match(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$", str(v or ""))
    if not m:
        return None
    try:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def phases_of(plan: dict) -> list[tuple[str, str, dt.date | None, dt.date | None]]:
    """schedule の一番上の段（wbs が "1" "2" のような 1 段）: [(番号, 名前, 開始, 終了)]。"""
    out = []
    for r in (plan.get("schedule") or []) if isinstance(plan, dict) else []:
        if isinstance(r, dict) and re.fullmatch(r"\d+", _s(r.get("wbs"))):
            out.append((_s(r["wbs"]), _s(r.get("label") or r.get("task")), to_date(r.get("start")), to_date(r.get("end"))))
    return out


def resolve_phase(v, phases) -> tuple[str, bool]:
    """phase の値（schedule の番号か名前）→ (フェーズの名前, schedule にあったか)。"""
    key = _s(v)
    for no, name, _, _ in phases:
        if key == no or key == name:
            return name, True
    return key, False


def allocate(start: dt.date | None, end: dt.date | None, weights: list[float]) -> list[tuple[dt.date | None, dt.date | None]]:
    """start〜end（両端を含む）を weights の比で前から順に割り振る。どの作業も 1 日以上（日数が足りなければ重ねる）。"""
    if not start or not end or end < start or not weights:
        return [(None, None)] * len(weights)
    days = (end - start).days + 1
    total = sum(weights) or 1
    out, acc = [], 0.0
    for w in weights:
        a = round(days * acc / total)
        acc += w
        b = round(days * acc / total) - 1
        a = min(a, days - 1)
        b = min(max(b, a), days - 1)
        out.append((start + dt.timedelta(days=a), start + dt.timedelta(days=b)))
    return out


def step_role(step: str) -> str:
    """作業の名前 → 担当の役（客先のレビュー = approver・レビュー = reviewer・それ以外 = by）。"""
    if "レビュー" in step:
        return "approver" if "客先" in step else "reviewer"
    return "by"


def leaf_status(x: dict) -> str:
    """状況: 書いてあればそれ。無ければ実績から（実績の終了 → 完了・実績の開始 → 作業中・どちらも無い → 未着手）。"""
    if _s(x.get("status")):
        return _s(x["status"])
    if to_date(x.get("actual_end")):
        return "完了"
    if to_date(x.get("actual_start")):
        return "作業中"
    return "未着手"


def expand(item: dict, wbs: dict) -> list[dict]:
    """成果物（L4）1 つ → L5 の作業の並び。steps が無ければ既定の 5 つ、[] なら「一括」の 1 行。"""
    defaults = {"by": item.get("by"), "reviewer": item.get("reviewer", wbs.get("reviewer")),
                "approver": item.get("approver", wbs.get("approver"))}
    steps = item.get("steps", None)
    if isinstance(steps, list) and not steps:
        return [{"step": ONE_ROW, "by": item.get("by"), "start": to_date(item.get("start")), "end": to_date(item.get("end")),
                 "actual_start": to_date(item.get("actual_start")), "actual_end": to_date(item.get("actual_end")),
                 "status": leaf_status(item), "explicit": True}]
    if not isinstance(steps, list):
        steps = list(wbs.get("steps") or DEFAULT_STEPS)
    split = {**DEFAULT_SPLIT, **(wbs.get("split") or {})}
    rows = []
    for s in steps:
        x = dict(s) if isinstance(s, dict) else {"step": s}
        x["step"] = _s(x.get("step"))
        rows.append(x)
    base = re.compile(r"[（(].*$")   # 「客先レビュー（2 回目）」は「客先レビュー」の比で割り振る
    weights = [float(split.get(x["step"], split.get(base.sub("", x["step"]), 1)) or 1) for x in rows]
    slots = allocate(to_date(item.get("start")), to_date(item.get("end")), weights)
    out = []
    for x, (a, b) in zip(rows, slots):
        by = x.get("by") if "by" in x else defaults[step_role(x["step"])]
        out.append({"step": x["step"], "by": by,
                    "start": to_date(x.get("start")) or a, "end": to_date(x.get("end")) or b,
                    "actual_start": to_date(x.get("actual_start")), "actual_end": to_date(x.get("actual_end")),
                    "status": leaf_status(x), "explicit": bool(x.get("start") or x.get("end"))})
    return out


def model(plan: dict, doc_names: dict | None = None, who=None, say=None) -> dict:
    """plan → {"sheets": [{"name", "phase", "start", "end", "rows"}], "first", "last", "holidays", "mode", "owners"}。
    rows の 1 行: {level, L1, area, L2, L3, L4, L5, by, status, ps, pe, as, ae}（L1〜L4 の行の数値は Excel の数式で出す）。"""
    doc_names = doc_names or {}
    who = who or (lambda v: "・".join(map(str, v)) if isinstance(v, list) else _s(v))
    say = say or (lambda v: _s(v))
    wbs = plan.get("wbs") if isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) else {}
    phases = phases_of(plan)
    items = [x for x in wbs.get("items") or [] if isinstance(x, dict)]
    groups: dict[str, dict] = {}
    order = {name: i for i, (_, name, _, _) in enumerate(phases)}
    for it in items:
        name, _ = resolve_phase(it.get("phase"), phases)
        name = name or "フェーズ未設定"
        g = groups.setdefault(name, {"name": name, "tree": {}})
        # 領域 → L2 → L3 → [items]（最初に出た順）
        g["tree"].setdefault(_s(it.get("area")), {}).setdefault(say(it.get("scope")) or "", {}) \
            .setdefault(say(it.get("task")) or "", []).append(it)
    sheets, owners, dates = [], [], []
    for name in sorted(groups, key=lambda n: (order.get(n, len(order)), list(groups).index(n))):
        rows = [{"level": 1, "L1": name}]
        for area, l2s in groups[name]["tree"].items():
            for l2, l3s in l2s.items():
                rows.append({"level": 2, "L1": name, "area": area, "L2": l2})
                for l3, its in l3s.items():
                    rows.append({"level": 3, "L1": name, "area": area, "L2": l2, "L3": l3})
                    for it in its:
                        d = _s(it.get("deliverable"))
                        l4 = doc_names.get(d, say(d)) or "—"
                        path = {"L1": name, "area": area, "L2": l2, "L3": l3, "L4": l4}
                        leaves = expand(it, wbs)
                        if not (len(leaves) == 1 and leaves[0]["step"] == ONE_ROW):
                            rows.append({"level": 4, **path, "by": who(it.get("by"))})
                        for lf in leaves:
                            by = who(lf["by"])
                            if by and by not in owners:
                                owners.append(by)
                            rows.append({"level": 5, **path, "L5": lf["step"], "by": by, "status": lf["status"],
                                         "ps": lf["start"], "pe": lf["end"], "as": lf["actual_start"], "ae": lf["actual_end"]})
                            dates += [x for x in (lf["start"], lf["end"], lf["actual_start"], lf["actual_end"]) if x]
        ph = next((p for p in phases if p[1] == name), None)
        sheets.append({"name": name, "phase": ph[0] if ph else "", "start": ph[2] if ph else None, "end": ph[3] if ph else None,
                       "rows": rows})
    lo, hi = to_date(wbs.get("from")), to_date(wbs.get("to"))
    first = lo or (min(dates) if dates else None)
    last = hi or (max(dates) if dates else None)
    if first and last:
        first = first.replace(day=1)
        nxt = (last.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = nxt - dt.timedelta(days=1)
    hol = []
    for h in wbs.get("holidays") or []:
        d = to_date(h.get("date") if isinstance(h, dict) else h)
        if d:
            hol.append((d, _s(h.get("name")) if isinstance(h, dict) else ""))
    mode = _s(wbs.get("delay_days")) or "暦日"
    return {"sheets": sheets, "first": first, "last": last, "holidays": sorted(hol), "mode": mode if mode in DELAY_MODES else "暦日",
            "owners": owners, "areas": [a for a in AREAS if any(r.get("area") == a for s in sheets for r in s["rows"])]}


# ---------------------------------------------------------------- 検査（spec_check の W から呼ぶ）
def check(plan: dict, statuses: list[str] | None = None) -> list[tuple[str, str, str]]:
    """[(error|warn, コード, 中身)]。W1 = 作れない・逆の日付（エラー）/ W2 = 抜け・食い違い（警告）。"""
    out: list[tuple[str, str, str]] = []
    wbs = plan.get("wbs") if isinstance(plan, dict) else None
    if wbs is None:
        return out
    if not isinstance(wbs, dict):
        return [("error", "W1", "wbs の形が違う（steps・items などを持つ辞書にする）")]
    statuses = statuses or STATUSES
    phases = phases_of(plan)
    sched = [r for r in plan.get("schedule") or [] if isinstance(r, dict)]
    if _s(wbs.get("delay_days")) and _s(wbs.get("delay_days")) not in DELAY_MODES:
        out.append(("warn", "W2", f"wbs の delay_days「{wbs.get('delay_days')}」は 暦日・営業日 のどちらでもない（暦日で数える）"))
    used: set[str] = set()
    for i, it in enumerate(wbs.get("items") or [], 1):
        if not isinstance(it, dict):
            out.append(("error", "W1", f"wbs の {i} 行目が辞書でない"))
            continue
        name = _s(it.get("task")) or f"{i} 行目"
        where = f"WBS「{name}」"
        if not _s(it.get("phase")):
            out.append(("error", "W1", f"{where} に L1 のフェーズ（phase）が無い"))
        else:
            ph, known = resolve_phase(it.get("phase"), phases)
            if phases and not known:
                out.append(("error", "W1", f"{where} のフェーズ「{it.get('phase')}」が schedule の一番上の段に無い"))
            if known:
                used.add(next(p[0] for p in phases if p[1] == ph))
        if not _s(it.get("task")):
            out.append(("error", "W1", f"wbs の {i} 行目に L3 のタスク（task）が無い"))
        if not _s(it.get("area")):
            out.append(("warn", "W2", f"{where} に領域（area: アプリ・インフラ・共通）が無い"))
        if not _s(it.get("scope")):
            out.append(("warn", "W2", f"{where} に L2 の作業範囲（scope。機能の単位。要件定義なら「共通」が多い）が無い"))
        if not _s(it.get("deliverable")):
            out.append(("warn", "W2", f"{where} に L4 の成果物（deliverable）が無い（成果物の無い作業は、議事録などの記録を書く）"))
        s, e = to_date(it.get("start")), to_date(it.get("end"))
        if s and e and s > e:
            out.append(("error", "W1", f"{where} の予定の開始 {s} が終了 {e} より後"))
        steps = it.get("steps")
        if steps is not None and not isinstance(steps, list):
            out.append(("error", "W1", f"{where} の steps が並び（[...]）でない"))
            continue
        for lf in expand(it, wbs):
            w = f"{where} の「{lf['step']}」"
            if lf["start"] and lf["end"] and lf["start"] > lf["end"]:
                out.append(("error", "W1", f"{w} の予定の開始 {lf['start']} が終了 {lf['end']} より後"))
            if lf["actual_start"] and lf["actual_end"] and lf["actual_start"] > lf["actual_end"]:
                out.append(("error", "W1", f"{w} の実績の開始 {lf['actual_start']} が終了 {lf['actual_end']} より後"))
            if lf["actual_end"] and not lf["actual_start"]:
                out.append(("warn", "W2", f"{w} に実績の終了があるのに開始が無い"))
            if not lf["start"] or not lf["end"]:
                out.append(("warn", "W2", f"{w} の予定の開始・終了が無い（{name} の start・end か、作業ごとの日付を書く）"))
            if not _s(lf["by"]) and not (isinstance(lf["by"], list) and lf["by"]):
                role = {"reviewer": "reviewer（内部レビューの担当）", "approver": "approver（客先レビューの担当）"}.get(step_role(lf["step"]), "by")
                out.append(("warn", "W2", f"{w} の担当が空（{role} を書く。wbs に既定を書いてもよい）"))
            st = lf["status"]
            if st not in statuses:
                out.append(("warn", "W2", f"{w} の状況「{st}」が一覧（{'・'.join(statuses)}）に無い"))
            elif st == "完了" and not lf["actual_end"]:
                out.append(("warn", "W2", f"{w} は完了だが、実績の終了が無い"))
            elif lf["actual_end"] and st not in ("完了",):
                out.append(("warn", "W2", f"{w} に実績の終了があるのに、状況が「{st}」（完了にするか、実績の終了を消す）"))
        ph = next((p for p in phases if resolve_phase(it.get("phase"), phases)[0] == p[1]), None)
        if ph and ph[2] and ph[3] and s and e and (s < ph[2] or e > ph[3]):
            out.append(("warn", "W2", f"{where} の予定（{s}〜{e}）がフェーズ「{ph[1]}」の期間（{ph[2]}〜{ph[3]}）の外にはみ出す"))
    for no in sorted(used):
        kids = [r for r in sched if _s(r.get("wbs")).startswith(no + ".")]
        if kids:
            out.append(("warn", "W2", f"フェーズ {no} の作業が schedule（{len(kids)} 行）と wbs の両方にある。"
                                      "schedule は大日程（一番上の段）だけにし、細かい作業は wbs に寄せる（二重に持たない）"))
    return out


# ---------------------------------------------------------------- Excel
def _font(**kw):
    from openpyxl.styles import Font
    return Font(name=ST.font(), sz=kw.pop("sz", ST.pt("table", "excel")), **kw)


def _argb(name: str) -> str:
    return "FF" + ST.color(name).lstrip("#").upper()


def _mix(a: str, b: str, t: float) -> str:
    return "FF" + ST.mix(ST.color(a), ST.color(b), t).lstrip("#").upper()


def sheet_title(name: str, taken: set[str]) -> str:
    t = re.sub(r"[\[\]:*?/\\]", "・", name).strip("'") or "フェーズ"
    t = t[:31]
    base, n = t, 2
    while t in taken or t in RESERVED:
        sfx = f"（{n}）"
        t = base[:31 - len(sfx)] + sfx
        n += 1
    taken.add(t)
    return t


def quote(ws_title: str) -> str:
    return "'" + ws_title.replace("'", "''") + "'"


def days_of(m: dict) -> list[dt.date]:
    if not m["first"] or not m["last"]:
        return []
    n = (m["last"] - m["first"]).days + 1
    return [m["first"] + dt.timedelta(days=i) for i in range(n)]


def blocks(rows: list[dict]) -> list[int]:
    """各行のまとめの範囲の最後の行の番号（0 から）。L1〜L4 の行: 次の同じか上の段の行の手前まで。L5: 自分。"""
    ends = []
    for i, r in enumerate(rows):
        j = i
        if r["level"] < 5:
            while j + 1 < len(rows) and rows[j + 1]["level"] > r["level"]:
                j += 1
        ends.append(j)
    return ends


def L(key: str) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(C[key])


def leaf_delay(r: int) -> str:
    pe, ae = f"{L('pe')}{r}", f"{L('ae')}{r}"
    late_done = f'IF({NAME_MODE}="営業日",NETWORKDAYS({pe}+1,{ae},{NAME_HOLIDAYS}),{ae}-{pe})'
    late_open = f'IF({NAME_MODE}="営業日",NETWORKDAYS({pe}+1,TODAY(),{NAME_HOLIDAYS}),TODAY()-{pe})'
    return (f'=IF(NOT(ISNUMBER({pe})),"",IF(ISNUMBER({ae}),IF({ae}>{pe},{late_done},""),'
            f'IF(TODAY()>{pe},{late_open},"")))')


def summary_status(a: int, b: int) -> str:
    rng = f"{L('status')}{a}:{L('status')}{b}"
    n = f"ROWS({rng})"
    cnt = lambda v: f'COUNTIF({rng},"{v}")'   # noqa: E731
    return (f'=IF({cnt("完了")}={n},"完了",IF({cnt("未着手")}+COUNTBLANK({rng})={n},"未着手",'
            f'IF(AND({cnt("保留")}>0,{cnt("作業中")}+{cnt("レビュー中")}=0),"保留",'
            f'IF(AND({cnt("レビュー中")}>0,{cnt("作業中")}=0,{cnt("未着手")}+COUNTBLANK({rng})=0),"レビュー中","作業中"))))')


def phase_sheet(wb, ws, sh: dict, m: dict, lists: dict, widths: dict[str, float], lay: dict) -> list[str]:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment, PatternFill
    from openpyxl.styles.differential import DifferentialStyle
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    warns = []
    rows = sh["rows"]
    days = days_of(m)
    last = FIRST + len(rows) - 1
    spare = last + SPARE
    # ---- 見出し（左）
    t = ws.cell(row=1, column=1, value=f"{sh['name']} の WBS")
    ST.excel_title(t)
    note = ("L1〜L4 の行は、下の L5 の作業のまとめ（開始は最小・終了は最大・状況はまとめ・遅延は最大）。"
            "線表の上の段は予定、下の段は実績。赤は予定の終了を過ぎた実績、橙は終わっていないのに予定の終了を過ぎた日。")
    width_left = sum(widths.get(k, w) for k, _, w in COLS)
    nc = ws.cell(row=2, column=1, value=DL.hard_wrap(note, width_left * 0.9))
    ST.excel_note(nc)
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(COLS))
    ws.merge_cells(start_row=2, end_row=2, start_column=1, end_column=len(COLS))
    ws.row_dimensions[1].height = DL.row_height_pt(1, ST.pt("h3", "word"))
    ws.row_dimensions[2].height = DL.row_height_pt(DL.lines_needed(nc.value, width_left), ST.pt("note", "excel"))
    for j, (k, label, w) in enumerate(COLS, 1):
        ws.cell(row=HEAD, column=j, value=label)
        ws.column_dimensions[get_column_letter(j)].width = widths.get(k, w)
    # ---- 行
    ends = blocks(rows)
    for i, row in enumerate(rows):
        r = FIRST + i
        ws.cell(row=r, column=C["no"], value=i + 1)
        ws.cell(row=r, column=C["level"], value=row["level"])
        for k in TEXT_KEYS:
            v = row.get(k)
            if v not in (None, ""):
                ws.cell(row=r, column=C[k], value=v)
        if row["level"] == 5:
            ws.cell(row=r, column=C["status"], value=row.get("status") or "未着手")
            for k in ("ps", "pe", "as", "ae"):
                if row.get(k):
                    ws.cell(row=r, column=C[k], value=row[k])
            ws.cell(row=r, column=C["delay"], value=leaf_delay(r))
        else:
            a, b = r + 1, FIRST + ends[i]
            if b < a:   # 子の無いまとめの行（原本の形からは起きない）
                continue
            rng = lambda k, a=a, b=b: f"{L(k)}{a}:{L(k)}{b}"   # noqa: E731
            ws.cell(row=r, column=C["status"], value=summary_status(a, b))
            ws.cell(row=r, column=C["ps"], value=f'=IF(COUNT({rng("ps")})=0,"",MIN({rng("ps")}))')
            ws.cell(row=r, column=C["pe"], value=f'=IF(COUNT({rng("pe")})=0,"",MAX({rng("pe")}))')
            ws.cell(row=r, column=C["as"], value=f'=IF(COUNT({rng("as")})=0,"",MIN({rng("as")}))')
            ws.cell(row=r, column=C["ae"], value=f'=IF(AND({L("status")}{r}="完了",COUNT({rng("ae")})>0),MAX({rng("ae")}),"")')
            ws.cell(row=r, column=C["delay"], value=f'=IF(MAX({rng("delay")})>0,MAX({rng("delay")}),"")')
    ST.excel_table(ws, HEAD, 1, last, len(COLS), id_col=None)
    for i, row in enumerate(rows):
        r = FIRST + i
        for k in ("ps", "pe", "as", "ae"):
            ws.cell(row=r, column=C[k]).number_format = DATE_FMT
        ws.cell(row=r, column=C["delay"]).number_format = "0;-0;;@"
        for k in ("no", "level", "ps", "pe", "as", "ae", "delay", "status"):   # 数と日付と数式の列は折り返さない（1 行）
            ws.cell(row=r, column=C[k]).alignment = Alignment(horizontal="left" if k == "status" else "right", vertical="top",
                                                              wrap_text=False)
        if row["level"] < 5:   # まとめの行は太字。L1 の行は薄い藍の網
            for j in range(1, len(COLS) + 1):
                c = ws.cell(row=r, column=j)
                c.font = _font(bold=True, color=ST.color("ink"))
                if row["level"] == 1:
                    c.fill = PatternFill("solid", fgColor=ST.color("indigo_light"))
    DL.fit_rows(ws, FIRST, last, [C[k] for k in TEXT_KEYS], lay)
    for r in range(FIRST, last + 1):   # 線表の上下 2 段が見える高さ
        ws.row_dimensions[r].height = max(ws.row_dimensions[r].height or 0, 18)
    # ---- 段の見せ方: 上の行と同じ値（そこまでの段がすべて同じ・上の行が見えている）なら字を白に
    white = DifferentialStyle(font=_dxf_font(_argb("white")))
    for n, k in enumerate(PATH_KEYS):
        col = L(k)
        same = ",".join(f"${L(p)}{FIRST}=${L(p)}{FIRST - 1}" for p in PATH_KEYS[:n + 1])
        f = f'AND(${col}{FIRST}<>"",{same},SUBTOTAL(103,${L("L1")}{FIRST - 1})=1)'
        ws.conditional_formatting.add(f"{col}{FIRST}:{col}{spare}", Rule(type="expression", formula=[f], dxf=white))
    # 状況と実績の食い違い（L5 の行だけ）・日付の前後が逆
    warnfill = DifferentialStyle(fill=PatternFill(bgColor=_mix("warn", "white", 0.8)), font=_dxf_font(_argb("ng"), bold=True))
    st, ae, as_ = f"${L('status')}{FIRST}", f"${L('ae')}{FIRST}", f"${L('as')}{FIRST}"
    lv = f"${L('level')}{FIRST}"
    ws.conditional_formatting.add(f"{L('status')}{FIRST}:{L('status')}{spare}", Rule(
        type="expression", formula=[f'AND({lv}=5,OR(AND(ISNUMBER({ae}),{st}<>"完了"),AND({st}="完了",NOT(ISNUMBER({ae})))))'], dxf=warnfill))
    ps, pe = f"${L('ps')}{FIRST}", f"${L('pe')}{FIRST}"
    ws.conditional_formatting.add(f"{L('ps')}{FIRST}:{L('pe')}{spare}", Rule(
        type="expression", formula=[f"AND(ISNUMBER({ps}),ISNUMBER({pe}),{ps}>{pe})"], dxf=warnfill))
    ws.conditional_formatting.add(f"{L('as')}{FIRST}:{L('ae')}{spare}", Rule(
        type="expression", formula=[f"AND(ISNUMBER({as_}),ISNUMBER({ae}),{as_}>{ae})"], dxf=warnfill))
    # ---- 入力規則: 状況・領域のプルダウン、日付
    for key, name in (("status", "wbs_status"), ("area", "wbs_area")):
        w = DL.add_dropdown(wb, ws, C[key], FIRST, spare, name, lists)
        if w:
            warns.append(w)
    dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                        errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。")
    dv.add(f"{L('ps')}{FIRST}:{L('ae')}{spare}")
    ws.add_data_validation(dv)
    # ---- 線表
    if days:
        gantt(ws, days, last, spare, sh)
    # ---- 印刷・画面
    ws.auto_filter.ref = f"A{HEAD}:{L('delay')}{last}"
    ws.freeze_panes = ws.cell(row=FIRST, column=G0).coordinate
    if days and sh.get("start") and days[0] <= sh["start"] <= days[-1]:   # 開いたとき、線表をフェーズの始めの週から見せる
        mon = sh["start"] - dt.timedelta(days=sh["start"].weekday())
        col = G0 + max(0, (mon - days[0]).days)
        ws.sheet_view.pane.topLeftCell = f"{get_column_letter(col)}{FIRST}"
    DL.print_setup(ws, (1, HEAD), ST.excel_page({**lay, "paper": "A3", "orientation": "landscape"}))
    ws.print_title_cols = f"A:{L('delay')}"
    ws.sheet_view.zoomScale = 90
    return warns


def _dxf_font(argb: str, bold: bool = False):
    from openpyxl.styles import Font
    return Font(color=argb, bold=bold or None)


def _grad(top: str, bottom: str):
    """上の段と下の段の 2 色（境目をはっきりさせたグラデーション）。条件付き書式の塗り。"""
    from openpyxl.styles import GradientFill
    from openpyxl.styles.colors import Color
    from openpyxl.styles.fills import Stop
    return GradientFill(degree=90, stop=(Stop(Color(rgb=top), 0), Stop(Color(rgb=top), 0.499),
                                         Stop(Color(rgb=bottom), 0.501), Stop(Color(rgb=bottom), 1)))


def gantt(ws, days: list[dt.date], last: int, spare: int, sh: dict) -> None:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment, PatternFill
    from openpyxl.styles.differential import DifferentialStyle
    from openpyxl.utils import get_column_letter
    lastc = G0 + len(days) - 1
    head_fill = PatternFill("solid", fgColor=ST.color("indigo_light"))
    # 月（1 行目）・週（2 行目。月曜の日付）・日（3 行目。日付の値を持ち、線表の式が読む）
    runs: dict[str, list] = {"m": [], "w": []}
    for i, d in enumerate(days):
        col = G0 + i
        if i == 0 or d.day == 1:
            runs["m"].append([col, col, f"{d.year}年{d.month}月"])
        else:
            runs["m"][-1][1] = col
        if i == 0 or d.weekday() == 0:
            runs["w"].append([col, col, f"{d.month}/{d.day}"])
        else:
            runs["w"][-1][1] = col
        c = ws.cell(row=HEAD, column=col, value=d)
        c.number_format = "d"
        c.font = _font()
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = DAY_W
    for row, key in ((1, "m"), (2, "w")):
        for a, b, label in runs[key]:
            if key == "w" and b - a < 2:   # 3 日未満の端の週は札を出さない（狭くて入らない）
                label = None
            c = ws.cell(row=row, column=a, value=label)
            c.font = _font(bold=(key == "m"), color=ST.color("ink"))
            c.alignment = Alignment(horizontal="left", vertical="center")
            if key == "m":
                c.fill = head_fill
            if b > a:
                ws.merge_cells(start_row=row, end_row=row, start_column=a, end_column=b)
    rng = f"{get_column_letter(G0)}{HEAD}:{get_column_letter(lastc)}{spare}"
    body = f"{get_column_letter(G0)}{FIRST}:{get_column_letter(lastc)}{spare}"
    day = f"{get_column_letter(G0)}${HEAD}"
    ps, pe, as_, ae = (f"${L(k)}{FIRST}" for k in ("ps", "pe", "as", "ae"))
    plan = f"AND(ISNUMBER({ps}),ISNUMBER({pe}),{day}>={ps},{day}<={pe})"
    act = f"AND(ISNUMBER({as_}),{day}>={as_},{day}<=IF(ISNUMBER({ae}),{ae},TODAY()))"
    late = f"AND({act},ISNUMBER({pe}),{day}>{pe})"
    over = f"AND(ISNUMBER({pe}),NOT(ISNUMBER({ae})),{day}>{pe},{day}<=TODAY())"
    W, P, A, NG, WR = _argb("white"), _argb("rule"), _argb("indigo"), _argb("ng"), _argb("warn")
    for f, fill in ((f"AND({over},{late})", _grad(WR, NG)), (f"AND({plan},{act})", _grad(P, A)), (late, _grad(W, NG)),
                    (over, _grad(WR, W)), (plan, _grad(P, W)), (act, _grad(W, A))):
        ws.conditional_formatting.add(body, Rule(type="expression", formula=[f], stopIfTrue=True, dxf=DifferentialStyle(fill=fill)))
    today = DifferentialStyle(fill=PatternFill(bgColor=_mix("warn", "white", 0.75)))
    ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"{day}=TODAY()"], stopIfTrue=True, dxf=today))
    off = DifferentialStyle(fill=PatternFill(bgColor=_mix("rule", "white", 0.6)))
    ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"OR(WEEKDAY({day},2)>5,COUNTIF({NAME_HOLIDAYS},{day})>0)"],
                                            dxf=off))


def holiday_sheet(wb, m: dict, lists: dict) -> list[str]:
    from openpyxl.styles import Alignment
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet("休日")
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 60
    ST.excel_title(ws.cell(row=1, column=1, value="休日と遅延の数え方"))
    ws.merge_cells("A1:B1")
    lead = ("遅延の日数の数え方を選ぶ。暦日（既定）は土日と休日も 1 日と数える。営業日は土日と下の表の休日を除いて数える。"
            "線表では土日と下の表の休日に薄い網を掛ける。")
    c = ws.cell(row=2, column=1, value=DL.hard_wrap(lead, 70))
    ST.excel_note(c)
    ws.merge_cells("A2:B2")
    ws.row_dimensions[2].height = DL.row_height_pt(DL.lines_needed(c.value, 76), ST.pt("note", "excel"))
    ws.cell(row=4, column=1, value="遅延の数え方")
    ws.cell(row=4, column=2, value=m["mode"])
    ST.excel_table(ws, 4, 1, 4, 2, label_col=False)
    ST.excel_header(ws.cell(row=4, column=1))
    ST.excel_body(ws.cell(row=4, column=2))
    ws.cell(row=6, column=1, value="日付")
    ws.cell(row=6, column=2, value="名前")
    for i, (d, name) in enumerate(m["holidays"], 7):
        ws.cell(row=i, column=1, value=d).number_format = DATE_FMT
        ws.cell(row=i, column=2, value=name or None)
    last = 6 + max(len(m["holidays"]), 1)
    ST.excel_table(ws, 6, 1, last, 2)
    for r in range(7, last + 1):
        ws.cell(row=r, column=1).number_format = DATE_FMT
        ws.cell(row=r, column=1).alignment = Alignment(horizontal="right", vertical="top")
    if not m["holidays"]:
        ws.cell(row=7, column=2, value="（休日を入れていない。営業日で数えるときは、祝日と会社の休みをここに入れる）")
        ST.excel_note(ws.cell(row=7, column=2))
    wb.defined_names[NAME_MODE] = DefinedName(NAME_MODE, attr_text="'休日'!$B$4")
    wb.defined_names[NAME_HOLIDAYS] = DefinedName(NAME_HOLIDAYS, attr_text=f"'休日'!$A$7:$A${7 + max(len(m['holidays']), 1) + SPARE}")
    warns = []
    w = DL.add_dropdown(wb, ws, 2, 4, 4, "delay_count", lists)
    if w:
        warns.append(w)
    DL.fit_rows(ws, 4, last, [1, 2])
    DL.print_setup(ws, None, {"orientation": "portrait"})
    return warns


def summary_sheet(wb, titles: list[tuple[str, str]], ends: dict[str, int], m: dict) -> None:
    """集計: titles = [(フェーズの名前, シート名)]。ends = シート名 → 数える最後の行。"""
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    widths = [28, 10, 10, 10, 10, 10, 10, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w

    def ref(t: str, key: str) -> str:
        return f"{quote(t)}!${L(key)}${FIRST}:${L(key)}${ends[t]}"

    def leaf(t: str, *conds: tuple[str, str]) -> str:
        parts = [f"{ref(t, 'level')},5"] + [f"{ref(t, k)},{v}" for k, v in conds]
        return f"COUNTIFS({','.join(parts)})"

    def total(*conds) -> str:
        return "=" + "+".join(leaf(t, *conds) for _, t in titles) if titles else "=0"

    r = 1
    ST.excel_title(ws.cell(row=r, column=1, value="WBS の集計"))
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=8)
    lead = ("各フェーズのシートの作業（L5 の行）を数えた。シートの状況・日付を直すと、この表とグラフも変わる。"
            "遅延は「休日」のシートで選んだ数え方（暦日か営業日）で数える。担当の並びは作った時の担当で、担当を足したら行を足す。")
    note(ws, r + 1, lead, 8)
    r = 4

    def section(r: int, title: str, text: str, heads: list[str]) -> int:
        ST.excel_title(ws.cell(row=r, column=1, value=title))
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=8)   # 題は 1 列に押し込めず、表の幅で 1 行に
        note(ws, r + 1, text, 8)
        for j, h in enumerate(heads, 1):
            ws.cell(row=r + 2, column=j, value=h)
        return r + 2

    # 1. フェーズ別・状況別
    h = section(r, "フェーズ別・状況別の件数", "フェーズごとに、作業の状況の件数と完了の割合を数えた。一番下の行が全体。",
                ["フェーズ"] + STATUSES + ["計", "完了の割合"])
    ws.column_dimensions["I"].width = 11
    rr = h + 1
    for name, t in titles:
        ws.cell(row=rr, column=1, value=name)
        for j, s in enumerate(STATUSES, 2):
            ws.cell(row=rr, column=j, value=f'={leaf(t, ("status", chr(34) + s + chr(34)))}')
        ws.cell(row=rr, column=7, value=f"={leaf(t)}")
        rr += 1
    ws.cell(row=rr, column=1, value="全体")
    for j in range(2, 8):
        col = chr(64 + j)
        ws.cell(row=rr, column=j, value=f"=SUM({col}{h + 1}:{col}{rr - 1})" if rr > h + 1 else 0)
    for x in range(h + 1, rr + 1):
        ws.cell(row=x, column=8, value=f'=IF(G{x}=0,"",E{x}/G{x})')
    table(ws, h, rr, 8, pct=[8])
    for j in range(1, 9):
        ws.cell(row=rr, column=j).font = _font(bold=True, color=ST.color("ink"))
    chart1 = BarChart()
    chart1.type, chart1.grouping, chart1.overlap = "bar", "stacked", 100
    chart1.add_data(Reference(ws, min_col=2, max_col=6, min_row=h, max_row=rr - 1), titles_from_data=True)
    chart1.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=rr - 1))
    style_chart(chart1, [_argb("rule")[2:], ST.color("indigo").lstrip("#"), ST.color("gray").lstrip("#"),
                         ST.color("ink").lstrip("#"), ST.color("warn").lstrip("#")])
    chart1.x_axis.scaling.orientation = "maxMin"
    chart1.height, chart1.width = 7.5, 16
    ws.add_chart(chart1, f"J{r}")
    r = max(rr + 2, r + 16)

    # 2. 領域別
    h = section(r, "領域別の件数", "アプリ・インフラ・共通の別に、作業の件数と完了の割合を数えた。",
                ["領域", "件数", "完了", "完了の割合"])
    rr = h + 1
    for a in m["areas"] or AREAS:
        ws.cell(row=rr, column=1, value=a)
        ws.cell(row=rr, column=2, value=total(("area", f'"{a}"')))
        ws.cell(row=rr, column=3, value=total(("area", f'"{a}"'), ("status", '"完了"')))
        ws.cell(row=rr, column=4, value=f'=IF(B{rr}=0,"",C{rr}/B{rr})')
        rr += 1
    table(ws, h, rr - 1, 4, pct=[4])
    r = rr + 1

    # 3. 担当別
    h = section(r, "担当別の件数と遅れ", "担当ごとに、作業の件数・完了の割合と、遅れている作業の件数・遅延の日数の合計と最大を数えた。",
                ["担当", "件数", "完了", "完了の割合", "遅れの件数", "遅延の合計", "遅延の最大"])
    rr = h + 1
    for o in m["owners"]:
        q = '"' + o.replace('"', '""') + '"'
        ws.cell(row=rr, column=1, value=o)
        ws.cell(row=rr, column=2, value=total(("by", q)))
        ws.cell(row=rr, column=3, value=total(("by", q), ("status", '"完了"')))
        ws.cell(row=rr, column=4, value=f'=IF(B{rr}=0,"",C{rr}/B{rr})')
        ws.cell(row=rr, column=5, value=total(("by", q), ("delay", '">0"')))
        ws.cell(row=rr, column=6, value="=" + "+".join(
            f"SUMIFS({ref(t, 'delay')},{ref(t, 'level')},5,{ref(t, 'by')},{q})" for _, t in titles) if titles else 0)
        ws.cell(row=rr, column=7, value="=MAX(" + ",".join(
            f"_xlfn.MAXIFS({ref(t, 'delay')},{ref(t, 'level')},5,{ref(t, 'by')},{q})" for _, t in titles) + ")" if titles else 0)
        rr += 1
    table(ws, h, max(rr - 1, h + 1), 7, pct=[4])
    for x in range(h + 1, rr):
        for j in (5, 6, 7):
            ws.cell(row=x, column=j).number_format = "0;-0;;@"
    chart2 = BarChart()
    chart2.type, chart2.grouping, chart2.overlap = "bar", "clustered", 0
    chart2.add_data(Reference(ws, min_col=2, max_col=3, min_row=h, max_row=max(rr - 1, h + 1)), titles_from_data=True)
    chart2.add_data(Reference(ws, min_col=5, max_col=5, min_row=h, max_row=max(rr - 1, h + 1)), titles_from_data=True)
    chart2.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=max(rr - 1, h + 1)))
    style_chart(chart2, [_argb("rule")[2:], ST.color("indigo").lstrip("#"), ST.color("ng").lstrip("#")])
    chart2.x_axis.scaling.orientation = "maxMin"
    chart2.height, chart2.width = max(7.5, 0.6 * len(m["owners"]) + 2), 16
    ws.add_chart(chart2, f"J{r}")
    r = max(rr + 1, r + int(chart2.height * 2) + 2)

    # 4. レビューと指摘の修正
    h = section(r, "レビューと指摘の修正", "レビュー待ちと、指摘を直している作業の件数。2 回目のレビュー（名前が同じで始まる作業）も数える。",
                ["項目", "件数"])
    items = [("状況が「レビュー中」の作業", [("status", '"レビュー中"')]),
             ("内部レビューの途中", [("L5", '"内部レビュー*"'), ("status", '"<>未着手"'), ("status", '"<>完了"')]),
             ("客先レビューの途中", [("L5", '"客先レビュー*"'), ("status", '"<>未着手"'), ("status", '"<>完了"')]),
             ("内部指摘の修正中", [("L5", '"内部指摘の修正*"'), ("status", '"作業中"')]),
             ("客先指摘の修正中", [("L5", '"客先指摘の修正*"'), ("status", '"作業中"')])]
    rr = h + 1
    for label, conds in items:
        ws.cell(row=rr, column=1, value=label)
        ws.cell(row=rr, column=2, value=total(*conds))
        rr += 1
    table(ws, h, rr - 1, 2)
    r = rr + 1

    # 5. 予定と実績の累計
    days = days_of(m)
    h = section(r, "予定と実績の累計の完了の件数（週ごと）",
                "週の終わり（日曜）までに終わる予定の作業と、実際に終わった作業の件数を積み上げた。実績は今週までを出す。",
                ["週の終わり", "予定の累計", "実績の累計"])
    rr = h + 1
    sundays = [d for d in days if d.weekday() == 6]
    for d in sundays:
        ws.cell(row=rr, column=1, value=d).number_format = DATE_FMT
        ws.cell(row=rr, column=2, value="=" + "+".join(
            f'COUNTIFS({ref(t, "level")},5,{ref(t, "pe")},"<="&A{rr})' for _, t in titles) if titles else 0)
        ws.cell(row=rr, column=3, value=f"=IF(A{rr}-6>TODAY(),NA()," + "+".join(
            f'COUNTIFS({ref(t, "level")},5,{ref(t, "ae")},"<="&A{rr})' for _, t in titles) + ")" if titles else 0)
        rr += 1
    if sundays:
        table(ws, h, rr - 1, 3)
        for x in range(h + 1, rr):
            ws.cell(row=x, column=1).number_format = DATE_FMT
            ws.cell(row=x, column=1).alignment = Alignment(horizontal="right", vertical="top")
        from openpyxl.formatting.rule import Rule
        from openpyxl.styles.differential import DifferentialStyle
        ws.conditional_formatting.add(f"C{h + 1}:C{rr - 1}", Rule(type="expression", formula=[f"ISNA(C{h + 1})"],
                                                                     dxf=DifferentialStyle(font=_dxf_font(_argb("white")))))
        chart3 = LineChart()
        chart3.add_data(Reference(ws, min_col=2, max_col=3, min_row=h, max_row=rr - 1), titles_from_data=True)
        chart3.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=rr - 1))
        chart3.x_axis.number_format = "m/d"
        chart3.x_axis.majorTimeUnit = "months"
        style_chart(chart3, [ST.color("gray").lstrip("#"), ST.color("indigo").lstrip("#")], line=True)
        chart3.height, chart3.width = 8, 20
        ws.add_chart(chart3, f"E{h}")
    DL.fit_rows(ws, 4, rr, [1])
    DL.print_setup(ws, None, ST.excel_page({"orientation": "landscape", "paper": "A4"}), freeze="A4")   # 題と説明の文を残す


def note(ws, r: int, text: str, span: int) -> None:
    from openpyxl.utils import get_column_letter
    width = sum((ws.column_dimensions[get_column_letter(j)].width or 8.43) for j in range(1, span + 1))
    c = ws.cell(row=r, column=1, value=DL.hard_wrap(text, width * 0.9))
    ST.excel_note(c)
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=span)
    ws.row_dimensions[r].height = DL.row_height_pt(DL.lines_needed(c.value, width), ST.pt("note", "excel"))


def table(ws, head: int, last: int, ncol: int, pct: list[int] | None = None) -> None:
    from openpyxl.styles import Alignment
    ST.excel_table(ws, head, 1, last, ncol)
    for r in range(head + 1, last + 1):
        for j in range(2, ncol + 1):
            c = ws.cell(row=r, column=j)
            c.alignment = Alignment(horizontal="right", vertical="top")
            if j in (pct or []):
                c.number_format = "0%"


def style_chart(ch, colors: list[str], line: bool = False) -> None:
    """グラフの字を様式の字体に、系列の色を様式の色に。軸は消さない（openpyxl の既定は消す）。"""
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Font, Paragraph, ParagraphProperties
    cp = CharacterProperties(latin=Font(typeface=ST.font()), ea=Font(typeface=ST.font()), sz=int(ST.pt("note", "excel") * 100),
                             solidFill=ST.color("ink").lstrip("#"))
    rt = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])
    for ax in (ch.x_axis, ch.y_axis):
        ax.delete = False
        ax.txPr = rt
    ch.legend.position = "r" if line else "b"   # 横の棒は値の軸が上に出るため、凡例は下（右だと棒に重なった）
    ch.legend.overlay = False
    ch.legend.txPr = rt
    for s, col in zip(ch.series, colors):
        if line:
            s.graphicalProperties.line.solidFill = col
            s.graphicalProperties.line.width = 28575
            s.smooth = False
        else:
            s.graphicalProperties.solidFill = col
            s.graphicalProperties.line.solidFill = col


def column_widths(m: dict) -> dict[str, float]:
    """左の表の文の列の幅: 全部のシートの一番長い値に合わせる（上限 MAX_TEXT_W。超えたら折り返す）。
    隠した値（字を白にした値）も同じ幅に収めるため、隣のセルに隠れて切れない。"""
    out = {}
    for k, label, w in COLS:
        if k not in TEXT_KEYS:
            continue
        longest = max([DL.dwidth(label)] + [DL.dwidth(str(r.get(k) or "")) for s in m["sheets"] for r in s["rows"]])
        out[k] = min(MAX_TEXT_W, max(w, longest + 1.5))
    return out


def build(plan: dict, path: pathlib.Path, today: str = "", lay: dict | None = None, lists: dict | None = None,
          doc_names: dict | None = None, who=None, say=None) -> list[str]:
    """WBS の Excel を作る。wbs.items が無ければ作らず、理由を返す（空なら作れた）。"""
    import render_forms
    from openpyxl import Workbook
    if not (isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) and plan["wbs"].get("items")):
        return ["WBS: plan.yaml に詳細な WBS（wbs.items）が無い（Excel を作らなかった）"]
    lists = {**DEFAULT_LISTS, **(lists or {})}
    lay = lay or {}
    m = model(plan, doc_names, who, say)
    wb = Workbook()
    ST.excel_workbook(wb)
    widths = column_widths(m)
    taken: set[str] = set()
    titles, ends, warns = [], {}, []
    first = True
    for sh in m["sheets"]:
        t = sheet_title(sh["name"], taken)
        ws = wb.active if first else wb.create_sheet(t)
        ws.title = t
        first = False
        titles.append((sh["name"], t))
        ends[t] = FIRST + len(sh["rows"]) - 1 + SPARE
        warns += [f"{t}: {w}" for w in phase_sheet(wb, ws, sh, m, lists, widths, DL.merged_layout(lay, t))]
    summary_sheet(wb, titles, ends, m)
    warns += holiday_sheet(wb, m, lists)
    render_forms.source_sheet(wb, "本表は PJ 計画の詳細な WBS（フェーズ・領域・作業範囲・タスク・成果物・作業と、予定・実績・担当）から作った。"
                                  "L1〜L4 の行・遅延・線表・集計は数式で、日付と状況を直すと変わる。", {"date": today})
    render_forms.finish_book(wb, lay)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return [w for w in warns if w]


def main(argv=None) -> int:
    import yaml
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="作る xlsx")
    ap.add_argument("--sample", action="store_true", help="見本（templates/sheets/sample-wbs.yaml）から作る")
    ap.add_argument("--plan", help="plan.yaml（--sample で無いとき）")
    a = ap.parse_args(argv)
    src = SAMPLE if a.sample or not a.plan else pathlib.Path(a.plan)
    plan = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
    for lv, code, msg in check(plan):
        print(f"{'エラー' if lv == 'error' else '警告'} {code}: {msg}")
    w = build(plan, pathlib.Path(a.out), dt.date.today().isoformat())
    for x in w:
        print(f"警告: {x}")
    print(f"wbs_sheet: {a.out} を作った" if not w or pathlib.Path(a.out).exists() else "wbs_sheet: 作らなかった")
    return 0


if __name__ == "__main__":
    sys.exit(main())
