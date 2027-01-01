"""承認した計画と今の計画を 1 件ずつ分けて、「満たす」を証拠があるときだけ出す（tools/plan_review.py の judge と weigh）。

総当たりの表は、起こし方の一覧からでなく、分けの軸（承認した計画・今の計画・状況・終わった日・今の日付・今日）から作る。
組ごとの期待は、決まりの表を手で書いた物（WORKS・STONES）であり、道具の答えを写していない。
"""
import datetime as dt
import itertools

import pytest

import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
from test_plan_review_cases import edit

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
PH = {"id": "PH-2", "name": "要件定義", "start": "2027-03", "end": "2027-05", "wbs": ["2"]}
KINDS = ON_TIME, LATE, OVERDUE, AHEAD, DROPPED, ADDED, UNSURE = (
    "予定どおり終わった", "遅れて終わった", "遅れて終わっていない", "まだ日が来ていない", "承認して外した", "足した作業", "確かめられない")
ANY = "＊"
DUE = {"ある": "2027-05-28", "未定": "未定", "空": ""}
TODAY = {"過ぎた": "2027-06-04", "前": "2027-05-20"}             # 終わりの日から 5 営業日後（線の内）と、終わりの日の前
DONE = {"前": "2027-05-14", "後": "2027-06-02", "先": "2027-07-30", "無し": ""}
ALIVE = ("同じ", "結んだ", "移った")
OPEN = ("途中", "取りやめ")
NO_DATE = ("未定", "空")

# (承認した計画, 今の計画, 状況, 終わった日, 今の日付, 今日) → 分け
WORKS = [
    ("ある", ALIVE, "完了", "前", ANY, ANY, ON_TIME),
    ("ある", ALIVE, "完了", "後", ANY, ANY, LATE),
    ("ある", ALIVE, ANY, "先", ANY, "過ぎた", OVERDUE),             # 先の日の実績は、まだ終わっていない
    ("ある", ALIVE, ANY, "先", "ある", "前", AHEAD),
    ("ある", ALIVE, ANY, "先", NO_DATE, "前", UNSURE),
    ("ある", ALIVE, "完了", "無し", ANY, ANY, UNSURE),              # 完了の印だけで、終わった日が無い
    ("ある", ALIVE, OPEN, ("前", "後"), ANY, ANY, UNSURE),          # 終わった日があるのに、完了でない
    ("ある", ALIVE, OPEN, "無し", ANY, "過ぎた", OVERDUE),
    ("ある", ALIVE, OPEN, "無し", "ある", "前", AHEAD),
    ("ある", ALIVE, OPEN, "無し", NO_DATE, "前", UNSURE),
    (("ある", *NO_DATE), "消えた", ANY, ANY, ANY, ANY, UNSURE),
    (("ある", *NO_DATE), "外した", ANY, ANY, ANY, ANY, DROPPED),
    (NO_DATE, ALIVE, ANY, ANY, ANY, ANY, UNSURE),                   # 承認した計画に日付が無ければ、比べられない
    ("無い", ANY, "完了", ("前", "後", "先"), ANY, ANY, ADDED),
    ("無い", ANY, "完了", "無し", ANY, ANY, UNSURE),
    ("無い", ANY, OPEN, ("前", "後"), ANY, ANY, UNSURE),
    ("無い", ANY, OPEN, ("先", "無し"), ANY, ANY, ADDED),
]
# 区切り。(承認した計画, 今の計画, 済んだ日, 今の日付, 今日) → 分け
STONES = [
    ("ある", ALIVE, "前", ANY, ANY, ON_TIME),
    ("ある", ALIVE, "後", ANY, ANY, LATE),
    ("ある", ALIVE, ("先", "無し"), ANY, "過ぎた", OVERDUE),
    ("ある", ALIVE, ("先", "無し"), "ある", "前", AHEAD),
    ("ある", ALIVE, ("先", "無し"), NO_DATE, "前", UNSURE),
    (("ある", *NO_DATE), "消えた", ANY, ANY, ANY, UNSURE),
    (("ある", *NO_DATE), "外した", ANY, ANY, ANY, DROPPED),
    (NO_DATE, ALIVE, ANY, ANY, ANY, UNSURE),
    ("無い", ANY, ANY, ANY, ANY, ADDED),
]
# 分け → (予定と実績の結果, 作業の条件の結果)。ほかの作業と区切りは、どれも予定どおり終わっている
RESULT = {ON_TIME: (MET, MET), LATE: (MET, MET), OVERDUE: (UNMET, UNMET), AHEAD: (MET, UNMET), DROPPED: (MET, MET)}   # OVERDUE は、終わった割合が線を下回る


