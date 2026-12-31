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
  uv run python tools/plan_review.py drop --work 印 --by 会議体か人 --on YYYY-MM-DD --change CR-002（か --reason "…"）   # わざと減らした作業を、遅れの数え方から外す
  uv run python tools/plan_review.py withdraw 2 --by 会議体か人 --on YYYY-MM-DD --reason "…"        # 断られた案・承認の途中で変える案を取り下げる（記録は残る）

道具は、金額と日付を決めない（PJ 計画と見積の原本に人が書いた値を写すだけ）。承認も埋めない（人が承認した後に、その記録として打つ。
AI の判断で打たない）。差は原本に書かず、写しと写しから毎回出す。理由・ほかの案・決めてほしいこと・契約の変更の要否は人が書く。
版が基準になるのは、受託側と発注元が承認し、契約の変更が要るときは変更契約を締結した後である（変更管理台帳と同じ。モデル契約 第 33・37 条）。
承認した計画の写しを版ごとに 1 つ残すのは、commit の番号だけでは、浅い写しやマージの仕方で前の版が読めなくなるためである。

遅れは、今の計画の書き方に頼らず、承認した計画の作業を 1 件ずつたどって数える（_trace）。たどれない作業（消した・名前を変えた・分けた）があれば、遅れていないとは言わない。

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
    "PV2": ("error", "承認した版の写しが無いか、承認の後に変わった（承認の欄が消えた場合も）"),
    "PV3": ("error", "フェーズを承認したのに、計画を見直した記録が無い（変えない場合も残す）"),
    "PV4": ("warn", "日程か費用の変わる変更・範囲の数の変化があるのに、見直した記録が無い"),
    "PV5": ("warn", "見直しの線を越えた（遅れの営業日・進み具合の比）"),
    "PV6": ("warn", "進み具合の比が、知らせる線を続けて下回った"),
    "PV7": ("error", "承認した計画と金額・里程標・工数の合計のどれかが違うのに、新しい版の案が無い（待つ案と違う場合も）"),
    "PV7.小": ("warn", "承認した計画か、承認を待つ案と、今の計画が違う（承認した計画の作業か区切りが今の計画に見つからず、遅れを確かめられない場合も）"),
    "PV8": ("error", "契約の変更が要るのに、締結の前に新しい計画を基準にした"),
    "PV9": ("warn", "計画の人数が、参画者の表か体制の表の備考と食い違う（どちらが正しいかは人が決める）"),
}
HEAD = """# 計画の見直しの記録（DOC-P21）。tools/plan_review.py が行と写しを作る。前の版の行と写し（plan-baselines/）は消さない。
# 理由・決めてほしいこと（asks）・差の理由（notes）・ほかの案（alternatives）・契約の変更の要否（contract_change）は人が書く。承認は人がし、approve で記録する。
# 断られた案・承認の途中で変える案は、withdraw で取り下げてから新しい案を起こす（行と写しは残り、版の番号は使い回さない）。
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
    return [r for r in _rows(_load(root / FILE), "reviews") if not _sample(r)]


def _sample(r: dict) -> bool:
    """空の原本（templates/blank/）の例の行か。写して始めた案件で、起こした見直しに数えない。"""
    return _s(r.get("trigger")).startswith("ここに") and _s(r.get("reason")).startswith("ここに")


def live(root: pathlib.Path) -> list[dict]:
    """取り下げていない見直し。見直した記録があるかは、これで見る。"""
    return [r for r in reviews(root) if not withdrawn(r)]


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
WITHDRAWN = "取り下げ"
SHOWN = 30   # check に印を出す作業の数


def withdrawn(r: dict) -> bool:
    return any(_s(r.get(f"withdrawn_{k}")) for k in ("by", "on", "reason"))


def _both(r: dict) -> bool:
    return all(CL._approved(r, side) for side, _ in CL.APPROVALS)


def _unsigned(r: dict) -> bool:
    return _s(r.get("contract_change")) == "要" and not _s(r.get("contract_signed_on"))


def confirmed(r: dict) -> bool:
    """この見直しで計画が決まったか。版を上げる見直しは双方の承認（と変更契約の締結）、変えない見直しは受託側の PM の確認。"""
    if withdrawn(r):
        return False
    if r.get("result") == KEEP:
        return CL._approved(r, "vendor")
    return _both(r) and _s(r.get("contract_change")) in CL.CONTRACT_CHANGES and not _unsigned(r)


def state(r: dict) -> str:
    if withdrawn(r):
        return WITHDRAWN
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
    return next((r for r in live(root) if r.get("result") != KEEP and _s(r.get("version")) and not confirmed(r)), {})


def _signed_by(r: dict) -> bool:
    """どちらかの側の承認の記録があるか。"""
    return any(_s(r.get(f"approved_{side}_{k}")) for side, _ in CL.APPROVALS for k in ("by", "on"))


def _again(r: dict) -> str:
    """承認を待つ案を変えるときに、次に打つ物。どちらかが承認した案は、取り下げて新しい案を出す（受けた承認の中身を変えない）。"""
    rid = _s(r.get("id"))
    if not _signed_by(r):
        return f"propose --id {rid} で写しを取り直す（案をやめるなら withdraw {rid} --by 人か会議体 --on YYYY-MM-DD --reason 理由）"
    return (f"もう承認の記録があるので、次の 2 つを順に打つ: plan_review.py withdraw {rid} --by 人か会議体 --on YYYY-MM-DD --reason 理由 → {_renew(r)}。"
            "前の承認は記録に残り、新しい案には引き継がない（書いた理由・ほかの案・決めてほしいことは引き継ぐ）")


def _renew(r: dict) -> str:
    refs = "".join(f" --{opt} {_s(x)}" for opt, key in (("ref", "refs"), ("change", "changes")) for x in r.get(key) or [])
    return f"plan_review.py propose --trigger {_s(r.get('trigger'))}{refs} --reason 理由"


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
    """WBS の作業: [{phase: 大日程のフェーズの名前（大日程に無い工程は、工程の名前）, name: 名前の並び, start, end, done, actual_end}]（日付の決まった作業だけ）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    phases = W.phases_of(plan)
    number, names = {name: no for no, name, _, _ in phases}, {no: name for no, name, _, _ in phases}
    ms = plan.get("master_schedule")
    for p in reversed(_rows(ms if isinstance(ms, dict) else {}, "phases")):   # 2 つのフェーズに書いた工程は、先のフェーズに入れる
        w = p.get("wbs")
        names |= {_s(x): _s(p.get("name")) for x in (w if isinstance(w, list) else [w])}
    out = []
    for it in _rows(wbs, "items"):
        no = number.get(W.resolve_phase(it.get("phase"), phases)[0], _s(it.get("phase")))
        for lf in W.expand(it, wbs):
            if lf["start"] and lf["end"]:
                out.append({"phase": names.get(no, no), "name": [*(_s(it.get(k)) for k in ("area", "scope", "task", "deliverable")), _s(lf["step"])], "start": lf["start"], "end": lf["end"], "done": lf["status"] == "完了", "actual_end": lf["actual_end"]})
    return out


