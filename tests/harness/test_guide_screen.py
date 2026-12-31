"""入口の頁を実際に描き、開いた 1 画面目に「読む頁を選ぶ図」があることを、画面の中の位置で見る。

文の数だけを見ると、1 文を長くして図を押し出しても緑のままになる。Chromium が無い所では飛ぶ（PR では html の job が回す）。
"""
from __future__ import annotations

import pathlib

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
INDEX = pathlib.Path(__file__).resolve().parents[2] / "docs/index.html"
USERS = {"guide-start", "runbook", "guide-pj", "guide-req", "guide-design", "guide-build", "guide-infra", "guide-migration",
         "guide-lead", "guide-ops", "guide-cloud", "deliverable-specs", "templates", "rules"}


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch()
        except sync_api.Error as e:
            pytest.skip(f"Chromium を起動できない: {str(e).splitlines()[0]}")
        yield b
        b.close()


def shown(browser, width: int, height: int) -> set[str]:
    """1 画面目に、箱の全体が見える頁。"""
    page = browser.new_page(viewport={"width": width, "height": height})
    page.goto(INDEX.as_uri())
    got = page.eval_on_selector_all(".maps svg a", """(els, h) => els.filter(a => {
        const r = a.querySelector('rect').getBoundingClientRect(); return r.width > 0 && r.top >= 0 && r.bottom <= h })
        .map(a => a.getAttribute('href').replace(/^[.][/]|[.]html$/g, ''))""", height)
    page.close()
    return set(got)


def test_ノートパソコンの_1_画面目に_使う人の頁の箱が全部見える(browser):
    assert USERS <= shown(browser, 1366, 625)


def test_スマホの_1_画面目に_初めて読む頁の箱が見える(browser):
    assert {"guide-start", "runbook"} <= shown(browser, 390, 844)
