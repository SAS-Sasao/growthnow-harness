"""作り直し（render.py）が消すのは、道具が作ったと分かる物だけであること。

- 人が置いた物は、置く場所・種類・名前の付け方によらず残し、全部の名前を知らせる（止めない）
- 道具が作った物の古い置き場所・目録から外れた物は、今までどおり消える（残すと同じ文書が 2 か所に並ぶ）
記録（.harness/made-files.txt）がある案件と、記録を持たない前の版で作った案件の最初の 1 回の両方で見る。
"""
import pathlib
import shutil

import deliverable_paths as DP
import pytest
import render
from test_render import FILES
from test_render import make as make_case

RECORD = ".harness/made-files.txt"
REQ = "20-要件定義"
DOC = f"{REQ}/DOC-R02_システム要件定義書"
PLACES = {"直下": "", "段のフォルダの直下": REQ, "文書のフォルダの中": DOC}
KINDS = ("xlsx", "docx", "pptx", "html", "css", "pdf", "txt")
NAMES = ("人の見積", "DOC-D99_案件独自の設計書")   # DOC- で始まる名前は、道具の物である根拠にならない


def make(tmp: pathlib.Path, files: dict[str, str], word: bool = True) -> pathlib.Path:
    """test_render の小さな案件。原本に関わらず毎回 40 枚を超えるスライドになる成果物定義書は、作らない文書にして時間を縮める。"""
    root = make_case(tmp, files, word)
    p = root / "docs/documents.yaml"
    text = p.read_text(encoding="utf-8")
    assert text.count("  - id: DOC-X04\n") == 1
    p.write_text(text.replace("  - id: DOC-X04\n", "  - id: DOC-X04\n    status: 廃止\n"), encoding="utf-8")
    return root


