#!/usr/bin/env python3
"""lock_release — 確定した試験を外す承認の記録（docs/00-project/test-unlocks.yaml）を読み、外した物と照らす。

決まり: 確定した試験を外せるのは人だけで、AI は理由を書いて申し出るだけ。外してよいのは次の 2 つだけ。
  - 仕様の改訂を人が凍結した（新しい spec/vN で specs/ が変わった）→ test_lock.py unlock が一覧を解く
  - 人が承認の記録を書き、main に入れた → test_lock.py unlock が、記録にある試験だけを一覧から外す

  uv run python tools/lock_release.py ask --feature <名前> --file <試験> [--file …] --reason "<理由>"
      申し出の文と、人が記録に貼る行を出す。何も書き換えない

数えるのは main に入った記録だけにする。作業の枝にある記録は、AI が自分で書いた物と見分けられない。
記録の行は、外す試験の指紋（確定した時の中身）を持つ。確定し直した後の試験には、前の承認は効かない。
同じ読み方を、道具（test_lock.py unlock）・順の検査（loop_check.py の DL9）・PR の検査（test_lock.py check --base）が使う。
見分けられない物: 人の会話の中で AI が人の名前を書き、人がそのまま main に入れた記録。だれが書いたかは、main に入れる人が確かめる。
"""
from __future__ import annotations

import argparse
import datetime
import json
import pathlib
import re
import subprocess
import sys

import test_lock

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = "docs/00-project/test-unlocks.yaml"
KEYS = ("feature", "files", "reason", "approved_by", "approved_on")
ASK = 'uv run python tools/lock_release.py ask --feature {} --file <試験のファイル> --reason "<理由>"'
RULE = "確定した試験を外せるのは人だけで、数えるのは main に入った承認の記録だけ"
PRINT = re.compile(r"[0-9a-f]{64}")
EMPTY = re.compile(r"[\W_]*|tbd|todo|未定|未記入|なし|無し|理由", re.I)
# 承認者に書けない名前。build_scope の NOT_PERSON（答えた人に書けない名前）に、製品の名前と役割を足す
AI_NAME = re.compile(r"(?<![A-Za-z])AI(?![A-Za-z])|(?i:copilot|gpt|codex|gemini|\[bot\]|エージェント|人工知能)")
ROLE = re.compile(r".*(担当|担当者|責任者|承認者|管理者|リーダー|リード|オーナー|統括|発注元|受注者|開発側|客先|顧客)|p[mlo]|pmo|人|本人|人間|human|person|user|owner|admin|reviewer|approver|root", re.I)


def _s(v) -> str:
    return " ".join(str(v if v is not None else "").split())


# ---------------------------------------------------------------- 承認の記録を読む
def name_problem(name, root: pathlib.Path) -> str:
    """承認者に書けない名前なら、その理由。"""
    from build_scope import AGENTS, NOT_PERSON, plain
    if not isinstance(name, str) or not plain(name):
        return "承認した人の名前（approved_by）が無い"
    p = plain(name)
    if NOT_PERSON.fullmatch(p) or AI_NAME.search(p) or p.lower() in {x.stem for top in (root, ROOT) for x in (top / AGENTS).glob("*.md")}:
        return f"承認した人（approved_by）の「{_s(name)}」は AI の名前。承認できるのは人だけ"
    if ROLE.fullmatch(p):
        return f"承認した人（approved_by）の「{_s(name)}」は役割の名前。だれが承認したかを、人の名前か GitHub のアカウント名で書く"
    return ""