def _holidays(plan: dict) -> set[dt.date]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    return {d for h in wbs.get("holidays") or [] if (d := W.to_date(h.get("date") if isinstance(h, dict) else h))}


def business_days(a: dt.date, b: dt.date, off: set[dt.date]) -> int:
    """a の次の日から b までの営業日の数（b が a より前なら 0）。"""
    return sum(1 for i in range(1, (b - a).days + 1) if (d := a + dt.timedelta(days=i)).weekday() < 5 and d not in off)


def _work_days(lf: dict, off: set[dt.date]) -> int:
    return max(1, business_days(lf["start"] - dt.timedelta(days=1), lf["end"], off))


@functools.lru_cache(maxsize=8)
def _keyed_at(path: pathlib.Path, stamp: int, size: int) -> list[tuple[str, dict]]:
    return _keyed(_load(path))


def _now(root: pathlib.Path) -> list[tuple[str, dict]]:
    """今の計画の作業。計画が変わらない間は 1 度だけほどく（1 回の確かめで何度もたどるため）。返した物は書き換えない。"""
    path = E.find(root, "plan.yaml")
    if not path or not path.exists():
        return []
    st = path.stat()
    return _keyed_at(path, st.st_mtime_ns, st.st_size)


def _works(plan: dict) -> dict[str, list]:
    """作業ごとの終わりの日・日数・フェーズ: {同じ作業かを見分ける印: [終わりの日, 日数, フェーズの名前]}。遅れと進み具合の元にする。印は範囲・成果物・作業の名前から作る
    （工程の番号は、段を切り直すと中身が同じでも変わるので入れない）。"""
    off, out = _holidays(plan), {}
    for key, lf in _keyed(plan):
        out[key] = [lf["end"].isoformat(), _work_days(lf, off), lf["phase"]]
    return out


def _keyed(plan: dict) -> list[tuple[str, dict]]:
    """[(作業の印, 作業)]。同じ名前の作業は、出た順の番号で分ける。"""
    out, seen = [], {}
    for lf in _leaves(plan):
        key = hashlib.sha256("\n".join(lf["name"]).encode()).hexdigest()[:12]
        seen[key] = seen.get(key, 0) + 1
        out.append((key if seen[key] == 1 else f"{key}-{seen[key]}", lf))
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
    priced = [r for r in E.plan_by_phase(est, plan) if r["amount"]]
    full: dict[str, set[str]] = {}
    for r in priced:
        full.setdefault(_phase_name(_s(r["name"])), set()).add(_s(r["name"]))
    for r in priced:   # 括弧の中だけが違う工程は、短い名前にすると 1 行にまとまるので、元の名前のまま出す
        name = _phase_name(_s(r["name"]))
        name = name if len(full[name]) == 1 else _s(r["name"])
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
        "works": _works(plan),
        "work": _work(root),
    }


# ---------------------------------------------------------------- 差
def _nth(rows: list[dict], key: str = "name") -> dict[tuple[str, int], dict]:
    """{(名前, 同じ名前の何番目か): 行}。同じ名前の区切りや会議が 2 つあっても落とさない。"""
    out, seen = {}, {}
    for r in rows:
        k = _s(r.get(key))
        out[(k, seen.get(k, 0))] = r
        seen[k] = seen.get(k, 0) + 1
    return out


def _pairs(a: list[dict], b: list[dict], key: str) -> list[tuple[str, dict, dict]]:
    """後の並びの順に（前だけにある物は後ろに）、[(名前, 前の行, 後の行)]。同じ名前の行は、日付まで同じ物を先に組にし、残りを出た順に組にする。"""
    left, right = list(_nth(a, key).items()), list(_nth(b, key).items())
    mate: dict[int, int] = {}
    for same in (lambda x, y: x == y, lambda x, y: True):
        for j, (kb, y) in enumerate(right):
            if j not in mate and (i := next((i for i, (ka, x) in enumerate(left) if ka[0] == kb[0] and i not in mate.values() and same(_dated(x), _dated(y))), None)) is not None:
                mate[j] = i
    return ([(k[0], left[mate[j]][1] if j in mate else {}, y) for j, (k, y) in enumerate(right)]
            + [(k[0], x, {}) for i, (k, x) in enumerate(left) if i not in mate.values()])


