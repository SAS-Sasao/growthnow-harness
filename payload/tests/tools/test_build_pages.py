from pathlib import Path

from build_pages import build


def _site(tmp: Path, name: str, body: str) -> Path:
    d = tmp / name
    d.mkdir(parents=True)
    (d / "index.html").write_text(f"<html><body><p>{body}</p></body></html>", encoding="utf-8")
    (d / "DOC-R01.html").write_text("<html><body class='x'><p>doc</p></body></html>", encoding="utf-8")
    (d / "DOC-R01.docx").write_bytes(b"PK")
    return d


def test_main_と_プレビューを並べる(tmp_path):
    main = _site(tmp_path, "main", "承認済み")
    pr = _site(tmp_path, "pr", "レビュー中")
    out = tmp_path / "_site"
    build(main, [("2", pr, "要件定義 1 回目")], out)
    assert (out / ".nojekyll").exists()
    assert (out / "DOC-R01.docx").exists()
    top = (out / "index.html").read_text(encoding="utf-8")
    assert 'href="pr/2/"' in top and "承認済み" in top
    doc = (out / "pr/2/DOC-R01.html").read_text(encoding="utf-8")
    assert "プレビュー: 変更の確認依頼 No.2" in doc and 'href="../../"' in doc
    assert doc.index("<body class='x'>") < doc.index("プレビュー")


def test_main_に文書が無くても出す(tmp_path):
    pr = _site(tmp_path, "pr", "レビュー中")
    out = tmp_path / "_site"
    build(None, [("5", pr, "設計")], out)
    top = (out / "index.html").read_text(encoding="utf-8")
    assert "まだ承認した文書が無い" in top and 'href="pr/5/"' in top


def test_社内向けの頁は_Pages_に出さない(tmp_path):
    main = _site(tmp_path, "main", "承認済み")
    pr = _site(tmp_path, "pr", "レビュー中")
    for d in (main, pr):
        (d / "_trace.html").write_text("<html><body>trace</body></html>", encoding="utf-8")
    out = tmp_path / "_site"
    build(main, [("2", pr, "要件定義")], out)
    assert not (out / "_trace.html").exists() and not (out / "pr/2/_trace.html").exists()
    assert (out / "pr/2/DOC-R01.html").exists()
