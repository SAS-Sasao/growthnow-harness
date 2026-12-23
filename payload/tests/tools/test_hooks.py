"""hooks が、担当ごとの書き込みの範囲と守るパスを止めることを確かめる（入力の JSON は公式ドキュメントの形）。"""
import json
import pathlib
import subprocess
import sys

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOOKS = ROOT / ".claude/hooks"


def poc_project(root):
    """main に deploy: poc が入った案件（反映の守りは origin/main の版も読む）。"""
    (root / "project.yaml").write_text("run:\n  deploy: poc\n", encoding="utf-8")
    for a in (["init", "-q"], ["add", "project.yaml"], ["commit", "-qm", "x"], ["remote", "add", "origin", "https://github.com/example/app.git"],
              ["update-ref", "-m", "fetch origin: storing head", "refs/remotes/origin/main", "HEAD"]):
        subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a],
                       check=True, capture_output=True)


def run(script, payload, env=None):
    import os
    e = dict(os.environ, CLAUDE_PROJECT_DIR=str(ROOT))
    e.pop("GROWTHNOW_LOOP", None)
    e.pop("GROWTHNOW_LEAD", None)
    e.update(env or {})
    p = subprocess.run([sys.executable, str(HOOKS / script)], input=json.dumps(payload), capture_output=True, text=True, env=e)
    return json.loads(p.stdout) if p.stdout.strip() else {}


def write(agent, path, env=None):
    out = run("guard_write.py", {"hook_event_name": "PreToolUse", "tool_name": "Write", "agent_type": agent,
                                 "tool_input": {"file_path": str(ROOT / path), "content": "x"}}, env)
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def bash(agent, cmd, env=None):
    out = run("guard_bash.py", {"hook_event_name": "PreToolUse", "tool_name": "Bash", "agent_type": agent,
                                "tool_input": {"command": cmd}}, env)
    return (out.get("hookSpecificOutput") or {}).get("permissionDecision", "allow")


def test_担当は書いてよい場所だけ書ける():
    assert write("req-elicitor", "docs/01-requirements/00-input/rfp-items.yaml") == "allow"
    assert write("biz-analyst", "docs/00-project/decisions.yaml") == "allow"
    assert write("req-elicitor", "specs/features/main/a.feature") == "deny"
    assert write("spec-writer", "specs/features/main/a.feature") == "allow"
    assert write("req-reviewer", "docs/01-requirements/x.yaml") == "deny"


def test_マイグレの担当は自分の原本だけ書ける():
    for path in ("docs/01-requirements/00-input/legacy-assets.yaml", "docs/01-requirements/00-input/legacy-spec.yaml",
                 "docs/00-project/legacy-changes.yaml", "docs/01-requirements/shared/candidates/legacy-analyst.yaml"):
        assert write("legacy-analyst", path) == "allow", path
    for path in ("docs/01-requirements/03-system/traceability.yaml", "docs/02-design/08-migration/incompatibilities.yaml",
                 "docs/02-design/08-migration/conversion.yaml", "docs/01-requirements/00-input/legacy-assets.yaml"):
        assert write("migration-mapper", path) == "allow", path
    for agent in ("legacy-analyst", "migration-mapper"):
        assert write(agent, "docs/01-requirements/00-input/legacy-coverage.yaml") == "deny"   # 率は道具だけが書く
        for path in ("specs/features/main/a.feature", "project.yaml", "docs/01-requirements/shared/inquiries.yaml", "src/app/order.py"):
            assert write(agent, path) == "deny", (agent, path)


def test_実装は仕様とテストを書き換えられない():
    assert write("implementer", "src/app/order.py") == "allow"
    assert write("implementer", "specs/design/main/rules/rl-01.yaml") == "deny"
    assert write("implementer", "tests/unit/test_x.py") == "deny"
    assert write("implementer", "tests/unit/internal/test_y.py") == "allow"


def test_生成物は誰も書けない():
    assert write("", "db/schema.sql") == "deny"
    assert write("data-architect", "db/migrations/0001.sql") == "deny"


def test_人のセッションは絞らないがループのオーケストレーターは書けない():
    assert write("", "src/app/order.py") == "allow"
    assert write("", "src/app/order.py", {"GROWTHNOW_LOOP": "1"}) == "deny"
    assert write("", ".claude/state/note.md", {"GROWTHNOW_LOOP": "1"}) == "allow"
    assert write("", "docs/00-project/runs/20261219-1830-build.yaml", {"GROWTHNOW_LOOP": "1"}) == "allow"


def test_確定したテストは_test_writer_も書けない(tmp_path):
    lock = ROOT / ".claude/state/tests-locked"
    lock.parent.mkdir(parents=True, exist_ok=True)
    existed = lock.exists()
    lock.touch()
    try:
        assert write("test-writer", "tests/unit/test_x.py") == "deny"
    finally:
        if not existed:
            lock.unlink()
    assert write("test-writer", "tests/unit/test_x.py") == "allow"


