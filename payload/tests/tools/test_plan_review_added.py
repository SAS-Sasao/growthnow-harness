"""終わっていない分を別の名前で次のフェーズへ送っても隠れないことと、差の 1 枚のフェーズの終わりの日が計画の原本と合うこと（tools/plan_review.py）。

名前は人が自由に書くので、名前の一致だけには頼らない。足した作業は、名前によらず件数とフェーズと理由が差の 1 枚に残る。
"""
import datetime as dt
import re

import pytest
from openpyxl import load_workbook

import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
from test_plan_review_cases import STILL, edit
from test_plan_review_judge import PH, clean, results
from test_plan_review_moves import rows_of, version

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
DAY = D("2027-06-04")
NAME, TASK = "画面詳細設計書（棚卸）", "棚卸の詳細設計"


@pytest.fixture
def one(tmp_path):
    """要件定義のフェーズに、お試し案件と同じ「種類（対象）」の形の名前の作業を持ち、どれも予定どおり終わった PJ。"""
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][1].update(deliverable=NAME, task=TASK, scope="棚卸"))
    C.approve_first(root)
    return clean(root)


def rest(root, name, phase="3", task=TASK, scope="棚卸", end="2027-08-20", **fields):
    """完了にした作業の残りを、別の作業として足す。"""
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].append({
        **p["wbs"]["items"][1], "deliverable": name, "phase": phase, "task": task, "scope": scope, "start": "2027-06-01", "end": end,
        "status": "未着手", "actual_start": "", "actual_end": "", **fields}))


# ---------------------------------------------------------------- 残りの名前の書き方
REVIEWED = [   # レビューで「満たす」になった書き方と、もともと未確認になった書き方
    dict(name="画面詳細設計書（棚卸・残り）"), dict(name="画面詳細設計書（棚卸）（残り）"), dict(name="【残】画面詳細設計書（棚卸）"), dict(name="棚卸の詳細設計の残作業"),
    dict(name="画面詳細設計書（棚卸）の残り", scope="共通"), dict(name="画面詳細設計書 （棚卸）残"), dict(name="画面詳細設計書(棚卸)(残り)"), dict(name="画面詳細設計書（棚卸）の続き"),
    dict(name=NAME, task="棚卸の詳細設計（残り）"), dict(name=NAME, task="残りの作成"), dict(name="画面詳細設計書（棚卸・残り）", task="棚卸の詳細設計（残り）")]
OURS = ["画面詳細設計書（棚卸　残り）", "残り：画面詳細設計書（棚卸）", "画面詳細設計書［棚卸］残作業", "画面詳細設計書「棚卸」続き", "画面詳細設計書（棚卸/残）", "(残作業)画面詳細設計書(棚卸)",
        "画面詳細設計書（棚卸の残り）", "画面詳細設計書（棚卸、続き）", "画面詳細設計書（残り・棚卸）", "画面詳細設計書（棚卸）－残分", "画面詳細設計書（棚卸）_残り", "画面詳細設計書　棚卸　残り",
        "残作業（画面詳細設計書（棚卸））", "画面詳細設計書（棚卸残）", "画面詳細設計書（棚卸・積み残し）", "残りの画面詳細設計書（棚卸）", "画面詳細設計書（棚卸）【続き】", "画面詳細設計書（棚卸・残件）", "画面詳細設計書（残）"]


@pytest.mark.parametrize("how", [*REVIEWED, *[dict(name=x, task="作成") for x in OURS], *[dict(name=x, task="作成", scope="共通") for x in OURS[:3]]],
                         ids=lambda x: "・".join(x.values()))
def test_残りをどう書いて次のフェーズへ足しても_満たすとは出さない(one, how):
    assert {results(one, DAY)[k][0] for k in ("予定と実績", "WBS")} == {MET}
    rest(one, **how)
    got = results(one, DAY)
    for key in ("予定と実績", "WBS"):
        assert got[key][0] == UNKNOWN and "1 件" in got[key][1], key
    assert PR._plan(one, PH, got, DAY)[0][0] == UNKNOWN


