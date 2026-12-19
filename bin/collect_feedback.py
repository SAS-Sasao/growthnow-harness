"""collect_feedback — 案件のリポジトリから汎用版への要望（docs/00-project/harness-feedback.yaml）を集めて一覧にする。

案件のリポジトリはトピック（harness.yaml の topic）で探す。読むだけで、どこにも書かない。

    uv run python bin/collect_feedback.py                 # 未対応のものだけ
    uv run python bin/collect_feedback.py --all --json    # 全部を JSON で
"""
from __future__ import annotations

import argparse
import base64
import json
import subprocess
import sys

import yaml

import harness_lib as hl

PATH = "docs/00-project/harness-feedback.yaml"


def gh_json(args: list[str]):
    out = subprocess.run(["gh", *args], capture_output=True, text=True)
    if out.returncode != 0:
        return None
    return json.loads(out.stdout or "null")


def repos(owner: str, topic: str) -> list[str]:
    data = gh_json(["search", "repos", f"topic:{topic}", f"user:{owner}", "--json", "fullName", "--limit", "100"]) or []
    return sorted(r["fullName"] for r in data)


def feedback(repo: str) -> list[dict]:
    data = gh_json(["api", f"repos/{repo}/contents/{PATH}"])
    if not data or "content" not in data:
        return []
    doc = yaml.safe_load(base64.b64decode(data["content"]).decode("utf-8")) or {}
    items = doc.get("items") or []
    for it in items:
        it["repo"] = repo
    return items


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--owner", default="SAS-Sasao")
    ap.add_argument("--repo", action="append", default=[], help="対象を絞る（owner/name）")
    ap.add_argument("--all", action="store_true", help="反映済みも出す")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    topic = hl.load_manifest(hl.ROOT).get("topic", "growthnow-project")
    targets = a.repo or repos(a.owner, topic)
    rows = [it for r in targets for it in feedback(r)
            if a.all or not str(it.get("status", "未対応")).startswith("反映済み")]
    if a.json:
        print(json.dumps(rows, ensure_ascii=False, indent=2))
        return 0
    print(f"案件 {len(targets)} 件から要望 {len(rows)} 件")
    for it in rows:
        print(f"- {it['repo']} {it.get('id')}（{it.get('priority', '—')}・{it.get('status', '未対応')}）"
              f" {it.get('target', '')}: {it.get('said', '')}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
