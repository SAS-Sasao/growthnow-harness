"""承認した計画の作業を 1 件ずつたどって、遅れを数える（tools/plan_review.py）。

計画の書き方をどう変えても、線を越えた遅れがあるときに「満たす」と出さず、遅れが無いときに「満たさない」と出さない。
変え方 6 つ × 量 3 つ × 遅れの有無を、公開のお試し案件の計画の写しで総当たりにする。
"""
import datetime as dt

import pytest

import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
from test_plan_review_cases import CUT, _put, edit, said, stone

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
PH = {"id": "PH-3", "name": "設計"}


# ---------------------------------------------------------------- 総当たり
def _later(day, n):
    return (D(day) + dt.timedelta(days=n)).isoformat()


def _dates(r, n):
    return {**r, "end": _later(r["end"], n), **({"steps": [{**s, "end": _later(s["end"], n)} for s in r["steps"]]} if r.get("steps") else {})}


def _undo(r):
    return {**r, "status": "未着手", "actual_end": "", **({"steps": [{**s, "status": "未着手", "actual_end": ""} for s in r["steps"]]} if r.get("steps") else {})}


CHANGES = {   # 変え方 → 作業 1 行を書き換えた後の行の並び
    "消す": lambda r, late: [],
    "移す": lambda r, late: [{**r, "phase": "4"}],
    "名前を変える": lambda r, late: [{**r, "deliverable": f"{r['deliverable']}（改）"}],
    "書き直す": lambda r, late: [{**r, "uid": ""}],
    "分ける": lambda r, late: [{**r, "uid": "", "deliverable": f"{r['deliverable']} その {n}"} for n in (1, 2)],
    "段を切り直す": lambda r, late: [r],
    "日付だけ延ばす": lambda r, late: [_dates(r, 60 if late else 3)],
}
SIZES = {"1 件": lambda n: 1, "1 割": lambda n: max(1, n // 10), "3 割": lambda n: n * 3 // 10}
SURE = {"移す", "名前を変える", "段を切り直す", "日付だけ延ばす"}   # 今の計画に同じ印の作業が残るので、遅れているかを決められる変え方


def _case(root, how, size, late):
    """要件定義と設計（どちらも 2027-09-30 より 10 営業日以上前に終わるはず）の作業のうち size の分を、late なら終わっていない形にして、how のとおりに書き換える。
    段の番号も行の並びも切り直しの前後で違うので、作業は元の計画で選び、名前で引き当てる。"""
    src = C.read(C.FIXTURES, "replan-recut.yaml")["before"]["items"]
    ended = [i for i, r in enumerate(src) if str(r["phase"]) in ("2", "3") and r["end"] <= "2027-09-10"]
    name = lambda r: tuple(str(r.get(k)) for k in ("area", "scope", "task", "deliverable"))   # noqa: E731
    pick, hit = {name(src[i]) for i in ended[::-1][:SIZES[size](len(ended))]}, []

    def change(items):
        hit.extend(r for r in items if name(r) in pick)
        return [x for r in items for x in (CHANGES[how](_undo(r) if late else r, late) if name(r) in pick else [r])]
    _put(root, "after" if how == "段を切り直す" else "before", change)
    assert len(hit) >= len(pick) >= 1
    return len(hit)


@pytest.fixture(scope="module")
def trial(tmp_path_factory):
    root = C.make(tmp_path_factory.mktemp("trial"), approved=False)
    _put(root, "before")
    C.approve_first(root)
    return root


@pytest.mark.parametrize("late", [True, False], ids=["遅れあり", "遅れなし"])
@pytest.mark.parametrize("size", SIZES)
@pytest.mark.parametrize("how", CHANGES)
def test_計画の書き方をどう変えても_遅れを隠さず_無い遅れを出さない(trial, how, size, late):
    _case(trial, how, size, late)
    result, why = PC.review_results(trial, PH, CUT)["予定と実績"]
    assert result != (MET if late else UNMET), why
    _, left, said_ = PR._plan(trial, PH, PC.review_results(trial, PH, CUT), CUT)[0]      # 発注元に見せる文
    assert not (late and left == "0 営業日")
    if late:   # 消した作業は、どれだけ遅れているかも分からない。ほかは、今の計画に残る行の遅れが見える
        assert result == (UNKNOWN if how == "消す" else UNMET), why
    else:
        assert result == (MET if how in SURE else UNKNOWN), why
    if how not in SURE:
        assert "今の計画に無い" in why and "今の計画に無い" in said_
        assert any("見つからない" in m for *_, m in said(trial, CUT.isoformat()))      # 検査でも知らせる


@pytest.mark.parametrize("how", ["消す", "書き直す", "分ける"])
def test_遅れの一部だけを消しても_残る遅れで満たさないとし_確かめられない件数も書く(trial, how):
    _case(trial, how, "1 件", True)
    plan = C.read(trial, C.PLAN)
    other = next(r for r in plan["wbs"]["items"] if str(r["phase"]) == "3" and r["end"] <= "2027-08-31")
    other.update(_undo(other))
    C.put(trial, plan)
    result, why = PC.review_results(trial, PH, CUT)["予定と実績"]
    _, left, said_ = PR._plan(trial, PH, PC.review_results(trial, PH, CUT), CUT)[0]
    assert result == UNMET and "営業日" in left and left != "0 営業日"
    assert "今の計画に無い" in why and "今の計画に無い" in said_


# ---------------------------------------------------------------- 小さい案件
@pytest.fixture
def one(tmp_path):
    """要件定義の作業 2 件（2027-04-02・2027-05-28 まで）と、要件の承認を終えた案件。"""
    root = C.make(tmp_path)
    stone(root, 1, actual="2027-05-28")
    edit(root, C.PLAN, lambda p: [x.update(status="完了", actual_start=x["start"], actual_end=x["end"]) for x in p["wbs"]["items"][:2]])
    return root


def assess(root, today, at=0):
    plan = C.read(root, C.PLAN)
    return PC.assess(root, plan, plan["master_schedule"]["phases"][at], today=D(today))["results"]


def task(root, i, **fields):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][i].update(fields))


