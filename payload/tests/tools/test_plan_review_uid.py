"""行とフェーズの uid と、見直しの記録だけで、作業の見分けと元のフェーズが決まることを、形ごとに確かめる（tools/plan_review.py）。

名前・番号・日・並びは、答えに関わらない。前に「終わっていない作業を、終わったと出した」形を 1 本ずつ置く。
"""
import copy
import datetime as dt

import pytest

import plan_review as PV
import replan_case as C
from test_plan_review_matrix import MET, START, UNKNOWN, UNMET, ask, copy_of, counted, finish, review, row, whole  # noqa: F401

NEW = "新しい作業"
NAMES = ("要件定義", "設計", "実装", "結合テスト")
SPANS = [(START + dt.timedelta(days=i * 42), START + dt.timedelta(days=i * 42 + 39)) for i in range(4)]
DAY = SPANS[2][1]


class Case:
    """小さな計画。版を重ね、フェーズごとの答えを聞く。"""

    def __init__(self, ask):   # noqa: F811
        self.ask, self.names, self.items, self.copies, self.reviews, self.dropped, self.edit = ask, NAMES, [], [], [], [], lambda p: p
        for i, n in enumerate(NAMES):
            self.put(f"w-base{i}", i, "取りまとめ", f"{n}の記録", done=i < 3)

    def put(self, uid, at, task="画面", made="棚卸の画面", done=False, first=False, end=""):
        x = row(at, task, made, *SPANS[at], uid=uid)
        x["end"] = end or x["end"]
        if done:
            finish(x, min(x["end"], DAY.isoformat()))
        self.items.insert(0 if first else len(self.items), x)
        return x

    def plan(self):
        return self.edit(whole(self.names, SPANS, self.items))

    def version(self, *added, approved=True):
        n = len(self.copies) + 1
        self.copies.append(copy.deepcopy(copy_of(n, self.plan())))
        self.reviews.append(review(n, [{"uid": u, "name": "", "phase": "", "from": v} for u, v in added], approved))

    def works(self, i):
        got = self.ask(self.reviews, self.copies, self.plan(), DAY, i, self.dropped)
        return got[0][0], counted(got[2])

    def all(self, upto=3):
        return [self.works(i) for i in range(upto)]

    def stops(self, n=None):
        self.works(0)
        return PV.unsourced(self.ask.root, str(n or len(self.copies)))


DONE, LEFT, MAYBE = (MET, 0), (UNMET, 1), (UNKNOWN, 1)


@pytest.fixture
def case(ask):   # noqa: F811
    c = Case(ask)
    c.put("w-a", 1, done=True)
    c.version()
    return c


# ---------------------------------------------------------------- 10 回目の確かめの形
@pytest.mark.parametrize("value", [["w-a"], ["p-2"], ["PH-2"]], ids=["行の印", "フェーズの印", "フェーズの番号"])
def test_10_H1_段を足して番号を振り直しても_残りは元のフェーズに付く(case, value):
    case.put("w-b", 3, made="設計の残り")
    case.version(("w-b", value))

    def renumber(p):
        phases = p["master_schedule"]["phases"]
        phases.insert(1, {**phases[1], "uid": "p-new", "name": "方式設計", "wbs": ["9"]})
        for i, x in enumerate(phases, 1):
            x["id"] = f"PH-{i}"
        return p
    case.edit = renumber
    for _ in range(2):                                                     # 新しい版を承認しても、同じ
        assert [case.works(i) for i in range(4)] == [DONE, DONE, LEFT, DONE]       # 要件定義・方式設計・設計・実装
        case.version()


def test_10_H2_終えた行の名前を直して_元の名前を残りに使っても_どちらの元も聞かれ_設計に残る(case):
    case.items[-1]["made"] = "棚卸の画面（前半）"
    case.items[-1]["deliverable"] = "棚卸の画面（前半）"
    case.put("w-b", 3)
    case.version(("w-b", ""), approved=False)
    assert any("w-b" in x for x in case.stops()) and not any("w-a" in x for x in case.stops())
    case.reviews.pop(), case.copies.pop()
    case.version(("w-b", ["w-a"]))
    assert case.stops() == [] and case.all() == [DONE, LEFT, DONE]


