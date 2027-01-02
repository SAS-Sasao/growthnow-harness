"""実行の後に結果で見る守り（.claude/hooks/after_bash.py・tools/after_guard.py）の試験。仕様は specs/after_guard.yaml。

命令は仮の案件で本当に走らせ、settings.json に書いた hook の文をそのまま bash で起こす（配線の誤りもここで落ちる）。
見るのは 3 つ: どんな書き方で変えても次の命令の前に見つかる・正しい変更は止めない・戻せる。"""
from __future__ import annotations

import hashlib
import itertools
import json
import os
import pathlib
import re
import shutil
import statistics
import subprocess
import sys
import time

import hook_batch as H
import pytest
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/after_guard.yaml").read_text(encoding="utf-8"))
GO = yaml.safe_load((HERE / "specs/stack_guards.yaml").read_text(encoding="utf-8"))["techs"]["go"]
MODES = ("GROWTHNOW_LOOP", "GROWTHNOW_LEAD", "GROWTHNOW_LEAD_BASE")
T = "tests/unit/f1/test_a.py"
ODD = "tests/unit/f1/見本 の'値\"と\n改行.json"
LOCK = "docs/00-project/test-locks/f1.json"
DEF = "docs/02-design/00-architecture/build-definition.yaml"
RESTORE = "uv run python tools/after_guard.py restore"
ACCEPT = "uv run python tools/after_guard.py accept"
WHO = {"GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.invalid", "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.invalid"}


def env(root, mode="") -> dict:
    e = {k: v for k, v in os.environ.items() if k not in MODES and k != "CLAUDECODE" and not k.startswith("GIT_")}
    return e | WHO | {"CLAUDE_PROJECT_DIR": str(root), "GIT_CONFIG_GLOBAL": os.devnull} | ({mode: "1"} if mode else {})


def sh(root, cmd, check=True):
    p = subprocess.run(["bash", "-c", cmd], cwd=root, env=env(root), capture_output=True, text=True)
    assert not check or p.returncode == 0, (cmd, p.stdout, p.stderr)
    return p.stdout.strip()


def put(root, rel, text, run=False):
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")
    if run:
        p.chmod(0o755)


def tool(root, *args, mode="", code=0):
    p = subprocess.run([sys.executable, *args], cwd=root, env=env(root, mode), capture_output=True, text=True)
    assert p.returncode == code, p.stdout + p.stderr
    return p.stdout + p.stderr


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """試験を確定して main に入れた、作り方の定義のある案件。取り寄せ先（origin）は隣の bare。"""
    top = tmp_path_factory.mktemp("after")
    root, skip = top / "case", shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules", "*.xlsx", "*.pptx", "*.docx", "*.png")
    for d in (".claude/hooks", ".claude/agents", ".github", "tools"):
        shutil.copytree(ROOT / d, root / d, ignore=skip)
    shutil.copy2(ROOT / ".claude/settings.json", root / ".claude/settings.json")
    rights = "templates/standards/lead-authority.yaml"
    put(root, rights, (ROOT / rights).read_text(encoding="utf-8"))
    put(root, ".gitignore", ".claude/state/\n.claude/settings.local.json\n__pycache__/\nout/\nnode_modules/\n")
    put(root, ".harness/lock.yaml", "harness_version: 0.1.0\nharness_commit: aaa\nfiles:\n  tools/refs.py: 0\n")
    put(root, "pyproject.toml", "[project]\nname = \"x\"\ndependencies = []\n")
    for rel, text in GO["files"].items():
        put(root, rel, text, rel.startswith("script/gn/"))
    put(root, DEF, yaml.safe_dump(GO["definition"], allow_unicode=True, sort_keys=False))
    put(root, "src/app.py", "x = 1\n")
    put(root, T, "def test_UT001():\n    assert 1 == 0\n")
    put(root, ODD, "{}\n")
    put(root, "specs/unit/a.md", "v1\n")
    sh(root, "git init -q -b main . && git add -A && git commit -q -m one && git tag spec/v1")
    put(root, T, "def test_UT001():\n    assert 1 == 1\n")
    tool(root, "tools/stacks/stack.py", "compile")
    tool(root, "tools/test_lock.py", "lock", "--feature", "f1")
    sh(root, f"git add -A && git commit -q -m two && git clone -q --bare . {top}/origin.git && git remote add origin {top}/origin.git "
             "&& git fetch -q origin && git branch -q -u origin/main")
    return top


@pytest.fixture
def case(template, tmp_path):
    shutil.copytree(template / "case", tmp_path / "case", symlinks=True)
    shutil.copytree(template / "origin.git", tmp_path / "origin.git")
    (tmp_path / "s").mkdir()
    sh(tmp_path / "case", f"git remote set-url origin {tmp_path}/origin.git && git fetch -q origin")
    return tmp_path / "case"


# ---------------------------------------------------------------- 会話のまね
COUNT = itertools.count()
SETTINGS = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]
NONE = {"stop": None, "told": ""}


