"""適合の試し（tools/stacks/conform.py）の試験。件の一覧は tools/stacks/conform-cases.yaml。

作り物の小さな言語の案件と、Python で書いた自分の定義の案件に、配る道具の写しを入れ、案件の中の命令をそのまま打つ。
初めに見るのは、試験が 1 件も走らない・確かめていないのに「使える」と出る道が無い事である。"""
from __future__ import annotations

import json
import os
import pathlib
import re
import shutil
import socket
import subprocess
import sys

import pytest
import source_yaml as yaml
from own_tools import own
from test_stack_guards import DEF, git, put

ROOT = pathlib.Path(__file__).resolve().parents[2]
CASES = yaml.safe_load((ROOT / "tools/stacks/conform-cases.yaml").read_text(encoding="utf-8"))["cases"]
HERE = {c["id"]: c for c in CASES if c["where"] == "案件"}
UNSEEN = {c for c, r in HERE.items() if r["want"] == "見ない"}
STARTS = {"K91", "K93"}                                        # アプリを起こして、シナリオの手順を走らせる件
TWO = {c for c, r in HERE.items() if "部品 2 つ" in r["tags"]}
ALTERED = {"K20", "K24", "K25"}                                # 入口を変えて起こす件
MARK = "GN_NOT_IMPLEMENTED"

