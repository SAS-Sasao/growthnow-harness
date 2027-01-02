"""守りの穴（backlog 172・161）: コマンドの前に付ける語と、取り込みの案（plan.json）の中の書き先。

人がいない間（案件リード）・人と話しているセッション・担当の 3 通りで、止まるものと通るものを確かめる。"""
import json

import pytest

from test_lead_hooks import LEAD, bash, project, run  # noqa: F401  同じ守りの呼び方を使う

HUMAN: dict = {}
W = "cp a .claude/settings.json"     # 人がいない間だけ止める書き込み

# (前置き, その後ろに W を置く形)。引数の付き方の形ごと
PREFIXES = [
    "nice", "nice -n 5", "nice -n5", "nice -5", "nice --adjustment=5", "nice --adjustment 5", "nice --", "/usr/bin/nice",
    "stdbuf -o0", "stdbuf -o 0", "stdbuf -oL -eL", "stdbuf -i0", "stdbuf --output=0", "stdbuf --output 0", "stdbuf --input=0 --error L",
    "ionice -c3", "ionice -c 3", "ionice --class=idle", "ionice --class idle", "ionice -c 2 -n 7 -t",
    "chrt 10", "chrt -f 10", "chrt -d -T 1 -P 2 0", "taskset 0x3", "taskset -c 0,1", "taskset --cpu-list 0",
    "setsid", "setsid -f", "setsid --wait", "time", "time -p", "command", "command -p", "builtin", "exec", "exec -a x", "nohup",
    "sudo", "sudo -u root", "sudo -E --", "sudo --user=root", "sudo X=1", "doas -u root",
    "timeout 5", "timeout -s KILL 5", "timeout --signal=KILL 5", "timeout -k 1 5", "timeout --preserve-status 5",
    "env", "env -i", "env -u X", "env --unset=X", "env X=1", "flock .claude/state/tmp/l", "flock -w 5 .claude/state/tmp/l",
    "xargs", "xargs -0", "xargs -I{}", "xargs -n 1", "strace -f", "strace -o .claude/state/tmp/s", "ltrace -f", "unbuffer", "chronic",
    "nice nice", "nice timeout 5 stdbuf -o0",
    "busybox", "setarch x86_64", "linux64", "unshare -r", "prlimit --nofile=10", "numactl -N 0", "chroot /", "runuser -u root --",
    "uv run", "uv run --", "uv run -q", "uv run --no-project", "uv run --only-group dev", "uv run --cache-dir .claude/state/tmp/c",
    "uv run nice", "nice uv run stdbuf -o0",
]


@pytest.mark.parametrize("prefix", PREFIXES)
def test_前置きを付けた書き込みも人がいない間は止める(prefix):
    assert bash(f"{prefix} {W}") == "deny", prefix


@pytest.mark.parametrize("cmd", [
    "nice python3 /opt/x.py", "stdbuf -o0 uv run python tools/diagrams.py --out .claude/settings.json", "ionice -c3 rm -rf x",
    "xargs python3 /opt/x.py", "eval 'cp a .claude/settings.json'", "watch -n 1 'cp a .claude/settings.json'",
    "if cp a .claude/settings.json; then :; fi", "while nice cp a .claude/settings.json; do :; done",
    "bash -c 'cp a .claude/settings.json'", "true\ncp a .claude/settings.json", "/bin/cp a .claude/settings.json",
    "env -S 'cp a .claude/settings.json'", "env --split-string='cp a .claude/settings.json'",
    "flock .claude/state/tmp/l -c 'cp a .claude/settings.json'", "time -o .claude/settings.json git status",
    "strace -o .claude/settings.json git status", "env -C .claude cp a settings.json", "sudo -D .claude cp a settings.json",
    "env --chdir=.claude cp a settings.json", "env -C /tmp uv run python tools/spec_check.py", "nice rm .claude/state/lead/active",
    "env -C .claude rm state/lead/active",
    "uv run nice python3 /opt/x.py", "uv run -w requests python /opt/x.py", "uv run -qw requests python /opt/x.py",
    "uv run --only-group dev python /opt/x.py", "uv run env PATH=.claude/state/tmp git status", "uv run nice rm .claude/state/lead/active",
    "uv run git push origin HEAD:refs/heads/main", "uv run gh secret list", "uv run bash -c 'cp a .claude/settings.json'",
    "script -qc 'cp a .claude/settings.json' /dev/null", "su -c 'cp a .claude/settings.json'",
    "su root --command='cp a .claude/settings.json'", "parallel cp a .claude/settings.json ::: x",
    "find . -maxdepth 0 -exec cp a .claude/settings.json \\;", "find . -name a -execdir rm .claude/settings.json {} +",
    "find . -name '*.json' -exec rm {} \\;", "find . -ok nice cp a .claude/settings.json \\;",
    "find . -name '*.py' -exec python3 {} \\;", "find . \\( -name a -o -name b \\) -exec rm {} \\;",
])
def test_書き方を変えた書き込みと走らせ方も人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "nice uv run pytest -q", "nice -n 5 uv run python tools/spec_check.py", "stdbuf -oL uv run pytest tests/tools",
    "ionice -c3 git status", "timeout -s KILL 60 uv run pytest", "command -v uv", "command -V rm", "time git log",
    "nohup uv run pytest", "setsid git diff", "taskset -c 0 uv run pytest", "chrt -f 10 git status", "nice cp a .claude/state/tmp/x",
    "env -C docs git status", "flock .claude/state/tmp/l uv run pytest", "git ls-files | xargs grep foo", "xargs -0 wc -l",
    "watch -n 1 git status", "echo 'nice cp a .claude/settings.json'", "if git diff --quiet; then git status; fi",
    "time -o .claude/state/tmp/t git status", "eval 'git status'",
    "uv run nice pytest -q", "uv run -q python tools/spec_check.py", "uv run --only-group dev pytest tests/unit",
    "uv run python -m pytest tests/unit", "find . -name '*.md' -exec grep -l foo {} +", "find docs -type f -exec wc -l {} \\;",
    "find .claude/state/tmp -name '*.log' -exec rm {} +", "script -qc 'git status' /dev/null", "busybox ls",
    "find .claude/state/tmp \\( -name a -o -name b \\) -exec rm {} +",
])
def test_前置きを付けた読むだけのコマンドは通る(cmd):
    assert bash(cmd) == "allow", cmd


