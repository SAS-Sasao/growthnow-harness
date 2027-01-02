"""after_guard — 命令の後に、守る物が変わっていないかを結果で見る（hook .claude/hooks/after_bash.py の本体）。

  uv run python tools/after_guard.py check                     # 今の違い（無ければ 0、あれば 1）
  uv run python tools/after_guard.py accept [パス...]          # 人だけ: 今の姿を正しいと認める（パスが無ければ全部）
  uv run python tools/after_guard.py restore パス... [--do]    # 人だけ: 前の中身との差を見せる。--do で戻す（変えた中身は控えの aside/ に残る）
  uv run python tools/after_guard.py pr --base <commit>        # PR の側: base と違う守る物の一覧（知らせるだけ）

することは「見つけて・1 度止めて・人に聞く」まで。誰の変更かは分からない（人が別の画面で直した物かもしれない）ので、AI には戻させない。
人がいる会話: 担当は 1 度だけ止まり、本体には会話ごとに 1 度知らせる。無人: 受け箱（ループは実行の記録）にパスの名前を書いて聞くまで止まる。
Edit・Write・読む命令・取り込みをやめる命令は、いつも通す。残りは、会話の始め・終わり・PR の本文に出す。

命令の文は読まず、ファイルの指紋（中身・種類・リンク・名前の数・実行の印）と Git の記録だけで見る。
正しい変更: 確定の道具（足す・凍結の版が進んだ改訂）・同期（.harness/lock.yaml の指紋と一致）・定義の compile（作り直した物と一致）・
Git の取り込みと切り替え（取り寄せた物・前からあった物と一致）・stash にある物・書いてよい担当の書き込み・実行の印を足す。
違いはパスで数え、元に戻るか、上のどれかで説明が付くか、人が accept するまで残る。
控えは .git/growthnow-after/（消えた・壊れたら、前に見た commit から作り直して比べる）。任せている間に、印や控えが読めなければ無人とみなす。
違いが残る間、守りは人が最後に認めた版で決める。決まりのファイル（after_bash.RULES）は控えの rules.json から、台本・担当の表・道具は控えの写し（code/）から読む。
docker の類（policy.json で環境の担当だけが書く所と、根の compose）は止めない。人がいない間に変わった物の名前を、終わりと PR の本文に出す（人が戻った後の会話の始めと終わりにも）。
限り: 守りの台本や道具を替えて commit してから控えと印（.claude/state/）の 2 つを消す動き（決まりのファイルは、main と分かれた所と比べて見つける）・作業の木と控え（rules.json・state.json）と印を要約までそろえて作り替える動き・
控えの速い道（quick）だけを合う形に作り替える動き・写し（code/）の守りが裏で替わった直後の 1 つの命令・
会話の裏で動き続けている命令から「人が戻った」と知らせる動き・1 つの命令の中で変えて走らせて元に戻す動き・
別の写しで書いて遠隔に送ってから取り寄せた物・枠の外（.venv・利用者の設定）は見ない。最後は PR の検査と人の承認。
案件が test_lock.py や _common.py を変えていると、同期は前の版を残す。ここでは新しい名前を求めない。
"""
from __future__ import annotations

import fnmatch
import hashlib
import json
import os
import pathlib
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time

HERE = pathlib.Path(__file__).resolve().parent
sys.path[:0] = [p for p in (str(HERE), str(HERE.parent / ".claude/hooks")) if p not in sys.path]
import after_bash as quick  # noqa: E402  控えの場所と stat の取り方は hook と同じ物
import test_lock as TL  # noqa: E402

CLI = "uv run python tools/after_guard.py"
MARK = quick.MARK
INBOX, RECORDS = "docs/00-project/lead/inbox.yaml", "docs/00-project/runs"          # 無人の会話が、人に聞く所（案件リード・実装のループ）
AUTHORITY, POLICY = "templates/standards/lead-authority.yaml", ".claude/hooks/policy.json"      # 見る範囲は、書く道具を止める一覧から読む（area）
DEFINITION = "docs/02-design/00-architecture/build-definition.yaml"
COMPILED = DEFINITION.replace(".yaml", ".json")
DEFINITIONS = (DEFINITION, DEFINITION.replace(".yaml", ".yml"), COMPILED)
SYNC = ".harness/lock.yaml"
LOCAL, PYTEST = ".claude/settings.local.json", "pyproject.toml"                  # 守りに効く欄だけを見る
OWN = (".claude/commands/*", "script/gn/*", ".mcp.json", "CODEOWNERS", *DEFINITIONS, SYNC)        # そこに無い物
COMPOSE = (":(glob)compose*.y*ml", ":(glob)docker-compose*.y*ml")          # 根の compose の別名（docker compose が自動で重ねる物）
EXECUTES = ("tools/", ".claude/", "script/gn/", "docs/02-design/", quick.ACTIVE)      # 走る物と、走らせてよいかを決める所
QUIET = frozenset("git echo printf cat ls head tail grep wc mkdir touch cp mv sort uniq diff cd pwd date true test stat basename dirname".split())      # ほかのコードを走らせない命令
PARENTS = (".", ".claude", ".harness", "script", "docs", "docs/00-project", TL.LOCKS, "docs/02-design", "docs/02-design/00-architecture",
           "templates", "templates/standards", "src", "tests")
SKIP = ("__pycache__", "node_modules", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".DS_Store")
SETTINGS = ("hooks", "disableAllHooks", "env", "allowManagedHooksOnly", "sandbox")      # settings.local.json のうち、守りを弱められる欄（許可の記録は数えない）
PERMISSIONS = ("deny", "ask", "defaultMode", "disableBypassPermissionsMode")
RUN_TESTS = ("pytest.ini", ".pytest.ini", "pytest.toml", ".pytest.toml", "tox.ini", "setup.cfg", "vitest.config.*", "vitest.workspace.*", "jest.config.*")
WORD = r"""[ \t]+(?:(?!--(?:ou|ext|textc))[^\s;&|<>$`(){}\\'"#!]+|'(?!-)[^']*'|"(?!-)[^"$`\\]*")"""          # 展開・続き・書き先の無い語だけ
OPEN = re.compile(rf"""[ \t]*(?:(?:git[ ](?:status|diff|log|show)|cat|ls|head|tail|grep|wc
    |uv[ ]run[ ]python[ ]tools/(?:lead_brief\.py[ ](?:inbox|now)|gh_rest\.py[ ]issue-(?:comment|labels)|after_guard\.py[ ]check))(?:{WORD})*
    |git[ ](?:merge|rebase|cherry-pick)[ ]--abort)[ \t]*""", re.X)                # どんな時も通す命令: 読む・取り込みをやめる・人に聞く
EDITS = ("Edit", "Write", "MultiEdit", "NotebookEdit")
RACY = 50_000_000                                  # この時間（ナノ秒）のうちに変わった物は、stat が同じでも次に読み直す
RUNNING, WRITING = 600, 60                         # 秒。これより古い「動いている」印は数えない（命令・書き込み。ほかの守りに断られた書き込みは、印が残る）
SHOWN = 8
GITHUB = re.compile(rf"[ \t]*uv run python tools/(?:gh_rest|lead_brief)\.py(?:{WORD})*[ \t]*")          # 人に見せる道具（PR・受け箱）
DOING = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD", "rebase-merge", "rebase-apply")          # 取り込みの途中にある物
MADE = re.compile(r"commit|revert|am\b|rebase \(continue")          # この写しで作った commit の記録（reflog）の行
FETCHED = re.compile(r"fetch|pull|clone|remote")    # 遠隔の枝の記録（reflog）のうち、取り寄せた行。自分が送った行は "update by push"
RUNS = re.compile("|".join(map(fnmatch.translate, RUN_TESTS)))


def above(files) -> set[str]:
    """ファイルの上のフォルダ全部（直下は "."）。件数が多いので pathlib を使わない。"""
    out = {"."}
    for f in files:
        while (f := f.rpartition("/")[0]) and f not in out:
            out.add(f)
    return out


