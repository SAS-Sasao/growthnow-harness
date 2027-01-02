#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— force push・main への push・フェーズゲートのタグ・秘密情報の読み出し・クラウドへの反映と削除・守るパスへの Bash での書き込みを止める。
コマンドの文字列で見分けるため漏れは残る。最後は CODEOWNERS と spec-check がマージの段で止める。"""
import fnmatch
import itertools
import json
import math
import os
import pathlib
import re
import shlex

from _fail_closed import deny_unsure, fail_closed, read_strict

fail_closed(deny_unsure)   # 下の部品の読み込みで落ちても止める
import after_bash
from _common import (LEAD_MARK, LOCAL_MODE, SWITCH, deny, lead_config, lead_session, local_source, match, nobody, policy, rel,
                     root, test_locks, who)
from _answer import ANSWER, PLACE, answer_reason, record_reason
from _lead_bash import (BLOCKS, PLAN_TOOLS, SHELLS, UNREADABLE, Git, expand, find_names, find_starts, gh_reason, inside, main_git, move, moved,
                        moving as moves_place, parse_git, placed, plan_reason, redirect_targets, root_reason, run_targets, shell_args,
                        signal_reason, strip_comments, tool_outputs, unread_reason, unwrap)
from _shell_text import LITERAL, read_shell
from _definition import DEFINED, NAMES, defined, definition, place_reason, rules, table
from _unattended import unknown_reason
from _web_tests import is_web_test, web_tests
from _project_guards import (CURL_VALUE, approval_reason, change_approval_reason, dependency_reason, git_override, mode_file_write, moves_remote_record,
                             commands, publish_reason, tunnel_reason, unreadable_workflow, user_config_write, writes_git_record)

inp = read_strict()
if not after_bash.sound(str(root(inp)), os.path.dirname(os.path.abspath(__file__))):      # 守りの写しが書き換わっている。settings.json の文が、案件の側で見直す
    raise SystemExit(3)
if why := after_bash.unsure(str(root(inp))):
    deny(why)
cmd = (inp.get("tool_input") or {}).get("command", "")
agent = who(inp)

TAG_LIST = re.compile(r"-[linv]*[lnv]\d*|--(list|points-at|contains|no-contains|merged|no-merged|verify)(=.*)?")   # 一覧・確かめ
TAG_SAFE = re.compile(r"-i|--(sort|format)=.*|--(column|no-column|ignore-case)(=.*)?")


def drop_read_tags(c: str) -> str:
    """読むだけの git tag（一覧）を取り除く。タグを作る・消すの止めに当てないため。一覧と言い切れないものは残す。"""
    def repl(m: re.Match) -> str:
        words, after = m[1].split(), m.string[m.end():m.end() + 1]
        if after and after in "<>" and words and words[-1].isdigit():   # 2>/dev/null の 2
            words = words[:-1]
        listing = any(TAG_LIST.fullmatch(w) for w in words)
        options = all(TAG_LIST.fullmatch(w) or TAG_SAFE.fullmatch(w) for w in words if w.startswith("-"))
        bare = not any(not w.startswith("-") for w in words) and not (after and after in "(`")
        return "git-tag-read " if options and (listing or bare) else m[0]

    return re.sub(r"git\s+tag(?![\w-])([^;&|<>\n()`]*)", repl, c)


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


def git_calls(c: str, where, depth: int = 0):
    """コマンドの中の git の呼び出しを (副コマンド, 引数, 働く場所) で返す。bash -c・eval の中身も見る。引用符の中の文は呼び出しに数えない。
    cd と git -C を追う。場所が読めないとき（cd "$X" など）は None。"""
    lex = shlex.shlex(c.replace("\\\n", " ").replace("`", ";"), posix=True, punctuation_chars=";|&()<>\n")
    lex.whitespace, lex.whitespace_split, lex.commenters = " \t\r", True, ""
    try:
        toks = list(lex)
    except ValueError:          # 引用符が閉じていないときは、空白で分けて見る
        toks = c.split()
    parts, skip = [[]], False
    for t in toks:
        if set(t) <= set(";|&()\n"):
            parts.append([])
            skip = False
        elif skip:                                          # 行き先の指定の先（2>/dev/null の /dev/null）
            skip = False
        elif re.fullmatch(r"[<>&|]*[<>][<>&|]*", t):
            if parts[-1] and parts[-1][-1].isdigit():
                parts[-1].pop()
            skip = True
        else:
            parts[-1].append(t)
    for words in parts:
        words = words[:next((i for i, w in enumerate(words) if w.startswith("#")), len(words))]     # コメント
        marks, bare = unwrap(words)
        if bare and bare[0] in ("cd", "pushd"):
            to = [w for w in bare[1:] if w == "-" or not w.startswith("-")]
            where = move(where, to[0] if to else "~")
        for i, t in enumerate(words):
            name = t.rpartition("/")[2]
            if depth < 2 and name == "eval":
                yield from git_calls(" ".join(words[i + 1:]), where, depth + 1)
            if depth < 2 and name in SHELLS and (text := shell_args(words[i:])[0]):
                yield from git_calls(text, where, depth + 1)
            if name != "git":
                continue
            j, at = i + 1, moved(marks, where)                        # env -C・sudo -D の先
            while j < len(words) and words[j].startswith("-"):
                if words[j] == "-C" and j + 1 < len(words):
                    at = move(at, words[j + 1])
                elif words[j].startswith(("--git-dir", "--work-tree")):
                    at = None
                j += 2 if words[j] in ("-C", "-c", "--git-dir", "--work-tree", "--namespace", "--config-env") else 1
            if j < len(words):
                yield words[j], words[j + 1:], at


DISCARDS = "作業中の変更を捨てる操作は人が手で行う（git の --discard-changes・-f・checkout --・checkout <ファイル>・restore・clean -f・reset --hard）"


SWITCH_HINT = "。枝を切り替えるだけなら git switch <枝> を使う"


def checkout_paths(args: list[str], flags: list[str], end: int, where) -> str | None:
    """-- を付けない git checkout が、ファイルを戻し得るときの理由。枝の切り替えと言い切れれば None。"""
    if any(f == "--orphan" or re.fullmatch(r"-[qfmtl]*[bB].*", f) for f in flags):     # 枝を作る形はパスを取らない
        return None
    names = [a for a in args[:end] if a == "-" or not a.startswith("-")]
    if not names or names in (["-"], ["@{-1}"]):
        return None
    if len(names) > 1:
        return f"git checkout に「{' '.join(names)}」と並べるとファイルを書き戻して、{DISCARDS}{SWITCH_HINT}"
    name = names[0]
    if where is None or "$" in name:
        return f"git checkout の「{name}」が枝かファイルか読めないので、{DISCARDS}{SWITCH_HINT}"
    # 消したファイル（追跡の一覧にある）も、戻すと変更を捨てる。枝と同じ名前のファイルがある形も見分けられないので止める
    if (where / name).exists() or Git.read(where, "ls-files", "--", name):
        return f"git checkout の「{name}」はファイルを指すので、{DISCARDS}{SWITCH_HINT}"
    return None


def discards_changes(c: str, cwd) -> str | None:
    """作業の木の変更を黙って捨てる git の操作があれば、その理由。長い指定は省略形（--har）も見る。"""
    for sub, args, where in git_calls(c, cwd):
        end = args.index("--") if "--" in args else len(args)
        flags = [a for a in args[:end] if a.startswith("-") and a != "-"]

        def short(letter: str, takes_value: str = "") -> bool:        # まとめ書き（-qf）。値を取る文字の後ろは値
            return any(not f.startswith("--") and letter in re.split(f"[{takes_value}]" if takes_value else "(?!)", f[1:])[0]
                       for f in flags)

        def long(name: str) -> bool:
            return any(len(f.split("=")[0]) >= 4 and name.startswith(f.split("=")[0]) for f in flags)

        if sub in ("switch", "checkout"):
            if short("f", "bBcC") or long("--force") or long("--discard-changes"):
                return DISCARDS
            if sub == "checkout":
                if args[end + 1:] or any(a in (".", "./", ":/", "*") for a in args):
                    return DISCARDS
                if short("p", "bB") or long("--patch") or long("--pathspec-from-file"):     # ファイルを戻す指定（省略形も）
                    return DISCARDS + SWITCH_HINT
                if reason := checkout_paths(args, flags, end, where):
                    return reason
        elif sub == "restore" and not (short("h") or long("--help")):
            staged = short("S", "s") or long("--staged")
            worktree = short("W", "s") or long("--worktree")
            if not staged or worktree:
                return DISCARDS
        elif sub == "clean" and (short("f", "e") or long("--force")) and not (short("n", "e") or long("--dry-run")):
            return DISCARDS
        elif sub == "reset" and long("--hard"):
            return DISCARDS
    return None


if injects_command(cmd):
    deny("任意のコマンドが走るため、この形は使えない（git fetch・git pull の --upload-pack・-u・--receive-pack・-c・--config）")

if (re.search(r"git\s+tag\b.*\b(req|spec)/v", cmd) and re.search(r"git\s+tag(?![\w-])", drop_read_tags(cmd))) or re.search(r"git\s+push\b.*\b(req|spec)/v", cmd):
    deny("フェーズゲートのタグ（req/vN・spec/vN）は workflow（req-release・spec-release）だけが打つ")
if what := change_approval_reason(cmd):
    deny(f"変更の承認は、人が GitHub の画面（Actions の「変更の承認」）で起動して記録する。担当もリードも打たない（{what}）")
if re.search(r"(^|[\s;|&])(cat|less|head|tail|source|\.)\s+[^\s]*\.env\b", cmd):
    deny(".env などの秘密情報は読まない")
if (what := publish_reason(cmd)) and (source := local_source(root(inp))):     # 下の反映の止めより先（理由を分かるようにする）
    deny(f"{LOCAL_MODE}: {what}（{source}）。{SWITCH}")
if what := unreadable_workflow(cmd):    # どのモードでも。「変更の承認」の起動と見分けられない
    deny(f"workflow は、名前（ファイルの名前）で起動する。番号・変数・名前なしでは、何を起動するかが分からない: {what}")
if what := tunnel_reason(cmd):          # どのモードでも。鍵が要らないので、鍵の置き場の壁では止まらない
    deny(f"手元の口を外に出すトンネルは、どのモードでも使わない: {what}（デプロイの手順ではない。要るときは人が手で開く）")
if what := approval_reason(cmd):        # どのモードでも。外に出す操作の壁（人の承認と鍵）を AI が動かさない
    deny(f"デプロイの承認と environment・secret の設定は人が GitHub の画面で行う: {what}")
if (name := git_override(cmd)) and (source := local_source(root(inp))):
    deny(f"デプロイのモードが local の間は、git の設定や場所を差し替える指定（{name}）を使わない（origin/main の記録を偽れる。{source}）")
if (name := writes_git_record(cmd)) and (source := local_source(root(inp))):
    deny(f"デプロイのモードが local の間は、{name} で .git の設定と参照を書き換えない（origin/main の記録を偽れる。{source}）")
if re.search(r"\baws\s+\S+\s+(create|delete|put|update|terminate|run|deploy|start|stop)", cmd):
    deny("AWS への書き込みのコマンドは止めている（反映は Actions だけ）")
if re.search(r"git\s+push\b[^;&|]*\s(\S+:)?main(?![\w/.-])", cmd):
    deny("main へ直接 push しない。ブランチに push して PR を出す（マージは人）")
if re.search(r"\bterraform\s+(-chdir=\S+\s+)?(apply|destroy)\b", cmd) or re.search(r"\bterraform\s+(-chdir=\S+\s+)?state\s+(rm|push)\b", cmd):
    deny("terraform の apply・destroy・state の書き換えは手元で打たない。反映はインフラのリポジトリの Actions（infra-apply）だけ。手元は plan まで")
if re.search(r"\bvercel\b[^;&|]*(--prod\b|\bremove\b|\brm\b)", cmd):
    deny("Vercel の本番への反映と削除は手元で打たない。反映は Actions（poc-deploy・infra-apply）だけ")
if re.search(r"\bneonctl\b[^;&|]*\b(delete|reset)\b", cmd):
    deny("Neon のプロジェクト・ブランチの削除と初期化は手元で打たない")

pol = policy()


def sed_files(args: list[str]) -> list[str]:
    """sed -i が書き換えるファイル。式（-e・-f が無ければ最初の引数）は数えない。"""
    files, given, rest = [], False, list(args)
    while rest:
        a = rest.pop(0)
        if a == "--":
            files += rest
            break
        key, eq, _ = a.partition("=")           # --expression・--file は省略形も（--e・--fi）
        long = len(key) > 2 and ("--expression".startswith(key) or len(key) > 3 and "--file".startswith(key))
        if re.fullmatch(r"-[nErsz]*[ef]", a) or (long and not eq):
            given, rest = True, rest[1:]
        elif re.match(r"-[nErsz]*[ef]", a) or long:
            given = True
        elif not a.startswith("-"):
            files.append(a)
    return files if given else files[1:]


def git_plain(toks: list[str]) -> list[str]:
    """git -C x mv … は git mv … と同じに見る。"""
    if not toks or toks[0].rpartition("/")[2] != "git":
        return toks
    i = 1
    while i < len(toks) and toks[i] in ("-C", "-c"):
        i += 2
    return [toks[0], *toks[i:]]


def copy_args(args: list[str], at: pathlib.Path | None = None) -> tuple[list[str], list[str]]:
    """mv・cp・ln の (書き先, 元)。フォルダへ入れる形（-t・終わりの /・今あるフォルダ）は、中にできる名前で返す。at は走る場所（既定は案件の直下）。"""
    to, names, rest = None, [], list(args)
    while rest:
        a = rest.pop(0)
        key, eq, value = a.partition("=")
        if a == "--":
            names += rest
            break
        if m := re.fullmatch(r"-[A-RT-Za-su-z]*t(.*)", a):                       # -t 先・-rt 先・-t先（S は後ろに語を取る）
            to = m[1] or "".join(rest[:1])
            rest = rest[0 if m[1] else 1:]
        elif len(key) > 3 and "--target-directory".startswith(key):
            to = value if eq else "".join(rest[:1])
            rest = rest[0 if eq else 1:]
        elif not a.startswith("-"):
            names.append(a)
    if to is None:
        if len(names) < 2:
            return [], names
        to = names.pop()
        if not to.endswith("/") and not ((at or root(inp)) / to.strip("'\"")).is_dir():
            return [to], names
    return [f"{to.rstrip('/')}/{n.rstrip('/').rpartition('/')[2]}" for n in names], names


CACHES = ("*.pyc", "*.pyo", "__pycache__", ".pytest_cache", ".ruff_cache", ".mypy_cache", ".DS_Store")      # 消しても作り直される物


def more_writes(words: list[str]) -> list[str]:
    """find -delete が消す所（場所/{}）と、curl -o・-O が書くファイル。引用符を解いた語だけで見る。"""
    head, args = words[0].rpartition("/")[2], words[1:]
    if head == "find" and "-delete" in args:
        take = [n for _, n in find_names(words)["take"]]
        return [] if take and all(n in CACHES for n in take) else [s.rstrip("/") + "/{}" for s in find_starts(words)]
    if head != "curl":
        return []
    out, folder, remote, urls, rest = [], "", False, [], list(args)
    while rest:
        a = rest.pop(0)
        key, eq, value = a.partition("=")
        if a.startswith("--"):
            if key in ("--output", "--output-dir"):
                value = value if eq else "".join(rest[:1])
                rest = rest[0 if eq else 1:]
                out, folder = ([*out, value], folder) if key == "--output" else (out, value)
            remote |= key in ("--remote-name", "--remote-name-all")
        elif a.startswith("-"):
            for j, letter in enumerate(a[1:], 2):
                remote |= letter == "O"
                if letter in CURL_VALUE:                                  # この後ろの文字か、次の語が値
                    value = a[j:] or "".join(rest[:1])
                    rest = rest[0 if a[j:] else 1:]
                    out += [value] * (letter == "o")
                    break
        else:
            urls.append(a)
    if remote:
        out += [u.partition("?")[0].rpartition("/")[2] for u in urls if "/" in u]
    return [f"{folder.rstrip('/')}/{o}" if folder else o for o in out if o != "-"]


FOUND: dict[str, list[dict]] = {}        # find の {} の書き先 → 選ぶ名前の条件


def word_writes(toks: list[str], branch_ok: bool, at: pathlib.Path | None = None) -> list[str]:
    """1 つのコマンドの語が、書き換える・消す先（らしきもの）。"""
    if not toks:
        return []
    toks = git_plain(toks)
    head, out = toks[0].rpartition("/")[2], []
    if head in ("mv", "cp", "ln"):
        out += copy_args(toks[1:], at)[0]
    if head in ("rm", "truncate", "unlink"):
        out += [t for t in toks[1:] if not t.startswith("-")]
    if head == "sed" and any(re.match(r"-[nErszbu]*i", t) or len(t) > 2 and "--in-place".startswith(t.partition("=")[0])
                             for t in toks[1:]):
        out += sed_files(toks[1:])
    if head == "git" and len(toks) > 1 and toks[1] in ("checkout", "restore", "rm", "mv"):
        found = [t for t in toks[2:] if "/" in t]
        if branch_ok and toks[1] == "checkout":
            if "--" in toks:
                found = toks[toks.index("--") + 1:]
            elif "-b" in toks or "-B" in toks:
                found = []
            else:
                found = [t for t in found if (root(inp) / t).exists()]
        out += found
    return out


def written_paths(c: str, branch_ok: bool = False) -> list[str]:
    """コマンドが書き込む先（らしきもの）。読むだけのコマンド（pytest の 2>&1 など）は拾わない。
    branch_ok: git checkout のブランチ名（feat/x）を書き込み先に数えない（案件リードは枝を切る）。"""
    out = []
    for part in re.split(r"[;&|]+", c):
        out += [m for m in re.findall(r"(?<![0-9&])>{1,2}\s*['\"]?([^\s'\";&|]+)", part) if not m.startswith("&") and m != "/dev/null"]
        if m := re.search(r"\btee\s+(?:-a\s+)?(\S+)", part):
            out.append(m.group(1))
        if (words := part.split())[:1] != ["sed"]:          # sed は引用符を解いた語（下）で見る。空白の入る式を数え違える
            out += word_writes(words, branch_ok)
    out += [t for t in redirect_targets(c) if t != "/dev/null"]
    base = root(inp)
    # 前置き（nice・timeout など）を外し、bash -c の中と改行の後まで分けた語でも見る
    cwd = pathlib.Path(inp.get("cwd") or base)
    for env, words in expand(c):
        found = word_writes(words, branch_ok) + more_writes(words) + [e[len("@out="):] for e in env if e.startswith("@out=")]
        if any(e.startswith("@cd=") for e in env):                        # env -C・sudo -D の先への相対
            to = moved(env, cwd)
            found = [UNREADABLE + t if to is None else str(to / t) for t in found]
        names = [json.loads(e[len("@names="):]) for e in env if e.startswith("@names=")] + [find_names(words)] * (words[0].rpartition("/")[2] == "find")
        for t in found:
            if "{}" in t and names:
                FOUND.setdefault(rel(t, base) or t, []).append(names[-1])
        out += [t for t in found if t != "/dev/null"]
    res = []
    for o in out:
        r = rel(o.strip("'\""), base)
        res.append(r if r is not None else o)
    return list(dict.fromkeys(res))


# ---------------------------------------------------------------- 作り方の定義のある案件の読み方（場所を追う）
TO = "\ue001"                 # 行き先の指定（> など）の印。語の並びに残して、cd と同じ順で場所を決める
REDIRECTS = re.compile(r"""\\.|'[^']*'|"(?:\\.|[^"\\])*"|[<>]\(|(?:(?<![^\s;&|()])\d+)?(&>>?|<>|>>|>\||>&(?!\s*[\d-])|>(?!&))""", re.S)
VARIABLE = re.compile(r"\$\{(\w+)\}|\$(\w+)")
RENAMES = ("rm", "unlink", "truncate", "mv", "cp", "ln", "tee")


