#!/usr/bin/env python3
"""plan_review — 計画の見直し（DOC-P21。原本は docs/00-project/plan-reviews.yaml と plan-baselines/v{N}.yaml）。

新規の PJ と追加開発で同じ入口を使う（追加開発は変更の番号を --change で渡す）。
  uv run python tools/plan_review.py init                                    # 記録の原本を置く
  uv run python tools/plan_review.py check                                   # 見直しの線・きっかけ・記録の欠けを一覧にする（エラーがあれば終了コード 1）
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-2 --reason "…"   # 今の計画の写しを取り、次の版の案を起こす
  uv run python tools/plan_review.py propose --trigger 変更 --change CR-002 --reason "…"
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-3 --reason "…" --keep   # 計画を変えないと残す（版は上げない）
  uv run python tools/plan_review.py propose --id 2                          # 起こした案の写しを、今の計画で取り直す（承認の前だけ）
  uv run python tools/plan_review.py origin 2 --phase 設計                     # 足した作業の元（どの作業かフェーズの残りか、新しい作業か）を書く行を置き、元に書ける前の作業の印を出す
  uv run python tools/plan_review.py approve 2 --side 発注元 --by 会議体か人 --on YYYY-MM-DD       # 人の承認を記録する
  uv run python tools/plan_review.py sign 2 --on YYYY-MM-DD                  # 変更契約の締結日を記録する
  uv run python tools/plan_review.py link --work 前の印 --to 今の印 --by 人 --on YYYY-MM-DD          # 名前を直しただけの作業を結ぶ（印と候補は check --all。候補をまとめて結ぶのは link --all）
  uv run python tools/plan_review.py drop --work 印 --by 会議体か人 --on YYYY-MM-DD --change CR-002 # 承認した変更で減らした作業を、遅れの数え方から外す（フェーズの全部は --phase 名前）
  uv run python tools/plan_review.py withdraw 2 --by 会議体か人 --on YYYY-MM-DD --reason "…"        # 断られた案・承認の途中で変える案を取り下げる（記録は残る）

道具は、金額と日付を決めない（PJ 計画と見積の原本に人が書いた値を写すだけ）。承認も埋めない（人が承認した後に、その記録として打つ。
AI の判断で打たない）。差は原本に書かず、写しと写しから毎回出す。理由・ほかの案・決めてほしいこと・契約の変更の要否は人が書く。
版が基準になるのは、受託側と発注元が承認し、契約の変更が要るときは変更契約を締結した後である（変更管理台帳と同じ。モデル契約 第 33・37 条）。
承認した計画の写しを版ごとに 1 つ残すのは、commit の番号だけでは、浅い写しやマージの仕方で前の版が読めなくなるためである。

遅れは、承認した計画と今の計画の和集合を、作業と区切りの 1 件ずつに分けて数える（judge。分けは KINDS の 7 つ）。「線を越えていない」と言うのは、どの物にも終わった日の記録があり、
線の内だと言えたときだけで、言えない物（相手が見つからない・終わった日が無い・日が未定・比べる作業が無い・写しが変わった）が 1 件でもあれば未確認とする。見直しを起こしても、この結果は変わらない。

足した作業がどのフェーズの残りかは、見直しの記録（reviews の added）に書いた元だけで決める。名前からは推し量らない。元があれば、つながりを始めまでたどり、通ったフェーズの全部に「終わっていない作業がある」と出す。元が無ければ、前のフェーズを未確認にする。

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
    "PV7.小": ("warn", "承認した計画か、承認を待つ案と、今の計画が違う（遅れを確かめられない作業か区切りがある場合も）"),
    "PV8": ("error", "契約の変更が要るのに、締結の前に新しい計画を基準にした"),
    "PV9": ("warn", "計画の人数が、参画者の表か体制の表の備考と食い違う（どちらが正しいかは人が決める）"),
    "PV10": ("error", "足した作業の元（どの作業かフェーズの残りか、新しい作業か）が見直しの記録に無いか、使えない"),
    "PV10.小": ("warn", "承認の済んだ版か、案を起こした後に足した作業の元が記録に無い。新しい作業とした物の名前が、残りに見える"),
}
HEAD = """# 計画の見直しの記録（DOC-P21）。tools/plan_review.py が行と写しを作る。前の版の行と写し（plan-baselines/）は消さない。
# 理由・決めてほしいこと（asks）・差の理由（notes）・ほかの案（alternatives）・契約の変更の要否（contract_change）は人が書く。承認は人がし、approve で記録する。
# 断られた案・承認の途中で変える案は、withdraw で取り下げてから新しい案を起こす（行と写しは残り、版の番号は使い回さない）。
# thresholds は見直しの線。始めの値であり、広い出典は無い（0.80 は実務の記事 1 社の例、ほかは例）。案件ごとに変えてよい。
#   delay_business_days: 作業か里程標の 1 つでも、承認した計画からこの営業日以上遅れたら見直す
#   progress_ratio: 今日までに終わるはずの作業の日数のうち終わった割合が、これを下回ったら見直す
#   progress_notice・notice_weeks: この割合をこの週の数だけ続けて下回ったら知らせる。遅れの見直しを起こすと、そのとき越えていた項目はこの週の数だけ知らせず、過ぎてまだ越えていれば、また知らせる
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
    """写しの指紋。改行の変換（取り出すときの設定）では変わらない。"""
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()[:16] if path.exists() else ""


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
    """WBS の作業: [{phase: 大日程のフェーズの名前（大日程に無い工程は、工程の名前）, name: 名前の並び, start, end, done, actual_end}]。日付の決まっていない作業も落とさない（start・end は None）。"""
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
            out.append({"phase": names.get(no, no), "name": [*(_s(it.get(k)) for k in ("area", "scope", "task", "deliverable")), _s(lf["step"])], "start": lf["start"], "end": lf["end"], "done": lf["status"] == "完了", "actual_end": lf["actual_end"]})
    return out


def _holidays(plan: dict) -> set[dt.date]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    return {d for h in wbs.get("holidays") or [] if (d := W.to_date(h.get("date") if isinstance(h, dict) else h))}


def business_days(a: dt.date, b: dt.date, off: set[dt.date]) -> int:
    """a の次の日から b までの営業日の数（b が a より前なら 0）。"""
    return sum(1 for i in range(1, (b - a).days + 1) if (d := a + dt.timedelta(days=i)).weekday() < 5 and d not in off)


def _work_days(lf: dict, off: set[dt.date]) -> int:
    return 0 if not lf["start"] or not lf["end"] else max(1, business_days(lf["start"] - dt.timedelta(days=1), lf["end"], off))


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
    """作業ごとの {同じ作業かを見分ける印: [終わりの日, 日数, フェーズの名前, 開始の日, 名前（領域・範囲・作業・成果物・手順）]}。遅れと進み具合の元にする。日が未定なら空。印は範囲・成果物・作業の名前から作る
    （工程の番号は、段を切り直すと中身が同じでも変わるので入れない）。"""
    off, out = _holidays(plan), {}
    for key, lf in _keyed(plan):
        out[key] = [_iso(lf["end"]), _work_days(lf, off), lf["phase"], _iso(lf["start"]), lf["name"]]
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
        "phases": [{k: _s(p.get(k)) for k in ("id", "name", "start", "end")} for p in _rows(plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else {}, "phases")],
        "holidays": sorted(d.isoformat() for d in _holidays(plan)),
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


def _moves(a: dict, b: dict, links: dict[str, list[str]], notes: dict[str, str], layers: list[dict], at: int) -> list[list[str]]:
    """2 つの写しの、作業の動き: [[対象, 前, 後, 差と理由]]。フェーズの終わりの動き（同じ日の動きの区切りがあれば出さない）・延びた作業・消えた作業（この 2 つは 0 件でも出す）・足した作業・移した作業・増えたフェーズ（あるときだけ）。
    前の作業の残りとして足した物は、見直しの記録に書いた元の延びた作業にも数える（layers の at 番目が b の版）。元をフェーズの番号で書いた物は、そのフェーズの終わりから数える。足した作業は、元が何であっても全部数える。
    フェーズの終わりの日は、前も後も、その版でそのフェーズにある作業だけから取る（計画の原本と同じ日になる）。"""
    off, was, now = _off(a), _was(a), _was(b)
    mate, _, extra = _pair(was, now, links, sure=False)
    gone, longer = [r for r in was if r["mark"] not in mate], {}
    slip = lambda r, ends: None if not all(map(_date, ends)) else business_days(_date(r["end"]), max(map(_date, ends)), off)   # noqa: E731
    for r in was:
        ends = [x["end"] for x in mate.get(r["mark"], [])]
        if ends and _date(r["end"]) and ((n := slip(r, ends)) is None or max(map(_date, ends)) > _date(r["end"])):
            longer[r["mark"]] = (r, n)
    old, new = _phase_names(a, was), _phase_names(b, now)
    named = _renamed_phases({(r["phase"], x["phase"]) for r in was for x in mate.get(r["mark"], [])}, old, new)
    good, by = layers[at]["good"] if layers else {}, {r["mark"]: r for r in was}

    def roots(m):   # 同じ版の中で続けて送った物は、前の版の作業まで戻る
        for j, k, q in good.get(m, []):
            yield from roots(k) if k and j == at else [by[k]] if k else [{"mark": f"{q}\n{m}", "phase": q, "end": _phase_end(q, was, a)}]
    for x in extra:   # 2 本に分けた残りは、遅い方で数える
        for r in roots(x["mark"]):
            if _date(r["end"]) and (not _date(x["end"]) or _date(x["end"]) > _date(r["end"])):
                n, had = slip(r, [x["end"]]), longer.get(r["mark"], (r, 0))[1]
                longer[r["mark"]] = (r, None if n is None or had is None else max(n, had))
    lost = sum(x["mark"] not in good for x in extra)
    where = lambda rows: "・".join(f"{k} {n} 件" for k, n in _tally(r["phase"] for r in rows).items())   # noqa: E731
    stones = {(_s(x.get("date")), _s(y.get("date"))) for _, x, y in _pairs(a.get("milestones") or [], b.get("milestones") or [], "name") if x and y}
    out = []
    for q in old:
        p = named.get(q, q)
        before, after = _phase_end(q, was, a), _phase_end(p, now, b)
        if before != after and (before, after) not in stones:
            gone_ = "作業がすべて無くなった（後は大日程の月）" if _date(before) and not any(x["phase"] == p for x in now) else ""
            out.append([f"フェーズの終わり（{q if p == q else f'{q} → {p}'}）", before, after, "無くなったフェーズ" if after == NO_PHASE else gone_ or (_shift(before, after) if before != NO_PHASE else "日付を変える")])
    most = max((n for _, n in longer.values() if n), default=0)
    blank = sum(n is None for _, n in longer.values())
    grown = "。".join(x for x in (where([r for r, _ in longer.values()]), f"いちばん長い延びは {most} 営業日" if most else "", f"日が決まらなくなった物 {blank} 件" if blank else "",
                                  f"元が記録に無い作業が {lost} 件あり、延びたかは分からない" if lost else "") if x)
    out += [["延びた作業", "—", f"{len(longer)} 件", grown or SAME], ["消えた作業", "—", f"{len(gone)} 件", where(gone) or SAME]]
    out += [["足した作業", "—", f"{len(extra)} 件", where(extra)]] if extra else []
    went = [(f"{r['phase'] or NO_PHASE} → {x['phase'] or NO_PHASE}", x) for r in was for x in mate.get(r["mark"], []) if x["phase"] != named.get(r["phase"], r["phase"])]
    if went:
        ends = [x["end"] for _, x in went if _date(x["end"])]
        out.append(["移した作業", "—", f"{len(went)} 件", "。".join(x for x in (
            "・".join(f"{k} {n} 件" for k, n in _tally(k for k, _ in went).items()), f"いちばん遅い終わりの日は {max(ends)}" if ends else "",
            f"終わりの日が決まっていない物 {len(went) - len(ends)} 件" if len(ends) < len(went) else "") if x)])
    for q in new:
        if q not in old and q not in named.values():
            n = sum(x["phase"] == q for x in now)
            out.append([f"増えたフェーズ（{q}）", NO_PHASE, _phase_end(q, now, b), f"作業 {n} 件" if n else "作業はまだ無い"])
    return [[*x[:3], "。".join(v for v in (x[3], notes.get(x[0], "")) if v)] for x in out]


