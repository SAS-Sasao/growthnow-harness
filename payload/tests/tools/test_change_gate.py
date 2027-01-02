"""変更の承認の守り: 承認は人が GitHub の画面で起動して記録する。担当は台帳の承認を書けず、反映していない変更があるとフェーズを締められない。"""
import pathlib
import subprocess
import sys

import change_file as CF
import change_log as CL
import change_record as REC
import phase_close as PC
import pytest
import spec_check
import yaml
from anchor_case import git
from change_case import CR, LEDGER, ROW, approved, bot_commit, case, commit, dump, on_github, read, reflect, reviewed, second, set_row, sign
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
    root = case(tmp_path, row={"raised_on": "2026-12-01"})
    args = ("approve", "CR-001", "--side", "受託側", "--by", "PM", "--on", "2026-12-20")
    was = (root / LEDGER).read_text(encoding="utf-8")
    r = cli(root, *args)
    assert r.returncode == 2 and "変更の承認" in r.stderr and (root / LEDGER).read_text(encoding="utf-8") == was
    with on_github("pm-login") as env:
        r = cli(root, *args, env=env)
    row = CL.load(root)[0]
    assert r.returncode == 0 and (row["approved_vendor_by"], row["approved_vendor_login"]) == ("PM", "pm-login"), r.stderr


def flow():
    doc = yaml.safe_load(FLOW.read_text(encoding="utf-8"))
    return doc, doc.get("on") or doc.get(True), [s for j in doc["jobs"].values() for s in j["steps"]]


def test_承認の_workflow_は人の入力だけを使い_main_へ直に書かない():
    _, on, steps = flow()
    assert list(on) == ["workflow_dispatch"] and set(on["workflow_dispatch"]["inputs"]) == {"cr", "verdict", "side", "by", "date"}   # on は YAML で真偽値に読まれる
    text = FLOW.read_text(encoding="utf-8")
    assert "change_log.py approve" in text and "pr create" in text and "git push origin HEAD:main" not in text
    assert not [s for s in steps if "${{" in s.get("run", "")]   # 入力は環境変数で渡す（命令に混ぜない）


def test_承認の_workflow_は_main_の台帳と中身を読む():
    """別の枝から起動しても、main に無い中身を承認させない。"""
    _, _, steps = flow()
    out = [s for s in steps if "actions/checkout" in s.get("uses", "")]
    assert [s["with"]["ref"] for s in out] == ["main"]
    assert not [s for s in steps if "git checkout" in s.get("run", "") or "git pull" in s.get("run", "")]


def test_承認の_workflow_は_承認の依頼が開いている間は_番号が違っても理由を出して断る(tmp_path):
    """workflow の「開いている依頼を見る」の段を、gh の代わりを置いて走らせる。番号が違っても、台帳の Excel が衝突するので 1 本ずつにする。"""
    import os
    _, _, steps = flow()
    step = next(s for s in steps if "pr list" in s.get("run", ""))
    order = [i for i, s in enumerate(steps) if "pr list" in s.get("run", "") or "change_log.py approve" in s.get("run", "")]
    assert order[0] < order[-1] and "change_log.py approve" not in step["run"]
    fake = tmp_path / "gh"
    fake.write_text("#!/bin/sh\nprintf '%s\\n' $OPEN\n", encoding="utf-8")
    fake.chmod(0o755)
    go = lambda heads: subprocess.run(["bash", "-c", step["run"]], capture_output=True, text=True, env={   # noqa: E731
        **os.environ, "PATH": f"{tmp_path}:{os.environ['PATH']}", "CR": "CR-001", "OPEN": heads, "GH_TOKEN": "x"})
    for heads in ("feat/x change-approve/CR-001-77", "feat/x change-approve/CR-002-1"):
        r = go(heads)
        assert r.returncode == 1 and "先に main に入れる" in r.stdout + r.stderr and heads.split()[1] in r.stdout + r.stderr
    assert go("feat/x fix/change-approve/CR-001-77 change-approve-doc").returncode == 0
    assert go("").returncode == 0


def test_承認の_workflow_は_起動した人を残し_台帳の_Excel_も作り直す():
    _, _, steps = flow()
    body = "\n".join(s.get("run", "") for s in steps)
    assert "render.py" in body and "deliverables" in body and "$ACTOR" in body
    assert any(s.get("env", {}).get("ACTOR") == "${{ github.triggering_actor }}" for s in steps)


