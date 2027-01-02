"""シェルの文の読み取り（_lead_bash・_unattended が使う。標準ライブラリだけで動く）。

lex: 語と区切りに分ける。引用符の中の ; | > を区切りと読み違えない。
read_shell: コメント・heredoc の本文・枝の形・[[ ]]・配列・(( )) を、走る物だけが残る形にする。**読み切れなければ None**（呼ぶ側は止める）。"""
import re

LITERAL = "\ue000"        # 展開されない $（'…' の中・\$・後ろに名前の無い $）。残る $ は、後から値が入る所
OPERATOR = re.compile(r"[<>]\((?!\()|<<<|<<-?|&>>|&>|<>|>>|>&|<&|>\||[<>]|;;&|;;|;&|&&|\|\||\|&|[;&|()\n]")
ANSI_QUOTE = re.compile(r"'(?:\\.|[^'\\])*'", re.S)
# heredoc の終わりの語は '…'・"…"・引用符の無い語 の 3 形だけを読む。混ざった形と $ の入る形は読まない
HEREDOC = re.compile(r"<<(-?)[ \t]*(?:'([^'\n]*)'|\"([^\"\n$`\\]*)\"|((?:\\.|[^\s;&|()<>'\"\\$`])+))(?=[\s;&|()<>]|$)")
WORDS = 512               # { } を広げた語を、これより多くは読まない
# ここから新しいコマンドが始まる所
COMMAND_AT = re.compile(r"(?:^|(?<![\\<>])[;&|\n]|(?<!\\)[()])\s*(?:(?:if|while|until|then|do|else|elif|time|!|\{)\s+)*$")
FOR_AT = re.compile(r"(?:^|[;&|()\n]|\bdo|\bthen|\belse|\{)\s*for\s+$")
ARRAY_AT = re.compile(r"(?:^|[\s;&|({])[A-Za-z_]\w*(?:\[[^\]\s]*\])?\+?=$")


def lex(text: str) -> list[tuple[str, bool]]:
    """(語か区切り, 区切りか) の並び。引用符は外す。閉じていなければ ValueError。<( と >( は語として返す。"""
    out, word, i = [], None, 0

    def flush() -> None:
        nonlocal word
        if word is not None:
            out.append((word, False))
        word = None

    while i < len(text):
        c = text[i]
        if c == "\\":
            if text[i + 1:i + 2] != "\n":
                word = (word or "") + text[i + 1:i + 2]
            i += 2
        elif c == "'":
            end = text.find("'", i + 1)
            if end < 0:
                raise ValueError("引用符が閉じていない")
            word, i = (word or "") + text[i + 1:end], end + 1
        elif c == '"':
            word, i = word or "", i + 1
            while text[i:i + 1] != '"':
                if i >= len(text):
                    raise ValueError("引用符が閉じていない")
                if text[i] == "\\" and text[i + 1:i + 2] in ('"', "\\", "$", "`", "\n"):
                    word, i = word + text[i + 1].replace("\n", ""), i + 2
                else:
                    word, i = word + text[i], i + 1
            i += 1
        elif m := OPERATOR.match(text, i):
            if m[0] in ("<(", ">("):
                flush()
                out.append((m[0], False))
            else:
                if word is not None and word.isdigit() and m[0][0] in "<>":      # 2>file の 2
                    word = None
                flush()
                out.append((m[0], True))
            i = m.end()
        elif c in " \t\r":
            flush()
            i += 1
        else:
            word, i = (word or "") + c, i + 1
    flush()
    return out


def closing(text: str, i: int, close: str = ")") -> int | None:
    """i から見て、対応する閉じの次の位置。引用符と入れ子を追う。無ければ None。"""
    quote, depth = "", 0
    while i < len(text):
        c = text[i]
        if c == "\\" and quote != "'":
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
        elif c == close == "`":
            return i + 1
        elif c == '"':
            quote = "" if quote else '"'
        elif c == "'" and not quote:
            quote = "'"
        elif close == ")" and text.startswith("$(", i):
            if (end := closing(text, i + 2)) is None:
                return None
            i = end
            continue
        elif close == ")" and not quote and not text.startswith("<<<", i) and (m := HEREDOC.match(text, i)) \
                and (line := text.find("\n", m.end())) >= 0 and not re.search(r"[()'\"`\\]|<<", text[m.end():line]):
            word = next(g for g in m.groups()[1:] if g is not None)          # 本文の引用符と括弧（it's・1)）は、閉じに数えない
            i = heredoc_end(text, line + 1, re.sub(r"\\(.)", r"\1", word), bool(m[1]))[1]
            continue
        elif close == ")" and not quote and c == "(":
            depth += 1
        elif close == ")" and not quote and c == ")":
            if depth == 0:
                return i + 1
            depth -= 1
        i += 1
    return None