NO_PHASE = "（無い）"


def _phase_names(copy_: dict, works: list[dict]) -> list[str]:
    """写しにあるフェーズの名前（大日程の順。大日程に無い工程は後ろ）。"""
    return [q for q in dict.fromkeys([*(_s(p.get("name")) for p in copy_.get("phases") or []), *(x["phase"] for x in works)]) if q]


def _renamed_phases(pairs: set[tuple[str, str]], old: list[str], new: list[str]) -> dict[str, str]:
    """名前を直しただけのフェーズ {前の名前: 後の名前}。前の名前が無くなり、後の名前が新しく、残った作業が 1 対 1 でそっくり移った物だけ（束ねた・分けた物は入れない）。pairs は、残った作業の (前のフェーズ, 今のフェーズ)。"""
    return {q: p for q, p in pairs if q in old and q not in new and p in new and p not in old and sum(q == x for x, _ in pairs) == sum(p == y for _, y in pairs) == 1}


def _phase_end(q: str, works: list[dict], copy_: dict) -> str:
    """写しの中の、フェーズの終わりの日。そのフェーズにある作業のいちばん遅い日。作業が無ければ大日程の月。"""
    ends = [x["end"] for x in works if x["phase"] == q]
    if ends:
        return max(ends) if all(map(_date, ends)) else "未定"
    return next((_s(p.get("end")) for p in copy_.get("phases") or [] if _s(p.get("name")) == q), NO_PHASE)


def _tally(names) -> dict[str, int]:
    out: dict[str, int] = {}
    for n in names:
        out[n or "フェーズの無い作業"] = out.get(n or "フェーズの無い作業", 0) + 1
    return out


def _notes_of(r: dict, part: str) -> dict[str, str]:
    return {_s(n.get("item")): _s(n.get("why")) for n in _rows(r, "notes") if n.get("part") == part}


def move_rows(root: pathlib.Path, rid: str) -> list[list[str]]:
    """この版で、作業とフェーズの終わりがどう動いたか（_moves）。前の版が無ければ空。"""
    r = review(root, rid)
    old = _before(root, r)
    if not old:
        return []
    layers = _layers(root)
    at = next((i for i, x in enumerate(layers) if _s(x["r"].get("id")) == _s(rid)), 0)   # 0 は、取り下げた案（元は読まない）
    return _moves(copy_of(root, old["version"]), copy_of(root, r["version"]), _linked(root, version=_s(old["version"]))[0], _notes_of(r, "日程"), layers if at else [], at)


def _stirred(rows: list[list[str]]) -> list[str]:
    """動いた行の名前（差の理由が要る）。"""
    return [x[0] for x in rows if x[1] != x[2] and x[2] != "0 件" and not x[3].startswith(SAME)]


def _before(root: pathlib.Path, r: dict) -> dict:
    """この版の前に基準だった版の見直し。"""
    if not _s(r.get("version")):
        return {}
    return next((x for x in reversed(_bases(root)) if int(x["version"]) < int(r["version"])), {})


def diff_of(root: pathlib.Path, rid: str) -> dict[str, list[list[str]]]:
    """前の版との差（compare に、作業の動きを足した物）。"""
    r = review(root, rid)
    d = compare(copy_of(root, _before(root, r).get("version")), copy_of(root, r.get("version")), r)
    return {**d, "日程": d["日程"] + move_rows(root, rid)}


def _moved(rows: list[list[str]]) -> bool:
    return bool(_stirred(rows))


def changed_parts(root: pathlib.Path, rid: str) -> list[str]:
    d = diff_of(root, rid)
    return [p for p in PARTS if _moved(d[p]) or p == "リスク" and d[p]]   # リスクは、手当てだけが変わった行も出す


def cost_change(root: pathlib.Path, rid: str) -> int:
    """費用の差（円）。"""
    r = review(root, rid)
    total = lambda c: sum(x["amount"] for x in c.get("cost") or [])   # noqa: E731
    return total(copy_of(root, r.get("version"))) - total(copy_of(root, _before(root, r).get("version")))


# ---------------------------------------------------------------- 1 件ずつ分ける
KINDS = ("予定どおり終わった", "遅れて終わった", "遅れて終わっていない", "まだ日が来ていない", "承認して外した", "足した作業", "確かめられない")
ON_TIME, LATE, OVERDUE, AHEAD, DROPPED, ADDED, UNSURE = KINDS
WORK, STONE = "作業", "区切り"
ENDED, OPEN, UNCLEAR = "終わった", "終わっていない", "分からない"
LOST, BLUR, NO_ACTUAL, NO_MARK, NO_DUE, NO_END = "見つからない", "決められない", "終わった日が無い", "完了でない", "承認した日が無い", "今の日が無い"   # 確かめられない理由
RATIO = "進み具合の比"


def _off(copy_: dict) -> set[dt.date]:
    """承認した時点の休日。後から足した休日で、遅れの営業日を減らさない。"""
    return {d for h in copy_.get("holidays") or [] if (d := _date(h))}


def _was(copy_: dict) -> list[dict]:
    """写しの作業: [{mark, end, days, phase, start, names}]。"""
    blank = ["", 0, "", "", []]
    return [dict(zip(("mark", "end", "days", "phase", "start", "names"), (k, *v, *blank[len(v):]))) for k, v in (copy_.get("works") or {}).items()]


def _items(root: pathlib.Path) -> list[dict]:
    """今の計画の作業を、写しの作業と同じ形にする（done・actual は今の計画だけにある）。"""
    return [{"mark": k, "end": _iso(lf["end"]), "phase": lf["phase"], "start": _iso(lf["start"]), "names": lf["name"], "done": lf["done"], "actual": lf["actual_end"]} for k, lf in _now(root)]


def _iso(d) -> str:
    return d.isoformat() if d else ""


def _label(names: list[str]) -> str:
    """人に見せる作業の名前（成果物と作業）。"""
    if not names:
        return "（名前の記録が無い）"
    return "・".join(x for x in (names[3] or names[2], "" if names[4] == W.ONE_ROW else names[4]) if x)


def _pair(was: list[dict], now: list[dict], links: dict[str, list[str]], sure: bool = True) -> tuple[dict[str, list[dict]], set[str], list[dict]]:
    """前の作業と後の作業を引き当てる: ({前の印: [後の作業]}, どれか決められない前の印, 引き当たらなかった後の作業)。
    順は、人が結んだ物 → 名前 → フェーズ・成果物・開始・終わりの日が同じで 1 対 1 に決まる物。sure が偽（写しと写し。終わったかを持たない）のときは、決められない物も出た順に組にする。"""
    by = {x["mark"]: x for x in now}
    mate: dict[str, list[dict]] = {r["mark"]: [by[t] for t in to] for r in was if (to := links.get(r["mark"])) and all(t in by for t in to)}
    used, blur = {x["mark"] for rows in mate.values() for x in rows}, set()

    def take(r, rows):
        mate[r["mark"]] = rows
        used.update(x["mark"] for x in rows)
    mine_of, rest_of = {}, {}
    for r in was:
        if r["mark"] not in mate:
            mine_of.setdefault(r["mark"].split("-")[0], []).append(r)
    for x in now:
        if x["mark"] not in used:
            rest_of.setdefault(x["mark"].split("-")[0], []).append(x)
    once = {(mine[0]["phase"], rest_of[name][0]["phase"]) for name, mine in mine_of.items() if len(mine) == len(rest_of.get(name, [])) == 1}
    named = _renamed_phases(once, [*{r["phase"] for r in was}], [*{x["phase"] for x in now}])   # フェーズの名前を直しただけなら、同じフェーズとして組にする
    for name, mine in mine_of.items():
        rest, homes = list(rest_of.get(name, [])), {named.get(r["phase"], r["phase"]) for r in mine}
        if len(near := [x for x in rest if x["phase"] in homes]) >= len(mine):   # 元のフェーズに全部残っていれば、ほかのフェーズの同じ名前の物は、移した物でなく足した物
            rest = near
        more = sure and len(rest) > len(mine)
        if more and all(x["done"] for x in rest):   # 同じ名前で増えた物も全部終わっている: 遅い方の日で数える
            rest.sort(key=lambda x: x["actual"] or dt.date.max)
            mine = sorted(mine, key=lambda r: r["end"])
            for i, r in enumerate(mine):
                take(r, rest[i:] if i == len(mine) - 1 else [rest[i]])
            continue
        left, even = list(mine), len(rest) == len(mine) or not sure
        for same in (lambda r, x: (r["end"], named.get(r["phase"], r["phase"])) == (x["end"], x["phase"]), lambda r, x: r["end"] == x["end"]):
            for r in list(left):
                if (hit := min((x for x in rest if same(r, x)), key=lambda x: (even and x["mark"] != r["mark"], x.get("done", False)), default=None)) is not None:   # 数が同じなら出た順。増えていれば、終わっていない方を先に取る
                    take(r, [hit])
                    left.remove(r)
                    rest = [x for x in rest if x is not hit]
        if even:
            for r, x in zip(left, rest):
                take(r, [x])
            continue
        blur |= {r["mark"] for r in left if rest}
        at = {r["mark"]: mate[r["mark"]][0]["phase"] for r in mine if r["mark"] in mate}
        for r in mine if more else []:   # 増えた物が終わっていないのに、組にした物は終わっている。増えた物のどれもが、前からほかの同じ名前の作業があるフェーズにあれば、そちらに足した物とみる
            if r["mark"] in mate and mate[r["mark"]][0]["done"] and any(not x["done"] for x in rest) and not {x["phase"] for x in rest} <= {q for m, q in at.items() if m != r["mark"]}:
                used.discard(mate.pop(r["mark"])[0]["mark"])
                blur.add(r["mark"])
    for key in (lambda x: (x["phase"], x["names"][3], x["start"], x["end"], x["names"][1], x["names"][4]), lambda x: (x["phase"], x["names"][3], x["start"], x["end"])):
        a, b = {}, {}
        for rows, out in (([r for r in was if r["mark"] not in mate and r["mark"] not in blur], a), ([x for x in now if x["mark"] not in used], b)):
            for x in rows:
                if x["names"] and x["names"][3] and x["start"] and x["end"]:
                    out.setdefault(key(x), []).append(x)
        for k, rows in a.items():
            if len(rows) == len(b.get(k, [])) == 1:
                take(rows[0], b[k])
    return mate, blur, [x for x in now if x["mark"] not in used]


