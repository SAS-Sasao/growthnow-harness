"""er_diagram — ER 図（概念・論理・物理）を IE 記法で描く。原本の読み取り・頁分け・配置・線の経路・SVG・PNG・検査。

- 線の端は原本から決める（relations）。子（外部キーを持つ側）の上限は、外部キーが一意か、主キーがその外部キーだけなら 1、ほかは多。
  下限は 0。属性に at_least_one（必ず 1 件以上と言える根拠の文）がある線だけ 1。親の側は、外部キーが必須か主キーなら 1、ほかは 0 か 1
- 実線は、相手の主キーを自分の主キーに含む線。破線は参照だけの線。概念の図は 1 と多だけで、線は全部実線。
  概念の多重度が空か決まった語でない端は「?」と描く（1 と読ませない）
- 配置は「列の並び」で決める。箱を列に積み、線は列と列の間の通り道と、箱と箱の間のすき間だけを通す（箱を横切る線は作りから出ない）。
  並びは、原本の置き場所の欄（設計は crud.yaml の er_layout、概念は data-model.yaml の areas[].er_columns）があればそれに従い、
  無い箱は、線の交わり・長さ・紙からのはみ出しが少ない並びを探して置く（乱数の種は固定。同じ原本なら毎回同じ図になる）
- 論理と物理は同じ頁分け・同じ並び（大きい方の物理で決める）。概念の並びを、論理と物理の始めの並びにする
- A3 横に 80% で刷ると、いちばん小さい字（13.4px）が 8.0pt になる。入らない主題領域は、つながりの強い組に分けて頁を増やす。
  線はどれも 1 度だけ、子のある頁（子がほかの主題領域なら親の頁）に描く

  relations(m) / area_pages(m, 主題領域, physical=…) / star_pages(m, エンティティ) / concept_pages(概念のモデル, 主題領域)
  measure(page) → 交わり・箱の横切り・重なりの数   print_pt(page) → 刷ったときのいちばん小さい字（pt）
  svg(page, 題) / png(page) / png_size(page)       layout_errors(m) → 置き場所の欄と at_least_one の誤り
"""
from __future__ import annotations

import bisect
import dataclasses
import functools
import html
import io
import math
import re

import line_breaks as LB

FS, SMALL, RH = 13.6, 13.4, 20.0        # 字の大きさ（px）と行の高さ
SCALE = 80                               # Excel の印刷の縮尺（%）
PT = 0.75 * SCALE / 100                  # 刷ったときの 1px（pt）
A3, A4 = (1860.0, 1100.0), (1280.0, 700.0)   # 横置きの 1 頁に、シートの見出しの下へ入る図の大きさ（px）
LEGEND = 175.0                           # そのうち、凡例と上下の余白の見込み
BODY_MAX = 880.0                         # 箱の中の行の高さの合計。超えたら箱の中を 2 つ以上の段組みにする
SEP, TRACK = 20.0, 12.0                  # 箱の辺の口の間・通り道の線の間
MARK = 28.0                              # 端の記号に要る長さ
INK, AI, TINT, RULE, GRAY, WHITE = "ink", "indigo", "indigo_light", "rule", "gray", "white"

MARKS = {(1, "1"): "bar bar", (0, "1"): "bar circle", (1, "n"): "foot bar", (0, "n"): "foot circle", (None, "1"): "bar", (None, "n"): "foot", (None, "?"): "unknown"}
WORDS = {(1, "1"): "1", (0, "1"): "0 か 1", (1, "n"): "1 以上", (0, "n"): "0 以上", (None, "1"): "1", (None, "n"): "多", (None, "?"): "?"}


def _s(v) -> str:
    return re.sub(r"\s+", " ", str(v if v is not None else "")).strip()


def tw(t: str, size: float = FS) -> float:
    """字の幅の見積もり（全角 1・半角 0.62）。字体が無い環境でも同じ値になる。"""
    return sum(size * (1.0 if ord(c) > 255 else 0.62) for c in str(t))


def wrap(t: str, width: float, size: float = FS) -> list[str]:
    """名前を幅に収まるように折り返す（切らない）。物理名はできるだけ _ の後で折る。文は LB.wrap で折る。"""
    t = _s(t)
    out = []
    while t and tw(t, size) > width:
        k = 1
        while k < len(t) and tw(t[:k + 1], size) <= width:
            k += 1
        cut = max(t.rfind("_", 0, k), t.rfind(" ", 0, k)) + 1
        k = cut if cut > k * 0.4 else k
        out.append(t[:k])
        t = t[k:]
    out = out + [t] if t or not out else out
    return LB.mend("".join(out), out, width, functools.partial(tw, size=size), f"er:{size}")


def note_lines(t: str, width: float) -> list[str]:
    """凡例の注を、ほかの成果物の文と同じ決まり（語の途中で折らない）で行にする。"""
    return LB.wrap(_s(t), width, functools.partial(tw, size=SMALL), key="er_small", breaks="")


# ---------------------------------------------------------------- 関連（原本の外部キーから）
@dataclasses.dataclass(eq=False)
class Rel:
    child: str
    parent: str
    attrs: list            # 外部キーの属性（複合の主キーを指すときは組）
    targets: list          # attrs と同じ並びの、指す先の列
    child_end: tuple       # (下限, 上限)
    parent_end: tuple
    solid: bool
    reason: str = ""       # 「1 以上」の根拠
    what: str = ""         # 概念の関連の意味
    key: str = ""

    @property
    def name(self) -> str:
        return "・".join(_s(a.get("name")) for a in self.attrs) or self.what


def mult(r: Rel, turn: bool = False) -> str:
    """「0 以上　対　1」（子 対 親）。turn は親 対 子。"""
    a, b = WORDS[r.child_end], WORDS[r.parent_end]
    return f"{b}　対　{a}" if turn else f"{a}　対　{b}"


def line_word(r: Rel) -> str:
    return "実線（依存）" if r.solid else "破線（参照）"


def _attrs(e: dict) -> list[dict]:
    return [a for a in e.get("attributes") or [] if isinstance(a, dict)]


def ends_of(e: dict, group: list[dict]) -> tuple[tuple, tuple, str]:
    """(子の端, 親の端, 「1 以上」の根拠)。"""
    pk = [id(a) for a in _attrs(e) if a.get("pk")]
    one = (len(group) == 1 and bool(group[0].get("unique"))) or (bool(pk) and set(pk) == {id(a) for a in group})
    why = next((_s(a.get("at_least_one")) for a in group if isinstance(a.get("at_least_one"), str) and _s(a.get("at_least_one"))), "")
    must = all(a.get("required") or a.get("pk") for a in group)
    return (1 if why else 0, "1" if one else "n"), (1 if must else 0, "1"), why


def groups_of(m, e: dict) -> list[tuple[dict, list[dict], list[str]]]:
    """外部キーの属性を線ごとにまとめる: (指す先, 属性の組, 指す先の列の組)。複合の主キーの列を 1 つずつ指す属性は、合わせて 1 本。"""
    out: list[tuple[dict, list, list]] = []
    open_: dict[str, list[int]] = {}
    for a in _attrs(e):
        ref = _s(a.get("fk"))
        if not ref:
            continue
        en, _, col = ref.partition(".")
        p = m.entity(en)
        if p is None:
            continue
        pk = {n for x in _attrs(p) if x.get("pk") for n in (_s(x.get("column")), _s(x.get("name")))}
        if len([x for x in _attrs(p) if x.get("pk")]) > 1 and col in pk:
            pid = _s(p.get("id"))
            k = next((k for k in open_.get(pid, []) if col not in out[k][2]), None)
            if k is not None:
                out[k][1].append(a)
                out[k][2].append(col)
                continue
            open_.setdefault(pid, []).append(len(out))
        out.append((p, [a], [col]))
    return out


def relations(m) -> list[Rel]:
    """設計の全部の関連（1 本 = 図の線 1 本 = 表の行 1 行）。並びはエンティティと属性の順。"""
    hit = getattr(m, "_er_rels", None)
    if hit is not None:
        return hit
    out = []
    for e in m.entities:
        for p, group, cols in groups_of(m, e):
            ce, pe, why = ends_of(e, group)
            out.append(Rel(_s(e.get("id")), _s(p.get("id")), group, cols, ce, pe, all(a.get("pk") for a in group), why,
                           key=f"{_s(e.get('id'))}.{'+'.join(_s(a.get('column')) or _s(a.get('name')) for a in group)}"))
    m._er_rels = out
    return out


def lost_relations(m) -> list[Rel]:
    """指す先のエンティティの定義が無い外部キー（図には描けない。一覧の表に行を残すため）。"""
    out = []
    for e in m.entities:
        for a in _attrs(e):
            en, _, col = _s(a.get("fk")).partition(".")
            if en and m.entity(en) is None:
                ce, pe, why = ends_of(e, [a])
                out.append(Rel(_s(e.get("id")), en, [a], [col], ce, pe, bool(a.get("pk")), why, key=f"{_s(e.get('id'))}.{_s(a.get('column')) or _s(a.get('name'))}"))
    return out


def _area_ids(m, aid: str) -> list[str]:
    return [_s(e.get("id")) for e in m.entities if (m.area_of(e)[0] or "その他") == (aid or "その他")]


def area_relations(m, aid: str) -> list[Rel]:
    mine = set(_area_ids(m, aid))
    return [r for r in relations(m) if r.child in mine or r.parent in mine]


def star_relations(m, eid: str) -> list[Rel]:
    """1 つのテーブルに触れる関連。参照する線（自分を指す線を含む）→ 参照される線の順。"""
    rs = relations(m)
    return [r for r in rs if r.child == eid] + [r for r in rs if r.parent == eid and r.child != eid]


def _labels(rels: list[Rel], name_of) -> dict[str, str]:
    """線に外部キーの名前を書くか: 同じ 2 つの間に 2 本以上・自分を指す・名前から相手が分からない。"""
    n: dict[tuple, int] = {}
    for r in rels:
        k = tuple(sorted((r.child, r.parent)))
        n[k] = n.get(k, 0) + 1
    out = {}
    for r in rels:
        nm, who = r.name, name_of(r.parent)
        far = bool(r.attrs) and not any(nm[k:k + 2] in who for k in range(max(1, len(nm) - 1)))
        out[r.key] = nm if n[tuple(sorted((r.child, r.parent)))] > 1 or r.child == r.parent or far else ""
    return out


# ---------------------------------------------------------------- 箱
@dataclasses.dataclass
class Node:
    id: str
    inner: bool
    title: str
    sub: str = ""
    rows: list = dataclasses.field(default_factory=list)    # (印, 名前, 物理名, 型, 主キーか)
    rest: int = 0
    big: bool = False                                        # 概念の箱
    tight: bool = False                                      # 名前の列を狭くする（1 つの箱だけで紙の幅を超えるとき）
    href: str = ""


@functools.lru_cache(maxsize=None)
def _sql_type(t: str) -> str:
    import gen_ddl
    try:
        return gen_ddl.sql_type(t)[0]
    except ValueError:
        return t


