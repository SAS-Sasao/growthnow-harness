"""test_lock — 契約のテスト（tests/steps と tests/unit。tests/unit/internal は除く）の確定の一覧。

  uv run python tools/test_lock.py lock --feature <名前>     # どの一覧にも無いテストを足して確定する
  uv run python tools/test_lock.py unlock --feature <名前>   # 仕様の改訂のとき。新しい凍結の版で specs/ が変わっていれば解く
  uv run python tools/test_lock.py check [--require-all]     # 一覧とファイルの食い違い（--require-all は確定していないテストも）
  uv run python tools/test_lock.py check --base <ref>        # <ref> にあった一覧が消えていないか（PR の CI）

一覧は docs/00-project/test-locks/{feature}.json（Git に残すので、Actions の新しい checkout でも効く。
docs/00-project/runs/ は案件リードが記録の枝にだけ送るので、その下に置かない）。
載ったファイルは test-writer が書けない（.claude/hooks）。hooks が読むので標準ライブラリだけで書く。
契約のテストに効く conftest.py・__init__.py（上の階層の分も）も一覧に入れ、確定したテストに効くものは後から足せない。
"""
from __future__ import annotations

import argparse
import datetime
import hashlib
import json
import pathlib
import re
import subprocess
import sys

LOCKS = "docs/00-project/test-locks"
CONTRACT_DIRS = ("tests/unit", "tests/steps")
INTERNAL = "tests/unit/internal/"
HOOK_NAMES = ("conftest.py", "__init__.py")      # 置いた場所より下のテストに効くファイル
OUTER = ("conftest.py", "__init__.py", "tests/conftest.py", "tests/__init__.py")   # 契約のテストの上の階層の分。担当は書けない


def contract_files(root: pathlib.Path) -> list[str]:
    """契約のテストのファイル（conftest・補助のモジュール・データも含む。上の階層の conftest.py・__init__.py も）。"""
    out = [f for f in OUTER if (root / f).is_file()]
    for d in CONTRACT_DIRS:
        for p in (root / d).rglob("*"):
            rel = p.relative_to(root).as_posix()
            if p.is_file() and not rel.startswith(INTERNAL) and "__pycache__" not in p.parts and p.suffix != ".pyc" \
                    and not p.name.startswith("."):      # .gitkeep など
                out.append(rel)
    return sorted(out)


def digest(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes().replace(b"\r\n", b"\n")).hexdigest()   # 改行の変換では変わらない


def load(root: pathlib.Path) -> tuple[dict[str, dict], list[str]]:
    """(一覧のファイル名 → 中身, 読めなかった一覧)。"""
    locks, bad = {}, []
    for p in sorted((root / LOCKS).glob("*.json")):
        try:
            d = json.loads(p.read_text(encoding="utf-8"))
            if not isinstance(d, dict) or not isinstance(d.get("files"), dict):
                raise ValueError
        except (OSError, ValueError):
            bad.append(p.name)
            continue
        locks[p.stem] = d
    return locks, bad


def locked(root: pathlib.Path) -> set[str]:
    """今、書き換えてはいけないファイル。読めない一覧があれば ValueError（呼ぶ側は止める側に倒す）。"""
    locks, bad = load(root)
    if bad:
        raise ValueError(f"{LOCKS}/{', '.join(bad)} が読めない")
    return held_files(locks)


def affects(path: str, test: str) -> bool:
    """path が test の走り方を変えられる conftest.py・__init__.py か（同じディレクトリかその上）。"""
    d = pathlib.PurePosixPath(path)
    return d.name in HOOK_NAMES and (str(d.parent) == "." or test.startswith(f"{d.parent}/"))


def held_files(locks: dict[str, dict]) -> set[str]:
    return {f for d in locks.values() if not d.get("unlocked") for f in d["files"]}


def problems(root: pathlib.Path) -> list[tuple[str, str]]:
    """一覧とファイルの食い違いを (場所, 中身) で返す。"""
    locks, bad = load(root)
    out = [(f"{LOCKS}/{n}", "確定の一覧が読めない") for n in bad]
    for name, d in locks.items():
        where = f"{LOCKS}/{name}.json"
        if d.get("unlocked"):
            out.append((where, f"解いたまま確定し直していない（test_lock.py lock --feature {name}）"))
            continue
        for rel, sha in d["files"].items():
            p = root / rel
            if not p.is_file():
                out.append((rel, f"確定したテストが無い（{where}）"))
            elif digest(p) != sha:
                out.append((rel, f"確定したテストが変わっている（{where}）。期待値を変えるのは人だけが決める"))
    held, listed = held_files(locks), {f for d in locks.values() for f in d["files"]}
    out += [(f, "確定したテストに効くファイルが後から増えている（消すか、下の階層の新しいディレクトリに置く）")
            for f in contract_files(root) if f not in listed and any(affects(f, t) for t in held)]
    return out


def unlisted(root: pathlib.Path) -> list[str]:
    """どの一覧にも載っていない契約のテスト。"""
    listed = {f for d in load(root)[0].values() for f in d["files"]}
    return [f for f in contract_files(root) if f not in listed]


def git(root: pathlib.Path, *args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)


def latest_spec(root: pathlib.Path) -> str | None:
    p = git(root, "tag", "--list", "spec/v*", "--sort=-v:refname")
    return (p.stdout.split() or [None])[0] if p.returncode == 0 else None


