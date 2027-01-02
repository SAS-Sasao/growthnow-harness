"""red_check — 実装より先に書いたテストを流し、赤になった理由をテストごとに分ける。

  uv run python tools/red_check.py [対象 ...]           # 対象は pytest の書き方（ファイル・ディレクトリ・ファイル::テスト）。
                                                        # 無ければ tests/unit と tests/steps（tests/unit/internal は除く）
                                                        # 作り方の定義のある案件は、部品の試験のファイルかフォルダも書ける。無ければ、まだ確定していない試験
  uv run python tools/red_check.py tests/unit/test_x.py -k "UT_001 or UT_007"   # 改訂: 変わったテストに絞る
  uv run python tools/red_check.py <対象> --allow docs/00-project/runs/<実行の記録>.yaml
  uv run python tools/red_check.py <対象> --json
  uv run python tools/red_check.py <対象> --trailer     # 最後に赤の記録の行（Red-Check: …）。テストのコミットの本文に写す（loop_check の DL4）

分け:
- 未実装        足りないモジュール・関数・メソッドの名前が設計（modules.yaml の名前とクラス・単体テスト仕様の target.function）と合う
                （属性は、読んだ物が src/ の物のときだけ）・NotImplementedError（src/ の中で）・期待の値と違う・対象のコード（src/）が例外を上げた
- テストの誤り  NameError・打ち間違い・ステップ定義の抜け・fixture や構文の誤り・skip・xfail・収集のエラー・
                集めた後に外された・テストの側の例外・足りない名前が設計と何も合わない
- 未確認        足りない名前の一部だけが設計と合う（設計に無い関数名・メソッド名・モジュール名・パッケージ名）・
                src/ の物でない物（dict・テストの中の Fake・None）で設計の名前の属性を読んだ。人が確かめる
- 通る          実装の前から通る（何も確かめていない疑い）

import のパッケージ名（一番上の名前）は src/ にあるもの。src/ がまだ空なら app
（別の名前は pyproject.toml の [tool.red_check] package）。
作り方の定義（build-definition.yaml）で案件が自分で書いた部品の試験は、部品の入口で走らせ、落ちた知らせに未実装の印（red.marker）があるときだけ
未実装とする（tools/stacks/red.py）。その部品を外から叩くシナリオも、印が文に無い「期待の値と違う」は未確認とする。
許す一覧（--allow の YAML の red_allow: [{test, reason}]）で許せるのは「通る」と「未確認」で、reason が空の行は数えない。
終了コード: 0 = テストの誤り 0・許していない「通る」「未確認」0・対象 1 件以上 / 1 = それ以外 / 2 = 走らせられない。
分けは例外の種類と名前からの推定なので、合わないと思ったら出力の理由を読んで人が判断する。
シナリオの手順の定義の抜けは全部の手順で見るが、ほかの誤りは最初の失敗より後ろのものが見えない（実装の段で出る）。
"""
from __future__ import annotations

import argparse
import ast
import difflib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import tomllib

import test_lock
from stacks import rows as red_rows
from stacks.rows import ALLOWED, BROKEN, GREEN, MISSING, UNSURE, read_allow, to_markdown

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
DIRS = ("tests/unit", "tests/steps")
INTERNAL = "tests/unit/internal"
TIMEOUT = 360
PACKAGE = "app"


# ---------------------------------------------------------------- pytest の中で動く部分（-p red_check）
_DATA: dict = {"tests": {}, "collect": [], "collected": []}
_CWD = os.getcwd() + os.sep      # pytest は案件の根で起きる。テストが chdir しても変わらないように先に持つ


def _short(text: str) -> str:
    """案件の根の絶対パスを消してから切る（表は PR や実行の記録に貼る）。"""
    return text.replace(_CWD, "")[:300]


