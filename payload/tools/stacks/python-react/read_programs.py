"""read_programs — 同梱の読み手。ソースの実コードの行を数え、呼ぶ相手・使うテーブル・API の宛先・試験を読む。

tools/program_scan.py が起こし、JSON のファイルの場所を 1 つ目の引数で渡し、JSON を標準出力で受ける（案件の部品が自分で持つ読み手も同じ約束。
作り方の定義の entry.programs）。拡張子で読み方を選び、読み方の無いファイルは答えに入れない（呼んだ側が「数えられない」と出す）。

  渡す物: files（読むファイル）・known（一覧の全部のファイル）・tables（テーブルの名前）・scenarios（シナリオの題）・features（ファイル → 題）
  返す物: {"files": {パス: {blank, comment, code, head, uses, unresolved, routes, requests, reads, writes, any_table, part, tests}}, "unread": {パス: 数えられない訳}}

実コード = 空行でなく、コメントと説明の文字列（docstring）のほかに字がある行。コードと同じ行のコメントは、その行を実コードに数える。
文字列の中の // や # はコメントではない。標準の部品だけで書く。パスはどれも、動かした場所からの相対。
"""
from __future__ import annotations

import ast
import collections
import functools
import io
import json
import pathlib
import posixpath
import re
import sys
import tokenize

SCRIPT = ("ts", "tsx", "js", "jsx", "mts", "cts", "mjs", "cjs")
SCANNED = {**{x: "js" for x in SCRIPT}, "css": "css", "sql": "sql", "html": "html", "sh": "sh", "bash": "sh"}
HASHED = {"yaml": "yaml", "yml": "yaml", "toml": "toml", "ini": "hash", "cfg": "hash"}      # # で始まる行がコメント
HASHED_NAMES = ("Dockerfile", ".dockerignore", ".env.example", ".gitignore")
PLAIN = ("json", "csv", "txt", "lock", "example", "svg")            # コメントの無い形。空行だけを除く
VERBS = ("get", "post", "put", "delete", "patch", "add_api_route")
WRITE_SQL = re.compile(r"\b(?:INSERT\s+INTO|UPDATE|DELETE\s+FROM|TRUNCATE(?:\s+TABLE)?)\s+(?:ONLY\s+)?([a-z_]\w*|\?)")
READ_SQL = re.compile(r"\b(?:FROM|JOIN)\s+([a-z_]\w*|\?)")
READ_MANY = re.compile(r"\bFROM\s+((?:[a-z_]+(?:\s+[a-z]\w*)?\s*,\s*)+[a-z_]+)")
URL = re.compile(r"""(["'`])(/api/[^"'`]*)\1""")
MAKER = re.compile(r"\bexport const (\w+) = ([^;]*);")


def kind_of(path: str) -> str | None:
    name = posixpath.basename(path)
    ext = name.rpartition(".")[2] if "." in name else ""
    if ext == "py":
        return "py"
    if ext in SCANNED:
        return SCANNED[ext]
    if ext in HASHED:
        return HASHED[ext]
    if name in HASHED_NAMES:
        return "hash"
    return "plain" if ext in PLAIN else None


# ---------------------------------------------------------------- 実コードの行
class Unread(Exception):
    """このファイルは数えられない。訳を持つ。"""


def normal(raw: bytes) -> str:
    """改行を LF に揃え、頭の BOM を外した文。"""
    if b"\0" in raw:
        raise Unread("文字のファイルでない")
    try:
        text = raw.decode("utf-8-sig")
    except UnicodeDecodeError:
        raise Unread("UTF-8 でない") from None
    return text.replace("\r\n", "\n").replace("\r", "\n")


def lines_of(text: str) -> list[str]:
    """改行だけで切る（splitlines は改頁の字でも切れ、ほかの道具の行番号とずれる）。"""
    lines = text.split("\n")
    return lines[:-1] if lines[-1] == "" else lines


def _python_lines(text: str) -> set[int]:
    lines, notes = text.split("\n"), []

    def at(line: int, byte: int) -> tuple[int, int]:
        return line, len(lines[line - 1].encode()[:byte].decode())
    for n in ast.walk(ast.parse(text)):                                # 文字列だけの文（先頭と途中の説明）。囲む括弧も文の中
        if isinstance(n, ast.Expr) and isinstance(n.value, ast.Constant) and isinstance(n.value.value, str):
            notes.append((at(n.lineno, n.col_offset), at(n.end_lineno, n.end_col_offset)))
    notes.sort()
    skip = (tokenize.COMMENT, tokenize.NL, tokenize.NEWLINE, tokenize.INDENT, tokenize.DEDENT, tokenize.ENDMARKER)
    out, i = set(), 0
    for t in tokenize.generate_tokens(io.StringIO(text).readline):
        while i < len(notes) and notes[i][1] <= t.start:
            i += 1
        if t.type not in skip and not (i < len(notes) and notes[i][0] <= t.start):
            out |= set(range(t.start[0], t.end[0] + 1))
    return out


HEREDOC = re.compile(r"""<<(-?)\s*(?:"([^"\n]+)"|'([^'\n]+)'|\\?([A-Za-z_][\w.-]*))""")


