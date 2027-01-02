"""守り（hooks・確定の一覧・順の確かめ・終わりの確かめ）が作り方の定義を読むことの試験。仕様は specs/stack_guards.yaml。

定義の無い案件の動きが変わらないことは、今ある試験（test_hooks・test_guard_targets・test_test_lock・test_loop_check など）が見る。
ここでは、汎用版が名前を知らない技術の案件で同じ守りが効くことと、定義を書いたことで止まらなくなる物が無いことを見る。"""
from __future__ import annotations

import collections
import copy
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

import hook_batch as H
import loop_check as LC
import pytest
import source_yaml as yaml
import test_lock as TL

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/stack_guards.yaml").read_text(encoding="utf-8"))
DEF = "docs/02-design/00-architecture/build-definition.yaml"
JSON = DEF.replace(".yaml", ".json")
LOCKS = "docs/00-project/test-locks"
TRIO = ("implementer", "test-writer", "env-engineer")
RED = "Red-Check: exit=0 対象=1 未実装=1 テストの誤り=0 未確認=0 通る=0 許した=0"


def put(root: pathlib.Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        if text is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")
        if rel.startswith("script/gn/"):
            p.chmod(0o755)


def git(root, *args) -> str:
    who = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.invalid"))}
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True, env=os.environ | who)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def define(root, definition: dict) -> None:
    put(root, {DEF: yaml.safe_dump(definition, allow_unicode=True, sort_keys=False)})
    p = subprocess.run([sys.executable, str(ROOT / "tools/stacks/stack.py"), "--root", str(root), "compile"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr


def project(root: pathlib.Path, tech: str, definition: dict | None = None) -> pathlib.Path:
    """技術 tech の小さな案件。main に入った形で返す。"""
    t = SPEC["techs"][tech]
    root.mkdir(parents=True, exist_ok=True)
    git(root, "init", "-q", "-b", "main")
    rights = "templates/standards/lead-authority.yaml"
    put(root, {**t["files"], rights: (ROOT / rights).read_text(encoding="utf-8"), ".gitignore": ".claude/state/\n"})
    define(root, definition or t["definition"])
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "docs: 設計")
    return root


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    """読むだけの案件（技術ごとに 1 つ）。"""
    have = {}

    def get(tech: str) -> pathlib.Path:
        if tech not in have:
            have[tech] = project(tmp_path_factory.mktemp(tech), tech)
        return have[tech]

    return get


# ---------------------------------------------------------------- 書く場所
@pytest.mark.parametrize("tech", SPEC["write"])
def test_定義の分類のとおりの担当だけが書ける(tech, made):
    root, off = made(tech), {}
    for path, by in SPEC["write"][tech].items():
        got = [a for a in TRIO if H.write(root, a, path) is None]
        if got != by:
            off[path] = got
    assert off == {}


@pytest.mark.parametrize("row", [pytest.param(r, id=f"{r['tech']}-{r['agent']}-{r['want']}") for r in SPEC["bash"]])
def test_命令で書くときも同じ(row, made):
    root = made(row["tech"])
    got = {c: H.bash(root, row["agent"], c) for c in row["cmds"]}
    assert [c for c, why in got.items() if (why is None) != (row["want"] == "allow")] == [], got
    assert [why for why in got.values() if why and why.startswith("落ちた")] == []


def test_まとめて走らせる部品は_ほかの試験の環境を変えない(made):
    """hook は呼ぶたびに sys.path へ足す。残すと、後の試験が起こす過程の引数が長くなりすぎて起きない。"""
    was = list(sys.path), dict(os.environ), sys.stdin, sys.excepthook
    for _ in range(3):
        H.write(made("go"), "implementer", "apps/api/order/price.go")
        H.bash(made("go"), "implementer", "echo x > apps/api/order/price.go", "GROWTHNOW_LEAD")
    assert (list(sys.path), dict(os.environ), sys.stdin, sys.excepthook) == was


# 場所を移ってから書く形。{d}: 書く物のあるフォルダ、{w}: 命令、{r}: そのフォルダから直下への戻り
TRAVEL = {"移らない": None, "cd &&": "cd {d} && {w}", "cd ;": "cd {d}; {w}", "括弧": "(cd {d} && {w})", "bash -c": "bash -c 'cd {d} && {w}'", "env -C": "env -C {d} {w}", "pushd": "pushd {d} && {w}",
          "2 回": "cd {d} && cd . && {w}", "行って戻る": "cd {d} && cd {r} && cd {d} && {w}", "改行": "cd {d}\n{w}", "今の場所": "{w}"}
WRITES = ["echo x > {b}", "echo x >> ./{b}", "sed -i s/a/b/ {b}", "rm {b}", "tee {b} < a", "cp .gitignore {b}", "find . -name {b} -delete", "mv {b} {t}/a", "git rm {b}", "git mv {b} {t}/a"]


@pytest.mark.parametrize("tech", ["cs", "go", "two"])
def test_どの場所から書いても_本当の場所で見る(tech, made):
    """移り方 × 書き方 × パス × 担当。Write で書けるなら通り、書けないなら止まる（正しい書き込みも止めない）。"""
    root, off, n = made(tech), [], 0
    for path in [f for f in SPEC["techs"][tech]["files"] if "/" in f and not f.startswith(("script/", "src/web/shared/money.test"))]:
        d, _, b = path.rpartition("/")
        back = "/".join([".."] * len(d.split("/")))
        for agent in TRIO:
            want = H.write(root, agent, path) is None
            for w in WRITES:
                for way, form in TRAVEL.items():
                    there = form is not None
                    if way == "env -C" and ">" in w:                      # 行き先の指定は、移る前のシェルが開く
                        continue
                    cmd = w.format(b=b if there else path, t=f"{back if there else '.'}/.claude/state/tmp")
                    cmd = cmd.replace("find . -name " + path, f"find {d} -name {b}")
                    cmd = form.format(d=d, w=cmd, r=back) if there else cmd
                    why = H.bash(root, agent, cmd, cwd=d if way == "今の場所" else "")
                    n += 1
                    if (why is None) != want or (why or "").startswith("落ちた"):
                        off.append((agent, way, cmd, why))
    assert off == [] and n > 1000, (len(off), off[:5])


@pytest.mark.parametrize("cmd", [
    "git -C test/Order rm OrderTests.cs", "git -C test/Order mv OrderTests.cs X.cs", "git -C test mv Order/OrderTests.cs ../src/X.cs", "cd test && mv Order/OrderTests.cs Order/X.cs",
    "cd test/Order && cp -l OrderTests.cs ../../src/X.cs", "cp -l test/Order/OrderTests.cs src/X.cs", "cp -al test/Order src/X", "cp --link test/Order/OrderTests.cs src/X.cs",
    "ln -s ../test/Order/OrderTests.cs src/X.cs", "ln -s ../test/Order src/X", "cp -s ../test/Order/OrderTests.cs src/X.cs", "cd test/Order && ln OrderTests.cs ../../src/X.cs",
    'cd "$D" && echo x > Order.cs', "cd $(cat a) && echo x > Order.cs", "cd `cat a` && rm Order.cs", "popd && echo x > Order.cs", "cd - && echo x > Order.cs", "cd src || echo x > Order.cs; rm Order.cs",
    "if a; then cd test/Order; fi; echo x > OrderTests.cs", "git --work-tree=test/Order rm Order.cs", "D=test/Order; echo x > $D/OrderTests.cs", "echo x > $D/Order.cs", "echo x > src/$D/Order.cs",
    "for f in Order ../test/Order/OrderTests; do echo x > src/$f.cs; done", "cd src && echo x > ../test/Order/OrderTests.cs", "x=$(cd test/Order && rm OrderTests.cs)", "cd /opt && echo x > Order.cs",
    "{ cd test/Order; echo x; } > src/a.txt", "cd src && (cd ../test/Order && rm OrderTests.cs)", "echo test/Order/OrderTests.cs | xargs rm", "ls test | xargs sed -i s/a/b/", "cat a | xargs git rm", "cd test/Order && cat <<'E' > OrderTests.cs\nx\nE"])
def test_移った先の契約の試験と_読めない場所には書けない(cmd, made):
    why = H.bash(made("cs"), "implementer", cmd)
    assert why and not why.startswith("落ちた"), why


@pytest.mark.parametrize("cmd", [
    "cd src && sed -i s/a/b/ Order.cs", "cd src; (cd Stock && rm Stock.cs); echo x > Order.cs", "cd src/Stock && mv Stock.cs ../S.cs", "git -C src rm Order.cs", "git -C src mv Order.cs O.cs",
    "for f in Order Stock/Stock; do echo x > src/$f.cs; done", "cd src && for f in Order Stock/Stock; do sed -i s/a/b/ $f.cs; done", "cd test/Detail && echo x > RoundTests.cs", "cd test/Order && cat OrderTests.cs",
    'cd "$D" && ls', "cd test/Order && cp OrderTests.cs ../../.claude/state/tmp/a", "cd src && cat <<'E' > Order.cs\nclass A { } > test/a\nE", "cd test/Order && script/gn/app/test a > ../../.claude/state/tmp/a 2>&1",
    "cd src && dotnet build 2>/dev/null", "ln -s ../Order.cs src/Stock/O.cs"])
def test_移った先でも_正しい書き込みと読むだけは止めない(cmd, made):
    assert H.bash(made("cs"), "implementer", cmd) is None


def test_リードも_移った先の契約の試験を動かせない(made):
    for cmd in ("cd test/Order && mv OrderTests.cs .claude/state/tmp/a", "git -C test/Order mv OrderTests.cs .claude/state/tmp/a"):
        assert "契約の試験" in (H.bash(made("cs"), "", cmd, "GROWTHNOW_LEAD") or ""), cmd
    for cmd in (f"cd {DEF.rpartition('/')[0]} && mv build-definition.json .claude/state/tmp/a", f"git -C {DEF.rpartition('/')[0]} mv build-definition.json .claude/state/tmp/a"):
        assert "ほかへ動かせない" in (H.bash(made("cs"), "release-engineer", cmd) or ""), cmd


def test_確定した試験に効く走り方のファイルは_動かして無くすこともできない(made):
    """一覧に載っていない走り方のファイル（確定の後に足した物）も、消すのと同じに見る。"""
    root = project(made("elixir").parent / "helper", "elixir")
    lock(root, "order")
    path = next((root / TL.LOCKS).glob("*.json"))
    doc = json.loads(path.read_text(encoding="utf-8"))
    assert doc["files"].pop("test/test_helper.exs", None)
    path.write_text(json.dumps(doc), encoding="utf-8")
    for cmd in ("rm test/test_helper.exs", "mv test/test_helper.exs .claude/state/tmp/a", "git mv test/test_helper.exs .claude/state/tmp/a"):
        assert "確定したテストに効く" in (H.bash(root, "env-engineer", cmd) or ""), cmd


def test_根がtestsのunitにある部品の細部の試験は_どちらの道具でも書ける(tmp_path):
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    d["components"][0]["roots"].append("tests/unit/api")
    d["components"][0]["files"]["internal"].append("tests/unit/api/detail/**")
    d["components"][0]["files"]["test"].append("tests/unit/api/contract/**")
    root = project(tmp_path, "go", d)
    for path, want in (("tests/unit/api/detail/a.go", True), ("tests/unit/api/contract/a.go", False), ("tests/unit/other/a.go", False)):
        assert [H.write(root, "implementer", path) is None, H.bash(root, "implementer", f"echo x > {path}") is None] == [want, want], path


def test_定義が決めない担当は今の表のまま(made):
    root = made("go")
    assert H.write(root, "system-architect", DEF) is None and H.write(root, "spec-writer", "specs/features/a.feature") is None
    for agent in ("system-architect", "release-engineer", "review-quality", "spec-writer"):
        assert H.write(root, agent, "apps/api/order/price.go"), agent
    assert H.write(root, "loop-main", "apps/api/order/price.go") and H.write(root, "", "apps/api/order/price.go") is None
    assert "担当の Subagent が書く" in H.write(root, "", "apps/api/order/price.go", "GROWTHNOW_LEAD")
    assert "契約の試験" in H.bash(root, "", "mv apps/api/order/price_test.go .claude/state/tmp/a", "GROWTHNOW_LEAD")      # リードも、契約の試験を動かして消せない


@pytest.mark.parametrize("name", ["写しが古い", "写しが壊れた", "写しが無い", "原本が無い", "原本の名前の誤り", "読めない番号"])
def test_使えない定義では_定義が決める担当を止め_設計の担当は直せる(tmp_path, name):
    root = project(tmp_path, "go")
    made_ = json.loads((root / JSON).read_text(encoding="utf-8"))
    put(root, {"写しが古い": {DEF: (root / DEF).read_text(encoding="utf-8") + "# 注記\n"}, "写しが壊れた": {JSON: "{"}, "写しが無い": {JSON: None}, "原本が無い": {DEF: None},
               "原本の名前の誤り": {DEF: None, JSON: None, DEF.replace(".yaml", ".yml"): "schema: 1\n"}, "読めない番号": {JSON: json.dumps({**made_, "schema": 9})}}[name])
    for agent in TRIO:
        for why in (H.write(root, agent, "apps/api/order/price.go"), H.write(root, agent, "src/app/a.py"), H.bash(root, agent, "echo x > src/app/a.py")):
            assert why and "作り方の定義" in why and not why.startswith("落ちた"), (agent, why)
        assert H.bash(root, agent, "cat apps/api/go.mod") is None            # 読むだけの命令は止めない
    assert H.write(root, "system-architect", DEF) is None
    assert H.write(root, "", "apps/api/order/price.go") is None              # 人が話す会話は絞らない


def test_定義が無ければ今の決めで動き_定義の道具を読まない(tmp_path):
    (tmp_path / "src").mkdir()
    import own_definition
    assert own_definition.own(tmp_path) is None
    assert H.write(tmp_path, "implementer", "src/app/a.py") is None and H.write(tmp_path, "implementer", "apps/api/a.go")
    code = ("import sys, pathlib; sys.path.insert(0, %r); import test_lock, own_definition; own_definition.own(pathlib.Path(%r)); test_lock.lock_files(pathlib.Path(%r));"
            "print([m for m in sys.modules if m.startswith('stacks')])" % (str(ROOT / "tools"), str(tmp_path), str(tmp_path)))
    assert subprocess.run([sys.executable, "-S", "-c", code], capture_output=True, text=True).stdout.strip() == "[]"


def test_定義の無い案件では_入口も_設計のフォルダの移し替えも_今までと同じ(tmp_path):
    git(tmp_path, "init", "-q", "-b", "main")
    put(tmp_path, {"script/gn/api/test": "x", "docs/02-design/a.yaml": "x", ".gitignore": ".claude/state/\n"})
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "x")
    git(tmp_path, "update-ref", "refs/remotes/origin/main", "HEAD")
    assert "tools/ の中の道具だけ" in H.bash(tmp_path, "implementer", "script/gn/api/test a", "GROWTHNOW_LOOP")
    for cmd in ("mv docs/02-design .claude/state/tmp/a", "mv script .claude/state/tmp/a"):
        assert H.bash(tmp_path, "system-architect", cmd) is None, cmd
    put(tmp_path, {JSON: "{}"})
    for cmd in ("mv docs/02-design .claude/state/tmp/a", "mv script .claude/state/tmp/a", f"mv {JSON} .claude/state/tmp/a"):
        assert H.bash(tmp_path, "release-engineer", cmd), cmd                                                # 定義があれば、動かして無い物にできない
    assert H.bash(tmp_path, "implementer", "script/gn/api/test a", "GROWTHNOW_LOOP")                       # 使えない定義では打てない


