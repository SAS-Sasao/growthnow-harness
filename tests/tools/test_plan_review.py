"""計画の見直し（tools/plan_review.py）: きっかけ・計画の写し・差・承認・見直しの線・検査。

了承済みの見本の数は replan_case.py の原本から出す。検査の一覧（番号と重さ）は test_検査の一覧と重さ が仕様である。
"""
import datetime as dt
import shutil

import pytest

import plan_review as PV
import replan_case as C

D = dt.date.fromisoformat


def codes(root, today):
    return {(lv, c) for lv, c, _ in PV.check(root, D(today))}


@pytest.fixture
def one(tmp_path):
    return C.make(tmp_path)


@pytest.fixture
def two(one):
    return C.second(one)


# ---------------------------------------------------------------- 起こす・写し
def test_検査の一覧と重さ():
    assert {k: v[0] for k, v in PV.CHECKS.items()} == {
        "PV1": "warn", "PV2": "error", "PV3": "error", "PV4": "warn", "PV5": "warn", "PV6": "warn", "PV7": "error", "PV7.小": "warn",
        "PV8": "error", "PV9": "warn", "PV10": "error", "PV10.小": "warn", "PV11": "error", "PV11.小": "warn", "PV12": "error", "PV13": "error", "PV13.小": "warn", "PV14": "error"}


def test_きっかけは契約のほかに_6_つで_ほかの言葉は受けない(one, capsys):
    assert PV.TRIGGERS == ["フェーズの終わり", "変更", "遅れ", "範囲か体制の変化", "リスクか課題", "制度か方針"]
    before = (one / PV.FILE).read_text(encoding="utf-8")
    assert PV.propose(one, trigger="気が向いた", reason="x", today=C.RAISED) == 1
    assert (one / PV.FILE).read_text(encoding="utf-8") == before and "きっかけ" in capsys.readouterr().out


def test_写しは範囲_里程標_金額_体制_リスク_成果物を持ち_単金と人日を持たない(one):
    v1 = PV.copy_of(one, 1)
    assert v1["scope"] == {"画面": 24, "機能": 26, "帳票": 5}
    assert v1["milestones"][2] == {"uid": "m-2", "name": "設計の承認", "date": "2027-08-27"}
    assert {"name": "実装", "amount": 31122000} in v1["cost"] and sum(r["amount"] for r in v1["cost"]) == 157233000
    assert v1["staffing"] == [{"team": "実装（いちばん多い月）", "count": 14, "side": "開発側"}]
    assert [r["id"] for r in v1["risks"]] == ["RK-01", "RK-02"] and "DOC-P01" in v1["documents"]
    text = PV.copy_path(one, 1).read_text(encoding="utf-8")
    assert not any(w in text for w in ("day_rate", "rate:", "effort", "人日", "人月"))


def test_git_の履歴が無くても前の版を読める(two):
    assert not (two / ".git").exists() and PV.baseline(two)["version"] == 1   # 浅い clone でも同じ


def test_次の版を承認しても前の版の写しは残り_中身も変わらない(two):
    old = PV.copy_path(two, 1).read_bytes()
    _approve(two)
    assert PV.copy_path(two, 1).read_bytes() == old and PV.baseline(two)["version"] == 2


def test_変えないと残す見直しは_版を上げず写しも作らない(one):
    assert PV.propose(one, trigger="フェーズの終わり", refs=["PH-2"], reason="増減なし", keep=True, today=C.RAISED) == 0
    r = C.read(one, PV.FILE)["reviews"][1]
    assert r["result"] == "変えない" and r["version"] == "" and not PV.copy_path(one, 2).exists()
    assert PV.state(r) == "確認待ち"
    assert PV.approve(one, "2", "受託側", "開発側の PM", "2027-05-31") == 0
    assert PV.state(C.read(one, PV.FILE)["reviews"][1]) == "変えない" and PV.baseline(one)["version"] == 1


def test_変更の番号は任意の欄で受ける(one):
    assert PV.propose(one, trigger="変更", changes=["CR-002"], reason="定期の注文を足す", today=C.RAISED) == 0
    rows = C.read(one, PV.FILE)["reviews"]
    assert rows[1]["changes"] == ["CR-002"] and rows[0]["changes"] == []


