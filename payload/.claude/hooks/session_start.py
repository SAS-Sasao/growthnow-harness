#!/usr/bin/env python3
"""H1（SessionStart）— 状態を読んで渡す: ブランチ・フェーズゲートのタグ・未回答の問合せ・未決の数。
渡す形は tools/lead_brief.py の「今やるべきこと」（15 行まで）で、ここで数えた行はその中に入る。表示を作れないときは数えた行だけを渡す。
--facts: 数えた行を JSON で出すだけ（lead_brief.py now が使う）。実装のループ（GROWTHNOW_LOOP=1）では何も渡さない。"""
import json
import os
import re
import subprocess
import sys

from _common import HOOKS, context, deploy_mode, read_input, root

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
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import case_type
    pr = case_type.load(base)
    case = f"（種別: {case_type.kind(pr)} / データ移行: {case_type.data_migration(pr)}）"
except Exception:
    case = ""
facts = [
    "## 案件の状態（hooks H1）",
    f"- ブランチ: {git('branch', '--show-current') or '不明'}",
    f"- 案件の型: {ptype.group(1) if ptype else '不明'}{case}",
    f"- 要件の承認のタグ（任意）: {req_tag} / 設計の凍結: {spec_tag}",
    f"- 問合せ: {inq_all} 件（未回答 {inq_open} 件） / 未決（Q）: {q} 件 / 決定（DC）: {dc} 件",
    "- 設計チームは要件の原本をそのまま読み、入口で spec_check --ready design（要件定義が一通りできているか）を確かめる。実装チームは凍結した仕様（spec/vN）だけを読む",
]
try:   # 実行の後の守りが、案件の settings.json に登録されているか（案件が変えた settings.json は、同期が前の物を残す）
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import after_guard
    facts += after_guard.session_lines(base)
except Exception as e:
    facts.append(f"- 注意: 実行の後の守り（after_bash）の登録を確かめられなかった（{type(e).__name__}）")
if os.environ.get("GROWTHNOW_LOOP") != "1" and not os.environ.get("GITHUB_ACTIONS"):
    try:   # 手元に外に出す鍵が無いか・公開できるモードなら人の承認の設定があるか（tools/publish_keys.py）
        sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
        import publish_keys
        facts += publish_keys.session_lines(base, mode=deploy_mode(base))
    except Exception as e:
        facts.append(f"- 注意: 外に出す鍵の確かめはできなかった（{type(e).__name__}）")
if "--facts" in sys.argv:
    print(json.dumps(facts, ensure_ascii=False))
    raise SystemExit(0)
if os.environ.get("GROWTHNOW_LOOP") == "1":
    raise SystemExit(0)
try:
    sys.path.insert(0, str(HOOKS.parent.parent / "tools"))
    import lead_brief
    text = lead_brief.brief(base, facts)
except Exception as e:
    context("SessionStart", "\n".join(facts + [f"- 今やるべきことの表示は作れなかった（{type(e).__name__}）",
                                             "「進めて」と言えば、このセッションが案件リードとして対応します（Skill lead）"]))
    raise SystemExit(0)
# systemMessage は人の画面に出す分（出るかは確かめていない）。additionalContext は会話に入る分
print(json.dumps({"systemMessage": text, "hookSpecificOutput": {"hookEventName": "SessionStart", "additionalContext": text}},
                 ensure_ascii=False))
