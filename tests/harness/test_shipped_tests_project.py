"""配るテスト（payload/tests/tools）が、案件の設定や原本のそろい具合で落ちないこと。

汎用版の CI は配るテストを「設定なし・原本なし」でしか回さないので、案件の根を読むテストは同期した後の案件の CI で初めて落ちる。
ここでは配る中身の写しに、結果を変えやすい設定を置いて、案件の根を読むことがあるテストのファイルを回す。
"""
from __future__ import annotations

import ast
import os
import pathlib
import re
import shutil
import subprocess
import textwrap

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
WORKERS = str(os.cpu_count() or 2) if os.environ.get("CI") else "2"   # 根の job で最後まで残る 1 本なので、CI では空いた CPU を全部使う
READS_PROJECT_ROOT = ("test_lock_release.py",
                      "test_lead_brief.py", "test_docstruct.py", "test_mig_check.py", "test_common_check.py", "test_deploy_gate.py",
                      "test_local_only.py", "test_blank_templates.py", "test_wbs_sheet.py", "test_flow_sheet.py", "test_review_sheet.py",
                      "test_visual_check.py", "test_visual_check_triggers.py",
                      "test_plan_review.py", "test_plan_review_cases.py", "test_plan_review_phase.py", "test_plan_review_sheet.py", "test_phase_report.py",
                      "test_unit_title.py")
# 前に作った案件: docs/** と .gitignore は同期しないので、最初の版の一覧のままで、後から足した原本が無い
FIRST_LISTS = ROOT / "tests/harness/fixtures/first-release-lists.yaml"
ADDED_LATER = ("docs/00-project/check-waivers.yaml", "docs/00-project/environments.yaml", "docs/00-project/lead-policy.yaml",
               "docs/00-project/lead/inbox.yaml", "docs/00-project/revisions.yaml", "docs/00-project/test-unlocks.yaml")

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


def ship(tmp_path: pathlib.Path) -> pathlib.Path:
    case = tmp_path / "case"
    shutil.copytree(ROOT / "payload", case, ignore=shutil.ignore_patterns(".venv", "__pycache__", ".pytest_cache", "deliverables"))
    return case