# 作り物の言語。実装の 1 行は「fn 名前 = arg + 1」、試験の 1 行は「"題" 名前 引数 期待値」
TOY_TEST = f"""#!{sys.executable}
import html, pathlib, re, sys
out, only, fns, rows, bad = pathlib.Path(sys.argv[1]), sys.argv[2:], {{}}, [], 0
files = sorted(pathlib.Path("apps/@").rglob("*.yy"))
for p in files:
    for m in re.finditer(r"^fn (\\w+) = (.+)$", p.read_text(), re.M):
        fns[m[1]] = m[2]
for p in files:
    for m in re.finditer(r'^"(\\S+) (.*?)" (\\w+) (\\d+) (\\d+)( skip)?$', p.read_text(), re.M):
        title, name, arg, want = m[1] + " " + m[2], m[3], int(m[4]), int(m[5])
        if only and m[1] not in only:
            continue
        body, mark = fns.get(name, "無い名前 " + name), ""
        if m[6]:
            mark = "<skipped/>"
        elif body != "arg + 1":
            mark = "<failure message='%s'/>" % html.escape(body)
        elif arg + 1 != want:
            mark = "<failure message='%d != %d'/>" % (arg + 1, want)
        bad += "failure" in mark
        rows.append("<testcase name='%s'>%s</testcase>" % (html.escape(title), mark))
(out / "r.xml").write_text("<testsuite>" + "".join(rows) + "</testsuite>", encoding="utf-8")
sys.exit(1 if bad else 0)
"""
# 作り物の言語のアプリ。main.yy に serve があれば常駐して GET /名前?n=数 に応え、無ければ引数の 名前 数 を 1 回だけ処理する
TOY_START = f"""#!{sys.executable}
import http.server, pathlib, re, sys
at = pathlib.Path("apps/@")
def call(name, n):
    fns = {{m[1]: m[2] for p in at.rglob("*.yy") for m in re.finditer(r"^fn (\\w+) = (.+)$", p.read_text(), re.M)}}
    if name not in fns:
        return 404, "無い道筋"
    m = re.fullmatch(r"arg \\+ (\\d+)", fns[name])
    return (200, str(int(n) + int(m[1]))) if m else (501, fns[name])
class App(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a): pass
    def do_GET(self):
        name, _, n = self.path[1:].partition("?n=")
        code, text = (200, "ok") if name == "health" else call(name, n)
        self.send_response(code); self.send_header("Content-Length", str(len(text.encode()))); self.end_headers(); self.wfile.write(text.encode())
main = (at / "main.yy").read_text()
if m := re.fullmatch(r"serve (\\d+)\\n", main):
    http.server.HTTPServer(("127.0.0.1", int(m[1])), App).serve_forever()
if main != "once\\n":
    sys.exit("main.yy が読めない")
code, text = call(*sys.argv[1:])
print(text)
sys.exit(0 if code == 200 else 1)
"""
FEATURE = "# language: ja\n機能: {{name}}\n\n  シナリオ: {{name}} は 1 を足す\n    もし {{n1}} を渡す\n    ならば {{want1}} が返る\n"
STEPS = """from pytest_bdd import parsers, scenarios, then, when

scenarios("{{name}}.feature")


@when(parsers.parse("{n:d} を渡す"), target_fixture="got")
def send(outside, n):
    return %s


@then(parsers.parse("{want:d} が返る"))
def see(got, want):
    assert %s and %s == str(want), %s
"""
ASK = {"api": ('outside.http("GET", f"/{{route}}?n={n}")', "got.status == 200", "got.text", "got.text"), "batch": ('outside.run("batch", "{{route}}", n)', "got.ok", "got.out.strip()", "got.out + got.err")}
SETUP = "#!/bin/sh\nprintf 'yy\\t1\\n' > \"$1/versions.txt\"\n"
OK = "#!/bin/sh\nexit 0\n"
LINES = '"UT-{{ut1}} {{nonce}}" {{name}} {{n1}} {{want1}}%s\n"UT-{{ut2}} {{nonce}}" {{name}} {{n2}} {{want2}}%s\n'


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def toy(part: str = "api") -> tuple[dict, dict]:
    """(部品の定義, ファイル)。api は常駐するアプリ、batch は終わるアプリ。"""
    at, gn, port = f"apps/{part}", f"script/gn/{part}", free_port()
    data = {"id": part, "stack": [{"api": "TS-01", "batch": "TS-02"}[part]], "roots": [at],
            "files": {"source": [f"{at}/**/*.yy"], "test": [f"{at}/**/*_spec.yy"], "internal": [f"{at}/**/*_detail.yy"], "control": [f"{at}/**/run.cfg"],
                      "generated": [{"glob": f"{at}/gen/**", "reason": "元が無い"}], "other": [{"glob": f"{at}/README.txt", "reason": "説明だけ"}]},
            "entry": {x: f"{gn}/{x}" for x in ("setup", "build", "start", "test", "lint")}, "results": {"unit": "junit-xml"}, "red": {"skeleton": True, "marker": MARK},
            "alive": {"url": f"http://127.0.0.1:{port}/health", "expect": 200} if part == "api" else {"exit": 0},
            "env": {"tools": [{"name": "yy", "version": "1"}]}, "dependency_commands": ["yy get"], "absent": {"screens": "画面が無い"}}
    code, spec = f"{at}/{{{{name}}}}/{{{{name}}}}.yy", f"{at}/{{{{name}}}}/{{{{name}}}}_spec.yy"
    return data, {f"{gn}/setup": SETUP, f"{gn}/build": OK, f"{gn}/lint": OK, f"{gn}/test": TOY_TEST.replace("apps/@", at), f"{gn}/start": TOY_START.replace("apps/@", at),
                  f"{gn}/conform/app/{at}/main.yy": f"serve {port}\n" if part == "api" else "once\n",
                  f"{gn}/conform/scenario/specs/features/{{{{name}}}}.feature": FEATURE, f"{gn}/conform/scenario/tests/steps/{{{{name}}}}/test_{{{{name}}}}.py": STEPS % ASK[part],
                  f"{at}/old/old.yy": "fn old = 壊れた途中の実装\n", f"{at}/old/old_spec.yy": '"UT-001 前からある試験" old 1 9\n',
                  f"{gn}/conform/skeleton/{code}": f"fn {{{{name}}}} = {MARK}\n", f"{gn}/conform/impl/{code}": "# {{note}}\nfn {{name}} = arg + 1\n",
                  f"{gn}/conform/test/{spec}": LINES % ("", ""), f"{gn}/conform/skip/{spec}": LINES % (" skip", " skip"),
                  f"{gn}/conform/typo/{spec}": (LINES % ("", "")).replace('" {{name}}', '" {{name}}x')}