MATH = re.compile(r"\$?\(\(.*?\)\)")                                # 計算の中の << は、読み込みの文でない
BLOCK = re.compile(r"(?:^|[:\-?]\s+|[:\-?]\s+[!&]\S+\s+)[|>][-+\d]*\s*(?:#.*)?$")      # YAML の、次の行から文字が始まる印


def _hash_lines(text: str, yaml: bool = False) -> set[int]:
    """# で始まる行だけがコメントの形。中に埋め込んだ手順（run: | など）の # の行も、コメントとみなす。

    手順の中の読み込みの文（<<EOF）が始まったら、終わりの行までは # も字。YAML では、埋め込んだ手順の中だけで読み込みの文を見る。
    """
    out, ends, block = set(), [], None                                 # block: 埋め込みを始めた行の字下げ
    for i, line in enumerate(lines_of(text), 1):
        said, deep = line.strip(), len(line) - len(line.lstrip())
        if block is not None and said and deep <= block and not said.startswith("#"):
            if ends:
                break
            block = None
        if ends:                                                       # 読み込みの文の中の # は文字
            out.add(i)
            if said == ends[0]:
                ends.pop(0)
        elif not said.startswith("#"):
            out.add(i)
            if not yaml or block is not None:
                line = MATH.sub("", line)
                ends = [m[2] or m[3] or m[4] for m in HEREDOC.finditer(line) if line[max(0, m.start() - 1):m.start()] != "<"]
            if yaml and block is None and BLOCK.search(line):
                block = deep
    if ends:
        raise Unread(f"<<{ends[0]} の終わりの行が無い")
    return out


TOML = re.compile(r'''("""(?:\\.|[^\\])*?"""|\'{3}.*?\'{3})|("""|\'{3})|("(?:\\.|[^"\\\n])*"|'[^'\n]*')|#[^\n]*''', re.S)


def _toml_lines(text: str) -> set[int]:
    """# から行の終わりまでがコメント。引用符 3 つの文字の中の # は字。"""
    if any(m[2] for m in TOML.finditer(text)):
        raise Unread("引用符 3 つの文字が閉じていない")
    left = TOML.sub(lambda m: m[1] or m[3] or "", text)
    return {i for i, line in enumerate(lines_of(left), 1) if line.strip()}


