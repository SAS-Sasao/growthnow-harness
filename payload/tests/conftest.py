import os
import pathlib
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))


def graded(results, release=None):
    """道具の check() が返す [(level, code, [where,] msg)] を、優先度の表（check_levels）の重さにする。
    案件の残す理由・ゲートの記録は読まない。"""
    import check_levels
    return check_levels.grade_results(results, release, pathlib.Path("/no-such-project"))


# 環境に依るテストの目印。飛ばすかどうかは各テストの skipif・skip が決め、理由は pytest の -rs で出る
ENV_MARKERS = {
    "needs_libreoffice": "LibreOffice と日本語のフォントが要る（汎用版の CI では nightly が回す。案件の CI の test では飛ぶ）",
    "needs_chromium": "Playwright の Chromium が要る（汎用版の CI では nightly が回す。案件の CI の test では飛ぶ）",
    "needs_office": "Windows の本物の Office（PowerPoint・Word・Excel）が要る（手元だけ。CI では回らない）",
    "needs_trial": "公開の試しの案件の clone（ホームの growthnow-trial-app）が要る（汎用版の CI では nightly が clone して回す。案件の CI では飛ぶ）",
}


E2E_SKIP_WHY = "画面を通す結合（@e2e・tests/e2e/）は手元だけで回す（案件の CI はアプリの起動とブラウザを用意しない）"


def pytest_collection_modifyitems(config, items):
    """案件の CI（CI_SKIP_E2E がある）では、画面を通す結合を理由つきで飛ばす。手元では飛ばさない。"""
    if not os.environ.get("CI_SKIP_E2E"):
        return
    e2e_dir = pathlib.Path(__file__).resolve().parent / "e2e"
    for item in items:
        if item.get_closest_marker("e2e") or e2e_dir in item.path.parents:
            item.add_marker(pytest.mark.skip(reason=E2E_SKIP_WHY))


def pytest_configure(config):
    for name, why in ENV_MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {why}")
