"""成果物の置き場所の直書きが残っていないことの検査（backlog 123）。置き場所は tools/deliverable_paths.py の 1 か所で決める。

範囲ごとに、前の構成の名前と（道具では）新しい構成の名前の直書きを探す。ENFORCED にある範囲は見つかれば失敗し、
ほかの範囲は一覧を警告に出すだけ（その範囲を直す PR で ENFORCED に足す）。
道具のコードは、文字列の値（前の名前と新しい名前）と docstring（前の名前だけ。--help に出て担当のエージェントが読む）を見て、
注記は見ない。ほかは行を見る。汎用版と、同期した後の案件の両方で回る。
"""
import ast
import pathlib
import re
import subprocess
import warnings

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
GENERIC = ROOT.name == "payload" and (ROOT.parent / "bin/sync_projects.py").is_file()   # 汎用版か、案件か
REPO = ROOT.parent if GENERIC else ROOT

# 見つかれば失敗にする範囲。guide（手順書のサイト）も止める（#106 の独立レビュー 2-2: 手順の文に無い場所が残り、読んだ人が探す）
ENFORCED: set[str] = {"tools", "texts", "workflows", "templates", "tests", "guide"}

_W = r"(?<![A-Za-z0-9])"   # doc_review・review_flow のような識別子の一部は数えない
LEGACY = [r"(?<![0-9])(?:00-common|10-pm|20-requirements|30-design|40-test|50-build|60-infra|90-other)(?![A-Za-z])",
          _W + r"_review(?![A-Za-z0-9_])", r"取り込んだ台帳(?=[/`]|$)", "_IPA様式", "_デジタル庁様式",   # 台帳は、フォルダの名前だけ
          r"(?:30-設計|40-テスト)/DOC-",   # 段のフォルダの前（2026-12-25 まで。設計とテストの文書のフォルダが工程のフォルダの直下）
          r"60-インフラ", r"99-補足資料"]   # 0.8 のフェーズに無いフォルダ（インフラは phase の工程、補足資料は 00-共通/補足資料 へ。2026-12-25）
NEW = ["00-共通", "10-PJ管理", "20-要件定義", "30-設計", "40-テスト", "50-実装", "60-移行", "70-運用保守", "90-その他", "共通/補足資料",
       r"_レビュー(?!指摘)", "_取込", r"_集計(?!\.)", _W + r"_incoming(?![A-Za-z0-9_])",   # レビュー指摘表というファイル名は数えない
       r"3[12]-(?:基本|詳細)設計", r"4[0-6]-(?:テスト計画|単体テスト|内部結合テスト|外部結合テスト|総合テスト|受入テスト|移行テスト)"]   # 段のフォルダ
# 道具で直書きしてよいファイル（置き場所を決める所）
TOOL_ALLOW = {"deliverable_paths.py"}


def scopes() -> dict[str, tuple[list[str], list[str]]]:
    """範囲 → (REPO からの対象のパス, 探す形)。案件では、汎用版から配るファイルだけを見る（CLAUDE.md などは案件が持つ）。"""
    p = "payload/" if GENERIC else ""
    out = {
        "tools": ([p + "tools"] + (["bin", "payload-infra/tools"] if GENERIC else []), LEGACY + NEW),
        "texts": ([p + ".claude"] + (["payload/CLAUDE.md", "payload-infra/.claude", "payload-infra/CLAUDE.md",
                                      ".claude/skills/sync-projects"] if GENERIC else []), LEGACY),
        "workflows": ([p + ".github"] + (["payload-infra/.github", ".github"] if GENERIC else []), LEGACY),
        "templates": ([p + "templates", p + "docs/documents.yaml"] + (["payload/docs/templates"] if GENERIC else []), LEGACY),
        "tests": ([p + "tests"], LEGACY),
    }
    if GENERIC:   # 手順書のサイト（改版の記録・後でやること・控え・試しの案件の記録は、そのときの名前で正しい）
        out["guide"] = (["docs"], LEGACY)
    return out


GUIDE_SKIP = re.compile(r"^docs/(changelog\.md|backlog\.md|changes/|lessons\.md|notes/|trial-usage/|templates/blank/|search-index\.json)|\.html$")
# 手順書の中の URL（試しの案件の古い枝への参照。そのときの名前で正しい）は数えない
URL = re.compile(r"https?://\S+")


def history_lines(path: pathlib.Path) -> set[int]:
    """手順書の経緯の欄（<details class="history"> から </details> まで）の行。経緯はそのときの名前で書くので数えない。"""
    out, inside = set(), False
    for n, t in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1):
        if '<details class="history"' in t:
            inside = True
        if inside:
            out.add(n)
        if inside and "</details>" in t:
            inside = False
    return out


# この検査と、前の構成を期待として持つテスト
TEST_ALLOW = {"test_no_legacy_paths.py", "test_deliverable_paths.py", "deliverable_paths_expected.yaml", "test_relayout.py",
              "test_roundtrip.py", "test_migrate.py", "relayout_case.py"}
TEXT = {".py", ".md", ".yaml", ".yml", ".json", ".toml", ".sh", ".mjs", ".js", ".txt", ""}