APPROVE = [
    "gh workflow run change-approve -f cr=CR-001", "gh workflow run change-approve.yml", "gh workflow run -f cr=CR-001 change-approve",
    "gh workflow run 変更の承認 -f cr=CR-001 -f side=発注元", "gh workflow run '変更の承認' -f cr=CR-001", 'gh workflow run -f cr=CR-001 "変更の承認"',
    "gh -R o/r workflow run change-approve", "gh workflow enable 変更の承認",
    "gh api -X POST repos/o/r/actions/workflows/change-approve.yml/dispatches -f ref=main",
    "curl -X POST https://api.github.com/repos/o/r/actions/workflows/change-approve.yml/dispatches -d '{}'",
    "GITHUB_ACTIONS=true uv run python tools/change_log.py approve CR-001 --side 受託側 --by x --on 2027-01-08",
    "uv run python -c \"import sys;sys.path.insert(0,'tools');import change_file as C;C.approve('.','CR-001','発注元','x','2027-01-08')\"",
    "python3 - <<'E'\nfrom change_file import approve\napprove('.', 'CR-001', '発注元', 'x', '2027-01-08')\nE",
    "sed -i 's/approved_client_by: .*/approved_client_by: x/' docs/00-project/changes.yaml",
    "uv run python tools/change_log.py --root . approve CR-001 --side 受託側", "cd tools && python change_log.py approve CR-001",
    "bash -c 'uv run python tools/change_log.py approve CR-001 --side 受託側'", "git add -A && gh workflow run change-approve",
    "git commit -m x && uv run python tools/change_log.py approve CR-001", "gh api -X PUT repos/o/r/actions/workflows/change-approve.yml/enable",
    "git commit -m \"$(gh workflow run change-approve)\"", "grep -q x y; gh workflow run 変更の承認",
    "python3 -c \"p='docs/00-project/changes.yaml';t=open(p).read();open(p,'w').write(t.replace('approved_client_by: \\'\\'','approved_client_by: x'))\"",
]
UNREADABLE = ["gh workflow run 12345678 -f cr=CR-001", 'gh workflow run "$NAME"', "gh workflow run $(cat name)", "gh workflow run",
              "gh api -X POST repos/o/r/actions/workflows/12345678/dispatches -f ref=main", 'gh api -X POST "repos/o/r/actions/workflows/$ID/dispatches"',
              "curl -X POST https://api.github.com/repos/o/r/actions/workflows/12345678/dispatches -d '{}'"]


@pytest.fixture(scope="module")
def poc(tmp_path_factory):
    """デプロイのモードが poc の案件（公開の止めが効かない所）でも、承認の起動が止まることを見る。"""
    from test_local_only import merged
    return merged(tmp_path_factory.mktemp("poc"), "run:\n  deploy: poc\n")


@pytest.mark.parametrize("agent", ["", "implementer", "loop-main"])
@pytest.mark.parametrize("cmd", APPROVE)
def test_承認の起動と書き込みは_hook_で止まる(agent, cmd):
    out = run("guard_bash.py", {"agent_type": agent, "tool_input": {"command": cmd}}, HUMAN)
    assert "deny" in str(out) and "変更の承認" in str(out), out


@pytest.mark.parametrize("cmd", [*APPROVE, *UNREADABLE])
def test_公開してよい案件でも_承認の起動と_名前の読めない起動は止まる(poc, cmd):
    from test_local_only import bash
    assert bash(cmd, poc)[0] == "deny", cmd


@pytest.mark.parametrize("cmd", ["gh workflow run deploy.yml -f target=poc", "gh workflow run ci", "gh workflow view 変更の承認", "gh workflow list",
                                 "gh run list --workflow change-approve.yml", "grep approved_client_by docs/00-project/changes.yaml",
                                 "uv run python tools/change_log.py check", "uv run python tools/change_log.py draft --cr CR-001 --at FN-001:rules",
                                 "uv run python tools/change_log.py reviewed CR-001 --by 設計の担当", "uv run python tools/change_log.py show CR-001",
                                 "cat .github/workflows/change-approve.yml", "git add .github/workflows/change-approve.yml",
                                 "git diff main -- .github/workflows/change-approve.yml", "git log --oneline -- .github/workflows/change-approve.yml",
                                 'grep -rn "change_log.py approve" docs', 'git commit -m "docs: change_log.py approve の説明を直す"',
                                 'git commit -m "docs: gh workflow run change-approve の手順と、change_file の approve() を直す"',
                                 "gh api repos/o/r/actions/workflows/change-approve.yml/runs"])
