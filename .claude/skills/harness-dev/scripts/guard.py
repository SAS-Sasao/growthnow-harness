#!/usr/bin/env python3
"""harness-dev の守り（PreToolUse の hook）。止めるときは終了 2 で、理由を標準エラーに出す。

止めるもの:
  1. heavy.sh を通さない重い処理（pytest・build_docs・render・visual_check・blank_templates・soffice・docker compose）
     → 同じ PC の担当と並ばずに走り、PC 全体の絞りが効かなくなる
  2. /tmp への書き込みと読み出し（Bash の文・Read・Write・Edit）
     → 作業場所の外に跡が残り、読む範囲の決まりも破る。一時のファイルは HARNESS_SCRATCH_DIR
       （無ければ作業場所の out/scratch）に置く。裏で回した処理の出力（tmp の下の claude-*/…/tasks/ の中）は読んでよい

.claude/settings.json の hook は担当の中の呼び出し（入力に agent_id がある）だけを見る。
Skill の hook は --all を付けて、Skill を読んだ会話の呼び出しをすべて見る。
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
TMP = "/" + "tmp"
TASK_OUTPUT = re.compile("/" + r"tmp/claude-[^/\s]+/(?:[^\s'\"]+/)?tasks/[^\s'\"]+")
PUNCT = set("();<>|&")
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


def tokens(command: str) -> list[str]:
    """引用符を考えて語に分ける。; | && ( ) > < は語の区切りとして別の語になる。"""
    lex = shlex.shlex(command, posix=True, punctuation_chars=True)
    lex.whitespace_split = True
    lex.commenters = ""
    try:
        return list(lex)
    except ValueError:
        return command.split()


def segments(toks: list[str]) -> list[list[str]]:
    out, cur = [], []
    for t in toks:
        if t and set(t) <= PUNCT and not set(t) <= set("<>"):
            out.append(cur)
            cur = []
        else:
            cur.append(t)
    out.append(cur)
    return [c for c in out if c]


def words(toks: list[str]) -> list[str]:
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


def tmp_arg(t: str) -> bool:
    """語が /tmp の中を指すか（--out=… の = の後も見る）。裏で回した処理の出力は除く。"""
    for v in (t, t.split("=", 1)[-1]):
        if (v == TMP or v.startswith(TMP + "/")) and not TASK_OUTPUT.fullmatch(v):
            return True
    return False


def check_bash(command: str, cwd: str) -> str | None:
    for seg in segments(tokens(command)):
        w = words(seg)
        if heavy(w) and not wrapped(w):
            return ("heavy.sh を通さない重い処理は止める: " + " ".join(w)[:120] +
                    "\n前に `bash .claude/skills/harness-dev/scripts/heavy.sh` を付けて回し直す（payload の中では ../.claude/…）")
        if any(tmp_arg(t) for t in seg):
            return tmp_reason(cwd, "文に /tmp のパスがある")
        if w and os.path.basename(w[0]) == "mktemp" and not any(t.startswith(("-p", "--tmpdir")) for t in w[1:]) \
                and not any(t.startswith("TMPDIR=") for t in seg):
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
    if "--all" not in sys.argv[1:] and not data.get("agent_id"):
        return 0   # 設定の hook は担当（subagent・teammate）の呼び出しだけを見る。統括の会話は止めない
    tool = data.get("tool_name", "")
    ti = data.get("tool_input") or {}
    cwd = data.get("cwd") or os.getcwd()
    reason = None
    if tool == "Bash":
        reason = check_bash(ti.get("command", "") or "", cwd)
    elif tool in ("Read", "Write", "Edit", "NotebookEdit", "MultiEdit"):
        p = ti.get("file_path") or ti.get("notebook_path") or ""
        if tmp_arg(p):
            reason = tmp_reason(cwd, f"{tool} の先が /tmp")
    if reason:
        print("harness-dev の守り: " + reason, file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