def _attr_origin(obj) -> str | None:
    """AttributeError の obj を定義しているファイル。"""
    if obj is None:
        return None
    mod = obj if hasattr(obj, "__file__") else sys.modules.get(getattr(obj, "__module__", None) or type(obj).__module__)
    return getattr(mod, "__file__", None) or next(iter(getattr(mod, "__path__", [])), None)  # __init__.py の無いパッケージ


def _facts(exc: BaseException) -> dict:
    frames, tb = [], exc.__traceback__
    while tb is not None:
        frames.append([tb.tb_frame.f_code.co_filename, tb.tb_lineno])
        tb = tb.tb_next
    is_attr = isinstance(exc, AttributeError)
    return {"type": type(exc).__name__, "mro": [c.__name__ for c in type(exc).__mro__], "msg": _short(str(exc)),
            "name": getattr(exc, "name", None) if isinstance(exc, (ImportError, AttributeError, NameError)) else None,
            "name_from": getattr(exc, "name_from", None), "argname": getattr(exc, "argname", None),
            "origin": _attr_origin(getattr(exc, "obj", None)) if is_attr else None,
            "marked": any(m in str(exc) for m in json.loads(os.environ.get("RED_CHECK_MARKS") or "[]")),      # 文は後で切るので、ここで見る
            "frames": frames}


def pytest_itemcollected(item):
    _DATA["collected"].append(item.nodeid)
    _DATA["tests"][item.nodeid] = {"outcome": None}


def _outside_k(item) -> bool:
    """-k に当たらないテストか（pytest の -k と同じ当て方。版は pyproject.toml で固定している）。"""
    kexpr = item.config.option.keyword.lstrip()
    if not kexpr:
        return False
    from _pytest.mark import KeywordMatcher
    from _pytest.mark.expression import Expression
    return not Expression.compile(kexpr).evaluate(KeywordMatcher.from_item(item))


def pytest_deselected(items):
    for i in items:
        if _outside_k(i):                     # -k で絞った分は対象にしない
            _DATA["tests"].pop(i.nodeid, None)
        elif i.nodeid in _DATA["tests"]:      # それ以外で外された分は、黙って消さない
            _DATA["tests"][i.nodeid]["deselected"] = True


def pytest_runtest_logstart(nodeid):
    path = os.environ.get("RED_CHECK_REPORT")
    if path:                                  # 時間切れのときに、止まっていたテストを言えるようにする
        pathlib.Path(path + ".now").write_text(nodeid, encoding="utf-8")


def pytest_collection_finish(session):
    """走らせる前に、シナリオの全部の手順に定義があるかを見る（最初の失敗より後ろの抜けは、走らせても出ない）。"""
    try:
        from pytest_bdd.scenario import find_fixturedefs_for_step, scenario_wrapper_template_registry as scenarios_of
    except ModuleNotFoundError:
        return
    for item in session.items:
        func = getattr(item, "function", None)
        template = scenarios_of.get(func) if func else None
        if template is None:
            continue
        spec = getattr(item, "callspec", None)
        steps = template.render(spec.params.get("_pytest_bdd_example", {}) if spec else {}).steps
        _DATA["tests"].setdefault(item.nodeid, {"outcome": None})["nostep"] = [
            x.name for x in steps if not any(find_fixturedefs_for_step(x, item.session._fixturemanager, item))]


def pytest_collectreport(report):
    if report.failed or report.skipped:
        text = str(report.longrepr)
        lines = [x[1:].strip() for x in text.splitlines() if x.startswith("E ")] or text.strip().splitlines()[-1:]
        lines = [x for x in lines if x.strip("^ ~")]
        _DATA["collect"].append([report.nodeid, "ファイルごと skip" if report.skipped else _short(" / ".join(lines[-2:]))])


