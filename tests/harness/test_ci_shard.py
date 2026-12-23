"""CI で payload のテストを分けて回すとき（bin/ci_shard.py と .github/workflows/ci.yml）、どのテストも落とさないことのテスト。"""
from __future__ import annotations

import pathlib
import tomllib

import pytest
import yaml

import ci_shard

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKFLOW = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
MATRIX = WORKFLOW["jobs"]["shard"]["strategy"]["matrix"]["shard"]


def test_全部のテストのファイルがどれか_1_組だけに入る():
    every = ci_shard.files()
    groups = ci_shard.split(len(MATRIX), every)
    assert every and all(groups)
    assert sorted(f for g in groups for f in g) == every


def test_拾う名前は_pytest_の集め方と合っている():
    options = tomllib.loads((ROOT / "payload/pyproject.toml").read_text(encoding="utf-8"))["tool"]["pytest"]["ini_options"]
    assert options["testpaths"] == ["tests"] and "python_files" not in options   # 変えたら ci_shard の PATTERNS も直す


def test_CI_は組の数だけ並べて_1_つでも落ちれば_test_が落ちる():
    assert MATRIX == list(range(1, len(MATRIX) + 1))
    runs = "\n".join(s.get("run", "") for s in WORKFLOW["jobs"]["shard"]["steps"])
    assert f"ci_shard.py ${{{{ matrix.shard }}}} {len(MATRIX)}" in runs
    total = WORKFLOW["jobs"]["test"]
    assert total["needs"] == "shard" and total["if"] == "always()"
    assert 'needs.shard.result }}" = success' in total["steps"][0]["run"]


@pytest.mark.parametrize("argv", [["0", "3"], ["4", "3"]])
def test_無い組を指せば失敗にする(argv, capsys):
    assert ci_shard.main(argv) == 1 and not capsys.readouterr().out
