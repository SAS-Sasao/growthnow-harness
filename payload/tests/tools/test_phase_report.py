"""フェーズ完了の報告（tools/phase_report.py。フェーズ完了台帳 DOC-P16 の本に、フェーズごとに 1 枚足すシート）。

形は了承済みの見本のとおり。数は道具が数え、数えられない物は「未確認」と出す。人が書く欄は、空なら空と分かる形にする。
"""
import datetime as dt
import re

import pytest
from openpyxl import load_workbook

import doc_style as ST
import kickoff
import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
import revisions
from test_plan_review_phase import ROW, _ledger
from test_plan_review_sheet import flat, lines

DOC = C.doc("DOC-P16")


@pytest.fixture(autouse=True, scope="module")
def _style():
    with C.own_style():
        yield


END = dt.date(2027, 5, 31)
INQ = {"items": [
    {"id": "INQ-001", "question": "請求書の宛名は、医療機関と本部のどちらですか？ 本部のときは締めの日も教えてください。", "status": "送付済", "stage": "要件",
     "answer_by": "顧客", "due": "2027-06-11"},
    {"id": "INQ-002", "question": "答えの出た問合せ", "status": "反映済", "stage": "要件"},
    {"id": "INQ-003", "question": "内輪の見立ては妥当か", "status": "下書き", "stage": "要件", "answer_by": "内部", "due": "2027-06-01"}]}

# 見本のとおりの原本（道具が書いた写しと、人が書いた欄）
PHASE = {"id": "PH-2", "name": "要件定義", "status": "承認待ち", "approver": "ステアリング会議", "approved_by": "", "approved_on": ""}
c = lambda check, text, result, left, evidence: dict(check=check, text=text, result=result, left=left, evidence=evidence)   # noqa: E731
REPORT = {
    "id": "PH-2", "written_on": "2027-05-31",
    "asks": [{"ask": "残る問合せ 1 件を設計へ持ち越して、要件定義を終えるか", "proposal": "終える。答えが要るのは画面の設計からである",
              "otherwise": "設計の始まりが、答えの届く日まで遅れる", "due": "2027-06-04"}],
    "conditions": [
        c("ゲートの記録", "フェーズの終わりの確かめを行った", "満たす", "0 件", "2027-05-28 に行った"),
        c("PR", "成果物の変更が、すべて取り込まれている", "満たす", "0 件", "2027-05-28 に取り込んだ"),
        c("問合せ", "未回答の問合せが無い", "満たさない", "1 件", "請求書の宛名の決まり（下の「持ち越し 1」）"),
        c("課題", "残る課題に、担当と期限がある", "満たす", "0 件", "残る課題 3 件のすべてにある"),
        c("WBS", "作業がすべて終わっている", "満たす", "0 件", "要件定義の作業 42 件が完了"),
        c("取り決め", "始める前の取り決めが、すべて合意されている", "満たす", "0 件", "2027-03-05 に合意した"),
        c("成果物", "成果物のレビューが終わっている", "満たす", "0 件", "下の「成果物」の指摘 37 件が完了"),
        c("予定と実績", "予定からの遅れが、見直しの線を越えていない", "満たす", "0 営業日", "10 営業日から計画を見直す決まりである"),
        c("計画の見直し", "次のフェーズの前に、計画を見直した", "満たす", "0 件", "計画の見直し 第 2 版を出した（承認待ち）")],
    "schedule": [{"item": "業務要件の確認", "plan": "2027-04-02", "actual": "2027-04-07", "late": 3, "note": "分科会を 1 回足した"},
                 {"item": "要件の承認", "plan": "2027-05-28", "actual": "2027-05-28", "late": 0, "note": ""}],
    "documents": [{"doc": "DOC-R01", "name": "業務要件定義書", "version": "1.0", "total": 14, "open": 0, "approved_on": "2027-05-26"},
                  {"doc": "DOC-R02", "name": "システム要件定義書", "version": "1.0", "total": 18, "open": 0, "approved_on": "2027-05-28"},
                  {"doc": "DOC-P01", "name": "PJ 計画書", "version": "1.1", "total": 5, "open": 0, "approved_on": "2027-05-28"}],
    "carried": [{"ref": "INQ-001", "text": "請求書の宛名を、医療機関と本部のどちらにするか", "owner": "発注元 経理部", "due": "2027-06-11", "otherwise": "請求書の設計が始められない"}],
    "lessons": [{"what": "取消の期限など、例外の決まりの指摘が 9 件出た", "cause": "例外を聞く順が決まっていなかった", "fix": "確かめる表に例外の欄を足す", "start": "設計の始め（2027-06-01）から"}],
    "vendor_by": "", "vendor_on": ""}
