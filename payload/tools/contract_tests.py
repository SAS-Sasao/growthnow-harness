"""contract_tests — 契約のテスト（tests/steps と tests/unit。internal は除く）が、1 件も飛ばさず・外さず・失敗せずに通るかを見る。
spec_check --build の U4 が呼ぶ。tests/unit/internal の conftest は読まないので、そこからは飛ばせない。
確定の一覧（feature）ごとに分けて走らせる。ある feature のテストと、その下の conftest は、ほかの feature の走りに入らない。"""
from __future__ import annotations

import ast
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

import test_lock

TOOLS = pathlib.Path(__file__).resolve().parent
TIMEOUT = 360


def declared(path: pathlib.Path) -> tuple[list[str], bool]:
    """(ファイルに書いてあるテストの名前, scenarios() でシナリオを集めるか)。集めの段で消えたテストを見つけるのに使う。"""
    try:
        tree = ast.parse(path.read_text(encoding="utf-8"))
    except (SyntaxError, UnicodeDecodeError):
        return [], False       # 収集の失敗として出る
    funcs = (ast.FunctionDef, ast.AsyncFunctionDef)

    def fixture(f) -> bool:
        return any("fixture" in ast.dump(d) for d in f.decorator_list)

    names = [f.name for f in tree.body if isinstance(f, funcs) and f.name.startswith("test") and not fixture(f)]
    for c in tree.body:
        if isinstance(c, ast.ClassDef) and c.name.startswith("Test"):
            names += [f"{c.name}::{f.name}" for f in c.body if isinstance(f, funcs) and f.name.startswith("test") and not fixture(f)]
    scenarios = any(isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "scenarios"
                    for n in ast.walk(tree))
    return names, scenarios


def groups(root: pathlib.Path, files: list[str]) -> list[list[str]]:
    """確定の一覧ごとのテストのファイルと、どの一覧にも無い分。"""
    out, rest = [], list(files)
    for d in test_lock.load(root)[0].values():
        if mine := [f for f in rest if f in d["files"]]:
            out.append(mine)
            rest = [f for f in rest if f not in mine]
    return out + ([rest] if rest else [])


def run(root: pathlib.Path) -> list[tuple[str, str]]:
    """飛ばし・除外・失敗を (場所, 中身) で返す。無ければ空。"""
    files = [f for f in test_lock.contract_files(root)
             if f.endswith(".py") and (pathlib.PurePosixPath(f).name.startswith("test_") or f.endswith("_test.py"))]
    end, out = time.monotonic() + TIMEOUT, []
    for part in groups(root, files):
        out += run_part(root, part, max(1, end - time.monotonic()))
    return list(dict.fromkeys(out))


def run_part(root: pathlib.Path, files: list[str], limit: float) -> list[tuple[str, str]]:
    cmd = [sys.executable, "-m", "pytest", "-q", "-p", "contract_plugin", "-p", "no:cacheprovider"]
    conf = root / "pyproject.toml"
    if conf.is_file() and "[tool.pytest" in conf.read_text(encoding="utf-8"):
        cmd += ["-c", str(conf)]           # tests/ の下の pytest.ini などに設定を差し替えさせない
    cmd += [f"--rootdir={root}", *files]
    with tempfile.TemporaryDirectory() as tmp:
        report = pathlib.Path(tmp) / "report.json"
        env = dict(os.environ, CONTRACT_REPORT=str(report),
                   PYTHONPYCACHEPREFIX=str(pathlib.Path(tmp) / "pyc"),       # 作業の木の pyc は読まない
                   PYTHONPATH=os.pathsep.join(p for p in (str(TOOLS), os.environ.get("PYTHONPATH")) if p))
        try:
            p = subprocess.run(cmd, cwd=root, env=env, capture_output=True, text=True, timeout=limit)
        except subprocess.TimeoutExpired:
            return [("tests/", f"契約のテストが {TIMEOUT} 秒で終わらない")]
        tail = " / ".join((p.stdout + p.stderr).strip().splitlines()[-3:])[-300:]
        if not report.is_file():
            return [("tests/", f"契約のテストを走らせられない（終了コード {p.returncode}）: {tail}")]
        data = json.loads(report.read_text(encoding="utf-8"))
    tests, out = data["tests"], []
    out += [(n or "tests/", f"{kind}: {msg}") for n, kind, msg in data["broken"]]
    out += [(n, o or "走っていない（除外された）") for n, o in sorted(tests.items()) if o != "passed"]
    broken = {n for n, _, _ in data["broken"]}
    for f in files:
        if f in broken:
            continue
        ids = [n for n in tests if n.startswith(f + "::")]
        names, scenarios = declared(root / f)
        for name in names:
            if not any(i == f"{f}::{name}" or i.startswith(f"{f}::{name}[") for i in ids):
                out.append((f"{f}::{name}", "集められていない（除外された）"))
        if scenarios and not ids:
            out.append((f, "シナリオが 1 本も集められていない"))
    if not out and p.returncode not in (0, 5):
        out.append(("tests/", f"pytest の終了コードが {p.returncode}: {tail}"))
    return out
