"""設計の凍結の直前の形の見本の案件で、凍結の検査（spec_check --release spec）がエラー 0 件になること（backlog 351）。

見本は、配る中身（payload）の写しに tests/harness/fixtures/frozen-sample/ を重ねた小さな案件である。要件定義と基本・詳細設計の
原本はそろい、実装はまだ無い（画面は src/web/internal と portal の雛形だけで、src/web/shared は無い。テストのコードも無い）。

このテストが落ちたら、足した検査や直した検査が求める物が、凍結の前に作れるかを先に確かめる。
  - 凍結の前に作れる物（要件・設計の原本、仕様）なら、見本に足す
  - 凍結の後の実装で作る物（src/ の中身、テストのコード、ビルドの成果）なら、凍結の検査で求めず、--build の検査へ移す。
    見本に足して通してはいけない（凍結が打てず、実装に入れない。backlog 345）

見本が持たない原本（バッチ・帳票・外部 IF・移行）だけに掛かる検査は、ここでは分からない。
"""
from __future__ import annotations

import json
import os
import pathlib
import shutil
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
SAMPLE = ROOT / "tests/harness/fixtures/frozen-sample"
# 見本の実装の側は、画面の雛形だけ（中身は空の部品）
SKELETON = ["src/web/internal/src/main.tsx", "src/web/portal/src/main.tsx"]


def run(case: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}   # 写しの中の依存で回す（案件の CI と同じ）
    return subprocess.run(["uv", "run", "python", *args], cwd=case, env=env, capture_output=True, text=True, timeout=600)


def findings(case: pathlib.Path, *args: str) -> dict:
    r = run(case, "tools/spec_check.py", *args, "--json")
    assert r.stdout.startswith("{"), r.stdout[-2000:] + r.stderr[-2000:]
    return json.loads(r.stdout)


@pytest.fixture(scope="module")
def case(tmp_path_factory) -> pathlib.Path:
    case = tmp_path_factory.mktemp("frozen") / "sample"
    shutil.copytree(ROOT / "payload", case, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "deliverables"))
    shutil.copytree(SAMPLE, case, dirs_exist_ok=True)
    project = case / "project.yaml"      # 雛形の置き換え（案件を作るときと同じ）
    project.write_text(project.read_text(encoding="utf-8").replace("{{PROJECT_TYPE}}", "standard").replace("{{INFRA_REPO}}", ""),
                       encoding="utf-8")
    # 画面の型と共通部品は標準の写し。共通の候補は道具で数え、採否はどれも「採らない」にする（写しを置くと標準とずれる）
    shutil.copy(case / "templates/standards/ui-parts.yaml", case / "docs/02-design/02-screens/ui-parts.yaml")
    r = run(case, "tools/common_scan.py", "scan")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    candidates = case / "docs/02-design/common-candidates.yaml"
    doc = yaml.safe_load(candidates.read_text(encoding="utf-8"))
    for item in doc["items"]:
        if not item.get("decision"):
            item.update(decision="採らない", reason="見本では共通にしない")
    candidates.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # 成果物の作成の要否は人が決める物（凍結の前に決められる）。見本は初期値のまま全部を「決めた」にする（文書が増えても追える）
    r = run(case, "tools/tailor.py", "init")
    assert r.returncode == 0, r.stdout[-2000:] + r.stderr[-2000:]
    tailoring = case / "docs/00-project/tailoring.yaml"
    doc = yaml.safe_load(tailoring.read_text(encoding="utf-8"))
    for row in doc["items"]:
        row.pop("auto", None)
        row["decided_on"] = "2026-12-01"
    tailoring.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return case


def test_見本の実装の側は画面の雛形だけで_共通の置き場もテストのコードも無い():
    """実装の物を見本に足して凍結の検査を通すのを止める。"""
    got = sorted(str(p.relative_to(SAMPLE)) for top in ("src", "tests", "db") for p in (SAMPLE / top).rglob("*") if p.is_file())
    assert got == SKELETON


def test_凍結の直前の形の見本は_凍結の検査がエラー_0_件(case):
    errors = findings(case, "--release", "spec")["errors"]
    assert errors == [], "\n".join(f'{e["code"]} {e["where"]}: {e["msg"]}' for e in errors)


def test_見本の雛形は実装の検査から見えている(case):
    """見本が検査の目に入らないまま、上のテストが通り続けないようにする。"""
    got = findings(case, "--build")
    assert [i for i in got["warnings"] if i["code"] == "UI11" and "画面の共通の置き場所" in i["msg"]], got["warnings"]