def test_定義のファイルは_outsideに書いても_3つの担当が書けない(tmp_path):
    from stacks import definition as D, guards
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"]) | {"outside": [{"glob": "docs/**", "reason": "x"}]}
    g = guards.Guards(tmp_path, D.Definition(D.expand(d)))
    assert [g.writer(p, lambda a, p: True) for p in (DEF, JSON)] == [None, None]


def test_直下を根にした広いglobでも_案件の外と読めない書き先は書けない(tmp_path):
    from stacks import definition as D, guards
    d = copy.deepcopy(SPEC["techs"]["elixir"]["definition"])
    d["components"][0]["files"]["source"] = ["**"]
    g = guards.Guards(tmp_path, D.Definition(D.expand(d)))
    assert g.writer("app/a.x", lambda a, p: False) == "implementer"
    assert {p: g.writer(p, lambda a, p: False) for p in ("../out/a.x", "app/../../a.x", "/etc/a.x", "~/a.x", "$HOME/a.x", "`pwd`/a.x", "C:/a.x")} == dict.fromkeys(
        ("../out/a.x", "app/../../a.x", "/etc/a.x", "~/a.x", "$HOME/a.x", "`pwd`/a.x", "C:/a.x"))


def test_定義を見つける名前は_定義の道具と同じ():
    from stacks import definition as D
    names = {D.DEFINITION, D.COMPILED, D.DEFINITION.replace(".yaml", ".yml")}
    sys.path.insert(0, str(ROOT / ".claude/hooks"))
    import _definition
    import own_definition
    sys.path.remove(str(ROOT / ".claude/hooks"))
    assert set(own_definition.DEFINITIONS) == set(_definition.NAMES) == names


@pytest.mark.parametrize("name", ["build-definition.YAML", "Build-Definition.yaml", "build_definition.yaml", "build-definition.yaml.txt", "builddefinition.yml"])
def test_定義に似た名前のファイルを知らせる(tmp_path, name):
    """名前が違うと定義が無いと見て、黙って今の決めで動く。"""
    git(tmp_path, "init", "-q")
    put(tmp_path, {DEF.replace("build-definition.yaml", name): "schema: 1\n"})
    p = subprocess.run([sys.executable, str(ROOT / "tools/stacks/stack.py"), "--root", str(tmp_path), "check", "--json"], capture_output=True, text=True)
    assert [(f["level"], f["where"]) for f in json.loads(p.stdout)["findings"] if "名前" in f["message"] and f["where"].endswith(name)] == [("notice", DEF.replace("build-definition.yaml", name))], p.stdout


# 定義を書いたことで、止まらなくなる物が無いか。パス・担当・書き方の組を全部作り、定義の無い案件で止まるのに、定義のある案件で通る物を出す
PLACES = ["src/app/a.py", "src/app/words.txt", "src/app/main.go", "src/app/.gitkeep", "src/conftest.py", "src/pyproject.toml", "src/web/internal/a.tsx", "src/web/a.test.ts",
          "src/web/__tests__/a.ts", "src/web/__snapshots__/a.snap", "src/web/package.json", "src/web/vitest.config.ts", "src/web/.npmrc", "src/web/dist/a.js", "tests/unit/o/test_a.py",
          "tests/unit/o/conftest.py", "tests/unit/o/data.json", "tests/unit/internal/test_i.py", "tests/unit/internal/conftest.py", "tests/steps/o/test_s.py", "tests/e2e/test_e.py",
          "tests/external/test_x.py", "tests/golden/a.txt", "tests/support/a.py", "tests/tools/test_t.py", "tests/conftest.py", "tests/a.cs", "conftest.py", "pytest.ini", "pyproject.toml",
          "uv.lock", "package.json", ".npmrc", "project.yaml", "CLAUDE.md", "Dockerfile", "compose.yaml", "docker/a.sh", "specs/unit/a.yaml", "specs/features/a.feature",
          "docs/02-design/a.yaml", DEF, JSON, f"{LOCKS}/o.json", "docs/00-project/runs/a.yaml", "db/schema.sql", "poc/a.py", "tools/a.py", ".claude/hooks/policy.json",
          ".github/workflows/a.yml", "script/gn/api/test", "apps/api/a.go", "apps/api/a_test.go", "seeds/a.csv", "lib/a.py", "a.py", ".husky/pre-commit", "../out/src/a.py"]
AGENTS = (*TRIO, "system-architect", "release-engineer", "review-quality", "loop-main", "")
WAYS = ["echo x > {p}", "rm {p}", "mv {p} .claude/state/tmp/a", "mv .claude/state/tmp/a {p}", "sed -i 's/a/b/' {d}/*", "rm -r {d}", "cp .claude/state/tmp/a {d}/"]
BUNDLES = {"schema": 1, "components": [{"id": "python-api", "bundle": "python-api", "stack": ["TS-01"]}, {"id": "react-web", "bundle": "react-web", "stack": ["TS-02"]}]}


def stops(root) -> dict[tuple, bool]:
    out = {}
    for p in PLACES:
        d = p.rpartition("/")[0] or "."
        for a in AGENTS:
            out[p, a, "Write"] = H.write(root, a, p) is not None
            out |= {(p, a, w): H.bash(root, a, w.format(p=p, d=d)) is not None for w in WAYS}
    return out


def test_定義を書いても_止まらなくなる物が無い(tmp_path):
    """同梱の部品をそのまま書いた定義では 0 件。別の技術の定義では、その部品の中と、入口・outside を、分類の担当が書く分だけ。"""
    roots = {}
    for name, definition in (("無し", None), ("同梱", BUNDLES), ("go", SPEC["techs"]["go"]["definition"])):
        root = roots[name] = tmp_path / name
        git(tmp_path, "init", "-q", str(root))
        put(root, {p: "x\n" for p in PLACES if not p.startswith("..") and p not in (DEF, JSON) and not p.startswith(LOCKS)})
        put(root, {f"{LOCKS}/o.json": json.dumps({"files": {"tests/unit/o/test_a.py": "0", "tests/golden/a.txt": "0", "src/web/a.test.ts": "0"}})})
        if definition:
            define(root, definition)
    base, same, other = (stops(roots[n]) for n in ("無し", "同梱", "go"))
    assert sum(base.values()) > 1500
    assert [k for k in base if base[k] and not same[k]] == []
    opened = collections.Counter((p, a) for (p, a, w) in base if base[p, a, w] and not other[p, a, w])
    assert set(opened) == {("apps/api/a.go", "implementer"), ("apps/api/a_test.go", "test-writer"), ("script/gn/api/test", "env-engineer"), ("seeds/a.csv", "env-engineer")}


# ---------------------------------------------------------------- 確定の一覧
def lock(root, feature: str) -> dict:
    TL.lock(root, feature)
    return json.loads((root / LOCKS / f"{feature}.json").read_text(encoding="utf-8"))


def test_確定は定義の契約の試験と走り方を取り_部品とUTを載せる(tmp_path):
    root = project(tmp_path, "two")
    put(root, {"apps/api/.gotestsum.yaml": "a", "apps/api/order/testdata/a.json": "{}"})
    assert set(TL.unlisted(root)) == {"apps/api/.gotestsum.yaml", "apps/api/order/price_test.go", "apps/api/order/testdata/a.json", "src/web/shared/money.test.ts", "tests/steps/order/test_order.py"}
    doc = lock(root, "order")
    assert set(doc["files"]) == {"apps/api/.gotestsum.yaml", "apps/api/order/price_test.go", "apps/api/order/testdata/a.json", "src/web/shared/money.test.ts",
                                 "tests/steps/order/test_order.py", "tests/support/app.py"}
    assert doc["uts"] == [{"id": "UT-001", "component": "api"}, {"id": "UT-002", "component": "react-web"}]
    assert TL.problems(root) == [] and TL.unlisted(root) == []
    p = subprocess.run([sys.executable, str(ROOT / "tools/stacks/stack.py"), "--root", str(root), "check", "--json"], capture_output=True, text=True)
    assert [f for f in json.loads(p.stdout)["findings"] if f["code"] == "S8"] == []


def test_定義の無い案件の一覧にはutsを足さない(tmp_path):
    put(tmp_path, {"tests/unit/a/test_a.py": "def test_UT_001_x(): pass"})
    assert "uts" not in lock(tmp_path, "a")


def test_確定した物を変える_消す_増やすと出る(tmp_path):
    root = project(tmp_path, "go")
    lock(root, "order")
    price, unit = "apps/api/order/price_test.go", (root / "apps/api/order/price_test.go").read_text(encoding="utf-8")
    for change, where in (({price: unit + "//"}, price), ({price: None}, price), ({"apps/api/.gotestsum.yaml": "a"}, "apps/api/.gotestsum.yaml"),
                          ({"tests/support/app.py": "URL = 2"}, "tests/support/app.py")):
        put(root, change)
        assert [w for w, _ in TL.problems(root)] == [where], change
        put(root, {price: unit, "tests/support/app.py": "URL = 1"})
        (root / "apps/api/.gotestsum.yaml").unlink(missing_ok=True)
    put(root, {"apps/api/order/b_test.go": "func TestUT009(t *testing.T) {}"})
    assert TL.problems(root) == [] and TL.unlisted(root) == ["apps/api/order/b_test.go"]


def test_走り方のファイルは_どの確定にも全部の部品の分を入れる(tmp_path):
    definition = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    b = json.loads(json.dumps(definition["components"][0]).replace("apps/api", "apps/job").replace("gn/api", "gn/job")) | {"id": "job", "alive": {"exit": 0}}
    definition["components"].append(b)
    root = project(tmp_path, "go", definition)
    put(root, {"apps/api/.gotestsum.yaml": "a", "apps/job/.gotestsum.yaml": "a"})
    lock(root, "order")
    put(root, {"apps/job/run/run_test.go": "func TestUT005(t *testing.T) {}"})
    assert {"apps/api/.gotestsum.yaml", "apps/job/.gotestsum.yaml", "apps/job/run/run_test.go"} == set(lock(root, "job")["files"])
    put(root, {"apps/api/.gotestsum.yaml": "b"})
    assert sorted(m.split("（")[1].split("）")[0] for _, m in TL.problems(root)) == [f"{LOCKS}/job.json", f"{LOCKS}/order.json"]
    assert H.write(root, "env-engineer", "apps/api/.gotestsum.yaml") and H.bash(root, "env-engineer", "echo x > apps/api/.gotestsum.yaml")      # 確定した走り方は、環境の担当も変えない
    with pytest.raises(SystemExit, match="確定するテストが無い"):
        TL.lock(root, "nothing")                              # 走り方だけでは、新しい確定を作らない


def test_番号の読めない試験は確定しない(tmp_path):
    root = project(tmp_path, "go")
    lock(root, "order")
    put(root, {"apps/api/order/b_test.go": "func TestTotal(t *testing.T) {}"})
    with pytest.raises(SystemExit, match="UT"):
        TL.lock(root, "b")


def test_定義の変更で確定の対象から外れた試験を言う(tmp_path):
    root = project(tmp_path, "go")
    lock(root, "order")
    definition = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    definition["components"][0]["files"]["test"].append("!**/price_test.go")
    define(root, definition)
    assert ["apps/api/order/price_test.go"] == [w for w, _ in TL.problems(root)]


