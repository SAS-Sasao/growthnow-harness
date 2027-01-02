"""画面を通す試験が落ちたとき、開いている画面の写し（PNG）を残す pytest の部品。

毎晩の実行（workflow nightly）が `PYTEST_ADDOPTS="-p e2e_capture"` で読み込む。試験は直さない。
Playwright の同期の呼び方（Browser.new_context・Browser.new_page・BrowserType.launch_persistent_context）で開いた画面を覚え、
試験か用意の段が落ちた所で、閉じていない画面を撮る。置き場は環境変数 E2E_CAPTURE_DIR（無ければ out/nightly/screens）。
撮れなくても、試験の結果は変えない。非同期の呼び方で開いた画面は撮らない。"""
import functools
import os
import pathlib
import re

import pytest

OPENED: list = []          # 開いた入れ物（context）。閉じた物は画面が 0 枚になる
NAME_BYTES = 180           # ファイルの名前の上限（255 バイト）から、段と番号の分を引いた長さ


def _remember(owner, name: str, context_of) -> None:
    original = getattr(owner, name, None)
    if original is None:
        return

    @functools.wraps(original)
    def wrapper(*args, **kwargs):
        made = original(*args, **kwargs)
        OPENED.append(context_of(made))
        return made

    setattr(owner, name, wrapper)


def pytest_configure(config):
    try:
        from playwright.sync_api import Browser, BrowserType
    except ImportError:
        return
    _remember(Browser, "new_context", lambda context: context)
    _remember(Browser, "new_page", lambda page: page.context)
    _remember(BrowserType, "launch_persistent_context", lambda context: context)


def _file_name(nodeid: str) -> str:
    """artifact に入れられる文字だけにする（使えない字と区切りは _ にする）。"""
    return re.sub(r"[^\w.\-\[\]]+", "_", nodeid).encode()[-NAME_BYTES:].decode("utf-8", "ignore")


@pytest.hookimpl(hookwrapper=True)
def pytest_runtest_makereport(item, call):
    outcome = yield
    report = outcome.get_result()
    if not report.failed or report.when not in ("setup", "call"):
        return
    folder = pathlib.Path(os.environ.get("E2E_CAPTURE_DIR") or "out/nightly/screens")
    pages, missed = [], []
    for context in dict.fromkeys(OPENED):
        try:
            pages += [p for p in context.pages if not p.is_closed()]
        except Exception as e:  # noqa: BLE001 撮る側の失敗で、試験の結果を変えない
            missed.append(type(e).__name__)
    for number, page in enumerate(pages, 1):
        try:
            folder.mkdir(parents=True, exist_ok=True)
            page.screenshot(path=str(folder / f"{_file_name(item.nodeid)}_{report.when}_{number}.png"), full_page=True, timeout=10_000)
        except Exception as e:  # noqa: BLE001
            missed.append(type(e).__name__)
    if missed:
        report.sections.append(("画面の写し", f"画面の写しを撮れない {len(missed)} 件（{missed[0]}）"))
