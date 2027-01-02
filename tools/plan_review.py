#!/usr/bin/env python3
"""plan_review — 計画の見直し（DOC-P21。原本は docs/00-project/plan-reviews.yaml と plan-baselines/v{N}.yaml）。

新規の PJ と追加開発で同じ入口を使う（追加開発は変更の番号を --change で渡す）。
  uv run python tools/plan_review.py init                                    # 記録の原本を置く
  uv run python tools/plan_review.py check                                   # 見直しの線・きっかけ・記録の欠けを一覧にする（エラーがあれば終了コード 1）
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-2 --reason "…"   # 今の計画の写しを取り、次の版の案を起こす
  uv run python tools/plan_review.py propose --trigger 変更 --change CR-002 --reason "…"
  uv run python tools/plan_review.py propose --trigger フェーズの終わり --ref PH-3 --reason "…" --keep   # 計画を変えないと残す（版は上げない）
  uv run python tools/plan_review.py propose --id 2                          # 起こした案の写しを、今の計画で取り直す（承認の前だけ）
  uv run python tools/plan_review.py origin 2 --phase 設計                     # 足した作業の元（どの作業かフェーズの残りか、新しい作業か）を書く行を置き、行ごとの候補と、元に書ける前の作業の印を出す
  uv run python tools/plan_review.py approve 2 --side 発注元 --by 会議体か人 --on YYYY-MM-DD       # 人の承認を記録する
  uv run python tools/plan_review.py sign 2 --on YYYY-MM-DD                  # 変更契約の締結日を記録する
  uv run python tools/plan_review.py drop --work 印 --by 会議体か人 --on YYYY-MM-DD --change CR-002 # 承認した変更で減らした作業を、遅れの数え方から外す（フェーズの全部は --phase 名前）
  uv run python tools/plan_review.py withdraw 2 --by 会議体か人 --on YYYY-MM-DD --reason "…"        # 断られた案・承認の途中で変える案を取り下げる（記録は残る）

道具は、金額と日付を決めない（PJ 計画と見積の原本に人が書いた値を写すだけ）。承認も埋めない（人が承認した後に、その記録として打つ。
AI の判断で打たない）。差は原本に書かず、写しと写しから毎回出す。理由・ほかの案・決めてほしいこと・契約の変更の要否は人が書く。
版が基準になるのは、受託側と発注元が承認し、契約の変更が要るときは変更契約を締結した後である（変更管理台帳と同じ。モデル契約 第 33・37 条）。
承認した計画の写しを版ごとに 1 つ残すのは、commit の番号だけでは、浅い写しやマージの仕方で前の版が読めなくなるためである。

遅れは、承認した計画と今の計画の和集合を、作業と区切りの 1 件ずつに分けて数える（judge。分けは KINDS の 7 つ）。「線を越えていない」と言うのは、どの物にも終わった日の記録があり、
線の内だと言えたときだけで、言えない物（相手が見つからない・終わった日が無い・日が未定・比べる作業が無い・写しが変わった）が 1 件でもあれば未確認とする。見直しを起こしても、この結果は変わらない。

同じ作業・同じフェーズかは、plan.yaml の行の変わらない印 uid だけで見分ける（tools/wbs_uid.py。init と propose が空の行に振る）。名前・番号・日・並びからは推し量らない。
足した行がどの作業の残りかは、見直しの記録（reviews の added）に書いた元だけで決める。元をたどり、行が通ったフェーズの全部を、その行が終わるまで「満たさない」とする（ほかのフェーズへ移した行も同じ）。
無くなったフェーズ（分けた・束ねた）は、記録（moved_phases）に書いた行き先のフェーズで見る。段と一緒に行き先へ入った行は入った先だけ、ほかのフェーズへ移した行と番号で書いた元は行き先の全部に出す。
手順は、行の中の名前だけで見分ける。名前を直した手順と、承認した変更で無くした手順は、記録（renamed_steps）に書く。
元が無い行・重なった印・記録の無いまま消えた行と手順・行き先の無いフェーズを通った行は、終わったと言わずに「未確認」とする。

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
import wbs_uid as U  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402

FILE = "docs/00-project/plan-reviews.yaml"
COPIES = "docs/00-project/plan-baselines"
PHASES = "docs/00-project/phases.yaml"
FIRST = "契約"   # 第 1 版だけのきっかけ
TRIGGERS = ["フェーズの終わり", "変更", "遅れ", "範囲か体制の変化", "リスクか課題", "制度か方針"]
RESULTS = ["見直す", "変えない"]
CHANGE, KEEP = RESULTS
SIDES = {label: side for side, label in CL.APPROVALS}   # 受託側 → vendor・発注元 → client
OTHER = "ほかの動き"   # どの節にも書いていない違いが、自分で入る節（_other_lines）
PARTS = ["範囲", "日程", "費用", "体制", "リスク", "成果物の一覧", OTHER]
LINES = {"delay_business_days": 10, "progress_ratio": 0.80, "progress_notice": 0.90, "notice_weeks": 2}
UNITS = {"screens": "画面", "functions": "機能", "reports": "帳票", "interfaces": "外部IF"}   # 1 件 1 冊の設計書（目録の each.of）→ 範囲の単位
AGREED = {"scope": "範囲", "milestones": "里程標", "cost": "金額", "staffing": "人数", "meetings": "会議体", "documents": "成果物の一覧", "gates": "大日程のゲート", "lines": "見直しの線",
          "holidays": "休日", "dates": "日付の表", "assumptions": "前提"}   # 承認を受ける中身（作業の細かい日付とリスクは入れない）
NO_STAFF = "人数は原本に無い"
SAME = "変わらない"
CHECKS = {   # 番号 → (重さ, 知らせること)。重さは spec_check と同じ（error は止める・warn は知らせる）
    "PV1": ("warn", "記入の欠けと、選べない値（始めの計画の承認が無い・差の理由が無い など）"),
    "PV2": ("error", "承認した版の写しが無いか、写しか足した作業の元が承認の後に変わった（承認の欄が消えた場合も）"),
    "PV3": ("error", "フェーズを承認したのに、計画を見直した記録が無い（変えない場合も残す）"),
    "PV4": ("warn", "日程か費用の変わる変更・範囲の数の変化があるのに、見直した記録が無い"),
    "PV5": ("warn", "見直しの線を越えた（遅れの営業日・進み具合の比）"),
    "PV6": ("warn", "進み具合の比が、知らせる線を続けて下回った"),
    "PV7": ("error", "承認した計画と金額・里程標・大日程のゲート・工数の合計のどれかが違うのに、新しい版の案が無い（待つ案と違う場合も）"),
    "PV7.小": ("warn", "承認した計画か、承認を待つ案と、今の計画が違う（遅れを確かめられない作業か区切りがある場合も）"),
    "PV8": ("error", "契約の変更が要るのに、締結の前に新しい計画を基準にした"),
    "PV9": ("warn", "計画の人数が、参画者の表か体制の表の備考と食い違う（どちらが正しいかは人が決める）"),
    "PV10": ("error", "足した作業の元（どの作業かフェーズの残りか、新しい作業か）が見直しの記録に無いか、使えない"),
    "PV10.小": ("warn", "承認の済んだ版か、案を起こした後に足した作業の元が記録に無い。新しい作業とした物の名前が、残りに見える"),
    "PV11": ("error", "作業の行か大日程のフェーズか区切りに、変わらない印（uid）が無いか、重なっている"),
    "PV11.小": ("warn", "同じ印を別の作業に使ったように見える。名前が同じフェーズの印が、前の版と違う"),
    "PV12": ("error", "前の版にあった作業の行が、外した記録も引き継ぎの記録も無いまま消えた"),
    "PV13": ("error", "無くなったフェーズ・区切りの行き先か、無くなった手順の今の名前が、見直しの記録に無いか、使えない"),
    "PV13.小": ("warn", "案を起こした後に無くなったフェーズか区切りか手順の行き先が、見直しの記録に無い"),
    "PV14": ("error", "大日程のフェーズの番号が無いか重なっている。工程の番号が無く、名前だけでつながっている"),
}
HEAD = """# 計画の見直しの記録（DOC-P21）。tools/plan_review.py が行と写しを作る。前の版の行と写し（plan-baselines/）は消さない。
# 理由・決めてほしいこと（asks）・差の理由（notes）・ほかの案（alternatives）・契約の変更の要否（contract_change）は人が書く。承認は人がし、approve で記録する。
# 足した作業の元（added の from）も人が書く。承認の後は変えない。uid は道具が振る印で、人は直さない。
# moved_phases は無くなったフェーズの行き先、moved_milestones は無くなった区切りの行き先と理由、renamed_steps は無くなった手順の今の名前。propose が空の行を置き、to を人が書く（wbs_plan.py phases --write で分けたフェーズは道具が書く。違えば直す）。version は道具が書く（前の版の番号）。承認の後は変えない。
# 断られた案・承認の途中で変える案は、withdraw で取り下げてから新しい案を起こす（行と写しは残り、版の番号は使い回さない）。
# thresholds は見直しの線。始めの値であり、広い出典は無い（0.80 は実務の記事 1 社の例、ほかは例）。案件ごとに変えてよい。緩める直しは、次の版の承認から効く（それまでは、承認した線で見る）。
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


def _own_lines(root: pathlib.Path) -> dict:
    """原本に書いてある見直しの線。書いていない値と数でない値は始めの値にする。"""
    mine = _load(root / FILE).get("thresholds")
    mine = mine if isinstance(mine, dict) else {}
    return {k: mine[k] if E.num(mine.get(k)) is not None else v for k, v in LINES.items()}


def _looser(key: str, was, now) -> bool:
    """線 key を was から now にすると、遅れを見つけにくくなるか（日数と週は大きいほど、比は小さいほど緩い）。"""
    return now < was if key.startswith("progress") else now > was


def lines(root: pathlib.Path) -> dict:
    """見直しの線。直近に承認した計画の線より緩めた値は、次の版を承認するまで効かない。"""
    was = baseline(root).get("lines") or {}
    return {k: was[k] if k in was and _looser(k, was[k], v) else v for k, v in _own_lines(root).items()}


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


def _phase_rows(plan: dict) -> list[dict]:
    """大日程のフェーズの行 [{uid, id, name, start, end, wbs}]。uid が無い行と、重なった 2 つ目からの行は、仮の印（? で始まる）にする。"""
    ms, out, seen = plan.get("master_schedule"), [], set()
    for i, p in enumerate(_rows(ms if isinstance(ms, dict) else {}, "phases"), 1):
        uid = _s(p.get("uid"))
        w = p.get("wbs")
        out.append({"uid": uid if uid not in ("", U.NEW_PHASE) and uid not in seen else f"?{i}", **{k: _s(p.get(k)) for k in ("id", "name", "start", "end", "gate")}, "wbs": [_s(x) for x in (w if isinstance(w, list) else [w])]})
        seen.add(uid)
    return out


def plan_rows(plan: dict) -> list[dict]:
    """今の計画の作業の行（wbs.items の 1 行ずつ）: [{uid, twin: 重なった印, pid: フェーズの uid, phase: フェーズの名前, names: [領域, 範囲, 作業, 成果物], steps: [{key, step, start, end, days, done, actual}]}]。
    日付の決まっていない手順も落とさない（start・end は空）。大日程に番号も名前も無い工程は、pid を「/」と工程の名前にする。uid が無い行と、重なった 2 つ目からの行は、仮の印（? で始まる）にする。"""
    wbs, off = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}, _holidays(plan)
    phases = W.phases_of(plan)
    number, home = {name: no for no, name, _, _ in reversed(phases)} | {no: no for no, *_ in phases}, {no: (f"/{name}", name) for no, name, _, _ in phases}   # 工程は番号で引き、無ければ名前で引く
    rows = _phase_rows(plan)[::-1]   # 2 つのフェーズに書いた工程は、先のフェーズに入れる
    for p in rows:   # 大日程に番号の無い工程は、この計画の中の同じ名前のフェーズに入れる（版をまたいで名前を比べるのではない）
        home |= {no: (p["uid"], p["name"]) for no, name, _, _ in phases if p["name"] and name == p["name"]}
    for p in rows:
        home |= {x: (p["uid"], p["name"]) for x in p["wbs"]}
    out, seen = [], set()
    for i, it in enumerate(_rows(wbs, "items"), 1):
        no, uid = number.get(_s(it.get("phase")), _s(it.get("phase"))), _s(it.get("uid"))
        pid, phase = home.get(no, (f"/{no}", no))
        steps = [{"step": _s(lf["step"]), "start": _iso(lf["start"]), "end": _iso(lf["end"]), "days": _work_days(lf, off), "done": lf["status"] == "完了", "actual": lf["actual_end"]} for lf in W.expand(it, wbs)]
        out.append({"uid": uid if uid and uid not in seen else f"?{i}", "twin": uid if uid in seen else "", "pid": pid, "phase": phase,
                    "names": [_s(it.get(k)) for k in ("area", "scope", "task", "deliverable")], "steps": _keyed(steps)})
        seen.add(uid)
    return out


def loose_phases(plan: dict) -> list[str]:
    """工程の番号が大日程に無く、名前だけでつながっているフェーズを言う文。名前を直すとつながりが切れ、作業がどのフェーズの条件にも出なくなる。"""
    rows = _phase_rows(plan)
    have = {x for p in rows for x in p["wbs"]}
    return [f"大日程のフェーズ「{name}」（{p['id'] or '番号なし'}）の wbs に、工程の番号 {no} が無く、名前だけでつながっている。{U.PLAN} の大日程のこの行の wbs に \"{no}\" を足す"
            for no, name, *_ in W.phases_of(plan) if no not in have for p in rows if p["name"] and p["name"] == name]


def number_errors(rows: list[dict]) -> list[str]:
    """番号（id）が無いか、ほかと重なる大日程のフェーズを言う文。フェーズ完了は番号でフェーズを引くので、作業がどの条件にも出ないか、ほかのフェーズの作業を見てしまう。"""
    by: dict[str, list[str]] = {}
    for p in rows:
        by.setdefault(_s(p.get("id")), []).append(f"「{_s(p.get('name'))}」")
    how = f"{U.PLAN} の大日程の行の id に、ほかと重ならない番号を書く"
    return [f"大日程のフェーズ{'・'.join(names)}に番号（id）が無い。{how}" if not no else f"大日程のフェーズ{'・'.join(names)}の番号（id）が、どれも {no} になっている。{how}"
            for no, names in by.items() if not no or len(names) > 1]


def phase_errors(plan: dict) -> list[str]:
    """大日程のフェーズの番号と、工程とのつながりの誤り（PV14）。"""
    return number_errors(_phase_rows(plan)) + loose_phases(plan)


def _keyed(steps: list[dict]) -> list[dict]:
    """手順に、行の中での名前 key を付ける（同じ名前の 2 つ目からは「名前#2」）。"""
    seen: dict[str, int] = {}
    for s in steps:
        seen[s["step"]] = seen.get(s["step"], 0) + 1
        s["key"] = s["step"] if seen[s["step"]] == 1 else f"{s['step']}#{seen[s['step']]}"
    return steps


@functools.lru_cache(maxsize=8)
def _plan_at(path: pathlib.Path, stamp: int, size: int) -> list[dict]:
    return plan_rows(_load(path))


def _now(root: pathlib.Path) -> list[dict]:
    """今の計画の行（plan_rows）。計画が変わらない間は 1 度だけほどく（1 回の確かめで何度もたどるため）。返した物は書き換えない。"""
    path = E.find(root, "plan.yaml")
    if not path or not path.exists():
        return []
    st = path.stat()
    return _plan_at(path, st.st_mtime_ns, st.st_size)


def _works(plan: dict) -> dict[str, list]:
    """写しに持つ作業の行: {uid: [フェーズの uid, フェーズの名前, [領域, 範囲, 作業, 成果物], [[手順, 開始, 終わり, 日数], …]]}。日が未定なら空。"""
    return {r["uid"]: [r["pid"], r["phase"], r["names"], [[s["step"], s["start"], s["end"], s["days"]] for s in r["steps"]]] for r in plan_rows(plan)}


def _was(copy_: dict) -> list[dict]:
    """写しの作業の行を、今の計画の行（plan_rows）と同じ形にする（終わったかは持たない）。"""
    return [{"uid": k, "pid": v[0], "phase": v[1], "names": v[2], "steps": _keyed([dict(zip(("step", "start", "end", "days"), s)) for s in v[3]])} for k, v in (copy_.get("works") or {}).items()]


def ended_in(plan: dict, rows: list[dict] | None = None, day: dt.date | None = None) -> dict[str, str]:
    """計画の中で、もう終わっている物 {印: 終わった日}。day より先の日の実績は、終わったとみない。印は、行の uid・行の uid#手順・区切りの uid。写しに持ち、後で消えたときに、終わっていたかを見分ける。"""
    out = {_s(m.get("uid")): d.isoformat() for m in _rows(plan, "milestones") if _s(m.get("uid")) and (d := _date(m.get("actual"))) and (not day or d <= day)}
    return out | {(x["uid"] if s["step"] == W.ONE_ROW else f"{x['uid']}#{s['key']}"): s["actual"].isoformat() for x in (plan_rows(plan) if rows is None else rows) for s in x["steps"] if s["done"] and s["actual"] and (not day or s["actual"] <= day)}


def uid_errors(plan: dict) -> list[str]:
    """変わらない印が無いか、重なっている行を言う文。"""
    return U.blanks(plan) + U.doubles(plan)


def _holidays(plan: dict) -> set[dt.date]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    return {d for h in wbs.get("holidays") or [] if (d := W.to_date(h.get("date") if isinstance(h, dict) else h))}


def business_days(a: dt.date, b: dt.date, off: set[dt.date]) -> int:
    """a の次の日から b までの営業日の数（b が a より前なら 0）。"""
    return sum(1 for i in range(1, (b - a).days + 1) if (d := a + dt.timedelta(days=i)).weekday() < 5 and d not in off)


def _work_days(lf: dict, off: set[dt.date]) -> int:
    return 0 if not lf["start"] or not lf["end"] else max(1, business_days(lf["start"] - dt.timedelta(days=1), lf["end"], off))


def _work(root: pathlib.Path) -> dict[str, str]:
    """工数の合計の指紋（見積の行の合計と、WBS の行の合計）。変わったかだけを見分け、数は写しに書かない（金額と並ぶと単金が割り出せる）。
    WBS は、工数の無い行が残る間は合計が決まらないので持たない。"""
    plan, est = _source(root, "plan.yaml"), _source(root, "estimate.yaml")
    rows, missing, _ = E.wbs_efforts(plan)
    totals = {"estimate": sum(E.num(r.get("effort_days")) or 0 for r in _rows(est, "items")), "wbs": 0 if missing else sum(r["days"] for r in rows)}
    return {k: hashlib.sha256(f"{k}:{v:.2f}".encode()).hexdigest()[:16] for k, v in totals.items() if v}


def current(root: pathlib.Path, today: dt.date | None = None) -> dict:
    """今の計画の写し。today は写しを取る日。金額は工程ごとの合計だけを持ち、単金と工数は持たない（工数の合計は、変わったかを見分ける指紋だけ）。"""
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
        "milestones": [{**({"uid": u} if (u := _s(m.get("uid"))) else {}), "name": _s(m.get("name")), "date": _s(m.get("date")), **({"gate": g} if (g := _s(m.get("gate"))) else {})} for m in _rows(plan, "milestones")],
        "dates": [{"name": _s(d.get("what")), "date": _s(d.get("date"))} for d in _rows(plan, "dates")],
        "assumptions": _assumptions(plan, est),
        "lines": _own_lines(root),
        "cost": [{"name": k, "amount": v} for k, v in cost.items()],
        "staffing": staffing(plan),
        "meetings": [{"name": _s(m.get("name")), "frequency": _s(m.get("frequency") or m.get("cadence"))} for m in meetings],
        "risks": [{k: _s(r.get(k)) for k in ("id", "text", "impact", "likelihood", "response")} for r in _rows(_source(root, "risks.yaml"), "items")
                  if r.get("kind") == "リスク" and _s(r.get("status")) not in CLOSED],
        "closed": {_s(r.get("id")): _s(r.get("status")) for r in _rows(_source(root, "risks.yaml"), "items") if r.get("kind") == "リスク" and _s(r.get("status")) in CLOSED},
        "documents": _documents(root),
        "phases": [{k: v for k, v in p.items() if k != "wbs"} for p in _phase_rows(plan)],
        "holidays": sorted(d.isoformat() for d in _holidays(plan)),
        "works": _works(plan),
        "ended": ended_in(plan, None, today),
        "work": _work(root),
    }


