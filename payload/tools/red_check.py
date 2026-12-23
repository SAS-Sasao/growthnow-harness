"""red_check — 実装より先に書いたテストを流し、赤になった理由をテストごとに分ける。

  uv run python tools/red_check.py [対象 ...]           # 対象は pytest の書き方（ファイル・ディレクトリ・ファイル::テスト）。
                                                        # 無ければ tests/unit と tests/steps（tests/unit/internal は除く）
  uv run python tools/red_check.py tests/unit/test_x.py -k "UT_001 or UT_007"   # 改訂: 変わったテストに絞る
  uv run python tools/red_check.py <対象> --allow docs/00-project/runs/<実行の記録>.yaml
  uv run python tools/red_check.py <対象> --json

分け:
- 未実装        対象のモジュール・関数が無い・NotImplementedError（src/ の中で）・期待の値と違う・対象のコードが例外を上げた
- テストの誤り  NameError・打ち間違い・ステップ定義の抜け・fixture や構文の誤り・skip・xfail・収集のエラー・
                テストの側の例外・足りない名前が設計の名前と照らせない
- 通る          実装の前から通る（何も確かめていない疑い）

許す一覧（--allow の YAML の red_allow: [{test, reason}]）で許せるのは「通る」だけで、reason が空の行は数えない。
終了コード: 0 = テストの誤り 0・許していない「通る」0・対象 1 件以上 / 1 = それ以外 / 2 = 走らせられない。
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

TOOLS = pathlib.Path(__file__).resolve().parent
ROOT = TOOLS.parent
DIRS = ("tests/unit", "tests/steps")
INTERNAL = "tests/unit/internal"
TIMEOUT = 360
MISSING, BROKEN, GREEN, ALLOWED = "未実装", "テストの誤り", "通る", "許した"


# ---------------------------------------------------------------- pytest の中で動く部分（-p red_check）
_DATA: dict = {"tests": {}, "collect": [], "collected": []}


def _attr_origin(obj) -> str | None:
    """AttributeError の obj を定義しているファイル。"""
    if obj is None:
        return None
    mod = obj if hasattr(obj, "__file__") else sys.modules.get(getattr(obj, "__module__", None) or type(obj).__module__)
    return getattr(mod, "__file__", None)


def _facts(exc: BaseException) -> dict:
    frames, tb = [], exc.__traceback__
    while tb is not None:
        frames.append([tb.tb_frame.f_code.co_filename, tb.tb_lineno])
        tb = tb.tb_next
    is_attr = isinstance(exc, AttributeError)
    return {"type": type(exc).__name__, "mro": [c.__name__ for c in type(exc).__mro__], "msg": str(exc)[:300],
            "name": getattr(exc, "name", None) if isinstance(exc, (ImportError, AttributeError, NameError)) else None,
            "name_from": getattr(exc, "name_from", None), "argname": getattr(exc, "argname", None),
            "origin": _attr_origin(getattr(exc, "obj", None)) if is_attr else None,
            "frames": frames}


def pytest_itemcollected(item):
    _DATA["collected"].append(item.nodeid)
    _DATA["tests"][item.nodeid] = {"outcome": None}


def pytest_deselected(items):
    for i in items:
        _DATA["tests"].pop(i.nodeid, None)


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
        _DATA["collect"].append([report.nodeid, "ファイルごと skip" if report.skipped else " / ".join(lines[-2:])[:300]])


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
    """対象の側の名前: 設計のモジュール構成・単体テスト仕様の target・src/ の下。"""
    design: set[str] = set()
    functions: set[str] = set()
    try:
        import spec_check
        repo = spec_check.Repo(root, spec_check.Report())
        for m in (repo.design.get("modules.yaml") or {}).get("items") or []:
            design.add(str(m.get("name") or ""))
            design.update(str(c.get("name") or "") for c in m.get("classes") or [] if isinstance(c, dict))
        functions.update(str((u.get("target") or {}).get("function") or "") for _, u in repo.units)
    except Exception as e:  # 原本が読めなくても src/ の名前だけで分ける
        print(f"red_check: 設計の名前を読めない（{e}）", file=sys.stderr)
    src, top = set(), set()
    base = root / "src"
    for p in base.rglob("*") if base.is_dir() else []:
        if p.suffix == ".py" or (p.is_dir() and p.name != "__pycache__" and not p.name.endswith(".egg-info")):
            src.add(p.stem)
            if p.parent == base:
                top.add(p.stem)
    return {"design": design - {""}, "functions": functions - {""}, "src": src - {"__init__"}, "top": top}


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
    wanted = set((exc["name"] or "").split(".")) | {exc["name_from"] or ""}
    tops = {(exc["name"] or "").split(".")[0]}
    stmt = node_at(root / frame[0], frame[1], (ast.Import, ast.ImportFrom)) if frame else None
    if isinstance(stmt, ast.ImportFrom) and not stmt.level:
        wanted |= set((stmt.module or "").split(".")) | {a.name for a in stmt.names}
    elif isinstance(stmt, ast.Import):
        for a in stmt.names:
            wanted |= set(a.name.split("."))
    wanted -= {"", "*"}
    known = tg["design"] | tg["functions"] | tg["src"]
    typo = typo_of(wanted, known)
    if typo:
        return BROKEN, f"{typo[0]} は {typo[1]} の打ち間違いの疑い"
    what = exc["name_from"] or exc["name"]
    if tops & tg["top"] or wanted & (tg["design"] | tg["functions"]):
        return MISSING, f"まだ無い: {what}（{exc['type']}）"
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
    if "NameError" in mro:
        return BROKEN, f"NameError（打ち間違いか import の抜け）: {msg}（{where}）"
    if "SyntaxError" in mro:
        return BROKEN, f"SyntaxError: {msg}"
    if "AttributeError" in mro:
        name = exc["name"] or next(iter(re.findall(r"has no attribute '(\w+)'", exc["msg"])), "")
        origin = rel_of(root, exc["origin"]) or ""
        typo = typo_of({name}, tg["design"] | tg["functions"] | tg["src"])
        if typo:
            return BROKEN, f"{typo[0]} は {typo[1]} の打ち間違いの疑い"
        if origin.startswith("src/") or name in tg["functions"]:
            return MISSING, f"対象に {name} がまだ無い（AttributeError）"
    if "NotImplementedError" in mro:
        if in_src:
            return MISSING, f"NotImplementedError（{where}）"
        return BROKEN, f"テストの側の NotImplementedError（手順の中身が書かれていない）: {where}"
    if "AssertionError" in mro:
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


def classify(root: pathlib.Path, t: dict, tg: dict) -> tuple[str, str]:
    o = t["outcome"]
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
    return classify_failure(root, t["exc"], t["when"], tg)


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


def run_pytest(root: pathlib.Path, paths: list[str], kexpr: str | None) -> tuple[dict | None, int, str]:
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "red_check", "-p", "no:cacheprovider",
           "--continue-on-collection-errors", "--maxfail=0", f"--rootdir={root}"]
    conf = root / "pyproject.toml"
    if conf.is_file() and "[tool.pytest" in conf.read_text(encoding="utf-8"):
        cmd += ["-c", str(conf)]
    if not any(p.startswith(INTERNAL) for p in paths):
        cmd.append(f"--ignore={INTERNAL}")
    if kexpr:
        cmd += ["-k", kexpr]
    cmd += paths
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "report.json"
        env = dict(os.environ, RED_CHECK_REPORT=str(report),
                   PYTHONPATH=os.pathsep.join(p for p in (str(TOOLS), os.environ.get("PYTHONPATH")) if p))
        try:
            p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=TIMEOUT)
        except subprocess.TimeoutExpired:
            return None, 2, f"テストが {TIMEOUT} 秒で終わらない"
        data = json.loads(report.read_text(encoding="utf-8")) if report.is_file() else None
    return data, p.returncode, p.stdout + p.stderr


def read_allow(path: pathlib.Path) -> list[dict]:
    import yaml
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [x for x in doc.get("red_allow") or [] if isinstance(x, dict) and str(x.get("reason") or "").strip()]


def check(root: pathlib.Path, paths: list[str], kexpr: str | None = None, allow: list[dict] | None = None) -> dict:
    """走らせて分ける。走らせられなければ RuntimeError。"""
    data, code, out = run_pytest(root, paths, kexpr)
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
            kind, reason = classify(root, t, tg)
            rows.append({"test": nodeid, "kind": kind, "reason": reason.replace(f"{root}{os.sep}", "")})
        if not kexpr:
            seen = {n.split("::")[0] for n in data["collected"]} | {n for n, _ in data["collect"]}
            rows += [{"test": f, "kind": BROKEN, "reason": "テストが 1 本も集まらない（scenarios() の抜けか、名前の決まりに合わない）"}
                     for f in test_files(root, paths) if f not in seen]
        if code not in (0, 1, 5) and not data["collect"]:
            raise RuntimeError(f"pytest の終了コードが {code}: {tail}")
    used = set()
    for row in rows:
        if row["kind"] != GREEN:
            continue
        for a in allow or []:
            name = str(a.get("test") or "")
            if row["test"] == name or row["test"].startswith(name + "["):
                row.update(kind=ALLOWED, reason=f"許した理由: {a['reason']}")
                used.add(name)
                break
    counts = {k: sum(r["kind"] == k for r in rows) for k in (MISSING, BROKEN, GREEN, ALLOWED)}
    return {"ok": bool(rows) and not counts[BROKEN] and not counts[GREEN], "counts": counts, "rows": rows,
            "unused_allow": sorted({str(a.get("test")) for a in allow or []} - used)}


def to_markdown(res: dict) -> str:
    c, order = res["counts"], {BROKEN: 0, GREEN: 1, ALLOWED: 2, MISSING: 3}
    cell = lambda s: s.replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = [f"## 赤の確かめ: {'確かめた' if res['ok'] else '確定しない'}", "",
             f"対象 {len(res['rows'])} 件: 未実装 {c[MISSING]}・テストの誤り {c[BROKEN]}・通る {c[GREEN]}（ほかに理由を書いて許した {c[ALLOWED]}）", ""]
    if not res["rows"]:
        return "\n".join(lines + ["テストが 1 本も無い。"])
    lines += ["| 分け | テスト | 理由 |", "|---|---|---|"]
    lines += [f"| {r['kind']} | {cell(r['test'])} | {cell(r['reason'])} |" for r in sorted(res["rows"], key=lambda r: (order[r["kind"]], r["test"]))]
    if res["unused_allow"]:
        lines += ["", "使わなかった許し: " + ", ".join(res["unused_allow"])]
    return "\n".join(lines)


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("paths", nargs="*", metavar="対象")
    ap.add_argument("-k", dest="kexpr", help="pytest の -k")
    ap.add_argument("--allow", type=pathlib.Path, help="red_allow を書いた YAML（実行の記録）")
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    root = a.root.resolve()
    paths = a.paths or [d for d in DIRS if (root / d).is_dir()]
    try:
        gone = [p for p in paths if not (root / p.split("::")[0]).exists()]
        if gone or not paths:
            raise RuntimeError(f"対象が無い: {', '.join(gone) or ', '.join(DIRS)}")
        res = check(root, paths, a.kexpr, read_allow(a.allow) if a.allow else None)
    except (RuntimeError, OSError, ValueError) as e:
        print(f"red_check: {e}", file=sys.stderr)
        return 2
    print(json.dumps(res, ensure_ascii=False, indent=1) if a.json else to_markdown(res))
    return 0 if res["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