def pytest_runtest_makereport(item, call):
    t = _DATA["tests"].setdefault(item.nodeid, {"outcome": None})
    if call.excinfo is None:
        if call.when == "call":
            xfail = item.get_closest_marker("xfail") is not None
            t["outcome"] = t["outcome"] or ("xpass" if xfail else "passed")
        return
    if t["outcome"] not in (None, "passed"):     # 最初の失敗を理由にする
        return
    name = call.excinfo.typename
    if name == "XFailed" or (item.get_closest_marker("xfail") is not None and name != "Skipped"):
        t["outcome"] = "xfail"
    elif name == "Skipped":
        t["outcome"] = "skip"
    else:
        t.update(outcome="failed", when=call.when, exc=_facts(call.excinfo.value))


def pytest_sessionfinish(session):
    path = os.environ.get("RED_CHECK_REPORT")
    if path:
        pathlib.Path(path).write_text(json.dumps(_DATA, ensure_ascii=False), encoding="utf-8")


# ---------------------------------------------------------------- 分ける
def targets(root: pathlib.Path) -> dict[str, set[str]]:
    """対象の側の名前。symbols = 足りないと言える名前、paths = import の道筋に出てよい名前、tops = パッケージ名。"""
    modules, classes, functions, layers = set(), set(), set(), set()
    try:
        import spec_check
        repo = spec_check.Repo(root, spec_check.Report())
        for m in (repo.design.get("modules.yaml") or {}).get("items") or []:
            modules.add(str(m.get("name") or ""))
            layers.add(str(m.get("layer") or ""))
            classes.update(str(c.get("name") or "") for c in m.get("classes") or [] if isinstance(c, dict))
        for _, u in repo.units:      # target.function は「クラス.メソッド」の形もある
            functions.update(str((u.get("target") or {}).get("function") or "").split("."))
    except Exception as e:  # 原本が読めなくても src/ の名前だけで分ける
        print(f"red_check: 設計の名前を読めない（{e}）", file=sys.stderr)
    src, top = set(), set()
    base = root / "src"
    for p in base.rglob("*") if base.is_dir() else []:
        if p.suffix == ".py" or (p.is_dir() and p.name != "__pycache__" and not p.name.endswith(".egg-info")):
            src.add(p.stem)
            if p.parent == base:
                top.add(p.stem)
    conf, package = root / "pyproject.toml", PACKAGE
    if conf.is_file():
        package = tomllib.loads(conf.read_text(encoding="utf-8")).get("tool", {}).get("red_check", {}).get("package") or PACKAGE
    snake = {re.sub(r"(?<=[a-z0-9])(?=[A-Z])", "_", c).lower() for c in classes}     # CreditCheck → credit_check.py
    return {"symbols": (modules | classes | functions) - {""}, "paths": (modules | layers | snake | src) - {"", "__init__"},
            "tops": (top - {"__init__"}) or {package}}


def rel_of(root: pathlib.Path, path: str | None) -> str | None:
    """案件の中のファイルなら相対パス（入れたライブラリは外）。"""
    if not path:
        return None
    try:
        rel = pathlib.Path(path).resolve().relative_to(root)
    except ValueError:
        return None
    return None if {"site-packages", ".venv"} & set(rel.parts) else rel.as_posix()


def node_at(path: pathlib.Path, line: int, types) -> ast.AST | None:
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (OSError, SyntaxError, UnicodeDecodeError):
        return None
    return next((n for n in ast.walk(tree) if isinstance(n, types) and n.lineno <= line <= (n.end_lineno or n.lineno)), None)


def typo_of(names: set[str], known: set[str]) -> tuple[str, str] | None:
    """設計や src の名前と少しだけ違う名前を (書いた名前, 近い名前) で返す。"""
    low = {k.casefold() for k in known}
    for n in sorted(names):
        if len(n) < 5 or n.casefold() in low:
            continue
        near = difflib.get_close_matches(n, [k for k in known if len(k) >= 5 and k[0] == n[0]     # 頭の字は打ち間違えにくい
                                             and n not in (k + "s", k + "es") and k not in (n + "s", n + "es")], n=1, cutoff=0.85)
        if near:
            return n, near[0]
    return None


