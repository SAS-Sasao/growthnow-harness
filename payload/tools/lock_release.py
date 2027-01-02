#!/usr/bin/env python3
"""lock_release — 確定した試験を外す承認の記録（docs/00-project/test-unlocks.yaml）を読み、外した物と照らす。

決まり: 確定した試験を外せるのは人だけで、AI は理由を書いて申し出るだけ。外してよいのは次の 2 つだけ。
  - 仕様の改訂を人が凍結した（新しい spec/vN で specs/ が変わった）→ test_lock.py unlock が一覧を解く
  - 人が承認の記録を書き、main に入れた → test_lock.py unlock が、記録にある試験だけを一覧から外す

  uv run python tools/lock_release.py ask --feature <名前> --file <試験> [--file …] --reason "<理由>"
      申し出の文と、人が記録に貼る行を出す。何も書き換えない

数えるのは main に入った記録だけにする。作業の枝にある記録は、AI が自分で書いた物と見分けられない。
記録の行は、外す試験の指紋（確定した時の中身）を持つ。確定し直した後の試験には、前の承認は効かない。
一覧も手で書き換えられるファイルなので、中の値（特に、どの版で確定したかの spec の欄）を信じて「外してよい」と決めない。
確定した時の版は、main の一覧と、コミットの履歴と、版の印（spec/vN のタグ）から求め直す（locked_at）。
同じ読み方を、道具（test_lock.py unlock）・順の検査（loop_check.py の DL9）・PR の検査（test_lock.py check --base）が使う。
見分けられない物: 人の会話の中で AI が人の名前を書き、人がそのまま main に入れた記録。だれが書いたかは、main に入れる人が確かめる。
"""
from __future__ import annotations

import argparse
import datetime
import functools
import hashlib
import json
import pathlib
import re
import shlex
import subprocess
import sys

import person_name
import test_lock

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = "docs/00-project/test-unlocks.yaml"
KEYS = ("feature", "files", "reason", "approved_by", "approved_on")
ASK = 'uv run python tools/lock_release.py ask --feature {} --file <試験のファイル> --reason "<理由>"'
RULE = "確定した試験を外せるのは人だけで、数えるのは main に入った承認の記録だけ"
PRINT = re.compile(r"[0-9a-f]{64}")
EMPTY = re.compile(r"[\W_]*|tbd|todo|未定|未記入|なし|無し|理由", re.I)
TAG = re.compile(r"spec/v(\d+(?:\.\d+)*)")
SHA = re.compile(r"[0-9a-f]{40}|[0-9a-f]{64}")
NAMES = 30                                        # 知らせに名前を出す試験の数


def quoted(word: str) -> str:
    """表示する命令の中の名前。空白や記号が入る時だけ、引用符で包む。"""
    return shlex.quote(word) if re.search(r"[^\w./@%+=:,-]", word) else word


def _s(v) -> str:
    return " ".join(str(v if v is not None else "").split())


# ---------------------------------------------------------------- 承認の記録を読む
def name_problem(name, root: pathlib.Path) -> str:
    """承認者に書けない名前なら、その理由。"""
    if not isinstance(name, str) or not _s(name):
        return "承認した人の名前（approved_by）が無い"
    why = person_name.problem(name, root, ROOT)
    return f"承認した人（approved_by）の「{_s(name)}」は、人の名前ではない（{why}）。承認した人の名前か GitHub のアカウント名を書く" if why else ""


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
            + f"。{RULE}（{FILE}）。元に戻すか、申し出る: {ASK.format(quoted(name))}")


@functools.lru_cache(maxsize=512)
def _tree(root: pathlib.Path, tree: str) -> dict[str, dict | None]:
    out: dict[str, dict | None] = {}
    for f in test_lock.git(root, "ls-tree", "-z", "--name-only", tree).stdout.split("\0"):
        if f.endswith(".json"):
            try:
                d = json.loads(_show(root, tree, f) or "")
                out[f[:-5]] = d if isinstance(d.get("files"), dict) else None
            except (ValueError, AttributeError):
                out[f[:-5]] = None
    return out


