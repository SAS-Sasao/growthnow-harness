"""人がいない間に走らせてよい物の表（guard_bash が使う。標準ライブラリだけで動く）。

誰の何を止めるか: 人がいない間の AI が、自分で書ける場所に置いた物を走らせて、ほかの守りを通らずに動くこと。
壁の置き場: 命令の名前の表。危ない名前を足していく形でなく、**表に無い名前は止める**（新しい言語・道具が出ても同じに止まる）。
限り: 文字の照合なので、うっかりと近道を止める層である。表にある道具が読む設定や、試験・画面の組み立てが読み込む src/ の中身は見ない。
最後の守りは枝の保護と人の承認。"""
import pathlib
import re
import shutil
import subprocess

from _lead_bash import RUNNERS, SHELLS, expand, move, moved, segments, shell_args, under, unwrap

# そのまま通す名前。中で別の物を走らせる指定を持つ道具は、ここでなく CHECKS に置く
KNOWN = frozenset("""
: [ [[ ]] } break case cd continue declare dirs done echo esac exit export false fi for getopts jobs let local popd printf pushd pwd
read readonly return set shift test trap true type typeset ulimit umask unset wait which command
arch base64 basename cat chmod cksum cmp column comm cp curl cut date df diff dirname du egrep expand fc-list fgrep file find fmt fold
free gh grep gunzip gzip head hexdump hostname iconv id join jq kill ln ls lsof md5sum mkdir mktemp mv nl nproc od paste pdfinfo
pdftoppm pdftotext pg_isready pgrep pkill ps readlink realpath rev rm rmdir seq sha1sum sha256sum shasum sleep ss stat strings sync tac
tail tee touch tr tree truncate uname unexpand uniq unlink unzip uptime w wc who whoami xxd yes zcat
""".split())
SYSTEM_BIN = ("/bin", "/usr/bin", "/usr/local/bin", "/sbin", "/usr/sbin", "/opt/homebrew/bin")
VERSION_ONLY = ("--version", "-version", "-v", "-V", "--help")
SCRIPTS = "docker"                       # tools/ の外で、シェルで走らせてよい台本（*.sh）の置き場。書けるのは担当 env-engineer だけ
OPTION_RUNS = {"sort": "--compress-program", "split": "--filter"}      # 後ろの値を走らせる指定
# 後ろで走る物や、読む設定を差し替える環境の指定。値が SAFE_VALUES なら通す
RUN_ENV = re.compile(r"NODE_(?!ENV$)\w+|(npm|NPM)_\w+|BASH_ENV|BASH_FUNC_.*|SHELLOPTS|BASHOPTS|PROMPT_COMMAND|PS4|LD_\w+|DYLD_\w+"
                     r"|GIT_(?!(AUTHOR|COMMITTER)_|CEILING_DIRECTORIES$|TERMINAL_PROMPT$|OPTIONAL_LOCKS$)\w+|\w*(PAGER|EDITOR|BROWSER|ASKPASS)"
                     r"|VISUAL|LESS(OPEN|CLOSE)|COMPOSE_(?!PROJECT_NAME$|PROFILES$)\w+|DOCKER_(?!BUILDKIT$)\w+")
SAFE_VALUES = ("", "cat", "true", ":")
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
GIT_RUNS = ("--exec", "--upload-pack", "--receive-pack", "--open-files-in-pager", "--template")
GIT_SHORT = {"rebase": "x", "grep": "O", "clone": "cu"}      # 副コマンドごとの、後ろの値を走らせる短い指定
NPM_SCRIPT = re.compile(r"(typecheck|build|test|lint|format|dev|preview|e2e)(:[\w-]+)*")
NPM_FLAGS = ("-s", "--silent", "--no-audit", "--no-fund", "--if-present", "--ignore-scripts", "--prefer-offline", "--omit=dev", "-D",
             "--save-dev", "-E", "--save-exact", "--json")
