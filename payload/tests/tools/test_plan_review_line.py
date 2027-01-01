"""止める線: 版と版の間で無くなった・弱くなった物は、差の 1 枚に出て、理由が書いてあり、双方が承認した形でだけ通る（tools/plan_review.py）。

計画の写しにある物を 1 種類ずつ弱くし、どれも「理由なしでは承認できない → 理由を書けば差の 1 枚に理由が出て通る」ことを見る。
逆の向き（増やす・早める・厳しくする）は、理由が無くても承認できる。
"""
import datetime as dt
import itertools

import pytest

import phase_close as PC
import plan_review as PV
import replan_case as C
from test_plan_review_cases import edit, said

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, _ = PC.RESULTS
TODAY, ON = "2027-09-30", "2027-10-01"
STONE, NAME = 2, "設計の承認"                                                  # 2027-08-27 の区切り。今日までに済んでいない
STONES = "moved_milestones"


@pytest.fixture
def one(tmp_path):
    """設計までの作業は予定どおり終わり、「設計の承認」だけが 2027-08-27 を過ぎて済んでいない案件。線と前提と日付の表も持つ。"""
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: (p.update(dates=[{"what": "保守の期限", "date": "2028-03-31"}], assumptions=["今の機器を使い続ける", "土日は作業しない"]),
                                  p["master_schedule"]["phases"][1].update(gate="spec/v1")))
    C.approve_first(root)

    def done(p):
        for x in p["wbs"]["items"][:3]:
            x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
        p["milestones"][1]["actual"] = "2027-05-28"
    edit(root, C.PLAN, done)
    return root


def propose(root, rid="2", **fields):
    assert PV.propose(root, trigger="変更", reason="見直した", today=D(ON)) == 0
    C.human(root, rid, contract_change="不要", alternatives=[{"plan": "そのまま", "cost_diff": 0, "go_live": "", "why_not": "間に合わない"}], **fields)


def approve(root, rid="2"):
    return [PV.approve(root, rid, side, "人", ON) for side in ("受託側", "発注元")] == [0, 0]


def reason(root, why="発注元の都合で決め直した", rid="2"):
    """道具が置いた理由の行の全部に、理由を書く。区切りの行き先は「無くした」と書く。返すのは、書いた行の数。"""
    d = C.read(root, PV.FILE)
    notes = [n for n in next(r for r in d["reviews"] if r["id"] == rid)["notes"] if not n["why"]]
    stones = [r for r in d.get(STONES) or [] if not r["to"]]
    for n in notes:
        n["why"] = why
    for r in stones:
        r.update(to="無くした", why=why)
    C.write(root, PV.FILE, d)
    return len(notes) + len(stones)


def verdict(root, at=1, today=TODAY):
    plan = C.read(root, C.PLAN)
    return PC.assess(root, plan, plan["master_schedule"]["phases"][at], today=D(today))["results"]["予定と実績"][0]


def sheet(root, rid="2"):
    return [cell for _, body in PV._groups(root, PV.review(root, rid)) for _, cells in body for _, _, texts in cells for cell in texts]


# ---------------------------------------------------------------- 写しにある物を、1 種類ずつ弱くする
def plan(f):
    return lambda root: edit(root, C.PLAN, f)


def est(f):
    return lambda root: edit(root, C.EST, f)


def line(**kw):
    return lambda root: edit(root, PV.FILE, lambda d: d["thresholds"].update(kw))


def _cheaper(e):
    e["items"][1]["effort_days"] /= 2


