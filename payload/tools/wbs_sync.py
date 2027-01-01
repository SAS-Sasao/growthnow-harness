#!/usr/bin/env python3
"""wbs_sync — Excel で直した WBS（DOC-P02）を plan.yaml の wbs に取り込む（定義 6.2。2026-12-22）。

人が Excel で状況・日付・実績・チーム・担当者・作業の名前を直し、行を足し引きして deliverables/_incoming/wbs/ に置く。
比べるのは 3 つの値: 作ったときの値（Excel の隠した「取込の基準」シート）・Excel の今の値・今の原本の値。
「取込の基準」は確かめの値（sha256）を持つ。作った後に書き換わっていれば、直しが黙って落ちないように何も書かずに止める。確かめの値が
無いときも止める（前の版で作った Excel だと人が分かっているときだけ、--accept-unverified-base を付けて取り込む。案の知らせに残る）。
  - 人だけが直した欄は取り込む。原本だけが変わった欄はそのまま
  - 両方が同じ欄を違う値にした欄は衝突。--prefer か --choose で選ぶまで書かない
  - 行は隠した列「元の順」で突き合わせる。元の順の無い行と、同じ元の順の 2 本目より後は、足した行
  - 突き合わせた行の L1〜L5 の名前が作ったときと違う・作業の名前が同じ成果物の中で入れ替わっている・「取込の基準」に無い元の順の行が
    あるときは、並べ替えや基準の欠けとみて何も書かずに止める（名前は plan.yaml で直す）
  - L1〜L5 の行（まとめの数式）の日付・状況を書き換えても取り込まない（知らせる）
  - Excel で消した行は、うっかりでも起きるので既定では消さず、差として見せる。--apply-deletes のときだけ消し、実績（開始・終了の実績か、
    未着手でない状況）のある行は消さない

  uv run python tools/wbs_sync.py                      # 案（out/intake/wbs/plan.md）。原本は変えない
  uv run python tools/wbs_sync.py --apply              # 取り込む（衝突があれば止める）。置いた Excel は _incoming/done/{日時}/wbs/ へ
  uv run python tools/wbs_sync.py --apply --apply-deletes   # Excel で消した行も原本から消す（実績のある行があれば何も書かずに止める）
  uv run python tools/wbs_sync.py --apply --prefer excel|plan
  uv run python tools/wbs_sync.py --apply --choose 1=excel,3=plan
  uv run python tools/wbs_sync.py --apply --accept-unverified-base   # 確かめの値の無い Excel（前の版で作ったもの）を、人が確かめて取り込む
取り込んだ後の Excel の作り直しは tools/render.py（DOC-P02）。
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import json
import pathlib
import re
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import lead_authority as LA  # noqa: E402
import source_yaml as yaml  # noqa: E402
import wbs_plan as WP  # noqa: E402
import wbs_sheet as WS  # noqa: E402
import wbs_uid  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
INCOMING = f"{DP.OUT}/{DP.INCOMING}/wbs"
DONE = f"{DP.OUT}/{DP.INCOMING}/{DP.DONE}"
PLAN_DIR = "out/intake/wbs"
FIELDS = {"status": "状況", "ps": "予定の開始", "pe": "予定の終了", "as": "実績の開始", "ae": "実績の終了",
          "by": "チーム", "person": "担当者", "L6": "作業の名前"}
DATE_FIELD = {"ps": "start", "pe": "end", "as": "actual_start", "ae": "actual_end"}
s = WS._s


class Error(Exception):
    pass


REDO = "何も書かなかった。並べ替えや列の入れ替えをしたなら戻すか、render で Excel を作り直して直しを移す（L1〜L5 の名前は plan.yaml で直す）"


def check_match(by_row: dict, matched: dict, now: list[dict]) -> None:
    """突き合わせは隠した「元の順」だけなので、見える列との食い違いがあれば止める（見える列だけの並べ替え・基準の欠け）。"""
    bad = []
    for r in now:
        b = by_row.get((r["sheet"], r["order"]))
        if r["order"] and r["level"] >= 5 and (b is None or b["level"] != r["level"]):   # 基準は L5・L6 の行だけを持つ
            bad.append(f"{r['sheet']} の {r['row']} 行目: 「{WS.BASE_SHEET}」に無い行（元の順 {r['order']}）")
    for k, r in matched.items():
        b = by_row[k]
        for p in WS.PATH_KEYS:
            if r[p] and b["names"].get(p) and r[p] != b["names"][p]:
                bad.append(f"{r['sheet']} の {r['row']} 行目: {p} が作ったときの「{b['names'][p]}」でなく「{r[p]}」")
                break
        if b["level"] == WS.LEAF and r["L6"] and r["L6"] != b["L6"]:
            if any(by_row[k2]["i"] == b["i"] and by_row[k2]["L6"] == r["L6"] and r2["L6"] != by_row[k2]["L6"]
                   for k2, r2 in matched.items() if k2 != k and by_row[k2]["level"] == WS.LEAF):
                bad.append(f"{r['sheet']} の {r['row']} 行目: 作業の名前「{b['L6']}」が同じ成果物の別の作業の「{r['L6']}」と入れ替わっている")
    if bad:
        more = f"\n  ほか {len(bad) - 5} 件" if len(bad) > 5 else ""
        raise Error("作ったときの行と合わない。\n  " + "\n  ".join(bad[:5]) + more + f"\n{REDO}")


# ---------------------------------------------------------------- 読む
def day(v) -> str:
    """セルの値 → ISO の日付の文字（読めなければ元の文字）。"""
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    t = s(v).replace("/", "-")
    d = WS.to_date(t)
    return d.isoformat() if d else t


REDO_BY_HAND = "直しは、tools/render.py で作り直した WBS の Excel に手で入れ直してから置き直す"
UNVERIFIED = "--accept-unverified-base"


def check_base(path: pathlib.Path, saved: str, rows: list[list], unverified: bool) -> list[str]:
    """隠したシートの基準が作ったときのままか。違う・分からないときは止める。指定があって通すときは、知らせを返す。"""
    what = f"{path.name}: 隠したシート「{WS.BASE_SHEET}」（取り込みで比べる、作ったときの値）"
    if saved:
        if saved != WS.base_digest(rows):
            raise Error(f"{what}が、作ったときから書き換わっている。このまま比べると Excel の直しが黙って落ちるので、何も書かなかった。"
                        f"{REDO_BY_HAND}")
        return []
    why = f"{what}の確かめの値が無い（前の版で作った Excel か、値が消された）。基準が書き換わっていても見分けられない"
    if not unverified:
        raise Error(f"{why}ので、何も書かなかった。{REDO_BY_HAND}。前の版で作った Excel だと分かっているときだけ、{UNVERIFIED} を付ける")
    return [f"{why}。{UNVERIFIED} の指定で、そのまま信じて比べた。直した欄が「直す欄」に全部出ているかを確かめる"]


def read_book(path: pathlib.Path, unverified: bool = False) -> tuple[list[dict], list[dict], list[str]]:
    """Excel → (基準の行, 今の行, 知らせ)。今の行は {sheet, row, order, level, L1..L6, v}。"""
    from openpyxl import load_workbook
    wb = load_workbook(path, data_only=False)
    if WS.BASE_SHEET not in wb.sheetnames:
        raise Error(f"{path.name}: 「{WS.BASE_SHEET}」のシートが無い（前の版で作った Excel）。render で作り直した Excel に直しを移す")
    base, sheets = [], []
    rows = [list(r[:3]) for r in wb[WS.BASE_SHEET].iter_rows(min_row=2, values_only=True) if r and len(r) > 2 and r[2]]
    notes = check_base(path, s(wb[WS.BASE_SHEET].cell(row=1, column=4).value), rows, unverified)
    for i, row in enumerate(wb[WS.BASE_SHEET].iter_rows(min_row=2, values_only=True)):
        if not row or not row[2]:
            continue
        try:
            data = json.loads(row[2])
        except ValueError as e:
            raise Error(f"{path.name}: 「{WS.BASE_SHEET}」の {i + 2} 行目が読めない") from e
        base.append({**data, "sheet": row[0], "order": int(row[1])})
        if row[0] not in sheets:
            sheets.append(row[0])
    now = []
    labels = {k: s(label).replace("\n", "") for k, label, _ in WS.ALL}
    for ws in wb.worksheets:   # 基準の行が 1 つも無いのに「元の順」の入った行があるシートは、基準が欠けている
        if ws.title in sheets or ws.title == WS.BASE_SHEET:
            continue
        at = {k: c for c in range(1, ws.max_column + 1) for k in ("order", "level")
              if s(ws.cell(row=WS.HEAD, column=c).value).replace("\n", "") == labels[k]}
        if len(at) == 2 and any(s(ws.cell(row=r, column=at["order"]).value) and s(ws.cell(row=r, column=at["level"]).value) in ("5", str(WS.LEAF))
                                for r in range(WS.FIRST, ws.max_row + 1)):
            raise Error(f"{path.name} の「{ws.title}」: 「{WS.BASE_SHEET}」にこのシートの行が無い。{REDO}")
    for title in sheets:
        if title not in wb.sheetnames:
            notes.append(f"シート「{title}」が無い（消した・名前を変えた）。このシートの行は取り込まない")
            continue
        ws = wb[title]
        col = {}
        for c in range(1, ws.max_column + 1):
            head = re.sub(r"（\d{4}）$", "", s(ws.cell(row=WS.HEAD, column=c).value).replace("\n", ""))
            key = next((k for k, v in labels.items() if v == head and k not in col), None)
            if key:
                col[key] = c
        missing = [labels[k] for k in ("L5", "L6", "status", "ps", "pe", "as", "ae", "order", "level") if k not in col]
        if missing:
            raise Error(f"{path.name} の「{title}」: 見出しの行に {'・'.join(missing)} が無い（列を消さない・名前を変えない）")
        for r in range(WS.FIRST, ws.max_row + 1):
            vals = {k: ws.cell(row=r, column=c).value for k, c in col.items()}
            if all(s(vals.get(k)) == "" for k in (*WS.PATH_KEYS, "L6", "status", "ps", "pe", "as", "ae", "order")):
                continue
            order, level = s(vals.get("order")), s(vals.get("level"))
            now.append({"sheet": title, "row": r, "order": int(float(order)) if order else 0,
                        "level": int(float(level)) if level else 0,
                        **{k: s(vals.get(k)) for k in (*WS.PATH_KEYS, "L6")},
                        "v": {"status": s(vals.get("status")), "by": s(vals.get("by")), "person": s(vals.get("person")),
                              **{k: day(vals.get(k)) for k in ("ps", "pe", "as", "ae")}}})
    return base, now, notes


def shown_leaves(root: pathlib.Path, plan: dict, catalog: dict) -> dict[int, list[dict]]:
    """今の原本を Excel に出したときの値: 行の番号 → L6 の並び（render と同じ呼び名）。"""
    import people
    import render_forms
    keep, names = render_forms.PEOPLE, render_forms.NAMES
    try:
        render_forms.PEOPLE = people.load(root)
        render_forms.NAMES = people.load_names(root)
        m = WS.model(plan, None, render_forms.flat_abbr, render_forms.say, render_forms.flat_abbr, None, catalog)
    finally:
        render_forms.PEOPLE, render_forms.NAMES = keep, names
    out: dict[int, list[dict]] = {}
    for sh in m["sheets"]:
        for r in sh["rows"]:
            if r["level"] == WS.LEAF:
                out.setdefault(r["item"], []).append({
                    "step": r["L6"], "v": {"status": r["status"] or "未着手", "by": r["by"] or "", "person": r["person"] or "",
                                           "L6": WS.l6_short(r["L6"]), **{k: r[k].isoformat() if r[k] else "" for k in ("ps", "pe", "as", "ae")}}})
    return out


def find_item(items: list, b: dict) -> int | None:
    """基準の行 → 今の原本の行の番号。key があれば key、無ければ（フェーズ・領域・作業範囲・タスク・成果物）で当てる。"""
    if b.get("key"):
        return next((i for i, x in enumerate(items) if isinstance(x, dict) and s(x.get("key")) == b["key"]), None)
    hit = [i for i, x in enumerate(items) if isinstance(x, dict) and not s(x.get("key")) and WS.item_signature(x) == b["sig"]]
    return (b["i"] if b["i"] in hit else hit[0]) if hit else None


def find_step(leaves: list[dict], b: dict, peers: list[dict]) -> int | None:
    """作業の名前と、同じ名前の何本目かで当てる。peers は基準の同じ行の L6。"""
    nth = [x["n"] for x in peers if x["step"] == b["step"]].index(b["n"])
    same = [j for j, x in enumerate(leaves) if x["step"] == b["step"]]
    return same[nth] if nth < len(same) else None


def raw_values(root: pathlib.Path, base: list[dict]) -> dict[tuple[str, str], object]:
    """(列, 画面の呼び名) → 原本の値。基準の行の値と、ステークホルダーの呼び名から。"""
    import people
    out: dict[tuple[str, str], object] = {}
    for p in people.load(root).by_id.values():
        for k in ("abbr", "label", "name", "role"):
            if s(p.get(k)):
                for col in ("by", "person"):
                    out.setdefault((col, s(p[k])), s(p.get("id")))
    for b in base:
        if b.get("level") == WS.LEAF:
            for col in ("by", "person"):
                if b["v"][col] and b["raw"].get(col) not in (None, ""):
                    out[(col, b["v"][col])] = b["raw"][col]
    return out


# ---------------------------------------------------------------- 比べる
def compare(root: pathlib.Path, plan: dict, catalog: dict, base: list[dict], now: list[dict]) -> dict:
    """{changes, conflicts, adds, removes, drops, notes}。どれも画面の呼び名の値を持つ。"""
    items = (plan.get("wbs") or {}).get("items") or []
    ours = shown_leaves(root, plan, catalog)
    out = {"changes": [], "conflicts": [], "add_steps": [], "add_items": [], "remove_steps": [], "remove_items": [], "notes": []}
    by_row = {(b["sheet"], b["order"]): b for b in base}
    peers: dict[int, list[dict]] = {}
    for b in base:
        if b["level"] == WS.LEAF:
            peers.setdefault(b["i"], []).append(b)
    matched: dict[tuple[str, int], dict] = {}
    original = {}   # 同じ元の順の行が 2 本以上（行を写して足した）なら、作ったときの値に一番近い 1 本を元の行にする
    for r in now:
        b = by_row.get((r["sheet"], r["order"]))
        if b is None or r["level"] != b["level"]:
            continue
        score = sum(r[p] == b["names"].get(p, "") for p in WS.PATH_KEYS if r[p])
        if b["level"] == WS.LEAF:
            score += sum(r["v"][f] == b["v"][f] for f in b["v"]) + 2 * (r["L6"] == b["L6"])
        k = (r["sheet"], r["order"])
        if k not in original or score > original[k][0]:
            original[k] = (score, r["row"])
    check_match(by_row, {k: r for r in now for k in [(r["sheet"], r["order"])] if k in original and original[k][1] == r["row"]}, now)
    extra: list[dict] = []
    last: dict[str, dict] = {}   # シートの直前の行（足した行の上の段の名前と、足す位置）
    for r in now:
        k = (r["sheet"], r["order"])
        b = by_row.get(k)
        if k in original and original[k][1] == r["row"]:
            matched[k] = r
            last[r["sheet"]] = {"names": {p: r[p] or b["names"].get(p, "") for p in WS.PATH_KEYS}, "b": b}
            continue
        if r["level"] and r["level"] < 5:
            continue
        above = last.get(r["sheet"]) or {"names": {}, "b": None}
        names = {p: r[p] or above["names"].get(p, "") for p in WS.PATH_KEYS}
        if r["L6"] or r["L5"]:
            extra.append({**r, "names": names, "above": above["b"]})
            last[r["sheet"]] = {"names": names, "b": above["b"]}

    def label(b: dict) -> str:
        n = b["names"]
        return f"{n.get('L4', '')} / {n.get('L5', '')}" + (f" / {b['L6']}" if b.get("L6") else "") + f"（{b['sheet']}）"

    def item_changed(i: int, at: int) -> bool:
        cur = ours.get(at) or []
        for b in peers.get(i, []):
            j = find_step(cur, b, peers[i])
            if j is None or any(cur[j]["v"][f] != b["v"][f] for f in b["v"]):
                return True
        return len(cur) != len(peers.get(i, []))

    gone_items: set[int] = set()
    for i, group in peers.items():
        head = next((b for b in base if b["i"] == i), None)
        rows = [b for b in base if b["i"] == i]
        present = [b for b in rows if (b["sheet"], b["order"]) in matched]
        if present:
            continue
        gone_items.add(i)
        at = find_item(items, head)
        if at is None:
            continue
        entry = {"item": at, "label": label(head), "conflict": item_changed(i, at),
                 "actual": actual_of([x["v"] for x in ours.get(at) or []], items[at])}
        out["remove_items"].append(entry)
    for r in now:   # まとめの行（L1〜L5）は数式。値を書き込んでいたら、取り込まないことを知らせる
        if not 0 < r["level"] < WS.LEAF:
            continue
        for f in ("ps", "pe", "as", "ae", "status"):
            v = r["v"][f]
            if v and not v.startswith("="):
                out["notes"].append(f"取り込まない差: {r['sheet']} の L{r['level']} の行「{r.get('L' + str(r['level']), '')}」の{FIELDS[f]}「{v}」（下の作業の行を直す）")
    for b in base:
        if b["level"] < WS.LEAF or b["i"] in gone_items:
            continue
        r = matched.get((b["sheet"], b["order"]))
        at = find_item(items, b)
        j = find_step(ours.get(at) or [], b, peers[b["i"]]) if at is not None else None
        theirs = {**r["v"], "L6": r["L6"] or b["L6"]} if r else None
        if at is None or j is None:
            if theirs and any(theirs[f] != b["v"].get(f, b["L6"]) for f in theirs):
                out["notes"].append(f"{label(b)}: 原本にこの行が無くなった（直しは取り込まない）")
            continue
        o = ours[at][j]["v"]
        if r is None:   # 作業の行を消した。一括の行は作業がその行そのものなので、行を消したことにする
            whole = steps_of(items[at], plan.get("wbs") or {}) is None
            out["remove_items" if whole else "remove_steps"].append({"item": at, "step": j, "label": label(b), "actual": actual_of([o]),
                                        "conflict": any(o[f] != b["v"][f] for f in b["v"])})
            continue
        if not theirs["status"]:
            theirs["status"] = "未着手"
        for f in FIELDS:
            was = b["L6"] if f == "L6" else b["v"][f]
            if theirs[f] == was or theirs[f] == o[f]:
                continue
            if f in DATE_FIELD and theirs[f] and not WS.to_date(theirs[f]):
                out["notes"].append(f"{label(b)}: {FIELDS[f]}「{theirs[f]}」が日付として読めない（取り込まない）")
                continue
            if f == "L6" and steps_of(items[at], plan.get("wbs") or {}) is None:   # 一括の行に作業の名前は無い
                out["notes"].append(f"取り込まない差: {label(b)}: 一括の行の作業の名前の直し「{theirs[f]}」（成果物の名前は plan.yaml で直す）")
                continue
            entry = {"item": at, "step": j, "field": f, "label": label(b), "was": was, "excel": theirs[f], "plan": o[f]}
            out["changes" if o[f] == was else "conflicts"].append(entry)
    paths: dict[tuple, int] = {}
    for b in base:
        at = find_item(items, b)
        if at is not None:
            paths.setdefault((b["sheet"], *(b["names"].get(p, "") for p in WS.PATH_KEYS)), at)
    new_items: dict[tuple, dict] = {}
    for r in extra:
        path = (r["sheet"], *(r["names"][p] for p in WS.PATH_KEYS))
        if not all(path[1:]):
            out["notes"].append(f"{r['sheet']} の {r['row']} 行目: 足した行は L1〜L5 の名前が要る（取り込まない）")
            continue
        at = paths.get(path)
        step = None
        if r["L6"]:
            v = {**r["v"], "status": r["v"]["status"] or "未着手"}
            step = {"step": r["L6"], "v": v}
        if at is not None:
            if step:
                above = r.get("above")
                after = None
                if above and above.get("level") == WS.LEAF and find_item(items, above) == at:
                    after = find_step(ours.get(at) or [], above, peers[above["i"]])
                out["add_steps"].append({"item": at, "after": after, "label": " / ".join(path[4:]) + f" / {r['L6']}", **step})
            continue
        it = new_items.setdefault(path, {"sheet": r["sheet"], "names": r["names"], "steps": []})
        if step:
            it["steps"].append(step)
    out["add_items"] = list(new_items.values())
    return out


def actual_of(rows: list[dict], item: dict | None = None) -> str:
    """実績があれば理由の文。rows は Excel に出したときの作業の値（shown_leaves の v）、item は成果物の行。"""
    got = []
    for v in [{"as": (item or {}).get("actual_start"), "ae": (item or {}).get("actual_end"), "status": (item or {}).get("status")}, *rows]:
        if v.get("as"):
            got.append(f"実績の開始 {day(v['as'])}")
        if v.get("ae"):
            got.append(f"実績の終了 {day(v['ae'])}")
        if s(v.get("status")) not in ("", "未着手"):
            got.append(f"状況「{s(v['status'])}」")
    return "・".join(dict.fromkeys(got))


# ---------------------------------------------------------------- 原本の行を直す
def steps_of(item: dict, wbs: dict) -> list[dict] | None:
    """行の L6 を直せる形（辞書の並び）に。一括（steps: []）は None。"""
    st = item.get("steps")
    if isinstance(st, list) and not st:
        return None
    if not isinstance(st, list):
        st = list(wbs.get("steps") or WS.DEFAULT_STEPS)
    return [dict(x) if isinstance(x, dict) else {"step": s(x)} for x in st]


def set_field(x: dict, f: str, value: str, raw: dict, both: tuple[str, str] | None = None) -> None:
    if f == "L6":
        x["step"] = value
    elif f in DATE_FIELD:
        key = DATE_FIELD[f]
        if value:
            x[key] = WS.to_date(value)
        else:
            x.pop(key, None)
        if f in ("ps", "pe") and both:   # 予定を直した作業は、開始と終了の両方を書く（片方だけだと残りが割り振り直しになる）
            for k2, v2 in zip(("start", "end"), both):
                if v2 and not x.get(k2):
                    x[k2] = WS.to_date(v2)
    elif f == "status":
        derived = WS.leaf_status({k: v for k, v in x.items() if k != "status"})
        if not value or value == derived:
            x.pop("status", None)
        else:
            x["status"] = value
    else:
        x[f] = raw.get((f, value), value) if value else None


def chosen_removals(diff: dict, choose: dict[int, str]) -> tuple[list[dict], list[dict]]:
    """消すことになる行と作業（衝突していないものと、Excel の側を選んだもの）。"""
    return tuple([x for x in diff[kind] if not x["conflict"] or choose.get(x.get("no")) == "excel"]
                 for kind in ("remove_items", "remove_steps"))


def edited_items(plan: dict, diff: dict, choose: dict[int, str], raw: dict, root_leaves: dict[int, list[dict]],
                 deletes: bool = False) -> tuple[dict[int, dict], set[int], list[dict]]:
    """原本の行の番号 → 直した行。消す行の番号。足す行。"""
    wbs = plan.get("wbs") or {}
    items = wbs.get("items") or []
    new: dict[int, dict] = {}
    steps: dict[int, list[dict] | None] = {}

    def item(at: int) -> dict:
        if at not in new:
            new[at] = copy.deepcopy(items[at])
            steps[at] = steps_of(new[at], wbs)
        return new[at]

    def leaf(at: int, j: int) -> dict:
        it = item(at)
        return it if steps[at] is None else steps[at][j]

    applied = list(diff["changes"])
    for n, c in enumerate(diff["conflicts"], 1):
        if choose.get(n) == "excel":
            applied.append(c)
    for c in sorted(applied, key=lambda c: c["field"] == "status"):   # 状況は実績の後（実績から決まる値なら書かない）
        leaf_now = root_leaves[c["item"]][c["step"]]["v"]
        set_field(leaf(c["item"], c["step"]), c["field"], c["excel"], raw,
                  both=tuple(next((d["excel"] for d in applied if d["item"] == c["item"] and d["step"] == c["step"] and d["field"] == f), leaf_now[f])
                             for f in ("ps", "pe")))
    gone_items, gone_steps = chosen_removals(diff, choose) if deletes else ([], [])
    drop = {x["item"] for x in gone_items}
    removed: dict[int, set[int]] = {}
    for x in gone_steps:
        removed.setdefault(x["item"], set()).add(x["step"])
    added: dict[int, list] = {}
    for x in diff["add_steps"]:
        item(x["item"])
        added.setdefault(x["item"], []).append(x)
    for at, gone in removed.items():
        item(at)
    for at, it in new.items():
        st = steps[at]
        if st is None:
            continue
        keep = []
        for j, x in enumerate(st):
            if j not in removed.get(at, set()):
                keep.append(x)
            keep += [make_step(a, raw) for a in added.get(at, []) if a["after"] == j]
        keep += [make_step(a, raw) for a in added.get(at, []) if a["after"] is None]
        if not keep:
            drop.add(at)
        it["steps"] = [x["step"] if set(x) == {"step"} else x for x in keep]
    for at, a_list in added.items():
        if steps.get(at) is None:
            diff["notes"].append(f"一括の行「{a_list[0]['label']}」には作業を足せない（plan.yaml で steps を書く）")
    adds = [new_item(plan, x, raw) for x in diff["add_items"]]
    return {k: v for k, v in new.items() if k not in drop and v != items[k]}, drop, adds


def make_step(a: dict, raw: dict) -> dict:
    x = {"step": a["step"]}
    for f in ("ps", "pe", "as", "ae", "by", "person"):
        v = a["v"].get(f)
        if v and (f not in DATE_FIELD or WS.to_date(v)):
            set_field(x, f, v, raw)
    if a["v"].get("status") not in (None, "", "未着手"):
        set_field(x, "status", a["v"]["status"], raw)
    return x


def new_item(plan: dict, x: dict, raw: dict) -> dict:
    """Excel で足した成果物の行 → 手の行（key・from を付けない。wbs_plan は手の行を消さず書き換えない）。"""
    phases = WS.phases_of(plan)
    name = x["names"]["L1"]
    no = next((p[0] for p in phases if p[1] == name), name)
    out = {"phase": no, "area": x["names"]["L2"], "scope": x["names"]["L3"], "task": x["names"]["L4"],
           "deliverable": x["names"]["L5"]}
    if x["steps"]:
        out["steps"] = [s_ if len(s_) > 1 else s_["step"] for s_ in (make_step(a, raw) for a in x["steps"])]
        dates = [WS.to_date(a["v"][f]) for a in x["steps"] for f in ("ps", "pe") if WS.to_date(a["v"][f])]
        if dates:
            out["start"], out["end"] = min(dates), max(dates)
    return out


# ---------------------------------------------------------------- 書く
# 原本の書き方（1 行・複数行・引用符・コメント）を崩さないよう、変わった値の所だけを差し替える
def flow(v) -> str:
    """値を 1 行の YAML に（並びの中と同じ引用の決まりで。None の項目は落とす）。"""
    if isinstance(v, dict):
        v = {k: x for k, x in v.items() if x is not None}
    return yaml.safe_dump([v], allow_unicode=True, default_flow_style=True, sort_keys=False, width=10 ** 6).strip()[1:-1]


def scalar(v, node) -> str:
    q = getattr(node, "style", None)
    if isinstance(node, yaml.ScalarNode) and q in ("'", '"') and isinstance(v, str) and q not in v and "\\" not in v:
        return f"{q}{v}{q}"
    return flow(v)


def end_of(node) -> int:
    """節の中身の終わり（後ろの空行とコメントを含めない）。"""
    if isinstance(node, yaml.MappingNode) and not node.flow_style and node.value:
        return end_of(node.value[-1][1])
    if isinstance(node, yaml.SequenceNode) and not node.flow_style and node.value:
        return end_of(node.value[-1])
    return node.end_mark.index


def line_start(text: str, at: int) -> int:
    return text.rfind("\n", 0, at) + 1


def line_end(text: str, at: int) -> int:
    """at のある行の改行の位置（無ければ終わり）。"""
    i = text.find("\n", at)
    return len(text) if i < 0 else i


def patch_map(text: str, node, old: dict, new: dict, edits: list) -> None:
    pairs = {k.value: (k, v) for k, v in node.value}
    for k, (_, vn) in pairs.items():
        if k in new and new[k] is not None:
            patch(text, vn, old.get(k), new[k], edits)
    keys = [k.value for k, _ in node.value]
    for i, k in enumerate(keys):
        if k in old and (k not in new or new[k] is None):
            kn, vn = node.value[i]
            if node.flow_style:
                a, b = (end_of(node.value[i - 1][1]), end_of(vn)) if i else \
                    (kn.start_mark.index, node.value[1][0].start_mark.index if len(keys) > 1 else end_of(vn))
            else:
                a, b = line_start(text, kn.start_mark.index), line_end(text, end_of(vn)) + 1
                if text[a:kn.start_mark.index].strip():   # 「- key: …」の行（先頭の項目）は消さず空にする
                    a, b = kn.start_mark.index, node.value[i + 1][0].start_mark.index if len(keys) > i + 1 else end_of(vn)
            edits.append((a, b, ""))
    added = [(k, v) for k, v in new.items() if k not in pairs and v is not None]
    if not added:
        return
    if node.flow_style:
        at = end_of(node.value[-1][1]) if node.value else node.end_mark.index - 1
        edits.append((at, at, "".join(f", {flow(k)}: {flow(v)}" for k, v in added)))
    else:
        pad = " " * node.value[0][0].start_mark.column
        at = line_end(text, end_of(node))
        edits.append((at, at, "".join(f"\n{pad}{flow(k)}: {flow(v)}" for k, v in added)))


def step_name(x) -> str:
    return s(x.get("step")) if isinstance(x, dict) else s(x)


def patch_seq(text: str, node, old: list, new: list, edits: list) -> None:
    import difflib
    nodes = node.value
    ops = difflib.SequenceMatcher(None, [step_name(x) for x in old], [step_name(x) for x in new], autojunk=False).get_opcodes()
    for tag, i1, i2, j1, j2 in ops:
        n = min(i2 - i1, j2 - j1)
        for k in range(n):
            patch(text, nodes[i1 + k], old[i1 + k], new[j1 + k], edits)
        for i in range(i1 + n, i2):   # 消す
            vn = nodes[i]
            if node.flow_style:
                a, b = (end_of(nodes[i - 1]), end_of(vn)) if i else \
                    (vn.start_mark.index, nodes[1].start_mark.index if len(nodes) > 1 else end_of(vn))
            else:
                a, b = line_start(text, vn.start_mark.index), line_end(text, end_of(vn)) + 1
            edits.append((a, b, ""))
        extra = new[j1 + n:j2]
        if not extra:
            continue
        at_node = nodes[i1 + n - 1] if i1 + n else None   # この後ろに足す
        if node.flow_style:
            if at_node is None:
                at = nodes[0].start_mark.index if nodes else node.end_mark.index - 1
                edits.append((at, at, ", ".join(flow(x) for x in extra) + (", " if nodes else "")))
            else:
                at = end_of(at_node)
                edits.append((at, at, "".join(f", {flow(x)}" for x in extra)))
        else:
            first = nodes[0].start_mark.index
            pad = text[line_start(text, first):text.rfind("-", 0, first)]
            if at_node is None:
                at = line_start(text, first)
                edits.append((at, at, "".join(f"{pad}- {flow(x)}\n" for x in extra)))
            else:
                at = line_end(text, end_of(at_node))
                edits.append((at, at, "".join(f"\n{pad}- {flow(x)}" for x in extra)))


def patch(text: str, node, old, new, edits: list) -> None:
    if old == new:
        return
    if isinstance(node, yaml.MappingNode) and isinstance(old, dict) and isinstance(new, dict):
        patch_map(text, node, old, new, edits)
    elif isinstance(node, yaml.SequenceNode) and isinstance(old, list) and isinstance(new, list) and new and old:
        patch_seq(text, node, old, new, edits)
    else:
        edits.append((node.start_mark.index, end_of(node), scalar(new, node)))


def items_node(text: str):
    def get(node, key):
        return next((v for k, v in node.value if k.value == key), None) if isinstance(node, yaml.MappingNode) else None
    return get(get(yaml.compose(text), "wbs"), "items")


def rewrite(text: str, items: list, changed: dict[int, dict], drop: set[int], adds: list[dict]) -> str:
    """wbs.items の直した値を差し替え、消す行を除き、足す行を末尾に足す。"""
    seq = items_node(text)
    nodes = seq.value
    edits: list[tuple[int, int, str]] = []
    for i, it in changed.items():
        patch(text, nodes[i], items[i], it, edits)
    for i in drop:
        if seq.flow_style:
            raise Error("wbs.items が 1 行の並びの形なので行を消せない（行ごとに「- 」で書く形にする）")
        edits.append((line_start(text, nodes[i].start_mark.index), line_end(text, end_of(nodes[i])) + 1, ""))
    if adds:
        if seq.flow_style or not nodes:
            raise Error("wbs.items が 1 行の並びの形なので行を足せない（行ごとに「- 」で書く形にする）")
        first = nodes[0].start_mark.index
        pad = text[line_start(text, first):text.rfind("-", 0, first)]
        at = line_end(text, end_of(nodes[-1]))
        edits.append((at, at, "".join(f"\n{pad}- {flow(x)}" for x in adds)))
    for a, b, rep in sorted(edits, key=lambda e: (e[0], e[1]), reverse=True):
        text = text[:a] + rep + text[b:]
    return text


def apply(root: pathlib.Path, plan: dict, diff: dict, choose: dict[int, str], base: list[dict], catalog: dict,
          deletes: bool = False) -> list[str]:
    path = root / WP.PLAN
    before = path.read_text(encoding="utf-8")
    raw = raw_values(root, base)
    changed, drop, adds = edited_items(plan, diff, choose, raw, shown_leaves(root, plan, catalog), deletes)
    items = (plan.get("wbs") or {}).get("items") or []
    path.write_text(rewrite(before, items, changed, drop, adds), encoding="utf-8")
    want = [changed.get(i, x) for i, x in enumerate(items) if i not in drop] + adds
    try:   # 読み直して、狙った値のほかが変わっていないことを確かめる
        got = (yaml.safe_load(path.read_text(encoding="utf-8")) or {})
        same = plain(got["wbs"]["items"]) == plain(want) and \
            {k: v for k, v in got.items() if k != "wbs"} == {k: v for k, v in plan.items() if k != "wbs"}
    except (yaml.YAMLError, KeyError, TypeError):
        same = False
    if not same:
        path.write_text(before, encoding="utf-8")
        raise Error("書き直した原本が想定と違うので書かなかった（plan.yaml の wbs の書き方を確かめる）")
    return [f"{len(changed)} 行を直し、{len(drop)} 行を消し、{len(adds)} 行を足した"]


def plain(items: list) -> list:
    """None の値を落とし、日付は文字にして比べる。"""
    def norm(v):
        if isinstance(v, dict):
            return {k: norm(x) for k, x in v.items() if x is not None}
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v.isoformat() if isinstance(v, dt.date) else v
    return norm(items)


# ---------------------------------------------------------------- 案の文
def number_conflicts(diff: dict) -> list[str]:
    """衝突に番号を振り、案の行にする。"""
    out, n = [], 0
    for c in diff["conflicts"]:
        n += 1
        out.append(f"{n}. {c['label']} の{FIELDS[c['field']]}: 作ったとき「{c['was']}」→ Excel「{c['excel']}」・原本「{c['plan']}」")
    for kind, what in (("remove_items", "行を消した"), ("remove_steps", "作業の行を消した")):
        for x in diff[kind]:
            if x["conflict"]:
                n += 1
                x["no"] = n
                out.append(f"{n}. {x['label']}: Excel で{what}が、原本は作った後に変わっている（excel = 消す・plan = 残す）")
    return out


def report(diff: dict, name: str, conflicts: list[str]) -> str:
    lines = [f"# WBS の取り込みの案（{name}）", ""]

    def block(title, rows):
        if rows:
            lines.extend([f"## {title}（{len(rows)}）", ""] + [r if re.match(r"\d+\. ", r) else f"- {r}" for r in rows] + [""])
    block("直す欄", [f"{c['label']} の{FIELDS[c['field']]}: 「{c['was']}」→「{c['excel']}」" for c in diff["changes"]])
    block("足す作業", [x["label"] for x in diff["add_steps"]])
    block("足す行", [f"{x['names']['L4']} / {x['names']['L5']}（{x['sheet']}。作業 {len(x['steps'])}）" for x in diff["add_items"]])
    def gone(x):
        return x["label"] + (f"。実績があるので消さない（{x['actual']}）" if x["actual"] else "")
    how = "既定では消さない。消すなら --apply-deletes"
    block(f"Excel で消した行（{how}）", [gone(x) for x in diff["remove_items"] if not x["conflict"]])
    block(f"Excel で消した作業（{how}）", [gone(x) for x in diff["remove_steps"] if not x["conflict"]])
    block("衝突（--choose 番号=excel|plan か --prefer で選ぶ）", conflicts)
    block("知らせ", diff["notes"])
    if len(lines) == 2:
        lines.append("取り込むものは無い。")
    return "\n".join(lines).rstrip() + "\n"


def parse_choose(text: str) -> dict[int, str]:
    out = {}
    for part in filter(None, (x.strip() for x in text.split(","))):
        m = re.fullmatch(r"(\d+)\s*=\s*(excel|plan)", part)
        if not m:
            raise Error(f"--choose は「1=excel,2=plan」の形で書く（{part}）")
        out[int(m[1])] = m[2]
    return out


def run(root: pathlib.Path, do_apply: bool, prefer: str = "", choose: str = "", stamp: str = "", deletes: bool = False,
        unverified: bool = False) -> int:
    root = pathlib.Path(root)
    folder = root / INCOMING
    files = sorted(p for p in folder.glob("*.xlsx") if not p.name.startswith("~")) if folder.is_dir() else []
    if len(files) != 1:
        print(f"wbs_sync: {INCOMING}/ に WBS の Excel を 1 つだけ置く（今 {len(files)}）")
        folder.mkdir(parents=True, exist_ok=True)
        return 0 if not files else 1
    plan = WP.load(root / WP.PLAN)
    if not isinstance(plan, dict):
        print(f"wbs_sync: PJ 計画の原本が無い（{WP.PLAN}）")
        return 1
    import render_forms
    catalog = render_forms.load_catalog(root if (root / WP.CATALOG).exists() else ROOT)[0]
    try:
        base, now, notes = read_book(files[0], unverified)
        diff = compare(root, plan, catalog, base, now)
        diff["notes"] = notes + diff["notes"]
        conflicts = number_conflicts(diff)
        text = report(diff, files[0].name, conflicts)
        out = root / PLAN_DIR
        out.mkdir(parents=True, exist_ok=True)
        (out / "plan.md").write_text(text, encoding="utf-8")
        print(text)
        if not do_apply:
            print(f"wbs_sync: 案を {PLAN_DIR}/plan.md に書いた（原本は変えていない。取り込むなら --apply）")
            return 0
        picked = {n: prefer for n in range(1, len(conflicts) + 1)} if prefer else {}
        picked.update(parse_choose(choose))
        removals = diff["remove_items"] + diff["remove_steps"]
        skip = set() if deletes else {x.get("no") for x in removals if x["conflict"]}   # 消さないなら選ばなくてよい
        left = [n for n in range(1, len(conflicts) + 1) if n not in picked and n not in skip]
        if left:
            print(f"wbs_sync: 衝突 {'・'.join(map(str, left))} を選んでから取り込む（--choose 番号=excel|plan か --prefer excel|plan）。書かなかった")
            return 1
        if deletes:
            kept = [x for group in chosen_removals(diff, picked) for x in group if x["actual"]]
            if kept:
                for x in kept:
                    print(f"wbs_sync: 実績のある行は消さない: {x['label']}（{x['actual']}）")
                print("wbs_sync: 何も書かなかった（Excel で行を戻すか、--apply-deletes を外す。実績のある行を消すときは plan.yaml で直す）")
                return 1
        pending = 0 if deletes else len(removals)
        if pending and not (diff["changes"] or diff["add_steps"] or diff["add_items"]
                            or any(picked.get(n) == "excel" for n in range(1, len(conflicts) + 1) if n not in skip)):
            print(f"wbs_sync: 取り込むのは消した行 {pending} 件だけ。消すなら --apply --apply-deletes（書かなかった）")
            return 0
        done = apply(root, plan, diff, picked, base, catalog, deletes)
        wbs_uid.keep(root)
    except Error as e:
        print(f"wbs_sync: {e}")
        return 1
    stamp = stamp or dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    dest = root / DONE / stamp / "wbs"
    dest.mkdir(parents=True, exist_ok=True)
    shutil.move(str(files[0]), str(dest / files[0].name))
    shutil.copyfile(root / PLAN_DIR / "plan.md", dest / "plan.md")
    print(f"wbs_sync: {WP.PLAN} に取り込んだ（{done[0]}）。Excel は {DONE}/{stamp}/wbs/ に移した。"
          "DOC-P02 は tools/render.py で作り直す。作業の前後関係は tools/wbs_plan.py deps で確かめる")
    if pending:
        print(f"wbs_sync: Excel で消した行・作業 {pending} 件は消していない。消すなら、移した Excel を置き直して --apply --apply-deletes")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)   # 省略形（--apply-d）で権限の表をすり抜けさせない
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--apply", action="store_true", help="plan.yaml に書く（無ければ案を見せるだけ）")
    ap.add_argument("--prefer", choices=["excel", "plan"], default="", help="衝突を全部この側にする")
    ap.add_argument("--choose", default="", help="衝突ごとに選ぶ（1=excel,2=plan）")
    ap.add_argument("--apply-deletes", action="store_true", help="--apply で、Excel で消した行も原本から消す")
    ap.add_argument(UNVERIFIED, action="store_true", help="確かめの値の無い Excel（前の版で作ったもの）を、人が確かめたうえで取り込む")
    a = ap.parse_args(argv)
    if (a.apply_deletes or a.choose or a.prefer or a.accept_unverified_base) and LA.refuse(
            pathlib.Path(a.root), "wbs_sync.py の衝突の選択・行の削除・確かめの値の無い基準の受け入れ"):
        return 1
    return run(pathlib.Path(a.root), a.apply, a.prefer, a.choose, deletes=a.apply_deletes, unverified=a.accept_unverified_base)


if __name__ == "__main__":
    sys.exit(main())
