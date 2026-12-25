"""成果物のディレクトリの組み替え（backlog 123）の前の動きを留めるテスト: 生成の木・リンク・--check。

EXPECTED は手で確かめた木（差分で何が変わったかが分かるようにする）。
"""
import pathlib

import customer_words
import pytest
import relayout_case as C
import render
import site_links

EXPECTED = """
00-共通/DOC-X04_成果物定義書/DOC-X04_成果物定義書.pptx
10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ計画書.html
10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ計画書.pptx
10-PJ管理/DOC-P01_PJ計画書/DOC-P01_PJ計画書.xlsx
10-PJ管理/DOC-P01_PJ計画書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-P01_PJ計画書.xlsx
10-PJ管理/DOC-P01_PJ計画書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-P01_PJ計画書.xlsx
10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.html
10-PJ管理/DOC-P11_問合せ一覧/DOC-P11_問合せ一覧.xlsx
10-PJ管理/DOC-P12-DS_課題管理簿/DOC-P12-DS_課題管理簿.xlsx
10-PJ管理/DOC-P13-DS_リスク管理簿/DOC-P13-DS_リスク管理簿.xlsx
10-PJ管理/DOC-P15_レビュー指摘表/_集計/README.md
10-PJ管理/DOC-P90_見積内訳_社内用/_DOC-P90_見積内訳_社内用.pptx
20-要件定義/DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.html
20-要件定義/DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.pptx
20-要件定義/DOC-R01_業務要件定義書/DOC-R01_業務要件定義書.xlsx
20-要件定義/DOC-R01_業務要件定義書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx
20-要件定義/DOC-R01_業務要件定義書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_システム要件定義書_受注.html
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_システム要件定義書_受注.pptx
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS01_システム要件定義書_受注.xlsx
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS02_システム要件定義書_請求.html
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS02_システム要件定義書_請求.pptx
20-要件定義/DOC-R02_システム要件定義書/DOC-R02-SS02_システム要件定義書_請求.xlsx
20-要件定義/DOC-R02_システム要件定義書/DOC-R02_システム要件定義書_全体.html
20-要件定義/DOC-R02_システム要件定義書/DOC-R02_システム要件定義書_全体.pptx
20-要件定義/DOC-R02_システム要件定義書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書_全体.xlsx
20-要件定義/DOC-R02_システム要件定義書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R02_システム要件定義書_全体.xlsx
20-要件定義/DOC-R11-IPA_非機能要求グレード活用シート/DOC-R11-IPA_非機能要求グレード活用シート.xlsx
20-要件定義/DOC-R12_ステークホルダー一覧/DOC-R12_ステークホルダー一覧.xlsx
20-要件定義/DOC-R12_ステークホルダー一覧/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-R12_ステークホルダー一覧.xlsx
20-要件定義/DOC-R12_ステークホルダー一覧/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R12_ステークホルダー一覧.xlsx
30-設計/32-詳細設計/DOC-D02_モジュール設計書/DOC-D02_モジュール設計書.html
30-設計/31-基本設計/DOC-D03_基本設計書/BP-01_受注.xlsx
30-設計/31-基本設計/DOC-D03_基本設計書/DOC-D03_基本設計書_業務の一覧.html
30-設計/31-基本設計/DOC-D03_基本設計書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D03_基本設計書_業務の一覧.xlsx
30-設計/31-基本設計/DOC-D03_基本設計書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D03_基本設計書_業務の一覧.xlsx
30-設計/31-基本設計/DOC-D10_データ移行の対応表/DOC-D10_データ移行の対応表.html
30-設計/31-基本設計/DOC-D10_データ移行の対応表/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D10_データ移行の対応表.xlsx
30-設計/31-基本設計/DOC-D10_データ移行の対応表/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D10_データ移行の対応表.xlsx
30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html
30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.xlsx
30-設計/31-基本設計/DOC-D11_機能一覧/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D11_機能一覧.xlsx
30-設計/31-基本設計/DOC-D11_機能一覧/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D11_機能一覧.xlsx
30-設計/31-基本設計/DOC-D13_画面一覧/DOC-D13_画面一覧.html
30-設計/31-基本設計/DOC-D13_画面一覧/DOC-D13_画面一覧.xlsx
30-設計/31-基本設計/DOC-D13_画面一覧/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D13_画面一覧.xlsx
30-設計/31-基本設計/DOC-D13_画面一覧/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D13_画面一覧.xlsx
30-設計/31-基本設計/DOC-D17_エンティティ一覧/DOC-D17_エンティティ一覧.html
30-設計/31-基本設計/DOC-D17_エンティティ一覧/DOC-D17_エンティティ一覧.xlsx
30-設計/31-基本設計/DOC-D17_エンティティ一覧/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D17_エンティティ一覧.xlsx
30-設計/31-基本設計/DOC-D17_エンティティ一覧/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D17_エンティティ一覧.xlsx
30-設計/31-基本設計/DOC-D18_CRUDマトリックス/DOC-D18_CRUDマトリックス.html
30-設計/31-基本設計/DOC-D18_CRUDマトリックス/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-D18_CRUDマトリックス.xlsx
30-設計/31-基本設計/DOC-D18_CRUDマトリックス/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D18_CRUDマトリックス.xlsx
30-設計/32-詳細設計/DOC-D19_テーブル一覧/DOC-D19_テーブル一覧.html
30-設計/32-詳細設計/DOC-D19_テーブル一覧/DOC-D19_テーブル一覧.xlsx
30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx
30-設計/32-詳細設計/DOC-D23_画面詳細設計書/SC-01_受注登録.xlsx
30-設計/32-詳細設計/DOC-D26_テーブル定義書/EN-001_受注.xlsx
40-テスト/41-単体テスト/DOC-T04_単体テスト仕様書/FN-001_受注登録.xlsx
00-共通/補足資料/DOC-P01-DS_PJ計画書/DOC-P01-DS_PJ計画書.docx
00-共通/補足資料/DOC-P02-DS_WBS/DOC-P02-DS_WBS.xlsx
00-共通/補足資料/DOC-R00-DS_要件定義書/DOC-R00-DS_要件定義書.docx
DOC-X01_成果物一覧.xlsx
_trace.html
assets/doc.css
assets/doc.js
index.html
20-要件定義/DOC-I01_インフラ方針書/DOC-I01_インフラ方針書.html
20-要件定義/DOC-I01_インフラ方針書/DOC-I01_インフラ方針書.pptx
30-設計/31-基本設計/DOC-I02_インフラ設計書/DOC-I02_インフラ設計書.html
30-設計/31-基本設計/DOC-I02_インフラ設計書/DOC-I02_インフラ設計書.pptx
30-設計/31-基本設計/DOC-I02_インフラ設計書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-I02_インフラ設計書.xlsx
30-設計/31-基本設計/DOC-I02_インフラ設計書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-I02_インフラ設計書.xlsx
30-設計/31-基本設計/DOC-I11_環境一覧/DOC-I11_環境一覧.xlsx
60-移行/DOC-P03_移行計画書/DOC-P03_移行計画書.html
60-移行/DOC-P03_移行計画書/DOC-P03_移行計画書.pptx
60-移行/DOC-P03_移行計画書/_レビュー/雛形/DOC-P15_レビュー指摘表_DOC-P03_移行計画書.xlsx
60-移行/DOC-P03_移行計画書/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-P03_移行計画書.xlsx
60-移行/DOC-P06_移行手順書/DOC-P06_移行手順書.html
60-移行/DOC-P06_移行手順書/DOC-P06_移行手順書.xlsx
""".split()


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """原本から 1 度だけ作った案件（スライドの生成が重いので、テストの間で使い回す）。"""
    root = C.make(tmp_path_factory.mktemp("relayout"))
    res = render.render(root, root / "deliverables", office_fit="off")
    assert res["errors"] == [], res["errors"]
    return root