def _node(m, i: str, inner: bool, physical: bool, own_area: str = "") -> Node:
    e = m.entity(i)
    nm, tbl, area = _s(e.get("name")), _s(e.get("table")), m.area_of(e)[1]
    if not inner:
        return Node(i, False, f"{nm}（{area}）" if physical else nm, tbl if physical else area, href=f"#id-{i}")
    rows, rest = [], 0
    for a in _attrs(e):
        mark = " ".join(w for w, on in (("PK", a.get("pk")), ("FK", _s(a.get("fk")))) if on)
        if physical:
            rows.append((mark, _s(a.get("name")), _s(a.get("column")), _sql_type(_s(a.get("type"))), bool(a.get("pk"))))
        elif mark or a.get("required"):
            rows.append((mark, _s(a.get("name")), "", "", bool(a.get("pk"))))
        else:
            rest += 1
    rows.sort(key=lambda r: not r[4])
    return Node(i, True, nm, tbl if physical else "", rows, rest, href=f"#id-{i}")


NAME_X, NAME_MAX, COL_MAX, TITLE_MAX = 64.0, 270.0, 300.0, 330.0


def _shape(n: Node, width: float = 0.0, name_w: float = 0.0) -> dict:
    """箱の大きさと中の並び。width・name_w は、同じ列に積む箱とそろえるための下限。"""
    if n.big:
        t = wrap(n.title, TITLE_MAX, 16)
        w = max(230.0, max(tw(x, 16) for x in t) + 40, width)
        return {"w": w, "h": 60.0 + 20 * (len(t) - 1), "title": t, "sub": [], "parts": [], "head": 0.0, "name_w": 0.0}
    if not n.inner:
        t, u = wrap(n.title, 290), wrap(n.sub, 290, SMALL) if n.sub else []
        w = max(130.0, max(max(tw(x) for x in t), max((tw(x, SMALL) for x in u), default=0)) + 26, width)
        return {"w": w, "h": 46.0 + 17 * (len(t) + len(u) - 2 if u else len(t) - 1), "title": t, "sub": u, "parts": [], "head": 0.0, "name_w": 0.0}
    k = 0.55 if n.tight else 1.0
    rows = [{"mark": mk, "name": wrap(nm, NAME_MAX * k), "col": wrap(c, COL_MAX * k) if c else [], "type": ty, "pk": pk} for mk, nm, c, ty, pk in n.rows]
    if n.rest:
        rows.append({"mark": "", "name": [f"ほか {n.rest} 項目"], "col": [], "type": "", "pk": False, "rest": True})
    for r in rows:
        r["h"] = RH + 17 * (max(len(r["name"]), len(r["col"])) - 1)
    nw = max([name_w] + [tw(x) for r in rows for x in r["name"]])
    tail = max((max((tw(x) for x in r["col"]), default=0) + tw(r["type"], SMALL) + 22 for r in rows if r["col"]), default=0.0)
    unit = NAME_X + nw + (18 + tail if tail else 6) + 8
    total = sum(r["h"] for r in rows)
    k = max(1, math.ceil(total / BODY_MAX))
    parts, cur, acc = [], [], 0.0
    for r in rows:
        if cur and acc + r["h"] > total / k + RH and len(parts) < k - 1:
            parts.append(cur)
            cur, acc = [], 0.0
        cur.append(r)
        acc += r["h"]
    parts.append(cur)
    t, u = wrap(n.title, max(TITLE_MAX, unit * k - 24), 14.4), wrap(n.sub, max(TITLE_MAX, unit * k - 24), SMALL) if n.sub else []
    w = max(200.0, unit * k, max(tw(x, 14.4) for x in t) + 24, max((tw(x, SMALL) for x in u), default=0) + 24, width)
    head = 28.0 + 18 * (len(t) - 1) + 18 * len(u)
    body = max(sum(r["h"] for r in p) for p in parts)
    return {"w": w, "h": head + body + 13, "title": t, "sub": u, "parts": parts, "head": head, "name_w": nw}


def _row_y(shape: dict, name: str) -> float | None:
    """列 name の行の真ん中の、箱の上の辺からの位置（段組みの 2 段目より右なら None）。"""
    y, line = shape["head"], False
    for r in shape["parts"][0] if shape["parts"] else []:
        if not r["pk"] and not line:
            y, line = y + 3, True
        if "".join(r["name"]) == name:
            return y + 11
        y += r["h"]
    return None


# ---------------------------------------------------------------- 並びを探す
class _Rand:
    """決まった並びの乱数（版や環境で変わらないよう自前で持つ）。"""

    def __init__(self, seed: int = 20270104):
        self.v = seed

    def next(self) -> float:
        self.v = (self.v * 1103515245 + 12345) % 2147483648
        return self.v / 2147483648

    def pick(self, n: int) -> int:
        return min(n - 1, int(self.next() * n))


def _cross(z: list, cl: list, cr: list) -> int:
    """1 つの通り道の交わりの数。z: 左右を結ぶ線 (左の位置, 右の位置)、cl・cr: 左どうし・右どうしを結ぶ線 (小, 大)。"""
    n = 0
    for i, (a, b) in enumerate(z):
        for c, d in z[:i]:
            if (a - c) * (b - d) < 0:
                n += 1
    for k, cs in ((0, cl), (1, cr)):
        for i, (lo, hi) in enumerate(cs):
            for ln in z:
                if lo < ln[k] < hi:
                    n += 1
            for a, b in cs[:i]:
                if a < lo < b < hi or lo < a < hi < b:
                    n += 1
    return n


def _cost(cols: list[list[str]], size: dict, edges: list, limit, loops: set, hint: dict) -> float:
    at, yc, cx, cw, tall, total = {}, {}, [], [], [], 0.0
    for c, col in enumerate(cols):
        H = sum(size[i][1] for i in col) + 28 * (len(col) - 1)
        y, ys = -H / 2, []
        for r, i in enumerate(col):
            at[i] = (c, r)
            yc[i] = y + size[i][1] / 2
            ys.append(yc[i])
            y += size[i][1] + 28
        cx.append(ys)
        cw.append(max(size[i][0] for i in col))
        tall.append(H + sum(26 for i in col if i in loops))
    n = len(cols)
    z, cl, cr = [[] for _ in range(n + 1)], [[] for _ in range(n + 1)], [[] for _ in range(n + 1)]
    upright, same, passing = set(), [], []
    for a, b, lab in edges:
        (ca, ra), (cb, rb) = at[a], at[b]
        if ca == cb:
            pair = (ca, min(ra, rb))
            if abs(ra - rb) == 1 and pair not in upright and (a if ra < rb else b) not in loops:
                upright.add(pair)
                tall[ca] += 44
                total += 0 if rb < ra else 4
            else:
                same.append((ca, 2 * min(ra, rb) + 1, 2 * max(ra, rb) + 1))
                total += 12 + 0.02 * abs(yc[a] - yc[b])
            continue
        if ca > cb:
            (ca, ra, a), (cb, rb, b) = (cb, rb, b), (ca, ra, a)
        else:
            total += 2.0
        ya, yb = yc[a], yc[b]
        total += abs(ya - yb) * 0.02 + 14 * (cb - ca - 1)
        prev = 2 * ra + 1
        for c in range(ca + 1, cb):
            y = ya + (yb - ya) * (c - ca) / (cb - ca)
            g = bisect.bisect(cx[c], y)
            p = 2 * g + y * 1e-5
            passing.append((c, g - 1))
            z[c].append((prev, p))
            prev = p
        z[cb].append((prev, 2 * rb + 1))
    crosses = sum(1 for p in passing if p in upright)
    for c, lo, hi in same:
        right = sum(1 for ln in z[c + 1] if lo < ln[0] < hi)
        left = sum(1 for ln in z[c] if lo < ln[1] < hi)
        if left < right:
            cr[c].append((lo, hi))
        else:
            cl[c + 1].append((lo, hi))
    for k in range(n + 1):
        crosses += _cross(z[k], cl[k], cr[k])
    width = sum(cw) + sum(72 + 7 * (len(z[k]) + len(cl[k]) + len(cr[k])) for k in range(1, n))
    total += 60 * crosses + 2.0 * max(0.0, width - limit[0]) + width * 0.012
    total += sum(2.0 * max(0.0, H - limit[1]) for H in tall) + max(tall) * 0.07
    hs = [i for i in hint if i in at]
    for k, i in enumerate(hs):
        for j in hs[:k]:
            h, g = hint[i][0] - hint[j][0], at[i][0] - at[j][0]
            if h * g < 0:
                total += 8
            elif (h == 0) != (g == 0):
                total += 1.5
            elif h == 0 and (hint[i][1] - hint[j][1]) * (at[i][1] - at[j][1]) < 0:
                total += 4
    return round(total, 6)


def _arrange(nodes: dict, size: dict, edges: list, fixed: list[list[str]], hint: dict, limit, seed: int = 0) -> list[list[str]]:
    """列の並びを探す。fixed の箱は動かさない。"""
    ids = list(nodes)
    inner = [i for i in ids if nodes[i].inner]
    held = {i for col in fixed for i in col}
    free = [i for i in ids if i not in held]
    loops = {a for a, b, _ in edges if a == b}
    es = [e for e in edges if e[0] != e[1]]
    if held:
        cols = [list(c) for c in fixed if c]
    else:
        up = {i: [b for a, b, _ in es if a == i and nodes[b].inner] for i in inner}
        depth: dict[str, int] = {}

        def dep(i, seen=()):
            if i not in depth:
                if i in seen:
                    return 0
                depth[i] = 1 + max((dep(p, seen + (i,)) for p in up[i]), default=-1)
            return depth[i]
        for i in inner:
            dep(i)
        if hint and all(i in hint for i in inner):
            ks = sorted({hint[i][0] for i in inner})
            depth = {i: ks.index(hint[i][0]) for i in inner}
        cols = [[i for i in inner if depth[i] == d] for d in range(max(depth.values(), default=0) + 1)]
        for c in cols:
            c.sort(key=lambda i: hint.get(i, (0, 0))[1])
        cols = [[]] + [c for c in cols if c] + [[]]
        # つながりの無い箱と高さのあふれた列は、空いた列へ回す
        room = max(limit[1], max(size[i][1] for i in ids))
        k = 1
        while k < len(cols):
            while len(cols[k]) > 1 and sum(size[i][1] + 28 for i in cols[k]) > room + 28:
                if k + 1 == len(cols) or sum(size[i][1] + 28 for i in cols[k + 1]) > room * 0.8:
                    cols.insert(k + 1, [])
                cols[k + 1].insert(0, cols[k].pop())
            k += 1
    where = {i: c for c, col in enumerate(cols) for i in col}
    for i in free:
        if i in where:
            continue
        near = [(where[b if a == i else a], a == i) for a, b, _ in es if i in (a, b) and (b if a == i else a) in where]
        c = near[0][0] + (1 if near[0][1] else -1) if near else 0
        if c < 0:
            cols.insert(0, [])
            where = {k: v + 1 for k, v in where.items()}
            c = 0
        if c >= len(cols):
            cols.append([])
        cols[c].append(i)
        where[i] = c
    cols = [c for c in cols if c]
    if not free or len(ids) < 2:
        return cols
    if not es:
        return cols
    linked = {}
    for a, b, _ in es:
        linked.setdefault(a, []).append(b)
        linked.setdefault(b, []).append(a)
    rnd = _Rand(20270104 + seed)
    cur = _cost(cols, size, es, limit, loops, hint)
    best, best_cols = cur, [list(c) for c in cols]
    steps, quiet = min(6000, 300 + 170 * len(free)), 0
    for step in range(steps):
        temp = 45.0 * (1 - step / steps) ** 2 + 0.3
        quiet += 1
        if quiet > 1500 and step > steps / 2:
            break
        i = free[rnd.pick(len(free))]
        new = [[x for x in c if x != i] for c in cols]
        roll = rnd.next()
        if roll < 0.08:
            new.insert(rnd.pick(len(new) + 1), [i])
        elif roll < 0.25 and len(free) > 1:   # 2 つを入れ替える
            j = free[rnd.pick(len(free))]
            if i == j:
                continue
            new = [[j if x == i else i if x == j else x for x in c] for c in cols]
        else:
            mates = linked.get(i)
            if mates and roll < 0.75:
                m_ = mates[rnd.pick(len(mates))]
                c = next(k for k, col in enumerate(cols) if m_ in col) + (-1, 1, 0)[rnd.pick(3)]
                c = max(0, min(len(new) - 1, c))
            else:
                c = rnd.pick(len(new))
            new[c].insert(rnd.pick(len(new[c]) + 1), i)
        new = [c for c in new if c]
        v = _cost(new, size, es, limit, loops, hint)
        bad = (v - cur) / temp
        if bad <= 0 or rnd.next() * (1 + bad + bad * bad / 2) < 1:   # 指数関数は環境で末尾の桁が変わるので使わない
            cols, cur = new, v
            if v < best - 1e-9:
                best, best_cols, quiet = v, [list(c) for c in new], 0
    return best_cols


