"""汎用版の管理コマンド（new_project・sync_projects）のテスト。gh は呼ばない（--local・--path）。"""
from __future__ import annotations

import hashlib
import json
import pathlib
import subprocess
import sys
import textwrap

import pytest
import yaml

import harness_lib as hl
import new_project
import sync_projects

MANIFEST = textwrap.dedent("""\
    version: 0.1.0
    topic: test-project
    payloads:
      app:
        dir: payload
        sync:
          - .claude/agents/**
          - tools/**
        template:
          - CLAUDE.md
          - docs/**
          - uv.lock
""")


@pytest.fixture(autouse=True)
def git_identity(monkeypatch):
    for k, v in {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid",
                 "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}.items():
        monkeypatch.setenv(k, v)


def write(base: pathlib.Path, rel: str, text: str) -> None:
    p = base / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


@pytest.fixture
def harness(tmp_path):
    h = tmp_path / "harness"
    write(h, "harness.yaml", MANIFEST)
    write(h, "payload/.claude/agents/a.md", "agent a v1\n")
    write(h, "payload/.claude/agents/b.md", "agent b v1\n")
    write(h, "payload/tools/check.py", "print('v1')\n")
    write(h, "payload/tools/old.py", "old\n")
    write(h, "payload/CLAUDE.md", "# {{PROJECT_NAME}}\nrepo: {{REPO}}\n{{UNKNOWN}}\n")
    write(h, "payload/docs/README.md", "{{REPO_NAME}} の文書\n")
    write(h, "payload/uv.lock", "keep {{PROJECT_NAME}}\n")
    write(h, "payload/notes.txt", "配らない\n")
    return h


def create(harness: pathlib.Path, tmp_path: pathlib.Path) -> pathlib.Path:
    rc = new_project.main(["--harness", str(harness), "--repo", "me/foo-app", "--dest", str(tmp_path / "work"),
                           "--var", "PROJECT_NAME=試しの案件", "--local"])
    assert rc == 0
    return tmp_path / "work" / "foo-app"


def git(project: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", *args], cwd=project, capture_output=True, text=True, check=True).stdout.strip()


def test_分類はsyncが勝ち対象外は配らない(harness):
    m = hl.load_manifest(harness)
    files = hl.classify(harness / "payload", m["payloads"]["app"])
    assert ".claude/agents/a.md" in files["sync"]
    assert "CLAUDE.md" in files["template"] and "docs/README.md" in files["template"]
    assert files["ignored"] == ["notes.txt"]
    assert hl.match_any("a/b/c.md", ["a/**"]) and not hl.match_any("ab/c.md", ["a/**"])
    assert hl.match_any("x.md", ["**/*.md"]) and hl.match_any("d/x.md", ["**/*.md"])


def test_作るとtemplateは置き換えlockはsyncだけ(harness, tmp_path, capsys):
    p = create(harness, tmp_path)
    assert (p / "CLAUDE.md").read_text(encoding="utf-8") == "# 試しの案件\nrepo: me/foo-app\n{{UNKNOWN}}\n"
    assert (p / "docs/README.md").read_text(encoding="utf-8") == "foo-app の文書\n"
    assert (p / "uv.lock").read_text(encoding="utf-8") == "keep {{PROJECT_NAME}}\n"
    assert not (p / "notes.txt").exists()
    lock = hl.read_lock(p)
    assert lock["harness_version"] == "0.1.0" and lock["payload"] == "app"
    assert lock["harness_commit"] == "unknown"
    assert set(lock["files"]) == {".claude/agents/a.md", ".claude/agents/b.md", "tools/check.py", "tools/old.py"}
    assert lock["files"]["tools/check.py"] == hl.sha256(p / "tools/check.py")
    assert "chore: 汎用版 0.1.0（unknown）から作る" in git(p, "log", "-1", "--format=%B")
    assert git(p, "status", "--porcelain") == ""
    assert "UNKNOWN" in capsys.readouterr().out


def test_dry_runは何も作らない(harness, tmp_path, capsys):
    rc = new_project.main(["--harness", str(harness), "--repo", "me/foo-app", "--dest", str(tmp_path / "work"),
                           "--local", "--dry-run"])
    assert rc == 0
    assert not (tmp_path / "work").exists()
    assert "配らない" in capsys.readouterr().out


def test_置き場所が空でなければ止まる(harness, tmp_path):
    write(tmp_path, "work/foo-app/x.txt", "x")
    rc = new_project.main(["--harness", str(harness), "--repo", "me/foo-app", "--dest", str(tmp_path / "work"), "--local"])
    assert rc == 1


def test_同期は上書き追加削除衝突をわけtemplateに触らない(harness, tmp_path):
    p = create(harness, tmp_path)
    # 案件の側: b を変え、CLAUDE.md（template）も変える
    write(p, ".claude/agents/b.md", "agent b 案件で直した\n")
    write(p, "CLAUDE.md", "# 案件で書いた\n")
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "案件の変更")
    # 汎用版の側: a・b を更新、old を消す、new を足す、CLAUDE.md の雛形も変える
    write(harness, "payload/.claude/agents/a.md", "agent a v2\n")
    write(harness, "payload/.claude/agents/b.md", "agent b v2\n")
    (harness / "payload/tools/old.py").unlink()
    write(harness, "payload/tools/new.py", "new\n")
    write(harness, "payload/CLAUDE.md", "# 雛形 v2\n")
    write(harness, "harness.yaml", MANIFEST.replace("0.1.0", "0.2.0"))

    plan = sync_projects.compute(harness, p)
    a = plan["actions"]
    assert a["update"] == [".claude/agents/a.md"]
    assert a["add"] == ["tools/new.py"]
    assert a["delete"] == ["tools/old.py"]
    assert a["conflict"] == [(".claude/agents/b.md", "案件で変えた")]
    assert a["same"] == ["tools/check.py"]

    rc = sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"])
    assert rc == 0
    assert git(p, "branch", "--show-current") == "chore/harness-sync-0.2.0-unknown"
    assert (p / ".claude/agents/a.md").read_text(encoding="utf-8") == "agent a v2\n"
    assert (p / ".claude/agents/b.md").read_text(encoding="utf-8") == "agent b 案件で直した\n"
    assert (p / ".harness/conflicts/.claude/agents/b.md").read_text(encoding="utf-8") == "agent b v2\n"
    assert (p / "tools/new.py").exists() and not (p / "tools/old.py").exists()
    assert (p / "CLAUDE.md").read_text(encoding="utf-8") == "# 案件で書いた\n"
    lock = hl.read_lock(p)
    assert lock["harness_version"] == "0.2.0"
    assert lock["files"][".claude/agents/a.md"] == hl.sha256(harness / "payload/.claude/agents/a.md")
    # 衝突したファイルは base を据え置く（汎用版 v1 の sha のまま）
    assert lock["files"][".claude/agents/b.md"] != hl.sha256(harness / "payload/.claude/agents/b.md")
    assert "tools/old.py" not in lock["files"] and "tools/new.py" in lock["files"]
    assert git(p, "status", "--porcelain") == ""
    assert "汎用版 0.1.0 → 0.2.0 に同期" in git(p, "log", "-1", "--format=%B")


def test_衝突を手で解いたら次の同期は上書きできる(harness, tmp_path):
    p = create(harness, tmp_path)
    write(p, ".claude/agents/b.md", "案件で直した\n")
    write(harness, "payload/.claude/agents/b.md", "agent b v2\n")
    sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"])
    # 人が汎用版の版を取り込み、conflicts を消した
    write(p, ".claude/agents/b.md", "agent b v2\n")
    import shutil
    shutil.rmtree(p / ".harness/conflicts")
    plan = sync_projects.compute(harness, p)
    assert plan["actions"]["conflict"] == []
    assert ".claude/agents/b.md" in plan["actions"]["same"]


def test_変わっていなければブランチを作らない(harness, tmp_path):
    p = create(harness, tmp_path)
    rc = sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"])
    assert rc == 0
    assert git(p, "branch", "--show-current") == "main"


def test_dry_runは書かない(harness, tmp_path, capsys):
    p = create(harness, tmp_path)
    write(harness, "payload/.claude/agents/a.md", "agent a v2\n")
    rc = sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"])
    assert rc == 0
    assert (p / ".claude/agents/a.md").read_text(encoding="utf-8") == "agent a v1\n"
    assert "上書き 1" in capsys.readouterr().out
    assert yaml.safe_load((p / hl.LOCK).read_text(encoding="utf-8"))["harness_version"] == "0.1.0"


def test_同期で入らないものを案内する(harness, tmp_path, capsys):
    p = create(harness, tmp_path)
    write(harness, "harness.yaml", MANIFEST.replace("- tools/**", "- tools/**\n      - .claude/skills/**"))
    write(harness, "payload/.claude/skills/lead/SKILL.md", "lead\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "同期で入らないもの" in out and "lead-policy.yaml @" in out and "@.claude/HARNESS.md" in out and "lead/records" in out
    write(p, ".github/CODEOWNERS", "/docs/00-project/lead-policy.yaml @pm\n")
    write(p, "docs/00-project/lead-policy.yaml", "ops: {}\n")
    write(p, "CLAUDE.md", "@.claude/HARNESS.md\n")
    write(p, ".claude/skills/lead/SKILL.md", "lead\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"]) == 0
    assert "同期で入らないもの" not in capsys.readouterr().out


def test_物理名の決まりが入る同期は_直すか残す理由を案内する(harness, tmp_path, capsys):
    write(harness, "harness.yaml", MANIFEST.replace("- tools/**", "- tools/**\n      - templates/**"))
    write(harness, "payload/templates/standards/data.yaml", "naming: {}\n")
    p = create(harness, tmp_path)
    write(p, "specs/design/sales/entities/EN-001.yaml", "id: EN-001\ntable: orders\n")
    write(harness, "payload/templates/standards/data.yaml", "naming:\n  table:\n    reserved_words: [order]\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"]) == 0
    out = capsys.readouterr().out
    assert "D11（物理名）" in out and "残す理由" in out
    write(p, "templates/standards/data.yaml", "naming:\n  table:\n    reserved_words: []\n")   # もう入っている案件には出さない
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"]) == 0
    assert "D11（物理名）" not in capsys.readouterr().out


