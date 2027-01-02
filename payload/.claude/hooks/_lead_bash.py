"""案件リードの守りのうち、文字の並びでは決まらないもの（guard_bash が使う。標準ライブラリだけで動く）。

コマンドを引用符と区切りで分け、cd・git -C・直前の git switch を追って、git push と merge の行き先を今の枝まで解く。
読み切れない形（変数の展開・今の枝が分からない）は止める側に倒す。"""
import fnmatch
import itertools
import json
import os
import pathlib
import re
import shlex
import subprocess

from _shell_text import LITERAL, braces, lex, read_shell

SHELLS = ("bash", "sh", "zsh", "dash", "ksh", "rbash", "ash", "mksh")
PUSH_VALUE = ("-o", "--push-option", "--receive-pack", "--exec", "--repo")
RUNNERS = ("uv", "uvx", "pytest", "python", "python3")
SIGNALS = (".claude/state/lead/active", ".claude/state/lead/stop")   # 人がいない印と、止める合図
REMOVERS = ("rm", "mv", "unlink", "truncate", "shred")
PYTEST_VALUE = ("-k", "-m", "-W", "-n", "-r", "--maxfail", "--tb", "--durations", "--junitxml")
PYTEST_DENIED = ("-p", "-c", "-o", "--rootdir", "--confcutdir", "--override-ini", "--pyargs")   # 回る中身を変える
UV_VALUE = ("--with", "-w", "--with-editable", "--with-requirements", "--python", "-p", "--python-platform", "--python-preference",
            "--extra", "--no-extra", "--group", "--no-group", "--only-group", "--package", "--env-file", "--directory", "--project",
            "--config-file", "--config-setting", "-C", "--config-settings-package", "--cache-dir", "--color", "--link-mode",
            "--index", "--default-index", "--index-url", "-i", "--extra-index-url", "--find-links", "-f", "--index-strategy",
            "--keyring-provider", "--allow-insecure-host", "--upgrade-package", "-P", "--upgrade-group", "--reinstall-package",
            "--refresh-package", "--resolution", "--prerelease", "--fork-strategy", "--exclude-newer", "--exclude-newer-package",
            "--no-editable-package", "--no-sources-package", "--no-build-isolation-package", "--no-build-package",
            "--no-binary-package")
UV_DENIED = ("--env-file", "--directory", "--project", "--with", "-w")   # 走る中身や場所を変える uv run の指定
CODE_ENV = ("PYTHON", "PYTEST", "UV_", "VIRTUAL_ENV=")                                 # 走る中身を変える環境の指定の頭
GH_COMMANDS = ("pr", "issue", "run", "workflow", "repo", "api", "release", "label", "search", "status", "auth", "secret",
               "variable", "cache", "ruleset", "browse", "help", "version")   # これ以外は別名・拡張として止める
GH_SETTINGS = ("secret", "variable")
GH_CHANGES = (("workflow", "disable"), ("workflow", "enable"), ("run", "delete"), ("run", "cancel"),
              ("label", "delete"), ("cache", "delete"))
# 後ろのコマンドをそのまま走らせる前置き: (値を取る短い指定の字, 値を取る長い指定, コマンドの前に並ぶ位置の引数の数)
PREFIXES = {
    "nice": ("n", ("--adjustment",), 0),
    "ionice": ("cnpPu", ("--class", "--classdata", "--pid", "--pgid", "--uid"), 0),
    "stdbuf": ("ioe", ("--input", "--output", "--error"), 0),
    "chrt": ("TPD", ("--sched-runtime", "--sched-period", "--sched-deadline"), 1),        # 位置の引数は優先度
    "taskset": ("", (), 1),                                                              # 位置の引数は CPU の並び
    "timeout": ("sk", ("--signal", "--kill-after"), 1),                                  # 位置の引数は時間
    "flock": ("wE", ("--timeout", "--wait", "--conflict-exit-code"), 1),                 # 位置の引数は鍵のファイル
    "setsid": ("", (), 0), "nohup": ("", (), 0), "builtin": ("", (), 0), "command": ("", (), 0),
    "unbuffer": ("", (), 0), "chronic": ("", (), 0),
    "exec": ("a", (), 0),
    "time": ("of", ("--output", "--format"), 0),
    "sudo": ("ugCDhprtTUR", ("--user", "--group", "--close-from", "--chdir", "--host", "--prompt", "--role", "--type",
                             "--command-timeout", "--other-user", "--chroot"), 0),
    "doas": ("uaC", (), 0),
    "env": ("auCS", ("--argv0", "--unset", "--chdir", "--split-string"), 0),
    "xargs": ("adEILnPs", ("--arg-file", "--delimiter", "--max-args", "--max-procs", "--max-chars", "--process-slot-var"), 0),
    "strace": ("abeEIoOpPsSuUX", ("--output", "--trace", "--trace-path", "--signal", "--status", "--abbrev", "--verbose", "--raw",
                                    "--read", "--write", "--kvm", "--attach", "--user", "--env", "--columns", "--string-limit",
                                    "--const-print-style", "--summary-syscall-overhead", "--summary-sort-by", "--summary-columns",
                                    "--interruptible", "--detach-on", "--fault", "--inject"), 0),
    "ltrace": ("aADeFlnopsuwx", ("--output", "--config", "--library"), 0),
    "watch": ("nq", ("--interval", "--equexit"), 0),
    "parallel": ("adEIjLnNPsS", ("--arg-file", "--colsep", "--delay", "--delimiter", "--env", "--halt", "--halt-on-error", "--jobs", "--joblog", "--load", "--max-args", "--max-procs",
                                "--memfree", "--nice", "--results", "--retries", "--rpl", "--sshlogin", "--sshloginfile", "--tagstring",
                                "--timeout", "--tmpdir", "--wd", "--workdir"), 0),
    "busybox": ("", (), 0), "linux32": ("", (), 0), "linux64": ("", (), 0),
    "setarch": ("", (), 1),                                                              # 位置の引数は arch
    "chroot": ("", ("--userspec", "--groups"), 1),                                       # 位置の引数は新しい根
    "unshare": ("RSGwl", ("--root", "--wd", "--setuid", "--setgid", "--map-user", "--map-group", "--map-users", "--map-groups",
                          "--propagation", "--setgroups", "--monotonic", "--boottime", "--load-interp"), 0),
    "prlimit": ("po", ("--pid", "--output"), 0),
    "numactl": ("CimNpPw", ("--physcpubind", "--interleave", "--membind", "--cpunodebind", "--preferred"), 0),
    "runuser": ("gGsuw", ("--group", "--supp-group", "--shell", "--user", "--whitelist-environment"), 0),
}
# -c の文字列をシェルで走らせる道具: 値を取る短い指定の字（-c 以外）
SHELL_STRING = {"su": "gGsw", "runuser": "gGsuw", "script": "BEIOTmo"}
# bash が - 1 本でも受ける長い指定（1 字ずつの指定と読み違えない）
BASH_LONG = ("debug", "debugger", "dump-po-strings", "dump-strings", "help", "init-file", "login", "noediting", "noprofile", "norc",
             "posix", "pretty-print", "rcfile", "restricted", "verbose", "version")
