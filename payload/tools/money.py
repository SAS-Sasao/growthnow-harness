"""money — 文の中の数を、書き方によらず同じ値に読む（客先向けと公開の文書に単金・見積を出さない検査が使う。backlog 493）。

使う所は 2 つ（決まりは tools/estimate.py の rate_hits と public_hits）。
- 値で比べる: 桁区切り（コンマ・空白・'・_・点）・全角・漢数字・万（萬・マン）・千（K）・百万（M）・億・「160（万円）」・「単価（千円）: 1,600」・
  範囲（150〜160 万円の 150 にも同じ単位を当てる）を円にそろえる。数える物の名詞が直に続く数（160 万件）は counted で見分ける
- 通貨で見る: 円・¥・$・ドルなどの付いた数は、値が読み切れなくても currency で分かる
文書の中の番号（BR-012・第 2 章）と日付・時刻は数と読まない。「1 円未満」「千円単位」のような丸めの単位と、円滑・円安の円は通貨と読まない。
"""
from __future__ import annotations

import html
import re
import unicodedata
from dataclasses import dataclass
from fractions import Fraction

import id_shapes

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
_YEN = r"円(?! ?(?:滑|安|高(?!額)|グラフ|形|卓|筒|周|満|環|柱|熟|建て|相場|玉|陣|弧|錐|盤))"   # 通貨でない円（円滑・円安・円グラフ）を除く
_CUR = rf"{_YEN}|yen|JPY|USD|ドル|EUR|ユーロ"
_RE = re.compile(rf"{_START}(?P<pre>(?:US\$|\$|¥|€|JPY|USD|EUR) ?)?(?P<body>(?:{_SEG} ?)*(?:{_SEG}|{_NUM}))"
                 rf"(?: ?(?P<paren>\( ?(?P<pu>{_UNIT})?円[^()]{{0,8}}\))| ?(?P<cur>{_CUR}))?", re.I)
_CURRENCY = {"円": "円", "¥": "円", "YEN": "円", "JPY": "円", "$": "USD", "US$": "USD", "ドル": "USD", "€": "EUR", "ユーロ": "EUR"}
_PIECE = re.compile(rf"({_NUM}) ?({_UNIT})?")
# 同じ単位を後ろにだけ書いた並び（150〜160 万円・160・130 万円）
_BEFORE = re.compile(rf"(?<![\d,.])({_ARAB}) ?(?:〜|~|-|–|—|―|−|から|、|・|/|と) ?$")
_HEAD = re.compile(rf"\( ?({_UNIT})?円[^()]{{0,8}}\)[^\d()]{{0,12}}$")   # 単位が前の見出しにだけある（単価（千円）: 1,600）
# 数える物の名詞。人と時間（人・名・月・日・時間・分・秒・年）と台は入れない（160 万 月額・160 万 人月・160 万台 は単金）。似た書き出しの語は後ろで外す
_COUNTER = re.compile(
    r" ?(?:件(?!名)|行(?!う|い|っ)|点(?!検)|個(?!人|別)|回(?!答|線)|品(?!質)|通(?!常|信|年)|枚|本(?!人|件|契約|体|社|工程|番|業務|来)|社(?!内|外|員|長)|軒|"
    r"機関|医療機関|箇|か所|ヶ所|カ所|店(?!長)|種|冊|頁|ページ|字|文字|語|桁|つ|錠|箱|袋|ケース|包|瓶|缶|セット|ロット|パレット|"
    r"バイト|画素|ピクセル|レコード|ユーザ|アクセス|リクエスト|トランザクション|セッション|アイテム|コード|"
    r"テーブル|ファイル|段階|SKU|PV|ID|倍|(?:明細|伝票|受注|注文|出荷|在庫|問合せ|取引|データ|画面|機能|帳票|項目|案)(?= ?(?:[のをがはでにもとやへ、。,)・/]|$)))", re.I)
