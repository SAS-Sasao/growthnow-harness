"""loop_fresh — 新しい実装のファイルに、新しい赤か、読んでいる確定した試験があるか（loop_check.py の DL6・DL10 が使う。自分では何も書かない）。

コミットの題と並びだけを見ると、もう緑の番号の題や refactor の題で、試験の無い実装を足しても普通の周に見える。
  again   新しい実装のファイルを足した緑のコミットで、題の UT の番号のどれにも、直前の緑より後の赤が無い（DL6。止める）
  unread  範囲で足した実装のファイルのうち、確定した試験からたどれない物（DL10。知らせるだけ）。たどり方は、試験が名前を書いた実装と、
          比べる元からある実装を始まりにして、ファイルの名前が中に出るかを順に見る。文字の照合なので、読まれているのに言う・言わないの両方があり得る
"""
from __future__ import annotations

import pathlib
import re
import subprocess

import test_lock

GREEN = re.compile(r"^(feat|fix): 緑[ 　]")
CODE = (".py", ".ts", ".tsx", ".js", ".jsx", ".mjs", ".cjs", ".vue", ".svelte", ".go", ".java", ".kt", ".cs", ".rb", ".php", ".rs", ".swift", ".scala")
PLACE = ("__init__", "index", "main", "mod", "page", "route", "layout")          # 名前でなく、置いたフォルダの名前で読まれるファイル


def _git(root: pathlib.Path, *args: str) -> str:
    p = subprocess.run(["git", "-C", str(root), *args], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else ""


def _has(text: str, n: int) -> bool:
    """試験のファイルの中身に、UT の番号 n の試験があるか。"""
    return bool(re.search(rf"(?<![A-Za-z])UT[-_]?0*{n}(?!\d)", text, re.I))


def _tests(root: pathlib.Path, rev: str, n: int, is_test) -> list[str]:
    said = _git(root, "grep", "-l", "-z", "-I", "-i", "-E", f"UT[-_]?0*{n}([^0-9]|$)", rev).split("\0")
    return [f for x in said if (f := x.partition(":")[2]) and is_test(f)]


def again(root: pathlib.Path, base: str, cs: list[dict], i: int, ids: list[int], impl, is_test) -> list[str]:
    """i 番目の緑のコミットが足した実装のファイル。題の番号のどれかに新しい赤があるか、初めての緑なら空。"""
    new = [f for f, st in cs[i]["files"].items() if st == "A" and impl(f) and f.endswith(CODE) and _git(root, "show", f"{cs[i]['sha']}:{f}").strip()]
    if not new or not ids:
        return []
    for n in ids:
        last = max((j for j in range(i) if GREEN.match(cs[j]["title"]) and _has(cs[j]["title"], n)), default=None)
        if any(is_test(f) and st != "D" and _has(_git(root, "show", f"{c['sha']}:{f}"), n) for c in cs[0 if last is None else last + 1:i] for f, st in c["files"].items()):
            return []                                             # 直前の緑より後に、この番号の赤がある
        if last is None:
            green = _git(root, "log", "-1", "-i", "-E", "--format=%H", f"--grep=^(feat|fix): 緑.*UT[-_]?0*{n}([^0-9]|$)", base).strip()
            tests = _tests(root, base, n, is_test)
            if not green or tests and _git(root, "log", "-1", "--format=%H", f"{green}..{base}", "--", *tests).strip():
                return []                                         # まだ 1 度も緑になっていないか、比べる元の中で赤を足してある
    return new


def _names(path: str) -> set[str]:
    p = pathlib.PurePosixPath(path)
    return {p.parent.name if p.name.split(".")[0] in PLACE else p.name.split(".")[0]}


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
    left = {f: _names(f) for f in new}
    while hit := [f for f, names in left.items() if names & seen]:
        for f in hit:
            del left[f]
            seen |= words(f)
    return sorted(left)
