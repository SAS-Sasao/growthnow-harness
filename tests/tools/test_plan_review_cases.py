"""計画の見直し（tools/plan_review.py）の、運用で起きる場面: 案の取り下げ・同じ名前の区切り・範囲の数が動く時期・計画に無い作業・記録の直し。"""
import collections
import datetime as dt
import re
import shutil

import pytest

import plan_review as PV
import replan_case as C

D = dt.date.fromisoformat


def said(root, today="2027-06-01", code=""):
    return [(lv, c, m) for lv, c, m in PV.check(root, D(today)) if not code or c == code]


def codes(root, today="2027-06-01"):
    return {(lv, c) for lv, c, _ in PV.check(root, D(today))}


def edit(root, rel, change):
    d = C.read(root, rel)
    change(d)
    (C.put if rel == C.PLAN else lambda r, x: C.write(r, rel, x))(root, d)


def stone(root, i, **fields):
    edit(root, C.PLAN, lambda p: p["milestones"][i].update(fields))


def withdraw(root, rid="2", by="開発側の PM", on="2027-06-03", reason="発注元の求めで、稼働の日を直す"):
    return PV.withdraw(root, rid, by, on, reason)


def text(root):
    return (root / PV.FILE).read_text(encoding="utf-8")


def row(root, i=-1):
    return C.read(root, PV.FILE)["reviews"][i]


@pytest.fixture
def one(tmp_path):
    return C.make(tmp_path)


@pytest.fixture
def two(one):
    return C.second(one)


# ---------------------------------------------------------------- 案の取り下げ
def test_片方が承認した後に計画が変わったら_取り下げて新しい案を出す道で進める(two, capsys):
    assert PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-02") == 0
    stone(two, -1, date="2028-01-18")
    old = PV.copy_path(two, 2).read_bytes()
    again = dict(trigger="フェーズの終わり", refs=["PH-2"], reason="稼働の日を直した", today=D("2027-06-03"))
    capsys.readouterr()
    for blocked in (lambda: PV.approve(two, "2", "発注元", "ステアリング会議", "2027-06-04"), lambda: PV.propose(two, rid="2", today=D("2027-06-03")),
                    lambda: PV.propose(two, **again)):
        assert blocked() == 1
        assert "plan_review.py withdraw 2 --by" in capsys.readouterr().out      # 3 つの断りは、どれも実際に通る次の 1 手を言う
    assert withdraw(two) == 0
    assert "propose --trigger フェーズの終わり --ref PH-2" in capsys.readouterr().out
    r = row(two)
    assert (r["withdrawn_by"], r["withdrawn_on"], r["withdrawn_reason"]) == ("開発側の PM", "2027-06-03", "発注元の求めで、稼働の日を直す")
    assert PV.state(r) == "取り下げ" and r["approved_vendor_by"] == "開発側の PM" and PV.copy_path(two, 2).read_bytes() == old   # 記録は残す
    assert PV.propose(two, **again) == 0
    new = row(two)
    assert (new["id"], new["version"]) == ("3", 3)                              # 版の番号は使い回さない
    assert not any(new[k] for k in new if k.startswith(("approved_", "withdrawn_")))   # 前の承認は引き継がない
    C.human(two, "3", notes=[*C.NOTES[:5], {"part": "日程", "item": "稼働", "why": "発注元の休みを避ける"}, *C.NOTES[6:]], alternatives=C.ALTERNATIVES, contract_change="不要")
    for side in ("受託側", "発注元"):
        assert PV.approve(two, "3", side, "人", "2027-06-04") == 0
    assert PV.baseline(two)["version"] == 3 and PV.check(two, D("2027-06-04")) == []


def test_発注元が断った案は_取り下げれば次の案を出せる(two):
    assert withdraw(two, by="ステアリング会議", reason="費用が合わない") == 0
    C.apply_plan(two, False)
    assert PV.propose(two, trigger="範囲か体制の変化", reason="画面を減らした", today=D("2027-06-07")) == 0 and row(two)["version"] == 3


