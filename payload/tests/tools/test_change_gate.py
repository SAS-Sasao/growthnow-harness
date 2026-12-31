"""変更の承認の守り: 承認は人が GitHub の画面で起動して記録する。担当は台帳の承認を書けず、反映していない変更があるとフェーズを締められない。"""
import pathlib
import subprocess
import sys

import change_file as CF
import change_log as CL
import phase_close as PC
import pytest
import spec_check
import yaml
from change_case import CR, LEDGER, ROW, approved, case, dump, read, reflect
from test_guard_holes import HUMAN, run

ROOT = pathlib.Path(__file__).resolve().parents[2]
FLOW = ROOT / ".github/workflows/change-approve.yml"


def cli(root, *args, env=None):
    import os
    e = {k: v for k, v in os.environ.items() if k != "GITHUB_ACTIONS"} | (env or {})
    return subprocess.run([sys.executable, str(ROOT / "tools/change_log.py"), *args, "--root", str(root)], capture_output=True, text=True, env=e)


def test_道具は_雛形_たどる_承認の口を持つ(tmp_path):
    root = case(tmp_path, file=False)
    r = cli(root, "draft", "--cr", "CR-001", "--at", "FN-001:rules:2")
    assert r.returncode == 0 and CR in r.stdout, r.stderr
    r = cli(root, "show", "CR-001")
    assert r.returncode == 0 and ROW["reason"] in r.stdout, r.stderr
    r = cli(root, "draft", "--cr", "CR-001", "--at", "FN-001:rules:2")
    assert r.returncode == 2 and "もうある" in r.stderr
    r = cli(root, "check")
    assert "CH10.書きかけ" in r.stdout


def test_承認の記録は_GitHub_の実行の外では断る(tmp_path):
    root = case(tmp_path)
    args = ("approve", "CR-001", "--side", "受託側", "--by", "PM", "--on", "2027-01-08")
    was = (root / LEDGER).read_text(encoding="utf-8")
    r = cli(root, *args)
    assert r.returncode == 2 and "変更の承認" in r.stderr and (root / LEDGER).read_text(encoding="utf-8") == was
    r = cli(root, *args, env={"GITHUB_ACTIONS": "true"})
    assert r.returncode == 0 and CL.load(root)[0]["approved_vendor_by"] == "PM", r.stderr


def test_承認の_workflow_は人の入力だけを使い_main_へ直に書かない():
    doc = yaml.safe_load(FLOW.read_text(encoding="utf-8"))
    on = doc.get("on") or doc.get(True)
    assert list(on) == ["workflow_dispatch"] and set(on["workflow_dispatch"]["inputs"]) == {"cr", "side", "by", "date"}   # on は YAML で真偽値に読まれる
    text = FLOW.read_text(encoding="utf-8")
    assert "change_log.py approve" in text and "pr create" in text and "git push origin HEAD:main" not in text
    runs = [s.get("run", "") for j in doc["jobs"].values() for s in j["steps"]]
    assert not [r for r in runs if "${{" in r]   # 入力は環境変数で渡す（命令に混ぜない）


@pytest.mark.parametrize("agent", ["", "implementer", "loop-main"])
@pytest.mark.parametrize("cmd", ["gh workflow run change-approve -f cr=CR-001", "gh workflow run change-approve.yml", "gh workflow run -f cr=CR-001 change-approve",
                                 "GITHUB_ACTIONS=true uv run python tools/change_log.py approve CR-001 --side 受託側 --by x --on 2027-01-08"])
def test_承認の起動は_hook_で止まる(agent, cmd):
    out = run("guard_bash.py", {"agent_type": agent, "tool_input": {"command": cmd}}, HUMAN)
    assert "deny" in str(out) and "変更の承認" in str(out), out


def test_承認でない口は_hook_で止まらない():
    for cmd in ("uv run python tools/change_log.py check", "uv run python tools/change_log.py draft --cr CR-001 --at FN-001:rules"):
        assert "deny" not in str(run("guard_bash.py", {"agent_type": "", "tool_input": {"command": cmd}}, HUMAN))


def test_台帳と変更のファイルは_人の承認が要る置き場所にある():
    owned = [line.split()[0] for line in (ROOT / ".github/CODEOWNERS").read_text(encoding="utf-8").splitlines() if line.startswith("/")]
    assert "/docs/00-project/changes.yaml" in owned and "/docs/00-project/changes/" in owned


@pytest.mark.parametrize("path", ["docs/00-project/changes.yaml", "docs/00-project/changes/CR-001.yaml"])
def test_マージを任せた案件でも_承認の記録が入る依頼は人を待つ(path):
    import fnmatch
    waits = yaml.safe_load((ROOT / "templates/standards/lead-authority.yaml").read_text(encoding="utf-8"))["merge_always_wait_paths"]
    assert [w for w in waits if fnmatch.fnmatch(path, w)], path


def test_反映していない変更があると_フェーズを締められない(tmp_path):
    root = case(tmp_path)
    dump(root, PC.PLAN, {"meta": {"title": "PJ 計画"}, "master_schedule": {"phases": [{"id": "PH-1", "name": "設計", "start": "2027-01", "end": "2027-03", "wbs": ["1"]}]}})
    assert PC.init(root, False) == 0
    row, conds = PC._rows(root, "PH-1")
    last = lambda: [r for c, r, _ in PC.evaluate(root, row, conds, None)[2].values() if c.get("check") == "変更の反映"]   # noqa: E731
    assert last() == []            # 承認した変更がまだ無い
    approved(root)
    assert last() == [PC.UNMET]
    reflect(root)
    assert last() == [PC.MET]


def test_台帳の検査は_spec_check_からも動き_ファイルの検査と重ねて言わない(tmp_path):
    root = case(tmp_path, row={"kind": "改造", "fixed_version": "1.1"})
    got = [i["code"] for i in spec_check.run(root, None, False).items if i["code"].startswith("CH")]
    assert "CH3" in got and "CH6" in got and len(got) == len(set(got))


@pytest.mark.listing
def test_検査の記号は_重さの表に全部ある():
    levels = yaml.safe_load((ROOT / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))["levels"]
    assert {f"CH{i}" for i in range(1, 14)} | {"CH10.書きかけ", "CH13.記録"} <= set(levels)
    assert CF.is_approved({}) is False and read
