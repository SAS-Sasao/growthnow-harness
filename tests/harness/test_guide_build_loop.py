"""手引きの「ビルドループの使い方」が、道具の引数・ラベル・Issue のひな形とずれていないか。"""
from __future__ import annotations

import pathlib
import re
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path[:0] = [str(ROOT / "payload/tools"), str(ROOT / "bin")]
import build_scope  # noqa: E402
import new_project  # noqa: E402

GUIDE = (ROOT / "docs/guide-build.md").read_text(encoding="utf-8")
SECTION = GUIDE.split("## ビルドループの使い方\n", 1)[-1].split("\n## ", 1)[0]


def test_手引きに使い方の節が1つあり_要る中身がそろう():
    assert GUIDE.count("## ビルドループの使い方\n") == 1
    for part in ("何をするか", "始める前に要る物", "手元で回す", "GitHub の Actions で回す", "引数", "途中で見る物", "止まったときの続け方", "終わると出る物"):
        assert f"### {part}" in SECTION, part
    assert "<svg" in SECTION or "img/" in SECTION or "```" in SECTION


def test_引数の表が道具と同じ():
    table = SECTION.split("### 引数", 1)[1].split("\n### ", 1)[0]
    rows = re.findall(r"^\| `([^`]+)` \|", table, re.M)
    assert rows == [a.form for a in build_scope.ARGS]


@pytest.mark.listing
def test_打ち方の例は全部_道具が読める形(tmp_path):
    base = tmp_path / "docs/02-design"
    for rel, items in {"05-modules/modules.yaml": [{"id": "MD-01", "name": "order", "label": "受注", "layer": "domain", "fn": ["FN-001"]},
                                                   {"id": "MD-02", "name": "inventory", "label": "在庫", "layer": "domain", "fn": ["FN-002"]}],
                       "01-functions/functions.yaml": [{"id": "FN-001", "name": "受注登録"}, {"id": "FN-002", "name": "在庫照会"}]}.items():
        (base / rel).parent.mkdir(parents=True)
        (base / rel).write_text(yaml.safe_dump({"items": items}, allow_unicode=True), encoding="utf-8")
    spec = tmp_path / "specs/features/sales/order.feature"
    spec.parent.mkdir(parents=True)
    spec.write_text("機能: 受注\n  @FN-001\n  シナリオ: a\n", encoding="utf-8")
    calls = re.findall(r"^/build-loop (.+)$", GUIDE, re.M)
    assert len(calls) >= 6
    pages = [*(ROOT / "docs").glob("*.md"), *(ROOT / "payload").rglob("*.md"), ROOT / "README.md"]      # 手引き・Skill・ひな形のどこに書いた呼び方も
    written = [c for p in pages if p.name != "changelog.md" and ".venv" not in p.parts
               for c in re.findall(r"(?:^|`)/build-loop ([^`\n]+)", p.read_text(encoding="utf-8"), re.M)]
    assert len(written) > len(calls)
    for c in written:
        words = re.sub(r"<[^>]*>", "受注", c.split("#")[0].replace("{Issue 番号}", "12").replace("local|poc|aws", "local")).split()
        words += ["local"] if words[-1] == "--deploy" else []                 # 引数の名前だけを指した文
        build_scope.parse(tmp_path, words)
    used = " ".join(calls)
    for a in build_scope.ARGS:                            # どの引数にも、打ち方の例が 1 つある
        assert a.example in used, a.form


def test_ラベルは_新しい案件に作られ_手引きと手順書に書いてある():
    names = {n for n, *_ in new_project.LABELS["app"]}
    assert {"loop:run", "loop:ok", "loop:blocked"} <= names
    runbook = (ROOT / "docs/runbook.md").read_text(encoding="utf-8")
    for label in ("loop:run", "loop:ok", "loop:blocked"):
        assert f"`{label}`" in SECTION and f"`{label}`" in runbook, label


def test_残る穴を手引きに書いてある():
    """人の鍵で動く AI が loop:ok を付けたとき、付けたのが人かは GitHub の記録では見分けられない。"""
    assert re.search(r"loop:ok.*人の鍵|人の鍵.*loop:ok", SECTION)


def test_Issue_のひな形に業務機能の欄がある():
    form = (ROOT / "payload/.github/ISSUE_TEMPLATE/build-loop.md").read_text(encoding="utf-8")
    for field in ("業務機能", "足す機能", "外す機能", "feature", "入口"):
        assert re.search(rf"^- {field}(（[^）]*）)?: ", form, re.M), field
