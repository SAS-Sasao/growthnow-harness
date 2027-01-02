#!/usr/bin/env python3
"""tech_words — 配る文（担当・Skill・決まり・手引き・雛形）の中の技術の名前を数え、分けの無い物を知らせる。

  uv run python bin/tech_words.py check [--root 場所]   分けの表（bin/tech-words.yaml）より増えた所を 1 行ずつ出す。増えていても 0 で終わる
  uv run python bin/tech_words.py list                  今の数を、ファイルと語ごとに出す（表に足すときに写す）
  uv run python bin/tech_words.py later                 後で直すとした所の一覧

汎用版は、Python と React のほかの技術でも案件を作れる。配る文が技術の名前を前提にしていると、担当がほかの技術の案件でもその
とおりに動く。技術の名前を足すときは、次のどれかにする。

  1. 作り方の定義を読む文に替える（技術の名前を書かない。読み替えの決まりは payload/.claude/rules/build-definition.md）
  2. 同じ行か、その節の見出しに「同梱の組み合わせ」と書いて限る
  3. 技術によらず正しい文（道具の動かし方・出典・例）なら、分けの表に数と理由を足す

汎用版の道具と試験の名前（tools/spec_check.py など）は数えない。終了コード: 0 = 終わり（知らせがあっても 0）/ 1 = 表の書き間違い。
"""
from __future__ import annotations

import argparse
import collections
import dataclasses
import os
import pathlib
import re
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
TABLE = "bin/tech-words.yaml"
MARK = "同梱の組み合わせ"
KINDS = ("そのまま", "後で直す")
SKIP = {".venv", "node_modules", "__pycache__"}
CODE = ("payload/tools", "payload/.claude/hooks", "payload/tests", "payload-infra", "bin", "tests")     # 名前を技術に数えない道具と試験の置き場
SCRIPT = re.compile(r"[\w./-]*?([\w-]+\.py)\b(?:::\w+)?")
RUN_TOOL = re.compile(r"\buv run (?:--\S+ \S+ )*(?:python )?(?=(?:tools|bin)/)")
HEADING = re.compile(r"(#{1,6}) ")


@dataclasses.dataclass(frozen=True)
class Notice:
    file: str
    word: str
    lines: list[int]
    now: int
    allowed: int

    def text(self) -> str:
        where = "・".join(f"{self.file}:{n}" for n in self.lines[:8]) + ("…" if len(self.lines) > 8 else "")
        return (f"技術の名前（{self.word}）が {self.now} 行ある（表は {self.allowed}）: {where} — 作り方の定義を読む文に替える・「{MARK}」と限る・"
                f"{TABLE} に理由を足す、のどれかにする")


def load(root: pathlib.Path) -> dict:
    return yaml.safe_load((root / TABLE).read_text(encoding="utf-8"))


def documents(root: pathlib.Path) -> list[str]:
    table = load(root)
    out = {p.relative_to(root).as_posix() for pattern in table["files"] for p in root.glob(pattern)
           if p.is_file() and not SKIP & set(p.relative_to(root).parts)}
    aside = {p.relative_to(root).as_posix() for t in table.get("tables") or [] for p in root.glob(t["file"])}
    return sorted(out - aside)


def _scripts(root: pathlib.Path) -> set[str]:
    return {p.name for d in CODE for p in (root / d).rglob("*.py") if not SKIP & set(p.parts)}


def _plain(line: str, scripts: set[str]) -> str:
    """汎用版の道具と試験の名前、その打ち方を除いた行。"""
    line = RUN_TOOL.sub(" ", line)
    return SCRIPT.sub(lambda m: " " if m[1] in scripts else m[0], line)


def _open_lines(text: str, markdown: bool) -> list[tuple[int, str]]:
    """「同梱の組み合わせ」と限っていない行（番号, 文）。限る印は、その行と、見出しならその節（下の段も）に効く。"""
    out, depth, fence = [], 0, ""
    for n, line in enumerate(text.splitlines(), 1):
        edge = re.match(r"\s*(```+|~~~+)", line) if markdown else None
        if edge and (not fence or edge[1].startswith(fence)):
            fence = "" if fence else edge[1]
        head = HEADING.match(line) if markdown and not fence else None
        if head and (not depth or len(head[1]) <= depth):
            depth = len(head[1]) if MARK in line else 0
        if not depth and MARK not in line:
            out.append((n, line))
    return out


