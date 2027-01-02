#!/usr/bin/env python3
"""gh_rest — PR と Issue の操作を、GitHub の REST だけ（`gh api`）で行う道具。

クラウドのセッションの GitHub の代理は GraphQL を 403 で拒み、GraphQL を使う `gh pr`・`gh issue`・`gh repo view` も同じく拒む。
`gh api repos/{owner}/{repo}/...`（REST）と、REST を使う `gh run`・`gh workflow` は通る。
道具と手順は `gh pr`・`gh issue` を打たず、この道具か `gh api` を使う。

  uv run python tools/gh_rest.py pr-view 12                      # gh pr view --json と同じ名前で返す
  uv run python tools/gh_rest.py pr-list --head lead/records
  uv run python tools/gh_rest.py pr-checks 12                    # [{name, state}]（state は SUCCESS・FAILURE・PENDING など）
  uv run python tools/gh_rest.py pr-create --title 題 --body-file body.md --draft   # --head は今の枝、--base は既定の枝
  uv run python tools/gh_rest.py pr-edit 12 --body-file body.md
  uv run python tools/gh_rest.py pr-comment 12 --body "..."
  uv run python tools/gh_rest.py pr-merge 12 --sha <head の sha>  # head が変わっていればマージしない
  uv run python tools/gh_rest.py pr-close 12 / pr-reopen 12 / pr-diff 12 / pr-files 12
  uv run python tools/gh_rest.py issue-list --label loop:run
  uv run python tools/gh_rest.py issue-create --title 題 --body-file b.md --label loop:run
  uv run python tools/gh_rest.py issue-labels 5 --add loop:blocked --remove loop:run
  uv run python tools/gh_rest.py issue-comment 5 --body "..."

ドラフトを外す（`gh pr ready`）口は REST に無い。人が GitHub の画面で「Ready for review」を押す。
リポジトリは環境の GH_REPO（owner/name）か、origin の URL の最後の 2 つで決める。
終了コード: 0 = できた / 1 = 読めない・できない（理由は標準エラー）
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys
import urllib.parse

PER_PAGE = 100
MAX_PAGES = 20
CONCLUSION = {"success": "SUCCESS", "failure": "FAILURE", "neutral": "NEUTRAL", "cancelled": "CANCELLED", "skipped": "SKIPPED",
              "timed_out": "FAILURE", "action_required": "ACTION_REQUIRED", "stale": "STALE", "startup_failure": "FAILURE"}
STATUS = {"success": "SUCCESS", "pending": "PENDING", "failure": "FAILURE", "error": "FAILURE"}
READY = ("ドラフトを外す口は GitHub の REST に無い（GraphQL だけ）。人に GitHub の画面で「Ready for review」を押してもらうか、"
         "初めからドラフトでない PR を出す")


class GhError(Exception):
    pass


def sh(cmd: list[str], cwd: pathlib.Path, timeout: float = 60) -> tuple[int, str] | None:
    """(終了コード, 標準出力。失敗のときは標準エラーも足す)。起動できない・時間切れは None。"""
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.returncode, p.stdout if p.returncode == 0 else p.stdout + p.stderr


def repo(root: pathlib.Path, run=sh) -> str:
    """owner/name。GH_REPO が無ければ origin の URL（https・ssh・代理の http）の最後の 2 つ。"""
    if env := os.environ.get("GH_REPO", "").strip():
        return env
    got = run(["git", "remote", "get-url", "origin"], root, 10)
    if got and got[0] == 0:
        m = re.search(r"[/:]([^/:\s]+)/([^/\s]+?)(?:\.git)?/?\s*$", got[1].strip())
        if m:
            return f"{m.group(1)}/{m.group(2)}"
    raise GhError("リポジトリが分からない（GH_REPO も origin の URL も無い）")


def _q(v: str) -> str:
    return urllib.parse.quote(str(v), safe=":/,")


def api(root: pathlib.Path, run, path: str, method: str = "GET", fields: dict | None = None,
        typed: dict | None = None, headers: tuple[str, ...] = (), raw: bool = False):
    """gh api を 1 回呼ぶ。path の {repo} は owner/name に置き換える。raw なら文字のまま、でなければ JSON を返す。"""
    if "{repo}" in path:
        path = path.replace("{repo}", repo(root, run))
    cmd = ["gh", "api", path]
    if method != "GET":
        cmd += ["-X", method]
    for h in headers:
        cmd += ["-H", h]
    for k, v in (fields or {}).items():
        for one in (v if isinstance(v, (list, tuple)) else [v]):
            cmd += ["-f", f"{k}={one}"]
    for k, v in (typed or {}).items():
        cmd += ["-F", f"{k}={json.dumps(v) if isinstance(v, bool) else v}"]
    got = run(cmd, root, 60)
    if not got or got[0] != 0:
        why = (got[1].strip().splitlines() or [""])[-1][:200] if got else "起動できない・時間切れ"
        raise GhError(f"{method} {path} ができない（{why}）")
    if raw:
        return got[1]
    try:
        return json.loads(got[1]) if got[1].strip() else None
    except json.JSONDecodeError as e:
        raise GhError(f"{method} {path} の答えが JSON でない") from e


def pages(root: pathlib.Path, run, path: str) -> list:
    """一覧をページの終わりまで読む（per_page=100）。"""
    out = []
    for n in range(1, MAX_PAGES + 1):
        sep = "&" if "?" in path else "?"
        got = api(root, run, f"{path}{sep}per_page={PER_PAGE}&page={n}") or []
        out += got
        if len(got) < PER_PAGE:
            return out
    raise GhError(f"{path} が {MAX_PAGES} ページを超える")


# ---------------------------------------------------------------- PR
def _pr(p: dict) -> dict:
    """REST の PR を、gh pr view --json の名前にそろえる。"""
    head, base = p.get("head") or {}, p.get("base") or {}
    hr, br = (head.get("repo") or {}).get("full_name"), (base.get("repo") or {}).get("full_name")
    state = "MERGED" if p.get("merged_at") else str(p.get("state", "")).upper()
    mergeable = {True: "MERGEABLE", False: "CONFLICTING"}.get(p.get("mergeable"), "UNKNOWN")
    return {"number": p.get("number"), "title": p.get("title"), "state": state, "isDraft": bool(p.get("draft")),
            "isCrossRepository": not hr or hr != br, "baseRefName": base.get("ref"), "headRefName": head.get("ref"),
            "headRefOid": head.get("sha"), "author": {"login": (p.get("user") or {}).get("login")}, "mergeable": mergeable,
            "url": p.get("html_url"), "body": p.get("body") or "", "labels": [{"name": x.get("name")} for x in p.get("labels") or []]}


def default_branch(root: pathlib.Path, run=sh) -> str:
    return api(root, run, "repos/{repo}")["default_branch"]


def current_branch(root: pathlib.Path, run=sh) -> str:
    got = run(["git", "rev-parse", "--abbrev-ref", "HEAD"], root, 10)
    if not got or got[0] != 0 or got[1].strip() in ("", "HEAD"):
        raise GhError("今の枝が分からない（--head を渡す）")
    return got[1].strip()


def pr_view(root: pathlib.Path, n: int, run=sh) -> dict:
    return _pr(api(root, run, f"repos/{{repo}}/pulls/{n}"))


def pr_list(root: pathlib.Path, run=sh, head: str | None = None, state: str = "open", base: str | None = None) -> list[dict]:
    q = f"state={state}"
    if head:
        q += f"&head={_q(head if ':' in head else repo(root, run).split('/')[0] + ':' + head)}"
    if base:
        q += f"&base={_q(base)}"
    return [_pr(p) for p in pages(root, run, f"repos/{{repo}}/pulls?{q}")]


def pr_checks(root: pathlib.Path, n: int, run=sh, sha: str | None = None) -> list[dict]:
    """head の検査の結果。check run と commit status を合わせ、同じ名前は新しい方を採る。"""
    sha = sha or pr_view(root, n, run)["headRefOid"]
    latest: dict[str, dict] = {}
    runs = (api(root, run, f"repos/{{repo}}/commits/{sha}/check-runs?per_page={PER_PAGE}") or {}).get("check_runs") or []
    for c in sorted(runs, key=lambda c: c.get("id") or 0):
        state = "PENDING" if c.get("status") != "completed" else CONCLUSION.get(str(c.get("conclusion")), "FAILURE")
        latest[c.get("name")] = {"name": c.get("name"), "state": state}
    for s in (api(root, run, f"repos/{{repo}}/commits/{sha}/status") or {}).get("statuses") or []:
        latest.setdefault(s.get("context"), {"name": s.get("context"), "state": STATUS.get(str(s.get("state")), "FAILURE")})
    return list(latest.values())


def _with_rest(root: pathlib.Path, body: str) -> str:
    """守る物に残っている違いを、本文の終わりに付ける（tools/after_guard.py）。見られなければ、本文のまま。"""
    try:
        import after_guard
        return after_guard.pr_body(root, body)
    except ImportError:                     # この守りの無いリポジトリ（基盤）
        return body
    except (OSError, ValueError, KeyError, TypeError, AttributeError) as e:
        print(f"gh_rest: 守る物の違いを本文に付けられなかった（{type(e).__name__}）", file=sys.stderr)
        return body


def pr_create(root: pathlib.Path, run=sh, *, title: str, body: str, head: str | None = None, base: str | None = None,
              draft: bool = False) -> dict:
    p = api(root, run, "repos/{repo}/pulls", "POST",
            {"head": head or current_branch(root, run), "base": base or default_branch(root, run), "title": title, "body": _with_rest(root, body)},
            {"draft": bool(draft)})
    return {"number": p.get("number"), "url": p.get("html_url")}


def pr_edit(root: pathlib.Path, n: int, run=sh, *, title: str | None = None, body: str | None = None) -> dict:
    f = {k: v for k, v in (("title", title), ("body", body if body is None else _with_rest(root, body))) if v is not None}
    if not f:
        raise GhError("直す中身（--title か --body）が無い")
    return _pr(api(root, run, f"repos/{{repo}}/pulls/{n}", "PATCH", f))


def pr_close(root: pathlib.Path, n: int, run=sh) -> dict:
    return _pr(api(root, run, f"repos/{{repo}}/pulls/{n}", "PATCH", {"state": "closed"}))


def pr_reopen(root: pathlib.Path, n: int, run=sh) -> dict:
    return _pr(api(root, run, f"repos/{{repo}}/pulls/{n}", "PATCH", {"state": "open"}))


def pr_merge(root: pathlib.Path, n: int, run=sh, *, sha: str, method: str = "merge") -> dict:
    """head が sha のときだけマージする（ほかの push が後から入っていれば GitHub が断る）。"""
    got = api(root, run, f"repos/{{repo}}/pulls/{n}/merge", "PUT", {"sha": sha, "merge_method": method}) or {}
    if not got.get("merged"):
        raise GhError(f"マージされなかった（{got.get('message', '答えが無い')}）")
    return got


def pr_ready(root: pathlib.Path, n: int, run=sh):
    raise GhError(READY)


def pr_diff(root: pathlib.Path, n: int, run=sh) -> str:
    return api(root, run, f"repos/{{repo}}/pulls/{n}", headers=("Accept: application/vnd.github.diff",), raw=True)


def pr_files(root: pathlib.Path, n: int, run=sh) -> list[str]:
    out = []
    for f in pages(root, run, f"repos/{{repo}}/pulls/{n}/files"):
        out += [f["filename"]] + ([f["previous_filename"]] if f.get("previous_filename") else [])
    return out


def review_decision(root: pathlib.Path, n: int, run=sh) -> str:
    """gh pr view の reviewDecision の近い値。人ごとの最後のレビューで、変更を求めるが 1 つでもあれば CHANGES_REQUESTED、
    合格があれば APPROVED、どちらも無ければ ""（REST には「レビューが要るか」の値が無い）。"""
    last = {}
    for r in pages(root, run, f"repos/{{repo}}/pulls/{n}/reviews"):
        if r.get("state") in ("APPROVED", "CHANGES_REQUESTED", "DISMISSED"):
            last[(r.get("user") or {}).get("login")] = r["state"]
    if "CHANGES_REQUESTED" in last.values():
        return "CHANGES_REQUESTED"
    return "APPROVED" if "APPROVED" in last.values() else ""


def comment(root: pathlib.Path, n: int, run=sh, *, body: str) -> dict:
    """PR にも Issue にも付けられる（PR のコメントは Issue の口）。"""
    return api(root, run, f"repos/{{repo}}/issues/{n}/comments", "POST", {"body": body})


# ---------------------------------------------------------------- Issue
def _issue(i: dict) -> dict:
    return {"number": i.get("number"), "title": i.get("title"), "state": str(i.get("state", "")).upper(),
            "labels": [{"name": x.get("name")} for x in i.get("labels") or []], "url": i.get("html_url")}


def issue_list(root: pathlib.Path, run=sh, labels=(), state: str = "open") -> list[dict]:
    q = f"state={state}" + (f"&labels={_q(','.join(labels))}" if labels else "")
    return [_issue(i) for i in pages(root, run, f"repos/{{repo}}/issues?{q}") if "pull_request" not in i]


def issue_create(root: pathlib.Path, run=sh, *, title: str, body: str, labels=()) -> dict:
    f = {"title": title, "body": body}
    if labels:
        f["labels[]"] = list(labels)
    got = api(root, run, "repos/{repo}/issues", "POST", f)
    return {"number": got.get("number"), "url": got.get("html_url")}


def issue_labels(root: pathlib.Path, n: int, run=sh, add=(), remove=()) -> None:
    if add:
        api(root, run, f"repos/{{repo}}/issues/{n}/labels", "POST", {"labels[]": list(add)})
    for name in remove:
        api(root, run, f"repos/{{repo}}/issues/{n}/labels/{urllib.parse.quote(name, safe=':')}", "DELETE")


# ---------------------------------------------------------------- コマンドの口
def _body(a) -> str | None:
    if getattr(a, "body_file", None):
        return pathlib.Path(a.body_file).read_text(encoding="utf-8")
    return getattr(a, "body", None)


def main(argv: list[str] | None = None, run=sh) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)

    def add(name, number=False, body=False, **extra):
        p = sub.add_parser(name)
        p.add_argument("--root", default=".")
        if number:
            p.add_argument("number", type=int)
        if body:
            g = p.add_mutually_exclusive_group()
            g.add_argument("--body")
            g.add_argument("--body-file")
        for flag, kw in extra.items():
            p.add_argument("--" + flag.replace("_", "-"), **kw)
        return p

    add("repo")
    add("default-branch")
    for name in ("pr-view", "pr-checks", "pr-close", "pr-reopen", "pr-ready", "pr-diff", "pr-files", "pr-review-decision"):
        add(name, number=True)
    add("pr-list", head={}, base={}, state={"default": "open"})
    add("pr-create", body=True, title={"required": True}, head={}, base={}, draft={"action": "store_true"})
    add("pr-edit", number=True, body=True, title={})
    add("pr-comment", number=True, body=True)
    add("pr-merge", number=True, sha={"required": True}, method={"default": "merge", "choices": ("merge", "squash", "rebase")})
    add("issue-list", label={"action": "append", "default": []}, state={"default": "open"})
    add("issue-create", body=True, title={"required": True}, label={"action": "append", "default": []})
    add("issue-labels", number=True, add={"action": "append", "default": []}, remove={"action": "append", "default": []})
    add("issue-comment", number=True, body=True)
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    try:
        c = a.cmd
        if c == "repo":
            out = repo(root, run)
        elif c == "default-branch":
            out = default_branch(root, run)
        elif c == "pr-view":
            out = pr_view(root, a.number, run)
        elif c == "pr-list":
            out = pr_list(root, run, head=a.head, state=a.state, base=a.base)
        elif c == "pr-checks":
            out = pr_checks(root, a.number, run)
        elif c == "pr-create":
            out = pr_create(root, run, title=a.title, body=_body(a) or "", head=a.head, base=a.base, draft=a.draft)
        elif c == "pr-edit":
            out = pr_edit(root, a.number, run, title=a.title, body=_body(a))
        elif c in ("pr-comment", "issue-comment"):
            out = comment(root, a.number, run, body=_body(a) or "")
        elif c == "pr-merge":
            out = pr_merge(root, a.number, run, sha=a.sha, method=a.method)
        elif c == "pr-close":
            out = pr_close(root, a.number, run)
        elif c == "pr-reopen":
            out = pr_reopen(root, a.number, run)
        elif c == "pr-ready":
            out = pr_ready(root, a.number, run)
        elif c == "pr-diff":
            out = pr_diff(root, a.number, run)
        elif c == "pr-files":
            out = pr_files(root, a.number, run)
        elif c == "pr-review-decision":
            out = review_decision(root, a.number, run)
        elif c == "issue-list":
            out = issue_list(root, run, labels=a.label, state=a.state)
        elif c == "issue-create":
            out = issue_create(root, run, title=a.title, body=_body(a) or "", labels=a.label)
        else:
            out = issue_labels(root, a.number, run, add=a.add, remove=a.remove) or "ok"
    except GhError as e:
        print(f"gh_rest: {e}", file=sys.stderr)
        return 1
    print(out if isinstance(out, str) else json.dumps(out, ensure_ascii=False, indent=1))
    return 0


if __name__ == "__main__":
    sys.exit(main())