def want(table, *at):
    hit = [r[-1] for r in table if all(w == ANY or v == w or isinstance(w, tuple) and v in w for v, w in zip(at, r))]
    assert len(hit) == 1, (at, hit)                                # 表に漏れも重なりも無い
    return hit[0]


def possible(was, now, state, done, date, today):
    if was == "無い" and now != "同じ" or today == "前" and done == "後":
        return False
    return now not in ("消えた", "外した") or (state, done, date) == ("完了", "前", "ある")   # 無い物には、状況も日も無い


CASES = [x for x in itertools.product((*DUE, "無い"), ("同じ", "作業の名前だけ違う", "成果物の名前が違う", "結んだ", "移った", "消えた", "外した"),
                                      ("完了", *OPEN), DONE, DUE, TODAY) if possible(*x)]


def clean(root):
    """要件定義の作業と区切りを、予定どおり終わった形にする。"""
    def change(p):
        for x in p["wbs"]["items"][:2]:
            x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
        p["milestones"][1]["actual"] = "2027-05-28"
    edit(root, C.PLAN, change)
    return root


def approve_change(root, cid="CR-001", decision="承認"):
    C.write(root, C.CHANGES, {"items": [{"id": cid, "title": "範囲を減らす", "decision": decision}]})


@pytest.fixture(scope="module")
def bases(tmp_path_factory):
    """承認した計画の 4 通りずつ（要件 2 か「要件の承認」の終わりの日が、ある・未定・空か、その物が無い）。"""
    out = {}
    for what, was in itertools.product(("作業", "区切り"), (*DUE, "無い")):
        if (what, was) == ("区切り", "ある"):
            out[what, was] = out["作業", was]
            continue
        root = C.make(tmp_path_factory.mktemp("judge"), approved=False)

        def change(p, what=what, was=was):
            rows, key = (p["wbs"]["items"], "end") if what == "作業" else (p["milestones"], "date")
            if was == "無い":
                rows.pop(1)
            else:
                rows[1][key] = DUE[was]
        if was == "無い":   # フェーズの終わりの日は、残る作業が持つ
            edit(root, C.PLAN, lambda p: p["wbs"]["items"][0].update(end="2027-05-28"))
        whole = C.read(root, C.PLAN)
        edit(root, C.PLAN, change)
        C.approve_first(root)
        C.write(root, C.PLAN, whole)
        approve_change(root)
        clean(root)
        if (what, was) == ("作業", "無い"):
            edit(root, C.PLAN, lambda p: p["wbs"]["items"][0].update(actual_end="2027-04-02"))
        out[what, was] = (root, C.read(root, C.PLAN), C.read(root, PV.FILE))
    return out


def mark(rows, name):
    return next(r["mark"] for r in rows if r["name"].startswith(name))


def put(bases, was, change, what="作業"):
    root, plan, record = bases[what, was]
    C.write(root, C.PLAN, plan)
    C.write(root, PV.FILE, record)
    edit(root, C.PLAN, change)
    return root


def results(root, today):
    plan = C.read(root, C.PLAN)
    return PC.assess(root, plan, PH, today=today)["results"]


