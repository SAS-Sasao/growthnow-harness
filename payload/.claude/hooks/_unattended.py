"""人がいない間に走らせてよい物の表（guard_bash が使う。標準ライブラリだけで動く）。

誰の何を止めるか: 人がいない間の AI が、自分で書ける場所に置いた物を走らせて、ほかの守りを通らずに動くこと。
壁の置き場: 命令の名前の表。危ない名前を足していく形でなく、**表に無い名前は止める**（新しい言語・道具が出ても同じに止まる）。
限り: 文字の照合なので、うっかりと近道を止める層である。表にある道具が読む設定や、試験・画面の組み立てが読み込む src/ の中身は見ない。
最後の守りは枝の保護と人の承認。"""
import fnmatch
import itertools
import pathlib
import re
import shutil
import subprocess
from typing import NamedTuple

from _lead_bash import GH_COMMANDS, RUNNERS, SHELLS, located, move, moved, placed, run_targets, segments, shell_args, strip_prefix, under, unwrap
from _shell_text import LITERAL, read_shell

# そのまま通す名前。中で別の物を走らせる指定を持つ道具は、ここでなく CHECKS に置く
KNOWN = frozenset("""
: [ [[ ]] } break case cd continue declare dirs done echo esac exit export false fi for getopts let local popd printf pushd pwd
read readonly return shift test trap true type typeset ulimit umask unset wait which command
base64 basename cat chmod cksum cmp column comm cp curl cut date df diff dirname du egrep expand fc-list fgrep file find fmt fold
free grep gunzip gzip head hexdump hostname iconv id join jq kill ln ls lsof md5sum mkdir mktemp mv nl nproc od paste pdfinfo
pdftoppm pdftotext pg_isready pgrep pkill ps readlink realpath rev rm rmdir seq sha1sum sha256sum shasum sleep ss stat strings sync tac
tail tee touch tr tree truncate uname unexpand uniq unlink unzip uptime w wc who whoami xxd yes zcat
""".split())
SYSTEM_BIN = ("/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin")
VERSION_ONLY = ("--version", "-version", "-v", "-V", "--help")
SCRIPTS = "docker"                       # tools/ の外で、シェルで走らせてよい台本（*.sh）の置き場。書けるのは担当 env-engineer だけ
ENTRY = "script/gn"                      # 部品の入口（作り方の定義）。人が承認して main に入った物だけを走らせる
OPTION_RUNS = {"sort": "--compress-program", "split": "--filter"}      # 後ろの値を走らせる指定
# 後ろで走る物や、読む設定を差し替える環境の指定。値が SAFE_VALUES なら通す
RUN_ENV = re.compile(r"NODE_(?!ENV$)\w+|(npm|NPM)_\w+|BASH_ENV|BASH_FUNC_.*|SHELLOPTS|BASHOPTS|PROMPT_COMMAND|PS4|LD_\w+|DYLD_\w+"
                     r"|GIT_(?!(AUTHOR|COMMITTER)_|CEILING_DIRECTORIES$|TERMINAL_PROMPT$|OPTIONAL_LOCKS$)\w+|\w*(PAGER|EDITOR|BROWSER|ASKPASS)"
                     r"|VISUAL|HOME|XDG_\w+|ZDOTDIR|ENV|CDPATH|LESS(OPEN|CLOSE)|COMPOSE_(?!PROJECT_NAME$|PROFILES$)\w+|DOCKER_(?!BUILDKIT$)\w+")
SAFE_VALUES = ("", "cat", "true", ":")
MARK = re.compile(r"GROWTHNOW_\w+")                      # 人がいない間の目印。外す・書き換える形は、値によらず止める
ASSIGNED = re.compile(RUN_ENV.pattern + "|PATH|" + MARK.pattern)        # 代入のほかの形（for・read・printf -v など）で入れると、止める名前
# 名前[式] の式を数として読む（その中の $( ) が走る）組み込みのコマンド
COUNTS = ("let", "test", "[", "[[", "printf", "read", "unset", "wait", "mapfile", "readarray", "getopts")
DECLARES = ("export", "declare", "typeset", "readonly", "local")

GIT_SUBS = frozenset("""
add apply archive am bisect blame branch cat-file check-attr check-ignore checkout cherry cherry-pick clean clone commit config count-objects
describe diff diff-index diff-tree fetch for-each-ref format-patch fsck gc grep hash-object help init log ls-files ls-remote ls-tree merge
merge-base merge-tree mv name-rev notes patch-id prune pull push range-diff read-tree rebase reflog remote reset restore rev-list rev-parse
revert rm shortlog show show-ref stash status stripspace submodule switch symbolic-ref tag update-index update-ref var version worktree
write-tree
""".split())
GIT_FLAGS = ("--no-pager", "-P", "-p", "--paginate", "--no-optional-locks", "--no-replace-objects", "--literal-pathspecs")
GIT_KEYS = re.compile(r"(core\.(quotepath|autocrlf|eol|filemode)|color\..+|user\.(name|email)|advice\..+|init\.defaultbranch|log\..+|gc\.auto"
                      r"|diff\.(renames|renamelimit|algorithm|context)|push\.default|fetch\.prune|pull\.(ff|rebase)|branch\..+|remote\.[^.]+\.(url|fetch))",
                      re.I)
GIT_PLAIN = re.compile(r"core\.(repositoryformatversion|bare|logallrefupdates|ignorecase|precomposeunicode|symlinks|filemode)", re.I)
# 別のコマンドを走らせる指定を受ける副コマンド
GIT_TAKES = ("archive", "bisect", "clone", "config", "fetch", "grep", "init", "ls-remote", "pull", "push", "rebase", "submodule")
GIT_RUNS = ("--exec", "--upload-pack", "--receive-pack", "--open-files-in-pager", "--template")
GIT_SHORT = {"rebase": "x", "grep": "O", "clone": "cu"}      # 副コマンドごとの、後ろの値を走らせる短い指定
NPM_SCRIPT = re.compile(r"(typecheck|build|test|lint|format|dev|preview|e2e)(:[\w-]+)*")
NPM_FLAGS = ("-s", "--silent", "--no-audit", "--no-fund", "--if-present", "--ignore-scripts", "--prefer-offline", "--omit=dev", "-D",
             "--save-dev", "--package-lock-only", "-E", "--save-exact", "--json")