MOCK = """
フェーズ完了の報告 要件定義
まとめ|要件定義は、完了の条件 9 つのうち 8 つを満たした。残る 1 つは、未回答の問合せ 1 件である。残る問合せ 1 件を設計へ持ち越して、要件定義を終えるかを、2027-06-04 までに決めてほしい。
決めてほしいこと|番号|決めること|開発側の案|選ばないと|期限
|確認 1|残る問合せ 1 件を設計へ持ち越して、要件定義を終えるか|終える。答えが要るのは画面の設計からである|設計の始まりが、答えの届く日まで遅れる|2027-06-04
完了の条件|番号|確かめること|結果|残り|根拠
|条件 1|フェーズの終わりの確かめを行った|満たす|0 件|2027-05-28 に行った
|条件 2|成果物の変更が、すべて取り込まれている|満たす|0 件|2027-05-28 に取り込んだ
|条件 3|未回答の問合せが無い|満たさない|1 件|請求書の宛名の決まり（下の「持ち越し 1」）
|条件 4|残る課題に、担当と期限がある|満たす|0 件|残る課題 3 件のすべてにある
|条件 5|作業がすべて終わっている|満たす|0 件|要件定義の作業 42 件が完了
|条件 6|始める前の取り決めが、すべて合意されている|満たす|0 件|2027-03-05 に合意した
|条件 7|成果物のレビューが終わっている|満たす|0 件|下の「成果物」の指摘 37 件が完了
|条件 8|予定からの遅れが、見直しの線を越えていない|満たす|0 営業日|10 営業日から計画を見直す決まりである
|条件 9|次のフェーズの前に、計画を見直した|満たす|0 件|計画の見直し 第 2 版を出した（承認待ち）
予定と実績|番号|区切り|予定|実績|差と理由
|日程 1|業務要件の確認|2027-04-02|2027-04-07|3 営業日の遅れ。分科会を 1 回足した
|日程 2|要件の承認|2027-05-28|2027-05-28|予定どおり
成果物|番号|成果物|版|レビューの指摘|承認
|成果物 1|業務要件定義書|1.0|14 件（すべて完了）|2027-05-26 に承認
|成果物 2|システム要件定義書|1.0|18 件（すべて完了）|2027-05-28 に承認
|成果物 3|PJ 計画書|1.1|5 件（すべて完了）|2027-05-28 に承認
次へ持ち越す物|番号|中身|担当|期限|間に合わないと
|持ち越し 1|請求書の宛名を、医療機関と本部のどちらにするか|発注元 経理部|2027-06-11|請求書の設計が始められない
次に生かすこと|番号|起きたこと|原因|直すこと|いつから
|学び 1|取消の期限など、例外の決まりの指摘が 9 件出た|例外を聞く順が決まっていなかった|確かめる表に例外の欄を足す|設計の始め（2027-06-01）から
承認|番号|承認する側|承認した人|承認した日|条件
|承認 1|受託側|||
|承認 2|発注元（ステアリング会議）|||
""".strip().splitlines()


def build(tmp_path, *reports, phases=(PHASE,)):
    data = {"phases": {"phases": list(phases), "conditions": [], **({"reports": list(reports)} if reports else {})}}
    warn = PC.build(data, DOC, tmp_path / "x.xlsx", "2027-05-31", "1", "販売管理（架空）")
    return load_workbook(tmp_path / "x.xlsx"), warn


def sheet(wb):
    return wb["3.要件定義の完了の報告"]


# ---------------------------------------------------------------- シートの形
def test_見本と同じ並びと文字で_A4_横の_1_頁に入る(tmp_path):
    wb, warn = build(tmp_path, REPORT)
    ws = sheet(wb)
    assert warn == [] and lines(ws) == MOCK
    assert flat(ws["A2"].value) == "要件定義を終えてよいかを決めるための報告である。"
    assert ws.row_breaks.brk == [] and ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1
    assert [ws.column_dimensions[x].width for x in "ABCDEF"] == [18, 11, 34, 26, 26, 44]


def test_満たさない条件の結果と残りだけに_対応が要る色を付ける(tmp_path):
    ws = sheet(build(tmp_path, REPORT)[0])
    color = "FF" + ST.mix(ST.color("warn"), ST.color("white"), 0.8).lstrip("#").upper()
    hit = [(x.coordinate, x.value, x.font.b) for r in ws.iter_rows() for x in r if x.fill.fgColor.rgb == color]
    assert [v for _, v, _ in hit] == ["満たさない", "1 件"] and all(b for *_, b in hit)


def test_台帳の今のシートは変わらず_報告を作らない案件の本も変わらない(tmp_path):
    wb, _ = build(tmp_path, REPORT)
    old, _ = build(tmp_path)
    assert old.sheetnames == ["表紙", "1.フェーズ", "2.完了の条件", "出典と生成"]
    assert wb.sheetnames == ["表紙", "1.フェーズ", "2.完了の条件", "3.要件定義の完了の報告", "出典と生成"]
    for name in ("1.フェーズ", "2.完了の条件"):
        assert [[x.value for x in r] for r in wb[name].iter_rows()] == [[x.value for x in r] for r in old[name].iter_rows()]


def test_人が書く欄が空なら_空と分かる(tmp_path):
    got = lines(sheet(build(tmp_path, {**REPORT, "asks": [], "lessons": []})[0]))
    assert "|確認 —|（まだ書いていない）|—|—|—" in got and "|学び —|（まだ書いていない）|—|—|—" in got
    assert got[1].endswith("決めてほしいことは、まだ書いていない。")
    assert got[-2:] == ["|承認 1|受託側|||", "|承認 2|発注元（ステアリング会議）|||"]