def classify_import(root, exc, frame, tg) -> tuple[str, str]:
    """足りないモジュール・名前が、設計と src/ の名前に全部合えば未実装。一部だけなら未確認。"""
    stmt = node_at(root / frame[0], frame[1], (ast.Import, ast.ImportFrom)) if frame else None
    if isinstance(stmt, ast.ImportFrom) and not stmt.level:
        path, names = (stmt.module or "").split("."), {a.name for a in stmt.names} - {"*"}
    elif isinstance(stmt, ast.Import):
        dotted = [a.name for a in stmt.names]
        path = next((d for d in dotted if (d + ".").startswith((exc["name"] or "") + ".")), dotted[0]).split(".")
        names = set()
    else:
        path, names = (exc["name"] or "").split("."), {exc["name_from"]} - {None}
    known = tg["symbols"] | tg["paths"] | tg["tops"]
    typo = typo_of(set(path) | names, known)
    if typo:
        return BROKEN, f"{typo[0]} は {typo[1]} の打ち間違いの疑い"
    what = exc["name_from"] or exc["name"]
    top, below = path[0], set(path[1:])
    odd = sorted(({top} - tg["tops"]) | (below - tg["paths"]) | (names - tg["symbols"] - tg["paths"]))
    if not odd and (below or names):
        return MISSING, f"まだ無い: {what}（{exc['type']}）"
    if top in tg["tops"] or (below | names) & (tg["symbols"] | tg["paths"]):
        return UNSURE, f"まだ無い {what} のうち {', '.join(odd) or top} が設計の名前に合わない（打ち間違いか、設計に無い呼び方）"
    return BROKEN, f"足りない名前 {what} が設計の名前と照らせない（打ち間違い・依存の入れ忘れ・設計との食い違い）: {exc['msg']}"


def classify_failure(root: pathlib.Path, exc: dict, when: str, tg: dict) -> tuple[str, str]:
    mro, kind, msg = set(exc["mro"]), exc["type"], exc["msg"].splitlines()[0][:200] if exc["msg"] else ""
    frames = [(r, line) for f, line in exc["frames"] if (r := rel_of(root, f))]
    frame = frames[-1] if frames else None
    where = f"{frame[0]}:{frame[1]}" if frame else "テストの外"
    in_src = bool(frame) and frame[0].startswith("src/")
    if kind == "StepDefinitionNotFoundError":
        return BROKEN, f"ステップ定義が無い: {msg}"
    if kind == "FixtureLookupError":
        return BROKEN, f"fixture が無い: {exc['argname'] or msg}"
    if when == "teardown":
        return BROKEN, f"後始末（teardown）で {kind}: {msg}"
    if "ImportError" in mro:
        return classify_import(root, exc, frame, tg)
    if "NameError" in mro and not in_src:
        return BROKEN, f"NameError（打ち間違いか import の抜け）: {msg}（{where}）"
    if "SyntaxError" in mro:
        return BROKEN, f"SyntaxError: {msg}"
    if "AttributeError" in mro:
        name = exc["name"] or next(iter(re.findall(r"has no attribute '(\w+)'", exc["msg"])), "")
        origin = rel_of(root, exc["origin"]) or ""
        typo = typo_of({name}, tg["symbols"] | tg["paths"])
        if typo:
            return BROKEN, f"{typo[0]} は {typo[1]} の打ち間違いの疑い"
        ours = origin.startswith("src/")          # 読まれた物が src/ の物か。dict・テストの中の Fake などは違う
        if ours and name in tg["symbols"]:
            return MISSING, f"対象に {name} がまだ無い（AttributeError）"
        if ours or name in tg["symbols"]:
            if in_src:
                return UNSURE, (f"src/ の中で、読んだ物に {name} が無い（{where}）。テストでは直せない（設計か実装を見る）。"
                                "実装の途中の形なら理由を書いて許す")
            if ours:
                return UNSURE, f"対象に無い {name} が、設計にも単体テスト仕様にも無い（打ち間違いか、設計に無い呼び方）"
            return UNSURE, (f"{name} は設計の名前だが、読んだ物が src/ の物でない（{where}。"
                            "テストの側の物の読み方の誤りか、返り値の形の違い。先に assert で確かめる）")
    if "NotImplementedError" in mro:
        if in_src:
            return MISSING, f"NotImplementedError（{where}）"
        return BROKEN, f"テストの側の NotImplementedError（手順の中身が書かれていない）: {where}"
    if "AssertionError" in mro and not in_src:
        stmt = node_at(root / frame[0], frame[1], ast.Assert) if frame else None
        if stmt and not any(isinstance(n, (ast.Name, ast.Attribute, ast.Call)) for n in ast.walk(stmt.test)):
            return BROKEN, f"中身の無い assert（{where}）"
        return MISSING, f"期待の値と違う: {msg}"
    if kind == "Failed":
        if msg.startswith("DID NOT RAISE"):
            return MISSING, f"期待の例外が上がらない: {msg}"
        return BROKEN, f"pytest.fail: {msg}（{where}）"
    if mro & {"ConnectionError", "TimeoutError"}:
        return BROKEN, f"{kind}（環境の用意を確かめる）: {msg}"
    if in_src:
        return MISSING, f"対象のコードが {kind} を上げた: {msg}（{where}）"
    if kind == "TypeError" and re.search(r"unexpected keyword argument|required [a-z-]+ argument|positional arguments? but", exc["msg"]):
        return BROKEN, (f"引数が合わない TypeError: {msg}（{where}。呼び方の誤り。改訂で引数が増えた・減ったのなら、"
                        "呼ぶ前に inspect.signature で引数を assert する）")
    side = "fixture などの準備（setup）" if when == "setup" else "テストの側"
    return BROKEN, f"{side}で {kind}: {msg}（{where}。返り値の形が違うだけなら、先に assert で確かめる）"


