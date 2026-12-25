#!/usr/bin/env python3
"""ci_shard — CI でテストを分けて同時に回すための、ファイルの分け方。案件の CI と汎用版の CI が同じものを使う。

    python3 tools/ci_shard.py 1 4 --under tests/tools                  # 4 つに分けた 1 組目のファイルを出す
    python3 tools/ci_shard.py 1 1 --under tests/tools --scope light    # 重いファイル（tools/ci_scope.py の HEAVY）を外して出す
    CI_SCOPE=auto python3 tools/ci_shard.py --plan --under tests/tools   # 範囲と組の数を決めて、GitHub Actions の出力の形で出す
    python3 tools/ci_shard.py                                          # SHARDS 組に分けた結果と、組ごとの目安の秒を出す

テストのファイルを全部拾い、重いものから順に、その時点で一番軽い組へ入れる。拾ったファイルは必ずどれか 1 つの組に入る。
SECONDS は CI のログの --durations から写した目安で、古くなっても取りこぼしは起きない（組の時間が偏るだけ）。
表に無いファイルは DEFAULT 秒とみなす。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys

import ci_scope

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATTERNS = ("test_*.py", "*_test.py")   # pytest の既定の python_files
SHARDS = 6   # 全部を回すときの組の数。増やすと同時に使う実行環境が増える（ほかの PR の待ちになる）
DEFAULT = 3
SECONDS = {   # 目安（10 秒以上のファイル。2026-12-25 に 4 並びの worksteal で測った --durations の合計）
    "test_render.py": 943, "test_design_books.py": 777, "test_doc_import.py": 721, "test_migrate.py": 591,
    "test_spec_check.py": 545, "test_data_std.py": 525, "test_func_design.py": 471, "test_test_lock.py": 404,
    "test_roundtrip.py": 315, "test_wbs_sheet.py": 299, "test_common_scan.py": 284, "test_blank_templates.py": 257,
    "test_render_forms.py": 255, "test_subsystems.py": 189, "test_relayout.py": 178, "test_system_flow.py": 176,
    "test_cloud_figure.py": 154, "test_render_human.py": 110, "test_review_sheet.py": 109, "test_estimate.py": 107,
    "test_pj_dev.py": 83, "test_design_trace.py": 83, "test_pj_documents.py": 80, "test_render_slides.py": 73,
    "test_docstruct.py": 71, "test_business_overview.py": 69, "test_mig_books.py": 64, "test_mig_design.py": 64,
    "test_id_shapes.py": 59, "test_doc_style.py": 48, "test_deliverable_spec.py": 48, "test_flow_detour.py": 46,
    "test_pj_manage.py": 38, "test_wbs_sync.py": 38, "test_visual_check.py": 36, "test_infra_docs.py": 21,
    "test_flow_sheet.py": 20, "test_estimate_amounts.py": 19, "test_red_check.py": 17, "test_review_summary.py": 16,
    "test_req_ready.py": 16, "test_gen_fingerprint.py": 15, "test_wbs_deps.py": 15, "test_data_model.py": 15,
    "test_common_check.py": 13, "test_wbs_catalog.py": 12, "test_line_breaks.py": 11, "test_inquiries.py": 11,
    "test_data_refs.py": 10, "test_render_prose.py": 10,
}


def files(root: pathlib.Path = ROOT, under: str = "tests") -> list[str]:
    """under の下のテストのファイル（root からの相対パス）。"""
    found = {p for pattern in PATTERNS for p in (root / under).rglob(pattern)}
    return sorted(p.relative_to(root).as_posix() for p in found)


def in_scope(paths: list[str], scope: str) -> list[str]:
    """light は tools/ci_scope.py の HEAVY を外す。full は全部。"""
    heavy = {f"tests/tools/{name}" for name in ci_scope.HEAVY} if scope == "light" else set()
    return [p for p in paths if p not in heavy]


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


def plan(under: str) -> list[str]:
    """workflow の前の job が使う。scope（範囲）・count（組の数）・shards（matrix に渡す番号）。ファイルが無ければ空。"""
    why, _ = ci_scope.decide(ROOT)
    scope = "full" if why else "light"
    count = min(SHARDS if why else 1, len(in_scope(files(ROOT, under), scope)))
    if not count:   # tests/tools は必ず配る。0 組で成功を返すと、1 本も回らないまま必須の検査が緑になる
        print(f"ci_shard: {under} にテストのファイルが無い。消したか、名前を変えていないか確かめる", file=sys.stderr)
        return []
    print(f"ci_shard: {why or 'ふだんの範囲（重いテストを外す）'}。{count} 組で回す", file=sys.stderr)
    return [f"scope={scope}", f"count={count}", f"shards={json.dumps(list(range(1, count + 1)))}"]


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="CI のテストのファイルを組に分ける")
    ap.add_argument("index", type=int, nargs="?", help="何組目か（1 から）。無ければ全部の組を出す")
    ap.add_argument("count", type=int, nargs="?", default=SHARDS, help="組の数")
    ap.add_argument("--under", default="tests", help="拾うフォルダ")
    ap.add_argument("--scope", choices=("full", "light"), default="full")
    ap.add_argument("--plan", action="store_true", help="範囲と組の数を決めて出す")
    a = ap.parse_args(argv)
    if a.plan:
        out = plan(a.under)
        if out:
            print("\n".join(out))
        return 0 if out else 1
    paths = in_scope(files(ROOT, a.under), a.scope)
    groups = split(a.count, paths) if a.count > 0 else []
    if a.index is None:
        for i, group in enumerate(groups, 1):
            print(f"{i} 組目: {len(group)} ファイル・目安 {sum(map(seconds, group))} 秒")
            print("  " + "\n  ".join(group))
        return 0
    group = groups[a.index - 1] if 1 <= a.index <= a.count else []
    if not group:   # 空のまま pytest に渡すと全件を回してしまう
        print(f"ci_shard: {a.index}/{a.count} 組目のファイルが無い", file=sys.stderr)
        return 1
    print("\n".join(group))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