# ---------------------------------------------------------------- 差（見本の数）
def test_差は見本の数を再現する(two):
    d = PV.diff_of(two, "2")
    assert d["範囲"] == [["画面", "24", "35", "+11。業務の分科会で、マスタの管理と照会の画面が要ると分かった"],
                        ["機能", "26", "31", "+5。パスワードの再設定や営業日の登録など、運用に要る機能を足した"]]
    assert d["日程"] == [["設計の承認", "2027-08-27", "2027-09-17", "3 週間遅らせる。設計する画面と機能が増えた"],
                        ["実装の終わり", "2027-10-29", "2027-11-12", "2 週間遅らせる。人を足して、設計の遅れのうち 1 週間を取り戻す"],
                        ["受入の承認", "2027-12-20", "2027-12-20", "変わらない"], ["稼働", "2028-01-11", "2028-01-11", "変わらない"],
                        ["延びた作業", "—", "2 件", "設計 1 件・実装 1 件。いちばん長い延びは 15 営業日。設計する画面と機能が増えた"], ["消えた作業", "—", "0 件", "変わらない"]]
    assert d["費用"] == [["設計（基本・詳細）", "27,388", "32,588", "+5,200"], ["実装", "31,122", "36,834", "+5,712"],
                        ["内部結合テスト", "6,536", "8,793", "+2,257"], ["総合テスト", "8,403", "9,742", "+1,339"],
                        ["プロジェクト管理", "28,384", "30,605", "+2,221"], ["変わらない工程の計", "55,400", "55,400", "0"],
                        ["合計", "157,233", "173,962", "+16,729"]]
    assert d["体制"] == [["実装（いちばん多い月）", "14 名", "17 名", "+3 名。2027-08 から 2027-11 まで"],
                        ["発注元の分科会", "月 2 回", "月 2 回", "変わらない"]]
    assert d["リスク"][0][1:3] == ["発生の見込み 中", "発生の見込み 高"] and d["リスク"][1][1:3] == ["（無い）", "発生の見込み 中"]
    assert len(d["リスク"]) == 2   # 変わらないリスクと課題は出さない
    assert d["成果物の一覧"] == [["画面詳細設計書", "24 冊", "35 冊", "+11。画面 1 つに 1 冊"],
                               ["機能詳細設計書", "26 冊", "31 冊", "+5。機能 1 つに 1 冊"], ["作る成果物の種類", "—", "—", "変わらない"]]


def test_変わった物の並び(two):
    assert PV.changed_parts(two, "2") == ["範囲", "日程", "費用", "体制", "リスク", "成果物の一覧"]


def test_作る成果物の種類が変わると_名前と増減を出す(two):
    p = PV.copy_path(two, 1)
    d = C.read(two, p.relative_to(two))
    del d["documents"]["DOC-P01"]
    C.write(two, p.relative_to(two), d)
    row = PV.diff_of(two, "2")["成果物の一覧"][-1]
    assert row[0] == "作る成果物の種類" and row[2] == f"{len(d['documents']) + 1} 種" and "足す: PJ 計画書" in row[3]


def test_人数の欄が無い案件は_体制の行を省かず_原本に無いと出す(two):
    plan = C.read(two, C.PLAN)
    del plan["staffing"]
    C.put(two, plan)
    assert PV.propose(two, rid="2", today=C.RAISED) == 0
    p1 = PV.copy_path(two, 1).relative_to(two)
    C.write(two, p1, {**C.read(two, p1), "staffing": []})
    assert ["開発側の人数", "原本に無い", "原本に無い", "人数は原本に無い"] in PV.diff_of(two, "2")["体制"]


# ---------------------------------------------------------------- 承認
def _approve(root):
    assert PV.approve(root, "2", "受託側", "開発側の PM", "2027-06-04") == 0
    assert PV.approve(root, "2", "発注元", "ステアリング会議", "2027-06-04") == 0
    assert PV.sign(root, "2", "2027-06-11") == 0


def _met_requirements(root):
    """要件の承認を、予定の日に済ませた記録を書く。"""
    plan = C.read(root, C.PLAN)
    plan["milestones"][1]["actual"] = "2027-05-28"
    C.put(root, plan)


