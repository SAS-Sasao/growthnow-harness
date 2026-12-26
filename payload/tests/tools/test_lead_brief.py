"""案件を開いたときの表示と受け箱（tools/lead_brief.py）。gh と spec_check は作り物にする。"""
import datetime as dt
import json
import pathlib
import subprocess
import sys

import pytest
import yaml

import lead_authority as LA
import lead_brief as LB

ROOT = pathlib.Path(__file__).resolve().parents[2]
NOW = dt.datetime(2026, 12, 23, 9, 2, tzinfo=dt.timezone(dt.timedelta(hours=9)))
FACTS = ["## 案件の状態（hooks H1）", "- ブランチ: main", "- 案件の型: standard",
         "- 要件の承認のタグ（任意）: （無し） / 設計の凍結: （無し）",
         "- 問合せ: 2 件（未回答 2 件） / 未決（Q）: 0 件 / 決定（DC）: 0 件", "- 設計チームは要件の原本をそのまま読む"]


def put(root, path, data):
    p = root / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(data if isinstance(data, str) else yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")


def project(tmp_path, policy=None):
    put(tmp_path, LA.DEFAULT, (ROOT / LA.DEFAULT).read_text(encoding="utf-8"))
    if policy:
        put(tmp_path, LA.POLICY, policy)
    return tmp_path


def fake(prs=(), issues=(), offline=False, spec=None, comments=()):
    """GitHub の REST（gh api）だけを答える偽物。gh pr・gh issue（GraphQL）を呼んだら落とす（backlog 353）。"""
    by_sha = {f"sha{p['number']}": p for p in prs}

    def run(cmd, cwd, timeout=10):
        if cmd[:3] == ["git", "remote", "get-url"]:
            return 0, "https://github.com/o/r.git\n"
        if cmd[0] == "gh":
            if offline:
                return None
            assert cmd[1] == "api", cmd
            path = cmd[2]
            bare, first = path.split("?")[0], "page=" not in path or "page=1" in path
            if bare == "repos/o/r/pulls":
                return 0, json.dumps([{"number": p["number"], "title": p["title"], "draft": p["isDraft"], "state": "open",
                                       "head": {"ref": p["headRefName"], "sha": f"sha{p['number']}"},
                                       "base": {"ref": p["baseRefName"]}} for p in prs] if first else [])
            if bare.endswith("/check-runs"):
                rows = by_sha[bare.split("/")[-2]]["statusCheckRollup"]
                return 0, json.dumps({"check_runs": [
                    {"id": n, "name": c["name"], "status": "completed" if c.get("conclusion") else "in_progress",
                     "conclusion": str(c.get("conclusion") or "").lower() or None} for n, c in enumerate(rows)]})
            if bare.endswith("/status"):
                return 0, json.dumps({"statuses": []})
            if bare == "repos/o/r/issues":
                return 0, json.dumps([{"state": "open", **i} for i in issues] if first else [])
            return 0, json.dumps(list(comments) if first else [])
        if cmd[0] == "git":
            return LB.sh(cmd, cwd, timeout)
        return None if spec is None else (0, json.dumps(spec))
    return run


def pr(n, conclusion="SUCCESS", draft=False, base="main", head="feat/x", title="設計の段 2"):
    return {"number": n, "title": title, "isDraft": draft, "baseRefName": base, "headRefName": head,
            "statusCheckRollup": [{"name": "spec-check", "status": "COMPLETED", "conclusion": conclusion}]}


def test_記録も_WBS_も_gh_も無くても動く(tmp_path):
    text = LB.brief(project(tmp_path), [], fake(offline=True), NOW)
    assert "案件リード" in text and "2026-12-23 09:02" in text
    assert "PR・CI: 未取得（オフライン）" in text and "検査: 未取得" in text
    assert "WBS" not in text and "不在の間" not in text
    assert "要件定義を始める" in text


def test_表が無い案件でも落ちない(tmp_path):
    assert "案件リード" in LB.brief(tmp_path, [], fake(), NOW)


def test_並べ方と_15_行まで(tmp_path):
    root = project(tmp_path)
    put(root, "tools/spec_check.py", "")
    put(root, "docs/01-requirements/03-system/functional-requirements.yaml", {"items": []})
    put(root, "docs/02-design/01-functions/functions.yaml", {"items": []})
    put(root, LA.INBOX, {"items": [
        {"id": "IB-0001", "kind": "決めたこと", "summary": "画面を足した", "status": "未読"},
        {"id": "IB-0002", "kind": "聞きたいこと", "summary": "返品の扱い", "status": "未読", "blocks": []},
        {"id": "IB-0003", "kind": "聞きたいこと", "summary": "与信の限度の扱い", "status": "未読", "blocks": ["FN-012"]},
        {"id": "IB-0004", "kind": "聞きたいこと", "summary": "締めの日", "status": "回答済"},
        {"id": "IB-0005", "kind": "止まったこと", "summary": "帳票が通らない", "status": "未読"},
    ]})
    put(root, "docs/00-project/runs/20261222-1000-design.yaml",
        {"run_id": "20261222-1000-design", "team": "design", "result": "中断（上限）"})
    put(root, "docs/01-requirements/shared/inquiries.yaml",
        {"items": [{"id": "INQ-014", "status": "下書き", "due": "2026-12-01"},
                   {"id": "INQ-015", "status": "回答済み", "due": "2026-12-01"},
                   {"id": "INQ-016", "status": "下書き", "due": "TBD"},
                   {"id": "INQ-017", "status": "回答済", "due": "2026-12-01"},
                   {"id": "INQ-018", "status": "反映済", "due": "2026-12-01"}]})
    run = fake(prs=[pr(38), pr(41, "FAILURE"), pr(42, draft=True)],
               issues=[{"number": 7, "title": "受注", "labels": [{"name": "loop:blocked"}]}],
               spec={"errors": [], "warnings": [{"priority": "高"}, {"priority": "中"}]})
    text = LB.brief(root, FACTS, run, NOW)
    lines = text.split("\n")
    assert len(lines) <= 15
    mine = text[text.index("あなたにお願い"):text.index("リードが進める")]
    lead = text[text.index("リードが進める"):]
    assert mine.index("IB-0003") < mine.index("IB-0002") < mine.index("IB-0005"), "人の答えで止まっている作業が先"
    assert "（ほか" in mine
    assert lead.index("IB-0004") < lead.index("PR #41") < lead.index("design の続き")
    assert "（ほか 1 件）" in lead, "期限切れの問合せは 4 件目"
    assert "決めたこと 1 件・聞きたいこと 2 件・止まったこと 1 件" in text
    assert "検査: エラー 0・高 1" in text and "期限切れ 1 件" in text and "案件の型: standard" in text
    assert "要件定義" not in lines[1].split("（")[0] and lines[1].startswith("段階: 設計")


def test_main_へのマージは_段に合わせて人かリードに出る(tmp_path):
    root = project(tmp_path)
    run = fake(prs=[pr(38), pr(39, base="req/x")])
    text = LB.brief(root, [], run, NOW)
    mine, lead = text.split("リードが進めること")
    assert "PR #38" in mine and "PR #39 のマージ" in lead, "main は人、作業の枝どうしはリード"
    put(root, LA.POLICY, {"ops": {"W12": {"level": "notify"}}})
    assert "PR #38 のマージ" in LB.brief(root, [], run, NOW).split("リードが進めること")[1]


def test_main_の遅れを出し_最後の行は進めての受け方(tmp_path):
    root = project(tmp_path)

    def git(*a):
        subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], cwd=root, check=True,
                       capture_output=True)

    git("init", "-q", "-b", "main")
    git("add", "-A")
    git("commit", "-qm", "a")
    git("commit", "-qm", "b", "--allow-empty")
    git("update-ref", "refs/remotes/origin/main", "HEAD")
    assert "main が遅れている" not in LB.brief(root, FACTS, fake(), NOW)
    git("reset", "-q", "--soft", "HEAD~1")
    lines = LB.brief(root, FACTS, fake(), NOW).split("\n")
    assert lines[1] == "main が遅れている: origin/main より 1 コミット。始める前に最新を取り込む"
    assert lines[-1] == LB.FOOTER and "進めて" in lines[-1] and len(lines) <= 15
    (root / ".claude/hooks").mkdir(parents=True, exist_ok=True)
    (root / ".claude/hooks/check_fresh.py").write_text("", encoding="utf-8")
    assert "main が遅れている" not in LB.brief(root, FACTS, fake(), NOW), "遅れは check_fresh.py が知らせる（2 回出さない）"