def classify_outside(root: pathlib.Path, t: dict, tg: dict, marks: list[str]) -> tuple[str, str]:
    """自分の定義の部品を外から叩くシナリオの分け。応答か出力に未実装の印があるときだけ赤とする
    （「期待の値と違う」だけでは、呼ぶ道筋の打ち間違いと見分けられない）。"""
    kind, reason = classify_failure(root, t["exc"], t["when"], tg)
    mro = set(t["exc"]["mro"])
    if t["exc"].get("marked") and t["when"] == "call" and not mro & {"NameError", "SyntaxError", "ImportError", "StepDefinitionNotFoundError", "FixtureLookupError", "StackError"}:      # StackError は環境か入口の誤り。文に部品の記録が付くので、印が混ざる
        return MISSING, f"未実装の印が返った: {t['exc']['msg'].splitlines()[0][:200] if t['exc']['msg'] else ''}"
    if kind == MISSING and "AssertionError" in mro:
        return UNSURE, f"{reason}。未実装の印（{'・'.join(marks)}）が文に無い（呼ぶ道筋の打ち間違いかもしれない。assert の文に、応答の本文を入れる）"
    return kind, reason


def classify(root: pathlib.Path, t: dict, tg: dict, marks: list[str] = ()) -> tuple[str, str]:
    o = t["outcome"]
    if t.get("deselected"):
        return BROKEN, "集めた後に外された（conftest の pytest_collection_modifyitems や addopts。走っていない）"
    if t.get("nostep"):
        return BROKEN, "ステップ定義が無い: " + " / ".join(t["nostep"])
    if o == "passed":
        return GREEN, "実装の前から通る"
    if o == "xpass":
        return GREEN, "xfail の印が付いたまま通る"
    if o == "skip":
        return BROKEN, "skip（走っていない）"
    if o == "xfail":
        return BROKEN, "xfail の印（落ちる理由が分からない）"
    if o is None:
        return BROKEN, "走っていない"
    return classify_outside(root, t, tg, marks) if marks else classify_failure(root, t["exc"], t["when"], tg)