_PEOPLE = re.compile(r" ?(?:人(?!月|日|時|件)|名(?!目)|時間(?!外|当|単|あたり))")
# 数と読まない所: 日付・時刻・規格の番号・章の番号（文書の中の ID は id_shapes の形で外す）
_SKIP = re.compile(
    r"(?<=§)(?:-\d{1,3})+(?![\d,.]| ?[億万千百%]|円)|"      # ID の枝番
    r"(?<!\d)\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?(?![\d,円]| ?[億万千])|(?<!\d)\d{4}\.\d{1,2}\.\d{1,2}(?![\d,.])|(?<![\d,.])\d{4} ?年度?(?: ?\d{1,2} ?月)?(?: ?\d{1,2} ?日)?|"
    r"(?<![\d,.])\d{1,2} ?月 ?\d{1,2} ?日|(?<![\d,.])(?:1[0-2]|[1-9]) ?月(?!額|々|間|次|単|給|当)|(?<![\d,.])\d{1,2} ?日(?!額|当|割|給)|"
    r"(?<!\d)\d{1,2}:\d{2}(?!\d)|第 ?\d+|(?<![\d,.])\d+(?:\.\d+)* ?(?:章|節|版|条)|(?<![A-Za-z])(?:No|Ver|v)\.? ?\d+(?:\.\d+)*(?! ?[億万千百%])|"
    r"(?:ISO|IEC|JIS|RFC|IEEE)[ /A-Z-]*\d+(?:[-:]\d+)*", re.I)


def flat(text: str) -> str:
    """比べる前にそろえる: 実体参照・全角・見えない字・空白の並び。"""
    t = unicodedata.normalize("NFKC", html.unescape(text)).replace("￥", "¥")
    return re.sub(r"\s+", " ", re.sub(r"[\u200b-\u200d\u2060\ufeff\u00ad]", "", t))


def canon(text: str, is_flat: bool = False) -> str:
    """数を読む前の形: flat に加えて、単位の別の書き方（萬・マン・K・M）と桁区切り（' _ 点）をそろえ、番号と日付を消す。"""
    t = (text if is_flat else flat(text)).replace("萬", "万")
    t = re.sub(r"(?<=\d)['’_](?=\d{3}(?!\d))", ",", t)
    t = re.sub(r"(?<![\d.])\d{1,3}(?:\.\d{3}){2,}(?![\d.])", lambda m: m[0].replace(".", ","), t)
    t = re.sub(r"(?<=[\d ])(?:マン|まん)(?= ?円)", "万", t)
    t = re.sub(r"(?<=\d)( ?)K(?![A-Za-z])", r"\1千", t, flags=re.I)
    t = re.sub(r"(?<=\d)( ?)M(?![A-Za-z])", r"\1百万", t)
    def gone(m) -> str:   # 知っている種類の ID だけを消す。後ろに単位が続く物（BR-160 万円）は数として読む
        known = m.re is id_shapes.SHAPE_RE or m[0].startswith("DOC-")
        return m[0] if not known or re.match(r"[\d,]|\.\d| ?[億万千百%]|円", m.string[m.end():]) else "§" * len(m[0])
    t = id_shapes.LINK_RE.sub(gone, id_shapes.SHAPE_RE.sub(gone, t))
    return _SKIP.sub(lambda m: "§" * len(m[0]), t)


# ---- HTML の頁を文に分ける
SEP = "␞"      # 段落・表の行の切れ目。空白の並びをまとめても残る字
_DROP = re.compile(r"(?is)<!--.*?-->|<(script|style|noscript|head|template)\b.*?</\1\s*>")
_ROW = re.compile(r"(?is)<tr\b.*?</tr\s*>")
_LABEL = re.compile(r'(?i)<t[dh]\b[^>]*?\bdata-label="([^"]*)"[^>]*>')
_SAID = re.compile(r'(?i)\b(?:alt|title|aria-label)="([^"]*)"')      # 目に見えないが頁に載る文
_BLOCK = re.compile(r"(?i)</?(?:p|li|h[1-6]|div|section|article|dt|dd|dl|table|caption|text|title|desc|figcaption|figure|ul|ol|nav|header|footer|tr)\b[^>]*>")
_TAG = re.compile(r"</?[A-Za-z!][^>]*>")


def sentences(page: str) -> list[str]:
    """頁（HTML か、ただの文）を、文か表の行ごとに分ける。表の行には列の見出し（data-label）も入れる。"""
    s = _DROP.sub(" ", page)
    said = _SAID.findall(s)
    s = _ROW.sub(lambda m: SEP + _TAG.sub(" ", _LABEL.sub(lambda x: f" {x[1]} ", m[0])) + SEP, s)
    s = _TAG.sub(" ", _BLOCK.sub(SEP, s))
    return [x for part in re.split(rf"[{SEP}。!?]", flat(SEP.join([s, *said]))) if (x := part.strip())]