blob, flat = quick.blob, quick.flat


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
        self.root, self.kept, self.start = pathlib.Path(root), pathlib.Path(kept), time.time_ns()
        self.git_dir = self.kept.parent if self.kept.parent.name != "state" else None
        self.trees, self.bad, self.taken, self.fresh, self.edited, self.news = {}, [], [], {}, "", []
        self.unsure = False                         # 見切れない所が残った。次も初めから見る
        self.alone, self.session, self.agent, self.began = False, "", "", {}            # 誰の、どの命令の後か（handle が入れる）
        self._history = self._remotes = self._made = None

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
            where = more or (*self.trees_in, *self.files_in, PYTEST, TL.LOCKS, *self.runs)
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

    def remotes(self) -> dict[str, str]:
        """取り寄せて分かった、遠隔の枝 → 先（commit）。自分が送って進んだ分と、手で書き換えた分は、その前の所まで戻って読む。"""
        if self._remotes is None:
            try:
                common = self.git_dir / (self.git_dir / "commondir").read_text(encoding="utf-8").strip()
            except OSError:
                common = self.git_dir
            self._remotes = {}
            for row in self.line("for-each-ref", "--format=%(objectname) %(refname)", "refs/remotes").splitlines():
                sha, _, name = row.partition(" ")
                try:
                    log = (common / "logs" / name).read_text(encoding="utf-8", errors="replace").splitlines()
                except OSError:                     # 記録の無い枝（clone の直後・まとめた後）
                    self._remotes[name] = sha
                    continue
                last = next((x for x in reversed(log) if FETCHED.match(x.partition("\t")[2])), "")
                if last:
                    self._remotes[name] = last.split()[1]
                elif log and not log[0].startswith("0" * 40):        # 送る前からあった枝
                    self._remotes[name] = log[0].split()[0]
        return self._remotes

    def came(self, commit: str) -> bool:
        """取り寄せた commit か。"""
        return bool(self.remotes()) and self.git("rev-list", "-1", "--ignore-missing", commit, "--not", *self.remotes().values()) == b""

    def heads(self) -> set[str]:
        """前に正しいと見た commit。隣の作業の木（worktree）で見た物も使う。"""
        if self._heads is None:
            self._heads, top = {*self.was["heads"]}, self.git_dir.parent.parent if self.git_dir.parent.name == "worktrees" else self.git_dir
            for path in [top / quick.KEPT, *top.glob(f"worktrees/*/{quick.KEPT}")]:
                self._heads |= {*((path != self.kept and sealed(path)) or {}).get("heads", [])}
        return self._heads

    def history(self) -> dict | None:
        """前に見た時から commit が動いたか、取り込みの途中なら {head, trusted, tips}。
        trusted は head そのものが取り寄せた物。tips は、この間に作った commit の下か、取り込んでいる相手の、信じてよい commit。"""
        if self._history is None:
            head, was, self._history = self.head(), self.was["head"], {}
            merging = self.line("rev-parse", "--verify", "-q", "MERGE_HEAD")
            if head and merging:
                self._history = {"head": head, "trusted": False, "tips": [merging] if merging in self.heads() or self.came(merging) else []}
            elif head and head != was:
                fetched = self.came(head)
                rows = [] if fetched else self.line("rev-list", "--ignore-missing", "--boundary", head, "--not", *self.remotes().values(), *self.heads()).split()
                self._history = {"head": head, "trusted": fetched, "tips": [r[1:] for r in rows if r.startswith("-")][:20]}
        return self._history or None

    def head(self) -> str:
        return self.line("rev-parse", "--verify", "-q", "HEAD")

    def made(self) -> dict[str, set]:
        """この写しで作った commit が、認めていない中身に変えた物（パス → 指紋）。送って取り寄せ直しても、信じない。"""
        if self._made is None:
            self._made = {}
            try:
                rows = (self.git_dir / "logs/HEAD").read_text(encoding="utf-8", errors="replace").splitlines()
            except OSError:
                rows = []
            own = [a.split() for a, _, msg in (r.partition("\t") for r in rows[-500:]) if MADE.match(msg)]
            for c in [a[1] for a in own if int(a[-2]) >= self.was["since"] and a[1] not in self.was["heads"]][-50:]:
                names = [os.fsdecode(n) for n in (self.git("diff-tree", "-r", "-c", "-z", "--root", "--no-commit-id", "--name-only", c) or b"").split(b"\0")]
                held = tuple(n for n in names if n in self.held)
                at = self.tree(c) | (self.tree(c, held) if held else {})          # 1 本ずつ聞かない
                for n in names:
                    if n in self.held or n == PYTEST or self.watched(n):
                        fp = at.get(n)
                        if fp not in self.was["seen"].get(n, []) and fp != self.was["good"].get(n, ["", ""])[1]:
                            self._made.setdefault(n, set()).add(fp)
        return self._made

    def from_git(self, path: str, fp: str | None) -> bool:
        """取り込み・枝の切り替え・取り出しで変わった物か。その中身が、取り寄せた物・前に正しいと見た物であること。"""
        if self.git_dir is None or not (head := self.head()):
            return False
        h, lock = self.history(), path.startswith(TL.LOCKS + "/")
        here = self.equal(path, fp, self.tree(head, self.extra).get(path))
        if here and (head in self.heads() if h else not lock) and (h or fp in self.was["seen"].get(path, [])):
            return True                             # 前に見た commit に移った・commit してある、前に認めた中身に戻った
        if any(self.equal(path, fp, x) for x in self.made().get(path, [])):
            return False
        main = [sha for name, sha in self.remotes().items() if name.endswith(("/main", "/master", "/HEAD"))]
        if fp and not lock and path not in self.held and any(self.equal(path, fp, self.tree(c, self.extra).get(path)) for c in main):
            return True                             # main から取り出した（git checkout origin/main -- パス・squash）
        if h is None or not here and not self.doing:
            return False
        if h["trusted"]:
            return True
        for tip in h["tips"]:
            now, base = self.tree(tip, self.extra).get(path), self.line("merge-base", self.was["head"] or tip, tip)
            if self.equal(path, fp, now) and (self.tree(base, self.extra).get(path) if base and self.was["head"] else "") != now:
                return True                         # 相手の側が変えた（自分が消した物を、相手に無いことで通さない）
            if fp and now and base and self.joined(path, fp, self.was["head"], base, tip):
                return True
        return False

    def joined(self, path: str, fp: str, *commits: str) -> bool:
        """両側の直しを、Git がぶつからずに合わせた中身か。"""
        rows = [self.tree(c, self.extra).get(path) for c in commits]
        if path == PYTEST or not all(rows) or len({*rows}) < 3:
            return False
        with tempfile.TemporaryDirectory(dir=self.kept) as d:
            for n, row in enumerate(rows):
                (pathlib.Path(d) / str(n)).write_bytes(self.git("cat-file", "blob", row.split()[1]) or b"")
            out = self.git("merge-file", "-p", *[f"{d}/{n}" for n in range(3)])
        return out is not None and self.equal(path, fp, f"{rows[0].split()[0]} {blob(out, self.size)}")

    def stashed(self, path: str) -> bool:
        """正しい中身が git stash の中にあり、作業の木は commit のとおりか。"""
        if self._stash is None:
            self._stash = [t for c in self.line("stash", "list", "--format=%H").split() for t in (c, f"{c}^3")]
        head = self.head()
        return bool(self._stash and head and self.was["snap"].get(path)) and self.equal(path, self.now.get(path), self.tree(head, self.extra).get(path)) \
            and any(self.tree(t, self.extra).get(path) == self.was["snap"].get(path) for t in self._stash)

    # ------------------------------------------------------------ 今の姿
    def watched(self, path: str) -> bool:
        names = path.split("/")
        if any(n in SKIP for n in names) or path.endswith((".pyc", ".pyo")):
            return False
        return path in self.files_in or path.startswith(self.under) or path in self.runs \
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
            fresh = [0] if max(at[1], at[7] if len(at) > 7 else 0) > self.start - RACY else list(at)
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
        self.dirs, files, before = list(PARENTS), [], self.was["area"]
        globs = self.area()
        self.locks, self.broken = TL.load(self.root)
        for t in self.trees_in:
            self.walk(t, files)
        files += [f for f in self.files_in if os.path.lexists(f)]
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
        if before and globs != before:              # 範囲が広がった（次の版・権限の表）。前からある物は、commit の中身を正しいとする
            self.trees, old = {}, tuple(g.removesuffix("*") for g in before)
            for p, fp in (self.tree(self.was["head"]) if self.was["head"] else self.now).items():
                if not p.startswith(old) and p not in self.was["snap"]:
                    self.was["snap"][p], self.was["seen"][p] = fp, [fp]
        self.was["area"] = globs

    def area(self) -> list[str]:
        """見る範囲。人がいない間に書く道具を止めている所（権限の表の W11）と、この守りだけの物。環境の担当だけが書く所（policy.json。docker の類）は、止めずに知らせる（notes）。権限の表は、認めた版で読む。"""
        fp = self.was["snap"].get(AUTHORITY)
        if not self.was["rows"] or self.was["rows"][0] != fp:
            text = os.fsdecode((self.git("cat-file", "blob", fp.split()[1]) if fp else self.git("show", f"{self.base or 'HEAD'}:./{AUTHORITY}")) or (self.root / AUTHORITY).read_bytes())
            self.was["rows"] = [fp, re.findall(r"(?m)^\s+- (\S+)", re.search(r"(?ms)^  W11:.*?^      write:\n(.*?)^      bash:", text).group(1))]
        pol = json.loads((HERE.parent / POLICY).read_text(encoding="utf-8"))
        env = [g for g in pol["agents"]["env-engineer"] if not g.startswith("src/") and g not in pol["dependencies"]["paths"]]
        globs = [g for g in dict.fromkeys([*OWN, *self.was["rows"][1]]) if g != LOCAL]
        self.notice = (*[g.removesuffix("/*") for g in env if g not in globs], *COMPOSE)
        self.trees_in, self.files_in = [g[:-2] for g in globs if g.endswith("/*")], {g for g in globs if not g.endswith("/*")}
        self.under = tuple(t + "/" for t in self.trees_in)
        return globs

    def notes(self, base: str = "") -> list[str]:
        """この枝で変わった docker の類（止めずに、名前だけを知らせる）。比べる相手は、取り込み先と分かれた所。"""
        base = base or self.line("rev-parse", "-q", "--verify", "origin/HEAD") or self.line("rev-parse", "-q", "--verify", "origin/main")
        base = base and self.line("merge-base", base, "HEAD") or "HEAD"
        rows = [self.git(*a, "-z", *more, "--", *self.notice) or b"" for a, more in ((("diff", "--name-only"), (base,)), (("ls-files", "-o"), ("--exclude-standard",)))]
        return sorted({os.fsdecode(x) for x in b"".join(rows).split(b"\0") if x})

    def names(self, folder: str) -> list[str]:
        try:
            return sorted(os.listdir(folder))
        except OSError:
            return []

    def hold(self) -> None:
        """確定した試験。一覧そのものがおかしい時は、正しかった一覧で見る。"""
        self.held = {f: sha for d in self.locks.values() if not d.get("unlocked") for f, sha in d["files"].items()}

    def clashing(self) -> set[str]:
        """取り込みの途中で、ぶつかった（解いたばかりの物も）パス。終わるまで見ない。"""
        self.doing = bool(self.git_dir) and any((self.git_dir / n).exists() for n in DOING)
        if not self.doing:
            return set()
        rows = b"".join(self.git("ls-files", "-z", x) or b"" for x in ("-u", "--resolve-undo"))
        return {os.fsdecode(r.partition(b"\t")[2]) for r in rows.split(b"\0") if r}

    # ------------------------------------------------------------ 控え
    def load(self) -> None:
        empty = {"snap": {}, "head": "", "heads": [], "seen": {}, "good": {}, "odd": {}, "stat": {}, "names": [], "links": [], "flags": [],
                 "later": [], "open": {}, "undone": [], "index": [], "late": [], "code": "", "copied": ["", {}], "broken": "", "since": 0,
                 "rules": "", "active": "", "lost": "", "back": [], "alone": "", "docker": [], "told": [], "area": [], "rows": []}
        self.size, self.runs, self.extra, self.seen_now, self._stash = 40, (), (), {}, None
        self._heads, self.doing = None, False
        if self.git_dir and b"objectformat = sha256" in self._config():
            self.size = 64
        mark, self.was, self.first, self.rules = quick.mark(self.root), empty, True, quick.rules(str(self.root))
        if state := sealed(self.kept, mark[0]):
            self.was, self.first = empty | state, False
        if not self.first and self.was["rules"] != (self.rules or {}).get("seal"):          # 控えの決まりだけが替わっている。捨てて、認めた版から作り直す
            if self.was["rules"] and "," not in mark[2]:
                self.news.append("人が最後に認めた版の控え（rules.json）が書き換わったか消えていたので、作り直した。覚えがなければ、直前に動いた命令と台本を見る")
            self.rules = None
        self.base = mark[1]
        self.lost = self.first and bool(self.base or (self.kept / "code").exists())

    def _config(self) -> bytes:
        try:
            return (self.git_dir / "config").read_bytes()
        except OSError:
            return b""

    def begin(self) -> None:
        """控えが無い・使えない時。「初めて」と読んで今の姿を正しいとせず、前に見た commit（無ければ HEAD）の中身と比べる。"""
        head = self.head()
        base = self.base if self.base and self.git("cat-file", "-e", f"{self.base}^{{commit}}") is not None else head
        w = self.was
        w["since"] = 0 if self.lost else int(time.time())
        if not base:                                # commit が無い・Git が無い。比べる相手が無いので、今の姿から始める
            w["snap"], w["odd"] = dict(self.now), {f: r[2] if (r := self.read(f)) else "" for f in self.held}
            w["later"] = sorted(self.later())
        else:
            tree, known = self.tree(base), base in self.heads()          # 隣の作業の木で、正しいと見た
            self._heads = None
            w["snap"] = {p: self.now[p] if self.equal(p, self.now.get(p), fp) else fp for p, fp in tree.items()}
            if LOCAL in self.now and not self.lost:
                w["snap"][LOCAL] = self.now[LOCAL]
            w["head"] = base
            w["heads"] = [base, *([] if self.lost else self.line("for-each-ref", "--format=%(objectname)", "refs/heads").split())]
            if self.base and base != self.base:         # 前に見た commit が無い（Git の記録が作り直された）。決まりのファイルは、今の中身を正しいと言えない
                w["snap"], w["heads"] = {p: fp for p, fp in w["snap"].items() if not quick.ruled(p)}, []
            if not self.base and not known and not self.came(base):
                self.compare(base)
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

    def trunk(self) -> str:
        """取り寄せた、既定の枝の先。分からなければ空。origin/HEAD の記録は clone の時のまま進まないので、指している枝の方を読む。"""
        names = [self.line("symbolic-ref", "-q", "refs/remotes/origin/HEAD"), "refs/remotes/origin/main", "refs/remotes/origin/master"]
        return next((self.remotes()[n] for n in names if n in self.remotes()), "")

    def compare(self, base: str) -> None:
        """控えも印も無く、HEAD に取り寄せていない commit がある。初めての起動か、消されたかは分からないので、main と分かれた所から変えた決まりの名前を知らせる。
        人がいない時は、main の版を認めた版とする（いつもの違いとして 1 度聞く。同期で入った物は、同期の記録と合えば聞かない）。"""
        w, main = self.was, self.trunk()
        fork, text = main and self.line("merge-base", main, base), "守りの控えが無いので、初めから見る（初めての起動か、控えが消えた）。"
        if not fork:
            self.news.append(f"{text}main と分かれた所が取れないので、この写しの commit が決まりを変えたかは確かめられない。人が、権限の表（{AUTHORITY}）・{quick.RULES[1]}・作り方の定義の、main との差を見る")
            return
        then, now = self.tree(fork), self.tree(base)
        theirs = [self.tree(x) for x in self.line("rev-parse", f"{base}^@").split() if self.came(x)]          # 取り寄せた物どうしの取り込み（CI の PR の merge）
        mine = sorted(p for p in then.keys() | now.keys() if quick.ruled(p) and not p.startswith(TL.LOCKS) and then.get(p) != now.get(p) and now.get(p) not in [x.get(p) for x in theirs])
        if not mine:
            return
        self.news.append(f"{text}この写しの commit が main から変えた決まり（人が差を見る）: " + "・".join(map(clean, mine)))
        if self.alone:
            for p in (*mine, SYNC):
                w["snap"].pop(p, None)
                if p in then:
                    w["snap"][p] = then[p]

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
        facts = hashlib.sha256(repr((sorted((p, fp) for p, fp in self.now.items() if p.startswith((TL.LOCKS, "docs/02-design", "tools/"))),
                                     [w["snap"].get(p) for p in DEFINITIONS])).encode("utf-8", "surrogateescape")).hexdigest()
        if w["late"] and w["late"][0] == facts and w["late"][1] == quick.total(w["late"][2]):
            self.dirs = list(dict.fromkeys([*self.dirs, *w["late"][2]]))
            return set(w["late"][3])
        out = self.find_later()
        dirs = list(dict.fromkeys(self.dirs))
        w["late"] = [] if self.unsure or self.soon(dirs) else [facts, quick.total(dirs), dirs, sorted(out)]
        return out

    def soon(self, dirs: list[str]) -> bool:
        """たった今変わったフォルダがある。時刻が同じまま、また変わり得る。"""
        return any(len(at := quick.look(d)) > 1 and at[1] > self.start - RACY for d in dirs)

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
        """作り方の定義のある案件で、後から足した走り方のファイル。定義に違いが残っていれば、認めた版で見る。"""
        snap = self.was["snap"]
        mine = {p: text for p in DEFINITIONS if snap.get(p) != self.now.get(p) for text in [self.text(p)] if text is not None}
        if not self.held or not (mine or os.path.lexists(DEFINITION) or os.path.lexists(COMPILED)):
            return set()
        try:
            from stacks import guards
            g = guards.load(self.root, pathlib.Path(quick.lay({p: text for p in DEFINITIONS for text in [self.text(p)] if text is not None})) if mine else None)
            last = re.compile("|".join(fnmatch.translate(x.rpartition("/")[2].replace("{", "[").replace("}", "]*")) for c in g.d.components
                                       for x in c.globs["control"]) or "(?!)")
            files = g.files()
            self.dirs += sorted({f.rpartition("/")[0] for f in files} - {"", *self.dirs})
            return {f for f in files if f not in listed and last.match(f.rpartition("/")[2]) and g.held(f) and any(g.affects(f, t) for t in self.held)}
        except MemoryError:
            raise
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
        """汎用版の同期が書いた物か（同期の記録が進み、その指紋と一致する）。記録は案件の中にあり、命令で作れるので、無人の会話の間に進んだ物は信じない（同期は人がするか、取り込みで入る）。"""
        if self.alone and self.was["alone"] == self.session or SYNC in self.was["open"]:
            return False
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
        """違い（path・what・how）。説明の付く変化は控えに入れる。"""
        self._sync, self.clash = None, self.clashing()
        self.scan()
        if self.first:
            self.begin()
        w, bad, fine, wait = self.was, [], {}, self.pending() | self.clash
        order = sorted((p for p in w["snap"].keys() | self.now.keys() if w["snap"].get(p) != self.now.get(p)), key=lambda p: (p == COMPILED, p))
        for p in order:
            old, new = w["snap"].get(p), self.now.get(p)
            mine = p == self.edited and not p.startswith(TL.LOCKS) and self.may(p, True)          # 守りの hook（guard_write）が通す書き込み
            fine[p] = mine or p not in wait and self.fine(p, old, new, fine)
            if not mine and (fine[p] or new in (None, *w["seen"].get(p, []))) and self.stashed(p):
                continue                            # stash にしまっただけ。控えを替えない（stash pop で戻る）
            if fine[p]:
                self.take(p)
            elif p in wait or self.doing and new in w["seen"].get(p, []):    # 書いている途中・取り込みの途中。終わった後に見る
                self.unsure = True
            else:
                bad.append({"path": p, "how": "file", "what": self.why(p, old, new)})
        for p in [b["path"] for b in bad if b["path"].startswith(TL.LOCKS + "/")]:       # 一覧がおかしければ、正しかった一覧で試験を見る
            d = self.old_json(p)
            if isinstance(d, dict) and not d.get("unlocked"):
                self.held |= d.get("files") or {}
        bad = self.tests(wait) + bad
        known = {*w["later"]}
        late = known if any(p.startswith(TL.LOCKS) for p in self.clash) else self.later()
        self.extra = tuple(sorted(late - known))
        for f in self.extra:
            if self.from_git(f, (self.read(f) or [0, None])[1]):
                w["later"] = [*w["later"], f]
            else:
                bad.append({"path": f, "how": "extra", "what": "確定した試験の走り方を変えるファイルが、後から増えた"})
        self.extra = ()
        if w["lost"] and quick.sign() == w["lost"]:                  # 元の印に戻った
            w["lost"] = ""
        lead = [{"path": quick.ACTIVE, "how": "lead", "what": "人がいない間の印が" + ("変わった" if quick.sign() else "無くなった")}] if w["lost"] else []
        self.bad = lead + bad + self.shape({b["path"] for b in bad})
        self.record(wait)
        return self.bad

    def record(self, wait: set[str]) -> None:
        """残っている違い（open）。パスで数える。中身が続けて変わっても、同じ違い。"""
        was, self.was["open"] = self.was["open"], {}
        for b in self.bad:
            p, at = b["path"], quick.look(b["path"])
            row = was.get(p) or {"at": time.time() if at == (-1,) else at[0] / 1e9, "asked": self.named(p), "stopped": False, "told": []}
            self.was["open"][p] = {**row, "what": b["what"]}
        self.was["open"] |= {p: row for p, row in was.items() if p in wait}

    def entrust(self, inp: dict) -> None:
        """人がいない間の印が消えた・変わったか。誰が外したかは分からないので、人が戻った跡（back）が無ければ、無人のまま止めて聞く。
        命令が終わった知らせの時は、その命令の前からあった跡だけを信じる（命令の中から、この hook を起こして作れる。人が止めた命令には、この知らせが来ない）。"""
        w, now = self.was, quick.sign()
        if self.first and not now and quick.traced(str(self.root)):
            w["lost"] = "(控えも無い)"
        if now and not w["active"]:                             # 任せ始めた。前に戻った跡は、もう使わない
            w["back"] = []
        if w["active"] not in ("", now) and not w["lost"]:
            w["lost"] = w["active"]
        if said := inp.get("turn"):
            w["back"] = [] if said == "go" else ["lead" if w["back"][:1] == ["lead"] else said, time.time()]
        elif w["lost"] and not now and w["back"]:
            if inp.get("hook_event_name") in ("PostToolUse", "PostToolUseFailure") and not self.began.get("at", 0) > w["back"][1]:
                w["back"] = []
            else:
                w["lost"], w["back"] = "", []
                self.news.append(f"人がいない間の印（{quick.ACTIVE}）が外れた。ここからは、人がいる会話として見る")
        w["active"] = now

    def dockers(self) -> list[str]:
        """人がいない間に変わった docker の類のうち、今の枝でまだ取り込み先と違う物。無人の間に見た名前を控えに残し、人が戻った後も出す。"""
        w, now = self.was, self.notes() if self.alone or self.was["alone"] or self.was["docker"] else []
        if self.alone or w["alone"]:
            w["docker"] = list(dict.fromkeys([*w["docker"], *now]))[-500:]
        return [p for p in now if p in w["docker"]]

    def named(self, path: str) -> int:
        """人に聞く所（受け箱・実行の記録）に、パスの名前が出る行の数。見つけた時より増えたら、聞いた。"""
        files = [self.root / INBOX, *(self.root / RECORDS).glob("*.*")]
        return sum(path in x for f in files if f.is_file() for x in f.read_text(encoding="utf-8", errors="replace").splitlines())

    def rights(self, before: list[str]) -> bool:
        """書いてよい担当が、命令で書いた物（その命令の前に無く、後に在る違い）を認める。書いてよいかは guard_write に聞く。認めた物があれば True。"""
        rows = [b["path"] for b in self.bad if b["how"] == "file" and b["path"] not in before and not b["path"].startswith(TL.LOCKS) and not self.was["open"][b["path"]]["stopped"]
                and not self.was["open"][b["path"]]["told"] and self.now.get(b["path"], "").startswith("100")]
        ok = [p for p in rows if self.may(p)]
        for p in ok:
            self.take(p)
        self.bad = [b for b in self.bad if b["path"] not in ok]
        for p in ok:
            self.was["open"].pop(p, None)
        return bool(ok)

    def may(self, path: str, edit: bool = False) -> bool:
        """この担当が書いてよいか（guard_write に聞く）。Edit・Write の知らせは命令の中からも起こせるので、知らせだけでは信じない。"""
        try:
            text = (self.root / path).read_text(encoding="utf-8", errors="replace")
        except OSError:
            return False
        inp = {"hook_event_name": "PreToolUse", "tool_name": "Write", "cwd": str(self.root), **({"agent_type": self.agent, "agent_id": self.agent} if self.agent else {}),
               "tool_input": {"file_path": str(self.root / path), "content": text}}
        if self.alone and self.rules is None:           # 控えが消えた・書き換わった間の書き込み。認めた版で確かめられないので、人に聞く
            return False
        env = dict(os.environ)
        if any(r.get("lone") and r["tool"] == "Bash" for r in self.running()):          # 無人の命令が動いている間は、その中からの知らせかもしれない
            env["GROWTHNOW_LEAD"] = "1"
        elif edit and self.agent:                       # 担当の Edit は、前の守りが通した後に来る。ここでは、担当の表だけで見る
            env.pop("GROWTHNOW_LEAD", None)
        got = subprocess.run(["bash", ".claude/hooks/run.sh", "guard_write.py"], cwd=HERE.parent, input=json.dumps(inp), capture_output=True, text=True, env=env)
        return got.returncode == 0 and '"deny"' not in got.stdout

    def why(self, path: str, old: str | None, new: str | None) -> str:
        name = "確定の一覧" if path.startswith(TL.LOCKS) else "作り方の定義" if path.startswith("docs/02-design") else \
            "部品の入口" if path.startswith("script/gn/") else "試験の走り方の設定" if path in (*self.runs, PYTEST) else "守りの設定"
        if old is None or new is None:
            return f"{name}が" + ("増えた" if old is None else "無くなった")
        if old.split()[1:] == new.split()[1:]:
            return f"{name}の実行の印が変わった"
        return f"{name}が" + ("リンクに替わった" if new.startswith("120000") else "読めなくなった" if new == "unreadable" else "変わった")

    def tests(self, wait: set[str]) -> list[dict]:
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
            if f in wait:
                self.unsure = True
                continue
            if row and row[2] and w["odd"].get(f) == row[2]:
                continue
            if row and row[2] != sha and self.from_git(f, row[1]):        # 取り寄せた commit の中で、初めから食い違っている（CI が見る）
                w["odd"][f] = row[2]
                continue
            what = "無くなった" if row is None else "読めなくなった" if row[1] == "unreadable" else "変わった" if row[2] != sha else "リンクに替わった"
            out.append({"path": f, "how": "test", "what": f"確定した試験が{what}"})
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
                out.append({"path": f, "how": "name", "what": "同じ中身に 2 つ目の名前（ハードリンク）が付いた"})
        folders = [d for d in self.dirs if d != "." and d not in w["links"] and os.path.islink(d)]
        for d in folders:
            under = [f for f in self.held if f.startswith(d + "/")][:SHOWN]
            out += [{"path": f, "how": "folder", "top": d, "what": f"{what}（{d}）がリンクに替わった"} for f in under or [d] for what in ["置いたフォルダ"]]
        index = list(quick.look(str(self.git_dir / "index"))) if self.git_dir else []
        if index != w["index"]:
            flags = self.hidden()
            new = [f for f in flags if f not in w["flags"]]
            out += [{"path": f, "how": "flag", "what": "Git が変更を見ない印（assume-unchanged・skip-worktree）が付いた"} for f in new]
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
        """Edit・Write が、今書いているパス。終わった後に、その後ろの守りが決める。"""
        return {os.path.relpath(os.path.realpath(r["path"]), self.root) for r in self.running() if r.get("path")}

    # ------------------------------------------------------------ しまう
    def save(self) -> None:
        w = self.was
        w["stat"] = {p: r for p, r in self.seen_now.items() if r}
        self.keep([*self.taken, *([p for p in w["snap"]] if self.first else [])])
        head = self.head()
        if head and not self.unsure and (head != w["head"] or head not in w["heads"]) and all(
                fp in w["seen"].get(p, []) or p not in w["open"] and self.equal(p, self.now.get(p), fp) for p, fp in self.tree(head).items()):
            w["heads"], w["head"] = [*[h for h in w["heads"] if h != head], head][-200:], head
        self.copy()
        had = quick.mark(self.root)
        rules, text = self.seal_rules()
        w["rules"] = rules
        seal, state = pack(w)
        if had[0]:                                  # どこで切れても控えが読めるように、先に、前と後の両方の要約を印に書く
            self.sign(",".join(dict.fromkeys((had[0].split(",")[-1], seal))), ",".join(dict.fromkeys(x for x in (had[2].split(",")[-1], rules) if x)))
        put(self.kept / "state.json", state)
        if text:
            put(self.kept / "rules.json", text)
        self.sign(seal, rules)
        trace, code = quick.trace(str(self.root)), str(self.kept / "code")
        if w["active"] or w["lost"]:
            put(pathlib.Path(trace), "")
        elif os.path.lexists(trace):
            os.unlink(trace)
        paths = list(dict.fromkeys([*self.dirs, *self.seen_now, *self.held, *self.files_in, LOCAL, PYTEST, MARK, quick.ACTIVE, trace,
                                    *(str(self.kept / n) for n in ("state.json", "rules.json")), *(f"{code}/{d}" for d in ("", "tools", "tools/stacks", ".claude/hooks")), *quick.copied(code),
                                    *([str(self.git_dir / x) for x in ("logs/HEAD", "HEAD", "index", "logs/refs/stash")] if self.git_dir else [])]))
        soon = any(r[0] == [0] for r in w["stat"].values()) or self.soon(self.dirs)
        if self.bad or self.unsure or soon or any("\0" in p for p in paths):
            put(self.kept / "quick", "")
        else:
            put(self.kept / "quick", "\0".join([f"{quick.headless()} {quick.total(paths)}", *paths]))

    def sign(self, state: str, rules: str) -> None:
        """控えの要約を、控えとは別の所（印）に書く。"""
        w = self.was
        try:
            put(self.root / MARK, f"{state} {w['head']} {rules}{' lead' * bool(w['active'] or w['lost'])}")
        except OSError:
            pass

    def text(self, path: str) -> str | None:
        """認めた版の中身。無いのが正しい・見つからない時は None。"""
        fp = self.was["snap"].get(path)
        if not fp or fp == "unreadable":
            return None
        if self.now.get(path) == fp and quick.true(fp, data := (self.root / path).read_bytes()):          # 指紋を取った後に替わった中身は使わない
            return data.decode("utf-8", "surrogateescape")
        if data := self.git("cat-file", "blob", fp.split()[1]):
            return data.decode("utf-8", "surrogateescape") if not fp.startswith("120000") else None
        kept = ((self.rules or {}).get("files") or {}).get(path) or ["", None]
        return kept[1] if kept[0] == fp else None

    def seal_rules(self) -> tuple[str, str]:
        """前の守りも読む分（rules.json）の要約と、書く文。中身が前と同じなら、文は空。"""
        w, had = self.was, self.rules or {}
        fps, files = {p: fp for p, fp in w["snap"].items() if quick.ruled(p)}, had.get("files") or {}
        if {p: row[0] for p, row in files.items()} != fps:
            files = {p: [fp, text] for p, fp in fps.items() for text in [self.text(p)] if text is not None}
        doc = {"lead": bool((w["lost"] or w["active"]) and not w["back"]), "back": w["back"][0] if w["back"] else "", "docker": bool(w["docker"] or w["alone"]),
               "told": w["told"], "files": files, "code": w["copied"],
               "open": sorted(p for p in w["open"] if quick.ruled(p) or p.startswith((".claude/hooks/", "tools/")))}
        return (had["seal"], "") if {**doc, "seal": had.get("seal")} == had else pack(doc)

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
        """守りの道具の写し（tools/ の .py と stacks/・hooks の全部）。次からは、前の守りも後ろの守りもこちらが動く。認めた版の中身だけを、1 度起こしてから置く。"""
        w, code = self.was, self.kept / "code"
        mine = {p: fp for p, fp in w["snap"].items() if p.startswith((".claude/hooks/", "tools/stacks/")) or re.fullmatch(r"tools/[^/]+\.py", p)}
        sign = hashlib.sha256(json.dumps(mine, sort_keys=True).encode()).hexdigest()
        at = quick.total(quick.copied(str(code)))
        if sign in (w["code"], w["broken"]) and w["copied"][1]:
            if at == w["copied"][0]:
                return
            if quick.sums(str(code)) == w["copied"][1]:          # 置き場ごと写した案件。中身は同じ
                w["copied"][0] = at
                return
        if sign == w["broken"] or not {"tools/after_guard.py", ".claude/hooks/after_bash.py"} <= mine.keys():
            return
        new, old = self.kept / f"code.{os.getpid()}", self.kept / f"old.{os.getpid()}"
        for p, fp in mine.items():
            if (text := self.text(p)) is None:
                shutil.rmtree(new, ignore_errors=True)
                return
            (new / p).parent.mkdir(parents=True, exist_ok=True)
            (new / p).write_bytes(text.encode("utf-8", "surrogateescape"))
            (new / p).chmod(0o755 if fp.startswith("100755") else 0o644)
        try:
            got = subprocess.run(["bash", ".claude/hooks/run.sh", "after_bash.py"], cwd=new, input='{"hook_event_name": "Probe"}', capture_output=True, text=True,
                                 timeout=30, env=os.environ | {"CLAUDE_PROJECT_DIR": str(self.root)})
            works = got.returncode == 0 and got.stdout.startswith("{")
        except (OSError, subprocess.TimeoutExpired):
            works = False
        if works:
            if code.exists():
                os.replace(code, old)
            os.replace(new, code)
            w["code"], w["broken"] = sign, ""
            w["copied"] = [quick.total(quick.copied(str(code))), quick.sums(str(code))]
        else:
            w["broken"] = sign
            self.news.append(BROKEN)
        shutil.rmtree(new if not works else old, ignore_errors=True)

    # ------------------------------------------------------------ 人が認める・戻す
    def accept(self, paths: list[str]) -> list[str]:
        """今の姿を正しいと認める。一覧を認めると試験の見方も変わるので、続けて見る。"""
        w, done = self.was, []
        for _ in range(4):
            rows = [b for b in self.bad if not paths or {b["path"], clean(b["path"])} & {*paths}]
            for b in rows:
                p = b["path"]
                if b["how"] == "lead":
                    w["lost"], w["back"], w["active"] = "", [], quick.sign()
                elif b["how"] == "file":
                    self.take(p)
                elif b["how"] == "test":
                    w["odd"][p] = (self.read(p) or [0, 0, ""])[2]
                    w["links"] += [p] if os.path.islink(p) else []
                else:
                    w[{"extra": "later", "name": "names", "folder": "links", "flag": "flags"}[b["how"]]].append(b.get("top", p))
                done.append(f"{clean(p)}（{b['what']}）")
            if not rows:
                break
            self.look()
        return done

    def old(self, b: dict) -> tuple[str | None, bytes | None]:
        """正しい姿の (指紋, 中身)。無いのが正しければ (None, None)、中身が見つからなければ (指紋か "", None)。"""
        path = b["path"]
        if b["how"] == "extra" or b["how"] == "folder" and path == b["top"]:
            return None, None
        fp = self.source(path) or "" if path in self.held else self.was["snap"].get(path)
        return fp, self.git("cat-file", "blob", fp.split()[1]) if fp and fp != "unreadable" else None

    def back(self, b: dict, top: pathlib.Path) -> None:
        """1 つを正しい中身に戻す。変えた中身は top に移す。"""
        path, at, (fp, data) = b["path"], self.root / b["path"], self.old(b)
        if b["how"] == "flag":
            for x in ("--no-assume-unchanged", "--no-skip-worktree"):                 # 1 度に 1 つしか効かない
                self.git("update-index", x, "--", path)
            return
        for up in [*reversed(at.parents)]:
            rel = os.path.relpath(up, self.root)
            if not rel.startswith("..") and rel != "." and os.path.lexists(up) and (os.path.islink(up) and rel not in self.was["links"] or not up.is_dir()):
                aside(up, top / rel)
        if os.path.lexists(at):
            aside(at, top / path)
        if fp:
            at.parent.mkdir(parents=True, exist_ok=True)
            if fp.startswith("120000"):
                os.symlink(os.fsdecode(data), at)
            else:
                at.write_bytes(data)
                at.chmod(0o755 if fp.startswith("100755") else 0o644)

    def restore(self, paths: list[str], do: bool) -> list[str]:
        """人に見せる行。do のときだけ戻す。"""
        import difflib
        out, top = [], self.kept / "aside" / time.strftime("%Y%m%d-%H%M%S")
        for b in [b for b in self.bad if {b["path"], clean(b["path"])} & {*paths}]:
            path, (fp, data) = b["path"], self.old(b)
            try:
                have = (self.root / path).read_bytes().decode("utf-8", "replace")
            except OSError:
                have = ""
            out += [f"{clean(path)}: {b['what']}", *difflib.unified_diff((data or b"").decode("utf-8", "replace").splitlines(), have.splitlines(), "前の中身", "今の中身", lineterm="")]
            if b["how"] == "lead":
                out.append("→ 任せ続けるなら印を作り直す。終えるなら、印を消して accept を打つ")
            elif path in (LOCAL, PYTEST):
                out.append("→ ほかの欄もあるファイルなので、差を見て手で直す（守りに効く欄だけを比べている）")
            elif data is None and fp is not None and b["how"] != "flag":
                out.append("→ 前の中身が見つからないので、道具では戻せない")
            elif do:
                self.back(b, top)
                self.was["undone"] = [*self.was["undone"], [path, time.time(), str(top)]][-20:]
                out.append(f"→ 戻した。変えた中身は {top} にある")
        if out and not do:
            out.append("戻すには、同じ命令に --do を付ける")
        return out

    def source(self, path: str) -> str | None:
        """確定の一覧の指紋に合う中身。控えに無ければ、Git の記録から探す。"""
        sha, good = self.held.get(path), self.was["good"].get(path)
        if good and good[0] == sha and not good[1].startswith("120000"):
            return good[1]
        for c in self.line("log", "--all", "-50", "--format=%H", "--", path).split():
            fp = self.tree(c, (path,)).get(path)
            if fp and not fp.startswith("120000") and hashlib.sha256((self.git("cat-file", "blob", fp.split()[1]) or b"").replace(b"\r\n", b"\n")).hexdigest() == sha:
                return fp
        return None


