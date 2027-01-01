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
        self.more = {"moved_phases": [], "renamed_steps": []}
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
        self.reviews.append(review(n, [{"uid": u, "name": "", "phase": "", "from": v} for u, v in added], approved, [x for k in self.more.values() for x in k if x["version"] == n - 1]))

    def _last(self, has):
        """has に当たる物が最後にあった版までで、最後に承認した版の番号（道具が行に書く version と同じ）。"""
        at = max((i for i, c in enumerate(self.copies) if has(c)), default=len(self.copies) - 1)
        return max((r["version"] for r in self.reviews[:at + 1] if r.get("based_on")), default=0)

    def goes(self, uid, to, why=""):
        """無くなったフェーズの行き先を書く。"""
        self.more["moved_phases"].append({"version": self._last(lambda c: uid in {p["uid"] for p in c["phases"]}), "uid": uid, "name": "", "to": to, "why": why})

    def swaps(self, step, to, *works, change=""):
        """替えた手順を書く。"""
        self.more["renamed_steps"].append({"version": self._last(lambda c: step in {s[0] for m in works if m in c["works"] for s in c["works"][m][3]}), "step": step, "works": list(works), "to": to, "change": change})

    def split(self):
        """設計（p-2）を、基本設計（p-a）と詳細設計（p-b。工程 9）に分ける。"""
        def cut(p):
            rows = p["master_schedule"]["phases"]
            old = rows[1]
            rows[1:2] = [{**old, "uid": "p-a", "name": "基本設計"}, {**old, "uid": "p-b", "id": "PH-9", "name": "詳細設計", "wbs": ["9"]}]
            p["schedule"].append({**p["schedule"][1], "wbs": "9", "task": "詳細設計"})
            return p
        self.edit = cut

    def _signed(self):
        """この台では、記録をそろえてから承認した形にする（承認の後に変えた形は、本物の命令の試験で見る）。"""
        for r in self.reviews:
            if "added_sha" in r:
                r["added_sha"] = PV.seal(r.get("added") or [], [x for k in self.more.values() for x in k if x["version"] == r["version"] - 1])

    def works(self, i):
        self._signed()
        got = self.ask(self.reviews, self.copies, self.plan(), DAY, i, self.dropped, self.more)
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
        assert [case.works(i) for i in range(4)] == [DONE, (UNKNOWN, 0), LEFT, DONE]   # 要件定義・方式設計（作業がまだ無い）・設計・実装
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
    assert case.all() == [DONE, MAYBE, LEFT]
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
    case.goes("p-3", ["p-dev"])                                             # 無くなったフェーズの行き先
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
        assert c.works(1) == MAYBE
        works = ask(c.reviews, c.copies, c.plan(), DAY, 1)[0]
        assert "棚卸の画面" in works[2] and "レビュー" in works[2]           # どの行の、どの手順か
        c.version()
    c.dropped = [{"version": 1, "works": ["w-a#レビュー"], "by": "会議", "on": DAY.isoformat(), "change": "CR-001"}]
    assert c.works(1) == DONE


@pytest.mark.parametrize("steps", [[("作る", True), ("レビュー", True)], [("作成", True), ("レビュー", True), ("確かめ", True)], []],
                         ids=["手順の名前を 1 つ直した", "手順を足した", "1 行にまとめた"])
def test_手順を直しても足しても_全部終わっていれば満たす(ask, steps):   # noqa: F811
    """名前を直した手順は、今の名前を記録に書く（日では引き当てない）。"""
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
    if ("作る", True) in steps:
        assert c.works(1)[0] == UNKNOWN
        c.swaps("作成", "作る", "w-a")
    if not steps:                                                          # 終わっていない手順を、分けない完了の 1 行に直したときも同じ
        assert c.works(1)[0] == UNKNOWN
        c.swaps("作成", ONE, "w-a"), c.swaps("レビュー", ONE, "w-a")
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


