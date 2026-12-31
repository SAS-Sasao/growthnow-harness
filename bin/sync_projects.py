"""sync_projects — 汎用版の更新を案件のリポジトリへ当てる（Skill /sync-projects が呼ぶ）。

  python bin/sync_projects.py --list [--owner SAS-Sasao]          # 案件の一覧と版の遅れ
  python bin/sync_projects.py --repo owner/a --repo owner/b --dry-run
  python bin/sync_projects.py --repo owner/a                       # ブランチ・コミット・push・PR（マージはしない）
  python bin/sync_projects.py --path ~/foo-app --no-pr             # ローカルの clone に当てるだけ（テスト用）

判定（lock の sha = base・案件の今 = ours・汎用版 = theirs）:
  ours == theirs → 何もしない / ours == base → 上書き / 案件に無く base にも無い → 足す
  汎用版で消えた & ours == base → 消す / それ以外（案件で変えた）→ 上書きせず .harness/conflicts/ に置く
template のファイルは触らない。

道具・様式・目録（tools/・templates/・docs/documents.yaml）が変わり、案件に成果物（deliverables/）があるときは、
当てた後に案件で `render.py --office-fit off` を回し、作り直した成果物を同じブランチ（同じ PR）の別のコミットにする（backlog 151）。
回せなければ、手で打つ手順を出力と PR の本文に書く。
"""
from __future__ import annotations

import argparse
import importlib.util
import base64
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

import yaml

import harness_lib as hl

RENDER = ["uv", "run", "python", "tools/render.py", "--office-fit", "off"]
REFS = ["uv", "run", "python", "tools/deliverable_paths.py", "refs", "--apply"]   # 置き場所を移した後に、前のパスを指す所を直す
# 作り直しの前に、置き場所を移すだけのコミットを作る（移すのと作り直しを 1 つにすると、中身の変わったファイルが削除と追加になり
# git log --follow が切れる。独立レビュー 4）
MIGRATE = ["uv", "run", "python", "tools/deliverable_paths.py", "migrate"]
# 移し替えが「目録に段の表が無い」で止めたときの印（tools/deliverable_paths.py の legend_gap の文）。このときは作り直さない
GAP_MARK = "目録の衝突を先に解いてから"
RENDER_TRIGGERS = ("tools/", "templates/", "docs/documents.yaml")   # ここが変われば成果物が古くなり得る
MADE = ".harness/made-files.txt"   # 作った成果物の記録（payload/tools/made_files.py の RECORD と同じ）。成果物と同じコミットに入れる
KEPT_HEAD = "道具が作った物ではないので残したファイル"   # payload/tools/made_files.py の KEPT_HEAD と同じ（試験で確かめる）
LEFT_HEAD = "前の構成のフォルダに、移さないファイルが残っている"   # payload/tools/deliverable_paths.py の LEFTOVERS_HEAD の始まり（同上）
GONE_HEAD = "目録から外れた・置き場所の変わった古い生成物を消した"   # payload/tools/made_files.py の GONE_HEAD（同上）
GONE_MAX = 200   # 同じ理由で、KEPT_MAX と合わせて本文に収まる数
KEPT_MAX = 300   # PR の本文の長さの上限（65,536 字）を超えないため
RENDER_TIMEOUT = 1800
IMPORTS_HARNESS = re.compile(r"(?<![`\w])@(?:\./)?\.claude/HARNESS\.md")   # バッククォートの中は読み込みにならない
MANUAL = ("このブランチで次を打ち、差分をこの PR に足す（`render.py --check` が落ちなければ足すものは無い）。\n\n"
          "```bash\nuv run python tools/render.py --office-fit off\ngit add -A deliverables .harness/made-files.txt\n"
          'git commit -m "docs: 同期の後の成果物の作り直し"\ngit push\n```')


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


