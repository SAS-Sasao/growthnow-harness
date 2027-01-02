"""program_graph — 業務機能ごとの関連図。箱 = ファイル、線 = 呼ぶ。位置は全部計算で決める（手で決めた座標は無い）。

- 列: 層の順（分け方の layers の column）と、右端のテーブル。層の中は、呼ぶ順の深さで 1〜3 列に分ける。分け方は総当たりで、線の交わりと長さが一番小さい物を選ぶ
- 行: つながる相手の高さの平均で並べ、隣どうしを入れ替えて交わりを減らす
- 線: 列と列のすき間だけを縦に通り、列は箱と箱の間の細い道を横に通る。行き先が同じ線は 1 本にまとめる
- 図に出さない相手（ほかの図のファイル）は、層の下の箱に本数でまとめる。見た目と型だけのファイルは、使う側の箱に「＋CSS」と畳む

1 枚に入らない（箱が多い・線が混む・高さが足りない）ときは、フォルダの切れ目で分けて別の図にする。1 本だけの図は必ず入るので、終わりがある。
同じ入力なら同じ図になる（乱数を使わない）。線が箱か字を横切る置き方は、使わずに分ける。
"""
from __future__ import annotations

import bisect
import collections
import dataclasses
import functools
import itertools
import math
import posixpath

from program_canvas import GRAY, INDIGO, INK, LIGHT, NG, PALE, EDGE, RULE, Canvas, cut, width, wrap

WIDE, HIGH = 1270, 506                                  # 図 1 枚の大きさ（A4 の横に 1 枚）
MOST, CROWD = 24, 90                                    # 1 枚に出す箱の数と、線の数の上限
TABLE = "テーブル"
HUES = ("#234E70", "#2F7D78", "#8A6A1F", "#6A5A8C", "#4F7A3A", "#5B6470")     # 線の色。行き先の見分けだけに使う
BOX_GAP, LANE_GAP, MIX_GAP = 12, 7, 9                   # 列の中の、箱と箱・道と道・箱と道の間
STEP, GAP = 6, 18                                       # 列の間の、縦の道の幅と余白
TOP, TITLE = 30, 11
NAME_ROOM, TABLE_ROOM, TABLE_ROWS, OUT_ROWS = 230, 150, 22, 6
SHAPES = ((58, 2, False, False), (58, 2, True, False), (45, 1, False, False), (45, 1, True, False), (58, 2, True, True), (45, 1, True, True))
# 上は (箱の高さ, 概要の行, テーブルを詰めて書くか, 線の無い箱を横に広げるか)。先にある形から試す


@dataclasses.dataclass
class Figure:
    id: str
    area: str
    name: str
    core: list[str]                                     # この図の物になるファイル
    fn: list[str]
    short: str = ""                                     # ほかの図から指すときの名前
    box: list[str] = dataclasses.field(default_factory=list)
    near: set[str] = dataclasses.field(default_factory=set)      # つながりを見せるために出した、ほかの図のファイル
    lines: list[tuple] = dataclasses.field(default_factory=list)            # (から, へ, 使い方, 直す候補か)
    outside: list[tuple] = dataclasses.field(default_factory=list)          # 下の箱にまとめた線
    folded: list[tuple] = dataclasses.field(default_factory=list)           # 箱に畳んだ線
    strips: dict = dataclasses.field(default_factory=dict)
    marks: dict = dataclasses.field(default_factory=dict)
    tables: dict = dataclasses.field(default_factory=dict)
    twins: set = dataclasses.field(default_factory=set)                     # 図の中で 2 つ以上ある、ファイルの名前
    canvas: Canvas | None = None
    joined: set = dataclasses.field(default_factory=set)                    # 実際に箱から出して描いた線


def file_name(path: str, twins=()) -> str:
    """箱に出す名前。フォルダを表すファイルと、同じ名前が 2 つあるファイルは、フォルダの名前を付ける。"""
    parts = path.split("/")
    return "/".join(parts[-2:]) if parts[-1].startswith(("__init__", "index.")) or parts[-1] in twins else parts[-1]