def sealed(kept: pathlib.Path, mark: str = "") -> dict | None:
    """控えの中身。壊れている・印と合わない時は None。"""
    try:
        seal, _, body = (kept / "state.json").read_text(encoding="utf-8").partition("\n")
        return json.loads(body) if seal == hashlib.sha256(body.encode()).hexdigest() and (not mark or seal in mark.split(",")) else None
    except (OSError, ValueError):
        return None


def pack(doc: dict) -> tuple[str, str]:
    """要約と、要約を 1 行目に付けた文。"""
    body = json.dumps(doc)
    seal = hashlib.sha256(body.encode()).hexdigest()
    return seal, f"{seal}\n{body}"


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


def listed(rows: dict) -> str:
    out = [f"- {clean(p)}: {r['what']}（{time.strftime('%m-%d %H:%M', time.localtime(r['at']))}）" for p, r in rows.items()]
    return "\n".join(out[:SHOWN] + ([f"- ほか {len(out) - SHOWN} 件（{CLI} check で全部）"] if len(out) > SHOWN else []))


ASK = "誰の変更か分からない（人が別の画面で直した物かもしれない）。戻さず、消さず、人に伝えて聞く。"
DOCKERS = "人がいない間に、docker の類が変わっている（止めてはいない。人が差を見る）"
BROKEN = "実行の後の守り: 新しい版の守りが動かないので、前の版の写し（.git/growthnow-after/code）で見ている。人が .claude/hooks/ と tools/ の変更を見て直す"