NPM_READS = ("view", "info", "ls", "list", "outdated", "audit", "why", "explain", "help")
NPM_PACKAGE = re.compile(r"(@[\w.-]+/)?[A-Za-z0-9][\w.-]*(@[\w.^~<>=-]+)?")       # レジストリの名前と版。場所・URL・git は通さない
COMPOSE_SUBS = frozenset("up down ps logs config build restart stop start pull exec run version ls top port images rm kill create events stats wait".split())
COMPOSE_VALUE = ("-p", "--project-name", "--profile", "--ansi", "--progress")
DOCKER_SUBS = frozenset("ps images inspect logs stop start restart rm stats version info top port exec wait".split())
DOCKER_LISTS = ("network", "volume", "image", "container", "context", "system")      # 読む副コマンドだけ
MOUNTS = re.compile(r"-[A-Za-z]*v[A-Za-z]*|-v.*|--volume.*|--mount.*|--privileged.*|--cap-add.*|--device.*")
SED_PLAIN = re.compile(r"[\d,;$~+\sp]+")
VARIABLE = re.compile(r"\$(?:\{(\w+|[@*#?$!-])\}|\{([^}]*)\}|(\d|[A-Za-z_]\w*|[@*#?$!-]))")       # 名前だけ・${…} の中で値を変える形・名前だけ
NUMBERS = ("#", "?", "$", "!", "-")                      # 数か決まった字だけが入る変数
DEPTH = 5
SIMPLE = re.compile(r"[\w./:,@%+-]*")                    # そのまま文に入れても、区切りや引用符にならない値
LETTERS = {"1", "e", "w", "r", "1e"}                     # 英数字だけの値。sed の e・w・r になる場合も試す
CHOICES = 256                                            # 変数の値の組み合わせを、これより多くは試さない

# uv の指定。表に無い指定と、場所・ファイルを指す値は止める（読む設定・走らせる Python・取り寄せ先が変わる）
UV_FLAGS = frozenset("""
--frozen --locked --no-sync --check --quiet --verbose --no-progress --offline --no-cache --upgrade --all-extras --all-groups --all-packages --dev --no-dev
--only-dev --no-default-groups --no-install-project --no-install-workspace --no-editable --exact --inexact --reinstall --refresh --isolated --active
--no-hashes --no-header --no-annotate --no-emit-project --no-emit-workspace --invert --outdated --universal --dry-run --only-installed --all-versions
--clear --allow-existing --seed --no-config --no-env-file --raw --version --help --short
""".split())
UV_SHORT = frozenset("qvnUVh")
UV_VALUES = ("--extra", "--no-extra", "--group", "--no-group", "--only-group", "--package", "--upgrade-package", "-P", "--upgrade-group", "--reinstall-package",
             "--refresh-package", "--no-install-package", "--no-emit-package", "--prune", "--depth", "--color", "--format", "--output-format",
             "--resolution", "--prerelease", "--exclude-newer", "--optional", "--bounds", "--bump")
UV_PLAIN = re.compile(r"[\w.,:@=<>~!+\[\]-]+")
UV_PYTHON = re.compile(r"((cpython|pypy|python)[@-]?)?\d+(\.\d+)*[a-z]?")
UV_SUBS = {"run": None, "sync": (), "lock": (), "tree": (), "export": (), "version": (), "help": None, "venv": (".venv",),
           "pip": ("list", "show", "freeze", "check", "tree"), "python": ("list", "find", "dir", "install"), "cache": ("dir",)}
DOCKER_RUN_VALUES = {"-u": r"\$.*|\d+(:\d+)?", "--tmpfs": r"/[\w./-]+(:[\w=,]+)?", "-w": r"/\w+", "--name": r"[\w.-]+"}

# ---------------------------------------------------------------- 変数の値（同じコマンドの中で入れた分だけを読む）
class At(NamedTuple):
    """1 つのコマンドを確かめるときに要るもの。values は 変数の名前 → 入り得る値（読めなければ None）。"""
    where: pathlib.Path | None
    root: pathlib.Path
    values: dict
    functions: set


def shown(text: str) -> str:
    return text.replace(LITERAL, "$")


def refer(m: re.Match) -> tuple[str | None, str]:
    """変数の (名前, 値を変える指定)。${a%%:*} なら (a, %%:*)。読めない形の名前は None。"""
    if m[2] is None:
        return m[1] or m[3], ""
    base = re.match(r"([A-Za-z_]\w*)(?=[#%/])", m[2])
    return (base[1], m[2][base.end():]) if base else (None, m[2])


def changed(value: str, how: str) -> str | None:
    """値に ${a%…}・${a#…}・${a/…/…} を当てた結果。読めない指定なら None。"""
    if re.search(r"[$\\'\"`\ue000]", how):
        return None
    if m := re.fullmatch(r"(//?)([^*?\[/#%][^*?\[/]*)/([^/]*)", how):
        return value.replace(m[2], m[3], -1 if m[1] == "//" else 1)
    if m := re.fullmatch(r"(%%?|##?)([^\[]+)", how):
        front, cuts = m[1][0] == "#", range(len(value) + 1)                     # 切り取る長さ。2 つ重ねなら長い方から
        for n in reversed(cuts) if len(m[1]) == 2 else cuts:
            piece, left = (value[:n], value[n:]) if front else (value[len(value) - n:], value[:len(value) - n])
            if fnmatch.fnmatchcase(piece, m[2]):
                return left
        return value
    return None if how else value


def unread(text: str, values: dict) -> str | None:
    """text に入る変数のうち、値が読めないもの。このコマンドの中で入れていない変数は空とみなす。"""
    for m in VARIABLE.finditer(text):
        name, how = refer(m)
        if name is None:
            if not re.fullmatch(r"#\w+", how):                     # ${#a} は数
                return m[0]
        elif name.isdigit() or name in ("@", "*"):
            if "@" in values:
                return m[0]
        elif name in NUMBERS:
            continue
        elif name not in values:
            if re.fullmatch(r"_(\d+|q)", name) or how and changed("", how) is None:
                return m[0]
        elif values[name] is None or any(changed(v, how) is None for v in values[name]):
            return m[0]
    return None