class View:
    """図を作るのに要る、案件の全部の関係。"""

    def __init__(self, m: dict, describe=None):
        self.m, self.rows, self.by = m, m["rows"], {r["path"]: r for r in m["rows"]}
        plan = m["plan"]
        self.columns = list(plan.columns)
        self.order = {x["key"]: i for i, x in enumerate(plan.modules)}
        self.info = {x["key"]: x for x in plan.modules}
        self.area = {a["id"]: a for a in m["areas"]}
        self.own = {a["id"] for a in m["areas"] if not a.get("common")}
        self.ring = [set(c) for c in m["file_cycles"]]
        self.routes = {t for r in self.rows for t in r["calls"]} | {r["path"] for r in self.rows if r["route"]}
        self.used = {t for r in self.rows for t in r["uses"]}
        entry = [self.columns.index(x["column"]) for x in plan.modules if x["role"] in ("entry", "wiring")]
        self.door = min(entry) if entry else len(self.columns)
        self.describe = describe or (lambda r: r["desc"] or "ソースに説明なし")
        self.table_name = {**m["design"].table_names, None: "ほかの表（呼ぶ側が指定）"}

    def band(self, path: str) -> int:
        """どの層の列か。モジュールの無いファイルは一番奥の層。"""
        x = self.info.get(self.by[path]["module"])
        return self.columns.index(x["column"]) if x else len(self.columns) - 1

    def role(self, path: str) -> str | None:
        return (self.info.get(self.by[path]["module"]) or {}).get("role")

    def folds(self, path: str) -> bool:
        return bool(self.by[path]["part"]) or not self.by[path]["counted"]

    def red(self, a: str, b: str) -> bool:
        """直す候補の線か（ファイルの輪・後ろのモジュールから前のモジュールへ戻る）。"""
        x, y = self.by[a]["module"], self.by[b]["module"]
        return bool(x and y and x != y and self.order[x] > self.order[y]) or any(a in c and b in c for c in self.ring)

    def around(self, core: set[str], area: str) -> set[str]:
        """つながりを見せるために出す、図の外のファイル（起動と組み立て・呼ぶ API・API の入口・DB の読み書き）。"""
        by, rows = self.by, [r for r in self.rows if not self.folds(r["path"])]
        inner = {p for p in core if self.band(p) > self.door}
        has_route = bool(core & self.routes)

        def close(r):
            return not has_route or r["area"] == area or r["area"] not in self.own
        wiring = {r["path"] for r in rows if self.role(r["path"]) == "wiring" and set(r["uses"]) & inner and close(r)} - core
        makers = wiring | {p for p in core if self.role(p) == "wiring"}
        out = wiring | {t for p in core for t in by[p]["calls"]}
        out |= {r["path"] for r in rows if close(r) and set(r["uses"]) & (inner | makers)
                and (r["path"] in self.routes or self.role(r["path"]) == "entry" and r["path"] in self.used)}     # 起こすだけで、どこからも呼ばれない物は省く
        made = {t for p in makers for t in by[p]["uses"]}
        out |= {r["path"] for r in rows if self.role(r["path"]) == "store" and r["area"] in self.own and close(r) and (r["path"] in made or set(r["uses"]) & inner)}
        out -= core
        out |= {r["path"] for r in rows if r["area"] == area and r["path"].split("/")[-1].startswith(("__init__", "index.")) and r["path"] not in core
                and set(r["uses"]) & core and any(r["path"] in by[p]["uses"] for p in core | out)}        # まとめ役のファイル
        return {p for p in out if not self.folds(p)}

    def fill(self, f: Figure, places: dict[str, Figure], alone: bool) -> Figure:
        """箱・線・下の箱・畳んだ物を決める。core のファイルから出る線は、必ずどれか 1 つに入る。alone なら、図の外のファイルを箱に出さない。"""
        by, core = self.by, set(f.core)
        f.near = set() if alone else self.around(core, f.area)
        f.box = [p for p in f.core if not self.folds(p)] + sorted(f.near)
        boxes, strips, marks = set(f.box), {}, collections.defaultdict(set)
        for p in sorted(core | f.near):
            for how, to in (("読み込む", dict.fromkeys(by[p]["uses"])), ("API を呼ぶ", dict.fromkeys(by[p]["calls"]))):
                for t in to:
                    if p in boxes and t in boxes:
                        f.lines.append((p, t, how, self.red(p, t)))
                    elif p not in core:
                        continue
                    elif p not in boxes or self.folds(t) and by[t]["counted"]:
                        f.folded.append((p, t, how))
                        if p in boxes:
                            marks[p].add(by[t]["part"])
                    else:
                        strips.setdefault((self.band(p), self.red(p, t)), {}).setdefault(self._group(t, f, places), []).append(t)
                        f.outside.append((p, t, how))
            r = by[p]
            uses = [("書", t) for t in r["writes"]] + [("読", t) for t in r["reads"]] + ([("―", None)] if r["any_table"] else [])
            if uses and p in boxes:
                f.tables[p] = uses
        f.marks = {p: sorted(x) for p, x in marks.items()}
        for key, groups in sorted(strips.items()):
            some = sorted(groups.items(), key=lambda x: (-len(set(x[1])), x[0]))
            f.strips[key] = [f"{k} " + ("・".join(sorted({file_name(t) for t in v})) if key[1] else f"{len(set(v))} 本") for k, v in some]
        names = collections.Counter(p.split("/")[-1] for p in f.box)
        f.twins = {n for n, k in names.items() if k > 1}
        return f

    def _group(self, path: str, f: Figure, places: dict[str, Figure]) -> str:
        r = self.by[path]
        if r["area"] == f.area and path in places:
            return f"図「{places[path].short}」"
        if r["area"] in self.own or path in places and r["module"] is None:
            return self.area[r["area"]]["name"]
        return (self.info.get(r["module"]) or self.area[r["area"]])["name"]


# ---------------------------------------------------------------- 置き場所
def _lane(x) -> bool:
    return isinstance(x, tuple) and x[0] == "L"