def test_承認でない口は_hook_で止まらない(poc, cmd):
    from test_local_only import bash
    assert bash(cmd, poc)[0] != "deny", cmd


def put(root, text=None, edits=None, agent="", path=LEDGER):
    ti = {"file_path": str(root / path)} | ({"content": text} if text is not None else {"edits": edits})
    out = run("guard_write.py", {"agent_type": agent, "cwd": str(root), "tool_input": ti}, {"CLAUDE_PROJECT_DIR": str(root)})
    return "deny" if "deny" in str(out) else "allow"


@pytest.mark.parametrize("agent", ["", "req-elicitor"])
def test_台帳の承認の欄を変える書き込みは_止まる(tmp_path, agent):
    root = case(tmp_path)
    text = (root / LEDGER).read_text(encoding="utf-8")
    for a, b in (("approved_client_by: ''", "approved_client_by: 発注元の PM"), ("decision: ''", "decision: 承認"), ("decision: ''", "decision: 却下"),
                 ("fixed_version: ''", "fixed_version: ''\n  approved_file: abc"), ("fixed_version: ''", "fixed_version: ''\n  rejected_by: x")):
        assert a in text
        assert put(root, edits=[{"old_string": a, "new_string": b}], agent=agent) == "deny", b
        assert put(root, text=text.replace(a, b), agent=agent) == "deny", b
    assert put(root, text="items:\n  - {id: CR-009, title: x, approved_client_by: x}\n", agent=agent) == "deny"   # 1 行の書き方でも
    sign(root)
    signed = (root / LEDGER).read_text(encoding="utf-8")
    assert put(root, text=signed.replace("開発側の PM", "別の人"), agent=agent) == "deny"
    assert put(root, text=text, agent=agent) == "deny"                                    # 記録を消す


@pytest.mark.parametrize("agent", ["", "req-elicitor"])
def test_台帳のほかの欄の書き込みは_止まらない(tmp_path, agent):
    root = case(tmp_path)
    sign(root)
    for a, b in (("quality: 受注の試験をやり直す", "quality: 受注と出荷の試験をやり直す"), ("fixed_version: ''", "fixed_version: spec/v2"), ("decision: ''", "decision: 保留")):
        assert put(root, edits=[{"old_string": a, "new_string": b}], agent=agent) == "allow", b
    text = (root / LEDGER).read_text(encoding="utf-8")
    assert put(root, text=text + "- {id: CR-002, title: 次の件, decision: '', approved_client_by: ''}\n", agent=agent) == "allow"
    assert put(root, text="id: CR-001\nchanges: []\n", agent=agent, path=CR) == "allow"


# ---- 最後の壁（CI）: 承認の欄が変わる依頼は、承認の workflow の枝だけ
BOT, BRANCH = "github-actions[bot]", "change-approve/CR-001-77"


def test_承認の欄が変わる依頼は_承認の_workflow_の枝でなければ_CI_で止まる(tmp_path):
    root = case(tmp_path, main=True)
    sign(root)
    bot_commit(root)
    wall = lambda head, author: REC.guard(root, "origin/main", head, author)   # noqa: E731
    assert wall(BRANCH, BOT) == []
    assert "枝" in " ".join(wall("feat/x", BOT)) and "出した人" in " ".join(wall(BRANCH, "someone"))
    assert wall("CR-001-77", BOT)                           # 番号は合うが、承認の workflow の枝の名前でない
    assert "番号" in " ".join(wall("change-approve/CR-002-1", BOT))
    set_row(root, impact={"cost_amount": 1})
    assert wall(BRANCH, BOT)                                # 承認の枝に、承認でない欄の直しを混ぜる
    root2 = case(tmp_path / "b", main=True)
    sign(root2)
    (root2 / "docs/00-project/decisions.yaml").write_text("items: []\n", encoding="utf-8")
    bot_commit(root2)
    got = REC.guard(root2, "origin/main", BRANCH, BOT)
    assert len(got) == 1 and "decisions.yaml" in got[0]


