"""作り方の定義（tools/stacks/）の単体の試験（内の輪）。仕様は specs/stack.yaml で、表の 1 行が試験 1 件になる。"""
from __future__ import annotations

import collections
import copy
import importlib
import json
import os
import pathlib
import re
import subprocess
import sys
import time

import pytest
import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent
ROOT = HERE.parents[1]                       # 汎用版では payload、案件では案件の根
STACK = ROOT / "tools/stacks/stack.py"
SPEC = yaml.safe_load((HERE / "specs/stack.yaml").read_text(encoding="utf-8"))
ITEMS = {i["id"]: i for i in SPEC["items"]}
WORDS = HERE / "specs/stack_core_words.yaml"
DEF = "docs/02-design/00-architecture/build-definition.yaml"
JSON = "docs/02-design/00-architecture/build-definition.json"


def mod(name: str):
    """試す道具。集める時点でなく試験の中で読む（道具が無いときも、1 件ずつの失敗として見える）。"""
    return importlib.import_module(f"stacks.{name}")


def having(*keys):
    return [pytest.param(i, id=i["id"]) for i in SPEC["items"] if any(k in i for k in keys)]


def run(root, *args) -> subprocess.CompletedProcess:
    return subprocess.run([sys.executable, str(STACK), "--root", str(root), *args], capture_output=True, text=True, encoding="utf-8")


def put(root: pathlib.Path, files: dict) -> None:
    for rel, text in files.items():
        p = root / rel
        if text is None:
            p.unlink()
            while p.parent != root and not any(p.parent.iterdir()):      # Git は空のフォルダを持たない
                p = p.parent
                p.rmdir()
            continue
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(text if isinstance(text, bytes) else text.encode("utf-8"))
        if rel.startswith("script/gn/"):
            p.chmod(0o755)


def change(data: dict, edits: dict) -> dict:
    """「components.0.entry.lint: null」の形で、定義の欄を変える（null は消す。並びの次の番号は足す）。"""
    data = copy.deepcopy(data)
    for path, value in edits.items():
        *way, last = path.split(".")
        at = data
        for k in way:
            at = at[int(k)] if isinstance(at, list) else at.setdefault(k, {})
        if isinstance(at, list):
            at.append(value) if int(last) == len(at) else at.__setitem__(int(last), value)
        elif value is None:
            del at[last]
        else:
            at[last] = value
    return data


def project(root: pathlib.Path, case: dict | None = None, own: bool = True, build: bool = True) -> pathlib.Path:
    case = case or {}
    subprocess.run(["git", "init", "-q", str(root)], check=True)
    if own:
        put(root, SPEC["base"]["files"])
        put(root, {DEF: yaml.safe_dump(change(SPEC["base"]["definition"], case.get("set") or {}), allow_unicode=True, sort_keys=False)})
    put(root, case.get("files") or {})
    for rel, to in (case.get("links") or {}).items():
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).symlink_to(to)
    if own and build:
        run(root, "compile")
    return root


def report(root) -> dict:
    p = run(root, "check", "--json")
    assert p.returncode in (0, 1), p.stderr
    return json.loads(p.stdout)


def found(r: dict) -> list[list[str]]:
    return sorted([f["code"], f["where"]] for f in r["findings"])


# ---------------------------------------------------------------- 表から作る試験
@pytest.mark.parametrize("item", having("globs"))
def test_globの当たり方(item):
    hit = mod("definition").hit
    assert [p for p in item["hits"] if not hit(item["globs"], p)] == []
    assert [p for p in item["misses"] if hit(item["globs"], p)] == []


@pytest.mark.parametrize("glob,why", [pytest.param(g, w, id=f"SD-UT-09-{g or '空'}") for g, w in ITEMS["SD-UT-09"]["errors"].items()])
def test_書けないglobは理由を返す(glob, why):
    assert why in (mod("definition").glob_error(glob) or "")


@pytest.mark.parametrize("item", having("case"))
def test_案件を検査して出る指摘(item, tmp_path):
    r = report(project(tmp_path, item["case"]))
    assert found(r) == sorted(item["finds"]), r["findings"]
    assert item.get("says", "") in " ".join(f["message"] for f in r["findings"])
    if "levels" in item:
        assert sorted({f["level"] for f in r["findings"]}) == item["levels"]
    if "pending" in item:
        got = {p["component"]: p["message"] for p in r["pending"]}
        assert got.keys() == item["pending"].keys()
        assert all(part in got[c] for c, part in item["pending"].items()), got
    for key in ("units", "locked", "wanted"):
        if key in item:
            assert r[key] == item[key]
    if "unseen" in item:
        assert bool(r["unseen"]) == bool(item["unseen"]) and [x for x in item["unseen"] if x not in " ".join(r["unseen"])] == [], r["unseen"]


@pytest.mark.parametrize("item", having("place"))
def test_部品と分類(item):
    d = mod("definition").Definition(item["definition"])
    got = {p: "{} {}".format(*(x or "-" for x in (d.place(p).component, d.place(p).kind))) for p in item["place"]}
    assert got == item["place"]


