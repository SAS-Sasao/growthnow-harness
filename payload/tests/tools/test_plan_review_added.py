"""足した作業の件数・フェーズ・理由が差の 1 枚に残ることと、差の 1 枚のフェーズの終わりの日が計画の原本と合うこと（tools/plan_review.py）。

足した作業がどのフェーズの残りかは、見直しの記録に書いた元だけで決める（test_plan_review_origin.py・test_plan_review_matrix.py）。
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


def test_条件の根拠に_どのフェーズへ何件足したかを書く(one):
    rest(one, "棚卸の積み増し", task="作成")
    rest(one, "出庫の積み増し", task="作成")
    rest(one, "棚卸の試し", "5", task="作成", end="2027-10-01")
    got = results(one, DAY)
    assert "足した 3 件（設計 2 件・実装 1 件）" in got["予定と実績"][1]
    assert "足した 3 件（設計 2 件・実装 1 件）" in PR._plan(one, PH, got, DAY)[0][2]


# ---------------------------------------------------------------- 足した作業は、名前によらず紙に残る
@pytest.mark.parametrize("name", ["棚卸の積み増し", "画面詳細設計書（棚卸・残り）", "画面詳細設計書（出庫）"])
def test_足した作業は_名前によらず差に件数が出て_理由は書けば出るが求めない(one, name):
    rest(one, name, task="作成")
    rest(one, "別の物", "5", task="作成", end="2027-10-01")
    assert PV.propose(one, trigger="変更", reason="残った", today=DAY) == 0
    assert rows_of(one, "2")["足した作業"] == ["—", "2 件", "設計 1 件・実装 1 件"]
    assert not any(c == "PV1" and "足した作業" in m for _, c, m in PV.check(one, DAY))
    C.origins(one, "2", "新しい作業")
    C.human(one, "2", contract_change="不要", notes=[*C.read(one, PV.FILE)["reviews"][-1]["notes"], {"part": "日程", "item": "足した作業", "why": "棚卸の画面が残った"}])
    assert [PV.approve(one, "2", s, "人", "2027-06-04") for s in ("受託側", "発注元")] == [0, 0]
    assert rows_of(one, "2")["足した作業"] == ["—", "2 件", "設計 1 件・実装 1 件。棚卸の画面が残った"]      # 承認の後も残る


def test_写しを取り直せば_後から動いた物の理由の行も置かれ_書くまで承認できない(one, capsys):
    assert version(one, "2027-06-04")[0] == 0
    C.human(one, "2", approved_vendor_by="", approved_vendor_on="", approved_client_by="", approved_client_on="", based_on="", copy_sha="", added_sha="")
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][2].update(end="2027-09-10"))
    assert PV.propose(one, rid="2", today=DAY) == 0
    capsys.readouterr()
    assert PV.approve(one, "2", "受託側", "人", "2027-06-04") == 1 and "延びた作業" in capsys.readouterr().out
    assert {"延びた作業", "フェーズの終わり（設計）"} <= {n["item"] for n in C.read(one, PV.FILE)["reviews"][-1]["notes"] if not n["why"]}


# ---------------------------------------------------------------- 同じ作業の名前が、2 つのフェーズにある計画
BOTH = "棚卸（画面）"                                       # 作業の名前。設計にも実装にもある
DESIGN, CODE = "棚卸の画面詳細設計書", "棚卸の画面の表示と入力"
AFTER = D("2027-11-01")


def both(tmp_path, code=CODE, more=False):
    """設計と実装に同じ名前の作業があり（成果物は違う）、実装まで予定どおり終わった PJ。後ろに内部結合テストのフェーズがある。
    more なら、内部結合テストにも同じ名前の作業があり、その後ろに総合テストがある。"""
    root = C.make(tmp_path, approved=False)

    def plan(p):
        phase_of(p, "PH-6", "内部結合テスト", "6", 4, start="2027-11", end="2027-11")
        for i, name, steps in ((2, DESIGN, [("作成", "2027-06-01", "2027-07-30"), ("レビュー", "2027-08-02", "2027-08-27")]),
                               (3, code, [("作成", "2027-08-30", "2027-09-30"), ("単体テスト", "2027-10-01", "2027-10-29")])):
            p["wbs"]["items"][i].update(task=BOTH, scope="棚卸", deliverable=name, start=steps[0][1], end=steps[-1][2],
                                        steps=[{"step": s, "start": a, "end": b} for s, a, b in steps])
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


def report(root, pid, today=AFTER):
    """フェーズ完了の報告に出る、作業の条件・予定と実績・次へ持ち越す物。"""
    if not (root / PC.FILE).exists():
        PC.init(root, False)
    assert PR.write(root, pid, today=today) == 0
    r = next(x for x in C.read(root, PC.FILE)["reports"] if x["id"] == pid)
    of = {x["check"]: x for x in r["conditions"]}
    return of["WBS"], of["予定と実績"], [x for x in r["carried"] if x["ref"] != "IS-01"]      # IS-01 は見本の PJ に初めからある課題


def _move_code(root):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][3].update(phase="6", steps=[
        {**x, "status": "未着手", "actual_start": "", "actual_end": "", "end": "2027-11-05"} for x in p["wbs"]["items"][3]["steps"]]))


def _from(root, value):
    """版の案を起こし、足した作業の元を書く。"""
    assert PV.propose(root, trigger="変更", reason="残りを送った", today=AFTER) == 0
    C.origins(root, "2", value)


@pytest.mark.parametrize("how, n", [
    (lambda r: None, 0), (lambda r: (send(r, "別の成果物", task="別の作業"), _from(r, "新しい作業")), 0), (lambda r: send(r, f"{CODE}（残り）"), 1),
    (lambda r: (send(r, f"{CODE}（残り）"), send(r, f"{CODE}（続き）"), send(r, f"{CODE}の残作業", task="作成")), 3), (_move_code, 2)],
    ids=["残り無し", "別の物", "残り 1 本", "残り 3 本", "移した"])
def test_作業の条件と予定と実績と持ち越しは_同じ数を言う(twin, how, n):
    """片方だけが「満たす・0 件」や「無い」になると、終わったと読まれる。"""
    how(twin)
    if n and how is not _move_code:
        _from(twin, ["PH-5"])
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
    _from(twin, [C.mark_in(twin, 1, "実装", CODE)])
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
    ms[1].update(uid="", name="設計と実装", end="2027-10", wbs=["3", "5"])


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
    assert rows["増えたフェーズ（単体テスト）"] == ["（無い）", "2027-10-29", "番号は PH-51。始めは 2027-09。作業 1 件"] and rows["移した作業"][2].startswith("実装 → 単体テスト 1 件。")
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
    assert [[k, *v] for k, v in rows_of(one, "2").items()] == [["名前を直したフェーズ", "—", "1 件", "設計 → 詳しい設計"], *STILL]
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
    assert flat[5] == ["日程 6", "増えたフェーズ（単体テスト）", "（無い）", "2027-10-29", "番号は PH-51。始めは 2027-09。作業 1 件。人の手当てに合わせた"]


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