def test_確定の一覧が入る同期は_今あるテストの一覧を人が作るように案内する(harness, tmp_path, capsys):
    p = create(harness, tmp_path)
    write(harness, "payload/tools/test_lock.py", 'LOCKS = "docs/00-project/test-locks"\n')
    args = ["--harness", str(harness), "--path", str(p), "--dry-run"]
    assert sync_projects.main(args) == 0
    assert "テストの確定の一覧" not in capsys.readouterr().out          # テストがまだ無い案件には出さない
    write(p, "tests/unit/test_a.py", "def test_UT_001_x():\n    pass\n")
    assert sync_projects.main(args) == 0
    out = capsys.readouterr().out
    assert "テストの確定の一覧" in out and "test_lock.py lock --feature" in out
    write(p, "docs/00-project/test-locks/a.json", "{}")            # もう一覧がある案件には出さない
    assert sync_projects.main(args) == 0
    assert "テストの確定の一覧" not in capsys.readouterr().out


def test_同期が汎用版の_conftest_を直したら_確定の一覧の指紋も直す(harness, tmp_path, capsys):
    """tests/conftest.py は汎用版が持つので、同期で変わる。一覧と食い違ったままにしない。案件が書き換えた分は直さない。"""
    real = (pathlib.Path(__file__).resolve().parents[2] / "payload/tools/test_lock.py").read_text(encoding="utf-8")
    write(harness, "harness.yaml", MANIFEST.replace("      - tools/**\n", "      - tools/**\n      - tests/conftest.py\n"))
    write(harness, "payload/tools/test_lock.py", real)
    write(harness, "payload/tests/conftest.py", "# v1\n")
    p = create(harness, tmp_path)
    write(p, "tests/unit/test_a.py", "def test_UT_001_x():\n    pass\n")
    subprocess.run([sys.executable, str(p / "tools/test_lock.py"), "--root", str(p), "lock", "--feature", "a"],
                   check=True, capture_output=True)
    lock_path = p / "docs/00-project/test-locks/a.json"
    before = json.loads(lock_path.read_text(encoding="utf-8"))["files"]
    subprocess.run(["git", "-C", str(p), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(p), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-qm", "lock"], check=True)
    base = subprocess.run(["git", "-C", str(p), "rev-parse", "HEAD"], check=True, capture_output=True, text=True).stdout.strip()
    write(harness, "payload/tests/conftest.py", "# v2\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    after = json.loads(lock_path.read_text(encoding="utf-8"))["files"]
    assert after["tests/conftest.py"] != before["tests/conftest.py"]
    assert after["tests/unit/test_a.py"] == before["tests/unit/test_a.py"]
    check = [sys.executable, str(p / "tools/test_lock.py"), "--root", str(p), "check", "--base", base]
    assert subprocess.run(check).returncode == 0          # 同期の PR は CI の指紋の確かめも通る
    write(p, "tests/conftest.py", "# 書き換え\n")            # 汎用版の記録と違う中身は通さない
    d = json.loads(lock_path.read_text(encoding="utf-8"))
    d["files"]["tests/conftest.py"] = hashlib.sha256(b"# \xe6\x9b\xb8\xe3\x81\x8d\xe6\x8f\x9b\xe3\x81\x88\n").hexdigest()
    write(p, "docs/00-project/test-locks/a.json", json.dumps(d))
    assert subprocess.run(check).returncode == 1


FAKE_RENDER = """import pathlib, sys
assert sys.argv[1:] == ["--office-fit", "off"]
pathlib.Path("deliverables/a.html").write_text(pathlib.Path("tools/check.py").read_text(), encoding="utf-8")
"""


def with_deliverables(harness, tmp_path, monkeypatch, render: str) -> pathlib.Path:
    write(harness, "payload/tools/render.py", render)
    p = create(harness, tmp_path)
    write(p, "deliverables/a.html", "print('v1')\n")
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "成果物")
    monkeypatch.setattr(sync_projects, "RENDER", [sys.executable, *sync_projects.RENDER[3:]])
    return p


def test_道具が変わったら成果物を作り直して別のコミットにする(harness, tmp_path, capsys, monkeypatch):
    p = with_deliverables(harness, tmp_path, monkeypatch, FAKE_RENDER)
    write(harness, "payload/tools/check.py", "print('v2')\n")
    sync_projects.main(["--harness", str(harness), "--path", str(p), "--dry-run"])
    assert "render.py --office-fit off" in capsys.readouterr().out
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    assert (p / "deliverables/a.html").read_text(encoding="utf-8") == "print('v2')\n"
    assert git(p, "status", "--porcelain") == ""
    assert "成果物の作り直し" in git(p, "log", "-1", "--format=%B")
    assert git(p, "show", "--name-only", "--format=", "HEAD") == "deliverables/a.html"
    assert "1 ファイルを別のコミット" in capsys.readouterr().out


def test_崩れのエラーがあっても書けた成果物はコミットしてエラーを出す(harness, tmp_path, capsys, monkeypatch):
    render = FAKE_RENDER + "print('render: deliverables/ に 1 文書を書いた')\nprint('  エラー: DOC-R02: スライドの崩れ 2 件')\nsys.exit(1)\n"
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "1 ファイルを別のコミット" in out and "- エラー: DOC-R02: スライドの崩れ 2 件" in out
    assert git(p, "status", "--porcelain") == ""


def test_作り直せなければ同期は進めて手の手順を出す(harness, tmp_path, capsys, monkeypatch):
    p = with_deliverables(harness, tmp_path, monkeypatch, "raise SystemExit('依存が無い')\n")
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "自動で作り直せなかった" in out and "依存が無い" in out and "git add -A deliverables" in out
    assert "に同期" in git(p, "log", "-1", "--format=%B")


def test_置き場所を移したら件数と人がすることを_PR_の本文に出す(harness, tmp_path, capsys, monkeypatch):
    render = FAKE_RENDER + ("pathlib.Path('deliverables/_移動の記録.yaml').write_text("
                            "'items:\\n- {status: 済, moves: [{from: a, to: b}]}\\n', encoding='utf-8')\n")
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    monkeypatch.setattr(sync_projects, "REFS", [sys.executable, "-c", "print('前のパスを指している所: 0 件')"])
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "1 件を移した" in out and "前のパスを指している所: 0 件" in out and "人がすること" in out
    assert "工程 → 段 → 文書" in out   # 設計とテストは段のフォルダを挟む（独立レビュー 8）
    assert git(p, "status", "--porcelain") == ""


MOVE_ONLY = """import pathlib
out = pathlib.Path("deliverables")
if (out / "a.html").is_file():
    (out / "x").mkdir(exist_ok=True)
    (out / "a.html").rename(out / "x/a.html")
    (out / "_移動の記録.yaml").write_text("items:\\n- {status: 済, moves: [{from: a.html, to: x/a.html}]}\\n", encoding="utf-8")
    print("deliverable_paths: 1 件を移した")
else:
    print("deliverable_paths: 0 件を移した")
"""


def test_置き場所を移すのは作り直しの前の別のコミットにし_Git_の移動として残す(harness, tmp_path, capsys, monkeypatch):
    """移すのと作り直すのを 1 つのコミットにすると、中身が大きく変わったファイルが削除と追加になり git log --follow が切れる（独立レビュー 4）。"""
    render = ("import pathlib, sys\nassert sys.argv[1:] == ['--office-fit', 'off']\n"
              "p = pathlib.Path('deliverables/x/a.html'); p.write_text('作り直した中身 ' * 50, encoding='utf-8')\n")
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    write(p, "deliverables/a.html", "前の中身 " * 50)
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "前の中身")
    monkeypatch.setattr(sync_projects, "MIGRATE", [sys.executable, "-c", MOVE_ONLY])
    monkeypatch.setattr(sync_projects, "REFS", [sys.executable, "-c", "print('前のパスを指している所: 0 件')"])
    write(harness, "payload/tools/check.py", "print('v2')\n")
    write(harness, "payload/tools/deliverable_paths.py", "# 移す道具（MIGRATE で差し替える）\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    subjects = git(p, "log", "-3", "--format=%s").splitlines()
    assert "置き場所を移す" in subjects[1] and "作り直し" in subjects[0], subjects
    moved = git(p, "show", "-M100%", "--name-status", "--format=", "HEAD~1").splitlines()
    assert any(x.startswith("R100") and x.endswith("deliverables/x/a.html") for x in moved), moved
    assert git(p, "show", "--name-only", "--format=", "HEAD").splitlines() == ["deliverables/x/a.html"]
    assert git(p, "status", "--porcelain") == ""


def moved_case(harness, tmp_path, monkeypatch, render: str, refs: str, migrate: str = MOVE_ONLY) -> pathlib.Path:
    """作り直しの前に置き場所を移すコミットができる案件。"""
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    monkeypatch.setattr(sync_projects, "MIGRATE", [sys.executable, "-c", migrate])
    monkeypatch.setattr(sync_projects, "REFS", [sys.executable, "-c", refs])
    write(harness, "payload/tools/check.py", "print('v2')\n")
    write(harness, "payload/tools/deliverable_paths.py", "# 移す道具（MIGRATE で差し替える）\n")
    return p


LEFT_HEAD = "前の構成のフォルダに、移さないファイルが残っている（目録の文書でないもの）"
RENDER_X = "import pathlib\npathlib.Path('deliverables/x/a.html').write_text('v2', encoding='utf-8')\n"


def test_残ったファイルの案内は_作り直しの後の実際と合う(harness, tmp_path, capsys, monkeypatch):
    """移した直後の一覧には、この後の作り直しで消える古い生成物が混ざり、件数でも切れる。本文には作り直しの後の一覧だけを出す。"""
    left = [f"30-design/人の表_{i}.xlsx" for i in range(1, 41)] + ["10-pm/_review/メモ.txt"]
    refs = (f"print('{LEFT_HEAD}: 42 件')\nprint('  - deliverables/10-pm/DOC-P01_古い生成物.html')\nprint('  - ほか 41 件')\n"
            "print('前の工程のフォルダを指している所（書き換えない。人が直す）: 1 件')\nprint('  - docs/x.md:3: 10-pm/')\n")
    render = RENDER_X + ("print('  警告: 道具が作った物ではないので残したファイル 40 件（要らなければ人が消す）')\n"
                         f"for x in {left[:40]!r}: print('    - deliverables/' + x)\n"
                         f"print('  警告: {LEFT_HEAD} 2 件')\nfor x in {[left[0], left[40]]!r}: print('    - deliverables/' + x)\nprint('  図: 1 枚')\n")
    p = moved_case(harness, tmp_path, monkeypatch, render, refs)
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "古い生成物.html" not in out and "ほか 41 件" not in out
    assert "docs/x.md:3: 10-pm/" in out                       # 人が直す所の一覧は残す
    assert [out.count(f"`deliverables/{x}`") for x in left] == [1] * 41
    assert "41 件" in out.split("### 人が置いたファイルを残した")[1]
    src = (pathlib.Path(__file__).resolve().parents[2] / "payload/tools/deliverable_paths.py").read_text(encoding="utf-8")
    assert f'LEFTOVERS_HEAD = "{sync_projects.LEFT_HEAD}' in src   # 読む側と書く側の文がずれない


@pytest.mark.parametrize("n", [3, 230])
def test_作り直しで消した古い生成物は_全部の名前を_PR_の本文に出す(harness, tmp_path, capsys, monkeypatch, n):
    """消した物に人の控えが混ざっていても、PR の差分を見なければ気づけなかった（#118 の再レビュー 1）。長いときは件数と、見るための命令を出す。"""
    names = [f"30-設計/古い_{i}.xlsx" for i in range(1, n + 1)]
    write(harness, "payload/tools/check.py", "print('v1')\n")
    render = FAKE_RENDER + ("for p in pathlib.Path('deliverables').rglob('古い_*'): p.unlink()\n"
                            f"print('  {sync_projects.GONE_HEAD} {n} 件')\nfor x in {names!r}: print('    - deliverables/' + x)\nprint('  図: 1 枚')\n")
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    for x in names:
        write(p, f"deliverables/{x}", x)
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "前の生成物")
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    note = capsys.readouterr().out.split("### 古い生成物を消した")[1]
    shown = [x for x in names if f"- `deliverables/{x}`" in note]
    assert f"{n} 件" in note and shown == names[:sync_projects.GONE_MAX] and "図: 1 枚" not in note
    if n > sync_projects.GONE_MAX:
        command = next(x for x in note.split("`") if x.startswith("git ") and "show" in x)
        assert set(git(p, *command.split()[1:]).splitlines()) == {f"deliverables/{x}" for x in names}   # 書いた命令で全部出る
    back = next(x for x in note.split("`") if x.startswith("git checkout "))
    git(p, *back.replace("<パス>", f"deliverables/{names[0]}").split()[1:])                              # 書いた命令で戻る
    assert (p / f"deliverables/{names[0]}").read_text(encoding="utf-8") == names[0]
    src = (pathlib.Path(__file__).resolve().parents[2] / "payload/tools/made_files.py").read_text(encoding="utf-8")
    assert f'GONE_HEAD = "{sync_projects.GONE_HEAD}"' in src


def test_移した後に作り直せなくても_移した案内は本文に出す(harness, tmp_path, capsys, monkeypatch):
    p = moved_case(harness, tmp_path, monkeypatch, "raise SystemExit('依存が無い')\n", "print('前のパスを指している所: 0 件')")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "自動で作り直せなかった" in out and "成果物の置き場所を変えた" in out and "1 件を移した" in out


def test_移すだけのコミットに_作った物の記録の置き場所の直しも入る(harness, tmp_path, monkeypatch):
    """別々のコミットにすると、移すだけのコミットの時点で、道具の物が「人が置いた物」に見える。"""
    record = ".harness/made-files.txt"
    follow = MOVE_ONLY + f"p = pathlib.Path('{record}'); p.write_text(p.read_text().replace('  a.html', '  x/a.html'))\n"
    p = moved_case(harness, tmp_path, monkeypatch, RENDER_X, "print('前のパスを指している所: 0 件')", follow)
    write(p, record, "# 記録\n0123456789abcdef  a.html\n")
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "記録")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    assert "置き場所を移す" in git(p, "log", "-1", "--format=%s", "HEAD~1")
    assert git(p, "show", f"HEAD~1:{record}").endswith("  x/a.html")


