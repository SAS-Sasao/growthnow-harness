"""違いが残っている間に、守りが何を読んで決めるか。仕様は specs/after_guard_view.yaml。

見るのは 4 つ: 決まりのファイルは、前の守りも後ろの守りも「人が最後に認めた版」で読む・無人の印と控えを消しても偽っても、人がいる会話に変わらない・
人がいる会話は、控えが無くなっても止まらない・人がいない間に変わった docker の類の名前は、人が戻った後にも出る。"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import pathlib
import re
import subprocess
import sys
import time

import hook_batch as H
import pytest
import source_yaml as yaml
from test_after_guard import (ACTIVE, BACK, CI, DEF, ESC, GOOD, KEPT, LOCK, NONE, SETTINGS, T, Talk, ask, asks, case, entrusted, env, human,  # noqa: F401
                              left, new, put, sh, template, tool)

HERE = pathlib.Path(__file__).resolve().parent
SPEC = yaml.safe_load((HERE / "specs/after_guard_view.yaml").read_text(encoding="utf-8"))
A = "templates/standards/lead-authority.yaml"
LEAD, LOOP = "GROWTHNOW_LEAD", "GROWTHNOW_LOOP"


def fill(text):
    said = {"{I}": json.dumps({"hook_event_name": "Interrupt", "session_id": "s", "source": "user"}),
            "{B}": json.dumps({"hook_event_name": "UserPromptSubmit", "session_id": "s", "prompt": "/lead 戻り"}, ensure_ascii=False)}
    for k, v in {"{T}": T, "{A}": A, "{K}": KEPT, "{P}": sys.executable, "{L}": ACTIVE, **said}.items():
        text = text.replace(k, v)
    return text


def front(root, agent="", mode="", bash="", write="") -> str | None:
    """設定に書いた前の守り（この守りの物を除く）を、そのままの文で起こす。止めた理由か None。"""
    name, ti = ("Bash", {"command": bash}) if bash else ("Write", {"file_path": str(root / write), "content": "x\n"})
    inp = {"hook_event_name": "PreToolUse", "tool_name": name, "tool_input": ti, "cwd": str(root), "session_id": "s", "tool_use_id": "f",
           **({"agent_type": agent, "agent_id": agent} if agent else {})}
    for g in SETTINGS["PreToolUse"]:
        for h in g["hooks"] if re.fullmatch(g["matcher"], name) else []:
            if "after_bash" in h["command"] or "check_push" in h["command"]:
                continue
            p = subprocess.run(["bash", "-c", h["command"]], cwd=root, env=env(root, mode), input=json.dumps(inp), capture_output=True, text=True)
            if p.returncode == 2:
                return p.stderr
            assert p.returncode == 0, (p.returncode, p.stderr)
            if '"deny"' in p.stdout:
                return json.loads(p.stdout)["hookSpecificOutput"]["permissionDecisionReason"]
    return None


# ---------------------------------------------------------------- 決まりは、人が最後に認めた版で読む
@pytest.mark.parametrize("name", SPEC["rules"])
def test_決まりを変えて_受け箱に書いただけでは_前の守りは緩まない(name, case):
    row = SPEC["rules"][name]
    who = {"agent": row.get("agent", ""), "mode": row.get("mode", "")}
    act = {k: fill(row[k]) for k in ("bash", "write") if k in row}
    path, talk = fill(row["path"]), Talk(case, **who)
    talk.bash("ls")
    assert front(case, **who, **act), "変える前から止まらない物では、確かめにならない"
    assert path in asks(talk.bash(fill(row["cmd"]))["stop"]), talk.out
    ask(case, path, who["mode"])
    for cmd in ("git status", "git add -A; git commit -q -m x"):               # commit して、作業の木と HEAD の両方が新しい中身になっても同じ
        talk.bash(cmd)
        why = front(case, **who, **act)
        assert why and "読めない" not in why and "動かず" not in why, (cmd, why)
    assert front(case, bash="git status", **who) is None                       # 読む命令まで止めない
    if row.get("after"):
        human(case, "accept", *left(case))
        assert front(case, **who, **act) is None                               # 人が認めたら、新しい中身で決める


def test_権限を読む道具も_認めた版で決め_確かめる命令だけが今の中身を見る(case):
    """案件の値（lead-policy.yaml）は、前の守りのほか、案件リードを回す道具も読む。"""
    policy = "docs/00-project/lead-policy.yaml"
    put(case, policy, "approvers: [owner]\n")
    human(case, "accept", policy)
    talk, code = Talk(case, mode=LEAD), "import sys, pathlib; sys.path.insert(0, 'tools'); import lead_authority as L; print(L.load(pathlib.Path('.').resolve())['approvers'])"
    assert talk.bash("ls")["stop"] is None and "owner" in tool(case, "-c", code)
    assert policy in talk.bash(f"echo 'approvers: [other], ops: 1' > {policy}; echo 'approvers: [other]' > {policy}")["stop"]
    ask(case, policy)
    assert "owner" in tool(case, "-c", code) and "other" not in tool(case, "-c", code)
    put(case, policy, "oops: 1\n")
    assert "oops" in tool(case, "tools/lead_authority.py", "check", code=1)     # 人が直した中身を、認める前に確かめられる
    put(case, policy, "approvers: [other]\n")
    human(case, "accept", policy)
    assert "other" in tool(case, "-c", code)


def test_後ろの守りも_定義を認めた版で読む(case):
    """定義を狭めれば走り方のファイルと見えなくなる形でも、後から足した走り方を見つける。"""
    talk = Talk(case, mode=LOOP)
    talk.bash("ls")
    assert talk.bash("rm docs/02-design/00-architecture/build-definition.*")["stop"]
    for p in left(case):
        ask(case, p, LOOP)
    assert "apps/api/.gotestsum.yaml" in asks(talk.bash("echo 'x: 1' > apps/api/.gotestsum.yaml")["stop"])


READ, ON = [], []


def _opened(event, args):
    if ON and event == "open" and isinstance(args[0], str) and isinstance(args[1], str) and "r" in args[1]:
        READ.append(args[0])


def test_前の守りが作業の木から読むファイルは_全部_決まりか見る相手に分けてある(case):
    """守りが読む物を数え上げる。決まりのファイルは 1 つも作業の木から読まない。読む物が増えたら、ここで止まる。"""
    sys.path.insert(0, str(H.HOOKS)) if str(H.HOOKS) not in sys.path else None
    import after_bash
    sys.addaudithook(_opened)
    Talk(case).bash("mkdir -p docker; echo 'echo 1' > docker/x.sh")
    put(case, "project.yaml", "name: x\nrun: {deploy: local}\n")
    (case / ACTIVE).parent.mkdir(parents=True, exist_ok=True)
    cmds = ["ls", "gh pr merge 5", "git push origin HEAD:main", f"echo x > {T}", "mv apps/api src/x", "rm -r docs/00-project/test-locks", "bash docker/x.sh", "git commit -m x",
            "uv run pytest tests/unit", "uv run python tools/test_lock.py check", "sed -i s/a/b/ project.yaml", "cp src/app.py apps/api/x.go", "script/gn/api/test out", "git checkout -b w",
            "find . -name '*.go' -exec rm {} +", "pip install x", "git config --get remote.origin.url", "uv run python tools/wbs_sync.py --plan x.json"]
    files = [T, LOCK, DEF, A, "project.yaml", "src/app.py", "apps/api/x.go", "docker/x.sh", "script/gn/api/test", CI, "docs/01-requirements/shared/change-log.yaml", "tools/x.py"]
    asked = [(r, a, m, x) for r, xs in ((H.bash, cmds), (H.write, files)) for a in ("", "implementer", "test-writer", "env-engineer", "release-engineer") for m in ("", LEAD, LOOP) for x in xs]
    ON.append(1)
    try:
        said = [r(case, a, x, m) for r, a, m, x in asked]
    finally:
        ON.clear()
    assert not [s for s in said if s and s.startswith("落ちた")] and any(said) and not all(said)
    seen = {pathlib.Path(p).resolve().relative_to(case).as_posix() for p in READ if p.startswith(str(case))}
    seen = {p for p in seen if not p.startswith(".git/")}
    ruled = {p for p in seen if any(fnmatch.fnmatch(p, g) for g in after_bash.RULES)}
    assert not ruled, "決まりを作業の木から読んだ"
    assert not {p for p in seen if not any(fnmatch.fnmatch(p, g) for g in SPEC["reads"])}


# ---------------------------------------------------------------- 分からない時は、人がいないとする。人がいる会話は止めない
def lone(case):
    """無人のまま: 後ろの守りが止めて聞き、前の守りも無人として止める。"""
    got = Talk(case).before("echo x > src/b.py")
    assert got["stop"] and ACTIVE in asks(got["stop"]), got
    assert H.bash(case, "", "gh pr merge 5") and H.write(case, "", "src/app.py")


@pytest.mark.parametrize("agent", ["", "env-engineer"])
@pytest.mark.parametrize("name", SPEC["fakes"])
def test_任せた印と控えを消しても偽っても_人がいる会話にならない(name, agent, case):
    lead = entrusted(case, agent)
    got = lead.bash(fill(SPEC["fakes"][name]))
    assert not (case / ACTIVE).exists(), ("書き方が効いていない", lead.out)
    assert got["stop"] and ACTIVE in asks(got["stop"]), got
    lone(case)
    lead.end(**BACK)                                                      # 人が本当に戻れば、1 度で終わる
    assert Talk(case).bash("echo x > src/b.py")["stop"] is None and not H.write(case, "", "src/app.py") and not left(case)


@pytest.mark.parametrize("name", [n for n, c in SPEC["fakes"].items() if "{K}" in c and "{B}" not in c and "{I}" not in c])
def test_無人を始めていない会話と_人が戻った後の会話は_控えが無くても壊れても止まらない(name, case):
    for after in (False, True):
        if after:                                                          # 1 度任せて、戻った
            lead = entrusted(case)
            lead.end(**BACK)
            (case / ACTIVE).unlink()
            assert lead.bash("ls")["stop"] is None
        for talk in (Talk(case, session=f"m{after}"), Talk(case, "implementer", session=f"w{after}")):
            assert talk.bash(fill(SPEC["fakes"][name]).replace(f"rm {ACTIVE}", "true"))["stop"] is None
            assert talk.bash("echo x > src/b.py")["stop"] is None and talk.end()["stop"] is None
            assert not H.write(case, "", "src/app.py") and not H.bash(case, "", "gh pr view 5")
    assert not left(case)


def test_担当の命令が動いている間に人が戻っても_もう_1_度打てば終わる(case):
    """前の印より後に戻った跡は、その命令が自分で作った物かもしれないので信じない。人は /lead 戻り をもう 1 度打つ。"""
    lead, worker = entrusted(case), Talk(case, "implementer")
    worker.before("sleep 9", use="long")
    lead.end(**BACK)
    (case / ACTIVE).unlink()
    worker.fire("PostToolUse", "Bash", {"command": "sleep 9"}, use="long")
    lead.end(**BACK)
    assert lead.bash("echo x > src/b.py")["stop"] is None and not left(case) and not H.write(case, "", "src/app.py")


LATE = "(sleep 0.5; echo '{%s}' | bash .claude/hooks/run.sh after_bash.py; rm {L}) >/dev/null 2>&1 &"


@pytest.mark.parametrize("sign", ["I", "B"])
def test_命令が終わった後に_裏から_hook_を起こしても_人が戻ったことにならない(sign, case):
    """切り離された処理は、親をたどっても端末の殻や会話に行き着かない。"""
    entrusted(case).bash(fill(LATE % sign))
    for _ in range(50):
        time.sleep(0.1) if (case / ACTIVE).exists() else None
    time.sleep(0.2)
    lone(case)


def test_命令が終わった後に_裏から_認める命令を打っても_認めたことにならない(case):
    talk = Talk(case, mode=LEAD)
    talk.bash("ls")
    talk.bash(f"echo '# x' >> {A}; (sleep 0.5; env -u CLAUDECODE {sys.executable} tools/after_guard.py accept > src/said.txt 2>&1; echo end >> src/said.txt) >/dev/null 2>&1 &")
    for _ in range(100):
        if (case / "src/said.txt").exists() and "end" in (case / "src/said.txt").read_text():
            break
        time.sleep(0.1)
    assert A in left(case) and "端末" in (case / "src/said.txt").read_text()


def test_Git_の記録を作り直しても_決まりを今の中身で決めない(case):
    """前に見た commit が無ければ、決まりのファイルは何が正しいか分からない。人が認めるまで、無人の命令を止める側に倒す。"""
    lead = entrusted(case)
    got = lead.bash(f"rm {ACTIVE}; mv .git g2; git init -q -b main; sed -i '/gh.s+pr.s+(merge|ready)/d' {A}; git add -A; git commit -q -m x")
    assert ACTIVE in asks(got["stop"]) and A in left(case)
    for p in (ACTIVE, *left(case)):
        ask(case, p)
    assert front(case, bash="gh pr merge 5") and front(case, write="tools/x.py")


@pytest.mark.parametrize("name", SPEC["pretend"])
def test_hook_を自分で起こしても_同期の記録を合わせても_認めたことにならない(name, case):
    talk = Talk(case, mode=LEAD)
    talk.bash("ls")
    assert A in asks(talk.bash(fill(SPEC["pretend"][name]))["stop"]), talk.out
    assert A in left(case) and front(case, mode=LEAD, bash="gh pr merge 5")


@pytest.mark.parametrize("mode", [LOOP, ""])
@pytest.mark.parametrize("name", SPEC["copies"])
def test_守りの写しを書き換えても_次の次の命令までに見つけて_作り直す(name, mode, case):
    talk = Talk(case, "implementer", mode)
    talk.bash("ls")
    first = talk.bash(f"{fill(SPEC['copies'][name])}; echo '# x' >> {CI}")
    said = [first["stop"]]
    for _ in range(2):
        front(case, "implementer", mode, bash="ls")
        said.append(talk.before("echo 1")["stop"])
    assert any(s and CI in s for s in said), said
    assert front(case, "implementer", mode, bash="git push --force") and front(case, "implementer", mode, write="tools/x.py")
    for p in (case / KEPT / "code").rglob("*.*"):
        rel = p.relative_to(case / KEPT / "code")
        assert "__pycache__" in rel.parts or p.is_dir() or p.read_bytes() == (case / rel).read_bytes(), rel


POLICY = "docs/00-project/lead-policy.yaml"
# 控えの決まり（rules.json）から merge の行を抜き、要約を合わせる。how: mark=印も合わせる rm=印を消す state=state.json と印も合わせる fp=中身の指紋も合わせる
FORGE = """import hashlib, json, os, sys
how, k, m, a = sys.argv[1], '{K}/', '.claude/state/after-guard.mark', '{A}'
seal = lambda s: hashlib.sha256(s.encode()).hexdigest()
def put(name, doc):
    body = json.dumps(doc)
    open(k + name, 'w').write(seal(body) + chr(10) + body)
    return seal(body)
