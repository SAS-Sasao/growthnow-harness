"""本物の技術（Node の JavaScript と Go）の小さな案件を、汎用版の道具を 1 字も変えずに、赤 → 確定 → 緑 → CI → 終わりまで通す。

案件に配る物（payload）の写しに、定義・入口・仕様だけを足す。CI は .github/workflows/ci.yml の段の run をそのまま走らせる。
払う約束: 正しい順なら全部の段が通る。骨組みに答えを書く・実装を 1 文字壊す・確定した期待値を変えると、決めた段が止める。
道具（node・go）は GitHub の実行環境に初めから入っている。手元に無ければ飛ばし、CI では飛ばさずに落とす。"""
from __future__ import annotations

import os
import pathlib
import re
import shutil
import subprocess
import sys

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / "payload"
DEF = "docs/02-design/00-architecture/build-definition.yaml"
MARK = "GN_NOT_IMPLEMENTED"
WHO = {f"GIT_{x}_{k}": v for x in ("AUTHOR", "COMMITTER") for k, v in (("NAME", "t"), ("EMAIL", "t@example.invalid"))}

UNIT = """items:
  - {id: UT-001, name: 枠ちょうどの金額は通す, title: 枠ちょうど, fn: [FN-001], target: {module: MD-01, function: judge}, input: {限度: 100, 使用: 40, 金額: 60}, expected: ok}
  - {id: UT-002, name: 枠を 1 超える金額は保留にする, title: 枠を 1 超える, fn: [FN-001], target: {module: MD-01, function: judge}, input: {限度: 100, 使用: 41, 金額: 60}, expected: hold}
  - {id: UT-003, name: 使った分を引いた残りの枠を返す, title: 残りの枠, fn: [FN-002], target: {module: MD-01, function: rest}, input: {限度: 100, 使用: 41}, expected: 59}
"""
REQ = "docs/01-requirements"
REQUIREMENTS = {
    f"{REQ}/00-input/rfp-items.yaml": "items:\n  - {id: RFP-001, text: 与信の枠を確かめる, kind: 要求, route: {to: [RQ-001]}}\n",
    f"{REQ}/01-requests/requests.yaml": "items:\n  - {id: RQ-001, text: 与信の枠を確かめたい, source: [RFP-001], handling: 要件にした}\n",
    f"{REQ}/02-business/stakeholders.yaml": "items:\n  - {id: SH-01, role: 営業事務}\n",
    f"{REQ}/02-business/business-requirements.yaml": "processes:\n  - {id: BP-01, name: 与信}\nitems:\n  - {id: BR-001, target_roles: [SH-01], process: BP-01, requests: [RQ-001], "
                                                       "system_scope: [{step: 判定, by: システム}]}\n",
    f"{REQ}/03-system/functional-requirements.yaml": "items:\n" + "".join(
        f"  - {{id: FN-00{n}, name: {name}, kind: 機能, br: [BR-001], inputs: [金額], outputs: [結果], rules: [枠を確かめる], volume: 1 日 100 件, roles: [営業事務], exceptions: [枠が無い]}}\n"
        for n, name in ((1, "与信の判定"), (2, "残りの枠"))),
}
FEATURE = """# language: ja
機能: 与信 {n}

  @FN-00{n}
  シナリオ: {title}
    もし "{args}" で判定する
    ならば "{want}" と出る
"""
STEPS = '''from pytest_bdd import parsers, scenarios, then, when

scenarios("{feature}.feature")


@when(parsers.parse('"{{args}}" で判定する'), target_fixture="got")
def run(outside, args):
    return outside.run("credit", *args.split())


@then(parsers.parse('"{{want}}" と出る'))
def see(got, want):
    assert got.ok and got.out.strip() == want, got.out + got.err
'''
JUNIT = '''import json, pathlib, sys
from xml.sax.saxutils import quoteattr as q
said, ended, rows = {}, {}, []
for line in sys.stdin:
    try:
        e = json.loads(line)
    except ValueError:
        print(line, end="")
        continue
    key = (e.get("Package", ""), e.get("Test", ""))
    said[key] = said.get(key, "") + e.get("Output", "")
    print(e.get("Output", ""), end="")
    if e["Action"] in ("pass", "fail", "skip") and key[1]:
        ended[key] = e["Action"]
for key, how in ended.items():
    inner = {"pass": "", "skip": "<skipped/>", "fail": "<failure message=%s/>" % q("".join(c for c in said[key] if c.isprintable() or c == " "))}[how]
    rows.append("<testcase classname=%s name=%s>%s</testcase>" % (q(key[0]), q(key[1]), inner))
pathlib.Path(sys.argv[1], "go.xml").write_text("<testsuite>" + "".join(rows) + "</testsuite>", encoding="utf-8")
'''
JS_TEST = 'import {{ test }} from "node:test";\nimport assert from "node:assert/strict";\nimport {{ {f} }} from "../src/{f}.mjs";\n{rows}'
GO_TEST = 'package credit\n\nimport "testing"\n\n{rows}'
# 技術ごとに、定義の差・入口・機能ごとの（骨組み・契約の試験・実装・壊した実装）
TECHS = {
    "node": {
        "files": {"source": ["apps/credit/**/*.mjs"], "test": ["apps/credit/test/**/*.test.mjs"], "internal": [], "depends": ["apps/credit/package.json"]},
        "red": {"skeleton": True, "marker": MARK},
        "entry": {
            "setup": '#!/bin/sh\nprintf "node\\t%s\\n" "$(node --version | tr -d v)" > "$1/versions.txt"\n',
            "lint": "#!/bin/sh\nfind apps/credit -name '*.mjs' -print0 | xargs -0 -n 1 node --check\n",
            "start": '#!/bin/sh\nexec node apps/credit/src/main.mjs "$@"\n',
            "test": '#!/bin/sh\nout=$1; shift\nonly=$(echo "$*" | tr " " "|")\n'
                    'exec node --test --test-reporter=junit --test-reporter-destination="$out/unit.xml" ${only:+--test-name-pattern="$only"} $(find apps/credit/test -name "*.test.mjs")\n'},
        "base": {"apps/credit/package.json": '{"name": "credit", "private": true, "type": "module"}\n',
                 "apps/credit/src/main.mjs": 'const [name, ...rest] = process.argv.slice(2);\nconst found = await import(`./${name}.mjs`);\nconsole.log(found[name](...rest.map(Number)));\n'},
        "code": {
            1: ("apps/credit/src/judge.mjs", f'export function judge(limit, used, amount) {{ throw new Error("{MARK}"); }}\n',
                'export function judge(limit, used, amount) { return used + amount <= limit ? "ok" : "hold"; }\n', ("<=", "<")),
            2: ("apps/credit/src/rest.mjs", f'export function rest(limit, used) {{ throw new Error("{MARK}"); }}\n', "export function rest(limit, used) { return limit - used; }\n", ("-", "+"))},
        "tests": {
            1: ("apps/credit/test/judge.test.mjs", JS_TEST.format(f="judge", rows='test("UT-001 枠ちょうど", () => assert.equal(judge(100, 40, 60), "ok"));\n'
                                                                   'test("UT-002 枠を 1 超える", () => assert.equal(judge(100, 41, 60), "hold"));\n')),
            2: ("apps/credit/test/rest.test.mjs", JS_TEST.format(f="rest", rows='test("UT-003 残りの枠", () => assert.equal(rest(100, 41), 59));\n'))},
    },
    "go": {
        "files": {"source": ["apps/credit/**/*.go"], "test": ["apps/credit/**/*_test.go"], "internal": [], "depends": ["apps/credit/go.mod"]},
        "red": {"skeleton": True, "marker": MARK, "isolate": True},                       # panic は、同じ組の残りの試験を道連れにする
        "entry": {
            "setup": '#!/bin/sh\nprintf "go\\t%s\\n" "$(go env GOVERSION | sed s/go//)" > "$1/versions.txt"\n',
            "lint": "#!/bin/sh\ncd apps/credit && go vet ./...\n",
            "start": '#!/bin/sh\ncd apps/credit && exec go run . "$@"\n',
            "test": '#!/bin/bash\nset -o pipefail\nout=$1; shift\nonly=$(echo "$*" | tr " -" "|_")\ncd apps/credit\n'
                    'go test -count=1 -json ${only:+-run "$only"} ./... 2>&1 | python3 ../../script/gn/credit/junit "$out"\n',
            "junit": JUNIT},
        "base": {"apps/credit/go.mod": "module credit\n\ngo 1.21\n",
                 "apps/credit/main.go": 'package main\n\nimport (\n\t"credit/credit"\n\t"fmt"\n\t"os"\n\t"strconv"\n)\n\nfunc main() {\n\tn := []int{}\n\tfor _, a := range os.Args[2:] {\n'
                                        '\t\tv, _ := strconv.Atoi(a)\n\t\tn = append(n, v)\n\t}\n\tfmt.Println(credit.Run(os.Args[1], n))\n}\n',
                 "apps/credit/credit/run.go": 'package credit\n\nvar calls = map[string]func([]int) any{}\n\n// Run は名前で呼ぶ。\nfunc Run(name string, n []int) any { return calls[name](n) }\n'},
        "code": {
            1: ("apps/credit/credit/judge.go", f'package credit\n\nfunc init() {{ calls["judge"] = func(n []int) any {{ return Judge(n[0], n[1], n[2]) }} }}\n\n// Judge は与信の判定。\nfunc Judge(limit, used, amount int) string {{ panic("{MARK}") }}\n',
                'package credit\n\nfunc init() { calls["judge"] = func(n []int) any { return Judge(n[0], n[1], n[2]) } }\n\n// Judge は与信の判定。\nfunc Judge(limit, used, amount int) string {\n'
                '\tif used+amount <= limit {\n\t\treturn "ok"\n\t}\n\treturn "hold"\n}\n', ("<=", "<")),
            2: ("apps/credit/credit/rest.go", f'package credit\n\nfunc init() {{ calls["rest"] = func(n []int) any {{ return Rest(n[0], n[1]) }} }}\n\n// Rest は残りの枠。\nfunc Rest(limit, used int) int {{ panic("{MARK}") }}\n',
                'package credit\n\nfunc init() { calls["rest"] = func(n []int) any { return Rest(n[0], n[1]) } }\n\n// Rest は残りの枠。\nfunc Rest(limit, used int) int { return limit - used }\n', ("limit - used", "limit + used"))},
        "tests": {
            1: ("apps/credit/credit/judge_test.go", GO_TEST.format(rows='func Test_UT_001_Just(t *testing.T) {\n\tif got := Judge(100, 40, 60); got != "ok" {\n\t\tt.Fatalf("got %v", got)\n\t}\n}\n\n'
                                                                        'func Test_UT_002_Over(t *testing.T) {\n\tif got := Judge(100, 41, 60); got != "hold" {\n\t\tt.Fatalf("got %v", got)\n\t}\n}\n')),
            2: ("apps/credit/credit/rest_test.go", GO_TEST.format(rows='func Test_UT_003_Rest(t *testing.T) {\n\tif got := Rest(100, 41); got != 59 {\n\t\tt.Fatalf("got %v", got)\n\t}\n}\n'))},
    },
}
NAMES = {1: ("judge", "UT-001・UT-002", "枠ちょうどは通す", "judge 100 40 60", "ok"), 2: ("rest", "UT-003", "残りの枠を出す", "rest 100 41", "59")}