class Scanner:
    """コメントを読み飛ばし、コメントの外に字がある行（lines）と、コメントを空白にした文（clean）を作る。

    言語ごとの読み手（js・css・sql・html・sh）が self.i を進める。閉じない文字列やコメントは、数え違えるより Unread にする。
    """

    def __init__(self, text: str, kind: str, jsx: bool = False):
        self.s, self.i, self.line, self.jsx = text, 0, 1, jsx
        self.lines: set[int] = set()
        self.clean: list[str] = []
        getattr(self, kind)(len(text))

    def take(self, end: int, code: bool = True) -> None:
        for c in self.s[self.i:end]:
            if c == "\n":
                self.line += 1
            elif code and not c.isspace():
                self.lines.add(self.line)
            self.clean.append(c if code or c == "\n" else " ")
        self.i = end

    def past(self, mark: str, at: int, end: int, what: str) -> int:
        x = self.s.find(mark, at, end)
        if x < 0:
            raise Unread(f"{self.line} 行目の{what}が閉じていない")
        return x + len(mark)

    def line_end(self, end: int) -> int:
        x = self.s.find("\n", self.i, end)
        return end if x < 0 else x

    def string(self, end: int) -> int:
        """引用符から、閉じる引用符か行の終わりまで。"""
        j, mark = self.i + 1, self.s[self.i]
        while j < end and self.s[j] != "\n":
            if self.s[j] == mark:
                return j + 1
            j += 2 if self.s[j] == "\\" else 1
        return min(j, end)

    # ------------------------------------------------ CSS・HTML
    PATH = re.compile(r"""url\(\s*(?![\s'"])[^)\n]*\)""", re.I)

    def css(self, end: int) -> None:
        s = self.s
        while self.i < end:
            if s.startswith("/*", self.i):
                self.take(self.past("*/", self.i + 2, end, "コメント"), False)
            elif m := self.PATH.match(s, self.i, end):                 # 引用符の無い url(…) の中の /* は字
                self.take(m.end())
            else:
                self.take(self.string(end) if s[self.i] in "'\"" else self.i + 1)

    def html(self, end: int) -> None:
        """script と style の中は、それぞれの言語で数える。"""
        s = self.s
        while self.i < end:
            if s.startswith("<!--", self.i):
                self.take(self.past("-->", self.i + 4, end, "コメント"), False)
            elif m := re.compile(r"<(script|style)\b[^>]*>", re.I).match(s, self.i, end):
                close = re.compile(rf"</{m[1]}\s*>", re.I).search(s, m.end(), end)
                if not close:
                    raise Unread(f"{self.line} 行目の {m[1]} が閉じていない")
                other = re.search(r"""\btype\s*=\s*["']?(?!module\b|text/javascript\b|application/javascript\b)\w""", m[0], re.I)
                self.take(m.end())
                if m[1].lower() == "style":
                    self.css(close.start())
                elif not other:
                    self.js(close.start())
                self.take(close.end())
            else:
                self.take(self.i + 1)

    # ------------------------------------------------ SQL
    DOLLAR = re.compile(r"(?<![\w$])\$(?:[A-Za-z_]\w*)?\$")

    def sql(self, end: int, body: bool = False) -> None:
        """body は $$ で囲んだ手続きの中。手続きの中の閉じない引用符は、その行だけで終わるとみなす。"""
        s = self.s
        while self.i < end:
            i, c = self.i, s[self.i]
            if s.startswith("--", i):
                self.take(self.line_end(end), False)
            elif s.startswith("/*", i):
                depth, j = 1, i + 2
                while depth:                                           # SQL の /* */ は入れ子にできる
                    m = re.compile(r"/\*|\*/").search(s, j, end)
                    if not m:
                        raise Unread(f"{self.line} 行目のコメントが閉じていない")
                    depth, j = depth + (1 if m[0] == "/*" else -1), m.end()
                self.take(j, False)
            elif c in "'\"":
                escape = c == "'" and re.search(r"(?<!\w)[eE]$", s[max(0, i - 2):i])
                m = re.compile(r"'(?:[^'\\]|\\.|'')*'" if escape else rf"{c}(?:[^{c}]|{c}{c})*{c}", re.S).match(s, i, end)
                if not m and not body:
                    raise Unread(f"{self.line} 行目の引用符が閉じていない")
                self.take(m.end() if m else self.line_end(end))
            elif c == "$" and (m := self.DOLLAR.match(s, i, end)):
                close = self.past(m[0], m.end(), end, f" {m[0]} ")
                before = "".join(self.clean[-200:])
                self.take(m.end())
                if re.search(r"\b(?:DO|AS)\s*$|\bDO\s+LANGUAGE\s+\w+\s*$", before, re.I):
                    self.sql(close - len(m[0]), True)
                self.take(close)
            else:
                self.take(i + 1)

    # ------------------------------------------------ シェル
    def sh(self, end: int) -> None:
        s, frames, waiting = self.s, [["code", 0]], []                 # frames: 文・"…"・$(…) の入れ子。waiting: 次の行から始まる読み込み
        while self.i < end:
            i, c, frame = self.i, s[self.i], frames[-1]
            if c == "\\":
                self.take(min(i + 2, end))
            elif c == "\n" and waiting:
                self.take(i + 1)
                for tabs, mark in waiting:
                    while True:
                        if self.i >= end:
                            raise Unread(f"<<{mark} の終わりの行が無い")
                        line = s[self.i:self.line_end(end)]
                        self.take(min(self.line_end(end) + 1, end))
                        if (line.lstrip("\t") if tabs else line) == mark:
                            break
                waiting = []
            elif s.startswith("$((", i) and (m := re.compile(r"\$\(\([^\n]*?\)\)").match(s, i, end)) or s.startswith("${", i) and (m := re.compile(r"\$\{[^{}\n\"']*\}").match(s, i, end)):
                self.take(m.end())
            elif s.startswith("$(", i):
                frames.append(["sub", 0])
                self.take(i + 2)
            elif frame[0] == "text":
                if c == '"':
                    frames.pop()
                self.take(i + 1)
            elif c == '"':
                frames.append(["text", 0])
                self.take(i + 1)
            elif s.startswith("$'", i) and (m := re.compile(r"\$'(?:\\.|[^'\\])*'", re.S).match(s, i, end)):      # $'…' の中は \\' で引用符を書ける
                self.take(m.end())
            elif c == "'":
                self.take(self.past("'", i + 1, end, "引用符"))
            elif c == "#" and (i == 0 or s[i - 1] in " \t\n;|&()"):
                self.take(self.line_end(end), False)
            elif s.startswith("((", i) and (m := re.compile(r"\(\([^\n]*?\)\)").match(s, i, end)):
                self.take(m.end())
            elif s.startswith("<<<", i):
                self.take(i + 3)
            elif m := HEREDOC.match(s, i, end):
                waiting.append((m[1], m[2] or m[3] or m[4]))
                self.take(m.end())
            else:
                if frame[0] == "sub" and c in "()":
                    frame[1] += 1 if c == "(" else -1
                    if frame[1] < 0:
                        frames.pop()
                self.take(i + 1)
        if len(frames) > 1 or waiting:
            raise Unread("引用符か $( が閉じていない")

    # ------------------------------------------------ TypeScript・JavaScript
    REGEX = re.compile(r"/(?![*/])(?:\\.|\[(?:\\.|[^\]\\\n])*\]|[^/\\\n\[])+/[a-z]*")
    WORD = re.compile(r"[\w$]+")
    BEFORE_VALUE = frozenset("return typeof case in of do else void delete instanceof new throw yield await default extends".split())
    AFTER_BLOCK = re.compile(r"\}[^\S\n]*\n\s*$")                       # 閉じ括弧の次の行の頭の / は、割り算でなく正規表現の始まり
    JSX_NOTE = re.compile(r"\{\s*(?:(?:/\*(?:(?!\*/).)*\*/|//[^\n]*\n)\s*)+\}", re.S)
    JSX_OPEN = re.compile(r"<(?:([A-Za-z_$][\w$.:-]*)|(?=\s*>))")

    def js(self, end: int) -> None:
        """frames は今いる所の入れ子: code（{ } の中）・template（` `）・tag（<a …>）・text（要素の中の地の文）。

        value は、次に値が来る所か。/ が正規表現か割り算か、< が要素の始まりか比べる印かを、これで決める。
        """
        s, frames, value, parens, last = self.s, ["code"], True, [], ""
        if self.i == 0 and s.startswith("#!"):                         # 起動のしかたの行（py・sh と同じく、実コードに数えない）
            self.take(self.line_end(end), False)
        while self.i < end:
            i, c, frame = self.i, s[self.i], frames[-1]
            if frame == "template":
                if c == "`":
                    frames.pop()
                    value = False
                elif s.startswith("${", i):
                    frames.append("code")
                    value = True
                    self.take(i + 2)
                    continue
                self.take(min(i + 2, end) if c == "\\" else i + 1)
                continue
            if frame == "text":
                if m := self.JSX_NOTE.match(s, i, end) if c == "{" else None:
                    self.take(m.end(), False)                          # {/* … */} は、注を書くための括弧
                elif c == "{":
                    frames.append("code")
                    value = True
                    self.take(i + 1)
                elif s.startswith("</", i):
                    self.take(self.past(">", i, end, "閉じる印"))
                    frames.pop()
                    value = False
                elif c == "<" and (m := self.JSX_OPEN.match(s, i, end)):
                    frames.append("tag")
                    self.take(m.end())
                else:
                    self.take(i + 1)
                continue
            if s.startswith("//", i):
                self.take(self.line_end(end), False)
                continue
            if s.startswith("/*", i):
                self.take(self.past("*/", i + 2, end, "コメント"), False)
                continue
            if frame == "tag":
                if c in "'\"":
                    self.take(self.past(c, i + 1, end, "引用符"))
                elif c == "{":
                    frames.append("code")
                    value = True
                    self.take(i + 1)
                elif c == "<":                                         # 部品に渡す型 <Table<Row> …>
                    frames.append("types")
                    self.take(i + 1)
                elif s.startswith("/>", i):
                    frames.pop()
                    value = False
                    self.take(i + 2)
                else:
                    if c == ">":
                        frames[-1] = "text"
                    self.take(i + 1)
                continue
            if frame == "types":
                if c == "<":
                    frames.append("types")
                elif c == ">" and s[i - 1] != "=":
                    frames.pop()
                self.take(self.string(end) if c in "'\"" else i + 1)
                continue
            if c.isspace():
                self.take(i + 1)
            elif c in "'\"":
                self.take(self.string(end))
                value = False
            elif c == "`":
                frames.append("template")
                self.take(i + 1)
            elif m := self.WORD.match(s, i, end):
                value, last = m[0] in self.BEFORE_VALUE and s[i - 1:i] != ".", m[0]
                self.take(m.end())
                continue
            elif c == "/" and (value or self.AFTER_BLOCK.search(s, max(0, i - 200), i)) and (m := self.REGEX.match(s, i, end)):
                self.take(m.end())
                value = False
            elif c == "<" and value and self.jsx and (m := self._element(i, end)):
                frames.append("tag")
                self.take(m.end())
            elif s[i:i + 2] in ("++", "--"):
                self.take(i + 2)
            elif c == "!" and not value and s[i + 1:i + 2] != "=":
                self.take(i + 1)                                       # x! / 2 の !
            else:
                if c == "{":
                    frames.append("code")
                elif c == "}" and len(frames) > 1:
                    frames.pop()
                if c == "(":
                    parens.append(last in ("if", "while", "for", "with"))
                value = (parens.pop() if parens else False) if c == ")" else c not in "]}"
                self.take(i + 1)
            last = "" if not c.isspace() else last
        if len(frames) > 1:
            raise Unread({"template": "` ", "tag": "要素の印", "text": "要素"}.get(frames[-1], "{ ") + "が閉じていない")

    def _element(self, i: int, end: int) -> re.Match | None:
        """< が要素の始まりか。型の引数（<T,>・<T = X,>・<const T,>・<T extends X>・<T>(x: T) => …）は違う。"""
        m = self.JSX_OPEN.match(self.s, i, end)
        if not m or not m[1]:
            return m
        rest = self.s[m.end():m.end() + 40]
        if m[1] == "const" or re.match(r"\s*[,=]|\s+extends\b", rest) or re.match(r"\s*>\s*\(", rest) and f"</{m[1]}" not in self.s[m.end():end]:
            return None
        return m