def test_承認を待つ案と取り下げた案が残っていても_金額の違いは止める(two):
    edit(two, C.EST, lambda e: e["items"][2].update(effort_days=e["items"][2]["effort_days"] + 500))
    msg = said(two, code="PV7")
    assert [lv for lv, *_ in msg] == ["error"] and "propose --id 2" in msg[0][2]
    withdraw(two)
    assert ("error", "PV7") in codes(two)
    PV.propose(two, trigger="範囲か体制の変化", reason="実装が増えた", today=D("2027-06-04"))
    assert not {c for _, c in codes(two)} & {"PV7", "PV7.小"}


def test_片方が承認した案と計画が違うときの知らせは_取り下げを案内する(two):
    PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-02")
    stone(two, -1, date="2028-01-18")
    assert "withdraw 2" in next(m for _, c, m in said(two) if c.startswith("PV7"))


@pytest.mark.parametrize("args", [{"by": ""}, {"on": ""}, {"on": "来週"}, {"reason": ""}, {"rid": "9"}])
def test_取り下げは_人と日と理由が無ければ書かない(two, args):
    before = text(two)
    assert withdraw(two, **args) == 1 and text(two) == before


def test_基準になった版と_取り下げた案は_取り下げられず_取り下げた案は承認も締結も取り直しもできない(two, capsys):
    assert withdraw(two, "1") == 1 and "新しい" in capsys.readouterr().out      # 承認が済んだ版は、新しい版で変える
    withdraw(two)
    before = text(two)
    assert withdraw(two) == 1
    assert PV.approve(two, "2", "受託側", "PM", "2027-06-04") == PV.sign(two, "2", "2027-06-11") == PV.propose(two, rid="2", today=C.RAISED) == 1
    assert text(two) == before


def test_取り下げた見直しは_見直した記録に数えない(one):
    C.write(one, C.PHASES, {"phases": [{"id": "PH-2", "name": "要件定義", "status": "承認済", "approved_on": "2027-05-28"}]})
    C.write(one, C.CHANGES, {"items": [{"id": "CR-002", "title": "定期の注文", "impact": {"cost_effect": "有"}, "decision": "承認"}]})
    PV.propose(one, trigger="フェーズの終わり", refs=["PH-2"], changes=["CR-002"], reason="増減なし", keep=True, today=C.REQ_END)
    assert not {c for _, c in codes(one, "2027-05-28")} & {"PV3", "PV4"}
    assert withdraw(one, on="2027-05-28") == 0
    assert {c for _, c in codes(one, "2027-05-28")} >= {"PV3", "PV4"}


def test_始めの計画の案を取り下げたら_もう一度契約の案を出せる(tmp_path):
    root = C.make(tmp_path, approved=False)
    PV.propose(root, trigger="契約", reason="始めの計画", today=D("2027-03-01"))
    withdraw(root, "1", on="2027-03-02")
    assert PV.propose(root, trigger="契約", reason="金額を直した", today=D("2027-03-03")) == 0 and row(root)["version"] == 2


def test_取り下げを手で書いた記録は_書き方を案内し_欠けを知らせる(two):
    C.human(two, "2", result="却下")
    assert any("withdraw" in m for _, c, m in said(two) if c == "PV1")
    C.human(two, "2", result="見直す", withdrawn_on="2027-06-03")
    assert any("取り下げ" in m for _, c, m in said(two) if c == "PV1")


def test_任せている間は_取り下げを道具が断る(two, monkeypatch):
    before = text(two)
    monkeypatch.setattr(PV.LA, "unattended", lambda root: True)
    cmd = ["withdraw", "2", "--by", "PM", "--on", "2027-06-03", "--reason", "x", "--root", str(two)]
    assert PV.main(cmd) == 1 and text(two) == before
    monkeypatch.setattr(PV.LA, "unattended", lambda root: False)
    assert PV.main(cmd) == 0 and PV.state(row(two)) == "取り下げ"


# ---------------------------------------------------------------- 差の組
STILL = [["延びた作業", "—", "0 件", "変わらない"], ["消えた作業", "—", "0 件", "変わらない"]]      # 作業が動いていないときの行