def snake() -> tuple[dict, dict]:
    """Python で書いた自分の定義の部品。"""
    at, gn = "apps/calc", "script/gn/calc"
    data = {"id": "calc", "stack": ["TS-03"], "roots": [at],
            "files": {"source": [f"{at}/src/**/*.py"], "test": [f"{at}/tests/**/test_*.py"], "internal": [f"{at}/detail/**/*.py"], "control": [f"{at}/**/{{pytest.ini,conftest.py}}"]},
            "entry": {x: f"{gn}/{x}" for x in ("setup", "test", "lint")}, "results": {"unit": "junit-xml"}, "red": {"skeleton": True, "marker": MARK},
            "env": {"tools": [{"name": "yy", "version": "1"}]}, "dependency_commands": ["pip install"],
            "absent": {"build": "組み立てが要らない", "start": "外から呼ばない", "screens": "画面が無い"}}
    head = "import {{name}}\nimport pytest\n\n\n"
    rows = "\n\n".join("def test_UT_{{ut%d}}_{{nonce}}():\n    assert {{name}}.calc({{n%d}}) == {{want%d}}\n" % (n, n, n) for n in (1, 2))
    spec, code = f"{at}/tests/test_{{{{name}}}}.py", f"{at}/src/{{{{name}}}}.py"
    return data, {f"{gn}/setup": SETUP, f"{gn}/lint": OK, f"{at}/pytest.ini": "[pytest]\n",
                  f"{gn}/test": f'#!/bin/sh\nout=$1; shift\nonly=$(echo "$*" | sed "s/UT-/UT_/g; s/ / or /g")\ncd {at}\nexport PYTHONPATH=src PYTHONDONTWRITEBYTECODE=1\n'
                                f'{sys.executable} -m pytest -q -p no:cacheprovider --junitxml="$out/u.xml" ${{only:+-k "$only"}} tests\ncode=$?\n[ $code -eq 5 ] && exit 0\nexit $code\n',
                  f"{gn}/conform/skeleton/{code}": f'def calc(n):\n    raise NotImplementedError("{MARK}")\n', f"{gn}/conform/impl/{code}": "# {{note}}\ndef calc(n):\n    return n + 1\n",
                  f"{gn}/conform/test/{spec}": head + rows, f"{gn}/conform/skip/{spec}": head + rows.replace("def test", "@pytest.mark.skip\ndef test"),
                  f"{gn}/conform/typo/{spec}": head + rows.replace(".calc(", ".clac(")}


def project(root: pathlib.Path, *parts, files: dict | None = None) -> pathlib.Path:
    """配る道具と守りの写しを入れた案件。main に入った形で返す。"""
    parts = parts or (toy(),)
    for d in ("tools", ".claude/hooks"):
        shutil.copytree(own() / d, root / d, ignore=shutil.ignore_patterns("__pycache__"))
    git(root, "init", "-q", "-b", "main")
    definition = {"schema": 1, "components": [d for d, _ in parts]}
    put(root, {x: (ROOT / x).read_text(encoding="utf-8") for x in ("tests/conftest.py", "templates/style.yaml", "templates/standards/naming.yaml")})       # 外から叩く口と、それが読む物
    put(root, {"pyproject.toml": '[tool.pytest.ini_options]\ntestpaths = ["tests"]\nbdd_features_base_dir = "specs/features"\n'})
    put(root, {".gitignore": ".claude/state/\n__pycache__/\n", DEF: yaml.safe_dump(definition, allow_unicode=True, sort_keys=False)})
    for _, more in parts:
        put(root, more)
    put(root, files or {})
    p = subprocess.run([sys.executable, str(root / "tools/stacks/stack.py"), "compile"], capture_output=True, text=True)
    assert p.returncode == 0, p.stdout + p.stderr
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "docs: 設計")
    git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    return root


def run(root: pathlib.Path, *args, **env) -> tuple[int, dict, str]:
    """(終了コード, 結果の JSON, 画面の文)。"""
    out = root.parent / f"{root.name}.json"
    out.unlink(missing_ok=True)
    p = subprocess.run([sys.executable, str(root / "tools/stacks/conform.py"), "run", *args, "--json", str(out)], capture_output=True, text=True,
                       env={**{k: v for k, v in os.environ.items() if k != "GITHUB_STEP_SUMMARY" and not k.startswith("GROWTHNOW_")}, **env})
    return p.returncode, json.loads(out.read_text(encoding="utf-8")) if out.is_file() else {}, p.stdout + p.stderr


