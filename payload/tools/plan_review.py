#!/usr/bin/env python3
"""plan_review — 計画の見直し（DOC-P21。原本は docs/00-project/plan-reviews.yaml と plan-baselines/v{N}.yaml）。

新規の PJ と追加開発で同じ入口を使う（追加開発は変更の番号を --change で渡す）。
  uv run python tools/plan_review.py init                                    # 記録の原本を置く
  uv run python tools/plan_review.py check                                   # 見直しの線・きっかけ・記録の欠けを一覧にする（エラーがあれば終了コード 1）
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-2 --reason "…"   # 今の計画の写しを取り、次の版の案を起こす
  uv run python tools/plan_review.py propose --trigger 変更 --change CR-002 --reason "…"
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-3 --reason "…" --keep   # 計画を変えないと残す（版は上げない）
  uv run python tools/plan_review.py propose --id 2                          # 起こした案の写しを、今の計画で取り直す（承認の前だけ）
  uv run python tools/plan_review.py approve 2 --side 発注元 --by 会議体か人 --on YYYY-MM-DD       # 人の承認を記録する
  uv run python tools/plan_review.py sign 2 --on YYYY-MM-DD                  # 変更契約の締結日を記録する

道具は、金額と日付を決めない（PJ 計画と見積の原本に人が書いた値を写すだけ）。承認も埋めない（人が承認した後に、その記録として打つ。
AI の判断で打たない）。差は原本に書かず、写しと写しから毎回出す。理由・ほかの案・決めてほしいこと・契約の変更の要否は人が書く。
版が基準になるのは、受託側と発注元が承認し、契約の変更が要るときは変更契約を締結した後である（変更管理台帳と同じ。モデル契約 第 33・37 条）。
承認した計画の写しを版ごとに 1 つ残すのは、commit の番号だけでは、浅い写しやマージの仕方で前の版が読めなくなるためである。

検査（番号と重さは CHECKS）。記録の原本が無い案件（見直しを始めていない案件）では何も見ない。
"""
from __future__ import annotations

import argparse
import copy
import datetime as dt
import functools
import hashlib
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import change_log as CL  # noqa: E402
import estimate as E  # noqa: E402
import lead_authority as LA  # noqa: E402
import source_yaml as yaml  # noqa: E402
import wbs_sheet as W  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402

FILE = "docs/00-project/plan-reviews.yaml"
COPIES = "docs/00-project/plan-baselines"
PHASES = "docs/00-project/phases.yaml"
FIRST = "契約"   # 第 1 版だけのきっかけ
TRIGGERS = ["フェーズの終わり", "変更", "遅れ", "範囲か体制の変化", "リスクか課題", "制度か方針"]
RESULTS = ["見直す", "変えない"]
CHANGE, KEEP = RESULTS
SIDES = {label: side for side, label in CL.APPROVALS}   # 受託側 → vendor・発注元 → client
PARTS = ["範囲", "日程", "費用", "体制", "リスク", "成果物の一覧"]
NOTED = ("範囲", "日程", "体制")   # 差の理由（notes）が要る所。費用は差の数、リスクは手当て、成果物は数え方が理由になる
LINES = {"delay_business_days": 10, "progress_ratio": 0.80, "progress_notice": 0.90, "notice_weeks": 2}
UNITS = {"screens": "画面", "functions": "機能", "reports": "帳票", "interfaces": "外部IF"}   # 1 件 1 冊の設計書（目録の each.of）→ 範囲の単位
AGREED = ("scope", "milestones", "cost", "staffing", "meetings", "documents")   # 承認を受ける中身（作業の細かい日付とリスクは入れない）
NO_STAFF = "人数は原本に無い"
SAME = "変わらない"
CHECKS = {   # 番号 → (重さ, 知らせること)。重さは spec_check と同じ（error は止める・warn は知らせる）
    "PV1": ("warn", "記入の欠けと、選べない値（始めの計画の承認が無い・差の理由が無い など）"),
    "PV2": ("error", "承認した版の写しが無いか、承認の後に変わった"),
    "PV3": ("error", "フェーズを承認したのに、計画を見直した記録が無い（変えない場合も残す）"),
    "PV4": ("warn", "日程か費用の変わる変更・範囲の数の変化があるのに、見直した記録が無い"),
    "PV5": ("warn", "見直しの線を越えた（遅れの営業日・進み具合の比）"),
    "PV6": ("warn", "進み具合の比が、知らせる線を続けて下回った"),
    "PV7": ("error", "承認した計画と金額・里程標・工数の合計のどれかが違うのに、新しい版の案が無い"),
    "PV7.小": ("warn", "承認した計画か、承認を待つ案と、今の計画が違う"),
    "PV8": ("error", "契約の変更が要るのに、締結の前に新しい計画を基準にした"),
    "PV9": ("warn", "計画の人数が、参画者の表か体制の表の備考と食い違う（どちらが正しいかは人が決める）"),
}
HEAD = """# 計画の見直しの記録（DOC-P21）。tools/plan_review.py が行と写しを作る。前の版の行と写し（plan-baselines/）は消さない。
# 理由・決めてほしいこと（asks）・差の理由（notes）・ほかの案（alternatives）・契約の変更の要否（contract_change）は人が書く。承認は人がし、approve で記録する。
# thresholds は見直しの線。始めの値であり、広い出典は無い（0.80 は実務の記事 1 社の例、ほかは例）。案件ごとに変えてよい。
#   delay_business_days: 里程標かフェーズの終わりが、承認した計画からこの営業日以上遅れたら見直す
#   progress_ratio: 今日までに終わるはずの作業の日数のうち終わった割合が、これを下回ったら見直す
#   progress_notice・notice_weeks: この割合をこの週の数だけ続けて下回ったら知らせる。見直しを起こした後も、この週の数を過ぎてまだ線を越えていれば、また知らせる
"""


# ---------------------------------------------------------------- 読む
_s, _date = CL._s, CL._date


@functools.lru_cache(maxsize=64)
def _read(path: pathlib.Path, stamp: int, size: int) -> dict:
    d = yaml.safe_load(path.read_text(encoding="utf-8"))
    return d if isinstance(d, dict) else {}


def _load(path: pathlib.Path | None) -> dict:
    """原本。変わらない間は 1 度だけ読む（1 回の確かめで同じ計画を何度も見るため）。返した物は書き換えない。"""
    if not path or not path.exists():
        return {}
    st = path.stat()
    return _read(path, st.st_mtime_ns, st.st_size)


def _rows(doc: dict, key: str) -> list[dict]:
    v = doc.get(key)
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _source(root: pathlib.Path, name: str) -> dict:
    return _load(E.find(root, name))