def test_承認の後に_比べる元が新しい版に変わる(two):
    _met_requirements(two)
    assert PV.baseline(two)["version"] == 1
    assert PV.late(two, D("2027-06-30"))["milestones"]["設計の承認"] == 15   # 第 1 版と比べた営業日
    _approve(two)
    assert PV.baseline(two)["version"] == 2 and PV.late(two, D("2027-06-30"))["milestones"] == {}
    assert PV.late(two, D("2027-06-30"), first=True)["milestones"]["設計の承認"] == 15   # 始めの計画からの遅れは 0 に戻らない


def test_変更契約が要るなら_締結の日が入るまで基準にしない(two):
    PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-04")
    PV.approve(two, "2", "発注元", "ステアリング会議", "2027-06-04")
    r = C.read(two, PV.FILE)["reviews"][1]
    assert r["based_on"] == "" and PV.state(r) == "締結待ち" and PV.baseline(two)["version"] == 1
    PV.sign(two, "2", "2027-06-11")
    r = C.read(two, PV.FILE)["reviews"][1]
    assert r["based_on"] == "2027-06-11" and PV.state(r) == "承認済み"


@pytest.mark.parametrize("by, on", [("", "2027-06-04"), ("PM", ""), ("PM", "来週")])
def test_承認した人と日が無ければ書かない(two, by, on):
    before = (two / PV.FILE).read_text(encoding="utf-8")
    assert PV.approve(two, "2", "受託側", by, on) == 1 and (two / PV.FILE).read_text(encoding="utf-8") == before


def test_道具は承認も契約の要否も自分で埋めない(two):
    PV.propose(two, rid="2", today=C.RAISED)
    r = C.read(two, PV.FILE)["reviews"][1]
    assert not any(r[k] for k in ("approved_vendor_by", "approved_vendor_on", "approved_client_by", "approved_client_on", "contract_signed_on", "based_on"))
    C.human(two, "2", contract_change="")
    assert PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-04") == 1   # 契約の変更の要否は人が先に決める


def test_案を出した後に計画が変わったら_承認を止める(two, capsys):
    plan = C.read(two, C.PLAN)
    plan["milestones"][-1]["date"] = "2028-02-01"
    C.put(two, plan)
    assert PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-04") == 1 and "propose" in capsys.readouterr().out
    assert ("error", "PV7") in codes(two, "2027-06-01")   # 金額と里程標の違いは、案を待つ間も止める


def test_どちらかが承認した案の写しは取り直さない(two, capsys):
    PV.approve(two, "2", "受託側", "開発側の PM", "2027-06-04")
    old = PV.copy_path(two, 2).read_bytes()
    assert PV.propose(two, rid="2", today=C.RAISED) == 1 and PV.copy_path(two, 2).read_bytes() == old


def test_案件リードに任せている間は承認を受けない(two, monkeypatch):
    monkeypatch.setattr(PV.LA, "unattended", lambda root: True)
    assert PV.main(["approve", "2", "--side", "受託側", "--by", "PM", "--on", "2027-06-04", "--root", str(two)]) == 1
    assert PV.main(["sign", "2", "--on", "2027-06-11", "--root", str(two)]) == 1


# ---------------------------------------------------------------- 見直しの線
def test_線の始めの値と_根拠の書き方(tmp_path):
    one = C.make(tmp_path, approved=False)   # 人の欄を書き足す前の、道具が置いたままの原本
    assert PV.lines(one) == {"delay_business_days": 10, "progress_ratio": 0.80, "progress_notice": 0.90, "notice_weeks": 2}
    text = (one / PV.FILE).read_text(encoding="utf-8")
    assert "始めの値" in text and "広い出典は無い" in text


@pytest.mark.parametrize("date, hit", [("2027-09-09", False), ("2027-09-10", True)])   # 2027-08-27 から 9 営業日と 10 営業日
def test_里程標が_10_営業日遅れると知らせる(one, date, hit):
    plan = C.read(one, C.PLAN)
    plan["milestones"][2]["date"] = date
    C.put(one, plan)
    assert (("warn", "PV5") in codes(one, "2027-04-01")) is hit