def test_書きかけの欄も_空と分かる(tmp_path):
    got = lines(sheet(build(tmp_path, {**REPORT, "asks": [{"ask": "終えるか", "proposal": "", "otherwise": "", "due": ""}]})[0]))
    assert "|確認 1|終えるか|（まだ書いていない）|（まだ書いていない）|（まだ書いていない）" in got
    assert "期限は、まだ書いていない" in got[1]


@pytest.mark.parametrize("results, want", [
    ([], "要件定義は、完了の条件 9 つをすべて満たした。"),
    (["未確認"], "要件定義は、完了の条件 9 つのうち 8 つを満たした。残る 1 つは、まだ確かめていない。"),
    (["満たさない", "未確認", "未確認"], "要件定義は、完了の条件 9 つのうち 6 つを満たした。残る 3 つのうち、満たさない物は 1 つ（フェーズの終わりの確かめ）、まだ確かめていない物は 2 つである。"),
    (["対象外"], "要件定義は、完了の条件 8 つをすべて満たした（ほかの 1 つは対象外）。")])
def test_まとめは条件の結果から作り_未確認を満たしたと書かない(tmp_path, results, want):
    rows = [{**x, "result": "満たす", "left": "0 件"} for x in REPORT["conditions"]]
    for x, r in zip(rows, results):
        x.update(result=r, left="1 件" if r == "満たさない" else "—")
    got = lines(sheet(build(tmp_path, {**REPORT, "conditions": rows})[0]))
    assert got[1].startswith("まとめ|" + want)


def test_承認が進むと_人と日と_条件を満たさずに承認した理由が出る(tmp_path):
    phase = {**PHASE, "status": "承認済", "approved_by": "ステアリング会議", "approved_on": "2027-06-04", "approve_reason": "問合せ 1 件は設計の始めに答える"}
    got = lines(sheet(build(tmp_path, {**REPORT, "vendor_by": "開発側の PM", "vendor_on": "2027-06-01"}, phases=[phase])[0]))
    assert got[-2:] == ["|承認 1|受託側|開発側の PM|2027-06-01|", "|承認 2|発注元（ステアリング会議）|ステアリング会議|2027-06-04|問合せ 1 件は設計の始めに答える"]


@pytest.mark.parametrize("word", ["単金 120 万円", "利益率 20%", "粗利を見て", "原価を下げる", "3 人日の作業", "2 人月", "AI が直す", "PR を出す", "レビュー担当エージェント"])
def test_社内の値と_作り方の語を含む報告は_シートを出さずに知らせる(tmp_path, word):
    wb, warn = build(tmp_path, {**REPORT, "lessons": [{**REPORT["lessons"][0], "fix": word}]})
    assert not [n for n in wb.sheetnames if "報告" in n]
    assert len(warn) == 1 and "PH-2" in warn[0] and "客先に出せない語" in warn[0]


def test_道具が書く文に_社内の語と_英数字の_ID_が無い():
    text = "\n".join([*PR.TEXTS.values(), *PR.SHORT.values(), PR.LEAD])
    assert PR.forbidden(text) == [] and not re.search(r"[A-Z]{2}\d|WBS|\.yaml|\.py", text)


# ---------------------------------------------------------------- 数える
@pytest.fixture
def root(tmp_path):
    r = C.make(tmp_path / "r")
    C.write(r, PC.INQUIRIES, INQ)
    plan = C.read(r, C.PLAN)
    for x in plan["wbs"]["items"][:2]:
        x.update(status="完了", actual_start=x["start"], actual_end=x["end"])
    C.put(r, plan)
    PC.init(r, False)
    return r


def report(root, today=END, pid="PH-2"):
    assert PR.write(root, pid, today=today) == 0
    return next(x for x in C.read(root, PC.FILE)["reports"] if x["id"] == pid)


def of(r, check):
    return next((x["result"], x["left"], x["evidence"]) for x in r["conditions"] if x["check"] == check)


def test_条件は_9_つとも出し_数えられない物は未確認にする(root):
    r = report(root)
    assert [x["check"] for x in r["conditions"]] == list(PR.TEXTS)
    assert of(r, "ゲートの記録") == ("満たさない", "1 件", "行った記録が無い")
    assert of(r, "PR") == ("未確認", "—", "取り込みを確かめていない")
    assert of(r, "WBS") == ("満たす", "0 件", "要件定義の作業 2 件が完了")
    assert of(r, "取り決め") == ("対象外", "—", "この PJ では、取り決めの表を使っていない")
    assert of(r, "成果物") == ("未確認", "—", "レビューの記録が無い")
    assert of(r, "計画の見直し") == ("満たさない", "1 件", "見直した記録が無い")


def test_計画の見直しを始めていない案件も_9_つを出し_数えられない_2_つは未確認(root):
    (root / PV.FILE).rename(root / "x.yaml")
    r = report(root)
    assert len(r["conditions"]) == 9
    assert of(r, "予定と実績")[:2] == of(r, "計画の見直し")[:2] == ("未確認", "—")