def _stone_mark(name: str) -> str:
    return hashlib.sha256(f"区切り\n{name}".encode()).hexdigest()[:12]


def _stones(rows: list[dict]) -> list[dict]:
    """区切りに印を付ける。同じ名前の区切りは、出た順の番号で分ける。"""
    return [{**r, "mark": _stone_mark(k) + (f"-{i + 1}" if i else ""), "name": k} for (k, i), r in _nth(rows).items()]


def stone_done(root: pathlib.Path, m: dict) -> str:
    """区切りが済んだ日: 区切りの実績か、関門の承認の日（承認の印がある物だけ）。無ければ空。"""
    import phase_close as PC
    import revisions as RV
    if _s(m.get("actual")):
        return _s(m["actual"])
    gate = _s(m.get("gate"))
    if not gate or not RV._tag(root, gate):
        return ""
    return next((_s(r.get("date")) for r in _rows(_load(root / PC.GATE_LOG), "gates") if _s(r.get("version")) == gate), "")


def _ended(rows: list[dict], today: dt.date) -> tuple[str, dt.date | None, str]:
    """今の物（分けたときは全部）が終わったか: (終わった・終わっていない・分からない, 終わった日, 分からない理由)。先の日の実績は、まだ終わっていないとみる。"""
    out, last = "", None
    for x in rows:
        d = x["actual"]
        if d and d > today or not d and not x["done"]:
            return OPEN, None, ""
        if not d or not x["done"]:
            out = out or (NO_MARK if d else NO_ACTUAL)
        elif last is None or d > last:
            last = d
    return (UNCLEAR, None, out) if out else (ENDED, last, "")


def _row(what: str, r: dict, got: list[dict], blur: bool, out_: bool, approved: bool, today: dt.date, off: set[dt.date]) -> dict:
    """1 件を、KINDS のどれか 1 つに分ける。どれとも言えない物は「確かめられない」とし、理由を why に持つ。"""
    due = _date(r.get("end"))
    state, on, why = _ended(got, today) if got else (UNCLEAR, None, BLUR if blur else LOST)
    days = 0
    if not approved:
        kind = UNSURE if state == UNCLEAR else ADDED
    elif out_ and not got and not blur:
        kind, why = DROPPED, ""
    elif state == UNCLEAR:
        kind = UNSURE
    elif not due:
        kind, why = UNSURE, NO_DUE
    elif state == ENDED:
        kind, days = (LATE, business_days(due, on, off)) if on > due else (ON_TIME, 0)
    elif today > due:
        kind, days = OVERDUE, business_days(due, today, off)
    elif not all(_date(x["end"]) for x in got):
        kind, why = UNSURE, NO_END
    else:
        kind = AHEAD
    ends = [d for x in got if (d := _date(x["end"]))]
    return {"what": what, "kind": kind, "why": why, "state": state, "approved": approved, "mark": r["mark"], "name": r.get("name") or _label(r["names"]),
            "phase": r.get("phase", "") if approved else "", "at": [x.get("phase", "") for x in got], "now_phase": got[0].get("phase", "") if got else "",
            "due": due, "done_on": on, "now_end": max(ends, default=None), "days": days, "work_days": r.get("days", 0),
            "start": r.get("start", ""), "end": _s(r.get("end")), "names": r.get("names") or []}


def _against(root: pathlib.Path, base: dict, links: dict[str, list[str]], first: bool = False) -> tuple[list[dict], dict[str, list[dict]], set[str], list[dict]]:
    """承認した計画と今の計画の引き当て: (前の作業, 前の印 → 今の作業, どれか決められない前の印, 足した作業)。足したと記録してある作業は、名前が同じでも前の作業の相手にしない。"""
    layers, was, now = _layers(root), _was(base), _items(root)
    mine = _declared(layers, _base_at(layers, first))
    mate, blur, extra = _pair(was, [x for x in now if x["mark"] not in mine], links)
    got = {x["mark"] for x in extra} | mine
    return was, mate, blur, [x for x in now if x["mark"] in got]


def judge(root: pathlib.Path, today: dt.date, first: bool = False) -> list[dict]:
    """承認した計画と今の計画の和集合を、作業と区切りの 1 件ずつに分ける（KINDS）。「満たす」も遅れも進み具合も、この行だけから出す。
    1 行: {what, kind, why: 確かめられない理由, state: 終わったか, approved: 承認した計画にあるか, mark, name, phase: 承認した計画のフェーズ, at・now_phase: 今のフェーズ,
    due: 承認した終わりの日, done_on: 終わった日, now_end: 今の終わりの日, days: 遅れの営業日, …}。承認した計画が無ければ空。"""
    base = baseline(root, first)
    if not base:
        return []
    off, links, out_ = _off(base), _linked(root, first)[0], {m for m, _ in _dropped(root, first)[0]}
    was, mate, blur, extra = _against(root, base, links, first)
    rows = [_row(WORK, r, mate.get(r["mark"], []), r["mark"] in blur, r["mark"] in out_, True, today, off) for r in was]
    rows += [_row(WORK, x, [x], False, False, False, today, off) for x in extra]
    a, b = _stones(base.get("milestones") or []), _stones(_rows(_source(root, "plan.yaml"), "milestones"))
    for x in b:
        x["actual"] = _date(stone_done(root, x))
        x["done"], x["end"] = bool(x["actual"]), _s(x.get("date"))
    by = {x["mark"]: x for x in b}
    tied = {r["mark"]: [by[t] for t in to] for r in a if (to := links.get(r["mark"])) and all(t in by for t in to)}
    used = {x["mark"] for got in tied.values() for x in got}
    for _, x, y in _pairs([r for r in a if r["mark"] not in tied], [y for y in b if y["mark"] not in used], "name"):
        if x and y:
            tied[x["mark"]] = [y]
            used.add(y["mark"])
    rows += [_row(STONE, {**r, "end": _s(r.get("date"))}, tied.get(r["mark"], []), False, r["mark"] in out_, True, today, off) for r in a]
    return rows + [_row(STONE, y, [y], False, False, False, today, off) for y in b if y["mark"] not in used]


# ---------------------------------------------------------------- 人が書く記録（外す・結ぶ）
def _noted(root: pathlib.Path, key: str, first: bool, version: str = "") -> list[tuple[int, dict]]:
    """外した・結んだ記録のうち、比べる元の版の分（始めの計画と比べるときは、後の版の分も使う）。"""
    version = version or _s(baseline(root, first).get("version"))
    return [(i, r) for i, r in enumerate(_rows(_load(root / FILE), key), 1) if first or _s(r.get("version")) == version]


def _dropped(root: pathlib.Path, first: bool = False) -> tuple[set[tuple[str, str]], list[str]]:
    """承認した変更で外した物 {(印, 変更の番号)} と、記録の欠け。承認した変更の番号と、人・日がそろった行だけを使う。"""
    marks, bad = set(), []
    for i, r in _noted(root, "dropped", first):
        if why := _drop_error(root, r):
            bad.append(f"計画から外した作業の記録 {i} 行目: {why}")
        else:
            marks |= {(_s(x), _s(r.get("change"))) for x in r.get("works") or []}
    return marks, bad


def _drop_error(root: pathlib.Path, r: dict) -> str:
    if not _s(r.get("by")) or not _date(r.get("on")):
        return "決めた人か会議体と、日（YYYY-MM-DD）が要る"
    if not (cid := _s(r.get("change"))):
        return "変更管理台帳で承認した変更の番号が要る（理由だけでは外せない。名前を直しただけなら link で結ぶ）"
    row = next((c for c in CL.load(root) if _s(c.get("id")) == cid), None)
    return f"変更管理台帳に {cid} が無い" if row is None else "" if _s(row.get("decision")) == "承認" else f"{cid} は、まだ承認していないか、却下・取り下げになっている"


def _linked(root: pathlib.Path, first: bool = False, version: str = "") -> tuple[dict[str, list[str]], list[str]]:
    """人が結んだ「前の作業 → 今の作業」{前の印: [今の印]} と、記録の欠け。続けて名前を直した物は、つないでたどる。"""
    links, bad = {}, []
    for i, r in _noted(root, "linked", first, version):
        to = [_s(x) for x in r.get("to") or []]
        if not _s(r.get("by")) or not _date(r.get("on")) or not _s(r.get("work")) or not to:
            bad.append(f"名前の変更を結んだ記録 {i} 行目: 前の作業・今の作業・決めた人・日（YYYY-MM-DD）が要る")
            continue
        for k, v in links.items():
            links[k] = [y for x in v for y in (to if x == _s(r["work"]) else [x])]
        links[_s(r["work"])] = to
    return links, bad


def candidates(root: pathlib.Path) -> list[tuple[dict, dict]]:
    """名前を直しただけに見える組 [(承認した計画の作業, 今の作業)]。人が見て結ぶための候補で、数え方には使わない。
    フェーズ・開始・終わりの日と作業が同じ物の中で、名前がいちばん近い物どうしを 1 対 1 に組にする。"""
    import difflib
    rows = [r for r in judge(root, dt.date.today()) if r["what"] == WORK]
    place = lambda r, at: (at, r["start"], r["end"], r["names"][4])   # noqa: E731
    was, now, out = {}, {}, []
    for r in rows:
        if r["approved"] and r["why"] == LOST and r["names"]:
            was.setdefault(place(r, r["phase"]), []).append(r)
        elif not r["approved"]:
            now.setdefault(place(r, r["now_phase"]), []).append(r)
    text = lambda r: "\n".join(r["names"][1:4])   # noqa: E731
    for k, mine in was.items():
        near = sorted(((difflib.SequenceMatcher(None, text(a), text(b), autojunk=False).ratio(), i, j) for i, a in enumerate(mine) for j, b in enumerate(now.get(k, []))), reverse=True)
        done_a, done_b = set(), set()
        for score, i, j in near:
            if score >= 0.6 and i not in done_a and j not in done_b:
                out.append((mine[i], now[k][j]))
                done_a.add(i)
                done_b.add(j)
    return out


