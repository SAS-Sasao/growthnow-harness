#!/usr/bin/env python3
"""lead_authority — 案件リードの権限の表を読む。

既定（templates/standards/lead-authority.yaml。汎用版が持つ）に、案件の値（docs/00-project/lead-policy.yaml。
案件が持ち、リードは書けない）を重ねる。固定（fixed: true）の行は下げられず、下げようとした値は使わずにエラーにする。

  uv run python tools/lead_authority.py show      # 合わせた表
  uv run python tools/lead_authority.py check     # 案件の値が決まりに反していないか（反していれば終了コード 1）
  uv run python tools/lead_authority.py verify    # 記録が権限の表に合うか（hooks の Stop が回す。合わなければ 1）
"""
from __future__ import annotations

import argparse
import json
import os
import pathlib
import re
import subprocess
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import gh_rest as GR  # noqa: E402
import source_yaml as yaml  # noqa: E402

DEFAULT = "templates/standards/lead-authority.yaml"
POLICY = "docs/00-project/lead-policy.yaml"
JUDGMENTS = "docs/00-project/lead/judgments.yaml"
INBOX = "docs/00-project/lead/inbox.yaml"
DECISIONS = "docs/00-project/decisions.yaml"
BASE_ENV = "GROWTHNOW_LEAD_BASE"          # tick を始めたときのコミット（lead_run.py が渡す）
BASE_FILE = ".claude/state/lead/base"     # 対話で任せるときの同じ値
ANSWERS_ENV = "GROWTHNOW_LEAD_ANSWERS"   # tick の始めに済んでいた人の答え（lead_run.py が渡す。リードは変えられない）
ACTIVE = ".claude/state/lead/active"     # hooks/after_bash.py の ACTIVE と同じ
RECORDS_BRANCH = "lead/records"
COMMENT_BY = re.compile(r"PR のコメント \S+#issuecomment-(\d+)")
ORDER = {"self": 0, "notify": 1, "wait": 2}
ANSWERED = ("回答済", "反映済")
AGENTS = ".claude/agents"
# 人が読む受け箱の行の書き出しに置かないもの（主語は作業名。番号は括弧で添える。backlog 346）
NUMBER_SUBJECT = re.compile(r"(PR\s*[#＃-]?\s*\d+|[#＃]\d+)")
SUBJECT_END = re.compile(r"[\s:：、。（(がはのをでにと]")
ROOT = pathlib.Path(__file__).resolve().parents[1]


def _git(root: pathlib.Path, *a: str) -> str | None:
    p = subprocess.run(["git", "--no-replace-objects", *a], cwd=root, capture_output=True, text=True, timeout=20)
    return p.stdout if p.returncode == 0 else None


def _read(root: pathlib.Path, path: str, ref: str | None) -> str | None:
    """path の中身。ref を指定すれば、そのコミットの中身（作業中の枝で表を書き換えても効かないようにする）。"""
    if ref is None:
        p = root / path
        return p.read_text(encoding="utf-8") if p.exists() else None
    if _git(root, "rev-parse", "--verify", "--quiet", ref + "^{commit}") is None:
        raise ValueError(f"{ref} が見つからない（git fetch する）")
    return _git(root, "show", f"{ref}:./{path}")


def _accepted(root: pathlib.Path) -> pathlib.Path:
    """人が最後に認めた版の置き場（hooks の after_bash.view）。守りの無い所では root のまま。"""
    try:
        sys.path.insert(0, str(ROOT / ".claude/hooks"))
        import after_bash
        return pathlib.Path(after_bash.view(str(root)))
    except ImportError:
        return root