STDIN_PATH = re.compile(r"/dev/stdin|/dev/fd/0|/proc/[^/]+/fd/0")
# 値を取らない長い指定のうち、値を取る指定の省略形にも見えるもの
FLAGS = ("--summary", "--tag")
FIND_RUNS = ("-exec", "-execdir", "-ok", "-okdir")
FIND_PRINTS = ("-fprint", "-fprint0", "-fprintf", "-fls")     # 次の語のファイルに書く
SCRIPT_WRITES = ("--log-in", "--log-out", "--log-io", "--log-timing")          # script の、ファイルに書く長い指定
SCRIPT_TAKES = ("--command", "--echo", "--logging-format", "--output-limit")   # 値を取るだけの指定
KEYWORDS = ("then", "do", "else", "elif", "if", "while", "until", "coproc", "{", "!")   # 後ろにコマンドが来る語
# 前置きの指定のうち、働く場所を変えるもの（@cd=）と、ファイルに書くもの（@out=）・外す環境変数（@unset=）。印は環境の指定の並びに混ぜて返す
PREFIX_CHDIR = {"env": ("-C", "--chdir"), "sudo": ("-D", "--chdir")}
APART = ("unshare", "chroot")                          # 別の名前空間・別の根を作る前置き（@apart=）。nsenter・bwrap・systemd-run などは、表に無い名前として止まる
PREFIX_OUTPUT = {"time": ("-o", "--output"), "strace": ("-o", "--output"), "ltrace": ("-o", "--output")}


def strip_comments(text: str) -> str:
    """引用符の外で、語の頭にある # から行の終わりまでを除く。改行をつないで読むと、コメントより後の行が全部消えるため。"""
    out, quote, i = [], "", 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            out.append(text[i:i + 2])
            i += 2
            continue
        if quote:
            quote = "" if c == quote else quote
        elif c in "'\"":
            quote = c
        elif c == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
            end = text.find("\n", i)
            i = len(text) if end < 0 else end
            continue
        out.append(c)
        i += 1
    return "".join(out)


FIND_GROUP = re.compile(r"""(?<=\s)(\\[()]|'[()]'|"[()]")(?=\s|$)""")


def events(cmd: str) -> list:
    """語の並び（1 つのコマンド）と、区切りの字（; && || | & 括弧・改行は ;）を、出てくる順に。行き先の指定（> < と、その先）は除く。{a,b} は広げる。"""
    text = braces(strip_comments(cmd))
    try:
        tokens = lex(text)
    except ValueError:                      # 引用符が閉じていない（heredoc など）
        text = FIND_GROUP.sub(" ", text.replace("\\\n", " ").replace("\n", " ; "))      # find の \( … \) は区切りではない
        tokens = [(x, re.fullmatch(r"[;&|()<>]+", x) is not None) for x in re.findall(r"[;&|()<>]+|[^\s;&|()<>]+", text)]
    out, cur, skip = [], [], False
    for t, operator in tokens:
        if operator and re.search(r"[<>]", t):
            skip = True
        elif operator:
            out += [cur] * bool(cur) + re.findall(r"&&|\|\||\|&|[;&|()]", t.replace("\n", ";"))
            cur, skip = [], False
        elif skip:
            skip = False
        elif t in ("{", "do") and cur[-2:-1] in (["for"], ["select"]) and all(w in (*KEYWORDS, "time") for w in cur[:-2]):
            out, cur = [*out, cur, ";"], [t]                       # for x { … } と for x do … は、間に区切りが無い
        else:
            cur.append(t)
    return out + [cur] * bool(cur)


