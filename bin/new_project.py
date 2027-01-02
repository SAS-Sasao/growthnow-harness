"""new_project — 汎用版から案件のリポジトリを作る（Skill /new-project が呼ぶ）。

  python bin/new_project.py --payload app --repo SAS-Sasao/foo-app --visibility private \
      --dest ~ --var PROJECT_NAME=… --var CUSTOMER=… [--dry-run]
  python bin/new_project.py … --local          # GitHub を使わず dest/name に git init だけ（テスト用）

やること: リポジトリを作る → payload をコピー（template は {{KEY}} を置き換え）→ .harness/lock.yaml →
コミット →（--local でなければ）push・トピック・ラベル。
"""
from __future__ import annotations

import argparse
import pathlib
import shutil
import sys

import harness_lib as hl

LABELS = {
    "app": [
        ("team:req", "0075ca", "要件定義チーム"),
        ("team:design", "0075ca", "設計チーム"),
        ("team:build", "0075ca", "実装チーム"),
        ("team:infra", "0075ca", "インフラチーム"),
        ("gate:req-approval", "e4e669", "フェーズゲート: 要件の承認"),
        ("gate:spec-freeze", "e4e669", "フェーズゲート: 設計の承認（仕様書の凍結）"),
        ("gate:acceptance", "e4e669", "フェーズゲート: 受入"),
        ("loop:run", "008672", "作る機能の一覧を出す（Actions が起動）"),
        ("loop:ok", "008672", "この範囲で実装を始めてよい（人が付ける）"),
        ("loop:blocked", "d73a4a", "ループが止まり人を呼んでいる"),
        ("db:destructive", "d73a4a", "データを壊しうるスキーマの変更"),
        ("run:poc", "c5def5", "PoC（一部の機能を先に作って見せる）"),
    ],
    "infra": [
        ("gate:deploy-prod", "e4e669", "フェーズゲート: 本番への反映の承認"),
        ("deploy:poc", "c5def5", "PoC の環境へ反映する"),
    ],
}


def parse_vars(items: list[str]) -> dict[str, str]:
    out = {}
    for it in items or []:
        if "=" not in it:
            raise hl.HarnessError(f"--var は KEY=VALUE の形で書く: {it}")
        k, v = it.split("=", 1)
        out[k.strip()] = v
    return out


def plan(harness: pathlib.Path, payload: str, repo: str, variables: dict[str, str]) -> dict:
    manifest = hl.load_manifest(harness)
    pdef = hl.payload_def(manifest, payload)
    pdir = harness / pdef["dir"]
    if not pdir.is_dir():
        raise hl.HarnessError(f"payload のディレクトリが無い: {pdir}")
    owner, _, name = repo.partition("/")
    if not owner or not name:
        raise hl.HarnessError(f"--repo は owner/name の形で書く: {repo}")
    v = {"REPO": repo, "REPO_NAME": name, "CREATED": hl.today()}
    v.update(variables)
    return {
        "manifest": manifest,
        "pdef": pdef,
        "pdir": pdir,
        "files": hl.classify(pdir, pdef),
        "vars": v,
        "owner": owner,
        "name": name,
        "commit": hl.harness_commit(harness),
    }


