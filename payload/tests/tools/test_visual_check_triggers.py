"""見る道具（visual_check）の、全部を撮る条件の一覧の検査。変えた道具が条件に無いと、見え方の崩れを CI が見落とす。

test_visual_check.py から分けてある。そちらは読み込むだけで Chromium と本物の Office の有無を調べて 10 秒を超えるので、
push の前の検査（印 listing）に入れられない。
"""
import fnmatch
import pathlib
import re

import pytest
import visual_check as V
import yaml

pytestmark = pytest.mark.listing   # 一覧への載せ忘れは push の前に見つける（目印の説明は tests/conftest.py）
REPO = pathlib.Path(__file__).resolve().parents[2]


# ---------------------------------------------------------------- CI が起動する条件と、全部を撮る条件
def gh_glob(pattern: str, path: str) -> bool:
    """GitHub Actions の paths の形（* は / をまたがない。** はまたぐ）。"""
    return re.fullmatch(re.escape(pattern).replace(r"\*\*", ".*").replace(r"\*", "[^/]*"), path) is not None


def not_triggering(paths: list[str]) -> list[str]:
    """全部を撮る条件（FULL_WHEN。* は / もまたぐ）のうち、その変更だけの PR で workflow が起動しないもの。"""
    return [p for p in V.FULL_WHEN if not any(gh_glob(q, p.replace("*", "x/y" if p.endswith("/*") else "x")) for q in paths)]


def workflow_paths() -> list[str]:
    wf = yaml.safe_load((REPO / ".github/workflows/visual-check.yml").read_text(encoding="utf-8"))
    return wf.get("on", wf.get(True))["pull_request"]["paths"]   # YAML 1.1 では on が真偽値になる


def test_全部を撮る条件は_どれも_workflow_が起動する():
    paths = workflow_paths()
    assert not_triggering(paths) == []
    assert any(gh_glob(q, f"{V.DEFAULT_DIR}/a/b.xlsx") for q in paths)
    assert not_triggering([q for q in paths if q != "tools/line_breaks.py"]) == ["tools/line_breaks.py"]   # ずれた見本では落ちる


def test_見る道具が読み込む道具は_全部を撮る条件にある():
    other = {"office_export": "本物の Office の撮影だけに使う（CI は LibreOffice で撮る）",
             "deliverable_paths": "文書の置き場を読むだけで、見え方は変えない"}
    src = (REPO / "tools/visual_check.py").read_text(encoding="utf-8")
    used = {m for m in re.findall(r"^\s*(?:from|import) (\w+)", src, re.M) if (REPO / f"tools/{m}.py").exists()}
    assert used - set(other) and [m for m in sorted(used - set(other))
                                  if not any(fnmatch.fnmatch(f"tools/{m}.py", pat) for pat in V.FULL_WHEN)] == []
