"""usage_report — AI のチームが使ったトークンと費用を、数だけの記録にして頁にする。

  uv run python tools/usage_report.py collect                       # この案件の対話の記録（~/.claude/projects/）を取り込む
  uv run python tools/usage_report.py collect --stream run.jsonl    # ヘッドレス実行の stream-json を取り込む（対話の記録は読まない）
  uv run python tools/usage_report.py build                         # 記録から頁（1 つの HTML）を作る

collect は `docs/00-project/usage/{開始の日時}-{セッションのハッシュ}.jsonl` に、呼び出し 1 回 = 1 行で足す。
残すのは数と、汎用版の定義にある名前（担当・チーム・段）・モデル名・時刻だけ。会話の中身・指示の文・
ファイルのパス・ファイル名・個人の情報は残さない。

- リード（メインの会話）は「呼び出し」が無いので、1 時間 × 作業の分け方 × モデル ごとに 1 行にする
- 対話の記録を取り込むときは、そのセッションの行を丸ごと作り直す（同じ呼び出しは 2 度足さない）
- 対話の記録からは、会話の読み直し・始まりの前置きの量・知らせで起きた回数・保持時間（5 分と 1 時間）の比べの数も足す
  （行に v = 2 が付く）。どれも量と回数だけで、時刻の間隔・記録の種類の印から数える。文は読まない
- stream-json は応答ごとの出力トークンが途中の値しか無い。最後の result の合計との差を、書いた量（文字数）の
  割合で割り当て、行に est を付ける。同じセッションの対話の記録があれば、対話の記録を使う
"""
from __future__ import annotations

import argparse
import datetime
import glob
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))   # 手順書の生成（汎用版の bin/build_docs.py）がファイル 1 本で読み込む
import source_yaml as yaml  # noqa: E402

RECORDS = "docs/00-project/usage"
PRICES = "templates/usage/pricing.yaml"
PAGE = "templates/usage/page.html"
SUMMARIES = "templates/usage/agents.yaml"
KEYS = ("in", "out", "read", "w5", "w1")
BIG_CONTEXT = 200_000
REREAD_MIN = 10_000                  # これより小さい会話の読み直しは数えない（始めの共通の部分の出入りで揺れる）
TTL_SHORT, TTL_LONG = 300, 3600      # キャッシュの保持時間（秒）
NOTICE_KINDS = {"task-notification": "task", "coordinator": "lead", "peer": "peer"}   # 記録の origin.kind → 知らせの種類
BUILTIN_AGENTS = {"general-purpose", "Explore", "Plan", "claude"}
OTHER_AGENT = "その他の担当"
NOT_TEAM_SKILLS = {"pj", "status", "usage-report"}  # 入口・表示・集計の Skill は回の区切りにしない
FIX_LABEL = re.compile(r"直し|直す|食い違い|突き合わせ|番号を付ける|^(fix|follow)", re.I)
STAGE_LABEL = re.compile(r"^(段\s*\d|stage)", re.I)
RESCORE_LABEL = re.compile(r"再レビュー|再採点|採り直し|re-?score|\b[2-9](nd|rd|th)\b", re.I)
# 指示の札が英語や別の言い方のときに、同じ観点とみなすための寄せ先（採点の回を数えるためだけに使う）
VIEWPOINT_ALIASES = {
    r"顧客の言葉": "発注元の言葉との対応", r"figures": "図と詳細", r"implementability|実装できる": "実装できるか",
    r"testability|\btests\b": "テストのしやすさ", r"security": "セキュリティ", r"tech stack|技術スタック": "技術スタックの確定",
    r"data viewpoint|データの観点": "データ",
}


# ---------------------------------------------------------------- 定義（担当・チーム・段・観点）
def _front(text: str) -> str:
    return text.split("\n---", 1)[0] if text.startswith("---") else ""


def load_definitions(root: Path) -> dict:
    """.claude/agents と .claude/skills から、担当の名前・チーム（起動する Skill）・段の表を読む。"""
    agents = sorted(p.stem for p in (root / ".claude/agents").glob("*.md"))
    teams, stages, viewpoints = {}, {}, []
    for p in sorted((root / ".claude/skills").glob("*/SKILL.md")):
        name, text = p.parent.name, p.read_text(encoding="utf-8")
        h1 = re.search(r"^# (.+)$", text, re.M)
        title = re.sub(r"（[^）]*）\s*$", "", h1.group(1)).strip() if h1 else name
        if re.search(r"^disable-model-invocation:\s*true", _front(text), re.M) and name not in NOT_TEAM_SKILLS:
            teams[name] = title
            table = _stage_table(text, agents)
            if table:
                stages[name] = table
    for p in (root / ".claude/skills").glob("*/references/viewpoints.md"):
        for line in p.read_text(encoding="utf-8").splitlines():
            cell = line.split("|")[1].strip() if line.startswith("|") else ""
            if cell and cell != "観点" and not set(cell) <= set("-: "):
                viewpoints.append(cell)
    return {"agents": agents, "teams": teams, "stages": stages, "viewpoints": viewpoints}