def test_線は案件ごとに変えられる(tmp_path):
    """始めの計画の承認の前に決めた線で見る。承認の後に緩める直しは、次の版の承認から効く（test_plan_review_line.py）。"""
    one = C.make(tmp_path, approved=False)
    d = C.read(one, PV.FILE)
    d["thresholds"]["delay_business_days"] = 20
    C.write(one, PV.FILE, d)
    C.approve_first(one)
    plan = C.read(one, C.PLAN)
    plan["milestones"][2]["date"] = "2027-09-10"
    C.put(one, plan)
    assert ("warn", "PV5") not in codes(one, "2027-04-01")


def test_終わっていないフェーズは_予定の終わりを過ぎた日数で遅れを見込む(one):
    plan = C.read(one, C.PLAN)
    plan["wbs"]["items"][0].update(status="完了", actual_end="2027-04-02")
    C.put(one, plan)
    assert PV.late(one, D("2027-06-10"))["phases"] == {"要件定義": 9}
    assert PV.late(one, D("2027-06-11"))["phases"] == {"要件定義": 10} and ("warn", "PV5") in codes(one, "2027-06-11")


def _items(root, done: int, total: int = 10):
    """2027-03-08 の週から毎週 1 件（5 営業日）ずつの作業。始めの done 件が予定どおり終わった。"""
    plan, rows = C.read(root, C.PLAN), []
    for i in range(total):
        s = D("2027-03-08") + dt.timedelta(weeks=i)
        e = s + dt.timedelta(days=4)
        rows.append({"uid": f"w-week{i}", "phase": "2", "area": "共通", "scope": "共通", "task": "要件定義", "deliverable": f"要件 {i}", "by": "PM", "steps": [],
                     "start": s.isoformat(), "end": e.isoformat(), "status": "完了" if i < done else "未着手",
                     **({"actual_start": s.isoformat(), "actual_end": e.isoformat()} if i < done else {})})
    plan["wbs"]["items"] = rows
    C.put(root, plan)


@pytest.fixture
def weekly(tmp_path):
    root = C.make(tmp_path, approved=False)
    _items(root, 0)
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=D("2027-03-01")) == 0
    C.human(root, "1", contract_change="不要")
    for side in ("受託側", "発注元"):
        assert PV.approve(root, "1", side, "PM", "2027-03-05") == 0
    return root


@pytest.mark.parametrize("done, ratio, hit", [(10, 1.0, set()), (8, 0.8, {"PV6"}), (7, 0.7, {"PV5", "PV6"})])
def test_進み具合の比は_終わるはずの日数のうち終わった割合(weekly, done, ratio, hit):
    _items(weekly, done)
    today = D("2027-05-14")   # 10 週目の終わり
    assert PV.progress(weekly, today) == pytest.approx(ratio)
    assert {c for _, c, _ in PV.check(weekly, today)} & {"PV5", "PV6"} == hit


def test_終わりの日を黙って後ろへずらしても_進み具合は良くならない(weekly):
    _items(weekly, 7)
    plan = C.read(weekly, C.PLAN)
    for r in plan["wbs"]["items"][7:]:
        r["end"] = "2027-12-24"
    C.put(weekly, plan)
    assert PV.progress(weekly, D("2027-05-14")) == pytest.approx(0.7)


def test_始めの週は_終わるはずの作業が無いので比を出さない(weekly):
    assert PV.progress(weekly, D("2027-03-10")) is None


def test_見直しを起こすと_2_週は同じ線を知らせず_過ぎてもまだ越えていれば知らせる(weekly):
    _items(weekly, 5)
    assert PV.propose(weekly, trigger="遅れ", reason="要員の不足", keep=True, today=D("2027-05-14")) == 0
    assert not {c for _, c in codes(weekly, "2027-05-28")} & {"PV5", "PV6"}
    assert ("warn", "PV5") in codes(weekly, "2027-05-31")


# ---------------------------------------------------------------- 検査
def test_見直しを始めていない案件は何も知らせない(tmp_path):
    C.make(tmp_path)
    (tmp_path / PV.FILE).rename(tmp_path / "x.yaml")
    assert PV.check(tmp_path, D("2027-06-30")) == []


def test_第_1_版と第_2_版が正しく進めば_承認の後の検査は_0_件(two):
    _met_requirements(two)
    assert {(lv, c) for lv, c, _ in PV.check(two, C.RAISED)} == {("warn", "PV5")}      # 承認までは第 1 版と比べるので、後ろへずらす案の遅れを知らせ続ける
    _approve(two)
    assert PV.check(two, D("2027-06-11")) == []


