"""workflow の、失敗を握りつぶす書き方を探す（test_project_ci.py と test_ci_shard.py が使う）。

握りつぶすと、落ちた段が成功に見え、必須の検査が緑のまま通る。正しい使い方は ALLOWED に理由と一緒に書いたものだけを通す。
"""
from __future__ import annotations

import re

MASK = re.compile(r"\|\|\s*(true|:|exit\s+0)(?![\w-])")

# (workflow のファイル, その行に含まれる文字): 通してよい理由
ALLOWED = {
    ("relayout-e2e.yml", 'cat e2e-report.md >> "$GITHUB_STEP_SUMMARY" || true'):
        "合否は前の段の pytest が決める。報告を書く前に落ちた回は、写す報告が無い",
    ("spec-release.yml", "git tag --list 'spec/v*' --sort=-v:refname | head -1 || true"):
        "最初の版では前のタグが無い。head が先に閉じて git が止まることもある。空のときは下の段が前の版なしとして扱う",
}


def masks(name: str, workflow: dict) -> list[str]:
    """握りつぶしている所。ALLOWED にあるものは除く。"""
    out = []
    for job_name, job in workflow["jobs"].items():
        if job.get("continue-on-error"):
            out.append(f"{name} の {job_name}: continue-on-error")
        for i, step in enumerate(job.get("steps") or [], 1):
            where = f"{name} の {job_name} の {step.get('name') or f'{i} 段目'}"
            if step.get("continue-on-error"):
                out.append(f"{where}: continue-on-error")
            for line in str(step.get("run") or "").splitlines():
                code = line.strip()
                if not code.startswith("#") and MASK.search(code) and not any(name == f and part in code for f, part in ALLOWED):
                    out.append(f"{where}: {code}")
    return out
