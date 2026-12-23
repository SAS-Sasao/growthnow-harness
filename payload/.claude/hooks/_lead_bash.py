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
RUNNERS = ("uv", "uvx", "pytest", "python", "python3")
SIGNALS = (".claude/state/lead/active", ".claude/state/lead/stop")   # 人がいない印と、止める合図
REMOVERS = ("rm", "mv", "unlink", "truncate", "shred")
PYTEST_VALUE = ("-k", "-m", "-W", "-n", "-r", "--maxfail", "--tb", "--durations", "--junitxml")
PYTEST_DENIED = ("-p", "-c", "-o", "--rootdir", "--confcutdir", "--override-ini", "--pyargs")   # 回る中身を変える
UV_VALUE = ("--with", "--with-editable", "--with-requirements", "--python", "-p", "--extra", "--group", "--env-file",
            "--directory", "--project", "--package", "--index", "--python-preference", "--color")
UV_DENIED = ("--env-file", "--directory", "--project", "--with")   # 走る中身や場所を変える uv run の指定
CODE_ENV = ("PYTHON", "PYTEST", "UV_", "VIRTUAL_ENV=")                                 # 走る中身を変える環境の指定の頭
GH_COMMANDS = ("pr", "issue", "run", "workflow", "repo", "api", "release", "label", "search", "status", "auth", "secret",
               "variable", "cache", "ruleset", "browse", "help", "version")   # これ以外は別名・拡張として止める
GH_SETTINGS = ("secret", "variable")
GH_CHANGES = (("workflow", "disable"), ("workflow", "enable"), ("run", "delete"), ("run", "cancel"),
              ("label", "delete"), ("cache", "delete"))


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
    return [s for s in out if s]


def unwrap(words: list[str]) -> tuple[list[str], list[str]]:
    """(前置きの環境の指定, 前置き（VAR=x・env・timeout N・nohup など）を外した語)。"""
    env, w = [], list(words)
    while w:
        if re.match(r"[A-Za-z_]\w*\+?=", w[0]):
            env.append(w.pop(0))
        elif w[0] == "env":
            w.pop(0)
            while w and w[0].startswith("-"):
                if w.pop(0) in ("-u", "--unset", "-C", "--chdir"):
                    w = w[1:]
        elif w[0] in ("command", "nohup", "exec", "time", "then", "do", "else", "{", "!"):
            w.pop(0)
        elif w[0] == "timeout":
            w.pop(0)
            while w and w[0].startswith("-"):
                w.pop(0)
            w = w[1:]
        else:
            break
    return env, w


def expand(cmd: str, depth: int = 0, inherited: tuple = ()) -> list[tuple[list[str], list[str]]]:
    """区切りごとの (効いている環境の指定, 語)。export した分は後の区切りにも効く。bash -c "…" の中身も続けて足す。"""
    out, exported = [], list(inherited)
    for part in segments(cmd):
        env, words = unwrap(part)
        if not words:                       # VAR=x だけの区切り（後で export され得る）
            exported += env
            continue
        if words[0] == "export":
            exported += [w for w in words[1:] if "=" in w]
            continue
        env = exported + env
        out.append((env, words))
        if words[0].rpartition("/")[2] in SHELLS and depth < 2:
            for i, t in enumerate(words[1:-1], 1):
                if re.fullmatch(r"-\w*c", t):
                    out += expand(words[i + 1], depth + 1, tuple(env))
    return out


def path_reason(cmd: str, depth: int = 0) -> str | None:
    """PATH を差し替えるとき、その理由（書ける場所に置いた偽の git・uv を先に見つけさせられる）。"""
    for part in segments(cmd):
        env, words = unwrap(part)
        if words and words[0] in ("export", "declare", "typeset", "readonly", "local"):
            env += words[1:]
        if any(re.match(r"PATH\+?=", e) for e in env):
            return "PATH を差し替えない"
        if words and words[0].rpartition("/")[2] in SHELLS and depth < 2:
            for i, t in enumerate(words[1:-1], 1):
                if re.fullmatch(r"-\w*c", t) and (reason := path_reason(words[i + 1], depth + 1)):
                    return reason
    return None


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


def rewrite_reason(git: Git, sub: str, args: list[str], where) -> str | None:
    """手元の main を作り直す・動かす・消す形（switch -C・checkout -B・branch -f/-M/-D・update-ref）。"""
    mains, targets = git.mains(where), []
    if sub in ("switch", "checkout"):
        letter = "C" if sub == "switch" else "B"
        for i, a in enumerate(args):
            if a == "--force-create" or re.fullmatch(rf"-[a-z]*{letter}", a):
                targets += args[i + 1:i + 2]
            elif m := re.fullmatch(rf"(?:--force-create=|-[a-z]*{letter})(.+)", a):
                targets.append(m[1])
    elif sub == "branch":
        flags = "".join(a[1:] for a in args if re.fullmatch(r"-[A-Za-z]+", a))
        long = {a for a in args if a.startswith("--")}
        names = [a for a in args if not a.startswith("-")]
        if set(flags) & set("mMcCdD") or long & {"--move", "--copy", "--delete"}:
            targets = names
        elif "f" in flags or "--force" in long:
            targets = names[:1]
    elif sub == "update-ref":
        targets = [a.removeprefix("refs/heads/") for a in args if a.startswith("refs/heads/")][:1]
    hit = next((t for t in targets if t in mains), None)
    return f"手元の {hit} を作り直す・動かす・消す形" if hit else None