# ---------------------------------------------------------------- 走らせる
def test_files(root: pathlib.Path, paths: list[str]) -> list[str]:
    """対象の中の、テストが集まるはずのファイル。"""
    out, inner = [], any(p.startswith(INTERNAL) for p in paths)
    for s in paths:
        p = root / s.split("::")[0]
        for f in [p] if p.is_file() else sorted(p.rglob("*.py")):
            rel = f.relative_to(root).as_posix()
            if (f.name.startswith("test_") or f.name.endswith("_test.py")) and (inner or not rel.startswith(INTERNAL + "/")):
                out.append(rel)
    return out


def run_pytest(root: pathlib.Path, paths: list[str], kexpr: str | None, timeout: int, marks: list[str] = ()) -> tuple[dict | None, int, str]:
    args = ["-m", "pytest", "-q", "-p", "red_check", "-p", "no:cacheprovider",
           "--continue-on-collection-errors", "--maxfail=0", f"--rootdir={root}"]
    conf = root / "pyproject.toml"
    if conf.is_file() and "[tool.pytest" in conf.read_text(encoding="utf-8"):
        args += ["-c", str(conf)]
    if not any(p.startswith(INTERNAL) for p in paths):
        args.append(f"--ignore={INTERNAL}")
    if kexpr:
        args += ["-k", kexpr]
    args += paths
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "report.json"
        env = dict(os.environ, RED_CHECK_REPORT=str(report), RED_CHECK_MARKS=json.dumps(list(marks)),
                   PYTHONPATH=os.pathsep.join(p for p in (str(TOOLS), os.environ.get("PYTHONPATH")) if p))
        try:
            p = subprocess.run([sys.executable, *args], cwd=root, env=env, capture_output=True, text=True, timeout=timeout)
        except subprocess.TimeoutExpired:
            now = pathlib.Path(f"{report}.now")
            at = f"止まっていたテスト: {now.read_text(encoding='utf-8')}" if now.is_file() else "テストを集めている途中"
            raise RuntimeError(f"テストが {timeout} 秒で終わらない（{at}）") from None
        data = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else None
    return data, p.returncode, p.stdout + p.stderr


def rows_by_pytest(root: pathlib.Path, paths: list[str], kexpr: str | None, timeout: int, marks: list[str] = ()) -> list[dict]:
    data, code, out = run_pytest(root, paths, kexpr, timeout, marks)
    tail = " / ".join(out.strip().splitlines()[-4:])[-400:]
    rows: list[dict] = []
    if data is None:
        if "conftest" not in out:
            raise RuntimeError(f"pytest を走らせられない（終了コード {code}）: {tail}")
        lines = [x.lstrip("E ").strip() for x in out.splitlines() if x.startswith("E ") or "conftest" in x]
        rows.append({"test": "conftest.py", "kind": BROKEN, "reason": "conftest が読めず 1 本も走らない: " + " / ".join(lines)[-300:]})
    else:
        tg = targets(root)
        for nodeid, msg in data["collect"]:
            hint = "。まだ無いモジュールは、テストや手順の関数の中で import する" if "No module named" in msg or "cannot import" in msg else ""
            rows.append({"test": nodeid or "tests/", "kind": BROKEN, "reason": f"収集のエラー: {msg}{hint}"})
        for nodeid, t in sorted(data["tests"].items()):
            kind, reason = classify(root, t, tg, marks if nodeid.startswith("tests/steps/") else [])
            rows.append({"test": nodeid, "kind": kind, "reason": reason})
        if not kexpr:
            seen = {n.split("::")[0] for n in data["collected"]} | {n for n, _ in data["collect"]}
            rows += [{"test": f, "kind": BROKEN, "reason": "テストが 1 本も集まらない（scenarios() の抜けか、名前の決まりに合わない）"}
                     for f in test_files(root, paths) if f not in seen]
        if code not in (0, 1, 5) and not data["collect"]:
            raise RuntimeError(f"pytest の終了コードが {code}: {tail}")
    for row in rows:
        row["reason"] = row["reason"].replace(f"{root}{os.sep}", "")
    return rows