@pytest.mark.parametrize("name", ["画面詳細設計書（出庫）", "画面詳細設計書（棚卸差異）", "残高照会の画面", "画面詳細設計書（残高）", "画面詳細設計書（受注残）", "画面詳細設計書（届出の手続き）",
                                  "画面詳細設計書（出庫・残り）", "棚卸のプログラム"])
def test_別の成果物は_残や続きの字があっても同じ物とみなさず_件数だけを出す(one, name):
    rest(one, name, task="作成")
    got = results(one, DAY)
    assert got["予定と実績"][0] == got["WBS"][0] == MET and "足した 1 件（設計 1 件）" in got["予定と実績"][1]


def test_条件の根拠に_どのフェーズへ何件足したかを書く(one):
    rest(one, "棚卸の積み増し", task="作成")
    rest(one, "出庫の積み増し", task="作成")
    rest(one, "棚卸の試し", "5", task="作成", end="2027-10-01")
    got = results(one, DAY)
    assert "足した 3 件（設計 2 件・実装 1 件）" in got["予定と実績"][1]
    assert "足した 3 件（設計 2 件・実装 1 件）" in PR._plan(one, PH, got, DAY)[0][2]


# ---------------------------------------------------------------- 足した作業は、名前によらず紙に残る
@pytest.mark.parametrize("name", ["棚卸の積み増し", "画面詳細設計書（棚卸・残り）", "画面詳細設計書（出庫）"])
def test_足した作業は_名前によらず差に件数が出て_理由が無ければ承認できない(one, name, capsys):
    rest(one, name, task="作成")
    rest(one, "別の物", "5", task="作成", end="2027-10-01")
    capsys.readouterr()
    assert version(one, "2027-06-04") == [1, 1]
    assert "足した作業" in capsys.readouterr().out
    assert rows_of(one, "2")["足した作業"] == ["—", "2 件", "設計 1 件・実装 1 件"]
    assert any(c == "PV1" and "足した作業" in m for _, c, m in PV.check(one, DAY))
    C.human(one, "2", notes=[{**n, "why": "棚卸の画面が残った"} for n in C.read(one, PV.FILE)["reviews"][-1]["notes"]])
    assert [PV.approve(one, "2", s, "人", "2027-06-04") for s in ("受託側", "発注元")] == [0, 0]
    assert rows_of(one, "2")["足した作業"] == ["—", "2 件", "設計 1 件・実装 1 件。棚卸の画面が残った"]      # 承認の後も残る


def test_足した作業の理由が無ければ_写しを取り直した案も承認できない(one, capsys):
    """案を起こした後に作業を足して写しを取り直すと、理由を書く行はまだ無い。"""
    assert version(one, "2027-06-04")[0] == 0
    C.human(one, "2", approved_vendor_by="", approved_vendor_on="", approved_client_by="", approved_client_on="", based_on="", copy_sha="")
    rest(one, "棚卸の積み増し", task="作成")
    assert PV.propose(one, rid="2", today=DAY) == 0
    capsys.readouterr()
    assert PV.approve(one, "2", "受託側", "人", "2027-06-04") == 1 and "足した作業" in capsys.readouterr().out


# ---------------------------------------------------------------- 同じ作業の名前が、2 つのフェーズにある計画
BOTH = "棚卸（画面）"                                       # 作業の名前。設計にも実装にもある
DESIGN, CODE = "棚卸の画面詳細設計書", "棚卸の画面の表示と入力"
AFTER = D("2027-11-01")


