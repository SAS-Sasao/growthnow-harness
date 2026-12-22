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


if injects_command(cmd):
    deny("任意のコマンドが走るため、この形は使えない（git fetch・git pull の --upload-pack・-u・--receive-pack・-c・--config）")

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
