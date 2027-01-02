"""図の部品（箱・線・札・凡例）の検査。BPMN の lint（bpmnlint の recommended）の考え方を図形の座標に当てる。

人が画像で見ないと気づけなかった崩れ（札が逆の線に付く・入る線の無い箱・凡例に無い形・形どうしの重なり）を、テストで止める。

- shapes: [{"id", "shape", "x", "y", "w", "h"}]。shape は形の種類。"text" は文字だけ（箱と数えない）
- lines:  [{"from", "to", "pts": [(x, y), …], "kind"}]
- labels: [{"x", "y", "w", "h", "text", "from", "to"}]。from・to はその札が説明する線
- legend: 凡例にある種類（形の名前と線の名前）
返すのは指摘の文の一覧（空なら合格）。
"""
from __future__ import annotations

import math
import re
import xml.etree.ElementTree as ET

TOL = 0.5                      # 重なりと見なさない食い込み（pt）
LABEL_FAR = 14.0               # 札と自分の線の間の上限（pt）
LABEL_GAP = 1.5                # ほかの線は、自分の線よりこれ以上遠いこと（pt）
NEAR_START = 40.0              # 分かれ目からこの長さまでは「始点の側」


def _segs(pts):
    return list(zip(pts, pts[1:]))


def _pt_seg(p, a, b) -> tuple[float, float]:
    """点と線分の距離と、線分の上の一番近い点までの長さ。"""
    dx, dy = b[0] - a[0], b[1] - a[1]
    n = dx * dx + dy * dy
    t = 0.0 if not n else max(0.0, min(1.0, ((p[0] - a[0]) * dx + (p[1] - a[1]) * dy) / n))
    return math.hypot(p[0] - (a[0] + t * dx), p[1] - (a[1] + t * dy)), t * math.sqrt(n)


def rect_distance(lb: dict, pts) -> float:
    """札の四角と折れ線の距離（重なれば 0）。折れ線は縦横の線分である。"""
    x0, y0, x1, y1 = lb["x"], lb["y"], lb["x"] + lb["w"], lb["y"] + lb["h"]
    best = math.inf
    for (ax, ay), (bx, by) in _segs(pts):
        dx = max(x0 - max(ax, bx), min(ax, bx) - x1, 0.0)
        dy = max(y0 - max(ay, by), min(ay, by) - y1, 0.0)
        best = min(best, math.hypot(dx, dy))
    return best


def arc_position(lb: dict, pts) -> float:
    """札の中心に一番近い線の上の点が、始点から何 pt の所か。"""
    c = (lb["x"] + lb["w"] / 2, lb["y"] + lb["h"] / 2)
    best, at, run = math.inf, 0.0, 0.0
    for a, b in _segs(pts):
        d, s = _pt_seg(c, a, b)
        if d < best:
            best, at = d, run + s
        run += math.dist(a, b)
    return at


def length(pts) -> float:
    return sum(math.dist(a, b) for a, b in _segs(pts))


def shared_start(pts, other, step: float = 1.0) -> float:
    """2 本の線が始点から重なって走る長さ。"""
    def at(line, s):
        for a, b in _segs(line):
            d = math.dist(a, b)
            if s <= d:
                t = s / d if d else 0.0
                return a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t
            s -= d
        return None
    s = 0.0
    while True:
        p, q = at(pts, s), at(other, s)
        if p is None or q is None or math.dist(p, q) > 1.0:
            return s
        s += step


def check_labels(lines: list[dict], labels: list[dict], right: float | None = None) -> list[str]:
    """札は図の枠（右端 right）の中で、自分の線に一番近く、始点の側にある。"""
    out = []
    for lb in labels:
        if right is not None and (lb["x"] < -TOL or lb["x"] + lb["w"] > right + TOL):
            out.append(f"札「{lb['text']}」が図の枠の外に出る")
        mine = [ln for ln in lines if ln["from"] == lb["from"] and ln["to"] == lb["to"]]
        if not mine:
            out.append(f"札「{lb['text']}」の線が無い")
            continue
        own = mine[0]
        d = rect_distance(lb, own["pts"])
        near = [ln for ln in lines if ln not in mine and rect_distance(lb, ln["pts"]) < d + LABEL_GAP]
        if d > LABEL_FAR:
            out.append(f"札「{lb['text']}」が自分の線から離れている（{d:.0f}pt）")
        elif near:
            out.append(f"札「{lb['text']}」がほかの線（{near[0]['from']}→{near[0]['to']}）にも付いて見える")
        sib = [ln for ln in lines if ln not in mine and ln["from"] == own["from"]]
        split = max([shared_start(own["pts"], ln["pts"]) for ln in sib], default=0.0)
        if own.get("trunk") and lb["y"] + lb["h"] / 2 < own["drop"]:
            out.append(f"札「{lb['text']}」が幹の分かれ目より上にある")
        if not own.get("trunk") and arc_position(lb, own["pts"]) > max(length(own["pts"]) / 2, split + NEAR_START):
            out.append(f"札「{lb['text']}」が線の始点の側に無い")   # 1 本の幹から分けた線（trunk）は、分かれた先ならどこでも読める
    return out