def _row_problem(r, root: pathlib.Path) -> str:
    if not isinstance(r, dict):
        return "項目の形でない"
    if set(r) != set(KEYS):
        odd, lack = [str(k) for k in r if k not in KEYS], [k for k in KEYS if k not in r]
        return "・".join([f"知らない項目 {x}" for x in odd] + [f"{x} が無い" for x in lack])
    if not isinstance(r["feature"], str) or not re.sub(r"[^\w]", "", r["feature"]):
        return "機能の名前（feature）が無い"
    f = r["files"]
    if not isinstance(f, dict) or not f or not all(isinstance(k, str) and PRINT.fullmatch(str(v)) for k, v in f.items()):
        return "外す試験（files）が「ファイル: 指紋」の組でない（lock_release.py ask が出す行を貼る）"
    if not isinstance(r["reason"], str) or EMPTY.fullmatch(r["reason"].strip()):
        return "理由（reason）が無い"
    if why := name_problem(r["approved_by"], root):
        return why
    on = r["approved_on"]
    try:
        day = on if type(on) is datetime.date else datetime.date.fromisoformat(_s(on))
    except ValueError:
        return f"承認した日（approved_on）の「{_s(on)}」が日付（YYYY-MM-DD）でない"
    if day > datetime.date.today() + datetime.timedelta(days=1):                # 1 日は、書いた人と CI の時刻帯の違い
        return f"承認した日（approved_on）の {day} が先の日付"
    return ""


def parse(text: str | None, root: pathlib.Path) -> tuple[list[dict], list[str]]:
    """(効く行, 形の問題)。形の誤った行は効かない。残す理由（check_levels.py の load_waivers）と同じ読み方。"""
    import source_yaml as yaml
    try:
        doc = yaml.safe_load(text or "")
    except yaml.YAMLError as e:
        return [], [f"YAML を読めない: {str(e).splitlines()[0]}"]
    if doc is None:
        return [], []
    if not isinstance(doc, dict) or set(doc) != {"unlocks"} or not isinstance(doc["unlocks"] or [], list):
        return [], ["形が違う（unlocks: の下に行を並べる）"]
    good, bad = [], []
    for i, r in enumerate(doc["unlocks"] or [], 1):
        if why := _row_problem(r, root):
            bad.append(f"承認の {i} 行目: {why}")
        else:
            good.append(r)
    return good, bad


def _show(root: pathlib.Path, rev: str, path: str) -> str | None:
    p = subprocess.run(["git", "-C", str(root), "show", f"{rev}:{path}"], capture_output=True)
    return p.stdout.decode("utf-8", "replace") if p.returncode == 0 else None


def main_ref(root: pathlib.Path) -> str | None:
    """origin の既定の枝。手元の枝の記録は数えないので、読めなければ承認は無い物とする。"""
    got = test_lock.git(root, "symbolic-ref", "--short", "refs/remotes/origin/HEAD").stdout.strip()
    return next((r for r in (got, "origin/main") if r and test_lock.git(root, "rev-parse", "-q", "--verify", f"{r}^{{commit}}").returncode == 0), None)


def approvals(root: pathlib.Path, ref: str) -> list[dict]:
    """ref（main）にある、形の正しい承認。"""
    return parse(_show(root, ref, FILE), root)[0]


def working(root: pathlib.Path) -> tuple[list[dict], list[str]]:
    """作業の木にある記録と、形の問題。"""
    p = root / FILE
    return parse(p.read_text(encoding="utf-8", errors="replace") if p.is_file() else None, root)


# ---------------------------------------------------------------- 照らす
def covers(root: pathlib.Path, rows: list[dict], name: str, path: str, sha: str) -> bool:
    """一覧 name の path（指紋 sha）を外す承認があるか。"""
    return any(test_lock.path_of(root, r["feature"]).stem == name and r["files"].get(path) == sha for r in rows)


def unapproved(root: pathlib.Path, rows: list[dict], name: str, gone: dict[str, str]) -> dict[str, str]:
    return {f: sha for f, sha in gone.items() if not covers(root, rows, name, f, sha)}


