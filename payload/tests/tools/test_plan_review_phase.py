"""フェーズ完了の確認（tools/phase_close.py）と計画の見直し（tools/plan_review.py）のつなぎ: 完了の条件 3 つと、指摘を学ぶ仕組みへ渡す一覧。

条件は、計画の見直しを始めた案件（記録の原本がある案件）だけに足す。始めていない案件の台帳は変えない。
"""
import datetime as dt

import pytest
import yaml

import deliverable_paths as DP
import phase_close as PC
import plan_review as PV
import replan_case as C
import review_sheet as RS

NEW = ["成果物", "予定と実績", "計画の見直し"]
D = dt.date.fromisoformat


def checks(root, pid):
    return [c["check"] for c in C.read(root, PC.FILE)["conditions"] if c["phase"] == pid]


def result(root, name, today="2027-05-28"):
    plan = C.read(root, C.PLAN)
    return PC.assess(root, plan, plan["master_schedule"]["phases"][0], today=D(today))["results"][name]


@pytest.fixture
def root(tmp_path):
    return C.make(tmp_path)


def test_見直しを始めた案件だけ_完了の条件が_3_つ増える(root):
    PC.init(root, False)
    assert checks(root, "PH-2")[-3:] == NEW and checks(root, "PH-3")[-3:] == NEW
    (root / PC.FILE).unlink()
    (root / PV.FILE).rename(root / "x.yaml")
    PC.init(root, False)
    assert not set(NEW) & set(checks(root, "PH-2"))


def test_途中から始めた案件は_承認の前のフェーズにだけ条件を足す(root):
    (root / PV.FILE).rename(root / "x.yaml")
    PC.init(root, False)
    d = C.read(root, PC.FILE)
    d["phases"][0]["status"] = "承認済"
    C.write(root, PC.FILE, d)
    (root / "x.yaml").rename(root / PV.FILE)
    before = checks(root, "PH-2")
    assert PC.init(root, False) == 0
    assert checks(root, "PH-2") == before and checks(root, "PH-3")[-3:] == NEW
    ids = [c["id"] for c in C.read(root, PC.FILE)["conditions"]]
    assert len(ids) == len(set(ids))
    text = (root / PC.FILE).read_text(encoding="utf-8")
    PC.init(root, False)
    assert (root / PC.FILE).read_text(encoding="utf-8") == text   # 2 度目は足さない


def test_計画の見直しの条件は_このフェーズの記録があれば満たす(root):
    r, why = result(root, "計画の見直し")
    assert r == "満たさない" and "propose" not in why   # 台帳は発注元も読むので、道具の打ち方を書かない
    PV.propose(root, trigger="フェーズの終わり", refs=["PH-3"], reason="別のフェーズ", keep=True, today=C.REQ_END)
    assert result(root, "計画の見直し")[0] == "満たさない"
    PV.propose(root, trigger="フェーズの終わり", refs=["PH-2"], reason="増減なし", keep=True, today=C.REQ_END)
    r, why = result(root, "計画の見直し")
    assert r == "満たさない" and "確認待ち" in why          # 起こしただけで、PM がまだ確かめていない
    PV.approve(root, "3", "受託側", "開発側の PM", "2027-05-28")
    assert result(root, "計画の見直し") == ("満たす", "計画は変えないと確かめた（2027-05-28）")


def test_新しい版の案は_発注元の承認を待っていても次へ進める(root):
    C.second(root)
    assert result(root, "計画の見直し") == ("満たす", "第 2 版の案を出した（承認待ち）")


def test_予定と実績の条件は_線を越えた遅れがあれば_見直しを起こしても満たさない(root):
    r, why = result(root, "予定と実績", "2027-06-11")
    assert r == "満たさない" and "10 営業日" in why
    PV.propose(root, trigger="遅れ", reason="回答待ち", keep=True, today=D("2027-06-11"))
    assert result(root, "予定と実績", "2027-06-11") == (r, why)
    plan = C.read(root, C.PLAN)
    for x in plan["wbs"]["items"][:2]:
        x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
    C.write(root, C.PLAN, plan)
    assert result(root, "予定と実績") == ("満たす", "承認した計画（第 1 版）からの遅れは、見直しの線を越えていない")


