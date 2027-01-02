"""コーディング規約の道具の単体の試験（技術の選び方・案件の足し引き・作る物・ずれ）。仕様は specs/coding_std.yaml。外の道具は使わない。"""
from __future__ import annotations

import importlib
import itertools
import json
import pathlib
import re
import shutil
import subprocess
import sys

import pytest
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]
SPEC = yaml.safe_load((HERE / "specs/coding_std.yaml").read_text(encoding="utf-8"))
IDS = yaml.safe_load((HERE / "specs/coding_ids.yaml").read_text(encoding="utf-8"))["ids"]
EDITS = "docs/02-design/00-architecture/coding-standard.yaml"
OUT = "docs/02-design/00-architecture/coding"
BOOK = "deliverables/50-実装/コーディング規約/コーディング規約.xlsx"
SOURCE = "templates/standards/coding"


def std():
    return importlib.import_module("coding_std")


def rows(key):
    return [pytest.param(i, id=f"{i['id']}-{i.get('title', i.get('stack'))}") for i in SPEC[key]]


def run(root, *args):
    return subprocess.run([sys.executable, str(ROOT / "tools/coding_std.py"), "--root", str(root), *args], capture_output=True, text=True, encoding="utf-8")


def put(root: pathlib.Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        if text is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(text, encoding="utf-8")


def project(tmp_path, stack="sample", edits=None) -> pathlib.Path:
    """案件の形。作り方の定義があれば、写し（JSON）も作る。"""
    root = tmp_path / "pj"
    root.mkdir()
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    put(root, SPEC["stacks"][stack])
    if edits is not None:
        put(root, {EDITS: edits})
    if any("build-definition" in f for f in SPEC["stacks"][stack]):
        from stacks import stack as S
        src = root / "docs/02-design/00-architecture/build-definition.yaml"
        data = yaml.safe_load(src.read_text(encoding="utf-8"))
        src.with_suffix(".json").write_text(json.dumps(S.compiled(data, src), ensure_ascii=False), encoding="utf-8")
    return root


def ids_in(text: str) -> set[str]:
    return set(re.findall(r"\b(?:CS|PJ)-\d{3}\b", text))


# ---------------------------------------------------------------- 決まりの元
def test_CD_UT_010_番号は台帳と同じで_使い回さない():
    """案件は番号で外し・変えるので、配った番号が別の決まりになると、外したはずの決まりがすり替わる。"""
    have = {r["id"]: r["name"] for r in std().source(ROOT).rules}
    gone = {r["id"]: r["name"] for r in std().source(ROOT).retired}
    assert not set(have) & set(gone)
    assert {**have, **gone} == IDS


def test_CD_UT_011_決まりの欄がそろっている():
    src = std().source(ROOT)
    for r in src.rules:
        assert {"id", "name", "title", "level", "quality", "why", "see", "basis"} <= set(r), r["id"]
        assert r["level"] in ("必須", "推奨") and int(r["id"][3]) in {c["num"] for c in src.chapters}, r["id"]
        assert bool(r.get("good")) == bool(r.get("bad")), r["id"]
        assert len(r["name"]) <= 16 and not r["title"].endswith("。"), r["id"]


def test_CD_UT_012_共通は20件で_ほかは技術のファイルにある():
    src = std().source(ROOT)
    assert sum(r["tech"] == "共通" for r in src.rules) == 20 and len(src.rules) == 46


@pytest.mark.parametrize("item", rows("pick"))
def test_技術の選び方(item, tmp_path):
    s = std().load(project(tmp_path, item["stack"]))
    assert s.problems == []
    assert s.techs == item["techs"] and s.missing == item["missing"]
    assert s.undecided is item.get("undecided", False)
    assert len(s.rules) == item["count"]
    assert sum(r.auto for r in s.rules) == item["auto"]
    assert sum(r.auto and not r.human for r in s.rules) == item["only"]


def test_CD_UT_067_道具だけと書く決まりは_表で決めた物だけ(tmp_path):
    """発注元に渡す本で、道具が一部しか見ない決まりを「自動」と書かない。"""
    s = std().load(project(tmp_path))
    have = {"道具": [r.id for r in s.rules if r.auto and not r.human], "道具と人": [r.id for r in s.rules if r.auto and r.human], "人": [r.id for r in s.rules if not r.auto]}
    assert have == SPEC["ways"]


ALL = "道具が見ない形の全部を人が見る"


@pytest.mark.listing
@pytest.mark.parametrize("stack,times", [("sample", 1), ("java_react", 1), ("two_python", 1), ("java_no_def", 1), ("java", 0), ("empty", 0)])
def test_CD_UT_214_道具が見ない形の全部を人が見ると_表の上に_1_回だけ書く(stack, times, tmp_path):
    """人が見る所の文だけを読むと、ほかは道具が全部見ていると読み違える。行ごとに書くと大事な所が埋もれるので、決まり一覧と点検表の上に 1 回ずつ書く。"""
    import openpyxl
    root = project(tmp_path, stack)
    assert run(root, "build").returncode == 0
    s = std().load(root)
    assert any(r.auto and r.human for r in s.rules) == bool(times)
    wb = openpyxl.load_workbook(root / BOOK)
    at = {ws.title: [c.row for row in ws.iter_rows() for c in row if ALL in str(c.value or "")] for ws in wb}
    assert {k: len(v) for k, v in at.items() if v} == ({"決まり一覧": 1, "8.確かめ方": 1} if times else {})
    if times:
        ws = wb["8.確かめ方"]
        assert str(ws.cell(at[ws.title][0] - 1, 1).value).endswith("レビューの点検表") and ws.cell(at[ws.title][0] + 1, 1).value == "番号と名前"
        assert "とくに見る所" in ws.cell(at[ws.title][0], 1).value and ws["A4"].value == "表 1 自動で見る道具"
        assert at["決まり一覧"] == [2] and "とくに見る所" in wb["決まり一覧"]["A2"].value
    own = {i: e["human"] for i, _, e in s.src.examples(s.techs) if e.get("human")}
    for r in s.rules:      # 行の文は、元に書いた短い文のまま（道具の例の無い言語があれば、後ろに足す）
        assert not r.human or r.human.startswith(own.get(r.id, "")) and "ほかの全部" not in r.human, (r.id, r.human)


@pytest.mark.listing
def test_CD_UT_218_担当が読む決まりにも_検査が見るのは一部だけと_1_回書く():
    text = (ROOT / ".claude/rules/coding.md").read_text(encoding="utf-8")
    assert text.count("検査が見ない形の全部") == 1
    line = next(x for x in text.splitlines() if "検査が見ない形の全部" in x)
    assert "止見" in line and "とくに見る所" in line


def test_CD_UT_219_道具の表に_文字の照合が見る物を全部書く(tmp_path):
    import openpyxl
    root = project(tmp_path)
    assert run(root, "build").returncode == 0
    row = next(r for r in openpyxl.load_workbook(root / BOOK)["8.確かめ方"].iter_rows(values_only=True) if r[0] == "文字の照合")
    assert {i for i in re.findall(r"CS-\d{3}", row[2])} == {"CS-305", "CS-503", "CS-504"}
    assert all(x in row[1] for x in ("色と寸法", "秘密の値", "通信")) and all(x in row[4] for x in ("色と寸法", "秘密の値", "通信"))


@pytest.mark.parametrize("stack,head", [("sample", "Python と TypeScript のプログラムの字下げ"), ("two_python", "Python のプログラムの字下げ"), ("java_react", "プログラムの字下げ"), ("java", "プログラムの字下げ")])
def test_CD_UT_215_自動整形の題は_道具の当たる言語だけを言う(stack, head, tmp_path):
    """道具の当たらない言語がある案件では、言語を絞らない（その言語は人が見る）。"""
    s = std().load(project(tmp_path, stack))
    rule = next(r for r in s.rules if r.id == "CS-301")
    assert rule.title.startswith(head), rule.title


@pytest.mark.parametrize("stack", ["sample", "java_react", "two_python", "java_no_def"])
def test_CD_UT_068_人も見る決まりは_点検表に見る所が載る(stack, tmp_path):
    import openpyxl
    root = project(tmp_path, stack)
    assert run(root, "build").returncode == 0
    s = std().load(root)
    wb = openpyxl.load_workbook(root / BOOK)
    table = {str(r[0].value)[:6]: str(r[2].value) for r in wb["8.確かめ方"].iter_rows(min_col=1, max_col=3) if re.match(r"CS-\d{3} ", str(r[0].value or ""))}
    listed = {str(r[0].value): str(r[6].value) for r in wb["決まり一覧"].iter_rows(min_row=5, max_col=8) if r[0].value}
    short = dict(re.findall(r"^- (CS-\d{3}) (\S+) ", (root / OUT / "rules.md").read_text(encoding="utf-8"), re.M))
    languages = {t for t in s.techs if t in ("Python", "TypeScript")} | set(s.missing)
    for r in s.rules:
        assert (r.id in table) == (not r.auto or bool(r.human)), r.id
        assert short[r.id] == (("止" if r.level == "必須" else "知") if r.auto else "") + ("見" if r.id in table else ""), r.id
        if r.auto and r.human:
            assert len(r.human) >= 8 and "\n" not in r.human and table[r.id] == r.human and "レビュー" in listed[r.id]
        elif r.auto:
            assert "レビュー" not in listed[r.id]
        if r.tech == "共通" and r.auto:      # 道具の例の無い言語があれば、人が見る
            seen = {tech for i, tech, e in s.src.examples(s.techs) if i == r.id and e.get("check")}
            assert seen >= languages or all(x in r.human for x in languages - seen), (r.id, languages - seen)


@pytest.mark.parametrize("stack", ["java", "go", "wide", "java_no_def", "empty"])
def test_CD_UT_013_決まりの無い技術を_そろったと言わない(stack, tmp_path):
    root = project(tmp_path, stack)
    p = run(root, "build")
    assert p.returncode == 0, p.stderr
    names = std().load(root).missing or ["技術が決まっていない"]
    text = (root / OUT / "rules.md").read_text(encoding="utf-8")
    for n in names:
        assert n in p.stdout and n in text
    assert "Python" not in text and "Ruff" not in text
    assert not (root / OUT / "ruff.toml").exists() and not (root / OUT / "biome.json").exists()
    frame = (root / EDITS).read_text(encoding="utf-8")      # 書き足す枠
    assert "# add:" in frame and "PJ-001" in frame
    assert yaml.safe_load(frame) is None or not yaml.safe_load(frame).get("add")


# ---------------------------------------------------------------- 案件の足し引き
@pytest.mark.parametrize("item", rows("edits"))
def test_案件の足し引き(item, tmp_path):
    root = project(tmp_path, item.get("stack", "sample"), item["text"])
    s = std().load(root)
    p = run(root, "build")
    if "error" in item:
        assert any(item["error"] in x for x in s.problems), s.problems
        assert p.returncode == 2 and item["error"] in p.stderr and not (root / OUT).exists()
        return
    assert s.problems == [] and p.returncode == 0, p.stderr
    have = {r.id: r for r in s.rules}
    assert len(have) == item["count"]
    assert not set(item.get("gone", [])) & set(have) and set(item.get("plus", [])) <= set(have)
    assert all(t in have[i].title for i, t in item.get("has", {}).items())
    assert all(have[i].level == v for i, v in item.get("levels", {}).items())
    assert item.get("note", "") in " ".join(s.notes)


@pytest.mark.parametrize("stack,edit,own", list(itertools.product(
    ["sample", "java", "java_react", "two_python", "empty"],
    ["", "drop: [{id: CS-303, reason: 別の道具で見る}]", "values: {line_length: 88}",
     "add: [{id: PJ-001, chapter: 7, name: 名前, title: 題, level: 推奨, why: 訳, see: 見る所}]"],
    [False, True])))
def test_CD_UT_014_本と短い決まりと検査の番号がいつも同じ(stack, edit, own, tmp_path):
    import openpyxl
    root = project(tmp_path, stack, edit)
    mine = {"pyproject.toml": "[tool.ruff]\nline-length = 60\n", "ruff.toml": "line-length = 70\n", "biome.json": "{}\n", "src/web/biome.json": "{}\n"}
    if own:
        put(root, mine)
    assert run(root, "build").returncode == 0
    s = std().load(root)
    want = {r.id for r in s.rules}
    text = (root / OUT / "rules.md").read_text(encoding="utf-8")
    assert {m for m in re.findall(r"^- ((?:CS|PJ)-\d{3})", text, re.M)} == want
    wb = openpyxl.load_workbook(root / BOOK)
    assert {c.value for c in wb["決まり一覧"]["A"] if ids_in(str(c.value or ""))} == want
    inner = [c.value for ws in wb if re.match(r"[1-7]\.", ws.title) for c in ws["A"] if re.fullmatch(r"(?:CS|PJ)-\d{3}", str(c.value or ""))]
    assert sorted(inner) == sorted(want)
    codes = {c for r in s.rules for tool, cs in r.checks.items() if tool in ("Ruff", "Biome") for c in cs if c != "format"}
    found = set()
    if (root / OUT / "ruff.toml").exists():
        import tomllib
        found |= set(tomllib.loads((root / OUT / "ruff.toml").read_text(encoding="utf-8"))["lint"]["select"])
    if (root / OUT / "biome.json").exists():
        b = json.loads((root / OUT / "biome.json").read_text(encoding="utf-8"))
        for part in [b, *b.get("overrides", [])]:
            for g, v in part.get("linter", {}).get("rules", {}).items():
                found |= {f"{g}/{n}" for n, x in v.items() if x != "off"} if isinstance(v, dict) else set()
    assert found == codes
    if own:      # 案件の設定には触らない
        assert all((root / f).read_text(encoding="utf-8") == t for f, t in mine.items())


# ---------------------------------------------------------------- 作る物
def test_CD_UT_015_短い決まりは_番号と1行だけで_長くならない(tmp_path):
    """実装の担当が毎回読むので、理由と例は本に置く。"""
    root = project(tmp_path)
    assert run(root, "build").returncode == 0
    text = (root / OUT / "rules.md").read_text(encoding="utf-8")
    assert len(text) <= 5000
    assert "```" not in text and all(len(x) <= 150 for x in text.splitlines())


def test_CD_UT_016_2回作っても同じ(tmp_path):
    root = project(tmp_path)
    assert run(root, "build").returncode == 0
    first = {p.name: p.read_bytes() for p in [*(root / OUT).iterdir(), root / BOOK]}
    assert run(root, "build").returncode == 0
    assert first == {p.name: p.read_bytes() for p in [*(root / OUT).iterdir(), root / BOOK]}


def test_CD_UT_017_本に社内の語と_空の例と_壊れた文が無い(tmp_path):
    import customer_words as W
    import openpyxl
    for stack in ("sample", "java", "empty"):
        (tmp_path / stack).mkdir()
        root = project(tmp_path / stack, stack)
        assert run(root, "build").returncode == 0
        text = W.text_of(root / BOOK)
        assert W.find(text, ROOT) == [] and W.broken(text, ROOT) == []
        assert "{" + "line_length}" not in text
        short = (root / OUT / "rules.md").read_text(encoding="utf-8")
        assert not re.search(r"汎用版|(?<![A-Za-z])(AI|PR|Claude|Skill)(?![A-Za-z])", text + short)      # 道具の端末の表示にはある語
        examples = {x.rstrip("\n") for r in std().load(root).rules for x in (r.good, r.bad)}      # 例のプログラムの None は正しい字
        left = text
        for x in sorted(examples, key=len, reverse=True):      # 本の字の全部から、例だけを除いて見る
            left = left.replace(x, "") if "None" in x else left
        assert "None" not in left
        cells = [str(c.value) for ws in openpyxl.load_workbook(root / BOOK) for row in ws.iter_rows() for c in row if c.value is not None]
        assert not [c for c in cells if "None" in c and c not in examples]


def test_CD_UT_018_本の作成者などは名前の欄で_案件の決めから入る(tmp_path):
    import openpyxl
    import people
    root = project(tmp_path, edits="book: {version: '1.0', updated: 2030-04-01, author: P-001, reviewer: P-002, approver: P-003}\n")
    put(root, {people.PEOPLE_FILE: "items:\n  - {id: P-001, name: 見本 一郎, role: 設計}\n  - {id: P-002, name: 見本 二郎, role: 設計}\n"})
    assert run(root, "build").returncode == 0
    ws = openpyxl.load_workbook(root / BOOK)["表紙"]
    cover = {r[0].value: r[1].value for r in ws.iter_rows(min_row=1, max_row=12, max_col=2)}
    assert (cover["版"], cover["更新日"], cover["作成者"], cover["レビュー者"], cover["承認者"]) == ("1.0", "2030-04-01", "見本 一郎", "見本 二郎", people.NO_NAME)
    assert run(root, "check", "--only-made").returncode == 0


def test_CD_UT_019_一覧の表だけに四方の線がある(tmp_path):
    import openpyxl
    root = project(tmp_path)
    assert run(root, "build").returncode == 0
    wb = openpyxl.load_workbook(root / BOOK)
    sides = lambda c: [getattr(c.border, s).style for s in ("left", "right", "top", "bottom")]      # noqa: E731
    ws = wb["3.書き方（共通）"]
    head = next(r for r in range(1, 20) if ws.cell(r, 1).value == "番号")
    assert all(all(sides(ws.cell(r, c))) for r in (head, head + 1) for c in range(1, 8))
    assert not any(sides(ws.cell(2, 1)))      # 章の説明の文


# ---------------------------------------------------------------- ずれ
@pytest.mark.parametrize("item", rows("drift"))
def test_作った物と元のずれ(item, tmp_path):
    root = project(tmp_path)
    tools = tmp_path / "harness"
    shutil.copytree(ROOT / SOURCE, tools / SOURCE)
    if item.get("build", True):
        assert run(root, "--source", str(tools), "build").returncode == 0
    if item.get("harness"):
        f = tools / SOURCE / "common.yaml"
        f.write_text(f.read_text(encoding="utf-8").replace("探す時間が延び", "探す時間が長くなり").replace("name: コメント\n", "name: 注記\n"), encoding="utf-8")
    put(root, item.get("edit", {}))
    if item.get("book"):
        import openpyxl
        wb = openpyxl.load_workbook(root / BOOK)
        wb["決まり一覧"]["C6"] = "書き換えた"
        wb.save(root / BOOK)
    p = run(root, "--source", str(tools), "check", "--only-made")
    assert p.returncode == item["code"], p.stdout + p.stderr
    assert item["say"] in p.stdout


@pytest.mark.parametrize("own,state", [(False, "新しい"), (True, "ずれ")])
def test_CD_UT_216_同梱の部品が同期で変わっただけなら_案件の側が変わったと読まない(own, state, tmp_path, monkeypatch):
    """案件の定義が bundle: で同梱の部品を使うとき。案件の定義も変えていれば、作り直すまで止める。"""
    C = std()
    root = project(tmp_path, "java_react")
    tools = tmp_path / "harness"
    shutil.copytree(ROOT / SOURCE, tools / SOURCE)
    C.build(root, C.load(root, tools))
    f = tools / SOURCE / "common.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("name: コメント\n", "name: 注記\n"), encoding="utf-8")
    have = json.loads(json.dumps(C.D.bundles()))
    have["react-web"]["files"]["source"].append("src/web/**/*.mts")
    monkeypatch.setattr(C.D, "bundles", lambda: have)
    if own:
        src = root / C.D.DEFINITION
        src.write_text(src.read_text(encoding="utf-8").replace("apps/api/src/test/**", "apps/api/src/tests/**"), encoding="utf-8")
        from stacks import stack as S
        (root / C.D.COMPILED).write_text(json.dumps(S.compiled(yaml.safe_load(src.read_text(encoding="utf-8")), src), ensure_ascii=False), encoding="utf-8")
    assert C.drift(root, C.load(root, tools))[0] == state


def test_CD_UT_061_案件の決めは同期の対象でない():
    """同期が持つのは元だけ。案件の決めと作った物は、案件の docs/ と deliverables/ にある。"""
    top = ROOT.parent / "harness.yaml"
    if not top.is_file():
        pytest.skip("汎用版だけで見る")
    sync = yaml.safe_load(top.read_text(encoding="utf-8"))["payloads"]["app"]["sync"]
    assert "templates/**" in sync and "tools/**" in sync
    assert not any(x.startswith(("docs/02", "docs/**", "deliverables")) for x in sync)


def test_CD_UT_062_本は_ほかの文書の作り直しで消されない(tmp_path):
    """本は文書の目録に無い。生成物の片付け（tools/render.py）が、道具の古い物と見分けて消さないことを見る。"""
    import render
    root = project(tmp_path)
    assert run(root, "build").returncode == 0
    old, kept = render.split_others(root, root / "deliverables", ())
    assert old == [] and [f"deliverables/{x}" for x in kept] == [BOOK]


def test_CD_UT_063_案件の決めの置き場所が_目録にある():
    """目録に無い原本は、仕様の検査が「目録に無いファイル」と知らせ続ける。"""
    layout = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))["layout"]
    assert "coding-standard.yaml" in json.dumps(layout)


def test_試験の下ごしらえは_conftest_に置くと_規約の要点に書く(tmp_path):
    s = std().load(project(tmp_path))
    assert "Python" in s.techs and "conftest.py" in std().rules_text(s)


@pytest.mark.parametrize("path, code, hinted", [("tests/unit/test_a.py", "F811", True), ("tests/e2e/shared/test_b.py", "F401", True),
                                                ("app/a.py", "F401", False), ("tests/unit/test_a.py", "F841", False)])
def test_試験の読み込みで止めた時は_直し方を_1_行で出す(tmp_path, monkeypatch, capsys, path, code, hinted):
    import argparse
    import coding_check
    s = std().load(project(tmp_path))
    monkeypatch.setattr(std(), "drift", lambda *a: ("合う", []))
    monkeypatch.setattr(coding_check, "judge", lambda *a: coding_check.Judged(stop=[coding_check.Finding("CS-303", code, path, 1, "x")]))
    std()._check(tmp_path / "pj", s, argparse.Namespace(only_made=False, base=None, json=False))
    said = [x for x in capsys.readouterr().out.splitlines() if "conftest.py" in x]
    assert len(said) == (1 if hinted else 0), said
