"""office_export と PDF への変換: 本が開けないときに、前の回の PDF・画像を新しい結果にしない（backlog 595）。

本物の Office は使わない。PowerShell の呼び出しを差し替えて、「作った物」と「終わりの値」だけを真似る。
"""
import pathlib
import subprocess

import pytest

pymupdf = pytest.importorskip("pymupdf")

import office_export as OE


def pdf_bytes(pages: int = 1) -> bytes:
    doc = pymupdf.open()
    for _ in range(pages):
        doc.new_page()
    return doc.tobytes()


def fake_office(monkeypatch, tmp_path, made: dict):
    """PowerShell の代わりに、一時の置き場へ made の物を書いて、成功の値（0）で終わる。"""
    wl = tmp_path / "wintemp"
    wl.mkdir(exist_ok=True)
    monkeypatch.setattr(OE.shutil, "which", lambda name: f"/x/{name}")
    monkeypatch.setattr(OE, "_win_temp", lambda: ("C:\\Temp", wl))

    def run(args, **kw):
        job = args[-1].split("\\")[-2]
        for name, data in made.items():
            (wl / job / name).write_bytes(data)
        return subprocess.CompletedProcess(args, 0, "", "本を開けない")

    monkeypatch.setattr(OE, "_run", run)


def old_outputs(out: pathlib.Path, stem: str) -> list[pathlib.Path]:
    out.mkdir(parents=True, exist_ok=True)
    made = [out / f"{stem}.office.pdf", out / f"{stem}-office-001.png", out / f"{stem}-office-003.png"]
    made[0].write_bytes(pdf_bytes(3))
    for p in made[1:]:
        p.write_bytes(b"old")
    return made


def book(tmp_path, name="book.xlsx") -> pathlib.Path:
    p = tmp_path / name
    p.write_bytes(b"PK broken")
    return p


@pytest.mark.parametrize("made", [{}, {"out.pdf": b""}, {"out.pdf": b"broken"}], ids=["PDF が出ない", "空の PDF", "壊れた PDF"])
def test_本が開けないときは失敗にし_前の_PDF_と画像を残さない(tmp_path, monkeypatch, made):
    fake_office(monkeypatch, tmp_path, made)
    before = old_outputs(tmp_path / "out", "book[1]")
    res = OE.export(book(tmp_path, "book[1].xlsx"), tmp_path / "out")
    assert res.get("error") and not res.get("pdf") and not res.get("pngs")
    assert [p.name for p in before if p.exists()] == []


def test_前の回の余分なページの画像が残らず_ほかの本の物は触らない(tmp_path, monkeypatch):
    fake_office(monkeypatch, tmp_path, {"out.pdf": pdf_bytes(1)})
    out = tmp_path / "out"
    old_outputs(out, "book")
    other = old_outputs(out, "book-2")
    res = OE.export(book(tmp_path), out)
    assert not res.get("error"), res
    assert [pathlib.Path(p).name for p in res["pngs"]] == ["book-office-001.png"]
    assert not (out / "book-office-003.png").exists()
    assert all(p.exists() for p in other)


def test_pptx_の画像が_1_枚も出なければ失敗にする(tmp_path, monkeypatch):
    fake_office(monkeypatch, tmp_path, {"out.pdf": pdf_bytes(2)})
    res = OE.export(book(tmp_path, "deck.pptx"), tmp_path / "out")
    assert res.get("error"), res


@pytest.mark.parametrize("images, ok", [(1, False), (2, False), (3, True), (4, True)])
def test_pptx_の画像が_PDF_の頁より少なければ_途中で失敗とする(tmp_path, monkeypatch, images, ok):
    """途中の枚の画像化に失敗しても PDF は出る。画像の数を頁の数と比べる（backlog 595）。非表示の枚は画像の方が多くなる。"""
    fake_office(monkeypatch, tmp_path, {"out.pdf": pdf_bytes(3), **{f"s{i:03d}.png": b"1" for i in range(1, images + 1)}})
    res = OE.export(book(tmp_path, "deck.pptx"), tmp_path / "out")
    assert (not res.get("error")) is ok, res
    if not ok:
        assert not list((tmp_path / "out").glob("deck*")), list((tmp_path / "out").iterdir())


def test_コマンドは失敗の値で終わる(tmp_path, monkeypatch):
    fake_office(monkeypatch, tmp_path, {})
    old_outputs(tmp_path / "out", "book")
    assert OE.main([str(book(tmp_path)), "--out", str(tmp_path / "out")]) == 1


def test_図形の実測も_開けないときは失敗にする(tmp_path, monkeypatch):
    fake_office(monkeypatch, tmp_path, {"shapes.tsv": b""})
    assert OE.measure_pptx(book(tmp_path, "deck.pptx")).get("error")


def fake_soffice(tmp_path) -> str:
    """何も作らずに成功の値で終わる soffice（本を開けないときの LibreOffice の動き）。"""
    p = tmp_path / "soffice"
    p.write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    p.chmod(0o755)
    return str(p)


def test_LibreOffice_の検査も_前の_PDF_を新しい結果にしない(tmp_path):
    import visual_check as V
    out = tmp_path / "out"
    out.mkdir()
    (out / "book.pdf").write_bytes(pdf_bytes())
    assert V.to_pdf(book(tmp_path), out, fake_soffice(tmp_path)) is None


def test_スライドの画像化も_前の_PDF_を新しい結果にしない(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    out = tmp_path / "out"
    out.mkdir()
    (out / "deck.pdf").write_bytes(pdf_bytes())
    (out / "deck-009.png").write_bytes(b"old")
    res = rs.visual(book(tmp_path, "deck.pptx"), out, soffice=fake_soffice(tmp_path), engine="libreoffice")
    assert res.get("error"), res
    assert not (out / "deck-009.png").exists()


@pytest.mark.parametrize("said", ["", "\r\n"])
def test_Windows_を呼べず返事が空なら_落ちずに_呼べないと言う(tmp_path, monkeypatch, said):
    """WSL の空きメモリーが細切れになると、cmd.exe が何も返さない。添字の誤り（IndexError）では、本の不具合と見分けられない。"""
    monkeypatch.setattr(OE.shutil, "which", lambda name: f"/x/{name}")
    monkeypatch.setattr(OE, "_run", lambda args, **kw: subprocess.CompletedProcess(args, 1, said, ""))
    for ext, call in ((".xlsx", lambda p: OE.export(p, tmp_path / "o")), (".pptx", OE.measure_pptx)):
        src = tmp_path / f"a{ext}"
        src.write_bytes(b"x")
        assert "Windows を呼べない" in call(src)["error"]
