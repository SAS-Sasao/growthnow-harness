"""コーディング規約の例を、本物の検査に掛ける試験。「自動」と書いた決まりは全部、悪い例で止まり、良い例は全部の検査を通る。
外の道具（Ruff・Biome・import-linter）を版を固定して取ってくる。取れなければ飛ばさずに落ちる（守られていない決まりを「止まる」と言わないため）。"""
from __future__ import annotations

import importlib
import re
import subprocess
import sys

import pytest

from test_coding_std import OUT, ROOT, SPEC, project, put, run, rows

ELSEWHERE = {"CS-206", "CS-602", "CS-701"}      # 今ある検査が見る決まり（下の試験で、その検査が止めることを見る）
LAYERED = {"CS-101", "CS-102"}                  # 層の向き。1 つのファイルの例だけでは見られないので、test_coding_check.py の層の表で見る


def check():
    return importlib.import_module("coding_check")


def std():
    return importlib.import_module("coding_std")


def examples():
    """(決まりの番号, 技術, 例)。同じ決まりに技術ごとの例があれば、全部。"""
    return [(i, tech, e) for i, tech, e in std().source(ROOT).examples()]


def place(e, kind: str, n: int) -> str:
    """例を置く場所。書いていなければ、その言語の実装の場所。"""
    rel = e.get("bad_file") if kind == "bad" and e.get("bad_file") else e.get("file")
    ext = {"python": "py", "tsx": "tsx", "css": "css"}[e["lang"]]
    rel = rel or (f"src/app/example_{n}.py" if ext == "py" else f"src/web/shared/Example{n}.{ext}")
    return rel.replace("{internal}", "src/web/internal").replace("{external}", "src/web/portal")


CODE = [(i, t, e) for i, t, e in examples() if e.get("lang") in ("python", "tsx", "css")] if (ROOT / "tools/coding_std.py").is_file() else []


@pytest.fixture(scope="module")
def judged(tmp_path_factory):
    """全部の例を 1 度に掛ける（例ごとに道具を起こすと遅い）。{(番号, 技術, good か bad): 出た番号の集まり}。"""
    out = {}
    for kind in ("good", "bad"):
        root = project(tmp_path_factory.mktemp(kind))
        where = {}
        for n, (i, tech, e) in enumerate(CODE):
            rel = place(e, kind, n)
            while rel in where:
                rel = rel.replace("/unit/", "/unit/more/").replace("/screens/", "/screens/more/")
            where[rel] = (i, tech, kind)
            put(root, {rel: (e.get("prelude", "").strip("\n") + "\n\n\n").lstrip("\n") + e[kind]})
        assert run(root, "build").returncode == 0
        result = check().scan(std().load(root), root)
        assert result.unseen == [], result.unseen
        for key in where.values():
            out[key] = {}
        for f in result.findings:
            out[where[f.path]].setdefault(f.rule, set()).add(f.code)
    return out


NOISE = {"F821", "F401", "F811"}      # 例は抜き出しなので、名前の出どころと読み込みは無い


@pytest.mark.parametrize("n", range(len(CODE)), ids=[f"{i}-{t}" for i, t, _ in CODE])
def test_CD_UT_110_例(n, judged):
    i, tech, e = CODE[n]
    good = {r: cs - NOISE for r, cs in judged[i, tech, "good"].items()}
    assert not {r for r, cs in good.items() if cs - {"format"}}, good
    want = e.get("check") or {}
    if want.get("tool") in (None, *("仕様との照合", "定義の照合", "import-linter")):
        return
    if i == "CS-308":
        return      # 分岐の数は下の試験で見る（例は入れ子の深さを見せる）
    got = judged[i, tech, "bad"].get(i, set()) - NOISE
    assert got, f"{i} の悪い例で、{i} の検査が止まらない: {judged[i, tech, 'bad']}"


@pytest.mark.listing
def test_CD_UT_111_自動と書いた決まりは_全部どこかで確かめている():
    src = std().source(ROOT)
    auto = {i for i, _, e in src.examples() if (e.get("check") or {}).get("tool")}
    seen = {i for i, _, e in CODE if (e.get("check") or {}).get("tool")} | LAYERED | ELSEWHERE
    assert auto == seen


