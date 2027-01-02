"""全部のソースが、実コード・試験・自動で作った物・数えられない物・外すと決めた物の、どれか 1 つに入ることの試験。

数えなかったファイルが知らせ無しで消えると、見積の根拠が黙って狂う。置き場所と名前の全部の組を置き、消えるファイルが 1 つも無いことを見る。
"""
from __future__ import annotations

import itertools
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


# 正しい分け。数え方の側の関数は使わず、決まりの文から書く
TEST_LIKE = ("test_price.py", "Price.test.tsx", "price_test.go", "PriceTest.java")                 # 名前の形で試験と分かる物
READ = ("price.py", "price.ts", "price.sh", "price.sql", "price.css")                              # 同梱の読み手が読める物
TOOL_PLACES = ("docs/", "deliverables/", "tools/", ".github/", ".devcontainer/", "script/gn/")     # 文書・設計・開発の道具のフォルダ
ROOTS = {"いつもの形": ["src", "db"], "狭い形": ["src/app", "db"], "apps を足した形": ["src", "db", "apps"], "1 つだけ": ["src/app/domain"]}
KINDS = {"ひな形のまま": None, "場所を名指しした形": ["src/**", "src/web/**", "apps/**", "scripts/**"], "広い形": ["**"], "試験の置き場所だけ": ["tests/**"]}
STOP = "名前を出して止まる"


def right_class(path: str, roots: list[str], tests_at: str | None) -> str:
    """そのファイルの正しい分け。tests.kinds の書き方は、答えに影響しない。"""
    place, name = f"{path.rpartition('/')[0]}/".lstrip("/"), path.rpartition("/")[2]
    if place.startswith("tests/tools/"):
        return "外すと決めた物"
    if place.startswith("db/migrations/"):
        return "自動で作った物"
    if place.startswith("tests/") or tests_at and place.startswith(tests_at) or name in TEST_LIKE or "__tests__/" in place:
        return "試験"
    if any(place.startswith(f"{r}/") for r in roots):
        return "実コード" if name in READ else "数えられない"
    return "外すと決めた物" if place.startswith(TOOL_PLACES) else STOP


@pytest.mark.parametrize("roots,kinds,defined", itertools.product(ROOTS, KINDS, (False, True)))
def test_正しい分けの表のとおりに入る(tmp_path, roots, kinds, defined):
    """置き場所 × 名前 × roots の書き方 × tests.kinds の書き方 × 作り方の定義。実コードが別の分けに入ったら赤になる。"""
    from test_program_list import ROOT
    rows_ = yaml.safe_load((ROOT / "templates/program-map.yaml").read_text(encoding="utf-8"))["tests"]["kinds"] if KINDS[kinds] is None else [{"glob": g, "kind": "単体"} for g in KINDS[kinds]]
    root = project(tmp_path, {"roots": ROOTS[roots], "tests.kinds": [*rows_, {"glob": "**/*", "kind": "単体"}], "tests.areas": [{"glob": "**/*", "area": "common"}],
                              "files": [{"glob": "**", "area": "common"}], "modules": [{"glob": "**", "key": None, "reason": "図に出さない"}],
                              "kinds": [{"glob": "**", "kind": "プログラム", "count": True}], "figures": []})
    put(root, {p: None for p in SPEC["base"]["files"] if p.startswith(("src/", "db/", "tests/"))})
    if defined:
        define(root, ["apps/**/*.py"], test=["apps/checks/**"])
    here = {f"{place}/{n}".lstrip("/"): t for place in (*PLACES, "apps/checks") for n, t in NAMES.items()}
    want = {p: right_class(p, ROOTS[roots], "apps/checks/" if defined else None) for p in here}
    put(root, here)
    stop = {p for p, c in want.items() if c == STOP}
    if stop:
        with pytest.raises(S.CannotMeasure) as e:
            S.measure(root)
        assert e.value.code == 2 and {w.split(": ")[0] for w in e.value.why} == stop
        put(root, {p: None for p in stop})
    m = S.measure(root)
    assert {p: (classes_of(m, p), c) for p, c in want.items() if c != STOP and classes_of(m, p) != [c]} == {}
    code, out = tool(root, "check")
    for c in CLASSES[1:]:                                                # 実コードでない分けは、どれも本数と理由が出る
        why = m["sources"][c]
        assert all(why.values()), (c, why)
        for w in set(why.values()) if c != "数えられない" else ():
            assert f"{w} {sum(1 for v in why.values() if v == w):,}" in next(x for x in out.splitlines() if f"{c}の理由: " in x), (c, w)
    assert all(p in out for p in list(m["sources"]["数えられない"])[:1]), out


def test_どこにも数えていないソースがあっても_一覧とのずれを一緒に出す(tmp_path):
    """先に止まると、直して打ち直すまで、もう 1 つのずれに気づけない。数が欠けるので、終わりの値は 2 のままにする。"""
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0
    before = (root / "docs/00-project/program-list.tsv").read_text(encoding="utf-8")
    put(root, {"scripts/run.sh": "echo 1\n", "src/app/domain/refund.py": '"""返金。"""\nX = 1\n'})
    code, out = tool(root, "check")
    assert code == 2 and "scripts/run.sh: どこにも数えていないソース" in out and "src/app/domain/refund.py: ソースにあるが一覧に無い" in out, out
    assert "scripts/run.sh: ソースにあるが一覧に無い" not in out and "program_list.py write" in out
    assert tool(root, "write")[0] == 2 and (root / "docs/00-project/program-list.tsv").read_text(encoding="utf-8") == before


def test_ずれが無ければ_数えていないソースだけを出す(tmp_path):
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0
    put(root, {"scripts/run.sh": "echo 1\n"})
    code, out = tool(root, "check")
    assert code == 2 and "scripts/run.sh" in out and "ずれ" not in out, out


def test_数えていないソースと_分け方に無いソースは_両方の名前が出る(tmp_path):
    root = project(tmp_path, {"files": [{"glob": "src/app/**", "area": "common"}]})
    put(root, {"scripts/run.sh": "echo 1\n", "src/web/odd.ts": "// a\nexport const a = 1;\n"})
    code, out = tool(root, "check")
    assert code == 2 and "scripts/run.sh" in out and "src/web/odd.ts: 分け方" in out, out


def test_roots_の外の_種類の分からないファイルは_本数と名前を知らせ_止めない(tmp_path):
    root = project(tmp_path)
    odd = ["apps/Main.xaml", "apps/job.sas", "apps/map.xslt", "apps/view.hbs", "prisma/schema.prisma", "zoo/a.qqq"]
    plain = ["README.md", "apps/a.json", "apps/logo.svg", "apps/b.yaml", ".gitignore", "LICENSE", "docs/02-design/x.bpmn", "scripts/given.hbs"]
    put(root, {**dict.fromkeys([*odd, *plain], "x\n"), ".harness/lock.yaml": "files:\n  scripts/given.hbs: abc\n"})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "check")
    line = next(x for x in out.splitlines() if "種類の分からないファイル" in x)
    assert code == 0 and "種類の分からないファイル 6 本" in line and [p in line for p in odd] == [True] * 5 + [False] and "ほか 1 本" in line, line
    assert [p for p in plain if p in line] == []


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