def locks_at(root: pathlib.Path, rev: str) -> dict[str, dict | None]:
    """rev の時点の確定の一覧。名前 → 中身（読めなければ None）。"""
    tree = (_tree_id if SHA.fullmatch(rev) else _tree_id.__wrapped__)(root, rev)
    return _tree(root, tree) if tree else {}


@functools.lru_cache(maxsize=None)
def _tree_id(root: pathlib.Path, rev: str) -> str:
    """一覧の置き場の中身の番号。コミットの番号で聞く時だけ覚えておく（HEAD や枝の名前は、動くので覚えない）。"""
    return test_lock.git(root, "rev-parse", "-q", "--verify", f"{rev}:{test_lock.LOCKS}").stdout.strip()


def _holds(d: dict | None, path: str, sha: str | None = None) -> bool:
    return bool(d) and not d.get("unlocked") and path in d.get("files", {}) and sha in (None, d["files"][path])


# ---------------------------------------------------------------- 確定した時の版を求め直す
def rank(v) -> tuple[int, ...]:
    """版の新しさ。版の名前でなければ、どの版よりも古い物とする。"""
    m = TAG.fullmatch(v) if isinstance(v, str) else None
    return tuple(map(int, m[1].split("."))) if m else ()


def claimed(d: dict | None) -> str | None:
    """一覧が言う、確定した時の版。手で書けるので、これだけで外してよいとは決めない。"""
    return (d or {}).get("spec")


def marked(d: dict) -> str | None:
    """解いた印が言う版。"""
    return d["unlocked"].get("spec") if isinstance(d.get("unlocked"), dict) else None


def newest(root: pathlib.Path, rev: str) -> str | None:
    """rev からたどれる、いちばん新しい凍結の版。"""
    return max(test_lock.git(root, "tag", "--merged", rev, "--list", "spec/v*").stdout.split(), key=rank, default=None)


def _fork(root: pathlib.Path, base: str | None, rev: str) -> str:
    """base（main）のうち、rev の枝が取り込んだ所まで。"""
    return test_lock.git(root, "merge-base", base, rev).stdout.strip() if base else ""


def _gains(new: dict, olds: list[dict | None]) -> bool:
    """一覧に、前に無かった指紋があるか（汎用版の同期が書き換える分は、確定し直したのではないので数えない）。"""
    return any(f not in test_lock.SYNCED and not any(old and old.get("files", {}).get(f) == sha for old in olds) for f, sha in new.get("files", {}).items())


def held_since(root: pathlib.Path, base: str | None, rev: str, name: str) -> str | None:
    """rev の時点の一覧 name を、どの版で確定したか。main の一覧の版と、枝のコミットが指紋を足した時にたどれた版の、いちばん新しい物。"""
    fork = _fork(root, base, rev)
    found = [claimed(locks_at(root, fork).get(name))] if fork else []
    for line in test_lock.git(root, "rev-list", "--full-history", "--parents", f"{fork}..{rev}" if fork else rev, "--", f"{test_lock.LOCKS}/{name}.json").stdout.splitlines():
        sha, *_ = line.split()
        parents = test_lock.git(root, "rev-parse", f"{sha}^@").stdout.split()        # rev-list は履歴を間引いた親を出す
        if new := locks_at(root, sha).get(name):
            found.append(claimed(new))
            if _gains(new, [locks_at(root, p).get(name) for p in parents]):
                found += [newest(root, p) for p in parents]
    return max(found, key=rank, default=None)


def locked_at(root: pathlib.Path, base: str | None, name: str, doc: dict) -> str | None:
    """作業の木にある一覧 doc を、どの版で確定したか。"""
    found = [claimed(doc), held_since(root, base, "HEAD", name)]
    if _gains(doc, [locks_at(root, "HEAD").get(name)]):
        found.append(newest(root, "HEAD"))
    return max(found, key=rank)