def segments(cmd: str) -> list[list[str]]:
    """区切り（; && || | 括弧・改行）で分けた語の並び。"""
    return [e for e in events(cmd) if isinstance(e, list)]


def shell_string(name: str, args: list[str]) -> str | None:
    """su・runuser・script の -c（--command・--session-command。省略形とくっつけた形も）に渡した文字列。無ければ None。"""
    i = 0
    while i < len(args):
        a = args[i]
        if a == "--":       # su root -- -c 文 は指定がシェルに渡る。-- の後ろがコマンド（runuser -u root -- sed -c）なら読まない
            if name == "script" or not next(iter(args[i + 1:]), "").startswith("-"):
                break
        elif a.startswith("--"):
            key, eq, value = a.partition("=")
            if len(key) > 3 and ("--command".startswith(key) or "--session-command".startswith(key)):
                return value if eq else next(iter(args[i + 1:]), None)
        elif a.startswith("-"):
            for j, c in enumerate(a[1:], 1):
                if c == "c":
                    return a[j + 1:] or next(iter(args[i + 1:]), None)
                if c in SHELL_STRING[name]:             # 値は同じ語の残りか、次の語
                    i += j == len(a) - 1
                    break
        i += 1
    return None


def script_outputs(args: list[str]) -> list[str]:
    """script が書くファイル（ログの指定と、位置の引数の写し）。"""
    out, rest, options = [], list(args), True
    while rest:
        a = rest.pop(0)
        if options and a == "--":
            options = False
        elif options and a.startswith("--"):
            key, eq, value = a.partition("=")
            if key.startswith("--t"):                                   # --timing[=file]
                out.append(value)
            elif len(key) > 2 and any(o.startswith(key) for o in SCRIPT_WRITES):
                out.append(value if eq else rest.pop(0) if rest else "")
            elif not eq and len(key) > 2 and any(o.startswith(key) for o in SCRIPT_TAKES):
                del rest[:1]
        elif options and len(a) > 1 and a[0] == "-":
            for j, c in enumerate(a[1:], 1):
                if c == "t":                                            # -t[file]
                    out.append(a[j + 1:])
                    break
                if c in "IOBTcEmo":
                    value = a[j + 1:] or (rest.pop(0) if rest else "")
                    if c in "IOBT":
                        out.append(value)
                    break
        else:
            out.append(a)
    return [f for f in out if f and not f.startswith("/dev/")]


def shell_args(words: list[str]) -> tuple[str | None, bool]:
    """bash -c などの (渡す文, 標準入力からコマンドを読むか)。-c の後の指定（--・-x・-o pipefail）は飛ばして最初の引数を読む。
    文が無いのに -c があれば、文は ""（どこから来るか分からない）。-c も走らせるファイルも無ければ標準入力。"""
    rest, i, given, stdin = words[1:], 0, False, False
    while i < len(rest):
        a = rest[i]
        if a[:1] == "-" and a[1:] in BASH_LONG:
            a = "-" + a
        if a in ("--", "-"):
            i += 1
            break
        if a in ("--version", "--help"):
            return None, False
        if a.startswith("--"):
            i += 2 if a in ("--rcfile", "--init-file") else 1
        elif len(a) > 1 and a[0] in "-+":
            given = given or (a[0] == "-" and "c" in a)
            stdin = stdin or (a[0] == "-" and "s" in a)
            i += 1
            for _ in range(a.count("o") + a.count("O")):     # -oc pipefail のまとめ書き。値は字の数だけ後ろに並ぶ
                if i < len(rest) and not rest[i].startswith(("-", "+")):
                    i += 1
        else:
            break
    if given:
        return rest[i] if i < len(rest) else "", False
    return None, stdin or i >= len(rest) or rest[i] == "<(" or bool(STDIN_PATH.fullmatch(rest[i]))     # <( は bash <(…)


def split_words(text: str) -> list[str]:
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def strip_prefix(name: str, w: list[str], marks: list[str]) -> list[str]:
    """前置き name の指定と位置の引数を外した残り。指定が場所・書き先を持てば marks に印を足す。長い指定は省略形も見る。"""
    short, long, positionals = PREFIXES[name]
    while w and w[0].startswith("-") and (w[0] != "-" or name == "env"):
        a = w.pop(0)
        if a == "--":
            break
        key = value = None
        if name == "env" and (a == "-" or len(a) > 3 and "--ignore-environment".startswith(a)) or re.match({"env": r"-[^-auCS]*i", "exec": r"-[^-a]*c"}.get(name, r"(?!)"), a):
            marks.append("@unset=*")                            # 環境変数を全部外す
        if a.startswith("--"):
            key, eq, value = a.partition("=")
            full = key if key in long else None if key in FLAGS else next((o for o in long if o.startswith(key)), None)
            key = full or key
            if not eq:
                value = w.pop(0) if full and w else None
        else:
            for i, c in enumerate(a[1:], 1):
                if c in short:                      # 値は同じ語の残りか、次の語
                    key, value = "-" + c, a[i + 1:] or (w.pop(0) if w else None)
                    break
        if name == "sudo" and key in ("-R", "--chroot"):
            marks.append(f"@apart={name} {key}")
        if value is None:
            continue
        if key in PREFIX_CHDIR.get(name, ()):
            marks.append("@cd=" + value)
        elif key in PREFIX_OUTPUT.get(name, ()):
            marks.append("@out=" + value)
        elif name == "env" and key in ("-u", "--unset"):
            marks.append("@unset=" + value)
        elif name == "env" and key in ("-S", "--split-string"):
            w[:0] = split_words(value)
    return w[positionals:]