WEAK = {   # 何を弱くしたか → (直し方, 断る文に出る名前)
    "範囲を減らす": (est(lambda e: e["scope_basis"]["sizes"][0].update(override=3)), "画面"),
    "範囲の単位を消す": (est(lambda e: e["scope_basis"]["sizes"].pop(2)), "帳票"),
    "前提を消す": (plan(lambda p: p["assumptions"].pop()), "前提"),
    "区切りを先へ延ばす": (plan(lambda p: p["milestones"][3].update(date="2027-11-12")), "実装の終わり"),
    "区切りの日を未定にする": (plan(lambda p: p["milestones"][3].update(date="未定")), "実装の終わり"),
    "作業を先へ延ばす": (plan(lambda p: p["wbs"]["items"][3].update(end="2027-11-12")), "延びた作業"),
    "日付の表を先へ延ばす": (plan(lambda p: p["dates"][0].update(date="2028-04-30")), "保守の期限"),
    "日付の表から消す": (plan(lambda p: p.update(dates=[])), "保守の期限"),
    "大日程のゲートを外す": (plan(lambda p: p["master_schedule"]["phases"][1].pop("gate")), "ゲート（設計）"),
    "大日程のゲートを替える": (plan(lambda p: p["master_schedule"]["phases"][1].update(gate="req/v1")), "ゲート（設計）"),
    "大日程の終わりだけを延ばす": (plan(lambda p: p["master_schedule"]["phases"][2].update(end="2027-12")), "大日程の終わり（実装）"),
    "休日を足す": (plan(lambda p: p["wbs"].update(holidays=[{"date": "2027-10-18", "name": "休み"}])), "休日"),
    "遅れの線を緩める": (line(delay_business_days=999), "見直しの線（遅れの営業日）"),
    "比の線を緩める": (line(progress_ratio=0), "見直しの線（進み具合の比）"),
    "知らせる線を緩める": (line(progress_notice=0), "見直しの線（知らせる比）"),
    "知らせる週を延ばす": (line(notice_weeks=50), "見直しの線（知らせる週の数）"),
    "費用を減らす": (est(_cheaper), "設計"),
    "費用の行を消す": (est(lambda e: e["items"].pop(1)), "設計"),
    "人数を減らす": (plan(lambda p: p["staffing"][0].update(count=3)), "実装（いちばん多い月）"),
    "人数の表を消す": (plan(lambda p: p.update(staffing=[])), "実装（いちばん多い月）"),
    "会議を減らす": (plan(lambda p: p["meetings"].pop(1)), "発注元の分科会"),
    "会議の回数を変える": (plan(lambda p: p["meetings"][1].update(frequency="年 1 回")), "発注元の分科会"),
    "リスクを一覧から消す": (lambda root: edit(root, C.RISKS, lambda r: r["items"].pop(0)), "稼働が、今のパッケージの保守の期限"),
    "リスクを低くする": (lambda root: edit(root, C.RISKS, lambda r: r["items"][0].update(likelihood="低")), "稼働が、今のパッケージの保守の期限"),
    "リスクの手当てを消す": (lambda root: edit(root, C.RISKS, lambda r: r["items"][0].update(response="")), "稼働が、今のパッケージの保守の期限"),
    "リスクを別の文に書き替える": (lambda root: edit(root, C.RISKS, lambda r: r["items"][0].update(text="手順書の誤字が残る")), "手順書の誤字が残る"),
    "成果物をやめる": (lambda root: edit(root, "docs/documents.yaml", lambda d: d["documents"].remove(next(x for x in d["documents"] if x["id"] == "DOC-P16"))), "作る成果物の種類"),
}


@pytest.mark.parametrize("what", WEAK)
def test_弱くなった物は_理由が無ければ承認できず_書けば差の_1_枚に理由が出て通る(one, what, capsys):
    change, name = WEAK[what]
    change(one)
    propose(one)
    capsys.readouterr()
    assert not approve(one) and name in capsys.readouterr().out
    assert any(name in m and "理由" in m for *_, m in said(one, TODAY, "PV1"))          # 検査も、承認の前に言う
    assert reason(one) == (2 if what == "作業を先へ延ばす" else 1) and approve(one)      # 人が書くのは、弱くした物ごとに 1 行だけ（作業は、フェーズの終わりも動く）
    cells = sheet(one)
    assert any(name in x for x in cells) and any("発注元の都合で決め直した" in x for x in cells)


