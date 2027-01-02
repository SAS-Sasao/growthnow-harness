#!/usr/bin/env python3
"""lead_run — 案件リードを tick ごとにヘッドレス（claude -p）で回し、止める条件をモデルの外で見る。

  uv run python tools/lead_run.py                                   # 上限は権限の表の limits（案件の値を重ねたもの）
  uv run python tools/lead_run.py --run-minutes 60 --cost-usd 5
  uv run python tools/lead_run.py --max-ticks 2                     # tick の回数を限る（試すとき）
  uv run python tools/lead_run.py --dry-run                         # 打つコマンドを見るだけ

人の作業と同じフォルダで回さない。先に作業の木を分ける: git worktree add ../<名前>-lead
止める: .claude/state/lead/stop を作る・記録の PR（枝 lead/records）に lead:stop のラベルを付ける。

tick の終わりは、最後の返事の 1 行で知る:  LEAD_TICK: 進んだ | 待ちだけ | 返事待ち | 失敗 [作業の ID]
（待ちだけ = CI や実装のループを待つ。返事待ち = 人の返事が無いと進むものが無い。行が無ければ失敗に数える）
止める条件: 時間（起動全体・1 tick）・費用（定価の換算）・失敗の回数・人へ上がった作業の数・hooks が止めた回数・
返事待ちの連続・契約の上限の知らせ・人の合図。
終了コード: 0 = 進むものが無くなった・人の合図 / 1 = 上限や失敗で止めた / 2 = 始められない
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import pathlib
import queue
import re
import signal
import subprocess
import sys
import threading
import time

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gh_rest as GR  # noqa: E402
import lead_authority as LA  # noqa: E402
import lead_brief as LB  # noqa: E402
import source_yaml as yaml  # noqa: E402
import usage_report as UR  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parents[1]
STATE = ".claude/state/lead"
STOP = f"{STATE}/stop"
LEAD_MARK = "[lead-guard]"       # hooks/_common.py と同じ
STOP_LABEL = "lead:stop"
LABEL_EVERY = 300                # tick の途中でラベルを見る間隔（秒。gh を呼ぶので毎秒は見ない）
LEAD_RECORDS = ("docs/00-project/lead", "docs/00-project/runs")          # 記録の枝に送るもの
# 作業中の変更に数えないもの（git-start.md と同じ。ほかのチームの実行の記録は数える）
LEAD_DIRTY_OK = ("docs/00-project/lead", "docs/00-project/runs/*-lead.yaml", ".claude/state/lead")
FORBIDDEN = ("--dangerously-skip-permissions", "--allow-dangerously-skip-permissions", "bypassPermissions")
TICK_LINE = re.compile(r"^LEAD_TICK:\s*(進んだ|待ちだけ|返事待ち|失敗)(?:[ \t]+(\S+))?", re.M)
LIMIT_WORDS = re.compile(r"(usage|rate|session|weekly)[ -]limit|hit your limit|limit (will )?reset", re.I)
# 止めた理由の種類 → 実行の記録の result
RESULTS = {"records": "止めた（人を呼ぶ）", "idle": "完了", "ticks": "中断（上限）", "signal": "中断", "time": "中断（上限）", "cost": "中断（上限）", "plan": "中断（上限）",
           "failed": "止めた（人を呼ぶ）", "denied": "止めた（人を呼ぶ）", "stuck": "止めた（人を呼ぶ）", "error": "止めた（人を呼ぶ）"}
QUIET = ("idle", "signal", "ticks")        # 受け箱に「止まったこと」を足さない終わり方


class Meter:
    """1 tick の stream-json から、費用・止められた回数・終わりの行を数える。"""

    def __init__(self) -> None:
        self.rows: list[dict] = []
        self.result: dict | None = None
        self.refused: set[str] = set()       # 止められた呼び出しの ID（hooks の拒否と権限の拒否）
        self.plan_limit = False

    def feed(self, line: str) -> None:
        try:
            j = json.loads(line)
        except json.JSONDecodeError:
            return
        if not isinstance(j, dict):
            return
        message = j.get("message") if isinstance(j.get("message"), dict) else {}
        content = message.get("content")
        if j.get("type") == "assistant":
            self.rows.append(j)
            if message.get("model") == "<synthetic>" and LIMIT_WORDS.search(json.dumps(content, ensure_ascii=False)):
                self.plan_limit = True
        elif j.get("type") == "user" and isinstance(content, list):
            for c in content:
                if (isinstance(c, dict) and c.get("type") == "tool_result" and c.get("is_error")
                        and LEAD_MARK in json.dumps(c.get("content"), ensure_ascii=False)):
                    self.refuse(c.get("tool_use_id"))
        elif j.get("type") == "system" and j.get("subtype") == "permission_denied":
            self.refuse(j.get("tool_use_id"))
        elif j.get("type") == "result":
            self.result = j
            for d in j.get("permission_denials") or []:
                self.refuse((d if isinstance(d, dict) else {}).get("tool_use_id"))
            if j.get("is_error") and LIMIT_WORDS.search(str(j.get("result", ""))):
                self.plan_limit = True

    def refuse(self, call) -> None:
        self.refused.add(str(call) if call else f"?{len(self.refused)}")

    @property
    def denied(self) -> int:
        """hooks の拒否と権限の拒否の和（同じ呼び出しは 1 回）。"""
        return len(self.refused)

    @property
    def text(self) -> str:
        return str((self.result or {}).get("result") or "")

    def cost(self, prices: dict) -> float | None:
        """定価の換算（USD）。終わりの result があればその合計、無ければ途中の応答の和。単価が無く、
        result にも金額が無ければ None（数えられない）。"""
        usage = (self.result or {}).get("modelUsage")
        if usage:
            parts = [UR.usd(UR.tokens({"input_tokens": u.get("inputTokens"), "output_tokens": u.get("outputTokens"),
                                       "cache_read_input_tokens": u.get("cacheReadInputTokens"),
                                       "cache_creation_input_tokens": u.get("cacheCreationInputTokens")}),
                            UR.model_name(model), prices) for model, u in usage.items()]
        else:
            parts = [UR.usd(r["tok"], r["model"], prices) for r in UR.responses(self.rows)]
        if None not in parts:
            return sum(parts)
        total = (self.result or {}).get("total_cost_usd")
        return float(total) if isinstance(total, (int, float)) else None


def run_tick(cmd: list[str], cwd: pathlib.Path, env: dict, timeout: float, stop_reason, log: pathlib.Path,
             poll: float = 1.0) -> tuple[Meter, int | None, str | None]:
    """claude を 1 回回す。stop_reason(meter) が理由を返すか timeout 秒を超えたら止める。(数え, 終了コード, 止めた理由)。"""
    meter = Meter()
    lines: queue.Queue = queue.Queue()
    log.parent.mkdir(parents=True, exist_ok=True)
    with open(log, "w", encoding="utf-8") as out, open(log.with_suffix(".err"), "w", encoding="utf-8") as err:
        proc = subprocess.Popen(cmd, cwd=cwd, env=env, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=err,
                                text=True, start_new_session=True)

        def read() -> None:
            for line in proc.stdout:
                lines.put(line)
            lines.put(None)

        threading.Thread(target=read, daemon=True).start()
        deadline, checked, killed = time.monotonic() + timeout, 0.0, None
        while True:
            try:
                line = lines.get(timeout=poll)
            except queue.Empty:
                line = ""
            if line is None:
                break
            if line:
                out.write(line)
                meter.feed(line)
            now = time.monotonic()
            if now >= deadline:
                killed = "timeout"
            elif now - checked >= poll:
                checked, killed = now, stop_reason(meter)
            if killed:
                break
        if killed:
            for sig in (signal.SIGTERM, signal.SIGKILL):
                try:
                    os.killpg(proc.pid, sig)
                except ProcessLookupError:
                    break
                try:
                    proc.wait(timeout=10)
                    break
                except subprocess.TimeoutExpired:
                    continue
        code = proc.wait()
    return meter, code, killed


def outcome(meter: Meter, code: int | None, killed: str | None) -> tuple[str, str, str]:
    """(進んだ | 待ちだけ | 返事待ち | 失敗, 作業の ID, 失敗の理由)。"""
    found = TICK_LINE.findall(meter.text)
    result, item = found[-1] if found else ("", "")
    if killed == "timeout":
        return "失敗", item, "1 tick の上限の時間を超えた"
    if code != 0 or meter.result is None or meter.result.get("is_error"):
        return "失敗", item, f"claude が失敗した（終了コード {code}・{(meter.result or {}).get('subtype', 'result が無い')}）"
    if not result:
        return "失敗", "", "終わりの行（LEAD_TICK:）が無い"
    return result, item, "tick が失敗と返した" if result == "失敗" else ""


def allowed_tools(root: pathlib.Path, cfg: dict) -> list[str]:
    """settings.json の許可 ＋ 権限の表の headless_allow。フォルダの信頼に頼らない。"""
    path = root / ".claude/settings.json"
    settings = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {}
    permissions = settings.get("permissions") or {}
    if permissions.get("defaultMode") == "bypassPermissions":
        raise ValueError(".claude/settings.json の defaultMode が bypassPermissions。回さない")
    return list(dict.fromkeys([*(permissions.get("allow") or []), *cfg["headless_allow"]]))


def command(root: pathlib.Path, cfg: dict, a: argparse.Namespace, record: str) -> list[str]:
    extra = a.claude_arg or []
    bad = [x for x in extra if any(word in x for word in FORBIDDEN)]
    if bad:
        raise ValueError(f"権限の確かめを飛ばす引数は使わない: {' '.join(bad)}")
    return [*a.claude.split(), "-p", f"/lead tick --run {record}", "--model", a.model, "--output-format", "stream-json",
            "--verbose", "--max-turns", str(int(cfg["limits"]["max_turns"])), *extra,
            "--allowedTools", *allowed_tools(root, cfg)]


def environment(root: pathlib.Path) -> dict:
    env = {k: v for k, v in os.environ.items() if k not in ("GROWTHNOW_LOOP",)}
    # 裏の担当を待たずに終わらせない（公式の headless「Background tasks at exit」: -p は最後の手番から 10 分で裏の作業を止めて捨てる。
    # 上限を無くし、tick の全体の上限は外の timeout が持つ。backlog 362）
    env.update(GROWTHNOW_LEAD="1", CLAUDE_CODE_DISABLE_BACKGROUND_TASKS="1", CLAUDE_CODE_PRINT_BG_WAIT_CEILING_MS="0",
               CLAUDE_PROJECT_DIR=str(root))
    head = LB.sh(["git", "rev-parse", "HEAD"], root)
    env[LA.BASE_ENV] = head[1].strip() if head and head[0] == 0 else ""
    if env.get("GROWTHNOW_LEAD_TOKEN"):   # 案件のリポジトリだけに絞った token（人の gh auth を使わない）
        env["GH_TOKEN"] = env.pop("GROWTHNOW_LEAD_TOKEN")
    return env


def linked_worktree(root: pathlib.Path) -> bool:
    got = LB.sh(["git", "rev-parse", "--git-dir", "--git-common-dir"], root)
    if not got or got[0] != 0:
        return False
    git_dir, common = got[1].split("\n")[:2]
    return (root / git_dir).resolve() != (root / common).resolve()


def stop_label(root: pathlib.Path) -> bool:
    try:   # REST（クラウドのセッションでは GraphQL が使えない。backlog 353）
        prs = GR.pr_list(root, lambda c, cwd, t=15: LB.sh(c, cwd, min(t, 15)), head=LB.RECORDS_BRANCH)
    except GR.GhError:
        return False
    return any(l.get("name") == STOP_LABEL for p in prs for l in p.get("labels") or [])


def stuck_count(root: pathlib.Path) -> int:
    return sum(1 for r in LB.items_of(root / LA.INBOX)
               if r.get("kind") == "止まったこと" and r.get("status") == "未読" and not r.get("run_stop"))


def refresh_brief(root: pathlib.Path, timeout: float) -> None:
    """tick の開いたときの表示が待たずに出るように、検査の値を先に作り直す（残りが少なければしない）。"""
    if timeout > 600:
        LB.checks(root, wait=True)


def freshen(root: pathlib.Path) -> str:
    """tick の前に main の最新を取り込む（作業を始める前の決まり。早送りだけ）。知らせること（無ければ空）。

    作業中の変更があれば何もしない。枝に独自のコミットがあるときの取り込み（merge）は、tick の中の案件リードが行う。"""
    def git(*a: str) -> str | None:
        got = LB.sh(["git", *a], root, 60)
        return got[1].strip() if got and got[0] == 0 else None

    if git("remote", "get-url", "origin") is None:
        return ""
    if not LB.fetch(root, 60):
        return "origin を取得できなかった（手元が最新かは未確認）"
    default = (git("symbolic-ref", "--short", "refs/remotes/origin/HEAD") or "origin/main").removeprefix("origin/")
    # 案件リードの記録は除く（起動の記録は tick の後に書き足すので、いつも変更中になる。早送りは記録を上書きする
    # ときだけ git が断る）
    if git("status", "--porcelain", "--untracked-files=no", "--", ".", *(f":(exclude){p}" for p in LEAD_DIRTY_OK)):
        skipped = "作業中の変更があるので取り込まない。"
    else:
        skipped = ""
        branch = git("branch", "--show-current") or ""
        for target in dict.fromkeys([f"origin/{branch or default}", f"origin/{default}"]):
            if git("merge-base", "--is-ancestor", "HEAD", target) is not None:
                git("merge", "--ff-only", "--quiet", target)
    behind = git("rev-list", "--count", f"HEAD..origin/{default}")
    if behind and behind != "0":
        return f"{skipped}origin/{default} より {behind} コミット遅れている（.claude/rules/git-start.md の手順で取り込む）"
    return ""


def publish_records(root: pathlib.Path) -> str:
    """最後の tick の後に道具が書き足した記録（起動の記録・止まったこと）を、記録の枝へ送る。
    記録の枝にいないときは何もしない（作業の枝に記録を混ぜない）。知らせること（無ければ空）。"""
    def git(*a: str):
        return LB.sh(["git", *a], root, 60)

    got = git("branch", "--show-current")
    if not got or got[1].strip() != LB.RECORDS_BRANCH:
        return f"記録は {LB.RECORDS_BRANCH} に送っていない（作業の木に残っている）"
    paths = [p for p in LEAD_RECORDS if (root / p).exists()]
    git("add", "--", *paths)
    if (git("diff", "--cached", "--quiet", "--", *paths) or (1,))[0] == 0:
        return ""
    done = git("commit", "-q", "-m", "docs: 案件リードの起動の終わりの記録", "--", *paths)
    if done and done[0] == 0:
        done = git("push", "--quiet", "origin", LB.RECORDS_BRANCH)
    return "" if done and done[0] == 0 else f"記録を {LB.RECORDS_BRANCH} に送れなかった（作業の木に残っている）"


def answered_before(root: pathlib.Path) -> dict:
    """tick の始めに済んでいた人の答え（作業の木と記録の枝）。tick の中で増えた分は、後で出どころを確かめる。"""
    return LA.known_answers(root, f"origin/{LB.RECORDS_BRANCH}", LB.RECORDS_BRANCH, None)


def check_records(root: pathlib.Path, base: str, trusted: dict) -> list[str]:
    """tick の後に、モデルの外で記録を確かめる（Stop の hooks を抜けても止まる）。出どころの無い答えは未読に戻す。"""
    try:
        fails = LA.verify(root, base or None, trusted)
        bad = LA.unproven(root, trusted)
        if bad:
            rows = LB._rows_for_write(root, LA.INBOX)
            for r in rows:
                if str(r.get("id")) in bad:
                    r.update(status="未読", answer=None, answered_by=None)
            LB.write_items(root, LA.INBOX, rows)
    except (yaml.YAMLError, ValueError) as e:
        return [f"記録を確かめられない（{type(e).__name__}）"]
    return fails


def update_record(path: pathlib.Path, **changes) -> None:
    """実行の記録を読み直して直す（tick の中で案件リードが stages を足してもよい）。"""
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8")) if path.exists() else {}
    except yaml.YAMLError:
        path.rename(path.with_suffix(".broken"))
        doc = {}
    doc = doc if isinstance(doc, dict) else {}
    doc.update(changes)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False, width=1000), encoding="utf-8")


def loop(root: pathlib.Path, cfg: dict, a: argparse.Namespace, tick=run_tick, sleep=time.sleep, clock=time.monotonic,
         labelled=stop_label, refresh=refresh_brief, fresh=freshen, publish=publish_records, check=check_records) -> dict:
    """tick を止める条件まで繰り返す。{kind, reason, ticks, usd, run_id}。"""
    limits = cfg["limits"]
    prices = UR.load_prices(root / UR.PRICES)
    started_at = dt.datetime.now().astimezone()
    run_id = f"{started_at:%Y%m%d-%H%M}-lead"
    record = root / LB.RUNS / f"{run_id}.yaml"
    update_record(record, run_id=run_id, started=started_at.isoformat(timespec="seconds"), team="lead",
                  answers={"limit_minutes": limits["run_minutes"], "limit_usd": limits["cost_usd"]},
                  stages=[], ticks=[], cost={"usd": 0.0}, stopped_by=None, result="実行中", pr=None)
    start, usd, denied, failed, waiting = clock(), 0.0, 0, 0, 0
    ticks: list[dict] = []
    last_failed = ""
    looked = start               # ラベルを最後に見た時刻

    def left() -> float:
        return limits["run_minutes"] * 60 - (clock() - start)

    def signalled() -> bool:
        return (root / STOP).exists()

    def before() -> tuple[str, str] | None:
        if (most := getattr(a, "max_ticks", None)) and len(ticks) >= most:
            return "ticks", f"指定した tick の回数（{most}）"
        if signalled():
            return "signal", f"人の合図（{STOP}）"
        if labelled(root):
            return "signal", f"人の合図（記録の PR の {STOP_LABEL} のラベル）"
        if left() <= 0:
            return "time", f"起動の上限の {limits['run_minutes']:g} 分"
        if usd >= limits["cost_usd"]:
            return "cost", f"費用の上限（定価の換算で {usd:.2f} / {limits['cost_usd']:g} USD）"
        if stuck_count(root) >= limits["stuck_items"]:
            return "stuck", f"受け箱の「止まったこと」が {limits['stuck_items']:g} 件たまった"
        return None

    def while_running(meter: Meter) -> str | None:
        nonlocal looked
        if signalled():
            return "signal"
        if clock() - looked >= LABEL_EVERY:
            looked = clock()
            if labelled(root):
                return "signal"
        if meter.plan_limit:
            return "plan"
        if denied + meter.denied >= limits["denied_calls"]:
            return "denied"
        now = meter.cost(prices)
        return "cost" if now is not None and usd + now >= limits["cost_usd"] else None

    end = None
    while end is None:
        end = before()
        if end:
            break
        number = len(ticks) + 1
        try:
            behind = fresh(root)
            if behind:
                print(f"tick {number} の前: {behind}", flush=True)
            refresh(root, left())
            env, trusted = environment(root), answered_before(root)
            env[LA.ANSWERS_ENV] = json.dumps(trusted, ensure_ascii=False)
            meter, code, killed = tick(command(root, cfg, a, record.relative_to(root).as_posix()), root,
                                       env, min(limits["tick_minutes"] * 60, left()), while_running,
                                       root / STATE / "stream" / f"{run_id}-{number:02d}.jsonl")
        except (OSError, ValueError) as e:
            end = ("error", f"tick を起動できない（{type(e).__name__}: {e}）")
            break
        result, item, why = outcome(meter, code, killed)
        spent = meter.cost(prices)
        usd += spent or 0.0
        denied += meter.denied
        ticks.append({"n": number, "result": result, "item": item or None, "usd": None if spent is None else round(spent, 4),
                      "denied": meter.denied, "note": why or None, "main": behind or None})
        print(f"tick {number}: {result}" + (f"（{item}）" if item else "") + (f" {why}" if why else "")
              + f" 費用の累計 {usd:.2f} USD", flush=True)
        update_record(record, ticks=ticks, cost={"usd": round(usd, 4)})
        state = {"run_id": run_id, "ticks": number, "usd": round(usd, 4), "denied": denied, "last": ticks[-1]}
        (root / STATE).mkdir(parents=True, exist_ok=True)
        (root / STATE / "state.yaml").write_text(yaml.safe_dump(state, allow_unicode=True, sort_keys=False), encoding="utf-8")

        failed = failed + 1 if result == "失敗" and killed not in ("signal", "plan", "cost", "denied") else 0
        waiting = waiting + 1 if result == "返事待ち" else 0
        if result == "失敗" and item and item == last_failed and killed != "denied":
            LB.add_inbox(root, "止まったこと", f"作業 {item} の tick が 2 回続けて失敗した。次の作業へ移る", refs=[run_id], blocks=[item])
        last_failed = item if result == "失敗" else ""
        if unmet := check(root, env.get(LA.BASE_ENV, ""), trusted):
            end = ("records", f"記録が権限の表に合わない（{unmet[0]}）")
        elif meter.plan_limit:
            end = ("plan", "定額の契約の上限の知らせが出た")
        elif killed == "signal":
            end = ("signal", "人の合図（tick の途中で止めた）")
        elif killed == "cost" or (spent is None):
            end = ("cost", "費用の上限" if killed == "cost" else "費用を数えられない（単価の無いモデル）")
        elif failed >= limits["failed_ticks"]:
            end = ("failed", f"tick が続けて {failed} 回失敗した（最後: {why}）")
        elif denied >= limits["denied_calls"]:
            end = ("denied", f"hooks や権限に止められた呼び出しが {denied} 回")
        elif waiting >= limits["idle_ticks"]:
            end = ("idle", f"{waiting} tick 続けて人の返事待ちだけ")
        elif result in ("待ちだけ", "返事待ち"):
            until = clock() + min(limits["idle_wait_minutes"] * 60, max(left(), 0))
            while clock() < until and not signalled():
                sleep(min(10.0, until - clock()))

    kind, reason = end
    update_record(record, stopped_by=reason, result=RESULTS[kind], cost={"usd": round(usd, 4)},
                  ended=dt.datetime.now().astimezone().isoformat(timespec="seconds"))
    if kind not in QUIET:
        LB.add_inbox(root, "止まったこと", f"案件リードを止めた: {reason}", refs=[run_id], run_stop=True)
    if ticks and (note := publish(root)):
        print(f"lead_run: {note}", flush=True)
    return {"kind": kind, "reason": reason, "ticks": ticks, "usd": usd, "run_id": run_id}


def parser() -> argparse.ArgumentParser:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    for name in ("run-minutes", "tick-minutes", "cost-usd", "failed-ticks", "idle-ticks", "idle-wait-minutes", "max-turns"):
        ap.add_argument(f"--{name}", type=float, help="権限の表の limits を上書きする")
    ap.add_argument("--max-ticks", type=int, help="tick の回数の上限（指定が無ければ回数では止めない）")
    ap.add_argument("--model", default="opus")
    ap.add_argument("--claude", default="claude", help="claude のコマンド")
    ap.add_argument("--claude-arg", action="append", help="claude へそのまま渡す引数（権限の確かめを飛ばすものは渡せない）")
    ap.add_argument("--same-tree", action="store_true", help="分けていない作業の木でも回す（人が同じフォルダで作業しないときだけ）")
    ap.add_argument("--dry-run", action="store_true")
    return ap


def main(argv: list[str] | None = None) -> int:
    a = parser().parse_args(argv)
    root = a.root.resolve()
    cfg = LA.load(root)
    if cfg["errors"]:
        print("lead_run: 案件の値が決まりに反しているので始めない:\n" + "\n".join(cfg["errors"]), file=sys.stderr)
        return 2
    for key in list(cfg["limits"]):
        if (value := getattr(a, key, None)) is not None:
            cfg["limits"][key] = value
    try:
        cmd = command(root, cfg, a, f"{LB.RUNS}/YYYYMMDD-HHMM-lead.yaml")
    except ValueError as e:
        print(f"lead_run: {e}", file=sys.stderr)
        return 2
    if a.dry_run:
        print(json.dumps(cmd, ensure_ascii=False))
        return 0
    if not a.same_tree and not linked_worktree(root):
        print("lead_run: 人の作業と同じフォルダで回さない。git worktree add ../<名前>-lead で分けてから回す"
              "（分けずに回すなら --same-tree）", file=sys.stderr)
        return 2
    if (root / STOP).exists():
        print(f"lead_run: 止める合図が残っている。回すなら {STOP} を消す", file=sys.stderr)
        return 2
    done = loop(root, cfg, a)
    print(f"lead_run: 止めた（{done['reason']}）。tick {len(done['ticks'])} 回・定価の換算 {done['usd']:.2f} USD\n")
    print(LB.inbox_markdown(root), end="")
    return 0 if done["kind"] in QUIET else 1


if __name__ == "__main__":
    sys.exit(main())
