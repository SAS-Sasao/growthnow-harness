"""red — 部品の契約の試験が、未実装の印だけで落ちること（正しい赤）を確かめる。赤の確かめの道具（red_check）と、CI の赤の見直しが使う。

  rows(root, g, paths, only)        # 対象のファイルごとの行 [{test, kind, reason}]。分けの名前は red_check と同じ
  replay(root, base, part)          # base からの範囲で試験を確定したコミットを取り出し、そこで足した UT が赤かを、もう一度走らせて見る

例外の種類や文からは推さない。落ちた試験の知らせに、定義の red.marker があるときだけ正しい赤とする。
印まで届かずに落ちた物は「未確認」にする（試験の打ち間違いと、値の違いを、どの技術でも見分けられる形が無い）。
道具や DB が無い・組み立てが落ちて結果が無いときは Unchecked を出す（赤とも、試験の誤りとも言わない）。
言語の名前はここに書かない（試験が止める）。
"""
from __future__ import annotations

import pathlib
import re
import subprocess
import tempfile

import id_shapes
from stacks import guards, results
from stacks import rows as R
from stacks.rows import BROKEN, GREEN, MISSING, UNSURE
from stacks.unit_numbers import Numbers

RUNS = "docs/00-project/runs"                 # 理由を書いて許した赤（red_allow）の置き場所


class Unchecked(RuntimeError):
    """走らせられず、確かめていない。"""


def own_parts(g) -> dict:
    """案件が自分で書いた部品（同梱でない物）のうち、試験の入口を持つ物。"""
    return {c.id: c for c in g.d.components if "bundle" not in c.data and (c.data.get("entry") or {}).get("test")}


def marks(g) -> list[str]:
    """案件が自分で書いた部品の、未実装の印の全部。"""
    return list(dict.fromkeys(m for c in g.d.components if "bundle" not in c.data for m in g.marks(c.id)))


def files_in(g, paths) -> dict[str, list[str]]:
    """対象の中の、自分の定義の部品の試験（部品 → ファイル）。"""
    parts, out = own_parts(g), {}
    for f in g.files():
        if g.kind(f) in ("test", "internal") and (c := g.component(f)) and c.id in parts and any(p in (".", f) or f.startswith(p.rstrip("/") + "/") for p in paths):
            out.setdefault(c.id, []).append(f)
    return out


def unlocked_files(root: pathlib.Path, g) -> list[str]:
    """まだ確定していない、自分の定義の部品の契約の試験。"""
    import test_lock
    held, parts = test_lock.held_files(test_lock.load(root)[0]), own_parts(g)
    return [f for f in g.files() if f not in held and g.kind(f) == "test" and (c := g.component(f)) and c.id in parts]


def numbers_in(text: str | None) -> set[int] | None:
    """-k の式にある UT の番号（無ければ None で、絞らない）。"""
    return {int(n) for n in re.findall(id_shapes.UT_IN_CODE, text)} or None if text else None


def _row(part: str, name: str, kind: str, reason: str) -> dict:
    return {"test": f"{part}::{name}", "kind": kind, "reason": reason}


def _split(cases: list, want: list[str], label) -> tuple[str, str]:
    """1 つの UT（か細部の試験）の分け。いくつかの試験に分かれていれば、全部が印で落ちたときだけ赤。"""
    for state, kind, why in ((results.PASS, GREEN, "実装の前から通る（何も確かめていないか、骨組みに答えがある）"), (results.SKIP, BROKEN, "飛ばした（走っていない）"),
                             (results.ODD, BROKEN, "合格とも落ちたとも言えない印")):
        if hit := [c for c in cases if c.state == state]:
            return kind, f"{why}: {hit[0].name}"
    if far := [c for c in cases if not any(m in c.text for m in want)]:
        return UNSURE, f"落ちたが、未実装の印（{'・'.join(want)}）まで届いていない（試験の書き間違いか、値の違い。人が確かめる）: {results._short(far[0].text, 200)}"
    return MISSING, f"未実装の印で落ちた（{label}）"