def test_生成の木(built):
    assert C.tree(built / "deliverables") == sorted(EXPECTED)


def test_生成した客先向けの文書に道具の操作の語が無い(built):
    assert customer_words.scan(built / "deliverables") == {}


def test_生成した頁と_Excel_のリンクは切れていない(built):
    assert site_links.check(built / "deliverables") == []


def test_作った直後の_check_は差が無い(built):
    assert render.check(built, built / "deliverables") == []


def test_リンクの検査は_先の無いファイルとアンカーを見つける(tmp_path):
    from openpyxl import Workbook
    (tmp_path / "a").mkdir()
    (tmp_path / "index.html").write_text(
        '<a href="a/b.html#p1">ある</a><a href="a/b.html#p9">章が無い</a><a href="a/%E7%84%A1.html">無い</a>'
        '<a href="https://example.invalid/x">外</a><a href="#">頭</a><a href="#top">同じ頁に無い</a><img src="../x.png">', encoding="utf-8")
    (tmp_path / "a/b.html").write_text('<h2 id="p1">章</h2><a href="../index.html">戻る</a><script src="no.js"></script>', encoding="utf-8")
    wb = Workbook()
    wb.active["A1"] = "個別"
    wb.active["A1"].hyperlink = "a/c.xlsx"
    wb.active["A2"] = "中"
    wb.active["A2"].hyperlink = "#'Sheet'!A1"
    wb.save(tmp_path / "list.xlsx")
    (tmp_path / "_incoming").mkdir()   # 人が置いたものはリンク元にしない
    wb.save(tmp_path / "_incoming/list.xlsx")
    bad = site_links.check(tmp_path)
    assert [b.split(": ", 1)[1].split("（")[0] for b in bad] == [
        "no.js", "a/b.html#p9", "a/%E7%84%A1.html", "#top", "../x.png", "a/c.xlsx"], bad
    assert site_links.check(tmp_path, ("a/*", "index.html")) == ["index.html: ../x.png（出力の外を指す）"]
    assert site_links.main([str(tmp_path)]) == 1
    assert site_links.main([str(tmp_path / "無い")]) == 1


def test_移し替えた後の置き場所は_生成の木と同じ():
    """relayout_case.MOVES に固定した移し先が、実際の生成と食い違わないこと（取り込んだ台帳・集計の Excel・_incoming は生成しない）。"""
    made = {p for p in [*C.MOVES.values(), *C.STAYS] if pathlib.PurePosixPath(p).parent.name != "_レビュー"
            and not (p.endswith(".xlsx") and "集計" in pathlib.PurePosixPath(p).name) and not p.startswith("_incoming/")}
    assert made == set(EXPECTED)
