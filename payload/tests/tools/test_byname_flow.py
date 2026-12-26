"""改版履歴と表紙の名前のシナリオ（外の輪。features/byname.feature）。人の名前は全部架空。"""
import html
import os
import pathlib
import re
import subprocess
import sys

import pytest
import yaml
from pytest_bdd import given, parsers, scenarios, then, when

import people
import render
import revisions as REV
import spec_check

HERE = pathlib.Path(__file__).resolve().parent
scenarios(str(HERE / "features/byname.feature"))

CATALOG = HERE.parents[1] / "docs/documents.yaml"
SRC = "docs/01-requirements/02-business/business-requirements.yaml"
WHO = {"山田 花子": {"id": "SH-01", "role": "発注元の責任者", "dept": "情報システム部", "side": "発注元"},
       "佐藤 一郎": {"id": "SH-11", "role": "要件定義の担当", "dept": "開発 1 部", "side": "開発側"},
       "鈴木 次郎": {"id": "SH-12", "role": "画面の担当", "dept": "開発 1 部", "side": "開発側"},
       "高橋 三郎": {"id": "SH-13", "role": "開発側の PM", "dept": "PM 部", "side": "開発側"}}


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


def write(root, rel, data):
    p = pathlib.Path(root) / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def names(text):
    return [x.strip() for x in text.split("・")]


@pytest.fixture
def case(tmp_path):
    """root: 案件、ids: 名前 → 人の ID、revs: 改版の記録、rows: 改版履歴の行。"""
    git(tmp_path, "init", "-q")
    write(tmp_path, SRC, "processes: []\n")
    return {"root": tmp_path, "ids": {}, "revs": []}


def save_people(case, rows):
    case["ids"].update({r["name"]: r["id"] for r in rows if r.get("name")})
    write(case["root"], people.PEOPLE_FILE, {"items": rows})


def save_revisions(case, *recs):
    case["revs"] += recs
    write(case["root"], REV.FILE, {"revisions": case["revs"]})


def tag(case, name):
    git(case["root"], "add", "-A")
    git(case["root"], "commit", "-qm", name)
    git(case["root"], "tag", name)


def history(case, doc="DOC-R01", prefix="req", src=SRC, working=None):
    pp = people.load(case["root"])
    return REV.rows(case["root"], doc, prefix, [src], working, "2027-03-01", pp.byname)


@given(parsers.re(r"参画者の表に (?P<who>.+) がいる"))
def _people(case, who):
    save_people(case, [{**WHO[n], "name": n} for n in names(who)])


@given(parsers.re(r"req/v2 で (?P<a>.+?) が「(?P<pa>.+?)」を、(?P<b>.+?) が「(?P<pb>.+?)」を直し、(?P<rv>.+?) が見て、(?P<ap>.+?) が承認した"))
def _two(case, a, pa, b, pb, rv, ap):
    i = case["ids"]
    save_revisions(case,
                   {"version": "req/v1", "date": "2027-01-10", "approved_by": i[ap],
                    "changes": [{"by": i[a], "summary": "初版", "reviewed_by": i[rv]}]},
                   {"version": "req/v2", "date": "2027-02-01", "kind": "内容", "reason": "レビューの指摘", "approved_by": i[ap],
                    "changes": [{"by": i[a], "place": pa, "summary": "業務の流れを足した", "reviewed_by": i[rv]},
                                {"by": i[b], "place": pb, "summary": "画面を 1 つ足した", "reviewed_by": i[rv]}]})
    tag(case, "req/v1")
    write(case["root"], SRC, "processes: [{id: BP-01, name: 受注}]\n")
    if (case["root"] / PLAN).exists():
        write(case["root"], PLAN, plan("2027-04-30"))
    tag(case, "req/v2")


@when("業務要件定義書の改版履歴を作る")
def _history(case):
    case["rows"] = history(case)


def of(case, ver):
    return [r for r in case["rows"] if r["version"] == ver]


@then(parsers.re(r"(?P<ver>v\d+) の行は (?P<n>\d+) 行で、改版者は順に (?P<who>.+) である"))
def _authors(case, ver, n, who):
    assert len(of(case, ver)) == int(n) and [r["author"] for r in of(case, ver)] == names(who)


