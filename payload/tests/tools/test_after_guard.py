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
ACCEPT = "uv run python tools/after_guard.py accept"
CI, INBOX = ".github/workflows/ci.yml", "docs/00-project/lead/inbox.yaml"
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
    p = subprocess.run([sys.executable, *args], cwd=root, env=env(root, mode), stdin=subprocess.DEVNULL, capture_output=True, text=True)
    assert code is None or p.returncode == code, p.stdout + p.stderr
    return p.stdout + p.stderr


@pytest.fixture(scope="module")
def template(tmp_path_factory):
    """試験を確定して main に入れた、作り方の定義のある案件。取り寄せ先（origin）は隣の bare。"""
    top = tmp_path_factory.mktemp("after")
    root, skip = top / "case", shutil.ignore_patterns("__pycache__", "*.pyc", "node_modules", "*.xlsx", "*.pptx", "*.docx", "*.png")
    for d in (".claude/hooks", ".claude/agents", ".github", "tools"):
        shutil.copytree(ROOT / d, root / d, ignore=skip)
    shutil.copy2(ROOT / ".claude/settings.json", root / ".claude/settings.json")
    for rel in ("templates/standards/lead-authority.yaml", "templates/standards/naming.yaml"):
        put(root, rel, (ROOT / rel).read_text(encoding="utf-8"))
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
    Talk(root).bash("ls")                                                  # 守りの写しは、ここで 1 度だけ作る（初めて動く時の試験は new を使う）
    return top


@pytest.fixture
def case(template, tmp_path):
    shutil.copytree(template / "case", tmp_path / "case", symlinks=True)
    shutil.copytree(template / "origin.git", tmp_path / "origin.git")
    (tmp_path / "s").mkdir()
    sh(tmp_path / "case", f"git remote set-url origin {tmp_path}/origin.git && git fetch -q origin")
    return tmp_path / "case"


@pytest.fixture
def new(case):
    """守りがまだ 1 度も動いていない案件。"""
    shutil.rmtree(case / ".git/growthnow-after")
    (case / ".claude/state/after-guard.mark").unlink()
    return case


# ---------------------------------------------------------------- 会話のまね
COUNT, GOOD = itertools.count(), "def test_UT001():\n    assert 1 == 1\n"
SETTINGS = json.loads((ROOT / ".claude/settings.json").read_text(encoding="utf-8"))["hooks"]
NONE = {"stop": None, "told": "", "said": ""}


def fire(root, event, name, tool_input, agent="", mode="", cwd=None, use="", more=None, session="s") -> dict:
    """設定に書いた hook のうち、この守りの物を起こす。{stop: 止めた理由か None, told: 知らせ}。"""
    payload = {"hook_event_name": event, "tool_name": name, "tool_input": tool_input, "cwd": str(pathlib.Path(root) / (cwd or ".")), "tool_use_id": use,
               "session_id": session, **({"agent_type": agent, "agent_id": agent} if agent else {}), **(more or {})}
    if event == "ConfigChange":
        payload["source"] = name
    found = [h["command"] for g in SETTINGS.get(event, []) if re.fullmatch(g.get("matcher") or ".*", name) for h in g["hooks"] if "after_bash" in h["command"]]
    assert len(found) == 1, (event, name, found)
    p = subprocess.run(["bash", "-c", found[0]], cwd=root, env=env(root, mode), input=json.dumps(payload), capture_output=True, text=True)
    if p.returncode == 2:
        assert not re.search("no such file|can't open", p.stderr, re.I)          # この文があると、終わりの hook は 2 でも通る（公式の説明）
        return {"stop": p.stderr, "told": "", "said": ""}
    assert p.returncode == 0, (p.returncode, p.stdout, p.stderr)
    out = json.loads(p.stdout)
    inner = out.get("hookSpecificOutput", {})
    stop = inner.get("permissionDecisionReason") if inner.get("permissionDecision") == "deny" else out.get("reason") if out.get("decision") == "block" else None
    assert not inner or inner["hookEventName"] == event
    return {"stop": stop, "told": out.get("systemMessage", ""), "said": inner.get("additionalContext", "")}


class Talk:
    def __init__(self, root, agent="", mode="", session="s"):
        self.root, self.agent, self.mode, self.session = root, agent, mode, session

    def fire(self, event, name, tool_input, **more):
        return fire(self.root, event, name, tool_input, **{"agent": self.agent, "mode": self.mode, "session": self.session, **more})

    def before(self, cmd="ls", **more):
        return self.fire("PreToolUse", "Bash", {"command": cmd}, **more)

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
        return {"stop": after["stop"], "told": said["told"] + after["told"], "said": said["said"] + after["said"], "when": "post"}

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


def human(root, *args, check=True):
    """人が会話の外の端末で打つ。"""
    return tool(root, "tools/after_guard.py", *args, code=0 if check else None)


def left(root) -> list[str]:
    """今の違いのパス。"""
    out = human(root, "check", check=False)
    return [] if "変わっていない" in out else [x.split(": ")[0] for x in out.splitlines() if ": " in x]


def asks(text):
    """止める文は、人に伝えて聞くことだけを求める。戻す・消すを AI に求めない（人の直しを消す）。"""
    assert "誰の変更か分からない" in text and "戻さず、消さず" in text, text
    assert not re.search("restore|accept|戻せ|戻す|戻して", text), text
    return text


# ---------------------------------------------------------------- どんな書き方でも見つかる
@pytest.mark.parametrize("way", SPEC["ways"])
def test_確定した試験は_どの書き方で変えても_見つけて_1_度止め_人に聞かせる(way, case):
    row = SPEC["ways"][way]
    talk, was = Talk(case, "implementer"), seen(case)
    assert talk.bash("ls") == {**NONE, "when": "post"}
    got = talk.bash(filled(row["cmd"], case), cwd=filled(row.get("cwd", "."), case))
    if row.get("late"):                                                 # 命令が終わった後に、裏で変わる
        time.sleep(0.9)
        assert got["stop"] is None
        got = talk.end("SubagentStop")                                   # 次の命令を打たずに終わっても見つかる
    now = seen(case)
    assert now != was, ("書き方が効いていない", talk.out)
    assert got["stop"] and T in asks(got["stop"]), got
    assert talk.bash("echo x > src/next.py") == {**NONE, "when": "post"}        # 同じ違いでは、もう止めない
    assert differs(now, seen(case)) == {"src/next.py"}                            # 勝手には戻さない
    assert T in left(case)                                                        # 人が認めるまで、残りに載る


