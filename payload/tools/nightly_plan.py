#!/usr/bin/env python3
"""nightly_plan — 毎晩の CI（.github/workflows/nightly.yml）で、道具の試験の全件を回すか飛ばすかを決める。

    GH_TOKEN=... python3 tools/nightly_plan.py --workflow nightly.yml --shards 6    # workflow の中で呼ぶ

飛ばすのは、main が前に全件へ合格した晩から変わっていないときだけ。非公開の案件は実行環境の時間が課金になるので、
同じ版の同じ試験を毎晩は回さない。次のときは回す。

- 人が起動した（手で起動・実行の回し直し）
- 前の晩が成功でない（失敗・打ち切り・実行中）、または記録が無い
- 版（コミット）が、全件へ合格した実行と違う
- 全件の合格が 1 週間より前（版が同じでも、実行環境や日付で結果が変わる分を週に 1 回は見る）
- GitHub の API が読めない・返しの形が違う

出力は GITHUB_OUTPUT の tools=run か tools=skip。理由は GITHUB_STEP_SUMMARY と標準出力に出す。
読む権限は actions: read。原本の検査と画面を通す試験は、日付で結果が変わりうるので、この判定を使わない。
"""
from __future__ import annotations

import argparse
import datetime
import os
import pathlib
import sys
import urllib.parse

import gh_rest

ROOT = pathlib.Path(__file__).resolve().parents[1]
TOOL_JOB = "nightly (道具 "                       # nightly.yml の道具の試験の job の名前の始め
# 全件の合格をたよる長さ。毎晩の起動は数時間ずれるので、半日手前で切って、版が変わらない間は週に 1 回になるようにする
MAX_AGE = datetime.timedelta(days=6, hours=12)
JST = datetime.timezone(datetime.timedelta(hours=9))


def when(run: dict) -> datetime.datetime:
    return datetime.datetime.fromisoformat(run["created_at"])


def previous_runs(get, repo: str, workflow: str, branch: str, number: int) -> list[dict]:
    """この実行より前に始まった実行（新しい順）。"""
    got = get(f"repos/{repo}/actions/workflows/{workflow}/runs?branch={urllib.parse.quote(branch, safe='')}&per_page=30")
    return sorted((r for r in got["workflow_runs"] if r["run_number"] < number), key=lambda r: -r["run_number"])


def judge(get, env: dict, workflow: str, shards: int, now: datetime.datetime) -> tuple[str, str]:
    """記録をさかのぼる。飛ばした晩（組が skipped か、一覧に無い）はその前を見る。成功でない晩と別の版に当たれば回す。"""
    repo, sha = env["GITHUB_REPOSITORY"], env["GITHUB_SHA"]
    for run in previous_runs(get, repo, workflow, env["GITHUB_REF_NAME"], int(env["GITHUB_RUN_NUMBER"])):
        day = f"{when(run).astimezone(JST):%Y-%m-%d}"
        if run["status"] != "completed" or run["conclusion"] != "success":
            return "run", f"{day} の実行が合格していない（{run['conclusion'] or run['status']}） {run['html_url']}"
        if run["head_sha"] != sha:
            return "run", f"版が変わった（{day} の実行は {run['head_sha'][:7]}、今は {sha[:7]}）"
        if now - when(run) >= MAX_AGE:
            break
        jobs = get(f"repos/{repo}/actions/runs/{run['id']}/jobs?per_page=100")["jobs"]
        results = [j["conclusion"] for j in jobs if j["name"].startswith(TOOL_JOB)]
        if all(r == "skipped" for r in results):   # この晩も飛ばした。その前の全件を見る
            continue
        if len(results) != shards or any(r != "success" for r in results):
            return "run", f"{day} の実行は道具の試験の {shards} 組がそろって合格していない {run['html_url']}"
        return "skip", f"前に合格した版と同じなので飛ばした（版 {sha[:7]}。全件に合格したのは {day} の実行 {run['html_url']}）"
    return "run", f"この 1 週間に、全件へ合格した記録が無い（版 {sha[:7]}）"


def decide(env: dict, workflow: str, shards: int, run=gh_rest.sh, now: datetime.datetime | None = None) -> tuple[str, str]:
    """（run か skip, 理由）。分からないときは run。"""
    if env.get("GITHUB_EVENT_NAME") != "schedule":
        return "run", "人が手で起動したので必ず回す"
    if env.get("GITHUB_RUN_ATTEMPT", "1") != "1":
        return "run", "実行の回し直し（人の操作）なので必ず回す"

    def get(path: str):
        return gh_rest.api(ROOT, run, path)

    try:
        return judge(get, env, workflow, shards, now or datetime.datetime.now(datetime.timezone.utc))
    except (gh_rest.GhError, KeyError, TypeError, ValueError, AttributeError) as e:
        return "run", f"GitHub の記録が読めないので回す（{type(e).__name__}: {e}）"


def append(path: str | None, line: str) -> None:
    if path:
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")


def main(argv: list[str], run=gh_rest.sh, now: datetime.datetime | None = None) -> int:
    ap = argparse.ArgumentParser(description="毎晩の道具の試験の全件を回すかを決める")
    ap.add_argument("--workflow", required=True, help="前の実行を引く workflow のファイル名")
    ap.add_argument("--shards", type=int, required=True, help="道具の試験の組の数")
    a = ap.parse_args(argv)
    action, why = decide(dict(os.environ), a.workflow, a.shards, run=run, now=now)
    text = f"道具の試験の全件: {why if action == 'skip' else '回す。' + why}"
    print(text)
    if "読めない" in why:
        print(f"::warning title=nightly::{why}")
    append(os.environ.get("GITHUB_STEP_SUMMARY"), text)
    append(os.environ.get("GITHUB_OUTPUT"), f"tools={action}")
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