class Layout:
    """1 つの列の分け方での、箱と道の並び。cols の中身は、箱（パス）・("T", パス) = テーブルの箱・("L", …) = 列を横に通る道。"""

    def __init__(self, view: View, f: Figure, caps: tuple[int, ...], high: int, said: int, tight: bool, spread: bool = False):
        self.view, self.f, self.said, self.tight = view, f, said, tight
        band = {p: view.band(p) for p in f.box}
        inner = collections.defaultdict(list)
        for a, b, _, red in f.lines:
            if band[a] == band[b] and not red:
                inner[b].append(a)
        depth: dict[str, int] = {}

        def deep(p, seen=()):                           # 呼ぶ順の深さ（呼ばれるほど右）
            if p not in depth:
                depth[p] = max([deep(a, (*seen, p)) for a in f.box if a in inner[p] and a not in (*seen, p)] or [-1]) + 1
            return depth[p]
        for p in f.box:
            deep(p)
        at = {p: min(depth[p], caps[band[p]] - 1) for p in f.box}
        if spread:
            joined = {p for a, b, *_ in f.lines for p in (a, b)} | set(f.tables)
            for b in set(band.values()):
                free = [p for p in f.box if band[p] == b and p not in joined]
                room = [sum(1 for p in f.box if band[p] == b and p in joined and at[p] == q) for q in range(caps[b])]
                for p in free:                          # 線の無い箱は、箱の少ない列から順に入れる
                    at[p] = room.index(min(room))
                    room[at[p]] += 1
        last = max(band.values(), default=0) if not f.tables else len(view.columns) - 1
        empty_too = len(view.columns) < 6 and len(f.box) > 1                # 箱の無い層も、無いと分かるように列を残す
        self.cols: list[list] = []
        self.of_band: dict[int, list[int]] = collections.defaultdict(list)
        for b in range(last + 1):
            used = sorted({at[p] for p in f.box if band[p] == b})
            for q in used or ([0] if empty_too else []):
                self.of_band[b].append(len(self.cols))
                self.cols.append([p for p in f.box if band[p] == b and at[p] == q])
        self.size: dict = {p: high for p in f.box}
        if f.tables:
            self.of_band[len(view.columns)].append(len(self.cols))
            self.cols.append([("T", p) for p in f.tables])
            self.size.update({("T", p): 18 + 13.5 * len(self.table_rows(p)) + 4 for p in f.tables})
        self.col = {x: k for k, some in enumerate(self.cols) for x in some}
        self.key = tuple(tuple(sorted(str(x) for x in some)) for some in self.cols)
        self._lanes()

    def _lanes(self) -> None:
        """行き先ごとに線を束ね、列を飛び越す所に細い道を置く。"""
        self.buses: dict[tuple, list] = {}
        for a, b, style in [*((a, b, "red" if red else "api" if how == "API を呼ぶ" else "use") for a, b, how, red in self.f.lines), *((p, ("T", p), "table") for p in self.f.tables)]:
            self.buses.setdefault((b, "F" if self.col[a] <= self.col[b] else "B", style), []).append(a)
        for (t, way, style), src in self.buses.items():
            at, to = [self.col[a] for a in src], self.col[t]
            for k in range(min(at) + 1, to) if way == "F" else range(to + 1, max(at)):
                lane = ("L", t, way, style, k)
                self.cols[k].append(lane)
                self.col[lane], self.size[lane] = k, 0
        self.joints = [(key, *g) for key, src in self.buses.items() for g in self._gaps(key, src)]
        self.near: dict = collections.defaultdict(list)
        for _, _, left, right in self.joints:
            for a in left:
                for b in right:
                    self.near[a].append(b)
                    self.near[b].append(a)

    def _gaps(self, key: tuple, src: list) -> list[tuple[int, list, list]]:
        """束が通るすき間ごとに (すき間, 左の点, 右の点)。"""
        t, way, style = key
        to, at, out = self.col[t], collections.defaultdict(list), []
        for a in src:
            at[self.col[a]].append(a)
        if way == "F":
            low = min(min(at), to - 1)
            for k in range(low, to):
                left = at.get(k, []) + ([("L", t, way, style, k)] if k > low else [])
                out.append((k, left, [t, *at.get(to, [])] if k + 1 == to else [("L", t, way, style, k + 1)]))
        else:
            top = max(at)
            for k in range(to, top):
                right = at.get(k + 1, []) + ([("L", t, way, style, k + 1)] if k + 1 < top else [])
                out.append((k, [t] if k == to else [("L", t, way, style, k)], right))
        return out

    @staticmethod
    def between(a, b) -> int:
        return LANE_GAP if _lane(a) and _lane(b) else MIX_GAP if _lane(a) or _lane(b) else BOX_GAP

    def height(self, some: list) -> float:
        return sum(self.size[x] for x in some) + sum(self.between(a, b) for a, b in zip(some, some[1:]))

    def heights(self, high: float, rounds: int = 8) -> dict:
        """並び順を保ったまま、つながる相手の高さに寄せる（単調回帰）。"""
        y = {}
        for some in self.cols:
            at = (high - self.height(some)) / 2
            for j, x in enumerate(some):
                at += self.between(some[j - 1], x) if j else 0
                y[x] = at + self.size[x] / 2
                at += self.size[x]
        for n in range(rounds):
            for k in range(len(self.cols)) if n % 2 == 0 else range(len(self.cols) - 1, -1, -1):
                some = self.cols[k]
                if not some:
                    continue
                off = [0.0]
                for a, b in zip(some, some[1:]):
                    off.append(off[-1] + self.size[a] / 2 + self.between(a, b) + self.size[b] / 2)
                blocks: list[list[float]] = []
                for x, o in zip(some, off):
                    near = [y[j] for j in self.near[x]]
                    w = max(.05, len(near) * (3 if _lane(x) else 1))
                    blocks.append([((sum(near) / len(near) if near else y[x]) - o) * w, w, 1])
                    while len(blocks) > 1 and blocks[-2][0] / blocks[-2][1] > blocks[-1][0] / blocks[-1][1]:
                        q = blocks.pop()
                        blocks[-1] = [a + b for a, b in zip(blocks[-1], q)]
                low, top, j = self.size[some[0]] / 2, high - off[-1] - self.size[some[-1]] / 2, 0
                for v, w, count in blocks:
                    for _ in range(int(count)):
                        y[some[j]] = min(max(v / w, low), max(low, top)) + off[j]
                        j += 1
        return y

    def cost(self, high: float) -> float:
        """線の交わり（1 つ 25）と、縦に動く長さ。"""
        y, total, pairs = self.heights(high, 4), 0.0, collections.defaultdict(list)
        for _, g, left, right in self.joints:
            at = [y[x] for x in left + right]
            total += max(at) - min(at)
            pairs[g] += [(y[a], y[b]) for a in left for b in right if self.col[a] != self.col[b]]
        for some in pairs.values():
            seen: list[float] = []
            for _, b in sorted(some):
                total += 25 * (len(seen) - bisect.bisect_right(seen, b))
                bisect.insort(seen, b)
        return total

    def rough(self, high: float) -> float:
        """つながる相手の高さの平均で並べる。"""
        for _ in range(4):
            y = self.heights(high, 2)
            for some in self.cols:
                some.sort(key=lambda x: (round(sum(y[j] for j in self.near[x]) / len(self.near[x]), 3) if self.near[x] else y[x], str(x)))
        self.score = self.cost(high)
        return self.score

    def refine(self, high: float) -> None:
        """近くの 2 つを入れ替え、よくなる間だけ続ける。"""
        for _ in range(4):
            hit = False
            for some in self.cols:
                for d in (1, 2, 3):
                    for j in range(len(some) - d):
                        some[j], some[j + d] = some[j + d], some[j]
                        if (c := self.cost(high)) < self.score - 1e-6:
                            self.score, hit = c, True
                        else:
                            some[j], some[j + d] = some[j + d], some[j]
            if not hit:
                return

    # ------------------------------------------------ 線の道
    def route(self, high: float) -> bool:
        """すき間ごとに、縦の道の順と、箱の口の高さを決める。別の線と重なる所が残れば False。"""
        y = self.y = self.heights(high, 12)
        gaps = collections.defaultdict(list)
        for key, g, left, right in self.joints:
            gaps[g].append((key, left, right))
        port, side = {}, collections.defaultdict(list)
        for g, some in gaps.items():
            for key, left, right in some:                                   # 箱の口は、相手の高さの順に上から並べる
                for x in left:
                    if not _lane(x):
                        side[x, "R"].append((sum(y[j] for j in right) / len(right), str(key), key))
                for x in right:
                    if not _lane(x):
                        rest = left + [z for z in right if z != x]
                        side[x, "L"].append((sum(y[j] for j in rest) / max(1, len(rest)), str(key), key))
        for (x, lr), some in side.items():
            some.sort()
            n = len(some)
            step = min(8, (self.size[x] - 12) / max(1, n - 1)) if n > 1 else 0
            for j, (_, _, key) in enumerate(some):
                port[x, lr, key] = y[x] + (j - (n - 1) / 2) * step
        self._straighten(gaps, port, high)
        self.tracks, self.room = {}, {}
        for g, some in sorted(gaps.items()):
            nets = [{"key": key, "l": [(x, y[x] if _lane(x) else port[x, "R", key]) for x in left], "r": [(x, y[x] if _lane(x) else port[x, "L", key]) for x in right]}
                    for key, left, right in some]
            self._apart(nets, port)
            for a in nets:
                at = [q for _, q in a["l"] + a["r"]]
                a["a"], a["b"] = min(at), max(at)
            order, crossing = self._order(nets)
            tracks: list[list] = []                                         # 上下で重ならない束どうしは、同じ縦の道を使う
            for a in order:
                a["t"] = None
                if a["b"] - a["a"] < .6:
                    continue
                k = len(tracks)
                while k > 0 and all(a["b"] + 7 < b["a"] or a["a"] - 7 > b["b"] for b in tracks[k - 1]):
                    k -= 1
                if k == len(tracks):
                    tracks.append([])
                tracks[k].append(a)
                a["t"] = k
            if self._collides(order):
                return False
            self.tracks[g], self.room[g] = order, (len(tracks), crossing)
        return True

    def _straighten(self, gaps: dict, port: dict, high: float) -> None:
        """1 対 1 の線は、口か道を少し動かして真横にする。"""
        y = self.y

        def free(x, lr, key, v):
            return abs(v - y[x]) <= self.size[x] / 2 - 6 and all(abs(v - q) >= 5 for (z, side, k), q in port.items() if z == x and side == lr and k != key)
        for _, some in sorted(gaps.items()):
            for key, left, right in some:
                if len(left) != 1 or len(right) != 1:
                    continue
                i, j = left[0], right[0]
                v, w = y[i] if _lane(i) else port[i, "R", key], y[j] if _lane(j) else port[j, "L", key]
                if _lane(j):
                    col = self.cols[self.col[j]]
                    n = col.index(j)
                    low = self.size[j] / 2 if n == 0 else y[col[n - 1]] + self.size[col[n - 1]] / 2 + self.between(col[n - 1], j) * .8
                    top = high if n == len(col) - 1 else y[col[n + 1]] - self.size[col[n + 1]] / 2 - self.between(j, col[n + 1]) * .8
                    if low <= v <= top:
                        y[j] = v
                    elif low <= top and not _lane(i):
                        y[j] = v = min(max(v, low), top)
                        if free(i, "R", key, v):
                            port[i, "R", key] = v
                elif free(j, "L", key, v):
                    port[j, "L", key] = v
                elif not _lane(i) and free(i, "R", key, w):
                    port[i, "R", key] = w

    def _apart(self, nets: list[dict], port: dict) -> None:
        """左の点と右の点が同じ高さにならないよう、右の点を少しずらす。"""
        for _ in range(30):
            moved = False
            for a, b in itertools.permutations(nets, 2):
                for _, ya in a["l"]:
                    for v, (j, yb) in enumerate(b["r"]):
                        if abs(ya - yb) >= 3.2 or _lane(j):
                            continue
                        z = yb + (3.4 if yb >= ya else -3.4)
                        if abs(z - self.y[j]) <= self.size[j] / 2 - 4 and all(abs(z - q) > 3 for c in nets for k, q in c["r"] if c is not b or k != j):
                            b["r"][v], port[j, "L", b["key"]], moved = (j, z), z, True
            if not moved:
                return

    @staticmethod
    def _order(nets: list[dict]) -> tuple[list[dict], int]:
        """縦の道の左からの順。交わりが減る間だけ、1 つずつ入れ直す。"""
        n = len(nets)
        nets = sorted(nets, key=lambda a: (a["a"] + a["b"], str(a["key"])))
        # 二つの束 i・j で、i が右（左の点の線が j を横切る）か左（右の点の線が j を横切る）のときの重さ
        later = [[sum(b["a"] - 1 < q < b["b"] + 1 for _, q in a["l"]) + 40 * sum(abs(q - z) < 3 for _, q in a["l"] for _, z in b["r"]) if a is not b else 0 for b in nets] for a in nets]
        early = [[sum(b["a"] - 1 < q < b["b"] + 1 for _, q in a["r"]) if a is not b else 0 for b in nets] for a in nets]
        pair = [[early[i][j] + later[j][i] for j in range(n)] for i in range(n)]      # i が j の左にあるときの重さ
        order = list(range(n))
        for _ in range(8):
            hit = False
            for i in range(n):
                x = order[i]
                best, to, gain = 0, i, 0
                for j in range(i + 1, n):                                   # 右へ動かす
                    gain += pair[order[j]][x] - pair[x][order[j]]
                    if gain < best:
                        best, to = gain, j
                gain = 0
                for j in range(i - 1, -1, -1):                              # 左へ動かす
                    gain += pair[x][order[j]] - pair[order[j]][x]
                    if gain < best:
                        best, to = gain, j
                if to != i:
                    order.insert(to, order.pop(i))
                    hit = True
            if not hit:
                break
        return [nets[i] for i in order], sum(pair[a][b] for a, b in itertools.combinations(order, 2))

    @staticmethod
    def _collides(nets: list[dict]) -> bool:
        return any(abs(q - z) < 2.4 and (99 if a["t"] is None else a["t"]) >= (-1 if b["t"] is None else b["t"])
                   for a, b in itertools.permutations(nets, 2) for _, q in a["l"] for _, z in b["r"])

    # ------------------------------------------------ 幅と字
    def table_rows(self, path: str) -> list[tuple[str, str]]:
        names, out = self.view.table_name, []
        for mark in ("書", "読", "―"):
            some = [cut(names.get(t) or t, TABLE_ROOM - 30, 10.5) for k, t in self.f.tables[path] if k == mark]
            out += [(mark, x) for x in some] if not self.tight else [(mark if j == 0 else "", x) for j, x in enumerate(pack(some, TABLE_ROOM - 30))]
        return out if len(out) <= TABLE_ROWS else [*out[:TABLE_ROWS - 1], ("", f"ほか {len(out) - TABLE_ROWS + 1} 行")]

    def widths(self) -> list[float]:
        out = []
        for some in self.cols:
            tables = [x for x in some if isinstance(x, tuple) and x[0] == "T"]
            if tables:
                out.append(max([width(t, 10.5) + 34 for x in tables for _, t in self.table_rows(x[1])] + [112]))
            else:
                out.append(min(NAME_ROOM, max([width(file_name(p, self.f.twins), TITLE, True) + 14 for p in some if isinstance(p, str)] + [118])))
        return out


