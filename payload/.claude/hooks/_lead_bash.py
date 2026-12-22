"""案件リードの守りのうち、文字の並びでは決まらないもの（guard_bash が使う。標準ライブラリだけで動く）。

コマンドを引用符と区切りで分け、cd・git -C・直前の git switch を追って、git push と merge の行き先を今の枝まで解く。
読み切れない形（変数の展開・今の枝が分からない）は止める側に倒す。"""
import fnmatch
import pathlib
import re
import shlex
import subprocess

SHELLS = ("bash", "sh", "zsh")
PUSH_VALUE = ("-o", "--push-option", "--receive-pack", "--exec", "--repo")
RUNNERS = ("uv", "pytest", "python", "python3")
SIGNALS = (".claude/state/lead/active", ".claude/state/lead/stop")   # 人がいない印と、止める合図
REMOVERS = ("rm", "mv", "unlink", "truncate", "shred")
PYTEST_VALUE = ("-k", "-m", "-W", "-n", "-r", "--maxfail", "--tb", "--durations", "--junitxml")
PYTEST_DENIED = ("-p", "-c", "-o", "--rootdir", "--confcutdir", "--override-ini", "--pyargs")   # 回る中身を変える


def segments(cmd: str) -> list[list[str]]:
    """区切り（; && || | 括弧・改行）で分けた語の並び。行き先の指定（> < と、その先）は除く。"""
    text = cmd.replace("\\\n", " ").replace("\n", " ; ")
    try:
        lex = shlex.shlex(text, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        tokens = list(lex)
    except ValueError:                      # 引用符が閉じていない（heredoc など）
        tokens = re.findall(r"[;&|()<>]+|[^\s;&|()<>]+", text)
    out, cur, skip = [], [], False
    for t in tokens:
        if skip:
            skip = False
        elif re.fullmatch(r"[;&|()]+", t):
            out.append(cur)
            cur = []
        elif re.fullmatch(r"[<>&|]*[<>][<>&|]*", t):
            if cur and cur[-1].isdigit():
                cur.pop()
            skip = True
        else:
            cur.append(t)
    out.append(cur)
    return [unwrap(s) for s in out if s]


def unwrap(words: list[str]) -> list[str]:
    """前置き（VAR=x・env・timeout N・nohup など）を外す。"""
    w = list(words)
    while w:
        if re.match(r"[A-Za-z_]\w*=", w[0]) or w[0] in ("env", "command", "nohup", "exec", "time"):
            w.pop(0)
        elif w[0] == "timeout":
            w.pop(0)
            while w and w[0].startswith("-"):
                w.pop(0)
            w = w[1:]
        else:
            break
    return w


def expand(cmd: str, depth: int = 0) -> list[list[str]]:
    """segments に、bash -c "…" の中身を続けて足す。"""
    out = []
    for s in segments(cmd):
        out.append(s)
        if s and s[0] in SHELLS and depth < 2:
            for i, t in enumerate(s[1:-1], 1):
                if re.fullmatch(r"-\w*c", t):
                    out += expand(s[i + 1], depth + 1)
    return out


def move(where: pathlib.Path | None, to: str) -> pathlib.Path | None:
    if where is None or to == "-" or "$" in to or "`" in to:
        return None
    return (where / pathlib.Path(to).expanduser()).resolve()


class Git:
    """場所ごとの今の枝（コマンドの中で切り替えた分を含む）。"""

    def __init__(self) -> None:
        self.switched: dict[pathlib.Path, str | None] = {}

    @staticmethod
    def read(where: pathlib.Path, *a: str) -> str | None:
        try:
            p = subprocess.run(["git", *a], cwd=where, capture_output=True, text=True, timeout=10)
        except (OSError, subprocess.TimeoutExpired):
            return None
        return p.stdout.strip() if p.returncode == 0 else None

    def branch(self, where: pathlib.Path | None) -> str | None:
        """今の枝。分からなければ None。"""
        if where is None:
            return None
        if where in self.switched:
            return self.switched[where]
        return self.read(where, "branch", "--show-current") or None

    def mains(self, where: pathlib.Path | None) -> set[str]:
        ref = self.read(where, "symbolic-ref", "--short", "refs/remotes/origin/HEAD") if where else None
        return {"main", ref.removeprefix("origin/")} if ref else {"main"}


def parse_git(words: list[str], where: pathlib.Path | None) -> tuple[str, list[str], pathlib.Path | None]:
    """git の (副コマンド, 引数, 働く場所)。"""
    rest = words[1:]
    while rest and rest[0].startswith("-"):
        opt = rest.pop(0)
        if opt in ("-C", "-c", "--git-dir", "--work-tree", "--namespace") and rest:
            value = rest.pop(0)
            if opt == "-C":
                where = move(where, value)
    return (rest[0], rest[1:], where) if rest else ("", [], where)


def switch(git: Git, sub: str, args: list[str], where: pathlib.Path | None) -> None:
    if where is None or "--" in args:
        return
    for i, a in enumerate(args[:-1]):
        if a in ("-b", "-B", "-c", "-C", "--create", "--force-create", "--orphan"):
            git.switched[where] = args[i + 1]
            return
    if "--detach" in args:
        git.switched[where] = "(detached)"
        return
    names = [a for a in args if a == "-" or not a.startswith("-")]
    if not names:
        return
    name = names[0]
    if name in ("-", "@{-1}") or "$" in name:
        git.switched[where] = None
    elif sub == "switch" or (len(names) == 1 and not (where / name).exists()):
        git.switched[where] = name


def destination(git: Git, spec: str, where, mains: set[str]) -> str | None:
    """push の 1 つの refspec が main に当たるか読めないとき、その理由。"""
    spec = spec.lstrip("+")
    if spec == ":" or "*" in spec or "$" in spec or "`" in spec:
        return f"行き先が読めない形（{spec}）"
    src, colon, dst = spec.partition(":")
    dst = dst if colon else src
    if dst in ("HEAD", "@"):
        dst = git.branch(where)
        if dst is None:
            return "今の枝が分からないまま HEAD を push する"
    elif not colon and where and git.read(where, "config", "push.default") == "upstream":
        up = git.read(where, "rev-parse", "--abbrev-ref", f"{dst}@{{upstream}}") or ""
        dst = up.partition("/")[2] or dst
    dst = dst.removeprefix("refs/heads/").removeprefix("heads/")
    return f"行き先が {dst}" if dst in mains else None


def push_reason(git: Git, args: list[str], where) -> str | None:
    mains = git.mains(where)
    names, rest, repo = [], list(args), False
    while rest:
        a = rest.pop(0)
        if a in ("--all", "--mirror", "--branches"):
            return f"{a} は main も送る"
        if a in PUSH_VALUE:
            repo = repo or a == "--repo"
            rest = rest[1:]
        elif a.startswith("--repo="):
            repo = True
        elif not a.startswith("-"):
            names.append(a)
    specs = names if repo else names[1:]
    if specs:
        return next((r for s in specs if (r := destination(git, s, where, mains))), None)
    branch = git.branch(where)           # 引数の無い push は、今の枝の行き先
    if branch is None:
        return "今の枝が分からないまま、行き先を書かずに push する"
    if branch in mains:
        return f"今の枝が {branch}"
    if where in git.switched:
        return None
    if git.read(where, "config", "push.default") == "matching":
        return "push.default が matching で main も送る"
    target = git.read(where, "rev-parse", "--abbrev-ref", "@{push}") or ""
    return f"push の行き先が {target}" if target.partition("/")[2] in mains else None


def merge_reason(git: Git, sub: str, args: list[str], where) -> str | None:
    """main にいる間の merge・pull で、origin の main より先のものを取り込むとき。"""
    mains = git.mains(where)
    if git.branch(where) not in mains or {"--abort", "--quit"} & set(args):
        return None
    names = [a for a in args if not a.startswith("-")]
    if sub == "pull":
        names = names[1:]
    same = mains | {f"origin/{m}" for m in mains}
    other = [n for n in names if n not in same]
    if other or "--continue" in args:
        return f"main にいて {' '.join(other) or '続き'} を取り込む"
    return None


def main_git(cmd: str, cwd: pathlib.Path) -> str | None:
    """main を進める push・merge があれば、その理由。"""
    git, where = Git(), pathlib.Path(cwd).resolve()
    for words in expand(cmd):
        if words[0] in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
        elif words[0] == "git":
            sub, args, at = parse_git(words, where)
            reason = None
            if sub in ("checkout", "switch"):
                switch(git, sub, args, at)
            elif sub == "push":
                reason = push_reason(git, args, at)
            elif sub in ("merge", "pull"):
                reason = merge_reason(git, sub, args, at)
            if reason:
                return reason
    return None


def pytest_reason(args: list[str], where, root: pathlib.Path) -> str | None:
    """pytest の対象が tests/ の外のとき、その理由（書ける場所に置いたファイルを走らせないため）。"""
    tests, targets, rest = root / "tests", [], list(args)
    while rest:
        a = rest.pop(0)
        if a.startswith(PYTEST_DENIED) and not a.startswith(("--co", "--cov")):
            return f"pytest の {a} は使わない"
        if a in PYTEST_VALUE:
            rest = rest[1:]
        elif not a.startswith("-"):
            targets.append(a.split("::")[0])
    if where is None:
        return "どこで pytest を回すか分からない"
    if not targets:
        return None if where == root or where.is_relative_to(tests) else f"{where} で対象を書かずに pytest を回す"
    for t in targets:
        if "$" in t or "`" in t or not (where / t).resolve().is_relative_to(tests):
            return f"pytest の対象が tests/ の外（{t}）"
    return None


def run_targets(cmd: str, cwd: pathlib.Path, root: pathlib.Path) -> str | None:
    """uv run・python・pytest で走らせるものが、書ける場所の抜け道になるとき、その理由。"""
    where, root = pathlib.Path(cwd).resolve(), pathlib.Path(root).resolve()
    for words in expand(cmd):
        if words[0] in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        head = words[0].rpartition("/")[2]
        if head not in RUNNERS:
            continue
        if any(re.search(r"(^|[/=])\.\.(/|$)", w) for w in words):
            return "パスに .. を書かない"
        at = next((i for i, w in enumerate(words) if w.rpartition("/")[2] == "pytest"), None)
        if at is not None and (reason := pytest_reason(words[at + 1:], where, root)):
            return reason
    return None


def signal_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path) -> str | None:
    """人がいない印・止める合図を消す（移す）コマンドなら、その理由。"""
    where, root = pathlib.Path(cwd).resolve(), pathlib.Path(root).resolve()
    for words in expand(cmd):
        head = words[0].rpartition("/")[2]
        if head in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        if not (head in REMOVERS or (head == "find" and "-delete" in words) or words[:2] == ["git", "clean"]):
            continue
        for w in words[1:]:
            if w.startswith("-") or where is None:
                continue
            path = (where / w).resolve()
            if not path.is_relative_to(root):
                continue
            rel = path.relative_to(root).as_posix()
            hit = [s for s in SIGNALS if rel == "." or s.startswith(rel + "/") or fnmatch.fnmatch(s, rel)]
            if hit:
                return f"{hit[0]} を消す（移す）"
    return None