def files(rel: str) -> list[pathlib.Path]:
    """Git で管理するファイル（Git でなければ、そのまま下を全部）。"""
    base = REPO / rel
    if not base.exists():
        return []
    r = subprocess.run(["git", "ls-files", "-z", "--", rel], cwd=REPO, capture_output=True)
    if r.returncode == 0 and r.stdout:
        ps = [REPO / x for x in r.stdout.decode("utf-8").split("\0") if x]
    else:
        ps = [base] if base.is_file() else [p for p in base.rglob("*") if p.is_file() and "__pycache__" not in p.parts]
    return sorted(p for p in ps if p.is_file() and p.suffix in TEXT)


def code_strings(path: pathlib.Path) -> list[tuple[int, str]]:
    """.py の文字列の値（docstring を除く）と行番号。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and n.body \
                and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant):
            docs.add(id(n.body[0].value))
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docs]


def docstring_lines(path: pathlib.Path) -> list[tuple[int, str]]:
    """.py の docstring の行と行番号。"""
    tree = ast.parse(path.read_text(encoding="utf-8"))
    return [(n.body[0].lineno + i, line) for n in ast.walk(tree)
            if isinstance(n, ast.Module | ast.ClassDef | ast.FunctionDef | ast.AsyncFunctionDef) and ast.get_docstring(n)
            for i, line in enumerate(n.body[0].value.value.split("\n"))]


def scan(scope: str, paths: list[pathlib.Path], patterns: list[str]) -> list[str]:
    rx = re.compile("|".join(patterns))
    out = []
    for path in paths:
        rel = path.relative_to(REPO).as_posix() if path.is_relative_to(REPO) else path.name
        if (scope == "tools" and path.name in TOOL_ALLOW) or (scope == "tests" and path.name in TEST_ALLOW) \
                or (scope == "guide" and GUIDE_SKIP.search(rel)):
            continue
        if scope == "tools" and path.suffix == ".py":
            old = re.compile("|".join(LEGACY))   # docstring は新しい名前を説明に書いてよい
            lines = [(n, t, rx) for n, t in code_strings(path)] + [(n, t, old) for n, t in docstring_lines(path)]
        else:
            lines = [(n, URL.sub("", t) if scope == "guide" else t, rx)
                     for n, t in enumerate(path.read_text(encoding="utf-8", errors="replace").splitlines(), 1)]
            if scope == "guide":
                skip = history_lines(path)
                lines = [x for x in lines if x[0] not in skip]
        out += [f"{rel}:{n}: {m.group(0)}" for n, text, x in sorted(lines, key=lambda y: y[:2]) for m in [x.search(text)] if m]
    return out


def test_段のフォルダの前の名前と段のフォルダの直書きを見つける(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("deliverables/30-設計/DOC-D11_機能一覧/\n40-テスト/41-単体テスト/DOC-T04_単体テスト仕様書\n30-設計/ の下\n", encoding="utf-8")
    assert scan("texts", [p], LEGACY) == ["x.md:1: 30-設計/DOC-"]
    q = tmp_path / "y.py"
    q.write_text('A = "40-テスト/43-外部結合テスト"\n', encoding="utf-8")
    assert scan("tools", [q], LEGACY + NEW) == ["y.py:1: 40-テスト"]


def test_手順書は_URL_の中の前の名前を数えない(tmp_path):
    p = tmp_path / "x.md"
    p.write_text("[例](https://github.com/o/r/blob/v1/deliverables/10-pm/a.html)\n雛形は deliverables/10-pm/_review/ に置く\n", encoding="utf-8")
    assert scan("guide", [p], LEGACY) == ["x.md:2: 10-pm"]


def test_手順書は経緯の欄の前の名前を数えない(tmp_path):
    p = tmp_path / "x.md"
    p.write_text('<details class="history" markdown="1">\n| 補足資料（0.4.0 は 99-補足資料/） | 指摘 |\n</details>\n'
                 "置き場所は 99-補足資料/ に置く\n", encoding="utf-8")
    assert scan("guide", [p], LEGACY) == ["x.md:4: 99-補足資料"]


def test_探し方は識別子の一部を数えず_docstring_は前の名前だけを見る(tmp_path):
    p = tmp_path / "x.py"
    p.write_text('"""deliverables/10-pm/_review の説明"""\nFIG = "doc_review"\nA = "deliverables/10-pm"\n'
                 'def f():\n    """_incoming/"""\n    return f"{A}/_incoming/x"\n', encoding="utf-8")
    assert scan("tools", [p], LEGACY + NEW) == ["x.py:1: 10-pm", "x.py:3: 10-pm", "x.py:6: _incoming"]


@pytest.mark.parametrize("scope", sorted(scopes()))
def test_置き場所の直書きが残っていない(scope):
    rels, patterns = scopes()[scope]
    found = scan(scope, [p for rel in rels for p in files(rel)], patterns)
    if scope in ENFORCED:
        assert not found, "置き場所は tools/deliverable_paths.py の定数と関数から作る:\n" + "\n".join(found)
    elif found:
        warnings.warn(f"置き場所の直書き（{scope}）{len(found)} 件:\n" + "\n".join(found[:40]), stacklevel=1)
