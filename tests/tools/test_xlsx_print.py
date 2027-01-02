"""印刷で、続きの頁に列の見出しがあり、表の見出しだけが頁の下に残らないこと（LibreOffice で刷って数える）。

印刷タイトルはシートに 1 つだけなので、図と表を 1 枚のシートに積むと、続きの頁の見出しが違う表のものになるか、無くなる。
"""
import io

import pytest

pytest.importorskip("openpyxl")
pytest.importorskip("PIL")
pymupdf = pytest.importorskip("pymupdf")

import design_books as DB
import visual_check as V

HEADS = {"項目", "内容", "ID・名前"}


def png(w: int, h: int) -> bytes:
    from PIL import Image
    b = io.BytesIO()
    Image.new("RGB", (w, h), (200, 200, 200)).save(b, "PNG")
    return b.getvalue()


def print_faults(path, outdir) -> tuple[list, list, dict]:
    """番号つきのシートを 1 枚ずつ刷り、(見出しの無い続きの頁, 見出しだけが下に残る頁, シート名 → 頁の数) を返す。"""
    headless, orphan, pages = [], [], {}
    for name, copy, _ in V.sheet_copies(path, outdir):
        if not name[:1].isdigit():
            continue
        doc = pymupdf.open(str(V.to_pdf(copy, outdir, V.soffice())))
        pages[name] = doc.page_count
        for i, pg in enumerate(doc, 1):
            lines = [(round(line["bbox"][3]), "".join(s["text"] for s in line["spans"]).strip())
                     for b in pg.get_text("dict")["blocks"] for line in b.get("lines", [])]
            if not lines:
                continue
            top, bottom = min(y for y, _ in lines), max(y for y, _ in lines)
            if i > 1 and not HEADS & {t for y, t in lines if y - top <= 3}:
                headless.append((name, i))
            if HEADS & {t for y, t in lines if bottom - y <= 3}:
                orphan.append((name, i))
    return headless, orphan, pages


@pytest.mark.skipif(V.soffice() is None or V.jp_fonts() == 0, reason="LibreOffice か日本語のフォントが無い")
def test_機能仕様の図と表は_続きの頁に列の見出しがあり_見出しだけが頁の下に残らない(tmp_path):
    bk = DB.Book("基本設計書", [("案件", "試し")], [], "")
    long = "\n".join(f"{i}. 営業事務が受注を登録し、与信と販売許可を確認する" for i in range(1, 13))
    bk.kv("機能仕様", "業務の機能を示す。", [(k, long) for k in ("目的", "使う人と場面", "処理の流れ", "扱うデータ", "業務ルール", "例外")], sub=1)
    rows = [(f"F{i}", "営業事務が受注を登録する\n誰が: 営業事務\n画面・機能: 受注登録\n扱うデータ: 受注") for i in range(1, 30)]
    bk.extras([("figure", "図 1　処理の流れ", png(760, 1088), (760, 1088), "図 1 処理の流れ"),
               ("table", "表 1　手順ごとの担当", rows, "表 1 手順ごとの担当"),
               ("table", "表 2　状態が移るデータ", rows, "表 2 状態が移るデータ")])
    p = tmp_path / "bp.xlsx"
    bk.finish(p, "2026-12-24", "原本から作った。")
    out = tmp_path / "print"
    out.mkdir()
    headless, orphan, pages = print_faults(p, out)
    assert headless == [] and orphan == [], (headless, orphan, pages)
    assert pages["1-2.図 1 処理の流れ"] == 1 and pages["1-3.表 1 手順ごとの担当"] > 1
    assert DB.toc_mismatches(p) == []