def test_同じ名前の区切りが_2_つあっても_それぞれの動きが差に出る(tmp_path):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["milestones"].extend([{"name": "中間報告", "date": "2027-07-09"}, {"name": "中間報告", "date": "2027-11-05"}]))
    C.approve_first(root)
    assert PV.late(root, D("2027-04-01"))["milestones"] == {}
    stone(root, -2, date="2027-08-06")
    PV.propose(root, trigger="遅れ", reason="回答待ち", today=D("2027-04-01"))
    assert [x[:3] for x in PV.diff_of(root, "2")["日程"]] == [["中間報告", "2027-07-09", "2027-08-06"], ["延びた作業", "—", "0 件"], ["消えた作業", "—", "0 件"]]
    assert PV.late(root, D("2027-04-01"))["milestones"] == {"中間報告": 20}


def test_やめた区切りとチームと会議は_差に残る(two):
    def drop(p):
        p["milestones"] = [m for m in p["milestones"] if m["name"] != "実装の終わり"]
        p["staffing"] = [{"team": "移行", "count": 2, "side": "開発側"}]
        p["meetings"] = p["meetings"][:1]
    edit(two, C.PLAN, drop)
    PV.propose(two, rid="2", today=C.RAISED)
    d = PV.diff_of(two, "2")
    assert ["実装の終わり", "2027-10-29", "（無い）"] in [x[:3] for x in d["日程"]] and "やめた区切り" in str(d["日程"])
    assert ["実装（いちばん多い月）", "14 名", "（無い）"] in [x[:3] for x in d["体制"]] and "やめたチーム" in str(d["体制"])
    assert ["発注元の分科会", "月 2 回", "（無い）"] in [x[:3] for x in d["体制"]] and "やめた会議" in str(d["体制"])


def test_費用が減る差と_早める日程の言い方(one):
    edit(one, C.EST, lambda e: e["items"][2].update(effort_days=30122))
    stone(one, 3, date="2027-10-22")
    PV.propose(one, trigger="範囲か体制の変化", reason="減らした", today=D("2027-04-01"))
    d = PV.diff_of(one, "2")
    assert ["実装", "31,122", "30,122", "-1,000"] in d["費用"] and d["費用"][-1][3] == "-1,000"
    assert d["日程"][0][3].startswith("1 週間早める")


def test_同じ名前の工程は_1_行に合わせる(one):
    edit(one, C.PLAN, lambda p: p["schedule"].append({"wbs": "9", "task": "実装", "start": "2027-07-05", "end": "2027-10-29"}))
    edit(one, C.EST, lambda e: e["items"].append({"id": "ES-09", "wbs": "9.1", "effort_days": 100}))
    assert [x["amount"] for x in PV.current(one)["cost"] if x["name"] == "実装"] == [31222000]


def test_括弧の中だけが違う長い工程名は_1_行にまとめない(one):
    names = ["テスト（内部結合と外部結合のテスト）", "テスト（総合テストと受入の支援まで）"]
    edit(one, C.PLAN, lambda p: [r.update(task=names[("6", "8").index(r["wbs"])]) for r in p["schedule"] if r["wbs"] in ("6", "8")])
    got = {x["name"]: x["amount"] for x in PV.current(one)["cost"]}
    assert [got.get(n) for n in names] == [6536000, 8403000] and "プロジェクト管理" in got


def test_リスクの手当てだけを変えた見直しも_変わった物に出る(one):
    edit(one, C.RISKS, lambda r: r["items"][0].update(response="毎週、進み具合を確かめる"))
    PV.propose(one, trigger="リスクか課題", reason="手当てを直した", today=D("2027-04-01"))
    assert PV.changed_parts(one, "2") == ["リスク", "ほかの動き"]                       # 前の手当ての文は、リスクの行に出ないので「ほかの動き」に出る
    assert PV.diff_of(one, "2")["リスク"] == [["稼働が、今のパッケージの保守の期限（2028-03-31）に間に合わない", "発生の見込み 中", "発生の見込み 中", "手当てを変える。毎週、進み具合を確かめる"]]


