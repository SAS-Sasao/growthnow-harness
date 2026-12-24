#!/usr/bin/env python3
"""harness-dev の守り（PreToolUse の hook）。止めるときは終了 2 で、理由を標準エラーに出す。

止めるもの:
  1. heavy.sh を通さない重い処理（pytest・build_docs・render・visual_check・blank_templates・soffice・docker compose）
     → 同じ PC の担当と並ばずに走り、PC 全体の絞りが効かなくなる
  2. /tmp への書き込みと読み出し（Bash の文・Read・Write・Edit）
     → 作業場所の外に跡が残り、読む範囲の決まりも破る。一時のファイルは HARNESS_SCRATCH_DIR
       （無ければ作業場所の out/scratch）に置く。裏で回した処理の出力（tmp の下の claude-*/…/tasks/ の中）は読んでよい

文の切り分けは見た目の照合なので、変数で包んだ呼び出し（$H など）は見分けられない。うっかりを止める層である。
"""
from __future__ import annotations

import json
import os
import re
import shlex
import subprocess
import sys

HEAVY_SCRIPT = re.compile(r"(^|/)(build_docs|render|render_slides|visual_check|blank_templates)\.py$")
TMP = "/" + "tmp/"
TASK_OUTPUT = re.compile(r"(?<![\w./-])/" + r"tmp/claude-[^/\s]+/(?:[^\s'\"]+/)?tasks/[^\s'\"]+")
TMP_PATH = re.compile(r"(?<![\w./-])/" + r"tmp/")
SEP = re.compile(r"&&|\|\||[;|\n()]")
LEAD = {"env", "nice", "time", "exec", "command", "nohup"}


def scratch(cwd: str) -> str:
    d = os.environ.get("HARNESS_SCRATCH_DIR")
    if d:
        return d
    try:
        top = subprocess.run(["git", "-C", cwd or ".", "rev-parse", "--show-toplevel"],
                             capture_output=True, text=True, timeout=5).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        top = ""
    return os.path.join(top or cwd or ".", "out/scratch")


def words(segment: str) -> list[str]:
    try:
        toks = shlex.split(segment, comments=True)
    except ValueError:
        toks = segment.split()
    # 先頭の VAR=値・timeout N・env などを外す
    while toks:
        t = toks[0]
        if re.fullmatch(r"[A-Za-z_][A-Za-z0-9_]*=.*", t) or t in LEAD:
            toks = toks[1:]
        elif t == "timeout":
            toks = toks[1:]
            while toks and (toks[0].startswith("-") or re.fullmatch(r"[\d.]+[smhd]?", toks[0])):
                toks = toks[1:]
        else:
            break
    return toks


def wrapped(toks: list[str]) -> bool:
    if not toks:
        return False
    if toks[0].endswith("heavy.sh"):
        return True
    return toks[0] in ("bash", "sh") and len(toks) > 1 and toks[1].endswith("heavy.sh")


def heavy(toks: list[str]) -> bool:
    if not toks or toks[0].startswith("$"):
        return False   # 変数で包んだ呼び出しは見分けられない
    head = os.path.basename(toks[0])
    if head in ("pytest", "soffice", "libreoffice"):
        return True
    if head == "docker" and "compose" in toks:
        return True
    if head == "uv" and "run" in toks:
        rest = toks[toks.index("run") + 1:]
        return any(t == "pytest" or HEAVY_SCRIPT.search(t) for t in rest) or ("-m" in rest and "pytest" in rest)
    if re.fullmatch(r"python3?(\.\d+)?", head):
        rest = toks[1:]
        return ("-m" in rest and "pytest" in rest) or any(HEAVY_SCRIPT.search(t) for t in rest[:2])
    return False


def check_bash(command: str, cwd: str) -> str | None:
    for seg in SEP.split(command):
        toks = words(seg)
        if heavy(toks) and not wrapped(toks):
            return ("heavy.sh を通さない重い処理は止める: " + seg.strip()[:120] +
                    "\n前に `bash .claude/skills/harness-dev/scripts/heavy.sh` を付けて回し直す（payload の中では ../.claude/…）")
    rest = TASK_OUTPUT.sub("", command)
    if TMP_PATH.search(rest):
        return tmp_reason(cwd, "文に /tmp のパスがある")
    for seg in SEP.split(rest):
        toks = words(seg)
        if toks and os.path.basename(toks[0]) == "mktemp" and not any(
                t in ("-p",) or t.startswith("--tmpdir=") or t.startswith("-p") and len(t) > 2 for t in toks[1:]):
            if not re.search(r"(^|\s)TMPDIR=", seg):
                return tmp_reason(cwd, "mktemp が置き場を指していない（既定は /tmp）")
    return None


def tmp_reason(cwd: str, why: str) -> str:
    d = scratch(cwd)
    return (f"/tmp に書かない・読まない（{why}）。一時のファイルは {d} に置く"
            f"（mkdir -p {shlex.quote(d)} の後、mktemp -d -p {shlex.quote(d)}）")


def main() -> int:
    try:
        data = json.load(sys.stdin)
    except (ValueError, OSError):
        return 0   # 読めない入力では止めない（hook の失敗で作業を止めない）
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    reason = None
    if tool == "Bash":
        reason = check_bash(ti.get("command", "") or "", cwd)
    elif tool in ("Read", "Write", "Edit", "NotebookEdit", "MultiEdit"):
        p = ti.get("file_path") or ti.get("notebook_path") or ""
        if p.startswith(TMP) and not TASK_OUTPUT.fullmatch(p):
            reason = tmp_reason(cwd, f"{tool} の先が /tmp")
    if reason:
        print("harness-dev の守り: " + reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