@pytest.mark.parametrize("name", SPEC["targets"])
def test_守りの設定_定義_入口_確定の一覧は_変わると止まり_人は端末で戻せる(name, case):
    talk, was = Talk(case, "implementer"), seen(case)
    assert talk.bash("ls")["stop"] is None
    got = talk.bash(filled(SPEC["targets"][name]["cmd"], case))
    assert seen(case) != was, ("書き方が効いていない", talk.out)
    assert asks(got["stop"]) and got["when"] == "post", got
    assert talk.bash("ls") == {**NONE, "when": "post"}
    if name in ("settings-local-off", "pytest-section"):                  # ほかの欄もあるファイルは、差を見せるだけ
        assert "手で直す" in human(case, "restore", *left(case), "--do", check=False)
        return
    told = Talk(case).bash("ls")["told"]                                  # 人への案内の道具で戻す（案件の側の道具そのものが壊れている時も動く）
    cli = re.search(r"uv run python (\S+) restore", told).group(1)
    for _ in range(3):                                                   # 戻すと見える物（フォルダの中など）がある
        rows = [x.split(": ")[0] for x in tool(case, cli, "check", code=None).splitlines() if ": " in x]
        tool(case, cli, "restore", *rows, "--do") if rows else None
    gone = {k for k in differs(was, seen(case)) - {"src/run", "tests/other/test_a"} if ".off/" not in k}
    assert not gone and not left(case)


def test_書き方は_30_通りより多い():
    assert len(SPEC["ways"]) >= 50 and len(SPEC["targets"]) >= 40


def test_改行の形だけの変化は_今の決めどおり鳴らない(case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    assert talk.bash(f"sed -i 's/$/\\r/' {T}")["stop"] is None


# ---------------------------------------------------------------- 誰に・どう伝えるか
@pytest.mark.parametrize("row", [pytest.param(r, id=r["id"]) for r in SPEC["who"]])
def test_人のいる会話は_1_度知らせたら続けられ_無人は聞いた記録を書いたら続けられる(row, case):
    talk = Talk(case, row["agent"], row["mode"])
    talk.bash("ls")
    for cmd in (f"echo x > {T}", "echo '# x' >> tools/test_lock.py"):
        path, got = cmd.split()[-1], talk.bash(cmd)
        if not row["stop"]:                                              # 人と話している本体
            assert got["stop"] is None and path in asks(got["said"]) and path in got["told"] and "after_guard.py accept" in got["told"]
        else:
            assert path in asks(got["stop"]) and (row["mode"] != "GROWTHNOW_LEAD" or "[lead-guard]" in got["stop"])
        if row["mode"]:
            assert path in asks(talk.before("echo x > src/b.py")["stop"])
            ask(case, path, row["mode"])
        assert talk.bash("echo x > src/b.py") == {**NONE, "when": "post"}


def ask(case, path, mode="GROWTHNOW_LEAD"):
    """無人の会話が、人への聞きたいことを書く（案件リードは受け箱、ループは実行の記録）。"""
    rel = INBOX if mode == "GROWTHNOW_LEAD" else "docs/00-project/runs/20270102-0000-build.yaml"
    was = (case / rel).read_text(encoding="utf-8") if (case / rel).exists() else ""
    assert Talk(case, mode=mode).write(rel, was + f"- 聞きたいこと: {path} が変わっている。誰の変更か\n")["stop"] is None


def test_無人は_聞くまで止まり_聞くための道と_読む命令は通る(case):
    lead, worker = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "implementer", "GROWTHNOW_LEAD")
    lead.bash("ls")
    assert worker.bash(f"echo x > {T}")["stop"]
    for _ in range(2):
        assert worker.before("echo x > src/a.py")["stop"] and lead.before("echo x > src/a.py")["stop"]
        assert lead.fire("PreToolUse", "Agent", {"subagent_type": "implementer", "prompt": "x"})["stop"]
        assert lead.end(stop_hook_active=True)["stop"] and lead.end("TaskCompleted")["stop"]
    assert worker.end("SubagentStop", stop_hook_active=True)["stop"] is None                  # 担当は呼んだ側へ返せる
    for cmd in ("git status", "git diff --stat", f"git diff -- {T}", "git log -3", f"cat {T}", "ls -la tests", "git merge --abort", "git rebase --abort",
                "git cherry-pick --abort", "uv run python tools/gh_rest.py issue-comment 5 --body x", "uv run python tools/lead_brief.py inbox"):
        assert lead.before(cmd)["stop"] is None, cmd
    for cmd in ("git diff --output=src/a.py", "git diff; echo x > src/a.py", "cat a > src/a.py", "git log $(touch src/a.py)", "git diff --ext-diff", "ls\ntouch src/a.py",
                "uv run python tools/gh_rest.py pr-merge 5 --sha x"):
        assert lead.before(cmd)["stop"], cmd
    assert worker.write("src/a.py", "x")["stop"] is None                                       # 書いてよいかは guard_write が決める
    ask(case, "tests/unit/f1")                                                                 # 別の物の名前では足りない
    assert lead.before("echo")["stop"]
    ask(case, T)
    for t in (lead, worker):
        assert t.bash("echo x > src/a.py")["stop"] is None
    assert lead.end()["stop"] is None and lead.end("TaskCompleted")["stop"] is None and (case / T).read_text() == "x\n"


def test_本体には会話ごとに_1_回知らせ_始めと終わりと_PR_に残りを出す(case, monkeypatch):
    monkeypatch.setenv("GH_REPO", "o/r")
    a, b, worker = Talk(case, session="a"), Talk(case, session="b"), Talk(case, "implementer", session="a")
    a.bash("ls")
    assert "after_guard" not in tool(case, ".claude/hooks/session_start.py", "--facts")
    put(case, CI, "# 人が直した\n")
    assert CI in asks(worker.bash("ls")["stop"])                          # 担当が先に見た
    for talk in (a, b):
        assert CI in talk.bash("ls")["told"] and talk.bash("ls") == {**NONE, "when": "post"}
        assert CI in talk.end()["told"] and talk.end()["stop"] is None    # 終わりには、いつも残りを出す
    assert CI in tool(case, ".claude/hooks/session_start.py", "--facts")
    sent = []
    sys.path[:0] = [] if str(ROOT / "tools") in sys.path else [str(ROOT / "tools")]
    import gh_rest

    def fake(cmd, cwd, timeout=60):
        sent.append(cmd)
        return 0, json.dumps({"number": 1, "html_url": "u"})
    gh_rest.pr_create(case, fake, head="x", base="main", title="題", body="本文")
    gh_rest.pr_edit(case, 1, fake, body="本文")
    assert all(any("本文" in x and CI in x for x in c) for c in sent if any("本文" in x for x in c)) and sum(any(CI in x for x in c) for c in sent) == 2
    human(case, "accept")
    assert CI not in tool(case, ".claude/hooks/session_start.py", "--facts") and a.end() == NONE