# ---------------------------------------------------------------- 11 回目の確かめの形: 無くなったフェーズ
@pytest.fixture
def sent(ask):   # noqa: F811
    """設計の終わらない行 w-a を、実装へ移して（元は書かない）第 2 版で承認した計画。"""
    c = Case(ask)
    x = c.put("w-a", 1)
    c.version()
    x["phase"] = "3"
    c.version()
    assert c.stops() == [] and c.all() == [DONE, LEFT, LEFT]
    return c


def test_11_H1_a_分けた段は_行き先の記録が無ければ止まり_書けば移した行が全部の行き先に残る(sent):
    c = sent
    c.split()
    d = c.put("w-d", 1, made="詳細設計書", done=True)
    d["phase"] = "9"
    assert c.works(1)[0] == c.works(2)[0] == UNKNOWN                          # 版を起こす前でも、満たすと出さない
    c.version(("w-d", NEW))
    assert any("設計" in x and "行き先" in x for x in c.stops()) and c.works(1)[0] == UNKNOWN
    c.goes("p-2", ["p-a", "p-b"])
    assert c.stops() == [] and c.all(4) == [DONE, LEFT, LEFT, LEFT]
    finish(next(x for x in c.items if x["uid"] == "w-a"), DAY.isoformat())
    assert c.all(4) == [DONE, DONE, DONE, DONE]


def test_段と一緒に入った行は_入った先だけで見る_分けた後に段の間を移せば_元の段も終わるまで満たさない(ask):   # noqa: F811
    c = Case(ask)
    a, b = c.put("w-a", 1, done=True), c.put("w-b", 1, made="詳細設計書", end=SPANS[3][1].isoformat())
    c.version()
    c.split()
    b["phase"] = "9"
    c.goes("p-2", ["p-a", "p-b"])
    assert c.all(4) == [DONE, DONE, LEFT, DONE]                               # 基本設計は、詳細設計のこれからの行を待たない
    c.version()
    assert c.stops() == [] and c.all(4) == [DONE, DONE, LEFT, DONE]
    x = c.put("w-e", 1, made="基本設計の残り")                                 # 分けた後に、基本設計から詳細設計へ送る
    c.version(("w-e", NEW))
    assert c.works(1) == LEFT
    x["phase"] = "9"
    c.version()
    assert c.stops() == [] and c.works(1) == LEFT and c.works(2) == (UNMET, 2)
    finish(x, DAY.isoformat())
    assert c.works(1) == DONE and a["status"] == "完了"


@pytest.mark.parametrize("away", [False, True], ids=["段と一緒に分けた", "分けた版でほかのフェーズへ送った"])
def test_段と一緒に分けた行も_入った先だけで見て_ほかのフェーズへ送った分は全部の行き先に残る(ask, away):   # noqa: F811
    c = Case(ask)
    c.put("w-a", 1)
    c.version()
    c.items.pop()
    c.split()
    c.goes("p-2", ["p-a", "p-b"])
    c.put("w-1", 1, made="基本設計書", done=True)
    two = c.put("w-2", 1, made="詳細設計書")
    c.put("w-3", 1, made="詳細設計の記録", done=True)["phase"] = "9"
    two["phase"] = "3" if away else "9"
    c.version(("w-1", ["w-a"]), ("w-2", ["w-a"]), ("w-3", NEW))
    assert c.stops() == [] and c.all(4) == ([DONE, LEFT, LEFT, LEFT] if away else [DONE, DONE, LEFT, DONE])
    two["phase"] = "3"                                                        # 詳細設計に入った後に送れば、元の段は詳細設計だけ
    assert c.works(1) == (LEFT if away else DONE) and c.works(2) == c.works(3) == LEFT


