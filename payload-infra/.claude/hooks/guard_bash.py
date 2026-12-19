#!/usr/bin/env python3
"""H4（PreToolUse: Bash）— 手元での反映・削除・state の書き換え・秘密情報の読み出し・force push・main への push を止める。
手元で許すのは fmt・validate・plan まで。反映は Actions（infra-apply）だけ。"""
import re

from _common import deny, read_input

inp = read_input()
cmd = (inp.get("tool_input") or {}).get("command", "")

if re.search(r"git\s+push\b.*(--force\b|--force-with-lease|\s-f\b|\s\+\S)", cmd):
    deny("force push は止めている")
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
