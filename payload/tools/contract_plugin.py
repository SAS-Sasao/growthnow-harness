"""contract_plugin — tools/contract_tests.py が pytest に -p で足し、テストごとの結果を環境変数 CONTRACT_REPORT のファイルに書く。
junitxml には除外（deselect）や集めた後に外した分が出ないので、集めた時点から追う。"""
import json
import os

COLLECTED: dict[str, str] = {}      # nodeid → 結果（"" は走っていない）
BROKEN: list[list[str]] = []        # 収集の失敗・モジュールごとの skip


def pytest_itemcollected(item):
    COLLECTED[item.nodeid] = ""


def pytest_collectreport(report):
    if report.failed or report.skipped:
        lines = str(report.longrepr).strip().splitlines()
        BROKEN.append([report.nodeid, "収集の失敗" if report.failed else "skip", lines[-1][:200] if lines else ""])


def pytest_runtest_logreport(report):
    xfail = hasattr(report, "wasxfail")
    if report.skipped:
        outcome = "xfail" if xfail else "skip"
    elif report.failed:
        outcome = "失敗"
    elif report.when == "call":
        outcome = "xpass（xfail の印が付いたまま通った）" if xfail else "passed"
    else:
        return
    if COLLECTED.get(report.nodeid) in ("", None, "passed"):
        COLLECTED[report.nodeid] = outcome


def pytest_sessionfinish(session):
    path = os.environ.get("CONTRACT_REPORT")
    if path:
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"tests": COLLECTED, "broken": BROKEN}, f, ensure_ascii=False)