def path_of(root: pathlib.Path, feature: str) -> pathlib.Path:
    name = re.sub(r"[^\w.-]+", "-", feature).strip("-.")
    if not name:
        raise SystemExit(f"feature の名前が使えない: {feature!r}")
    return root / LOCKS / f"{name}.json"


def now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


def lock(root: pathlib.Path, feature: str) -> str:
    path = path_of(root, feature)
    locks, bad = load(root)
    if bad:
        raise SystemExit(f"確定の一覧が読めない: {', '.join(bad)}")
    mine = locks.get(path.stem)
    others = {f for n, d in locks.items() if n != path.stem for f in d["files"]}
    files = {}
    if mine and not mine.get("unlocked"):
        changed = [f for f, sha in mine["files"].items() if not (root / f).is_file() or digest(root / f) != sha]
        if changed:
            raise SystemExit("確定したテストが変わっているので確定し直さない（仕様の改訂なら先に unlock）: " + ", ".join(changed))
        files = dict(mine["files"])
    wanted = set(mine["files"]) if mine and mine.get("unlocked") else set()
    added = [f for f in contract_files(root) if f not in files and (f in wanted or f not in others)]
    files.update({f: digest(root / f) for f in added})
    held = held_files(locks)
    if bad := [f for f in added if f not in wanted and any(affects(f, t) for t in held)]:
        raise SystemExit(f"確定したテストに効くファイルが増えているので確定しない（消すか、下の階層の新しいディレクトリに置く）: {', '.join(bad)}")
    if not files:
        raise SystemExit("確定するテストが無い（tests/steps・tests/unit に、どの一覧にも無いファイルが無い）")
    removed = sorted(wanted - set(files))
    doc = {"feature": feature, "spec": latest_spec(root), "locked_at": now(), "unlocked": None,
           "files": dict(sorted(files.items()))}
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(doc, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    msg = f"{path.relative_to(root).as_posix()}: {len(files)} ファイルを確定した（足した {len(added)}）"
    return msg + (f"。無くなった: {', '.join(removed)}" if removed else "")


def unlock(root: pathlib.Path, feature: str) -> str:
    path = path_of(root, feature)
    d = load(root)[0].get(path.stem)
    if d is None:
        raise SystemExit(f"確定の一覧が無い・読めない: {path.name}")
    old, new = d.get("spec"), latest_spec(root)
    why = "解けない。期待値を直すのは人で、仕様の改訂でなければ人が一覧を消す"
    if not old or not new or old == new:
        raise SystemExit(f"凍結した仕様の版が変わっていないので{why}（確定したときの版 {old} / 今 {new}）")
    diff = git(root, "diff", "--quiet", old, new, "--", "specs/")
    if diff.returncode != 1:
        raise SystemExit(f"{old} と {new} で specs/ の差が確かめられないので{why}")
    d["unlocked"] = {"at": now(), "spec": new}
    path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
    return f"{path.name} を解いた（{old} → {new}）。変わった UT・シナリオ（tools/impact.py --from {old}）だけを直して、lock し直す"


def removed_since(root: pathlib.Path, ref: str) -> list[tuple[str, str]]:
    """ref にあって今は無い一覧。人が期待値を直すときは、一覧を消して直した後に確定し直す。"""
    p = git(root, "ls-tree", "--name-only", ref, "--", f"{LOCKS}/")
    if p.returncode != 0:
        return [(LOCKS, f"{ref} が読めないので、一覧が消えていないか確かめられない")]
    return [(f, f"{ref} にあった確定の一覧が無い（lock し直す）") for f in p.stdout.split("\n")
            if f.endswith(".json") and not (root / f).is_file()]


def rehash(root: pathlib.Path, before: dict[str, str]) -> list[str]:
    """汎用版の同期が書き換えたファイル（before は当てる前の指紋）のうち、一覧と同じだったものの指紋を今の中身にする。"""
    changed = []
    for name, d in load(root)[0].items():
        hit = [f for f, sha in d["files"].items() if before.get(f) == sha and (root / f).is_file() and digest(root / f) != sha]
        if hit:
            d["files"].update({f: digest(root / f) for f in hit})
            path = root / LOCKS / f"{name}.json"
            path.write_text(json.dumps(d, ensure_ascii=False, indent=1) + "\n", encoding="utf-8")
            changed.append(f"{LOCKS}/{name}.json")
    return changed


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[1])
    ap.add_argument("command", choices=["lock", "unlock", "check"])
    ap.add_argument("--feature")
    ap.add_argument("--require-all", action="store_true", help="check で、確定していない契約のテストもエラーにする")
    ap.add_argument("--base", help="check で、この ref にあった一覧が消えていないかも見る")
    a = ap.parse_args()
    root = a.root.resolve()
    if a.command != "check":
        if not a.feature:
            ap.error(f"{a.command} には --feature が要る")
        print((lock if a.command == "lock" else unlock)(root, a.feature))
        return 0
    rows = problems(root)
    if a.base:
        rows += removed_since(root, a.base)
    if a.require_all:
        rows += [(f, "確定していない（test_lock.py lock --feature <名前>）") for f in unlisted(root)]
    for where, msg in rows:
        print(f"{where}: {msg}")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main())