def copy_payload(p: dict, dest: pathlib.Path) -> tuple[dict[str, str], set[str]]:
    """payload を dest へ写す。返り値は（sync のファイルの sha, 置き換えられなかった KEY）。"""
    hashes, missing = {}, set()
    for rel in p["files"]["sync"]:
        src, dst = p["pdir"] / rel, dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src, dst)
        hashes[rel] = hl.sha256(dst)
    for rel in p["files"]["template"]:
        src, dst = p["pdir"] / rel, dest / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        data, miss = hl.substitute(rel, src.read_bytes(), p["vars"])
        dst.write_bytes(data)
        shutil.copymode(src, dst)
        missing |= {f"{k}（{rel}）" for k in miss}
    return hashes, missing


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="汎用版から案件のリポジトリを作る")
    ap.add_argument("--payload", choices=["app", "infra"], default="app")
    ap.add_argument("--repo", required=True, help="owner/name")
    ap.add_argument("--visibility", choices=["public", "private"], default="private")
    ap.add_argument("--dest", default=str(pathlib.Path.home()), help="clone 先の親ディレクトリ")
    ap.add_argument("--var", action="append", default=[], help="KEY=VALUE（{{KEY}} の置き換え）")
    ap.add_argument("--harness", default=str(hl.ROOT), help="汎用版のリポジトリ（既定はこのリポジトリ）")
    ap.add_argument("--local", action="store_true", help="GitHub を使わずローカルに git init だけ")
    ap.add_argument("--pages", choices=["on", "off"], default="off",
                    help="生成した文書を GitHub Pages に出す（非公開のリポジトリでもサイトは公開になることがある）")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)

    try:
        harness = pathlib.Path(a.harness).resolve()
        if warning := hl.stale_warning(harness):
            print(warning, file=sys.stderr)
        p = plan(harness, a.payload, a.repo, parse_vars(a.var))
        dest = pathlib.Path(a.dest).expanduser().resolve() / p["name"]
        version, topic = p["manifest"].get("version", "unknown"), p["manifest"].get("topic", "")
        topics = [topic] + ([f"{topic}-infra"] if a.payload == "infra" else []) if topic else []

        if a.dry_run:
            print(f"作る: {a.repo}（{a.visibility}・payload {a.payload}・汎用版 {version} {hl.short(p['commit'])}）")
            print(f"置き場所: {dest}" + ("（既にある → 止まる）" if dest.exists() else ""))
            print(f"配る（sync）: {len(p['files']['sync'])} 件 / 1 度だけ写す（template）: {len(p['files']['template'])} 件 / 配らない: {len(p['files']['ignored'])} 件")
            for k in ("sync", "template", "ignored"):
                for rel in p["files"][k]:
                    print(f"  {k:8} {rel}")
            print("置き換え: " + ", ".join(f"{k}={v}" for k, v in p["vars"].items()))
            if not a.local:
                print(f"GitHub: gh repo create {a.repo} --{a.visibility} → push → トピック {', '.join(topics) or '（なし）'} → ラベル {len(LABELS[a.payload])} 件 → Pages {a.pages}")
                if a.pages == "on" and a.visibility == "private":
                    print("注意: 非公開のリポジトリでも、Pages のサイトは公開になることがある（GitHub のプランによる）。顧客の情報を出してよいかを確かめる")
            return 0

        if dest.exists() and any(dest.iterdir()):
            raise hl.HarnessError(f"置き場所が空でない: {dest}")

        if a.local:
            dest.mkdir(parents=True, exist_ok=True)
            hl.run(["git", "init", "-q", "-b", "main"], cwd=dest, step="git init")
        else:
            desc = f"{p['vars'].get('PROJECT_NAME', p['name'])}（GrowthNow のハーネス {version}）"
            dest.parent.mkdir(parents=True, exist_ok=True)
            hl.run(["gh", "repo", "create", a.repo, f"--{a.visibility}", "--description", desc],
                   step="gh repo create")
            hl.run(["gh", "repo", "clone", a.repo, str(dest)], step="gh repo clone")
            hl.run(["git", "checkout", "-q", "-B", "main"], cwd=dest, step="git checkout main")

        hashes, missing = copy_payload(p, dest)
        hl.write_lock(dest, {
            "harness_version": version,
            "harness_commit": p["commit"],
            "payload": a.payload,
            "created": hl.today(),
            "synced": hl.today(),
            "files": hashes,
        })
        hl.ensure_identity(dest, harness)
        hl.run(["git", "add", "-A"], cwd=dest, step="git add")
        msg = f"chore: 汎用版 {version}（{hl.short(p['commit'])}）から作る\n\n{hl.COAUTHOR}"
        hl.run(["git", "commit", "-q", "-m", msg], cwd=dest, step="git commit")

        if not a.local:
            hl.run(["git", "push", "-q", "-u", "origin", "main"], cwd=dest, step="git push")
            if topics:   # REST（トピックを足す gh のサブコマンドは GraphQL。backlog 353）。作ったばかりでトピックは無いので置き換えでよい
                names = [x for t in topics for x in ("-f", f"names[]={t}")]
                hl.run(["gh", "api", "-X", "PUT", f"repos/{a.repo}/topics", *names], step="トピック")
            for name, color, desc in LABELS[a.payload]:
                hl.run(["gh", "label", "create", name, "--color", color, "--description", desc,
                        "-R", a.repo, "--force"], step=f"ラベル {name}")
            if a.pages == "on":
                hl.run(["gh", "api", "-X", "POST", f"repos/{a.repo}/pages", "-f", "build_type=workflow"],
                       step="Pages を有効にする")

        print(f"作った: {a.repo} → {dest}")
        if a.pages == "on" and not a.local:
            owner, _, name = a.repo.partition("/")
            print(f"Pages: https://{owner.lower()}.github.io/{name}/（文書を main に入れるか、PR を開くと出る）")
        print(f"配った: sync {len(hashes)} 件 / template {len(p['files']['template'])} 件（汎用版 {version} {hl.short(p['commit'])}）")
        if missing:
            print("置き換えられなかった {{KEY}}（案件の側で書く）: " + ", ".join(sorted(missing)))
        return 0
    except hl.HarnessError as e:
        return hl.fail(e)


if __name__ == "__main__":
    sys.exit(main())