NPM_READS = ("view", "info", "ls", "list", "outdated", "audit", "why", "explain", "help")
NPM_PACKAGE = re.compile(r"(@[\w.-]+/)?[A-Za-z0-9][\w.-]*(@[\w.^~<>=-]+)?")       # レジストリの名前と版。場所・URL・git は通さない
COMPOSE_SUBS = frozenset("up down ps logs config build restart stop start pull exec run version ls top port images rm kill create events stats wait".split())
COMPOSE_VALUE = ("-p", "--project-name", "--profile", "--ansi", "--progress")
DOCKER_SUBS = frozenset("ps images inspect logs stop start restart rm stats version info top port exec wait".split())
DOCKER_LISTS = ("network", "volume", "image", "container", "context", "system")      # 読む副コマンドだけ
MOUNTS = re.compile(r"-[A-Za-z]*v[A-Za-z]*|-v.*|--volume.*|--mount.*|--privileged.*|--cap-add.*|--device.*")
SED_PLAIN = re.compile(r"[\d,;$~+\sp]+")
WHOLE_VARIABLE = re.compile(r"\$(\{[^}]*\}|[A-Za-z_@*]\w*)")
DEPTH = 5

HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n]*)\"|((?:\\.|[^\s;&|()<>'\"\\])+))")
ANSI_QUOTE = re.compile(r"'(?:\\.|[^'\\])*'", re.S)


def closing(text: str, i: int, close: str = ")") -> int | None:
    """i から見て、対応する閉じの次の位置。引用符と入れ子を追う。無ければ None。"""
    quote, depth = "", 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == close == "`":
            return i + 1
        elif c == '"':
            quote = "" if quote else '"'
        elif c == "'" and not quote:
            quote = "'"
        elif close == ")" and text.startswith("$(", i):
            if (end := closing(text, i + 2)) is None:
                return None
            i = end
            continue
        elif close == ")" and not quote and c == "(":
            depth += 1
        elif close == ")" and not quote and c == ")":
            if depth == 0:
                return i + 1
            depth -= 1
        i += 1
    return None


def heredoc_end(text: str, i: int, word: str, tabs: bool) -> tuple[str, int]:
    """i の行から始まる heredoc の (本文, 終わりの行の次の位置)。"""
    lines = []
    while i < len(text):
        end = text.find("\n", i)
        end = len(text) if end < 0 else end
        line, i = text[i:end], end + 1
        if (line.lstrip("\t") if tabs else line) == word:
            break
        lines.append(line)
    return "\n".join(lines), i


def read_shell(text: str, body: bool = False) -> tuple[str, list[str]] | None:
    """(コメントと heredoc の本文を除いた文, $( )・逆引用符・<( ) の中で走る文)。中で走る文の跡は $_ にする。
    body は heredoc の本文・$(( )) の中（引用符に意味が無く、中で走る文だけを見る）。読み切れなければ None。"""
    out, inner, pending, quote, i = [], [], [], "", 0

    def into(piece: str) -> bool:
        found = read_shell(piece, True)
        inner.extend(found[1] if found else [])
        return found is not None

    while i < len(text):
        c, two = text[i], text[i:i + 2]
        if c == "\\" and quote != "'":
            out.append(two)
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
        elif not body and c == "'" and not quote:
            if out and out[-1] == "$":                          # $'…' の中では \' が閉じにならない
                if (m := ANSI_QUOTE.match(text, i)) is None:
                    return None
                out[-1], i = "$_", m.end()
                continue
            quote = "'"
        elif not body and c == '"':
            quote = "" if quote else '"'
        elif text.startswith("$((", i) and (end := closing(text, i + 2)) and text[end - 2:end] == "))":
            if not into(text[i + 3:end - 2]):
                return None
            out.append("0")
            i = end
            continue
        elif two == "$(" or (two in ("<(", ">(") and not quote and not body):
            if (end := closing(text, i + 2)) is None:
                return None
            inner.append(text[i + 2:end - 1])
            out.append("$_")
            i = end
            continue
        elif c == "`":
            if (end := closing(text, i + 1, "`")) is None:
                return None
            inner.append(re.sub(r"\\([`\\$])", r"\1", text[i + 1:end - 1]))
            out.append("$_")
            i = end
            continue
        elif not quote and not body:
            if c == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
                end = text.find("\n", i)
                i = len(text) if end < 0 else end
                continue
            if text.startswith("<<<", i):
                out.append("<<<")
                i += 3
                continue
            if two == "<<" and (m := HEREDOC.match(text, i)):
                word = next(g for g in m.groups()[1:] if g is not None)
                pending.append((re.sub(r"\\(.)", r"\1", word), bool(m[1]), m[4] is not None and "\\" not in m[4]))
                i = m.end()
                continue
            if c == "\n" and pending:
                i += 1
                for word, tabs, live in pending:
                    piece, i = heredoc_end(text, i, word, tabs)
                    if live and not into(piece):                # 引用符の無い heredoc は、本文の $( ) が走る
                        return None
                pending = []
                out.append("\n")
                continue
        out.append(c)
        i += 1
    return None if quote else ("".join(out), inner)


