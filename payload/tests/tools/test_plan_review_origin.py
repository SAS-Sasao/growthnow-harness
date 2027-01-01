"""足した作業の元を見直しの記録に書かせ、どのフェーズの残りかをその記録だけで決めること（tools/plan_review.py・phase_close.py・phase_report.py）。

正解の総当たりは test_plan_review_matrix.py。ここは、本物の原本と命令で、記録の書き方・検査・承認・差の 1 枚・報告の文を確かめる。
"""
import datetime as dt
import pathlib
import re

import pytest
import yaml

import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
from test_plan_review_added import AFTER, BOTH, CODE, DAY, DESIGN, both, closing, one, phase_of, report, rest, send, twin  # noqa: F401
from test_plan_review_cases import edit, said
from test_plan_review_moves import rows_of, version

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
OK, LEFT, UNSURE = ({"WBS": a, "予定と実績": b} for a, b in ((MET, MET), (UNMET, UNKNOWN), (UNKNOWN, UNKNOWN)))
NEW = "新しい作業"
HOW = "元の作業の印かフェーズの番号か「新しい作業」"      # 発注元が読む根拠に出る、決め方


def start(root, today=AFTER):
    """今の計画で版の案を起こす。"""
    assert PV.propose(root, trigger="変更", reason="残りを送った", today=today) == 0


def design(root, version_=1):
    """設計の作業の、いちばん遅い手順の印。"""
    return C.mark_in(root, version_, "設計", DESIGN, "レビュー")


def stops(root, code="PV10", today="2027-11-01"):
    return [m for _, c, m in said(root, today, code)]


def all_of(root, *pids, today=AFTER):
    return {p: closing(root, p, today)[0] for p in pids}


# ---------------------------------------------------------------- 書く所と、止める検査
def test_版の案を起こすと_足した作業の_1_件ごとに_元を書く行ができる(twin):   # noqa: F811
    send(twin, f"{DESIGN}（残り）")
    start(twin)
    (x,) = C.read(twin, PV.FILE)["reviews"][-1]["added"]
    assert x == {"mark": C.mark_in(twin, 2, "内部結合テスト", f"{DESIGN}（残り）"), "name": f"{DESIGN}（残り）・作成", "phase": "内部結合テスト", "from": ""}
    assert all(r["added"] == [] for r in C.read(twin, PV.FILE)["reviews"][:1])      # 始めの計画には、足した作業が無い
    assert [p["id"] for p in PV.copy_of(twin, 2)["phases"]] == ["PH-2", "PH-3", "PH-5", "PH-6"]


def test_元を書くまで検査が止め_承認もできず_3_つの値のどれでも通る(twin, capsys):   # noqa: F811
    send(twin, "受入の前の見直し", task="見直し")
    start(twin)
    C.human(twin, "2", contract_change="不要", alternatives=C.ALTERNATIVES,
            notes=[{"part": "日程", "item": k, "why": "残った"} for k in ("延びた作業", "足した作業", "フェーズの終わり（内部結合テスト）")])
    (msg,) = stops(twin)
    assert ("error", "PV10") in {(lv, c) for lv, c, _ in PV.check(twin, AFTER)}
    assert "見直し 2" in msg and "受入の前の見直し" in msg and "内部結合テスト" in msg                        # どれか
    assert all(w in msg for w in ("added", "from", "origin 2", "[PH-3]", NEW))                                # 何をどう書くか
    capsys.readouterr()
    for side in ("受託側", "発注元"):
        assert PV.approve(twin, "2", side, "人", "2027-11-01") == 1 and "元が無い" in capsys.readouterr().out
    for value in ([design(twin)], ["PH-3"], ["PH-3", "PH-5"], [design(twin), C.mark_in(twin, 1, "実装", CODE, "単体テスト")], "PH-3", NEW, [NEW]):
        C.origins(twin, "2", value)
        assert stops(twin) == [], value
    assert [PV.approve(twin, "2", s, "人", "2027-11-01") for s in ("受託側", "発注元")] == [0, 0]