def test_始めの計画の承認が無いことを知らせる(tmp_path):
    assert ("warn", "PV1") in codes(C.make(tmp_path, approved=False), "2027-03-01")


@pytest.mark.parametrize("fields", [{"reason": ""}, {"alternatives": []}, {"notes": C.NOTES[1:]}, {"contract_change": "たぶん"}, {"trigger": "なんとなく"}])
def test_記入の欠けと値の誤り(two, fields):
    C.human(two, "2", **fields)
    assert ("warn", "PV1") in codes(two, "2027-05-31")


def test_承認した版の写しが無い_変わったら止める(two):
    p = PV.copy_path(two, 1)
    p.write_text(p.read_text(encoding="utf-8").replace("2027-08-27", "2027-09-17"), encoding="utf-8")
    assert ("error", "PV2") in codes(two, "2027-05-31")
    shutil.move(p, two / "moved.yaml")
    assert ("error", "PV2") in codes(two, "2027-05-31")


def _phase(root, status):
    C.write(root, C.PHASES, {"phases": [{"id": "PH-2", "name": "要件定義", "status": status, "approved_on": "2027-05-28"}]})


def test_フェーズを承認したのに見直しの記録が無いと止める(one):
    _phase(one, "実施中")
    assert ("error", "PV3") not in codes(one, "2027-05-28")
    _phase(one, "承認済")
    assert ("error", "PV3") in codes(one, "2027-05-28")
    PV.propose(one, trigger="フェーズの終わり", refs=["PH-2"], reason="増減なし", keep=True, today=C.REQ_END)
    assert ("error", "PV3") not in codes(one, "2027-05-28")


def test_始めの計画より前に承認したフェーズは_見直しを求めない(one):
    C.write(one, C.PHASES, {"phases": [{"id": "PH-1", "name": "提案と契約", "status": "承認済", "approved_on": "2027-03-04"}]})
    assert ("error", "PV3") not in codes(one, "2027-04-01")


@pytest.mark.parametrize("impact, decision, hit", [({"cost_effect": "有"}, "承認", True), ({"schedule_effect": "有"}, "承認", True),
                                                   ({"cost_effect": "無", "schedule_effect": "無"}, "承認", False),
                                                   ({"cost_effect": "有"}, "却下", False), ({"cost_effect": "有"}, "", False)])
def test_日程か費用が変わる変更が承認へ進むと_見直しを求める(one, impact, decision, hit):
    C.write(one, C.CHANGES, {"items": [{"id": "CR-002", "title": "定期の注文", "impact": impact, "decision": decision}]})
    assert (("warn", "PV4") in codes(one, "2027-04-01")) is hit
    if hit:
        PV.propose(one, trigger="変更", changes=["CR-002"], reason="定期の注文を足す", today=D("2027-04-01"))
        assert ("warn", "PV4") not in codes(one, "2027-04-01")


def test_画面と機能の数が_承認した計画の前提と違うと知らせる(one):
    C.write(one, C.FR, C.scope_of(35, 31))
    msgs = [m for _, c, m in PV.check(one, D("2027-05-20")) if c == "PV4"]
    assert len(msgs) == 1 and "画面 24 → 35" in msgs[0] and "機能 26 → 31" in msgs[0]
    PV.propose(one, trigger="範囲か体制の変化", reason="画面が増えた", keep=True, today=D("2027-05-20"))
    assert ("warn", "PV4") not in codes(one, "2027-05-20")
    C.write(one, C.FR, C.scope_of(36, 31))   # その後にまた増えたら、もう一度知らせる
    assert ("warn", "PV4") in codes(one, "2027-05-21")


def test_承認した計画と違う金額か里程標は止め_ほかは知らせる(one):
    est = C.read(one, C.EST)
    est["items"][2]["effort_days"] += 1
    C.write(one, C.EST, est)
    assert ("error", "PV7") in codes(one, "2027-04-01")
    C.apply_plan(one, False)
    plan = C.read(one, C.PLAN)
    plan["milestones"][-1]["date"] = "2028-01-12"
    C.put(one, plan)
    assert ("error", "PV7") in codes(one, "2027-04-01")
    C.apply_plan(one, False)
    plan = C.read(one, C.PLAN)
    plan["meetings"][1]["frequency"] = "月 4 回"
    C.put(one, plan)
    assert codes(one, "2027-04-01") == {("warn", "PV7.小")}