def handle(inp: dict, root: str | None = None, kept: str | None = None) -> dict:
    """hook の 1 回分。何も無ければ空。"""
    root = root or os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or inp.get("cwd") or os.getcwd())
    os.chdir(root)
    event, name, ti = inp.get("hook_event_name") or "", inp.get("tool_name") or "", inp.get("tool_input") or {}
    g = Guard(root, kept or quick.place(root))
    if event == "Probe":                                        # 新しい写しが動くかを、替える前に確かめる
        g.load()
        g.look()
        return {}
    lead, agent = os.environ.get("GROWTHNOW_LEAD") == "1", inp.get("agent_type") or ""
    worker = agent in json.loads((HERE.parent / ".claude/hooks/policy.json").read_text(encoding="utf-8"))["agents"]
    if inp.get("turn") in ("esc", "lead") and not attached():
        return {"systemMessage": f"実行の後の守り: 人の会話からの知らせと確かめられないので、人が戻ったとはみなさない。終えるなら、人が会話の外の端末で印（{quick.ACTIVE}）を消し、{CLI} accept を打つ"}
    with Turn(g.kept):
        g.load()
        g.began, g.session, g.agent = inp.get("began") or {}, str(inp.get("session_id")), agent
        g.entrust(inp)
        g.alone = alone = quick.headless() or bool(os.path.lexists(quick.ACTIVE) or g.was["lost"])
        if event in quick.TURNS:                                # 人が戻った。跡だけをしまう（違いは、次の命令の前に見る）
            g.look()
            g.save()
            return {}
        if event == "ConfigChange" and not alone:
            return {}
        quick.clear(str(g.kept), inp)
        if event == "PostToolUse" and name in EDITS and g.began.get("path"):                 # 前の守りも通った書き込み
            g.edited = os.path.relpath(os.path.realpath(ti.get("file_path") or ti.get("notebook_path") or "."), root)
        g.look()
        ran = event in ("PostToolUse", "PostToolUseFailure") and name == "Bash"
        if ran and (worker or alone) and g.bad and "bad" in g.began and g.rights(g.began["bad"]):
            g.look()
        for p, r in g.was["open"].items() if ran else ():       # この命令の間に見つかった違い。命令の中からこの hook を起こして、知らせ済みにできない
            if p not in g.began.get("bad", []):
                r["told"], r["stopped"] = [], False
        out = answer(g, event, name, str(ti.get("command") or ""), worker, alone, lead, g.session, bool(inp.get("stop_hook_active")))
        inp["bad"] = [b["path"] for b in g.bad]                 # 命令の前からあった違い。後で、この命令が書いた物と分ける
        if event == "Stop" and (alone or g.session not in g.was["told"]) and (rows := g.dockers()):
            g.was["told"] = [] if alone else [*g.was["told"], g.session][-50:]
            g.news.append(f"{DOCKERS}:\n" + "\n".join(f"- {clean(p)}" for p in rows))
        if alone:
            g.was["alone"] = g.session
        elif g.was["alone"]:                                    # 人が戻って初めて見た。無人の間に変わった名前を、ここで控える
            g.dockers()
            g.was["alone"] = ""
        g.save()
    return out | ({"systemMessage": "\n".join([*g.news, *([out["systemMessage"]] if "systemMessage" in out else [])])} if g.news else {})