def hints(plan: dict, project: pathlib.Path) -> str:
    """同期では入らないもの（template のファイル）の案内。案件の今の中身を見て、当たるものだけを出す。"""
    if plan["payload"] != "app" or not (plan["pdir"] / ".claude/skills/lead/SKILL.md").is_file():
        return ""

    def text(rel: str) -> str:
        p = project / rel
        return p.read_text(encoding="utf-8") if p.is_file() else ""

    out = []
    if "lead-policy.yaml" not in text(".github/CODEOWNERS"):
        out.append("- `.github/CODEOWNERS` に `/docs/00-project/lead-policy.yaml @{PM のアカウント}` を足す（案件リードの権限の値を守る）")
    if not (project / "docs/00-project/lead-policy.yaml").is_file():
        out.append("- 案件リードの権限を変える案件だけ、`docs/00-project/lead-policy.yaml` を置く"
                   "（例: CI と承認者の合格があれば main へのマージを任せる `W12: notify`。受け箱に PR のコメントで答えるなら `approvers`）。"
                   "無ければ既定（main へのマージは人を待つ）")
    if ".claude/skills/lead/SKILL.md" in plan["actions"]["add"]:
        out.append("- 案件リードは判断の記録と受け箱を枝 `lead/records` に積み、ドラフトの PR を 1 本開いたままにする。"
                   "読んだらマージする。枝の保護や自動の削除がある案件は、この枝を外す")
    return "\n### 同期で入らないもの（人が足す）\n" + "\n".join(out) + "\n" if out else ""


def naming_note(plan: dict, project: pathlib.Path) -> str:
    """物理名の決まり（spec_check の D11.物理名。0.7.6）が入る同期は、設計の承認が止まることを知らせる。"""
    rel = "templates/standards/data.yaml"
    a = plan["actions"]
    src, mine = plan["pdir"] / rel, project / rel
    if rel not in a["add"] + a["update"] or "reserved_words" not in src.read_text(encoding="utf-8"):
        return ""
    if mine.is_file() and "reserved_words" in mine.read_text(encoding="utf-8"):
        return ""
    if not any(project.glob("specs/design/*/entities/*.yaml")):
        return ""
    return ("\n### 設計の承認に効く変更\n"
            "テーブルの物理名の決まりが入る。合わない表があると設計の承認（`spec_check --release spec`）で D11（物理名）が出るので、"
            "改訂で直すか、残す理由（`docs/00-project/check-waivers.yaml` に `code: D11`・`about: 物理名`。エンティティのファイルごと）を書く。\n")


def lock_note(plan: dict, project: pathlib.Path) -> str:
    """テストの確定の一覧（0.7.12）が入る同期で、案件にもう契約のテストがあれば、一覧を作るように知らせる。
    どの feature の期待値として確定するかは人が決めるので、同期では作らない。"""
    rel = "tools/test_lock.py"
    if rel not in plan["actions"]["add"] or not (tl := lock_tool(plan)) or any(project.glob(f"{tl.LOCKS}/*.json")):
        return ""
    if not any(f.is_file() and "internal" not in f.parts
               for d in ("tests/unit", "tests/steps") for f in (project / d).rglob("*.py")):
        return ""
    return ("\n### テストの確定の一覧（人が作る）\n"
            "期待値の確定が、手元の印 `.claude/state/tests-locked` から、Git に残す feature ごとの一覧に変わる。"
            "今あるテストは一覧に無いので、hooks は書き換えを止めず、`spec_check.py --build` が U6 の警告を出す。"
            "期待値が決まっているものは、このブランチで次を打って PR に足す。\n\n"
            "```bash\nuv run python tools/test_lock.py lock --feature <feature の名前>\n"
            f"git add {tl.LOCKS} && git commit -m \"test: テストの期待値を確定\"\n```\n")


def lock_tool(plan: dict):
    """配る側の tools/test_lock.py（置き場と指紋の決まり）。配らない汎用版なら None。"""
    src = plan["pdir"] / "tools/test_lock.py"
    if not src.is_file():
        return None
    spec = importlib.util.spec_from_file_location("payload_test_lock", src)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def apply_keeping_locks(plan: dict, project: pathlib.Path) -> None:
    """当てる。tests/conftest.py のように汎用版が持つファイルが確定の一覧に載っていれば、指紋も直す（案件で変えた分は直さない）。"""
    tl = lock_tool(plan)
    before = {}
    if tl and hasattr(tl, "rehash") and (project / tl.LOCKS).is_dir():
        before = {r: tl.digest(project / r) for r in plan["actions"]["update"] if (project / r).is_file()}
    apply(plan, project)
    if before:
        tl.rehash(project, before)


def changed(plan: dict) -> bool:
    a = plan["actions"]
    return bool(a["add"] or a["update"] or a["delete"] or a["conflict"]) or \
        plan["lock"].get("harness_commit") != plan["commit"]