def main_git(cmd: str, cwd: pathlib.Path) -> str | None:
    """main を進める push・merge があれば、その理由。"""
    git, where = Git(), pathlib.Path(cwd).resolve()
    for env, words in expand(cmd):
        if words[0] in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
        elif words[0] == "git":
            sub, args, at = parse_git(words, where)
            reason = None
            if sub == "push" and (any(w.startswith(("-c", "--config")) for w in words[1:words.index("push")])
                                  or any(e.startswith("GIT_CONFIG") for e in env)):
                return "設定を差し込んだ git push（-c・GIT_CONFIG）は行き先が変わり得る"
            elif reason := rewrite_reason(git, sub, args, at):
                return reason
            if sub in ("checkout", "switch"):
                switch(git, sub, args, at)
            elif sub == "push":
                reason = push_reason(git, args, at)
            elif sub in ("merge", "pull"):
                reason = merge_reason(git, sub, args, at)
            if reason:
                return reason
    return None


def under(t: str, where, base: pathlib.Path) -> bool:
    return where is not None and "$" not in t and "`" not in t and (where / t).resolve().is_relative_to(base)


def python_reason(args: list[str], where, root: pathlib.Path) -> str | None:
    """python に渡すものが tools/ の道具でも pytest でもないとき、その理由。"""
    rest = list(args)
    while rest:
        a = rest.pop(0)
        if a in ("--version", "-V", "--help", "-h"):
            return None
        if m := re.fullmatch(r"-[bBdEhiIOPqRsSuvx]*m(.*)", a):
            module = m[1] or (rest[0] if rest else "")
            return None if module == "pytest" else f"python -m {module} は走らせない（pytest だけ）"
        if a == "-" or re.match(r"-[a-bd-ln-zA-Z]*c", a):
            return "python にその場のコードを渡さない（-c・標準入力）"
        if a in ("-X", "-W"):
            rest = rest[1:]
        elif not a.startswith("-"):
            return None if under(a, where, root / "tools") else f"python で走らせるのは tools/ の中の道具だけ（{a}）"
    return "python にその場のコードを渡さない（標準入力）"


def uv_command(words: list[str]) -> tuple[list[str], str | None, list[str]]:
    """uv の語を、(uv への指定, 副コマンド, run で走らせる語) に分ける。"""
    opts, sub, rest = [], None, list(words[1:])
    while rest:
        a = rest.pop(0)
        if a.startswith("-") and a != "-":
            opts.append(a)
            if a in UV_VALUE and rest:
                rest.pop(0)
        elif sub is None:
            sub = a
            if sub != "run":
                break
        else:
            return opts, sub, [a, *rest]
    return opts, sub, rest if sub != "run" else []


def command_reason(words: list[str], where, root: pathlib.Path) -> str | None:
    """走らせる 1 つの語の並び（python・pytest・uv run の後ろ）を確かめる。"""
    name = words[0].rpartition("/")[2]
    if re.fullmatch(r"python[\d.]*", name):
        if reason := python_reason(words[1:], where, root):
            return reason
    elif name != "pytest":
        if words[0] == "-" or name in SHELLS:
            return f"uv run で {words[0]} は走らせない"
        if ("/" in words[0] or name.endswith((".py", ".sh"))) and not under(words[0], where, root / "tools"):
            return f"走らせるのは tools/ の中の道具だけ（{words[0]}）"
        return None
    at = next((i for i, w in enumerate(words) if w.rpartition("/")[2] == "pytest" or re.fullmatch(r"-[A-Za-z]*mpytest", w)), None)
    return pytest_reason(words[at + 1:], where, root) if at is not None else None


