"""GitHub の REST だけを使う gh の道具（tools/gh_rest.py。backlog の gh の REST 化）。

クラウドのセッションの GitHub の代理は GraphQL を 403 で拒み、GraphQL を使う `gh pr`・`gh issue` も同じく拒む。
`gh api`（REST）は通る。道具は `gh api` だけを呼び、PR と Issue の操作を REST の形で返す。"""
from __future__ import annotations

import json

import pytest

import gh_rest as GR

PR = {"number": 7, "title": "t", "state": "open", "draft": True, "merged_at": None, "mergeable": None, "body": "b",
      "html_url": "https://github.com/o/r/pull/7", "user": {"login": "lead"},
      "head": {"ref": "feat/x", "sha": "abc1234def", "repo": {"full_name": "o/r"}},
      "base": {"ref": "main", "repo": {"full_name": "o/r"}}, "labels": [{"name": "lead"}]}


class Fake:
    """gh を偽物にする。答えは (メソッド, パス) から引く。呼ばれた形を全部残す。"""

    def __init__(self, answers=None, remote="https://github.com/o/r.git"):
        self.answers, self.calls, self.remote = dict(answers or {}), [], remote

    def __call__(self, cmd, cwd, timeout=60):
        self.calls.append(cmd)
        if cmd[:3] == ["git", "remote", "get-url"]:
            return (0, self.remote + "\n") if self.remote else (2, "")
        assert cmd[:2] == ["gh", "api"], f"gh api のほかを呼んだ: {cmd}"
        assert "graphql" not in cmd, cmd
        method = cmd[cmd.index("-X") + 1] if "-X" in cmd else "GET"
        path = cmd[2]
        got = self.answers.get((method, path))
        if got is None:
            got = self.answers.get((method, path.split("?")[0]))
        if got is None:
            return 1, ""
        return (0, got if isinstance(got, str) else json.dumps(got))

    def fields(self, i=-1):
        cmd, out = self.calls[i], {}
        for flag, kv in zip(cmd, cmd[1:]):
            if flag in ("-f", "-F"):
                k, _, v = kv.partition("=")
                out.setdefault(k, []).append((flag, v))
        return out


@pytest.mark.parametrize("remote", ["https://github.com/o/r.git", "git@github.com:o/r.git", "https://github.com/o/r",
                                    "http://local_proxy@127.0.0.1:41063/git/o/r", "ssh://git@github.com/o/r.git"])
def test_リポジトリは_origin_の_URL_から取る(tmp_path, monkeypatch, remote):
    monkeypatch.delenv("GH_REPO", raising=False)
    assert GR.repo(tmp_path, Fake(remote=remote)) == "o/r"


def test_GH_REPO_があればそれを使い_取れなければ止める(tmp_path, monkeypatch):
    monkeypatch.setenv("GH_REPO", "a/b")
    assert GR.repo(tmp_path, Fake(remote="")) == "a/b"
    monkeypatch.delenv("GH_REPO")
    with pytest.raises(GR.GhError):
        GR.repo(tmp_path, Fake(remote=""))


