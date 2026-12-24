"""配るテスト（payload/tests/tools）が、案件の設定や原本のそろい具合で落ちないこと。

汎用版の CI は配るテストを「設定なし・原本なし」でしか回さないので、案件の根を読むテストは同期した後の案件の CI で初めて落ちる。
ここでは配る中身の写しに、結果を変えやすい設定を置いて、案件の根を読むことがあるテストのファイルを回す。
"""
from __future__ import annotations

import ast
import importlib.util
import os
import pathlib
import shutil
import subprocess
import textwrap

import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
READS_PROJECT_ROOT = ("test_lead_brief.py", "test_docstruct.py", "test_mig_check.py")
ADDED_LISTS = ("tm_class", "tm_how")   # 後から足した選択肢。docs/** は同期しないので、前に作った案件の一覧には無い

SETUP = textwrap.dedent("""\
    import pathlib, sys, yaml
    root = pathlib.Path.cwd(); sys.path.insert(0, str(root / "tools"))
    import render_forms, req_ready

    def put(rel, data):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")

    catalog = render_forms.load_catalog(root)[0]
    for rel in req_ready.required_sources(catalog, False):          # 要件定義の原本が全部そろった
        put(rel, {"items": [{"id": "X-001", "name": "そろった原本"}]})
    put("project.yaml", {"project": {"name": "別の案件", "business": "main",   # 別の型の案件
                                     "project_type": "migration", "data_migration": "有"}})
    put("docs/00-project/tailoring.yaml",                           # 要件定義のほかの文書は作らないと決めた
        {"items": [{"doc": d["id"], "create": "作成しない"} for d in catalog["documents"] if d.get("stage") != "要件定義"]})
    lists = yaml.safe_load((root / "docs/lists.yaml").read_text(encoding="utf-8"))   # 前に作った案件の選択肢の一覧
    for name in sys.argv[1:]:
        del lists["lists"][name]
    lists["checks"] = [c for c in lists["checks"] if c.get("list") not in sys.argv[1:]]
    put("docs/lists.yaml", lists)
    """)


def test_配るテストは_案件の設定と原本を変えても通る(tmp_path):
    case = tmp_path / "case"
    shutil.copytree(ROOT / "payload", case, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "deliverables"))
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}       # 写しの中の依存で回す（案件の CI と同じ）
    subprocess.run(["uv", "run", "python", "-c", SETUP, *ADDED_LISTS], cwd=case, env=env, check=True)
    r = subprocess.run(["uv", "run", "pytest", "-q", "-p", "no:cacheprovider", "-m", "not needs_office",
                        *[f"tests/tools/{f}" for f in READS_PROJECT_ROOT]], cwd=case, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR")) or " passed" in x)


def test_汎用版の選択肢の一覧に_配るテストが置く区分と移し方の語がある():
    """配るテストは案件の一覧を写さず自分で語を置くので、配る一覧とのずれはここで見る。"""
    lists = yaml.safe_load((ROOT / "payload/docs/lists.yaml").read_text(encoding="utf-8"))
    spec = importlib.util.spec_from_file_location("test_mig_check", ROOT / "payload/tests/tools/test_mig_check.py")
    words = next(n for n in ast.parse(spec.loader.get_source("test_mig_check")).body
                 if isinstance(n, ast.Assign) and n.targets[0].id == "TM_WORDS")
    for name, values in ast.literal_eval(words.value).items():
        assert lists["lists"][name]["values"] == values
        assert any(c.get("list") == name and c.get("file") == "traceability.yaml" for c in lists["checks"]), name