def both(tmp_path, design=DESIGN, code=CODE, task=BOTH, until="2027-08-27", more=False, longer=False):
    """設計と実装に同じ名前の作業があり（成果物は違う）、実装まで予定どおり終わった PJ。後ろに内部結合テストのフェーズがある。
    until は設計の終わりの日。more なら、内部結合テストにも同じ名前の作業があり、その後ろに総合テストがある。longer なら、実装に 11 月 12 日まで続く別の作業がある。"""
    root = C.make(tmp_path, approved=False)

    def plan(p):
        phase_of(p, "PH-6", "内部結合テスト", "6", 4, start="2027-11", end="2027-11")
        for i, name, steps in ((2, design, [("作成", "2027-06-01", "2027-07-30"), ("レビュー", "2027-08-02", until)]),
                               (3, code, [("作成", "2027-08-30", "2027-09-30"), ("単体テスト", "2027-10-01", "2027-10-29")])):
            p["wbs"]["items"][i].update(task=task if i == 2 else BOTH, scope="棚卸", deliverable=name, start=steps[0][1], end=steps[-1][2],
                                        steps=[{"step": s, "start": a, "end": b} for s, a, b in steps])
        if longer:
            p["wbs"]["items"].append({**p["wbs"]["items"][3], "task": "出庫（画面）", "scope": "出庫", "deliverable": "出庫の画面の表示と入力", "end": "2027-11-12", "steps": []})
        if more:
            phase_of(p, "PH-8", "総合テスト", "8", 5, start="2027-12", end="2027-12")
            p["wbs"]["items"].append({**p["wbs"]["items"][3], "phase": "6", "deliverable": "棚卸の画面の結合の結果", "start": "2027-11-01", "end": "2027-11-26", "steps": []})
    edit(root, C.PLAN, plan)
    C.approve_first(root)

    def finish(p):
        for it in p["wbs"]["items"]:
            for x in it["steps"] or [it]:
                x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
        for m in p["milestones"][:4]:
            m["actual"] = m["date"]
    edit(root, C.PLAN, finish)
    return root


@pytest.fixture
def twin(tmp_path):
    return both(tmp_path)


def send(root, name, task=BOTH, end="2027-11-05", step="作成", **fields):
    """残りの 1 本を、内部結合テストへ足す。"""
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].append({
        "phase": "6", "area": "アプリ", "scope": "棚卸", "task": task, "deliverable": name, "by": "PM",
        "steps": [{"step": step, "start": "2027-11-01", "end": end}], **fields}))


def closing(root, pid, today=AFTER):
    """フェーズを終えるときの、作業の条件と「予定と実績」の結果。"""
    plan = C.read(root, C.PLAN)
    got = PC.assess(root, plan, next(x for x in plan["master_schedule"]["phases"] if x["id"] == pid), today=today)["results"]
    return {k: got[k][0] for k in ("WBS", "予定と実績")}, got


@pytest.mark.parametrize("step", ["作成", "単体テスト", "残りの作業"])
def test_実装の残りを次へ送っても_同じ作業の名前の設計は変わらず_延びは実装の終わりから数える(twin, step):
    assert closing(twin, "PH-3")[0] == closing(twin, "PH-5")[0] == {"WBS": MET, "予定と実績": MET}
    send(twin, f"{CODE}（残り）", step=step)
    assert closing(twin, "PH-3")[0] == {"WBS": MET, "予定と実績": MET}
    assert closing(twin, "PH-5")[0] == {"WBS": UNKNOWN, "予定と実績": UNKNOWN}
    PV.propose(twin, trigger="変更", reason="残りを送った", today=AFTER)
    rows = rows_of(twin, "2")
    assert rows["延びた作業"] == ["—", "1 件", "実装 1 件。いちばん長い延びは 5 営業日"]
    assert rows["足した作業"] == ["—", "1 件", "内部結合テスト 1 件"]


def test_前の部分だけが同じ短い名前の成果物より_名前の全部が同じ成果物に結ぶ(tmp_path):
    """設計の成果物の名前が「棚卸」だけでも、「棚卸の画面の表示と入力（残り）」は実装の物の残りである。"""
    root = both(tmp_path, "棚卸")
    send(root, f"{CODE}（残り）")
    assert closing(root, "PH-3")[0] == {"WBS": MET, "予定と実績": MET} and closing(root, "PH-5")[0] == {"WBS": UNKNOWN, "予定と実績": UNKNOWN}


def test_作業の名前で書いた残りは_前の部分だけが同じ短い名前の成果物に取られない(tmp_path):
    """実装の成果物の名前が「棚卸」だけでも、「棚卸の詳細設計の残作業」は、作業の名前の全部が同じ設計の残りである。"""
    root = both(tmp_path, code="棚卸", task=TASK)
    send(root, f"{TASK}の残作業", task="作成")
    assert closing(root, "PH-3")[0] == {"WBS": UNKNOWN, "予定と実績": UNKNOWN} and closing(root, "PH-5")[0] == {"WBS": MET, "予定と実績": MET}