def answer(g: Guard, event: str, name: str, cmd: str, worker: bool, alone: bool, lead: bool, session: str, active: bool) -> dict:
    """1 度止めて（本体には知らせて）、人に聞かせる。同じパスでは繰り返さない。"""
    rows, pre = g.was["open"], event == "PreToolUse"
    if not (worker or alone):                                   # 人と話している本体。止めない
        new = {p: r for p, r in rows.items() if session not in r["told"]}
        for r in new.values():
            r["told"].append(session)
        show = rows if event == "Stop" else new
        if not show:
            return {}
        text = f"守る物に違いがある:\n{listed(show)}"
        out = {"systemMessage": f"{text}\n{hand(g.root, show)}"}
        return out if event == "Stop" else out | {"hookSpecificOutput": {"hookEventName": event, "additionalContext": f"{text}\n{ASK}同じ違いでは、もう知らせない"}}
    own = {p: r for p, r in rows.items() if p in parts(cmd)} if alone and rows and name == "Bash" and (GITHUB.fullmatch(cmd) or not quiet(cmd)) else {}          # 変わった道具そのものを打つ命令
    free = name in EDITS or name == "Bash" and OPEN.fullmatch(cmd) and not own          # いつも通す
    for p, r in rows.items() if alone else ():
        if not r["told"] and g.named(p) > r["asked"]:
            r["told"].append("(聞いた)")
    ask = {p: r for p, r in rows.items() if not r["told"] and (alone or not r["stopped"])}
    if event == "ConfigChange":
        ask = {p: r for p, r in ask.items() if p.startswith(".claude/")}
    once = not pre and event not in ("Stop", "TaskCompleted", "ConfigChange")                   # 後ろの知らせは、初めの 1 度だけ
    if alone and pre and name == "Bash" and not free and not ask and (run := own or not quiet(cmd) and {p: r for p, r in rows.items() if p.startswith(EXECUTES)}):
        return deny(event, lead, f"実行の後の守り: 守りの道具が変わったまま:\n{listed(run)}\n人が認めるまで、試験・部品の入口・道具など、コードを走らせる命令は打たない。git・読む・Edit と Write（受け箱も）は続けられる。{ASK}", hand(g.root, run))
    if not ask or pre and free or once and all(r["stopped"] for r in ask.values()) or event == "SubagentStop" and active:
        return {}
    for r in ask.values():
        r["stopped"] = True
    where = f"受け箱（{INBOX}）" if lead or not os.environ.get("GROWTHNOW_LOOP") else f"実行の記録（{RECORDS}/ の自分の記録）"
    text = f"実行の後の守り: 守る物に違いがある（命令の書き方に関わらず、結果で見ている）。\n{listed(ask)}\n{ASK}" + (
        f"{where}に、パスの名前を書いて聞くと続けられる（担当は、パスと一緒に呼んだ側へ返す。Edit・Write と読む命令は、今も通る）" if alone else "呼んだ側へ、パスと一緒に返す。同じ違いでは、もう止めない")
    human = hand(g.root, ask) if alone else ""
    if pre:
        return deny(event, lead, text, human)
    return ({"systemMessage": human} if human else {}) | {"decision": "block", "reason": ("[lead-guard] " if lead else "") + text}


