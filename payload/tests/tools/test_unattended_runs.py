"""人がいない間に走らせてよい物は、表に挙げた入口だけ（知らない実行は止める）。通るべき物と止まるべき物の両方を表で見る。"""
import re
import subprocess

import pytest
from test_lead_hooks import LEAD, ROOT, bash, project as bare_project, repo_on, run  # noqa: F401  同じ守りの呼び方を使う

LOOP = {"GROWTHNOW_LOOP": "1"}


@pytest.fixture
def project(bare_project):  # noqa: F811
    """場所を移す形を見るので、フォルダも置く。src/link は tools/sub を指す。"""
    for d in ("src/web", "tools/sub", "docker", ".claude/state/tmp"):
        (bare_project / d).mkdir(parents=True)
    (bare_project / "src/link").symlink_to(bare_project / "tools/sub")
    return bare_project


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
    "代入・繰り返し・読み込みで差し替える": [
        "x='$(node src/x.js)'; echo \"${x@P}\"", "x='a[$(node src/x.js)]'; echo $((x))", "printf -v PATH %s src/bin:/usr/bin; git status",
        "read PATH <<< src/bin; git status", "for PATH in src/bin; do git status; done", "declare -n r=PATH; r=src/bin; git status",
        ": ${NODE_OPTIONS:=--require=./src/x.js}; npm test", "export NODE_OPTIONS && npm test", "set -a; read NODE_OPTIONS <<< --require=./src/x.js; npm test",
        "set -k; npm test NODE_OPTIONS=--require=./src/x.js", "x='-x src/x'; git rebase $x origin/main", "x=--config=src/x.ts; npm run build -- $x",
    ],
    "読む設定の置き場を変える": [
        "HOME=src/h bash -l tools/ci_apt.sh fonts", "HOME=src/h bash -lc 'ls'", "ZDOTDIR=src/h zsh -c 'ls'", "HOME=src/h npm --prefix src/web run build",
        "ENV=src/x.sh sh -ic ls", "export CDPATH=src; cd tools && ./x.sh", "CDPATH=src; cd tools && bash x.sh",
        "export CDPATH=src; cd tools && uv run python x.py", "HOME=src/h git status", "XDG_CONFIG_HOME=$PWD/src/h git status",
    ],
    "場所を移したように見せる": [
        "cd src && (cd ../tools) ; ./x.sh", "cd src; cd ../tools | true; ./x.sh", "cd src; cd ../tools & ./x.sh", "cd src; pushd ../tools; popd; ./x.sh",
        "cd src; false && cd ../tools; ./x.sh", "cd src && (cd ../tools && ls); bash x.sh", "cd src && (cd ../tools && ls); uv run python x.py",
        "cd src; bash -c 'cd ../tools'; ./x.sh", "cd src; nice cd ../tools; ./x.sh", "cd src; cd ../tools/none/..; ./x.sh", "cd src; cd ../tools/none; ./x.sh",
        "cd src; cd ../tools && false || ./x.sh", "cd src; if false; then cd ../tools; fi; ./x.sh", "cd tools; f() { cd ../src; }; f; ./x.sh",
        "cd tools; eval 'cd ../src'; ./x.sh", "cd tools; for i in 1 2; do ./x.sh; cd ../src; done", "cd src/link/.. && ./x.sh",
        "cd tools && echo $(cd ../src; ./x.sh)", "cd tools && cd ../src && echo $(./x.sh)", "cd src; trap 'cd ../src' DEBUG; cd ../tools; ./x.sh",
    ],
    "後から足す": [
        "echo 'node src/x.js' | xargs env", "echo 'node src/x.js' | xargs nice", "echo 'node src/x.js' | xargs timeout 5", "echo 'node src/x.js' | xargs command",
        "echo 'node src/x.js' | xargs nohup", "echo 'node src/x.js' | xargs setsid", "echo '-c alias.z=!src/x z' | xargs git",
        "echo 'src -name x.js -exec node {} ;' | xargs find", "echo '--compress-program=src/x' | xargs sort", "parallel ::: 'node src/x.js'",
        "echo 'node src/x.js' | parallel", "parallel env ::: 'node src/x.js'",
    ],
    "文の区切りを読み違えさせる": [
        "cat <<\"EOF\"x\na\nEOFx\nnode src/x.js", "cat <<E''OF\na\nEOF\nnode src/x.js", "cat <<$'EOF'\na\nEOF\nnode src/x.js",
        "echo '>'; node src/x.js", "echo [[ | node src/x.js ]]", "echo ok; [[ a ]]; node src/x.js", "case a in a) node src/x.js;; esac",
        "case a in b) ls;; a) node src/x.js;; esac", "case a in $(node src/x.js)) ls;; esac", "a=($(node src/x.js))", "((node src/x.js); ls)", "(( $(node src/x.js) ))",
        "for ((i=$(node src/x.js);i<1;i++)); do ls; done", "[[ $(node src/x.js) =~ (a|b) ]]", "echo case a in b; node src/x.js",
        "echo \"$(uv run python src/x.py)\"", "x=\"$(python3 src/x.py)\"", "echo `uv run pytest src/x.py`",
    ],
    "awk・sed の式が読めない・走らせる": [
        "p='BEGIN{system(\"src/x\")}'; awk \"$p \"", "awk \"$a$b\" f", "awk \"$(cat src/x.awk) \" f", "awk 'BEGIN{x++ / 1; system(\"src/x\") / 2}'",
        "awk '# a\nBEGIN{system(\"src/x\")}'", "sed -l 5 '1e src/x' a", "sed --line-length 5 '1e src/x' a", "s='1e src/x'; sed \"$s;p\" a",
        "sed \"$n\"'p;1e src/x' a", "sed \"$(cat src/x.sed) \" a", "s=$(cat src/x.sed); sed \"$s;p\" a", "sed '# a\n1e src/x' a",
        "s='1e src/x'; bash -c \"sed \\\"\\$s;p\\\" a\"", "f() { sed \"$1;p\" a; }; f '1e src/x'",
        "x=$(cat f); git rebase $x main", "x=$(cat f); sort $x a", "f() { git rebase \"$@\"; }; f -x src/x main",
        "git rebase {-x,src/x} origin/main", "sort {--compress-program=src/x,a}", "cd src/web && npm run build {--config=x,y}",
        "uv run pytest -q tests/{unit,../src}", "git rebase {'-x','src/x'} main",
        "for ((i=0;i<1;i++)) { node src/x.js; }", "for x { node src/x.js; }", "for x do node src/x.js; done", "jobs -x node src/x.js",
        "bash -c 'sed \"$1p\" a' _ '1e src/x'", "let 'a[$(node src/x.js)]=1'", "[ -v 'a[$(node src/x.js)]' ]", "printf -v 'a[$(node src/x.js)]' x",
        "s='1e src/x'; sed \"$s\"p a", "P=$(cat a | tr -dc 'A-Za-z0-9'); sed \"s/a/b/$P\" a", "a='1e x'; for i in 1 2; do sed \"$b;p\" a; b=\"$a\"; done",
        "s=x:1e; sed \"${s#*:}\" a", "s=\"'; node src/x.js; '\"; bash -c \"echo '$s'\"",
    ],
    "省略した指定": [
        "git rebase --ex src/x origin/main", "git clone --te=src/t . .claude/state/tmp/c", "git init --te=src/t .claude/state/tmp/c", "git grep --op=src/x foo",
        "git ls-remote --ex=src/x origin", "git push --ex=src/x origin feat/x", "git archive --remote=. --ex=src/x HEAD",
        "gh repo clone o/r .claude/state/tmp/r -- --template=src/t", "bash -n +n src/x.sh", "bash -n +o noexec src/x.sh", "arch -arm64 node src/x.js",
    ],
    "uv の、走らせる物・場所・版を変える形": [
        "uv build src/x", "uv pip install ./src/x", "uv pip install -r src/r.txt", "uv run --python src/fakepy pytest", "uv run -p src/fakepy pytest",
        "uv venv -p src/fakepy", "uv --project src/x sync", "uv --directory src/x sync", "uv sync --project src/x", "uv add ./src/x",
        "uv sync --config-file src/uv.toml", "uv publish", "uv some-new-command",
    ],
    "docker run の、依存の lock を作る形から外れる物": [
        "docker run --rm -v \"$PWD/src/web\":/app -w /app node:24 npm run x", "docker run --rm -v \"$PWD\":/app -w /app node:24 npm install --package-lock-only",
        "docker run --rm --entrypoint sh -v \"$PWD/src/web\":/app -w /app node:24 npm install", "docker run --rm -v \"$PWD/src/web\":/app -w /app some/node npm install",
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
    "枝・配列・数の式・正規表現の入る文": [
        "case \"$1\" in start) echo a;; stop) echo b;; esac", "case $x in a|b) echo 1;; *) echo 2;; esac", "case $x in\n  (a|b)\n    echo 1\n    ;;\n  *) echo 2 ;;\nesac\nls",
        "for ((i=0;i<3;i++)); do echo $i; done", "if (( n == 3 )); then echo big; fi", "[[ $f =~ \\.(ts|tsx)$ ]] && echo ts", "if [[ -n $a && ( $b = x || $c = y ) ]]; then ls; fi",
        "files=(a.md b.md); for f in \"${files[@]}\"; do wc -l \"$f\"; done", "a=(x y); echo ${a[0]}", "a+=(z)", "grep '|' a", "grep -c '>' a; ls", "tr '|' ' ' < a",
        "find . \\( -name a -o -name b \\) -print", "find docs -name a -exec grep -l x {} \\; -exec wc -l {} \\;",
    ],
    "sed・awk の、値を入れた式": [
        "sed '$d' f", "sed -n '$=' f", "sed -n \"$n\"p f", "sed -n \"${a},${b}p\" f", "for r in 1,2 3,4; do sed -n ${r}p f; done", "sed \"s|$X|y|\" f",
        "n=$(wc -l < f); sed -n \"1,${n}p\" f", "sed -i \"s/$old/$new/\" .claude/state/tmp/a", "sed \"s/x$/y/\" f", "sed -i.bak -E 's/(a|b)/c/' .claude/state/tmp/a",
        "sed --quiet --expression='1,2p' f", "awk \"NR==$n\" f", "awk -v n=\"$n\" 'NR==n' f", "awk \"{print \\$1}\" f", "awk '{s+=$1} END {print s/NR}' f", "awk '/system/' f",
        "f=$(cat f); git add $f", "x=$(cat f); sort -- \"$x\"", "b=$(git branch --show-current); git log $b -3",
        "git add docs/{a,b}.md", "git diff HEAD~1 -- {src,tests}", "uv run pytest -q tests/{unit,tools}", "mkdir -p .claude/state/tmp/{a,b}",
        "git log --format='{%h,%s}' -3", "for i in {1..3}; do sed -n \"${i}p\" f; done", "bash -c 'echo $1' _ a", "jobs; wait", "for f in a b; { echo $f; }",
        "for p in '003:注文' '006:取込'; do n=${p%%:*}; w=${p#*:}; sed -i \"/^- id: FN-$n\\$/s/x/${w}/\" .claude/state/tmp/a; done",
        "sed -n \"$(grep -n 'id: EN-007' docs/a.yaml | head -1 | cut -d: -f1)p\" docs/a.yaml",
        "P=$(head -c 18 /dev/urandom | base64 | tr -dc 'A-Za-z0-9') && sed -i \"s|^A=.*|A=$P|\" .claude/state/tmp/a",
    ],
    "場所を移してから打つ形": [
        "cd src/web; npm run build", "cd src/web\nnpm run build", "cd src/web || exit 1\nnpm run build", "(cd src/web && npm run build)", "(cd src/web && npm ci); bash tools/ci_apt.sh fonts",
        "cd src/web && npm test 2>&1 | tail -20", "pushd src/web && npm run typecheck; popd", "if [ -d src/web ]; then cd src/web && npm run build; fi",
        "cd src/web && out=$(npm test 2>&1); echo \"$out\"", "cd src/web && cd ../.. && uv run pytest -q tests/unit", "{ cd src/web && npm ci; } > .claude/state/tmp/l 2>&1",
    ],
    "uv の、依存と版": [
        "uv tree", "uv pip list", "uv export", "uv python list", "uv --version", "uv sync --frozen --all-extras", "uv sync --group dev", "uv lock --upgrade-package pytest",
        "uv run -p 3.13 pytest -q", "uv run --python 3.13 python tools/spec_check.py", "uv venv",
    ],
    "手元の環境の手順": [
        "docker compose -f compose.yaml -f .devcontainer/compose.yaml run --rm dev /opt/venv/bin/python -m pytest -q -p no:cacheprovider tests/env",
        "docker run --rm -u \"$(id -u):$(id -g)\" --tmpfs /npm-cache:mode=1777 -e npm_config_cache=/npm-cache -v \"$PWD/src/web\":/app -w /app node:24-bookworm-slim npm install --package-lock-only",
        "ls docs | xargs", "ls docs | xargs -n1 basename", "arch", "bash -n docker/up.sh",
    ],
}