def test_終わったリスクは写しに入れず_社内の成果物は冊に出る一覧に入れない(one):
    edit(one, C.RISKS, lambda r: r["items"][1].update(status="完了"))
    now = PV.current(one)
    assert [r["id"] for r in now["risks"]] == ["RK-01"]
    inside = [d["id"] for d in C.read(one, "docs/documents.yaml")["documents"] if d.get("audience") == "社内"]
    assert len(inside) == 2 and "DOC-P01" in now["documents"] and not set(inside) & set(now["documents"])   # 客先に出す冊に、社内の成果物の名前を出さない


# ---------------------------------------------------------------- 範囲の数
def test_要件定義を終えるまでは_数が少なくても知らせず_増えたら知らせる(one):
    C.write(one, C.FR, C.scope_of(3, 0))                          # まだ書いている途中
    assert said(one, "2027-03-10", "PV4") == []
    C.write(one, C.FR, C.scope_of(3, 30))
    assert [m for *_, m in said(one, "2027-03-10", "PV4")] and "画面" not in said(one, "2027-03-10", "PV4")[0][2]
    C.write(one, C.FR, C.scope_of(20, 26))
    C.write(one, C.PHASES, {"phases": [{"id": "PH-2", "name": "要件定義", "status": "承認済", "approved_on": "2027-05-28"}]})
    assert "画面 24 → 20" in said(one, "2027-05-28", "PV4")[0][2]


def _k4(root):
    import spec_check
    rep = spec_check.Report()
    spec_check.check_estimate_basis(spec_check.Repo(root, rep), rep)
    return [i["msg"] for i in rep.items if i["code"] == "K4" and "食い違う" in i["msg"]]


def test_範囲の数の違いは_見積の前提の検査と見直しの検査の片方だけが言う(one):
    def held(n):
        edit(one, C.EST, lambda e: e["scope_basis"].update(sizes=[{"unit": u, "count": k, "from": "一覧"} for u, k in (("画面", n), ("機能", 26), ("帳票", 5))]))
    held(24)
    C.write(one, C.FR, C.scope_of(35, 26))
    assert _k4(one) == [] and len(said(one, code="PV4")) == 1     # 承認した前提のまま増えた: 計画の見直しが要る
    held(30)
    assert len(_k4(one)) == 1 and said(one, code="PV4") == []     # 見積を直しかけた: 数え直しが要る
    held(24)
    (one / PV.FILE).rename(one / "x.yaml")
    assert len(_k4(one)) == 1                                     # 見直しを始めていない案件は、今までと同じ


# ---------------------------------------------------------------- 進み具合の比
def _task(name, start="2027-03-08", end="2027-04-02", status="完了"):
    return {"phase": "2", "area": "共通", "scope": "共通", "task": "要件定義", "deliverable": name, "by": "PM", "steps": [], "start": start, "end": end,
            "status": status, **({"actual_start": start, "actual_end": end} if status == "完了" else {})}


def test_計画に無い作業を終えても_進み具合は良くならず_件数を別に出す(one, capsys):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][0].update(status="完了", actual_end="2027-04-02"))
    assert PV.progress(one, D("2027-04-02")) == 1.0
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].extend([_task("足した要件"), _task("もう 1 つ", status="未着手")]))
    assert PV.progress(one, D("2027-04-02")) == 1.0               # 前は 2.00 になった
    capsys.readouterr()
    PV.main(["check", "--root", str(one), "--today", "2027-04-02"])
    assert "計画に無い作業: 2 件（うち終わった物 1 件）" in capsys.readouterr().out
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][0].update(status="未着手", actual_end=""))
    assert PV.progress(one, D("2027-04-02")) == 0.0               # 足した作業だけを終えても、遅れは隠れない
    assert any(c == "PV5" for _, c, _ in said(one, "2027-04-02"))


