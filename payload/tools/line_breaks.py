#!/usr/bin/env python3
"""スライドの文の改行（オーナー指摘 115・131）と文末（131）。

改行の決まりは 1 つ（131）: 「。」「、」の後で改行する。括弧の中では改行せず、直後の閉じ括弧は前の行に付ける。
「。」「、」の間の文が 1 行に入らないときだけ、文節の区切りで折る（語の途中では折らない）。決めるのは wrap（描くのは render_slides）。
文末の決まり: 箇条書き・本文・冒頭の文は「。」で終える（end_maru）。表の升は、文（。を含むか、用言で終わる 12 字以上）だけ
「。」で終える（maru_if_sentence）。語句（名前・値・体言止め）には付けない。

描いた結果（PDF。LibreOffice か本物の PowerPoint で変換）の行の位置から図形ごとの行を取り出し、次を見る。
  P6 語の途中の改行（カタカナ語・漢字の熟語・数と単位・ID・短い括弧の中・助詞の前。文節の区切りは budoux で見る）
  P7 最後の行が語の切れ端だけ（1 字・3 字までの仮名だけ）・句読点だけの行（「。」「、」の後で改行した行は除く）
  P8 行頭の禁則（、。）」ー など）
  P9 1 行が横に長すぎる（全角で数える。本文 BODY_MAX・冒頭の文 LEAD_MAX・表のセル CELL_MAX・題 TITLE_MAX）
  P10 必ず改行する字（BREAK_ALWAYS）の後で改行していない（題と下の帯の注記は見ない）
  P11 箇条書き・本文・冒頭の文・表の文の升が「。」で終わっていない（ending_issues。文の中身だけで見る）

  uv run python tools/line_breaks.py DECK.pptx DECK.pdf     # 1 つのデッキを見る（行ごとに出す）
"""
from __future__ import annotations

import collections
import functools
import re
import sys
import unicodedata
import pdf_guard

# 1 行の字数の上限（全角で数える。半角は 0.5）。読みやすさの目安:
# 本文（冒頭の文・箇条書き）は 1 行 45 字まで（日本語の横書きで読みやすいとされる 1 行 20〜40 字台の上の端。
# スライドは画面に映して読むので上の端に置き、40 字にするとスライドの右の半分が空く）。
# 表のセルは隣の列と目で行き来するので 30 字、題は 1 目で読める 32 字（越えるときは 2 行に分ける）
BODY_MAX, CELL_MAX, TITLE_MAX = 45, 30, 32
# 冒頭の文（図・表の上の 2〜4 文の要約）は 55 字まで。45 字にすると 1 行増え、その分だけ図・表の場所が減って
# 大日程（フェーズ 10・里程標 14）が下の帯に届いた（74 字 → 55 字。行の数は 2〜3 行のまま）
LEAD_MAX = 55
SHORT_LAST = 3                                    # 最後の行がこの字数以下なら P7
LINE_START_NG = set("、。，．,.）)」』】〕〉》］]｝}ー・！？!?：；:;ぁぃぅぇぉっゃゅょゎァィゥェォッャュョヮヵヶ々〻")
PUNCT = set("、。，．,.・：；:;！？!?「」『』（）()【】〔〕［］[]　 ー…‥")
PARTICLES = set("をにがはでとのへもやか")
SKIP_NAMES = ("フッタ", "ページ", "アイコン", "章の番号")   # 1 行の決まった札（字数・改行を見ない）


@functools.lru_cache(maxsize=1)
def _parser():
    import budoux
    return budoux.load_default_japanese_parser()


def phrases(text: str) -> list[str]:
    """文節（budoux）。英数の語（ID・数と単位）は 1 つの塊のまま。"""
    if not text:
        return []
    return _parser().parse(text)


AFTER_OK = set("、。，．,・：:；;")   # この字の後は折ってよい


@functools.lru_cache(maxsize=20000)
def boundaries(text: str) -> frozenset[int]:
    """改行してよい位置（文字の添字。その字の前で折る）: 文節の区切り（unit の切れ目）と、句読点・「・」の後。
    空白は区切りにしない（「15 分」「RFP を」の空白で折ると、数と単位・語と助詞が分かれる）。英語の語の間の空白だけは折ってよい。"""
    out, i = set(), 0
    for u in raw_units(text):
        i += len(u)
        out.add(i)
    for k, ch in enumerate(text):
        nxt = text[k + 1] if k + 1 < len(text) else ""
        if ch in ":：.．,，" and k and text[k - 1].isdigit() and nxt.isdigit():   # 時刻（09:00）と数（1,000）の途中
            out.discard(k + 1)
            continue
        if ch in AFTER_OK or (ch == " " and nxt[:1].isascii() and nxt[:1].isalpha() and k and text[k - 1].isascii() and text[k - 1].isalpha()):
            out.add(k + 1)
    return frozenset(out)


BREAK_ALWAYS = "。"   # この字の後では必ず改行する。ここに無い「、」は、1 行に入らないときの改行の位置にする
OPEN_BR = "（(「『【〔［[“"
CLOSE_BR = "）)」』】〕］]”"