@pytest.mark.parametrize("edit,wheres", [pytest.param(e["set"], e["finds"], id=f"{i['id']}-{n}") for i in SPEC["items"] for n, e in enumerate(i.get("edits") or [])])
def test_定義の欄の形(edit, wheres):
    text = yaml.safe_dump(change(SPEC["base"]["definition"], edit), allow_unicode=True)
    out = mod("stack").read_text(text, "定義")[1]
    assert sorted(f.where for f in out) == sorted(wheres), out


@pytest.mark.parametrize("row", [pytest.param(r, id=f"SD-UT-131-{r['lang']}") for r in ITEMS["SD-UT-131"]["numbers"]])
def test_番号の書き方(row):
    read = mod("stack")._Numbers(mod("definition").Component({"id": "a"}))
    assert (read.named(row["code"]), read.stated(row["code"])) == ({1} if row["source"] else set(), {1} if row["internal"] else set())


@pytest.mark.parametrize("item", having("held"))
def test_確定の対象(item):
    d = mod("definition").Definition(item["definition"])
    assert {p: d.held(p) for p in item["held"]} == item["held"]


# ---------------------------------------------------------------- JSON と読み手
def test_SD_UT_100_原本とJSONの食い違い(tmp_path):
    root = project(tmp_path)
    assert found(report(root)) == []
    text = (root / DEF).read_bytes()
    (root / DEF).write_bytes(text.replace(b"\n", b"\r\n"))
    assert found(report(root)) == []
    (root / DEF).write_bytes(text + "# 注記\n".encode())
    assert found(report(root)) == [["S1", JSON]]
    assert run(root, "compile").returncode == 0
    data = json.loads((root / JSON).read_text(encoding="utf-8"))
    data["components"][0]["files"]["source"].append("apps/api/src/test/**")
    (root / JSON).write_text(json.dumps(data), encoding="utf-8")
    assert found(report(root)) == [["S1", JSON]]
    (root / JSON).unlink()
    assert found(report(root)) == [["S1", JSON]]


def test_SD_UT_101_形の誤りがあればJSONを書かない(tmp_path):
    root = project(tmp_path, {"set": {"components.0.id": "API 1"}}, build=False)
    p = run(root, "compile")
    assert p.returncode == 1 and "S2" in p.stdout and not (root / JSON).exists()


READ = """import sys, pathlib
sys.path.insert(0, {tools!r})
from stacks import definition as D
try:
    d = D.load(pathlib.Path({root!r}))
except D.DefinitionError as e:
    print('止めた', e)
else:
    print('読めた', d.own, d.place({path!r}))
"""


def read(root, path="apps/api/src/main/app/Credit.java") -> str:
    """守りと同じ、標準の部品だけの Python（-S は追加の部品を見えなくする）で読む。"""
    p = subprocess.run([sys.executable, "-S", "-c", READ.format(tools=str(ROOT / "tools"), root=str(root), path=path)], capture_output=True, text=True)
    assert p.returncode == 0, p.stderr
    return p.stdout


def test_SD_UT_102_守りの読み手は同梱の定義に落ちずに止まる(tmp_path):
    root = project(tmp_path)
    assert read(root).startswith("読めた True") and "source" in read(root)
    made, text = (root / JSON).read_text(encoding="utf-8"), (root / DEF).read_text(encoding="utf-8")
    (root / JSON).write_text("{", encoding="utf-8")
    assert read(root).startswith("止めた")
    (root / JSON).write_text("[]", encoding="utf-8")
    assert read(root).startswith("止めた")
    (root / JSON).unlink()
    assert read(root).startswith("止めた") and "compile" in read(root)
    (root / JSON).write_text(made, encoding="utf-8")
    (root / DEF).write_text(text + "# 注記\n", encoding="utf-8")
    assert read(root).startswith("止めた")
    (root / DEF).unlink()
    assert read(root).startswith("止めた")
    (root / JSON).unlink()
    assert read(root, "src/app/a.py").startswith("読めた False")


def test_SD_UT_129_読めない写しと原本で止まる(tmp_path):
    root = project(tmp_path)
    made = json.loads((root / JSON).read_text(encoding="utf-8"))
    for data, says in (({**made, "schema": 2}, "同期"), ({**made, "components": [{"id": "w", "bundle": "no-such"}]}, "no-such")):
        (root / JSON).write_text(json.dumps(data), encoding="utf-8")
        assert read(root).startswith("止めた") and says in read(root)
    (root / JSON).write_bytes(b"\xff")
    assert read(root).startswith("止めた")
    (root / JSON).unlink()
    (root / DEF).unlink()
    (root / DEF).symlink_to("no-such.yaml")
    assert read(root).startswith("止めた")


def test_SD_UT_130_始まりの無い閉じ():
    assert "閉じて" in (mod("definition").glob_error("a}/b") or "")


def test_SD_UT_103_原本の名前の書き間違い(tmp_path):
    root = project(tmp_path, own=False)
    put(root, {DEF.replace(".yaml", ".yml"): "schema: 1\n"})
    p = run(root, "check")
    assert p.returncode == 2 and "build-definition.yaml" in p.stderr
    assert read(root).startswith("止めた")