def unwrap(words: list[str]) -> tuple[list[str], list[str]]:
    """(前置きの環境の指定, 前置き（VAR=x・env・nice・timeout N・sudo など）を外した語)。
    前置きの指定が場所やファイルを持てば、環境の指定の並びに @cd=・@out= の印、別の名前空間・別の根を作る物なら @apart= の印が混じる。eval と watch は sh -c の形にする。"""
    env, w = [], list(words)
    while w:
        name = w[0].rpartition("/")[2]
        if re.match(r"[A-Za-z_]\w*\+?=", w[0]):
            env.append(w.pop(0))
        elif w[0] in KEYWORDS:
            w.pop(0)
        elif name == "command" and any(re.fullmatch(r"-p*[vV]p*", a) for a in w[1:2]):
            break                                   # command -v は在りかを出すだけで走らせない
        elif name == "script":
            env += ["@out=" + f for f in script_outputs(w[1:])]
            if (text := shell_string(name, w[1:])) is None:
                break
            w = ["sh", "-c", "--", text]
        elif name in SHELL_STRING and (text := shell_string(name, w[1:])) is not None:
            w = ["sh", "-c", "--", text]
        elif name == "setarch" and w[1:2] and w[1].startswith("-"):     # arch を省いた形
            w = strip_prefix("linux64", w[1:], env)
        elif name in PREFIXES:
            env += [f"@apart={name}"] * (name in APART)
            w = strip_prefix(name, w[1:], env)
            if name in ("xargs", "parallel"):       # 引数が後から足される印
                env.append("@args=")
            if name == "setarch":                   # arch の後ろにも指定が並ぶ
                w = strip_prefix("linux64", w, env)
            if name == "flock" and w[:1] in (["-c"], ["--command"]):
                w = ["sh", "-c", "--", *w[1:2]]
            elif name == "parallel":
                w = list(itertools.takewhile(lambda x: not x.startswith(":::"), w))
            if name in ("watch", "parallel") and len(w) == 1 and " " in w[0]:
                w = ["sh", "-c", "--", w[0]]
        elif name == "eval" and w[1:]:
            w = ["sh", "-c", "--", " ".join(w[1:])]
        else:
            break
    return env, w


def moved(env: list[str], where: pathlib.Path | None) -> pathlib.Path | None:
    """env -C・sudo -D の分だけ移した、働く場所。"""
    for e in env:
        if e.startswith("@cd="):
            where = move(where, e[4:])
    return where


DEEP = "@deep"     # 入れ子が深く、中身を読んでいない印（環境の指定の並びに混ぜる）


def unread_reason(cmd: str) -> str | None:
    """人がいない間に止める、中身を読み切れない形。"""
    for env, words in expand(cmd):
        if DEEP in env:
            return "入れ子が深く読み切れない。分けて打つ"
        name, text, stdin = words[0].rpartition("/")[2], None, False
        if name in SHELLS:
            text, stdin = shell_args(words)
        elif name in ("source", "."):
            stdin = words[1:2] == ["<("]
        if ">(" in words[:-1]:                               # tee a >(bash) は、書いた内容がシェルに渡る
            stdin = stdin or words[words.index(">(") + 1].rpartition("/")[2] in SHELLS
        if stdin:
            hint = "。heredoc の本文にシェルの名前だけの行があるときは、本文をファイルの道具で書くか、引用符の中に入れる"
            return "シェルに標準入力でコマンドを渡す形は読み切れない。コマンドをそのまま打つ" + (
                hint if re.search(r"(?<!<)<<(?!<)", cmd) else "")
        if text is None:
            continue
        heads = [w[0] for _, w in map(unwrap, segments(text)) if w]
        if not text or any(h.startswith(("$", "`", "<(")) or "{}" in h for h in heads):
            return "シェルに変数や後から渡す形でコマンドを渡すと読み切れない。コマンドをそのまま打つ"
    return None


def uv_inner(words: list[str]) -> tuple[list[str], list[str]]:
    """uv run の後ろで走らせる (環境の指定, 語)。前置きと同じに見る。uv run でなければ空。"""
    if words[0].rpartition("/")[2] != "uv":
        return [], []
    _, sub, inner = uv_command(words)
    if sub != "run" or not inner:
        return [], []
    env, w = unwrap(inner)
    to = option_values(words[1:len(words) - len(inner)], "--directory")
    return ["@cd=" + v for v in to] + env, w


