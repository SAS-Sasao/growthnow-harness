"""doc_map_grid — 成果物の関連の図を、決めた枠（画面・スライド・印刷）の 1 枚に収める配置。

オーナー 2026-12-25「成果物関連図は画面、パワポにおさまらなくなる可能性ある…できれば一枚で表現したい」。

形
- 横 = フェーズ、縦 = 分野（doc_map.areas）の升目に置く。縦の長さを分野に分け、線は分野の中をほぼ横に流す
- フェーズの中も、引き継ぎの順に 1〜4 の小さな列に分ける（同じフェーズの流れも左 → 右になる）。何列に分けるかは枠に合わせて選ぶ
- 線の無い文書・同じ 1 冊からだけ受けて先の無い文書・目録の map_group が同じ文書は、1 つの枠の中の小さな行に並べる（箱の大きさを情報の重さに合わせる）
- 上の見出しは、目録のフェーズの全部を左から右へ切れ目なく続く矢羽根で並べる。文書の無いフェーズは名前だけの細い矢羽根（枠だけ。列にはしない）。
  どの矢羽根も自分の列の真上に置く。文書の無いフェーズは、列の側にも矢羽根と同じ幅の空きを取る
- フェーズをまたぐ文書は下の帯の小さな箱
- 線は、同じ元から出る線を 1 本の幹にまとめ、列の間（縦）と箱の間の空き（横）だけを通す。同じ分野の中の線（main）は太く、分野をまたぐ線は細く薄く描く

方法の出典
- 層別の配置（層に分ける → 並べ替えて交わりを減らす → 座標を決める → 線を通す）: Gansner ほか「A Technique for Drawing Directed Graphs」（graphviz の dot）
- 層を先に決めた区画（ここではフェーズ）に従わせる: Eclipse Layout Kernel の Layout Partition
大きさの決め方
- 枠に入る一番大きな字を探す（`fit`）。字が下限を割るなら、全部の文書の名前を 1 枚に残したまま線だけをフェーズ × 分野で束ねた全体図と、
  分野ごとの詳しい図に切り替える（`plan`）。字を下限より小さくして 1 枚に押し込むことはしない
単位は pt（字 10pt のとき）。枠に合わせる倍率は fit が返す lay["scale"]。乱数を使わないので、同じ目録からは同じ図になる。
"""
from __future__ import annotations

import html
import itertools
import re
from typing import NamedTuple

import doc_map as D

FONT = 10.0
MID = 0.45           # 同じ高さの箱どうしを水平に結ぶ所（箱の高さの割合。書類の形の辺の上）
PAD = 4.0            # 箱の中の余白
FRAME_PAD = 2.0      # 枠の上下の余白


class Rows(NamedTuple):
    """行の高さ。line: 行送り（字の大きさの倍）、row: 枠の中の行の上下の余白（合わせて）、v: 箱と箱の縦の間（横の線が 1 本通る）、
    down: 真下の矢印でつなぐ箱の間、area: 分野の帯の中の上下の余白、least: 箱の幅の下限、slim: 文書の無いフェーズの空きから詰める幅。"""
    line: float
    row: float
    v: float
    down: float
    area: float
    least: float = 56.0
    slim: float = 0.0
    arrow: float = 9.0


WIDE = Rows(1.25, 3.0, 5.0, 12.0, 3.0)
TIGHT = Rows(1.15, 1.5, 4.0, 9.0, 1.5, slim=3.0, arrow=8.0)   # まとまりをたたんでも字が下限を割るときだけ使う
NARROW = TIGHT._replace(least=46.0)       # 行を詰めても入らないほど列が多いときだけ、箱の幅の下限も下げる（分けた図にする前の備え）
AREA_GAP = 2.0       # 分野の帯どうしの間
LABEL_H = 13.0       # 分野の名前の行（帯の左上。一番左の列の箱だけが、この下から始まる）
STACK = 2.5          # 重ねた書類の形の、奥の紙のずれ
RIB_H = 15.0         # 矢羽根の高さ
TIP = 6.0            # 矢の先の長さ（次の矢羽根の切り込みに入る）
ROOM_M = 2.0         # 文書の無いフェーズの空きと、隣の列の間
HEAD_H = RIB_H + 2
SLOT = 4.5           # 列の間の縦の線の間隔
EDGE_M = 5.0         # 縦の線と左の箱の間
ARROW_M = 9.0       # 縦の線と右の箱の間（矢じりが入る長さ）
MIN_GAP = 9.0       # 線の通らない列の間
CARRY_GAP = 1.0     # 後で足した線の分を、列の間 1 か所から詰めてよい幅
MIN_W = 56.0         # 箱の幅の下限
CAPS_ALL = (100.0, 120.0, 140.0, 160.0, 180.0, 200.0, 230.0, 260.0)   # 全体図の枠の幅の上限の候補
CAPS = (54.0, 60.0, 66.0, 72.0, 80.0, 90.0, 100.0, 112.0, 126.0, 144.0)   # 箱の幅の上限の候補
MORE = 6             # 目録のまとまりのほかに、たたんでよい箱の組の数
NEAR = 0.88          # まとまりを全部たたんでも字が下限のこの割合に届かなければ、1 枚をあきらめる
KEEP = 2             # つながりがこの数を超える文書は、名前を図に残す
LOOK = 6             # 1 組たたむごとに、組んで比べる候補の数
TRY = 3             # 枠に合わせて細かく比べる分け方の数
MAX_LAYERS = 4       # 1 つのフェーズを分ける小さな列の数の上限
DROP = 1.0           # 線を 1 本引けないことの重さ（倍率に換算。字を少し大きくするために線を落とさない）
TRACK = 5.0          # 横に並んで走る線どうしの間
WEB = (1260.0, 645.0)  # 画面の枠（px）。1366×768 で開いた頁の、左右の余白と説明の行を除いた広さ（1265×650）から、図の外の余白を引いたもの
WEB_MIN = 12.0         # 画面の字の下限（px）。スライドの下限 9pt と同じ大きさ


# ---------------------------------------------------------------- 箱と枠
def _rows(tight) -> Rows:
    """行の高さと幅の下限の組。tight: False（ふつう）・True（行を詰める）・"narrow"（行を詰め、幅の下限も下げる）。"""
    return NARROW if tight == "narrow" else TIGHT if tight else WIDE


def _units(m: dict, bundle: bool = False) -> tuple[dict, dict]:
    """(単位 {uid: {items, phase, area, frame}}, 文書 → uid)。枠（frame）は小さな行を並べる単位。
    bundle: フェーズ × 分野ごとに全部の文書を 1 つの枠に並べる（全体図。線は枠どうしで 1 本に束ねる）。"""
    docs = m["docs"]
    cells: dict[tuple, list[str]] = {}
    for i in m["order"]:
        if docs[i]["phase"] != D.CROSS:
            cells.setdefault((D.head_name(docs[i]["phase"]), docs[i]["area"]), []).append(i)
    src: dict[str, set] = {i: set() for i in docs}
    dst: dict[str, set] = {i: set() for i in docs}
    for e in m["edges"]:
        if e["from"] != e["to"]:
            dst[e["from"]].add(e["to"])
            src[e["to"]].add(e["from"])
    units, of = {}, {}

    def put(items, p, a, frame):
        u = items[0] if len(items) == 1 else "枠:" + items[0]
        units[u] = {"items": items, "phase": p, "area": a, "frame": frame}
        of.update({i: u for i in items})
    for (p, a), ids in cells.items():
        if bundle:
            put(ids, p, a, True)
            units[of[ids[0]]]["flow"] = True
            continue
        by: dict[tuple, list[str]] = {}
        for i in ids:
            g = docs[i].get("group")
            if g and sum(1 for x in ids if docs[x].get("group") == g) > 1:
                key = ("group", g)
            elif not src[i] and not dst[i]:
                key = ("none",)
            elif not dst[i] and len(src[i]) == 1:
                key = ("leaf", next(iter(src[i])))
            else:
                key = ("doc", i)
            by.setdefault(key, []).append(i)
        for key, items in by.items():
            lone = all(not src[i] and not dst[i] for i in items)
            if key[0] == "group" and any(i in src[j] for i in items for j in items):   # まとまりの中で引き継ぎがあれば、線を残すため枠にしない
                for i in items:
                    put([i], p, a, False)
            elif key[0] != "doc" and (len(items) > 1 or lone):
                put(items, p, a, True)
            else:
                put(items, p, a, False)
    if not bundle:
        _apart(units, of, dst)
    return units, of


def _apart(units: dict, of: dict, dst: dict) -> None:
    """枠の中の文書が、同じフェーズの枠の外の箱を経て同じ枠へ戻る（枠にすると引き継ぎが輪になり、上下に並べられない）ときは、
    その枠をやめて 1 冊ずつの箱にする。"""
    def loops(u):
        p = units[u]["phase"]

        def after(x):
            return [of[j] for i in units[x]["items"] for j in dst[i] if j in of and of[j] != x and units[of[j]]["phase"] == p]
        seen, todo = set(), after(u)
        while todo:
            v = todo.pop()
            if v == u:
                return True
            if v not in seen:
                seen.add(v)
                todo += after(v)
        return False
    while True:
        u = next((u for u, x in units.items() if x["frame"] and len(x["items"]) > 1 and loops(u)), None)
        if u is None:
            return
        x = units.pop(u)
        for i in x["items"]:
            units[i] = {"items": [i], "phase": x["phase"], "area": x["area"], "frame": False}
            of[i] = i


def _more(m: dict, i: str) -> int:
    """箱に含める文書の数（箱そのものは除く）。"""
    return sum(1 for x, _ in m.get("members", {}).get(i, []) if x != i)


def _label(m: dict, i: str) -> str:
    """箱の字。ほかの文書も含む箱は、含める文書の数を「＋2」と添える（重ねた形だけでは何冊か分からない）。"""
    n = _more(m, i)
    return m["docs"][i]["short"] + (f"＋{n}" if n else "")


_WRAPS: dict = {}


def words(s: str) -> list[str]:
    """名前を語に分ける（折り返しはこの切れ目だけ）。括弧・中黒・助詞は前後の語に付ける。辞書に無い漢字は 2 字ずつ、カタカナは続く限り 1 語。"""
    return _WORD.findall(s)


def wrap(s: str, w: float, whole: bool = True) -> list[str]:
    """幅 w での折り返し。
    whole（画面）: 語の切れ目だけで折り、行の数は最も少なく、行の長さをそろえる。1 語が幅に入らないときだけ、語の中で折る。
    whole でない（スライド）: 行の数は D.wrap と同じまま（箱の高さを増やさない）、切れ目を選び直す。"""
    k = (s, round(w, 1), whole)
    if k not in _WRAPS:
        lim = w / D.FIT
        if whole:
            got = _balance(s, [c for t in words(s) for c in ([t] if D.text_w(t.rstrip(), FONT) <= lim else D.wrap(t, lim, FONT))], lim)
        else:
            got = _nice(s, lim, D.wrap(s, lim, FONT))
            tail = re.search(r"＋\d+$", s)
            if tail and len(got) > 1 and len(got[-1]) < len(tail[0]):   # 「＋」と冊数を別の行に分けない
                rest = "".join(got[-2:])[:-len(tail[0])]
                got = [*got[:-2], *([rest] if rest else []), tail[0]]
        _WRAPS[k] = got
    return _WRAPS[k]


WORDS = re.compile("定義書|設計書|計画書|仕様書|手順書|方針書|計画|一覧|台帳|管理簿|対応表|観点表|テスト|シート|ガイドライン|モデル|グレード|要件")   # この前で切ると読みやすい語
_KANA = "データ|モデル|テスト|シート|パラメータ"   # カタカナが続く所でも語の切れ目にする語
_WORD = re.compile(rf"＋\d+|（?(?:非機能|観点表|管理簿|対応表|定義書|設計書|仕様書|計画書|手順書|方針書|報告書|会議体|{_KANA}|[A-Za-z0-9][A-Za-z0-9.\-_/]*"
                   rf"|(?:(?!{_KANA})[ァ-ヴー])+|[一-龠々]{{1,2}}(?:[書表簿集](?![一-龠]))?|.)[ぁ-ん]*[）」』、。・ ]*")


def _balance(s: str, toks: list[str], lim: float) -> list[str]:
    """語の並び toks を、幅 lim の行にする。"""
    got = [""]
    for t in toks:
        if got[-1] and D.text_w((got[-1] + t).rstrip(), FONT) > lim:
            got.append(t)
        else:
            got[-1] += t
    got = [x.strip() for x in got]
    n = len(got)
    if n < 2 or n > 4 or len(s) > 40:
        return got
    ends = list(itertools.accumulate(len(t) for t in toks))
    joined = "".join(toks)

    def bad(i):   # joined[i-1] と joined[i] の間で切ることの悪さ
        inner = joined[:i].count("（") > joined[:i].count("）")
        return (0.1 if WORDS.match(joined, i) else 0.0 if joined[i - 1] in " ・の" or joined[i] in "（＋" else 0.8) + (0.6 if inner else 0.0)
    best = None
    for cut in itertools.combinations(ends[:-1], n - 1):
        parts = [joined[i:j].strip() for i, j in zip((0, *cut), (*cut, len(joined)), strict=True)]
        ws = [D.text_w(x, FONT) for x in parts]
        if min(ws) == 0 or max(ws) > lim:
            continue
        c = sum(bad(i) for i in cut) + (max(ws) - min(ws)) / lim * 1.5 + (2 if min(len(x) for x in parts) < 2 else 0)
        if best is None or c < best[0] - 1e-9:
            best = (c, parts)
    return best[1] if best else got