def test_比べる写しが無ければ_足した作業の元を確かめられないので_承認しない(twin, capsys):   # noqa: F811
    start(twin)
    C.human(twin, "2", contract_change="不要", notes=[])
    PV.copy_path(twin, 2).rename(twin / "x.yaml")
    assert PV.unsourced(twin, "2") != [] and PV.unsourced(twin, "1") == []
    capsys.readouterr()
    assert PV.approve(twin, "2", "受託側", "人", "2027-11-01") == 1


def _pair(root, x="設計から送った物", y="その残り", to=("5", "6")):
    """同じ版の中で、作業を 2 つ足す。"""
    for name, phase in zip((x, y), to):
        send(root, name, task="見直し", phase=phase)
    start(root)
    names = {r["name"].split("・")[0]: r["mark"] for r in C.read(root, PV.FILE)["reviews"][-1]["added"]}
    return names[x], names[y]


@pytest.mark.parametrize("value, why", [
    ("", "元が無い"), ([], "元が無い"), (["ffffffffffff"], "ffffffffffff"), (["PH-99"], "PH-99"), ("設計の残り", "設計の残り"),
    (["PH-6"], "同じか、後"), (["PH-8"], "同じか、後"), (["PH-3", "PH-6"], "同じか、後"), ([NEW, "PH-3"], "並べ"), (["PH-3", "印"], "混ぜ")])
def test_誤った元は_どこが誤りかを言って止め_前のフェーズは未確認にする(tmp_path, value, why):
    root = both(tmp_path, more=True)
    send(root, "受入の前の見直し", task="見直し")
    start(root)
    C.origins(root, "2", [C.mark_in(root, 1, "設計", DESIGN, "作成") if x == "印" else x for x in value] if isinstance(value, list) else value)
    (msg,) = stops(root)
    assert why in msg and "origin 2" in msg
    assert PV.approve(root, "2", "受託側", "人", "2027-11-01") == 1
    assert all_of(root, "PH-3", "PH-5") == {"PH-3": UNSURE, "PH-5": UNSURE}


def test_つながりが輪になるか_自分を指すか_同じ作業の行が_2_つあれば止める(twin):   # noqa: F811
    """大日程に無い工程どうしは前後が決まらないので、輪は並びの検査だけでは止まらない。"""
    edit(twin, C.PLAN, lambda p: p["schedule"].extend({"wbs": n, "task": t, "start": "2027-06-01", "end": "2027-11-30"} for n, t in (("20", "研修"), ("21", "広報"))))
    x, y = _pair(twin, to=("20", "21"))
    C.origins(twin, "2", lambda r: [y if r["mark"] == x else x])
    assert "輪" in stops(twin)[0] and all_of(twin, "PH-3", "PH-5") == {"PH-3": UNSURE, "PH-5": UNSURE}
    C.origins(twin, "2", lambda r: [x] if r["mark"] == x else NEW)
    assert "輪" in stops(twin)[0]
    rows = [{"mark": x, "name": "a", "phase": "研修", "from": NEW}, {"mark": y, "name": "b", "phase": "広報", "from": [x]}]
    C.human(twin, "2", added=rows)
    assert stops(twin) == [] and all_of(twin, "PH-3") == {"PH-3": OK}
    C.human(twin, "2", added=[*rows, {**rows[0], "from": ["PH-3"]}])
    assert "2 つ" in stops(twin)[0] and all_of(twin, "PH-3") == {"PH-3": UNSURE}


def test_印が前の計画にも足した作業にもあれば_選ばずに_フェーズの番号で書かせる(twin):   # noqa: F811
    """同じ名前の作業を一覧の前に足すと、前の計画の作業と同じ印が付く。"""
    def front(p):
        it = p["wbs"]["items"][2]
        p["wbs"]["items"].insert(0, {**it, "phase": "5", "start": "2027-10-01", "end": "2027-10-28", "steps": [{"step": "レビュー", "start": "2027-10-01", "end": "2027-10-28"}]})
    edit(twin, C.PLAN, front)
    send(twin, "その残り", task="見直し")
    start(twin)
    rows = {r["phase"]: r["mark"] for r in C.read(twin, PV.FILE)["reviews"][-1]["added"]}
    assert rows["実装"] == design(twin)                                                     # 印が重なる形になっている
    C.origins(twin, "2", lambda r: [design(twin)])
    (msg,) = stops(twin)
    assert "どちら" in msg and "その残り" in msg and all_of(twin, "PH-3", "PH-5")["PH-5"] != OK
    C.origins(twin, "2", lambda r: [design(twin)] if r["phase"] == "実装" else ["PH-3", "PH-5"])
    assert stops(twin) == [] and all_of(twin, "PH-3")["PH-3"] == LEFT