# 番号の付いた出力の書き先（1>）と、上書きの書き先（>|）。どちらも引用符の外だけを見る
REDIRECT = re.compile(r"(?:>\||(?<![^\s;&|(){}])1>>?(?![&(|>]))[ \t]*((?:\\.|'[^']*'|\"[^\"]*\"|[^\s;&|<>()'\"\\])+)")


def redirect_targets(cmd: str) -> list[str]:
    """1> と >| の書き先。heredoc の本文・コメントの中は数えない。"""
    out, left = [], [cmd]
    while left:
        text = left.pop()
        if found := read_shell(text):
            text, more = found
            left += more
        i = 0
        while i < len(text):
            if m := REDIRECT.match(text, i):
                out.append(re.sub(r"\\(.)|['\"]", r"\1", m[1]).replace(LITERAL, "$"))
                i = m.end()
            elif m := re.compile(r"\\.|'[^']*'|\"(?:\\.|[^\"\\])*\"", re.S).match(text, i):
                i = m.end()
            else:
                i += 1
    return out


def find_starts(words: list[str]) -> list[str]:
    """find の探し始める場所（書いていなければ .）。"""
    rest = words[1:] if words[0] not in FIND_RUNS + FIND_PRINTS else []
    while rest and re.fullmatch(r"-[HLPD]|-O\d?", rest[0]):
        rest = rest[2 if rest[0] == "-D" else 1:]
    return list(itertools.takewhile(lambda x: not x.startswith("-") and x not in ("(", ")", "!", ","), rest)) or ["."]      # 探す場所は式の手前まで


FIND_NAMES = ("-name", "-iname", "-path", "-ipath", "-wholename", "-iwholename")


def find_names(words: list[str]) -> dict:
    """find が選ぶ名前の条件。{"take": 当たる形, "drop": 除く形（! と -prune）, "any": どれか 1 つに当たればよいか（-o がある）}。"""
    take, drop, groups, negative = [], [], [], False
    for i, w in enumerate(words):
        if w in ("!", "-not"):
            negative = True
            continue
        if w == "(":
            groups.append(negative or bool(groups and groups[-1]))
        elif w == ")":
            groups = groups[:-1]
        elif w in FIND_NAMES and i + 1 < len(words):
            pruned = words[i + 2:i + 3] == ["-prune"]
            (drop if negative or pruned or (groups and groups[-1]) else take).append([w, words[i + 1]])
        negative = False
    return {"take": take, "drop": drop, "any": "-o" in words or "-or" in words}


def found_commands(words: list[str]):
    """find の -exec などで走らせる語の並び。{} は探し始める場所を付けた形（src/{}）にする。"""
    for i, a in enumerate(words):
        if a in FIND_RUNS:
            found = list(itertools.takewhile(lambda x: x not in (";", "+", *FIND_RUNS), words[i + 1:]))
            for start in find_starts(words):
                yield [x.replace("{}", start.rstrip("/") + "/{}") for x in found]


MOVES = ("cd", "pushd", "popd")
BLOCKS = {"if": "fi", "while": "done", "until": "done", "for": "done", "select": "done", "case": "esac", "{": "}"}
SURE = ("cd", "pushd", "set", "echo", "printf", "pwd", "true", ":", "export")       # && の前にあっても、後ろが必ず走ると見てよい名前


def arrive(where: pathlib.Path | None, words: list[str]) -> tuple[pathlib.Path | None, bool]:
    """cd・pushd・popd の (行き先, 今その場所があるか)。読めない・リンクを通る（.. の戻り先が変わる）なら None。"""
    to = [w for w in words[1:] if not re.fullmatch(r"-[PLe@]+|--", w)] or ["~"]
    if words[0] == "popd" or words[0] == "pushd" and (len(words) == 1 or re.match(r"[+-]", to[0])) or re.search(r"^-|^~[^/]|[$`*?\[{\ue000]", to[0]):
        return None, False
    path = pathlib.Path(to[0]).expanduser()
    if not path.is_absolute():
        if where is None:
            return None, False
        path = where / path
    else:                                       # 案件の置き場所そのものがリンクでもよい
        top = pathlib.Path(os.environ.get("CLAUDE_PROJECT_DIR") or "/")
        path = top.resolve() / path.relative_to(top) if path.is_relative_to(top) else path
    plain = pathlib.Path(os.path.normpath(path))
    return (plain, path.is_dir()) if plain == path.resolve() else (None, False)


def leading(words: list[str]) -> tuple[list[str], list[str]]:
    """(頭に並ぶ予約語, 残り)。"""
    n = next((i for i, w in enumerate(words) if w not in KEYWORDS), len(words))
    return words[:n], words[n:]


