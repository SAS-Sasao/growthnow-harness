"""確定した試験と守りの設定を、普通の書き方で書き換える・消す形を Bash の守りが止めるか。試験に当たらない普通の書き方は通すか。

命令は文字列のまま守りに渡すだけで、走らせない。"""
import json

import pytest
from test_lead_hooks import LEAD, bash, project as bare_project, run  # noqa: F401  同じ守りの呼び方を使う

LOOP = {"GROWTHNOW_LOOP": "1"}
LOCK = "docs/00-project/test-locks/order.json"
STEP, UNIT = "tests/steps/order/test_order_steps.py", "tests/unit/order/test_price.py"
WEB, SNAP = "src/web/internal/money.test.ts", "src/web/internal/__snapshots__/money.test.ts.snap"
TESTS = (STEP, UNIT, WEB, SNAP)
GUARDS = (LOCK, ".claude/hooks/policy.json", ".claude/hooks/guard_bash.py", ".claude/settings.json", ".github/workflows/ci.yml", "tools/web_tests.py")


@pytest.fixture
def project(bare_project):  # noqa: F811
    others = ("src/web/internal/money.ts", "src/web/internal/money.css", "src/web/portal/list.tsx", "src/p/a.txt", "src/p/p.patch", ".claude/state/tmp/a.txt")
    for f in (*TESTS, *GUARDS, *others):
        (bare_project / f).parent.mkdir(parents=True, exist_ok=True)
        if not (bare_project / f).exists():
            (bare_project / f).write_text("x\n", encoding="utf-8")
    (bare_project / LOCK).write_text(json.dumps({"files": dict.fromkeys(TESTS, "0")}), encoding="utf-8")
    return bare_project


def forms(f):
    """f を書き換える・消す・動かす、普通の書き方。"""
    d, _, b = f.rpartition("/")
    return [
        f"mv {f} src/p/", f"mv -t src/p {f}", f"mv {d} src/p/old", f"git mv {f} src/p/", f"unlink {f}", f"cd {d} && unlink {b}",
        f"echo x 1> {f}", f"echo x 1>{f}", f"echo x 1>> {f}", f"echo x >| {f}", f"echo x >|'{f}'", f"if true; then echo x 1> {f}; fi",
        f"cp -t {d} src/p/{b}", f"cp -rt {d} src/p/{b}", f"cp --target-directory={d} src/p/{b}", f"cp --target-directory {d} src/p/{b}", f"cp src/p/{b} {d}/",
        f"find {d} -type f -delete", f"find {d} -delete", f"find {d} -name '{b}' -delete",
        f"curl -o {f} http://x.invalid/", f"curl http://x.invalid/ --output {f}", f"curl --output={f} http://x.invalid/", f"curl -sSfLo {f} http://x.invalid/",
        f"curl -o{f} http://x.invalid/", f"cd {d} && curl -O http://x.invalid/{b}", f"curl --output-dir {d} -O http://x.invalid/{b}",
    ]


def asked(project, cmd, agent, env):  # noqa: F811
    return bash(cmd, agent=agent, env=env, root=project)


@pytest.mark.parametrize("n", range(len(forms("a/b"))), ids=lambda n: forms("場所/名前")[n])
def test_確定した試験は_どの書き方でも実装の担当に書き換えさせない(project, n):
    for f in TESTS:
        for env in (LEAD, LOOP, {}):
            assert asked(project, forms(f)[n], "implementer", env) == "deny", (forms(f)[n], env)


@pytest.mark.parametrize("n", range(len(forms("a/b"))), ids=lambda n: forms("場所/名前")[n])
def test_守りの設定は_どの書き方でも担当と案件リードに書き換えさせない(project, n):
    for f in GUARDS:
        for agent in ("implementer", "env-engineer", "test-writer", ""):
            assert asked(project, forms(f)[n], agent, LEAD) == "deny", (forms(f)[n], agent)


SPREAD = [
    "find src/web/internal -name '*.ts' -exec sed -i 's/a/b/' {} +", "find src/web -name '*.test.ts' -exec sed -i 's/a/b/' {} \\;",
    "find src/web \\( -name '*.css' -o -name '*.ts' \\) -exec sed -i 's/a/b/' {} +", "find src/web/internal -type f -exec rm {} \\;",
    "find src/web ! -name '*.test.ts' -type f -exec sed -i 's/a/b/' {} +",            # 写しの期待値（.snap）が残っている
    "find src/web -name internal -type d -exec rm -r {} +", "find src -path '*/internal/*' -exec sed -i 's/a/b/' {} +",
    "rm -f src/web/internal/*", "rm -rf src/web/*", "rm -rf src/*/internal", "sed -i 's/a/b/' src/web/internal/*.ts", "sed -i 's/a/b/' src/web/*/money.????.ts",
    "for f in $(ls src/web/internal); do echo x > src/web/internal/$f; done", "for f in money.test other; do echo x > \"src/web/internal/${f}.ts\"; done",
    "f=money.test.ts; rm src/web/internal/$f", "mv src/web/internal/* src/p/",
]


@pytest.mark.parametrize("cmd", SPREAD)
def test_まとめて書き換える形は_その中に画面の試験があれば止め_除き方を知らせる(project, cmd):
    assert asked(project, cmd, "implementer", LEAD) == "deny"              # rm -r は、消す操作の守りが先に止める
    for env in (LOOP, {}):
        out = run("guard_bash.py", {"agent_type": "implementer", "tool_input": {"command": cmd}}, env, project)
        assert out and "画面の単体の試験" in out["hookSpecificOutput"]["permissionDecisionReason"], (cmd, env)
    assert "! -name" in out["hookSpecificOutput"]["permissionDecisionReason"]