def reviews(root: pathlib.Path) -> list[dict]:
    return _rows(_load(root / FILE), "reviews")


def review(root: pathlib.Path, rid: str) -> dict:
    return next((r for r in reviews(root) if _s(r.get("id")) == _s(rid)), {})


def lines(root: pathlib.Path) -> dict:
    """見直しの線。書いていない値と数でない値は始めの値にする。"""
    mine = _load(root / FILE).get("thresholds")
    mine = mine if isinstance(mine, dict) else {}
    return {k: mine[k] if E.num(mine.get(k)) is not None else v for k, v in LINES.items()}


def copy_path(root: pathlib.Path, version) -> pathlib.Path:
    return root / COPIES / f"v{version}.yaml"


def copy_of(root: pathlib.Path, version) -> dict:
    return _load(copy_path(root, version)) if _s(version) else {}


def _digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()[:16] if path.exists() else ""


# ---------------------------------------------------------------- 承認の状態
def _both(r: dict) -> bool:
    return all(CL._approved(r, side) for side, _ in CL.APPROVALS)


def _unsigned(r: dict) -> bool:
    return _s(r.get("contract_change")) == "要" and not _s(r.get("contract_signed_on"))


def confirmed(r: dict) -> bool:
    """この見直しで計画が決まったか。版を上げる見直しは双方の承認（と変更契約の締結）、変えない見直しは受託側の PM の確認。"""
    if r.get("result") == KEEP:
        return CL._approved(r, "vendor")
    return _both(r) and _s(r.get("contract_change")) in CL.CONTRACT_CHANGES and not _unsigned(r)


def state(r: dict) -> str:
    if r.get("result") == KEEP:
        return KEEP if confirmed(r) else "確認待ち"
    return "承認済み" if confirmed(r) else "締結待ち" if _both(r) and _unsigned(r) else "承認待ち"


def _bases(root: pathlib.Path) -> list[dict]:
    """基準になった版の見直し（古い順）。"""
    got = [r for r in reviews(root) if r.get("result") != KEEP and _s(r.get("version")) and _s(r.get("based_on")) and confirmed(r)]
    return sorted(got, key=lambda r: int(r["version"]))


def baseline(root: pathlib.Path, first: bool = False) -> dict:
    """予定と実績を比べる元にする計画の写し（直近に承認した版。first は始めの版）。まだ無ければ空。"""
    got = _bases(root)
    return copy_of(root, got[0 if first else -1]["version"]) if got else {}


def _open(root: pathlib.Path) -> dict:
    """承認を待っている新しい版の案。"""
    return next((r for r in reviews(root) if r.get("result") != KEEP and _s(r.get("version")) and not confirmed(r)), {})


# ---------------------------------------------------------------- 今の計画を写す
def _phase_name(name: str) -> str:
    """工程の名前。長い括弧書き（すること）は落とす。"""
    return re.sub(r"（.*）$", "", name) if len(name) > 12 else name


def staffing(plan: dict) -> list[dict]:
    """計画の人数（plan.yaml の staffing。任意）。名で数えた行だけ。"""
    return [{"team": _s(r["team"]), "count": r["count"], "side": _s(r.get("side"))} for r in _rows(plan, "staffing") if not _staff_error(r)]


def _staff_error(r: dict) -> str:
    n = r.get("count")
    if not _s(r.get("team")):
        return "チームが無い"
    if not isinstance(n, int) or isinstance(n, bool) or n < 0:
        return "人数が数でない"
    return "" if _s(r.get("unit")) in ("", "名") else f"単位が「{_s(r.get('unit'))}」になっている（人数は名だけで持つ）"


def _documents(root: pathlib.Path) -> dict[str, str]:
    """この案件で作り、発注元に見せる成果物: {ID: 名前}。"""
    import tailor
    cat = tailor.annotate(root, copy.deepcopy(_load(root / "docs/documents.yaml")))
    gone = tailor.uncreated(cat)
    return {_s(d["id"]): _s(d.get("name")) for d in _rows(cat, "documents")
            if _s(d.get("id")) and _s(d["id"]) not in gone and not tailor.internal(d) and not d.get("supplement")}


