"""改版履歴と表紙の名前の単体の試験（内の輪）。仕様は specs/byname.yaml。人の名前は全部架空。"""
import pathlib
import subprocess

import pytest
import yaml

import doc_map
import people
import render_forms
import render_slides as RS
import revisions as REV

HERE = pathlib.Path(__file__).resolve().parent
ROWS = [{"id": "SH-01", "name": "山田 花子", "role": "発注元の責任者", "dept": "情報システム部", "side": "発注元"},
        {"id": "SH-11", "name": "佐藤 一郎", "role": "要件定義の担当", "dept": "開発 1 部", "side": "開発側"},
        {"id": "SH-12", "name": "鈴木 次郎", "role": "画面の担当", "dept": "開発 1 部", "side": "開発側"},
        {"id": "SH-13", "name": "高橋 三郎", "role": "開発側の PM", "dept": "PM 部", "side": "開発側"}]
PP = people.People(ROWS)
V1 = {"version": "req/v1", "date": "2027-01-10", "approved_by": "SH-01", "changes": [{"by": "SH-11", "summary": "初版", "reviewed_by": "SH-13"}]}
V2 = {"version": "req/v2", "date": "2027-02-01", "kind": "内容", "reason": "レビューの指摘", "approved_by": "SH-01",
      "changes": [{"by": "SH-12", "place": "画面一覧", "summary": "画面を足した", "reviewed_by": ["SH-13", "SH-11"]},
                  {"by": "SH-11", "place": "3 章", "summary": "業務の流れを足した", "reviewed_by": "SH-13"}]}


def rows(tmp_path, *recs, working=("v2案", "作成中")):
    """タグの無い案件の改版履歴（recs の版と、いまの版の案）。"""
    if not (tmp_path / ".git").exists():
        subprocess.run(["git", "-C", str(tmp_path), "init", "-q"], check=True)
    return REV.rows(tmp_path, "DOC-R01", "req", [], working, "2027-03-01", PP.byname, list(recs))


def test_BN_UT_01_名前を引く入口は参画者の表の名前を返す():
    assert PP.byname("SH-01") == "山田 花子" and PP.name("SH-01") == "発注元の責任者"


def test_BN_UT_02_列の順と表の行の順(tmp_path):
    assert [c[1] for c in REV.COLUMNS] == ["版", "日付", "改版した所", "変更の概要", "改版者", "レビュー者", "承認者"]
    t = REV.table_rows(rows(tmp_path, V1, working=None))
    assert t == [["v1", "2027-01-10", "全体", "初版", "佐藤 一郎", "高橋 三郎", "山田 花子"]]


def test_BN_UT_03_直した件ごとに1行で版と日付と承認者は同じ(tmp_path):
    r = rows(tmp_path, V1, V2)
    assert [(x["version"], x["author"], x["place"]) for x in r] == [
        ("v1", "佐藤 一郎", "全体"), ("v2案", "鈴木 次郎", "画面一覧"), ("v2案", "佐藤 一郎", "3 章")]
    assert {(x["date"], x["approver"]) for x in r[1:]} == {("2027-02-01", "山田 花子")}


def test_BN_UT_04_種別はどの行にも出し理由は版の最初の行だけ(tmp_path):
    a, b = rows(tmp_path, V1, V2)[1:]
    assert a["summary"] == "（内容の改訂）画面を足した（理由: レビューの指摘）"
    assert b["summary"] == "（内容の改訂）業務の流れを足した"


def test_BN_UT_05_レビュー者が何人かいればつなぐ(tmp_path):
    assert rows(tmp_path, V1, V2)[1]["reviewer"] == "高橋 三郎、佐藤 一郎"


ROW = ["v2", "2027-02-01", "3 章", "業務の流れを足した", "佐藤 一郎", "高橋 三郎", "山田 花子"]


def test_BN_UT_06_Excel_のシートは横向きの7列で幅も同じ定義から():
    from openpyxl import Workbook
    wb = Workbook()
    ws = render_forms.revision_sheet(wb, [ROW])
    assert render_forms.REV_HEAD is REV.HEAD and [c.value for c in ws[3]] == REV.HEAD and [c.value for c in ws[4]] == ROW
    assert ws.page_setup.orientation == "landscape"
    assert [ws.column_dimensions[c].width for c in "ABCDEFG"] == [c[2] for c in REV.COLUMNS]