def test_作り直しで残った人のファイルは_全部の名前を_PR_の本文に出す(harness, tmp_path, capsys, monkeypatch):
    """render.py の「道具が作った物ではないので残した」の一覧（tools/made_files.py）を、切らずに本文へ写す。"""
    names = [f"30-設計/人の見積_{i}.xlsx" for i in range(1, 61)] + ["構成のメモ.pdf"]
    listing = "".join(f"    - deliverables/{x}\n" for x in names)
    render = FAKE_RENDER + (f"print('  警告: 道具が作った物ではないので残したファイル {len(names)} 件（要らなければ人が消す）')\n"
                            f"print({listing!r}, end='')\nprint('  図: 1 枚')\n")
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    out = capsys.readouterr().out
    assert "人が置いたファイルを残した" in out and "61 件" in out
    assert [x for x in names if f"- `deliverables/{x}`" not in out] == []
    assert "図: 1 枚" not in out
    assert "ハーネス" not in out.split("### 人が置いたファイルを残した")[1].split("\n- ")[0]   # 案件の人が読む節に、社内の語を出さない
    src = (pathlib.Path(__file__).resolve().parents[2] / "payload/tools/made_files.py").read_text(encoding="utf-8")
    assert f'KEPT_HEAD = "{sync_projects.KEPT_HEAD}"' in src   # 読む側と書く側の文がずれない
    assert f'RECORD = "{sync_projects.MADE}"' in src