def test_配るテストは_案件の設定と原本を変えても通る(tmp_path):
    case = ship(tmp_path)
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}       # 写しの中の依存で回す（案件の CI と同じ）
    subprocess.run(["uv", "run", "python", "-c", SETUP, str(FIRST_LISTS), *ADDED_LATER], cwd=case, env=env, check=True)
    r = subprocess.run(["uv", "run", "pytest", "-q", "-n", WORKERS, "-p", "no:cacheprovider", "-m", "not needs_office",
                        *[f"tests/tools/{f}" for f in READS_PROJECT_ROOT]], cwd=case, env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR")) or " passed" in x)


def test_配るテストが使う一覧の写しは_配る一覧と同じ():
    """配るテストは案件の docs/lists.yaml を読まず tests/tools/fixtures の写しを使う。写しがずれると確かめにならない。"""
    assert (ROOT / "payload/tests/tools/fixtures/lists.yaml").read_bytes() == (ROOT / "payload/docs/lists.yaml").read_bytes()


# ---------------------------------------------------------------- 後から配った台帳と一覧（新しい案件・前からある案件・使い始めた案件）
LEDGER = "docs/00-project/lead/feedback.yaml"
LISTS = "docs/lists.yaml"
# 一覧を置いた仮の案件を作る補助ごとに、早い 1 件（補助が案件の docs/lists.yaml を読めば、どれも準備で落ちる）
USES_LISTS = ("test_render.py::test_入れ子の表は行の下に小さな表で出す",
              "test_render_forms.py::test_spec_check_の_X1_は様式と対応表の食い違いを警告する",
              "test_doc_import.py::test_init_は置き場所と説明を作り_置いた文書が無ければ何もしない",
              "test_deliverable_spec.py::test_並びは成果物一覧と同じ",
              "test_subsystems.py::test_行の属する先と_全体の版_サブシステム別の版の絞り方",
              "test_deliverable_paths.py::test_設計の道具の個別の設計書のパス",
              "test_visual_check.py::test_プルダウンは隠しシートのリストを名前で指す")
FILLED = {"items": [{"id": "FB-0001", "date": "2026-12-25", "said": "報告は短く", "purpose": "人が早く読めるように", "sort": "d", "dest": "CLAUDE.md",
                     "stop": "なし: 文の長さは人が見る", "cause": "報告の型が無かった", "status": "済"}]}


@pytest.mark.parametrize("shape", ["新しい案件", "台帳の無い前からある案件", "中身の入った台帳の案件"])
def test_後から配った台帳と一覧が_どの形の案件でも_配るテストは通る(tmp_path, shape):
    case = ship(tmp_path)
    if shape == "台帳の無い前からある案件":
        for rel in (LEDGER, LISTS):
            (case / rel).unlink()
    if shape == "中身の入った台帳の案件":
        (case / LEDGER).write_text(yaml.safe_dump(FILLED, allow_unicode=True), encoding="utf-8")
        (case / LISTS).write_text("lists: {}\nchecks: []\n", encoding="utf-8")   # 案件が一覧を書き換えた
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    r = subprocess.run(["uv", "run", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "tests/tools/test_feedback_ledger.py",
                        *[f"tests/tools/{t}" for t in USES_LISTS]], cwd=case, env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR")) or " passed" in x)


def test_配る指摘の台帳は空で_書き方の説明が付いている():
    text = (ROOT / "payload" / LEDGER).read_text(encoding="utf-8")
    assert yaml.safe_load(text) == {"items": []}
    for key in FILLED["items"][0]:
        assert f"{key}:" in text, key


# ---------------------------------------------------------------- 設定を書いた案件（範囲・配り方・知見の源など）で、案件の持つファイルを読むテスト
# 案件が持つファイル（harness.yaml の template）を、配るテストが自分の根から直に読む書き方。目録（docs/documents.yaml）と雛形・道具は同期されるので数えない
OWN = (r"project\.yaml|pyproject\.toml|\.gitignore|\.mcp\.json|(?:\.github/)?CODEOWNERS|(?<![\w/-])CLAUDE\.md|(?<![\w/-])README\.md|docs(?!/documents\.yaml)|specs|src|db|"
       r"tests/(?:unit|steps|e2e)")
READS_OWN = re.compile(rf"""(?:\b(?:ROOT|PAYLOAD|REPO)|parents\[2\]\)?)\s*/\s*f?["'](?:{OWN})|\btext\(["'](?:{OWN})|\(ROOT / d\)|for d in \([^)]*["']docs["']""")
KNOWN = {"test_雛形の案件の設定は_範囲が空", "test_ひな形の_project_yaml_の既定は_local", "test_ひな形の設定はモードが_local_で_新しい旗は無い",
         "test_配る_project_yaml_の既定は源なしで_例だけを書く", "test_ひな形の_gitignore_は_tmp_を入れない", "test_数え方に枚と行と節を並べない",
         "test_段のタグを_pytest_の目印に登録する", "test_案件の様式の手引きに_段を決める項目_phase_と_test_level_を書く",
         "test_ひな形の記録は空で_読める", "test_ひな形の_CODEOWNERS_は_承認の記録を人に回す"}


def reads_own_files(files) -> dict[str, str]:
    """案件が持つファイルを読む書き方のある配るテスト {テストの名前: ファイル}。クラスの中のテストは「クラス::テスト」。
    テストの関数（飾りを含む）と、そこから名前で引くファイル内の定数・補助の関数の先まで読む。
    拾わない形: 道具に根を渡して中で読ませるもの（spec_check.run(ROOT, …)・cwd=ROOT）と、READS_OWN に無い名前の根（HERE.parent.parent）。"""
    out = {}
    for f in files:
        source = f.read_text(encoding="utf-8")
        tree = ast.parse(source)
        named = {}   # ファイルの中で名前を引ける定義 {名前: [文]}
        for x in tree.body:
            if isinstance(x, (ast.FunctionDef, ast.ClassDef)):
                named.setdefault(x.name, []).append(x)
            elif isinstance(x, (ast.Assign, ast.AnnAssign)):
                for target in x.targets if isinstance(x, ast.Assign) else [x.target]:
                    for n in ast.walk(target):
                        if isinstance(n, ast.Name):
                            named.setdefault(n.id, []).append(x)
        words = {t.id: x.value.value for x in tree.body if isinstance(x, ast.Assign) and isinstance(x.value, ast.Constant) and isinstance(x.value.value, str)
                 for t in x.targets if isinstance(t, ast.Name)}   # パスの文字だけを持つ定数
        tests = [(x.name, x) for x in tree.body if isinstance(x, ast.FunctionDef)]
        tests += [(f"{c.name}::{x.name}", x) for c in tree.body if isinstance(c, ast.ClassDef) for x in c.body if isinstance(x, ast.FunctionDef)]
        for name, test in tests:
            if not test.name.startswith("test_"):
                continue
            seen, queue, bodies = set(), [test], []
            while queue:
                node = queue.pop()
                bodies += [ast.get_source_segment(source, x) for x in [*getattr(node, "decorator_list", []), node]]
                for n in ast.walk(node):
                    ref = n.id if isinstance(n, ast.Name) else n.arg if isinstance(n, ast.arg) else None   # 引数の名前は fixture
                    if ref in named and ref not in seen:
                        seen.add(ref)
                        queue += [x for x in named[ref] if not isinstance(x, ast.ClassDef)]
            body = "\n".join(bodies)
            body = re.sub(r"\.joinpath\(\s*", " / ", body)
            body = re.sub(r"/ (\w+)\b", lambda m: f'/ "{words[m[1]]}"' if m[1] in words else m[0], body)
            body = re.sub(r"[\"']\s*/\s*[\"']", "/", body)   # "docs" / "documents.yaml" も 1 つのパスとして読む
            if READS_OWN.search(body):
                out[name] = f.name
    return out


UNLOCK = {"unlocks": [{"feature": "order", "files": {"tests/unit/order/test_a.py": "0" * 64}, "reason": "締めの時刻が決まる前に確定したので期待値を直す",
                       "approved_by": "佐藤 花子", "approved_on": "2026-12-25"}]}


def own_settings(case: pathlib.Path) -> None:
    """案件が持つファイルを、使い始めた案件の形に変える（設定を書き、原本に案件の言葉があり、前に配った手引きのまま）。"""
    p = case / "project.yaml"
    t = re.sub(r"\{\{\w+\}\}", "x", p.read_text(encoding="utf-8"))
    for a, b in (("anchor_businesses: []", "anchor_businesses: [受注]"), ("  deploy: local", "  deploy: aws"), ("  sources: []", "  sources: [{name: 蓄え, index: ../own}]"),
                 ("  glossary: warn", "  glossary: error"), ('project_type: "x"', "project_type: migration")):
        assert t.count(a) == 1, a
        t = t.replace(a, b)
    p.write_text(t, encoding="utf-8")
    req = case / "docs/01-requirements/03-system/functional-requirements.yaml"
    req.parent.mkdir(parents=True, exist_ok=True)
    req.write_text("items: [{id: FN-001, name: 帳票の印刷, kind: 機能, description: 数え方は 枚・行・節 から選ぶ}]\n", encoding="utf-8")
    (case / "docs/templates/README.md").write_text("# 自社の様式の置き場\n", encoding="utf-8")
    (case / LISTS).unlink()
    (case / ".gitignore").write_text(".venv/\n", encoding="utf-8")
    (case / "docs/00-project/test-unlocks.yaml").write_text(yaml.safe_dump(UNLOCK, allow_unicode=True), encoding="utf-8")   # 人が承認を 1 行書いた
    (case / ".github/CODEOWNERS").write_text("* @example\n", encoding="utf-8")   # 前に作った案件の表に、後から足した場所は無い
    toml = case / "pyproject.toml"
    t, n = re.subn(r"(?m)^markers = .*$", 'markers = ["e2e"]', toml.read_text(encoding="utf-8"))
    assert n == 1
    toml.write_text(t, encoding="utf-8")


READ_FORMS = {
    "直に": 'def test_a():\n    (ROOT / "project.yaml").read_text()\n',
    "定数": 'P = ROOT / "project.yaml"\ndef test_a():\n    P.read_text()\n',
    "文字だけの定数": 'P = "docs/lists.yaml"\ndef test_a():\n    (ROOT / P).read_text()\n',
    "承認の表": 'def test_a():\n    (ROOT / ".github/CODEOWNERS").read_text()\n',
    "定数から作った定数": 'D = ROOT / "docs"\nF = D / "lists.yaml"\ndef test_a():\n    F.read_text()\n',
    "補助の関数": 'def rd():\n    return (ROOT / "project.yaml").read_text()\ndef test_a():\n    rd()\n',
    "補助の関数の先の関数": 'def rd():\n    return (ROOT / "specs").glob("*")\ndef mid():\n    return rd()\ndef test_a():\n    mid()\n',
    "parametrize の飾り": 'import pytest\n@pytest.mark.parametrize("p", sorted((ROOT / "docs").rglob("*.yaml")))\ndef test_a(p):\n    p.read_text()\n',
    "クラスの中": 'class TestX:\n    def test_a(self):\n        (ROOT / "project.yaml").read_text()\n',
    "joinpath": 'def test_a():\n    ROOT.joinpath("project.yaml").read_text()\n',
    "README": 'def test_a():\n    (ROOT / "README.md").read_text()\n',
    "tests/unit": 'def test_a():\n    (ROOT / "tests" / "unit").rglob("*")\n',
}


@pytest.mark.parametrize("form", list(READ_FORMS))
def test_案件の持つファイルを読む書き方を_定数や補助の関数の先でも拾う(tmp_path, form):
    p = tmp_path / "test_x.py"
    p.write_text("ROOT = __import__('pathlib').Path('.')\n" + READ_FORMS[form], encoding="utf-8")
    assert [n.split("::")[-1] for n in reads_own_files([p])] == ["test_a"]


def test_同期する物だけを読むテストは拾わない(tmp_path):
    p = tmp_path / "test_x.py"
    p.write_text("P = ROOT / 'docs/documents.yaml'\ndef rd():\n    return (ROOT / 'templates').glob('*')\n"
                 "def test_a():\n    P.read_text(); rd(); (ROOT / '.claude/skills').glob('*')\n", encoding="utf-8")
    assert reads_own_files([p]) == {}


def test_案件が設定を書いても_案件の持つファイルを読む配るテストは通る(tmp_path):
    found = reads_own_files(sorted((ROOT / "payload/tests/tools").glob("test_*.py")))
    assert KNOWN <= set(found), KNOWN - set(found)   # 探し方が空振りしていない
    case = ship(tmp_path)
    own_settings(case)
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    r = subprocess.run(["uv", "run", "pytest", "-q", "-rfEs", "-p", "no:cacheprovider", "-m", "not needs_office", *sorted({f"tests/tools/{f}::{n}" for n, f in found.items()})],
                       cwd=case, env=env, capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR", "SKIPPED")) or " passed" in x)


def test_案件が目録の名前と体裁の字を変えても_計画の見直しの配るテストは通る(tmp_path):
    """成果物の名前と字の大きさは案件が変えてよい。見本の並びと頁の数の試験は、試験の側の写しで見る。"""
    case = ship(tmp_path)
    for rel, a, b in (("docs/documents.yaml", "  name: PJ 計画書\n", "  name: 計画の書\n"), ("docs/documents.yaml", "  name: 画面詳細設計書\n", "  name: 画面の書\n"),
                      ("templates/style.yaml", "table: { word: 10, excel: 10,", "table: { word: 10, excel: 11,")):
        p = case / rel
        t = p.read_text(encoding="utf-8")
        assert a in t, a
        p.write_text(t.replace(a, b), encoding="utf-8")
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}
    r = subprocess.run(["uv", "run", "pytest", "-q", "-rfE", "-p", "no:cacheprovider", "tests/tools/test_plan_review.py", "tests/tools/test_plan_review_cases.py",
                        "tests/tools/test_plan_review_phase.py", "tests/tools/test_plan_review_sheet.py", "tests/tools/test_phase_report.py"],
                       cwd=case, env=env, capture_output=True, text=True, timeout=900)
    assert r.returncode == 0, "\n".join(x for x in r.stdout.splitlines() if x.startswith(("FAILED", "ERROR")) or " passed" in x)