# ---------------------------------------------------------------- 同梱の定義
def test_SD_UT_104_定義の無い案件は知らせるだけ(tmp_path):
    root = project(tmp_path, {"files": {"src/app/main.py": "", "src/app/main.go": "", "seeds/a.csv": "", "tests/unit/a/test_a.py": ""}}, own=False)
    r = report(root)
    assert found(r) == [["S3", "src/app/main.go"], ["S4", "seeds/a.csv"]]
    assert {f["level"] for f in r["findings"]} == {"notice"} and "作り方の定義が要る" in r["findings"][0]["message"]
    assert run(root, "check").returncode == 0


# 今の決め打ちと違う分けになる物（実物の案件で出た形）と理由。ここに無い違いは落とす
DIFFERENT = {
    "src/app/words.txt": "実装に数えていた。同梱の定義は言語のファイルだけを実装にし、ほかは知らせる",
    "src/web/.dockerignore": "同上",
    "src/app/.gitkeep": "中身の無い目印。実装に数えない",
    "src/app/main.go": "ほかの技術のファイル。作り方の定義が要る",
}
SAME = ["src/app/__init__.py", "src/app/domain/order.py", "src/pyproject.toml", "src/web/package.json", "src/web/package-lock.json",
        "src/web/internal/受注 一覧.tsx", "src/web/index.html", "src/web/shared/a.css", "src/web/vite.config.ts", "src/web/tsconfig.json",
        "src/web/shared/a.test.tsx", "tests/unit/order/test_a.py", "tests/unit/order/conftest.py", "tests/unit/order/data.json", "tests/steps/order/test_s.py",
        "tests/unit/internal/test_x.py", "tests/conftest.py", "tests/__init__.py", "conftest.py", "__init__.py", "tests/steps/.gitkeep", "tests/e2e/a/test_e.py",
        "tests/external/a/test_x.py", "tests/golden/a/b.txt", "tests/env/test_v.py", "tests/env/a/data.csv", "tests/shared.py", "tests/tools/test_t.py", "tests/web/test_w.py", "pyproject.toml", "uv.lock", "README.md", "docs/a.md", "db/schema.sql"]


def test_SD_UT_105_同梱の定義の分けは今の決め打ちと同じ(tmp_path):
    import loop_check
    import test_lock
    put(tmp_path, dict.fromkeys([*SAME, *DIFFERENT], ""))
    held, d = set(test_lock.lock_files(tmp_path)), mod("definition").bundled()
    off = []
    for f in [*SAME, *DIFFERENT]:
        kind = d.place(f).kind
        old = (loop_check._is_impl(f), f in held, f.startswith(test_lock.INTERNAL), f.rsplit("/", 1)[-1] in loop_check.DEPENDENCY_FILES)
        new = (kind == "source", d.held(f), kind == "internal", kind == "depends")
        off += [f] if old != new else []
    assert sorted(off) == sorted(DIFFERENT)
    assert [f for f in test_lock.contract_files(tmp_path) if d.place(f).kind not in ("test", "control")] == []


def test_SD_UT_106_同梱の定義は自分の検査を通る():
    stack, here = mod("stack"), sorted((ROOT / "tools/stacks").glob("*/build-definition.yaml"))
    assert here
    for p in here:
        data, out = stack.read(p, bundle=True)
        assert [f for f in out if f.level == "error"] == []
        assert json.loads(p.with_suffix(".json").read_text(encoding="utf-8")) == stack.compiled(data, p), "作り直す: uv run python tools/stacks/stack.py compile --bundled"


# ---------------------------------------------------------------- 走らせ方
def test_SD_UT_107_1万ファイルの時間(tmp_path):
    body = "class A { int a; }\n" * 200        # 1 本 4 KB ほど
    project(tmp_path, {"files": {f"apps/api/src/{'main' if n % 2 else 'test/java'}/p{n % 97}/C{n}.java": body for n in range(10_000)}})
    start = time.monotonic()
    r = report(tmp_path)
    took = time.monotonic() - start
    assert found(r) == [] and sum(r["counts"]["api"].values()) > 10_000
    assert took < 20, f"{took:.1f} 秒"


def test_SD_UT_108_同じ欄の2度書き(tmp_path):
    root = project(tmp_path)
    text = (root / DEF).read_text(encoding="utf-8")
    (root / DEF).write_text(text.replace("  roots:", "  id: other\n  roots:", 1), encoding="utf-8")
    r = report(root)
    assert found(r) == [["S2", DEF]] and "2 度" in r["findings"][0]["message"]


def test_SD_UT_109_終了コードと読める文(tmp_path):
    good = project(tmp_path / "good")
    assert run(good, "check").returncode == 0
    put(good, {"apps/api/memo.txt": ""})
    p = run(good, "check")
    assert p.returncode == 1 and "S3" in p.stdout
    plain = tmp_path / "plain"
    put(plain, {"a": ""})
    broken = project(tmp_path / "broken", {"files": {DEF: "components: [\n"}}, build=False)
    lists = project(tmp_path / "list", {"files": {DEF: "- a\n"}}, build=False)
    locks = project(tmp_path / "locks", {"files": {"docs/00-project/test-locks/a.json": "{"}})
    for root in (plain, broken, lists, locks):
        p = run(root, "check")
        assert p.returncode == 2 and p.stderr.strip() and "Traceback" not in p.stderr, (root.name, p)