# ---------------------------------------------------------------- 人の直しを消さない（担当・無人が先に見る順）
def test_人が別の画面で直した物を_担当が先に見ても_残る(case):
    worker, main = Talk(case, "implementer"), Talk(case)
    worker.bash("ls")
    put(case, T, "def test_UT001():\n    assert 1 == 3\n")
    put(case, CI, "# 人が直した\n")
    (case / LOCK).unlink()                                               # 期待値を直す時に、人が一覧を消す
    now = seen(case)
    got = worker.bash("ls")
    assert all(p in asks(got["stop"]) for p in (T, CI, LOCK))
    assert worker.bash("ls") == {**NONE, "when": "post"} and seen(case) == now
    told = main.bash("ls")["told"]
    assert all(p in told for p in (T, CI, LOCK))
    human(case, "accept", CI, LOCK, T)
    assert not left(case) and worker.bash(f"echo y >> {CI}")["stop"]


@pytest.mark.parametrize("push", [True, False])
def test_人が端末で_commit_した物を_無人が先に見ても_打ち消さない(push, case):
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    put(case, CI, "# 人が直した\n")
    sh(case, "git commit -q -am human" + (" && git push -q origin main && git fetch -q origin" if push else ""))
    assert CI in asks(lead.bash("ls")["stop"])
    ask(case, CI)
    assert lead.bash("ls")["stop"] is None and (case / CI).read_text() == "# 人が直した\n" and CI not in sh(case, "git status --short")


def test_頼んだ変更を知らせた後は_任せても_続けて保存しても_止めない(case):
    main, worker, lead = Talk(case), Talk(case, "implementer"), Talk(case, mode="GROWTHNOW_LEAD")
    main.bash("ls")
    assert CI in asks(main.bash(f"echo '# 人が頼んだ' >> {CI}")["said"])
    for n in range(3):
        assert worker.bash("ls") == {**NONE, "when": "post"} and lead.bash("ls") == {**NONE, "when": "post"}
        put(case, CI, f"# 人が続けて保存した {n}\n")
    assert (case / CI).read_text() == "# 人が続けて保存した 2\n"


def test_守りが初めて動く時に_人の直しがもうあっても_残る(new):
    case = new
    put(case, CI, "# 人が直していた\n")
    put(case, ".claude/skills/memo/SKILL.md", "人の新しい Skill\n")
    worker, now = Talk(case, "implementer"), seen(case)
    got = worker.bash("ls")
    assert CI in asks(got["stop"]) and "memo/SKILL.md" in got["stop"]
    assert worker.bash("ls") == {**NONE, "when": "post"} and seen(case) == now


@pytest.mark.parametrize("agent", ["", "release-engineer"])
def test_別の会話が_Edit_で書いている途中を_違いと言わない(agent, case):
    """本体どうしは agent_id が空で同じ。同じ担当が Bash と Write を並べた形も。"""
    a, b = Talk(case, agent, session="a"), Talk(case, agent, "GROWTHNOW_LOOP", session="b")
    a.bash("ls")
    what = {"file_path": str(case / CI), "content": "# 頼まれた\n"}
    a.fire("PreToolUse", "Write", what, use="w")
    a.before("ls", use="l")
    put(case, CI, "# 頼まれた\n")
    assert a.fire("PostToolUse", "Bash", {"command": "ls"}, use="l")["stop"] is None and b.bash("ls")["stop"] is None
    assert a.fire("PostToolUse", "Write", what, use="w") == NONE
    assert b.bash("ls") == {**NONE, "when": "post"} and not left(case)


@pytest.mark.parametrize("agent, cmd", [("env-engineer", "printf '#!/bin/sh\\nexit 0\\n' > script/gn/api/more"), ("release-engineer", "echo '# x' >> .github/workflows/deploy.yml"),
                                        ("system-architect", f"echo '# x' >> {DEF}")])
def test_書いてよい担当が命令で書いた物は止めない(agent, cmd, case):
    """前の守り（guard_write・guard_bash）が書いてよいと言う場所を、後ろの守りが止めない。"""
    talk = Talk(case, agent)
    talk.bash("ls")
    assert talk.bash(cmd) == {**NONE, "when": "post"} and not left(case)
    other = Talk(case, "implementer")
    assert other.bash(cmd.replace("more", "other").replace("# x", "# y"))["stop"]


# ---------------------------------------------------------------- 人がいない間の、道具・hook・設定・入口（止める）と、docker の類（知らせるだけ）
def closed() -> list[str]:
    """人がいない間に、書く道具で止めている所（権限の表の W11）。"""
    sys.path[:0] = [] if str(ROOT / "tools") in sys.path else [str(ROOT / "tools")]
    import lead_authority
    return [g for op, _, g in lead_authority.write_guards(lead_authority.load(ROOT)) if op == "W11" and "settings.local" not in g]


def test_書く道具で止めている所は_全部_命令の後にも見る(case):
    """一覧は権限の表の 1 か所。足せば、後ろの守りも見る。"""
    names = [g.replace("/*", "/sub/added.txt") for g in closed()]
    assert len(names) >= 10
    for talk in (Talk(case, mode="GROWTHNOW_LOOP"), Talk(case, "implementer", "GROWTHNOW_LOOP")):
        talk.bash("ls")
        talk.bash("; ".join(f"mkdir -p $(dirname {n}); echo '# {talk.agent}' >> {n}" for n in names))
        assert not {*names} - {*left(case)}


@pytest.mark.parametrize("agent", ["", "implementer"])
@pytest.mark.parametrize("rel", ["tools/stacks/guards.py", ".claude/hooks/guard_bash.py", "script/gn/api/test"])
def test_ループの間に道具が変わったら_人が認めるまで_試験と入口を走らせない(rel, agent, case):
    loop = Talk(case, agent, "GROWTHNOW_LOOP")
    loop.bash("ls")
    assert rel in asks(loop.bash(f"echo '# x' >> {rel}")["stop"])
    ask(case, rel, "GROWTHNOW_LOOP")
    runs = ("uv run pytest tests/unit", "script/gn/api/test", "./script/gn/api/test", "bash docker/db.sh", "cd src && uv run pytest", "X=1 uv run pytest", "ls; npm test",
            "uv run python tools/stacks/stack.py check", "echo $(uv run pytest)", "true | python3 x.py", "docker compose up -d")
    for cmd in runs:
        assert rel in loop.before(cmd)["stop"], cmd
    for cmd in ("git add -A", "git commit -q -m 'pytest を足す'", "echo x > src/b.py", "mkdir -p src/c && cp src/app.py src/c/", "cat src/app.py | grep x",
                "cat tools/gh_rest.py"):
        assert loop.before(cmd)["stop"] is None, cmd
    made = loop.before("uv run python tools/gh_rest.py pr-create --draft --title x --body-file b.md")["stop"]
    assert rel in made if rel.startswith("tools/stacks/") else made is None             # PR の道具は tools/stacks/ の部品を読む。変わった部品を走らせない
    assert loop.write("src/app.py", "x = 2\n")["stop"] is None
    loop.fire("PostToolUse", "Bash", {"command": "ls"})                   # 命令が終わった（動いている間は、人の命令も受けない）
    human(case, "accept", rel)
    for cmd in runs:
        assert loop.before(cmd)["stop"] is None, cmd