def values(name: str) -> list[str] | None:
    """変数が取る値（for の並びと代入。* の形はそのまま）。コマンドの字から決まらなければ None。"""
    if re.search(rf"\b(?:read|mapfile|readarray|getopts|printf\s+-v|declare|typeset|local|select|unset)\b[^;|&\n]*\b{name}\b|\b{name}(?:\+=|\[)|\$\{{{name}:?=|\(\([^\n]*\b{name}\b", cmd):
        return None
    found = [w for m in re.finditer(rf"\bfor\s+{name}\s+in\s+([^;\n]*)", cmd) for w in m[1].split()] \
        + re.findall(rf"(?:^|[\s;&|(]){name}=(\"[^\"]*\"|'[^']*'|[^\s;&|)]*)", cmd)
    return None if not found or any(re.search(r"[$`{(\\]", w) for w in found) else [w.strip("'\"") for w in found]


def filled(t: str) -> list[str] | None:
    """変数に値を入れた形の全部。読めなければ None。"""
    names = list(dict.fromkeys(a or b for a, b in VARIABLE.findall(t)))
    if re.search(r"[$`]", VARIABLE.sub("", t)):
        return None
    rows = [values(n) for n in names]
    if any(r is None for r in rows) or len(names) > 3 or any(len(r) > 50 for r in rows) or math.prod(map(len, rows)) > 1000:      # 重ねた for は、掛けた数で長くかかる
        return None
    return [VARIABLE.sub(lambda m: pick[m[1] or m[2]], t) for pick in (dict(zip(names, x)) for x in itertools.product(*rows))]