@pytest.mark.parametrize("late", [False, True], ids=["同じ版で束ねる", "次の版で束ねる"])
@pytest.mark.parametrize("value", ["", ["p-2"], ["PH-2"]], ids=["b 移しただけ", "c 元をフェーズの印で書いた", "c 元を番号で書いた"])
def test_11_H1_b_c_束ねた段は_行き先で見る(ask, late, value):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1, done=bool(value))
    c.version()
    if value:
        c.put("w-b", 3, made="設計の残り")
        c.version(("w-b", value))
    else:
        x["phase"] = "4"
        if late:
            c.version()

    def join(p):                                                              # 設計を要件定義に束ねる
        rows = p["master_schedule"]["phases"]
        rows[0]["wbs"] = ["1", "2"]
        del rows[1]
        return p
    c.edit = join
    c.version()
    assert c.stops() and c.works(0)[0] == UNKNOWN
    c.goes("p-2", ["PH-1"])                                                   # 人は番号でも書ける
    assert c.stops() == [] and c.all() == [LEFT, DONE, (UNMET, 2)]             # 結合テストには、もとから終わっていない行が 1 つある


def test_行き先は_続けて無くなっても_今のフェーズまでたどり_使えない行き先は止める(sent):
    c = sent
    c.split()
    c.goes("p-2", ["p-a", "p-b"])
    c.version()
    cut = c.edit

    def again(p):                                                             # 基本設計の印が替わった
        p = cut(p)
        p["master_schedule"]["phases"][1]["uid"] = "p-c"
        return p
    c.edit = again
    c.version()
    assert c.stops()
    for bad in (["p-zz"], ["p-a"], "文", ["p-c", "p-zz"], ""):
        c.more["moved_phases"][1:] = []
        c.goes("p-a", bad)
        assert c.stops() and c.works(1)[0] == UNKNOWN, bad
    c.more["moved_phases"][1:] = []
    c.goes("p-a", ["p-c"])
    assert c.stops() == [] and c.all(4) == [DONE, LEFT, LEFT, LEFT]
    c.goes("p-a", ["p-b"])                                                    # 同じフェーズの行が 2 つ
    assert c.stops()


def test_無くしたフェーズは_理由が要り_そこを通った終わっていない作業があれば止める(sent):
    c = sent
    c.edit = lambda p: p["master_schedule"]["phases"].pop(1) and p
    for x in c.items:
        x["phase"] = "1" if x["phase"] == "2" else x["phase"]
    c.goes("p-2", "無くした")
    c.version(approved=False)
    assert any("理由" in x for x in c.stops())
    c.more["moved_phases"][0]["why"] = "設計を別の契約にした"
    assert any("終わっていない" in x for x in c.stops()) and c.works(0)[0] == UNKNOWN
    finish(next(x for x in c.items if x["uid"] == "w-a"), DAY.isoformat())
    assert c.stops() == [] and c.works(0) == DONE


@pytest.mark.parametrize("value", [["p-2"], ["PH-2"]], ids=["フェーズの印", "番号"])
def test_元をフェーズで書いた行は_分けた後にどちらの段へ入れても_全部の行き先に残る(case, value):
    """どちらの段の残りかは、フェーズで書いた元からは決まらない。"""
    x = case.put("w-b", 2, made="設計の残り")
    case.version(("w-b", value))
    case.split()
    case.goes("p-2", ["p-a", "p-b"])
    x["phase"] = "9"
    done = case.put("w-c", 1, made="基本設計書", done=True)
    case.version(("w-c", NEW))
    assert done["status"] == "完了" and case.stops() == [] and case.works(1) == case.works(2) == LEFT


# ---------------------------------------------------------------- 11-H2 手順は名前だけで見分ける
def test_11_H2_終わっていない手順を_日が同じ別の手順に替えても_満たすと出さない(ask):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    _steps(x, ("作成", True), ("発注元のレビュー", False))
    c.version()
    _steps(x, ("作成", True), ("印刷と配布", True))
    assert c.works(1)[0] == UNKNOWN
    c.version()
    assert any("発注元のレビュー" in m for m in c.stops()) and c.works(1)[0] == UNKNOWN
    before = c.works(1)
    c.swaps("発注元のレビュー", "無くした", "w-a")                                # 承認した変更の番号が無い
    assert c.stops() and c.works(1) == before and before[0] == UNKNOWN and not PV._drops(c.ask.root)[0]
    c.more["renamed_steps"][0]["change"] = "CR-001"
    assert c.stops() == [] and c.works(1) == DONE


