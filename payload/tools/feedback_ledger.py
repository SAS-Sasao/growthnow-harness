#!/usr/bin/env python3
"""feedback_ledger — 人の指摘の台帳（docs/00-project/lead/feedback.yaml）の流れ漏れを見る。

人の指摘を受けたら Skill `feedback-intake` の手順で 1 行足す。どの案件にも要る指摘（仕分け a・c）は、
汎用版への要望（docs/00-project/harness-feedback.yaml の HF）に上げて、その番号を行き先に書く（案件から汎用版へ戻る道）。

  uv run python tools/feedback_ledger.py check                    # 案件の台帳（落ちれば終了コード 1）
  uv run python tools/feedback_ledger.py check --file F --home    # 汎用版を直す側の手元の台帳（行き先は backlog の番号・PR・作業の枝）

見ること（FL1〜FL7）: FL1 欄の空き / FL2 仕分けは a〜d / FL3 a・c の行き先（案件は在る HF、手元は backlog か PR）/
FL4 止めるが無いなら「なし: 理由」/ FL5 2 回目は在る前の行と上げた対策（stronger）/ FL6 番号の重なり /
FL7 統括が自分で気づいた問題の行（by: self）は実測（measured）と効果の測り方（measure）。
案件リードの Stop の hook が回す lead_authority.py verify もこれを呼ぶ（Skill の hooks は担当の中では効かないので、設定の hook 側で止める）。
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
from id_shapes import HF_RE  # noqa: E402
import source_yaml as yaml  # noqa: E402

LEDGER = "docs/00-project/lead/feedback.yaml"
HF = "docs/00-project/harness-feedback.yaml"
REQUIRED = ("said", "purpose", "sort", "dest", "stop", "cause")
BY = ("person", "self")    # 人の指摘（既定）か、統括が自分で気づいた問題か
SELF_REQUIRED = ("measured", "measure")
SORTS = {"a": "どの案件にも要る進め方・道具", "b": "人ごとの好み", "c": "汎用版を直す人だけ", "d": "その案件だけ"}
HOME_DEST = re.compile(r"\bbacklog\s*\d+|PR\s*#\d+|#\d+\b|\b(?:feat|fix|docs|chore)/\S+")   # 番号の前は作業の枝


def _items(path: pathlib.Path) -> list[dict]:
    if not path.is_file():
        return []
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    items = data.get("items") if isinstance(data, dict) else data
    return [i for i in items or [] if isinstance(i, dict)]


def _text(v) -> str:
    return " ".join(str(v or "").split())


def check_file(path: pathlib.Path, hf_ids: set[str] | None = None, home: bool = False) -> list[str]:
    """台帳 1 つの流れ漏れ。hf_ids は案件の要望の台帳にある HF の番号（home=False のとき使う）。"""
    rows, fails, seen = _items(path), [], {}
    for n, r in enumerate(rows):
        rid = _text(r.get("id")) or f"{n + 1} 行目"
        if rid in seen:
            fails.append(f"{rid}: 番号が重なっている（FL6）")
        seen[rid] = n
        empty = [k for k in REQUIRED if not _text(r.get(k))]
        if empty:
            fails.append(f"{rid}: 欄が空（FL1）: {', '.join(empty)}")
        sort = _text(r.get("sort"))
        if sort and sort not in SORTS:
            fails.append(f"{rid}: sort は a〜d（FL2）: {sort}")
        dest = _text(r.get("dest"))
        if sort in ("a", "c") and dest:
            if home:
                if not (HOME_DEST.search(dest) or HF_RE.search(dest)):
                    fails.append(f"{rid}: どの案件にも要る指摘の行き先が backlog の番号・PR・作業の枝でない（FL3）: {dest}")
            else:
                ids = set(HF_RE.findall(dest))
                if not ids:
                    fails.append(f"{rid}: どの案件にも要る指摘を汎用版への要望（{HF} の HF）に上げていない（FL3）。"
                                 "案件の中で直しただけでは、ほかの案件の統括に届かない")
                elif missing := sorted(ids - (hf_ids or set())):
                    fails.append(f"{rid}: 行き先の {', '.join(missing)} が {HF} に無い（FL3）")
        by = _text(r.get("by")) or "person"
        if by not in BY:
            fails.append(f"{rid}: by は person か self（FL7）: {by}")
        elif by == "self" and (lack := [k for k in SELF_REQUIRED if not _text(r.get(k))]):
            fails.append(f"{rid}: 自分で気づいた問題は実測と効果の測り方を書く（FL7）: {', '.join(lack)}")
        stop = _text(r.get("stop"))
        if stop.startswith("なし") and not re.sub(r"^なし\s*[:：]?", "", stop).strip():
            fails.append(f"{rid}: 止める検査が無いなら「なし: 理由」と書く（FL4）")
        if prev := _text(r.get("repeat_of")):
            if prev not in seen or seen[prev] >= n:
                fails.append(f"{rid}: 2 回目の元の {prev} が前の行に無い（FL5）")
            if not _text(r.get("stronger")):
                fails.append(f"{rid}: 2 回目は前の対策が効いていない。上げた対策を stronger に書く（指示の文 → 道具 → 検査。FL5）")
    return fails


def check(root: pathlib.Path) -> list[str]:
    """案件の台帳。無ければ何も言わない。"""
    root = pathlib.Path(root)
    hf = {_text(i.get("id")) for i in _items(root / HF)}
    return check_file(root / LEDGER, hf)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    sub = ap.add_subparsers(dest="cmd", required=True)
    c = sub.add_parser("check")
    c.add_argument("--root", default=".")
    c.add_argument("--file", help="台帳のファイル（既定は案件の台帳）")
    c.add_argument("--home", action="store_true", help="汎用版を直す側の手元の台帳として見る")
    a = ap.parse_args(argv)
    fails = check_file(pathlib.Path(a.file), home=a.home) if a.file else check(pathlib.Path(a.root))
    for f in fails:
        print(f"- {f}")
    print(f"feedback_ledger: {len(fails)} 件")
    return 1 if fails else 0


if __name__ == "__main__":
    sys.exit(main())
