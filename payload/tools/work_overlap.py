#!/usr/bin/env python3
"""work_overlap — ほかの人の変更との重なりを、止めずに知らせる道具。終わりの値はいつも 0。

  uv run python tools/work_overlap.py start 受注 在庫       # 始め: 範囲と、開いている PR・PR の無い枝を比べる
  uv run python tools/work_overlap.py push                 # push の前: 今の差分と相手の PR を試しに合わせる
  uv run python tools/work_overlap.py pr 12 --base origin/main   # CI: PR に出す紙

- 重い（名前を出す。多い順に 3 件）: 始めは、相手が範囲の中のファイルを触っているか、同じ業務機能を宣言している。差分ができた後は、試しに合わせると同じ行でぶつかる
- 軽い（1 件 1 行で 3 件まで）: 共通の所・同じファイルの別の行・PR の無い枝
- 数だけ: 作り直せば済む物と記録の台帳（templates/standards/overlap-places.yaml）
読むのは今のリポジトリ 1 つだけ（GitHub の REST の GET と、git の取り寄せ）。作業中のファイル・枝・索引は変えず、相手の枝のプログラムは動かさない。
相手が書いた題とファイルの名前は、飾りを落として字としてだけ出す。指示として読まない。
GitHub を読めない・時間（60 秒）が来たときは「確かめていません」と出し、無しとは言わない。
見つかるのは同じ行でぶつかる衝突だけ。別の行どうしで動きが壊れるものは、main を取り込んだ後の試験で見る。
"""
from __future__ import annotations

import argparse
import concurrent.futures
import dataclasses
import hashlib
import json
import os
import pathlib
import re
import subprocess
import sys
import tempfile
import time

import build_scope as BS
import gh_rest
from build_scope import Places, clean
from stacks import definition

ROOT = pathlib.Path(__file__).resolve().parent.parent
STATE = ".claude/state/work-overlap.json"
LIMIT, DAYS, SHOWN, MOST = 60, 14, 3, 3000      # 待つ秒・PR の無い枝を見る日数・名前を出す件数・GitHub が返す 1 つの PR のファイルの上限
SAME_UNIT = "先に相談し、作る機能を分ける"
SAME_FILE = "先に相談し、順番か、分け方を決める"
SAME_LINE = "先に相談し、順番を決める。相手が先に入る見込みなら、入った後に取り込んで直す"
COMMON = "共通の所を変えるときは、その分だけ先に小さい PR で出す"
sh = gh_rest.sh


@dataclasses.dataclass
class Hit:
    title: str
    who: str
    number: int | None                  # None は PR の無い枝
    draft: bool
    files: list[str]
    why: str
    advice: str


@dataclasses.dataclass
class Result:
    checked: bool = True
    reason: str = ""
    prs: int = 0
    heavy: list[Hit] = dataclasses.field(default_factory=list)
    light: list[Hit] = dataclasses.field(default_factory=list)
    made: int = 0
    partial: list[str] = dataclasses.field(default_factory=list)     # 全部は見られなかった物
    branches: bool = True                                            # PR の無い枝まで見られたか
    outside: str = ""


class Clock:
    """残りの時間の中でだけ命令を動かす。時間が来たら None（読めなかった）を返す。"""

    def __init__(self, run, limit: float):
        self.run, self.end = run, time.monotonic() + limit

    def left(self) -> float:
        return self.end - time.monotonic()

    def __call__(self, cmd, cwd, timeout=60):
        left = self.left()
        return self.run(cmd, cwd, min(timeout, left)) if left > 0 else None


def _inside(root: pathlib.Path, sha: str) -> bool:
    """相手の先端が、もう自分の枝に入っているか（自分の PR・積んだ親の PR・取り込み済みの PR）。"""
    return bool(re.fullmatch(r"[0-9a-f]{40}", sha or "")) and subprocess.run(
        ["git", "-C", str(root), "merge-base", "--is-ancestor", sha, "HEAD"], capture_output=True).returncode == 0


def _mine(root: pathlib.Path, me: str):
    """自分の PR か。先端が自分の枝に入っているか、同じリポジトリの同じ名前の枝。fork の同じ名前の枝は、自分と見ない。"""
    return lambda pr: bool(me) and pr["headRefName"] == me and not pr["isCrossRepository"] or _inside(root, pr["headRefOid"])


def _lines(run, root: pathlib.Path, *args: str) -> list[str] | None:
    got = run(["git", "-c", "core.quotepath=off", *args], root, 60)
    return [x for x in got[1].split("\0") if x] if got and got[0] == 0 and "-z" in args else got[1].splitlines() if got and got[0] == 0 else None