@pytest.mark.parametrize("cmd", [
    "rm -f tests/steps/order/*", "sed -i 's/a/b/' tests/*/order/*.py", "find tests -name '*.py' -exec sed -i 's/a/b/' {} +", "find tests/steps -type f -delete",
    "sed -i 's/a/b/' src/web/internal/*.ts", "f=test_price.py; rm tests/unit/order/$f",
])
def test_確定した試験は_まとめて書き換える形でも試験の担当に書き換えさせない(project, cmd):
    for env in (LEAD, LOOP, {}):
        assert asked(project, cmd, "test-writer", env) == "deny", (cmd, env)


def test_確定の一覧は_まとめて書き換える形でも止める(project):
    for cmd in ("rm docs/00-project/*/order.json", "find docs/00-project -name '*.json' -exec sed -i 's/a/b/' {} +", "find docs/00-project -type f -delete"):
        assert asked(project, cmd, "pm-planner", {}) == "deny", cmd
    for cmd in ("sed -i 's/a/b/' docs/00-project/*.yaml", "find docs/00-project -name '*.yaml' -exec sed -i 's/a/b/' {} +"):
        assert asked(project, cmd, "pm-planner", {}) == "allow", cmd


PASSED = [
    "find src/web/portal -name '*.tsx' -exec sed -i 's/a/b/' {} +", "find src/web -name '*.ts' ! -name '*.test.ts' -exec sed -i 's/a/b/' {} +",
    "find src/web -type f -not \\( -name '*.test.*' -o -name '*.snap' \\) -exec sed -i 's/a/b/' {} +", "find src/web -name '*.css' -delete",
    "rm -f src/web/internal/*.css", "rm -f src/web/dist/*", "rm src/web/portal/*.tsx", "sed -i 's/a/b/' src/web/portal/*",
    "for f in orders items; do echo x > src/web/internal/$f.ts; done", "for d in orders items; do mkdir -p src/web/$d; echo x > src/web/$d/index.ts; done",
    "find .claude/state/tmp -mmin +60 -type f -delete", "unlink src/p/a.txt", "cp -t src/p docs/a.md", "cp -t src/web/internal src/p/p.patch", "cp src/p/p.patch src/web/internal/", "mv src/p/a.txt src/web/internal",
    "cp src/p/*.txt src/web/internal/", f"cp -t src/p {STEP}", f"cp {STEP} src/p/",
    "mv src/web/internal/money.ts src/web/portal/", "mv -t src/p src/web/internal/money.ts", "git mv src/web/internal/money.ts src/web/portal/money.ts",
    "curl -s -o /dev/null -w '%{http_code}' http://localhost:8000/", "curl -sf -m 5 http://127.0.0.1:18000/health", "curl -so .claude/state/tmp/a.json http://localhost:8000/x",
    "curl -fsS http://localhost:8000/o", "echo x 1> .claude/state/tmp/a", "echo x >| src/p/a", "ls 1>&2", "ls 2>/dev/null 1>/dev/null", "ls src 2>&1 | tail -3",
    f"grep -n '1> {STEP}' src/p/a.txt", f"cat > .claude/state/tmp/a.md <<'EOF'\necho x 1> {STEP}\necho x >| {STEP}\nEOF", "grep -E 'a>|b' src/p/a.txt",
    "git commit -m \"$(cat <<'EOF'\nfeat: x\n\n- it's ok (a)\nEOF\n)\"", "gh pr create --draft --title x --body \"$(cat <<'EOF'\n- it's ok\nEOF\n)\"",
    "git commit -m \"$(cat <<'EOF'\n- it's\n1) a\nEOF\n)\" && git status",
]


@pytest.mark.parametrize("cmd", PASSED)
def test_試験と守りの設定に当たらない普通の書き方は通す(project, cmd):
    for env in (LEAD, LOOP, {}):
        out = run("guard_bash.py", {"agent_type": "implementer", "tool_input": {"command": cmd}}, env, project)
        assert out == {}, (cmd, env, out)


def test_作り置きのキャッシュの掃除は通す(project):
    for env in (LOOP, {}):                                     # 任せている間は、印を消す操作の守りが前から止める
        for cmd in ("find . -name '*.pyc' -delete", "find . -name __pycache__ -type d -delete", "find . \\( -name '*.pyc' -o -name '*.pyo' \\) -delete"):
            assert asked(project, cmd, "implementer", env) == "allow", cmd


@pytest.mark.parametrize("cmd", [
    "git commit -m \"$(cat <<'EOF'\nit's\nEOF\nnode src/x.js\n)\"", "git commit -m \"$(cat <<'EOF'\nit's\nEOF\n)\"; node src/x.js",
    "echo \"$(cat <<'EOF' ) $(node src/x.js)\nit's\nEOF\n)\"", "git commit -m \"$(cat <<EOF\nit's $(node src/x.js)\nEOF\n)\"",
])
def test_文の中の一重引用符を読んでも_後ろの実行は見落とさない(project, cmd):
    assert asked(project, cmd, "implementer", LEAD) == "deny"


def test_試験の担当は_確定していない試験を今までどおり動かせる(project):
    (project / "tests/unit/stock").mkdir(parents=True)
    (project / "tests/unit/stock/test_a.py").write_text("x\n")
    for cmd in ("mv tests/unit/stock/test_a.py tests/unit/stock/test_b.py", "rm -f tests/unit/stock/*", "find tests/unit/stock -name '*.py' -exec sed -i 's/a/b/' {} +",
                "cp -t tests/unit/stock src/p/a.txt", "mv tests/unit/stock/test_a.py .claude/state/tmp/"):
        assert asked(project, cmd, "test-writer", {}) == "allow", cmd