def check_incoming(shapes: list[dict], lines: list[dict], entries: set) -> list[str]:
    """始まりでない箱には、入る線がある（bpmnlint の no-implicit-start）。"""
    into = {ln["to"] for ln in lines}
    return [f"箱「{s['id']}」に入る線が無い" for s in shapes
            if s["shape"] not in ("start", "text") and s["id"] not in into and s["id"] not in entries]


def check_legend(shapes: list[dict], lines: list[dict], legend: set) -> list[str]:
    """図に出る形と線の種類は、全部凡例にある。"""
    used = {s["shape"] for s in shapes if s["shape"] != "text"} | {"flow" if ln["kind"] == "work" else ln["kind"] for ln in lines}
    return [f"形「{k}」が凡例に無い" for k in sorted(used - set(legend))]


def _inside(p, s: dict, shrink: float = 2.0) -> bool:  # shrink: 縁に沿う線は見逃す幅
    """点が形の内側（縁から shrink より奥）にあるか。"""
    cx, cy, hw, hh = s["x"] + s["w"] / 2, s["y"] + s["h"] / 2, s["w"] / 2 - shrink, s["h"] / 2 - shrink
    if hw <= 0 or hh <= 0:
        return False
    dx, dy = abs(p[0] - cx) / hw, abs(p[1] - cy) / hh
    if s["shape"] == "decision":
        return dx + dy < 1
    if s["shape"] in ("start", "end", "conn"):
        return dx * dx + dy * dy < 1
    return dx < 1 and dy < 1