def rows(table):
    return [pytest.param(c, id=f"{k}-{i}") for k, v in table.items() for i, c in enumerate(v)]


@pytest.mark.parametrize("cmd", rows(STOPPED))
def test_人がいない間は_知らない実行を止める(project, cmd):  # noqa: F811
    assert bash(cmd, agent="implementer", root=project) == "deny", cmd


@pytest.mark.parametrize("cmd", rows(PASSED))
def test_人がいない間も_決まった入口とふつうの命令は通す(project, cmd):  # noqa: F811
    out = run("guard_bash.py", {"agent_type": "env-engineer" if "npm install" in cmd or "uv lock" in cmd else "implementer",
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


@pytest.mark.parametrize("cmd", ["node src/x.js", "bash src/x.sh", "make", "npx vitest run", "uv build src/x", "uv run python src/x.py",
                                 "python3 -c 'print(1)'", "echo x | bash"])
@pytest.mark.parametrize("agent", ["", "implementer", "env-engineer"])
def test_Actions_の実装のループも_人がいない間として止める(project, cmd, agent):  # noqa: F811
    assert bash(cmd, agent=agent, env=LOOP, root=project) == "deny", cmd


# 処理の一覧（/proc）や根を分けると、外の無人の会話が見えなくなり、承認前の入口を止める見分けが効かない
ENTER = "uv run python tools/stacks/environmen?.py prepare"
APART = [f"((GROWTHNOW_LOOP=0)); setsid -f unshare -rpf --mount-proc script -qc '{ENTER}' /dev/null", "unshare -r ls", "/usr/bin/unshare -rpf --mount-proc ls",
         "chroot / ls", "sudo -R / ls", "sudo --chroot=/ ls", "nsenter -t 1 -a ls", "bwrap --bind / / ls", "systemd-run --user ls",
         "docker run --pid=host node:24 ls", "docker run --rm --pid host --privileged node:24 ls",
         "bash -c 'unshare -r ls'", "script -qc 'unshare -r ls' /dev/null", "echo ls | xargs unshare -r", "env A=1 setsid unshare -r ls", "echo $(chroot / ls)",
         "timeout 5 bash -c \"script -qc 'chroot / ls' /dev/null\"", "find src -name x -exec unshare -r ls \\;", "if true; then unshare -r ls; fi", "echo ls | unshare -r", "unshare -rpf --mount-proc"]


@pytest.mark.parametrize("env", [LEAD, LOOP], ids=["リード", "ループ"])
@pytest.mark.parametrize("cmd", APART)
def test_人がいない間は_別の名前空間か別の根で走らせない(project, cmd, env):  # noqa: F811
    for agent in ("", "implementer", "env-engineer"):
        assert bash(cmd, agent, env, project) == "deny", agent


@pytest.mark.parametrize("cmd", APART)
def test_人がいる時は_名前空間を分けても止めない(project, cmd):  # noqa: F811
    assert bash(cmd, env={}, root=project) == "allow"


@pytest.mark.parametrize("cmd", ["script -qc 'uv run pytest tests/unit' /dev/null", "script -qc 'git status' /dev/null", "setsid -f sleep 1", "git log --grep unshare", "grep -rn chroot tools"])
def test_script_は名前では止めず_中の命令で見る(project, cmd):  # noqa: F811
    assert bash(cmd, root=project) == bash(cmd, env=LOOP, root=project) == "allow"


LOOP_DOCS = [".claude/skills/build-loop/SKILL.md", ".claude/skills/env-setup/SKILL.md", ".claude/rules/testing.md", ".claude/rules/git-start.md",
             *(f".claude/agents/{a}.md" for a in ("test-writer", "implementer", "env-engineer", "review-spec", "review-security", "review-quality",
                                                  "evidence-reporter"))]
COMMAND = re.compile(r"(uv|npm|git|gh|docker|bash|python3?|cd|curl|timeout|[A-Z_]+=\S+) \S")
# 命令に見えるが、ループの中では打たない物。理由を書く
NOT_IN_LOOP = {
    "claude -p": "人がループを起こす命令",
    "bash tools/": "置き場所の名前",
}


def loop_commands():
    """ループの手順と、ループで動く担当の定義に書いてある命令。"""
    out = []
    for f in LOOP_DOCS:
        text = (ROOT / f).read_text(encoding="utf-8")
        blocks = re.findall(r"```(?:bash|sh)[^\n]*\n(.*?)```", text, re.S)
        found = [x.strip() for b in blocks for x in b.replace("\\\n", " ").splitlines()] + re.findall(r"`([^`\n]+)`", re.sub(r"```.*?```", "", text, flags=re.S))
        out += [pytest.param(c, id=f"{f.rpartition('/')[2]}-{i}") for i, c in enumerate(dict.fromkeys(found))
                if COMMAND.match(c) and "…" not in c and not any(k in c for k in NOT_IN_LOOP)]
    return out


def test_ループの手順から命令を拾えている():
    assert len(loop_commands()) > 30


@pytest.mark.parametrize("cmd", loop_commands())
def test_ループの手順と担当の定義に書いた命令は通る(project, cmd):  # noqa: F811
    cmd = re.sub(r"<[^<>]*>|\{[^{}]*\}", "x", cmd)                 # <名前>・{名前} は値に置き換えて打つ
    out = run("guard_bash.py", {"agent_type": "env-engineer", "tool_input": {"command": cmd}}, LOOP, project)
    assert "知らない実行" not in str(out) and "走らせるもの" not in str(out), (cmd, out)


def test_docker_の台本を場所だけで打ったら_bash_を付けると知らせる(project):  # noqa: F811
    out = run("guard_bash.py", {"agent_type": "", "tool_input": {"command": "docker/up.sh"}}, LEAD, project)
    assert "bash docker/up.sh" in out["hookSpecificOutput"]["permissionDecisionReason"]


CONFIG = "[core]\n\trepositoryformatversion = 0\n\tbare = false\n"


@pytest.mark.parametrize("layout, config, want", [
    ("bare", "[core]\n\tfsmonitor = src/x\n", "deny"), (".git", "[core]\n\tfsmonitor = src/x\n", "deny"), (".git", "[include]\n\tpath = x\n", "deny"),
    (".git", CONFIG, "allow"), ("hook", CONFIG, "deny"),
])
def test_書ける場所に置いた_git_の置き場の設定も見る(project, layout, config, want):  # noqa: F811
    at = project / "src/r" if layout == "bare" else project / "src/r/.git"
    for d in ("objects", "refs", "hooks"):
        (at / d).mkdir(parents=True)
    (at / "HEAD").write_text("ref: refs/heads/x\n")
    (at / "config").write_text(config)
    if layout == "hook":
        (at / "hooks/pre-commit").write_text("#!/bin/sh\n")
    for cmd in ("git -C src/r status", "cd src/r && git status"):
        assert bash(cmd, agent="implementer", root=project) == want, cmd
    assert bash("git status", agent="implementer", root=project) == "allow"


def test_main_にいる作業場所からの_push_は_場所を移したように見せても止める(tmp_path, project):  # noqa: F811
    root = repo_on(tmp_path, project, "feat/x")
    subprocess.run(["git", "worktree", "add", "-q", "other", "main"], cwd=root, check=True, capture_output=True)
    assert bash("git push", root=root) == "allow"
    assert bash("cd other && git push", root=root) == "deny"
    for cmd in ("cd other && (cd ..); git push", "cd other; cd .. | true; git push"):
        assert bash(cmd, root=root) == "deny", cmd