def test_Bash_の守り():
    assert bash("", "git push --force origin main") == "deny"
    assert bash("", "git tag req/v1") == "deny"
    for cmd in ("git tag --list 'spec/v*' --sort=-v:refname", "git tag -l \"req/v*\" | tail -1", "git tag -n5 spec/v1",
                "git tag --contains HEAD 'spec/v*' 2>/dev/null"):
        assert bash("", cmd) != "deny", cmd
    for cmd in ("git tag -a spec/v2 -m x", "git tag spec/v2 --sort=-v:refname", "git tag -l; git tag spec/v2",
                "git tag -d spec/v1", "git tag --list 'spec/v*' | xargs git tag -d", "git tag --sort=refname `echo spec/v2`",
                "git tag --sort=refname $(echo spec/v2)", "git tag -l $(git tag spec/v2)"):
        assert bash("", cmd) == "deny", cmd
    assert bash("", "cat .env") == "deny"
    assert bash("implementer", "sed -i 's/a/b/' specs/features/main/a.feature") == "deny"
    assert bash("implementer", "echo x > tests/unit/test_x.py") == "deny"
    assert bash("implementer", "uv run pytest -q tests/unit 2>&1 | tail -5") == "allow"
    # 担当は Bash でも書いてよい場所と .claude/state/tmp/ にしか書かない（/tmp や out/ に置かない）
    assert bash("spec-writer", "uv run python tools/spec_check.py > /tmp/r.txt") == "deny"
    assert bash("spec-writer", "uv run python tools/spec_check.py > .claude/state/tmp/r.txt") == "allow"
    assert bash("biz-analyst", "echo x > src/app/x.py") == "deny"
    assert bash("biz-analyst", "uv run python tools/spec_check.py 2>&1 | tail -3") == "allow"
    assert bash("", "echo x > db/schema.sql") == "deny"


def test_技術選定と環境と_PoC_の書き込みの範囲():
    assert write("system-architect", "docs/01-requirements/03-system/tech-stack.yaml") == "allow"
    assert write("system-architect", "docs/02-design/00-architecture/tech-stack.yaml") == "allow"
    assert write("env-engineer", "compose.yaml") == "allow"
    assert write("env-engineer", ".devcontainer/devcontainer.json") == "allow"
    assert write("env-engineer", "docker/app/Dockerfile") == "allow"
    assert write("env-engineer", "src/app/main.py") == "deny"
    assert write("poc-builder", "poc/app/page.tsx") == "allow"
    assert write("poc-builder", "src/app/main.py") == "deny"
    assert write("poc-builder", "specs/features/main/a.feature") == "deny"
    assert write("implementer", "poc/app/page.tsx") == "deny"


def test_クラウドへの反映と_main_への_push_は手元で止める(tmp_path):
    poc_project(tmp_path)
    assert bash("", "git push origin main") == "deny"
    assert bash("", "git push origin HEAD:main") == "deny"
    assert bash("", "git push origin req/2026-12-19-main-flow") == "allow"
    assert bash("", "git push -u origin design/2026-12-19-x") == "allow"
    assert bash("", "terraform apply -auto-approve") == "deny"
    assert bash("", "terraform -chdir=envs/poc destroy") == "deny"
    assert bash("", "terraform plan -out tfplan") == "allow"
    assert bash("", "npx vercel deploy --prod") == "deny"
    assert bash("", "npx vercel deploy") == "deny"                                   # ひな形のモードは local
    assert bash("", "npx vercel deploy", {"CLAUDE_PROJECT_DIR": str(tmp_path)}) == "allow"       # poc は出す先への反映を止めない
    assert bash("", "neonctl branches delete poc-1") == "deny"


def test_任意のコマンドが走る形の_fetch_と_pull_は止める():
    for cmd in ("git fetch --upload-pack='touch x' origin", "git fetch --upl=x /tmp/r", "git pull --ff-only --upload-pack x origin main",
                "git fetch -u origin", "git pull -qu origin main", "git fetch --receive-pack=x origin", "git fetch --config a=b origin",
                "git -c core.sshCommand=x fetch origin", "git -C ../app -c a=b pull", "git --config-env=a=B fetch",
                "git status && git fetch --upload-pack=x origin", "git fetch origin 2>&1 --upload-pack=x"):
        assert bash("", cmd) == "deny", cmd
    for cmd in ("git fetch origin", "git pull --ff-only origin main", "git fetch -q origin main", "git fetch --prune origin",
                "git -C ../app fetch origin", "git pull --ff-only; ls -u", "git fetch origin && git push -u origin feat/x",
                "git -c user.name=t commit -m x", "git commit -m 'git fetch --upload-pack を止める'", "git merge origin/main"):
        assert bash("", cmd) == "allow", cmd


def test_伏せ字():
    out = run("mask_mcp.py", {"hook_event_name": "PostToolUse", "tool_name": "mcp__slack__read",
                              "tool_response": {"messages": [{"text": "連絡は a.b@example.com か 03-1234-5678 へ"}]}})
    masked = out["hookSpecificOutput"]["updatedToolOutput"]["messages"][0]["text"]
    assert "[メール]" in masked and "[電話]" in masked and "example.com" not in masked


def test_セッションの始まりに_案件の型と種別とデータ移行の印を出す(tmp_path):
    (tmp_path / "project.yaml").write_text("project:\n  project_type: migration\n  data_migration: 無\n", encoding="utf-8")
    out = run("session_start.py", {"hook_event_name": "SessionStart", "cwd": str(tmp_path)}, {"CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert "案件の型: migration（種別: マイグレ / データ移行: 無）" in json.dumps(out, ensure_ascii=False)
    (tmp_path / "project.yaml").write_text("project:\n  project_type: standard\n", encoding="utf-8")   # 書かなければ有
    out = run("session_start.py", {"hook_event_name": "SessionStart", "cwd": str(tmp_path)}, {"CLAUDE_PROJECT_DIR": str(tmp_path)})
    assert "（種別: スクラッチ / データ移行: 有）" in json.dumps(out, ensure_ascii=False)
