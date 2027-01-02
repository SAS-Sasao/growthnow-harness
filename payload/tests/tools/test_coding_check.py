"""コーディング規約の検査の試験（変えたファイルだけを止める・層の向き・整形の当てる先・道具が無いとき）。仕様は specs/coding_std.yaml。"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

import pytest
import source_yaml as yaml
import test_lock
from stacks import definition as D

from test_coding_std import EDITS, OUT, ROOT, SPEC, project, put, rows, run

MODULES = "docs/02-design/05-modules/modules.yaml"


def git(root, *args):
    p = subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout.strip()


def commit(root, message="c"):
    git(root, "add", "-A")
    git(root, "commit", "-qm", message, "--allow-empty")
    return git(root, "rev-parse", "HEAD")


def result(root, *args, env=None):
    p = subprocess.run([sys.executable, str(ROOT / "tools/coding_std.py"), "--root", str(root), "check", "--json", *args],
                       capture_output=True, text=True, encoding="utf-8", env=env)
    assert p.stdout, p.stderr
    return p.returncode, json.loads(p.stdout)


def built(tmp_path, files=None, **more):
    root = project(tmp_path, **more)
    put(root, files or {})
    assert run(root, "build").returncode == 0
    return root, commit(root)


@pytest.mark.parametrize("item", rows("changes"))
def test_変えたファイルだけを止める(item, tmp_path):
    root, base = built(tmp_path, item.get("before"), stack=item.get("stack", "sample"))
    put(root, item["after"])
    for again in (False, True):      # commit の前（手元）と後（CI）で、同じ結果になる
        code, got = result(root, "--base", base)
        assert sorted({(f["rule"], f["path"]) for f in got["stop"]}) == sorted(map(tuple, item.get("stop", []))), got
        assert code == item["code"], got
        assert set(item.get("seen", [])) <= set(got["count"])
        assert item.get("told", "") in " ".join(f["message"] for f in got["stop"]), got
        assert got["waived"] == item.get("waived", got["waived"]) and item.get("say", "") in " ".join(got["notes"])
        commit(root)
    assert again


@pytest.mark.parametrize("form,item", [pytest.param(k, i, id=f"{i['id']}-{i['title']}") for k in ("layers", "four") for i in SPEC[k]["cases"]])
def test_層の向き(form, item, tmp_path):
    data = yaml.safe_load(SPEC[form]["modules"])
    data["items"] = item.get("more", []) + data["items"]
    for m in data["items"]:
        m["depends_on"] = item.get("modules", {}).get(m["id"], m["depends_on"])
    files = {MODULES: yaml.safe_dump(data, allow_unicode=True), **SPEC[form]["files"], **item.get("before", {})}
    root, base = built(tmp_path, files)
    put(root, item.get("put", {}))
    code, got = result(root, "--base", base)
    assert sorted({(f["rule"], f["path"]) for f in got["stop"]}) == sorted(map(tuple, item["stop"])), got
    assert code == (1 if item["stop"] else 0)
    assert set(item.get("seen", [])) <= set(got["count"])
    assert item.get("say", "") in " ".join(got["notes"])


def test_CD_UT_120_置き場所の無い設計と_層の無いプログラムを_見たと言わない(tmp_path):
    root, base = built(tmp_path, {"src/app/main.py": "X = 1\n"})
    code, got = result(root, "--base", base)
    assert code == 0 and any("CS-101" in n and "見ていない" in n for n in got["notes"])


@pytest.mark.parametrize("touched,code", [(True, 2), (False, 0)])
def test_CD_UT_121_道具が無いときは_見ていないと出す(touched, code, tmp_path):
    """止める対象のファイルがあれば不合格。無ければ（同期だけの変更など）知らせるだけ。"""
    root, base = built(tmp_path, {"src/app/old.py": "def f(x):\n    return x\n"})
    put(root, {"src/app/new.py": "X = 1\n"} if touched else {"docs/memo.md": "x\n"})
    empty = tmp_path / "bin"
    empty.mkdir()
    (empty / "git").symlink_to(subprocess.run(["which", "git"], capture_output=True, text=True).stdout.strip())
    got_code, got = result(root, "--base", base, env={**os.environ, "PATH": str(empty)})
    assert got_code == code and any("Ruff" in x for x in got["unseen"])


def test_CD_UT_137_層の順は_1_つに決まるときだけ返す():
    """3 つと 4 つの層で、依存の有り無しを総当たりし、依存に合う並びを全部並べた答えと比べる。"""
    import itertools
    import coding_check
    for n in (3, 4):
        names = [f"L{i}" for i in range(n)]
        pairs = list(itertools.permutations(range(n), 2))
        orders = list(itertools.permutations(range(n)))
        for bits in range(2 ** len(pairs)):
            edges = [p for k, p in enumerate(pairs) if bits >> k & 1]
            fit = [o for o in orders if all(o.index(a) < o.index(b) for a, b in edges)]
            mods = [{"id": f"MD-0{i}", "name": f"m{i}", "layer": names[i], "depends_on": [f"MD-0{b}" for a, b in edges if a == i]} for i in range(n)]
            assert coding_check.layer_order(mods)[0] == ([names[i] for i in fit[0]] if len(fit) == 1 else None), edges


def test_CD_UT_217_2_つの層の上下は_設計に合う並びの全部で同じときだけ決める():
    """3 つと 4 つの層で、依存の有り無しを総当たりする。並びのある設計では、どの並びでも外側に来る層だけが「外側」。輪のある設計では、互いに外側になる。"""
    import itertools
    import coding_check
    for n in (3, 4):
        pairs = list(itertools.permutations(range(n), 2))
        orders = list(itertools.permutations(range(n)))
        for bits in range(2 ** len(pairs)):
            edges = [p for k, p in enumerate(pairs) if bits >> k & 1]
            up = coding_check.above([{"id": f"MD-0{i}", "name": f"m{i}", "layer": f"L{i}", "depends_on": [f"MD-0{b}" for a, b in edges if a == i]} for i in range(n)])
            fit = [o for o in orders if all(o.index(a) < o.index(b) for a, b in edges)]
            ring = any(f"L{a}" in up[f"L{b}"] and f"L{b}" in up[f"L{a}"] for a, b in pairs)
            assert ring == (not fit), edges
            if fit:
                assert all((f"L{a}" in up[f"L{b}"]) == all(o.index(a) < o.index(b) for o in fit) for a, b in pairs), edges


BROKEN = {"ruff==": '[{"filename": "a', "import-linter==": "Contracts: 1 ke", "@biomejs/biome@": '{"summary":{"changed":0'}      # 途中で切れた出力
NAMES = {"ruff==": "Ruff", "import-linter==": "import-linter", "@biomejs/biome@": "Biome"}


def fake(tmp_path, tool, code, out):
    """tool だけが code と out を返す偽の道具を、PATH の先頭に置いた環境。ほかの道具は本物を動かす。"""
    import shutil
    top = tmp_path / "fake"
    top.mkdir()
    (top / "out").write_text(out, encoding="utf-8")
    for name in ("uvx", "npx"):
        f = top / name
        f.write_text(f'#!/bin/sh\ncase "$*" in *"{tool}"*) cat "{top}/out"; exit {code};; esac\nexec "{shutil.which(name)}" "$@"\n', encoding="utf-8")
        f.chmod(0o755)
    return {**os.environ, "PATH": f"{top}{os.pathsep}{os.environ['PATH']}"}


@pytest.mark.parametrize("how", ["1 で空", "2 で空", "0 で空", "途中で切れる"])
@pytest.mark.parametrize("tool", sorted(BROKEN))
def test_CD_UT_138_道具の答えが読めないときは_0件と読まない(tool, how, tmp_path):
    data = yaml.safe_load(SPEC["layers"]["modules"])
    root, base = built(tmp_path, {MODULES: yaml.safe_dump(data, allow_unicode=True), **SPEC["layers"]["files"]})
    ugly = {"src/app/domain/order/rule.py": "X = ( 1 )\n", "src/web/shared/a.ts": "export const a=( 1 )\n"}
    put(root, ugly)
    env = fake(tmp_path, tool, *{"1 で空": (1, ""), "2 で空": (2, ""), "0 で空": (0, ""), "途中で切れる": (1, BROKEN[tool])}[how])
    code, got = result(root, "--base", base, env=env)
    assert any(NAMES[tool] in x for x in got["unseen"]), got
    assert code == (2 if not got["stop"] else 1)
    if tool != "import-linter==":
        p = subprocess.run([sys.executable, str(ROOT / "tools/coding_std.py"), "--root", str(root), "format"], capture_output=True, text=True, env=env)
        mine = "src/web/shared/a.ts" if "biome" in tool else "src/app/domain/order/rule.py"
        assert p.returncode == 2 and NAMES[tool] in p.stderr and (root / mine).read_text(encoding="utf-8") == ugly[mine]


@pytest.mark.parametrize("code,out", [(1, ""), (2, ""), (0, ""), (1, "[]")])
def test_CD_UT_139_試験のファイルだけを変えたときも_道具の答えを疑う(code, out, tmp_path):
    root, base = built(tmp_path)
    put(root, {"tests/unit/test_a.py": "import datetime as dt\n\n\ndef test_UT_1_今日():\n    assert dt.date.today()\n"})
    got_code, got = result(root, "--base", base, env=fake(tmp_path, "ruff==", code, out))
    assert got_code == 2 and any("Ruff" in x for x in got["unseen"])


def test_CD_UT_147_比べる元の木が読めなければ_変えた物が無いと読まない(tmp_path):
    root, base = built(tmp_path)
    put(root, {"src/app/new.py": "def f(x):\n    return x\n"})
    commit(root)
    tree = git(root, "rev-parse", f"{base}^{{tree}}")
    f = root / ".git/objects" / tree[:2] / tree[2:]
    f.rename(f.with_suffix(".away"))
    p = run(root, "check", "--base", base)
    assert p.returncode == 2 and base in p.stderr


def test_CD_UT_148_作った物を全部消す変更は_作っていない案件と読まない(tmp_path):
    import shutil
    from test_coding_std import BOOK
    root, base = built(tmp_path)
    shutil.rmtree(root / OUT)
    (root / BOOK).unlink()
    put(root, {"src/app/new.py": "def f(x):\n    return x\n"})
    for _ in range(2):
        code, got = result(root, "--base", base)
        assert code == 1 and got["made"] == "ずれ" and any("消" in x for x in got["drift"])
        commit(root)


def test_CD_UT_149_道具の知らない新しい版の_Python_でも検査する(tmp_path):
    root, base = built(tmp_path, {"pyproject.toml": "[project]\nname = \"a\"\nrequires-python = \">=3.99\"\n"})
    put(root, {"src/app/new.py": "def f(x):\n    return x\n"})
    code, got = result(root, "--base", base)
    assert code == 1 and {f["rule"] for f in got["stop"]} == {"CS-401"} and got["unseen"] == []


def test_CD_UT_122_比べる元が読めなければ止まる(tmp_path):
    root, _ = built(tmp_path)
    p = run(root, "check", "--base", "no-such-ref")
    assert p.returncode == 2 and "no-such-ref" in p.stderr


def test_CD_UT_123_比べる元が無ければ_件数だけ(tmp_path):
    root, _ = built(tmp_path, {"src/app/old.py": "def f(x):\n    return x\n"})
    code, got = result(root)
    assert code == 0 and got["stop"] == [] and got["count"]["CS-401"] == 2


def test_CD_UT_124_作っていない案件は_検査をしない(tmp_path):
    root = project(tmp_path)
    base = commit(root)
    put(root, {"src/app/new.py": "def f(x):\n    return x\n"})
    p = run(root, "check", "--base", base)
    assert p.returncode == 0 and "まだ作っていない" in p.stdout


# ---------------------------------------------------------------- 整形
UGLY = "def f( x ):\n    return( x )\n"
WEB = "export const a=( 1 )\n"
PLACES = {      # ファイル → 整えてよいか
    "src/app/a.py": True, "src/web/shared/a.ts": True,
    "tests/unit/test_a.py": False, "tests/unit/internal/test_b.py": False, "tests/conftest.py": False, "tests/steps/steps.py": False,
    "src/web/shared/a.test.ts": False, "tools/a.py": False, "db/a.py": False, "poc/a.py": False, "docs/a.py": False,
}


def body(rel):
    return UGLY if rel.endswith(".py") else WEB


def test_CD_UT_130_整形は実装だけに当てる(tmp_path):
    root, _ = built(tmp_path, {f: body(f) for f in PLACES})
    assert run(root, "format").returncode == 0
    assert {f: (root / f).read_text(encoding="utf-8") != body(f) for f in PLACES} == PLACES


def test_CD_UT_131_確定の一覧にある物は_実装の場所にあっても整えない(tmp_path):
    """整形で指紋が変わると、確定がやり直しになる。"""
    import test_lock
    held = ["src/app/held.py", "tests/unit/test_a.py"]
    root, _ = built(tmp_path, {f: UGLY for f in [*held, "src/app/free.py"]})
    lock = root / test_lock.LOCKS / "a.json"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"files": {f: test_lock.digest(root / f) for f in held}}), encoding="utf-8")
    before = {f: test_lock.digest(root / f) for f in held}
    for args in (["format"], ["format", *held, "src/app/free.py"]):      # 名指ししても触らない
        assert run(root, *args).returncode == 0
        assert {f: test_lock.digest(root / f) for f in held} == before
    assert (root / "src/app/free.py").read_text(encoding="utf-8") != UGLY
    assert test_lock.problems(root) == []
    lock.write_text("{", encoding="utf-8")      # 読めない一覧があれば、何も整えずに止まる
    put(root, {"src/app/free.py": UGLY})
    p = run(root, "format")
    assert p.returncode == 2 and (root / "src/app/free.py").read_text(encoding="utf-8") == UGLY


def test_CD_UT_132_確定した試験の違反は_件数だけ(tmp_path):
    import test_lock
    root, base = built(tmp_path)
    put(root, {"tests/unit/test_a.py": "import datetime as dt\n\n\ndef test_UT_1_今日():\n    assert dt.date.today()\n"})
    code, got = result(root, "--base", base)
    assert code == 1 and {f["rule"] for f in got["stop"]} == {"CS-702"}      # 確定の前なら止める
    lock = root / test_lock.LOCKS / "a.json"
    lock.parent.mkdir(parents=True, exist_ok=True)
    lock.write_text(json.dumps({"files": {"tests/unit/test_a.py": test_lock.digest(root / "tests/unit/test_a.py")}}), encoding="utf-8")
    code, got = result(root, "--base", base)
    assert code == 0 and got["stop"] == [] and got["count"]["CS-702"] == 1
    assert [(f["rule"], f["path"]) for f in got["held"]] == [("CS-702", "tests/unit/test_a.py")]      # この変更で足した分は、件数と分けて見せる
    assert result(root, "--base", commit(root))[1]["held"] == []


def test_CD_UT_133_案件の設定があっても_この規約の設定で見て整える(tmp_path):
    long = "VALUE = [" + ", ".join(["1000"] * 17) + "]\n"      # 110 字。案件の設定（60 字）なら折れる
    assert 100 < len(long) < 120
    own = {"pyproject.toml": "[tool.ruff]\nline-length = 60\n", "ruff.toml": "line-length = 60\n", "biome.json": '{"formatter": {"lineWidth": 60}, "linter": {"enabled": false}}\n',
           "src/web/biome.json": '{"root": false, "linter": {"enabled": false}}\n'}
    root, base = built(tmp_path, own)
    put(root, {"src/app/a.py": long, "src/web/shared/a.ts": "export const read = (no: any) => no;\n"})
    code, got = result(root, "--base", base)
    assert {(f["rule"], f["path"]) for f in got["stop"]} == {("CS-501", "src/web/shared/a.ts")}
    assert run(root, "format").returncode == 0 and (root / "src/app/a.py").read_text(encoding="utf-8") == long


def test_CD_UT_134_画面の場所は_作り方の定義から読む(tmp_path):
    definition = ("schema: 1\ncomponents:\n  - id: front\n    roots: [front]\n    files: {source: [\"front/**/*.{ts,tsx}\"], test: [\"front/**/*.test.ts\"]}\n"
                  "    screens: {shared: front/common, internal: front/staff, external: front/shop}\n")
    SPEC["stacks"]["front"] = {"docs/02-design/00-architecture/build-definition.yaml": definition}
    root, base = built(tmp_path, stack="front")
    put(root, {"front/shop/a.ts": 'import { a } from "../staff/a";\n\nexport const b = () => fetch(a);\n', "front/common/c.ts": "export const d = () => fetch(1);\n"})
    _, got = result(root, "--base", base)
    assert {(f["rule"], f["path"]) for f in got["stop"]} == {("CS-103", "front/shop/a.ts"), ("CS-503", "front/shop/a.ts")}


def test_CD_UT_135_案件のCIに入っている():
    flow = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8"))
    steps = [s.get("run", "") for s in flow["jobs"]["app"]["steps"]]
    line = next(s for s in steps if "tools/coding_std.py check" in s)
    assert "--base FETCH_HEAD" in line and "|| true" not in line


def test_CD_UT_136_担当の案内から_短い決まりに届く():
    for f in (".claude/rules/coding.md", ".claude/agents/implementer.md"):
        assert f"{OUT}/rules.md" in (ROOT / f).read_text(encoding="utf-8"), f
    assert "coding_std.py check" in (ROOT / ".claude/agents/implementer.md").read_text(encoding="utf-8")
    assert EDITS in (ROOT / ".claude/rules/coding.md").read_text(encoding="utf-8")
    assert re.search(r"coding_std\.py check", (ROOT / ".claude/agents/test-writer.md").read_text(encoding="utf-8"))


def test_CD_UT_180_大きいファイルが_1_本あっても_ほかを見る(tmp_path):
    """道具は 1MB を超えるファイルを初めから飛ばす。データを並べた大きいファイルがあっても、そのファイルもほかのファイルも見る。"""
    root, base = built(tmp_path)
    put(root, {"src/web/shared/big.ts": "export const rows = [\n" + "".join(f'  {{ a: {i}, b: "x" }},\n' for i in range(60000)) + "] as any;\n",
               "src/web/shared/a.ts": "export const read = (no: any) => no;\n"})
    assert (root / "src/web/shared/big.ts").stat().st_size > 1024 * 1024
    code, got = result(root, "--base", base)
    assert got["unseen"] == [] and code == 1
    assert {(f["rule"], f["path"]) for f in got["stop"]} == {("CS-501", "src/web/shared/a.ts"), ("CS-501", "src/web/shared/big.ts")}


# ---------------------------------------------------------------- 1 本の事情で、ほかを見なくならない
SJIS = "# -*- coding: cp932 -*-\nNAME = \"受注\"\n".encode("cp932")      # Python としては正しく動く
ODD = {"文字コード": ("src/app/domain/order/old.py", SJIS), "文法": ("src/app/domain/order/old.py", b"def f(:\n"),
       "画面の文字コード": ("src/web/shared/old.ts", "export const a = \"受注\";\n".encode("cp932")), "画面の文法": ("src/web/shared/old.ts", b"export const = ;\n")}


@pytest.mark.parametrize("how", ODD)
def test_CD_UT_182_読めない_1_本が前からあっても_ほかを変えた_PR_は止まらない(how, tmp_path):
    rel, data = ODD[how]
    root = project(tmp_path)
    put(root, {MODULES: SPEC["layers"]["modules"], **SPEC["layers"]["files"], "src/app/x.py": "X = 1\n", "src/web/shared/x.ts": "export const x = 1;\n"})
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_bytes(data)
    assert run(root, "build").returncode == 0
    base = commit(root)
    put(root, {"src/app/x.py": "X = 2\n", "src/web/shared/x.ts": "export const x = 2;\n"})
    code, got = result(root, "--base", base)
    assert (code, got["stop"], got["unseen"], got["count"]) == (0, [], [], {"読めない": 1}), got
    put(root, {"src/app/x.py": "def f(x) -> int:\n    return x\n", "src/web/shared/x.ts": "export const x = ( 2 );\n",
               "src/app/domain/order/rule.py": "from app.application import price_app as price_app\n"})      # ほかのファイルの違反は、止まったまま
    code, got = result(root, "--base", base)
    assert code == 1 and got["unseen"] == []
    assert {(f["rule"], f["path"]) for f in got["stop"]} == {("CS-401", "src/app/x.py"), ("CS-301", "src/web/shared/x.ts"), ("CS-101", "src/app/domain/order/rule.py")}, got
    p = run(root, "format")
    assert p.returncode == 0 and rel in p.stdout and (root / rel).read_bytes() == data, p.stdout + p.stderr
    assert (root / "src/web/shared/x.ts").read_text(encoding="utf-8") == "export const x = 2;\n"
    (root / rel).write_bytes(data + b"\n")
    code, got = result(root, "--base", base)
    assert code == 1 and ("読めない", rel) in {(f["rule"], f["path"]) for f in got["stop"]}, got


STRANGE = {      # 中身か名前が変わっているが、あってよいファイル
    "src/app/empty.py": b"", "src/app/my-script.py": b"X = 1\n", "src/app/v1.2.py": b"X = 1\n", "src/app/受注 1.py": b"X = 1\n", "src/app/bom.py": b"\xef\xbb\xbfX = 1\n",
    "src/app/crlf.py": b"X = 1\r\nY = 2\r\n", "src/app/class.py": b"X = 1\n", "src/app/twin.py": b"X = 1\n", "src/app/twin/__init__.py": b"", "src/app/deep.py": b"X = " + b"(" * 150 + b"1" + b")" * 150 + b"\n",
    "src/web/shared/empty.ts": b"", "src/web/shared/[id].tsx": b"export const a = 1;\n", "src/web/shared/bom.ts": b"\xef\xbb\xbfexport const a = 1;\n", "src/web/shared/受注 1.ts": b"export const a = 1;\n",
    "src/web/shared/crlf.ts": b"export const a = 1;\r\n"}
BROKEN_ONES = {"src/app/nul.py": b"X = 1\x00\n", "src/app/utf16.py": "X = 1\n".encode("utf-16"), "src/app/tab.py": b"if True:\n\tX = 1\n        Y = 2\n", "src/app/open.py": b"X = (\n", "src/web/shared/utf16.ts": "export const a = 1;\n".encode("utf-16"),
               "src/web/shared/open.ts": b"export const a = {\n", "src/web/shared/nul.ts": b"export const a = \x00;\n"}


@pytest.mark.parametrize("files", [STRANGE, BROKEN_ONES], ids=["変わった名前と中身", "壊れた中身"])
def test_CD_UT_183_変わったファイルが前からあっても_ほかを全部見る(files, tmp_path):
    root = project(tmp_path)
    put(root, {MODULES: SPEC["layers"]["modules"], **SPEC["layers"]["files"]})
    for rel, data in files.items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_bytes(data)
    assert run(root, "build").returncode == 0
    base = commit(root)
    put(root, {"src/app/domain/order/rule.py": "from app.application import price_app as price_app\n\n\ndef f(x) -> int:\n    return( x )\n", "src/web/shared/x.ts": "export const x = ( 2 as any );\n"})
    code, got = result(root, "--base", base)
    assert code == 1 and got["unseen"] == [], got["unseen"]
    assert {(f["rule"], f["path"]) for f in got["stop"]} == {("CS-101", "src/app/domain/order/rule.py"), ("CS-401", "src/app/domain/order/rule.py"), ("CS-301", "src/app/domain/order/rule.py"),
                                                            ("CS-501", "src/web/shared/x.ts"), ("CS-301", "src/web/shared/x.ts")}


def test_CD_UT_184_道具が飛ばしたと言うファイルを_違反が無いと読まない(tmp_path):
    """道具の終わりの値が 0 でも、飛ばしたと書いてあれば、そのファイルは「読めない」。"""
    import coding_check
    import coding_std
    root, _ = built(tmp_path, {"tests/unit/test_x.py": "X = 1\n"})
    (root / "tests/unit/test_old.py").write_bytes(SJIS)      # 試験は整形をしないので、検査の側だけで見つける
    got = coding_check.scan(coding_std.load(root), root)
    assert {(f.rule, f.path) for f in got.findings} == {("読めない", "tests/unit/test_old.py")} and not got.unseen


def test_CD_UT_212_型の違反には_直し方を_1_行添える(tmp_path):
    root, base = built(tmp_path)
    put(root, {"src/app/a.py": "class A:\n    def __init__(self, x: int):\n        self.x = x\n"})
    p = run(root, "check", "--base", base)
    assert p.returncode == 1 and "「-> None」" in p.stdout
    put(root, {"src/app/a.py": "def f() -> None:\n    import os\n"})
    p = run(root, "check", "--base", base)
    assert p.returncode == 1 and "「-> None」" not in p.stdout


def test_CD_UT_213_違反が多くても_数える手間が件数の_2_乗にならない(tmp_path, monkeypatch):
    import coding_check
    import coding_std
    root, base = built(tmp_path)
    put(root, {"src/app/a.py": "X = 1\n"})
    n, calls = 2000, [0]
    plain = coding_check.Finding.__hash__

    def counted(self):
        calls[0] += 1
        return plain(self)

    many = [coding_check.Finding("CS-401", "ANN001", "src/app/a.py", i, "x") for i in range(n)]
    monkeypatch.setattr(coding_check, "scan", lambda *a: coding_check.Scan(findings=many))
    monkeypatch.setattr(coding_check.Finding, "__hash__", counted)
    got = coding_check.judge(coding_std.load(root), root, base)
    assert len(got.stop) == n and got.count == {} and calls[0] <= 10 * n


# ---------------------------------------------------------------- 汎用版が置き方を決める試験の場所も、案件の試験として見る（710）
UGLY_TEST = "import datetime as dt\n\n\ndef test_UT_1_今日():\n    assert dt.date.today()\n"      # CS-702


@pytest.mark.parametrize("place", D.HELD_PLACES)
def test_CD_UT_230_試験の場所は_どの部品の物でなくても見る(place, tmp_path):
    """画面を通す結合（tests/e2e）・外部結合（tests/external）などは、部品の根に入らない。見ないと、黙って対象から落ちる。"""
    old, new = f"{place}/shared/test_old.py", f"{place}/shared/test_new.py"
    root, base = built(tmp_path, {old: UGLY_TEST})
    put(root, {new: UGLY_TEST})
    code, got = result(root, "--base", base)
    assert [(f["rule"], f["path"]) for f in got["stop"]] == [("CS-702", new)] and code == 1, got
    assert got["count"]["CS-702"] == 1      # 前からある試験は、件数だけ
    before = test_lock.digest(root / old)
    assert run(root, "format").returncode == 0 and test_lock.digest(root / old) == before      # 整形は試験に当てない


def test_CD_UT_230_汎用版の道具とその試験は_見ない(tmp_path):
    root, base = built(tmp_path)
    put(root, {p: UGLY_TEST for p in ("tests/tools/test_x.py", "tools/x.py", ".claude/hooks/x.py")})
    code, got = result(root, "--base", base)
    assert code == 0 and got["stop"] == [] and "CS-702" not in got["count"], got


@pytest.mark.parametrize("place", D.HELD_PLACES)
def test_CD_UT_230_試験の名前を変えただけでは_前からの違反で止めない(place, tmp_path):
    root, base = built(tmp_path, {f"{place}/shared/test_old.py": UGLY_TEST})
    subprocess.run(["git", "-C", str(root), "mv", f"{place}/shared/test_old.py", f"{place}/shared/test_renamed.py"], check=True)
    code, got = result(root, "--base", base)
    assert code == 0 and got["stop"] == [] and got["count"]["CS-702"] == 1, got