def human(path: pathlib.Path) -> pathlib.Path:
    """人が作った文書。Office は本物の形式で、作成者の名前と、0 時ちょうどでない日時が入る。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.suffix == ".xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        wb.active["A1"] = "人が書いた"
        wb.properties.creator = wb.properties.lastModifiedBy = "担当 A"
        wb.save(path)
    elif path.suffix == ".docx":
        from docx import Document
        d = Document()
        d.add_paragraph("人が書いた")
        d.save(str(path))
    elif path.suffix == ".pptx":
        from pptx import Presentation
        Presentation().save(str(path))
    elif path.suffix == ".html":
        path.write_text("<!doctype html><title>人の頁</title><p>人が書いた</p>", encoding="utf-8")
    else:
        path.write_text("人が書いた", encoding="utf-8")
    return path


def files(out: pathlib.Path) -> set[str]:
    return {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}


def run(root: pathlib.Path, capsys, *args: str) -> str:
    capsys.readouterr()
    assert render.main(["--root", str(root), *args]) == 0
    return capsys.readouterr().out


def old_places(monkeypatch, root: pathlib.Path, where: str) -> set[str]:
    """文書を前の置き場所（where）に作る。返すのは、いまの置き場所と違う所に作った文書のファイル。"""
    out = root / "deliverables"
    with monkeypatch.context() as m:
        m.setattr(render, "place", lambda d: where)
        render.render(root, out)
    return {x for x in files(out) if pathlib.PurePosixPath(x).name.startswith("DOC-R02_")}


@pytest.mark.parametrize("record", [True, False], ids=["記録あり", "記録の無い最初の1回"])
def test_人が置いた物は場所と種類によらず残り_名前が知らせに出る(tmp_path, capsys, record):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    run(root, capsys)
    if not record:
        (root / RECORD).unlink(missing_ok=True)
    mine = files(out)
    put = {human(out / where / f"{n}.{k}") for where in PLACES.values() for n in NAMES for k in KINDS}
    for name in ("DOC-D99_開けない表.xlsx", "開けない文書.docx", "開けないスライド.pptx"):   # 中身が Office の形でなくても止まらない
        (out / REQ / name).write_bytes(b"own")
        put.add(out / REQ / name)
    before = {p: p.read_bytes() for p in put}
    for _ in range(2):   # 1 回目と 2 回目の作り直し
        said = run(root, capsys)
        assert {p for p in put if not p.is_file()} == set()
        assert {p for p in put if p.read_bytes() != before[p]} == set()
        assert [p for p in put if f"deliverables/{p.relative_to(out).as_posix()}\n" not in said] == []
        assert files(out) == mine | {p.relative_to(out).as_posix() for p in put}
    said = run(root, capsys, "--check")   # 人の物があっても CI は止めない。名前は出す
    assert [p for p in put if f"deliverables/{p.relative_to(out).as_posix()}\n" not in said] == []


@pytest.mark.parametrize("record", [True, False], ids=["記録あり", "記録の無い最初の1回"])
@pytest.mark.parametrize("where", ["", REQ, f"{REQ}/前のフォルダ"], ids=["直下", "段のフォルダの直下", "文書のフォルダの中"])
def test_道具が作った古い物は場所によらず消え_同じ文書が2か所に残らない(tmp_path, capsys, monkeypatch, where, record):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    old = old_places(monkeypatch, root, where)
    assert {pathlib.PurePosixPath(x).suffix for x in old} >= {".html", ".docx"}
    if not record:
        (root / RECORD).unlink(missing_ok=True)
    said = run(root, capsys)
    assert old & files(out) == set()
    assert all(f"deliverables/{x}\n" in said for x in old), said       # 消した物の名前も出す
    names = [p.name for p in out.rglob("DOC-R02_*") if "_レビュー" not in p.parts]
    assert len(names) == len(set(names))
    first = files(out)
    run(root, capsys)
    assert files(out) == first
    run(root, capsys, "--check")


def test_スライドと表も_道具が作った古い物は消える(tmp_path, monkeypatch):
    root = make(tmp_path, FILES, word=False)
    out = root / "deliverables"
    with monkeypatch.context() as m:
        m.setattr(render, "place", lambda d: REQ)
        render.render(root, out)
    (root / RECORD).unlink(missing_ok=True)
    old = {x for x in files(out) if x.startswith(f"{REQ}/DOC-") and x.count("/") == 1}
    assert {pathlib.PurePosixPath(x).suffix for x in old} >= {".html", ".pptx", ".xlsx"}
    render.render(root, out)
    assert old & files(out) == set()


def test_check_は_道具が作った古い物が残っていれば止める(tmp_path, capsys, monkeypatch):
    root = make(tmp_path, FILES)
    old = old_places(monkeypatch, root, REQ)
    diffs = render.check(root, root / "deliverables")
    assert {f"原本に無い（古い）: {x}" for x in old} <= set(diffs)


@pytest.mark.parametrize("ext", ["html", "docx"])
def test_人が直した生成物は_目録から外れても消さない(tmp_path, capsys, monkeypatch, ext):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    old = old_places(monkeypatch, root, REQ)
    p = out / next(x for x in old if x.endswith(f".{ext}"))
    if ext == "html":
        p.write_text(p.read_text(encoding="utf-8").replace("</main>", "<p>人の直し</p></main>"), encoding="utf-8")
    else:
        from docx import Document
        d = Document(str(p))
        d.add_paragraph("人の直し")
        d.core_properties.last_modified_by = "担当 A"
        d.save(str(p))
    body = p.read_bytes()
    said = run(root, capsys)
    assert p.is_file() and p.read_bytes() == body
    assert f"deliverables/{p.relative_to(out).as_posix()}\n" in said


@pytest.mark.parametrize("record", [True, False], ids=["記録あり", "記録の無い最初の1回"])
@pytest.mark.parametrize("name", ["DOC-R02_システム要件定義書_提出版.docx", "DOC-R02_システム要件定義書 - コピー.docx", "客先へ渡した版.docx"])
def test_人が名前を変えて控えた生成物の写しは残す(tmp_path, capsys, record, name):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    run(root, capsys)
    if not record:
        (root / RECORD).unlink(missing_ok=True)
    src = next(p for p in out.rglob("DOC-R02_*.docx") if "_レビュー" not in p.parts)
    dst = src.with_name(name)
    shutil.copy2(src, dst)
    assert f"deliverables/{dst.relative_to(out).as_posix()}\n" in run(root, capsys)
    assert dst.read_bytes()[:2] == b"PK"


def test_前の置き場所_docs_rendered_でも人の物は残す(tmp_path, capsys):
    root = make(tmp_path, FILES)
    out, old = root / "deliverables", root / "docs/rendered"
    render.render(root, out)
    mine = next(p for p in out.rglob("DOC-R02_*.html"))
    old.mkdir(parents=True)
    shutil.copy2(mine, old / mine.name)
    shutil.copy2(out / "index.html", old / "index.html")
    kept = human(old / "人の表.xlsx")
    said = run(root, capsys)
    assert sorted(p.name for p in old.rglob("*")) == ["人の表.xlsx"] and kept.is_file()
    assert "docs/rendered/人の表.xlsx\n" in said
    assert "docs/rendered/人の表.xlsx\n" in run(root, capsys, "--check")


def test_内部の問合せの番号を隠す処理は_人の物を書き換えない(tmp_path, capsys):
    root = make(tmp_path, {**FILES, "docs/01-requirements/shared/inquiries.yaml": """
        items:
          - {id: INQ-001, question: 締めは何時か, status: 回答待ち, answer_by: 顧客}
          - {id: INQ-002, question: 単価の扱いをどうするか, status: 回答待ち, answer_by: 内部}
    """})
    p = root / "deliverables" / REQ / "人のメモ.html"
    p.parent.mkdir(parents=True)
    p.write_text("<p>INQ-002 を確かめる</p>", encoding="utf-8")
    run(root, capsys)
    assert p.read_text(encoding="utf-8") == "<p>INQ-002 を確かめる</p>"


def test_置き場所を移したら_作った物の記録も移り_戻せば戻る(tmp_path):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    pm, req = DP.STAGES_V1["P"], DP.STAGES_V1["R"]
    moves = {f"{pm}/DOC-P11_問合せ一覧.xlsx": "10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx",
             f"{req}/DOC-R02_システム要件定義書.html": f"{DOC}/DOC-R02_システム要件定義書.html"}
    for x in moves:
        (out / x).parent.mkdir(parents=True, exist_ok=True)
        (out / x).write_text(x, encoding="utf-8")
    keys = lambda: {x.split("  ", 1)[1] for x in (root / RECORD).read_text(encoding="utf-8").splitlines() if x[0] != "#"}   # noqa: E731
    (root / RECORD).parent.mkdir()
    (root / RECORD).write_text("".join(f"{'0' * 16}  {x}\n" for x in [*moves, "index.html"]), encoding="utf-8")
    assert DP.migrate(root) == 2
    assert keys() == {*moves.values(), "index.html"}
    assert DP.undo(root) == 2
    assert keys() == {*moves, "index.html"}


def test_記録は_1_行_1_ファイルで名前順_成果物のフォルダには置かない(tmp_path, capsys):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    run(root, capsys)
    lines = (root / RECORD).read_text(encoding="utf-8").splitlines()
    names = [x.split("  ", 1)[1] for x in lines[1:]]
    assert lines[0].startswith("# ") and names == sorted(names)
    assert set(names) == {x for x in files(out) if "/_レビュー/" not in x and "/_集計/" not in x}
    assert "made-files" not in run(root, capsys, "--check")
    (root / RECORD).unlink()                       # コミットし忘れたら知らせる（止めない）
    assert RECORD in run(root, capsys, "--check")


@pytest.mark.parametrize("broken", ["<<<<<<< HEAD\n{0}=======\n{0}>>>>>>> x\n", "{0}こわれた行\n", "", "{0}{0}"],
                         ids=["衝突の印", "形の違う行", "空", "同じ物が2行"])
def test_壊れた記録は_無いのと同じに扱う(tmp_path, broken):
    import made_files
    p = tmp_path / RECORD
    p.parent.mkdir()
    p.write_text(broken.format("0123456789abcdef  20-要件定義/a.xlsx\n"), encoding="utf-8")
    assert made_files.read(tmp_path) is None


def test_記録から行が欠けた物は_印があっても残す(tmp_path, capsys, monkeypatch):
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    old = old_places(monkeypatch, root, REQ)
    lost = next(x for x in old if x.endswith(".docx"))
    text = (root / RECORD).read_text(encoding="utf-8").splitlines(keepends=True)
    (root / RECORD).write_text("".join(x for x in text if not x.endswith(f"  {lost}\n")), encoding="utf-8")
    said = run(root, capsys)
    assert old & files(out) == {lost} and f"deliverables/{lost}\n" in said


@pytest.mark.parametrize("maker,ours", [("", True), ("開発側", True), ("GrowthNow ハーネス（tools/render.py）", True),
                                        ("担当 A", False), ("openpyxl", False)])
def test_印は昔の版の作成者も道具の物とみなし_人が保存した物は違う(tmp_path, maker, ours):
    import datetime as dt

    import made_files
    import openpyxl
    import render_forms
    p = tmp_path / "DOC-R02_システム要件定義書.xlsx"
    wb = openpyxl.Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = maker
    wb.save(p)
    render_forms.fix_zip(p, dt.datetime(2026, 12, 19))
    assert made_files.marked(p) is ours


def test_昔の版の作成者の名前は_知らせにも成果物にも出ない(tmp_path, capsys):
    """見分けに使うだけの名前（社内の語を含む）が、画面・記録・新しい成果物に写らない。消す物と残す物の両方で見る。"""
    import datetime as dt

    import made_files
    import openpyxl
    import render_forms
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    old, kept = out / REQ / "DOC-R02_システム要件定義書.xlsx", out / REQ / "DOC-R02_システム要件定義書_提出版.xlsx"
    old.parent.mkdir(parents=True)
    wb = openpyxl.Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = made_files.MAKER_PREFIX + "（tools/render.py）"
    wb.save(old)
    render_forms.fix_zip(old, dt.datetime(2026, 12, 19))
    shutil.copy2(old, kept)
    said = run(root, capsys)
    assert not old.exists() and kept.is_file()
    assert old.name in said and kept.name in said   # 消した物・残した物の両方の知らせを通っている
    said += run(root, capsys, "--check")
    assert made_files.MAKER_PREFIX not in said + (root / RECORD).read_text(encoding="utf-8")
    kept.unlink()
    pages = [p for p in out.rglob("*") if p.suffix == ".html"]
    assert pages and not [p for p in pages if made_files.MAKER_PREFIX in p.read_text(encoding="utf-8")]


def test_同じ日時でも_0_時ちょうどでなければ道具の物とみなさない(tmp_path):
    """作成者を消した人の Excel（配布の前の個人情報の削除）を、道具の物と取り違えない。"""
    import made_files
    import openpyxl
    p = tmp_path / "DOC-R02_システム要件定義書.xlsx"
    wb = openpyxl.Workbook()
    wb.properties.creator = wb.properties.lastModifiedBy = ""
    wb.save(p)
    assert not made_files.marked(p)