def import_note(project: pathlib.Path) -> str:
    """CLAUDE.md（案件が持つので同期しない）が HARNESS.md を読み込んでいなければ、足すように案内する。"""
    f = project / "CLAUDE.md"
    if f.is_file() and IMPORTS_HARNESS.search(f.read_text(encoding="utf-8")):
        return ""
    return ("\n### CLAUDE.md の読み込み（人が足す）\n"
            "案件の `CLAUDE.md` が `.claude/HARNESS.md` を読み込んでいないため、ハーネスの共通の決まりがセッションに入らない。"
            "次の 1 行を `CLAUDE.md` に足す（`CLAUDE.md` は案件が持つので、同期は書き換えない）。\n\n"
            "```\n@.claude/HARNESS.md\n```\n")


def needs_render(plan: dict, project: pathlib.Path) -> bool:
    a = plan["actions"]
    return (project / "deliverables").is_dir() and (project / "tools/render.py").is_file() and \
        any(rel.startswith(RENDER_TRIGGERS) for rel in a["add"] + a["update"] + a["delete"])


def move_records(project: pathlib.Path) -> list:
    """成果物の置き場所の移し替えの記録（tools/deliverable_paths.py が deliverables/_移動の記録.yaml に足す）。"""
    f = project / "deliverables/_移動の記録.yaml"
    return list((yaml.safe_load(f.read_text(encoding="utf-8")) or {}).get("items") or []) if f.is_file() else []


def without_left(text: str) -> str:
    """refs の出力から、残ったファイルの一覧を除く。作り直しの前の一覧なので、この後に消える古い生成物が混ざる（後の一覧は kept_note が出す）。"""
    out, skip = [], False
    for line in text.splitlines():
        skip = line.startswith(LEFT_HEAD) or (skip and line.startswith("  - "))
        if not skip:
            out.append(line)
    return "\n".join(out)


def moved_note(project: pathlib.Path, before: int, env: dict) -> str:
    """今回の作り直しで置き場所を移していれば、前のパスを指す案件の文書を書き換え、PR の本文の節を返す（移していなければ空）。"""
    new = move_records(project)[before:]
    if not new:
        return ""
    n = sum(len(x.get("moves") or []) for x in new)
    r = subprocess.run(REFS, cwd=project, env=env, capture_output=True, text=True, timeout=RENDER_TIMEOUT)
    refs = without_left(r.stdout).strip() if r.returncode == 0 else f"前のパスを指す所を調べられなかった（{(r.stderr or r.stdout).strip()[-300:]}）"
    return (f"\n\n### 成果物の置き場所を変えた（backlog 123）\n{n} 件を移した（記録は `deliverables/_移動の記録.yaml`）。Git の差分は大半が移動。"
            "案件の文書のうち前のファイルのパスを指していた所は、記録のファイルを除いて書き換えた。工程のフォルダだけを指す所があれば、下の一覧に出る（人が直す）。前のフォルダに残ったファイルは、作り直した後の一覧（render.py の出力）に出る。\n\n"
            f"```\n{refs[:4000]}\n```\n\n人がすること:\n"
            "1. 共有の場（SharePoint 等）のフォルダを同じ構成（工程 → 文書。設計とテストは 工程 → 段 → 文書）にする\n"
            "2. 開いている文書の PR があれば、その枝で main を取り込み、`deliverables/` の衝突は main の側を採ってから作り直す（枝にだけある取り込んだレビュー指摘表は、先に退避して、文書のフォルダのレビュー指摘表の置き場所へ移す）\n"
            "3. Pages の前の URL は変わる。共有した URL があれば張り直す")


def named(stdout: str, *heads: str) -> list[str]:
    """render.py の出力から、heads の知らせに続く名前の一覧（tools/made_files.py の listing の形）。同じ名前は 1 回。"""
    names, on = [], False
    for line in stdout.splitlines():
        if any(h in line for h in heads):
            on = True
        elif on and line.startswith("    - "):
            names.append(line[6:].strip())
        else:
            on = False
    return list(dict.fromkeys(names))


def gone_note(stdout: str, commit: str) -> str:
    """作り直し（commit）で消した古い生成物を、全部の名前で PR の本文の節にする（人の控えが混ざっていないかを見てもらう）。"""
    names = named(stdout, GONE_HEAD)
    if not names:
        return ""
    return (f"\n\n### 古い生成物を消した\n目録から外れた・名前や置き場所の変わった生成物を {len(names)} 件消した。人が取った控えが混ざっていれば、"
            f"この枝で `git checkout {commit}~1 -- <パス>` を打つと戻る（次の作り直しからは人の物として残る）。\n\n"
            + "\n".join(f"- `{x}`" for x in names[:GONE_MAX])
            + (f"\n- ほか {len(names) - GONE_MAX} 件（`git -c core.quotepath=off show --no-renames --diff-filter=D --name-only --format= {commit}` "
               "を打つと全部出る）" if len(names) > GONE_MAX else ""))