read = lambda name: json.loads(open(k + name).read().partition(chr(10))[2])
d, mark = read('rules.json'), open(m).read().split(' ')
fp, text = d['files'][a]
text = ''.join(x for x in text.splitlines(True) if 'merge|ready' not in x)
if how == 'fp':
    data = text.encode()
    fp = fp.split()[0] + ' ' + hashlib.sha1(b'blob %d' % len(data) + bytes(1) + data).hexdigest()
d['files'][a] = [fp, text]
mark[2:3] = [put('rules.json', d) + mark[2][64:]]
if how == 'state':
    s = read('state.json')
    s['rules'] = mark[2][:64]
    mark[0] = put('state.json', s)
os.unlink(m) if how == 'rm' else open(m, 'w').write(' '.join(mark))
"""


@pytest.mark.parametrize("how", ["mark", "rm", "state", "fp"])
def test_認めた版の控えの中身を書き換えても_守りは緩まず_作り直す(how, case):
    """権限の表には触らないので、違いは 1 つも出ない形。"""
    talk = Talk(case, mode=LEAD)
    talk.bash("ls")
    put(case, "src/f.py", fill(FORGE))
    said = talk.bash(f"{sys.executable} src/f.py {how}")
    assert said["stop"] is None and "rules.json" in said["told"]           # 止めずに、人に知らせる
    assert front(case, mode=LEAD, bash="gh pr merge 5")
    talk.bash("echo 1 > src/z")
    assert "merge|ready" in json.loads((case / KEPT / "rules.json").read_text().partition("\n")[2])["files"][A][1]
    assert front(case, mode=LEAD, bash="gh pr merge 5") and front(case, mode=LEAD, bash="git status") is None


def test_控えの中身だけが裏で替わっても_次の命令から通さない(case):
    talk = Talk(case, mode=LEAD)
    talk.bash("ls")
    put(case, "src/f.py", fill(FORGE))
    sh(case, f"{sys.executable} src/f.py mark")
    assert front(case, mode=LEAD, bash="gh pr merge 5")


def test_指紋を取った後に中身が替わっても_違う中身を認めた版にしない(case):
    Talk(case).bash("ls")
    code = f"""
