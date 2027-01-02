#!/usr/bin/env python3
"""lead_brief — 案件を開いたときの「今やるべきこと」と、案件リードの受け箱（モデルは使わない）。

  uv run python tools/lead_brief.py now                 # 15 行までの表示（hooks の session_start が同じものを出す）
  uv run python tools/lead_brief.py refresh             # 時間で打ち切らずに検査を回し、表示の検査の値を作り直す
  uv run python tools/lead_brief.py inbox               # 受け箱を短い Markdown にする（聞きたいことが先）
  uv run python tools/lead_brief.py inbox --pr 12       # 記録の PR の本文を、その Markdown に作り直す
  uv run python tools/lead_brief.py collect --pr 12     # 承認者（lead-policy.yaml の approvers）のコメントを答えとして取り込む

読むものが無い・道具が無い・gh が使えないときも落ちない（その欄を「未取得」か出さない）。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import datetime as dt
import hashlib
import json
import os
import pathlib
import re
import signal
import subprocess
import sys
import tempfile
import time

try:
    import source_yaml as yaml
except ImportError:   # 案件の .venv が無い環境
    yaml = None

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gh_rest as GR  # noqa: E402
import id_shapes  # noqa: E402
import lead_authority as LA  # noqa: E402
import naming  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
CACHE = ".claude/state/lead/brief-cache.json"
RUNS = "docs/00-project/runs"
REQ = "docs/01-requirements"
RECORDS_BRANCH = "lead/records"
MAX_LINES = 15
PER_COLUMN = 3
WIDTH = 90
SPEC_TIMEOUT = 20
GH_TIMEOUT = 5
FETCH_TIMEOUT = 5
# 表示の最後の行。古い CLAUDE.md の案件は HARNESS.md を読まないので、「進めて」の受け方はここで必ず伝える
FOOTER = "「進めて」と言えば、このセッションが案件リードとして対応します（Skill lead。番号で選べる。詳しくは /status）"
DONE_INQ = ("回答済", "反映済", "仮置き")   # spec_check.DONE_INQ と同じ。比べる前に naming.sumi で「済み」をそろえる
KINDS = ("聞きたいこと", "決めたこと", "止まったこと")
HEADERS = {
    LA.JUDGMENTS: "# 案件リードの判断の記録（JD-NNNN）。書くのは案件リード。消さない。\n",
    LA.INBOX: "# 案件リードの受け箱（IB-NNNN）。書くのは案件リード（答えは人）。読む: uv run python tools/lead_brief.py inbox\n",
}


def sh(cmd: list[str], cwd: pathlib.Path, timeout: float = 10) -> tuple[int, str] | None:
    """(終了コード, 標準出力)。起動できない・時間切れは None。"""
    try:
        p = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=timeout,
                           env=dict(os.environ, GH_PROMPT_DISABLED="1", GIT_TERMINAL_PROMPT="0"))
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.returncode, p.stdout


def net_git(root: pathlib.Path, args: list[str], timeout: float, out=subprocess.DEVNULL) -> bool:
    """通信する git。時間切れは子のプロセスごと止める（残った子の出力を待たないため、出力はパイプにしない）。"""
    env = dict(os.environ, GIT_TERMINAL_PROMPT="0")
    env.setdefault("GIT_SSH_COMMAND", "ssh -oBatchMode=yes")
    try:
        p = subprocess.Popen(["git", *args], cwd=root, env=env, start_new_session=True,
                             stdin=subprocess.DEVNULL, stdout=out, stderr=subprocess.DEVNULL)
    except OSError:
        return False
    try:
        return p.wait(timeout=timeout) == 0
    except subprocess.TimeoutExpired:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            p.kill()
        p.wait()
        return False


def fetch(root: pathlib.Path, timeout: float = FETCH_TIMEOUT) -> bool:
    return net_git(root, ["fetch", "--quiet", "origin"], timeout)


def remote_head(root: pathlib.Path, branch: str, timeout: float = FETCH_TIMEOUT) -> str:
    """origin の枝の今の先頭。fetch でなく ls-remote（同時に走る hook の fetch と参照を取り合わない）。取れなければ空。"""
    with tempfile.TemporaryFile("w+") as out:
        if not net_git(root, ["ls-remote", "origin", f"refs/heads/{branch}"], timeout, out):
            return ""
        out.seek(0)
        return (out.read().split() or [""])[0]


def now_local() -> dt.datetime:
    return dt.datetime.now().astimezone()


def load_yaml(path: pathlib.Path):
    if yaml is None or not path.exists():
        return None
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return None


def items_of(path: pathlib.Path) -> list[dict]:
    doc = load_yaml(path)
    rows = doc.get("items") if isinstance(doc, dict) else None
    return [r for r in rows if isinstance(r, dict)] if isinstance(rows, list) else []


def clip(text: str, width: int = WIDTH) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= width else text[: width - 1] + "…"


# ---------------------------------------------------------------- 記録を書く（lead_run・lead_merge も使う）
def write_items(root: pathlib.Path, path: str, items: list[dict]) -> None:
    p = root / path
    head = ""
    if p.exists():
        for line in p.read_text(encoding="utf-8").splitlines(keepends=True):
            if not line.startswith("#"):
                break
            head += line
    p.parent.mkdir(parents=True, exist_ok=True)
    body = yaml.safe_dump({"items": items}, allow_unicode=True, sort_keys=False, width=1000)
    p.write_text((head or HEADERS.get(path, "")) + body, encoding="utf-8")


def _rows_for_write(root: pathlib.Path, path: str) -> list[dict]:
    """書き足す前に読む。壊れた YAML は黙って捨てずに止める。"""
    p = root / path
    if not p.exists():
        return []
    doc = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    return list(doc.get("items") or [])


def _next_id(rows: list[dict], prefix: str) -> str:
    n = max((int(m[1]) for r in rows if (m := re.fullmatch(id_shapes.of(prefix, capture=True), str(r.get("id"))))), default=0)
    return f"{prefix}-{n + 1:04d}"


def add_inbox(root: pathlib.Path, kind: str, summary: str, refs=(), blocks=(), **extra) -> str:
    rows = _rows_for_write(root, LA.INBOX)
    new = _next_id(rows, "IB")
    rows.append({"id": new, "kind": kind, "summary": clip(summary, 60), "refs": list(refs), "blocks": list(blocks),
                 "since": now_local().isoformat(timespec="seconds"), "status": "未読", "answer": None, "answered_by": None,
                 **extra})
    write_items(root, LA.INBOX, rows)
    return new


def add_judgment(root: pathlib.Path, op: str, decided: str, summary: str, basis=(), affects=(), undo: str = "",
                 refs=()) -> tuple[str, str]:
    """判断の記録を 1 件と、受け箱の「決めたこと」を 1 件。(JD, IB) の ID を返す。"""
    rows = _rows_for_write(root, LA.JUDGMENTS)
    new = _next_id(rows, "JD")
    inbox = add_inbox(root, "決めたこと", summary, refs=[new, *refs])
    rows.append({"id": new, "at": now_local().isoformat(timespec="seconds"), "op": op, "decided": decided,
                 "basis": list(basis), "affects": list(affects), "undo": undo, "inbox": inbox})
    write_items(root, LA.JUDGMENTS, rows)
    return new, inbox


# ---------------------------------------------------------------- 受け箱 → Markdown
def inbox_markdown(root: pathlib.Path) -> str:
    """聞きたいこと（止まっている作業つき）→ 決めたこと → 止まったこと。答えの済んだもの・取り下げは出さない。"""
    rows = [r for r in items_of(root / LA.INBOX) if r.get("status") == "未読"]
    out = ["## 案件リードの受け箱", ""]
    for kind in KINDS:
        mine = [r for r in rows if r.get("kind") == kind]
        out.append(f"### {kind}（{len(mine)} 件）")
        for r in mine:
            line = f"- {r.get('id')}: {clip(r.get('summary', ''))}"
            if r.get("blocks"):
                line += f"（止まっている作業: {'・'.join(map(str, r['blocks']))}）"
            if r.get("refs"):
                line += f" [{', '.join(map(str, r['refs']))}]"
            out.append(line)
        out.append("")
    out.append("答え方: この PR に `IB-0001: 答え` の形でコメントする（取り込むのは承認者のコメントだけ）。"
               "手元なら `claude` で `/lead 戻り`。")
    try:
        import after_guard
        rest, _, notes = after_guard.remaining(root)
        out += ["", "### 守る物に残っている違い", after_guard.listed(rest), "", after_guard.hand(root, rest)] if rest else []
        out += ["", f"### {after_guard.DOCKERS}", *[f"- {after_guard.clean(p)}" for p in notes]] if notes else []
    except (ImportError, OSError, ValueError, KeyError) as e:          # 守りが見られなくても、受け箱は見せる
        print(f"lead_brief: 守る物の違いを見られなかった（{type(e).__name__}）", file=sys.stderr)
    return "\n".join(out) + "\n"


def collect(root: pathlib.Path, pr: int, run=sh, ref: str | None = None) -> list[str]:
    """記録の PR のコメントから、承認者（人のアカウント）の `IB-NNNN: 答え` だけを取り込む。取り込んだ ID を返す。
    書き手は GitHub の API の値で確かめる（本文の名乗りは見ない）。"""
    approvers = {a.lower() for a in LA.load(root, ref)["approvers"]}
    if not approvers:
        return []
    try:
        comments = GR.pages(root, run, f"repos/{{repo}}/issues/{int(pr)}/comments")
    except GR.GhError as e:
        raise RuntimeError(f"PR のコメントを読めない（gh api）: {e}") from e
    rows = _rows_for_write(root, LA.INBOX)
    by_id = {str(r.get("id")): r for r in rows}
    done = []
    for c in comments:
        user = c.get("user") or {}
        if user.get("type") != "User" or str(user.get("login", "")).lower() not in approvers:
            continue
        for ib, answer in re.findall(rf"^\s*({id_shapes.FORMAT['IB']})\s*[:：]\s*(\S.*?)\s*$", c.get("body") or "", re.M):
            row = by_id.get(ib)
            if row is None or row.get("status") != "未読":
                continue
            row.update(status="回答済", answer=answer, answered_by=f"PR のコメント {c.get('html_url', '')}")
            done.append(ib)
    if done:
        write_items(root, LA.INBOX, rows)
    return done


# ---------------------------------------------------------------- 状態を読む
def _cache_key(root: pathlib.Path, run) -> str | None:
    """HEAD のコミットと、変更中のファイル（と更新の時刻）の組。"""
    head = run(["git", "rev-parse", "HEAD"], root, 10)
    status = run(["git", "status", "--porcelain", "-z", "-uall"], root, 10)
    if not head or not status or head[0] != 0 or status[0] != 0:
        return None
    parts = [head[1].strip()]
    for entry in filter(None, status[1].split("\0")):
        path = root / entry[3:]
        parts.append(f"{entry}:{path.stat().st_mtime_ns if path.exists() else 0}")
    return hashlib.sha256("\n".join(parts).encode()).hexdigest()


def _spec(root: pathlib.Path, run, timeout: float | None) -> dict | None:
    tool = root / "tools/spec_check.py"
    if not tool.exists():
        return None
    got = run([sys.executable, str(tool), "--json"], root, timeout)
    if not got:
        return None
    try:
        return json.loads(got[1])
    except json.JSONDecodeError:
        return None


def _ready(root: pathlib.Path, errors: int) -> dict | None:
    """要件の確かめ（spec_check --ready design）の結論。--ready は検査を何度も回すので、足りない原本の調べだけを
    req_ready の決まりで行い、エラーの件数は 1 回の検査の値を使う。"""
    try:
        import render_forms
        import req_ready
        catalog = render_forms.load_catalog(root)[0]
        has_input = any((root / req_ready.INPUT_DIR).glob("*.yaml"))
        found = {p.name: p for p in (root / REQ).rglob("*.yaml")}
        lacking = errors + sum(1 for e in req_ready.required_sources(catalog, has_input)
                               if (n := pathlib.PurePosixPath(e).name) not in found or req_ready.is_empty(load_yaml(found[n])))
        documents = bool(catalog.get("documents"))
    except Exception:
        return None
    return {"ok": documents and not lacking, "lacking": lacking} if documents else None


def checks(root: pathlib.Path, run=sh, wait: bool = False) -> dict:
    """spec_check の件数と要件の確かめ: {spec, ready, stale}。同じ内容なら前の結果を使う。
    SPEC_TIMEOUT 秒で打ち切る。打ち切った案件では、次から開くたびに待たせないよう、回さずに前の値を返す
    （stale）。wait=True（refresh。案件リードの tick の前に回す）は打ち切らずに回して値を作り直す。"""
    key = _cache_key(root, run)
    cache = root / CACHE
    try:
        saved = json.loads(cache.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        saved = {}
    old = saved.get("value") or {"spec": None, "ready": None}
    if key and saved.get("key") == key and saved.get("value"):
        return dict(old, stale=False)

    def save(data: dict) -> None:
        if key:
            cache.parent.mkdir(parents=True, exist_ok=True)
            cache.write_text(json.dumps(data, ensure_ascii=False), encoding="utf-8")

    if saved.get("slow") and not wait:
        return dict(old, stale=True)
    started = time.monotonic()
    full = _spec(root, run, None if wait else SPEC_TIMEOUT)
    took = time.monotonic() - started
    if full is None:
        if not wait and took >= SPEC_TIMEOUT:
            save(dict(saved, slow=True))
        return dict(old, stale=True)
    errors = len(full.get("errors", []))
    value = {"spec": {"errors": errors, "high": sum(1 for w in full.get("warnings", []) if w.get("priority") == "高")},
             "ready": _ready(root, errors)}
    save({"key": key, "value": value, "slow": took >= SPEC_TIMEOUT})
    return dict(value, stale=False)


def wbs(root: pathlib.Path, today: dt.date) -> dict | None:
    """今週の予定の行と遅れの行（成果物の行を数える。読み方は wbs_sheet）。WBS が無い・読めないときは None。"""
    plan = load_yaml(root / REQ / "04-plan/plan.yaml")
    block = plan.get("wbs") if isinstance(plan, dict) else None
    if not isinstance(block, dict) or not block.get("items"):
        return None
    try:
        import wbs_sheet
        monday = today - dt.timedelta(days=today.weekday())
        sunday = monday + dt.timedelta(days=6)
        week, late = [], []
        for item in block["items"]:
            if not isinstance(item, dict):
                continue
            open_leaves = [x for x in wbs_sheet.expand(item, block) if x["status"] != "完了"]
            name = str(item.get("task") or item.get("deliverable") or "")
            if any(x["end"] and x["end"] < today for x in open_leaves):
                late.append(name)
            elif any(x["start"] and x["end"] and x["start"] <= sunday and x["end"] >= monday for x in open_leaves):
                week.append(name)
    except Exception:
        return None
    return {"week": week, "late": late}


def inquiries(root: pathlib.Path, today: dt.date) -> list[str]:
    """回答の期限が切れた問合せの ID。"""
    out = []
    for r in items_of(root / REQ / "shared/inquiries.yaml"):
        if naming.sumi(r.get("status")) in DONE_INQ:
            continue
        try:
            due = dt.date.fromisoformat(str(r.get("due"))[:10])
        except ValueError:
            continue
        if due < today:
            out.append(str(r.get("id")))
    return out


def stopped_runs(root: pathlib.Path) -> list[dict]:
    """新しい順の 3 件のうち、中断か人を呼んで止めた実行（案件リード自身の記録と、フェーズの切り直しの記録は数えない）。
    同じチームの後の実行があるものは、片付いたとみなして出さない。"""
    found = sorted((root / RUNS).glob("*.yaml"), reverse=True) if (root / RUNS).is_dir() else []
    out, seen = [], set()
    for p in [p for p in found if not p.stem.endswith(("-lead", "-phase-cutover"))][:3]:
        doc = load_yaml(p)
        team = str(doc.get("team") or "?") if isinstance(doc, dict) else "?"
        if team in seen:
            continue
        seen.add(team)
        if isinstance(doc, dict) and str(doc.get("result", "")).startswith(("中断", "止めた")):
            out.append({"run_id": str(doc.get("run_id") or p.stem), "team": str(doc.get("team") or "?"),
                        "result": str(doc["result"])})
    return out


def ci_state(rollup: list[dict] | None) -> tuple[str, list[str]]:
    """(success | failure | pending | none, 落ちた検査の名前)。"""
    failed, pending, ok = [], False, False
    for c in rollup or []:
        state = str(c.get("conclusion") or c.get("state") or "").upper()
        if state in ("FAILURE", "ERROR", "CANCELLED", "TIMED_OUT", "ACTION_REQUIRED", "STARTUP_FAILURE"):
            failed.append(str(c.get("name") or c.get("context") or "?"))
        elif state == "SUCCESS":
            ok = True
        elif state not in ("SKIPPED", "NEUTRAL"):
            pending = True
    if failed:
        return "failure", failed
    return ("pending" if pending else "success" if ok else "none"), []


def github(root: pathlib.Path, run=sh) -> dict:
    """開いている PR（head の検査の結果つき）と、開いている Issue。取れなければ None。
    REST（gh api）だけで読む。クラウドのセッションでは GraphQL が使えない（backlog 353）。"""
    def quick(cmd, cwd, timeout=GH_TIMEOUT):
        return run(cmd, cwd, min(timeout, GH_TIMEOUT))

    def ask(fn, *args, **kw):
        try:
            return fn(root, *args, run=quick, **kw)
        except GR.GhError:
            return None

    def with_checks(p):
        checks = ask(GR.pr_checks, p["number"], sha=p.get("headRefOid"))
        return {**p, "statusCheckRollup": checks or []}

    with concurrent.futures.ThreadPoolExecutor(4) as pool:
        prs = pool.submit(ask, GR.pr_list)
        issues = pool.submit(ask, GR.issue_list)
        got = prs.result()
        got = None if got is None else list(pool.map(with_checks, got[:30]))
        return {"prs": got, "issues": issues.result()}


def session_facts(root: pathlib.Path, run=sh) -> list[str]:
    """hooks の session_start が数える状態の行（数え方は 1 か所にする）。"""
    hook = root / ".claude/hooks/session_start.py"
    if not hook.exists():
        return []
    try:
        p = subprocess.run([sys.executable, str(hook), "--facts"], input="{}", capture_output=True, text=True, timeout=30,
                           env=dict(os.environ, CLAUDE_PROJECT_DIR=str(root)), cwd=root)
        return [str(x) for x in json.loads(p.stdout)]
    except Exception:
        return []


# ---------------------------------------------------------------- 並べる
def _column(rows: list[str], labels: list[str]) -> list[str]:
    out = [f"  {label} {clip(text)}" for label, text in zip(labels, rows[:PER_COLUMN])]
    if len(rows) > PER_COLUMN:
        out[-1] += f"（ほか {len(rows) - PER_COLUMN} 件）"
    return out


def brief(root: pathlib.Path = ROOT, facts: list[str] | None = None, run=sh, now: dt.datetime | None = None) -> str:
    """15 行までの表示。並べ方は決まっている（モデルに選ばせない）:
    人の答えで止まっている作業 → 人の承認待ち → 落ちた CI・止まったループ → 前回の中断の続き → 呼ぶ順の次の段。"""
    now = now or now_local()
    today = now.date()
    facts = session_facts(root, run) if facts is None else facts
    cfg = None
    try:
        cfg = LA.load(root)
    except Exception:
        pass
    merge_ok = {op: bool(cfg) and cfg["ops"][op]["level"] != "wait" for op in ("W12", "N03")}

    def git(*a):
        got = run(["git", *a], root, 10)
        return got[1].strip() if got and got[0] == 0 else ""

    branch = git("branch", "--show-current") or "不明"
    sha = git("rev-parse", "--short=7", "HEAD")
    default = git("symbolic-ref", "--short", "refs/remotes/origin/HEAD").removeprefix("origin/") or "main"
    tip = remote_head(root, default) if git("remote", "get-url", "origin") else ""
    behind = git("rev-list", "--count", f"HEAD..{tip or f'origin/{default}'}")
    unfetched = bool(tip) and not behind      # origin の先頭がまだ手元に無い
    spec_tag = git("tag", "--list", "spec/v*", "--sort=-v:refname").split("\n")[0]
    with concurrent.futures.ThreadPoolExecutor(2) as pool:
        check_job = pool.submit(checks, root, run)
        gh_job = pool.submit(github, root, run)
        chk, gh = check_job.result(), gh_job.result()

    inbox = items_of(root / LA.INBOX)
    unread = [r for r in inbox if r.get("status") == "未読"]
    answered = [r for r in inbox if r.get("status") == "回答済"]
    has_req = any((root / REQ).glob("0[0-4]*/*.yaml"))
    has_design = any((root / "docs/02-design").rglob("*.yaml"))
    ready = chk.get("ready")
    spec = chk.get("spec")

    ask: list[str] = []      # あなたにお願いしたいこと
    do: list[str] = []       # リードが進めること
    # (1) 人の答えで止まっている作業。答えが来たものは反映する
    for r in sorted(unread, key=lambda r: not r.get("blocks")):
        if r.get("kind") in ("聞きたいこと", "止まったこと"):
            stop = f"（止まっている: {'・'.join(map(str, r['blocks']))}）" if r.get("blocks") else ""
            ask.append(f"{r.get('id')} {r.get('summary', '')}{stop}")
    if answered:
        do.append(f"受け箱の答えを反映する（{'・'.join(str(r.get('id')) for r in answered[:5])}）")
    # (2) 人の承認待ち（フェーズゲート・レビュー・マージ）
    failing = []
    for p in (gh.get("prs") or []):
        state, failed = ci_state(p.get("statusCheckRollup"))
        num, title = p.get("number"), p.get("title", "")
        if state == "failure":
            failing.append(f"PR #{num} の CI が落ちている（{', '.join(failed[:2])}）→ 担当に直させる")
        elif state == "pending":
            continue
        elif p.get("headRefName") == RECORDS_BRANCH:
            ask.append(f"案件リードの記録の PR #{num} を読んでマージ")
        else:
            op = "W12" if p.get("baseRefName") == default else "N03"
            ci = "CI 合格" if state == "success" else "CI の検査なし"
            if p.get("isDraft") or not merge_ok[op]:
                ask.append(f"PR #{num} のレビューとマージ（{ci}{'・ドラフト' if p.get('isDraft') else ''}。{title}）")
            else:
                do.append(f"PR #{num} のマージ（{ci}。条件は tools/lead_merge.py が確かめる）")
    if has_design and not spec_tag and spec and not spec["errors"]:
        ask.append("設計の凍結（spec/v1）を承認するかの判断（先に spec_check --release spec で確かめる）")
    # (3) 落ちた CI・止まったループ
    loop_running = False
    for i in (gh.get("issues") or []):
        labels = {l.get("name") for l in i.get("labels") or []}
        if "loop:blocked" in labels:
            ask.append(f"Issue #{i.get('number')} の実装のループが止まっている（{i.get('title', '')}）")
        elif "loop:run" in labels:
            loop_running = True
    do += failing
    # (4) 前回の中断の続き
    for r in stopped_runs(root):
        if r["result"].startswith("中断"):
            do.append(f"{r['team']} の続き（前回 {r['result']}。{r['run_id']}）")
        else:
            ask.append(f"{r['team']} の実行が人を呼んで止まった（{r['run_id']}）")
    expired = inquiries(root, today)
    if expired:
        do.append(f"期限切れの問合せ {len(expired)} 件（{', '.join(expired[:3])}）を一覧で知らせる")
    # (5) 呼ぶ順の表の次の段
    if not has_req:
        stage = "開始前"
        if not (root / "docs/00-project/kickoff.yaml").exists():   # 初回の呼ぶ順は PJ 管理チームが先（.claude/skills/lead/references/order.md）
            do.append("PJ 開始前の取り決めを決める（/pm-team。開発方式・ツール・議事録の承認・レビューの期限・体制を PM と壁打ち）")
        do.append("要件定義を始める（/req-team。RFP などの入力が要る）")
    elif spec_tag:
        stage = "実装"
        if not loop_running:
            do.append(f"実装を進める（/build-loop。凍結した {spec_tag}）")
    elif has_design:
        stage = "設計"
        if spec and spec["errors"]:
            do.append(f"検査のエラー {spec['errors']} 件を担当に直させる（/design-team）")
    else:
        stage = "要件定義"
        if ready and ready["ok"]:
            do.append("設計を始める（/design-team）")
        elif ready:
            do.append(f"要件の足りないところを埋める（/req-team。{ready['lacking']} 件）")

    counts = next((f[2:] for f in facts if f.startswith("- 問合せ")), "")
    other = [f[2:] for f in facts if f.startswith("- ") and not f.startswith(("- ブランチ", "- 問合せ", "- 設計チームは", "- 注意:"))]
    note = next((f[2:] for f in facts if f.startswith("- 設計チームは")), "")
    ready_word = "未取得" if ready is None else "通過" if ready["ok"] else f"足りない {ready['lacking']} 件"

    lines = [f"案件リード  {branch}・{sha or 'コミットなし'}  {now:%Y-%m-%d %H:%M}",
             " ／ ".join([f"段階: {stage}（要件の確かめ {ready_word}）", *other])]
    lines += [f[2:] for f in facts if f.startswith("- 注意:")]          # 鍵と承認の設定の知らせは 1 行ずつ
    # hooks の check_fresh.py がある案件は、遅れの知らせをそちらに任せる（開いたときに 2 回出さない）
    if not (root / ".claude/hooks/check_fresh.py").is_file() and (unfetched or (behind.isdigit() and int(behind))):
        how = "の最新がまだ手元に無い" if unfetched else f"より {behind} コミット"
        lines.insert(1, f"main が遅れている: origin/{default} {how}。始める前に最新を取り込む")
    if unread:
        decided = sum(1 for r in unread if r.get("kind") == "決めたこと")
        stuck = sum(1 for r in unread if r.get("kind") == "止まったこと")
        lines.append(f"不在の間: 決めたこと {decided} 件・聞きたいこと {len(unread) - decided - stuck} 件"
                     + (f"・止まったこと {stuck} 件" if stuck else "") + "（/lead 戻り）")
    lines.append("あなたにお願いしたいこと:" + ("" if ask else " なし"))
    lines += _column(ask, ["A.", "B.", "C."])
    lines.append("リードが進めること:" + ("" if do else " なし"))
    lines += _column(do, ["1.", "2.", "3."])

    status = ["検査: 未取得" if spec is None else
              f"検査: エラー {spec['errors']}・高 {spec['high']}" + ("（前の内容の値）" if chk["stale"] else "")]
    if counts:
        status.append(counts + (f"・期限切れ {len(expired)} 件" if expired else ""))
    plan = wbs(root, today)
    if plan:
        late = f"（{clip(plan['late'][0], 20)} ほか）" if plan["late"] else ""
        status.append(f"WBS: 今週 {len(plan['week'])}・遅れ {len(plan['late'])}{late}")
    if gh.get("prs") is None or gh.get("issues") is None:
        status.append("PR・CI: 未取得（オフライン）")
    lines.append(" ／ ".join(status))
    if note and len(lines) + 2 <= MAX_LINES:
        lines.append(note)
    return "\n".join([*lines[:MAX_LINES - 1], FOOTER])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["now", "refresh", "inbox", "collect"])
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("--pr", type=int, help="記録の PR の番号")
    a = ap.parse_args(argv)
    root = a.root.resolve()
    if a.cmd == "now":
        print(brief(root))
    elif a.cmd == "refresh":
        got = checks(root, wait=True)
        print("lead_brief: 検査の値を作り直した" if not got["stale"] else "lead_brief: 検査を回せなかった")
        return 1 if got["stale"] else 0
    elif a.cmd == "inbox":
        text = inbox_markdown(root)
        if a.pr is None:
            print(text, end="")
            return 0
        body = root / ".claude/state/lead/pr-body.md"
        body.parent.mkdir(parents=True, exist_ok=True)
        body.write_text(text, encoding="utf-8")
        try:
            GR.pr_edit(root, a.pr, sh, body=text)
        except GR.GhError as e:
            print(f"lead_brief: PR の本文を直せなかった（gh api）: {e}", file=sys.stderr)
            return 1
    else:
        if a.pr is None:
            ap.error("collect には --pr が要る")
        got = sh(["git", "rev-parse", "--verify", "--quiet", "refs/remotes/origin/HEAD"], root)
        ref = "refs/remotes/origin/HEAD" if got and got[0] == 0 else None          # 完全な名前（同じ名前の枝に差し替えられない）
        done = collect(root, a.pr, ref=ref)
        print(f"lead_brief: 答えを {len(done)} 件取り込んだ" + (f"（{', '.join(done)}）" if done else ""))
    return 0


if __name__ == "__main__":
    sys.exit(main())