def test_計画の見直しを始めていなければ_見ていないことを作業の条件の根拠に書く(root):
    (root / PV.FILE).rename(root / "moved.yaml")
    said = "計画の見直しを始めていないので、ほかのフェーズへ動かした作業と消した作業は見ていない"
    assert of(report(root), "WBS") == ("満たす", "0 件", f"要件定義の作業 2 件が完了。{said}")
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"][1].update(status="進行中", actual_end="")
    C.put(root, plan)
    r = report(root)
    assert of(r, "WBS") == ("満たさない", "1 件", f"要件定義の作業 2 件のうち 1 件が残る。{said}") and "作業 1 件" in r["carried"][0]["text"]


def test_未回答の問合せは持ち越しに出し_開発側の中で答える物の中身は出さない(root):
    r = report(root)
    assert of(r, "問合せ") == ("満たさない", "2 件", "下の「持ち越し 1」。ほかの 1 件は、開発側の中で答える")
    assert [x["text"] for x in r["carried"]][0] == "請求書の宛名は、医療機関と本部のどちらですか？"
    assert "内輪" not in (root / PC.FILE).read_text(encoding="utf-8").split("reports:")[1]
    assert r["carried"][0]["owner"] == "発注元" and r["carried"][0]["due"] == "2027-06-11"


def test_長い課題は始めの文だけを出し_番号が残る行は言い換えを頼む(root, capsys):
    C.write(root, C.RISKS, {"items": [{"id": "IS-01", "kind": "課題", "text": "業務ルール BR-009 の確かめ方が決まらない。観点は別に書く。", "owner": "PM", "due": "2027-06-10", "status": "対応中"}]})
    r = report(root)
    assert next(x for x in r["carried"] if x["ref"] == "IS-01")["text"] == "業務ルール BR-009 の確かめ方が決まらない。"
    out = capsys.readouterr().out
    assert "IS-01" in out and "短い言い方" in out


def test_残る課題は持ち越しに名前で出し_担当か期限の無い数を数える(root):
    C.write(root, C.RISKS, {"items": [{"id": "IS-01", "kind": "課題", "text": "帳票の見本が届いていない", "owner": "", "due": "2027-06-10", "status": "対応中"},
                                      {"id": "IS-02", "kind": "課題", "text": "済んだ課題", "owner": "PM", "due": "2027-05-10", "status": "完了"},
                                      {"id": "RK-01", "kind": "リスク", "text": "リスク", "status": "対応中"}]})
    r = report(root)
    assert of(r, "課題") == ("満たさない", "1 件", "残る課題 1 件のうち 1 件に無い")
    assert {(x["ref"], x["owner"]) for x in r["carried"]} == {("INQ-001", "発注元"), ("IS-01", "未定")}


def test_区切りの予定は承認した計画から取り_実績の無い区切りは未確認(root):
    r = report(root)
    assert [(x["item"], x["plan"], x["actual"], x["late"]) for x in r["schedule"]] == [("要件の承認", "2027-05-28", "未確認", "")]
    plan = C.read(root, C.PLAN)
    plan["milestones"][1].update(date="2027-06-02", actual="2027-06-02")
    C.put(root, plan)
    r = report(root)
    assert [(x["plan"], x["actual"], x["late"]) for x in r["schedule"]] == [("2027-05-28", "2027-06-02", 3)]


def test_成果物は_指摘の数と版と承認を記録から取る(root, monkeypatch):
    _ledger(root, "DOC-R01", "業務要件定義書", [{**ROW, "status": "完了"}, {**ROW, "no": 2, "status": "対応中"}])
    C.write(root, revisions.FILE, {"revisions": [{"version": "req/v1", "date": "2027-05-26", "docs": ["DOC-R01"], "summary": "初版"}]})
    r = report(root)
    row = r["documents"][0]
    assert (row["name"], row["version"], row["total"], row["open"], row["approved_on"]) == ("業務要件定義書", "v1案", 2, 1, "")
    assert r["documents"][-1]["name"].startswith("ほかの成果物") and r["documents"][-1]["version"] == "未確認"
    assert of(r, "成果物")[:2] == ("満たさない", "1 件")
    monkeypatch.setattr(revisions, "_tag", lambda root, name: name)      # 承認の印がある版だけを、承認済みとして出す
    assert report(root)["documents"][0]["version"] == "v1" and report(root)["documents"][0]["approved_on"] == "2027-05-26"


def test_取り決めは_合意した日を出す(root, monkeypatch):
    C.write(root, kickoff.FILE, {"agreements": {g: {"status": "合意", "agreed_on": "2027-03-05", "agreed_with": "発注元の PM"}
                                                for g in kickoff.load_checklist(root)["groups"]}})
    monkeypatch.setattr(kickoff, "check", lambda *a, **k: [])
    monkeypatch.setattr(kickoff, "exposure", lambda *a, **k: [])
    assert of(report(root), "取り決め") == ("満たす", "0 件", "2027-03-05 に合意した")


def test_遅れの日数と_見直しの版が出る(root):
    C.apply_plan(root, True)
    C.write(root, PC.INQUIRIES, INQ)
    PV.propose(root, trigger="フェーズの終わり", refs=["PH-2"], reason="画面が増えた", today=C.RAISED)
    r = report(root)
    assert of(r, "計画の見直し") == ("満たす", "0 件", "計画の見直し 第 2 版の案を出した（承認待ち）")
    res, left, why = of(r, "予定と実績")
    assert res == "満たさない" and left == "15 営業日" and "10 営業日の線を越えた" in why      # 新しい版が承認されるまでは、承認した計画と比べる