OK, UNSURE = {"WBS": MET, "予定と実績": MET}, {"WBS": UNKNOWN, "予定と実績": UNKNOWN}


@pytest.mark.parametrize("name, task", [("残作業", f"{BOTH}の残り"), (f"{BOTH}の残り", "作成"), (f"{BOTH}の残作業", BOTH)])
def test_作業の名前だけで書いた残りは_同じ名前のある前のフェーズのどれも満たすと出さない(twin, name, task):
    """同じ名前の作業は設計（8 月に終わる）と実装（10 月に終わる）にある。"""
    send(twin, name, task=task)
    assert closing(twin, "PH-3")[0] == closing(twin, "PH-5")[0] == UNSURE
    assert version(twin, "2027-11-01") == [1, 1]                                          # 理由が要る
    rows = rows_of(twin, "2")
    assert rows["延びた作業"] == ["—", "0 件", "変わらない"] and rows["足した作業"] == ["—", "1 件", "内部結合テスト 1 件"]


@pytest.mark.parametrize("pid, phase", [("PH-3", "設計"), ("PH-5", "実装")])
@pytest.mark.parametrize("name", ["{0}（{1}の残り）", "{0}（{1}残作業）", "【{1}の続き】{0}"])
def test_元のフェーズを名前に書けば_そのフェーズの残りに決まる(twin, name, pid, phase):
    """発注元に見せる「決め方」が、本当に効くこと。"""
    send(twin, name.format(BOTH, phase), task="作成")
    assert {x: closing(twin, x)[0] for x in ("PH-3", "PH-5")} == {"PH-3": OK, "PH-5": OK} | {pid: UNSURE}
    PV.propose(twin, trigger="変更", reason="残りを送った", today=AFTER)
    assert rows_of(twin, "2")["延びた作業"][2].startswith(f"{phase} 1 件。")


@pytest.mark.parametrize("name, code", [(f"{BOTH}（設計・実装の残り）", UNSURE), (f"{BOTH}（設計と実装の残り）", UNSURE), (f"{BOTH}（調べ・実装の残り）", UNSURE), (f"{DESIGN}（設計・実装の残り）", UNSURE), ("取り決めの確かめ（設計の残り）", OK)])
def test_名前に書いた元のフェーズは_2_つ書いた時も_同じ名前の作業が無い時も_満たすと出さない(twin, name, code):
    send(twin, name, task="作成")
    assert closing(twin, "PH-3")[0] == UNSURE and closing(twin, "PH-5")[0] == code


@pytest.mark.parametrize("again", ["（続き）", "（残り）（残り）", "（残り 2）", "の残作業", "（残り）"])
def test_残りを_2_回送っても_終わっていないフェーズを満たすと出さない(twin, again):
    """設計の残りを実装へ送って第 2 版を承認し、実装でも終わらなかった分を、内部結合テストへ送る。"""
    edit(twin, C.PLAN, lambda p: p["wbs"]["items"].append({
        **p["wbs"]["items"][2], "phase": "5", "deliverable": f"{DESIGN}（残り）", "status": "完了", "start": "2027-08-30", "end": "2027-10-15",
        "steps": [{"step": "作成", "start": "2027-08-30", "end": "2027-10-15", "status": "完了", "actual_start": "2027-08-30", "actual_end": "2027-10-15"}]}))
    assert version(twin, "2027-08-27", why="設計が残った") == [0, 0]
    assert closing(twin, "PH-5")[0] == OK
    send(twin, f"{DESIGN}{again}")
    assert closing(twin, "PH-3")[0] == closing(twin, "PH-5")[0] == UNSURE


@pytest.mark.parametrize("to, end, today, state", [
    ("5", "2027-11-05", "2027-11-01", {"PH-3": UNSURE}),                                # 後のフェーズの物は、まだ始まっていないので元にしない
    ("6", "2027-11-30", "2027-12-01", {"PH-3": UNSURE, "PH-5": UNSURE}),
    ("8", "2027-12-10", "2027-12-01", {"PH-3": UNSURE, "PH-5": UNSURE, "PH-6": UNSURE})])