def located_writes(c: str) -> tuple[list[str], list[str], list[str]]:
    """(書き先, mv の元, 2 つ目の名前が付く元)。cd・git -C・呼び出しの今の場所を追い、案件の直下からのパスで返す。
    走る場所か名前が決まらない物は ?/ の形（呼ぶ側は止める）。読むのは written_paths と同じ命令だけで、知らない命令が書く物は、ここでは分からない。"""
    base = root(inp)
    wrote, took, linked = [], [], []

    def put(into: list[str], t: str, at: pathlib.Path | None) -> None:
        if t == "/dev/null":
            return
        for v in [UNREADABLE + t] if (names := filled(t)) is None else names:
            v = v.replace(LITERAL, "$")
            if not v.startswith(UNREADABLE) and (v.startswith("~") or re.search(r"\{\}.*\.\.", v) or at is None and not v.startswith("/")):
                v = UNREADABLE + v
            if not v.startswith(UNREADABLE):
                full = str((at or base) / v)
                r = rel(full, base)
                v = full if r is None else "{}" if r == "." else r
            into.append(v)

    def copied(head: str, args: list[str], at: pathlib.Path | None) -> None:
        to, names = copy_args(args, at)
        flags = [a for a in args if a.startswith("-")]
        short = "".join(a[1:] for a in flags if not a.startswith("--"))
        long = [a for a in flags if len(a) > 3 and a.startswith("--")]
        symbolic = "s" in short or any("--symbolic-link".startswith(a) for a in long)
        if head == "ln" and not to:                                       # ln <元> は、今の場所に同じ名前で作る
            to = [n.rstrip("/").rpartition("/")[2] for n in names]
        for t in to:
            put(wrote, t, at)
        if head == "mv":
            for n in names:
                put(took, n, at)
        elif head == "ln" or symbolic or "l" in short or any("--link".startswith(a) for a in long):
            near = symbolic and not ("r" in short and head == "ln" or any("--relative".startswith(a) for a in long))
            for n in names:                                               # 印だけのリンクの先は、リンクを置いた場所から読む
                for t in to if near and not n.startswith("/") else [""]:
                    put(linked, f"{t.rpartition('/')[0] or '.'}/{n}" if t else n, at)

    def one(env: list[str], words: list[str], at: pathlib.Path | None, depth: int) -> None:
        at, head = moved(env, at), words[0].rpartition("/")[2]
        for e in env:
            if e.startswith("@out="):
                put(wrote, e[len("@out="):], at)
        if head in SHELLS and (text := shell_args(words)[0]):
            return read(text, at, depth + 1)
        found: list[str] = []
        if head == "git":
            if any(w.startswith(("--git-dir", "--work-tree")) for w in words) or any(e.startswith("GIT_") for e in env):
                at = None
            sub, args, at = parse_git(words, at)
            if sub == "mv":
                copied("mv", args, at)
            elif sub == "rm":                                             # Git の * は / も越える
                found = [UNREADABLE + a if a.startswith(":") else a.replace("*", "{}") for a in args if not a.startswith("-")]
                found += [UNREADABLE + a for a in args if a.startswith("--pathspec-from")]
            else:
                found = word_writes(["git", sub, *args], False, at)
            writes = sub in ("rm", "mv")
        elif head in ("mv", "cp", "ln"):
            copied(head, words[1:], at)
            writes = True
        else:
            found = word_writes(words, False, at) + more_writes(words)
            if head == "tee":
                found += [w for w in words[1:] if not w.startswith("-")]
            writes = head in RENAMES or head == "sed" and any(re.match(r"-[nErszbu]*i|--in", w) for w in words[1:])
        if writes and "@args=" in env:                                    # xargs rm。消す物の名前は、後から渡る
            found.append(UNREADABLE + " ".join(words[:2]))
        names = [json.loads(e[len("@names="):]) for e in env if e.startswith("@names=")] + [find_names(words)] * (head == "find")
        first = len(wrote)
        for t in found:
            put(wrote, t, at)
        for t in wrote[first:] if names else []:
            if "{}" in t:
                FOUND.setdefault(t, []).append(names[-1])

    def read(text: str, at: pathlib.Path | None, depth: int = 0) -> None:
        if depth > 4:
            wrote.append(UNREADABLE + text[:40])
            return
        if (found := read_shell(text)) is None:                           # 読み切れない文。場所も決まらないと見る
            found, at = (strip_comments(text), []), None
        rows = placed(REDIRECTS.sub(lambda m: f" {TO} " if m[1] else m[0], found[0]), at)
        still = all(w == at for _, w in rows)
        for more in found[1]:                                             # $(…) の中。外が場所を移していれば、どこで走るかが決まらない
            read(more, at if still else None, depth + 1)
        for part, where in rows:
            words, rest = [], list(part)
            while rest:
                if (w := rest.pop(0)) != TO:
                    words.append(w)
                elif rest:
                    put(wrote, rest.pop(0), where if still or part[0] not in BLOCKS.values() else None)
            if part[0] == TO and words and moves_place(words):            # > a cd b
                wrote.append(UNREADABLE + " ".join(words))
            env, words = unwrap(words)
            for e, w, a in inside(env, words, 0, where, False) if words else []:
                one(e, w, a, depth)

    read(c, pathlib.Path(inp.get("cwd") or base).resolve())
    return tuple(list(dict.fromkeys(x)) for x in (wrote, took, linked))


