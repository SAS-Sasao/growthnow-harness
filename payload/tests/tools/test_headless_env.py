"""ヘッドレス（claude -p）で build-loop・design-team を回すとき、裏の担当の完了を待たずに終わらせない環境変数を、
起動の台本・Actions・手順に必ず入れる（汎用版の backlog 362）。

試しの案件の access の周（2026-12-25）で、claude -p が手番を終えた 10 分後に裏の担当 2 人が打ち切られ、途中の変更が
45 ファイル残った。公式の資料（headless の「Background tasks at exit」・env-vars）では、-p は最後の手番から 10 分で
裏の作業を止め、途中の結果を捨てる。CLAUDE_CODE_DISABLE_BACKGROUND_TASKS=1 で裏に回さず、
CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS=0 で待ちの上限を無くす（外の timeout が全体の上限を持つ）。"""
import pathlib

import yaml

import lead_run

ROOT = pathlib.Path(__file__).resolve().parents[2]
NEED = {"CLAUDE_CODE_DISABLE_BACKGROUND_TASKS": "1", "CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS": "0"}


def test_案件リードの起動の台本は裏の担当を待つ環境で回す(tmp_path):
    env = lead_run.environment(tmp_path)
    assert {k: env.get(k) for k in NEED} == NEED


def test_Actions_の_build_loop_は裏の担当を待つ環境で回す():
    wf = yaml.safe_load((ROOT / ".github/workflows/build-loop.yml").read_text(encoding="utf-8"))
    env = wf["jobs"]["loop"]["env"]
    assert {k: str(env.get(k)) for k in NEED} == NEED


def test_手元で_claude_p_で回す手順に_2_つの環境変数を書く():
    for rel in (".claude/skills/build-loop/SKILL.md", ".claude/skills/design-team/SKILL.md", ".claude/HARNESS.md"):
        text = (ROOT / rel).read_text(encoding="utf-8")
        for k, v in NEED.items():
            assert f"{k}={v}" in text, (rel, k)
