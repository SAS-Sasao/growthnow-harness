"""案件リードの権限の表（templates/standards/lead-authority.yaml）と、案件の値の重ね方（tools/lead_authority.py）。"""
import json
import pathlib
import re
import shutil
import subprocess

import pytest
import yaml

import lead_authority as LA

ROOT = pathlib.Path(__file__).resolve().parents[2]
TABLE = yaml.safe_load((ROOT / LA.DEFAULT).read_text(encoding="utf-8"))


def project(tmp_path, policy=None):
    (tmp_path / "templates/standards").mkdir(parents=True)
    shutil.copy(ROOT / LA.DEFAULT, tmp_path / LA.DEFAULT)
    if policy is not None:
        put(tmp_path, LA.POLICY, policy)
    return tmp_path


def put(root, path, data):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def test_定義の操作の_ID_がそろっている():
    want = [f"S{n:02d}" for n in range(1, 13)] + [f"N{n:02d}" for n in range(1, 11)] + [f"W{n:02d}" for n in range(1, 15)]
    assert list(TABLE["ops"]) == want
    for op, row in TABLE["ops"].items():
        assert row["level"] == {"S": "self", "N": "notify", "W": "wait"}[op[0]], op
        assert row["what"] and row["why"], op


def test_人を待つ行には必ず守りがあり_W12_だけが固定でない():
    for op, row in TABLE["ops"].items():
        if not op.startswith("W"):
            continue
        guard = row.get("guard") or {}
        assert set(guard) <= {"bash", "write", "tool", "mcp", "stop", "note"}, op
        assert any(guard.get(k) for k in ("bash", "write", "mcp", "stop", "note")), op
        assert row["fixed"] is (op != "W12"), op
        for r in guard.get("bash") or []:
            re.compile(r)


def test_案件の値が無ければ既定(tmp_path):
    cfg = LA.load(project(tmp_path))
    assert cfg["errors"] == []
    assert cfg["ops"]["W12"]["level"] == "wait"
    assert cfg["limits"]["cost_usd"] == 30
    assert cfg["approvers"] == []


def test_固定でない行は下げられ_どの行も上げられる(tmp_path):
    cfg = LA.load(project(tmp_path, {"approvers": ["owner-login"], "limits": {"cost_usd": 20},
                                     "ops": {"W12": {"level": "notify", "reason": "CI 合格ならマージしてよい"},
                                             "S08": {"level": "wait"}}}))
    assert cfg["errors"] == []
    assert (cfg["ops"]["W12"]["level"], cfg["ops"]["S08"]["level"]) == ("notify", "wait")
    assert cfg["limits"]["cost_usd"] == 20 and cfg["approvers"] == ["owner-login"]


@pytest.mark.parametrize("op", [op for op, r in TABLE["ops"].items() if r.get("fixed")])
def test_固定の行を下げたらエラーで_段は変わらない(tmp_path, op):
    cfg = LA.load(project(tmp_path, {"ops": {op: {"level": "notify"}}}))
    assert cfg["ops"][op]["level"] == "wait"
    assert any(op in e and "下げられない" in e for e in cfg["errors"])
    assert LA.main(["check", "--root", str(tmp_path)]) == 1


@pytest.mark.parametrize("policy, word", [
    ({"ops": {"W99": {"level": "self"}}}, "無い操作"),
    ({"ops": {"W01": {"fixed": False}}}, "level と reason だけ"),
    ({"merge_always_wait_paths": []}, "知らない項目"),
    ({"limits": {"cost_usd": 0}}, "0 より大きい"),
    ({"limits": {"cost": 1}}, "知らない項目"),
    ("ops: [壊れた\n", "読めない"),
])
def test_案件の値の誤りを出す(tmp_path, policy, word):
    cfg = LA.load(project(tmp_path, policy))
    assert any(word in e for e in cfg["errors"]), cfg["errors"]
    assert cfg["ops"]["W01"]["level"] == "wait" and cfg["merge_always_wait_paths"]


def test_守りの一覧は_段に合わせて出る(tmp_path):
    cfg = LA.load(project(tmp_path, {"ops": {"W12": {"level": "notify"}}}))
    ops = {g[0] for g in LA.bash_guards(cfg)}
    assert {"W01", "W07", "W12"} <= ops, "道具を通す行（W12）は notify でも直に打たせない"
    assert any(g == "docs/00-project/lead-policy.yaml" for _, _, g in LA.write_guards(cfg))


def git(root, *a):
    subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], cwd=root, check=True, capture_output=True)