def test_作った物の記録も_作り直しと同じコミットに入れる(harness, tmp_path, monkeypatch):
    render = FAKE_RENDER + "pathlib.Path('.harness/made-files.txt').write_text('x', encoding='utf-8')\n"
    p = with_deliverables(harness, tmp_path, monkeypatch, render)
    write(harness, "payload/tools/check.py", "print('v2')\n")
    assert sync_projects.main(["--harness", str(harness), "--path", str(p), "--no-pr"]) == 0
    assert ".harness/made-files.txt" in git(p, "show", "--name-only", "--format=", "HEAD")
    assert git(p, "status", "--porcelain") == ""


def test_道具が変わらなければ作り直さない(harness, tmp_path, monkeypatch):
    p = with_deliverables(harness, tmp_path, monkeypatch, "raise SystemExit('回してはいけない')\n")
    write(harness, "payload/.claude/agents/a.md", "agent a v2\n")
    plan = sync_projects.compute(harness, p)
    assert not sync_projects.needs_render(plan, p)


# ---------------------------------------------------------------- 案件が目録を直している案件の同期（#106 の 3 回目のレビュー 3-1）
PAYLOAD = pathlib.Path(__file__).resolve().parents[2] / "payload"
UV = ["uv", "--project", str(PAYLOAD), "run", "python"]   # 案件の道具を、汎用版の payload の依存で回す
INFRA_08 = {   # 0.8 の置き場所 → 今の置き場所（インフラの文書は phase の工程へ。設計の工程は段のフォルダの下）
    "60-インフラ/DOC-I01_インフラ方針書": "20-要件定義/DOC-I01_インフラ方針書",
    "60-インフラ/DOC-I02_インフラ設計書": "30-設計/31-基本設計/DOC-I02_インフラ設計書",
    "60-インフラ/DOC-I11_環境一覧": "30-設計/31-基本設計/DOC-I11_環境一覧",
    "60-インフラ/DOC-I12_パラメータシート": "30-設計/31-基本設計/DOC-I12_パラメータシート",
}


