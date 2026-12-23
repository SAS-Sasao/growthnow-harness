"""公開の雛形集（docs/templates/blank/）に社内の語が無い。語の原本は payload/templates/standards/customer-words.yaml。"""
import pathlib
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))

import customer_words  # noqa: E402


def test_雛形集に社内の語が無い():
    blank = ROOT / "docs/templates/blank"
    assert any(blank.rglob("*.xlsx"))
    assert customer_words.scan(blank) == {}
