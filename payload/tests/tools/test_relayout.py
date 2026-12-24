"""成果物のディレクトリの組み替え（backlog 123）の前の動きを留めるテスト: 生成の木・リンク・--check。

構成を切り替える PR では、EXPECTED を新しい木に書き換える（差分で何が変わったかが分かるようにする）。
"""
import re

import customer_words
import pytest
import relayout_case as C
import render
import site_links

EXPECTED = """
10-pm/DOC-P01_PJ計画書.html
10-pm/DOC-P01_PJ計画書.pptx
10-pm/DOC-P01_PJ計画書.xlsx
10-pm/DOC-P11_問合せ一覧.html
10-pm/DOC-P11_問合せ一覧.xlsx
10-pm/DOC-P12-DS_課題管理簿.xlsx
10-pm/DOC-P13-DS_リスク管理簿.xlsx
10-pm/_DOC-P90_見積内訳_社内用.pptx
10-pm/_review/README.md
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D03_基本設計書_業務の一覧.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D10_データ移行の対応表.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D11_機能一覧.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D13_画面一覧.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D17_エンティティ一覧.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-D18_CRUDマトリックス.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-P01_PJ計画書.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-R01_業務要件定義書.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-R02_システム要件定義書_全体.xlsx
10-pm/_review/雛形/DOC-P15_レビュー指摘表_DOC-R12_ステークホルダー一覧.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D03_基本設計書_業務の一覧.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D10_データ移行の対応表.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D11_機能一覧.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D13_画面一覧.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D17_エンティティ一覧.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-D18_CRUDマトリックス.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-P01_PJ計画書.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R01_業務要件定義書.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R02_システム要件定義書_全体.xlsx
10-pm/_review/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R12_ステークホルダー一覧.xlsx
20-requirements/DOC-R01_業務要件定義書.html
20-requirements/DOC-R01_業務要件定義書.pptx
20-requirements/DOC-R01_業務要件定義書.xlsx
20-requirements/DOC-R02-SS01_システム要件定義書_受注.html
20-requirements/DOC-R02-SS01_システム要件定義書_受注.pptx
20-requirements/DOC-R02-SS01_システム要件定義書_受注.xlsx
20-requirements/DOC-R02-SS02_システム要件定義書_請求.html
20-requirements/DOC-R02-SS02_システム要件定義書_請求.pptx
20-requirements/DOC-R02-SS02_システム要件定義書_請求.xlsx
20-requirements/DOC-R02_システム要件定義書_全体.html
20-requirements/DOC-R02_システム要件定義書_全体.pptx
20-requirements/DOC-R11-IPA_非機能要求グレード活用シート.xlsx
20-requirements/DOC-R12_ステークホルダー一覧.xlsx
30-design/DOC-D02_モジュール設計書.html
30-design/DOC-D03_基本設計書_業務の一覧.html
30-design/DOC-D10_データ移行の対応表.html
30-design/DOC-D11_機能一覧.html
30-design/DOC-D11_機能一覧.xlsx
30-design/DOC-D13_画面一覧.html
30-design/DOC-D13_画面一覧.xlsx
30-design/DOC-D17_エンティティ一覧.html
30-design/DOC-D17_エンティティ一覧.xlsx
30-design/DOC-D18_CRUDマトリックス.html
30-design/DOC-D19_テーブル一覧.html
30-design/DOC-D19_テーブル一覧.xlsx
30-design/テーブル定義書/EN-001_受注.xlsx
30-design/基本設計書/BP-01_受注.xlsx
30-design/機能詳細設計書/FN-001_受注登録.xlsx
30-design/画面詳細設計書/SC-01_受注登録.xlsx
40-test/単体テスト仕様書/FN-001_受注登録.xlsx
99-補足資料/DOC-P01-DS_PJ計画書.docx
99-補足資料/DOC-P02-DS_WBS.xlsx
99-補足資料/DOC-R00-DS_要件定義書.docx
00-common/DOC-X04_成果物定義書.pptx
DOC-X01_成果物一覧.xlsx
_trace.html
assets/doc.css
assets/doc.js
index.html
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


def test_移し替えの土台の前の構成は_生成の木と同じ():
    """relayout_case.MOVES に固定した前の構成が、実際の生成と食い違わないこと（取り込んだ台帳・集計・_incoming は生成しない）。"""
    made = {p for p in [*C.MOVES, *C.STAYS] if "取り込んだ台帳" not in p and "集計" not in p and not p.startswith("_incoming/")}
    # 前の構成（0.7.3 まで）のファイル名は様式の名前を含む。0.7.4 で名前から外した（backlog 113-2）
    # 0.7.7 で足した成果物定義書は前の構成に無い
    assert {re.sub(r"_(デジタル庁|IPA)様式(?=\.)", "", p) for p in made} == set(EXPECTED) - {"00-common/DOC-X04_成果物定義書.pptx"}