CLOSED = {"完了": "（終わった）", "取り下げ": "（取り下げた）", "削除": "（削除した）"}   # 閉じたリスクの状況 → 差の言い方


def _assumptions(plan: dict, est: dict) -> list[str]:
    """客先に出す前提（PJ 計画の前提と、見積の前提）。"""
    method = est.get("method") if isinstance(est.get("method"), dict) else {}
    return [x for v in (plan.get("assumptions"), method.get("common_assumptions")) if isinstance(v, list) for x in map(_s, v) if x]


def _gates(copy_: dict) -> dict[str, str]:
    """写しの大日程のゲート {フェーズの uid: ゲート}。"""
    return {_s(p.get("uid")): g for p in _rows(copy_, "phases") if (g := _s(p.get("gate")))}


def _apart(a: dict, b: dict) -> list[str]:
    """2 つの写しで、承認を受ける中身（AGREED）のうち違う物。"""
    return [k for k in AGREED if (bool(_gate_moves(a, b)) if k == "gates" else (a.get(k) or None) != (b.get(k) or None))]


def _gate_moves(a: dict, b: dict) -> list[tuple[str, str, str]]:
    """大日程のゲートの動き [(フェーズの uid, 前, 後)]。無くなったフェーズのゲートが、そのままほかのフェーズへ移った物（段を分けた・束ねた）は入れない。"""
    ga, gb, now = _gates(a), _gates(b), {_s(p.get("uid")) for p in _rows(b, "phases")}
    count = lambda g, x: sum(v == x for v in g.values())   # noqa: E731
    return [(q, x, y) for q in dict.fromkeys(_s(p.get("uid")) for c in (a, b) for p in _rows(c, "phases"))
            if (x := ga.get(q, "")) != (y := gb.get(q, "")) and (q in now and q in _names_by(a) or x and count(gb, x) < count(ga, x))]


def _names_by(copy_: dict) -> dict[str, str]:
    """写しの大日程のフェーズの名前 {uid: 名前}。"""
    return {_s(p.get("uid")): _s(p.get("name")) for p in _rows(copy_, "phases")}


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


MUST, MAY = "要る", "知らせる"   # 差の理由: 無ければ承認を断る・無ければ検査が知らせる


class _Line(list):
    """差の 1 行 [対象, 前, 後, 差と理由]。mark は物ごとの印（理由を引く鍵）、item は理由（notes）の名前、ask は理由が要るか（MUST・MAY・空）、moved は動いたか、keep は動いていなくても出すか、
    covers はこの行に字で出した写しの値の場所（_leaves の場所そのもの。行の全部をまとめて書かない）、counts は 1 つずつの値でなく件数で出した物の場所（知っている欄だけ）、place は理由を入れる所。"""

    def __init__(self, cells, mark: str, item: str = "", ask: str = "", moved: bool = True, keep: bool = False, covers=(), place: str = "", counts=()):
        super().__init__(cells)
        self.mark, self.item, self.moved, self.ask, self.keep, self.covers, self.place, self.why = mark, item or cells[0], moved, ask if moved else "", keep, [*covers], place, ""
        self.counts = [*counts]

    def tell(self, why: str) -> None:
        self.why = why
        if why and self.place == "対象":
            self[0] += f"（{why}）"
        elif why:
            self[3] = "。".join(x for x in (self[3], f"理由: {why}" if self.place == "理由" else why) if x)


def _told(lines: list[list[str]], r: dict | None, part: str) -> list[list[str]]:
    """差の行に、人が書いた理由（notes）を入れる。理由は物ごとの印（mark）で引く。印の無い理由は、同じ名前で動いた物が 1 つだけのときに、名前で引く。動いていない物は、理由の行があるときだけ「変わらない」と出す。"""
    notes = [n for n in _rows(r or {}, "notes") if n.get("part") == part]
    by, loose = ({_s(n.get(k)): _s(n.get("why")) for n in notes if bool(_s(n.get("mark"))) is (k == "mark")} for k in ("mark", "item"))
    moving, out = [x.item for x in lines if isinstance(x, _Line) and x.moved], []
    for x in lines:
        if isinstance(x, _Line):
            free = x.item in loose and moving.count(x.item) == int(x.moved)
            if not (x.moved or x.keep or free or x.mark in by):
                continue
            x.tell(by.get(x.mark) or (loose[x.item] if free else ""))
        out.append(x)
    return out


def _at(at: tuple, *fields: str) -> list[tuple]:
    """物 at の、欄ごとの場所。"""
    return [(*at, k) for k in fields]


def _line(name: str, a: str, b: str, how: str, ask: str, mark: str, covers, forced: bool = False) -> _Line:
    """前と後を並べる行。字が同じなら（forced でなければ）動いていない行にする。"""
    moved = a != b or forced
    return _Line([name, a, b, how if moved else SAME], mark, ask=ask, moved=moved, covers=covers if moved else ())


def _marked(rows: list[tuple[str, dict, dict]]) -> list[tuple[str, str, dict, dict]]:
    """_pairs の組に、物ごとの印（名前。同じ名前の 2 つ目からは「名前#2」）を付ける: [(印, 名前, 前, 後)]。"""
    seen: dict[str, int] = {}
    out = []
    for name, x, y in rows:
        seen[name] = seen.get(name, 0) + 1
        out.append((name if seen[name] == 1 else f"{name}#{seen[name]}", name, x, y))
    return out


def _tied(a: list[dict], b: list[dict]) -> list[tuple[dict, dict]]:
    """前と後の区切りの組 [(前の行, 後の行)]（後の並びの順。前だけにある物は後ろ）。同じ区切りかは uid だけで見る。"""
    return [(x, y) for _, x, y in _by_uid(a, b)]


def _by_uid(a: list[dict], b: list[dict]) -> list[tuple[str, dict, dict]]:
    """uid で組にした [(印, 前の行, 後の行)]。uid の無い行と、同じ uid の 2 つ目からの行は、どれとも組にしない（印は ? で始まる）。"""
    left, right = ({(u if (u := _s(x.get("uid"))) and all(_s(y.get("uid")) != u for y in rows[:i]) else f"?{side}{i + 1}"): x for i, x in enumerate(rows)} for side, rows in (("前", a), ("後", b)))
    return [(u, left.get(u, {}), y) for u, y in right.items()] + [(u, x, {}) for u, x in left.items() if u not in right]


def _day(v) -> dt.date | None:
    """日付。月までの値は、その月の終わりの日。"""
    if m := re.fullmatch(r"(\d{4})-(\d{2})", _s(v)):
        return _date(f"{m[1]}-{m[2]}-28") and (_date(f"{m[1]}-{m[2]}-28") + dt.timedelta(days=4)).replace(day=1) - dt.timedelta(days=1)
    return _date(v)


def _later(a: str, b: str) -> bool:
    """日が a から先へ動いたか、決まらなくなったか。"""
    x, y = _day(a), _day(b)
    return bool(a) and a != b and not (y and (not x or y <= x))


def _gate_text(v) -> str:
    return CL.version_text(v) or NO_PHASE


def _stone_lines(a: dict, b: dict, over: frozenset | set, said: dict[str, str]) -> list[_Line]:
    """区切りの差の行。over は済んだ区切りの uid（名前とゲートを直しても、弱くなったとみない）、said は無くなった区切りの、記録に書いた行き先と理由。消えた区切りの理由は、行き先の記録に書く（PV13）。"""
    rows = []
    for mark, x, y in _by_uid(a.get("milestones") or [], b.get("milestones") or []):
        was, now, uid, at = _s(x.get("date")), _s(y.get("date")), _s(x.get("uid")), ("milestones", mark)
        named, gated = bool(x and y) and x["name"] != y["name"], bool(x and y) and _s(x.get("gate")) != _s(y.get("gate"))
        how = ([f"名前を直す（前は「{x['name']}」）"] if named else []) + ([f"ゲートを変える（{_gate_text(x.get('gate'))} → {_gate_text(y.get('gate'))}）"] if gated else [])
        if was != now or not x or not y:
            how.append("足した区切り" if not x else "やめた区切り" if not y else "日を決める" if not was else "日を無くす" if not now else _shift(was, now))
        ask = MAY if not x else "" if not y else MUST if _later(was, now) or uid not in over and (named or gated) else ""
        rows.append(_line((y or x)["name"], was or NO_PHASE, now or NO_PHASE, "。".join([*how, *([said[uid]] if not y and uid in said else [])]), ask, "/".join(at),
                          _at(at, "name", "date") if not x or not y else _at(at, *(k for k, hit in (("name", named), ("gate", gated), ("date", was != now)) if hit)), bool(how)))
    return rows


def _rest_lines(a: dict, b: dict) -> list[_Line]:
    """日程の節に出す、区切りと作業のほかの差: 日付の表・大日程のゲート・休日・見直しの線。"""
    rows = []
    for mark, k, x, y in _marked(_pairs(a.get("dates") or [], b.get("dates") or [], "name")):
        was, now = _s(x.get("date")), _s(y.get("date"))
        rows.append(_line(k, was or NO_PHASE, now or NO_PHASE, "日付の表に足す" if not x else "日付の表から消す" if not y else _shift(was, now),
                          MAY if not x else MUST if not y or _later(was, now) else "", f"dates/{mark}", _at(("dates", mark), "name", "date"), not x or not y))
    names = {**_names_by(a), **_names_by(b)}
    rows += [_line(f"ゲート（{names[q]}）", _gate_text(x), _gate_text(y), "ゲートを足す" if not x else "ゲートを外す" if not y else "ゲートを変える", MUST if x else MAY, f"phases/{q}/gate", [("phases", q, "gate")], True)
             for q, x, y in _gate_moves(a, b)]
    ha, hb = (set(x.get("holidays") or []) for x in (a, b))
    plus, minus = sorted(hb - ha), sorted(ha - hb)
    said = "。".join(f"{len(x)} 日を{w}（{x[0]}{f' 〜 {x[-1]}' if len(x) > 1 else ''}）" for w, x in (("足す", plus), ("外す", minus)) if x)
    rows.append(_line("休日", f"{len(ha)} 日", f"{len(hb)} 日", said, MUST if plus else "", "holidays", (), bool(plus or minus)))
    rows[-1].counts = [("holidays", d) for d in (*plus, *minus)]
    la, lb = a.get("lines") or {}, b.get("lines") or {}
    return rows + [_line(f"見直しの線（{label}）", _s(la[k]), _s(lb[k]), "緩める" if _looser(k, la[k], lb[k]) else "厳しくする", MUST if _looser(k, la[k], lb[k]) else "", f"lines/{k}", [("lines", k)])
                   for k, label in LINE_NAMES.items() if k in la and k in lb]


LINE_NAMES = {"delay_business_days": "遅れの営業日", "progress_ratio": "進み具合の比", "progress_notice": "知らせる比", "notice_weeks": "知らせる週の数"}


def _risk_cell(r: dict, both: bool) -> str:
    return f"発生の見込み {r['likelihood'] or '未定'}" + (f"・影響 {r['impact'] or '未定'}" if both else "")


def compare(a: dict, b: dict, over: frozenset | set = frozenset(), said: dict[str, str] | None = None) -> dict[str, list[list[str]]]:
    """2 つの写し（前・後）の差: {節: [[対象, 前, 後, 差]]}。費用は千円。作業の動き（_moves）と、どの節にも出ない違い（_other_lines）は入れない。over と said は _stone_lines と同じ。"""
    out: dict[str, list[list[str]]] = {}
    sa, sb = a.get("scope") or {}, b.get("scope") or {}
    out["範囲"] = [_line(k, _s(sa.get(k)) or NO_PHASE, _s(sb.get(k)) or NO_PHASE, _count(sa.get(k, 0), sb.get(k, 0)), MUST if sb.get(k, 0) < sa.get(k, 0) else MAY, f"scope/{k}", [("scope", k)]) for k in dict.fromkeys([*sb, *sa])]
    pa, pb = a.get("assumptions") or [], b.get("assumptions") or []
    plus, minus = [x for x in pb if x not in pa], [x for x in pa if x not in pb]
    out["範囲"].append(_line("前提", f"{len(pa)} 件", f"{len(pb)} 件", "。".join(f"{w}: {'・'.join(x)}" for w, x in (("足す", plus), ("やめる", minus)) if x), MUST if minus else MAY, "assumptions",
                            [("assumptions", x) for x in (*plus, *minus)], bool(plus or minus)))
    out["日程"] = _stone_lines(a, b, over, said or {}) + _rest_lines(a, b)
    cost = [(m, k, x.get("amount", 0), y.get("amount", 0)) for m, k, x, y in _marked(_pairs(a.get("cost") or [], b.get("cost") or [], "name"))]
    # 無くなったフェーズの工程は、合計が減っていなければ、分けるか束ねた先へ移っただけ（行き先と理由は moved_phases が持つ）
    split = {x["name"] for x in a.get("cost") or []} - {x["name"] for x in b.get("cost") or []} if set(_names_by(a)) - set(_names_by(b)) and sum(y - x for *_, x, y in cost) >= 0 else set()
    moved = [_Line([k, _yen(x), _yen(y), _signed(y - x)], f"cost/{m}", ask=MUST if y < x and k not in split else "", place="対象", covers=_at(("cost", m), "name", "amount") if _yen(x) != _yen(y) else ()) for m, k, x, y in cost if x != y]
    if cost:
        same, before, after = sum(x for *_, x, y in cost if x == y), sum(x for *_, x, _ in cost), sum(y for *_, y in cost)
        moved += ([["変わらない工程の計", _yen(same), _yen(same), "0"]] if same else []) + [["合計", _yen(before), _yen(after), _signed(after - before)]]
    out["費用"] = moved or [["金額は原本に無い", "—", "—", "—"]]
    lack = "原本に無い"
    people = lambda x, src: f"{x['count']} 名" if x else NO_PHASE if src.get("staffing") else lack   # noqa: E731
    out["体制"] = [_line(k, people(x, a), people(y, b), _count(x["count"], y["count"], "名") if x and y else "足したチーム" if y and a.get("staffing") else "やめたチーム" if x and b.get("staffing") else NO_STAFF,
                       MUST if x and (not y or y["count"] < x["count"]) else MAY, f"staffing/{m}", _at(("staffing", m), "team", "count"))
                 for m, k, x, y in _marked(_pairs(a.get("staffing") or [], b.get("staffing") or [], "team"))] or [["開発側の人数", lack, lack, NO_STAFF]]
    out["体制"] += [_line(k, _s(x.get("frequency")) or NO_PHASE, _s(y.get("frequency")) or NO_PHASE, "回数を変える" if x and y else "足した会議" if y else "やめた会議", MUST if x else MAY, f"meetings/{m}", _at(("meetings", m), "name", "frequency"), not x or not y)
                  for m, k, x, y in _marked(_pairs(a.get("meetings") or [], b.get("meetings") or [], "name"))]
    out["リスク"] = []
    for m, _, x, y in _marked(_pairs(a.get("risks") or [], b.get("risks") or [], "id")):
        both = bool(x and y) and x["impact"] != y["impact"]
        same = bool(x and y) and not both and x["likelihood"] == y["likelihood"]
        named = bool(x and y) and x["text"] != y["text"]
        if same and x["response"] == y["response"] and not named:
            continue
        weak = not y or named or bool(x) and (any(LEVELS.get(y[k], 0) < LEVELS.get(x[k], 0) for k in ("impact", "likelihood")) or bool(x["response"]) and not y["response"])
        how = ("手当てを変える。" if same and x["response"] != y["response"] else "") + (f"文を書き替える（前は「{x['text']}」）。" if named else "") + (y.get("response", "") or "—")
        shut = CLOSED.get((b.get("closed") or {}).get((x or y)["id"]), "（一覧から消えた）")
        out["リスク"].append(_Line([(y or x)["text"], _risk_cell(x, both) if x else NO_PHASE, _risk_cell(y, both) if y else shut, how], f"risks/{m}", ask=MUST if weak else "", place="理由",
                                 covers=_at(("risks", m), "text", "likelihood", *(["impact"] if both else []), *([] if x.get("response") else ["response"])) + ([] if y else [("closed", x["id"])]),
                                 counts=[] if x else [("risks", m, "impact")]))   # 足したリスクは、見込みだけを出す（了承した見本の形）
    out["成果物の一覧"] = _document_rows(a, b)
    return out


LEVELS = {"低": 1, "中": 2, "高": 3}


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
    return out + [_Line(["作る成果物の種類", f"{len(da)} 種", f"{len(db)} 種", why], "documents", ask=MUST if minus else "", covers=[("documents", k) for k in {*da} ^ {*db}])]


