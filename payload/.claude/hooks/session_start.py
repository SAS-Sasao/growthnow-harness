#!/usr/bin/env python3
"""H1（SessionStart）— 状態を読んで渡す: ブランチ・関門のタグ・未回答の問合せ・未決の数。"""
import re
import subprocess

from _common import context, read_input, root

inp = read_input()
base = root(inp)


def git(*a):
    try:
        return subprocess.run(["git", *a], cwd=base, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def count(path, pattern):
    p = base / path
    return len(re.findall(pattern, p.read_text(encoding="utf-8"), flags=re.M)) if p.exists() else 0


req_tag = git("tag", "--list", "req/v*", "--sort=-v:refname").split("\n")[0] or "（無し）"
spec_tag = git("tag", "--list", "spec/v*", "--sort=-v:refname").split("\n")[0] or "（無し）"
inq_all = count("docs/01-requirements/inquiries.yaml", r"^\s*-\s*id:\s*INQ-")
inq_done = count("docs/01-requirements/inquiries.yaml", r"^\s*status:\s*(回答済み|反映済み|仮置き)")
q = count("docs/01-requirements/scope.yaml", r"^\s*-\s*id:\s*Q-")
ptype = re.search(r"project_type:\s*(\w+)", (base / "project.yaml").read_text(encoding="utf-8")) if (base / "project.yaml").exists() else None
context("SessionStart", "\n".join([
    "## 案件の状態（hooks H1）",
    f"- ブランチ: {git('branch', '--show-current') or '不明'}",
    f"- 案件の型: {ptype.group(1) if ptype else '不明'}",
    f"- 要件の承認（最新のタグ）: {req_tag} / 設計の凍結: {spec_tag}",
    f"- 問合せ: {inq_all} 件（未回答 {inq_all - inq_done} 件） / 未決（Q）: {q} 件",
    "- 設計チームは承認した要件の版（req/vN）だけ、実装チームは凍結した仕様（spec/vN）だけを読む",
]))
