"""計画の見直しの Excel（DOC-P21。tools/plan_review.py の build）。了承済みの見本と同じ並び・同じ文字で、差の 1 枚が A4 横の 2 頁に収まる。"""
import re
import shutil

import pytest
from openpyxl import load_workbook

import customer_words as CW
import doc_layout as DL
import doc_style as ST
import plan_review as PV
import replan_case as C

DOC = C.doc("DOC-P21")


@pytest.fixture(autouse=True, scope="module")
def _style():
    with C.own_style():
        yield



# 見本の「第 2 版の差」（字の折り返しは除く）。A 列は節、B〜F は番号と中身
MOCK = """
計画の見直し 第 2 版
見直しのきっかけ|要件定義の終わり。要件を決めた結果、画面と機能の数が、契約のときの前提より増えた。
比べる計画|前: 第 1 版（2027-03-05 に契約で承認）。後: 第 2 版（この案）。第 1 版は消さずに残す。
決めてほしいこと|番号|決めること|開発側の案|選ばないと|期限
|確認 1|増えた画面と機能を、稼働の日までに作るか|作る。人を 3 名足し、稼働の日は変えない|下の「ほかの案」から選ぶ|2027-06-04
|確認 2|増える費用を、変更契約で結ぶか|結ぶ。増える額は 16,729（千円）|設計に入れない|2027-06-11
範囲|番号|対象|前|後|差と理由
|範囲 1|画面|24|35|+11。業務の分科会で、マスタの管理と照会の画面が要ると分かった
|範囲 2|機能|26|31|+5。パスワードの再設定や営業日の登録など、運用に要る機能を足した
日程|番号|区切り|前|後|差と理由
|日程 1|設計の承認|2027-08-27|2027-09-17|3 週間遅らせる。設計する画面と機能が増えた
|日程 2|実装の終わり|2027-10-29|2027-11-12|2 週間遅らせる。人を足して、設計の遅れのうち 1 週間を取り戻す
|日程 3|受入の承認|2027-12-20|2027-12-20|変わらない
|日程 4|稼働|2028-01-11|2028-01-11|変わらない
|日程 5|フェーズの終わり（実装）|2027-10-29|2027-11-19|3 週間遅らせる。足した画面の試験と直しを、実装の終わりの確かめの後に続ける
|日程 6|延びた作業|—|38 件|設計 26 件・実装 12 件。いちばん長い延びは 15 営業日。設計する画面と機能が増えた
|日程 7|消えた作業|—|3 件|設計 3 件。帳票の 1 つを作らないと決めた（CR-002）
計画の見直し 第 2 版
費用（単位：千円）|番号|工程|前（千円）|後（千円）|差（千円）
|費用 1|設計（基本・詳細）|27,388|32,588|+5,200
|費用 2|実装|31,122|36,834|+5,712
|費用 3|内部結合テスト|6,536|8,793|+2,257
|費用 4|総合テスト|8,403|9,742|+1,339
|費用 5|プロジェクト管理|28,384|30,605|+2,221
|費用 6|変わらない工程の計|55,400|55,400|0
|合計|税抜|157,233|173,962|+16,729
体制|番号|チーム|前|後|差と理由
|体制 1|実装（いちばん多い月）|14 名|17 名|+3 名。2027-08 から 2027-11 まで
|体制 2|発注元の分科会|月 2 回|月 2 回|変わらない
リスク|番号|起きうること|前|後|手当て
|リスク 1|稼働が、今のパッケージの保守の期限（2028-03-31）に間に合わない|発生の見込み 中|発生の見込み 高|2027-10-29 に進み具合を確かめ、遅れていれば稼働の後に回す画面を決める
|リスク 2|足した 3 名の立ち上がりが遅れる|（無い）|発生の見込み 中|2027-07 の設計のレビューから参加する
成果物の一覧|番号|成果物|前|後|差と理由
|成果物 1|画面詳細設計書|24 冊|35 冊|+11。画面 1 つに 1 冊
|成果物 2|機能詳細設計書|26 冊|31 冊|+5。機能 1 つに 1 冊
|成果物 3|作る成果物の種類|—|—|変わらない
ほかの案|番号|案|費用の差（千円）|稼働の日|選ばなかった理由
|案 B|足した画面と機能を、稼働の後に作る|0（後で別に見積もる）|2028-01-11|マスタを画面で直せず、稼働の後の手作業が増える
|案 C|人を足さず、稼働を後ろへずらす|+16,729|2028-03-06|今のパッケージの保守の期限まで 1 か月に満たない
承認|番号|承認する側|承認した人|承認した日|契約の変更
|承認 1|受託側|||要（変更契約の締結日:）
|承認 2|発注元（ステアリング会議）|||同上
""".strip().splitlines()