@functools.lru_cache(maxsize=None)
def _pack(items: tuple[str, ...], room: float) -> tuple[str, ...]:
    out: list[str] = []
    for t in items:
        if out and width(out[-1] + "・" + t, 10.5) <= room:
            out[-1] += "・" + t
        else:
            out += wrap(t, room, 9)
    return tuple(out)


def pack(items: list[str], room: float, most: int = 999) -> list[str]:
    """・でつないで幅 room に収める。most 行を超える分は「ほか N 件」にまとめる。"""
    for n in range(len(items), 0, -1):
        out = list(_pack((*items[:n], *([f"ほか {len(items) - n} 件"] if n < len(items) else [])), room))
        if len(out) <= most:
            return out
    return [cut("・".join(items), room, 10.5)] if items else []


def out_boxes(f: Figure, band: int, room: float) -> list[tuple[bool, float, float, list[str]]]:
    """層の枠の幅に、ふつうの相手（左）と直す候補の相手（右）を並べる。(赤か, 左からの位置, 幅, 行)。"""
    plain, red, out, side = f.strips.get((band, False)), f.strips.get((band, True)), [], 0.0
    if red:
        side = min(max(width(t, 10.5) for t in red) + 16, room if not plain else room * .5)
    if plain:
        w = room - (side + 6 if red else 0)
        out.append((False, 0.0, w, pack(plain, w - 14, OUT_ROWS)))
    if red:
        out.append((True, room - side, side, pack(red, side - 14, OUT_ROWS)))
    return out