def test_終わりの日を延ばした作業を終えても_承認した計画の日数で数える(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][0].update(status="完了", start="2027-02-01", end="2027-04-09", actual_end="2027-04-09"))
    assert PV.progress(one, D("2027-04-02")) == 0.0 and PV.progress(one, D("2027-04-09")) == 1.0


def test_承認した計画から消えた作業は_比に入れず未確認の件数を出す(one, capsys):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(0))
    PV.main(["check", "--root", str(one), "--today", "2027-04-02"])
    assert "今の計画に見つからない作業: 1 件" in capsys.readouterr().out and PV.progress(one, D("2027-04-02")) is None


def test_遅れの営業日は_承認した計画の祝日を除く(tmp_path):
    one = C.make(tmp_path, approved=False)
    edit(one, C.PLAN, lambda p: p["wbs"].update(holidays=[{"date": "2027-08-30", "name": "休み"}]))
    C.approve_first(one)
    stone(one, 2, date="2027-09-10")                              # 2027-08-27 から、祝日 1 日を挟んで 9 営業日
    assert PV.late(one, D("2027-04-01"))["milestones"]["設計の承認"] == 9


@pytest.mark.parametrize("part", ["milestones", "phases"])
def test_承認の後に足した祝日では_これから延びる日数が減らない(one, part):
    """日が来る前に、今の計画が自分で後ろへ延びている分（区切りと、フェーズの終わり）。"""
    if part == "milestones":
        stone(one, 2, date="2027-09-10")
    else:
        edit(one, C.PLAN, lambda p: p["wbs"]["items"][2].update(end="2027-09-10"))
    want = {"設計の承認" if part == "milestones" else "設計": 10}      # 2027-08-27 から 10 営業日
    assert PV.late(one, D("2027-04-01"))[part] == want
    edit(one, C.PLAN, lambda p: p["wbs"].update(holidays=[{"date": "2027-08-30", "name": "休み"}]))
    assert PV.late(one, D("2027-04-01"))[part] == want


# ---------------------------------------------------------------- 起こす・承認する
def test_空の原本を写して始めても_始めの計画の案を出せる(tmp_path):
    root = C.make(tmp_path, approved=False)
    shutil.copy(C.ROOT / f"templates/blank/原本/{PV.FILE}", root / PV.FILE)
    assert [m for _, c, m in said(root) if "ここに" in m] == []
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=D("2027-03-01")) == 0
    d = C.read(root, PV.FILE)
    assert [(r["id"], r["version"], r["trigger"]) for r in d["reviews"]] == [("1", 1, "契約")] and d["thresholds"] == PV.LINES


def test_始めの計画は_変えないでは起こせない(tmp_path):
    root = C.make(tmp_path, approved=False)
    before = text(root)
    assert PV.propose(root, trigger="契約", reason="始めの計画", keep=True, today=D("2027-03-01")) == 1 and text(root) == before


@pytest.mark.parametrize("refs", [[], ["PH-99"], ["PH-2", "PH-99"]])
def test_フェーズの終わりは_計画にあるフェーズの番号が要る(one, refs, capsys):
    before = text(one)
    assert PV.propose(one, trigger="フェーズの終わり", refs=refs, reason="x", today=C.RAISED) == 1
    assert "--ref" in capsys.readouterr().out and text(one) == before


def test_承認を待つ案がある間は_新しい案を出さず_同じ側の承認を二重に書かない(two):
    before = text(two)
    assert PV.propose(two, trigger="遅れ", reason="x", today=C.RAISED) == 1 and text(two) == before
    PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-04")
    before = text(two)
    assert PV.approve(two, "2", "受託側", "ほかの人", "2027-06-05") == 1 and text(two) == before


def test_承認の日は_前の版の承認より前にできない(two):
    before = text(two)
    assert PV.approve(two, "2", "受託側", "PM", "2027-01-01") == 1 and text(two) == before


def test_締結の日は_書き直せない(two):
    for side in ("受託側", "発注元"):
        PV.approve(two, "2", side, "人", "2027-06-04")
    PV.sign(two, "2", "2027-06-11")
    before = text(two)
    assert PV.sign(two, "2", "2027-09-01") == 1 and text(two) == before