@pytest.mark.parametrize("was", (*DUE, "無い"))
def test_作業の分けは_軸のどの組でも決まりの表のとおり(bases, was):
    seen = set()
    for case in (c for c in CASES if c[0] == was):
        _, now, state, done, date, when = case
        today = D(TODAY[when])

        def change(p):
            row = p["wbs"]["items"][1]
            row.update(status=state, actual_start="", actual_end=DONE[done], end=DUE[date])
            if now in ("成果物の名前が違う", "結んだ"):
                row["deliverable"] = "要件の決め 2"
            elif now == "作業の名前だけ違う":
                row["task"] = "要件をまとめる"
            elif now == "移った":
                row["phase"] = "3"
            elif now in ("消えた", "外した"):
                p["wbs"]["items"].pop(1)
        root = put(bases, was, change)
        if now == "結んだ":
            rows = PV.judge(root, today)
            assert PV.link(root, {mark([r for r in rows if r["approved"]], "要件 2"): [mark([r for r in rows if not r["approved"]], "要件の決め 2")]}, "PM", "2027-05-10") == 0
        elif now == "外した":
            assert PV.drop(root, [mark(PV.judge(root, today), "要件 2")], "ステアリング会議", "2027-05-10", change="CR-001") == 0
        rows = PV.judge(root, today)
        mine = [r for r in rows if r["what"] == "作業" and r["name"].startswith("要件") and not r["name"].startswith("要件 1")]
        # 名前の違いを、決まりの言い方に直す: 成果物が同じで日付まで同じなら同じ作業、ほかは見つからない
        how = {"作業の名前だけ違う": "同じ" if date == "ある" == was else "消えた", "成果物の名前が違う": "消えた"}.get(now, now)
        kind = want(WORKS, was, how, state, done, date, when)
        got = [r["kind"] for r in mine if was == "無い" or r["approved"]]
        assert got == [kind], case
        assert len(mine) == (2 if how == "消えた" != now else 1), case                # 見つからない作業と、足した作業の両方を数える
        assert len(rows) == 4 + len(C.read(root, C.PLAN)["milestones"]) + (how == "消えた" != now), case   # 和集合の件数と同じ
        first, second = (results(root, today)[k][0] for k in ("予定と実績", "WBS"))
        if kind in RESULT:
            assert (first, second) == RESULT[kind], case
        elif kind == ADDED:
            assert (first, second) == (MET, MET if state == "完了" and done != "先" else UNMET), case
        else:
            assert first == UNKNOWN and (second != MET or state == "完了" and done in ("前", "後")), case
        seen.add(kind)
    assert seen >= ({ADDED, UNSURE} if was == "無い" else {UNSURE, DROPPED} if was != "ある" else set(KINDS) - {ADDED})


@pytest.mark.parametrize("was", (*DUE, "無い"))
def test_区切りの分けも_作業と同じ表で決まる(bases, was):
    for now, done, date, when in itertools.product(("同じ", "名前が違う", "結んだ", "消えた", "外した"), DONE, DUE, TODAY):
        if not possible(was, {"名前が違う": "結んだ"}.get(now, now), "完了", done, date, when):
            continue
        today = D(TODAY[when])

        def change(p):
            m = p["milestones"][1]
            m.update(actual=DONE[done], date=DUE[date])
            if now in ("名前が違う", "結んだ"):
                m["name"] = "要件の完了"
            elif now in ("消えた", "外した"):
                p["milestones"].pop(1)
        root = put(bases, was, change, "区切り")
        rows = PV.judge(root, today)
        if now == "結んだ":
            assert PV.link(root, {mark(rows, "要件の承認"): [mark(rows, "要件の完了")]}, "PM", "2027-05-10") == 0
        elif now == "外した":
            assert PV.drop(root, [mark(rows, "要件の承認")], "ステアリング会議", "2027-05-10", change="CR-001") == 0
        kind = want(STONES, was, "消えた" if now == "名前が違う" else now, done, date, when)
        got = [r["kind"] for r in PV.judge(root, today) if r["what"] == "区切り" and r["name"] in ("要件の承認", "要件の完了") and (was == "無い" or r["approved"])]
        assert got == [kind], (now, done, date, when)
        r = results(root, today)["予定と実績"][0]
        assert r == (UNKNOWN if kind == UNSURE else MET), (now, done, date, when)


def test_関門の承認の日も_区切りの実績になる(bases, monkeypatch):
    import revisions as RV
    root = put(bases, "ある", lambda p: p["milestones"][1].update(actual="", gate="req/v1"))
    kind = lambda: next(r["kind"] for r in PV.judge(root, D("2027-06-04")) if r["name"] == "要件の承認")   # noqa: E731
    assert kind() == OVERDUE
    C.write(root, PC.GATE_LOG, {"gates": [{"version": "req/v1", "date": "2027-05-27"}]})
    assert kind() == OVERDUE                                        # 印の無い記録だけでは、済んだことにしない
    monkeypatch.setattr(RV, "_tag", lambda *a: "req/v1")
    assert kind() == ON_TIME