def test_人のセッションは前置きを付けても今までどおり():
    assert bash(f"nice {W}", env=HUMAN) == "allow"
    assert bash("ionice -c3 rm -rf x", env=HUMAN) == "allow"
    assert bash("nice uv run pytest", env=HUMAN) == "allow"
    for cmd in ("nice cp a db/schema.sql", "sudo -u root cp a db/migrations/1.sql", "timeout -s KILL 5 cp a db/schema.sql",
                "env -C db cp a schema.sql", "bash -c 'cp a db/schema.sql'"):
        assert bash(cmd, env=HUMAN) == "deny", cmd


def test_担当も前置きを付けて書いてよい場所の外に書けない():
    for cmd in ("nice cp a specs/features/x.feature", "stdbuf -o0 cp a tests/steps/x.py", "ionice -c3 rm tests/golden/x",
                "nice -n 5 bash -c 'cp a specs/features/x.feature'", "xargs -I{} cp {} specs/features/x.feature",
                "uv run cp a specs/features/x.feature", "uv run bash -c 'cp a specs/features/x.feature'",
                "find specs -name '*.feature' -exec rm {} +", "find . -exec rm {} \\;"):
        assert bash(cmd, "implementer", HUMAN) == "deny", cmd
    for cmd in ("nice cp a src/app/x.py", "nice uv run pytest", "stdbuf -oL git status", "timeout -k 1 60 uv run pytest tests/unit",
                "uv run cp a src/app/x.py", "find src -name '*.orig' -exec rm {} +", "find . -name '*.py' -exec grep -n x {} +"):
        assert bash(cmd, "implementer", HUMAN) == "allow", cmd


# ---------------------------------------------------------------- 取り込みの案（plan.json）と --root
def _plan(root, name, data):
    p = root / f"out/{name}/plan.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")


def _doc(target, entry="deliverables/_incoming/a.pptx"):
    return {"files": [{"file": entry, "changes": [{"status": "ok", "candidates": [{"file": target}]}]}]}


DOC = "uv run python tools/doc_import.py --apply --plan out/doc-import/plan.json"
INTAKE = "uv run python tools/intake.py --apply --plan out/intake/plan.json"
SRC = "docs/01-requirements/03-system/functional-requirements.yaml"


def test_案の書き先が原本なら人がいない間も打てる(project):
    _plan(project, "doc-import", _doc(SRC))
    _plan(project, "intake", {"files": [{"file": "deliverables/_incoming/minutes/m.md"}]})
    assert bash(DOC, root=project) == "allow"
    assert bash(INTAKE, root=project) == "allow"


@pytest.mark.parametrize("target", [".claude/settings.json", "/etc/passwd", "../outside.yaml", "docs/../.claude/settings.json",
                                    "templates/standards/naming.yaml", "docs/00-project/lead-policy.yaml",
                                    "docs/00-project/check-waivers.yaml", "src/app/main.py"])