def _leaves(plan: dict) -> list[dict]:
    """WBS の作業: [{phase: 工程の番号, start, end, done, actual_end}]（日付の決まった作業だけ）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    phases = W.phases_of(plan)
    number = {name: no for no, name, _, _ in phases}
    out = []
    for it in _rows(wbs, "items"):
        no = number.get(W.resolve_phase(it.get("phase"), phases)[0], _s(it.get("phase")))
        for lf in W.expand(it, wbs):
            if lf["start"] and lf["end"]:
                out.append({"phase": no, "start": lf["start"], "end": lf["end"], "done": lf["status"] == "完了", "actual_end": lf["actual_end"]})
    return out


def _holidays(plan: dict) -> set[dt.date]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    return {d for h in wbs.get("holidays") or [] if (d := W.to_date(h.get("date") if isinstance(h, dict) else h))}


def business_days(a: dt.date, b: dt.date, off: set[dt.date]) -> int:
    """a の次の日から b までの営業日の数（b が a より前なら 0）。"""
    return sum(1 for i in range(1, (b - a).days + 1) if (d := a + dt.timedelta(days=i)).weekday() < 5 and d not in off)


def _work_days(lf: dict, off: set[dt.date]) -> int:
    return max(1, business_days(lf["start"] - dt.timedelta(days=1), lf["end"], off))


def _friday(d: dt.date) -> dt.date:
    return d + dt.timedelta(days=(4 - d.weekday()) % 7)


def _planned_days(plan: dict) -> list[dict]:
    """週の終わり（金曜）までに終わるはずの作業の日数の累計。進み具合の比の元にする（作業を 1 件ずつは写さない）。"""
    off, by = _holidays(plan), {}
    for lf in _leaves(plan):
        by[_friday(lf["end"])] = by.get(_friday(lf["end"]), 0) + _work_days(lf, off)
    out, total = [], 0
    for week in sorted(by):
        total += by[week]
        out.append({"week": week.isoformat(), "days": total})
    return out


def _phase_leaves(plan: dict) -> dict[str, list[dict]]:
    """大日程のフェーズの名前 → その工程の作業。"""
    leaves, ms = _leaves(plan), plan.get("master_schedule")
    out = {}
    for p in _rows(ms if isinstance(ms, dict) else {}, "phases"):
        w = p.get("wbs")
        numbers = {_s(x) for x in (w if isinstance(w, list) else [w])}
        if got := [lf for lf in leaves if lf["phase"] in numbers]:
            out[_s(p.get("name"))] = got
    return out


def _work(root: pathlib.Path) -> dict[str, str]:
    """工数の合計の指紋（見積の行の合計と、WBS の行の合計）。変わったかだけを見分け、数は写しに書かない（金額と並ぶと単金が割り出せる）。
    WBS は、工数の無い行が残る間は合計が決まらないので持たない。"""
    plan, est = _source(root, "plan.yaml"), _source(root, "estimate.yaml")
    rows, missing, _ = E.wbs_efforts(plan)
    totals = {"estimate": sum(E.num(r.get("effort_days")) or 0 for r in _rows(est, "items")), "wbs": 0 if missing else sum(r["days"] for r in rows)}
    return {k: hashlib.sha256(f"{k}:{v:.2f}".encode()).hexdigest()[:16] for k, v in totals.items() if v}


def current(root: pathlib.Path) -> dict:
    """今の計画の写し。金額は工程ごとの合計だけを持ち、単金と工数は持たない（工数の合計は、変わったかを見分ける指紋だけ）。"""
    plan, est = _source(root, "plan.yaml"), _source(root, "estimate.yaml")
    cost: dict[str, int] = {}
    for r in E.plan_by_phase(est, plan):
        if r["amount"]:
            name = _phase_name(_s(r["name"]))
            cost[name] = cost.get(name, 0) + int(r["amount"])
    meetings = _rows(plan, "meetings") or _rows(_source(root, "stakeholders.yaml"), "meetings")
    return {
        "scope": {k: int(v) if v == int(v) else v for k, v in E.size_of(est).items()},
        "milestones": [{"name": _s(m.get("name")), "date": _s(m.get("date"))} for m in _rows(plan, "milestones")],
        "cost": [{"name": k, "amount": v} for k, v in cost.items()],
        "staffing": staffing(plan),
        "meetings": [{"name": _s(m.get("name")), "frequency": _s(m.get("frequency") or m.get("cadence"))} for m in meetings],
        "risks": [{k: _s(r.get(k)) for k in ("id", "text", "impact", "likelihood", "response")} for r in _rows(_source(root, "risks.yaml"), "items")
                  if r.get("kind") == "リスク" and _s(r.get("status")) not in ("完了", "取り下げ", "削除")],
        "documents": _documents(root),
        "phase_ends": [{"name": k, "end": max(lf["end"] for lf in v).isoformat()} for k, v in _phase_leaves(plan).items()],
        "planned_days": _planned_days(plan),
        "work": _work(root),
    }


# ---------------------------------------------------------------- 差
def _pairs(a: list[dict], b: list[dict], key: str) -> list[tuple[str, dict, dict]]:
    """後の並びの順に（前だけにある物は後ろに）、[(名前, 前の行, 後の行)]。"""
    left, right = {_s(r.get(key)): r for r in a}, {_s(r.get(key)): r for r in b}
    return [(k, left.get(k, {}), right.get(k, {})) for k in [*right, *(k for k in left if k not in right)]]


def _count(a, b, unit: str = "") -> str:
    return f"{b - a:+,}{' ' + unit if unit else ''}"


def _shift(a: str, b: str) -> str:
    """里程標の日付の動き。日付でない値（未定）は、変わったことだけを言う。"""
    x, y = _date(a), _date(b)
    if not a or not b:
        return "足した区切り" if b else "やめた区切り"
    if not x or not y:
        return "日付を変える"
    n = (y - x).days
    long = f"{abs(n) // 7} 週間" if n % 7 == 0 else f"{abs(n)} 日"
    return f"{long}{'遅らせる' if n > 0 else '早める'}"


def _yen(v: int) -> str:
    return f"{round(v / 1000):,}"


def _signed(v: int) -> str:
    return "0" if round(v / 1000) == 0 else f"{round(v / 1000):+,}"


def _listed(rows: list[tuple[str, str, str, str]], notes: dict[str, str]) -> list[list[str]]:
    """変わった行と、人が理由の行（notes）を置いた変わらない行だけを出す。"""
    out = []
    for name, a, b, moved in rows:
        if a != b or name in notes:
            why = notes.get(name, "")
            out.append([name, a, b, "。".join(x for x in (moved if a != b else SAME, why) if x)])
    return out


def _risk_cell(r: dict, both: bool) -> str:
    return f"発生の見込み {r['likelihood'] or '未定'}" + (f"・影響 {r['impact'] or '未定'}" if both else "")


def compare(a: dict, b: dict, r: dict | None = None) -> dict[str, list[list[str]]]:
    """2 つの写し（前・後）の差: {節: [[対象, 前, 後, 差と理由]]}。費用は千円。"""
    notes = {p: {_s(n.get("item")): _s(n.get("why")) for n in _rows(r or {}, "notes") if n.get("part") == p} for p in NOTED}
    out: dict[str, list[list[str]]] = {}
    sa, sb = a.get("scope") or {}, b.get("scope") or {}
    out["範囲"] = _listed([(k, _s(sa.get(k)) or "（無い）", _s(sb.get(k)) or "（無い）", _count(sa.get(k, 0), sb.get(k, 0))) for k in dict.fromkeys([*sb, *sa])],
                        notes["範囲"])
    out["日程"] = _listed([(k, _s(x.get("date")) or "（無い）", _s(y.get("date")) or "（無い）", _shift(_s(x.get("date")), _s(y.get("date"))))
                        for k, x, y in _pairs(a.get("milestones") or [], b.get("milestones") or [], "name")], notes["日程"])
    cost = [(k, x.get("amount", 0), y.get("amount", 0)) for k, x, y in _pairs(a.get("cost") or [], b.get("cost") or [], "name")]
    moved = [[k, _yen(x), _yen(y), _signed(y - x)] for k, x, y in cost if x != y]
    if cost:
        same, before, after = sum(x for _, x, y in cost if x == y), sum(x for _, x, _ in cost), sum(y for _, _, y in cost)
        moved += ([["変わらない工程の計", _yen(same), _yen(same), "0"]] if same else []) + [["合計", _yen(before), _yen(after), _signed(after - before)]]
    out["費用"] = moved or [["金額は原本に無い", "—", "—", "—"]]
    lack = "原本に無い"
    people = lambda x, src: f"{x['count']} 名" if x else "（無い）" if src.get("staffing") else lack   # noqa: E731
    staff = [(k, people(x, a), people(y, b), _count(x["count"], y["count"], "名") if x and y else "足したチーム" if y and a.get("staffing")
              else "やめたチーム" if x and b.get("staffing") else NO_STAFF) for k, x, y in _pairs(a.get("staffing") or [], b.get("staffing") or [], "team")]
    if not staff:
        staff = [("開発側の人数", lack, lack, NO_STAFF)]
        notes["体制"].setdefault("開発側の人数", "")
    team = _listed(staff, notes["体制"])
    if staff[0][3] == NO_STAFF and staff[0][1] == lack and staff[0][2] == lack:
        team = [["開発側の人数", lack, lack, NO_STAFF]]
    out["体制"] = team + _listed([(k, _s(x.get("frequency")) or "（無い）", _s(y.get("frequency")) or "（無い）", "回数を変える" if x and y else "足した会議" if y else "やめた会議")
                               for k, x, y in _pairs(a.get("meetings") or [], b.get("meetings") or [], "name")], notes["体制"])
    out["リスク"] = []
    for _, x, y in _pairs(a.get("risks") or [], b.get("risks") or [], "id"):
        both = bool(x and y) and x["impact"] != y["impact"]
        if not x or not y or both or x["likelihood"] != y["likelihood"]:
            out["リスク"].append([(y or x)["text"], _risk_cell(x, both) if x else "（無い）", _risk_cell(y, both) if y else "（終わった）", y.get("response", "") or "—"])
    out["成果物の一覧"] = _document_rows(a, b)
    return out


def _each() -> dict[str, str]:
    """1 件 1 冊で作る成果物: {文書の ID: 数える範囲の単位}（目録の each.of）。"""
    cat = _load(pathlib.Path(__file__).resolve().parents[1] / "docs/documents.yaml")
    return {_s(d.get("id")): UNITS[d["each"]["of"]] for d in _rows(cat, "documents")
            if isinstance(d.get("each"), dict) and d["each"].get("of") in UNITS}


def _document_rows(a: dict, b: dict) -> list[list[str]]:
    da, db, sa, sb = a.get("documents") or {}, b.get("documents") or {}, a.get("scope") or {}, b.get("scope") or {}
    out = []
    order = list(UNITS.values())
    for did, unit in sorted(_each().items(), key=lambda x: order.index(x[1])):
        x, y = sa.get(unit, 0) if did in da else 0, sb.get(unit, 0) if did in db else 0
        if did in da and did in db and x != y:
            out.append([db[did], f"{x} 冊", f"{y} 冊", f"{_count(x, y)}。{unit} 1 つに 1 冊"])
    plus, minus = [db[k] for k in db if k not in da], [da[k] for k in da if k not in db]
    if not plus and not minus:
        return out + [["作る成果物の種類", "—", "—", SAME]]
    why = "。".join(f"{w}: {'・'.join(x)}" for w, x in (("足す", plus), ("やめる", minus)) if x)
    return out + [["作る成果物の種類", f"{len(da)} 種", f"{len(db)} 種", why]]


def _before(root: pathlib.Path, r: dict) -> dict:
    """この版の前に基準だった版の見直し。"""
    if not _s(r.get("version")):
        return {}
    return next((x for x in reversed(_bases(root)) if int(x["version"]) < int(r["version"])), {})


def diff_of(root: pathlib.Path, rid: str) -> dict[str, list[list[str]]]:
    r = review(root, rid)
    return compare(copy_of(root, _before(root, r).get("version")), copy_of(root, r.get("version")), r)


def _moved(rows: list[list[str]]) -> bool:
    return any(x[1] != x[2] for x in rows)


def changed_parts(root: pathlib.Path, rid: str) -> list[str]:
    d = diff_of(root, rid)
    return [p for p in PARTS if _moved(d[p])]


def cost_change(root: pathlib.Path, rid: str) -> int:
    """費用の差（円）。"""
    r = review(root, rid)
    total = lambda c: sum(x["amount"] for x in c.get("cost") or [])   # noqa: E731
    return total(copy_of(root, r.get("version"))) - total(copy_of(root, _before(root, r).get("version")))


# ---------------------------------------------------------------- 遅れと進み具合
def late(root: pathlib.Path, today: dt.date, first: bool = False) -> dict[str, dict[str, int]]:
    """承認した計画からの遅れ（営業日）: {milestones: {名前: 日数}, phases: {名前: 日数}}。遅れの無い物は入れない。
    フェーズは、終わっていない作業が今日より前には終わらないとみて、分かる範囲の終わりを見込む。"""
    base, plan = baseline(root, first), _source(root, "plan.yaml")
    off, now = _holidays(plan), {_s(m.get("name")): _date(m.get("date")) for m in _rows(plan, "milestones")}
    out: dict[str, dict[str, int]] = {"milestones": {}, "phases": {}}
    for m in base.get("milestones") or []:
        a, b = _date(m["date"]), now.get(m["name"])
        if a and b and (n := business_days(a, b, off)):
            out["milestones"][m["name"]] = n
    have = _phase_leaves(plan)
    for p in base.get("phase_ends") or []:
        rest = have.get(p["name"]) or []
        if any(not lf["done"] for lf in rest):
            end = max(lf["actual_end"] or lf["end"] if lf["done"] else max(lf["end"], today) for lf in rest)
            if n := business_days(_date(p["end"]), end, off):
                out["phases"][p["name"]] = n
    return out


def progress(root: pathlib.Path, today: dt.date) -> float | None:
    """進み具合の比: 承認した計画で先の金曜までに終わるはずの作業の日数のうち、終わった作業の割合（終わっていない作業は 0 と数える）。
    分母は承認した計画の写しから取るので、終わりの日を後ろへずらしても良くならない。終わるはずの作業がまだ無ければ None。"""
    due = [x for x in baseline(root).get("planned_days") or [] if _date(x["week"]) <= today]
    if not due or not due[-1]["days"]:
        return None
    week, plan = today - dt.timedelta(days=(today.weekday() - 4) % 7), _source(root, "plan.yaml")
    off = _holidays(plan)
    done = sum(_work_days(lf, off) for lf in _leaves(plan)
               if lf["done"] and lf["end"] <= week and (lf["actual_end"] is None or lf["actual_end"] <= today))
    return done / due[-1]["days"]


# ---------------------------------------------------------------- 確かめる
def _counts(root: pathlib.Path) -> dict[str, int]:
    """要件の原本にある今の画面・機能などの数。"""
    return {k: n for k, (n, _) in E.count_sizes(_source(root, "functional-requirements.yaml")).items()}


def _check_rows(root: pathlib.Path) -> list[tuple[str, str]]:
    out = []
    if not _bases(root):
        out.append(("PV1", "始めの計画（第 1 版）を双方が承認した記録が無い。propose --trigger 契約 で写しを取り、承認の後に approve で記録する"))
    for r in reviews(root):
        at = f"見直し {_s(r.get('id'))}"
        for v, lab, values in ((r.get("trigger"), "きっかけ", [FIRST, *TRIGGERS]), (r.get("result"), "結果", RESULTS),
                               (r.get("contract_change"), "契約の変更の要否", ["", *CL.CONTRACT_CHANGES])):
            if _s(v) not in values:
                out.append(("PV1", f"{at}: {lab}「{_s(v)}」は選べる値（{'・'.join(x for x in values if x)}）に無い"))
        lack = [] if _s(r.get("reason")) else ["見直した理由"]
        if r.get("result") == CHANGE and r.get("trigger") != FIRST:
            lack += [] if _rows(r, "alternatives") else ["ほかの案"]
            have = {(n.get("part"), _s(n.get("item"))) for n in _rows(r, "notes") if _s(n.get("why"))}
            d = diff_of(root, _s(r.get("id")))
            lack += [f"{p}の「{x[0]}」の差の理由" for p in NOTED for x in d[p] if x[1] != x[2] and (p, x[0]) not in have]
        if lack:
            out.append(("PV1", f"{at}: {'・'.join(lack)}が無い"))
        if r.get("result") == CHANGE and confirmed(r) and not _s(r.get("based_on")):
            out.append(("PV1", f"{at}: 双方の承認がそろったのに、基準にした日が無い。承認は approve で記録する"))
        if _s(r.get("based_on")) and _unsigned(r):
            out.append(("PV8", f"{at}: 契約の変更が要るのに、変更契約の締結の前に第 {_s(r.get('version'))} 版を基準にしている"))
        if _s(r.get("copy_sha")) and _digest(p := copy_path(root, r.get("version"))) != _s(r["copy_sha"]):
            out.append(("PV2", f"{at}: 承認した第 {_s(r.get('version'))} 版の写し（{COPIES}/{p.name}）が"
                               f"{'承認の後に変わっている' if p.exists() else '無い'}。前の版は変えずに残す"))
    return out


def _check_triggers(root: pathlib.Path, base: dict) -> list[tuple[str, str]]:
    out, rows = [], reviews(root)
    start = _date(_bases(root)[0].get("based_on"))
    seen = {_s(x) for r in rows if r.get("trigger") == TRIGGERS[0] for x in r.get("refs") or []}
    for p in _rows(_load(root / PHASES), "phases"):
        on = _date(p.get("approved_on"))
        if p.get("status") == "承認済" and _s(p.get("id")) not in seen and not (on and start and on < start):
            out.append(("PV3", f"{_s(p.get('id'))} {_s(p.get('name'))} を承認したのに、計画を見直した記録が無い。変えない場合も propose --keep で残す"))
    known = {_s(x) for r in rows for x in r.get("changes") or []}
    for c in CL.load(root):
        moved = [lab for k, lab in (("schedule_effect", "日程"), ("cost_effect", "費用")) if _s(CL._impact(c).get(k)) == "有"]
        going = _s(c.get("decision")) == "承認" or any(CL._approved(c, side) for side, _ in CL.APPROVALS)
        if moved and going and _s(c.get("decision")) != "却下" and _s(c.get("id")) not in known:
            out.append(("PV4", f"{_s(c.get('id'))}: {'と'.join(moved)}が変わる変更なのに、計画を見直した記録が無い"))
    now, was = _counts(root), base.get("scope") or {}
    moved = [f"{k} {was[k]} → {n}" for k, n in now.items() if k in was and n != was[k]]
    if moved and not any(r.get("trigger") != FIRST and r.get("seen") == now for r in rows):
        out.append(("PV4", f"範囲の数が、承認した計画の前提と違う（{'・'.join(moved)}）のに、計画を見直した記録が無い"))
    return out


def fresh(root: pathlib.Path, today: dt.date) -> bool:
    """起こしたばかりの見直しがあるか（始めの計画は除く）。ある間は、線を越えたことを重ねて知らせない。"""
    wait = dt.timedelta(weeks=lines(root)["notice_weeks"])
    return any(r.get("trigger") != FIRST and (d := _date(r.get("raised_on"))) and dt.timedelta() <= today - d <= wait for r in reviews(root))


def crossed(root: pathlib.Path, today: dt.date) -> list[tuple[str, str]]:
    """越えている見直しの線（PV5）と、続けて下回っている知らせる線（PV6）。"""
    th, out = lines(root), []
    over = [f"{k} {n} 営業日" for part in late(root, today).values() for k, n in part.items() if n >= th["delay_business_days"]]
    if over:
        out.append(("PV5", f"承認した計画から {th['delay_business_days']} 営業日以上遅れる見込み（{'・'.join(over)}）"))
    ratio = progress(root, today)
    if ratio is not None and round(ratio, 4) < th["progress_ratio"]:
        out.append(("PV5", f"進み具合の比が {ratio:.2f} で、見直しの線 {th['progress_ratio']:.2f} を下回った"))
    past = [progress(root, today - dt.timedelta(weeks=i)) for i in range(max(1, int(th["notice_weeks"])))]
    if all(x is not None and round(x, 4) < th["progress_notice"] for x in past):
        out.append(("PV6", f"進み具合の比が {len(past)} 週続けて {th['progress_notice']:.2f} を下回っている（{' → '.join(f'{x:.2f}' for x in reversed(past))}）"))
    return out


def _work_moved(root: pathlib.Path, ref: dict, now: dict) -> bool:
    """工数の合計が、承認した計画（その後に「変えない」と確かめた見直しがあれば、その時点）と違うか。どちらかに無い合計は比べない。"""
    rows = reviews(root)
    at = next((i for i, r in enumerate(rows) if _s(r.get("version")) == _s(ref.get("version"))), 0)
    was = next((r["work"] for r in reversed(rows[at + 1:]) if r.get("result") == KEEP and confirmed(r) and r.get("work")), ref.get("work") or {})
    return any(was[k] != v for k, v in now["work"].items() if k in was)


def _check_drift(root: pathlib.Path, base: dict) -> list[tuple[str, str]]:
    import tailor
    now, wait = current(root), _open(root)
    ref = copy_of(root, wait.get("version")) if wait else base
    # 目録の同期で増えただけの成果物は、人が作ると決める（テーラリング）までは計画の違いに数えない
    chosen = {did for did, row in tailor.rows(_load(root / tailor.FILE), "items", "doc").items() if tailor.decided(row)}
    now["documents"] = {k: v for k, v in now["documents"].items() if k in (ref.get("documents") or {}) or k in chosen}
    moved = [k for k in AGREED if (ref.get(k) or None) != (now[k] or None)]
    if _work_moved(root, ref, now):
        moved.append("work")
    if not moved:
        return []
    names = dict(zip((*AGREED, "work"), ("範囲", "里程標", "金額", "人数", "会議体", "成果物の一覧", "工数の合計")))
    what = "・".join(names[k] for k in moved)
    if wait:
        return [("PV7.小", f"第 {wait['version']} 版の案を出した後に、計画が変わった（{what}）。propose --id {_s(wait['id'])} で写しを取り直す")]
    code = "PV7" if {"milestones", "cost", "work"} & set(moved) else "PV7.小"
    return [(code, f"承認した計画（第 {base['version']} 版）と今の計画が違う（{what}）。propose で新しい版の案を起こす")]


def _check_staffing(root: pathlib.Path) -> list[tuple[str, str]]:
    plan, out = _source(root, "plan.yaml"), []
    out += [("PV1", f"計画の人数（staffing）の「{_s(r.get('team')) or '名前なし'}」: {why}") for r in _rows(plan, "staffing") if (why := _staff_error(r))]
    people = _rows(_source(root, "stakeholders.yaml"), "items")
    for r in staffing(plan):
        team = re.sub(r"（.*）$", "", r["team"])
        others = [("体制の表の備考", int(n)) for t in _rows(plan, "team")
                  for n in re.findall(re.escape(team) + r"[^、。・\d]{0,4}(\d+) ?名", _s(t.get("note")))]
        others += [("参画者の表", int(p["count"])) for p in people if E.num(p.get("count")) is not None and team in (_s(p.get("role")), _s(p.get("name")))]
        if bad := [f"{where} {n} 名" for where, n in others if n != r["count"]]:
            out.append(("PV9", f"「{r['team']}」の人数が食い違う: 計画の人数 {r['count']} 名・{'・'.join(bad)}。どちらが正しいかを人が決めて直す"))
    return out


def check(root: pathlib.Path, today: dt.date | None = None) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。記録の原本が無ければ空。"""
    if not (root / FILE).exists():
        return []
    today = today or dt.date.today()
    found, base = _check_rows(root) + _check_staffing(root), baseline(root)
    if base:
        found += _check_triggers(root, base) + ([] if fresh(root, today) else crossed(root, today)) + _check_drift(root, base)
    return [(CHECKS[code][0], code, msg) for code, msg in found]