def choices(args: list[str], values: dict, split: bool) -> list[list[str]] | None:
    """読める変数に値を入れた語の並び（値の組み合わせの分だけ）。split なら、空白の入った値を語に分ける。多すぎれば None。"""
    names = sorted({n for a in args for m in VARIABLE.finditer(a) if values.get(n := refer(m)[0])})
    if not names:
        return [args]
    sets = [sorted(values[n]) for n in names]
    if len(names) > 8 or len(list(itertools.islice(itertools.product(*sets), CHOICES + 1))) > CHOICES:
        return None
    out = []
    for row in itertools.product(*sets):
        now, filled = dict(zip(names, row)), []

        def fill(m: re.Match) -> str:
            name, how = refer(m)
            value = changed(now[name], how) if name in now else None
            return m[0] if value is None else value

        for a in args:
            b = VARIABLE.sub(fill, a)
            filled += b.split() if split and b != a else [b]
        out.append(filled)
    return out


def output(piece: str) -> set | None:
    """$( ) の中の文が出し得る値。数・日付・英数字だけを出すと分かる形のほかは None。"""
    last = next(iter(segments(piece)[-1:]), [])
    if last[:2] in (["tr", "-dc"], ["tr", "-cd"]) and len(last) == 3 and re.fullmatch(r"(A-Z|a-z|0-9|\[:alnum:\])+", last[2]):
        return LETTERS
    return {"1"} if number(piece) else None


def number(piece: str) -> bool:
    """$( ) の中の文が、数か日付だけを出すか。"""
    rows = [w for w in (unwrap(p)[1] for p in segments(piece)) if w]
    if not rows:
        return False
    (head, *args), first = rows[-1], rows[0]
    plain = [a for a in first[1:] if not a.startswith("-")]
    return (head == "nproc" or head == "wc" and all(a.startswith("-") for a in args)
            or head == "grep" and any(re.fullmatch(r"-[A-Za-z]*c[A-Za-z]*", a) for a in args)
            or head == "seq" and all(a.isdigit() for a in args) or head == "id" and args in (["-u"], ["-g"])
            or head == "date" and all(re.fullmatch(r"\+(%[-_0]?[A-Za-z]|[-:/. T])*", a) for a in args)
            or first[0] == "grep" and len(plain) == 2 and any(re.fullmatch(r"-[A-Za-z]*n[A-Za-z]*", a) for a in first)
            and head == "cut" and args in (["-d:", "-f1"], ["-d", ":", "-f", "1"], ["-f1", "-d:"]))


def assigned(plain: str, inner: list[str], outer: dict, functions: set) -> tuple[dict, set]:
    """(変数の名前 → 入り得る値, 代入の形（名前=値）でなく入れる名前)。"""
    values, other = {k: v for k, v in outer.items() if not re.fullmatch(r"_\d+", k)}, set()
    values.update({f"_{i}": output(p) for i, p in enumerate(inner)})

    def add(name: str, words: list[str] | None) -> None:
        old = values.get(name, set())
        rows = [] if words is None or any(unread(w, values) for w in words) else [choices([w], values, False) for w in words]
        if old is None or not rows and words != [] or None in rows:
            values[name] = None
            return
        values[name] = old | {VARIABLE.sub("1", r[0]) for row in rows for r in row}
        if len(values[name]) > CHOICES:
            values[name] = None

    for _ in range(2):                                            # 繰り返しの 2 周目では、後ろで入れた値も効く
        for part in segments(plain):
            env, words = unwrap(part)
            head, args = (words[0], words[1:]) if words else ("", [])
            for w in [e for e in env if not e.startswith("@")] + ([a for a in args if "=" in a] if head in DECLARES else []):
                name, _, value = w.partition("=")
                add(name.rstrip("+"), None if name.endswith("+") else [value])
            odd = []
            if head in ("for", "select") and args:
                odd = args[:1]
                items = [re.sub(r"\{\d+\.\.\d+\}", "1", a) for a in args[2:]]
                add(args[0], items if args[1:2] == ["in"] and not any(re.search(r"[*?\[{]", a) for a in items) else None)
            elif head in ("read", "mapfile", "readarray", "getopts"):
                odd = [a for a in args if re.fullmatch(r"[A-Za-z_]\w*", a)]
            elif head == "printf" and args[:1] and args[0].startswith("-v"):
                odd = [args[0][2:] or (args[1:] or [""])[0]]
            for name in odd:
                other.add(name)
                if head not in ("for", "select"):
                    add(name, None)
        for name in re.findall(r"\$\{(\w+):?=", plain):
            other.add(name)
            add(name, None)
    if functions or any(w[:1] == ["set"] and any(not re.match(r"[-+][A-Za-z]", a) and a != "pipefail" for a in w[1:]) for w in segments(plain)):
        values["@"] = None
    return values, other


def expression(text: str, at: At) -> str | None:
    """sed・awk の式。入る値が読めない・式の全部が後から決まるなら None。値の分からない所は 1 とみなす。"""
    if unread(text, at.values) or VARIABLE.search(text) and not VARIABLE.sub("", text).strip("; \t\n"):
        return None
    return shown(VARIABLE.sub("1", text))