def _below(s: Layout, wide: list[float]) -> float:
    """下の箱の高さ。"""
    rows = [len(x[3]) for b, ks in s.of_band.items() if b < len(s.view.columns) for x in out_boxes(s.f, b, sum(wide[k] for k in ks) + 20 * (len(ks) - 1) + 12)]
    return max(rows) * 14 + 25 if rows else 0


def solve(view: View, f: Figure) -> tuple | None:
    """列の分け方と箱の高さを選ぶ。入る置き方が無ければ None。"""
    roles = collections.defaultdict(set)
    for x in view.info.values():
        roles[x["column"]].add(x["role"])
    choice = [(1, 2) if roles[c] & {"entry", "store"} else (1, 2, 3) for c in view.columns]
    there = {view.band(p) for p in f.box}
    choice = [c if b in there else (1,) for b, c in enumerate(choice)]
    if math.prod(map(len, choice)) > 40:
        choice = [c[:2] for c in choice]
    if math.prod(map(len, choice)) > 64:
        choice = [(1,) for _ in choice]
    for high, said, tight, spread in SHAPES:
        seen, some = set(), []
        wider = [(1, 2, 3, 4, 5, 6) if spread and there == {b} else c for b, c in enumerate(choice)]
        for caps in itertools.product(*wider):
            s = Layout(view, f, caps, high, said, tight, spread)
            if s.key in seen:
                continue
            seen.add(s.key)
            need, wide = max([s.height(c) for c in s.cols] + [40]), s.widths()
            below = _below(s, wide)
            if sum(wide) + 18 * (len(s.cols) - 1) > WIDE - 16 or TOP + need + 12 + below > HIGH:
                continue
            tall = max(need, min(330, need + 40, HIGH - TOP - 12 - below))
            same = sum(s.col[a] == s.col[t] for (t, _, _), src in s.buses.items() for a in src)
            some.append((s.rough(tall) + same * 110, len(some), s, tall, wide, below))
        best = None
        for _, n, s, tall, wide, below in sorted(some, key=lambda x: x[:2])[:4]:      # 見込みのよい 4 つだけを、細かく並べ直す
            s.refine(tall)
            if not s.route(tall) and not (TOP + tall + 18 + below <= HIGH and s.route(tall := tall + 6)):
                continue
            gaps = [max(20, s.room.get(g, (0, 0))[0] * STEP + GAP) for g in range(len(s.cols) - 1)]
            left = s.room[-1][0] * STEP + 12 if -1 in s.room else 0          # 一番左の列の中の線は、左の余白を通す
            if sum(wide) + sum(gaps) + left > WIDE - 16:
                continue
            same = sum(s.col[a] == s.col[t] for (t, _, _), src in s.buses.items() for a in src)
            score = (s.score + sum(v[1] for v in s.room.values()) * 25 + same * 110, n)
            if best is None or score < best[0]:
                best = (score, s, tall, gaps, wide, below, left)
        if best:
            return best[1:]
    return None


