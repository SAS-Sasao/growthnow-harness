"""sync_projects — 汎用版の更新を案件のリポジトリへ当てる（Skill /sync-projects が呼ぶ）。

  python bin/sync_projects.py --list [--owner SAS-Sasao]          # 案件の一覧と版の遅れ
  python bin/sync_projects.py --repo owner/a --repo owner/b --dry-run
  python bin/sync_projects.py --repo owner/a                       # ブランチ・コミット・push・PR（マージはしない）
  python bin/sync_projects.py --path ~/foo-app --no-pr             # ローカルの clone に当てるだけ（テスト用）

判定（lock の sha = base・案件の今 = ours・汎用版 = theirs）:
  ours == theirs → 何もしない / ours == base → 上書き / 案件に無く base にも無い → 足す
  汎用版で消えた & ours == base → 消す / それ以外（案件で変えた）→ 上書きせず .harness/conflicts/ に置く
template のファイルは触らない。
"""
from __future__ import annotations

import argparse
import base64
import json
import pathlib
import shutil
import subprocess
import sys
import tempfile

import yaml

import harness_lib as hl


def compute(harness: pathlib.Path, project: pathlib.Path) -> dict:
    """当てる内容を計算する（書き込まない）。"""
    manifest = hl.load_manifest(harness)
    lock = hl.read_lock(project)
    pname = lock.get("payload", "app")
    pdef = hl.payload_def(manifest, pname)
    pdir = harness / pdef["dir"]
    theirs = {rel: hl.sha256(pdir / rel) for rel in hl.classify(pdir, pdef)["sync"]}
    base: dict = dict(lock.get("files") or {})

    actions = {"add": [], "update": [], "delete": [], "conflict": [], "same": []}
    new_lock: dict = {}
    for rel in sorted(set(theirs) | set(base)):
        t, b = theirs.get(rel), base.get(rel)
        f = project / rel
        o = hl.sha256(f) if f.is_file() else None
        if t is not None:
            if o == t:
                actions["same"].append(rel)
                new_lock[rel] = t
            elif o is None and b is None:
                actions["add"].append(rel)
                new_lock[rel] = t
            elif o is not None and o == b:
                actions["update"].append(rel)
                new_lock[rel] = t
            else:
                why = "案件で消した" if o is None else ("案件に同じ名前のファイルがある" if b is None else "案件で変えた")
                actions["conflict"].append((rel, why))
                if b is not None:
                    new_lock[rel] = b
        else:  # 汎用版で消えた
            if o is None:
                continue
            if o == b:
                actions["delete"].append(rel)
            else:
                actions["conflict"].append((rel, "汎用版で消えたが案件で変えた"))
                new_lock[rel] = b
    return {
        "manifest": manifest,
        "lock": lock,
        "payload": pname,
        "pdir": pdir,
        "actions": actions,
        "new_files": new_lock,
        "commit": hl.harness_commit(harness),
        "version": manifest.get("version", "unknown"),
    }


def apply(plan: dict, project: pathlib.Path) -> None:
    conf_dir = project / hl.CONFLICTS
    if conf_dir.exists():
        shutil.rmtree(conf_dir)
    for rel in plan["actions"]["add"] + plan["actions"]["update"]:
        dst = project / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(plan["pdir"] / rel, dst)
    for rel in plan["actions"]["delete"]:
        (project / rel).unlink()
    for rel, _why in plan["actions"]["conflict"]:
        src = plan["pdir"] / rel
        if src.is_file():
            dst = conf_dir / rel
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
    lock = dict(plan["lock"])
    lock.update({
        "harness_version": plan["version"],
        "harness_commit": plan["commit"],
        "synced": hl.today(),
        "files": plan["new_files"],
    })
    hl.write_lock(project, lock)


def summary(plan: dict, repo: str) -> str:
    a = plan["actions"]
    old = f"{plan['lock'].get('harness_version', '?')}（{hl.short(plan['lock'].get('harness_commit', ''))}）"
    new = f"{plan['version']}（{hl.short(plan['commit'])}）"
    lines = [f"## {repo}: 汎用版 {old} → {new}", "",
             f"足す {len(a['add'])} / 上書き {len(a['update'])} / 消す {len(a['delete'])} / 衝突 {len(a['conflict'])} / 変わらない {len(a['same'])}", ""]
    for key, label in (("add", "足す"), ("update", "上書き"), ("delete", "消す")):
        if a[key]:
            lines.append(f"### {label}")
            lines += [f"- `{r}`" for r in a[key]]
            lines.append("")
    if a["conflict"]:
        lines.append("### 衝突（上書きしていない。人が決める）")
        lines.append(f"汎用版の版は `{hl.CONFLICTS}/` に置いた。取り込むなら手で合わせてから `{hl.CONFLICTS}/` を消す。")
        lines += [f"- `{r}` — {why}" for r, why in a["conflict"]]
        lines.append("")
    return "\n".join(lines)


def changed(plan: dict) -> bool:
    a = plan["actions"]
    return bool(a["add"] or a["update"] or a["delete"] or a["conflict"]) or \
        plan["lock"].get("harness_commit") != plan["commit"]