# ---------------------------------------------------------------- つながりをたどる
def done(root, name):
    def change(p):
        for it in p["wbs"]["items"]:
            for x in (it["steps"] or [it]) if it["deliverable"] == name else []:
                x.update(status="完了", actual_start=x["start"], actual_end="2027-11-01")
    edit(root, C.PLAN, change)


def twice(root, first="1 回目の物", second="2 回目の物", end="2027-10-15", last="2027-11-05"):
    """設計の残りを実装へ送って第 2 版を承認し、実装でも終わらなかった分を、内部結合テストへ送る。元は作業の印で書く。"""
    send(root, first, task="見直し", phase="5", end=end)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][-1]["steps"][0].update(start="2027-08-30"))
    assert version(root, "2027-08-27", why="設計が残った", origin=[design(root)]) == [0, 0]
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][-1]["steps"][0].update(status="完了", actual_start="2027-08-30", actual_end=end))
    send(root, second, task="見直し", end=last)
    PV.propose(root, trigger="変更", reason="まだ残った", today=AFTER)
    C.origins(root, "3", [C.mark_in(root, 2, "実装", first)])


def test_残りを_2_回送れば_通ったフェーズの全部に終わっていない作業があり_終われば満たすに戻る(twin):   # noqa: F811
    twice(twin)
    assert all_of(twin, "PH-3", "PH-5", "PH-2") == {"PH-3": LEFT, "PH-5": LEFT, "PH-2": OK}
    for pid, phase in (("PH-3", "設計"), ("PH-5", "実装")):
        works, plan, carried = report(twin, pid)
        for x in (works, plan):
            assert f"{phase}の残りの作業 1 件が、ほかのフェーズ（内部結合テスト 1 件）にあり、まだ終わっていない" in x["evidence"]
        assert works["left"] == "1 件" and len(carried) == 1 and "作業 1 件" in carried[0]["text"] and "内部結合テスト 1 件" in carried[0]["text"]
    done(twin, "2 回目の物")
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": OK, "PH-5": OK}


def test_承認した後も_残りが終わるまで_元のフェーズを満たすと出さない(twin):   # noqa: F811
    """残りを受けた版を双方が承認しても、元のフェーズの作業が終わったことにはならない。"""
    send(twin, "送った物", task="見直し")
    assert version(twin, "2027-11-01", why="設計が残った", origin=["PH-3"]) == [0, 0]
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": OK}
    edit(twin, C.PLAN, lambda p: p["wbs"]["items"].pop())                                   # 受けた残りを消しても、終わったことにしない
    assert all_of(twin, "PH-3")["PH-3"] == UNSURE


def test_同じ版の中で_2_回送っても_始めまでたどる(twin):   # noqa: F811
    x, _ = _pair(twin)
    C.origins(twin, "2", lambda r: [design(twin)] if r["mark"] == x else [x])
    done(twin, "設計から送った物")
    assert stops(twin) == [] and all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}
    assert rows_of(twin, "2")["延びた作業"][1:] == ["1 件", "設計 1 件。いちばん長い延びは 50 営業日"]      # 2027-08-27 から 2027-11-05 まで
    C.origins(twin, "2", lambda r: "" if r["mark"] == x else [x])                                          # 途中の 1 件の元が無い
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": UNSURE, "PH-5": LEFT}


def test_残りを別のフェーズへ移して版を承認しても_通ったフェーズを全部たどる(twin):   # noqa: F811
    send(twin, "送った物", task="見直し", phase="5", end="2027-10-15")
    assert version(twin, "2027-08-27", why="設計が残った", origin=[design(twin)]) == [0, 0]
    edit(twin, C.PLAN, lambda p: (p["wbs"]["items"][-1].update(phase="6"), p["wbs"]["items"][-1]["steps"][0].update(start="2027-11-01", end="2027-11-05")))
    assert version(twin, "2027-11-01", "3", why="実装でも残った") == [0, 0]
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}