# ---------------------------------------------------------------- 書く
def _dump(d: dict) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)


def _no(msg: str) -> int:
    print(msg)
    return 1


def init(root: pathlib.Path) -> int:
    path = root / FILE
    if path.exists():
        print(f"init: {FILE} はもうある（変えない）")
        return 0
    meta = {"title": "計画の見直し", "renders_to": [{"doc": "DOC-P21", "part": "1"}, {"doc": "DOC-P21", "part": "2"}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEAD + _dump({"meta": meta, "thresholds": LINES, "reviews": []}), encoding="utf-8")
    print(f"init: {FILE} を置いた。始めの計画は propose --trigger {FIRST} で写しを取る")
    return 0


def _save(root: pathlib.Path, text: str) -> None:
    yaml.safe_load(text)   # 壊していないか
    (root / FILE).write_text(text.rstrip("\n") + "\n", encoding="utf-8")


def _write_copy(root: pathlib.Path, version: int, now: dict, today: dt.date) -> None:
    path = copy_path(root, version)
    path.parent.mkdir(parents=True, exist_ok=True)
    head = f"# 計画の第 {version} 版の写し（tools/plan_review.py が PJ 計画と見積の原本から取る）。手で直さない。承認の後は変えずに残す。\n"
    path.write_text(head + _dump({"version": version, "taken_on": today.isoformat(), **now}), encoding="utf-8")


def propose(root: pathlib.Path, trigger: str = "", refs=(), changes=(), reason: str = "", keep: bool = False,
            today: dt.date | None = None, rid: str = "") -> int:
    """見直しを起こす。版を上げる見直しは、今の計画の写しも取る。rid は起こした案の写しの取り直し。"""
    today = today or dt.date.today()
    if not (root / FILE).exists():
        return _no("propose: 記録の原本が無い。先に init を打つ")
    if rid:
        r = review(root, rid)
        if not r or r.get("result") == KEEP:
            return _no(f"propose: 写しを取り直せる見直し {rid} が無い")
        if any(_s(r.get(f"approved_{side}_{k}")) for side, _ in CL.APPROVALS for k in ("by", "on")) or _s(r.get("based_on")):
            return _no(f"propose: 見直し {rid} にはもう承認の記録がある。承認を受けた中身を変えないため、写しは取り直さない（変えるなら承認する人に戻す）")
        _write_copy(root, r["version"], current(root), today)
        text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"raised_on": today.isoformat(), "seen": _counts(root), "work": _work(root)})
        _save(root, text)
        print(f"propose: 第 {r['version']} 版の案の写しを取り直した")
        return 0
    rows = reviews(root)
    allowed = [FIRST] if not rows else TRIGGERS
    if trigger not in allowed:
        return _no(f"propose: きっかけ「{trigger}」は選べない（{'・'.join(allowed)}）")
    if not _s(reason):
        return _no("propose: 見直した理由（--reason）が要る")
    if not keep and (wait := _open(root)):
        return _no(f"propose: 第 {wait['version']} 版の案が承認を待っている。直すなら propose --id {_s(wait['id'])} で写しを取り直す")
    version = "" if keep else max([int(r["version"]) for r in rows if _s(r.get("version"))], default=0) + 1
    now = current(root)
    row = {"id": str(max([int(r["id"]) for r in rows if _s(r.get("id")).isdigit()], default=0) + 1), "version": version, "trigger": trigger,
           "refs": list(refs), "changes": list(changes), "raised_on": today.isoformat(), "reason": reason, "result": KEEP if keep else CHANGE,
           "asks": [], "notes": [], "alternatives": [], "meeting": "",
           **{f"approved_{side}_{k}": "" for side, _ in CL.APPROVALS for k in ("by", "on")},
           "contract_change": "", "contract_signed_on": "", "based_on": "", "copy_sha": "", "seen": _counts(root), "work": now["work"]}
    if not keep and rows:   # 理由を書く行を先に置く（理由は人が書く）
        d = compare(baseline(root), now)
        row["notes"] = [{"part": p, "item": x[0], "why": ""} for p in NOTED for x in d[p] if x[1] != x[2]]
    text = (root / FILE).read_text(encoding="utf-8")
    text = append_rows(text, "reviews", [row]) if rows else re.sub(r"(?m)^reviews:.*$", lambda _: _dump({"reviews": [row]}).rstrip("\n"), text)
    if not keep:
        _write_copy(root, version, now, today)
    _save(root, text)
    print(f"propose: 見直し {row['id']} を起こした（{'計画は変えない' if keep else f'第 {version} 版の案。{COPIES}/v{version}.yaml に写しを取った'}）。"
          "差の理由・ほかの案・契約の変更の要否を書いてから、承認を受ける")
    return 0


