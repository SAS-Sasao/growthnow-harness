"""汎用版の担当のモデルの割り当て（payload/templates/standards/agent-models.yaml）。

アプリの側の表と定義の一致は payload/tests/tools/test_agent_models.py が見る（案件にも配る）。
ここでは汎用版だけで見られることを見る: 担当が表から漏れていないこと・インフラの側（payload-infra/）の一致。
"""
from __future__ import annotations

import pathlib
import re

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
TABLE = yaml.safe_load((ROOT / "payload/templates/standards/agent-models.yaml").read_text(encoding="utf-8"))
INFRA = ROOT / "payload-infra/.claude"


def expected(groups: dict) -> dict:
    return {name: model for model, names in groups.items() for name in names}


def model_of(path: pathlib.Path) -> str | None:
    front = re.match(r"\A---\n(.*?)\n---\n", path.read_text(encoding="utf-8"), re.S)
    assert front, f"{path} に frontmatter が無い"
    found = re.search(r"^model:[ \t]*(\S+)[ \t]*$", front.group(1), re.M)
    return found.group(1) if found else None


@pytest.mark.listing
@pytest.mark.parametrize("folder,groups", [("payload", TABLE["agents"]), ("payload-infra", TABLE["infra"]["agents"])])
def test_no_agent_is_missing_from_table(folder, groups):
    defined = {p.stem for p in (ROOT / folder / ".claude/agents").glob("*.md")}
    assert set(expected(groups)) == defined


def test_infra_agents_match_table():
    want = expected(TABLE["infra"]["agents"])
    assert {n: model_of(INFRA / "agents" / f"{n}.md") for n in want} == want


def test_infra_lead_uses_lead_model_and_has_rules():
    for skill in TABLE["infra"]["lead_skills"]:
        assert model_of(INFRA / "skills" / skill / "SKILL.md") == TABLE["lead"]["model"]
    assert "## 担当のモデルと段上げ" in (INFRA / "HARNESS.md").read_text(encoding="utf-8")