def tool_written(c: str) -> list[str]:
    """tools/ の道具に書き先として渡した所（プロジェクトからの相対）。ディレクトリは中のファイル（d/_）として見る。"""
    base = root(inp)
    res = []
    for path, is_dir in tool_outputs(c, pathlib.Path(inp.get("cwd") or base)):
        r = None if path.startswith(UNREADABLE) else rel(path, base)
        r = path if r is None else r
        if r != ".claude/state/visual" and not r.startswith(".claude/state/visual/"):     # 撮った画像の置き場
            res.append(f"{r}/_" if is_dir else r)
    return res


def shown(paths: list[str]) -> str:
    out = ", ".join(f"書き先が変数で読めない: {t[len(UNREADABLE):]}" if t.startswith(UNREADABLE) else t for t in paths)
    if any("{}" in t for t in paths):
        out += "。{} は find -exec・xargs の対象で、場所が読めない。find は探す場所を自分の書いてよい所にする（担当なら src/ など）。xargs はパスを書いて 1 件ずつ打つ"
    return out


TMP = [".claude/state/tmp", ".claude/state/tmp/*"]   # 一時のファイルの置き場所（行き先にフォルダだけを書く形も）


if lead_session(inp):   # 人がいない間の案件リード（担当にも当てる）
    try:
        LA, cfg = lead_config(inp)
    except Exception as e:
        deny(f"{LEAD_MARK} 権限の表が読めないので、人がいない間はコマンドを打たない（{type(e).__name__}）")
    plain = re.sub(r"\bgit\s+(?:-[Cc]\s+\S+\s+)+", "git ", cmd)   # git -C x push も同じに見る
    for op, what, pattern, tool in LA.bash_guards(cfg):
        if re.search(pattern, drop_read_tags(plain)):
            deny(f"{LEAD_MARK} {op} {what}: " + (f"{tool} を通す（uv run python {tool}）" if tool else
                 "人がいない間は止める。受け箱の「聞きたいこと」にして、ほかの作業を進める"))
    # 行き先が main になる push・merge は、書き方に関わらず今の枝まで解いて止める（案件の値で W12 を下げても同じ）
    if reason := main_git(cmd, pathlib.Path(inp.get("cwd") or root(inp))):
        deny(f"{LEAD_MARK} W12 main へのマージ: {reason}。作業の枝に push して PR を出し、マージは tools/lead_merge.py を通す")
    if reason := unread_reason(cmd):
        deny(f"{LEAD_MARK} W11 {reason}")
    if reason := run_targets(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 走らせるものは tests/ と tools/ の中だけ: {reason}")
    if reason := unknown_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 知らない実行は止める: {reason}")
    if reason := signal_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 {reason}のは人だけ。人に `! rm .claude/state/lead/active` のように打ってもらう")
    if reason := gh_reason(cmd):
        deny(f"{LEAD_MARK} gh の使い方: {reason}。受け箱の「聞きたいこと」にする")
    if reason := root_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 {reason}")
    if reason := plan_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp), LA.write_guards(cfg)):
        deny(f"{LEAD_MARK} W11 {reason}")
    mine = written_paths(plain, branch_ok=True) + tool_written(plain)
    for op, what, g in LA.write_guards(cfg):
        if any(match(t, [g]) for t in mine):
            deny(f"{LEAD_MARK} {op} {what}: Bash でも書かない（{g}）")
    if agent == "lead" or (agent and agent not in pol["agents"]):
        outside = [t for t in mine if not match(t, pol["lead"] + TMP)]
        if outside:
            deny(f"{LEAD_MARK} 案件リードは Bash でも書いてよい場所の外（{shown(outside)}）に書かない")