@functools.lru_cache(maxsize=None)
def scanned(text: str, kind: str, jsx: bool = False) -> Scanner:
    return Scanner(text, kind, jsx)


def jsx_in(path: str) -> bool:
    """要素（<a>）を書ける形か。.ts の <T> は型の書き換え。"""
    return not path.endswith((".ts", ".mts", ".cts"))


def count(text: str, kind: str, jsx: bool = False) -> dict:
    lines = lines_of(text)
    live = {"py": _python_lines, "hash": _hash_lines, "yaml": lambda t: _hash_lines(t, True), "toml": _toml_lines, "plain": lambda t: set(range(1, len(lines) + 1))}.get(kind, lambda t: scanned(t, kind, jsx).lines)(text)
    blank = sum(not x.strip() for x in lines)
    code = sum(1 for i in live if i <= len(lines) and lines[i - 1].strip())
    return {"blank": blank, "comment": len(lines) - blank - code, "code": code}


# ---------------------------------------------------------------- 先頭の説明
# 説明でない行の頭。語があるだけでは外さない（「使用許諾の一覧を返す」「TODO の一覧の画面」は説明）
LICENSE = re.compile(r"(?:.*\b)?copyright\s*(?:\(c\)|©|\d{4})|©|\(c\)\s*\d{4}|SPDX-|.*\ball rights reserved|(?:this .{0,40} is )?licen[sc]ed (?:under|to)|licen[sc]e\s*[:：]"
                     r"|permission is hereby granted|the above copyright|the software is provided|redistribution and use|(?:著作権|使用許諾)\s*[:：]|著作権所有", re.I)