def test_BN_UT_07_様式の改訂者には改版者を入れ_改版した所は改訂内容に添える():
    from docx import Document
    d = Document()
    t = d.add_table(rows=2, cols=4)
    for j, h in enumerate(["版数", "改訂日付", "改訂者", "改訂内容"]):
        t.rows[0].cells[j].text = h
    assert render_forms._fill_revision_table(d, [ROW])
    got = [c.text for c in d.tables[0].rows[1].cells]
    assert got[:3] == ["v2", "2027-02-01", "佐藤 一郎"] and got[3].startswith("［3 章］業務の流れを足した")


@pytest.mark.parametrize("given,want", [([ROW], ROW), ([], ["—", "—", "—", REV.NONE_YET, "—", "—", "—"])])
def test_BN_UT_08_様式に改訂の表が無ければ末尾に7列の表を足す(given, want):
    from docx import Document
    d = Document()
    render_forms._append_revisions(d, given, {})
    assert [[c.text for c in r.cells] for r in d.tables[-1].rows] == [REV.HEAD, want]


def test_BN_UT_09_表紙の作成者は初版の改版者でレビュー者と承認者はいまの版から(tmp_path):
    v1 = {**V1, "approved_by": "SH-12", "changes": [*V1["changes"], {"by": "SH-12", "place": "4 章", "summary": "初版の画面"}]}
    got = dict(REV.byline(rows(tmp_path, v1, V2), PP))
    assert list(got) == ["作成者", "レビュー者", "承認者"]
    assert [x.split("（")[0] for x in got["作成者"].split("、")] == ["佐藤 一郎", "鈴木 次郎"]
    assert "高橋 三郎" in got["レビュー者"] and "佐藤 一郎" in got["レビュー者"]
    assert got["承認者"].startswith("山田 花子") and "鈴木" not in got["承認者"]


def test_BN_UT_10_所属は表紙だけに添える(tmp_path):
    r = rows(tmp_path, V1, working=("v1案", "作成中"))
    assert dict(REV.byline(r, PP))["承認者"] == "山田 花子（発注元 情報システム部）" and r[0]["approver"] == "山田 花子"


def test_BN_UT_11_この文書についての段落に読む人の後ろで並ぶ(tmp_path):
    d = {"purpose": "目的の文。", "readers": [{"who": "発注元", "why": "決める"}]}
    by = REV.byline(rows(tmp_path, V1, working=("v1案", "作成中")), PP)
    assert [h for h, _ in doc_map.about_sentences({**d, "byline": by})] == ["目的", "読む人", "作成者", "レビュー者", "承認者"]
    assert [h for h, _ in doc_map.about_sentences(d)] == ["目的", "読む人"] and REV.byline([], PP) == []


def test_BN_UT_12_表紙の人が変わるとスライドの指紋が変わる():
    a, b = [("承認者", "山田 花子（発注元 情報システム部）")], [("承認者", "山田 花子（発注元 経営企画部）")]
    assert RS.revisions_digest([ROW], byline=a) != RS.revisions_digest([ROW], byline=b)
    assert RS.revisions_digest([ROW], True, byline=a) != RS.revisions_digest([ROW], True, byline=b)


@pytest.mark.parametrize("name", [None, "", " ", "P-07", "未定", "TBD", "未確認"])
def test_BN_UT_13_名前が分からない人は役割と未確認(name):
    pp = people.People([{"id": "SH-21", "role": "業務の担当", "dept": "営業部", "side": "発注元", "name": name}])
    assert pp.byname("SH-21") == "業務の担当（名前は未確認）"
    assert pp.with_org("SH-21") == "業務の担当（名前は未確認）（発注元 営業部）"
    assert pp.byname("SH-99") == "名前は未確認"


def test_BN_UT_14_ID_でない文字は改版者とレビュー者に出さない(tmp_path):
    r = rows(tmp_path, {**V1, "approved_by": "開発側の PM", "changes": [{"by": "Claude", "summary": "初版", "reviewed_by": "AI のレビュー"}]},
             working=("v1案", "作成中"))[0]
    assert (r["author"], r["reviewer"], r["approver"]) == ("名前は未確認", "名前は未確認", "開発側の PM")


