"""成果物の作り直し（tools/render.py）を何本で並べても、できる物・知らせ・誤りが 1 本のときと同じこと。"""
import pathlib
import re
import zipfile

import book_pool as BP
import pytest
import render
import render_forms
import test_render
import test_subsystems
from openpyxl import load_workbook

DAY = "2026-12-23"
needs_fork = pytest.mark.skipif(not BP.sys.platform.startswith("linux"), reason="処理を枝分かれしない環境（Windows・macOS）では、いつも 1 本で回す")


def plain(tmp):
    """スライド・決定の記録・内部の問合せ・WBS を持つ案件。成果物定義書のスライドは枚が多いので作らない。"""
    root = test_render.make(tmp, {
        **test_render.FILES,
        "docs/01-requirements/shared/inquiries.yaml": test_render.FILES["docs/01-requirements/shared/inquiries.yaml"]
        .rstrip() + "\n          - {id: INQ-002, question: 単価の扱いは？, status: 下書き, answer_by: 内部}\n",
        "docs/00-project/plan.yaml": """
            meta: {title: 計画}
            phases: [{id: PH-1, name: 要件定義, start: 2027-04-01, end: 2027-05-31}]
            wbs:
              items:
                - {id: W-1, phase: 要件定義, area: 業務, work: 業務要件, task: 聞き取り, start: 2027-04-01, end: 2027-04-09}
        """,
        "docs/00-project/decisions.yaml": """
            items: [{id: DC-001, title: 発注元に見せる URL を決める, status: 決定, decided_at: 2027-04-01}]
        """,
        "docs/02-design/07-infra/infra-design.yaml": """
            environments: [{id: ENV-01, name: 開発, purpose: 本番（ENV-02）と同じ形, url: 発注元に見せる URL は DC-001}, {id: ENV-02, name: 本番, purpose: 業務で使う}]
        """,
    }, word=False)
    cat = root / "docs/documents.yaml"
    cat.write_text(cat.read_text(encoding="utf-8").replace("formats: [pptx]", "formats: [html]"), encoding="utf-8")
    return root


def split(tmp):
    """サブシステムごとに文書を分ける案件（冊ごとに、見る原本が違う）。"""
    root = test_subsystems.make(tmp)
    cat = root / "docs/documents.yaml"   # スライドは plain で見るので、ここでは作らない
    cat.write_text(re.sub(r"formats: \[(.*?), pptx\b", r"formats: [\1", cat.read_text(encoding="utf-8")).replace("[pptx]", "[html]"), encoding="utf-8")
    return root


def body(p: pathlib.Path):
    """ファイルの中身。スライドは、入れ物の中の時刻が作った時刻になるので、中の部品で比べる。"""
    if p.suffix != ".pptx":
        return p.read_bytes()
    with zipfile.ZipFile(p) as z:
        return [(n, z.read(n)) for n in z.namelist()]


def tree(out: pathlib.Path) -> dict:
    return {p.relative_to(out).as_posix(): body(p) for p in sorted(out.rglob("*")) if p.is_file()}


def told(res: dict, out: pathlib.Path) -> str:
    """render の答え（作った物の一覧・知らせ・誤り・図とリンクの数など）。作った場所の違いだけを除く。"""
    return repr({k: v for k, v in res.items() if k != "catalog"}).replace(str(out), "")