def test_同じ名前が_3_つのフェーズにあれば_足した先より前のフェーズをどれも満たすと出さない(tmp_path, to, end, today, state):
    root = both(tmp_path, more=True)
    send(root, f"{BOTH}の残作業", task="作成", phase=to, end=end)
    day = D(today)
    assert {k: closing(root, k, day)[0] for k in state} == state
    PV.propose(root, trigger="変更", reason="残りを送った", today=day)
    longer = rows_of(root, "2")["延びた作業"]
    assert longer[2].startswith("設計 1 件。") if len(state) == 1 else longer == ["—", "0 件", "変わらない"]      # 候補が 1 つの時だけ、延びに数える


def test_作業の終わりが前後しても_どちらかに決めない(tmp_path):
    """設計のその作業は実装のその作業より後に終わるが、フェーズとしては実装が後に終わる。"""
    root = both(tmp_path, until="2027-11-05", longer=True)
    send(root, f"{BOTH}の残作業", task="作成", end="2027-11-19")
    PV.propose(root, trigger="変更", reason="残りを送った", today=AFTER)
    assert rows_of(root, "2")["延びた作業"] == ["—", "0 件", "変わらない"]


def test_まだ始まっていない後のフェーズの物を_元とみなさない(tmp_path):
    """同じ名前の作業は実装と内部結合テストにある。実装の中に足した残りは、内部結合テストの物の残りではない。"""
    root = both(tmp_path, task=TASK, more=True)
    send(root, f"{BOTH}の残作業", task="作成", phase="5")
    PV.propose(root, trigger="変更", reason="残りを送った", today=AFTER)
    assert rows_of(root, "2")["延びた作業"] == ["—", "0 件", "変わらない"] and closing(root, "PH-3")[0] == OK


def test_無くなったフェーズの所に新しいフェーズが入れば_どちらも候補に入れる():
    """「実装」を無くして「開発」を入れた計画。名前を直しただけとは言えないので、実装が足した先より前かは分からない。"""
    old, new = ["設計", "実装", "結合"], ["設計", "開発", "結合"]
    works = [{"phase": q, "end": e, "names": ["", "棚卸", BOTH, f"{q}の物", ""]} for q, e in (("設計", "2027-08-27"), ("実装", "2027-10-29"))]
    names = ["", "棚卸", "作成", f"{BOTH}の残作業", ""]
    origin = lambda to, named: PV._origin(names, PV._things(works), to, old, new, named)   # noqa: E731
    assert origin("開発", {}) == ([], {"設計", "実装"})
    assert origin("開発", {"実装": "開発"}) == (works[:1], set())      # 名前を直しただけなら、設計の残り
    assert origin("結合", {}) == ([], {"設計", "実装"})


def report(root, pid, today=AFTER):
    """フェーズ完了の報告に出る、作業の条件・予定と実績・次へ持ち越す物。"""
    if not (root / PC.FILE).exists():
        PC.init(root, False)
    assert PR.write(root, pid, today=today) == 0
    r = next(x for x in C.read(root, PC.FILE)["reports"] if x["id"] == pid)
    of = {x["check"]: x for x in r["conditions"]}
    return of["WBS"], of["予定と実績"], [x for x in r["carried"] if x["ref"] != "IS-01"]      # IS-01 は見本の PJ に初めからある課題