def test_BN_UT_15_前からの記録は未記入で1行(tmp_path):
    old = [{"version": "req/v1", "summary": "初版", "approved_by": "SH-01"},
           {"version": "req/v2", "kind": "内容", "summary": "画面を足した", "approved_by": "SH-01"},
           {"version": "req/v2", "kind": "内容", "summary": "帳票を足した", "approved_by": "SH-01"}]
    assert [(r["place"], r["summary"], r["author"], r["reviewer"], r["approver"]) for r in rows(tmp_path, *old)] == [
        ("全体", "初版", "未記入", "未記入", "山田 花子"),
        ("未記入", "（内容の改訂）画面を足した。帳票を足した", "未記入", "未記入", "山田 花子")]


def test_BN_UT_16_概要と_changes_の両方があれば概要を落とさない(tmp_path):
    r = rows(tmp_path, V1, {**V2, "summary": "レビューの指摘 5 件を直した"})[1:]
    assert r[0]["summary"].startswith("（内容の改訂）レビューの指摘 5 件を直した。画面を足した") and "5 件" not in r[1]["summary"]


def test_BN_UT_17_名前が同じ人だけ役割を添える():
    pp = people.People([{"id": "SH-33", "name": "佐藤", "role": "帳票の担当"}, {"id": "SH-34", "name": "佐藤", "role": "試験の担当"},
                        {"id": "SH-31", "name": "佐藤 一郎", "role": "要件定義の担当"}])
    assert [pp.byname(i) for i in ("SH-33", "SH-34", "SH-31")] == ["佐藤（帳票の担当）", "佐藤（試験の担当）", "佐藤 一郎"]


@pytest.mark.parametrize("row", [{}, {"name": "P-07"}, {"name": "[メール]"}, {"name": "調整中"}])
def test_BN_UT_18_名前も役割も無い人は_ID_を出さない(row):
    assert people.People([{"id": "SH-21", **row}]).byname("SH-21") == "名前は未確認"


def found(root, *recs, tags=(), release=None, gate=None, people_=None):
    """[(出し方, 文)]。出し方は 誤り（いつもエラー）か E4。"""
    if tags:
        G = ["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid"]
        subprocess.run([*G, "init", "-q"], check=True)
        subprocess.run([*G, "commit", "-q", "--allow-empty", "-m", "x"], check=True)
        for t in tags:
            subprocess.run([*G, "tag", t], check=True)
    return REV.people_problems(root, list(recs), PP.by_id if people_ is None else people_, release, gate)


def lacking(**kw):
    c = {"by": "SH-11", "place": "3 章", "summary": "足した", "reviewed_by": "SH-13", **kw}
    return {**V2, "changes": [{k: v for k, v in c.items() if v}]}


@pytest.mark.parametrize("key,word", [("by", "改版者"), ("place", "改版した所"), ("reviewed_by", "レビュー者")])
def test_BN_UT_19_2版目からの抜けを言う(tmp_path, key, word):
    (rule, msg), = found(tmp_path, lacking(**{key: None}))
    assert rule == "E4" and word in msg and "req/v2" in msg
    assert not found(tmp_path, lacking())


def test_BN_UT_20_誤字だけの版はレビュー者を求めず横線にする(tmp_path):
    typo = {**lacking(reviewed_by=None), "kind": "誤字・体裁"}
    assert not found(tmp_path, typo)
    assert [r["reviewer"] for r in rows(tmp_path, V1, typo)] == ["高橋 三郎", "—"]
    assert rows(tmp_path, V1, lacking(reviewed_by=None))[1]["reviewer"] == "未記入"


def test_BN_UT_22_承認がこれからの版は_changes_が無くても止める(tmp_path):
    new = {"version": "req/v2", "kind": "内容", "reason": "r", "summary": "s", "approved_by": "SH-01"}
    assert [r for r, _ in found(tmp_path, new, tags=["req/v1"], release="req", gate="req/v2")] == ["E4"]


def test_BN_UT_24_人でない文字と表に無い_ID_はいつも誤り(tmp_path):
    assert [r for r, _ in found(tmp_path, lacking(by="AI", reviewed_by="SH-98"))] == ["誤り", "誤り"]
    assert [r for r, _ in found(tmp_path, {**lacking(), "approved_by": "SH-97"})] == ["誤り"]
    assert not found(tmp_path, {**lacking(), "approved_by": "発注元の責任者"})   # 承認者の役割の名前は前からの書き方
    assert not found(tmp_path, lacking(reviewed_by="SH-98"), people_={})


