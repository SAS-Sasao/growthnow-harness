"""parts — 案件が自分で書いた部品（作り方の定義で bundle でない物）を、CI と手元で同じに走らせる。

  list [--base <ref>]        部品の一覧を「parts=[…]」で出す（CI の組を作る。無ければ ["-"] の 1 組で、部品が無いことを確かめて通る）。
                             確定の一覧と base の定義にあるのに、今の定義に無い部品も入れる（消した部品の試験を、黙って落とさない）
  owner <パス>               パスが自分で書いた部品の物なら、その名前（違えば何も出さない）
  prepare <部品 | - | --all>  道具と依存を入れ（setup）、DB を起こし（env.services があれば）、組み立てる（build）。build だけも打てる
  lint    <部品 | - | --all>  点検する
  test    <部品 | - | --all>  試験を全部走らせ、結果を確定した UT と照らす（results の R0〜R8）
  generate <部品 | - | --all> 生成物を作り直し、差が無いことを見る
  replay  <部品 | -> --base <ref>  範囲の中で試験を確定したコミットを取り出し、足した UT が赤だったかを走らせて見る

終了コード: 0 = 通った / 1 = 止める（確かめていない、も止める） / 2 = 走らせられない（定義が使えない・知らない部品）
GITHUB_STEP_SUMMARY があれば、要約にも書く。言語の名前はここに書かない（試験が止める）。
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import subprocess
import sys
import tempfile

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
import test_lock  # noqa: E402
from stacks import definition as D  # noqa: E402
from stacks import guards, results  # noqa: E402

WAIT = 1200                                   # 秒。道具の導入・DB の起動・初めの戻しの合わせた上限
NONE = "-"                                    # 部品の無い案件の組の名前


def say(text: str) -> None:
    print(text, flush=True)
    if path := os.environ.get("GITHUB_STEP_SUMMARY"):
        with open(path, "a", encoding="utf-8") as f:
            f.write(text + "\n\n")


def before(root: pathlib.Path, base: str | None) -> dict[str, bool]:
    """base の定義で案件が自分で書いた部品 → 試験の入口があったか。"""
    if not base:
        return {}
    git = lambda *a: subprocess.run(["git", "-C", str(root), *a], capture_output=True, text=True)  # noqa: E731
    if git("rev-parse", "--verify", "--quiet", f"{base}^{{commit}}").returncode:
        raise RuntimeError(f"比べる元 {base} が無い")
    old = git("show", f"{base}:{D.COMPILED}")
    if old.returncode:
        return {}
    try:
        return {c["id"]: bool((c.get("entry") or {}).get("test")) for c in D.parse(old.stdout, D.COMPILED)["components"] if "bundle" not in c}
    except (D.DefinitionError, KeyError, TypeError) as e:          # 壊れた base を直す変更は止めない。消えた部品は確定の一覧で見る
        print(f"parts: {base} の定義が読めないので、確定の一覧だけで見る（{e}）", file=sys.stderr)
        return {}


def left(root: pathlib.Path) -> dict[str, int]:
    """確定の一覧に残る 部品 → UT の数。"""
    out: dict[str, int] = {}
    for lock in test_lock.load(root)[0].values():
        for r in lock.get("uts") or []:
            out[str(r.get("component"))] = out.get(str(r.get("component")), 0) + 1
    return out


def entry(root: pathlib.Path, c, name: str, *args: str) -> bool:
    """入口を 1 つ打つ。無ければ、見ていないと言って通す。"""
    at = f"部品 {c.id} の {name}"
    path = (c.data.get("entry") or {}).get(name)
    if not path:
        say(f"見ていない: {at} は入口が無い（{results.absent(c, name)}）")
        return True
    code, tail = results.launch(root, path, args, results.limit_of(c))
    say(f"{at}: " + ("通った" if code == 0 else f"落ちた（終了コード {'無し' if code is None else code}）"))
    if code != 0:
        print(tail, flush=True)
    return code == 0


def build(root, g, c) -> bool:
    return entry(root, c, "build")


def prepare(root, g, c) -> bool:
    """道具・DB（env.services のある部品）をそろえ、組み立てる。"""
    if results.environment_of(c):
        code, tail = results.environment_run(root, c, "prepare", WAIT)
        say(f"部品 {c.id} の道具と DB: " + ("そろった" if code == 0 else f"そろわない（終了コード {'無し' if code is None else code}）"))
        print(tail, flush=True)
        return code == 0 and build(root, g, c)
    return install(root, g, c)


def install(root, g, c) -> bool:
    """道具と組み立てだけ。DB は起こさない。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        return entry(root, c, "setup", str(pathlib.Path(tmp).resolve())) and build(root, g, c)


def lint(root, g, c) -> bool:
    return entry(root, c, "lint")


def test(root, g, c) -> bool:
    found, told = results.check(root, g, c.id)
    for line in told:
        say(line)
    if found:
        say(f"部品 {c.id} の試験を止める（{len(found)} 件）:\n{results.report(found)}")
    return not found