@pytest.mark.parametrize("rel,text", [(DEF, b"schema: 1 # \xff"), ("docs/02-design/05-modules/modules.yaml", "items: ["),
                                      ("specs/unit/a.yaml", "items: ["), (".harness/lock.yaml", "files: [")], ids=lambda x: x if isinstance(x, str) and "/" in x else "")
def test_SD_UT_123_読めない物は止まる(rel, text, tmp_path):
    root = project(tmp_path)
    put(root, {rel: text})
    p = run(root, "check")
    assert p.returncode == 2 and p.stderr.strip() and "Traceback" not in p.stderr, p


def core_files(words: dict) -> list[pathlib.Path]:
    return sorted({p for g in words["core"] for p in ROOT.glob(g)})


@pytest.mark.listing
def test_SD_UT_110_中核に言語の語が無い():
    words = yaml.safe_load(WORDS.read_text(encoding="utf-8"))
    shape = re.compile("|".join(rf"(?<![A-Za-z0-9_]){re.escape(w)}(?![A-Za-z0-9_])" if w[0].isalnum() and w[-1].isalnum() else
                                rf"{re.escape(w)}(?![A-Za-z0-9_])" for w in words["words"]), re.I)
    files, used, bad = core_files(words), collections.Counter(), []
    assert len(files) >= 2
    for p in files:
        rel = p.relative_to(ROOT).as_posix()
        for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1):
            left = line
            for i, a in enumerate(words["allow"]):
                if a["file"] == rel and a["has"] in line:
                    used[i] += 1
                    left = ""
            if m := shape.search(left):
                bad.append(f"{rel}:{n} {m[0]}: {line.strip()}")
    assert bad == []
    assert [a for i, a in enumerate(words["allow"]) if used[i] != 1 or not a["why"].strip()] == [], "当たらない・2 行に当たる・理由の無い許し"
    assert len(words["allow"]) <= words["limit"]


@pytest.mark.listing
def test_SD_UT_111_配る一番上のフォルダはどれも置き場所の一覧にある():
    d, D = mod("definition").bundled(), mod("definition")
    roots = {r.split("/")[0] for c in d.components for r in c.roots}
    given = {p.name for p in ROOT.iterdir() if p.is_dir() and p.name not in (".git", ".venv", "out", ".pytest_cache", ".ruff_cache", "__pycache__", "node_modules")}
    if (ROOT.parent / "harness.yaml").is_file():       # 案件では、案件が足したフォルダがあってよい
        assert sorted(given - roots - {x.split("/")[0] for x in D.HARNESS_PLACES}) == []


@pytest.mark.listing
def test_SD_UT_112_手引きの頁に欄と符号と分類が全部ある():
    page = ROOT.parent / "docs/stack-definition.md"
    if not page.is_file():
        pytest.skip("手引きは汎用版のリポジトリだけにある")
    text, stack, D = page.read_text(encoding="utf-8"), mod("stack"), mod("definition")
    assert stack.field_table() in text, "欄の表を作り直して貼る: uv run python tools/stacks/stack.py fields"
    assert stack.class_table() in text and set(D.WRITERS) == set(D.CLASSES)
    example = text.split("```yaml\n", 1)[1].split("```", 1)[0]
    assert stack.read_text(example, "手引きの例")[1] == []
    assert [n for n in stack.CODES if f"`{n}`" not in text] == []
    assert [p for p in D.HELD_PLACES if f"`{p}`" not in text] == []


@pytest.mark.listing
def test_SD_UT_160_手引きの後で変えるとき():
    page = ROOT.parent / "docs/stack-definition.md"
    if not page.is_file():
        pytest.skip("手引きは汎用版のリポジトリだけにある")
    part = page.read_text(encoding="utf-8").split("## 後で変えるとき", 1)[1].split("\n## ", 1)[0]
    assert all(x in part for x in ("任意", "`schema`", "`id`", "`python-api`", "`react-web`"))


def test_SD_UT_113_classify(tmp_path):
    p = run(project(tmp_path), "classify", "apps/api/src/main/New.java", "apps/api/x", "docs/a.md")
    assert p.returncode == 0
    assert [x.split("\t") for x in p.stdout.splitlines()] == [["apps/api/src/main/New.java", "api", "source"], ["apps/api/x", "api", "-"], ["docs/a.md", "-", "-"]]


def test_SD_UT_114_UTF8でない名前(tmp_path):
    root = project(tmp_path)
    try:
        (pathlib.Path(os.fsdecode(os.fsencode(root / "apps/api") + b"/\xff.txt"))).write_text("a")
    except OSError:
        pytest.skip("この OS は UTF-8 でない名前を作れない")
    p = run(root, "check")
    assert p.returncode == 1 and "S3" in p.stdout and "Traceback" not in p.stderr
    assert len(report(root)["findings"]) == 1


def commit(root: pathlib.Path) -> None:
    for a in (["add", "-A"], ["-c", "user.name=t", "-c", "user.email=t@example.invalid", "commit", "-q", "-m", "x"]):
        subprocess.run(["git", "-C", str(root), *a], check=True)