@then(parsers.re(r"(?P<ver>v\d+) の行の改版した所は順に (?P<places>.+) である"))
def _places(case, ver, places):
    assert [r["place"] for r in of(case, ver)] == names(places)


@then(parsers.re(r"(?P<ver>v\d+) のどの行も、レビュー者は (?P<rv>.+?)、承認者は (?P<ap>.+?)、日付は (?P<day>[\d-]+) である"))
def _same(case, ver, rv, ap, day):
    assert {(r["reviewer"], r["approver"], r["date"]) for r in of(case, ver)} == {(rv, ap, day)}


# ---------------------------------------------------------------- 成果物を作って、4 つの形式から読む
PLAN = "docs/01-requirements/04-plan/plan.yaml"


def plan(end):
    return {"schedule": [{"wbs": "1", "task": "要件定義", "start": "2027-01-10", "end": end}]}


def add_sources(case, *ids):
    """目録を ids の文書だけにして、原本を置く。"""
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    cat["documents"] = [d for d in cat["documents"] if d["id"] in ids]
    write(case["root"], "docs/documents.yaml", cat)
    write(case["root"], "project.yaml", {"project": {"name": "試しの案件", "customer": "発注元 A", "business": "main"}})


@given("PJ 計画書と要件定義書の様式の原本がある")
def _plan(case):
    add_sources(case, "DOC-P01", "DOC-R00-DS")
    write(case["root"], PLAN, plan("2027-03-31"))


@when("成果物を全部作る")
def _render(case):
    case["out"] = case["root"] / "deliverables"
    case["res"] = render.render(case["root"], case["out"], today="2027-03-01", office_fit="off")


def file_of(case, doc, ext):
    hits = sorted(p for p in case["out"].rglob(f"{doc}_*.{ext}") if "_レビュー" not in str(p))
    assert len(hits) == 1, f"{doc}.{ext}: {hits}"
    return hits[0]


def squeeze(rows_):
    """比べない違いを落とす: 折り返しと空白・文書ごとに違う〔原本の変更 N 件〕・スライドが文の終わりに付ける「。」（前からの書き方）。"""
    return [[re.sub(r"\s+|〔原本の変更[^〕]*〕|。$", "", str(c or "")) for c in r] for r in rows_]


def table_in(path) -> list[list[str]]:
    """改版履歴の表（見出しの行から）。空白と〔原本の変更 N 件〕は文書ごとに違ってよいので落とす。"""
    if path.suffix == ".html":
        t = re.search(r'(?s)<table class="rt rev">(.*?)</table>', path.read_text(encoding="utf-8")).group(1)
        return squeeze([[html.unescape(re.sub(r"<[^>]+>", "", c)) for c in re.findall(r"(?s)<t[hd][^>]*>(.*?)</t[hd]>", r)]
                        for r in re.findall(r"(?s)<tr>(.*?)</tr>", t)])
    if path.suffix == ".xlsx":
        from openpyxl import load_workbook
        return squeeze([[c.value for c in r] for r in load_workbook(path)["改版履歴"].iter_rows(min_row=3)])
    if path.suffix == ".docx":
        from docx import Document
        t = next(t for t in reversed(Document(str(path)).tables) if t.rows[0].cells[0].text == "版")
        return squeeze([[c.text for c in r.cells] for r in t.rows])
    from pptx import Presentation
    out = []
    for s in Presentation(str(path)).slides:
        if s.shapes.title is not None and s.shapes.title.text.startswith("改版履歴"):
            for sh in s.shapes:
                if sh.has_table:
                    got = [[c.text for c in r.cells] for r in sh.table.rows]
                    out += got if not out else got[1:]
    return squeeze(out)


@then(parsers.re(r"PJ 計画書の HTML・PowerPoint・Excel と、要件定義書の様式の Word の改版履歴が、同じ (?P<n>\d+) 行である"))
def _four(case, n):
    assert not case["res"]["errors"], case["res"]["errors"]
    case["tables"] = {x: table_in(file_of(case, d, x)) for d, x in (("DOC-P01", "html"), ("DOC-P01", "pptx"), ("DOC-P01", "xlsx"),
                                                                    ("DOC-R00-DS", "docx"))}
    first = case["tables"]["html"][1:]
    assert len(first) == int(n) and [r[4] for r in first] == ["佐藤一郎", "佐藤一郎", "鈴木次郎"]
    assert {k: v[1:] for k, v in case["tables"].items()} == {k: first for k in case["tables"]}