# ---------------------------------------------------------------- 中で別の物を走らせる指定を持つ道具
def awk_reason(name: str, args: list[str], where, root) -> str | None:
    rest = list(args)
    while rest and rest[0].startswith("-") and rest[0] != "-":
        a = rest.pop(0)
        if a == "--":
            break
        if a in ("-F", "-v"):
            rest = rest[1:]
        elif not a.startswith(("-F", "-v")):
            return f"{name} の {a} は使わない（式はそのまま書く）"
    if not rest or WHOLE_VARIABLE.fullmatch(rest[0]) and rest[0] not in ("$NF", "$NR"):
        return f"{name} の式が読めない。式はそのまま書く"
    code, last, i = rest[0].replace("\\\n", " "), "", 0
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
            if word[0] == "system":
                return f"{name} の中から別のコマンドを走らせない（system）"
            i, last = i + word.end(), "" if word[0] in ("print", "printf", "return", "in", "exit") else "x"
            continue
        if code.startswith("||", i):
            i, last = i + 2, ""
            continue
        if c in "|@":
            return f"{name} の中から別のコマンドへ渡さない（{c}）"
        last = last if c in " \t" else c
        i += 1
    return None


def sed_reason(name: str, args: list[str], where, root) -> str | None:
    scripts, rest, files = [], list(args), []
    while rest:
        a = rest.pop(0)
        if m := re.fullmatch(r"-[nErszub]*e(.*)|--expression(?:=(.*))?", a, re.S):
            value = m[1] or m[2]
            scripts.append(value if value else rest.pop(0) if rest else "")
        elif re.match(r"-[nErszub]*f|--f", a):
            return f"{name} の式をファイルから読まない（式はそのまま書く）"
        elif a == "--":
            files += rest
            break
        elif not a.startswith("-") or a == "-":
            files.append(a)
    if not scripts:
        if not files:
            return f"{name} の式が読めない。式はそのまま書く"
        scripts = files[:1]
    if any(WHOLE_VARIABLE.fullmatch(s) for s in scripts):
        return f"{name} の式が変数で読めない。式はそのまま書く"
    if all(SED_PLAIN.fullmatch(s) for s in scripts):
        return None
    extended = ["-E"] if any(re.match(r"-[nszub]*[Er]", a) or a == "--regexp-extended" for a in args) else []
    try:                # 式の読み取りは sed 自身に任せる。--sandbox は e・w・r のある式を、走らせずに断る（GNU sed。e の無い sed には無い指定）
        p = subprocess.run(["sed", "--sandbox", "-n", *extended, *[x for s in scripts for x in ("-e", s)]], stdin=subprocess.DEVNULL,
                           capture_output=True, text=True, timeout=5, env={"PATH": "/usr/bin:/bin", "LC_ALL": "C"})
    except (OSError, subprocess.TimeoutExpired):
        return f"{name} の式を確かめられない"
    return f"{name} の中から別のコマンドを走らせない・ほかのファイルを読み書きしない（e・r・w）" if "sandbox mode" in p.stderr else None


def git_key(pair: str) -> bool:
    key, _, value = pair.partition("=")
    return bool(GIT_KEYS.fullmatch(key)) or (key.lower().endswith(("pager", "editor")) and value in SAFE_VALUES)


def git_reason(name: str, args: list[str], where, root) -> str | None:
    rest = list(args)
    while rest and rest[0].startswith("-"):
        a = rest.pop(0)
        if a in ("--version", "--help", "-v", "-h"):
            return None
        if a == "-C":
            rest = rest[1:]
        elif a.startswith("-c"):
            pair = a[2:] or (rest.pop(0) if rest else "")
            if not git_key(pair):
                return f"git の設定（{pair.partition('=')[0]}）を差し込まない"
        elif a not in GIT_FLAGS:
            return f"git の {a} は使わない"
    sub, rest = (rest[0], rest[1:]) if rest else ("", [])
    if sub and sub not in GIT_SUBS:
        return f"git {sub} は、走らせてよい副コマンドの表に無い（別名と拡張は中身が分からない）"
    flags = [a for a in rest[:rest.index("--") if "--" in rest else len(rest)] if a.startswith("-")]
    for a in flags:
        key = a.partition("=")[0]
        if len(key) > 4 and any(o.startswith(key) for o in GIT_RUNS) or (
                sub in GIT_SHORT and re.match(rf"-[a-zA-Z]*[{GIT_SHORT[sub]}]", a)):
            return f"git {sub} の {key} は別のコマンドを走らせるので使わない"
    found = [a for a in rest if not a.startswith("-")]
    if (sub == "bisect" and found[:1] == ["run"]) or (sub == "submodule" and found[:1] == ["foreach"]):
        return f"git {sub} {found[0]} は別のコマンドを走らせるので使わない"
    if sub == "config" and not any(a.startswith(("--get", "--list", "--unset")) or a == "-l" for a in flags) \
            and found[:1] not in (["get"], ["list"]):
        found = found[1:] if found[:1] == ["set"] else found
        if {"-e", "--edit"} & set(flags) or (len(found) > 1 and not git_key("=".join(found[:2]))):
            return f"git の設定（{(found or ['編集'])[0]}）を変えない"
    return None