# ---------------------------------------------------------------- 書く・承認する
def test_もう一度書くと数だけが新しくなり_人が書いた欄は残る(root):
    report(root)
    d = C.read(root, PC.FILE)
    x = d["reports"][0]
    x["asks"], x["lessons"] = REPORT["asks"], REPORT["lessons"]
    x["carried"][0].update(text="請求書の宛名をどちらにするか", otherwise="請求書の設計が始められない")
    x["schedule"][0]["note"] = "分科会を足した"
    C.write(root, PC.FILE, d)
    inq = C.read(root, PC.INQUIRIES)
    inq["items"][0]["due"] = "2027-06-18"
    inq["items"][2]["status"] = "反映済"
    C.write(root, PC.INQUIRIES, inq)
    r = report(root)
    assert r["asks"] == REPORT["asks"] and r["lessons"] == REPORT["lessons"] and r["schedule"][0]["note"] == "分科会を足した"
    assert r["carried"][0]["text"] == "請求書の宛名をどちらにするか" and r["carried"][0]["due"] == "2027-06-18"
    assert of(r, "問合せ")[1] == "1 件" and len(C.read(root, PC.FILE)["reports"]) == 1


def test_承認の記録は_報告を作った時点の数に固め_その後は書き直さない(root, capsys):
    report(root)
    assert PC.approve(root, "PH-2", "開発側の PM", "2027-06-01", "", side="受託側") == 0
    d = C.read(root, PC.FILE)
    assert d["reports"][0]["vendor_by"] == "開発側の PM" and d["phases"][0]["status"] != "承認済"
    assert PC.approve(root, "PH-2", "ステアリング会議", "2027-06-04", "持ち越して終える") == 0
    before = (root / PC.FILE).read_text(encoding="utf-8")
    C.write(root, PC.INQUIRIES, {"items": []})
    assert PR.write(root, "PH-2", today=END) == 1 and "承認済" in capsys.readouterr().out
    assert (root / PC.FILE).read_text(encoding="utf-8") == before


def test_報告が無いフェーズに_受託側の承認は書けない(root, capsys):
    before = (root / PC.FILE).read_text(encoding="utf-8")
    assert PC.approve(root, "PH-2", "開発側の PM", "2027-06-01", "", side="受託側") == 1
    assert "report" in capsys.readouterr().out and (root / PC.FILE).read_text(encoding="utf-8") == before


def test_命令から書ける(root, monkeypatch, capsys):
    monkeypatch.setattr("sys.argv", ["phase_close.py", "report", "PH-2", "--root", str(root)])
    assert PC.main() == 0
    out = capsys.readouterr().out
    assert C.read(root, PC.FILE)["reports"][0]["id"] == "PH-2" and "決めてほしいこと" in out


def test_数えた報告が_そのままシートになる(root, tmp_path):
    _ledger(root, "DOC-R01", "業務要件定義書", [{**ROW, "status": "対応中"}])
    report(root)
    d = C.read(root, PC.FILE)
    assert PC.build({"phases": d}, DOC, tmp_path / "x.xlsx") == []
    wb = load_workbook(tmp_path / "x.xlsx")
    got = lines(sheet(wb))
    heads = [x.split("|")[0] for x in MOCK if x.split("|")[0]]
    assert list(dict.fromkeys(x.split("|")[0] for x in got if x.split("|")[0])) == heads
    text = "\n".join(got)
    assert PR.forbidden(text) == [] and not re.search(r"\b(INQ|IS|SH|DOC|PH)-\d", text)
    import visual_check as V
    rep = V.Rep(tmp_path / "x.xlsx", tmp_path)
    V.check_xlsx(tmp_path / "x.xlsx", rep)
    assert [(x["level"], x["code"], x["msg"]) for x in rep.issues] == []


def test_参画者の表にあるチームの名前は_担当として出せる(root, tmp_path):
    C.write(root, C.SH, {"items": [{"id": "SH-20", "name": "", "role": "要件定義チーム", "side": "開発側"}]})
    C.write(root, C.RISKS, {"items": [{"id": "IS-01", "kind": "課題", "text": "帳票の見本が届いていない", "owner": "SH-20", "due": "2027-06-10", "status": "対応中"}]})
    report(root)
    assert PC.build({"phases": C.read(root, PC.FILE)}, DOC, tmp_path / "x.xlsx", root=root) == []
    assert any("|要件定義チーム|" in x for x in lines(sheet(load_workbook(tmp_path / "x.xlsx"))))