# ---------------------------------------------------------------- 結果の順
def test_線を越えた証拠があれば_確かめられない物が残っていても満たさない(bases):
    root = put(bases, "ある", lambda p: (p["wbs"]["items"][0].update(actual_end=""), p["milestones"][1].update(actual="2027-07-09")))
    r, why = results(root, D("2027-07-12"))["予定と実績"]
    assert r == UNMET and "要件の承認 30 営業日" in why and "終わった日の記録が無い" in why


def test_1_件でも線を越えたら_フェーズの終わりに間に合っていても満たさない(bases):
    root = put(bases, "ある", lambda p: p["wbs"]["items"][0].update(actual_end="2027-04-16"))   # 2027-04-02 から 10 営業日
    r, why = results(root, D("2027-06-04"))["予定と実績"]
    assert r == UNMET and "要件定義 10 営業日" in why
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][0].update(actual_end="2027-04-15"))
    assert results(root, D("2027-06-04"))["予定と実績"][0] == MET


def test_今の計画が自分で線を越えて後ろへ延びていれば_日が来る前でも満たさない(bases):
    root = put(bases, "ある", lambda p: p["milestones"][2].update(date="2027-09-10"))           # 設計の承認を 10 営業日後ろへ
    r, why = results(root, D("2027-06-04"))["予定と実績"]
    assert r == UNMET and "設計の承認 10 営業日" in why
    root = put(bases, "ある", lambda p: p["wbs"]["items"][2].update(end="2027-09-10"))          # 設計の作業だけを後ろへ
    r, why = results(root, D("2027-06-04"))["予定と実績"]
    assert r == UNMET and "設計 10 営業日" in why


def test_前のフェーズに残った物は_後のフェーズの報告でも隠れない(bases):
    nxt = {"id": "PH-3", "name": "設計", "start": "2027-06", "end": "2027-08", "wbs": ["3"]}
    judge = lambda root: PC.review_results(root, nxt, D("2027-06-04"))["予定と実績"][0]   # noqa: E731
    assert judge(put(bases, "ある", lambda p: None)) == MET
    assert judge(put(bases, "ある", lambda p: p["wbs"]["items"][1].update(actual_end=""))) == UNKNOWN
    assert judge(put(bases, "ある", lambda p: p["wbs"]["items"].pop(1))) == UNKNOWN
    assert judge(put(bases, "未定", lambda p: p["wbs"]["items"][1].update(actual_end=""))) == UNKNOWN      # 承認した計画で日が未定の、前のフェーズの作業
    assert judge(put(bases, "ある", lambda p: p["wbs"]["items"].pop(3))) == MET                 # 先のフェーズの、まだ日の来ていない作業は、そのフェーズで数える


def test_始めの計画を承認した日までの区切りは_後のフェーズでは数えない(bases):
    root = put(bases, "ある", lambda p: None)                       # 「契約」（2027-03-05）には実績を書いていない
    assert results(root, D("2027-06-04"))["予定と実績"][0] == MET
    first = {"id": "PH-1", "name": "提案", "start": "2027-01", "end": "2027-03", "wbs": ["1"]}
    edit(root, C.PLAN, lambda p: p["master_schedule"]["phases"].insert(0, first))
    assert "契約" in PC.review_results(root, first, D("2027-06-04"))["予定と実績"][1]


# ---------------------------------------------------------------- 比べる元が確かでない
def test_比べる作業が無ければ_満たすとは出さない(tmp_path):
    root = C.make(tmp_path, approved=False)
    whole = C.read(root, C.PLAN)
    edit(root, C.PLAN, lambda p: p["wbs"].update(items=[]))
    C.approve_first(root)
    for done in (False, True):
        C.write(root, C.PLAN, whole)
        if done:
            clean(root)
        else:
            edit(root, C.PLAN, lambda p: p["milestones"][1].update(actual="2027-05-28"))
        r, why = results(root, D("2027-07-30"))["予定と実績"]
        assert r == UNKNOWN and "作業が無く、比べられない" in why, done


