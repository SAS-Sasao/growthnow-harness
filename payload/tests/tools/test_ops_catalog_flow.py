"""テスト結果と運用保守の文書が、目録から段とフェーズのフォルダに出て、WBS にも行を持つシナリオ（外の輪）。"""
import unicodedata
import pathlib
import re
import sys

import pytest
import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import test_ops_docs as OD  # noqa: E402
from test_wbs_catalog import _items, _root  # noqa: E402

import ops_docs as OP  # noqa: E402
import render as R  # noqa: E402
import stage_report as SR  # noqa: E402
import wbs_plan as W  # noqa: E402

NEW = ("DOC-O01", "DOC-O02", "DOC-O03", "DOC-O11", "DOC-T21")
LEVELS = ("単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト")


def put(root, rel, d):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def real_catalog() -> dict:
    cat = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml").read_text(encoding="utf-8"))
    return {"legend": cat["legend"], "documents": [d for d in cat["documents"] if d["id"] in NEW]}


@pytest.fixture
def case(tmp_path):
    pytest.importorskip("openpyxl")
    put(tmp_path, "project.yaml", {"project": {"name": "試し", "business": "main"}})
    put(tmp_path, "docs/documents.yaml", real_catalog())
    put(tmp_path, OP.OPERATIONS, {"tasks": [OD.TASK]})
    put(tmp_path, OP.PROCEDURES, {"items": [OD.ITEM]})
    put(tmp_path, OP.HANDOVER, {"plan": OD.PLAN})
    put(tmp_path, SR.PLAN, {"levels": [{"name": n, "exit": "済む。"} for n in LEVELS]})
    put(tmp_path, SR.FILE, {"stages": [{"level": "内部結合テスト"}, {"level": "総合テスト"}]})
    return tmp_path


def test_シナリオ_テスト結果報告書は段のフォルダに_運用保守の文書は運用保守のフォルダに出る(case):
    out = case / "out"
    res = R.render(case, out, today="2028-04-01", office_fit="off")
    assert res["errors"] == [], res["warnings"]
    made = dict(res["documents"])
    assert sorted(made["DOC-T21"]) == [
        "40-テスト/42-内部結合テスト/DOC-T21_テスト結果報告書/DOC-T21_テスト結果報告書_内部結合テスト.xlsx",
        "40-テスト/44-総合テスト/DOC-T21_テスト結果報告書/DOC-T21_テスト結果報告書_総合テスト.xlsx"]
    assert made["DOC-O02"] == ["70-運用保守/DOC-O02_運用手順書/DOC-O02_運用手順書.xlsx"]
    assert made["DOC-O11"] == ["70-運用保守/DOC-O11_引継ぎ一覧/DOC-O11_引継ぎ一覧.xlsx"]
    assert all((out / f).exists() for fs in made.values() for f in fs)


def test_シナリオ_目録から起こす_WBS_に_テスト結果報告書は段ごと_運用保守の文書は移行の行が入る(tmp_path):
    root = _root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    rows = {x["key"]: x for x in _items(root) if x.get("key")}
    t21 = {k: v["deliverable"] for k, v in rows.items() if "DOC-T21" in k}
    assert t21 == {"impl:DOC-T21": "DOC-T21（単体テスト）", "it:DOC-T21": "DOC-T21（内部結合テスト）", "xt:DOC-T21": "DOC-T21（外部結合テスト）",
                   "st:DOC-T21": "DOC-T21（総合テスト）", "at:DOC-T21": "DOC-T21（受入テスト）"}
    assert rows["bd:DOC-O01"]["deliverable"] == "DOC-O01（初版）"
    assert rows["mig:DOC-O01"]["deliverable"] == "DOC-O01（最終版）"
    assert {"mig:DOC-O02", "mig:DOC-O03", "mig:DOC-O11"} <= set(rows)


def _made(case):
    out = case / "out"
    res = R.render(case, out, today="2028-04-01", office_fit="off")
    assert res["errors"] == [], res["warnings"]
    return out, dict(res["documents"])


def test_シナリオ_引継ぎ一覧の置き場所はフォルダで引ける(case):
    """受け取る人が、引き渡す物の一覧だけで文書のある場所を開ける。"""
    from openpyxl import load_workbook
    out, made = _made(case)
    ws = load_workbook(out / made["DOC-O11"][0])["2.引き渡す物"]
    place = {r[0]: r[3] for r in ws.iter_rows(min_row=5, values_only=True) if r[0]}
    assert place["DOC-O01"] == "deliverables/70-運用保守/DOC-O01_運用・保守設計書/"
    assert place["DOC-T21"] == "deliverables/40-テスト/（テストの段のフォルダ）/DOC-T21_テスト結果報告書/"
    assert "成果物一覧" not in place.values()
    wide = lambda t: sum(2 if unicodedata.east_asian_width(c) in "WFA" else 1 for c in t)   # noqa: E731
    assert [t for t in place.values() if t.startswith("deliverables/") and wide(t) > ws.column_dimensions["D"].width] == []   # パスが語の途中で折れない