def sentence_parts(text: str, seps: str = "、。") -> list[str]:
    """seps（既定「。」「、」）の後で分ける（改行の決まり。オーナー指摘 131）。括弧の中は分けない。直後の閉じ括弧・句読点と空白は
    前の行に付ける。つなぐと元の文に戻る。"""
    out, depth, start, i, n = [], 0, 0, 0, len(text)
    while i < n:
        ch = text[i]
        if ch in OPEN_BR:
            depth += 1
        elif ch in CLOSE_BR:
            depth = max(0, depth - 1)
        elif ch in seps and not depth:
            j = i + 1
            while j < n and text[j] in CLOSE_BR + "、。！？!?":
                j += 1
            while j < n and text[j] in " 　":
                j += 1
            if j < n:
                out.append(text[start:j])
                start = i = j
                continue
        i += 1
    out.append(text[start:])
    return out


# ---------------------------------------------------------------- 文末（オーナー指摘 131:「。で終わるに揃えたい」）
ENDED = ("。", "．", "！", "？", "!", "?", "：", ":", "…")
# 用言の終わり（「つ」は「1 つ」、「い」は「扱い」「支払い」と紛れるので、語を並べる）
YOGEN_END = re.compile(r"(?:[るうくぐすぬぶむた]|ない|しい|多い|少ない|高い|低い|長い|短い|良い|よい|です|である|[んい]だ|持つ|立つ|待つ|打つ|保つ)$")
SENTENCE_MIN = 12   # 用言で終わっても、これより短い升は値・状態の名前（「要件にした」「上げる」）とみなす


def _outside_brackets(t: str) -> str:
    out, depth = [], 0
    for ch in t:
        if ch in OPEN_BR:
            depth += 1
        elif ch in CLOSE_BR:
            depth = max(0, depth - 1)
        elif not depth:
            out.append(ch)
    return "".join(out)


def _ended(t: str) -> bool:
    return t.rstrip(CLOSE_BR).endswith(ENDED)


def end_maru(text) -> str:
    """箇条書き・本文・冒頭の文: 「。」で終える（空・「—」はそのまま）。"""
    t = str(text).rstrip()
    if not t or t in ("—", "-") or _ended(t):
        return t
    return t + "。"


def is_sentence(text) -> bool:
    """語句でなく文か: 括弧の外に「。」があるか、（末尾の括弧書きを除いて）用言で終わる SENTENCE_MIN 字以上。"""
    t = str(text).strip()
    if "。" in _outside_brackets(t):
        return True
    core = t
    while True:
        cut = re.sub(r"\s*[（(][^（()）]*[）)]$", "", core)
        if cut == core:
            break
        core = cut
    return len(t) >= SENTENCE_MIN and bool(YOGEN_END.search(core))


def maru_if_sentence(text) -> str:
    """表の升: 文なら「。」で終える。"""
    t = str(text)
    return "\n".join(end_maru(x) if is_sentence(x) else x for x in t.split("\n"))


def zen(s: str) -> float:
    """全角で数えた字数（半角は 0.5。空白は字に数えない）。"""
    return sum(0.0 if c in " \t" else 1.0 if unicodedata.east_asian_width(c) in ("W", "F", "A") else 0.5 for c in s)


def _kind(ch: str) -> str:
    if not ch:
        return ""
    o = ord(ch)
    if 0x30A0 <= o <= 0x30FF or ch == "ー":
        return "kata"
    if 0x3040 <= o <= 0x309F:
        return "hira"
    if 0x4E00 <= o <= 0x9FFF or ch in "々〆":
        return "kanji"
    if ch.isascii() and (ch.isalnum() or ch in "-_./%"):
        return "ascii"
    if unicodedata.category(ch) == "Nd":
        return "ascii"
    return "other"


BRACKET_MAX = 12   # これ以下の字数の括弧は、1 つの塊として折らない


def _bracket_at(text: str, b: int) -> tuple[int, int] | None:
    """b を含む括弧（「」（）『』）の始めと終わりの添字。"""
    for o, c in (("「", "」"), ("（", "）"), ("(", ")"), ("『", "』")):
        i = text.rfind(o, 0, b)
        if i < 0 or text.rfind(c, 0, b) > i:
            continue
        j = text.find(c, b)
        if j >= 0:
            return i, j
    return None


def _in_short_bracket(text: str, b: int, cap: float | None = None) -> bool:
    """b が短い括弧の中か（中身が BRACKET_MAX 字以下で、括弧ごと 1 行に入る長さ）。"""
    br = _bracket_at(text, b)
    if not br:
        return False
    i, j = br
    k = j + 1
    while k < len(text) and text[k] in LINE_START_NG:   # 閉じ括弧の後の「。」なども括弧と同じ行に要る
        k += 1
    return j - i - 1 <= BRACKET_MAX and (cap is None or zen(text[i:k]) <= cap)


def break_kind(text: str, b: int, line_cap: float) -> str | None:
    """text の b の字の前で折ったときの悪さ（None なら良い）。line_cap は 1 行に入る全角の字数（長すぎる文節は折るしかない）。"""
    if b <= 0 or b >= len(text):
        return None
    if b in boundaries(text):
        if _in_short_bracket(text, b, line_cap) and text[b - 1] not in AFTER_OK:
            return "括弧の中"
        return None
    a, c = text[b - 1], text[b]
    ka, kc = _kind(a), _kind(c)
    if ka == kc == "ascii":
        return "英数の語（ID・数と単位）の途中"
    if ka == "ascii" and kc in ("kanji", "kata") and re.match(r"[0-9]", a):
        return "数と単位の間"
    if _in_short_bracket(text, b, line_cap):
        return "括弧の中"
    if c in PARTICLES and ka in ("kanji", "kata", "ascii", "other") and not (b + 1 < len(text) and _kind(text[b + 1]) == "hira"):
        return "助詞の前"
    # 1 行に入らない長い文節は、字の種類の変わり目なら折ってよい
    i = 0
    for ph in phrases(text):
        if i <= b < i + len(ph):
            if zen(ph) > line_cap * 0.9 and ka != kc:
                return None
            break
        i += len(ph)
    if ka == kc == "kata":
        return "カタカナ語の途中"
    if ka == kc == "kanji":
        return "漢字の熟語の途中"
    return "文節の途中"