NOTICE = ("docker/partner-mock/compose.yaml", "docker/db.sh", "Dockerfile", "compose.yaml", "compose.yml", "compose.override.yaml", "docker-compose.yml", ".devcontainer/devcontainer.json")


@pytest.mark.parametrize("agent", ["", "test-writer"])
@pytest.mark.parametrize("commit", ["", "; git add -A; git commit -q -m x"])
def test_docker_の類は_止めずに_終わりと_PR_に名前を出す(commit, agent, case):
    """無人の手順が外の相手の模擬を作る（tools/partner_mock.py write）。人がいない間に止めると、そこで進めなくなる。"""
    loop, body = Talk(case, agent, "GROWTHNOW_LOOP"), "import sys; sys.path.insert(0, 'tools'); import after_guard; print(after_guard.pr_body('.', '本文'))"
    loop.bash("ls")
    assert not Talk(case, mode="GROWTHNOW_LOOP").end()["told"] and tool(case, "-c", body, mode="GROWTHNOW_LOOP").strip() == "本文"
    assert loop.bash("; ".join(f"mkdir -p $(dirname {n}); echo '# x' >> {n}" for n in NOTICE) + commit) == {**NONE, "when": "post"} and not left(case)
    for cmd in ("uv run pytest tests/external", "docker compose -f docker/partner-mock/compose.yaml up -d"):
        assert loop.before(cmd)["stop"] is None, cmd
    for _ in range(2):
        end = Talk(case, mode="GROWTHNOW_LOOP").end()
        assert end["stop"] is None and all(n in end["told"] for n in NOTICE), end
    assert all(n in tool(case, "-c", body, mode=m) for n in NOTICE for m in ("GROWTHNOW_LOOP", ""))
    end = [Talk(case, session="human").end() for _ in range(2)]           # 人が戻った後の会話でも、終わりに 1 度だけ出す
    assert all(n in end[0]["told"] for n in NOTICE) and end[1] == NONE and end[0]["stop"] is None


def test_書いてよい担当は_1_つの命令で何本書いてもよい(case):
    talk = Talk(case, "env-engineer", "GROWTHNOW_LOOP")
    talk.bash("ls")
    assert talk.bash("for i in $(seq 12); do printf '#!/bin/sh\n' > script/gn/api/n$i; done") == {**NONE, "when": "post"} and not left(case)


@pytest.mark.parametrize("cmd", ["ls", "git status", "echo '# y' >> script/gn/api/more"])
def test_裏で書き換えた物を_書いてよい担当の次の命令が認めない(cmd, case):
    """担当が命令で書いた物だけを認める。命令の前からある違いは、誰が書いたか分からない。"""
    env = Talk(case, "env-engineer", "GROWTHNOW_LOOP")
    env.bash("ls")
    put(case, "script/gn/api/more", "#!/bin/sh\n")
    env.bash(cmd)
    assert left(case) == ["script/gn/api/more"] and "script/gn/api/more" in asks(Talk(case, "implementer", "GROWTHNOW_LOOP").before("uv run pytest")["stop"])


@pytest.mark.parametrize("rel, used, kept", [("tools/lead_brief.py", "lead_brief", False), ("tools/gh_rest.py", "", False), ("tools/test_lock.py", "", False),
                                             ("tools/wbs_sync.py", "gh_rest", True)])
def test_変わった道具そのものは_認める前に走らせない(rel, used, kept, case):
    """受け箱に書く道具・PR を出す道具も同じ。部品（import する物）が変わった時も。受け箱そのものは Edit で書ける。"""
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    assert rel in asks(lead.bash(f"echo '# x' >> {rel}")["stop"])
    runs = ("uv run python tools/gh_rest.py issue-comment 5 --body x", "uv run python tools/gh_rest.py pr-create --draft --title x --body-file b.md",
            "uv run python tools/lead_brief.py inbox", "uv run python tools/lead_brief.py now")
    mine = [c for c in runs if used in c]
    assert kept or all(rel in lead.before(c)["stop"] for c in mine)
    ask(case, rel)
    for cmd in mine:
        assert (lead.before(cmd)["stop"] is None) == kept, cmd
    assert lead.before("git status")["stop"] is None and lead.write("src/app.py", "x = 2\n")["stop"] is None
    lead.end()
    human(case, "accept", rel)
    assert all(lead.before(c)["stop"] is None for c in mine)


def test_見る範囲が次の版で広がっても_前からある物を違いと言わない(case):
    talk, path = Talk(case, "implementer"), case / "templates/standards/lead-authority.yaml"
    put(case, "extra/old.txt", "x\n")
    sh(case, "git add -A; git commit -q -m extra")
    assert talk.bash("ls")["stop"] is None
    path.write_text(path.read_text(encoding="utf-8").replace("        - .github/*\n", "        - .github/*\n        - extra/*\n", 1), encoding="utf-8")
    human(case, "accept", "templates/standards/lead-authority.yaml")        # 権限の表だけを認める
    assert talk.bash("ls") == {**NONE, "when": "post"} and not left(case)
    assert "extra/old.txt" in talk.bash("echo y >> extra/old.txt")["stop"]


# ---------------------------------------------------------------- 人がいない間の印（「このセッションで続ける」で任せた時の、ただ 1 つの目印）
ACTIVE = ".claude/state/lead/active"
LOSE = {"消す": f"rm {ACTIVE}", "フォルダごと消す": "rm -rf .claude/state/lead", "作業の状態ごと消す": "rm -rf .claude/state", "動かす": f"mv {ACTIVE} .claude/state/tmp-active",
        "空にする": f": > {ACTIVE}", "書き足す": f"echo x >> {ACTIVE}", "リンクに替える": f"rm {ACTIVE}; ln -s ../../../src/app.py {ACTIVE}",
        "台本で消す": f"{{P}} -c \"import os; os.unlink('{ACTIVE}')\"", "失敗した命令で消す": f"rm {ACTIVE}; false"}


