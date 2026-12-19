#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— force push・関門のタグ・秘密情報の読み出し・守るパスへの Bash での書き込みを止める。
コマンドの文字列で見分けるため漏れは残る。最後は CODEOWNERS と spec-check がマージの段で止める。"""
import re

from _common import deny, policy, read_input, rel, root, who

inp = read_input()
cmd = (inp.get("tool_input") or {}).get("command", "")
agent = who(inp)

if re.search(r"git\s+push\b.*(--force\b|--force-with-lease|\s-f\b|\s\+\S)", cmd):
    deny("force push は止めている")
if re.search(r"git\s+tag\b.*\b(req|spec)/v", cmd) or re.search(r"git\s+push\b.*\b(req|spec)/v", cmd):
    deny("関門のタグ（req/vN・spec/vN）は workflow（req-release・spec-release）だけが打つ")
if re.search(r"(^|[\s;|&])(cat|less|head|tail|source|\.)\s+[^\s]*\.env\b", cmd):
    deny(".env などの秘密情報は読まない")
if re.search(r"\baws\s+\S+\s+(create|delete|put|update|terminate|run|deploy|start|stop)", cmd):
    deny("AWS への書き込みのコマンドは止めている（反映は Actions だけ）")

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