def judge(lines: list[str], kind: str, line_cap: float | None = None, text: str | None = None) -> list[tuple[str, str]]:
    """1 つの段落の描いた行（折り返しの順）を見る。kind: body / cell / title / lead / note（下の帯の注記・構成図の凡例）。
    title と note は P10 を見ない。text: 段落の元の文（空白を含む。無ければ行をつなぐ）。
    返す: [(記号, 文)]。1 行 1 字の縦書き（畳んだ列の名前など）は見ない。"""
    out = []
    lines = [ln.strip() for ln in lines if ln.strip()]
    if not lines or (len(lines) > 1 and all(len(ln) == 1 for ln in lines)):
        return out
    text = (text if text is not None else "".join(lines)).replace("\v", "")
    # 描いた行の切れ目を、元の文の添字に直す（空白は行の端で消えるので、空白を飛ばして数える）
    cuts, k, i = [], 0, 0
    for ln in lines[:-1]:
        n = len(re.sub(r"\s+", "", ln))
        while n and i < len(text):
            if not text[i].isspace():
                n -= 1
            i += 1
        cuts.append(i)
    cap = line_cap or max(zen(ln) for ln in lines)
    lim = {"cell": CELL_MAX, "title": TITLE_MAX, "lead": LEAD_MAX}.get(kind, BODY_MAX)
    for k, ln in enumerate(lines):
        if k:
            b = cuts[k - 1]
            if b not in boundaries(text):   # 区切りは空白の前にある（「で」「 1 本」）。空白の後で見るのは区切りでないときだけ
                while b < len(text) and text[b].isspace():
                    b += 1
            o = cuts[k - 1]   # 英語の語の間の空白で折るのはよい（「OpenID ⏎Connect」）
            sp = (o < len(text) and text[o].isspace()) or (o and text[o - 1].isspace())
            words = re.search(r"[A-Za-z]\s*$", text[:o]) and re.match(r"\s*[A-Za-z]", text[o:])
            why = None if (sp and words) else break_kind(text, b, cap)
            if why:
                out.append(("P6", f"{why}で改行: 「{lines[k - 1][-8:]}⏎{ln[:8]}」"))
            if ln[0] in LINE_START_NG:
                out.append(("P8", f"行頭に「{ln[0]}」: 「{lines[k - 1][-6:]}⏎{ln[:8]}」"))
        if zen(ln) > lim:
            out.append(("P9", f"1 行が横に長い（全角 {zen(ln):.0f} 字 > {lim}）: 「{ln[:14]}…{ln[-6:]}」"))
    if len(lines) >= 2 and not lines[-2].rstrip(CLOSE_BR).endswith(("、", "。")):   # 決まりの改行の後は短くてよい
        last = lines[-1]
        if all(ch in PUNCT for ch in last):
            out.append(("P7", f"句読点だけの行: 「{lines[-2][-8:]}⏎{last}」"))
        elif len(last) <= 1 or (len(last) <= SHORT_LAST and re.fullmatch(r"[ぁ-ゖー、。）」』]+", last)):
            # 語の切れ端（1 字・送り仮名や助詞だけ）。「会議」「定例」のように 1 つの語が最後の行に来るのはよい
            out.append(("P7", f"最後の行が {len(last)} 字だけ: 「{lines[-2][-8:]}⏎{last}」"))
    if kind not in ("title", "note"):   # P10: 段落の全体で、必ず改行する所（括弧の外）が行の終わりになっているか
        bare = lambda x: re.sub(r"\s", "", x)  # noqa: E731
        ends, n = set(), 0
        for ln in lines:
            n += len(bare(ln))
            ends.add(n)
        parts, n = sentence_parts(bare("".join(lines)), BREAK_ALWAYS), 0
        for a, b in zip(parts, parts[1:]):
            n += len(a)
            if n not in ends:
                out.append(("P10", f"句読点の後で改行していない: 「{a[-8:]}▲{b[:8]}」"))
    return out


URL_TOKEN = re.compile(r"https?://[!-(*-~]+")   # 半角の字だけ（空白を置かずに続く日本語は URL に入れない）。")" の手前で終わる
_URL_CUT = re.compile(r"https?://[^/]*/?|[^/]*/|[^/]+$")   # URL を折ってよいのは「/」の後だけ
_BEFORE_URL = re.compile(r"[（(「『【〔［\[]+$")   # URL の直前の開き括弧も、URL の行に付ける（行の終わりに開き括弧を残さない）
_AFTER_URL = re.compile(r"[ 　]*[。、）)」』】〕］\]]*[ 　]*")   # URL の直後の空白・句読点・閉じ括弧は、URL の行に付ける