def flat(v) -> str:
    return re.sub(r"[\n\u3000]", "", "" if v is None else str(v))


def lines(ws, first=4):
    """セルの字を 1 行ずつ「|」でつなぐ（結合した升は 1 つと数える）。"""
    merged = {(m.min_row, m.min_col): m.max_col for m in ws.merged_cells.ranges}
    out = []
    for r in range(first, ws.max_row + 1):
        last = 1 if merged.get((r, 1), 1) > 1 else 2 if merged.get((r, 2), 2) > 2 else 6
        out.append("|".join(flat(ws.cell(row=r, column=c).value) for c in range(1, last + 1)))
    return out


def build(root, tmp_path, name="out.xlsx"):
    p = tmp_path / "deliverables" / name
    data = {"plan-reviews": C.read(root, PV.FILE)}
    assert PV.build(data, DOC, p, "2027-05-31", "2", "販売管理（架空）", root=root) == []
    return load_workbook(p)


@pytest.fixture(scope="module")
def two(tmp_path_factory):
    root = C.second(C.make(tmp_path_factory.mktemp("replan")))
    return root, build(root, root)


@pytest.fixture(scope="module")
def sample(tmp_path_factory):
    root = C.sample(tmp_path_factory.mktemp("sample"))
    return root, build(root, root)


def copied(two, tmp_path):
    shutil.copytree(two[0], tmp_path / "w")
    return tmp_path / "w"


def test_試験の体裁は_案件の体裁を先に読んでいても効く(tmp_path, monkeypatch):
    """字の大きさと色は控えから返るので、差し替えるときに控えが残ると、案件の体裁で測ってしまう。"""
    case = tmp_path / "style.yaml"
    text = C.STYLE.read_text(encoding="utf-8")
    assert "table: { word: 10, excel: 10," in text
    case.write_text(text.replace("table: { word: 10, excel: 10,", "table: { word: 10, excel: 11,"), encoding="utf-8")
    monkeypatch.setattr(C, "STYLE", case)
    with C.own_style():
        assert ST.pt("table", "excel") == ST.excel_fonts()[0].sz == 11
        monkeypatch.undo()
        with C.own_style():
            assert ST.pt("table", "excel") == ST.excel_fonts()[0].sz == 10


def test_見本と同じ並びと文字になる(sample):
    ws = sample[1]["2.第 2 版の差"]
    assert flat(ws["A1"].value) == "2. 第 2 版の差"
    assert flat(ws["A2"].value) == "承認した計画（前）と、見直した計画（後）の差である。承認すると、第 2 版がこの後の予定と実績を比べる基準になる。"
    assert lines(ws) == MOCK


def test_区切りと同じ日のフェーズの終わりは出さず_消えた作業は_0_件でも出す(two):
    """区切りと作業が同じ日に動いた案件では、フェーズの終わりの行が無い。"""
    at = next(i for i, x in enumerate(MOCK) if x.startswith("|日程 5|"))
    rest = MOCK[at + 4:]                                # 2 頁目の頭の題の後
    rest.insert(next(i for i, x in enumerate(rest) if x.startswith("体制|")), MOCK[0])     # 行が少ないので、費用の節まで 1 頁目に入る
    assert lines(two[1]["2.第 2 版の差"]) == [*MOCK[:at], "|日程 5|延びた作業|—|2 件|設計 1 件・実装 1 件。いちばん長い延びは 15 営業日。設計する画面と機能が増えた",
                                          "|日程 6|消えた作業|—|0 件|変わらない", *rest]


