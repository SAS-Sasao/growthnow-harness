#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— force push・main への push・フェーズゲートのタグ・秘密情報の読み出し・クラウドへの反映と削除・守るパスへの Bash での書き込みを止める。
コマンドの文字列で見分けるため漏れは残る。最後は CODEOWNERS と spec-check がマージの段で止める。"""
import re
import shlex

from _common import deny, match, policy, read_input, rel, root, who

inp = read_input()
cmd = (inp.get("tool_input") or {}).get("command", "")
agent = who(inp)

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


if injects_command(cmd):
    deny("任意のコマンドが走るため、この形は使えない（git fetch・git pull の --upload-pack・-u・--receive-pack・-c・--config）")

if re.search(r"git\s+tag\b.*\b(req|spec)/v", cmd) or re.search(r"git\s+push\b.*\b(req|spec)/v", cmd):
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


def written_paths(c: str) -> list[str]:
    """コマンドが書き込む先（らしきもの）。読むだけのコマンド（pytest の 2>&1 など）は拾わない。"""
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
            out += [t for t in toks[2:] if "/" in t]
    base = root(inp)
    res = []
    for o in out:
        r = rel(o.strip("'\""), base)
        res.append(r if r is not None else o)
    return res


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
