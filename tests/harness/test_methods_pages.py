"""方法の台帳の頁（docs/methods.md・docs/sources.md）が、台帳（payload/templates/standards/methods.yaml）から作ったものと同じか。

文書だけの変更の PR では payload のテストが回らないので、頁を手で直したら根のテストで止める。
"""
from __future__ import annotations

import importlib.util
import pathlib
import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
REMAKE = "`cd payload && uv run python tools/methods.py sync` で作り直してコミットする（頁は手で直さない）"


def tool():
    spec = importlib.util.spec_from_file_location("methods_tool", ROOT / "payload/tools/methods.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.mark.listing
def test_方法の台帳と出典の一覧の頁は台帳から作ったものと同じ():
    m = tool()
    for path, text in m.pages(m.Ctx(ROOT / "payload")).items():
        assert path.read_text(encoding="utf-8") == text, f"{path.relative_to(ROOT)} が台帳と違う。{REMAKE}"


def test_頁は利用者向けの手元で引く表に載っている():
    import build_docs
    names = [n for n, _, _ in build_docs.LOOKUP]
    assert "methods" in names and "sources" in names