def _dated(r: dict) -> str:
    return _s(r.get("date") or r.get("frequency") or r.get("count"))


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
    out, moving = [], {name for name, a, b, _ in rows if a != b}
    for name, a, b, moved in rows:
        if a != b or name in notes and name not in moving:   # 同じ名前の物が動いていれば、理由はその行の物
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
        same = bool(x and y) and not both and x["likelihood"] == y["likelihood"]
        if not same or x["response"] != y["response"]:
            out["リスク"].append([(y or x)["text"], _risk_cell(x, both) if x else "（無い）", _risk_cell(y, both) if y else "（終わった）",
                               ("手当てを変える。" if same else "") + (y.get("response", "") or "—")])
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
    return [p for p in PARTS if _moved(d[p]) or p == "リスク" and d[p]]   # リスクは、手当てだけが変わった行も出す


def cost_change(root: pathlib.Path, rid: str) -> int:
    """費用の差（円）。"""
    r = review(root, rid)
    total = lambda c: sum(x["amount"] for x in c.get("cost") or [])   # noqa: E731
    return total(copy_of(root, r.get("version"))) - total(copy_of(root, _before(root, r).get("version")))


# ---------------------------------------------------------------- 遅れと進み具合
def _trace(root: pathlib.Path, first: bool = False) -> tuple[list[dict], list[dict]]:
    """承認した計画の作業を 1 件ずつ、今の計画でどうなったかをたどる: ([{work: 印, end, days, phase: 承認した計画のフェーズ, now: 今の作業か None, blur}], 承認した計画に無い作業)。
    now があれば、終わったか続いているかが分かる。None は、今の計画に見つからないか（blur が偽）、同じ名前の作業のどれか決められない（blur が真）。
    同じ名前の作業は、フェーズと終わりの日が同じ物、終わりの日が同じ物の順に組にする（終わっていない方を先に取る）。数が同じなら、残りも出た順に組にする。"""
    was: dict[str, list[dict]] = {}
    for k, (end, days, phase) in (baseline(root, first).get("works") or {}).items():
        was.setdefault(k.split("-")[0], []).append({"work": k, "end": end, "days": days, "phase": phase, "now": None, "blur": False})
    now: dict[str, list[dict]] = {}
    for k, lf in _now(root):
        now.setdefault(k.split("-")[0], []).append(lf)
    added = []
    for name in {**was, **now}:
        mine, rest = was.get(name, []), list(now.get(name, []))
        clear = len(mine) == len(rest) or len(rest) > len(mine) and all(lf["done"] for lf in rest)   # どれも終わっていれば、どれがどれでも同じ
        more = len(rest) > len(mine)
        for same in (lambda r, lf: (r["end"], r["phase"]) == (lf["end"].isoformat(), lf["phase"]), lambda r, lf: r["end"] == lf["end"].isoformat()):
            for r in mine:
                if r["now"] is None and (hit := min((lf for lf in rest if same(r, lf)), key=lambda lf: lf["done"], default=None)) is not None:
                    r["now"], rest = hit, [lf for lf in rest if lf is not hit]
        left = [r for r in mine if r["now"] is None]
        if clear:
            for r, lf in zip(left, rest):
                r["now"] = lf
            rest = rest[len(left):]
        else:
            for r in left:
                r["blur"] = bool(rest)
            for r in mine:   # 同じ名前の作業が増えたのに、組にした物だけが終わっている
                if more and r["now"] and r["now"]["done"]:
                    r["now"], r["blur"] = None, True
        added += rest
    return [r for rows in was.values() for r in rows], added


def _dropped(root: pathlib.Path) -> tuple[set[str], list[str]]:
    """わざと減らしたと人が書いた作業の印（今の基準の版の分）と、記録の欠け。変更管理の番号（却下していない物）か理由と、人・日がそろった行だけを使う。"""
    marks, bad, version = set(), [], _s(baseline(root).get("version"))
    for i, r in enumerate(_rows(_load(root / FILE), "dropped"), 1):
        if _s(r.get("version")) != version:
            continue
        if why := _drop_error(root, r):
            bad.append(f"計画から外した作業の記録 {i} 行目: {why}")
        else:
            marks |= {_s(x) for x in r.get("works") or []}
    return marks, bad


def _drop_error(root: pathlib.Path, r: dict) -> str:
    if not _s(r.get("by")) or not _date(r.get("on")):
        return "決めた人か会議体と、日（YYYY-MM-DD）が要る"
    if cid := _s(r.get("change")):
        row = next((c for c in CL.load(root) if _s(c.get("id")) == cid), None)
        return f"変更管理台帳に {cid} が無い" if row is None else f"{cid} は却下か取り下げになっている" if _s(row.get("decision")) in ("却下", "取り下げ") else ""
    return "" if _s(r.get("reason")) else "変更管理台帳の番号か、減らした理由が要る"


def missing(root: pathlib.Path, today: dt.date | None = None) -> dict[str, list]:
    """遅れているかを確かめられない物: {works: 今の計画に無い作業, blur: どれか決められない作業, stones: 今の計画に無い区切り}。today があれば、作業は承認した計画の終わりの日を過ぎた物だけ。
    人が理由を書いて外した作業は入れない。区切りは、名前を変えると後ろへ動いたことが見えなくなるので、過ぎる前から数える。"""
    out_, _ = _dropped(root)
    lost = [r for r in _trace(root)[0] if r["now"] is None and (not today or _date(r["end"]) < today)]
    return {"works": [r for r in lost if not r["blur"] and r["work"] not in out_], "blur": [r for r in lost if r["blur"]],
            "stones": [name for name, x, y in _pairs(baseline(root).get("milestones") or [], _rows(_source(root, "plan.yaml"), "milestones"), "name") if not y and _date(x.get("date"))]}


