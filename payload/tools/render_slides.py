"""render_slides — 原本の YAML を PowerPoint の様式に流し込む（素案）。

考え方（オーナー 2026-12-19）: スライドは「見せる層」。1 枚 1 メッセージ（題 = 結論の一文）で、図と要点の表で見せる。
詳細は文書（Word・Excel）と付録の表に置き、各図・各表に「詳細: DOC-… §… / ID」を出す。図の要素と表の行は原本の ID を持ち、
スライドにしか無い情報は作らない（同じ YAML から出す）。

- 様式: templates/slides/growthnow-slides.pptx（`template` で作り直す。レイアウトと「型」の見本のスライド）
- 対応表: templates/slides/slides.yaml（どのスライドにどの YAML を入れ、どの記載事項を受け持つか）
- 記載事項の一覧: templates/checklists/*.yaml
- 図の配置は layout_* が図形の一覧（座標・大きさ・文字・ID）を返し、draw_layout が描く（SVG の図と配置の考え方をそろえるため）

使い方（依存は pyproject に入るまで --with で足す）:
  uv run --with python-pptx==1.0.2 python tools/render_slides.py template
  uv run --with python-pptx==1.0.2 python tools/render_slides.py render --root <案件> [--out <dir>]   # 省略時は <案件>/deliverables/{工程}/
  uv run --with python-pptx==1.0.2 python tools/render_slides.py coverage
  uv run --with python-pptx==1.0.2 python tools/render_slides.py check <pptx>
  uv run --with python-pptx==1.0.2 python tools/render_slides.py visual <pptx> --out <dir>
"""
from __future__ import annotations

import argparse
import datetime
import fnmatch
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata

import yaml
from lxml import etree
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import doc_style as DS  # noqa: E402  （templates/style.yaml の読み込み）

HERE = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = HERE / "templates/slides/growthnow-slides.pptx"
MAPPING = HERE / "templates/slides/slides.yaml"
CHECKLISTS = HERE / "templates/checklists"

# ---------------------------------------------------------------- 決め事（字体・色・字の大きさ・表の線は templates/style.yaml。値はここに持たない）
_STYLE = DS.load()


def _rgb(name):
    return RGBColor.from_string(DS.color(name))


INK = _rgb("ink")              # 墨: 本文の字
AI = _rgb("indigo")            # 藍: 構造の線・見出しの印・章の番号
AI_TINT = _rgb("indigo_light")  # 薄い藍: 表の見出しの行・システムの境界の地
RULE = _rgb("rule")            # 罫線
MUTED = _rgb("gray")           # 灰: 注記
PAPER = _rgb("white")
FONT = str((_STYLE.get("font") or {}).get("family_en") or DS.font())   # Office のテーマの欧文名（和文も同じ字体）


def _spt(kind):
    v = DS.pt(kind, "slide")
    return int(v) if v == int(v) else v


SIZES = {k: _spt(src) for k, src in (("title", "h1"), ("body", "body"), ("table", "table"), ("box", "box"), ("note", "note"),
                                      ("foot", "foot"), ("chapter", "chapter"))}
MIN_PT = int((_STYLE.get("size") or {}).get("min", 10))   # これより小さい字は使わない（検査でも見る）
_TR = _STYLE.get("table") or {}
HEAD_RULE_PT = float((_TR.get("head_rule") or {}).get("width_pt", 1.5))   # 表の見出しの行の上下の線
ROW_RULE_PT = float((_TR.get("row_rule") or {}).get("width_pt", 0.5))     # 行の区切り
W, H = Inches(13.333), Inches(7.5)
MARGIN = Inches(0.5)
TITLE_TOP, TITLE_H = Inches(0.3), Inches(0.66)
BODY_TOP = Inches(1.2)
BODY_BOTTOM = Inches(6.5)
NOTE_TOP = Inches(6.56)               # 詳細・出典・未確認の帯
FOOT_TOP = Inches(7.08)


# ---------------------------------------------------------------- 文字の幅の見積もり
def _cw(ch):
    """字の幅（em）。英数は BIZ UDPGothic（プロポーショナル）の幅に寄せる（本物の PowerPoint で「FN-010」が 0.55em × 字数より広かった）。"""
    if unicodedata.east_asian_width(ch) in ("W", "F", "A"):
        return 1.0
    if ch.isupper():
        return 0.72
    if ch.isdigit():
        return 0.62
    return 0.55 if ch != " " else 0.32


def text_width_em(s: str) -> float:
    return sum(_cw(ch) for ch in str(s) if ch != "\n")


_TOKEN = re.compile(r"[A-Za-z0-9][A-Za-z0-9.\-_/%]*|.", re.S)