# ---------------------------------------------------------------- 線の経路と座標
def _spread(want: list[float], sep: list[float], lo: float = -1e9, hi: float = 1e9, weight: list[float] | None = None) -> list[float]:
    """並びを保ち、間を sep 以上空けて、want にできるだけ近い位置を返す（隣どうしをまとめる単調回帰）。sep[k] は k-1 と k の間。"""
    n = len(want)
    if not n:
        return []
    off, acc = [], 0.0
    for k in range(n):
        acc += sep[k] if k else 0.0
        off.append(acc)
    blocks: list[list[float]] = []
    for k in range(n):
        w = weight[k] if weight else 1.0
        blocks.append([(want[k] - off[k]) * w, w, 1])
        while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
            b = blocks.pop()
            for j in range(3):
                blocks[-1][j] += b[j]
    out = []
    for v, w, c in blocks:
        out += [v / w] * int(c)
    out = [min(max(v, lo), max(lo, hi - off[-1])) + off[k] for k, v in enumerate(out)]
    return out


def _label_lines(t: str) -> list[str]:
    return wrap(t, 150, SMALL) if t else []


class _Router:
    def __init__(self, cols, shapes, edges, limit_h, row_port=None, top=0.0):
        """edges: [(子, 親, 名札, 印)]。row_port: {線の番号: 子の箱の上の辺からの位置}（口を外部キーの行に合わせる）。"""
        self.cols, self.sh, self.edges, self.limit_h, self.row_port, self.top = cols, shapes, edges, limit_h, row_port or {}, top
        self.at = {i: c for c, col in enumerate(cols) for i in col}
        self.lab = [_label_lines(e[2]) for e in edges]
        self.loops: dict[str, list[int]] = {}
        for k, e in enumerate(edges):
            if e[0] == e[1]:
                self.loops.setdefault(e[0], []).append(k)
        self._items()
        self._improve()

    # -- 並び（箱と、列を通り抜ける線）
    def _items(self):
        size = {i: self.sh[i]["h"] for i in self.at}
        yc = {}
        for col in self.cols:
            y = -(sum(size[i] for i in col) + 28 * (len(col) - 1)) / 2
            for i in col:
                yc[i] = y + size[i] / 2
                y += size[i] + 28
        self.items = [[("b", i) for i in col] for col in self.cols]
        self.vert: dict[tuple[str, str], list[int]] = {}
        self.side: dict[int, int] = {}      # 同じ列の中を回る線 → 通り道（右 1・左 0）
        extra: list[list[tuple[float, tuple]]] = [[] for _ in self.cols]
        for k, (a, b, *_) in enumerate(self.edges):
            if a == b:
                continue
            ca, cb = self.at[a], self.at[b]
            if ca == cb:
                col = self.cols[ca]
                ra, rb = col.index(a), col.index(b)
                up, low = (a, b) if ra < rb else (b, a)
                if abs(ra - rb) == 1 and up not in self.loops and k not in self.row_port and self._fits(up, low, k):
                    self.vert.setdefault((up, low), []).append(k)
                else:
                    self.side[k] = 1
                continue
            if ca > cb:
                a, b, ca, cb = b, a, cb, ca
            for c in range(ca + 1, cb):
                extra[c].append((yc[a] + (yc[b] - yc[a]) * (c - ca) / (cb - ca), ("d", k)))
        for c, ds in enumerate(extra):
            for y, d in sorted(ds):
                p = sum(1 for t, i in self.items[c] if t == "b" and yc[i] < y) + sum(1 for t, _ in self.items[c] if t == "d")
                self.items[c].insert(p, d)

    def _fits(self, up, low, k) -> bool:
        ks = self.vert.get((up, low), []) + [k]
        return sum(30 + max((tw(x, SMALL) for x in self.lab[j]), default=0) for j in ks) <= min(self.sh[up]["w"], self.sh[low]["w"]) - 10

    def _links(self):
        """線を通り道ごとの切れ端に分ける: (線の番号, 通り道, 左の端, 右の端)。端は (列, 印)。左どうし・右どうしは side で決める。"""
        out = []
        for k, (a, b, *_) in enumerate(self.edges):
            if a == b or any(k in v for v in self.vert.values()):
                continue
            ca, cb = self.at[a], self.at[b]
            if ca == cb:
                out.append((k, ca + self.side[k], "RL"[self.side[k]], (ca, ("b", a)), (ca, ("b", b))))
                continue
            if ca > cb:
                a, b, ca, cb = b, a, cb, ca
            chain = [(ca, ("b", a))] + [(c, ("d", k)) for c in range(ca + 1, cb)] + [(cb, ("b", b))]
            for u, v in zip(chain, chain[1:]):
                out.append((k, u[0] + 1, "Z", u, v))
        return out

    def _count(self) -> float:
        pos = {(c, it): p for c, its in enumerate(self.items) for p, it in enumerate(its)}
        n = len(self.cols)
        z, cl, cr = [[] for _ in range(n + 1)], [[] for _ in range(n + 1)], [[] for _ in range(n + 1)]
        far = 0.0
        for _, ch, kind, u, v in self._links():
            p, q = pos[u], pos[v]
            if kind == "Z":
                z[ch].append((p, q))
                far += abs(p - q) * 0.01
            else:
                (cl if kind == "L" else cr)[ch].append((min(p, q), max(p, q)))
                far += abs(p - q) * 0.01 + (0.2 if ch in (0, n) else 0)
        tot = sum(_cross(z[k], cl[k], cr[k]) for k in range(n + 1))
        for (up, low), ks in self.vert.items():
            c = self.at[up]
            tot += len(ks) * (pos[(c, ("b", low))] - pos[(c, ("b", up))] - 1)
        return tot + far

    def _improve(self):
        cur = self._count()
        for _ in range(4):
            before = cur
            for k in list(self.side):
                self.side[k] ^= 1
                v = self._count()
                if v < cur - 1e-9:
                    cur = v
                else:
                    self.side[k] ^= 1
            for c, its in enumerate(self.items):
                for d in [x for x in its if x[0] == "d"]:
                    home = self.items[c].index(d)
                    rest = [x for x in self.items[c] if x != d]
                    best = (cur, home)
                    for p in range(len(rest) + 1):
                        self.items[c] = rest[:p] + [d] + rest[p:]
                        v = self._count()
                        if v < best[0] - 1e-9:
                            best = (v, p)
                    cur = best[0]
                    self.items[c] = rest[:best[1]] + [d] + rest[best[1]:]
            if cur > before - 1e-9:
                break

    # -- 口と上下の位置
    def _ports(self):
        """箱の左右の辺の口の並び。{(箱, 辺): [線の番号…]}。交わらない順: 上へ回る線 → 左右へ渡る線 → 下へ回る線。"""
        pos = {(c, it): p for c, its in enumerate(self.items) for p, it in enumerate(its)}
        box: dict[tuple[str, str], list] = {}
        for k, ch, kind, u, v in self._links():
            for me, ot, sd in ((u, v, "r" if kind in "ZL" else "l"), (v, u, "l" if kind in "ZR" else "r")):
                if me[1][0] != "b":
                    continue
                p, q = pos[me], pos[ot]
                key = (1, q, k) if kind == "Z" else (0, -q, -k) if q < p else (2, -q, -k)
                box.setdefault((me[1][1], sd), []).append((key, k, ot))
        self.port = {s: [(k, ot) for _, k, ot in sorted(v, key=lambda t: t[0])] for s, v in box.items()}

    def _gap(self, k: int, at_parent: bool) -> float:
        """口 k と 1 つ上の口の間（名札があれば、その高さの分）。"""
        return max(SEP, 17.0 * len(self.lab[k]) + 7) if at_parent and self.lab[k] else SEP

    def _is_parent(self, k: int, i: str) -> bool:
        return self.edges[k][1] == i

    def _coords(self):
        self._ports()
        h = {i: self.sh[i]["h"] for i in self.at}
        for (i, sd), ps in self.port.items():   # 口が並びきらない箱は高くする
            need = 26 + sum(self._gap(k, self._is_parent(k, i)) for k, _ in ps[1:])
            h[i] = max(h[i], need)
        self.h = h
        tail = {i: 26 + 24 * len(ks) + 17 * max(0, max(len(self.lab[k]) for k in ks) - 1) for i, ks in self.loops.items()}
        seps, heights = [], []
        for c, its in enumerate(self.items):
            sp = [0.0]
            for u, v in zip(its, its[1:]):
                a = h[u[1]] + tail.get(u[1], 0) if u[0] == "b" else 0.0
                if u[0] == v[0] == "b":
                    ks = self.vert.get((u[1], v[1]))
                    g = 72.0 if ks else 26.0
                elif u[0] == v[0]:
                    g = TRACK + 2
                else:
                    g = 24.0
                sp.append(a + g)
            for p, (u, v) in enumerate(zip(its, its[1:]), 1):   # 上下に結ぶ 2 つの箱の間を通る線があるとき
                if v[0] == "d" and u[0] == "b" and any(k[0] == u[1] for k in self.vert):
                    sp[p] = max(sp[p], h[u[1]] + 34)
                if u[0] == "d" and v[0] == "b" and any(k[1] == v[1] for k in self.vert):
                    sp[p] = max(sp[p], 34)
            seps.append(sp)
            last = its[-1]
            heights.append(sum(sp) + (h[last[1]] + tail.get(last[1], 0) if last[0] == "b" else 0))
        room = max(max(heights), min(self.limit_h, max(heights) * 1.12))
        y: dict[tuple[int, tuple], float] = {}
        for c, its in enumerate(self.items):
            t = (room - heights[c]) / 2
            for p, it in enumerate(its):
                t += seps[c][p]
                y[(c, it)] = t
        off: dict[tuple[int, str], float] = {}

        def end_y(k, ref):
            c, it = ref
            return y[ref] + (off[(k, it[1])] if it[0] == "b" else 0.0)

        def set_ports(first=False):
            order = sorted(self.port, key=lambda s: (h[s[0]], s))
            for i, sd in order:
                ps = self.port[(i, sd)]
                c = self.at[i]
                if all(k in self.row_port and self.edges[k][0] == i for k, _ in ps):
                    for k, _ in ps:
                        off[(k, i)] = self.row_port[k]
                    continue
                sep = [0.0] + [self._gap(k, self._is_parent(k, i)) for k, _ in ps[1:]]
                if first:
                    want = [h[i] * (j + 1) / (len(ps) + 1) for j in range(len(ps))]
                else:
                    want = [end_y(k, ot) - y[(c, ("b", i))] for k, ot in ps]
                lo, hi = 13.0, h[i] - 13.0
                for (k, _), v in zip(ps, _spread(want, sep, lo, hi)):
                    off[(k, i)] = v
        for (i, sd), ps in self.port.items():
            for k, _ in ps:
                off[(k, i)] = h[i] / 2
        set_ports(True)
        near: dict[tuple[int, tuple], list] = {}
        for k, _, kind, u, v in self._links():
            if kind == "Z":
                near.setdefault(u, []).append((k, v))
                near.setdefault(v, []).append((k, u))
        n = len(self.cols)
        for turn in range(14):
            order = range(n) if turn % 2 == 0 else range(n - 1, -1, -1)
            for c in order:
                its = self.items[c]
                want, weight = [], []
                for it in its:
                    ls = near.get((c, it), [])
                    if ls:
                        want.append(sum(end_y(k, o) - (off[(k, it[1])] if it[0] == "b" else 0) for k, o in ls) / len(ls))
                        weight.append(float(len(ls)) if it[0] == "b" else 2.0)
                    else:
                        want.append(y[(c, it)])
                        weight.append(0.05)
                hi = room - (heights[c] - sum(seps[c]))
                for it, v in zip(its, _spread(want, seps[c], 0.0, hi, weight)):
                    y[(c, it)] = v
            set_ports()
        self._nudge(y, off, end_y)
        self.y, self.off, self.end_y = y, off, end_y

    def _nudge(self, y, off, end_y) -> None:
        """通り道の左の口と右の口が、別の線なのにほぼ同じ高さにある所をずらす（横の線どうしが重なり、交わらない順に並べられなくなる）。"""
        chan: dict[int, list] = {}
        for k, ch, kind, u, v in self._links():
            if kind == "Z":
                chan.setdefault(ch, []).append((k, u, v))
        for links in chan.values():
            left = {k: end_y(k, u) for k, u, _ in links}
            for k, _, v in links:
                if v[1][0] != "b" or k in self.row_port:
                    continue
                now = end_y(k, v)
                if not any(j != k and abs(z - now) < 6 for j, z in left.items()):
                    continue
                i = v[1][1]
                named = {j: 18 if self.lab[j] and self._is_parent(j, i) else 14 for j, _ in self.port[(i, "l")]}   # 名札は線の上に書く
                mates = [(end_y(j, v), named[j]) for j in named if j != k]
                top = y[v]
                for d in (4, -4, 6, -6, 8, -8, 10, -10, 12, -12):
                    q = now + d
                    if top + 10 <= q <= top + self.h[i] - 10 and all(abs(q - z) >= 6 for j, z in left.items() if j != k) and all(
                            abs(q - z) >= (named[k] if q > z else low) and (q - z) * (now - z) > 0 for z, low in mates):
                        off[(k, i)] += d
                        break

    # -- 通り道の縦の線の並びと、左右の位置
    def _tracks(self):
        n = len(self.cols)
        chan: list[list[dict]] = [[] for _ in range(n + 1)]
        for k, ch, kind, u, v in self._links():
            a, b = self.end_y(k, u), self.end_y(k, v)
            if kind == "Z" and abs(a - b) < 0.6:
                chan[ch].append({"k": k, "u": u, "v": v, "straight": True, "L": [a], "R": [a], "a": a, "b": a})
                self._pin(k, v, a)
                continue
            L, R = ([a], [b]) if kind == "Z" else ([a, b], []) if kind == "L" else ([], [a, b])
            chan[ch].append({"k": k, "u": u, "v": v, "straight": False, "L": L, "R": R, "a": a, "b": b})
        self.chan, self.width, self.zone, self.xs = chan, [], [], []
        for ch, segs in enumerate(chan):
            zl = zr = 6.0
            for s in segs:
                for ref, sd in ((s["u"], "L" if s["L"] else "R"), (s["v"], "R" if s["R"] else "L")):
                    if ref[1][0] != "b":
                        continue
                    w = MARK
                    if self.lab[s["k"]] and self._is_parent(s["k"], ref[1][1]):
                        w += max(tw(x, SMALL) for x in self.lab[s["k"]]) + 10
                    if sd == "L":
                        zl = max(zl, w)
                    else:
                        zr = max(zr, w)
            bent = self._order([s for s in segs if not s["straight"]])
            for s in bent:
                s["track"] = 0
            groups: list[list[dict]] = []
            for s in bent:
                lo, hi = min(s["a"], s["b"]), max(s["a"], s["b"])
                if groups and all(hi + 8 < min(o["a"], o["b"]) or lo - 8 > max(o["a"], o["b"]) for o in groups[-1]):
                    groups[-1].append(s)
                else:
                    groups.append([s])
                s["track"] = len(groups) - 1
            span = TRACK * max(0, len(groups) - 1)
            if not segs:
                w = 40.0 if 0 < ch < n else 0.0
            elif ch == 0:
                zl, w = 4.0, 4.0 + span + zr
            elif ch == n:
                zr, w = 4.0, zl + span + 4.0
            else:
                w = max(zl + span + zr, 72.0 if zl > 6 and zr > 6 else 0.0)
            self.zone.append(zl + (w - zl - span - zr) / 2 if segs else 0.0)
            self.width.append(w)

    def _pin(self, k, v, a):
        """ほぼまっすぐな線の右の端の高さを、左の端 a にぴたりとそろえる（左から順に決めるので、左の端は動かさない）。"""
        if v[1][0] == "b":
            self.off[(k, v[1][1])] = a - self.y[v]
        else:
            self.y[v] = a

    @staticmethod
    def _order(segs: list[dict]) -> list[dict]:
        """縦の線の左右の並び。交わりと、横の線どうしの重なりが少ない順を、入れ替えながら探す。"""
        def hit(y, s):
            lo, hi = min(s["a"], s["b"]), max(s["a"], s["b"])
            return 1.0 if lo + 0.5 < y < hi - 0.5 else 0.0

        def pair(s, t):   # s が左、t が右のとき
            v = sum(hit(y, t) for y in s["R"]) + sum(hit(y, s) for y in t["L"])
            v += sum(50.0 for y in s["R"] for w in t["L"] if abs(y - w) < 5)
            return v
        n = len(segs)
        cost = [[pair(s, t) if s is not t else 0.0 for t in segs] for s in segs]
        order = sorted(range(n), key=lambda i: (segs[i]["a"] + segs[i]["b"], i))
        for _ in range(8):
            moved = False
            for i in list(order):
                rest = [x for x in order if x != i]
                cur = order.index(i)
                run = sum(cost[i][x] for x in rest)
                best, at = None, 0
                vals = [run]
                for x in rest:
                    run += cost[x][i] - cost[i][x]
                    vals.append(run)
                best = min(vals)
                at = min((p for p, v in enumerate(vals) if v <= best + 1e-9), key=lambda p: abs(p - cur))
                if vals[cur] > best + 1e-9:
                    order = rest[:at] + [i] + rest[at:]
                    moved = True
            if not moved:
                break
        return [segs[i] for i in order]

    def run(self) -> dict:
        self._coords()
        self._tracks()
        n = len(self.cols)
        col_w = [max(self.sh[i]["w"] for i in col) for col in self.cols]
        x, col_x, ch_x = 0.0, [], []
        for c in range(n + 1):
            ch_x.append(x)
            x += self.width[c]
            if c < n:
                col_x.append(x)
                x += col_w[c]
        boxes = {}
        for c, col in enumerate(self.cols):
            for i in col:
                w = self.sh[i]["w"]
                sides = {sd for (j, sd) in self.port if j == i}
                slack = col_w[c] - w
                dx = 0.0 if sides == {"l"} else slack if sides == {"r"} else slack / 2
                boxes[i] = {"x": col_x[c] + dx, "y": self.y[(c, ("b", i))], "w": w, "h": self.h[i]}
        lines: dict[int, dict] = {}
        for ch, segs in enumerate(self.chan):
            for s in segs:
                k = s["k"]
                xs = ch_x[ch] + self.zone[ch] + TRACK * s.get("track", 0)
                a, b = self.end_y(k, s["u"]), self.end_y(k, s["v"])
                pts = lines.setdefault(k, {"pts": []})["pts"]
                if s["u"][1][0] == "b" and not pts:
                    bx = boxes[s["u"][1][1]]
                    pts.append((bx["x"] + bx["w"] if s["L"] else bx["x"], a))
                if not s["straight"]:
                    pts += [(xs, a), (xs, b)]
                if s["v"][1][0] == "b":
                    bx = boxes[s["v"][1][1]]
                    pts.append((bx["x"] if s["R"] and s["L"] or s["straight"] else bx["x"] + bx["w"] if s["L"] else bx["x"], b))
        for k, ln in lines.items():
            pts = ln["pts"]
            a, b = self.edges[k][:2]
            if self.at[a] > self.at[b]:
                pts = pts[::-1]
            ln["pts"] = [p for j, p in enumerate(pts) if not (0 < j < len(pts) - 1 and (
                abs(pts[j - 1][0] - p[0]) < .01 and abs(pts[j + 1][0] - p[0]) < .01 or abs(pts[j - 1][1] - p[1]) < .01 and abs(pts[j + 1][1] - p[1]) < .01))]
        for (up, low), ks in self.vert.items():
            u, v = boxes[up], boxes[low]
            lo, hi = max(u["x"], v["x"]), min(u["x"] + u["w"], v["x"] + v["w"])
            need = [30 + max((tw(t, SMALL) for t in self.lab[k]), default=0) for k in ks]
            xx = (lo + hi) / 2 - (sum(need) / 2 - 15 if len(ks) > 1 or self.lab[ks[0]] else 0)
            for k, w in zip(ks, need):
                pts = [(xx, u["y"] + u["h"]), (xx, v["y"])]
                lines[k] = {"pts": pts if self.edges[k][0] == up else pts[::-1]}
                xx += w
        for i, ks in self.loops.items():
            b = boxes[i]
            bot, right = b["y"] + b["h"], b["x"] + b["w"] - 16
            for j, k in enumerate(ks):
                x2 = right - 18 * (len(ks) - 1 - j)
                x1 = right - 18 * (len(ks) - 1) - 44 - 18 * j
                yy = bot + 32 + 22 * j
                lines[k] = {"pts": [(x1, bot), (x1, yy), (x2, yy), (x2, bot)], "loop": True}
        return {"boxes": boxes, "lines": [dict(lines[k], label="".join(self.lab[k]), lab=self.lab[k], k=k) for k in range(len(self.edges))]}


