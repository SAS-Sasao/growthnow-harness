"""program_canvas — プログラム一覧の図の下地。箱・字・線を座標で持ち、重なりを確かめてから絵にする。

描く側（program_overview・program_graph）は座標だけを決める。線が箱や字を横切る所・字が箱から出る所・別の線と重なる所は bad() が返す。
長さの単位は画面の px（96dpi）。字の大きさは pt と呼ぶが、図の中では px と同じ目盛りで描く（見本の本と同じ大きさになる）。
"""
from __future__ import annotations

import functools
import itertools
import json
import pathlib
import re

import doc_map
import doc_style
import line_breaks as LB

ZOOM = 3                                                # 描くときの細かさ
SAVED = 2                                               # 絵の細かさ（表に置く大きさの 2 倍）
INK, INDIGO, LIGHT, RULE, GRAY, NG = (doc_style.hex(x) for x in ("ink", "indigo", "indigo_light", "line", "gray", "ng"))
PALE, EDGE = "#F7F9FB", doc_style.hex("line_soft")      # 段の地と枠
NOT_FIRST = "）)」、。・ー〜"                            # 行の頭に置かない字


class NoFont(Exception):
    """和文の字体が無く、図の字を描けない（字の幅は表で測るので、字体が要るのは絵を描く所だけ）。"""


@functools.lru_cache(maxsize=None)
def face(size: int, bold: bool = False):
    """字体。太字の字体ファイルがあれば使う（無ければ、ふつうの字を太らせずに使う）。"""
    from PIL import ImageFont
    found = doc_map._font_file(doc_style.load().get("font", {}).get("family_en", "BIZ UDPGothic"))
    if not found:
        raise NoFont("和文の字体（BIZ UDPGothic か Noto Sans CJK JP）が無い")
    path, index = found
    heavy = re.sub(r"(Gothic|Regular)R?(\.\w+)$", lambda m: ("GothicB" if m[1] == "Gothic" else "Bold") + m[2], path)
    return ImageFont.truetype(heavy if bold and pathlib.Path(heavy).is_file() else path, size=size, index=index)


WIDTHS = pathlib.Path(__file__).with_name("font_widths.json")      # BIZ UDPGothic の字ごとの送り幅の数（表に無い字は全角）


@functools.lru_cache(maxsize=None)
def _advances(bold: bool) -> tuple[int, dict[str, int]]:
    data = json.loads(WIDTHS.read_text(encoding="utf-8"))
    return data["upem"], {ch: int(w) for w, chars in data["bold" if bold else "regular"].items() for ch in chars}