def test_フェーズの名前を直しても_無くしても_元のフェーズをたどる(twin):   # noqa: F811
    send(twin, "送った物", task="見直し")
    start(twin)
    C.origins(twin, "2", ["PH-5"])
    edit(twin, C.PLAN, lambda p: p["master_schedule"]["phases"][2].update(name="開発"))
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": OK, "PH-5": LEFT}

    def join(p):                                                                            # 実装を無くし、作業を設計へ束ねる
        p["master_schedule"]["phases"].pop(2)
        p["wbs"]["items"][3]["phase"] = "3"
    edit(twin, C.PLAN, join)
    assert closing(twin, "PH-3")[0]["WBS"] != MET


def test_案を起こした後に足した作業は_写しを取り直すまで未確認で_書いた元は残る(twin):   # noqa: F811
    send(twin, "送った物", task="見直し")
    start(twin)
    C.origins(twin, "2", ["PH-3"])
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": OK}
    send(twin, "後から足した物", task="見直し", end="2027-11-12")
    assert all_of(twin, "PH-5") == {"PH-5": UNSURE} and any("propose --id 2" in m for m in stops(twin, "PV10.小"))
    assert PV.propose(twin, rid="2", today=AFTER) == 0
    assert {r["name"].split("・")[0]: r["from"] for r in C.read(twin, PV.FILE)["reviews"][-1]["added"]} == {"送った物": ["PH-3"], "後から足した物": ""}
    C.origins(twin, "2", lambda r: r["from"] or NEW)
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": OK} and stops(twin) == stops(twin, "PV10.小") == []
    assert PV.withdraw(twin, "2", "人", "2027-11-01", "出し直す") == 0                       # 取り下げて出し直しても、書いた元を引き継ぐ
    start(twin)
    assert sorted(str(r["from"]) for r in C.read(twin, PV.FILE)["reviews"][-1]["added"]) == ["['PH-3']", NEW]


def test_案を起こした後に足した先のフェーズを変えた作業は_元を書き直させる(tmp_path):
    """前に書いた元は、前の送り先について確かめた値である。"""
    root = both(tmp_path, more=True)
    one_left(root, "送った物", "見直し", ["PH-3"])
    edit(root, C.PLAN, lambda p: (p["wbs"]["items"][-1].update(phase="8"), p["wbs"]["items"][-1]["steps"][0].update(start="2027-12-01", end="2027-12-03")))
    assert PV.propose(root, rid="2", today=AFTER) == 0
    (x,) = C.read(root, PV.FILE)["reviews"][-1]["added"]
    assert (x["phase"], x["from"]) == ("総合テスト", "") and "元が無い" in stops(root)[0]


@pytest.mark.parametrize("ended, want", [(0, OK), (1, LEFT)])
def test_名前も日も同じ_2_件は_出た順に_それぞれの元で見る(twin, ended, want):   # noqa: F811
    """1 件目は設計の残り、2 件目は新しい作業。終わったのが 1 件目なら設計の残りは無く、2 件目なら残っている。"""
    for _ in range(2):
        send(twin, "同じ名前の物", task="見直し")
    assert version(twin, "2027-11-01", why="足した", origin=lambda r: NEW if r["mark"].endswith("-2") else ["PH-3"]) == [0, 0]
    edit(twin, C.PLAN, lambda p: p["wbs"]["items"][ended - 2]["steps"][0].update(status="完了", actual_start="2027-11-01", actual_end="2027-11-01"))
    assert all_of(twin, "PH-3")["PH-3"] == want