def wrap_keeping_urls(text: str, per: float, wfn=None, key: str | None = None, cut: bool = True) -> list[str]:
    """wrap と同じ決めで行にする。URL は 1 行に入れば割らず、入らないときだけ「/」の後で折る（「https:」の後で割ると、写しても開けない）。
    cut=False なら、入らなくても割らずに自分の行に置く。wfn・key は wrap と同じ（字の幅の関数。既定は全角で数える zen）。
    行をつなぐと元の文に戻る。"""
    if not URL_TOKEN.search(text):
        return wrap(text, per, wfn, key)
    size = wfn or zen
    lines: list[str] = []

    def add(pieces: list[str]) -> None:
        for k, x in enumerate(pieces):   # 前の行に続けられるのは先頭の 1 つだけ（後ろは自分の行の切り方を変えない）
            if not k and lines and not lines[-1].rstrip().endswith("。") and size(lines[-1] + x.rstrip()) <= per:
                lines[-1] += x
            else:
                lines.append(x)

    at = 0
    for m in [*URL_TOKEN.finditer(text), None]:
        seg = text[at:m.start() if m else len(text)]
        head = got.group() if m and (got := _BEFORE_URL.search(seg)) else ""
        seg = seg[:len(seg) - len(head)]
        if seg:
            add(wrap(seg, per, wfn, key))
        if m:
            tail = _AFTER_URL.match(text, m.end()).group()
            toks = _URL_CUT.findall(m.group()) if cut and size(m.group()) > per else [m.group()]   # URL だけで入れば割らない（検査と同じ決め）
            toks[-1] += tail   # 後ろの括弧・句読点は URL の行に付けるので、幅を比べる前に足しておく
            parts = [head]
            for tok in toks:
                if parts[-1] != head and size((parts[-1] + tok).rstrip()) > per:
                    parts.append("")
                parts[-1] += tok
            add(parts)
            at = m.end() + len(tail)
    return lines


def _forced(text: str, at: int, per: float) -> bool:
    """text の at の折り目が、折るしかない所か: 折れない塊（語・短い括弧・URL）が 1 行 per（全角の字数）に入らない。"""
    for m in URL_TOKEN.finditer(text):
        if m.start() < at < m.end():
            return text[at - 1] == "/" and zen(m.group()) > per
    i = 0
    for grp in units(text):
        word = "".join(grp)
        if i < at < i + len(word):
            return zen(word.rstrip()) > per
        i += len(word)
    return False


def cell_breaks(text, per: float | None = None, names: frozenset[str] = frozenset()) -> tuple[list[str], list[str]]:
    """表の升などの、改行を入れた文を見る: (語の途中の改行, 「。」の後で改行していない所)。見方はスライドの P6・P10 と同じ。
    per（その升の 1 行の全角の字数）を渡すと、1 行に入らない語を折った所は知らせない（書いた人には直せない）。
    names（空白を除いた名前の集まり）を渡すと、名前を 1 行に 1 つずつ並べた升として、名前の切れ目を文の終わりとみなす。"""
    lines = [x.strip() for x in str(text).split("\n")]
    ends, n = set(), 0
    for ln in lines:
        n += len(re.sub(r"\s", "", ln))
        ends.add(n)
    missing, n = [], 0
    bare, depth, extra = re.sub(r"\s", "", "".join(lines)), 0, 0
    for ch in bare:   # 括弧の途中から始まる升（分けた続きの行）は、開き括弧を補って括弧の中とみなす
        if ch in OPEN_BR:
            depth += 1
        elif ch in CLOSE_BR:
            depth, extra = (depth - 1, extra) if depth else (0, extra + 1)
    parts = sentence_parts("（" * extra + bare, BREAK_ALWAYS)   # 括弧は行をまたぐので、升の全体で数える
    parts[0] = parts[0][extra:]
    for a, b in zip(parts, parts[1:]):
        n += len(a)
        if n not in ends:
            missing.append(f"「{a[-8:]}▲{b[:8]}」")
    segments, cur = [], []
    tight = lambda x: re.sub(r"\s", "", x)  # noqa: E731
    for ln in lines:   # 折り返しは「。」で終わる行までが 1 つの文。箇条の印（・ ※）で始まる文は、次の印の行の前まで（文の途中の「・」は分けない）
        if cur and (cur[0].startswith(("・", "※ ")) and ln.startswith(("・", "※ ")) or tight("".join(cur)) in names or tight(ln) in names):
            segments.append(cur)
            cur = []
        cur.append(ln)
        if ln.rstrip(CLOSE_BR).endswith("。"):
            segments.append(cur)
            cur = []
    # URL の端の折り目は知らせない（URL は 1 つの塊。後ろの閉じ括弧・句読点は URL の行に付く）。下でつなぐと空白が落ちて
    # URL と後ろの語の切れ目が分からなくなるので、位置は元の文で数える（空白を除いた字の数）
    whole = str(text).replace("\n", "")
    edges = {len(re.sub(r"\s", "", whole[:x])) for m in URL_TOKEN.finditer(whole)
             for x in (m.start(), m.end() + len(_AFTER_URL.match(whole, m.end()).group()))}
    mid, base = [], 0
    for seg in segments + [cur]:
        joined, at = "".join(seg), 0
        cap = max((zen(x) for x in seg), default=0)
        for a, b in zip(seg, seg[1:]):
            at += len(a)
            base += len(re.sub(r"\s", "", a))
            if base in edges:
                continue
            if not a or not b or (re.search(r"[A-Za-z]$", a) and re.match(r"[A-Za-z]", b)):   # 英語の語の間の空白で折るのはよい
                continue
            if per and _forced(joined, at, per):
                continue
            if why := break_kind(joined, at, cap):
                mid.append(f"{why}で改行: 「{a[-8:]}⏎{b[:8]}」")
        base += len(re.sub(r"\s", "", seg[-1])) if seg else 0
    return mid, missing