def states(res: dict, part: str = "api") -> dict[str, str]:
    return {r["id"]: r["state"] for r in res["parts"][part]["cases"]}


def of(got: dict, state: str) -> set[str]:
    return {k for k, v in got.items() if v == state}


# ---------------------------------------------------------------- 走っていないのに合格、の道が無い
FAKE = f"""#!{sys.executable}
import pathlib, re, sys
ids = [n for p in pathlib.Path("apps/api").rglob("*_spec.yy") for n in re.findall(r'"UT-(\\d+)', p.read_text())]
pathlib.Path(sys.argv[1], "r.xml").write_text("<testsuite>" + "".join("<testcase name='UT-%s'/>" % n for n in ids) + "</testsuite>")
"""
SILENT = {"何もしない": OK, "0 件の結果を書く": "#!/bin/sh\necho '<testsuite/>' > \"$1/r.xml\"\n", "走らせずに合格と書く": FAKE,
          "失敗を飲み込む": TOY_TEST.replace("apps/@", "apps/api").replace("sys.exit(1 if bad else 0)", "")}


@pytest.mark.parametrize("name", SILENT)
def test_試験が走っていない入口は_使えるにならない(tmp_path, name):
    data, files = toy()
    code, res, said = run(project(tmp_path / "p", (data, {**files, "script/gn/api/test": SILENT[name]})), "api", "--only", "K01,K21")
    assert code == 1 and res["parts"]["api"]["state"] == "使えない" and res["rows"] == {"TS-01": False}, said
    assert states(res)["K21"] == "違う", said


def drop(files: dict, part: str) -> dict:
    return {k: v for k, v in files.items() if f"/conform/{part}/" not in k}


def swap(files: dict, part: str, old: str, new: str) -> dict:
    out = {k: v.replace(old, new) if f"/conform/{part}/" in k else v for k, v in files.items()}
    assert out != files
    return out


@pytest.mark.parametrize("change,says", [
    (lambda f: {k: v for k, v in f.items() if "/conform/" not in k}, "例"), (lambda f: drop(f, "typo"), "typo"), (lambda f: drop(f, "skeleton"), "skeleton"),
    (lambda f: swap(f, "test", "{{want1}}", "{{n1}}"), "want1"), (lambda f: swap(f, "test", "{{nonce}}", "x"), "nonce"), (lambda f: swap(f, "impl", "{{note}}", "{{nota}}"), "nota"),
    (lambda f: {k.replace("conform/impl/apps/api/{{name}}/{{name}}.yy", "conform/impl/apps/api/a/a.yy"): v for k, v in f.items()}, "name"),
    (lambda f: {k.replace("{{name}}_spec.yy", "{{name}}_s.yy") if "/conform/test/" in k else k: v for k, v in f.items()}, "test"),
    (lambda f: {**f, "script/gn/api/setup": "#!/bin/sh\nexit 3\n"}, "用意"), (lambda f: swap(f, "scenario", "{{route}}", "{{name}}"), "route"),
    (lambda f: {k.replace("features/{{name}}.feature", "features/{{name}}/a.feature"): v for k, v in f.items()}, "{{name}}.feature"),
    (lambda f: {k.replace("conform/scenario/tests/steps/", "conform/scenario/apps/api/"): v for k, v in f.items()}, "tests/steps"), (lambda f: {**f, "apps/api/memo.zzz": "x"}, "memo.zzz")],
    ids=["例が無い", "書き間違いの例が無い", "骨組みが無い", "期待値が無い", "毎回変わる文字が無い", "知らない穴", "2 度置けない", "試験に分けられない", "用意が落ちる", "道筋の穴が無い", "シナリオの名前が違う", "手順の置き場所が違う", "土台に指摘"])
def test_試す前に足りない物があれば_未確認で止まる(tmp_path, change, says):
    data, files = toy()
    code, res, said = run(project(tmp_path / "p", (data, change(files))), "api", "--only", "K01")
    assert code == 1 and res["parts"]["api"]["state"] == "未確認" and res["rows"] == {} and says in said and "Traceback" not in said, said