def _nice(s: str, w: float, got: list[str]) -> list[str]:
    """行の数は got のまま、切れ目を選び直す（語の切れ目を先に。入らなければ語の中でも折る）。"""
    n = len(got)
    ends = set(itertools.accumulate(len(t) for t in words(s)))
    if n < 2 or n > 4 or len(s) > 40:
        return got

    def bad(i):   # s[i-1] と s[i] の間で切ることの悪さ
        a, b = s[i - 1], s[i]
        if b in "）」』、。・ー＋" or a in "（「『＋" or (a.isascii() and b.isascii() and a.isalnum() and b.isalnum()):
            return 9.0
        kata = [bool(re.match("[ァ-ヴー]", c)) for c in (a, b)]
        if WORDS.match(s, i):
            return 0.1 + (0.6 if s[:i].count("（") > s[:i].count("）") else 0.0)
        inner = s[:i].count("（") > s[:i].count("）")
        if i in ends:
            return 0.2 + (0.6 if inner else 0.0)
        return (3.0 if all(kata) else 0.0 if a in " ・の" or b in "（ " or kata[0] != kata[1] else 0.8) + (0.6 if inner else 0.0)
    best = None
    for cut in itertools.combinations(range(1, len(s)), n - 1):
        parts = [s[i:j].strip() for i, j in zip((0, *cut), (*cut, len(s)), strict=True)]
        ws = [D.text_w(x, FONT) for x in parts]
        if min(ws) == 0 or max(ws) > w:
            continue
        c = sum(bad(i) for i in cut) + (max(ws) - min(ws)) / w * 1.5 + (2 if min(len(x) for x in parts) < 2 else 0)
        if best is None or c < best[0] - 1e-9:
            best = (c, parts)
    return best[1] if best else got


CHIP_GAP = 4.0       # 全体図の枠の中で、横に並べる名前の間


def _chip_w(m: dict, i: str) -> float:
    return D.text_w(_label(m, i), FONT) * D.FIT + 5


def _want(m: dict, x: dict) -> float:
    """単位の名前が 1 行に入る幅。"""
    if x.get("flow"):
        return max(MIN_W, sum(_chip_w(m, i) + CHIP_GAP for i in x["items"]) + 2 * PAD)
    back = 2 * STACK if not x["frame"] and _more(m, x["items"][0]) else 0
    return max(MIN_W, max(D.text_w(_label(m, i), FONT) for i in x["items"]) * D.FIT + 2 * PAD + 1 + back)


def _word_w(m: dict, x: dict) -> float:
    """単位の名前を語の途中で折らずに入れられる、箱の幅の下限。"""
    if x.get("flow"):
        return MIN_W
    back = 2 * STACK if not x["frame"] and _more(m, x["items"][0]) else 0
    return max(D.text_w(t.rstrip(), FONT) for i in x["items"] for t in words(_label(m, i))) * D.FIT + 2 * PAD + 1 + back


def _size(m: dict, x: dict, w: float, z: Rows, plain: bool = False, whole: bool = False,
          words_of: frozenset = frozenset()) -> tuple[float, str, list[dict]]:
    """(高さ, 形, 行 [{id, lines, dy, h}])。dy は箱の上端から。plain: 語を考えずに折る（並びを決めるときの大きさ。字は出さない）。
    words_of: 行の数を増やしてでも、語の切れ目で折る文書。"""
    def fold(i, width):
        s = _label(m, i)
        return D.wrap(s, width / D.FIT, FONT) if plain else wrap(s, width, whole or i in words_of)
    if x.get("flow"):   # 全体図の枠: 名前を左から並べ、入らなければ次の行へ
        rows, px, y, h = [], PAD, FRAME_PAD + 1, FONT * z.line + 1
        for i in x["items"]:
            cw = min(_chip_w(m, i), w - 2 * PAD)
            if px > PAD and px + cw > w - PAD + 0.01:
                px, y = PAD, y + h + 2
            lines = fold(i, cw - 4)
            rows.append({"id": i, "lines": lines, "dx": px, "w": cw, "dy": y, "h": len(lines) * FONT * z.line + 1})
            if len(lines) > 1:
                y += (len(lines) - 1) * FONT * z.line
            px += cw + CHIP_GAP
        return y + h + FRAME_PAD + 1, "frame", rows
    if x["frame"]:
        rows, y = [], FRAME_PAD
        for i in x["items"]:
            lines = fold(i, w - 2 * PAD)
            h = len(lines) * FONT * z.line + z.row
            rows.append({"id": i, "lines": lines, "dy": y, "h": h, "ty": z.row / 2})
            y += h
        return y + FRAME_PAD, "frame", rows
    i = x["items"][0]
    shp = "multi" if _more(m, i) else "doc"
    back = 2 * STACK if shp == "multi" else 0.0
    lines = fold(i, w - back - 2 * PAD)
    h = (len(lines) * FONT * z.line + 1.2 * PAD) / D.SHAPE["text"][3]
    return h + back, shp, [{"id": i, "lines": lines, "dy": back + PAD * 0.6, "h": len(lines) * FONT * z.line}]


def front(b: dict) -> tuple[float, float, float, float]:
    """箱の手前の紙（字を置く紙）の (x, y, w, h)。重ねた形は、奥の 2 枚を右上へ STACK ずつずらす。"""
    k = 2 * STACK if b["shape"] == "multi" else 0.0
    return b["x"], b["y"] + k, b["w"] - k, b["h"] - k


def _side(shape: str, h: float, side: str) -> tuple[float, float]:
    """左右の辺で線を出し入れできる高さの範囲（箱の上端から）。"""
    if shape == "frame":
        return 0.12 * h, 0.88 * h
    k = 2 * STACK if shape == "multi" else 0.0
    lo, hi = D.SHAPE["right" if side == "r" else "left"]
    if side == "r" and k:   # 右の辺は一番奥の紙
        return lo * h, hi * (h - k)
    return k + lo * (h - k), k + hi * (h - k)


# ---------------------------------------------------------------- 層（フェーズの中の小さな列）
def _layering(us: list[str], same: list[tuple], units: dict, cap: int, hgt: dict, fwd_out: set, fwd_in: set) -> dict | None:
    """1 つのフェーズの単位を cap 本までの小さな列に分ける。{layer: {u: k}, down: {(a, b)}, drop: [(a, b)], n}。
    同じ分野の引き継ぎは真下の矢印（down）にもできる。引けない線（drop）が少なく、分野の高さの和が低い分け方を採る。"""
    inner = [(a, b) for a, b in same if units[a]["area"] == units[b]["area"]]
    if len(inner) > 9:   # 多いときは、先が 1 つだけの引き継ぎだけを真下の候補にする
        inner = [(a, b) for a, b in inner if sum(1 for x in same if x[0] == a) == 1][:9]
    best = None
    for r in range(len(inner) + 1):
        for down in itertools.combinations(inner, r):
            if len({a for a, _ in down}) < r or len({b for _, b in down}) < r:
                continue
            head = {u: u for u in us}
            nxt = dict(down)
            tails = set(nxt.values())
            chains = {}
            for u in us:
                if u not in tails:
                    ch, v = [u], u
                    while v in nxt and nxt[v] not in ch:
                        v = nxt[v]
                        ch.append(v)
                    chains[u] = ch
                    for v in ch:
                        head[v] = u
            if sum(len(c) for c in chains.values()) < len(us):
                continue
            es = {(head[a], head[b]) for a, b in same if (a, b) not in down}
            drop = [(a, b) for a, b in same if (a, b) not in down and head[a] == head[b]]
            es = {(a, b) for a, b in es if a != b}
            lay = dict.fromkeys(chains, 0)
            for _ in range(len(chains) + 1):
                ch_ = False
                for a, b in es:
                    if lay[b] < lay[a] + 1:
                        lay[b] = lay[a] + 1
                        ch_ = True
                if not ch_:
                    break
            else:
                continue   # 循環
            over = {u for u in lay if lay[u] >= cap}
            for u in over:
                lay[u] = cap - 1
            drop += [(a, b) for a, b in same if (a, b) not in down and head[a] != head[b] and lay[head[a]] >= lay[head[b]]]
            late = dict.fromkeys(chains, cap - 1)
            for _ in chains:
                for a, b in es:
                    if lay[a] < lay[b]:
                        late[a] = min(late[a], late[b] - 1)
            late = {u: max(late[u], lay[u]) for u in late}
            stack: dict[tuple, float] = {}

            def full(c):
                return sum(hgt[u] for u in chains[c]) + WIDE.down * (len(chains[c]) - 1) + WIDE.v
            fixed = [c for c in chains if late[c] == lay[c]]
            free = sorted([c for c in chains if late[c] > lay[c]], key=lambda c: (-full(c), us.index(c)))
            for c in fixed:
                stack[(units[c]["area"], lay[c])] = stack.get((units[c]["area"], lay[c]), 0) + full(c)
            for c in free:   # 動ける単位は、その分野の高さが増えない列へ。次のフェーズへ渡すものは右、受けるだけのものは左
                ar = units[c]["area"]
                right = any(u in fwd_out for u in chains[c]) and not any(u in fwd_in for u in chains[c])
                top = max([v for (a_, _), v in stack.items() if a_ == ar] or [0])
                outs = [b for a, b in es if a == c]
                hi = min([lay[b] - 1 for b in outs] + [late[c]])
                ks = range(lay[c], max(hi, lay[c]) + 1)
                k = min(ks, key=lambda k: (max(top, stack.get((ar, k), 0) + full(c)), -k if right else k))
                for _a, b in [e for e in es if e[0] == c]:
                    if lay[b] <= k:
                        k = lay[c]
                lay[c] = k
                stack[(ar, k)] = stack.get((ar, k), 0) + full(c)
            per: dict[str, float] = {}
            for (ar, _), v in stack.items():
                per[ar] = max(per.get(ar, 0), v)
            score = (len(drop), round(sum(per.values()), 1), r)
            if best is None or score < best[0]:
                best = (score, {"layer": {u: lay[head[u]] for u in us}, "down": set(down), "drop": drop, "n": 1 + max(lay.values()),
                                "per": per})
    return best[1] if best else None


# ---------------------------------------------------------------- 線の交わり
def _clean(pts: list[tuple]) -> list[tuple]:
    """同じ点と、まっすぐ続く途中の点を除く。"""
    out: list[tuple] = []
    for p in pts:
        if out and abs(p[0] - out[-1][0]) < 0.01 and abs(p[1] - out[-1][1]) < 0.01:
            continue
        if len(out) > 1 and any(abs(out[-2][k] - out[-1][k]) < 0.01 and abs(out[-1][k] - p[k]) < 0.01 for k in (0, 1)):
            out.pop()
        out.append(p)
    return out


def crossings(edges: list[dict]) -> list[tuple]:
    """線どうしが交わる・重なって走る組（同じ元から出る・同じ先へ入る線どうしは数えない）: [((元, 先), (元, 先))]。"""
    hs, vs = [], []
    for k, e in enumerate(edges):
        for (x1, y1), (x2, y2) in itertools.pairwise(e["pts"]):
            if abs(y1 - y2) < 0.01:
                hs.append((y1, min(x1, x2), max(x1, x2), k))
            else:
                vs.append((x1, min(y1, y2), max(y1, y2), k))
    out = set()

    def other(i, j):
        return i != j and edges[i]["u"] != edges[j]["u"] and edges[i]["v"] != edges[j]["v"]
    t = 0.01
    for y, xa, xb, i in hs:
        for x, ya, yb, j in vs:
            if xa + t < x < xb - t and ya + t < y < yb - t and other(i, j):
                out.add((min(i, j), max(i, j)))
    for lst in (hs, vs):   # 同じ線の上で重なって走る
        lst.sort()
        for k, (p, a1, b1, i) in enumerate(lst):
            for q, a2, b2, j in itertools.islice(lst, k + 1, None):
                if q - p >= 1.0:   # 並べてあるので、この先は離れる一方
                    break
                if min(b1, b2) - max(a1, a2) > t and other(i, j):
                    out.add((min(i, j), max(i, j)))
    return [((edges[i]["u"], edges[i]["v"]), (edges[j]["u"], edges[j]["v"])) for i, j in sorted(out)]