def est_lines(text: str, width_emu: int, pt: float) -> int:
    """PowerPoint・Word の折り返しをまねて行の数を見積もる: 英数の語は途中で折らない（1 行より長い語は折れる）。
    （本物の PowerPoint で測ると、字の数を幅で割るだけでは英数の語の分だけ行が少なく出た。閉じ括弧だけが次の行に落ちることもある）"""
    per = max(1.0, (width_emu / 914400 * 72) / pt / 1.04)
    n = 0
    for para in str(text).split("\n"):
        lines, cur = 1, 0.0
        for tok in _TOKEN.findall(para):
            w_ = text_width_em(tok)
            if cur and cur + w_ > per:
                if w_ > per:  # 1 行より長い語は折るしかない
                    extra = cur + w_ - per
                    lines += 1 + int(extra // per)
                    cur = extra % per
                    continue
                lines += 1
                cur = 0.0
            cur += w_
            while cur > per:  # 行の頭から 1 行を超える語（PowerPoint は「-」の後などで折る）
                lines += 1
                cur -= per
        n += lines
    return n


def label_w(text, pt) -> int:
    """1 行で収まる札の幅（余白と字の幅のぶれを見込む）。"""
    return int(Inches(0.2) + Pt(pt) * text_width_em(text) * 1.12)


def text_h(text, width_emu, pt, pad=None) -> int:
    """全文が収まる高さ（EMU）。字は縮めず「…」で切らず、箱の高さで受ける。"""
    pad = Inches(0.14) if pad is None else pad
    return int(Pt(pt * 1.3) * est_lines(text, max(int(width_emu), Inches(0.3)), pt) + pad)


# ---------------------------------------------------------------- 描画の部品
def _font(run_or_font, pt, bold=False, color=INK):
    f = run_or_font.font if hasattr(run_or_font, "font") else run_or_font
    f.size = Pt(pt)
    f.bold = bold
    f.name = FONT
    f.color.rgb = color
    rpr = f._rPr if hasattr(f, "_rPr") else f._element
    ea = rpr.find(qn("a:ea"))
    if ea is None:
        ea = etree.SubElement(rpr, qn("a:ea"))
    ea.set("typeface", FONT)


def textbox(slide, x, y, w, h, text, pt=SIZES["body"], bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, name=None):
    tb = slide.shapes.add_textbox(int(x), int(y), int(w), int(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    lines = text if isinstance(text, list) else str(text).split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = str(ln)
        _font(r, pt, bold if i == 0 or not isinstance(text, list) else False, color)
    return tb


def _dash(line):
    ln = line._get_or_add_ln()
    etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")


def box(slide, x, y, w, h, text="", pt=SIZES["box"], fill=PAPER, line=AI, dash=False, bold=False, shape=MSO_SHAPE.RECTANGLE,
        align=PP_ALIGN.CENTER, color=INK, line_w=1.0, name=None, anchor=MSO_ANCHOR.MIDDLE, inset=None, compound=None, adj=None):
    s = slide.shapes.add_shape(shape, int(x), int(y), int(w), int(h))
    if name:
        s.name = name
    s.shadow.inherit = False
    if adj:
        for i, v in enumerate(adj):
            s.adjustments[i] = v
    if fill is None:
        s.fill.background()
    else:
        s.fill.solid()
        s.fill.fore_color.rgb = fill
    if line is None:
        s.line.fill.background()
    else:
        s.line.color.rgb = line
        s.line.width = Pt(line_w)
        if dash:
            _dash(s.line)
        if compound:
            s.line._get_or_add_ln().set("cmpd", compound)
    tf = s.text_frame
    tf.word_wrap = True
    l_, t_, r_, b_ = inset or (Inches(0.05), Inches(0.03), Inches(0.05), Inches(0.03))
    tf.margin_left, tf.margin_top, tf.margin_right, tf.margin_bottom = int(l_), int(t_), int(r_), int(b_)
    tf.vertical_anchor = anchor
    lines = text if isinstance(text, list) else str(text).split("\n")
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        r = p.add_run()
        r.text = str(ln)
        _font(r, pt, bold and i == 0, color)
    return s


SIDE_IDX = {"top": 0, "left": 1, "bottom": 2, "right": 3}  # 四角・ひし形・端子・帳票・定義済み処理・円柱の接続点の番号


def _site(shape, side):
    x, y, w, h = shape.left, shape.top, shape.width, shape.height
    return {"top": (x + w // 2, y), "bottom": (x + w // 2, y + h), "left": (x, y + h // 2), "right": (x + w, y + h // 2)}[side]


def _line_style(c, color=AI, dash=False, arrow=False, w=1.0):
    c.line.color.rgb = color
    c.line.width = Pt(w)
    ln = c.line._get_or_add_ln()
    if dash:
        etree.SubElement(ln, qn("a:prstDash")).set("val", "dash")
    if arrow:
        etree.SubElement(ln, qn("a:tailEnd")).set("type", "triangle")


def _seg(slide, p, q, begin=None, end=None, arrow=False, dash=False, color=AI, name=None):
    """直線のコネクタ 1 本。begin・end は (図形, 辺) で、貼れば人が箱を動かしても端がついてくる。"""
    c = slide.shapes.add_connector(MSO_CONNECTOR.STRAIGHT, int(p[0]), int(p[1]), int(q[0]), int(q[1]))
    if begin:
        c.begin_connect(begin[0], SIDE_IDX[begin[1]])
    if end:
        c.end_connect(end[0], SIDE_IDX[end[1]])
    if name:
        c.name = name
    _line_style(c, color, dash, arrow)
    return c


def route(slide, a, b, a_side, b_side, arrow=True, dash=False, name="線", via=None):
    """2 つの図形を結ぶ。

    PowerPoint は折れ線のコネクタ（bentConnector）を、つないだ辺の向きと回転・反転・調整値から描き直すので、
    python-pptx の作る折れ線は向きが合わない所で端に余計な線が出る（PowerPoint で確かめた）。
    そこで、右 → 左で前へ進む線だけを 1 本の折れ線（向きが合う形）にし、それ以外は直線のコネクタを
    縦・横に組み合わせる。最初の線の始まりと最後の線の終わりは図形に貼る（途中の継ぎ目は貼れない）。
    """
    p, q = _site(a, a_side), _site(b, b_side)
    if a_side == "right" and b_side == "left" and q[0] > p[0]:
        if abs(p[1] - q[1]) < Inches(0.02):
            return [_seg(slide, p, q, (a, a_side), (b, b_side), arrow, dash, name=name)]
        c = slide.shapes.add_connector(MSO_CONNECTOR.ELBOW, int(p[0]), int(p[1]), int(q[0]), int(q[1]))
        c.begin_connect(a, SIDE_IDX[a_side])
        c.end_connect(b, SIDE_IDX[b_side])
        c.name = name
        _line_style(c, AI, dash, arrow)
        return [c]
    pts = [p]
    if a_side in ("bottom", "top") and b_side in ("bottom", "top"):
        if a_side == b_side:  # 下 → 下・上 → 上（差し戻しの U の字）
            my = via if via is not None else ((max(p[1], q[1]) + Inches(0.2)) if a_side == "bottom" else (min(p[1], q[1]) - Inches(0.2)))
        else:
            my = via if via is not None else (p[1] + q[1]) // 2
        pts += [(p[0], my), (q[0], my)]
    elif a_side in ("bottom", "top") and b_side in ("left", "right"):
        pts += [(p[0], q[1])]
    elif a_side in ("left", "right") and b_side in ("bottom", "top"):
        pts += [(q[0], p[1])]
    else:  # 右 → 左で後ろへ戻る等: 外側を回る
        mx = via if via is not None else max(p[0], q[0]) + Inches(0.2)
        pts += [(mx, p[1]), (mx, q[1])]
    pts.append(q)
    pts = [pt for i, pt in enumerate(pts) if i == 0 or pt != pts[i - 1]]
    out = []
    for i in range(len(pts) - 1):
        first, last = i == 0, i == len(pts) - 2
        out.append(_seg(slide, pts[i], pts[i + 1], (a, a_side) if first else None, (b, b_side) if last else None,
                        arrow=arrow and last, dash=dash, name=f"{name}（{i + 1}/{len(pts) - 1}）"))
    return out


def tree(slide, parent, children, name="線"):
    """体制図の木: 親の下から縦 → 子の並びの上に横の線（バス）→ 各子へ縦。縦の線は親・子に貼る。"""
    if not children:
        return []
    px, pb = _site(parent, "bottom")
    tops = [_site(c, "top") for c in children]
    bus = (pb + min(t[1] for t in tops)) // 2
    out = []
    if len(children) == 1 and abs(tops[0][0] - px) < Inches(0.02):
        return [_seg(slide, (px, pb), tops[0], (parent, "bottom"), (children[0], "top"), name=name)]
    out.append(_seg(slide, (px, pb), (px, bus), (parent, "bottom"), None, name=f"{name}（親）"))
    xs = [px] + [t[0] for t in tops]
    out.append(_seg(slide, (min(xs), bus), (max(xs), bus), name=f"{name}（横）"))
    for c, t in zip(children, tops):
        out.append(_seg(slide, (t[0], bus), t, None, (c, "top"), name=f"{name}（子）"))
    return out


def tag(slide, x, y, text, dash=True):
    """未決・仮の印。色に頼らず、枠の線の種類と文字で分かるようにする（白黒の印刷でも読める）。"""
    w = label_w(text, SIZES["note"])
    return box(slide, x, y, w, Inches(0.26), text, pt=SIZES["note"], fill=PAPER, line=INK, dash=dash, bold=True, line_w=0.75, name=f"印:{text}")


# ---------------------------------------------------------------- 図形の一覧 → 描く
SHAPE_OF = {"rect": MSO_SHAPE.RECTANGLE, "diamond": MSO_SHAPE.DIAMOND, "document": MSO_SHAPE.FLOWCHART_DOCUMENT,
            "multidocument": MSO_SHAPE.FLOWCHART_MULTIDOCUMENT, "external": MSO_SHAPE.FLOWCHART_PREDEFINED_PROCESS,
            "terminator": MSO_SHAPE.FLOWCHART_TERMINATOR, "can": MSO_SHAPE.CAN, "hcan": MSO_SHAPE.FLOWCHART_DIRECT_ACCESS_STORAGE,
            "oval": MSO_SHAPE.OVAL, "round2": MSO_SHAPE.ROUND_2_SAME_RECTANGLE, "manual": MSO_SHAPE.FLOWCHART_MANUAL_OPERATION,
            "display": MSO_SHAPE.FLOWCHART_DISPLAY, "gear": MSO_SHAPE.GEAR_6, "card": MSO_SHAPE.FLOWCHART_CARD,
            "tape": MSO_SHAPE.FLOWCHART_PUNCHED_TAPE, "arc": MSO_SHAPE.BLOCK_ARC, "or": MSO_SHAPE.FLOWCHART_OR,
            "offpage": MSO_SHAPE.FLOWCHART_OFFPAGE_CONNECTOR, "chevron": MSO_SHAPE.CHEVRON, "pentagon": MSO_SHAPE.PENTAGON}
STYLE = {  # style → 塗り・線・線の種類・太字・線の太さ
    "node": dict(fill=PAPER, line=AI, dash=False, bold=False, line_w=1.0),
    "node_strong": dict(fill=PAPER, line=AI, dash=False, bold=True, line_w=1.5),
    "arrow": dict(fill=AI_TINT, line=AI, dash=False, bold=True, line_w=1.0),       # 大日程の矢羽根
    "arrow_tbd": dict(fill=PAPER, line=AI, dash=True, bold=True, line_w=1.0),      # 端が決まっていない矢羽根（破線）
    "milestone": dict(fill=AI, line=AI, dash=False, bold=False, line_w=0.75),     # 里程標の◆
    "tbd": dict(fill=PAPER, line=AI, dash=True, bold=False, line_w=1.0),
    "actor": dict(fill=PAPER, line=INK, dash=False, bold=False, line_w=1.0),
    "start": dict(fill=PAPER, line=INK, dash=False, bold=True, line_w=1.0),
    "end": dict(fill=PAPER, line=INK, dash=False, bold=True, line_w=2.75),
    "system": dict(fill=AI_TINT, line=AI, dash=False, bold=False, line_w=1.25),
    "zone": dict(fill=PAPER, line=RULE, dash=False, bold=False, line_w=0.75),
    "zone_dash": dict(fill=PAPER, line=RULE, dash=True, bold=False, line_w=0.75),
    "frame": dict(fill=None, line=RULE, dash=False, bold=False, line_w=0.75),
    "lane": dict(fill=PAPER, line=RULE, dash=False, bold=False, line_w=0.75),
    "lane_system": dict(fill=AI_TINT, line=RULE, dash=False, bold=False, line_w=0.75),
    "lane_head": dict(fill=PAPER, line=RULE, dash=False, bold=False, line_w=0.75),
    "phase": dict(fill=AI_TINT, line=RULE, dash=False, bold=True, line_w=0.75),
    "bar": dict(fill=AI, line=None, dash=False, bold=False, line_w=0),
    "bar2": dict(fill=AI_TINT, line=AI, dash=False, bold=False, line_w=0.75),
    "bar3": dict(fill=PAPER, line=INK, dash=False, bold=False, line_w=1.0),
    "icon_fill": dict(fill=AI, line=AI, dash=False, bold=False, line_w=0.75),
    "icon_line": dict(fill=PAPER, line=AI, dash=False, bold=False, line_w=1.0),
    "icon_tbd": dict(fill=PAPER, line=INK, dash=True, bold=True, line_w=1.0),
}

# 全体図の要素の種類（HTML の図と語彙をそろえる）と、その形
ELEM_KINDS = {"user": "人（社内）", "user_ext": "人（社外）", "screen": "画面", "app": "アプリ", "api": "API", "batch": "バッチ",
              "db": "DB", "storage": "ファイルの置き場", "queue": "連携の置き場", "document": "帳票・文書", "external": "外部のシステム",
              "auth": "認証", "monitor": "監視", "network": "ネットワーク"}
# 業務フローのレーンの種類と、手順の対応の手段
LANE_TYPES = {"社外の人": "user_ext", "社内の人": "user", "新しいシステム": "newsys", "外部のシステム": "extsys", "未定": "unknown"}
MEANS = {"manual": "手作業", "screen": "画面", "auto": "自動", "external": "外部のシステム", "paper": "紙", "phone": "電話", "fax": "FAX", "email": "メール"}


def icon_items(kind, x, y, s, name):
    """小さなアイコンを PowerPoint の標準の図形で組む。名前は「アイコン:種類」（人が後で絵に差し替えられる）。"""
    out = []

    def add(shape, style, dx, dy, w, h, **k):
        out.append({"type": "node", "id": f"{name}#{len(out)}", "role": f"アイコン:{kind}", "shape": shape, "style": style,
                    "x": x + int(s * dx), "y": y + int(s * dy), "w": int(s * w), "h": int(s * h), "text": "", **k})

    if kind in ("user", "user_ext"):
        st = "icon_fill" if kind == "user" else "icon_line"
        add("oval", st, 0.3, 0.0, 0.4, 0.4)
        add("round2", st, 0.1, 0.46, 0.8, 0.54)
        if kind == "user_ext":
            add("rect", "icon_fill", 0.78, 0.0, 0.22, 0.22)          # 社外の印
    elif kind in ("newsys", "app", "screen_icon"):
        add("rect", "icon_fill", 0.0, 0.08, 1.0, 0.62)
        add("rect", "icon_fill", 0.38, 0.72, 0.24, 0.12)
        add("rect", "icon_fill", 0.2, 0.84, 0.6, 0.1)
    elif kind in ("extsys", "external"):
        add("external", "icon_line", 0.0, 0.15, 1.0, 0.7)
    elif kind == "unknown":
        out.append({"type": "node", "id": f"{name}#0", "role": "アイコン:unknown", "shape": "oval", "style": "icon_tbd",
                    "x": x, "y": y, "w": s, "h": s, "text": "?", "pt": 10, "inset": (0, 0, 0, 0)})
    elif kind == "manual":
        add("manual", "icon_line", 0.0, 0.15, 1.0, 0.7)
    elif kind == "screen":
        add("display", "icon_line", 0.0, 0.15, 1.0, 0.7)
    elif kind in ("auto", "batch"):
        add("gear", "icon_fill", 0.05, 0.05, 0.9, 0.9)
    elif kind in ("paper", "fax"):
        add("document", "icon_line", 0.05, 0.1, 0.9, 0.8)
    elif kind == "phone":
        add("round2", "icon_fill", 0.25, 0.05, 0.5, 0.9)
    elif kind == "email":
        add("card", "icon_line", 0.0, 0.2, 1.0, 0.65)
    elif kind == "auth":
        add("arc", "icon_fill", 0.22, 0.0, 0.56, 0.6)
        add("rect", "icon_fill", 0.12, 0.42, 0.76, 0.56)
    elif kind == "monitor":
        add("arc", "icon_fill", 0.0, 0.2, 1.0, 1.0)
    elif kind == "network":
        add("or", "icon_line", 0.05, 0.05, 0.9, 0.9)
    return out


def _text_area(kind, w, h):
    """形ごとの、文字を置ける幅と高さ（概算）。"""
    if kind == "diamond":
        return int(w * 0.5) - Inches(0.06), int(h * 0.5)
    if kind in ("db", "storage"):
        return w - Inches(0.12), int(h * (0.68 if kind == "db" else 0.86))
    if kind == "queue":
        return int(w * 0.72) - Inches(0.12), h - Inches(0.06)
    if kind == "external":
        return int(w * 0.76) - Inches(0.12), h - Inches(0.06)
    if kind == "document":
        return w - Inches(0.12), int(h * 0.78)
    if kind == "terminator":
        return int(w * 0.82) - Inches(0.1), h - Inches(0.06)
    return w - Inches(0.12), h - Inches(0.06)


def elem_items(kind, eid, x, y, w, h, text, tbd=False, role="AR", pt=10, multi=False, icons=()):
    """全体図の要素を種類ごとの形で描くための図形の一覧。本体の id が eid（線はここに貼る）。"""
    st = "tbd" if tbd else "node"
    body = {"type": "node", "id": eid, "role": role, "x": x, "y": y, "w": w, "h": h, "text": text, "pt": pt, "style": st, "kind": kind}
    mark = None
    if kind == "db":
        body.update(shape="can", inset=(Inches(0.05), int(h * 0.26), Inches(0.05), Inches(0.03)))
    elif kind == "storage":
        body.update(shape="can", adj=[0.1], inset=(Inches(0.05), int(h * 0.12), Inches(0.05), Inches(0.03)))
    elif kind == "queue":
        body.update(shape="hcan", inset=(Inches(0.03), Inches(0.03), Inches(0.03), Inches(0.03)))  # 字の入る所は形が決める（幅の半分ほど）
    elif kind == "document":
        body.update(shape="multidocument" if multi else "document", inset=(Inches(0.05), Inches(0.03), Inches(0.05), int(h * 0.2)))
    elif kind == "external":
        body.update(shape="external", inset=(int(w * 0.12), Inches(0.03), int(w * 0.12), Inches(0.03)), style="tbd" if tbd else "actor")
    elif kind == "batch":
        body.update(compound="dbl", line_w=3.0)
        mark = "batch"
    elif kind in ("auth", "monitor", "network"):
        mark = kind
    out = [body]
    if kind == "screen":  # 窓の枠: 上に細い帯
        out.append({"type": "node", "id": f"{eid}#帯", "role": "飾り", "shape": "rect", "style": "icon_fill", "x": x, "y": y, "w": w, "h": Inches(0.08), "text": ""})
        body["inset"] = (Inches(0.05), Inches(0.1), Inches(0.05), Inches(0.03))
    if kind == "api":  # 左右に端子の印
        for dx in (-Inches(0.05), w - Inches(0.05)):
            out.append({"type": "node", "id": f"{eid}#端子{dx}", "role": "飾り", "shape": "rect", "style": "icon_fill",
                        "x": x + dx, "y": y + h // 2 - Inches(0.05), "w": Inches(0.1), "h": Inches(0.1), "text": ""})
    if mark:  # 左上の角に小さな印（箱の縁にまたがせ、文字の場所を食わない）
        out += icon_items(mark, x + Inches(0.06), y - Inches(0.1), Inches(0.22), f"{eid}#印")
    for i, path in enumerate(icons):  # 技術のアイコンは右上の角に小さく
        out.append({"type": "picture", "path": path, "x": x + w - Inches(0.3) * (i + 1), "y": y - Inches(0.12), "s": Inches(0.26), "name": f"技術:{eid}"})
    return out


def legend_items(entries, x, y, w, pt=10, compact=False):
    """凡例: [(種類, 文字)] を形つきで並べる。種類は elem・icon・style の別を持つ。compact: 行を低く・間を詰める。返す: (図形の一覧, 高さ)。"""
    items, cx, cy, rowh = [], x, y, (Inches(0.22) if compact else Inches(0.3))
    sep = Inches(0.06) if compact else Inches(0.12)
    for kind, label, how in entries:
        lw = label_w(label, pt) - (Inches(0.03) if compact else 0)
        sw = (Inches(0.3) if how in ("elem", "shape") else Inches(0.2)) if compact else (Inches(0.36) if how in ("elem", "shape") else Inches(0.24))
        if cx + sw + lw > x + w:
            cx, cy = x, cy + rowh
        if how == "elem" and kind in ("user", "user_ext"):  # 人は形でなくアイコンで示す
            items += icon_items(kind, cx + Inches(0.03), cy + Inches(0.01), min(sw, Inches(0.22)), f"凡例:{kind}")
        elif how == "elem":
            items += [dict(it, id=f"凡例:{kind}:{it['id']}", role="凡例") for it in
                      elem_items(kind, f"凡例:{kind}", cx, cy + Inches(0.04), sw, Inches(0.22), "", role="凡例", icons=())
                      if it["type"] == "node"]
        elif how == "icon":
            items += icon_items(kind, cx, cy + Inches(0.02), min(sw, rowh - Inches(0.04)), f"凡例:{kind}")
        elif how == "shape":
            shape, style = kind
            items.append({"type": "node", "id": f"凡例:{label}", "role": "凡例", "shape": shape, "style": style,
                          "x": cx, "y": cy + Inches(0.03), "w": sw, "h": rowh - Inches(0.06), "text": ""})
        items.append({"type": "text", "x": cx + sw + Inches(0.03), "y": cy, "w": lw, "h": rowh, "text": label, "pt": pt, "valign": "middle"})
        cx += sw + lw + sep
    return items, cy + rowh - y


def draw_layout(slide, items):
    """layout_* が返した図形の一覧を描く。node は id で引けるようにして、edge・tree を図形に貼る。"""
    shapes = {}
    for it in items:
        k = it["type"]
        if k == "node":
            st = dict(STYLE[it.get("style", "node")])
            if "line_w" in it:
                st["line_w"] = it["line_w"]
            if it.get("first_bold"):
                st["bold"] = True
            anchor = MSO_ANCHOR.TOP if it.get("valign") == "top" else MSO_ANCHOR.MIDDLE
            align = PP_ALIGN.LEFT if it.get("align") == "left" else PP_ALIGN.CENTER
            s = box(slide, it["x"], it["y"], it["w"], it["h"], it.get("text", ""), pt=it.get("pt", SIZES["box"]), shape=SHAPE_OF[it.get("shape", "rect")],
                    name=f"{it.get('role', '図')}:{it['id']}", anchor=anchor, align=align, inset=it.get("inset"),
                    compound=it.get("compound"), adj=it.get("adj"), **st)
            shapes[it["id"]] = s
        elif k == "text":
            textbox(slide, it["x"], it["y"], it["w"], it["h"], it["text"], pt=it.get("pt", SIZES["note"]), bold=it.get("bold", False),
                    color={"muted": MUTED, "ai": AI, "ink": INK}[it.get("color", "muted")],
                    align={"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}[it.get("align", "left")],
                    anchor=MSO_ANCHOR.MIDDLE if it.get("valign") == "middle" else MSO_ANCHOR.TOP, name=it.get("name"))
        elif k == "tag":
            tag(slide, it["x"], it["y"], it["text"], dash=it.get("dash", True))
        elif k == "rule":
            _seg(slide, (it["x1"], it["y1"]), (it["x2"], it["y2"]), color={"ink": INK, "rule": RULE, "muted": MUTED, "ng": _rgb("ng")}[it.get("color", "ink")],
                 dash=it.get("dash", False), name=it.get("name", "罫")).line.width = Pt(it.get("w", 2.25))
        elif k == "picture":
            pic = slide.shapes.add_picture(str(it["path"]), int(it["x"]), int(it["y"]), int(it["s"]), int(it["s"]))
            pic.name = it.get("name", "絵")
    for it in items:
        if it["type"] == "edge" and it["from"] in shapes and it["to"] in shapes:
            route(slide, shapes[it["from"]], shapes[it["to"]], it.get("from_side", "bottom"), it.get("to_side", "top"),
                  arrow=it.get("arrow", True), dash=it.get("dash", False), name=it.get("name") or f"線:{it['from']}→{it['to']}", via=it.get("via"))
            if it.get("label"):
                a, b = shapes[it["from"]], shapes[it["to"]]
                mx = (a.left + a.width + b.left) // 2
                lw = label_w(it["label"], SIZES["note"])
                my = min(a.top + a.height // 2, b.top + b.height // 2)
                textbox(slide, mx - lw // 2, my - Inches(0.32), lw, Inches(0.28), it["label"], pt=SIZES["note"], color=MUTED, align=PP_ALIGN.CENTER, name="線の名前")
        elif it["type"] == "tree" and it["parent"] in shapes:
            tree(slide, shapes[it["parent"]], [shapes[c] for c in it["children"] if c in shapes], name=f"線:{it['parent']}")
    return shapes


# ---------------------------------------------------------------- 様式（レイアウト）
LAYOUTS = {0: "表紙", 1: "本文", 2: "章扉", 3: "2 段", 4: "比較", 5: "図・表", 6: "白紙", 7: "目次"}


def _theme(prs):
    from pptx.opc.constants import RELATIONSHIP_TYPE as RT
    theme = prs.slide_master.part.part_related_by(RT.THEME)
    root = etree.fromstring(theme.blob)
    ns = {"a": "http://schemas.openxmlformats.org/drawingml/2006/main"}
    root.find(".//a:fontScheme", ns).set("name", "GrowthNow")
    for tg in ("majorFont", "minorFont"):
        f = root.find(f".//a:fontScheme/a:{tg}", ns)
        f.find("a:latin", ns).set("typeface", FONT)
        f.find("a:ea", ns).set("typeface", FONT)
        for s in f.findall("a:font", ns):
            if s.get("script") == "Jpan":
                s.set("typeface", FONT)
    cs = root.find(".//a:clrScheme", ns)
    cs.set("name", "GrowthNow")
    c = DS.color
    # テーマの色: 5 色は style.yaml。accent3・4・6 は PowerPoint のグラフの既定の色の代わり（生成器は使わない）
    colors = {"dk1": c("ink"), "lt1": c("white"), "dk2": c("indigo"), "lt2": c("indigo_light"), "accent1": c("indigo"), "accent2": c("gray"),
              "accent3": "8A9AA8", "accent4": "3F6E8C", "accent5": c("rule"), "accent6": "6B7B5E", "hlink": c("indigo"), "folHlink": c("gray")}
    for k, v in colors.items():
        el = cs.find(f"a:{k}", ns)
        for c in list(el):
            el.remove(c)
        etree.SubElement(el, qn("a:srgbClr")).set("val", v)
    theme._blob = etree.tostring(root, xml_declaration=True, encoding="UTF-8", standalone=True)


def _place(ph, x, y, w, h, pt=None, bold=None, color=None, bullet=True):
    ph.left, ph.top, ph.width, ph.height = int(x), int(y), int(w), int(h)
    if pt is None:
        return
    txBody = ph._element.find(qn("p:txBody"))
    lst = txBody.find(qn("a:lstStyle"))
    for c in list(lst):
        lst.remove(c)
    lvl = etree.SubElement(lst, qn("a:lvl1pPr"))
    lvl.set("algn", "l")
    if not bullet:
        lvl.set("marL", "0")
        lvl.set("indent", "0")
        etree.SubElement(lvl, qn("a:buNone"))
    d = etree.SubElement(lvl, qn("a:defRPr"))
    d.set("sz", str(int(pt * 100)))
    if bold is not None:
        d.set("b", "1" if bold else "0")
    sf = etree.SubElement(d, qn("a:solidFill"))
    etree.SubElement(sf, qn("a:srgbClr")).set("val", color or DS.color("ink"))
    etree.SubElement(d, qn("a:latin")).set("typeface", FONT)
    etree.SubElement(d, qn("a:ea")).set("typeface", FONT)


def _master_text_styles(master):
    ts = master._element.find(qn("p:txStyles"))
    for st, sizes in (("p:titleStyle", [SIZES["title"]]), ("p:bodyStyle", [16, 14, 12, 12, 12, 12, 12, 12, 12]), ("p:otherStyle", None)):
        el = ts.find(qn(st))
        for i, lvl in enumerate([x for x in el if x.tag.endswith("pPr")]):
            d = lvl.find(qn("a:defRPr"))
            if d is None:
                continue
            if sizes and i < len(sizes):
                d.set("sz", str(sizes[i] * 100))
            if st == "p:titleStyle":
                d.set("b", "1")
                lvl.set("algn", "l")
            if st == "p:bodyStyle":
                bu = lvl.find(qn("a:buChar"))
                if bu is not None:
                    bu.set("char", "・" if i == 0 else "－")
            for t in ("a:latin", "a:ea"):
                e = d.find(qn(t))
                if e is None:
                    e = etree.SubElement(d, qn(t))
                e.set("typeface", FONT)


class _Scratch:
    """マスタとレイアウトには図形を直接足せないので、仮のスライドで作ってから spTree へ写す。"""

    def __init__(self, prs):
        self.prs = prs
        self.slide = prs.slides.add_slide(prs.slide_layouts[6])

    def put(self, target, make):
        shp = make(self.slide.shapes)
        el = shp._element
        el.getparent().remove(el)
        target._element.cSld.spTree.append(el)

    def close(self):
        lst = self.prs.slides._sldIdLst
        sid = lst[-1]
        self.prs.part.drop_rel(sid.rId)
        lst.remove(sid)


def _rule(color=RULE, w=0.75, x1=0, y1=0, x2=0, y2=0):
    def make(shapes):
        ln = shapes.add_connector(MSO_CONNECTOR.STRAIGHT, int(x1), int(y1), int(x2), int(y2))
        ln.line.color.rgb = color
        ln.line.width = Pt(w)
        return ln
    return make


def _bar(x, y, w, h, color=AI):
    def make(shapes):
        b = shapes.add_shape(MSO_SHAPE.RECTANGLE, int(x), int(y), int(w), int(h))
        b.fill.solid()
        b.fill.fore_color.rgb = color
        b.line.fill.background()
        b.shadow.inherit = False
        return b
    return make


def build_template(path: pathlib.Path = TEMPLATE) -> pathlib.Path:
    prs = Presentation()
    prs.slide_width, prs.slide_height = W, H
    _theme(prs)
    master = prs.slide_master
    _master_text_styles(master)
    for ph in master.placeholders:
        idx = ph.placeholder_format.idx
        if idx == 0:
            _place(ph, MARGIN, TITLE_TOP, W - 2 * MARGIN, TITLE_H)
        elif idx == 1:
            _place(ph, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
        else:  # 日付・フッタ・番号の枠は使わない（生成器が文書 ID とページを書く）
            ph._element.getparent().remove(ph._element)
    # マスタ: 見出しの下の罫線と短い藍の印、フッタの上の罫線（表紙と章扉では出さない）
    sc = _Scratch(prs)
    sc.put(master, _rule(x1=MARGIN, y1=TITLE_TOP + TITLE_H + Inches(0.06), x2=W - MARGIN, y2=TITLE_TOP + TITLE_H + Inches(0.06)))
    sc.put(master, _bar(MARGIN, TITLE_TOP + TITLE_H + Inches(0.03), Inches(0.9), Inches(0.06)))
    sc.put(master, _rule(x1=MARGIN, y1=FOOT_TOP - Inches(0.04), x2=W - MARGIN, y2=FOOT_TOP - Inches(0.04)))

    lays = list(prs.slide_layouts)
    for idx, name in LAYOUTS.items():
        lays[idx]._element.cSld.set("name", name)
    for lay in lays[len(LAYOUTS):]:
        prs.slide_layouts.remove(lay)
    bw = W - 2 * MARGIN
    for idx, lay in enumerate(list(prs.slide_layouts)):
        phs = {p.placeholder_format.idx: p for p in lay.placeholders}
        for k, p in list(phs.items()):
            if k >= 10:  # 日付・フッタ・番号
                p._element.getparent().remove(p._element)
                del phs[k]
        name = LAYOUTS[idx]
        if name == "表紙":
            lay._element.set("showMasterSp", "0")
            _place(phs[0], Inches(0.9), Inches(2.25), Inches(11.5), Inches(1.4), pt=34, bold=True)
            _place(phs[1], Inches(0.9), Inches(3.85), Inches(11.5), Inches(1.6), pt=16, color=DS.color("gray"), bullet=False)
            sc.put(lay, _bar(Inches(0.9), Inches(2.05), Inches(1.4), Inches(0.08)))
            sc.put(lay, _rule(x1=Inches(0.9), y1=Inches(6.6), x2=W - Inches(0.9), y2=Inches(6.6)))
        elif name == "章扉":
            lay._element.set("showMasterSp", "0")
            _place(phs[0], Inches(3.6), Inches(2.55), Inches(9.0), Inches(1.1), pt=30, bold=True)
            _place(phs[1], Inches(3.6), Inches(3.7), Inches(9.0), Inches(1.4), pt=14, color=DS.color("gray"), bullet=False)
            sc.put(lay, _rule(color=AI, w=2.25, x1=Inches(3.25), y1=Inches(1.6), x2=Inches(3.25), y2=Inches(5.9)))
        elif name == "本文":
            _place(phs[0], MARGIN, TITLE_TOP, bw, TITLE_H, pt=SIZES["title"], bold=True)
            _place(phs[1], MARGIN, BODY_TOP, bw, BODY_BOTTOM - BODY_TOP)
        elif name in ("2 段", "比較"):
            _place(phs[0], MARGIN, TITLE_TOP, bw, TITLE_H, pt=SIZES["title"], bold=True)
            half = (bw - Inches(0.4)) // 2
            others = sorted([p for k, p in phs.items() if k != 0], key=lambda p: (p.left, p.top))
            if name == "2 段":
                for j, p in enumerate(others[:2]):
                    _place(p, MARGIN + j * (half + Inches(0.4)), BODY_TOP, half, BODY_BOTTOM - BODY_TOP)
            else:
                heads = sorted([p for p in others if p.height < Inches(1)], key=lambda p: p.left)
                bodies = sorted([p for p in others if p not in heads], key=lambda p: p.left)
                for j, p in enumerate(heads):
                    _place(p, MARGIN + j * (half + Inches(0.4)), BODY_TOP, half, Inches(0.45), pt=15, bold=True, color=DS.color("indigo"))
                for j, p in enumerate(bodies):
                    _place(p, MARGIN + j * (half + Inches(0.4)), BODY_TOP + Inches(0.55), half, BODY_BOTTOM - BODY_TOP - Inches(0.55))
        elif name == "図・表":
            _place(phs[0], MARGIN, TITLE_TOP, bw, TITLE_H, pt=SIZES["title"], bold=True)
        elif name == "目次":
            _place(phs[0], MARGIN, TITLE_TOP, bw, TITLE_H, pt=SIZES["title"], bold=True)
            others = [p for k, p in phs.items() if k != 0]
            big = max(others, key=lambda p: p.width * p.height)
            _place(big, Inches(1.4), BODY_TOP + Inches(0.2), Inches(10.5), BODY_BOTTOM - BODY_TOP - Inches(0.2), pt=16)
            for p in others:
                if p is not big:
                    p._element.getparent().remove(p._element)
    sc.close()
    _pattern_slides(prs)
    _fix_props(prs, "GrowthNow スライドの様式（素案）")
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)
    return path


def _fix_props(prs, title):
    cp = prs.core_properties
    cp.title = title
    cp.author = "GrowthNow ハーネス"
    cp.last_modified_by = "GrowthNow ハーネス"
    fixed = datetime.datetime(2026, 12, 19, 0, 0, 0)
    cp.created = cp.modified = fixed
    cp.revision = 1


def layout(prs, name):
    for lay in prs.slide_layouts:
        if lay.name == name:
            return lay
    raise KeyError(name)


# ---------------------------------------------------------------- スライドを作る土台
class Deck:
    def __init__(self, prs, doc_id, doc_title):
        self.prs = prs
        self.doc_id = doc_id
        self.doc_title = doc_title
        self.slides = []      # {slide, covers, layout}
        self.chapter = 0
        self.appendix = []    # 付録に回す詳細の表（題, 見出し, 行, 幅, 寄せ[, 受け持つ記載事項]）
        self.mapping = {}     # slides.yaml の中身（付録の置き場所の表が他の枚の covers を見る）

    def add(self, lay_name, title=None, covers=None, detail=None, note=None, source=None):
        s = self.prs.slides.add_slide(layout(self.prs, lay_name))
        if title is not None and s.shapes.title is not None:
            s.shapes.title.text = title
            pt = {"表紙": 34, "章扉": 30}.get(lay_name, SIZES["title"])
            if lay_name not in ("表紙", "章扉"):
                per = (W - 2 * MARGIN) / Pt(1)
                if text_width_em(title) * SIZES["title"] > per * 0.97:
                    pt = 18  # 1 行に入らなければ 18pt の 2 行まで。切らない（3 行になる題は検査で拾う）
            for p in s.shapes.title.text_frame.paragraphs:
                for r in p.runs:
                    _font(r, pt, True)
        self.slides.append({"slide": s, "covers": list(covers or []), "layout": lay_name, "title": title})
        if lay_name not in ("表紙", "章扉", "目次"):
            self._band(s, detail, note, source)
        return s

    def _band(self, s, detail, note, source):
        parts = []
        if detail:
            parts.append("詳細: " + detail)
        if source:
            parts.append("出典: " + source)
        if note:
            parts.append("未確認: " + note)
        if parts:
            textbox(s, MARGIN, NOTE_TOP, W - 2 * MARGIN, Inches(0.46), "　｜　".join(parts), pt=SIZES["note"], color=MUTED, name="詳細と注記")

    def chapter_slide(self, title, lead=""):
        self.chapter += 1
        s = self.add("章扉", title)
        if lead:
            s.placeholders[1].text = lead
            for p in s.placeholders[1].text_frame.paragraphs:
                for r in p.runs:
                    _font(r, 14, False, MUTED)
        else:
            s.placeholders[1]._element.getparent().remove(s.placeholders[1]._element)
        textbox(s, Inches(0.6), Inches(2.25), Inches(2.45), Inches(1.9), f"{self.chapter:d}", pt=SIZES["chapter"], bold=True, color=AI, align=PP_ALIGN.RIGHT, name="章の番号")
        return s

    def finish(self):
        n = len(self.prs.slides)
        for i, s in enumerate(self.prs.slides, 1):
            if s.slide_layout.name == "表紙":
                continue
            textbox(s, MARGIN, FOOT_TOP, Inches(9), Inches(0.3), f"{self.doc_id}　{self.doc_title}", pt=SIZES["foot"], color=MUTED, name="フッタ")
            textbox(s, W - MARGIN - Inches(1.6), FOOT_TOP, Inches(1.6), Inches(0.3), f"{i} / {n}", pt=SIZES["foot"], color=MUTED, align=PP_ALIGN.RIGHT, name="ページ")


def body_text(slide, lines, pt=SIZES["body"]):
    ph = slide.placeholders[1]
    tf = ph.text_frame
    tf.clear()
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        lvl = 0
        if isinstance(ln, (tuple, list)):
            lvl, ln = ln
        p.level = lvl
        r = p.add_run()
        r.text = str(ln)
        _font(r, pt if lvl == 0 else pt - 2)


# ---------------------------------------------------------------- 表（標準・分割・マトリクス・比較）
NUM = re.compile(r"^-?\d+(\.\d+)?$")


def fmt_cell(v, kind=None):
    if v is None or v == "" or v == []:
        return "—"
    if isinstance(v, list):
        return "・".join(str(x) for x in v)
    if isinstance(v, bool):
        return "○" if v else ""
    if isinstance(v, (int, float)) or (isinstance(v, str) and NUM.match(v)):
        x = float(v)
        if kind == "money":
            return f"{x:,.0f}"
        return f"{int(x):,}" if x == int(x) else f"{x:,.2f}".rstrip("0").rstrip(".")
    return str(v)


def _cell_borders(cell, top=None, bottom=RULE, w=0.75):
    tcPr = cell._tc.get_or_add_tcPr()
    for old in [c for c in tcPr if c.tag in (qn("a:lnL"), qn("a:lnR"), qn("a:lnT"), qn("a:lnB"))]:
        tcPr.remove(old)
    fills = [c for c in tcPr if c.tag in (qn("a:solidFill"), qn("a:noFill"))]
    for f in fills:
        tcPr.remove(f)
    for tg, col in (("a:lnL", None), ("a:lnR", None), ("a:lnT", top), ("a:lnB", bottom)):
        ln = etree.SubElement(tcPr, qn(tg))
        if col is None:
            ln.set("w", "0")
            etree.SubElement(ln, qn("a:noFill"))
        else:
            ln.set("w", str(int(Pt(w))))
            sf = etree.SubElement(ln, qn("a:solidFill"))
            etree.SubElement(sf, qn("a:srgbClr")).set("val", str(col))
    for f in fills:  # スキーマの順: 罫線の後に塗り
        tcPr.append(f)


def row_height(row, ws, pt):
    lines = max(est_lines(str(v), max(wj - Inches(0.14), Inches(0.3)), pt) for v, wj in zip(row, ws))
    return Emu(int(Pt(pt * 1.3) * lines + Inches(0.12)))


HEAD_H = Inches(0.36)
# PowerPoint は表の行を字に合わせて伸ばし、ファイルに書いた高さより 1 割ほど高くなる（本物の PowerPoint で測った: 最大 1.094 倍）。
# 表を枚に分ける判定は、見積もりにこの倍率を掛け、下の帯との間に余白を取る。office の確かめで重なれば倍率を上げて作り直す
ROW_SCALE = 1.12
TABLE_ROOM = BODY_BOTTOM - Inches(0.1)  # 表の下端の限り（下の帯「詳細・出典・未確認」との間を空ける）


def table(slide, x, y, w, cols, rows, widths=None, align=None, pt=SIZES["table"], strong_rows=(), emph=None):
    """cols: 見出し（単位は見出しに書く）。align: 列ごとの 'l' 'r' 'c'。emph: {(行, 列)} は太字と下線（未決・仮）。"""
    widths = widths or [1] * len(cols)
    tot = sum(widths)
    ws = [int(w * k / tot) for k in widths]
    ws[-1] = int(w) - sum(ws[:-1])
    hts = [HEAD_H] + [row_height(r, ws, pt) for r in rows]
    gs = slide.shapes.add_table(len(rows) + 1, len(cols), int(x), int(y), int(w), int(sum(hts)))
    gs.name = "表"
    t = gs.table
    tblPr = t._tbl.tblPr
    tblPr.set("firstRow", "1")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"  # 「スタイルなし、表のグリッドなし」
    for j, wj in enumerate(ws):
        t.columns[j].width = wj
    for i, hh in enumerate(hts):
        t.rows[i].height = hh
    align = align or ["l"] * len(cols)
    amap = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}
    emph = emph or set()
    for i in range(len(rows) + 1):
        for j in range(len(cols)):
            c = t.cell(i, j)
            val = cols[j] if i == 0 else rows[i - 1][j]
            c.text = ""
            c.margin_left = c.margin_right = Inches(0.07)
            c.margin_top = c.margin_bottom = Inches(0.03)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            tf = c.text_frame
            tf.word_wrap = True
            p = tf.paragraphs[0]
            p.alignment = amap[align[j] if i else ("c" if align[j] == "c" else ("r" if align[j] == "r" else "l"))]
            r = p.add_run()
            r.text = str(val)
            strong = i == 0 or (i - 1) in strong_rows
            _font(r, pt, bold=strong or (i - 1, j) in emph, color=MUTED if val == "—" else INK)
            if (i - 1, j) in emph:
                r.font.underline = True
            c.fill.solid()
            c.fill.fore_color.rgb = AI_TINT if i == 0 else PAPER
            _cell_borders(c, top=AI if i == 0 else (INK if (i - 1) in strong_rows and (i - 2) not in strong_rows else None),
                          bottom=AI if i == 0 else RULE, w=HEAD_RULE_PT if i == 0 else ROW_RULE_PT)
    return gs


def table_height(rows, widths, w, pt=SIZES["table"]):
    tot = sum(widths)
    ws = [int(w * k / tot) for k in widths]
    return HEAD_H + sum(row_height(r, ws, pt) for r in rows)


def paged_table(deck, title, cols, rows, widths=None, align=None, covers_of=None, detail=None, note=None, source=None, pt=SIZES["table"], emph_of=None):
    """長い表は自動で分ける。2 枚目からは題に「（続き n/N）」を付け、見出しの行を繰り返す。"""
    widths = widths or [1] * len(cols)
    tot = sum(widths)
    ws = [int((W - 2 * MARGIN) * k / tot) for k in widths]
    avail = (TABLE_ROOM - BODY_TOP - HEAD_H) / ROW_SCALE
    pages, cur, used = [], [], 0
    for r in rows:
        h = row_height(r, ws, pt)
        if cur and used + h > avail:
            pages.append(cur)
            cur, used = [], 0
        cur.append(r)
        used += h
    if cur or not pages:
        pages.append(cur)
    made = []
    for k, chunk in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=covers_of(chunk) if covers_of else [], detail=detail, note=note, source=source)
        table(s, MARGIN, BODY_TOP, W - 2 * MARGIN, cols, chunk, widths, align, pt, emph=emph_of(chunk) if emph_of else None)
        made.append(s)
    return made


# ---------------------------------------------------------------- 体制図（配置）
def layout_org(sides: dict, x, y, w, pt=SIZES["box"]):
    """sides: {側の名前: [[(id, 文字, 未決か), ...] 段ごと]}。上が決裁、下が実務。

    箱の文字は切らない。段ごとに、全文が入る高さを左右の側をまたいでそろえる。返す: 図形の一覧（tree で親子を結ぶ）。
    """
    items = []
    names = list(sides)
    gap = Inches(1.4)  # 左右の側の間。「問合せ・回答」の線の名前が枠線にかからない幅
    col_w = (w - gap * (len(names) - 1)) // len(names)
    levels = max(len(v) for v in sides.values())
    head = Inches(0.36)
    need = [Inches(0.55)] * levels
    widths = {}
    for k, side in enumerate(names):
        for lv, row in enumerate(sides[side]):
            n = len(row)
            if not n:
                continue
            bw = min(Inches(2.7), (col_w - Inches(0.3) - Inches(0.2) * (n - 1)) // n)
            widths[(k, lv)] = bw
            for _, label, _ in row:
                need[lv] = max(need[lv], text_h(label, bw - Inches(0.12), pt))
    lvl_gap = Inches(0.5)  # 段の間（木の線と「未決」の札の分）
    tops, cur = [], y + head + Inches(0.22)
    for lv in range(levels):
        tops.append(cur)
        cur += need[lv] + lvl_gap
    frame_h = cur - lvl_gap + Inches(0.2) - y
    for k, side in enumerate(names):
        x0 = x + k * (col_w + gap)
        items.append({"type": "node", "id": f"side{k}", "role": "枠", "x": x0, "y": y, "w": col_w, "h": frame_h, "style": "frame", "text": ""})
        items.append({"type": "text", "x": x0 + Inches(0.08), "y": y + Inches(0.04), "w": col_w - Inches(0.16), "h": Inches(0.3), "text": side, "pt": 12, "bold": True, "color": "ai"})
        prev = None
        for lv, row in enumerate(sides[side]):
            if not row:
                continue
            bw = widths[(k, lv)]
            total = bw * len(row) + Inches(0.2) * (len(row) - 1)
            ids = []
            for j, (nid, label, tbd) in enumerate(row):
                bx = x0 + (col_w - total) // 2 + j * (bw + Inches(0.2))
                items.append({"type": "node", "id": nid, "role": "体制", "x": bx, "y": tops[lv], "w": bw, "h": need[lv], "text": label, "pt": pt,
                              "style": "tbd" if tbd else ("node_strong" if lv == 0 else "node")})
                if tbd:
                    items.append({"type": "tag", "x": bx + bw - Inches(0.55), "y": tops[lv] - Inches(0.28), "text": "未決"})
                ids.append(nid)
            if prev:
                items.append({"type": "tree", "parent": prev[0], "children": ids})
            prev = ids
    return items


def items_bottom(items):
    return max(it["y"] + it["h"] for it in items if it["type"] in ("node", "text"))


# ---------------------------------------------------------------- 全体図（配置）
CROSS = {"認証", "ログ・監視", "セキュリティ", "ネットワーク", "基盤", "運用", "全体", "移行"}
GRID = [["利用者の入り口"], ["アプリ", "バッチ"], ["DB", "保管用のデータ", "バックアップ"]]
KIND_BY_LAYER = {"利用者の入り口": "screen", "アプリ": "app", "バッチ": "batch", "DB": "db", "バックアップ": "storage", "認証": "auth",
                 "セキュリティ": "auth", "ログ・監視": "monitor", "運用": "monitor", "ネットワーク": "network", "基盤": "network",
                 "移行": "batch", "全体": "app"}


def infer_kind(layer, text):
    """原本に kind が無いときの推定（区画の名前と文から）。推定したことは図の下に出す。"""
    t = str(text)
    if layer == "外部IF":
        return "queue" if re.search(r"置き場|ファイル|CSV", t) else "api"
    if layer == "保管用のデータ":
        return "db" if re.search(r"DB|表", t) else "storage"
    if layer == "アプリ" and re.search(r"\bAPI\b", t) and not re.search(r"コンテナ|実行基盤", t):
        return "api"
    return KIND_BY_LAYER.get(layer, "app")


def layout_arch(users, zones, externals, links, x, y, w, h, legend=True, cross_elsewhere=None):
    """users: [(id, 名前, kind)]、zones: {区画: [要素]}（要素は dict: id・label・full・layer・tbd・kind・icons。横断の区画は「横断」）、
    externals: [(id, 名前, つなぐ AR)]、links: [(利用者 id, AR)]。"""
    items = []
    leg_h = 0
    if legend:
        leg, leg_h = legend_items([(k, v, "elem") for k, v in ELEM_KINDS.items()] + [(("rect", "tbd"), "破線 = 未決（TBD）", "shape")],
                                  x, 0, w)
        leg_y = y + h - leg_h
        for it in leg:
            it["y"] += leg_y
        items += leg
        h -= leg_h + Inches(0.1)
    ext_w = Inches(2.3)
    fx = x
    fw = w - ext_w - Inches(0.5)
    uw = min(Inches(3.2), (fw - Inches(0.3) * (len(users) + 1)) // max(len(users), 1))
    user_h = max([Inches(0.5)] + [text_h(n, uw - Inches(0.6), SIZES["box"]) for _, n, _ in users])
    fy = y + user_h + Inches(0.42)
    fh = h - user_h - Inches(0.42)
    for i, (uid, name, kind) in enumerate(users):
        ux = fx + Inches(0.3) + i * (uw + Inches(0.3))
        items.append({"type": "node", "id": uid, "role": "利用者", "x": ux, "y": y, "w": uw, "h": user_h, "text": name, "style": "actor",
                      "inset": (Inches(0.48), Inches(0.03), Inches(0.05), Inches(0.03))})
        items += icon_items(kind, ux + Inches(0.08), y + (user_h - Inches(0.32)) // 2, Inches(0.32), f"{uid}#人")
    items.append({"type": "node", "id": "boundary", "role": "境界", "x": fx, "y": fy, "w": fw, "h": fh, "text": "", "style": "system"})
    items.append({"type": "text", "x": fx + fw - Inches(4.1), "y": fy + Inches(0.04), "w": Inches(4), "h": Inches(0.28), "text": "システムの境界（クラウド）", "bold": True, "color": "ai", "align": "right"})
    side_w = Inches(2.9)
    inner_w = fw - side_w - Inches(0.45)
    gy = fy + Inches(0.4)
    row_h = (fh - Inches(0.52)) // 3
    for r, row in enumerate(GRID):
        cells = [z for z in row if zones.get(z)] or row[:1]
        cw = (inner_w - Inches(0.15) * (len(cells) - 1)) // len(cells)
        for j, z in enumerate(cells):
            items += _zone(z, zones.get(z, []), fx + Inches(0.15) + j * (cw + Inches(0.15)), gy + r * row_h, cw, row_h - Inches(0.12))
    xz = fx + Inches(0.15) + inner_w + Inches(0.15)
    span = fh - Inches(0.52)
    nx = len(zones.get("外部IF", []))
    top_h = int(span * 0.42) if not cross_elsewhere else span - Inches(0.5) - text_h(cross_elsewhere, side_w - Inches(0.2), SIZES["box"])  # 横断を別の枚にしたら外部IF を縦に広げる
    one_col = (top_h - Inches(0.5) - Inches(0.06) * (nx - 1)) // max(nx, 1) >= Inches(0.3)
    # 外部IF は 1 列に並べる（外部のシステムへの線が他の要素を横切らないように）。入らないときだけ 2 列
    items += _zone("外部IF", zones.get("外部IF", []), xz, gy, side_w, top_h - Inches(0.1), cols=1 if one_col else 2, gap=Inches(0.06))
    if cross_elsewhere:  # 横断の要素が多いときは別の枚に描き、ここには数と行き先だけを書く
        items += _zone("横断（全体にかかる）", [], xz, gy + top_h, side_w, span - top_h - Inches(0.1), dash=True)
        items.append({"type": "text", "x": xz + Inches(0.1), "y": gy + top_h + Inches(0.36), "w": side_w - Inches(0.2), "h": span - top_h - Inches(0.6),
                      "text": cross_elsewhere, "pt": SIZES["box"], "valign": "top"})
    else:
        items += _zone("横断（全体にかかる）", zones.get("横断", []), xz, gy + top_h, side_w, span - top_h - Inches(0.1), cols=2, dash=True)
    ex = fx + fw + Inches(0.5)
    centers = {it["id"]: it["y"] + it["h"] // 2 for it in items if it["type"] == "node"}
    next_y = gy
    for eid, name, ar in sorted(externals, key=lambda e: centers.get(e[2], 0)):  # 外部の箱は、つなぐ要素の高さにそろえる
        eh = max(Inches(0.58), text_h(name, int(ext_w * 0.76) - Inches(0.12), SIZES["box"]))
        ey = max(next_y, centers.get(ar, next_y + eh // 2) - eh // 2)
        items += elem_items("external", eid, ex, ey, ext_w, eh, name, role="外部", pt=SIZES["box"])
        next_y = ey + eh + Inches(0.12)
        if ar:
            items.append({"type": "edge", "from": ar, "to": eid, "from_side": "right", "to_side": "left"})
    for uid, ar in links:  # 曲がり角は境界の外（利用者と境界の間）に置き、境界の名前を横切らない
        items.append({"type": "edge", "from": uid, "to": ar, "from_side": "bottom", "to_side": "top", "via": y + user_h + Inches(0.21)})
    return items


CROSS_MAX = 6  # 横断の要素がこれより多ければ、全体図とは別の枚に描く


def layout_cross(members, x, y, w, h):
    """横断の要素だけの図: 一つの区画に 3 列で並べ、区画の名前（原本の layer）は文の頭に（ ）で付ける。凡例つき。"""
    leg, leg_h = legend_items([(k, v, "elem") for k, v in ELEM_KINDS.items() if k in {m["kind"] for m in members}]
                              + [(("rect", "tbd"), "破線 = 未決（TBD）", "shape")], x, 0, w)
    for it in leg:
        it["y"] += y + h - leg_h
    ms = [dict(m, full=f"（{m['layer']}）{m['full']}", label=(f"（{m['layer']}）{m['label']}" if m.get("label") else None)) for m in members]
    return _zone("横断（全体にかかる）", ms, x, y, w, h - leg_h - Inches(0.1), cols=3, dash=True) + leg


def _zone(name, members, x, y, w, h, cols=None, dash=False, gap=None):
    """区画の中に要素を並べる。文字は label → 全文の順に試し、箱に入らなければ ID（横断は ID と区画）だけを出す（切らない）。"""
    items = [{"type": "node", "id": f"zone:{name}", "role": "区画", "x": x, "y": y, "w": w, "h": h, "text": "", "style": "zone_dash" if dash else "zone"},
             {"type": "text", "x": x + Inches(0.05), "y": y + Inches(0.02), "w": w - Inches(0.1), "h": Inches(0.26), "text": name, "bold": True}]
    if not members:
        return items
    n = len(members)
    cols = cols or min(n, 3)
    rows = -(-n // cols)
    gap = Inches(0.1) if gap is None else gap
    top = y + Inches(0.34)
    bw = (w - Inches(0.16) - gap * (cols - 1)) // cols
    bh = (h - Inches(0.4) - gap * (rows - 1)) // rows
    for i, m in enumerate(members):
        r, c = divmod(i, cols)
        kind = m.get("kind") or "app"
        tw, th = _text_area(kind, bw, bh)
        cands = [f"{m['id']} {m['label']}"] if m.get("label") else [f"{m['id']} {m['full']}"]
        text, short_used = None, False
        for cand in cands:
            if text_h(cand, tw, 10, pad=Inches(0.04)) <= th:
                text = cand
        if text is None:
            text = f"{m['id']} {m['layer']}" if name.startswith("横断") else m["id"]
            short_used = True
        els = elem_items(kind, m["id"], x + Inches(0.08) + c * (bw + gap), top + r * (bh + gap), bw, bh, text, m.get("tbd"), icons=m.get("icons", ()))
        els[0]["short"] = short_used
        items += els
    return items


# ---------------------------------------------------------------- 業務フロー（配置。スイムレーン）
KIND_JA = {"作業": "task", "判断": "decision", "帳票": "document", "連携": "external", "開始": "start", "終了": "end", "システム": "system"}
SIDE_ORDER = {"社外の人": 0, "社内の人": 1, "新しいシステム": 2, "外部のシステム": 3, "未定": 4}


def lane_of(actor, shs, ars=None):
    """手順の actor（SH・AR・外部のシステム・システム・TBD）からレーンを決める。組織・役割・種類を返す。"""
    a = str(actor or "TBD").strip()
    if a in shs:
        sh = shs[a]
        side = sh.get("side")
        typ = "社内の人" if side in ("発注元", "開発側") else ("社外の人" if side in ("発注元の取引先", "関係する外部") else "未定")
        return {"key": a, "org": str(sh.get("dept") or "—"), "role": str(sh.get("role", a)), "rid": a, "type": typ}
    if a in ("システム", "新しいシステム") or a.startswith("AR-"):
        lab = (ars or {}).get(a, {}).get("label") if a.startswith("AR-") else None
        return {"key": "SYS", "org": "自動の処理", "role": lab or ("システム" if not a.startswith("AR-") else a), "type": "新しいシステム"}
    if a.startswith("LANE:"):  # slides.yaml のレーンの名前だけで、actor の ID が無い
        return {"key": a, "org": "—", "role": a[5:], "type": "未定"}
    if a in ("TBD", "人", "", "（担当未定）"):
        return {"key": "TBD", "org": "—", "role": "担当未定", "type": "未定"}
    return {"key": a, "org": "外部のシステム", "role": a, "type": "外部のシステム"}


MEANS_JA = {v: k for k, v in MEANS.items()} | {"手入力": "manual", "Web": "screen", "システム": "auto", "郵送": "paper", "電子メール": "email", "EDI": "external"}


def who_to_actor(who, shs, lane_rules=None):
    """RFP の言葉の担当（例: 営業事務）を SH の ID に寄せる。役割・部署の名前が一致する SH が 1 件なら ID、無ければ名前のまま。"""
    w = str(who).strip()
    if w in shs or w in ("システム", "新しいシステム"):
        return w
    for rule in lane_rules or []:
        name, pats, actor = rule[:3]
        if actor and (w == name or w in pats):
            return actor
    hit = [k for k, v in shs.items() if w and (w == str(v.get("role", "")) or w == str(v.get("dept", "")) or w in str(v.get("role", "")))]
    return hit[0] if len(hit) == 1 else (f"LANE:{w}" if w else "TBD")


def actor_from_rfp(s, rfp, shs, lane_rules=None):
    """手順に actor が無く、出典 source の RFP 項目に担当 who（と手段 means）が書いてあれば、そこから取る。返す: (actor, means, RFP の ID) か None。"""
    for rid in (s.get("source") or []) if isinstance(s.get("source"), list) else [s.get("source")]:
        it = (rfp or {}).get(str(rid))
        if not it or not it.get("who"):
            continue
        who = it["who"] if isinstance(it["who"], list) else [it["who"]]
        m = it.get("means")
        return who_to_actor(who[0], shs, lane_rules), MEANS_JA.get(str(m), m) if m else None, str(rid)
    return None


def parse_flow(bp, shs, ars=None, lane_rules=None, rfp=None):
    """processes の 1 件から、業務フローの図の材料（レーン・手順・線・注記）を作る。

    flow があれば、開始（trigger）・終了（outcomes）・各手順の kind・actor・means・fn・next・branch: [{when, to}] に従う。
    flow が無いときは to_be の文を順に並べ、「開始（きっかけ不明）」「終了（結果不明）」を付ける。分岐は推して作らない。
    """
    notes = []
    flow = bp.get("flow")
    steps_src, trigger, outcomes = None, None, None
    if isinstance(flow, dict):
        steps_src, trigger, outcomes = flow.get("steps") or [], flow.get("trigger"), flow.get("outcomes")
    elif isinstance(flow, list):
        steps_src, trigger, outcomes = flow, bp.get("trigger"), bp.get("outcomes")
    nodes, edges = [], []
    pid = bp["id"]
    if steps_src is None:  # 原本に flow が無い
        notes.append("原本に flow が無い（開始・終了・分岐・手段は不明。推して作らない）")
        steps_src = []
        for i, t in enumerate(bp.get("to_be") or [], 1):
            lane = "TBD"
            for rule in lane_rules or []:
                name, pats, actor = rule[:3]
                if any(str(t).startswith(p) or re.match(rf"^.{{0,8}}{re.escape(p)}(が|から|の|で|へ|は|に)", str(t)) for p in pats):
                    lane = actor or f"LANE:{name}"
                    break
            steps_src.append({"id": f"S{i}", "step": str(t), "actor": lane, "kind": "system" if lane in ("システム", "SYS") else "task",
                              "_guess": lane != "TBD"})
    ids = []
    for i, s in enumerate(steps_src, 1):
        if isinstance(s, str):
            s = {"step": s}
        sid = f"{pid}-{s.get('id') or f'S{i}'}"
        kind = KIND_JA.get(str(s.get("kind", "")), s.get("kind") or "task")
        actor = s.get("actor") or s.get("by")
        means = s.get("means")
        from_rfp = None if actor else actor_from_rfp(s, rfp, shs, lane_rules)
        if from_rfp:
            actor, m_, rid = from_rfp
            means = means or m_
            if "担当は RFP の書き方から取った（手順の source）" not in notes:
                notes.append("担当は RFP の書き方から取った（手順の source）")
        actor = actor or ("システム" if kind == "system" else "TBD")
        text = s.get("step") or s.get("text") or s.get("label") or ""
        # 箱の文字: label（短い名前）、無ければ全文。1 枚に入らないときだけ draw_flow が ID に替える（box_short）
        box = s.get("label") or text
        box_short = s.get("label") or (text if len(str(text)) <= BOX_MAX else str(s.get("id") or f"S{i}"))
        fn = s.get("fn") or []
        ln = lane_of(actor, shs, ars)
        if s.get("_guess"):  # 原本に actor が無く、文の書き出しから推した仮の担当
            ln = dict(ln, key=ln["key"] + "#推定", rid=(f"{ln['rid']}・推定" if ln.get("rid") else "推定"), guess=True)
            msg = "担当の「推定」は actor が原本に無く文から仮に推したもの（RFP の who・回答で確かめる）"
            if msg not in notes:
                notes.append(msg)
        over = next((r[3] for r in (lane_rules or []) if len(r) > 3 and r[3] and r[2] == actor), None)
        if over and ln["type"] == "未定":  # 原本に side が無いときだけ、slides.yaml のレーンの種類で補う
            ln = dict(ln, type=over)
            if "レーンの種類は slides.yaml の指定" not in notes:
                notes.append("レーンの種類は slides.yaml の指定")
        nodes.append({"id": sid, "src": s, "kind": kind, "lane": ln, "text": str(text), "box": str(box), "box_short": str(box_short), "means": means,
                      "fn": fn if isinstance(fn, list) else [fn], "tbd": "TBD" in str(text), "num": i})
        ids.append(sid)
    outs = []
    for j, o in enumerate(outcomes or [], 1):
        o = o if isinstance(o, dict) else {"text": o}
        outs.append({"id": f"{pid}-{o.get('id') or f'E{j}'}", "kind": "end", "text": "終了: " + str(o.get("label") or o.get("text") or "")})
    if not outs:
        outs = [{"id": f"{pid}-END", "kind": "end", "text": "終了（結果不明）"}]
        if steps_src and flow is not None:
            notes.append("原本に outcomes が無い: 終了は「結果不明」")
    start = {"id": f"{pid}-START", "kind": "start", "text": ("開始: " + str(trigger)) if trigger else "開始（きっかけ不明）"}
    if not trigger and flow is not None:
        notes.append("原本に trigger が無い: 開始は「きっかけ不明」")
    first_lane = nodes[0]["lane"] if nodes else lane_of("TBD", shs)
    start["lane"] = first_lane
    local = {n["src"].get("id"): n["id"] for n in nodes if n["src"].get("id")}
    local.update({o["id"].split(f"{pid}-", 1)[1]: o["id"] for o in outs})

    def ref(t):
        t = str(t)
        return local.get(t) or (t if t.startswith(pid) else None)

    if nodes:
        edges.append({"from": start["id"], "to": nodes[0]["id"]})
    else:
        edges.append({"from": start["id"], "to": outs[0]["id"]})
    loose = []
    for k, n in enumerate(nodes):
        s = n["src"]
        br = s.get("branch") or []
        dict_br = [b for b in br if isinstance(b, dict)]
        loose += [f"{n['id']}: {b}" for b in br if not isinstance(b, dict)]
        for b in dict_br:
            t = ref(b.get("to"))
            if t:
                edges.append({"from": n["id"], "to": t, "label": str(b.get("when", ""))})
            else:
                notes.append(f"{n['id']} の分岐の行き先 {b.get('to')} が原本に無い")
        nx = s.get("next")
        if nx:
            for t in (nx if isinstance(nx, list) else [nx]):
                if ref(t):
                    edges.append({"from": n["id"], "to": ref(t)})
        elif not dict_br:
            edges.append({"from": n["id"], "to": nodes[k + 1]["id"] if k + 1 < len(nodes) else outs[0]["id"]})
    if loose:
        notes.append("行き先の無い分岐（原本の文のまま）: " + "・".join(loose))
    order = [start["id"]] + ids + [o["id"] for o in outs]
    idx = {nid: i for i, nid in enumerate(order)}
    for o in outs:
        preds = [e["from"] for e in edges if e["to"] == o["id"]]
        pl = next((n["lane"] for n in nodes if n["id"] in preds), nodes[-1]["lane"] if nodes else first_lane)
        o["lane"] = pl
    for e in edges:
        e["back"] = idx[e["to"]] <= idx[e["from"]]
        if e["back"] and not e.get("label"):
            e["label"] = "差し戻し"
        elif e["back"]:
            e["label"] = f"{e['label']}（差し戻し）"
    allnodes = [start] + nodes + outs
    for n in allnodes:
        n.setdefault("tbd", False)
    # 業務の区分（上の帯）: BP の phases（並びの順 = 左から）と手順の phase（ID か名前）。phase の無い手順は直前の手順の区分。
    # phases が無ければ BP の名前を 1 つの区分にする
    phs = [p_ if isinstance(p_, dict) else {"name": str(p_)} for p_ in (bp.get("phases") or [])]
    ph_name = {str(p_.get("id")): str(p_.get("name")) for p_ in phs if p_.get("id")} | {str(p_.get("name")): str(p_.get("name")) for p_ in phs}
    cur_ph = str(phs[0]["name"]) if phs else str(bp.get("name") or bp["id"])
    if phs and not any(n["src"].get("phase") for n in nodes):
        notes.append("原本の手順に phase が無い: 帯は最初の区分だけ")
    for n in nodes:
        ph = n["src"].get("phase")
        if ph:
            cur_ph = ph_name.get(str(ph), str(ph))
        n["phase"] = cur_ph
    start["phase"] = nodes[0]["phase"] if nodes else cur_ph
    for o in outs:
        preds_ = [e["from"] for e in edges if e["to"] == o["id"]]
        o["phase"] = next((n["phase"] for n in nodes if n["id"] in preds_), cur_ph)
    # 列: 前へ進む線の最長の道で決め、同じ列・同じレーンに 2 つ来たら後ろへずらす
    col, used = {}, set()
    preds = {}
    for e in edges:
        if not e["back"]:
            preds.setdefault(e["to"], []).append(e["from"])
    lane_key = {n["id"]: n["lane"]["key"] for n in allnodes}
    for nid in order:
        c = max([col[p] + 1 for p in preds.get(nid, []) if p in col] or [0])
        while (c, lane_key[nid]) in used:
            c += 1
        col[nid] = c
        used.add((c, lane_key[nid]))
    for n in allnodes:
        n["col"] = col[n["id"]]
    lanes, seen = [], set()
    for n in allnodes:
        if n["lane"]["key"] not in seen:
            seen.add(n["lane"]["key"])
            lanes.append(n["lane"])
    lanes.sort(key=lambda l: SIDE_ORDER.get(l["type"], 9))  # 社外 → 社内の人 → 新しいシステム → 外部のシステム → 未定（同じ種類は出た順）
    return lanes, allnodes, edges, notes


def means_label(n):
    m = n.get("means")
    return (MEANS.get(m, str(m)) if m else "手段 未定") + (f"（{'・'.join(n['fn'])}）" if n.get("fn") and m in ("screen", "auto") else "")


def badge_lines(n, cw):
    """手段の札の行。1 行に入らなければ「手段」と「FN」を別の行にする（英数の途中で折り返さないように）。"""
    lab = means_label(n)
    if label_w(lab, 10) <= cw - Inches(0.22) or not (n.get("fn") and n.get("means") in ("screen", "auto")):
        return [lab]
    fn = "・".join(n["fn"])
    if label_w(fn, 10) <= cw - Inches(0.22):  # 狭い箱は FN だけ（手段はアイコンで分かる。凡例に「画面（FN）」「自動（FN）」）
        return [fn]
    return [MEANS.get(n["means"], str(n["means"])), fn]


def badge_h(n, cw):
    """手段の札の高さ。"""
    return max(Inches(0.24), sum(text_h(t, cw - Inches(0.38), 10, pad=0) for t in badge_lines(n, cw)) + Inches(0.05))  # 文字の枠（cw - 0.3）の内側


def _node_size(n, cw, pt):
    """手順の形と、全文が入る高さ。"""
    k = n["kind"]
    t = box_text(n)  # 描くときの番号も含めた、箱に出す文字
    if k == "decision":
        tw = int(cw * 0.5) - Inches(0.12)  # ひし形の文字の入る所は幅の半分。そこから左右の余白
        return "diamond", max(Inches(0.7), 2 * text_h(t, tw, pt, pad=Inches(0.04)))
    if k in ("start", "end"):
        return "terminator", max(Inches(0.42), text_h(t, int(cw * 0.78) - Inches(0.1), pt, pad=Inches(0.1)))  # 太字の分を見込む
    if k == "offpage":
        return "offpage", max(Inches(0.5), int(text_h(t, cw - Inches(0.1), pt, pad=Inches(0.08)) * 1.4))
    badge = badge_h(n, cw) + Inches(0.04)
    if k == "document":
        return "document", max(Inches(0.6), int((badge + text_h(t, cw - Inches(0.1), pt, pad=Inches(0.08))) * 1.28))
    if k == "external":
        return "external", max(Inches(0.55), badge + text_h(t, int(cw * 0.75) - Inches(0.12), pt, pad=Inches(0.08)))  # 両脇の線の内（3/4）
    return "rect", max(Inches(0.5), badge + text_h(t, cw - Inches(0.1), pt, pad=Inches(0.08)))


FLOW_LEGEND = [("user_ext", "社外の人", "icon"), ("user", "社内の人", "icon"), ("newsys", "新しいシステム", "icon"), ("extsys", "外部のシステム", "icon"),
               ("unknown", "未定", "icon"), (("terminator", "start"), "開始", "shape"), (("terminator", "end"), "終了（太線）", "shape"),
               (("diamond", "node"), "分岐（出口に条件）", "shape"), (("document", "node"), "帳票", "shape"), (("offpage", "node"), "別の段・枚へ", "shape"),
               (("rect", "tbd"), "未決（破線）", "shape"),
               ("manual", "手作業", "icon"), ("screen", "画面（FN）", "icon"), ("auto", "自動（FN）", "icon"), ("external", "外部のシステム", "icon"),
               ("paper", "紙", "icon"), ("phone", "電話", "icon"), ("fax", "FAX", "icon"), ("email", "メール", "icon")]




PHASE_H = Inches(0.24)   # 業務の区分の帯（1 段・細く）
LANE_W = Inches(1.3)     # レーンの見出しの幅
BOX_MAX = 20             # 全文では 1 枚に入らないとき、これより長い文で label（短い名前）が無ければ箱には ID だけを出す（全文は手順の表）
ID_NOTE = "ID だけの箱は、全文では 1 枚に入らず短い名前（label）も原本に無い長い文。全文は手順の表"
MIN_W = {"rect": Inches(0.8), "decision": Inches(1.1), "term": Inches(0.8), "offpage": Inches(0.65)}
MAX_W = {"rect": Inches(4.2), "decision": Inches(2.6), "term": Inches(1.6), "offpage": Inches(0.95)}
ROW_GAP = Inches(0.1)    # 同じ枚で 2 段に折り返したときの段の間


def box_text(n):
    """箱に出す文字。手順は「番号. 短い名前」、分岐は問い、開始・終了・印はそのまま。"""
    if n["kind"] in ("start", "end", "offpage"):
        return n["text"]
    b = n.get("box") or n["text"]
    return b if n["kind"] == "decision" else f"{n['num']}. {b}"


def _kind_w(n):
    k = n["kind"]
    return "decision" if k == "decision" else ("term" if k in ("start", "end") else ("offpage" if k == "offpage" else "rect"))


def _pref_w(n, pt):
    """中身に合わせた箱の幅（2 行ほどで収まる幅。上限・下限つき）。"""
    kw = _kind_w(n)
    nat = label_w(box_text(n), pt)
    if kw == "decision":
        want = int(nat * 0.75)
    elif kw == "rect":
        want = max(nat // 2 + Inches(0.15), label_w(means_label(n), 10) + Inches(0.3))
    else:
        want = nat // 2 + Inches(0.2)
    return max(MIN_W[kw], min(MAX_W[kw], want))


def _col_widths(nodes, ncol, room, pt, floors=None):
    """列の幅を決める。全体の高さ（レーンごとの一番高い箱の和）が低くなるように幅を配る。入らなければ None。

    始め方は 2 つ（どの列も下限 / どの箱も高さ T 以下になる最小の T）。どちらも「高さが下がる最小の足し幅」を、
    足した幅あたりの下がり方が大きい列から足して詰め、高さの和が低い方を採る。余りは中身に合わせた幅（_pref_w）まで配る。
    """
    mn = [max([MIN_W[_kind_w(n)] for n in nodes if n["col"] == c] or [MIN_W["offpage"]]) for c in range(ncol)]
    cap = [max([MAX_W[_kind_w(n)] for n in nodes if n["col"] == c] or [MAX_W["offpage"]]) for c in range(ncol)]
    pref = [max([_pref_w(n, pt) for n in nodes if n["col"] == c] or [MIN_W["offpage"]]) for c in range(ncol)]
    if sum(mn) > room:
        return None
    by_col = {c: [n for n in nodes if n["col"] == c] for c in range(ncol)}
    lanes = sorted({n["lane"]["key"] for n in nodes})
    step = Inches(0.05)
    size = {}

    def h_of(n, w_):
        k = (n["id"], int(w_))
        if k not in size:
            size[k] = _node_size(n, w_, pt)[1]
        return size[k]

    floors = floors or {}

    def total(wid):  # レーンの高さの和（見出しの高さより低い箱は、低くしてもレーンは低くならない）
        return sum(max([floors.get(lk, 0)] + [h_of(n, wid[n["col"]]) for n in nodes if n["lane"]["key"] == lk]) for lk in lanes)

    def grow(wid):
        budget = room - sum(wid)
        cur = total(wid)
        while budget >= step:
            best, best_r = None, 0
            # 動かし方: レーンごとに、一番高い箱（同じ高さが複数あれば全部）を 1 段低くするのに要る幅を、その列に足す
            for lk in lanes:
                ln_nodes = [n for n in nodes if n["lane"]["key"] == lk]
                hm = max(h_of(n, wid[n["col"]]) for n in ln_nodes)
                if hm <= floors.get(lk, 0):
                    continue
                w2 = list(wid)
                ok = True
                for n in ln_nodes:
                    c = n["col"]
                    if h_of(n, w2[c]) >= hm - 1:
                        w_ = w2[c]
                        while w_ + step <= cap[c] and h_of(n, w_) >= hm - 1:
                            w_ += step
                        if h_of(n, w_) >= hm - 1:
                            ok = False
                            break
                        w2[c] = w_
                add = sum(w2) - sum(wid)
                if not ok or add <= 0 or add > budget:
                    continue
                t = total(w2)
                if t < cur - 1 and (cur - t) / add > best_r:
                    best, best_r = (w2, t), (cur - t) / add
            if best is None:
                break
            budget -= sum(best[0]) - sum(wid)
            wid, cur = best
        return wid, budget, cur

    def need_w(n, c, T):
        w_ = mn[c]
        while w_ + step <= cap[c] and h_of(n, w_) > T:
            w_ += step
        return w_
    lo, hi, wid_t = Inches(0.4), Inches(3.0), list(mn)
    for _ in range(12):
        T = (lo + hi) / 2
        ws = [max([need_w(n, c, T) for n in by_col[c]] or [mn[c]]) for c in range(ncol)]
        if sum(ws) <= room:
            hi, wid_t = T, ws
        else:
            lo = T
    res = [grow(list(mn)), grow(list(wid_t))]
    wid, budget, _ = min(res, key=lambda r: r[2])
    for c in sorted(range(ncol), key=lambda c: pref[c] - wid[c], reverse=True):
        add = max(0, min(budget, pref[c] - wid[c]))
        wid[c] += add
        budget -= add
    return [int(v) for v in wid]


def _sub_line(l):
    """レーンの見出しの 2 行目: ID と組織（ID は役割の名前と行を分ける）。システムのレーンは種類がアイコンで分かるので出さない。"""
    if l.get("type") in ("新しいシステム", "外部のシステム") and not l.get("rid"):
        return "" if l.get("org") in (None, "—", "新しいシステム", "外部のシステム") else str(l["org"])
    org = l.get("org") if l.get("org") not in (None, "—") and str(l.get("org")) not in str(l.get("role", "")) else None  # 役割の名前に含まれる組織は繰り返さない
    full = "・".join(x for x in (l.get("rid"), org) if x) or "—"
    if org and l.get("rid") and est_lines(full, LANE_W - Inches(0.43), 10) > 1:
        return str(l["rid"])  # 組織が長く 1 行に入らなければ ID だけ（組織はステークホルダーの一覧と付録の表にある）
    return full


def _role_h(l, lane_w=LANE_W):
    tw = lane_w - Inches(0.43)  # 文字の枠（lane_w - 0.34）から内側の余白を引いた幅
    return text_h(l["role"], tw, 10, pad=Inches(0.06))


def layout_flow(lanes, nodes, edges, x, y, w, pt=10, probe=False, cont_phase=None, tag=""):
    """スイムレーンの業務フロー（1 段）。nodes の col（この段の中の列の番号）に置く。返す: (図形の一覧, 高さ)。

    箱の文字は切らない（全文が入る高さにする）。箱の幅は中身に合わせ、入らないときは呼ぶ側が段・枚に分ける。
    レーンの上に 1 段の細い帯を置き、列の範囲ごとに業務の区分（nodes の phase）を出す。cont_phase: 前から続く区分（「（続き）」を付ける）。
    probe: 幅に入らなければ ([], 10**12) を返す。
    """
    items = []
    lane_w = LANE_W
    y0_band, y = y, y + PHASE_H
    ncol = max(n["col"] for n in nodes) + 1
    gap = Inches(0.1)
    colof = {n["id"]: n["col"] for n in nodes}
    # 分岐の列の右は、条件の札（はい・いいえ等）が次の箱に重ならない幅を空ける（札はひし形の右上の空きにも少しかかる）
    # 右へ出る線の見込み: 差し戻しは下から出るので除く。同じレーンへ進む線があればそれ、無ければ最初の前へ進む線
    lanek = {n["id"]: n["lane"]["key"] for n in nodes}

    def right_labels(c):
        fw = [e for e in edges if colof.get(e["from"]) == c and not e.get("back") and e["to"] in colof]
        same = [e for e in fw if lanek[e["to"]] == lanek[e["from"]]]
        return [e["label"] for e in (same or fw[:1]) if e.get("label")]
    gaps = [max([gap] + [label_w(t, 10) - Inches(0.1) for t in right_labels(c)]) for c in range(ncol)]
    room = w - lane_w - Inches(0.08) - sum(gaps)
    back_lanes = {next(n["lane"]["key"] for n in nodes if n["id"] == e["from"]) for e in edges if e.get("back")}
    top_lanes = {n["lane"]["key"] for n in nodes if n["tbd"]}  # 「未決」の札のあるレーンだけ箱の上を空ける
    bands = {l["key"]: (Inches(0.28) if l["key"] in top_lanes else Inches(0.03)) for l in lanes}
    extra = {l["key"]: bands[l["key"]] + Inches(0.03) + (Inches(0.22) if l["key"] in back_lanes else 0) for l in lanes}
    heads = {l["key"]: max(Inches(0.45), Inches(0.06) + _role_h(l, lane_w) + (text_h(_sub_line(l), lane_w - Inches(0.43), 10, pad=Inches(0.04)) if _sub_line(l) else 0))
             for l in lanes}
    cws = _col_widths(nodes, ncol, room, pt, floors={k: heads[k] - extra[k] for k in heads})
    if cws is None:
        if probe:
            return [], 10 ** 12
        cws = [MIN_W[_kind_w(next(n for n in nodes if n["col"] == c))] if any(n["col"] == c for n in nodes) else MIN_W["offpage"] for c in range(ncol)]
    cxs, cur = [], x + lane_w + gap // 2 + Inches(0.04)
    for c in range(ncol):
        cxs.append(cur)
        cur += cws[c] + gaps[c]
    sizes = {n["id"]: _node_size(n, cws[n["col"]], pt) for n in nodes}
    keys = [l["key"] for l in lanes]
    # 差し戻しの線は出る箱の下を通って左へ戻る。その通り道（0.22 インチ）は、線の下にある箱（出る箱と、戻る先までの同じレーンの箱）の下にだけ要る。
    # 同じレーンの箱は中心の高さをそろえ、上の半分（A）と、下の半分＋通り道（B）でレーンの高さを決める
    chan = set()
    for e in edges:
        if e.get("back") and e["from"] in colof and e["to"] in colof:
            lo_, hi_ = min(colof[e["to"]], colof[e["from"]]), colof[e["from"]]
            chan |= {n["id"] for n in nodes if n["lane"]["key"] == lanek[e["from"]] and lo_ <= n["col"] <= hi_}
    lane_hs, centers = [], {}
    for l in lanes:
        ln_ = [n for n in nodes if n["lane"]["key"] == l["key"]]
        A = max([sizes[n["id"]][1] / 2 for n in ln_] or [0])
        B = max([sizes[n["id"]][1] / 2 + (Inches(0.22) if n["id"] in chan else 0) for n in ln_] or [0])
        body = bands[l["key"]] + A + B + Inches(0.03)
        lh = max(heads[l["key"]], body)
        lane_hs.append(int(lh))
        centers[l["key"]] = bands[l["key"]] + A + (lh - body) / 2
    lys, cur = [], y
    for hh in lane_hs:
        lys.append(cur)
        cur += hh
    for i, l in enumerate(lanes):
        sysl = l["type"] == "新しいシステム"
        items.append({"type": "node", "id": f"{tag}lane{i}", "role": "レーン", "x": x, "y": lys[i], "w": w, "h": lane_hs[i], "text": "", "style": "lane_system" if sysl else "lane"})
        items.append({"type": "node", "id": f"{tag}lanehead{i}", "role": "レーン名", "x": x, "y": lys[i], "w": lane_w, "h": lane_hs[i], "text": "", "style": "lane_head"})
        items += icon_items(LANE_TYPES[l["type"]], x + Inches(0.05), lys[i] + Inches(0.07), Inches(0.24), f"{tag}lane{i}")
        rh_ = _role_h(l, lane_w)  # 役割の名前と、ID・組織は行を分ける（括弧の途中で折れないように）
        items.append({"type": "text", "x": x + Inches(0.32), "y": lys[i] + Inches(0.03), "w": lane_w - Inches(0.34), "h": rh_,
                      "text": l["role"], "pt": 10, "color": "ink", "bold": True})
        if _sub_line(l):
            items.append({"type": "text", "x": x + Inches(0.32), "y": lys[i] + Inches(0.03) + rh_, "w": lane_w - Inches(0.34),
                          "h": text_h(_sub_line(l), lane_w - Inches(0.43), 10, pad=Inches(0.04)), "text": _sub_line(l), "pt": 10})
    # 業務の区分の帯（列の範囲ごと）と、区分の境の薄い縦線（レーンの下まで）
    colph = {}
    for n in sorted(nodes, key=lambda n: (n["kind"] == "offpage", n.get("num", 0))):
        if n.get("phase") and n["col"] not in colph and n["kind"] != "offpage":
            colph[n["col"]] = n["phase"]
    for c in range(ncol):
        if c not in colph:
            colph[c] = colph.get(c - 1) or next((colph[k] for k in range(c + 1, ncol) if k in colph), "") or next((n.get("phase") for n in nodes if n["col"] == c and n.get("phase")), "")
    runs = []
    for c in range(ncol):
        if runs and runs[-1][0] == colph[c]:
            runs[-1][2] = c
        else:
            runs.append([colph[c], c, c])
    items.append({"type": "node", "id": f"{tag}phasehead", "role": "区分の見出し", "x": x, "y": y0_band, "w": lane_w, "h": PHASE_H,
                  "text": "業務の区分", "style": "lane_head", "pt": 10})
    for k, (name, c1, c2) in enumerate(runs):
        bx = x + lane_w if k == 0 else cxs[c1] - gaps[c1 - 1] // 2
        bx2 = x + w if k == len(runs) - 1 else cxs[c2] + cws[c2] + gaps[c2] // 2
        lab = f"{name}（続き）" if (k == 0 and cont_phase and name == cont_phase) else name
        items.append({"type": "node", "id": f"{tag}phase{k}", "role": f"区分:{name}", "x": bx, "y": y0_band, "w": bx2 - bx, "h": PHASE_H,
                      "text": lab, "style": "phase", "pt": 10})
        if k:
            items.append({"type": "rule", "x1": bx, "y1": y0_band + PHASE_H, "x2": bx, "y2": cur, "w": 0.75, "name": "区分の境", "dash": True, "color": "rule"})
    # 社外と社内の境に太線
    for i in range(1, len(lanes)):
        if lanes[i - 1]["type"] == "社外の人" and lanes[i]["type"] != "社外の人":
            items.append({"type": "rule", "x1": x, "y1": lys[i], "x2": x + w, "y2": lys[i], "w": 2.75, "name": "社外と社内の境"})
    for n in nodes:
        li = keys.index(n["lane"]["key"])
        shape, nh = sizes[n["id"]]
        cw = cws[n["col"]]
        nx = cxs[n["col"]]
        ny = int(lys[li] + centers[n["lane"]["key"]] - nh / 2)
        style = {"start": "start", "end": "end"}.get(n["kind"], "tbd" if n["tbd"] else "node")
        role = {"start": "開始", "end": "終了", "decision": "分岐", "offpage": "別の枚"}.get(n["kind"], "手順")
        node = {"type": "node", "id": n["id"], "role": role, "x": nx, "y": ny, "w": cw, "h": nh, "shape": shape, "pt": pt, "text": box_text(n), "style": style}
        if shape in ("rect", "document", "external"):
            side = Inches(0.05)  # 「外部のシステム」の形（定義済み処理）は、両脇の線の内側を PowerPoint が文字の所にする
            node["inset"] = (side, badge_h(n, cw) + Inches(0.02), side, int(nh * 0.2) if shape == "document" else Inches(0.03))
            node["valign"] = "top"
        items.append(node)
        if shape in ("rect", "document", "external"):  # 対応の手段の札: アイコンと文字
            m = n.get("means")
            ik = m if m in MEANS else "unknown"
            items += icon_items(ik, nx + Inches(0.06), ny + Inches(0.05), Inches(0.2), f"{n['id']}#手段")
            items.append({"type": "text", "x": nx + Inches(0.28), "y": ny + Inches(0.02), "w": cw - Inches(0.3), "h": badge_h(n, cw), "text": badge_lines(n, cw), "pt": 10,
                          "color": "ai", "valign": "middle"})
        if n["tbd"]:
            items.append({"type": "tag", "x": nx + cw - Inches(0.55), "y": ny - Inches(0.27), "text": "未決"})
    # 線: 前へは右 → 左（別のレーンは下・上 → 左）、差し戻しは下 → 下。分岐の 2 本目以降は辺を変える
    used = {}
    pos = {n["id"]: (n["col"], keys.index(n["lane"]["key"])) for n in nodes}
    edges = sorted(edges, key=lambda e: 0 if (e["from"] in pos and e["to"] in pos and not e.get("back")
                                              and pos[e["from"]][1] == pos[e["to"]][1] and pos[e["to"]][0] > pos[e["from"]][0]) else 1)
    for e in edges:
        if e["from"] not in pos or e["to"] not in pos:
            continue
        (c1, l1), (c2, l2) = pos[e["from"]], pos[e["to"]]
        if e.get("back"):
            fs, ts = "bottom", "bottom"
        elif l1 == l2:
            fs, ts = "right", "left"
            if "right" in used.get(e["from"], set()):
                fs, ts = "top", "top"
        else:
            fs, ts = ("bottom" if l2 > l1 else "top"), "left"
            if fs in used.get(e["from"], set()) or ("right" not in used.get(e["from"], set()) and c2 > c1):
                fs = "right" if "right" not in used.get(e["from"], set()) else fs
        used.setdefault(e["from"], set()).add(fs)
        items.append({"type": "edge", "from": e["from"], "to": e["to"], "from_side": fs, "to_side": ts, "name": ("差し戻し:" if e.get("back") else "線:") + f"{e['from']}→{e['to']}"})
        if e.get("label"):  # 条件のラベルは出口のすぐ脇に置く
            src = next(it for it in items if it.get("id") == e["from"] and it["type"] == "node")
            lw = label_w(e["label"], 10)
            if fs == "right":  # ひし形の右の角のすぐ上（角の近くは空いている）から
                lx, ly = src["x"] + src["w"] - (Inches(0.08) if src.get("shape") == "diamond" else -Inches(0.02)), src["y"] + src["h"] // 2 - Inches(0.28)
            elif fs == "bottom":
                lx, ly = src["x"] + src["w"] // 2 + Inches(0.05), src["y"] + src["h"] + Inches(0.0)
            else:
                lx, ly = src["x"] + src["w"] // 2 + Inches(0.05), src["y"] - Inches(0.26)
            items.append({"type": "text", "x": lx, "y": ly, "w": lw, "h": Inches(0.26), "text": e["label"], "pt": 10, "bold": True, "color": "ink", "name": "条件"})
    return items, cur - y0_band


LANE_LEGEND = {"社外の人": "user_ext", "社内の人": "user", "新しいシステム": "newsys", "外部のシステム": "extsys", "未定": "unknown"}


def flow_legend(x, y, w, used=None):
    """業務フローの凡例（枚の下に小さく 1〜2 行）。used（使った印の key の集合）があれば、使ったものだけを出す。"""
    items = FLOW_LEGEND if used is None else [it for it in FLOW_LEGEND if it[0] in used]
    return legend_items(items, x, y, w, compact=True)


def flow_used(lanes, nodes, multi=True):
    """この業務の図で使う印（凡例に出すもの）。"""
    u = {LANE_LEGEND.get(l["type"], "unknown") for l in lanes} | {("terminator", "start"), ("terminator", "end")}
    for n in nodes:
        if n["kind"] == "decision":
            u.add(("diamond", "node"))
        if n["kind"] in ("start", "end"):
            continue
        if n["kind"] == "document":
            u.add(("document", "node"))
        if n.get("tbd"):
            u.add(("rect", "tbd"))
        if n["kind"] != "decision":
            u.add(n.get("means") or "unknown")
    if multi:
        u.add(("offpage", "node"))
    return u


def flow_pages(lanes, nodes, edges, x, y, w, h, pt=10, min_rows=1):
    """1 業務を 1 枚に収めるのが原則。詰め方: 箱の幅を中身に合わせる → 同じ枚の中で 2〜3 段に折り返す → それでも入らなければ枚を分ける。
    返す: [(図形の一覧, 高さ, この枚の手順の id)]。"""
    ncol = max(n["col"] for n in nodes) + 1
    used = flow_used(lanes, nodes)
    _, leg_h = flow_legend(x, 0, w, used)
    avail = h - leg_h - Inches(0.04)
    where = {}  # 列 → (枚, 段)

    def mark(c_from, c_to, out):
        pf, rf = where.get(c_from, (1, 0))
        pt_, rt = where.get(c_to, (1, 0))
        if pf == pt_:
            return ("下の段へ" if rt > rf else "上の段へ") if out else ("上の段から" if rf < rt else "下の段から")
        return f"{pt_} 枚目へ" if out else f"{pf} 枚目から"

    def build(c0, c1, yy, probe=False, tag=""):
        pn = [dict(n, col=n["col"] - c0 + (1 if c0 > 0 else 0)) for n in nodes if c0 <= n["col"] < c1]
        ids = {n["id"] for n in pn}
        pe = [e for e in edges if e["from"] in ids and e["to"] in ids]
        extra = []
        last = max(n["col"] for n in pn)
        for e in edges:  # 段・枚をまたぐ線は印でつなぐ
            if e["from"] in ids and e["to"] not in ids:
                tgt = next(n for n in nodes if n["id"] == e["to"])
                src = next(n for n in pn if n["id"] == e["from"])
                oid = f"off:{e['from']}>{e['to']}"
                extra.append(dict(kind="offpage", id=oid, lane=src["lane"], col=last + 1, tbd=False, phase=src.get("phase"),
                                  text=mark(next(n["col"] for n in nodes if n["id"] == e["from"]), tgt["col"], True)))
                pe.append(dict(e, to=oid, back=False, label=e.get("label") if not e.get("back") else e.get("label")))
            elif e["to"] in ids and e["from"] not in ids:
                srcn = next(n for n in nodes if n["id"] == e["from"])
                tgt = next(n for n in pn if n["id"] == e["to"])
                oid = f"off:{e['from']}<{e['to']}"
                extra.append(dict(kind="offpage", id=oid, lane=tgt["lane"], col=0, tbd=False, phase=tgt.get("phase"),
                                  text=mark(srcn["col"], next(n["col"] for n in nodes if n["id"] == e["to"]), False)))
                pe.append(dict({k: v for k, v in e.items() if k != "label"}, **{"from": oid}, back=False))
        allp = pn + extra
        used = set()
        for n in sorted(allp, key=lambda n: (n["kind"] == "offpage", n["col"])):
            while (n["col"], n["lane"]["key"]) in used:
                n["col"] += 1
            used.add((n["col"], n["lane"]["key"]))
        mincol = min(n["col"] for n in allp)
        for n in allp:
            n["col"] -= mincol
        lk = {n["lane"]["key"] for n in allp}
        before = {n.get("phase") for n in nodes if n["col"] < c0}
        first = min(pn, key=lambda n: (n["col"], n.get("num", 0))).get("phase")
        its, hh = layout_flow([l for l in lanes if l["key"] in lk], allp, pe, x, yy, w, pt, probe=probe,
                              cont_phase=first if first in before else None, tag=tag)
        return its, hh, [n["id"] for n in pn]

    def split(k):
        per = -(-ncol // k)
        return [(a, min(ncol, a + per)) for a in range(0, ncol, per)]

    # 1 枚に入る最小の段数を探す（1〜4 段）
    chosen = None
    cache = {}

    def probe_h(a, b):
        if (a, b) not in cache:
            cache[(a, b)] = build(a, b, y, probe=True)[1]
        return cache[(a, b)]

    for k in range(min_rows, 5):
        rows = split(k)
        if len(rows) < k and k > 1:
            break
        if k == 2:  # 2 段は折り返す所を全部試し、高さの和が一番低い所で折る
            rows = min(([(0, c), (c, ncol)] for c in range(1, ncol)), key=lambda rw: sum(probe_h(a, b) for a, b in rw))
        hs = [probe_h(a, b) for a, b in rows]
        if all(hh < 10 ** 12 for hh in hs) and sum(hs) + ROW_GAP * (len(rows) - 1) <= avail:
            chosen = [rows]
            break
    if chosen is None:  # 1 枚に入らない: 幅に入るだけ列を詰めた段を作り、高さで枚に分ける
        rows, start = [], 0
        while start < ncol:
            best = start + 1
            for end in range(start + 2, ncol + 1):
                hh = build(start, end, y, probe=True)[1]
                if hh >= 10 ** 12 or hh > avail:
                    break
                best = end
            rows.append((start, best))
            start = best
        chosen, used_h = [[]], 0
        for a, b in rows:
            hh = build(a, b, y, probe=True)[1]
            if chosen[-1] and used_h + ROW_GAP + hh > avail:
                chosen.append([])
                used_h = 0
            used_h += (ROW_GAP if chosen[-1] else 0) + hh
            chosen[-1].append((a, b))
    for p, rws in enumerate(chosen, 1):
        for r, (a, b) in enumerate(rws):
            for c in range(a, b):
                where[c] = (p, r)
    pages = []
    for p, rws in enumerate(chosen, 1):
        its, yy, ids = [], y, []
        for r, (a, b) in enumerate(rws):
            i_, hh, d_ = build(a, b, yy, tag=f"r{r}" if r else "")
            its += i_
            ids += d_
            yy += hh + ROW_GAP
        u_ = used if len(chosen) > 1 or len(rws) > 1 else used - {("offpage", "node")}  # 段・枚をまたがなければ「別の段・枚へ」は出さない
        leg, lh = flow_legend(x, yy - ROW_GAP + Inches(0.04), w, u_)
        pages.append((its + leg, yy - ROW_GAP + Inches(0.04) + lh - y, ids))
    return pages


# ---------------------------------------------------------------- 金額（表と棒）
def money_rows(rows, unit_price=None, tax_rate=0.10):
    """rows: [(工程, 人日, 未計上の行数)] → 表の行と太字の行。単価が無ければ金額は出さない。"""
    data, emph, tot_d, tot_t = [], set(), 0.0, 0
    for i, (ph, days, tbd) in enumerate(rows):
        tot_d += days
        tot_t += tbd
        data.append([ph, fmt_cell(days) if (days or not tbd) else "—", fmt_cell(tbd) if tbd else "—",
                     fmt_cell(unit_price, "money") if unit_price else "—（単価未定）",
                     fmt_cell(days * unit_price, "money") if unit_price else "—"])
        if tbd:
            emph.add((i, 2))
    n = len(data)
    data.append(["小計（数字を置いた行だけ）", fmt_cell(tot_d), fmt_cell(tot_t), "", fmt_cell(tot_d * unit_price, "money") if unit_price else "—"])
    data.append([f"消費税（{int(tax_rate * 100)}%）", "", "", "", fmt_cell(tot_d * unit_price * tax_rate, "money") if unit_price else "—"])
    data.append(["合計（税込）", "", "", "", fmt_cell(tot_d * unit_price * (1 + tax_rate), "money") if unit_price else "—"])
    return data, emph, (n, n + 1, n + 2)


MONEY_COLS = ["工程", "工数（人日）", "未計上（行）", "単価（円／人日）", "金額（円・税抜）"]
MONEY_W = [4, 1.6, 1.4, 2, 2.4]
MONEY_A = ["l", "r", "r", "r", "r"]


def layout_bars(rows, x, y, w, h, unit="人日"):
    items = []
    mx = max([d for _, d, _ in rows] + [1])
    lab_w, num_w = Inches(2.6), Inches(2.9)   # 右に数の札を置く分を空ける
    bar_w = w - lab_w - num_w
    rh = min(Inches(0.46), h // max(len(rows), 1))
    for i, (n, d, tbd) in enumerate(rows):
        yy = y + i * rh
        rhi = max(rh, text_h(n, lab_w - Inches(0.1), SIZES["box"]))
        items.append({"type": "text", "x": x, "y": yy, "w": lab_w, "h": rhi, "text": n, "pt": SIZES["box"], "color": "ink", "valign": "middle"})
        bw_ = int(bar_w * d / mx) if d else 0
        if bw_:
            items.append({"type": "node", "id": f"bar{i}", "role": "棒", "x": x + lab_w, "y": yy + Inches(0.09), "w": bw_, "h": rh - Inches(0.18), "text": "", "style": "bar"})
        lab = (f"{fmt_cell(d)} {unit}" + (f"（未計上 {tbd} 行）" if tbd else "")) if (d or not tbd) else f"—（全 {tbd} 行が TBD）"
        items.append({"type": "text", "x": x + lab_w + bw_ + Inches(0.06), "y": yy, "w": num_w - Inches(0.1), "h": rh, "text": lab, "pt": SIZES["box"], "color": "ink", "valign": "middle"})
    return items


# ---------------------------------------------------------------- 「型」の見本（様式のファイルに入れる）
SAMPLE_FLOW = HERE / "templates/slides/sample-flow.yaml"
SAMPLE_COSTS = HERE / "templates/slides/sample-costs.yaml"
SAMPLE_SCHEDULE = HERE / "templates/slides/sample-schedule.yaml"


LANE_TYPE_ORDER = {"社外の人": 0, "社内の人": 1, "新しいシステム": 2, "外部のシステム": 3, "未定": 4}


def layout_overview(procs, x, y, w, h, pt=10):
    """業務の全体の流れ（HTML の process_map と同じ形）: 上に業務の矢じりの帯を左から並べ、行は担当
    （社外 → 社内 → システム → 外部 → 未定）、セルに「N 手順」と最初の手順の言い回し。高さを使い切る。
    procs: [{"id", "name", "next": [BP の ID], "cells": {レーンの key: [手順の文]}}]、lanes は procs[k]["lanes"] の和。
    返す: (図形の一覧, 高さ, つながりが原本にあるか)。"""
    items = []
    n = len(procs)
    if not n:
        return items, 0, False, 0
    lanes = {}
    for p in procs:
        for k, l in p["lanes"].items():
            lanes.setdefault(k, l)
    order = sorted(lanes, key=lambda k: (LANE_TYPE_ORDER.get(lanes[k]["type"], 9), list(lanes).index(k)))
    def sub(l):  # 2 行目は ID だけ（組織は各業務の枚にある）
        return str(l.get("rid") or "")

    tip = Inches(0.1)
    gap = Inches(0.08)
    ids_ = [p["id"] for p in procs]
    # 隣の業務へのつながりは帯の矢じりが示す。離れた業務へは帯に「→ BP-xx」と書く（線は引かない）
    far = {p["id"]: [t for t in p["next"] if t in ids_ and ids_.index(t) != ids_.index(p["id"]) + 1] for p in procs}
    head_txt = {p["id"]: [p["id"] + "".join(f" → {t}" for t in far[p["id"]]), p["name"]] for p in procs}
    given = any(t in ids_ for p in procs for t in p["next"])

    def cell_lines(c, lv):
        """セルの文字: 「N 手順（番号）」と、入れば最初の手順の文（短い名前 label があればそれ。lv 0: 出す、1: 出さない）。"""
        nums = "・".join(str(num) for num, _ in c if num is not None)
        first = [f"{len(c)} 手順"] + ([f"（{nums}）"] if nums else [])  # 番号は 2 行目（括弧の途中で折れないように）
        return first + ([c[0][1] + (" ほか" if len(c) > 1 else "")] if lv == 0 else [])

    def band_need(p, cw):
        return sum(text_h(t, int(cw) - 2 * tip - Inches(0.08), pt, pad=0) for t in head_txt[p["id"]]) + Inches(0.08)

    def geom(lane_w, lv):
        # 列の幅は業務ごとに変える: 帯の高さ（全ての業務で同じ）を低い方から試し、各業務がその高さに入る最小の幅の和が収まる所で決める
        room_w = w - lane_w
        step = Inches(0.05)
        widths = None
        for bh in [Inches(0.42) + k * Inches(0.17) for k in range(8)]:
            ws = []
            for p in procs:
                cw = Inches(0.95)
                while band_need(p, cw) > bh and cw < room_w:
                    cw += step
                ws.append(cw)
            if sum(ws) <= room_w:
                widths = [wi + (room_w - sum(ws)) / n for wi in ws]
                break
        if widths is None:
            widths = [room_w / n] * n
        band_h = max(Inches(0.42), max(band_need(p, cw) for p, cw in zip(procs, widths)))
        colw = widths
        def cell_h(c, i):
            tw = int(colw[i] - Inches(0.1)) - Inches(0.12)
            return sum(text_h(t, tw, pt, pad=0) for t in cell_lines(c, lv)) + Inches(0.1)
        need = {}
        for k in order:
            l = lanes[k]
            head = _role_h(l, lane_w) + (text_h(sub(l), lane_w - Inches(0.43), pt, pad=Inches(0.04)) if sub(l) else 0) + Inches(0.06)
            need[k] = max([head, Inches(0.42)] + [cell_h(p["cells"][k], i) + Inches(0.08) for i, p in enumerate(procs) if p["cells"].get(k)])
        return {"lane_w": lane_w, "colw": colw, "band_h": band_h, "need": need, "cell_h": cell_h, "total": band_h + gap + sum(need.values())}

    # 言い回しを残す（lv の小さい）方を先に、見出しの幅を変えて高さに入る形を探す。入らなければ一番低い形
    cands = [geom(Inches(lw_), lv_) for lv_ in (0, 1) for lw_ in (1.3, 1.5, 1.7)]
    g = next((c for c in cands if c["total"] <= h), min(cands, key=lambda c: c["total"]))
    lv = next(lv_ for lv_ in (0, 1) if g in cands[lv_ * 3:lv_ * 3 + 3])
    lane_w, colw, band_h, need = g["lane_w"], g["colw"], g["band_h"], g["need"]
    xs = [x + lane_w + int(sum(colw[:i])) for i in range(n + 1)]
    room = h - band_h - gap
    extra = max(0, room - sum(need.values())) / max(1, len(order))  # 余白を残さず、行に配って高さを使い切る
    items.append({"type": "node", "id": "ovhead", "role": "業務の見出し", "x": x, "y": y, "w": lane_w - Inches(0.05), "h": band_h,
                  "text": "業務（左から順に）", "style": "lane_head", "pt": pt})
    for i, p in enumerate(procs):
        bx = xs[i]
        items.append({"type": "node", "id": p["id"], "role": f"業務:{p['id']}", "x": bx, "y": y, "w": xs[i + 1] - bx, "h": band_h,
                      "text": head_txt[p["id"]], "style": "phase", "pt": pt, "shape": "pentagon" if i == 0 else "chevron",
                      "adj": [tip / band_h], "inset": (Inches(0.04), Inches(0.02), Inches(0.04), Inches(0.02))})  # 矢じりの部分は図形の側で文字の枠から外れる
    ly = y + band_h + gap
    top = ly
    for li, k in enumerate(order):
        l = lanes[k]
        rh = int(need[k] + extra)
        sysl = l["type"] == "新しいシステム"
        items.append({"type": "node", "id": f"ovlane{li}", "role": "レーン", "x": x, "y": ly, "w": w, "h": rh, "text": "", "style": "lane_system" if sysl else "lane"})
        items.append({"type": "node", "id": f"ovlanehead{li}", "role": "レーン名", "x": x, "y": ly, "w": lane_w, "h": rh, "text": "", "style": "lane_head"})
        items += icon_items(LANE_TYPES[l["type"]], x + Inches(0.05), ly + Inches(0.07), Inches(0.24), f"ovlane{li}")
        rh_ = _role_h(l, lane_w)
        items.append({"type": "text", "x": x + Inches(0.32), "y": ly + Inches(0.03), "w": lane_w - Inches(0.34), "h": rh_, "text": l["role"], "pt": pt,
                      "color": "ink", "bold": True})
        if sub(l):
            items.append({"type": "text", "x": x + Inches(0.32), "y": ly + Inches(0.03) + rh_, "w": lane_w - Inches(0.34),
                          "h": text_h(sub(l), lane_w - Inches(0.43), pt, pad=Inches(0.04)), "text": sub(l), "pt": pt})
        if li and LANE_TYPE_ORDER.get(lanes[order[li - 1]]["type"]) == 0 and l["type"] != "社外の人":
            items.append({"type": "rule", "x1": x, "y1": ly, "x2": x + w, "y2": ly, "w": 2.75, "name": "社外と社内の境"})
        for i, p in enumerate(procs):
            c = p["cells"].get(k)
            if not c:
                continue
            # 行の高さに余りがあれば、そのセルだけ最初の手順の文を足す（切らない。入らなければ番号だけ）
            tw_ = xs[i + 1] - xs[i] - Inches(0.22)
            lv_c = next((v for v in (0,) if v < lv
                         and sum(text_h(t, tw_, pt, pad=0) for t in cell_lines(c, v)) + Inches(0.18) <= rh), lv)
            lines_c = cell_lines(c, lv_c)
            ch = sum(text_h(t, tw_, pt, pad=0) for t in lines_c) + Inches(0.1)
            cx = xs[i] + Inches(0.05)
            items.append({"type": "node", "id": f"ov{p['id']}#{li}", "role": f"担当の手順:{p['id']}", "x": cx, "y": ly + (rh - ch) // 2, "w": xs[i + 1] - xs[i] - Inches(0.1), "h": ch,
                          "text": lines_c, "style": "tbd" if l["type"] == "未定" else "node", "pt": pt, "inset": (Inches(0.06), Inches(0.04), Inches(0.06), Inches(0.04)),
                          "first_bold": True})
        ly += rh
    for i in range(1, n):  # 業務の境の薄い縦線（行の下まで）
        bx = xs[i]
        items.append({"type": "rule", "x1": bx, "y1": top, "x2": bx, "y2": ly, "w": 0.75, "name": "業務の境", "dash": True, "color": "rule"})
    return items, ly - y, given, lv


def overview_procs(processes, shs, lane_rules=None, rfp=None):
    """業務ごとに、担当（レーン）別の手順の文（短い名前があればそれ）を集める。"""
    out = []
    for bp in processes:
        lanes, nodes, _, _ = parse_flow(bp, shs, {}, lane_rules, rfp)
        steps = [n for n in nodes if n["kind"] not in ("start", "end", "offpage")]
        cells, lmap = {}, {}
        for n_ in steps:
            k = n_["lane"]["key"]
            lmap.setdefault(k, n_["lane"])
            cells.setdefault(k, []).append((n_.get("num"), str((n_.get("src") or {}).get("label") or n_["text"])))
        nx = bp.get("next_process") or []
        out.append({"id": bp["id"], "name": str(bp.get("name", "")), "cells": cells, "lanes": lmap, "steps": len(steps),
                    "next": nx if isinstance(nx, list) else [nx]})
    return out


def draw_overview(deck, processes, shs, title, detail, lane_rules=None, rfp=None, covers=None, source=None):
    procs = overview_procs(processes, shs, lane_rules, rfp)
    its, hh, given, lv = layout_overview(procs, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
    note = ("帯は原本の業務の並び順（左から）。隣の業務へのつながりは帯の矢じり、離れた業務へは帯の「→ BP-xx」" if given else
            "業務の間のつながり（next_process）が原本に無い。帯は並び順で、つながりを表さない（仮）")
    note += "。セルはその担当の手順の数と、" + ("最初の手順の文" if lv == 0 else "手順の番号（文は入るセルだけ。短い名前 label が原本にあれば入りやすい）") + "。全文は各業務の枚と付録の表"
    s = deck.add("図・表", title, covers=covers, detail=detail, note=note, source=source)
    draw_layout(s, its)
    return s


def draw_flow(deck, bp, shs, ars, title, detail, lane_rules=None, covers=None, source=None, extra_note=None, rfp=None):
    """1 つの業務を、全文が入る枚数に分けて描く。返す: 描いた枚数。"""
    lanes, nodes, edges, notes = parse_flow(bp, shs, ars, lane_rules, rfp)
    pages = flow_pages(lanes, nodes, edges, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
    short = [n for n in nodes if n.get("box_short") and n["box_short"] != n.get("box")]
    if len(pages) > 1 and short:  # 全文では 1 枚に入らない: 長い文で label の無い箱を ID にして試す
        keep = {n["id"]: n["box"] for n in short}
        for n in short:
            n["box"] = n["box_short"]
        p2 = flow_pages(lanes, nodes, edges, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
        if len(p2) < len(pages):
            pages = p2
            notes = notes + [ID_NOTE]
        else:
            for n in short:
                n["box"] = keep[n["id"]]
    note = "・".join(([extra_note] if extra_note else []) + notes) or None
    for k, (its, _, _) in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=covers, detail=detail, note=note, source=source)
        draw_layout(s, its)
    return len(pages), lanes, nodes, edges, notes


def _pattern_slides(prs):
    d = Deck(prs, "DOC-XNN", "文書の名前")
    s = d.add("表紙", "文書の名前")
    s.placeholders[1].text = "案件の名前\n版: 作業中（未承認）／ 原本の日付: YYYY-MM-DD\n文書 ID: DOC-XNN"
    s = d.add("目次", "目次")
    body_text(s, ["1. 章の名前", "2. 章の名前", "付録. 詳細の表"])
    d.chapter_slide("章の名前", "この章で決めること・読んでほしい人")
    s = d.add("本文", "本文の型: 題は結論の一文にする（例「受注の入り口は 3 つで、うち 1 つの形式が未決」）",
              detail="DOC-R01 §3・BR-001", source="原本の YAML の ID", note="確かめていないことを 1 行で書く")
    body_text(s, ["要点は 3 つまで。それぞれ原本の ID を付ける（例 FN-012・INQ-003）",
                  (1, "詳しい説明は文書（Word・Excel）と付録の表に置き、下の帯の「詳細」で場所を示す"),
                  "スライドにしか無い情報は作らない（同じ YAML から出す）",
                  "未決は破線と「未決」、仮置きの値は「仮」の印（色に頼らない）",
                  "図の箱の文字は切らない。入らなければ箱を伸ばすか、図を分けるか、原本の label（短い名前）を出す"])
    tag(s, Inches(9.7), Inches(5.6), "未決")
    tag(s, Inches(10.5), Inches(5.6), "仮", dash=False)
    textbox(s, Inches(11.0), Inches(5.6), Inches(1.8), Inches(0.3), "← 印の見本", pt=SIZES["note"], color=MUTED)
    sm = schedule_model(yaml.safe_load(SAMPLE_SCHEDULE.read_text(encoding="utf-8")))
    s = d.add("図・表", "大日程の型: 月ごとの列にフェーズの矢羽根、右に関門、下に里程標", detail="DOC-P01 第 1 部・PH-N（見本の原本は templates/slides/sample-schedule.yaml）",
              note="・".join(schedule_notes(sm)))
    draw_schedule(s, sm, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
    s = d.add("図・表", "体制図の型: 発注者と受注者を左右に、上から決裁・窓口・実務", detail="DOC-P01 §体制・SH-NN")
    items = layout_org({"発注者": [[("o1", "決裁者\nSH-NN", True)], [("o2", "発注の窓口\nSH-NN", False)], [("o3", "業務の担当\nSH-NN", False), ("o4", "業務の担当\nSH-NN", False)]],
                        "受注者": [[], [("v2", "開発側の PM\nSH-NN", False)], [("v3", "要件定義チーム\nSH-NN", False), ("v4", "設計・実装チーム\nSH-NN", False)]]},
                       MARGIN, BODY_TOP, W - 2 * MARGIN)
    items.append({"type": "edge", "from": "o2", "to": "v2", "from_side": "right", "to_side": "left", "label": "問合せ・回答"})
    draw_layout(s, items)
    table(s, MARGIN, items_bottom(items) + Inches(0.25), W - 2 * MARGIN, ["会議体", "頻度", "出席", "決めること"],
          [["ステアリング会議", "月 1 回", "決裁者・PM・窓口", "承認・スコープ・日程"], ["定例", "週 1 回", "PM・窓口・チーム", "問合せ・課題"]], widths=[2.4, 1.2, 3.4, 5])
    s = d.add("図・表", "全体図の型: 境界の中に区画、外に利用者と外部のシステム。要素は種類ごとに形を変える", detail="DOC-R02 §4・AR-NN")
    m = lambda i, lab, z, k, tbd=False: {"id": i, "label": lab, "full": lab, "layer": z, "tbd": tbd, "kind": k}
    draw_layout(s, layout_arch([("u1", "社内の利用者", "user"), ("u2", "社外の利用者", "user_ext")],
                               {"利用者の入り口": [m("AR-01", "社内の画面", "利用者の入り口", "screen"), m("AR-02", "社外の画面", "利用者の入り口", "screen")],
                                "アプリ": [m("AR-03", "業務のアプリ", "アプリ", "app"), m("AR-04", "API", "アプリ", "api")],
                                "バッチ": [m("AR-05", "定時のジョブ", "バッチ", "batch", True)],
                                "DB": [m("AR-06", "業務の DB", "DB", "db")], "保管用のデータ": [m("AR-07", "ファイルの置き場", "保管用のデータ", "storage")],
                                "バックアップ": [m("AR-08", "請求書の PDF", "バックアップ", "document")],
                                "外部IF": [m("AR-09", "連携の置き場", "外部IF", "queue", True)],
                                "横断": [m("AR-10", "認証", "認証", "auth", True), m("AR-11", "監視", "ログ・監視", "monitor"), m("AR-12", "通信", "ネットワーク", "network")]},
                               [("e1", "外部のシステム", "AR-09")], [("u1", "AR-01"), ("u2", "AR-02")], MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP))
    s = d.add("図・表", "形の一覧: 要素の種類・レーンの種類・対応の手段（オーナーと形を決めるための一覧）", detail="templates/slides/README.md")
    y0 = BODY_TOP
    for head, entries in (("全体図の要素（kind）", [(k, f"{k}: {v}", "elem") for k, v in ELEM_KINDS.items()]),
                          ("業務フローの形", [e for e in FLOW_LEGEND if e[2] == "shape"]),
                          ("業務フローのレーンの種類", [e for e in FLOW_LEGEND[:5]]),
                          ("業務フローの対応の手段（means）", [(k, f"{k}: {v}", "icon") for k, v in MEANS.items()])):
        textbox(s, MARGIN, y0, W - 2 * MARGIN, Inches(0.3), head, pt=12, bold=True, color=AI)
        its, hh = legend_items(entries, MARGIN, y0 + Inches(0.36), W - 2 * MARGIN, pt=11)
        draw_layout(s, its)
        y0 += Inches(0.5) + hh
    s = d.add("図・表", "表の型: 数は右寄せ・桁区切り、単位は見出し、空欄は「—」", detail="付録の表・DOC-XNN")
    table(s, MARGIN, BODY_TOP, W - 2 * MARGIN, ["ID", "項目", "数量（件）", "金額（千円）", "備考"],
          [["X-01", "項目の名前", "1,200", "3,400", "—"], ["X-02", "項目の名前", "TBD", "TBD", "決まらない理由と問合せ ID"]],
          widths=[1, 4, 1.4, 1.4, 4], align=["l", "l", "r", "r", "l"], emph={(1, 2), (1, 3)})
    textbox(s, MARGIN, BODY_TOP + Inches(1.3), W - 2 * MARGIN, Inches(0.6),
            ["長い表は自動で分け、2 枚目から題に「（続き n/N）」を付けて見出しの行を繰り返す。", "TBD は太字と下線（色に頼らない）。表は PowerPoint の表（表のデザインで直せる）。"], pt=SIZES["note"], color=MUTED)
    s = d.add("図・表", "マトリクスの型: CRUD・RACI・会議体の出席", detail="DOC-R02 §N")
    table(s, MARGIN, BODY_TOP, Inches(7), ["業務 ＼ データ", "受注", "出荷", "請求"],
          [["業務 A", "C", "R", "—"], ["業務 B", "R", "CU", "—"], ["業務 C", "R", "R", "C"]], widths=[3, 1, 1, 1], align=["l", "c", "c", "c"])
    textbox(s, MARGIN, BODY_TOP + Inches(1.8), Inches(9), Inches(0.3), "C: 作る　R: 読む　U: 変える　D: 消す　—: 使わない（記号の意味は表の下に必ず書く）", pt=SIZES["note"], color=MUTED)
    s = d.add("図・表", "比較表の型: 採る案と捨てる案、捨てた理由を残す", detail="DOC-R02 §N・AR-NN")
    table(s, MARGIN, BODY_TOP, W - 2 * MARGIN, ["案", "判断", "理由"], [["案 A", "採る（案）", "理由"], ["案 B", "捨てる", "理由"]], widths=[3, 1.1, 6.5], align=["l", "c", "l"])
    sf = yaml.safe_load(SAMPLE_FLOW.read_text(encoding="utf-8"))
    shs = {x["id"]: x for x in sf["stakeholders"]}
    draw_overview(d, sf["processes"], shs, "業務の全体の流れの型: 業務を矢じりの帯で左から並べ、担当ごとの手順の数を 1 枚で見せる",
                  "DOC-R01 §3・BP-NN（見本の原本は templates/slides/sample-flow.yaml）")
    bp1 = next(p_ for p_ in sf["processes"] if p_["id"] == "BP-S1")
    draw_flow(d, bp1, shs, {}, "業務フローの型: 上の帯に業務の区分、開始から終了まで、誰が何で対応し、どこで分かれて戻るか",
              "DOC-R01 §3・BP-NN（見本の原本は templates/slides/sample-flow.yaml）")
    s = d.add("図・表", "金額の型: 工程 × 人日 × 単価 = 金額。税は別の行、単価が無ければ金額を出さない", detail="DOC-P01 §見積・ES-NN",
              note="単価が決まっていない間は「—（単価未定）」と書く")
    data, emph, strong = money_rows([("工程 A", 10.0, 0), ("工程 B", 20.5, 2)])
    table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, MONEY_COLS, data, MONEY_W, MONEY_A, emph=emph, strong_rows=strong)
    tag(s, W - MARGIN - Inches(1.6), TITLE_TOP + TITLE_H + Inches(0.14), "仮（数字は案）", dash=False)
    sc = yaml.safe_load(SAMPLE_COSTS.read_text(encoding="utf-8"))
    draw_costs(d, sc["costs"], sc["assumptions"], "DOC-P01 §見積・CT-NN（見本の原本は templates/slides/sample-costs.yaml）", "estimate.yaml の costs・assumptions")
    d.finish()


# ---------------------------------------------------------------- 原本の YAML を読む
def load_yaml(root: pathlib.Path, rel: str):
    p = root / rel
    if not p.exists():
        hits = sorted((root / "docs").rglob(pathlib.Path(rel).name)) if (root / "docs").exists() else []
        if not hits:
            return None
        p = hits[0]
    return yaml.safe_load(p.read_text(encoding="utf-8"))


def load_checklist(name):
    return yaml.safe_load((CHECKLISTS / name).read_text(encoding="utf-8"))


def checklist_ids(cl) -> list[str]:
    if "items" in cl:
        return [x["id"] for x in cl["items"]]
    out = []
    for d in cl.get("documents", []):
        out.append(d["id"])
        out += [i["id"] for i in d.get("items", [])]
    return out


# ---------------------------------------------------------------- 見本を作る（slides.yaml に従う）
def render(root: pathlib.Path, out: pathlib.Path, mapping_path: pathlib.Path = MAPPING, template: pathlib.Path = TEMPLATE) -> dict:
    m = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    if not template.exists():
        build_template(template)
    prs = Presentation(str(template))
    lst = prs.slides._sldIdLst  # 「型」の見本のスライドは消し、レイアウトだけ使う
    for sid in list(lst):
        prs.part.drop_rel(sid.rId)
        lst.remove(sid)
    doc = m["document"]
    deck = Deck(prs, doc["id"], doc["title"])
    deck.mapping = m
    proj = load_yaml(root, "project.yaml") or {}
    s = deck.add("表紙", doc["title"])
    pj = proj.get("project", proj) if isinstance(proj, dict) else {}
    s.placeholders[1].text = "\n".join([str(pj.get("name") or doc.get("project", "案件の名前")),
                                        "版: 作業中（未承認）", f"文書 ID: {doc['id']}"])
    toc = deck.add("目次", "目次")
    chapters = []
    for sec in m["slides"]:
        if sec["type"] == "chapter":
            chapters.append(sec["title"])
            deck.chapter_slide(sec["title"], sec.get("lead", ""))
            continue
        RENDERERS[sec["type"]](deck, root, sec)
    body_text(toc, [f"{i}. {c}" for i, c in enumerate(chapters, 1)])
    deck.finish()
    _fix_props(prs, doc["title"])
    out.mkdir(parents=True, exist_ok=True)
    path = out / f"{doc['id']}_{doc.get('file_name', 'slides')}.pptx"
    prs.save(path)
    covers = sorted({c for x in deck.slides for c in x["covers"]})
    return {"path": str(path), "slides": len(prs.slides), "covers": covers}


def _msg(sec, default):
    return sec.get("message") or default


def r_org(deck, root, sec):
    st = load_yaml(root, sec["source"]["stakeholders"]) or {}
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    shs = {x["id"]: x for x in st.get("items", [])}
    rules = sec.get("levels", {"決裁": "決裁|経営", "窓口・PM": "PM|窓口", "実務": "."})
    side_rule = sec.get("sides", {"受注者": {"dept": "GrowthNow"}, "発注者": {"dept": "."}})
    sides = {k: [[] for _ in rules] for k in side_rule}
    unassigned, tbd_n, mids = [], 0, {}
    for i, t in enumerate(pl.get("team", [])):
        who = t.get("who")
        ids = [w_ for w_ in (who if isinstance(who, list) else [who]) if w_]
        if not ids or ids == ["TBD"]:
            unassigned.append(t["role"])
            continue
        dept = " ".join(str(shs.get(i_, {}).get("dept", "")) for i_ in ids)
        side = next((n for n, r in side_rule.items() if re.search(r.get("dept", "$^"), dept) or re.search(r.get("role", "$^"), t["role"])), next(iter(sides)))
        lv = next(j for j, pat in enumerate(rules.values()) if re.search(pat, t["role"]))
        tbd = "TBD" in str(t.get("duty", "")) or any(str(shs.get(i_, {}).get("dept", "")) == "TBD" for i_ in ids)
        tbd_n += tbd
        nid = f"team{i}"
        sides[side][lv].append((nid, f"{t.get('label') or t['role']}\n{id_span(ids)}", tbd))
        if lv == 1:
            mids.setdefault(side, nid)
    order = [k for k in ("発注者", "受注者") if k in sides] + [k for k in sides if k not in ("発注者", "受注者")]
    sides = {k: sides[k] for k in order}
    items = layout_org(sides, MARGIN, BODY_TOP, W - 2 * MARGIN)
    ms = [mids.get(k) for k in sides]
    for a, b in zip(ms, ms[1:]):
        if a and b:
            items.append({"type": "edge", "from": a, "to": b, "from_side": "right", "to_side": "left", "label": "問合せ・回答"})
    meets = st.get("meetings", [])
    n_role = sum(len(x) for v in sides.values() for x in v)
    title = _msg(sec, f"体制: 役割 {n_role} つを会議体 {len(meets)} つでつなぐ。未決の箱 {tbd_n}・担当未定の役割 {len(unassigned)}")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    draw_layout(s, items)
    y = items_bottom(items) + Inches(0.08)
    if unassigned:
        txt = "担当が決まっていない役割: " + "・".join(unassigned)
        hh = text_h(txt, W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04))
        textbox(s, MARGIN, y, W - 2 * MARGIN, hh, txt, pt=SIZES["note"], color=MUTED)
        y += hh
    y += Inches(0.15)
    rows = [[x["name"], x.get("frequency", "—"), "・".join(x.get("attendees", []) or []), str(x.get("purpose", "—"))] for x in meets]
    widths = [2.3, 1.4, 3.3, 5]
    fit_rows = []
    for r in rows:
        if y + table_height(fit_rows + [r], widths, W - 2 * MARGIN) * ROW_SCALE > TABLE_ROOM:
            break
        fit_rows.append(r)
    if fit_rows:
        table(s, MARGIN, y, W - 2 * MARGIN, ["会議体", "頻度", "出席", "目的"], fit_rows, widths)
    rest = rows[len(fit_rows):]
    if rest:
        paged_table(deck, "体制: 会議体の一覧" + ("（続き）" if fit_rows else ""), ["会議体", "頻度", "出席", "目的"], rest, widths, detail=sec.get("detail"))


def id_span(ids):
    """続き番号の ID は「SH-01〜05」とまとめる（ID は落とさない）。"""
    m = [re.match(r"^(.*?)(\d+)$", str(i)) for i in ids]
    if len(ids) > 2 and all(m) and len({x.group(1) for x in m}) == 1:
        nums = [int(x.group(2)) for x in m]
        if nums == list(range(nums[0], nums[0] + len(nums))):
            w = len(m[0].group(2))
            return f"{m[0].group(1)}{nums[0]:0{w}d}〜{nums[-1]:0{w}d}"
    return "・".join(str(i) for i in ids)


def choice_text(item):
    """「案:」「TBD（案: …）」の前置きを外した、案の全文（切らない）。"""
    c = str(item.get("choice", ""))
    if c.startswith("TBD（案:") and c.endswith("）"):
        return "TBD: " + c[len("TBD（案:"):-1].strip()
    return re.sub(r"^案:\s*", "", c)


# ---------------------------------------------------------------- 技術のアイコン（templates/icons/ の SVG を PNG にして添える）
ICONS = HERE / "templates/icons"
_ICON_CACHE: dict = {}


def tech_icons(text, limit=2):
    """文の中の技術の名前を icons.yaml の名前・別名と照らし、PNG のパスを返す。候補として並べただけの所（「候補は」の後）は見ない。"""
    try:
        import pymupdf
    except ImportError:
        return []
    if "table" not in _ICON_CACHE:
        y = yaml.safe_load((ICONS / "icons.yaml").read_text(encoding="utf-8")) if (ICONS / "icons.yaml").exists() else {}
        _ICON_CACHE["table"] = [(n, ic["file"]) for ic in y.get("icons", []) if ic.get("category") != "Group"
                                for n in [ic["name"]] + list(ic.get("aliases") or [])]
        _ICON_CACHE["dir"] = pathlib.Path(__import__("tempfile").mkdtemp(prefix="gn-icons-"))
    t = re.split(r"候補", str(text))[0]
    hits = []
    for name, f in sorted(_ICON_CACHE["table"], key=lambda x: -len(x[0])):
        if f in [h[1] for h in hits]:
            continue
        if re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", t, re.I):
            pos = re.search(rf"(?<![A-Za-z0-9]){re.escape(name)}(?![A-Za-z0-9])", t, re.I).start()
            hits.append((pos, f))
    out = []
    for _, f in sorted(hits)[:limit]:
        png = _ICON_CACHE["dir"] / (pathlib.Path(f).stem + ".png")
        if not png.exists():
            try:
                doc = pymupdf.open(str(ICONS / f))
                doc[0].get_pixmap(dpi=144, alpha=True).save(str(png))
            except Exception:
                continue
        out.append(png)
    return out


def r_arch(deck, root, sec):
    a = load_yaml(root, sec["source"]) or {}
    zones = {}
    tbd_n, inferred = 0, 0
    for it in a.get("items", []):
        z = "横断" if it.get("layer", "") in CROSS else it.get("layer", "")
        tbd = str(it.get("choice", "")).startswith("TBD")
        tbd_n += tbd
        kind = it.get("kind")
        if kind not in ELEM_KINDS:
            kind = infer_kind(it.get("layer", ""), it.get("choice", ""))
            inferred += 1
        zones.setdefault(z, []).append({"id": it["id"], "label": it.get("label"), "full": choice_text(it), "layer": it.get("layer", ""),
                                        "tbd": tbd, "kind": kind, "icons": tech_icons(it.get("choice", ""))})
    users = [(f"user{i}", u["name"], u.get("kind", "user")) for i, u in enumerate(sec.get("users", []))]
    links = [(f"user{i}", ar) for i, u in enumerate(sec.get("users", [])) for ar in u.get("to", [])]
    ext = [(f"ext{i}", e["name"], e.get("via")) for i, e in enumerate(sec.get("externals", []))]
    n = len(a.get("items", []))
    cross = zones.get("横断", [])
    sep = None
    if len(cross) > CROSS_MAX:
        layers = {}
        for m in cross:
            layers.setdefault(m["layer"], []).append(m["id"])
        sep = f"要素 {len(cross)} は次の枚に描く"
    items = layout_arch(users, zones, ext, links, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP, cross_elsewhere=sep)
    n_short = sum(1 for it in items if it.get("short"))
    notes = [sec.get("note")] if sec.get("note") else []
    if n_short:
        notes.append(f"箱に全文が入らず、原本に label（短い名前）も無い要素 {n_short} は ID だけを出した（全文は付録の表）")
    if inferred:
        notes.append(f"kind は推定（{inferred} 件。原本に kind が無い）")
    title = _msg(sec, f"全体図: 要素 {n} のうち {tbd_n} が未決（破線）。利用者 {len(users)}・外部のシステム {len(ext)}")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note="・".join(notes) or None, source=sec.get("source_label"))
    draw_layout(s, items)
    if sep:
        s2 = deck.add("図・表", f"全体図（続き）: 全体にかかる要素 {len(cross)} のうち {sum(m['tbd'] for m in cross)} が未決",
                      covers=sec.get("covers"), detail=sec.get("detail"), note="・".join(x for x in notes if "ID だけ" not in x) or None, source=sec.get("source_label"))
        draw_layout(s2, layout_cross(cross, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP))
    if sec.get("appendix", True):
        deck.appendix.append(("全体図の各要素の案", ["ID", "区画", "形（kind）", "案（TBD は未決）"],
                              [[it["id"], it.get("layer", ""), ELEM_KINDS.get(it.get("kind") or infer_kind(it.get("layer", ""), it.get("choice", ""))),
                                str(it.get("choice", ""))] for it in a.get("items", [])], [0.9, 1.6, 1.5, 8.0], None))


# ---------------------------------------------------------------- 大日程（master_schedule）
MONTH_RE = re.compile(r"(\d{4})-(\d{1,2})")
GATE_RE = re.compile(r"関門\s*\d*\s*[:：]\s*([^（(]+)[（(].*?(?:タグ\s*)?([a-z]+/v\d+)")


def _ym(v):
    m = MONTH_RE.search(str(v or ""))
    return int(m[1]) * 12 + int(m[2]) - 1 if m else None


def _ym_text(i):
    return f"{i // 12}-{i % 12 + 1:02d}"


def schedule_model(plan, today=None):
    """plan.yaml から大日程の元を作る。master_schedule が無ければ WBS（schedule）の一番上の階層をフェーズとみなす。
    返す: {"from", "to"（月の通し番号）, "phases": [{id, name, s, e, s_tbd, e_tbd, gate, status, inquiry}], "milestones": [{name, m, gate}],
           "from_wbs", "today"}。s・e は描く月（分からなければ None）、*_tbd は原本で TBD の端。"""
    plan = plan or {}
    ms = plan.get("master_schedule") or {}
    phases = []
    if ms.get("phases"):
        for p in ms["phases"]:
            s_, e_ = _ym(p.get("start")), _ym(p.get("end"))
            phases.append({"id": str(p.get("id", "")), "name": str(p.get("name", "")), "s": s_, "e": e_, "s_tbd": s_ is None, "e_tbd": e_ is None,
                           "gate": str(p.get("gate") or ""), "status": str(p.get("status") or ""), "inquiry": p.get("inquiry")})
        from_wbs = False
    else:
        rows = plan.get("schedule") or []
        for top in [r for r in rows if "." not in str(r.get("wbs", ""))]:
            k = str(top.get("wbs"))
            kids = [r for r in rows if str(r.get("wbs", "")).startswith(k + ".")]
            starts = [v for v in (_ym(r.get("start")) for r in [top] + kids) if v is not None]
            ends = [v for v in (_ym(r.get("end")) for r in [top] + kids) if v is not None]
            s_ = min(starts + ends) if starts or ends else None
            e_ = max(ends + starts) if starts or ends else None
            gate = ""
            for r in kids:
                g = GATE_RE.search(str(r.get("task", "")))
                if g:
                    gate = f"{g[2]} {g[1].strip()}"
            phases.append({"id": f"WBS {k}", "name": str(top.get("task", "")), "s": s_, "e": e_, "s_tbd": _ym(top.get("start")) is None,
                           "e_tbd": _ym(top.get("end")) is None, "gate": gate, "status": str(top.get("status") or ""), "inquiry": None})
        from_wbs = True
    mils = [{"name": str(m.get("name", "")), "m": _ym(m.get("date")), "gate": str(m.get("gate") or "")} for m in (plan.get("milestones") or [])]
    known = [v for p in phases for v in (p["s"], p["e"]) if v is not None] + [m["m"] for m in mils if m["m"] is not None]
    t = today or datetime.date.today()
    tm = t.year * 12 + t.month - 1
    f_ = _ym(ms.get("from")) if ms.get("from") else (min(known) if known else tm)
    to_ = _ym(ms.get("to")) if ms.get("to") else (max(known) if known else f_ + 12)
    to_ = max(to_, f_ + 12)  # 1 年より短い日程でも 13 か月の格子で見せる（先の見通しの枠）
    return {"from": f_, "to": to_, "phases": phases, "milestones": mils, "from_wbs": from_wbs, "today": tm, "today_day": t.day}


def draw_schedule(slide, model, x, y, w, h, pt=10):
    """大日程を描く。月の格子は PowerPoint の表（人が列を足せる）、期間は表の上に重ねた矢羽根。返す: 描いた表。"""
    f_, to_ = model["from"], model["to"]
    n = to_ - f_ + 1
    quarter = n > 18
    h = min(h, TABLE_ROOM - y)  # 下の帯との間を空ける（表の決まりと同じ）
    ph = model["phases"]
    tp = SIZES["table"]  # 表の字（style.yaml の size.table.slide）。矢羽根・里程標は pt
    hh1 = row_height(["2027 年"], [int(Inches(1))], tp)
    heads = [("year", hh1)] + ([("q", hh1)] if quarter else []) + [("month", hh1)]
    head_h = sum(hh for _, hh in heads)
    ml = [m for m in model["milestones"] if m["m"] is not None and f_ <= m["m"] <= to_]
    labels = {p["id"]: f"{p['id']} {p['name']}" for p in ph}

    def fit(name_w, gate_w):
        mw = (w - name_w - gate_w) / n
        mil_h = (Inches(0.22) + max(text_h(m["name"], int(mw * 2) - Inches(0.04), pt, pad=Inches(0.08)) for m in ml) + Inches(0.04)) if ml else 0
        need = [max(Inches(0.38), int(row_height([labels[p["id"]], p["gate"] or "—"], [int(name_w), int(gate_w)], tp) * ROW_SCALE)) for p in ph]
        return mw, mil_h, need, head_h + mil_h + sum(need)

    # フェーズの名前と関門の列を広げて行の高さを抑える（月の列は 0.42in 以上を残す）。入る最初の幅を採る
    cands = [(Inches(a_), Inches(b_)) for a_, b_ in ((2.3, 1.5), (2.8, 1.8), (3.3, 2.0))]
    cands = [c for c in cands if (w - c[0] - c[1]) / n >= Inches(0.42)] or cands[:1]
    name_w, gate_w = next((c for c in cands if fit(*c)[3] <= h), cands[-1])
    mw, mil_h, need, _ = fit(name_w, gate_w)
    room = h - head_h - mil_h
    extra = max(0, room - sum(need)) / max(1, len(ph))
    rows_h = [int(min(nd + extra, max(nd, Inches(0.75)))) for nd in need]
    nrow = len(heads) + len(ph) + (1 if ml else 0)
    ncol = n + 2
    hts = [hh for _, hh in heads] + rows_h + ([int(mil_h)] if ml else [])
    gs = slide.shapes.add_table(nrow, ncol, int(x), int(y), int(w), int(sum(hts)))
    gs.name = "表:大日程"
    t = gs.table
    tblPr = t._tbl.tblPr
    tblPr.set("firstRow", "1")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"
    cws = [int(name_w)] + [int(mw)] * n + [0]
    cws[-1] = int(w) - sum(cws[:-1])
    for j, cw in enumerate(cws):
        t.columns[j].width = cw
    for i, hh in enumerate(hts):
        t.rows[i].height = int(hh)
    nh = len(heads)

    def put(i, j, text, bold=False, align=PP_ALIGN.CENTER, fill=PAPER, top=None, bottom=RULE, wpt=ROW_RULE_PT, color=INK):
        c = t.cell(i, j)
        c.text = ""
        c.margin_left = c.margin_right = Inches(0.05)
        c.margin_top = c.margin_bottom = Inches(0.02)
        c.vertical_anchor = MSO_ANCHOR.MIDDLE
        c.text_frame.word_wrap = True
        p = c.text_frame.paragraphs[0]
        p.alignment = align
        r = p.add_run()
        r.text = str(text)
        _font(r, tp, bold=bold, color=color)
        c.fill.solid()
        c.fill.fore_color.rgb = fill
        _cell_borders(c, top=top, bottom=bottom, w=wpt)
        # 月の列の間に細い縦の罫（格子）。表の縦罫は引かない決まりだが、暦は列が読めないので月の境だけ引く
        tcPr = c._tc.get_or_add_tcPr()
        if 1 <= j <= n:
            for tg in ("a:lnL", "a:lnR"):
                old = tcPr.find(qn(tg))
                old.set("w", str(int(Pt(0.5))))
                for ch in list(old):
                    old.remove(ch)
                sf = etree.SubElement(old, qn("a:solidFill"))
                etree.SubElement(sf, qn("a:srgbClr")).set("val", str(RULE))
                old.append(etree.Element(qn("a:prstDash"), val="sysDot"))
        return c

    # 見出し（年・四半期・月）
    for hi, (kind, _) in enumerate(heads):
        last = hi == nh - 1
        for j in range(ncol):
            if j == 0:
                txt = "フェーズ" if last else ""
            elif j == ncol - 1:
                txt = "関門" if last else ""
            else:
                m = f_ + j - 1
                lead = j == 1 or (kind == "year" and m % 12 == 0) or (kind == "q" and m % 3 == 0)  # まとめる列の先頭だけに書く（結合で文字が重ならない）
                txt = {"year": f"{m // 12} 年" if lead else "", "q": f"Q{m % 12 // 3 + 1}" if lead else "",
                       "month": f"{m % 12 + 1}月" if mw >= Inches(0.42) else f"{m % 12 + 1}"}[kind]
            put(hi, j, txt, bold=True, fill=AI_TINT, top=AI if hi == 0 else None, bottom=AI if last else None, wpt=HEAD_RULE_PT,
                align=PP_ALIGN.LEFT if j == 0 else PP_ALIGN.CENTER)
        # 年・四半期の見出しは同じ値の列をまとめる
        if kind in ("year", "q"):
            j = 1
            while j <= n:
                k = j
                key = lambda m: (m // 12) if kind == "year" else (m // 3)  # noqa: E731
                while k + 1 <= n and key(f_ + k) == key(f_ + j - 1):
                    k += 1
                if k > j:
                    t.cell(hi, j).merge(t.cell(hi, k))
                j = k + 1
    for i, p in enumerate(ph):
        r = nh + i
        put(r, 0, labels[p["id"]], align=PP_ALIGN.LEFT)
        for j in range(1, n + 1):
            put(r, j, "")
        put(r, ncol - 1, p["gate"] or "—", bold=bool(p["gate"]), align=PP_ALIGN.LEFT, color=INK if p["gate"] else MUTED)
    if ml:
        r = nh + len(ph)
        put(r, 0, "里程標", bold=True, align=PP_ALIGN.LEFT, top=INK, wpt=ROW_RULE_PT)
        for j in range(1, ncol):
            put(r, j, "", top=INK)
    # 重ねる図形
    items = []
    xs = [x + name_w + int(mw * k) for k in range(n + 1)]
    ys, cur = [], y + head_h
    for rh in rows_h:
        ys.append(cur)
        cur += rh
    tip = Inches(0.12)
    first_drawn = False
    for i, p in enumerate(ph):
        ry, rh = ys[i], rows_h[i]
        ah = min(Inches(0.4), rh - Inches(0.1))
        ay = ry + (rh - ah) // 2
        tags = []
        if p["s"] is None and p["e"] is None:
            tags.append(("期間 未決", True, xs[0] + Inches(0.06)))
        else:
            ps_, pe_ = (p["s"] if p["s"] is not None else p["e"]), (p["e"] if p["e"] is not None else p["s"])  # 分からない端は分かる端の月まで（破線）
            s_ = min(max(f_, ps_), to_) - f_
            e_ = max(min(to_, pe_), f_) - f_
            ax, ax2 = xs[s_] + Inches(0.03), xs[e_ + 1] - Inches(0.03)
            tbd = p["s_tbd"] or p["e_tbd"]
            shape = "chevron" if first_drawn else "pentagon"
            first_drawn = True
            inner = ax2 - ax - 2 * tip - Inches(0.08)
            txt = p["name"] if inner > 0 and text_h(p["name"], inner, pt, pad=0) <= ah - Inches(0.04) else ""
            items.append({"type": "node", "id": f"PH{i}", "role": f"矢羽根:{p['id']}", "x": ax, "y": ay, "w": ax2 - ax, "h": ah, "text": txt,
                          "style": "arrow_tbd" if tbd else "arrow", "pt": pt, "shape": shape, "adj": [tip / ah],
                          "inset": (Inches(0.04), Inches(0.01), Inches(0.04), Inches(0.01))})
            # 札: 終了の未決と「仮」は矢羽根の右、開始の未決は左。右に入らなければ左へ回す
            rt = (["終了 未決"] if p["e_tbd"] else []) + (["仮"] if p["status"] == "仮" else [])
            lt = ["開始 未決"] if p["s_tbd"] else []
            gap_ = Inches(0.05)
            while rt and ax2 + sum(label_w(t_, SIZES["note"]) + gap_ for t_ in rt) > xs[-1]:
                lt.insert(0, rt.pop())
            cx_ = ax2 + gap_
            for t_ in rt:
                tags.append((t_, t_ != "仮", cx_))
                cx_ += label_w(t_, SIZES["note"]) + gap_
            cx_ = ax - gap_
            for t_ in reversed(lt):
                cx_ -= label_w(t_, SIZES["note"])
                tags.append((t_, t_ != "仮", cx_))
                cx_ -= gap_
        for txt_, dash, tx in tags:
            items.append({"type": "tag", "x": max(tx, xs[0] + Inches(0.03)), "y": ry + (rh - Inches(0.26)) // 2, "text": txt_, "dash": dash})
    if ml:
        my = ys[-1] + rows_h[-1] if ph else y + head_h
        for k, m in enumerate(ml):
            cx = xs[m["m"] - f_] + int(mw / 2)
            d_ = Inches(0.18)
            items.append({"type": "node", "id": f"MS{k}", "role": f"里程標:{m['name']}", "x": cx - d_ // 2, "y": my + Inches(0.04), "w": d_, "h": d_,
                          "text": "", "style": "milestone", "shape": "diamond"})
            tw_ = int(mw * 2) - Inches(0.04)
            items.append({"type": "text", "x": max(xs[0], min(cx - tw_ // 2, x + w - tw_)), "y": my + Inches(0.22), "w": tw_, "h": text_h(m["name"], tw_, pt, pad=Inches(0.08)),
                          "text": m["name"], "pt": pt, "color": "ink", "align": "center"})
    tm = model["today"]
    if f_ <= tm <= to_:
        tx = xs[tm - f_] + int(mw * (model.get("today_day", 15) - 0.5) / 31)
        items.append({"type": "rule", "x1": tx, "y1": y + head_h, "x2": tx, "y2": y + sum(hts), "w": 1.5, "color": "ng", "name": "今月の線"})
    draw_layout(slide, items)
    return gs


def schedule_notes(model):
    msg = []
    if model["from_wbs"]:
        msg.append("大日程は WBS の一番上の階層から作った（master_schedule が無い）")
    tbd = [p["id"] + (f"（{p['inquiry']}）" if p.get("inquiry") else "") for p in model["phases"] if p["s_tbd"] or p["e_tbd"]]
    if tbd:
        msg.append("破線と「未決」は月が TBD のフェーズ" + (": " + "・".join(tbd) if len(tbd) <= 4 else f"（{len(tbd)} つ）"))
    tm, f_, to_ = model["today"], model["from"], model["to"]
    msg.append(f"赤の縦線は作った日（{_ym_text(tm)}）" if f_ <= tm <= to_ else f"作った日（{_ym_text(tm)}）は表の範囲の外")
    return msg


def schedule_title(model):
    n = model["to"] - model["from"] + 1
    tbd = sum(1 for p in model["phases"] if p["s_tbd"] or p["e_tbd"])
    return f"大日程: {_ym_text(model['from'])}〜{_ym_text(model['to'])}（{n} か月）。フェーズ {len(model['phases'])}、うち {tbd} の月が未決"


def r_master_schedule(deck, root, sec):
    plan = load_yaml(root, sec["source"]["plan"]) or {}
    model = schedule_model(plan)
    if not model["phases"]:
        deck.add("本文", _msg(sec, "大日程: 原本にフェーズが無い"), covers=sec.get("covers"), detail=sec.get("detail"),
                 note="plan.yaml に master_schedule も schedule の一番上の階層も無い", source=sec.get("source_label"))
        return
    note = "・".join(([sec["note"]] if sec.get("note") else []) + schedule_notes(model))
    s = deck.add("図・表", _msg(sec, schedule_title(model)), covers=sec.get("covers"), detail=sec.get("detail"), note=note, source=sec.get("source_label"))
    draw_schedule(s, model, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)


def r_table(deck, root, sec):
    d = load_yaml(root, sec["source"]) or {}
    items = d
    for k in sec.get("path", "items").split("."):
        items = items.get(k, []) if isinstance(items, dict) else items
    cols = sec["columns"]
    rows = [[fmt_cell(_get(it, c["key"]), c.get("kind")) for c in cols] for it in items]
    idx = next((i for i, c in enumerate(cols) if c["key"] == "id"), None)
    prefix = sec.get("cover_prefix")
    emph_of = lambda ch: {(ri, cj) for ri, r in enumerate(ch) for cj, v in enumerate(r) if isinstance(v, str) and v.startswith("TBD")}
    target = deck.appendix if sec.get("appendix") else None
    args = (sec["title"], [c["label"] for c in cols], rows, [c.get("width", 1) for c in cols], [c.get("align", "l") for c in cols])
    if target is not None:
        target.append(args + ((lambda ch: [f"{prefix}{r[idx]}" for r in ch]) if (prefix and idx is not None) else None,))
        return
    paged_table(deck, *args[:2], args[2], args[3], args[4], covers_of=(lambda ch: [f"{prefix}{r[idx]}" for r in ch]) if (prefix and idx is not None) else (lambda ch: sec.get("covers", [])),
                detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"), emph_of=emph_of)


def _get(it, key):
    v = it
    for k in key.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def r_matrix(deck, root, sec):
    st = load_yaml(root, sec["source"]) or {}
    meets = st.get("meetings", [])
    people = sorted({a for m_ in meets for a in (m_.get("attendees") or []) if isinstance(a, str) and re.match(r"SH-\d+", a)}, key=lambda x: int(x.split("-")[1]))
    roles = {x["id"]: x["role"] for x in st.get("items", [])}
    pre = os.path.commonprefix(people) if people else ""
    pre = re.sub(r"\d+$", "", pre)
    cols = [f"会議体 ＼ 出席（{pre}）" if pre else "会議体 ＼ 出席"] + [p[len(pre):] for p in people]  # 見出しは番号だけにして折り返さない
    rows = [[m_["name"]] + ["○" if p in (m_.get("attendees") or []) else "" for p in people] for m_ in meets]
    title = _msg(sec, f"会議体の出席: 会議体 {len(meets)} つに役割 {len(people)} が出る（○ = 出席）")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    widths = [4.2] + [1] * len(people)
    gs = table(s, MARGIN, BODY_TOP, W - 2 * MARGIN, cols, rows, widths=widths, align=["l"] + ["c"] * len(people))
    y = BODY_TOP + int(sum(r.height for r in gs.table.rows) * ROW_SCALE) + Inches(0.2)  # 描く側で行が少し伸びる分を見込む
    legend = "○: 出席する。" + "　".join(f"{p} {roles.get(p, '')}" for p in people)
    textbox(s, MARGIN, y, W - 2 * MARGIN, max(BODY_BOTTOM - y, text_h(legend, W - 2 * MARGIN, SIZES["note"])), legend, pt=SIZES["note"], color=MUTED)


def r_compare(deck, root, sec):
    a = load_yaml(root, sec["source"]) or {}
    for it in a.get("items", []):
        if it["id"] not in sec.get("ids", []):
            continue
        rows = [[choice_text(it), "採る（案）", str(it.get("reason", ""))]]
        for rj in it.get("rejected", []) or []:
            name, _, why = str(rj).partition(":")
            rows.append([name.strip(), "捨てる", why.strip()])
        name = f"「{it['label']}」を採り、" if it.get("label") else f"{it.get('layer', '')}の案を 1 つ採り、"
        title = _msg(sec, f"{it['id']}: {name}{len(rows) - 1} 案を捨てる（案）")
        paged_table(deck, title, ["案", "判断", "理由"], rows, [4.4, 1.1, 6.5], ["l", "c", "l"],
                    detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))


def r_flow(deck, root, sec):
    b = load_yaml(root, sec["source"]["business"]) or {}
    st = load_yaml(root, sec["source"].get("stakeholders", "docs/01-requirements/02-business/stakeholders.yaml")) or {}
    shs = {x["id"]: x for x in st.get("items", [])}
    lane_rules = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    rf = load_yaml(root, sec["source"].get("rfp", "docs/01-requirements/00-input/rfp-items.yaml")) or {}
    rfp = {str(x.get("id")): x for x in rf.get("items", []) if isinstance(x, dict)}
    procs = [bp for bp in b.get("processes", []) if not sec.get("ids") or bp["id"] in sec["ids"]]
    if sec.get("overview", True) and procs:
        draw_overview(deck, procs, shs, _msg({}, f"業務の全体の流れ: 業務 {len(procs)} つと、業務の間のつながり"), sec.get("detail"), lane_rules, rfp,
                      sec.get("covers"), sec.get("source_label"))
    for bp in procs:
        lanes, nodes, edges, notes = parse_flow(bp, shs, {}, lane_rules, rfp)
        steps = [n for n in nodes if n["kind"] not in ("start", "end")]
        tbd_n = sum(n["tbd"] for n in steps)
        n_dec = sum(n["kind"] == "decision" for n in steps)
        title = _msg(sec, f"{bp['id']} {bp['name']}: 手順 {len(steps)}・担当 {len(lanes)}・分岐 {n_dec}、うち {tbd_n} が未決")
        draw_flow(deck, bp, shs, {}, title, (sec.get("detail") or "") + f"・{bp['id']}", lane_rules, sec.get("covers"), sec.get("source_label"), sec.get("note"), rfp)
        deck.appendix.append((f"{bp['id']} {bp['name']} の手順（原文）", ["#", "担当", "手段", "手順（原文）"],
                              [[str(n["num"]), n["lane"]["role"] + (f"（{n['lane']['rid']}）" if n["lane"].get("rid") else ""), MEANS.get(n.get("means"), n.get("means") or "—"), n["text"]] for n in steps],
                              [0.5, 2.2, 1.2, 8.1], ["r", "l", "l", "l"]))


def r_money(deck, root, sec):
    e = load_yaml(root, sec["source"]["estimate"]) or {}
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    phases = {str(x["wbs"]): x["task"] for x in pl.get("schedule", []) if "." not in str(x["wbs"])}
    agg = {}
    for it in e.get("items", []):
        top = str(it.get("wbs", "")).split(".")[0]
        d = it.get("effort_days")
        a = agg.setdefault(top, [phases.get(top, f"WBS {top}"), 0.0, 0])
        if isinstance(d, (int, float)):
            a[1] += float(d)
        else:
            a[2] += 1
    rows = [tuple(agg[k]) for k in sorted(agg, key=lambda x: int(x) if x.isdigit() else 99)]
    price = sec.get("unit_price")
    meth = e.get("method") or {}
    unit = meth.get("unit", "人日")
    tot = sum(r[1] for r in rows)
    tbd = sum(r[2] for r in rows)
    title = _msg(sec, f"見積: 数字を置いた行の工数は {fmt_cell(tot)} 人日（仮）。{tbd} 行は TBD で、単価が未定のため金額はまだ出せない" if not price else
                 f"見積: 工数 {fmt_cell(tot)} 人日 × 単価 {fmt_cell(price, 'money')} 円")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    data, emph, strong = money_rows(rows, price)
    table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, MONEY_COLS, data, MONEY_W, MONEY_A, emph=emph, strong_rows=strong)
    if meth.get("status"):
        tag(s, W - MARGIN - Inches(1.6), TITLE_TOP + TITLE_H + Inches(0.14), "仮（数字は案）", dash=False)
    big = max(rows, key=lambda r: r[1]) if rows else ("—", 0, 0)
    s2 = deck.add("図・表", _msg({}, f"工程ごとの工数: 最も多いのは「{big[0]}」の {fmt_cell(big[1])} 人日（TBD の行は含まない）"),
                  detail=sec.get("detail"), source=f"{sec.get('source_label')}（単位: {unit}）")
    draw_layout(s2, layout_bars(rows, MARGIN, BODY_TOP + Inches(0.1), W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP - Inches(0.2), unit="人日"))
    pre = meth.get("common_assumptions", []) or []
    inc = [x for x in pre if not re.search(r"含めない|含まない", str(x))]
    exc = [x for x in pre if re.search(r"含めない|含まない", str(x))]
    if (meth.get("assumed_total") or {}).get("note"):
        exc.append(str(meth["assumed_total"]["note"]))
    s3 = deck.add("2 段", f"見積の前提 {len(inc)} 件と、含めないもの {len(exc)} 件", detail=sec.get("detail"), source=sec.get("source_label"))
    phs = [p for p in s3.placeholders if p.placeholder_format.idx != 0]
    for ph, head, items in ((phs[0], "前提", inc), (phs[1], "含めないもの（除外）", exc)):
        tf = ph.text_frame
        tf.clear()
        p0 = tf.paragraphs[0]
        pPr = p0._p.get_or_add_pPr()
        pPr.set("marL", "0")
        pPr.set("indent", "0")
        etree.SubElement(pPr, qn("a:buNone"))
        r = p0.add_run()
        r.text = head
        _font(r, 15, True, AI)
        for x in items:  # 全文を出す（切らない）。入らなければ崩れの検査で拾う
            q = tf.add_paragraph()
            r = q.add_run()
            r.text = str(x)
            _font(r, 12)
    # 開発の工数だけでなく、クラウド利用料などのランニングの費用と総額（TCO）も出す
    r_costs(deck, root, dict(sec, dev_total=(tot * price) if price else None))


# ---------------------------------------------------------------- ランニングの費用と総額（TCO）
COST_CATS = ["初期費用", "クラウド利用料", "SaaS・ライセンス", "保守・運用", "回線・通信"]
ENVS = ["本番", "検証", "開発", "PoC"]
COST_COLS = ["分類", "項目", "環境", "単価", "数量・単位", "月額（円）", "年額（円）", "注"]
COST_W = [2.3, 2.8, 0.8, 1.5, 1.5, 1.3, 1.5, 0.5]
COST_A = ["l", "l", "c", "r", "r", "r", "r", "c"]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _price(v, cur):
    if not _num(v):
        return fmt_cell(v)
    s = f"{v:,.4f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"
    return f"{s} {'USD' if cur == 'USD' else '円'}"


def cost_amount(c, fx):
    """1 行の金額（円・税抜。月額なら 1 か月分）。決まらなければ None。"""
    rate = (fx or {}).get("usd_jpy") if c.get("currency") == "USD" else 1
    if _num(c.get("amount")):
        return float(c["amount"]) * (rate or 0) if rate else None
    if _num(c.get("unit_price")) and _num(c.get("quantity")) and rate:
        return float(c["unit_price"]) * float(c["quantity"]) * rate
    return None


def cost_table(costs, assumptions):
    """ランニングの費用の表。返す: (行, 太字の行, 下線の升, 注の一覧, 未計上の数)。分類ごとに小計、最後に月額・年額の合計と税。"""
    fx = assumptions.get("fx") or {}
    tax = assumptions.get("tax_rate", 0.10)
    run = [c for c in costs if c.get("kind") in ("月額", "年額")]
    cats = [k for k in COST_CATS if any(c.get("category") == k for c in run)] + sorted({c.get("category", "—") for c in run} - set(COST_CATS))
    rows, strong, emph, notes, tbd_n = [], [], set(), [], 0
    tm = ty = 0.0
    for cat in cats:
        sm = sy = 0.0
        for j, c in enumerate(sorted([c for c in run if c.get("category") == cat], key=lambda c: (ENVS.index(c["env"]) if c.get("env") in ENVS else 9, c.get("id", "")))):
            a = cost_amount(c, fx)
            m, y = (a, a * 12) if (a is not None and c["kind"] == "月額") else (None, a)
            if a is None:
                tbd_n += 1
            else:
                sm += m or 0
                sy += y
            notes.append([str(len(notes) + 1), c.get("id", "—"), c.get("item", ""), str(c.get("basis") or "—（根拠が原本に無い）")
                          + (f"（問合せ {c['inquiry']}）" if c.get("inquiry") else "")])
            qty = c.get("quantity")
            # 分類は最初の行だけに書く
            rows.append([cat if j == 0 else "", c.get("item", ""), c.get("env", "—"), _price(c.get("unit_price"), c.get("currency")),
                         (f"{fmt_cell(qty)} {c.get('unit', '')}".strip() if qty is not None else (c.get("unit") or "—")),
                         fmt_cell(m, "money") if m is not None else ("—" if a is not None else "TBD"),
                         fmt_cell(y, "money") if y is not None else "TBD", str(len(notes))])
            if a is None:
                emph |= {(len(rows) - 1, 5), (len(rows) - 1, 6)}
        rows.append([f"小計: {cat}", "", "", "", "", fmt_cell(sm, "money"), fmt_cell(sy, "money"), ""])
        strong.append(len(rows) - 1)
        tm += sm
        ty += sy
    for lab, m, y in (("合計（税抜・TBD は除く）", tm, ty), (f"消費税（{int(tax * 100)}%）", tm * tax, ty * tax), ("合計（税込）", tm * (1 + tax), ty * (1 + tax))):
        rows.append([lab, "", "", "", "", fmt_cell(m, "money"), fmt_cell(y, "money"), ""])
        strong.append(len(rows) - 1)
    return rows, strong, emph, notes, tbd_n, ty


def tco_rows(costs, assumptions, dev_total=None):
    """総額（TCO）: 区分 × 年。返す: (見出し, 行, 太字の行, 下線の升, 棒の系列 [(名前, [年ごとの額])])。"""
    fx = assumptions.get("fx") or {}
    years = int(assumptions.get("years") or 5)
    start = int(assumptions.get("running_from_year") or 1)
    init = [cost_amount(c, fx) for c in costs if c.get("kind") == "初期"]
    init_sum = sum(a for a in init if a is not None)
    _, _, _, _, _, run_y = cost_table(costs, assumptions)
    dev = dev_total if _num(dev_total) else assumptions.get("dev_total")
    series = [("初期費用", [init_sum if y == 1 else 0 for y in range(1, years + 1)]),
              ("開発費", [float(dev) if (_num(dev) and y == 1) else 0 for y in range(1, years + 1)]),
              ("ランニング", [run_y if y >= start else 0 for y in range(1, years + 1)])]
    cols = ["区分（円・税抜）"] + [f"{y} 年目" for y in range(1, years + 1)] + [f"{years} 年の合計"]
    rows, emph = [], set()
    for i, (name, vals) in enumerate(series):
        unknown = (name == "開発費" and not _num(dev)) or (name == "初期費用" and None in init)
        cells = [fmt_cell(v, "money") if v else "—" for v in vals]
        if name == "開発費" and not _num(dev):
            cells[0] = "TBD（単価未定）"
            emph.add((i, 1))
        rows.append([name + ("（一部 TBD）" if unknown and name != "開発費" else "")] + cells + [fmt_cell(sum(vals), "money") + ("＋TBD" if unknown else "")])
    tot = [sum(s[1][k] for s in series) for k in range(years)]
    rows.append(["合計"] + [fmt_cell(v, "money") for v in tot] + [fmt_cell(sum(tot), "money")])
    return cols, rows, [len(rows) - 1], emph, series


def layout_stack(series, x, y, w, h, pt=SIZES["box"]):
    """年ごとの積み上げの棒（縦）。系列は塗り・網・白で分け、色だけに頼らない。各区分の額は棒の右に書く。"""
    styles = ["bar", "bar2", "bar3"]
    n = len(series[0][1])
    tots = [sum(s[1][k] for s in series) for k in range(n)]
    mx = max(tots + [1])
    leg_h = Inches(0.36)
    lab_h = Inches(0.3)
    area = h - leg_h - lab_h * 2
    slot = w // n
    bw = int(slot * 0.38)
    items = []
    for k in range(n):
        bx = x + k * slot + (slot - bw) // 2 - Inches(0.4)
        base = y + leg_h + lab_h + area
        for j, (name, vals) in enumerate(series):
            v = vals[k]
            if not v:
                continue
            hh = max(int(area * v / mx), Inches(0.04))
            base -= hh
            items.append({"type": "node", "id": f"棒:{k + 1}年目:{name}", "role": "棒", "x": bx, "y": base, "w": bw, "h": hh, "text": "", "style": styles[j]})
            if hh >= Inches(0.22):
                items.append({"type": "text", "x": bx + bw + Inches(0.04), "y": base + hh // 2 - Inches(0.13), "w": slot - bw - Inches(0.1), "h": Inches(0.26),
                              "text": f"{name} {fmt_cell(v / 10000, 'money')} 万", "pt": 10, "color": "muted", "valign": "middle"})
        items.append({"type": "text", "x": bx - Inches(0.3), "y": base - lab_h, "w": bw + Inches(0.6), "h": lab_h, "text": f"{fmt_cell(tots[k] / 10000, 'money')} 万円",
                      "pt": pt, "bold": True, "align": "center", "valign": "middle"})
        items.append({"type": "text", "x": bx - Inches(0.3), "y": y + leg_h + lab_h + area + Inches(0.02), "w": bw + Inches(0.6), "h": lab_h, "text": f"{k + 1} 年目", "pt": pt, "align": "center"})
    cx = x
    for j, (name, _) in enumerate(series):
        items.append({"type": "node", "id": f"凡例:{name}", "role": "凡例", "x": cx, "y": y + Inches(0.08), "w": Inches(0.36), "h": Inches(0.2), "text": "", "style": styles[j]})
        lw = label_w(name, 10)
        items.append({"type": "text", "x": cx + Inches(0.42), "y": y, "w": lw, "h": Inches(0.36), "text": name, "pt": 10, "valign": "middle"})
        cx += Inches(0.6) + lw
    return items


def draw_costs(deck, costs, assumptions, detail=None, source=None, dev_total=None, covers=None):
    """ランニングの費用（表 + 注の表）と総額（表 + 積み上げの棒）を描く。"""
    fx = assumptions.get("fx") or {}
    rows, strong, emph, notes, tbd_n, run_y = cost_table(costs, assumptions)
    fx_note = (f"為替の前提: 1 USD = {fx.get('usd_jpy')} 円（{fx.get('date', '日付が原本に無い')}{('・' + fx['note']) if fx.get('note') else ''}）"
               if any(c.get("currency") == "USD" for c in costs) else None)
    if any(c.get("currency") == "USD" for c in costs) and not fx.get("usd_jpy"):
        fx_note = "為替の前提が原本に無い（USD の行は円にできず TBD）"
    note = "・".join(x for x in (fx_note, "注の番号は次の「費用の根拠」の表") if x)
    title = f"ランニングの費用: 年 {fmt_cell(run_y / 10000, 'money')} 万円（税抜・仮）。未計上 {tbd_n} 行"
    made = []
    ws = [int((W - 2 * MARGIN) * k / sum(COST_W)) for k in COST_W]
    avail = (TABLE_ROOM - BODY_TOP - Inches(0.3) - HEAD_H) / ROW_SCALE
    chunks, cur, used = [], [], 0
    for i, r in enumerate(rows):
        h = row_height(r, ws, SIZES["table"])
        if cur and used + h > avail:
            chunks.append(cur)
            cur, used = [], 0
        cur.append(i)
        used += h
    chunks.append(cur)
    for k, idx in enumerate(chunks):
        t = title if len(chunks) == 1 else (f"{title}（{k + 1}/{len(chunks)}）" if k == 0 else f"{title}（続き {k + 1}/{len(chunks)}）")
        s = deck.add("図・表", t, covers=covers, detail=detail, note=note, source=source)
        sub = [rows[i] for i in idx]
        table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, COST_COLS, sub, COST_W, COST_A,
              strong_rows=[idx.index(i) for i in strong if i in idx], emph={(idx.index(r), c) for r, c in emph if r in idx})
        if str(assumptions.get("status", "")) == "仮" or any(str(c.get("status")) == "仮" for c in costs):
            tag(s, W - MARGIN - Inches(1.6), TITLE_TOP + TITLE_H + Inches(0.06), "仮（数字は案）", dash=False)
        made.append(s)
    paged_table(deck, "費用の根拠（注）: 料金表の URL・取得日・前提の利用量", ["注", "ID", "項目", "根拠"], notes, [0.6, 1.0, 2.6, 8.1], ["c", "l", "l", "l"],
                detail=detail, source=source)
    cols, trows, tstrong, temph, series = tco_rows(costs, assumptions, dev_total)
    years = len(series[0][1])
    tot = sum(sum(s[1]) for s in series)
    s = deck.add("図・表", f"総額（TCO）: {years} 年で {fmt_cell(tot / 10000, 'money')} 万円（税抜・仮。TBD の行は含まない）",
                 covers=covers, detail=detail, note=fx_note, source=source)
    gs = table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, cols, trows, [2.6] + [1.3] * years + [1.7], ["l"] + ["r"] * (years + 1),
               strong_rows=tstrong, emph=temph)
    tag(s, W - MARGIN - Inches(1.6), TITLE_TOP + TITLE_H + Inches(0.06), "仮（数字は案）", dash=False)
    y0 = BODY_TOP + Inches(0.3) + int(sum(r.height for r in gs.table.rows) * ROW_SCALE) + Inches(0.2)
    draw_layout(s, layout_stack(series, MARGIN, y0, W - 2 * MARGIN, BODY_BOTTOM - y0))
    return made


def r_costs(deck, root, sec):
    e = load_yaml(root, sec["source"]["estimate"]) or {}
    costs = e.get("costs") or []
    if not costs:
        s = deck.add("本文", "ランニングの費用: クラウド利用料などの費用が原本に無い", covers=sec.get("covers"), detail=sec.get("detail"),
                     source=sec.get("source_label"), note="estimate.yaml に costs と assumptions を足すと、費用の表と総額（TCO）の表・棒を出す")
        body_text(s, ["クラウド利用料（例: AWS の ECS・RDS・S3・データ転送）・SaaS とライセンス・保守と運用・回線と通信が、原本に書かれていない",
                      "環境（本番・検証・開発・PoC）ごとに、単価・数量・単位・根拠（料金表の URL と取得日・前提の利用量）を書く",
                      "総額（TCO）は 初期費用・開発費・ランニング × 年数（既定 5 年）で出す。為替の前提（率と日付）も書く"])
        return
    draw_costs(deck, costs, e.get("assumptions") or {}, sec.get("detail"), sec.get("source_label"), sec.get("dev_total"), sec.get("covers"))


def r_nfr(deck, root, sec):
    cl = load_checklist(sec["checklist"])
    nf = load_yaml(root, sec["source"]) or {}
    chosen = {}
    for x in nf.get("items", []):
        g = x.get("grade")
        if isinstance(g, dict) and g.get("id"):
            chosen.setdefault(g["id"], []).append((x["id"], g.get("level")))
    by_major = {}
    for it in cl["items"]:
        by_major.setdefault(it["major"], []).append(it)
    # 本編: 大項目ごとの件数（見せる層）
    rows = []
    for major, items in by_major.items():
        imp = [i for i in items if i.get("important")]
        sel = [i for i in items if i["id"] in chosen]
        rows.append([major, fmt_cell(len(items)), fmt_cell(len(imp)), fmt_cell(len(sel)), fmt_cell(sum(1 for i in imp if i["id"] in chosen))])
    free = [x for x in nf.get("items", []) if not (isinstance(x.get("grade"), dict) and x["grade"].get("id"))]
    total = len(cl["items"])
    title = _msg(sec, f"非機能要求グレード: {total} のメトリクスのうちレベルを選んだのは {sum(1 for i in cl['items'] if i['id'] in chosen)}。NF {len(free)} 件がグレードに未対応")
    s = deck.add("図・表", title, covers=[], detail=sec.get("detail"), note=sec.get("note"), source="IPA 非機能要求グレード 2018")
    table(s, MARGIN, BODY_TOP, W - 2 * MARGIN, ["大項目", "メトリクス（件）", "うち重要項目（件）", "レベルを選んだ（件）", "重要項目で選んだ（件）"], rows,
          widths=[3, 2, 2, 2, 2.2], align=["l", "r", "r", "r", "r"])
    # 付録: 全メトリクス（1 つも落とさない）
    for major, items in by_major.items():
        rws = []
        for it in items:
            ch = chosen.get(it["id"], [])
            lv = "・".join(str(c[1]) for c in ch) if ch else "未選択"
            rws.append([it["id"] + ("★" if it.get("important") else ""), f"{it['middle']}／{it['minor']}", it["metric"], lv, "・".join(c[0] for c in ch) if ch else "—"])
        deck.appendix.append((f"非機能要求グレード 全メトリクス: {major}", ["項番（★ 重要）", "中項目／小項目", "メトリクス", "選んだレベル", "本案件の NF"], rws,
                              [1.5, 3.6, 3.8, 1.6, 1.6], None, lambda ch: ["NFR:" + r[0].rstrip("★") for r in ch]))
    if free:
        deck.appendix.append(("グレードに対応していない NF", ["ID", "区分", "要件", "目標"],
                              [[x["id"], x.get("category", ""), str(x.get("requirement", "")), str(x.get("target", ""))] for x in free], [0.9, 1.4, 4.5, 5.5], None))


def r_bullets(deck, root, sec):
    s = deck.add("本文", sec["title"], covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    body_text(s, sec.get("lines", []))


def r_appendix(deck, root, sec):
    """付録: 本編の図・表で受け持たなかった詳細の表をまとめて出す（記載事項の網羅はここでも受け持てる）。"""
    deck.chapter_slide(sec.get("title", "付録: 詳細の表"), sec.get("lead", "本編の図・表の元になった詳細。原本の ID で文書と突き合わせる"))
    for entry in deck.appendix:
        title, cols, rows, widths, align = entry[:5]
        cov = entry[5] if len(entry) > 5 else None
        emph_of = lambda ch: {(ri, cj) for ri, r in enumerate(ch) for cj, v in enumerate(r) if isinstance(v, str) and v.startswith("TBD")}
        paged_table(deck, "付録: " + title, cols, rows, widths, align, covers_of=cov, emph_of=emph_of)
    deck.appendix = []


TYPE_LABEL = {"org": "体制図", "arch": "アーキテクチャ全体図", "table": "表", "matrix": "会議体の表", "compare": "比較表", "flow": "業務フロー",
              "money": "見積・費用", "nfr_grade": "非機能要求グレード", "bullets": "本文"}


def guide_places(m: dict, sec: dict) -> dict:
    """ガイドの文書 ID → 置き場所の文字。スライドで受け持つもの（他の枚の covers）を先に、残りを places から。"""
    prefix = sec.get("prefix", "GUIDE:")
    out = {}
    for x in m.get("slides", []):
        for c in x.get("covers", []) or []:
            if c.startswith(prefix):
                did = c[len(prefix):].split("-")[0].rstrip("*")
                lab = x.get("title") or TYPE_LABEL.get(x["type"], x["type"])
                out.setdefault(did, f"この資料の「{lab}」の枚" + (f"・詳細 {x['detail']}" if x.get("detail") else ""))
    for did, v in (sec.get("places") or {}).items():
        v = v if isinstance(v, dict) else {"place": v}
        if did not in out and v.get("place"):
            out[did] = v["place"] + ("（今の文書に専用の部が無い。部を足すか書き方を決める）" if v.get("part") is False else "")
    return out


def guide_covers(m: dict, sec: dict) -> list:
    prefix = sec.get("prefix", "GUIDE:")
    return [p for did in guide_places(m, sec) for p in (f"{prefix}{did}", f"{prefix}{did}-*")]


def r_guide_map(deck, root, sec):
    """付録: 要件定義ガイドの各文書の主な記載項目を、どこに書くか（この資料の枚か詳細の文書の部か）の表で示す。
    置き場所の無い文書は「未定」と出し、網羅の検査で残りとして数える。"""
    m = deck.mapping or {}
    cl = load_checklist(sec["checklist"])
    places = guide_places(m, sec)
    prefix = sec.get("prefix", "GUIDE:")
    rows, covered = [], []
    for d in cl.get("documents", []):
        items = d.get("items") or []
        names = "・".join(i["name"] for i in items) if items else "（主な記載項目の表は無い）"
        pl = places.get(d["id"])
        rows.append([d["id"], d["name"], f"{len(items)} 項目: {names}" if items else names, pl or "未定（置き場所を決める）"])
        if pl:
            covered += [prefix + d["id"]] + [prefix + i["id"] for i in items]
    title = sec.get("title", "要件定義ガイドの記載項目と置き場所")
    deck.appendix.append((title, ["番号", "ガイドの文書", "主な記載項目", "置き場所"], rows, [0.9, 2.4, 5.6, 3.6], ["l", "l", "l", "l"],
                          lambda ch: [c for r in ch for c in covered if c == prefix + r[0] or c.startswith(prefix + r[0] + "-")]))


RENDERERS = {"master_schedule": r_master_schedule, "org": r_org, "arch": r_arch, "table": r_table, "matrix": r_matrix, "compare": r_compare, "flow": r_flow,
             "money": r_money, "nfr_grade": r_nfr, "bullets": r_bullets, "appendix": r_appendix, "guide_map": r_guide_map}

# ---------------------------------------------------------------- 人が読む成果物の置き場（オーナーの指示 2026-12-19）
STAGE_DIRS = {"X": "00-common", "P": "10-pm", "R": "20-requirements", "D": "30-design", "T": "40-test", "B": "50-build", "I": "60-infra"}


def deliverable_dir(root: pathlib.Path, doc_id: str) -> pathlib.Path:
    """成果物 ID の工程の文字（DOC-R03 なら R）から deliverables/{工程}/ を返す。docs/rendered は使わない。"""
    m = re.match(r"^DOC-([A-Z])\d", doc_id)
    if not m or m.group(1) not in STAGE_DIRS:
        raise ValueError(f"工程の文字が分からない文書 ID: {doc_id}")
    return root / "deliverables" / STAGE_DIRS[m.group(1)]


# ---------------------------------------------------------------- 網羅の検査
def coverage(mapping_path: pathlib.Path = MAPPING, rendered_covers: list | None = None) -> dict:
    """記載事項の一覧の全項目が、どれかのスライド（本編か付録）で受け持たれるか、理由つきの対象外かを見る。"""
    m = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    declared = [c for sec in m["slides"] for c in sec.get("covers", [])]
    declared += [c for sec in m["slides"] if sec["type"] == "guide_map" for c in guide_covers(m, sec)]
    done = set(rendered_covers or [])
    res = {}
    for spec in m.get("checklists", []):
        cl = load_checklist(spec["file"])
        prefix = spec.get("prefix", "")
        ids = [prefix + i for i in checklist_ids(cl)]
        excluded = {e["id"]: e.get("reason", "") for e in spec.get("excluded", [])}
        missing, n_excl = [], 0
        for i in ids:
            if i in done or any(fnmatch.fnmatchcase(i, p) for p in declared):
                continue
            if any(fnmatch.fnmatchcase(i, p) for p in excluded):
                n_excl += 1
                continue
            missing.append(i)
        res[spec["file"]] = {"required": spec.get("required", True), "total": len(ids), "missing": missing, "excluded": n_excl,
                             "exclusions_without_reason": [k for k, v in excluded.items() if not v]}
    return res


# ---------------------------------------------------------------- 崩れの検査（ファイルだけで見る）
ELLIPSIS = ("…", "...")


def _inner(shp):
    """図形の中の、文字を置ける幅と高さ（余白と形を引いた概算）。"""
    tf = shp.text_frame
    w = shp.width - (tf.margin_left or 0) - (tf.margin_right or 0)
    h = shp.height - (tf.margin_top or 0) - (tf.margin_bottom or 0)
    try:
        ast = shp.auto_shape_type
    except Exception:
        ast = None
    if ast == MSO_SHAPE.DIAMOND:
        return int(shp.width * 0.5) - Inches(0.06), int(shp.height * 0.5)
    if ast == MSO_SHAPE.FLOWCHART_TERMINATOR:
        return int(w * 0.82), h
    return w, h


def check_pptx(path: pathlib.Path) -> list[dict]:
    """ファイルだけで見る崩れ: スライドの外・10pt 未満・文字のあふれ（見込み）・「…」で切った文字・表のはみ出し・3 行になる題。"""
    prs = Presentation(str(path))
    sw, sh = prs.slide_width, prs.slide_height
    out = []
    for n, s in enumerate(prs.slides, 1):
        for shp in s.shapes:
            if shp.width is None:
                continue
            if shp.left < 0 or shp.top < 0 or shp.left + shp.width > sw + 1 or shp.top + shp.height > sh + 1:
                out.append({"slide": n, "kind": "スライドの外", "shape": shp.name})
            if shp.has_text_frame:
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        if r.font.size is not None and r.font.size.pt < MIN_PT:
                            out.append({"slide": n, "kind": f"{MIN_PT}pt 未満の字", "shape": shp.name, "pt": r.font.size.pt})
                txt = shp.text_frame.text
                if any(e in txt for e in ELLIPSIS):
                    out.append({"slide": n, "kind": "「…」で切った文字", "shape": shp.name, "text": txt[:40]})
                if txt.strip() and shp.height:
                    iw, ih = _inner(shp)
                    need = 0
                    for p in shp.text_frame.paragraphs:
                        pt = max([r.font.size.pt for r in p.runs if r.font.size] or [SIZES["body"]])
                        need += Pt(pt * 1.25) * est_lines(p.text or " ", iw, pt)
                    if shp.is_placeholder:
                        if shp.placeholder_format.idx == 0 and need > Pt(SIZES["title"] * 1.25) * 2 + Inches(0.05):
                            out.append({"slide": n, "kind": "題が 3 行以上", "shape": shp.name, "text": txt[:40]})
                    elif need > ih * 1.08:
                        out.append({"slide": n, "kind": "文字が枠からあふれる見込み", "shape": shp.name, "text": txt[:40]})
            if shp.has_table:
                t = shp.table
                if shp.left + sum(c.width for c in t.columns) > sw + 1:
                    out.append({"slide": n, "kind": "表が右へはみ出す", "shape": shp.name})
                need = sum(max(row_height([c.text for c in r.cells], [c.width for c in t.columns], SIZES["table"]), r.height) for r in t.rows)
                if shp.top + need > BODY_BOTTOM + Inches(0.12):
                    out.append({"slide": n, "kind": "表が下へはみ出す見込み", "shape": shp.name})
                for r in t.rows:
                    for c in r.cells:
                        if any(e in c.text for e in ELLIPSIS):
                            out.append({"slide": n, "kind": "「…」で切った文字（表）", "shape": shp.name, "text": c.text[:40]})
    return out


# ---------------------------------------------------------------- 見た目の確認（PDF → PNG）
def _pdf_issues(pdf) -> list[dict]:
    import pymupdf
    doc = pymupdf.open(pdf)
    issues = []
    for i, pg in enumerate(doc, 1):
        rect = pg.rect
        for b in pg.get_text("dict")["blocks"]:
            for ln in b.get("lines", []):
                x0, y0, x1, y1 = ln["bbox"]
                t = "".join(s["text"] for s in ln["spans"])
                if x1 > rect.x1 + 1 or y1 > rect.y1 + 1 or x0 < -1 or y0 < -1:
                    issues.append({"page": i, "kind": "文字が紙の外", "text": t[:30]})
                if any(e in t for e in ELLIPSIS):
                    issues.append({"page": i, "kind": "「…」で切った文字", "text": t[:30]})
                for s_ in ln["spans"]:
                    if s_["size"] < MIN_PT - 0.6 and s_["text"].strip():
                        issues.append({"page": i, "kind": "小さすぎる字", "size": round(s_["size"], 1), "text": s_["text"][:20]})
        if len(pg.get_text().strip()) < 5:
            issues.append({"page": i, "kind": "ほぼ空のページ"})
    return issues


def office_layout_issues(path: pathlib.Path):
    """本物の PowerPoint で開いた後の大きさで見る崩れ: 表・図の下端が下の帯（詳細・出典・未確認）に重なる。
    PowerPoint が無ければ None（確かめられない）を返す。"""
    import office_export
    if not office_export.available("PowerPoint")[0]:
        return None
    m = office_export.measure_pptx(path)
    if m.get("error"):
        return [{"kind": "PowerPoint で測れない", "text": m["error"][:200]}]
    note = {x["slide"]: x["top"] for x in m["shapes"] if x["name"] == "詳細と注記"}
    out = []
    for x in m["shapes"]:
        if x["name"] == "詳細と注記" or not (x["table"] or ":" in x["name"]):
            continue
        lim = note.get(x["slide"], NOTE_TOP / 12700) - 2  # ポイント
        if x["top"] < lim < x["top"] + x["height"]:
            out.append({"slide": x["slide"], "kind": "下の帯に重なる（PowerPoint で測った）", "shape": x["name"],
                        "over_pt": round(x["top"] + x["height"] - lim, 1)})
    out += office_text_overflow(m)
    return out


DIAMONDS = (4, 63)  # msoShapeDiamond・msoShapeFlowchartDecision: 文字の入る所は幅・高さとも半分


def office_text_overflow(m: dict) -> list:
    """PowerPoint で開いた後の文字の実際の高さ（BoundHeight）が、図形の文字の入る高さを超える（箱の文字があふれる）。題・表は除く。"""
    out = []
    for x in m.get("shapes", []):
        if not x.get("text_h") or x["table"] or x["name"].startswith(("Title", "タイトル", "詳細と注記")):
            continue
        inner = (x["height"] / 2 if x.get("autoshape") in DIAMONDS else x["height"]) - x.get("margin_t", 0) - x.get("margin_b", 0)
        if x["text_h"] > inner + 3:
            out.append({"slide": x["slide"], "kind": "文字が枠からあふれる（PowerPoint で測った）", "shape": x["name"],
                        "over_pt": round(x["text_h"] - inner, 1)})
    return out


def fit_with_office(build, path: pathlib.Path, tries: int = 3) -> dict:
    """作った pptx を PowerPoint で測り、表が下の帯に重なれば表の行の見積もりの倍率を上げて作り直す。
    build: 引数なしで pptx を作り直す関数。返す: {"office": 使えたか, "row_scale", "rebuilt", "issues"}。"""
    global ROW_SCALE
    issues = office_layout_issues(path)
    if issues is None:
        return {"office": False, "row_scale": ROW_SCALE, "rebuilt": 0, "issues": []}
    overlap = lambda xs: [i for i in xs if i.get("kind", "").startswith("下の帯に重なる")]
    k = 0
    while overlap(issues) and k < tries:  # 作り直すのは表が帯に重なるときだけ（文字のあふれは倍率では直らない）
        ROW_SCALE = round(ROW_SCALE + 0.06, 2)
        build()
        k += 1
        issues = office_layout_issues(path)
    return {"office": True, "row_scale": ROW_SCALE, "rebuilt": k, "issues": issues}


def visual(path: pathlib.Path, out: pathlib.Path, soffice: str | None = None, dpi=100, engine: str = "auto") -> dict:
    """PNG にして見る。engine: office（本物の PowerPoint。Windows の Office が要る）・libreoffice・auto（Office があれば office）。"""
    import pymupdf
    out.mkdir(parents=True, exist_ok=True)
    if engine in ("auto", "office"):
        import office_export
        ok, why = office_export.available("PowerPoint")
        if ok:
            res = office_export.export(path, out)
            if not res.get("error"):
                res["issues"] = (_pdf_issues(res["pdf"]) if res.get("pdf") else []) + (office_layout_issues(path) or [])
                res["pages"] = len(res["pngs"])
                return res
            why = res["error"]
        if engine == "office":
            return {"error": why}
    soffice = soffice or shutil.which("soffice") or str(pathlib.Path.home() / ".local/bin/soffice")
    r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out), str(path)], capture_output=True, text=True, timeout=600)
    pdf = out / (path.stem + ".pdf")
    if not pdf.exists():
        return {"error": "PDF にできない", "stderr": r.stderr[-500:]}
    doc = pymupdf.open(pdf)
    pngs = []
    for i, pg in enumerate(doc, 1):
        png = out / f"{path.stem}-{i:03d}.png"
        pg.get_pixmap(dpi=dpi).save(png)
        pngs.append(str(png))
    return {"engine": "libreoffice", "pdf": str(pdf), "pages": len(doc), "pngs": pngs, "issues": _pdf_issues(pdf)}


# ---------------------------------------------------------------- コマンド
def _print_fit(fit):
    if fit.get("office"):
        print(f"PowerPoint での高さの確かめ: 作り直し {fit['rebuilt']} 回・表の行の倍率 {fit['row_scale']}・重なり {len(fit['issues'])} 件")
    else:
        print("PowerPoint での高さの確かめ: しない（Windows の PowerPoint が無い、または --office-fit off）")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template")
    t.add_argument("--out", default=str(TEMPLATE))
    t.add_argument("--office-fit", choices=["auto", "off"], default="auto", help="auto: PowerPoint があれば実際の高さを測り、表が帯に重なれば作り直す")
    r = sub.add_parser("render")
    r.add_argument("--root", default=".")
    r.add_argument("--out", default=None, help="出力先。省略すると <root>/deliverables/{工程}/（文書 ID の工程の文字で決める）")
    r.add_argument("--mapping", default=str(MAPPING))
    r.add_argument("--office-fit", choices=["auto", "off"], default="auto", help="auto: PowerPoint があれば実際の高さを測り、表が帯に重なれば作り直す")
    c = sub.add_parser("coverage")
    c.add_argument("--mapping", default=str(MAPPING))
    k = sub.add_parser("check")
    k.add_argument("pptx")
    v = sub.add_parser("visual")
    v.add_argument("pptx")
    v.add_argument("--out", required=True)
    v.add_argument("--engine", choices=["auto", "office", "libreoffice"], default="auto", help="auto: Windows の PowerPoint があれば office")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        p = build_template(pathlib.Path(a.out))
        fit = fit_with_office(lambda: build_template(pathlib.Path(a.out)), p) if a.office_fit == "auto" else {"office": False, "issues": []}
        prs = Presentation(str(p))
        print(f"様式: {p}（レイアウト {len(prs.slide_layouts)}・型の見本 {len(prs.slides)} 枚）")
        _print_fit(fit)
        bad = check_pptx(p) + fit["issues"]
        print(f"崩れの検査（ファイル）: {len(bad)} 件")
        for b in bad:
            print("  ", b)
        return 1 if bad else 0
    if a.cmd == "render":
        root = pathlib.Path(a.root).resolve()
        out = pathlib.Path(a.out) if a.out else deliverable_dir(root, yaml.safe_load(pathlib.Path(a.mapping).read_text(encoding="utf-8"))["document"]["id"])
        res = render(root, out, pathlib.Path(a.mapping))
        fit = {"office": False, "issues": []}
        if a.office_fit == "auto":
            def again():
                res.update(render(root, out, pathlib.Path(a.mapping)))
            fit = fit_with_office(again, pathlib.Path(res["path"]))
        _print_fit(fit)
        cov = coverage(pathlib.Path(a.mapping), res["covers"])
        print(f"見本: {res['path']}（{res['slides']} 枚）")
        for f, v_ in cov.items():
            print(f"網羅 {f}: 全 {v_['total']}・残り {len(v_['missing'])}・対象外 {v_['excluded']}（{'必須' if v_['required'] else '候補'}）"
                  + (f" 例 {v_['missing'][:5]}" if v_["missing"] else ""))
        bad = check_pptx(pathlib.Path(res["path"])) + fit["issues"]
        print(f"崩れの検査（ファイル）: {len(bad)} 件")
        for b in bad[:30]:
            print("  ", b)
        return 1 if (bad or any(v_["missing"] and v_["required"] for v_ in cov.values())) else 0
    if a.cmd == "coverage":
        cov = coverage(pathlib.Path(a.mapping))
        for f, v_ in cov.items():
            print(f"{f}: 全 {v_['total']}・残り {len(v_['missing'])}・対象外 {v_['excluded']}（{'必須' if v_['required'] else '候補'}）")
        return 1 if any(v_["missing"] and v_["required"] for v_ in cov.values()) else 0
    if a.cmd == "check":
        bad = check_pptx(pathlib.Path(a.pptx))
        for b in bad:
            print(b)
        print(f"崩れ {len(bad)} 件")
        return 1 if bad else 0
    if a.cmd == "visual":
        res = visual(pathlib.Path(a.pptx), pathlib.Path(a.out), engine=a.engine)
        print(json.dumps({k_: v_ for k_, v_ in res.items() if k_ != "pngs"}, ensure_ascii=False, indent=1)[:3000])
        return 1 if res.get("issues") or res.get("error") else 0
    return 2


if __name__ == "__main__":
    sys.exit(main())