def advance(text: str, size: int, bold: bool = False) -> float:
    """大きさ size（px）で書いた text の幅。PC の字体を開かずに表の数で足す（字体が違う・無い PC でも、行の高さと図の大きさが同じになる）。
    1 字ごとに 1/64 px に丸める（FreeType が字体を開いて測るのと同じ値）。"""
    upem, table = _advances(bold)
    return sum((table.get(ch, upem) * size * 64 + upem // 2) // upem for ch in text) / 64


@functools.lru_cache(maxsize=None)
def width(text: str, pt: float, bold: bool = False) -> float:
    return advance(text, int(pt * ZOOM), bold) / ZOOM


def cut(text: str, room: float, pt: float, bold: bool = False) -> str:
    """room に入るまで後ろを切り、… を付ける。"""
    if width(text, pt, bold) <= room:
        return text
    lo, hi = 0, len(text)
    while lo < hi:
        mid = (lo + hi + 1) // 2
        lo, hi = (mid, hi) if width(text[:mid].rstrip("（(・、") + "…", pt, bold) <= room else (lo, mid - 1)
    return text[:lo].rstrip("（(・、") + "…"


def wrap(text: str, room: float, most: int, pt: float = 10.5) -> list[str]:
    """幅 room・most 行に折る。英字の語は途中で折らず、閉じ括弧と句読点は行の頭に置かない。入らない分は … にする。"""
    words: list[str] = []
    for x in re.findall(r"[（「]*(?:\d+ 本|[!-%\x27-~]*&|[!-%\x27-~]+|[^!-~（「])|[（「]", text.replace("\n", "")):
        if width(x, pt) > room:
            words += list(x)
        elif words and x in NOT_FIRST:
            words[-1] += x
        else:
            words.append(x)
    out = [""]
    for i, x in enumerate(words):
        if width(out[-1] + x.rstrip(), pt) > room and out[-1]:
            if len(out) == most:
                out[-1] = cut(out[-1] + "".join(words[i:i + 9]) + "…", room, pt)
                return out
            out.append("")
        out[-1] += x
    better = LB.mend("".join(out), out, room, lambda t: width(t, pt), f"program{pt}")       # 語の途中で折れていれば、文節の区切りで折り直す
    return better if len(better) <= most else out


class Canvas:
    """shapes は描く順の並び。rects・texts・lines は確かめに使う。"""

    def __init__(self, w: float, h: float = 0):
        self.w, self.h = w, h
        self.shapes: list[tuple] = []
        self.rects: list[tuple] = []
        self.texts: list[tuple] = []
        self.lines: list[tuple] = []
        self.spill: list[str] = []

    def rect(self, x, y, w, h, fill=None, edge=RULE, wide=1.0, round_=4, dash=False, key=None) -> None:
        """key を付けた箱は、線が横切ってはいけない。"""
        self.shapes.append(("rect", x, y, w, h, fill, edge, wide, round_, dash))
        if key is not None:
            self.rects.append((x, y, x + w, y + h, key))

    def text(self, x, y, text, pt=10.5, bold=False, color=INK, at="l", room=None, back=None) -> None:
        """at: l = 左、m = 中、r = 右を x に合わせる（高さはいつも中）。room を渡すと、その幅から出た字を bad() が知らせる。"""
        w = width(text, pt, bold)
        x0 = x if at == "l" else x - w / 2 if at == "m" else x - w
        if back:
            self.shapes.append(("rect", x0 - 2, y - 7, w + 4, 14, back, None, 0, 0, False))
        self.shapes.append(("text", x0, y, text, pt, bold, color))
        self.texts.append((x0, y - pt / 2, x0 + w, y + pt / 2, text))
        if room is not None and w > room + .6 or x0 < 0 or x0 + w > self.w:
            self.spill.append(text)

    def line(self, key, p, q, color=INDIGO, wide=1.4, dash=False) -> None:
        if abs(p[0] - q[0]) + abs(p[1] - q[1]) < .05:
            return
        self.shapes.append(("line", p, q, color, wide, dash))
        self.lines.append((key, p, q))

    def arrow(self, key, points, color=INDIGO, wide=1.8) -> None:
        """折れ線。終わりに矢の頭を付ける。"""
        for p, q in zip(points, points[1:]):
            self.line(key, p, q, color, wide)
        (x0, y0), (x1, y1) = points[-2:]
        self.head(x1, y1, (x1 > x0) - (x1 < x0), (y1 > y0) - (y1 < y0), color, 8, 4)

    def head(self, x, y, dx, dy, color, long=7, half=3.6) -> None:
        bx, by = x - dx * long, y - dy * long
        self.shapes.append(("fill", ((x, y), (bx - dy * half, by + dx * half), (bx + dy * half, by - dx * half)), color))

    def dot(self, x, y, color) -> None:
        self.shapes.append(("dot", x, y, color))

    # ------------------------------------------------ 確かめ
    def bad(self) -> list[tuple]:
        """線が箱・字を横切る所、別の線と同じ所に重なる所、箱か図から出た字。"""
        out = [("字のはみ出し", t) for t in self.spill]
        for key, p, q in self.lines:
            x0, x1, y0, y1 = min(p[0], q[0]), max(p[0], q[0]), min(p[1], q[1]), max(p[1], q[1])
            out += [("箱", key, r[4]) for r in self.rects if x1 > r[0] + .3 and x0 < r[2] - .3 and y1 > r[1] + .3 and y0 < r[3] - .3]
            out += [("字", key, t[4]) for t in self.texts if x1 > t[0] and x0 < t[2] and y1 > t[1] and y0 < t[3]]
        for (a, p, q), (b, u, v) in itertools.combinations(self.lines, 2):
            if a == b:
                continue
            for i, j in ((0, 1), (1, 0)):                       # i の向きに延びる線どうし
                if abs(p[j] - q[j]) < .01 and abs(u[j] - v[j]) < .01 and abs(p[j] - u[j]) < 1.6 \
                        and min(max(p[i], q[i]), max(u[i], v[i])) - max(min(p[i], q[i]), min(u[i], v[i])) > 1:
                    out.append(("重なり", a, b))
        for (a0, b0, a1, b1, k), (c0, d0, c1, d1, n) in itertools.combinations(self.rects, 2):
            if min(a1, c1) - max(a0, c0) > .3 and min(b1, d1) - max(b0, d0) > .3:
                out.append(("箱の重なり", k, n))
        return out

    # ------------------------------------------------ 絵
    def png(self, path: pathlib.Path) -> None:
        from PIL import Image, ImageDraw
        z = ZOOM
        im = Image.new("RGB", (round(self.w * z), round(self.h * z)), "white")
        d = ImageDraw.Draw(im)
        for s in self.shapes:
            if s[0] == "rect":
                _, x, y, w, h, fill, edge, wide, round_, dash = s
                box = [x * z, y * z, (x + w) * z, (y + h) * z]
                d.rounded_rectangle(box, radius=round_ * z, fill=fill, outline=None if dash else edge, width=int(wide * z))
                if dash:
                    for p, q in (((x, y), (x + w, y)), ((x + w, y), (x + w, y + h)), ((x + w, y + h), (x, y + h)), ((x, y + h), (x, y))):
                        self._dashed(d, p, q, edge, wide)
            elif s[0] == "text":
                _, x, y, text, pt, bold, color = s
                d.text((x * z, y * z), text, font=face(int(pt * z), bold), fill=color, anchor="lm")
            elif s[0] == "line":
                _, p, q, color, wide, dash = s
                if dash:
                    self._dashed(d, p, q, color, wide)
                else:
                    d.line([(p[0] * z, p[1] * z), (q[0] * z, q[1] * z)], fill=color, width=max(1, int(wide * z)))
            elif s[0] == "fill":
                d.polygon([(x * z, y * z) for x, y in s[1]], fill=s[2])
            else:
                _, x, y, color = s
                d.ellipse([(x - 2.3) * z, (y - 2.3) * z, (x + 2.3) * z, (y + 2.3) * z], fill=color)
        im = im.resize((round(self.w * SAVED), round(self.h * SAVED)), Image.LANCZOS).quantize(palette=self._palette(), dither=Image.Dither.NONE)   # 色の数を減らすと、ファイルが小さくなる
        im.save(path, format="PNG", optimize=True)

    def _palette(self):
        """図に使った色と、それぞれが地に溶ける途中の色（字と線の縁）。似た色が 1 つにまとめられて、赤い線の色が変わるのを防ぐ。"""
        from PIL import Image, ImageColor
        used = [ImageColor.getrgb(c) for c in dict.fromkeys(c for s in self.shapes for c in s[1:] if isinstance(c, str) and re.fullmatch(r"#[0-9A-Fa-f]{6}", c))]
        colors = list(dict.fromkeys([(255, 255, 255), *used]))
        for i in range(1, 9):                           # 近すぎる色は入れない（絵にするとき、地の白が隣の色に化ける）
            for a in used:
                c = tuple(round(v + (255 - v) * i / 9) for v in a)
                if len(colors) < 256 and all(max(abs(x - y) for x, y in zip(c, z)) >= 10 for z in colors):
                    colors.append(c)
        im = Image.new("P", (1, 1))
        im.putpalette([v for c in (colors + [colors[0]] * 256)[:256] for v in c])
        return im

    @staticmethod
    def _dashed(d, p, q, color, wide) -> None:
        z, long = ZOOM, abs(p[0] - q[0]) + abs(p[1] - q[1])
        ux, uy, at = (q[0] - p[0]) / long, (q[1] - p[1]) / long, 0.0
        while at < long:
            end = min(at + 4, long)
            d.line([((p[0] + ux * at) * z, (p[1] + uy * at) * z), ((p[0] + ux * end) * z, (p[1] + uy * end) * z)], fill=color, width=max(1, int(wide * z)))
            at += 6.5