def test_originが進んでいれば_fetch前でも遅れを出す(tmp_path):
    root, origin = project(tmp_path / "mine"), tmp_path / "origin.git"

    def git(cwd, *a):
        return subprocess.run(["git", "-c", "user.email=t@example.invalid", "-c", "user.name=t", *a], cwd=cwd,
                              check=True, capture_output=True, text=True).stdout.strip()

    git(tmp_path, "init", "-q", "--bare", "-b", "main", str(origin))
    git(root, "init", "-q", "-b", "main")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "a")
    git(root, "remote", "add", "origin", str(origin))
    git(root, "push", "-q", "origin", "main")
    assert "main が遅れている" not in LB.brief(root, FACTS, fake(), NOW)
    git(tmp_path, "clone", "-q", str(origin), "other")
    git(tmp_path / "other", "commit", "-qm", "b", "--allow-empty")
    git(tmp_path / "other", "push", "-q", "origin", "main")
    head = git(root, "rev-parse", "origin/main")
    assert "の最新がまだ手元に無い" in LB.brief(root, FACTS, fake(), NOW)
    assert git(root, "rev-parse", "origin/main") == head          # 表示は参照を動かさない
    git(root, "fetch", "-q", "origin")
    assert "より 1 コミット" in LB.brief(root, FACTS, fake(), NOW)