def test_業務の言葉は_案件が許せば出せ_ほかの社内の値は止まったまま(root, tmp_path):
    """販売管理では、単価・粗利・原価が業務の言葉として問合せに出る。初めは止め、案件が tailoring の words の allow で許す。"""
    C.write(root, PC.INQUIRIES, {"items": [{**INQ["items"][0], "question": "商品の単価の端数は、切り捨てますか？"}]})
    report(root)
    build_ = lambda: PC.build({"phases": C.read(root, PC.FILE)}, DOC, tmp_path / "x.xlsx", root=root)   # noqa: E731
    warn = build_()
    assert len(warn) == 1 and "単価" in warn[0] and "tailoring.yaml" in warn[0] and "allow" in warn[0]
    t = C.read(root, "docs/00-project/tailoring.yaml") if (root / "docs/00-project/tailoring.yaml").exists() else {"items": []}
    C.write(root, "docs/00-project/tailoring.yaml", {**t, "words": {"allow": ["商品の単価"]}})
    assert build_() == [] and any("商品の単価の端数" in x.replace("\n", "") for x in lines(sheet(load_workbook(tmp_path / "x.xlsx"))))
    d = C.read(root, PC.FILE)
    d["reports"][0]["lessons"] = [{"what": "担当の単価が上がった", "cause": "あ", "fix": "い", "start": "う"}]
    C.write(root, PC.FILE, d)
    assert len(build_()) == 1


def test_報告の写しは_番号から名前を引く表に入らない(root):
    """原本の id と name を持つ行は、ほかの文書に出す名前の元になる。写しの古い名前が、ほかの文書に出ないようにする。"""
    import people
    import render_slides
    _ledger(root, "DOC-R01", "業務要件定義書", [{**ROW, "status": "完了"}])
    names = lambda: (render_slides.index_names(root), dict(render_slides.NAMES), people.load_names(root).name("DOC-R01"))[1:]   # noqa: E731
    before = names()
    r = report(root)
    assert r["documents"][0]["doc"] == "DOC-R01" and names() == before
    walk = lambda x: [y for v in (x.values() if isinstance(x, dict) else x) if isinstance(v, (dict, list)) for y in walk(v)] + ([x] if isinstance(x, dict) else [])   # noqa: E731
    assert [x["id"] for x in walk(r) if "id" in x] == ["PH-2"] and "name" not in r


def test_レビューする成果物の無いフェーズの報告は_対象外と出し_未確認にしない(root, tmp_path):
    r = report(root, pid="PH-5")
    assert of(r, "成果物") == ("対象外", "—", "発注元がレビューする成果物は無い") and r["documents"] == []


def test_同じ名前の区切りは_それぞれの予定と実績を出す(root):
    plan = C.read(root, C.PLAN)
    plan["milestones"] += [{"name": "中間報告", "date": "2027-04-09"}, {"name": "中間報告", "date": "2027-05-14"}]
    C.put(root, plan)
    PV.propose(root, trigger="範囲か体制の変化", reason="報告を足した", today=dt.date(2027, 3, 8))
    C.human(root, "2", contract_change="不要")
    for side in ("受託側", "発注元"):
        assert PV.approve(root, "2", side, "人", "2027-03-09") == 0
    plan = C.read(root, C.PLAN)
    for m, on in zip(plan["milestones"][-2:], ("2027-04-12", "2027-05-14")):
        m["actual"] = on
    C.put(root, plan)
    assert [(x["plan"], x["actual"], x["late"]) for x in report(root)["schedule"] if x["item"] == "中間報告"] == [("2027-04-09", "2027-04-12", 1), ("2027-05-14", "2027-05-14", 0)]


# ---------------------------------------------------------------- 仮置き・比・承認の日
HELD = [{"id": "INQ-011", "question": "締めの日は末日でよいですか？", "status": "仮置き", "stage": "要件", "answer": "末日とした", "due": "2027-06-18"},
        {"id": "INQ-012", "question": "端数は切り捨てでよいですか？", "status": "仮置き", "stage": "要件", "answer_by": "顧客", "due": "2027-04-30"},
        {"id": "INQ-013", "question": "内輪の置き方", "status": "仮置き", "stage": "要件", "answer_by": "内部"}]


def test_仮置きの問合せは回答済みに数えず_件数を分けて出す(root):
    C.write(root, PC.INQUIRIES, {"items": [INQ["items"][0], *HELD]})
    r = report(root)
    assert of(r, "問合せ") == ("満たさない", "3 件", "未回答 1 件・仮置き 2 件（仮置きは、開発側が仮に置いた値で、発注元の回答を待つ）。下の「持ち越し 1・2」")
    row = next(x for x in r["carried"] if x["ref"] == "仮置き")
    assert (row["text"], row["owner"], row["due"]) == ("開発側が仮に置いた値 2 件を確かめる（中身は問合せ一覧にある）", "発注元", "2027-04-30 から 2027-06-18 まで")
    C.write(root, PC.INQUIRIES, {"items": HELD})
    r = report(root)
    assert of(r, "問合せ") == ("満たさない", "2 件", "未回答 0 件・仮置き 2 件（仮置きは、開発側が仮に置いた値で、発注元の回答を待つ）。下の「持ち越し 1」")
    assert "回答を待つ問合せ 2 件" in PR.summary(PHASE, r) and "未回答の問合せ" not in PR.summary(PHASE, r)
    C.write(root, PC.INQUIRIES, {"items": HELD[2:]})
    assert of(report(root), "問合せ") == ("満たす", "0 件", "すべて回答がある")


def test_台帳の条件も_報告を作ったフェーズだけ仮置きを数え_報告と食い違わない(root):
    C.write(root, PC.INQUIRIES, {"items": HELD})
    got = lambda pid: next(c for c in C.read(root, PC.FILE)["conditions"] if c["phase"] == pid and c["check"] == "問合せ")   # noqa: E731
    PC.check(root, "PH-2", None, True)
    assert got("PH-2")["result"] == "満たす"                        # 報告を使わない案件は、今までと同じ
    report(root)
    PC.check(root, "PH-2", None, True)
    assert got("PH-2")["result"] == "満たさない" and "仮置き 2 件" in got("PH-2")["evidence"]


