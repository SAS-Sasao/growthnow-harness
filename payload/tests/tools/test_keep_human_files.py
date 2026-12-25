"""作り直し（render.py）が消すのは、道具が作ったと分かる物だけであること。

- 人が置いた物は、置く場所・種類・名前の付け方によらず残し、全部の名前を知らせる（止めない）
- 道具が作った物の古い置き場所・目録から外れた物は、今までどおり消える（残すと同じ文書が 2 か所に並ぶ）
記録（.harness/made-files.txt）がある案件と、記録を持たない前の版で作った案件の最初の 1 回の両方で見る。
"""
import pathlib
import shutil
import subprocess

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


def unpublished(root: pathlib.Path, ids: tuple[str, ...] = ("DOC-R02",)) -> set[str]:
    """Pages に出さない文書だった頃の古い物（名前の頭に _ が付く）。記録を持たない前の版で作った案件にする。"""
    out = root / "deliverables"
    render.render(root, out)
    old = set()
    for p in [p for p in out.rglob("DOC-*") if p.is_file() and p.name.startswith(ids) and "_レビュー" not in p.parts]:
        shutil.copy2(p, p.with_name(f"_{p.name}"))
        old.add(p.with_name(f"_{p.name}").relative_to(out).as_posix())
    (root / RECORD).unlink(missing_ok=True)
    return old


@pytest.mark.parametrize("where", ["", REQ, f"{REQ}/前のフォルダ", None],
                         ids=["直下", "段のフォルダの直下", "文書のフォルダの中", "記録の無い最初の1回"])
def test_道具が作った古い物は消え_同じ文書が2か所に残らない(tmp_path, capsys, monkeypatch, where):
    """記録があれば場所によらない。記録の無い最初の 1 回は、これまでの版が使った置き場所と名前の物だけ（ほかは控えと区別できないので残す）。"""
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    old = unpublished(root) if where is None else old_places(monkeypatch, root, where)
    assert {pathlib.PurePosixPath(x).suffix for x in old} >= {".html", ".docx"}
    said = run(root, capsys)
    assert old & files(out) == set()
    assert all(f"deliverables/{x}\n" in said for x in old), said       # 消した物の名前も出す
    names = [p.name for p in out.rglob("DOC-R02_*") if "_レビュー" not in p.parts]
    assert len(names) == len(set(names))
    first = files(out)
    run(root, capsys)
    assert files(out) == first
    run(root, capsys, "--check")


@pytest.mark.parametrize("record", ["記録あり", "記録の無い最初の1回", "記録に衝突の印"])
def test_人が取った控えは_別のフォルダの同名でも_文書の形の別名でも残す(tmp_path, capsys, record):
    """控えは道具の印を持つので、印だけでは古い生成物と区別できない。道具が使わない場所か名前なら残す。"""
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    run(root, capsys)
    made = [p for p in (out / DOC).glob("DOC-R02_システム要件定義書.*") if p.suffix in (".html", ".xlsx", ".docx", ".pptx")]
    assert {".html", ".docx"} <= {p.suffix for p in made}
    put = {}
    for p in made:
        for d in (out / REQ / "提出控え" / p.name, p.with_name("DOC-R99_客先へ渡した版" + p.suffix), p.with_name(f"{p.stem}_提出版{p.suffix}"), out / p.name):
            d.parent.mkdir(exist_ok=True)
            shutil.copy2(p, d)
            put[d] = d.read_bytes()
    edited = out / REQ / "DOC-R98_直した頁.html"
    page = next(p for p in made if p.suffix == ".html").read_text(encoding="utf-8")
    edited.write_text(page.replace("</main>", "<p>人の追記</p></main>"), encoding="utf-8")
    put[edited] = edited.read_bytes()
    if record == "記録の無い最初の1回":
        (root / RECORD).unlink()
    elif record == "記録に衝突の印":
        conflict(root / RECORD)
    for _ in range(2):                          # 1 回目で記録が書き直され、2 回目は記録で見分ける
        said = run(root, capsys)
        assert [d.name for d, b in put.items() if not d.is_file() or d.read_bytes() != b] == []
        assert [d.name for d in put if f"deliverables/{d.relative_to(out).as_posix()}\n" not in said] == []
        assert "作った物の記録" not in run(root, capsys, "--check")   # 衝突の印は、作り直すと直る


def conflict(record: pathlib.Path) -> None:
    """記録の 1 行に、枝を合わせた時の衝突の印を付ける（もう片方の枝では、同じ物の指紋が違う）。"""
    lines = record.read_text(encoding="utf-8").splitlines()
    lines[2:3] = ["<<<<<<< HEAD", "0" * 16 + lines[2][16:], "=======", lines[2], ">>>>>>> main"]
    record.write_text("\n".join(lines) + "\n", encoding="utf-8")


def git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], cwd=root, check=True, capture_output=True)