def _moves(a: dict, b: dict, good: dict[str, list[tuple[str, str]]] | None = None, names: dict[str, tuple[dict[str, str], set[str]]] | None = None,
           sent: dict[str, tuple[set[str], str]] | None = None) -> list[_Line]:
    """2 つの写しの、作業の動き: [[対象, 前, 後, 差と理由]]。フェーズの終わりの動き（同じ日の動きの区切りがあれば出さない）・分けたフェーズと行き先・延びた作業・消えた作業（この 2 つは 0 件でも出す）・足した作業・移した作業・増えたフェーズ（あるときだけ）。
    同じ作業・同じフェーズかは uid だけで見る。件数は手順で数える。前の作業の残りとして足した行は、見直しの記録に書いた元（good: {足した行の uid: 元}）の延びた作業にも数える。元をフェーズで書いた物は、そのフェーズの終わりから数える。
    フェーズの終わりの日は、前も後も、その版でそのフェーズにある作業だけから取る（計画の原本と同じ日になる）。names は {行の uid: (前の手順の今の名前, 無くなった手順)}（_Story.traced）、sent は無くなったフェーズの行き先（_Story.goes）。
    早める・足すだけの動きと、無くなったフェーズから行き先へ移っただけの作業には、理由を求めない。"""
    off, was, now, good = _off(a), _was(a), _was(b), good or {}
    left, right = {r["uid"]: r for r in was}, {x["uid"]: x for x in now}
    pairs = [(r, x, *p) for r in was if (x := right.get(r["uid"])) for p in _same_steps(r, x, *(names or {}).get(r["uid"], ()))]
    used = {(x["uid"], s["key"]) for _, x, _, got in pairs for s in got}
    gone = [r["pid"] for r in was if r["uid"] not in right for _ in r["steps"]] + [r["pid"] for r, _, _, got in pairs if not got]
    extra = [(x, s) for x in now for s in x["steps"] if (x["uid"], s["key"]) not in used]
    longer: dict[tuple, tuple[str, int | None]] = {}
    grew: list[tuple] = []   # 「延びた作業」の行に出ている、写しの値の場所

    def grow(key, pid, due, end, at=None):   # 2 つに分けた残りは、遅い方で数える
        if _date(due) and (not _date(end) or _date(end) > _date(due)):
            n, had = business_days(_date(due), _date(end), off) if _date(end) else None, longer.get(key, (pid, 0))[1]
            longer[key] = (pid, None if n is None or had is None else max(n, had))
            grew.extend([at] if at else [])

    tail = lambda steps: max(steps, key=lambda s: s["end"] or "9")["key"]   # noqa: E731

    def roots(uid, seen=()):   # 同じ版の中で続けて送った物は、前の版の行まで戻る
        for kind, k in good.get(uid, []) if uid not in seen else []:
            if kind == "p":
                yield (k, uid), k, _phase_end(k, was, a)
            elif k in left:
                yield (k, tail(left[k]["steps"])), left[k]["pid"], _last(left[k]["steps"])
            else:
                yield from roots(k, (*seen, uid))
    for r, _, old, got in pairs:
        if got:
            grow((r["uid"], tail(old)), r["pid"], _last(old), _last(got), ("works", r["uid"], "steps", _step_mark(old, got), "end"))
    for x in {x["uid"]: x for x, _ in extra if x["uid"] not in left}.values():
        for key, pid, due in roots(x["uid"]):
            grow(key, pid, due, _last(x["steps"]))
    lost = sum(x["uid"] not in left and x["uid"] not in good for x, _ in extra)
    old, new = _names_in(a, was), _names_in(b, now)
    name = lambda q: old.get(q) or new.get(q) or q   # noqa: E731
    where = lambda pids, names=None: "・".join(f"{k} {n} 件" for k, n in _tally((names or old).get(q, "") for q in pids).items())   # noqa: E731
    stones = {(_s(x.get("date")), _s(y.get("date"))) for x, y in _tied(a.get("milestones") or [], b.get("milestones") or []) if x and y}
    out, sent = [], sent or {}
    goes = lambda q: "・".join(new.get(k, k) for k in new if k in sent[q][0])   # noqa: E731
    ends_a, ends_b = ({_s(p.get("uid")): _s(p.get("end")) for p in _rows(c, "phases")} for c in (a, b))
    for q in old:
        before, after = _phase_end(q, was, a), _phase_end(q, now, b)
        ends = (ends_a.get(q, ""), ends_b.get(q, ""))
        same = after[:7] == ends[1][:7]
        seen = [("phases", q, "end")] if all(not m or d[:7] == m[:7] for d, m in zip((before, after), ends)) else []   # 大日程の終わりの月が、前も後も、行に出る日と同じ月なら、この行に出ている
        if before != after and (before, after) not in stones:
            lost_ = after == NO_PHASE
            gone_ = "作業がすべて無くなった（後は大日程の月）" if _date(before) and not any(x["pid"] == q for x in now) else ""
            label = old[q] if new.get(q, old[q]) == old[q] else f"{old[q]} → {new[q]}"
            out.append(_Line([f"フェーズの終わり（{label}）", before, after, "無くなったフェーズ" + (f"（行き先は {goes(q) or '無い'}）" if q in sent and not sent[q][1] else "") if lost_ else gone_ or (_shift(before, after) if before != NO_PHASE else "日付を変える")],
                             f"phases/{q}/end", ask=MUST if lost_ or gone_ or _later(before, after) else "", covers=seen + ([("phases", q, "name")] if lost_ or old[q] != new[q] else [])))
        elif old[q] and q in new and _later(*ends):   # 作業の日は同じで、大日程の月だけを先へ動かした
            out.append(_Line([f"大日程の終わり（{new[q]}）", *(x or NO_PHASE for x in ends), _shift(*ends) if all(ends) else "日を無くす"], f"phases/{q}/end", ask=MUST, covers=[("phases", q, "end")]))
        elif before != after:   # 区切りの行に、同じ日の動きが出ている
            grew += [("phases", q, "end")] if same else []
    only = lambda cells, mark, covers: out.append(_Line(cells, mark, moved=False, keep=True)) or out[-1].covers.extend(covers)   # noqa: E731  見せるだけの行
    if called := [q for q in old if q in new and old[q] != new[q]]:
        only([PHASE_NAMED, "—", f"{len(called)} 件", "・".join(f"{old[q]} → {new[q]}" for q in called)], PHASE_NAMED, [("phases", q, "name") for q in called])
    if cut := [q for q, (to, why) in sent.items() if len(to) > 1 and not why]:
        only([CUT, "—", f"{len(cut)} 件", "。".join(f"{name(q)} → {goes(q)}" for q in cut)], CUT, [])
    most = max((n for _, n in longer.values() if n), default=0)
    blank = sum(n is None for _, n in longer.values())
    grown = "。".join(x for x in (where([q for q, _ in longer.values()]), f"いちばん長い延びは {most} 営業日" if most else "", f"日が決まらなくなった物 {blank} 件" if blank else "",
                                  f"元が記録に無い作業が {lost} 件あり、延びたかは分からない" if lost else "") if x)
    out.append(_Line(["延びた作業", "—", f"{len(longer)} 件", grown or SAME], "延びた作業", ask=MUST, moved=bool(longer), keep=True, counts=grew))
    out.append(_Line(["消えた作業", "—", f"{len(gone)} 件", where(gone) or SAME], "消えた作業", ask=MUST, moved=bool(gone), keep=True,
                     counts=[c for r in was if r["uid"] not in right for c in _whole(r, "")] + [c for r, _, s, got in pairs if not got for c in _at(("works", r["uid"], "steps", _step_mark(s, [])), *STEP_FIELDS)]))
    if extra:
        out.append(_Line(["足した作業", "—", f"{len(extra)} 件", where([x["pid"] for x, _ in extra], new)], "足した作業",
                         counts=[c for x, s in extra for c in (_whole(x, "+") if x["uid"] not in left else _at(("works", x["uid"], "steps", f"+{s['key']}"), *STEP_FIELDS))]))
    went = [(r, x, _last(got)) for r, x, _, got in pairs if got and r["pid"] != x["pid"]]
    if went:
        ends = [d for *_, d in went if _date(d)]
        sure = all(r["pid"] in sent and (x["pid"] in sent[r["pid"]][0] or sent[r["pid"]][1] == NOT_SAID) for r, x, _ in went)   # 段と一緒に、行き先へ入った（行き先がまだ空なら、PV13 が先に聞く）
        out.append(_Line(["移した作業", "—", f"{len(went)} 件", "。".join(x for x in (
            "・".join(f"{k} {n} 件" for k, n in _tally(f"{name(r['pid']) or NO_PHASE} → {new.get(x['pid']) or NO_PHASE}" for r, x, _ in went).items()), f"いちばん遅い終わりの日は {max(ends)}" if ends else "",
            f"終わりの日が決まっていない物 {len(went) - len(ends)} 件" if len(ends) < len(went) else "") if x)], "移した作業", ask="" if sure else MUST, covers=[("works", r["uid"], "pid") for r, _, _ in went]))
    called = [(m, old_, new_) for m in right if m in left for old_, new_ in (names or {}).get(m, ({}, ()))[0].items()]
    if called:
        out.append(_Line([CALLED, "—", f"{len(called)} 件", "・".join(f"{a_} → {b_ if b_ != W.ONE_ROW else '手順に分けない 1 行'} {n} 件" for (a_, b_), n in _tally_of([x[1:] for x in called]))], CALLED, moved=False, keep=True,
                         counts=[("works", m, "steps", k, "step") for m, old_, _ in called for k in (old_, "=")]))
    said = [(r["uid"], "deliverable" if r["names"][3] else "task", r["names"][3] or r["names"][2], right[r["uid"]]["names"][3] or right[r["uid"]]["names"][2]) for r in was if r["uid"] in right and r["names"][2:] != right[r["uid"]]["names"][2:]]
    if said:
        only([RENAMED, "—", f"{len(said)} 件", "・".join(f"{a_} → {b_}" if a_ != b_ else a_ for *_, a_, b_ in said[:3]) + (" ほか" if len(said) > 3 else "")], RENAMED, [("works", u, k) for u, k, a_, b_ in said[:3] if a_ != b_])
    for q in new:
        if q not in old:
            n, row, end = sum(len(x["steps"]) for x in now if x["pid"] == q), next(({k: _s(v) for k, v in p.items()} for p in _rows(b, "phases") if _s(p.get("uid")) == q), {}), _phase_end(q, now, b)
            out.append(_Line([f"増えたフェーズ（{new[q]}）", NO_PHASE, end, f"番号は {row.get('id') or '無い'}。始めは {row.get('start') or '未定'}。" + (f"作業 {n} 件" if n else "作業はまだ無い")], f"phases/{q}",
                             covers=_at(("phases", q), "id", "name", "start", *(["end"] if end[:7] == row.get("end", "")[:7] else []))))
    return out


NO_PHASE = "（無い）"
CUT = "分けたフェーズと行き先"
CALLED, RENAMED, PHASE_NAMED = "名前を直した手順", "名前を直した作業", "名前を直したフェーズ"


# ---------------------------------------------------------------- 写しの値を全部比べる
# 2 つの写しを、1 つ 1 つの値まで機械で比べる。違いは必ず、今ある節の行（_Line の covers）・「ほかの動き」の行・出さないと決めた一覧（LEFT_OUT）のどれかに入れる。写しに項目が増えても、黙って抜けない。
ORDER = "並び"
LEFT_OUT = [   # (値の場所。None は何でも, 差に出さない理由)
    (("version",), "写しそのものの番号で、計画の中身ではない"), (("taken_on",), "写しを取った日で、計画の中身ではない"),
    (("ended",), "終わった実績で、計画の動きではない。フェーズ完了の条件と報告に出る"),
    (("work",), "工数の合計の指紋。工数は客先に出さない数なので、理由を社内の記録にだけ求める（WORK_SUM）"),
    (("works", None, "phase"), "フェーズの名前の写しで、フェーズの行とフェーズの移し替えに出る"),
    (("works", None, "steps", None, "days"), "始めと終わりの日と休日から出る日数で、元の日の動きに出る"),
    (("phases", None, "uid"), "道具が振る印で、行を組にするためだけに使う"), (("milestones", None, "uid"), "道具が振る印で、行を組にするためだけに使う"),
    (("risks", None, "id"), "リスクの一覧の番号で、行を組にするためだけに使う"),
    ((ORDER,), "並びの順と、空の入れ方だけの違いで、中身は同じである"),
]
KEYS = {"risks": "id", "staffing": "team"}   # 行を組にする名前の欄（uid のある行は uid。ほかは name）
WORK_FIELDS, STEP_FIELDS = ("area", "scope", "task", "deliverable"), ("step", "start", "end", "days")
UNKNOWN = "知らない項目"   # 作業の行（並びで持つ）に、道具の知らない値が足されたとき


def _whole(row: dict, sign: str) -> list[tuple]:
    """まるごと足した（sign は +）・消えた作業の、件数で出す値の場所。知っている欄だけを挙げる（知らない値は「ほかの動き」に出る）。"""
    at = ("works", row["uid"])
    return _at(at, "pid", "phase", *WORK_FIELDS) + [c for s in row["steps"] for c in _at((*at, "steps", sign + s["key"]), *STEP_FIELDS)]


def _beyond(w: list) -> str:
    """写しの作業の行 [フェーズの uid, フェーズの名前, 名前の並び, 手順の並び] のうち、道具の知らない所にある値。"""
    return "・".join(_s(v) for v in (*w[4:], *w[2][4:], *sorted(_s(v) for s in w[3] for v in s[4:])) if _s(v)) if w else ""


def _step_mark(old: list[dict], got: list[dict]) -> str:
    """前と後の手順の組の印。手順の分け方が変わった組は「=」。"""
    return old[0]["key"] if len(old) == 1 and len(got) < 2 else "="


def _leaves(a: dict, b: dict, names: dict | None = None) -> tuple[dict[tuple, tuple[str, str]], dict[tuple, str]]:
    """2 つの写しで違う値の全部 {場所: (前, 後)} と、物の名前 {(項目, 印): 名前}。行は uid か名前で組にし、並びは見ない。names は _moves と同じ。"""
    out: dict[tuple, tuple[str, str]] = {}
    called: dict[tuple, str] = {}

    def put(path, x, y):
        kinds = {type(v) for v in (x, y) if v not in (None, "", [], {})}
        if kinds == {dict}:
            for k in dict.fromkeys([*(x or {}), *(y or {})]):
                put((*path, _s(k)), (x or {}).get(k), (y or {}).get(k))
        elif kinds == {list} and all(isinstance(v, dict) for v in [*(x or []), *(y or [])]):
            uid, key = any("uid" in v for v in [*(x or []), *(y or [])]), KEYS.get(path[0], "name")
            for mark, name, p, q in [(m, _s((q or p).get("name")), p, q) for m, p, q in _by_uid(x or [], y or [])] if uid else _marked(_pairs(x or [], y or [], key)):
                called[(*path, mark)] = _s((q or p).get("text")) or name
                put((*path, mark), p, q)
        elif kinds == {list}:
            left, right = ([_s(v) for v in z or []] for z in (x, y))
            for v in dict.fromkeys([*left, *right]):
                if left.count(v) != right.count(v):
                    out[(*path, v)] = tuple(f"{z.count(v)} 件" if z.count(v) else "" for z in (left, right))
        elif (was := _s(x)) != (now := _s(y)):
            out[path] = (was, now)
    for top in dict.fromkeys([*a, *b]):
        if top != "works":
            put((top,), a.get(top), b.get(top))
    wa, wb = a.get("works") or {}, b.get("works") or {}
    apart = [u for u in dict.fromkeys([*wa, *wb]) if wa.get(u) != wb.get(u)]
    left, right = ({r["uid"]: r for r in _was({"works": {u: w[u] for u in apart if u in w}})} for w in (wa, wb))
    day = lambda steps, k: {"step": "・".join(s["step"] for s in steps), "start": min((s["start"] for s in steps), default=""), "end": _last(steps), "days": sum(s["days"] or 0 for s in steps)}[k]   # noqa: E731
    for u in apart:
        r, x = left.get(u), right.get(u)
        row = lambda v: {"pid": v["pid"], "phase": v["phase"], **dict(zip(WORK_FIELDS, v["names"]))} if v else {}   # noqa: E731
        called[("works", u)] = _label((x or r)["names"])
        put(("works", u), row(r), row(x))
        put(("works", u, UNKNOWN), _beyond(wa.get(u)), _beyond(wb.get(u)))
        pairs = _same_steps(r, x, *(names or {}).get(u, ())) if r and x else [([s], []) for s in (r or {}).get("steps", [])]
        used = {s["key"] for _, got in pairs for s in got}
        pairs += [([], [s]) for s in (x or {}).get("steps", []) if s["key"] not in used]
        for old, got in pairs:
            at = ("works", u, "steps", _step_mark(old, got) if old else f"+{got[0]['key']}")
            for k in ("step", "start", "end", "days"):
                put((*at, k), day(old, k) if old else "", day(got, k) if got else "")
    return out, called


def _hit(path: tuple, rule: tuple) -> bool:
    return len(path) >= len(rule) and all(k is None or k == v for k, v in zip(rule, path))


def _why_left(path: tuple) -> str:
    """差に出さないと決めた値なら、その理由。"""
    return next((why for rule, why in LEFT_OUT if _hit(path, rule)), "")


def _bare(v):
    """並びの順と空の入れ方を除いた中身（2 つの写しの項目が、本当に同じかを見る）。"""
    if isinstance(v, dict):
        return sorted(([_s(k), x] for k, y in v.items() if (x := _bare(y)) not in ("", [])), key=repr)
    return sorted((x for y in v if (x := _bare(y)) not in ("", [])), key=repr) if isinstance(v, list) else _s(v)


def _unseen(leaves, lines: list[list[str]]) -> list[tuple]:
    """差のどの行にも出ておらず、出さないと決めてもいない値の場所。"""
    seen = {c for x in lines if isinstance(x, _Line) for c in (*x.covers, *x.counts)}
    return [k for k in leaves if k not in seen and not _why_left(k)]


NAMES = {"scope": "範囲", "milestones": "区切り", "dates": "日付の表", "assumptions": "前提", "lines": "見直しの線", "cost": "工程", "staffing": "チーム", "meetings": "会議", "risks": "リスク", "closed": "閉じたリスク",
         "documents": "成果物", "phases": "フェーズ", "holidays": "休日", "works": "作業"}   # 「ほかの動き」の言い方。無い項目は、写しの名前のまま出す
FIELDS = {"uid": "印", "id": "番号", "name": "名前", "date": "日", "gate": "ゲート", "amount": "金額", "team": "名前", "count": "人数", "side": "人を出す側", "frequency": "回数", "text": "文", "impact": "影響",
          "likelihood": "発生の見込み", "response": "手当て", "pid": "フェーズ", "area": "領域", "scope": "範囲", "task": "名前", "deliverable": "成果物の名前", "step": "手順の分け方", "start": "始め", "end": "終わり"}
DAY_FIELDS = {("works", "start"): "始めの日", ("works", "end"): "終わりの日", ("phases", "start"): "始めの月", ("phases", "end"): "終わりの月"}
SHOW_ONLY = {("works", k) for k in (*WORK_FIELDS, "step", "start")} | {("phases", "start"), ("phases", "name"), ("documents", ""), ("closed", ""), ("cost", "amount")} | {("risks", k) for k in ("text", "impact", "likelihood", "response")}   # 前と後を見せるだけで、理由は任意にする物（金額とリスクの理由は、その節の行で求める）


def _other_lines(a: dict, b: dict, leaves: dict, called: dict, left: list[tuple], asked: frozenset | set = frozenset()) -> list[_Line]:
    """「ほかの動き」の行。どの節にも出ていない違い（left）を、どこの・前・後で出す。作業の値は項目とフェーズごとに、まるごと足した・無くなった物の残りの欄は物ごとに、1 行にまとめる。
    足す・早める・済んだ作業の直し・SHOW_ONLY と、物の行（無くなった物）か同じ値の行（asked はその印）で理由を聞いている物のほかは、理由が要る。"""
    done, homes, many, whole, out = {**(a.get("ended") or {}), **(b.get("ended") or {})}, {**(a.get("works") or {}), **(b.get("works") or {})}, {}, {}, []

    def ask(path, field) -> bool:
        x, y = leaves[path]
        if not x or "/".join(path) in asked or (path[0], field) in SHOW_ONLY or path[0] == "works" and (path[1] in done or len(path) > 3 and f"{path[1]}#{path[3]}" in done):
            return False
        return _later(x, y) if field in ("date", "end") else True

    def text(path) -> list[str]:
        if (path[0], path[-1]) == ("cost", "amount"):   # 客先に出す金額なので、円では書かない
            return [f"{_yen(int(x))}（千円）" if x else NO_PHASE for x in leaves[path]]
        return [(_gate_text(x) if path[-1] == "gate" else x) or NO_PHASE for x in leaves[path]]

    def label(top, k) -> str:
        return DAY_FIELDS.get((top, k)) or FIELDS.get(k, k)
    for path in left:
        top, field = path[0], path[-1] if len(path) > 2 else ""
        if top == "works":
            many.setdefault((field, *homes[path[1]][:2]), []).append(path)
            continue
        alone = "" in leaves.get((*path[:2], "uid" if top in ("phases", "milestones") else KEYS.get(top, "name")), ("one", "both"))   # まるごと足したか、無くなった物の欄
        if alone and len(path) == 3 and field in FIELDS:
            whole.setdefault(path[:2], []).append(path)
            continue
        what = NAMES.get(top, top)
        who = called.get(path[:2]) or (NO_PHASE if len(path) < 2 else (b.get("documents") or {}).get(path[1], path[1]) if top == "documents" else LINE_NAMES.get(path[1], path[1]))
        tail = "の" + "・".join(label(top, k) for k in path[2:]) if len(path) > 2 else "の名前" if top == "documents" else ""
        cells = text(path)
        out.append(_Line([f"{what}「{who}」{tail}" if len(path) > 1 else what, *cells, "千円に満たない差" if field == "amount" and cells[0] == cells[1] else ""], "/".join(path), ask=MUST if ask(path, field) else "", covers=[path]))
    for (top, mark), paths in whole.items():
        sides = [[x for x in side if x != NO_PHASE] for side in zip(*(text(p) for p in paths))]
        out.append(_Line([f"{NAMES.get(top, top)}「{called.get((top, mark)) or mark}」の{'・'.join(label(top, p[-1]) for p in paths)}", *("・".join(x) or NO_PHASE for x in sides), ""], f"{top}/{mark}/{OTHER}", covers=paths))
    for (field, pid, phase), paths in many.items():
        what, who = DAY_FIELDS.get(("works", field)) or FIELDS.get(field, field), phase or "フェーズの無い作業"
        tell = lambda p: " → ".join(x or NO_PHASE for x in leaves[p])   # noqa: E731
        if len(paths) == 1:
            cells = [f"作業の{what}（{who}・{called[paths[0][:2]]}）", *(x or NO_PHASE for x in leaves[paths[0]]), ""]
        else:
            tally = list(_tally_of([tell(p) for p in paths]))
            top3 = {k for k, _ in tally[:3]}
            cells = [f"作業の{what}（{who}）", "—", f"{len(paths)} 件", "・".join(f"{k} {n} 件" for k, n in tally[:3]) + (f" ほか {sum(n for _, n in tally[3:])} 件" if len(tally) > 3 else "")]
        out.append(_Line(cells, f"works/{field}/{pid}", item=f"作業の{what}（{who}）", ask=MUST if any(ask(p, field) for p in paths) else "",
                         covers=[p for p in paths if len(paths) == 1 or tell(p) in top3], counts=[p for p in paths if len(paths) > 1 and tell(p) not in top3]))
    return out


def _weaker(a: dict, b: dict) -> bool:
    """案の写し（a）と今の計画（b）の違いに、理由の要る物があるか。日々動くリスクと、理由の要らない直しは見ない。"""
    leaves, called = _leaves(a, b)
    return any(x.ask for x in _other_lines(a, b, leaves, called, [k for k in leaves if k[0] not in ("risks", "closed") and not _why_left(k)]))


def unsorted(root: pathlib.Path, rid: str) -> list[str]:
    """見直し rid の写しの違いのうち、差のどの節にも出ておらず、出さないと決めてもいない物の場所。1 つでもあれば、承認を断る。"""
    a, b, names, _, _ = _two(root, rid)
    if not a:
        return []
    leaves = _leaves(a, b, names)[0]
    lines_ = [x for rows in diff_of(root, rid).values() for x in rows]
    tops = {k[0] for k in leaves}
    return ["・".join(k) for k in _unseen(leaves, lines_)] + [k for k in dict.fromkeys([*a, *b]) if k not in tops and _bare(a.get(k)) != _bare(b.get(k))]