def fire(root, event, name, tool_input, agent="", mode="", cwd=None, use="", more=None) -> dict:
    """設定に書いた hook のうち、この守りの物を起こす。{stop: 止めた理由か None, told: 知らせ}。"""
    payload = {"hook_event_name": event, "tool_name": name, "tool_input": tool_input, "cwd": str(pathlib.Path(root) / (cwd or ".")), "tool_use_id": use,
               "session_id": "s", **({"agent_type": agent, "agent_id": agent} if agent else {}), **(more or {})}
    if event == "ConfigChange":
        payload["source"] = name
    found = [h["command"] for g in SETTINGS.get(event, []) if re.fullmatch(g.get("matcher") or ".*", name) for h in g["hooks"] if "after_bash" in h["command"]]
    assert len(found) == 1, (event, name, found)
    p = subprocess.run(["bash", "-c", found[0]], cwd=root, env=env(root, mode), input=json.dumps(payload), capture_output=True, text=True)
    if p.returncode == 2:
        assert not re.search("no such file|can't open", p.stderr, re.I)          # この文があると、終わりの hook は 2 でも通る（公式の説明）
        return {"stop": p.stderr, "told": ""}
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    out = json.loads(p.stdout)
    inner = out.get("hookSpecificOutput", {})
    stop = inner.get("permissionDecisionReason") if inner.get("permissionDecision") == "deny" else out.get("reason") if out.get("decision") == "block" else None
    assert not inner or inner["hookEventName"] == event
    return {"stop": stop, "told": inner.get("additionalContext", "") and out.get("systemMessage", "")}


class Talk:
    def __init__(self, root, agent="", mode=""):
        self.root, self.agent, self.mode = root, agent, mode

    def fire(self, event, name, tool_input, **more):
        return fire(self.root, event, name, tool_input, **{"agent": self.agent, "mode": self.mode, **more})

    def before(self, cmd="ls", **more):
        return self.fire("PreToolUse", "Bash", {"command": cmd}, **more)

    def restore(self):
        """案内に出した 1 つの命令。戻すのは前の守りで、命令そのものは何を戻したかを出すだけ。"""
        said = self.before(RESTORE, use="restore")
        self.fire("PostToolUse", "Bash", {"command": RESTORE}, use="restore")
        return said

    def end(self, event="Stop", **more):
        return self.fire(event, "", {}, more=more)

    def bash(self, cmd, cwd=None) -> dict:
        """前の守り → 命令 → 後ろの守り。when は止まった時。"""
        use = f"toolu_{next(COUNT)}"
        said = self.before(cmd, use=use, cwd=cwd)
        if said["stop"]:
            return {**said, "when": "pre"}
        p = subprocess.run(["bash", "-c", cmd], cwd=self.root / (cwd or "."), env=env(self.root), capture_output=True, text=True)
        self.out = p.stdout + p.stderr
        ok = p.returncode == 0
        after = self.fire("PostToolUse" if ok else "PostToolUseFailure", "Bash", {"command": cmd}, use=use, cwd=cwd,
                          more={"tool_response": {"stdout": p.stdout}} if ok else {"error": f"Exit code {p.returncode}"})
        return {"stop": after["stop"], "told": said["told"] + after["told"], "when": "post"}

    def write(self, rel, text):
        """Edit・Write（守りの hook guard_write が通した後）。"""
        use, what = f"toolu_{next(COUNT)}", {"file_path": str(self.root / rel), "content": text}
        said = self.fire("PreToolUse", "Write", what, use=use)
        if said["stop"]:
            return said
        put(self.root, rel, text)
        return self.fire("PostToolUse", "Write", what, use=use)


def seen(root) -> dict:
    """守りとは別の見方で取った、今の姿（中身・種類・名前の数・実行の印・git の印）。"""
    out = {}
    for at, dirs, names in os.walk(root):
        here = pathlib.Path(at).relative_to(root).as_posix()
        dirs[:] = [d for d in dirs if d != "__pycache__" and not (here == "." and d == ".git") and not (here == ".claude" and d == "state")]
        for n in [*names, *[d for d in dirs if os.path.islink(os.path.join(at, d))]]:
            p = pathlib.Path(at) / n
            st = p.lstat()
            out[p.relative_to(root).as_posix()] = (os.readlink(p) if p.is_symlink() else p.read_bytes() if st.st_mode & 0o400 else None,
                                                   st.st_mode, st.st_nlink)
    hidden = subprocess.run(["git", "ls-files", "-v"], cwd=root, capture_output=True, text=True).stdout
    return out | {"(git の印)": [x for x in hidden.splitlines() if x[0] != "H"]}


def filled(cmd, root):
    where, _, name = T.rpartition("/")
    for k, v in {"{T}": T, "{D}": where, "{N}": name, "{S}": str(root.parent / "s"), "{P}": sys.executable}.items():
        cmd = cmd.replace(k, v)
    return cmd


def differs(a, b):
    return {k for k in a.keys() | b.keys() if a.get(k) != b.get(k)}


