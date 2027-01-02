import os
import pathlib
import subprocess
import sys

import pytest

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[1] / "tools"))
os.environ["RENDER_JOBS"] = "1"   # 試験はもう並べて回す。その中の成果物の作り直しは 1 本（tools/book_pool.py）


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

# 新しい項目・文書・番号を足したときの、一覧への載せ忘れを見る速いテストの目印。汎用版の push の前の検査が、これだけを回す（全部で 30 秒以内）
LISTING_WHY = "一覧への載せ忘れ（見出しの表・置き場所の表・ID の形・要点の欄・方法の ID）を見る速いテスト。汎用版の push の前の検査が回す"


E2E_SKIP_WHY = "画面を通す結合（@e2e・tests/e2e/）は変更のたびには回さない（tests/e2e/ は毎晩の nightly がまとめて回し、ほかの @e2e は手元で回す）"


EXTERNAL_SKIP_WHY = ("外部結合（@外部結合・tests/external/）は相手が要る。相手とつなぐ日に EXTERNAL_IF_MODE=partner を付けて回す"
                     "（外部結合テスト仕様書の相手と環境の章）。相手の模擬（tools/partner_mock.py）で回すときは EXTERNAL_IF_MODE=mock")


def _worktree(root) -> tuple[list[str], list[str]]:
    """(コミットしていない直しのあるファイル, 直しに数えなかった未追加のファイル)。見分けは tools/evidence_capture.py（成績書と同じ）。"""
    try:
        import evidence_capture
    except ImportError:   # 道具の無い置き場。関わらないファイルを分けられないので、Git が言う直しを全部数える
        left = subprocess.run(["git", "-C", str(root), "status", "--porcelain", "--", ".", ":(exclude)out", ":(exclude)docs/00-project"], capture_output=True, text=True)
        return [line[3:] for line in left.stdout.splitlines()], []
    return evidence_capture.worktree(root)


def _xml_commit(config):
    """結果の XML（--junitxml）に、回した時の commit を書く。単体テスト成績書（tools/evidence_book.py）が、回の頭と同じ版の結果かをこれで見る。"""
    from _pytest.junitxml import xml_key
    xml = config.stash.get(xml_key, None)
    if xml is None:
        return
    try:
        head = subprocess.run(["git", "-C", str(config.rootpath), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    except OSError:   # git の無い所。版が分からない結果は、成績書で OK にしない
        return
    if head:
        xml.add_global_property("commit", head)
        left, aside = _worktree(config.rootpath)
        for name in aside:   # 数えないが、読むテストがあるかもしれないので名前を残す
            xml.add_global_property("aside_file", name)
        if left:   # コミットしていない直しで通した結果。成績書は、どの版の結果か決まらないとして合格に数えない（テストは止めない）
            xml.add_global_property("dirty", "1")
            for name in left:
                xml.add_global_property("dirty_file", name)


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


def pytest_terminal_summary(terminalreporter):
    """外部結合を相手とつながずに飛ばした本数と、相手の模擬で回した本数を、終わりの要約と CI の要約（GITHUB_STEP_SUMMARY）に出す。
    飛ばしは合格でない（相手とつなぐ日に回すまで、外部結合は済みでない）。"""
    stats = terminalreporter.stats
    n = sum(1 for r in stats.get("skipped", []) if isinstance(r.longrepr, tuple) and EXTERNAL_SKIP_WHY in str(r.longrepr[-1]))
    if os.environ.get("EXTERNAL_IF_MODE") == "mock":   # 模擬で通った「passed」を、本物で済んだと読ませない
        ok, ng = ({r.nodeid for k in keys for r in stats.get(k, []) if "tests/external/" in "/" + r.nodeid} for keys in (("passed",), ("failed", "error")))
        n = len(ok | ng)
        line = (f"外部結合 模擬の相手で回した {n} 本（合格 {len(ok - ng)} 本・不合格 {len(ng)} 本）。本物の相手では未実施のまま"
                "（記録は ran に with: 模擬 で残す。本物の相手とは EXTERNAL_IF_MODE=partner で回す）")
    else:
        line = f"外部結合 未実施 {n} 本（相手の検証環境とつないでいない。飛ばしは合格に数えない。EXTERNAL_IF_MODE=partner で回す）"
    if not n:
        return
    terminalreporter.write_sep("-", "外部結合")
    terminalreporter.write_line(line)
    summary = os.environ.get("GITHUB_STEP_SUMMARY")
    if summary:
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"- {line}\n")


@pytest.fixture(scope="session")
def _stack_apps():
    """作り方の定義の部品を起こす口（tools/stacks/outside.py）。outside を頼んだ試験があるときだけ読み込む。"""
    from stacks.outside import Apps
    apps = Apps(pathlib.Path(__file__).resolve().parents[1])
    yield apps
    apps.finish()


@pytest.fixture
def outside(request, _stack_apps):
    """起こしたアプリを外から叩く口（outside.http・outside.run・outside.url）。1 本ごとに DB を初期の状態に戻す。
    使った試験には印を付ける（赤の確かめが、未実装の印の無い落ち方を、打ち間違いの疑いと読めるように）。"""
    request.node.user_properties.append(("outside", "1"))
    here, top = request.node.path, pathlib.Path(__file__).resolve().parent
    before = request.session.testsfailed                 # 手順の結果は、後始末より先に数えられる
    with _stack_apps.scenario([here, *(d / "conftest.py" for d in here.parents if top in d.parents)], lambda: request.session.testsfailed > before):
        yield _stack_apps


@pytest.fixture(autouse=True)
def _own_revision_rows():
    """改版履歴と作成者の行（render_forms の 1 つの値）を、試験ごとに空から始める。残ると、同じ処理で後に回る別の本の目次が変わる。"""
    def clear():
        m = sys.modules.get("render_forms")
        if m:
            m.REVISIONS, m.BYLINE = None, []
    clear()
    yield
    clear()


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


@pytest.hookimpl(trylast=True)   # 結果の XML の用意（junitxml）の後に書く
def pytest_configure(config):
    _xml_commit(config)
    for name, why in ENV_MARKERS.items():
        config.addinivalue_line("markers", f"{name}: {why}")
    config.addinivalue_line("markers", f"listing: {LISTING_WHY}")