# ---- 数の読み取り
@dataclass(frozen=True)
class Num:
    """文の中の 1 つの数。values は読みの候補（通貨の単位。円なら円）、counted は数える物の名詞が直に続くか、loose は漢数字 1 字など
    数として書いたと言えない物（一覧・十分）、people は人数か時間の長さか（6 万人・3 万時間。単金と同じ値かを比べるときは除かない）。"""
    form: str
    values: tuple[Fraction, ...]
    currency: str
    counted: bool
    loose: bool
    people: bool = False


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


def _readings(body: str) -> list[Fraction]:
    """数の読み。単位が大きい順に並べば足し、並ばなければ後ろの 1 つずつ（隣の欄の数を足さない）。"""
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
    return list(dict.fromkeys(out))


_MARK = re.compile(r"[円¥万萬億]|yen|JPY|\d ?(?:千|K|M|マン|まん)", re.I)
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


def counted(t: str, end: int) -> bool:
    """end から後ろに、数える物の名詞が直に続くか（160 万件）。"""
    return bool(_COUNTER.match(t[end:end + 14]))


def numbers(text: str, is_flat: bool = False) -> list[Num]:
    """文の中の数の全部。is_flat は flat を通した文を渡すとき。"""
    return _scan(canon(text, is_flat))


def yen_values(t: str) -> set[Fraction]:
    """flat を通した長い文（生成物 1 つの全部）の中の、円・万などの印の近くの数の値。数える物の名詞が直に続く数と、円でない通貨は除く。
    印の近くだけを切り出して読む（全部を読むと、案件 1 つの検査が 20 秒延びた）。"""
    out: set[Fraction] = set()
    for a, b in _windows(t):
        while 0 < a < b and (t[a - 1].isdigit() or t[a - 1] in ",."):   # 数の途中から読まない（3,160 万円 の 160）
            a += 1
        out |= {v for x in _scan(canon(t[a:b], True)) if x.currency in ("", "円") and not x.counted for v in x.values}
    return out


def _scan(t: str) -> list[Num]:
    out = []
    for m in _RE.finditer(t):
        body, end = m["body"], m.end()
        head = None if (m["pre"] or m["cur"] or m["paren"]) else _HEAD.search(t[max(0, m.start() - 32):m.start()])
        mark = (m["pre"] or m["cur"] or "").strip().upper()
        cur = "円" if m["paren"] or head else _CURRENCY.get(mark, mark)
        if not cur:
            last = re.search(rf"(?<=[万億]) +{_NUM}$", body)   # 「160 万 12 …」の 12 は隣の文の数。円が無ければ足さない
            if last:
                body, end = body[:last.start()], m.start("body") + last.start()
        scale = _UNITS.get(m["pu"] or (head[1] if head else None) or "", 1)
        vals = [v * scale for v in _readings(body)]
        if not vals:
            continue
        kan = not body[0].isdigit()
        rest = t[end:end + 8]
        if m["cur"] == "円" and _rounding(body, vals, rest):
            continue
        loose = kan and not cur and not re.search("[万億]", body) and len(body) < 3 and not re.match(" ?(?:割|%)", rest)
        out.append(Num(t[m.start():end].strip(), tuple(vals), cur, not cur and counted(t, end), loose, not cur and bool(_PEOPLE.match(t[end:end + 8]))))
        unit = re.search(rf"({_UNIT}) ?$", body)
        before = _BEFORE.search(t[max(0, m.start() - 24):m.start()])
        if before and (unit or cur):
            u = _UNITS[unit[1]] if unit else scale
            out.append(Num(before[0] + t[m.start():end].strip(), tuple(v * u for v in _arabs(before[1])), cur, out[-1].counted, False, out[-1].people))
    return out


def _rounding(body: str, vals: list[Fraction], rest: str) -> bool:
    """額でなく丸めの単位を言う円か（1 円未満・千円単位・百円未満は切り上げる・0 円）。"""
    if len(vals) != 1 or not re.fullmatch(r"10*|0", str(vals[0])):
        return False
    if re.fullmatch(r"[01]", body.strip()):
        return True
    return bool(re.match(r" ?(?:単位|未満[はをの]? ?(?:切|四捨|端数|丸)|の?(?:端数|丸め))", rest))
