"""担当のモデルの割り当て（templates/standards/agent-models.yaml）と、担当の定義・統括の Skill・Actions の一致。

案件が自分の担当を足してもよいように、ここでは「表にある担当が表どおり」と「どの担当も別名の opus か sonnet」を見る。
汎用版の担当が表から漏れていないかは、汎用版のルートの tests/harness/test_agent_models.py が見る。
"""
from __future__ import annotations

import pathlib
import re

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TABLE = yaml.safe_load((ROOT / "templates/standards/agent-models.yaml").read_text(encoding="utf-8"))
EXPECTED = {name: model for model, names in TABLE["agents"].items() for name in names}


def model_of(path: pathlib.Path) -> str | None:
    front = re.match(r"\A---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert front, f"{path} に frontmatter が無い"
    found = re.search(r"^model:[ \t]*(\S+)[ \t]*$", front.group(1), re.M)
    return found.group(1) if found else None


def test_table_lists_each_agent_once():
    names = [n for ns in TABLE["agents"].values() for n in ns]
    assert len(names) == len(set(names))
    assert set(TABLE["agents"]) == {"opus", "sonnet"}


def test_every_agent_uses_alias():
    """inherit・版の固定・指定なしを残さない。"""
    bad = {p.stem: model_of(p) for p in (ROOT / ".claude/agents").glob("*.md") if model_of(p) not in ("opus", "sonnet")}
    assert not bad


def test_agents_match_table():
    actual = {}
    for name in EXPECTED:
        path = ROOT / ".claude/agents" / f"{name}.md"
        actual[name] = model_of(path) if path.exists() else "（定義が無い）"
    assert actual == EXPECTED


def test_review_escalation_steps():
    """レビューの段上げ: 同じ担当 1 回 → opus 2 回 → fable 1 回 → 方針の見直し。HARNESS の表と合わせる。"""
    assert "lead" in TABLE["lead"]["skills"]
    assert TABLE["escalation"]["review"] == [{"model": "same", "times": 1}, {"model": "opus", "times": 2},
                                             {"model": "fable", "times": 1}, {"rethink": 1}]
    harness = (ROOT / ".claude/HARNESS.md").read_text(encoding="utf-8")
    assert "### レビューの段上げ" in harness and "方針の見直し" in harness


def test_lead_skills_and_actions_use_lead_model():
    lead = TABLE["lead"]["model"]
    actual = {s: model_of(ROOT / ".claude/skills" / s / "SKILL.md") for s in TABLE["lead"]["skills"]}
    assert actual == dict.fromkeys(TABLE["lead"]["skills"], lead)
    workflow = (ROOT / ".github/workflows/build-loop.yml").read_text(encoding="utf-8")
    assert f"--model {lead} " in workflow