@pytest.fixture
def flowed(tmp_path):
    """承認の workflow が受託側の承認を 1 つの commit で出した枝。"""
    root = case(tmp_path, main=True)
    sign(root)
    bot_commit(root)
    assert REC.guard(root, "origin/main", BRANCH, BOT) == []
    return root


def test_承認の枝に_もう一方の側の承認を手で足すと_CI_で止まる(flowed):
    """workflow の commit の後に、別の commit で足しても、1 つの commit に混ぜても止まる。"""
    set_row(flowed, approved_client_by="発注元の PM", approved_client_on="2027-01-09", approved_client_login="client-login")
    commit(flowed, "手で足す")
    got = " ".join(REC.guard(flowed, "origin/main", BRANCH, BOT))
    assert "commit" in got and "片方の側" in got
    git(flowed, "reset", "-q", "--soft", "origin/main")
    bot_commit(flowed)                                  # 作者の名前まで合わせても、両方の側が変わっていれば止まる
    got = REC.guard(flowed, "origin/main", BRANCH, BOT)
    assert len(got) == 1 and "片方の側" in got[0]


def test_承認の枝の_人の_commit_は_中身に関わらず_CI_で止まる(flowed):
    set_row(flowed, approved_vendor_login="someone")
    commit(flowed, "起動した人の名前を書き換える")
    assert "commit" in " ".join(REC.guard(flowed, "origin/main", BRANCH, BOT))
    git(flowed, "reset", "-q", "--soft", "origin/main")
    commit(flowed, "人の名前の 1 つの commit")
    got = REC.guard(flowed, "origin/main", BRANCH, BOT)
    assert len(got) == 1 and "github-actions[bot]" in got[0]
    git(flowed, "reset", "-q", "--soft", "origin/main")
    assert "commit" in " ".join(REC.guard(flowed, "origin/main", BRANCH, BOT))      # まだ commit していない


def test_承認の枝に_workflow_の名前の_commit_が_2_つあっても_CI_で止まる(flowed):
    """作者の名前を合わせ、同じ側だけを変えた 2 つ目の commit。数だけが手がかりになる。"""
    assert REC.guard(flowed, "origin/main", BRANCH, BOT) == []
    set_row(flowed, approved_vendor_login="someone")
    bot_commit(flowed, "後から足す")
    got = REC.guard(flowed, "origin/main", BRANCH, BOT)
    assert len(got) == 1 and "commit" in got[0]


def test_承認の壁は_試しに合わせた_commit_でなく_依頼の枝の先端を見る(flowed):
    """CI が取り出すのは、GitHub が main と試しに合わせた commit である。枝の先端を渡せば、正しい依頼は通る。"""
    tip = git(flowed, "rev-parse", "HEAD")
    git(flowed, "switch", "-q", "-c", "pr", "origin/main")
    dump(flowed, "docs/00-project/decisions.yaml", {"items": []})
    commit(flowed, "main が先に進んだ", main=True)
    git(flowed, "merge", "-q", "--no-ff", "-m", "試しに合わせた物", tip)
    assert REC.guard(flowed, "origin/main", BRANCH, BOT, tip) == []
    assert REC.guard(flowed, "origin/main", BRANCH, BOT, "0" * 40)                  # 先端が読めなければ止める


def test_2_本目の承認と却下の依頼は_片方の側だけなので通る(tmp_path):
    for n, verdict in enumerate(("承認", "却下")):
        root = case(tmp_path / str(n), main=True)
        sign(root)
        commit(root, main=True)
        sign(root, "発注元", "発注元の PM", "2027-01-09", verdict=verdict)
        bot_commit(root)
        assert REC.guard(root, "origin/main", BRANCH, BOT) == []


def test_承認の枝で_前からある記録を書き換えると_CI_で止まる(tmp_path):
    """発注元の承認の依頼に、main にある受託側の記録の書き換えを混ぜる。"""
    root = case(tmp_path, main=True)
    sign(root)
    commit(root, main=True)
    sign(root, "発注元", "発注元の PM", "2027-01-09")
    set_row(root, approved_commit="0000000")
    bot_commit(root)
    assert "前からある記録" in " ".join(REC.guard(root, "origin/main", BRANCH, BOT))