def test_写しの作業は_承認した計画のフェーズを持つ(one):
    assert {(steps[0][2], pid, phase) for pid, phase, _, steps in PV.copy_of(one, 1)["works"].values()} == {
        ("2027-04-02", "p-2", "要件定義"), ("2027-05-28", "p-2", "要件定義"), ("2027-08-27", "p-3", "設計"), ("2027-10-29", "p-5", "実装")}


def test_次のフェーズへ移した作業の遅れは_承認した計画のフェーズに数え_作業の条件も満たさない(one):
    task(one, 1, phase="3", status="未着手", actual_end="", end="2027-08-20")
    assert PV.late(one, D("2027-06-25"))["phases"] == {"要件定義": 60}          # 2027-05-28 から 2027-08-20 まで
    got = assess(one, "2027-06-25")
    assert got["予定と実績"][0] == UNMET
    assert got["WBS"][0] == UNMET and "ほかのフェーズへ移した 1 件" in got["WBS"][1]
    assert assess(one, "2027-06-25", 1)["予定と実績"][0] == UNMET                # 遅れは計画の全体で見る


def test_終わるはずの作業を消すと_作業の条件も未確認になる(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(1))
    for day in ("2027-05-28", "2027-05-31"):                                     # 終えるフェーズの作業は、終わりの日が来る前でも、相手が見つからなければ確かめられない
        r, why = assess(one, day)["WBS"]
        assert r == UNKNOWN and "今の計画に無い" in why
    assert assess(one, "2027-05-28", 1)["予定と実績"][0] == MET                    # ほかのフェーズの報告では、終わりの日を過ぎるまでは言わない


def test_遅れて終わったフェーズは_そのフェーズの報告で遅れとし_後のフェーズでは重ねて言わない(one):
    task(one, 1, actual_end="2027-07-09")
    r, why = assess(one, "2027-07-12")["予定と実績"]
    assert r == UNMET and "要件定義 30 営業日" in why
    assert assess(one, "2027-07-12", 1)["予定と実績"][0] == MET
    assert not [x for x in said(one, "2027-07-12") if x[1] == "PV5"]


def test_遅れて済んだ区切りも_そのフェーズの報告で遅れとする(one):
    stone(one, 1, actual="2027-07-09")
    r, why = assess(one, "2027-07-12")["予定と実績"]
    assert r == UNMET and "要件の承認 30 営業日" in why and assess(one, "2027-07-12", 1)["予定と実績"][0] == MET


def test_区切りの名前を変えるかやめると_満たすとは出さない(one):
    stone(one, 2, date="2027-10-08", name="設計の完了")                         # 名前を直しても、印が同じなら同じ区切り。延ばした分の遅れが残る
    r, why = assess(one, "2027-06-01")["予定と実績"]
    assert r == UNMET and "設計の承認" in why
    edit(one, C.PLAN, lambda p: p["milestones"].pop(2))
    r, why = assess(one, "2027-06-01")["予定と実績"]
    assert r == UNKNOWN and "区切り 1 件" in why


def test_切り直した段でも_遅れて終わった元のフェーズの遅れを出す(one):
    task(one, 1, actual_end="2027-07-09")
    edit(one, C.PLAN, lambda p: p["master_schedule"]["phases"][0].update(name="要件の整理"))
    assert assess(one, "2027-07-12")["予定と実績"][0] == UNMET


def test_同じ名前の作業を足しても_元の作業と取り違えず_元が分かるまで満たすとは出さない(one):
    extra = {**C.read(one, C.PLAN)["wbs"]["items"][1], "phase": "3", "end": "2027-08-20", "status": "未着手", "actual_end": "", "actual_start": ""}
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].append(extra))
    r, why = assess(one, "2027-06-01")["予定と実績"]
    assert r == UNKNOWN and "元が記録に無い物が 1 件" in why
    task(one, -1, status="完了", actual_end="2027-05-28", end="2027-05-28")      # 終わっていれば、どの作業の残りでも同じ
    assert assess(one, "2027-06-01")["予定と実績"][0] == MET


