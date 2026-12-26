"""contract_plugin — tools/contract_tests.py が pytest に -p で足し、テストごとの結果を環境変数 CONTRACT_REPORT のファイルに書く。
junitxml には除外（deselect）や集めた後に外した分が出ないので、集めた時点から追う。
走り方（pytest の中の関数）を書き換えられていないかと、モジュールにあるテストの関数が全部集められたかも見る。"""
import inspect
import json
import os

import pytest
from _pytest import python, reports, runner

E2E_SKIP_WHY = "画面を通す結合（@e2e・tests/e2e/）は案件の PR と main の CI では回さない（tests/e2e/ は毎晩の nightly が回し、ほかの @e2e は手元で回す）"   # tests/conftest.py と同じ文
E2E: set[str] = set()               # e2e の印が付いた nodeid
COLLECTED: dict[str, str] = {}      # nodeid → 結果（"" は走っていない）
BROKEN: list[list[str]] = []        # 収集の失敗・モジュールごとの skip・走り方の書き換え
ITEMS: list = []
MODULES: dict[str, list[str]] = {}  # モジュール → 中にあるテストの関数（scenarios() が作った分も）


def _snap(owner, name):
    f = getattr(owner, name)
    f = getattr(f, "__func__", f)
    return f, f.__code__


# この plugin は -p で先に読まれるので、テスト・conftest・src の import より前の形を覚えられる
ORIGINAL = {(owner, name): _snap(owner, name) for owner, name in (
    (python.Function, "runtest"), (python, "pytest_pyfunc_call"), (runner, "runtestprotocol"), (runner, "call_and_report"),
    (runner, "pytest_runtest_protocol"), (runner, "pytest_runtest_call"), (runner, "pytest_runtest_makereport"),
    (runner.CallInfo, "from_call"), (reports.TestReport, "from_item_and_call"))}


def pytest_itemcollected(item):
    COLLECTED[item.nodeid] = ""
    ITEMS.append(item)
    if item.get_closest_marker("e2e"):
        E2E.add(item.nodeid)


@pytest.hookimpl(hookwrapper=True)
def pytest_make_collect_report(collector):
    outcome = yield
    if isinstance(collector, pytest.Module) and outcome.get_result().passed:
        MODULES[collector.nodeid] = [n for n, o in vars(collector.obj).items()
                                     if n.startswith("test") and inspect.isfunction(o) and getattr(o, "__test__", True)]


def pytest_collectreport(report):
    if report.failed or report.skipped:
        lines = str(report.longrepr).strip().splitlines()
        BROKEN.append([report.nodeid, "収集の失敗" if report.failed else "skip", lines[-1][:200] if lines else ""])


def e2e_in_ci(report) -> bool:
    """案件の CI（CI_SKIP_E2E）は画面を通す結合を tests/conftest.py が飛ばす。手元では飛ばないので、そこで通ることを見る。"""
    return bool(os.environ.get("CI_SKIP_E2E")) and report.nodeid.startswith("tests/steps/") and report.nodeid in E2E \
        and isinstance(report.longrepr, tuple) and report.longrepr[2] == f"Skipped: {E2E_SKIP_WHY}"


def pytest_runtest_logreport(report):
    xfail = hasattr(report, "wasxfail")
    if report.skipped:
        outcome = "xfail" if xfail else "passed" if e2e_in_ci(report) else "skip"
    elif report.failed:
        outcome = "失敗"
    elif report.when == "call":
        outcome = "xpass（xfail の印が付いたまま通った）" if xfail else "passed"
    else:
        return
    if COLLECTED.get(report.nodeid) in ("", None, "passed"):
        COLLECTED[report.nodeid] = outcome


def pytest_sessionfinish(session):
    for module, names in MODULES.items():
        BROKEN.extend([f"{module}::{n}", "除外", "集められていない"] for n in names
                      if not any(i == f"{module}::{n}" or i.startswith(f"{module}::{n}[") for i in COLLECTED))
    BROKEN.extend([name, "走り方の書き換え", "pytest の関数が差し替えられている"] for (owner, name), snap in ORIGINAL.items()
                  if _snap(owner, name) != snap)
    BROKEN.extend([i.nodeid, "走り方の書き換え", "テストの中身が差し替えられている"] for i in ITEMS if "runtest" in vars(i))
    path = os.environ.get("CONTRACT_REPORT")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"tests": COLLECTED, "broken": BROKEN}, f, ensure_ascii=False)