def test_SD_UT_115_分け直しで実装と契約の試験から外れたファイル(tmp_path):
    root = project(tmp_path / "own")
    commit(root)
    base = change(SPEC["base"]["definition"], {"components.0.files.other": [{"glob": "apps/api/src/main/batch/**", "reason": "x"}],
                                               "components.0.files.test": ["apps/api/src/test/java/**", "!**/Credit*", "!**/*DetailTest.java"],
                                               "components.0.files.internal": ["apps/api/src/test/java/**/Credit*"]})
    put(root, {DEF: yaml.safe_dump(base, allow_unicode=True), "apps/api/src/main/batch/新 しい.java": "a"})
    assert run(root, "compile").returncode == 0
    p = run(root, "moved", "--base", "HEAD")
    assert p.returncode == 0, p.stderr
    assert [x.split("\t") for x in p.stdout.splitlines()] == [
        ["apps/api/src/main/batch/新 しい.java", "api source", "api other"],
        ["apps/api/src/test/java/app/CreditTest.java", "api test", "api internal"],
        ["（定義）api の test", "apps/api/src/test/java/** !**/*DetailTest.java", "apps/api/src/test/java/** !**/Credit* !**/*DetailTest.java"],
        ["（定義）api の internal", "apps/api/src/test/java/**/*DetailTest.java", "apps/api/src/test/java/**/Credit*"],
        ["（定義）api の other", "apps/api/README.md", "apps/api/src/main/batch/**"]]
    assert run(root, "moved", "--base", "nothing").returncode == 2
    first = project(tmp_path / "first", {"files": {"src/app/a.py": ""}}, own=False)      # 元に定義が無い
    commit(first)
    one = {"schema": 1, "components": [{"id": "b", "bundle": "react-web", "stack": ["TS-01"]}], "outside": [{"glob": "src/app/**", "reason": "x"}]}
    put(first, {DEF: yaml.safe_dump(one)})
    assert run(first, "compile").returncode == 0
    assert run(first, "moved", "--base", "HEAD").stdout.splitlines() == ["src/app/a.py\tpython-api source\t- -"]


def test_SD_UT_157_分け直しで見落とさない(tmp_path):
    here = {DEF: yaml.safe_dump(SPEC["base"]["definition"], allow_unicode=True)}
    control = "apps/api/src/test/resources/junit-platform.properties"
    root = project(tmp_path, {"files": {control: "a"}})
    commit(root)

    def rows(edits: dict) -> list[list[str]]:
        put(root, {DEF: yaml.safe_dump(change(SPEC["base"]["definition"], edits), allow_unicode=True)})
        assert run(root, "compile").returncode == 0
        return [x.split("\t") for x in run(root, "moved", "--base", "HEAD").stdout.splitlines()]

    assert rows({}) == []
    assert rows({"components.0.files.control": None, "components.0.files.other.1": {"glob": control, "reason": "設定"}}) == [
        [control, "api control", "api other"], ["（定義）api の control", control, "-"], ["（定義）api の other", "apps/api/README.md", f"apps/api/README.md {control}"]]
    assert rows({"components.0.files.generated": [{"glob": "apps/api/gen/**", "reason": "道具"}]}) == [["（定義）api の generated", "-", "apps/api/gen/**"]]
    assert rows({"components.0.roots.1": "b", "components.0.files.test.2": "!**/New*"}) == [
        ["（定義）api の根", "apps/api", "apps/api b"],
        ["（定義）api の test", "apps/api/src/test/java/** !**/*DetailTest.java", "apps/api/src/test/java/** !**/*DetailTest.java !**/New*"]]
    assert rows({"components.0.id": "back", "components.0.entry": None, "components.0.results": None, "components.0.red": None, "components.0.alive": None,
                 "components.0.absent": dict.fromkeys(("setup", "build", "test", "lint", "start", "screens"), "x")})[-1] == ["（定義）部品 api", "ある", "無い"]
    old, new = "apps/api/src/test/java/app/CreditTest.java", "apps/api/detail/CreditTest.java"
    put(root, {new: (root / old).read_text(encoding="utf-8")})
    put(root, {old: None, "apps/api/src/main/app/Credit.java": None})
    assert rows({"components.0.files.internal.1": "apps/api/detail/**"})[0] == [old, "api test", "消えた"]      # 実装が消えるのは普通なので言わない
    put(root, here)


def moves(root: pathlib.Path, definition: dict) -> list[list[str]]:
    """base の定義を commit した案件に definition を置いて、moved の行を返す。"""
    put(root, {DEF: yaml.safe_dump(definition, allow_unicode=True)})
    p = run(root, "compile")
    assert p.returncode == 0, p.stdout
    p = run(root, "moved", "--base", "HEAD")
    assert p.returncode == 0, p.stderr
    return [x.split("\t") for x in p.stdout.splitlines()]


def test_SD_UT_179_消えた走り方のファイル(tmp_path):
    control = "apps/api/src/test/resources/junit-platform.properties"
    root = project(tmp_path, {"files": {control: "a"}})
    commit(root)
    put(root, {control: None})
    assert moves(root, SPEC["base"]["definition"]) == [[control, "api control", "消えた"]]