def test_基準になった版の承認の欄を消すと止める(two):
    for side in ("受託側", "発注元"):
        PV.approve(two, "2", side, "人", "2027-06-04")
    PV.sign(two, "2", "2027-06-11")
    C.human(two, "2", approved_client_by="", approved_client_on="")
    assert any("承認の記録" in m for lv, c, m in said(two, "2027-06-11") if (lv, c) == ("error", "PV2"))


def test_片方が承認した後に写しが変わったら_もう片方の承認を受けない(two, capsys):
    PV.approve(two, "2", "受託側", "PM", "2027-06-02")
    p = PV.copy_path(two, 2)
    p.write_text(p.read_text(encoding="utf-8").replace("2027-07 の設計のレビューから参加する", "何もしない"), encoding="utf-8")
    assert ("error", "PV2") in codes(two)
    assert PV.approve(two, "2", "発注元", "会議", "2027-06-04") == 1 and "写し" in capsys.readouterr().out
    assert row(two)["approved_client_by"] == ""


# ---------------------------------------------------------------- 検査の鳴る条件
def test_工数が同じで単価だけが変わり_金額が違っても止める(one):
    edit(one, C.EST, lambda e: e["method"].update(day_rate=1100))
    msg = said(one, "2027-04-01", "PV7")
    assert len(msg) == 1 and "金額" in msg[0][2] and "工数" not in msg[0][2]


@pytest.mark.parametrize("fields, hit", [({"approved_vendor_by": "PM", "approved_vendor_on": "2027-04-01"}, True),
                                         ({"approved_vendor_by": "PM", "approved_vendor_on": "2027-04-01", "decision": "却下"}, False)])
def test_片方だけが承認した変更も見直しを求め_却下した変更は求めない(one, fields, hit):
    C.write(one, C.CHANGES, {"items": [{"id": "CR-002", "title": "定期の注文", "impact": {"cost_effect": "有"}, "decision": "", **fields}]})
    assert (("warn", "PV4") in codes(one, "2027-04-01")) is hit


def test_写しの作業は_印とフェーズと名前と手順ごとの日と日数を持ち_担当と工数は持たない(one):
    """名前は、どの作業かを人に見せるために持つ（見分けには使わない）。休日とフェーズの並びも、承認した時点の物を持つ。"""
    copy = PV.copy_of(one, 1)
    works = copy["works"]
    assert works == {
        "w-req1": ["p-2", "要件定義", ["共通", "共通", "要件定義", "要件 1"], [["一括", "2027-03-08", "2027-04-02", 20]]],
        "w-req2": ["p-2", "要件定義", ["共通", "共通", "要件定義", "要件 2"], [["一括", "2027-04-05", "2027-05-28", 40]]],
        "w-all3": ["p-3", "設計", ["アプリ", "共通", C.NAMES["3"], C.NAMES["3"]], [["一括", "2027-06-01", "2027-08-27", 64]]],
        "w-all5": ["p-5", "実装", ["アプリ", "共通", "実装", "実装"], [["一括", "2027-07-05", "2027-10-29", 85]]]}
    assert copy["holidays"] == [] and [(p["uid"], p["name"]) for p in copy["phases"]] == [("p-2", "要件定義"), ("p-3", "設計"), ("p-5", "実装")]


# ---------------------------------------------------------------- 計画の書き方が変わったとき（公開のお試し案件の計画の写しで見る）
CUT = D("2027-09-30")


def _uid(r, nth):
    """段を切り直す前と後で、同じ作業に同じ印を付ける（名前は前と後で同じ）。"""
    k = "-".join(str(r.get(x)) for x in ("area", "scope", "task", "deliverable"))
    nth[k] += 1
    return f"w-{k}-{nth[k]}"