def test_前の目録にだけある文書の古い物は_記録が無くても消える(tmp_path, capsys):
    """目録から外れた文書は、今の目録だけでは道具の物と分からない。Git にある前の目録で分かる。Git が無ければ残して知らせる。"""
    root = make(tmp_path, FILES)
    out = root / "deliverables"
    run(root, capsys)
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "前の目録")
    cat = root / "docs/documents.yaml"
    text = cat.read_text(encoding="utf-8")
    i = text.index("  - id: DOC-R02\n")
    j = text.index("\n  - id: ", i) + 1
    cat.write_text(text[:i] + text[j:], encoding="utf-8")
    old = {x for x in files(out) if pathlib.PurePosixPath(x).name.startswith("DOC-R02_")}
    copy = out / REQ / "提出控え/DOC-R02_システム要件定義書.docx"
    copy.parent.mkdir()
    shutil.copy2(out / DOC / copy.name, copy)
    (root / RECORD).unlink()
    (root / ".git").rename(root / "git-off")
    assert render.main(["--root", str(root), "--check"]) in (0, 1)
    assert f"deliverables/{DOC}/DOC-R02_システム要件定義書.docx\n" in capsys.readouterr().out.split("render --check")[0]   # 残す物として出る
    (root / "git-off").rename(root / ".git")
    said = run(root, capsys)
    assert old and not old & files(out) and copy.is_file()
    assert all(f"deliverables/{x}\n" in said for x in old)


def test_1件1ファイルの文書は_行が無くなった古い物だけを消し_写しは残す(tmp_path):
    """名前は原本の行で決まるので目録からは分からない。文書のフォルダの中で、頭が行の ID の形（ID の無い業務は「共通」だけ）で、
    残りが中身の表題と合う物だけを道具の物とする。頭を変えた写し・ID を外した写しは人の物。"""
    import datetime as dt

    import openpyxl
    import render_forms
    cat = {"documents": [{"id": "DOC-D14", "name": "画面設計書", "phase": "基本設計", "each": {"kind": "screens", "folder": "画面設計書"}}]}
    d = DP.doc_dir(cat["documents"][0])

    def book(rel: str, rid: str, name: str = "受注登録") -> str:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        wb = openpyxl.Workbook()
        wb.active["A1"], wb.active["A2"] = rid, f"画面設計書 {name}"
        wb.properties.creator = wb.properties.lastModifiedBy = ""
        wb.save(p)
        render_forms.fix_zip(p, dt.datetime(2026, 12, 19))
        return rel
    import made_files
    names = {book(f"{d}/SC-01_受注登録.xlsx", "SC-01"): True, book(f"{d}/SC-01_受注登録_提出版.xlsx", "SC-01"): False,
             book(f"{d}/SC-99_渡した版.xlsx", "SC-01"): False, book(f"{d}/控え/SC-01_受注登録.xlsx", "SC-01"): False,
             book(f"{d}/BP-01-02_受注登録.xlsx", "BP-01-02"): True, book(f"{d}/共通.xlsx", "", "共通"): True,
             **{book(f"{d}/{x}.xlsx", "SC-01"): False for x in ("控え_受注登録", "2026-12-25_受注登録", "客先確認済_受注登録", "受注登録",
                                                               "SC-01-旧_受注登録", "控え_SC-01_受注登録", "SC-01_受注登録 - コピー")}}
    possible = DP.MadePlaces([cat])
    assert {x: made_files.own(tmp_path, x, None, possible) for x in names} == names


def test_スライドと表も_道具が作った古い物は消える(tmp_path):
    root = make(tmp_path, FILES, word=False)
    out = root / "deliverables"
    old = unpublished(root, ("DOC-",))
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


A, B = "0123456789abcdef  20-要件定義/a.xlsx\n", "fedcba9876543210  20-要件定義/a.xlsx\n"


@pytest.mark.parametrize("text,prints", [
    (f"<<<<<<< HEAD\n{A}=======\n{B}>>>>>>> x\n", 2), (f"<<<<<<< HEAD\n{A}||||||| base\n{A}=======\n{B}>>>>>>> x\n", 2), (A + B, 2),
    (A + "こわれた行\n", 1), ("\ufeff" + A, 1), ("こわれた行\n", 0), ("", 0),
], ids=["衝突の印", "3者の衝突の印", "同じ物が2行", "形の違う行", "BOM", "全部こわれている", "空"])
def test_衝突の印や形の違う行のある記録は_読める行だけを使う(tmp_path, text, prints):
    """枝を合わせた後は、両側の行のどちらかと合えば道具の物。読めない行の物は記録に無いので残る。「記録が無い」（最初の 1 回）にはしない。"""
    import made_files
    p = tmp_path / RECORD
    p.parent.mkdir()
    p.write_text(text, encoding="utf-8")
    record = made_files.read(tmp_path)
    assert record is not None and len(record.get("20-要件定義/a.xlsx", ())) == prints
    assert made_files.read(tmp_path / "無い") is None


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
    old, kept = out / DOC / "_DOC-R02_システム要件定義書.xlsx", out / REQ / "DOC-R02_システム要件定義書_提出版.xlsx"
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