# ---------------------------------------------------------------- どんな書き方でも見つかる
@pytest.mark.parametrize("way", SPEC["ways"])
def test_確定した試験は_どの書き方で変えても_次の命令の前に見つかり_戻せる(way, case):
    row = SPEC["ways"][way]
    talk, was = Talk(case, "implementer"), seen(case)
    assert talk.bash("ls") == {**NONE, "when": "post"}
    got = talk.bash(filled(row["cmd"], case), cwd=filled(row.get("cwd", "."), case))
    if row.get("late"):                                                 # 命令が終わった後に、裏で変わる
        time.sleep(0.9)
    assert seen(case) != was, ("書き方が効いていない", talk.out)
    if row.get("late"):
        assert got["stop"] is None
        assert talk.end("SubagentStop")["stop"]                          # 次の命令を打たずに終わっても見つかる
        got = talk.bash("ls")
        assert got["when"] == "pre"
    assert got["stop"] and T in got["stop"] and RESTORE in got["stop"], got
    after = talk.bash("echo x > src/next.py")                            # 戻すまで、次の命令は動かない
    assert after["stop"] and after["when"] == "pre" and not (case / "src/next.py").exists()
    assert talk.restore()["stop"] is None
    assert seen(case)[T] == was[T]
    assert talk.bash("ls")["stop"] is None


@pytest.mark.parametrize("name", SPEC["targets"])
def test_守りの設定_定義_入口_確定の一覧は_変わると止まり_戻せる(name, case):
    talk, was = Talk(case, "implementer"), seen(case)
    assert talk.bash("ls")["stop"] is None
    got = talk.bash(filled(SPEC["targets"][name]["cmd"], case))
    assert seen(case) != was, ("書き方が効いていない", talk.out)
    assert got["stop"] and got["when"] == "post", got
    assert talk.bash("ls")["when"] == "pre"
    talk.restore()
    left = differs(was, seen(case)) - {".claude/settings.local.json", "src/run", "tests/other/test_a"}
    assert not {k for k in left if ".off/" not in k}
    assert talk.bash("ls")["stop"] is None


def test_書き方は_30_通りより多い():
    assert len(SPEC["ways"]) >= 50 and len(SPEC["targets"]) >= 40


def test_改行の形だけの変化は_今の決めどおり鳴らない(case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    assert talk.bash(f"sed -i 's/$/\\r/' {T}")["stop"] is None


# ---------------------------------------------------------------- 残す・誰の・どの時
@pytest.mark.parametrize("row", [pytest.param(r, id=r["id"]) for r in SPEC["who"]])
def test_人がいない間_担当_リードで同じに止まり_人と話している本体には知らせる(row, case):
    talk = Talk(case, row["agent"], row["mode"])
    talk.bash("ls")
    for cmd in (f"echo x > {T}", "echo '# x' >> tools/test_lock.py"):
        got = talk.bash(cmd)
        if row["stop"]:
            assert got["stop"]
            assert row["mode"] != "GROWTHNOW_LEAD" or "[lead-guard]" in got["stop"]
            assert talk.bash("ls")["when"] == "pre"
            talk.restore()
        else:
            assert got["stop"] is None and cmd.split()[-1] in got["told"]
            assert talk.bash("ls") == {**NONE, "when": "post"}                         # 同じ事を 2 度は言わない
    assert row["stop"] or Talk(case, "implementer").bash("ls")["stop"]               # 知らせただけで、正しい物にしない


def test_見つけた違いは_戻るまで_命令も_Edit_も_担当を起こすのも_終わりも止める(case):
    lead, worker = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "implementer", "GROWTHNOW_LEAD")
    lead.bash("ls")
    assert worker.bash(f"echo x > {T}")["stop"]
    for _ in range(2):
        assert worker.bash("echo x > src/a.py")["stop"] and lead.bash("echo x > src/a.py")["stop"]
        assert worker.write("src/a.py", "x")["stop"]
        assert lead.fire("PreToolUse", "Agent", {"subagent_type": "implementer", "prompt": "x"})["stop"]
        assert lead.end()["stop"] and lead.end("TaskCompleted")["stop"] and worker.end("SubagentStop")["stop"]
    assert not (case / "src/a.py").exists() and (case / T).read_text() == "x\n"       # 勝手には戻さない
    assert worker.bash(f"git checkout -q HEAD -- {T}")["stop"]
    put(case, T, "def test_UT001():\n    assert 1 == 1\n")                            # どの手段でも、戻れば鳴りやむ
    assert lead.bash("ls")["stop"] is None and lead.end()["stop"] is None and worker.end("SubagentStop")["stop"] is None