def test_verify_は記録の抜けと人の答えに基づかない決定を出す(tmp_path, monkeypatch):
    monkeypatch.delenv(LA.BASE_ENV, raising=False)
    root = project(tmp_path)
    put(root, LA.DECISIONS, {"items": [{"id": "DC-001", "basis": ["INQ-001"]}]})
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    assert LA.verify(root) == []
    put(root, LA.JUDGMENTS, {"items": [{"id": "JD-0001", "op": "N01"}, {"id": "JD-0002", "op": "X99"}]})
    put(root, LA.DECISIONS, {"items": [{"id": "DC-001", "basis": ["INQ-001"]}, {"id": "DC-002", "basis": ["IB-0001"]}]})
    put(root, LA.INBOX, {"items": [{"id": "IB-0001", "kind": "聞きたいこと", "status": "未読", "refs": []}]})
    fails = "\n".join(LA.verify(root))
    assert "JD-0001" in fails and "JD-0002" in fails and "DC-002" in fails and "DC-001" not in fails
    put(root, LA.INBOX, {"items": [{"id": "IB-0001", "kind": "決めたこと", "status": "回答済", "answered_by": "対話",
                                    "refs": ["JD-0001"]}]})
    put(root, LA.JUDGMENTS, {"items": [{"id": "JD-0001", "op": "N01"}]})
    assert LA.verify(root) == []
    assert LA.main(["verify", "--root", str(root)]) == 0


def comment(login, body, kind="User"):
    def run(root, cmd):
        assert cmd[:2] == ["gh", "api"] and cmd[2] == "repos/o/r/issues/comments/55", cmd
        return json.dumps({"user": {"type": kind, "login": login}, "body": body})
    return run


BY = "PR のコメント https://github.com/o/r/pull/7#issuecomment-55"


@pytest.mark.parametrize("by,run,ok", [
    ("対話", comment("owner", "IB-0001: A"), False),
    ("PR のコメント ", comment("owner", "IB-0001: A"), False),
    (BY, comment("owner", "IB-0001: A"), True),
    (BY, comment("Owner", "よろしく\r\nIB-0001： A\r\n"), True),
    (BY, comment("other", "IB-0001: A"), False),
    (BY, comment("owner", "IB-0001: A", "Bot"), False),
    (BY, comment("owner", "IB-0001: B"), False),
    (BY, lambda root, cmd: None, False),
])
def test_人がいない間に増えた答えは_承認者のコメントで確かめる(tmp_path, monkeypatch, by, run, ok):
    monkeypatch.delenv(LA.BASE_ENV, raising=False)
    monkeypatch.setenv("GROWTHNOW_LEAD", "1")
    monkeypatch.setenv(LA.ANSWERS_ENV, "{}")
    root = project(tmp_path, {"approvers": ["owner"]})
    git(root, "init", "-q")
    git(root, "remote", "add", "origin", "https://github.com/o/r.git")   # コメントは REST の repos/o/r で読み直す（backlog 353）
    git(root, "add", "-A")
    git(root, "commit", "-qm", "base")
    put(root, LA.INBOX, {"items": [{"id": "IB-0001", "kind": "聞きたいこと", "status": "回答済", "answered_by": by, "answer": "A"}]})
    put(root, LA.DECISIONS, {"items": [{"id": "DC-001", "basis": ["IB-0001"]}]})
    fails = "\n".join(LA.verify(root, run=run))
    assert (fails == "") == ok, fails
    assert ok or ("IB-0001" in fails and "DC-001" in fails)


def test_tick_の始めに済んでいた答えは確かめ直さず_人のセッションは今までどおり(tmp_path, monkeypatch):
    monkeypatch.delenv(LA.BASE_ENV, raising=False)
    monkeypatch.delenv("GROWTHNOW_LEAD", raising=False)
    root = project(tmp_path)
    put(root, LA.INBOX, {"items": [{"id": "IB-0001", "status": "回答済", "answered_by": "対話", "answer": "A"}]})
    never = lambda root, cmd: pytest.fail("読み直さない")
    assert LA.verify(root, run=never) == []
    monkeypatch.setenv("GROWTHNOW_LEAD", "1")
    monkeypatch.setenv(LA.ANSWERS_ENV, json.dumps({"IB-0001": ["対話", "A"]}))
    assert LA.verify(root, run=never) == []
    monkeypatch.setenv(LA.ANSWERS_ENV, json.dumps({"IB-0001": ["対話", "B"]}))
    assert "IB-0001" in "\n".join(LA.verify(root, run=never))


def test_決定の記録は人を待つファイル():
    assert "docs/00-project/decisions.yaml" in TABLE["merge_always_wait_paths"]