def test_前の版が無い案には_作業の動きの行を出さない(two, tmp_path):
    (tmp_path / "docs").mkdir()
    assert PV.build({"plan-reviews": {"reviews": [PV.review(two[0], "2")]}}, DOC, tmp_path / "x.xlsx", root=tmp_path) == []
    assert not any("延びた作業" in x or "フェーズの終わり" in x for x in lines(load_workbook(tmp_path / "x.xlsx")["2.第 2 版の差"]))


def test_見直しの一覧は_版ごとに_1_行(two):
    ws = two[1]["1.見直しの一覧"]
    assert [[flat(c.value) for c in r] for r in ws.iter_rows(min_row=4, max_row=6)] == [
        ["版", "きっかけ", "変わった物", "受託側の承認", "発注元の承認", "状態"],
        ["第 1 版", "契約", "始めの計画", "2027-03-05", "2027-03-05", "承認済み"],
        ["第 2 版", "要件定義の終わり", "範囲・日程・費用・体制・リスク・成果物の一覧", "", "", "承認待ち"]]
    assert ws.max_row == 6


def test_表紙と一覧の体裁も_見本と同じ(two):
    cover = {flat(r[0].value): flat(r[1].value) for r in two[1]["表紙"].iter_rows(min_row=1, max_row=12, max_col=2) if r[0].value}
    assert cover["目的"] == "承認した計画と、見直した計画の差を 1 版に 1 枚で示し、承認を残す"
    assert cover["読む人"] == "発注元の PM と決裁者・開発側の PM" and "概要" not in cover
    ws = two[1]["1.見直しの一覧"]
    assert [ws.cell(5, c).alignment.horizontal for c in range(1, 7)] == ["center", "left", "left", "left", "left", "center"]


def test_差の_1_枚は_A4_横の_2_頁に入り_節の途中で分かれない(sample, two):
    for wb, last, head in ((sample[1], "日程 7", "費用（単位：千円）"), (two[1], "合計", "体制")):
        ws = wb["2.第 2 版の差"]
        (b,) = ws.row_breaks.brk
        assert ws.cell(b.id, 2).value == last                     # 見本は日程の後で改頁する
        assert [flat(ws.cell(b.id + i, 1).value) for i in (1, 2)] == ["計画の見直し 第 2 版", head]
    ws = sample[1]["2.第 2 版の差"]
    assert ws.page_setup.orientation == "landscape" and ws.page_setup.fitToWidth == 1 and str(ws.page_setup.paperSize) in ("9", "None")


def test_見本と同じ列の幅と_線と_数の右寄せ(two):
    ws = two[1]["2.第 2 版の差"]
    assert [ws.column_dimensions[c].width for c in "ABCDEF"] == [18, 11, 34, 26, 26, 44]
    assert ST.items_kind(ws) == "review"
    assert [g for b in DL.table_blocks(ws, "DOC-P21") for g in b["gaps"]] == []
    row = next(r for r in range(4, ws.max_row + 1) if ws.cell(r, 2).value == "費用 1")
    assert {ws.cell(row, c).alignment.horizontal for c in (4, 5, 6)} == {"right"}
    alt = next(r for r in range(4, ws.max_row + 1) if ws.cell(r, 2).value == "案 B")
    assert ws.cell(alt, 4).alignment.horizontal != "right"


def test_客先に出せない語と_人日_人月が無い(two):
    text = "\n".join(flat(c.value) for ws in two[1] for r in ws.iter_rows() for c in r if c.value)
    assert not re.search(r"人日|人月|(?<![A-Za-z])(AI|PR)(?![A-Za-z])|propose|yaml|\.py|単金", text)
    assert CW.find(text) == []