def test_どのフェーズの残りかを決められなければ_候補のフェーズをどれも満たすと出さず_持ち越しにも出す(tmp_path):
    """設計と実装の同じ名前の作業が、同じ日に終わる。"""
    root = both(tmp_path, until="2027-10-29")
    assert all(closing(root, x)[0] == OK for x in ("PH-3", "PH-5"))
    send(root, f"{BOTH}の残作業", task="作成")
    for pid in ("PH-3", "PH-5"):
        works, plan, carried = report(root, pid)
        for x in (works, plan):
            assert x["result"] == UNKNOWN and "設計か実装の、どちらの残りかを決められない作業が 1 件あり、まだ終わっていない" in x["evidence"], pid
        assert "作業の名前に「（設計の残り）」のように元のフェーズを書けば、決まる" in works["evidence"]
        assert len(carried) == 1 and "1 件" in carried[0]["text"] and carried[0]["due"] == "2027-11-05"
    PV.propose(root, trigger="変更", reason="残りを送った", today=AFTER)
    rows = rows_of(root, "2")
    assert rows["延びた作業"] == ["—", "0 件", "変わらない"] and rows["足した作業"] == ["—", "1 件", "内部結合テスト 1 件"]


def _move_code(root):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][3].update(phase="6", steps=[
        {**x, "status": "未着手", "actual_start": "", "actual_end": "", "end": "2027-11-05"} for x in p["wbs"]["items"][3]["steps"]]))


@pytest.mark.parametrize("how, n", [
    (lambda r: None, 0), (lambda r: send(r, "別の成果物", task="別の作業"), 0), (lambda r: send(r, f"{CODE}（残り）"), 1),
    (lambda r: (send(r, f"{CODE}（残り）"), send(r, f"{CODE}（続き）"), send(r, f"{CODE}の残作業", task="作成")), 3), (_move_code, 2)],
    ids=["残り無し", "別の物", "残り 1 本", "残り 3 本", "移した"])
def test_作業の条件と予定と実績と持ち越しは_同じ数を言う(twin, how, n):
    """片方だけが「満たす・0 件」や「無い」になると、終わったと読まれる。"""
    how(twin)
    works, plan, carried = report(twin, "PH-5")
    if not n:
        assert (works["result"], plan["result"], carried) == (MET, MET, [])
        return
    assert works["result"] != MET and f"{n} 件" in works["evidence"] and works["left"] == f"{n} 件"
    assert plan["result"] != MET or "移した 2 件" in plan["evidence"]
    assert len(carried) == 1 and f"作業 {n} 件" in carried[0]["text"] and "内部結合テスト" in carried[0]["text"]
    assert PR.forbidden(carried[0]["text"]) == []


def test_持ち越しの残りの行は_人が書いた欄を残し_件数を今の数で書き直す(twin):
    send(twin, f"{CODE}（残り）")
    report(twin, "PH-5")
    edit(twin, PC.FILE, lambda d: next(x for x in d["reports"][0]["carried"] if x["ref"] != "IS-01").update(otherwise="結合テストの終わりが遅れる"))
    send(twin, f"{CODE}（続き）", end="2027-11-12")
    (row,) = report(twin, "PH-5")[2]
    assert row["otherwise"] == "結合テストの終わりが遅れる" and "作業 2 件" in row["text"] and row["due"] == "2027-11-12"


def test_残りを_2_本に分けて送っても_元の_1_件の延びとして_遅い方から数える(twin):
    send(twin, f"{CODE}（残り）", end="2027-11-12")
    send(twin, f"{CODE}（続き）", end="2027-11-05")
    PV.propose(twin, trigger="変更", reason="残りを送った", today=AFTER)
    assert rows_of(twin, "2")["延びた作業"] == ["—", "1 件", "実装 1 件。いちばん長い延びは 10 営業日"]


# ---------------------------------------------------------------- フェーズの終わりの日は、計画の原本と合う
def truth(root):
    """計画の原本の、フェーズごとの作業のいちばん遅い日（道具の関数を使わずに数える）。"""
    p, out = C.read(root, C.PLAN), {}
    names = {str(no): x["name"] for x in p["master_schedule"]["phases"] for no in x["wbs"]}
    for it in p["wbs"]["items"]:
        q = names[str(it["phase"])]
        out[q] = max(out.get(q, ""), it["end"])
    return out


def phase_of(p, pid, name, no, at, **fields):
    p["master_schedule"]["phases"].insert(at, {"id": pid, "name": name, "start": "2027-09", "end": "2027-10", "wbs": [no], **fields})
    p["schedule"].append({"wbs": no, "task": name, "start": "2027-09-01", "end": "2027-10-29"})


