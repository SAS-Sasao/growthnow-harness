"""プログラム一覧の道具（読み手・測る・文字の表・検査）の単体の試験。仕様は specs/program_list.yaml で、表の 1 行が試験 1 件になる。"""
from __future__ import annotations

import copy
import json
import pathlib
import shutil
import subprocess
import sys

import pytest
import source_yaml as yaml
from own_tools import own

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]                       # 汎用版では payload、案件では案件の根
READER = ROOT / "tools/stacks/python-react/read_programs.py"
TOOL = ROOT / "tools/program_list.py"
SPEC = yaml.safe_load((HERE / "specs/program_list.yaml").read_text(encoding="utf-8"))
MAP = "docs/02-design/05-modules/program-map.yaml"
TABLE = "docs/00-project/program-list.tsv"
JAVA = "src/app/domain/Credit.java"


def rows(key):
    return [pytest.param(i, id=i["name"]) for i in SPEC[key]]


def put(root: pathlib.Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        if text is None:
            p.unlink()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text.encode("utf-8"))


def change(data: dict, edits: dict) -> dict:
    data = copy.deepcopy(data)
    for path, value in edits.items():
        *way, last = path.split(".")
        at = data
        for k in way:
            at = at[int(k)] if isinstance(at, list) else at[k]
        at[last] = value
    return data


def project(root: pathlib.Path, edits: dict | None = None) -> pathlib.Path:
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    put(root, SPEC["base"]["files"])
    put(root, {MAP: yaml.safe_dump(change(SPEC["base"]["map"], edits or {}), allow_unicode=True, sort_keys=False)})
    return root


def define(root: pathlib.Path, data: dict) -> None:
    """作り方の定義（原本と、道具が読む JSON）。"""
    from test_lock import digest
    place = "docs/02-design/00-architecture/build-definition"
    put(root, {f"{place}.yaml": yaml.safe_dump(data, allow_unicode=True)})
    put(root, {f"{place}.json": json.dumps({**data, "from": digest(root / f"{place}.yaml")}, ensure_ascii=False)})


def commit(root: pathlib.Path) -> None:
    subprocess.run(["git", "-C", str(root), "add", "-A"], check=True)
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", "commit", "-qm", "x"], check=True)


def tool(root: pathlib.Path, *args: str, at: pathlib.Path = ROOT) -> tuple[int, str]:
    """at は道具のある所。案件が書いた読み手を起こす試験は own() の写しを使う（隣の試験の無人の目印で、起こすのを断られないように）。"""
    r = subprocess.run([sys.executable, str(at / TOOL.relative_to(ROOT)), "--root", str(root), *args], capture_output=True, text=True, encoding="utf-8", cwd=root)
    assert "Traceback" not in r.stderr, r.stderr
    return r.returncode, r.stdout + r.stderr


def away() -> pathlib.Path:
    """own() の写しに、この道具が読む目録と様式を足した物。"""
    at = own()
    for d in ("docs", "templates"):
        if not (at / d).exists():
            shutil.copytree(ROOT / d, at / d)
    return at


def lines_of(text: str) -> list[str]:
    got = text.replace("\r\n", "\n").replace("\r", "\n").split("\n")
    return got[:-1] if got[-1] == "" else got


def ask(root: pathlib.Path, files: dict, **more) -> dict:
    put(root, {k: v for k, v in files.items() if v is not None})
    order = {"files": sorted(files), "known": sorted(files), "tables": [], "scenarios": [], "features": {}, **more}
    put(root, {"order.json": json.dumps(order)})
    r = subprocess.run([sys.executable, str(READER), str(root / "order.json")], capture_output=True, text=True, encoding="utf-8", cwd=root)
    assert r.returncode == 0, r.stderr
    return json.loads(r.stdout)["files"]


