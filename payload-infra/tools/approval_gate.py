#!/usr/bin/env python3
"""本番へ反映する job が資格を使う前に、GitHub の environment に承認する人が設定されているかを読み、無ければ止める。

  python3 tools/approval_gate.py --environment production

job の GITHUB_TOKEN（permissions の actions: read）で読むだけで、何も書き換えない。読めない・応答の形が違うときも止める。
environment production の変数 DEPLOY_APPROVAL=branch-only は、Required reviewers が使えないプラン（非公開のリポジトリの
GitHub Pro・Team）のための例外で、公開のリポジトリでないと読めて、使える枝の指定が main だけのときに通す。
承認する人を設定できる案件では使わない。非公開の GitHub Free では environment の設定ができず、この例外でも通らない。
tools/publish_keys.py も同じ判定（judge）を使う。
これは設定の漏れを止める検査である。workflow を書き換えられる人は止められない（壁は environment の設定そのもの）。
終了コード: 0 = 進んでよい / 1 = 止める。
出典: https://docs.github.com/en/rest/deployments/environments ・ https://docs.github.com/en/rest/deployments/branch-policies"""
import argparse
import json
import os
import subprocess
import sys

EXCEPTION = "branch-only"
HOW = ("直し方: GitHub の Settings → Environments → {env} の Required reviewers に承認する人を入れる。"
       "非公開のリポジトリの GitHub Pro・Team で入れられないときだけ、Deployment branches を main だけにして、"
       "environment {env} の変数 DEPLOY_APPROVAL に " + EXCEPTION + " を入れる。"
       "非公開の GitHub Free では environment の設定ができないので、プランを上げるまで、本番へ反映できない")
HOW_READ = "直し方: job の permissions に actions: read があることと、environment {env} があることを確かめる（一時の失敗なら起動し直す）"
HOW_BRANCH = "直し方: GitHub の Settings → Environments → {env} の Deployment branches を「選んだ枝だけ」にし、main の 1 つだけを登録する"
SELF_REVIEW = "起動した人が自分で承認できる"
# 判定の結果
APPROVED, EXCEPTED, STOPPED, UNREAD = "承認あり", "例外", "止める", "読めない"


def read(path: str) -> tuple[dict | None, str]:
    """gh api の読み取り。(中身, 読めなかった理由)。"""
    try:
        got = subprocess.run(["gh", "api", path], capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.TimeoutExpired) as e:
        return None, f"読めない（{type(e).__name__}）"
    if got.returncode:
        return None, "読めない: " + (got.stderr.strip().splitlines() or ["gh が失敗した"])[0][:200]
    try:
        data = json.loads(got.stdout)
    except ValueError:
        return None, "応答の形が違う（JSON でない）"
    return (data, "") if isinstance(data, dict) else (None, "応答の形が違う（対応する項目が無い）")


def has_reviewers(rules) -> bool | None:
    """承認する人がいるか。形が 1 つでも違えば None（いるともいないとも言わない）。"""
    if not isinstance(rules, list) or not all(isinstance(r, dict) for r in rules):
        return None
    found = False
    for rule in rules:
        if rule.get("type") != "required_reviewers":
            continue
        rows = rule.get("reviewers")
        if not isinstance(rows, list):
            return None
        for row in rows:
            who = row.get("reviewer") if isinstance(row, dict) else None
            if not (isinstance(who, dict) and isinstance(who.get("id"), int) and row.get("type") in ("User", "Team")):
                return None
            found = True
    return found


def weak_points(data: dict) -> list[str]:
    """承認はあるが、抜けられる設定。"""
    out = []
    if any(r.get("type") == "required_reviewers" and not r.get("prevent_self_review") for r in data.get("protection_rules") or []):
        out.append(SELF_REVIEW)
    if data.get("can_admins_bypass"):
        out.append("管理者は承認を飛ばせる")
    return out


def main_only(base: str, policy, read=read) -> str:
    """使える枝の指定が main だけでない理由。main だけなら空。"""
    if not (isinstance(policy, dict) and policy.get("custom_branch_policies") is True and policy.get("protected_branches") is False):
        return "使える枝が名前で指定されていない"
    data, why = read(f"{base}/deployment-branch-policies")
    if data is None:
        return why
    rows = data.get("branch_policies")
    if not isinstance(rows, list) or data.get("total_count") != len(rows):
        return "応答の形が違う（使える枝の一覧を全部は読めない）"
    found = [(r.get("name"), r.get("type")) if isinstance(r, dict) else (None, None) for r in rows]
    return "" if found == [("main", "branch")] else "指定されている枝は " + ("・".join(str(n) for n, _ in found) or "無し")


def judge(repo: str, env: str, approval: str, read=read) -> tuple[str, str, list[str]]:
    """(判定, 文, 注意)。read は path を受けて (中身, 読めなかった理由) を返す。"""
    base = f"repos/{repo}/environments/{env}"
    data, why = read(base)
    if data is None:
        return UNREAD, f"environment {env} の設定を確かめられない: {why}。{HOW_READ.format(env=env)}", []
    found = has_reviewers(data.get("protection_rules"))
    if str(data.get("name", "")).lower() != env.lower() or found is None:
        return UNREAD, f"environment {env} の設定を確かめられない: 応答の形が違う。{HOW_READ.format(env=env)}", []
    if found:
        extra = "（承認する人を設定できるので、変数 DEPLOY_APPROVAL は要らない。消す）" if approval == EXCEPTION else ""
        return APPROVED, f"environment {env}: 承認する人の設定あり{extra}", weak_points(data)
    if approval != EXCEPTION:
        return STOPPED, f"environment {env} に承認する人が設定されていない。このままでは承認なしで反映される。{HOW.format(env=env)}", []
    about, why = read(f"repos/{repo}")
    seen = about.get("visibility") if about else None
    if seen == "public":
        return STOPPED, (f"environment {env} に承認する人が設定されていない。公開のリポジトリは Required reviewers を使えるので、"
                         f"DEPLOY_APPROVAL の例外は使えない。{HOW.format(env=env)}"), []
    if seen not in ("private", "internal"):
        return STOPPED, (f"environment {env}: 例外を使えるか確かめられない（リポジトリが公開かどうかを読めない: "
                         f"{why or '応答の形が違う'}）。{HOW_READ.format(env=env)}"), []
    if reason := main_only(base, data.get("deployment_branch_policy"), read):
        return STOPPED, f"environment {env}: 承認する人が無く、使える枝が main だけと確かめられない（{reason}）。{HOW_BRANCH.format(env=env)}", []
    return EXCEPTED, f"environment {env}: 承認する人なしで反映する（変数 DEPLOY_APPROVAL={EXCEPTION}。使える枝は main だけ）", []


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--environment", required=True)
    a = ap.parse_args(argv)
    repo = os.environ.get("GITHUB_REPOSITORY", "")
    if not repo:
        print("環境変数 GITHUB_REPOSITORY が無い（Actions の中で動かす）", file=sys.stderr)
        return 1
    state, text, notes = judge(repo, a.environment, os.environ.get("DEPLOY_APPROVAL", ""), read)
    ok = state in (APPROVED, EXCEPTED)
    level = "error" if not ok else "warning" if state == EXCEPTED else None
    print(f"::{level} title=本番の承認::{text}" if level else text)
    for note in notes:
        print(f"::warning title=本番の承認::注意: {note}")
    if summary := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(summary, "a", encoding="utf-8") as f:
            f.write(f"{'' if ok else '反映を止めた。'}{text}\n" + "".join(f"注意: {n}\n" for n in notes))
    return 0 if ok else 1


if __name__ == "__main__":
    sys.exit(main())