def test_承認した写しが変わっていれば_満たすとは出さず_指紋を消しても止める(bases):
    root = put(bases, "ある", lambda p: None)
    path, was = PV.copy_path(root, 1), PV.copy_path(root, 1).read_text(encoding="utf-8")
    try:
        path.write_text(was.replace("2027-08-27", "2027-12-24"), encoding="utf-8")
        r, why = results(root, D("2027-06-04"))["予定と実績"]
        assert r == UNKNOWN and "写し" in why
        C.human(root, "1", copy_sha="")
        assert results(root, D("2027-06-04"))["予定と実績"][0] == UNKNOWN
        assert ("error", "PV2") in {(lv, c) for lv, c, _ in PV.check(root, D("2027-06-04"))}
    finally:
        path.write_text(was, encoding="utf-8")


def test_休日は_承認した写しの物で数える(bases):
    days = [{"date": f"2027-06-{i:02d}", "name": "休み"} for i in range(1, 31)]
    change = lambda p: (p["wbs"]["items"][1].update(actual_end="2027-06-25"), p["wbs"].update(holidays=days))   # noqa: E731
    root = put(bases, "ある", change)
    r, why = results(root, D("2027-06-28"))["予定と実績"]
    assert r == UNMET and "要件定義 20 営業日" in why


# ---------------------------------------------------------------- 足した作業・分けて送る
def _rest(p, name="要件 2（残り）", phase="3", **fields):
    p["wbs"]["items"].append({**p["wbs"]["items"][1], "deliverable": name, "phase": phase, "start": "2027-06-01", "end": "2027-08-20",
                              "status": "未着手", "actual_start": "", "actual_end": "", **fields})


@pytest.mark.parametrize("name", ["要件 2（残り）", "要件 2", "要件 2 の残り"])
def test_名前を残して終わらせ_残りを別のフェーズへ足すと_未確認と件数を出す(bases, name):
    root = put(bases, "ある", lambda p: _rest(p, name))
    got = results(root, D("2027-06-04"))
    assert got["予定と実績"][0] == UNKNOWN and "1 件" in got["予定と実績"][1]
    assert got["WBS"][0] == UNKNOWN and "1 件" in got["WBS"][1]
    said = PR._plan(root, PH, got, D("2027-06-04"))[0]
    assert said[0] == UNKNOWN and "1 件" in said[2]


def test_後のフェーズに足した作業は_新しい作業と記録すれば満たすのままで_件数は出る(bases):
    for name in ("返品の画面", "要件 20", "要件 2", "要件 2（残り）"):      # 名前では変わらない
        root = put(bases, "ある", lambda p: _rest(p, name))
        assert results(root, D("2027-06-04"))["予定と実績"][0] == UNKNOWN, name                # 元の記録がまだ無い
        assert PV.propose(root, trigger="変更", reason="足した", today=D("2027-06-04")) == 0
        C.origins(root, "2", "新しい作業")
        got = results(root, D("2027-06-04"))
        assert got["予定と実績"][0] == got["WBS"][0] == MET and "足した 1 件" in got["予定と実績"][1], name


def test_このフェーズに足した作業が終わっていなければ_作業の条件は満たさず_件数を予定と実績の根拠にも書く(bases):
    root = put(bases, "ある", lambda p: _rest(p, "追加の要件", "2", end="2027-05-28"))
    got = results(root, D("2027-06-04"))
    assert got["WBS"][0] == UNMET and "足した 1 件" in got["予定と実績"][1]


def test_足した作業が_承認したフェーズの終わりより後ろへ延びていれば_遅れに数える(bases):
    for fields in ({"end": "2027-06-25"}, {"end": "2027-05-28", "status": "完了", "actual_end": "2027-06-25"}):
        root = put(bases, "ある", lambda p: _rest(p, "追加の要件", "2", **fields))
        r, why = results(root, D("2027-06-28"))["予定と実績"]
        assert r == UNMET and "要件定義" in why


# ---------------------------------------------------------------- フェーズの名前と段
def test_フェーズの名前を変えて作業を移しても_作業の条件に出る(bases):
    def change(p):
        p["wbs"]["items"][1].update(phase="3", status="未着手", actual_start="", actual_end="", end="2027-06-04")
        p["master_schedule"]["phases"][0]["name"] = "要件の整理"
    root = put(bases, "ある", change)
    plan = C.read(root, C.PLAN)
    got = PC.assess(root, plan, plan["master_schedule"]["phases"][0], today=D("2027-06-02"))["results"]
    assert got["WBS"][0] == UNMET and "ほかのフェーズへ移した 1 件" in got["WBS"][1]