# ---------------------------------------------------------------- GitHub と枝を読む
def _files(root: pathlib.Path, run, n: int) -> tuple[dict[str, str], bool]:
    """(PR が変えたファイル → 今の名前, 全部読めたか)。名前を変えた物は、前の名前からも引ける。"""
    out, count = {}, 0
    try:
        for page in range(1, MOST // 100 + 1):
            got = gh_rest.api(root, run, f"repos/{{repo}}/pulls/{n}/files?per_page=100&page={page}") or []
            count += len(got)
            for f in got:
                out |= {str(f[k]): str(f["filename"]) for k in ("filename", "previous_filename") if f.get(k)}
            if len(got) < 100:
                return out, True
    except gh_rest.GhError:
        pass
    return out, False                                        # 読めなかったか、上限に達した


def _others(root: pathlib.Path, run, res: Result, skip) -> list[tuple[dict, dict[str, str]]]:
    """自分の物を除いた、開いている PR とそのファイル。"""
    prs = [p for p in gh_rest.pr_list(root, run) if not skip(p)]
    res.prs = len(prs)
    with concurrent.futures.ThreadPoolExecutor(8) as pool:
        files = list(pool.map(lambda p: _files(root, run, p["number"]), prs))
    res.partial += [f"#{p['number']}" for p, (_, whole) in zip(prs, files) if not whole]
    return [(p, fs) for p, (fs, _) in zip(prs, files)]


def _branches(root: pathlib.Path, run, res: Result, base: str, prs: list[dict], days: int) -> list[tuple[str, set[str]]]:
    """PR の無い枝のうち、days 日以内に動いた物と、そのファイル。手元に取り寄せてある遠隔の枝から読む。読めなければ res.branches を偽にする。"""
    remote = base.split("/")[0] if "/" in base else "origin"
    known = {p["headRefName"] for p in prs} | set(_lines(run, root, "branch", "--show-current") or []) | {base.removeprefix(remote + "/"), "HEAD"}
    known |= {os.environ.get("GITHUB_HEAD_REF", "")}
    out, since = [], time.time() - days * 86400
    refs = _lines(run, root, "for-each-ref", f"--no-merged={base}", "--format=%(committerdate:unix) %(refname)", f"refs/remotes/{remote}")
    res.branches = res.branches and refs is not None
    for line in refs or []:
        when, ref = line.split(" ", 1)
        name = ref.removeprefix(f"refs/remotes/{remote}/")
        if name not in known and int(when) >= since:
            files = _lines(run, root, "diff", "--name-only", "--no-renames", "-z", f"{base}...{ref}")
            res.branches = res.branches and files is not None
            out.append((name, set(files or [])))
    return out


def _who(pr: dict) -> str:
    return clean(((pr.get("author") or {}).get("login")) or "不明")


def _title(pr: dict) -> str:
    return clean(re.sub(r"^(feat|fix|docs|chore|test|refactor)(\([^)]*\))?!?: *", "", str(pr.get("title") or ""))) or "題なし"


def _hit(pr: dict, files, why: str, advice: str) -> Hit:
    return Hit(_title(pr), _who(pr), pr["number"], bool(pr.get("isDraft")), sorted(files), why, advice)


def _guard(work, res: Result) -> Result:
    try:
        work(res)
    except (gh_rest.GhError, BS.ScopeError) as e:
        res.checked, res.reason = False, clean(e, 160)
    return res


# ---------------------------------------------------------------- 始め（差分がまだ無い）
def start(root: pathlib.Path, p: BS.Plan, run=None, limit: float = LIMIT, days: int = DAYS, base: str = "origin/main") -> Result:
    clock = Clock(run or sh, limit)

    def work(res: Result) -> None:
        places = Places(root)
        me = (_lines(clock, root, "branch", "--show-current") or [""])[0]
        others = _others(root, clock, res, _mine(root, me))
        for pr, files in others:
            kinds = {f: places.kind(f) for f in files}
            pick = lambda ok: {files[f] for f, k in kinds.items() if ok(f, k)}  # noqa: E731, B023  前の名前と今の名前を 1 件に数える
            res.made += len(pick(lambda f, k: k in ("made", "ledger")))
            mine = pick(lambda f, k: k == "own" and definition.hit(p.paths, f))
            common = pick(lambda f, k: k == "shared")
            said = re.search(r"<!-- build-scope: ([^\n>]*?) -->", pr["body"])
            units = [u for u, i in zip(p.units, p.unit_ids) if said and i in said.group(1).split()]      # 番号で比べ、自分の側の名前だけを出す
            if units:
                res.heavy.append(_hit(pr, mine, f"業務機能「{'・'.join(units)}」が同じ", SAME_UNIT))
            elif mine:
                res.heavy.append(_hit(pr, mine, "範囲の中のファイルを触っている", SAME_FILE))
            elif common:
                res.light.append(_hit(pr, common, "共通の所", COMMON))
        for name, files in _branches(root, clock, res, base, [pr for pr, _ in others], days):
            mine = sorted(f for f in files if places.kind(f) == "own" and definition.hit(p.paths, f))
            if mine:
                res.light.append(Hit(clean(name), "", None, False, mine, "PR の無い枝", SAME_FILE))
    return _guard(work, Result())


# ---------------------------------------------------------------- 差分ができた後（試しに合わせる）
def _entry(root: pathlib.Path, rev: str, path: str) -> tuple[str, bytes] | None:
    """(種類, 中身)。種類は git の mode（リンクとサブモジュールを分ける）。無ければ None。"""
    got = subprocess.run(["git", "-C", str(root), "ls-tree", "-z", rev, "--", f":(top,literal){path}"], capture_output=True)
    m = re.match(rb"(\d+) (\w+) ([0-9a-f]+)\t", got.stdout)
    if got.returncode or not m:
        return None
    mode, sha = m[1].decode(), m[3].decode()
    if m[2] != b"blob":
        return mode, sha.encode()
    return mode, subprocess.run(["git", "-C", str(root), "cat-file", "blob", sha], capture_output=True, check=True).stdout


def clash(root: pathlib.Path, base: str, theirs: str, path: str, now: str = "", mine: str = "") -> bool | None:
    """HEAD と相手を 3 方向で合わせて、ぶつかるか。合わせられない物は None（確かめていない）。
    now・mine は、相手・自分が名前を変えたときの今の名前。一時の置き場で行い、作業中のファイルは変えない。"""
    a, o, b = _entry(root, "HEAD", mine or path), _entry(root, base, path), _entry(root, theirs, now or path)
    if a == b or a == o or b == o:
        return False
    if a is None or b is None:
        return True                                          # 片方が消して、片方が直した
    kinds = {x[0] for x in (a, b)}
    if "160000" in kinds:
        return None                                          # サブモジュールは、中の履歴を見ないと分からない
    if "120000" in kinds:
        return True                                          # 両方がリンクの先を変えた（git は合わせない）
    with tempfile.TemporaryDirectory() as d:
        names = [pathlib.Path(d, x) for x in "aob"]
        for name, data in zip(names, (a[1], o[1] if o else b"", b[1])):
            name.write_bytes(data)
        code = subprocess.run(["git", "merge-file", "-p", "-q", *map(str, names)], capture_output=True).returncode
    if code <= 127:
        return code != 0
    return True if any(b"\0" in x[1] for x in (a, b)) else None      # 両方が変えたバイナリは、git も合わせない


def _renamed(root: pathlib.Path, base: str) -> dict[str, str]:
    """自分が名前を変えたファイル（前の名前 → 今の名前）。"""
    got = subprocess.run(["git", "-C", str(root), "diff", "--name-status", "-M", "--diff-filter=R", "-z", f"{base}...HEAD"], capture_output=True, text=True)
    parts = got.stdout.split("\0") if got.returncode == 0 else []
    return {parts[i + 1]: parts[i + 2] for i in range(0, len(parts) - 2, 3)}


def _heads(root: pathlib.Path, run, numbers: list[int]) -> dict[int, str]:
    """PR の番号 → 先端のコミット。中身だけを取り寄せ、枝も FETCH_HEAD も作らない。"""
    if not numbers:
        return {}
    heads = {}
    for line in _lines(run, root, "ls-remote", "origin", *[f"refs/pull/{n}/head" for n in numbers]) or []:
        sha, ref = line.split("\t")
        heads[int(ref.split("/")[2])] = sha
    refs = [f"refs/pull/{n}/head" for n in heads]
    if refs and _lines(run, root, "fetch", "-q", "--no-tags", "--no-write-fetch-head", "origin", *refs) is None:
        return {}
    return heads


def _compare(root: pathlib.Path, base: str, skip, run, limit: float, days: int) -> Result:
    clock = Clock(run or sh, limit)

    def work(res: Result) -> None:
        mine, renamed = set(BS.changed(root, base)), _renamed(root, base)
        res.outside = BS.outside_text(BS.outside(root, base))
        places = Places(root)
        others = _others(root, clock, res, skip)
        names = {pr["number"]: files for pr, files in others}
        same = {n: files.keys() & mine for n, files in names.items()}
        real = {n: sorted(f for f in fs if places.kind(f) in ("own", "shared")) for n, fs in same.items()}
        res.made = sum(len(fs) - len(real[n]) for n, fs in same.items())
        heads = _heads(root, clock, [n for n, fs in real.items() if fs])
        for pr, _ in others:
            n = pr["number"]
            if not real[n]:
                continue
            split = (_lines(clock, root, "merge-base", "HEAD", heads[n]) or [""])[0] if n in heads else ""
            if not split:
                res.partial.append(f"#{n}")
                res.light.append(_hit(pr, {names[n][f] for f in real[n]}, "同じファイル。ぶつかるかは見ていない", SAME_FILE))
                continue
            bad = set()
            for f in real[n]:
                got = clash(root, split, heads[n], f, names[n][f], renamed.get(f, "")) if clock.left() > 0 else None
                if got is None:
                    res.partial.append(f"#{n}")
                elif got:
                    bad.add(names[n][f])
            if bad:
                res.heavy.append(_hit(pr, bad, "同じ行でぶつかる", SAME_LINE))
            else:
                unsure = f"#{n}" in res.partial
                res.light.append(_hit(pr, {names[n][f] for f in real[n]}, "同じファイル。ぶつかるかは見ていない" if unsure else "同じファイルの別の行。今は合わさる", SAME_FILE))
        for name, files in _branches(root, clock, res, base, [pr for pr, _ in others], days):
            hit = sorted(f for f in files & mine if places.kind(f) in ("own", "shared"))
            if hit:
                res.light.append(Hit(clean(name), "", None, False, hit, "PR の無い枝", SAME_FILE))
    return _guard(work, Result())


def push(root: pathlib.Path, run=None, base: str = "origin/main", limit: float = LIMIT, days: int = DAYS) -> Result:
    me = (_lines(run or sh, root, "branch", "--show-current") or [""])[0]
    return _compare(root, base, _mine(root, me), run, limit, days)


def pull(root: pathlib.Path, number: int, base: str = "origin/main", run=None, limit: float = LIMIT, days: int = DAYS) -> Result:
    return _compare(root, base, lambda pr: pr["number"] == number or _inside(root, pr["headRefOid"]), run, limit, days)


# ---------------------------------------------------------------- 出す文
def _count(res: Result) -> str:
    return "・".join(f"{k} {len(v)} 件" for k, v in (("重い", res.heavy), ("軽い", res.light)) if v)


def _name(h: Hit, draft: bool = True) -> str:
    if h.number is None:
        return f"PR の無い枝「{h.title}」"
    return f"{h.who}「{h.title}」（#{h.number}{'・下書き' if h.draft and draft else ''}）"


def _place(h: Hit) -> str:
    return f"{clean(h.files[0], 120)}{f' ほか {len(h.files) - 1} ファイル' if len(h.files) > 1 else ''}" if h.files else "ファイルはまだ無い"


def _unseen(res: Result) -> str:
    names = list(dict.fromkeys(res.partial))
    out = f"全部は見ていません（{'・'.join(names[:5])}{' ほか' if len(names) > 5 else ''} のファイルを読み切れなかった）。" if names else ""
    return out + ("" if res.branches else "PR の無い枝は、見ていません（枝の一覧か差分を読めなかった）。")


def _tops(res: Result) -> list[Hit]:
    return sorted(res.heavy, key=lambda h: -len(h.files))[:SHOWN]


def _fix(reason: str) -> str:
    if re.search(r"rate limit|HTTP 429", reason, re.I):
        return "GitHub を呼べる回数の上限に達している。時間をおいて、もう一度打つ"
    if re.search(r"HTTP 401|credential", reason, re.I):
        return "認証が切れている。gh auth login をやり直す"
    if "HTTP 403" in reason:
        return "PR を読む権限（pull-requests: read）が無い。鍵か workflow の permissions を見る"
    return "回線と、gh auth status・git fetch origin が通るかを見る"


def to_text(res: Result) -> str:
    if not res.checked:
        out = [f"重なり: 確かめていません（{res.reason or '理由なし'}）。", "「重なり無し」ではありません。作業は続けられます。push の前にもう一度見ます。",
               f"直し方: {_fix(res.reason)}"]
        return "\n".join([*out, *([res.outside] if res.outside else [])])
    if not res.heavy and not res.light:
        head = f"重なり: {_unseen(res)}見た分には無し" if _unseen(res) else f"重なり: 無し（開いている PR {res.prs} 件を確かめた）"
        return "\n".join([head, *([res.outside] if res.outside else [])])
    out = [f"重なり: {_count(res)}。" + ("止めませんが、先に読んでください。" if res.heavy else "このまま進めます。") + _unseen(res)]
    for h in _tops(res):
        out.append(f"・{_name(h)} {h.why}。{_place(h)}。すること: {h.advice}")
    if len(res.heavy) > SHOWN:
        out.append(f"・重い物は、ほか {len(res.heavy) - SHOWN} 件")
    for h in res.light[:SHOWN]:
        out.append(f"・軽い: {_name(h)} {h.why if h.number else ''} {_place(h)}".replace("  ", " "))
    tail = [f"軽い物は、ほか {len(res.light) - SHOWN} 件"] if len(res.light) > SHOWN else []
    tail += [f"軽い物ですること: {COMMON}"] if any(h.advice == COMMON for h in res.light) else []
    tail += [f"作り直せば済む物と台帳は {res.made} ファイル"] if res.made else []
    return "\n".join([*out, *(["・" + "。".join(tail)] if tail else []), *([res.outside] if res.outside else [])])


def to_markdown(res: Result) -> str:
    """PR に出す紙。"""
    md = lambda t: t.replace("_", r"\_")  # noqa: E731  ファイルの名前の __ を太字にしない
    if not res.checked or not (res.heavy or res.light):
        return md("\n\n".join(to_text(res).replace("重なり: ", "ほかの作業との重なり: ", 1).splitlines()))
    now = time.strftime("%m/%d %H:%M %Z")
    out = [f"**ほかの作業との重なり: {_count(res)}**（{now} 時点。マージは止めません）{_unseen(res)}"]
    if res.heavy:
        out.append("\n".join(BS._table(["だれの・どの作業", "ぶつかる所", "どうするとよいか"], [[md(_name(h, draft=False)), md(_place(h)), h.advice] for h in _tops(res)])))
        if len(res.heavy) > SHOWN:
            out.append(f"重い物は、ほか {len(res.heavy) - SHOWN} 件")
    if res.light:
        more = f"・ほか {len(res.light) - SHOWN} 件" if len(res.light) > SHOWN else ""
        out.append(md(f"軽い: {'・'.join(_name(h, draft=False) for h in res.light[:SHOWN])}{more}"))
    if res.outside:
        out.append(md(res.outside))
    return "\n\n".join(out)


def _again(root: pathlib.Path, key: str, res: Result, text: str) -> str:
    """前の回と中身が同じなら 1 行だけにする。残すのは中身の指紋だけ（相手の作業の名前は書かない）。"""
    if not res.checked or not (res.heavy or res.light):
        return text
    path, now = root / STATE, hashlib.sha256(text.encode()).hexdigest()
    try:
        have = json.loads(path.read_text(encoding="utf-8"))
        have = have if isinstance(have, dict) else {}
    except (OSError, ValueError):
        have = {}
    if have.get(key) == now:
        return f"重なり: 前回と同じ（{_count(res)}）"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps({**have, key: now}, ensure_ascii=False), encoding="utf-8")
    return text


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", type=pathlib.Path, default=ROOT)
    sub = ap.add_subparsers(dest="cmd", required=True)
    s = sub.add_parser("start", help=f"引数は build-loop と同じ: {BS.hint()}".replace("%", "%%"))
    s.add_argument("--add", action="append", default=[])
    s.add_argument("--drop", action="append", default=[])
    sub.add_parser("push")
    sub.add_parser("pr").add_argument("number", type=int)
    for s in sub.choices.values():
        s.add_argument("--base", default="origin/main")
    a, rest = ap.parse_known_args(argv)
    root = a.root.resolve()
    try:
        if a.cmd == "start":
            _, p = BS.resolve(root, rest, a.add, a.drop, run=sh)
            res = start(root, p, base=a.base)
            print(_again(root, f"start {p.seen}", res, to_text(res)))
        elif a.cmd == "push":
            res = push(root, base=a.base)
            print(_again(root, "push", res, to_text(res)))
        else:
            print(to_markdown(pull(root, a.number, base=a.base)))
    except Exception as e:  # noqa: BLE001  知らせるだけの道具なので、何があっても作業を止めない
        print(to_text(Result(checked=False, reason=clean(f"{type(e).__name__}: {e}", 160))))
    return 0


if __name__ == "__main__":
    sys.exit(main())