# ---------------------------------------------------------------- 読み手
@pytest.mark.parametrize("case", rows("counts"))
def test_実コードの行を数える(tmp_path, case):
    if "hex" in case:
        (tmp_path / case["path"]).write_bytes(bytes.fromhex(case["hex"]))
        assert ask(tmp_path, {case["path"]: None}) == {}
        return
    got = ask(tmp_path, {case["path"]: case["text"]}).get(case["path"])
    if case["code"] is None:
        assert got is None
        return
    assert got["code"] == case["code"]
    assert got["blank"] + got["comment"] + got["code"] == len(lines_of(case["text"]))


@pytest.mark.parametrize("case", rows("heads"))
def test_先頭の説明を読む(tmp_path, case):
    assert (ask(tmp_path, {case["path"]: case["text"]})[case["path"]]["head"] or [None])[0] == case["want"]


@pytest.mark.parametrize("case", rows("reads"))
def test_ソースから相手と試験を読む(tmp_path, case):
    got = ask(tmp_path, case["files"], tables=case.get("tables") or [], scenarios=case.get("scenarios") or sorted({s for v in (case.get("features") or {}).values() for s in v}),
              features=case.get("features") or {}, test_files=case.get("test_files") or [])[case["of"]]
    assert {k: got[k] for k in case["want"]} == case["want"]


# ---------------------------------------------------------------- 検査
@pytest.mark.parametrize("case", rows("cases"))
def test_一覧とソースのずれを見る(tmp_path, case):
    root = project(tmp_path, case.get("map"))
    if "only" in case:
        keep = {rel: (root / rel).read_text(encoding="utf-8") for rel in case["only"]}
        put(root, {rel: None for rel in [*SPEC["base"]["files"], MAP]})
        put(root, keep)
    put(root, case.get("first") or {})
    if case.get("base"):
        commit(root)
    put(root, case.get("before") or {})
    for rel, to in (case.get("links") or {}).items():
        (root / rel).symlink_to(to)
    if more := case.get("map_late"):
        put(root, {MAP: yaml.safe_dump({**SPEC["base"]["map"], **{k: [*SPEC["base"]["map"][k], row] for k, row in more.items()}}, allow_unicode=True, sort_keys=False)})
    if not case.get("map") and "only" not in case:
        code, out = tool(root, "write")
        assert code == 0, out
    put(root, case.get("after") or {})
    code, out = tool(root, "check", *(case.get("args") or []), *(["--base", "HEAD"] if case.get("base") else []))
    assert code == case["exit"], out
    assert [s for s in case.get("says") or [] if s not in out] == [], out
    assert [s for s in case.get("never") or [] if s in out] == [], out
    table = root / TABLE
    listed = {x.split("\t")[1]: x.split("\t") for x in table.read_text(encoding="utf-8").splitlines()} if table.is_file() else {}
    assert {p: listed[p][5] for p in case.get("row") or {}} == (case.get("row") or {})
    assert [p for p in case.get("absent") or [] if p in listed] == []


@pytest.mark.parametrize("second", ["src/web/shared/Table.tsx", "src/app/application/order_app.py", "src/app/domain/order.py"])
def test_並んだ2つの枝を合わせると_一覧は合うか_合わせる時にぶつかる(tmp_path, second):
    """別々に緑の 2 つの枝を合わせて、ぶつからずに中身だけがずれることが無い。ぶつかったら write の 1 命令で直る。"""
    first = "src/app/domain/order.py"

    def git(*args):
        return subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.com", *args], capture_output=True, text=True)
    root = project(tmp_path)
    assert tool(root, "write")[0] == 0
    commit(root)
    git("branch", "start")
    for branch, rel in (("a", first), ("b", second)):
        git("switch", "-qc", branch, "start")
        text = (root / rel).read_text(encoding="utf-8")
        put(root, {rel: text.replace("LIMIT = 1", "B = 1\nLIMIT = 1") if branch == "b" and rel == first else text + ("const b = 1;\n" if rel.endswith("x") else "A = 1\n")})
        assert tool(root, "write")[0] == 0
        commit(root)
        assert tool(root, "check")[0] == 0
    if git("merge", "-q", "--no-edit", "a").returncode:
        assert set(git("diff", "--name-only", "--diff-filter=U").stdout.split()) <= {TABLE, first}
        put(root, {first: "\"\"\"受注。\"\"\"\nB = 1\nLIMIT = 1\nA = 1\n"} if second == first else {})
        assert tool(root, "write")[0] == 0
    else:
        assert second != first or tool(root, "check")[0] == 1, "同じファイルを両方が直して、ずれが見えない"
        assert second == first or tool(root, "check")[0] == 0
        assert tool(root, "write")[0] == 0
    assert tool(root, "check")[0] == 0