@pytest.mark.parametrize("change", [
    est(lambda e: e["scope_basis"]["sizes"][0].update(override=40)), plan(lambda p: p["assumptions"].append("夜は作業しない")),
    plan(lambda p: p["milestones"][3].update(date="2027-10-22")), plan(lambda p: p["dates"][0].update(date="2028-03-01")),
    plan(lambda p: p["milestones"].append({"name": "中間の確かめ", "date": "2027-10-22"})), line(delay_business_days=5, progress_ratio=.9),
    plan(lambda p: p["staffing"][0].update(count=20)), plan(lambda p: p["meetings"].append({"name": "朝会", "frequency": "毎日"})),
    lambda root: edit(root, C.RISKS, lambda r: r["items"][0].update(likelihood="高")),
    lambda root: edit(root, C.RISKS, lambda r: r["items"][0].update(status="完了")),
    plan(lambda p: p["master_schedule"]["phases"][0].update(gate="req/v1")),
], ids=["範囲を増やす", "前提を足す", "区切りを早める", "日付を早める", "区切りを足す", "線を厳しくする", "人を足す", "会議を足す", "リスクを高くする", "リスクが終わった", "ゲートを足す"])
def test_弱くならない直しは_理由が無くても承認できる(one, change):
    change(one)
    propose(one)
    assert approve(one)


def test_金額に出ない工数の変更は_理由を求めるが_差の_1_枚には出さない(one, capsys):
    """工数は客先に出さない数なので、理由は社内の記録にだけ残す。"""
    edit(one, C.EST, lambda e: (e["method"].update(day_rate=2000), [x.update(effort_days=x["effort_days"] / 2) for x in e["items"]]))
    assert {k: PV.current(one)[k] == PV.baseline(one)[k] for k in ("cost", "work")} == {"cost": True, "work": False}
    propose(one)
    capsys.readouterr()
    assert not approve(one) and "工数の合計" in capsys.readouterr().out and reason(one, "手間の見込みを直した") == 1 and approve(one)
    assert not any("工数" in x or "手間の見込み" in x for x in sheet(one))


def test_フェーズを分けただけなら_費用とゲートの理由を重ねて求めない(one):
    def cut(p):
        ph, s = p["master_schedule"]["phases"], p["schedule"]
        old = ph[1]
        ph[1:2] = [{**old, "uid": "", "id": "PH-31", "name": "基本設計", "gate": ""}, {**old, "uid": "", "id": "PH-32", "name": "詳細設計", "wbs": ["31"]}]
        row = next(x for x in s if x["wbs"] == "3")
        row["task"] = "基本設計"
        s.append({**row, "wbs": "31", "task": "詳細設計"})
    edit(one, C.PLAN, cut)
    propose(one)
    d = PV.diff_of(one, "2")
    must = PV.unexplained(one, "2")[0]
    assert any(x[0].startswith("設計") for x in d["費用"]) and not [x for x in must if x[0] == "費用" or "ゲート" in x[1]], (must, d["費用"])


def test_名前を直した物は_差の_1_枚に出る(one):
    """前と後で別の物にすり替えた名前の直しを、人が見つけられるようにする。理由は求めない。"""
    edit(one, C.PLAN, lambda p: (p["master_schedule"]["phases"][2].update(name="作る"), p["wbs"]["items"][3].update(deliverable="別の成果物")))
    propose(one)
    rows = {x[0]: x[3] for x in PV.diff_of(one, "2")["日程"]}
    assert "実装 → 作る" in rows["名前を直したフェーズ"] and "別の成果物" in rows["名前を直した作業"] and approve(one)


def test_終わったリスクと_一覧から消したリスクを分けて出す(one):
    edit(one, C.RISKS, lambda r: (r["items"][1].update(status="完了"), r["items"].pop(0)))
    propose(one)
    assert sorted(x[2] for x in PV.diff_of(one, "2")["リスク"]) == ["（一覧から消えた）", "（終わった）"]


