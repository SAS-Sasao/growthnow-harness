"""harness_lib — 汎用版の管理コマンド（new_project・sync_projects）が共通で使う道具。

- harness.yaml を読む
- payload のファイルを sync / template / 対象外に分ける（両方に当たれば sync）
- sha256・{{KEY}} の置き換え・lock の読み書き・コマンドの実行
"""
from __future__ import annotations

import datetime as dt
import hashlib
import pathlib
import re
import subprocess
import sys

import yaml

ROOT = pathlib.Path(__file__).resolve().parent.parent
LOCK = ".harness/lock.yaml"
CONFLICTS = ".harness/conflicts"
NO_SUBST = {"uv.lock"}
PLACEHOLDER = re.compile(r"\{\{([A-Z_]+)\}\}")


class HarnessError(Exception):
    """どこで止まったかを人に返すための例外。"""


# ---------- harness.yaml ----------

def load_manifest(harness: pathlib.Path) -> dict:
    p = harness / "harness.yaml"
    if not p.exists():
        raise HarnessError(f"{p} が無い")
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def payload_def(manifest: dict, name: str) -> dict:
    payloads = manifest.get("payloads") or {}
    if name not in payloads:
        raise HarnessError(f"payload「{name}」が harness.yaml に無い（ある: {', '.join(payloads)}）")
    return payloads[name]


# ---------- glob ----------

def _glob_regex(pattern: str) -> re.Pattern:
    out, i = [], 0
    while i < len(pattern):
        if pattern.startswith("**/", i):
            out.append("(?:.*/)?")
            i += 3
        elif pattern.startswith("**", i):
            out.append(".*")
            i += 2
        elif pattern[i] == "*":
            out.append("[^/]*")
            i += 1
        elif pattern[i] == "?":
            out.append("[^/]")
            i += 1
        else:
            out.append(re.escape(pattern[i]))
            i += 1
    return re.compile("^" + "".join(out) + "$")


def match_any(path: str, patterns: list[str]) -> bool:
    return any(_glob_regex(p).match(path) for p in patterns or [])


def list_files(base: pathlib.Path) -> list[str]:
    """base 配下のファイルを POSIX の相対パスで返す（.git・キャッシュは除く）。"""
    skip = {".git", "__pycache__", ".venv", ".pytest_cache", "out"}
    files = []
    for p in sorted(base.rglob("*")):
        rel = p.relative_to(base)
        if any(part in skip for part in rel.parts) or not p.is_file():
            continue
        files.append(rel.as_posix())
    return files


def classify(payload_dir: pathlib.Path, pdef: dict) -> dict[str, list[str]]:
    """payload のファイルを {sync, template, ignored} に分ける。"""
    res: dict[str, list[str]] = {"sync": [], "template": [], "ignored": []}
    for rel in list_files(payload_dir):
        if match_any(rel, pdef.get("sync", [])):
            res["sync"].append(rel)
        elif match_any(rel, pdef.get("template", [])):
            res["template"].append(rel)
        else:
            res["ignored"].append(rel)
    return res


# ---------- 中身 ----------

def sha256(path: pathlib.Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def substitute(rel: str, data: bytes, variables: dict[str, str]) -> tuple[bytes, set[str]]:
    """template のテキストに {{KEY}} を入れる。返り値は（中身, 置き換えられなかった KEY）。"""
    if pathlib.PurePosixPath(rel).name in NO_SUBST:
        return data, set()
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return data, set()
    missing: set[str] = set()

    def rep(m: re.Match) -> str:
        key = m.group(1)
        if key in variables:
            return variables[key]
        missing.add(key)
        return m.group(0)

    return PLACEHOLDER.sub(rep, text).encode("utf-8"), missing


# ---------- lock ----------

def read_lock(project: pathlib.Path) -> dict:
    p = project / LOCK
    if not p.exists():
        raise HarnessError(f"{p} が無い（汎用版から作ったリポジトリではない）")
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def write_lock(project: pathlib.Path, lock: dict) -> None:
    p = project / LOCK
    p.parent.mkdir(parents=True, exist_ok=True)
    head = "# 汎用版（growthnow-harness）から配ったファイルの記録。/sync-projects が読み書きする。手で直さない。\n"
    p.write_text(head + yaml.safe_dump(lock, allow_unicode=True, sort_keys=False), encoding="utf-8")


def today() -> str:
    return dt.date.today().isoformat()


# ---------- コマンド ----------

def run(cmd: list[str], cwd: pathlib.Path | None = None, step: str = "", capture: bool = True) -> str:
    """コマンドを実行する。失敗したら、どの段で止まったかを付けて HarnessError を上げる。"""
    try:
        r = subprocess.run(cmd, cwd=cwd, capture_output=capture, text=True)
    except FileNotFoundError as e:
        raise HarnessError(f"[{step or cmd[0]}] コマンドが無い: {cmd[0]}") from e
    if r.returncode != 0:
        msg = (r.stderr or r.stdout or "").strip() if capture else ""
        raise HarnessError(f"[{step or cmd[0]}] 失敗（終了コード {r.returncode}）: {' '.join(cmd)}\n{msg}")
    return (r.stdout or "").strip() if capture else ""


def harness_commit(harness: pathlib.Path) -> str:
    try:
        r = subprocess.run(["git", "rev-parse", "HEAD"], cwd=harness, capture_output=True, text=True)
    except FileNotFoundError:
        return "unknown"
    return r.stdout.strip() if r.returncode == 0 and r.stdout.strip() else "unknown"


def stale_warning(harness: pathlib.Path) -> str:
    """手元の汎用版が origin/main より遅れていたら知らせる 1 行（手元の中身がそのまま配られるため）。分からなければ空。"""
    def git(*a) -> str:
        try:
            r = subprocess.run(["git", *a], cwd=harness, capture_output=True, text=True, timeout=5)
        except (OSError, subprocess.TimeoutExpired):
            return ""
        return r.stdout.strip() if r.returncode == 0 else ""

    if not git("remote", "get-url", "origin"):
        return ""
    git("fetch", "--quiet", "origin", "main")   # 失敗しても、手元にある origin/main と比べる
    n = git("rev-list", "--count", "HEAD..refs/remotes/origin/main")
    if not (n.isdigit() and int(n)):
        return ""
    return f"注意: 手元の汎用版は origin/main より {n} コミット遅れている。取り込んでから回す（CLAUDE.md「作業を始める前に」）"


def short(commit: str) -> str:
    return commit[:7] if commit and commit != "unknown" else "unknown"


def ensure_identity(repo: pathlib.Path, harness: pathlib.Path) -> None:
    """コミットする人の名前が無ければ、汎用版のリポジトリの設定を写す（グローバルの設定が無い環境のため）。"""
    for key in ("user.name", "user.email"):
        r = subprocess.run(["git", "config", key], cwd=repo, capture_output=True, text=True)
        if r.stdout.strip():
            continue
        h = subprocess.run(["git", "config", key], cwd=harness, capture_output=True, text=True)
        if h.stdout.strip():
            subprocess.run(["git", "config", key, h.stdout.strip()], cwd=repo, check=True)


COAUTHOR = "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
PR_FOOTER = "🤖 Generated with [Claude Code](https://claude.com/claude-code)"


def fail(e: Exception) -> int:
    print(f"止まった: {e}", file=sys.stderr)
    return 1