def reason_of(root: pathlib.Path, rows: list[dict], name: str, left: dict[str, str]) -> str:
    """承認の無い外し方を、人が直せる文で。"""
    near = any(test_lock.path_of(root, r["feature"]).stem == name or set(r["files"]) & set(left) for r in rows)
    what = ", ".join(list(left)[:5]) + (f" ほか {len(left) - 5} 件" if len(left) > 5 else "")
    return (f"確定した試験を外した・変えた: {what}。" + ("main にある承認の記録と食い違う（機能・ファイル・指紋のどれか）" if near else "main に承認の記録が無い")
            + f"。{RULE}（{FILE}）。元に戻すか、申し出る: {ASK.format(name)}")


def locks_at(root: pathlib.Path, rev: str) -> dict[str, dict | None]:
    """rev の時点の確定の一覧。名前 → 中身（読めなければ None）。"""
    p = test_lock.git(root, "ls-tree", "-z", "--name-only", rev, "--", f"{test_lock.LOCKS}/")
    out: dict[str, dict | None] = {}
    for f in p.stdout.split("\0") if p.returncode == 0 else []:
        if f.endswith(".json"):
            try:
                d = json.loads(_show(root, rev, f) or "")
                files = d.get("files", {})
                out[pathlib.PurePosixPath(f).stem] = d if isinstance(files, dict) else None
            except (ValueError, AttributeError):
                out[pathlib.PurePosixPath(f).stem] = None
    return out


def _holds(d: dict | None, path: str, sha: str | None = None) -> bool:
    return bool(d) and not d.get("unlocked") and path in d.get("files", {}) and sha in (None, d["files"][path])


def _revised(root: pathlib.Path, old: dict, new: dict | None) -> bool:
    """仕様の改訂で解いた・確定し直した跡か。"""
    if not new:
        return False
    mark = new.get("unlocked")
    spec = mark.get("spec") if isinstance(mark, dict) else None if mark else new.get("spec")
    return test_lock.spec_revised(root, old.get("spec"), spec)


def _synced(root: pathlib.Path, rev: str, path: str, sha: str | None) -> bool:
    """汎用版の同期が書き換え、同じコミットの同期の記録に同じ指紋がある物か。"""
    return path in test_lock.SYNCED and bool(sha) and bool(re.search(rf"^\s*{re.escape(path)}:\s*['\"]?{sha}\b", _show(root, rev, ".harness/lock.yaml") or "", re.M))


def history(root: pathlib.Path, commits: list[tuple[int, str]], base: str) -> tuple[list[tuple[str, str]], list[tuple[int, str, set[str]]]]:
    """確定の一覧を変えたコミット [(何番目, sha)]（古い順）ごとに、確定から外した物を見る。返すのは (承認の無い外し方 [(sha, 中身)], 人の承認で外した物 [(何番目, 一覧, ファイル)])。
    後のコミットで元の一覧に同じ指紋で戻っていれば言わない（送った履歴は書き換えられないので、戻した後まで止めない）。
    マージのコミット（何番目は -1）も、1 つ目の親と比べて見る。比べる元の一覧と同じになった分は、main から取り込んだ物なので言わない。"""
    rows, head, main = approvals(root, base), locks_at(root, "HEAD"), locks_at(root, base)
    errors, free = [], []
    merges = [(-1, m) for m in test_lock.git(root, "rev-list", "--reverse", "--merges", f"{base}..HEAD").stdout.split()
              if test_lock.git(root, "diff", "--quiet", f"{m}^", m, "--", test_lock.LOCKS).returncode]
    for i, sha in commits + merges:
        was, now = locks_at(root, f"{sha}^"), locks_at(root, sha)
        for name, old in was.items():
            if old is None or now.get(name) == old:
                continue
            new, held = now.get(name), old.get("files", {})
            if _revised(root, old, new):
                continue
            gone = {f: s for f, s in held.items() if not _holds(new, f, s)
                    and not (new and not new.get("unlocked") and _synced(root, sha, f, new["files"].get(f)))}
            if i < 0 and main.get(name):
                gone = {f: s for f, s in gone.items() if not new or new["files"].get(f) != main[name].get("files", {}).get(f)}
            if old.get("unlocked") and new and new.get("unlocked"):
                continue                                              # 前のコミットで解いた物。そこで見ている
            left = unapproved(root, rows, name, {f: s for f, s in gone.items() if not _holds(head.get(name), f, s)})
            if left:
                errors.append((sha, f"確定の一覧 {name} で、" + reason_of(root, rows, name, left)))
            if i >= 0 and (ok := set(gone) - set(unapproved(root, rows, name, gone))):
                free.append((i, name, ok))
    return errors, free