def left_out(root: pathlib.Path, rid: str) -> list[tuple[str, str]]:
    """見直し rid の写しの違いのうち、差に出さないと決めた物 [(理由, 場所)]。"""
    a, b, names, _, _ = _two(root, rid)
    leaves = _leaves(a, b, names)[0] if a else {}
    tops = {k[0] for k in leaves}
    return [(why, "・".join(k)) for k in leaves if (why := _why_left(k))] + [(_why_left((ORDER,)), k) for k in a if k not in tops and a[k] != b.get(k)]




def _names_in(copy_: dict, rows: list[dict]) -> dict[str, str]:
    """写しにあるフェーズ {uid: 名前}（大日程の順。大日程に無い工程は後ろ）。"""
    return {_s(p.get("uid")): _s(p.get("name")) for p in _rows(copy_, "phases")} | {r["pid"]: r["phase"] for r in rows if r["phase"]}


def _last(steps: list[dict]) -> str:
    """手順のいちばん遅い終わりの日。決まっていない物があれば空。"""
    ends = [s["end"] for s in steps]
    return max(ends) if ends and all(map(_date, ends)) else ""


def _phase_end(pid: str, rows: list[dict], copy_: dict) -> str:
    """写しの中の、フェーズの終わりの日。そのフェーズにある作業のいちばん遅い日。作業が無ければ大日程の月。"""
    steps = [s for r in rows if r["pid"] == pid for s in r["steps"]]
    if steps:
        return _last(steps) or "未定"
    return next((_s(p.get("end")) for p in _rows(copy_, "phases") if _s(p.get("uid")) == pid), NO_PHASE)


def _tally_of(pairs: list) -> list[tuple]:
    """[(組, 件数)]（出た順）。"""
    return [(x, pairs.count(x)) for x in dict.fromkeys(pairs)]


def _tally(names) -> dict[str, int]:
    out: dict[str, int] = {}
    for n in names:
        out[n or "フェーズの無い作業"] = out.get(n or "フェーズの無い作業", 0) + 1
    return out


def _two(root: pathlib.Path, rid: str) -> tuple[dict, dict, dict, dict, dict]:
    """見直し rid で比べる (前の写し, 後の写し, 手順の今の名前, 足した作業の元, 無くなったフェーズの行き先)。前の版が無ければ、前の写しは空。取り下げた案では、元を読まない。"""
    r = review(root, rid)
    old = _before(root, r)
    b = copy_of(root, r.get("version"))
    if not old:
        return {}, b, {}, {}, {}
    story, (at, layer) = _story(root), _layer_of(root, rid)
    return copy_of(root, old["version"]), b, story.traces(old["version"], at) if layer else {}, {} if withdrawn(r) else story.origins, layer.get("sent") or {}


def move_rows(root: pathlib.Path, rid: str) -> list[list[str]]:
    """この版で、作業とフェーズの終わりがどう動いたか（_moves）。前の版が無ければ空。"""
    a, b, names, good, sent = _two(root, rid)
    return _told(_moves(a, b, good, names, sent), review(root, rid), "日程") if a else []


def _stirred(rows: list[list[str]]) -> list[str]:
    """動いた行の名前（分けたフェーズの行き先と、名前を直した件数は入れない）。"""
    return list(dict.fromkeys(x.item if isinstance(x, _Line) else x[0] for x in rows if (x.moved if isinstance(x, _Line) else x[1] != x[2] and not x[3].startswith(SAME))))


def _asking(root: pathlib.Path, rid: str) -> list[tuple[str, str, str, str, str]]:
    """見直し rid の差のうち、理由を求める物 [(節, 名前, 印, MUST か MAY, 書いてある理由)]。"""
    r = review(root, rid)
    got = [(p, x.item, x.mark, x.ask, x.why) for p, rows in diff_of(root, rid).items() for x in rows if isinstance(x, _Line) and x.ask]
    if _before(root, r) and _hidden_work(copy_of(root, _before(root, r)["version"]), copy_of(root, r.get("version"))):
        got.append(("費用", WORK_SUM, "work", MUST, next((_s(n.get("why")) for n in _rows(r, "notes") if n.get("part") == "費用" and n.get("item") == WORK_SUM), "")))
    return got


def unexplained(root: pathlib.Path, rid: str) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """見直し rid の差のうち、理由の無い物: (無くなった・弱くなった物と、ほかの動き, 増えた・足した物)。[(節, 対象)]。始めの物が 1 つでもあれば、承認を断る。名前が同じ物が 2 つあれば、印を添える。"""
    rows = _asking(root, rid)
    name = lambda p, k, mark: k if sum(x[:2] == (p, k) for x in rows) == 1 else f"{k}（mark: {mark}）"   # noqa: E731
    return tuple([(p, name(p, k, m)) for p, k, m, ask, why in rows if ask == kind and not why] for kind in (MUST, MAY))


WORK_SUM = "工数の合計"


def _hidden_work(a: dict, b: dict) -> bool:
    """工数の合計が違うか（金額が一緒に動いた形も、片方にだけ合計がある形も、違いとみる）。写しは合計の指紋だけを持つので、増えたか減ったかは分からず、どちらでも聞く。
    工数は客先に出さない数なので差の 1 枚には出さず、理由を社内の記録（notes）にだけ求める。"""
    return (a.get("work") or {}) != (b.get("work") or {})


def _before(root: pathlib.Path, r: dict) -> dict:
    """この版の前に基準だった版の見直し。"""
    if not _s(r.get("version")):
        return {}
    return next((x for x in reversed(_bases(root)) if int(x["version"]) < int(r["version"])), {})


def _is_first(root: pathlib.Path, r: dict) -> bool:
    """始めの計画の見直しか。きっかけの欄だけでは決めない（後の版のきっかけを書き替えて、差と理由を抜けないようにする）。"""
    return r.get("trigger") == FIRST and not _before(root, r)


def diff_of(root: pathlib.Path, rid: str) -> dict[str, list[list[str]]]:
    """前の版との差 {節: 行}。今ある節（compare）と作業の動き（_moves）に出ない違いは、「ほかの動き」に入れる。"""
    r, old = review(root, rid), _before(root, review(root, rid))
    at, layer = _layer_of(root, rid)
    a, b, names, good, sent = _two(root, rid)
    d = compare(a, b, _stones_over(root, a, b), _stones_said(root, at) if layer and old else {})
    d["日程"] += _moves(a, b, good, names, sent) if old else []
    d[OTHER] = []
    if old:   # 始めの計画には、比べる前の版が無い
        leaves, called = _leaves(a, b, names)
        lines = [x for rows in d.values() for x in rows]
        d[OTHER] = _other_lines(a, b, leaves, called, _unseen(leaves, lines), {x.mark for x in lines if isinstance(x, _Line) and x.ask == MUST})
    return {p: _told(rows, r, p) for p, rows in d.items()}


def _stones_over(root: pathlib.Path, a: dict, b: dict) -> set[str]:
    """後の写しを取った日までに済んでいる区切りの uid（実績があるか、承認した計画のゲートが承認済み）。先の日の実績は、済みとみない。"""
    was = {_s(m.get("uid")): m for m in a.get("milestones") or []}
    now = {_s(m.get("uid")): m for m in _rows(_source(root, "plan.yaml"), "milestones")}
    day = _date(b.get("taken_on"))
    ok = lambda v: bool(d := _date(v)) and (not day or d <= day)   # noqa: E731
    return {u for u, m in was.items() if ok((a.get("ended") or {}).get(u)) or ok((b.get("ended") or {}).get(u)) or ok(stone_done(root, {**now.get(u, {}), "gate": m.get("gate")}))}


def _stones_said(root: pathlib.Path, i: int) -> dict[str, str]:
    """i 番目の版で無くなった区切りの {uid: 行き先と理由を言う文}。"""
    story, out = _story(root), {}
    was, now = (story.layers[j]["stones"] for j in (i - 1, i)) if i else ({}, {})
    for m in was:
        if m not in now:
            to, why = story.goes(m, i, "stones")
            if cid := story._drop(m, i - 1):
                out[m] = f"変更 {cid} で外した"
            elif not why:
                out[m] = "。".join(([f"行き先は {'・'.join(now[x]['name'] for x in now if x in to)}"] if to else []) + [_s(story._said_to(m, i, "stones")[0].get("why"))])
    return out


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
LOST, STEP, NO_ACTUAL, NO_MARK, NO_DUE, NO_END = "見つからない", "手順が消えた", "終わった日が無い", "完了でない", "承認した日が無い", "今の日が無い"   # 確かめられない理由
RATIO = "進み具合の比"


def _off(copy_: dict) -> set[dt.date]:
    """承認した時点の休日。後から足した休日で、遅れの営業日を減らさない。"""
    return {d for h in copy_.get("holidays") or [] if (d := _date(h))}


def _iso(d) -> str:
    return d.isoformat() if d else ""


def _label(names: list[str], step: str = "") -> str:
    """人に見せる作業の名前（成果物と手順）。"""
    return "・".join(x for x in (names[3] or names[2], "" if step == W.ONE_ROW else step) if x) or "（名前の記録が無い）"


def _one(r: dict) -> bool:
    """手順に分けていない行か。"""
    return len(r["steps"]) == 1 and r["steps"][0]["step"] == W.ONE_ROW


def _same_steps(a: dict, b: dict, names: dict[str, str] | None = None, lost: set[str] | frozenset = frozenset()) -> list[tuple[list[dict], list[dict]]]:
    """同じ行の、前と後の手順の組 [(前の手順, 後の手順。無くなっていれば空)]。名前か、記録に書いた今の名前だけで決め、日は見ない。どちらかが手順に分けていなければ、行の全部で 1 組にする。
    names は {前の手順: 今の名前}、lost は無くなった手順（_Story.traced）。"""
    if _one(a):
        return [(a["steps"], b["steps"])]
    gone = [([s], []) for s in a["steps"] if s["key"] in lost]
    if _one(b):
        kept = [s for s in a["steps"] if s["key"] not in lost]
        return ([(kept, b["steps"])] if kept else []) + gone
    have, out = {s["key"]: [s] for s in b["steps"]} | {W.ONE_ROW: b["steps"]}, []
    for s in a["steps"]:
        out.append(([s], [] if s["key"] in lost else have.get((names or {}).get(s["key"], s["key"]), [])))
    return out


def _stones(rows: list[dict]) -> list[dict]:
    """区切りに印を付ける。印は uid。無い行と、重なった 2 つ目からの行は、仮の印（? で始まる）にする。"""
    out, seen = [], set()
    for i, r in enumerate(rows, 1):
        uid = _s(r.get("uid"))
        out.append({**r, "mark": uid if uid and uid not in seen else f"?m{i}", "name": _s(r.get("name"))})
        seen.add(uid)
    return out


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


def _row(what: str, r: dict, got: list[dict], change: str, approved: bool, today: dt.date, off: set[dt.date], lack: str = "") -> dict:
    """1 件を、KINDS のどれか 1 つに分ける。どれとも言えない物は「確かめられない」とし、理由を why に持つ。change は外した変更の番号、lack は今の物が無い理由。"""
    due = _date(r.get("end"))
    state, on, why = _ended(got, today) if got else (UNCLEAR, None, lack or LOST)
    days = 0
    if not approved:
        kind = UNSURE if state == UNCLEAR else ADDED
    elif change and not got:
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
    return {"what": what, "kind": kind, "why": why, "state": state, "approved": approved, "mark": r["mark"], "uid": r.get("uid", ""), "name": r["name"], "change": change if kind == DROPPED else "",
            "pid": r.get("pid", "") if approved else "", "at": [x.get("pid", "") for x in got], "due": due, "done_on": on, "now_end": max(ends, default=None), "days": days,
            "work_days": r.get("days", 0), "end": _s(r.get("end"))}


def _unit(r: dict, steps: list[dict]) -> dict:
    """行の中の手順（1 つか、行の全部）を、_row に渡す 1 件にする。"""
    one = len(steps) == 1 and steps[0]["step"] != W.ONE_ROW
    return {"mark": f"{r['uid']}#{steps[0]['key']}" if one else r["uid"], "uid": r["uid"], "name": _label(r["names"], steps[0]["step"] if one else ""), "pid": r["pid"],
            "end": _last(steps), "days": sum(s["days"] for s in steps)}


def _parts(x: dict, steps: list[dict]) -> list[dict]:
    """今の手順を、_row に渡す今の物にする。"""
    return [{**s, "pid": x["pid"]} for s in steps]


def judge(root: pathlib.Path, today: dt.date, first: bool = False) -> list[dict]:
    """承認した計画と今の計画の和集合を、作業（手順）と区切りの 1 件ずつに分ける（KINDS）。遅れと進み具合は、この行だけから出す。
    1 行: {what, kind, why: 確かめられない理由, state: 終わったか, approved: 承認した計画にあるか, mark, uid, name, pid・phase: 承認した計画のフェーズの uid と名前, home: それを今のフェーズで言い直した uid の集まり, at・now_phase: 今のフェーズの uid の並びと始めの名前,
    due: 承認した終わりの日, done_on: 終わった日, now_end: 今の終わりの日, days: 遅れの営業日, …}。承認した計画が無ければ空。
    行が無くなっていれば、その行を元と書いた行の全部で見る。それも無ければ、外した記録か「見つからない」になる。"""
    base = baseline(root, first)
    if not base:
        return []
    off, story, rows, used = _off(base), _story(root), [], set()
    now, names = story.now["rows"], story.traces(base["version"])
    for r in _was(base):
        if x := now.get(r["uid"]):
            for old, got in _same_steps(r, x, *names.get(r["uid"], ())):
                used |= {(x["uid"], s["key"]) for s in got}
                u = _unit(r, old)
                rows.append(_row(WORK, u, _parts(x, got), "" if got else story.dropped(u["mark"], r["uid"]), True, today, off, STEP))
            continue
        heirs, whole, change = story.heirs(r["uid"])
        if heirs and whole:
            rows.append(_row(WORK, _unit(r, r["steps"]) | {"mark": r["uid"], "name": _label(r["names"])}, [p for x in heirs for p in _parts(x, x["steps"])], "", True, today, off))
        else:
            rows += [_row(WORK, _unit(r, [s]), [], change if whole else "", True, today, off) for s in r["steps"]]
    rows += [_row(WORK, _unit(x, [s]), _parts(x, [s]), "", False, today, off) for x in now.values() for s in x["steps"] if (x["uid"], s["key"]) not in used]
    at = next(i for i, x in enumerate(story.layers) if _s(x["r"].get("version")) == _s(base["version"]))
    a, b = _stones(base.get("milestones") or []), _stones(_rows(_source(root, "plan.yaml"), "milestones"))
    was, used = {x["mark"]: x for x in a}, set()
    for y in b:   # ゲートは、承認した計画の物で見る（承認済みの版を後から付けても、済んだことにしない）
        y["actual"] = _date(stone_done(root, {**y, "gate": was[y["mark"]].get("gate") if y["mark"] in was else y.get("gate")}))
        y["done"], y["end"] = bool(y["actual"]), _s(y.get("date"))
    have = {y["mark"]: y for y in b}
    for r in a:
        r["end"], got, change = _s(r.get("date")), [], ""
        if r["mark"] in have:
            got = [have[r["mark"]]]
        elif on := _date(_s((base.get("ended") or {}).get(r["mark"])) or stone_done(root, {"gate": r.get("gate")})):   # 済んだ後に消した
            got = [{**r, "actual": on, "done": True}]
        else:
            to, cut = story.lands(r["mark"], at)
            got, change = [have[m] for m in sorted(to)], story._drop(r["mark"], at) or (GONE if cut else "")
        used |= {y["mark"] for y in got}
        rows.append(_row(STONE, r, got, change, True, today, off))
    rows += [_row(STONE, y, [y], "", False, today, off) for y in b if y["mark"] not in used]
    home = {(r["uid"], r["pid"]): story.reach("", r["uid"], r["pid"], at)[0] for r in rows if r["pid"] and r["what"] == WORK}
    return [{**r, "home": home.get((r.get("uid"), r["pid"]), set()), "phase": story.name(r["pid"]), "now_phase": story.name(r["at"][0]) if r["at"] else ""} for r in rows]


# ---------------------------------------------------------------- 人が書く記録（外す）
def _drops(root: pathlib.Path) -> tuple[list[tuple[str, str, set[str]]], list[str], list[dict]]:
    """(承認した変更で外した物 [(記録したときの基準の版, 変更の番号, 印の集まり)], 記録の欠け, 手順の替えの行)。承認した変更の番号と、人・日がそろった行だけを使う。手順の替えの行の cut は、無くした手順の、承認した変更の番号。"""
    got, bad = [], []
    rows, steps = _rows(_load(root / FILE), "dropped"), _rows(_load(root / FILE), STEPS_TO)
    book = _changes(root) if rows or any(_said(r, "to") == [GONE] for r in steps) else {}
    for i, r in enumerate(rows, 1):
        if why := _drop_error(book, r):
            bad.append(f"計画から外した作業の記録 {i} 行目: {why}")
        else:
            got.append((_s(r.get("version")), _s(r.get("change")), {_s(x) for x in r.get("works") or []}))
    return got, bad, [{**r, "cut": _s(r.get("change")) if _said(r, "to") == [GONE] and not _change_error(book, r) else ""} for r in steps]


def _changes(root: pathlib.Path) -> dict:
    """{番号: 変更 1 件}。承認したかの見分けは、変更管理の側（change_record）に任せる。"""
    import change_record as REC
    return REC.book(root)


def _drop_error(book: dict, r: dict) -> str:
    if not _s(r.get("by")) or not _date(r.get("on")):
        return "決めた人か会議体と、日（YYYY-MM-DD）が要る"
    return _change_error(book, r)


def _change_error(book: dict, r: dict) -> str:
    """記録に書いた変更が、承認されて今も効いている物でなければ、その理由。"""
    if not (cid := _s(r.get("change"))):
        return f"変更管理台帳で承認した変更の番号が要る（理由だけでは外せない）。{NO_CHANGE}"
    k = book.get(cid)
    if k is None or k.row is None:
        return f"変更管理台帳に {cid} が無い。{NO_CHANGE}"
    if k.dropped:
        return f"{cid} は、{k.dropped} でやめた変更である"
    if k.decision == CL.DECISIONS[0]:
        return ""
    if _s(k.row.get("decision")) == CL.DECISIONS[0]:
        return f"{cid} は台帳に承認とあるが、まだ使えない（main に入っていない承認か、承認の後に中身を変えた物）。台帳（{CL.FILE}）の行を main に入れるか、変更の要求の手順で承認を記録する"
    return f"{cid} は、まだ承認していないか、却下・取り下げになっている。{CL.FILE} の判断を確かめる"


NO_CHANGE = f"無ければ、{CL.FILE} に 1 件起こす（番号・件名・理由・影響を書き、双方の承認した人と日を記録する）"


# ---------------------------------------------------------------- 承認した中身が変わっていないか
def seal(added, moves=()) -> str:
    """版の記録の指紋: 足した作業の元（reviews の added の uid と from）と、その版で無くなったフェーズ・区切り・手順の行（moved_phases・moved_milestones・renamed_steps）。"""
    said = sorted([_s(r.get("uid")), *_said_origin(r)] for r in added or [] if isinstance(r, dict))
    more = sorted([[_s(r.get(k)) for k in ("uid", "step", "why", "change")], _said(r, "works"), _said(r, "to")] for r in moves)
    return hashlib.sha256((repr(said) + (repr(more) if more else "")).encode()).hexdigest()[:16]


def _seal_of(root: pathlib.Path, r: dict) -> str:
    """見直し r の版の記録の、今の指紋。無くなった物の行は、前の基準の版の番号で書いてある物。"""
    doc, v = _load(root / FILE), _s(_before(root, r).get("version"))
    return seal(r.get("added"), [x for key in (PHASES_TO, STONES_TO, STEPS_TO) for x in _rows(doc, key) if v and _s(x.get("version")) == v])


def untrusted(root: pathlib.Path) -> bool:
    """基準にしたどれかの版か、片方が承認した案の、写しか版の記録が、承認したときの物か確かめられないか（指紋が無い・合わない）。"""
    wait = _open(root)
    return any(not _s(r.get("copy_sha")) or _digest(copy_path(root, r["version"])) != _s(r["copy_sha"]) or _seal_of(root, r) != _s(r.get("added_sha"))
               for r in [*_bases(root), *([wait] if wait and _signed_by(wait) else [])])