ORDER = re.compile(r"(?:ruff|flake8|pylint|mypy|isort|fmt|black|vim|eslint|type)\s*:|noqa\b(?!\s*\w)|shellcheck\s+\w+=|eslint-|biome-ignore|prettier-ignore|stylelint-|coding-ignore\b|@ts-"
                   r"|(?:TODO|FIXME|XXX)\b(?!\s*[のはをがにへと、])|-\*-|@\w|coding[:=]|name:|[\W_]+$", re.I)
NOTE_MARK = {"js": "//", "sql": "--", "hash": "#", "yaml": "#", "toml": "#", "sh": "#", "py": "#"}


def _said(lines: list[str]) -> list[str]:
    """説明の文だけを残す。使用許諾のまとまり・点検の道具への指示・これから書く印は、説明ではない。"""
    out, group = [], []
    for x in [*(re.sub(r"^\s*\*?\s?", "", x).strip() for x in lines), ""]:
        if x:
            group.append(x)
        else:
            out += [] if any(LICENSE.match(g) for g in group) else [g for g in group if not ORDER.match(g)]
            group = []
    return out


def head(text: str, kind: str) -> list[str]:
    """先頭の説明の最初のまとまり。"""
    if kind == "py" and (out := _said((ast.get_docstring(ast.parse(text)) or "").split("\n\n")[0].split("\n"))):
        return out
    lines, i, mark = lines_of(text), 0, NOTE_MARK.get(kind)
    while i < len(lines):
        line, group = lines[i].strip(), []
        if kind in ("js", "css", "sql", "html") and (m := re.match(r"(/\*+|<!--)", line)):
            close = "*/" if line.startswith("/*") else "-->"
            body = "\n".join(lines[i:]).strip()[len(m[1]):].split(close)[0] if close not in m[1] else ""
            group, i = body.split("\n"), i + body.count("\n") + 1
        elif mark and line.startswith(mark) and not line.startswith("#!"):
            while i < len(lines) and lines[i].strip().startswith(mark):
                group.append(re.sub(r"^/+(?:\s*<(?:reference|amd-)[^>]*>)?", "", lines[i].strip()[len(mark):]) if kind == "js" else lines[i].strip()[len(mark):])
                i += 1
        elif not line or line.startswith("#!") or re.match(r"""(['"])use \w+\1;?$""", line) or kind in ("hash", "yaml") and re.match(r"name:|---$", line) \
                or kind in ("html", "css") and re.match(r"<!doctype[^>]*>$|<\?xml[^>]*>$|@charset\b[^;]*;$", line, re.I):
            i += 1
            continue
        else:
            break
        if out := _said(group):
            return out
    return []


# ---------------------------------------------------------------- 呼ぶ相手
def python_modules(known: list[str]) -> dict[str, str]:
    """読み込みの名前 → ファイル。src/ の下と、__init__.py のある一番上のフォルダからの名前で引ける。"""
    have, out = set(known), {}
    for p in sorted(x for x in known if x.endswith(".py")):
        parts = p[:-3].split("/")
        top = next((i for i in range(len(parts) - 1) if "/".join([*parts[:i + 1], "__init__.py"]) in have), None)
        for at in (1 if parts[0] == "src" and len(parts) > 1 else 0, top, 0):
            if at is not None:
                name = ".".join(parts[at:])
                out.setdefault(name.removesuffix(".__init__"), p)
    return out


def python_uses(path: str, tree: ast.AST, modules: dict[str, str]) -> list[str]:
    """読み込みの文の行き先。名前 1 つを 1 か所と数える（同じ先は重なって出る）。"""
    me = next((n for n, p in modules.items() if p == path), "")
    package = me if path.endswith("/__init__.py") else me.rpartition(".")[0]
    out = []
    for n in ast.walk(tree):
        if isinstance(n, ast.ImportFrom):
            way = package.split(".")
            base = ".".join([*(way[:len(way) - n.level + 1] if n.level else []), *([n.module] if n.module else [])])
            out += [modules.get(f"{base}.{x.name}") or modules.get(base) for x in n.names]
        elif isinstance(n, ast.Import):
            out += [modules.get(x.name) for x in n.names]
    return [x for x in out if x and x != path]