def moving(words: list[str]) -> str:
    """場所を移すコマンドか: "move"（cd・pushd・popd）・"odd"（前置きや eval の中の cd。移るかが読めない）・"trap"（後から移る）・""。"""
    rest = leading(words)[1]
    while rest and (re.match(r"[A-Za-z_]\w*\+?=", rest[0]) or (rest[0] in ("builtin", "command") and rest[1:] and not rest[1].startswith("-"))):
        rest = rest[1:]
    if rest and rest[0] in MOVES:
        return "odd" if words[0] == "coproc" else "move"
    if rest and rest[0] in ("trap", "eval") and re.search(r"\b(cd|pushd|popd)\b", " ".join(rest[1:])):
        return "trap" if rest[0] == "trap" else "odd"
    inner = unwrap(words)[1]
    return "odd" if inner and inner[0] in MOVES else ""


def placed(cmd: str, where: pathlib.Path | None) -> list[tuple[list[str], pathlib.Path | None]]:
    """(1 つのコマンドの語, 走る場所)。cd が効く範囲（括弧・パイプ・& は外へ出ない、|| の右は移る前、枝と繰り返しの後は分からない）を追う。
    移ったかどうかが決まらない所は None（呼ぶ側は止める側に倒す）。"""
    row = events(cmd)
    moves = [moving(e) if isinstance(e, list) else "" for e in row]
    if where is None or not any(moves):
        return [(e, where) for e in row if isinstance(e, list)]
    out, groups, lost = [], [], False
    at = start = where              # start: 今の並び（&& || でつながる所）の初めの場所
    moved_to = other = None         # moved_to: 並びの中で移った (場所, 確か)。other: || の左が終わったときの (場所, 左が全部通ったときの場所)
    sure = True

    def settle():
        """並びの終わりで決まる場所。"""
        return at if moved_to is None else moved_to[0] if moved_to[1] else None

    def dirty() -> None:
        if groups and groups[-1][0] != "(":
            groups[-1][1] = True

    for n, e in enumerate(row):
        before, after = row[n - 1] if n else ";", row[n + 1] if n + 1 < len(row) else ";"
        if e == "(":
            groups.append(["(", (at, start, moved_to, other, sure)])
            start, moved_to, other, sure = at, None, None, True
        elif e == ")":
            while groups and groups[-1][0] != "(":
                groups.pop()
            if groups:
                at, start, moved_to, other, sure = groups.pop()[1]
            else:
                at = start = None
        elif e == "||":
            if other is None:
                other = (settle(), at)
            elif moved_to is not None:
                other = (None, None)
            at, moved_to, sure = None if moved_to is not None else at, None, False
        elif e in (";", "&"):
            if e == "&":
                at = start
            elif other is not None:
                at = None if moved_to is not None else other[0]
            else:
                at = settle()
            start, moved_to, other, sure = at, None, None, True
        if not isinstance(e, list):
            continue
        heads, rest = leading(e)
        for w in [*heads, *rest[:1]]:
            if w in BLOCKS:
                func = w == "{" and row[max(n - 2, 0):n] == ["(", ")"]
                end = next((k for k in range(n, len(row)) if isinstance(row[k], list) and "done" in row[k][:1]), len(row))
                if BLOCKS[w] == "done" and any(moves[n:end]):         # 2 周目の初めの場所は、1 周目の終わりの場所
                    at = start = None
                groups.append([w, False, func])
            elif w in ("else", "elif") and groups and groups[-1][1]:
                at = start = None
        out.append((e, None if lost else at))
        piped = before in ("|", "|&") or after in ("|", "|&")         # パイプの中は別のシェル
        if e[0] in BLOCKS.values() and groups and groups[-1][0] != "(":
            _, changed, func = groups.pop()
            if changed:
                lost = lost or func
                at = start = moved_to = None
                dirty()
        elif moves[n] in ("odd", "trap") and not piped:
            lost = lost or moves[n] == "trap"
            at = start = moved_to = None
            dirty()
        elif moves[n] and not piped:
            tail = leading(e)[1]
            to, there = arrive(at, tail[next(i for i, w in enumerate(tail) if w in MOVES):])
            ok = there and sure and (moved_to is None or moved_to[1])
            at, moved_to = to, (to, ok)
            dirty()
        elif e[0] == "exit" and before == "||" and not piped and after != "&" and other is not None:       # cd x || exit
            other = (other[1], other[1])
        sure = sure and (moves[n] == "move" or (bool(rest) and rest[0] in SURE))
    return out


def inside(env: list[str], words: list[str], depth: int, at: pathlib.Path | None = None,
           shells: bool = True) -> list[tuple[list[str], list[str], pathlib.Path | None]]:
    """1 つのコマンドと、その中で走らせるもの（uv run の後ろ・bash -c の中身・find -exec の先）。at は走る場所。"""
    out, head = [(env, words, at)], words[0].rpartition("/")[2]
    if head == "uv":
        more, inner = uv_inner(words)
        if inner:
            out += inside(env + more, inner, depth, at, shells)
    elif head == "find" or words[0] in FIND_RUNS + FIND_PRINTS:     # \; の後ろは別の区切りになる
        printed = [words[i + 1] for i, a in enumerate(words[:-1]) if a in FIND_PRINTS]
        out[0] = (env + ["@out=" + f for f in printed if not f.startswith("/dev/")], words, at)
        names = ["@names=" + json.dumps(find_names(words))]
        for found in found_commands(words):
            more, inner = unwrap(found)
            more = more + names
            if inner:
                out += inside(env + more, inner, depth, at, shells)
    elif shells and head in SHELLS and (text := shell_args(words)[0]):
        if depth < 2:
            known = at is not None          # 場所が分かっていれば、env -C の分は at に入れて渡す（印だけを残す）
            out += located(text, moved(env, at), depth + 1, ["@cd=." if known and e.startswith("@cd=") else e for e in env])
        else:
            out[0] = (env + [DEEP], words, at)     # ここより先は読まない（unread_reason が止める）
    return out