@pytest.mark.parametrize("gone", [False, True])
def test_足した先のフェーズを_2_つに分けても_元の記録の無い物の前のフェーズを満たすと出さない(twin, gone):   # noqa: F811
    """gone は、その後に、元の記録の無い物を計画から消した形。分けた前半の作業の条件は、分けたときの今までの扱い（確かめられない）のまま。"""
    old_case(twin)
    send(twin, "後半の別の物", task="見直し", phase="5", end="2027-11-05")
    assert version(twin, "2027-11-01", "3", why="足した") == [0, 0]

    def split(p):                                                                           # 実装を 2 つに分け、元の記録の無い物は後ろへ入れる
        p["master_schedule"]["phases"][2].update(name="前半の実装")
        phase_of(p, "PH-7", "後半の実装", "7", 3)
        for it in p["wbs"]["items"][-2:]:
            it["phase"] = "7"
        if gone:
            p["wbs"]["items"].pop(-2)
    edit(twin, C.PLAN, split)
    got = all_of(twin, "PH-3", "PH-5")
    assert got["PH-3"] == UNSURE and got["PH-5"]["WBS"] != MET


# ---------------------------------------------------------------- 書き忘れの知らせ（止めない・判定に使わない）
@pytest.mark.parametrize("name, task, hit", [
    ("棚卸の残", "作成", True), ("棚卸（続き）", "作成", True), ("棚卸の持ち越し分", "作成", True), ("未了の確かめ", "作成", True), ("棚卸", "作成の残り", True),
    (DESIGN, "作成", True), ("まとめ", BOTH, True), ("返品の一覧", "作成", False), ("棚卸の画面", "作成", False)])
def test_残りに見える名前を新しい作業とすると_知らせるだけで_止めず判定も変えない(twin, name, task, hit):   # noqa: F811
    send(twin, name, task=task)
    start(twin)
    C.origins(twin, "2", NEW)
    told = stops(twin, "PV10.小")
    assert bool(told) == hit and stops(twin) == []
    assert not hit or "書き忘れ" in told[0] and name in told[0]
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": OK, "PH-5": OK}
    C.human(twin, "2", contract_change="不要", notes=[{"part": "日程", "item": k, "why": "要る"} for k in ("足した作業", "フェーズの終わり（内部結合テスト）")])
    assert PV.approve(twin, "2", "受託側", "人", "2027-11-01") == 0
    C.origins(twin, "2", ["PH-3"])
    assert stops(twin, "PV10.小") == []                                                      # 元を書けば知らせない


def test_残りに見える名前でも_終わった作業は知らせない(twin):   # noqa: F811
    one_left(twin, "棚卸の残り", "作成", NEW)
    assert len(stops(twin, "PV10.小")) == 1
    done(twin, "棚卸の残り")
    assert stops(twin, "PV10.小") == []


def test_足したと記録した作業を_消した元の作業の相手にしない(twin):   # noqa: F811
    """元の作業を計画から消しても、同じ名前で足した物があるために、始めの計画の作業が残っているようには見せない。"""
    send(twin, DESIGN, phase="5")
    assert version(twin, "2027-11-01", why="残った", origin=[C.mark_in(twin, 1, "設計", DESIGN, "作成")]) == [0, 0]
    edit(twin, C.PLAN, lambda p: p["wbs"]["items"][2]["steps"].pop(0))
    mark = C.mark_in(twin, 1, "設計", DESIGN, "作成")
    (old,) = [r for r in PV.judge(twin, AFTER, first=True) if r["approved"] and r["mark"] == mark]
    assert old["at"] == [] and old["why"] == PV.LOST
    assert all_of(twin, "PH-3")["PH-3"]["WBS"] != MET


# ---------------------------------------------------------------- 元の記録が無い、前からの案件
def old_case(root, name="前の仕組みで足した物"):
    """この仕組みの前に、足した作業を含む第 2 版を承認した案件（記録に added が無く、写しにフェーズの番号が無い）。"""
    send(root, name, task="見直し", phase="5", end="2027-11-05")
    assert version(root, "2027-08-27", why="足した") == [0, 0]
    d = C.read(root, PV.FILE)
    for r in d["reviews"]:
        r.pop("added")
    for n in (1, 2):
        rel = PV.copy_path(root, n).relative_to(root)
        C.write(root, rel, {**C.read(root, rel), "phases": [{k: v for k, v in p.items() if k != "id"} for p in C.read(root, rel)["phases"]]})
        next(r for r in d["reviews"] if r["id"] == str(n))["copy_sha"] = PV._digest(PV.copy_path(root, n))
    C.write(root, PV.FILE, d)