def gh_reason(cmd: str) -> str | None:
    """gh の別名・拡張、リポジトリと CI の設定や記録を変える形、承認者の名前のコメントが付く形。"""
    for _, words in expand(cmd):
        if words[0].rpartition("/")[2] != "gh":
            continue
        rest, names = list(words[1:]), []
        while rest and len(names) < 2:
            a = rest.pop(0)
            if a in ("-R", "--repo"):
                rest = rest[1:]
            elif not a.startswith("-"):
                names.append(a)
        if names and names[0] not in GH_COMMANDS:
            return f"gh {names[0]} は使わない（別名と拡張は中身が分からない）"
        if names and (names[0] in GH_SETTINGS or tuple(names) in GH_CHANGES):
            return f"gh {' '.join(names[:1] if names[0] in GH_SETTINGS else names)} は使わない（リポジトリと CI の設定・記録は人が変える）"
        if names[:1] in (["pr"], ["issue"]) and names[1:] and names[1] in ("reopen", "close", "review", "merge"):
            if any(re.match(r"-[cbF]|--comment|--body", w) for w in words[1:]):
                return f"gh {' '.join(names)} にコメントや本文を付けない"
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
    if reason := path_reason(cmd):
        return reason
    for env, words in expand(cmd):
        if words[0] in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        head = words[0].rpartition("/")[2]
        if head not in RUNNERS and not re.fullmatch(r"python[\d.]*", head):
            continue
        if any(re.search(r"(^|[/=])\.\.(/|$)", w) for w in words):
            return "パスに .. を書かない"
        if bad := [e.split("=")[0] for e in env if e.startswith(CODE_ENV)]:
            return f"{bad[0]} を付けて走らせない"
        inner = words
        if head == "uvx":
            return "uvx は使わない（外の道具を取ってきて走らせる）"
        if head == "uv":
            opts, sub, inner = uv_command(words)
            if sub == "tool":
                return "uv tool は使わない（外の道具を取ってきて走らせる）"
            if sub != "run":
                continue
            if bad := [o for o in opts if o.startswith(UV_DENIED)]:
                return f"uv run の {bad[0]} は使わない"
            if module := next((o for o in opts if o in ("-m", "--module")), None):
                return f"uv run の {module} は使わない"
        if inner and (reason := command_reason(inner, where, root)):
            return reason
    return None


# tools/ の道具のうち、コマンドに書いた先へ書くもの。指定 → (値がディレクトリか)。位置の引数で指すものは POSITIONAL_OUT
OPTION_OUT = {
    "build_pages.py": {"--out": False},          # 先を消してから作り直すので、rm と同じくディレクトリそのものを見る
    "deploy_gate.py": {"--out": False},
    "diagrams.py": {"--out": False},
    "flow_sheet.py": {"--out": False},
    "office_export.py": {"--out": True},
    "render.py": {"--out": True},
    "render_slides.py": {"--out": True},         # template だけはファイル
    "usage_report.py": {"--out": False, "--records": True},
    "visual_check.py": {"--out": True},
}
# 道具 → (書き先になる位置の引数の番号, 値を取る指定, その引数を読む前に要る副コマンド)
POSITIONAL_OUT = {
    "convert_xls.py": (1, (), None),
    "review_sheet.py": (1, ("--name", "--id", "--root", "--days", "--today"), "new"),
    "wbs_sheet.py": (0, ("--plan",), None),
}
UNREADABLE = "?/"     # 変数の展開や行き先の分からない cd で、書き先が読めない印（どの置き場所にも当たらない）


def script_name(word: str) -> str:
    """走らせる道具のファイル名（tools/x.py・x.py・-m tools.x の形）。"""
    if word.startswith("tools.") and "/" not in word:
        return word.split(".")[1] + ".py"
    return word.rpartition("/")[2]


def tool_outputs(cmd: str, cwd: pathlib.Path) -> list[tuple[str, bool]]:
    """tools/ の道具が、引数で指した先に書くもの。[(絶対パス。読めなければ ?/ の形, ディレクトリか)]。
    コマンドに書いた指定と位置の引数だけを見る。plan.json などのファイルの中で指す先は、ここでは分からない。"""
    out, where = [], pathlib.Path(cwd).resolve()
    for _, words in expand(cmd):
        head = words[0].rpartition("/")[2]
        if head in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        runner = head in ("uv", "uvx", "xargs") or re.fullmatch(r"python[\d.]*", head)
        at = next((i for i, w in enumerate(words) if (i == 0 or runner)
                   and (script_name(w) in OPTION_OUT or script_name(w) in POSITIONAL_OUT)), None)
        if at is None:
            continue
        name, args, base = script_name(words[at]), words[at + 1:], where
        if "--directory" in words[:at]:
            base = move(base, words[words.index("--directory") + 1])

        def add(value: str, is_dir: bool) -> None:
            if "$" in value or "`" in value or base is None:
                out.append((UNREADABLE + value, False))
            else:
                out.append(((base / pathlib.Path(value).expanduser()).resolve().as_posix(), is_dir))

        for i, a in enumerate(args):
            option, eq, value = a.partition("=")
            if len(option) <= 2 or not option.startswith("--"):
                continue
            for full, is_dir in OPTION_OUT.get(name, {}).items():
                if full.startswith(option) and (eq or i + 1 < len(args)):      # argparse は省略形（--ou）も受ける
                    add(value if eq else args[i + 1], is_dir and not (name == "render_slides.py" and "template" in args))
        if name in POSITIONAL_OUT:
            index, takes, sub = POSITIONAL_OUT[name]
            found, rest = [], list(args)
            while rest:
                a = rest.pop(0)
                if a.startswith("-") and a != "-":
                    if "=" not in a and len(a) > 2 and any(t.startswith(a) for t in takes):
                        rest = rest[1:]
                else:
                    found.append(a)
            if (sub is None or found[:1] == [sub]) and len(found) > index:
                add(found[index], False)
    return out


def signal_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path) -> str | None:
    """人がいない印・止める合図を消す（移す）コマンドなら、その理由。"""
    where, root = pathlib.Path(cwd).resolve(), pathlib.Path(root).resolve()
    for _, words in expand(cmd):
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
