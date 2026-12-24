#!/usr/bin/env python3
"""ci_result — 案件の CI（.github/workflows/ci.yml）の結果をまとめ、必須の検査 test の合否を決める。

    NEEDS='${{ toJSON(needs) }}' LIMITS='{"tools": 30}' python3 tools/ci_result.py --jobs jobs.json

合否は NEEDS（前の job の結果）だけで決める。成功でない job が 1 つでもあれば終了コード 1。飛ばしてよいのは、
道具の試験（tools）を範囲の判定（plan）が 0 組と言ったときだけ。
jobs.json（GitHub の API が返す、この実行の job の一覧）は、組ごとの結果と時間を要約に出すためだけに使う。GitHub は
時間の上限に達した job も、新しい push で止めた job も同じ「cancelled」で返すので、かかった時間を上限（LIMITS。分）と比べて分ける。
"""
from __future__ import annotations

import argparse
import datetime
import json
import os
import pathlib
import sys

REQUIRED = ("plan", "tools", "app")
WORDS = {"success": "成功", "failure": "失敗", "cancelled": "打ち切り", "skipped": "飛ばした"}


def judge(needs: dict) -> list[str]:
    """落とす理由。空なら合格。"""
    plan = needs.get("plan") or {}
    no_tools = plan.get("result") == "success" and (plan.get("outputs") or {}).get("count") == "0"
    out = []
    for name in [*REQUIRED, *(n for n in needs if n not in REQUIRED)]:
        result = (needs.get(name) or {}).get("result")
        if result == "success" or (name == "tools" and result == "skipped" and no_tools):
            continue
        out.append(f"{name}: {WORDS.get(result) or result or '結果が無い'}")
    return out


def elapsed(job: dict) -> int | None:
    """かかった秒。始まっていない・終わっていないなら None。"""
    try:
        start, end = (datetime.datetime.fromisoformat(job[k]) for k in ("started_at", "completed_at"))
    except (KeyError, TypeError, ValueError):
        return None
    return max(0, int((end - start).total_seconds()))


def note(job: dict, limit: int | None, secs: int | None) -> str:
    if job.get("conclusion") != "cancelled":
        return ""
    at = [s.get("name") for s in job.get("steps") or [] if s.get("conclusion") == "cancelled"]
    where = f"。止まった段: {at[0]}" if at else ""
    if limit and secs is not None and secs >= limit * 60:
        return f"時間切れ（上限 {limit} 分）{where}"
    return f"時間の上限の前に止まった（新しい push か、人の操作）{where}"


def table(jobs: list[dict], limits: dict) -> list[str]:
    """組ごとの結果と時間の表。まとめの job（終わっていない）は出さない。"""
    out = ["| job | 結果 | 時間 | 補足 |", "|---|---|---|---|"]
    for job in jobs:
        if not job.get("conclusion"):
            continue
        name, secs = str(job.get("name")), elapsed(job)
        time = "—" if secs is None else f"{secs // 60} 分 {secs % 60:02d} 秒"
        why = note(job, limits.get(name.split(" (")[0]), secs)
        out.append(f"| {name} | {WORDS.get(job['conclusion'], job['conclusion'])} | {time} | {why} |")
    return out


def read_jobs(path: pathlib.Path) -> list[dict] | None:
    try:
        jobs = json.loads(path.read_text(encoding="utf-8"))["jobs"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return jobs if isinstance(jobs, list) else None


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="CI の結果をまとめる")
    ap.add_argument("--jobs", type=pathlib.Path, required=True, help="GitHub の API が返した job の一覧（無くても合否は決まる）")
    a = ap.parse_args(argv)
    try:
        needs = json.loads(os.environ.get("NEEDS", ""))
    except ValueError:
        needs = None
    errors = judge(needs) if isinstance(needs, dict) and needs else ["前の job の結果を受け取れなかった"]
    jobs = read_jobs(a.jobs)
    lines = ["## CI の結果", "", f"不合格 — {' / '.join(errors)}" if errors else "合格", ""]
    lines += ["job ごとの時間は読めなかった（合否には使わない）"] if jobs is None else table(jobs, json.loads(os.environ.get("LIMITS") or "{}"))
    text = "\n".join(lines) + "\n"
    print(text)
    for e in errors:
        print(f"::error title=CI::{e}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(text)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