def _finish(root: pathlib.Path, rid: str) -> None:
    """双方の承認（と締結）がそろったら、その版を予定と実績を比べる元にする。"""
    r = review(root, rid)
    if r.get("result") == KEEP or not confirmed(r) or _s(r.get("based_on")):
        print(f"見直し {rid} の状態: {state(r)}")
        return
    on = max(_s(r.get(k)) for k in ("approved_vendor_on", "approved_client_on", "contract_signed_on"))
    text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"based_on": on, "copy_sha": _digest(copy_path(root, r["version"]))})
    _save(root, text)
    print(f"見直し {rid}: 第 {r['version']} 版が、予定と実績を比べる元になった（{on}）。前の版の写しは残してある")


def approve(root: pathlib.Path, rid: str, side: str, by: str, on: str) -> int:
    """人の承認を記録する。承認した人も日も、道具は埋めない。"""
    r = review(root, rid)
    if not r:
        return _no(f"approve: 見直し {rid} が無い")
    if side not in SIDES or not _s(by) or not _date(on):
        return _no("approve: 承認した側（受託側・発注元）・人か会議体（--by）・日（--on YYYY-MM-DD）が要る")
    if CL._approved(r, SIDES[side]):
        return _no(f"approve: 見直し {rid} の{side}の承認はもう記録してある")
    if r.get("result") == CHANGE:
        if _s(r.get("contract_change")) not in CL.CONTRACT_CHANGES:
            return _no("approve: 契約の変更の要否（contract_change: 要・不要）を、先に人が決めて書く")
        kept, now = copy_of(root, r.get("version")), current(root)
        if any((kept.get(k) or None) != (now[k] or None) for k in AGREED):
            return _no(f"approve: 案を出した後に計画が変わっている。propose --id {rid} で写しを取り直し、変わった計画で承認を受ける")
    fields = {f"approved_{SIDES[side]}_by": by, f"approved_{SIDES[side]}_on": _date(on).isoformat()}
    _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), fields))
    _finish(root, rid)
    return 0