def located(cmd: str, where: pathlib.Path | None, depth: int = 0, inherited=(),
            shells: bool = True) -> list[tuple[list[str], list[str], pathlib.Path | None]]:
    """区切りごとの (効いている環境の指定, 語, 走る場所)。export した分は後の区切りにも効く。中で走らせるものも続けて足す（inside）。
    shells=False なら bash -c の中身は足さない（呼ぶ側が読む）。"""
    out, exported = [], list(inherited)
    for part, at in placed(cmd, where):
        env, words = unwrap(part)
        if not words:                       # VAR=x だけの区切り（後で export され得る）
            exported += [e for e in env if not e.startswith("@")]
            continue
        if words[0] == "export":
            exported += [w for w in words[1:] if "=" in w]
            continue
        out += inside(exported + env, words, depth, at, shells)
    return out


def expand(cmd: str) -> list[tuple[list[str], list[str]]]:
    """場所の要らない所で使う located。"""
    return [(env, words) for env, words, _ in located(cmd, None)]


def path_reason(cmd: str, depth: int = 0) -> str | None:
    """PATH を差し替えるとき、その理由（書ける場所に置いた偽の git・uv を先に見つけさせられる）。"""
    for part in segments(cmd):
        env, words = unwrap(part)
        while words and uv_inner(words)[1]:          # uv run env PATH=… の形
            more, words = uv_inner(words)
            env += more
        if words and words[0] in ("export", "declare", "typeset", "readonly", "local"):
            env += words[1:]
        if any(re.match(r"PATH\+?=", e) for e in env):
            return "PATH を差し替えない"
        if words and words[0].rpartition("/")[2] in SHELLS and depth < 2:
            if (text := shell_args(words)[0]) and (reason := path_reason(text, depth + 1)):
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
    git = Git()
    for env, words, where in located(cmd, pathlib.Path(cwd).resolve()):
        if words[0] == "git":
            sub, args, at = parse_git(words, moved(env, where))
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
            if re.fullmatch(r"-[A-Za-z]{2,}", a):               # まとめた短い指定（-qw x）。値を取る字で切る
                at = next((i for i, c in enumerate(a[1:], 1) if "-" + c in UV_VALUE), 0)
                if at:
                    opts.append("-" + a[at])
                    if at == len(a) - 1 and rest:
                        rest.pop(0)
            elif a in UV_VALUE and rest:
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


def run_targets(cmd: str, cwd: pathlib.Path | None, root: pathlib.Path) -> str | None:
    """uv run・python・pytest で走らせるものが、書ける場所の抜け道になるとき、その理由。"""
    root = pathlib.Path(root).resolve()
    if reason := path_reason(cmd):
        return reason
    for env, words, where in located(cmd, None if cwd is None else pathlib.Path(cwd).resolve()):
        head = words[0].rpartition("/")[2]
        if head not in RUNNERS and not re.fullmatch(r"python[\d.]*", head):
            continue
        if any(re.search(r"(^|[/=])\.\.(/|$)", w) for w in words):
            return "パスに .. を書かない"
        if any(e.startswith("@cd=") for e in env):
            return "env -C・sudo -D で場所を変えて走らせない"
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


def tool_calls(cmd: str, cwd: pathlib.Path):
    """tools/ の道具（.py・-m tools.x）の呼び出しを (ファイル名, 引数, 働く場所) で返す。"""
    where = pathlib.Path(cwd).resolve()
    for env, words in expand(cmd):
        head = words[0].rpartition("/")[2]
        if head in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        runner = head in ("uv", "uvx") or re.fullmatch(r"python[\d.]*", head)
        at = next((i for i, w in enumerate(words) if (i == 0 or runner) and script_name(w).endswith(".py")), None)
        if at is None:
            continue
        base = moved(env, where)
        if "--directory" in words[:at]:
            base = move(base, words[words.index("--directory") + 1])
        yield script_name(words[at]), words[at + 1:], base


def option_values(args: list[str], full: str) -> list[str]:
    """--name の値（次の語か =）。argparse は省略形（--na）も受ける。値が無ければ空。"""
    out = []
    for i, a in enumerate(args):
        option, eq, value = a.partition("=")
        if len(option) > 2 and option.startswith("--") and full.startswith(option) and (eq or i + 1 < len(args)):
            out.append(value if eq else args[i + 1])
    return out


def resolved(value: str, base: pathlib.Path | None) -> pathlib.Path | None:
    """コマンドに書いた場所の絶対パス。変数の展開などで読めなければ None。"""
    if "$" in value or "`" in value or base is None:
        return None
    return (base / pathlib.Path(value).expanduser()).resolve()