def chunk(text: str, i: int) -> int:
    """i から始まる、切り分けない一まとまり（引用符の中・\\x・${ }・$( )）の次の位置。ただの 1 字なら i + 1。"""
    if text[i] == "\\":
        return i + 2
    if text[i] in "'\"":
        m = re.compile(r"'[^']*'" if text[i] == "'" else r'"(?:\\.|[^"\\])*"', re.S).match(text, i)
        return m.end() if m else len(text)
    if text.startswith("$(", i):
        return closing(text, i + 2) or len(text)
    if text.startswith("${", i):
        return text.find("}", i) + 1 or len(text)
    return i + 1


def spread(word: str) -> list[str]:
    """{a,b}・{1..3} の入った 1 つの語（引用符は付いたまま）を、シェルと同じ並びに広げる。多すぎれば ValueError。"""
    i = 0
    while i < len(word):
        if word[i] == "{":
            parts, depth, begin, j = [], 0, i + 1, i + 1
            while j < len(word) and (word[j] != "}" or depth):
                depth += {"{": 1, "}": -1}.get(word[j], 0)
                if word[j] == "," and not depth:
                    parts, begin = [*parts, word[begin:j]], j + 1
                j = chunk(word, j)
            if j < len(word):
                if parts:
                    parts.append(word[begin:j])
                elif m := re.fullmatch(r"(-?\d+|[A-Za-z])\.\.(-?\d+|[A-Za-z])(\.\.-?\d+)?", word[begin:j]):
                    ends = sorted((m[1], m[2]))                     # 数は両端、字は間の全部
                    parts = [chr(n) for n in range(ord(ends[0]), ord(ends[1]) + 1)] if all(x.isalpha() for x in ends) else [m[1], m[2]]
                if parts:
                    rest, heads = spread(word[j + 1:]), [h for part in parts for h in spread(part)]
                    if len(rest) * len(heads) > WORDS:
                        raise ValueError("広げた語が多すぎる")
                    return [word[:i] + h + r for h in heads for r in rest]
        i = chunk(word, i)
    return [word]


def braces(text: str) -> str:
    """{a,b}・{1..3} を広げた文。代入（名前={a,b}）は、シェルと同じく広げない。多すぎる語は ${_q}（読めない値）にする。"""
    if "{" not in text:
        return text
    out, i, start = [], 0, True
    while i < len(text):
        if text[i] in " \t\r\n;&|()<>":
            start = start if text[i] in " \t\r" else True
            out.append(text[i])
            i += 1
            continue
        j = i
        while j < len(text) and text[j] not in " \t\r\n;&|()<>":
            j = chunk(text, j)
        word, i = text[i:j], j
        start = start and re.match(r"[A-Za-z_]\w*\+?=", word) is not None
        try:
            out.append(word if start else " ".join(spread(word)))
        except (ValueError, RecursionError):
            out.append("${_q}")
    return "".join(out)


def heredoc_end(text: str, i: int, word: str, tabs: bool) -> tuple[str, int]:
    """i の行から始まる heredoc の (本文, 終わりの行の次の位置)。"""
    lines = []
    while i < len(text):
        end = text.find("\n", i)
        end = len(text) if end < 0 else end
        line, i = text[i:end], end + 1
        if (line.lstrip("\t") if tabs else line) == word:
            break
        lines.append(line)
    return "\n".join(lines), i