def test_元の記録が無い案件は_足した作業が終わるまで未確認で_書き足し方を出す(twin, capsys):   # noqa: F811
    old_case(twin)
    assert all_of(twin, "PH-2", "PH-3") == {"PH-2": UNSURE, "PH-3": UNSURE}
    works, plan, carried = report(twin, "PH-3")
    for x in (works, plan):
        assert "足した作業の元が記録に無い" in x["evidence"] and "1 件" in x["evidence"] and HOW in x["evidence"]
    assert works["left"] == "1 件" and len(carried) == 1
    (msg,) = stops(twin, "PV10.小")
    assert stops(twin) == [] and "origin 2" in msg and "見直し 2" in msg                      # 承認の済んだ案件は止めない
    capsys.readouterr()
    assert PV.main(["origin", "2", "--root", str(twin)]) == 0                                  # 行を置く
    out = capsys.readouterr().out
    assert design(twin) in out and DESIGN in out                                               # 元に書ける前の作業の印も出る
    (x,) = C.read(twin, PV.FILE)["reviews"][1]["added"]
    assert x["from"] == "" and x["phase"] == "実装" and all_of(twin, "PH-3")["PH-3"] == UNSURE
    for value, want in (([design(twin)], LEFT), (["PH-3"], LEFT), (NEW, OK)):
        C.origins(twin, "2", value)
        assert all_of(twin, "PH-3", "PH-2") == {"PH-3": want, "PH-2": OK}, value
    assert PV.main(["origin", "2", "--root", str(twin)]) == 0 and C.read(twin, PV.FILE)["reviews"][1]["added"][0]["from"] == NEW      # 書いた元は変えない
    C.origins(twin, "2", "")
    done(twin, "前の仕組みで足した物")
    assert all_of(twin, "PH-3")["PH-3"] == OK and stops(twin, "PV10.小") == []


def test_見直しを始めていない案件の根拠は_今のまま(twin):   # noqa: F811
    send(twin, f"{DESIGN}（残り）")
    (twin / PV.FILE).rename(twin / "x.yaml")
    plan = C.read(twin, C.PLAN)
    got = PC.assess(twin, plan, plan["master_schedule"]["phases"][1], today=AFTER)["results"]["WBS"]
    assert got[0] == MET and got[1].endswith("計画の見直しを始めていないので、ほかのフェーズへ動かした作業と消した作業は見ていない")


# ---------------------------------------------------------------- 前のレビューで「満たす」に倒れた形
def one_left(root, name, task, value, **fields):
    send(root, name, task=task, **fields)
    start(root)
    C.origins(root, "2", value)


@pytest.mark.parametrize("again", ["（詳細設計の残り）（続き）", "（詳細設計の残り）（残り）", "（詳細設計の続き）", "（詳細設計の残り 2）", "（続き）"])
def test_9_H1_勧めた書き方の残りを承認し_もう一度残しても_どちらのフェーズも満たすと出さない(twin, again):   # noqa: F811
    twice(twin, f"{DESIGN}（詳細設計の残り）", f"{DESIGN}{again}")
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}


@pytest.mark.parametrize("name", [f"{BOTH}（設計の残り）", f"{BOTH}（詳細設計フェーズの残り）", f"{BOTH}（詳細設計からの残り）", f"{BOTH}（詳細設計：残り）", "棚卸（設計の残り）"])
def test_9_H2_元のフェーズを短い名前で書いても_記録の元のとおりになる(tmp_path, name):
    """実装の成果物が「棚卸」だけで、作業の名前はどちらも同じ計画。"""
    root = both(tmp_path, code="棚卸")
    one_left(root, name, BOTH, [design(root)])
    assert all_of(root, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": OK}


@pytest.mark.parametrize("name", ["（設計の残り・実装の残り）", "（設計の残り）（実装の残り）", "（設計）（実装の残り）", "（設計 実装の残り）", "（設計-実装の残り）"])
def test_9_H3_元が_2_つのフェーズなら_並べ方によらず両方に出る(twin, name):   # noqa: F811
    one_left(twin, f"{BOTH}{name}", "作成", ["PH-3", "PH-5"])
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}