# ---------------------------------------------------------------- 配置
class _Plan:
    """目録から決まるもの（単位・つながり）。枠の大きさによらない。"""

    def __init__(self, m: dict, bundle: bool = False, z: Rows = WIDE, plain: bool = False, whole: bool = False):
        self.m, self.bundle, self.z, self.plain, self.whole = m, bundle, z, plain, whole
        self.words_of: frozenset = frozenset()   # 語の切れ目で 1 行多く折る文書（respread）
        self.band_h = FONT * z.line + z.row + 2 + 5 if m["cross"] else 0.0   # 下の帯の高さ（1 行のとき）
        self.units, self.of = _units(m, bundle)
        self.pos = {u: k for k, u in enumerate(self.units)}
        self.rank: dict[str, float] = {}   # 手本の図での上端（fit の like）
        self.pin: dict[str, float] = {}    # 了承の並びでの上端（fit の keep）。列の分け方は自由で、上下の順だけを保つ
        names = m["phases"]
        self.phases = names
        self.used = [p for p in names if any(x["phase"] == p for x in self.units.values())]
        self.empty = [p for p in names if p not in self.used]
        self.areas = [a for a in m["areas"] if any(x["area"] == a for x in self.units.values())]
        ci = {p: k for k, p in enumerate(names)}
        self.edges: dict[tuple, list[dict]] = {}
        self.back, self.inner = [], []
        for e in m["edges"]:
            a, b = self.of.get(e["from"]), self.of.get(e["to"])
            if a is None or b is None or a == b:   # 同じ枠の中の引き継ぎは線にできない
                self.inner.append(e)
                continue
            if ci[self.units[a]["phase"]] > ci[self.units[b]["phase"]]:
                self.back.append(e)
                continue
            if bundle and self.units[a]["phase"] == self.units[b]["phase"]:   # 全体図は 1 フェーズ 1 列。フェーズの中の線は分野ごとの図で描く
                self.inner.append(e)
                continue
            self.edges.setdefault((a, b), []).append(e)
        self.same = {p: [(a, b) for a, b in self.edges if self.units[a]["phase"] == p == self.units[b]["phase"]] for p in self.used}
        fwd = [(a, b) for a, b in self.edges if self.units[a]["phase"] != self.units[b]["phase"]]
        self.fo, self.fi = {a for a, _ in fwd}, {b for _, b in fwd}
        self.label_w = max(D.text_w(a, FONT) for a in self.areas) * D.FIT + 4 if len(self.areas) > 1 else 0.0
        self.want = {u: _want(m, x) for u, x in self.units.items()}
        self.word = {u: _word_w(m, x) if whole and not plain else 0.0 for u, x in self.units.items()}
        self.least = [D.text_w(p, FONT) * D.FIT + TIP + 4 for p in names]   # 矢羽根の幅の下限（名前が 1 行に入る）
        self.least[-1:] = [w + TIP for w in self.least[-1:]]                 # 最後の矢の先は図の幅の中に入れる
        self.least = [w if p in self.used else w - z.slim for p, w in zip(names, self.least, strict=True)]   # 文書の無いフェーズは、名前が入る幅まで細くする
        # 文書の無いフェーズの空き: lead = 最初の列の左、room[p] = フェーズ p の列の右
        wd, run, self.lead, self.room = dict(zip(names, self.least, strict=True)), 0.0, 0.0, {}
        last = None
        for p in [*names, None]:
            if p in self.empty:
                run += wd[p]
                continue
            if run:
                if last is None:
                    self.lead = run + ROOM_M
                else:
                    self.room[last] = run + (ROOM_M * (2 if p else 1) if not z.slim else 2 if p else 1)
            run, last = 0.0, p
        self.extra = self.lead + sum(self.room.values())
        self._lay: dict = {}
        self._sz: dict = {}

    def low(self, p: str, n: int) -> float:
        """フェーズ p を n 本の列に分けたときの、1 本の幅の下限（矢羽根の名前が 1 行に入り、左端の列は分野の名前も入る幅）。"""
        head = self.least[self.phases.index(p)] - (n - 1) * (EDGE_M + self.z.arrow)
        return max(self.z.least, head / n, self.label_w if p == self.used[0] else 0.0)

    def size(self, u: str, w: float, words_of: frozenset | None = None) -> tuple:
        here = (self.words_of if words_of is None else words_of) & frozenset(self.units[u]["items"])
        k = (u, round(w, 2), here)
        if k not in self._sz:
            self._sz[k] = _size(self.m, self.units[u], w, self.z, self.plain, self.whole, here)
        return self._sz[k]

    def layering(self, p: str, cap: int) -> dict:
        """フェーズ p を cap 本までの小さな列に分けた形（箱の幅によらない。高さは幅 90 で見込む）。"""
        k = (p, cap)
        if k not in self._lay:
            us = [u for u in self.units if self.units[u]["phase"] == p]
            h = {u: self.size(u, min(90.0, self.want[u]), frozenset())[0] for u in us}   # 列の分け方は、足した行に左右されない
            self._lay[k] = _layering(us, self.same[p], self.units, cap, h, self.fo, self.fi)
        return self._lay[k]


def _estimate(pl: _Plan, caps: dict, wcap: float, cw: dict | None = None, gaps: float | None = None) -> tuple[float, float, int]:
    """線を通す前の大きさの見込み（幅, 高さ, 引けない線の数）。cw: 列ごとの幅の上限、gaps: 列の間の和（実際に通した後の値）。"""
    c, tot, drop, n = 0, 0.0, 0, 0
    per: dict[str, float] = {}
    lab = LABEL_H if len(pl.areas) > 1 else 0.0
    for p in pl.used:
        L = pl.layering(p, caps[p])
        drop += len(L["drop"])
        nxt = dict(L["down"])
        for k in range(L["n"]):
            us = [u for u, v in L["layer"].items() if v == k]
            w = max(pl.low(p, L["n"]), *[pl.word[u] for u in us], min(max([pl.want[u] for u in us] or [MIN_W]), (cw or {}).get(c, wcap)))
            tot += w
            st: dict[str, float] = {}
            for u in us:
                a = pl.units[u]["area"]
                st[a] = st.get(a, lab if c == 0 else 0.0) + pl.size(u, w)[0] + (pl.z.down if u in nxt else pl.z.v)
            for a, v in st.items():
                per[a] = max(per.get(a, 0), v - pl.z.v)
            c += 1
            n += 1
    tot += gaps if gaps is not None else (EDGE_M + pl.z.arrow + SLOT) * (n - 1)
    return tot + pl.extra, HEAD_H + sum(v + 2 * pl.z.area + AREA_GAP for v in per.values()) + pl.band_h, drop


def _widths(pl: _Plan, caps: dict, gaps: float, W: float, H: float, most: float) -> dict:
    """枠（W, H）に字が一番大きく入る、列ごとの幅。分野の帯の高さの候補を総当たりし（見込みの無い枝は切る）、
    その高さに収まる一番狭い幅を列ごとに採る（長い名前の列だけが広くなる）。"""
    lab = LABEL_H if len(pl.areas) > 1 else 0.0
    cols = []   # 列ごとの {分野: [(幅, 高さ)]}
    for p in pl.used:
        L = pl.layering(p, caps[p])
        nxt = dict(L["down"])
        for k in range(L["n"]):
            us = [u for u, v in L["layer"].items() if v == k]
            top = max([pl.want[u] for u in us] or [MIN_W])
            lo = max([pl.low(p, L["n"]), *[pl.word[u] for u in us]])
            step = 6.0 if pl.bundle else 3.0
            ws = [lo + step * n for n in range(int(max(0.0, top - lo) / step) + 1)] + [max(top, lo)]
            hs: dict[str, list] = {}
            for w in ws:
                st: dict[str, float] = {}
                for u in us:
                    a = pl.units[u]["area"]
                    st[a] = st.get(a, lab if not cols else 0.0) + pl.size(u, w)[0] + (pl.z.down if u in nxt else pl.z.v)
                for a, v in st.items():
                    if a not in hs or v < hs[a][-1][1] - 0.01:
                        hs.setdefault(a, []).append((w, v))
            cols.append((lo, hs))
    fixed = HEAD_H + len(pl.areas) * (2 * pl.z.area + AREA_GAP - pl.z.v) + pl.band_h
    cand = []
    for a in pl.areas:
        opts = [hs[a] for _, hs in cols if a in hs]
        low = max(o[-1][1] for o in opts)
        cand.append(sorted({round(v, 2) for o in opts for _, v in o if v >= low - 0.01}))
    rest = [sum(c[0] for c in cand[k:]) for k in range(len(cand) + 1)]
    best = [0.0, None]

    def go(k, hsum, ws):
        bound = min(most, W / (sum(ws) + gaps + pl.extra), H / (fixed + hsum + rest[k]))
        if bound <= best[0] + 1e-6:
            return
        if k == len(cand):
            best[0], best[1] = bound, list(ws)
            return
        a = pl.areas[k]
        for h in cand[k]:
            go(k + 1, hsum + h, [max(w, next(x for x, v in hs[a] if v <= h + 0.02)) if a in hs else w
                                 for w, (_, hs) in zip(ws, cols, strict=True)])
    go(0, 0.0, [lo for lo, _ in cols])
    return dict(enumerate(best[1]))


