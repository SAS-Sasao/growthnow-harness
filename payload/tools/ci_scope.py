#!/usr/bin/env python3
"""ci_scope — 案件の CI で、汎用版の道具のテスト（tests/tools）をどこまで回すかを決める。

    CI_SCOPE=auto uv run python tools/ci_scope.py    # pytest に渡す --ignore を 1 行で出す。全部を回すときは空

CI_SCOPE=auto が無ければ常に全部（手元と、汎用版の E2E が案件の workflow の run をそのまま回すとき）。
auto のときに全部を回すのは次のどれか。それ以外は HEAVY の重いファイルだけを外す。
- 汎用版の同期の PR（枝が chore/harness-sync-）か、ラベル full-test・harness-sync
- 手で起動した（workflow_dispatch）
- 道具の側（TOOL_SIDE）のファイルが変わった。または、変わったファイルが分からない
案件のテスト（tests/tools の外）は、ここで絞らない（workflow がいつも全部を回す）。
配る ci.yml は tools/ci_shard.py --plan からこの判定を使う。上のコマンドの形は、ci.yml を自分で書き換えた案件のために残す。
"""
from __future__ import annotations

import json
import os
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
SYNC_PREFIX = "chore/harness-sync-"          # 汎用版の bin/sync_projects.py が切る枝
FULL_LABELS = ("full-test", "harness-sync")
# 道具のテストの結果が変わりうる側。原本・成果物・仕様・実装など、案件の中身はここに入れない
TOOL_SIDE = ("tools/", "tests/tools/", "tests/conftest.py", "templates/", ".claude/", ".github/", ".harness/", "pyproject.toml", "uv.lock",
             "docs/documents.yaml", "docs/lists.yaml")
NOT_TOOL = (".harness/made-files.txt",)   # 作った成果物の記録（tools/made_files.py）。文書を作り直すたびに変わるので、道具の側に数えない
# 重いテストのファイル（汎用版の CI の --durations で時間の大半を占めるもの。2026-12-23 は 1 秒以上の記録の合計 1,251 秒のうち 1,144 秒）。
# ここに無いファイルはいつも回る
HEAVY = (
    "test_render.py", "test_spec_check.py", "test_roundtrip.py", "test_design_books.py", "test_cloud_figure.py",
    "test_render_forms.py", "test_func_design.py", "test_diagrams.py", "test_subsystems.py", "test_data_std.py",
    "test_doc_import.py", "test_design_trace.py", "test_estimate.py", "test_relayout.py", "test_wbs_sheet.py",
    "test_render_slides.py", "test_migrate.py", "test_visual_check.py", "test_render_human.py", "test_mig_design.py",
    "test_render_jobs.py", "test_cloud_routes.py",
)


def full_reason(changed: list[str] | None, head: str, labels: list[str], event: str) -> str | None:
    """全部を回す理由。重いテストを外してよいときは None。"""
    if event == "workflow_dispatch":
        return "手で起動したので全部を回す"
    if head.startswith(SYNC_PREFIX):
        return "汎用版の同期の枝なので全部を回す"
    hit = [label for label in labels if label in FULL_LABELS]
    if hit:
        return f"ラベル {hit[0]} があるので全部を回す"
    if not changed:
        return "変わったファイルが分からないので全部を回す"
    tool = [c for c in changed if c.startswith(TOOL_SIDE) and c not in NOT_TOOL]
    if tool:
        return f"道具の側のファイルが変わったので全部を回す（{tool[0]} ほか {len(tool) - 1} 件）"
    return None


def pytest_args(root: pathlib.Path, changed: list[str] | None, head: str, labels: list[str], event: str) -> list[str]:
    if full_reason(changed, head, labels, event):
        return []
    return [f"--ignore=tests/tools/{name}" for name in HEAVY if (root / "tests/tools" / name).is_file()]


def changed_files(root: pathlib.Path, event: str, payload: dict) -> list[str] | None:
    """PR は base の先端（HEAD はマージのコミットなので HEAD^1）との差、push は前の先端との差。分からなければ None。"""
    base = "HEAD^1" if event == "pull_request" else str(payload.get("before") or "")
    if not base or set(base) == {"0"}:
        return None
    r = subprocess.run(["git", "-C", str(root), "diff", "--name-only", "--no-renames", "-z", base, "HEAD"],
                       capture_output=True, text=True, encoding="utf-8", check=False)
    return [x for x in r.stdout.split("\0") if x] if r.returncode == 0 else None


def decide(root: pathlib.Path) -> tuple[str | None, list[str]]:
    """今の実行で全部を回す理由（絞ってよければ None）と、pytest に渡す --ignore。"""
    if os.environ.get("CI_SCOPE") != "auto":
        return "CI_SCOPE=auto でないので全部を回す", []
    event = os.environ.get("GITHUB_EVENT_NAME", "")
    try:
        payload = json.loads(pathlib.Path(os.environ["GITHUB_EVENT_PATH"]).read_text(encoding="utf-8"))
    except (KeyError, OSError, ValueError):
        payload = {}
    labels = [str(x.get("name")) for x in (payload.get("pull_request") or {}).get("labels") or []]
    head = os.environ.get("GITHUB_HEAD_REF", "")
    changed = changed_files(root, event, payload)
    return full_reason(changed, head, labels, event), pytest_args(root, changed, head, labels, event)


def main() -> int:
    why, args = decide(ROOT)
    print(f"ci_scope: {why or f'ふだんの範囲（重いテストの {len(args)} ファイルを外す）'}", file=sys.stderr)
    print(" ".join(args))
    return 0


if __name__ == "__main__":
    sys.exit(main())
