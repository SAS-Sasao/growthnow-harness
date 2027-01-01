"""計画の見直しが、変更を承認した物とみるか（tools/plan_review.py）。見分けは、変更管理の側（tools/change_record.py）の決まりのとおり。

計画から作業を外す記録・無くした手順の記録・日程か費用が変わる変更の知らせの 3 つが、同じ見分けを使う。
"""
import datetime as dt

import pytest

import change_record as REC
import phase_close as PC
import plan_review as PV
import replan_case as C
from anchor_case import git
from test_plan_review_cases import edit, said

DAY = dt.date(2027, 6, 1)
CID, OVER = "CR-001", "CR-002"
BODY = {"id": CID, "changes": [{"at": "FN-001", "field": "rules", "after": "棚卸の画面は作らない"}]}
SIDES = {"vendor": {"approved_vendor_by": "開発側の PM", "approved_vendor_on": "2027-05-10"},
         "client": {"approved_client_by": "発注元の PM", "approved_client_on": "2027-05-11"}}
NO = {"rejected_side": "client", "rejected_by": "発注元の PM", "rejected_on": "2027-05-11"}


def _row(body=None, cid=CID, sides=("vendor", "client"), **fields):
    row = {"id": cid, "title": "範囲を減らす", "impact": {"schedule_effect": "有"}, "decision": "", **fields}
    for side in sides:
        row |= SIDES[side]
    return row | ({"approved_file": REC.fingerprint(body, row)} if body and sides else {})


def _put(root, *pairs):
    """台帳の行と、変更の中身のファイル（None なら置かない）を書く。"""
    for row, body in pairs:
        if body:
            C.write(root, REC.path_of(row["id"]), body)
    C.write(root, C.CHANGES, {"items": [row for row, _ in pairs]})


def _over():
    """CR-001 をやめる、承認した変更。"""
    body = {"id": OVER, "changes": [], "withdraws": [CID]}
    return _row(body, OVER), body


@pytest.fixture
def one(tmp_path):
    """要件定義の作業 2 件のうち、1 件を終え、1 件を計画から消した案件。"""
    root = C.make(tmp_path)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].pop(1) and p["wbs"]["items"][0].update(status="完了", actual_start="2027-03-08", actual_end="2027-04-02"))
    return root


def _drop(root):
    return PV.drop(root, ["w-req2"], "ステアリング会議", DAY.isoformat(), change=CID)


def _result(root):
    plan = C.read(root, C.PLAN)
    return PC.assess(root, plan, plan["master_schedule"]["phases"][0], today=DAY)["results"]["予定と実績"][0]


def test_双方の承認の記録がそろえば_判断の欄が空でも_外せる(one):
    _put(one, (_row(BODY), BODY))
    assert _drop(one) == 0 and _result(one) == PC.RESULTS[0]


@pytest.mark.parametrize("pairs", [
    lambda: [(_row(sides=(), decision="承認"), BODY)],
    lambda: [(_row(BODY, sides=("vendor",)), BODY)],
    lambda: [(_row(BODY, decision="承認"), {**BODY, "changes": []})],
    lambda: [(_row(BODY, sides=("vendor",), decision="承認", **NO), BODY)],
    lambda: [(_row(BODY, decision="承認"), BODY), _over()],
], ids=["承認の記録が無く_判断だけを手で書いた", "片方だけが承認した", "承認の後に中身を書き換えた", "却下の記録がある", "ほかの変更でやめた"])
def test_承認が効いていない変更では_判断の欄に承認と書いてあっても_外せない(one, pairs):
    _put(one, *pairs())
    before = (one / PV.FILE).read_text(encoding="utf-8")
    assert _drop(one) == 1 and (one / PV.FILE).read_text(encoding="utf-8") == before


def test_外した後にその変更をやめたら_外したことにしない(one):
    _put(one, (_row(BODY), BODY))
    assert _drop(one) == 0
    _put(one, (_row(BODY), BODY), _over())
    assert _result(one) == PC.RESULTS[2] and any(CID in m and OVER in m for *_, m in said(one, code="PV1"))


def test_main_に無い手書きの承認では外せず_前から_main_にある手書きの承認では外せる(one):
    git(one, "init", "-q", "-b", "main")
    git(one, "config", "user.name", "t")
    git(one, "config", "user.email", "t@example.com")

    def commit():
        git(one, "add", "-A")
        git(one, "commit", "-q", "-m", "作業")
    _put(one, (_row(sides=()), None))
    commit()
    git(one, "switch", "-q", "-c", "work")
    _put(one, (_row(decision="承認"), None))
    assert _drop(one) == 1
    commit()
    git(one, "update-ref", "refs/heads/main", "HEAD")
    assert _drop(one) == 0


@pytest.mark.parametrize("pairs, hit", [
    (lambda: [(_row(BODY), BODY)], True),
    (lambda: [(_row(BODY, sides=("vendor",)), BODY)], True),
    (lambda: [(_row(BODY, sides=("vendor",), **NO), BODY)], False),
    (lambda: [(_row(BODY), BODY), _over()], False),
], ids=["双方が承認した", "片方が承認した", "却下の記録がある", "ほかの変更でやめた"])
def test_日程が変わる変更の知らせも_効いている変更だけに出す(one, pairs, hit):
    _put(one, *pairs())
    assert any(CID in m for *_, m in said(one, code="PV4")) is hit