def _put(root, name, change=None, late=0.0):
    """お試し案件の計画の作業を、予定どおりに進んだ形で置く。late は、2027-09-30 までの作業のうち終わっていない割合。change は書き方を変える。"""
    src = C.read(C.FIXTURES, "replan-recut.yaml")[name]
    due = [r for r in src["items"] if r["end"] <= CUT.isoformat()]
    behind = {id(r) for r in due[:int(len(due) * late)]}
    nth = collections.Counter()
    items = [{"uid": _uid(r, nth), **r, "by": "PM", "status": "未着手"} for r in src["items"]]
    for r, was in zip(items, src["items"]):
        steps = r.get("steps") if isinstance(r.get("steps"), list) else list(src["steps"])
        if steps:   # 作業ごとの日付は、道具と同じ割り振りから取る
            import wbs_sheet as W
            r["steps"] = [{"step": lf["step"], "start": lf["start"].isoformat(), "end": lf["end"].isoformat(),
                           **({"status": "完了", "actual_end": lf["end"].isoformat()} if lf["end"] <= CUT and id(was) not in behind else {"status": "未着手"})} for lf in W.expand({**was, "steps": steps}, src)]
        elif was["end"] <= CUT.isoformat() and id(was) not in behind:
            r.update(status="完了", actual_end=was["end"])
    items = change(items) if change else items
    edit(root, C.PLAN, lambda p: p.update(master_schedule={"phases": [{"uid": f"p-{x['id']}", **x} for x in src["phases"]]}, schedule=src["schedule"],
                                         wbs={k: src[k] for k in ("steps", "split", "holidays")} | {"items": items},
                                         milestones=[{**m, **({"actual": m["date"]} if m["date"] <= CUT.isoformat() else {})} for m in C._plan(False)["milestones"]]))


@pytest.fixture
def real(tmp_path):
    root = C.make(tmp_path, approved=False)
    _put(root, "before")
    C.approve_first(root)
    return root


def _verdict(root):
    import phase_close as PC
    return PC.review_results(root, {"id": "PH-4", "name": "実装（単体のテストを含む）"}, CUT)["予定と実績"]


def _pace_codes(root):
    return {c for _, c, _ in PV.check(root, CUT)} & {"PV5", "PV6"}


def _rename(share):
    return lambda items: [{**r, "deliverable": f"{r['deliverable']}（改）"} if i % 10 < share else r for i, r in enumerate(items)]


def _retype(share):
    """行を消して書き直した形（名前は同じでも、印は新しい）。"""
    return lambda items: [{**r, "uid": ""} if i % 10 < share else r for i, r in enumerate(items)]


def _split(items):
    return [x for i, r in enumerate(items) for x in ([{**r, "uid": "", "deliverable": f"{r['deliverable']} その {n}"} for n in (1, 2)] if i % 3 == 0 else [r])]


def test_段を切り直しても_予定どおりなら比は変わらない(real):
    assert PV.progress(real, CUT) == 1.0 and _verdict(real)[0] == "満たす"
    _put(real, "after")
    assert PV.progress(real, CUT) == 1.0 and PV.outside(real, CUT) == (0, 0, 0)
    assert _pace_codes(real) == set() and _verdict(real)[0] == "満たす"


def test_名前を直しただけの作業は_同じ物として数える(real):
    _put(real, "before", _rename(4))
    assert PV.progress(real, CUT) == 1.0 and _pace_codes(real) == set() and PV.outside(real, CUT) == (0, 0, 0)
    assert _verdict(real)[0] == "満たす" and "見つからない" not in "".join(m for *_, m in said(real, CUT.isoformat()))


@pytest.mark.parametrize("name, change", [("行を書き直した", _retype(4)), ("行を分けた", _split)])
def test_書き直した行と行の分割で見つからない作業は_比に入れず未確認と出す(real, name, change, capsys):
    _put(real, "before", change)
    assert PV.progress(real, CUT) == 1.0 and _pace_codes(real) == set()
    r, why = _verdict(real)
    assert r == "未確認" and "今の計画に無い" in why                # 満たさないとは出さない
    msg = [m for lv, c, m in PV.check(real, CUT) if (lv, c) == ("warn", "PV7.小") and "見つからない" in m]
    assert len(msg) == 1
    PV.main(["check", "--root", str(real), "--today", CUT.isoformat()])
    assert "見つからない作業" in capsys.readouterr().out