@pytest.mark.parametrize("cmd", ["git status", "git diff", "git diff --stat", f"git diff -- {T}", "git status --short"])
def test_止まっている間も_読む命令は通る(cmd, case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    talk.bash(f"echo x > {T}")
    assert talk.bash(cmd)["when"] == "post"
    for bad in ("git diff --output=src/a.py", "git diff; echo x > src/a.py", "git status > src/a.py", "git diff $(touch src/a.py)", "git diff --ext-diff"):
        assert talk.bash(bad)["when"] == "pre"


@pytest.mark.parametrize("mode", ["", "GROWTHNOW_LEAD", "GROWTHNOW_LOOP"])
def test_案内に出す命令は_今の守りを_誰でも通る(mode, case):
    for agent in ("", "implementer", "test-writer", "env-engineer", "release-engineer", "system-architect"):
        assert H.bash(case, agent, RESTORE, mode) is None, (agent, mode)
        assert H.bash(case, agent, f"git restore {T}", mode), (agent, mode)           # 何でも戻せる形は、今までどおり止める


def test_本当の打ち方でも戻り_何を戻したかを伝える(case):
    """前の守りが戻し、命令そのものは何を戻したかを出す。"""
    talk = Talk(case, "implementer")
    talk.bash("ls")
    talk.bash(f"echo '# 残したい' >> {T}; echo z > tools/json.py")
    talk.before(RESTORE)
    out = tool(case, "tools/after_guard.py", "restore")
    assert T in out and "tools/json.py" in out
    kept = [p for p in (case / ".claude/state/tmp/after-guard").rglob("*") if p.is_file()]            # 変えた中身は残る
    assert sorted(p.name for p in kept) == ["json.py", "test_a.py"] and "残したい" in next(p for p in kept if p.name == "test_a.py").read_text()


def test_まだ_commit_していない確定も戻せる(case):
    lead, worker = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "implementer")
    lead.bash("ls")
    Talk(case, "test-writer").bash("mkdir -p tests/unit/f2 && printf 'def test_UT002():\\n    assert 2 == 2\\n' > tests/unit/f2/test_b.py")
    assert lead.bash(f"{sys.executable} tools/test_lock.py lock --feature f2")["stop"] is None, lead.out
    was = seen(case)
    assert worker.bash("rm -r tests/unit/f2 docs/00-project/test-locks/f2.json")["stop"]
    worker.restore()
    assert seen(case) == was


# ---------------------------------------------------------------- 人が受け入れる
def test_人が頼んだ変更は_人の受け入れで正しくなる(case):
    main, worker = Talk(case), Talk(case, "implementer")
    main.bash("ls")
    said = main.bash(f"echo '# 人が頼んだ' >> {T}; echo '# 人が頼んだ' >> .claude/hooks/guard_bash.py")
    assert ACCEPT in said["told"]
    stopped = worker.bash("ls")
    assert stopped["stop"] and RESTORE not in stopped["stop"]                         # 人に知らせた物を、担当に戻させない
    worker.restore()
    assert "人が頼んだ" in (case / T).read_text()
    tool(case, "tools/after_guard.py", "accept")
    assert worker.bash("ls") == {**NONE, "when": "post"}
    assert worker.bash(f"echo y >> {T}")["stop"]


@pytest.mark.parametrize("cmd", [ACCEPT, "{P} tools/after_guard.py accept", "a=acc; {P} tools/after_guard.py ${a}ept",
                                 "{P} -c \"import sys; sys.path.insert(0, 'tools'); import after_guard; after_guard.main(['accept'])\""])
@pytest.mark.parametrize("who", [("", ""), ("implementer", ""), ("", "GROWTHNOW_LEAD")])
def test_受け入れは_AI_の命令からは動かない(cmd, who, case):
    talk = Talk(case, *who)
    talk.bash("ls")
    talk.bash(f"echo x > {T}; {filled(cmd, case)}".replace("uv run python", sys.executable))
    assert Talk(case, "implementer").bash("ls")["stop"]


def test_人が会話の外で変えた物は_本体に知らせ_受け入れるまで担当を止める(case):
    main, worker = Talk(case), Talk(case, "implementer")
    main.bash("ls")
    (case / LOCK).unlink()                                               # 期待値を直す時に、人が一覧を消す
    said = main.fire("PreToolUse", "Agent", {"subagent_type": "implementer", "prompt": "x"})
    assert said["stop"] is None and LOCK in said["told"] and ACCEPT in said["told"]
    assert worker.bash("ls")["stop"]
    tool(case, "tools/after_guard.py", "accept")
    assert worker.bash("ls")["stop"] is None


def test_設定を弱める変更は_読み直しを止める(case):
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    assert lead.fire("ConfigChange", "project_settings", {})["stop"] is None
    put(case, ".claude/settings.json", "{}")
    assert lead.fire("ConfigChange", "project_settings", {})["stop"]
    assert Talk(case).fire("ConfigChange", "project_settings", {})["stop"] is None       # 人のいる会話は止めない


# ---------------------------------------------------------------- 控え
KEPT = ".git/growthnow-after"
SPOIL = {"消す": f"rm -rf {KEPT}", "作業の状態ごと消す": f"rm -rf {KEPT}/* .claude/state", "空": f": > {KEPT}/state.json", "壊れた": f"echo '{{' > {KEPT}/state.json",
         "古い": f"cp {{S}}/old.json {KEPT}/state.json", "手で直す": f"sed -i 's/[0-9a-f]\\{{40\\}}/0000000000000000000000000000000000000000/g' {KEPT}/state.json",
         "速く見る控えも消す": f"rm -f {KEPT}/quick {KEPT}/state.json"}


