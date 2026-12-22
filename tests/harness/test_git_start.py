"""汎用版の側の「始める前に main の最新を取り込む」（インフラ・ルートの Skill、管理コマンドの知らせ、同期の PR の案内）。"""
from __future__ import annotations

import pathlib
import subprocess

import harness_lib as hl
import sync_projects

ROOT = pathlib.Path(__file__).resolve().parents[2]


def test_アプリとインフラで同じ中身を配る():
    for rel in (".claude/rules/git-start.md", ".claude/hooks/check_fresh.py"):
        assert (ROOT / "payload" / rel).read_bytes() == (ROOT / "payload-infra" / rel).read_bytes(), rel
    assert "check_fresh.py" in (ROOT / "payload-infra/.claude/settings.json").read_text(encoding="utf-8")


def test_インフラとルートのSkillに始める前の段がある():
    for rel, word in (("payload-infra/.claude/skills/infra-team/SKILL.md", "git-start.md"),
                      ("payload-infra/.claude/HARNESS.md", "git-start.md"),
                      (".claude/skills/new-project/SKILL.md", "git fetch origin"),
                      (".claude/skills/sync-projects/SKILL.md", "git fetch origin"),
                      ("CLAUDE.md", "git pull --ff-only origin main")):
        assert word in (ROOT / rel).read_text(encoding="utf-8"), rel


def test_HARNESSを読み込んでいない案件には同期のPRで案内する(tmp_path):
    assert "@.claude/HARNESS.md" in sync_projects.import_note(tmp_path)
    md = tmp_path / "CLAUDE.md"
    md.write_text("# 案件\n決まりは `@.claude/HARNESS.md` にある\n", encoding="utf-8")
    assert sync_projects.import_note(tmp_path)
    md.write_text("# 案件\n\n@.claude/HARNESS.md\n", encoding="utf-8")
    assert sync_projects.import_note(tmp_path) == ""


def test_手元の汎用版が遅れていたら道具が知らせる(tmp_path, monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)

    def git(cwd, *a):
        subprocess.run(["git", *a], cwd=cwd, capture_output=True, text=True, check=True)

    origin, mine, other = tmp_path / "origin.git", tmp_path / "mine", tmp_path / "other"
    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(tmp_path, "clone", "-q", str(origin), str(other))
    git(other, "commit", "-q", "--allow-empty", "-m", "1")
    git(other, "push", "-q", "origin", "HEAD:main")
    git(tmp_path, "clone", "-q", str(origin), str(mine))
    assert hl.stale_warning(mine) == ""
    git(other, "commit", "-q", "--allow-empty", "-m", "2")
    git(other, "push", "-q", "origin", "HEAD:main")
    assert "1 コミット遅れている" in hl.stale_warning(mine)
    assert hl.stale_warning(tmp_path) == ""


def test_人が起動するSkillを足したら始める前の段を書く():
    """足した Skill の書き漏れを汎用版の CI で止める（案件が自分で足す Skill は見ないので、配る側のテストには入れない）。"""
    for payload in ("payload", "payload-infra"):
        for f in sorted((ROOT / payload / ".claude/skills").glob("*/SKILL.md")):
            text = f.read_text(encoding="utf-8")
            if "disable-model-invocation: true" in text:
                assert "git-start.md" in text, f.relative_to(ROOT).as_posix()