# ---------------------------------------------------------------- 版を通した、行の一生
NEW = "新しい作業"
HINT = re.compile("残|続き|持ち越し|未了")   # 書き忘れの知らせだけに使う（判定には使わない）
NO_ORIGIN = "元が無い"
PHASES_TO, STONES_TO, STEPS_TO = "moved_phases", "moved_milestones", "renamed_steps"   # 無くなったフェーズの行き先・無くなった区切りの行き先・無くなった手順の今の名前
GONE = "無くした"
NOT_SAID = "行き先がまだ書かれていない"
WRONG_VERSION = "行の version が {} になっていて、使えない（正しくは {}。無くなる前の、承認した版の番号で、道具が書く）"


def _said(r: dict, key: str) -> list[str]:
    """人が 1 つの値か並びで書く欄を、並びにする。"""
    v = r.get(key)
    return [x for x in map(_s, v if isinstance(v, list) else [v]) if x]


def _said_origin(r: dict) -> list[str]:
    return _said(r, "from")


def _layer(rows: list[dict], phases: list[dict], r: dict, stones: list[dict] = (), ended=()) -> dict:
    """計画の 1 つの版: {rows: {uid: 行}, order: 大日程のフェーズの uid の並び, ids: {フェーズの番号: uid}, names: {フェーズの uid: 名前}, r: 見直しの行, bad: {uid: 元が使えない理由}, gone: 記録の無いまま消えた行の uid, sent: {この版で無くなったフェーズの uid: (行き先, 使えない理由)}, stones: {区切りの uid: 行}, stray: sent と同じ形の、無くなった区切り, ended: 終わった物の印}。"""
    return {"rows": {x["uid"]: x for x in rows}, "order": [_s(p.get("uid")) for p in phases], "ids": {_s(p["id"]): _s(p.get("uid")) for p in phases if _s(p.get("id"))},
            "names": _names_in({"phases": phases}, rows), "r": r, "bad": {}, "gone": [], "sent": {},
            "stones": {x["mark"]: x for x in _stones(list(stones))}, "stray": {}, "ended": set(ended)}


class _Story:
    """計画の版を古い順に並べた物（承認した版…・承認を待つ案・今の計画）と、そこから決まる行の一生。見分けは uid、つながりは見直しの記録（added の from・dropped・moved_phases・moved_milestones・renamed_steps）だけで決め、名前は見ない。"""

    def __init__(self, layers: list[dict], drops: list[tuple[str, str, set[str]]], phases_to: list[dict] = (), steps_to: list[dict] = (), stones_to: list[dict] = (), over=lambda row: False):
        """over は、区切りの行のゲートが承認済みか。"""
        self.layers, self.now, self.drops, self.moved, self.steps_to = layers, layers[-1], drops, {"order": phases_to, "stones": stones_to}, steps_to
        self.origins: dict[str, list[tuple[str, str]]] = {}   # 行の uid → 元 [(w: 行・p: フェーズ, uid)]。新しい作業は空の並び
        self.kids: dict[str, list[str]] = {}
        self._walks: dict[str, tuple[set[str], set[str], set[str], set[str]]] = {}
        self._faded: list | None = None
        known: set[str] = set()
        for i, b in enumerate(layers):
            self._read(i, set(b["rows"]) - known if i else set(), known | set(b["rows"]))
            known |= set(b["rows"])
        for x in layers:   # 後の版の記録に書いた元があれば、足りている
            x["bad"] = {m: why for m, why in x["bad"].items() if why != NO_ORIGIN or m not in self.origins}
        for m in [m for m in self.origins if self._loops(m)]:
            layer = next(x for x in reversed(layers) if any(_s(r.get("uid")) == m and _said_origin(r) for r in _rows(x["r"], "added")))
            layer["bad"][m] = "つながりが輪になる（自分か、自分の残りを元にしている）"
        self.bad = {m for x in layers for m in x["bad"]}
        for m, src in self.origins.items():
            for kind, k in src:
                if kind == "w" and k != m:
                    self.kids.setdefault(k, []).append(m)
        self.lost: set[str] = set()   # 前の版にあって今は無く、外した記録も引き継ぎの記録も無い行
        for i, (a, b) in enumerate(zip(layers, layers[1:])):
            b["gone"] = [m for m in a["rows"] if m not in b["rows"] and m not in self.now["rows"] and not m.startswith("?") and m not in self.kids and not self._drop(m, i)]
            self.lost -= set(b["rows"])
            self.lost |= set(b["gone"])
            b["sent"] = {q: self.goes(q, i + 1) for q in a["order"] if q not in b["order"] and q not in self.now["order"] and not q.startswith("?")}
            b["stray"] = {q: self.goes(q, i + 1, "stones") for q, x in a["stones"].items() if q not in b["stones"] and q not in self.now["stones"] and not q.startswith("?")
                          and q not in a["ended"] and not over(x) and not self._drop(q, i)}

    def _read(self, i: int, fresh: set[str], known: set[str]) -> None:
        """i 番目の版の見直しの記録（added）から、行の元を読む。足した行（fresh）には元が要り、ほかの行には任意で書ける。読めない物を、近い物に読み替えない（元が無いのと同じに扱う）。"""
        b, said = self.layers[i], {}
        for r in _rows(b["r"], "added"):
            said.setdefault(_s(r.get("uid")), []).append(r)
        for m in [*said, *(m for m in b["rows"] if m in fresh and m not in said)]:
            got = self._origin(i, m, said.get(m, []), known)
            if b["rows"].get(m, {}).get("twin"):   # 写して貼った行: 元の行の続きかもしれない
                got = [("w", b["rows"][m]["twin"])]
                b["bad"][m] = "印が、ほかの行と重なっている"
            if isinstance(got, list):
                self.origins[m] = [*self.origins.get(m, []), *got]
            elif got != NO_ORIGIN or m in fresh:
                b["bad"][m] = got

    def _origin(self, i: int, m: str, rows: list[dict], known: set[str]) -> list[tuple[str, str]] | str:
        said = _said_origin(rows[0]) if rows else []
        if len(rows) > 1:
            return "同じ作業の行が 2 つある"
        if not said:
            return NO_ORIGIN
        if m not in known:
            return "この版までの作業に無い印である"
        if said == [NEW]:
            return []
        if NEW in said:
            return f"「{NEW}」は、ほかの値と並べない"
        past, out = self.layers[i::-1], []
        home = next(x["rows"][m]["pid"] for x in past if m in x["rows"])
        for v in said:
            if v in known:
                out.append(("w", v))
                continue
            pid = next((v if v in x["names"] else x["ids"][v] for x in past if v in x["names"] or v in x["ids"]), "")
            if not pid:
                return f"「{v}」は、この版までの作業の印にも、大日程のフェーズの番号にも無い"
            spots = next((x["order"] for x in past if {pid, home} <= set(x["order"])), [])
            if pid == home or spots and spots.index(pid) > spots.index(home):
                return f"「{v}」（{self.name(pid)}）は、足した先（{self.name(home)}）と同じか、後のフェーズにある"
            out.append(("p", pid))
        return "作業の印と、フェーズの番号を混ぜない" if len({k for k, _ in out}) > 1 else out

    def name(self, pid: str) -> str:
        return next((x["names"][pid] for x in reversed(self.layers) if x["names"].get(pid)), pid.lstrip("/"))

    def _up(self, m: str) -> list[str]:
        return [k for kind, k in self.origins.get(m, []) if kind == "w"]

    def chain(self, m: str) -> list[str]:
        """行と、元を始めまでたどった行の全部。"""
        out, todo = [], [m]
        while todo:
            if (k := todo.pop()) not in out:
                out.append(k)
                todo += self._up(k)
        return out

    def _loops(self, m: str) -> bool:
        return any(m in self.chain(k) for k in self._up(m))

    def _base(self, i: int) -> int:
        """i 番目の版までで、最後に承認した版の番号（無くなった物の行に書く version）。"""
        return max((int(x["r"]["version"]) for x in self.layers[:i + 1] if _s(x["r"].get("based_on"))), default=0)

    def _lasts(self, q: str, key: str) -> list[int]:
        """q があった版のうち、次の版に無い物（並びの何番目か）。"""
        return [i for i, (a, b) in enumerate(zip(self.layers, self.layers[1:])) if q in a[key] and q not in b[key]]

    def _said_to(self, q: str, i: int, key: str = "order") -> list[dict]:
        """i 番目の版で無くなったフェーズか区切り q の、行き先の行。無くなる前の、承認した版の番号で書いた行だけを使う。"""
        v = self._base(max(j for j, x in enumerate(self.layers[:i]) if q in x[key]))
        return [r for r in self.moved[key] if _s(r.get("uid")) == q and _s(r.get("version")) == str(v)]

    def _misdated(self, q: str, i: int, key: str) -> str:
        """q の行き先の行が、版の番号を違えて書いてあれば、その理由。前に無くなったときの行は、違えた物とみない。"""
        good = {str(self._base(j)) for j in self._lasts(q, key)}
        bad = [_s(r.get("version")) for r in self.moved[key] if _s(r.get("uid")) == q and _said(r, "to") and _s(r.get("version")) not in good]
        return WRONG_VERSION.format(bad[0], self._base(max(j for j, x in enumerate(self.layers[:i]) if q in x[key]))) if bad else ""

    def goes(self, q: str, i: int, key: str = "order") -> tuple[set[str], str]:
        """i 番目の版で無くなったフェーズ（key が stones なら区切り）q の (行き先: その版の uid, 使えない理由)。行き先がその版にも無ければ、その行き先をたどる。無くした物は、行き先も理由も空。
        区切りの行き先は、その版で足した区切りだけ（前からある区切りに束ねるのは「無くした」と理由を書く。済んだ区切りを指して、済んだことにしない）。"""
        b, out, todo, seen, gone = self.layers[i], set(), [(q, "")], set(), False
        while todo:
            k, said = todo.pop()
            if k in b[key]:
                out.add(k)
            if k in b[key] or k in seen:
                continue
            seen.add(k)
            if not any(k in x[key] for x in self.layers[:i]):
                return set(), f"「{said}」は、{'今のフェーズの印にも番号にも' if key == 'order' else 'この版の区切りの印に'}無い"
            rows = self._said_to(k, i, key)
            if len(rows) > 1:
                return set(), f"同じ{'フェーズ' if key == 'order' else '区切り'}の行が 2 つある"
            to, why = _said(rows[0], "to") if rows else [], _s(rows[0].get("why")) if rows else ""
            if not to:
                return set(), self._misdated(k, i, key) or (f"「{said}」は、今のフェーズの印にも番号にも無い" if said else NOT_SAID)
            if GONE in to and len(to) > 1:
                return set(), f"「{GONE}」は、ほかの値と並べない"
            if not why and (GONE in to or key == "stones"):
                return set(), f"「{GONE}」とした理由（why）が無い" if GONE in to else "理由（why）が無い"
            last = max(j for j, x in enumerate(self.layers[:i]) if k in x[key])
            old = self.layers[last]
            if past := [v for v in to if v != GONE and any((u := b["ids"].get(v, v) if key == "order" else v) in x[key] for x in self.layers[:i]) and not any(u in x[key] for x in self.layers[last + 1:i + 1])]:
                return set(), f"「{past[0]}」は、この{'フェーズ' if key == 'order' else '区切り'}が無くなったときには、もう無い"
            if key == "stones" and (had := [v for v in to if v in old[key]]):
                return set(), f"「{had[0]}」は、前の版からある区切りである（行き先に書けるのは、この版で足した区切りだけ。前からある区切りにまとめたのなら「{GONE}」とし、why にそう書く）"
            gone = gone or to == [GONE]
            todo += [(b["ids"].get(v, v) if key == "order" else v, v) for v in to if v != GONE]
        return out, "" if out or gone else "行き先が輪になっている"

    def lands(self, q: str, i: int) -> tuple[set[str], bool]:
        """i 番目の版の区切り q を、今のどの区切りで見るか: (今の区切りの uid, 承認した版で「無くした」としたか)。行き先が分からなければ、どちらも空。"""
        at = next((j for j in range(i + 1, len(self.layers)) if q not in self.layers[j]["stones"]), None)
        if at is None or q in self.now["stones"]:
            return {q} & set(self.now["stones"]), False
        to, why = self.goes(q, at, "stones")
        if why or not to:
            return set(), not why and bool(_s(self.layers[at]["r"].get("based_on")))
        got = [self.lands(x, at) for x in to]
        return set().union(*(x for x, _ in got)) if all(x or cut for x, cut in got) else set(), all(cut for _, cut in got)

    def reach(self, m: str, k: str, q: str, i: int) -> tuple[set[str], set[str]]:
        """i 番目の版でフェーズ q にあった行 k を、今のどのフェーズで見るか: (今のフェーズの uid, 行き先が分からないか、無くしたフェーズの uid)。
        段と一緒に行き先へ入った行は入った先だけ、ほかのフェーズへ移した行と番号で書いた元（k が空）は行き先の全部。k が無くなっていれば、k を引き継いだ行（m があれば、m までの間の行）で決める。"""
        at = next((j for j in range(i + 1, len(self.layers)) if q not in self.layers[j]["order"]), None)
        if at is None or q in self.now["order"] or q.startswith(("/", "?")):
            return {q}, set()
        to, why = self.goes(q, at)
        if why or not to:
            return {q}, {q}
        land = self._landed(m, k, at) if k else {}
        next_ = [(c, pid) for c, pid in land.items()] if land and set(land.values()) <= to else [(k, d) for d in to]
        got = [self.reach(m, c, d, at) for c, d in next_]
        return set().union(*(x for x, _ in got)), set().union(*(x for _, x in got))

    def _landed(self, m: str, k: str, at: int) -> dict[str, str]:
        """行 k が at 番目の版で置かれた所 {行の uid: フェーズの uid}。k が無ければ、引き継いだ行の所。引き継いだ先が無い物は、所を空にする。"""
        rows, out, todo, seen, line = self.layers[at]["rows"], {}, [k], set(), set(self.chain(m)) if m else None
        while todo:
            if (c := todo.pop()) in seen:
                continue
            seen.add(c)
            kids = [x for x in self.kids.get(c, []) if line is None or x in line] if c not in rows else []
            todo += kids
            if c in rows or not kids:
                out[c] = rows[c]["pid"] if c in rows else ""
        return out

    def walk(self, m: str) -> tuple[set[str], set[str], set[str], set[str]]:
        """行が通ったフェーズを、今のフェーズで言い直した物: (各版でその行があった所と、元をたどった先の行が通った所の全部, 元が分からず残りかもしれない、前のフェーズ,
        行き先が分からないか、無くしたフェーズ（通った行が終わるまで、どのフェーズも満たすと言えない）, そのうちこの行そのものがあった所)。"""
        if m not in self._walks:
            passed, hidden, adrift, own = set(), set(), set(), set()

            def put(into, k, q, i):
                got, lost = self.reach(m, k, q, i)
                for x in into:
                    x |= got
                adrift.update(lost)
            for k in self.chain(m):
                for q in [q for kind, q in self.origins.get(k, []) if kind == "p"]:
                    put([passed], "", q, max((i for i, x in enumerate(self.layers) if q in x["order"]), default=len(self.layers)))
                for i, x in enumerate(self.layers):
                    if k in x["rows"]:
                        home = x["rows"][k]["pid"]
                        put([passed, own] if k == m else [passed], k, home, i)
                        for q in (x["order"][:x["order"].index(home)] if home in x["order"] else x["order"]) if k in self.bad else []:
                            put([hidden], "", q, i)
            self._walks[m] = passed, hidden - passed, adrift, own
        return self._walks[m]

    def _said_step(self, m: str, k: str, i: int, j: int) -> tuple[str, str]:
        """i 番目の版の行 m にあり、次にその行がある j 番目の版で無くなった手順 k の (今の名前, 使えない理由)。承認した変更で無くしたのなら、どちらも空。"""
        a, b, v = self.layers[i]["rows"][m], self.layers[j]["rows"][m], self._base(i)
        rows = [r for r in self.steps_to if _s(r.get("step")) == k and m in _said(r, "works")]
        here = [r for r in rows if _s(r.get("version")) == str(v)]
        here = [r for r in here if _said(r, "to")] or here
        to = _said(here[0], "to") if here else []
        if not to:
            at = [n for n, x in enumerate(self.layers) if m in x["rows"]]
            keys = {n: {s["key"] for s in self.layers[n]["rows"][m]["steps"]} for n in at}
            good = {str(self._base(n)) for n, o in zip(at, at[1:]) if k in keys[n] and k not in keys[o]}
            bad = [_s(r.get("version")) for r in rows if _said(r, "to") and _s(r.get("version")) not in good]
            return "", WRONG_VERSION.format(bad[0], v) if bad else NOT_SAID
        if len(here) > 1:
            return "", "同じ手順の行が 2 つある"
        if to == [GONE]:
            return "", "" if here[0].get("cut") else f"「{GONE}」とした、承認した変更の番号（change）が無いか、使えない"
        if len(to) > 1:
            return "", "今の名前は 1 つだけ書く"
        if to[0] in {s["key"] for s in a["steps"]}:
            return "", f"「{to[0]}」は、前の版のこの行に前からあった手順である"
        return (to[0], "") if to[0] in {s["key"] for s in b["steps"]} else ("", f"「{to[0]}」は、この行の今の手順に無い")

    def _next_step(self, m: str, k: str, i: int, j: int) -> tuple[str, str]:
        """i 番目の版の行 m の手順 k を、次にその行がある j 番目の版で見た (今の名前, 無くなった理由)。手順に分けない行は、行の全部で 1 つとみる。
        手順を持つ行を、分けない完了の行に直したときは、終わっていたと分からない手順を、無くなった物として聞く。"""
        a, b = self.layers[i]["rows"][m], self.layers[j]["rows"][m]
        if _one(a) or k == W.ONE_ROW:
            return W.ONE_ROW, ""
        if _one(b) and (m not in self.layers[j]["ended"] or f"{m}#{k}" in self.layers[i]["ended"]):
            return W.ONE_ROW, ""
        return (k, "") if k in {s["key"] for s in b["steps"]} else self._said_step(m, k, i, j)

    def traced(self, m: str, i: int, j: int = -1) -> tuple[dict[str, str], set[str]]:
        """i 番目の版の行 m の手順を、j 番目の版（無ければ今）までたどる: ({手順: 今の名前}（変わった物だけ）, 無くなった手順)。"""
        names, lost = {}, set()
        at = [n for n in range(i, len(self.layers) if j < 0 else j + 1) if m in self.layers[n]["rows"]]
        for s in self.layers[i]["rows"][m]["steps"] if not _one(self.layers[i]["rows"][m]) else []:
            k, spot, got = s["key"], i, s["key"]
            for n in at[1:]:
                if got := self._next_step(m, k, spot, n)[0]:
                    k, spot = got, n
            if not got:
                lost.add(s["key"])
            elif got != s["key"]:
                names[s["key"]] = got
        return names, lost

    def traces(self, version, j: int = -1) -> dict[str, tuple[dict[str, str], set[str]]]:
        """version の版の行ごとの traced。名前が変わるか無くなった手順のある行だけ。"""
        i = next((n for n, x in enumerate(self.layers) if _s(x["r"].get("version")) == _s(version)), -1)
        return {m: got for m in (self.layers[i]["rows"] if i >= 0 else {}) if m in self.layers[j]["rows"] and any(got := self.traced(m, i, j))}

    def _drop(self, mark: str, i: int) -> str:
        """i 番目の版までにあった物を、外した変更の番号。最後にあった承認した版より前の記録は使わない（外した後にまた現れた物）。無ければ空。"""
        uid = mark.split("#")[0]
        last = max((int(x["r"]["version"]) for x in self.layers[:i + 1] if uid in x["rows"] and _s(x["r"].get("based_on"))), default=0)
        return next((cid for v, cid, marks in self.drops if mark in marks and v.isdigit() and int(v) >= last), "")

    def dropped(self, mark: str, uid: str) -> str:
        """手順か行を外した変更の番号。"""
        at = max((i for i, x in enumerate(self.layers[:-1]) if uid in x["rows"] and (mark == uid or mark.split("#", 1)[1] in {s["key"] for s in x["rows"][uid]["steps"]})), default=0)
        k, v = mark.partition("#")[2], str(self._base(at))
        return next((r["cut"] for r in self.steps_to if k and r.get("cut") and _s(r.get("step")) == k and uid in _said(r, "works") and _s(r.get("version")) == v), "") or self._drop(mark, at)

    def heirs(self, m: str) -> tuple[list[dict], bool, str]:
        """無くなった行 m を引き継いだ今の行: (今の行, 引き継いだ先が全部分かるか, 外した変更の番号)。引き継いだ先も無ければ、その先をたどる。"""
        out, whole, change, seen, todo = [], True, "", {m}, [m]
        while todo:
            k = todo.pop()
            if k in self.now["rows"]:
                out.append(self.now["rows"][k])
                continue
            todo += [x for x in self.kids.get(k, []) if x not in seen]
            seen |= set(self.kids.get(k, []))
            if k not in self.kids:
                cid = self._drop(k, len(self.layers) - 2)
                whole, change = whole and bool(cid), change or cid
        return out, whole, change

    def faded(self) -> list[tuple[dict, dict, int]]:
        """行に残ったまま、記録の無いまま消えた手順 [(その手順が最後にあった行, 手順, 何番目の版で消えたか)]。同じ名前の手順が戻るか、今の名前か外した記録があれば入れない。理由は why_faded。"""
        if self._faded is None:
            self._faded, self._why = [], {}
            for m in dict.fromkeys(m for x in self.layers for m in x["rows"]):
                if m not in self.now["rows"] and m not in self.kids:   # 行ごと消えた物は lost が言う
                    continue
                at, gone = [i for i, x in enumerate(self.layers) if m in x["rows"]], {}
                for i, j in zip(at, at[1:]):
                    for s in self.layers[i]["rows"][m]["steps"]:
                        gone |= {s["key"]: (i, j, s, why)} if (why := self._next_step(m, s["key"], i, j)[1]) else {}
                last = self.layers[at[-1]]["rows"][m]
                have = {s["key"] for s in last["steps"]}
                for k, (i, j, s, why) in gone.items():
                    if k not in have and not (_one(last) and m not in self.layers[at[-1]]["ended"]) and not self._drop(f"{m}#{k}", i):
                        self._faded.append((self.layers[i]["rows"][m], s, j))
                        self._why[m, k] = why
        return self._faded

    def why_faded(self, m: str, k: str) -> str:
        """faded の手順の、今の名前が使えない理由。"""
        self.faded()
        return self._why[m, k]

    def voided(self, q: str) -> list[str]:
        """無くしたとしたフェーズ q を通った、終わっていない行。"""
        return [m for m, x in self.now["rows"].items() if q in self.walk(m)[2] and _ended(x["steps"], dt.date.max)[0] != ENDED]