# ---------------------------------------------------------------- まとめ（行だけを読む）
def untrusted(root: pathlib.Path, first: bool = False) -> bool:
    """比べる元の写しが、承認したときの物か確かめられないか（指紋が無い・合わない）。"""
    got = _bases(root)
    return bool(got) and (not _s((r := got[0 if first else -1]).get("copy_sha")) or _digest(copy_path(root, r["version"])) != _s(r["copy_sha"]))


# ---------------------------------------------------------------- 足した作業の元（見直しの記録の added）
NEW = "新しい作業"
HINT = re.compile("残|続き|持ち越し|未了")   # 書き忘れの知らせだけに使う（判定には使わない）
NO_ORIGIN = "元が無い"


def _layer(works: list[dict], phases: list[dict], r: dict) -> dict:
    """計画の 1 つの版: {works, by: {印: 作業}, ids: {フェーズの番号: 名前}, plan: 大日程の名前の並び, r: 見直しの行}。_layers が、前の版との組（back: {印: [前の印]}・extra: 足した作業・mate: {前の印: [後の作業]}・named: 名前を直しただけのフェーズ・next: {フェーズ: 次の版での名前}）を足す。"""
    return {"works": works, "by": {x["mark"]: x for x in works}, "ids": {_s(p.get("id")): _s(p.get("name")) for p in phases if _s(p.get("id")) and _s(p.get("name"))},
            "plan": [q for q in dict.fromkeys(_s(p.get("name")) for p in phases) if q], "r": r, "back": {}, "extra": [], "mate": {}, "named": {}, "next": {}}


_LAST: list[list] = []   # 直前に組んだ版の並び [元にした原本, 並び]


def _layers(root: pathlib.Path) -> list[dict]:
    """計画の版を古い順に並べ、隣どうしの作業を組にする（_join）: 承認した版…・承認を待つ案（あれば）・今の計画。承認した版が無ければ空。
    原本が変わらない間は 1 度だけ組む（1 回の確かめで何度も見るため）。返した物は書き換えない。"""
    got = _bases(root)
    if not got:
        return []
    wait = _open(root)
    rows = got + ([wait] if wait and copy_of(root, wait["version"]) else [])
    seen = [_load(root / FILE), _source(root, "plan.yaml"), _now(root), *(copy_of(root, r["version"]) for r in rows)]
    if not _LAST or len(_LAST[0]) != len(seen) or any(a is not b for a, b in zip(_LAST[0], seen)):
        _LAST[:] = [seen, _join(root, rows, wait)]
    return _LAST[1]


def _base_at(layers: list[dict], first: bool) -> int:
    """並びの中の、比べる元の版（直近に承認した版。first は始めの版）の番号。"""
    return 0 if first else sum(bool(_s(x["r"].get("based_on"))) for x in layers) - 1


def _join(root: pathlib.Path, rows: list[dict], wait: dict) -> list[dict]:
    ms = _source(root, "plan.yaml").get("master_schedule")
    out = [_layer(_was(c), _rows(c, "phases"), r) for r in rows for c in [copy_of(root, r["version"])]]
    out.append(_layer(_items(root), _rows(ms if isinstance(ms, dict) else {}, "phases"), {}))
    for a, b in zip(out, out[1:]):
        links = {} if a["r"] is wait else _linked(root, version=_s(a["r"].get("version")))[0]      # 結んだ記録は、承認した版の印から始まる
        a["mate"], _, b["extra"] = _pair(a["works"], b["works"], links, sure=b is out[-1])
        for k, to in a["mate"].items():
            for x in to:
                b["back"].setdefault(x["mark"], []).append(k)
        if a["ids"] and b["ids"]:
            a["named"] = {q: b["ids"][n] for n, q in a["ids"].items() if b["ids"].get(n, q) != q}
        else:   # 前の道具が取った写しは、フェーズの番号を持たない
            a["named"] = _renamed_phases({(r["phase"], x["phase"]) for r in a["works"] for x in a["mate"].get(r["mark"], [])}, _phase_names({"phases": [{"name": q} for q in a["plan"]]}, a["works"]),
                                         _phase_names({"phases": [{"name": q} for q in b["plan"]]}, b["works"]))
        there, went = {*b["plan"], *(x["phase"] for x in b["works"])}, {}
        for r in a["works"]:
            went.setdefault(r["phase"], set()).update(x["phase"] for x in a["mate"].get(r["mark"], []))
        a["next"] = {q: {a["named"][q]} if q in a["named"] else {q} if q in there else went.get(q) or {q} for q in {*a["plan"], *went}}
    for i in range(1, len(out)):   # 組が全部できてから読む（フェーズの番号は、今の計画の名前までたどることがある）
        out[i]["good"], out[i]["bad"] = _sources(out, i)
    return out


def _forward(layers: list[dict], i: int, phase: str) -> set[str]:
    """i 番目の版のフェーズの、今の計画での名前。無くなったフェーズは、作業が移った先の全部。"""
    names = {phase}
    for a in layers[i:-1]:
        names = {p for q in names for p in a["next"].get(q, {q})}
    return names


def _ahead(to: str, old: list[str], new: list[str], named: dict[str, str]) -> tuple[str, set[str]]:
    """足した先のフェーズ to（今の名前）を、前の計画の大日程の並び old に当てる: (前の計画での名前, それより前のフェーズ)。
    new は今の計画の並び、named は名前を直しただけのフェーズ {前: 後}。前の計画に無いフェーズは、今の並びで隣のフェーズの間に置く（その間にあって今は無くなったフェーズは、前か後か分からないので、前に入れる）。"""
    back = {p: q for q, p in named.items()}
    here = back.get(to, to)
    if here in old:
        return here, set(old[:old.index(here)])
    at = new.index(to) if to in new else len(new)
    spots = [old.index(q) if (q := back.get(p, p)) in old else None for p in new]
    a = max((i for i in spots[:at] if i is not None), default=-1) + 1
    return here, set(old[:min((i for i in spots[at + 1:] if i is not None and i >= a), default=len(old))])


def _sooner(layers: list[dict], j: int, phase: str, i: int, to: str) -> bool:
    """j 番目の版のフェーズ phase が、i 番目の版で作業を足した先のフェーズ to より、大日程の並びで前か。大日程に無い工程とは、同じ工程でなければよい。"""
    b = layers[i]
    if j == i:
        return b["plan"].index(phase) < b["plan"].index(to) if {phase, to} <= set(b["plan"]) else phase != to
    if j == i - 1:
        a = layers[j]
        return phase in _ahead(to, a["plan"], b["plan"], a["named"])[1] if phase in a["plan"] and to in b["plan"] else a["named"].get(phase, phase) != to
    plan = layers[j]["plan"]
    return all(plan.index(phase) < plan.index(q) for q in _forward(layers, i, to) if q in plan)


def _said_origin(r: dict) -> list[str]:
    v = r.get("from")
    return [x for x in map(_s, v if isinstance(v, list) else [v]) if x]


def _sources(layers: list[dict], i: int) -> tuple[dict[str, list[tuple[int, str, str]]], dict[str, str]]:
    """i 番目の版で足した作業の元を、見直しの記録（added）から読む: ({足した印: [(元のある版, 元の作業の印（フェーズで書いた物は空）, フェーズ)]。新しい作業は空の並び}, {足した印: 使えない理由})。
    名前は見ない。読めない物を、近い物に読み替えない（元が無いのと同じに扱い、「未確認」にする）。"""
    a, b, rows = layers[i - 1], layers[i], {}
    for r in _rows(b["r"], "added"):
        rows.setdefault(_s(r.get("mark")), []).append(r)
    fresh, good, bad = {x["mark"]: x for x in b["extra"]}, {}, {}

    def read(m, x):
        said, out = _said_origin(rows[m][0]) if m in rows else [], []
        if len(rows.get(m, [])) > 1:
            return "同じ作業の行が 2 つある"
        if not said:
            return NO_ORIGIN
        if said == [NEW]:
            return out
        if NEW in said:
            return f"「{NEW}」は、ほかの値と並べない"
        for v in said:
            works = [(i - 1, v, a["by"][v]["phase"])] if v in a["by"] else []
            works += [(i, v, fresh[v]["phase"])] if v in fresh and (v != m or not works) else []
            at = next(((k, "", layers[k]["ids"][v]) for k in (i, i - 1, len(layers) - 1) if v in layers[k]["ids"]), None)
            if len(works) > 1:
                return f"印 {v} は、前の計画の作業にも足した作業にもあり、どちらかを決められない。フェーズの番号で書く"
            if not works and not at:
                return f"「{v}」は、前の計画の作業の印にも、大日程のフェーズの番号にも無い"
            out.append(works[0] if works else at)
            if out[-1][:2] != (i, m) and not _sooner(layers, out[-1][0], out[-1][2], i, x["phase"]):
                return f"「{v}」（{out[-1][2]}）は、足した先（{x['phase']}）と同じか、後のフェーズにある"
        return "作業の印と、フェーズの番号を混ぜない" if len({bool(k) for _, k, _ in out}) > 1 else out
    for m, x in fresh.items():
        got = read(m, x)
        (bad if isinstance(got, str) else good)[m] = got

    def loops(m):
        seen, todo = set(), [m]
        while todo:
            for k, v, _ in good.get(todo.pop(), []):
                if k == i and v == m:
                    return True
                if k == i and v not in seen:
                    seen.add(v)
                    todo.append(v)
        return False
    for m in [m for m in good if loops(m)]:
        bad[m] = "つながりが輪になる（自分か、自分の残りを元にしている）"
    return {m: v for m, v in good.items() if m not in bad}, bad


def _trail(layers: list[dict], i: int, mark: str, at: set[str]) -> tuple[set[str], list[tuple[int, str, set[str]]], bool]:
    """i 番目の版の作業 mark の、つながりを始めまでたどる: (通ったフェーズ, 元が分からない所 [(版, 印, その作業が今あるフェーズ)], 元があるか)。フェーズは今の計画での名前。at は、その作業が今あるフェーズ。"""
    passed = _forward(layers, i, layers[i]["by"][mark]["phase"])
    if i == 0:
        return passed, [], False
    if back := layers[i]["back"].get(mark):   # 前の版にもある、同じ作業
        got = [_trail(layers, i - 1, k, at) for k in back]
        return passed.union(*(x[0] for x in got)), [y for x in got for y in x[1]], any(x[2] for x in got)
    if mark not in layers[i]["good"]:
        return passed, [(i, mark, at)], False
    lost = []
    for j, k, q in layers[i]["good"][mark]:
        here = _forward(layers, j, q)
        passed = passed | here
        if k:
            more = _trail(layers, j, k, here)
            passed, lost = passed | more[0], lost + more[1]
    return passed, lost, bool(layers[i]["good"][mark])