def test_段を切り直して_元の名前が残っても_新しいフェーズへ移った作業だけで満たさないとはしない(tmp_path):
    root = C.make(tmp_path, approved=False)
    first = {"phase": "3", "area": "アプリ", "scope": "共通", "task": "基本", "deliverable": "基本", "by": "PM", "steps": [], "start": "2027-06-01", "end": "2027-06-30", "status": "未着手"}
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].insert(2, first))
    C.approve_first(root)
    clean(root)

    def cut(p):
        p["master_schedule"]["phases"].insert(2, {"id": "PH-31", "name": "詳細設計", "start": "2027-07", "end": "2027-08", "wbs": ["4"]})
        p["wbs"]["items"][2].update(status="完了", actual_start="2027-06-01", actual_end="2027-06-30")
        p["wbs"]["items"][3]["phase"] = "4"
    edit(root, C.PLAN, cut)
    plan = C.read(root, C.PLAN)
    r, why = PC.assess(root, plan, plan["master_schedule"]["phases"][1], today=D("2027-07-05"))["results"]["WBS"]
    assert r == UNKNOWN and "1 件" in why                           # 段の切り直しか先送りかは、道具では言い切れない


def test_別のフェーズへ移して終わった作業は_終わっていないと数えない(bases):
    root = put(bases, "ある", lambda p: p["wbs"]["items"][1].update(phase="3"))
    got = results(root, D("2027-06-04"))
    assert got["WBS"][0] == MET and got["予定と実績"][0] == MET


def test_2_つのフェーズに書いた工程は_先のフェーズに入れる(tmp_path):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["master_schedule"]["phases"][1].update(wbs=["2", "3"]))
    C.approve_first(root)
    assert {r["phase"] for r in PV.judge(root, D("2027-04-01")) if r["name"].startswith("要件 ")} == {"要件定義"}


# ---------------------------------------------------------------- 守る性質
def test_満たすと出た案件から_終わった日の記録を_1_件消すと_満たすでなくなる(bases):
    for change in (lambda p: p["wbs"]["items"][0].update(actual_end=""), lambda p: p["wbs"]["items"][1].update(actual_end="")):
        root = put(bases, "ある", lambda p: None)
        assert results(root, D("2027-06-04"))["予定と実績"][0] == MET
        edit(root, C.PLAN, change)
        assert results(root, D("2027-06-04"))["予定と実績"][0] != MET
    root = put(bases, "ある", lambda p: p["milestones"][1].update(actual=""))
    assert results(root, D("2027-07-30"))["予定と実績"][0] != MET    # 区切りは、日を過ぎた日数で数える


@pytest.mark.parametrize("name, change", [
    ("足す", lambda p: _rest(p, "返品の画面")), ("このフェーズに足す", lambda p: _rest(p, "返品の画面", "2")),
    ("消す", lambda p: p["wbs"]["items"].pop(3)), ("移す", lambda p: p["wbs"]["items"][3].update(phase="3"))])
def test_終わっていない作業を足す_消す_移すと_どちらかの条件の字が変わる(bases, name, change):
    root = put(bases, "ある", lambda p: None)
    pair = lambda: [results(root, D("2027-06-04"))[k] for k in ("予定と実績", "WBS")]   # noqa: E731
    was = pair()
    assert was[0][0] == MET
    edit(root, C.PLAN, change)
    assert pair() != was


def test_正しく進んだ案件では_どれも満たす(bases):
    day = D("2027-06-04")
    met = lambda root: {results(root, day)[k][0] for k in ("予定と実績", "WBS")} == {MET}   # noqa: E731
    assert met(put(bases, "ある", lambda p: None))                                                            # 全部予定どおり
    assert met(put(bases, "ある", lambda p: p["wbs"]["items"][1].update(actual_end="2027-06-03")))             # 線の内の遅れ
    assert met(put(bases, "ある", lambda p: p["wbs"]["items"][1].update(task="要件の取りまとめ")))               # 名前を 1 件直した
    root = put(bases, "ある", lambda p: p["wbs"]["items"].pop(1))                                               # 承認した変更で外した
    PV.drop(root, [mark(PV.judge(root, day), "要件 2")], "ステアリング会議", "2027-05-10", change="CR-001")
    assert met(root) and "CR-001" in results(root, day)["予定と実績"][1]