_LAST: list[list] = []   # 直前に組んだ物 [元にした原本, 組んだ物]


def _story(root: pathlib.Path) -> _Story | None:
    """版を通した行の一生。計画の版（承認した物か、承認を待つ案）が 1 つも無ければ None。原本が変わらない間は 1 度だけ組む（1 回の確かめで何度も見るため）。返した物は書き換えない。"""
    import phase_close as PC
    wait, (drops, _, steps) = _open(root), _drops(root)
    rows = _bases(root) + ([wait] if wait and copy_of(root, wait["version"]) else [])
    if not rows:
        return None
    plan, copies = _source(root, "plan.yaml"), [copy_of(root, r["version"]) for r in rows]
    gates, seen = _rows(_load(root / PC.GATE_LOG), "gates"), [_load(root / FILE), plan, _now(root), *copies]
    if not _LAST or len(_LAST[0]) != len(seen) or any(a is not b for a, b in zip(_LAST[0], seen)) or _LAST[2:] != [drops, steps, gates]:
        layers = [_layer(_was(c), _rows(c, "phases"), r, c.get("milestones") or [], c.get("ended") or {}) for r, c in zip(rows, copies)]
        layers.append(_layer(_now(root), _phase_rows(plan), {}, _rows(plan, "milestones"), ended_in(plan, _now(root))))
        doc = _load(root / FILE)
        _LAST[:] = [seen, _Story(layers, drops, _rows(doc, PHASES_TO), steps, _rows(doc, STONES_TO), lambda x: bool(stone_done(root, {"gate": x.get("gate")}))), drops, steps, gates]
    return _LAST[1]


def _layer_of(root: pathlib.Path, rid: str) -> tuple[int, dict]:
    """見直し rid の版（並びの何番目か, 版）。比べられる見直しでなければ (-1, {})。"""
    story = _story(root)
    return next(((i, x) for i, x in enumerate(story.layers[:-1] if story else []) if _s(x["r"].get("id")) == _s(rid) and _s(rid)), (-1, {}))


def unsourced(root: pathlib.Path, rid: str) -> list[str]:
    """見直し rid の版の、元の記録が無いか使えない行・記録の無いまま消えた行・行き先の無いフェーズと手順を言う文（理由ごとに 1 つ）。"""
    i, layer = _layer_of(root, rid)
    if layer:
        bad = _bad_text(root, layer, layer["bad"])
        return bad[:-1] + [f"{x}。{_how(_s(rid))}" for x in bad[-1:]] + _gone_text(root, layer) + _sent_text(root, i)
    return ["足した作業の元を確かめられない（この版の写しが無いか、ほかの案が承認を待っている）"] if _before(root, review(root, rid)) else []


def _some(said: list[str]) -> str:
    return "・".join(said[:5]) + (" ほか" if len(said) > 5 else "")


def _bad_text(root: pathlib.Path, layer: dict, bad: dict[str, str]) -> list[str]:
    by: dict[str, list[str]] = {}
    for m, why in bad.items():
        by.setdefault(why, []).append(_who(root, m))
    return [f"足した作業 {len(x)} 件: {why}（{_some(x)}）" for why, x in by.items()]


def _gone_text(root: pathlib.Path, layer: dict) -> list[str]:
    who = [_who(root, m) for m in layer["gone"]]
    return [f"前の版にあった作業 {len(who)} 件が、外した記録も引き継ぎの記録も無いまま消えた（{_some(who)}）。承認した変更で減らしたのなら drop --work 印 --change 変更の番号 で外し、"
            "ほかの行に引き継いだのなら、その行の from に消えた行の印を書く。間違えて消したのなら、行を印ごと戻す"] if who else []


def _sent_text(root: pathlib.Path, i: int) -> list[str]:
    """i 番目の版で無くなったフェーズ・区切り・手順のうち、行き先か今の名前が記録に無いか、使えない物を言う文。"""
    story, out = _story(root), []
    for q, (to, why) in story.layers[i]["sent"].items():
        at = f"無くなったフェーズ「{story.name(q)}」（印 {q}）"
        if why:
            out.append(f"{at}の行き先: {why}。{FILE} の {PHASES_TO} の、この uid の行の to に、行き先の今のフェーズの uid か番号（[PH-3] の形。分けたのなら全部）を書く。行き先が無ければ to に「{GONE}」、why に理由を書く")
        elif not to and (left := story.voided(q)):
            out.append(f"{at}は「{GONE}」としてあるが、通った作業 {len(left)} 件（{_some([_who(root, m) for m in left])}）がまだ終わっていない。その作業を見るフェーズを、行き先に書く")
    fresh = [f"{m}「{x['name']}」" for m, x in story.layers[i]["stones"].items() if i and m not in story.layers[i - 1]["stones"]]
    for q, (to, why) in story.layers[i]["stray"].items():
        if why:
            x = story.layers[i - 1]["stones"][q]
            out.append(f"無くなった区切り「{x['name']}」（予定 {_s(x.get('date')) or '未定'}・印 {q}）の行き先: {why}。{FILE} の {STONES_TO} の、この uid の行の to に「{GONE}」、why に理由を書く。"
                       f"ほかの区切りに替えたのなら、to にこの版で足した区切りの印（{_some(fresh) or '今は無い'}）、why に理由を書く。間違えて消したのなら、行を印ごと戻す")
    by: dict[tuple[str, str], list[str]] = {}
    for r, s, j in story.faded():
        by.setdefault((s["key"], story.why_faded(r["uid"], s["key"])), []).extend([r["uid"]] if j == i else [])
    out += [f"無くなった手順「{k}」（作業 {len(x)} 件: {_some([_who(root, m) for m in x])}）の今の名前: {why}。{FILE} の {STEPS_TO} の、この手順の行の to に、次のどちらかを書く: 名前を直したのなら、直した後の新しい名前"
            f"（前からあった手順の名前は書けない。手順に分けない 1 行にまとめたのなら「{W.ONE_ROW}」）/ 減らしたのなら「{GONE}」とし、change に変更管理台帳で承認した変更の番号を書く" for (k, why), x in by.items() if x]
    return out


def _who(root: pathlib.Path, uid: str) -> str:
    story = _story(root)
    x = next((x["rows"][uid] for x in reversed(story.layers) if uid in x["rows"]), None)
    return f"「{_label(x['names'])}」{x['phase']}・印 {uid}" if x else f"印 {uid}"


def _how(rid: str) -> str:
    """元の書き方（検査と承認の断りに添える）。"""
    return (f"見直し {rid} の added の行の from に、次のどれか 1 通りを書く: 前の作業の残りなら、その行の印（[\"印\"]。いくつでも）/ 元の行が一覧に無ければ、フェーズの番号（[PH-3] の形。いくつでも）/ "
            f"残りでなければ {NEW}。同じフェーズの中で分けた物には、分ける前の行の印か、その行の元を書く。足した行の全部と、元の候補は origin {rid} が出す（記録に行が無ければ置く）")


def _added(old: set[str], now: list[dict], said: list[dict]) -> list[dict]:
    """足した行（old は前の版までにあった uid）の、元を書く行。said は引き継ぐ記録で、書いてある元は残す。前からある行に任意で書いた元も残す。"""
    keep = {_s(r.get("uid")): r["from"] for r in said if _said_origin(r)}
    return [{"uid": x["uid"], "name": _label(x["names"]), "phase": x["phase"], "from": keep.get(x["uid"], "")} for x in now if old and x["uid"] not in old or x["uid"] in keep]


def _phases(root: pathlib.Path, base: dict) -> tuple[dict[str, tuple[str, str]], dict[str, tuple[str, str]]]:
    """承認した計画と今の計画のフェーズ: {uid: (始め, 終わりの月)}。始めは、作業があればいちばん早い作業の日。"""
    def spans(phases, rows):
        out = {_s(p.get("uid")): (_s(p.get("start")), _s(p.get("end"))) for p in phases}
        for r in rows:
            starts, ends = [s["start"] for s in r["steps"] if s["start"]], [s["end"][:7] for s in r["steps"]]
            a, b = out.get(r["pid"], ("", ""))
            out[r["pid"]] = (min([x for x in (a if len(a) > 7 else "", *starts) if x], default=a), max([b, *ends]))
        return out
    return spans(_rows(base, "phases"), _was(base)), spans(_phase_rows(_source(root, "plan.yaml")), _now(root))


def _pid(root: pathlib.Path, phase) -> str:
    """フェーズ（大日程の行・uid・番号・名前）の uid。今の計画に無ければ承認した計画から引く。引けなければ、大日程に無い工程とみる。"""
    now = _phase_rows(_source(root, "plan.yaml"))
    if isinstance(phase, dict):   # 印が重なっていれば、同じ行の仮の印を返す
        return next((p["uid"] for keys in (("uid", "id", "name"), ("id", "name"), ("id",), ("name",)) for p in now if all(p[k] == _s(phase.get(k)) for k in keys)), "?")
    return next((_s(p.get("uid")) for rows in (now, _rows(baseline(root), "phases")) for k in ("uid", "id", "name") for p in rows if _s(p.get(k)) == phase), f"/{phase}") if phase else ""


def _vanished(rows: list[tuple[dict, dict, int]]) -> str:
    """消えた手順を言う文（客先に見せる文と同じ）。"""
    who = _some([f"「{_label(r['names'])}」の「{s['step']}」" for r, s, _ in rows])
    return f"作業の手順 {len(rows)} 件（{who}）が、終わった記録の無いまま作業の一覧から消えた。残っているのなら一覧に戻し、名前を直したのなら今の名前を、減らしたのなら承認した変更の番号を記録する"


def _unsure_text(rows: list[dict], name=None) -> list[str]:
    """確かめられない物を言う文（理由ごとに 1 つ。客先に見せる文と同じ）。name はフェーズの uid → 名前（無ければ、どこの物かを言わない）。"""
    forms = {(WORK, LOST): "承認した計画の作業 {n} 件{at}が、今の計画に無い", (STONE, LOST): "承認した計画の区切り {n} 件{at}が、今の計画に無い",
             (WORK, STEP): "承認した計画の作業の手順 {n} 件{at}が、終わった記録の無いまま作業の一覧から消えた",
             (WORK, NO_ACTUAL): "完了とした作業 {n} 件{at}に、終わった日の記録が無い", (WORK, NO_MARK): "終わった日があるのに完了になっていない作業が {n} 件{at}ある",
             (WORK, NO_DUE): "承認した計画で終わりの日が決まっていない作業が {n} 件{at}ある", (STONE, NO_DUE): "承認した計画で日が決まっていない区切りが {n} 件{at}ある",
             (WORK, NO_END): "今の計画で終わりの日が未定か空の作業が {n} 件{at}ある", (STONE, NO_END): "今の計画で日が未定か空の区切りが {n} 件{at}ある"}
    out = []
    for (what, why), form in forms.items():
        hit = [r for r in rows if (r["what"], r["why"]) == (what, why)]
        names = list(dict.fromkeys(r["name"] if what == STONE else name(r["pid"] or r["at"][0]) for r in hit)) if name else []
        out += [form.format(n=len(hit), at=f"（{_some(names)}）" if name else "")] if hit else []
    if name and any(r["why"] == LOST for r in rows):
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


def outside(root: pathlib.Path, today: dt.date) -> tuple[int, int, int]:
    """承認した計画と今の計画で、作業が食い違う数: (計画に無い作業, そのうち終わった物, 計画にあって今は確かめられない作業)。"""
    rows = [r for r in judge(root, today) if r["what"] == WORK]
    extra = [r for r in rows if not r["approved"]]
    return len(extra), sum(r["state"] != OPEN for r in extra), sum(r["approved"] and r["why"] in (LOST, STEP) for r in rows)


def weigh(root: pathlib.Path, today: dt.date, phase="", first: bool = False) -> dict:
    """行（judge）をまとめる。phase は終えるフェーズ（大日程の行・uid・番号・名前。無ければ、計画の全体を途中で見るとき）。
    返すのは {late: {milestones, phases}: 遅れの営業日, days: いちばん大きい遅れ, over: 線を越えた [(名前, 日数)], slow: 進み具合が線を下回る, pace, ratio: 比の言い方,
    unknown: 確かめられない物を言う文, ok: 満たすと言える証拠がそろったか, notes: 根拠に添える文, works: 作業の条件の件数と文}。

    数える物は、終えるフェーズの物は全部。ほかのフェーズからは、日を過ぎて終わっていない物と、日を過ぎたか前のフェーズの確かめられない物だけを足す（前のフェーズの残りを隠さないため）。
    区切りは、フェーズを決められないので、始めの計画を承認した日までの物のほかは、どのフェーズでも数える（遅れて済んだ物は、そのフェーズだけ）。"""
    base, rows, line, story = baseline(root, first), judge(root, today, first), lines(root), _story(root)
    off, (then, now), pid = _off(base), _phases(root, base), _pid(root, phase)
    name = story.name if story else _s
    works = [r for r in rows if r["what"] == WORK]
    # 無くなったフェーズの遅れは、記録に書いた行き先のフェーズの報告で数える
    own = {pid} | {r["pid"] for r in works if r["pid"] and r["pid"] not in now and pid in r["home"]} if pid else set()
    spans = [s[q] for s in (then, now) for q in own if q in s]
    days = [a for a, _ in spans if _date(a)] or [a for a, _ in spans if a]   # 作業の日があれば月でなく日で見る（前のフェーズの終わりの区切りを入れない）
    opens, closes = min(days, default=""), max((b for _, b in spans), default="")
    began = _date(_bases(root)[0].get("based_on")) if base else None

    def mine(r):
        if r["what"] == STONE:
            at = _iso(r["due"] or r["now_end"])
            return bool(pid and at and opens and opens <= at and at[:7] <= closes)
        return bool(pid) and (pid in r["home"] or pid in r["at"])

    def counts(r):
        if mine(r):
            return True
        if r["what"] == STONE:
            return r["kind"] in (OVERDUE, UNSURE) and not (r["due"] and began and r["due"] <= began)
        if r["kind"] == UNSURE and not r["due"]:   # 日の決まっていない作業は、前のフェーズの物だけ
            return bool(pid) and then.get(r["pid"] or r["at"][0], ("", ""))[0][:7] < opens[:7]
        return r["kind"] == OVERDUE or r["kind"] == UNSURE and r["due"] < today
    counted = [r for r in rows if counts(r)]

    late: dict[str, dict[str, int]] = {"milestones": {}, "phases": {}}

    def put(part, key, n):
        if n > 0:
            late[part][key] = max(n, late[part].get(key, 0))
    for r in counted:
        put("phases" if r["what"] == WORK else "milestones", name(r["pid"]) if r["what"] == WORK else r["name"], r["days"])
    for r in rows:   # 日が来る前でも、今の計画が自分で後ろへ延びている分（区切り）
        if r["what"] == STONE and r["approved"] and r["state"] == OPEN and r["due"] and r["now_end"]:
            put("milestones", r["name"], business_days(r["due"], r["now_end"], off))
    for q in then:   # 同じく、フェーズの終わり。足した作業が承認した終わりより後ろへ延びていれば、それも数える
        dues = [r["due"] for r in works if r["pid"] == q]
        due = max(dues) if dues and all(dues) else None   # 日の決まっていない作業があるフェーズは、終わりの日も決まっていない
        ends = [max(r["now_end"], today) for r in works if r["state"] == OPEN and r["now_end"] and (r["pid"] == q or not r["approved"] and q in r["at"])]
        ends += [r["done_on"] for r in works if not r["approved"] and r["state"] == ENDED and q in own and r["at"][0] in own]
        if due and ends:
            put("phases", name(q), business_days(due, max(ends), off))
    over = [(k, n) for part in late.values() for k, n in part.items() if n >= line["delay_business_days"]]
    p, state = _pace(rows, today), _work_state(root, pid, today) if pid and base else {}

    have = any(pid in r["home"] for r in works)
    unknown = _unsure_text([r for r in counted if r["kind"] == UNSURE and not (r["why"] == STEP and mine(r))], name) + state.pop("rest", [])
    unknown += ["承認した計画に、このフェーズの作業が無く、比べられない"] if pid and not have else []
    unknown += [TAMPERED] if untrusted(root) and not pid else []
    known = all(r["kind"] != UNSURE for r in counted)
    return {"late": late, "days": max((n for part in late.values() for n in part.values()), default=0), "over": over, "slow": _below(p, line["progress_ratio"]),
            "pace": p, "ratio": _ratio_text(p), "unknown": unknown, "ok": bool(have and known and not unknown),
            "notes": _notes(rows, now, {r["mark"] for r in counted}, name), "works": state}


TAMPERED = "承認した計画の写しか、足した作業の元の記録が、承認したときの物かを確かめられない"


