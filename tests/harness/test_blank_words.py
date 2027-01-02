"""公開の雛形集（docs/templates/blank/）に社内の語が無い。語の原本は payload/templates/standards/customer-words.yaml。"""
import pathlib
import re
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))

import customer_words  # noqa: E402


def test_雛形集に社内の語が無い():
    blank = ROOT / "docs/templates/blank"
    assert any(blank.rglob("*.xlsx"))
    assert customer_words.scan(blank) == {}


def test_PJ計画書の原本の例に社内の語が無い():
    """担当は schemas.md の例を写して plan.yaml を書く。例に社内の語があると、どの案件でも客先向けの文書に出る。"""
    text = (ROOT / "payload/.claude/skills/req-docs/references/schemas.md").read_text(encoding="utf-8")
    hits = []
    section = "".join(text[text.index(head):text.index(tail)] for head, tail in (
        ("## plan.yaml・risks.yaml・estimate.yaml", "## infra-policy.yaml"),
        ("### PJ の目標と運営", "## 全体テスト計画と移行計画")))
    for block in re.findall(r"```yaml\n(.*?)```", section, re.S):
        for line in block.splitlines():
            if line.startswith("meta:"):   # 原本の管理の行。文書に出ない
                continue
            value = re.sub(r"(^|\s+)#.*$", "", line)          # comments are not rendered
            value = re.sub(r"gate: (req|spec)/v\d+", "", value)   # data key, rendered as the gate name
            value = re.sub(r"(?<![\w.])[A-Za-z_]+:(?=\s|$)", "", value)      # 欄の名前は客先向けの文書に出ない
            words = customer_words.find(value) + (["タグ"] if "タグ" in value else [])
            if words:
                hits.append((words, value.strip()))
    assert not hits, hits