def _stage_table(text: str, agents: list[str]) -> dict[str, list[tuple[int, str]]]:
    """「段（順・#）」と「担当」の列を持つ最初の表から、担当 → [(段の番号, 段の名前)] を作る。"""
    lines = text.splitlines()
    for i, line in enumerate(lines[:-1]):
        head = [c.strip() for c in line.strip().strip("|").split("|")]
        col = next((n for n, c in enumerate(head) if "担当" in c), None)
        if not line.startswith("|") or col is None or head[0] not in ("段", "順", "#") or not lines[i + 1].startswith("|"):
            continue
        out: dict[str, list[tuple[int, str]]] = {}
        for row in lines[i + 2:]:
            if not row.startswith("|"):
                break
            cells = [c.strip() for c in row.strip().strip("|").split("|")]
            m = re.match(r"(\d+)\s*(.*)$", cells[0])
            if not m or len(cells) <= col:
                continue
            num = int(m.group(1))
            title = m.group(2) or (cells[head.index("段")] if "段" in head[1:] else "")
            title = re.sub(r"（.*?）", "", title).strip()
            label = f"段{num} {title}".strip()
            who = re.sub(r"（直すのは[^）]*）", "", cells[col])
            for agent in agents:
                if re.search(rf"(?<![\w-]){re.escape(agent)}(?![\w-])", who):
                    out.setdefault(agent, []).append((num, label))
        return out
    return {}


def description_mark(root: Path, agent: str) -> str | None:
    """担当の定義の description の指紋。定義が無い・読めないときは None。"""
    try:
        text = (root / f".claude/agents/{agent}.md").read_text(encoding="utf-8")
    except OSError:
        return None
    m = re.search(r"^description:\s*(.+)$", _front(text), re.M)
    return hashlib.sha256(m.group(1).strip().encode()).hexdigest()[:12] if m else None


def agent_summaries(root: Path) -> dict[str, str]:
    """担当 → 主な作業の概要。定義の description と指紋が合うものだけを出す（定義が変わった担当は概要なし）。"""
    try:
        data = yaml.safe_load((root / SUMMARIES).read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}
    out = {a: v["summary"] for a, v in (data.get("agents") or {}).items()
           if isinstance(v, dict) and v.get("summary") and v.get("from") == description_mark(root, a)}
    if data.get("lead"):
        out["lead"] = data["lead"]
    return out


def is_scorer(agent: str) -> bool:
    return agent.endswith("reviewer") or agent.startswith("review-")


def is_review(agent: str) -> bool:
    return is_scorer(agent) or agent.endswith("challenger")


def viewpoint_of(label: str, names: list[str]) -> str:
    for name in sorted(names, key=len, reverse=True):
        if name in label:
            return name
    for pattern, name in VIEWPOINT_ALIASES.items():
        if re.search(pattern, label, re.I):
            return name
    m = re.search(r"(viewpoint|観点)\s*(\d)", label, re.I)
    return f"観点{m.group(2)}" if m else "その他"