def read_shell(text: str, body: bool = False) -> tuple[str, list[str]] | None:
    """(走る物だけにした文, $( )・逆引用符・<( )・>( ) の中で走る文)。中で走る文の跡は ${_番号}、読めない値は ${_q}、$名前 は ${名前} にする。
    除くのは、コメント・heredoc の本文・case の枝の形・[[ ]] の中の記号・配列の中身・(( )) の中身（どれも、中で走る文は 2 つ目に残す）。
    body は heredoc の本文・数の式（引用符に意味が無く、中で走る文だけを見る）。読み切れなければ None。"""
    if LITERAL in text:
        return None
    out, inner, pending, quote, i = [], [], [], "", 0
    cases, cond = [], False         # cases: 入れ子の case の今の所（word → pattern → body）

    def into(piece: str, as_body: bool = True) -> bool:
        found = read_shell(piece, as_body)
        inner.extend(found[1] if found else [])
        return found is not None

    def put(piece: str) -> None:
        if not cases or cases[-1] != "pattern":
            out.append(piece)

    def ran(piece: str) -> None:
        put(f"${{_{len(inner)}}}")
        inner.append(piece)

    def at(where: re.Pattern) -> bool:
        return where.search("".join(out)) is not None

    while i < len(text):
        c, two = text[i], text[i:i + 2]
        if c == "\\" and quote != "'":
            put(LITERAL if two == "\\$" else two)
            i += 2
            continue
        if quote == "'":
            quote = "" if c == "'" else quote
            put(LITERAL if c == "$" else c)
            i += 1
            continue
        if not body and c == "'" and not quote:
            if i and text[i - 1] == "$" and out[-1:] == ["$"]:          # $'…' の中では \' が閉じにならない
                if (m := ANSI_QUOTE.match(text, i)) is None:
                    return None
                out[-1], i = "${_q}", m.end()
                continue
            quote = "'"
        elif not body and c == '"':
            quote = "" if quote else '"'
        elif text.startswith("$((", i) and (end := closing(text, i + 2)) and text[end - 2:end] == "))":
            if not into(text[i + 3:end - 2]):
                return None
            put("0")
            i = end
            continue
        elif two == "$(" or (two in ("<(", ">(") and not quote and not body):
            if (end := closing(text, i + 2)) is None:
                return None
            ran(text[i + 2:end - 1])
            i = end
            continue
        elif c == "`":
            if (end := closing(text, i + 1, "`")) is None:
                return None
            ran(re.sub(r"\\([`\\$])", r"\1", text[i + 1:end - 1]))
            i = end
            continue
        elif c == "$" and not body and not re.match(r"[\w{@*#?$!-]", text[i + 1:i + 2]) and not (text[i + 1:i + 2] == "'" and not quote):
            put(LITERAL)
            i += 1
            continue
        elif c == "$" and (m := re.match(r"\$([A-Za-z_]\w*|[\d@*#?$!-])", text[i:])):       # "$n"p を $np と読み違えない
            put(f"${{{m[1]}}}")
            i += m.end()
            continue
        elif not quote and not body:
            if c == "#" and (i == 0 or text[i - 1] in " \t\n;&|()"):
                if cond:
                    return None
                end = text.find("\n", i)
                i = len(text) if end < 0 else end
                continue
            if cond:                                            # [[ ]] の中の ( ) | & < > は区切りではない
                if c == ";":
                    return None
                if two == "]]" and text[i - 1].isspace() and (i + 2 == len(text) or text[i + 2] in " \t\n;&|)"):
                    cond = False
                    put("]]")
                    i += 2
                    continue
                put(" " if c in "()|&<>\n" else c)
                i += 1
                continue
            if text.startswith("<<<", i):
                put("<<<")
                i += 3
                continue
            if two == "<<":
                if (m := HEREDOC.match(text, i)) is None:
                    return None
                word = next(g for g in m.groups()[1:] if g is not None)
                pending.append((re.sub(r"\\(.)", r"\1", word), bool(m[1]), m[4] is not None and "\\" not in m[4]))
                i = m.end()
                continue
            if c == "\n" and pending:
                i += 1
                for word, tabs, live in pending:
                    piece, i = heredoc_end(text, i, word, tabs)
                    if live and not into(piece):                # 引用符の無い heredoc は、本文の $( ) が走る
                        return None
                pending = []
                put("\n")
                continue
            state = cases[-1] if cases else ""
            if state == "word":                                 # case と in の間
                m = re.match(r"\s+in(?=[\s(])", text[i:])
                if m and "".join(out).rstrip()[-4:] != "case":
                    put(" in ; ")
                    cases[-1], i = "pattern", i + m.end()
                    start, depth = True, 0
                    continue
                if c in ";&|()<>":
                    return None
            elif state == "pattern":
                if c == ")" and depth == 0:
                    cases[-1] = "body"
                    put(" ; ")
                elif start and re.match(r"esac(?![\w-])", text[i:]):
                    cases.pop()
                    put("esac")
                    i += 4
                    continue
                elif c in ";&<>" or (c == "\n" and not start):
                    return None
                elif c in "()" and not start:
                    depth += 1 if c == "(" else -1
                start = start and c.isspace()
                i += 1
                continue
            elif state == "body" and (m := re.match(r";;&|;;|;&", text[i:])):
                put(" ; ")
                cases[-1], i = "pattern", i + m.end()
                start, depth = True, 0
                continue
            elif state == "body" and re.match(r"esac(?![\w-])", text[i:]) and at(COMMAND_AT):
                cases.pop()
                put("esac")
                i += 4
                continue
            if re.match(r"case\s", text[i:]) and at(COMMAND_AT):
                put("case")
                cases.append("word")
                i += 4
                continue
            if re.match(r"\[\[\s", text[i:]) and at(COMMAND_AT):
                cond = True
                put("[[")
                i += 2
                continue
            if two == "((" and (at(COMMAND_AT) or at(FOR_AT)):
                if (end := closing(text, i + 2)) is None:
                    return None
                if text[end:end + 1] == ")":                    # 数の式。そうでなければ ( ( … ) … )
                    if not into(text[i + 2:end - 1]):
                        return None
                    put(" : ")
                    i = end + 1
                    continue
            elif c == "(" and at(ARRAY_AT):
                if (end := closing(text, i + 1)) is None or not into(text[i + 1:end - 1], False):
                    return None
                put("${_q}")
                i = end
                continue
        put(c)
        i += 1
    return None if quote or cases or cond else ("".join(out), inner)