def test_10_H2_そのまま次のフェーズへ移した行は_終わるまで元のフェーズを満たさない(ask):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    c.version()
    x.update(phase="4", end=SPANS[3][1].isoformat())
    for _ in range(3):                                                     # 承認の前も、版を重ねた後も
        assert c.all() == [DONE, LEFT, DONE]
        c.version()
        assert c.stops() == []
    finish(x, DAY.isoformat())
    assert c.all() == [DONE, DONE, DONE]


def test_10_H2_終わった行を消し_同じ名前の残りを足しても_移した物とみない(case):
    case.items = [x for x in case.items if x["uid"] != "w-a"]
    case.put("w-b", 3)
    case.version(("w-b", ["PH-3"]))
    assert any("w-a" in x for x in case.stops())                            # 消した行の記録が無い
    assert case.all() == [DONE, (UNKNOWN, 0), LEFT]
    case.dropped = [{"version": 1, "works": ["w-a"], "by": "会議", "on": DAY.isoformat(), "change": "CR-001"}]
    assert case.stops() == [] and case.all() == [DONE, DONE, LEFT]


def test_10_H3_同じ名前で_2_回送り_前にも同じ名前を足しても_行の印で始めまでたどる(case):
    b = case.put("w-b", 2, done=True)
    case.version(("w-b", ["w-a"]))
    case.put("w-c", 3)
    case.put("w-d", 2, first=True, done=True)                               # 同じ名前を、送った元の行の前にも足す
    case.version(("w-c", [b["uid"]]), ("w-d", NEW))
    assert case.stops() == [] and case.all() == [DONE, LEFT, LEFT]


def test_10_H4_名前もフェーズも日も同じ_2_件を並べ替えても_元は入れ替わらない(case):
    b, c = case.put("w-b", 3), case.put("w-c", 3)
    case.version(("w-b", ["w-a"]), ("w-c", NEW))
    assert case.all() == [DONE, LEFT, DONE]
    case.items.remove(b)
    case.items.append(b)
    finish(c, DAY.isoformat())
    assert case.all() == [DONE, LEFT, DONE]
    finish(b, DAY.isoformat())
    assert case.all() == [DONE, DONE, DONE]


def test_10_M2_第_1_版の行にも_元を任意で書ける(ask):   # noqa: F811
    c = Case(ask)
    c.put("w-a", 1, done=True)
    c.put("w-b", 3, made="棚卸の画面（設計の残り）")
    c.version()
    assert c.stops() == [] and c.all() == [DONE, DONE, DONE]                # 書かなくても止めない
    for value in (["w-a"], ["PH-2"]):
        c.reviews[0] = review(1, [{"uid": "w-b", "from": value}])
        assert c.stops() == [] and c.all() == [DONE, LEFT, DONE]
    c.reviews[0] = review(1)
    c.version(("w-b", ["w-a"]))                                             # 始めの計画を承認した後は、次の版の記録に書ける
    assert c.stops() == [] and c.all() == [DONE, LEFT, DONE]


def test_10_M3_無くなったフェーズの所に新しいフェーズを入れて残りを送る計画は_止めない(case):
    case.names = ("要件定義", "設計", "開発", "結合テスト")
    case.edit = lambda p: p["master_schedule"]["phases"][2].update(uid="p-dev") or p
    case.put("w-b", 2, made="設計の残り", end=SPANS[3][1].isoformat())
    case.version(("w-b", ["PH-2"]))
    assert case.stops() == [] and case.all() == [DONE, LEFT, (UNMET, 1)]


# ---------------------------------------------------------------- 9 回目の確かめの形
@pytest.mark.parametrize("again", ["（続き）", "（残り）", "の続き", "（実装の残り 2）"])
def test_9_H1_残りを承認し_もう一度残しても_どちらのフェーズも満たすと出さない(case, again):
    name = "棚卸の画面（設計の残り）"
    case.put("w-b", 2, made=name, done=True)
    case.version(("w-b", ["w-a"]))
    case.put("w-c", 3, made=name + again)
    case.version(("w-c", ["w-b"]))
    assert case.stops() == [] and case.all() == [DONE, LEFT, LEFT]