def test_承認の壁は_台帳を使わない案件と_承認の欄に触れない依頼では何も言わない(tmp_path):
    root = case(tmp_path, ledger=False, file=False)
    assert REC.guard(root, "origin/main", "feat/x", "someone") == []
    root = case(tmp_path / "b", main=True)
    set_row(root, impact={"cost_amount": 1}, decision="保留")
    assert REC.guard(root, "origin/main", "feat/x", "someone") == []


def test_承認の壁の口は_CI_の検査から毎回動く(tmp_path):
    steps = yaml.safe_load((ROOT / ".github/workflows/spec-check.yml").read_text(encoding="utf-8"))["jobs"]["spec-check"]["steps"]
    step = next(s for s in steps if "change_log.py guard" in s.get("run", ""))
    assert "${{" not in step["run"] and step["env"]["AUTHOR"] == "${{ github.event.pull_request.user.login }}" and "if" not in step
    assert step["env"]["SHA"] == "${{ github.event.pull_request.head.sha }}" and '--sha "$SHA"' in step["run"]
    root = case(tmp_path, main=True)
    sign(root)
    bot_commit(root)
    r = cli(root, "guard", "--base", "origin/main", "--head", "feat/x", "--author", "someone")
    assert r.returncode == 1 and "変更の承認" in r.stdout
    assert cli(root, "guard", "--base", "origin/main", "--head", BRANCH, "--author", BOT, "--sha", "HEAD").returncode == 0
    assert cli(root, "guard", "--base", "origin/main", "--head", BRANCH, "--author", BOT, "--sha", "HEAD~1").returncode == 1


@pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する（承認の表は案件が書き換える物で、前に作った案件には後の行が無い）")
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
    assert last() == [PC.UNMET]       # 影響の確かめが、まだ済んでいない
    reviewed(root)
    assert last() == [PC.MET]


def test_台帳の検査は_spec_check_からも動き_ファイルの検査と重ねて言わない(tmp_path):
    root = case(tmp_path, row={"kind": "改造", "fixed_version": "1.1"}, main=True)
    got = [i["code"] for i in spec_check.run(root, None, False).items if i["code"].startswith("CH")]
    assert "CH3" in got and "CH6" in got and len(got) == len(set(got))


@pytest.mark.listing
def test_検査の記号は_重さの表に全部ある():
    levels = yaml.safe_load((ROOT / "templates/standards/check-levels.yaml").read_text(encoding="utf-8"))["levels"]
    assert {f"CH{i}" for i in range(1, 15)} | {"CH10.書きかけ", "CH10.受け入れ", "CH10.重なり", "CH10.戻す", "CH10.社内の語", "CH11.似た文", "CH13.記録"} <= set(levels)


def test_CH6_は_中身のファイルがある件ではエラー_前の形の記録では警告(tmp_path):
    level = lambda root: {i["level"] for i in spec_check.run(root, None, False).items if i["code"] == "CH6"}   # noqa: E731
    assert level(case(tmp_path / "a", row={"fixed_version": "1.1"}, main=True)) == {"error"}
    assert level(case(tmp_path / "b", row={"fixed_version": "1.1"}, file=False, main=True)) == {"warn"}


def test_前の形の記録の書き誤りは_承認の検査を増やした後も_依頼と凍結を止めない(tmp_path):
    """追加開発の検査を spec_check につなぐ前からある台帳。書き誤りがあっても、同期しただけで止まらない。"""
    old = {"decision": "承認", "approved_vendor_by": "a", "approved_vendor_on": "きのう", "fixed_version": "1.1", "kind": "改造", "priority": ""}
    root = case(tmp_path, row=old, file=False, main=True)
    for release in (None, "spec"):
        got = [i for i in spec_check.run(root, release, False).items if i["code"].startswith("CH")]
        assert got and not [i for i in got if i["level"] == "error"], got


def test_手引きと手順に_承認の順と_枝の保護の条件がある():
    skill = (ROOT / ".claude/skills/design-team/SKILL.md").read_text(encoding="utf-8")
    assert "1 本目を main に入れてから、2 本目" in skill and "change_log.py reviewed" in skill and "withdraws" in skill
    assert "番号が違っても" in skill and "コードは見ない" in skill and "先の件" in skill
    guide = ROOT.parent / "docs/guide-design.md"
    if guide.exists():       # 案件には無い
        text = guide.read_text(encoding="utf-8")
        assert "1 本目を main に入れてから、2 本目" in text and "コードオーナー" in text and "番号が違っても" in text and "同じ文を直す" in text