# ---------------------------------------------------------------- 記録を読む
def iter_jsonl(path: Path):
    """1 行ずつ読む。会話の記録は数 GB になるので、行をためずに、要る数と印だけを残して捨てる。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        for line in f:
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue  # 書きかけの最後の行
            if isinstance(row, dict):
                yield row


def read_jsonl(path: Path) -> list[dict]:
    """全部を読み込む。この道具が書いた数の記録（小さい）にだけ使う。"""
    return list(iter_jsonl(path))


def stamp(s: str | None) -> float:
    return datetime.datetime.fromisoformat(s.replace("Z", "+00:00")).timestamp() if s else 0.0


def model_name(model: str) -> str:
    """版の日付や [1m] の印を落とす。形の違う名前は残さない。"""
    m = re.sub(r"(\[[^\]]*\]|-\d{8})$", "", model or "")
    return m if re.fullmatch(r"claude-[a-z0-9-]{1,40}", m) else "unknown"


def tokens(u: dict) -> dict:
    cc = u.get("cache_creation") or {}
    w1 = cc.get("ephemeral_1h_input_tokens") or 0
    w5 = cc.get("ephemeral_5m_input_tokens") or 0
    total = u.get("cache_creation_input_tokens") or 0
    if w1 + w5 != total:
        w5 = max(total - w1, 0)
    return {"in": u.get("input_tokens") or 0, "out": u.get("output_tokens") or 0,
            "read": u.get("cache_read_input_tokens") or 0, "w5": w5, "w1": w1}


def _add_response(out: dict, j: dict, chars: bool = True) -> str | None:
    """応答の記録 1 行を、message id の 1 件にまとめる（出力は最後の値 = 最大）。数えた応答の id を返す。
    chars は、ブロックごとの文字の数（stream-json の出力の割り当てにだけ使う）。"""
    m = j.get("message") or {}
    if m.get("model") == "<synthetic>" or "usage" not in m or not m.get("id"):
        return None
    t = tokens(m["usage"])
    when = stamp(j.get("timestamp"))
    r = out.get(m["id"])
    if r is None:
        r = out[m["id"]] = {"id": m["id"], "ts": when, "end": when, "model": sys.intern(model_name(m.get("model", ""))),
                            "tok": t, "tools": {}, "chars": {}, "compact": False}
    if t["out"] >= r["tok"]["out"]:
        r["tok"] = t
    r["stop"] = m.get("stop_reason") or r.get("stop")
    r["end"] = max(r["end"], when)
    for n, c in enumerate(m.get("content") or []):
        if not isinstance(c, dict):
            continue
        if chars:
            body = c.get("text") or c.get("thinking") or (json.dumps(c.get("input"), ensure_ascii=False) if c.get("input") else "")
            r["chars"][c.get("id") or f"{c.get('type')}{n}{len(body)}"] = len(body)
        if c.get("type") == "tool_use":
            cmd = (c.get("input") or {}).get("command", "") if c.get("name") == "Bash" else ""
            r["tools"][c.get("id")] = (sys.intern(str(c.get("name", ""))), _bash_kind(cmd))
    return m["id"]


def _sorted(out: dict) -> list[dict]:
    return sorted(out.values(), key=lambda r: r["ts"])


def responses(rows) -> list[dict]:
    """応答を message id で 1 件にまとめる。"""
    out: dict[str, dict] = {}
    for j in rows:
        if j.get("type") == "assistant":
            _add_response(out, j)
    return _sorted(out)


def _bash_kind(cmd: str) -> str | None:
    for kind, pattern in (("wait", r"\bsleep\b"), ("check", r"spec_check|design_trace|common_check|tools/(gen_|render|build|doc)"),
                          ("write", r"python3?\b.*<<|>\s*\S+\.(ya?ml|md|feature)|sed -i")):
        if cmd and re.search(pattern, cmd):
            return kind
    return None


def activity(r: dict) -> str:
    """リードの応答を、呼んだ道具で分ける。"""
    if r["compact"]:
        return "compact"
    names = [n for n, _ in r["tools"].values()]
    kinds = [k for _, k in r["tools"].values()]
    if {"Agent", "Task", "SendMessage"} & set(names):
        return "delegate"
    if {"Write", "Edit"} & set(names) or "write" in kinds:
        return "write"
    if "wait" in kinds:
        return "wait"
    if "check" in kinds:
        return "check"
    return "read" if names else "reply"


def _add_mark(marks: list, j: dict, teams: dict) -> None:
    """チームを起動した所（/design-team と打った・Skill で呼んだ）。名前と時刻だけを取る。"""
    m = j.get("message")
    if not isinstance(m, dict) or j.get("parent_tool_use_id") or j.get("isSidechain"):
        return
    content = m.get("content")
    if j.get("type") == "user" and isinstance(content, str):
        names = re.findall(r"<command-name>/([\w-]+)</command-name>", content)
    elif j.get("type") == "assistant" and isinstance(content, list):
        names = [(c.get("input") or {}).get("skill") for c in content
                 if isinstance(c, dict) and c.get("type") == "tool_use" and c.get("name") == "Skill"]
    else:
        return
    when = stamp(j.get("timestamp"))
    for n in names:
        if n in teams and (not marks or marks[-1][1] != n):
            marks.append((when, n))


# ---------------------------------------------------------------- 読み直し・始まり・知らせ・保持時間（数と記録の印だけを見る）
def _notice_kind(j: dict) -> str | None:
    """知らせの記録の種類。道具の結果と、人の入力は知らせでない。"""
    content = (j.get("message") or {}).get("content")
    if isinstance(content, list) and any(isinstance(c, dict) and c.get("type") == "tool_result" for c in content):
        return None
    origin = j.get("origin")
    kind = NOTICE_KINDS.get(origin.get("kind")) if isinstance(origin, dict) else None
    if kind:
        return kind
    return "peer" if isinstance(content, str) and content.startswith("<teammate-message") else None


class _Talk:
    """1 つの会話の記録を 1 行ずつ受け取り、応答の数と印だけを残す。

    知らせで起きた所: 回を終えて待っていた会話が知らせで次の回を始めたら、その回の最初の応答に種類を付ける。
    直前の応答が道具を呼んで止まっている間に届いた知らせは、回の途中なので数えない。"""

    def __init__(self):
        self.by_id: dict[str, dict] = {}
        self.cuts: list[float] = []          # 圧縮の境目の時刻
        self._stop, self._pending = None, None

    def add(self, j: dict) -> None:
        kind, t = None, j.get("type")
        if t == "assistant":
            new = (j.get("message") or {}).get("id") not in self.by_id
            mid = _add_response(self.by_id, j, chars=False)
            if mid is None:
                return
            if new and self._pending:
                self.by_id[mid]["wake"] = {self._pending: 1}
                self._pending = None
            self._stop = (j.get("message") or {}).get("stop_reason") or self._stop
        elif t == "user":
            kind = _notice_kind(j)
        elif t == "system":
            if j.get("subtype") == "compact_boundary":
                self.cuts.append(stamp(j.get("timestamp")))
            elif j.get("subtype") == "scheduled_task_fire":
                kind = "timer"
        if kind and self.by_id and self._stop != "tool_use" and not self._pending:
            self._pending = kind


def _mark_idle(msgs: list[dict], boundaries: list[float]) -> None:
    """1 つの会話の応答の並びに、始まりの前置きの量・読み直し・保持時間の比べの数を付ける。

    読み直し = 前の応答まで持っていた文脈の半分以上がキャッシュから読めず、文脈は半分より小さくなっていない応答。
    圧縮をはさんだ所は、作り直しが圧縮の分なので数えない。
    g は、間が 5 分超〜1 時間で「5 分の保持なら書き直し、1 時間の保持なら読み」になる量（gw はそのうち実際に書き直した量）。"""
    real = [r for r in msgs if not r["compact"]]
    if not real:
        return
    real[0]["start"] = context_of(real[0])
    cuts = boundaries + [r["ts"] for r in msgs if r["compact"]]
    long_kept = sum(r["tok"]["w1"] for r in real) > sum(r["tok"]["w5"] for r in real)   # この会話が 1 時間の保持で書いたか
    for prev, r in zip(real, real[1:]):
        if any(prev["end"] < c <= r["ts"] for c in cuts):
            continue
        gap, had, tok = r["ts"] - prev["end"], context_of(prev), r["tok"]
        missed = had - tok["read"]
        again = 0
        if had >= REREAD_MIN and missed * 2 >= had and context_of(r) * 2 >= had:
            again = min(missed, tok["in"] + tok["w5"] + tok["w1"])
            r["re"] = {"5m" if gap <= TTL_SHORT else "1h" if gap <= TTL_LONG else "over": again}
        if TTL_SHORT < gap <= TTL_LONG:
            if again and not long_kept:
                r["g"], r["gw"] = again, again
            elif not again and long_kept:
                r["g"], r["gw"] = min(tok["read"], had), 0


def read_transcript(path: Path, defs: dict) -> dict:
    """対話の記録 1 セッション分（本体 + subagents/）。"""
    root = path.with_suffix("")
    subagents = sorted(glob.glob(str(root / "subagents" / "agent-*.jsonl")))
    meta = {}
    for p in subagents:
        mp = Path(p[:-len(".jsonl")] + ".meta.json")
        meta[os.path.basename(p)[len("agent-"):-len(".jsonl")]] = json.loads(mp.read_text(encoding="utf-8")) if mp.exists() else {}
    by_name = {m.get("name"): aid for aid, m in meta.items() if m.get("name")}
    wanted = {m.get("toolUseId") for m in meta.values()} - {None}

    sid, talks, marks = None, {"main": _Talk()}, []
    sends: dict[str, list[tuple[float, str]]] = {}
    spawned_at, seen = {}, set()
    for j in iter_jsonl(path):
        sid = sid or j.get("sessionId")
        talks["main"].add(j)
        _add_mark(marks, j, defs["teams"])
        if j.get("type") != "assistant":
            continue
        for c in (j.get("message") or {}).get("content") or []:
            if not isinstance(c, dict) or c.get("type") != "tool_use":
                continue
            if c.get("id") in wanted:
                spawned_at.setdefault(c.get("id"), stamp(j.get("timestamp")))
            if c.get("name") == "SendMessage" and c.get("id") not in seen:
                seen.add(c.get("id"))
                to = (c.get("input") or {}).get("to")
                aid = to if to in meta else by_name.get(to)
                if aid:
                    sends.setdefault(aid, []).append((stamp(j.get("timestamp")), (c.get("input") or {}).get("summary") or ""))
    sid = sid or root.name
    for p, aid in zip(subagents, meta):
        talks[aid] = _Talk()
        for j in iter_jsonl(Path(p)):
            talks[aid].add(j)
    files = {aid: _sorted(t.by_id) for aid, t in talks.items()}
    _add_compactions(root, files, [(c, aid) for aid, t in talks.items() for c in t.cuts])
    for aid, t in talks.items():
        _mark_idle(sorted(files[aid], key=lambda r: r["ts"]), t.cuts)

    invs = []
    for aid, msgs in files.items():
        if aid == "main" or not msgs:
            continue
        msgs.sort(key=lambda r: r["ts"])
        cuts = sorted(sends.get(aid, []))
        parts: dict[int, list] = {}
        for r in msgs:
            parts.setdefault(sum(1 for c, _ in cuts if r["ts"] > c), []).append(r)
        for call, i in enumerate(sorted(parts), 1):
            text = meta[aid].get("description", "") if i == 0 else cuts[i - 1][1]
            invs.append({"aid": aid, "agent": meta[aid].get("agentType"), "call": call, "text": text, "msgs": parts[i],
                         "spawned": spawned_at.get(meta[aid].get("toolUseId")) if i == 0 else None,
                         "finished": bool(meta[aid].get("finished", True))})
    if not any(files.values()):
        raise ValueError("usage を持つ応答が無い")
    return {"sid": sid, "src": "t", "main": files["main"], "invs": invs, "marks": marks}


def _add_compactions(root: Path, files: dict, marks: list[tuple[float, str]]) -> None:
    """自動圧縮の呼び出し（本体の記録に usage が出ない）を、同じ時刻の境目を持つ担当に足す。"""
    main_model = files["main"][0]["model"] if files["main"] else "unknown"
    for p in sorted(glob.glob(str(root / "subagents" / "model-calls" / "*"))):
        for j in iter_jsonl(Path(p)):
            a = j.get("attachment") or {}
            came = a.get("came") or {}
            if a.get("type") != "model_call" or not came.get("usage"):
                continue
            when = stamp(j.get("timestamp"))
            near = min(marks, key=lambda m: abs(m[0] - when)) if marks else None
            owner = near[1] if near and abs(near[0] - when) < 5 else "main"
            model = model_name((a.get("sent") or {}).get("model") or main_model)
            files[owner].append({"id": f"compact-{when}", "ts": when, "end": when, "model": model, "tok": tokens(came["usage"]),
                                 "tools": {}, "chars": {}, "compact": True})


def is_stream(path: Path) -> bool:
    """行の直下の鍵で見分ける（対話の記録は sessionId、stream-json は session_id）。"""
    with open(path, encoding="utf-8", errors="replace") as f:
        for n, line in enumerate(f):
            try:
                row = json.loads(line)
            except json.JSONDecodeError:
                continue
            if isinstance(row, dict) and "sessionId" in row:
                return False
            if isinstance(row, dict) and "session_id" in row:
                return True
            if n > 50:
                break
    return False


def read_stream(path: Path, defs: dict) -> dict:
    """ヘッドレス実行の stream-json。"""
    sid, result, marks = None, None, []
    current: dict[str, int] = {}  # 担当の ID → いまの呼び出しの番号
    buckets: dict[tuple, dict] = {}   # (担当の ID, 呼び出し) → message id ごとの応答
    info: dict[tuple, dict] = {}
    labels: dict[str, str] = {}
    started: dict[str, float] = {}
    summaries: dict[str, str] = {}
    last_ts = 0.0
    for j in iter_jsonl(path):
        sid = sid or j.get("session_id")
        _add_mark(marks, j, defs["teams"])
        last_ts = stamp(j.get("timestamp")) or last_ts
        if j.get("type") == "result" and j.get("modelUsage"):
            result = {"modelUsage": j["modelUsage"]}
        if j.get("type") == "system" and j.get("subtype") == "task_started" and j.get("task_id"):
            current[j["task_id"]] = current.get(j["task_id"], 0) + 1
            started[f"{j['task_id']}/{current[j['task_id']]}"] = last_ts
            labels[f"{j['task_id']}/{current[j['task_id']]}"] = summaries.get(j.get("tool_use_id")) or j.get("description") or ""
        if j.get("type") != "assistant":
            continue
        for c in (j.get("message") or {}).get("content") or []:
            if isinstance(c, dict) and c.get("name") == "SendMessage":
                summaries[c.get("id")] = (c.get("input") or {}).get("summary") or ""
        parent = j.get("parent_tool_use_id")
        aid = (j.get("agent_id") or parent) if parent else None
        key = ("main", 1) if aid is None else (aid, max(current.get(aid, 1), 1))
        _add_response(buckets.setdefault(key, {}), j)
        info.setdefault(key, {"agent": j.get("subagent_type"), "text": j.get("task_description") or ""})
    if not sid:
        raise ValueError("stream-json ではない（session_id が無い）")
    main = _sorted(buckets.pop(("main", 1), {}))
    invs = []
    for (aid, call), rs in buckets.items():
        msgs = _sorted(rs)
        if msgs:
            invs.append({"aid": aid, "agent": info[(aid, call)]["agent"], "call": call, "msgs": msgs,
                         "text": labels.get(f"{aid}/{call}") or info[(aid, call)]["text"],
                         "spawned": started.get(f"{aid}/{call}"), "finished": True})
    if not main and not invs:
        raise ValueError("usage を持つ応答が無い")
    parsed = {"sid": sid, "src": "s", "main": main, "invs": invs, "marks": marks, "estimated": False}
    if result:
        _spread_residual(parsed, result["modelUsage"])
    return parsed


def _share(total: int, weights: list[float]) -> list[int]:
    """total を weights の割合で整数に分ける（和は total に一致する）。"""
    whole = sum(weights)
    if whole <= 0:
        weights, whole = [1.0] * len(weights), float(len(weights))
    out, done, acc = [], 0, 0.0
    for w in weights:
        acc += w
        upto = round(total * acc / whole)
        out.append(upto - done)
        done = upto
    return out


def _spread_residual(parsed: dict, model_usage: dict) -> None:
    """result の合計と、応答ごとの値の和の差を応答に割り当てる。"""
    every = parsed["main"] + [r for i in parsed["invs"] for r in i["msgs"]]
    for raw, u in model_usage.items():
        model = model_name(raw)
        total = tokens({"input_tokens": u.get("inputTokens"), "output_tokens": u.get("outputTokens"),
                        "cache_read_input_tokens": u.get("cacheReadInputTokens"),
                        "cache_creation_input_tokens": u.get("cacheCreationInputTokens"),
                        "cache_creation": {"ephemeral_5m_input_tokens": u.get("cacheCreationEphemeral5mInputTokens"),
                                           "ephemeral_1h_input_tokens": u.get("cacheCreationEphemeral1hInputTokens")}})
        mine = [r for r in every if r["model"] == model]
        if not mine:
            mine = [{"id": f"residual-{model}", "ts": every[-1]["ts"], "end": every[-1]["ts"], "model": model,
                     "tok": dict.fromkeys(KEYS, 0), "tools": {}, "chars": {}, "compact": False, "extra": True}]
            parsed["main"].append(mine[0])
        for k in KEYS:
            rest = total[k] - sum(r["tok"][k] for r in mine)
            if rest <= 0:
                continue
            weights = [float(sum(r["chars"].values()) if k == "out" else r["tok"][k]) for r in mine]
            for r, v in zip(mine, _share(rest, weights)):
                r["tok"] = dict(r["tok"], **{k: r["tok"][k] + v})
            parsed["estimated"] = True


# ---------------------------------------------------------------- 行にする
def session_hash(sid: str) -> str:
    return hashlib.sha256(sid.encode()).hexdigest()[:12]


def _iso(t: float) -> str:
    return datetime.datetime.fromtimestamp(t, datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def _guess_team(invs: list[dict], defs: dict) -> str | None:
    types = {i["agent"] for i in invs}
    score = {t: len(types & set(table)) for t, table in defs["stages"].items()}
    own = {t: len(types & set(table) - {a for o, other in defs["stages"].items() if o != t for a in other})
           for t, table in defs["stages"].items()}
    best = max(score, key=lambda t: (own[t], score[t]), default=None)
    return best if best and score[best] >= 2 else None


def make_rows(parsed: dict, defs: dict, limits: dict) -> list[dict]:
    sh = session_hash(parsed["sid"])
    marks = parsed["marks"]
    invs = sorted(parsed["invs"], key=lambda i: i["msgs"][0]["ts"])
    guessed = None if marks else _guess_team(invs, defs)

    def segment(t: float) -> int:
        return max(sum(1 for m, _ in marks if m <= t + 30), 1)

    def team_of(seg: int) -> str:
        return (marks[seg - 1][1] if marks else guessed) or "other"

    for i in invs:
        i["seg"] = segment(i["msgs"][0]["ts"])
        if i["agent"] not in defs["agents"] and i["agent"] not in BUILTIN_AGENTS:
            i["agent"] = OTHER_AGENT
    rounds = {seg: _score_rounds([i for i in invs if i["seg"] == seg], defs) for seg in {i["seg"] for i in invs}}

    def round_of(seg: int, t: float) -> int:
        return sum(1 for start in rounds.get(seg, []) if start <= t + 30)

    out: dict[str, dict] = {}

    def put(key: tuple, base: dict, r: dict, first: bool = False) -> dict:
        model = out_model(r, limits)
        k = hashlib.sha256("/".join([sh, *map(str, key), model]).encode()).hexdigest()[:16]
        row = out.get(k)
        if row is None:
            row = out[k] = dict({"k": k, "s": sh, "src": parsed["src"]}, **base, model=model,
                                **dict.fromkeys(KEYS, 0), n=0, compact=0, sec=0, n200=0)
            if parsed.get("estimated"):
                row["est"] = 1
            if parsed["src"] == "t":
                row["v"] = 2                     # 読み直し・始まり・知らせを数えた行
        for name in KEYS:
            row[name] += r["tok"][name]
        if r["compact"] or r.get("extra"):
            row["compact"] += int(r["compact"])
            return row
        row["n"] += 1
        _add_watch(row, r)
        if context_of(r) > BIG_CONTEXT:
            row["n200"] += 1
            big = row.setdefault("t200", dict.fromkeys(KEYS, 0))
            for name in KEYS:
                big[name] += r["tok"][name]
        if first and base["call"] > 1:
            row["w0"] = {"w5": r["tok"]["w5"], "w1": r["tok"]["w1"]}
        return row

    def _add_watch(row: dict, r: dict) -> None:
        if "start" in r:
            row["starts"] = row.get("starts", 0) + 1
            row["start"] = row.get("start", 0) + r["start"]
        for cls, amount in r.get("re", {}).items():
            have = row.setdefault("re", {}).setdefault(cls, [0, 0])
            have[0] += 1
            have[1] += amount
        for kind, n in r.get("wake", {}).items():
            row.setdefault("wake", {})[kind] = row.get("wake", {}).get(kind, 0) + n
        for name in ("g", "gw"):
            if r.get(name):
                row[name] = row.get(name, 0) + r[name]

    done: set[tuple] = set()
    reached: dict[int, int] = {}
    for i in invs:
        seg, team, agent = i["seg"], team_of(i["seg"]), i["agent"]
        start, end = i["msgs"][0]["ts"], max(r["end"] for r in i["msgs"])
        phase = round_of(seg, start)
        stage, num = _stage_of(agent, i["text"], defs["stages"].get(team, {}), reached.get(seg, 0))
        if num is not None and len(defs["stages"].get(team, {}).get(agent, [])) == 1:
            reached[seg] = max(reached.get(seg, 0), num)
        if is_review(agent):
            work = "review"
        elif team == "other" or agent in (OTHER_AGENT, *BUILTIN_AGENTS):
            work = "unknown"
        elif FIX_LABEL.search(i["text"]) or i["call"] > 1:
            work = "review_fix" if phase else "check_fix"
        elif STAGE_LABEL.search(i["text"]) or not phase or (seg, agent) not in done:
            work = "create"
        else:
            work = "review_fix"
        if i["finished"]:
            done.add((seg, agent))
        base = {"run": f"{sh}-{seg}", "at": _iso(start), "team": team, "stage": stage, "agent": agent, "work": work,
                "call": i["call"], "round": phase}
        written = [put(("inv", i["msgs"][0]["id"]), base, r, first=n == 0) for n, r in enumerate(i["msgs"])]
        written[0]["sec"] = round(end - start)  # 時間は呼び出しに 1 つ（最初の行に持たせる）

    groups: dict[tuple, dict] = {}
    for r in parsed["main"]:
        seg = segment(r["ts"])
        act = activity(r)
        group = (seg, _iso(r["ts"])[:13], act, out_model(r, limits))
        if group not in groups:
            groups[group] = {"first": r["id"], "base": {
                "run": f"{sh}-{seg}", "at": _iso(r["ts"]), "team": team_of(seg), "stage": "統括（リード）", "agent": "lead",
                "work": "lead", "act": act, "call": 1, "round": round_of(seg, r["ts"])}}
        put(("lead", groups[group]["first"], act), groups[group]["base"], r)
    return sorted(out.values(), key=lambda x: (x["at"], x["agent"], x["k"]))


def context_of(r: dict) -> int:
    return r["tok"]["in"] + r["tok"]["read"] + r["tok"]["w5"] + r["tok"]["w1"]


def out_model(r: dict, limits: dict) -> str:
    """入力の大きい応答で単価が変わるモデルは、名前に :long を付けて分ける。"""
    return r["model"] + (":long" if r["model"] in limits and context_of(r) > limits[r["model"]] else "")


def _stage_of(agent: str, label: str, table: dict, reached: int) -> tuple[str, int | None]:
    found = table.get(agent)
    if not found:
        return ("レビュー" if is_review(agent) else "全体" if not table else "不明"), None
    said = re.search(r"段\s*(\d+)", label)
    if said:
        for num, name in found:
            if num == int(said.group(1)):
                return name, num
    later = [f for f in found if f[0] >= reached]
    num, name = min(later) if later else max(found)
    return name, num


def _score_rounds(invs: list[dict], defs: dict) -> list[float]:
    """採点の回の始まりの時刻。5 分以内に立てた採点の担当は同じ組。後の組は、採点済みの観点か
    採り直しの札を含むときだけ次の回にする（初めての観点を後から足しただけなら同じ回）。中断した担当は数えない。"""
    clusters: list[list[dict]] = []
    last = None
    for i in invs:
        if not is_scorer(i["agent"]) or not i["finished"]:
            continue
        start = i["msgs"][0]["ts"]
        if last is None or start - last > 300:
            clusters.append([])
        last = start
        clusters[-1].append(i)
    rounds: list[float] = []
    seen: set[tuple] = set()
    for cluster in clusters:
        views = [(i["agent"], viewpoint_of(i["text"], defs["viewpoints"])) for i in cluster]
        again = any(v in seen and v[1] != "その他" for v in views) or any(RESCORE_LABEL.search(i["text"]) for i in cluster)
        if not rounds or again:
            rounds.append(min(i["spawned"] or i["msgs"][0]["ts"] for i in cluster))
        seen.update(views)
    return rounds


# ---------------------------------------------------------------- 記録のファイル
def load_records(folder: Path) -> list[dict]:
    rows: dict[str, dict] = {}
    for p in sorted(folder.glob("*.jsonl")):
        for row in read_jsonl(p):
            if row.get("k"):
                rows[row["k"]] = row
    return sorted(rows.values(), key=lambda x: (x["at"], x["agent"], x["k"]))


def save_session(folder: Path, new: list[dict], force: bool = False) -> str:
    """1 セッション = 1 ファイル。返り値は結果の言葉。"""
    sh, src = new[0]["s"], new[0]["src"]
    existing = sorted(folder.glob(f"*-{sh}.jsonl"))
    old = [r for p in existing for r in read_jsonl(p) if r.get("k")]
    if src == "s":
        if any(r.get("src") == "t" for r in old):
            return "飛ばした（対話の記録で取り込み済み）"
        merged = {r["k"]: r for r in old}
        merged.update({r["k"]: r for r in new})  # 続きの stream は足し、同じ呼び出しは置き換える
        rows = list(merged.values())
    else:
        had = sum(r.get("n", 0) for r in old if r.get("src") == "t")
        if had > sum(r["n"] for r in new) and not force:
            return "飛ばした（記録より応答が少ない。対話の記録が欠けた可能性。置き換えるなら --force）"
        rows = new  # 対話の記録はいつも全部そろっているので丸ごと作り直す
    rows.sort(key=lambda x: (x["at"], x["agent"], x["k"]))
    text = "".join(json.dumps(r, ensure_ascii=False, separators=(",", ":"), sort_keys=True) + "\n" for r in rows)
    when = re.sub(r"[-:]", "", rows[0]["at"][:16]).replace("T", "-")
    path = folder / f"{when}-{sh}.jsonl"
    if existing == [path] and path.read_text(encoding="utf-8") == text:
        return "変わりなし"
    folder.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    for p in existing:
        if p != path:
            p.unlink()
    return "置き換えた" if old else "足した"


def project_key(path: str) -> str:
    return re.sub(r"[^A-Za-z0-9]", "-", path)


def default_transcript_dirs(root: Path, claude_dir: Path) -> list[Path]:
    """この案件のフォルダと、その git worktree の対話の記録の置き場。"""
    folders = [str(root)]
    try:
        out = subprocess.run(["git", "-C", str(root), "worktree", "list", "--porcelain"],
                             capture_output=True, text=True, check=True).stdout
        folders += [line[len("worktree "):] for line in out.splitlines() if line.startswith("worktree ")]
    except (OSError, subprocess.CalledProcessError):
        pass
    found = []
    for f in folders:
        d = claude_dir / "projects" / project_key(f)
        if d.is_dir() and d not in found:
            found.append(d)
    return found


def session_files(path: Path) -> list[Path]:
    if path.is_dir():
        return sorted(path.glob("*.jsonl"))
    if path.is_file():
        return [path]
    raise FileNotFoundError("記録が無い")


# ---------------------------------------------------------------- 単価と頁
def load_prices(path: Path) -> dict:
    data = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    models = {m: p for m, p in (data.get("models") or {}).items()
              if isinstance(p, dict) and all(isinstance(p.get(k), (int, float)) for k in KEYS)}
    return {"source": data.get("source", ""), "checked": str(data.get("checked", "")), "models": models,
            "long_context_over": data.get("long_context_over") or {}}


def usd(tok: dict, model: str, prices: dict) -> float | None:
    """単価が無いモデルは None（推して置かない）。"""
    p = prices["models"].get(model)
    if p is None:
        return None
    return sum(tok.get(k, 0) * p[k] for k in KEYS) / 1e6


def _watch_data(r: dict, p: dict | None) -> dict:
    """読み直し・始まり・知らせと、保持時間ごとの費用（作成の分と、間が 5 分超〜1 時間で読みか書き直しになる分）。"""
    seen = r.get("v", 0) >= 2
    again = r.get("re") or {}
    out = {"v": 2 if seen else 0, "start": r.get("start", 0), "starts": r.get("starts", 0), "wake": r.get("wake") or {},
           "re": again, "re_n": sum(n for n, _ in again.values()), "re_usd": 0, "t5": 0, "t1": 0}
    if seen and p is None:
        out.update(re_usd=None, t5=None, t1=None)      # 単価が無い分は、0 円にしないで数なし
    elif seen:
        g, base = r.get("g", 0), r.get("w5", 0) + r.get("w1", 0) - r.get("gw", 0)
        write = p["w1"] if r.get("w1", 0) > r.get("w5", 0) else p["w5"]
        out["re_usd"] = round(sum(t for _, t in again.values()) * write / 1e6, 9)
        out["t5"] = round((base + g) * p["w5"] / 1e6, 9)
        out["t1"] = round((base * p["w1"] + g * p["read"]) / 1e6, 9)
    return out


def page_data(rows: list[dict], defs: dict, prices: dict, summaries: dict) -> dict:
    out = []
    for r in rows:
        x = {k: r.get(k) for k in ("run", "at", "team", "stage", "agent", "work", "call", "round", "model", "n", "sec", "n200")}
        x.update({k: r.get(k, 0) for k in KEYS})
        cost = usd(r, r["model"], prices)
        x["usd"] = None if cost is None else round(cost, 6)
        x["usd200"] = round(usd(r.get("t200") or {}, r["model"], prices) or 0, 6)
        x["uw0"] = round(usd(r.get("w0") or {}, r["model"], prices) or 0, 6)
        x["est"] = r.get("est", 0)
        x.update(_watch_data(r, prices["models"].get(r["model"])))
        out.append(x)
    return {"teams": {**defs["teams"], "other": "チーム外の作業"}, "rows": out,
            "agents": {a: summaries[a] for a in sorted({r["agent"] for r in rows}) if a in summaries},
            "prices": {"source": prices["source"], "checked": prices["checked"],
                       "missing": sorted({r["model"] for r in rows if r["model"] not in prices["models"]})}}


def build(records: Path, root: Path, prices_path: Path, template: Path, out: Path) -> dict:
    data = page_data(load_records(records), load_definitions(root), load_prices(prices_path), agent_summaries(root))
    blob = json.dumps(data, ensure_ascii=False, separators=(",", ":")).replace("<", "\\u003c")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(template.read_text(encoding="utf-8").replace("__DATA__", blob), encoding="utf-8")
    return data


# ---------------------------------------------------------------- コマンド
def cmd_collect(a: argparse.Namespace) -> int:
    root = a.root.resolve()
    records = a.records or root / RECORDS
    defs = load_definitions(root)
    limits = load_prices(a.prices or root / PRICES)["long_context_over"]
    sources: list[tuple[Path, bool]] = []
    for p in a.stream or []:
        sources.append((p, True))
    paths = a.transcripts
    if paths is None and not a.stream:
        paths = default_transcript_dirs(root, a.claude_dir)
        if not paths:
            print("usage_report: この案件の対話の記録が見つからない（--transcripts か --stream で指定する）", file=sys.stderr)
            return 1
    for p in paths or []:
        try:
            sources += [(f, is_stream(f)) for f in session_files(p)]
        except FileNotFoundError:
            print(f"usage_report: 記録が無い: {p.name}", file=sys.stderr)
            return 1
    sources.sort(key=lambda s: not s[1])  # stream を先に。同じセッションの対話の記録が後から上書きする
    failed = 0
    for path, stream in sources:
        try:
            parsed = read_stream(path, defs) if stream else read_transcript(path, defs)
        except ValueError as e:
            print(f"  飛ばした {session_hash(path.stem)}: {e}")
            continue
        except (OSError, KeyError, TypeError, AttributeError) as e:
            print(f"  読めない {session_hash(path.stem)}: {type(e).__name__}", file=sys.stderr)
            failed += 1
            continue
        rows = make_rows(parsed, defs, limits)
        word = save_session(records, rows, a.force)
        note = "・出力などは result の合計から割り当て（目安）" if parsed.get("estimated") else ""
        print(f"  {rows[0]['at'][:10]} {rows[0]['s']} {len(rows)} 行: {word}{note}")
        del parsed, rows   # 次のセッションを読む前に手放す
    total = load_records(records)
    prices = load_prices(a.prices or root / PRICES)
    money = sum(usd(r, r["model"], prices) or 0 for r in total)
    missing = sorted({r["model"] for r in total if r["model"] not in prices["models"]})
    again = sum(n for r in total for n, _ in (r.get("re") or {}).values())
    woke = sum(n for r in total for n in (r.get("wake") or {}).values())
    print(f"usage_report: 会話の読み直し {again} 回・知らせで起きた {woke} 回（対話の記録から数えた分）")
    print(f"usage_report: 記録 {len(total)} 行・定価の換算 {money:.2f} USD"
          + (f"（単価が無く入れていないモデル: {', '.join(missing)}）" if missing else ""))
    return 1 if failed else 0


def cmd_build(a: argparse.Namespace) -> int:
    root = a.root.resolve()
    out = a.out or root / RECORDS / "index.html"
    data = build(a.records or root / RECORDS, root, a.prices or root / PRICES, a.template or root / PAGE, out)
    money = sum(r["usd"] or 0 for r in data["rows"])
    print(f"usage_report: 頁を作った（{len(data['rows'])} 行・定価の換算 {money:.2f} USD）→ {out}")
    return 0


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = ap.add_subparsers(dest="cmd", required=True)
    for name in ("collect", "build"):
        p = sub.add_parser(name)
        p.add_argument("--root", type=Path, default=Path("."), help="案件のリポジトリの直下（定義と記録の場所の基準）")
        p.add_argument("--records", type=Path, help=f"記録のフォルダ（既定 {RECORDS}）")
        p.add_argument("--prices", type=Path, help=f"単価の YAML（既定 {PRICES}）")
    c, b = sub.choices["collect"], sub.choices["build"]
    c.add_argument("--transcripts", type=Path, nargs="+", help="対話の記録の .jsonl かフォルダ（既定はこの案件の分）")
    c.add_argument("--stream", type=Path, nargs="+", help="ヘッドレス実行の stream-json。付けると対話の記録は読まない（両方入れるときは、付けずにもう一度 collect する）")
    c.add_argument("--claude-dir", type=Path, default=Path(os.environ.get("CLAUDE_CONFIG_DIR") or Path.home() / ".claude"))
    c.add_argument("--force", action="store_true", help="記録より応答が少なくても置き換える")
    b.add_argument("--template", type=Path, help=f"頁のひな形（既定 {PAGE}）")
    b.add_argument("--out", type=Path, help=f"出力先（既定 {RECORDS}/index.html）")
    a = ap.parse_args(argv)
    return cmd_collect(a) if a.cmd == "collect" else cmd_build(a)


if __name__ == "__main__":
    sys.exit(main())