elif os.environ.get("GROWTHNOW_LOOP") == "1":   # Actions の実装のループも、人がいない間として見る
    here = pathlib.Path(inp.get("cwd") or root(inp))
    if reason := unread_reason(cmd) or run_targets(cmd, here, root(inp)) or unknown_reason(cmd, here, root(inp)):
        deny(f"人がいない間（実装のループ）は、知らない実行を止める: {reason}")

if agent in pol["agents"] and (reason := root_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp), PLAN_TOOLS)):
    deny(f"{agent} は {reason}")

if reason := discards_changes(cmd, pathlib.Path(inp.get("cwd") or root(inp))):     # 案件リードかどうかに関わらず
    deny(f"{LEAD_MARK} {reason}" if lead_session(inp) else reason)

def covers(target: str, path: str) -> bool:
    """target を書く・消すと path が変わるか（target が path か、その上のディレクトリ）。"""
    return path == target or path.startswith(target.rstrip("/") + "/")


def literals(name: str) -> list[str] | None:
    """シェルの変数が取る値（for の並びと代入）。決まらなければ None。"""
    found = [w for m in re.finditer(rf"\bfor\s+{name}\s+in\s+([^;\n]*)", cmd) for w in m[1].split()] \
        + re.findall(rf"(?:^|[\s;&|(]){name}=(\"[^\"]*\"|'[^']*'|[^\s;&|]*)", cmd)
    return None if not found or any(re.search(r"[$`*?\[{(]", w) for w in found) else [w.strip("'\"") for w in found]