def _infra_files(folder: str) -> list[str]:
    did, name = folder.rsplit("/", 1)[1].split("_", 1)
    return [f"{folder}/{did}_{name}.html", f"{folder}/_レビュー/DOC-P15_レビュー指摘表_{did}_{name}.xlsx"]


def test_案件が目録を直していると_同期は移さずに止めて案内し_衝突を解いてもう一度で正しい所へ移る(tmp_path, capsys, monkeypatch):
    import shutil
    h = tmp_path / "harness"
    write(h, "harness.yaml", MANIFEST.replace("- tools/**\n", "- tools/**\n      - docs/documents.yaml\n"))
    shutil.copytree(PAYLOAD / "tools", h / "payload/tools", ignore=shutil.ignore_patterns("__pycache__"))
    now = (PAYLOAD / "docs/documents.yaml").read_text(encoding="utf-8")
    old = yaml.safe_load(now)
    for k in ("by_phase", "subfolders"):   # 前の版の目録には段の表が無い
        old["legend"].pop(k)
    write(h, "payload/docs/documents.yaml", yaml.safe_dump(old, allow_unicode=True, sort_keys=False))
    write(h, "payload/CLAUDE.md", "# {{PROJECT_NAME}}\n")
    write(h, "payload/uv.lock", "\n")
    p = create(h, tmp_path)
    cat = p / "docs/documents.yaml"
    cat.write_text(cat.read_text(encoding="utf-8") + "# 案件で足した注記\n", encoding="utf-8")   # 案件が目録を直した
    for rel in [f for x in INFRA_08 for f in _infra_files(x)]:
        write(p, f"deliverables/{rel}", f"0.8 の中身: {rel}\n")
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "0.8 の成果物と目録の直し")
    before = {x.relative_to(p).as_posix() for x in (p / "deliverables").rglob("*") if x.is_file()}

    write(h, "payload/docs/documents.yaml", now)   # 汎用版は段の表を足した
    write(h, "payload/tools/_v2.py", "# 道具が変わった\n")
    monkeypatch.setattr(sync_projects, "MIGRATE", [*UV, "tools/deliverable_paths.py", "migrate"])
    monkeypatch.setattr(sync_projects, "RENDER", [*UV, "tools/render.py", "--office-fit", "off"])
    assert sync_projects.main(["--harness", str(h), "--path", str(p), "--no-pr"]) == 0
    body = capsys.readouterr().out
    assert "docs/documents.yaml" in body and (p / ".harness/conflicts/docs/documents.yaml").is_file()   # 目録は衝突として残る
    for x in ("目録の衝突を先に解いてから", ".harness/conflicts/docs/documents.yaml", "legend.by_phase", "tools/render.py"):
        assert x in body, body   # PR の本文に、解く所と打つ命令を出す
    now_files = {x.relative_to(p).as_posix() for x in (p / "deliverables").rglob("*") if x.is_file()}
    assert now_files == before, sorted(now_files ^ before)   # 1 件も移さず、作り直しも何も作らない
    assert not (p / "deliverables/90-その他").exists()

    shutil.copy2(p / ".harness/conflicts/docs/documents.yaml", cat)   # 人が衝突を解く（汎用版の目録を採る）
    git(p, "add", "-A")
    git(p, "commit", "-q", "-m", "目録の衝突を解いた")
    r = subprocess.run([*UV, "tools/deliverable_paths.py", "migrate"], cwd=p, capture_output=True, text=True)
    assert r.returncode == 0, r.stdout + r.stderr
    out = p / "deliverables"
    for old_dir, new_dir in INFRA_08.items():
        for rel in _infra_files(old_dir):
            assert (out / rel.replace(old_dir, new_dir, 1)).is_file(), (rel, r.stdout)
    assert not (out / "60-インフラ").exists() and not (out / "90-その他").exists()