class Aliases:
    """tsconfig.json の paths（別名 → 場所）。ファイルから上へたどって、最初に見つかった物を使う。"""

    def __init__(self, known: set[str]):
        self.known = known

    @functools.lru_cache(maxsize=None)
    def of(self, folder: str) -> tuple[tuple[str, str], ...]:
        at = pathlib.Path(folder, "tsconfig.json")
        if at.is_file():
            try:
                text = re.sub(r",(\s*[}\]])", r"\1", "".join(scanned(normal(at.read_bytes()), "js").clean))
                options = json.loads(text).get("compilerOptions") or {}
            except (ValueError, Unread):
                options = {}
            base = posixpath.join(folder, options.get("baseUrl") or ".")
            return tuple((k, posixpath.normpath(posixpath.join(base, v[0]))) for k, v in (options.get("paths") or {}).items() if v)
        return self.of(posixpath.dirname(folder)) if folder else ()

    def find(self, path: str, name: str) -> tuple[str | None, bool]:
        """(行き先のファイル, 案件の中を指すか)。"""
        folder = posixpath.dirname(path)
        if name.startswith("."):
            place = posixpath.normpath(posixpath.join(folder, name))
        else:
            place = next((to.replace("*", name[len(k) - 1:]) if k.endswith("*") else to for k, to in self.of(folder)
                          if name == k or k.endswith("*") and name.startswith(k[:-1])), None)
            if place is None:
                return None, False
        stem = re.sub(r"\.(?:m|c)?jsx?$", "", place)                     # .js と書いて .ts を指す書き方
        tries = [place, *(s + x for s in dict.fromkeys((place, stem)) for x in (".ts", ".tsx", ".js", ".jsx", "/index.ts", "/index.tsx", "/index.js"))]
        return next((x for x in tries if x in self.known), None), True


def script_uses(path: str, clean: str, aliases: Aliases) -> tuple[list[str], list[str]]:
    out, lost = [], []
    for m in re.finditer(r"""(?:\bfrom|\bimport)\s*\(?\s*(["'])([^"'\n]+)\1""", clean):
        to, ours = aliases.find(path, m[2])
        if to:
            out.append(to)
        elif ours:
            lost.append(m[2])
    return out, lost


def types_only(path: str, clean: str) -> bool:
    return path.endswith(".ts") and bool(re.search(r"^export (?:type|interface)\b", clean, re.M)) \
        and not re.search(r"^(?:export\s+)?(?:default|const|let|var|function|async|class|enum|\*|\{)", clean, re.M)


# ---------------------------------------------------------------- API の宛先
def shape(url: str) -> str:
    """変わる所を * にした道筋。"""
    url = re.sub(r"encodeURIComponent\([^)]*\)", "x", url)
    while (next_ := re.sub(r"\$?\{[^{}]*\}", "*", url)) != url:
        url = next_
    return re.sub(r"\*+$", "*", url.split("?")[0]).rstrip("/")


def python_routes(tree: ast.Module) -> list[str]:
    """経路を定義する呼び出し（.get("/api/…") など）の道筋。APIRouter の prefix を頭に付ける。"""
    names: dict[str, str] = {}

    def text(x) -> str | None:
        if isinstance(x, ast.Constant) and isinstance(x.value, str):
            return x.value
        if isinstance(x, ast.JoinedStr):
            return "".join(v.value if isinstance(v, ast.Constant) else (text(v.value) or "*") for v in x.values)
        if isinstance(x, ast.Name):
            return names.get(x.id)
        if isinstance(x, ast.BinOp):
            a, b = text(x.left), text(x.right)
            return a + b if a and b else None
        return None

    prefix: dict[str, str] = {}
    for n in ast.walk(tree):
        if isinstance(n, ast.Assign) and isinstance(n.targets[0], ast.Name):
            if value := text(n.value):
                names[n.targets[0].id] = value
            elif isinstance(n.value, ast.Call):
                prefix[n.targets[0].id] = next((text(k.value) or "" for k in n.value.keywords if k.arg == "prefix"), "")
    out = set()
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and isinstance(n.func, ast.Attribute) and n.func.attr in VERBS and n.args:
            way = prefix.get(getattr(n.func.value, "id", ""), "") + (text(n.args[0]) or "")
            if way.startswith("/api/"):
                out.add(shape(way))
    return sorted(out)


class Requests:
    """画面のファイルが呼ぶ宛先。宛先を返すだけの関数（自分では呼ばず、外へ出すだけのファイルの物）は、使う側が呼ぶと数える。"""

    def __init__(self, texts: dict[str, str]):
        self.texts, self.makers = texts, {}
        self.only = set()                                               # 宛先を外へ出すだけのファイル
        for p, t in texts.items():
            made = [(m[1], m[2]) for m in MAKER.finditer(t) if self.urls(m[2]) and not self._sent(m[2])]
            if made and self.urls(t) == {u for _, body in made for u in self.urls(body)}:
                self.only.add(p)
                self.makers.update({name: self.urls(body) for name, body in made})

    @staticmethod
    def urls(text: str) -> set[str]:
        return {shape(m[2]) for m in URL.finditer(text)}

    @staticmethod
    def _sent(body: str) -> bool:
        """宛先の字が、呼び出しの引数の中にあるか。"""
        return any(re.search(r"[(,]\s*$", body[:m.start()]) for m in URL.finditer(body))

    def of(self, path: str) -> list[str]:
        if path in self.only:
            return []
        t = self.texts[path]
        return sorted(self.urls(t) | {u for name, us in self.makers.items() if re.search(rf"\b{name}\(", t) for u in us})