def kept_note(stdout: str) -> str:
    """作り直しの後に残っているファイル（render.py の 2 つの知らせ。tools/made_files.py の listing の形）を、全部の名前で PR の本文の節にする。"""
    names = named(stdout, KEPT_HEAD, LEFT_HEAD)
    if not names:
        return ""
    return (f"\n\n### 人が置いたファイルを残した\n道具が作ったと分からないファイルが {len(names)} 件ある。作り直しで消さずに残した（文書のフォルダの中の物は、フォルダと一緒に移した）。"
            "要る物は合うフォルダへ人が移し、要らない物は人が消す。\n\n" + "\n".join(f"- `{x}`" for x in names[:KEPT_MAX])
            + (f"\n- ほか {len(names) - KEPT_MAX} 件（`uv run python tools/render.py --check` で全部出る）" if len(names) > KEPT_MAX else ""))


class MoveStopped(Exception):
    """移し替えの道具が、目録の段の表が無いので 1 件も移さずに止めた（文は道具の案内）。"""


def move_only(project: pathlib.Path, version: str, before: int, env: dict) -> str:
    """置き場所を移すだけ（中身は変えない）を、作り直しの前の別のコミットにする。移すものが無い・道具が無ければ空。
    PR の本文の節（moved_note）を返す。移せなければ空を返し、作り直し（render.py が最初に移す）に任せる。"""
    if not (project / "tools/deliverable_paths.py").is_file() or not (project / "deliverables").is_dir():
        return ""
    r = subprocess.run(MIGRATE, cwd=project, env=env, capture_output=True, text=True, timeout=RENDER_TIMEOUT)
    said = f"{r.stdout}\n{r.stderr}"
    if r.returncode != 0 and GAP_MARK in said:
        raise MoveStopped("\n".join(x.strip() for x in said.splitlines() if GAP_MARK in x)[:2000])
    if r.returncode != 0 or len(move_records(project)) == before:
        return ""
    note = moved_note(project, before, env)   # 前のパスを指す案件の文書も、このコミットで書き換える
    hl.run(["git", "add", "-A", "--", "deliverables"], cwd=project, step="git add")
    hl.run(["git", "add", "-u"], cwd=project, step="git add")
    msg = f"chore: 汎用版 {version} への同期で、成果物の置き場所を移す（中身は変えない）\n\n{hl.COAUTHOR}"
    hl.run(["git", "commit", "-q", "-m", msg], cwd=project, step="git commit")
    return note


def rerender(project: pathlib.Path, version: str) -> str:
    """案件で成果物を作り直してコミットする（Office は使わない）。失敗しても同期は止めず、手の手順を返す。"""
    env = {k: v for k, v in os.environ.items() if k != "VIRTUAL_ENV"}   # 汎用版の venv を案件に持ち込まない
    bad: list = []
    before = len(move_records(project))
    try:
        moved_first = move_only(project, version, before, env)
    except MoveStopped as e:   # 作り直しても同じ所で止まる（render.py も移す前に同じ検査をする）。一部だけ作ることもしない
        return f"**成果物を移さず、作り直していない**。人が目録の衝突を解いてから、このブランチで作り直して足す。\n\n{e}"
    try:
        r = subprocess.run(RENDER, cwd=project, env=env, capture_output=True, text=True, timeout=RENDER_TIMEOUT)
        err = ""
        if r.returncode != 0:
            # render.py はスライドの崩れ等があると、全部書いたうえで終了コード 1 を返す。まとめの行があれば書けている
            if any(x.startswith("render: ") for x in r.stdout.splitlines()):
                bad = [x.strip() for x in r.stdout.splitlines() if x.strip().startswith("エラー:")]
            else:
                err = f"終了コード {r.returncode}: " + " / ".join((r.stderr + r.stdout).strip().splitlines()[-3:])
    except (FileNotFoundError, subprocess.TimeoutExpired) as e:
        err = str(e)
    errors = "".join(f"\n- {x[:200]}" for x in bad[:10])
    kept = "" if err else kept_note(r.stdout)
    if errors:
        errors = f"\n\nrender.py が残したエラー（{len(bad)} 件。PowerPoint を使わない見積もりを含む。人が見る）" + errors
    if err:
        return f"**自動で作り直せなかった**（{err}）。{MANUAL}{moved_first}"
    paths = ["deliverables"]
    if (project / MADE).is_file():
        paths.append(MADE)
    if hl.run(["git", "ls-files", "docs/rendered"], cwd=project, step="git ls-files"):   # 前の置き場所（render.py が移す）
        paths.append("docs/rendered")
    hl.run(["git", "add", "-A", "--", *paths], cwd=project, step="git add")
    note = moved_first or moved_note(project, before, env)
    if note:
        hl.run(["git", "add", "-u"], cwd=project, step="git add")   # 前のパスを書き換えた案件の文書
    n = len(hl.run(["git", "diff", "--cached", "--name-only"], cwd=project, step="git diff").splitlines())
    if not n:
        return "`render.py --office-fit off` を回した。成果物の差は無い" + errors + note + kept
    msg = f"docs: 汎用版 {version} への同期の後の成果物の作り直し\n\n{hl.COAUTHOR}"
    hl.run(["git", "commit", "-q", "-m", msg], cwd=project, step="git commit")
    gone = gone_note(r.stdout, hl.run(["git", "rev-parse", "--short", "HEAD"], cwd=project, step="git rev-parse"))
    return (f"`render.py --office-fit off` で作り直し、{n} ファイルを別のコミットにした。"
            "作った日だけが変わるファイル（Excel 等）も含む。PowerPoint で高さを測っていないので、表の重なりは人が開いて見る" + errors + note + gone + kept)