def generate(root, g, c) -> bool:
    """command のある生成物を 1 つずつ作り直して比べる。"""
    fine = True
    for row in (c.data.get("files") or {}).get("generated") or []:
        if "command" not in row:
            continue

        def snap() -> dict[str, str]:
            return {f: test_lock.digest(root / f) for f in guards.Guards(root, g.d).files() if D.hit((row["glob"],), f)}

        before = snap()
        code, tail = results.launch(root, row["command"], limit=results.limit_of(c))
        after = snap()
        moved = sorted(f for f in before.keys() | after.keys() if before.get(f) != after.get(f))
        if code != 0:
            say(f"部品 {c.id} の生成物 {row['glob']} を作り直せない（{row['command']}、終了コード {'無し' if code is None else code}）")
            print(tail, flush=True)
        elif moved:
            say(f"部品 {c.id} の生成物が、作り直した物と違う: {'・'.join(moved[:5])}{' ほか' if len(moved) > 5 else ''}。手で直さず、{row['command']} で作り直して commit する")
        else:
            say(f"部品 {c.id} の生成物 {row['glob']}: {len(after)} 件を作り直し、差は無い")
        fine = fine and code == 0 and not moved
    return fine


def replay(root, g, c, base: str) -> bool:
    from stacks import red, rows
    if c.id not in red.own_parts(g):
        say(f"見ていない: 部品 {c.id} は試験の入口が無いので、赤を見直せない")
        return True
    done = red.replay(root, base, c.id)
    if not done:
        say(f"赤の見直し: この範囲に、部品 {c.id} の新しい確定が無い")
    for sha, res in done:
        say(f"確定のコミット {sha[:7]}（部品 {c.id}）: " + (res if isinstance(res, str) else f"取り出して走らせ直した\n\n{rows.to_markdown(res)}"))
    return all(not isinstance(res, str) and res["ok"] for _, res in done)


STEPS = {"prepare": prepare, "build": build, "lint": lint, "test": test, "generate": generate}


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=pathlib.Path(__file__).resolve().parents[2])
    ap.add_argument("command", choices=["list", "owner", *STEPS, "replay"])
    ap.add_argument("part", nargs="?")
    ap.add_argument("--all", action="store_true", help="自分で書いた部品の全部。1 つが落ちても残りを回す")
    ap.add_argument("--base", help="比べる元（PR の CI では base の先端）。replay には要る")
    ap.add_argument("--no-db", action="store_true", help="prepare で DB を起こさない（ほかの DB が動く job で）")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    try:
        g = guards.load(root)
        mine = [c for c in g.d.components if "bundle" not in c.data] if g else []
        names = [c.id for c in mine]
        old, held = {} if a.part == NONE else before(root, a.base), left(root)
        have = set(g.parts) if g else set(D.bundles())
        gone = [n for n in dict.fromkeys([*held, *old]) if n not in have]
        if a.command == "list":
            print(f"parts={json.dumps([*names, *gone] or [NONE])}")
            return 0
        if a.command == "owner" and a.part:
            c = g.component(a.part) if g else None
            print(c.id if c and c in mine else "", end="\n" if c and c in mine else "")
            return 0
        if a.command == "replay" and not a.base or a.command != "replay" and a.all == bool(a.part) or a.command == "replay" and not a.part:
            raise RuntimeError(f"{a.command} の引数が足りない（部品の名前か --all。replay は部品の名前と --base）")
        if a.part in gone or a.all and gone:
            lost = [a.part] if a.part else gone
            fine = True
            for n in lost:
                say(f"部品 {n} は今の定義に無い（消したか、名前を変えた）。" + (f"確定した UT が {held[n]} 件残っていて、どこでも走らない。定義に戻すか、先に仕様の改訂で確定を直す" if n in held else "確定した試験は無い"))
                fine = fine and (n not in held or a.command != "test")
            if a.part or not mine:
                return 0 if fine else 1
        else:
            fine = True
        if not mine and gone:
            raise RuntimeError(f"部品が無いと言えない。定義に無い部品 {'・'.join(gone)} が、確定の一覧に残る")
        if not mine and (a.all or a.part == NONE):
            print("案件が自分で書いた部品は無い（作り方の定義が無いか、同梱の部品だけ）")
            return 0
        if not a.all and a.part not in names:
            raise RuntimeError(f"部品 {a.part} は定義に無い（ある: {'・'.join(names) or '無し'}）")
        picked = mine if a.all else [g.parts[a.part]]
        if a.command == "replay":
            return 0 if replay(root, g, picked[0], a.base) else 1
        step = install if a.command == "prepare" and a.no_db else STEPS[a.command]
        done = [step(root, g, c) for c in picked]
        if a.command == "test" and (shut := [c.id for c in picked if old.get(c.id) and c.id in held and not (c.data.get("entry") or {}).get("test")]):
            say(f"部品 {'・'.join(shut)} は、{a.base} では走っていた確定した試験を、この変更で走らせなくした。試験の入口を戻す")
            fine = False
        return 0 if fine and all(done) else 1
    except MemoryError:
        raise
    except Exception as e:                    # 定義が使えない・比べる元が無い
        if isinstance(e, (AttributeError, ImportError)):
            e = f"{e}（汎用版の道具の新しい物と前の物が混ざっていないかを見る。案件が直した tools/ のファイルは、同期が前の物を残す）"
        elif not (isinstance(e, (RuntimeError, OSError)) or type(e).__module__.startswith("stacks")):
            raise
        print(f"parts: {e}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