# 欄 → 今の定義と違う値。欄の一覧（FIELDS）から、ここに無い欄が見つかれば落ちる
OTHER_VALUES = {
    "stack": ["TS-02"], "roots": ["apps/api", "b"], "entry.setup": None, "entry.build": None, "entry.lint": None, "entry.start": None, "entry.test": None,
    "entry.programs": "script/gn/api/test",
    "red.skeleton": False, "red.marker": "NOT_YET", "red.isolate": True, "alive.url": "http://127.0.0.1:8081/health", "alive.expect": 204,
    "env.tools": [{"name": "java", "version": "24"}], "env.pass": ["JAVA_HOME"], "env.services": "docker/a.yaml", "dependency_commands": ["mvn versions:use"],
    "screens": {"shared": "apps/api/src/main/shared"}, "unit_id": r"CASE-(\d+)", "timeout": 5, "absent": {"screens": "画面は別の部品"}}
NOT_ALONE = {"id", "bundle", "files", "entry", "entry.db_reset", "entry.seed", "results", "results.unit", "red", "alive", "alive.exit", "env",      # 別の欄か、別の試験で見る
             "screens.shared", "screens.internal", "screens.external"}


def test_SD_UT_183_どの欄の差も出す(tmp_path):
    stack, base = mod("stack"), SPEC["base"]["definition"]
    fields = set(stack.FIELDS) - set(stack.TOP)
    assert fields == set(OTHER_VALUES) | NOT_ALONE
    root = project(tmp_path, {"files": {"docker/a.yaml": "services: {}", "apps/api/src/gen/a": ""}})
    commit(root)
    silent = []
    for field, value in OTHER_VALUES.items():
        edits = {f"components.0.{field}": value}
        if field.startswith("entry.") and value is None:      # 入口を消すなら、要らなくなる欄も消して理由を書く
            name = field.split(".")[1]
            edits[f"components.0.absent.{name}"] = "無い"
            edits |= {"test": {"components.0.results": None, "components.0.red": None}, "start": {"components.0.alive": None}}.get(name, {})
        if field == "env.services":
            edits["components.0.absent.db_reset"] = "x"
        if field == "screens":
            edits["components.0.absent"] = None
        silent += [field] if not any(r[0].startswith(f"（定義）api の {field}") or field == "roots" and r[0] == "（定義）api の根" for r in moves(root, change(base, edits))) else []
    assert silent == []
    ends = change(base, {"components.0.alive": {"exit": 0}})
    assert ["（定義）api の alive.exit", "-", "0"] in moves(root, ends)
    seed = change(base, {"components.0.entry.seed": "script/gn/api/seed", "components.0.env.services": "docker/a.yaml", "components.0.absent.db_reset": "x"})
    put(root, {"script/gn/api/seed": "#!/bin/sh"})
    assert ["（定義）api の entry.seed", "-", "script/gn/api/seed"] in moves(root, seed)
    outside = moves(root, change(base, {"outside": [{"glob": "seeds/**", "reason": "見本"}], "own_ddl": {"glob": "apps/api/src/gen/a", "reason": "別の DB"}}))
    assert [r[0] for r in outside] == ["（定義）outside", "（定義）own_ddl"] and "seeds/**" in outside[0][2] and outside[0][1] == "-"
    more = change(base, {"components.1": {**copy.deepcopy(base["components"][0]), "id": "b", "roots": ["apps/api/src/test/next"], "entry": {"test": "script/gn/b/test"},
                                          "files": {"internal": ["apps/api/src/test/next/**"], "test": ["apps/api/src/test/next/t/**"]}, "alive": None,
                                          "absent": dict.fromkeys(("setup", "build", "lint", "start", "screens"), "x")}})
    del more["components"][1]["alive"]
    got = moves(root, more)
    assert got[0] == ["（定義）部品 b", "無い", "ある"] and ["（定義）b の internal", "-", "apps/api/src/test/next/**"] in got


def test_SD_UT_182_同梱の道具で走らない試験(tmp_path):
    files = {"src/web/shared/a.ts": "", "src/app/a.py": "", "tests/unit/a/test_a.py": "def test_UT_001_x(): pass", "tests/A.cs": "void UT_002() {}",
             "tests/a.test.ts": "it('UT-003 x', f)", "tests/web/calc.mjs": "export const a = 1", "tests/unit/a/rows.json": '{"id": "UT-001"}'}
    r = report(project(tmp_path, {"files": files}, own=False))
    assert found(r) == [["S3", "tests/A.cs"], ["S3", "tests/a.test.ts"]]
    assert {f["level"] for f in r["findings"]} == {"notice"} and all("作り方の定義が要る" in f["message"] for f in r["findings"])


def test_SD_UT_171_同梱の部品の空のfiles():
    text = "schema: 1\ncomponents:\n  - {id: web, bundle: react-web, stack: [TS-01], files: }\n"
    assert [f.where for f in mod("stack").read_text(text, "定義")[1]] == ["components.web.files"]


