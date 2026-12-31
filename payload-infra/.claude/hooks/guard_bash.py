#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— 手元での反映・削除・state の書き換え・秘密情報の読み出し・force push・main への push を止める。
手元で許すのは fmt・validate・plan まで。反映は Actions（infra-apply）だけ。"""
import re
import shlex

from _common import deny, read_input

inp = read_input()
cmd = (inp.get("tool_input") or {}).get("command", "")

if re.search(r"git\s+push\b.*(--force\b|--force-with-lease|\s-f\b|\s\+\S)", cmd):
    deny("force push は止めている")


def injects_command(c: str) -> bool:
    """git fetch・git pull に、任意のコマンドが走る指定（upload-pack・receive-pack・設定の差し込み）が付いているか。
    fetch・pull は settings.json で許可しているので、確認の問いが出ないこの形をここで止める。長い指定は省略形（--upl）も見る。"""
    for line in c.replace("\\\n", " ").replace("`", ";").splitlines():
        lex = shlex.shlex(line, posix=True, punctuation_chars=True)
        lex.whitespace_split = True
        try:
            toks = list(lex)
        except ValueError:          # 引用符が閉じていない行は、空白で分けて見る
            toks = line.split()
        for i, t in enumerate(toks):
            if t != "git" and not t.endswith("/git"):
                continue
            j, config = i + 1, False
            while j < len(toks) and toks[j].startswith("-"):          # git の直後の全体の指定（-C・-c など）
                config |= toks[j].startswith(("-c", "--config"))
                j += 2 if toks[j] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env") else 1
            if j >= len(toks) or toks[j] not in ("fetch", "pull"):
                continue
            if config:
                return True
            for a in toks[j + 1:]:
                if a and set(a) <= set(";|&()"):
                    break
                name = a.split("=")[0]
                if (name.startswith("--upl") and "--upload-pack".startswith(name)) \
                        or (name.startswith("--rece") and "--receive-pack".startswith(name)) \
                        or name.startswith("--con") or re.match(r"-[46afkmnpPqrtv]*[uc]", a):
                    return True
    return False


def git_calls(c: str, depth: int = 0):
    """コマンドの中の git の呼び出しを (副コマンド, 引数) で返す。bash -c・eval の中身も見る。引用符の中の文は呼び出しに数えない。"""
    lex = shlex.shlex(c.replace("\\\n", " ").replace("`", ";"), posix=True, punctuation_chars=";|&()<>\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    try:
        toks = list(lex)
    except ValueError:          # 引用符が閉じていないときは、空白で分けて見る
        toks = c.split()
    parts = [[]]
    for t in toks:
        if set(t) <= set(";|&()\n"):
            parts.append([])
        else:
            parts[-1].append(t)
    for words in parts:
        words = words[:next((i for i, w in enumerate(words) if w.startswith("#")), len(words))]     # コメント
        for i, t in enumerate(words):
            name = t.rpartition("/")[2]
            if depth < 2 and name == "eval":
                yield from git_calls(" ".join(words[i + 1:]), depth + 1)
            if depth < 2 and name in ("bash", "sh", "zsh"):
                for j in range(i + 1, len(words) - 1):
                    if re.fullmatch(r"-\w*c", words[j]):
                        yield from git_calls(words[j + 1], depth + 1)
            if name != "git":
                continue
            j = i + 1
            while j < len(words) and words[j].startswith("-"):
                j += 2 if words[j] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env") else 1
            if j < len(words):
                yield words[j], words[j + 1:]


def discards_changes(c: str) -> bool:
    """作業の木の変更を黙って捨てる git の操作があるか。長い指定は省略形（--har）も見る。"""
    for sub, args in git_calls(c):
        end = args.index("--") if "--" in args else len(args)
        flags = [a for a in args[:end] if a.startswith("-")]

        def short(letter: str, takes_value: str = "") -> bool:        # まとめ書き（-qf）。値を取る文字の後ろは値
            return any(not f.startswith("--") and letter in re.split(f"[{takes_value}]" if takes_value else "(?!)", f[1:])[0]
                       for f in flags)

        def long(name: str) -> bool:
            return any(len(f.split("=")[0]) >= 4 and name.startswith(f.split("=")[0]) for f in flags)

        if sub in ("switch", "checkout"):
            if short("f", "bBcC") or long("--force") or long("--discard-changes"):
                return True
            if sub == "checkout" and (args[end + 1:] or any(a in (".", "./", ":/", "*") for a in args)):
                return True
        elif sub == "restore" and not (short("h") or long("--help")):
            staged = short("S", "s") or long("--staged")
            worktree = short("W", "s") or long("--worktree")
            if not staged or worktree:
                return True
        elif sub == "clean" and (short("f", "e") or long("--force")) and not (short("n", "e") or long("--dry-run")):
            return True
        elif sub == "reset" and long("--hard"):
            return True
    return False


DISCARDS = "作業中の変更を捨てる操作は人が手で行う（git の --discard-changes・-f・checkout --・restore・clean -f・reset --hard）"


# 人の承認と鍵の設定（environment・承認の待ち・secret・変数・枝の保護）。AI は読むだけ。アプリのリポジトリの守りと同じ対象
APPROVAL_PATH = re.compile(r"pending_deployments|/environments(/|\?|$)|actions/(secrets|variables)|deployment_protection_rule"
                           r"|review_custom_gates|/branches/.+?/protection|/rulesets(/|\?|$)")
APPROVAL_GRAPHQL = re.compile(r"approveDeployments|rejectDeployments|(create|update|delete)(Environment|BranchProtectionRule|RepositoryRuleset)")
GRAPHQL_FILE = re.compile(r"^(-[fF]|--field=|--raw-field=)?query=@|^--input")            # 中身が読めない形
WRITE_FLAGS = ("-f", "-F", "-d", "--field", "--raw-field", "--input", "--data", "--data-raw", "--data-binary", "--form", "--post-data")
CURL_BODY = ("--data", "--data-raw", "--data-binary", "--data-ascii", "--data-urlencode", "--json", "--form", "--form-string",
             "--upload-file")
CURL_VALUE = "AbcCdDeEFhHKmoPQrtTuUwxXyYz"            # 値を取る 1 文字の指定
# コマンドの前に置く語と、その値を次の語に取る指定。ここを読み飛ばして、走らせるコマンドを見る
PREFIXES = {"env": ("-u", "-C", "--unset", "--chdir"), "command": (), "builtin": (), "exec": ("-a",), "nohup": (), "setsid": (),
            "time": ("-o", "-f"), "timeout": ("-s", "-k", "--signal", "--kill-after"), "nice": ("-n", "--adjustment"),
            "ionice": ("-c", "-n", "-p"), "stdbuf": ("-i", "-o", "-e"), "doas": ("-u", "-C"),
            "sudo": ("-u", "-g", "-h", "-p", "-C", "-D", "-r", "-t", "-U"),
            "xargs": ("-I", "-n", "-P", "-L", "-d", "-E", "-a", "-s")}
SHELL_WORDS = ("if", "then", "elif", "else", "while", "until", "do", "!", "{")


def segments(c: str, depth: int = 0):
    """区切り（; | & ( ) 改行）で分けた語の並び。bash -c・eval の中身も見る。引用符の中の文はコマンドに数えない。"""
    lex = shlex.shlex(c.replace("\\\n", " ").replace("`", ";"), posix=True, punctuation_chars=";|&()<>\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    try:
        toks = list(lex)
    except ValueError:          # 引用符が閉じていないときは、空白で分けて見る
        toks = c.split()
    parts = [[]]
    for t in toks:
        if set(t) <= set(";|&()\n"):
            parts.append([])
        else:
            parts[-1].append(t)
    for words in parts:
        yield words
        for i, t in enumerate(words):
            name = t.rpartition("/")[2]
            if depth < 2 and name == "eval":
                yield from segments(" ".join(words[i + 1:]), depth + 1)
            if depth < 2 and name in ("bash", "sh", "zsh"):
                for j in range(i + 1, len(words) - 1):
                    if re.fullmatch(r"-\w*c", words[j]):
                        yield from segments(words[j + 1], depth + 1)


def curl_writes(args: list[str]) -> bool:
    """curl の指定が、読み取りでない形か。小文字の -f は失敗を値で返す指定。まとめ書き（-fsSX）も読む。"""
    method, body = None, False
    for i, a in enumerate(args):
        if a.startswith("--"):
            key, eq, value = a.partition("=")
            if key == "--request":
                method = value if eq else "".join(args[i + 1:i + 2])
            body |= key in CURL_BODY
        elif a.startswith("-"):
            for j, letter in enumerate(a[1:], 1):
                if letter == "X":
                    method = a[j + 1:] or "".join(args[i + 1:i + 2])
                body |= letter in "dFT"
                if letter in CURL_VALUE:          # この後ろの文字は値
                    break
    return method.upper() not in ("GET", "HEAD") if method else body


def bare(words: list[str]) -> list[str]:
    """前置きの語・制御の語・代入・timeout の秒数を外した、走らせるコマンドからの語。"""
    words = list(words)
    while words:
        name = words[0].rpartition("/")[2]
        if name in PREFIXES:
            takes, words = PREFIXES[name], words[1:]
            while words and words[0].startswith("-"):
                if words.pop(0) in takes and words:
                    words.pop(0)
        elif name in SHELL_WORDS or re.fullmatch(r"[A-Za-z_]\w*=.*|\d+(\.\d+)?[smhd]?", words[0]):
            words = words[1:]
        else:
            break
    return words


def writes(args: list[str]) -> bool:
    """gh api・curl の指定が、読み取りでない形か。"""
    for i, a in enumerate(args):
        if a in ("-X", "--method", "--request"):
            return args[i + 1:i + 2] != [] and args[i + 1].upper() not in ("GET", "HEAD")
        if a.startswith(("--method=", "--request=")) or (a.startswith("-X") and len(a) > 2):
            return a.rpartition("=" if "=" in a else "-X")[2].upper() not in ("GET", "HEAD")
    return any(a.partition("=")[0] in WRITE_FLAGS or (a[:2] in ("-f", "-F", "-d") and len(a) > 2) for a in args)


def changes_approval(c: str, depth: int = 0) -> bool:
    if depth < 2:      # 引用符の中の $( ) はシェルが走らせる
        if any("<<" not in inner and changes_approval(inner, depth + 1) for inner in re.findall(r"\$\(([^()]*)\)", c)):
            return True
    for words in segments(c):
        words = bare(words)
        head, args = (words[0].rpartition("/")[2], words[1:]) if words else ("", [])
        if head == "gh":
            found, skip = [], False
            for a in args:              # -R・--repo の値は副コマンドに数えない
                if skip or a.startswith("-"):
                    skip = not skip and a in ("-R", "--repo")
                else:
                    found.append(a)
            if found[:1] and found[0] in ("secret", "variable") and found[1:2] and found[1] in ("set", "delete", "remove"):
                return True
            if found[:1] == ["api"]:
                if "graphql" in found and any(APPROVAL_GRAPHQL.search(a) or GRAPHQL_FILE.search(a) for a in args):
                    return True
                if any(APPROVAL_PATH.search(a) for a in args) and writes(args):
                    return True
        if head in ("curl", "wget", "http", "https") and (curl_writes if head == "curl" else writes)(args) \
                and any("api.github.com" in a and APPROVAL_PATH.search(a) for a in args):
            return True
    return False

if changes_approval(cmd):
    deny("承認・environment・secret・変数・枝の保護の書き込みは人が GitHub でする（本番の承認の設定を AI が動かさない）")

if injects_command(cmd):
    deny("任意のコマンドが走るため、この形は使えない（git fetch・git pull の --upload-pack・-u・--receive-pack・-c・--config）")

if discards_changes(cmd):
    deny(DISCARDS)

if re.search(r"git\s+push\b[^;&|]*\s(\S+:)?main(?![\w/.-])", cmd):
    deny("main へ直接 push しない。ブランチに push して PR を出す（マージは人）")
if re.search(r"\bterraform\s+(-chdir=\S+\s+)?(apply|destroy|import)\b", cmd) or re.search(r"\bterraform\s+(-chdir=\S+\s+)?state\s+(rm|mv|push)\b", cmd):
    deny("terraform の apply・destroy・import・state の書き換えは手元で打たない。反映は Actions（infra-apply）だけ。手元は fmt・validate・plan まで")
if re.search(r"\bvercel\b[^;&|]*(--prod\b|\bdeploy\b|\bremove\b|\brm\b|\benv\s+(add|rm)\b)", cmd):
    deny("Vercel への反映・削除・環境変数の変更は手元で打たない（Actions だけ）")
if re.search(r"\bneonctl\b[^;&|]*\b(create|delete|reset|set-default|restore)\b", cmd):
    deny("Neon の作成・削除・初期化は手元で打たない（Actions だけ）")
if re.search(r"\baws\s+\S+\s+(create|delete|put|update|terminate|run|deploy|start|stop|attach|detach|modify)", cmd):
    deny("AWS への書き込みのコマンドは止めている（反映は Actions だけ。手元の鍵は使わない）")
if re.search(r"(^|[\s;|&])(cat|less|head|tail|source|\.)\s+[^\s]*(\.env\b|\.tfvars\b|\.tfstate\b)", cmd):
    deny(".env・tfvars・tfstate は読まない（秘密情報を含みうる）")