@pytest.mark.parametrize("case", rows("readers"))
def test_部品の自前の読み手の答えを確かめて使う(tmp_path, case, monkeypatch, capfd):
    import program_list
    import program_scan
    monkeypatch.setattr(program_scan, "READER_SECONDS", 5)
    monkeypatch.setattr(program_scan.launch, "HOME", own())
    root = project(tmp_path)
    definition = {"schema": 1, "components": [{"id": "api", "roots": ["src/app"], "files": {"source": ["src/app/**"]}, "entry": {"programs": "script/gn/api/programs"}}]}
    answer = json.dumps(case["answer"], ensure_ascii=False) if isinstance(case["answer"], dict) else case["answer"]
    # 与信のファイルは自前の読み手が、ほかは同梱の読み手が答える形にする
    script = f"#!{sys.executable}\nimport json, subprocess, sys\norder = json.load(open(sys.argv[1], encoding='utf-8'))\n" \
             f"json.dump({{**order, 'files': [f for f in order['files'] if not f.endswith('.java')]}}, open(sys.argv[1] + '.rest', 'w'))\n" \
             f"got = json.loads(subprocess.run([sys.executable, {str(READER)!r}, sys.argv[1] + '.rest'], capture_output=True, text=True).stdout)\n" \
             f"answer = {answer!r}\n" + (f"import time\ntime.sleep({case['sleep']})\n" if case.get("sleep") else "") \
        + (f"print(answer)\nsys.exit({case['fail']})\n" if "fail" in case else "mine = json.loads(answer)\ngot['files'].update(mine.pop('files'))\nprint(json.dumps({**got, **mine}))\n")
    put(root, {"docs/02-design/00-architecture/build-definition.yaml": yaml.safe_dump(definition, allow_unicode=True), "script/gn/api/programs": script,
               JAVA: "// 与信\n\nclass Credit {}\n"})
    (root / "script/gn/api/programs").chmod(0o755)
    r = subprocess.run([sys.executable, str(ROOT / "tools/stacks/stack.py"), "--root", str(root), "compile"], capture_output=True, text=True)
    assert "entry.programs" not in r.stdout + r.stderr, r.stdout          # 定義の欄として書ける
    if not (root / "docs/02-design/00-architecture/build-definition.json").is_file():
        from test_lock import digest
        source = root / "docs/02-design/00-architecture/build-definition.yaml"
        put(root, {"docs/02-design/00-architecture/build-definition.json": json.dumps({**definition, "from": digest(source)}, ensure_ascii=False)})
    code = program_list.main(["--root", str(root), "write"])
    out = "".join(capfd.readouterr())
    assert code == case["exit"], out
    assert [s for s in case.get("says") or [] if s not in out] == [], out
    if code == 0:
        row = {r["path"]: r for r in program_scan.measure(root)["rows"]}[JAVA]
        assert (row["code"], row["uses"]) == (case["code"], case.get("uses") or [])


@pytest.mark.parametrize("entry, link", [
    ("poc/evil", None), ("script/gn/api/../../../poc/evil", None), ("script/gn/../../poc/evil", None), ("./script/gn/api/programs", None), ("script/gn/web/programs", None), ("script/gn/programs", None),
    ("{root}/poc/evil", None), ("../evil", None), ("script/gn/api/programs", ("script/gn/api/programs", "../../../poc/evil")), ("script/gn/api/programs", ("script/gn/api", "../../poc/gn")),
    ("script/gn/api/programs", ("script/gn", "../poc/all"))], ids=str)