def sign(root: pathlib.Path, rid: str, on: str) -> int:
    """変更契約の締結日を記録する。"""
    r = review(root, rid)
    if not r or _s(r.get("contract_change")) != "要" or not _date(on):
        return _no("sign: 契約の変更が「要」の見直しの番号と、締結の日（--on YYYY-MM-DD）が要る")
    _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"contract_signed_on": _date(on).isoformat()}))
    _finish(root, rid)
    return 0


# ---------------------------------------------------------------- Excel（render.py から）
SHEETS = {"範囲": "対象", "日程": "区切り", "費用": "工程", "体制": "チーム", "リスク": "起きうること", "成果物の一覧": "成果物"}   # 節 → 2 列目の見出し
LIST_COLS = [("版", 8, "short"), ("きっかけ", 30, "text"), ("変わった物", 50, "text"), ("受託側の承認", 18, "text"), ("発注元の承認", 18, "text"), ("状態", 14, "short")]
PAGES = 2   # 差の 1 枚が収まる頁の数


def _cause(root: pathlib.Path, r: dict) -> str:
    """きっかけの言い方。フェーズの終わりはフェーズの名前、変更は変更管理の番号を添える。"""
    if r.get("trigger") == TRIGGERS[0]:
        names = {_s(p.get("id")): _s(p.get("name")) for p in _rows(_source(root, "plan.yaml").get("master_schedule") or {}, "phases")}
        return "・".join(names.get(x, x) for x in map(_s, r.get("refs") or [])) + "の終わり"
    ids = [_s(x) for x in [*(r.get("changes") or []), *(r.get("refs") or [])]]
    return _s(r.get("trigger")) + (f"（{'・'.join(ids)}）" if ids else "")