@then(parsers.re(r"どの形式の見出しも (?P<cols>.+) である"))
def _head(case, cols):
    assert {k: v[0] for k, v in case["tables"].items()} == {k: names(cols) for k in case["tables"]}


# ---------------------------------------------------------------- 表紙（この文書について）
@given(parsers.re(r"req/v1 を (?P<a>.+?) が作り、(?P<rv>.+?) が見て、(?P<ap>.+?) が承認する"))
def _first(case, a, rv, ap):
    i = case["ids"]
    save_revisions(case, {"version": "req/v1", "date": "2027-01-10", "approved_by": i[ap],
                          "changes": [{"by": i[a], "summary": "初版", "reviewed_by": i[rv]}]})


def about_in(path) -> str:
    """「この文書について」の文字（空白は落とす）。"""
    if path.suffix == ".html":
        t = path.read_text(encoding="utf-8")
        i = t.index('<h2 id="about">')
        return re.sub(r"\s+", "", html.unescape(re.sub(r"<[^>]+>", "", t[i:t.index("<h2 ", i + 5)])))
    from pptx import Presentation
    return "".join(re.sub(r"\s+", "", sh.text_frame.text) for s in Presentation(str(path)).slides for sh in s.shapes
                   if sh.name == "この文書について" and sh.has_text_frame)


@then("PJ 計画書の HTML と PowerPoint の「この文書について」に次の行が出る")
def _cover(case, datatable):
    assert not case["res"]["errors"], case["res"]["errors"]
    for ext in ("html", "pptx"):
        t = about_in(file_of(case, "DOC-P01", ext))
        for head, name, org in datatable[1:]:
            assert re.sub(r"\s+", "", f"{head}{name}（{org}）") in t, (ext, head, t)


# ---------------------------------------------------------------- 名前が分からない人
@given(parsers.re(r"参画者の表に (?P<who>.+) と、名前の分からない「(?P<role>.+)」がいる"))
def _unknown(case, who, role):
    save_people(case, [{**WHO[n], "name": n} for n in names(who)] + [{"id": "SH-21", "role": role, "dept": "営業部", "side": "発注元"}])
    case["ids"][role] = "SH-21"


@when("業務要件定義書の改版履歴の案を作る")
def _draft(case):
    case["rows"] = history(case, working=("v1案", "作成中"))


@then(parsers.re(r"レビュー者の欄は「(?P<text>.+)」である"))
def _reviewer(case, text):
    assert {r["reviewer"] for r in case["rows"]} == {text}


@then("改版履歴のどの欄も空でなく、人の ID も出ない")
def _no_blank(case):
    cells = [c for r in REV.table_rows(case["rows"]) for c in r]
    assert all(c.strip() for c in cells) and not any("SH-" in c for c in cells), cells


# ---------------------------------------------------------------- 前からの記録
@given(parsers.re(r"前からの形の記録で、req/v1 の概要が「(?P<text>.+)」、承認者が (?P<ap>.+) である"))
def _old(case, text, ap):
    save_revisions(case, {"version": "req/v1", "date": "2027-01-10", "summary": text, "approved_by": case["ids"][ap]})


@then(parsers.re(r"行は (?P<cells>.+) の 1 行である"))
def _one_row(case, cells):
    row, = REV.table_rows(case["rows"])
    assert [row[0], *row[2:]] == names(cells)


# ---------------------------------------------------------------- 同じ姓・長い名前・外国の名前
@given("参画者の表に次の人がいる")
def _table_people(case, datatable):
    save_people(case, [{"id": i, "name": n, "role": r, "side": "開発側"} for i, n, r in datatable[1:]])


@given("req/v1 を SH-31 から SH-34 の 4 人が章ごとに作り、SH-35 と SH-01 が見て、SH-01 が承認する")
def _four_authors(case):
    save_revisions(case, {"version": "req/v1", "approved_by": "SH-01", "changes": [
        {"by": f"SH-3{k}", "place": f"{k} 章", "summary": "初版", "reviewed_by": ["SH-35", "SH-01"]} for k in (1, 2, 3, 4)]})


