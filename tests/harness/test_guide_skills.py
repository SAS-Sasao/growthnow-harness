"""手引きの「Skill の一覧」が、置いてある Skill と 1 つずつ同じ。足した人が一覧に足し忘れると、読む人は在ることに気づけない。"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TABLES = {".claude": "**汎用版のリポジトリ**", "payload/.claude": "**案件のリポジトリ（アプリ）**", "payload-infra/.claude": "**案件のリポジトリ（インフラ）**"}


def rows(title: str) -> dict[str, list[str]]:
    section = (ROOT / "docs/guide-ops.md").read_text(encoding="utf-8").split("\n## Skill の一覧\n", 1)[1].split("\n## ", 1)[0]
    part = re.split(r"\n\*\*(?:汎用版|案件)のリポジトリ", section.split(title, 1)[1])[0]
    cells = [[c.strip() for c in line.strip("|").split("|")] for line in part.splitlines() if line.startswith("| `")]
    return {c[0].strip("`").lstrip("/"): c for c in cells}


@pytest.mark.parametrize("base", TABLES)
def test_Skill_の一覧は_置いてある_Skill_と同じ(base):
    assert set(rows(TABLES[base])) == {p.parent.name for p in (ROOT / base / "skills").glob("*/SKILL.md")}


@pytest.mark.parametrize("base", TABLES)
def test_AI_が自分では始めない_Skill_には_人が起動の印がある(base):
    for name, row in rows(TABLES[base]).items():
        head = (ROOT / base / "skills" / name / "SKILL.md").read_text(encoding="utf-8").split("\n---", 1)[0]
        if "disable-model-invocation: true" in head:
            assert row[1].startswith("○") and row[0].startswith("`/"), name