def test_承認が進むと_人と日と締結日が入り_前の版の差も残る(two, tmp_path):
    root = copied(two, tmp_path)
    PV.approve(root, "2", "受託側", "開発側の PM", "2027-06-04")
    PV.approve(root, "2", "発注元", "決裁者", "2027-06-04")
    assert flat(build(root, tmp_path)["1.見直しの一覧"]["F6"].value) == "締結待ち"
    PV.sign(root, "2", "2027-06-11")
    got = lines(build(root, tmp_path)["2.第 2 版の差"])
    assert got[-2:] == ["|承認 1|受託側|開発側の PM|2027-06-04|要（変更契約の締結日: 2027-06-11）", "|承認 2|発注元（ステアリング会議）|決裁者|2027-06-04|同上"]
    assert "後: 第 2 版（2027-06-04 に承認・2027-06-11 に締結）" in got[2]   # 承認の日は、一覧と承認の欄と同じ日にする
    plan = C.read(root, C.PLAN)
    plan["milestones"][-1]["date"] = "2028-01-18"
    C.write(root, C.PLAN, plan)
    PV.propose(root, trigger="変更", changes=["CR-002"], reason="稼働の日を 1 週間後ろへずらす", today=C.dt.date(2027, 9, 1))
    wb = build(root, tmp_path)
    assert wb.sheetnames[2:4] == ["2.第 2 版の差", "3.第 3 版の差"]
    assert lines(wb["2.第 2 版の差"])[6:] == got[6:]                  # 第 2 版の差は、第 3 版を起こしても変わらない
    third = lines(wb["3.第 3 版の差"])
    assert third[1] == "見直しのきっかけ|変更（CR-002）。稼働の日を 1 週間後ろへずらす。"
    assert third[2].startswith("比べる計画|前: 第 2 版（2027-06-04 に要件定義の終わりの見直しで承認・2027-06-11 に締結）。後: 第 3 版（この案）。")
    assert "|日程 1|稼働|2028-01-11|2028-01-18|1 週間遅らせる" in third
    assert {"|日程 2|延びた作業|—|0 件|変わらない", "|日程 3|消えた作業|—|0 件|変わらない"} <= set(third)
    assert "|範囲 —|変わらない|—|—|—" in third and "|案 —|—|—|—|—" in third


def test_変えない見直しは一覧だけに出る(two, tmp_path):
    root = copied(two, tmp_path)
    PV.propose(root, trigger="フェーズの終わり", refs=["PH-3"], reason="増減なし", keep=True, today=C.dt.date(2027, 9, 17))
    wb = build(root, tmp_path)
    assert [flat(c.value) for c in wb["1.見直しの一覧"][7]] == ["—", "設計の終わり", "変えない（増減なし）", "", "", "確認待ち"]
    assert [n for n in wb.sheetnames if "の差" in n] == ["2.第 2 版の差"]


def test_取り下げた案は_一覧に日と理由が残り_差のシートは作らない(two, tmp_path):
    root = copied(two, tmp_path)
    PV.approve(root, "2", "受託側", "開発側の PM", "2027-06-02")
    PV.withdraw(root, "2", "開発側の PM", "2027-06-03", "稼働の日を直す")
    wb = build(root, tmp_path)
    assert [flat(c.value) for c in wb["1.見直しの一覧"][6]] == ["第 2 版", "要件定義の終わり", "2027-06-03 に取り下げた（稼働の日を直す）", "2027-06-02", "", "取り下げ"]
    assert [n for n in wb.sheetnames if "の差" in n] == []


def test_人数の欄が無い案件は_原本に無いと出る(two, tmp_path):
    root = copied(two, tmp_path)
    for v in (1, 2):
        rel = PV.copy_path(root, v).relative_to(root)
        C.write(root, rel, {**C.read(root, rel), "staffing": []})
    assert "|体制 1|開発側の人数|原本に無い|原本に無い|人数は原本に無い" in lines(build(root, tmp_path)["2.第 2 版の差"])