def _build(pl: _Plan, caps: dict, wcap: float, stretch: tuple[float, float] = (0.0, 0.0), order: dict | None = None, cw: dict | None = None) -> dict:
    """配置を作る。cw: 列ごとの幅の上限 {列: 幅}（無い列は wcap）。stretch: 余った幅・高さ（列の間・分野の帯に配る）。order: 列の中の並び {(列, 分野): [鎖の頭]}。"""
    m, units, z = pl.m, pl.units, pl.z
    cw = cw or {}
    # 列: フェーズごとの小さな列
    cols: list[dict] = []
    ucol: dict[str, int] = {}
    down: set = set()
    drop: list = []
    for p in pl.used:
        L = pl.layering(p, caps[p])
        down |= L["down"]
        drop += L["drop"]
        base = len(cols)
        for k in range(L["n"]):
            us = [u for u, v in L["layer"].items() if v == k]
            cols.append({"name": p, "w": max([pl.low(p, L["n"]), *[pl.word[u] for u in us], min(max([pl.want[u] for u in us] or [MIN_W]), cw.get(base + k, wcap))]), "us": us})
        for u, v in L["layer"].items():
            ucol[u] = base + v
    nc = len(cols)
    lab = LABEL_H if len(pl.areas) > 1 else 0.0
    size = {u: pl.size(u, cols[ucol[u]]["w"]) for u in units}
    nxt = dict(down)
    tails = set(nxt.values())

    def chain(u):
        ch = [u]
        while ch[-1] in nxt:
            ch.append(nxt[ch[-1]])
        return ch
    # 列 × 分野の並び
    stacks: dict[tuple, list[str]] = {}
    for u in units:
        if u not in tails:
            stacks.setdefault((ucol[u], units[u]["area"]), []).append(u)
    if pl.rank:   # 手本の図（画面）と同じ上下の順に並べる
        stacks = {k: sorted(v, key=lambda u: pl.rank.get(u, 1e9)) for k, v in stacks.items()}
    elif pl.pin:
        stacks = {k: sorted(v, key=lambda u: pl.pin.get(u, 1e9)) for k, v in stacks.items()}
    if order:
        stacks = {k: (order[k] if sorted(order.get(k, [])) == sorted(v) else v) for k, v in stacks.items()}

    def height(k):
        return (lab if k[0] == 0 else 0) + sum(sum(size[v][0] for v in chain(u)) + z.down * (len(chain(u)) - 1) for u in stacks[k]) + z.v * (len(stacks[k]) - 1)
    head = HEAD_H
    y, bands = head + AREA_GAP, []
    extra = stretch[1] / max(1, len(pl.areas))
    for a in pl.areas:
        h = max(height(k) for k in stacks if k[1] == a) + extra
        bands.append({"name": a, "y": y, "h": h + 2 * z.area})
        y += h + 2 * z.area + AREA_GAP
    by = {b["name"]: b for b in bands}
    # 縦の位置: 左の列から、受ける線の高さに寄せて置く（はみ出さない範囲で）
    yy: dict[str, float] = {}

    def mid(u):
        return yy[u] + size[u][0] * MID
    ins: dict[str, list[str]] = {}
    outs: dict[str, list[str]] = {}
    for a, b in pl.edges:
        if (a, b) not in down and (a, b) not in drop:
            ins.setdefault(b, []).append(a)
            outs.setdefault(a, []).append(b)
    for sweep in range(3):
        for c in (range(nc) if sweep % 2 == 0 else range(nc - 1, -1, -1)):
            for (cc, a), st in stacks.items():
                if cc != c:
                    continue
                top, bot = by[a]["y"] + z.area + (lab if c == 0 else 0), by[a]["y"] + by[a]["h"] - z.area
                blocks = []
                for u in st:
                    ch = chain(u)
                    off, want_y = 0.0, []
                    for v in ch:
                        nb = (ins.get(v, []) if sweep % 2 == 0 else outs.get(v, []))
                        near = [mid(x) for x in nb if x in yy and units[x]["area"] == a]
                        want_y += [t - size[v][0] * MID - off for t in near]
                        off += size[v][0] + z.down
                    blocks.append([ch, off - z.down, min(want_y) if want_y else yy.get(u, top)])
                pos, cur = [], top
                for ch, h, w_ in blocks:
                    cur = max(cur, w_)
                    pos.append(cur)
                    cur += h + z.v
                lim = bot
                for k in range(len(blocks) - 1, -1, -1):
                    pos[k] = max(top, min(pos[k], lim - blocks[k][1]))
                    lim = pos[k] - z.v
                cur = top
                for k, (ch, h, _) in enumerate(blocks):
                    pos[k] = max(pos[k], cur)
                    t = pos[k]
                    for v in ch:
                        yy[v] = t
                        t += size[v][0] + z.down
                    cur = pos[k] + h + z.v
    # 列ごとの塞がり（横に通る線がよける所）
    occ = [[(yy[u] - 2.5, yy[u] + size[u][0] + 2.5) for u in cols[c]["us"]] for c in range(nc)]

    def free(y_, c1, c2):
        for c in range(c1 + 1, c2):
            for a, b in occ[c]:
                if a < y_ < b:
                    return False
        return True
    ymax = bands[-1]["y"] + bands[-1]["h"] if bands else head
    used_h: list[tuple] = []   # 横に通る線: (y, 列1, 列2, 元)

    def clash(y_, c1, c2, s):
        for q, d1, d2, t in used_h:
            if -TRACK + 0.01 < y_ - q < TRACK - 0.01 and s != t and c1 < d2 and d1 < c2:
                return True
        return False
    # 右の辺の出口（単位ごとに 1 つ）と、左の辺の入口
    out_y = {u: mid(u) for u in units}

    def rng(u, side):
        sh = size[u][1]
        lo, hi = _side(sh, size[u][0], side)
        return yy[u] + lo, yy[u] + hi
    def port(u, side):
        """線を出し入れする高さ。枠の中の 1 冊だけのつながりなら、その行の高さ。"""
        if units[u]["frame"]:
            who = {e["from" if side == "r" else "to"] for (a, b), es in pl.edges.items() if (a if side == "r" else b) == u for e in es}
            if len(who) == 1:
                row = next(x for x in size[u][2] if x["id"] in who)
                return yy[u] + row["dy"] + row["h"] / 2
        lo, hi = rng(u, side)
        return min(max(mid(u), lo), hi)
    for u in units:
        out_y[u] = port(u, "r")
    in_y: dict[tuple, float] = {}
    for b, srcs in ins.items():
        lo, hi = rng(b, "l")
        pb = port(b, "l")
        srcs = sorted(srcs, key=lambda a: (out_y[a], -ucol[a]))
        flat = [a for a in srcs if lo <= out_y[a] <= hi and free(out_y[a], ucol[a], ucol[b])]
        if flat:   # 水平に入る線は 1 本だけその高さで、ほかは上下へ散らす
            f = min(flat, key=lambda a: (-ucol[a], abs(out_y[a] - mid(b))))
            in_y[(f, b)] = out_y[f]
            k = srcs.index(f)
            for grp, g0, g1 in ((srcs[:k], lo, out_y[f] - TRACK), (srcs[k + 1:], out_y[f] + TRACK, hi)):
                for n, a in enumerate(grp):
                    in_y[(a, b)] = g0 + (g1 - g0) * (n + 0.5) / len(grp) if g1 > g0 else (g0 if grp is srcs[k + 1:] else g1)
        else:
            for n, a in enumerate(srcs):
                in_y[(a, b)] = lo + (hi - lo) * (n + 1) / (len(srcs) + 1) if len(srcs) > 1 else pb
    # 線の道: 出口 → 縦（列の間）→ 横（空いた高さ）→ 縦 → 入口
    vert: dict[int, dict[tuple, dict]] = {}   # 列の間 → {(元, 道の高さの印): {ys}}
    plan = []
    for (a, b) in sorted((e for e in pl.edges if e not in down and e not in drop), key=lambda e: (ucol[e[1]] - ucol[e[0]], out_y[e[0]], pl.pos[e[0]], pl.pos[e[1]])):
        c1, c2, ya, yb = ucol[a], ucol[b], out_y[a], in_y[(a, b)]
        if c2 == c1 + 1:
            h = [yb]
        elif abs(ya - yb) < 0.01 and free(ya, c1, c2) and not clash(ya, c1, c2, a):
            h = [ya]
        else:
            cand = [yb, ya]
            mine = [q for q, d1, d2, t in used_h if t == a and d1 == c1]   # 同じ元の線が通っている高さに相乗りする
            lim = sorted({v + s for c in range(c1 + 1, c2) for iv in occ[c] for v, s in ((iv[0], -0.5), (iv[1], 0.5))} | {bd["y"] + bd["h"] + AREA_GAP / 2 for bd in bands})
            cand += mine + [v + k * TRACK * s for v in lim for k in range(4) for s in (1, -1)]
            ok = [v for v in cand if head + 2 < v < ymax + 2 and free(v, c1, c2) and not clash(v, c1, c2, a)]
            if not ok:
                drop.append((a, b))
                continue
            h = [min(ok, key=lambda v: (abs(v - ya) + abs(v - yb) + (0 if v in (ya, yb) else 8) - (6 if v in mine else 0), v))]
        used_h.append((h[0], c1, c2, a))
        plan.append((a, b, ya, h[0], yb))
        if abs(ya - h[0]) > 0.01:
            vert.setdefault(c1, {}).setdefault(("o", a), {"ys": [], "src": a})["ys"] += [ya, h[0]]
        if c2 > c1 + 1 and abs(h[0] - yb) > 0.01:
            vert.setdefault(c2 - 1, {}).setdefault(("i", a), {"ys": [], "src": a})["ys"] += [h[0], yb]
    # 列の間の幅と縦の線の並び
    gaps = []
    for g in range(nc - 1):
        n = len(vert.get(g, {}))
        thru = any(ucol[a] <= g < ucol[b] for a, b, *_ in plan)
        gaps.append(EDGE_M + pl.z.arrow + SLOT * max(0, n - 1) if n else (EDGE_M + pl.z.arrow if thru else MIN_GAP))
    ex = stretch[0] / max(1, nc - 1)
    gaps = [g + ex for g in gaps]
    room = [pl.room.get(cols[c]["name"], 0.0) if c == nc - 1 or cols[c + 1]["name"] != cols[c]["name"] else 0.0 for c in range(nc)]   # 列の右の、文書の無いフェーズの空き
    colx, x = [], pl.lead
    for c in range(nc):
        colx.append(x)
        x += cols[c]["w"] + room[c] + (gaps[c] if c < nc - 1 else 0)
    width = x
    trackx: dict[tuple, float] = {}

    def pts_of(a, b, ya, h_, yb):
        c1, c2 = ucol[a], ucol[b]
        p = [(colx[c1] + cols[c1]["w"], ya)]
        if abs(ya - h_) > 0.01:
            t = trackx[(c1, "o", a)]
            p += [(t, ya), (t, h_)]
        if c2 > c1 + 1 and abs(h_ - yb) > 0.01:
            t = trackx[(c2 - 1, "i", a)]
            p += [(t, h_), (t, yb)]
        return _clean(p + [(colx[c2], yb)])

    def setx(g, keys):
        n = len(keys)
        gl, gr = colx[g] + cols[g]["w"] + room[g] + EDGE_M, colx[g + 1] - pl.z.arrow   # 縦の線は空きの右（受ける列のそば）を通す
        for k, key in enumerate(keys):
            trackx[(g, *key)] = (gl + gr) / 2 if n == 1 else gl + (gr - gl) * k / (n - 1)
    perm = {g: sorted(v, key=lambda key, v=v: (-min(v[key]["ys"]), key)) for g, v in vert.items()}
    for g in perm:
        setx(g, perm[g])

    def crossed(g, keys):
        """縦の線 p が q より左にあるときの交わりの数 {(p, q): 数}。並びの良し悪しは左右の組だけで決まるので、並べ替えるたびに線を引き直さない。"""
        runs: dict[tuple, list] = {k: [] for k in keys}   # 縦の線 → [(元, 先, 左から入る高さ, 右へ出る高さ)]
        for a, b, ya, h_, yb in plan:
            if ucol[a] == g and ("o", a) in runs and abs(ya - h_) > 0.01:
                runs[("o", a)].append((a, b, ya, h_))
            if ucol[b] == g + 1 and ucol[b] > ucol[a] + 1 and ("i", a) in runs and abs(h_ - yb) > 0.01:
                runs[("i", a)].append((a, b, h_, yb))

        def hit(e, f):   # e の縦の線が f の縦の線より左: e の縦が f の左の横と、f の縦が e の右の横と交わるか、横どうしが重なる
            if e[0] == f[0] or e[1] == f[1]:
                return False
            return (min(e[2:]) + 0.01 < f[2] < max(e[2:]) - 0.01 or min(f[2:]) + 0.01 < e[3] < max(f[2:]) - 0.01 or abs(e[3] - f[2]) < 1.0)
        return {(p, q): len({(e[:2], f[:2]) for e in runs[p] for f in runs[q] if hit(e, f)}) for p in keys for q in keys if p != q}
    for g, keys in perm.items():
        if len(keys) < 2:
            continue
        pair = crossed(g, keys)

        def count(ks, pair=pair):
            return sum(pair[x] for x in itertools.combinations(ks, 2))
        best = (count(keys), list(keys))
        cands = itertools.permutations(keys) if len(keys) <= 4 else [keys[::-1]] + [
            keys[:i] + [keys[j]] + keys[i + 1:j] + [keys[i]] + keys[j + 1:] for i in range(len(keys)) for j in range(i + 1, len(keys))]
        for cand in cands:
            if best[0] == 0:
                break
            v = count(cand)
            if v < best[0]:
                best = (v, list(cand))
        perm[g] = best[1]
        setx(g, best[1])
    edges = [{"u": a, "v": b, "pts": pts_of(a, b, ya, h_, yb), "main": units[a]["area"] == units[b]["area"], "of": pl.edges[(a, b)]}
             for a, b, ya, h_, yb in plan]
    for a, b in sorted(down, key=lambda e: pl.pos[e[0]]):
        fx, fy, fw, fh = front({"x": colx[ucol[a]], "y": yy[a], "w": cols[ucol[a]]["w"], "h": size[a][0], "shape": size[a][1]})
        x0 = fx + fw * 0.5
        edges.append({"u": a, "v": b, "pts": [(x0, fy + fh * (1.0 if size[a][1] == "frame" else D.SHAPE["bottom"][1])), (x0, yy[b])], "main": True, "of": pl.edges[(a, b)], "down": True})
    boxes = {u: {"x": colx[ucol[u]], "y": yy[u], "w": cols[ucol[u]]["w"], "h": size[u][0], "shape": size[u][1], "rows": size[u][2],
                 "col": ucol[u], "area": units[u]["area"], "phase": units[u]["phase"]} for u in units}
    span: dict[str, tuple[float, float]] = {}   # フェーズ → 列の左右の端
    for c, x in zip(cols, colx, strict=True):
        span[c["name"]] = (span.get(c["name"], (x, 0))[0], x + c["w"])
    heads = _ribbon(pl, span, width)
    lay = {"w": width, "h": ymax, "heads": heads, "areas": bands, "boxes": boxes, "edges": edges, "ncol": nc, "gaps": gaps,
           "hidden": [e for a, b in drop for e in pl.edges[(a, b)]] + pl.back, "back": len(pl.back), "inner": pl.inner, "bundle": pl.bundle, "band": None, "font": FONT, "line": z.line, "stacks": stacks}
    if m["cross"]:
        lay["band"] = _band(m, width, ymax + 4, z)
        lay["h"] = lay["band"]["y"] + lay["band"]["h"]
    return lay


BAND_LABEL = "フェーズをまたいで使う成果物"


def _ribbon(pl: _Plan, span: dict[str, tuple[float, float]], width: float) -> list[dict]:
    """上の帯: フェーズの全部を、幅いっぱいに切れ目なく並べる。文書のあるフェーズの矢羽根は自分の列の真上、
    文書の無いフェーズの矢羽根は、列の側に取った同じ幅の空き（pl.room）の真上に来る。span: 文書のあるフェーズの列の左右の端。"""
    names, n = pl.phases, len(pl.phases)
    edge, x = [0.0], 0.0
    for k, p in enumerate(names[:-1]):
        q = names[k + 1]
        if p not in span:
            x += pl.least[k]
        elif q in span:   # 列の間の真ん中。矢の先が次の列に掛からない所まで
            x = max(span[p][1], min((span[p][1] + span[q][0]) / 2, span[q][0] - TIP))
        else:
            x = span[p][1] + ROOM_M
        edge.append(x)
    edge.append(width)
    return [{"name": p, "x": edge[k], "y": 0.0, "w": edge[k + 1] - edge[k], "h": RIB_H, "first": k == 0, "last": k == n - 1, "span": span.get(p)}
            for k, p in enumerate(names)]


def chevron(h: dict) -> list[tuple[float, float]]:
    """矢羽根の輪郭。左端だけは切り込みの無い形。"""
    x, y, b = h["x"], h["y"], h["y"] + h["h"]
    r = h["x"] + h["w"] - (TIP if h["last"] else 0.0)
    return [(x, y), (r, y), (r + TIP, (y + b) / 2), (r, b), (x, b)] + ([] if h["first"] else [(x + TIP, (y + b) / 2)])


def chevron_mid(h: dict) -> float:
    """矢羽根の名前の中心（切り込みと矢の先の間）。"""
    return (h["x"] + (0.0 if h["first"] else TIP) + h["x"] + h["w"] - (TIP if h["last"] else 0.0)) / 2