def _work_state(root: pathlib.Path, pid: str, today: dt.date) -> dict:
    """終えるフェーズを通った行（今ある行と、ほかのフェーズへ移した行・残りとして足した行）の、終わっていない作業の数。作業の条件・予定と実績・次へ持ち越す物は、どれもこの結果を読む（別々に数えると、片方だけ「満たす」になる）。
    {open: このフェーズで終わっていない, moved: ほかのフェーズにある、終わっていないと言い切れる物, away: ほかのフェーズにある、終わっていない物の全部（元が分からず、残りかもしれない物も）,
    to: {フェーズ: away の件数}, due: いちばん遅い終わりの日, unclear: 終わったかを確かめられない件数, unsure: 確かめられないか, said: 文, rest: said のうち、予定と実績にも出す文}。"""
    story = _story(root)
    name = story.name(pid)
    here, moved, sent, maybe, blind, hazy, drift, via = [], [], [], [], [], [], [], set()

    def near(m):
        passed, hidden, adrift, _ = story.walk(m)
        return pid in passed or pid in hidden or bool(adrift)
    for x in story.now["rows"].values():
        passed, hidden, adrift, own = story.walk(x["uid"])
        for s in x["steps"] if near(x["uid"]) else []:
            state, _, why = _ended([s], today)
            was = pid in own   # この行が、このフェーズにあったか（なければ、残りとして足した行）
            if pid not in passed | hidden and state != ENDED:
                via |= adrift
            kind = drift if pid not in passed | hidden else maybe if pid in hidden else (blind if was else hazy) if state == UNCLEAR else here if x["pid"] == pid else moved if was else sent
            if state != ENDED:
                kind.append({"what": WORK, "why": why, "pid": x["pid"], "end": s["end"]})
    lost_ = {m: next(x["rows"][m] for x in reversed(story.layers) if m in x["rows"]) for m in story.lost if near(m)}
    lost = [s for r in lost_.values() for s in r["steps"]]
    faded = [x for x in story.faded() if near(x[0]["uid"])]
    at = lambda rows: "・".join(f"{q} {n} 件" for q, n in _tally(story.name(r["pid"]) for r in rows).items())   # noqa: E731
    gone = [f"承認した計画の作業 {len(lost)} 件が、今の計画に無い"] if lost else []
    in_base = {r["uid"] for r in judge(root, today) if pid in r["home"]} if lost_ else set()
    rest = gone if set(lost_) - in_base else []   # 直近の計画でこのフェーズにあった物は、judge が言う
    rest += [f"ほかのフェーズへ移した {len(moved)} 件が、まだ終わっていない"] if moved else []
    rest += [f"{name}の残りの作業 {len(sent)} 件が、ほかのフェーズ（{at(sent)}）にあり、まだ終わっていない"] if sent else []
    rest += [f"{name}の残りの作業 {len(hazy)} 件（{at(hazy)}）が、終わったかを確かめられない"] if hazy else []
    rest += [f"足した作業の元が記録に無い物が {len(maybe)} 件（{at(maybe)}）あり、まだ終わっておらず、{name}の残りかを決められない。"
             f"計画の見直しの記録に、元の作業の印かフェーズの番号か「{NEW}」を書けば決まる"] if maybe else []
    rest += [f"無くなったフェーズ（{_some([story.name(q) for q in sorted(via)])}）の行き先が見直しの記録に無いか使えず、そこを通った作業 {len(drift)} 件（{at(drift)}）が、{name}の物かを決められない"] if drift else []
    rest += [_vanished(faded)] if faded else []
    rest += [TAMPERED] if untrusted(root) else []
    rest += [f"{name}に変わらない印が無いか、ほかのフェーズと重なっていて、どの作業が通ったかを確かめられない"] if pid.startswith("?") else []
    far = [*moved, *sent, *maybe, *drift]
    ends = [r["end"] for r in [*here, *far]]
    return {"open": len(here), "moved": len(moved) + len(sent), "away": len(far), "to": _tally(story.name(r["pid"]) for r in far), "due": max(ends) if ends and all(map(_date, ends)) else "",
            "unclear": len(blind) + len(hazy) + len(lost) + len(faded), "unsure": bool(rest or gone or blind), "said": list(dict.fromkeys(gone + _unsure_text(blind) + rest)), "rest": rest}


def _notes(rows: list[dict], now: dict, counted: set[str], name) -> list[str]:
    """結果を変えないが、承認する人に見せる件数（外した・足した・移した・先の見つからない作業）。"""
    out = []
    for what in (WORK, STONE):
        if hit := [r for r in rows if r["what"] == what and r["kind"] == DROPPED]:
            out.append(f"承認した変更（{'・'.join(sorted({r['change'] for r in hit}))}）で計画から外した{what} {len(hit)} 件は、数えていない")
    works = [r for r in rows if r["what"] == WORK]
    into = _tally(name(r["at"][0]) for r in works if not r["approved"] and r["state"] != ENDED)
    parts = [("足した", sum(into.values())),
             ("移した", sum(r["approved"] and r["state"] == OPEN and r["pid"] not in r["at"] and r["pid"] in now for r in works)),
             ("見つからない", sum(r["kind"] == UNSURE and r["why"] in (LOST, STEP) and r["mark"] not in counted for r in works))]
    if any(n for _, n in parts):
        out.append(f"承認した計画と比べると、まだ終わっていない作業に、{'・'.join(f'{k} {n} 件' + (f"（{'・'.join(f'{q} {m} 件' for q, m in into.items())}）" if k == '足した' else '') for k, n in parts if n)}がある")
    return out


def since_first(root: pathlib.Path, today: dt.date, phase="") -> str:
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
        if r.get("trigger") == FIRST and not _is_first(root, r):
            out.append(("PV1", f"{at}: きっかけの「{FIRST}」は第 1 版だけに書く（見直しのきっかけは {'・'.join(TRIGGERS)} から選ぶ）"))
        if r.get("result") == CHANGE and not _is_first(root, r):
            lack += [] if _rows(r, "alternatives") else ["ほかの案"]
            lack += [f"{p}の「{x}」の差の理由" for p, x in sum(unexplained(root, _s(r.get("id"))), [])]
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
        if r.get("result") == CHANGE and _signed_by(r) and _seal_of(root, r) != _s(r.get("added_sha")):
            out.append(("PV2", f"{at}: 足した作業の元（added）か、無くなったフェーズ・区切り・手順の行き先（{PHASES_TO}・{STONES_TO}・{STEPS_TO}）が、承認の後に変わっているか、指紋（added_sha）が無い。履歴から戻す。"
                               + ("元を直すときは、新しい見直しの版の記録に書く（origin 番号 --work 印）" if _s(r.get("based_on")) else f"直すのなら、{_again(r)}")))
        if _s(r.get("copy_sha")) and _digest(p := copy_path(root, r.get("version"))) != _s(r["copy_sha"]):
            out.append(("PV2", f"{at}: 承認した第 {_s(r.get('version'))} 版の写し（{COPIES}/{p.name}）が"
                               f"{'承認の後に変わっている' if p.exists() else '無い'}。前の版は変えずに残す"))
    return out


def _check_origins(root: pathlib.Path, today: dt.date) -> list[tuple[str, str]]:
    """足した行の元と、記録の無いまま消えた行。承認を待つ案は、1 件でも欠ければ止める。承認の済んだ版と案の後に足した行は、終わっていない作業に響く分だけを知らせる（書き方の誤りは止める）。"""
    story, out = _story(root), []
    left = {x["uid"] for x in story.now["rows"].values() if _ended(x["steps"], today)[0] != ENDED}
    used = {k for m in left for k in story.chain(m)}   # 終わっていない作業に響く行
    for i, x in enumerate(story.layers):
        rid, done = _s(x["r"].get("id")), bool(_s(x["r"].get("based_on")))
        loose = {m: why for m, why in x["bad"].items() if why == NO_ORIGIN and (done or not rid)}
        wait = _s(story.layers[i - 1]["r"].get("id")) if not rid and not _s(story.layers[i - 1]["r"].get("based_on")) else ""
        next_ = _how(rid) if rid else (f"propose --id {wait} で写しを取り直す" if wait else "propose で新しい版の案を起こす") + "と、元を書く行ができる"
        at = f"見直し {rid}: " if rid else ""
        out += [("PV10", f"{at}{m}。{next_}") for m in _bad_text(root, x, {m: why for m, why in x["bad"].items() if m not in loose and not m.startswith("?")})]
        out += [("PV10.小", f"{at}{m}。終わるまで、前のフェーズの完了の条件が「未確認」になる。{next_}") for m in _bad_text(root, x, {m: why for m, why in loose.items() if m in used and not m.startswith("?")})]
        out += [("PV12", f"{at}{m}") for m in _gone_text(root, x)] if rid else []
        out += [("PV13" if rid else "PV13.小", f"{at}{m}" + ("" if rid else f"（{next_}）")) for m in _sent_text(root, i)] if rid or not any(q.startswith("?") for q in x["order"]) else []
        seen = [_who(root, _s(r.get("uid"))) for r in _rows(x["r"], "added") if _said_origin(r) == [NEW] and _s(r.get("uid")) in left and _looks_left(story.layers[i - 1], x, x["rows"].get(_s(r.get("uid"))))] if i else []
        out += [("PV10.小", f"{at}「{NEW}」とした {len(seen)} 件は、前の作業の残りに見える名前である。元を書き忘れていないか（{_some(seen)}）")] if seen else []
    return out


def _fallen(root: pathlib.Path, plan: dict) -> tuple[list[str], set[tuple[str, int]]]:
    """承認した計画があるのに印が無く、黙って振らずに聞く行: (聞く文, {(種類, 何行目か)})。全部の行で落ちた印と、フェーズの空の印（新しいフェーズか、落ちた印かは、道具には決められない）。"""
    if not _bases(root):
        return [], set()
    bare, ask, out = U.bare(plan), [], set()
    for kind, what in (("w", "作業の行"), ("p", "大日程のフェーズ"), ("m", "区切り")):
        empty = [x for x in bare if x[0] == kind and not _s(x[2].get("uid"))]
        if empty and len(empty) == sum(isinstance(x, dict) for x in U.rows_of(plan, kind)) and (kind != "m" or any(_s(m.get("uid")) for m in baseline(root).get("milestones") or [])):
            ask.append(f"{what}の uid が全部無い。{U.PLAN} を履歴から戻す（新しく振ると、承認した計画の{what}と別の物になる）")
        elif kind == "p":
            old = {_s(p.get("uid")): _s(p.get("name")) for r in _bases(root) for p in _rows(copy_of(root, r["version"]), "phases")}
            used = {_s(p.get("uid")) for p in U.rows_of(plan, kind) if isinstance(p, dict)}
            for x in empty:
                near = [q for q, n in old.items() if q not in used and n == _s(x[2].get("name"))]
                ask.append(f"{U.label(*x)}に uid が無い。" + (f"前の版に同じ名前のフェーズがある（uid {'・'.join(near)}）。同じフェーズなら、その uid を書く。" if near else "前の版からあるフェーズなら、履歴から uid を戻す。")
                           + f"足したフェーズなら、uid に「{U.NEW_PHASE}」と書く（次の propose が新しい印に置き換える）")
        else:
            continue
        out |= {x[:2] for x in empty}
    return ask, out


def _check_uids(root: pathlib.Path) -> list[tuple[str, str]]:
    """変わらない印: 無い・重なる物は止める。前の版で別の物に使っていた印と、名前が同じで印の違うフェーズは、知らせるだけ（名前を見るので、判定に使わない）。"""
    plan = _source(root, "plan.yaml")
    ask, fell = _fallen(root, plan)
    out = [("PV11", m) for m in ask] + [("PV11", f"{U.label(*x)}に uid が無い。plan_review.py {'propose か ' if _bases(root) else ''}init を打つと振る") for x in U.bare(plan) if x[:2] not in fell]
    out += [("PV11", f"{m}。写して足した方の行から uid を消し、plan_review.py init を打つと、新しい印を振る") for m in U.doubles(plan)]
    out += [("PV14", m) for m in phase_errors(plan)]
    story = _story(root)
    for a, b in zip(story.layers, story.layers[1:]) if story else []:
        both = [(m, r, b["rows"][m]) for m, r in a["rows"].items() if m in b["rows"]]
        used = [_who(root, m) for m, r, x in both if r["pid"] != x["pid"] and r["names"][2] != x["names"][2] and r["names"][3] != x["names"][3]]
        out += [("PV11.小", f"同じ印の作業 {len(used)} 件が、前の版ではフェーズも名前も成果物も違う（{_some(used)}）。別の作業に書き換えたのなら、行の uid を消して propose で新しい印を振り、前の作業は drop で外すか、元に書く")] if used else []
        swapped = [n for q, n in b["names"].items() if q not in a["names"] and n in a["names"].values() and not [1 for k, v in b["names"].items() if v == n and k in a["names"]]]
        out += [("PV11.小", f"大日程のフェーズ（{_some(swapped)}）が、前の版と同じ名前で、違う印になっている。同じフェーズなら、前の版の写しにある uid に戻す")] if swapped else []
    return list(dict.fromkeys(out))


def _same_name(a: dict, b: dict) -> bool:
    """成果物の名前か、範囲と作業の名前が同じか。候補と知らせだけに使う（判定には使わない）。"""
    return bool(a["names"][3]) and a["names"][3] == b["names"][3] or bool(a["names"][2]) and a["names"][1:3] == b["names"][1:3]


def _looks_left(a: dict, b: dict, x: dict | None) -> bool:
    """「新しい作業」と書いた物の名前が、前の作業の残りに見えるか: 残り・続きなどの字があるか、前のフェーズに同じ名前の作業がある。知らせるだけで、判定には使わない。"""
    if not x or any(HINT.search(n) for n in x["names"][1:]):
        return bool(x)
    ahead = set(b["order"][:b["order"].index(x["pid"])]) if x["pid"] in b["order"] else set(b["order"])
    return any(r["pid"] in ahead and _same_name(r, x) for r in a["rows"].values())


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


def _points_at(root: pathlib.Path, r: dict) -> set[str]:
    """見直しの記録が指すフェーズ（ref_uids）と、それを行き先でたどった今のフェーズの uid。前からあるフェーズや、ほかのフェーズも入った所へ束ねた物は、そのフェーズが終わったとは言えないので入れない。"""
    story, out, todo = _story(root), set(), _said(r, "ref_uids")
    while todo:
        if (q := todo.pop()) in out:
            continue
        out.add(q)
        at = max((i for i, x in enumerate(story.layers) if q in x["order"]), default=-1) + 1 if story else 0
        if 0 < at < len(story.layers if story else []):
            a, b = story.layers[at - 1]["order"], story.layers[at]["order"]
            others = set().union(*(story.goes(p, at)[0] for p in a if p != q and p not in b))
            todo += story.goes(q, at)[0] - set(a) - others
    return out


def closing(root: pathlib.Path, phase: dict) -> dict:
    """そのフェーズの終わりに計画を見直した、いちばん新しい記録。フェーズの uid で当てる（uid を書いていない前の記録は、番号で当てる）。無ければ空。"""
    pid, no = _pid(root, phase), _s(phase.get("id"))
    return next((r for r in reversed(live(root)) if r.get("trigger") == TRIGGERS[0] and (pid in _points_at(root, r) if _said(r, "ref_uids") else no in _said(r, "refs"))), {})


def _check_triggers(root: pathlib.Path, base: dict) -> list[tuple[str, str]]:
    import change_record as REC
    out, rows = [], live(root)
    start = _date(_bases(root)[0].get("based_on"))
    ends = [r for r in rows if r.get("trigger") == TRIGGERS[0]]
    seen, old = set().union(*(_points_at(root, r) for r in ends)), {x for r in ends if not _said(r, "ref_uids") for x in _said(r, "refs")}
    story = _story(root)
    layers = story.layers if story else []
    known_as = {(no, x["names"].get(q)): q for x in layers for no, q in x["ids"].items()}   # 台帳の番号と名前 → uid（新しい版が勝つ）
    for p in _rows(_load(root / PHASES), "phases"):
        on, no, name = _date(p.get("approved_on")), _s(p.get("id")), _s(p.get("name"))
        if p.get("status") != "承認済" or no in old or on and start and on < start:
            continue
        could = {known_as[no, name]} if (no, name) in known_as else {x["ids"][no] for x in layers if no in x["ids"]}   # 名前がどの版とも違えば、番号で引く
        if len(could) > 1:
            out.append(("PV3", f"{no} {name} の名前が、計画のどの版のフェーズとも違い、番号も振り直してあるので、どのフェーズの承認かを決められない。{PHASES} の name を、計画の名前（{_some(sorted({x['names'].get(x['ids'][no], '') for x in layers if no in x['ids']}))}）に合わせる"))
        elif not could & seen:
            out.append(("PV3", f"{no} {name} を承認したのに、計画を見直した記録が無い。変えない場合も propose --keep で残す"))
    known = {_s(x) for r in rows for x in r.get("changes") or []}
    for cid, k in _changes(root).items():
        c = k.row or {}
        moved = [lab for k, lab in (("schedule_effect", "日程"), ("cost_effect", "費用")) if _s(CL._impact(c).get(k)) == "有"]
        going = k.decision == REC.APPROVED or REC.signed(c)
        if moved and going and k.decision != REC.REJECTED and not k.dropped and cid not in known:
            out.append(("PV4", f"{cid}: {'と'.join(moved)}が変わる変更なのに、計画を見直した記録が無い"))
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
    lost = _unfound(root)
    if w["unknown"] or lost:
        out.append(("PV7.小", f"{'見つからない作業か手順か区切りがあり、' if lost else ''}遅れを確かめられない（未確認）。{'。'.join([*w['unknown'], *([_some([f'「{r["name"]}」印 {r["mark"]}' for r in lost])] if lost else [])])}。"
                    + ("間違えて消したのなら戻し、承認した変更で減らしたのなら drop --work 印 で変更の番号を残し、ほかの行に引き継いだのなら propose で新しい版の案を起こして元に書く（全件は check --all に出る）" if lost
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
    moved = _apart(ref, now) + (["work"] if _work_moved(root, ref, now) else [])
    if not moved:
        return []
    what = "・".join(AGREED.get(k, "工数の合計") for k in moved)
    code = "PV7" if {"milestones", "cost", "gates", "work"} & set(moved) else "PV7.小"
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
    found += _check_uids(root) + ([("PV1", m) for m in _drops(root)[1]] if base else [])
    if base:
        found += _check_triggers(root, base) + crossed(root, today) + _check_drift(root, base)
    found += _check_origins(root, today) if _story(root) else []
    return [(CHECKS[code][0], code, msg) for code, msg in found]


# ---------------------------------------------------------------- 書く
def _dump(d: dict) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)


def _no(msg: str) -> int:
    print(msg)
    return 1


def _stamp(root: pathlib.Path) -> str:
    """plan.yaml の uid の無い行に振る。重なっている行か、振れない行か、振ってよいか分からない行（_fallen）があれば、何も書かずに言う。"""
    if ask := _fallen(root, _source(root, "plan.yaml"))[0]:
        return "。".join(ask)
    if bad := U.doubles(_source(root, "plan.yaml")):
        return f"{'。'.join(bad)}。写して足した方の行から uid を消して、もう一度打つ（新しい印を振る）"
    try:
        made = U.stamp(root)
    except ValueError as e:
        return str(e)
    if made:
        print(f"{U.PLAN} の、印の無い {len(made)} 行に uid を振った（版が変わっても同じ作業・同じフェーズと見分ける印。人は直さない）")
    return ""


def init(root: pathlib.Path) -> int:
    path = root / FILE
    if path.exists():
        if bad := _stamp(root):
            return _no(f"init: {bad}")
        print(f"init: {FILE} はもうある（変えない）")
        return 0
    meta = {"title": "計画の見直し", "renders_to": [{"doc": "DOC-P21", "part": "1"}, {"doc": "DOC-P21", "part": "2"}]}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(HEAD + _dump({"meta": meta, "thresholds": LINES, "reviews": []}), encoding="utf-8")
    if bad := _stamp(root):
        return _no(f"init: {FILE} を置いた。{bad}")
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


def _known(root: pathlib.Path) -> set[str]:
    """承認した版のどれかにあった行の uid。"""
    return {m for r in _bases(root) for m in copy_of(root, r["version"]).get("works") or {}}


def _ask_rows(root: pathlib.Path, rid: str) -> int:
    """見直し rid の版で無くなったフェーズと区切りの行き先と、無くなった手順の今の名前を書く行を置く。書いてある行は変えない。空の行は、今も要る物だけにする。返すのは、まだ空の行の数。"""
    (i, layer), story, doc, v = _layer_of(root, rid), _story(root), _load(root / FILE), baseline(root).get("version")
    if i < 1:
        return 0
    by: dict[str, list[str]] = {}
    for r, s, _ in story.faded():
        if story.why_faded(r["uid"], s["key"]) == NOT_SAID:   # 書いてあるが使えない物は、検査が直し方を言う
            by.setdefault(s["key"], []).append(r["uid"])
    want = {PHASES_TO: [{"version": v, "uid": q, "name": story.name(q), "to": "", "why": ""} for q, (_, why) in layer["sent"].items() if why == NOT_SAID],
            STONES_TO: [{"version": v, "uid": q, "name": story.layers[i - 1]["stones"][q]["name"], "to": "", "why": ""} for q, (_, why) in layer["stray"].items() if why == NOT_SAID],
            STEPS_TO: [{"version": v, "step": k, "works": sorted(m), "to": "", "change": ""} for k, m in by.items()]}
    text, n = (root / FILE).read_text(encoding="utf-8"), 0
    for key, ask in want.items():
        have = _rows(doc, key)
        kept = [r for r in have if _said(r, "to") or _s(r.get("version")) != _s(v)]
        n += len(ask)
        if [*kept, *ask] != have:
            text = put_rows(text, key, [*kept, *ask])
    if text != (root / FILE).read_text(encoding="utf-8"):
        _save(root, text)
    return n


def put_rows(text: str, key: str, rows: list[dict]) -> str:
    """記録の原本の、一番上の並び key を rows にする（無ければ終わりに足す）。ほかの所は変えない。"""
    lines_ = text.rstrip("\n").split("\n")
    at = next((i for i, ln in enumerate(lines_) if ln.startswith(f"{key}:")), len(lines_))
    end = next((i for i in range(at + 1, len(lines_)) if re.match(r"[^\s-]", lines_[i])), len(lines_))
    return "\n".join([*lines_[:at], *_dump({key: rows}).rstrip("\n").split("\n"), *lines_[end:]]) + "\n"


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
        if bad := _stamp(root) or "。".join(phase_errors(_source(root, "plan.yaml"))):
            return _no(f"propose: {bad}")
        if bad := _ahead(root, today):
            return _no(f"propose: {bad}")
        now = current(root, today)
        fields = {"raised_on": today.isoformat(), "seen": _counts(root), "work": now["work"], "added": _added(_known(root), _now(root), _rows(r, "added"))}   # 書いてある元は残す
        _write_copy(root, r["version"], now, today)
        text = set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), fields)
        _save(root, text)
        left = _ask_rows(root, _s(rid))
        _ask_notes(root, _s(rid))
        print(f"propose: 第 {r['version']} 版の案の写しを取り直した{_left_to(left)}")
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
    if bad := "" if keep else _stamp(root) or "。".join(phase_errors(_source(root, "plan.yaml"))) or _ahead(root, today):
        return _no(f"propose: {bad}")
    if keep and (what := _changed_things(root)):
        return _no(f"propose: 計画の{what}が、承認した計画から変わっているので、「変えない」とは残せない。--keep を外して新しい版の案を起こすか、計画を戻す")
    version = "" if keep else max([int(r["version"]) for r in rows if _s(r.get("version"))], default=0) + 1
    now = current(root, today)
    uids = {_s(p.get("id")): _s(p.get("uid")) for p in U.rows_of(_source(root, "plan.yaml"), "p") if isinstance(p, dict)} if trigger == TRIGGERS[0] else {}
    row = {"id": str(max([int(r["id"]) for r in rows if _s(r.get("id")).isdigit()], default=0) + 1), "version": version, "trigger": trigger,
           "refs": list(refs), "ref_uids": got if all(got := [uids.get(_s(x), "") for x in refs]) else [], "changes": list(changes), "raised_on": today.isoformat(), "reason": reason, "result": KEEP if keep else CHANGE,
           "asks": [], "notes": [], "added": [], "alternatives": [], "meeting": "",
           **{f"approved_{side}_{k}": "" for side, _ in CL.APPROVALS for k in ("by", "on")},
           "contract_change": "", "contract_signed_on": "", "based_on": "", "copy_sha": "", "added_sha": "", "withdrawn_by": "", "withdrawn_on": "", "withdrawn_reason": "", "crossed": _crossing(root, today) if trigger == "遅れ" else [],
           "seen": _counts(root), "work": now["work"]}
    old = {}
    if not keep and not first:
        old = rows[-1] if withdrawn(rows[-1]) else {}   # 取り下げて出し直すときは、人が書いた文を引き継ぐ（承認と契約の要否は引き継がない）
        row |= {k: old[k] for k in ("asks", "alternatives", "meeting") if old.get(k)}
        row["added"] = _added(_known(root), _now(root), _rows(old, "added"))
    text = (root / FILE).read_text(encoding="utf-8")
    text = append_rows(text, "reviews", [row]) if rows else _put_reviews(text, [row])
    if not keep:
        _write_copy(root, version, now, today)
    _save(root, text)
    left = 0 if keep or first else _ask_rows(root, row["id"])
    if not keep and not first:
        _ask_notes(root, row["id"], _rows(old, "notes"))
    print(f"propose: 見直し {row['id']} を起こした（{'計画は変えない' if keep else f'第 {version} 版の案。{COPIES}/v{version}.yaml に写しを取った'}）。"
          + ("契約の変更の要否（contract_change: 要・不要）だけを書いてから、承認を受ける" if first else "差の理由・ほかの案・契約の変更の要否を書いてから、承認を受ける")
          + (f"。足した作業 {len(row['added'])} 件の元（added の from）も書く" if row["added"] else "") + _left_to(left))
    return 0


