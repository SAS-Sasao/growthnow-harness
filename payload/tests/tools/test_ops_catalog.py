"""テスト結果と運用保守の文書の置き場所・WBS の行・番号（内の輪）。通しは test_ops_catalog_flow.py。"""
import pathlib
import pytest
import re

import deliverable_paths as DP
import doc_map
import pj_manage
import render_forms
import spec_check
import wbs_catalog as C
import wbs_sheet
import yaml
from test_wbs_catalog import _root
from test_wbs_plan import _plan

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
DOCS = {d["id"]: d for d in CATALOG["documents"]}


def test_運用保守の文書は_運用保守のフォルダに置く():
    for did, name in (("DOC-O01", "運用・保守設計書"), ("DOC-O02", "運用手順書"), ("DOC-O03", "操作マニュアル"), ("DOC-O11", "引継ぎ一覧")):
        assert DP.doc_dir(DOCS[did]) == f"70-運用保守/{did}_{name}"


def test_テスト結果報告書は_段の名前からその段のフォルダを引き_知らない段は文書のフォルダに置く():
    d = DOCS["DOC-T21"]
    assert DP.level_doc_dir(d, "内部結合テスト") == "40-テスト/42-内部結合テスト/DOC-T21_テスト結果報告書"
    assert DP.level_doc_dir(d, "単体テスト") == f"{DP.STAGES['T']}/{DP.LEVELS['T'][1]['単体テスト']}/{DP.dir_name(d)}"   # WBS では実装にまとめる段
    assert DP.level_doc_dir(d, "システムテスト") == "40-テスト/44-総合テスト/DOC-T21_テスト結果報告書"   # 段の別名
    assert DP.level_doc_dir(d, "運用テスト") == DP.doc_dir(d) == f"{DP.STAGES['T']}/{DP.dir_name(d)}"
    assert DP.level_doc_dir(d, "結合テスト") == DP.doc_dir(d)   # 内部と外部の両方に当たる前の呼び方は、片方に決めない
    assert not [x for x in DP.undecided(CATALOG) if x.startswith("DOC-T21")]


def test_成果物の番号の工程の文字_O_を受ける():
    assert all(spec_check.DOC_ID_RE.fullmatch(x) for x in ("DOC-O01", "DOC-O11"))
    assert CATALOG["legend"]["stages"]["O"] == "運用保守"


@pytest.mark.listing
def test_目録の文書は_WBS_の行を持つか_持たない理由の区分に入る():
    assert C.unplaced(CATALOG) == []
    assert C.unplaced({"documents": [{"id": "DOC-O09", "name": "知らない", "stage": "運用保守"}]}) == []
    got = C.unplaced({"documents": [{"id": "DOC-Z09", "name": "段の無い文書", "stage": "稼働後"}]})
    assert len(got) == 1 and "DOC-Z09" in got[0]


def test_手で書いた段の行は_その段の行だけを足さない(tmp_path):
    root = _root(tmp_path)
    plan = _plan(root)
    cat = render_forms.load_catalog(ROOT)[0]
    plan["wbs"]["items"].append({"task": "内部結合の報告", "deliverable": "DOC-T21（内部結合テスト）", "phase": "1"})
    rows = C.proposals(root, plan, cat)[0]
    d = C.diff(root, plan, cat, rows)
    added = [r["key"] for r in d["add"] if "DOC-T21" in r["key"]]
    assert added == ["impl:DOC-T21", "xt:DOC-T21", "st:DOC-T21", "at:DOC-T21"]
    assert [r["key"] for r, _ in d["hand"] if "DOC-T21" in r["key"]] == ["it:DOC-T21"]


def test_段と版の行は_目録と合わない所を出さない(tmp_path):
    root = _root(tmp_path)
    cat = render_forms.load_catalog(ROOT)[0]
    rows = [r for r in C.proposals(root, _plan(root), cat)[0] if re.search(r"DOC-(O|T21)", r["key"])]
    docs = wbs_sheet.catalog_docs(cat)
    assert rows and all(wbs_sheet.deliverable_ref(r, docs)["problems"] == [] for r in rows)


def test_運用保守の文書とテスト結果報告書は_元になる成果物を受ける():
    """受ける成果物が無いと、関連の図と本文が「案件の最初に作る」と出し、何を読んで書くかが分からない。"""
    into = {to: {d["id"] for d in CATALOG["documents"] for f in d.get("feeds") or [] if f.get("to") == to}
            for to in ("DOC-O01", "DOC-O02", "DOC-O03", "DOC-T21")}
    assert {"DOC-R02", "DOC-D01"} <= into["DOC-O01"] and {"DOC-O01", "DOC-D22"} <= into["DOC-O02"]
    assert "DOC-D23" in into["DOC-O03"] and "DOC-T01" in into["DOC-T21"]


def test_フォルダ構成の説明は_テスト結果報告書を各段のフォルダに載せ_テストの直下の行を作らない():
    by = {r["folder"]: r["docs"] for r in pj_manage.layout_rows(CATALOG["documents"])}
    levels = [f"{DP.OUT}/{DP.STAGES['T']}/{DP.LEVELS['T'][1][n]}/" for n in ("単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト")]
    assert all("テスト結果報告書" in by[k] for k in levels), by
    assert f"{DP.OUT}/{DP.STAGES['T']}/" not in by


def test_位置づけの文は_図で別の箱に含める元の文書も挙げる():
    """詳細設計書は図で 1 つの箱にまとめる。まとめても、何を読んで書く文書かは文に残す。"""
    m = doc_map.model(CATALOG, [])
    say = {i: "".join(doc_map.position_text(m, i)) for i in ("DOC-O02", "DOC-O03")}
    assert "画面詳細設計書" in say["DOC-O03"] and "バッチ詳細設計書" in say["DOC-O02"], say