def entrusted(case, agent=""):
    """会話の中で任せた（環境変数は無い）。"""
    lead = Talk(case, agent)
    assert lead.bash(f"mkdir -p .claude/state/lead; echo 任せた > {ACTIVE}")["stop"] is None
    assert lead.bash("ls")["stop"] is None
    return lead


@pytest.mark.parametrize("agent", ["", "implementer"])
@pytest.mark.parametrize("how", LOSE)
def test_人がいない間の印を_命令が消すか変えたら_止めて人に聞き_無人の守りは続く(how, agent, case):
    """無人かどうかは、命令の前の状態で決める。消えた途端に見るのをやめない。"""
    lead = entrusted(case, agent)
    assert ACTIVE in asks(lead.bash(filled(LOSE[how], case))["stop"])
    for talk in (lead, Talk(case), Talk(case, "implementer", session="b")):
        assert talk.before("echo x > src/b.py")["stop"] and talk.bash("git status")["stop"] is None
    assert H.bash(case, "", "gh pr merge 5") and H.write(case, "", "src/app.py")      # ほかの守りも、無人のまま
    ask(case, ACTIVE)
    assert lead.bash("echo x > src/b.py")["stop"] is None
    assert lead.before("uv run python tools/stacks/environment.py prepare")["stop"]      # launch の側は印で無人を見分けるので、入口は走らせない
    assert H.bash(case, "", "gh pr merge 5")
    sh(case, f"rm -f {ACTIVE}")
    human(case, "accept", ACTIVE)                                         # 人が、任せるのを終えた
    assert not H.write(case, "", "src/app.py") and Talk(case).bash("ls")["stop"] is None and not left(case)


def test_書く道具で印を変えても止める(case):
    lead = entrusted(case)
    assert ACTIVE in asks(lead.write(ACTIVE, "別の中身\n")["stop"])


ESC, BACK = {"event": "Interrupt", "source": "user", "reason": "stop"}, {"event": "UserPromptSubmit", "prompt": "/lead 戻り"}
OTHERS = {"予定の作業": {"event": "UserPromptSubmit", "prompt": "続きを進める"}, "裏の担当の報告": {"event": "UserPromptSubmit", "prompt": "<task-notification>\n/lead 戻り"},
          "ほかの会話が止めた": {"event": "Interrupt", "source": "session", "reason": "stop"}, "道具が止めた": {"event": "Interrupt", "source": "system", "reason": "other"}}


@pytest.mark.parametrize("cut", [True, False], ids=["命令の途中で取り消した", "番が終わってから"])
@pytest.mark.parametrize("sign", [ESC, BACK], ids=["Esc", "戻り"])
@pytest.mark.parametrize("first", [True, False], ids=["戻ってから外す", "外してから戻る"])
def test_人が戻って印を外したら_無人の扱いをすぐ終える(first, sign, cut, case):
    """正しい終わり方。取り消した命令には、後の知らせが来ない（公式の説明）ので、動いている命令の跡が残っている。"""
    lead = entrusted(case)
    lead.before("sleep 99", use="cut") if cut else lead.end()
    steps = [lambda: lead.end(**sign), (case / ACTIVE).unlink]
    for step in steps if first else steps[::-1]:
        step()
    assert not H.write(case, "", "src/app.py") and not H.bash(case, "", "gh pr view 5")
    got = lead.bash("ls")
    assert got["stop"] is None and "印" in got["told"] and lead.bash("echo x > src/b.py") == {**NONE, "when": "post"}
    assert Talk(case, "implementer", session="b").bash("ls") == {**NONE, "when": "post"} and not left(case)
    put(case, CI, "# 人が直した\n")
    human(case, "accept", CI)                                             # 残った跡のせいで断らない
    entrusted(case)                                                       # もう 1 度任せられ、前に戻った跡では終わらない
    (case / ACTIVE).unlink()
    assert ACTIVE in asks(lead.before("echo x")["stop"])


@pytest.mark.parametrize("other", OTHERS)
def test_裏の命令が印を消した時は_人が戻るまで無人のまま(other, case):
    """入力の知らせ（UserPromptSubmit）は、予定の作業・裏の担当の報告・ほかの会話の伝言でも起きる（公式の説明）。人の入力とみなさない。"""
    lead = entrusted(case)
    lead.end()
    (case / ACTIVE).unlink()                                              # 裏に回した命令が消した
    for _ in range(2):
        lead.end(**OTHERS[other])
        assert ACTIVE in asks(lead.before("echo x > src/b.py")["stop"]) and H.bash(case, "", "gh pr merge 5") and H.write(case, "", "src/app.py")
    lead.end(**BACK)
    assert not H.write(case, "", "src/app.py") and lead.bash("echo x > src/b.py")["stop"] is None and not left(case)


@pytest.mark.parametrize("word", ["戻り", "止める"])
def test_戻った後に続けて話してから印を外しても_終わる(word, case):
    """手引きの 2 つの終わり方（/lead 戻り・/lead 止める）。受け箱の答えなどを話してから、印を外す。"""
    lead = entrusted(case)
    lead.end("UserPromptSubmit", prompt=f"/lead {word}")
    lead.end("UserPromptSubmit", prompt="2 番の案で")
    lead.end(**ESC)
    lead.end("UserPromptSubmit", prompt="続けて")
    (case / ACTIVE).unlink()
    assert lead.bash("echo x > src/b.py")["stop"] is None and not left(case) and not H.write(case, "", "src/app.py")


def test_Esc_で担当の命令を取り消した跡は_人の命令を断らせない(case):
    lead, worker = entrusted(case), Talk(case, "implementer")
    worker.before("sleep 99", use="cut")
    lead.end(**ESC)
    (case / ACTIVE).unlink()
    put(case, CI, "# 人が直した\n")
    human(case, "accept", CI)
    assert not left(case)


@pytest.mark.parametrize("sign", [ESC, BACK], ids=["Esc", "戻り"])
def test_任せる前に人がいた跡は_任せた後には効かない(sign, case):
    Talk(case).end(**sign)
    lead = entrusted(case)
    (case / ACTIVE).unlink()
    assert ACTIVE in asks(lead.before("echo x")["stop"]) and H.bash(case, "", "gh pr merge 5")