def test_SD_UT_172_元の版の同梱の定義(tmp_path):
    bundle = "tools/stacks/python-react/build-definition.json"
    old = json.loads((ROOT / bundle).read_text(encoding="utf-8"))
    old["components"][1]["files"]["source"] = ["src/web/**"]
    own = {"schema": 1, "components": [{"id": "web", "bundle": "react-web", "stack": ["TS-01"]}]}
    for name, definition in (("none", None), ("own", own)):
        root = project(tmp_path / name, {"files": {bundle: json.dumps(old), "src/web/a.scss": ""}}, own=False)
        if definition:
            put(root, {DEF: yaml.safe_dump(definition)})
            assert run(root, "compile").returncode == 0
        commit(root)
        got = [x.split("\t") for x in run(root, "moved", "--base", "HEAD").stdout.splitlines()]
        who = "web" if definition else "react-web"
        assert got[0] == ["src/web/a.scss", f"{who} source", f"{who} -"]
        assert [x[0] for x in got[1:]] == (["（定義）web の source"] if definition else [])


def test_SD_UT_155_実行の印(tmp_path):
    root = project(tmp_path)
    (root / "script/gn/api/lint").chmod(0o644)
    assert found(report(root)) == [["S2", "script/gn/api/lint"]]


def test_SD_UT_156_jsonの終了コード(tmp_path):
    root = project(tmp_path, {"files": {"apps/api/memo.txt": ""}})
    assert run(root, "check", "--json").returncode == 1
    put(root, {"apps/api/memo.txt": None, "docker/a.java": ""})
    p = run(root, "check", "--json")
    assert p.returncode == 0 and json.loads(p.stdout)["findings"]


# どの道具にもある環境変数（汎用版の内部の語でない）。EXTERNAL_IF_MODE は案件のアプリが外の相手を切り替える値で、実装が読んでよい
COMMON = re.compile(r"(GITHUB|XDG|CLAUDE|GH)_\w+|EXTERNAL_IF_MODE|HOME|NODE_OPTIONS|USERPROFILE|PYTHONPATH|SOFFICE|NEEDS|LIMITS|PATH")


@pytest.mark.listing
def test_SD_UT_158_内部の名前の一覧():
    read = re.compile(r"environ(?:\.get\(|\[|\.setdefault\()\s*[\"']([A-Z][A-Z0-9_]+)")
    files = [p for d in ("tools", ".claude/hooks") for p in (ROOT / d).rglob("*.py")]
    used = {n for p in files for n in read.findall(p.read_text(encoding="utf-8"))}
    names = {n for n in used if not COMMON.fullmatch(n)}
    assert len(names) >= 5 and sorted(names - set(mod("stack").INNER_NAMES)) == []


def test_SD_UT_159_形の番号の案内(monkeypatch):
    D, stack = mod("definition"), mod("stack")
    monkeypatch.setattr(D, "SCHEMA", 5)
    monkeypatch.setattr(D, "bundles", dict)                   # 今ある同梱の定義は、先の形ではない
    for version, says, never in ((4, "後で変えるとき", "同期"), (6, "同期", "後で変えるとき")):
        with pytest.raises(D.DefinitionError) as e:
            D.parse(json.dumps({"schema": version, "components": []}), "写し")
        message = stack.read_text(f"schema: {version}\ncomponents: []\n", "定義")[1][0].message
        for text in (str(e.value), message):
            assert says in text and never not in text


def test_SD_UT_124_比べる元の定義に誤りがある(tmp_path):
    root = project(tmp_path, {"set": {"components.0.roots": ["docs/x"]}})
    commit(root)
    put(root, {DEF: yaml.safe_dump(SPEC["base"]["definition"], allow_unicode=True)})
    assert run(root, "compile").returncode == 0
    p = run(root, "moved", "--base", "HEAD")
    assert p.returncode == 2 and "components.api.roots" in p.stderr and "Traceback" not in p.stderr


def test_SD_UT_116_同梱の定義の版は今のCIと同じ():
    ci = (ROOT / ".github/workflows/ci.yml").read_text(encoding="utf-8")
    d = mod("definition").bundled()
    nodes = {t["version"] for c in d.components for t in c.data["env"]["tools"] if t["name"] == "node"}
    assert len(nodes) == 1
    (major,) = nodes
    assert {v.split(".")[0] for v in re.findall(r"node-version: \"?([\d.]+)", ci)} == {major}
    services = [c.data["env"]["services"] for c in d.components if "services" in c.data["env"]]
    text = "".join((ROOT / s).read_text(encoding="utf-8") for s in services)
    assert re.findall(r"image: (postgres:\S+)", text) == re.findall(r"image: (postgres:\S+)", ci)[:1]


def test_SD_UT_117_入れ子のリポジトリ(tmp_path):
    root = project(tmp_path, {"files": {"apps/api/src/main/app/Sub/a.java": "", "other/sub/a": ""}})
    for place in ("apps/api/src/main/app/Sub", "other/sub"):
        subprocess.run(["git", "init", "-q", str(root / place)], check=True)
        commit(root / place)
    want = [["S3", "apps/api/src/main/app/Sub"], ["S4", "other/sub"]]
    assert found(report(root)) == want
    subprocess.run(["git", "-C", str(root), "-c", "advice.addEmbeddedRepo=false", "add", "-A"], check=True)     # サブモジュールと同じ形で Git に入る
    assert found(report(root)) == want