def hits(root: pathlib.Path) -> dict[tuple[str, str], list[int]]:
    words = {k: re.compile(v) for k, v in load(root)["words"].items()}
    scripts, out = _scripts(root), collections.defaultdict(list)
    for name in documents(root):
        text = (root / name).read_text(encoding="utf-8")
        for n, line in _open_lines(text, name.endswith(".md")):
            plain = _plain(line, scripts)
            for word, pattern in words.items():
                if pattern.search(plain):
                    out[name, word].append(n)
    return dict(out)


def count(root: pathlib.Path) -> dict[tuple[str, str], int]:
    return {k: len(v) for k, v in hits(root).items()}


def _allowed(root: pathlib.Path) -> collections.Counter:
    out = collections.Counter()
    for e in load(root).get("entries") or []:
        for word, n in (e.get("counts") or {}).items():
            out[e.get("file"), word] += n if isinstance(n, int) else 0
    return out


def notices(root: pathlib.Path) -> list[Notice]:
    allowed = _allowed(root)
    return [Notice(f, w, lines, len(lines), allowed[f, w]) for (f, w), lines in sorted(hits(root).items()) if len(lines) > allowed[f, w]]


def problems(root: pathlib.Path) -> list[str]:
    """表の書き間違い。"""
    table, out = load(root), []
    words = set(table["words"])
    for t in table.get("tables") or []:
        if not str(t.get("why") or "").strip():
            out.append(f"tables の {t.get('file')}: why（理由）が無い")
    for e in table.get("entries") or []:
        at = f"entries の {e.get('file')}"
        if not (root / str(e.get("file"))).is_file():
            out.append(f"{at}: ファイルが無い")
        if e.get("kind") not in KINDS:
            out.append(f"{at}: kind は {'・'.join(KINDS)} のどれか")
        if not str(e.get("why") or "").strip():
            out.append(f"{at}: why（理由）が無い")
        counts = e.get("counts") or {}
        out += [f"{at}: words に無い語（{w}）" for w in counts if w not in words]
        if not counts or any(type(n) is not int or n < 1 for n in counts.values()):
            out.append(f"{at}: counts は「語: 行の数（1 以上）」で書く")
    return out


def later(root: pathlib.Path) -> list[str]:
    return [f"{e['file']}（{'・'.join(f'{w} {n} 行' for w, n in e['counts'].items())}）: {e['why']}"
            for e in load(root).get("entries") or [] if e.get("kind") == "後で直す"]


def report(found: list[Notice]) -> list[str]:
    """画面に出す行。GitHub の中では、PR の差分の所に見える注記の形にする。"""
    if os.environ.get("GITHUB_ACTIONS") == "true":
        return [f"::warning file={n.file},line={n.lines[-1]}::{n.text()}" for n in found]
    return [f"知らせ: {n.text()}" for n in found]


def main() -> int:
    ap = argparse.ArgumentParser(description="配る文の中の技術の名前を数え、分けの無い物を知らせる")
    ap.add_argument("command", choices=("check", "list", "later"))
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    a = ap.parse_args()
    wrong = problems(a.root)
    for p in wrong:
        print(f"誤り: {p}")
    if a.command == "list":
        for (f, w), lines in sorted(hits(a.root).items()):
            print(f"{f}\t{w}\t{len(lines)}\t{','.join(map(str, lines))}")
    elif a.command == "later":
        print("\n".join(later(a.root)) or "後で直す所は無い")
    else:
        found = notices(a.root)
        print("\n".join(report(found)) or f"tech_words: 分けの無い技術の名前は無い（{len(documents(a.root))} ファイル）")
    return 1 if wrong else 0


if __name__ == "__main__":
    sys.exit(main())