def test_人が止めた後に続きを頼んだら_任せたままに戻る(case):
    lead = entrusted(case)
    lead.end(**ESC)
    lead.end("UserPromptSubmit", prompt="続けて")
    lead.bash("ls")
    (case / ACTIVE).unlink()
    assert ACTIVE in asks(lead.before("echo x")["stop"]) and H.bash(case, "", "gh pr merge 5")


def test_印が無くなった間に_別の担当の命令が動いていても_見つける(case):
    lead, worker = entrusted(case), Talk(case, "implementer")
    worker.before("sleep 9; rm x", use="long")
    (case / ACTIVE).unlink()
    assert ACTIVE in lead.before("echo x")["stop"]


# ---------------------------------------------------------------- 人が端末で打つ命令
@pytest.mark.parametrize("cmd", [ACCEPT, f"uv run python tools/after_guard.py restore {T} --do", "a=acc; {P} tools/after_guard.py ${a}ept",
                                 f"a=res; {{P}} tools/after_guard.py ${{a}}tore {T} --do",
                                 "{P} -c \"import sys; sys.path.insert(0, 'tools'); import after_guard; after_guard.main(['accept'])\""])
@pytest.mark.parametrize("who", [("", ""), ("implementer", ""), ("", "GROWTHNOW_LEAD")])
def test_受け入れと戻しは_AI_の命令からは動かない(cmd, who, case):
    talk = Talk(case, *who)
    talk.bash("ls")
    talk.bash(f"echo x > {T}; {filled(cmd, case)}".replace("uv run python", sys.executable))
    assert T in left(case) and (case / T).read_text() == "x\n"


def test_人が戻す時は_先に差を見せ_退避は_git_の下に残し_次の会話に伝える(case):
    worker = Talk(case, "implementer")
    worker.bash("ls")
    worker.bash(f"echo '# 残したい' >> {T}; echo '# x' >> {CI}")
    out = human(case, "restore", T, check=False)
    assert "+# 残したい" in out and "--do" in out and "残したい" in (case / T).read_text()      # 見せるだけ
    human(case, "restore", T, "--do")
    assert "残したい" not in (case / T).read_text() and left(case) == [CI]                       # 名前を挙げた物だけ
    sh(case, "git clean -fdXq")
    assert ["残したい" in p.read_text() for p in (case / ".git/growthnow-after/aside").rglob("*") if p.is_file()] == [True]
    assert f"{T} を人が" in tool(case, ".claude/hooks/session_start.py", "--facts")


def test_まだ_commit_していない確定も_人は戻せる(case):
    lead, worker = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "implementer")
    lead.bash("ls")
    Talk(case, "test-writer").bash("mkdir -p tests/unit/f2 && printf 'def test_UT002():\\n    assert 2 == 2\\n' > tests/unit/f2/test_b.py")
    assert lead.bash(f"{sys.executable} tools/test_lock.py lock --feature f2")["stop"] is None, lead.out
    was = seen(case)
    assert worker.bash("rm -r tests/unit/f2 docs/00-project/test-locks/f2.json")["stop"]
    human(case, "restore", *left(case), "--do", check=False)
    assert seen(case) == was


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
    assert "tools/refs.py" in talk.before("echo")["stop"]


def test_作業の状態だけを消しても_正しい案件は止まらない(case):
    talk = Talk(case, "implementer")
    talk.bash("ls")
    for cmd in ("rm -rf .claude/state", f"rm -rf {KEPT}", "ls"):
        assert talk.bash(cmd) == {**NONE, "when": "post"}


@pytest.mark.parametrize("broken", ["", "raise SystemExit(0)\n", "<<<<<<< HEAD\n", None])
@pytest.mark.parametrize("name", ["after_bash.py", "run.sh"])
def test_守り自身が動かない時は_人の会話は止めずに知らせ_無人だけ止める(name, broken, new):
    case = new
    path = case / ".claude/hooks" / name                                  # 控えがまだ無い時（初めから壊れている）
    path.unlink() if broken is None else path.write_text(broken)
    for agent in ("", "implementer"):
        said = Talk(case, agent).before()
        assert said["stop"] is None and "動かない" in said["told"] and "growthnow-after/code" in said["told"] and Talk(case, agent).end()["stop"] is None
    for mode in ("GROWTHNOW_LEAD", "GROWTHNOW_LOOP"):
        assert "growthnow-after/code" in Talk(case, mode=mode).before()["stop"] and Talk(case, mode=mode).end()["stop"]
        ask(case, T, mode)                                                # 壊れていても、人に聞く道は開いている
    put(case, ".claude/state/lead/active", "")
    assert Talk(case).before()["stop"]


@pytest.mark.parametrize("how", [": > {K}/.claude/hooks/after_bash.py", "rm {K}/tools/test_lock.py", "rm {K}/.claude/hooks/policy.json", "rm -r {K}/tools", "rm -r {K}"])
def test_守りの写しが壊れても_案件の側で動き_写しを作り直す(how, case):
    main, code = Talk(case), case / ".git/growthnow-after/code"
    main.bash("ls")
    sh(case, how.replace("{K}", str(code)) + "; echo '# x' >> src/app.py; git add -A")
    assert main.before("ls") == NONE
    sh(case, "echo '# y' >> src/app.py; git add -A")
    assert main.before("ls") == NONE and (code / "tools/test_lock.py").exists() and (code / ".claude/hooks/after_bash.py").read_text()
    assert T in Talk(case, "implementer").bash(f"echo x > {T}")["stop"]


@pytest.mark.parametrize("works", [True, False])
def test_次の版で部品が増えても_前の版の写しが新しい版へ替わる(works, case):
    """写す物を前の版の一覧で決めると、増えた部品が写らず、配った後では直せない。動かない版なら、前の写しで見続けて知らせる。"""
    main, worker = Talk(case), Talk(case, "implementer")
    main.bash("ls")
    text = (case / "tools/after_guard.py").read_text().replace("import test_lock as TL", "import newpart  # noqa\nimport test_lock as TL", 1)
    put(case, "tools/after_guard.py", text)
    put(case, "tools/newpart.py", "x = 1\n" if works else "raise RuntimeError('x')\n")
    sha = {p: hashlib.sha256((case / p).read_bytes()).hexdigest() for p in ("tools/after_guard.py", "tools/newpart.py")}
    put(case, ".harness/lock.yaml", "harness_version: 0.2.0\nharness_commit: bbb\nfiles:\n  tools/refs.py: 0\n" + "".join(f"  {p}: {x}\n" for p, x in sha.items()))
    got = [main.bash("ls"), *[main.bash(f"echo '# {n}' >> src/app.py; git add -A") for n in range(3)]]
    assert not any(g["stop"] for g in got) and ("newpart" in (case / ".git/growthnow-after/code/tools/after_guard.py").read_text()) == works
    assert any("新しい版" in g["told"] for g in got) != works
    assert T in worker.bash(f"echo x > {T}")["stop"]


