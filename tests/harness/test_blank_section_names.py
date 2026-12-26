"""空の見本の HTML で、同じ文書の中に同じ節の名前が 2 回以上出ないこと。"""
import collections
import pathlib
import re

BLANK = pathlib.Path(__file__).resolve().parents[2] / "docs/templates/blank"
H3 = re.compile(r'<h3[^>]*><span class="no">[^<]*</span>(.*?)</h3>')


def test_空の見本は_同じ文書の中で同じ節の名前をくり返さない():
    pages = sorted(BLANK.rglob("*.html"))
    assert pages
    bad = {}
    for p in pages:
        names = collections.Counter(re.sub(r"<[^>]+>", "", x) for x in H3.findall(p.read_text(encoding="utf-8")))
        if twice := {k: v for k, v in names.items() if v > 1}:
            bad[p.name] = twice
    assert bad == {}