# ---------------------------------------------------------------- 中で別の物を走らせる指定を持つ道具
def awk_reason(name: str, args: list[str], at: At) -> str | None:
    rest = list(args)
    while rest and rest[0].startswith("-") and rest[0] != "-":
        a = rest.pop(0)
        if a == "--":
            break
        if a in ("-F", "-v"):
            rest = rest[1:]
        elif not a.startswith(("-F", "-v")):
            return f"{name} の {a} は使わない（式はそのまま書く）"
    code = expression(rest[0], at) if rest else None
    if code is None:
        return f"{name} の式が読めない。式はそのまま書く（値は -v 名前=値 で渡す）"
    if re.search(r"\bsystem\s*\(", code):
        return f"{name} の中から別のコマンドを走らせない（system）"
    code, last, i = code.replace("\\\n", " "), "", 0
    while i < len(code):                                         # 文字列と正規表現を除いて、外へ渡す形だけを探す
        c = code[i]
        if c == "#":
            i = code.find("\n", i) if "\n" in code[i:] else len(code)
            continue
        word = re.match(r"[A-Za-z_]\w*", code[i:])
        regex = c == "/" and not re.match(r"[\w)\]$]", last)
        if c == '"' or regex:
            m = re.compile(r'"(\\.|[^"\\])*"' if c == '"' else r"/(\\.|\[\^?\]?[^\]]*\]|[^/\\\[])*/", re.S).match(code, i)
            if m is None:
                return f"{name} の式が読み切れない"
            i, last = m.end(), ")"
            continue
        if word:
            i, last = i + word.end(), "" if word[0] in ("print", "printf", "return", "in", "exit", "case", "do", "else") else "x"
            continue
        if code.startswith("||", i):
            i, last = i + 2, ""
            continue
        if code[i:i + 2] in ("++", "--"):                          # 後ろの / は割り算
            i, last = i + 2, ")"
            continue
        if c in "|@":
            return f"{name} の中から別のコマンドへ渡さない（{c}）"
        last = last if c in " \t" else c
        i += 1
    return None


SED_LONG = ("--expression", "--file", "--line-length", "--in-place", "--quiet", "--silent", "--debug", "--follow-symlinks", "--null-data",
            "--zero-terminated", "--posix", "--regexp-extended", "--separate", "--unbuffered", "--sandbox", "--version", "--help")