SPREAD = re.compile(r"(\{\}|\*+|\?|\[[^\]/]+\]|\$\{[^}]*\}|\$\w+)")


def spreads(target: str, path: str) -> bool:
    """* や {}・$名前 の入る書き先が、path（か、それを含むフォルダ）に当たるか。find は、選ぶ名前の条件も見る。"""
    if target.startswith(UNREADABLE) or not SPREAD.search(target):
        return False

    def piece(x: str) -> str:
        if x.startswith("$"):
            values = literals(re.sub(r"\W", "", x)) if re.fullmatch(r"\$\w+|\$\{\w+\}", x) else None
            return ".*" if values is None else "(?:" + "|".join(map(re.escape, values)) + ")"
        return {"{}": ".*", "?": "[^/]", "*": "[^/]*"}.get(x[:2] if x == "{}" else x[:1]) or x.replace("[!", "[^")

    form = re.compile("".join(piece(x) if i % 2 else re.escape(x) for i, x in enumerate(SPREAD.split(target))).rstrip("/"))

    def chosen(names: dict, x: str) -> bool:
        def fits(row: list[str]) -> bool:
            seen = [x.rpartition("/")[2]] if row[0].endswith("name") and "whole" not in row[0] else [x, "./" + x]
            return any(fnmatch.fnmatchcase(*((s.lower(), row[1].lower()) if row[0].startswith("-i") else (s, row[1]))) for s in seen)
        return not any(map(fits, names["drop"])) and (not names["take"] or (any if names["any"] else all)(map(fits, names["take"])))

    rules = FOUND.get(target, []) if "{}" in target else []
    above = [p.as_posix() for p in pathlib.PurePosixPath(path).parents][:-1]
    # フォルダごと消す形（* と、名前で選ぶ find）。名前で選ばない find は、ファイルそのものだけを見る（! -name で試験を除いた形を止めない）
    return any(form.fullmatch(x) and (not rules or any(chosen(r, x) and (x == path or r["take"]) for r in rules))
               for x in [path] + above * ("{}" not in target or bool(rules)))