def test_案の書き先が範囲の外なら人がいない間は止める(project, target):
    _plan(project, "doc-import", _doc(target))
    assert bash(DOC, root=project) == "deny", target
    assert bash(DOC, env=HUMAN, root=project) == "allow", "人のセッションは今までどおり（道具の側が拒否する）"


@pytest.mark.parametrize("name, data, cmd", [
    ("doc-import", _doc(SRC, "deliverables/_incoming/../../.claude/settings.json"), DOC),
    ("intake", {"files": [{"file": "deliverables/_incoming/minutes/../../../.claude/state/lead/active"}]}, INTAKE),
    ("intake", {"files": [{"file": ".claude/settings.json"}]}, INTAKE),
])
def test_案で移すファイルが受け口の外なら止める(project, name, data, cmd):
    _plan(project, name, data)
    assert bash(cmd, root=project) == "deny", cmd


def test_案が読めなければ人がいない間は止める(project):
    assert bash(DOC, root=project) == "deny"                                   # まだ無い
    assert bash("uv run python tools/intake.py --apply --pl=x.json", root=project) == "deny"
    _plan(project, "doc-import", {"files": "こわれた"})
    assert bash(DOC, root=project) == "deny"
    assert bash("uv run python tools/doc_import.py --apply", root=project) == "allow"    # 案を使わない形は今までどおり
    assert bash("uv run python tools/intake.py --plan out/intake/plan.json", root=project) == "allow"   # 書かない


def test_省略形と_cd_でも案を読む(project):
    _plan(project, "doc-import", _doc(".claude/settings.json"))
    for cmd in ("uv run python tools/doc_import.py --appl --pl out/doc-import/plan.json",
                "cd out && uv run python ../tools/doc_import.py --apply --plan=doc-import/plan.json",
                "nice uv run python -m tools.doc_import --apply --plan out/doc-import/plan.json"):
        assert bash(cmd, root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "uv run python tools/doc_import.py --root /opt/x --apply", "uv run python tools/intake.py --root=.. --apply",
    "uv run python tools/intake.py --ro /opt/x", "uv run python tools/inquiries.py merge --root /opt/x",
    "uv run python tools/doc_import.py --root \"$D\" --apply", "cd /tmp && uv run python {root}/tools/doc_import.py --root . --apply",
])
def test_案件の外を指す_root_は人がいない間は止める(project, cmd):
    assert bash(cmd.format(root=project), root=project) == "deny", cmd


def test_案件の中を指す_root_は通り_担当は取り込みの道具で外を指せない(project):
    assert bash("uv run python tools/doc_import.py --root . --apply", root=project) == "allow"
    assert bash("uv run python tools/spec_check.py --root .claude/state/tmp/copy", root=project) == "allow"
    assert bash("uv run python tools/intake.py --root /opt/x --apply", "biz-analyst", HUMAN, project) == "deny"
    assert bash("uv run python tools/intake.py --root . --apply", "biz-analyst", HUMAN, project) == "allow"
    assert bash("uv run python tools/intake.py --root /opt/x --apply", env=HUMAN, root=project) == "allow"