def test_手順の名前を直した物は_記録すれば同じ手順になり_変更の番号は要らない(ask):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    _steps(x, ("作成", True), ("レビュー", False))
    c.version()
    _steps(x, ("作成", True), ("発注元の確かめ", False))
    c.version()
    c.swaps("レビュー", "ほかの名前", "w-a")                                     # 今の手順に無い名前
    assert c.stops()
    c.more["renamed_steps"][0]["to"] = "発注元の確かめ"
    assert c.stops() == [] and c.all() == [DONE, LEFT, DONE]
    _steps(x, ("作成", True), ("発注元の確かめ", True))
    assert c.all() == [DONE, DONE, DONE]


# ---------------------------------------------------------------- 12 回目の確かめの形: 手順と行き先の書き誤り
ONE = "一括"                                                                  # 手順に分けない行の、手順の名前


def _two(ask, *steps):   # noqa: F811
    c = Case(ask)
    x = c.put("w-a", 1)
    _steps(x, *(steps or (("作成", True), ("客先レビュー", False))))
    c.version()
    return c, x


def _one_row(x, done=True):
    x.update(steps=[], status="完了" if done else "未着手", **({"actual_start": x["start"], "actual_end": x["end"]} if done else {}))


def test_12_H1_無くなった手順の行き先に_前からある手順の名前は書けない(ask):   # noqa: F811
    c, x = _two(ask)
    _steps(x, ("作成", True))
    c.version()
    c.swaps("客先レビュー", "作成", "w-a")
    (why,) = c.stops()
    assert "「作成」" in why and "前からあった" in why and "新しい名前" in why and "無くした" in why and c.works(1)[0] == UNKNOWN
    _steps(x, ("作成", True), ("発注元の確かめ", True))                          # 直した後の、新しい名前なら通る
    c.copies.pop(), c.reviews.pop()
    c.more["renamed_steps"].clear()
    c.version()
    c.swaps("客先レビュー", "発注元の確かめ", "w-a")
    assert c.stops() == [] and c.works(1) == DONE


def test_12_H1_2_つの手順を_新しい名前_1_つにまとめる形は通る(ask):   # noqa: F811
    c, x = _two(ask)
    _steps(x, ("作成と確かめ", False))
    c.version()
    for k in ("作成", "客先レビュー"):
        c.swaps(k, "作成と確かめ", "w-a")
    assert c.stops() == [] and c.works(1)[0] == UNMET
    _steps(x, ("作成と確かめ", True))
    assert c.works(1) == DONE


def test_12_M1_未了の手順を持つ行を_手順なしの完了に直すと_手順の記録を聞く(ask):   # noqa: F811
    c, x = _two(ask)
    _one_row(x)
    assert c.works(1)[0] == UNKNOWN
    c.version()
    assert any("客先レビュー" in m and "作成" not in m.split("」")[0] for m in c.stops()) and c.works(1)[0] == UNKNOWN
    c.swaps("客先レビュー", ONE, "w-a")                                         # 行にまとめたと書く
    assert c.stops() == [] and c.works(1) == DONE
    c.more["renamed_steps"][0].update(to="無くした")
    assert c.stops() and c.works(1)[0] == UNKNOWN
    c.more["renamed_steps"][0].update(change="CR-001")
    assert c.stops() == [] and c.works(1) == DONE


def test_12_M1_終わっていないまま_1_行にまとめた行と_全部終わった後にまとめた行は_聞かない(ask):   # noqa: F811
    c, x = _two(ask)
    _one_row(x, False)
    c.version()
    assert c.stops() == [] and c.works(1)[0] == UNMET
    _one_row(x)                                                            # まとめた行が終われば、終わり
    assert c.works(1) == DONE
    c.version()
    assert c.stops() == [] and c.works(1) == DONE
    c, x = _two(ask, ("作成", True), ("客先レビュー", True))
    _one_row(x)
    c.version()
    assert c.stops() == [] and c.works(1) == DONE