def _band(m: dict, width: float, y: float, z: Rows) -> dict:
    """下の帯: 名前のあとに、フェーズをまたぐ文書の小さな箱を横に並べる（入らなければ次の行へ）。"""
    lw = D.text_w(BAND_LABEL, FONT) * D.FIT + 6
    x, yy, h = lw, y + 1, FONT * z.line + z.row + 2
    items = {}
    for i in m["cross"]:
        w = D.text_w(_label(m, i), FONT) * D.FIT + 2 * PAD + 1
        if x + w > width and x > lw:
            x, yy = lw, yy + h + 3
        items[i] = {"x": x, "y": yy, "w": min(w, width - lw), "h": h, "shape": "chip", "rows": [{"id": i, "lines": [_label(m, i)], "dy": z.row / 2 + 1, "h": FONT * z.line}]}
        x += w + 5
    return {"y": y, "h": yy + h - y, "label": BAND_LABEL, "label_w": lw, "row_h": h, "boxes": items}


def _cost(lay: dict) -> tuple:
    ln = sum(abs(p[0] - q[0]) + abs(p[1] - q[1]) for e in lay["edges"] for p, q in itertools.pairwise(e["pts"]))
    bends = sum(len(e["pts"]) - 2 for e in lay["edges"])
    return (len(lay["hidden"]) * 6 + len(crossings(lay["edges"])) * 3 + bends * 0.4 + ln / 400,)


def _improve(pl, caps, wcap, stretch, lay, cw, passes: int = 2) -> dict:
    """列の中の並びを隣どうしで入れ替え、交わり・曲がり・長さが減れば採る（同じ目録からは同じ結果）。"""
    order = {k: list(v) for k, v in lay["stacks"].items()}
    best, bc = lay, _cost(lay)
    for _ in range(passes):
        changed = False
        for k in sorted(order, key=str):
            for i in range(len(order[k]) - 1):
                if order[k][i] in pl.pin and order[k][i + 1] in pl.pin:   # 了承の並びは入れ替えない
                    continue
                t = {kk: list(v) for kk, v in order.items()}
                t[k][i], t[k][i + 1] = t[k][i + 1], t[k][i]
                got = _build(pl, caps, wcap, stretch, t, cw)
                c = _cost(got)
                if c < bc:
                    best, bc, order, changed = got, c, t, True
        if not changed:
            break
    return best


def fit(m: dict, W: float, H: float, most: float = 1.2, layers: int = MAX_LAYERS, bundle: bool = False, tight: bool = False,
        like: dict | None = None, quick: bool = False, keep: dict | None = None, plain: bool = False,
        whole: bool = False) -> dict:
    """枠（幅 W・高さ H）に一番大きな字で入る配置。lay["scale"] を掛けると枠に入る（字の大きさは FONT × scale）。
    most: 倍率の上限（文書が少ないときに字を大きくしすぎない）。layers: フェーズの中を分ける列の上限。tight: 行の高さを詰める。
    like: 手本の配置（画面の図）。フェーズの中の列の数と、列の中の上下の順をそろえる。quick: 候補を比べるための見積もり（並びの仕上げをしない）。
    keep: 了承の並びの配置。そこにある文書どうしの上下の順と、そこにあるフェーズの列の数を保つ（足したフェーズの列の数だけを探す）。
    plain: 語を考えずに折った大きさで組む（了承の並びを出すためだけに使う）。whole: 名前を語の途中で折らない幅にする（画面）。"""
    pl = _Plan(m, bundle, _rows(tight), plain, whole)
    if keep and not bundle:
        at = {r["id"]: b["y"] + r["dy"] for b in keep["boxes"].values() for r in b["rows"]}
        pl.pin = {u: min(at[i] for i in x["items"] if i in at) for u, x in pl.units.items() if any(i in at for i in x["items"])}
    layers = 1 if bundle else layers
    if like and not bundle:
        top = {x["id"]: b["y"] + x["dy"] for b in like["boxes"].values() for x in b["rows"]}
        pl.rank = {u: min(top[i] for i in x["items"] if i in top) for u, x in pl.units.items() if any(i in top for i in x["items"])}
    if not pl.units:
        w = 260.0
        band = _band(m, w, 5, pl.z) if m["cross"] else None
        return {"w": w, "h": (band or {}).get("h", 0) + 5, "heads": [], "areas": [], "boxes": {}, "edges": [], "hidden": pl.back, "back": len(pl.back), "inner": [], "bundle": bundle,
                "band": band, "font": FONT, "line": pl.z.line, "stacks": {}, "caps": {}, "scale": min(most, W / w)}

    def score(caps, wcap):
        w, h, drop = _estimate(pl, caps, wcap)
        return (min(most, W / w, H / h) - DROP * drop, -w * h)

    def val(lay):
        return min(most, W / lay["w"], H / lay["h"]) - DROP * len(lay["hidden"]) - 0.002 * len(crossings(lay["edges"]))
    cands, fixed = [], (keep or {}).get("caps", {}) if not bundle else {}
    if pl.rank:   # 列の分け方は手本のまま（たたんで箱が減ったフェーズは、残った数まで）
        n = {p: sum(x["phase"] == p for x in pl.units.values()) for p in pl.used}
        caps = {p: max(1, min(like["caps"].get(p, 1), n[p])) for p in pl.used}
        cands = [(score(caps, wcap), wcap, caps) for wcap in CAPS]
    for wcap in () if pl.rank else CAPS_ALL if bundle else CAPS:   # 列の数を 1 から始め、字が大きくなる・引けない線が減る限り増やす
        caps = {p: fixed.get(p, 1) for p in pl.used}
        cur = score(caps, wcap)
        while True:
            nxt = [(score(dict(caps, **{p: caps[p] + d}), wcap), p, d) for p in pl.used if p not in fixed for d in (1, 2, 3) if caps[p] + d <= layers]
            if not nxt or max(nxt)[0] <= cur:
                break
            cur, p, d = max(nxt)
            caps[p] += d
        cands.append((cur, wcap, caps))
    cands.sort(key=lambda x: (x[0], -x[1]), reverse=True)
    cands = [c for k, c in enumerate(cands) if c[2] not in [x[2] for x in cands[:k]]]
    seen: dict = {}

    def attempt(caps, wcap):
        key = tuple(sorted(caps.items()))
        if key not in seen:
            cw = _widths(pl, caps, sum(_build(pl, caps, wcap)["gaps"]), W, H, most)
            lay = _build(pl, caps, wcap, cw=cw)
            seen[key] = (val(lay), lay, wcap, caps, cw)
        return seen[key]
    best = max((attempt(caps, wcap) for _, wcap, caps in cands[:1 if quick else TRY]), key=lambda x: x[0])
    moved = not bundle and not pl.rank and not quick
    while moved:   # フェーズの列の数を 1 つずつ増減し、字が大きくなれば採る
        moved = False
        for p in [p for p in pl.used if p not in fixed]:
            for d in (1, -1):
                if 1 <= best[3][p] + d <= layers:
                    got = attempt({**best[3], p: best[3][p] + d}, best[2])
                    if got[0] > best[0] + 1e-6:
                        best, moved = got, True
    _, lay, wcap, caps, cw = best
    if not pl.rank and not quick:
        lay = _improve(pl, caps, wcap, (0.0, 0.0), lay, cw)
    sc = min(most, W / lay["w"], H / lay["h"])
    if quick and len(lay["hidden"]) <= len(pl.back):   # 比べるだけのときは余りを配らない（字の大きさは同じ。組む回数を減らす）
        return dict(lay, scale=sc, caps=caps, again={"wcap": wcap, "stretch": (0.0, 0.0), "tight": tight, "rank": pl.rank, "pin": pl.pin})
    stretch = (max(0.0, min(W / sc - lay["w"], 0.3 * lay["w"])), max(0.0, min(H / sc - lay["h"], 0.25 * lay["h"])))
    order = lay["stacks"]
    lay = _build(pl, caps, wcap, stretch, order, cw)
    lay["scale"], lay["caps"] = min(most, W / lay["w"], H / lay["h"]), caps
    lay["again"] = {"wcap": wcap, "stretch": stretch, "tight": tight, "rank": pl.rank, "pin": pl.pin}   # 列の幅だけを変えて組み直すための値（respread）
    return lay


def _mid_word(label: str, lines: list[str]) -> bool:
    """行の切れ目が、語の途中にあるか。"""
    ends, pos = set(itertools.accumulate(len(t) for t in words(label))), 0
    for line in lines[:-1]:
        pos = label.find(line, pos) + len(line)
        if pos not in ends and len(label) - len(label[pos:].lstrip()) not in ends:
            return True
    return False


def respread(p: dict, W: float, H: float, floor: float) -> None:
    """名前が語の途中で折れる箱を減らす（p["lay"] を置き換える）。まず語の切れ目で 1 行多く折り、残る箱は列の幅を配り直す。
    箱の顔ぶれ・列の数・上下の順は変えない。幅を足す列の分は、枠の余りと、新しく語の途中で折れない列から 1 ずつ詰めて出す。
    字が floor を割る・引けない線や線の交わりが増える・崩れが出るときは、その箱は直さない。"""
    lay, m = p["lay"], p["m"]
    if not lay.get("again"):
        return
    again, caps, order = lay["again"], lay["caps"], lay["stacks"]
    wcap, stretch = again["wcap"], again["stretch"]
    pl = _Plan(m, False, _rows(again["tight"]))
    pl.rank, pl.pin = again["rank"], again["pin"]
    pl.words_of = again.get("words", frozenset())
    xs = sorted({round(b["x"], 1) for b in lay["boxes"].values()})
    cols = [[u for u, b in lay["boxes"].items() if round(b["x"], 1) == x] for x in xs]

    def split(one):
        return {r["id"] for b in one["boxes"].values() for r in b["rows"] if _mid_word(_label(m, r["id"]), r["lines"])}

    def build(cw, extra=(0.0, 0.0)):
        got = _build(pl, caps, wcap, extra, order, cw)
        got["scale"] = min(lay["scale"], W / got["w"], H / got["h"])
        return got
    cw = {k: lay["boxes"][us[0]]["w"] for k, us in enumerate(cols)}
    now = build(cw)
    hid, cross = len(now["hidden"]), len(crossings(now["edges"]))

    def fine(got, bad):
        return (got["scale"] * FONT >= floor and len(got["hidden"]) <= hid and len(crossings(got["edges"])) <= cross
                and split(got) <= bad and not problems(got))
    done = False
    for i in sorted(split(now)):   # 幅を広げる前に、語の切れ目で 1 行多く折る（高さが入らなければ、下の幅の配り直しへ）
        bad, before = split(now), pl.words_of
        if i not in bad:
            continue
        pl.words_of = before | {i}
        got = build(cw)
        if fine(got, bad - {i}):
            now, done = got, True
        else:
            pl.words_of = before

    def narrower(w, j, got, bad):
        """列 j を 1 詰めて試す値打ちがあるか（列が狭くならない・ほかの名前が折れるときは、組むまでもない）。"""
        us = cols[j]
        ph = got["boxes"][us[0]]["phase"]
        nw = max(pl.low(ph, pl.layering(ph, caps[ph])["n"]), min(max(pl.want[u] for u in us), w[j] - 1))
        return (nw < got["boxes"][us[0]]["w"] - 0.5
                and all(r["id"] in bad for u in us for r in pl.size(u, nw)[2] if _mid_word(_label(m, r["id"]), r["lines"])))
    while True:
        bad, tries = split(now), []
        for k, us in enumerate(cols):
            for u in us:
                for r in lay["boxes"][u]["rows"]:
                    if r["id"] in bad:   # この行が語の途中で折れなくなる、一番狭い幅
                        for more, add in ((frozenset(), 99), (frozenset([r["id"]]), 0)):   # そのまま ／ 語の切れ目で折り、行の数は今のまま
                            v = next((float(v) for v in range(int(cw[k]) + 1, int(cw[k]) + 40)
                                      for x in pl.size(u, float(v), pl.words_of | more)[2] if x["id"] == r["id"]
                                      if not _mid_word(_label(m, x["id"]), x["lines"]) and len(x["lines"]) <= len(r["lines"]) + add), None)
                            if v:
                                tries.append((v - cw[k], k, v, r["id"], sorted(more)))
        for _, k, v, i, more in sorted(tries):   # 足す幅の小さい箱から直す
            w, before = {**cw, k: v}, pl.words_of
            pl.words_of = before | frozenset(more)
            got = build(w)
            while not fine(got, bad - {i}):
                if got["h"] * floor > H * FONT + 1e-6 or not split(got) <= bad - {i}:   # 列を詰めても直らない（高さは増えるだけ）
                    break
                opts = []
                for j in sorted((j for j in w if j != k and narrower(w, j, got, bad)), key=lambda j: (w[j], j), reverse=True):
                    less = {**w, j: w[j] - 1}
                    one = build(less)
                    if (one["boxes"][cols[j][0]]["w"] < got["boxes"][cols[j][0]]["w"] - 0.5 and split(one) <= bad
                            and len(one["hidden"]) <= hid and one["h"] * floor <= H * FONT):
                        opts.append((one["scale"], less[j], j, less, one))
                        if one["w"] <= got["w"] - 1 + 0.01:   # 詰めた分がそのまま効いた。これより良くはならないので、残りの列は組まない
                            break
                if not opts:
                    break
                *_, w, got = max(opts, key=lambda o: o[:3])
            if fine(got, bad - {i}):
                cw, now, done = w, got, True
                break
            pl.words_of = before
        else:
            break
    if not done:
        return
    sc = now["scale"]
    spare = (max(0.0, min(W / sc - now["w"], stretch[0])), max(0.0, min(H / sc - now["h"], stretch[1])))
    last = build(cw, spare) if spare != (0.0, 0.0) else now
    if not fine(last, split(now)):
        last, spare = now, (0.0, 0.0)
    p["lay"] = dict(last, caps=caps, again=dict(again, stretch=spare, words=pl.words_of))