def test_読み手は_その部品の入口の置き場の_本物のファイルだけを走らせる(tmp_path, entry, link):
    """置き場の外は、人の承認の照らしが見ない。定義の JSON だけを書き換えて、ほかの台本を走らせられないようにする。"""
    root = project(tmp_path / "case")
    mark = tmp_path / "ran"
    script = f"#!/bin/sh\ntouch {mark}\necho '{{}}'\n"
    for at in ("poc/evil", "script/gn/web/programs", "script/gn/programs", "poc/gn/programs", "poc/all/api/programs", "../evil", *([] if link else ["script/gn/api/programs"])):
        if not (link and at.startswith("script/gn")):
            put(root, {at: script})
            (root / at).chmod(0o755)
    if link:
        (root / link[0]).parent.mkdir(parents=True, exist_ok=True)
        (root / link[0]).symlink_to(link[1])
        assert (root / "script/gn/api/programs").is_file()
    define(root, {"schema": 1, "components": [{"id": "api", "roots": ["src/app"], "files": {"source": ["src/app/**"]}, "entry": {"programs": entry.replace("{root}", str(root))}}]})
    for command in ("check", "write", "size", "book") if entry == "poc/evil" else ("check",):
        code, out = tool(root, command)
        assert not mark.exists(), (command, "走らせた", out)
        assert code == 1 and "script/gn/api/ の下" in out, (command, out)


@pytest.mark.parametrize("command", ["check", "write", "size", "book"])
def test_人がいない間は_承認の無い読み手を走らせない(tmp_path, monkeypatch, command):
    """起こすのは tools/stacks/launch.py だけで、そこが main の記録と照らす。"""
    root, mark = project(tmp_path / "case"), tmp_path / "ran"
    put(root, {"script/gn/api/programs": f"#!/bin/sh\ntouch {mark}\necho '{{}}'\n"})
    (root / "script/gn/api/programs").chmod(0o755)
    define(root, {"schema": 1, "components": [{"id": "api", "roots": ["src/app"], "files": {"source": ["src/app/**"]}, "entry": {"programs": "script/gn/api/programs"}}]})
    commit(root)
    code, out = tool(root, command, at=away())
    assert code == 1 and mark.exists(), out                                  # 人がいる時は走る（答えの形が違うので 1）
    mark.unlink()
    monkeypatch.setenv("GROWTHNOW_LOOP", "1")
    code, out = tool(root, command, at=away())
    assert not mark.exists(), out
    assert code == 1 and "script/gn/api/programs" in out and "承認" in out, out


# ---------------------------------------------------------------- 測った値
def test_業務機能ごとの規模を_見積の道具が読める表で出す(tmp_path):
    root = project(tmp_path)
    put(root, {JAVA: "class Credit {}\n"})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "size")
    assert code == 0
    table = [line.split("\t") for line in out.splitlines()]
    assert table == [["業務機能", "名前", "本数", "実コード", "キロライン", "うち数えられない本数", "単体", "シナリオ", "画面"],
                     ["order", "受注", "6", "12", "0.012", "1", "2", "1", "0"], ["common", "共通", "1", "1", "0.001", "0", "0", "0", "1"],
                     ["data", "DB", "0", "0", "0.000", "0", "0", "0", "0"], ["合計", "", "7", "13", "0.013", "1", "2", "1", "1"]]