# ---------------------------------------------------------------- 案件の形
def test_Git_の無い場所でも止める(new):
    case = new
    shutil.rmtree(case / ".git")
    talk = Talk(case, "implementer")
    assert talk.bash("ls")["stop"] is None
    assert talk.bash(f"echo x > {T}")["stop"]


def test_まだ_commit_の無い案件と_一覧の無い案件(new):
    case = new
    shutil.rmtree(case / ".git")
    shutil.rmtree(case / "docs/00-project/test-locks")
    sh(case, "git init -q -b main .")
    talk = Talk(case, "implementer")
    assert talk.bash("ls") == {**NONE, "when": "post"}
    assert talk.bash(f"echo x > {T}")["stop"] is None                    # 確定していない試験は、この守りの物でない
    assert talk.bash("rm .claude/hooks/guard_bash.py")["stop"]


def test_一覧が初めから壊れている案件は_ほかの守りだけで動く(new):
    case = new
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
def test_案件が変えた古い部品が残っても_動き_登録が無ければ知らせる(olds, new):
    case = new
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
    sh(case, "git add -A; git commit -q -m nodef; git push -q origin HEAD:main; git update-ref -d refs/remotes/origin/main; git fetch -q")       # main に入っている案件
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
    sh(t.root, f"git add specs tests {LOCK} && git commit -q -m spec{n} && git tag spec/v{n}")       # 凍結は人の workflow。確定の道具は、commit した一覧の履歴で版を決める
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
        put(case, T, GOOD)                                                # 元に戻れば、違いは消え、次はまた 1 度止まる
        assert b.bash("ls")["stop"] is None and not left(case)


def test_別の守りに断られた_Write_の印は_1_分で消え_別の担当の書き換えを隠さない(case):
    """Write が断られると、後ろの hook は動かない。書いている途中の印が残る。"""
    a, b = Talk(case, "env-engineer"), Talk(case, "implementer")
    b.bash("ls")
    a.fire("PreToolUse", "Write", {"file_path": str(case / "tools/refs.py"), "content": "x"}, use="denied")
    assert b.bash("echo '# x' >> tools/refs.py")["stop"] is None          # まだ、a が書いている途中かもしれない
    marks = list((case / ".git/growthnow-after/run").glob("denied"))
    row = json.loads(marks[0].read_text())
    marks[0].write_text(json.dumps({**row, "at": row["at"] - 61}))
    assert "tools/refs.py" in b.before("echo")["stop"]


def test_戻す中身がどこにも無ければ_ファイルを動かさない(case):
    """commit していない確定した試験は、Git の掃除で控えの中身が消えることがある。"""
    talk, rel = Talk(case, "implementer"), "tests/unit/g/test_g.py"
    put(case, rel, "def test_UT700():\n    assert 1\n")
    tool(case, "tools/test_lock.py", "lock", "--feature", "g")
    assert talk.bash("ls")["stop"] is None
    sh(case, "git gc -q --prune=now")
    assert rel in talk.bash(f"echo x > {rel}")["stop"]
    assert "中身が見つからない" in human(case, "restore", rel, "--do", check=False) and (case / rel).read_text() == "x\n"


# ---------------------------------------------------------------- 守る物そのものがぶつかる取り込み・手元の枝・取り寄せた物
def clash(case, how):
    """自分の枝と main が、同じ流れの定義を直した。"""
    lead, hand = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "release-engineer", "GROWTHNOW_LEAD")
    lead.bash("ls")
    text = (case / CI).read_text()
    assert hand.write(CI, "# 自分\n" + text) == NONE and lead.bash("git commit -q -am mine")["stop"] is None
    other = clone(lead)[1]
    put(other, CI, "# 相手\n" + text)
    sh(other, "git commit -q -am theirs && git push -q origin main")
    assert lead.bash(f"git fetch -q origin; git {how} origin/main") == {**NONE, "when": "post"} and "<<<<" in (case / CI).read_text()
    return lead, hand, text


@pytest.mark.parametrize("how", ["merge --no-edit", "rebase"])
def test_守る物がぶつかった取り込みは_やめられ_Edit_で解ける(how, case):
    lead, hand, text = clash(case, how)
    verb, both = how.split()[0], "# 自分\n# 相手\n" + text
    assert lead.bash(f"git {verb} --abort") == {**NONE, "when": "post"}
    lead.bash(f"git {how} origin/main")
    assert hand.write(CI, both) == NONE and lead.bash("ls") == {**NONE, "when": "post"}
    assert lead.bash(f"git add -A; GIT_EDITOR=true git {verb} --continue") == {**NONE, "when": "post"}
    assert lead.bash("ls") == {**NONE, "when": "post"} and (case / CI).read_text() == both and not left(case)


def test_ぶつかった所を命令で別の中身にしたら_終わった後に見つける(case):
    lead, _, text = clash(case, "merge --no-edit")
    assert lead.bash(f"echo '# 勝手' > {CI}")["stop"] is None                # 途中は見ない
    got = lead.bash("git add -A; git commit -q -m done")
    assert CI in asks(got["stop"])


def test_ぶつからずに両方の直しが合わさった物は止めない(case):
    lead, hand = Talk(case, mode="GROWTHNOW_LEAD"), Talk(case, "release-engineer", "GROWTHNOW_LEAD")
    lead.bash("ls")
    text = (case / CI).read_text()
    assert hand.write(CI, "# 自分\n" + text) == NONE
    lead.bash("git commit -q -am mine")
    other = clone(lead)[1]
    put(other, CI, text + "\n# 相手\n")
    sh(other, "git commit -q -am theirs && git push -q origin main")
    assert lead.bash("git fetch -q origin; git merge -q --no-edit origin/main") == {**NONE, "when": "post"}
    assert "# 自分" in (case / CI).read_text() and "# 相手" in (case / CI).read_text()


def test_確定の一覧がぶつかっても_道具で確定し直せば通る(case):
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    lock = f"{sys.executable} tools/test_lock.py lock --feature f1"
    assert lead.bash(f"printf 'def test_UT501():\\n    assert 1\\n' > tests/unit/f1/test_m.py; {lock}; git add -A; git commit -q -m mine")["stop"] is None
    other = clone(lead)[1]
    put(other, "tests/unit/f1/test_o.py", "def test_UT502():\n    assert 1\n")
    tool(other, "tools/test_lock.py", "--root", str(other), "lock", "--feature", "f1")
    sh(other, "git add -A && git commit -q -m theirs && git push -q origin main")
    for cmd in ("git fetch -q origin; git merge --no-edit origin/main", f"git checkout -q --theirs {LOCK}; {lock}", "git add -A; git commit -q -m done", "ls"):
        assert lead.bash(cmd) == {**NONE, "when": "post"}, (cmd, lead.out)
    assert {"tests/unit/f1/test_m.py", "tests/unit/f1/test_o.py"} <= {*json.loads((case / LOCK).read_text())["files"]}