def test_少しの書き直しでも_見つからない作業があれば満たすとは出ない(real):
    _put(real, "before", _retype(1))
    assert _verdict(real)[0] == "未確認" and PV.progress(real, CUT) == 1.0


def test_遅れた作業を計画から消しても_満たすとは出ない(real):
    _put(real, "before", late=0.3)
    assert _verdict(real)[0] == "満たさない" and "PV5" in _pace_codes(real)
    undone = lambda r: any(s["status"] != "完了" and s["end"] <= CUT.isoformat() for s in r["steps"]) if r.get("steps") else r["status"] != "完了" and r["end"] <= CUT.isoformat()   # noqa: E731
    _put(real, "before", lambda items: [r for r in items if not undone(r)], late=0.3)
    assert _verdict(real)[0] == "未確認" and any("見つからない" in m for *_, m in said(real, "2027-09-30", "PV7.小"))


def test_本当に遅れていれば_段を切り直した後も満たさないと出る(real):
    _put(real, "after", late=0.3)
    r, why = _verdict(real)
    assert r == "満たさない" and "0." in why and "PV5" in _pace_codes(real)
    _put(real, "before", _retype(1), late=0.4)                      # 見つからない作業が全部終わっていても、線を下回る
    assert _verdict(real)[0] == "満たさない"


def test_同じ名前の終わった作業を前に足しても_元の作業を終えたことにならない(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].insert(0, _task("要件 1", end="2027-03-19")))
    assert PV.progress(one, D("2027-04-02")) == 0.0 and PV.outside(one, D("2027-04-02")) == (1, 1, 0)
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].__setitem__(0, _task("要件 1")))    # 終わりの日まで同じなら、終わっていない方とみなす
    assert PV.progress(one, D("2027-04-02")) == 0.0


def test_同じ名前の区切りの_1_つ目をやめても_残った方と取り違えない(tmp_path):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["milestones"].extend([{"name": "中間報告", "date": "2027-07-09"}, {"name": "中間報告", "date": "2027-11-05"}]))
    C.approve_first(root)
    edit(root, C.PLAN, lambda p: p["milestones"].pop(-2))
    PV.propose(root, trigger="遅れ", reason="やめた", today=D("2027-04-01"))
    assert PV.diff_of(root, "2")["日程"] == [["中間報告", "2027-07-09", "（無い）", "やめた区切り"], *STILL] and PV.late(root, D("2027-04-01"))["milestones"] == {}


# ---------------------------------------------------------------- 待つ案と、出し直し
@pytest.mark.parametrize("change", [lambda r: edit(r, C.EST, lambda e: e["method"].update(day_rate=1100)), lambda r: stone(r, -1, date="2028-02-01")])
def test_待つ案と_金額だけか里程標だけが違っても止める(two, change):
    change(two)
    msg = said(two, code="PV7")
    assert [lv for lv, *_ in msg] == ["error"] and "工数" not in msg[0][2]


def test_取り下げて出し直すと_人が書いた文を引き継ぎ_承認と契約の要否は引き継がない(two):
    PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-02")
    withdraw(two)
    stone(two, -1, date="2028-01-18")
    PV.propose(two, trigger="フェーズの終わり", refs=["PH-2"], reason="稼働の日を直した", today=D("2027-06-03"))
    r = row(two)
    assert (r["asks"], r["alternatives"], r["meeting"]) == (C.ASKS, C.ALTERNATIVES, "ステアリング会議") and r["reason"] == "稼働の日を直した"
    why = {(n["part"], n["item"]): n["why"] for n in r["notes"]}
    assert why[("範囲", "画面")] == C.NOTES[0]["why"] and why[("日程", "稼働")] == ""      # 新しく動いた物の理由は、人が書く
    assert r["contract_change"] == "" and not any(r[k] for k in r if k.startswith("approved_"))