# ---------------------------------------------------------------- 文節で折る（render_slides が改行の位置を決めるのに使う）
@functools.lru_cache(maxsize=20000)
def raw_units(text: str) -> tuple[str, ...]:
    """途中で折らない塊（文節。英数の語・数と単位はつなぐ。行頭に来てはいけない字は前の塊に付ける。
    英語の語の間の空白・句読点・「・」・「:」の後では分ける）。"""
    out: list[str] = []
    for ph in phrases(text):
        if out and (ph[0] in LINE_START_NG or (_kind(out[-1][-1]) == "ascii" and _kind(ph[0]) == "ascii")
                    or out[-1][-1] in "（(「『【〔［[“"
                    or (re.search(r"\d\s*$", out[-1]) and re.match(r"\s*[^\x00-\x7f、。・（「]", ph))):   # 数と単位はつなぐ
            out[-1] += ph
        else:
            out.append(ph)
    split: list[str] = []
    for u in out:
        split += [x for x in re.split(r"(?<=[A-Za-z] )(?=[A-Za-z])|(?<=[、。，．,・：:；;])(?<!\d[，．,：:](?=\d))(?=\s*[^、。，．,・：:；;）)」』】ー])", u) if x]
    return tuple(split)


@functools.lru_cache(maxsize=20000)
def units(text: str) -> tuple[tuple[str, ...], ...]:
    """折るときの塊: raw_units に加え、短い括弧（中身 BRACKET_MAX 字以下）を 1 つにまとめる。各塊は raw_units の並び
    （1 行に入らない括弧は、元の塊に戻して折る）。"""
    raw = raw_units(text)
    merged: list[list[str]] = []
    pos, open_at, close_ch = 0, None, None
    for u in raw:
        if open_at is not None:
            merged[open_at].append(u)
            if close_ch in u:
                open_at = None
            pos += len(u)
            continue
        merged.append([u])
        m = re.search(r"[（(「『][^）)」』]*$", u)
        if m:
            close_ch = {"（": "）", "(": ")", "「": "」", "『": "』"}[u[m.start()]]
            j = text.find(close_ch, pos + m.start())
            if 0 < j - (pos + m.start()) <= BRACKET_MAX + 1:
                open_at = len(merged) - 1
        pos += len(u)
    return tuple(tuple(x) for x in merged)


FIGURE_RE = re.compile(r"(?<!\d)(?:\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?|\d{1,2}:\d{2}|\d{1,3}(?:,\d{3})+)(?!\d)")   # 途中で折らない日付・時刻・金額
_FIGURE_UNIT = re.compile(r"[（(「『【〔［\[]*" + FIGURE_RE.pattern + r"(?P<yen> ?円|（千円[^（）]*）)?[）)」』】〕］\]、。，．・]*")   # 前後の括弧・句読点・「円」「（千円）」も付けて動かす


_WHOLE_BRACKET = re.compile(rf"[（(「『【〔［\[][^（(「『【〔［\[）)」』】〕］\]]{{1,{BRACKET_MAX}}}[）)」』】〕］\][{re.escape(''.join(LINE_START_NG))}]*")


