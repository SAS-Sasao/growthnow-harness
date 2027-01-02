#!/usr/bin/env python3
"""phase_close — フェーズ完了の確認と、フェーズ完了台帳（DOC-P16。原本は docs/00-project/phases.yaml）。

  python tools/phase_close.py init                      # 大日程（plan.yaml の master_schedule）のフェーズを台帳に足す（ある行は変えない）
  python tools/phase_close.py check PH-2 [--pr N]       # 完了の条件と、未回答の問合せ・残る課題の数を表で出す（書かない）
  python tools/phase_close.py check PH-2 --apply        # 結果を台帳に書く（条件がすべて満たされれば状態は承認待ち）
  python tools/phase_close.py approve PH-2 --by 会議体 [--on YYYY-MM-DD]   # 人の承認を記録する（承認で基準を取る）

  python tools/phase_close.py report PH-2                # 発注元に見せる完了の報告を、台帳の reports に書く（tools/phase_report.py。Excel に 1 枚足される）
  python tools/phase_close.py lessons PH-2              # このフェーズで終えたレビューの指摘のうち、学ぶ仕組み（Skill feedback-intake）に渡していない物を出す

承認するのは人である。approve は人が承認した後に、その記録として打つ（AI の判断で打たない）。
approve は条件をその時点の原本で確かめ直す。基準の commit は main にあるもの（成果物の PR をマージし、main を取り込んでから打つ）。
条件を満たさないまま承認した場合は --reason に理由を書く（台帳に残る）。
確かめる条件（どれも原本を読むだけで、直さない）:
  ゲートの記録  大日程のフェーズゲート（req/vN・spec/vN など）が docs/00-project/gate-log.yaml にある
  PR            --pr N か台帳の pr の PR がマージされている（gh api。gh が使えなければ未確認）
  問合せ        このフェーズまでに答えが要る、答えがまだの問合せが 0 件（回答の要る時期 needed_by が先。無ければ段が要件・見積もりは
                要件定義、ほかは設計。フェーズは、ゲートの種類、無ければ大日程の並びで 提案・要件定義・設計 に当てる）
  課題          残る課題（課題管理簿の kind: 課題で、完了・取り下げでない）のすべてに担当と期限がある
  WBS           このフェーズの WBS の作業がすべて完了
  取り決め      要件定義のフェーズだけ: PJ 開始前の取り決め（docs/00-project/kickoff.yaml）の指摘（spec_check の PK1〜PK6・PK8）が 0 件で、未合意の単位が無い
次の 3 つは、計画の見直しを始めた案件（docs/00-project/plan-reviews.yaml がある案件）だけ:
  成果物        このフェーズの成果物のレビュー指摘表が、完了の条件を満たす（指摘の残り・判定）
  予定と実績    承認した計画の作業と区切りの 1 件ずつに終わった日の記録があり、遅れが見直しの線を越えていない（tools/plan_review.py）。確かめられない物が 1 件でもあれば未確認
  計画の見直し  このフェーズの終わりに計画を見直した記録がある。変えない場合は PM が確かめてある
台帳の行にはせず、締めるときに毎回見る物:
  テストの結果  テストの段を持つフェーズだけ: テスト結果報告書（tools/stage_report.py）の判定が合格か条件付き合格で、誤りが 0 件。
                件数の出どころを段ごとに言う（単体と結合は実行の記録から数えた物だけ。総合・受入は、数えた場所・日・人のそろった手書きも認める）
  変更の反映    承認した変更があるときだけ: すべて原本に反映されている
check を書かない条件の行は人が確かめる（結果は手で書く）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gh_rest as GR  # noqa: E402
import inquiries as INQ  # noqa: E402
import lead_authority as LA  # noqa: E402
import naming  # noqa: E402
import source_yaml as yaml  # noqa: E402
import spec_check  # noqa: E402
from intake import append_rows, set_fields  # noqa: E402

FILE = "docs/00-project/phases.yaml"
PLAN = "docs/01-requirements/04-plan/plan.yaml"
RISKS = "docs/01-requirements/04-plan/risks.yaml"
INQUIRIES = "docs/01-requirements/shared/inquiries.yaml"
GATE_LOG = "docs/00-project/gate-log.yaml"
STATES = ["未着手", "実施中", "承認待ち", "承認済"]
RESULTS = ["満たす", "満たさない", "未確認", "対象外"]
MET, UNMET, UNKNOWN = RESULTS[0], RESULTS[1], RESULTS[2]
LISTS = {"phase_state": {"label": "フェーズの状態", "values": STATES}, "condition_result": {"label": "条件の結果", "values": RESULTS}}
CONDITIONS = {   # 大日程のフェーズごとに init が足す条件（check → 文）
    "ゲートの記録": "フェーズゲートを通した記録がある",
    "PR": "フェーズの成果物の変更の確認依頼が取り込まれている",
    "問合せ": "このフェーズに関わる未回答の問合せが無い",
    "課題": "残る課題のすべてに担当と期限がある",
    "WBS": "このフェーズの WBS の作業がすべて完了している",
    "取り決め": "PJ 開始前の取り決めに指摘が無く（検査の PK1〜PK6・PK8 が 0 件）、未合意の単位が無い",   # 要件定義のフェーズだけ（tools/kickoff.py）
    "成果物": "このフェーズの成果物のレビューが完了している",
    "予定と実績": "承認した計画からの遅れが、見直しの線を越えていない",
    "計画の見直し": "次のフェーズの前に計画を見直した記録がある（変えない場合も残す）",
}
PULLED = "PR"   # 成果物の変更が取り込まれているかの条件（check の値）
REQ_ONLY = {"取り決め"}
REVIEW_ONLY = ("成果物", "予定と実績", "計画の見直し")   # 計画の見直しを始めた案件だけに足す条件（tools/plan_review.py）
GATE_CODES = {"PK1", "PK2", "PK3", "PK4", "PK5", "PK6", "PK8"}   # フェーズ完了の「取り決め」が見る指摘（PK4 の語だけ・値だけの警告 PK4.語・PK4.値と、PK7 の名前の無い人は見ない）   # 大日程の並びで要件定義に当たるフェーズにだけ足す条件
HEAD = """# フェーズ完了台帳の原本（DOC-P16）。tools/phase_close.py が作り、数と結果を書き込む。承認は人が行い、approve で記録する。
# 承認する会議体（approver）・報告（report）と、check を書かない条件の行は人が書く。
"""


# ---------------------------------------------------------------- 読む
def _load(root: pathlib.Path, rel: str) -> dict:
    p = root / rel
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    return d if isinstance(d, dict) else {}


def _s(v) -> str:
    return str(v if v is not None else "").strip()


def master_phases(plan: dict) -> list[dict]:
    ms = plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else {}
    return [p for p in ms.get("phases") or [] if isinstance(p, dict) and p.get("id") and p.get("name")]


def _numbers(phase: dict) -> list[str]:
    w = phase.get("wbs")
    return [_s(x) for x in (w if isinstance(w, list) else [w]) if _s(x)]


def wbs_leaves(plan: dict, numbers: list[str]) -> list[dict]:
    """大日程のフェーズの WBS 番号（L1）に当たる L6 の作業の行。詳細な WBS が無ければ空。"""
    import wbs_sheet
    m = wbs_sheet.model(plan)
    return [r for sh in m["sheets"] if sh["phase"] in numbers for r in sh["rows"] if r.get("level") == wbs_sheet.LEAF]


def phase_level(plan: dict, phase: dict) -> int:
    """フェーズが、回答の要る時期（提案・要件定義・設計）のどこに当たるか（0〜2）。フェーズゲートがあれば種類で、
    無ければ大日程の並びで決める（要件のゲートより前は提案、要件と設計のゲートの間は要件定義、後は設計）。"""
    kind = lambda p: {"req": 1, "spec": 2}.get(_s(p.get("gate")).split("/")[0])
    if kind(phase) is not None:
        return kind(phase)
    rows = master_phases(plan)
    at = next((i for i, p in enumerate(rows) if _s(p["id"]) == _s(phase.get("id"))), len(rows))
    later = [kind(p) for p in rows[at + 1:] if kind(p) is not None]
    if later:
        return later[0] - 1
    if any(kind(p) is not None for p in rows[:at]):
        return 2
    return next((i for i, w in enumerate(("提案", "要件")) if w in _s(phase.get("name"))), 2)   # ゲートが 1 つも無い大日程は名前で


def needed_level(row: dict) -> int:
    """問合せの答えがいつまでに要るか（0〜2）。回答の要る時期 needed_by が先で、書いていなければ段から。"""
    if row.get("needed_by") in INQ.NEEDED_BY:
        return INQ.NEEDED_BY.index(row["needed_by"])
    return 1 if row.get("stage") in ("要件", "見積もり") else 2


def open_inquiries(root: pathlib.Path, plan: dict, phase: dict) -> list[str]:
    """このフェーズまでに答えが要る、答えがまだの問合せ。"""
    level = phase_level(plan, phase)
    return [str(r["id"]) for r in spec_check.items_of(_load(root, INQUIRIES)) if isinstance(r, dict) and r.get("id")
            and naming.sumi(r.get("status")) not in spec_check.DONE_INQ and r.get("status") != "削除" and needed_level(r) <= level]


def held_inquiries(root: pathlib.Path, plan: dict, phase: dict) -> list[dict]:
    """このフェーズまでに答えが要る問合せのうち、開発側が仮に値を置き、発注元の回答を待っている物（仮置き。開発側の中で答える物は除く）。"""
    level = phase_level(plan, phase)
    return [r for r in spec_check.items_of(_load(root, INQUIRIES)) if isinstance(r, dict) and r.get("id")
            and _s(r.get("status")) == "仮置き" and not INQ.is_internal(r) and needed_level(r) <= level]


def open_issues(root: pathlib.Path) -> list[dict]:
    return [r for r in spec_check.items_of(_load(root, RISKS))
            if isinstance(r, dict) and r.get("kind") == "課題" and r.get("status") not in ("完了", "取り下げ", "削除")]


def pr_result(root: pathlib.Path, number: int) -> tuple[str, str]:
    """PR の状態。gh が無い・読めないときは未確認。"""
    try:
        d = GR.pr_view(root, number)          # REST（クラウドのセッションでは GraphQL が使えない。backlog 353）
    except GR.GhError:
        d = None
    if not d:
        return UNKNOWN, f"変更の確認依頼 No.{number} を読めなかった（gh）"
    state = d.get("state")
    note = "取り込まれている" if state == "MERGED" else "閉じられている" if state == "CLOSED" else "取り込まれていない"
    return (MET if state == "MERGED" else UNMET), f"変更の確認依頼 No.{number} は{note}"


def phase_docs(root: pathlib.Path, phase: dict) -> list[dict]:
    """このフェーズで作り、レビュー指摘表で確かめる成果物（目録の phase。無ければ stage）。"""
    import review_sheet
    import tailor
    name = _s(phase.get("name"))
    cat = tailor.annotate(root, _load(root, "docs/documents.yaml"))
    words = [w for w in re.split(r"[・／/、,と]", name) if len(w) >= 2]   # 「設計・実装」のように束ねた名前は、分けた語が成果物の工程（基本設計）に入るかで見る
    mine = lambda d: (p := _s(d.get("phase") or d.get("stage"))) in name or _s(d.get("stage")) == name or any(w in p for w in words)   # noqa: E731
    return [d for d in review_sheet.targets(cat) if name and _s(d.get("phase") or d.get("stage")) and mine(d)]


def _reviews(root: pathlib.Path, phase: dict, today: dt.date | None = None) -> tuple[list[dict], dict]:
    import deliverable_paths as DP
    import review_summary
    docs = phase_docs(root, phase)
    return docs, review_summary.collect(root / DP.OUT, docs, root, today)


def schedule(root: pathlib.Path, plan: dict, phase: dict) -> list[dict]:
    """このフェーズの中の区切り（里程標）。予定は承認した計画（無ければ今の計画）、実績は里程標の actual か、フェーズゲートの承認の日。今の計画に無い区切りも残す。"""
    import plan_review as PV
    base = PV.baseline(root)
    pairs = PV._tied(base.get("milestones") or [], PV._rows(plan, "milestones")) if base else [({}, m) for m in PV._rows(plan, "milestones")]
    off, leaves = PV._off(base) if base else PV._holidays(plan), wbs_leaves(plan, _numbers(phase))
    starts = [r["ps"] for r in leaves if r.get("ps")]
    first, out = min(starts).isoformat() if starts else _s(phase.get("start")), []
    for was, m in pairs:
        name = _s((was or m).get("name"))   # 承認した計画の名前（名前を直しても、同じ区切りとして出す）
        due = _s(was.get("date")) or _s(m.get("date"))
        if not PV._date(due) or due < first or due[:7] > (_s(phase.get("end")) or due)[:7]:
            continue
        actual = PV.stone_done(root, {**m, "gate": (was or m).get("gate")}) if m else ""
        a, b = PV._date(due), PV._date(actual)
        out.append({"item": name, "plan": due, "actual": actual or UNKNOWN,
                    "late": PV.business_days(a, b, off) - PV.business_days(b, a, off) if b else "", "note": ""})
    return out


def docs_result(root: pathlib.Path, phase: dict, today: dt.date) -> tuple[str, str]:
    docs, data = _reviews(root, phase, today)
    if not docs:
        return RESULTS[3], "このフェーズには、レビュー指摘表で確かめる成果物が無い"
    ids = {_s(d["id"]) for d in docs}
    seen = [q for q in data["quality"] if q["did"] in ids]
    if not seen:
        return UNKNOWN, "このフェーズの成果物のレビューの記録が無い"
    left = {x["did"]: x["open"] for x in data["docs"]}
    bad = [f"{q['name']}（{f'指摘の残り {left[q["did"]]} 件' if left.get(q['did']) else 'レビューの判定がまだ'}）" for q in seen if q["verdict"] != MET]
    if bad:
        return UNMET, f"レビューが完了していない成果物 {len(bad)} 件: {'・'.join(bad[:3])}"
    rest = len(ids - {q["did"] for q in seen})
    return (UNKNOWN, f"レビューが完了した成果物 {len(seen)} 件。レビューの記録が無い成果物 {rest} 件") if rest else (MET, f"成果物 {len(seen)} 件のレビューが完了している")


def plan_result(root: pathlib.Path, phase, today: dt.date, w: dict | None = None) -> tuple[str, str]:
    """条件「予定と実績」の (結果, 根拠)。順は、線を越えた証拠 → 確かめられない物 → 満たす。「満たす」は、証拠がそろったとき（ok）だけ出す。見直しを起こしたことは見ない。w は数えた結果（weigh）。"""
    import plan_review as PV
    base = PV.baseline(root)
    if not base:
        return UNKNOWN, "承認した計画の写しが無い" if PV._bases(root) else "始めの計画を承認した記録が無い"
    w = w or PV.weigh(root, today, phase)
    over, more = PV.over_text(w, PV.lines(root)), [x for x in (PV.since_first(root, today, phase), *w["notes"]) if x]
    if over:
        return UNMET, "。".join(over + w["unknown"] + more)
    if w["ok"]:
        return MET, "。".join([f"承認した計画（第 {base['version']} 版）からの遅れは、見直しの線を越えていない", *more])
    return UNKNOWN, "。".join((w["unknown"] or ["遅れを確かめられない"]) + more)


def review_results(root: pathlib.Path, phase: dict, today: dt.date, w: dict | None = None) -> dict[str, tuple[str, str]]:
    """計画の見直しを始めた案件だけの条件（REVIEW_ONLY）。始めていなければ空。"""
    import plan_review as PV
    if not (root / PV.FILE).exists():
        return {}
    out = {"成果物": docs_result(root, phase, today)}
    out["予定と実績"] = plan_result(root, phase, today, w)
    row = PV.closing(root, phase)
    if not row:
        out["計画の見直し"] = (UNMET, "このフェーズの終わりに計画を見直した記録が無い")
    elif row.get("result") == PV.KEEP:
        done = PV.confirmed(row)
        out["計画の見直し"] = (MET if done else UNMET, "計画は変えないと" + (f"確かめた（{_s(row.get('approved_vendor_on'))}）" if done else "起こした（PM の確認待ち）"))
    else:   # 新しい版の承認は、次のフェーズの始めにまたがってよい（契約の変更を伴うことがある）
        done = _s(row.get("based_on"))
        out["計画の見直し"] = (MET, f"第 {row.get('version')} 版の計画が" + f"承認された（{done}）" if done else f"第 {row.get('version')} 版の案を出した（{PV.state(row)}）")
    return out


def agreements(root: pathlib.Path) -> tuple[list[tuple[str, str]], list[str]]:
    """PJ 開始前の取り決め（tools/kickoff.py）の指摘と、合意していない単位の名前。"""
    import kickoff
    ko, cl = kickoff.load(root), kickoff.load_checklist(root)
    found = [(c, m) for lv, c, m in kickoff.check(ko, cl, root) + kickoff.exposure(root) if lv != "info" and c in GATE_CODES]
    ag = ko.get("agreements") if isinstance(ko.get("agreements"), dict) else {}
    return found, [kickoff.group_name(cl, g) for g in cl.get("groups") or {} if (ag.get(g) or {}).get("status") not in kickoff.DONE]


def unseen(root: pathlib.Path) -> str:
    """承認した計画と比べずに作業の条件を出すときに、根拠へ添える文。"""
    import plan_review as PV
    why = "承認した計画がまだ無い" if (root / PV.FILE).exists() else "計画の見直しを始めていない"
    return f"{why}ので、ほかのフェーズへ動かした作業と消した作業は見ていない"


def _weigh(root: pathlib.Path, phase: dict, today: dt.date) -> dict:
    """終えるフェーズの予定と実績（承認した計画と今の計画の両方から。tools/plan_review.py の weigh）。計画の見直しを始めていなければ空。
    作業の条件・予定と実績・次へ持ち越す物は、この 1 回の結果を読む。"""
    import plan_review as PV
    return PV.weigh(root, today, phase) if (root / PV.FILE).exists() and PV.baseline(root) else {}


def _agreed_gate(root: pathlib.Path, phase: dict) -> str:
    """フェーズのゲート。計画の見直しを始めていれば、承認した計画の物（次の版を承認するまで、外しても替えても効かない）。"""
    import plan_review as PV
    base = PV.baseline(root) if (root / PV.FILE).exists() else {}
    was = PV._gates(base).get(_s(phase.get("uid")), "") if base else ""
    return was or _s(phase.get("gate"))


def assess(root: pathlib.Path, plan: dict, phase: dict, pr: int | None = None, today: dt.date | None = None, report: bool = False) -> dict:
    """フェーズ 1 つの確認。report は完了の報告を作るとき（報告を作ったフェーズと同じく、仮置きの問合せも答えを待つ物に数える）。{results: {check: (結果, 根拠)}, open_inquiries, open_issues, actual_start, actual_end}。"""
    gate = _agreed_gate(root, phase)
    res: dict[str, tuple[str, str]] = {}
    if gate:
        recorded = [r for r in _load(root, GATE_LOG).get("gates") or [] if isinstance(r, dict) and _s(r.get("version")) == gate]
        res["ゲートの記録"] = (MET, f"フェーズゲートの記録に {gate} がある") if recorded else (UNMET, f"フェーズゲートの記録に {gate} が無い")
    res["PR"] = pr_result(root, pr) if pr else (UNKNOWN, "変更の確認依頼の番号が無い（--pr で渡す）")
    inq = open_inquiries(root, plan, phase)
    res["問合せ"] = (MET, "未回答は 0 件") if not inq else (UNMET, f"未回答 {len(inq)} 件（{inq[0]} ほか）" if len(inq) > 1 else f"未回答 1 件（{inq[0]}）")
    if (report or _reported(root, _s(phase.get("id")))) and (held := held_inquiries(root, plan, phase)):
        res["問合せ"] = (UNMET, f"{res['問合せ'][1]}・仮置き {len(held)} 件（開発側が仮に置いた値で、発注元の回答を待つ）")
    iss = open_issues(root)
    bad = [_s(r.get("id")) for r in iss if not _s(r.get("owner")) or _s(r.get("due")) in ("", "TBD")]
    res["課題"] = ((MET, f"残る課題 {len(iss)} 件。すべてに担当と期限がある") if not bad
                  else (UNMET, f"残る課題 {len(iss)} 件のうち {len(bad)} 件に担当か期限が無い（{bad[0]} ほか）"))
    leaves = wbs_leaves(plan, _numbers(phase))
    left = [r for r in leaves if r["status"] != "完了"]
    res["WBS"] = ((RESULTS[3], "詳細な WBS にこのフェーズの作業が無い") if not leaves
                  else (MET, f"作業 {len(leaves)} 件がすべて完了") if not left else (UNMET, f"作業 {len(leaves)} 件のうち {len(left)} 件が未完了"))
    if phase_level(plan, phase) == 1:   # 要件定義のフェーズ: PJ 開始前の取り決めの指摘と未合意（tools/kickoff.py の PK1〜PK6・PK8）
        import kickoff
        if not (pathlib.Path(root) / kickoff.FILE).exists():   # PJ 管理チームを回していない案件は止めない
            res["取り決め"] = (RESULTS[3], f"取り決めの原本 {kickoff.FILE} が無い（PJ 管理チーム /pm-team を回していない）")
        else:
            found, open_ = agreements(root)
            if not found and not open_:
                res["取り決め"] = (MET, "PK1〜PK6 の指摘は 0 件。合意の単位はすべて合意か対象外")
            else:
                by = {}
                for c, _ in found:
                    by[c] = by.get(c, 0) + 1
                parts = [f"{c} {n} 件" for c, n in sorted(by.items())] + ([f"未合意 {len(open_)} 単位（{'・'.join(open_[:3])}）"] if open_ else [])
                res["取り決め"] = (UNMET, "・".join(parts) + (f"。{found[0][1][:60]}" if found else ""))
    today = today or dt.date.today()
    w = _weigh(root, phase, today)
    res |= review_results(root, phase, today, w)
    works = w.get("works")
    if works:   # 今の計画の行だけでなく、承認した計画でこのフェーズにあった作業も見る
        works["open"] = max(works["open"], len(left))
        now = f"作業 {len(leaves)} 件のうち {works['open']} 件が未完了" if works["open"] and leaves else res["WBS"][1]
        res["WBS"] = (UNMET if works["open"] or works["moved"] else UNKNOWN if works["unsure"] else res["WBS"][0], "。".join([now, *works["said"]]))
    else:   # 計画の見直しを始めていない: 今の計画の作業だけを数える。持ち越しも、この数を読む
        ends = [r.get("pe") for r in left]
        works = {"open": len(left), "moved": 0, "away": 0, "to": {}, "due": max(ends).isoformat() if ends and all(ends) else "", "unclear": 0, "unsure": False, "said": [], "blind": unseen(root)}
        res["WBS"] = (res["WBS"][0], f"{res['WBS'][1]}。{works['blind']}") if leaves else res["WBS"]
    starts = [r["as"] for r in leaves if r.get("as")]
    ends = [r["ae"] for r in leaves if r.get("ae")]
    return {"results": res, "works": works, "weigh": w, "open_inquiries": len(inq), "open_issues": len(iss),
            "actual_start": min(starts).isoformat() if starts else "",
            "actual_end": max(ends).isoformat() if ends and not left else ""}


# ---------------------------------------------------------------- 書く
def _late_rows(old: dict) -> list[dict]:
    """途中で計画の見直しを始めた案件の、承認の前のフェーズに足す条件。"""
    have = [c for c in old.get("conditions") or [] if isinstance(c, dict)]
    out = []
    for p in old.get("phases") or []:
        if not isinstance(p, dict) or p.get("status") == STATES[-1]:
            continue
        pid = _s(p.get("id"))
        mine = [c for c in have if _s(c.get("phase")) == pid]
        n = max([int(m[1]) for c in mine if (m := re.search(r"-C(\d+)$", _s(c.get("id"))))], default=0)
        for i, check in enumerate([x for x in REVIEW_ONLY if x not in {c.get("check") for c in mine}], n + 1):
            out.append({"id": f"{pid}-C{i}", "phase": pid, "check": check, "text": CONDITIONS[check], "result": UNKNOWN, "evidence": ""})
    return out


def _new_rows(plan: dict, have: set[str], reviewed: bool = False) -> tuple[list[dict], list[dict]]:
    phases, conds = [], []
    for p in master_phases(plan):
        pid = _s(p["id"])
        if pid in have:
            continue
        phases.append({"id": pid, "name": _s(p["name"]), "status": STATES[0], "gate": _s(p.get("gate")),
                       "plan_start": _s(p.get("start")), "plan_end": _s(p.get("end")), "actual_start": "", "actual_end": "",
                       "approver": "", "approved_by": "", "approved_on": "", "pr": "", "open_inquiries": "", "open_issues": "",
                       "baseline_on": "", "baseline_commit": "", "report": ""})
        n = 0
        for check, text in CONDITIONS.items():
            if check == "ゲートの記録" and not _s(p.get("gate")):
                continue
            if check in REQ_ONLY and phase_level(plan, p) != 1 or check in REVIEW_ONLY and not reviewed:
                continue
            n += 1
            conds.append({"id": f"{pid}-C{n}", "phase": pid, "check": check, "text": text, "result": UNKNOWN, "evidence": ""})
    return phases, conds


def init(root: pathlib.Path, dry: bool) -> int:
    plan = _load(root, PLAN)
    if not master_phases(plan):
        print("init: PJ 計画の大日程（master_schedule の phases に id と name）が無い")
        return 1
    path = root / FILE
    old = _load(root, FILE)
    have = {_s(r.get("id")) for r in old.get("phases") or [] if isinstance(r, dict)}
    import plan_review
    reviewed = (root / plan_review.FILE).exists()
    phases, conds = _new_rows(plan, have, reviewed)
    more = _late_rows(old) if reviewed else []
    if not phases and not more:
        print("init: 足すフェーズは無い")
        return 0
    if more:
        print(f"init: 承認の前のフェーズに、完了の条件を {len(more)} 件足す（{'・'.join(REVIEW_ONLY)}）")
    conds = more + conds
    print("| ID | フェーズ | 完了の条件 |\n|---|---|---|")
    for p in phases:
        print(f"| {p['id']} | {p['name']} | {sum(1 for c in conds if c['phase'] == p['id'])} 件 |")
    if dry:
        print(f"init（dry-run）: {len(phases)} フェーズ。書いていない")
        return 0
    if old.get("phases"):
        text = path.read_text(encoding="utf-8")
        text = append_rows(text, "phases", phases) if phases else text
        text = append_rows(text, "conditions", conds) if old.get("conditions") else text + "\n" + _dump({"conditions": conds})
    else:
        meta = {"title": "フェーズ完了台帳", "renders_to": [{"doc": "DOC-P16", "part": "1"}, {"doc": "DOC-P16", "part": "2"}]}
        text = HEAD + _dump({"meta": meta, "phases": phases, "conditions": conds})
    yaml.safe_load(text)   # 壊していないか
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text.rstrip("\n") + "\n", encoding="utf-8")
    print(f"init: {len(phases)} フェーズと条件 {len(conds)} 件を {FILE} に足した")
    return 0


def _dump(d: dict) -> str:
    return yaml.safe_dump(d, allow_unicode=True, sort_keys=False, width=1000, default_flow_style=False)


def _rows(root: pathlib.Path, pid: str) -> tuple[dict, list[dict]]:
    doc = _load(root, FILE)
    row = next((r for r in doc.get("phases") or [] if isinstance(r, dict) and _s(r.get("id")) == pid), None)
    if row is None:
        raise SystemExit(f"台帳に {pid} が無い（phase_close.py init で足す。ID は大日程のフェーズの ID）")
    return row, [c for c in doc.get("conditions") or [] if isinstance(c, dict) and _s(c.get("phase")) == pid]


def _phase_of(plan: dict, row: dict) -> dict:
    return next((p for p in master_phases(plan) if _s(p["id"]) == _s(row.get("id"))), {"id": row.get("id"), "name": row.get("name"), "gate": row.get("gate")})


def _phase_stages(root: pathlib.Path, plan: dict, phase: dict) -> tuple[dict, list[str], bool]:
    """フェーズで終わるテストの段。({levels: 段, lack: 計画に無い段, odd: 決まっていない値}, どのフェーズにも当たらない段, テストの行を出すか)。
    フェーズの行に test_level（複数可）があれば、それだけで決める。無ければ名前・下の作業の名前を、フェーズの原本の名前と別名に当てる。
    名前の一覧は全部の言い方を覚えられないので、当たらない段は必ず返し、呼ぶ側が黙って捨てない。"""
    import stage_report as SR
    import wbs_phases as WPH
    phases = WPH.load_phases(root)
    tests, known = {p["name"] for p in phases if p.get("test")}, SR.test_levels(root)
    kinds = {n: SR.level_names(root, n)[0] for n in (_s(x.get("name")) for x in SR._rows(_load(root, SR.PLAN).get("levels")))}
    at = {n: {x for lv in lvs for x in WPH.match(lv, phases)} for n, lvs in kinds.items()}   # 単体テストの段は、実装のフェーズに当たる

    def of(p: dict) -> dict:
        name = _s(p.get("name"))
        if "test_level" in p:
            v = p["test_level"]
            want = [_s(x) for x in (v if isinstance(v, list) else [v]) if _s(x)]
            return {"levels": [n for n, lvs in kinds.items() if n in want or set(lvs) & set(want)], "says": bool(want),
                    "lack": [w for w in want if w in known and w not in kinds and not any(w in lvs for lvs in kinds.values())],
                    "odd": [w for w in want if w not in known and w not in kinds]}
        said = [name] + [_s(r.get("task")) for r in plan.get("schedule") or [] if isinstance(r, dict) and _s(r.get("wbs")) in _numbers(p)]
        mine = {x for n in said for x in WPH.match(n, phases)}
        levels = [n for n, to in at.items() if mine & to or n == name]
        return {"levels": levels, "says": bool(levels or mine & tests or re.search("テスト|試験", name)), "lack": [], "odd": [], "other": bool(mine)}

    every = master_phases(plan)
    got = {id(p): of(p) for p in [*every, phase]}
    lone = [n for n in kinds if n and not any(n in got[id(p)]["levels"] for p in every or [phase])]   # 名前の無い段は、書き方を案内できない
    own = got[id(phase)]
    shown = own["says"]
    if lone and not shown and every and _s(every[-1]["id"]) == _s(phase.get("id")):   # 最後のフェーズ。ここで言わないと、誰も言わずに終わる
        rows = {_s(r.get("level")): _s(r.get("verdict")) for r in SR._rows(_load(root, SR.FILE).get("stages"))}
        shown = not own.get("other") and not any(got[id(p)]["says"] for p in every) or any(rows.get(n) not in SR.PASSED for n in lone)
    return own, lone, shown


def unplaced_levels(root: pathlib.Path) -> list[str]:
    """計画のテストの段のうち、大日程のどのフェーズにも当たらない段。大日程がまだ無ければ空。当て方はフェーズの完了（_phase_stages）と同じ。"""
    plan = _load(root, PLAN)
    every = master_phases(plan)
    return _phase_stages(root, plan, every[-1])[1] if every else []


def tests_result(root: pathlib.Path, plan: dict, phase: dict) -> tuple[str, str, str] | None:
    """テストの段を持つフェーズの (結果, 根拠, 手で数えた段の出どころ)。段の無いフェーズは None。
    判定と件数はテスト結果報告書（tools/stage_report.py）から出し、件数の出どころ（実行の記録・手で記入）を段ごとに言う。報告書に誤りがあれば満たさない。
    「満たす」は、計画の全部の段がどれかのフェーズに当たる時だけ。当たらない段が残れば、不合格なら満たさない、ほかは未確認にして、書き方を出す。"""
    import stage_report as SR
    own, lone, shown = _phase_stages(root, plan, phase)
    if not shown:
        return None
    levels, known = own["levels"], SR.test_levels(root)
    if own["odd"]:
        return UNKNOWN, f"{PLAN} の大日程の、このフェーズの test_level の {'・'.join(own['odd'])} は決まった値でない（書ける値: {'・'.join(known)}。計画の段の名前でもよい）", ""
    doc = _load(root, SR.FILE)
    rows, counts = {_s(r.get("level")): r for r in SR._rows(doc.get("stages"))}, SR.counted(root)[0]
    verdict = lambda n: _s((rows.get(n) or {}).get("verdict"))   # noqa: E731
    left = ""
    if lone:
        ask = list(dict.fromkeys(x for n in lone for x in SR.level_names(root, n)[0] or [n]))
        left = (f"どのフェーズにも当たらない段がある: {'・'.join(f'{n}（{verdict(n) or "未判定"}）' for n in lone)}。{PLAN} の大日程の、その段が終わるフェーズの行に"
                f" `test_level: [{', '.join(ask)}]` のように書く（書ける値: {'・'.join(known)}）" + "".join(f"。{w}" for n in lone if (w := SR.level_names(root, n)[1])))
    lost = any(verdict(n) and verdict(n) not in SR.PASSED for n in lone)
    if not levels or not doc:
        none = f"計画に段が無い: {'・'.join(own['lack'])}（{SR.PLAN} の levels に足す）" if own["lack"] else "テスト結果報告書に、このフェーズのテストの段が無い（stage_report.py init・collect で作る）"
        return UNMET if lost else UNKNOWN, "。".join(x for x in (none, left) if x), ""
    got = {n: counts.get(n) or (rows.get(n) or {}).get("counts") or {} for n in levels}
    total = lambda k: sum(c[k] for c in got.values() if SR._int(c.get(k)))   # noqa: E731
    said = f"計画 {total('planned')}・合格 {total('ok')}"
    bad = [msg for lv, _, where, msg in SR.check(root) if lv == "error" and (where in (SR.FILE, SR.COUNTS) or where in {f"{SR.FILE} {n}" for n in levels})]
    if bad:
        return UNMET, f"{said}。テスト結果報告書の誤り {len(bad)} 件（{bad[0]}）" + (f"。{left}" if left else ""), ""
    if ng := [lv for lv, _, _, ng in SR.uncounted(root) if ng]:
        return UNMET, f"{said}。不合格の記録があるのに、計画に数える段が無い: {'・'.join(ng)}（{SR.PLAN} の levels に足す）", ""
    if failed := [n for n in levels if verdict(n) and verdict(n) not in SR.PASSED]:
        return UNMET, f"{said}。合格でない段: {'・'.join(failed)}" + (f"。{left}" if left else ""), ""
    if lost:
        return UNMET, f"{said}。{left}", ""
    if empty := [n for n in levels if not verdict(n)]:
        return UNKNOWN, f"{said}。まだ判定していない段: {'・'.join(empty)}" + (f"。{left}" if left else ""), ""
    hand = {n: SR.source_text(c) for n, c in got.items() if n not in counts}
    if unsaid := [n for n, src in hand.items() if not src]:
        return UNMET, f"{said}。数えた場所・日・人のそろわない段: {'・'.join(unsaid)}", ""
    if own["lack"]:
        return UNKNOWN, f"{said}。計画に段が無い: {'・'.join(own['lack'])}（{SR.PLAN} の levels に足す）", ""
    if left:
        return UNKNOWN, f"{said}。{left}", ""
    vers = {n: v for n, c in got.items() if len(v := c.get("versions") or []) > 1}
    parts = [f"{n} {verdict(n)}・{'手で記入' if n in hand else '実行の記録から数えた'}" + (f"・違う版の結果が混ざる {'、'.join(vers[n])}" if n in vers else "") for n in levels]
    return MET, f"{said}（{'。'.join(parts)}）", "。".join(dict.fromkeys(hand.values()))


def evaluate(root: pathlib.Path, row: dict, conds: list[dict], pr: int | None, today: dt.date | None = None) -> tuple[dict, dict, dict, int | None]:
    """条件を今の原本で確かめる。(大日程のフェーズ, assess の結果, {条件の ID: (条件, 結果, 根拠)}, PR の番号)。"""
    plan = _load(root, PLAN)
    phase = _phase_of(plan, row)
    pr = pr or (int(row["pr"]) if _s(row.get("pr")).isdigit() else None)
    a = assess(root, plan, phase, pr, today)
    results = {}
    for c in conds:
        r, why = a["results"].get(_s(c.get("check")), (_s(c.get("result")) or UNKNOWN, _s(c.get("evidence")) or "人が確かめる"))
        results[_s(c.get("id"))] = (c, r, why)
    if t := tests_result(root, plan, phase):   # テストの段のあるフェーズだけ。台帳の条件の行にはせず、締めるときに毎回見る
        results["テストの結果"] = ({"check": "テストの結果", "text": "テストの段が終わっている", "by_hand": t[2]}, *t[:2])
    import change_file
    n, left = change_file.unreflected(root)
    if n or left:   # 追加開発の変更を承認した案件だけ。台帳の条件の行にはせず、締めるときに毎回見る
        results["変更の反映"] = ({"check": "変更の反映", "text": "承認した変更が、すべて原本に反映されている"}, UNMET if left else MET,
                          f"承認した変更 {n} 件のうち、反映していないもの {len(left)} 件（{'・'.join(left)}）" if left else f"承認した変更 {n} 件をすべて反映した")
    return phase, a, results, pr


def _show(pid: str, row: dict, a: dict, results: dict) -> list:
    """確認の結果を表で出し、満たしていない・未確認の条件を返す。"""
    print(f"{pid} {row.get('name')}（状態: {row.get('status')}）")
    print("| 条件 | 結果 | 根拠 |\n|---|---|---|")
    for c, r, why in results.values():
        print(f"| {c.get('text')} | {r}{'（手で記入: ' + c['by_hand'] + '）' if c.get('by_hand') else ''} | {why} |")
    print(f"未回答の問合せ {a['open_inquiries']} 件・残る課題 {a['open_issues']} 件")
    unmet = [(c, r) for c, r, _ in results.values() if r not in (MET, RESULTS[3])]
    print(f"満たしていない・未確認の条件: {len(unmet)} 件")
    return unmet


def _record(root: pathlib.Path, pid: str, phase: dict, a: dict, results: dict, pr: int | None, fields: dict) -> None:
    """条件の結果と、数・日付・fields を台帳に書く。"""
    text = (root / FILE).read_text(encoding="utf-8")
    for cid, (c, r, why) in results.items():
        if _s(c.get("check")) in a["results"]:
            text = set_fields(text, "conditions", cid, {"result": r, "evidence": why})
    fields = fields | {"open_inquiries": a["open_inquiries"], "open_issues": a["open_issues"],
                       "actual_start": a["actual_start"], "actual_end": a["actual_end"]}
    if phase.get("start") or phase.get("end"):
        fields |= {"plan_start": _s(phase.get("start")), "plan_end": _s(phase.get("end"))}
    if pr:
        fields["pr"] = pr
    text = set_fields(text, "phases", pid, fields)
    yaml.safe_load(text)
    (root / FILE).write_text(text.rstrip("\n") + "\n", encoding="utf-8")


def check(root: pathlib.Path, pid: str, pr: int | None, apply: bool) -> int:
    row, conds = _rows(root, pid)
    phase, a, results, pr = evaluate(root, row, conds, pr)
    _show(pid, row, a, results)
    if not apply:
        print("check: 台帳は書いていない（--apply で書く）")
        return 0
    if row.get("status") == "承認済":
        print("承認済のフェーズは書き換えない")
        return 1
    print(f"check: 台帳に書いた（状態: {_apply(root, pid, phase, a, results, pr)}）")
    return 0


def _apply(root: pathlib.Path, pid: str, phase: dict, a: dict, results: dict, pr: int | None) -> str:
    status = "実施中" if any(r not in (MET, RESULTS[3]) for _, r, _ in results.values()) else "承認待ち"
    _record(root, pid, phase, a, results, pr, {"status": status})
    return status


def sync(root: pathlib.Path, pid: str, pr: int | None, today: dt.date | None) -> str:
    """完了の条件の結果を、今の数で台帳に書く（報告を書いた後に呼び、同じ冊の台帳と報告を食い違わせない）。返すのは状態。"""
    row, conds = _rows(root, pid)
    phase, a, results, pr = evaluate(root, row, conds, pr, today)
    return _apply(root, pid, phase, a, results, pr)


def baseline_commit(root: pathlib.Path) -> str:
    """基準の commit。PR を squash でマージしても残るように、ブランチの先頭でなく main にある commit を書く
    （HEAD と main の分かれ目。main が無ければ空）。"""
    git = lambda *a: subprocess.run(["git", *a], cwd=root, capture_output=True, text=True)
    for ref in ("origin/HEAD", "origin/main", "main", "origin/master", "master"):
        r = git("merge-base", "HEAD", ref)
        if r.returncode == 0:
            return git("rev-parse", "--short", r.stdout.strip()).stdout.strip()
    return ""


def _reported(root: pathlib.Path, pid: str) -> bool:
    return any(isinstance(r, dict) and _s(r.get("id")) == pid for r in _load(root, FILE).get("reports") or [])


def approve(root: pathlib.Path, pid: str, by: str, on: str, reason: str, side: str = "発注元") -> int:
    import change_log
    row, conds = _rows(root, pid)
    if not change_log._date(on):   # 承認の日は、発注元に見せる台帳と報告に出る
        print(f"approve: 承認の日「{on}」が日付でない（--on YYYY-MM-DD）")
        return 1
    on = change_log._date(on).isoformat()
    if side == "受託側":   # 報告の承認の欄にだけ書く。フェーズの状態は、発注元の承認で変わる
        if not _reported(root, pid):
            print(f"approve: {pid} の報告が無い。先に report {pid} で作る")
            return 1
        if done := next((_s(r.get("vendor_on")) for r in _load(root, FILE)["reports"] if _s(r.get("id")) == pid and _s(r.get("vendor_by"))), ""):
            print(f"approve: {pid} の受託側の承認（{done}）はもう記録してある")
            return 1
        text = set_fields((root / FILE).read_text(encoding="utf-8"), "reports", pid, {"vendor_by": by, "vendor_on": on})
        (root / FILE).write_text(text.rstrip("\n") + "\n", encoding="utf-8")
        print(f"approve: {pid} の報告に、受託側の承認を記録した（{on}）")
        return 0
    if row.get("status") == "承認済":
        print(f"{pid} は承認済（{row.get('approved_on')}）")
        return 1
    phase, a, results, pr = evaluate(root, row, conds, None)   # 台帳の古い結果でなく、承認の時点の原本で確かめ直す
    unmet = _show(pid, row, a, results)
    if unmet and not reason:
        print("満たしていない・未確認の条件がある。満たしてから打ち直すか、承認した理由を --reason に書く")
        return 1
    fields = {"status": "承認済", "approved_by": by, "approved_on": on, "baseline_on": on, "baseline_commit": baseline_commit(root)}
    if reason:
        fields["approve_reason"] = reason
    if _reported(root, pid):   # 報告は、承認の時点の数で固める
        import phase_report
        phase_report.refresh(root, pid)
    _record(root, pid, phase, a, results, pr, fields)
    print(f"approve: {pid} を承認済にし、{on} を基準を取った日にした。台帳の変更の確認依頼が main に取り込まれると基準になる")
    if not fields["baseline_commit"]:
        print("approve: main の commit が分からず、基準の commit は空にした。成果物の変更の確認依頼の番号（pr）で追う")
    return 0


def lessons(root: pathlib.Path, pid: str) -> int:
    """このフェーズで終えたレビューの指摘のうち、指摘の台帳（FB）にまだ無い物を出す。台帳へ書くのは Skill feedback-intake（1 件ずつ仕分ける）。"""
    import feedback_ledger
    import naming as NM
    row, _ = _rows(root, pid)
    phase = {**row, **_phase_of(_load(root, PLAN), row)}
    docs, data = _reviews(root, phase)
    ids = {_s(d["id"]) for d in docs}
    said = "\n".join(_s(x.get("said")) for x in _load(root, feedback_ledger.LEDGER).get("items") or [] if isinstance(x, dict))
    found = [(who, r) for who, key in (("客先", "findings"), ("社内", "inner_findings")) for r in data[key]
             if r["did"] in ids and NM.sumi(r.get("status")) == "完了" and _s(r.get("what")) not in said]
    if not found:
        print(f"lessons: {pid} で終えた指摘のうち、学ぶ仕組みに渡していない物は無い")
        return 0
    cell = lambda v: _s(v).replace("\n", " ").replace("|", "／")   # noqa: E731
    print("| 成果物 | レビュー | 番号 | 指摘 | 原因 |\n|---|---|---|---|---|")
    for who, r in found:
        print(f"| {cell(r['name'])} | {who} | {cell(r.get('no'))} | {cell(r.get('what'))} | {cell(r.get('cause')) or '—'} |")
    print(f"lessons: {len(found)} 件。feedback-intake に 1 件ずつ渡し、仕分けと行き先を決める")
    return 0


# ---------------------------------------------------------------- Excel（render.py から）
PHASE_COLS = [("ID", 8, "id"), ("フェーズ", 16, "label"), ("状態", 10, "short"), ("開始（予定）", 11, "short"), ("完了（予定）", 11, "short"),
              ("開始（実績）", 11, "short"), ("完了（実績）", 11, "short"), ("承認する会議体", 18, "text"), ("承認した人", 14, "text"),
              ("承認日", 11, "short"), ("未回答の問合せ", 9, "short"), ("残る課題", 9, "short"), ("基準を取った日", 12, "short"),
              ("報告", 14, "text"), ("条件を満たさずに承認した理由", 30, "text")]
PHASE_KEYS = ["id", "name", "status", "plan_start", "plan_end", "actual_start", "actual_end", "approver", "approved_by",
              "approved_on", "open_inquiries", "open_issues", "baseline_on", "report", "approve_reason"]
COND_COLS = [("ID", 10, "id"), ("フェーズ", 16, "label"), ("条件", 46, "text"), ("結果", 11, "short"), ("根拠", 56, "text")]


def build(data: dict, d: dict, path: pathlib.Path, today: str = "", ver: str = "", project_name: str = "", root: pathlib.Path | None = None) -> list[str]:
    """フェーズ完了台帳の Excel（表紙・フェーズ・完了の条件・改版履歴・出典と生成）。"""
    import design_books as DB
    doc = data.get("phases") if isinstance(data.get("phases"), dict) else {}
    rows = [r for r in doc.get("phases") or [] if isinstance(r, dict)]
    if not rows:
        return ["フェーズ完了台帳: 原本にフェーズが無い（tools/phase_close.py init。作らなかった）"]
    names = {_s(r.get("id")): _s(r.get("name")) for r in rows}
    bk = DB.Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
                 DB.about_pairs(d), "")
    parts = {str(p.get("part")): p for p in d.get("parts") or [] if isinstance(p, dict)}
    bk.table(parts.get("1", {}).get("name") or "フェーズ", parts.get("1", {}).get("lead") or "", PHASE_COLS,
             [[_s(r.get(k)) for k in PHASE_KEYS] for r in rows])
    conds = [c for c in doc.get("conditions") or [] if isinstance(c, dict)]
    bk.table(parts.get("2", {}).get("name") or "完了の条件", parts.get("2", {}).get("lead") or "", COND_COLS,
             [[_s(c.get("id")), names.get(_s(c.get("phase")), _s(c.get("phase"))), _s(c.get("text")), _s(c.get("result")),
               _s(c.get("evidence"))] for c in conds])
    from openpyxl.worksheet.datavalidation import DataValidation
    for sheet, col, values in ((bk.toc[0][1], 3, STATES), (bk.toc[1][1], 4, RESULTS)):   # 状態と結果はプルダウン
        ws = bk.wb[sheet]
        dv = DataValidation(type="list", formula1=f'"{",".join(values)}"', allow_blank=True)
        ws.add_data_validation(dv)
        dv.add(f"{ws.cell(row=5, column=col).coordinate}:{ws.cell(row=ws.max_row + 20, column=col).coordinate}")
    warn = []
    for row in rows:   # フェーズ完了の報告（report で作ったフェーズだけ。tools/phase_report.py）
        if r := next((x for x in doc.get("reports") or [] if isinstance(x, dict) and _s(x.get("id")) == _s(row.get("id"))), None):
            import phase_report
            warn += phase_report.add(bk, row, r, root)
    bk.finish(path, today, "本表は PJ 管理のフェーズ完了の記録から作った。数と条件の結果は、問合せ一覧・課題管理簿・WBS・フェーズゲートの記録から確かめた値である。")
    return warn


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["init", "check", "report", "approve", "lessons"])
    ap.add_argument("phase", nargs="?")
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--pr", type=int)
    ap.add_argument("--apply", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--by", default="")
    ap.add_argument("--on", default=dt.date.today().isoformat())
    ap.add_argument("--reason", default="")
    ap.add_argument("--side", choices=["発注元", "受託側"], default="発注元")
    a = ap.parse_args()
    root = pathlib.Path(a.root)
    if a.cmd == "approve" and LA.refuse(root, "phase_close.py approve"):
        return 1
    if a.cmd == "init":
        return init(root, a.dry_run)
    if not a.phase:
        ap.error("フェーズの ID（例 PH-2）が要る")
    if a.cmd == "report":
        import phase_report
        return phase_report.write(root, a.phase, a.pr)
    if a.cmd == "lessons":
        return lessons(root, a.phase)
    if a.cmd == "check":
        return check(root, a.phase, a.pr, a.apply and not a.dry_run)
    if not a.by:
        ap.error("approve には承認した会議体か人（--by）が要る")
    return approve(root, a.phase, a.by, a.on, a.reason, a.side)


if __name__ == "__main__":
    sys.exit(main())