@pytest.mark.parametrize("made", ["棚卸の画面（設計の残り）", "棚卸の残り（設計フェーズ）", "棚卸の画面（実装の残り）", "別の名前"])
def test_9_H2_フェーズの名前を短く書いても_違う名前を書いても_記録の元のとおり(case, made):
    case.put("w-b", 3, made=made)
    case.version(("w-b", ["w-a"]))
    assert case.stops() == [] and case.all() == [DONE, LEFT, DONE]


@pytest.mark.parametrize("value", [["p-2", "p-3"], ["PH-3", "PH-2"], ["w-a", "w-c"]])
def test_9_H3_元を_2_つ書けば_並べ方によらず両方に残る(case, value):
    case.put("w-c", 2, done=True)
    case.version(("w-c", NEW))
    case.put("w-b", 3, made="棚卸の画面（設計）（実装の残り）")
    case.version(("w-b", value))
    assert case.stops() == [] and case.all() == [DONE, LEFT, LEFT]


# ---------------------------------------------------------------- 印そのもの
def test_違う印は_名前が同じでも違う物で_同じ印は_何を直しても同じ物(case):
    x = case.put("w-b", 3)
    case.version(("w-b", ["w-a"]))
    x.update(area="共通", scope="受注", task="見直し", deliverable="全く別の名前", end=DAY.isoformat())
    assert case.all() == [DONE, LEFT, DONE]
    x["uid"] = "w-z"                                                        # 印が変われば、別の行
    assert case.works(1)[0] == UNKNOWN


@pytest.mark.parametrize("uid", ["", "w-a"], ids=["印が無い", "印が重なる"])
def test_印が無いか重なる行があれば_その行より前のフェーズを満たすと出さず_どの行かを言う(case, uid):
    case.put("w-b", 3, task="写した行")
    case.items[-1]["uid"] = uid
    assert [x[0] for x in case.all()] == [UNKNOWN, UNMET if uid else UNKNOWN, UNKNOWN]
    assert any("写した行" in m for m in PV.uid_errors(case.plan()))


def test_フェーズの印が無いか重なれば_そのフェーズを満たすと出さない(case):
    for uid in ("", "p-1"):
        case.edit = lambda p, uid=uid: p["master_schedule"]["phases"][1].update(uid=uid) or p
        assert case.works(1)[0] != MET and any("設計" in m for m in PV.uid_errors(case.plan()))


# ---------------------------------------------------------------- 行が消えた・手順が消えた
def _steps(x, *steps):
    x["steps"] = [{"step": s, "start": x["start"], "end": x["end"], **({"status": "完了", "actual_start": x["start"], "actual_end": x["end"]} if done else {"status": "未着手"})} for s, done in steps]
    for k in ("status", "actual_start", "actual_end"):
        x.pop(k, None)


def test_終わっていない手順を行から消すと_未確認になり_外した記録で消える(ask):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    _steps(x, ("作成", True), ("レビュー", False))
    c.version()
    assert c.works(1) == LEFT
    _steps(x, ("作成", True))
    for _ in range(3):                                                     # 版を承認しても、消えた手順は忘れない
        assert c.works(1) == (UNKNOWN, 0)
        works = ask(c.reviews, c.copies, c.plan(), DAY, 1)[0]
        assert "棚卸の画面" in works[2] and "レビュー" in works[2]           # どの行の、どの手順か
        c.version()
    c.dropped = [{"version": 1, "works": ["w-a#レビュー"], "by": "会議", "on": DAY.isoformat(), "change": "CR-001"}]
    assert c.works(1) == DONE


@pytest.mark.parametrize("steps", [[("作る", True), ("レビュー", True)], [("作成", True), ("レビュー", True), ("確かめ", True)], []],
                         ids=["手順の名前を 1 つ直した", "手順を足した", "1 行にまとめた"])
def test_手順を直しても足しても_全部終わっていれば満たす(ask, steps):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    _steps(x, ("作成", False), ("レビュー", False))
    x["steps"][0]["end"] = (SPANS[1][1] - dt.timedelta(days=7)).isoformat()
    c.version()
    if steps:
        _steps(x, *steps)
        x["steps"][0]["end"] = (SPANS[1][1] - dt.timedelta(days=7)).isoformat()
    else:
        x["steps"] = []
        finish(x)
    assert c.works(1) == DONE


