"""money — 文の中の金額を、書き方によらず円の数にする（客先向けと公開の文書に単金・見積を出さない検査が使う。backlog 493）。

読む書き方: 桁区切り（コンマ・空白）・全角・万円・千円・百万円・億円・「160 万」（円が無い）・「160 万 5,000 円」・漢数字（百六十万円・
一六〇万円）・範囲（150〜160 万円の 150 にも同じ単位を当てる）・¥。金額でない数（160 万件・3 万行）は読まない。
読めないもの: 見出しにだけ単位を書いた表（「単価（千円）」の列の 1,600）。
"""
from __future__ import annotations

import html
import re
import unicodedata
from fractions import Fraction

_UNITS = {"億": 10 ** 8, "千万": 10 ** 7, "百万": 10 ** 6, "十万": 10 ** 5, "万": 10 ** 4, "千": 10 ** 3, "百": 100}
_DIGIT = {**{c: i for i, c in enumerate("〇一二三四五六七八九")}, "零": 0, "壱": 1, "弐": 2, "参": 3}
_SMALL = {"十": 10, "拾": 10, "百": 100, "千": 1000}
_ARAB = r"(?:\d{1,3}(?: ?, ?\d{3})+|\d{1,3}(?: \d{3})+|\d+)(?:\.\d+)?"
_KD = "〇零一二三四五六七八九壱弐参"
_KAN = rf"(?:[{_KD}]{{1,3}}(?:[、,][{_KD}]{{3}})+|[{_KD}十拾百千](?:[{_KD}十拾百千万億]| (?=[万億]))*)"
_UNIT = "億|千万|百万|十万|万|千|百"
_NUM = rf"(?:{_ARAB}|{_KAN})"
_SEG = rf"{_NUM} ?(?:{_UNIT})"
_START = r"(?<![\d,.数何幾" + _KD + r"十拾百千万億])"
_RE = re.compile(rf"{_START}(?P<yen>¥ ?)?(?P<body>(?:{_SEG} ?)*(?:{_SEG}|{_NUM})) ?(?P<en>円|yen|JPY)?", re.I)
_PIECE = re.compile(rf"({_NUM}) ?({_UNIT})?")
# 同じ単位を後ろにだけ書いた並び（150〜160 万円・160・130 万円）
_BEFORE = re.compile(rf"(?<![\d,.])({_ARAB}) ?(?:〜|~|-|–|—|―|−|から|、|・|/|と) ?$")
# 万・億の後ろに来て、金額でないと分かる語（円の付かない「160 万」を金額と読むかの見分け）
_COUNTER = re.compile(r" ?(?:件|行|人|名|点|個|回|品|通|枚|台|本|社|軒|機関|箇|か所|ヶ所|カ所|所|店|種|冊|頁|ページ|字|文字|語|バイト|秒|分|時間|日|月|年|"
                      r"レコード|ユーザ|アクセス|リクエスト|トランザクション|明細|伝票|受注|注文|画素|SKU|倍|歩|キロ|メートル|ID|PV)", re.I)


def flat(text: str) -> str:
    """比べる前にそろえる: 実体参照・全角・見えない字・空白の並び。"""
    t = unicodedata.normalize("NFKC", html.unescape(text)).replace("￥", "¥")
    return re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200d\u2060\ufeff\u00ad]", "", t))


def _kanji(s: str) -> int:
    s = re.sub(r"[ 、,]", "", s)
    total = part = cur = 0
    run = False          # 直前も数字（一六〇 のような並べ書き）
    for c in s:
        if c in _DIGIT:
            cur, run = (cur * 10 + _DIGIT[c]) if run else _DIGIT[c], True
            continue
        run = False
        if c in _SMALL:
            part, cur = part + (cur or 1) * _SMALL[c], 0
        else:            # 万・億
            total, part, cur = total + ((part + cur) or 1) * _UNITS[c], 0, 0
    return total + part + cur


def _arabs(s: str) -> list[Fraction]:
    """算用数字の読み。空白の桁区切りは、表の隣の欄の数が並んだだけのこともあるので、後ろだけの読みも返す。"""
    s = re.sub(r" ?, ?", ",", s)
    parts = s.split(" ")
    return [Fraction("".join(parts[i:]).replace(",", "")) for i in range(len(parts)) if i == 0 or len(parts[i].split(".")[0]) == 3]


def _readings(body: str) -> list[int]:
    """金額の読み（円）。単位が大きい順に並べば足し、並ばなければ後ろの 1 つずつ（隣の欄の数を足さない）。"""
    segs = []
    for m in _PIECE.finditer(body):
        unit = _UNITS.get(m[2] or "", 1)
        vals = _arabs(m[1]) if m[1][0].isdigit() else [Fraction(_kanji(m[1]))]
        segs.append((unit, [v * unit for v in vals]))
    if not segs:
        return []
    if len(segs) > 1 and all(a[0] > b[0] and b[1][0] < a[0] for a, b in zip(segs, segs[1:])):
        out = [sum(v[0] for _u, v in segs)]
    else:
        out = [v for _u, vals in segs for v in vals]
    return [int(v) for v in dict.fromkeys(out) if v.denominator == 1]


_MARK = re.compile(r"[円¥万億]|yen|JPY", re.I)
_BACK, _AHEAD = 64, 24      # 金額の印の前と後ろで読む字数（印の無い所は読まない。生成物の全部を読むと 1 回の検査が十数秒延びた）


def _windows(t: str) -> list[tuple[int, int]]:
    out: list[tuple[int, int]] = []
    for m in _MARK.finditer(t):
        a, b = max(0, m.start() - _BACK), m.end() + _AHEAD
        if out and a <= out[-1][1]:
            out[-1] = (out[-1][0], b)
        else:
            out.append((a, b))
    return out


def amounts(text: str, is_flat: bool = False) -> list[tuple[str, list[int]]]:
    """文の中の金額（書いてある文字, 円の読みの候補）。金額と読むのは、円か ¥ が付くものと、万・億まで書いてあって数える語の続かないもの。
    is_flat は flat を通した文字を渡すとき。"""
    t = text if is_flat else flat(text)
    return [x for a, b in _windows(t) for x in _scan(t, a, b)]


def _scan(t: str, start: int, stop: int) -> list[tuple[str, list[int]]]:
    out = []
    for m in _RE.finditer(t, start, stop):
        body, end = m["body"], m.end()
        if not (m["yen"] or m["en"]):
            last = re.search(rf"(?<=[万億]) +{_NUM}$", body)   # 「160 万 12 …」の 12 は隣の文の数。円が無ければ足さない
            if last:
                body, end = body[:last.start()], m.start("body") + last.start()
            if not re.search(r"[万億]", body) or _COUNTER.match(t[end:end + 12]):
                continue
        vals = _readings(body)
        if vals:
            out.append((t[m.start():end].strip(), vals))
        unit = re.search(rf"({_UNIT}) ?$", body)
        before = _BEFORE.search(t[max(0, m.start() - 24):m.start()])
        if before and (unit or m["en"]):
            u = _UNITS[unit[1]] if unit else 1
            more = [int(v * u) for v in _arabs(before[1]) if (v * u).denominator == 1]
            if more:
                out.append((before[0] + t[m.start():end].strip(), more))
    return out