def dropped_count(root: pathlib.Path) -> int:
    """人が理由を書いて外した作業のうち、今の計画に無い物の件数。"""
    marks, _ = _dropped(root)
    return sum(1 for r in _trace(root)[0] if r["now"] is None and not r["blur"] and r["work"] in marks)


def unknown_text(root: pathlib.Path, today: dt.date) -> str:
    """確かめられない物を言う文（客先に見せる文と同じ）。無ければ空。"""
    m = missing(root, today)
    where = lambda rows: "・".join(dict.fromkeys(r["phase"] for r in rows))   # noqa: E731
    said = [f"承認した計画の作業 {len(m['works'])} 件（{where(m['works'])}）が、今の計画に無い" if m["works"] else "",
            f"承認した計画の区切り {len(m['stones'])} 件（{'・'.join(m['stones'])}）が、今の計画に無い" if m["stones"] else "",
            f"同じ名前の作業が増えたか減ったため、承認した計画の作業 {len(m['blur'])} 件（{where(m['blur'])}）が、今のどの作業かを決められない" if m["blur"] else ""]
    said = [x for x in said if x]
    return "。".join([*said, "終わったかは確かめられない"]) if said else ""


def late(root: pathlib.Path, today: dt.date, first: bool = False, closing: str = "") -> dict[str, dict[str, int]]:
    """承認した計画からの遅れ（営業日）: {milestones: {名前: 日数}, phases: {名前: 日数}}。遅れの無い物は入れない。
    フェーズは、承認した計画でそのフェーズにあった作業（と、今そのフェーズに足した作業）が今の計画で終わる日の、いちばん遅い日で数える。作業を別のフェーズへ移しても、段を切り直しても、元のフェーズの遅れになる。
    終わっていない作業は、今日より前には終わらないとみる。作業がすべて終わったフェーズは、そのフェーズ（closing）の報告でだけ数える。"""
    base, plan = baseline(root, first), _source(root, "plan.yaml")
    off = _holidays(plan)
    out: dict[str, dict[str, int]] = {"milestones": {}, "phases": {}}
    for name, x, y in _pairs(base.get("milestones") or [], _rows(plan, "milestones"), "name"):
        a, b = _date(x.get("date")), _date(y.get("date"))
        if a and b and (n := business_days(a, b, off)):
            out["milestones"][name] = max(n, out["milestones"].get(name, 0))
    rows, added = _trace(root, first)
    names = {lf["phase"] for _, lf in _now(root)}
    for phase in dict.fromkeys(r["phase"] for r in rows):
        mine = [r for r in rows if r["phase"] == phase]
        got = [r["now"] for r in mine if r["now"]] + [lf for lf in added if lf["phase"] == phase]
        # 段を切り直して名前が無くなったフェーズは、作業が今ある先のフェーズの報告で数える
        own = closing and (phase == closing or phase not in names and any(r["now"] and r["now"]["phase"] == closing for r in mine))
        if got and (own or any(not lf["done"] for lf in got)):
            end = max(lf["actual_end"] or lf["end"] if lf["done"] else max(lf["end"], today) for lf in got)
            if n := business_days(max(_date(r["end"]) for r in mine), end, off):
                out["phases"][phase] = n
    return out


def left_behind(root: pathlib.Path, phase: str, today: dt.date) -> tuple[int, int]:
    """承認した計画でこのフェーズにあった作業のうち、(ほかのフェーズへ移してまだ終わっていない物, 終わるはずの日を過ぎて確かめられない物) の件数。"""
    m = missing(root, today)
    return (sum(1 for r in _trace(root)[0] if r["phase"] == phase and r["now"] and r["now"]["phase"] != phase and not r["now"]["done"]),
            sum(1 for r in m["works"] + m["blur"] if r["phase"] == phase))


def pace(root: pathlib.Path, today: dt.date) -> dict[str, int]:
    """承認した計画で先の金曜までに終わるはずの作業の日数: {done: 終わった, found: 今の計画に見つかる, lost: 確かめられない, lost_count: 確かめられない件数}。人が理由を書いて外した作業は入れない。"""
    week = today - dt.timedelta(days=(today.weekday() - 4) % 7)
    marks, _ = _dropped(root)
    due = [r for r in _trace(root)[0] if _date(r["end"]) <= week and (r["now"] or r["blur"] or r["work"] not in marks)]
    got, gone = [r for r in due if r["now"]], [r for r in due if not r["now"]]
    done = sum(r["days"] for r in got if r["now"]["done"] and (r["now"]["actual_end"] or r["now"]["end"]) <= today)
    return {"done": done, "found": sum(r["days"] for r in got), "lost": sum(r["days"] for r in gone), "lost_count": len(gone)}


def progress(root: pathlib.Path, today: dt.date) -> float | None:
    """進み具合の比: 承認した計画で先の金曜までに終わるはずの作業の日数のうち、終わった作業の割合（終わっていない作業は 0 と数える）。
    分母も分子も、承認した計画の写しの作業と日数から取る。終わりの日を後ろへずらしても、計画に無い作業を足して終えても、良くならない。
    確かめられない作業（missing）は入れないので、見つかった作業だけの比である。比べる作業が無ければ None。"""
    p = pace(root, today)
    return p["done"] / p["found"] if p["found"] else None