def _table(label: str, prefix: str, heads: list[str], rows: list[list[str]], numbers: list[str] | None = None) -> tuple[str, list]:
    """anchor_sheet の 1 節。行の頭に番号（範囲 1 など）を付ける。中身が無い節は「—」の行にする。"""
    cells = lambda v: [(j, j, [_s(x) or ""]) for j, x in enumerate(v, 2)]   # noqa: E731
    numbers = numbers or [f"{prefix} {i}" for i in range(1, len(rows) + 1)]
    body = [[n, *r] for n, r in zip(numbers, rows)] or [[f"{prefix} —", *["—"] * (len(heads) - 1)]]
    return label, [("head", cells(heads))] + [("", cells(x)) for x in body]


def _groups(root: pathlib.Path, r: dict) -> list[tuple[str, list]]:
    """差の 1 枚の節（了承済みの見本の並び）。"""
    old, rid, ver = _before(root, r), _s(r.get("id")), r["version"]
    line = lambda label, text: (label, [("", [(2, 6, [text])])])   # noqa: E731
    how = "契約" if old.get("trigger") == FIRST else f"{_cause(root, old)}の見直し"
    now = f"{_s(r.get('based_on'))} に承認" if _s(r.get("based_on")) else "この案"
    money = f"{_yen(cost_change(root, rid))}（千円）"
    out = [line("見直しのきっかけ", f"{_cause(root, r)}。{_s(r.get('reason')).rstrip('。')}。"),
           line("比べる計画", f"前: 第 {old['version']} 版（{_s(old.get('based_on'))} に{how}で承認）。後: 第 {ver} 版（{now}）。第 {old['version']} 版は消さずに残す。" if old
                else f"前: 承認した版が無い。後: 第 {ver} 版（{now}）。"),
           _table("決めてほしいこと", "確認", ["番号", "決めること", "開発側の案", "選ばないと", "期限"],
                  [[_s(x.get(k)).replace("{費用の差}", money) for k in ("ask", "proposal", "otherwise", "due")] for x in _rows(r, "asks")])]
    diff = diff_of(root, rid)
    for part, head in SHEETS.items():
        rows, no = diff[part], part.split("の")[0]
        if part == "費用":
            nums = [f"費用 {i}" for i in range(1, len(rows) + 1)]
            if rows[-1][0] == "合計":
                nums[-1], rows = "合計", [*rows[:-1], ["税抜", *rows[-1][1:]]]
            out.append(_table(MONEY, no, ["番号", head, "前（千円）", "後（千円）", "差（千円）"], rows, nums))
        else:
            out.append(_table(part, no, ["番号", head, "前", "後", "手当て" if part == "リスク" else "差と理由"], rows or [[SAME, "—", "—", "—"]], None if rows else [f"{no} —"]))
    others = [[_s(x.get("plan")), ("" if x.get("cost_diff") in (None, "") else _signed(int(x["cost_diff"]))) + (f"（{_s(x['cost_note'])}）" if _s(x.get("cost_note")) else "") or "—",
               _s(x.get("go_live")) or "—", _s(x.get("why_not"))] for x in _rows(r, "alternatives")]
    out.append(_table("ほかの案", "案", ["番号", "案", "費用の差（千円）", "稼働の日", "選ばなかった理由"], others, [f"案 {chr(ord('B') + i)}" for i in range(len(others))]))
    contract = _s(r.get("contract_change")) or "（決めていない）"
    if contract == "要":
        signed = _s(r.get("contract_signed_on"))
        contract = f"要（変更契約の締結日:{' ' + signed if signed else '　　　　　'}）"
    meet = _s(r.get("meeting"))
    out.append(_table("承認", "承認", ["番号", "承認する側", "承認した人", "承認した日", "契約の変更"],
                      [[label + (f"（{meet}）" if side == "client" and meet else ""), _s(r.get(f"approved_{side}_by")), _s(r.get(f"approved_{side}_on")),
                        contract if side == "vendor" else "同上"] for side, label in CL.APPROVALS]))
    return out