def _ahead(root: pathlib.Path, today: dt.date) -> str:
    """写しを取る日より先の日を実績に書いた区切りがあれば、直し方を言う文。始めの計画には、比べて弱くなる物が無いので見ない（先の日の実績は、写しに終わりとして残さない）。"""
    if not _bases(root):
        return ""
    bad = [f"「{_s(m.get('name'))}」（{d.isoformat()}）" for m in _rows(_source(root, "plan.yaml"), "milestones") if (d := _date(m.get("actual"))) and d > today]
    return f"区切り{'・'.join(bad)}の実績（actual）が、写しを取る日 {today.isoformat()} より先になっている。実績は済んだ日だけを書く（予定は date に書く）" if bad else ""


def _ask_notes(root: pathlib.Path, rid: str, past: list[dict] = ()) -> None:
    """差の理由を書く行（notes）を、物ごとの印を付けて置く。書いてある行は変えない。空の行は、今も要る物だけにする。past は、取り下げた案で人が書いた行。"""
    have = _rows(review(root, rid), "notes")
    kept, rows = [n for n in have if _s(n.get("why"))], _asking(root, rid)
    once = {(p, k) for p, k, *_ in rows if sum(x[:2] == (p, k) for x in rows) == 1}
    was = {(n.get("part"), _s(n.get("mark")) or _s(n.get("item"))): _s(n.get("why")) for n in past}
    new = [{"part": p, "item": k, "mark": m, "why": was.get((p, m)) or ((p, k) in once and was.get((p, k))) or ""} for p, k, m, _, why in rows if not why]
    if [*kept, *new] != have:
        _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"notes": [*kept, *new]}))


def _changed_things(root: pathlib.Path) -> str:
    """直近に承認した計画から、行・フェーズ・区切り・手順が無くなったか、手順の名前が変わっていれば、その種類。"""
    story, base = _story(root), baseline(root)
    if not story:
        return ""
    i = next(n for n, x in enumerate(story.layers) if _s(x["r"].get("version")) == _s(base["version"]))
    a, b = story.layers[i], story.now
    return "・".join(what for what, hit in (("作業の行", set(a["rows"]) - set(b["rows"])), ("フェーズ", set(a["order"]) - set(b["order"])), ("区切り", set(a["stones"]) - set(b["stones"])),
                                          ("手順", any(x["key"] not in {y["key"] for y in b["rows"][m]["steps"]} for m, r in a["rows"].items() if m in b["rows"] and not _one(r) and not _one(b["rows"][m]) for x in r["steps"]))) if hit)


def _left_to(n: int) -> str:
    return f"。無くなったフェーズと区切りの行き先と、無くなった手順の今の名前（{PHASES_TO}・{STONES_TO}・{STEPS_TO} の to。空の行 {n} 件）も書く" if n else ""


def _unlike(root: pathlib.Path, kept: dict) -> list[str]:
    """写しと今の計画で、片方にしか無い作業の行とフェーズの数を言う文。"""
    plan, out = _source(root, "plan.yaml"), []
    for what, a, b in (("作業の行", set(kept.get("works") or {}), {x["uid"] for x in _now(root)}),
                       ("フェーズ", {_s(p.get("uid")) for p in _rows(kept, "phases")}, {p["uid"] for p in _phase_rows(plan)})):
        out += [f"{what} {len(x)} 件が{said}" for x, said in ((b - a, "写しに無い"), (a - b, "今の計画に無い")) if x]
    return out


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
        if bad := number_errors(_phase_rows(_source(root, "plan.yaml"))) or number_errors(_rows(kept, "phases")):
            return _no(f"approve: {'。'.join(bad)}。直してから propose --id {rid} で写しを取り直す")
        if _apart(kept, now) or _weaker(kept, now):
            return _no(f"approve: 案を出した後に計画が変わっている。{_again(r)}")
        if unlike := _unlike(root, kept):
            return _no(f"approve: 案の写しと今の計画で、{'・'.join(unlike)}。{_again(r)}")
        if _s(r.get("copy_sha")) and _digest(copy_path(root, r["version"])) != _s(r["copy_sha"]):
            return _no(f"approve: もう片方の承認の後に、写し（{COPIES}/v{r['version']}.yaml）が書き換わっている。履歴から戻すか、{_again(r)}")
        if _signed_by(r) and _seal_of(root, r) != _s(r.get("added_sha")):
            return _no(f"approve: もう片方の承認の後に、足した作業の元（見直し {rid} の added）か、無くなったフェーズ・区切り・手順の行き先（{PHASES_TO}・{STONES_TO}・{STEPS_TO}）が書き換わっている。履歴から戻すか、{_again(r)}")
        if bad := unsourced(root, rid):   # どのフェーズの残りかが分からないまま、承認させない
            return _no(f"approve: {'。'.join(bad)}")
        if lack := unexplained(root, rid)[0] if not _is_first(root, r) else []:   # 無くなった・弱くなった物を、知らないまま承認させない
            twin = "。同じ名前の物が 2 つあるので、mark（印）も書く" if any("（mark: " in x for _, x in lack) else ""
            return _no(f"approve: 承認した計画からの動き（{'・'.join(f'{p}の「{x}」' for p, x in lack)}）の理由が無い。見直し {rid} の notes に、part: 節・item: 「」の中の名前・why: 理由を書いてから承認を受ける{twin}")
        if missed := [] if _is_first(root, r) else unsorted(root, rid):
            return _no(f"approve: 前の版との違い（{_some(missed)}）が、差のどこにも出ていない。双方が知らないまま承認させないために止める。差を作る道具（tools/plan_review.py）の直しが要る")
        old = _before(root, r)
        if old and _date(on) < max(d for s_, _ in CL.APPROVALS if (d := _date(old.get(f"approved_{s_}_on")))):
            return _no(f"approve: 承認の日 {on} が、前の第 {old['version']} 版の承認より前になっている")
    fields = {f"approved_{SIDES[side]}_by": by, f"approved_{SIDES[side]}_on": _date(on).isoformat()}
    if r.get("result") == CHANGE:   # 始めの承認で写しと足した作業の元の指紋を取り、後の承認まで中身が同じことを確かめる
        fields |= {"copy_sha": _digest(copy_path(root, r["version"])), "added_sha": _seal_of(root, r)}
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
    if key in doc and not _rows(doc, key):   # 空の欄（dropped: []）は、行のある形に置き換える
        text = re.sub(rf"(?m)^{key}:.*\n?", "", text)
    _save(root, append_rows(text, key, rows) if _rows(doc, key) else text.rstrip("\n") + "\n" + _dump({key: rows}))


def _unfound(root: pathlib.Path) -> list[dict]:
    """前の版にあって、今の計画に見つからない物: [{mark, what, phase, pid, name, end}]。行ごと消えた作業・行から消えた手順・区切り。外した物と、ほかの行が引き継いだ物は入れない。"""
    story, out = _story(root), []
    for m in sorted(story.lost):
        r = next(x["rows"][m] for x in reversed(story.layers) if m in x["rows"])
        out.append({"mark": m, "what": WORK, "phase": r["phase"], "pid": r["pid"], "name": _label(r["names"]), "end": _last(r["steps"])})
    out += [{"mark": f"{r['uid']}#{s['key']}", "what": "手順", "phase": r["phase"], "pid": r["pid"], "name": _label(r["names"], s["step"]), "end": s["end"]} for r, s, _ in story.faded()]
    return out + [{"mark": r["mark"], "what": STONE, "phase": "", "pid": "", "name": r["name"], "end": r["end"]} for r in judge(root, dt.date.today()) if r["what"] == STONE and r["approved"] and r["why"] == LOST]


def drop(root: pathlib.Path, works: list[str], by: str, on: str, change: str = "", phase: str = "") -> int:
    """承認した変更で減らした作業か手順か区切りを、遅れの数え方から外す記録。変更管理台帳で承認した番号が要る。今の計画に無い物だけを外せる。phase は、そのフェーズの見つからない作業と手順を全部。"""
    if not baseline(root):
        return _no("drop: 承認した計画が無い")
    have = {r["mark"]: r for r in _unfound(root)}
    works = [*works, *(m for m, r in have.items() if phase and phase in (r["phase"], r["pid"]) and m not in works)]
    if not works or (bad := [x for x in works if x not in have]):
        return _no(f"drop: 今の計画に見つからない作業の印（--work か --phase）が要る。印は check --all に出る{f'（{chr(12539).join(bad)} は無い）' if works else ''}")
    row = {"version": baseline(root)["version"], "works": works, "by": by, "on": on, "change": change}
    if why := _drop_error(_changes(root), row):
        return _no(f"drop: {why}")
    row["on"] = _date(on).isoformat()
    _add_row(root, "dropped", [row])
    print(f"drop: {len(works)} 件を、{change} で減らした物として外した。件数と番号はフェーズ完了の報告に出る")
    return 0


def origin(root: pathlib.Path, rid: str, phase: str = "", full: bool = False, works=()) -> int:
    """見直し rid の版で足した作業の、元を書く行（added）を置く。書いてある行は変えない。足した行ごとに、名前が同じ前の行を候補として並べ、元に書ける前の版の印も出す。元そのものは埋めない。
    works は、足した行のほかに元を書く行の uid（始めの計画に入っていた残りなど。任意）。承認の記録がある版の added は変えない。"""
    i, b = _layer_of(root, rid)
    if i < 0:
        return _no(f"origin: 見直し {rid} は、元を書ける見直しでない（変えない見直し・取り下げた案か、版の写しが無い）")
    story, have = _story(root), {_s(r.get("uid")): r for r in _rows(b["r"], "added")}
    past = [r for x in story.layers[:i][::-1] for r in x["rows"].values()]
    past = list({r["uid"]: r for r in reversed(past)}.values())
    if bad := [m for m in works if m not in b["rows"]]:
        return _no(f"origin: この版の作業に無い印がある（{'・'.join(bad)}）。印は plan.yaml の行の uid である")
    new = [x for m, x in b["rows"].items() if m not in have and (i and m not in {r["uid"] for r in past} or m in works)]
    if new and _signed_by(b["r"]):
        return _no(f"origin: 見直し {rid} にはもう承認の記録があるので、足した作業の元は変えない。次の新しい版の案を起こし、その見直しに書く（origin 番号 --work 印）")
    if new:
        rows = [*_rows(b["r"], "added"), *({"uid": x["uid"], "name": _label(x["names"]), "phase": x["phase"], "from": ""} for x in new)]
        _save(root, set_fields((root / FILE).read_text(encoding="utf-8"), "reviews", _s(rid), {"added": rows}))
        story, (i, b) = _story(root), _layer_of(root, rid)
    added = [(b["rows"][_s(r.get("uid"))], r) for r in _rows(b["r"], "added") if _s(r.get("uid")) in b["rows"]]
    print(f"origin: 見直し {rid} に、元を書く行は {len(added)} 件ある（うち今置いた物 {len(new)} 件）。元がまだ無いか使えない物は {len(b['bad'])} 件")
    print(f"  {_how(_s(rid))}")
    for x, r in added:
        near = sorted((y for y in past if y["uid"] != x["uid"] and _same_name(y, x)), key=lambda y: y["names"][3] != x["names"][3])   # 成果物が同じ物を先に
        print(f"  印 {x['uid']}: {x['phase']}・{_label(x['names'])}・今の元: {'・'.join(_said_origin(r)) or 'まだ無い'}")
        print("    候補（名前が同じ前の作業。違うこともあるので、確かめて書く）: " + (_some([f"{y['uid']} {y['phase']}・{_label(y['names'])}" for y in near]) or "無い"))
    was = [y for y in past if not phase or phase in (y["phase"], y["pid"])]
    if was:
        print(f"前の版までの作業の印{f'（{phase}）' if phase else ''}:")
    for y in was if full or phase else was[:SHOWN]:
        print(f"  印 {y['uid']}: {y['phase']}・{_label(y['names'])}・{_last(y['steps']) or '日は未定'}")
    if len(was) > SHOWN and not full and not phase:
        print(f"  ほか {len(was) - SHOWN} 件（--phase 名前 でフェーズを絞るか、--all で全件を出す）")
    print("大日程のフェーズの番号（この版の番号。前の版から振り直していれば、前の番号とは違う）: " + ("・".join(f"{k} {b['names'].get(q, '')}" for k, q in b["ids"].items()) or "無い"))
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
SHEETS = {"範囲": "対象", "日程": "区切り", "費用": "工程", "体制": "チーム", "リスク": "起きうること", "成果物の一覧": "成果物", OTHER: "どこの"}   # 節 → 2 列目の見出し。「ほかの動き」は、あるときだけ出す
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
        if part == OTHER and not rows:
            continue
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
        keep, first = r.get("result") == KEEP, _is_first(root, r)
        moved = f"{_s(r.get('withdrawn_on'))} に取り下げた（{_s(r.get('withdrawn_reason'))}）" if withdrawn(r) else f"{KEEP}（{_s(r.get('reason'))}）" if keep else "始めの計画" if first else "・".join(changed_parts(root, _s(r.get("id")))) or SAME
        listed.append(["—" if keep else f"第 {r.get('version')} 版", FIRST if first else _cause(root, r), moved,
                       _s(r.get("approved_vendor_on")), _s(r.get("approved_client_on")), state(r)])
    bk.table(parts["1"]["name"], parts["1"]["lead"], LIST_COLS, listed)
    out = []
    for r in rows:
        if r.get("result") == KEEP or _is_first(root, r) or not _s(r.get("version")) or withdrawn(r):   # 取り下げた案の写しは原本に残る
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
    if baseline(root) and any(got := outside(root, today)):
        print(f"計画に無い作業: {got[0]} 件（うち終わった物 {got[1]} 件）。進み具合の比には入れていない")
        print(f"承認した計画にあって、今の計画に見つからない作業: {got[2]} 件。終わったかは未確認で、進み具合の比には入れていない")
    if loose := [r["phase"] for r in _now(root) if r["pid"].startswith("/")]:
        print(f"大日程のフェーズに入らない作業が {len(loose)} 件ある（{'・'.join(f'{k} {n} 件' for k, n in _tally(loose).items())}）。どのフェーズの完了の条件にも出ない")
    if rows := _unfound(root) if _story(root) else []:
        for r in rows if full else rows[:SHOWN]:
            print(f"  印 {r['mark']}: {r['phase'] or STONE}・{r['name']}・{r['end'] or '日は未定'} に終わる予定だった{r['what']}")
        if len(rows) > SHOWN and not full:
            print(f"  ほか {len(rows) - SHOWN} 件（全件は check --all で出す）")
        print("  承認した変更で減らした物は、drop --work 印（フェーズの全部は --phase 名前）--change 変更の番号 --by 人か会議体 --on YYYY-MM-DD で外す")
    for lab, first in (("直近に承認した計画から", False), ("始めの計画から", True)):
        lag = [f"{k} {n} 営業日" for part in late(root, today, first).values() for k, n in part.items()]
        print(f"{lab}の遅れ: {'・'.join(lag) or '無い'}")
    print(f"check: 見直し {len(reviews(root))} 件。エラー {sum(x[0] == 'error' for x in res)}・警告 {sum(x[0] == 'warn' for x in res)}")
    return 1 if any(x[0] == "error" for x in res) else 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "check", "propose", "approve", "sign", "withdraw", "drop", "origin"])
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
    ap.add_argument("--work", action="append", default=[], help="作業の印（drop: 今の計画に無い作業か区切り。手順は「印#手順の名前」。origin: 足した行のほかに元を書く行）")
    ap.add_argument("--phase", default="", help="フェーズの名前（drop: 今の計画に見つからない作業をまとめて外す。origin: 印を出す前の作業を絞る）")
    ap.add_argument("--all", action="store_true", help="check・origin: 印を全件出す")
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
        return _show(root, today, a.all)
    if a.cmd == "propose":
        return propose(root, a.trigger, a.ref, a.change, a.reason, a.keep, today, a.id)
    if not (root / FILE).exists():
        return _no(f"{a.cmd}: 記録の原本 {FILE} が無い")
    if a.cmd == "drop":
        return drop(root, a.work, a.by, a.on, (a.change or [""])[0], a.phase)
    if a.cmd == "origin":
        return origin(root, a.review, a.phase, a.all, a.work)
    if a.cmd == "withdraw":
        return withdraw(root, a.review, a.by, a.on, a.reason)
    return approve(root, a.review, a.side, a.by, a.on) if a.cmd == "approve" else sign(root, a.review, a.on)


if __name__ == "__main__":
    sys.exit(main())