def test_消した行は_引き継いだ行があれば_その行が終わるまで残り_終われば満たす(ask):   # noqa: F811
    c = Case(ask)
    c.put("w-a", 1)
    c.version()
    c.items.pop()
    b, d = c.put("w-b", 1, made="前半", done=True), c.put("w-d", 3, made="後半")
    c.version(("w-b", ["w-a"]), ("w-d", ["w-a"]))
    assert c.stops() == [] and c.all() == [DONE, LEFT, DONE]
    c.items = [x for x in c.items if x is not d]                            # 引き継いだ先も、記録の無いまま消した
    assert c.works(1)[0] == UNKNOWN
    c.items.append(d)
    finish(d, DAY.isoformat())
    assert c.all() == [DONE, DONE, DONE]


def test_外した後に_また現れて_また消えた行は_前の記録では消えない(ask):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    c.version()
    c.items.remove(x)
    c.dropped = [{"version": 1, "works": ["w-a"], "by": "会議", "on": DAY.isoformat(), "change": "CR-001"}]
    c.version()
    assert c.stops() == [] and c.works(1) == DONE
    c.items.append(x)
    c.version()
    c.items.remove(x)
    c.version()
    assert c.stops() and c.works(1)[0] == UNKNOWN


# ---------------------------------------------------------------- 本物の命令
@pytest.fixture
def real(tmp_path):
    """設計の行が 1 つ残り、実装へ残りを 1 件足した、第 2 版の案まで。"""
    root = C.make(tmp_path)
    plan = C.read(root, C.PLAN)
    left = {**plan["wbs"]["items"][2], "phase": "5", "deliverable": "設計（残り）", "start": "2027-09-01", "end": "2027-10-29"}
    left.pop("uid", None)
    plan["wbs"]["items"].append(left)
    C.write(root, C.PLAN, plan)
    assert PV.propose(root, trigger="フェーズの終わり", refs=["PH-3"], reason="残った", today=dt.date(2027, 8, 30)) == 0
    C.human(root, "2", contract_change="不要", alternatives=C.ALTERNATIVES,
            notes=[{"part": "日程", "item": x, "why": "残った"} for x in ("延びた作業", "足した作業", "フェーズの終わり（実装）", "フェーズの終わり（設計）")])
    return root


def _from(root, value):
    C.origins(root, "2", value)


def _approve(root, side):
    return PV.approve(root, "2", side, "人", "2027-09-01")


def test_10_M1_片方が承認した後に元を書き換えると_もう片方の承認を断る(real, capsys):
    uid = C.read(real, C.PLAN)["wbs"]["items"][2]["uid"]
    _from(real, [uid])
    assert _approve(real, "受託側") == 0
    _from(real, NEW)
    assert _approve(real, "発注元") == 1 and "元" in capsys.readouterr().out


def test_10_M1_承認の後に元を書き換えると_検査が止め_満たすと出さない(real):
    uid = C.read(real, C.PLAN)["wbs"]["items"][2]["uid"]
    _from(real, [uid])
    assert [_approve(real, s) for s in ("受託側", "発注元")] == [0, 0]
    assert "PV2" not in {c for _, c, _ in PV.check(real, dt.date(2027, 9, 1))}
    plan = C.read(real, C.PLAN)
    finish(plan["wbs"]["items"][2])
    C.write(real, C.PLAN, plan)
    works = lambda: PV.weigh(real, dt.date(2027, 9, 20), "PH-3")["works"]   # noqa: E731
    assert works()["moved"] == 1
    _from(real, NEW)
    assert ("error", "PV2") in {(lv, c) for lv, c, _ in PV.check(real, dt.date(2027, 9, 1))}
    assert works()["unsure"] or works()["moved"]
    C.human(real, "2", added_sha="")                                        # 指紋を消しても、気づく
    assert ("error", "PV2") in {(lv, c) for lv, c, _ in PV.check(real, dt.date(2027, 9, 1))} and works()["unsure"]