def _declared(layers: list[dict], at: int) -> set[str]:
    """今の計画の作業のうち、at 番目の版より後に足したと記録してある物の印。名前が同じ前の作業と、取り違えない。"""
    out = set()
    for m in layers[-1]["by"] if layers else ():
        i, k = len(layers) - 1, m
        while i > at and (back := layers[i]["back"].get(k)):
            i, k = i - 1, back[0]
        if i > at and k in layers[i]["good"]:
            out.add(m)
    return out


def _trails(layers: list[dict], rows: list[dict], first: bool) -> list[dict]:
    """終わっていない作業（rows は judge の行）ごとの {row, passed: 残りを送った元のフェーズ（元があるときだけ）, hidden: 元が分からず、残りかもしれない前のフェーズ, lost: 元が分からない所}。"""
    out, base = [], _base_at(layers, first)
    names = [*layers[-1]["plan"], *dict.fromkeys(x["phase"] for x in layers[-1]["works"] if x["phase"] not in layers[-1]["plan"])] if layers else []
    for r in rows:
        if r["what"] != WORK or r["state"] == ENDED or r["kind"] == DROPPED:
            continue
        i = base if r["approved"] else len(layers) - 1
        passed, lost, linked = _trail(layers, i, r["mark"], set(r["at"]) or _forward(layers, i, r["phase"]))
        hidden = set()
        for _, _, at in lost:   # 足した先より前のフェーズの全部
            spots = [names.index(q) for q in at if q in names]
            hidden |= set(names[:max(spots)] if spots else names)
        if linked or lost:
            out.append({"row": r, "passed": passed if linked else set(), "hidden": hidden, "lost": lost})
    return out


def unsourced(root: pathlib.Path, rid: str) -> list[str]:
    """見直し rid の版で足した作業のうち、元の記録が無いか、使えない物を言う文（理由ごとに 1 つ）。"""
    layer = next((x for x in _layers(root)[1:] if _s(x["r"].get("id")) == _s(rid)), None)
    if layer:
        return _bad_text(layer, layer["bad"])
    return ["足した作業の元を確かめられない（この版の写しが無いか、ほかの案が承認を待っている）"] if _before(root, review(root, rid)) else []


def _bad_text(layer: dict, bad: dict[str, str]) -> list[str]:
    by: dict[str, list[str]] = {}
    for m, why in bad.items():
        by.setdefault(why, []).append(_who(layer, m))
    return [f"足した作業 {len(x)} 件: {why}（{'・'.join(x[:5])}{' ほか' if len(x) > 5 else ''}）" for why, x in by.items()]


def _who(layer: dict, mark: str) -> str:
    x = layer["by"][mark]
    return f"「{_label(x['names'])}」{x['phase']}・印 {mark}"


def _how(rid: str) -> str:
    """元の書き方（検査と承認の断りに添える）。"""
    return (f"見直し {rid} の added の行の from に、次のどれか 1 通りを書く: 前の作業の残りなら、その作業の印（[\"印\"]。いくつでも）/ 元の作業が一覧に無ければ、フェーズの番号（[PH-3] の形。いくつでも）/ "
            f"残りでなければ {NEW}。同じフェーズの中で分けた物には、分ける前の作業の元を書く。行が無ければ origin {rid} が置き、前の作業の印も出す")


def _added(a: list[dict], b: list[dict], links: dict[str, list[str]], keep: dict[str, object] | None = None) -> list[dict]:
    """足した作業の元を書く行。keep は書いてある元 {印: 値}。"""
    keep = keep or {}
    return [{"mark": x["mark"], "name": _label(x["names"]), "phase": x["phase"], "from": keep.get(x["mark"], "")} for x in _pair(a, b, links, sure=False)[2]]


def _kept(rows: list[dict], was: list[dict], now: list[dict]) -> dict[str, object]:
    """写しを取り直したときに引き継ぐ元 {今の印: 値}。同じ作業で、足した先のフェーズも同じ物だけ。"""
    said, mate = {_s(r.get("mark")): r.get("from") for r in rows if _said_origin(r)}, _pair(was, now, {}, sure=False)[0]
    return {x["mark"]: said[r["mark"]] for r in was if r["mark"] in said for x in mate.get(r["mark"], []) if x["phase"] == r["phase"]}


def _phases(root: pathlib.Path, base: dict) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """承認した計画と今の計画のフェーズ: {名前: (始め, 終わりの月)}。始めは、作業があればいちばん早い作業の日。"""
    def spans(rows, works):
        out, starts = {_s(p.get("name")): (_s(p.get("start")), _s(p.get("end"))) for p in rows}, {}
        for phase, start, end in works:
            starts[phase] = min((x for x in (starts.get(phase, ""), start) if x), default="")
            a, b = out.get(phase, ("", ""))
            out[phase] = (starts[phase] or a, max(b, end[:7]))
        return out
    ms = _source(root, "plan.yaml").get("master_schedule")
    return (spans(_rows(base, "phases"), [(r["phase"], r["start"], r["end"]) for r in _was(base)]),
            spans(_rows(ms if isinstance(ms, dict) else {}, "phases"), [(x["phase"], x["start"], x["end"]) for x in _items(root)]))


def _said(rows: list[dict], where: bool = True) -> list[str]:
    """確かめられない物を言う文（理由ごとに 1 つ。客先に見せる文と同じ）。"""
    forms = {(WORK, LOST): "承認した計画の作業 {n} 件{at}が、今の計画に無い", (STONE, LOST): "承認した計画の区切り {n} 件{at}が、今の計画に無い",
             (WORK, BLUR): "同じ名前の作業が増えたか減ったため、承認した計画の作業 {n} 件{at}が、今のどの作業かを決められない",
             (WORK, NO_ACTUAL): "完了とした作業 {n} 件{at}に、終わった日の記録が無い", (WORK, NO_MARK): "終わった日があるのに完了になっていない作業が {n} 件{at}ある",
             (WORK, NO_DUE): "承認した計画で終わりの日が決まっていない作業が {n} 件{at}ある", (STONE, NO_DUE): "承認した計画で日が決まっていない区切りが {n} 件{at}ある",
             (WORK, NO_END): "今の計画で終わりの日が未定か空の作業が {n} 件{at}ある", (STONE, NO_END): "今の計画で日が未定か空の区切りが {n} 件{at}ある"}
    out = []
    for (what, why), form in forms.items():
        hit = [r for r in rows if (r["what"], r["why"]) == (what, why)]
        names = list(dict.fromkeys(r["name"] if what == STONE else r["phase"] or r["now_phase"] for r in hit))
        at = f"（{'・'.join(names[:5])}{' ほか' if len(names) > 5 else ''}）" if where else ""
        out += [form.format(n=len(hit), at=at)] if hit else []
    if where and any(r["why"] in (LOST, BLUR) for r in rows):
        out.append("終わったかは確かめられない")
    return out


def _pace(rows: list[dict], today: dt.date) -> dict[str, int]:
    """承認した計画で先の金曜までに終わるはずの作業の日数: {done: 終わった, found: 終わったかが分かる, lost: 確かめられない, lost_count: 確かめられない件数}。承認して外した作業は入れない。"""
    week = today - dt.timedelta(days=(today.weekday() - 4) % 7)
    due = [r for r in rows if r["what"] == WORK and r["approved"] and r["kind"] != DROPPED and r["due"] and r["due"] <= week]
    lost = [r for r in due if r["state"] == UNCLEAR]
    return {"done": sum(r["work_days"] for r in due if r["state"] == ENDED), "found": sum(r["work_days"] for r in due if r["state"] != UNCLEAR),
            "lost": sum(r["work_days"] for r in lost), "lost_count": len(lost)}


def pace(root: pathlib.Path, today: dt.date) -> dict[str, int]:
    return _pace(judge(root, today), today)


def _ratio(p: dict[str, int]) -> float | None:
    return p["done"] / p["found"] if p["found"] else None


def _ratio_text(p: dict[str, int]) -> str:
    """比の言い方。確かめられない作業があれば、見つかった作業だけの比であることを添える。"""
    return f"{_ratio(p) or 0:.2f}" + (f"（見つかった作業だけの比。見つからない {p['lost_count']} 件）" if p["lost_count"] else "")


def progress(root: pathlib.Path, today: dt.date) -> float | None:
    """進み具合の比: 承認した計画で先の金曜までに終わるはずの作業の日数のうち、終わった作業の割合（終わっていない作業は 0 と数える）。
    分母も分子も、承認した計画の写しの作業と日数から取る。終わりの日を後ろへずらしても、計画に無い作業を足して終えても、良くならない。
    終わったかを確かめられない作業は入れない。比べる作業が無ければ None。"""
    return _ratio(pace(root, today))


def _below(p: dict[str, int], line: float) -> bool:
    """進み具合が線を下回るか。確かめられない作業が全部終わっていても下回るときだけ True。"""
    total = p["found"] + p["lost"]
    return bool(total) and round((p["done"] + p["lost"]) / total, 4) < line


def outside(root: pathlib.Path) -> tuple[int, int, int]:
    """承認した計画と今の計画で、作業が食い違う数: (計画に無い作業, そのうち終わった物, 計画にあって今は確かめられない作業)。"""
    was, mate, _, extra = _against(root, baseline(root), _linked(root)[0])
    return len(extra), sum(x["done"] for x in extra), len(was) - len(mate)