def npm_reason(name: str, args: list[str], where, root) -> str | None:
    rest, found, at = list(args), [], where
    while rest and rest[0] != "--":
        a = rest.pop(0)
        if a in ("--prefix", "-C") or a.startswith("--prefix="):
            at = move(where, a.partition("=")[2] or (rest.pop(0) if rest else "$"))
        elif not a.startswith("-"):
            found.append(a)
        elif a not in NPM_FLAGS and a not in VERSION_ONLY:
            return f"npm の {a} は使わない"
    sub, names = (found[0], found[1:]) if found else ("", [])
    if not sub or sub in NPM_READS:
        return None
    if at is None or at not in (root, root / "src") and at.parent != root / "src":
        return "npm を走らせるのは、依存の定義を env-engineer が書く場所（案件の根・src・src の直下）だけ"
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
    bad = next((a for a in extra if a.startswith("-")), None)
    return f"npm run {sub} に {bad} を渡さない（読む設定や動きが変わる）" if bad else None


def docker_reason(name: str, args: list[str], where, root) -> str | None:
    if args and args[0] in VERSION_ONLY:
        return None
    sub, rest = (args[0], list(args[1:])) if args else ("", [])
    if sub in DOCKER_LISTS:
        return None if rest[:1] and rest[0] in ("ls", "list", "inspect", "df", "info", "show") else f"docker {sub} は読むだけにする"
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
            if path is None or not (path.parent == root and re.fullmatch(r"(docker-)?compose[\w.-]*\.ya?ml", path.name)
                                    or path.is_relative_to(root / "docker")):
                return f"docker compose に渡すのは、案件の根か docker/ の compose のファイルだけ（{value}）"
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


def shell_reason(name: str, args: list[str], where, root) -> str | None:
    """シェルに渡す台本。-c の中身は scan が読む。"""
    if args[:1] == ["-n"] or args[:1] and args[0] in VERSION_ONLY[:1]:
        return None                                               # 文法の確かめだけで、走らせない
    if any(a.lstrip("-").startswith(("rcfile", "init-file")) for a in args if a.startswith("-")):
        return f"{name} に読み込むファイルを指定しない"
    if shell_args([name, *args])[0] is not None:
        return None
    rest = list(args)
    while rest and re.fullmatch(r"-[eulxvf]+o?|-o", rest[0]):
        rest = rest[2 if rest[0].endswith("o") else 1:]
    if not rest or rest[0].startswith(("-", "+")):
        return f"{name} の {rest[0] if rest else '標準入力'} は読み切れない"
    if under(rest[0], where, root / "tools") or (rest[0].endswith(".sh") and under(rest[0], where, root / SCRIPTS)):
        return None
    return f"{name} で走らせるのは tools/ と docker/ の中の台本だけ（{rest[0]}）"


def source_reason(name: str, args: list[str], where, root) -> str | None:
    file = args[0] if args else ""
    ok = file == "/dev/null" or under(file, where, root / "tools") or (where is not None and where / file == root / ".venv/bin/activate")
    return None if ok else f"読み込んで走らせるのは tools/ の中の台本だけ（{file or '空'}）"


def option_reason(name: str, args: list[str], where, root) -> str | None:
    hit = next((a for a in args if len(a.partition("=")[0]) > 3 and OPTION_RUNS[name].startswith(a.partition("=")[0])), None)
    return f"{name} の {hit} は別のコマンドを走らせるので使わない" if hit else None