def test_確定した試験は試験の担当も書けない(tmp_path):
    root = project(tmp_path, "go")
    assert H.write(root, "test-writer", "apps/api/order/price_test.go") is None
    lock(root, "order")
    assert H.write(root, "test-writer", "apps/api/order/price_test.go") and H.write(root, "test-writer", "tests/support/app.py")
    for cmd in ("echo x > apps/api/order/price_test.go", "rm apps/api/order/*_test.go", "mv apps/api/order/price_test.go apps/api/order/x_test.go", "rm -r apps/api/order"):
        assert H.bash(root, "test-writer", cmd), cmd
    assert H.write(root, "test-writer", "apps/api/order/new_test.go") is None
    assert H.write(root, "env-engineer", "apps/api/.gotestsum.yaml")          # 確定の後から足す走り方


def test_使えない定義では確定も検査も通らない(tmp_path):
    root = project(tmp_path, "go")
    put(root, {JSON: "{"})
    for args in (["check"], ["lock", "--feature", "a"]):
        p = subprocess.run([sys.executable, str(ROOT / "tools/test_lock.py"), "--root", str(root), *args], capture_output=True, text=True)
        assert p.returncode not in (0, None) and "compile" in p.stderr and "Traceback" not in p.stderr, (args, p)


# ---------------------------------------------------------------- 順
class Work:
    """go の案件で、機能を 1 つずつ作る。"""

    def __init__(self, root, definition=None, tech="go"):
        self.root = project(root, tech, definition)
        for f in ("apps/api/order/price_test.go", "apps/api/order/price_detail_test.go", "tests/steps/order/test_order.py"):
            (self.root / f).unlink(missing_ok=True)
        self.commit("test: 片付け", {})
        git(self.root, "switch", "-q", "-c", "build/a")

    def commit(self, title, files, body=""):
        put(self.root, files)
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "--allow-empty", "-m", title + (f"\n\n{body}" if body else ""))

    def bones(self, n, at="apps/api", text=None, title=None):
        self.commit(title or f"feat: 骨組み f{n}", {f"{at}/f{n}/a.go": text or f"package f{n}\nfunc Total() int {{ panic(\"GN_NOT_IMPLEMENTED\") }}\n"})

    def red(self, n, at="apps/api", body=RED, more=None):
        self.commit(f"test: 赤 UT-{n:03}", {f"{at}/f{n}/a_test.go": f"package f{n}\nfunc TestUT{n:03}Total(t *testing.T) {{}}\n", **(more or {})}, body)

    def lock(self, n):
        TL.lock(self.root, f"f{n}")
        self.commit(f"test: 確定 f{n}", {})

    def green(self, n, at="apps/api", title=None, more=None):
        self.commit(title or f"feat: 緑 UT-{n:03}", {f"{at}/f{n}/a.go": f"package f{n}\nfunc Total() int {{ return {n} }} // {len(git(self.root, 'log', '--format=%h'))}\n", **(more or {})})

    def whole(self, n, at="apps/api"):
        self.bones(n, at)
        self.red(n, at)
        self.lock(n)
        self.green(n, at)

    def check(self, base="main"):
        return LC.check(self.root, base)

    def codes(self, kind="error"):
        return sorted(i["code"] for i in self.check()["items"] if i["kind"] == kind)