def reaches(target: str, path: str) -> bool:
    return covers(target, path) or spreads(target, path)


def move_sources(c: str, links: bool = True) -> list[str]:
    """mv は動かす元も変わる（ln は同じ中身に 2 つ目の名前が付く）。"""
    out = []
    for _, words in expand(c):
        words = git_plain(words)
        head = words[0].rpartition("/")[2]
        if head == "mv" or (links and head == "ln") or (head == "git" and words[1:2] == ["mv"]):
            out += [rel(w, root(inp)) for w in copy_args(words[2 if head == "git" else 1:])[1]]
    return [r for r in out if r]


# 守りの設定と試験。ここから動かすのは、消すのと同じ
GUARDED = ("tests/", ".claude/", ".github/", "tools/", "CODEOWNERS", "docs/00-project/test-locks/")


def taken(c: str, allowed: list[str]) -> list[str]:
    """試験と守りの設定のうち、書いてよい場所でない所から動かす物。作り方の定義のある案件では、定義（動かすと、無い案件に見える）と入口も。"""
    own = [d for d in NAMES if os.path.lexists(rules(root(inp)) / d)]
    guarded = (*GUARDED, *own, *["script/gn/"] * bool(own))
    return [s for s in dict.fromkeys([*move_sources(c, links=False), *at_place[1]]) if not match(s, allowed) and not s.startswith(".claude/state/")
            and any((s + "/").startswith(g) or s == g or g.startswith(s + "/") for g in guarded)]


def web_tests_hit(paths: list[str]) -> str | None:
    """paths のどれかが画面の単体の試験か、それを含むフォルダ・* や {} で当たる形なら、その試験。"""
    return next((p for p in paths if is_web_test(p)), None) or next(
        (f for f in web_tests(root(inp)) if any(reaches(p, f) for p in paths)), None)


targets, sources = written_paths(cmd) + tool_written(cmd), move_sources(cmd)
g, moving = None, []                       # 作り方の定義の読み手と、動かす元。定義の無い案件は None のまま、下の表で見る
at_place = located_writes(cmd) if defined(root(inp)) else ([], [], [])
if agent in DEFINED and (targets or sources or any(at_place)):
    if g := definition(root(inp)):         # 定義は根を自由に決められるので、直下からの相対と決めて読まず、走る場所からのパスで見る
        targets, sources = at_place[0] + tool_written(cmd), at_place[1] + at_place[2]      # ln は、同じ中身に書ける名前を足す
        moving = sources
elif lead_session(inp) and agent not in pol["agents"] and (sources or at_place[1]):
    g, moving = definition(root(inp)), move_sources(cmd, links=False) + at_place[1]
# 反映の守りが読む値（project.yaml の run.deploy と origin/main の記録）は、守られる側が緩められないようにする
changed = mode_file_write(cmd, root(inp)) or ("project.yaml への書き込み" if "project.yaml" in targets else None)
if changed and (source := local_source(root(inp))):
    deny(f"デプロイのモードが local の間は、コマンドで project.yaml を書き換えない（{changed}。{source}）。"
         f"直すときは Edit・Write を使う（run.deploy を緩めるのは人。{SWITCH}）")
if any(moves_remote_record(sub, args) for sub, args, _ in git_calls(cmd, pathlib.Path(inp.get("cwd") or root(inp)))) \
        or any(re.match(r"\.git/(refs/|logs/|packed-refs$|config(\.worktree)?$)", t) for t in targets):
    deny("origin/main の記録（remote の設定と refs/remotes）は手で動かさない（反映の守りが読む）。更新は git fetch origin で行う")
if (name := user_config_write(cmd, targets, root(inp))) and (source := local_source(root(inp))):
    deny(f"デプロイのモードが local の間は、利用者の git の設定を書き換えない: {name}（origin の行き先を変えられる。{source}）")
if any(re.match(r"db/(schema\.sql|migrations/)", t) for t in targets):
    deny("db/schema.sql・db/migrations/ は生成物。tools/gen_ddl.py で作る")
guarded = agent in pol["protected"]["agents"] or agent == "loop-main"
if guarded and any(re.match(r"(specs|tests/golden)/", t) for t in targets):
    deny(f"{agent} は仕様書・golden master を Bash でも書き換えられない")
if agent == "implementer" and any(re.match(r"tests/(steps|unit)/", t) and not t.startswith("tests/unit/internal/") and not (g and g.may(agent, t, table))
                                  for t in targets):
    deny("implementer はテストを書き換えられない")
if agent == "implementer" and targets and (hit := web_tests_hit(targets + sources)):
    deny(f"{agent} は画面の単体の試験（{hit}）を Bash でも書き換えられない。書くのは test-writer。"
         "まとめて書き換えるときは試験を除く（find なら ! -name '*.test.*' ! -name '*.snap' を足す。* と変数は、ファイルの名前を書く）")
# 依存の定義と lock は env-engineer が書く（Edit・Write の側は guard_write.py）
deps = pol["dependencies"]
if agent in deps["agents"]:
    changed = dependency_reason(cmd) or next((t for t in targets if match(t, deps["paths"])), None)
    if changed:
        deny(f"{agent} は依存の定義と lock を変えない（{changed}）。{deps['hint']}")