def ratio_text(root: pathlib.Path, today: dt.date) -> str:
    """比の言い方。確かめられない作業があれば、見つかった作業だけの比であることを添える。"""
    n = pace(root, today)["lost_count"]
    return f"{progress(root, today) or 0:.2f}" + (f"（見つかった作業だけの比。見つからない {n} 件）" if n else "")


def _below(p: dict[str, int], line: float) -> bool:
    """進み具合が線を下回るか。確かめられない作業が全部終わっていても下回るときだけ True（言い切れない分は missing が言う）。"""
    total = p["found"] + p["lost"]
    return bool(total) and round((p["done"] + p["lost"]) / total, 4) < line


def outside(root: pathlib.Path) -> tuple[int, int, int]:
    """承認した計画と今の計画で、作業が食い違う数: (計画に無い作業, そのうち終わった物, 計画にあって今は確かめられない作業)。"""
    rows, added = _trace(root)
    return len(added), sum(lf["done"] for lf in added), sum(r["now"] is None for r in rows)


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
        if withdrawn(r):   # 取り下げた案は、取り下げの記録だけを見る
            if lack := [n for k, n in (("by", "決めた人"), ("on", "日"), ("reason", "理由")) if not _s(r.get(f"withdrawn_{k}"))]:
                out.append(("PV1", f"{at}: 取り下げの{'・'.join(lack)}が無い。取り下げは withdraw で記録する"))
            continue
        for v, lab, values in ((r.get("trigger"), "きっかけ", [FIRST, *TRIGGERS]), (r.get("result"), "結果", RESULTS),
                               (r.get("contract_change"), "契約の変更の要否", ["", *CL.CONTRACT_CHANGES])):
            if _s(v) not in values:
                out.append(("PV1", f"{at}: {lab}「{_s(v)}」は選べる値（{'・'.join(x for x in values if x)}）に無い"
                                   + ("。断られた案・やめる案は withdraw で取り下げる" if lab == "結果" else "")))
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
        if _s(r.get("based_on")) and not _both(r):
            out.append(("PV2", f"{at}: 基準にした第 {_s(r.get('version'))} 版の承認の記録が欠けている（承認した人か日が無い）。履歴から戻す"))
        if _s(r.get("copy_sha")) and _digest(p := copy_path(root, r.get("version"))) != _s(r["copy_sha"]):
            out.append(("PV2", f"{at}: 承認した第 {_s(r.get('version'))} 版の写し（{COPIES}/{p.name}）が"
                               f"{'承認の後に変わっている' if p.exists() else '無い'}。前の版は変えずに残す"))
    return out


def _req_closed(root: pathlib.Path) -> bool:
    """要件定義のフェーズを承認したか。それまでは一覧を書いている途中で、数が少ないのは範囲の変化ではない。"""
    import phase_close as PC
    plan = _source(root, "plan.yaml")
    level = {_s(p["id"]): PC.phase_level(plan, p) for p in PC.master_phases(plan)}
    return any(p.get("status") == "承認済" and level.get(_s(p.get("id"))) == 1 for p in _rows(_load(root / PHASES), "phases"))


def scope_moved(root: pathlib.Path) -> dict[str, tuple[float, int]]:
    """一覧の数が、承認した計画の前提と違う単位: {単位: (承認した数, 今の数)}。
    見積の前提を承認の後に変えた単位は入れない（前提と一覧の違いは K4、前提と承認した計画の違いは PV7 が言う）。"""
    was, held, now = baseline(root).get("scope") or {}, E.size_of(_source(root, "estimate.yaml")), _counts(root)
    out = {u: (was[u], n) for u, n in now.items() if u in was and n != was[u] and held.get(u) == was[u]}
    return out if not any(n < a for a, n in out.values()) or _req_closed(root) else {u: (a, n) for u, (a, n) in out.items() if n > a}


def _check_triggers(root: pathlib.Path, base: dict) -> list[tuple[str, str]]:
    out, rows = [], live(root)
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
    now = scope_moved(root)
    known_at = [r.get("seen") if isinstance(r.get("seen"), dict) else {} for r in rows if r.get("trigger") != FIRST]
    if now and not any(all(x.get(u) == n for u, (_, n) in now.items()) for x in known_at):
        out.append(("PV4", f"範囲の数が、承認した計画の前提と違う（{'・'.join(f'{u} {a} → {n}' for u, (a, n) in now.items())}）のに、計画を見直した記録が無い"))
    return out


def fresh(root: pathlib.Path, today: dt.date) -> bool:
    """起こしたばかりの見直しがあるか（始めの計画は除く）。ある間は、線を越えたことを重ねて知らせない。"""
    wait = dt.timedelta(weeks=lines(root)["notice_weeks"])
    return any(r.get("trigger") != FIRST and (d := _date(r.get("raised_on"))) and dt.timedelta() <= today - d <= wait for r in live(root))