def carry(m: dict, ref: dict, W: float, H: tuple, floor: float) -> dict | None:
    """m（後で足した線を含む中身）を、ref（その線の無い図）の箱のまとめ方・列の幅・並びのまま組んだ形（plan と同じ形）。
    足した線の通り道の分だけ幅が足りないときは、列の間を均等に詰める（1 か所 CARRY_GAP まで。箱の幅は変えない）。
    ref が分割の図・どの枠の高さにも収まっていない・字が floor を割る・引けない線が増える・崩れが出るときは None。"""
    r = ref["lay"]
    if ref["bundle"] or not r.get("again"):
        return None
    box = ref["m"]["box_of"]
    m = D.fold(m, {i: box[i] for i in m["order"] if box.get(i, i) != i})
    if {(i, len(m["members"][i])) for i in m["order"]} != {(i, len(ref["m"]["members"][i])) for i in ref["m"]["order"]}:
        return None
    again = r["again"]
    pl = _Plan(m, False, _rows(again["tight"]))
    pl.rank, pl.pin = again["rank"], again["pin"]
    pl.words_of = again.get("words", frozenset())
    xs = sorted({round(b["x"], 1) for b in r["boxes"].values()})
    cw = {k: next(b["w"] for b in r["boxes"].values() if round(b["x"], 1) == x) for k, x in enumerate(xs)}
    stretch = again["stretch"]
    lay = _build(pl, r["caps"], again["wcap"], stretch, r["stacks"], cw)
    over = lay["w"] - W * FONT / floor
    if over > 0:
        if over > CARRY_GAP * (len(xs) - 1):
            return None
        stretch = (stretch[0] - over - 0.01, stretch[1])
        lay = _build(pl, r["caps"], again["wcap"], stretch, r["stacks"], cw)
    tall = r["h"] * r["scale"]
    room = [h for h in H if h >= tall - 0.01]
    if not room:   # ref が、どの枠の高さにも収まっていない（データ移行の無い案件など）。同じ並びでは組めない
        return None
    lay["scale"] = min(r["scale"], W / lay["w"], min(room) / lay["h"])
    if lay["scale"] * FONT < floor - 1e-6 or len(lay["hidden"]) > len(r["hidden"]) or problems(lay):
        return None
    return dict(ref, m=m, lay=dict(lay, caps=r["caps"], again=dict(again, stretch=stretch)))


# ---------------------------------------------------------------- 検査
def problems(lay: dict) -> list[str]:
    """図の崩れ: 箱どうしの重なり・線が箱を横切る・字が箱からはみ出す・斜めの線・左へ戻る線。0 件が合格。"""
    out = []
    bx = {**lay["boxes"], **((lay.get("band") or {}).get("boxes") or {})}
    rect = {u: (b["x"], b["y"], b["x"] + b["w"], b["y"] + b["h"]) for u, b in bx.items()}
    for (a, r), (b, s) in itertools.combinations(rect.items(), 2):
        if min(r[2], s[2]) - max(r[0], s[0]) > 0.5 and min(r[3], s[3]) - max(r[1], s[1]) > 0.5:
            out.append(f"箱が重なる: {a} と {b}")
    for e in lay["edges"]:
        for (x1, y1), (x2, y2) in itertools.pairwise(e["pts"]):
            if abs(x1 - x2) > 0.01 and abs(y1 - y2) > 0.01:
                out.append(f"斜めの線: {e['u']} → {e['v']}")
            if x2 < x1 - 0.01:
                out.append(f"左へ戻る線: {e['u']} → {e['v']}")
            for u, r in rect.items():
                if u not in (e["u"], e["v"]) and max(x1, x2) > r[0] + 0.5 and min(x1, x2) < r[2] - 0.5 and max(y1, y2) > r[1] + 0.5 and min(y1, y2) < r[3] - 0.5:
                    out.append(f"線が箱を横切る: {e['u']} → {e['v']} が {u}")
    for h in lay["heads"]:
        if D.text_w(h["name"], FONT) * D.FIT > h["w"] - TIP + 0.01:
            out.append(f"フェーズの名前が入らない: {h['name']}")
        out += [f"矢羽根の下に、ほかのフェーズの箱がある: {h['name']} の下に {u}" for u, b in lay["boxes"].items()
                if b["phase"] != h["name"] and min(b["x"] + b["w"], h["x"] + h["w"]) - max(b["x"], h["x"]) > 0.5]
    for u, b in bx.items():
        fw = front(b)[2]
        for r in b["rows"]:
            if any(D.text_w(t, FONT) > fw - PAD for t in r["lines"]) or r["dy"] + len(r["lines"]) * FONT * lay["line"] > b["h"] + 0.5:
                out.append(f"字が箱からはみ出す: {u}")
        if b["x"] < -0.5 or b["y"] < -0.5 or b["x"] + b["w"] > lay["w"] + 0.5 or b["y"] + b["h"] > lay["h"] + 0.5:
            out.append(f"箱が図の外: {u}")
    return out


# ---------------------------------------------------------------- 1 枚か、全体図と分野ごとの図か
def _area_model(m: dict, area: str) -> dict:
    """1 つの分野の図の中身: その分野の文書と、線でつながる相手（ほかの分野の文書は ext に入る）。"""
    mine = {i for i in m["order"] if m["docs"][i]["area"] == area and m["docs"][i]["phase"] != D.CROSS}
    edges = [e for e in m["edges"] if mine & {e["from"], e["to"]}]
    ext = {x for e in edges for x in (e["from"], e["to"])} - mine
    order = [i for i in m["order"] if i in mine | ext]
    return dict(m, order=order, edges=edges, cross=[], ext=ext)


def _pack(m: dict) -> dict:
    """ほかの分野の文書を、フェーズと分野ごとに 1 つの枠へまとめた中身（その分野の図の字が下限を割るときだけ使う）。"""
    return dict(m, docs={i: dict(d, group="ほかの分野") if i in m["ext"] else d for i, d in m["docs"].items()})


def _loops(m: dict, ids) -> bool:
    """ids を 1 つの箱にすると、引き継ぎが輪になるか（外へ出た線が、ほかの箱を通って戻る）。"""
    ids, dst = set(ids), {}
    for e in m["edges"]:
        dst.setdefault(e["from"], []).append(e["to"])
    todo = [t for i in ids for t in dst.get(i, []) if t not in ids]
    seen = set(todo)
    while todo:
        for t in dst.get(todo.pop(), []):
            if t in ids:
                return True
            if t not in seen:
                seen.add(t)
                todo.append(t)
    return False


def groups(m: dict) -> list[list[str]]:
    """1 つの箱にたためるまとまり: 同じフェーズ・同じ分野の、目録の map_group が同じ文書と、1 つの枠に並ぶ文書（線の無い台帳など）。
    外とのつながりが少ないものから（図から名前が消えて困りにくい順）。フェーズの文書を全部 1 箱に隠すものは最後。"""
    n = {}
    for i in m["order"]:
        n[m["docs"][i]["phase"]] = n.get(m["docs"][i]["phase"], 0) + 1
    by: dict[tuple, list[str]] = {}
    for i in m["order"]:
        d = m["docs"][i]
        if d.get("group") and d["phase"] != D.CROSS:
            by.setdefault((d["phase"], d["area"], d["group"]), []).append(i)
    got = [g for g in by.values() if len(g) > 1]
    taken = {i for g in got for i in g}
    got += [x["items"] for x in _units(m)[0].values() if len(x["items"]) > 1 and not taken & set(x["items"])]
    # 目録で map_keep の文書は隠さない: まとまりの名前の側に置く。2 冊以上あれば、残りはまとまりから外す
    kept = lambda i: bool(m["docs"][i].get("keep"))   # noqa: E731
    got = [g for g in ([*[i for i in g if kept(i)][:1], *[i for i in g if not kept(i)]] for g in got) if len(g) > 1]
    return sorted((g for g in got if not _loops(m, g)), key=lambda g: (len(g) == n[m["docs"][g[0]]["phase"]], sum((e["from"] in g) != (e["to"] in g) for e in m["edges"]), len(g), m["order"].index(g[0])))


def _good(lay: dict, floor: float) -> bool:
    """字が下限以上で、引けない線（後ろ向きを除く）が無い。"""
    return lay["scale"] * FONT >= floor - 0.005 and len(lay["hidden"]) == lay["back"]


def _merges(m: dict) -> list[dict[str, str]]:
    """まとまりの次にたためる 2 箱（同じフェーズ・同じ分野）: [{たたむ文書: 含める箱}]。つながりの多い方の名前を残す。
    つながりが KEEP 本を超える文書（よくたどられる文書）、目録で map_keep の文書、発注元の資料はたたまない。"""
    deg = {i: sum(i in (e["from"], e["to"]) for e in m["edges"]) for i in m["order"]}
    cells: dict[tuple, list[str]] = {}
    for i in m["order"]:
        d = m["docs"][i]
        if d["phase"] != D.CROSS and not d.get("input"):
            cells.setdefault((d["phase"], d["area"]), []).append(i)
    keep = lambda i: (bool(m["docs"][i].get("keep")), deg[i])   # noqa: E731
    pairs = [(a, b) if keep(a) >= keep(b) else (b, a) for ids in cells.values() for a, b in itertools.combinations(ids, 2)]
    return [{b: a} for a, b in pairs if deg[b] <= KEEP and not m["docs"][b].get("keep") and not _loops(m, (a, b))]


def _compact(m: dict, W: float, H: float, floor: float, most: float, like: dict | None = None, whole: bool = False,
             narrow: bool = False) -> dict | None:
    """1 枚のまま場所を作る（親の決定 2026-12-25 の順）: 目録のまとまりを 1 つの箱（「＋2」）にたたむ → 行の高さを詰める →
    同じフェーズ・同じ分野の箱を MORE 組までたたむ。足りる所までの、たたむ数が少ない形。足りなければ None。
    narrow: 行を詰めた上で、箱の幅の下限も下げる（NARROW）。"""
    gs = groups(m)

    def at(fm, folds, tight, quick=False):
        return {"m": fm, "lay": fit(fm, W, H, most, tight=tight, like=like, quick=quick, whole=whole), "bundle": False, "details": {}, "folded": folds, "tight": tight}

    def by_group(n, tight):
        fm, done = m, []
        for g in gs[:n]:
            if not _loops(fm, g):   # 1 組ずつなら良くても、合わせると輪になることがある
                fm, done = D.fold(fm, {i: g[0] for i in g[1:]}), [*done, *g[1:]]
        return at(fm, done, tight)
    levels = ("narrow",) if narrow else (False, True)
    for tight in levels:
        lo, hi, best = (0 if tight else 1), len(gs), by_group(len(gs), tight)
        if not _good(best["lay"], floor):
            continue
        while lo < hi:
            k = (lo + hi) // 2
            got = by_group(k, tight)
            if _good(got["lay"], floor):
                hi, best = k, got
            else:
                lo = k + 1
        return best
    last = levels[-1]
    cur = by_group(len(gs), last)

    def guess(to):   # 組んでみる前の見積もり（字の大きさ）
        pl = _Plan(D.fold(cur["m"], to), False, _rows(last), False, whole)
        n = {p: sum(x["phase"] == p for x in pl.units.values()) for p in pl.used}
        got = [_estimate(pl, {p: min(c, n[p]) for p in pl.used}, wc) for c in (1, 2, 3) for wc in CAPS[1::3]]
        return max(min(W / w, H / h) - DROP * drop for w, h, drop in got)
    for k in range(MORE):
        if cur["lay"]["scale"] * FONT < floor * (1 - (1 - NEAR) * (MORE - k) / MORE):   # 残りの組を全部たたんでも届かない（1 組で字が大きくなるのは 1〜3%）
            return None
        top = sorted(_merges(cur["m"]), key=guess, reverse=True)[:LOOK]
        got = []
        for to in top:   # 1 枚に入ると分かった所で、残りの組は試さない
            got.append(at(D.fold(cur["m"], to), [*cur["folded"], *to], last, quick=True))
            if _good(got[-1]["lay"], floor):
                break
        if not got:
            return None
        cur = max(got, key=lambda x: (len(x["lay"]["hidden"]) == x["lay"]["back"], x["lay"]["scale"]))
        cur = at(cur["m"], cur["folded"], last)   # 選んだ 1 つだけを仕上げる
        if _good(cur["lay"], floor):
            return cur
    return None