def test_モジュールの関係と_API_の呼び出しと_テーブルと番号を出す(tmp_path):
    import program_scan
    m = program_scan.measure(project(tmp_path))
    by = {r["path"]: r for r in m["rows"]}
    assert {(e["a"], e["b"]): (e["n"], e["back"]) for e in m["edges"]} == {("internal", "shared"): (1, False), ("web_api", "order_app"): (1, False),
                                                                          ("store", "order_app"): (1, False), ("order_app", "order"): (1, False)}
    assert by["src/web/internal/Orders.tsx"]["calls"] == ["src/app/adapter/web_api.py"]
    assert (by["src/app/adapter/persistence.py"]["writes"], by["src/app/adapter/persistence.py"]["reads"]) == (["orders"], ["items"])
    assert by["src/app/domain/order.py"]["ids"] == ["MD-01", "RL-01", "RL-02", "RL-03"]
    assert by["src/app/domain/order.py"]["used_by"] == 1
    assert by["db/schema.sql"]["module"] is None and not by["db/schema.sql"]["counted"]
    assert m["missing_modules"] == ["MD-03"]


def test_循環と層の逆向きを見分ける(tmp_path):
    import program_scan
    root = project(tmp_path)
    put(root, {"src/app/domain/order.py": "\"\"\"受注。\"\"\"\nimport app.application.order_app\nLIMIT = 1\n"})
    m = program_scan.measure(root)
    assert {(e["a"], e["b"]) for e in m["edges"] if e["back"]} == {("order", "order_app")}
    assert m["cycles"] == [["order", "order_app"]]


def test_設計の使う相手に無い読み込みを出す(tmp_path):
    import program_scan
    m = program_scan.measure(project(tmp_path))
    assert {(e["a"], e["b"]): e["designed"] for e in m["edges"]}[("order_app", "order")] is False
    assert {(e["a"], e["b"]): e["designed"] for e in m["edges"]}[("internal", "shared")] is None      # 設計の番号の無い組は比べない


@pytest.mark.listing
def test_読み手の答えの欄は_手引きの表に全部ある():
    import program_scan
    guide = ROOT.parent / "docs/program-list.md"
    if not guide.is_file():
        pytest.skip("手引きは汎用版にだけある")
    text = guide.read_text(encoding="utf-8")
    assert [k for k in program_scan.ANSWER if f"| `{k}` |" not in text] == []
    assert [k for k in program_scan.MAP_KEYS if f"`{k}`" not in text] == []


@pytest.mark.listing
def test_読み手の欄と_CI_の段と_終わりの条件は_ほかの枝と合わせた後も残る():
    from stacks import stack
    assert "entry.programs" in stack.FIELDS and "programs" in stack.ENTRIES
    assert "tools/program_list.py check ${{ github.event_name == 'pull_request' && '--base FETCH_HEAD' || '' }}" in (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    assert "tools/program_list.py check" in (ROOT / ".claude/skills/build-loop/SKILL.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("edit, exit_", [("", 0), ("W = 1\n", 0), ("def a(): ...\ndef b(): ...\ndef c(): ...\ndef d(): ...\n", 1)], ids=["動かしただけ", "動かして 1 行足す", "動かして半分より多く書き直す"])
@pytest.mark.parametrize("below", ["", "app"])
def test_リポジトリの下の階層の案件でも_新しいソースの説明を見る(tmp_path, below, edit, exit_):
    """案件がリポジトリの根に無いとき、比べた結果の道が根からの形だと、新しいファイルが全部「前からある」に化ける。"""
    subprocess.run(["git", "init", "-q", str(tmp_path)], check=True)
    root = tmp_path / below
    put(root, {**SPEC["base"]["files"], MAP: yaml.safe_dump(SPEC["base"]["map"], allow_unicode=True, sort_keys=False), "src/app/domain/stock.py": "X = 1\nY = 2\nZ = 3\nV = 4\n"})
    commit(tmp_path)
    put(root, {"src/app/domain/stock.py": None, "src/app/domain/goods.py": "X = 1\nY = 2\nZ = 3\nV = 4\n" + edit})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "check", "--base", "HEAD")
    assert code == exit_, out
    put(root, {"src/app/domain/fresh.py": "N = 1\n"})
    assert tool(root, "write")[0] == 0
    code, out = tool(root, "check", "--base", "HEAD")
    assert code == 1 and "src/app/domain/fresh.py: 新しく足した" in out, out