def stale(root: pathlib.Path, base: str, name: str, doc: dict) -> str:
    """この枝で変えた一覧の欄が、確定した時の事実と合わなければ、その文。"""
    if doc == locks_at(root, _fork(root, base, "HEAD")).get(name):
        return ""
    real, said, redo = locked_at(root, base, name, doc), claimed(doc), f"一覧は手で書き換えない。正しく書き直す: uv run python tools/test_lock.py lock --feature {quoted(name)}"
    if rank(said) < rank(real) or said is not None and not _tag(root, said):
        return f"確定の一覧 {name} の版の欄（spec: {_s(said) or '無し'}）が、確定した時の版（{real if rank(real) > rank(said) else '凍結の印が無い'}）と合わない。{redo}"
    feature = doc.get("feature")
    if not isinstance(feature, str) or not re.search(r"\w", feature) or test_lock.path_of(root, feature).stem != name:
        return f"確定の一覧 {name} の機能の欄（feature: {_s(feature) or '無し'}）が、ファイルの名前と合わない。{redo}"
    return ""


def _tag(root: pathlib.Path, tag) -> bool:
    if not rank(tag):
        return False
    there = lambda: test_lock.git(root, "rev-parse", "-q", "--verify", f"refs/tags/{tag}").returncode == 0  # noqa: E731
    if not there():                                                              # 浅い checkout はタグを持たない
        test_lock.git(root, "fetch", "-q", "--no-tags", "--depth=1", "origin", f"+refs/tags/{tag}:refs/tags/{tag}")
    return there()


def _features(root: pathlib.Path, rev: str, name: str) -> bool:
    """rev の仕様に、一覧 name の機能の .feature があるか。"""
    import lock_scope
    files = test_lock.git(root, "ls-tree", "-r", "-z", "--name-only", rev, "--", f"{lock_scope.FEATURES}/").stdout.split("\0")
    return bool(lock_scope.features_of(root, name, [f[len(lock_scope.FEATURES) + 1:-len(".feature")] for f in files if f.endswith(".feature")]))


def _revised(root: pathlib.Path, real: str | None, new: dict | None) -> bool:
    """仕様の改訂で解いた・確定し直した跡か。real は、前の一覧を確定した時の版（求め直した物）。"""
    return bool(new) and test_lock.spec_revised(root, real, marked(new) if new.get("unlocked") else claimed(new))


def _retired(root: pathlib.Path, real: str | None, name: str, rev: str) -> bool:
    """人が凍結した改訂で、一覧 name の機能が仕様から無くなったか（機能をやめた・名前を変えた）。"""
    now = newest(root, rev)
    return test_lock.spec_revised(root, real, now) and _features(root, real, name) and not _features(root, now, name)


def _synced(root: pathlib.Path, rev: str, path: str, sha: str | None) -> bool:
    """汎用版の同期が書き換え、同じコミットの同期の記録に同じ指紋がある物か。"""
    return path in test_lock.SYNCED and bool(sha) and bool(re.search(rf"^\s*{re.escape(path)}:\s*['\"]?{sha}\b", _show(root, rev, ".harness/lock.yaml") or "", re.M))


def lost(root: pathlib.Path, real: str | None, name: str, gone: dict[str, str], now: dict[str, dict | None], rev: str, there) -> dict[str, str]:
    """一覧 name から外れた gone のうち、改訂で外してよい物を除く。now は今の全部の一覧、there はファイルが残っているか。"""
    if not gone or _revised(root, real, now.get(name)):
        return {}
    if now.get(name) is None and _retired(root, real, name, rev):                 # 残っている物は、ほかの一覧に移っていれば外れていない
        return {f: s for f, s in gone.items() if there(f) and not any(_holds(d, f, s) for d in now.values())}
    return gone


def history(root: pathlib.Path, commits: list[tuple[int, str]], base: str, code: list[str]) -> tuple[list[tuple[str, str]], list[tuple[int, str, set[str]]]]:
    """確定の一覧を変えたコミット [(何番目, sha)]（古い順）ごとに、確定から外した物を見る。返すのは (承認の無い外し方 [(sha, 中身)], 人の承認で外した物 [(何番目, 一覧, ファイル)])。"""
    rows = approvals(root, base)
    taken, free = removals(root, commits, base, rows)
    errors = [(sha, f"確定の一覧 {name} で、" + reason_of(root, rows, name, left)) for sha, name, left in taken]
    errors += planted(root, base, code)
    for name, doc in locks_at(root, "HEAD").items():
        if doc and (why := stale(root, base, name, doc)):
            errors.append((test_lock.git(root, "log", "-1", "--format=%H", "--", f"{test_lock.LOCKS}/{name}.json").stdout.strip(), why))
    return errors, free