@pytest.mark.parametrize("version", [0, 2, 7])
def test_12_M2_版の番号が合わない行は_使えないと言う(sent, version):
    c = sent
    c.split()
    c.goes("p-2", ["p-a", "p-b"])
    c.version()
    n = c.more["moved_phases"][0]["version"]
    assert c.stops() == []
    c.more["moved_phases"][0]["version"] = n + 5 if version == n else version
    assert any("version" in m and str(n) in m for m in c.stops()) and c.works(1)[0] == UNKNOWN


@pytest.mark.parametrize("version", [0, 2, 7])
def test_12_M2_手順の行も_版の番号が合わなければ使えない(ask, version):   # noqa: F811
    c, x = _two(ask)
    _steps(x, ("作成", True), ("発注元の確かめ", True))
    c.version()
    c.swaps("客先レビュー", "発注元の確かめ", "w-a")
    c.more["renamed_steps"][0]["version"] = version
    assert any("version" in m for m in c.stops()) and c.works(1)[0] == UNKNOWN


# ---------------------------------------------------------------- 11 回目の確かめの形: 本物の命令
@pytest.fixture
def one(tmp_path):
    return C.make(tmp_path)


def _edit(root, f, rel=C.PLAN):
    d = C.read(root, rel)
    f(d)
    C.write(root, rel, d)


def _phases(d):
    return d["master_schedule"]["phases"]


def _propose(root, **more):
    return PV.propose(root, **{"trigger": "変更", "reason": "直した", "today": dt.date(2027, 6, 1)} | more)


def _codes(root):
    return {(lv, c) for lv, c, _ in PV.check(root, dt.date(2027, 6, 2))}


def test_11_H1_d_落ちたフェーズの印は_黙って振り直さず_前の印を候補に出して聞く(one, capsys):
    _edit(one, lambda d: _phases(d)[1].pop("uid"))
    text = (one / C.PLAN).read_bytes()
    for go in (lambda: PV.init(one), lambda: _propose(one)):
        capsys.readouterr()
        assert go() == 1
        said = capsys.readouterr().out
        assert "p-3" in said and "設計" in said and "新しいフェーズ" in said
    (said,) = [m for _, c, m in PV.check(one, dt.date(2027, 6, 2)) if c == "PV11"]
    assert "p-3" in said and (one / C.PLAN).read_bytes() == text
    _edit(one, lambda d: [x.pop("uid", None) for x in _phases(d)])
    capsys.readouterr()
    assert PV.init(one) == 1 and "履歴から戻す" in capsys.readouterr().out
    _edit(one, lambda d: [x.update(uid=u) for x, u in zip(_phases(d), ("p-2", "p-3", "p-5"))])
    assert PV.init(one) == 0


def test_新しいフェーズと書いた行には_道具が印を振る(one):
    _edit(one, lambda d: _phases(d).append({"uid": "新しいフェーズ", "id": "PH-6", "name": "結合テスト", "start": "2027-11", "end": "2027-12", "wbs": ["6"]}))
    assert ("error", "PV11") in _codes(one)
    assert _propose(one) == 0
    uid = _phases(C.read(one, C.PLAN))[-1]["uid"]
    assert uid.startswith("p-") and ("error", "PV11") not in _codes(one)


def test_作業の印が全部落ちたら_振り直さずに_履歴から戻すと言う(one, capsys):
    _edit(one, lambda d: [x.pop("uid") for x in d["wbs"]["items"]])
    assert PV.init(one) == 1 and "履歴から戻す" in capsys.readouterr().out
    assert any("履歴から戻す" in m for _, c, m in PV.check(one, dt.date(2027, 6, 2)) if c == "PV11")


def test_始めの承認の前は_フェーズの印も黙って振る(tmp_path):
    root = C.make(tmp_path, approved=False)
    _edit(root, lambda d: [x.pop("uid") for x in [*_phases(d), *d["wbs"]["items"]]])
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=dt.date(2027, 3, 1)) == 0
    assert all(x["uid"] for x in _phases(C.read(root, C.PLAN)))