def test_CD_UT_112_分岐の数(tmp_path):
    body = lambda n: "def f(x: str) -> str:\n" + "".join(f'    if x == "{k}":\n        return "{k}"\n' for k in range(n)) + "    return x\n"      # noqa: E731
    root = project(tmp_path)
    put(root, {"src/app/ok.py": body(9), "src/app/over.py": body(10)})
    assert run(root, "build").returncode == 0
    got = {(f.rule, f.path) for f in check().scan(std().load(root), root).findings}
    assert got == {("CS-308", "src/app/over.py")}


def test_CD_UT_113_良い例は_自動整形でも変わらない(tmp_path):
    root = project(tmp_path, edits="values: {line_length: 64}\n")
    for n, (_, _, e) in enumerate(CODE):
        if e["lang"] != "css":
            put(root, {f"src/app/e{n}.py" if e["lang"] == "python" else f"src/web/shared/E{n}.tsx": e["good"]})
    assert run(root, "build").returncode == 0
    bad = [(f.path, f.message) for f in check().scan(std().load(root), root).findings if f.code == "format"]
    assert bad == []


def test_CD_UT_114_表の定義の照合と_仕様との照合は_今ある検査が止める(tmp_path):
    """CS-206・CS-602・CS-701 は、ほかの検査を指す。その検査が CI に入っていて、食い違いで落ちることを見る。"""
    flow = (ROOT / ".github/workflows/nightly.yml").read_text(encoding="utf-8") + (ROOT / ".github/workflows/spec-check.yml").read_text(encoding="utf-8")
    assert "tools/gen_ddl.py --check" in flow
    assert "tools/spec_check.py --build" in (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    import gen_ddl
    root = tmp_path / "pj"
    put(root, {"project.yaml": "project: {business: main}\n", "specs/design/main/entities/EN-001.yaml":
               "id: EN-001\nname: 在庫\ntable: stock\nattributes:\n  - {name: 在庫番号, column: stock_no, type: string(20), pk: true}\n"
               "  - {name: 状態, column: stock_status, type: 'enum(良品,保留)', required: true}\n", "db/schema.sql": ""})
    def ddl(*args):
        return subprocess.run([sys.executable, str(ROOT / "tools/gen_ddl.py"), "--root", str(root), *args], capture_output=True, text=True).returncode
    assert ddl() == 0 and ddl("--check") == 0
    sql = (root / "db/schema.sql").read_text(encoding="utf-8")
    names = re.findall(r"CONSTRAINT (\w+)", sql)
    assert names and all(re.fullmatch(r"[a-z_]+_(pk|fk|uq|ck)", n) for n in names)
    for old, new in ((names[0], "fk01"), ("stock_status", "stock_state")):
        put(root, {"db/schema.sql": sql.replace(old, new)})
        assert ddl("--check") == 1, old
    import types
    import spec_check
    put(root, {"tests/unit/test_price.py": "def test_UT_999_版が違えば更新しない():\n    pass\n\n\ndef test_approve2():\n    pass\n"})
    rep = spec_check.Report()
    spec_check.check_unit_tests(types.SimpleNamespace(root=root, units=[]), rep)
    said = " ".join(i["msg"] for i in rep.items if i["code"] == "U3" and i["level"] == "error")
    assert "test_approve2 に UT 番号が無い" in said and "UT-999 が単体テスト仕様に無い" in said


def test_CD_UT_115_秘密の値の照合は_よくある鍵の形を名前によらず見つける(tmp_path):
    root = project(tmp_path)
    keys = ["AKIA" + "ABCDEFGHIJKLMNOP", "ghp_" + "a1" * 18, "-----BEGIN RSA " + "PRIVATE KEY-----"]      # この試験のファイルに、鍵の形のままでは書かない
    put(root, {f"src/app/k{n}.py": f'VALUE = "{k}"\n' for n, k in enumerate(keys)} | {"src/app/ok.py": 'VALUE = "AKIA"\nTEXT = "ghp_"\n'})
    assert run(root, "build").returncode == 0
    got = {f.path for f in check().scan(std().load(root), root).findings if f.rule == "CS-305"}
    assert got == {f"src/app/k{n}.py" for n in range(len(keys))}