# ---------------------------------------------------------------- テーブル
def sql_tables(text: str, tables: set[str]) -> tuple[set[str], set[str]]:
    """SQL の文の (読む, 書く)。"""
    writes = {t for t in WRITE_SQL.findall(text) if t in tables}
    rest = re.sub(r"DELETE\s+FROM\s+\w+", "", text)
    reads = {t for t in READ_SQL.findall(rest) if t in tables}
    for group in READ_MANY.findall(text):
        reads |= {x.split()[0] for x in group.split(",") if x.split() and x.split()[0] in tables}
    return reads, writes


def _texts(tree: ast.AST):
    for n in ast.walk(tree):
        if isinstance(n, ast.Constant) and isinstance(n.value, str):
            yield n.value
        elif isinstance(n, ast.JoinedStr):
            yield "".join(v.value if isinstance(v, ast.Constant) else " ? " for v in n.values)


class TableHelpers:
    """テーブルの名前を引数（table）で受ける関数が、読むか書くか。関数の中の SQL と、その関数が呼ぶ同じ形の関数から決める。"""

    def __init__(self, trees: dict[str, ast.AST]):
        self.files: set[str] = set()
        calls: dict[str, set[str]] = collections.defaultdict(set)
        self.does: dict[str, set[str]] = collections.defaultdict(set)
        for path, tree in trees.items():
            for f in ast.walk(tree):
                if not isinstance(f, (ast.FunctionDef, ast.AsyncFunctionDef)) or "table" not in [a.arg for a in [*f.args.args, *f.args.kwonlyargs]]:
                    continue
                self.files.add(path)
                for text in _texts(f):
                    self.does[f.name] |= {"w"} if "?" in WRITE_SQL.findall(text) else {"r"} if "?" in READ_SQL.findall(text) else set()
                calls[f.name] |= {self.name(c) for c in ast.walk(f) if isinstance(c, ast.Call) and any(getattr(a, "id", "") == "table" for a in c.args)}
        changed = True
        while changed:
            changed = False
            for name, to in calls.items():
                more = set().union(*(self.does.get(x, set()) for x in to)) - self.does[name]
                changed |= bool(more)
                self.does[name] |= more

    @staticmethod
    def name(call: ast.Call) -> str:
        return getattr(call.func, "attr", getattr(call.func, "id", ""))

    def of(self, tree: ast.AST, tables: set[str]) -> tuple[set[str], set[str]]:
        reads, writes = set(), set()
        for text in _texts(tree):
            r, w = sql_tables(text, tables)
            reads, writes = reads | r, writes | w
        for c in ast.walk(tree):
            if isinstance(c, ast.Call) and (does := self.does.get(self.name(c))):
                for a in c.args[:3]:
                    word = a.value.split()[:1] if isinstance(a, ast.Constant) and isinstance(a.value, str) else []
                    if word and word[0] in tables:
                        (writes if "w" in does else reads).add(word[0])
        return reads, writes


# ---------------------------------------------------------------- 試験
def _functions(tree: ast.AST):
    """試験の道具が拾う関数: 一番上とクラスの中（入れ子も）と、if・try・with の中。関数の中の関数は拾わない。"""
    for n in ast.iter_child_nodes(tree):
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef)):
            yield n
        elif isinstance(n, (ast.ClassDef, ast.If, ast.Try, ast.ExceptHandler, ast.With)):
            yield from _functions(n)


def python_tests(tree: ast.Module, scenarios: set[str], features: dict[str, list[str]]) -> list[dict]:
    """試験の関数と、シナリオへの結び付け。結び付けの関数は題で数え、ループの中の結び付けは、文に出る題で数える。"""
    out, bound = [], []
    for f in _functions(tree):
        if not f.name.startswith("test"):
            continue
        marks = [d for d in f.decorator_list if isinstance(d, ast.Call) and getattr(d.func, "id", getattr(d.func, "attr", "")) == "scenario" and len(d.args) > 1]
        title = next((d.args[1].value for d in marks if isinstance(d.args[1], ast.Constant)), None)
        title = title or next((x.value for d in f.decorator_list for x in ast.walk(d) if isinstance(x, ast.Constant) and x.value in scenarios), None)   # 自前の印（@bind("題")）
        if marks or title:
            bound.append(title or f.name)
        else:
            out.append({"name": f.name})
    for n in ast.walk(tree):
        if isinstance(n, ast.Call) and getattr(n.func, "id", getattr(n.func, "attr", "")) == "scenarios":
            places = [a.value.strip("./") for a in n.args if isinstance(a, ast.Constant) and isinstance(a.value, str)]
            bound += sorted(t for f, ts in features.items() for t in ts
                            if any(f.endswith("/" + x) or f"/{x}/" in f"/{posixpath.dirname(f)}/" for x in places))
    bound += [n.value for n in ast.walk(tree) if isinstance(n, ast.Constant) and isinstance(n.value, str) and n.value in scenarios]
    return out + [{"scenario": t} for t in dict.fromkeys(bound)]


CALL = re.compile(r"(?<![\w$.])(?<!function )(?:it|test)(?![\w$])")
MORE = frozenset("only skip todo concurrent sequential shuffle fails failing fail fixme each for runIf skipIf".split())      # 試験のままの書き足し
NOTES = frozenset("skip fixme fail".split())                           # test.skip(条件, "訳") は、試験でなく印
ASIDE = frozenset("describe suite step beforeEach beforeAll afterEach afterAll use extend info setTimeout slow expect configure".split())      # 試験でない物