def _split(root):
    def cut(d):
        rows = _phases(d)
        rows[1:2] = [{**rows[1], "uid": "p-a", "name": "基本設計"}, {**rows[1], "uid": "p-b", "id": "PH-9", "name": "詳細設計", "wbs": ["9"]}]
        d["schedule"].append({**d["schedule"][1], "wbs": "9", "task": "詳細設計"})
    _edit(root, cut)


def _ready(root, rid, **more):
    """差の理由・ほかの案・契約の要否を書く。"""
    have = next(r for r in C.read(root, PV.FILE)["reviews"] if r["id"] == rid)["notes"]
    have += [{"part": "日程", "item": x} for x in PV._stirred(PV.move_rows(root, rid)) if x not in {n["item"] for n in have}]
    C.human(root, rid, contract_change="不要", alternatives=C.ALTERNATIVES, notes=[{**n, "why": "要る"} for n in have], **more)


def test_行き先と手順の替えの行は_propose_が空で置き_書くまで承認を断り_承認の後に変えれば止める(one, capsys):
    _edit(one, lambda d: [x.update(steps=[{"step": s, "start": x["start"], "end": x["end"]} for s in ("作成", "レビュー")]) for x in d["wbs"]["items"][2:]])
    assert _propose(one) == 0
    _ready(one, "2")
    assert [PV.approve(one, "2", s, "人", "2027-06-01") for s in ("受託側", "発注元")] == [0, 0]
    _split(one)
    _edit(one, lambda d: [x["steps"][1].update(step="確かめ") for x in d["wbs"]["items"][2:]])
    assert _codes(one) >= {("warn", "PV13.小")} and ("error", "PV13") not in _codes(one)     # 案を起こす前は、知らせる
    assert _propose(one) == 0
    d = C.read(one, PV.FILE)
    assert [(x["version"], x["uid"], x["name"], x["to"]) for x in d["moved_phases"]] == [(2, "p-3", "設計", "")]
    (x,) = d["renamed_steps"]                                                 # 手順の名前ごとに 1 行
    assert (x["version"], x["step"], sorted(x["works"]), x["to"]) == (2, "レビュー", ["w-all3", "w-all5"], "")
    _ready(one, "3")
    assert ("error", "PV13") in _codes(one)
    capsys.readouterr()
    assert PV.approve(one, "3", "受託側", "人", "2027-06-02") == 1
    said = capsys.readouterr().out
    assert "moved_phases" in said and "renamed_steps" in said and "p-3" in said
    _edit(one, lambda d: (d["moved_phases"][0].update(to=["p-a", "p-b"]), d["renamed_steps"][0].update(to="確かめ")), PV.FILE)
    assert _propose(one, rid="3") == 0                                        # 写しを取り直しても、書いた物は残る
    d = C.read(one, PV.FILE)
    assert (d["moved_phases"][0]["to"], d["renamed_steps"][0]["to"], len(d["moved_phases"]), len(d["renamed_steps"])) == (["p-a", "p-b"], "確かめ", 1, 1)
    assert not {"PV13", "PV13.小"} & {c for _, c in _codes(one)}
    assert PV.approve(one, "3", "受託側", "人", "2027-06-02") == 0
    _edit(one, lambda d: d["moved_phases"][0].update(to=["p-a"]), PV.FILE)     # 片方の承認の後に書き換える
    capsys.readouterr()
    assert PV.approve(one, "3", "発注元", "人", "2027-06-02") == 1 and "承認の後に" in capsys.readouterr().out
    _edit(one, lambda d: d["moved_phases"][0].update(to=["p-a", "p-b"]), PV.FILE)
    assert PV.approve(one, "3", "発注元", "人", "2027-06-02") == 0
    _edit(one, lambda d: d["moved_phases"][0].update(to=["p-a"]), PV.FILE)
    assert ("error", "PV2") in _codes(one)