def test_作業の日付の入れ替えだけなら_版を求めない(one):
    plan = C.read(one, C.PLAN)
    plan["wbs"]["items"][0]["end"] = "2027-04-05"
    C.put(one, plan)
    assert PV.check(one, D("2027-03-10")) == []


def test_締結の前に基準にすると止める(two):
    C.human(two, "2", based_on="2027-06-04", approved_vendor_by="PM", approved_vendor_on="2027-06-04",
            approved_client_by="会議", approved_client_on="2027-06-04")
    assert ("error", "PV8") in codes(two, "2027-06-04")
    assert PV.baseline(two)["version"] == 1   # 手で based_on を書いても基準は動かない


def test_人数が参画者の表か体制の備考と食い違うと知らせ_どちらにも合わせない(one):
    plan = C.read(one, C.PLAN)
    plan["team"] = [{"role": "開発側の実装チーム", "who": "SH-18", "note": "設計 10 名・実装 12 名（ピーク）"}]
    C.put(one, plan)
    before = (one / C.PLAN).read_text(encoding="utf-8")
    msg = next(m for _, c, m in PV.check(one, D("2027-04-01")) if c == "PV9")
    assert "14 名" in msg and "12 名" in msg and (one / C.PLAN).read_text(encoding="utf-8") == before
    plan["team"][0]["note"] = "設計 10 名・実装 14 名（ピーク）"
    C.put(one, plan)
    assert ("warn", "PV9") not in codes(one, "2027-04-01")
    C.write(one, C.SH, {"items": [{"id": "SH-20", "role": "実装", "side": "開発側", "count": 9}]})
    assert ("warn", "PV9") in codes(one, "2027-04-01")


@pytest.mark.parametrize("row", [{"team": "実装", "count": "十四"}, {"team": "", "count": 3}, {"team": "実装", "count": 3, "unit": "人月"}])
def test_人数の欄は名だけで_ほかの単位と数でない値を知らせる(one, row):
    plan = C.read(one, C.PLAN)
    plan["staffing"] = [row]
    C.put(one, plan)
    assert ("warn", "PV1") in codes(one, "2027-04-01")


# ---------------------------------------------------------------- spec_check と、任せている間の守り
def _spec(root):
    import spec_check
    rep = spec_check.Report()
    spec_check.check_plan_review(spec_check.Repo(root, rep), rep)
    return {(i["code"], i["level"]) for i in rep.items}


def test_spec_check_が同じ検査を回し_始めていない案件では何も見ない(tmp_path):
    root = C.make(tmp_path)
    PV.copy_path(root, 1).unlink()
    assert ("PV2", "error") in _spec(root)
    (root / PV.FILE).rename(root / "x.yaml")
    assert _spec(root) == set()


@pytest.mark.listing
def test_検査の番号は_警告の優先度の表にある():
    levels = C.read(C.ROOT, "templates/standards/check-levels.yaml")["levels"]
    assert set(PV.CHECKS) <= set(levels)


def test_任せている間は_承認と締結の記録を道具が断る(tmp_path, monkeypatch):
    import lead_authority as LA
    root = C.second(C.make(tmp_path))
    before = (root / PV.FILE).read_text(encoding="utf-8")
    monkeypatch.setattr(LA, "refuse", lambda *a, **k: True)
    for cmd in (["approve", "2", "--side", "受託側", "--by", "PM", "--on", "2027-06-04"], ["sign", "2", "--on", "2027-06-11"]):
        assert PV.main([*cmd, "--root", str(root)]) == 1
    assert (root / PV.FILE).read_text(encoding="utf-8") == before