def plan(m: dict, W: float, H: float | tuple, floor: float, most: float = 1.2, part_h: float | None = None, like: dict | None = None,
         keep: dict | None = None, whole: bool = False) -> dict:
    """枠（W, H）に描く形。{m: 描く中身, lay: 1 枚目の配置, bundle: 全体図か, details: {分野: {m, lay}}, folded: たたんだ文書, tight: 行を詰めたか}。
    H に高さを並べると、1 冊 1 箱で字が FONT 以上になる最初の高さ、無ければ字が一番大きい高さを採る。
    1 冊ごとの線を引いた 1 枚の字が floor 以上で、引けない線（後ろ向きを除く）が無ければその 1 枚。
    割るときは、一番大きい高さでまとまりをたたみ、行を詰める（_compact）。それでも割るときの備えが、線を束ねた全体図と分野ごとの図（線のある分野だけ）。
    part_h: 分野ごとの図の枠の高さ（冒頭の文が短い分だけ高くとれるとき）。
    like: 手本の図（画面の plan の結果）。同じ文書をたたんだ所から始め、同じ並びで 1 枚に入る形を先に探す。入らなければ、並びを変えてでも字の下限を守る。"""
    if like and not like["bundle"]:
        got = _plan(like["m"], W, H, floor, most, part_h, like["lay"], whole=whole)
        if got:
            return dict(got, folded=[*like["folded"], *got["folded"]])
    return _plan(D.folded(m), W, H, floor, most, part_h, keep=keep, whole=whole)


def _plan(m: dict, W: float, H: float | tuple, floor: float, most: float, part_h: float | None, like: dict | None = None,
          keep: dict | None = None, whole: bool = False) -> dict | None:
    """plan の中身。like（手本の配置）があるときは、1 枚に入らなければ None。"""
    hs = H if isinstance(H, tuple) else (H,)
    best, tight = None, False
    top = fit(m, W, max(hs), most, like=like, whole=whole) if like and len(hs) > 1 else None
    if top and top["boxes"] and not _good(top, floor):   # 一番高い枠でも入らなければ、低い枠は組まない
        hs = (max(hs),)
    for h in hs:
        lay = top if top and h == max(hs) else fit(m, W, h, most, like=like, keep=keep, whole=whole)
        if keep and lay["boxes"] and not _good(lay, floor):   # 順を保つと下限を割るときは、行の高さを詰める。それでも割るなら、順より収まることを採る
            lay, tight = fit(m, W, h, most, tight=True, keep=keep, whole=whole), True
            if not _good(lay, floor):
                lay, tight = fit(m, W, h, most, whole=whole), False
        if not lay["boxes"] or best is None or (_good(lay, floor), lay["scale"]) > (_good(best, floor), best["scale"]):
            best = lay
        if not lay["boxes"] or (_good(lay, floor) and lay["scale"] >= 1.0):
            break
    if not best["boxes"] or _good(best, floor):
        return {"m": m, "lay": best, "bundle": False, "details": {}, "folded": [], "tight": tight}
    H = max(hs)
    got = _compact(m, W, H, floor, most, like, whole)
    if not got and not like:
        got = _compact(m, W, H, floor, most, whole=whole, narrow=True)
    if got or like:
        return got
    details = {}
    for a in m["areas"]:
        sub = _area_model(m, a)
        if sub["edges"]:
            for x, tight in ((sub, False), (sub, True), (_pack(sub), False), (_pack(sub), True)):   # 下限に届いた所で止める
                one = {"m": x, "lay": fit(x, W, part_h or H, most, tight=tight, whole=whole)}
                details[a] = max(details.get(a, one), one, key=lambda d: d["lay"]["scale"])
                if one["lay"]["scale"] * FONT >= floor:
                    break
            else:   # 1 つの分野でも多すぎるときは、近い箱をまとめる
                only = dict(sub, docs={i: m["docs"][i] for i in sub["order"]}, members={i: m["members"][i] for i in sub["order"]})
                details[a] = _compact(only, W, part_h or H, floor, most, whole=whole) or details[a]
    small, folds = m, []   # 全体図も下限を割るときは、行を詰め、まとまりを 1 つの箱に含める（名前は分野ごとの図に出る）
    for g in groups(m):
        small, folds = D.fold(small, {i: g[0] for i in g[1:]}), [*folds, *g[1:]]
    for fm, done, tight in ((m, [], False), (m, [], True), (small, folds, True)):
        lay = fit(fm, W, H, most, bundle=True, tight=tight, whole=whole)
        if lay["scale"] * FONT >= floor:
            break
    return {"m": fm, "lay": lay, "bundle": True, "details": details, "folded": done, "tight": tight}


_WEB: dict = {}


def web_plan(m: dict) -> dict:
    """画面の図の形（_web_plan）。同じ中身の頁の図とスライドで 2 回組まないよう、直前の 1 つを覚える。"""
    if _WEB.get("of") is not m:
        got = _web_plan(m)
        _WEB.clear()
        _WEB.update(of=m, plan=got)
    return _WEB["plan"]


def same_boxes(web: dict, m: dict) -> dict:
    """web（画面の図）の箱のまとめ方を m（線だけが少ない中身）に当てた、手本の形。"""
    box = web["m"]["box_of"]
    return dict(web, m=D.fold(m, {i: box[i] for i in m["order"] if box.get(i, i) != i}))


def _web_plan(m: dict) -> dict:
    """画面の図の形。スライドの図の手本にもなる（スライドは plan の like に渡し、同じ並びにする）。
    列の数と上下の順は、語の折り返しを考えない大きさで決めた形（了承した形。文書が足されていれば、了承の分だけで決める）を保ち、
    その並びのまま、名前を語の途中で折らない幅にする。"""
    base = m.get("settled") or m
    keep = fit(D.folded(base), *WEB, MAX_PX / FONT, plain=True)
    keep = keep if keep["boxes"] else None
    got = plan(m, *WEB, WEB_MIN, most=MAX_PX / FONT, keep=keep, whole=True)
    if got["bundle"]:   # 語を折らない幅では 1 枚に入らないほど箱が多い目録は、図を分けるより、語の中で折ってでも 1 枚にする
        one = plan(m, *WEB, WEB_MIN, most=MAX_PX / FONT, keep=keep)
        got = got if one["bundle"] else one
    return got


def inside(p: dict) -> list[tuple[str, list[str]]]:
    """1 枚目の図で、ほかの文書も含む箱と、含める文書の名前: [(箱の名前, [文書の名前])]。図の左から右、上から下の順。
    箱と違うフェーズの文書は、名前の後にフェーズを付ける。"""
    m, got = p["m"], []
    for _, b, r in sorted(rows(p["lay"]), key=lambda x: (x[1]["shape"] == "chip", x[1]["x"], x[1]["y"] + x[2]["dy"])):
        here = D.head_name(m["phase_of"][r["id"]])   # 分けた版の列は、もとのフェーズとして比べる
        names = [n if D.head_name(m["phase_of"][i]) == here else f"{n}（{D.head_name(m['phase_of'][i])}）"
                 for i, n in m["members"].get(r["id"], []) if i != r["id"]]
        if names:
            got.append((m["docs"][r["id"]]["short"], names))
    return got


def undrawn(p: dict) -> list[dict]:
    """どの図にも線を引けなかった引き継ぎ（後ろ向きを含む。表と文にだけ出る）。"""
    drawn = {(e["from"], e["to"]) for x in ([p, *p["details"].values()]) if not x.get("bundle") for g in x["lay"]["edges"] for e in g["of"]}
    return [e for e in p["m"]["edges"] if (e["from"], e["to"]) not in drawn]


def rows(lay: dict):
    """(単位, 箱, 行) を順に。行は 1 冊の文書。"""
    for u, b in itertools.chain(lay["boxes"].items(), ((lay.get("band") or {}).get("boxes") or {}).items()):
        for r in b["rows"]:
            yield u, b, r


def row_rect(b: dict, r: dict) -> tuple[float, float, float, float]:
    """枠・帯の箱の中の 1 行の四角。"""
    if "dx" in r:
        return b["x"] + r["dx"], b["y"] + r["dy"], r["w"], r["h"]
    if b["shape"] == "chip":
        return b["x"], b["y"], b["w"], b["h"]
    return b["x"], b["y"] + r["dy"], b["w"], r["h"]


def text_at(b: dict, r: dict) -> tuple[float, float]:
    """1 行目の字の左上。"""
    if "dx" in r:
        return b["x"] + r["dx"] + 2.5, b["y"] + r["dy"] + 0.5
    return b["x"] + PAD, b["y"] + r["dy"] + r.get("ty", 0.0)


def focus_lines(m: dict, b: dict, r: dict, doc_id: str) -> list[str]:
    """強調する箱の字。箱に含める文書（自分の箱を持たない）が中心のとき、その名前が同じ行数に入れば入れ替える。"""
    name = next((n for i, n in m["members"].get(r["id"], []) if i == doc_id and i != r["id"]), "")
    if not name:
        return r["lines"]
    label = (re.sub(r"（.*?）", "", name) or name) + f"＋{_more(m, r['id'])}"
    room = (r["w"] - 4) if "dx" in r else front(b)[2] - 2 * PAD
    if max(D.text_w(t.rstrip(), FONT) for t in words(label)) * D.FIT > room:   # 語の途中で折ることになる名前には入れ替えない
        return r["lines"]
    got = wrap(label, room)
    return got if len(got) <= len(r["lines"]) else r["lines"]


def near(m: dict) -> dict[str, list[str]]:
    """文書 → 前後の文書（線を引かないつながりも含む）。"""
    out: dict[str, list[str]] = {i: [] for i in m["order"]}
    for e in m["edges"]:
        for a, b in ((e["from"], e["to"]), (e["to"], e["from"])):
            if b not in out[a]:
                out[a].append(b)
    return out


def hot_edge(e: dict, focus: str | None) -> bool:
    return bool(focus) and any(focus in (x["from"], x["to"]) for x in e["of"])


# ---------------------------------------------------------------- SVG（画面）
CSS_COLORS = {"lane": "color-mix(in srgb,var(--bg2,#f1f2ee) 45%,var(--bg,#fbfbf8))", "ink": "var(--text,#1d2420)", "muted": "var(--muted,#5d6862)", "line": "var(--border,#d5d9d3)",
              "accent": "var(--accent,#2f6b4f)", "tint": "color-mix(in srgb,var(--accent,#2f6b4f) 16%,var(--bg,#fbfbf8))", "paper": "var(--bg,#fbfbf8)"}
MAX_PX = 16.0   # 画面で広げる限り（字の大きさ。px）


def _e(s) -> str:
    return html.escape(str(s), quote=True)