def test_行が多くても_進めての行は残る(tmp_path):
    root = project(tmp_path)
    put(root, LA.INBOX, {"items": [{"id": f"IB-000{n}", "kind": "聞きたいこと", "summary": "x", "status": "未読"}
                                   for n in range(1, 6)]})
    facts = FACTS + ["- 足された行"]
    text = LB.brief(root, facts, fake(prs=[pr(n, "FAILURE") for n in range(1, 6)]), NOW)
    assert len(text.split("\n")) <= 15 and text.endswith(LB.FOOTER) and "足された行" in text


def test_WBS_の今週と遅れ(tmp_path):
    root = project(tmp_path)
    put(root, "docs/01-requirements/04-plan/plan.yaml", {"wbs": {"items": [
        {"task": "受注の画面", "steps": [], "start": "2026-12-01", "end": "2026-12-10"},
        {"task": "出荷の画面", "steps": [], "start": "2026-12-21", "end": "2026-12-25"},
        {"task": "済んだ作業", "steps": [], "start": "2026-12-01", "end": "2026-12-02", "status": "完了"}]}})
    assert "WBS: 今週 1・遅れ 1（受注の画面 ほか）" in LB.brief(root, [], fake(), NOW)


def test_同じ内容なら検査を回し直さない(tmp_path):
    root = project(tmp_path)
    put(root, ".gitignore", ".claude/state/\n")
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x"]):
        subprocess.run(["git", *a], cwd=root, check=True)
    put(root, "tools/spec_check.py", "")
    calls = []
    inner = fake(spec={"errors": [1]})

    def run(cmd, cwd, timeout=10):
        calls.append(cmd)
        return inner(cmd, cwd, timeout)

    first = LB.checks(root, run)
    n = sum(c[0] == sys.executable for c in calls)
    assert LB.checks(root, run) == first and sum(c[0] == sys.executable for c in calls) == n
    put(root, "docs/a.yaml", "x: 1\n")
    LB.checks(root, run)
    assert sum(c[0] == sys.executable for c in calls) > n


def test_時間で打ち切った案件は_次から待たせない(tmp_path, monkeypatch):
    root = project(tmp_path)
    put(root, ".gitignore", ".claude/state/\n")
    for a in (["init", "-q"], ["add", "-A"], ["-c", "user.email=t@example.invalid", "-c", "user.name=t", "commit", "-qm", "x"]):
        subprocess.run(["git", *a], cwd=root, check=True)
    put(root, "tools/spec_check.py", "")
    monkeypatch.setattr(LB, "SPEC_TIMEOUT", 0)
    calls = []

    def slow(cmd, cwd, timeout=10):
        if cmd[0] != sys.executable:
            return LB.sh(cmd, cwd, timeout)
        calls.append(timeout)
        return None if timeout is not None else (0, json.dumps({"errors": [], "warnings": []}))

    assert LB.checks(root, slow) == {"spec": None, "ready": None, "stale": True}
    assert LB.checks(root, slow)["spec"] is None and calls == [0], "2 回目は回さない"
    assert LB.checks(root, slow, wait=True)["spec"] == {"errors": 0, "high": 0} and calls == [0, None]
    put(root, "docs/a.yaml", "x: 1\n")
    assert LB.checks(root, slow) == {"spec": {"errors": 0, "high": 0}, "ready": None, "stale": True}