MONEY = "費用\n（単位：千円）"


def build(data: dict, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "", root: pathlib.Path | None = None) -> list[str]:
    """計画の見直しの Excel（表紙・見直しの一覧・版ごとの差）。始めの計画と、計画を変えない見直しは一覧だけに出す。"""
    import anchor_sheet
    import design_books as DB
    root = pathlib.Path(root) if root else pathlib.Path(__file__).resolve().parents[1]
    rows = _rows(data.get("plan-reviews") or {}, "reviews")
    if not rows:
        return ["計画の見直し: 見直しの記録が無い（tools/plan_review.py init と propose。作らなかった）"]
    parts = {_s(p.get("part")): p for p in _rows(d, "parts")}
    about = [("目的", _s(d.get("purpose"))), ("読む人", "・".join(_s(x.get("who")) for x in _rows(d, "readers")))]   # 了承済みの見本の表紙
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", d["name"]), ("版", ver), ("更新日", today)], about, "")
    listed = []
    for r in rows:
        keep, first = r.get("result") == KEEP, r.get("trigger") == FIRST
        moved = f"{KEEP}（{_s(r.get('reason'))}）" if keep else "始めの計画" if first else "・".join(changed_parts(root, _s(r.get("id")))) or SAME
        listed.append(["—" if keep else f"第 {r.get('version')} 版", FIRST if first else _cause(root, r), moved,
                       _s(r.get("approved_vendor_on")), _s(r.get("approved_client_on")), state(r)])
    bk.table(parts["1"]["name"], parts["1"]["lead"], LIST_COLS, listed)
    out = []
    for r in rows:
        if r.get("result") == KEEP or r.get("trigger") == FIRST or not _s(r.get("version")):
            continue
        title = f"第 {r['version']} 版の差"
        ws = anchor_sheet.add_table(bk, title, parts["2"]["lead"].replace("この版", f"第 {r['version']} 版"), f"{d['name']} 第 {r['version']} 版", _groups(root, r),
                                    "review", {MONEY: (4, 5, 6)})
        if len(ws.row_breaks.brk) >= PAGES:
            out.append(f"計画の見直し: {title}が {PAGES} 頁に入らない（{len(ws.row_breaks.brk) + 1} 頁）。決めてほしいこと・理由・ほかの案を短くする")
    bk.finish(path, today, "本表は PJ 計画と見積の記録から作った。")
    return out


def _show(root: pathlib.Path, today: dt.date) -> int:
    if not (root / FILE).exists():
        print(f"check: 記録の原本 {FILE} が無い（計画の見直しを始めていない）。init で置く")
        return 0
    res = check(root, today)
    for lv, code, msg in res:
        print(f"{'エラー' if lv == 'error' else '警告'} {code} {msg}")
    ratio = progress(root, today)
    print(f"進み具合の比: {'まだ出せない' if ratio is None else f'{ratio:.2f}'}")
    for lab, first in (("直近に承認した計画から", False), ("始めの計画から", True)):
        lag = [f"{k} {n} 営業日" for part in late(root, today, first).values() for k, n in part.items()]
        print(f"{lab}の遅れ: {'・'.join(lag) or '無い'}")
    print(f"check: 見直し {len(reviews(root))} 件。エラー {sum(x[0] == 'error' for x in res)}・警告 {sum(x[0] == 'warn' for x in res)}")
    return 1 if any(x[0] == "error" for x in res) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "check", "propose", "approve", "sign"])
    ap.add_argument("review", nargs="?", default="", help="見直しの番号（approve・sign）")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--today", default="", help="確かめる日（YYYY-MM-DD。無ければ今日）")
    ap.add_argument("--trigger", default="", help="・".join([FIRST, *TRIGGERS]))
    ap.add_argument("--ref", action="append", default=[], help="きっかけの元の番号（フェーズ・リスク・決定など）")
    ap.add_argument("--change", action="append", default=[], help="変更管理台帳の番号（追加開発・変更のとき）")
    ap.add_argument("--reason", default="")
    ap.add_argument("--keep", action="store_true", help="計画を変えないと残す")
    ap.add_argument("--id", default="", help="写しを取り直す見直しの番号")
    ap.add_argument("--side", default="", help="・".join(SIDES))
    ap.add_argument("--by", default="")
    ap.add_argument("--on", default="")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    today = _date(a.today) or dt.date.today()
    if a.cmd in ("approve", "sign") and LA.refuse(root, f"plan_review.py {a.cmd}"):
        return 1
    if a.cmd == "init":
        return init(root)
    if a.cmd == "check":
        return _show(root, today)
    if a.cmd == "propose":
        return propose(root, a.trigger, a.ref, a.change, a.reason, a.keep, today, a.id)
    if not (root / FILE).exists():
        return _no(f"{a.cmd}: 記録の原本 {FILE} が無い")
    return approve(root, a.review, a.side, a.by, a.on) if a.cmd == "approve" else sign(root, a.review, a.on)


if __name__ == "__main__":
    sys.exit(main())
