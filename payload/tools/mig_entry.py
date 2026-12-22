#!/usr/bin/env python3
"""mig_entry — /mig-team の入口の確かめ。案件種別と対象のまとまりを project.yaml から読み、回してよいかを出す（AI を使わない）。

  python tools/mig_entry.py [--source 現行資産のパス]

- 案件種別（tools/case_type.py）がマイグレか混在なら通る。混在は scopes の type: マイグレ のまとまりだけが対象
- --source を渡したら、ディレクトリがあり、案件のリポジトリの外にあることを確かめる（現行のソースはリポジトリに入れない）
- 終わりの値: 0 = 回してよい / 1 = 止める（理由を出す）
"""
from __future__ import annotations

import argparse
import pathlib
import sys

import case_type

ROOT = pathlib.Path(__file__).resolve().parent.parent


def targets(project: dict) -> list[dict]:
    """対象のまとまり [{area, method, data_migration}]。混在は type: マイグレ だけ。scopes の無いマイグレは案件の全体 1 つ。"""
    whole = case_type.data_migration(project)
    rows = [x for x in case_type.scopes(project) if str(x.get("type") or "").strip() == "マイグレ"]
    if not rows and case_type.kind(project) == "マイグレ":
        rows = [{"area": "案件の全体"}]
    return [{"area": str(x.get("area") or "").strip() or "（名前なし）", "method": str(x.get("method") or "").strip(),
             "data_migration": str(x.get("data_migration") or "").strip() or whole} for x in rows]


def check(root: pathlib.Path, source: str = "") -> tuple[list[str], list[dict]]:
    """(止める理由, 対象のまとまり)。理由が空なら回してよい。"""
    root = pathlib.Path(root)
    project = case_type.load(root)
    kind = case_type.kind(project)
    why: list[str] = []
    if kind == "スクラッチ":
        why.append("案件種別がスクラッチ（project_type: standard）で、マイグレのまとまりが無い。移し替えがあるなら、PJ 管理で"
                   " project_type を migration にする（混在は scopes にまとまりごとの種別を書く）")
    elif kind == "未定":
        why.append("案件種別が未定（project.yaml の project_type が未記入）。PJ 管理で案件種別を確定する")
    got = targets(project) if kind in ("マイグレ", "混在") else []
    if kind in ("マイグレ", "混在") and not got:
        why.append("scopes に type: マイグレ のまとまりが無い")
    if source:
        p = pathlib.Path(source).expanduser()
        if not p.is_dir():
            why.append(f"現行資産のパス {source} がディレクトリとして無い")
        elif p.resolve() == root.resolve() or root.resolve() in p.resolve().parents:
            why.append(f"現行資産のパス {source} が案件のリポジトリの中にある。現行のソースはリポジトリに入れず、外に置く")
        elif p.resolve() in root.resolve().parents:
            why.append(f"現行資産のパス {source} の中に案件のリポジトリがある。一式だけを置いたディレクトリを指す")
    return why, got


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--source", default="", help="現行資産を置いたディレクトリ（案件のリポジトリの外）")
    a = ap.parse_args(argv)
    why, got = check(pathlib.Path(a.root), a.source)
    project = case_type.load(pathlib.Path(a.root))
    print(f"mig_entry: 案件種別 {case_type.kind(project)}・データ移行 {case_type.data_migration(project)}")
    if why:
        for w in why:
            print(f"mig_entry: 止める — {w}", file=sys.stderr)
        return 1
    print("対象のまとまり:")
    for t in got:
        print(f"- {t['area']}（方式: {t['method'] or '未確定。段 0 の後に人が確定する'}・データ移行: {t['data_migration']}）")
    return 0


if __name__ == "__main__":
    sys.exit(main())