def test_差の_1_枚は_分けたフェーズと行き先を_1_行で出し_理由は求めない(one):
    _split(one)
    assert _propose(one) == 0
    row = lambda: [x for x in PV.diff_of(one, "2")["日程"] if x[0] == "分けたフェーズと行き先"]   # noqa: E731
    assert row() == []
    _edit(one, lambda d: d["moved_phases"][0].update(to=["p-a", "p-b"]), PV.FILE)
    assert row() == [["分けたフェーズと行き先", "—", "1 件", "設計 → 基本設計・詳細設計"]]
    assert "分けたフェーズと行き先" not in PV._stirred(PV.move_rows(one, "2"))


def _closing(root, name):
    import phase_close as PC
    p = next(x for x in _phases(C.read(root, C.PLAN)) if x["name"] == name)
    return PC.review_results(root, p, dt.date(2027, 9, 1))["計画の見直し"][0]


def test_11_M1_フェーズの番号を振り直しても_見直しの記録は元のフェーズに付く(real):
    assert [_closing(real, n) for n in ("要件定義", "設計", "実装")] == [UNMET, MET, UNMET]
    C.write(real, C.PHASES, {"phases": [{"id": "PH-4", "name": "設計", "status": "承認済", "approved_on": "2027-08-31"}]})

    def cut(d):
        rows = _phases(d)
        rows[1]["id"], rows[2]["id"] = "PH-4", "PH-5"
        rows.insert(1, {"uid": "p-new", "id": "PH-3", "name": "方式設計", "start": "2027-06", "end": "2027-06", "wbs": ["99"]})
    _edit(real, cut)
    assert [_closing(real, n) for n in ("要件定義", "方式設計", "設計", "実装")] == [UNMET, UNMET, MET, UNMET]
    assert "PV3" not in {c for _, c, _ in PV.check(real, dt.date(2027, 9, 1))}
    C.write(real, C.PHASES, {"phases": [{"id": "PH-3", "name": "方式設計", "status": "承認済", "approved_on": "2027-08-31"}]})
    assert "PV3" in {c for _, c, _ in PV.check(real, dt.date(2027, 9, 1))}


def test_11_M1_終えたフェーズを分けても見直しの記録は両方に付き_前からあるフェーズへ束ねても付けない(real):
    text = (real / C.PLAN).read_bytes()
    _split(real)
    _edit(real, lambda d: d.update(moved_phases=[{"version": 1, "uid": "p-3", "name": "設計", "to": ["p-a", "p-b"], "why": ""}]), PV.FILE)
    assert [_closing(real, n) for n in ("基本設計", "詳細設計", "実装")] == [MET, MET, UNMET]
    (real / C.PLAN).write_bytes(text)
    _edit(real, lambda d: _phases(d).pop(1))
    _edit(real, lambda d: d["moved_phases"][0].update(to=["p-5"]), PV.FILE)
    assert _closing(real, "実装") == UNMET


@pytest.mark.parametrize("what", ["行を戻した", "行を足した", "フェーズを足した"])
def test_11_M2_写しと今の計画で_行かフェーズが違えば_承認を断り_取り直せば通る(one, capsys, what):
    held = []
    if what == "行を戻した":
        _edit(one, lambda d: held.append(d["wbs"]["items"].pop(3)))
    assert _propose(one) == 0
    _edit(one, lambda d: _phases(d).append({**_phases(d)[-1], "uid": "p-x", "id": "PH-8", "name": "総合テスト", "wbs": ["8"]}) if what == "フェーズを足した"
          else d["wbs"]["items"].append({**(held or d["wbs"]["items"])[0], **({} if held else {"uid": "w-x"})}))
    _ready(one, "2")
    capsys.readouterr()
    assert PV.approve(one, "2", "受託側", "人", "2027-06-01") == 1 and "propose --id 2" in capsys.readouterr().out
    assert _propose(one, rid="2") == 0
    C.origins(one, "2", NEW)
    _ready(one, "2")
    assert PV.approve(one, "2", "受託側", "人", "2027-06-01") == 0