def test_要件の確かめは_足りない原本とエラーを数える(tmp_path):
    # 案件の原本のそろい具合で結果が変わらないように、同梱の目録だけを置いた根で数える
    put(tmp_path, "docs/documents.yaml", (ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    got = LB._ready(tmp_path, 2)
    assert got and not got["ok"] and got["lacking"] > 2


def test_後で同じチームが回っていれば_前の中断は出さない(tmp_path):
    put(tmp_path, "docs/00-project/runs/20261221-0554-design.yaml", {"team": "design", "result": "止めた（人を呼ぶ）"})
    put(tmp_path, "docs/00-project/runs/20261221-1004-design.yaml", {"team": "design", "result": "完了"})
    put(tmp_path, "docs/00-project/runs/20261220-1000-req.yaml", {"team": "req", "result": "中断（上限）"})
    assert [r["team"] for r in LB.stopped_runs(tmp_path)] == ["req"]


def test_フェーズの切り直しの記録が新しい側に_3_件あっても_前の中断と人を呼んで止めた実行は出る(tmp_path):
    put(tmp_path, "docs/00-project/runs/20261221-0554-design.yaml", {"team": "design", "result": "中断（上限）"})
    put(tmp_path, "docs/00-project/runs/20261220-1000-req.yaml", {"team": "req", "result": "止めた（人を呼ぶ）"})
    for t in ("090000", "100000", "110000"):   # tools/wbs_phases.py が書く記録の形（team も result も無い）
        run_id = f"20261222-{t}-phase-cutover"
        put(tmp_path, f"docs/00-project/runs/{run_id}.yaml", {"run_id": run_id, "split": {}, "renumber": {}, "bundle_values": [], "notices": []})
    assert [r["team"] for r in LB.stopped_runs(tmp_path)] == ["design", "req"]


def comment(login, body, kind="User"):
    return {"user": {"login": login, "type": kind}, "body": body, "html_url": "https://example.invalid/c"}


def test_答えにするのは承認者の人のコメントだけ(tmp_path):
    root = project(tmp_path, {"approvers": ["pm-login", "bot[bot]"]})
    for q in ("一つ目", "二つ目", "三つ目"):
        LB.add_inbox(root, "聞きたいこと", q)
    run = fake(comments=[comment("someone", "IB-0001: 足す"), comment("bot[bot]", "IB-0001: 足す", "Bot"),
                         comment("someone", "pm-login です。IB-0001: 足す"),
                         comment("pm-login", "IB-0002: 足さない\n文の中の IB-0003: は拾わない"),
                         comment("pm-login", "IB-9999: x")])
    assert LB.collect(root, 1, run) == ["IB-0002"]
    rows = {r["id"]: r for r in LB.items_of(root / LA.INBOX)}
    assert rows["IB-0002"]["answer"] == "足さない" and rows["IB-0002"]["status"] == "回答済"
    assert rows["IB-0002"]["answered_by"].startswith("PR のコメント")
    assert rows["IB-0001"]["status"] == "未読" and rows["IB-0003"]["status"] == "未読"


def test_承認者がいなければ何も取り込まない(tmp_path):
    root = project(tmp_path)
    LB.add_inbox(root, "聞きたいこと", "x")
    assert LB.collect(root, 1, fake(comments=[comment("pm-login", "IB-0001: y")])) == []


def test_受け箱は聞きたいことが先頭(tmp_path):
    root = project(tmp_path)
    jd, ib = LB.add_judgment(root, "N01", "足す方を選んだ", "画面を足した", undo="コミットを戻す")
    q = LB.add_inbox(root, "聞きたいこと", "返品の扱いは A か B か" * 10, blocks=["FN-012"])
    text = LB.inbox_markdown(root)
    assert text.index("聞きたいこと（1 件）") < text.index("決めたこと（1 件）") < text.index("止まったこと（0 件）")
    assert "止まっている作業: FN-012" in text and (jd, ib, q) == ("JD-0001", "IB-0001", "IB-0002")
    assert len(LB.items_of(root / LA.INBOX)[1]["summary"]) <= 60
    assert LA.verify(root) == []


def test_雛形の頭書きを残して書き足す(tmp_path):
    root = project(tmp_path)
    head = "# 頭書きの 1 行目\n# 頭書きの 2 行目\n"
    put(root, LA.INBOX, head + "items: []\n")   # 案件の inbox.yaml は読まない（無い案件も、書き足した案件もある）
    LB.add_inbox(root, "決めたこと", "x")
    assert (root / LA.INBOX).read_text(encoding="utf-8").startswith(head)


# 配る雛形の中身の確かめ。案件は自分の原本や設定を書き換えるので、汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


@GENERIC
def test_配る雛形は空で_権限の表に合っている():
    assert LB.items_of(ROOT / LA.INBOX) == [] and LB.items_of(ROOT / LA.JUDGMENTS) == []
    assert LA.load(ROOT)["errors"] == []


def test_hooks_の表示は_15_行までで_ループでは出さない(tmp_path):
    import os
    env = dict(os.environ, CLAUDE_PROJECT_DIR=str(project(tmp_path)))
    env.pop("GROWTHNOW_LOOP", None)

    def start(**extra):
        return subprocess.run([sys.executable, str(ROOT / ".claude/hooks/session_start.py")], input="{}",
                              capture_output=True, text=True, env=dict(env, **extra), check=True).stdout

    out = json.loads(start())
    text = out["hookSpecificOutput"]["additionalContext"]
    assert text.startswith("案件リード") and len(text.split("\n")) <= 15 and out["systemMessage"] == text
    assert "問合せ: 0 件" in text
    assert start(GROWTHNOW_LOOP="1") == ""