# ---------------------------------------------------------------- 描く
def draw(view: View, f: Figure) -> bool:
    """図を f.canvas に描く。1 枚に入らないか、線が箱や字を横切るなら False。"""
    if len(f.box) > MOST or len(f.lines) + len(f.tables) > CROWD or not (found := solve(view, f)):
        return False
    s, high, gaps, wide, below, left = found
    slack = (WIDE - 16 - sum(wide) - sum(gaps) - left) / max(1, len(gaps))
    gaps = [g + min(26, slack) for g in gaps]
    x = [8 + left]
    for k in range(len(wide) - 1):
        x.append(x[-1] + wide[k] + gaps[k])
    c = f.canvas = Canvas(WIDE, int(TOP + high + 10 + below + 2))
    frames = _frames(c, view, f, s, x, wide, high, left)
    _lines(c, f, s, x, wide)
    for k, some in enumerate(s.cols):
        for i in some:
            if not _lane(i):
                _box(c, view, f, s, i, x[k], TOP + s.y[i] - s.size[i] / 2, wide[k])
    for b, (a, w) in frames.items():
        if b == len(view.columns):
            continue
        for red, at, room, rows in out_boxes(f, b, w):
            y, color = TOP + high + 22, NG if red else INDIGO
            c.rect(a + at, y, room, len(rows) * 14 + 9, "white", NG if red else RULE, key=("外", b, red))
            c.arrow(("外", b, red), [(a + at + 24, y - 16), (a + at + 24, y)], color, 1.8)
            for j, t in enumerate(rows):
                c.text(a + at + 7, y + 11.5 + 14 * j, t, color=NG if red else INK, room=room - 8)
    return not c.bad()