def hand(root: pathlib.Path, rows: dict) -> str:
    """人に見せる所（知らせ・会話の始め・受け箱・PR）に出す、人が打つ命令。AI に見せる止めた理由には入れない。"""
    at = os.path.relpath(quick.place(str(root)), root)
    cli = f"uv run python {at}/code/tools/after_guard.py" if any(p.startswith(("tools", ".claude/hooks")) for p in rows) else CLI          # 道具そのものが違えば、写しの側
    names = " ".join(shlex.quote(clean(p)) for p in [*rows][:SHOWN])
    return f"正しい変更なら、人が会話の外の端末で打つ: {cli} accept {names}\n戻すなら: {cli} restore パス（先に差が出る）" + (
        "\n人が任せるのを終えたのなら、会話で /lead 戻り と打つ" if quick.ACTIVE in rows else "")


def parts(cmd: str) -> set[str]:
    """命令の中の道具と、それが読む部品（import をたどる）のパス。"""
    out, todo = set(), re.findall(r"tools/\w+\.py", cmd)
    while todo:
        if (p := todo.pop()) not in out:
            out.add(p)
            text = pathlib.Path(p).read_text(encoding="utf-8", errors="replace") if os.path.isfile(p) else ""
            todo += [f"{d}/{m}.py" for m in re.findall(r"(?m)^\s*(?:import|from) (\w+)", text) for d in ("tools", ".claude/hooks")]
            todo += [f"tools/stacks/{m}.py" for row in re.findall(r"(?m)^\s*from (?:stacks|\.) import ([\w, ]+)", text) for m in re.findall(r"\w+", row)]
            todo += [f"tools/stacks/{m}.py" for m in re.findall(r"(?m)^\s*from (?:stacks\.|\.)(\w+) import", text)]
    return out