def sync_one(harness: pathlib.Path, project: pathlib.Path, repo: str, dry_run: bool, no_pr: bool) -> str:
    plan = compute(harness, project)
    text = summary(plan, repo)
    if dry_run:
        return text + "\n（--dry-run: 何も書いていない）"
    if not changed(plan):
        return text + "\n変更なし（ブランチも作っていない）"
    branch = f"chore/harness-sync-{plan['version']}-{hl.short(plan['commit'])}"
    hl.run(["git", "checkout", "-q", "-B", branch], cwd=project, step="ブランチ")
    apply(plan, project)
    hl.ensure_identity(project, harness)
    hl.run(["git", "add", "-A"], cwd=project, step="git add")
    old = plan["lock"].get("harness_version", "?")
    msg = f"chore: 汎用版 {old} → {plan['version']} に同期（{hl.short(plan['commit'])}）\n\n{hl.COAUTHOR}"
    hl.run(["git", "commit", "-q", "-m", msg], cwd=project, step="git commit")
    if no_pr:
        return text + f"\nブランチ {branch} にコミットした（--no-pr: push・PR はしていない）"
    hl.run(["git", "push", "-q", "-u", "origin", branch], cwd=project, step="git push")
    body = text + "\n" + hl.PR_FOOTER + "\n"
    url = hl.run(["gh", "pr", "create", "-R", repo, "--base", "main", "--head", branch,
                  "--title", f"chore: 汎用版 {plan['version']} に同期", "--body", body], cwd=project, step="gh pr create")
    return text + f"\nPR: {url}"


def read_remote_lock(repo: str) -> dict | None:
    r = subprocess.run(["gh", "api", f"repos/{repo}/contents/{hl.LOCK}"], capture_output=True, text=True)
    if r.returncode != 0:
        return None
    content = json.loads(r.stdout).get("content", "")
    return yaml.safe_load(base64.b64decode(content).decode("utf-8")) or {}


def behind(harness: pathlib.Path, commit: str) -> str:
    if not commit or commit == "unknown":
        return "-"
    r = subprocess.run(["git", "rev-list", "--count", f"{commit}..HEAD"], cwd=harness, capture_output=True, text=True)
    return r.stdout.strip() if r.returncode == 0 else "?"


def list_projects(harness: pathlib.Path, owner: str) -> str:
    manifest = hl.load_manifest(harness)
    topic = manifest.get("topic", "")
    out = hl.run(["gh", "repo", "list", owner, "--topic", topic, "--limit", "200",
                  "--json", "nameWithOwner,visibility,updatedAt"], step="gh repo list")
    repos = json.loads(out or "[]")
    head = hl.harness_commit(harness)
    lines = [f"汎用版: {manifest.get('version')}（{hl.short(head)}）・トピック {topic}・{len(repos)} 件", "",
             "| リポジトリ | 公開 | payload | 版 | 同期した日 | 遅れ（コミット） |", "|---|---|---|---|---|---|"]
    for r in sorted(repos, key=lambda x: x["nameWithOwner"]):
        lock = read_remote_lock(r["nameWithOwner"])
        if lock is None:
            lines.append(f"| {r['nameWithOwner']} | {r['visibility'].lower()} | lock が無い | - | - | - |")
            continue
        lines.append(f"| {r['nameWithOwner']} | {r['visibility'].lower()} | {lock.get('payload')} | "
                     f"{lock.get('harness_version')}（{hl.short(lock.get('harness_commit', ''))}） | "
                     f"{lock.get('synced')} | {behind(harness, lock.get('harness_commit', ''))} |")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="汎用版の更新を案件のリポジトリへ当てる")
    ap.add_argument("--list", action="store_true", help="案件の一覧と版の遅れを出す")
    ap.add_argument("--owner", default="SAS-Sasao")
    ap.add_argument("--repo", action="append", default=[], help="owner/name（複数可）")
    ap.add_argument("--path", action="append", default=[], help="ローカルの clone（テスト用。gh を使わない）")
    ap.add_argument("--harness", default=str(hl.ROOT))
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--no-pr", action="store_true", help="コミットまで（push・PR をしない）")
    a = ap.parse_args(argv)
    harness = pathlib.Path(a.harness).resolve()
    try:
        if a.list:
            print(list_projects(harness, a.owner))
            return 0
        if not a.repo and not a.path:
            raise hl.HarnessError("--list・--repo・--path のどれかが要る")
        failed = 0
        for path in a.path:
            p = pathlib.Path(path).expanduser().resolve()
            try:
                print(sync_one(harness, p, p.name, a.dry_run, a.no_pr), "\n")
            except hl.HarnessError as e:
                failed += 1
                print(f"止まった（{p}）: {e}", file=sys.stderr)
        for repo in a.repo:
            with tempfile.TemporaryDirectory(prefix="harness-sync-") as tmp:
                dest = pathlib.Path(tmp) / repo.split("/")[-1]
                try:
                    hl.run(["gh", "repo", "clone", repo, str(dest), "--", "-q"], step=f"clone {repo}")
                    print(sync_one(harness, dest, repo, a.dry_run, a.no_pr), "\n")
                except hl.HarnessError as e:
                    failed += 1
                    print(f"止まった（{repo}）: {e}", file=sys.stderr)
        return 1 if failed else 0
    except hl.HarnessError as e:
        return hl.fail(e)


if __name__ == "__main__":
    sys.exit(main())