def _past(s: str, i: int) -> int | None:
    """開く括弧か引用符から、閉じた後ろまで。閉じなければ None。"""
    if (mark := s[i]) in "'\"":
        m = re.compile(rf"{mark}(?:\\.|[^{mark}\\\n])*{mark}", re.S).match(s, i)
        return m.end() if m else None
    close, i = {"(": ")", "[": "]", "{": "}", "`": "`"}[mark], i + 1
    while i < len(s):
        if s[i] == close:
            return i + 1
        if mark == "`":
            i = (_past(s, i + 1) or len(s)) if s.startswith("${", i) else i + (2 if s[i] == "\\" else 1)
        else:
            i = (_past(s, i) or i + 1) if s[i] in "([{`'\"" else i + 1
    return None


def _arguments(s: str) -> list[str]:
    """一番外の , で分けた引数。"""
    out, i, start = [], 0, 0
    while i < len(s):
        if s[i] == ",":
            out.append(s[start:i])
            start = i + 1
        i = (_past(s, i) or i + 1) if s[i] in "([{`'\"" else i + 1
    return [x.strip() for x in [*out, s[start:]] if x.strip()]


def script_tests(clean: str) -> tuple[list[dict], list[int]]:
    """(題の読めた試験, 試験らしいが読めない呼び出しの行)。表で回す試験（each）は、題の付いた 1 つを 1 本と数える。"""
    out, unknown = [], []
    for m in CALL.finditer(clean):
        i, words, given = m.end(), [], None
        while x := re.compile(r"\s*(?:\.\s*([\w$]+)|([(`]))").match(clean, i):
            i = x.end()
            if x[1]:
                words.append(x[1])
                continue
            end = _past(clean, i - 1)
            if end is None:
                break
            if x[2] == "(" and not (words and re.match(r"\s*[(`.]", clean[end:end + 40]) and words[-1] in ("each", "for", "runIf", "skipIf")):
                given = _arguments(clean[i:end - 1])
                break
            i = end
        if not given or ASIDE & set(words):
            continue
        title = re.match(r"""(["'`])((?:\\.|(?!\1).)+)\1""", given[0], re.S)
        if title and MORE >= set(words):
            out.append({"name": title[2]})
        elif len(given) > 1 and not (NOTES & set(words) and not re.search(r"=>|\bfunction\b", given[-1])):
            unknown.append(clean.count("\n", 0, m.start()) + 1)
    return out, unknown


# ---------------------------------------------------------------- まとめ
def read(order: dict) -> dict:
    known, tables, told, out = order["known"], set(order.get("tables") or []), set(order.get("test_files") or []), {}
    texts, trees, rows, unread = {}, {}, {}, {}
    for p in order["files"]:
        if kind := kind_of(p):
            try:
                text = normal(pathlib.Path(p).read_bytes())
                if kind == "py":
                    trees[p] = ast.parse(text)
                rows[p] = {**count(text, kind, jsx_in(p)), "head": head(text, kind)}
                texts[p] = text
            except Unread as e:
                unread[p] = str(e)
            except (SyntaxError, tokenize.TokenError) as e:
                unread[p] = f"{getattr(e, 'lineno', None) or '?'} 行目の文が読めない"
                trees.pop(p, None)
            except (ValueError, RecursionError) as e:
                unread[p] = f"文が読めない（{type(e).__name__}）"
                trees.pop(p, None)
    clean = {p: "".join(scanned(t, "js", jsx_in(p)).clean) for p, t in texts.items() if kind_of(p) == "js"}
    modules, aliases, helpers, requests = python_modules(known), Aliases(set(known)), TableHelpers(trees), Requests(clean)
    for p, t in texts.items():
        kind = kind_of(p)
        row = {**rows[p], "uses": [], "unresolved": [], "routes": [], "requests": [], "reads": [], "writes": [],
               "any_table": False, "part": None, "tests": [], "unknown_tests": [], "no_head": kind == "plain"}
        reads, writes = set(), set()
        if kind == "py":
            row["uses"], row["routes"] = python_uses(p, trees[p], modules), python_routes(trees[p])
            reads, writes = helpers.of(trees[p], tables)
            row["any_table"] = p in helpers.files
            row["tests"] = python_tests(trees[p], set(order.get("scenarios") or []), order.get("features") or {})
        elif kind == "js":
            row["uses"], row["unresolved"] = script_uses(p, clean[p], aliases)
            row["requests"] = requests.of(p)
            row["part"] = "型" if types_only(p, clean[p]) else None
            if p in told or re.search(r"\.(?:test|spec)\.\w+$|(?:^|/)__tests__/", p):
                row["tests"], row["unknown_tests"] = script_tests(clean[p])
        elif kind == "sql":
            reads, writes = sql_tables("".join(scanned(t, "sql").clean), tables)
        elif kind == "css":
            row["part"] = "CSS"
        row["reads"], row["writes"] = sorted(reads - writes), sorted(writes)
        out[p] = row
    return {"files": out, "unread": unread}


def main() -> int:
    try:
        with open(sys.argv[1], encoding="utf-8") as f:
            order = json.load(f)
        print(json.dumps(read(order), ensure_ascii=False))
    except (IndexError, ValueError, OSError) as e:
        print(f"read_programs: {e}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
