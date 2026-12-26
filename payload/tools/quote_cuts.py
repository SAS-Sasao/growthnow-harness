#!/usr/bin/env python3
"""quote_cuts — spec_check の Y5（流れの書き方で、引用符の無い値がカンマで切れた所）を、値の全体を一重引用符で包んで直す。

使い方:
  uv run python tools/quote_cuts.py           # 書き換えずに、直す差分を出す
  uv run python tools/quote_cuts.py --write   # 書き換える（元に戻すのは Git）

直すのは project.yaml・docs/・specs/ の YAML。包む所のほかは 1 字も変えない（BOM と改行の形も保つ）。
書く前に YAML の構造を比べ、切れていた値が 1 つになる所のほかに違いがあるファイルは書かない。
コメント・引用符の付いた値・アンカーが混じる所は直さず、「手で直す」と知らせる。
終了コード: 手で直す所が残れば 1。ほかは 0。
"""
from __future__ import annotations

import argparse
import difflib
import pathlib
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import spec_check  # noqa: E402


def _shape(text: str) -> list[tuple[str, str | None]]:
    """YAML の構造（出来事の種類と値の並び）。"""
    return [(type(e).__name__, getattr(e, "value", None)) for e in spec_check.yaml_events(text)]


def fix(text: str) -> tuple[str, int, list[spec_check.Cut]]:
    """(直した文, 直した件数, 手で直す所)。直した結果の構造が思ったとおりでなければ ValueError。"""
    cuts = spec_check.flow_cuts(text)
    auto = [c for c in cuts if not c.manual]
    new, expected = text, _shape(text) if auto else []
    for c in sorted(auto, key=lambda c: c.start, reverse=True):   # 後ろから直すと、前の位置がずれない
        new = new[:c.start] + spec_check.quoted(c.value) + new[c.end:]
    for c in sorted(auto, key=lambda c: c.events[0], reverse=True):
        expected[c.events[0]:c.events[1] + 1] = [("ScalarEvent", c.value)]
    if auto and _shape(new) != expected:
        raise ValueError("直すと、ほかの所の読み方が変わる")
    return new, len(auto), [c for c in cuts if c.manual]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--write", action="store_true", help="書き換える（無ければ差分を出すだけ）")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    fixed, files, manual = 0, 0, []
    for p in sorted({p for g in spec_check.FLOW_GLOBS for p in root.glob(g)}):
        rel = p.relative_to(root).as_posix()
        try:
            raw = p.read_bytes().decode("utf-8")
            bom = "\ufeff" if raw.startswith("\ufeff") else ""
            text = raw[len(bom):]
            new, n, rest = fix(text)
        except (UnicodeDecodeError, ValueError, yaml.YAMLError) as e:
            manual.append(f"{rel}: {str(e).splitlines()[0]}")
            continue
        manual += [f"{rel}: {c.line} 行（{c.manual}）: {c.value}" for c in rest]
        if not n:
            continue
        fixed, files = fixed + n, files + 1
        if a.write:
            p.write_bytes((bom + new).encode("utf-8"))
        else:
            sys.stdout.writelines(difflib.unified_diff(text.splitlines(keepends=True), new.splitlines(keepends=True),
                                                       f"a/{rel}", f"b/{rel}", n=0))
            print()
    for m in manual:
        print(f"手で直す: {m}")
    if a.write and fixed:
        print(f"quote_cuts: 直した {fixed} 件（{files} ファイル）。差分を確かめて spec_check を回す")
    elif fixed:
        print(f"quote_cuts: 直せる {fixed} 件（{files} ファイル）。まだ書き換えていない（--write で書く）")
    elif not manual:
        print("quote_cuts: 直す所は無い")
    return 1 if manual else 0


if __name__ == "__main__":
    sys.exit(main())