def test_PR_を読んで_gh_pr_view_の名前にそろえる(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    fake = Fake({("GET", "repos/o/r/pulls/7"): PR})
    got = GR.pr_view(tmp_path, 7, fake)
    assert got == {"number": 7, "title": "t", "state": "OPEN", "isDraft": True, "isCrossRepository": False,
                   "baseRefName": "main", "headRefName": "feat/x", "headRefOid": "abc1234def", "author": {"login": "lead"},
                   "mergeable": "UNKNOWN", "url": "https://github.com/o/r/pull/7", "body": "b", "labels": [{"name": "lead"}]}
    merged = dict(PR, state="closed", merged_at="2026-12-25T00:00:00Z", mergeable=False,
                  head={"ref": "x", "sha": "s", "repo": {"full_name": "fork/r"}})
    got = GR.pr_view(tmp_path, 7, Fake({("GET", "repos/o/r/pulls/7"): merged}))
    assert (got["state"], got["mergeable"], got["isCrossRepository"]) == ("MERGED", "CONFLICTING", True)
    assert GR.pr_view(tmp_path, 7, Fake({("GET", "repos/o/r/pulls/7"): dict(PR, head=dict(PR["head"], repo=None))}))["isCrossRepository"]


def test_検査の結果は_check_run_と_status_を合わせ_同じ名前は新しい方(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    runs = {"total_count": 5, "check_runs": [
        {"id": 1, "name": "test", "status": "completed", "conclusion": "failure"},
        {"id": 9, "name": "test", "status": "completed", "conclusion": "success"},       # 流し直しで合格
        {"id": 3, "name": "shard (1)", "status": "in_progress", "conclusion": None},
        {"id": 4, "name": "e2e", "status": "completed", "conclusion": "skipped"},
        {"id": 5, "name": "lint", "status": "completed", "conclusion": "timed_out"}]}
    status = {"statuses": [{"context": "deploy", "state": "pending"}, {"context": "pages", "state": "success"}]}
    fake = Fake({("GET", "repos/o/r/pulls/7"): PR, ("GET", "repos/o/r/commits/abc1234def/check-runs"): runs,
                 ("GET", "repos/o/r/commits/abc1234def/status"): status})
    got = {c["name"]: c["state"] for c in GR.pr_checks(tmp_path, 7, fake)}
    assert got == {"test": "SUCCESS", "shard (1)": "PENDING", "e2e": "SKIPPED", "lint": "FAILURE", "deploy": "PENDING",
                   "pages": "SUCCESS"}


def test_PR_を作る_ドラフトは型つきで送る(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    fake = Fake({("POST", "repos/o/r/pulls"): {"number": 8, "html_url": "https://github.com/o/r/pull/8"}})
    got = GR.pr_create(tmp_path, fake, head="feat/x", base="main", title="題", body="本文", draft=True)
    assert got == {"number": 8, "url": "https://github.com/o/r/pull/8"}
    f = fake.fields()
    assert f["head"] == [("-f", "feat/x")] and f["base"] == [("-f", "main")] and f["title"] == [("-f", "題")]
    assert f["body"] == [("-f", "本文")] and f["draft"] == [("-F", "true")]


def test_マージは_head_の_sha_を付けて_PUT_する(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    fake = Fake({("PUT", "repos/o/r/pulls/7/merge"): {"merged": True}})
    GR.pr_merge(tmp_path, 7, fake, sha="abc1234def")
    assert fake.fields() == {"sha": [("-f", "abc1234def")], "merge_method": [("-f", "merge")]}
    with pytest.raises(GR.GhError):
        GR.pr_merge(tmp_path, 7, Fake({("PUT", "repos/o/r/pulls/7/merge"): {"merged": False, "message": "x"}}), sha="s")


def test_閉じる_開き直す_本文を直す_コメント(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    fake = Fake({("PATCH", "repos/o/r/pulls/7"): PR, ("POST", "repos/o/r/issues/7/comments"): {"id": 1}})
    GR.pr_close(tmp_path, 7, fake)
    assert fake.fields() == {"state": [("-f", "closed")]}
    GR.pr_reopen(tmp_path, 7, fake)
    assert fake.fields() == {"state": [("-f", "open")]}
    GR.pr_edit(tmp_path, 7, fake, body="新しい本文")
    assert fake.fields() == {"body": [("-f", "新しい本文")]}
    GR.comment(tmp_path, 7, fake, body="レビュー合格 abc1234")
    assert fake.fields() == {"body": [("-f", "レビュー合格 abc1234")]}


def test_一覧はページを送り切る(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    page1 = [dict(PR, number=n) for n in range(100)]
    page2 = [dict(PR, number=100)]
    fake = Fake({("GET", "repos/o/r/pulls?state=open&head=o:lead/records&per_page=100&page=1"): page1,
                 ("GET", "repos/o/r/pulls?state=open&head=o:lead/records&per_page=100&page=2"): page2})
    got = GR.pr_list(tmp_path, fake, head="lead/records")
    assert [p["number"] for p in got] == list(range(101)) and got[0]["headRefName"] == "feat/x"


def test_Issue_の一覧は_PR_を除き_作るときラベルを付ける(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    issues = [{"number": 1, "title": "a", "state": "open", "labels": [{"name": "loop:run"}], "html_url": "u1"},
              {"number": 2, "title": "pr", "state": "open", "labels": [], "pull_request": {"url": "x"}, "html_url": "u2"}]
    fake = Fake({("GET", "repos/o/r/issues?state=open&labels=loop:run&per_page=100&page=1"): issues,
                 ("POST", "repos/o/r/issues"): {"number": 3, "html_url": "u3"},
                 ("POST", "repos/o/r/issues/3/labels"): [], ("DELETE", "repos/o/r/issues/3/labels/loop:run"): []})
    assert [i["number"] for i in GR.issue_list(tmp_path, fake, labels=["loop:run"])] == [1]
    assert GR.issue_create(tmp_path, fake, title="実装: x", body="b", labels=["loop:run", "build"]) == {"number": 3, "url": "u3"}
    assert fake.fields()["labels[]"] == [("-f", "loop:run"), ("-f", "build")]
    GR.issue_labels(tmp_path, 3, fake, add=["loop:blocked"], remove=["loop:run"])
    assert ["DELETE" in c for c in fake.calls[-2:]] == [False, True]


def test_ドラフトを外す口は_REST_に無いので_人に頼む文を返す(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    with pytest.raises(GR.GhError, match="REST"):
        GR.pr_ready(tmp_path, 7, Fake())


def test_読めないときは_GhError(tmp_path, monkeypatch):
    monkeypatch.delenv("GH_REPO", raising=False)
    with pytest.raises(GR.GhError):
        GR.pr_view(tmp_path, 7, Fake({}))
    with pytest.raises(GR.GhError):
        GR.pr_view(tmp_path, 7, lambda cmd, cwd, timeout=60: None if cmd[0] == "gh" else (0, "https://github.com/o/r\n"))


def test_コマンドの口(tmp_path, monkeypatch, capsys):
    monkeypatch.delenv("GH_REPO", raising=False)
    fake = Fake({("GET", "repos/o/r/pulls/7"): PR, ("POST", "repos/o/r/pulls"): {"number": 8, "html_url": "u8"},
                 ("GET", "repos/o/r"): {"default_branch": "main"}})
    assert GR.main(["pr-view", "7", "--root", str(tmp_path)], fake) == 0
    assert json.loads(capsys.readouterr().out)["headRefName"] == "feat/x"
    body = tmp_path / "body.md"
    body.write_text("本文\n", encoding="utf-8")
    assert GR.main(["pr-create", "--root", str(tmp_path), "--head", "feat/x", "--title", "題", "--body-file", str(body),
                    "--draft"], fake) == 0
    assert "u8" in capsys.readouterr().out and fake.fields()["body"] == [("-f", "本文\n")]
    assert fake.fields()["base"] == [("-f", "main")], "--base が無ければ既定の枝（REST の default_branch）"
    assert GR.main(["pr-view", "99", "--root", str(tmp_path)], fake) == 1
    assert all(c[:2] in (["gh", "api"], ["git", "remote"]) for c in fake.calls)