def check_through(shapes: list[dict], lines: list[dict], shrink: float = 2.0) -> list[str]:
    """線が形の中（文字の所）を通らない。出る形・入る形も、縁より奥には入らない。"""
    boxes = [s for s in shapes if s["shape"] != "text"]
    out = []
    for ln in lines:
        pts = []
        for a, b in _segs(ln["pts"]):
            n = max(1, int(math.dist(a, b) // 2))
            pts += [(a[0] + (b[0] - a[0]) * i / n, a[1] + (b[1] - a[1]) * i / n) for i in range(n + 1)]
        for s in boxes:
            if any(_inside(p, s, shrink) for p in pts):
                out.append(f"線「{ln['from']}→{ln['to']}」が形「{s['id']}」の中を通る")
    return out


def check_label_clear(shapes: list[dict], labels: list[dict]) -> list[str]:
    """札は形の上に置かない（形の中の文字と重なって読めなくなる）。ひし形・丸は形の輪郭で見る。"""
    out = []
    for lb in labels:
        nx, ny = max(1, int(lb["w"] // 2)), max(1, int(lb["h"] // 2))
        pts = [(lb["x"] + lb["w"] * i / nx, lb["y"] + lb["h"] * j / ny) for i in range(nx + 1) for j in range(ny + 1)]
        for s in shapes:
            if s["shape"] != "text" and any(_inside(p, s, 1.0) for p in pts):
                out.append(f"札「{lb['text']}」が形「{s['id']}」に重なる")
    return out


def check_overlap(shapes: list[dict]) -> list[str]:
    """形どうしが重ならない（bpmnlint の no-overlapping-elements）。文字だけの部品は数えない。"""
    boxes = [s for s in shapes if s["shape"] != "text"]
    out = []
    for i, a in enumerate(boxes):
        for b in boxes[i + 1:]:
            w = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
            h = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
            if w > TOL and h > TOL:
                out.append(f"形「{a['id']}」と「{b['id']}」が重なる")
    return out


def lint(shapes: list[dict], lines: list[dict], labels: list[dict] = (), legend: set | None = None,
         entries: set | None = None, right: float | None = None) -> list[str]:
    """決まりをまとめて見る。legend・entries を渡さない図は、その決まりを見ない。"""
    out = check_overlap(shapes) + check_through(shapes, lines) + check_labels(lines, list(labels), right)
    out += check_label_clear(shapes, list(labels))
    if entries is not None:
        out += check_incoming(shapes, lines, entries)
    if legend is not None:
        out += check_legend(shapes, lines, legend)
    return out


# ---------------------------------------------------------------- SVG の図（tools/diagrams.py の図）
_NUM = re.compile(r"-?\d+(?:\.\d+)?")


def _svg_blocks(html: str) -> list[str]:
    """一番外の <svg>…</svg>（中に入れ子の svg があってもよい）。"""
    out, depth, start = [], 0, 0
    for m in re.finditer(r"<svg\b[^>]*?(/?)>|</svg>", html):
        if m.group(0) == "</svg>":
            depth -= 1
            if depth == 0:
                out.append(html[start:m.end()])
        elif not m.group(1):
            if depth == 0:
                start = m.start()
            depth += 1
    return out


def svg_parts(block: str) -> tuple[list[dict], list[dict]]:
    """1 つの SVG から、箱（線で囲んだ四角・ひし形）と矢印の付いた線を取り出す。
    図の部品が持つ意味（どの箱が始まりか・凡例の種類）は SVG に無いので、形の重なりと線の通り抜けだけを見る。"""
    shapes: dict[tuple, dict] = {}
    lines: list[dict] = []
    if "xmlns=" not in block.split(">", 1)[0]:
        block = block.replace("<svg", '<svg xmlns="http://www.w3.org/2000/svg"', 1)
    root = ET.fromstring(block)
    skip = {id(e) for d in root.iter() if d is not root and (d.tag.rsplit("}", 1)[-1] in ("defs", "marker", "pattern", "svg") or d.get("transform"))
            for e in d.iter()}   # 見本の定義・入れ子の絵・動かした部品は座標が違うので見ない

    def add(shape, x, y, w, h, straddle=False):   # 同じ所の 2 度描き（地と枠）は 1 つ
        shapes.setdefault((round(x), round(y), round(w), round(h)), {"id": f"{shape}({x:.0f},{y:.0f} {w:.0f}x{h:.0f})", "shape": shape,
                                                                     "x": x, "y": y, "w": w, "h": h, "straddle": straddle})

    for el in root.iter():
        tag = el.tag.rsplit("}", 1)[-1]
        if id(el) in skip or el.get("transform"):
            continue
        d = el.get("d", "")
        stroked = el.get("stroke") not in (None, "none")
        if tag == "rect" and stroked:
            x, y, w, h = (float(el.get(k, 0)) for k in ("x", "y", "width", "height"))
            if w >= 30 and h >= 20:   # 小さい物は札・凡例の見本
                add("box", x, y, w, h, el.get("data-straddle") == "1")
        elif tag == "path" and el.get("marker-end") and re.fullmatch(r"M[-\d.,]+( L[-\d.,]+)+", d):
            n = [float(v) for v in _NUM.findall(d)]
            lines.append({"from": f"({n[0]:.0f},{n[1]:.0f})", "to": f"({n[-2]:.0f},{n[-1]:.0f})", "pts": list(zip(n[::2], n[1::2]))})
        elif tag == "path" and stroked and re.fullmatch(r"M[-\d.,]+( L[-\d.,]+){3} Z", d):
            n = [float(v) for v in _NUM.findall(d)]
            xs, ys = n[::2], n[1::2]
            if max(xs) - min(xs) >= 30:
                add("decision", min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))
    return list(shapes.values()), lines


def _contains(a: dict, b: dict) -> bool:
    return a["x"] - 2 <= b["x"] and a["y"] - 2 <= b["y"] and a["x"] + a["w"] + 2 >= b["x"] + b["w"] \
        and a["y"] + a["h"] + 2 >= b["y"] + b["h"]


def lint_svg(html: str) -> list[str]:
    """SVG の図: 箱が半端に重ならない（入れ子は良い）・矢印が箱の中を通らない（ほかの箱を囲む枠は除く）。"""
    out = []
    for block in _svg_blocks(html):
        shapes, lines = svg_parts(block)
        across = [s for s in shapes if s.get("straddle")]   # ほかの枠の線の上にわざと置く枠と、その中の箱は重なりを見ない
        pairs = [s for s in shapes if not any(_contains(a, s) for a in across)]
        for i, a in enumerate(pairs):
            for b in pairs[i + 1:]:
                ox = min(a["x"] + a["w"], b["x"] + b["w"]) - max(a["x"], b["x"])
                oy = min(a["y"] + a["h"], b["y"] + b["h"]) - max(a["y"], b["y"])
                if ox > 2 and oy > 2 and not _contains(a, b) and not _contains(b, a):
                    out.append(f"形「{a['id']}」と「{b['id']}」が重なる")
        leaves = [s for s in shapes if not any(o is not s and _contains(s, o) for o in shapes)]
        for ln in lines:   # 線の全部が中にある四角は、線を持つ枠（凡例の枠・行の帯）
            frames = {s["id"] for s in leaves if all(_contains(s, {"x": x, "y": y, "w": 0, "h": 0}) for x, y in ln["pts"])}
            out += check_through([s for s in leaves if s["id"] not in frames], [ln], shrink=3.0)
    return out