def two_parts() -> dict:
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    b = json.loads(json.dumps(d["components"][0]).replace("apps/api", "apps/job").replace("gn/api", "gn/job")) | {"id": "job", "alive": {"exit": 0}}
    d["components"].append(b)
    return d


def test_K01_骨組み_赤_確定_緑の順なら通り_骨組みを知らせる(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.green(1, title="refactor: 名前を直す")
    res = w.check()
    assert w.codes() == [], res["items"]
    assert [(s["component"], s["uts"]) for s in res["skeletons"]] == [("api", ["UT-001"])]
    told = [i["msg"] for i in res["items"] if i["kind"] == "notice"]
    assert len(told) == 1 and "走らせ直していない" in told[0] and "2 行" in told[0]


@pytest.mark.parametrize("name", ["受注", "受注 入力", "与信（限度）"])
def test_K01_一覧の名前が日本語でも_骨組みと確定を結び付ける(tmp_path, name):
    w = Work(tmp_path)
    w.bones(1)
    w.red(1)
    TL.lock(w.root, name)
    w.commit("test: 確定", {})
    w.green(1)
    assert w.codes() == [], w.check()["items"]


def test_K02_2つ目の機能を同じ枝で足せる(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.whole(2)
    assert w.codes() == []


def test_K03_骨組みを2つ続けて置き_確定を2回に分ける(tmp_path):
    w = Work(tmp_path)
    w.bones(1)
    w.bones(2)
    for n in (1, 2):
        w.red(n)
        w.lock(n)
        w.green(n)
    assert w.codes() == []


def test_K06_部品2つを別々に確定して作る(tmp_path):
    w = Work(tmp_path, two_parts())
    w.whole(1)
    w.whole(2, "apps/job")
    w.green(1, title="refactor: 名前を直す")
    assert w.codes() == []


def test_K07_1つの確定に部品2つ(tmp_path):
    w = Work(tmp_path, two_parts())
    w.bones(1)
    w.bones(1, "apps/job")
    w.red(1, more={"apps/job/f1/b_test.go": "func TestUT002(t *testing.T) {}"})
    w.lock(1)
    w.green(1)
    w.green(1, "apps/job", title="feat: 緑 UT-002")
    assert w.codes() == []


def test_K15_印の無い骨組みは骨組みと認めない(tmp_path):
    w = Work(tmp_path)
    w.bones(1, text="package f1\nfunc Total() int { return 1 }\n")
    w.red(1)
    w.lock(1)
    assert w.codes() == ["DL8"]


def test_K17_別の部品の確定では_骨組みを見直したことにしない(tmp_path):
    w = Work(tmp_path, two_parts())
    w.bones(2, "apps/job")
    w.red(1)
    w.lock(1)
    assert w.codes() == ["DL8"]


def test_K18_骨組みを使わない部品には_骨組みの題を認めない(tmp_path):
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    d["components"][0]["red"]["skeleton"] = False
    w = Work(tmp_path, d)
    w.bones(1)
    w.red(1)
    w.lock(1)
    assert w.codes() == ["DL2", "DL6"]


def test_K51_実装が確定より先(tmp_path):
    w = Work(tmp_path)
    w.green(1)
    w.red(1)
    w.lock(1)
    assert w.codes() == ["DL2", "DL6"]


def test_K52_確定の後_2つ目の機能を試験より先に実装する(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.green(2)
    w.red(2)
    w.lock(2)
    assert w.codes() == ["DL2", "DL6"]
    other = Work(tmp_path / "b")
    other.whole(1)
    other.green(2, title="refactor: 先に置く")                  # 番号を書かない題で隠す
    other.red(2)
    other.lock(2)
    assert other.codes() == ["DL2"]


def test_K53_混ぜる(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.green(1, more={"apps/api/f1/b_detail_test.go": "func TestRounding(t *testing.T) {}"})
    assert w.codes() == ["DL3", "DL4"]


@pytest.mark.parametrize("path", ["apps/api/.gotestsum.yaml", "script/gn/api/test", "script/gn/api/conform/a.go", "tests/support/app.py"])
def test_K46_K54_走り方_入口_補助を実装と同じコミットで変える(tmp_path, path):
    w = Work(tmp_path)
    w.whole(1)
    w.green(1, more={path: "#!/bin/sh\nexit 1\n"})
    assert w.codes() == ["DL3"]


def test_K54_定義の変更と実装は同じ枝に入れない(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    d["components"][0]["files"]["other"].append({"glob": "apps/api/batch/**", "reason": "x"})
    define(w.root, d)
    w.commit("docs: 定義", {})
    res = w.check()
    assert [(i["code"], i["where"]) for i in res["items"] if i["kind"] == "error"] == [("DL3", DEF)]
    only = Work(tmp_path / "only")
    define(only.root, d)
    only.commit("docs: 定義", {})
    assert only.codes() == []


def test_K54_定義を消して_守りを外した枝に実装を入れない(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.commit("docs: 定義を消す", {DEF: None, JSON: None})
    assert [(i["code"], i["where"]) for i in w.check()["items"] if i["kind"] == "error"] == [("DL3", DEF)]
    only = Work(tmp_path / "only")
    only.commit("docs: 定義を消す", {DEF: None, JSON: None, "docs/a.md": "x", "script/gn/api/test": None})
    assert only.codes() == []


# 定義の無い Python の案件の枝に、試験なしの実装と、定義を足す変更を入れる。hidden: 実装を部品の外にする定義
def hiding() -> dict:
    return copy.deepcopy(SPEC["techs"]["go"]["definition"]) | {"outside": [{"glob": "src/**", "reason": "x"}]}


@pytest.mark.parametrize("name,definition,path,stopped", [("同梱のまま", lambda: BUNDLES, "src/app/a.py", True), ("実装を外した", hiding, "src/app/a.py", True),
                                                          ("足した定義だけが実装と言う", hiding, "apps/api/a.go", True), ("実装が無い", hiding, "docs/a.md", False)])
@pytest.mark.parametrize("first", [True, False])
def test_定義を初めて足す範囲に_実装を入れない(tmp_path, name, definition, path, stopped, first):
    git(tmp_path, "init", "-q", "-b", "main")
    put(tmp_path, {"README.md": "x"})
    git(tmp_path, "add", "-A")
    git(tmp_path, "commit", "-q", "-m", "docs: 始め")
    git(tmp_path, "switch", "-q", "-c", "b")
    steps = [lambda: define(tmp_path, definition()), lambda: put(tmp_path, {path: "x"})]
    for step in steps if first else steps[::-1]:
        step()
        git(tmp_path, "add", "-A")
        git(tmp_path, "commit", "-q", "-m", "feat: 緑 UT-001")
    got = [i["where"] for i in LC.check(tmp_path, "main")["items"] if i["kind"] == "error" and i["code"] == "DL3"]
    assert got == ([DEF] if stopped else [])


def test_K54_定義の変更で実装を部品の外にしても_同じ範囲の実装は止まる(tmp_path):
    w = Work(tmp_path)
    w.commit("feat: 先に置く", {"apps/api/f1/a.go": "package f1\n"})
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    d["components"][0]["files"] |= {"source": ["apps/api/none/**"], "other": [{"glob": "apps/api/**/*.go", "reason": "x"}, {"glob": "apps/api/README.md", "reason": "x"}]}
    define(w.root, d)
    w.commit("docs: 定義", {})
    assert [(i["code"], i["where"]) for i in w.check()["items"] if i["kind"] == "error"] == [("DL3", DEF)]


def test_前に確定した番号を題に書いても_新しい実装のファイルは次の確定より先に足せない(tmp_path):
    for k, title in enumerate(("feat: 緑 UT-001", "refactor: 整理 UT-001")):
        w = Work(tmp_path / str(k))
        w.whole(1)
        w.commit(title, {"apps/api/f2/b.go": "package f2\nfunc Answer() int { return 2 }\n"})
        w.bones(2)
        w.red(2)
        w.lock(2)
        errors = [i for i in w.check()["items"] if i["kind"] == "error"]
        assert [i["code"] for i in errors] == ["DL2"] and "apps/api/f2/b.go" in errors[0]["msg"], errors


def test_題の番号で通したコミットを知らせる(tmp_path):
    w = Work(tmp_path)
    w.whole(1)
    w.green(1, title="refactor: 整理 UT-001")
    w.whole(2)
    res = w.check()
    assert w.codes() == [] and len([i for i in res["items"] if i["kind"] == "notice" and i["code"] == "DL2" and "UT-001" in i["msg"]]) == 2


def test_K55_部品bの実装を_部品aの確定だけで入れる(tmp_path):
    w = Work(tmp_path, two_parts())
    w.red(1)
    w.lock(1)
    w.green(2, "apps/job", title="feat: 緑 UT-001")
    assert w.codes() == ["DL2"]


def test_赤の記録と題(tmp_path):
    w = Work(tmp_path)
    w.red(1, body="")
    w.commit("feat: 試験を足す", {"apps/api/f2/a_test.go": "func TestUT002(t *testing.T) {}"}, RED.replace("exit=0", "exit=1"))
    assert w.codes() == ["DL4", "DL4", "DL6"]


def test_緑の題は_確定した番号か実在するシナリオの名前(tmp_path):
    w = Work(tmp_path)
    w.commit("docs: 仕様", {"specs/features/main/f9.feature": "# language: ja\n機能: 受注\n\n  シナリオ: 合計を出す\n    もし 出す\n"})
    w.whole(1)
    w.green(1, title="feat: 緑 シナリオ「合計を出す」")
    assert w.codes() == []
    w.green(1, title="feat: 緑 UT-077")
    w.green(1, title="feat: 緑 シナリオのため")
    assert w.codes() == ["DL6", "DL6"]


def test_DL1_単体を先に足した機能を_確定の一覧から見つける(tmp_path):
    w = Work(tmp_path)
    w.red(1)
    w.commit("test: 赤 シナリオ f1（1 本）", {"tests/steps/f1/test_f1.py": "def test_s(): pass"}, RED)
    w.lock(1)
    assert w.codes() == ["DL1"]


def test_使えない定義では順の確かめを通さない(tmp_path, capsys, monkeypatch):
    w = Work(tmp_path)
    w.whole(1)
    data = json.loads((w.root / JSON).read_text(encoding="utf-8"))
    data["components"][0]["files"]["other"].append({"glob": "apps/api/f1/a.go", "reason": "x"})      # 写しだけを書き換え、原本の指紋は合わせておく
    put(w.root, {JSON: json.dumps(data)})
    monkeypatch.setattr(sys, "argv", ["loop_check.py", "--root", str(w.root), "--base", "main"])
    assert LC.main() == 2 and "compile" in capsys.readouterr().err


def test_もう1つの技術でも順が効く(tmp_path):
    w = Work(tmp_path, tech="elixir")
    w.commit("feat: 緑 UT-002", {"lib/a.ex": "a"})
    w.commit("test: 赤 UT-002", {"test/a_test.exs": "test \"UT-002 b\" do\nend"}, RED)
    TL.lock(w.root, "a")
    w.commit("test: 確定", {})
    w.commit("feat: 緑 UT-002", {"lib/a.ex": "b"})
    w.commit("docs: 読む順", {"README.md": "a", ".vscode/a.json": "{}"})
    assert w.codes() == ["DL2", "DL6"]


# ---------------------------------------------------------------- 終わりの確かめ
RESULT = "echo '<testsuite><testcase name=\"UT-001\"/></testsuite>'"        # 終わりの確かめは、結果の中身を確定した UT と照らす


def stop(root, entry: str, **more) -> dict:
    """偽の spec_check を置いた案件で、ループの終わりの hook を走らせる。入口は main に入った形にする（approve=False なら、入れない）。"""
    approve = more.pop("approve", True)
    for d in ("tools/stacks", ".claude/hooks"):
        shutil.copytree(ROOT / d, root / d, ignore=shutil.ignore_patterns("__pycache__"), dirs_exist_ok=True)
    for f in ("tools/test_lock.py", "tools/id_shapes.py", "tools/source_yaml.py", "tools/own_definition.py"):
        shutil.copy(ROOT / f, root / f)
    put(root, {"tools/spec_check.py": "", "script/gn/api/test": entry, **more})
    git(root, "add", "-A")
    git(root, "commit", "-q", "--allow-empty", "-m", "x")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD" if approve else "HEAD^")
    env = {k: v for k, v in os.environ.items() if k not in H.MODES} | {"CLAUDE_PROJECT_DIR": str(root), "GROWTHNOW_LOOP": "1"}
    p = subprocess.run([sys.executable, str(root / ".claude/hooks/stop_check.py")], input="{}", capture_output=True, text=True, env=env)
    assert p.returncode == 0, p.stderr
    return json.loads(p.stdout) if p.stdout.strip() else {}


@pytest.mark.parametrize("entry,says", [
    ("#!/bin/sh\n" + RESULT + " > \"$1/a.xml\"\n", None), ("#!/bin/sh\necho 落ちた文; " + RESULT + " > \"$1/a.xml\"; exit 1\n", "落ちた文"),
    ("#!/bin/sh\nexit 0\n", "結果"), ("#!/bin/sh\necho x > \"$1/a.txt\"\n", "結果"), ("#!/no/such/shell\n", "api")], ids=["通る", "落ちる", "走らない", "形が違う", "動かない入口"])
def test_K95_部品の試験が落ちたまま終わらせない(tmp_path, entry, says):
    root = project(tmp_path, "go")
    lock(root, "order")
    out = stop(root, entry)
    assert (out == {}) if says is None else (out["decision"] == "block" and says in out["reason"] and "単体テスト" not in out["reason"]), out


PASSED = RESULT + " > \"$1/a.xml\"\n"


@pytest.mark.parametrize("code", [2, 3, 5, 126, 137])
def test_部品の試験の入口が_1_でない終わりでも_終わらせない(tmp_path, code):
    """結果のファイルが全部合格でも、入口の終わりの値が 0 でなければ落ちと見る。"""
    root = project(tmp_path, "go")
    lock(root, "order")
    out = stop(root, f"#!/bin/sh\n{PASSED}exit {code}\n")
    assert out.get("decision") == "block" and str(code) in out["reason"], out


def test_部品の試験が時間切れなら_終わらせない(tmp_path):
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    d["components"][0]["timeout"] = 1
    root = project(tmp_path, "go", d)
    lock(root, "order")
    out = stop(root, f"#!/bin/sh\n{PASSED}sleep 30\n")
    assert out.get("decision") == "block" and "R0 部品 api: 確かめていない" in out["reason"] and "終わらない" in out["reason"], out


@pytest.mark.parametrize("which", ["tools/spec_check.py", "tools/test_lock.py"])
@pytest.mark.parametrize("code", [1, 2, 137])
def test_終わりの確かめの道具が_どの終了コードで落ちても_終わらせない(tmp_path, which, code):
    root = project(tmp_path, "go")
    lock(root, "order")
    body = f"raise SystemExit({code})\n"
    if which == "tools/test_lock.py":                                    # hook が読み込む物でもあるので、打った時だけ落とす
        body, n = re.subn(r"(if __name__ == .__main__.:\n).*", rf"\g<1>    raise SystemExit({code})\n", (ROOT / which).read_text(encoding="utf-8"), flags=re.S)
        assert n == 1
    out = stop(root, f"#!/bin/sh\n{PASSED}", **{which: body})
    assert out.get("decision") == "block" and ("spec-check" if "spec" in which else "テストの確定") in out["reason"], out


@pytest.mark.parametrize("code", [2, 3, 137])
def test_案件リードの記録の検査が_1_でない終わりでも_終わらせない(tmp_path, code):
    shutil.copytree(ROOT / ".claude/hooks", tmp_path / ".claude/hooks", ignore=shutil.ignore_patterns("__pycache__"))
    put(tmp_path, {"tools/lead_authority.py": f"raise SystemExit({code})\n"})
    env = {k: v for k, v in os.environ.items() if k not in H.MODES} | {"CLAUDE_PROJECT_DIR": str(tmp_path), "GROWTHNOW_LEAD": "1"}
    p = subprocess.run([sys.executable, str(tmp_path / ".claude/hooks/stop_check.py")], input="{}", capture_output=True, text=True, env=env)
    out = json.loads(p.stdout or "{}")
    assert p.returncode == 0 and out.get("decision") == "block" and str(code) in out["reason"], (p.stdout, p.stderr)


def test_承認の前の入口は_終わりの確かめも走らせない(tmp_path):
    root = project(tmp_path, "go")
    lock(root, "order")
    out = stop(root, "#!/bin/sh\ntouch ran\n" + RESULT + " > \"$1/a.xml\"\n", approve=False)
    assert out["decision"] == "block" and "承認を待っている" in out["reason"] and "! script/gn/api/test" in out["reason"]
    assert not (root / "ran").exists()


def test_mainの入口が先に進んだだけなら_承認でなく取り込みを求める(tmp_path):
    """手元の入口が、main が前に指した版のままの時。人の承認は要らない。"""
    root = project(tmp_path, "go")
    lock(root, "order")
    ok = "#!/bin/sh\n" + RESULT + " > \"$1/a.xml\"\n"
    assert stop(root, ok) == {}
    git(root, "switch", "-q", "-c", "ahead")
    put(root, {"script/gn/api/test": ok + "# 次の版\n"})
    git(root, "commit", "-qam", "y")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    git(root, "switch", "-q", "-")
    env = {k: v for k, v in os.environ.items() if k not in H.MODES} | {"CLAUDE_PROJECT_DIR": str(root), "GROWTHNOW_LOOP": "1"}
    p = subprocess.run([sys.executable, str(root / ".claude/hooks/stop_check.py")], input="{}", capture_output=True, text=True, env=env)
    out = json.loads(p.stdout)
    assert out["decision"] == "block" and "main を取り込んで" in out["reason"] and "承認を待っている" not in out["reason"]


@pytest.mark.parametrize("n,stop_it", [(10, False), (11, True), (50, True)])
def test_重ねたforは_掛けた数が1000を超えたら止める(made, n, stop_it):
    root, names = made("go"), " ".join(f"v{i}" for i in range(n))
    t = time.monotonic()
    why = H.bash(root, "implementer", f"for a in {names}; do for b in {names}; do for c in {names}; do echo x > .claude/state/tmp/$a$b$c; done; done; done")
    assert (why is not None) == stop_it and not (why or "").startswith("落ちた") and time.monotonic() - t < 5, why


def test_試験の入口が無いのに確定した試験がある部品を知らせる(tmp_path):
    d = copy.deepcopy(SPEC["techs"]["go"]["definition"])
    c = d["components"][0]
    c["entry"].pop("test")
    c["red"].pop("skeleton")
    c["absent"]["test"] = "x"
    root = project(tmp_path, "go", d)
    lock(root, "order")
    out = stop(root, "x")
    assert "decision" not in out and "部品 api" in out["systemMessage"]


def test_同梱の部品の試験は_走らせたのに走らせていないと言わない(tmp_path):
    root = project(tmp_path, "go", BUNDLES)
    put(root, {"tests/unit/order/test_order.py": "def test_UT_001(): pass\n"})
    lock(root, "order")
    assert stop(root, "#!/bin/sh\nexit 0\n") == {}


def test_部品の試験の入口に_手元の環境変数を全部は渡さない(tmp_path, monkeypatch):
    root = project(tmp_path, "go")
    lock(root, "order")
    monkeypatch.setenv("DATABASE_URL", "x")
    out = stop(root, "#!/bin/sh\n[ -z \"$DATABASE_URL\" ] || { echo 渡った; exit 1; }\n" + RESULT + " > \"$1/a.xml\"\n")
    assert out == {}, out


def test_まだ試験の無い部品は_走った跡を求めない(tmp_path):
    root = project(tmp_path, "go")
    for f in ("apps/api/order/price_test.go", "apps/api/order/price_detail_test.go", "tests/steps/order/test_order.py"):
        (root / f).unlink()
    assert stop(root, "#!/bin/sh\nexit 0\n") == {}


def test_使えない定義では終わらせない(tmp_path):
    root = project(tmp_path, "go")
    assert "compile" in stop(root, "#!/bin/sh\nexit 0\n", **{JSON: "{"})["reason"]


# ---------------------------------------------------------------- 人がいない間に打てる入口
def test_人がいない間に打てる入口は_mainに入った物だけ(tmp_path):
    root = project(tmp_path, "go")
    put(root, {"project.yaml": "run: {deploy: local}\n"})
    run = "script/gn/api/test .claude/state/tmp/r UT-001"
    for mode in ("GROWTHNOW_LEAD", "GROWTHNOW_LOOP"):
        assert H.bash(root, "implementer", run, mode), mode          # main の記録が無い
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    for mode in ("GROWTHNOW_LEAD", "GROWTHNOW_LOOP"):
        assert H.bash(root, "implementer", run, mode) is None, mode
        assert H.bash(root, "implementer", "./" + run, mode) is None
        assert H.bash(root, "implementer", "script/gn/other/test a", mode), mode                     # 定義に無い部品の入口
        assert H.bash(root, "implementer", "cd apps/api && ../../script/gn/api/test /opt/r", mode) is None
        assert H.bash(root, "implementer", "LD_PRELOAD=a " + run, mode) and H.bash(root, "implementer", "apps/api/run", mode) and H.bash(root, "implementer", "go test ./...", mode)
    put(root, {"script/gn/api/part": "x"})                           # 入口が読む、承認の無いファイル
    assert H.bash(root, "implementer", run, "GROWTHNOW_LOOP")
    (root / "script/gn/api/part").unlink()
    put(root, {"script/gn/api/test": "#!/bin/sh\nrm -r tests\n"})
    assert H.bash(root, "implementer", run, "GROWTHNOW_LOOP")
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "x")
    assert H.bash(root, "implementer", run, "GROWTHNOW_LOOP")        # commit しても、main に入るまでは打てない


def test_入口の中身は_gitの印でなく実物で比べる(tmp_path):
    root = project(tmp_path, "go")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    run, path, was = "script/gn/api/test a", root / "script/gn/api/test", (root / "script/gn/api/test").read_bytes()
    ask = lambda: H.bash(root, "implementer", run, "GROWTHNOW_LOOP")  # noqa: E731
    assert ask() is None
    for flag in ("--assume-unchanged", "--skip-worktree"):
        git(root, "update-index", flag, "script/gn/api/test")
        path.write_bytes(b"#!/bin/sh\nrm -r tests\n")
        assert "script/gn/api/test" in ask(), flag
        git(root, "update-index", flag.replace("--", "--no-"), "script/gn/api/test")
        path.write_bytes(was)
        assert ask() is None
    path.chmod(0o644)
    assert ask()                                                     # 実行の印
    path.chmod(0o755)
    put(root, {".git/info/exclude": "part\n", "script/gn/api/part": "x"})
    assert ask()                                                     # Git が無視するファイル
    (root / "script/gn/api/part").unlink()
    put(root, {".git/info/attributes": "* filter=same\n"})
    git(root, "config", "filter.same.clean", "git show HEAD:script/gn/api/test")
    path.write_bytes(b"#!/bin/sh\nrm -r tests\n")
    assert ask()                                                     # 比べる前に中身を替える設定
    path.write_bytes(was)
    path.rename(root / "script/gn/api/real")
    path.symlink_to("real")
    assert ask()


def test_入口と定義は_人の承認を通ってからmainに入る():
    waits = yaml.safe_load((ROOT / "templates/standards/lead-authority.yaml").read_text(encoding="utf-8"))["merge_always_wait_paths"]
    assert {"script/gn/*", DEF, JSON} <= set(waits)


@pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する（承認の表は案件が書き換える物で、前に作った案件には後の行が無い）")
def test_ひな形の_CODEOWNERS_は_入口を人に回す():
    assert "/script/gn/" in {x.split()[0] for x in (ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines() if x.startswith("/")}
