"""汎用版の担当は、全員がモデルの割り当ての表（payload/templates/standards/agent-models.yaml）に載る。

表と定義の model の一致は payload/tests/tools/test_agent_models.py が見る（案件にも配る）。
"""
from __future__ import annotations

import pathlib

import yaml

PAYLOAD = pathlib.Path(__file__).resolve().parents[2] / "payload"


def test_no_agent_is_missing_from_table():
    table = yaml.safe_load((PAYLOAD / "templates/standards/agent-models.yaml").read_text(encoding="utf-8"))
    listed = {n for names in table["agents"].values() for n in names}
    defined = {p.stem for p in (PAYLOAD / ".claude/agents").glob("*.md")}
    assert listed == defined