def check_part(root: pathlib.Path, g, c, files: list[str], only: set[int] | None = None, limit: float | None = None) -> list[dict]:
    """部品 c の試験を全部走らせ、files で足した UT が赤か、前からある UT が壊れていないかを見る。only があれば、その番号だけ。"""
    numbers, want, out, new, inner = Numbers(c), g.marks(c.id), [], set(), False
    for f in files:
        found = numbers.named((root / f).read_text(encoding="utf-8", errors="replace"))
        inner = inner or g.kind(f) == "internal"
        new |= found if g.kind(f) == "test" else set()
    if files and not new and not inner:
        return [_row(c.id, files[0], BROKEN, "試験の名前から UT の番号が読めない（UT-001 の形で書く。違う形なら定義の unit_id に書く）")]
    new = (new if only is None else new & only) if files else set(only or ())
    r = results.run(root, c, limit=limit)
    if r.bad:
        raise Unchecked(f"確かめていない（部品 {c.id}）: {'・'.join(r.bad)[:500]}。入口の出力: {results._short(r.tail)}")
    if r.code == 0 and any(x.state == results.FAIL for x in r.cases):
        out.append(_row(c.id, "（入口）", BROKEN, "落ちた試験があるのに、試験の入口が 0 で終わった（失敗を飲み込んでいる）"))
    for x in r.cases:
        if len(x.uts) > 1:
            out.append(_row(c.id, x.name, BROKEN, "1 つの試験の名前に UT が 2 つ以上ある（1 つずつの試験に分ける）"))
    alone = bool((c.data.get("red") or {}).get("isolate"))
    for n in sorted(new):
        name = f"UT-{n:03}"
        mine = [x for x in r.cases if n in x.uts]
        if alone and (not mine or _split(mine, want, name)[0] == UNSURE):      # 1 件の中断が残りを止める・理由が混ざる技術は、1 件ずつ走らせ直す
            again = results.run(root, c, [name], limit)
            mine = [x for x in again.cases if n in x.uts] or mine
        if not mine:
            how = f"走っていない（組み立ての失敗か、ほかの試験の中断。入口の終了コード {r.code}）: {results._short(r.tail)}"
            out.append(_row(c.id, name, BROKEN, how))
        else:
            out.append(_row(c.id, name, *_split(mine, want, mine[0].name)))
    for n in sorted(results.locked(root, g).get(c.id, set()) - new):           # 先に確定した UT は、通るか、まだ未実装の印で落ちる
        bad = [x for x in r.cases if n in x.uts and x.state == results.FAIL and not any(m in x.text for m in want)]
        if bad:
            out.append(_row(c.id, f"UT-{n:03}", BROKEN, f"前に確定した UT が落ちた: {results._short(bad[0].text, 200)}"))
    if inner:
        loose = [x for x in r.cases if not x.uts]
        if failed := [x for x in loose if x.state == results.FAIL]:
            out += [_row(c.id, x.name, *_split([x], want, x.name)) for x in failed]
        else:
            out += [_row(c.id, x.name, *_split([x], want, x.name)) for x in loose] or [_row(c.id, files[0], BROKEN, "番号の無い試験（細部の試験）が 1 件も走っていない")]
    return out


def rows(root: pathlib.Path, g, paths: list[str], only: set[int] | None = None, limit: float | None = None) -> list[dict]:
    parts = own_parts(g)
    return [r for name, files in files_in(g, paths).items() for r in check_part(root, g, parts[name], files, only, limit)]


# ---------------------------------------------------------------- 確定のコミットの上での見直し
def _git(root: pathlib.Path, *args: str) -> None:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True, text=True)
    if p.returncode:
        raise RuntimeError(f"git {' '.join(args[:2])}: {p.stderr.strip()[:300]}")


def at_commit(root: pathlib.Path, sha: str, part: str, uts: set[int], limit: float | None = None) -> list[dict]:
    """sha の時点の案件を別の場所に取り出し、部品の道具を入れて、uts が赤かを見る。"""
    with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
        there = pathlib.Path(tmp).resolve() / "at"
        _git(root, "clone", "-q", "--shared", "--no-checkout", str(root), str(there))
        _git(there, "checkout", "-q", "--detach", sha)
        g = guards.load(there)
        c = own_parts(g).get(part) if g else None
        if c is None:
            raise Unchecked(f"確かめていない（部品 {part}）: {sha[:7]} の時点の定義に、試験の入口を持つこの部品が無い")
        try:
            _ready(there, c, pathlib.Path(tmp) / "setup", limit or results.limit_of(c))
            return check_part(there, g, c, [], uts, limit)
        finally:
            if results.environment_of(c):                          # DB は写しのために別に起こした物なので、データごと消す
                code, tail = results.environment_run(there, c, "down", 120)
                if code != 0:
                    print(f"赤の見直しで起こした DB を片付けられない: {results._short(tail)}")


def _ready(there: pathlib.Path, c, place: pathlib.Path, limit: float) -> None:
    """取り出した案件の道具と DB をそろえ、組み立てる。GITHUB_ENV を空にするのは、片付ける DB のつなぐ先を後の段に渡さないためである。"""
    entry = c.data["entry"]
    steps = [("setup", lambda: results.environment_run(there, c, "prepare", results.WAIT, {"GITHUB_ENV": ""}))] if results.environment() else \
        [("setup", lambda: results.launch(there, entry["setup"], [str(place)], limit))] if entry.get("setup") else []
    if entry.get("build"):
        steps.append(("build", lambda: results.launch(there, entry["build"], limit=limit)))
    place.mkdir()
    for name, step in steps:
        code, tail = step()
        if code != 0:
            raise Unchecked(f"確かめていない（部品 {c.id}）: 用意（{name}）が落ちた: {results._short(tail)}")


def replay(root: pathlib.Path, base: str, part: str, limit: float | None = None) -> list[tuple[str, dict | str]]:
    """[(確定のコミット, 赤の確かめの結果。走らせられなければ、その理由の文)]。その部品の UT を新しく確定したコミットを、全部見る。

    骨組みの後の最初の確定だけでなく全部を見るのは、骨組みを 2 つ続けて置いたとき、2 つ目の答えが見直されないためである。"""
    import loop_check
    g = loop_check.definition_of(root)
    order = loop_check.Order(root, g, loop_check.commits(root, base))
    allow, out = [a for p in sorted((root / RUNS).glob("*.yaml")) for a in R.read_allow(p)], []
    for c in order.cs:
        uts = {n for n, _ in order.gained(c).get(part, ("", set()))[1]}
        if uts:
            try:
                found = at_commit(root, c["sha"], part, uts, limit)
            except Unchecked as e:
                out.append((c["sha"], str(e)))
                continue
            out.append((c["sha"], R.count(found, R.allow(found, allow))))
    return out