def sed_reason(name: str, args: list[str], at: At) -> str | None:
    scripts, rest, files, extended = [], list(args), [], False
    while rest:
        a = rest.pop(0)
        if a == "--":
            files += rest
            break
        if a.startswith("--"):
            key, eq, value = a.partition("=")
            full = [o for o in SED_LONG if o.startswith(key)]
            if len(full) != 1:
                return f"{name} の {key} は読めない"
            if full[0] == "--file":
                return f"{name} の式をファイルから読まない（式はそのまま書く）"
            if full[0] in ("--expression", "--line-length") and not eq:
                value = rest.pop(0) if rest else ""
            if full[0] == "--expression":
                scripts.append(value)
            extended = extended or full[0] == "--regexp-extended"
        elif a.startswith("-") and a != "-":
            for i, c in enumerate(a[1:], 1):                      # まとめた短い指定。e・l は値を取り、i は残りが写しの名前
                if c == "f":
                    return f"{name} の式をファイルから読まない（式はそのまま書く）"
                if c not in "nErszubeli":
                    return f"{name} の -{shown(c)} は読めない"
                extended = extended or c in "Er"
                if c in "el":
                    value = a[i + 1:] or (rest.pop(0) if rest else "")
                    scripts += [value] * (c == "e")
                if c in "eli":
                    break
        else:
            files.append(a)
    if not scripts:
        if not files:
            return f"{name} の式が読めない。式はそのまま書く"
        scripts = files[:2] if files[0] == "" else files[:1]      # sed -i '' 式（macOS の書き方）
    read = [expression(s, at) for s in scripts]
    if None in read:
        return f"{name} の式に入る値が読めない。式と値はそのまま書く（行の番号は wc -l・grep -n などの数なら入れられる）"
    if all(SED_PLAIN.fullmatch(s) for s in read):
        return None
    try:                # 式の読み取りは sed 自身に任せる。--sandbox は e・w・r のある式を、走らせずに断る（GNU sed。e の無い sed には無い指定）
        p = subprocess.run(["sed", "--sandbox", "-n", *["-E"] * extended, *[x for s in read for x in ("-e", s)]], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=5, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C.UTF-8"})
    except (OSError, subprocess.TimeoutExpired):
        return f"{name} の式を確かめられない"
    if "sandbox mode" in p.stderr:
        return f"{name} の中から別のコマンドを走らせない・ほかのファイルを読み書きしない（e・r・w）"
    if p.returncode and not re.search(r"(illegal|invalid|unrecognized) option", p.stderr):
        return f"{name} の式が誤りで読めない（{p.stderr.strip()[:80]}）"
    return None


def git_key(pair: str) -> bool:
    key, _, value = pair.partition("=")
    return bool(GIT_KEYS.fullmatch(key)) or (key.lower().endswith(("pager", "editor")) and value in SAFE_VALUES)


def git_place_reason(place: pathlib.Path | None, root: pathlib.Path) -> str | None:
    """案件の中に別に置いた git の置き場（書ける場所に作れる）が、設定や hook で別の物を走らせる形なら、その理由。"""
    while place is not None and place != root and place.is_relative_to(root):
        own = place / ".git"
        if own.is_file():
            own = (place / own.read_text(encoding="utf-8", errors="replace").partition("gitdir:")[2].strip()).resolve()
            if not own.is_relative_to(root) or own.is_relative_to(root / ".git"):
                return None                                       # 本体の作業場所（worktree・submodule）
        elif not own.exists():
            own = place if (place / "HEAD").is_file() and (place / "objects").is_dir() else None
        if own is not None:
            p = subprocess.run(["git", "config", "--file", str(own / "config"), "--null", "--list"], capture_output=True, text=True, cwd=root)
            keys = [row.replace("\n", "=", 1) for row in p.stdout.split("\0") if row]
            hooks = [h for h in (own / "hooks").glob("*") if h.suffix != ".sample"]
            if p.returncode or hooks or (own / "commondir").exists() or any(not GIT_PLAIN.fullmatch(k.partition("=")[0]) and not git_key(k) for k in keys):
                return f"{place.relative_to(root)} に置いた git の置き場の設定・hook が読めない（別の物を走らせ得る）"
            return None
        place = place.parent
    return None


def git_reason(name: str, args: list[str], at: At) -> str | None:
    rest, where = list(args), at.where
    while rest and rest[0].startswith("-"):
        a = rest.pop(0)
        if a in ("--version", "--help", "-v", "-h"):
            return None
        if a == "-C":
            where = move(where, rest.pop(0) if rest else "$")
        elif a.startswith("-c"):
            pair = a[2:] or (rest.pop(0) if rest else "")
            if not git_key(pair):
                return f"git の設定（{pair.partition('=')[0]}）を差し込まない"
        elif a not in GIT_FLAGS:
            return f"git の {a} は使わない"
    sub, rest = (rest[0], rest[1:]) if rest else ("", [])
    if sub and sub not in GIT_SUBS:
        return f"git {shown(sub)} は、走らせてよい副コマンドの表に無い（別名と拡張は中身が分からない）"
    if reason := git_place_reason(where, at.root):
        return reason
    flags = [a for a in rest[:rest.index("--") if "--" in rest else len(rest)] if a.startswith("-")]
    for a in flags:
        key = a.partition("=")[0]
        if len(key) > 2 and any(o.startswith(key) for o in GIT_RUNS) or (
                sub in GIT_SHORT and re.match(rf"-[a-zA-Z]*[{GIT_SHORT[sub]}]", a)):
            return f"git {sub} の {key} は別のコマンドを走らせるので使わない"
    if (sub in GIT_TAKES or sub in GIT_SHORT) and (a := hidden(rest, at.values)):
        return f"git {sub} に、読めない値（{shown(a)}）を渡さない。値をそのまま書く"
    found = [a for a in rest if not a.startswith("-")]
    if (sub == "bisect" and found[:1] == ["run"]) or (sub == "submodule" and found[:1] == ["foreach"]):
        return f"git {sub} {found[0]} は別のコマンドを走らせるので使わない"
    if sub == "config" and not any(a.startswith(("--get", "--list", "--unset")) or a == "-l" for a in flags) \
            and found[:1] not in (["get"], ["list"]):
        found = found[1:] if found[:1] == ["set"] else found
        if {"-e", "--edit"} & set(flags) or (len(found) > 1 and not git_key("=".join(found[:2]))):
            return f"git の設定（{(found or ['編集'])[0]}）を変えない"
    return None


def gh_cli_reason(name: str, args: list[str], at: At) -> str | None:
    sub = next((a for i, a in enumerate(args) if not a.startswith("-") and args[i - 1:i] not in (["-R"], ["--repo"])), "")
    if sub and sub not in GH_COMMANDS:
        return f"gh {sub} は使わない（別名と拡張は中身が分からない）"
    return "gh から git へ指定（-- の後ろ）を渡さない" if "--" in args else None


def uv_reason(name: str, args: list[str], at: At) -> str | None:
    """uv の指定と副コマンド。run の後ろで走らせる物は run_targets と scan が見る。"""
    rest, sub, names = list(args), "", []
    while rest:
        a = rest.pop(0)
        key, eq, value = a.partition("=")
        if not a.startswith("-"):
            names, sub = names + [a] * bool(sub), sub or a
            if sub not in (*UV_SUBS, "add", "remove"):
                return f"uv {shown(sub)} は、走らせてよい副コマンドの表に無い"
            if sub == "run" and names:
                return None
        elif key in ("-p", "--python"):
            value = value if eq else rest.pop(0) if rest else ""
            if not UV_PYTHON.fullmatch(value):
                return f"uv の {key} に場所を渡さない（{shown(value)}）。版の番号だけ"
        elif key in UV_VALUES:
            value = value if eq else rest.pop(0) if rest else ""
            if not UV_PLAIN.fullmatch(value):
                return f"uv の {key} の値（{shown(value)}）が読めない"
        elif not (a in UV_FLAGS or re.fullmatch(r"-[A-Za-z]+", a) and set(a[1:]) <= UV_SHORT):
            return f"uv の {key} は使わない（読む設定・場所・取り寄せ先が変わる）"
    allowed = UV_SUBS.get(sub, None)
    if sub in ("add", "remove"):
        bad = next((n for n in names if not UV_PLAIN.fullmatch(n) or n.startswith(".") or "@" in n), None)
    elif sub == "python":
        bad = next((n for i, n in enumerate(names) if n not in allowed if not (i and UV_PYTHON.fullmatch(n))), None)
    else:
        bad = None if allowed is None else next((n for i, n in enumerate(names) if n not in allowed and not (i and sub == "pip" and UV_PLAIN.fullmatch(n))), None)
    return f"uv {sub} に {shown(bad)} は渡さない（場所・URL・ファイルからは入れない）" if bad else None


def npm_reason(name: str, args: list[str], at: At) -> str | None:
    rest, found, where, root = list(args), [], at.where, at.root
    while rest and rest[0] != "--":
        a = rest.pop(0)
        if a in ("--prefix", "-C") or a.startswith("--prefix="):
            where = move(where, a.partition("=")[2] or (rest.pop(0) if rest else "$"))
        elif not a.startswith("-"):
            found.append(a)
        elif a not in NPM_FLAGS and a not in VERSION_ONLY:
            return f"npm の {a} は使わない"
    sub, names = (found[0], found[1:]) if found else ("", [])
    if not sub or sub in NPM_READS:
        return None
    if where is None or where not in (root, root / "src") and where.parent != root / "src":
        return "npm を走らせるのは、依存の定義を env-engineer が書く場所（案件の根・src・src の直下）だけ。cd や --prefix の先をそのまま書く"
    if sub in ("ci", "install", "i", "add", "uninstall", "remove", "update", "outdated"):
        bad = next((n for n in names if not NPM_PACKAGE.fullmatch(n)), None)
        return f"npm {sub} で場所・URL（{bad}）から入れない" if bad else None
    if sub in ("run", "run-script"):
        sub, names = (names[0], names[1:]) if names else ("", [])
        if not sub:
            return None                                           # 名前を書かなければ一覧が出るだけ
    elif sub not in ("test", "t"):
        return f"npm {sub} は使わない。npm run の決まった名前だけ"
    if sub != "t" and not NPM_SCRIPT.fullmatch(sub):
        return f"npm run {sub} は決まった名前（typecheck・build・test・lint・format・dev・preview・e2e と、その後ろに : で続く名前）でない"
    extra = names + [a for a in rest[1:] if a not in ("--run", "-t")]
    bad = next((a for a in extra if a.startswith("-") or unread(a, at.values)), None)
    return f"npm run {sub} に {shown(bad)} を渡さない（読む設定や動きが変わる）" if bad else None


def docker_run_reason(rest: list[str], at: At) -> str | None:
    """docker run は、依存の lock を作る形（node の image に src の下の 1 つだけを見せ、npm install か ci を打つ）だけを通す。"""
    other, place = "docker run は使わない。環境は docker compose（compose.yaml）で動かす", None
    while rest and rest[0].startswith("-"):
        a = rest.pop(0)
        value = "" if a == "--rm" else rest.pop(0) if rest else ""
        if a == "-v":
            source, _, target = re.sub(r"^\$(PWD|\{PWD\})(?=/)", ".", value).partition(":")
            place = move(at.where, source)
            if place is None or place.parent != at.root / "src" or not re.fullmatch(r"/\w+", target):
                return other
        elif a != "--rm" and not (a == "-e" and value.startswith("npm_config_cache=/")) and not re.fullmatch(DOCKER_RUN_VALUES.get(a, r"(?!)"), value):
            return other
    if place is None or len(rest) < 3 or not re.fullmatch(r"node:\d[\w.-]*", rest[0]) or rest[1] != "npm" or rest[2] not in ("install", "ci"):
        return other
    return npm_reason("npm", rest[2:], at._replace(where=place))


def docker_reason(name: str, args: list[str], at: At) -> str | None:
    if args and args[0] in VERSION_ONLY:
        return None
    sub, rest, where, root = args[0] if args else "", list(args[1:]), at.where, at.root
    if sub in DOCKER_LISTS:
        return None if rest[:1] and rest[0] in ("ls", "list", "inspect", "df", "info", "show") else f"docker {sub} は読むだけにする"
    if sub == "run":
        return docker_run_reason(rest, at)
    if sub != "compose":
        if sub and sub not in DOCKER_SUBS:
            return f"docker {sub} は使わない。環境は docker compose（compose.yaml）で動かす"
        return "docker exec の --privileged は使わない" if sub == "exec" and "--privileged" in rest else None
    while rest and rest[0].startswith("-"):
        a = rest.pop(0)
        if a in VERSION_ONLY:
            return None
        key, eq, value = a.partition("=")
        if key in ("-f", "--file"):
            value = value if eq else rest.pop(0) if rest else "$"
            path = (where / value).resolve() if where is not None and "$" not in value else None
            if path is None or not (path.parent in (root, root / ".devcontainer") and re.fullmatch(r"(docker-)?compose[\w.-]*\.ya?ml", path.name)
                                    or path.is_relative_to(root / "docker")):
                return f"docker compose に渡すのは、案件の根・docker/・.devcontainer/ の compose のファイルだけ（{value}）"
        elif key in COMPOSE_VALUE:
            rest = rest if eq else rest[1:]
        else:
            return f"docker compose の {a} は使わない"
    if rest and rest[0] not in COMPOSE_SUBS:
        return f"docker compose {rest[0]} は使わない"
    if rest and rest[0] in ("run", "exec"):           # 中で走る物は見ない（置いた物が見えるのは compose.yaml が決めた所だけ）
        for a in rest[1:]:
            if not a.startswith("-") and not re.search(r"=|:|^\d+$|^/", a):
                break
            if MOUNTS.fullmatch(a):
                return f"docker compose {rest[0]} の {a} は使わない（手元の場所や権限を足す）"
    return None


def shell_reason(name: str, args: list[str], at: At) -> str | None:
    """シェルに渡す台本。-c の中身は scan が読む。"""
    if args[:1] == ["-n"] and not any(a.startswith(("-", "+")) for a in args[1:]) or args[:1] and args[0] in VERSION_ONLY[:1]:
        return None                                               # 文法の確かめだけで、走らせない
    if any(a.lstrip("-").startswith(("rcfile", "init-file")) for a in args if a.startswith("-")):
        return f"{name} に読み込むファイルを指定しない"
    if any(re.fullmatch(r"-[A-Za-z]*k[A-Za-z]*", a) for a in args[:2]):
        return f"{name} の -k は使わない（後ろの語が環境の指定になる）"
    if shell_args([name, *args])[0] is not None:
        return None
    rest = list(args)
    while rest and re.fullmatch(r"-[eulxvf]+o?|-o", rest[0]):
        rest = rest[2 if rest[0].endswith("o") else 1:]
    if not rest or rest[0].startswith(("-", "+")):
        return f"{name} の {rest[0] if rest else '標準入力'} は読み切れない"
    if under(rest[0], at.where, at.root / "tools") or (rest[0].endswith(".sh") and under(rest[0], at.where, at.root / SCRIPTS)):
        return None
    return f"{name} で走らせるのは tools/ と docker/ の中の台本だけ（{rest[0]}）"


def source_reason(name: str, args: list[str], at: At) -> str | None:
    file = args[0] if args else ""
    ok = file == "/dev/null" or under(file, at.where, at.root / "tools") or (at.where is not None and at.where / file == at.root / ".venv/bin/activate")
    return None if ok else f"読み込んで走らせるのは tools/ の中の台本だけ（{file or '空'}）"


def hidden(args: list[str], values: dict) -> str | None:
    """頭が読めない値の引数（指定かもしれない）。-- の後ろは指定にならない。"""
    return next((a for a in args[:args.index("--") if "--" in args else len(args)] if (m := VARIABLE.match(a)) and unread(m[0], values)), None)


def option_reason(name: str, args: list[str], at: At) -> str | None:
    if a := hidden(args, at.values):
        return f"{name} に、読めない値（{shown(a)}）を渡さない。-- の後ろに書くか、値をそのまま書く"
    hit = next((a for a in args if len(a.partition("=")[0]) > 2 and OPTION_RUNS[name].startswith(a.partition("=")[0])), None)
    return f"{name} の {hit} は別のコマンドを走らせるので使わない" if hit else None


def set_reason(name: str, args: list[str], at: At) -> str | None:
    bad = any(re.fullmatch(r"-[A-Za-z]*k[A-Za-z]*", a) or a == "keyword" for a in args)
    return "set -k は使わない（後ろの語が環境の指定になる）" if bad else None


def jobs_reason(name: str, args: list[str], at: At) -> str | None:
    return "jobs -x は後ろのコマンドを走らせるので使わない" if any(re.match(r"-\w*x", a) for a in args) else None


def playwright_reason(name: str, args: list[str], at: At) -> str | None:
    return None if args[:1] in (["install"], ["--version"]) else "playwright は install だけ。画面の試験は pytest で回す"


def arch_reason(name: str, args: list[str], at: At) -> str | None:
    return "arch の後ろに走らせる物を書かない" if args else None       # macOS の arch は、後ろのコマンドを走らせる


CHECKS = {"awk": awk_reason, "gawk": awk_reason, "mawk": awk_reason, "sed": sed_reason, "gsed": sed_reason, "git": git_reason, "gh": gh_cli_reason,
          "uv": uv_reason, "npm": npm_reason, "docker": docker_reason, "source": source_reason, ".": source_reason, "playwright": playwright_reason,
          "arch": arch_reason, "set": set_reason, "jobs": jobs_reason, **{n: option_reason for n in OPTION_RUNS}, **{n: shell_reason for n in SHELLS}}
ONE_WORD = (awk_reason, sed_reason)                              # 式は、値を入れた後も 1 つの語のまま読む


# ---------------------------------------------------------------- 本体
def unmarks(name: str) -> bool:
    """その名前を外すと、人がいない間の目印が外れるか（後から決まる名前と、全部を外す * も）。"""
    return name == "*" or bool(MARK.match(name) or re.search(r"[$`]", name))


def env_reason(env: list[str]) -> str | None:
    for e in env:
        name, _, value = e.partition("=")
        if name == "@apart":
            return f"{value} は、人がいない間は使わない（処理の一覧や根を分けると、ほかの守りから見えなくなる）"
        if MARK.fullmatch(name.rstrip("+")) or name == "@unset" and unmarks(value):
            return "人がいない間の目印（GROWTHNOW_ の環境変数）を、外したり書き換えたりしない"
        if RUN_ENV.fullmatch(name.rstrip("+")) and value not in SAFE_VALUES:
            return f"{name} を付けて走らせない（後ろで走る物や読む設定が変わる）"
    return None


def later_reason(words: list[str]) -> str | None:
    """前置きだけで決まる理由: 別の名前空間・別の根（後ろに何も書かなければシェルが起きる）と、xargs・parallel の後ろの名前が渡す物で決まる形（xargs env など）。
    何も書かない xargs は写すだけ。"""
    if reason := env_reason([e for e in unwrap(words)[0] if e.startswith("@apart=")]):
        return reason
    i = next((i for i, w in enumerate(words) if w.rpartition("/")[2] in ("xargs", "parallel")), None)
    if i is None or unwrap(words)[1]:
        return None
    name = words[i].rpartition("/")[2]
    if name == "parallel" or strip_prefix(name, words[i + 1:], []):
        return f"{name} で走らせる物の名前が後から決まる形は読めない。コマンドをそのまま書く"
    return None


# 早めの止め: 部品の入口を中で走らせる道具 → 入口を走らせない副命令。打つ前に、直し方の分かる知らせを出すためにある。
# 止める壁は tools/stacks/launch.py（起こす直前に同じ照らしをする）なので、道具を足しても、ここに足さなくてよい
ENTRY_TOOLS = {"tools/stacks/environment.py": ("check", "down")}
LAUNCH = "tools/stacks/launch.py"


def approved(root: pathlib.Path, head: str, runs) -> str | None:
    """入口の置き場所が main の記録（人が承認した物）と同じなら空の文、違えばその理由。
    作り方の定義の無い案件と、runs(定義の読み手) が偽（入口を走らせない）なら None。入口が読む隣のファイルもあるので、置き場所の全部で見る。"""
    from _definition import entry_changed, own
    try:
        g = own(root)
    except Exception as e:
        return f"作り方の定義が使えないので、入口を打たない（{e}）"
    if g is None or not runs(g):
        return None
    if (off := entry_changed(root)) is None:
        return ""
    return f"{ENTRY}/ の入口（{shown(head)}）が、main に入った物と違う（人の承認の前。{off}）。入口の変更は、定義の PR で先に入れる"


def entry_reason(head: str, where: pathlib.Path, root: pathlib.Path) -> str | None:
    """部品の入口を打ってよければ空の文、だめならその理由。定義に無い部品の入口なら None（ほかの台本と同じに見る）。"""
    return approved(root, head, lambda g: g.entry((where / head).resolve().relative_to(root.resolve()).as_posix()))


def tool_reason(words: list[str], at: At) -> str | None:
    """入口を走らせる道具（ENTRY_TOOLS）で、承認の前の入口を走らせる形なら、その理由。道具のファイルがあるかは見ず、書いた名前だけで決める。"""
    names = {pathlib.PurePosixPath(t).stem: t for t in (*ENTRY_TOOLS, LAUNCH)}
    runner = re.fullmatch(r"python[\d.]*", words[0].rpartition("/")[2])
    i = next((i for i, w in enumerate(words) if (i == 0 or runner) and (w.endswith(".py") or i and words[i - 1] == "-m")), None)
    tool = None if i is None else names.get(re.split(r"[/.]", words[i].removesuffix(".py"))[-1])
    if tool is None:
        return None
    if tool == LAUNCH:
        return f"{tool} は道具が中で使う物なので、直に打たない"
    if any(len(a) > 2 and "--past".startswith(a) for a in words[i + 1:]):
        return f"{tool} の --past は、赤の見直しの道具が中で付ける指定なので、直に打たない"
    args, given, roots = words[i + 1:], [], []
    while args:
        a = args.pop(0)
        if not a.startswith("-"):
            given.append(a)
        elif a not in ("-h", "--help"):
            key, eq, value = a.partition("=")
            value = value if eq else args.pop(0) if args else ""
            roots += [value] * (len(key) > 2 and "--root".startswith(key))
    if len(given) == 1 and given[0] in ENTRY_TOOLS[tool] or words[i + 1:] in (["-h"], ["--help"]):
        return None
    for r in roots:
        if at.where is None or re.search(r"[$`~]", r) or (at.where / r).resolve() != at.root:
            return f"{tool} の --root に、この案件の外（{shown(r)}）を書かない。そこの入口は、main の記録と比べられない"
    return approved(at.root, tool, lambda g: any("bundle" not in c.data for c in g.d.components)) or None


def head_reason(env: list[str], words: list[str], at: At) -> str | None:
    """1 つのコマンドの名前が、走らせてよい物か。"""
    head, args, where, root = words[0], words[1:], at.where, at.root
    name = head.rpartition("/")[2]
    if head.startswith("$") or "{}" in head:
        return f"走らせる物の名前（{shown(head)}）が後から決まる形は読めない。コマンドをそのまま書く"
    if reason := tool_reason(words, at):
        return reason
    if "/" in head:
        if under(head, where, root / "tools"):
            return None
        if under(head, where, root / ENTRY) and (reason := entry_reason(head, where, root)) is not None:
            return reason or None
        if name.endswith(".sh") and under(head, where, root / SCRIPTS):
            return f"docker/ の台本は、bash を付けて打つ（bash {head}）"
        place = (where / head).parent if where is not None else pathlib.Path(head).parent
        if str(pathlib.Path(head).parent) not in SYSTEM_BIN and place != root / ".venv/bin":
            return f"場所を書いて走らせるのは tools/ の中の道具だけ（{shown(head)}）"
    python = re.fullmatch(r"python[\d.]*", name)
    if any(e.startswith("@args=") for e in env) and (name in RUNNERS or name in CHECKS or name == "find" or python):
        return f"{name} に渡す物が後から決まる形（xargs など）は読めない。対象を書いて打つ"
    if name == "unset" and any(map(unmarks, args)):
        return "人がいない間の目印（GROWTHNOW_ の環境変数）を、外したり書き換えたりしない"
    if name in KNOWN or name in RUNNERS and name != "uv" or python:      # python・pytest が走らせる物は run_targets が見る
        return None
    if "/" not in head and (name in at.functions and shutil.which(name) is None or len(args) == 1 and args[0] in VERSION_ONLY):
        return None
    if name.endswith(".py") and under(head, where, root / "tools"):        # cd tools && uv run x.py
        return None
    if name in CHECKS:
        rows = choices(args, at.values, CHECKS[name] not in ONE_WORD)
        if rows is None:
            return f"{name} に渡す値の組み合わせが多く、読み切れない。分けて打つ"
        return next((r for row in rows if (r := CHECKS[name](name, row, at))), None)
    return (f"{shown(name)} は、人がいない間に走らせてよい物の表に無い。通るのは、tools/ の道具（uv run python tools/…）・tests/ の pytest・"
            "npm run の決まった名前（typecheck・build・test など）・docker compose・読む命令。ほかに要る物は受け箱の「聞きたいこと」にする")


def unknown_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path) -> str | None:
    """人がいない間に走らせてよい物の表に無い物があれば、その理由。"""
    return scan(cmd, At(pathlib.Path(cwd).resolve(), pathlib.Path(root).resolve(), {}, set()), 0)