def still_free(root: pathlib.Path, free: list[tuple[int, str, set[str]]], i: int, rev: str) -> list[str]:
    """i 番目のコミットより前に外し、rev の時点でどの一覧にも無い試験（もう無いファイルは除く）。"""
    out = {f for j, _, files in free if j < i for f in files if (root / f).is_file()}
    if out:
        held = locks_at(root, rev).values()
        out = {f for f in out if not any(_holds(d, f) for d in held)}
    return sorted(out)


def notices(root: pathlib.Path, base: str) -> list[str]:
    """base に無く、作業の木にある承認の行の知らせ（止めない）。"""
    old = approvals(root, base)
    return [f"知らせ: {FILE} に、{base} に無い承認の行がある（{_s(r['feature'])}・{len(r['files'])} 件・{_s(r['approved_by'])}・理由: {_s(r['reason'])}）。"
            "AI が書いた物と見分けられないので、main に入れる人が、本人が書いた行か（人が書いた物か）を確かめる。main に入るまでは効かない"
            for r in working(root)[0] if r not in old]


# ---------------------------------------------------------------- 申し出
def ask(root: pathlib.Path, feature: str, files: list[str], reason: str) -> str:
    if EMPTY.fullmatch(reason.strip()):
        raise SystemExit("申し出には理由（--reason）が要る。何が決まっていなかったか・どの期待値が誤っているかを書く")
    name = test_lock.path_of(root, feature).stem
    held = test_lock.load(root)[0].get(name)
    if held is None:
        raise SystemExit(f"確定の一覧が無い・読めない: {name}（{test_lock.LOCKS}/）")
    if lack := [f for f in files if f not in held["files"]]:
        raise SystemExit(f"確定の一覧 {name} に無い: {', '.join(lack)}")
    import source_yaml as yaml
    row = {"feature": feature, "files": {f: held["files"][f] for f in dict.fromkeys(files)}, "reason": _s(reason), "approved_by": "", "approved_on": ""}
    return "\n".join([
        f"{feature} の確定した試験 {len(row['files'])} 件を外す申し出。まだ何も外していない（{RULE}）",
        "", "人がすること: 理由を読み、よければ次の行に自分の名前と日付を書き、承認の記録に足して main に入れる",
        f"  記録: {FILE}（GitHub の画面で開いて直せる。unlocks: [] なら、全部を次の中身に替える。行があれば「- feature」から下を足す）",
        "```yaml", yaml.safe_dump({"unlocks": [row]}, allow_unicode=True, sort_keys=False, width=1000).rstrip(), "```",
        "AI がすること: 上の行を自分で記録に書かない。人がいなければ、この文を実行の記録（docs/00-project/runs/）に残し、"
        "受け箱に「聞きたいこと」を 1 行足すか、Issue にコメントして、次へ進む",
        f"main に入った後: git fetch origin の後に uv run python tools/test_lock.py unlock --feature {feature}（記録にある試験だけが外れる）→ 直す → lock し直す"])


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    ap.add_argument("command", choices=["ask"])
    ap.add_argument("--feature", required=True)
    ap.add_argument("--file", action="append", required=True)
    ap.add_argument("--reason", required=True)
    a = ap.parse_args(argv)
    print(ask(a.root.resolve(), a.feature, a.file, a.reason))
    return 0


if __name__ == "__main__":
    sys.exit(main())