def weigh(root: pathlib.Path, today: dt.date, phase: str = "", first: bool = False) -> dict:
    """行（judge）をまとめる。phase は終えるフェーズの名前（無ければ、計画の全体を途中で見るとき）。
    返すのは {late: {milestones, phases}: 遅れの営業日, days: いちばん大きい遅れ, over: 線を越えた [(名前, 日数)], slow: 進み具合が線を下回る, pace, ratio: 比の言い方,
    unknown: 確かめられない物を言う文, ok: 満たすと言える証拠がそろったか, notes: 根拠に添える文, works: 作業の条件の件数と文}。

    数える物は、終えるフェーズの物は全部。ほかのフェーズからは、日を過ぎて終わっていない物と、日を過ぎたか前のフェーズの確かめられない物だけを足す（前のフェーズの残りを隠さないため）。
    区切りは、フェーズを決められないので、始めの計画を承認した日までの物のほかは、どのフェーズでも数える（遅れて済んだ物は、そのフェーズだけ）。"""
    base, rows, line = baseline(root, first), judge(root, today, first), lines(root)
    off, (then, now) = _off(base), _phases(root, base)
    works = [r for r in rows if r["what"] == WORK]
    # 名前が無くなったフェーズは、作業が移った先の、新しいフェーズの報告で数える
    own = {phase} | ({q for q in set(then) - set(now) if any(r["phase"] == q and phase in r["at"] for r in works)} if phase and phase not in then else set()) if phase else set()
    spans = [s[q] for s in (then, now) for q in own if q in s]
    days = [a for a, _ in spans if _date(a)] or [a for a, _ in spans if a]   # 作業の日があれば月でなく日で見る（前のフェーズの終わりの区切りを入れない）
    opens, closes = min(days, default=""), max((b for _, b in spans), default="")
    began = _date(_bases(root)[0].get("based_on")) if base else None

    def mine(r):
        if r["what"] == STONE:
            at = _iso(r["due"] or r["now_end"])
            return bool(phase and at and opens and opens <= at and at[:7] <= closes)
        return bool(own) and (r["approved"] and r["phase"] in own or phase in r["at"])

    def counts(r):
        if mine(r):
            return True
        if r["what"] == STONE:
            return r["kind"] in (OVERDUE, UNSURE) and not (r["due"] and began and r["due"] <= began)
        if r["kind"] == UNSURE and not r["due"]:   # 日の決まっていない作業は、前のフェーズの物だけ
            return bool(phase) and then.get(r["phase"] or r["now_phase"], ("", ""))[0][:7] < opens[:7]
        return r["kind"] == OVERDUE or r["kind"] == UNSURE and r["due"] < today
    counted = [r for r in rows if counts(r)]

    late: dict[str, dict[str, int]] = {"milestones": {}, "phases": {}}

    def put(part, name, n):
        if n > 0:
            late[part][name] = max(n, late[part].get(name, 0))
    for r in counted:
        put("phases" if r["what"] == WORK else "milestones", r["phase"] if r["what"] == WORK else r["name"], r["days"])
    for r in rows:   # 日が来る前でも、今の計画が自分で後ろへ延びている分（区切り）
        if r["what"] == STONE and r["approved"] and r["state"] == OPEN and r["due"] and r["now_end"]:
            put("milestones", r["name"], business_days(r["due"], r["now_end"], off))
    for q in then:   # 同じく、フェーズの終わり。足した作業が承認した終わりより後ろへ延びていれば、それも数える
        dues = [r["due"] for r in works if r["phase"] == q]
        due = max(dues) if dues and all(dues) else None   # 日の決まっていない作業があるフェーズは、終わりの日も決まっていない
        ends = [max(r["now_end"], today) for r in works if r["state"] == OPEN and r["now_end"] and (r["phase"] == q or not r["approved"] and r["now_phase"] == q)]
        ends += [r["done_on"] for r in works if not r["approved"] and r["state"] == ENDED and q in own and r["now_phase"] in own | {phase}]
        if due and ends:
            put("phases", q, business_days(due, max(ends), off))
    over = [(k, n) for part in late.values() for k, n in part.items() if n >= line["delay_business_days"]]
    p = _pace(rows, today)

    sent, hazy, lost = [], [], []   # ほかのフェーズにある、このフェーズの残り（終わっていない物・終わったかが分からない物）と、元が分からず残りかもしれない物
    for t in _trails(_layers(root), rows, first) if own else []:
        if not mine(t["row"]):
            if own & t["passed"]:
                (sent if t["row"]["state"] == OPEN else hazy).append(t["row"])
            elif own & t["hidden"]:
                lost.append(t["row"])
    at = lambda x: "・".join(f"{q} {n} 件" for q, n in _tally(r["now_phase"] or r["phase"] for r in x).items())   # noqa: E731
    rest = [f"{phase}の残りの作業 {len(sent)} 件が、ほかのフェーズ（{at(sent)}）にあり、まだ終わっていない"] if sent else []
    rest += [f"{phase}の残りの作業 {len(hazy)} 件（{at(hazy)}）が、終わったかを確かめられない"] if hazy else []
    rest += [f"足した作業の元が記録に無い物が {len(lost)} 件（{at(lost)}）あり、まだ終わっておらず、{phase}の残りかを決められない。"
             f"計画の見直しの記録に、元の作業の印かフェーズの番号か「{NEW}」を書けば決まる"] if lost else []
    have = any(r["approved"] and r["phase"] in own for r in works)
    unknown = _said([r for r in counted if r["kind"] == UNSURE])
    unknown += rest
    unknown += ["承認した計画に、このフェーズの作業が無く、比べられない"] if phase and not have else []
    unknown += ["承認した計画の写しが、承認したときの物かを確かめられない"] if untrusted(root, first) else []

    known = all(r["kind"] in (ON_TIME, LATE, OVERDUE, AHEAD, DROPPED, ADDED) for r in counted)
    return {"late": late, "days": max((n for part in late.values() for n in part.values()), default=0), "over": over, "slow": _below(p, line["progress_ratio"]),
            "pace": p, "ratio": _ratio_text(p), "unknown": unknown, "ok": bool(have and known and not unknown),
            "notes": _notes(root, rows, set(now), {r["mark"] for r in counted}, first), "works": _work_state([r for r in works if mine(r)], phase, set(then), rest, sent, hazy, lost)}


def _work_state(rows: list[dict], phase: str, then: set[str], rest: list[str], sent: list[dict], hazy: list[dict], lost: list[dict]) -> dict:
    """終えるフェーズの、終わっていない作業の数。作業の条件・予定と実績・次へ持ち越す物は、どれもこの結果を読む（別々に数えると、片方だけ「満たす」になる）。
    {open: このフェーズで終わっていない, moved: 終わっていないと言い切れる、ほかのフェーズにある物（承認した計画にあるフェーズへ移した物と、残りとして送った物）,
    away: ほかのフェーズにある、終わっていない物の全部（元が分からず、残りかもしれない物も）, to: {フェーズ: away の件数}, due: いちばん遅い終わりの日,
    unclear: 終わったかを確かめられない件数, unsure: 確かめられないか, said: 文}。sent・hazy・lost は、ほかのフェーズに足した残り（終わっていない・終わったか分からない・元が分からない）で、rest はその文。"""
    rows = [r for r in rows if r["kind"] != DROPPED]
    here = [r for r in rows if r["state"] == OPEN and phase in r["at"]]
    away = [r for r in rows if r["state"] == OPEN and phase not in r["at"]]
    cut = [r for r in away if not set(r["at"]) & then]   # 承認した計画に無いフェーズ: 段の切り直しか先送りかを、言い切れない
    moved, unclear, said = len(away) - len(cut), sum(r["state"] == UNCLEAR for r in rows), _said([r for r in rows if r["state"] == UNCLEAR], False)
    said = ([f"ほかのフェーズへ移した {moved} 件が、まだ終わっていない"] if moved else []) + \
        ([f"新しいフェーズへ移した {len(cut)} 件が、まだ終わっていない（段を切り直したか、先へ送ったかは確かめられない）"] if cut else []) + said + rest
    far = [*away, *sent, *lost]
    ends = [_iso(r["now_end"]) for r in [*here, *far]]
    return {"open": len(here), "moved": moved + len(sent), "away": len(far), "to": _tally(r["now_phase"] or r["phase"] for r in far), "due": max(ends) if ends and all(ends) else "",
            "unclear": unclear + len(hazy), "unsure": bool(cut or rest or unclear), "said": said}


def _notes(root: pathlib.Path, rows: list[dict], now: set[str], counted: set[str], first: bool) -> list[str]:
    """結果を変えないが、承認する人に見せる件数（外した・結んだ・足した・移した・先の見つからない作業）。"""
    out = []
    by = dict(sorted(_dropped(root, first)[0]))
    for what in (WORK, STONE):
        if hit := [r for r in rows if r["what"] == what and r["kind"] == DROPPED]:
            out.append(f"承認した変更（{'・'.join(sorted({by[r['mark']] for r in hit}))}）で計画から外した{what} {len(hit)} 件は、数えていない")
    tied = _linked(root, first)[0]
    if n := sum(r["approved"] and r["mark"] in tied and bool(r["at"]) for r in rows):
        out.append(f"名前の変更を記録した {n} 件は、元の予定の日と比べた")
    works = [r for r in rows if r["what"] == WORK]
    into = _tally(r["now_phase"] for r in works if not r["approved"] and r["state"] != ENDED)
    parts = [("足した", sum(into.values())),
             ("移した", sum(r["approved"] and r["state"] == OPEN and r["phase"] not in r["at"] and r["phase"] in now for r in works)),
             ("見つからない", sum(r["kind"] == UNSURE and r["why"] in (LOST, BLUR) and r["mark"] not in counted for r in works))]
    if any(n for _, n in parts):
        out.append(f"承認した計画と比べると、まだ終わっていない作業に、{'・'.join(f'{k} {n} 件' + (f"（{'・'.join(f'{q} {m} 件' for q, m in into.items())}）" if k == '足した' else '') for k, n in parts if n)}がある")
    return out


def since_first(root: pathlib.Path, today: dt.date, phase: str = "") -> str:
    """始めの計画からの遅れを言う文。版を上げていなければ空。"""
    a, b = baseline(root, True), baseline(root)
    if not a or a.get("version") == b.get("version"):
        return ""
    w = weigh(root, today, phase, True)
    return f"始めの計画（第 {a['version']} 版）からの遅れは {w['days']} 営業日" + ("（始めの計画の作業に、確かめられない物がある）" if w["unknown"] else "")


def late(root: pathlib.Path, today: dt.date, first: bool = False, closing: str = "") -> dict[str, dict[str, int]]:
    """承認した計画からの遅れ（営業日）: {milestones: {名前: 日数}, phases: {名前: 日数}}。遅れの無い物は入れない。1 件ずつの遅れの、いちばん大きい日数である。"""
    return weigh(root, today, closing, first)["late"]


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
            lack += [f"{p}の「{x}」の差の理由" for p in NOTED for x in _stirred(d[p]) if (p, x) not in have]
        if lack:
            out.append(("PV1", f"{at}: {'・'.join(lack)}が無い"))
        if r.get("result") == CHANGE and confirmed(r) and not _s(r.get("based_on")):
            out.append(("PV1", f"{at}: 双方の承認がそろったのに、基準にした日が無い。承認は approve で記録する"))
        if _s(r.get("based_on")) and _unsigned(r):
            out.append(("PV8", f"{at}: 契約の変更が要るのに、変更契約の締結の前に第 {_s(r.get('version'))} 版を基準にしている"))
        if _s(r.get("based_on")) and not _both(r):
            out.append(("PV2", f"{at}: 基準にした第 {_s(r.get('version'))} 版の承認の記録が欠けている（承認した人か日が無い）。履歴から戻す"))
        if _s(r.get("based_on")) and r.get("result") != KEEP and not _s(r.get("copy_sha")):
            out.append(("PV2", f"{at}: 基準にした第 {_s(r.get('version'))} 版の写しの指紋（copy_sha）が無く、承認の後に変わっていないかを確かめられない。履歴から戻す"))
        if _s(r.get("copy_sha")) and _digest(p := copy_path(root, r.get("version"))) != _s(r["copy_sha"]):
            out.append(("PV2", f"{at}: 承認した第 {_s(r.get('version'))} 版の写し（{COPIES}/{p.name}）が"
                               f"{'承認の後に変わっている' if p.exists() else '無い'}。前の版は変えずに残す"))
    return out