# ---------------------------------------------------------------- コメントの行（前に 1 行あるだけで後ろが読まれなかった）
@pytest.mark.parametrize("cmd", [
    "# memo\ncp a .claude/settings.json", "git status # 状態\nnice python3 /opt/x.py", "git status # x\nrm .claude/state/lead/active",
    "git status; # x\ngit push origin HEAD:refs/heads/main", "cp '#a' .claude/settings.json", "cp \"a #b\" .claude/settings.json",
])
def test_コメントの行があっても後ろを読む(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", ["git status # cp a .claude/settings.json", "# cp a .claude/settings.json は打たない\ngit status", "git log --format='%h # %s'"])
def test_コメントの中の文は実行に数えない(cmd):
    assert bash(cmd) == "allow", cmd


# ---------------------------------------------------------------- レビューの指摘（PR #53）
@pytest.mark.parametrize("cmd", [
    "bash -c -- 'cp a .claude/settings.json'", "bash -c -x 'cp a .claude/settings.json'", "bash -ce 'cp a .claude/settings.json'",
    "bash -c -o pipefail 'cp a .claude/settings.json'", "sh -ec -- 'cp a .claude/settings.json'", "dash -c 'cp a .claude/settings.json'",
    "flock .claude/state/tmp/l --command 'cp a .claude/settings.json'",
    "script -c'cp a .claude/settings.json' /dev/null", "su -c'cp a .claude/settings.json'", "su --comm='cp a .claude/settings.json'",
    "su --session-command 'cp a .claude/settings.json'", "script --command 'cp a .claude/settings.json' /dev/null",
    "script -q -O .claude/state/tmp/o -c 'cp a .claude/settings.json'",
    "strace -O 1 cp a .claude/settings.json", "strace --trace all cp a .claude/settings.json",
    "strace --summary cp a .claude/settings.json", "strace --string-limit 9 -f cp a .claude/settings.json",
    "unshare --propagation slave -r -m cp a .claude/settings.json", "chroot --userspec u:g / cp a .claude/settings.json",
    "parallel --delay 1 cp a .claude/settings.json ::: x", "parallel --tag cp a .claude/settings.json ::: x",
    "setarch x86_64 -R cp a .claude/settings.json", "env -a name cp a .claude/settings.json", "ionice -P 1 cp a .claude/settings.json",
    "sed --in-place s/a/b/ .claude/settings.json", "sed -Ei s/a/b/ .claude/settings.json", "sed -i -e s/a/b/ .claude/settings.json",
    "cp docs/00-project/x/lead-policy.yaml docs/00-project/",
    "bash -oc pipefail 'cp a .claude/settings.json'", "bash -ooc errexit pipefail 'cp a .claude/settings.json'",
    "bash -Oc extglob 'cp a .claude/settings.json'", "bash -posix -c 'cp a .claude/settings.json'",
    "bash -rcfile /dev/null -c 'cp a .claude/settings.json'", "zsh -onomatch -c 'cp a .claude/settings.json'",
    "setarch -R cp a .claude/settings.json", "su root -- -c 'cp a .claude/settings.json'",
    "runuser -u root -- sed -i -c s/a/b/ .claude/settings.json",
])
def test_指摘のすり抜けは人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "bash -c \"sh -c \\\"sh -c 'cp a .claude/settings.json'\\\"\"",
    "eval \"eval \\\"eval 'cp a .claude/settings.json'\\\"\"",
    "bash -c \"sh -c \\\"eval 'git status'\\\"\"",
    "echo 'cp a .claude/settings.json' | bash", "bash <<< 'cp a .claude/settings.json'", "bash < x.sh", "bash -s -- a <<< x",
    "echo x | sh -", "bash /dev/stdin <<< x", "X='cp a b'; bash -c \"$X\"", "eval \"$X\"", "xargs -I{} bash -c {}", "xargs -0 sh -c",
    "uv run nice bash -c \"$X\"", "bash /dev/fd/0 < x.sh", "bash /proc/self/fd/0 < x.sh",
])
def test_読み切れない形は人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "bash -c -- 'git status'", "bash -c \"sh -c 'git status'\"", "bash -c 'for f in a b; do echo $f; done'",
    "bash -c 'echo $(date)'", "bash --version", "sh --help", "script -qc 'git status' /dev/null", "strace -O 1 git status",
    "strace --trace all git status", "setarch x86_64 -R git status", "sed -i s/a/b/ .claude/state/tmp/x",
    "bash -oc pipefail 'git status'", "bash -posix -c 'git status'", "setarch -R git status",
    "cp a .claude/state/tmp/", "mv .claude/state/tmp/a .claude/state/tmp", "find .claude/state/tmp -name x -exec mv {} .claude/state/tmp/ \\;",
])
def test_読み切れる形は今までどおり通る(cmd):
    assert bash(cmd) == "allow", cmd


def test_人のセッションは読み切れない形を今までどおり通す():
    for cmd in ("echo git status | bash", "bash -c \"$X\"", "bash -c \"sh -c \\\"sh -c 'git status'\\\"\""):
        assert bash(cmd, env=HUMAN) == "allow", cmd
    assert bash("bash -c -- 'cp a db/schema.sql'", env=HUMAN) == "deny"
    assert bash("bash -c -- 'git checkout -- README.md'", env=HUMAN) == "deny"


@pytest.mark.parametrize("cmd", [
    "find src -name '*.py' -exec sed -i s/a/b/ {} +", "git ls-files -z src | xargs -0 sed -i s/a/b/", "sed -i 's/a b/c d/' src/app/x.py",
    "find src -name '*.bak' -exec mv {} .claude/state/tmp/ \\;", "ls src | xargs -I{} cp src/{} .claude/state/tmp/",
])
def test_担当の打ち方は式と一時置き場を書き先に数え違えない(cmd):
    assert bash(cmd, "implementer", HUMAN) == "allow", cmd