def check(root: pathlib.Path, paths: list[str], kexpr: str | None = None, allow: list[dict] | None = None,
          timeout: int = TIMEOUT) -> dict:
    """走らせて分ける。走らせられなければ RuntimeError。作り方の定義のある案件では、自分の定義の部品の試験を、その入口で走らせる（tools/stacks/red.py）。"""
    rows, rest, marks = [], paths, []
    if g := test_lock.own(root):
        from stacks import red
        rows = red.rows(root, g, paths, red.numbers_in(kexpr))
        rest, marks = [p for p in paths if p.startswith("tests/steps") or _for_pytest(g, p)], red.marks(g)
        if not rows and not rest:
            raise RuntimeError(f"対象に、走らせられる試験が無い: {', '.join(paths)}")
    if rest:
        rows += rows_by_pytest(root, rest, kexpr, timeout, marks)
    return red_rows.count(rows, red_rows.allow(rows, allow))


def defaults(root: pathlib.Path) -> list[str]:
    """対象を書かなかったときの対象。作り方の定義のある案件では、まだ確定していない試験。"""
    if g := test_lock.own(root):
        from stacks import red
        steps = [f for f in test_lock.unlisted(root) if f.endswith(".py") and (f.startswith("tests/steps/") or g.given(f))]
        return red.unlocked_files(root, g) + [f for f in steps if pathlib.PurePosixPath(f).name.startswith("test_") or f.endswith("_test.py")]
    return [d for d in DIRS if (root / d).is_dir()]


def _for_pytest(g, path: str) -> bool:
    """pytest で走らせる対象か（同梱の部品の試験か、どの部品の物でもない tests/ の下）。"""
    p = path.split("::")[0].rstrip("/")
    files = [f for f in g.files() if (f == p or f.startswith(p + "/")) and f.endswith(".py")]
    return any(g.given(f) or g.component(f) is None and f.startswith("tests/") for f in files)


def trailer(res: dict) -> str:
    """コミットの本文に写す赤の記録の行（tools/loop_check.py の DL4 が読む）。exit は red_check の終了コードと同じ。"""
    c = res["counts"]
    return (f"Red-Check: exit={0 if res['ok'] else 1} 対象={len(res['rows'])} 未実装={c[MISSING]} テストの誤り={c[BROKEN]} "
            f"未確認={c[UNSURE]} 通る={c[GREEN]} 許した={c[ALLOWED]}")


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", metavar="対象")
    ap.add_argument("-k", dest="kexpr", help="pytest の -k")
    ap.add_argument("--allow", type=pathlib.Path, help="red_allow を書いた YAML（実行の記録）")
    ap.add_argument("--timeout", type=int, default=TIMEOUT, help="テスト全体の上限の秒（既定 %(default)s）")
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--json", action="store_true")
    ap.add_argument("--trailer", action="store_true", help="最後に赤の記録の行（Red-Check: …）を出す。テストのコミットの本文に写す")
    a = ap.parse_args()
    root = a.root.resolve()
    try:
        paths = a.paths or defaults(root)
        gone = [p for p in paths if not (root / p.split("::")[0]).exists()]
        if gone or not paths:
            raise RuntimeError(f"対象が無い: {', '.join(gone) or ', '.join(DIRS)}")
        res = check(root, paths, a.kexpr, read_allow(a.allow) if a.allow else None, a.timeout)
    except (RuntimeError, OSError, ValueError) as e:
        print(f"red_check: {e}", file=sys.stderr)
        return 2
    except MemoryError:
        raise
    except Exception as e:                        # 定義が使えなければ、どの試験をどう走らせるかが決まらない
        if not type(e).__module__.startswith("stacks"):
            raise
        print(f"red_check: 作り方の定義が使えない: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else to_markdown(res))
    if a.trailer:
        print("\n" + trailer(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