def load(root: pathlib.Path, ref: str | None = None, draft: bool = False) -> dict:
    """{ops, limits, approvers, merge_always_wait_paths, headless_allow, levels, errors}。errors は案件の値の誤り。
    作業の木の表が変わっていても、人が認めるまでは前の版で決める。draft は今の中身で読む（人が直した値を、認める前に確かめる check・show だけ）。"""
    root = root if ref or draft else _accepted(root)
    text = _read(root, DEFAULT, ref)
    if text is None:
        raise ValueError(f"{DEFAULT} が無い")
    base = yaml.safe_load(text)
    ops = {k: {"fixed": False, "guard": {}, **v} for k, v in base["ops"].items()}
    cfg = {"levels": base["levels"], "ops": ops, "limits": dict(base["limits"]), "approvers": [],
           "merge_always_wait_paths": list(base["merge_always_wait_paths"]),
           "headless_allow": list(base.get("headless_allow") or []), "errors": []}
    errors = cfg["errors"]
    try:
        policy = yaml.safe_load(_read(root, POLICY, ref) or "") or {}
    except yaml.YAMLError as e:
        errors.append(f"{POLICY} が読めない（{str(e).splitlines()[0]}）。既定で扱う")
        return cfg
    if not isinstance(policy, dict):
        errors.append(f"{POLICY} の形が違う。既定で扱う")
        return cfg
    errors += [f"{POLICY}: 知らない項目 {k}（書けるのは approvers・ops・limits）"
               for k in policy if k not in ("approvers", "ops", "limits")]
    approvers = policy.get("approvers") or []
    if isinstance(approvers, list) and all(isinstance(a, str) for a in approvers):
        cfg["approvers"] = approvers
    else:
        errors.append(f"{POLICY}: approvers は GitHub のアカウント名の並びにする")
    for op, value in (policy.get("ops") or {}).items():
        if op not in ops:
            errors.append(f"{POLICY}: 権限の表に無い操作 {op}")
            continue
        value = value if isinstance(value, dict) else {}
        extra = [k for k in value if k not in ("level", "reason")]
        if extra:
            errors.append(f"{POLICY}: {op} に書けるのは level と reason だけ（{'・'.join(map(str, extra))}）")
        level = value.get("level")
        if level is None:
            continue
        if level not in ORDER:
            errors.append(f"{POLICY}: {op} の level は self・notify・wait のどれか（{level}）")
        elif ops[op]["fixed"] and ORDER[level] < ORDER[ops[op]["level"]]:
            errors.append(f"{POLICY}: {op} は固定の行で下げられない（{ops[op]['level']} のまま）")
        else:
            ops[op]["level"] = level
    for k, v in (policy.get("limits") or {}).items():
        if k not in cfg["limits"]:
            errors.append(f"{POLICY}: limits に知らない項目 {k}")
        elif isinstance(v, bool) or not isinstance(v, (int, float)) or v <= 0:
            errors.append(f"{POLICY}: limits の {k} は 0 より大きい数にする")
        else:
            cfg["limits"][k] = v
    return cfg


def bash_guards(cfg: dict) -> list[tuple[str, str, str, str | None]]:
    """人がいない間に止めるコマンド: [(操作の ID, 何, 正規表現, 通すための道具)]。道具のある行は段に関わらず直に打たせない。"""
    out = []
    for op, row in cfg["ops"].items():
        guard = row["guard"]
        tool = guard.get("tool")
        if row["level"] == "wait" or tool:
            out += [(op, row["what"], r, tool) for r in guard.get("bash") or []]
    return out


def write_guards(cfg: dict) -> list[tuple[str, str, str]]:
    return [(op, row["what"], g) for op, row in cfg["ops"].items() if row["level"] == "wait"
            for g in row["guard"].get("write") or []]


# ---------------------------------------------------------------- 任せている間は、人が決める指定を道具が断る（backlog 185）
def _ancestor(marks: tuple[str, ...]) -> bool:
    """呼んだ側（親のプロセス）に印（名前=値）があるか。`env -u GROWTHNOW_LEAD` で自分の環境だけ消しても分かる（/proc のある OS だけ）。"""
    pid = os.getppid()
    for _ in range(40):
        try:
            if {m.encode() for m in marks} & set(pathlib.Path(f"/proc/{pid}/environ").read_bytes().split(b"\0")):
                return True
            pid = int(pathlib.Path(f"/proc/{pid}/stat").read_text().rsplit(")", 1)[1].split()[1])
        except (OSError, ValueError, IndexError):
            return False
        if pid <= 1:
            return False
    return False


def marked(root: pathlib.Path) -> bool:
    """会話の中で任せている印があるか。命令が印を消した跡（hooks の after_bash）も数える。"""
    try:
        sys.path.insert(0, str(ROOT / ".claude/hooks"))
        import after_bash
        return after_bash.entrusted(str(root))
    except ImportError:                     # hooks の無い所（道具だけを写した場所）
        return (pathlib.Path(root) / ACTIVE).exists()


def unattended(root: pathlib.Path) -> bool:
    """案件リードに任せている間か（環境変数・印のファイル・呼んだ側の環境変数）。"""
    return (os.environ.get("GROWTHNOW_LEAD") == "1" or marked(root) or marked(ROOT)
            or _ancestor(("GROWTHNOW_LEAD=1",)))


def nobody(root: pathlib.Path) -> bool:
    """聞いても答える人がいない実行か。判定はここ 1 か所（tools/build_scope.py と、守りの guard_bash・guard_write が使う）。
    案件リードに任せている間・Actions の実装のループ・claude -p（CLAUDE_CODE_ENTRYPOINT が sdk で始まる）。"""
    return (unattended(root) or os.environ.get("GROWTHNOW_LOOP") == "1" or os.environ.get("CLAUDE_CODE_ENTRYPOINT", "").startswith("sdk")
            or _ancestor(("GROWTHNOW_LOOP=1",)))