def test_目録の同期で増えた成果物は_人が作ると決めるまで計画の違いに数えない(tmp_path):
    root = C.make(tmp_path)
    cat = C.read(root, "docs/documents.yaml")
    new = {**next(d for d in cat["documents"] if d["id"] == "DOC-P18"), "id": "DOC-P98", "name": "足した台帳"}
    C.write(root, "docs/documents.yaml", {**cat, "documents": [*cat["documents"], new]})
    hit = lambda: [m for _, c, m in PV.check(root, C.REQ_END) if c == "PV7.小" and "成果物の一覧" in m]   # noqa: E731
    assert hit() == []
    row = {"doc": "DOC-P98", "auto": True, "create": "作成する"}
    C.write(root, "docs/00-project/tailoring.yaml", {"items": [row]})
    assert hit() == []                                   # 初期値の写しは、人の決定ではない
    C.write(root, "docs/00-project/tailoring.yaml", {"items": [{**row, "auto": False, "reason": "要る", "decided_on": "2027-05-20"}]})
    assert len(hit()) == 1
    C.write(root, "docs/00-project/tailoring.yaml", {"items": [{"doc": "DOC-R02", "create": "作成しない", "reason": "要らない", "decided_on": "2027-05-20"}]})
    assert len(hit()) == 1                               # やめた成果物は、いつも数える


# ---------------------------------------------------------------- 工数の合計
def _work(root, wbs=None, est=None):
    """WBS の行の工数を差し替える（wbs は 1 行ごとの値）。est は見積の 1 行目に足す日数。"""
    plan, e = C.read(root, C.PLAN), C.read(root, C.EST)
    if wbs is not None:
        items = plan["wbs"]["items"]
        plan["wbs"]["items"] = [{**items[min(i, len(items) - 1)], **({} if v is None else {"effort": v})} for i, v in enumerate(wbs)]
    e["items"][0]["effort_days"] += est or 0
    C.put(root, plan)
    C.write(root, C.EST, e)


def _said(root):
    return [(lv, c) for lv, c, m in PV.check(root, D("2027-04-01")) if "工数の合計" in m]


@pytest.fixture
def worked(tmp_path):
    root = C.make(tmp_path, approved=False)
    _work(root, [10, 20, 30, 40])
    C.approve_first(root)
    assert "人日" not in PV.copy_path(root, 1).read_text(encoding="utf-8")
    return root


def test_WBS_の行を分けただけなら知らせず_工数の合計が変わると金額と同じ重さで知らせる(worked):
    assert _said(worked) == []
    _work(worked, [10, 20, 30, 15, 25])                   # 行を分けただけ
    assert _said(worked) == [] and ("error", "PV7") not in codes(worked, "2027-04-01")
    _work(worked, [10, 20, 30, 15, 26])
    assert _said(worked) == [("error", "PV7")]


def test_単価が無く金額が出ない見積でも_工数の合計が変わると知らせる(tmp_path):
    root = C.make(tmp_path, approved=False)
    est = C.read(root, C.EST)
    est["method"] = {}
    C.write(root, C.EST, est)
    C.approve_first(root)
    assert _said(root) == []
    _work(root, est=1)
    assert _said(root) == [("error", "PV7")]


def test_工数を入れている途中と_工数の無い写しでは知らせない(tmp_path):
    root = C.make(tmp_path)                               # 承認のときは WBS に工数が無い
    _work(root, [10, 20, 30, 40])
    assert _said(root) == []
    root = C.make(tmp_path / "b", approved=False)
    _work(root, [10, 20, 30, 40])
    C.approve_first(root)
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"].append({k: v for k, v in plan["wbs"]["items"][-1].items() if k != "effort"})
    C.put(root, plan)                           # まだ工数を入れていない行がある間は、合計が決まらない
    assert _said(root) == []


def test_金額の変わらない工数の違いは_変えないと確かめれば止まらない(worked):
    _work(worked, [10, 20, 30, 41])
    PV.propose(worked, trigger="範囲か体制の変化", reason="工数だけを直した", keep=True, today=D("2027-03-20"))
    assert _said(worked) == [("error", "PV7")]            # PM がまだ確かめていない
    PV.approve(worked, "2", "受託側", "開発側の PM", "2027-03-22")
    assert _said(worked) == []
    _work(worked, [10, 20, 30, 42])
    assert _said(worked) == [("error", "PV7")]            # その後にまた変われば、もう一度知らせる


def test_空の原本は_見直しの線の始めの値と_版の番号を持つ():
    """0 のままだと、写して使った案件で、見直しの線がいつも越えた扱いになる。"""
    d = C.read(C.ROOT, f"templates/blank/原本/{PV.FILE}")
    assert d["thresholds"] == PV.LINES
    assert d["reviews"][0]["version"] == 2