def test_10_M4_origin_は_足した行ごとに_同じ名前の前の行を候補として並べ_書き込まない(real, capsys):
    plan = C.read(real, C.PLAN)
    old, new = plan["wbs"]["items"][2], plan["wbs"]["items"][-1]
    new["deliverable"] = old["deliverable"]                                 # 同じ名前の残り
    C.write(real, C.PLAN, plan)
    assert PV.propose(real, rid="2", today=dt.date(2027, 8, 30)) == 0
    text = (real / PV.FILE).read_bytes()
    capsys.readouterr()
    assert PV.origin(real, "2") == 0
    out = capsys.readouterr().out
    at = next(ln for ln in out.splitlines() if new["uid"] in ln)
    after = out[out.index(at):].splitlines()
    assert "候補" in after[1] and old["uid"] in after[1]
    assert "この版の番号" in out and (real / PV.FILE).read_bytes() == text
    assert PV.unsourced(real, "2")                                          # 候補は、判定に使わない


def test_足した行が_6_件より多くても_全部の名前を見る道がある(real, capsys):
    plan = C.read(real, C.PLAN)
    for i in range(8):
        plan["wbs"]["items"].append({k: v for k, v in {**plan["wbs"]["items"][-1], "deliverable": f"足した物 {i}"}.items() if k != "uid"})
    C.write(real, C.PLAN, plan)
    assert PV.propose(real, rid="2", today=dt.date(2027, 8, 30)) == 0
    (said,) = [m for lv, c, m in PV.check(real, dt.date(2027, 9, 1)) if c == "PV10"]
    assert "ほか" in said and "origin 2" in said
    capsys.readouterr()
    assert PV.origin(real, "2") == 0
    out = capsys.readouterr().out
    assert all(f"足した物 {i}" in out for i in range(8))


def test_元を書く行を_第_1_版の行にも置ける(tmp_path, capsys):
    root = C.make(tmp_path, approved=False)
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=dt.date(2027, 3, 1)) == 0
    uid = C.read(root, C.PLAN)["wbs"]["items"][3]["uid"]
    assert PV.origin(root, "1", works=[uid]) == 0 and uid in capsys.readouterr().out
    assert [x["uid"] for x in C.read(root, PV.FILE)["reviews"][0]["added"]] == [uid]
    assert PV.origin(root, "1", works=["w-ffffffff"]) == 1


def test_承認の済んだ版には_元を書く行を置かない(real, capsys):
    _from(real, [C.read(real, C.PLAN)["wbs"]["items"][2]["uid"]])
    assert [_approve(real, s) for s in ("受託側", "発注元")] == [0, 0]
    text = (real / PV.FILE).read_bytes()
    assert PV.origin(real, "2", works=[C.read(real, C.PLAN)["wbs"]["items"][3]["uid"]]) == 1
    assert "新しい" in capsys.readouterr().out and (real / PV.FILE).read_bytes() == text


def test_行が記録の無いまま消えた案は_承認できず_検査が止める(real, capsys):
    _from(real, NEW)
    plan = C.read(real, C.PLAN)
    gone = plan["wbs"]["items"].pop(3)
    C.write(real, C.PLAN, plan)
    assert PV.propose(real, rid="2", today=dt.date(2027, 8, 30)) == 0
    assert ("error", "PV12") in {(lv, c) for lv, c, _ in PV.check(real, dt.date(2027, 9, 1))}
    capsys.readouterr()
    assert _approve(real, "受託側") == 1 and gone["uid"] in capsys.readouterr().out
    C.write(real, C.CHANGES, {"items": [{"id": "CR-001", "title": "減らす", "decision": "承認"}]})
    assert PV.drop(real, [gone["uid"]], "会議", "2027-09-01", change="CR-001") == 0
    assert "PV12" not in {c for _, c, _ in PV.check(real, dt.date(2027, 9, 1))} and PV.unsourced(real, "2") == []


def test_同じ印を別の物に使っていれば_知らせるだけ(real):
    plan = C.read(real, C.PLAN)
    plan["wbs"]["items"][0].update(phase="5", task="全く別の作業", deliverable="全く別の物")
    C.write(real, C.PLAN, plan)
    got = {(lv, c): m for lv, c, m in PV.check(real, dt.date(2027, 9, 1))}
    assert plan["wbs"]["items"][0]["uid"] in got["warn", "PV11.小"]


def test_名前で引き当てる道具と命令は_もう無い():
    assert not [x for x in ("_pair", "_renamed_phases", "_join", "_linked", "candidates", "link") if hasattr(PV, x)]
    with pytest.raises(SystemExit):
        PV.main(["link", "--work", "w-a"])
