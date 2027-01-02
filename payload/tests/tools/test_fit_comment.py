"""PR の知らせを、コメントに書ける長さに収める（tools/fit_comment.py）。上限を超えると、知らせそのものが出ない。"""
import os
import pathlib
import subprocess

import fit_comment as FC
import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
HEAD = "### spec-check\n\n### 人が見る\n\n- 受注照会\n\n| 重さ | 検査 | 中身 |\n|---|---|---|\n| エラー | A1 | 止まる所 |\n| 警告 | B1 | 直す所 |\n"
TAIL = "\nspec-check: エラー 1 件 / 警告 1 件\n\n**仕様が凍結した版から変わっている。**\n"
INFO = "".join(f"| 情報 | D33 | 知らせ {n} |\n" for n in range(3000))


def size(text):
    return len(text.encode())


def test_収まる物は_1_字も変えない():
    assert FC.fit(HEAD + TAIL, 10_000) == HEAD + TAIL


def test_超えたら_知らせの行から省き_人が見る節と止まる所と終わりの文は残す():
    got = FC.fit(HEAD + INFO + TAIL, 20_000)
    assert size(got) <= 20_000 and "知らせ 0 |" in got and "知らせ 2999 |" not in got
    assert all(x in got for x in ("- 受注照会", "| エラー | A1", "| 警告 | B1", TAIL.strip()))
    left = got.count("| 情報 |")
    assert f"{3000 - left} 行を省いた" in got[:600] and "tools/spec_check.py" in got[:600]


@pytest.mark.parametrize("text", [HEAD + "止まる所の長い文。" * 9000 + TAIL, "| エラー | A1 | x |\n" * 9000, "あ" * 50_000])
def test_知らせの行が無くても_必ず上限に収まり_省いた事を書く(text):
    got = FC.fit(text, 20_000)
    assert size(got) <= 20_000 and "省いた" in got[:600] and "\ufffd" not in got


def post(tmp_path, report, fails: int):
    """workflow の段を、gh の代わりの台本で動かす。fails は、長すぎて断る大きさ（バイト）。"""
    step = next(s for s in yaml.safe_load((ROOT / ".github/workflows/spec-check.yml").read_text(encoding="utf-8"))["jobs"]["spec-check"]["steps"] if "gh pr comment" in s.get("run", ""))
    (tmp_path / "bin").mkdir()
    gh, uv = tmp_path / "bin/gh", tmp_path / "bin/uv"
    gh.write_text(f'#!/bin/bash\nwhile [ "$1" != --body-file ]; do shift; done\n[ "$(wc -c < "$2")" -le {fails} ] || exit 1\ncp "$2" sent.md\n', encoding="utf-8")
    uv.write_text(f'#!/bin/bash\nshift 2\nscript=$1; shift\nexec "{os.sys.executable}" "{ROOT}/$script" "$@"\n', encoding="utf-8")
    gh.chmod(0o755), uv.chmod(0o755)
    (tmp_path / "report.md").write_text(report, encoding="utf-8")
    run = step["run"].replace("${{ github.event.pull_request.number }}", "5")
    got = subprocess.run(["bash", "-e", "-c", run], cwd=tmp_path, capture_output=True, text=True, env={**os.environ, "PATH": f"{tmp_path / 'bin'}:{os.environ['PATH']}"})
    assert got.returncode == 0, got.stderr
    return (tmp_path / "sent.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("fails", [220_000, 65_536])
def test_長い結果でも_PR_の知らせは必ず出る(tmp_path, fails):
    sent = post(tmp_path, HEAD + INFO * 4 + TAIL, fails)
    assert sent.startswith("### spec-check") and "省いた" in sent[:600] and "| エラー | A1" in sent and TAIL.strip() in sent