def planted(root: pathlib.Path, base: str, code: list[str]) -> list[tuple[str, str]]:
    """一覧に足した指紋が、そのコミットにある試験の中身と違い、その指紋が今も残る物。先に緩めた中身の指紋を書き、後から中身を合わせると、一覧どうしの比べでは見えない。
    一覧だけを先にコミットし、実装（code は範囲の実装のコミット）より前に同じ中身の試験を入れた形は言わない。"""
    head, out = locks_at(root, "HEAD"), []
    for sha in test_lock.git(root, "rev-list", "--reverse", "--full-history", f"{base}..HEAD", "--", test_lock.LOCKS).stdout.split():
        before = [locks_at(root, p) for p in test_lock.git(root, "rev-parse", f"{sha}^@").stdout.split()]
        for name, doc in locks_at(root, sha).items():
            new = {f: s for f, s in ((doc or {}).get("files") or {}).items() if _holds(head.get(name), f, s) and not any(s == ((b.get(name) or {}).get("files") or {}).get(f) for b in before)}
            if bad := [f for f, s in new.items() if _print_at(root, sha, f) not in (s, None) and not _landed(root, base, sha, f, s, code)]:
                out.append((sha, f"確定の一覧 {name} に、このコミットにある試験の中身と違う指紋を書いた: {names(bad)}。{_rebuild(root, name)}"))
    return out


def _landed(root: pathlib.Path, base: str, sha: str, path: str, want: str, code: list[str]) -> bool:
    """sha が一覧に先に書いた指紋の中身が、その後、実装のコミットより前に入ったか。前にあった試験を消してから書いた形は、入ったと見ない。"""
    lines = lambda *args: test_lock.git(root, "rev-list", *args).stdout.split()  # noqa: E731
    if not _print_at(root, sha, path) and lines("-1", "--full-history", sha, "--", path):
        return False
    later = lines("--reverse", "--topo-order", "--full-history", "--ancestry-path", f"{sha}..HEAD", f"^{base}", "--", path)
    came = next((c for c in later if _print_at(root, c, path) == want), None)
    return bool(came) and not set(code) - set(lines(f"{sha}^@")) - set(lines("--ancestry-path", f"{came}..HEAD"))