def _check_origins(root: pathlib.Path, today: dt.date) -> list[tuple[str, str]]:
    """足した作業の元。承認を待つ案は、1 件でも欠ければ止める。承認の済んだ版は、書き方の誤りは止め、行が無い物は、終わっていない作業に響く分だけを知らせる（前からの案件を止めない）。"""
    layers, out = _layers(root), []
    used = {(i, m) for t in _trails(layers, judge(root, today), False) for i, m, _ in t["lost"]}   # 終わっていない作業に響く、元の無い所
    for i, x in enumerate(layers[1:], 1):
        rid, r = _s(x["r"].get("id")), x["r"]
        if not rid:
            if late_ := {m: why for m, why in x["bad"].items() if (i, m) in used}:
                wait = _s(layers[i - 1]["r"].get("id")) if not _s(layers[i - 1]["r"].get("based_on")) else ""
                out.append(("PV10.小", f"{'。'.join(_bad_text(x, late_))}。終わるまで、前のフェーズの完了の条件が「未確認」になる。"
                            + (f"propose --id {wait} で写しを取り直す" if wait else "propose で新しい版の案を起こす") + "と、元を書く行ができる"))
            continue
        hard = {m: why for m, why in x["bad"].items() if why != NO_ORIGIN or not _s(r.get("based_on"))}
        soft = {m: why for m, why in x["bad"].items() if m not in hard and (i, m) in used}
        out += [("PV10", f"見直し {rid}: {m}。{_how(rid)}") for m in _bad_text(x, hard)]
        out += [("PV10.小", f"見直し {rid}: {m}。終わるまで、前のフェーズの完了の条件が「未確認」になる。{_how(rid)}") for m in _bad_text(x, soft)]
        seen = [_who(x, m) for m, v in x["good"].items() if not v and _alive(layers, i, m) and _looks_left(layers[i - 1], x, x["by"][m])]
        out += [("PV10.小", f"見直し {rid}: 「{NEW}」とした {len(seen)} 件は、前の作業の残りに見える名前である。元を書き忘れていないか（{'・'.join(seen[:5])}{' ほか' if len(seen) > 5 else ''}）")] if seen else []
    return out


def _alive(layers: list[dict], i: int, mark: str) -> bool:
    """i 番目の版で足した作業が、今の計画でまだ終わっていないか。"""
    marks = {mark}
    for a in layers[i:-1]:
        marks = {x["mark"] for m in marks for x in a["mate"].get(m, [])}
    done = {x["mark"]: x["done"] and x["actual"] for x in layers[-1]["works"]}
    return any(not done[m] for m in marks)


def _looks_left(a: dict, b: dict, x: dict) -> bool:
    """「新しい作業」と書いた物の名前が、前の作業の残りに見えるか: 残り・続きなどの字があるか、前のフェーズに同じ名前の作業がある。知らせるだけで、判定には使わない。"""
    names = x["names"]
    if not names or any(HINT.search(n) for n in names[1:]):
        return bool(names)
    ahead = _ahead(x["phase"], a["plan"], b["plan"], a["named"])[1] if x["phase"] in b["plan"] else set(a["plan"])
    same = lambda r: bool(names[3]) and names[3] == r["names"][3] or bool(names[2]) and names[1:3] == r["names"][1:3]   # noqa: E731
    return any(r["phase"] in ahead and r["names"] and same(r) for r in a["works"])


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


def _hushed(root: pathlib.Path, today: dt.date) -> set[str]:
    """起こしたばかりの「遅れ」の見直しが、越えた物として持つ項目。その項目だけは、知らせを重ねない（完了の条件の結果は変えない）。"""
    wait = dt.timedelta(weeks=lines(root)["notice_weeks"])
    return {_s(x) for r in live(root) if r.get("trigger") == "遅れ" and (d := _date(r.get("raised_on"))) and dt.timedelta() <= today - d <= wait for x in r.get("crossed") or []}


def _falling(root: pathlib.Path, today: dt.date) -> list[dict[str, int]]:
    """進み具合が、知らせる線を続けて下回っている週の数え（古い順）。続いていなければ空。"""
    th = lines(root)
    got = [pace(root, today - dt.timedelta(weeks=i)) for i in range(max(1, int(th["notice_weeks"])))]
    return got[::-1] if all(_below(p, th["progress_notice"]) for p in got) else []


def _crossing(root: pathlib.Path, today: dt.date) -> list[str]:
    """今、線を越えている項目の名前（フェーズ・区切り・進み具合の比）。"""
    w = weigh(root, today)
    return [k for k, _ in w["over"]] + ([RATIO] if w["slow"] or _falling(root, today) else [])


def over_text(w: dict, line: dict, quiet: set[str] = frozenset()) -> list[str]:
    """越えている見直しの線を言う文。"""
    hit = [f"{k} {n} 営業日" for k, n in w["over"] if k not in quiet]
    return ([f"承認した計画から {line['delay_business_days']} 営業日以上の遅れ（{'・'.join(hit)}）"] if hit else []) + (
        [f"進み具合の比が {w['ratio']}{'' if w['ratio'].endswith('）') else ' '}で、見直しの線 {line['progress_ratio']:.2f} を下回った"] if w["slow"] and RATIO not in quiet else [])


def crossed(root: pathlib.Path, today: dt.date) -> list[tuple[str, str]]:
    """越えている見直しの線（PV5）・続けて下回っている知らせる線（PV6）・遅れを確かめられない物（PV7.小）。"""
    w, line, quiet = weigh(root, today), lines(root), _hushed(root, today)
    out = [("PV5", m) for m in over_text(w, line, quiet)]
    if w["unknown"]:
        lost = any("今の計画に無い" in x for x in w["unknown"])
        out.append(("PV7.小", f"{'見つからない作業か区切りがあり、' if lost else ''}遅れを確かめられない（未確認）。{'。'.join(w['unknown'])}。"
                    + ("名前を直しただけなら link で前の作業と今の作業を結び、計画を変えたなら propose で新しい版の案を起こす。承認した変更で減らした作業は、drop で変更の番号を残す（候補と全件は check --all に出る）" if lost
                       else "終わった日・終わりの日を原本に書く")))
    if RATIO not in quiet and (falling := _falling(root, today)):
        out.append(("PV6", f"進み具合の比が {len(falling)} 週続けて {line['progress_notice']:.2f} を下回っている（{' → '.join(f'{_ratio(p) or 0:.2f}' for p in falling)}）"))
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
    found += [("PV1", m) for m in _dropped(root)[1] + _linked(root)[1]] if base else []
    if base:
        found += _check_origins(root, today) + _check_triggers(root, base) + crossed(root, today) + _check_drift(root, base)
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
    print(f"init: {FILE} を置いた。始めの計画は propose --trigger {FIRST} で写しを取る。"
          "差の 1 枚（Excel）は、その前に tailor.py set DOC-P21 作成=作成する で作ると決めると出る")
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
        now, was, old = current(root), _was(copy_of(root, r["version"])), _before(root, r)
        fields = {"raised_on": today.isoformat(), "seen": _counts(root), "work": now["work"]}
        if old:   # 足した作業の行を、取り直した写しに合わせる（書いてある元は残す）
            fields["added"] = _added(_was(baseline(root)), _was(now), _linked(root)[0], _kept(_rows(r, "added"), was, _was(now)))
        _write_copy(root, r["version"], now, today)
        text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), fields)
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
           "asks": [], "notes": [], "added": [], "alternatives": [], "meeting": "",
           **{f"approved_{side}_{k}": "" for side, _ in CL.APPROVALS for k in ("by", "on")},
           "contract_change": "", "contract_signed_on": "", "based_on": "", "copy_sha": "", "withdrawn_by": "", "withdrawn_on": "", "withdrawn_reason": "", "crossed": _crossing(root, today) if trigger == "遅れ" else [],
           "seen": _counts(root), "work": now["work"]}
    if not keep and not first:   # 理由を書く行を先に置く（理由は人が書く）
        d = compare(baseline(root), now)
        old = rows[-1] if withdrawn(rows[-1]) else {}   # 取り下げて出し直すときは、人が書いた文を引き継ぐ（承認と契約の要否は引き継がない）
        row |= {k: old[k] for k in ("asks", "alternatives", "meeting") if old.get(k)}
        why = {(n.get("part"), _s(n.get("item"))): _s(n.get("why")) for n in _rows(old, "notes")}
        row["notes"] = [{"part": p, "item": x[0], "why": why.get((p, x[0]), "")} for p in NOTED for x in d[p] if x[1] != x[2]]
        row["notes"] += [{"part": "日程", "item": x, "why": why.get(("日程", x), "")} for x in _stirred(_moves(baseline(root), now, _linked(root)[0], {}, [], 0))]
        row["added"] = _added(_was(baseline(root)), _was(now), _linked(root)[0], _kept(_rows(old, "added"), _was(copy_of(root, old.get("version"))), _was(now)))
    text = (root / FILE).read_text(encoding="utf-8")
    text = append_rows(text, "reviews", [row]) if rows else _put_reviews(text, [row])
    if not keep:
        _write_copy(root, version, now, today)
    _save(root, text)
    print(f"propose: 見直し {row['id']} を起こした（{'計画は変えない' if keep else f'第 {version} 版の案。{COPIES}/v{version}.yaml に写しを取った'}）。"
          "差の理由・ほかの案・契約の変更の要否を書いてから、承認を受ける"
          + (f"。足した作業 {len(row['added'])} 件の元（added の from）も書く" if row["added"] else ""))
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
        if bad := unsourced(root, rid):   # どのフェーズの残りかが分からないまま、承認させない
            return _no(f"approve: {'。'.join(bad)}。{_how(_s(rid))}")
        if lack := [x for x in _stirred(move_rows(root, rid)) if not _notes_of(r, "日程").get(x)]:   # 遅れを消した版を、知らないまま承認させない
            return _no(f"approve: 承認した計画からの動き（{'・'.join(lack)}）の理由が無い。見直し {rid} の notes に、part: 日程・item: 上の名前・why: 理由を書いてから承認を受ける")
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


def _add_row(root: pathlib.Path, key: str, rows: list[dict]) -> None:
    text = (root / FILE).read_text(encoding="utf-8")
    doc = _load(root / FILE)
    if key in doc and not _rows(doc, key):   # 空の欄（linked: []）は、行のある形に置き換える
        text = re.sub(rf"(?m)^{key}:.*\n?", "", text)
    _save(root, append_rows(text, key, rows) if _rows(doc, key) else text.rstrip("\n") + "\n" + _dump({key: rows}))


