"""表の列の幅: 長い文と短い文が混ざった案件でも、HTML の表の列が潰れない（visual_check T1）。
短い見本の文では通り、案件の長い文で初めて崩れるので、原本の文を 3 つに 1 つ長くしてから作る。"""
import re

import pytest
import yaml

import render
import visual_check as V
from test_visual_check import _chromium, many_business_project

LONG = "（取引先ごとの例外があるときは、営業の担当が内容を確かめてから登録し、確かめた日と相手を記録に残す）"
TEXT_KEYS = {"name", "label", "description", "note", "step", "trigger", "text", "purpose", "role", "title",
             "rule", "reason", "condition", "summary"}


def lengthen(x, seen: list) -> None:
    """文の値の 3 つに 1 つを長くする（番号・日付の値は変えない）。"""
    if isinstance(x, list):
        for v in x:
            lengthen(v, seen)
    elif isinstance(x, dict):
        for k, v in x.items():
            if k in TEXT_KEYS and isinstance(v, str) and len(v) >= 3 and not re.match(r"[A-Z]{2}-|\d", v):
                seen.append(k)
                if len(seen) % 3 == 0:
                    x[k] = v + LONG
            else:
                lengthen(v, seen)


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_長い文と短い文が混ざっても_HTML_の表の列は潰れない(tmp_path):
    root = many_business_project(tmp_path)
    seen = []
    for p in sorted((root / "docs").rglob("*.yaml")):   # 順を決める（どの文を長くするかが、置き場所の読み順で変わらない）
        if p.name == "documents.yaml":
            continue
        data = yaml.safe_load(p.read_text(encoding="utf-8"))
        lengthen(data, seen)
        p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")
    assert len(seen) >= 60, "長くする文が少なすぎて、何も確かめていない"
    render.render(root, root / "deliverables", today="2026-12-19")
    pages = [str(p) for p in sorted((root / "deliverables").rglob("*.html"))]
    assert any('class="flow-table' in open(p, encoding="utf-8").read() for p in pages)
    rep = V.run(root, pages, tmp_path / "shots", pdf=False)
    narrow = [(f["file"], i["msg"]) for f in rep["files"] for i in f["issues"] if i["code"] == "T1"]
    assert narrow == []
