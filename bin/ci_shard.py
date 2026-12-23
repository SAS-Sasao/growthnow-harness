#!/usr/bin/env python3
"""ci_shard — 汎用版の CI で payload のテストを分けて同時に回すための、ファイルの分け方。

  python bin/ci_shard.py 1 3    # 3 つに分けた 1 組目のファイル（payload からの相対パス）を出す
  python bin/ci_shard.py        # 3 つに分けた結果と、組ごとの目安の秒を出す

payload/tests のテストのファイルを全部拾い、重いものから順に、その時点で一番軽い組へ入れる。拾ったファイルは必ずどれか 1 つの組に
入る（tests/harness/test_ci_shard.py が確かめる）。SECONDS は CI のログの --durations から写した目安で、古くなっても取りこぼしは
起きない（組の時間が偏るだけ）。表に無いファイルは DEFAULT 秒とみなす。
"""
from __future__ import annotations

import pathlib
import sys

PAYLOAD = pathlib.Path(__file__).resolve().parents[1] / "payload"
PATTERNS = ("test_*.py", "*_test.py")   # pytest の既定の python_files
DEFAULT = 5
SECONDS = {   # 目安（10 秒以上のファイル）
    "test_render.py": 135, "test_design_books.py": 80, "test_data_std.py": 65, "test_subsystems.py": 64,
    "test_estimate.py": 40, "test_spec_check.py": 36, "test_data_refs.py": 34, "test_render_forms.py": 34,
    "test_docstruct.py": 32, "test_infra_docs.py": 25, "test_wbs_sheet.py": 21, "test_render_prose.py": 21,
}


def files(payload: pathlib.Path = PAYLOAD) -> list[str]:
    """payload のテストのファイル（payload からの相対パス）。"""
    found = {p for pattern in PATTERNS for p in (payload / "tests").rglob(pattern)}
    return sorted(p.relative_to(payload).as_posix() for p in found)


def seconds(path: str) -> int:
    return SECONDS.get(path.rsplit("/", 1)[-1], DEFAULT)


def split(n: int, paths: list[str]) -> list[list[str]]:
    """paths を n 組に分ける。重いものから順に、一番軽い組へ入れる。"""
    groups: list[list[str]] = [[] for _ in range(n)]
    totals = [0] * n
    for path in sorted(paths, key=lambda p: (-seconds(p), p)):
        i = totals.index(min(totals))
        groups[i].append(path)
        totals[i] += seconds(path)
    return [sorted(g) for g in groups]


def main(argv: list[str]) -> int:
    if not argv:
        for i, group in enumerate(split(3, files()), 1):
            print(f"{i} 組目: {len(group)} ファイル・目安 {sum(map(seconds, group))} 秒")
            print("  " + "\n  ".join(group))
        return 0
    index, n = int(argv[0]), int(argv[1])
    group = split(n, files())[index - 1] if 1 <= index <= n else []
    if not group:   # 空のまま pytest に渡すと全件を回してしまう
        print(f"ci_shard: {index}/{n} 組目のファイルが無い", file=sys.stderr)
        return 1
    print("\n".join(group))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
