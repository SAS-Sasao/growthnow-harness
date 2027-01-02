#!/usr/bin/env python3
"""H6（Stop）— 実装のループ（GROWTHNOW_LOOP=1）では速い検査が落ちたまま終わらせない。
案件リードが人のいない間に動くときは、記録が権限の表に合わないまま終わらせない（tools/lead_authority.py verify）。
案件が作り方の定義を持てば、試験の入口（entry.test）のある部品の試験を全部走らせる。
公式の決まりで、続けさせるのは連続 8 回で打ち切られる。"""
import json
import os
import pathlib
import subprocess
import sys
import tempfile
import time

from _common import HOOKS, lead_session, read_input, root, test_locks
from _definition import entry_changed, own
from _fail_closed import fail_closed

LIMIT = 120   # 秒。案件リードの記録の確かめ
WHOLE = 860   # 秒。部品の試験まで含めた全部。settings.json の timeout（900）に達すると、hook ごと取り消されて終われてしまう


def block(reason: str) -> None:
    print(json.dumps({"decision": "block", "reason": reason}, ensure_ascii=False))
    sys.exit(0)


def unsure(why: str) -> None:
    block(f"{why}。`uv run python tools/lead_authority.py verify` を手で打つ（ループでは単体テスト・test_lock・spec_check も）。"
          "通ったらもう一度終える。動かなければ uv sync を打ち、それでも動かなければ、確かめられなかったことを人に伝える（続けて止まる回数は 8 回までで、道具を呼ぶと数え直しになる）")


fail_closed(unsure)
inp = read_input()
base = root(inp)
if os.environ.get("GROWTHNOW_LOOP") != "1":
    if lead_session(inp):
        try:
            p = subprocess.run([sys.executable, str(HOOKS.parent.parent / "tools/lead_authority.py"), "verify", "--root", str(base)],
                               capture_output=True, text=True, timeout=LIMIT)
        except subprocess.TimeoutExpired:
            unsure(f"案件リードの記録の検査が {LIMIT} 秒で終わらず、確かめられなかった")
        if p.returncode == 1 and p.stdout.strip():
            block("案件リードの記録が権限の表に合わない:\n" + p.stdout[-1500:] + "\n直してから終える（権限の表は変えない）")
        elif p.returncode != 0:
            unsure(f"案件リードの記録を確かめられなかった（終了コード {p.returncode}: {p.stderr[-300:]}）")
    raise SystemExit(0)
fails, tell, until = [], [], time.monotonic() + WHOLE
try:
    g = own(base)
except Exception as e:                    # 定義が使えなければ、どの試験を走らせるかが決まらない
    if not type(e).__module__.startswith("stacks"):
        raise
    block(f"作り方の定義が使えない: {e}。直してから終える")
for name, cmd, limit in [*([("単体テスト", [sys.executable, "-m", "pytest", "-q", "tests/unit", "-x"], 300)]
                           if g is None or g.given("tests/unit/a/test_a.py") else []),
                         ("テストの確定", [sys.executable, "tools/test_lock.py", "check", "--require-all"], 30),
                         ("spec-check", [sys.executable, "tools/spec_check.py", "--build"], 480)]:
    try:
        p = subprocess.run(cmd, cwd=base, capture_output=True, text=True, timeout=limit)
    except subprocess.TimeoutExpired:     # 時間切れは「通った」にしない
        fails.append(f"{name} が {limit} 秒で終わらない")
        continue
    if p.returncode not in (0, 5):  # pytest の 5 はテストが 1 本も無い
        out = p.stdout + p.stderr
        rows = "\n".join(x for x in out.splitlines() if x.startswith("| エラー"))[:1500]   # 表は後ろを切ると重い行が落ちる
        fails.append(f"{name} が落ちている:\n{rows or out[-1500:]}")
if g:
    locked = g.locked_parts(f for lock in test_locks().load(base)[0].values() for f in lock["files"])
    (base / ".claude/state/tmp").mkdir(parents=True, exist_ok=True)
    suites = g.suites()
    if left := sorted(locked - {part for part, _, _ in suites}):
        tell.append(f"部品 {'・'.join(left)} は、確定した試験があるのに試験の入口（entry.test）が定義に無い。終わりの確かめでは走らせていない")
    if suites and (off := entry_changed(base)):        # 承認の前の入口は走らせない。走らせられる形にするのは人
        fails.append(f"部品の試験を確かめていない。入口（script/gn/）が main に入った物と違い、人の承認を待っている（{off}）。入口の変更は、定義の PR で先に入れる。"
                     "人がいれば、中身を読んでから手で打てる: " + "、".join(f"`! {entry} .claude/state/tmp`" for _, entry, _ in suites))
        suites = []
    for part, entry, limit in suites:
        name, limit = f"部品 {part} の試験（{entry}）", min(limit, int(until - time.monotonic()))
        if limit < 1:
            fails.append(f"{name} を走らせる時間が残っていない（全部で {WHOLE} 秒まで）")
            continue
        with tempfile.TemporaryDirectory(dir=base / ".claude/state/tmp", ignore_cleanup_errors=True) as out:
            try:
                p = subprocess.run([str(base / entry), out], cwd=base, capture_output=True, text=True, errors="replace", timeout=limit)
            except subprocess.TimeoutExpired:
                fails.append(f"{name} が {limit} 秒で終わらない")
                continue
            except OSError as e:
                fails.append(f"{name} を走らせられない: {e}")
                continue
            if p.returncode:
                fails.append(f"{name} が落ちている:\n{(p.stdout + p.stderr)[-1500:]}")
            elif part in locked and not any(pathlib.Path(out).rglob("*.xml")):
                fails.append(f"{name} が結果のファイル（渡したフォルダの *.xml）を書かずに終わった。走っていない試験は通ったと見ない")
if fails:
    block("\n\n".join(fails + tell) + "\n\n直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）")
if tell:
    print(json.dumps({"systemMessage": "\n".join(tell)}, ensure_ascii=False))