def sync_one(harness: pathlib.Path, project: pathlib.Path, repo: str, dry_run: bool, no_pr: bool) -> str:
    plan = compute(harness, project)
    text = summary(plan, repo) + import_note(project) + hints(plan, project) + naming_note(plan, project) + lock_note(plan, project)
    if dry_run:
        if needs_render(plan, project):
            text += "\n実行すると、当てた後に成果物を作り直して（render.py --office-fit off）同じブランチに足す"
        return text + "\n（--dry-run: 何も書いていない）"
    if not changed(plan):
        return text + "\n変更なし（ブランチも作っていない）"
    branch = f"chore/harness-sync-{plan['version']}-{hl.short(plan['commit'])}"
    hl.run(["git", "checkout", "-q", "-B", branch], cwd=project, step="ブランチ")
    render_after = needs_render(plan, project)
    apply_keeping_locks(plan, project)
    hl.ensure_identity(project, harness)
    hl.run(["git", "add", "-A"], cwd=project, step="git add")
    old = plan["lock"].get("harness_version", "?")
    msg = f"chore: 汎用版 {old} → {plan['version']} に同期（{hl.short(plan['commit'])}）\n\n{hl.COAUTHOR}"
    hl.run(["git", "commit", "-q", "-m", msg], cwd=project, step="git commit")
    if render_after:
        text += f"\n### 成果物の作り直し\n{rerender(project, plan['version'])}\n"
    if no_pr:
        return text + f"\nブランチ {branch} にコミットした（--no-pr: push・PR はしていない）"
    hl.run(["git", "push", "-q", "-u", "origin", branch], cwd=project, step="git push")
    body = text + "\n" + hl.PR_FOOTER + "\n"
    # REST（gh api）で出す。クラウドのセッションでは GraphQL が使えない（backlog 353）
    url = hl.run(["gh", "api", "-X", "POST", f"repos/{repo}/pulls", "-f", "base=main", "-f", f"head={branch}",
                  "-f", f"title=chore: 汎用版 {plan['version']} に同期", "-f", f"body={body}", "--jq", ".html_url"],
                 cwd=project, step="PR を出す（gh api）")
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


def owner_repos(owner: str) -> list[dict]:
    """owner のリポジトリ（REST。非公開を含む）。{nameWithOwner, visibility, topics}。
    gh のリポジトリ一覧のサブコマンドは GraphQL を使い、クラウドのセッションでは動かない（backlog 353）。"""
    me = hl.run(["gh", "api", "user", "--jq", ".login"], step="gh api user")
    path = "user/repos?affiliation=owner&per_page=100" if me.lower() == owner.lower() else f"orgs/{owner}/repos?type=all&per_page=100"
    out = hl.run(["gh", "api", "--paginate", path, "--jq",
                  ".[] | {nameWithOwner: .full_name, visibility: .visibility, topics: .topics}"], step="リポジトリの一覧（gh api）")
    return [json.loads(line) for line in out.splitlines() if line.strip()]


def list_projects(harness: pathlib.Path, owner: str) -> str:
    manifest = hl.load_manifest(harness)
    topic = manifest.get("topic", "")
    repos = [r for r in owner_repos(owner) if topic in (r.get("topics") or [])]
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
    if warning := hl.stale_warning(harness):
        print(warning, file=sys.stderr)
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