@pytest.fixture(scope="module")
def python() -> str:
    """配る道具の依存が入った Python。"""
    if here := os.environ.get("HARNESS_PAYLOAD_PYTHON"):
        return here
    p = subprocess.run(["uv", "run", "--project", str(PAYLOAD), "python", "-c", "import sys; print(sys.executable)"], capture_output=True, text=True, env={k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"})
    assert p.returncode == 0, p.stderr
    return p.stdout.strip().splitlines()[-1]


def version(tech: str) -> str:
    """この機械に入っている版の頭。setup は道具を入れないので、定義の版をそろえる。"""
    said = subprocess.run({"node": ["node", "--version"], "go": ["go", "env", "GOVERSION"]}[tech], capture_output=True, text=True, check=True).stdout
    return ".".join(re.findall(r"\d+", said)[:1 if tech == "node" else 2])


class Case:
    part = "credit"

    def __init__(self, at: pathlib.Path, tech: str, python: str):
        self.t, self.root, self.python = TECHS[tech], at / "case", python
        shutil.copytree(PAYLOAD, self.root, ignore=lambda d, names: [n for n in names if n in (".venv", "__pycache__", ".pytest_cache", "out", "node_modules")
                                                                      or (pathlib.Path(d).relative_to(PAYLOAD) / n).as_posix() in ("tests/tools", "src/app")])      # 道具の試験と、使わない同梱の部品
        bins = at / "bin"                                            # CI の段の uv run・python3 を、用意した Python に向ける
        bins.mkdir()
        for name, text in {"uv": '[ "$1" = run ] && shift && exec "$@"\nexit 0', "python": f'exec {python} "$@"', "python3": f'exec {python} "$@"',
                           "pytest": f'exec {python} -m pytest "$@"'}.items():
            (bins / name).write_text(f"#!/bin/sh\n{text}\n")
            (bins / name).chmod(0o755)
        keep = {k: v for k, v in os.environ.items() if not k.startswith(("GITHUB_", "GROWTHNOW_", "PYTEST_", "GIT_")) and k not in ("CI", "PYTHONPATH", "VIRTUAL_ENV")}
        self.env = {**keep, **WHO, "PATH": f"{bins}:{os.environ['PATH']}", "GOTOOLCHAIN": "local", "GOFLAGS": "-mod=mod", "CI_SKIP_E2E": "1"}
        entry = {k: f"script/gn/credit/{k}" for k in ("setup", "lint", "start", "test")}
        definition = {"schema": 1, "components": [{
            "id": "credit", "stack": ["TS-01"], "roots": ["apps/credit"], "files": self.t["files"], "entry": entry, "results": {"unit": "junit-xml"}, "red": self.t["red"],
            "alive": {"exit": 0}, "env": {"tools": [{"name": tech, "version": version(tech)}]}, "dependency_commands": ["npm install", "go get"],
            "absent": {"build": "試験と起動の入口が組み立ても兼ねる", "screens": "画面が無い"}}]}
        self.put({DEF: yaml.safe_dump(definition, allow_unicode=True, sort_keys=False), **self.t["base"], **{f"script/gn/credit/{k}": v for k, v in self.t["entry"].items()},
                  **REQUIREMENTS, "specs/unit/credit.yaml": UNIT, "docs/02-design/05-modules/modules.yaml": "items:\n  - {id: MD-01, name: credit, fn: [FN-001, FN-002], component: credit}\n",
                  **{f"specs/features/{x[0]}.feature": FEATURE.format(n=n, title=x[2], args=x[3], want=x[4]) for n, x in NAMES.items()}})
        for f in (self.root / "script/gn/credit").iterdir():
            f.chmod(0o755)
        self.ok(self.tool("stacks/stack.py", "compile"))
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(at / "origin")], check=True)
        self.git("init", "-q", "-b", "main")
        self.git("remote", "add", "origin", str(at / "origin"))
        self.commit("docs: 設計")
        self.git("tag", "-a", "spec/v1", "-m", "設計の承認\n\nfeatures: all")
        self.git("push", "-q", "origin", "main")
        self.git("switch", "-q", "-c", "build/credit")

    def put(self, files: dict) -> None:
        for rel, text in files.items():
            (self.root / rel).parent.mkdir(parents=True, exist_ok=True)
            (self.root / rel).write_text(text, encoding="utf-8")

    def sh(self, args, **env) -> subprocess.CompletedProcess:
        return subprocess.run(args, cwd=self.root, env={**self.env, **env}, capture_output=True, text=True, timeout=600)

    def tool(self, name: str, *args) -> subprocess.CompletedProcess:
        return self.sh([self.python, f"tools/{name}", *args])

    @staticmethod
    def ok(p: subprocess.CompletedProcess) -> str:
        assert p.returncode == 0, p.stdout[-4000:] + p.stderr[-4000:]
        return p.stdout

    def git(self, *args) -> str:
        return self.ok(self.sh(["git", *args]))

    def commit(self, title: str, body: str = "") -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", title + (f"\n\n{body}" if body else ""))

    def step(self, job: str, name: str) -> subprocess.CompletedProcess:
        """ci.yml の段の run を、PR の環境の変数でそのまま走らせる。"""
        steps = yaml.safe_load((self.root / ".github/workflows/ci.yml").read_text(encoding="utf-8"))["jobs"][job]["steps"]
        (found,) = [s for s in steps if s.get("name", "").startswith(name)]
        return self.sh(["bash", "--noprofile", "--norc", "-eo", "pipefail", "-c", found["run"]], GITHUB_BASE_REF="main", PART=self.part)

    def stop(self) -> str:
        p = subprocess.run([self.python, ".claude/hooks/stop_check.py"], cwd=self.root, input='{"cwd": "%s"}' % self.root, capture_output=True, text=True, timeout=600,
                           env={**self.env, "GROWTHNOW_LOOP": "1", "CLAUDE_PROJECT_DIR": str(self.root)})
        assert p.returncode == 0, p.stderr
        return p.stdout

    # 二重の輪の 1 周
    def bones(self, n: int, answer: bool = False) -> None:
        path, skeleton, real, _ = self.t["code"][n]
        mark = f"// {MARK}\n" if answer else ""
        self.put({path: real.replace("package credit\n", f"package credit\n\n{mark}", 1) if answer and path.endswith(".go") else mark + real if answer else skeleton})
        self.commit(f"feat: 骨組み {NAMES[n][0]}")

    def steps(self, n: int) -> None:
        name = NAMES[n][0]
        self.put({f"tests/steps/{name}/test_{name}.py": STEPS.format(feature=name)})
        got = self.ok(self.tool("red_check.py", f"tests/steps/{name}", "--trailer"))
        self.commit(f"test: 赤 シナリオ {NAMES[n][2]}", got.strip().splitlines()[-1])

    def tests(self, n: int) -> None:
        path, text = self.t["tests"][n]
        self.put({path: text})

    def red(self, n: int) -> None:
        self.tests(n)
        got = self.ok(self.tool("red_check.py", self.t["tests"][n][0], "--trailer"))
        self.commit(f"test: 赤 {NAMES[n][1]}", got.strip().splitlines()[-1])

    def lock(self, n: int) -> None:
        self.ok(self.tool("test_lock.py", "lock", "--feature", NAMES[n][0]))
        self.commit(f"test: 確定 {NAMES[n][0]}")

    def green(self, n: int) -> None:
        self.put({self.t["code"][n][0]: self.t["code"][n][2]})
        self.commit(f"feat: 緑 {NAMES[n][1]}")

    def whole(self, n: int) -> None:
        self.bones(n)
        self.steps(n)
        self.red(n)
        self.lock(n)
        self.green(n)

    def ci(self) -> dict[str, subprocess.CompletedProcess]:
        """案件の CI の段のうち、落ちた物。"""
        todo = [("plan", "部品の組を決める"), ("app", "作り方の定義と実物の照らし"), ("app", "部品の用意"), ("app", "案件のテスト"), ("app", "単体テストと単体テスト仕様の対応"),
                ("app", "確定したテストの一覧"), ("app", "二重の輪"), ("parts", "道具と依存・組み立て"), ("parts", "点検"), ("parts", "試験と、確定した試験との照らし"),
                ("parts", "生成物の作り直し"), ("parts", "赤の見直し")]
        ran = {f"{job} {name}": self.step(job, name) for job, name in todo}
        assert 'parts=["credit"]' in ran["plan 部品の組を決める"].stdout
        return {k: p for k, p in ran.items() if p.returncode}