# ---------------------------------------------------------------- 頁
@dataclasses.dataclass
class Page:
    kind: str                    # concept・logical・physical・star
    boxes: dict
    lines: list
    w: float
    h: float
    ops: list
    paper: str = "A3"
    no: int = 1
    of: int = 1
    cols: list = dataclasses.field(default_factory=list)

    def texts(self) -> list[str]:
        """図の字。箱の中で折り返した名前は 1 つにつなぐ。"""
        out, last = [], None
        for o in self.ops:
            if o[0] == "text":
                if o[7] and o[7] == last:
                    out[-1] += o[3]
                else:
                    out.append(o[3])
                last = o[7]
        return out


class _Pen:
    """描く物の一覧（図の座標）。SVG と PNG は、この一覧から同じ形を描く。"""

    def __init__(self):
        self.ops: list[tuple] = []

    def text(self, x, y, t, size=FS, fill=INK, bold=False, anchor="start", run=""):
        self.ops.append(("text", x, y, t, size, fill, (bold, anchor), run))

    def lines(self, x, y, ts, size=FS, fill=INK, bold=False, anchor="start", lh=17.0, run=""):
        for k, t in enumerate(ts):
            self.text(x, y + k * lh, t, size, fill, bold, anchor, run if len(ts) > 1 else "")

    def rect(self, x, y, w, h, fill, stroke, sw, href=""):
        self.ops.append(("rect", x, y, w, h, fill, stroke, sw, href))

    def line(self, pts, sw=1.5, dash=False, stroke=INK):
        self.ops.append(("line", tuple(pts), sw, dash, stroke))

    def circle(self, x, y):
        self.ops.append(("circle", x, y, 5.0, 1.5))

    def mark(self, p, d, marks: str):
        """端の記号。p は箱の辺の点、d は箱から外へ向かう向き。bar は棒、circle は ○、foot は鳥の足、unknown は「?」（まだ決まっていない）。"""
        (x, y), (dx, dy) = p, d
        nx, ny = -dy, dx
        if marks == "unknown":
            cx, cy = x + dx * 14, y + dy * 14
            self.rect(cx - 6, cy - 9, 12, 18, WHITE, WHITE, 1.0)   # 線を切って、字を読めるようにする
            self.text(cx, cy + 5, "?", FS, INK, True, "middle")
            return

        def bar(k):
            self.line([(x + dx * k + nx * 7, y + dy * k + ny * 7), (x + dx * k - nx * 7, y + dy * k - ny * 7)], 1.6)
        first, _, second = marks.partition(" ")
        if first == "foot":
            for q in (7, -7):
                self.line([(x + dx * 14, y + dy * 14), (x + nx * q, y + ny * q)], 1.5)
        else:
            bar(8)
        if second == "bar":
            bar(18 if first == "foot" else 14)
        elif second == "circle":
            k = 20 if first == "foot" else 18
            self.circle(x + dx * k, y + dy * k)