def _unfound(root: pathlib.Path) -> list[dict]:
    """承認した計画にあって、今の計画に見つからない物（外した物と、同じ名前のどれか決められない物は入れない）。"""
    return [r for r in judge(root, dt.date.today()) if r["approved"] and r["kind"] == UNSURE and r["why"] == LOST]


def drop(root: pathlib.Path, works: list[str], by: str, on: str, change: str = "", phase: str = "") -> int:
    """承認した変更で減らした作業か区切りを、遅れの数え方から外す記録。変更管理台帳で承認した番号が要る。今の計画に無い物だけを外せる。phase は、そのフェーズの見つからない作業を全部。"""
    if not baseline(root):
        return _no("drop: 承認した計画が無い")
    have = {r["mark"]: r for r in _unfound(root)}
    works = [*works, *(m for m, r in have.items() if phase and r["phase"] == phase and m not in works)]
    if not works or (bad := [x for x in works if x not in have]):
        return _no(f"drop: 今の計画に見つからない作業の印（--work か --phase）が要る。印は check --all に出る{f'（{chr(12539).join(bad)} は無い）' if works else ''}")
    row = {"version": baseline(root)["version"], "works": works, "by": by, "on": on, "change": change}
    if why := _drop_error(root, row):
        return _no(f"drop: {why}")
    row["on"] = _date(on).isoformat()
    _add_row(root, "dropped", [row])
    print(f"drop: {len(works)} 件を、{change} で減らした物として外した。件数と番号はフェーズ完了の報告に出る")
    return 0


def link(root: pathlib.Path, pairs: dict[str, list[str]], by: str, on: str) -> int:
    """名前を直しただけの作業か区切りを、「前の物 → 今の物」で結ぶ記録（分けたときは今の物を並べる）。遅れは承認した日から数えるので、結んでも隠れない。
    結べるのは、今の計画に見つからない物と、承認した計画に無い物だけ。"""
    if not baseline(root):
        return _no("link: 承認した計画が無い")
    if not _s(by) or not _date(on):
        return _no("link: 確かめた人（--by）と、日（--on YYYY-MM-DD）が要る")
    have, free = {r["mark"]: r for r in _unfound(root)}, {r["mark"]: r for r in judge(root, dt.date.today()) if not r["approved"]}
    bad = [x for a, to in pairs.items() for x in ([a] if a not in have else []) + [b for b in to if b not in free or a in have and free[b]["what"] != have[a]["what"]]]
    if not pairs or bad or not all(pairs.values()):
        return _no(f"link: 今の計画に見つからない物の印（--work）と、承認した計画に無い物の印（--to）が要る。印は check --all に出る{f'（{chr(12539).join(bad)} は使えない）' if bad else ''}")
    _add_row(root, "linked", [{"version": baseline(root)["version"], "work": a, "to": list(to), "by": by, "on": _date(on).isoformat()} for a, to in pairs.items()])
    print(f"link: {len(pairs)} 件を、名前の変わった同じ物として結んだ。遅れは、承認した計画の日から数える")
    return 0


def origin(root: pathlib.Path, rid: str, phase: str = "", full: bool = False) -> int:
    """見直し rid の版で足した作業の、元を書く行（added）を置く。書いてある行は変えない。元に書ける、前の版の作業の印も出す。元そのものは埋めない。承認の済んだ版にも置ける（前からの案件に書き足すため）。"""
    layers = _layers(root)
    i = next((i for i, x in enumerate(layers) if i and _s(x["r"].get("id")) == _s(rid) and _s(rid)), 0)
    if not i:
        return _no(f"origin: 見直し {rid} は、前の版と比べられる見直しでない（始めの計画・変えない見直し・取り下げた案には、足した作業の元を書かない）")
    a, b = layers[i - 1], layers[i]
    have = _rows(b["r"], "added")
    rows = [{"mark": x["mark"], "name": _label(x["names"]), "phase": x["phase"], "from": ""} for x in b["extra"] if x["mark"] not in {_s(r.get("mark")) for r in have}]
    if rows:
        _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"added": [*have, *rows]}))
    print(f"origin: 見直し {rid} で足した作業は {len(b['extra'])} 件。元を書く行を {len(rows)} 件置いた。元がまだ無いか使えない物は {len(b['bad'])} 件")
    print(f"  {_how(_s(rid))}")
    was = [x for x in a["works"] if not phase or x["phase"] == phase]
    print(f"前の版（第 {_s(a['r'].get('version'))} 版）の作業の印{f'（{phase}）' if phase else ''}:")
    for x in was if full or phase else was[:SHOWN]:
        print(f"  印 {x['mark']}: {x['phase']}・{_label(x['names'])}・{x['end'] or '日は未定'}")
    if len(was) > SHOWN and not full and not phase:
        print(f"  ほか {len(was) - SHOWN} 件（--phase 名前 でフェーズを絞るか、--all で全件を出す）")
    print("大日程のフェーズの番号: " + ("・".join(f"{k} {q}" for k, q in (b["ids"] or layers[-1]["ids"]).items()) or "無い"))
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


def _show(root: pathlib.Path, today: dt.date, full: bool = False) -> int:
    if not (root / FILE).exists():
        print(f"check: 記録の原本 {FILE} が無い（計画の見直しを始めていない）。init で置く")
        return 0
    res = check(root, today)
    for lv, code, msg in res:
        print(f"{'エラー' if lv == 'error' else '警告'} {code} {msg}")
    print(f"進み具合の比: {'まだ出せない' if progress(root, today) is None else _ratio_text(pace(root, today))}")
    if any(got := outside(root)) and baseline(root):
        print(f"計画に無い作業: {got[0]} 件（うち終わった物 {got[1]} 件）。進み具合の比には入れていない")
        print(f"承認した計画にあって、今の計画に見つからない作業: {got[2]} 件。名前を変えたか、分けたか、消した物。終わったかは未確認で、進み具合の比には入れていない")
    if rows := _unfound(root):
        for r in rows if full else rows[:SHOWN]:
            print(f"  印 {r['mark']}: {r['phase'] or STONE}・{r['name']}・{r['end'] or '日は未定'} に終わる予定だった{r['what']}")
        if len(rows) > SHOWN and not full:
            print(f"  ほか {len(rows) - SHOWN} 件（全件は check --all で出す）")
        print("  名前を直しただけの物は、link --work 印 --to 今の印 --by 人 --on YYYY-MM-DD で結ぶ（今の印と、結ぶ候補は check --all に出る）")
        print("  承認した変更で減らした物は、drop --work 印（フェーズの全部は --phase 名前）--change 変更の番号 --by 人か会議体 --on YYYY-MM-DD で外す")
    if full:
        for r in judge(root, today):
            if not r["approved"] and r["state"] != ENDED or not r["approved"] and rows:
                print(f"  足した印 {r['mark']}: {r['now_phase'] or STONE}・{r['name']}・{r['end'] or '日は未定'}（{r['state']}）")
        if pairs := candidates(root):
            print(f"名前を直しただけに見える組 {len(pairs)} 件。どれも同じ作業なら、link --all --by 人 --on YYYY-MM-DD でまとめて結ぶ（違う組が混ざるときは、--work と --to で 1 件ずつ結ぶ）")
            for a, b in pairs:
                print(f"  {a['mark']} {a['name']} → {b['mark']} {b['name']}（{a['phase']}・{a['end']}）")
    for lab, first in (("直近に承認した計画から", False), ("始めの計画から", True)):
        lag = [f"{k} {n} 営業日" for part in late(root, today, first).values() for k, n in part.items()]
        print(f"{lab}の遅れ: {'・'.join(lag) or '無い'}")
    print(f"check: 見直し {len(reviews(root))} 件。エラー {sum(x[0] == 'error' for x in res)}・警告 {sum(x[0] == 'warn' for x in res)}")
    return 1 if any(x[0] == "error" for x in res) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "check", "propose", "approve", "sign", "withdraw", "drop", "link", "origin"])
    ap.add_argument("review", nargs="?", default="", help="見直しの番号（approve・sign・withdraw・origin）")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--today", default="", help="確かめる日（YYYY-MM-DD。無ければ今日）")
    ap.add_argument("--trigger", default="", help="・".join([FIRST, *TRIGGERS]))
    ap.add_argument("--ref", action="append", default=[], help="きっかけの元の番号（フェーズ・リスク・決定など）")
    ap.add_argument("--change", action="append", default=[], help="変更管理台帳の番号（追加開発・変更のとき）")
    ap.add_argument("--reason", default="")
    ap.add_argument("--keep", action="store_true", help="計画を変えないと残す")
    ap.add_argument("--id", default="", help="写しを取り直す見直しの番号")
    ap.add_argument("--side", default="", help="・".join(SIDES))
    ap.add_argument("--work", action="append", default=[], help="承認した計画の作業か区切りの印（drop・link。check に出る）")
    ap.add_argument("--to", action="append", default=[], help="今の計画の作業か区切りの印（link。check --all に出る。分けたときは並べる）")
    ap.add_argument("--phase", default="", help="フェーズの名前（drop: 今の計画に見つからない作業をまとめて外す。origin: 印を出す前の作業を絞る）")
    ap.add_argument("--all", action="store_true", help="check・origin: 印（check は結ぶ候補も）を全件出す。link: 候補をまとめて結ぶ")
    ap.add_argument("--by", default="")
    ap.add_argument("--on", default="")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    today = _date(a.today) or dt.date.today()
    if a.cmd in ("approve", "sign", "withdraw", "drop", "link") and LA.refuse(root, f"plan_review.py {a.cmd}"):
        return 1
    if a.cmd == "init":
        return init(root)
    if a.cmd == "check":
        return _show(root, today, a.all)
    if a.cmd == "propose":
        return propose(root, a.trigger, a.ref, a.change, a.reason, a.keep, today, a.id)
    if not (root / FILE).exists():
        return _no(f"{a.cmd}: 記録の原本 {FILE} が無い")
    if a.cmd == "drop":
        return drop(root, a.work, a.by, a.on, (a.change or [""])[0], a.phase)
    if a.cmd == "link":
        pairs = {x["mark"]: [y["mark"]] for x, y in candidates(root)} if a.all else {a.work[0]: a.to} if len(a.work) == 1 else {}
        return link(root, pairs, a.by, a.on)
    if a.cmd == "origin":
        return origin(root, a.review, a.phase, a.all)
    if a.cmd == "withdraw":
        return withdraw(root, a.review, a.by, a.on, a.reason)
    return approve(root, a.review, a.side, a.by, a.on) if a.cmd == "approve" else sign(root, a.review, a.on)


if __name__ == "__main__":
    sys.exit(main())