def test_BN_UT_36_表に無い承認者の名前は出さずいつも誤り(tmp_path):
    r = rows(tmp_path, {**V1, "approved_by": "田中 実"}, working=("v1案", "作成中"))
    assert r[0]["approver"] == "名前は未確認" and dict(REV.byline(r, PP))["承認者"] == "名前は未確認"
    (rule, msg), = found(tmp_path, {**V1, "approved_by": "田中 実"})
    assert rule == "誤り" and "req/v1" in msg and "田中 実" in msg and "参画者の表" in msg
    assert [x for x, _ in found(tmp_path, {**V1, "approved_by": "田中 実"}, people_={})] == ["誤り"]   # 表がまだ無くても見る
    for ok in ("発注元の責任者", "情報システム部", "開発側の PM", "発注元", "山田花子"):   # 表の役割・部署・名前と、決まった立場の言い方
        assert not found(tmp_path, {**V1, "approved_by": ok}), ok
        assert rows(tmp_path, {**V1, "approved_by": ok}, working=("v1案", "作成中"))[0]["approver"] == ok


@pytest.mark.parametrize("changes", [{"by": "SH-11"}, [], ["直した"], [{"by": "SH-11", "approved_by": "SH-01"}]])
def test_BN_UT_25_changes_の形の誤り(tmp_path, changes):
    p = tmp_path / REV.FILE
    p.parent.mkdir(parents=True)
    p.write_text(yaml.safe_dump({"revisions": [{**V1, "changes": changes}]}, allow_unicode=True), encoding="utf-8")
    bad, = REV.problems(tmp_path)
    assert "changes" in bad


def test_BN_UT_26_同じ文書の同じ版で承認者が違えば言う(tmp_path):
    a, b = lacking(), {**lacking(place="4 章"), "approved_by": "SH-13"}
    (rule, msg), = found(tmp_path, a, b)
    assert rule == "E4" and "承認者" in msg
    assert not found(tmp_path, {**a, "docs": ["DOC-R01"]}, {**b, "docs": ["DOC-R02"]})


def test_BN_UT_27_様式の改訂内容の終わりにレビュー者と承認者を添える():
    from docx import Document
    d = Document()
    t = d.add_table(rows=1, cols=4)
    for j, h in enumerate(["版数", "改訂日付", "改訂者", "改訂内容"]):
        t.rows[0].cells[j].text = h
    render_forms._fill_revision_table(d, [ROW])
    assert t.rows[1].cells[3].text == "［3 章］業務の流れを足した（レビュー 高橋 三郎、承認 山田 花子）"


def test_BN_UT_28_表紙の無い_Excel_の2行目に3人を出す():
    from openpyxl import Workbook

    import intake
    by = [("作成者", "佐藤 一郎"), ("レビュー者", "高橋 三郎"), ("承認者", "山田 花子")]
    wb = Workbook()
    ws, plain = render_forms.revision_sheet(wb, [ROW], by), render_forms.revision_sheet(Workbook(), [ROW], [])
    assert ws["A2"].value == "作成者: 佐藤 一郎　レビュー者: 高橋 三郎　承認者: 山田 花子" and plain["A2"].value is None
    same = lambda x: ([c.value for c in x[3]], x.freeze_panes, x.auto_filter.ref, x.print_title_rows, x.max_row)   # noqa: E731
    assert same(ws) == same(plain) and ws.title in intake.SKIP_SHEETS
    wb2 = Workbook()
    wb2.active.title = "表紙"
    assert render_forms.revision_sheet(wb2, [ROW], by)["A2"].value is None


@pytest.mark.parametrize("log,want", [
    ([("v1", "鈴木 次郎", "レビュー")], ["高橋 三郎"]),
    ([("v1", "鈴木 次郎", "レビュー"), ("v1案", "高橋三郎", "レビュー")], []),   # 空白の違いは同じ人
    ([("v1", "開発側の PM", "レビュー")], []), ([("v1", "PM 部", "レビュー")], []),   # 役割か部署で書いてある
    ([("v2", "鈴木 次郎", "レビュー")], []), ([("v1", "鈴木 次郎", "指摘の対応")], []), ([], [])])
