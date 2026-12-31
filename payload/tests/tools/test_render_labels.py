"""項目名（原本の YAML の鍵）が、render.py の見出しの表にそろっているか（backlog 166）。

見出しの表に無い項目は、案件の HTML・Excel に英字の項目名のまま出る。原本の形（各 Skill の references/schemas.md の
YAML の例）に項目を足したら、render.py の LABELS（原本ごとに意味が違えば FILE_LABELS）に業務の日本語の名前を足す。
"""
import pathlib
import re

import blank_templates
import id_shapes
import pytest
import render

pytestmark = pytest.mark.listing   # 一覧への載せ忘れは push の前に見つける（目印の説明は tests/conftest.py）
ROOT = pathlib.Path(__file__).resolve().parents[2]
# 見出しにならない鍵: 生成器への指定（meta・renders_to）と、項目名でなく値が鍵になっている所（役割の名前）。
# ID が鍵になる所（例: 社内の記録の sizes は成果物 ID が鍵）は、ID の形（tools/id_shapes.py）に合う鍵だけを外す
NOT_HEADINGS = {"meta", "renders_to", "PM", "PMO"}


def schema_keys() -> dict[str, set[str]]:
    """原本の形の全部の項目名 → それを持つ原本の名前。"""
    out: dict[str, set[str]] = {}

    def walk(x, name):
        if isinstance(x, dict):
            for k, v in x.items():
                if isinstance(k, str) and re.fullmatch(r"[A-Za-z_][\w-]*", k):
                    out.setdefault(k, set()).add(name)
                walk(v, name)
        elif isinstance(x, list):
            for v in x:
                walk(v, name)

    for (_kind, name), shape in blank_templates.shapes(ROOT).items():
        walk(shape["data"], name)
    return out


def test_原本の形の全部の項目名に日本語の見出しがある():
    keys = schema_keys()
    assert len(keys) > 300, "原本の形を読めていない"
    missing = {k: sorted(names) for k, names in keys.items()
               if k not in NOT_HEADINGS and not id_shapes.BODY_RE.fullmatch(k) and k not in render.LABELS
               and not all(k in render.FILE_LABELS.get(f"{n}.yaml", {}) for n in names)}
    assert missing == {}, "render.py の LABELS に日本語の名前を足す: " + "、".join(f"{k}（{'/'.join(v)}）" for k, v in sorted(missing.items()))


def test_見出しは項目名のままにしない():
    keep = {"ID", "API", "PR", "RFP", "IAM", "URL"}   # そのまま業務の言葉になる略語
    tables = [render.LABELS, *render.FILE_LABELS.values()]
    bad = {k: v for t in tables for k, v in t.items() if v not in keep and re.fullmatch(r"[a-z][a-z0-9_]*", str(v))}
    assert bad == {}


def test_backlog_166_で挙げた項目の見出し():
    for k in ("functions_excluded", "rule", "system", "usd_jpy", "as_of"):
        assert render.LABELS[k] != k


def test_表の見出しは項目名でなく日本語で出る():
    render.LINKS.start("x.html")
    html = render.table([{"id": "A-1", "as_of": "2026-12-23", "fk": "B-1", "severity": "高", "usd_jpy": 150}])
    head = html.split("</thead>")[0]
    assert "基準の日" in head and "外部キー" in head and "重大度" in head and "為替" in head
    assert not re.search(r">(as_of|fk|severity|usd_jpy)<", head)
