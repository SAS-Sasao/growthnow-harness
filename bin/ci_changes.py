#!/usr/bin/env python3
"""ci_changes — PR で変わったファイルの一覧（標準入力、1 行 1 件）から、payload のテストの組を飛ばせるかを決める。

    git diff --name-only --no-renames HEAD^1 HEAD | python3 bin/ci_changes.py    # docs_only=true か false を出す

docs_only=true になるのは、変わったのが md か docs/ の下だけのとき。payload・payload-infra・bin・tests・.github の下は md でも数えない。
入口の頁と図（docs/index.html・docs/img/guide-entry*）も数えない（画面を描くテストを回すため）。
一覧が空のときは false（全件を回す）。docs_only=true でも根の tests は回す（CLAUDE.md・.claude の Skill の文言や docs の頁の表を
根の tests が確かめるため）。test_no_legacy_paths の ENFORCED に docs・.claude を足すときは、「文書だけ」の範囲を見直す。
"""
from __future__ import annotations

import sys

TESTED = ("payload/", "payload-infra/", "bin/", "tests/", ".github/")
SCREEN = ("docs/index.html", "docs/img/guide-entry")   # 入口の図。画面を描いて位置を見るテストは、文書だけの変更では飛ぶ html の job が回す


def docs_only(paths: list[str]) -> bool:
    return bool(paths) and all(not p.startswith(TESTED + SCREEN) and (p.startswith("docs/") or p.endswith(".md")) for p in paths)


def main() -> int:
    paths = [line for line in sys.stdin.read().splitlines() if line]
    print(f"docs_only={'true' if docs_only(paths) else 'false'}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