def test_BN_UT_29_記録表にいないレビュー者(tmp_path, log, want):
    r = rows(tmp_path, V1, working=("v1案", "作成中"))
    assert [n for _, n in REV.not_in_ledger(r, [dict(zip(("version", "person", "work"), x)) for x in log], PP)] == want


def test_BN_UT_30_抜けの文だけで直す所が分かる(tmp_path):
    rec = {**V2, "docs": ["DOC-R01", "DOC-R02"], "changes": [lacking()["changes"][0], {"by": "SH-11", "summary": "画面を足した"}]}
    old = {k: v for k, v in V2.items() if k != "changes"}
    (_, a), = found(tmp_path, rec)
    assert all(w in a for w in ("req/v2", "DOC-R01・DOC-R02", "2 件目", "place", "reviewed_by", "役割だけの行")) and "by・" not in a
    (_, b), = found(tmp_path, old)
    assert all(w in b for w in ("req/v2", "req の全部の文書", "1 件目", "changes", "by・place・reviewed_by"))


def test_BN_UT_31_名前の無い人は_ID_で書けば通る(tmp_path):
    pp = {**PP.by_id, "SH-21": {"id": "SH-21", "role": "業務の担当"}}
    assert not found(tmp_path, lacking(by="SH-21"), people_=pp)
    assert [r for r, _ in found(tmp_path, lacking(by="業務の担当（名前は未確認）"), people_=pp)] == ["誤り"]


LONG = "Alexandria Montgomery-Featherstonehaugh"


def test_BN_UT_32_Excel_の行の高さは長い外国の名前に足りる():
    from openpyxl import Workbook

    import doc_layout as DL
    ws = render_forms.revision_sheet(Workbook(), [[*ROW[:4], LONG, *ROW[5:]], ROW], [])
    size = DL.font_size(ws["E4"])
    assert ws.row_dimensions[4].height >= DL.row_height_pt(3, size) > ws.row_dimensions[5].height


def test_BN_UT_33_スライドの名前の列は長い姓を途中で折らない():
    from pptx.util import Inches, Pt
    assert abs(sum(RS.REV_WIDTHS) - 12.3) < 0.01
    ws = RS.col_ws(RS.W - 2 * RS.MARGIN, RS.REV_WIDTHS)   # 余りを配り直した後の、実物の列の幅
    for k in (4, 5):   # 1 語が升の内側より広いと、PowerPoint が語の途中で折る
        assert Pt(RS.SIZES["table"]) * RS.text_width_em("Featherstonehaugh") * 1.15 <= ws[k] - Inches(0.14), ws[k] / 914400


def _word(form: bool):
    from docx import Document
    d = Document()
    if form:
        t = d.add_table(rows=1, cols=4)
        for j, h in enumerate(["版数", "改訂日付", "改訂者", "改訂内容"]):
            t.rows[0].cells[j].text = h
        render_forms._fill_revision_table(d, [ROW, ROW])
    else:
        render_forms._append_revisions(d, [ROW, ROW], {})
    return d, d.tables[-1]


@pytest.mark.parametrize("form", [True, False])
def test_BN_UT_34_Word_の表は見出しを繰り返し行を切らない(form):
    from docx.oxml.ns import qn
    _, t = _word(form)
    has = lambda r, tag: r._tr.trPr is not None and r._tr.trPr.find(qn(tag)) is not None   # noqa: E731
    assert has(t.rows[0], "w:tblHeader") and not has(t.rows[1], "w:tblHeader")
    assert all(has(r, "w:cantSplit") for r in t.rows)


def test_BN_UT_35_末尾に足す表の列の幅():
    d, t = _word(False)
    s = d.sections[0]
    w = [c.width for c in t.rows[1].cells]
    assert max(w) == w[3] and sum(w) <= s.page_width - s.left_margin - s.right_margin
    assert w[1].cm >= 2.2 and w[2].cm >= 2.2 and min(w[4:]).cm >= 2.1   # 日付・見出し「改版した所」・4 字の名前が 1 行に入る
    assert t.autofit   # 固定すると、長い 1 語の名前が語の途中で折れる（本物の Word で見た）


def test_仕様の行には全部試験がある():
    items = yaml.safe_load((HERE / "specs/byname.yaml").read_text(encoding="utf-8"))["items"]
    have = " ".join(n for n in globals() if n.startswith("test_"))
    assert not [i["id"] for i in items if i["id"].replace("-", "_") not in have]
