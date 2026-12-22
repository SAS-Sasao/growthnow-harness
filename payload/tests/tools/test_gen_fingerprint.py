"""PowerPoint の指紋は、生成器のうちスライドに届く定義だけを入れる（backlog 151）。"""
from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import gen_fingerprint as fp

PAYLOAD = Path(__file__).resolve().parents[2]


def _tools(tmp_path: Path, **files: str) -> Path:
    d = tmp_path / "tools"
    d.mkdir()
    for name, text in files.items():
        (d / f"{name}.py").write_text(text, encoding="utf-8")
    return d


def test_参照をたどって届く定義だけを入れる(tmp_path):
    d = _tools(
        tmp_path,
        entry="import style as S\nfrom parts import seen\n\ndef build():\n    import lazy\n    return S.color(), seen(), lazy.f()\n",
        style="import copy\nBASE = 'x'\nTABLE = {}\nTABLE['a'] = 1\n\ndef color():\n    return _mix()\n\n"
              "def _mix():\n    return BASE\n\ndef excel():\n    return copy.copy(1)\n",
        parts="def seen():\n    return 1\n\ndef unseen():\n    return 2\n",
        lazy="def f():\n    return 3\n\ndef g():\n    return 4\n",
    )
    used = fp.reachable(d, "entry")
    assert used["entry"] == (d / "entry.py").read_text(encoding="utf-8")
    assert "def color" in used["style"] and "def _mix" in used["style"] and "BASE = 'x'" in used["style"]
    assert "TABLE['a'] = 1" in used["style"]   # 定義でない文は常に入れる
    assert "def excel" not in used["style"] and "import copy" not in used["style"]
    assert "def unseen" not in used["parts"] and "def g" not in used["lazy"] and "def f" in used["lazy"]


@pytest.mark.parametrize("use", ["getattr(S, 'a' + 'b')()", "S.no_such_name()"])
def test_たどれない使い方はモジュールを丸ごと入れる(tmp_path, use):
    d = _tools(tmp_path, entry=f"import style as S\n\ndef build():\n    return {use}\n", style="def ab():\n    return 1\n\ndef cd():\n    return 2\n")
    assert fp.reachable(d, "entry")["style"] == (d / "style.py").read_text(encoding="utf-8")


def _digest(root: Path) -> str:
    code = "import render_slides as rs; print(rs.generator_digest(rs.SLIDES_DIR / 'p01.yaml'))"
    r = subprocess.run([sys.executable, "-B", "-c", code], cwd=root / "tools", capture_output=True, text=True, check=True)
    return r.stdout.strip()


def _edit(root: Path, name: str, old: str, new: str) -> None:
    p = root / "tools" / name
    text = p.read_text(encoding="utf-8")
    assert text.count(old) == 1, f"{name} の目印が 1 つでない: {old}"
    p.write_text(text.replace(old, new), encoding="utf-8")


def test_Excel_などだけの直しでは古くならず_スライドに効く直しでは古くなる(tmp_path):
    pytest.importorskip("pptx")
    for d in ("tools", "templates"):
        shutil.copytree(PAYLOAD / d, tmp_path / d, ignore=shutil.ignore_patterns("__pycache__"))
    before = _digest(tmp_path)
    # Excel・Word・HTML 向けの直し（0.4.5 の罫線のコピーの書き方の類）
    _edit(tmp_path, "doc_style.py", "                border.top = None\n", "                border.top = None  # 直した\n                _ = border\n")
    _edit(tmp_path, "doc_style.py", "def word_page(doc) -> None:\n", "def word_page(doc) -> None:\n    _ = 1\n")
    _edit(tmp_path, "doc_style.py", "def css_vars() -> tuple[str, str]:\n", "def css_vars() -> tuple[str, str]:\n    _ = 1\n")
    _edit(tmp_path, "doc_style.py", "import functools\n", "import functools\nimport itertools\n")
    _edit(tmp_path, "pj_manage.py", "def section_html(", "def _unused_html():\n    return 1\n\n\ndef section_html(")
    assert _digest(tmp_path) == before
    # スライドに効く直し: 体裁の読み取り・運営の文。どれも指紋が変わる
    seen = {before}
    _edit(tmp_path, "doc_style.py", 'return v.lstrip("#").upper()', 'return v.lstrip("#").lower()')
    seen.add(_digest(tmp_path))
    _edit(tmp_path, "pj_manage.py", "def section_parts(", "def section_parts(*a, **k):\n    return []\n\n\ndef _old_section_parts(")
    seen.add(_digest(tmp_path))
    assert len(seen) == 3
