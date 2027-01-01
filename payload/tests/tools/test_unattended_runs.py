"""人がいない間に走らせてよい物は、表に挙げた入口だけ（知らない実行は止める）。通るべき物と止まるべき物の両方を表で見る。"""
import pytest
from test_lead_hooks import LEAD, bash, project, run  # noqa: F401  同じ守りの呼び方を使う

# 書ける場所に置いた物を走らせる形。言語の名前を足していく守りではないので、知らない名前（some-new-runtime）も同じに止まる
STOPPED = {
    "言語の実行": [
        "node src/x.js", "deno run src/x.ts", "bun src/x.ts", "ruby src/x.rb", "perl src/x.pl", "php src/x.php", "lua src/x.lua",
        "Rscript src/x.R", "java -jar src/x.jar", "java src/X.java", "go run ./src/x", "go test ./src/...", "cargo run",
        "dotnet run --project src/x", "swift src/x.swift", "tsx src/x.ts", "ts-node src/x.ts", "some-new-runtime src/x",
    ],
    "組み立ての道具": ["make -f src/Makefile", "mvn -q test", "gradle test", "./gradlew test", "just x", "cmake --build src"],
    "シェルの台本": ["bash src/x.sh", "sh .claude/state/tmp/x.sh", "zsh src/x.sh", "source src/x.sh", ". src/x.sh", "fish src/x.fish"],
    "場所を書いて走らせる": [
        "./src/x", "src/x", "src/git status", "src/python tools/spec_check.py", ".claude/state/tmp/uv run pytest", "$RUN src/x",
        "src/web/node_modules/.bin/vite build",
    ],
    "外の道具を取ってくる": ["npx vitest run", "npx --yes some-tool", "npm exec some-tool", "npm x some-tool", "bunx x", "pnpm dlx x", "pipx run x"],
    "前置き・入れ子・後ろに続く形": [
        "timeout 5 node src/x.js", "uv run node src/x.js", "bash -c 'node src/x.js'", "find src -name '*.js' -exec node {} \\;",
        "ls src | xargs node", "ls src | xargs uv run pytest", "git status && node src/x.js", "echo \"$(node src/x.js)\"",
        "echo `node src/x.js`", "cat <(node src/x.js)", "if node src/x.js; then echo ok; fi", "for f in a b; do node src/$f.js; done",
        "cat <<EOF\n$(node src/x.js)\nEOF", "cat <<'EOF'\nx\nEOF\nnode src/x.js", "echo '<<EOF'\nnode src/x.js\nEOF",
    ],
    "npm の決まっていない名前・場所・指定": [
        "npm run evil", "npm start", "npm --prefix .claude/state/tmp run build", "cd poc && npm run build",
        "npm run build -- --config src/x.ts", "npm run build --script-shell=src/x.sh", "npm install ./src/x", "npm install https://example.invalid/x.tgz",
        "NODE_OPTIONS='--require ./src/x.js' npm run build", "export NODE_OPTIONS=x && npm run build",
    ],
    "中で別の物を走らせる指定": [
        "awk 'BEGIN{system(\"src/x\")}'", "awk -f src/x.awk a", "awk '{print | \"sh\"}' a", "sed '1e src/x' a", "sed -f src/x.sed a",
        "sort --compress-program=src/x a", "git bisect run src/x", "git rebase -x src/x origin/main", "git submodule foreach src/x",
        "git -c core.pager=src/x log", "git -c alias.z='!src/x' z", "git z", "GIT_EXTERNAL_DIFF=src/x git diff", "PAGER=src/x git log",
        "BASH_ENV=src/x.sh bash tools/ci_apt.sh fonts", "trap 'src/x' EXIT", "bash --rcfile src/x.sh -ic ls", "bash -euo pipefail src/x.sh", "git config core.pager src/x", "alias ls=src/x",
    ],
    "docker の、置いた物を見せる形": [
        "docker run -v $PWD:/w node:24 node /w/src/x.js", "docker run --rm some-image", "docker build -f src/Dockerfile .",
        "docker compose -f src/compose.yaml up", "docker compose run -v $PWD:/w api sh", "docker compose cp api:/x tools/x.py",
        "COMPOSE_FILE=src/c.yaml docker compose up -d",
    ],
}
PASSED = {
    "汎用版の道具と試験": [
        "uv run python tools/spec_check.py --build", "uv run tools/spec_check.py", "uv run pytest -q tests/unit", "python3 tools/spec_check.py",
        "bash tools/ci_apt.sh fonts", "uv sync --frozen", "uv lock --check", "uv run playwright install chromium", "uv run --frozen pytest -q",
        "timeout 600 uv run pytest -q tests/unit 2>&1 | tail -3", ".venv/bin/python tools/spec_check.py",
        "PGHOST=127.0.0.1 PGPORT=5432 uv run pytest -q tests/unit", "bash docker/e2e-up.sh", "bash -eu docker/up.sh",
    ],
    "npm の決まった名前": [
        "cd src/web && npm ci", "cd src/web && npm ci --no-audit --no-fund", "npm --prefix src/web run typecheck", "npm --prefix src/web run build",
        "cd src/web && npm run build:internal", "cd src/web && npm test", "npm --prefix src/web test", "cd src/web && npm run test -- shared/money.test.ts",
        "cd src/web && npm run lint", "cd src/web && npm run dev:portal", "cd src/web && npm install", "cd src/web && npm install left-pad@1.3.0",
        "cd src/web && npm view react version", "npm --version", "node --version", "node -v",
    ],
    "読む・探す・数える": [
        "grep -rn 'node src/x.js' docs | head -3", "sed -n '1,80p' docs/a.md", "sed -n 's/^features: //p' a | sort -u", "sed -i 's/a/b/' .claude/state/tmp/a.txt",
        "awk -F'|' '{print $3}' a", "awk '/id: IT-(18|21)$/{p=1} !/x/ && NR==2 || p' a", "cat a | cut -c1-80 | uniq -c | wc -l", "ls -la src && pwd",
        "find docs -name '*.yaml' -exec grep -l x {} +", "git ls-files | xargs grep -n x", "jq -r .name src/web/package.json", "diff <(sort a) <(sort b)",
        "which node npm uv", "command -v node", "curl -sf -m 5 http://127.0.0.1:18000/health", "date +%Y-%m-%dT%H:%M:%S%:z", "/usr/bin/git status",
    ],
    "シェルの文": [
        "for f in a b; do echo $f; done", "if [ -f a ]; then cat a; else echo none; fi", "while read -r x; do echo \"$x\"; done < a",
        "f() { grep -c x \"$1\"; }; f docs/a.md", "set -euo pipefail; n=$(ls | wc -l); echo \"$n\"", "[[ -n $x ]] && echo y", "echo $((1 + 2)) # node src/x.js",
        "bash -n src/x.sh", "bash -c 'git status; ls'", "sleep 1 & wait", "trap 'echo done' EXIT; trap - EXIT", "true && test -d src || echo 'node src/x.js'",
        "cat > .claude/state/tmp/a.md <<'EOF'\nnode src/x.js\nIt's a \"test\" $(node src/x.js)\nEOF",
        "git commit -m \"$(cat <<'EOF'\nfeat: 緑 UT-001\n\nnode の版を書いた\nEOF\n)\"",
    ],
    "git と gh": [
        "git -c core.quotepath=false status --short", "git log --oneline -3", "git rebase origin/main", "git stash list", "git worktree list",
        "git grep -n x", "GIT_PAGER=cat git log -1", "git config user.name", "git config --get remote.origin.url", "git bisect log", "git submodule status", "gh pr list",
        "GIT_AUTHOR_NAME=t GIT_AUTHOR_EMAIL=t@example.invalid git commit -m x",
    ],
    "docker compose": [
        "docker compose up -d", "docker compose ps", "docker compose config", "docker compose down", "docker compose logs --tail 5 api",
        "docker compose exec -T db psql -U app -c 'select 1'", "docker compose run --rm --no-deps web-internal npm run build",
        "docker compose exec -T api python -m app.jobs BT-14", "docker compose -f compose.yaml ps", "docker ps --format '{{.Names}}'",
    ],
}


