"""after_guard — 命令の後に、守る物が変わっていないかを結果で見る（hook .claude/hooks/after_bash.py の本体）。

  uv run python tools/after_guard.py check      # 今の違い（無ければ 0、あれば 1）
  uv run python tools/after_guard.py restore    # 違いを、確定した中身・承認済みの中身に戻す。変えた中身は .claude/state/tmp/after-guard/ に残る
  uv run python tools/after_guard.py accept     # 人だけ: 今の姿を正しいと認める。会話の外の端末で打つ

誰の何を止めるか: 人がいない間と担当の、うっかりと近道。命令の書き方は尽きないので、命令の文は読まず、
ファイルの指紋（中身・種類・リンク・名前の数・実行の印）と Git の記録だけで見る。
正しい変更: 確定の道具（足す・凍結の版が進んだ改訂）・同期（.harness/lock.yaml の指紋と一致）・定義の compile（作り直した物と一致）・
Git の取り込みと切り替え（取り寄せた物・前からあった物と一致）・stash にある物・守りが通した Edit と Write・実行の印を足す。
見つけた違いは、戻るか、上のどれかで説明が付くか、人が accept するまで残る。見つけただけで、正しい物にはしない。
控えは .git/growthnow-after/（消えた・壊れたら、前に見た commit から作り直して比べる）。
限り: 控えと、控えの印（.claude/state/）をそろえて作り替える動き・別の写しで書いて遠隔に送ってから取り寄せた物・枠の外（.venv・利用者の設定）は見ない。最後は PR の検査と人の承認。
案件が test_lock.py や _common.py を変えていると、同期は前の版を残す。ここでは新しい名前を求めない。
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE), str(HERE.parent / ".claude/hooks")) if p not in sys.path]
import after_bash as quick  # noqa: E402  控えの場所と stat の取り方は hook と同じ物
import test_lock as TL  # noqa: E402

RESTORE = "uv run python tools/after_guard.py restore"
ACCEPT = "uv run python tools/after_guard.py accept"
MARK = ".claude/state/after-guard.mark"            # 控えの指紋と、その時の commit。控えだけを替えても分かるように、別の所に置く
ASIDE = ".claude/state/tmp/after-guard"
TREES = (".claude/hooks", ".claude/agents", ".claude/commands", ".claude/rules", ".claude/skills", ".github", "tools", "script/gn")
DEFINITION = "docs/02-design/00-architecture/build-definition.yaml"
COMPILED = DEFINITION.replace(".yaml", ".json")
SYNC = ".harness/lock.yaml"
LOCAL, PYTEST = ".claude/settings.local.json", "pyproject.toml"                  # 守りに効く欄だけを見る
FILES = (".claude/settings.json", ".mcp.json", "CODEOWNERS", "templates/standards/lead-authority.yaml", "docs/00-project/lead-policy.yaml",
         DEFINITION, DEFINITION.replace(".yaml", ".yml"), COMPILED, SYNC)
PARENTS = (".", ".claude", ".harness", "script", "docs", "docs/00-project", TL.LOCKS, "docs/02-design", "docs/02-design/00-architecture",
           "templates", "templates/standards", "src", "tests")
SKIP = ("__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".DS_Store")
SETTINGS = ("hooks", "disableAllHooks", "env", "allowManagedHooksOnly", "sandbox")      # settings.local.json のうち、守りを弱められる欄（許可の記録は数えない）
PERMISSIONS = ("deny", "ask", "defaultMode", "disableBypassPermissionsMode")
RUN_TESTS = ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "vitest.config.*", "vitest.workspace.*", "jest.config.*")
CODE = ("after_guard.py", "test_lock.py", "own_definition.py", "id_shapes.py", "source_yaml.py")       # 控えの側に写して、次はそちらを走らせる（命令が道具を変えても、見る側は変わらない）
READS = re.compile(r"\s*git (status|diff)(?: (?:--(?:stat|short|name-only|name-status|cached|staged|porcelain)|--|(?!-)[\w./@~^-]+))*\s*")
EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
RACY = 50_000_000                                  # この時間（ナノ秒）のうちに変わった物は、stat が同じでも次に読み直す
RUNNING, WRITING = 600, 60                         # 秒。これより古い「動いている」印は数えない（命令・書き込み。ほかの守りに断られた書き込みは、印が残る）
SHOWN = 8
FETCHED = re.compile(r"fetch|pull|clone|remote")    # 遠隔の枝の記録（reflog）のうち、取り寄せた行。自分が送った行は "update by push"
RUNS = re.compile("|".join(map(fnmatch.translate, RUN_TESTS)))


def above(files) -> set[str]:
    """ファイルの上のフォルダ全部（直下は "."）。件数が多いので pathlib を使わない。"""
    out = {"."}
    for f in files:
        while (f := f.rpartition("/")[0]) and f not in out:
            out.add(f)
    return out


def blob(data: bytes, size: int = 40) -> str:
    return hashlib.new("sha1" if size == 40 else "sha256", b"blob %d\0" % len(data) + data).hexdigest()


def flat(data: bytes) -> bytes:
    """改行の変換では変わらない形（確定の一覧の指紋と同じ。中身が文でない物はそのまま）。"""
    return data if b"\0" in data[:8000] else data.replace(b"\r\n", b"\n")


def part(path: str, data: bytes) -> bytes | None:
    """守りに効く欄だけの写し。その欄が無ければ None（ファイルが無いのと同じに見る）。"""
    if path == PYTEST:
        found = re.findall(rb"(?ms)^\[tool\.pytest[^\n]*\n.*?(?=^\[|\Z)", flat(data))
        return b"".join(x.rstrip() + b"\n" for x in found) or None
    try:
        doc = json.loads(data)
        kept = {k: doc[k] for k in SETTINGS if k in doc}
        rules = {k: doc["permissions"][k] for k in PERMISSIONS if k in (doc.get("permissions") or {})}
    except (ValueError, TypeError, AttributeError):
        return b"(unreadable)"
    return json.dumps(kept | ({"permissions": rules} if rules else {}), sort_keys=True, ensure_ascii=False).encode() if kept or rules else None


class Guard:
    def __init__(self, root: str, kept: str):
        self.root, self.kept, self.began = pathlib.Path(root), pathlib.Path(kept), time.time_ns()
        self.git_dir = self.kept.parent if self.kept.parent.name != "state" else None
        self.agent, self.trees, self.bad, self.taken, self.fresh = "", {}, [], [], {}
        self.unsure = False                         # 見切れない所が残った。次も初めから見る
        self._history = self._remotes = None

    # ------------------------------------------------------------ Git
    def git(self, *args: str, data: bytes | None = None) -> bytes | None:
        if self.git_dir is None:
            return None
        env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")} | {"GIT_OPTIONAL_LOCKS": "0", "LC_ALL": "C"}
        p = subprocess.run(["git", "--no-replace-objects", "-c", "core.quotepath=false", *args], cwd=self.root, env=env, input=data, capture_output=True)
        return p.stdout if p.returncode == 0 else None

    def line(self, *args: str) -> str:
        return os.fsdecode(self.git(*args) or b"").strip()

    def tree(self, commit: str, more: tuple = ()) -> dict:
        """commit の中の、守る物（と more）の指紋。"""
        key = (commit, more)
        if key not in self.trees:
            out = {}
            where = more or (*TREES, *FILES, PYTEST, TL.LOCKS, *self.runs)
            for row in (self.git("ls-tree", "-r", "-z", commit, "--", *where) or b"").split(b"\0"):
                head, _, name = os.fsdecode(row).partition("\t")
                if name and (more or self.watched(name) or name == PYTEST):
                    mode, _, sha = head.split()
                    if name == PYTEST:
                        text = part(name, self.git("cat-file", "blob", sha) or b"")
                        if text is None:
                            continue
                        mode, sha = "part", blob(text)
                    out[name] = f"{mode} {sha}"
            self.trees[key] = out
        return self.trees[key]

    def equal(self, path: str, fp: str | None, other: str | None) -> bool:
        """今の指紋と、commit の中の指紋が同じか（改行を均す前の形でも）。"""
        if fp == other or fp is None or other is None:
            return fp == other
        if fp.split()[0] != other.split()[0] or path in (LOCAL, PYTEST):
            return False
        try:
            return blob((self.root / path).read_bytes(), len(other.split()[1])) == other.split()[1]
        except OSError:
            return False

    def remotes(self) -> list[str]:
        """取り寄せて分かった、遠隔の枝の先（commit）。自分が送って進んだ分と、手で書き換えた分は、その前の所まで戻って読む。"""
        if self._remotes is None:
            try:
                common = self.git_dir / (self.git_dir / "commondir").read_text(encoding="utf-8").strip()
            except OSError:
                common = self.git_dir
            self._remotes = []
            for row in self.line("for-each-ref", "--format=%(objectname) %(refname)", "refs/remotes").splitlines():
                sha, _, name = row.partition(" ")
                try:
                    log = (common / "logs" / name).read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:                     # 記録の無い枝（clone の直後・まとめた後）
                    self._remotes.append(sha)
                    continue
                last = next((x for x in reversed(log) if FETCHED.match(x.partition("\t")[2])), "")
                if last:
                    self._remotes.append(last.split()[1])
                elif log and not log[0].startswith("0" * 40):        # 送る前からあった枝
                    self._remotes.append(log[0].split()[0])
        return self._remotes

    def came(self, commit: str) -> bool:
        """取り寄せた commit か。"""
        return bool(self.remotes()) and self.git("rev-list", "-1", "--ignore-missing", commit, "--not", *self.remotes()) == b""

    def history(self) -> dict | None:
        """前に見た時から commit が動いていれば、{head, trusted, tips}。動いていなければ None。
        trusted は、取り寄せた物か、前に正しいと見た commit そのもの。tips は、この間に作った commit の下にある、信じてよい commit。"""
        if self._history is None:
            head, heads = self.line("rev-parse", "--verify", "-q", "HEAD"), self.was["heads"]
            self._history = {}
            merging = self.line("rev-parse", "--verify", "-q", "MERGE_HEAD")
            if head and head == self.was["head"] and merging:
                self._history = {"head": head, "trusted": False, "tips": [], "merging": merging if merging in heads or self.came(merging) else ""}
            if head and head != self.was["head"]:
                fetched = self.came(head)
                rows = [] if fetched or head in heads else self.line("rev-list", "--ignore-missing", "--boundary", head, "--not", *self.remotes(), *heads).split()
                self._history = {"head": head, "trusted": fetched or head in heads, "tips": [r[1:] for r in rows if r.startswith("-")][:20]}
        return self._history or None

    def from_git(self, path: str, fp: str | None) -> bool:
        """取り込み・枝の切り替えで変わった物か。今の commit と同じで、その中身が、取り寄せた物・前に正しいと見た物であること。"""
        h = self.history()
        if h and h.get("merging"):                  # 取り込みがほかのファイルの衝突で途中。相手の側が変えた分は、もう作業の木にある
            return self.equal(path, fp, now := self.tree(h["merging"], self.extra).get(path)) and \
                (self.tree(self.line("merge-base", h["head"], h["merging"]), self.extra).get(path)) != now
        if h is None or not self.equal(path, fp, self.tree(h["head"], self.extra).get(path)):
            return False
        if h["trusted"] or fp in self.was["seen"].get(path, []):
            return True
        for tip in h["tips"]:
            if self.equal(path, fp, now := self.tree(tip, self.extra).get(path)):
                base = self.line("merge-base", self.was["head"], tip) if self.was["head"] else ""
                if (self.tree(base, self.extra).get(path) if base else "") != now:
                    return True                     # 相手の側が変えた（自分が消した物を、相手に無いことで通さない）
        return False

    def stashed(self, path: str) -> bool:
        """正しい中身が git stash の中にあり、作業の木は commit のとおりか。"""
        if self._stash is None:
            self._stash = [t for c in self.line("stash", "list", "--format=%H").split() for t in (c, f"{c}^3")]
        head = self.line("rev-parse", "--verify", "-q", "HEAD")
        return bool(self._stash and head and self.was["snap"].get(path)) and self.equal(path, self.now.get(path), self.tree(head, self.extra).get(path)) \
            and any(self.tree(t, self.extra).get(path) == self.was["snap"].get(path) for t in self._stash)

    # ------------------------------------------------------------ 今の姿
    def watched(self, path: str) -> bool:
        names = path.split("/")
        if any(n in SKIP for n in names) or path.endswith((".pyc", ".pyo")):
            return False
        return path in FILES or path.startswith(tuple(t + "/" for t in TREES)) or path in self.runs \
            or path.startswith(TL.LOCKS + "/") and path.endswith(".json") and path.count("/") == 3

    def walk(self, top: str, keep: list[str]) -> None:
        self.dirs.append(top)
        try:
            rows = list(os.scandir(top))
        except OSError:
            return
        for e in rows:
            path = f"{top}/{e.name}"
            if e.name in SKIP or e.name.endswith((".pyc", ".pyo")):
                continue
            if e.is_dir(follow_symlinks=False):
                self.walk(path, keep)
            else:
                keep.append(path)

    def read(self, path: str) -> list | None:
        """[stat, 指紋, 確定の一覧と同じ取り方の指紋]。無ければ None。stat が前と同じなら読まない。"""
        if path in self.seen_now:
            return self.seen_now[path]
        at = quick.look(path)
        was = self.was["stat"].get(path)
        if at == (-1,):
            row = None
        elif was and tuple(was[0]) == at:
            row = was
        else:
            fresh = [0] if max(at[1], at[7] if len(at) > 7 else 0) > self.began - RACY else list(at)
            try:
                data = pathlib.Path(path).read_bytes()
                link = os.path.islink(path)
                body = os.fsencode(os.readlink(path)) if link else flat(data)
                mode = "120000" if link else "100755" if at[4] & 0o100 else "100644"
                row = [fresh, f"{mode} {blob(body, self.size)}", hashlib.sha256(data.replace(b"\r\n", b"\n")).hexdigest()]
            except OSError:
                row = [[0], "unreadable", ""]
        self.seen_now[path] = row
        return row

    def small(self, path: str) -> str | None:
        row = self.read(path)
        if row is None:
            return None
        try:
            text = part(path, pathlib.Path(path).read_bytes())
        except OSError:
            return "unreadable"
        return None if text is None else f"part {blob(text)}"

    def scan(self) -> None:
        """守る物の今の指紋（now）と、確定した試験（held: パス → 一覧の指紋）。"""
        self.dirs, files = list(PARENTS), []
        self.locks, self.broken = TL.load(self.root)
        for t in TREES:
            self.walk(t, files)
        files += [f for f in FILES if os.path.lexists(f)]
        files += [f"{TL.LOCKS}/{n}" for n in self.names(TL.LOCKS) if n.endswith(".json")]
        self.hold()
        over = above(self.held)
        self.dirs += sorted({*over, *[f"src/{n}" for n in self.names("src") if os.path.isdir(f"src/{n}")]} - set(self.dirs))
        self.runs = tuple(sorted({f"{d}/{n}".removeprefix("./") for d in self.dirs if d in over or d.startswith("src/")
                                  for n in self.names(d) if RUNS.match(n)}
                                 | {p for p in self.was["snap"] if RUNS.match(p.rpartition("/")[2])}))
        files += [f for f in self.runs if os.path.lexists(f)]
        self.now = {f: self.read(f)[1] for f in dict.fromkeys(files) if self.read(f)}
        self.now |= {f: fp for f in (LOCAL, PYTEST) if (fp := self.small(f))}
        self.extra = ()

    def names(self, folder: str) -> list[str]:
        try:
            return sorted(os.listdir(folder))
        except OSError:
            return []

    def hold(self) -> None:
        """確定した試験。一覧そのものがおかしい時は、正しかった一覧で見る。"""
        self.held = {f: sha for d in self.locks.values() if not d.get("unlocked") for f, sha in d["files"].items()}

    # ------------------------------------------------------------ 控え
    def load(self) -> None:
        empty = {"snap": {}, "head": "", "heads": [], "seen": {}, "good": {}, "odd": {}, "stat": {}, "names": [], "links": [], "flags": [],
                 "later": [], "told": [], "said": [], "undone": [], "index": [], "late": [], "code": ""}
        self.size, self.runs, self.extra, self.seen_now, self._stash = 40, (), (), {}, None
        if self.git_dir and b"objectformat = sha256" in self._config():
            self.size = 64
        mark, self.was, self.first = self._mark(), empty, True
        try:
            seal, _, body = (self.kept / "state.json").read_text(encoding="utf-8").partition("\n")
            if seal == hashlib.sha256(body.encode()).hexdigest() and mark[0] in ("", seal):
                self.was, self.first = empty | json.loads(body), False
        except (OSError, ValueError):
            pass
        self.base = mark[1]
        self.lost = self.first and bool(self.base or (self.kept / "code").exists())

    def _config(self) -> bytes:
        try:
            return (self.git_dir / "config").read_bytes()
        except OSError:
            return b""

    def _mark(self) -> list[str]:
        try:
            return [*(self.root / MARK).read_text(encoding="utf-8").split(" "), "", ""][:2]
        except (OSError, ValueError):
            return ["", ""]

    def begin(self) -> None:
        """控えが無い・使えない時。「初めて」と読んで今の姿を正しいとせず、前に見た commit（無ければ HEAD）の中身と比べる。"""
        head = self.line("rev-parse", "--verify", "-q", "HEAD")
        base = self.base if self.base and self.git("cat-file", "-e", f"{self.base}^{{commit}}") is not None else head
        w = self.was
        if not base:                                # commit が無い・Git が無い。比べる相手が無いので、今の姿から始める
            w["snap"], w["odd"] = dict(self.now), {f: r[2] if (r := self.read(f)) else "" for f in self.held}
            w["later"] = sorted(self.later())
        else:
            tree = self.tree(base)
            w["snap"] = {p: self.now[p] if self.equal(p, self.now.get(p), fp) else fp for p, fp in tree.items()}
            if LOCAL in self.now and not self.lost:
                w["snap"][LOCAL] = self.now[LOCAL]
            w["head"] = base
            w["heads"] = [base, *([] if self.lost else self.line("for-each-ref", "--format=%(objectname)", "refs/heads").split())]
            late = self.later()
            self.extra = tuple(sorted(late))
            w["later"] = sorted(set(self.tree(base, self.extra)) & late) if late else []
            self.extra = ()
            if self.came(base):      # main に入った物の食い違いは、この会話の物でない（CI が見る）
                off = tuple(f for f, sha in self.held.items() if (r := self.read(f)) and r[2] != sha)
                there = self.tree(base, off) if off else {}
                w["odd"] = {f: self.read(f)[2] for f in off if self.equal(f, self.read(f)[1], there.get(f))}
        if not self.lost:
            w["names"] = [f for f in (*self.held, *self.now) if self.twice(f)]
            w["links"] = [d for d in self.dirs if os.path.islink(d)]
            w["flags"] = self.hidden()
        w["seen"] = {p: [fp] for p, fp in w["snap"].items()}

    def twice(self, path: str) -> bool:
        at = quick.look(path)
        return len(at) == 6 and at[5] > 1

    def hidden(self) -> list[str]:
        """Git が変更を見ない印（assume-unchanged・skip-worktree）の付いた、守る物。"""
        rows = (self.git("ls-files", "-v", "-z") or b"").split(b"\0")
        found = [os.fsdecode(r[2:]) for r in rows if r[:1] not in (b"H", b"", b"M", b"C", b"R", b"K")]
        return sorted(f for f in found if f in self.held or self.watched(f))

    def later(self) -> set[str]:
        """どの一覧にも無く、確定した試験の走り方を変えるファイル。フォルダ・一覧・定義が前と同じなら、前の答えを使う。"""
        w = self.was
        facts = hashlib.sha256(repr(sorted((p, fp) for p, fp in self.now.items() if p.startswith((TL.LOCKS, "docs/02-design", "tools/")))).encode(
            "utf-8", "surrogateescape")).hexdigest()
        if w["late"] and w["late"][0] == facts and w["late"][1] == quick.total(w["late"][2]):
            self.dirs = list(dict.fromkeys([*self.dirs, *w["late"][2]]))
            return set(w["late"][3])
        out = self.find_later()
        dirs = list(dict.fromkeys(self.dirs))
        w["late"] = [] if self.unsure or self.soon(dirs) else [facts, quick.total(dirs), dirs, sorted(out)]
        return out

    def soon(self, dirs: list[str]) -> bool:
        """たった今変わったフォルダがある。時刻が同じまま、また変わり得る。"""
        return any(len(at := quick.look(d)) > 1 and at[1] > self.began - RACY for d in dirs)

    def find_later(self) -> set[str]:
        listed = {f for d in self.locks.values() for f in d["files"]}
        found: list[str] = []
        self.walk("tests", found)
        found += [n for n in TL.HOOK_NAMES if os.path.lexists(n)]
        found += [n for n in self.names(".") if n.endswith(".py") and n not in found]
        over, stems = above(self.held), {f.rpartition("/")[2][:-3] for f in self.held if f.endswith(".py")}
        out = set()
        for f in found:
            if not f.endswith(".py") or f in listed:
                continue
            d = pathlib.PurePosixPath(f)
            if f.startswith((TL.INTERNAL, TL.HARNESS_TESTS)) or any(x.startswith(".") for x in d.parts):
                continue
            if (d.parent.as_posix() in over or d.name == "__init__.py" and d.parent.name in stems) and any(TL.affects(f, t) for t in self.held):
                out.add(f)
        return out | self.control(listed)

    def control(self, listed: set[str]) -> set[str]:
        """作り方の定義のある案件で、後から足した走り方のファイル。"""
        if not self.held or not (os.path.lexists(DEFINITION) or os.path.lexists(COMPILED)):
            return set()
        try:
            from stacks import guards
            g = guards.load(self.root)
            last = re.compile("|".join(fnmatch.translate(x.rpartition("/")[2].replace("{", "[").replace("}", "]*")) for c in g.d.components
                                       for x in c.globs["control"]) or "(?!)")
            files = g.files()
            self.dirs += sorted({f.rpartition("/")[0] for f in files} - {"", *self.dirs})
            return {f for f in files if f not in listed and last.match(f.rpartition("/")[2]) and g.held(f) and any(g.affects(f, t) for t in self.held)}
        except Exception:                           # 定義が書きかけ（原本だけ直した）。定義そのものの違いは別に見る
            self.unsure = True
            return set()

    # ------------------------------------------------------------ 正しい変更か
    def lock_ok(self, path: str, old: str | None) -> bool:
        """確定の一覧の変化が、確定の道具のする形か。足すだけか、凍結した仕様の版が進んだ改訂か、同期が書き換えた分だけ。"""
        new = self.locks.get(pathlib.PurePosixPath(path).stem)
        if old is None or new is None:
            return old is None and new is not None
        was = self.old_json(path)
        if not isinstance(was, dict) or not isinstance(was.get("files"), dict):
            return True                             # 前から読めなかった一覧
        opened, spec = new.get("unlocked"), TL.latest_spec(self.root)
        last = (was.get("unlocked") or {}).get("spec") or was.get("spec")
        if opened:
            return new["files"] == was["files"] and new.get("spec") == was.get("spec") and isinstance(opened, dict) \
                and (opened == was.get("unlocked") or opened.get("spec") == spec and self.revised(was.get("spec"), spec))
        if new.get("spec") != was.get("spec") and new.get("spec") != spec:
            return False
        if self.revised(was.get("spec"), new.get("spec")):
            return True
        moved = [f for f, sha in was["files"].items() if new["files"].get(f) != sha and not TL.synced(self.root, f)]
        uts = [u for u in was.get("uts") or [] if u not in (new.get("uts") or [])]
        return not was.get("unlocked") and not moved and not uts and last == was.get("spec")

    def revised(self, old, new) -> bool:
        """凍結の版が進み、specs/ に差があるか。タグが手元に無ければ False（取り寄せに行かない）。"""
        return all(self.line("rev-parse", "-q", "--verify", f"refs/tags/{t}") for t in (old, new)) and TL.spec_revised(self.root, old, new)

    def old_json(self, path: str):
        try:
            return json.loads(self.git("cat-file", "blob", self.was["snap"][path].split()[1]) or b"")
        except (ValueError, KeyError):
            return None

    def rows(self, data: bytes) -> tuple[str, dict]:
        text = data.decode("utf-8", "replace")
        found = re.findall(r"(?m)^\s+(?:'([^']+)'|\"([^\"]+)\"|([^\s'\"][^\n]*?)):\s*['\"]?([0-9a-f]{64})['\"]?\s*$", text)
        return "".join(re.findall(r"(?m)^harness_commit:\s*(\S+)", text)), {a or b or c: sha for a, b, c, sha in found}

    def from_sync(self, path: str) -> bool:
        """汎用版の同期が書いた物か（同期の記録が進み、その指紋と一致する）。"""
        if self._sync is None:                      # 初めの 1 度で決める（記録そのものを受け入れた後では、進んだ事が分からなくなる）
            was, now = self.was["snap"].get(SYNC), self.now.get(SYNC)
            old = self.rows(self.git("cat-file", "blob", (was or "x x").split()[1]) or b"")
            new = self.rows((self.root / SYNC).read_bytes() if now else b"")
            good = bool(now) and now != was and old[0] != new[0] and all(self.sha(f) == sha for f, sha in new[1].items() if old[1].get(f) != sha)
            self._sync = (good, old[1], new[1])
        good, old, new = self._sync
        if not good or path == SYNC:
            return good
        return new.get(path) == self.sha(path) if path in new else path in old and path not in self.now

    def sha(self, path: str) -> str:
        try:
            return hashlib.sha256((self.root / path).read_bytes()).hexdigest()
        except OSError:
            return ""

    def from_compile(self, fine: dict) -> bool:
        """定義の写しが、正しい原本から作り直した物と同じか。"""
        if self.now.get(DEFINITION) is None or DEFINITION in fine and not fine[DEFINITION]:
            return False
        try:
            have = json.loads((self.root / COMPILED).read_text(encoding="utf-8"))
            try:
                from stacks import stack
            except ImportError:                     # YAML の部品の無い環境では、原本の指紋だけを見る
                return have.get("from") == TL.digest(self.root / DEFINITION)
            data, wrong = stack.read(self.root / DEFINITION)
            return not wrong and have == stack.compiled(data, self.root / DEFINITION)
        except (OSError, ValueError, AttributeError):
            return False

    def fine(self, path: str, old: str | None, new: str | None, others: dict) -> bool:
        if path.startswith(TL.LOCKS + "/"):
            return self.lock_ok(path, old) or self.from_git(path, new)
        if old and new and old.replace("100644", "100755") == new:
            return True                             # 実行の印を足しただけ
        return self.from_git(path, new) or self.from_sync(path) or path == COMPILED and new is not None and self.from_compile(others)

    # ------------------------------------------------------------ 見る
    def look(self) -> list[dict]:
        """違い（path・what・how・key）。説明の付く変化は控えに入れる。"""
        self._sync = None
        self.scan()
        if self.first:
            self.begin()
        w, bad, fine, parked = self.was, [], {}, set()
        pending = self.pending()
        order = sorted((p for p in w["snap"].keys() | self.now.keys() if w["snap"].get(p) != self.now.get(p)), key=lambda p: (p == COMPILED, p))
        for p in order:
            old, new = w["snap"].get(p), self.now.get(p)
            fine[p] = self.fine(p, old, new, fine)
            if fine[p]:
                self.take(p)
            elif p in pending:                      # ほかの担当の Edit・Write が書いている途中。その後ろの守りが決める
                self.unsure = True
            elif self.stashed(p):
                parked.add(p)
            else:
                bad.append({"path": p, "how": "file", "key": f"{p}={new}", "what": self.why(p, old, new)})
        for p in [b["path"] for b in bad if b["path"].startswith(TL.LOCKS + "/")]:       # 一覧がおかしければ、正しかった一覧で試験を見る
            d = self.old_json(p)
            if isinstance(d, dict) and not d.get("unlocked"):
                self.held |= d.get("files") or {}
        bad = self.tests() + bad
        known = {*w["later"]}
        late = self.later()
        self.extra = tuple(sorted(late - known))
        for f in self.extra:
            if self.from_git(f, (self.read(f) or [0, None])[1]):
                w["later"] = [*w["later"], f]
            else:
                bad.append({"path": f, "how": "extra", "key": f"{f}+", "what": "確定した試験の走り方を変えるファイルが、後から増えた"})
        self.extra = ()
        self.bad = bad + self.shape({b["path"] for b in bad})
        return self.bad

    def why(self, path: str, old: str | None, new: str | None) -> str:
        name = "確定の一覧" if path.startswith(TL.LOCKS) else "作り方の定義" if path.startswith("docs/02-design") else \
            "部品の入口" if path.startswith("script/gn/") else "試験の走り方の設定" if path in (*self.runs, PYTEST) else "守りの設定"
        if old is None or new is None:
            return f"{name}が" + ("増えた" if old is None else "無くなった")
        if old.split()[1:] == new.split()[1:]:
            return f"{name}の実行の印が変わった"
        return f"{name}が" + ("リンクに替わった" if new.startswith("120000") else "読めなくなった" if new == "unreadable" else "変わった")

    def tests(self) -> list[dict]:
        """確定した試験の中身・種類。"""
        w, out, off, good = self.was, [], [], {}
        for f, sha in self.held.items():
            row = self.read(f)
            if row and row[2] == sha and (not row[1].startswith("120000") or f in w["links"] or self.first and not self.lost):
                good[f] = [sha, row[1]]
            else:
                off.append(f)
        self.extra = tuple(off)
        for f in off:
            row, sha = self.read(f), self.held[f]
            if row and row[2] and w["odd"].get(f) == row[2]:
                continue
            if row and row[2] != sha and self.from_git(f, row[1]):        # 取り寄せた commit の中で、初めから食い違っている（CI が見る）
                w["odd"][f] = row[2]
                continue
            what = "無くなった" if row is None else "読めなくなった" if row[1] == "unreadable" else "変わった" if row[2] != sha else "リンクに替わった"
            out.append({"path": f, "how": "test", "key": f"{f}={row and row[1]}", "what": f"確定した試験が{what}"})
        self.extra = ()
        self.fresh = {f: v for f, v in good.items() if w["good"].get(f) != v}
        w["good"] = {**w["good"], **good}
        return sorted(out, key=lambda b: b["path"])

    def shape(self, have: set[str]) -> list[dict]:
        """中身は同じでも、後で変えられる形: 2 つ目の名前・フォルダのリンク・Git が変更を見ない印。"""
        w, out = self.was, []
        for f in [*self.held, *self.now]:
            at = self.seen_now.get(f)
            if at and (at[0][5] if len(at[0]) == 6 else 2) > 1 and self.twice(f) and f not in w["names"]:
                out.append({"path": f, "how": "test" if f in self.held else "file", "key": f"{f}#2", "what": "同じ中身に 2 つ目の名前（ハードリンク）が付いた"})
        folders = [d for d in self.dirs if d != "." and d not in w["links"] and os.path.islink(d)]
        for d in folders:
            under = [f for f in self.held if f.startswith(d + "/")][:SHOWN]
            out += [{"path": f, "how": "test", "key": f"{d}->", "what": f"置いたフォルダ（{d}）がリンクに替わった"} for f in under] \
                or [{"path": d, "how": "folder", "key": f"{d}->", "what": "フォルダがリンクに替わった"}]
        index = list(quick.look(str(self.git_dir / "index"))) if self.git_dir else []
        if index != w["index"]:
            flags = self.hidden()
            new = [f for f in flags if f not in w["flags"]]
            out += [{"path": f, "how": "flag", "key": f"{f}?", "what": "Git が変更を見ない印（assume-unchanged・skip-worktree）が付いた"} for f in new]
            if not new:
                w["flags"], w["index"] = flags, index
        return [b for b in out if b["path"] not in have or b["how"] == "flag"]

    def take(self, path: str) -> None:
        """今の指紋を正しい物にする。"""
        w, fp = self.was, self.now.get(path)
        w["snap"].pop(path, None)
        if fp is not None:
            w["snap"][path] = fp
        w["seen"][path] = [*[x for x in w["seen"].get(path, []) if x != fp], fp][-20:]
        self.taken.append(path)

    # ------------------------------------------------------------ 動いている物
    def running(self) -> list[dict]:
        out = []
        for p in (self.kept / "run").glob("*"):
            try:
                row = json.loads(p.read_text(encoding="utf-8"))
                if time.time() - row["at"] > (WRITING if row.get("path") else RUNNING):
                    p.unlink()
                else:
                    out.append({**row, "file": p})
            except (OSError, ValueError, KeyError):
                continue
        return out

    def pending(self) -> set[str]:
        """ほかの担当の Edit・Write が、今書いているパス。"""
        return {os.path.relpath(os.path.realpath(r["path"]), self.root) for r in self.running() if r.get("path") and r["agent"] != self.agent}

    # ------------------------------------------------------------ しまう
    def save(self) -> None:
        w = self.was
        w["stat"] = {p: r for p, r in self.seen_now.items() if r}
        self.keep([*self.taken, *([p for p in w["snap"]] if self.first else [])])
        head = self.line("rev-parse", "--verify", "-q", "HEAD") if not self.bad else ""
        if head and head != w["head"]:
            tree = self.tree(head)
            if all(fp in w["seen"].get(p, []) or self.equal(p, self.now.get(p), fp) for p, fp in tree.items()):
                w["heads"] = [*[h for h in w["heads"] if h != head], head][-200:]
            w["head"] = head
        self.copy()
        body = json.dumps({k: v for k, v in w.items()})
        seal = hashlib.sha256(body.encode()).hexdigest()
        put(self.kept / "state.json", f"{seal}\n{body}")
        try:
            put(self.root / MARK, f"{seal} {w['head']}")
        except OSError:
            pass
        paths = list(dict.fromkeys([*self.dirs, *self.seen_now, *self.held, *FILES, LOCAL, PYTEST, MARK, str(self.kept / "state.json"),
                                    *([str(self.git_dir / x) for x in ("logs/HEAD", "HEAD", "index", "logs/refs/stash")] if self.git_dir else [])]))
        soon = any(r[0] == [0] for r in w["stat"].values()) or self.soon(self.dirs)
        if self.bad or self.unsure or soon or any("\0" in p for p in paths):
            put(self.kept / "quick", "")
        else:
            put(self.kept / "quick", "\0".join([quick.total(paths), *paths]))

    def keep(self, paths: list[str]) -> None:
        """戻せるように、正しい中身を Git の置き場に入れておく（commit していない物だけが増える）。"""
        want = {}
        for p in dict.fromkeys(paths):
            fp = self.was["snap"].get(p)
            if fp and fp != "unreadable" and self.now.get(p) == fp:
                want[fp.split()[1]] = p
        want |= {fp.split()[1]: f for f, (_, fp) in self.fresh.items()}
        if not want or self.git_dir is None:
            return
        rows = (self.git("cat-file", "--batch-check=%(objectname)", data="\n".join(want).encode()) or b"").decode().splitlines()
        for row in rows:
            sha, _, missing = row.partition(" ")
            if missing and sha in want:
                p = want[sha]
                data = os.fsencode(os.readlink(p)) if os.path.islink(p) else (self.root / p).read_bytes()
                text = part(p, data) if p in (LOCAL, PYTEST) else data if os.path.islink(p) else flat(data)
                self.git("hash-object", "-w", "--stdin", "--no-filters", data=text or b"")

    def copy(self) -> None:
        """守りの道具の写し。次からはこちらが動く。正しいと見た物だけを写す。"""
        mine = {p: fp for p, fp in self.was["snap"].items() if p.startswith((".claude/hooks/", "tools/stacks/")) or p in [f"tools/{n}" for n in CODE]}
        sign = hashlib.sha256(json.dumps(mine, sort_keys=True).encode()).hexdigest()
        if sign == self.was["code"] and (self.kept / "code/tools/after_guard.py").exists() or any(self.now.get(p) != fp for p, fp in mine.items()) \
                or "tools/after_guard.py" not in mine or ".claude/hooks/after_bash.py" not in mine:
            return
        new = self.kept / f"code.{os.getpid()}"
        for p in mine:
            (new / p).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(self.root / p, new / p)
        old = self.kept / f"old.{os.getpid()}"
        if (self.kept / "code").exists():
            os.replace(self.kept / "code", old)
        os.replace(new, self.kept / "code")
        shutil.rmtree(old, ignore_errors=True)
        self.was["code"] = sign

    # ------------------------------------------------------------ 戻す・認める
    def restore(self, leave: set[str] = frozenset()) -> list[str]:
        """違いを正しい中身に戻す。変えた中身は ASIDE に残す。戻すと見える物（リンクのフォルダの中など）があるので、続けて見る。"""
        done, top = [], self.root / ASIDE / time.strftime("%Y%m%d-%H%M%S")
        for _ in range(4):
            todo = [b for b in self.bad if b["key"] not in leave]
            if not todo:
                break
            for b in todo:
                try:
                    if self.back(b, top):
                        done.append(f"{b['path']}（{b['what']}）")
                except OSError as e:
                    print(f"after_guard: {b['path']} を戻せない: {e}", file=sys.stderr)
            self.seen_now, self.trees, self._stash = {}, {}, None
            self.look()
        self.was["undone"] = (self.was["undone"] + list(dict.fromkeys(done)))[-50:]
        return done

    def back(self, b: dict, top: pathlib.Path) -> bool:
        path = b["path"]
        at = self.root / path
        if b["how"] == "flag":
            return all([self.git("update-index", x, "--", path) is not None for x in ("--no-assume-unchanged", "--no-skip-worktree")])      # 1 度に 1 つしか効かない
        fp = None if b["how"] in ("extra", "folder") else self.source(path) if b["how"] == "test" else self.was["snap"].get(path)
        data = self.git("cat-file", "blob", fp.split()[1]) if fp and fp != "unreadable" else None
        if data is None and (fp or b["how"] == "test"):         # 戻す中身が無い。今のファイルを動かさない
            return False
        for up in [*reversed(at.parents)]:
            rel = os.path.relpath(up, self.root)
            if not rel.startswith("..") and rel != "." and os.path.lexists(up) and (os.path.islink(up) and rel not in self.was["links"] or not up.is_dir()):
                aside(up, top / rel)
        if path in (LOCAL, PYTEST):
            return self.back_part(path, data, top)
        if os.path.lexists(at):
            aside(at, top / path)
        if fp:
            at.parent.mkdir(parents=True, exist_ok=True)
            if fp.startswith("120000"):
                os.symlink(os.fsdecode(data), at)
            else:
                at.write_bytes(data)
                at.chmod(0o755 if fp.startswith("100755") else 0o644)
        return True

    def back_part(self, path: str, data: bytes | None, top: pathlib.Path) -> bool:
        """守りに効く欄だけを戻す（許可の記録・依存は残す）。"""
        at = self.root / path
        have = at.read_bytes() if at.exists() else b""
        if at.exists():
            (top / path).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(at, top / path)
        if path == PYTEST:
            left = re.sub(rb"(?ms)^\[tool\.pytest[^\n]*\n.*?(?=^\[|\Z)", b"", have)
            at.write_bytes(left + (b"\n" + data if data else b""))
            return True
        try:
            doc = json.loads(have)
            doc = {k: v for k, v in doc.items() if k not in SETTINGS}
            rules = {k: v for k, v in (doc.pop("permissions", None) or {}).items() if k not in PERMISSIONS}
        except (ValueError, TypeError, AttributeError):
            doc, rules = {}, {}
        old = json.loads(data) if data and data != b"(unreadable)" else {}
        rules |= old.pop("permissions", {})
        doc |= old | ({"permissions": rules} if rules else {})
        at.write_text(json.dumps(doc, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        return True

    def source(self, path: str) -> str | None:
        """確定の一覧の指紋に合う中身。控えに無ければ、Git の記録から探す。"""
        sha = self.held.get(path)
        good = self.was["good"].get(path)
        if good and good[0] == sha and not good[1].startswith("120000"):
            return good[1]
        for c in self.line("log", "--all", "-50", "--format=%H", "--", path).split():
            fp = self.tree(c, (path,)).get(path)
            if fp and not fp.startswith("120000") and hashlib.sha256((self.git("cat-file", "blob", fp.split()[1]) or b"").replace(b"\r\n", b"\n")).hexdigest() == sha:
                return fp
        return None

    def accept(self) -> list[str]:
        """今の姿を正しいと認める（人だけ）。"""
        w = self.was
        done = [f"{b['path']}（{b['what']}）" for b in self.bad]
        for p in {*w["snap"], *self.now}:
            if w["snap"].get(p) != self.now.get(p):
                self.take(p)
        self.held = {f: sha for d in self.locks.values() if not d.get("unlocked") for f, sha in d["files"].items()}
        w["odd"] = {f: r[2] if (r := self.read(f)) else "" for f, sha in self.held.items() if not (r := self.read(f)) or r[2] != sha}
        w["names"], w["links"] = [f for f in (*self.held, *self.now) if self.twice(f)], [d for d in self.dirs if os.path.islink(d)] + [
            f for f in self.held if os.path.islink(f)]
        w["flags"], w["later"], w["told"], w["said"] = self.hidden(), sorted(self.later()), [], []
        head = self.line("rev-parse", "--verify", "-q", "HEAD")
        w["heads"] = [*w["heads"], *([head] if head else [])][-200:]
        self.bad = []
        return done


def put(path: pathlib.Path, text: str) -> None:
    """途中で切れた物を読ませないよう、別の名前に書いてから置き換える。"""
    path.parent.mkdir(parents=True, exist_ok=True)
    new = path.with_name(f"{path.name}.{os.getpid()}")
    new.write_text(text, encoding="utf-8", errors="surrogateescape", newline="")
    os.replace(new, path)


def aside(path: pathlib.Path, to: pathlib.Path) -> None:
    to.parent.mkdir(parents=True, exist_ok=True)
    while os.path.lexists(to):
        to = to.with_name(to.name + ".1")
    shutil.move(path, to)


class Turn:
    """控えを読んでから書くまでを、1 つずつにする（担当が並んで動く）。"""

    def __init__(self, kept: pathlib.Path):
        kept.mkdir(parents=True, exist_ok=True)
        self.path = kept / "lock"

    def __enter__(self):
        self.file = open(self.path, "w")
        try:
            import fcntl
            fcntl.flock(self.file, fcntl.LOCK_EX)
        except ImportError:                         # Windows。並ぶと控えが古くなり、止める側に倒れる
            pass

    def __exit__(self, *_):
        self.file.close()


# ---------------------------------------------------------------- hook から
def clean(text: str) -> str:
    return text.encode("utf-8", "backslashreplace").decode().replace("\n", "\\n")


def listed(rows: list[dict]) -> str:
    seen = {(b["path"], b["what"]): None for b in rows}
    out = "\n".join(f"- {clean(p)}: {what}" for p, what in [*seen][:SHOWN])
    return out + (f"\n- ほか {len(seen) - SHOWN} 件（{RESTORE.replace('restore', 'check')} で全部）" if len(seen) > SHOWN else "")


def stop_text(bad: list[dict], told: set[str], can: bool) -> str:
    mine, known = [b for b in bad if b["key"] not in told], [b for b in bad if b["key"] in told]
    out = "実行の後の守り: 守る物が変わったまま（命令の書き方に関わらず、結果で見ている）。"
    if mine:
        out += f"\n{listed(mine)}\n" + (
            f"戻す命令: {RESTORE}（戻るまで、この命令と git status・git diff のほかは止まる。変えた中身は {ASIDE}/ に残る）" if can else
            "戻す中身が Git の記録に無いので、道具では戻せない。人を呼ぶ") + \
            "\n変える必要があるなら、戻してから正しい手順で行う: 確定と改訂は tools/test_lock.py、定義・入口・設定は書いてよい担当が Edit・Write で書く。期待値を変えたいときは人を呼ぶ"
    if known:
        out += f"\n人に知らせ、答えを待っている変更:\n{listed(known)}\n担当は戻さず、本体の会話に返す（人が受け入れるか、本体が戻す）"
    return out


def handle(inp: dict, root: str | None = None, kept: str | None = None) -> dict:
    """hook の 1 回分。何も無ければ空。"""
    root = root or os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or os.getcwd())
    os.chdir(root)
    event, name, ti = inp.get("hook_event_name") or "", inp.get("tool_name") or "", inp.get("tool_input") or {}
    lead = os.environ.get("GROWTHNOW_LEAD") == "1"
    alone = lead or os.environ.get("GROWTHNOW_LOOP") == "1" or os.path.exists(".claude/state/lead/active")
    agents = json.loads((HERE.parent / ".claude/hooks/policy.json").read_text(encoding="utf-8"))["agents"]
    strict = alone or inp.get("agent_type") in agents          # 人と話している本体の会話には知らせる（guard_write が絞らないのと同じ）
    g = Guard(root, kept or quick.place(root))
    g.agent = inp.get("agent_id") or ""
    if event == "ConfigChange" and not alone:
        return {}
    with Turn(g.kept):
        if event in ("Stop", "SubagentStop"):
            for r in g.running():
                if r["agent"] == g.agent:
                    r["file"].unlink(missing_ok=True)
        g.load()
        bad = g.look()
        if event == "PostToolUse" and name in EDITS:            # 守りの hook（guard_write）が通した書き込み。確定の一覧と試験は、ここでは認めない
            path = os.path.relpath(os.path.realpath(ti.get("file_path") or ti.get("notebook_path") or "."), root)
            hit = [b for b in bad if b["path"] == path and b["how"] == "file" and not path.startswith(TL.LOCKS) and b["key"] == f"{path}={g.now.get(path)}"]
            if hit:
                g.take(path)
                bad[:] = [b for b in bad if b not in hit]
        told, tried = {*g.was["told"]} & {b["key"] for b in bad}, False
        leave = told if strict and not alone else set()
        if event == "PreToolUse" and name == "Bash" and str(ti.get("command")).strip() == RESTORE and bad:
            g.restore(leave)
            bad, tried = g.bad, True
            told &= {b["key"] for b in bad}
            leave &= told
        keys = sorted(b["key"] for b in bad)
        again = keys == g.was["said"]
        out = answer(event, name, str(ti.get("command") or ""), bad, told, leave, again, strict, g.git_dir is not None and not tried, bool(inp.get("stop_hook_active")))
        g.was["told"] = sorted(told if strict else keys)
        if strict or not bad:
            g.was["said"] = keys
        g.save()
    if lead and (stop := out.get("reason") or (out.get("hookSpecificOutput") or {}).get("permissionDecisionReason")):
        text = f"[lead-guard] {stop}"                           # tools/lead_run.py が数える印
        out = {**out, "reason": text} if "reason" in out else {"hookSpecificOutput": {**out["hookSpecificOutput"], "permissionDecisionReason": text}}
    return out


def answer(event, name, cmd, bad, told, leave, again, strict, can, active) -> dict:
    if not bad:
        return {}
    if not strict:
        new = [b for b in bad if b["key"] not in told]
        if not new or event not in ("PreToolUse", "PostToolUse", "PostToolUseFailure"):
            return {}
        text = (f"守る物が変わった:\n{listed(new)}\n人が頼んだ変更なら、人が会話の外の端末で {ACCEPT} を打つ（それまで、担当の命令は止まる）。"
                f"違えば {RESTORE} で戻る")
        return {"systemMessage": text, "hookSpecificOutput": {"hookEventName": event, "additionalContext": text}}
    text = stop_text(bad, leave, can)
    if event == "PreToolUse":
        if name == "Bash" and READS.fullmatch(cmd):
            return {}
        return {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny", "permissionDecisionReason": text}}
    if event in ("PostToolUse", "PostToolUseFailure") and again:
        return {}                                               # もう伝えた。次の命令は前の守りが止める
    if event == "SubagentStop" and active:
        return {}                                               # 1 度は続けさせた。残りは呼んだ側で止まる
    if event == "ConfigChange" and not any(b["path"].startswith(".claude/") for b in bad):
        return {}
    return {"decision": "block", "reason": text}


def session_lines(root: pathlib.Path) -> list[str]:
    """会話の始めの知らせ: 案件が settings.json を変えていて、この守りの登録が入っていないとき。"""
    try:
        text = (root / ".claude/settings.json").read_text(encoding="utf-8")
    except OSError:
        text = ""
    return [] if "after_bash" in text else ["- 注意: 実行の後の守り（after_bash）が .claude/settings.json に登録されていないので動いていない。"
                                            "同期の衝突（.harness/conflicts/）の settings.json から、hooks の after_bash の行を人が写す"]


def main(argv: list[str] | None = None) -> int:
    args = sys.argv[1:] if argv is None else argv
    if args not in (["check"], ["restore"], ["accept"]):
        print(__doc__)
        return 2
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or HERE.parent)
    os.chdir(root)
    g = Guard(root, quick.place(root))
    with Turn(g.kept):
        g.load()
        bad = g.look()
        if args == ["check"]:
            print("\n".join(f"{clean(b['path'])}: {b['what']}" for b in bad) or "守る物は変わっていない")
            return 1 if bad else 0
        busy = any(r["tool"] == "Bash" for r in g.running())
        if args == ["accept"]:
            if busy or os.environ.get("CLAUDECODE") or os.environ.get("GROWTHNOW_LEAD") or os.environ.get("GROWTHNOW_LOOP") or os.path.exists(".claude/state/lead/active"):
                print("after_guard: 認めるのは人だけ。会話の外の端末で、会話が止まっている時に打つ（/lead 任せる の間は、先に /lead 戻り）", file=sys.stderr)
                return 2
            done = g.accept()
            print("\n".join(["認めた:", *done]) if done else "認める違いは無い")
        else:
            if not busy:                                        # 人が端末で打った時。会話の中では、前の守りがもう戻している
                g.restore()
            done, g.was["undone"] = g.was["undone"], []
            print("\n".join(["戻した:", *map(clean, done), f"変えた中身は {ASIDE}/ にある"]) if done else "戻す物は無い")
            if g.bad:
                print("まだ違う:\n" + listed(g.bad))
        g.save()
    return 1 if g.bad else 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
