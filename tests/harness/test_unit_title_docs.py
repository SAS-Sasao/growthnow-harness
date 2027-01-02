"""単体テストのケースの題のうち、汎用版でだけ確かめること。

手引き（docs/）は配らない。project.yaml は案件ごとの物で、同期では上書きしない。配るテストに置くと案件の CI で必ず落ちる。
"""
from __future__ import annotations

import pathlib

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_新しい案件の定義は_初めから止める():
    text = (ROOT / "payload/project.yaml").read_text(encoding="utf-8").replace('"{{', '"').replace('}}"', '"')
    assert yaml.safe_load(text)["checks"]["unit_case_title"] == "error"


def test_題の切り替え方は_手引きから引ける():
    assert "unit_case_title" in (ROOT / "docs/guide-design.md").read_text(encoding="utf-8")
