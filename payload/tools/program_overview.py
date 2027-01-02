"""program_overview — 全体の関連図。上に業務機能の段、その下に層ごとの横の段。箱 = モジュール、線 = 使う。位置は全部計算で決める。

- 段の中は、呼ぶ順の深さで左から右へ列に分ける。2 箱以上の列は枠で囲み、隣の列へ枠から枠へ 1 本の矢印を引く。入らないときは列の中を 2 行以上に折り、列も減らす
- 隣の段へは、段から段へ 1 本の矢印と「N か所」。画面から API への呼び出しは、宛先の箱へ引く
- 後ろへ戻る線（循環・層の逆向き）だけを赤にし、箱の上の道を通す
- 線を引かなかった組（列や段を飛び越す・同じ列の中・赤い線の置けない所）は、数と一緒に注に書く。どの組も「線」か「注」のどれか 1 つに入る
"""
from __future__ import annotations

import collections
import dataclasses

from program_canvas import EDGE, GRAY, INDIGO, INK, LIGHT, NG, PALE, RULE, Canvas, cut, width, wrap

WIDE, LABEL, LEFT, RIGHT = 1270, 84, 94, 1262             # 図の幅・段の見出しの幅・中身の左と右の端
BOX, GAP, PAD = 46, 8, 8                                # 箱の高さ・箱の間・枠の余白
NEAR, FAR = 40, 110                                     # 列の間（矢印の長さ）の下限と上限
NAME_ROOM, LANE, MOST_RED = 200, 16, 6
BETWEEN = 38                                            # 段の間
PLACES = ("横の線", "段の線", "赤い線", "注")
USES, FIX, UNIT = "使う（矢印の先を読み込む）。数字は読み込む所の数", "直す候補。循環か、層の逆向き（左か上へ戻る線）", "KL = 実コード 1,000 行。枠から出る線は、枠の中のどれかが使うことを示す"
HTTP = "API を呼ぶ（HTTP）"


@dataclasses.dataclass
class Overview:
    canvas: Canvas
    hot: dict[str, tuple]                               # 業務機能 → 押す所 (x, y, 幅, 高さ)
    boxes: dict[str, tuple]                             # モジュール → 箱 (x, y, 幅, 高さ)
    placed: dict[tuple[str, str], str]                  # 使う組 → PLACES のどれか
    notes: list[str]


@dataclasses.dataclass
class Band:
    """層の段。cols は列ごとの、行ごとのモジュール。"""
    name: str
    cols: list[list[list[str]]]
    wide: list[float]                                   # 列の幅（枠を含む）
    gap: float
    red: list[dict] = dataclasses.field(default_factory=list)       # この段の中の、後ろへ戻る組
    lanes: int = 0
    top: float = 0
    high: float = 0

    @property
    def rows(self) -> int:
        return max(len(c) for c in self.cols)

    @property
    def used(self) -> float:
        return sum(self.wide) + self.gap * (len(self.cols) - 1)


def _size(n: int, code: int) -> str:
    return f"{n} 本・{code / 1000:.2f} KL"


def _columns(keys: list[str], ahead: dict[str, set[str]], most: int) -> list[list[str]]:
    """呼ぶ順の深さ（most 列まで）。ahead は前から後ろへ進む組だけなので、輪は無い。"""
    depth = {k: 0 for k in keys}
    for a in keys:                                      # keys は分け方の順。進む組は必ず後ろのモジュールを指す
        for b in ahead.get(a, ()):
            if b in depth:
                depth[b] = max(depth[b], depth[a] + 1)
    return [some for d in range(most) if (some := [k for k in keys if min(depth[k], most - 1) == d])]


