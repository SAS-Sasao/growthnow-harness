"""配るテスト（payload/tests/tools）が、案件の設定や原本のそろい具合で落ちないこと。

汎用版の CI は配るテストを「設定なし・原本なし」でしか回さないので、案件の根を読むテストは同期した後の案件の CI で初めて落ちる。
ここでは配る中身の写しに、結果を変えやすい設定を置いて、案件の根を読むことがあるテストのファイルを回す。
"""
from __future__ import annotations

import os
import pathlib
import shutil
import subprocess
import textwrap

ROOT = pathlib.Path(__file__).resolve().parents[2]
READS_PROJECT_ROOT = ("test_lead_brief.py", "test_docstruct.py", "test_mig_check.py", "test_common_check.py", "test_deploy_gate.py",
                      "test_local_only.py", "test_blank_templates.py", "test_wbs_sheet.py", "test_flow_sheet.py", "test_review_sheet.py",
                      "test_visual_check.py")
# 前に作った案件: docs/** と .gitignore は同期しないので、最初の版の一覧のままで、後から足した原本が無い
FIRST_LISTS = ROOT / "tests/harness/fixtures/first-release-lists.yaml"
ADDED_LATER = ("docs/00-project/check-waivers.yaml", "docs/00-project/environments.yaml", "docs/00-project/lead-policy.yaml",
               "docs/00-project/lead/inbox.yaml", "docs/00-project/revisions.yaml")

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
                                     "project_type": "migration", "data_migration": "有"},
                         "run": {"deploy": "aws"}})
    put("docs/00-project/tailoring.yaml",                           # 要件定義のほかの文書は作らないと決めた
        {"items": [{"doc": d["id"], "create": "作成しない"} for d in catalog["documents"] if d.get("stage") != "要件定義"]})
    put("docs/00-project/lead/judgments.yaml", {"items": [{"id": "J-001", "title": "案件が書いた判断"}]})
    (root / "docs/lists.yaml").write_text(pathlib.Path(sys.argv[1]).read_text(encoding="utf-8"), encoding="utf-8")   # 前に作った案件の一覧
    for rel in sys.argv[2:]:                                        # 後から雛形に足した原本は無い
        (root / rel).unlink(missing_ok=True)
    ignore = root / ".gitignore"
    ignore.write_text("".join(x for x in ignore.read_text(encoding="utf-8").splitlines(True) if x.strip() != "/tmp/"), encoding="utf-8")
    """)


def test_配るテストは_案件の設定と原本を変えても通る(tmp_path):
    case = tmp_path / "case"
    shutil.copytree(ROOT / "payload", case, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "deliverables"))
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}       # 写しの中の依存で回す（案件の CI と同じ）
    subprocess.run(["uv", "run", "python", "-c", SETUP, str(FIRST_LISTS), *ADDED_LATER], cwd=case, env=env, check=True)
    r = subprocess.run(["uv", "run", "--with", "pytest-xdist", "pytest", "-q", "-n", "2", "-p", "no:cacheprovider", "-m", "not needs_office",
                        *[f"tests/tools/{f}" for f in READS_PROJECT_ROOT]], cwd=case, env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR")) or " passed" in x)


def test_配るテストが使う一覧の写しは_配る一覧と同じ():
    """配るテストは案件の docs/lists.yaml を読まず tests/tools/fixtures の写しを使う。写しがずれると確かめにならない。"""
    assert (ROOT / "payload/tests/tools/fixtures/lists.yaml").read_bytes() == (ROOT / "payload/docs/lists.yaml").read_bytes()