def _rebuild(root: pathlib.Path, name: str) -> str:
    """指紋の食い違いから進む手順。コミットの並びの食い違いなので、後のコミットでは直せない。"""
    now = test_lock.git(root, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    now = quoted(now) if now not in ("", "HEAD") else "<今の枝>"
    return ("試験と一覧は同じコミットに入れる（指紋は手で書かない）。この枝の上では直せないので、main から枝を作り直し、赤を見直す: "
            f"git switch -c {now}-2 origin/main → git checkout {now} -- tests（実装の隣に置いた試験は、そのファイルも）→ uv run python tools/red_check.py <試験> --trailer で赤を見て"
            f"「test: 赤 …」で commit → uv run python tools/test_lock.py lock --feature {quoted(name)} の一覧を commit → git checkout {now} -- . で残りを戻し「feat: 緑 UT-…」で commit")


def _print_at(root: pathlib.Path, rev: str, path: str) -> str | None:
    """rev にあるファイルの指紋（test_lock.digest と同じ決まり）。無ければ空。大きいファイルの置き換え（LFS）は読めないので None。"""
    p = subprocess.run(["git", "-C", str(root), "cat-file", "blob", f"{rev}:{path}"], capture_output=True)
    if p.returncode != 0:
        return ""
    return None if p.stdout.startswith(b"version https://git-lfs") else hashlib.sha256(p.stdout.replace(b"\r\n", b"\n")).hexdigest()


def removals(root: pathlib.Path, commits: list[tuple[int, str]], base: str, rows: list[dict]) -> tuple[list[tuple[str, str, dict[str, str]]], list[tuple[int, str, set[str]]]]:
    """(承認の無い外し方 [(sha, 一覧, {ファイル: 外した指紋})], 人の承認で外した物)。
    後のコミットで元の一覧に同じ指紋で戻っていれば言わない（送った履歴は書き換えられないので、戻した後まで止めない）。
    マージのコミット（何番目は -1）は、どの親と比べても見る。ほかの親の側が先に外していた物は、その側のコミットで見ているか main の物なので、言わない。"""
    head, main = locks_at(root, "HEAD"), locks_at(root, base)
    taken, free = [], []
    merges = [(-1, m) for m in test_lock.git(root, "rev-list", "--reverse", "--merges", f"{base}..HEAD").stdout.split()]
    for i, sha in commits + merges:
        now, parents = locks_at(root, sha), test_lock.git(root, "rev-parse", f"{sha}^@").stdout.split()
        for p in parents:
            was = locks_at(root, p)
            sides = [(locks_at(root, q), locks_at(root, _fork(root, p, q))) for q in parents if q != p] if was != now else []
            for name, old in was.items():
                new = now.get(name)
                if old is None or new == old or old.get("unlocked") and new and new.get("unlocked"):
                    continue                                          # 前のコミットで解いた物は、そこで見ている
                gone = {f: s for f, s in old.get("files", {}).items() if not _holds(new, f, s)
                        and not (new and not new.get("unlocked") and _synced(root, sha, f, new["files"].get(f)))
                        and not any(not _holds(q.get(name), f, s) and _holds(mid.get(name), f, s) for q, mid in sides)
                        and not (i < 0 and new and main.get(name) and new["files"].get(f) == main[name].get("files", {}).get(f))}
                gone = lost(root, held_since(root, base, p, name), name, gone, now, sha,
                            lambda f: test_lock.git(root, "cat-file", "-e", f"{sha}:{f}").returncode == 0) if gone else {}  # noqa: B023
                left = unapproved(root, rows, name, {f: s for f, s in gone.items() if not _holds(head.get(name), f, s)})
                if left and (sha, name, left) not in taken:
                    taken.append((sha, name, left))
                if i >= 0 and (ok := set(gone) - set(unapproved(root, rows, name, gone))):
                    free.append((i, name, ok))
    return taken, free


def still_free(root: pathlib.Path, free: list[tuple[int, str, set[str]]], i: int, rev: str) -> list[str]:
    """i 番目のコミットより前に外し、rev の時点でどの一覧にも無い試験（もう無いファイルは除く）。"""
    out = {f for j, _, files in free if j < i for f in files if (root / f).is_file()}
    if out:
        held = locks_at(root, rev).values()
        out = {f for f in out if not any(_holds(d, f) for d in held)}
    return sorted(out)


def compare(root: pathlib.Path, ref: str, name: str, old: dict, new: dict | None, moved: dict[str, str]) -> tuple[str, str]:
    """PR の検査: ref（main）の一覧 old と今の一覧 new の違い moved（ファイル → 前の指紋）の、(止める文, 知らせ)。"""
    real, rows = claimed(old), approvals(root, ref)
    now = test_lock.load(root)[0]
    left = lost(root, real, name, moved, now if new else {k: d for k, d in now.items() if k != name}, "HEAD", lambda f: (root / f).is_file())
    if left:
        left = unapproved(root, rows, name, left)
        return (f"{ref} と比べて、" + reason_of(root, rows, name, left) if left else ""), ""
    return "", (f"知らせ: 確定の一覧 {name} は、仕様の改訂（{real} の後の版 {newest(root, 'HEAD') or ''}）で外れた・指紋が変わった試験が {len(moved)} 件ある: {names(moved)}。"
                "改訂に関わる試験かを、main に入れる人が差分で確かめる") if moved else ""


def names(files) -> str:
    files = list(files)
    return ", ".join(files[:NAMES]) + (f" ほか {len(files) - NAMES} 件" if len(files) > NAMES else "")


def notices(root: pathlib.Path, base: str) -> list[str]:
    """base に無く、作業の木にある承認の行の知らせ（止めない）。"""
    old = approvals(root, base)
    return [f"知らせ: {FILE} に、{base} に無い承認の行がある（{_s(r['feature'])}・{len(r['files'])} 件・{_s(r['approved_by'])}・理由: {_s(r['reason'])}）。"
            "AI が書いた物と見分けられないので、main に入れる人が、本人が書いた行か（人が書いた物か）を確かめる。main に入るまでは効かない"
            for r in working(root)[0] if r not in old]


# ---------------------------------------------------------------- 申し出
def taken_out(root: pathlib.Path, name: str) -> dict[str, list[str]]:
    """一覧 name から、承認なしにもう外れている物（ファイル → 外した指紋。古い順）。検査が照らすのは、今の指紋でなくこの指紋。"""
    base, out = main_ref(root), {}
    if not base:
        return out
    rows, now, head = approvals(root, base), test_lock.load(root)[0], locks_at(root, "HEAD").get(name)
    commits = test_lock.git(root, "rev-list", "--reverse", "--no-merges", f"{base}..HEAD", "--", test_lock.LOCKS).stdout.split()
    steps = [left for _, n, left in removals(root, [(0, c) for c in commits], base, rows)[0] if n == name]
    if head and not head.get("unlocked"):                             # まだ commit していない外し方
        gone = {f: s for f, s in head.get("files", {}).items() if not _holds(now.get(name), f, s)}
        steps.append(unapproved(root, rows, name, lost(root, held_since(root, base, "HEAD", name), name, gone, now, "HEAD", lambda f: (root / f).is_file())))
    for left in steps:
        for f, s in left.items():
            if s not in out.setdefault(f, []):
                out[f].append(s)
    return out


def ask(root: pathlib.Path, feature: str, files: list[str], reason: str) -> str:
    if EMPTY.fullmatch(reason.strip()):
        raise SystemExit("申し出には理由（--reason）が要る。何が決まっていなかったか・どの期待値が誤っているかを書く")
    name = test_lock.path_of(root, feature).stem
    held, out = (test_lock.load(root)[0].get(name) or {}).get("files", {}), taken_out(root, name)
    if not held and not out:
        raise SystemExit(f"確定の一覧が無い・読めない: {name}（{test_lock.LOCKS}/）")
    want = {f: out.get(f) or [held[f]] * (f in held) for f in dict.fromkeys(files)}
    if lack := [f for f, shas in want.items() if not shas]:
        raise SystemExit(f"確定の一覧 {name} に無い: {', '.join(lack)}")
    import source_yaml as yaml
    rows = [{"feature": feature, "files": {f: shas[k] for f, shas in want.items() if k < len(shas)}, "reason": _s(reason), "approved_by": "", "approved_on": ""}
            for k in range(max(map(len, want.values())))]             # 2 回外した物は、指紋ごとに 1 行
    return "\n".join([
        f"{feature} の確定した試験 {len(want)} 件を外す申し出。この申し出では何も変わらない（{RULE}）",
        "", "人がすること: 理由を読み、よければ次の行に自分の名前と日付を書き、承認の記録に足して main に入れる",
        f"  記録: {FILE}（GitHub の画面で開いて直せる。unlocks: [] なら、全部を次の中身に替える。行があれば「- feature」から下を足す）",
        "```yaml", yaml.safe_dump({"unlocks": rows}, allow_unicode=True, sort_keys=False, width=1000).rstrip(), "```",
        *(["もう外れている物がある。承認を待たずに直すなら、先に一覧とファイルを元に戻す（git checkout <外す前のコミット> -- <一覧> <試験>）"] if any(f in out for f in want) else []),
        "AI がすること: 上の行を自分で記録に書かない。人がいなければ、この文を実行の記録（docs/00-project/runs/）に残し、"
        "受け箱に「聞きたいこと」を 1 行足すか、Issue にコメントして、次へ進む",
        f"main に入った後: git fetch origin の後に uv run python tools/test_lock.py unlock --feature {quoted(feature)}（記録にある試験だけが外れる）→ 直す → lock し直す"])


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