@pytest.mark.parametrize("name, task, value, want", [
    (f"{DESIGN}（実装の残り）", "作成", ["PH-5"], {"PH-3": OK, "PH-5": LEFT}),                     # 9-M1 書いたフェーズに、同じ名前の作業が無い
    (f"{DESIGN}（内部結合テストの残り）", "作成", ["PH-3", "PH-5"], {"PH-3": LEFT, "PH-5": LEFT}),
    (f"{DESIGN}（設計の残）", f"{BOTH}（設計の残）", ["PH-3"], {"PH-3": LEFT, "PH-5": OK}),        # 9-M2 「の残」
    ("棚卸の残り", "作成", ["PH-3"], {"PH-3": LEFT, "PH-5": OK})])                                 # 9-M3 末尾を省いた名前
def test_9_M1_から_9_M3_の名前でも_記録の元のとおりになる(twin, name, task, value, want):   # noqa: F811
    one_left(twin, name, task, value)
    assert all_of(twin, "PH-3", "PH-5") == want


def test_7_H1_残りを_2_回送って_成果物の名前が同じでも_満たすと出さない(twin):   # noqa: F811
    twice(twin, f"{DESIGN}（残り）", f"{DESIGN}（続き）")
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}


@pytest.mark.parametrize("end", ["2027-10-15", "2027-10-29"])
def test_8_H1_残りの終わりの日が元と同じか早くても_元を外さない(twin, end):   # noqa: F811
    twice(twin, f"{DESIGN}（残り）", f"{DESIGN}（続き）", end=end, last=end)
    assert all_of(twin, "PH-3", "PH-5") == {"PH-3": LEFT, "PH-5": LEFT}


def test_8_M1_どのフェーズにもある議事録を_1_件足しても_前のフェーズを未確認にしない(tmp_path):
    def minutes(p):
        for n, a, b in (("3", "2027-06-01", "2027-08-27"), ("5", "2027-07-05", "2027-10-29"), ("6", "2027-11-01", "2027-11-26")):
            p["wbs"]["items"].append({**p["wbs"]["items"][2], "phase": n, "task": "会議", "deliverable": "議事録", "start": a, "end": b})
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: (phase_of(p, "PH-6", "内部結合テスト", "6", 4, start="2027-11", end="2027-11"), minutes(p)))
    C.approve_first(root)

    def finish(p):
        for x in p["wbs"]["items"]:
            if x["phase"] != "6":
                x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
        for m in p["milestones"][:4]:
            m["actual"] = m["date"]
    edit(root, C.PLAN, finish)
    one_left(root, "議事録", "会議", NEW)
    assert all_of(root, "PH-3", "PH-5") == {"PH-3": OK, "PH-5": OK}


# ---------------------------------------------------------------- 差の 1 枚と、発注元が読む文
def test_延びた作業は_記録した元から数える(twin):   # noqa: F811
    send(twin, "受入の前の見直し", task="見直し")
    start(twin)
    longer = lambda value: (C.origins(twin, "2", value), rows_of(twin, "2")["延びた作業"])[1]   # noqa: E731
    assert longer([C.mark_in(twin, 1, "実装", CODE, "単体テスト")]) == ["—", "1 件", "実装 1 件。いちばん長い延びは 5 営業日"]
    assert longer(["PH-5"]) == ["—", "1 件", "実装 1 件。いちばん長い延びは 5 営業日"]                        # 元の作業が一覧に無ければ、フェーズの終わりから数える
    assert longer(["PH-3", "PH-5"]) == ["—", "2 件", "設計 1 件・実装 1 件。いちばん長い延びは 50 営業日"]
    assert longer([design(twin), C.mark_in(twin, 1, "実装", CODE, "単体テスト")])[1] == "2 件"
    assert longer(NEW) == ["—", "0 件", "変わらない"]
    edit(twin, C.PLAN, lambda p: p["wbs"]["items"][-1]["steps"][0].update(end="未定"))
    PV.propose(twin, rid="2", today=AFTER)
    assert longer(["PH-5"]) == ["—", "1 件", "実装 1 件。日が決まらなくなった物 1 件"]