def deny(event: str, lead: bool, text: str, human: str = "") -> dict:
    return ({"systemMessage": human} if human else {}) | {"hookSpecificOutput": {"hookEventName": event, "permissionDecision": "deny", "permissionDecisionReason": ("[lead-guard] " if lead else "") + text}}


def quiet(cmd: str) -> bool:
    """コードを走らせない命令だけか。読み切れない形は、走らせるとみなす。"""
    from _shell_text import lex
    if GITHUB.fullmatch(cmd):
        return True
    try:
        words = [*lex(cmd), (";", True)]
    except ValueError:
        return False
    first = True
    for word, mark in words:
        if "$(" in word or "`" in word or word in ("<(", ">("):
            return False
        if mark:
            first = first or word not in ("<", ">", ">>", ">|", "<>", "&>", "&>>", ">&", "<&", "<<<")
        elif first and not re.match(r"\w+=", word):
            if word not in QUIET:
                return False
            first = False
    return True


def remaining(root: pathlib.Path) -> tuple[dict, list, list]:
    """(残っている違い, 人が戻した記録, 人がいない間に変わった docker の類)。守りがまだ動いていない案件では、空。"""
    root, here = os.path.realpath(root), os.getcwd()
    g = Guard(root, quick.place(root))
    if not (g.kept / "state.json").exists():
        return {}, [], []
    os.chdir(root)
    try:
        with Turn(g.kept):
            g.load()
            g.entrust({})
            g.look()
            g.alone = quick.headless() or quick.entrusted(root)
            notes = g.dockers()
    finally:
        os.chdir(here)
    return g.was["open"], g.was["undone"], notes