@needs_fork
@pytest.mark.parametrize("make", [plain, split])
def test_並べて作っても_できる物と知らせは_1_本のときと同じ(tmp_path, monkeypatch, make):
    root = make(tmp_path)
    monkeypatch.setattr(BP, "alone", lambda: True)
    asked, run, here = [], BP.run, []

    def watched(work, items, jobs, **k):
        """本数と、枝分かれせずにこの処理で作った冊を残す（並べたのに答えを渡せないと、黙ってこの処理でやり直す）。"""
        asked.append((jobs, len(items)))
        return run(lambda x: here.append((jobs, x[0]["id"])) or work(x), items, jobs, **k)
    monkeypatch.setattr(BP, "run", watched)
    monkeypatch.setenv(BP.ENV, "1")
    one = render.render(root, tmp_path / "one", today=DAY)
    monkeypatch.setenv(BP.ENV, "3")
    three = render.render(root, tmp_path / "three", today=DAY)
    assert [j for j, _ in asked] == [1, 3] and asked[0][1] == asked[1][1] > 3
    assert [x for x in here if x[0] == 3] == [] and not [e for e in one["errors"] if "作れなかった" in e]
    if make is plain:
        assert [d for d, r in one["slide_results"].items() if r["slides"]] and [p for p in (tmp_path / "one").rglob("_*内部問合せ一覧.xlsx")]
    a, b = tree(tmp_path / "one"), tree(tmp_path / "three")
    assert list(a) == list(b) and [k for k in a if a[k] != b[k]] == []
    assert told(one, tmp_path / "one") == told(three, tmp_path / "three")
    assert render_forms.REVISIONS is None and render_forms.BYLINE == []


@needs_fork
@pytest.mark.parametrize("jobs", ["1", "3"])
def test_図の無い冊だけを作っても_ID_を名前に直す(tmp_path, monkeypatch, jobs):
    """ID の名前の表を、前に作った冊が用意した物に頼っていると、並べたときや 1 冊だけのときに ID がそのまま出る。"""
    root = plain(tmp_path)
    cat = root / "docs/documents.yaml"
    cat.write_text(re.sub(r"formats: \[html, (docx|pptx)", "formats: [html", cat.read_text(encoding="utf-8")), encoding="utf-8")
    monkeypatch.setattr(BP, "alone", lambda: True)
    monkeypatch.setenv(BP.ENV, jobs)
    monkeypatch.setattr(render.diagrams, "_PP", render.people.People())   # 図をまだ 1 枚も作っていない状態から始める
    render.diagrams._RCACHE.clear()
    run = BP.run
    monkeypatch.setattr(BP, "run", lambda work, items, jobs, **k: run(work, sorted(items, key=lambda x: x[0]["id"] != "DOC-I11"), jobs, **k))
    render.render(root, tmp_path / "out", today=DAY)
    book = load_workbook(test_render.one(tmp_path / "out", "DOC-I11", "xlsx"))
    text = [str(c.value) for ws in book for row in ws.iter_rows() for c in row if c.value]
    assert any("決定の記録のとおり" in t for t in text) and not [t for t in text if "DC-001" in t or "ENV-02）" in t], [t for t in text if "と同じ" in t or "URL は" in t]


@needs_fork
def test_どの冊から始めても_できる物は同じ(tmp_path, monkeypatch):
    """冊の間で覚えた値を頼りにしていれば、順を逆にしたときに違いが出る。"""
    root = split(tmp_path)
    monkeypatch.setattr(BP, "alone", lambda: True)
    render.render(root, tmp_path / "one", today=DAY)
    monkeypatch.setattr(BP, "run", lambda work, items, jobs, **k: [work(x) for x in list(items)[::-1]][::-1])
    render.render(root, tmp_path / "back", today=DAY)
    a, b = tree(tmp_path / "one"), tree(tmp_path / "back")
    assert list(a) == list(b) and [k for k in a if a[k] != b[k]] == []


@needs_fork
def test_冊の中の失敗は_並べて作っても同じ例外で止まる(tmp_path, monkeypatch):
    root = plain(tmp_path)
    monkeypatch.setattr(BP, "alone", lambda: True)

    def broken(*a, **k):
        raise RuntimeError("様式が壊れている")
    monkeypatch.setattr(render, "document_html", broken)
    for jobs in ("1", "3"):
        monkeypatch.setenv(BP.ENV, jobs)
        with pytest.raises(RuntimeError, match="様式が壊れている"):
            render.render(root, tmp_path / jobs, today=DAY)