def value_reason(plain: str, values: dict, other: set) -> str | None:
    """変数の入れ方・使い方で、PATH・読む設定・走る物が変わる形。"""
    if name := next((n for n in sorted({*other, *filter(MARK.fullmatch, values)}) if ASSIGNED.fullmatch(n)), None):
        return f"{name} を差し替えない（後ろで走る物や読む設定が変わる）"
    told = [w for part in segments(plain) if (words := unwrap(part)[1]) and words[0] in COUNTS + DECLARES for w in words[1:]]
    if re.search(r"\$\{[^}]*@P\}", plain) or any(re.search(r"\w\[.*(\ue000\(|`)", v, re.S) for vs in (told, *values.values()) for v in vs or ()):
        return "変数の中身を走らせる形は読めない。コマンドをそのまま書く"
    for words in segments(plain):
        words = unwrap(words)[1]                                  # 値を書かない export と declare は located に出てこない
        if words and words[0] in DECLARES:
            if words[0] != "export" and any(re.match(r"-[A-Za-z]*n", w) for w in words[1:]):
                return f"{words[0]} -n（名前の読み替え）は読めない"
            if reason := env_reason([w if "=" in w else w + "=?" for w in words[1:]]):
                return reason
    return None


def scan(text: str, at: At, depth: int) -> str | None:
    found = read_shell(text) if depth < DEPTH else None
    if found is None:
        return "引用符・括弧・heredoc・case のどれかが読み切れない、または入れ子が深い。分けて打つ"
    plain, inner = found
    functions = at.functions | set(re.findall(r"(?:^|[\s;&|(){}])([A-Za-z_][\w-]*)\s*\(\s*\)", plain))
    values, other = assigned(plain, inner, at.values, functions)
    at = at._replace(functions=functions, values=values)
    if reason := value_reason(plain, values, other):
        return reason
    easy = {k: v for k, v in values.items() if v and all(SIMPLE.fullmatch(x) for x in v)} if re.search(r"\b(uv|uvx|pytest|python)", plain) else {}
    rows = choices([plain], easy, False) or [[plain]]
    if reason := next((r for row in rows if (r := run_targets(row[0], at.where, at.root))), None):
        return reason
    spots = {}                                                    # $( ) の番号 → その文が走る場所
    for words, where in placed(plain, at.where):
        if reason := later_reason(words):
            return reason
        spots.update({int(n): where for w in words for n in re.findall(r"\$\{_(\d+)\}", w)})
    for env, words, where in located(plain, at.where, shells=False):
        here = at._replace(where=moved(env, where))
        if reason := env_reason(env) or head_reason(env, words, here):
            return reason
        code = shell_args(words)[0] if words[0].rpartition("/")[2] in SHELLS else None
        if words[0] == "trap" and words[1:2] != ["-"]:
            code = next(iter(words[1:]), None)
        if not code:
            continue
        if words[0] != "trap":                                    # 位置の引数（$1 など）は、後ろに書いた語になる
            here = here._replace(values={**values, "@": None})
        rows = None if unread(code, values) else choices([code], values, False)
        if rows is None:
            return "シェルに渡す文に入る値が読めない。コマンドをそのまま書く"
        if reason := next((r for row in rows if (r := scan(shown(row[0]), here, depth + 1))), None):
            return reason
    still = None if re.search(r"\b(cd|pushd|popd)\b", plain) else at.where       # 場所の跡が無い文は、途中で場所が変わると分からない
    return next((r for i, piece in enumerate(inner) if (r := scan(piece, at._replace(where=spots.get(i, still)), depth + 1))), None)
