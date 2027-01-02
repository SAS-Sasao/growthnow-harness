"""強みを伝える頁（docs/showcase.html）が、開いている間ずっと動き、止めたい人は止められることを、画面を開いて見る。

Chromium が無い所では飛ぶ。描く力の無い機械（CI の箱）でも、軽い段で動き続けることを見る。
"""
from __future__ import annotations

import pathlib

import pytest

sync_api = pytest.importorskip("playwright.sync_api")
PAGE = pathlib.Path(__file__).resolve().parents[2] / "docs/showcase.html"


@pytest.fixture(scope="module")
def browser():
    with sync_api.sync_playwright() as p:
        try:
            b = p.chromium.launch(args=["--enable-unsafe-swiftshader"])
        except sync_api.Error as e:
            pytest.skip(f"Chromium を起動できない: {str(e).splitlines()[0]}")
        yield b
        b.close()


def test_開いている間ずっと動き_ボタンと設定で止まる(browser):
    frames = "SHOWCASE.state.frames"

    def opened(query: str = "", **how):
        tab = browser.new_context(viewport={"width": 700, "height": 500}, **how).new_page()
        tab.goto(PAGE.as_uri() + query)
        tab.wait_for_function(f"{frames} > 0")
        return tab

    def moves(tab) -> bool:
        a = tab.evaluate(frames)
        tab.wait_for_timeout(1500)
        return tab.evaluate(frames) > a + 2

    tab = opened()
    tab.wait_for_timeout(4000)
    assert moves(tab) and not tab.evaluate("document.documentElement.classList.contains('nogl')")
    tab.click("#stop")
    tab.wait_for_timeout(300)
    assert not moves(tab)
    tab.click("#stop")
    assert moves(tab)
    for query, how, want in (("?motion=off", {}, False), ("", {"reduced_motion": "reduce"}, False), ("?motion=on", {"reduced_motion": "reduce"}, True)):
        assert moves(opened(query, **how)) is want, (query, how)


def test_印刷では_白い紙に読める濃さの字だけが出て_止めるボタンは出ない(browser):
    tab = browser.new_page(viewport={"width": 794, "height": 1123})
    tab.goto(PAGE.as_uri())
    tab.emulate_media(media="print")
    pale = tab.evaluate("""() => [...document.querySelectorAll('h1,h2,h3,p,li,button,a,i,b')].filter(e => e.getClientRects().length && e.innerText.trim()).filter(e => {
        const on = v => v <= .03928 ? v / 12.92 : ((v + .055) / 1.055) ** 2.4, rgb = s => s.match(/[\\d.]+/g).map(Number);
        const light = c => .2126 * on(c[0] / 255) + .7152 * on(c[1] / 255) + .0722 * on(c[2] / 255);
        let b = e, back = [255, 255, 255]; while (b && b !== document.body) { const c = rgb(getComputedStyle(b).backgroundColor); if (c[3] !== 0) { back = c; break; } b = b.parentElement; }
        const [x, y] = [light(rgb(getComputedStyle(e).color)), light(back)].sort((p, q) => q - p); return (x + .05) / (y + .05) < 4.5;
    }).map(e => e.innerText.slice(0, 20))""")
    assert pale == []
    assert not tab.is_visible("#stop")
    tab.close()
