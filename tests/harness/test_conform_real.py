"""本物の技術（Node の JavaScript と Go）の小さな案件で、適合の試し（payload/tools/stacks/conform.py）が、違う件を 1 つも出さないことを見る。

案件・定義・入口は test_stack_run_real と同じ物で、例だけを足す。道具が無ければ手元では飛ばし、CI では落とす。"""
from __future__ import annotations

import json

import pytest
from test_stack_run_real import MARK, STEPS, TECHS, case, python  # noqa: F401  技術ごとの案件を作る fixture

AT = "script/gn/credit/conform"
JS = 'import { test } from "node:test";\nimport assert from "node:assert/strict";\nimport { {{name}} } from "../src/{{name}}.mjs";\n'
GO = 'package credit\n\nimport "testing"\n\n'


def both(row: str) -> str:
    return "".join(row.replace("@", n) for n in "12")


def go(row: str, before: str = "") -> str:
    return GO + both("func Test_UT_{{ut@}}_{{nonce}}(t *testing.T) {\n" + before + "\tif got := " + row + "({{n@}}); got != {{want@}} {\n\t\tt.Fatalf(\"got %d, want %d\", got, {{want@}})\n\t}\n}\n\n")


SRC, SPEC = "apps/credit/src/{{name}}.mjs", "apps/credit/test/{{name}}.test.mjs"
GSRC, GSPEC = "apps/credit/credit/{{name}}.go", "apps/credit/credit/{{name}}_test.go"
# 起動する例は、案件のアプリの入口（TECHS の base）をそのまま使い、名前で関数を呼ばせる。シナリオの手順は、どの技術でも同じ物
SCENARIO = {
    "scenario/specs/features/{{name}}.feature": '# language: ja\n機能: {{name}}\n\n  シナリオ: {{name}} は 1 を足す\n    もし "{{route}} {{n1}}" で判定する\n    ならば "{{want1}}" と出る\n',
    "scenario/tests/steps/{{name}}/test_{{name}}.py": STEPS.format(feature="{{name}}")}
APP = {"node": ["apps/credit/src/main.mjs"], "go": ["apps/credit/main.go", "apps/credit/credit/run.go"]}
EXAMPLES = {
    "node": {
        f"skeleton/{SRC}": f'export function {{{{name}}}}(n) {{ throw new Error("{MARK}"); }}\n',
        f"impl/{SRC}": "// {{note}}\nexport function {{name}}(n) { return n + 1; }\n",
        f"test/{SPEC}": JS + both('test("UT-{{ut@}} {{nonce}}", () => assert.equal({{name}}({{n@}}), {{want@}}));\n'),
        f"typo/{SPEC}": JS + both('test("UT-{{ut@}} {{nonce}}", () => assert.equal({{name}}x({{n@}}), {{want@}}));\n'),
        f"skip/{SPEC}": JS + both('test("UT-{{ut@}} {{nonce}}", { skip: true }, () => assert.equal({{name}}({{n@}}), {{want@}}));\n')},
    "go": {
        f"skeleton/{GSRC}": f'package credit\n\n// {{{{Name}}}} は 1 を足す。\nfunc {{{{Name}}}}(n int) int {{ panic("{MARK}") }}\n',
        f"impl/{GSRC}": "package credit\n\n// {{note}}\nfunc {{Name}}(n int) int { return n + 1 }\n",
        f"test/{GSPEC}": go("{{Name}}"), f"typo/{GSPEC}": go("{{Name}}x"), f"skip/{GSPEC}": go("{{Name}}", "\tt.Skip()\n"),
        "app/apps/credit/credit/{{name}}_call.go": 'package credit\n\nfunc init() { calls["{{name}}"] = func(n []int) any { return {{Name}}(n[0]) } }\n'},
}


# 段 3 の例の入口は、試験のファイルが 1 つも無いと、道具がリポジトリの全部を探しに行き、適合の例まで走らせる（K22 が見つけた）。探す物が無ければ、走らせずに終わる
TEST = {"node": ('exec node --test', '[ -n "$(find apps/credit -name \'*.test.mjs\')" ] || exit 0\nexec node --test')}


def test_技術ごとの例があれば_どの技術の案件も試せる():
    assert set(EXAMPLES) == set(APP) == set(TECHS)


def test_本物の技術で_全部の件が期待どおり(case, tmp_path):  # noqa: F811
    tech = next(k for k, t in TECHS.items() if t is case.t)
    case.put({f"{AT}/{path}": text for path, text in {**EXAMPLES[tech], **SCENARIO, **{f"app/{x}": TECHS[tech]["base"][x] for x in APP[tech]}}.items()})
    if tech in TEST:
        entry = TECHS[tech]["entry"]["test"]
        assert TEST[tech][0] in entry
        case.put({"script/gn/credit/test": entry.replace(*TEST[tech])})
    case.commit("docs: 適合の例")
    case.git("push", "-q", "origin", "HEAD:main")
    got = case.tool("stacks/conform.py", "run", "credit", "--json", str(tmp_path / "out.json"))
    assert got.returncode == 0, got.stdout[-6000:] + got.stderr[-2000:]
    part = json.loads((tmp_path / "out.json").read_text(encoding="utf-8"))["parts"]["credit"]
    state = {r["id"]: r["state"] for r in part["cases"]}
    assert part["state"] == "使える" and not {"違う", "未確認"} & set(state.values()), got.stdout[-6000:]
    alone = {"K05", "K06", "K07", "K17", "K32", "K55"}                                     # 部品が 1 つの案件では当たらない
    assert {k for k, s in state.items() if s == "当たらない"} == alone | {"K46", "K61", "K65", "K66"}, got.stdout[-6000:]
    assert sum(s == "期待どおり" for s in state.values()) == 39