def _frames(c: Canvas, view: View, f: Figure, s: Layout, x: list, wide: list, high: float, left: float) -> dict[int, tuple[float, float]]:
    """層の枠と見出し。"""
    out = {}
    for b, ks in sorted(s.of_band.items()):
        a = x[ks[0]] - 6 - (left if ks[0] == 0 else 0)
        w = x[ks[-1]] + wide[ks[-1]] + 6 - a
        out[b] = (a, w)
        c.rect(a, 2, w, TOP + high + 4, PALE, EDGE, 1, 5)
        c.rect(a, 2, w, 20, LIGHT, EDGE, 1, 5)
        mine = [p for p in f.box if p not in f.near and view.band(p) == b] if b < len(view.columns) else []
        title = TABLE if b == len(view.columns) else view.columns[b]
        many = [f"{len(mine)} 本・{sum(view.by[p]['code'] or 0 for p in mine):,} 行", f"{len(mine)} 本", ""] if mine else [""]
        side = next((t for t in many if width(title, 11, True) + width(t, 10) + 18 <= w), "")
        title = cut(title, w - 14 - (width(side, 10) + 4 if side else 0), 11, True)
        c.text(a + 7, 12, title, 11, True, INDIGO)
        if side:
            c.text(a + w - 7, 12, side, 10, color=GRAY, at="r")
        if b < len(view.columns) and not any(view.band(p) == b for p in f.box):
            c.text(a + w / 2, TOP + 20, "この図のファイルは", 10, color=GRAY, at="m")
            c.text(a + w / 2, TOP + 34, "無い", 10, color=GRAY, at="m")
    return out


def _lines(c: Canvas, f: Figure, s: Layout, x: list, wide: list) -> None:
    targets = list(dict.fromkeys(key[0] for key in s.buses))
    hue = {key: NG if key[2] == "red" else HUES[targets.index(key[0]) % len(HUES)] for key in s.buses}
    heads, dots, tips = [], [], set()

    def line(key, p, q):
        c.line(key, p, q, hue[key], 2 if key[2] == "red" else 1.4, key[2] == "api")
    for lane, k in s.col.items():
        if _lane(lane):
            line(lane[1:4], (x[k], TOP + s.y[lane]), (x[k] + wide[k], TOP + s.y[lane]))
    for g, nets in s.tracks.items():
        g0, g1 = x[g] + wide[g] if g >= 0 else 0, x[g + 1]
        pitch = (g1 - g0 - GAP) / max(1, s.room[g][0])
        for a in nets:
            key = a["key"]
            t, way, _ = key
            if a["t"] is None:
                line(key, (g0, TOP + a["l"][0][1]), (g1, TOP + a["r"][0][1]))
            else:
                at = g0 + 7 + pitch * (a["t"] + .5)
                line(key, (at, TOP + a["a"]), (at, TOP + a["b"]))
                for _, q in a["l"]:
                    line(key, (g0, TOP + q), (at, TOP + q))
                for _, q in a["r"]:
                    line(key, (at, TOP + q), (g1, TOP + q))
                dots += [(at, TOP + q, hue[key]) for _, q in a["l"] + a["r"] if a["a"] + .5 < q < a["b"] - .5]
            tips |= {(i, key) for i, _ in a["l"] + a["r"] if i != t and not _lane(i)}
            heads += [(g1, TOP + q, 1, hue[key]) for i, q in a["r"] if i == t and way == "F"] + [(g0, TOP + q, -1, hue[key]) for i, q in a["l"] if i == t and way == "B"]
    for a in dots:
        c.dot(*a)
    for a, b, way, color in heads:
        c.head(a, b, way, 0, color)
    how = {"api": ("API を呼ぶ",), "use": ("読み込む",), "red": ("読み込む", "API を呼ぶ"), "table": (TABLE,)}
    drawn = {(a, b, k) for a, b, k, _ in f.lines}
    f.joined = {(i, None, TABLE) if key[2] == "table" else (i, key[0], k) for i, key in tips for k in how[key[2]] if key[2] == "table" or (i, key[0], k) in drawn}


