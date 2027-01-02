"""部品の道具と DB をそろえる道具を、本物の Docker と道具で動かす。案件に配る手本（env-setup の references/components.md）の例を、書いてあるまま使う。

汎用版が決め打ちで持たない技術（Go と MySQL）と、PostgreSQL の例の 2 つ。見るのは、決めた版の道具が入ること・DB が起きること・
前の試験が入れた行が、次の試験に残らないこと・既定の番号が別の物に使われていても、そちらに触らないこと。イメージと道具を取るので、GitHub の実行環境だけで回す（手元で回すときは STACK_ENV_REAL=1）。
"""
import os
import pathlib
import re
import shutil
import socket
import subprocess

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "payload/.claude/skills/env-setup/references/components.md"
TABLES = "CREATE TABLE customers (id INT PRIMARY KEY, name VARCHAR(40) NOT NULL);\n"
SEED = "INSERT INTO customers VALUES (1, '初めの 1 件');\n"
WHY = "本物の Docker を使い、イメージと道具を取る。GitHub の実行環境で回す（手元では STACK_ENV_REAL=1）"


def examples() -> dict[str, dict[str, str]]:
    """例の名前（### 例: の後）→ ファイル（#### の見出し）→ 中身。"""
    out = {}
    for part in re.split(r"^### 例: ", PAGE.read_text(encoding="utf-8"), flags=re.M)[1:]:
        name, body = part.split("\n", 1)
        body = re.split(r"^#{2,3} ", body, flags=re.M)[0]
        out[name.strip()] = dict(re.findall(r"^#### `([^`]+)`.*?\n+```\w*\n(.*?)^```", body, flags=re.M | re.S))
    return out


def definition(entry: dict, env: dict) -> dict:
    absent = {k: "この試験では使わない" for k in ("setup", "build", "test", "lint", "start", "dependency_commands", "screens") if k not in entry}
    return {"schema": 1, "components": [{"id": "api", "stack": ["TS-01"], "roots": ["apps/api"], "files": {"source": ["apps/api/**"]}, "entry": entry,
                                         "env": env, "absent": absent}]}


def project(root: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    """案件と同じ形: 直下に汎用版の道具と pyproject.toml がある。"""
    shutil.copytree(ROOT / "payload/tools", root / "tools", ignore=shutil.ignore_patterns("__pycache__"))
    shutil.copy(ROOT / "payload/pyproject.toml", root)
    entry = {pathlib.Path(rel).name: rel for rel in files if rel.startswith("script/gn/api/") and not rel.endswith(".sh")}
    env = {"services": "docker/services.compose.yaml", **({"tools": [{"name": "go", "version": "1.27"}]} if "setup" in entry else {})}
    files = {**files, "apps/api/go.mod": "module example.com/api\n\ngo 1.27\n", "db/mysql/tables.sql": TABLES, "db/schema.sql": TABLES, "db/seed.sql": SEED,
             "docs/02-design/00-architecture/build-definition.yaml": yaml.safe_dump(definition(entry, env), allow_unicode=True)}
    for rel, text in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        if rel in entry.values():
            p.chmod(0o755)
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    return root


def sh(root, command: str, **env) -> subprocess.CompletedProcess:
    return subprocess.run(["bash", "-c", command], cwd=root, capture_output=True, text=True, env={**os.environ, **env})


def ok(p: subprocess.CompletedProcess) -> str:
    assert p.returncode == 0, p.stdout + p.stderr
    return p.stdout


NODE = "TypeScript と Node"
QUERY = {"Go と MySQL": "mysql -N -uapp -pci-only-password app -e", "PostgreSQL": "psql -X -q -t -A -U app -d app -c"}


USUAL = {"Go と MySQL": 3306, "PostgreSQL": 5432}


@pytest.fixture
def taken(name):
    """既定の番号を、開発用の DB の代わりに先に使っておく。つながれたら数える。"""
    with socket.create_server(("127.0.0.1", USUAL[name]), backlog=8) as s:
        s.settimeout(0.2)
        yield s
        with pytest.raises(TimeoutError):
            s.accept()


@pytest.mark.skipif(os.environ.get("GITHUB_ACTIONS") != "true" and not os.environ.get("STACK_ENV_REAL"), reason=WHY)
@pytest.mark.parametrize("name", QUERY)
def test_手本の例で_道具と_DB_がそろい_前の試験の行が残らない(name, taken, tmp_path):
    root = project(tmp_path / "pj", examples()[name])
    tool, later = "uv run python tools/stacks/environment.py", tmp_path / "github_env"
    ok(sh(root, "uv run python tools/stacks/stack.py compile"))
    step = yaml.safe_load((root / "tools/stacks/env/action.yml").read_text(encoding="utf-8"))["runs"]["steps"][0]["run"]
    try:
        said = ok(sh(root, step, COMPONENT="", GITHUB_ENV=str(later)))       # GitHub が打つ段と同じ文
        assert ("go 1.27" in said) == ("MySQL" in name), said
        if (root / "script/gn/api/env.sh").is_file():                        # 申告でなく、後の段（別のプロセス）が使う道具の版
            assert "go1.27" in ok(sh(root, ". script/gn/api/env.sh && go version"))
        values = dict(x.split("=", 1) for x in later.read_text(encoding="utf-8").splitlines())
        port = next(v for k, v in values.items() if k.endswith("PORT"))
        assert int(port) != USUAL[name]
        socket.create_connection(("127.0.0.1", int(port)), timeout=5).close()
        mine = ok(sh(root, "docker compose ls --format json"))
        (group,) = set(re.findall(r'"Name":"(gn-env-[0-9a-f]+)"', mine))

        def ask(sql: str) -> str:
            return ok(sh(root, f'docker compose -p {group} exec -T db {QUERY[name]} "{sql}"')).strip()

        for _ in range(2):                                                   # 前の試験が残した行があれば、2 度目の INSERT か数で落ちる
            ok(sh(root, f"{tool} reset"))
            assert ask("SELECT COUNT(*) FROM customers") == "1"
            ask("INSERT INTO customers VALUES (2, 'x')")
            assert ask("SELECT COUNT(*) FROM customers") == "2"
        far = sh(root, f"{tool} reset", DOCKER_HOST="tcp://127.0.0.1:1")
        assert far.returncode == 2 and "この機械" in far.stderr, far
        file = root / "docker/services.compose.yaml"                         # 起こした後に番号を書き換えた形
        kept = file.read_text(encoding="utf-8")
        file.write_text(kept.replace(f'ports: ["{USUAL[name]}"]', 'ports: ["3999"]'), encoding="utf-8")
        moved = sh(root, f"{tool} reset")
        assert moved.returncode == 2 and "3999" in moved.stderr, moved
        file.write_text(kept, encoding="utf-8")
        assert ask("SELECT COUNT(*) FROM customers") == "2"                  # 止めた 2 回は、何も消していない
    finally:
        down = sh(root, f"{tool} down")
    ok(down)
    assert group not in ok(sh(root, "docker compose ls -a --format json"))
    gone = sh(root, f"{tool} reset")
    assert gone.returncode == 2 and "prepare" in gone.stderr, gone


def test_手本に_試験が動かす例がある():
    found = examples()
    assert set(found) == {*QUERY, NODE}                                       # 足した例が、どの試験にも動かされないままにならない
    for name in QUERY:
        assert {"docker/services.compose.yaml", "script/gn/api/db_reset"} <= set(found[name]), name
    assert {f"script/gn/api/{x}" for x in ("env.sh", "setup", "lint", "test", "start")} <= set(found[NODE])      # 最後まで動かすのは test_stack_minimal.py