def test_元の記録が無い物があれば_延びた作業を_変わらないと言わず_列も理由も増やさない(twin):   # noqa: F811
    old_case(twin)
    row = rows_of(twin, "2")["延びた作業"]
    assert row[:2] == ["—", "0 件"] and "変わらない" not in row[2] and "元が記録に無い作業が 1 件" in row[2]
    assert not any("延びた作業" in m for m in stops(twin, "PV1")) and len(PV.move_rows(twin, "2")[0]) == 4


def test_発注元が読む文に_道具の名前も作り方の語も入らない(twin):   # noqa: F811
    send(twin, "送った物", task="見直し")
    start(twin)
    texts = []
    for value in ("", ["PH-3"]):
        C.origins(twin, "2", value)
        works, plan, carried = report(twin, "PH-3")
        texts += [works["evidence"], plan["evidence"], carried[0]["text"], rows_of(twin, "2")["延びた作業"][2]]
    assert [t for t in texts if PR.forbidden(t) or re.search(r"[a-z]+_[a-z]+|\.py|--|added|from|AI", t)] == []


# ---------------------------------------------------------------- 手引きと雛形のとおりに書けば通る
SCHEMAS = pathlib.Path(PV.__file__).resolve().parents[1] / ".claude/skills/req-docs/references/schemas.md"


def _example():
    """手引きの plan-reviews.yaml の見本にある、足した作業の元の行。"""
    text = SCHEMAS.read_text(encoding="utf-8")
    return next(d for b in re.findall(r"```yaml\n(.*?)```", text[text.index("## plan-reviews.yaml"):], re.S) if "reviews" in (d := yaml.safe_load(b)))["reviews"][0]["added"]


def test_手引きの見本の_3_通りの元を_そのまま書けば_検査を通る(twin, capsys):   # noqa: F811
    rows = _example()
    kinds = ["印" if isinstance(r["from"], list) and re.fullmatch(r"[0-9a-f]{12}(-\d+)?", r["from"][0]) else "フェーズ" if isinstance(r["from"], list) else r["from"] for r in rows]
    assert kinds == ["印", "フェーズ", NEW] and all(list(r) == ["mark", "name", "phase", "from"] for r in rows)
    for r in rows:
        send(twin, r["name"], task="作成")
    start(twin)
    capsys.readouterr()
    assert PV.main(["origin", "2", "--phase", "設計", "--root", str(twin)]) == 0                # 前の作業の印は、この命令の出力から写す
    listed = re.findall(r"印 ([0-9a-f]{12}(?:-\d+)?): 設計", capsys.readouterr().out)
    value = dict(zip((r["name"] for r in rows), ([listed[-1]], [x if x.startswith("PH-") and x != "PH-2" else "PH-3" for x in rows[1]["from"]], rows[2]["from"])))
    C.origins(twin, "2", lambda r: value[r["name"].split("・")[0]])
    assert stops(twin) == [] and all_of(twin, "PH-3")["PH-3"] == LEFT


def test_空の原本から始めても_元を書く欄があり_書けば検査を通る(tmp_path):
    blank = (SCHEMAS.parents[4] / "templates/blank/原本/docs/00-project/plan-reviews.yaml").read_text(encoding="utf-8")
    assert list(yaml.safe_load(blank)["reviews"][0]["added"][0]) == ["mark", "name", "phase", "from"]
    assert all(w in blank for w in ('["3fa9c1d2e4b5"]', "[PH-3]", NEW))                       # 3 通りの書き方の例
    (tmp_path / PV.FILE).parent.mkdir(parents=True)
    (tmp_path / PV.FILE).write_text(blank, encoding="utf-8")
    root = C.make(tmp_path)
    send(root, "送った物", task="見直し", phase="5")
    start(root)
    assert len(stops(root)) == 1
    C.origins(root, "2", ["PH-3"])
    assert stops(root) == [] and C.read(root, PV.FILE)["reviews"][-1]["added"][0]["from"] == ["PH-3"]