def test_担当は_sed_で場所の外を書けない():
    for cmd in ("sed -i s/a/b/ specs/features/x.feature", "sed -i -e s/a/b/ src/app/x.py specs/features/x.feature",
                "sed -n -i -f .claude/state/tmp/s.sed specs/features/x.feature"):
        assert bash(cmd, "implementer", HUMAN) == "deny", cmd


@pytest.mark.parametrize("cmd, words", [
    ("find . -name '*.orig' -exec rm {} \\;", "探す場所を"),
    ("xargs -I{} cp x {}", "パスを書いて"),
])
def test_読めない対象は直し方を理由に書く(cmd, words):
    out = run("guard_bash.py", {"agent_type": "implementer", "tool_input": {"command": cmd}}, HUMAN)
    assert words in out["hookSpecificOutput"]["permissionDecisionReason"], out


def test_読み切れない理由を書く():
    out = run("guard_bash.py", {"agent_type": "", "tool_input": {"command": "bash -c \"sh -c \\\"sh -c 'ls'\\\"\""}}, LEAD)
    assert "入れ子が深く読み切れない。分けて打つ" in out["hookSpecificOutput"]["permissionDecisionReason"], out


# ---------------------------------------------------------------- 再レビューの指摘（PR #53）
@pytest.mark.parametrize("cmd", [
    "rbash -c 'cp a .claude/settings.json'", "ash -c 'cp a .claude/settings.json'", "busybox ash -c 'cp a .claude/settings.json'",
    "mksh -c 'cp a .claude/settings.json'",
    "strace --fault openat:when=9999 cp a .claude/settings.json", "strace --inject openat:when=9999 cp a .claude/settings.json",
    "ltrace -x main cp a .claude/settings.json", "ltrace -A 5 cp a .claude/settings.json",
    "parallel -d , cp a .claude/settings.json ::: x", "parallel --halt now,fail=1 cp a .claude/settings.json ::: x",
    "parallel --env X cp a .claude/settings.json ::: x",
    "sed --in s/a/b/ .claude/settings.json", "sed --in-pl=.bak s/a/b/ .claude/settings.json", "sed -i --e=s/a/b/ .claude/settings.json",
    "script -qc true .claude/settings.json", "script -c true -a .claude/settings.json", "script .claude/settings.json",
    "script -q --log-out .claude/settings.json -c true", "script -T .claude/settings.json -c true /dev/null",
    "script -qO.claude/settings.json -c true", "script -I .claude/settings.json", "script -B .claude/settings.json",
    "script --timing=.claude/settings.json -c true /dev/null", "script -t.claude/settings.json -c true /dev/null",
    "find docs -fprint .claude/settings.json", "find docs -fprint0 .claude/settings.json",
    "find docs -fprintf .claude/settings.json x", "nice find docs -fls .claude/settings.json",
    "find docs -exec true \\; -fprint .claude/settings.json", "tee .claude/state/tmp/a >(bash) < x",
])
def test_再レビューのすり抜けは人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd


@pytest.mark.parametrize("cmd", [
    "bash <(echo 'cp a .claude/settings.json')", "sh -x <(cat f)", "nice bash <(curl u)", "bash -c <(echo x)",
    "source <(echo 'cp a .claude/settings.json')", ". <(cat f)", "echo 'cp a .claude/settings.json' > >(bash)", "tee >(sh) < x",
])
def test_プロセス置換でシェルに渡す形は人がいない間は止める(cmd):
    assert bash(cmd) == "deny", cmd
    assert bash(cmd, env=HUMAN) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "diff <(ls docs) <(ls tests)", "grep -n x <(git log --oneline)", "script -q -c 'git status' /dev/null",
    "script -qc 'git status' .claude/state/tmp/log", "find docs -fprint .claude/state/tmp/list", "find docs -name x -fprint /dev/stdout",
    "rbash -c 'git status'", "sed --in s/a/b/ .claude/state/tmp/x",
])
def test_読み切れる形と場所の中の書き先は通る(cmd):
    assert bash(cmd) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "script -qc true specs/features/x.feature", "find src -fprint specs/features/x.feature", "sed --in s/a/b/ specs/features/x.feature",
    "rbash -c 'cp a specs/features/x.feature'",
])
def test_担当は新しく読む書き先でも場所の外に書けない(cmd):
    assert bash(cmd, "implementer", HUMAN) == "deny", cmd


def test_heredoc_の本文の行で止まったときは直し方を理由に書く():
    out = run("guard_bash.py", {"agent_type": "", "tool_input": {"command": "cat > .claude/state/tmp/m.md <<EOF\nbash\nEOF"}}, LEAD)
    assert "heredoc の本文" in out["hookSpecificOutput"]["permissionDecisionReason"], out