def playwright_reason(name: str, args: list[str], where, root) -> str | None:
    return None if args[:1] in (["install"], ["--version"]) else "playwright は install だけ。画面の試験は pytest で回す"


CHECKS = {"awk": awk_reason, "gawk": awk_reason, "mawk": awk_reason, "sed": sed_reason, "gsed": sed_reason, "git": git_reason,
          "npm": npm_reason, "docker": docker_reason, "source": source_reason, ".": source_reason, "playwright": playwright_reason,
          **{n: option_reason for n in OPTION_RUNS}, **{n: shell_reason for n in SHELLS}}


# ---------------------------------------------------------------- 本体
def env_reason(env: list[str]) -> str | None:
    for e in env:
        name, _, value = e.partition("=")
        if RUN_ENV.fullmatch(name.rstrip("+")) and value not in SAFE_VALUES:
            return f"{name} を付けて走らせない（後ろで走る物や読む設定が変わる）"
    return None


def head_reason(env: list[str], words: list[str], where, root: pathlib.Path, functions: set[str]) -> str | None:
    """1 つのコマンドの名前が、走らせてよい物か。"""
    head, args = words[0], words[1:]
    name = head.rpartition("/")[2]
    if head.startswith("$") or "{}" in head:
        return f"走らせる物の名前（{head}）が後から決まる形は読めない。コマンドをそのまま書く"
    if "/" in head:
        if under(head, where, root / "tools"):
            return None
        place = (where / head).parent if where is not None else pathlib.Path(head).parent
        if str(pathlib.Path(head).parent) not in SYSTEM_BIN and place != root / ".venv/bin":
            return f"場所を書いて走らせるのは tools/ の中の道具だけ（{head}）"
    python = re.fullmatch(r"python[\d.]*", name)
    if any(e.startswith("@args=") for e in env) and (name in (*RUNNERS, "npm", "docker") or python):
        return f"{name} に渡す物が後から決まる形（xargs など）は読めない。対象を書いて打つ"
    if name in KNOWN or name in RUNNERS or python:                # uv・python・pytest が走らせる物は run_targets が見る
        return None
    if "/" not in head and (name in functions and shutil.which(name) is None or len(args) == 1 and args[0] in VERSION_ONLY):
        return None
    if name.endswith(".py") and under(head, where, root / "tools"):        # cd tools && uv run x.py
        return None
    if name in CHECKS:
        return CHECKS[name](name, args, where, root)
    return (f"{name} は、人がいない間に走らせてよい物の表に無い。通るのは、tools/ の道具（uv run python tools/…）・tests/ の pytest・"
            "npm run の決まった名前（typecheck・build・test など）・docker compose・読む命令。ほかに要る物は受け箱の「聞きたいこと」にする")


def unknown_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path) -> str | None:
    """人がいない間に走らせてよい物の表に無い物があれば、その理由。"""
    return scan(cmd, pathlib.Path(cwd).resolve(), pathlib.Path(root).resolve(), 0, set())


def scan(text: str, where, root: pathlib.Path, depth: int, functions: set[str]) -> str | None:
    found = read_shell(text) if depth < DEPTH else None
    if found is None:
        return "引用符か括弧が閉じていない、または入れ子が深くて読み切れない。分けて打つ"
    plain, inner = found
    functions = functions | set(re.findall(r"(?:^|[\s;&|(){}])([A-Za-z_][\w-]*)\s*\(\s*\)", plain))
    for part in segments(plain):                                  # 値を書かない export と declare は expand に出てこない
        _, words = unwrap(part)
        if words and words[0] in DECLARES and (reason := env_reason([w if "=" in w else w + "=?" for w in words[1:]])):
            return reason
    at = where
    for env, words in expand(plain):
        if reason := env_reason(env) or head_reason(env, words, moved(env, at), root, functions):
            return reason
        if words[0] in ("cd", "pushd"):
            to = [w for w in words[1:] if w == "-" or not w.startswith("-")]
            at = move(at, to[0] if to else "~")
        code = shell_args(words)[0] if words[0].rpartition("/")[2] in SHELLS else None
        if words[0] == "trap" and words[1:2] != ["-"]:
            code = next(iter(words[1:]), None)
        if code and (reason := scan(code, moved(env, at), root, depth + 1, functions)):
            return reason
    still = None if re.search(r"\b(cd|pushd|popd)\b", plain) else where      # 途中で場所が変わると、中で走る文の場所は分からない
    return next((r for piece in inner if (r := scan(piece, still, root, depth + 1, functions))), None)
