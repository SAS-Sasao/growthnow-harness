#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— force push・main への push・フェーズゲートのタグ・秘密情報の読み出し・クラウドへの反映と削除・守るパスへの Bash での書き込みを止める。
コマンドの文字列で見分けるため漏れは残る。最後は CODEOWNERS と spec-check がマージの段で止める。"""
import pathlib
import re
import shlex

from _common import LEAD_MARK, deny, lead_config, lead_session, match, policy, read_input, rel, root, who
from _lead_bash import gh_reason, main_git, run_targets, signal_reason

inp = read_input()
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


if injects_command(cmd):
    deny("任意のコマンドが走るため、この形は使えない（git fetch・git pull の --upload-pack・-u・--receive-pack・-c・--config）")

if (re.search(r"git\s+tag\b.*\b(req|spec)/v", cmd) and re.search(r"git\s+tag(?![\w-])", drop_read_tags(cmd))) or re.search(r"git\s+push\b.*\b(req|spec)/v", cmd):
    deny("フェーズゲートのタグ（req/vN・spec/vN）は workflow（req-release・spec-release）だけが打つ")
if re.search(r"(^|[\s;|&])(cat|less|head|tail|source|\.)\s+[^\s]*\.env\b", cmd):
    deny(".env などの秘密情報は読まない")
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


def written_paths(c: str, branch_ok: bool = False) -> list[str]:
    """コマンドが書き込む先（らしきもの）。読むだけのコマンド（pytest の 2>&1 など）は拾わない。
    branch_ok: git checkout のブランチ名（feat/x）を書き込み先に数えない（案件リードは枝を切る）。"""
    out = []
    for part in re.split(r"[;&|]+", c):
        out += [m for m in re.findall(r"(?<![0-9&])>{1,2}\s*['\"]?([^\s'\";&|]+)", part) if not m.startswith("&") and m != "/dev/null"]
        if m := re.search(r"\btee\s+(?:-a\s+)?(\S+)", part):
            out.append(m.group(1))
        toks = part.split()
        if not toks:
            continue
        head = toks[0]
        if head in ("mv", "cp") and len(toks) >= 3:
            out.append(toks[-1])
        if head in ("rm", "truncate") or (head == "sed" and any(t.startswith("-i") for t in toks[1:])):
            out += [t for t in toks[1:] if not t.startswith("-")]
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
    base = root(inp)
    res = []
    for o in out:
        r = rel(o.strip("'\""), base)
        res.append(r if r is not None else o)
    return res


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
    if reason := run_targets(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 走らせるものは tests/ と tools/ の中だけ: {reason}")
    if reason := signal_reason(cmd, pathlib.Path(inp.get("cwd") or root(inp)), root(inp)):
        deny(f"{LEAD_MARK} W11 {reason}のは人だけ。人に `! rm .claude/state/lead/active` のように打ってもらう")
    if reason := gh_reason(cmd):
        deny(f"{LEAD_MARK} gh の使い方: {reason}。受け箱の「聞きたいこと」にする")
    mine = written_paths(plain, branch_ok=True)
    for op, what, g in LA.write_guards(cfg):
        if any(match(t, [g]) for t in mine):
            deny(f"{LEAD_MARK} {op} {what}: Bash でも書かない（{g}）")
    if agent == "lead" or (agent and agent not in pol["agents"]):
        outside = [t for t in mine if not match(t, pol["lead"] + [".claude/state/tmp/*"])]
        if outside:
            deny(f"{LEAD_MARK} 案件リードは Bash でも書いてよい場所の外（{', '.join(outside)}）に書かない")

if discards_changes(cmd):     # 案件リードかどうかに関わらず
    deny(f"{LEAD_MARK} {DISCARDS}" if lead_session(inp) else DISCARDS)

targets = written_paths(cmd)
if any(re.match(r"db/(schema\.sql|migrations/)", t) for t in targets):
    deny("db/schema.sql・db/migrations/ は生成物。tools/gen_ddl.py で作る")
guarded = agent in pol["protected"]["agents"] or agent == "loop-main"
if guarded and any(re.match(r"(specs|tests/golden)/", t) for t in targets):
    deny(f"{agent} は仕様書・golden master を Bash でも書き換えられない")
if agent == "implementer" and any(re.match(r"tests/(steps|unit)/", t) and not t.startswith("tests/unit/internal/") for t in targets):
    deny("implementer はテストを書き換えられない")
# 担当は Bash でも、書いてよい場所（policy.json）と一時のファイルの置き場所（.claude/state/tmp/）にしか書かない
if agent in pol["agents"] and targets:
    allowed = list(pol["agents"][agent]) + [".claude/state/tmp/*"]
    outside = [t for t in targets if not match(t, allowed)]
    if outside:
        deny(f"{agent} は Bash でも書いてよい場所の外（{', '.join(outside)}）に書けない。一時のファイルは .claude/state/tmp/ に置く")