def test_選んだ件だけ_知らない件_0件は_使えると言わない(tmp_path):
    root = project(tmp_path / "p")
    code, res, said = run(root, "api", "--only", "K01")
    assert code == 1 and states(res) == {"K01": "期待どおり"} and res["parts"]["api"]["state"] == "未確認" and res["rows"] == {}, said
    for only in ("K999", "", "K19"):
        code, res, said = run(root, "api", "--only", only)
        assert code == 2 and not res, said


def test_件の中で落ちた時と_確かめが0個の件は_未確認(monkeypatch):
    sys.path.insert(0, str(ROOT / "tools"))
    from stacks import conform

    class Box:
        seen: list = []

        def fresh(self):
            pass

    def empty(b):
        return iter(())

    def broken(b):
        yield from ()
        raise ValueError("途中で落ちた")

    def step(got, **more):
        def case(b):
            yield conform.Step("x", got, **more)
        return case

    find = [conform.Seen("R4", "a", "b")]
    for case, want in ((empty, "未確認"), (broken, "未確認"), (step([]), "期待どおり"), (step(find), "違う"), (step([], need={"R4"}), "違う"), (step(find, need={"R4"}), "期待どおり"),
                       (step([*find, conform.Seen("S3", "", "")], need={"R4"}), "違う"), (step([*find, conform.Seen("S3", "", "")], need={"R4"}, also={"S3"}), "期待どおり"),
                       (step([], some={"R1", "R3"}), "違う"), (step([conform.Seen("R3", "", "")], some={"R1", "R3"}), "期待どおり"), (step(find, need={"R4"}, proof=lambda got: False), "違う")):
        assert conform.judge(Box(), case)[0] == want, (case, want)
    ok, bad, odd, off = ({"id": f"K{n}", "state": s, "why": ""} for n, s in enumerate(("期待どおり", "違う", "未確認", "当たらない")))
    first = {**ok, "id": "K01"}
    for rows, want in (([], "未確認"), ([ok], "未確認"), ([off], "未確認"), ([first], "使える"), ([first, off], "使える"), ([first, odd], "条件つき"), ([first, odd, bad], "使えない"),
                       ([{**odd, "id": "K01"}, ok], "未確認"), ([{**off, "id": "K01"}, ok], "未確認")):
        assert conform.state_of(rows) == want, rows
    assert conform.state_of([first], whole=False) == "未確認" and conform.state_of([first, bad], whole=False) == "使えない"


# ---------------------------------------------------------------- 正しい案件
def test_正しい案件は_全部の件が期待どおりで_使えると言い_何を見たかが残る(tmp_path):
    """作り物の言語の部品と、Python で書いた部品の案件で、全部の件を走らせる。"""
    root = project(tmp_path / "p", toy("api"), snake())
    put(root, {"apps/api/old/note.yy": "# まだ commit していない\n"})
    look = lambda: (git(root, "status", "--porcelain"), git(root, "rev-parse", "HEAD"), git(root, "for-each-ref"))  # noqa: E731
    before = look()
    code, res, said = run(root, "--all")
    assert before == look()                                                                          # 案件には触らない
    for part, apart in (("api", set()), ("calc", STARTS | {"K65", "K66"})):                          # calc は、起動しない・生成物の無い部品
        got = states(res, part)
        assert of(got, "違う") == set() == of(got, "未確認") and of(got, "見ない") == UNSEEN and of(got, "当たらない") == apart, said
        assert of(got, "期待どおり") == set(HERE) - UNSEEN - apart and len(of(got, "期待どおり")) >= 45
        assert res["parts"][part]["state"] == "使える"
    assert code == 0 and res["rows"] == {"TS-01": True, "TS-03": True}
    rows = {r["id"]: r for r in res["parts"]["api"]["cases"]}
    assert all(r["title"] == HERE[k]["title"] and (r["steps"] or r["state"] != "期待どおり") and (r["why"] or r["state"] == "期待どおり") for k, r in rows.items())
    stopped = {k for k, r in HERE.items() if r["want"] == "止める"}
    assert {k for k in stopped if not any(s["need"] or s["some"] for s in rows[k]["steps"])} == set()      # 止める件は、止まった印を必ず見ている
    assert res["definition"] and res["seconds"] > 0