def test_進み具合の比が理由で満たさないときは_残りに比を出し_客先向けの言い方にする(root):
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"][0].update(status="未着手", actual_start="", actual_end="")
    plan["wbs"]["items"].append({**plan["wbs"]["items"][1], "deliverable": "足した要件", "start": "2027-03-08", "end": "2027-03-19"})
    C.put(root, plan)
    r, left, why = of(report(root, today=dt.date(2027, 4, 2)), "予定と実績")
    assert (r, left) == ("満たさない", "比 0.00") and why.startswith("終わるはずの作業のうち終わった割合が 0.00 で、計画を見直す線の 0.80 を下回った")
    r, left, why = of(report(root, today=dt.date(2027, 6, 25)), "予定と実績")
    assert (r, left) == ("満たさない", "60 営業日") and "0.80" in why and "計画に無い" not in why      # 日数と比の両方が越えたときは、両方を言う


def test_作業が見つからず進み具合を確かめられないときは_未確認と出す(root):
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"][0].update(uid="", deliverable="書き直した要件")
    C.put(root, plan)
    assert of(report(root, today=dt.date(2027, 5, 28)), "予定と実績") == ("未確認", "—", "承認した計画の作業 1 件（要件定義）が、今の計画に無い。終わったかは確かめられない")


@pytest.mark.parametrize("side", ["受託側", "発注元"])
@pytest.mark.parametrize("on", ["来週", "2027-13-01", ""])
def test_承認の日が日付でなければ書かない(root, side, on):
    report(root)
    before = (root / PC.FILE).read_text(encoding="utf-8")
    assert PC.approve(root, "PH-2", "PM", on, "持ち越して終える", side=side) == 1 and (root / PC.FILE).read_text(encoding="utf-8") == before


def test_受託側の承認は書き直せない(root):
    report(root)
    assert PC.approve(root, "PH-2", "開発側の PM", "2027-06-01", "", side="受託側") == 0
    before = (root / PC.FILE).read_text(encoding="utf-8")
    assert PC.approve(root, "PH-2", "ほかの人", "2027-06-02", "", side="受託側") == 1 and (root / PC.FILE).read_text(encoding="utf-8") == before


def test_語の止めの案内は_2_か所で同じ(root, tmp_path, capsys):
    C.write(root, PC.INQUIRIES, {"items": [{**INQ["items"][0], "question": "商品の単価の端数は、切り捨てますか？"}]})
    report(root)
    warn = PC.build({"phases": C.read(root, PC.FILE)}, DOC, tmp_path / "x.xlsx", root=root)[0]
    assert PR.ALLOW in warn and PR.ALLOW in capsys.readouterr().out and "前後の語と一緒に" in PR.ALLOW


def test_予定より早く終わった区切りは_早い日数を出す(root, tmp_path):
    plan = C.read(root, C.PLAN)
    plan["milestones"][1]["actual"] = "2027-05-25"
    C.put(root, plan)
    r = report(root)
    assert r["schedule"][0]["late"] == -3
    assert "|日程 1|要件の承認|2027-05-28|2027-05-25|3 営業日早い" in lines(sheet(build(tmp_path, r)[0]))


def test_1_頁目に収まらなければ_いちばん長い節を言う(tmp_path):
    _, warn = build(tmp_path, {**REPORT, "documents": REPORT["documents"] * 13})
    assert len(warn) == 1 and "成果物（39 件）" in warn[0]


@pytest.mark.parametrize("n", [2, 4, 6, 8, 10])
def test_1_頁目からあふれても_節の途中で分けず_次の頁に見出しと中身がそろう(tmp_path, n):
    wb, warn = build(tmp_path, {**REPORT, "documents": REPORT["documents"] * n, "carried": _many(9)})
    ws = sheet(wb)
    assert "1 頁目に収まらない" in warn[0]
    for b in ws.row_breaks.brk:
        assert str(ws.cell(row=b.id + 1, column=1).value).startswith("フェーズ完了の報告")
        assert ws.cell(row=b.id + 2, column=1).value and ws.cell(row=b.id + 2, column=2).value == "番号"      # 節の名前と見出しの行から始まる


# ---------------------------------------------------------------- 1 頁目と、持ち越す物の一覧
def _many(n):
    return [{**REPORT["carried"][0], "ref": f"INQ-{i:03d}", "text": f"持ち越す物の中身 {i}"} for i in range(1, n + 1)]