def test_始めの計画を承認していなければ_予定と実績は未確認(tmp_path):
    root = C.make(tmp_path, approved=False)
    assert result(root, "予定と実績")[0] == "未確認"


def _ledger(root, did, name, rows, **cover):
    from openpyxl import load_workbook
    d = {"id": did, "name": name}
    p = root / DP.OUT / DP.review_dir(d) / RS.file_name(d)
    p.parent.mkdir(parents=True, exist_ok=True)
    RS.build(p, d, [("情シス", "情報システム部")], None, "2027-05-10", {"情シス": RS.CUSTOMER})
    wb = load_workbook(p)
    for i, row in enumerate(rows):
        for k, v in row.items():
            wb["指摘"].cell(row=RS.FIRST + i, column=RS.C[k], value=v)
    wb.save(p)


ROW = {"no": 1, "round": 1, "where": "4 章", "category": "不足", "severity": "中", "what": "取消の期限が書かれていない", "by": "情シス",
       "raised": dt.date(2027, 5, 10), "cause": "確認の漏れ"}


def test_成果物の条件は_このフェーズの文書の指摘の残りで決まる(root):
    assert result(root, "成果物") == ("未確認", "このフェーズの成果物のレビューの記録が無い")
    _ledger(root, "DOC-R01", "業務要件定義書", [{**ROW, "status": "対応中"}])
    r, why = result(root, "成果物")
    assert r == "満たさない" and "業務要件定義書" in why and "残り 1 件" in why
    _ledger(root, "DOC-D01", "方式設計書", [{**ROW, "status": "対応中"}])   # 設計の文書は、要件定義の完了を止めない
    assert "方式設計書" not in result(root, "成果物")[1]


def _at(root, i, check, **phase):
    plan = C.read(root, C.PLAN)
    p = {**plan["master_schedule"]["phases"][i], **phase}
    return PC.assess(root, plan, p, today=D("2027-05-28"))["results"][check]


def test_レビューする成果物の無いフェーズは対象外で_未確認と分ける(root):
    assert _at(root, 2, "成果物") == ("対象外", "このフェーズには、レビュー指摘表で確かめる成果物が無い")   # 実装
    assert _at(root, 0, "成果物")[0] == "未確認"
    for name in ("設計・実装", "設計／実装", "設計と実装", "設計"):                # 束ねた名前でも、基本設計の成果物を見落とさない
        assert _at(root, 1, "成果物", name=name)[0] == "未確認", name


def test_取り下げた見直しは_完了の条件の記録に数えない(root):
    C.second(root)
    PV.withdraw(root, "2", "ステアリング会議", "2027-06-03", "費用が合わない")
    assert result(root, "計画の見直し")[0] == "満たさない"


def test_終えた指摘のうち_学ぶ仕組みに渡していない物を出す(root, capsys):
    _ledger(root, "DOC-R01", "業務要件定義書", [{**ROW, "status": "完了"}, {**ROW, "no": 2, "what": "用語が文書で違う", "status": "完了"}])
    PC.init(root, False)
    capsys.readouterr()
    before = (root / PC.FILE).read_text(encoding="utf-8")
    assert PC.lessons(root, "PH-2") == 0
    out = capsys.readouterr().out
    assert "取消の期限が書かれていない" in out and "用語が文書で違う" in out and "feedback-intake" in out and "2 件" in out
    C.write(root, "docs/00-project/lead/feedback.yaml", {"items": [{"id": "FB-0001", "said": "用語が文書で違う"}]})
    PC.lessons(root, "PH-2")
    out = capsys.readouterr().out
    assert "用語が文書で違う" not in out and "1 件" in out
    assert (root / PC.FILE).read_text(encoding="utf-8") == before   # 出すだけで、台帳は変えない


def test_条件の文に_開発の道具の語を出さない():
    for name in NEW:
        text = PC.CONDITIONS[name]
        assert not any(w in text for w in ("PR", "commit", "tools/", ".py", "AI", "人日", "人月"))
    assert yaml.safe_dump(PC.CONDITIONS, allow_unicode=True)