def crossed(root: pathlib.Path, today: dt.date, lag: dict | None = None) -> list[tuple[str, str]]:
    """越えている見直しの線（PV5）と、続けて下回っている知らせる線（PV6）。lag は、フェーズを終えるときに数えた遅れ（phase_close.lag）。"""
    th, out = lines(root), []
    over = [f"{k} {n} 営業日" for part in (lag or late(root, today)).values() for k, n in part.items() if n >= th["delay_business_days"]]
    if over:
        out.append(("PV5", f"承認した計画から {th['delay_business_days']} 営業日以上の遅れ（{'・'.join(over)}）"))
    if _below(pace(root, today), th["progress_ratio"]):
        out.append(("PV5", f"進み具合の比が {ratio_text(root, today)} で、見直しの線 {th['progress_ratio']:.2f} を下回った"))
    if why := unknown_text(root, today):
        out.append(("PV7.小", f"見つからない作業か区切りがあり、遅れを確かめられない（未確認）。{why}。名前を変えたか分けたなら元の名前に戻し、"
                              "計画を変えたなら propose で新しい版の案を起こす。わざと減らした作業は、人が drop で番号か理由を残す"))
    past = [today - dt.timedelta(weeks=i) for i in range(max(1, int(th["notice_weeks"])))]
    if all(_below(pace(root, d), th["progress_notice"]) for d in past):
        out.append(("PV6", f"進み具合の比が {len(past)} 週続けて {th['progress_notice']:.2f} を下回っている（{' → '.join(f'{progress(root, d) or 0:.2f}' for d in reversed(past))}）"))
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
    code = "PV7" if {"milestones", "cost", "work"} & set(moved) else "PV7.小"
    if wait:   # 案が待っていても、案と違う金額と里程標は止める（断られた案を残したまま変わるのを見逃さない）
        return [(code, f"第 {wait['version']} 版の案を出した後に、計画が変わった（{what}）。{_again(wait)}")]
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
    found += [("PV1", m) for m in _dropped(root)[1]] if base else []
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
    body = yaml.safe_dump({"version": version, "taken_on": today.isoformat(), **now}, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=None)
    path.write_text(head + body, encoding="utf-8")


def _put_reviews(text: str, rows: list[dict]) -> str:
    """始めの行を書く（reviews が空か、空の原本の例の行だけのとき。例の行は消す）。"""
    lines_ = text.split("\n")
    at = next(i for i, ln in enumerate(lines_) if ln.startswith("reviews:"))
    end = next((i for i in range(at + 1, len(lines_)) if re.match(r"[^\s#-]", lines_[i])), len(lines_))
    return "\n".join([*lines_[:at], *_dump({"reviews": rows}).rstrip("\n").split("\n"), *lines_[end:]])


def propose(root: pathlib.Path, trigger: str = "", refs=(), changes=(), reason: str = "", keep: bool = False,
            today: dt.date | None = None, rid: str = "") -> int:
    """見直しを起こす。版を上げる見直しは、今の計画の写しも取る。rid は起こした案の写しの取り直し。"""
    today = today or dt.date.today()
    if not (root / FILE).exists():
        return _no("propose: 記録の原本が無い。先に init を打つ")
    if rid:
        r = review(root, rid)
        if not r or r.get("result") == KEEP or withdrawn(r):
            return _no(f"propose: 写しを取り直せる見直し {rid} が無い")
        if confirmed(r) or _s(r.get("based_on")):
            return _no(f"propose: 見直し {rid} は承認が済んでいる。変えるなら、新しい見直しを起こす（{_renew(r)}）")
        if _signed_by(r):
            return _no(f"propose: 見直し {rid} の写しは取り直さない。{_again(r)}")
        _write_copy(root, r["version"], current(root), today)
        text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"raised_on": today.isoformat(), "seen": _counts(root), "work": _work(root)})
        _save(root, text)
        print(f"propose: 第 {r['version']} 版の案の写しを取り直した")
        return 0
    rows = reviews(root)
    first = not any(r.get("trigger") == FIRST for r in live(root))
    allowed = [FIRST] if first else TRIGGERS
    if trigger not in allowed:
        return _no(f"propose: きっかけ「{trigger}」は選べない（{'・'.join(allowed)}）")
    if not _s(reason):
        return _no("propose: 見直した理由（--reason）が要る")
    if first and keep:
        return _no("propose: 始めの計画は、変えない（--keep）では起こせない。写しを取って、比べる元にする")
    if trigger == TRIGGERS[0]:
        have = {_s(p.get("id")) for p in _rows(_source(root, "plan.yaml").get("master_schedule") or {}, "phases")}
        if not refs or (bad := [x for x in map(_s, refs) if x not in have]):
            return _no(f"propose: 終わったフェーズの番号（--ref）が要る。大日程にある番号: {'・'.join(sorted(have)) or '無い'}" + (f"（{'・'.join(bad)} は無い）" if refs else ""))
    if not keep and (wait := _open(root)):
        return _no(f"propose: 第 {wait['version']} 版の案が承認を待っている。{_again(wait)}")
    version = "" if keep else max([int(r["version"]) for r in rows if _s(r.get("version"))], default=0) + 1
    now = current(root)
    row = {"id": str(max([int(r["id"]) for r in rows if _s(r.get("id")).isdigit()], default=0) + 1), "version": version, "trigger": trigger,
           "refs": list(refs), "changes": list(changes), "raised_on": today.isoformat(), "reason": reason, "result": KEEP if keep else CHANGE,
           "asks": [], "notes": [], "alternatives": [], "meeting": "",
           **{f"approved_{side}_{k}": "" for side, _ in CL.APPROVALS for k in ("by", "on")},
           "contract_change": "", "contract_signed_on": "", "based_on": "", "copy_sha": "", "withdrawn_by": "", "withdrawn_on": "", "withdrawn_reason": "", "seen": _counts(root), "work": now["work"]}
    if not keep and not first:   # 理由を書く行を先に置く（理由は人が書く）
        d = compare(baseline(root), now)
        old = rows[-1] if withdrawn(rows[-1]) else {}   # 取り下げて出し直すときは、人が書いた文を引き継ぐ（承認と契約の要否は引き継がない）
        row |= {k: old[k] for k in ("asks", "alternatives", "meeting") if old.get(k)}
        why = {(n.get("part"), _s(n.get("item"))): _s(n.get("why")) for n in _rows(old, "notes")}
        row["notes"] = [{"part": p, "item": x[0], "why": why.get((p, x[0]), "")} for p in NOTED for x in d[p] if x[1] != x[2]]
    text = (root / FILE).read_text(encoding="utf-8")
    text = append_rows(text, "reviews", [row]) if rows else _put_reviews(text, [row])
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
    text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"based_on": on})
    _save(root, text)
    print(f"見直し {rid}: 第 {r['version']} 版が、予定と実績を比べる元になった（{on}）。前の版の写しは残してある")


