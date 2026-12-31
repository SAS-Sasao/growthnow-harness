"""画面を通す試験が落ちたとき、開いている画面の写しを残す部品（tools/e2e_capture.py。毎晩の実行が -p e2e_capture で読み込む）。"""
import os
import pathlib
import subprocess
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
TOOLS = ROOT / "tools"

FAKE = """
class Page:
    def __init__(self, context):
        self.context, self.closed = context, False

    def is_closed(self):
        return self.closed

    def close(self):
        self.closed = True
        self.context.pages.remove(self)

    def screenshot(self, path, **kw):
        if self.context.broken:
            raise RuntimeError("撮れない")
        open(path, "wb").write(repr(kw.get("timeout")).encode())      # 渡された時間の上限を写しに残す


ALL = []


class Context:
    def __init__(self, broken=False):
        self.pages, self.broken = [], broken
        ALL.append(self)

    def new_page(self):
        self.pages.append(Page(self))
        return self.pages[-1]


class Browser:
    def new_context(self, **kw):
        return Context(**kw)

    def new_page(self):
        return Context().new_page()


class BrowserType:
    def launch_persistent_context(self, path):
        return Context()
"""

CASES = """
import pytest
from playwright import sync_api
from playwright.sync_api import Browser, BrowserType

@pytest.fixture(autouse=True)
def 片付け():
    # 前の試験の画面を残さない（残っている画面は、部品がそのまま撮る）
    yield
    for context in sync_api.ALL:
        for p in list(context.pages):
            p.close()

@pytest.fixture
def page():
    p = Browser().new_context().new_page()
    yield p
    if not p.is_closed():
        p.close()

def test_落ちる(page):
    Browser().new_page()
    assert False

def test_通る(page):
    pass

def test_続きの画面(page):
    page.context.new_page()
    BrowserType().launch_persistent_context("x").new_page()
    assert False

def test_閉じた画面(page):
    Browser().new_page().close()
    assert False

def test_撮れない():
    Browser().new_context(broken=True).new_page()
    assert False, "もとの理由"

@pytest.fixture
def 用意で落ちる():
    Browser().new_page()
    raise RuntimeError("用意")

def test_用意(用意で落ちる):
    pass
"""


def run(tmp_path: pathlib.Path, cases: str, *args: str, fake: str | None = FAKE):
    paths = [str(TOOLS)]
    if fake is not None:
        package = tmp_path / "fake" / "playwright"
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("", encoding="utf-8")
        if fake:
            (package / "sync_api.py").write_text(fake, encoding="utf-8")
        paths.insert(0, str(tmp_path / "fake"))
    (tmp_path / "test_case.py").write_text(cases, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    env = {**os.environ, "PYTHONPATH": os.pathsep.join(paths), "E2E_CAPTURE_DIR": str(tmp_path / "shots"),
           "PYTEST_ADDOPTS": "-p e2e_capture"}
    got = subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", *args, "test_case.py"],
                         cwd=tmp_path, env=env, capture_output=True, text=True, timeout=120)
    shots = sorted(p.name for p in (tmp_path / "shots").glob("*.png")) if (tmp_path / "shots").is_dir() else []
    return got, shots


def of(shots, name):
    return [s for s in shots if name in s]


def test_落ちた試験の開いている画面を_全部撮る(tmp_path):
    got, shots = run(tmp_path, CASES)
    assert got.returncode == 1 and "4 failed" in got.stdout, got.stdout + got.stderr
    assert "1 passed" in got.stdout and "1 error" in got.stdout          # 結果は変えない
    assert len(of(shots, "test_落ちる")) == 2                            # fixture の画面と、試験の中で開いた画面
    assert len(of(shots, "test_続きの画面")) == 3
    assert len(of(shots, "test_用意")) == 1 and "setup" in of(shots, "test_用意")[0]
    assert len(of(shots, "test_閉じた画面")) == 1                        # 閉じた画面は撮らない
    assert not of(shots, "test_通る") and not of(shots, "test_撮れない")


def test_撮れなくても_試験の結果と落ちた理由は変えない(tmp_path):
    got, _ = run(tmp_path, CASES, "-k", "撮れない")
    assert got.returncode == 1 and "もとの理由" in got.stdout and "画面の写しを撮れない" in got.stdout
    assert "INTERNALERROR" not in got.stdout + got.stderr


def test_写しを撮る時間に_上限を付ける(tmp_path):
    """固まった画面を待ち続けて、job の時間切れで写しも記録も残らない形にしない。"""
    _, shots = run(tmp_path, CASES, "-k", "test_落ちる")
    assert shots and all((tmp_path / "shots" / s).read_text() == "10000" for s in shots), shots


def test_画面の一覧が読めない入れ物があっても_試験の実行は壊れない(tmp_path):
    cases = """
from playwright import sync_api
from playwright.sync_api import Browser

class Dead(sync_api.Context):
    @property
    def pages(self):
        raise RuntimeError("閉じた入れ物")

def test_一覧で落ちる():
    broken = Browser().new_context()
    del broken.pages
    broken.__class__ = Dead
    Browser().new_page()
    assert False, "もとの理由"
"""
    got, shots = run(tmp_path, cases)
    assert got.returncode == 1 and "もとの理由" in got.stdout and "画面の写しを撮れない" in got.stdout, got.stdout + got.stderr
    assert "INTERNALERROR" not in got.stdout + got.stderr and len(shots) == 1


def test_長い試験の名前でも_ファイルの名前にできる(tmp_path):
    cases = CASES + "\n\n@pytest.mark.parametrize('v', ['あ/:*?\"<>|' * 40])\ndef test_長い(page, v):\n    assert False\n"
    got, shots = run(tmp_path, cases, "-k", "長い")
    assert got.returncode == 1 and len(shots) == 1, got.stdout
    assert len(shots[0].encode()) <= 255 and not set('":<>|*?/\\') & set(shots[0])


@pytest.mark.parametrize("fake", [""], ids=["playwright_が使えない"])
def test_playwright_が使えない案件では何もしない(tmp_path, fake):
    got, shots = run(tmp_path, "def test_a():\n    assert False\n", fake=fake)
    assert got.returncode == 1 and shots == [] and "INTERNALERROR" not in got.stdout + got.stderr


def _chromium() -> bool:
    try:
        from playwright.sync_api import sync_playwright
        with sync_playwright() as p:
            p.chromium.launch().close()
        return True
    except Exception:
        return False


@pytest.mark.needs_chromium
@pytest.mark.skipif(not _chromium(), reason="Playwright の Chromium が無い")
def test_本物のブラウザで_落ちた画面が_PNG_で残る(tmp_path):
    cases = """
import pytest
from playwright.sync_api import sync_playwright

@pytest.fixture(scope="session")
def browser():
    with sync_playwright() as p:
        b = p.chromium.launch()
        yield b
        b.close()

def test_落ちる(browser):
    context = browser.new_context()
    context.new_page().set_content("<h1>画面</h1>")
    browser.new_page().set_content("<p>2 枚目</p>")
    assert False
"""
    got, shots = run(tmp_path, cases, fake=None)
    assert got.returncode == 1 and len(shots) == 2, got.stdout + got.stderr
    assert all((tmp_path / "shots" / s).read_bytes().startswith(b"\x89PNG") for s in shots)
