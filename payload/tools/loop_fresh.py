"""loop_fresh — 新しい実装のファイルに、新しい赤か、読んでいる確定した試験があるか（loop_check.py の DL6・DL10 が使う。自分では何も書かない）。

コミットの題と並びだけを見ると、もう緑の番号の題や refactor の題で、試験の無い実装を足しても普通の周に見える。
  again   新しい実装のファイルを足した緑のコミットで、題の UT の番号のどれにも、直前の緑より後の赤が無い（DL6。止める）
  unread  範囲で足した実装のファイルのうち、確定した試験からたどれない物（DL10。知らせるだけ）。たどり方は、試験が名前を書いた実装と、
          比べる元からある実装を始まりにして、ファイルの名前が中に出るかを順に見る。文字の照合なので、読まれているのに言う・言わないの両方があり得る
"""
from __future__ import annotations

import functools
import pathlib
import re
import subprocess

import id_shapes
import test_lock

GREEN = re.compile(r"^(feat|fix): 緑[ 　]")
CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".go", ".java", ".kt", ".cs", ".rb", ".php", ".rs", ".swift", ".scala")
PLACE = ("__init__", "index", "main", "mod", "page", "route", "layout")          # 名前でなく、置いたフォルダの名前で読まれるファイル


def _git(root: pathlib.Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""


def _has(text: str, n: int) -> bool:
    """題か、試験のファイルの中身に、UT の番号 n があるか（test_UT_012_… も UT-012 も読む）。"""
    return any(int(x) == n for shape in (id_shapes.UT_IN_CODE, id_shapes.TEST_NAME_UT) for x in re.findall(shape, text))


@functools.lru_cache(maxsize=8)
def _greens(root: pathlib.Path, rev: str) -> list[tuple[str, str]]:
    """rev までの緑のコミット（新しい順）の (番号, 題)。"""
    return [(sha, title) for line in _git(root, "log", "-E", "--format=%H%x09%s", "--grep=^(feat|fix): 緑", rev).splitlines()
            for sha, _, title in [line.partition("\t")] if GREEN.match(title)]


def _tests(root: pathlib.Path, rev: str, n: int, is_test) -> dict[str, str]:
    """rev にある、UT の番号 n の試験のファイルと、その中身の番号。"""
    said = _git(root, "grep", "-l", "-z", "-I", "-F", "-e", str(n), rev).split("\0")
    return {f: _git(root, "rev-parse", f"{rev}:{f}").strip() for x in said
            if (f := x.partition(":")[2]) and is_test(f) and _has(_git(root, "show", f"{rev}:{f}"), n)}


def again(root: pathlib.Path, base: str, cs: list[dict], i: int, ids: list[int], impl, is_test) -> list[str]:
    """i 番目の緑のコミットが足した実装のファイル。題の番号のどれかが初めての緑か、直前の緑の後に試験が変わっていれば空。
    赤のコミットの数でなく、緑の時と今の試験の中身を比べる（変えて元に戻しただけの赤を、新しい赤に数えない）。"""
    sha = cs[i]["sha"]
    new = [f for f, st in cs[i]["files"].items() if st != "D" and impl(f) and f.endswith(CODE)
           and _git(root, "show", f"{sha}:{f}").strip() and not _git(root, "show", f"{sha}^:{f}").strip()]
    if not new or not ids:
        return []
    for n in ids:
        before = [(c["sha"], c["title"]) for c in reversed(cs[:i]) if GREEN.match(c["title"])] + _greens(root, _git(root, "rev-parse", base).strip())
        green = next((s for s, title in before if _has(title, n)), None)
        if not green or _tests(root, f"{sha}^", n, is_test) != _tests(root, green, n, is_test):
            return []
    return new


def _names(path: str) -> set[str]:
    """そのファイルを読む側が書く名前。Go はファイルでなくフォルダ（package）の名前で読む。"""
    p = pathlib.PurePosixPath(path)
    return {p.parent.name if p.name.split(".")[0] in PLACE or p.suffix == ".go" else p.name.split(".")[0]}


def unread(root: pathlib.Path, base: str, cs: list[dict], impl) -> list[str]:
    """範囲で足して今もある実装のファイルのうち、確定した試験からたどれない物。確定した試験が無ければ見ない。"""
    new = {f for c in cs for f, st in c["files"].items() if st == "A" and impl(f) and f.endswith(CODE)}
    new = {f for f in new if (root / f).is_file() and (root / f).read_text(encoding="utf-8", errors="replace").strip()}
    held = [f for f in test_lock.held_files(test_lock.load(root)[0]) if (root / f).is_file()] if new else []
    if not held:
        return []
    old = [f for f in _git(root, "ls-tree", "-r", "-z", "--name-only", base).split("\0") if f.endswith(CODE) and impl(f) and f not in new and (root / f).is_file()]
    words = lambda f: set(re.findall(r"[\w-]+", (root / f).read_text(encoding="utf-8", errors="replace")))  # noqa: E731
    seen = set().union(*map(words, [*held, *old]))
    beside = {f.rpartition("/")[0] for f in held if f.endswith(".go")}              # Go は、同じフォルダの試験が名前を書かずに読む
    left = {f: _names(f) for f in new if not (f.endswith(".go") and f.rpartition("/")[0] in beside)}
    while hit := [f for f, names in left.items() if names & seen]:
        for f in hit:
            del left[f]
            seen |= words(f)
    return sorted(left)