@then(parsers.re(r"改版者は順に(?P<who>「.+」)である"))
def _quoted_authors(case, who):
    assert [r["author"] for r in case["rows"]] == re.findall(r"「([^」]+)」", who)


# ---------------------------------------------------------------- 検査 E4
@given("req/v1 は前からの形の記録のまま承認されている")
def _approved_old(case):
    save_revisions(case, {"version": "req/v1", "summary": "初版", "approved_by": "SH-01"})
    tag(case, "req/v1")


@given("req/v2 の記録に、改版者もレビュー者も改版した所も無い")
def _blank_v2(case):
    write(case["root"], SRC, "processes: [{id: BP-01, name: 受注}]\n")
    save_revisions(case, {"version": "req/v2", "kind": "内容", "reason": "レビューの指摘", "summary": "受注を足した", "approved_by": "SH-01"})


@given("req/v1 の改版者が「Claude」、レビュー者が表に無い SH-98 である")
def _not_people(case):
    save_revisions(case, {"version": "req/v1", "approved_by": "SH-01", "changes": [{"by": "Claude", "summary": "初版", "reviewed_by": "SH-98"}]})


@when("改版の記録を検査する")
def _check(case):
    def e4(release=None, gate=None):
        return [(i["level"], i["msg"]) for i in spec_check.run(case["root"], release, False, gate).items if i["code"] == "E4"]
    case["work"], case["gate"] = e4(), e4("req", "req/v2")


@given("req/v1 の承認者に、表に無い 田中 実 を直に書いた")
def _(case):
    save_revisions(case, {"version": "req/v1", "approved_by": "田中 実", "changes": [{"by": case["ids"]["佐藤 一郎"], "summary": "初版",
                                                                                 "reviewed_by": case["ids"]["高橋 三郎"]}]})


@then("作業中でも「田中 実」がエラーになり、PJ 計画書の HTML には出ない")
def _(case):
    assert [l for l, m in case["work"] if "田中 実" in m] == ["error"], case["work"]
    text = file_of(case, "DOC-P01", "html").read_text(encoding="utf-8")
    assert "田中" not in text and "名前は未確認" in text


@then(parsers.re(r"作業中は「(?P<what>.+)」の抜けが警告で出る"))
def _warned(case, what):
    case["what"] = what
    assert [l for l, m in case["work"] if "req/v2" in m and what in m] == ["warn"], case["work"]


@then("req/v2 の承認の直前は同じ抜けがエラーになる")
def _stopped(case):
    assert [l for l, m in case["gate"] if "req/v2" in m and case["what"] in m] == ["error"], case["gate"]


@then("作業中でも「Claude」と「SH-98」がエラーになり、行を消さずに期間を終わらせる案内が付く")
def _errors(case):
    errs = [m for l, m in case["work"] if l == "error"]
    assert any("Claude" in m for m in errs) and any("SH-98" in m and "行を消さず" in m and "period" in m for m in errs), case["work"]


# ---------------------------------------------------------------- Excel の人の行・20 行
@then(parsers.re(r"PJ 計画書の Excel の「改版履歴」の 2 行目に、3 人の名前と所属が出る"))
def _sheet_people(case):
    from openpyxl import load_workbook
    assert not case["res"]["errors"], case["res"]["errors"]
    book = load_workbook(file_of(case, "DOC-P01", "xlsx"))
    assert "表紙" not in book.sheetnames
    case["sheet"] = book["改版履歴"]
    assert case["sheet"]["A2"].value == ("作成者: 佐藤 一郎（開発側 開発 1 部）　レビュー者: 高橋 三郎（開発側 PM 部）　"
                                         "承認者: 山田 花子（発注元 情報システム部）")


@then("見出しは 3 行目のままで、印刷でも各頁に見出しが繰り返る")
def _sheet_head(case):
    ws = case["sheet"]
    assert [c.value for c in ws[3]] == REV.HEAD and ws.print_title_rows.replace("$", "") == "3:3"