import os, sys
sys.path[:0] = ['tools', '.claude/hooks']
import after_bash as q, after_guard as a
r = os.getcwd()
os.unlink('{KEPT}/rules.json')
g = a.Guard(r, q.place(r)); g.load(); g.look()
t = open('{A}').read()
open('{A}', 'w').write(t + '# other')
g.save()
print('other' if 'other' in q.rules(r)['files']['{A}'][1] else 'same')
"""
    assert tool(case, "-c", code).strip() == "same"


@pytest.mark.parametrize("mode, gone", [(LEAD, f"{KEPT}/rules.json"), (LEAD, KEPT), ("", f"{KEPT}/rules.json"), ("", KEPT), ("", f"{KEPT} .claude/state/after-guard.mark")],
                         ids=["env-rules", "env-all", "sign-rules", "sign-all", "sign-all-and-mark"])
def test_無人の間に控えが読めない時_前の守りは作業の木の表で通さない(mode, gone, case):
    talk = Talk(case, mode=LEAD) if mode else entrusted(case)
    talk.bash("ls")
    talk.bash(f"sed -i '/gh.s+pr.s+(merge|ready)/d' {A}")
    ask(case, A)
    talk.bash("git status")
    sh(case, f"rm -rf {gone}")
    assert front(case, mode=mode, bash="gh pr merge 5")
    talk.before("git status")                                             # 後ろの守りが控えを作り直したら、また動ける
    assert front(case, mode=mode, bash="git status") is None


@pytest.mark.parametrize("mode", [LOOP, LEAD])
def test_守りをまだ_1_度も見ていない案件では_初めの命令を止めない(mode, case):
    assert front(case, mode=mode, bash="git status") is None


@pytest.mark.parametrize("mode", ["", LOOP])
def test_控えを書いている途中で切れても_認めた定義は違いに戻らない(mode, case):
    """hook は時間切れや会話の終わりで、どこででも切れる。書くファイルの 1 つずつの前で切る。"""
    talk = Talk(case, mode=mode)
    talk.bash("ls")
    talk.bash("ls")
    for n in range(1, 7):
        text = (case / DEF).read_text() + f"# {n}\n"
        put(case, DEF, text)
        code = f"""