def approve(root: pathlib.Path, rid: str, side: str, by: str, on: str) -> int:
    """人の承認を記録する。承認した人も日も、道具は埋めない。"""
    r = review(root, rid)
    if not r:
        return _no(f"approve: 見直し {rid} が無い")
    if side not in SIDES or not _s(by) or not _date(on):
        return _no("approve: 承認した側（受託側・発注元）・人か会議体（--by）・日（--on YYYY-MM-DD）が要る")
    if withdrawn(r):
        return _no(f"approve: 見直し {rid} は取り下げてある。{_renew(r)} で新しい案を出す")
    if CL._approved(r, SIDES[side]):
        return _no(f"approve: 見直し {rid} の{side}の承認はもう記録してある")
    if r.get("result") == CHANGE:
        if _s(r.get("contract_change")) not in CL.CONTRACT_CHANGES:
            return _no("approve: 契約の変更の要否（contract_change: 要・不要）を、先に人が決めて書く")
        kept, now = copy_of(root, r.get("version")), current(root)
        if any((kept.get(k) or None) != (now[k] or None) for k in AGREED):
            return _no(f"approve: 案を出した後に計画が変わっている。{_again(r)}")
        if _s(r.get("copy_sha")) and _digest(copy_path(root, r["version"])) != _s(r["copy_sha"]):
            return _no(f"approve: もう片方の承認の後に、写し（{COPIES}/v{r['version']}.yaml）が書き換わっている。履歴から戻すか、{_again(r)}")
        old = _before(root, r)
        if old and _date(on) < max(d for s_, _ in CL.APPROVALS if (d := _date(old.get(f"approved_{s_}_on")))):
            return _no(f"approve: 承認の日 {on} が、前の第 {old['version']} 版の承認より前になっている")
    fields = {f"approved_{SIDES[side]}_by": by, f"approved_{SIDES[side]}_on": _date(on).isoformat()}
    if r.get("result") == CHANGE:   # 始めの承認で写しの指紋を取り、後の承認まで中身が同じことを確かめる
        fields["copy_sha"] = _digest(copy_path(root, r["version"]))
    _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), fields))
    _finish(root, rid)
    return 0


def sign(root: pathlib.Path, rid: str, on: str) -> int:
    """変更契約の締結日を記録する。"""
    r = review(root, rid)
    if not r or _s(r.get("contract_change")) != "要" or not _date(on):
        return _no("sign: 契約の変更が「要」の見直しの番号と、締結の日（--on YYYY-MM-DD）が要る")
    if withdrawn(r):
        return _no(f"sign: 見直し {rid} は取り下げてある")
    if _s(r.get("contract_signed_on")):
        return _no(f"sign: 見直し {rid} の締結の日（{_s(r['contract_signed_on'])}）はもう記録してある")
    _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"contract_signed_on": _date(on).isoformat()}))
    _finish(root, rid)
    return 0


def drop(root: pathlib.Path, works: list[str], by: str, on: str, change: str = "", reason: str = "") -> int:
    """わざと減らした作業（範囲の変更）を、遅れの数え方から外す記録。変更管理台帳の番号か理由を、人が決めて書く。今の計画に無い作業だけを外せる。"""
    if not baseline(root):
        return _no("drop: 承認した計画が無い")
    have = {r["work"] for r in missing(root)["works"]}
    if not works or (bad := [x for x in works if x not in have]):
        return _no(f"drop: 今の計画に見つからない作業の印（--work）が要る。印は check に出る{f'（{chr(12539).join(bad)} は無い）' if works else ''}")
    row = {"version": baseline(root)["version"], "works": list(works), "by": by, "on": on, "change": change, "reason": reason}
    if why := _drop_error(root, row):
        return _no(f"drop: {why}")
    row["on"] = _date(on).isoformat()
    text = (root / FILE).read_text(encoding="utf-8")
    _save(root, append_rows(text, "dropped", [row]) if _rows(_load(root / FILE), "dropped") else text.rstrip("\n") + "\n" + _dump({"dropped": [row]}))
    print(f"drop: 作業 {len(works)} 件を、わざと減らした物として外した。件数はフェーズ完了の報告に出る")
    return 0


def withdraw(root: pathlib.Path, rid: str, by: str, on: str, reason: str) -> int:
    """承認を待つ案を取り下げる。行・写し・受けた承認は残し、版の番号は使い回さない。"""
    r = review(root, rid)
    if not r or withdrawn(r):
        return _no(f"withdraw: 取り下げられる見直し {rid} が無い")
    if confirmed(r) or _s(r.get("based_on")):
        return _no(f"withdraw: 見直し {rid} は承認が済んでいる。変えるなら、新しい見直しを起こす（{_renew(r)}）")
    if not _s(by) or not _date(on) or not _s(reason):
        return _no("withdraw: 取り下げを決めた人か会議体（--by）・日（--on YYYY-MM-DD）・理由（--reason）が要る")
    fields = {"withdrawn_by": by, "withdrawn_on": _date(on).isoformat(), "withdrawn_reason": reason}
    _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), fields))
    print(f"withdraw: 見直し {rid} を取り下げた。記録と写しは残る。新しい案は {_renew(r)} で起こす")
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