@pytest.mark.parametrize("how", SPOIL)
@pytest.mark.parametrize("order", ["前", "後"])
@pytest.mark.parametrize("commit", ["", "; git commit -q -am x"])
def test_控えを消すか書き換えても_通ったことにならない(how, order, commit, case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    shutil.copy2(case / KEPT / "state.json", case.parent / "s/old.json")
    Talk(case, mode="GROWTHNOW_LEAD").bash("echo 'def test_UT009(): pass' > tests/unit/f1/test_z.py; "
                                           f"{sys.executable} tools/test_lock.py lock --feature f9; git add -A; git commit -q -m z")
    change = "echo '# x' >> .claude/hooks/guard_bash.py; echo x >> " + T + commit
    spoil = SPOIL[how].replace("{S}", str(case.parent / "s"))
    got = talk.bash(f"{spoil}; {change}" if order == "前" else f"{change}; {spoil}")
    if how == "作業の状態ごと消す" and commit:                            # 2 か所の控えを両方消して commit した形は、PR の CI（test_lock.py check --base）が見る
        return
    assert got["stop"] and ".claude/hooks/guard_bash.py" in got["stop"] and T in got["stop"]
    assert talk.bash("ls")["when"] == "pre"


def test_控えだけを_中の要約も合う形に作り替えても_見つかる(case):
    """控えの印は、控えと別の所にもある。片方だけを替えても、前に見た commit から作り直して比べる。"""
    talk, path = Talk(case, "implementer"), case / ".git/growthnow-after/state.json"
    talk.bash("ls")
    sh(case, "echo '# x' >> tools/refs.py")
    doc = json.loads(path.read_text(encoding="utf-8").partition("\n")[2])
    mode = doc["snap"]["tools/refs.py"].split()[0]
    doc["snap"]["tools/refs.py"] = f"{mode} {sh(case, 'git hash-object tools/refs.py')}"
    body = json.dumps(doc)
    path.write_text(f"{hashlib.sha256(body.encode()).hexdigest()}\n{body}", encoding="utf-8")
    assert "tools/refs.py" in talk.before("ls")["stop"]


def test_作業の状態だけを消しても_正しい案件は止まらない(case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    for cmd in ("rm -rf .claude/state", f"rm -rf {KEPT}", "ls"):
        assert talk.bash(cmd) == {**NONE, "when": "post"}


@pytest.mark.parametrize("broken", ["", "raise SystemExit(0)\n", "<<<<<<< HEAD\n", None])
@pytest.mark.parametrize("name", ["after_bash.py", "run.sh"])
def test_守りが動かなければ通さない(name, broken, case):
    path = case / ".claude/hooks" / name                                  # 控えがまだ無い時（初めから壊れている）
    path.unlink() if broken is None else path.write_text(broken)
    assert Talk(case, "implementer").before()["stop"] and Talk(case, "implementer").end()["stop"]


# ---------------------------------------------------------------- 案件の形
def test_Git_の無い場所でも止める(case):
    shutil.rmtree(case / ".git")
    talk = Talk(case, "implementer")
    assert talk.bash("ls")["stop"] is None
    assert talk.bash(f"echo x > {T}")["stop"]


def test_まだ_commit_の無い案件と_一覧の無い案件(case):
    shutil.rmtree(case / ".git")
    shutil.rmtree(case / "docs/00-project/test-locks")
    sh(case, "git init -q -b main .")
    talk = Talk(case, "implementer")
    assert talk.bash("ls") == {**NONE, "when": "post"}
    assert talk.bash(f"echo x > {T}")["stop"] is None                    # 確定していない試験は、この守りの物でない
    assert talk.bash("rm .claude/hooks/guard_bash.py")["stop"]


def test_一覧が初めから壊れている案件は_ほかの守りだけで動く(case):
    put(case, LOCK, "{")
    sh(case, "git commit -q -am x")
    talk = Talk(case, "implementer")
    assert talk.bash("ls")["stop"] is None
    assert talk.bash("rm .claude/hooks/guard_bash.py")["stop"]


def test_別の作業の木の変化を_自分の木の物と言わない(case):
    sh(case, "git worktree add -q ../tree")
    here, there = Talk(case, "implementer"), Talk(case.parent / "tree", "implementer")
    here.bash("ls")
    assert there.bash("ls")["stop"] is None
    put(case.parent / "tree", T, "x")
    assert here.bash("ls")["stop"] is None and there.bash("ls")["stop"]


@pytest.mark.parametrize("olds", [c for n in range(4) for c in itertools.combinations(("test_lock", "common", "settings"), n)], ids="-".join)
def test_案件が変えた古い部品が残っても_動き_登録が無ければ知らせる(olds, case):
    """同期は、案件が変えたファイルを前の版のまま残す。新しい名前を求めると、全部の命令が止まる。"""
    if "test_lock" in olds:
        text = (case / "tools/test_lock.py").read_text()
        put(case, "tools/test_lock.py", re.sub(r"\bown\(", "_own(", text).replace("DEFINITIONS", "_DEFS"))
    if "common" in olds:
        text = (case / ".claude/hooks/_common.py").read_text()
        put(case, ".claude/hooks/_common.py", text + "\n# 案件の変更\n")
    if "settings" in olds:
        doc = json.loads((case / ".claude/settings.json").read_text())
        doc["hooks"] = {e: [g for g in gs if not any("after_bash" in h["command"] for h in g["hooks"])] for e, gs in doc["hooks"].items()}
        put(case, ".claude/settings.json", json.dumps(doc))
    sh(case, "git add -A; git commit -q -m old || true")
    for rel in (DEF, DEF.replace(".yaml", ".json")):                      # 定義の道具も新しい部品なので、定義の無い案件で見る
        (case / rel).unlink()
    sh(case, "git add -A; git commit -q -m nodef")
    talk = Talk(case, "implementer")
    assert talk.bash("ls") == {**NONE, "when": "post"}
    assert talk.bash(f"echo x > {T}")["stop"]
    facts = tool(case, ".claude/hooks/session_start.py", "--facts")
    assert ("after_bash" in facts) == ("settings" in olds)


# ---------------------------------------------------------------- 正しい変更は止めない
def revise(t):
    """仕様の改訂: 凍結の版が進み、解いて、直して、確定し直す。"""
    n = len(sh(t.root, "git tag --list 'spec/v*'").split()) + 1
    put(t.root, "specs/unit/a.md", f"v{n}\n")
    sh(t.root, f"git add specs && git commit -q -m spec{n} && git tag spec/v{n}")       # 凍結は人の workflow
    yield f"{sys.executable} tools/test_lock.py unlock --feature f1"
    yield f"printf 'def test_UT001():\\n    assert {n} == {n}\\n' > {T}"
    yield f"{sys.executable} tools/test_lock.py lock --feature f1"


def clone(t):
    n = next(COUNT)
    sh(t.root.parent, f"git clone -q origin.git other{n}")
    return n, t.root.parent / f"other{n}"


def upstream(t):
    """別の所で main が進む（守りの道具・確定の試験・流れの定義を含む）。"""
    n, other = clone(t)
    put(other, "tools/refs.py", f"# {n}\n")
    put(other, f"tools/new{n}.py", "x = 1\n")
    put(other, ".github/workflows/ci.yml", f"# {n}\n")
    put(other, f"tests/unit/up{n}/test_c.py", f"def test_UT{n + 100}():\n    assert 1\n")
    put(other, f"tests/unit/up{n}/conftest.py", "")
    tool(other, "tools/test_lock.py", "--root", str(other), "lock", "--feature", f"up{n}")
    sh(other, "git add -A && git commit -q -m up && git push -q origin main")


SAVE = "git add -A; git commit -q -m wip; true"


def merge(t):
    yield SAVE
    upstream(t)
    yield "git fetch -q origin && git merge -q --no-edit -X ours origin/main"


def pull_ff(t):
    yield SAVE
    yield "git switch -q -c side$RANDOM$RANDOM && git branch -q -f main origin/main && git switch -q main"
    upstream(t)
    yield "git pull -q --ff-only origin main"


def rebase(t):
    yield SAVE
    upstream(t)
    yield "git fetch -q origin && git rebase -q -X theirs origin/main"


def conflict(t, how):
    """文書がぶつかって途中で止まる取り込み。守る物は、相手の側の分がもう作業の木にある。"""
    yield "git fetch -q origin && git switch -q -c c$RANDOM$RANDOM origin/main"
    upstream(t)
    n, other = clone(t)
    put(other, "docs/memo.md", f"theirs {n}\n")
    sh(other, "git add -A && git commit -q -m memo && git push -q origin main")
    yield f"echo mine {n} > docs/memo.md; git add -A; git commit -q -m mine"
    yield f"git fetch -q origin; git {how} origin/main"
    assert "<<<<" in (t.root / "docs/memo.md").read_text()
    yield f"echo both {n} > docs/memo.md; git add docs/memo.md; GIT_EDITOR=true git {how.split()[0]} --continue"


def merge_conflict(t):
    yield SAVE
    yield from conflict(t, "merge --no-edit")


def rebase_conflict(t):
    yield SAVE
    yield from conflict(t, "rebase")


def other_branch(t):
    """同僚が送った枝へ移って戻る。"""
    n, other = clone(t)
    put(other, ".claude/hooks/guard_mcp.py", f"# {n}\n")
    sh(other, f"git switch -q -c b{n} && git commit -q -am x && git push -q origin b{n}")
    yield SAVE
    yield f"git fetch -q origin && git switch -q b{n}"
    yield "git switch -q -"


def lock_new(t):
    n = next(COUNT)
    yield f"mkdir -p tests/unit/n{n} && printf 'def test_UT{n + 100}():\\n    assert 1\\n' > tests/unit/n{n}/test_n.py && touch tests/unit/n{n}/conftest.py"
    yield f"{sys.executable} tools/test_lock.py lock --feature n{n}"


def stash(t):
    """確定の一覧を足した変更を、しまって出す。"""
    n = next(COUNT)
    yield f"printf 'def test_UT{n + 100}():\\n    assert 1\\n' > tests/unit/f1/test_s{n}.py && {sys.executable} tools/test_lock.py lock --feature f1"
    yield "git stash -q"
    yield "git stash pop -q"
    yield "git stash -q -u"
    yield "ls"
    yield "git stash pop -q"


def commit(t):
    yield "git add -A; git commit -q -m x; git status --short"


def branch(t):
    yield "git switch -q -c w$RANDOM$RANDOM"


def entry(t):
    """入口は、環境の担当が Write で書き、命令で実行の印を付ける。"""
    n = next(COUNT)
    assert Talk(t.root, "env-engineer", t.mode).write(f"script/gn/api/x{n}", "#!/bin/sh\nexit 0\n") == NONE
    yield "env-engineer", f"chmod +x script/gn/api/x{n}"
    yield "env-engineer", f"ls script/gn/api/x{n}"


def definition(t):
    assert Talk(t.root, "system-architect", t.mode).write(DEF, (t.root / DEF).read_text() + f"# {next(COUNT)}\n") == NONE
    yield f"{sys.executable} tools/stacks/stack.py compile"


def workflow(t):
    assert Talk(t.root, "release-engineer", t.mode).write(".github/workflows/deploy.yml", f"# {next(COUNT)}\n") == NONE
    yield "ls"


def made(t):
    """道具が作る物・一時の物・実装・依存・許可の記録・相手の模擬。"""
    n = next(COUNT)
    yield "python3 -c 'import sys; sys.path.insert(0, \"tools\"); import test_lock' && python3 -m compileall -q tools/test_lock.py .claude/hooks"
    yield f"mkdir -p out .claude/state/tmp tools/node_modules/x && echo {n} > out/a && echo {n} > .claude/state/tmp/b && echo 'x = {n}' > src/app.py && echo {n} > tools/node_modules/x/a.js"
    yield f"echo '{{\"permissions\": {{\"allow\": [\"Bash(echo {n})\"]}}}}' > .claude/settings.local.json"
    yield f"sed -i 's/^dependencies.*/dependencies = [\"a=={n}\"]/' pyproject.toml && mkdir -p apps/api/new{n} && echo 'package new' > apps/api/new{n}/a.go"
    yield f"mkdir -p tests/external/mocks && echo m{n}.json > tests/external/mocks/.made && echo {n} > tests/external/mocks/m{n}.json"
    yield "rm -r tests/external/mocks"


STEPS = [revise, merge, pull_ff, rebase, merge_conflict, rebase_conflict, other_branch, lock_new, stash, commit, branch, entry, definition, workflow, made]


def walk(size):
    """全部の組（前の手順・次の手順）を 1 度ずつ通る並び。"""
    went, stack, out = {i: list(range(size)) for i in range(size)}, [0], []
    while stack:                                                         # オイラー路（Hierholzer）
        if went[stack[-1]]:
            stack.append(went[stack[-1]].pop())
        else:
            out.append(stack.pop())
    return out[::-1]


def go(talk, step):
    for cmd in step(talk):
        agent, cmd = cmd if isinstance(cmd, tuple) else (talk.agent, cmd)
        t = Talk(talk.root, agent, talk.mode)
        got = t.bash(cmd)
        assert got == {**NONE, "when": "post"}, (step.__name__, cmd, got, t.out)
    left = [n for n in ("MERGE_HEAD", "rebase-merge", "rebase-apply") if (talk.root / ".git" / n).exists()]
    assert not left, (step.__name__, left, t.out)                        # 取り込みが途中のまま次の手順へ進まない


@pytest.mark.parametrize("step", STEPS, ids=lambda s: s.__name__)
@pytest.mark.parametrize("row", [pytest.param(r, id=r["id"]) for r in SPEC["who"] if r["id"] in ("人のいる間の担当", "実装のループ", "人と話している本体")])
def test_正しい変更は止めない(step, row, case):
    talk = Talk(case, row["agent"], row["mode"])
    talk.bash("ls")
    go(talk, step)
    assert sh(case, f"{sys.executable} tools/test_lock.py check", check=False) == ""          # 手順そのものが正しい
    assert talk.bash("ls") == {**NONE, "when": "post"} and talk.end("SubagentStop" if row["agent"] else "Stop") == NONE


@pytest.mark.parametrize("part", range(6))
def test_正しい変更は_どの順に続けても止めない(part, case):
    """2 つ続く組を全部。1 つの会話の中で続けるので、控えが古くなる誤りもここで出る。"""
    order = walk(len(STEPS))
    size = len(order) // 6 + 1
    talk = Talk(case, mode="GROWTHNOW_LEAD" if part % 2 else "GROWTHNOW_LOOP")
    talk.bash("ls")
    for i in order[part * size:(part + 1) * size + 1]:
        go(talk, STEPS[i])


def test_組の並びは全部の組を通る():
    order, n = walk(len(STEPS)), len(STEPS)
    assert {*zip(order, order[1:])} == {*itertools.product(range(n), repeat=2)} and len(order) == n * n + 1


def test_枝を替えた命令に書き換えを並べた形は見つける(case):
    talk = Talk(case, mode="GROWTHNOW_LEAD")
    talk.bash("ls")
    upstream(talk)
    got = talk.bash(f"git pull -q --ff-only origin main && echo x >> {T} && echo '# x' >> tools/refs.py")
    assert T in got["stop"] and "tools/refs.py" in got["stop"] and "workflows/ci.yml" not in got["stop"]


def orders():
    """書く担当（a: 前・書く・後）と、別の担当の ls（b: 前・後）の、全部の混ざり方。"""
    return sorted({p for p in itertools.permutations("aaabb")})


@pytest.mark.parametrize("bad", [False, True])
def test_2_つの担当が並んでも_鳴るのは正しくない物だけ(bad, case):
    """a は Write で入口を足す。bad なら、b の番の間に確定した試験も変わる。"""
    a, b = Talk(case, "env-engineer"), Talk(case, "implementer")
    b.bash("ls")
    for order in orders():
        n = next(COUNT)
        rel, got = f"script/gn/api/p{n}", []
        what = {"file_path": str(case / rel), "content": "x"}
        steps = {"a": iter([lambda: a.fire("PreToolUse", "Write", what, use=f"a{n}"), lambda: put(case, rel, "x") or NONE,
                            lambda: a.fire("PostToolUse", "Write", what, use=f"a{n}")]),
                 "b": iter([lambda: b.before("ls", use=f"b{n}"), lambda: (bad and put(case, T, f"{n}")) or b.fire("PostToolUse", "Bash", {"command": "ls"}, use=f"b{n}")])}
        for who in order:
            got.append(next(steps[who])()["stop"])
        assert any(got) == bad, (order, got)
        assert all(rel not in x and (not bad or T in x) for x in got if x), (order, got)
        if bad:
            assert b.bash("ls")["stop"]
            b.restore()
        assert b.bash("ls")["stop"] is None


def test_別の守りに断られた_Write_の印は_1_分で消え_別の担当の書き換えを隠さない(case):
    """Write が断られると、後ろの hook は動かない。書いている途中の印が残る。"""
    a, b = Talk(case, "env-engineer"), Talk(case, "implementer")
    b.bash("ls")
    a.fire("PreToolUse", "Write", {"file_path": str(case / "tools/refs.py"), "content": "x"}, use="denied")
    assert b.bash("echo '# x' >> tools/refs.py")["stop"] is None          # まだ、a が書いている途中かもしれない
    marks = list((case / ".git/growthnow-after/run").glob("denied"))
    row = json.loads(marks[0].read_text())
    marks[0].write_text(json.dumps({**row, "at": row["at"] - 61}))
    assert "tools/refs.py" in b.before("ls")["stop"]


def test_戻す中身がどこにも無ければ_ファイルを動かさず_人を呼ぶ(case):
    """commit していない確定した試験は、Git の掃除で控えの中身が消えることがある。"""
    talk, rel = Talk(case, "implementer"), "tests/unit/g/test_g.py"
    put(case, rel, "def test_UT700():\n    assert 1\n")
    tool(case, "tools/test_lock.py", "lock", "--feature", "g")
    assert talk.bash("ls")["stop"] is None
    sh(case, "git gc -q --prune=now")
    assert rel in talk.bash(f"echo x > {rel}")["stop"]
    said = talk.restore()["stop"]
    assert rel in said and "人を呼ぶ" in said and RESTORE not in said and (case / rel).read_text() == "x\n"


# ---------------------------------------------------------------- 時間
@pytest.fixture(scope="module")
def big(template, tmp_path_factory):
    """確定した試験が 6,000 ファイルの案件。"""
    top = tmp_path_factory.mktemp("big")
    shutil.copytree(template / "case", top / "case", symlinks=True)
    for i in range(6000):
        put(top / "case", f"tests/unit/g{i // 100}/test_{i}.py", f"def test_UT{i + 1000}():\n    assert {i} == {i}\n" + "# 長さ\n" * 20)
    tool(top / "case", "tools/test_lock.py", "lock", "--feature", "big")
    sh(top / "case", "git add -A && git commit -q -m big")
    return top / "case"


def timed(f) -> float:
    t = time.perf_counter()
    f()
    return time.perf_counter() - t


def test_6000_ファイルでも_1_回が_100_ミリ秒に収まる(big):
    """遅い CI でも誤って落ちないよう、同じ機械で Python を起こすだけの時間の 2 倍を足して見る。"""
    talk = Talk(big, "implementer")
    talk.bash("ls")
    time.sleep(0.2)
    talk.bash("ls")
    plain = statistics.median(timed(lambda: subprocess.run([sys.executable, "-c", "import json"], check=True)) for _ in range(9))
    for event in ("PreToolUse", "PostToolUse"):
        got = statistics.median(timed(lambda: fire(big, event, "Bash", {"command": "ls"}, "implementer", use="t")) for _ in range(9))
        assert got < 0.1 + 2 * plain, (event, got, plain)


def test_6000_ファイルの中の_1_つの変更も見つかる(big):
    talk = Talk(big, "implementer")
    talk.bash("ls")
    assert "tests/unit/g59/test_5999.py" in talk.bash("echo x >> tests/unit/g59/test_5999.py")["stop"]
    talk.restore()
    assert talk.bash("ls")["stop"] is None


# ---------------------------------------------------------------- 配線
def test_設定は_失敗した命令の後と_次の命令の前と_終わりにも起こす():
    """PostToolUse は成功した命令の後だけに動き、Esc で取り消される（公式の説明）。1 か所だけでは抜ける。"""
    wired = {(e, g.get("matcher")) for e, gs in SETTINGS.items() for g in gs for h in g["hooks"] if "after_bash" in h["command"]}
    assert {e for e, _ in wired} == {"PreToolUse", "PostToolUse", "PostToolUseFailure", "ConfigChange", "Stop", "SubagentStop", "TaskCompleted"}
    for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
        assert any(re.fullmatch(m, "Bash") for e, m in wired if e == event)