def test_始めの計画だけのときと_記録の無いとき(tmp_path):
    root = C.make(tmp_path / "r")
    wb = build(root, tmp_path)
    assert [n for n in wb.sheetnames if "の差" in n] == []
    warn = PV.build({}, DOC, tmp_path / "x.xlsx", root=root)
    assert len(warn) == 1 and not (tmp_path / "x.xlsx").exists()


def test_1_頁より長い節は_行の間で分け_金額は次の頁でも右に寄せる(tmp_path):
    import anchor_sheet as AS
    import design_books as DB
    bk = DB.Book("試験", [("案件", "—")], [], "")
    table = PV._table("費用", "費用", ["番号", "工程", "前", "後", "差"], [[f"工程 {i}", "1", "2", "+1"] for i in range(80)])
    ws = AS.add_table(bk, "長い表", "説明", "題", [("きっかけ", [("", [(2, 6, ["文"])])]), table], "review", {"費用": (4, 5, 6)})
    assert len(ws.row_breaks.brk) >= 2 and ws.cell(6, 1).value == "費用"   # 1 頁より長い節は、次の頁へ送らずにその場から書く
    rows = [r for r in range(5, ws.max_row + 1) if str(ws.cell(r, 2).value).startswith("費用 ")]
    assert len(rows) == 80 and {ws.cell(r, 4).alignment.horizontal for r in rows} == {"right"}


@pytest.mark.parametrize("first", [20, 50, 90, 100])
def test_頁の分け方は_どの頁も高さを越えず_長い節も見出しだけを残さない(first):
    import anchor_sheet as AS
    row = lambda label, kind, h: {"label": label, "kind": kind, "height": h}   # noqa: E731
    rows = [row("短い", "", 15), row("長い", "head", 10), *[row(None, "", 10) for _ in range(25)], row("次", "head", 10), row(None, "", 30)]
    pages = AS._whole(rows, first, 100)
    assert [x for p in pages for x in p] == rows and all(pages)
    assert [sum(x["height"] for x in p) <= (100 if i else first) for i, p in enumerate(pages)] == [True] * len(pages)
    assert not any(p[-1]["kind"] == "head" for p in pages) and [x["label"] for x in pages[-1]][-2:] == ["次", None]


def test_2_頁に入らない差は知らせる(two, tmp_path):
    root = copied(two, tmp_path)
    C.human(root, "2", asks=C.ASKS * 12)
    warn = PV.build({"plan-reviews": C.read(root, PV.FILE)}, DOC, tmp_path / "x.xlsx", root=root)
    assert len(warn) == 1 and "2 頁" in warn[0]


@pytest.mark.parametrize("case", ["two", "sample"])
def test_改行と体裁の検査に_致命も警告も出ない(case, tmp_path, request):
    import visual_check as V
    p = tmp_path / "DOC-P21_計画の見直し.xlsx"
    request.getfixturevalue(case)[1].save(p)
    rep = V.Rep(p, tmp_path)
    V.check_xlsx(p, rep)
    assert [(x["level"], x["code"], x["msg"]) for x in rep.issues] == []


def test_承認した版が無い案は_前が無いと分かる差の形で出る(two, tmp_path):
    """雛形（空の原本）と、始めの計画を承認しないまま起こした案。様式の全部の節を出す。"""
    (tmp_path / "docs").mkdir()
    row = {**PV.review(two[0], "2"), "alternatives": [], "asks": []}
    assert PV.build({"plan-reviews": {"reviews": [row]}}, DOC, tmp_path / "x.xlsx", root=tmp_path) == []
    got = lines(load_workbook(tmp_path / "x.xlsx")["2.第 2 版の差"])
    assert got[2] == "比べる計画|前: 承認した版が無い。後: 第 2 版（この案）。"
    heads = lambda rows: list(dict.fromkeys(x.split("|")[0] for x in rows if x.split("|")[0]))   # noqa: E731  2 頁目の頭の繰り返しは数えない
    assert heads(got) == heads(MOCK)