def test_シナリオ_数の列は未集計でも右寄せで_区分の列は見出しと値がそろう(case):
    from openpyxl import load_workbook
    out, made = _made(case)
    ws = load_workbook(out / made["DOC-T21"][0])["3.実施と合格の数"]
    assert [ws.cell(row=5, column=j).alignment.horizontal for j in range(1, 6)] == ["right"] * 5
    ws = load_workbook(out / made["DOC-O11"][0])["2.引き渡す物"]
    assert ws.cell(row=4, column=2).value == "区分"
    assert ws.cell(row=4, column=2).alignment.horizontal == ws.cell(row=5, column=2).alignment.horizontal == "center"


def test_シナリオ_章に節が_1_つの文書は_同じ節の名前を章ごとにくり返さない(case):
    """目次と見出しに「1-1 運用・保守設計」「2-1 運用・保守設計」…と並ぶと、節の名前から中身が分からない。"""
    import collections
    import re
    out, made = _made(case)
    html_ = (out / next(f for f in made["DOC-O01"] if f.endswith(".html"))).read_text(encoding="utf-8")
    names = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r'<h3[^>]*><span class="no">[^<]*</span>(.*?)</h3>', html_)]
    assert [k for k, v in collections.Counter(names).items() if v > 1] == []
    assert 'id="p1-1"' in html_ and 'id="p4-1"' in html_   # ほかの文書や表からのリンク先は残す


def _not_made(case, *ids):
    cat = real_catalog()   # 名指しされる側の文書（設計の文書）は、この試験の目録に足す
    every = yaml.safe_load((pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]
    cat["documents"] += [d for d in every if d["id"] in ids and d["id"] not in NEW]
    put(case, "docs/documents.yaml", cat)
    put(case, "docs/00-project/tailoring.yaml", {"items": [{"doc": i, "create": "作成しない", "reason": "試し"} for i in ids]})


def _o01(case):
    """運用・保守設計書の HTML と、スライドの全部の文。"""
    from pptx import Presentation
    out, made = _made(case)
    html = next(out / f for f in made["DOC-O01"] if f.endswith(".html")).read_text(encoding="utf-8")
    deck = Presentation(str(next(out / f for f in made["DOC-O01"] if f.endswith(".pptx"))))
    slides = "\n".join(s.text_frame.text for page in deck.slides for s in page.shapes if s.has_text_frame)
    return html, slides


def _plain(html):
    return re.sub(r"<[^>]+>", "", html)   # 文書の ID はリンクになるので、タグを除いて読む


def test_シナリオ_作る文書を指す文は_運用保守設計書に出る(case):
    html, slides = _o01(case)
    for text in (_plain(html), slides):
        assert "運用手順書にある" in text
    assert "インフラ設計書にある" in _plain(html)


def test_シナリオ_作らないと決めた文書を指す文は_出さない(case):
    """読み手が、無い文書を探さないようにする。"""
    _not_made(case, "DOC-O02", "DOC-I02")
    html, slides = _o01(case)
    html = _plain(html)
    for text in (html, slides):
        assert "運用手順書にある" not in text
    assert "インフラ設計書にある" not in html
    assert "運用と保守の作業の全件である。" in html and "運用の作業の全件である。" in slides


def test_作らないと決めた文書は_目的の文からも除く(case):
    purpose = lambda: next(d for d in R.render_forms.load_catalog(case)[0]["documents"] if d["id"] == "DOC-O03")["purpose"]   # noqa: E731
    _not_made(case)
    assert "画面詳細設計書（DOC-D23）にある" in purpose()
    _not_made(case, "DOC-D23")
    assert "DOC-D23" not in purpose() and "業務の担当が" in purpose()


def test_シナリオ_保守の作業の章には_保守の行だけが出る(case):
    put(case, OP.OPERATIONS, {"tasks": [OD.TASK, {**OD.TASK, "id": "OW-02", "name": "改修の受け付け", "area": "保守", "procedure": "不要"}]})
    html, _ = _o01(case)
    part = lambda n: html.split(f'<h2 id="p{n}">')[1].split("<h2 ")[0]   # noqa: E731
    assert "OW-01" in part("4") and "OW-02" in part("4")
    assert "OW-02" in part("8") and "OW-01" not in part("8")
    assert "運用・保守の列が「保守」の行" in _plain(part("8"))
