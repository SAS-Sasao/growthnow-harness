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
    "needs_chromium": "Playwright の Chromium が要る（汎用版の CI では PR の html の job と nightly が回す。案件の CI の test では飛ぶ）",
    "needs_office": "Windows の本物の Office（PowerPoint・Word・Excel）が要る（手元だけ。CI では回らない）",
    "needs_trial": "公開の試しの案件の clone（ホームの growthnow-trial-app）が要る（汎用版の CI では nightly が clone して回す。案件の CI では飛ぶ）",
}


E2E_SKIP_WHY = "画面を通す結合（@e2e・tests/e2e/）は手元だけで回す（案件の CI はアプリの起動とブラウザを用意しない）"


EXTERNAL_SKIP_WHY = ("外部結合（@外部結合・tests/external/）は相手が要る。相手とつなぐ日に EXTERNAL_IF_MODE=partner を付けて回す"
                     "（外部結合テスト仕様書の相手と環境の章）。相手の模擬（tools/partner_mock.py）で回すときは EXTERNAL_IF_MODE=mock")


def pytest_collection_modifyitems(config, items):
    """外部結合（tests/external/）は、相手があるとき（本物 EXTERNAL_IF_MODE=partner・模擬 mock）だけ回し、ほかは理由つきで飛ばす。
    案件の CI（CI_SKIP_E2E がある）では、画面を通す結合も理由つきで飛ばす。手元では飛ばさない。"""
    ext_dir = pathlib.Path(__file__).resolve().parent / "external"
    if os.environ.get("EXTERNAL_IF_MODE") not in ("partner", "mock"):
        for item in items:
            if ext_dir in item.path.parents:
                item.add_marker(pytest.mark.skip(reason=EXTERNAL_SKIP_WHY))
    if not os.environ.get("CI_SKIP_E2E"):
        return
    e2e_dir = pathlib.Path(__file__).resolve().parent / "e2e"
    for item in items:
        if item.get_closest_marker("e2e") or e2e_dir in item.path.parents:
            item.add_marker(pytest.mark.skip(reason=E2E_SKIP_WHY))


@pytest.fixture(autouse=True)
def _lint_every_figure(monkeypatch):
    """テストで描いた図は全部、図の部品の検査（tools/figure_lint.py）に通す。箱の半端な重なりと、箱の中を通る矢印で落ちる。"""
    try:
        import diagrams
        import figure_lint
    except ImportError:   # 図の道具が要らないテスト
        yield
        return
    render = diagrams.render_figure

    def checked(kind, data, *a, **k):
        html = render(kind, data, *a, **k)
        assert figure_lint.lint_svg(html) == [], f"図（{kind}）の部品の決まり"
        return html

    monkeypatch.setattr(diagrams, "render_figure", checked)
    yield


def pytest_configure(config):
    for name, why in ENV_MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {why}")
