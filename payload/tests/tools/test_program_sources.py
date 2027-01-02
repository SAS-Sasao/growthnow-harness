"""全部のソースが、実コード・試験・自動で作った物・数えられない物・外すと決めた物の、どれか 1 つに入ることの試験。

数えなかったファイルが知らせ無しで消えると、見積の根拠が黙って狂う。置き場所と名前の全部の組を置き、消えるファイルが 1 つも無いことを見る。
"""
from __future__ import annotations

import json

import program_scan as S
import pytest
import source_yaml as yaml
from test_lock import digest
from test_program_list import MAP, SPEC, project, put, rows, tool

CLASSES = ("実コード", "試験", "自動で作った物", "数えられない", "外すと決めた物")
PLACES = ("", "src", "src/app/domain", "src/web/internal", "src/web/shared/__tests__", "apps", "scripts", "db", "db/migrations", "docker", "tests/unit", "tests/e2e",
          "tests/tools", "tools", "docs/02-design", "deliverables/x", ".github/scripts", ".devcontainer", "script/gn/api")
NAMES = {"price.py": "X = 1\n", "test_price.py": "def test_a(): ...\n", "price.ts": "// 金額\nexport const x = 1;\n", "Price.test.tsx": "it(\"a\", () => {});\n",
         "price.go": "package x\n", "price_test.go": "package x\n", "Price.java": "class A {}\n", "PriceTest.java": "class A {}\n", "price.cbl": "       STOP RUN.\n",
         "Price.vue": "<template></template>\n", "PRICE.PY": "X = 1\n", "price.sh": "echo 1\n", "price.sql": "SELECT 1;\n", "price.css": ".a {}\n", "price.tf": "a {}\n",
         "price": "#!/usr/bin/env python3\nX = 1\n", "Makefile": "all:\n"}


def define(root, source: list[str], **files) -> None:
    """apps/ を根とする部品を足した、作り方の定義。"""
    data = {"schema": 1, "components": [{"bundle": "python-api"}, {"bundle": "react-web"}, {"id": "batch", "roots": ["apps"], "files": {"source": source, **files}}]}
    place = "docs/02-design/00-architecture/build-definition"
    put(root, {f"{place}.yaml": yaml.safe_dump(data, allow_unicode=True)})
    put(root, {f"{place}.json": json.dumps({**data, "from": digest(root / f"{place}.yaml")}, ensure_ascii=False)})


def classes_of(m: dict, path: str) -> list[str]:
    return [k for k, some in m["sources"].items() if path in some]


@pytest.mark.parametrize("place", PLACES)
def test_どのソースも_5_つのどれか_1_つに入るか_名前を出して止まる(tmp_path, place):
    root = project(tmp_path)
    here = {f"{place}/{n}".lstrip("/"): t for n, t in NAMES.items()}
    put(root, here)
    m = None
    while m is None:                                                   # 止まった物は、名前が出たことを確かめて外し、残りをもう一度測る
        try:
            m = S.measure(root)
        except S.CannotMeasure as e:
            lost = [p for p in here if any(w.startswith(f"{p}: ") for w in e.why)]
            assert lost, e.why
            put(root, {p: None for p in lost})
            here = {p: t for p, t in here.items() if p not in lost}
    assert tuple(m["sources"]) == CLASSES
    assert {p: classes_of(m, p) for p in here if len(classes_of(m, p)) != 1} == {}


def test_全部のソースは_5_つの和になり_検査と本の両方に出る(tmp_path):
    """合計の式: 全部のソース ＝ 実コード ＋ 試験 ＋ 自動で作った物 ＋ 数えられない ＋ 外すと決めた物。"""
    root = project(tmp_path, {"kinds.0.glob": "db/**"})
    put(root, {"src/app/domain/Credit.java": "class Credit {}\n", "src/web/internal/Orders.test.tsx": "it(\"a\", () => {});\n", "db/migrations/0001.sql": "SELECT 1;\n",
               "tools/mine.py": "X = 1\n"})
    m = S.measure(root)
    n = {k: len(v) for k, v in m["sources"].items()}
    sources = [p for p in S.files_of(root) if p.endswith((".py", ".ts", ".tsx", ".sql", ".java", ".sh", ".css")) or p == "src/.gitkeep"]
    assert sum(n.values()) == len(sources) and {p for v in m["sources"].values() for p in v} == set(sources)
    assert n == {"実コード": 6, "試験": 4, "自動で作った物": 2, "数えられない": 1, "外すと決めた物": 2}
    assert n["実コード"] + n["数えられない"] == sum(r["counted"] for r in m["rows"])
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "check")
    assert code == 0 and "全部のソース 15 本 ＝ 実コード 6 ＋ 試験 4 ＋ 自動で作った物 2 ＋ 数えられない 1 ＋ 外すと決めた物 2" in out, out


@pytest.mark.parametrize("case", rows("sources"))
def test_ソースの分け方を_1_件ずつ見る(tmp_path, case):
    root = project(tmp_path, case.get("map"))
    if "define" in case:
        define(root, **case["define"])
    put(root, {case["path"]: case.get("text", "X = 1\n"), **(case.get("more") or {})})
    if want := case.get("class"):
        m = S.measure(root)
        assert classes_of(m, case["path"]) == [want]
        assert case.get("why", "") in m["sources"][want][case["path"]]
        assert tool(root, "write")[0] == 0
    code, out = tool(root, "check")
    assert code == case.get("exit", 0), out
    assert [s for s in case.get("says") or [] if s not in out] == [], out
    if code == 2:
        for command in ("write", "size", "book"):                       # 抜けた数のまま、一覧も集計も本も出さない
            assert tool(root, command)[0] == 2


def test_ひな形の分け方でも_実装のフォルダに置いた画面の試験は試験に数える(tmp_path):
    from test_program_list import ROOT
    root = project(tmp_path)
    put(root, {p: None for p in SPEC["base"]["files"] if p.startswith(("src/", "tests/"))})
    put(root, {MAP: (ROOT / "templates/program-map.yaml").read_text(encoding="utf-8"), "src/web/internal/Order.tsx": "// 受注\nexport const a = 1;\n",
               "src/web/internal/Order.test.tsx": "it(\"a\", () => {});\nit(\"b\", () => {});\ntest(\"c\", () => {});\n", "src/app/domain/test_order.py": "def test_x(): ...\n"})
    assert tool(root, "write")[0] == 0
    last = tool(root, "size")[1].splitlines()[-1].split("\t")
    assert last[2:4] == ["1", "1"] and last[6:] == ["1", "0", "3"]


def test_外した物は_理由ごとの本数を_check_がいつも出す(tmp_path):
    root = project(tmp_path)
    put(root, {"tools/a.py": "x = 1\n", "tools/b.py": "x = 1\n", ".harness/lock.yaml": yaml.safe_dump({"files": {"tools/a.py": "x", "tools/b.py": "x"}})})
    assert tool(root, "write")[0] == 0
    why = S.measure(root)["sources"]["外すと決めた物"]
    code, out = tool(root, "check")
    line = next((x for x in out.splitlines() if "外すと決めた物の理由" in x), "")
    assert code == 0 and "開発の道具として配った物 2" in line, out
    assert all(f"{w} {sum(1 for v in why.values() if v == w)}" in line for w in set(why.values())), (line, why)
    put(root, {"src/app/domain/order.py": '"""受注。"""\nLIMIT = 1\nMORE = 2\n'})               # ずれて止まるときも出す
    code, out = tool(root, "check")
    assert code == 1 and "開発の道具として配った物 2" in out, out