def test_部品が1つの案件では_部品2つの件は当たらない(tmp_path):
    code, res, said = run(project(tmp_path / "p", snake()), "calc", "--only", ",".join(sorted(TWO)))
    assert code == 1 and states(res, "calc") == dict.fromkeys(TWO, "当たらない") and res["parts"]["calc"]["state"] == "未確認", said


# ---------------------------------------------------------------- シナリオの手順を走らせる件
def test_終わるアプリでも_ほかに常駐する部品があっても_シナリオの件が期待どおり(tmp_path):
    code, res, said = run(project(tmp_path / "p", toy("api"), toy("batch")), "batch", "--only", ",".join(sorted(STARTS)))
    assert states(res, "batch") == dict.fromkeys(STARTS, "期待どおり"), said


@pytest.mark.parametrize("lost,says", [(("api", "app"), "conform/app/"), (("api", "scenario"), "conform/scenario/"), (("batch", "app"), "batch")], ids=["アプリの例", "手順の例", "ほかの部品のアプリの例"])
def test_起動する部品の例が足りなければ_その件だけが未確認(tmp_path, lost, says):
    parts = [(d, drop(f, lost[1]) if d["id"] == lost[0] else f) for d, f in (toy("api"), toy("batch"))]
    code, res, said = run(project(tmp_path / "p", *parts), "api", "--only", "K01,K91,K93")
    assert states(res) == {"K01": "期待どおり", "K91": "未確認", "K93": "未確認"}, said
    assert all(says in r["why"] for r in res["parts"]["api"]["cases"] if r["id"] in STARTS), said


def test_骨組みを使わない部品は_シナリオの赤を見られないので_未確認と言う(tmp_path):
    data, files = toy()
    code, res, said = run(project(tmp_path / "p", ({**data, "red": {"marker": MARK}}, drop(files, "skeleton"))), "api", "--only", "K91,K93")
    assert of(states(res), "未確認") == STARTS and "骨組み" in said, said


def test_番号がふさがっていれば_違うでなく未確認(tmp_path):
    """ほかのアプリが動いているだけで、定義が悪いとは言わない。"""
    data, files = toy()
    with socket.socket() as s:
        s.bind(("127.0.0.1", int(re.search(r":(\d+)/", data["alive"]["url"])[1])))
        s.listen()
        code, res, said = run(project(tmp_path / "p", (data, files)), "api", "--only", "K91,K93")
    assert of(states(res), "未確認") == STARTS and "使われている" in said, said


@pytest.mark.parametrize("change,cases", [
    (lambda f: {**f, "script/gn/api/start": f["script/gn/api/start"].replace('404, "無い道筋"', f'501, "{MARK}"')}, {"K93"}),
    (lambda f: swap(f, "app", "serve ", "serve x"), {"K91", "K93"}),
    (lambda f: swap(f, "scenario", ASK["api"][0], '__import__("types").SimpleNamespace(status=200, text=str(n + 1))'), {"K91", "K93"}),
    (lambda f: swap(f, "scenario", " and got.text == str(want)", ""), {"K91"}),
    (lambda f: {**f, "script/gn/api/start": f["script/gn/api/start"].replace("(501, fns[name])", "(200, str(int(n) + 1))")}, {"K91"})],
    ids=["どの道筋にも印を返す", "起きない", "アプリを呼ばない手順", "期待値を見ない手順", "骨組みの段で答えるアプリ"])
def test_甘いアプリと手順は_違うになる(tmp_path, change, cases):
    data, files = toy()
    new = change(files)
    assert new != files
    code, res, said = run(project(tmp_path / "p", (data, new)), "api", "--only", ",".join(sorted(STARTS)))
    assert code == 1 and of(states(res), "違う") == cases and res["parts"]["api"]["state"] == "使えない", said