@given("req/v1 の記録に、20 件の直しがある")
def _twenty(case):
    save_revisions(case, {"version": "req/v1", "approved_by": "SH-01", "changes": [
        {"by": f"SH-1{1 + k % 2}", "place": f"{k + 1} 章・FR-{k + 1:03}", "reviewed_by": "SH-13",
         "summary": f"{k + 1} 件目の直し。受注の取り消しの締め時刻と、取り消した後の在庫の戻し方を、業務の流れに合わせて書き直した"} for k in range(20)]})


@then("PJ 計画書の PowerPoint の改版履歴は 2 枚以上で、どの枚にも見出しがあり、20 行が全部出る")
def _pages(case):
    from pptx import Presentation
    assert not case["res"]["errors"], case["res"]["errors"]
    case["tables"] = [sh.table for s in Presentation(str(file_of(case, "DOC-P01", "pptx"))).slides
                      if s.shapes.title is not None and s.shapes.title.text.startswith("改版履歴") for sh in s.shapes if sh.has_table]
    text = [[re.sub(r"\s", "", c.text) for c in r.cells] for t in case["tables"] for r in t.rows]
    assert len(case["tables"]) >= 2 and text.count(REV.HEAD) == len(case["tables"])
    assert [r[2] for r in text if r != REV.HEAD] == [f"{k + 1}章・FR-{k + 1:03}" for k in range(20)]


@then("改版履歴の表の字は、決めた下限より小さくない")
def _type_size(case):
    import render_slides
    sizes = {r.font.size.pt for t in case["tables"] for row in t.rows for c in row.cells for p in c.text_frame.paragraphs for r in p.runs if r.font.size}
    assert sizes and min(sizes) >= render_slides.MIN_PT, sizes


# ---------------------------------------------------------------- レビュー記録表との突き合わせ
@given(parsers.re(r"PJ 計画書の (?P<ver>\S+) のレビュー記録表に、レビューをした人として (?P<who>.+) だけがいる"))
def _ledger(case, ver, who):
    import review_sheet
    import test_review_sheet
    p = case["root"] / "deliverables/10-PJ管理/DOC-P01_PJ計画書" / review_sheet.DP.REVIEW / "DOC-P15_レビュー指摘表_DOC-P01_PJ計画書.xlsx"
    p.parent.mkdir(parents=True)
    test_review_sheet._ledger(p, {"id": "DOC-P01", "name": "PJ 計画書"}, [], log=[
        {"round": 1, "rtype": "客先", "version": ver, "person": who, "work": "レビュー", "date": "2027-01-09", "hours": 1}])


@then(parsers.re(r"(?P<who>.+) が PJ 計画書の v1 のレビュー記録表にいないことが、警告で出る"))
def _not_in_ledger(case, who):
    got = [w for w in case["res"]["warnings"] if "レビュー記録表" in w and who in w]
    assert len(got) == 1 and "DOC-P01" in got[0] and "v1" in got[0], case["res"]["warnings"]


# ---------------------------------------------------------------- 要件・設計・テスト・PJ 管理から 1 つずつ
@given("業務要件定義書・機能一覧・全体テスト計画書・PJ 計画書の原本がある")
def _four_docs(case):
    add_sources(case, "DOC-R01", "DOC-D11", "DOC-T01", "DOC-P01")
    write(case["root"], PLAN, plan("2027-03-31"))
    write(case["root"], "docs/02-design/01-functions/functions.yaml", {
        "meta": {"title": "機能一覧", "renders_to": [{"doc": "DOC-D11", "part": "1"}]},
        "items": [{"id": "FN-001", "name": "受注登録", "input": ["受注番号"], "process": ["登録する"], "output": ["受注"]}]})
    write(case["root"], "docs/01-requirements/03-system/test-plan.yaml", {
        "meta": {"title": "全体テスト計画", "renders_to": [{"doc": "DOC-T01", "part": "1"}]},
        "items": [{"id": "TP-01", "name": "単体テスト"}]})


@given(parsers.re(r"要件の初版は (?P<a>.+?) が、設計の初版は (?P<b>.+?) が作り、どちらも (?P<rv>.+?) が見て (?P<ap>.+?) が承認する"))
def _two_gates(case, a, b, rv, ap):
    i = case["ids"]
    save_revisions(case, *[{"version": f"{g}/v1", "approved_by": i[ap], "changes": [{"by": i[who], "summary": "初版", "reviewed_by": i[rv]}]}
                           for g, who in (("req", a), ("spec", b))])