def test_書き替えたリスクは_前の文も差に出す(one):
    edit(one, C.RISKS, lambda r: r["items"][0].update(text="手順書の誤字が残る", likelihood="低"))
    propose(one)
    (x,) = PV.diff_of(one, "2")["リスク"]
    assert "稼働が、今のパッケージの保守の期限" in x[3]


def test_きっかけを契約に書き替えても_第_2_版は理由なしに承認できない(one):
    edit(one, C.PLAN, _stone(date="2027-12-24"))
    propose(one)
    C.human(one, "2", trigger="契約")
    assert not approve(one)


def test_線を緩めても_承認するまでは承認した線で見て_緩めたことを知らせる(one):
    edit(one, C.PLAN, lambda p: p["milestones"][STONE].update(actual="2027-09-24"))        # 20 営業日の遅れ
    assert verdict(one) == UNMET
    line(delay_business_days=999)(one)
    assert verdict(one) == UNMET and any("見直しの線" in m for *_, m in said(one, TODAY, "PV7.小"))
    propose(one)
    reason(one)
    assert verdict(one) == UNMET and approve(one) and verdict(one) == MET


def test_大日程のゲートを外しても_承認するまではゲートの条件が残る(one):
    def gate():
        p = C.read(one, C.PLAN)
        return PC.assess(one, p, p["master_schedule"]["phases"][1], today=D(TODAY))["results"].get("ゲートの記録", ("",))[0]
    assert gate() == UNMET
    edit(one, C.PLAN, lambda p: p["master_schedule"]["phases"][1].pop("gate"))
    assert gate() == UNMET and ("error", "PV7") in {x[:2] for x in said(one, TODAY)}
    propose(one)
    reason(one)
    assert gate() == UNMET and approve(one) and gate() == ""


# ---------------------------------------------------------------- 区切り（12-H2）
def _cut(p):
    p["milestones"].pop(STONE)


def _stone(**kw):
    return lambda p: p["milestones"][STONE].update(kw)


def _swap(p):
    """消して、同じ名前・同じ日の別の区切りを足す（印が落ちた形も同じ）。"""
    p["milestones"][STONE] = {"name": NAME, "date": "2027-08-27"}


WAYS = {"消す": _cut, "名前を直し日も先へ": _stone(name="設計の区切り", date="2027-12-24"), "日だけ先へ": _stone(date="2027-12-24"), "名前だけ": _stone(name="設計の確かめ"),
        "日を未定に": _stone(date="未定"), "日を消す": _stone(date=""), "印を替える": _swap, "消して別の名前で足す": lambda p: p["milestones"].__setitem__(STONE, {"name": "設計の区切り", "date": "2027-12-24"})}


@pytest.mark.parametrize("how", WAYS)
def test_12_H2_済んでいない区切りは_どう直しても理由なしに消えない(one, how, capsys):
    assert verdict(one) == UNMET
    edit(one, C.PLAN, WAYS[how])
    assert verdict(one) in (UNMET, UNKNOWN)
    propose(one)
    capsys.readouterr()
    assert verdict(one) in (UNMET, UNKNOWN) and not approve(one)
    assert NAME in capsys.readouterr().out or how.startswith("名前")
    assert reason(one) == (2 if how in ("印を替える", "消して別の名前で足す") else 1)     # 足した区切りにも、今までどおり理由が要る
    assert verdict(one) in (UNMET, UNKNOWN)                                             # 理由を書いただけで、承認の前に判定から消えない
    assert approve(one)
    assert any("発注元の都合で決め直した" in x for x in sheet(one)) and any(NAME in x for x in sheet(one))
    assert PV.late(one, D(TODAY), first=True)["milestones"] or how in ("消す", "日を未定に", "日を消す", "印を替える", "消して別の名前で足す")