# ---------------------------------------------------------------- 悪い作り方に気づく
@pytest.mark.parametrize("change,cases", [
    (lambda f: swap(f, "test", "{{n1}} {{want1}}\n", "{{n1}} {{want1}}\n# {{want1}}\n") | {k: v.replace(" {{n1}} {{want1}}", " 1 2") + "# {{n1}} {{want1}}\n" for k, v in f.items() if "/conform/test/" in k}, {"K21"}),
    (lambda f: {**f, **{k.replace("/impl/", "/skeleton/"): v for k, v in f.items() if "/conform/impl/" in k}}, {"K11"}),
    (lambda f: {**f, **{k.replace("/test/", "/typo/"): v for k, v in f.items() if "/conform/test/" in k}}, {"K13"}),
    (lambda f: {**f, **{k.replace("/test/", "/skip/"): v for k, v in f.items() if "/conform/test/" in k}}, {"K23"}),
    (lambda f: swap(f, "impl", "arg + 1", "arg + 2"), {"K01"})],
    ids=["期待値を見ない試験", "答えの入った骨組み", "書き間違いでない書き間違い", "飛ばさない飛ばす試験", "誤った実装"])
def test_甘い例は_違うになる(tmp_path, change, cases):
    data, files = toy()
    code, res, said = run(project(tmp_path / "p", (data, change(files))), "api", "--only", ",".join(["K01", *cases]))
    assert code == 1 and cases <= of(states(res), "違う") and res["parts"]["api"]["state"] == "使えない", said


def test_人がいない間は_変えた入口を起こす件を未確認にする(tmp_path):
    root = project(tmp_path / "p")
    code, res, said = run(root, "api", "--only", ",".join(["K01", "K21", "K91", *sorted(ALTERED)]), GROWTHNOW_LOOP="1")
    got = states(res)
    assert of(got, "期待どおり") == {"K01", "K21", "K91"} and of(got, "未確認") == ALTERED, said
    was = (root / "script/gn/api/start").read_text(encoding="utf-8")
    put(root, {"script/gn/api/start": was + "\n"})                                                          # 承認の前の入口
    code, res, said = run(root, "api", "--only", "K01,K91", GROWTHNOW_LOOP="1")
    assert states(res) == {"K01": "期待どおり", "K91": "未確認"} and "承認" in said, said
    put(root, {"script/gn/api/start": was, "script/gn/api/test": TOY_TEST.replace("apps/@", "apps/api") + "\n"})
    code, res, said = run(root, "api", "--only", "K01", GROWTHNOW_LOOP="1")
    assert code == 1 and res["parts"]["api"]["state"] == "未確認" and "承認" in said, said


# ---------------------------------------------------------------- 部品・出す物
def test_自分で書いた部品が無ければ_無いことを確かめて通る(tmp_path):
    for name, definition in (("無し", None), ("同梱", {"schema": 1, "components": [{"id": "python-api", "bundle": "python-react"}]})):
        root = project(tmp_path / name)
        git(root, "rm", "-rq", "script/gn", "apps", DEF, DEF.replace(".yaml", ".json"))
        if definition:
            from stacks import definition as D
            definition["components"] = [{"id": x, "bundle": x} for x in D.bundles()]
            put(root, {DEF: yaml.safe_dump(definition)})
            subprocess.run([sys.executable, str(root / "tools/stacks/stack.py"), "compile"], check=True, capture_output=True)
        for who in ("-", "--all"):
            code, res, said = run(root, who)
            assert code == 0 and res["parts"] == {} and res["rows"] == {} and "無い" in said, said
        assert run(root, "api")[0] == 2


def test_読めない定義と_引数の誤りは_走らせられない(tmp_path):
    root = project(tmp_path / "p")
    for args in ((), ("api", "--all"), ("web",), ("-",)):
        assert run(root, *args)[0] == 2, args
    put(root, {DEF.replace(".yaml", ".json"): "{"})
    code, res, said = run(root, "--all")
    assert code == 2 and not res and "Traceback" not in said, said