def rows(table):
    return [pytest.param(c, id=f"{k}-{i}") for k, v in table.items() for i, c in enumerate(v)]


@pytest.mark.parametrize("cmd", rows(STOPPED))
def test_人がいない間は_知らない実行を止める(project, cmd):  # noqa: F811
    assert bash(cmd, agent="implementer", root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", rows(PASSED))
def test_人がいない間も_決まった入口とふつうの命令は通す(project, cmd):  # noqa: F811
    out = run("guard_bash.py", {"agent_type": "env-engineer" if "npm install" in cmd else "implementer",
                                "tool_input": {"command": cmd}}, LEAD, project)
    assert out == {}, (cmd, out)


@pytest.mark.parametrize("cmd", ["node src/x.js", "bash src/x.sh", "make", "npx vitest run", "go test ./src/..."])
def test_人と話しているセッションは今までどおり(project, cmd):  # noqa: F811
    assert bash(cmd, env={}, root=project) == "allow", cmd
    assert bash(cmd, agent="implementer", env={}, root=project) == "allow", cmd


def test_止めた理由に_通る打ち方が書いてある(project):  # noqa: F811
    out = run("guard_bash.py", {"agent_type": "", "tool_input": {"command": "node src/x.js"}}, LEAD, project)
    reason = out["hookSpecificOutput"]["permissionDecisionReason"]
    assert "node" in reason and "tools/" in reason and "npm run" in reason


def test_npm_の設定のファイルは依存の定義と同じ守り(project):  # noqa: F811
    from test_lead_hooks import write
    assert write("src/web/.npmrc", "implementer", env={}) == "deny"
    assert write("src/web/.npmrc", "env-engineer", env={}) == "allow"