def _dir(p, q):
    dx, dy = q[0] - p[0], q[1] - p[1]
    n = max(abs(dx), abs(dy)) or 1.0
    return dx / n, dy / n


def _draw_box(pen: _Pen, n: Node, s: dict, b: dict):
    x, y, w, h = b["x"], b["y"], b["w"], b["h"]
    if n.big:
        pen.rect(x, y, w, h, TINT, AI, 1.8, n.href)
        pen.lines(x + w / 2, y + h / 2 + 6 - 10 * (len(s["title"]) - 1), s["title"], 16, INK, True, "middle", 20, run=n.id)
        return
    if not n.inner:
        pen.rect(x, y, w, h, WHITE, GRAY, 1.0, n.href)
        k = len(s["title"]) + len(s["sub"])
        yy = y + (h - 17 * k) / 2 + 13 - (0 if k > 1 else 1)
        pen.lines(x + w / 2, yy, s["title"], FS, INK, True, "middle", run=n.id)
        pen.lines(x + w / 2, yy + 17 * len(s["title"]) + 1, s["sub"], SMALL, GRAY, False, "middle", run=n.id + "/sub")
        return
    pen.rect(x, y, w, h, WHITE, AI, 1.8, n.href)
    pen.rect(x, y, w, s["head"], TINT, AI, 1.8)
    pen.lines(x + w / 2, y + 19, s["title"], 14.4, INK, True, "middle", 18, run=n.id)
    pen.lines(x + w / 2, y + 20 + 18 * len(s["title"]), s["sub"], SMALL, GRAY, False, "middle", run=n.id + "/sub")
    unit = w / max(1, len(s["parts"]))
    done = False
    for p, rows in enumerate(s["parts"]):
        x0, yy = x + p * unit, y + s["head"]
        if p:
            pen.line([(x0, y + s["head"]), (x0, y + h)], 1.0, False, AI)
        for r in rows:
            if not r["pk"] and not done:
                pen.line([(x0, yy + 3), (x0 + unit, yy + 3)], 1.0, False, AI)
                yy += 3
                done = True
            run = f"{n.id}/{''.join(r['name'])}"
            pen.text(x0 + 8, yy + 16, r["mark"], SMALL, AI, True) if r["mark"] else None
            pen.lines(x0 + NAME_X, yy + 16, r["name"], SMALL if r.get("rest") else FS, GRAY if r.get("rest") else INK, r["pk"], run=run)
            pen.lines(x0 + NAME_X + s["name_w"] + 18, yy + 16, r["col"], FS, INK, r["pk"], run=run + "/col")
            if r["type"]:
                pen.text(x0 + unit - 8, yy + 16, r["type"], SMALL, GRAY, False, "end")
            yy += r["h"]


def _legend(pen: _Pen, y: float, W: float, kind: str, own: str, other: str, notes: list[str], unknown: bool = False) -> float:
    """凡例。幅に合わせて折り返す。unknown は、端の決まっていない線があるか。返すのは下の端。"""
    x0, right = 14.0, W - 14
    pen.line([(x0, y), (right, y)], 1.0, False, RULE)
    y += 22
    pen.text(x0, y + 5, "凡例", SMALL, INK, True)
    left = x0 + 46
    x = left
    concept = kind == "concept"
    marks = [("bar", "1"), ("foot", "多")] + ([("unknown", "未定")] if unknown else []) if concept else [("bar bar", "1（必ずある）"), ("bar circle", "0 か 1"), ("foot bar", "1 以上"), ("foot circle", "0 以上")]
    for mk, t in marks:
        pen.line([(x, y), (x + 38, y)])
        pen.rect(x + 38, y - 10, 8, 20, TINT, AI, 1.2)
        pen.mark((x + 38, y), (-1, 0), mk)
        pen.text(x + 53, y + 5, t, SMALL)
        x += 53 + tw(t, SMALL) + 26

    def item(width):
        nonlocal x, y
        if x + width > right and x > left:
            x, y = left, y + 26
        at = x
        x += width + 28
        return at
    if not concept:
        for dash, t in ((False, "実線: 相手が無いと成り立たない（相手の主キーを自分の主キーに含む）"), (True, "破線: 相手を参照するだけ")):
            at = item(52 + tw(t, SMALL))
            pen.line([(at, y), (at + 44, y)], 1.5, dash)
            pen.text(at + 52, y + 5, t, SMALL)
    x, y = left, y + 27
    for fill, stroke, sw, t in ((TINT, AI, 1.8, own), (WHITE, GRAY, 1.0, other)):
        if not t:
            continue
        at = item(34 + tw(t, SMALL))
        pen.rect(at, y - 9, 26, 18, fill, stroke, sw)
        pen.text(at + 34, y + 5, t, SMALL)
    for t in notes:
        if x > left and x + tw(t, SMALL) <= right:
            pen.text(item(tw(t, SMALL)), y + 5, t, SMALL, GRAY)
            continue
        for k, ln in enumerate(note_lines(t, right - left)):
            y += 24 if not k else 19
            pen.text(left, y + 5, ln, SMALL, GRAY, run="note" + t[:6])
        x = right
    return y + 16


NOTE_ZERO = "○ の付いた端は「0 件のこともある」。必ず 1 件以上と決めた線だけ、○ を付けない。"
NOTES = {
    "concept": ["線の意味（例: 注文した医療機関）は、関連の一覧にある。0 件があるかと、線の実線・破線の区別は、論理 ER 図で決める。"],
    "logical": [NOTE_ZERO, "項目は、主キー（PK）・外部キー（FK）と、必ず値の入る項目だけ。残りは「ほか N 項目」で、型・桁と一緒にテーブル定義書にある。"],
    "physical": [NOTE_ZERO, "1 行は、論理名・物理名（列の名前）・データベースの型の順。区分の値・必須・説明と、どのテーブルにも付く共通の列・履歴テーブルは、テーブル定義書にある。"],
}