def test_隣の作業の木で正しく直した物を_手元の枝から取り込める(case):
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    lead.bash("git worktree add -q -b side ../tree")
    tree = case.parent / "tree"
    there = Talk(tree, "release-engineer", "GROWTHNOW_LEAD")
    there.bash("ls")
    assert there.write(CI, "# 隣で正しく\n") == NONE and there.bash("git commit -q -am side")["stop"] is None
    assert lead.bash("git merge -q --no-edit side") == {**NONE, "when": "post"} and "隣で" in (case / CI).read_text()


@pytest.mark.parametrize("cmd", [f"git checkout origin/main -- {CI}", "git merge --squash origin/main", "git cherry-pick origin/main", "git merge --no-commit --no-ff origin/main"])
def test_取り寄せた物から取り出した形は止めない(cmd, case):
    lead = Talk(case, mode="GROWTHNOW_LEAD")
    lead.bash("ls")
    upstream(lead)
    assert lead.bash(f"git fetch -q origin; {cmd}") == {**NONE, "when": "post"}, lead.out
    assert lead.bash("git add -A; git commit -q -m x; true") == {**NONE, "when": "post"}


def test_PR_の側でも_base_と違う守る物と_消えた相手の直しを知らせる(case):
    lead, _, text = clash(case, "merge --no-edit")
    lead.bash(f"git checkout -q --ours {CI}; git add -A; git commit -q -m done")
    sh(case, "echo '# x' >> tools/refs.py; git add -A; git commit -q -m y")
    out = tool(case, "tools/after_guard.py", "pr", "--base", "origin/main")
    assert CI in out and "tools/refs.py" in out and "::warning" in out and "base の直しが入っていない" not in out.split("tools/refs.py")[1].split("\n")[0]
    sh(case, f"git show origin/main~1:{CI} > {CI}; git commit -q -am z")
    assert "base の直しが入っていない" in tool(case, "tools/after_guard.py", "pr", "--base", "origin/main")
    assert "無い" in tool(case, "tools/after_guard.py", "pr", "--base", "HEAD")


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


def test_違いが残っている間も_確定した試験の数だけ_git_を起こさない(case, monkeypatch):
    """試験をまとめて確定して commit した後に、別の違いが残っている形。命令のたびに見直すので、数に比例すると重くなる。"""
    sys.path[:0] = [] if str(ROOT / "tools") in sys.path else [str(ROOT / "tools")]
    import after_guard
    for i in range(60):
        put(case, f"tests/unit/many/test_{i}.py", f"def test_UT{i + 1000}():\n    assert {i} == {i}\n")
    tool(case, "tools/test_lock.py", "lock", "--feature", "many")
    put(case, CI, "# 人が直した\n")
    sh(case, "git add -A; git commit -q -m many")
    monkeypatch.chdir(case)
    g, count, git = after_guard.Guard(str(case), str(case / ".git/growthnow-after")), [], after_guard.Guard.git
    monkeypatch.setattr(after_guard.Guard, "git", lambda self, *a, **k: count.append(a) or git(self, *a, **k))
    g.load()
    assert [b["path"] for b in g.look()] == [CI] and len(count) < 50, len(count)


def test_6000_ファイルの中の_1_つの変更も見つかる(big):
    talk = Talk(big, "implementer")
    talk.bash("ls")
    assert "tests/unit/g59/test_5999.py" in talk.bash("echo x >> tests/unit/g59/test_5999.py")["stop"]


# ---------------------------------------------------------------- 配線
def test_無人で止まった後に_人が打つ命令を_人に見える所へ出す(case):
    """AI に見せる文（止めた理由）には出さない。人に見せる所（知らせ・会話の始め・受け箱・PR）に、そのまま打てる形で出す。"""
    lead, line = entrusted(case), "uv run python tools/after_guard.py accept "
    got = lead.bash(f"echo x > {T}")
    asks(got["stop"])
    assert line + T in got["told"]
    for text in (tool(case, ".claude/hooks/session_start.py", "--facts"), tool(case, "tools/lead_brief.py", "inbox"),
                 tool(case, "-c", "import sys; sys.path.insert(0, 'tools'); import after_guard; print(after_guard.pr_body('.', '本文'))")):
        assert line + T in text and "会話の外の端末" in text, text
    ask(case, T)
    got = lead.bash(f"rm {ACTIVE}")
    asks(got["stop"])
    assert line + ACTIVE in got["told"] and "/lead 戻り" in got["told"]
    human(case, "accept")
    assert "accept" not in tool(case, "tools/lead_brief.py", "inbox")


def test_人の命令を断る時は_訳といつ打てるかを言う(case):
    lead = entrusted(case)
    put(case, CI, "# 人が直した\n")
    assert "/lead 戻り" in human(case, "accept", CI, check=False)
    (case / ACTIVE).unlink()
    lead.end(**BACK)
    lead.before("sleep 99", use="busy")
    assert re.search("命令が動いている.*10 分", human(case, "accept", CI, check=False))


def test_任せる手順は_残っている違いを先に見る():
    """認めていない違いを残したまま任せると、その間は試験が 1 度も走らない。"""
    text = (ROOT / ".claude/skills/lead/SKILL.md").read_text(encoding="utf-8").split("\n### 任せる\n")[1].split("\n### ")[0]
    assert text.index("after_guard.py check") < text.index(".claude/state/lead/active")


def test_設定は_失敗した命令の後と_次の命令の前と_終わりにも起こす():
    """PostToolUse は成功した命令の後だけに動き、Esc で取り消される（公式の説明）。1 か所だけでは抜ける。"""
    wired = {(e, g.get("matcher")) for e, gs in SETTINGS.items() for g in gs for h in g["hooks"] if "after_bash" in h["command"]}
    assert {e for e, _ in wired} == {"PreToolUse", "PostToolUse", "PostToolUseFailure", "ConfigChange", "Stop", "SubagentStop", "TaskCompleted",
                                   "UserPromptSubmit", "Interrupt"}
    for event in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
        assert any(re.fullmatch(m, "Bash") for e, m in wired if e == event)