def _split_long(piece: str, per: float, wfn) -> list[str]:
    """1 行に入らない塊を、字の種類の変わり目（助詞の前・数と単位の間は除く）で分ける。それでも入らない部分は、
    字の数をそろえて分ける（「スマートフォ / ン」でなく「スマート / フォン」。次の行の頭に「ー」「）」を置かない）。
    英数だけの塊（ID・URL）は分けない（描き手が「-」「/」の後などで折る。行の数の見積もりは呼ぶ側が幅から数える）。"""
    if all(_kind(c) == "ascii" or c == " " for c in piece.strip()):
        return [piece]

    def ok_cut(t: str, m: int) -> bool:
        return (_kind(t[m - 1]) != _kind(t[m]) and t[m] not in PARTICLES and t[m] not in LINE_START_NG
                and not re.search(r"\d\s*$", t[:m]) and t[m - 1] not in "（(「『【〔［[")

    out, cur = [], ""
    one = _FIGURE_UNIT.search(piece)
    if one:   # 日付・時刻・金額の前後で分け、途中では分けない（「2027-1 / 2-25」「100, / 389」にしない）
        end = one.start("yen") if one.group("yen") and wfn(one.group(0).strip()) > per else one.end()   # 入らなければ「円」の前で折る
        return [
            *(_split_long(piece[:one.start()], per, wfn) if one.start() else []), piece[one.start():end],
            *(_split_long(piece[end:], per, wfn) if end < len(piece) else [])]
    for br in _WHOLE_BRACKET.finditer(piece):   # 1 行に入る短い括弧は前後で分け、中の語を割らない（「回収（リコー／ル）が」にしない）
        if br.group() != piece and wfn(br.group()) <= per:
            return [*(_split_long(piece[:br.start()], per, wfn) if br.start() else []), br.group(),
                    *(_split_long(piece[br.end():], per, wfn) if br.end() < len(piece) else [])]
    for ch in piece:   # 字の種類の変わり目で詰める
        if cur and wfn(cur + ch) > per:
            j = max((m for m in range(1, len(cur)) if ok_cut(cur, m)), default=0)
            if j >= 2 or (j and wfn(cur[:j]) > per * 0.5):
                out.append(cur[:j])
                cur = cur[j:]
        cur += ch
    if cur:
        out.append(cur)
    res: list[str] = []
    for part in out:   # まだ 1 行に入らない部分は字の数をそろえて分ける
        if wfn(part) <= per or len(part) < 2:
            res.append(part)
            continue
        n = max(2, -(-int(wfn(part) * 100) // int(per * 100)))
        while True:
            size = -(-len(part) // n)
            chunks, k = [], 0
            while k < len(part):
                e = min(len(part), k + size)
                while e < len(part) and part[e] in LINE_START_NG and e - k > 1:
                    e -= 1
                chunks.append(part[k:e])
                k = e
            if all(wfn(c) <= per for c in chunks) or n >= len(part):
                break
            n += 1
        res += chunks
    return res


def _greedy(pieces: list[str], limit: float, wfn) -> list[str]:
    """行に詰める。空白は落とさず前の行の末尾に付ける（行をつなぐと元の文に戻る。幅は末尾の空白を除いて測る）。"""
    lines, cur = [], ""
    for p in pieces:
        if cur.strip() and p.strip() and wfn((cur + p).rstrip()) > limit:
            lead = p[: len(p) - len(p.lstrip())]
            lines.append(cur + lead)
            cur = p.lstrip()
        else:
            cur += p
    if cur or not lines:
        lines.append(cur)
    return lines


@functools.lru_cache(maxsize=20000)
def _wrap(text: str, per: float, wkey: str) -> tuple[str, ...]:
    wfn = _WFN[wkey]
    pieces: list[str] = []
    for grp in units(text):
        u = "".join(grp)
        if wfn(u.rstrip()) <= per:
            pieces.append(u)
            continue
        for r in grp:   # 1 行に入らない括弧は元の塊に戻し、それでも入らない塊だけを分ける
            pieces += _split_long(r, per, wfn) if wfn(r.rstrip()) > per else [r]
    lines = _greedy(pieces, per, wfn)
    if len(lines) < 2:
        return tuple(lines)
    # 行の長さをならす（最後の行だけが短く残らないように）。行の数は変えない
    total = wfn(text.strip())
    lo = total / len(lines)
    step = max(per / 40, 0.25)
    t = lo
    while t < per:
        cand = _greedy(pieces, t, wfn)
        if len(cand) == len(lines) and all(wfn(c.rstrip()) <= per for c in cand):
            return tuple(cand)
        t += step
    return tuple(lines)


_WFN: dict = {"zen": zen}


def forget() -> None:
    """折った結果の覚えを捨てる。幅の関数が外の表（ID の呼び名など）を読むので、表が変わったら呼ぶ（tools/diagrams.py の set_people）。"""
    _wrap.cache_clear()


def wrap(text: str, per: float, wfn=None, key: str | None = None, breaks: str | None = None) -> list[str]:
    """text（1 段落）を行にする。「。」「、」の後で改行し（sentence_parts）、その 1 つ分が 1 行 per（wfn の単位）に
    入らないときだけ文節の区切りで折る（行の長さはならす）。
    wfn: 字の幅の関数（既定は全角で数える zen）。key: wfn の名前（結果を覚えておくため）。
    breaks: 必ず改行する字（既定 BREAK_ALWAYS）。"" は必ずの改行をしない（下の帯の注記。題と同じく決まりの外）。"""
    if wfn is not None:
        key = key or getattr(wfn, "__name__", "w")
        _WFN.setdefault(key, wfn)
    else:
        key = "zen"
    if not str(text).strip():
        return [str(text)]
    br = BREAK_ALWAYS if breaks is None else breaks
    if not br:   # 決まりの外（題・下の帯の注記）: 文節の区切りだけで折る
        return list(_wrap(str(text), round(float(per), 3), key))
    out: list[str] = []
    for part in sentence_parts(str(text), br):
        out += _pack(part, round(float(per), 3), key)
    return out


SPLIT_KINDS = ("カタカナ語の途中", "漢字の熟語の途中", "文節の途中", "助詞の前", "数と単位の間")   # break_kind のうち、日本語の語を割る物
HEAD_PUNCT = "、。，．）)」』】〕］"   # 行の頭に置かない句読点と閉じ括弧
LATIN_TOKEN = re.compile(r"[0-9A-Za-z０-９Ａ-Ｚａ-ｚ]+(?:[-_./%,:+&][0-9A-Za-z０-９Ａ-Ｚａ-ｚ]+)*%?")   # 英数の語・ID・数（中では折らない）


def _folds(text: str, lines: list[str]):
    """text を lines に折った所（次の行が text の何字目から始まるか）と、次の行。"""
    at = 0
    for line, after in zip(lines, lines[1:]):
        for ch in line:   # 折った所の空白は行から落ちるので、字を拾って位置を出す
            if not ch.isspace():
                at = text.find(ch, at) + 1
        yield at, after


def _cut_at(text: str, spans: list[tuple[int, int]], at: int) -> list[tuple[int, int]]:
    """at の字の前で折ると割れる英数の語・ID・数。「_」の後は物理名を折る所なので数えない（ER 図の名前）。"""
    return [] if text[at - 1:at] == "_" else [(a, b) for a, b in spans if a < at < b]


def _token_cuts(text: str, lines: list[str]) -> collections.Counter:
    """lines の折り目が中に入る英数の語・ID・数（text の中の位置）。"""
    spans = [m.span() for m in LATIN_TOKEN.finditer(text)]
    return collections.Counter(s for at, _ in _folds(text, lines) for s in _cut_at(text, spans, at))


def _bad_folds(text: str, lines: list[str], line_cap: float) -> float:
    """text を lines に折った所のうち、語の途中（日本語と英数）と、句読点が行の頭に来る所の数。閉じ括弧の後の助詞が行の頭に
    来る所は、語を割るよりは良いので半分に数える。line_cap は 1 行に入る全角の字数。"""
    n, tokens = 0.0, [m.span() for m in LATIN_TOKEN.finditer(text)]
    for at, after in _folds(text, lines):
        if after[:1] and after[0] in HEAD_PUNCT:
            n += 1
        elif _cut_at(text, tokens, at):
            n += 1
        elif 0 < at < len(text) and not text[at - 1].isspace() and not text[at].isspace():
            a, c = _kind(text[at - 1]), _kind(text[at])
            if not {a, c} & {"kanji", "kata", "hira"}:
                continue
            kind = break_kind(text, at, line_cap)
            if kind == "助詞の前" and text[at - 1] in CLOSE_BR:
                n += 0.5
            elif kind in SPLIT_KINDS or (kind == "括弧の中" and a == c and a in ("kanji", "kata") and at not in boundaries(text)):
                n += 1
    return n


def mend(text: str, lines: list[str], per: float, wfn=None, key: str | None = None) -> list[str]:
    """字の幅だけで折った結果 lines に、語の途中の折れ（か行の頭の句読点）があれば、wrap（文節の区切り）で折り直す。
    無ければ lines をそのまま返す（図の折り方を、直す所の外では変えない）。折り直しで減らないとき・割れていなかった英数の
    語・ID・数を割るとき・幅を超える行が出るとき・budoux が無いときも lines のまま。per・wfn・key は wrap と同じ。"""
    if len(lines) < 2:
        return lines
    size = wfn or zen
    cap = per / size("あ")
    try:
        bad = _bad_folds(text, lines, cap)
        if not bad:
            return lines
        new = [x.strip() for x in wrap(text, per, wfn, key, breaks="")]
        new = [x for x in new if x]
        if any(size(x) > per for x in new) or _bad_folds(text, new, cap) >= bad or _token_cuts(text, new) - _token_cuts(text, lines):
            return lines
    except ImportError:
        return lines
    return new


def _pack(part: str, per: float, key: str) -> list[str]:
    """必ず改行する字で分けた 1 つ分を行にする: 1 行に入ればそのまま。入らなければ「、」の後を改行の位置にして詰め、
    「、」の間がまだ 1 行に入らないときだけ文節の区切りで折る。そうすると文節だけで折るより行が増える場合は、
    文節だけで折る（行が増えると、表や箱からあふれる）。"""
    wfn = _WFN[key]
    if wfn(part.rstrip()) <= per:
        return [part]
    lines = _greedy(sentence_parts(part, "、"), per, wfn)
    out = [x for ln in lines for x in _wrap(ln, per, key)]
    plain = _wrap(part, per, key)
    return out if len(out) <= len(plain) else list(plain)


# ---------------------------------------------------------------- 描いた結果（PDF）から図形ごとの行を取り出す
def _norm(s: str) -> str:
    return re.sub(r"\s+", "", s)


def _pdf_lines(page) -> list[dict]:
    out = []
    for b in page.get_text("dict")["blocks"]:
        for ln in b.get("lines", []):
            t = "".join(s["text"] for s in ln["spans"])
            if not t.strip():
                continue
            x0, y0, x1, y1 = ln["bbox"]
            out.append({"t": t, "x0": x0, "y0": y0, "x1": x1, "y1": y1, "cx": (x0 + x1) / 2, "cy": (y0 + y1) / 2,
                        "size": ln["spans"][0]["size"], "used": False})
    return out


def _paras(tf) -> list[str]:
    """段落の文。段落の中の改行（<a:br/>。render_slides が文節で折った位置）は段落の中の行の切れ目として見るので、文から除く。"""
    return [p.text.replace("\v", "") for p in tf.paragraphs]


def _split_lines(lines: list[dict], paras: list[str]) -> list[list[str]] | None:
    """図形の行（読む順）を段落に分ける。文が合わなければ None。"""
    out, i = [], 0
    for p in paras:
        want = _norm(p)
        if not want:
            continue
        got, acc = [], ""
        while i < len(lines) and len(acc) < len(want):
            acc += _norm(lines[i]["t"])
            got.append(lines[i]["t"].strip())
            i += 1
        if acc != want:
            return None
        out.append(got)
    return out


def _merge_rows(lines: list[dict]) -> list[dict]:
    """同じ高さの行の断片をつなぐ（読む順に並べる）。"""
    lines = sorted(lines, key=lambda l: (round(l["cy"] / 2), l["x0"]))
    out: list[dict] = []
    for l in lines:
        if out and abs(out[-1]["cy"] - l["cy"]) < l["size"] * 0.4 and l["x0"] >= out[-1]["x1"] - 2:
            out[-1] = {**out[-1], "t": out[-1]["t"] + l["t"], "x1": l["x1"]}
        else:
            out.append(dict(l))
    return out


def _inside(l, x, y, w, h, pad=3.0) -> bool:
    return x - pad <= l["cx"] <= x + w + pad and y - pad <= l["cy"] <= y + h + pad


def slide_texts(slide, page) -> list[dict]:
    """[{shape, kind, paras: [[行, …], …], cap}]（文が合わない図形は返さない）。"""
    from pptx.util import Emu
    pl = _pdf_lines(page)
    pt = lambda v: Emu(v).pt  # noqa: E731
    shapes = []
    for sh in slide.shapes:
        if None in (sh.left, sh.top, sh.width, sh.height) or sh.name.startswith(SKIP_NAMES):
            continue
        if sh.has_text_frame and sh.text_frame.text.strip():
            ph = sh.is_placeholder and sh.placeholder_format.idx == 0
            kind = "title" if ph else "lead" if sh.name == "冒頭の文" else "note" if sh.name in ("詳細と注記", "凡例") else "body"
            shapes.append({"shape": sh.name, "kind": kind, "box": (pt(sh.left), pt(sh.top), pt(sh.width), pt(sh.height)),
                           "paras": _paras(sh.text_frame), "cap": None})
        elif getattr(sh, "has_table", False) and sh.has_table:
            t = sh.table
            x = pt(sh.left)
            for j, col in enumerate(t.columns):
                cw = pt(col.width)
                cells = [_paras(t.cell(i, j).text_frame) for i in range(len(t.rows))]
                shapes.append({"shape": f"{sh.name}（{j + 1} 列目）", "kind": "cell", "box": (x, pt(sh.top), cw, 2000),
                               "paras": [p for c in cells for p in c], "cap": None, "cells": cells})
                x += cw
    # 小さい図形から行を取る（大きい図形の中の小さい札の文を取り違えない）
    out = []
    for s in sorted(shapes, key=lambda s: s["box"][2] * min(s["box"][3], 600)):
        x, y, w, h = s["box"]
        mine = [l for l in pl if not l["used"] and _inside(l, x, y, w, h)]
        want = _norm("".join(s["paras"]))
        mine = [l for l in mine if _norm(l["t"]) and _norm(l["t"]) in want]
        rows = _merge_rows(mine)
        if s["kind"] == "cell":   # 列の中は上から読む順
            rows = sorted(rows, key=lambda l: l["cy"])
        got = _split_lines(rows, s["paras"])
        if got is None:
            continue
        for l in mine:
            l["used"] = True
        sizes = [l["size"] for l in mine] or [10.0]
        cap = (w - 10) / (sum(sizes) / len(sizes)) / 1.04   # render_slides の折り目と同じ見込み（字の幅 1.04 倍・左右の余白）
        out.append({"shape": s["shape"], "kind": s["kind"], "paras": got, "texts": [p for p in s["paras"] if _norm(p)], "cap": cap})
    return out


PROSE_NAMES = ("冒頭の文", "箇条書き", "この文書について")


def ending_issues(slide) -> list[tuple[str, str]]:
    """[(図形の名前, 文末に「。」の無い文)]。見るのは箇条書き・本文の枠・冒頭の文と、表の文の升（is_sentence）。
    表紙・目次・題・図の箱と札・下の帯の注記は見ない。見出しだけの段落（太字だけの段落）も見ない。"""
    out = []
    if slide.slide_layout.name in ("表紙", "目次"):
        return out
    for sh in slide.shapes:
        if getattr(sh, "has_table", False) and sh.has_table:
            for row in list(sh.table.rows)[1:]:
                for cell in row.cells:
                    for p in cell.text_frame.paragraphs:
                        t = p.text.replace("\v", "").strip()
                        if t and is_sentence(t) and not _ended(t):
                            out.append((sh.name, t))
        elif sh.has_text_frame and (sh.name in PROSE_NAMES or (sh.is_placeholder and sh.placeholder_format.idx != 0)):
            for p in sh.text_frame.paragraphs:
                if not p.text.strip() or all(r.font.bold for r in p.runs if r.text.strip()):
                    continue
                main = max((r.font.size or 0 for r in p.runs), default=0)   # 後ろに付けた小さな字の根拠は、文末に数えない
                t = "".join(r.text for r in p.runs if (r.font.size or 0) >= main).strip()
                if not t:
                    continue
                if not _ended(t) and not _ended(re.sub(r"\s*[（(][^（()）]*[）)]$", "", t)):   # 後ろに付けた根拠の ID は除く
                    out.append((sh.name, t))
    return out


@pdf_guard.guard()
def check_deck(pptx_path, pdf_path) -> tuple[list[dict], dict]:
    """[{slide, shape, code, msg}] と数（図形・合わなかった図形）。"""
    import pymupdf as fitz
    from pptx import Presentation
    prs = Presentation(str(pptx_path))
    doc = fitz.open(str(pdf_path))
    issues, stats = [], {"shapes": 0, "slides": 0}
    for i, slide in enumerate(prs.slides):
        if i >= doc.page_count:
            break
        stats["slides"] += 1
        for name, t in ending_issues(slide):
            issues.append({"slide": i + 1, "shape": name, "code": "P11", "msg": f"文末に「。」が無い: 「…{t[-16:]}」"})
        for s in slide_texts(slide, doc[i]):
            stats["shapes"] += 1
            for para, text in zip(s["paras"], s["texts"]):
                for code, msg in judge(para, s["kind"], s["cap"], text):
                    issues.append({"slide": i + 1, "shape": s["shape"], "code": code, "msg": msg})
    return issues, stats


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        print(__doc__)
        return 2
    issues, st = check_deck(argv[0], argv[1])
    for it in issues:
        print(f"{it['code']} スライド {it['slide']}「{it['shape']}」: {it['msg']}")
    from collections import Counter
    c = Counter(it["code"] for it in issues)
    print(f"line_breaks: {st['slides']} 枚・図形 {st['shapes']}・" + "・".join(f"{k} {c[k]}" for k in ("P6", "P7", "P8", "P9", "P10", "P11")))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