def tool_outputs(cmd: str, cwd: pathlib.Path) -> list[tuple[str, bool]]:
    """tools/ の道具が、引数で指した先に書くもの。[(絶対パス。読めなければ ?/ の形, ディレクトリか)]。
    コマンドに書いた指定と位置の引数だけを見る。plan.json などのファイルの中で指す先は plan_reason で見る。"""
    out = []
    for name, args, base in tool_calls(cmd, cwd):
        if name not in OPTION_OUT and name not in POSITIONAL_OUT:
            continue

        def add(value: str, is_dir: bool) -> None:
            path = resolved(value, base)
            out.append((UNREADABLE + value, False) if path is None else (path.as_posix(), is_dir))

        for full, is_dir in OPTION_OUT.get(name, {}).items():
            for value in option_values(args, full):
                add(value, is_dir and not (name == "render_slides.py" and "template" in args))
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
    for env, words in expand(cmd):
        head = words[0].rpartition("/")[2]
        if head in ("cd", "pushd"):
            where = move(where, words[1] if len(words) > 1 else "~")
            continue
        here = moved(env, where)
        if not (head in REMOVERS or (head == "find" and "-delete" in words) or words[:2] == ["git", "clean"]):
            continue
        for w in words[1:]:
            if w.startswith("-") or here is None:
                continue
            path = (here / w).resolve()
            if not path.is_relative_to(root):
                continue
            rel = path.relative_to(root).as_posix()
            hit = [s for s in SIGNALS if rel == "." or s.startswith(rel + "/") or fnmatch.fnmatch(s, rel)]
            if hit:
                return f"{hit[0]} を消す（移す）"
    return None


# ---------------------------------------------------------------- 取り込みの道具（案の中の書き先・--root）
PLAN_TOOLS = ("doc_import.py", "intake.py")     # --apply --plan で、案（plan.json）の中で指すファイルを書く・移す


def root_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path, names: tuple | None = None) -> str | None:
    """tools/ の道具の --root が案件の外を指すとき、その理由。names を渡せば、その道具だけを見る。"""
    root = pathlib.Path(root).resolve()
    for name, args, base in tool_calls(cmd, cwd):
        if names is not None and name not in names:
            continue
        for value in option_values(args, "--root"):
            path = resolved(value, base)
            if path is None or not path.is_relative_to(root):
                return (f"{name} の --root が案件の外（または読めない場所）を指す（{value}）。"
                        "--root を付けずに、案件の場所で実行する")
    return None


def plan_entries(name: str, data) -> tuple[list[str], list[str]]:
    """案の (書き先のファイル, done/ に移すファイル)。形が違えば例外。"""
    moves = [str(e["file"]) for e in data["files"]]
    writes = []
    if name == "doc_import.py":
        writes = [str(c["file"]) for e in data["files"] for ch in e["changes"] for c in ch["candidates"]]
    return writes, moves


def plan_reason(cmd: str, cwd: pathlib.Path, root: pathlib.Path, guards: list[tuple[str, str, str]]) -> str | None:
    """取り込みの道具の --apply --plan が、案の中で案件の原本・受け口の外を指すとき（読めないときも）、その理由。
    道具の側（doc_import・intake）でも同じ範囲で拒否する。ここは人がいない間の二重の守り。"""
    root = pathlib.Path(root).resolve()
    for name, args, base in tool_calls(cmd, cwd):
        if name not in PLAN_TOOLS or not any(len(a) > 2 and "--apply".startswith(a.partition("=")[0]) and a.startswith("--")
                                             for a in args):
            continue
        for value in option_values(args, "--plan"):
            again = f"案を作り直す（uv run python tools/{name}）"
            plan = resolved(value, base)
            try:
                writes, moves = plan_entries(name, json.loads(plan.read_text(encoding="utf-8")))
            except (AttributeError, OSError, ValueError, KeyError, TypeError):
                return f"{name} の案（{value}）が読めないので書き先を確かめられない。{again}"
            roots = option_values(args, "--root")
            case = resolved(roots[-1], base) if roots else root
            for target in writes:
                path = resolved(target, case) if case else None
                if path is None or not path.is_relative_to(root / "docs") or path.suffix != ".yaml":
                    return f"{name} の案（{value}）の書き先が原本（docs/ の YAML）でない: {target}。{again}"
                rel = path.relative_to(root).as_posix()
                if hit := next((f"{op} {what}" for op, what, g in guards if fnmatch.fnmatch(rel, g)), None):
                    return f"{name} の案（{value}）が人を待つ所に書く（{hit}）: {target}。受け箱の「聞きたいこと」にする"
            for target in moves:
                if not movable(name, target, case):
                    return f"{name} の案（{value}）が受け口の外のファイルを移す: {target}。{again}"
    return None


def movable(name: str, target: str, case: pathlib.Path | None) -> bool:
    """案の files に書けるファイルか（置き場所は tools/deliverable_paths.py から取る）。
    doc_import は受け口の外の文書も比べられる（移さない）ので、.. で受け口から出る形だけを止める。"""
    if name == "doc_import.py":
        return ".." not in pathlib.PurePosixPath(target).parts
    import deliverable_paths as DP
    return case is not None and DP.in_inbox(case, target, ("minutes", "inquiries"))
