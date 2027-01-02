#!/usr/bin/env python3
"""ci_shard — CI でテストを分けて同時に回すための、ファイルの分け方。案件の CI と汎用版の CI が同じものを使う。

    python3 tools/ci_shard.py 1 4 --under tests/tools                  # 4 つに分けた 1 組目のファイルを出す
    python3 tools/ci_shard.py 1 1 --under tests/tools --scope light    # 重いファイル（tools/ci_scope.py の HEAVY）を外して出す
    CI_SCOPE=auto python3 tools/ci_shard.py --plan --under tests/tools   # 範囲と組の数を決めて、GitHub Actions の出力の形で出す
    python3 tools/ci_shard.py --measured pytest.txt                    # pytest の出力（--durations=0）を目安と比べ、大きなずれを知らせる
    python3 tools/ci_shard.py                                          # SHARDS 組に分けた結果と、組ごとの目安の秒を出す

テストのファイルを全部拾い、重いものから順に、その時点で一番軽い組へ入れる。拾ったファイルは必ずどれか 1 つの組に入る。
SECONDS は CI のログの --durations から写した目安で、古くなっても取りこぼしは起きない（組の時間が偏るだけ）。
表に無いファイルは DEFAULT 秒とみなす。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

import ci_scope

ROOT = pathlib.Path(__file__).resolve().parents[1]
PATTERNS = ("test_*.py", "*_test.py")   # pytest の既定の python_files
SHARDS = 6   # 案件の CI で全部を回すときの組の数（汎用版の CI は .github/workflows/ci.yml の matrix の数）。増やすと同時に使う実行環境が増える（ほかの PR の待ちになる）
GROUP_SECONDS = 1200   # ふだんの PR の 1 組の量（目安の秒の合計。4 本並べて 5 分、混む日で 12 分ほど）
DEFAULT = 3
DRIFT_RATIO, DRIFT_SECONDS = 2, 60   # 目安の見直しを知らせるずれ（2 倍以上で、差が 60 秒以上）
DURATION = re.compile(r"^\s*([\d.]+)s (?:call|setup|teardown)\s+(\S+?\.py)::", re.M)
SECONDS = {   # 目安（10 秒以上のファイル。2027-01-02 の汎用版の CI の 2 回の、--durations の合計の平均。案件の CI の実行環境（x86）に合わせて 1.24 倍）
    "test_doc_map_fit.py": 326, "test_internal_pages.py": 293, "test_after_guard.py": 460, "test_after_guard_view.py": 115, "test_render.py": 238, "test_design_books.py": 210,
    "test_doc_import.py": 161, "test_keep_human_files.py": 152, "test_change_replay.py": 136, "test_system_flow.py": 124,
    "test_plan_review_trace.py": 94, "test_plan_review_history.py": 92, "test_roundtrip.py": 89, "test_change_chain.py": 87,
    "test_render_forms.py": 83, "test_anchor_sheet.py": 80, "test_er_sheets.py": 78, "test_test_lock.py": 78,
    "test_onboarding.py": 76, "test_func_design.py": 69, "test_plan_review_matrix.py": 63, "test_guard_targets.py": 59,
    "test_review_sheet.py": 57, "test_render_jobs.py": 56, "test_cloud_figure.py": 55, "test_plan_review_judge.py": 55,
    "test_money_thousand.py": 52, "test_subsystems.py": 48, "test_conform.py": 49, "test_relayout.py": 46, "test_blank_templates.py": 44,
    "test_business_overview.py": 40, "test_migrate.py": 40, "test_pj_dev.py": 40, "test_impact.py": 32,
    "test_render_human.py": 30, "test_byname_flow.py": 29, "test_docstruct.py": 28, "test_acceptance_tests.py": 25,
    "test_change_cases.py": 25, "test_plan_review_moves.py": 25, "test_render_slides.py": 25, "test_xlsx_heads.py": 25,
    "test_deliverable_spec.py": 23, "test_source_yaml.py": 23, "test_conform_guards.py": 21, "test_flow_detour.py": 22, "test_gen_fingerprint.py": 21,
    "test_change_matrix.py": 20, "test_estimate.py": 19, "test_open_points.py": 19, "test_screen_table.py": 19,
    "test_state_fig.py": 17, "test_wbs_sheet.py": 17, "test_doc_style.py": 16, "test_red_check.py": 16,
    "test_mig_books.py": 15, "test_mig_design.py": 15, "test_req_model.py": 15, "test_import_base.py": 14,
    "test_no_phase_lists.py": 13, "test_change_request.py": 12, "test_plan_review_cases.py": 12, "test_pj_documents.py": 11,
    "test_change_sheet.py": 10, "test_partner_mock.py": 10, "test_plan_review_leaves.py": 10, "test_pm_team_flow.py": 10,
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


def light_count(paths: list[str]) -> int:
    """ふだんの範囲の組の数。1 組の量が GROUP_SECONDS に収まる数にする（多くても SHARDS）。
    1 組に固定すると、テストが増えたときに workflow の制限の時間で切られ、失敗と見分けが付かない。"""
    for n in range(1, SHARDS):
        if max((sum(map(seconds, g)) for g in split(n, paths)), default=0) <= GROUP_SECONDS:
            return min(n, len(paths))
    return min(SHARDS, len(paths))


def plan(under: str) -> list[str]:
    """workflow の前の job が使う。scope（範囲）・count（組の数）・shards（matrix に渡す番号）。ファイルが無ければ空。"""
    why, _ = ci_scope.decide(ROOT)
    scope = "full" if why else "light"
    paths = in_scope(files(ROOT, under), scope)
    count = min(SHARDS, len(paths)) if why else light_count(paths)
    if not count:   # tests/tools は必ず配る。0 組で成功を返すと、1 本も回らないまま必須の検査が緑になる
        print(f"ci_shard: {under} にテストのファイルが無い。消したか、名前を変えていないか確かめる", file=sys.stderr)
        return []
    print(f"ci_shard: {why or 'ふだんの範囲（重いテストを外す）'}。{count} 組で回す", file=sys.stderr)
    return [f"scope={scope}", f"count={count}", f"shards={json.dumps(list(range(1, count + 1)))}"]


def measured(text: str) -> dict[str, float]:
    """pytest の --durations の行を、ファイルごとに足した秒。"""
    out: dict[str, float] = {}
    for sec, path in DURATION.findall(text):
        name = path.rsplit("/", 1)[-1]
        out[name] = out.get(name, 0) + float(sec)
    return out


def drift(got: dict[str, float]) -> list[str]:
    """目安と実測が大きくずれたファイル。ずれたままだと 1 つの組だけが遅くなる。"""
    out = []
    for name, sec in sorted(got.items(), key=lambda kv: -abs(kv[1] - seconds(kv[0]))):
        guess = seconds(name)
        if abs(sec - guess) >= DRIFT_SECONDS and max(sec, guess) >= DRIFT_RATIO * min(sec, guess):
            out.append(f"{name}: 目安 {guess} 秒・実測 {round(sec)} 秒")
    return out


def main(argv: list[str]) -> int:
    ap = argparse.ArgumentParser(description="CI のテストのファイルを組に分ける")
    ap.add_argument("index", type=int, nargs="?", help="何組目か（1 から）。無ければ全部の組を出す")
    ap.add_argument("count", type=int, nargs="?", default=SHARDS, help="組の数")
    ap.add_argument("--under", default="tests", help="拾うフォルダ")
    ap.add_argument("--scope", choices=("full", "light"), default="full")
    ap.add_argument("--plan", action="store_true", help="範囲と組の数を決めて出す")
    ap.add_argument("--measured", type=pathlib.Path, help="pytest の出力。目安と大きくずれたファイルを知らせる（落とさない）")
    a = ap.parse_args(argv)
    if a.measured:
        got = measured(a.measured.read_text(encoding="utf-8", errors="replace"))
        if not got:
            print("ci_shard: 実測の行（--durations の出力）が読めない。pytest の指定か出力の形を確かめる", file=sys.stderr)
            return 1
        for line in drift(got):
            print(f"::warning title=組分けの目安::{line}。payload/tools/ci_shard.py の SECONDS を直す")
        return 0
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
