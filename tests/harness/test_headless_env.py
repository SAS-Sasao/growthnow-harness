"""手順書のヘッドレスの起動のコマンド（コードの塊の中の `claude -p`）に、裏の担当を待つ 2 つの環境変数を付ける
（backlog 362。根拠は payload/tests/tools/test_headless_env.py の冒頭）。"""
import pathlib
import re

ROOT = pathlib.Path(__file__).resolve().parents[2]
NEED = ("CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1", "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0")
SKIP = {"changelog.md", "backlog.md", "owner-decisions.md"}   # 記録（過去の打ち方をそのまま残す）


def commands(text: str) -> list[str]:
    """```bash の塊の中の、`claude -p` を含むコマンド（\\ の続きの行はつなぐ）。"""
    out = []
    for block in re.findall(r"```bash[^\n]*\n(.*?)```", text, re.S):
        for cmd in re.sub(r"\\\n", " ", block).splitlines():
            if re.search(r"\bclaude -p\b", cmd):
                out.append(" ".join(cmd.split()))
    return out


def test_手順書のヘッドレスの起動に裏の担当を待つ環境変数がある():
    found, bad = 0, []
    for p in sorted((ROOT / "docs").glob("*.md")):
        if p.name in SKIP:
            continue
        for cmd in commands(p.read_text(encoding="utf-8")):
            found += 1
            bad += [f"{p.name}: {cmd.strip()[:80]}" for n in NEED if n not in cmd]
    assert found >= 2 and bad == [], bad


def test_コマンドの拾い方():
    t = "```bash x\nFOO=1 claude -p hi \\\n  --model opus\n```\n`claude -p` の地の文\n"
    assert commands(t) == ["FOO=1 claude -p hi --model opus"]