def _band(name: str, keys: list[str], ahead: dict, wide: dict[str, float]) -> Band:
    """段の中の列と行。列を減らさず 3 行までで入る形を先に選び、だめなら列を減らす。"""
    def fit(cols, rows):
        cut_ = [[c[i:i + -(-len(c) // rows)] for i in range(0, len(c), -(-len(c) // rows))] for c in cols]
        room = [max(sum(wide[k] for k in row) + GAP * (len(row) - 1) for row in c) + (2 * PAD if sum(map(len, c)) > 1 else 0) for c in cut_]
        return Band(name, cut_, room, NEAR)
    full = len(_columns(keys, ahead, len(keys)))
    for most, rows in [*((m, r) for m in range(full, 0, -1) for r in (1, 2, 3)), *((1, r) for r in range(4, len(keys) + 1))]:
        b = fit(_columns(keys, ahead, most), rows)
        if b.used <= RIGHT - LEFT:
            break
    if len(b.cols) > 1:
        b.gap = min(FAR, NEAR + (RIGHT - LEFT - b.used) / (len(b.cols) - 1))
    return b


def _tile(c: Canvas, x, y, w, name, sub, key, edge=INDIGO, strong=1.3) -> None:
    c.rect(x, y, w, BOX, "white", edge, strong, key=key)
    c.text(x + w / 2, y + 16, cut(name, w - 8, 12, True), 12, True, at="m", room=w - 4)
    c.text(x + w / 2, y + 34, sub, 11, color=GRAY, at="m", room=w - 2)


def _name_rows(name: str) -> list[str]:
    """段の名前を 3 行までに折る。1 字だけの行を残さないよう、行の数が増えない所まで幅を狭める。"""
    room = LABEL - 12
    rows = wrap(name, room, 3, 12.6)
    while len(rows) > 1 and room > 30 and len(less := wrap(name, room - 6, 3, 12.6)) == len(rows) and "".join(less) == name:
        room, rows = room - 6, less
    return rows


def _head(c: Canvas, y: float, h: float, name: str, under: list[str]) -> None:
    c.rect(0, y, WIDE - 1, h, PALE, EDGE, 1, 6)
    c.rect(0, y, LABEL, h, LIGHT, EDGE, 1, 6)
    rows = _name_rows(name)
    at = y + (h - 15 * len(rows) - 13 * len(under)) / 2 + 8
    for t in rows:
        c.text(LABEL / 2, at, t, 12, True, INDIGO, at="m")
        at += 15
    for t in under:
        c.text(LABEL / 2, at, t, 10.5, color=GRAY, at="m")
        at += 13


def _areas(c: Canvas, m: dict, linked: set[str]) -> tuple[dict, float]:
    """業務機能の段。幅は名前の長さで割り、入らなければ折る。"""
    tests, some = collections.Counter(), []
    for got in m["tests"].values():
        for (area, *_), n in got.items():
            tests[area] += n
    for a in m["areas"]:
        mine = [r for r in m["rows"] if r["area"] == a["id"] and r["counted"]]
        size, test = _size(len(mine), sum(r["code"] or 0 for r in mine)), f"試験 {tests[a['id']]} 本"
        some.append((a["id"], cut(a["name"], NAME_ROOM, 12, True), size, test, max(width(cut(a["name"], NAME_ROOM, 12, True), 12, True), width(size, 10.5), width(test, 10.5)) + 12))
    rows: list[list] = [[]]
    for x in some:
        if rows[-1] and sum(z[4] for z in rows[-1]) + x[4] + GAP * len(rows[-1]) > RIGHT - LEFT:
            rows.append([])
        rows[-1].append(x)
    high = 14 + 56 * len(rows) + GAP * (len(rows) - 1)
    _head(c, 0, high, "業務機能", ["押すと移る"])
    hot, y = {}, 7
    for row in rows:
        gap = min(40, (RIGHT - LEFT - sum(z[4] for z in row)) / max(1, len(row) - 1)) if len(rows) == 1 else GAP
        x = LEFT
        for key, name, size, test, w in row:
            strong = key in linked
            c.rect(x, y, w, 56, "white", INDIGO if strong else RULE, 1.5 if strong else 1, key=("業務", key))
            c.text(x + w / 2, y + 12, name, 12, True, at="m", room=w)
            c.text(x + w / 2, y + 29, size, 10.5, color=GRAY, at="m", room=w)
            c.text(x + w / 2, y + 45, test, 10.5, color=GRAY, at="m", room=w)
            hot[key] = (x, y, w, 56)
            x += w + gap
        y += 56 + GAP
    return hot, high


def _legend(c: Canvas, x: float, y: float) -> None:
    c.arrow("例", [(x, y), (x + 40, y)])
    c.text(x + 48, y, USES, 11)
    c.arrow("例", [(x + 40, y + 18), (x, y + 18)], NG, 2.2)
    c.text(x + 48, y + 18, FIX, 11, color=NG)
    c.text(x, y + 36, UNIT, 11, color=GRAY)


class _Slots:
    """段の間の、縦の矢印と字の置き場所。重ならない所を左から探す。"""

    def __init__(self):
        self.taken: list[tuple[float, float]] = []

    def take(self, want: float, room: float) -> float | None:
        for x in [want, *range(LEFT + 10, int(RIGHT - room), 20)]:
            if x + room <= RIGHT and all(x + room < a or x - 12 > b for a, b in self.taken):
                self.taken.append((x - 6, x + room))
                return x
        return None


def overview(m: dict, linked: set[str]) -> Overview:
    """全体の関連図。linked は、押すとファイルの関連図へ移る業務機能（濃い枠）。赤い線が置けなければ、1 本ずつ注に回して描き直す。"""
    inside = [e for e in m["edges"] if e["back"]]
    for keep in range(len(inside), -1, -1):
        got = _draw(m, linked, {(e["a"], e["b"]) for e in inside[:keep]})
        if not got.canvas.bad():
            return got
    return got


def _draw(m: dict, linked: set[str], red: set[tuple[str, str]]) -> Overview:
    info, layer = {x["key"]: x for x in m["modules"]}, {x["key"]: x["layer"] for x in m["modules"]}
    sizes = {k: (sum(r["module"] == k and r["counted"] for r in m["rows"]), sum(r["code"] or 0 for r in m["rows"] if r["module"] == k and r["counted"])) for k in info}
    ahead = collections.defaultdict(set)
    for e in m["edges"]:
        if not e["back"]:
            ahead[e["a"]].add(e["b"])
    wide = {k: min(NAME_ROOM, max(110, width(x["name"], 12, True) + 16, width(_size(*sizes[k]), 11) + 14)) for k, x in info.items()}
    bands = [_band(name, keys, ahead, wide) for name in m["plan"].layers if (keys := [k for k in info if layer[k] == name])]
    col = {k: (n, i, j, len(row) - 1 - at) for n, b in enumerate(bands) for i, c in enumerate(b.cols) for j, row in enumerate(c) for at, k in enumerate(row)}
    placed = {(e["a"], e["b"]): _place(e, col, red) for e in m["edges"]}
    c = Canvas(WIDE)
    hot, y = _areas(c, m, linked)
    y += 10
    free = RIGHT - LEFT - (bands[0].used if bands else 0)
    if bands and free < 530:
        _legend(c, LEFT, y + 10)
        y += 58
    boxes: dict[str, tuple] = {}
    for n, b in enumerate(bands):
        b.red = [e for e in m["edges"] if placed[e["a"], e["b"]] == "赤い線" and col[e["a"]][0] == col[e["b"]][0] == n]
        b.lanes = sum(not _direct(e, col, b) for e in b.red)
        b.top = y
        rows = _name_rows(b.name)
        b.high = max(20 + 2 * PAD + BOX * b.rows + GAP * (b.rows - 1) + (b.lanes * LANE + 6 if b.lanes else 0), 15 * len(rows) + 40)
        y += b.high + BETWEEN
        mine = [k for k in info if layer[k] == b.name]
        total = [sum(sizes[k][i] for k in mine) for i in (0, 1)]
        _head(c, b.top, b.high, b.name, [f"{total[0]} 本", f"{total[1] / 1000:.2f} KL"])
        _fill(c, b, n, info, sizes, wide, boxes, m["edges"], placed, col)
        if n == 0 and free >= 530:
            _legend(c, RIGHT - 510, b.top + b.high / 2 - 18)
    missed = _down(c, m, bands, boxes, placed, col)
    c.h = (bands[-1].top + bands[-1].high if bands else y) + 2
    for e in m["edges"]:                                # 段の間の赤い線が置けなければ、注に回す
        if placed[e["a"], e["b"]] == "段の線" and e["back"]:
            placed[e["a"], e["b"]] = "赤い線"
    return Overview(c, hot, boxes, placed, _notes(m, info, placed, missed))


def _place(e: dict, col: dict, red: set) -> str:
    """組を、線で見せるか注に書くか。col は (段, 列, 行, 行の右からの順)。"""
    (n, i, j, _), (p, q, k, _) = col[e["a"]], col[e["b"]]
    if e["back"]:
        if (e["a"], e["b"]) not in red or (n == p and (j or k)):
            return "注"
        return "赤い線" if n == p else "段の線" if p == n - 1 else "注"
    if n == p:
        return "横の線" if q == i + 1 else "注"
    return "段の線" if p == n + 1 else "注"


def _direct(e: dict, col: dict, b: Band) -> bool:
    """隣の列の 1 箱から、左の列の右端の箱へ、まっすぐ戻せるか。"""
    (_, i, _, _), (_, q, _, last) = col[e["a"]], col[e["b"]]
    return q == i - 1 and last == 0 and b.rows == 1 and b.cols[i][0][0] == e["a"] and b.gap >= 96 and next(x for x in b.red if col[x["a"]][1] == i and col[x["b"]][1] == q) is e


def _fill(c: Canvas, b: Band, n: int, info: dict, sizes: dict, wide: dict, boxes: dict, edges: list, placed: dict, col: dict) -> None:
    """段の中の箱・枠・横の矢印・赤い線。"""
    x, head = LEFT, b.top + 10 + PAD + (b.lanes * LANE + 6 if b.lanes else 0)
    frames = []
    for some, w in zip(b.cols, b.wide):
        many = sum(map(len, some)) > 1
        high = BOX * len(some) + GAP * (len(some) - 1)
        if many:
            c.rect(x, head - PAD, w, high + 2 * PAD, None, RULE, 1, 5)
        for j, row in enumerate(some):
            at = x + (PAD if many else 0)
            for k in row:
                y = head + j * (BOX + GAP)
                _tile(c, at, y, wide[k], info[k]["name"], _size(*sizes[k]), k)
                boxes[k] = (at, y, wide[k], BOX)
                at += wide[k] + GAP
        frames.append((x, x + w))
        x += w + b.gap
    straight = {(col[e["b"]][1], col[e["a"]][1]) for e in b.red if _direct(e, col, b)}
    for i, ((_, a), (z, _)) in enumerate(zip(frames, frames[1:])):
        if any(placed[e["a"], e["b"]] == "横の線" and col[e["a"]][:2] == (n, i) for e in edges):
            y = head + BOX / 2 + (12 if (i, i + 1) in straight else 0)
            c.arrow(("横", n, i), [(a, y), (z, y)])
    lane, used = 0, collections.Counter()
    for e in b.red:
        said = f"{'循環' if e['cycle'] else '逆向き'} {e['n']} か所"
        (xa, ya, wa, _), (xb, yb, wb, _) = boxes[e["a"]], boxes[e["b"]]
        if _direct(e, col, b):
            y, to = ya + BOX / 2 - 11, xb + wb
            edge = frames[col[e["b"]][1]][1]
            c.arrow(("赤", e["a"], e["b"]), [(xa, y), (to, y)], NG, 2.2)
            c.text((edge + xa) / 2, y - 14, said, 11, True, NG, at="m")
            continue
        used.update((e["a"], e["b"]))
        a, z = (xs + w / 2 + (used[k] - 1) * 12 * (1 if used[k] % 2 else -1) for k, xs, w in ((e["a"], xa, wa), (e["b"], xb, wb)))
        y, half = b.top + 11 + lane * LANE, width(said, 11, True) / 2 + 5
        key, mid = ("赤", e["a"], e["b"]), (a + z) / 2
        lane += 1
        c.line(key, (a, ya), (a, y), NG, 2.2)
        side = 1 if z > a else -1
        if abs(a - z) > 2 * half + 12:
            c.line(key, (a, y), (mid - side * half, y), NG, 2.2)
            c.text(mid, y, said, 11, True, NG, at="m")
            c.arrow(key, [(mid + side * half, y), (z, y), (z, yb)], NG, 2.2)
        else:
            c.arrow(key, [(a, y), (z, y), (z, yb)], NG, 2.2)
            c.text(max(a, z) + 6, y, said, 11, True, NG)


def _down(c: Canvas, m: dict, bands: list[Band], boxes: dict, placed: dict, col: dict) -> list[dict]:
    """段から段への矢印。引けなかった API の呼び出しを返す。"""
    missed, slots = [], collections.defaultdict(_Slots)
    done = set()
    for e in m["calls"]:
        n, (p, _, j, _) = col[e["a"]][0], col[e["b"]]
        if p != n + 1 or j:
            missed.append(e)
            continue
        if (n, e["b"]) in done:
            continue
        x, y, w, _ = boxes[e["b"]]
        room = width(HTTP, 11) + 16
        at = next((v for v in (x + w / 2 - 22, x + w / 2 + 22, x + 14, x + w - 14) if v + room <= RIGHT and all(v + room < a or v - 12 > b for a, b in slots[n].taken)), None)
        if at is None:
            missed.append(e)
            continue
        slots[n].taken.append((at - 6, at + room))
        done.add((n, e["b"]))
        top = bands[n].top + bands[n].high
        c.arrow(("API", n, e["b"]), [(at, top), (at, y)])
        c.text(at + 8, top + BETWEEN / 2, HTTP, 11, color=INDIGO)
    for n, (b, d) in enumerate(zip(bands, bands[1:])):
        for back in (False, True):
            some = [e for e in m["edges"] if placed[e["a"], e["b"]] == "段の線" and e["back"] == back and min(col[e["a"]][0], col[e["b"]][0]) == n]
            if not some:
                continue
            said = ("逆向き " if back else "") + f"{sum(e['n'] for e in some)} か所"
            x = slots[n].take(400 + 160 * back, width(said, 11, back) + 18)
            if x is None:
                placed.update({(e["a"], e["b"]): "注" for e in some})
                continue
            way = [(x, b.top + b.high), (x, d.top)]
            c.arrow(("段", n, back), way[::-1] if back else way, NG if back else INDIGO, 2.2 if back else 1.8)
            c.text(x + 10, (way[0][1] + way[1][1]) / 2, said, 11, back, NG if back else INDIGO)
    return missed


def _listed(some: list[dict], info: dict) -> str:
    """「A から B 3・C 2、D から E 1 か所」。"""
    by: dict[str, list[str]] = {}
    for e in some:
        by.setdefault(info[e["a"]]["name"], []).append(f"{info[e['b']]['name']} {e['n']}")
    return "、".join(f"{a} から {'・'.join(to)}" for a, to in by.items()) + " か所"


def _notes(m: dict, info: dict, placed: dict, missed: list[dict]) -> list[str]:
    out, back = [], [e for e in m["edges"] if e["back"]]
    drawn = [e for e in back if placed[e["a"], e["b"]] == "赤い線"]
    hidden = [e for e in back if placed[e["a"], e["b"]] == "注"]
    out.append(f"赤い線（直す候補）は {len(drawn)} 組ある。{_listed(drawn, info)}。" if drawn else "赤い線（直す候補）は無い。" if not hidden else "")
    if hidden:
        out.append(f"場所が無く、赤い線を引いていない直す候補: {_listed(hidden, info)}。")
    if some := [e for e in m["edges"] if not e["back"] and placed[e["a"], e["b"]] == "注"]:
        out.append(f"線を省いた物（隣でない箱や段へ進む読み込み）: {_listed(some, info)}。")
    if missed:
        out.append(f"線を省いた、API の呼び出し: {_listed(missed, info)}。")
    return [x for x in out if x]