def test_持ち越す物は_1_頁目に入る分だけを_5_件まで出し_残りは見出しの付いた次の頁からの一覧にする(tmp_path):
    wb, warn = build(tmp_path, {**REPORT, "carried": _many(60)})
    ws, got = sheet(wb), lines(sheet(wb))
    cuts = [b.id for b in ws.row_breaks.brk]
    assert warn == [] and len(cuts) >= 2                              # 一覧が長くても、1 頁目が 1 頁なら知らせない
    first = lines(ws)[:next(i for i, x in enumerate(got) if x.startswith("フェーズ完了の報告") and i)]
    n = sum("持ち越す物の中身" in x for x in first)
    assert 1 <= n <= 5 and any(f"ほか {60 - n} 件は次の頁" in x for x in first)
    assert [x.split("|")[0] for x in first if x.split("|")[0]] == [x.split("|")[0] for x in MOCK if x.split("|")[0]]      # 1 頁目の節は見本のとおり
    for at in cuts:                                                   # どの頁の頭にも、表の名前と見出しの行がある
        assert "次へ持ち越す物" in str(ws.cell(row=at + 1, column=1).value)
        assert [ws.cell(row=at + 2, column=j).value for j in range(2, 7)] == ["番号", "中身", "担当", "期限", "間に合わないと"]
    assert sum("持ち越す物の中身" in x for x in got) == 60


def test_持ち越す物が_5_件までなら_次の頁は作らない(tmp_path):
    short = {**REPORT, "documents": REPORT["documents"][:1], "schedule": REPORT["schedule"][1:]}
    wb, warn = build(tmp_path, {**short, "carried": _many(5)})
    assert warn == [] and sheet(wb).row_breaks.brk == [] and not any("次の頁" in x for x in lines(sheet(wb)))
    wb, warn = build(tmp_path, {**short, "carried": _many(6), "schedule": []})
    got = lines(sheet(wb))
    assert warn == [] and got[got.index(next(x for x in got if "ほか 1 件は次の頁" in x)) - 1].startswith("|持ち越し 5|")      # 入るだけの高さがあれば 5 件


def test_次の頁の一覧にある客先に出せない語も止める(tmp_path):
    rows = _many(8)
    rows[-1]["otherwise"] = "単金が上がる"
    assert "客先に出せない語" in build(tmp_path, {**REPORT, "carried": rows})[1][0]


def test_持ち越す物は_影響の大きい順に並べる(root):
    ask = lambda i, due, blocks: {**INQ["items"][0], "id": f"INQ-{i}", "due": due, "blocks": blocks}   # noqa: E731
    C.write(root, PC.INQUIRIES, {"items": [ask("021", "2027-06-30", ["FN-001"]), ask("022", "2027-06-11", ["FN-001"]), ask("023", "2027-07-30", ["FN-001", "FN-002"]),
                                           ask("024", "TBD", ["FN-001"])]})
    issue = lambda i, impact: {"id": f"IS-{i}", "kind": "課題", "text": f"課題 {i}", "owner": "PM", "due": "2027-08-10", "status": "対応中", "impact": impact}   # noqa: E731
    C.write(root, C.RISKS, {"items": [issue("01", "低"), issue("02", "高")]})
    r = report(root)
    assert [x["ref"] for x in r["carried"]] == ["IS-02", "INQ-023", "INQ-022", "INQ-021", "INQ-024", "IS-01"]
    assert of(r, "問合せ")[2] == "下の「持ち越し 2・3・4・5」"


def test_仮置きの件数は_報告を作り直すたびに数え直し_人が書いた困ることは残る(root):
    C.write(root, PC.INQUIRIES, {"items": HELD})
    report(root)
    d = C.read(root, PC.FILE)
    d["reports"][0]["carried"][0]["otherwise"] = "請求の設計が始められない"
    C.write(root, PC.FILE, d)
    C.write(root, PC.INQUIRIES, {"items": [{**HELD[0], "status": "反映済"}, *HELD[1:]]})
    r = report(root)
    assert "1 件を確かめる" in r["carried"][0]["text"] and r["carried"][0]["otherwise"] == "請求の設計が始められない" and of(r, "問合せ")[1] == "1 件"


def test_仮置きは_そのフェーズまでに答えが要る物だけを数える(root):
    C.write(root, PC.INQUIRIES, {"items": [*HELD, {**HELD[0], "id": "INQ-014", "stage": "設計"}, {**HELD[0], "id": "INQ-015", "needed_by": "設計"}]})
    assert of(report(root), "問合せ")[1] == "2 件"
    assert of(report(root, pid="PH-3"), "問合せ")[1] == "4 件"


def test_報告を書くと_台帳の完了の条件も同じ結果になる(root, capsys):
    C.write(root, PC.INQUIRIES, {"items": HELD})
    PC.check(root, "PH-2", None, True)
    r = report(root)
    d = C.read(root, PC.FILE)
    ledger = {x["check"]: x["result"] for x in d["conditions"] if x["phase"] == "PH-2"}
    assert ledger == {x["check"]: x["result"] for x in r["conditions"] if x["check"] in ledger} and ledger["問合せ"] == "満たさない"
    assert d["phases"][0]["status"] == "実施中"


def test_今の計画に無い区切りも_予定と実績に残す(root):
    plan = C.read(root, C.PLAN)
    plan["milestones"][1]["name"] = "要件の完了"
    C.put(root, plan)
    assert ("要件の承認", "2027-05-28", "未確認") in [(x["item"], x["plan"], x["actual"]) for x in report(root)["schedule"]]
    plan["milestones"].pop(1)
    C.put(root, plan)
    assert ("要件の承認", "2027-05-28", "未確認") in [(x["item"], x["plan"], x["actual"]) for x in report(root)["schedule"]]