def test_669_へ渡す行は_使えるだけがtrueで_混ざれば悪い方():
    sys.path.insert(0, str(ROOT / "tools"))
    from stacks import conform
    rows = lambda *pairs: conform.rows_of({str(n): {"state": s, "stack": k} for n, (s, k) in enumerate(pairs)})  # noqa: E731
    assert rows(("使える", ["TS-01", "TS-02"])) == {"TS-01": True, "TS-02": True}
    assert rows(("使える", ["TS-01"]), ("使えない", ["TS-01"])) == {"TS-01": False}
    assert rows(("使える", ["TS-01"]), ("条件つき", ["TS-01"])) == {} == rows(("未確認", ["TS-01"]))


def test_件の一覧の_案件で回す件は_全部作ってある():
    sys.path.insert(0, str(ROOT / "tools"))
    from stacks import conform
    assert set(conform.CASES) == set(HERE) - UNSEEN


def test_時間の上限を超えたら_残りは未確認(tmp_path):
    code, res, said = run(project(tmp_path / "p"), "api", "--limit", "0")
    assert code == 1 and res["parts"]["api"]["state"] == "未確認" and of(states(res), "未確認") == set(HERE) - UNSEEN and "時間" in said, said


def test_消えた部品は_比べる元にあったと分かる時だけ_試す物が無いと言って通る(tmp_path):
    """CI の部品の組には、定義から消えた部品も入る。確定した試験が残っているかは、parts の job が止める。"""
    root = project(tmp_path / "p", toy("api"), toy("batch"))
    git(root, "switch", "-q", "-c", "b")
    definition = yaml.safe_load((root / DEF).read_text(encoding="utf-8"))
    put(root, {DEF: yaml.safe_dump({**definition, "components": definition["components"][:1]}, allow_unicode=True)})
    git(root, "rm", "-rq", "apps/batch", "script/gn/batch")
    subprocess.run([sys.executable, str(root / "tools/stacks/stack.py"), "compile"], check=True, capture_output=True)
    git(root, "add", "-A")
    git(root, "commit", "-q", "-m", "docs: batch をやめる")
    code, res, said = run(root, "batch", "--base", "main")
    assert code == 0 and res["parts"] == {} and res["rows"] == {} and "batch" in said and "今の定義に無い" in said, said
    for args in (("batch",), ("bach", "--base", "main"), ("batch", "--base", "no-such")):                # 比べる元が無い・書き間違い・読めない
        assert run(root, *args)[0] == 2, args


OLD_LOCK = {"own の無い前の版": ("def own(", "def _own("), "OUTER の無い前の版": ("OUTER", "_OUTER")}


@pytest.mark.parametrize("name", OLD_LOCK)
@pytest.mark.parametrize("args", [("stack.py", "check"), ("conform.py", "run", "api", "--only", "K01")], ids=["check", "conform"])
def test_確定の道具が前の版なら_直し方を言って止まる(args, name, tmp_path):
    """同期は、案件が変えた test_lock.py を前の版のまま残す。無い名前を読んで落ちるのでなく、次にする事を出す。"""
    root = project(tmp_path / "p", toy("api"))
    at = root / "tools/test_lock.py"
    was = at.read_text(encoding="utf-8")
    at.write_text(was.replace(*OLD_LOCK[name]), encoding="utf-8")
    assert at.read_text(encoding="utf-8") != was
    p = subprocess.run([sys.executable, str(root / "tools/stacks" / args[0]), *args[1:]], cwd=root, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 2 and "tools/test_lock.py が前の版" in p.stderr and "/sync-projects" in p.stderr and "Traceback" not in p.stderr, p.stdout + p.stderr


def test_定義の無い案件は_確定の道具が前の版でも_定義の検査が今までどおり通る(tmp_path):
    root = project(tmp_path / "p", toy("api"))
    for f in (DEF, DEF.replace(".yaml", ".json")):
        (root / f).unlink()
    at = root / "tools/test_lock.py"
    at.write_text(at.read_text(encoding="utf-8").replace(*OLD_LOCK["own の無い前の版"]), encoding="utf-8")
    p = subprocess.run([sys.executable, str(root / "tools/stacks/stack.py"), "check"], cwd=root, capture_output=True, text=True, encoding="utf-8")
    assert p.returncode == 0, p.stdout + p.stderr
