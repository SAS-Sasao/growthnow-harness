#!/usr/bin/env python3
"""H1（SessionStart）— 状態を読んで渡す: ブランチ・フェーズゲートのタグ・未回答の問合せ・未決の数。"""
import pathlib
import re
import subprocess
import sys

from _common import context, read_input, root

inp = read_input()
base = root(inp)


def git(*a):
    try:
        return subprocess.run(["git", *a], cwd=base, capture_output=True, text=True, timeout=10).stdout.strip()
    except Exception:
        return ""


def items(name, area="docs/01-requirements"):
    """原本の YAML（サブディレクトリのどこにあってもよい）の items。yaml が無い環境では None。"""
    found = sorted((base / area).rglob(name)) if (base / area).exists() else []
    if not found:
        return []
    try:
        import yaml
        doc = yaml.safe_load(found[0].read_text(encoding="utf-8")) or {}
        return [i for i in (doc.get("items") or []) if isinstance(i, dict)] if isinstance(doc, dict) else []
    except ImportError:
        return None
    except Exception:
        return []


def n_ids(rows, prefix):
    return "不明" if rows is None else sum(1 for r in rows if str(r.get("id", "")).startswith(prefix))


req_tag = git("tag", "--list", "req/v*", "--sort=-v:refname").split("\n")[0] or "（無し）"
spec_tag = git("tag", "--list", "spec/v*", "--sort=-v:refname").split("\n")[0] or "（無し）"
inqs = items("inquiries.yaml")
inq_all = n_ids(inqs, "INQ-")
inq_open = "不明" if inqs is None else sum(1 for r in inqs if r.get("status") not in ("回答済", "反映済", "仮置き", "回答済み", "反映済み"))
q = n_ids(items("scope.yaml"), "Q-")
dc = n_ids(items("decisions.yaml", "docs/00-project"), "DC-")
ptype = re.search(r"project_type:\s*[\"']?(\w+)", (base / "project.yaml").read_text(encoding="utf-8")) if (base / "project.yaml").exists() else None
try:   # 種別とデータ移行の印（tools/case_type.py）。yaml が無い環境では出さない
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parents[2] / "tools"))
    import case_type
    pr = case_type.load(base)
    case = f"（種別: {case_type.kind(pr)} / データ移行: {case_type.data_migration(pr)}）"
except Exception:
    case = ""
context("SessionStart", "\n".join([
    "## 案件の状態（hooks H1）",
    f"- ブランチ: {git('branch', '--show-current') or '不明'}",
    f"- 案件の型: {ptype.group(1) if ptype else '不明'}{case}",
    f"- 要件の承認のタグ（任意）: {req_tag} / 設計の凍結: {spec_tag}",
    f"- 問合せ: {inq_all} 件（未回答 {inq_open} 件） / 未決（Q）: {q} 件 / 決定（DC）: {dc} 件",
    "- 設計チームは要件の原本をそのまま読み、入口で spec_check --ready design（要件定義が一通りできているか）を確かめる。実装チームは凍結した仕様（spec/vN）だけを読む",
]))