def _box(c: Canvas, view: View, f: Figure, s: Layout, i, x: float, y: float, w: float) -> None:
    h = s.size[i]
    if isinstance(i, tuple):
        some = f.tables[i[1]]
        c.rect(x, y, w, h, "white", RULE, key=i)
        c.text(x + 6, y + 10, f"書 {sum(k == '書' for k, _ in some)}・読 {sum(k == '読' for k, _ in some)}", 10.5, True, INDIGO, room=w - 8)
        for j, (mark, t) in enumerate(s.table_rows(i[1])):
            c.text(x + 6, y + 25 + 13.5 * j, mark, 10, mark == "書", INDIGO if mark == "書" else GRAY)
            c.text(x + 22, y + 25 + 13.5 * j, t, 10.5, room=w - 24)
        return
    r, far = view.by[i], i in f.near
    c.rect(x, y, w, h, "#FBFBFB" if far else "white", RULE if far else INDIGO, 1.1 if far else 1.3, 4, far, key=i)
    c.text(x + 7, y + 11, cut(file_name(i, f.twins), w - 12, TITLE, True), TITLE, True, GRAY if far else INK, room=w - 8)
    for j, t in enumerate(wrap(view.describe(r), w - 13, s.said, 10)):
        c.text(x + 7, y + 24.5 + 12.5 * j, t, 10, color=GRAY if far else INK, room=w - 8)
    c.text(x + 7, y + h - 8.5, "数えられない" if r["code"] is None else f"{r['code']:,} 行", 10, True, GRAY if far else INDIGO)
    if f.marks.get(i):
        c.text(x + w - 6, y + h - 8.5, " ".join("＋" + z for z in f.marks[i]), 10, color=GRAY, at="r")


# ---------------------------------------------------------------- 図の分け方
def _halves(paths: list[str]) -> tuple[list[str], list[str]]:
    """半分に分ける。真ん中の近くで、フォルダの切れ目が一番大きい所を選ぶ。"""
    n = len(paths)

    def rank(i):
        same = len(posixpath.commonpath([posixpath.dirname(paths[i - 1]) or ".", posixpath.dirname(paths[i]) or "."]).split("/")) if paths[i - 1][0] != "/" else 0
        return same, abs(i - n / 2)
    at = min(range(max(1, n // 4), max(2, n - n // 4)), key=rank)
    return paths[:at], paths[at:]


def _named(base: dict, parts: list[list[str]], area: str) -> list[Figure]:
    """分けた図の名前。フォルダの名前で見分けられればそれを、できなければ番号を付ける。"""
    head, _, inner = base["name"].partition("（")
    inner = inner.rstrip("）")
    if len(parts) == 1:
        return [Figure(base["id"], area, base["name"], parts[0], base.get("fn") or [], inner or base["name"])]
    folders = [posixpath.commonpath([posixpath.dirname(p) or "." for p in some]).split("/")[-1] for some in parts]
    many, seen, out = collections.Counter(folders), collections.Counter(), []
    for i, (some, folder) in enumerate(zip(parts, folders), 1):
        seen[folder] += 1
        label = f"{inner} {i}" if inner else folder + (f" {seen[folder]}" if many[folder] > 1 else "")
        out.append(Figure(f"{base['id']}-{i}", area, f"{head}（{label}）", some, base.get("fn") or [], label))
    return out


def figures(m: dict, area: str, describe=None) -> list[Figure]:
    """業務機能 area の関連図。数えるファイルの全部が、どれか 1 枚の core に入る。"""
    view = View(m, describe)
    mine = sorted(r["path"] for r in m["rows"] if r["area"] == area and r["counted"])
    plans = [{**g, "paths": [p for p in mine if view.by[p]["figure"] == g["id"]]} for g in m["plan"].figures if g["area"] == area]
    rest = [p for p in mine if not any(p in g["paths"] for g in plans)]
    name = view.area[area]["name"]
    plans += [{"id": area + ("-rest" if plans else ""), "name": f"{name}（そのほか）" if plans else name, "paths": rest}] if rest else []
    bases = [(g, [g["paths"]]) for g in plans if g["paths"]]
    done: dict[tuple, Figure] = {}
    while True:
        drafts = [(n, k, f) for n, (g, parts) in enumerate(bases) for k, f in enumerate(_named(g, parts, area))]
        places = {p: f for _, _, f in drafts for p in f.core}
        out, split = [], None
        for n, k, f in drafts:
            for alone in (False, True):
                one = view.fill(dataclasses.replace(f, lines=[], outside=[], folded=[], strips={}, tables={}), places, alone)
                key = (tuple(one.core), tuple(one.box), repr(one.strips))
                if key not in done:
                    done[key] = one if draw(view, one) else dataclasses.replace(one, canvas=None)
                if done[key].canvas or len(f.core) > 8:
                    break
            if not (good := done[key]).canvas:
                split = (n, k)
                break
            out.append(dataclasses.replace(good, id=f.id, name=f.name, fn=f.fn, short=f.short))
        if not split:
            return out
        parts = bases[split[0]][1]
        if len(parts[split[1]]) < 2:
            raise RuntimeError(f"{parts[split[1]]}: ファイル 1 本の図が描けない")
        parts[split[1]:split[1] + 1] = _halves(parts[split[1]])