@pytest.mark.parametrize("how, change", {
    "済みの日を先へ": lambda p: p["milestones"][1].update(date="2027-06-30"), "済みの名前": lambda p: p["milestones"][1].update(name="要件の確かめ"),
    "まだの日を前へ": lambda p: p["milestones"][3].update(date="2027-10-22"), "過ぎた日を前へ": _stone(date="2027-08-20"),
}.items())
def test_済みの区切りの直しと_日を前へ動かす直しは_理由が無くても通る(one, how, change):
    edit(one, C.PLAN, change)
    propose(one)
    assert approve(one), how


def test_版の写しを取る前に済んだ区切りは_消しても通る(one):
    propose(one)
    assert approve(one)
    edit(one, C.PLAN, lambda p: p["milestones"].pop(1))
    propose(one, "3")
    assert C.read(one, PV.FILE).get(STONES) in (None, []) and PV.unsourced(one, "3") == []


def test_第_1_版と_見直しを始めていない案件は_区切りを聞かない(tmp_path):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["milestones"].append({"name": "中間", "date": "2027-10-01"}))
    C.approve_first(root)                                                              # 印は道具が振る
    got = PV.copy_of(root, 1)["milestones"]
    assert len({m["uid"] for m in got}) == len(got) == 7 and all(m["uid"].startswith("m-") for m in got)
    (root / PV.FILE).unlink()
    assert PV.check(root, D(TODAY)) == []


def test_消えた区切りの行き先に_足した区切りを書けば_遅れを引き継ぐ(one):
    edit(one, C.PLAN, WAYS["消して別の名前で足す"])
    propose(one)
    new = PV.copy_of(one, 2)["milestones"][STONE]["uid"]
    d = C.read(one, PV.FILE)
    assert [(r["name"], r["version"], r["to"], r["why"]) for r in d[STONES]] == [(NAME, 1, "", "")]
    d[STONES][0].update(to=[new], why="承認の会議を 2 回に分けた")
    C.write(one, PV.FILE, d)
    assert verdict(one) == UNMET and approve(one)
    assert NAME in PV.late(one, D(TODAY), first=True)["milestones"]                        # 始めの計画からの遅れは、行き先の区切りで続けて数える
    edit(one, C.PLAN, _stone(actual="2027-09-24"))
    assert PV.late(one, D(TODAY), first=True, closing="設計")["milestones"][NAME] == 20


@pytest.mark.parametrize("to, why, version", [("m-3", "理由", 1), ("m-nai", "理由", 1), ("m-2", "理由", 1), ("無くした", "", 1), ("無くした", "理由", 2), ("無くした", "理由", 7), (["無くした", "m-3"], "理由", 1)],
                         ids=["前からある区切り", "無い印", "自分自身", "理由なし", "次の版の番号", "無い版の番号", "混ぜた"])
def test_区切りの行き先を誤って書けば_止まる(one, to, why, version):
    edit(one, C.PLAN, _cut)
    propose(one)
    edit(one, PV.FILE, lambda d: d[STONES][0].update(to=to, why=why, version=version))
    assert PV.unsourced(one, "2") and not approve(one) and verdict(one) != MET


def test_無くなった_2_つの区切りが互いを指しても_止まる(one):
    edit(one, C.PLAN, lambda p: p.update(milestones=[m for m in p["milestones"] if m["uid"] not in ("m-2", "m-3")]))
    propose(one)
    edit(one, PV.FILE, lambda d: [r.update(to=[{"m-2": "m-3", "m-3": "m-2"}[r["uid"]]], why="理由") for r in d[STONES]])
    assert len(PV.unsourced(one, "2")) == 2 and not approve(one) and verdict(one) != MET


def test_承認の後に区切りの理由を変えれば_止める(one):
    edit(one, C.PLAN, _cut)
    propose(one)
    reason(one)
    assert approve(one) and not said(one, TODAY, "PV2")
    edit(one, PV.FILE, lambda d: d[STONES][0].update(why="別の理由"))
    assert said(one, TODAY, "PV2")