def _move(p):
    p["wbs"]["items"][1].update(phase="3", end="2027-09-24", status="未着手", actual_start="", actual_end="")


def _split(p):
    phase_of(p, "PH-51", "単体テスト", "51", 3)
    it = p["wbs"]["items"][3]
    p["wbs"]["items"].append({**it, "deliverable": "試験の記録", "phase": "5", "end": "2027-09-24"})
    it["phase"] = "51"


def _join(p):
    ms = p["master_schedule"]["phases"]
    ms.pop(2)
    ms[1].update(name="設計と実装", end="2027-10", wbs=["3", "5"])


def _drop_phase(p):
    p["master_schedule"]["phases"].pop(2)
    p["wbs"]["items"][3]["phase"] = "3"


def _all_moved(p):
    for it in p["wbs"]["items"][:2]:
        it["phase"] = "3"


CHANGES = {"次のフェーズへ移す": _move, "フェーズを分ける": _split, "2 つを束ねる": _join, "フェーズを無くす": _drop_phase,
           "延ばす": lambda p: p["wbs"]["items"][2].update(end="2027-09-10"), "早める": lambda p: p["wbs"]["items"][3].update(end="2027-10-22"),
           "遅い作業を足す": lambda p: p["wbs"]["items"].append({**p["wbs"]["items"][2], "deliverable": "追い足し", "end": "2027-09-10"}),
           "いちばん遅い作業を消す": lambda p: p["wbs"]["items"].pop(1)}


@pytest.mark.parametrize("how", CHANGES)
def test_差の_1_枚のフェーズの終わりは_どう動かしても原本の日と合う(one, how):
    was = truth(one)
    edit(one, C.PLAN, CHANGES[how])
    now = truth(one)
    assert PV.propose(one, trigger="変更", reason="組み直した", today=DAY) == 0
    rows = rows_of(one, "2")
    want = {f"フェーズの終わり（{q}）": [was[q], now.get(q, "（無い）")] for q in was if was[q] != now.get(q)}
    want |= {f"増えたフェーズ（{q}）": ["（無い）", now[q]] for q in now if q not in was}
    assert {k: v[:2] for k, v in rows.items() if "フェーズ" in k} == want and want


def test_移した作業は_元と先のフェーズといちばん遅い終わりの日が_1_行に出る(one):
    edit(one, C.PLAN, _move)
    assert version(one, "2027-06-04") == [1, 1]                               # 理由が要る
    assert rows_of(one, "2") == {"フェーズの終わり（要件定義）": ["2027-05-28", "2027-04-02", "8 週間早める"],
                                 "フェーズの終わり（設計）": ["2027-08-27", "2027-09-24", "4 週間遅らせる"],
                                 "延びた作業": ["—", "1 件", "要件定義 1 件。いちばん長い延びは 85 営業日"], "消えた作業": ["—", "0 件", "変わらない"],
                                 "移した作業": ["—", "1 件", "要件定義 → 設計 1 件。いちばん遅い終わりの日は 2027-09-24"]}


def test_終わりの日が違う作業を移したら_いちばん遅い日を出す(one):
    edit(one, C.PLAN, lambda p: [p["wbs"]["items"][i].update(phase="5", end=e, status="未着手", actual_start="", actual_end="") for i, e in ((0, "2027-09-10"), (1, "2027-10-15"))])
    PV.propose(one, trigger="変更", reason="組み直した", today=DAY)
    assert rows_of(one, "2")["移した作業"] == ["—", "2 件", "要件定義 → 実装 2 件。いちばん遅い終わりの日は 2027-10-15"]


def test_増えたフェーズの行は_作業の件数を添える(one):
    edit(one, C.PLAN, _split)
    assert version(one, "2027-06-04") == [1, 1]
    rows = rows_of(one, "2")
    assert rows["増えたフェーズ（単体テスト）"] == ["（無い）", "2027-10-29", "作業 1 件"] and rows["移した作業"][2].startswith("実装 → 単体テスト 1 件。")
    assert [k for k in rows][-3:] == ["足した作業", "移した作業", "増えたフェーズ（単体テスト）"]                                    # 日程の節の終わりに、この順で並ぶ