def test_11_M3_名前だけでフェーズとつながる工程は_大日程に番号を書かせて止める(one, capsys):
    _edit(one, lambda d: _phases(d)[2].update(wbs=["5.1"]) or d["schedule"][2].update(task="実装"))
    (said,) = [m for lv, c, m in PV.check(one, dt.date(2027, 6, 2)) if (lv, c) == ("error", "PV14")]
    assert "実装" in said and "5" in said and "wbs" in said
    capsys.readouterr()
    assert _propose(one) == 1 and "wbs" in capsys.readouterr().out
    _edit(one, lambda d: _phases(d)[2].update(wbs=["5", "5.1"]))
    assert ("error", "PV14") not in _codes(one) and _propose(one) == 0


def test_どのフェーズにも入らない作業は_件数を知らせるだけで止めない(one, capsys):
    import re
    _edit(one, lambda d: d["wbs"]["items"].extend({**d["wbs"]["items"][3], "uid": f"w-pm{i}", "phase": "13", "deliverable": f"会議 {i}"} for i in range(3)))
    _propose(one)
    capsys.readouterr()
    PV._show(one, dt.date(2027, 6, 2))
    (said,) = [x for x in capsys.readouterr().out.splitlines() if "どのフェーズの完了の条件にも出ない" in x]
    assert re.search(r"3 件", said) and "プロジェクト管理" in said and not said.startswith(("エラー", "警告"))
    assert ("error", "PV14") not in _codes(one)


def test_11_M4_origin_の候補は_成果物の名前が同じ物を先に並べる(real, capsys):
    def many(d):
        rows = d["wbs"]["items"]
        new = rows.pop()
        for i in range(8):
            rows.append({**rows[2], "uid": f"w-many{i}", "deliverable": f"ほかの物 {i}"})
        rows.append({**rows[2], "uid": "w-same", "deliverable": "同じ物"})
        rows.append({**new, "task": rows[2]["task"], "deliverable": "同じ物"})
    _edit(real, many)
    plan = C.read(real, C.PLAN)
    uid = plan["wbs"]["items"][-1]["uid"]
    copy_ = C.read(real, f"{PV.COPIES}/v1.yaml")
    for x in plan["wbs"]["items"]:
        if x["uid"].startswith(("w-many", "w-same")):
            copy_["works"][x["uid"]] = ["p-3", "設計", [x["area"], x["scope"], x["task"], x["deliverable"]], [["一括", x["start"], x["end"], 1]]]
    C.write(real, f"{PV.COPIES}/v1.yaml", copy_)
    _edit(real, lambda d: d["reviews"][0].update(copy_sha=PV._digest(real / PV.COPIES / "v1.yaml")), PV.FILE)
    assert PV.propose(real, rid="2", today=dt.date(2027, 8, 30)) == 0
    capsys.readouterr()
    assert PV.origin(real, "2") == 0
    rows = capsys.readouterr().out.splitlines()
    near = rows[next(i for i, x in enumerate(rows) if f"印 {uid}" in x) + 1]
    assert "候補" in near and near.index("w-same") < near.index("w-many") and "ほか" in near


def test_11_M5_第_1_版の案は_契約の変更の要否だけを書くと言う(tmp_path, capsys):
    root = C.make(tmp_path, approved=False)
    capsys.readouterr()
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=dt.date(2027, 3, 1)) == 0
    said = capsys.readouterr().out
    assert "contract_change" in said and "ほかの案" not in said and "差の理由" not in said


def test_片方の承認の後に元を書き換えた間も_満たすと出さない(real):
    _from(real, [C.read(real, C.PLAN)["wbs"]["items"][2]["uid"]])
    _edit(real, lambda d: finish(d["wbs"]["items"][2]))
    assert PV.propose(real, rid="2", today=dt.date(2027, 8, 30)) == 0
    assert _approve(real, "受託側") == 0
    _from(real, NEW)
    assert PV.weigh(real, dt.date(2027, 9, 20), "PH-3")["works"]["unsure"]