def refuse(root: pathlib.Path, what: str) -> bool:
    """任せている間なら、理由を出して True。人が決める指定を受ける道具は、書く前にこれを呼ぶ（権限の表 W10 の壁）。"""
    if not unattended(root):
        return False
    print(f"{what} は、案件リードに任せている間は打てない（人が決める項目。権限の表 W10）。受け箱に起こして人の答えを待つ。"
          "人が打つときは /lead 戻り の後にする", file=sys.stderr)
    return True


# ---------------------------------------------------------------- 人の答えの出どころ
def _items(text: str | None) -> list[dict]:
    doc = yaml.safe_load(text or "") or {}
    return [i for i in (doc.get("items") or []) if isinstance(i, dict)] if isinstance(doc, dict) else []


def _gh(root: pathlib.Path, cmd: list[str]) -> str | None:
    try:
        p = subprocess.run(cmd, cwd=root, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None
    return p.stdout if p.returncode == 0 else None


def default_ref(root: pathlib.Path) -> str | None:
    got = _git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD")
    return got.strip() if got else None


def approvers_of(root: pathlib.Path) -> set[str]:
    """承認者。作業中の枝で書き換えても効かないように、既定の枝の値を先に使う。"""
    try:
        cfg = load(root, default_ref(root))
    except ValueError:
        cfg = load(root)
    return {a.lower() for a in cfg["approvers"]}


def answers(rows: list[dict]) -> dict[str, list[str]]:
    """人の答えが入った受け箱の行: {ID: [答えた人, 答え]}。"""
    return {str(r.get("id")): [str(r.get("answered_by")), str(r.get("answer"))]
            for r in rows if r.get("status") in ANSWERED and r.get("answered_by")}


def known_answers(root: pathlib.Path, *refs: str | None) -> dict[str, list[str]]:
    """作業の木（ref が None）と、各コミットの受け箱にある答え。"""
    out = {}
    for ref in refs:
        text = _read(root, INBOX, None) if ref is None else _git(root, "show", f"{ref}:./{INBOX}")
        out.update(answers(_items(text)))
    return out


def unproven(root: pathlib.Path, trusted: dict, run=_gh) -> dict[str, str]:
    """trusted に無い（人がいない間に増えた・変わった）答えのうち、承認者の PR のコメントだと確かめられないもの: {ID: 理由}。
    コメントは GitHub から読み直す（受け箱に書いてある名乗りは信じない）。"""
    out, people = {}, None
    for ib, (by, answer) in known_answers(root, None).items():
        if trusted.get(ib) == [by, answer]:
            continue
        m = COMMENT_BY.fullmatch(by)
        if not m:
            out[ib] = f"answered_by が PR のコメントでない（{by}）"
            continue
        people = approvers_of(root) if people is None else people
        try:
            where = GR.repo(root)
        except GR.GhError:
            where = None
        got = run(root, ["gh", "api", f"repos/{where}/issues/comments/{m[1]}"]) if where else None
        try:
            comment = json.loads(got) if got else None
        except json.JSONDecodeError:
            comment = None
        if not isinstance(comment, dict):
            out[ib] = "コメントを GitHub から読めない"
            continue
        user = comment.get("user") or {}
        line = rf"^\s*{re.escape(ib)}\s*[:：]\s*{re.escape(answer)}\s*$"
        if user.get("type") != "User" or str(user.get("login", "")).lower() not in people:
            out[ib] = "承認者（lead-policy.yaml の approvers）のコメントでない"
        elif not re.search(line, str(comment.get("body") or "").replace("\r", ""), re.M):
            out[ib] = "コメントの中身と答えが違う"
    return out


# ---------------------------------------------------------------- verify

def verify(root: pathlib.Path, base: str | None = None, trusted: dict | None = None, run=_gh) -> list[str]:
    """記録が権限の表に合わないところ。(1) notify の判断に受け箱の行がある (2) 新しい DC は人の答えに基づく (3) 表の外の操作が無い。
    (4) 人がいない間に増えた答えは、承認者の PR のコメントで確かめられる。(5)(6) 人が読む受け箱の書き方（inbox_wording）。(7) 人の指摘の台帳の流れ漏れ（feedback_ledger.py）。"""
    cfg = load(root)
    try:
        judgments = _items(_read(root, JUDGMENTS, None))
        inbox = _items(_read(root, INBOX, None))
        decisions = _items(_read(root, DECISIONS, None))
    except yaml.YAMLError as e:
        return [f"記録の YAML が壊れている: {str(e).splitlines()[0]}"]
    fails = []
    by_id = {str(i.get("id")): i for i in inbox}
    referred = {str(r) for i in inbox for r in i.get("refs") or []}
    for j in judgments:
        jid, op = str(j.get("id")), str(j.get("op"))
        if op not in cfg["ops"]:
            fails.append(f"{jid}: 権限の表に無い操作 {op}")
        elif cfg["ops"][op]["level"] == "notify" and jid not in referred and str(j.get("inbox")) not in by_id:
            fails.append(f"{jid}: 記録して知らせる操作（{op}）なのに、受け箱（{INBOX}）に行が無い")
    state = root / BASE_FILE
    base = base or os.environ.get(BASE_ENV) or (state.read_text(encoding="utf-8").strip() if state.exists() else "") or "HEAD"
    committed = _git(root, "rev-parse", "--verify", "--quiet", base + "^{commit}") is not None
    answered = set(answers(inbox))
    if trusted is not None or os.environ.get("GROWTHNOW_LEAD") == "1" or marked(root):
        if trusted is None:
            given = os.environ.get(ANSWERS_ENV)
            trusted = json.loads(given) if given else known_answers(root, base) if committed else {}
        for ib, why in unproven(root, trusted, run).items():
            answered.discard(ib)
            fails.append(f"{ib}: 人の答えの出どころを確かめられない（{why}）。人がいない間に回答済にできるのは、"
                         "lead_brief.py collect が取り込む承認者の PR のコメントだけ。未読に戻す")
    fails += inbox_wording(root, inbox, base if committed else None)
    fails += _feedback_ledger().check(root)   # 人の指摘の台帳の流れ漏れ（feedback_ledger.py。FL1〜FL6）
    if not committed:
        return fails   # コミットがまだ無い。どれが新しい決定かは分からない
    old = {str(d.get("id")) for ref in (base, default_ref(root)) if ref
           for d in _items(_git(root, "show", f"{ref}:./{DECISIONS}"))}
    for d in decisions:
        if str(d.get("id")) in old:
            continue
        b = d.get("basis")
        if not {str(x) for x in (b if isinstance(b, list) else [b])} & answered:
            fails.append(f"{d.get('id')}: 新しい決定の basis に、人が答えた受け箱の行（回答済の IB）が無い。"
                         "決定にせず、受け箱の「聞きたいこと」にする")
    return fails


def _feedback_ledger():
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import feedback_ledger
    return feedback_ledger


def inbox_wording(root: pathlib.Path, inbox: list[dict], base: str | None) -> list[str]:
    """人が読む受け箱の書き方。(5) 行の主語が PR の番号・担当の名前でない（作業名で書く）
    (6) 答えの出た行を refs に持つ「聞きたいこと」は、聞き直す理由（reask）を持つ（承認済みの範囲を聞き直さない）。
    前のコミット（base・既定の枝）にあった行は見ない（決まりが入る前の行で、動いている案件リードを止めない）。"""
    old = {str(i.get("id")) for ref in (base, default_ref(root) if base else None) if ref
           for i in _items(_git(root, "show", f"{ref}:./{INBOX}"))}
    agents = {p.stem.lower() for p in (root / AGENTS).glob("*.md")}
    status = {str(i.get("id")): str(i.get("status")) for i in inbox}
    fails = []
    for i in inbox:
        iid = str(i.get("id"))
        if iid in old or i.get("status") != "未読":
            continue
        text = " ".join(str(i.get("summary") or "").split())
        head = SUBJECT_END.split(text, maxsplit=1)[0]
        if NUMBER_SUBJECT.match(text) or head.lower() in agents:
            fails.append(f"{iid}: 受け箱の行の書き出しが PR の番号か担当の名前（{head or text[:12]}）。"
                         "作業名を主語にし、番号は括弧で添える（例: 設計書の 4 章の直し（PR #41）を入れた）")
        if i.get("kind") == "聞きたいこと" and not str(i.get("reask") or "").strip():
            again = [str(r) for r in i.get("refs") or [] if status.get(str(r)) in ANSWERED]
            if again:
                fails.append(f"{iid}: 答えの出ている {', '.join(again)} を指して聞き直している。答えの基準で決められるなら"
                             "決めたこと（判断の記録）にする。聞き直すなら reask に、前の答えで決められない理由を書く")
    return fails


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["show", "check", "verify"])
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    a = ap.parse_args(argv)
    root = a.root.resolve()
    if a.cmd == "verify":
        fails = verify(root)
        print("\n".join(fails) if fails else "lead_authority: 記録は権限の表に合っている")
        return 1 if fails else 0
    cfg = load(root, draft=True)
    if a.cmd == "show":
        print("| ID | 段 | 固定 | 操作 |\n|---|---|---|---|")
        for op, row in cfg["ops"].items():
            print(f"| {op} | {cfg['levels'][row['level']]} | {'固定' if row['fixed'] else ''} | {row['what']} |")
    for e in cfg["errors"]:
        print(e, file=sys.stderr)
    if a.cmd == "check" and not cfg["errors"]:
        print("lead_authority: 案件の値は決まりに合っている")
    return 1 if cfg["errors"] else 0


if __name__ == "__main__":
    sys.exit(main())