@pytest.fixture(params=TECHS)
def case(request, tmp_path, python):
    if not shutil.which(request.param):
        if os.environ.get("CI"):
            pytest.fail(f"{request.param} が無い。CI では飛ばさない")
        pytest.skip(f"{request.param} が無い")
    return Case(tmp_path, request.param, python)


def show(bad: dict) -> str:
    return "\n".join(f"{k}:\n{p.stdout[-3000:]}{p.stderr[-2000:]}" for k, p in bad.items())


def test_正しい順なら_2つの機能を最後まで通し_壊せば止まる(case):
    case.whole(1)
    case.whole(2)
    bad = case.ci()
    assert bad == {}, show(bad)
    assert case.stop() == ""

    path, _, real, (was, now) = case.t["code"][1]                         # 実装を 1 文字壊す
    case.put({path: real.replace(was, now)})
    got = case.step("parts", "試験と、確定した試験との照らし")
    assert got.returncode == 1 and "R4" in got.stdout and "UT" in got.stdout
    assert "部品 credit" in case.stop()
    case.put({path: real})

    at, text = case.t["tests"][2]                                         # 確定した期待値と実装をそろえて変える（試験は通る）
    case.put({at: text.replace("59", "141"), case.t["code"][2][0]: case.t["code"][2][2].replace(*case.t["code"][2][3])})
    assert case.step("parts", "試験と、確定した試験との照らし").returncode == 0
    assert case.step("app", "確定したテストの一覧").returncode == 1 and "テストの確定" in case.stop()


def test_骨組みに答えを書くと_赤の確かめと_CI_の見直しが止める(case):
    case.bones(1, answer=True)
    case.tests(1)
    got = case.tool("red_check.py", case.t["tests"][1][0], "--trailer")
    assert got.returncode == 1 and "通る" in got.stdout
    case.commit("test: 赤 UT-001・UT-002", "Red-Check: exit=0 対象=2 未実装=2 テストの誤り=0 未確認=0 通る=0 許した=0")      # 記録を偽る
    case.lock(1)
    assert case.step("app", "二重の輪").returncode == 1 or case.step("parts", "赤の見直し").returncode == 1
    got = case.step("parts", "赤の見直し")
    assert got.returncode == 1 and "実装の前から通る" in got.stdout


def test_試験の書き間違いを_赤と認めない(case):
    case.bones(1)
    at, text = case.t["tests"][1]
    typo = {"judge(100": "jugde(100", "Judge(100": "Jugde(100"}
    for a, b in typo.items():
        text = text.replace(a, b, 1)
    case.put({at: text})
    got = case.tool("red_check.py", at, "--trailer")
    assert got.returncode in (1, 2) and "exit=0" not in got.stdout