def test_区切りのゲートを_済んだ版に書き替えても_済んだことにならない(one, monkeypatch):
    import revisions as RV
    monkeypatch.setattr(RV, "_tag", lambda root, name: name if name == "req/v1" else "")
    C.write(one, PC.GATE_LOG, {"gates": [{"version": "req/v1", "date": "2027-05-28"}]})
    edit(one, C.PLAN, _stone(gate="req/v1"))                                       # ゲートの無い区切りに、承認済みの版を付ける
    assert verdict(one) == UNMET
    edit(one, C.PLAN, _stone(gate="spec/v1"))
    propose(one)
    assert not approve(one) and reason(one) == 1 and approve(one) and verdict(one) == UNMET
    edit(one, C.PLAN, _stone(gate="req/v1"))
    assert verdict(one) == UNMET
    propose(one, "3")
    assert not approve(one, "3") and reason(one, rid="3") == 1 and approve(one, "3")


MOVES = list(itertools.product(("同じ", "先へ", "前へ", "未定"), ("同じ", "直す"), ("まだ", "済み"), ("過ぎた", "これから")))


def test_済んでいない区切りの動かし方の総当たりで_理由なしに通るのは弱くならない物だけ(tmp_path):
    root = C.make(tmp_path)
    keep = [C.read(root, f) for f in (C.PLAN, PV.FILE)]
    bad = []
    for day, name, done, when in MOVES:
        C.write(root, C.PLAN, keep[0]), C.write(root, PV.FILE, keep[1])
        i = 1 if when == "過ぎた" else 3
        edit(root, C.PLAN, lambda p: p["milestones"][i].update({"先へ": {"date": "2027-12-24"}, "前へ": {"date": "2027-05-07"}, "未定": {"date": "未定"}}.get(day, {})
                                                               | ({"name": "別の名前"} if name == "直す" else {}) | ({"actual": "2027-05-28"} if done == "済み" else {})))
        propose(root)
        weak = done == "まだ" and (day in ("先へ", "未定") or name == "直す")
        if approve(root) is weak:
            bad.append((day, name, done, when))
    assert bad == []


# ---------------------------------------------------------------- 誤って案内しない（12-M3・M5・軽い 4）
def _closed(root, **fields):
    C.write(root, C.PHASES, {"phases": [{"id": "PH-2", "name": "要件定義", "status": "承認済", "approved_on": "2027-05-28", **fields}]})


def test_12_M3_台帳の名前が計画と違っても_番号が_1_つに決まれば_見直した記録を当てる(one):
    PV.propose(one, trigger="フェーズの終わり", refs=["PH-2"], reason="変えない", keep=True, today=D("2027-05-31"))
    _closed(one, name="要件定義フェーズ")
    assert said(one, TODAY, "PV3") == []


def test_12_M3_番号を振り直していて決まらなければ_名前が違うと言う(one):
    PV.propose(one, trigger="フェーズの終わり", refs=["PH-2"], reason="変えない", keep=True, today=D("2027-05-31"))
    _closed(one, name="要件定義フェーズ")
    edit(one, C.PLAN, lambda p: [x.update(id=n) for x, n in zip(p["master_schedule"]["phases"], ("PH-1", "PH-2", "PH-3"))])
    (msg,) = [m for *_, m in said(one, TODAY, "PV3")]
    assert "名前" in msg and "要件定義フェーズ" in msg and "--keep" not in msg


def test_12_M5_承認が使えないときは_次に何をするかを言う(one, capsys):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(0))
    PV.drop(one, ["w-req1"], "会議", ON, change="")
    PV.drop(one, ["w-req1"], "会議", ON, change="CR-001")
    out = capsys.readouterr().out
    assert out.count("docs/00-project/changes.yaml") == 2 and "承認した人" in out


def test_手順の名前を直したり_行を消したりした計画は_変えないと残せない(one, capsys):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(3))
    assert PV.propose(one, trigger="変更", reason="変えない", keep=True, today=D(ON)) == 1
    assert "--keep" in capsys.readouterr().out