def _compose(kind: str, nodes: dict, rels: list[Rel], labels: dict, cols, *, limit=A3, split=False, row_port=None, heads=None, notes=None) -> Page:
    """列の並びから 1 頁を作る。"""
    shapes = {}
    for col in cols:
        for inner in (True, False):
            got = [_shape(nodes[i]) for i in col if nodes[i].inner == inner]
            w, nw = max((s["w"] for s in got), default=0), max((s["name_w"] for s in got), default=0)
            for i in (i for i in col if nodes[i].inner == inner):
                shapes[i] = _shape(nodes[i], w, nw)
        w = max((shapes[i]["w"] for i in col if nodes[i].inner), default=0)   # 列の位置をそろえて広がった分を、もう一度そろえる
        for i in col:
            if nodes[i].inner:
                shapes[i]["w"] = w
    edges = [(r.child, r.parent, labels.get(r.key, ""), r) for r in rels]
    if row_port is not None:
        edges = [(a, b, t, r) for (a, b), t, r in zip(row_port["pairs"], (labels.get(r.key, "") for r in rels), rels)]
    port = {}
    if row_port is not None and row_port["rows"]:
        for k, (a, b, _, r) in enumerate(edges):
            if a == row_port["center"] and a != b:
                port[k] = _row_y(shapes[a], _s(r.attrs[0].get("name")))
        if any(v is None for v in port.values()):
            port = {}
    legend_h = 150.0 if kind == "star" else 100.0
    got = _Router(cols, shapes, edges, limit[1] - legend_h - 40, port).run()
    xs = [b["x"] for b in got["boxes"].values()] + [p[0] for ln in got["lines"] for p in ln["pts"]]
    ys = [b["y"] for b in got["boxes"].values()] + [p[1] for ln in got["lines"] for p in ln["pts"]]
    dx, dy = 14 - min(xs), (40 if heads else 14) - min(ys)
    boxes = {i: {**b, "x": b["x"] + dx, "y": b["y"] + dy, "inner": nodes[i].inner} for i, b in got["boxes"].items()}
    lines = []
    for ln, r in zip(got["lines"], rels):
        lines.append({"rel": r, "pts": [(x + dx, y + dy) for x, y in ln["pts"]], "label": labels.get(r.key, ""), "lab": ln["lab"], "loop": ln.get("loop", False),
                      "marks": (MARKS[r.child_end], MARKS[r.parent_end])})
    right = max([b["x"] + b["w"] for b in boxes.values()] + [p[0] for ln in lines for p in ln["pts"]]) + 14
    bottom = max([b["y"] + b["h"] for b in boxes.values()] + [p[1] + 20 * len(ln["lab"]) for ln in lines if ln["loop"] for p in ln["pts"][1:3]]
                 + [p[1] for ln in lines for p in ln["pts"]])
    W = max(right, 860.0)
    if right < W:   # 小さい図は凡例の幅の真ん中に置く
        sx = (W - right) / 2
        for b in boxes.values():
            b["x"] += sx
        for ln in lines:
            ln["pts"] = [(x + sx, y) for x, y in ln["pts"]]
    pen = _Pen()
    for c, t in heads or []:
        if c in boxes:
            pen.text(boxes[c]["x"], 22, t, SMALL, GRAY, True)
    for ln in lines:
        _draw_line(pen, ln)
    for i, b in boxes.items():
        _draw_box(pen, nodes[i], shapes[i], b)
    noun = "エンティティ" if kind in ("concept", "logical") else "テーブル"
    own = "このテーブル" if kind == "star" else f"この主題領域の{noun}"
    other = "" if all(b["inner"] for b in boxes.values()) and kind == "star" else "直接つながるテーブル（かっこの中は主題領域）" if kind == "star" else \
        f"ほかの主題領域の{noun}（中身はその領域の図にある）" if not split else f"この頁の外の{noun}（中身は、その主題領域の図か、この主題領域のほかの頁にある）"
    if W > A3[0] and sum(n.inner for n in nodes.values()) == 1 and not any(n.tight for n in nodes.values()):
        return _compose(kind, {i: dataclasses.replace(n, tight=n.inner) for i, n in nodes.items()}, rels, labels, cols,
                        limit=limit, split=split, row_port=row_port, heads=heads, notes=notes)
    lack = sum(1 for r in rels if (None, "?") in (r.child_end, r.parent_end))
    notes = list(notes if notes is not None else NOTES[kind]) + ([f"多重度が決まっていない線が {lack} 本ある（端を「?」と書いた）。"] if lack else [])
    H = _legend(pen, bottom + 26, W, kind, own, other, notes, bool(lack))
    return Page(kind, boxes, lines, W, H, pen.ops, cols=cols)


def _draw_line(pen: _Pen, ln: dict):
    pts, r = ln["pts"], ln["rel"]
    pen.line(pts, 1.5, not r.solid)
    for p, q, mk in ((pts[0], pts[1], ln["marks"][0]), (pts[-1], pts[-2], ln["marks"][1])):
        d = _dir(p, q)
        n = min(24.0, max(abs(q[0] - p[0]), abs(q[1] - p[1])) / 2)
        if not r.solid:   # 端の記号の所は破線でも切らさない
            pen.line([p, (p[0] + d[0] * n, p[1] + d[1] * n)])
        pen.mark(p, d, mk)
    if not ln["lab"]:
        return
    if ln["loop"]:
        pen.lines(pts[2][0], pts[2][1] + 16, ln["lab"], SMALL, INK, False, "end", run=r.key)
        return
    (x, y), d = pts[-1], _dir(pts[-1], pts[-2])
    if d[0]:   # 親の側の横の線の上
        pen.lines(x + d[0] * (MARK + 2), y - 5 - 17 * (len(ln["lab"]) - 1), ln["lab"], SMALL, INK, False, "start" if d[0] > 0 else "end", run=r.key)
    else:
        pen.lines(x + 12, (y + pts[0][1]) / 2 + 5 - 8.5 * (len(ln["lab"]) - 1), ln["lab"], SMALL, INK, run=r.key)


# ---------------------------------------------------------------- 検査
def measure(page: Page) -> dict:
    """図の線を座標から数える: cross 線どうしの交わり / through 箱の横切り / overlap 重なって 1 本に見える所。"""
    hs, vs = [], []
    through = 0
    for k, ln in enumerate(page.lines):
        for (x1, y1), (x2, y2) in zip(ln["pts"], ln["pts"][1:]):
            (hs if abs(y1 - y2) < 0.01 else vs).append((k, min(x1, x2), max(x1, x2), min(y1, y2), max(y1, y2)))
            through += sum(1 for b in page.boxes.values() if min(x1, x2) < b["x"] + b["w"] - 1 and max(x1, x2) > b["x"] + 1
                           and min(y1, y2) < b["y"] + b["h"] - 1 and max(y1, y2) > b["y"] + 1)
    cross = sum(1 for k, a, b, y, _ in hs for j, x, _, c, d in vs if k != j and a < x < b and c < y < d)
    over = sum(1 for n, (k, a, b, y, _) in enumerate(hs) for j, c, d, z, _ in hs[:n] if k != j and abs(y - z) < 3 and min(b, d) - max(a, c) > 1)
    over += sum(1 for n, (k, x, _, a, b) in enumerate(vs) for j, z, _, c, d in vs[:n] if k != j and abs(x - z) < 3 and min(b, d) - max(a, c) > 1)
    return {"cross": cross, "through": through, "overlap": over}


def print_scale(page: Page) -> int:
    """A3 か A4 の横 1 頁に入る縮尺（%）。80 を超えない。"""
    lim = A4 if page.paper == "A4" else A3
    return int(SCALE * min(1.0, lim[0] / page.w, lim[1] / page.h) + 1e-6)


def print_pt(page: Page) -> float:
    return SMALL * 0.75 * print_scale(page) / 100


def warnings_of(page: Page, name: str) -> list[str]:
    got = measure(page)
    out = []
    if got["cross"]:
        out.append(f"{name}: 線の交わりが {got['cross']} か所残った" + ("（置き場所の欄に箱の列と段を書くと減らせる）" if page.kind != "star" else ""))   # 定義書の図の並びは欄で変えられない
    if got["through"] or got["overlap"]:
        out.append(f"{name}: 線が箱を横切る所が {got['through']}、線どうしが重なる所が {got['overlap']} ある")
    if print_pt(page) < 8:
        out.append(f"{name}: 刷ったときの字が {print_pt(page):.1f}pt になる（8pt に届かない）")
    return out


# ---------------------------------------------------------------- 頁分け
def _fits(p: Page) -> bool:
    return p.w <= A3[0] and p.h <= A3[1]


def _bisect(ids: list[str], rels: list[Rel], weight: dict) -> tuple[list[str], list[str]]:
    """つながりの強い組を 2 つに分ける。切る線が少なく、大きさが偏らない分け方を、1 つずつ移しながら探す。"""
    link: dict[str, dict[str, float]] = {i: {} for i in ids}
    outer: dict[str, set] = {}
    for r in rels:
        if r.child in link and r.parent in link:
            if r.child != r.parent:
                for a, b in ((r.child, r.parent), (r.parent, r.child)):
                    link[a][b] = link[a].get(b, 0) + 1
        else:
            i, o = (r.child, r.parent) if r.child in link else (r.parent, r.child)
            outer.setdefault(o, set()).add(i)
    for mates in outer.values():   # 同じ外の相手を持つ箱は、同じ頁にある方がよい
        for a in mates:
            for b in mates:
                if a != b:
                    link[a][b] = link[a].get(b, 0) + 0.3 / len(mates)
    total = sum(weight[i] for i in ids)
    seen, order = set(), []
    for s in sorted(ids, key=lambda i: (len(link[i]), ids.index(i))):   # 端の箱からつながりをたどった順
        queue = [s]
        while queue:
            i = queue.pop(0)
            if i in seen:
                continue
            seen.add(i)
            order.append(i)
            queue += sorted((j for j in link[i] if j not in seen), key=lambda j: (-link[i][j], ids.index(j)))
    left, acc = set(), 0.0
    for i in order[:-1]:
        if left and acc + weight[i] / 2 > total / 2:
            break
        left.add(i)
        acc += weight[i]

    def value(g):
        w = sum(weight[i] for i in g) / total
        return sum(v for i in g for j, v in link[i].items() if j not in g) + 12 * max(0.0, abs(w - 0.5) - 0.12) + 1000 * max(0.0, abs(w - 0.5) - 0.2)
    cur = value(left)
    for _ in range(4 * len(ids)):
        got = []
        for i in ids:
            g = left ^ {i}
            if g and len(g) < len(ids):
                got.append((value(g), ids.index(i), g))
        if not got or min(got)[0] >= cur - 1e-9:
            break
        cur, _, left = min(got, key=lambda t: t[:2])
    return [i for i in ids if i in left], [i for i in ids if i not in left]


def _edges(rels, labels):
    return [(r.child, r.parent, labels.get(r.key, "")) for r in rels]