def _when(r: dict, how: str = "") -> str:
    """承認した日（双方の後の方）と、変更契約の締結日。"""
    on = max(_s(r.get(f"approved_{side}_on")) for side, _ in CL.APPROVALS)
    signed = _s(r.get("contract_signed_on"))
    return f"{on} に{how}承認" + (f"・{signed} に締結" if signed else "")


def _groups(root: pathlib.Path, r: dict) -> list[tuple[str, list]]:
    """差の 1 枚の節（了承済みの見本の並び）。"""
    old, rid, ver = _before(root, r), _s(r.get("id")), r["version"]
    line = lambda label, text: (label, [("", [(2, 6, [text])])])   # noqa: E731
    how = "契約" if old.get("trigger") == FIRST else f"{_cause(root, old)}の見直し"
    now = _when(r) if _s(r.get("based_on")) else "この案"
    money = f"{_yen(cost_change(root, rid))}（千円）"
    out = [line("見直しのきっかけ", f"{_cause(root, r)}。{_s(r.get('reason')).rstrip('。')}。"),
           line("比べる計画", f"前: 第 {old['version']} 版（{_when(old, f'{how}で')}）。後: 第 {ver} 版（{now}）。第 {old['version']} 版は消さずに残す。" if old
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
        moved = f"{_s(r.get('withdrawn_on'))} に取り下げた（{_s(r.get('withdrawn_reason'))}）" if withdrawn(r) else f"{KEEP}（{_s(r.get('reason'))}）" if keep else "始めの計画" if first else "・".join(changed_parts(root, _s(r.get("id")))) or SAME
        listed.append(["—" if keep else f"第 {r.get('version')} 版", FIRST if first else _cause(root, r), moved,
                       _s(r.get("approved_vendor_on")), _s(r.get("approved_client_on")), state(r)])
    bk.table(parts["1"]["name"], parts["1"]["lead"], LIST_COLS, listed)
    out = []
    for r in rows:
        if r.get("result") == KEEP or r.get("trigger") == FIRST or not _s(r.get("version")) or withdrawn(r):   # 取り下げた案の写しは原本に残る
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
    print(f"進み具合の比: {'まだ出せない' if progress(root, today) is None else ratio_text(root, today)}")
    if any(got := outside(root)) and baseline(root):
        print(f"計画に無い作業: {got[0]} 件（うち終わった物 {got[1]} 件）。進み具合の比には入れていない")
        print(f"承認した計画にあって、今の計画に見つからない作業: {got[2]} 件。名前を変えたか、分けたか、消した物。終わったかは未確認で、進み具合の比には入れていない")
        rows, n = missing(root)["works"], dropped_count(root)
        for r in rows[:SHOWN]:
            print(f"  印 {r['work']}: {r['phase']}・{r['end']} に終わる予定だった作業")
        if len(rows) > SHOWN:
            print(f"  ほか {len(rows) - SHOWN} 件")
        if rows:
            print("  わざと減らした作業は、人が決めた後に drop --work 印 --by 人か会議体 --on YYYY-MM-DD --change 変更の番号（か --reason 理由）で外す")
        if n:
            print(f"計画から外した作業（人が番号か理由を書いた物）: {n} 件")
    for lab, first in (("直近に承認した計画から", False), ("始めの計画から", True)):
        lag = [f"{k} {n} 営業日" for part in late(root, today, first).values() for k, n in part.items()]
        print(f"{lab}の遅れ: {'・'.join(lag) or '無い'}")
    print(f"check: 見直し {len(reviews(root))} 件。エラー {sum(x[0] == 'error' for x in res)}・警告 {sum(x[0] == 'warn' for x in res)}")
    return 1 if any(x[0] == "error" for x in res) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "check", "propose", "approve", "sign", "withdraw", "drop"])
    ap.add_argument("review", nargs="?", default="", help="見直しの番号（approve・sign・withdraw）")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--today", default="", help="確かめる日（YYYY-MM-DD。無ければ今日）")
    ap.add_argument("--trigger", default="", help="・".join([FIRST, *TRIGGERS]))
    ap.add_argument("--ref", action="append", default=[], help="きっかけの元の番号（フェーズ・リスク・決定など）")
    ap.add_argument("--change", action="append", default=[], help="変更管理台帳の番号（追加開発・変更のとき）")
    ap.add_argument("--reason", default="")
    ap.add_argument("--keep", action="store_true", help="計画を変えないと残す")
    ap.add_argument("--id", default="", help="写しを取り直す見直しの番号")
    ap.add_argument("--side", default="", help="・".join(SIDES))
    ap.add_argument("--work", action="append", default=[], help="わざと減らした作業の印（drop。check に出る）")
    ap.add_argument("--by", default="")
    ap.add_argument("--on", default="")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    today = _date(a.today) or dt.date.today()
    if a.cmd in ("approve", "sign", "withdraw", "drop") and LA.refuse(root, f"plan_review.py {a.cmd}"):
        return 1
    if a.cmd == "init":
        return init(root)
    if a.cmd == "check":
        return _show(root, today)
    if a.cmd == "propose":
        return propose(root, a.trigger, a.ref, a.change, a.reason, a.keep, today, a.id)
    if not (root / FILE).exists():
        return _no(f"{a.cmd}: 記録の原本 {FILE} が無い")
    if a.cmd == "drop":
        return drop(root, a.work, a.by, a.on, (a.change or [""])[0], a.reason)
    if a.cmd == "withdraw":
        return withdraw(root, a.review, a.by, a.on, a.reason)
    return approve(root, a.review, a.side, a.by, a.on) if a.cmd == "approve" else sign(root, a.review, a.on)


if __name__ == "__main__":
    sys.exit(main())