if agent in deps["agents"] and agent in DEFINED and (own := g or definition(
        root(inp), lambda: unknown_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)))) and (hit := own.dependency(commands(cmd))):
    deny(f"{agent} は依存を変える命令（{hit}。作り方の定義の dependency_commands）を打たない。{deps['hint']}")
if agent in pol["test_config"] and (bad := [t for t in targets + sources
                                             if match(pathlib.PurePosixPath(t).name, pol["test_config"][agent])]):
    deny(f"{agent} は試験の集め方・飛ばし方を変えるファイル（{', '.join(bad)}）を Bash でも書けない")


# 実装の範囲に答えるラベル loop:ok は、人だけが付ける（付けた人の確かめは workflow build-loop がする。ここは、うっかり打つのを止める層）
placed_answer = ANSWER if any(match(t, [PLACE]) for t in targets + sources) else None
if (reason := answer_reason(cmd) or record_reason(cmd) or placed_answer) and (agent in pol["agents"] or nobody(inp)):
    deny(reason)


# 確定した試験を外す承認の記録は、人だけが書く（guard_write.py と同じ決まり）
import _unlock_record  # noqa: E402 この守りに要る行を、この 1 か所にまとめる
if (any(covers(t, _unlock_record.PATH) or (root(inp) / _unlock_record.PATH).is_file() and ("{}" not in t or t in FOUND) and spreads(t, _unlock_record.PATH) for t in targets + sources)
        or _unlock_record.record_written(cmd)) and (agent in pol["agents"] or nobody(inp)):
    deny(_unlock_record.TOLD)


# テストの確定の一覧は tools/test_lock.py だけが書く
if agent in pol["agents"] or agent in ("loop-main", "lead"):
    locks = test_locks().LOCKS
    touched = targets + sources
    held = [p.relative_to(rules(root(inp))).as_posix() for p in (rules(root(inp)) / locks).glob("*.json")]
    if any(t == locks or t.startswith(locks + "/") or any(spreads(t, f) for f in held) for t in touched) or (
            re.search(r"(^|[\s;&|])(rm|mv)\s", cmd) and any(covers(t, locks) for t in touched)):
        deny(f"{locks}/（テストの確定の一覧）は tools/test_lock.py だけが書く")
if agent in pol["agents"] and re.search(r"\btest_lock\b[^;&|\n]*\s(lock|unlock)(\s|$)", cmd):
    deny(f"{agent} はテストの確定・解除をしない（統括が行う）")
if agent in pol["agents"] and (bad := [t for t in targets if t in test_locks().OUTER]):
    deny(f"{agent} は契約のテスト全部に効くファイル（{', '.join(bad)}）を Bash でも書けない")
if agent == "test-writer" and any(t.startswith(test_locks().HARNESS_TESTS) for t in targets):
    deny(f"{agent} は汎用版の道具のテスト（{test_locks().HARNESS_TESTS}）を Bash でも書けない")
if (agent == "test-writer" or g and agent in DEFINED) and targets:
    try:
        held = test_locks().locked(rules(root(inp)))
    except ValueError as e:
        deny(f"テストの確定の一覧が読めないので、{agent} は書かない（{e}）")
    if hit := sorted(f for f in held if any(reaches(t, f) for t in targets + sources)):
        deny(f"テストの期待値は確定している。{', '.join(hit[:3])} を Bash でも変えられない（loop:blocked）")
    if hit := [t for t in targets + (at_place[1] if g else []) if any(test_locks().affects(t, f) or g and g.affects(t, f) for f in held)]:
        deny(f"{', '.join(hit)} は確定したテストに効く。下の階層の新しいディレクトリに置く")
if agent in pol["agents"] and (bad := taken(cmd, list(pol["agents"][agent]) + TMP)):
    deny(f"{agent} は試験と守りの設定（{', '.join(bad)}）をほかへ動かせない（元の場所から消える）。写すときは cp を使う")
if lead_session(inp) and agent not in pol["agents"] and (bad := taken(cmd, pol["lead"] + TMP)):
    deny(f"{LEAD_MARK} 試験と守りの設定（{', '.join(bad)}）をほかへ動かさない（元の場所から消える）")
if g:                                      # 定義のある案件。書き先と動かす元の、今あるファイルの全部を分類で見る
    if agent not in DEFINED and (bad := [f for f in g.files() if g.held(f) and any(reaches(s, f) for s in moving)]):
        deny(f"{LEAD_MARK} 契約の試験と走り方のファイル（{', '.join(bad[:3])}）をほかへ動かさない（元の場所から消える）")
    for t in [x for x in targets + moving if not match(x, TMP)] if agent in DEFINED else []:
        if t.startswith(UNREADABLE):
            deny(f"{agent} は、場所か名前が決まらない書き先（{t[len(UNREADABLE):]}）に書けない。cd・変数・xargs を使わず、案件の直下からのパスをそのまま書く")
        if not g.may_all(agent, t, table, reaches):
            bad = next((f for f in g.files() if reaches(t, f) and not g.may(agent, f, table)), t)
            deny(place_reason(g, agent, bad, shown([t]) + (f"（{bad} に当たる）" if bad != t else "")))
    raise SystemExit(0)
# 担当は Bash でも、書いてよい場所（policy.json）と一時のファイルの置き場所（.claude/state/tmp/）にしか書かない
if agent in pol["agents"] and targets:
    allowed = list(pol["agents"][agent]) + TMP
    outside = [t for t in targets if not match(t, allowed)]
    if outside:
        deny(f"{agent} は Bash でも書いてよい場所の外（{shown(outside)}）に書けない。一時のファイルは .claude/state/tmp/ に置く")