def _plan(ids: list[str], rels: list[Rel], node_of, kind: str, fixed: list[list[str]], hint: dict, name_of) -> list[tuple]:
    """1 つの主題領域を、A3 横 1 頁に入る組に分ける。返すのは頁ごとの (中の箱, 線, 列の並び)。"""
    labels = _labels(rels, name_of)

    def bulk(inner: list[str], rs: list[Rel]) -> float:
        """箱が占める広さの見積もり（1 頁を 1 とする）。"""
        ids_ = dict.fromkeys(inner + [x for r in rs for x in (r.child, r.parent)])
        got = [(_shape(node_of(i, i in set(inner)))) for i in ids_]
        return sum((s["w"] + 110) * (s["h"] + 32) for s in got) / (A3[0] * (A3[1] - LEGEND))

    def lay(inner: list[str], rs: list[Rel], turns: int = 3) -> Page:
        mine = set(inner)
        nodes = {i: node_of(i, i in mine) for i in dict.fromkeys(inner + [x for r in rs for x in (r.child, r.parent)])}
        size = {i: (s["w"], s["h"]) for i, s in ((i, _shape(n)) for i, n in nodes.items())}
        keep = [c for c in ([i for i in c if i in nodes] for c in fixed) if c]
        room = [A3[0] - 30, A3[1] - LEGEND]
        for turn in range(turns):   # はみ出したら、はみ出した分だけ紙を小さく見て並べ直す
            page = _compose(kind, nodes, rs, labels, _arrange(nodes, size, _edges(rs, labels), keep, hint if turn < 2 else {}, room), split=True)
            if _fits(page) or page.w * page.h > 1.5 * A3[0] * A3[1]:
                break
            room = [room[0] - 1.3 * max(0.0, page.w - A3[0]), room[1] - 1.3 * max(0.0, page.h - A3[1])]
        for seed in range(1, 4 if turns > 1 and _fits(page) else 1):   # 交わりが残ったら、別の始め方でも探す
            n = measure(page)["cross"]
            if not n:
                break
            other = _compose(kind, nodes, rs, labels, _arrange(nodes, size, _edges(rs, labels), keep, hint, room, seed), split=True)
            if _fits(other) and measure(other)["cross"] < n:
                page = other
        return page

    def solve(inner: list[str], rs: list[Rel]) -> list[tuple]:
        few = len(inner) < 2 and len(rs) < 2
        if few or bulk(inner, rs) < 0.95:
            page = lay(inner, rs)
            if few or _fits(page):
                return [(inner, rs, page.cols)]
        if len(inner) > 1:
            groups = _bisect(inner, rs, {i: bulk([i], []) for i in inner})
            home = {i: k for k, g in enumerate(groups) for i in g}
            parts = [(g, [r for r in rs if home.get(r.child, home.get(r.parent)) == k]) for k, g in enumerate(groups)]
        else:   # 1 つの箱に線が多い: 相手の並びを 2 つに分ける
            mates = list(dict.fromkeys(r.child if r.parent == inner[0] else r.parent for r in rs))
            if len(mates) < 2:
                return [(inner, rs, lay(inner, rs).cols)]
            half = set(mates[:(len(mates) + 1) // 2])
            parts = [(inner, [r for r in rs if ((r.child if r.parent == inner[0] else r.parent) in half) == on]) for on in (True, False)]
        return [x for g, q in parts for x in solve(g, q)]

    got = solve(ids, rels)
    tried: set = set()
    while len(got) > 1:   # 小さい頁どうしは、1 頁に入るならまとめる
        pairs = []
        for i, (g, q, _) in enumerate(got):
            for j, (g2, q2, _) in enumerate(got[:i]):
                key = (tuple(g2), len(q2), tuple(g), len(q))
                one = list(dict.fromkeys(g2 + g))
                if key not in tried and len(tried) < 8 and g != g2:
                    v = bulk(one, q2 + q)
                    if v < 0.8:
                        far = len({x for r in q for x in (r.child, r.parent)} & {x for r in q2 for x in (r.child, r.parent)})
                        pairs.append((-far, v, j, i, key, one, q2 + q))
        if not pairs:
            break
        _, _, j, i, key, one, rs = min(pairs, key=lambda t: t[:4])
        tried.add(key)
        one.sort(key=ids.index)
        page = lay(one, rs, 1)
        if _fits(page):
            got[j] = (one, rs, page.cols)
            del got[i]
    return got


def _dm(m):
    """設計のモデルから、概念のモデル（data_model.model）を作る。"""
    import data_model
    if getattr(m, "_er_dm", None) is None:
        m._er_dm = data_model.model({"data-model": m.y.get("req:data-model")})
    return m._er_dm


def _columns(v) -> list[list[str]]:
    return [[_s(i) for i in (c if isinstance(c, list) else [c]) if _s(i)] for c in v] if isinstance(v, list) else []


def _placing(m, aid: str, ids: list[str], rels: list[Rel]) -> tuple[list[list[str]], dict]:
    """(動かさない列の並び, 手掛かりの並び)。設計の置き場所の欄 → 概念の置き場所の欄 → 概念の図の並び（手掛かりだけ）。"""
    near = list(dict.fromkeys(ids + [x for r in rels for x in (r.child, r.parent)]))
    for row in m.items("crud", "er_layout"):
        if _s(row.get("area")) == aid:
            seen: set = set()
            cols = [[i for i in c if i in near and not (i in seen or seen.add(i))] for c in _columns(row.get("columns"))]
            if any(cols):
                return cols, {}
    dm = _dm(m)
    ents = {i: m.concepts_of(m.entity(i))[:1] for i in near}
    con = (dm["area_of"].get(aid) or {}).get("er_columns") or []
    if con:
        return [[i for ce in c for i in near if ents[i] == [ce]] for c in con], {}
    if aid not in dm["area_of"]:
        return [], {}
    pages = concept_pages(dm, aid)
    at = {}
    for n, p in enumerate(pages):
        for c, col in enumerate(p.cols):
            for r, ce in enumerate(col):
                if p.boxes[ce]["inner"]:
                    at[ce] = (n * 100 + c, r)
    hint = {}
    for k, i in enumerate(ids):
        if ents[i] and ents[i][0] in at:
            c, r = at[ents[i][0]]
            hint[i] = (c, r * 100 + k)
    return [], hint


def area_pages(m, aid: str, *, physical: bool) -> list[Page]:
    """主題領域の論理・物理 ER 図。頁分けと並びは、大きい方の物理で 1 度だけ決める。"""
    store = m.__dict__.setdefault("_er_plans", {})
    done = m.__dict__.setdefault("_er_pages", {})
    aid = aid if aid != "その他" else ""
    if (aid, physical) in done:
        return done[(aid, physical)]
    ids, rels = _area_ids(m, aid), area_relations(m, aid)
    if not ids:
        return []
    names = {_s(e.get("id")): _s(e.get("name")) for e in m.entities}
    if aid not in store:
        fixed, hint = _placing(m, aid, ids, rels)
        store[aid] = _plan(ids, rels, lambda i, inner: _node(m, i, inner, True), "physical", fixed, hint, names.get)
    labels = _labels(rels, names.get)
    out = []
    for inner, rs, cols in store[aid]:
        nodes = {i: _node(m, i, i in set(inner), physical) for c in cols for i in c}
        out.append(_compose("physical" if physical else "logical", nodes, rs, labels, cols, split=len(store[aid]) > 1))
    return done.setdefault((aid, physical), _number(out))


def _number(pages: list[Page]) -> list[Page]:
    for k, p in enumerate(pages, 1):
        p.no, p.of = k, len(pages)
    return pages


def concept_pages(dm: dict, aid: str) -> list[Page]:
    """概念のデータモデルの、主題領域ごとの図。名前と 1・多 だけ。"""
    import data_model as DM
    done = dm.setdefault("_er_pages", {})
    if aid in done:
        return done[aid]
    a = dm["area_of"].get(aid)
    if not a or not a["ents"]:
        return []
    mine, ents = list(a["ents"]), dm["ents"]
    rels = []
    for k, r in enumerate(dm["rels"]):
        if r["a"] not in mine and r["b"] not in mine:
            continue
        child, parent = DM._direction(r["a"], r["b"], r["card"])
        ea, eb = DM.ends(r["card"])
        lc, lp = (ea, eb) if child == r["a"] else (eb, ea)
        if r["a"] == r["b"] and lp == "多":
            lc, lp = lp, lc
        end = lambda t: (None, {"1": "1", "多": "n"}.get(t, "?"))   # noqa: E731
        rels.append(Rel(child, parent, [], [], end(lc), end(lp), True, what=r["what"], key=f"{r['a']}>{r['b']}#{k}"))

    def node(i, inner):
        e = ents[i]
        if inner:
            return Node(i, True, e["label"], big=True, href=f"#id-{i}")
        return Node(i, False, e["label"], dm["area_of"].get(e["area"], {}).get("name") or "主題領域が未記入", href=f"#id-{i}")
    name_of = lambda i: ents[i]["name"]   # noqa: E731
    seen: set = set()
    known = set(mine) | {x for r in rels for x in (r.child, r.parent)}
    fixed = [[i for i in c if i in known and not (i in seen or seen.add(i))] for c in a.get("er_columns") or []]
    plan = _plan(mine, rels, node, "concept", fixed if any(fixed) else [], {}, name_of)
    labels = _labels(rels, name_of)
    out = [_compose("concept", {i: node(i, i in set(inner)) for c in cols for i in c}, rs, labels, cols, split=len(plan) > 1) for inner, rs, cols in plan]
    for p in out:
        p.paper = "A4" if all(q.w <= A4[0] and q.h <= A4[1] for q in out) else "A3"
    return done.setdefault(aid, _number(out))


def star_pages(m, eid: str) -> list[Page]:
    """テーブル定義書の図: 真ん中にこのテーブル、左に参照する先、右に参照してくる元。左右の並びを口の順に合わせて、線の交わりを減らす。"""
    names = {_s(e.get("id")): _s(e.get("name")) for e in m.entities}
    rels = star_relations(m, eid)
    order = {id(a): k for k, a in enumerate(sorted(_attrs(m.entity(eid)), key=lambda a: not a.get("pk")))}   # 箱の中の行の順
    own = [r for r in rels if r.child == r.parent]
    left = sorted((r for r in rels if r.child == eid and r.parent != eid), key=lambda r: order[id(r.attrs[0])])
    right = [r for r in rels if r.child != eid]
    labels = _labels(rels, names.get)

    def groups(rs, who):
        out: dict[str, list[Rel]] = {}
        for r in rs:
            out.setdefault(who(r), []).append(r)
        return list(out.items())
    gl, gr = groups(left, lambda r: r.parent), groups(right, lambda r: r.child)

    def pages(gs, room=900.0):
        out, cur, acc = [], [], 0.0
        for i, rs in gs:
            h = max(_shape(_node(m, i, False, True))["h"], 26 + SEP * 1.3 * (len(rs) - 1)) + 26
            if cur and acc + h > room:
                out.append(cur)
                cur, acc = [], 0.0
            cur.append((i, rs))
            acc += h
        return out + [cur] if cur else out
    pl, pr = pages(gl), pages(gr)
    out = []
    for k in range(max(1, len(pl), len(pr))):
        lg, rg = pl[k] if k < len(pl) else [], pr[k] if k < len(pr) else []
        rs = [r for _, q in lg for r in q] + (own if k == 0 else []) + [r for _, q in rg for r in q]
        flat = [r for _, q in lg for r in q]
        rows = [order[id(r.attrs[0])] for r in flat]
        straight = rows == sorted(rows)   # 相手ごとにまとめても行の順が崩れない → 線を外部キーの行から出す
        lab = dict(labels)
        if not straight or _shape(_node(m, eid, True, True))["parts"][1:]:
            lab.update({r.key: r.name for r in flat})
        nodes = {eid: _node(m, eid, True, True)}
        nodes[eid].href = ""
        for sd, g in (("L", lg), ("R", rg)):
            for i, _ in g:
                n = _node(m, i, False, True)
                n.href = ""
                nodes[f"{sd}:{i}"] = dataclasses.replace(n, id=f"{sd}:{i}")
        cols = [c for c in ([f"L:{i}" for i, _ in lg], [eid], [f"R:{i}" for i, _ in rg]) if c]
        pairs = [(eid, f"L:{r.parent}") if r.parent != eid else (f"R:{r.child}", eid) if r.child != eid else (eid, eid) for r in rs]
        note = ["1 行は、論理名・物理名（列の名前）・データベースの型の順。" + ("左の線は、外部キーの列の行から出る。" if lg and straight else "") + _pointed(m, eid, rg), NOTE_ZERO]
        heads = ([(cols[0][0], "このテーブルが参照する")] if lg else []) + ([(cols[-1][0], "このテーブルを参照する")] if rg else [])
        page = _compose("star", nodes, rs, lab, cols, row_port={"center": eid, "rows": straight, "pairs": pairs}, heads=heads or None, notes=note)
        page.paper = "A4" if page.w <= A4[0] and page.h <= A4[1] else "A3"
        out.append(page)
    if any(p.paper == "A3" for p in out):
        for p in out:
            p.paper = "A3"
    return _number(out)


def _pointed(m, eid: str, rg) -> str:
    """右の線が指す列の説明（全部同じ列を指すときだけ）。"""
    cols = {tuple(r.targets) for _, q in rg for r in q}
    if len(cols) != 1:
        return ""
    got = []
    for c in next(iter(cols)):
        a = next((x for x in _attrs(m.entity(eid)) if c in (_s(x.get("column")), _s(x.get("name")))), None)
        got.append(f"{_s(a.get('name'))}（{_s(a.get('column'))}）" if a else c)
    return f"右の線は、どれも{'と'.join(got)}を参照する。"


def layout_errors(m) -> list[str]:
    """設計の任意の欄の誤り: er_layout の形・知らない主題領域・エンティティ・重複・図に出ないエンティティ、at_least_one が根拠の文でない。"""
    import data_model
    out = []
    areas = {a or "その他" for a, _ in m.data_areas()}
    ids = {_s(e.get("id")) for e in m.entities}
    for row in m.items("crud", "er_layout"):
        a = _s(row.get("area"))
        if a not in areas:
            out.append(f"ER 図の置き場所（er_layout）の主題領域 {a or '（空）'} に、エンティティが無い")
        got = [i for c in _columns(row.get("columns")) for i in c]
        if not data_model.columns_shaped(row.get("columns")):
            out.append(f"ER 図の置き場所（er_layout）の {a} の columns が、列の並び（[[EN-001], [EN-002, EN-003]]）の形でない")
        near = set(_area_ids(m, a)) | {x for r in area_relations(m, a) for x in (r.child, r.parent)}
        if not got:
            out.append(f"ER 図の置き場所（er_layout）の {a} に columns（列ごとのエンティティの並び）が無い")
        for i in dict.fromkeys(got):
            if i not in ids:
                out.append(f"ER 図の置き場所（er_layout）の {a} の {i} がエンティティに無い")
            elif got.count(i) > 1:
                out.append(f"ER 図の置き場所（er_layout）の {a} に {i} が 2 回ある")
            if i in ids and a in areas and i not in near:
                out.append(f"ER 図の置き場所（er_layout）の {a} の {i} は、この主題領域のエンティティでも線の相手でもないので、図に出ない")
    for e in m.entities:
        for a in _attrs(e):
            v = a.get("at_least_one")
            if v is None:
                continue
            if not isinstance(v, str) or not _s(v):
                out.append(f"{_s(e.get('id'))}（{_s(e.get('name'))}）の属性「{_s(a.get('name'))}」の at_least_one に、必ず 1 件以上と言える根拠の文が無い（図は「0 以上」になる）")
            elif not _s(a.get("fk")):
                out.append(f"{_s(e.get('id'))}（{_s(e.get('name'))}）の属性「{_s(a.get('name'))}」は外部キーでないので、at_least_one は効かない")
    return out


# ---------------------------------------------------------------- 描く
def _theme() -> dict:
    import diagrams as DG
    return {INK: DG.T, AI: DG.AC, TINT: DG.SYSF, RULE: DG.BD2, GRAY: DG.M, WHITE: DG.BG}


def svg(page: Page, title: str = "") -> tuple[str, float, float]:
    """(SVG の中身, 幅, 高さ)。色は HTML のテーマの変数。title を渡すと上に題を置く。"""
    c, e = _theme(), html.escape
    top = 34.0 if title else 0.0
    o = [f'<text x="14" y="20" font-size="17" font-weight="700" fill="{c[INK]}">{e(title)}</text>'] if title else []
    o.append(f'<g transform="translate(0,{top:.0f})">')
    for p in page.ops:
        if p[0] == "text":
            _, x, y, t, size, fill, (bold, anchor), _run = p
            o.append(f'<text x="{x:.1f}" y="{y:.1f}" font-size="{size}" fill="{c[fill]}"' + (' font-weight="700"' if bold else "")
                     + (f' text-anchor="{anchor}"' if anchor != "start" else "") + f">{e(t)}</text>")
        elif p[0] == "rect":
            _, x, y, w, h, fill, stroke, sw, href = p
            r = f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" fill="{c[fill]}" stroke="{c[stroke]}" stroke-width="{sw}"/>'
            o.append(f'<a href="{e(href)}">{r}</a>' if href else r)
        elif p[0] == "line":
            _, pts, sw, dash, stroke = p
            o.append(f'<polyline fill="none" stroke="{c[stroke]}" stroke-width="{sw}"' + (' stroke-dasharray="6 4"' if dash else "")
                     + f' points="{" ".join(f"{x:.1f},{y:.1f}" for x, y in pts)}"/>')
        else:
            _, x, y, r, sw = p
            o.append(f'<circle cx="{x:.1f}" cy="{y:.1f}" r="{r}" fill="{c[WHITE]}" stroke="{c[INK]}" stroke-width="{sw}"/>')
    o.append("</g>")
    return "".join(o), page.w, page.h + top


ZOOM = 2.0
SHADES = 3                               # 字の縁の中間の色の段数。8 と見分けがつかず、画像が 1 割小さい


@functools.lru_cache(maxsize=1)
def colors() -> list[tuple[int, int, int]]:
    """画像に使う色の表: 体裁の色と、字の縁に出る中間の色。画像ごとに色を選び直すと、その計算が描く時間の 4 分の 3 を占める。"""
    import doc_style as ST
    c = {k: tuple(int(ST.hex(k).lstrip("#")[i:i + 2], 16) for i in (0, 2, 4)) for k in (WHITE, INK, AI, TINT, RULE, GRAY)}
    out = list(c.values())
    for f, b in ((INK, WHITE), (GRAY, WHITE), (AI, WHITE), (INK, TINT), (GRAY, TINT)):
        out += [tuple(round(x * k / (SHADES + 1) + y * (1 - k / (SHADES + 1))) for x, y in zip(c[f], c[b])) for k in range(1, SHADES + 1)]
    return list(dict.fromkeys(out))


def png_size(page: Page) -> tuple[int, int]:
    """png() の画像の大きさ（px）。字体と Pillow が無くても同じ値（Excel の行の並びをこれで決める）。"""
    return int(math.ceil(page.w) * ZOOM), int(math.ceil(page.h) * ZOOM)


@functools.lru_cache(maxsize=4)
def _bold(fam: str):
    import data_model
    return data_model._bold_file(fam)


@functools.lru_cache(maxsize=64)
def _font(path: str, index: int, px: int):
    from PIL import ImageFont
    return ImageFont.truetype(path, px, index=index)


_FILES: dict = {}


def png(page: Page) -> bytes | None:
    """Excel に貼る画像（印刷の色）。Pillow と日本語の字体が無ければ None。"""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    import doc_map
    import doc_style as ST
    fam = str((ST.load().get("font") or {}).get("family_en") or "BIZ UDPGothic")
    key = (doc_map._font_file, fam)
    if key not in _FILES:
        _FILES[key] = doc_map._font_file(fam)
    ff = _FILES[key]
    if ff is None:
        return None
    fb = _bold(fam) or ff
    z = ZOOM
    im = Image.new("RGB", png_size(page), ST.hex(WHITE))
    dr = ImageDraw.Draw(im)

    def seg(p, q, w, fill):
        """縦と横の線は四角で塗る（太さが 1 画素ずれて見えるのを防ぐ）。"""
        (x1, y1), (x2, y2) = p, q
        if abs(x1 - x2) < 0.01 or abs(y1 - y2) < 0.01:
            a, b = sorted((x1, x2)), sorted((y1, y2))
            k = max(1, round(w * z))
            if abs(x1 - x2) < 0.01:
                x = round(x1 * z - k / 2)
                dr.rectangle([x, round(b[0] * z), x + k - 1, round(b[1] * z)], fill=fill)
            else:
                y = round(y1 * z - k / 2)
                dr.rectangle([round(a[0] * z), y, round(a[1] * z), y + k - 1], fill=fill)
        else:
            dr.line([(x1 * z, y1 * z), (x2 * z, y2 * z)], fill=fill, width=max(1, round(w * z)))
    for p in page.ops:
        if p[0] == "rect":
            _, x, y, w, h, fill, stroke, sw, _href = p
            dr.rectangle([x * z, y * z, (x + w) * z, (y + h) * z], fill=ST.hex(fill), outline=ST.hex(stroke), width=max(1, round(sw * z)))
        elif p[0] == "line":
            _, pts, sw, dash, stroke = p
            col = ST.hex(stroke)
            left, on = 6.0, True
            for a, b in zip(pts, pts[1:]):
                if not dash:
                    seg(a, b, sw, col)
                    continue
                n = math.dist(a, b)
                t = 0.0
                while t < n - 1e-6:
                    s = min(n, t + left)
                    if on:
                        seg((a[0] + (b[0] - a[0]) * t / n, a[1] + (b[1] - a[1]) * t / n), (a[0] + (b[0] - a[0]) * s / n, a[1] + (b[1] - a[1]) * s / n), sw, col)
                    left -= s - t
                    t = s
                    if left <= 1e-6:
                        on = not on
                        left = 6.0 if on else 4.0
        elif p[0] == "circle":
            _, x, y, r, sw = p
            dr.ellipse([(x - r) * z, (y - r) * z, (x + r) * z, (y + r) * z], fill=ST.hex(WHITE), outline=ST.hex(INK), width=max(1, round(sw * z)))
        else:
            _, x, y, t, size, fill, (bold, anchor), _run = p
            f = fb if bold else ff
            dr.text((x * z, y * z), t, font=_font(f[0], f[1], int(size * z)), fill=ST.hex(fill), anchor={"start": "ls", "middle": "ms", "end": "rs"}[anchor])
    buf = io.BytesIO()
    table = Image.new("P", (1, 1))
    table.putpalette([v for c in colors() for v in c])
    im.quantize(palette=table, dither=Image.Dither.NONE).save(buf, format="PNG", compress_level=6)
    return buf.getvalue()

