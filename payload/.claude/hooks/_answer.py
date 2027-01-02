"""人の代わりに「この範囲で始めてよい」と答える命令を見つける（guard_bash が使う。標準ライブラリだけで動く）。

見るのは 2 つ: ラベル loop:ok を**付ける**命令の、付ける値。tools/build_scope.py record に、答えた人（--by）か答えの置き場所を渡す形。
読むだけ（issue list --label）・外すだけ（--remove-label）・文の中の字は止めない。付ける値が変数や $( ) で読めなければ止める。
限り: 文字の照合なので、うっかりを止める層である。全部の書き方は追わない。付けたのが人かは、workflow の build-loop が GitHub の記録で確かめる。"""
import re

from _lead_bash import SHELLS, segments, shell_args, unwrap
from _shell_text import read_shell

LABEL = "loop:ok"
PLACE = ".claude/state/build-scope.json"           # 人が答えた包みの置き場所。workflow だけが書く
TOLD = f"ラベル {LABEL} は、作る機能の一覧を読んだ人が付ける。一覧を Issue か受け箱に出して、答えを待つ"
VAGUE = "付けるラベルの値が読めない。変数・$( )・ファイルを使わず、名前をそのまま書く"
ANSWER = "人がいない間は、答え（--by・build-scope.json）を自分で書かない。一覧を Issue か受け箱に出して、答えを待つ"
CODE = re.compile(r"(add-label|--add\b|--label\b|\blabels\b).*loop(:|%3A)ok", re.I | re.S)
ISSUE_PATH = re.compile(r"/issues(/\d+|/[^/?]*\$[^/?]*)?(/labels)?/?$")


def values(args: list[str], names: tuple[str, ...], short: str = "", abbrev: bool = False) -> list[str | None]:
    """指定 names（--label など）に渡した値。値が後から足される形（xargs）は None。"""
    out, i = [], 0
    while i < len(args):
        key, eq, value = args[i].partition("=")
        i += 1
        if key in names or abbrev and len(key) > 3 and any(n.startswith(key) for n in names):
            if not eq:
                value, i = (args[i] if i < len(args) else None), i + 1
            out.append(value)
        elif short and re.match(rf"-{short}", args[i - 1]) and not args[i - 1].startswith("--"):
            value = args[i - 1][2:].removeprefix("=")
            if not value:
                value, i = (args[i] if i < len(args) else None), i + 1
            out.append(value)
    return out


def judge(found: list[str | None]) -> str | None:
    for v in found:
        if v is None or "$" in v or "`" in v:
            return VAGUE
        if any(x.strip(" \t\n\"'[]").casefold() == LABEL for x in re.split(r"[,\n]", v)):
            return TOLD
    return None


def api(args: list[str], text: str) -> str | None:
    """gh api で、Issue かそのラベルへ書く形。"""
    method = next(iter(values(args, ("--method",), "X")), None)
    fields = [*values(args, ("--field",), "F"), *values(args, ("--raw-field",), "f")]
    body = values(args, ("--input",))
    path = next((a.split("?")[0] for a in args if re.search(r"(^|/)repos/", a)), "")
    if not ISSUE_PATH.search(path) or (method or ("POST" if fields or body else "GET")).upper() == "GET":
        return None
    if reason := judge([f if f is None else f.partition("=")[2] for f in fields if f is None or f.startswith("labels")]):
        return reason
    if not body:
        return None
    return TOLD if re.search(r"loop:ok", text, re.I) else VAGUE if path.rstrip("/").endswith("/labels") and "<<" not in text else None


def one(env: list[str], words: list[str], text: str) -> str | None:
    """1 つの命令。"""
    name, args = words[0].rpartition("/")[2], words[1:]
    if name == "gh" and args[:1] in (["issue"], ["pr"]):
        sub = next(iter(args[1:2]), "")
        if sub == "edit":
            return judge(values(args, ("--add-label",)))
        return judge(values(args, ("--label",), "l")) if sub in ("create", "new") else None
    if name == "gh" and args[:1] == ["api"]:
        return api(args[1:], text)
    tool = next((i for i, w in enumerate(words) if w.endswith("gh_rest.py")), None)
    if tool is not None and words[tool + 1:tool + 2] and not words[tool + 1].endswith("-list"):
        return judge(values(words[tool + 2:], ("--add", "--label"), abbrev=True))
    if name == "curl" and re.search(r"-X|--request|-d|--data|--json", " ".join(args)) or re.match(r"(python|node|perl|ruby)", name) and {"-c", "-e"} & set(args):
        return TOLD if CODE.search(" ".join(args)) else None
    return None


def answer_reason(cmd: str, depth: int = 0) -> str | None:
    """人の代わりに loop:ok を付ける命令なら、止める理由。"""
    if depth > 4 or not re.search(r"label|--add|--ad\b|\s-l|gh_rest", cmd, re.I):
        return None
    found = read_shell(cmd)
    if found is None:                                                      # 引用符や括弧が読み切れない文は、字の並びだけで見る
        return TOLD if CODE.search(cmd) else None
    plain, inner = found
    for part in segments(plain):
        env, words = unwrap(part)
        if not words:
            continue
        if reason := one(env, words, cmd):
            return reason
        if words[0].rpartition("/")[2] in SHELLS and (code := shell_args(words)[0]) and (reason := answer_reason(code, depth + 1)):
            return reason
    return next((reason for x in inner if (reason := answer_reason(x, depth + 1))), None)


def record_reason(cmd: str) -> str | None:
    """人がいない間に、build_scope.py record へ答えた人を渡す形。"""
    return ANSWER if re.search(r"build_scope\.py\b[^;&|\n]*\srecord\b[^;&|\n]*\s[\"']?--by\b", cmd.replace("\\\n", " ")) else None
