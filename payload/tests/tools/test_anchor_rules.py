"""守る原則に戻って決める決まりが、読ませる所まで届いているか（決まりの本文は 1 か所。ほかは指す）。"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
RULE = ".claude/rules/spec-anchor.md"
SHOW = "tools/function_anchor.py show"


def text(rel):
    return (ROOT / rel).read_text(encoding="utf-8")


def section(t, head):
    m = re.search(rf"^{re.escape(head)}.*?\n(.*?)(?=^## |\Z)", t, re.M | re.S)
    assert m, head
    return m.group(1)


def test_決まりの本文は_1_か所にあり_ほかは指す():
    rule = text(RULE)
    for word in ("仕様 → テスト → コード", "正は YAML", "2 か所に書かない", "なぜ", "決まっていないこと", "1 つ以上", "黙って"):
        assert word in rule, word
    order = "仕様 → テスト → コード"
    copies = [p.relative_to(ROOT).as_posix() for p in (ROOT / ".claude").rglob("*.md") if order in p.read_text(encoding="utf-8")]
    assert copies == [RULE]
    for rel in (".claude/agents/implementer.md", ".claude/agents/test-writer.md", ".claude/agents/review-spec.md", ".claude/agents/fr-analyst.md",
                ".claude/agents/function-designer.md", ".claude/skills/build-loop/SKILL.md", ".claude/HARNESS.md",
                ".claude/skills/req-docs/references/schemas.md", ".claude/skills/design-docs/references/schemas.md"):
        assert "spec-anchor.md" in text(rel), rel


def test_実装とテストの担当は_凍結した版の機能要件を読み_食い違えば止めて返す():
    for rel in (".claude/agents/implementer.md", ".claude/agents/test-writer.md"):
        t = text(rel)
        assert SHOW in section(t, "## 読むもの"), rel
        assert "守る原則" in section(t, "## しないこと") and "止めて" in section(t, "## しないこと"), rel


def test_実装の始めに_凍結の後の変更を確かめる():
    t = section(text(".claude/skills/build-loop/SKILL.md"), "## 1. 読む")
    assert "tools/function_anchor.py diff --feature" in t and "FA4" in t


@pytest.mark.listing
def test_設計の凍結で止める検査が優先度の表にある():
    import check_levels as CL
    table = CL.load_table(ROOT)["levels"]
    assert [table[c]["level"] for c in ("FA1", "FA2", "FA3", "FA4")] == ["高", "高", "高", "中"]
    assert all(table[c]["from"] == "spec" for c in ("FA1", "FA2", "FA3", "FA4"))


def test_選んだ原則が無いことは_知らせるだけの重さ():
    import check_levels as CL
    e = CL.load_table(ROOT)["levels"]["FA2.採用"]
    assert (e["level"], e["from"]) == ("低", "spec")
    t = text(".claude/skills/req-docs/references/schemas.md")
    assert "まだ決めていない" in t and "FA2.採用" in t and "| 必ず書く（" not in t   # 止めないのに「必ず」と書かない


def test_案から選ばなかった原則は_欠番に残すと書いてある():
    assert "選ばなかった" in section(text(RULE), "## 原則の選び方と番号")
    guide = ROOT.parent / "docs/guide-design.md"   # 汎用版のリポジトリだけにある手順書
    if guide.exists():
        t = guide.read_text(encoding="utf-8")
        part = t.split("\n### 機能ごとの守る原則を決める\n")[1]
        assert "principles_retired" in re.split(r"\n#{2,3} ", part)[0]   # 次の見出しの前まで


# 配る雛形の中身の確かめ。案件は自分の原本や設定を書き換えるので、汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_雛形の案件の設定は_範囲が空():
    import source_yaml as yaml
    t = re.sub(r"\{\{\w+\}\}", "x", text("project.yaml"))
    assert yaml.safe_load(t)["project"]["anchor_businesses"] == []