def test_作業がすべて移ったフェーズは_月を日の動きに見せない(one):
    edit(one, C.PLAN, _all_moved)
    PV.propose(one, trigger="変更", reason="組み直した", today=DAY)
    assert rows_of(one, "2")["フェーズの終わり（要件定義）"] == ["2027-05-28", "2027-05", "作業がすべて無くなった（後は大日程の月）"]


def test_日の決まらない作業を移したら_未定の件数を出す(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][1].update(phase="3", end="未定"))
    PV.propose(one, trigger="変更", reason="組み直した", today=DAY)
    assert rows_of(one, "2")["移した作業"] == ["—", "1 件", "要件定義 → 設計 1 件。終わりの日が決まっていない物 1 件"]


def test_フェーズの名前を直しただけなら_移したとも増えたとも言わない(one):
    edit(one, C.PLAN, lambda p: p["master_schedule"]["phases"][1].update(name="詳しい設計"))
    PV.propose(one, trigger="変更", reason="名前を直した", today=DAY)
    assert [[k, *v] for k, v in rows_of(one, "2").items()] == STILL
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][2].update(end="2027-09-10"))           # 名前を直し、終わりも延ばす
    PV.propose(one, rid="2", today=DAY)
    assert rows_of(one, "2")["フェーズの終わり（設計 → 詳しい設計）"] == ["2027-08-27", "2027-09-10", "2 週間遅らせる"]
    assert not {"移した作業", "足した作業"} & set(rows_of(one, "2"))


def test_足した行は_ほかの行と同じ列で_日程の節の終わりに出る(one):
    edit(one, C.PLAN, _split)
    version(one, "2027-06-04", why="人の手当てに合わせた")
    with C.own_style():
        assert PV.build({"plan-reviews": C.read(one, PV.FILE)}, C.doc("DOC-P21"), one / "x.xlsx", root=one) == []
    ws = load_workbook(one / "x.xlsx")["2.第 2 版の差"]
    rows = [[ws.cell(r, c).value for c in range(2, 7)] for r in range(4, ws.max_row + 1) if str(ws.cell(r, 2).value).startswith("日程 ")]
    flat = [[re.sub(r"\n", "", str(x)) for x in r] for r in rows]
    assert [r[1] for r in flat] == ["フェーズの終わり（実装）", "延びた作業", "消えた作業", "足した作業", "移した作業", "増えたフェーズ（単体テスト）"]
    assert flat[3] == ["日程 4", "足した作業", "—", "1 件", "実装 1 件。人の手当てに合わせた"]
    assert flat[5] == ["日程 6", "増えたフェーズ（単体テスト）", "（無い）", "2027-10-29", "作業 1 件。人の手当てに合わせた"]


# ---------------------------------------------------------------- 小さい直し
def test_写しの指紋は_改行の変換では変わらない(one):
    path = PV.copy_path(one, 1)
    was = path.read_bytes()
    assert b"\r\n" not in was and results(one, DAY)["予定と実績"][0] == MET
    path.write_bytes(was.replace(b"\n", b"\r\n"))
    assert results(one, DAY)["予定と実績"][0] == MET and "PV2" not in {c for _, c, _ in PV.check(one, DAY)}
    path.write_bytes(was.replace(b"2027-08-27", b"2027-12-24"))
    assert "PV2" in {c for _, c, _ in PV.check(one, DAY)}


def test_比の文は_かっこの後に空白を入れない():
    line = {"delay_business_days": 10, "progress_ratio": 0.8}
    text = lambda ratio: PV.over_text({"over": [], "slow": True, "ratio": ratio}, line)[0]   # noqa: E731
    assert text("0.50（見つかった作業だけの比。見つからない 3 件）").startswith("進み具合の比が 0.50（見つかった作業だけの比。見つからない 3 件）で、見直しの線")
    assert text("0.50").startswith("進み具合の比が 0.50 で、見直しの線")


def test_完了の条件の文に_道具の名前が無い():
    assert [k for k, v in PC.CONDITIONS.items() if re.search(r"[a-z]+_[a-z]+|\.py", v)] == []
