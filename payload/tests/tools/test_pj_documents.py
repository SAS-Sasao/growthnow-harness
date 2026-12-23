"""PJ 計画書の「文書管理」（フォルダ構成と配置・版数・改版履歴・ファイル名・保管と廃棄・アクセス権）と「レビュー管理」の分け方。"""
import re
from pathlib import Path

import pytest
import yaml

import deliverable_paths as DP
import diagrams as dg
import pj_manage as pm

ROOT = Path(__file__).resolve().parents[2]
PLAN = {"meta": {"title": "PJ 計画"}, "management": {"documents": {"place": {"name": "SharePoint"}}}}


@pytest.fixture(autouse=True)
def _default_catalog(monkeypatch):
    """render・render_slides は案件の目録を pj_manage.CATALOG に残す。同じプロセスで先に走ったテストの目録を引き継がない。"""
    monkeypatch.setattr(pm, "CATALOG", None)


def _catalog():
    return yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["documents"]


def _tables(plan, skey):
    parts = pm.section_parts(skey, plan)
    return {parts[i - 1][1]: p for i, p in enumerate(parts) if p[0] == "table"}


def test_文書管理は配置と版数とファイル名と保管と権限を持ち_レビューの流れはレビュー管理にある():
    assert list(_tables(PLAN, "documents")) == ["フォルダ構成と配置", "版数の付け方", "ファイル名の付け方", "保管と廃棄", "アクセス権",
                                              "版を管理する対象の分担"]
    assert list(_tables(PLAN, "review")) == ["レビューの依頼の場所", "フォルダ", "レビューの流れ"]
    keys = pm.GROUPS[None]
    assert keys.index("review") == keys.index("documents") + 1 and "review" not in pm.SECTION_KEYS
    versions = " ".join(str(c) for r in _tables(PLAN, "documents")["版数の付け方"][2] for c in r)
    for w in ("1.0", "メジャー", "マイナー", "再び承認する", "改版履歴"):
        assert w in versions, w


def test_フォルダ構成は置き場の関数から引き_社内の文書は出さない():
    docs = _catalog()
    p01 = next(d for d in docs if d["id"] == "DOC-P01")
    rows = _tables(PLAN, "documents")["フォルダ構成と配置"][2]
    by = {r[0]: r[1] for r in rows}
    assert "PJ 計画書" in by[f"{DP.OUT}/{DP.stage_dir(p01)}/"]
    text = " ".join(str(c) for r in rows for c in r)
    assert "社内" not in text and "レビュー指摘表" in text
    assert not any(str(d["name"]) in text for d in docs if d.get("audience") == "社内")
    example = str(_tables(PLAN, "documents")["ファイル名の付け方"][2][0])
    assert DP.file_stem(p01) in example


def test_文書管理の表は案件が書けば差し替わる():
    plan = {"management": {"documents": {"numbering": [{"version": "A 版", "when": "承認", "approve": "要る", "reason": "契約"}]}}}
    assert [r[0] for r in _tables(plan, "documents")["版数の付け方"][2]] == ["A 版"]
    assert len(_tables(plan, "documents")["保管と廃棄"][2]) == 4


def test_版数の図は承認の要らないマイナーを破線にし_HTML_の第4部に両方の図が出る():
    import render
    d = pm.dev_flow("doc_versions", PLAN)
    assert [b["dashed"] for b in d["boxes"]] == [False, False, True, False]
    part = next(p for x in _catalog() if x["id"] == "DOC-P01" for p in x["parts"] if p["part"] == "4")
    assert [f["kind"] for f in part["figures"]] == ["escalation", "doc_versions", "doc_review", "review_flow"]
    for k in ("doc_versions", "doc_review"):
        svg = dg.render_figure(k, {"plan": PLAN}, doc_id="T")
        assert "fig-missing" not in svg and "…" not in svg, svg[:300]
    html = render.body_html("docs/01-requirements/04-plan/plan.yaml", PLAN, part={"keys": ["management"]})
    heads = [re.sub(r"<[^>]+>", "", h) for h in re.findall(r"<h4[^>]*>(.*?)</h4>", html)]
    assert [h.split(". ", 1)[1] for h in heads][-3:] == ["文書管理", "レビュー管理", "客先レビューの指摘"]


def test_PJ_計画書の章の文は_AI_に触れない():
    import render
    words = re.compile(r"(?<![A-Za-z])(AI|LLM)(?![A-Za-z])|生成AI|エージェント|Claude|claude|人工知能|プロンプト")
    for keys in (["management"], ["development"]):
        html = render.body_html("docs/01-requirements/04-plan/plan.yaml", PLAN, part={"keys": keys, "always": True})
        hit = words.search(re.sub(r"<[^>]+>", " ", html))
        assert not hit, (keys, hit and hit.string[max(0, hit.start() - 40):hit.end() + 40])