@then("4 つの文書の HTML の表紙と改版履歴の改版者は次のとおりである")
def _each_area(case, datatable):
    for doc, who in datatable[1:]:
        p, name = file_of(case, doc, "html"), re.sub(r"\s", "", who)
        assert f"作成者{name}（" in about_in(p), (doc, about_in(p))
        assert [r[4:] for r in table_in(p)[1:]] == [[name, "高橋三郎", "山田花子"]], doc


# ---------------------------------------------------------------- 公開の守り（Pages の組み立て。本物の命令を、答えを決めた gh で動かす）
TABLES = {"架空の印が無い": {"meta": {"title": "ステークホルダー"}, "items": [{"id": "SH-01", "name": "山田 花子"}, {"id": "SH-11", "name": "佐藤 一郎"}]},
          "架空の印がある": {"meta": {"names": "fictional"}, "items": [{"id": "SH-01", "name": "山田 花子"}]},
          "一部の人の行だけに印がある": {"items": [{"id": "SH-01", "name": "山田 花子", "names": "fictional"}, {"id": "SH-11", "name": "佐藤 一郎"}]}}
TABLES |= {"役割だけで名前が無い": {"items": [{"id": "SH-01", "role": "発注元の責任者"}, {"id": "SH-11", "role": "担当", "name": "P-07"}]},
           "読めない": "items: [", "印はあるが、承認者に表に無い名前を直に書いた": TABLES["架空の印がある"]}
ANSWER = {"公開": ("public", "true"), "サイトだけ公開": ("private", "true"), "非公開": ("private", "false"), "分からない": ("", "")}   # (リポジトリ, サイトの public)


@given(parsers.parse("参画者の名前が載った文書があり、参画者の表は「{table}」である"))
def _(case, table):
    write(case["root"], "deliverables/index.html", "<html><body><p>一覧</p></body></html>")
    write(case["root"], "deliverables/DOC-R01.html", "<html><body><p>作成者 山田 花子</p></body></html>")
    if table in TABLES:
        write(case["root"], people.PEOPLE_FILE, TABLES[table])
    if "承認者" in table:
        save_revisions(case, {"version": "req/v1", "summary": "初版", "approved_by": "田中 実"})


@given(parsers.parse("リポジトリは「{scope}」である"))
def _(case, scope, tmp_path_factory):
    d = tmp_path_factory.mktemp("gh")
    vis, site = ANSWER[scope]
    (d / "gh").write_text(f"""#!/bin/sh
[ -n "{vis}" ] || {{ echo 'HTTP 404' >&2; exit 1; }}
case "$*" in
  *pages*) echo '{site}';;
  *--jq*) echo '{vis}';;
  *) echo '{{"visibility": "{vis}"}}';;
esac
""", encoding="utf-8")
    (d / "gh").chmod(0o755)
    env = {k: v for k, v in os.environ.items() if k not in ("GITHUB_EVENT_PATH", "GITHUB_ACTIONS", "GH_REPO")}
    case["env"] = {**env, "PATH": f"{d}{os.pathsep}{env['PATH']}"}


@when("Pages のサイトを組み立てる")
def _(case, tmp_path_factory):
    case["site"] = tmp_path_factory.mktemp("site") / "_site"
    case["got"] = subprocess.run([sys.executable, str(pathlib.Path(render.__file__).with_name("build_pages.py")), "--main",
                                  str(case["root"] / "deliverables"), "--out", str(case["site"]), "--repo", "o/r"],
                                 cwd=case["root"], env=case["env"], capture_output=True, text=True)


@then(parsers.parse("サイトは「{result}」である"))
def _(case, result):
    p, page = case["got"], case["site"] / "DOC-R01.html"
    if result == "出る":
        assert p.returncode == 0 and page.exists(), p.stdout + p.stderr
        return
    said = p.stdout + p.stderr
    assert p.returncode == 1 and not page.exists(), said
    assert people.PEOPLE_FILE in said and "names: fictional" in said and "サイトを非公開" in said and "伏せ字" in said   # どこに何を書けば直るかが出る
    assert not any(w in said for w in ("山田", "佐藤", "田中"))                    # 実行の記録も誰でも読めるので、名前は書かない