def test_見直しを起こした直後でも_見つからない作業があれば満たすとは出さない(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(1))
    PV.propose(one, trigger="遅れ", reason="やめた作業がある", keep=True, today=D("2027-06-01"))
    assert assess(one, "2027-06-01")["予定と実績"][0] == UNKNOWN


# ---------------------------------------------------------------- わざと減らした作業
def _gone(root):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].pop(1))
    C.write(root, C.CHANGES, {"items": [{"id": "CR-001", "title": "範囲を減らす", "decision": "承認"}]})
    return [r["mark"] for r in PV.judge(root, D("2027-06-01")) if r["what"] == "作業" and r["approved"] and not r["now_phase"]]


def test_承認した変更の作業だけを外し_件数を報告に出す(one, capsys):
    marks = _gone(one)
    assert len(marks) == 1
    capsys.readouterr()
    PV.main(["check", "--root", str(one), "--today", "2027-06-01"])
    out = capsys.readouterr().out
    assert marks[0] in out and "要件定義" in out and "2027-05-28" in out and "drop" in out      # どれかが分かり、次に打つ物も分かる
    assert PV.drop(one, marks, "ステアリング会議", "2027-06-01", change="CR-001") == 0
    assert assess(one, "2027-06-01")["予定と実績"][0] == MET and assess(one, "2027-06-01")["WBS"][0] == MET
    why = PR._plan(one, {"id": "PH-2", "name": "要件定義"}, assess(one, "2027-06-01"), D("2027-06-01"))[0][2]
    assert "計画から外した作業 1 件" in why
    assert C.read(one, PV.FILE)["dropped"][0]["works"] == marks


def test_変更管理の番号でも外せるが_台帳に無い番号と却下した変更では外せない(one, capsys):
    marks = _gone(one)
    row = lambda decision: {"items": [{"id": "CR-001", "title": "範囲を減らす", "decision": decision}]}   # noqa: E731
    C.write(one, C.CHANGES, {"items": []})
    assert PV.drop(one, marks, "PM", "2027-06-01", change="CR-001") == 1
    C.write(one, C.CHANGES, row("却下"))
    assert PV.drop(one, marks, "PM", "2027-06-01", change="CR-001") == 1
    C.write(one, C.CHANGES, row("承認"))
    assert PV.drop(one, marks, "PM", "2027-06-01", change="CR-001") == 0 and assess(one, "2027-06-01")["予定と実績"][0] == MET
    C.write(one, C.CHANGES, row("却下"))                                          # 後から却下されたら、外したことにしない
    assert assess(one, "2027-06-01")["予定と実績"][0] == UNKNOWN and any("CR-001" in m for *_, m in said(one, code="PV1"))


@pytest.mark.parametrize("args", [dict(by="", on="2027-06-01", change="CR-001"), dict(by="PM", on="来週", change="CR-001"), dict(by="PM", on="2027-06-01"), dict(by="PM", on="2027-06-01", change="  ")])
def test_変更の番号と人と日が無ければ_外す記録を書かない(one, args):
    marks, before = _gone(one), (one / PV.FILE).read_text(encoding="utf-8")
    assert PV.drop(one, marks, **args) == 1 and PV.drop(one, ["abcdefabcdef"], "PM", "2027-06-01", change="CR-001") == 1
    assert (one / PV.FILE).read_text(encoding="utf-8") == before


def test_手で書いた欠けのある行は外さず_知らせる(one):
    marks = _gone(one)
    d = C.read(one, PV.FILE)
    C.write(one, PV.FILE, {**d, "dropped": [{"version": 1, "works": marks, "by": "PM", "on": "2027-06-01", "change": "", "reason": ""}]})
    assert assess(one, "2027-06-01")["予定と実績"][0] == UNKNOWN and any("外した" in m for *_, m in said(one, code="PV1"))


def test_任せている間は_作業を外す記録を道具が断る(one, monkeypatch):
    marks, before = _gone(one), (one / PV.FILE).read_text(encoding="utf-8")
    monkeypatch.setattr(PV.LA, "refuse", lambda *a: True)
    assert PV.main(["drop", "--root", str(one), "--work", marks[0], "--by", "PM", "--on", "2027-06-01", "--change", "CR-001"]) == 1
    assert (one / PV.FILE).read_text(encoding="utf-8") == before


def test_見つかった作業だけの比と_画面にもまとめにも添える(one, capsys):
    _gone(one)
    capsys.readouterr()
    PV.main(["check", "--root", str(one), "--today", "2027-06-04"])
    assert "進み具合の比: 1.00（見つかった作業だけの比。見つからない 1 件）" in capsys.readouterr().out
    task(one, 0, status="未着手", actual_end="")
    got = PR._plan(one, {"id": "PH-2", "name": "要件定義"}, assess(one, "2027-06-04"), D("2027-06-04"))[0]
    assert got[0] == UNMET and "今の計画に無い" in got[2]