def test_SD_UT_118_定義の置き場所は目録にある(tmp_path):
    import spec_check
    root = project(tmp_path, {"files": {"project.yaml": "project: {name: x}\n", "docs/documents.yaml": (ROOT / "docs/documents.yaml").read_text(encoding="utf-8")}})
    rep = spec_check.Report()
    spec_check.check_meta(spec_check.Repo(root, rep), rep)
    assert "build-definition" not in repr(vars(rep))


def test_SD_UT_119_適合の件の一覧():
    data = yaml.safe_load((ROOT / "tools/stacks/conform-cases.yaml").read_text(encoding="utf-8"))
    rows, guards = data["cases"], data["guards"]
    assert len({r["id"] for r in rows}) == len(rows) >= 40
    for r in rows:
        assert set(r) <= {"id", "title", "do", "want", "by", "tags", "where", "why"} and r["title"] and r["do"], r
        assert r["want"] in ("通す", "止める", "見ない") and r["where"] in ("案件", "汎用版"), r
        assert bool(r.get("by")) == (r["want"] == "止める") and set(r.get("by") or []) <= set(guards), r
        assert r["want"] != "見ない" or r.get("why"), r
    tags = collections.Counter(t for r in rows for t in r.get("tags") or [])
    assert set(tags) == set(data["tags"]) and {"2 つ目の機能", "部品 2 つ", "まとめて凍結", "重い違反", "中の違反", "シナリオ"} <= set(tags)
    assert {r["want"] for r in rows if "2 つ目の機能" in r.get("tags", [])} >= {"通す", "止める"}


def test_仕様の行に試験がある():
    text = pathlib.Path(__file__).read_text(encoding="utf-8")
    table = {p.id for p in having("globs", "case", "place", "edits", "numbers", "held")} | {"SD-UT-09"}
    assert len(ITEMS) == len(SPEC["items"])
    assert [i for i in ITEMS if i not in table and f"test_{i.replace('-', '_')}_" not in text] == []


# ---------------------------------------------------------------- 画面を自分で定義した案件の、共有の部品の UT（spec_check の U1・U2）
def shared_case(tmp_path, units: str, screens=True):
    import spec_check
    own = {"screens": {"shared": "apps/front/src/shared"}, "absent": {}} if screens else {"absent": {"screens": "既存の画面を使う"}}
    at = tmp_path / "docs/02-design/00-architecture"
    at.mkdir(parents=True)
    d = {"schema": 1, "components": [{"id": "front", "roots": ["apps/front"], "files": {"source": ["apps/front/src/**/*.ts"]}, **own}]}
    (at / "build-definition.yaml").write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    (at / "build-definition.json").write_text(json.dumps(mod("stack").compiled(d, at / "build-definition.yaml"), ensure_ascii=False), encoding="utf-8")
    (tmp_path / "docs/02-design/02-screens").mkdir()
    (tmp_path / "docs/02-design/02-screens/ui-parts.yaml").write_text(
        "patterns: [{id: PT-01, name: 一覧}]\nparts: [{id: PA-07, name: 金額の欄}]\nmessages: [{id: MSG-C01, text: x}]\n", encoding="utf-8")
    (tmp_path / "specs/unit").mkdir(parents=True)
    (tmp_path / "specs/unit/a.yaml").write_text("items:\n" + units, encoding="utf-8")
    rep = spec_check.Report()
    repo = spec_check.Repo(tmp_path, rep)
    before = len(rep.items)
    spec_check.check_unit_spec(repo, rep)
    return [(i["level"], i["code"], i["msg"]) for i in rep.items[before:]]


@pytest.mark.parametrize("src", ["PA-07", "MSG-C01", "PT-01"])
def test_単体テストの出どころに_共通部品と共通メッセージを書ける(tmp_path, src):
    assert shared_case(tmp_path, f"  - {{id: UT-001, from: {src}, expected: a}}\n") == []


def test_無い共通部品を出どころにしたら_U2(tmp_path):
    assert [r[:2] for r in shared_case(tmp_path, "  - {id: UT-001, from: PA-07, expected: a}\n  - {id: UT-002, from: PA-99, expected: a}\n")] == [("error", "U2")]


def test_画面を自分で定義した案件で_共有の部品の_UT_が_1_件も無ければ知らせる(tmp_path):
    (row,) = shared_case(tmp_path, "  - {id: UT-001, name: 受注の合計, expected: a}\n")
    assert row[:2] == ("warn", "U1") and "front" in row[2] and "共有の部品" in row[2]


def test_既存の画面を使う案件には_共有の部品の_UT_を求めない(tmp_path):
    assert shared_case(tmp_path, "  - {id: UT-001, name: 受注の合計, expected: a}\n", screens=False) == []


def test_画面の部品を探す時_使えない定義だけを受け止める(tmp_path, monkeypatch):
    import own_definition
    import spec_check
    at = tmp_path / "docs/02-design/00-architecture"
    at.mkdir(parents=True)
    (at / "build-definition.yaml").write_text("schema: 1\n", encoding="utf-8")          # 写しの無い定義
    assert spec_check.own_screens(tmp_path) == []

    def short(root):
        raise MemoryError("足りない")
    monkeypatch.setattr(own_definition, "own", short)
    with pytest.raises(MemoryError):
        spec_check.own_screens(tmp_path)