def svg(lay: dict, m: dict, focus: str | None = None, font: str = "", link=None, uid: str = "dm", room: int = 118, label: str = "成果物の関連の図") -> str:
    """画面の図。幅と、窓の高さから room（px。頁の上の帯・図の説明の行）を引いた高さの両方に収まる大きさで出す（縦にも横にも送らない）。
    focus: 強調する文書。link: 文書 → href。文書の g に data-near（前後の文書）、線に data-ends を付け、触れると前後だけを浮かせる（JS）。"""
    c = CSS_COLORS
    W, H = lay["w"] + 4, lay["h"] + 4
    box = box_of(m, focus)
    o = [f'<svg xmlns="http://www.w3.org/2000/svg" class="dm" viewBox="0 0 {W:.1f} {H:.1f}" role="group" aria-label="{_e(label)}" '
         f'style="{font + ";" if font else ""}display:block;margin:0 auto;height:auto;width:min(100%,calc((100vh - {room}px)*{W / H:.4f}),{W * MAX_PX / FONT:.0f}px)">',
         "<defs>" + "".join(f'<marker id="{k}{uid}" viewBox="0 0 10 10" refX="9" refY="5" markerUnits="userSpaceOnUse" markerWidth="{z}" markerHeight="{z}" '
                            f'orient="auto"><path d="M0 0 L10 5 L0 10 z" fill="{col}"/></marker>' for k, z, col in (("am", 7, c["accent"]), ("as", 6, c["muted"])))
         + "</defs>", '<g transform="translate(2,2)">']

    def text(x, y, lines, weight=400, color=c["ink"], anchor="start"):
        return "".join(f'<text x="{x:.1f}" y="{y + FONT * 0.96 + k * FONT * lay["line"]:.1f}" font-size="{FONT:g}" font-weight="{weight}" fill="{color}" '
                       f'text-anchor="{anchor}">{_e(t)}</text>' for k, t in enumerate(lines))
    def path(pts):
        return "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in pts) + " Z"
    for k, a in enumerate(lay["areas"]):
        if k % 2 == 0:
            o.append(f'<rect x="0" y="{a["y"]:.1f}" width="{lay["w"]:.1f}" height="{a["h"]:.1f}" fill="{c["lane"]}"/>')
        if len(lay["areas"]) > 1:
            o.append(text(2, a["y"] + 1, [a["name"]], 700, c["accent"]))
    for h in sorted(lay["heads"], key=lambda h: h["span"] is None):   # 文書の無いフェーズの枠の線を上に重ねる
        o.append(f'<g class="dm-p" data-phase="{_e(h["name"])}"><path d="{path(chevron(h))}" fill="{c["accent"] if h["span"] else c["paper"]}" '
                 f'stroke="{c["paper"] if h["span"] else c["line"]}" stroke-width="{1.4 if h["span"] else 0.8}"/>'
                 + text(chevron_mid(h), 1.5, [h["name"]], 700 if h["span"] else 400, c["paper"] if h["span"] else c["muted"], anchor="middle") + "</g>")
    for e in sorted(lay["edges"], key=lambda e: (hot_edge(e, box), e["main"])):
        hot, main = hot_edge(e, box), e["main"]
        d = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in e["pts"])
        tip = "\n".join(f'{m["docs"][x["from"]]["name"]} → {m["docs"][x["to"]]["name"]}' + (f'：{x["what"]}' if x["what"] else "") for x in e["of"])
        o.append(f'<path class="dm-e" data-ends="{_e(" ".join(sorted({i for x in e["of"] for i in (x["from"], x["to"])})))}" '
                 f'data-pairs="{_e(" ".join(x["from"] + ">" + x["to"] for x in e["of"]))}" d="{d}" fill="none" stroke="{c["accent"] if main or hot else c["muted"]}" '
                 f'stroke-width="{2.4 if hot else 1.5 if main else 0.9}" stroke-linejoin="round" marker-end="url(#{"am" if main or hot else "as"}{uid})"><title>{_e(tip)}</title></path>')
    nb = near(m)
    for u, b in lay["boxes"].items():
        if b["shape"] == "frame":
            o.append(f'<rect class="dm-f" x="{b["x"]:.1f}" y="{b["y"]:.1f}" width="{b["w"]:.1f}" height="{b["h"]:.1f}" rx="2" fill="{c["paper"]}" stroke="{c["line"]}"/>')
            for r in b["rows"][1:]:
                if "dx" not in r:
                    o.append(f'<line x1="{b["x"] + 3:.1f}" x2="{b["x"] + b["w"] - 3:.1f}" y1="{b["y"] + r["dy"]:.1f}" y2="{b["y"] + r["dy"]:.1f}" stroke="{c["line"]}" stroke-width=".7"/>')
    for _u, b, r in rows(lay):
        i = r["id"]
        hot, ext = i == box, i in (m.get("ext") or ())
        if b["shape"] in ("doc", "multi"):
            x, y, w, h = front(b)
            n = 2 if b["shape"] == "multi" else 0
            dash = ' stroke-dasharray="4 3"' if m["docs"][i].get("input") or ext else ""
            g = "".join(f'<path class="{"dm-b" if k == 0 else ""}" d="{D.svg_path(x + k * STACK, y - k * STACK, w, h)}" fill="{c["tint"] if hot else c["paper"]}" '
                        f'stroke="{c["accent"] if hot else c["muted"]}" stroke-width="{2.2 if hot else 0.8}"{dash}/>' for k in range(n, -1, -1))
        else:
            x, y, w, h = row_rect(b, r)
            fill = c["tint"] if hot else c["lane"] if "dx" in r else c["paper"]
            line = c["accent"] if hot else c["line"] if b["shape"] == "chip" else "none"
            g = f'<rect class="dm-b" x="{x + 1:.1f}" y="{y + 0.5:.1f}" width="{w - 2:.1f}" height="{h - 1:.1f}" rx="2" fill="{fill}" stroke="{line}" stroke-width="{2.2 if hot else 0.8}"/>'
        g += text(*text_at(b, r), focus_lines(m, b, r, focus) if hot else r["lines"], 700 if hot else 400, c["muted"] if ext else c["ink"])
        href = link(i) if link else None
        tip = m["docs"][i]["name"] + (f"（{i}）" if i.startswith("DOC-") else "")
        inside = [n for x_, n in m["members"].get(i, []) if x_ != i]
        tip += ("\nこの箱に含める文書: " + "、".join(inside)) if inside else ""
        g = f"<title>{_e(tip)}</title>" + (f'<a href="{_e(href)}">{g}</a>' if href else g)
        o.append(f'<g class="dm-d{" dm-hot" if hot else ""}" data-doc="{_e(i)}" data-near="{_e(" ".join(nb.get(i, [])))}"' + ("" if href else ' tabindex="0"') + f">{g}</g>")
    if lay.get("band"):
        bd = lay["band"]
        o.append(text(0, bd["y"] + 3.5, [bd["label"]], color=c["muted"]))
    return "".join(o) + "</g></svg>"


def box_of(m: dict, doc_id: str | None) -> str | None:
    """文書 → 図で強調する文書（自分の箱が無ければ、含める箱の文書）。"""
    return m["box_of"].get(doc_id, doc_id) if doc_id else None


def key_of(m: dict, doc_id: str) -> str:
    """強調した箱の読み方の文。"""
    at = box_of(m, doc_id)
    if at not in m["docs"]:   # 図に箱の無い文書（成果物定義書など）
        return ""
    if at == doc_id:
        return "太い枠はこの文書。"
    split = "（サブシステム別の版）" if str(doc_id).startswith(f"{at}-SS") else ""
    return f"太い枠は、この文書{split}を含める「{m['docs'][at]['short']}」の箱。"


def legend(lay: dict, where: str = "", split: str = "") -> str:
    """線と「＋2」の読み方の文。その図に実際にある印だけを書く。where: 含めた文書の名前が読める所。split: 分野ごとの図の置き場所（全体図のとき）。"""
    kinds = {e["main"] for e in lay["edges"]}
    line = [t for k, t in ((True, "太い線は同じ分野の中の引き継ぎ"), (False, "細い線は分野をまたぐ引き継ぎ")) if k in kinds]
    if lay["bundle"]:
        line = [f"線はフェーズと分野ごとに束ねた。1 冊ごとの線は{split}分野ごとの図に示す"]
    n = next((t[0][1:] for _, _, r in rows(lay) for t in [re.search(r"＋\d+$", r["lines"][-1])] if t), "")
    more = f"「＋{n}」は、ほかに {n} 冊を含む箱" + (f"（{where}）" if where else "") + "。" if n else ""
    return ("、".join(line) + "。" if line else "") + more


def empty_key(lay: dict) -> str:
    """文書の無いフェーズの読み方の文（全部のフェーズに文書があれば空）。"""
    return "枠だけの矢羽根は、文書の無いフェーズ。" if any(not h["span"] for h in lay["heads"]) else ""


CSS = (
    "svg.dm .dm-d a{cursor:pointer}svg.dm .dm-d,svg.dm .dm-e{transition:opacity .12s}\n"
    "svg.dm.on .dm-d,svg.dm.on .dm-e{opacity:.2}svg.dm.on .dm-f{stroke-opacity:.35}svg.dm.on .dm-d.near,svg.dm.on .dm-e.near{opacity:1}svg.dm.on .dm-e.near{stroke:var(--accent);stroke-width:2}\n"
    "svg.dm .dm-d.me .dm-b{stroke:var(--accent);stroke-width:2}\n"
    # 幅の狭い画面では字が読めなくなるので、縮めずに図の枠の中で横に送る
    "@media (max-width:900px){.fig svg.dm{width:max(100%,900px) !important}}\n"
    "@media print{.fig svg.dm{width:100% !important}}\n"
)

JS = """// 成果物の関連の図: 触れた文書と前後の文書・線だけを浮かせる（data-near・data-pairs）。拡大して開いた図でも効くよう document で受ける
(function () {
  var cur = null, touch = false;
  function off() {
    if (!cur) return;
    cur.svg.classList.remove('on');
    cur.svg.querySelectorAll('.near,.me').forEach(function (x) { x.classList.remove('near', 'me'); });
    cur = null;
  }
  function on(g) {
    if (cur && cur.g === g) return;
    off();
    var svg = g.closest('svg.dm'), id = g.getAttribute('data-doc'), ids = (g.getAttribute('data-near') || '').split(' ');
    svg.querySelectorAll('.dm-d').forEach(function (x) {
      var d = x.getAttribute('data-doc');
      if (d === id) x.classList.add('near', 'me'); else if (ids.indexOf(d) >= 0) x.classList.add('near');
    });
    svg.querySelectorAll('.dm-e').forEach(function (x) {
      if ((x.getAttribute('data-ends') || '').split(' ').indexOf(id) >= 0) x.classList.add('near');
    });
    svg.classList.add('on');
    cur = { svg: svg, g: g };
  }
  function doc(e) { return e.target.closest ? e.target.closest('svg.dm .dm-d') : null; }
  document.addEventListener('pointerdown', function (e) { touch = e.pointerType === 'touch'; }, true);
  document.addEventListener('mouseover', function (e) { if (touch) return; var g = doc(e); if (g) on(g); else off(); });
  document.addEventListener('focusin', function (e) { if (touch) return; var g = doc(e); if (g) on(g); else off(); });
  // 指で触れる画面: 1 回目は前後を浮かせ、2 回目でその文書へ飛ぶ
  document.addEventListener('click', function (e) {
    if (!touch) return;
    var g = doc(e);
    if (!g) { off(); return; }
    if (cur && cur.g === g) return;
    e.preventDefault(); e.stopPropagation(); on(g);
  }, true);
})();
"""


# ---------------------------------------------------------------- PNG（Excel に貼る画像）
def png(lay: dict, m: dict, colors: dict, family: str = "BIZ UDPGothic", scale: float = 2.0) -> bytes | None:
    """配置を PNG に描く。colors は style.yaml の 5 色（doc_style.color）。Pillow と日本語の字体（fc-match）が無ければ None。
    SVG を画像にする道具（pymupdf）は矢じりと長音の字が出なかったので、配置から直に描く。"""
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    ff = D._font_file(family)
    if ff is None:
        return None
    import io
    c = {k: "#" + v for k, v in colors.items()}
    pad = 4.0
    im = Image.new("RGB", (int((lay["w"] + 2 * pad) * scale), int((lay["h"] + 2 * pad) * scale)), c["white"])
    dr = ImageDraw.Draw(im)
    f = ImageFont.truetype(ff[0], int(FONT * scale), index=ff[1])

    def P(x, y):
        return ((x + pad) * scale, (y + pad) * scale)

    def px(v):
        return max(1, round(v * scale))

    def text(x, y, lines, fill, mid=False):
        for k, t in enumerate(lines):
            q = P(x, y + k * FONT * lay["line"])
            dr.text((q[0] - (dr.textlength(t, font=f) / 2 if mid else 0), q[1]), t, font=f, fill=fill)
    for k, a in enumerate(lay["areas"]):
        if k:
            dr.line([P(0, a["y"] - AREA_GAP / 2), P(lay["w"], a["y"] - AREA_GAP / 2)], fill=c["rule"], width=px(0.6))
        if len(lay["areas"]) > 1:
            text(2, a["y"] + 1, [a["name"]], c["indigo"])
    for h in sorted(lay["heads"], key=lambda h: h["span"] is None):
        dr.polygon([P(*q) for q in chevron(h)], fill=c["indigo"] if h["span"] else c["white"], outline=c["white"] if h["span"] else c["rule"], width=px(1.2 if h["span"] else 0.8))
        text(chevron_mid(h), 2, [h["name"]], c["white"] if h["span"] else c["gray"], mid=True)
    for e in sorted(lay["edges"], key=lambda e: e["main"]):
        col = c["indigo"] if e["main"] else c["gray"]
        pts = [P(*q) for q in e["pts"]]
        dr.line(pts, fill=col, width=px(1.4 if e["main"] else 0.7), joint="curve")
        (x1, y1), (x2, y2) = pts[-2], pts[-1]
        a = 6 * scale
        across = abs(x2 - x1) >= abs(y2 - y1)
        dr.polygon([(x2, y2), (x2 - a, y2 - a / 2), (x2 - a, y2 + a / 2)] if across else [(x2, y2), (x2 - a / 2, y2 - a), (x2 + a / 2, y2 - a)], fill=col)
    for b in lay["boxes"].values():
        if b["shape"] == "frame":
            dr.rectangle([P(b["x"], b["y"]), P(b["x"] + b["w"], b["y"] + b["h"])], fill=c["white"], outline=c["rule"], width=px(0.8))
            for r in b["rows"][1:]:
                if "dx" not in r:
                    dr.line([P(b["x"] + 3, b["y"] + r["dy"]), P(b["x"] + b["w"] - 3, b["y"] + r["dy"])], fill=c["rule"], width=1)
    for _u, b, r in rows(lay):
        if b["shape"] in ("doc", "multi"):
            x, y, w, h = front(b)
            for k in range(2 if b["shape"] == "multi" else 0, -1, -1):
                dr.polygon([P(*q) for q in D.outline(x + k * STACK, y - k * STACK, w, h)], fill=c["white"], outline=c["gray"], width=px(0.8))
        elif b["shape"] == "chip" or "dx" in r:
            x, y, w, h = row_rect(b, r)
            dr.rectangle([P(x, y), P(x + w, y + h)], fill=c["white"], outline=c["rule"], width=1)
        text(*text_at(b, r), r["lines"], c["gray"] if r["id"] in (m.get("ext") or ()) else c["ink"])
    if lay.get("band"):
        bd = lay["band"]
        text(0, bd["y"] + 3.5, [bd["label"]], c["gray"])
    buf = io.BytesIO()
    im.save(buf, format="PNG", optimize=False)
    return buf.getvalue()