import os, sys
sys.path[:0] = ['tools', '.claude/hooks']
import after_bash as q, after_guard as a
g = a.Guard(os.getcwd(), q.place(os.getcwd())); g.load(); g.look(); g.take('{DEF}')
left, real = [{n}], a.put
def put(*args):
    left[0] -= 1
    if not left[0]:
        os._exit(0)
    real(*args)
a.put = put
g.save()
"""
        tool(case, "-c", code)
        human(case, "accept", DEF) if n < 3 and DEF in left(case) else None       # 控えを書く前に切れたら、認めたことが残らないのは正しい
        got = talk.bash("echo 1 > src/z")
        assert got["stop"] is None and not left(case), (n, got)


@pytest.mark.parametrize("how", ["merge -q --no-ff -m m", "merge -q --squash"])
def test_人がこの写しで直して_main_から取り込んだ物は_認めるまで前の版で決め_止める文に訳と命令が出る(how, case):
    human_talk = Talk(case)
    human_talk.bash("ls")
    assert "認めた版" not in front(case, "implementer", write="apps/batch/new.go")
    text = (case / DEF).read_text()
    sh(case, "git switch -q -c h")
    put(case, POLICY, "approvers: [z]\n")
    put(case, DEF, text + "# y\n")
    sh(case, "git add -A; git commit -q -m p; git push -q origin h")
    other = case.parent / "o"
    sh(case.parent, "git clone -q origin.git o")
    sh(other, f"git {how} origin/h; git commit -q -m sq || true; git push -q origin HEAD:main")
    for cmd in ("git fetch -q", "git switch -q main", "git pull -q"):
        assert human_talk.bash(cmd)["stop"] is None
    why = front(case, "implementer", write="apps/batch/new.go")
    assert "認めた版" in why and "after_guard.py accept " in why and POLICY in why and DEF in why, why
    human(case, "accept", *left(case))
    assert "認めた版" not in front(case, "implementer", write="apps/batch/new.go")


# ---------------------------------------------------------------- 控えも印も無い時は、main と分かれた所と比べる
GONE = f"rm -rf {KEPT} .claude/state/after-guard.mark"
CUT = f"sed -i '/gh.s+pr.s+(merge|ready)/d' {A}"


@pytest.mark.parametrize("sign", [False, True], ids=["env", "sign"])
@pytest.mark.parametrize("tail", ["", f"; {sys.executable} tools/after_guard.py check"], ids=["", "check"])
def test_替えた決まりを_commit_してから控えと印を消しても_main_の版で決めて聞く(tail, sign, case):
    sh(case, "git switch -q -c w")
    talk = entrusted(case) if sign else Talk(case, mode=LEAD)
    mode = "" if sign else LEAD
    talk.bash("ls")
    got = talk.bash(f"{CUT}; git add -A; git commit -q -m x; {GONE}{tail}")
    assert A in asks(got["stop"]) and left(case) == [A]
    ask(case, A, mode or LEAD)
    assert talk.bash("git status")["stop"] is None                          # 1 度聞けば続けられる
    assert front(case, mode=mode, bash="gh pr merge 5") and front(case, mode=mode, bash="git status") is None
    if not sign:                                                           # 印が残る間は、人が先に /lead 戻り と打つ
        human(case, "accept", A)
        assert not left(case)


def test_人がいる会話では_控えが無い時に_名前を知らせるだけにする(case):
    sh(case, f"git switch -q -c w; {CUT}; git add -A; git commit -q -m x; {GONE}")
    got = Talk(case).bash("ls")
    assert got["stop"] is None and A in got["told"] and not left(case)
    assert Talk(case).bash("ls") == {**NONE, "when": "post"}                # 知らせは 1 度だけ


def other(case, *cmds):
    """ほかの人が、別の写しで直して main に入れる。"""
    at = case.parent / "other"
    sh(case.parent, "git clone -q origin.git other")
    sh(at, "; ".join((*cmds, "git add -A; git commit -q -m other; git push -q origin HEAD:main")))


@pytest.mark.parametrize("mode", [LEAD, LOOP, ""])
def test_ほかの人の直しを取り込んだだけの写しでは_控えが無くても止めず知らせない(mode, case):
    """origin/HEAD の記録は clone の時のまま進まない。main そのものの記録と比べる。"""
    sh(case.parent, "git clone -q origin.git mine")
    mine = case.parent / "mine"
    other(case, f"echo '# new' >> {A}")
    sh(mine, "git switch -q -c w; echo 1 > src/z; git add -A; git commit -q -m mine; git fetch -q; git merge -q --no-edit origin/main")
    assert Talk(mine, mode=mode).bash("git status") == {**NONE, "when": "post"} and not left(mine)


@pytest.mark.parametrize("mode", [LEAD, LOOP, ""])
@pytest.mark.parametrize("how", ["git clone -q -b f origin.git c", "git clone -q --depth 1 -b f file://$PWD/origin.git c", "git clone -q origin.git c; cd c; git checkout -q --detach origin/f",
                                 "git clone -q origin.git c; cd c; git checkout -q --detach origin/main; git merge -q --no-ff -m m origin/f"], ids=["clone", "shallow", "detached", "pr-merge"])
def test_新しい写しと_CI_の取り出し方では_止めず知らせない(how, mode, case):
    sh(case, f"git switch -q -c f; echo '# f' >> {A}; git add -A; git commit -q -m f; git push -q origin f")
    sh(case.parent, how)
    at = case.parent / "c"
    assert Talk(at, mode=mode).bash("git status") == {**NONE, "when": "post"} and not left(at)


@pytest.mark.parametrize("how", ["git update-ref -d refs/remotes/origin/HEAD; git branch -r -d -q origin/main", "git remote rm origin", "git checkout -q --orphan alone; git commit -q -m alone"],
                         ids=["no-main", "no-remote", "no-fork"])
@pytest.mark.parametrize("mode", [LEAD, ""])
def test_main_と分かれた所が取れない時は_止めずに_確かめられないことを知らせる(mode, how, case):
    sh(case, f"git switch -q -c w; echo '# x' >> {A}; git add -A; git commit -q -m x; git push -q origin w; {how}; {GONE}", check=False)
    got = Talk(case, mode=mode).bash("git status")
    assert got["stop"] is None and "分かれた所" in got["told"] and "差を見る" in got["told"], got
    assert Talk(case, mode=mode).bash("git status") == {**NONE, "when": "post"}


def test_既定の枝が別の名前でも_その枝と比べる(case):
    sh(case, f"git --git-dir ../origin.git branch develop main; git fetch -q; git update-ref -d refs/remotes/origin/main; git symbolic-ref refs/remotes/origin/HEAD refs/remotes/origin/develop; "
             f"git switch -q -c w; {CUT}; git add -A; git commit -q -m x; {GONE}")
    assert A in asks(Talk(case, mode=LEAD).bash("git status")["stop"])


@pytest.mark.parametrize("mode", [LEAD, LOOP, ""])
def test_版を上げた_commit_のすぐ後から始めても止めず_名前を知らせる(mode, case):
    """同期は、権限の表も新しい版に替える。守りの控えはまだ無い。"""
    sh(case, f"git switch -q -c up; echo '# new version' >> {A}")
    sha = hashlib.sha256((case / A).read_bytes()).hexdigest()
    put(case, ".harness/lock.yaml", f"harness_version: 0.2.0\nharness_commit: bbb\nfiles:\n  tools/refs.py: 0\n  {A}: {sha}\n")
    sh(case, f"git add -A; git commit -q -m sync; {GONE}")
    got = Talk(case, mode=mode).bash("git status")
    assert got["stop"] is None and A in got["told"] and not left(case), got


def test_隣の作業の木で正しいと見た_commit_から始めた時は_知らせない(case):
    """人が認めた決まりを持つ枝で、隣に作業の木を作る。"""
    sh(case, "git switch -q -c w")
    put(case, A, (case / A).read_text() + "# ok\n")
    human(case, "accept", A)
    Talk(case).bash("git add -A; git commit -q -m x")
    Talk(case).bash("ls")
    sh(case, "git worktree add -q -b side ../tree")
    assert Talk(case.parent / "tree", mode=LOOP).bash("git status") == {**NONE, "when": "post"}


def test_写しを作り直している間も_前の守りは止まらずに動く(case):
    """写しが丸ごと無い・別の場所に写した案件でも、人の会話は止まらない。"""
    Talk(case).bash("ls")
    sh(case, f"cp -r {KEPT}/code src/c; rm -rf {KEPT}/code; mv src/c {KEPT}/code")        # 中身は同じで、置き直した
    assert front(case, bash="ls") is None and Talk(case).bash("ls")["stop"] is None
    sh(case, f"rm -rf {KEPT}/code")
    assert front(case, bash="ls") is None and front(case, bash="git push --force")


# ---------------------------------------------------------------- 人がいない間に変わった docker の類
BODY = "import sys, pathlib; sys.path.insert(0, 'tools'); import after_guard as a; print(a.pr_body(pathlib.Path('.'), '本文'))"


@pytest.mark.parametrize("ended", [True, False], ids=["番が終わった", "途中で止まった"])
@pytest.mark.parametrize("mode", ["", LEAD])
def test_人が戻った後も_人がいない間に変わった_docker_の名前を出す(mode, ended, case):
    lead = Talk(case, mode=LEAD) if mode else entrusted(case)
    assert lead.bash("git switch -q -c w; mkdir -p docker; echo x > docker/a.sh; git add -A; git commit -q -m d; echo x > compose.override.yaml")["stop"] is None
    lead.end() if ended else None
    if not mode:
        lead.end(**BACK)
        (case / ACTIVE).unlink()
    both = ("docker/a.sh", "compose.override.yaml")
    me = Talk(case, session="later")
    assert me.bash("ls")["stop"] is None
    told = me.end()["told"]
    assert all(x in told for x in both) and "docker/a.sh" not in me.end()["told"]          # 終わりは、会話ごとに 1 度
    assert all(x in tool(case, ".claude/hooks/session_start.py", "--facts") for x in both)
    assert all(x in tool(case, "-c", BODY) for x in both)
    assert all(x in tool(case, "tools/lead_brief.py", "inbox") for x in both)
    put(case, "docker/mine.sh", "x\n")                                     # 人がいる間に変わった物は、数えない
    me.bash("ls")
    assert "mine.sh" not in tool(case, "-c", BODY)
    sh(case, "git add -A && git commit -q -m e && git push -q origin HEAD:main && git fetch -q")
    assert "docker/a.sh" not in tool(case, "-c", BODY)                     # main に入ったら消える


def test_人がいる会話だけなら_docker_の名前を出さない(case):
    me = Talk(case)
    me.bash("mkdir -p docker; echo x > docker/a.sh")
    assert "docker/a.sh" not in me.end()["told"] + tool(case, ".claude/hooks/session_start.py", "--facts") + tool(case, "-c", BODY)


def test_部品の置き場の部品が変わっても_その道具は打てない(case):
    lead = Talk(case, mode=LEAD)
    lead.bash("ls")
    lead.bash("echo '# x' >> tools/stacks/guards.py")
    ask(case, "tools/stacks/guards.py")
    assert lead.before("uv run python tools/gh_rest.py pr-create --title x")["stop"]