def session_lines(root: pathlib.Path) -> list[str]:
    """会話の始めの知らせ: 登録が無い・残っている違い・人が戻した物。"""
    try:
        text = (root / ".claude/settings.json").read_text(encoding="utf-8")
    except OSError:
        text = ""
    out = [] if "after_bash" in text else ["- 注意: 実行の後の守り（after_bash）が .claude/settings.json に登録されていないので動いていない。"
                                           "同期の衝突（.harness/conflicts/）の settings.json から、hooks の after_bash の行を人が写す"]
    rows, undone, notes = remaining(root)
    if rows:
        out.append(f"- 守る物に、人の答えを待っている違いがある。{ASK}\n" + re.sub("(?m)^", "  ", f"{listed(rows)}\n{hand(root, rows)}"))
    if notes:
        out.append(f"- {DOCKERS}: " + "・".join(map(clean, notes)))
    return out + [f"- {clean(p)} を人が前の中身に戻した（{time.strftime('%m-%d %H:%M', time.localtime(at))}。変えた中身は {top}）"
                  for p, at, top in undone if time.time() - at < 86400]


PR_HEAD = "<!-- after-guard -->"


def pr_body(root: pathlib.Path, body: str) -> str:
    """PR の本文の終わりに、残っている違いと、無人の枝で変わった docker の類を付ける。"""
    rows, _, notes = remaining(root)
    if not rows and not notes and PR_HEAD not in body:
        return body
    return body.partition(PR_HEAD)[0].rstrip("\n") + (f"\n\n{PR_HEAD}" if rows or notes else "") + (
        f"\n## 人の確かめを待っている、守る物の違い\n\n{listed(rows)}\n\n{hand(root, rows)}\n" if rows else "") + (
        "\n## 人がいない間に変わった docker の類（人が差を見る）\n\n" + "\n".join(f"- {clean(p)}" for p in notes) + "\n" if notes else "")


def pr(g: Guard, base: str) -> list[str]:
    """base と違う守る物。base の最後の直しが 1 行も入っていない物は、取り込みで消えた恐れがあると示す。"""
    g.scan()
    out, also = [], g.notes(base)
    for p in map(os.fsdecode, (g.git("diff", "--name-only", "-z", f"{base}...HEAD") or b"").split(b"\0")):
        if not p or not (p in g.held or g.watched(p) or p in also):
            continue
        last = g.line("log", "-1", "--format=%H", base, "--", p)
        rows = [x[1:].strip() for x in g.line("diff-tree", "-p", "--root", "--no-commit-id", last, "--", p).splitlines() if x[:1] == "+" and x[:3] != "+++"] if last else []
        have = {x.strip() for x in g.line("show", f"HEAD:{p}").splitlines()}
        out.append(f"{clean(p)}" + ("（base の直しが入っていない。取り込みで消えていないか見る）" if any(rows) and not any(x in have for x in rows if x) else ""))
    return out


def attached() -> bool:
    """親の処理をたどると、端末の殻か会話に行き着くか。会話の命令が裏に残した処理は、命令が終わると切り離される。たどれない機械では、行き着くとみなす。"""
    try:
        from stacks import launch
        rows = [*launch.chain()]
    except ImportError:
        return True
    return not rows or any(leads or name in launch.PEOPLE for name, leads, _ in rows) and not any(launch._marked(at) for *_, at in rows)


def main(argv: list[str] | None = None) -> int:
    verb, *rest = (sys.argv[1:] if argv is None else argv) or [""]
    paths = [os.path.normpath(a) for a in rest if a != "--do"]
    if verb not in ("check", "accept", "restore", "pr") or verb == "restore" and not paths or verb == "pr" and (len(rest) != 2 or rest[0] != "--base"):
        print(__doc__)
        return 2
    root = os.path.realpath(os.environ.get("CLAUDE_PROJECT_DIR") or (os.getcwd() if quick.KEPT in HERE.parts else HERE.parent))
    os.chdir(root)
    g = Guard(root, quick.place(root))
    with Turn(g.kept):
        g.load()
        g.entrust({})
        if verb == "pr":
            rows = pr(g, rest[1])
            text = "base と違う守る物（確定したテスト・守り・道具・流れ）。承認の前に差を見る:\n" + "\n".join(f"- {x}" for x in rows) if rows else "base と違う守る物は無い"
            print(text + (f"\n::warning::守る物が base と違う（{len(rows)} 件）。一覧はこの段の記録にある" if rows else ""))
            if rows and (to := os.environ.get("GITHUB_STEP_SUMMARY")):
                with open(to, "a", encoding="utf-8") as f:
                    f.write(text + "\n")
            return 0
        g.look()
        if verb == "check":
            print("\n".join(f"{clean(b['path'])}: {b['what']}" for b in g.bad) or "守る物は変わっていない")
            return 1 if g.bad else 0
        why = ("打てるのは人だけ。会話の外の端末で打つ" if any(os.environ.get(k) for k in ("CLAUDECODE", "GROWTHNOW_LEAD", "GROWTHNOW_LOOP"))
               else "人がいない間の印が残っている。先に会話で /lead 戻り と打ち、その手順で印を外してから打つ" if quick.sign()
               else "会話の命令が動いている。終わってから打つ（取り消した命令の跡なら、会話で何か打つか、10 分待つと消える）" if any(r["tool"] == "Bash" for r in g.running())
               else "人の端末から打った命令と言い切れない（親の処理をたどれない）。会話の外の端末で打つ" if not attached() else "")
        if why:
            print(f"after_guard: {why}", file=sys.stderr)
            return 2
        done = g.accept(paths) if verb == "accept" else g.restore(paths, "--do" in rest)
        print("\n".join((["認めた:"] if verb == "accept" else []) + done) if done else "当たる違いは無い")
        g.look()
        g.save()
    return 0


if __name__ == "__main__":
    for stream in (sys.stdout, sys.stderr):
        stream.reconfigure(errors="backslashreplace")
    sys.exit(main())
