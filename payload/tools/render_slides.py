"""render_slides — 原本の YAML を PowerPoint の様式に流し込む（素案）。

考え方（オーナー 2026-12-19）: スライドは「見せる層」。1 枚 1 メッセージ（題 = 結論の一文）で、図と要点の表で見せる。
細かな全件は HTML・Excel と付録の表に置き、各図・各表に「詳細: DOC-… §… / ID」を出す。図の要素と表の行は原本の ID を持ち、
スライドにしか無い情報は作らない（同じ YAML から出す）。

- 様式: templates/slides/growthnow-slides.pptx（`template` で作り直す。レイアウトと「型」の見本のスライド）
- 対応表: templates/slides/{r01,r02,p01,d01}.yaml（文書ごとに 1 つ。document.id で目録の文書と結ぶ。どのスライドにどの YAML を入れ、どの記載事項を受け持つか）
- 入口は tools/render.py（目録の formats に pptx を持つ文書をこの生成器で作る）。単体でも render で全部・--mapping で 1 つ回せる
- 記載事項の一覧: templates/checklists/*.yaml
- 図の配置は layout_* が図形の一覧（座標・大きさ・文字・ID）を返し、draw_layout が描く（SVG の図と配置の考え方をそろえるため）

使い方（python-pptx は pyproject の dev の依存）:
  uv run python tools/render.py                                    # 普段はこちら（HTML・Excel と一緒にスライドも作る）
  uv run python tools/render_slides.py template
  uv run python tools/render_slides.py render --root <案件> [--mapping <対応表>] [--out <dir>]   # 省略時は全部・<案件>/deliverables/{工程}/{文書のフォルダ}/
  uv run python tools/render_slides.py coverage
  uv run python tools/render_slides.py check <pptx>
  uv run python tools/render_slides.py visual <pptx> --out <dir>
"""
from __future__ import annotations

import argparse
import copy
import dataclasses
import datetime
import fnmatch
import hashlib
import heapq
import json
import math
import os
import pathlib
import re
import shutil
import subprocess
import sys
import unicodedata

from lxml import etree
from PIL import Image as PILImage
from pptx import Presentation
from pptx.dml.color import RGBColor
from pptx.enum.shapes import MSO_CONNECTOR, MSO_SHAPE
from pptx.enum.text import MSO_ANCHOR, MSO_AUTO_SIZE, PP_ALIGN
from pptx.oxml.ns import qn
from pptx.util import Emu, Inches, Pt

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import pdf_guard
import deliverable_paths as DP  # noqa: E402
import doc_style as DS  # noqa: E402  （templates/style.yaml の読み込み）
import gen_fingerprint as FP  # noqa: E402  （指紋に入れる定義を絞る）
import people as PPL  # noqa: E402  （人の ID を呼び名に。オーナー方針 2026-12-19「誰を ID で見せない」）
import doc_map  # noqa: E402  （成果物の関連の図。位置づけの枚）
import doc_map_grid as DMG  # noqa: E402  （関連の図を 1 枚に収める配置）
import refs as REFS  # noqa: E402  （根拠の ID を文書の名前と節・頁に）
import tailor  # noqa: E402  （作らないと決めた文書を案内しない）
import revisions as REV  # noqa: E402  （改版履歴）
import import_base as IB  # noqa: E402  （取り込みの前の確かめの記録）
import estimate as EST  # noqa: E402  （見積: 客先向けの要約と社内用の内訳）
import inquiries as INQ  # noqa: E402  （内部の問合せは客先向けのスライドに出さない）
import line_breaks as LB  # noqa: E402  （文節の区切りで改行の位置を決める。オーナー指摘 115）
import screen_table  # noqa: E402  （画面と使う人の表の組み立て。HTML の図と共通）
import slide_points as SP  # noqa: E402  （冒頭の文に出す、その 1 枚の要点の文）
import source_yaml as yaml  # noqa: E402
import state_fig as STF  # noqa: E402  （状態遷移図の組み立てと配置。HTML と同じ）
import tailor  # noqa: E402  （社内向けの文書を Pages に出すと決めたか。表紙の札）

HERE = pathlib.Path(__file__).resolve().parent.parent
TEMPLATE = HERE / "templates/slides/growthnow-slides.pptx"
SLIDES_DIR = HERE / "templates/slides"
PEOPLE = PPL.People()   # render() が案件の stakeholders.yaml で入れ替える
SH_RE = re.compile(rf"\b{id_shapes.of('SH')}\b")
YAML_RE = re.compile(r"[\w./-]+\.ya?ml\b")
# 原本の項目名（人が読む面に出さない）。英小文字の語として現れたら崩れ（作った注記・札）。表の升は原本の文のことがあるので警告
YAML_KEYS = ("side", "label", "when", "flow", "actor", "decision", "master_schedule", "milestones", "branch", "next", "steps", "kind", "outcome", "outcomes",
             "stakeholders", "dept", "layer", "covers", "inquiry", "phases", "schedule", "screens", "devices", "costs", "trigger", "system_context", "components")
KEY_RE = re.compile(r"(?<![A-Za-z0-9_])(" + "|".join(sorted(YAML_KEYS, key=len, reverse=True)) + r")(?![A-Za-z0-9_])")
# 原本の YAML の名前を、人が読む面では記録の名前で言う（「plan.yaml」→「PJ 計画」）。オーナー方針 2026-12-19「YAML を参照・出典として書かない」
YAML_WORDS = {"stakeholders": "ステークホルダーの一覧", "risks": "リスクと課題の一覧", "plan": "PJ 計画", "estimate": "見積",
              "inquiries": "問合せ一覧", "project": "案件の設定", "architecture": "アーキテクチャの案", "scope": "範囲",
              "business-requirements": "業務要件", "functional-requirements": "機能要件", "nonfunctional-requirements": "非機能要件",
              "tech-stack": "技術スタックの案", "rfp-items": "RFP の項目", "requests": "要望の一覧", "glossary": "用語の一覧",
              "terms": "用語の一覧", "decisions": "決定の記録", "questions": "未決の一覧", "deliverables": "成果物一覧"}


def yaml_word(text) -> str:
    """文の中の「…/plan.yaml」を記録の名前にする。知らない名前は「元の記録」。"""
    return YAML_RE.sub(lambda m_: YAML_WORDS.get(re.sub(r"\.ya?ml$", "", m_.group(0).rsplit("/", 1)[-1]), "元の記録"), str(text))


ID_ONLY = id_shapes.ONLY_IDS_RE
MAPPING = SLIDES_DIR / "r01.yaml"   # 引数を省いたときの対応表（render・coverage の既定。CLI は省くと全部回す）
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
HEAD_TOP, HEAD_H_ = Inches(0.04), Inches(0.26)   # 題の上の見出し（目次の項目と同じ番号と名前。オーナー 2026-12-20）
LEAD_GAP = Inches(0.1)                # 冒頭の文と、図・表の間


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


CLOSE_P = set("）)」』】〕］]・")   # 句読点は PowerPoint の禁則が効く。崩れたのは英数の語の後の閉じ括弧
OPEN_P = set("（(「『【〔［[")


def _per(width_emu, pt) -> float:
    """1 行に入る字の幅（em）。字の幅を 1.04 倍に見る（本物の PowerPoint で測った余裕）。"""
    return max(1.0, (width_emu / 914400 * 72) / pt / 1.04)


def wrap_lines(text: str, width_emu: int, pt: float, breaks: str | None = None) -> list[str]:
    """1 段落の行。「。」「、」の後で改行し、1 行に入らない分だけ文節の区切りで折る（line_breaks.wrap。オーナー指摘 115・131）。
    折り目は PowerPoint に任せず改行（<a:br/>）で固定する。見積もりは字を 1.04 倍に見るので、固定した行は PowerPoint でも入る。"""
    return LB.wrap(str(text), _per(width_emu, pt), text_width_em, key="em", breaks=breaks)


def kinsoku(text: str, width_emu: int, pt: float) -> str:
    """折り目を決めた文（段落は \\n、段落の中の折り目は \\v）。box・textbox は \\v を段落の中の改行にする。
    （前は禁則だけを見ていた。行頭の閉じ括弧・行末の開き括弧も、文節の区切りで折れば起きない）"""
    out = []
    for para in str(text).split("\n"):
        out.append("\v".join(ln for seg in para.split("\v") for ln in wrap_lines(seg, width_emu, pt)))
    return "\n".join(out)


def est_lines(text: str, width_emu: int, pt: float, breaks: str | None = None) -> int:
    """行の数の見積もり。描くときと同じく文節の区切りで折る（wrap_lines）。段落（\\n）と段落の中の改行（\\v）で行を分ける。"""
    per = _per(width_emu, pt)
    n = 0
    for seg in re.split(r"[\n\v]", str(text)):
        n += sum(max(1, math.ceil(text_width_em(ln) / per - 1e-9)) for ln in wrap_lines(seg, width_emu, pt, breaks))   # 1 行より長い英数の語は幅から数える
    return n


def _place_lines(seg: str, width_emu: int, pt: float, breaks: str | None = None) -> list[str]:
    """1 段落を置くときの行。「。」「、」の後では改行する。その 1 つ分が枠の幅（1.04 倍の見込みをしない幅）に入れば折らない
    （呼ぶ側が自分の測りで折った行を崩さない。見積もり est_lines は 1.04 倍で数えるので、置いた行の数は見積もりを超えない）。"""
    per = _per(width_emu, pt)
    out = []
    for part in LB.sentence_parts(seg, LB.BREAK_ALWAYS if breaks is None else breaks):
        out += [part] if text_width_em(part.rstrip()) <= per * 1.04 else wrap_lines(part, width_emu, pt, breaks)
    return out


def _put_runs(p, text, width_emu, pt, bold=False, color=INK, wrap=True, strict=True, breaks=None):
    """段落 p に文を入れる。折り目（文節の区切り）は改行（<a:br/>）で固定する。返す: 入れた run の一覧。
    strict=False: 枠の幅に入る行は折らない（呼ぶ側が自分の測りで行に分けて渡した文。doc_map の箱の名前など）。"""
    segs = []
    # 1 行に 2 字も入らない細い枠（縦に 1 字ずつ並べる「畳んだ列の名前」など）は、折り目を PowerPoint に任せる
    wrap = wrap and width_emu and width_emu > 0 and _per(width_emu, pt) >= 2.0
    for seg in str(text).split("\v"):
        segs += (_place_lines(seg, width_emu, pt, breaks) if not strict else wrap_lines(seg, width_emu, pt, breaks)) if wrap else [seg]
    runs = []
    for k, seg in enumerate(segs):
        if k:
            p.add_line_break()
        r = p.add_run()
        r.text = seg
        _font(r, pt, bold, color)
        runs.append(r)
    return runs


BULLET_CHAR = "・"   # 様式の本文の枠の箇条書きと同じ印（_master_text_styles の buChar）


def bullet_indent(pt) -> int:
    """箇条書きの字下げ（印の分。EMU）。折る幅と高さの見積もりは、この分を引く。"""
    return int(Pt(pt * 1.2))


def _bullet(p, pt):
    """段落を PowerPoint の箇条書きにする（オーナー指摘 131:「・はパワポの箇条書きを使用してほしい」）。折った行も印の右にそろう。"""
    pPr = p._p.get_or_add_pPr()
    pPr.set("marL", str(bullet_indent(pt)))
    pPr.set("indent", str(-bullet_indent(pt)))
    for el in [c for c in pPr if c.tag in (qn("a:buNone"), qn("a:buAutoNum"), qn("a:buChar"), qn("a:buFont"))]:
        pPr.remove(el)
    etree.SubElement(pPr, qn("a:buFont")).set("typeface", FONT)
    etree.SubElement(pPr, qn("a:buChar")).set("char", BULLET_CHAR)


def _put_rich(p, parts, width_emu, wrap=True):
    """段落 p に、大きさ・太さ・色の違う文の並び parts=[(文, pt, 太字, 色)] を入れる。折り目は全体の文で決める（_put_runs と同じ）。"""
    full = "".join(str(t) for t, *_ in parts)
    pt0 = max((pt for _, pt, *_ in parts), default=SIZES["body"])
    lines = []
    for seg in full.split("\v"):
        lines += wrap_lines(seg, width_emu, pt0) if wrap else [seg]
    # 行ごとに、元の文の範囲を求める（行の端の空白は折るときに落ちる）
    spans, i = [], 0
    for ln in lines:
        while i < len(full) and full[i] in " \v" and not full.startswith(ln, i):
            i += 1
        j = full.find(ln, i) if ln else i
        j = i if j < 0 else j
        spans.append((j, j + len(ln)))
        i = j + len(ln)
    bounds, k = [], 0
    for t, *_ in parts:
        bounds.append((k, k + len(str(t))))
        k += len(str(t))
    runs = []
    for n_, (a, b) in enumerate(spans):
        if n_:
            p.add_line_break()
        for (pa, pb), (t, pt, bold, color) in zip(bounds, parts):
            lo, hi = max(a, pa), min(b, pb)
            if lo < hi:
                r = p.add_run()
                r.text = full[lo:hi]
                _font(r, pt, bold, color)
                runs.append(r)
    return runs


def cap_w(pt, n=None) -> int:
    """1 行が n 字（全角。既定は本文の上限 LB.BODY_MAX）に収まる枠の幅（EMU。左右の余白を含む）。"""
    return int(Pt(pt) * (n or LB.BODY_MAX) * 1.04 + Inches(0.08))


def col_ws(w, widths, pt=None) -> list[int]:
    """表の列の幅（EMU）。比で分けたうえで、1 行が LB.CELL_MAX 字を超える列は細くし、余りはほかの列へ回す（オーナー指摘 115）。
    回しきれない余りは表を細くする（表の幅は列の幅の和）。表の見積もり（table_height・row_height）も同じ幅で測る。"""
    pt = pt or SIZES["table"]
    tot = sum(widths) or 1
    ws = [int(w * k / tot) for k in widths]
    ws[-1] = int(w) - sum(ws[:-1])
    cap = int(Pt(pt) * LB.CELL_MAX * 1.04) + Inches(0.14)
    extra = sum(max(0, x - cap) for x in ws)
    ws = [min(x, cap) for x in ws]
    for _ in range(3):   # 余りを、上限に届いていない列へ幅の比で回す
        room = [cap - x for x in ws]
        free = sum(ws[j] for j in range(len(ws)) if room[j] > 0)
        if extra <= 0 or free <= 0:
            break
        give = [min(room[j], int(extra * ws[j] / free)) if room[j] > 0 else 0 for j in range(len(ws))]
        ws = [x + g for x, g in zip(ws, give)]
        extra -= sum(give)
    return ws


def label_w(text, pt) -> int:
    """1 行で収まる札の幅（余白と字の幅のぶれを見込む）。"""
    return int(Inches(0.2) + Pt(pt) * text_width_em(text) * 1.12)


def text_h(text, width_emu, pt, pad=None, breaks=None) -> int:
    """全文が収まる高さ（EMU）。字は縮めず「…」で切らず、箱の高さで受ける。"""
    pad = Inches(0.14) if pad is None else pad
    return int(Pt(pt * 1.3) * est_lines(text, max(int(width_emu), Inches(0.3)), pt, breaks) + pad)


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


def textbox(slide, x, y, w, h, text, pt=SIZES["body"], bold=False, color=INK, align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, name=None, indent=0, breaks=None):
    tb = slide.shapes.add_textbox(int(x), int(y), int(w), int(h))
    if name:
        tb.name = name
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = Inches(0.02)
    tf.vertical_anchor = anchor
    lines = text if isinstance(text, list) else str(text).split("\n")
    inner = int(w) - 2 * Inches(0.04) - int(indent)   # indent: 箇条書きの字下げの分
    strict = len(lines) == 1   # 行に分けて渡された文は、呼ぶ側の折り目を崩さない
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        _put_runs(p, ln, inner, pt, bold if i == 0 or not isinstance(text, list) else False, color, strict=strict, breaks=breaks)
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
    inner = int(w) - int(l_) - int(r_)
    if shape in _TEXT_AREA:   # 形の中で字の入る所（ひし形は幅の半分など）。余白は形の字の入る所の内側に取られる
        inner = int(w * _TEXT_AREA[shape]) - int(l_) - int(r_)
    strict = len(lines) == 1   # 行に分けて渡された文（doc_map の箱の名前など）は、呼ぶ側の折り目を崩さない
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        p.alignment = align
        if isinstance(ln, dict):  # {"t": 文字, "pt", "bold", "muted"}: 行ごとに大きさ・太さ・色を変える（名前が主・ID が従）
            _put_runs(p, ln["t"], inner, ln.get("pt", pt), ln.get("bold", bold and i == 0), MUTED if ln.get("muted") else color, strict=strict)
            continue
        # ID だけの行（体制図の「SH-07」など）は灰色の従の行にする。名前の行が主
        _put_runs(p, ln, inner, pt, bold and i == 0 and not (i and ID_ONLY.match(str(ln))), MUTED if (i and ID_ONLY.match(str(ln))) else color,
                  strict=strict)
    return s


_TEXT_AREA = {MSO_SHAPE.DIAMOND: 0.5, MSO_SHAPE.OVAL: 0.7, MSO_SHAPE.FLOWCHART_PREDEFINED_PROCESS: 0.75,
              MSO_SHAPE.FLOWCHART_DIRECT_ACCESS_STORAGE: 0.67}   # 形の幅のうち字の入る所の割合（OOXML の形の定義の字の枠）


def line_text(ln):
    return str(ln["t"]) if isinstance(ln, dict) else str(ln)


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
    if arrow in ("head", "both"):   # 始まりの側の矢じり（両向きの線。headEnd は tailEnd より前に置く決まり）
        etree.SubElement(ln, qn("a:headEnd")).set("type", "triangle")
    if arrow and arrow != "head":
        etree.SubElement(ln, qn("a:tailEnd")).set("type", "triangle")


def _arrow_at(arrow, first, last):
    """何本かの直線に分けた線の、i 本目の矢じり。arrow="both" は最初の線の始まりと最後の線の終わりの両方。"""
    if arrow == "both":
        return "both" if first and last else "head" if first else True if last else False
    return arrow and last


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


def route(slide, a, b, a_side, b_side, arrow=True, dash=False, name="線", via=None, pts=None):
    """2 つの図形を結ぶ。

    PowerPoint は折れ線のコネクタ（bentConnector）を、つないだ辺の向きと回転・反転・調整値から描き直すので、
    python-pptx の作る折れ線は向きが合わない所で端に余計な線が出る（PowerPoint で確かめた）。
    そこで、右 → 左で前へ進む線だけを 1 本の折れ線（向きが合う形）にし、それ以外は直線のコネクタを
    縦・横に組み合わせる。最初の線の始まりと最後の線の終わりは図形に貼る（途中の継ぎ目は貼れない）。
    pts: 通る点を決めて渡すとき（重なりを避けてずらした線）。直線を組み合わせて描き、端が辺の中央でなければ図形に貼らない
    （貼ると端が中央へ動いて斜めになる）。
    """
    p, q = _site(a, a_side), _site(b, b_side)
    if pts is not None:
        def at(u, v):
            return abs(u[0] - v[0]) < 100 and abs(u[1] - v[1]) < 100
        n = len(pts) - 1
        return [_seg(slide, pts[i], pts[i + 1], (a, a_side) if i == 0 and at(pts[0], p) else None,
                     (b, b_side) if i == n - 1 and at(pts[-1], q) else None,
                     arrow=_arrow_at(arrow, i == 0, i == n - 1), dash=dash, name=name + (f"（{i + 1}/{n}）" if n > 1 else "")) for i in range(n)]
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
    if a_side == "bottom" and b_side == "left" and q[0] < p[0]:   # 戻る線を行き先の左の辺へ: 下を通って行き先の左の外から入る
        my = via if via is not None else max(p[1], q[1]) + Inches(0.2)
        mx = q[0] - BACK_LEFT
        pts += [(p[0], my), (mx, my), (mx, q[1])]
    elif a_side in ("bottom", "top") and b_side in ("bottom", "top"):
        if a_side == b_side:  # 下 → 下・上 → 上（戻る線の U の字）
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
                        arrow=_arrow_at(arrow, first, last), dash=dash, name=f"{name}（{i + 1}/{len(pts) - 1}）"))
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


TCO_UNIT = "（単位：千円・税抜）"   # 金額だけの表は、単位を右上に 1 回書く


def unit_tag(slide, right_of, text):
    """表の右上の単位。札（right_of）のすぐ左に右寄せで置く。冒頭の文の枠と高さが重なるときは、文の枠を手前までに詰める。"""
    w = label_w(text, SIZES["note"]) + Inches(0.1)
    x = right_of.left - Inches(0.1) - w
    lead = next((x_ for x_ in slide.shapes if x_.name == "冒頭の文"), None)
    if lead is not None and right_of.top < lead.top + lead.height and right_of.top + right_of.height > lead.top:
        lead.width = int(x - Inches(0.1) - lead.left)
    return textbox(slide, x, right_of.top, w, right_of.height, text, pt=SIZES["note"], color=MUTED, align=PP_ALIGN.RIGHT,
                   anchor=MSO_ANCHOR.MIDDLE, name="単位")


def draft_tag(slide, y):
    """「仮（数字は案）」の札を右に置く。冒頭の文の枠と高さが重なるときは、文の枠の幅を札の手前までに詰める
    （詰めて行が増え、文が枠からあふれるなら崩れの検査で拾う）。返す: 札。"""
    x = W - MARGIN - Inches(1.6)
    lead = next((x_ for x_ in slide.shapes if x_.name == "冒頭の文"), None)
    if lead is not None and y < lead.top + lead.height and y + Inches(0.26) > lead.top:
        lead.width = int(x - Inches(0.1) - lead.left)
    return tag(slide, x, y, "仮（数字は案）", dash=False)


# ---------------------------------------------------------------- 図形の一覧 → 描く
SHAPE_OF = {"rect": MSO_SHAPE.RECTANGLE, "diamond": MSO_SHAPE.DIAMOND, "document": MSO_SHAPE.FLOWCHART_DOCUMENT,
            "multidocument": MSO_SHAPE.FLOWCHART_MULTIDOCUMENT, "external": MSO_SHAPE.FLOWCHART_PREDEFINED_PROCESS,
            "terminator": MSO_SHAPE.FLOWCHART_TERMINATOR, "can": MSO_SHAPE.CAN, "hcan": MSO_SHAPE.FLOWCHART_DIRECT_ACCESS_STORAGE,
            "oval": MSO_SHAPE.OVAL, "round2": MSO_SHAPE.ROUND_2_SAME_RECTANGLE, "manual": MSO_SHAPE.FLOWCHART_MANUAL_OPERATION,
            "display": MSO_SHAPE.FLOWCHART_DISPLAY, "gear": MSO_SHAPE.GEAR_6, "card": MSO_SHAPE.FLOWCHART_CARD,
            "tape": MSO_SHAPE.FLOWCHART_PUNCHED_TAPE, "arc": MSO_SHAPE.BLOCK_ARC, "or": MSO_SHAPE.FLOWCHART_OR,
            "offpage": MSO_SHAPE.FLOWCHART_OFFPAGE_CONNECTOR, "chevron": MSO_SHAPE.CHEVRON, "pentagon": MSO_SHAPE.PENTAGON,
            "round": MSO_SHAPE.ROUNDED_RECTANGLE, "triangle": MSO_SHAPE.ISOSCELES_TRIANGLE, "cross": MSO_SHAPE.CROSS,
            "cube": MSO_SHAPE.CUBE, "teardrop": MSO_SHAPE.TEAR}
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
    "scope": dict(fill=None, line=INK, dash=True, bold=False, line_w=1.75),       # 業務全体図の範囲の破線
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
    elif kind == "office":          # 拠点（業務全体図。HTML の diagrams.glyph と同じ名前）: 窓のある建物
        add("rect", "icon_line", 0.2, 0.0, 0.6, 1.0)
        for dy in (0.18, 0.48):
            add("rect", "icon_fill", 0.33, dy, 0.12, 0.14)
            add("rect", "icon_fill", 0.55, dy, 0.12, 0.14)
    elif kind == "store":           # 日よけのある店
        add("rect", "icon_fill", 0.0, 0.08, 1.0, 0.24)
        add("rect", "icon_line", 0.1, 0.32, 0.8, 0.68)
        add("rect", "icon_fill", 0.4, 0.6, 0.2, 0.4)
    elif kind == "warehouse":       # 三角屋根と大きな戸
        add("triangle", "icon_line", 0.0, 0.0, 1.0, 0.4)
        add("rect", "icon_line", 0.08, 0.4, 0.84, 0.6)
        add("rect", "icon_fill", 0.3, 0.56, 0.4, 0.44)
    elif kind == "hospital":        # 十字のある建物
        add("rect", "icon_line", 0.08, 0.08, 0.84, 0.92)
        add("cross", "icon_fill", 0.2, 0.22, 0.6, 0.6, adj=[0.37])
    elif kind == "factory":         # 煙突と屋根
        add("rect", "icon_fill", 0.74, 0.0, 0.16, 0.5)
        add("triangle", "icon_line", 0.0, 0.3, 0.36, 0.22)
        add("triangle", "icon_line", 0.36, 0.3, 0.36, 0.22)
        add("rect", "icon_line", 0.0, 0.52, 1.0, 0.48)
    elif kind == "place":
        add("teardrop", "icon_line", 0.15, 0.05, 0.7, 0.7, adj=[1.0])
    elif kind == "data":
        add("can", "icon_line", 0.15, 0.05, 0.7, 0.9)
    elif kind == "goods":
        add("cube", "icon_line", 0.05, 0.05, 0.9, 0.9)
    return out


def _text_area(kind, w, h):
    """形ごとの、文字を置ける幅と高さ（概算）。"""
    # 幅: 形の字の入る所（box の _TEXT_AREA と同じ割合）から、elem_items が付ける左右の余白を引く（box が折る幅と同じ）
    if kind == "diamond":
        return int(w * 0.5) - Inches(0.1), int(h * 0.5)
    if kind in ("db", "storage"):
        return w - Inches(0.12), int(h * (0.68 if kind == "db" else 0.86))
    if kind == "queue":
        return int(w * 0.67) - Inches(0.06), h - Inches(0.06)
    if kind == "external":
        return int(w * 0.75) - 2 * int(w * 0.12), h - Inches(0.06)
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


def count_of(n: int, noun: str) -> str:
    """題に書く数え方。「つ」は 9 までしか使えないので、10 からは「14 の業務」の形にする。"""
    return f"{n} つの{noun}" if n <= 9 else f"{n} の{noun}"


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
            items += icon_items(kind, cx + Inches(0.03), cy + Inches(0.02), min(sw, rowh - Inches(0.04)), f"凡例:{kind}")   # アイコンも行の中に
        elif how == "elem":
            items += [dict(it, id=f"凡例:{kind}:{it['id']}", role="凡例") for it in
                      elem_items(kind, f"凡例:{kind}", cx, cy + Inches(0.03), sw, rowh - Inches(0.06), "", role="凡例", icons=())   # 形は行の中に収める
                      if it["type"] == "node"]
        elif how == "icon":
            items += icon_items(kind, cx, cy + Inches(0.02), min(sw, rowh - Inches(0.04)), f"凡例:{kind}")
        elif how == "rule":   # 矢じりの無い線（kind: solid・dash）
            items.append({"type": "rule", "x1": cx, "y1": cy + rowh // 2, "x2": cx + sw, "y2": cy + rowh // 2, "dash": kind == "dash",
                          "color": "muted", "w": 1.25, "name": f"凡例:{label}"})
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
                    color={"muted": MUTED, "ai": AI, "ink": INK, "paper": PAPER}[it.get("color", "muted")],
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
                  arrow=it.get("arrow", True), dash=it.get("dash", False), name=it.get("name") or f"線:{it['from']}→{it['to']}", via=it.get("via"),
                  pts=it.get("pts"))
            if it.get("label"):
                a, b = shapes[it["from"]], shapes[it["to"]]
                mx = it.get("label_x") or (a.left + a.width + b.left) // 2   # label_x: 札の中心の横の位置（枠の線をまたがせないとき）
                lw, lh = label_w(it["label"], SIZES["note"]), Inches(0.28)
                if it.get("label_max") and lw > it["label_max"]:
                    lw = it["label_max"]
                    lh = text_h(it["label"], lw, SIZES["note"], pad=Inches(0.04))
                my = min(a.top + a.height // 2, b.top + b.height // 2)
                textbox(slide, mx - lw // 2, my - Inches(0.04) - lh, lw, lh, it["label"], pt=SIZES["note"], color=MUTED, align=PP_ALIGN.CENTER, name="線の名前")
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
    humanize_deck(prs)
    _fix_props(prs, "GrowthNow スライドの様式（素案）")
    path.parent.mkdir(parents=True, exist_ok=True)
    prs.save(path)
    return path


def _fix_props(prs, title):
    cp = prs.core_properties
    cp.title = title
    cp.author = cp.last_modified_by = ""   # 発注元が読むファイルに道具の名前を残さない
    fixed = datetime.datetime(2026, 12, 19, 0, 0, 0)
    cp.created = cp.modified = fixed
    cp.revision = 1


def layout(prs, name):
    for lay in prs.slide_layouts:
        if lay.name == name:
            return lay
    raise KeyError(name)


# ---------------------------------------------------------------- スライドを作る土台
NOTE_HEADS = ("凡例: ", "未確認: ", "注: ")


def note_line(note: str) -> str:
    """下の帯の注記の 1 行。図の見方は「凡例: 」、本当に確かめていないことだけ「未確認: 」を文の頭に書く。どちらも無ければ「注: 」。"""
    return note if note.startswith(NOTE_HEADS) else "注: " + note


class Deck:
    """スライドの土台。目次の項目（章 → 節 → 項）を持ち、本文の枚の題の上に、その枚が属する一番深い項目を見出しとして出す。

    目次の項目の番号: 章「1.」・節「1-1」・項「1-1-1」（HTML の左の目次と同じ形）。見出しは目次の項目と同じ文字（検査で突き合わせる）。
    冒頭の文（lead）: 対応表の節の lead。節の全部の枚で、題の下に 2〜4 文を出し、図・表はその下から置く。"""

    def __init__(self, prs, doc_id, doc_title):
        self.prs = prs
        self.doc_id = doc_id
        self.doc_title = doc_title
        self.slides = []      # {slide, covers, layout}
        self.chapter = 0
        self.appendix = []    # 付録に回す詳細の表（題, 見出し, 行, 幅, 寄せ[, 受け持つ記載事項]）
        self.mapping = {}     # 対応表の中身（付録の置き場所の表が他の枚の covers を見る）
        self.toc = []         # 目次の項目 {lv, no, name, slide（最初の枚の番号。0 始まり）}
        self.path = [None, None, None]   # いまの章・節・項
        self.front = True     # 目次より前の枚（この文書について・位置づけ・改版履歴）は見出しを出さない
        self.lead = None      # いまの節の冒頭の文
        self.warns = []       # 作れたが、人に知らせる事（{kind, text}。画面の写しを載せられなかった手順など）
        self.shot_refs = []   # 載せた画面の写しの番号（次に作る時に、置き場から消えていないかを見る）

    # ------------------------------------------------------------ 目次の項目
    @staticmethod
    def toc_text(e) -> str:
        return f"{e['no']} {e['name']}"

    def section(self, name):
        """節（目次の 2 段目）に入る。直前の節と同じ名前なら同じ項目のまま（表が続く枚など）。章の前なら章として扱う。"""
        if not name:
            return
        if self.path[0] is None:
            self.chapter += 1
            e = {"lv": 1, "no": f"{self.chapter}.", "name": name, "slide": None}
            self.toc.append(e)
            self.path = [e, None, None]
            return
        if self.path[1] is not None and self.path[1]["name"] == name:
            self.path[2] = None
            return
        e = {"lv": 2, "no": None, "name": name, "slide": None, "parent": self.path[0]}   # 番号は最初の枚を作るときに振る（枚の無い節で番号が飛ばないように）
        self.toc.append(e)
        self.path = [self.path[0], e, None]

    def sub(self, name):
        """項（目次の 3 段目。業務フローの業務ごと・状態の遷移の対象ごと）に入る。節が無ければ節にする。"""
        if not name:
            return
        if self.path[1] is None:
            self.section(name)
            return
        e = {"lv": 3, "no": None, "name": name, "slide": None, "parent": self.path[1]}
        self.toc.append(e)
        self.path[2] = e

    def _number(self, e):
        if e.get("no") is None:
            par = e["parent"]
            self._number(par)
            k = sum(1 for x in self.toc if x["lv"] == e["lv"] and x.get("parent") is par and x.get("no") is not None) + 1
            e["no"] = f"{par['no'].rstrip('.')}-{k}"

    def here(self):
        return next((e for e in reversed(self.path) if e is not None), None)

    # ------------------------------------------------------------ 枚
    def add(self, lay_name, title=None, covers=None, detail=None, note=None, source=None):
        s = self.prs.slides.add_slide(layout(self.prs, lay_name))
        if title is not None and s.shapes.title is not None:
            s.shapes.title.text = title
            pt = {"表紙": 34, "章扉": 30}.get(lay_name, SIZES["title"])
            title_w = W - 2 * MARGIN - Inches(0.2)
            if lay_name not in ("表紙", "章扉"):
                per = (W - 2 * MARGIN) / Pt(1)
                if text_width_em(title) * SIZES["title"] > per * 0.97 or LB.zen(title) > LB.TITLE_MAX:
                    pt = 18  # 1 行に入らない・1 行が長すぎる題は 18pt の 2 行まで。切らない（3 行になる題は検査で拾う）
                    title_w = min(title_w, cap_w(18, LB.TITLE_MAX))
            if lay_name in ("表紙", "章扉"):
                for p in s.shapes.title.text_frame.paragraphs:
                    for r in p.runs:
                        _font(r, pt, True)
            else:   # 2 行になる題は文節の区切りで折る（オーナー指摘 115）
                p0 = s.shapes.title.text_frame.paragraphs[0]
                for r in list(p0.runs):
                    p0._p.remove(r._r)
                _put_runs(p0, title, title_w, pt, True, breaks="")   # 題は「。」「、」で必ず改行する決まりの外（3 行になる）
        self.slides.append({"slide": s, "covers": list(covers or []), "layout": lay_name, "title": title})
        if lay_name not in ("表紙", "章扉", "目次"):
            self._band(s, detail, note, source)
            if not self.front:
                e = self.here()
                if e is not None:
                    for up in self.path:
                        if up is not None and up["slide"] is None:
                            up["slide"] = len(self.prs.slides) - 1
                            self._number(up)
                    textbox(s, MARGIN, HEAD_TOP, W - 2 * MARGIN - Inches(1.8), HEAD_H_, self.toc_text(e), pt=SIZES["note"], color=AI, name="見出し")
            if self.lead:
                lt, lh = self.lead
                textbox(s, MARGIN, lt, getattr(self, "lead_w", LEAD_W), lh, self.lead_text, pt=LEAD_PT, color=INK, name="冒頭の文")
        return s

    def _band(self, s, detail, note, source):
        parts = []
        if detail:
            parts.append("詳細: " + detail_text(detail))
        # 出典（原本の YAML の名前）は人が読む面に出さない（オーナー方針 2026-12-19）。対応表の source_label は読むだけ
        if note:
            parts.append(note_line(note))
        if parts:
            # 1 行が長くならないように（オーナー指摘 115）: 詳細は左、未確認は右の半分ずつに置く。帯は 2 行の高さで、どちらも 2 行に入るとき。
            # 1 つだけなら 1 行 LB.BODY_MAX 字までの幅。入らなければ前と同じく全幅に 1 つでつなぐ
            full, npt, bh = W - 2 * MARGIN, SIZES["note"], Inches(0.46)
            half = (full - Inches(0.3)) // 2
            # 下の帯は 2 行分しか無いので、「。」「、」の後で必ず改行する決まりの外（breaks=""）
            if len(parts) == 2 and all(est_lines(x, half - Inches(0.08), npt, "") <= 2 for x in parts):
                for k, x in enumerate(parts):
                    textbox(s, MARGIN + k * (half + Inches(0.3)), NOTE_TOP, half, bh, x, pt=npt, color=MUTED, name="詳細と注記", breaks="")
            elif len(parts) == 1 and est_lines(parts[0], min(full, cap_w(npt)) - Inches(0.08), npt, "") <= 2:
                textbox(s, MARGIN, NOTE_TOP, min(full, cap_w(npt)), bh, parts[0], pt=npt, color=MUTED, name="詳細と注記", breaks="")
            else:
                textbox(s, MARGIN, NOTE_TOP, full, bh, "　｜　".join(parts), pt=npt, color=MUTED, name="詳細と注記", breaks="")

    def chapter_slide(self, title, lead="", no=None):
        """no: 章の番号を指定する（サブシステムごとに分けた版が前に足す章は 0。後ろの章の番号を分けない版とそろえる）。"""
        self.chapter = int(no) if no is not None else self.chapter + 1
        e = {"lv": 1, "no": f"{self.chapter}.", "name": title, "slide": len(self.prs.slides)}
        self.toc.append(e)
        self.path = [e, None, None]
        keep, self.lead = self.lead, None
        s = self.add("章扉", title)
        self.lead = keep
        if lead:
            ph = s.placeholders[1]
            ph.text_frame.text = ""
            # 文節の区切りで折る（オーナー指摘 115）。枠の左右の余白（既定 0.1in ずつ）の内側、1 行 LB.BODY_MAX 字まで
            _put_runs(ph.text_frame.paragraphs[0], LB.end_maru(lead), min(int(ph.width) - Inches(0.2), cap_w(14) - Inches(0.08)), 14, False, MUTED)
        else:
            s.placeholders[1]._element.getparent().remove(s.placeholders[1]._element)
        textbox(s, Inches(0.6), Inches(2.25), Inches(2.45), Inches(1.9), f"{self.chapter:d}", pt=SIZES["chapter"], bold=True, color=AI, align=PP_ALIGN.RIGHT, name="章の番号")
        e["chapter_slide"] = s
        return s

    def finish(self):
        n = len(self.prs.slides)
        for i, s in enumerate(self.prs.slides, 1):
            if s.slide_layout.name == "表紙":
                continue
            textbox(s, MARGIN, FOOT_TOP, Inches(9), Inches(0.3), f"{self.doc_id}　{self.doc_title}", pt=SIZES["foot"], color=MUTED, name="フッタ")
            textbox(s, W - MARGIN - Inches(1.6), FOOT_TOP, Inches(1.6), Inches(0.3), f"{i} / {n}", pt=SIZES["foot"], color=MUTED, align=PP_ALIGN.RIGHT, name="ページ")


LEAD_PT = max(MIN_PT, SIZES["body"] - 2)   # 冒頭の文の字（本文より一回り小さく、図・表の字より大きい）
LEAD_W = min(W - 2 * MARGIN, cap_w(LEAD_PT, LB.LEAD_MAX))   # 冒頭の文の枠の幅: 1 行 LB.LEAD_MAX 字まで（オーナー指摘 115: 1 行が長すぎない）


def lead_box(text, wide=False) -> int:
    """冒頭の文の高さ（EMU）。幅は枠の内側（左右の余白を引く。検査と同じ幅で行数を見積もる）。wide: 本文の幅いっぱい。"""
    return text_h(text, (W - 2 * MARGIN if wide else LEAD_W) - Inches(0.08), LEAD_PT, pad=Inches(0.1))


class with_lead:
    """節の冒頭の文を出す間、本文の上端（BODY_TOP）を文の高さだけ下げる。描く関数は BODY_TOP から置くので、文と重ならない。"""

    def __init__(self, deck, text, wide=False):
        """wide: 冒頭の文を本文の幅いっぱいに置く（位置づけの枚だけ。文を細くすると関連の図が詰まり、箱の名前があふれる）。"""
        self.deck, self.text, self.wide = deck, (str(text).strip() if text else ""), wide

    def __enter__(self):
        global BODY_TOP
        self.keep = BODY_TOP
        if self.text:
            h = lead_box(self.text, self.wide)
            self.deck.lead = (BODY_TOP, h)
            self.deck.lead_w = W - 2 * MARGIN if self.wide else LEAD_W
            self.deck.lead_text = self.text
            BODY_TOP = BODY_TOP + h + LEAD_GAP
        return self

    def __exit__(self, *a):
        global BODY_TOP
        BODY_TOP = self.keep
        self.deck.lead = None
        self.deck.lead_w = LEAD_W
        return False


def lead_room(x):
    """冒頭の文の枠に入る (行の数, 幅, 字の大きさ)。slide_points.py が使う。"""
    pt = next(r.font.size for p in x.text_frame.paragraphs for r in p.runs) / Pt(1)
    return int(x.height / Pt(pt * 1.3)), int(x.width), pt


def lead_fits(text, room) -> bool:
    return est_lines(LB.end_maru(text), room[1] - Inches(0.08), room[2]) <= room[0]


def put_lead(slide, old, text):
    """冒頭の文を、同じ枠・同じ字の大きさで差し替える（文が空なら消す）。下の表と図は動かさない。"""
    if text:
        font = next(r.font for p in old.text_frame.paragraphs for r in p.runs)
        new = textbox(slide, old.left, old.top, old.width, old.height, text, pt=font.size / Pt(1), color=INK, name="冒頭の文")
        old._element.addprevious(new._element)   # 読み上げの順（図形の並び）を保つ
    old._element.getparent().remove(old._element)


def points_docs(mapping_path, variant=None) -> list[str]:
    """要点の文を読む文書の ID。サブシステムごとに分けた版は、自分の文の後に、もとの文書の文も使う。"""
    own = yaml.safe_load(pathlib.Path(mapping_path).read_text(encoding="utf-8"))["document"]["id"]
    return list(dict.fromkeys([str(((variant or {}).get("doc") or {}).get("id") or own), own]))


def below_lead(ph):
    """冒頭の文がある枚: 様式の枠（本文・2 段の左右）を文の下（BODY_TOP）から始める。下端は様式のまま。"""
    if ph.top is not None and ph.top < BODY_TOP:
        l_, w_, b_ = ph.left, ph.width, ph.top + ph.height
        ph.left, ph.top, ph.width, ph.height = l_, BODY_TOP, w_, max(int(b_ - BODY_TOP), Inches(1))


def body_text(slide, lines, pt=SIZES["body"]):
    ph = slide.placeholders[1]
    below_lead(ph)
    tf = ph.text_frame
    tf.clear()
    for i, ln in enumerate(lines):
        p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
        lvl = 0
        if isinstance(ln, (tuple, list)):
            lvl, ln = ln
        p.level = lvl
        # 本文の枠の内側（左右の余白 0.1in と、箇条書きの字下げ 0.35in を見込む）
        p_ = pt if lvl == 0 else pt - 2   # 1 行 LB.BODY_MAX 字まで（オーナー指摘 115）
        _put_runs(p, LB.end_maru(human(ln)), min(int(ph.width) - Inches(0.2) - Inches(0.35) * (lvl + 1), cap_w(p_) - Inches(0.08)), p_)


# ---------------------------------------------------------------- 表（標準・分割・マトリクス・比較）
NUM = re.compile(r"^-?\d+(\.\d+)?$")


def human(t: str) -> str:
    """人が読む面に出す文: 人の ID は呼び名、原本の YAML の名前は記録の名前（配置の前に通して、長さの変わる分も高さに入れる）。
    文の中の ID は people.Names.prose で日本語に（名前のある ID は名前に、問合せ・RFP・未決などの参照の ID は消す）。
    ID だけの値（ID の列・根拠の列）はそのまま（人は呼び名）。"""
    t = REV.gate_words(str(t))
    if ID_ONLY.match(t):
        return PEOPLE.humanize(t) if SH_RE.search(t) else t
    if hasattr(PEOPLE, "prose"):
        t = PEOPLE.prose(t)
    # people の索引に名前の無い ID（非機能の NF 等）は、この生成器の索引（requirement も名前に使う）で言い換える
    t = PPL.put_names(t, PROSE_ID, lambda m_: (NAMES[m_.group(0)][0], True) if m_.group(0) in NAMES and not SH_RE.fullmatch(m_.group(0))
                         else (m_.group(0), False))
    if SH_RE.search(t):
        t = PEOPLE.humanize(t)
    if YAML_RE.search(t):
        t = yaml_word(t)
    return t


def fmt_cell(v, kind=None):
    if v is None or v == "" or v == []:
        return "—"
    if isinstance(v, list):
        if all(isinstance(x, str) and PEOPLE.is_person(x) for x in v):
            return "、".join(PEOPLE.names(v))
        return human("・".join(str(x.get("name") or x.get("id") or x) if isinstance(x, dict) else str(x) for x in v))
    if isinstance(v, bool):
        return "○" if v else ""
    if isinstance(v, (int, float)) or (isinstance(v, str) and NUM.match(v)):
        x = float(v)
        if kind == "money":
            return f"{x:,.0f}"
        return f"{int(x):,}" if x == int(x) else f"{x:,.2f}".rstrip("0").rstrip(".")
    return human(v)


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
    lines = max(est_lines(LB.maru_if_sentence(v), max(wj - Inches(0.14), Inches(0.3)), pt) for v, wj in zip(row, ws))
    return Emu(int(Pt(pt * 1.3) * lines + Inches(0.12)))


HEAD_H = Inches(0.36)
# PowerPoint は表の行を字に合わせて伸ばし、ファイルに書いた高さより 1 割ほど高くなる（本物の PowerPoint で測った: 最大 1.094 倍）。
# 表を枚に分ける判定は、見積もりにこの倍率を掛け、下の帯との間に余白を取る。office の確かめで重なれば倍率を上げて作り直す
ROW_SCALE = 1.12
ROW_SCALE_BASE = ROW_SCALE
TABLE_ROOM = BODY_BOTTOM - Inches(0.1)  # 表の下端の限り（下の帯「詳細・出典・未確認」との間を空ける）
FIG_BOTTOM = TABLE_ROOM               # 図の下端の限り（表と同じ）。本物の PowerPoint は字が 1 割ほど広く、図の中の字の枠が伸びるので、下の帯との間を 0.16in 空ける


def table(slide, x, y, w, cols, rows, widths=None, align=None, pt=SIZES["table"], strong_rows=(), emph=None):
    """cols: 見出し（単位は見出しに書く）。align: 列ごとの 'l' 'r' 'c'。emph: {(行, 列)} は太字と下線（未決・仮）。
    文の升は「。」で終える（オーナー指摘 131。line_breaks.maru_if_sentence）。"""
    rows = [["未定" if str(c).strip() == "TBD" else LB.maru_if_sentence(human(c)) if isinstance(c, str) else c for c in r] for r in rows]
    widths = widths or [1] * len(cols)
    ws = col_ws(w, widths, pt)
    w = sum(ws)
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
            strong = i == 0 or (i - 1) in strong_rows
            lines = val.split("\n") if isinstance(val, str) else [val]
            if len(lines) > 1 and all(x.startswith("・") for x in lines):   # 箇条書きの升は項目ごとに段落を分ける（改行の検査が折り返しと取らない）
                paras = [p]
                for _ in lines[1:]:
                    paras.append(tf.add_paragraph())
                    paras[-1].alignment = p.alignment
                shown = lines
            else:   # 升の中の行の分けは段落の中の改行（字の大きさを保つ）
                paras, shown = [p], [val.replace("\n", "\v") if isinstance(val, str) else val]
            for q, text in zip(paras, shown):
                for r in _put_runs(q, text, ws[j] - Inches(0.14), pt, bold=strong or (i - 1, j) in emph, color=MUTED if val == "—" else INK):
                    if (i - 1, j) in emph:
                        r.font.underline = True
            c.fill.solid()
            c.fill.fore_color.rgb = AI_TINT if i == 0 else PAPER
            _cell_borders(c, top=AI if i == 0 else (INK if (i - 1) in strong_rows and (i - 2) not in strong_rows else None),
                          bottom=AI if i == 0 else RULE, w=HEAD_RULE_PT if i == 0 else ROW_RULE_PT)
    return gs


def table_height(rows, widths, w, pt=SIZES["table"]):
    ws = col_ws(w, widths, pt)
    return HEAD_H + sum(row_height(r, ws, pt) for r in rows)


def split_tall_row(row, ws, pt, avail) -> list[list]:
    """1 行だけで 1 枚に入らない行は、一番高い升を「。」の区切りで分けて続きの行にする（文ごとの改行で升が高くなる。131）。
    「。」の区切りで分けても入らないときは「、」の区切り、それでも入らないときは行の切れ目で分ける（文は変えない）。
    続きの行は 1 列目に「（続き）」を付け、ほかの短い升は繰り返し、長い升は空にする。"""
    if row_height(row, ws, pt) <= avail:
        return [row]
    lines = lambda v, k: est_lines(LB.maru_if_sentence(v), max(ws[k] - Inches(0.14), Inches(0.3)), pt)  # noqa: E731
    over = [k for k, v in enumerate(row) if isinstance(v, str) and row_height([v if i == k else "" for i in range(len(row))], ws, pt) > avail]
    if len(over) > 1:   # 1 枚に入らない升が 2 列以上: 列ごとに分けて、同じ順の行に並べる
        cut = {j: split_tall_row(["" if k in over and k != j else c for k, c in enumerate(row)], ws, pt, avail) for j in over}
        base = max(cut.values(), key=len)
        return [[(cut[k][i][k] if i < len(cut[k]) else "") if k in over else c for k, c in enumerate(r)] for i, r in enumerate(base)]
    j = max(range(len(row)), key=lambda k: lines(row[k], k) if isinstance(row[k], str) else 0)
    rest = [c if k == j or not isinstance(c, str) or lines(c, k) <= 3 else "" for k, c in enumerate(row)]
    if j and isinstance(rest[0], str) and rest[0]:
        rest[0] = f"{rest[0]}（続き）"
    tall = lambda t: row_height([t if k == j else c for k, c in enumerate(rest)], ws, pt) > avail  # noqa: E731
    width = max(ws[j] - Inches(0.14), Inches(0.3))
    parts = []
    for part in LB.sentence_parts(str(row[j]), "。\n"):   # 「。」の無い長い文は「、」で、それでも入らなければ行の切れ目で分ける
        for bit in LB.sentence_parts(part, "、") if tall(part) else [part]:
            parts += wrap_lines(bit, width, pt, breaks="") if tall(bit) else [bit]
    out, cur = [], ""
    for part in parts:
        base = rest if out else row
        if cur and row_height([cur + part if k == j else c for k, c in enumerate(base)], ws, pt) > avail:
            out.append([cur.rstrip() if k == j else c for k, c in enumerate(base)])
            cur = ""
        cur += part
    out.append([cur if k == j else c for k, c in enumerate(rest if out else row)])
    return out


# ---------------------------------------------------------------- 続きのある表の割り方（backlog 337）
MIN_ROWS = 3   # 切れ目の前後に残す行の下限。組版の孤立行・寡婦行の制御（CSS の orphans/widows の初期値は 2 行）を表の行に当て、2 行も読みにくいので 3 行
PAGE_NO = re.compile(r"（(?:続き )?\d+/\d+）")


def split_rows(hts, room, first=None, can_skip=False, least=MIN_ROWS, weights=None) -> list[int]:
    """行の高さの列を枚に割り、各枚の行の数を返す。room: 1 枚で行に使える高さ。first: 1 枚目で使える高さ。
    can_skip: 1 枚目は図・文の下から置く（下限の行が入らなければ置かず、次の枚の頭から始める。返る先頭が 0）。次の枚なら割らずに入る表は割らない。
    選び方: ① 下限に足りない行の数の合計が最も少ない ② 枚の数が最も少ない ③ 前の枚ほど多く詰める。1 行は高くても 1 枚に置く。
    weights: 1 つの単位が表の何行か（見出しの行と章の行をまとめて動かす塊など）。省くと 1 行ずつ。返すのは単位の数。"""
    n = len(hts)
    first = room if first is None else first
    if not n or sum(hts) <= first:
        return [n]
    if can_skip and sum(hts) <= room:
        return [0, n]
    acc, cnt = [0], [0]
    for h, w_ in zip(hts, weights or [1] * n):
        acc.append(acc[-1] + h)
        cnt.append(cnt[-1] + w_)
    short = lambda i, j: max(0, least - (cnt[j] - cnt[i]))  # noqa: E731
    best = {n: (0, 0, ())}   # 行 i から後ろを 2 枚目以降に置くときの (足りない行, 枚の数, 行の数の符号を返した列)

    def pick(i, cap):
        return [(short(i, j) + best[j][0], 1 + best[j][1], (i - j, *best[j][2]))
                for j in range(i + 1, n + 1) if j - i == 1 or acc[j] - acc[i] <= cap]

    for i in range(n - 1, 0, -1):
        best[i] = min(pick(i, room))
    cands = []
    for j in range(1, n + 1):
        if (acc[j] <= first and (cnt[j] >= least or j == n)) if can_skip else (j == 1 or acc[j] <= first):
            d = short(0, j) if j < n else 0
            cands.append((d + best[j][0], 1 + best[j][1], (-j, *best[j][2])))
    if can_skip:
        cands += [(d, p + 1, (0, *sizes)) for d, p, sizes in pick(0, room)]
    return [-k for k in min(cands)[2]]


def one_page_pt(rows, sizes, pt, room, width, widths_of) -> int:
    """割ると下限の行に足りない枚が出る表は、字を下げて（MIN_PT まで）1 枚に収まるならその大きさを返す。それ以外は pt のまま。
    sizes: pt で割ったときの各枚の行の数。widths_of(pt): その字の大きさの列の幅の比。"""
    body = [k for k in sizes if k]
    if len(body) < 2 or min(body) >= MIN_ROWS:
        return pt
    for p_ in range(int(pt) - 1, MIN_PT - 1, -1):
        ws = col_ws(width, widths_of(p_), p_)
        if sum(row_height(r, ws, p_) for r in rows) <= room:
            return p_
    return pt


def short_splits(prs) -> list[dict]:
    """続きのある表で、切れ目の前後が MIN_ROWS 行に足りず、割り方で直せる所を返す（{slide, before, after, title}）。
    続き: 続けて並ぶ 2 枚で、前の枚の最後の表と次の枚の最初の表の見出しの行が同じ、題も同じ（（n/N）を除く）か次の題が「の残り」。
    直せる: ① 足りない前の表が、次の枚の表より下（図・文の下）から始まる（次の枚の頭から始められる）
    ② 長い側の端の 1 行を足りない側へ移しても入り、長い側に MIN_ROWS 行が残る。行が高くて 1 枚に入らない所は返さない。"""
    pages = []
    for s in prs.slides:
        title = s.shapes.title.text if s.shapes.title is not None else ""
        tbs = sorted((sh for sh in s.shapes if sh.has_table), key=lambda sh: sh.top)
        pages.append((title, tbs))
    head = lambda t: [c.text for c in t.table.rows[0].cells]  # noqa: E731
    hts = lambda t: [r.height for r in t.table.rows]          # noqa: E731
    fits = lambda t, extra: (sum(hts(t)) + extra) * ROW_SCALE <= TABLE_ROOM - t.top  # noqa: E731
    out = []
    for i, ((t1, a), (t2, b)) in enumerate(zip(pages, pages[1:]), 1):
        if not a or not b or head(a[-1]) != head(b[0]) or not (PAGE_NO.sub("", t1) == PAGE_NO.sub("", t2) and PAGE_NO.search(t2) or "の残り" in t2):
            continue
        x, y = a[-1], b[0]
        n1, n2 = len(hts(x)) - 1, len(hts(y)) - 1
        low = n1 < MIN_ROWS and x.top > y.top + Inches(0.3)
        pull = n1 < MIN_ROWS and n2 > MIN_ROWS and fits(x, hts(y)[1])
        push = n2 < MIN_ROWS and n1 > MIN_ROWS and fits(y, hts(x)[-1])
        if low or pull or push:
            out.append({"slide": i, "before": n1, "after": n2, "title": t1})
    return out

def paged_table(deck, title, cols, rows, widths=None, align=None, covers_of=None, detail=None, note=None, source=None, pt=SIZES["table"], emph_of=None,
                width=None, strong_last=False, top_note=None, foot_note=None, cols_of=None, note_of=None):
    """長い表は自動で分ける。2 枚目からは題に「（続き n/N）」を付け、見出しの行を繰り返す。
    width: 表の幅（既定は本文の幅）。strong_last: 最後の行（合計の行）を太字にする。合計の行だけを次の枚に残さない。
    top_note: 1 枚目の表の上に置く文（前の枚の下に入らなかった注記を送る）。
    foot_note: 最後の枚の表の下に置く注記（行に分けて渡す）。入る高さが無ければ、表の行を付けて次の枚へ送る。
    cols_of・note_of: 枚の行を受けて、その枚の見出し・下の帯の注を返す（無ければ cols・note）。"""
    rows = [[human(c) if isinstance(c, str) else c for c in r] for r in rows]   # 文の列の ID は日本語に（ID だけの升はそのまま）
    widths = widths or [1] * len(cols)
    width = int(width or W - 2 * MARGIN)
    ws = col_ws(width, widths, pt)
    nw = min(width, cap_w(SIZES["note"]))
    nh = text_h(top_note, nw, SIZES["note"], pad=Inches(0.04)) if top_note else 0
    if top_note and "\n" in top_note:   # 行に分けて渡した文は、置くときの折り方（textbox）で高さを数える
        inner = nw - 2 * Inches(0.04)
        placed = [x for ln in top_note.split("\n") for x in _place_lines(ln, inner, SIZES["note"])]
        nh = text_h("\n".join(placed), inner, SIZES["note"], pad=Inches(0.04))
    avail = (TABLE_ROOM - BODY_TOP - HEAD_H) / ROW_SCALE
    fh = 0
    if foot_note:
        inner = nw - 2 * Inches(0.04)
        fh = text_h("\n".join(x for ln in foot_note.split("\n") for x in _place_lines(ln, inner, SIZES["note"])), inner, SIZES["note"], pad=Inches(0.04))
    under = int((fh + Inches(0.06)) / ROW_SCALE) if foot_note else 0   # 行の高さと同じ単位（倍率を掛ける前）
    cut = [x for r0 in rows for x in split_tall_row(r0, ws, pt, avail - nh / ROW_SCALE - under)]
    sizes = split_rows([row_height(r, ws, pt) for r in cut] + ([under] if foot_note else []), avail, first=avail - nh,
                       weights=[1] * len(cut) + [0] if foot_note else None)
    if foot_note:
        sizes[-1] -= 1   # 注記の分（行ではない）
    small = one_page_pt(rows, sizes, pt, avail - nh - under, width, lambda p_: widths)
    if small != pt:
        pt, cut, sizes = small, rows, [len(rows)]
    pages, at = [], 0
    for k in sizes:
        pages.append(cut[at:at + k])
        at += k
    if strong_last and len(pages) > 1 and len(pages[-1]) == 1 and len(pages[-2]) > 1:
        pages[-1].insert(0, pages[-2].pop())
    made = []
    for k, chunk in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=covers_of(chunk) if covers_of else [], detail=detail, note=note_of(chunk) if note_of else note, source=source)
        top = BODY_TOP
        if top_note and k == 0:
            textbox(s, MARGIN, top, nw, nh, top_note, pt=SIZES["note"], color=MUTED, name="会議体の詳細の置き場所")
            top += nh
        gs = table(s, MARGIN, top, width, cols_of(chunk) if cols_of else cols, chunk, widths, align, pt, emph=emph_of(chunk) if emph_of else None,
                   strong_rows=[len(chunk) - 1] if strong_last and k == len(pages) - 1 else ())
        if foot_note and k == len(pages) - 1:
            textbox(s, MARGIN, top + int(gs.height * ROW_SCALE) + Inches(0.06), nw, fh, foot_note, pt=SIZES["note"], color=MUTED, name="表の下の注記")
        made.append(s)
    return made


# ---------------------------------------------------------------- 体制図（配置）
ORG_HGAP = Inches(0.2)      # 体制図の箱の横の間
ORG_VGAP = Inches(0.14)     # 同じ段の中の行の間（入らない段は行を折る）
ORG_MIN_W = Inches(1.5)     # 箱の幅の下限（細く高い箱にしない）
ORG_MAX_W = Inches(2.7)     # 1 行に並ぶ箱を広げる上限
ORG_SUB_W = Inches(2.2)     # 2 行目（役割・部署）を 1 行に入れるために箱を広げる上限。越える分は折る
ORG_PAD = Inches(0.14)      # 箱の左右の余白の合計（box の既定の 0.05in×2 と、字の幅のぶれの分）


def _org_lines(label):
    return label if isinstance(label, list) else [{"t": ln} for ln in str(label).split("\n")]


def _fit(label, w, pt=SIZES["box"]) -> list[dict]:
    """箱の行。代わりの文（alt）のある行は、箱の幅で 1 行に入らなければ代わりの文にする（入るかは、置くときと同じ測り方で見る。_place_lines）。"""
    out = []
    for ln in _org_lines(label):
        if ln.get("alt") and text_width_em(ln["t"]) * ln.get("pt", pt) > (w - Inches(0.1)) / Pt(1):   # 0.1in は箱の左右の余白（box の既定）
            ln = {k: v for k, v in dict(ln, t=ln["alt"]).items() if k != "alt"}
        out.append(ln)
    return out


def org_box_w(label, pt=SIZES["box"], min_w=ORG_MIN_W) -> int:
    """箱の幅: 名前の行（太字）が途中で折れない幅。役割・部署の行は ORG_SUB_W までは 1 行に入れ、越える分は折る。"""
    w = min_w
    for ln in _org_lines(label):
        p = ln.get("pt", pt)
        for t in [str(ln.get("alt") or ln["t"])]:
            need = int(label_w(t, p) * (1.06 if ln.get("bold") else 1.0)) + ORG_PAD
            if ln.get("wrap"):   # 折ってよい組の名前と役割も、文節より狭くはしない（語の途中で折らない）。役割と人数の間の空きでも折ってよい
                unit = max((u.strip() for part in (t.split(" ") if ln.get("muted") else [t]) for u in LB.raw_units(part)), key=text_width_em, default=t)
                floor = int(label_w(unit, p) * 1.06) + ORG_PAD
                while text_width_em(unit) > _per(floor - ORG_PAD, p):
                    floor += Inches(0.05)
                need = max(min(need, min_w), floor)
            elif ln.get("tight"):   # 何人も並べる担当の箱の名前: 置くときに 1 行に入る幅まで（_place_lines と同じ測り方。広げすぎると組が並ばない）
                need = int(text_width_em(t) * p * 1.06 * Pt(1)) + Inches(0.1)
            elif ln.get("muted"):
                need = min(need, ORG_SUB_W)
            else:   # 見積もり（est_lines）でも 1 行になるまで広げる
                while est_lines(t, need - ORG_PAD, p) > 1:
                    need += Inches(0.05)
            w = max(w, need)
    return w


def org_box_h(label, w, pt=SIZES["box"]) -> int:
    return max(Inches(0.55), sum(text_h(ln.get("alt") or ln["t"], w - ORG_PAD, ln.get("pt", pt), pad=0) for ln in _fit(label, w, pt)) + Inches(0.16))


def org_rows(boxes, avail, min_w=ORG_MIN_W, gap=ORG_HGAP, fill=False):
    """段の箱を、幅から 1 行に入る数で行に折る。返す: [[(箱, 幅), …] 行ごと]。
    幅は名前が折れない幅（org_box_w）以上。行の中は一番広い箱にそろえ（入るとき）、1 行に収まる段は ORG_MAX_W まで広げる。
    fill: 2 つ以上並ぶ行は、上限なしに枠の幅いっぱいに分ける（担当の組）。"""
    ws = [org_box_w(b[1], min_w=min_w) for b in boxes]
    rows, cur, used = [], [], 0
    for b, w_ in zip(boxes, ws):
        w_ = min(w_, avail)
        if cur and used + gap + w_ > avail:
            rows.append(cur)
            cur, used = [], 0
        used += (gap if cur else 0) + w_
        cur.append((b, w_))
    if cur:
        rows.append(cur)
    out = []
    for r in rows:
        wide = max(w_ for _, w_ in r)
        if len(rows) == 1:
            share = (avail - gap * (len(r) - 1)) // len(r)
            wide = max(wide, share if fill and len(r) > 1 else min(ORG_MAX_W, share))
        if wide * len(r) + gap * (len(r) - 1) <= avail:
            r = [(b, wide) for b, _ in r]
        out.append(r)
    return out


def _row_span(r, gap=ORG_HGAP):
    return sum(w_ for _, w_ in r) + gap * (len(r) - 1)


ORG_EXT_W = Pt(168)     # 社外の枠（発注元の取引先・関係する外部）の幅
ORG_EXT_SEP = Pt(26)    # 開発側の枠と社外の枠の間


def layout_org(sides: dict, x, y, w, pt=SIZES["box"], parents=frozenset(), ext=(), boss=None, tall=None, limit=None):
    """sides: {側の名前: [[(id, 文字, 未決か), ...] 段ごと]}。上が決める人、下が担当。文字は文字か、行ごとの {"t","pt","bold","muted"} の並び。
    ext: [(社外の側の名前, [(id, 文字, 未決か), ...])]（右に縦に並べる枠）。boss: 役員どうしを結ぶ (左の箱, 右の箱, 会議の名前)。
    tall: 数なら 1 枚の組織図の寸法で、担当の段の高さの下限（pt。0 は段の高さも間も詰める）。None は型の見本の寸法。limit: 図の下端の限り（社外の枠を広げる上限）。

    箱の文字は切らず、字も縮めない。箱の幅は名前が途中で折れない幅で、段に入らない数は行を折る（独立レビュー T2、2026-12-25）。
    段の高さは左右の側をまたいでそろえる。行を折った段は「担当のまとまり」の枠で囲み、上の段の箱からその枠へ線を 1 本引く
    （行をまたいで線が箱を横切らない）。返す: 図形の一覧（tree で親子を結ぶ）。"""
    items = []
    names = list(sides)
    n = max(len(names), 1)
    ext_span = ORG_EXT_W + ORG_EXT_SEP if ext else 0
    org = tall is not None
    gap = (Pt(74) if ext else Pt(100)) if org else Inches(1.4)  # 左右の側の間。「問合せ・回答」の線の名前が枠線にかからない幅
    col_w = (w - ext_span - gap * (n - 1)) // n
    levels = max((len(v) for v in sides.values()), default=0)
    head = (Pt(38) if tall else Pt(32)) if org else Inches(0.46)   # 枠の上の端から一番上の段まで（側の名前の分）
    lvl_gap = (Pt(32) if tall else Pt(24)) if org else Inches(0.42)  # 段の間（木の線と「未決」の札 0.28in の分）
    floor = [Pt(44), Pt(44), Pt(tall)] if tall else []
    plan = {}
    need = [floor[lv] if lv < len(floor) else Inches(0.55) for lv in range(levels)]
    for k, side in enumerate(names):
        for lv, row in enumerate(sides[side]):
            if not row:
                continue
            if org and lv == levels - 1:   # 担当の段は枠の幅いっぱいに分ける
                g = Pt(10)
                avail = col_w - Pt(22)
                share = (avail - g * (len(row) - 1)) // len(row)
                rows = org_rows(row, avail, min_w=max(Inches(0.85), min(Inches(1.15), share)), gap=g, fill=True)
            else:
                g = ORG_HGAP
                rows = org_rows(row, col_w - Inches(0.3))
            hs = [max(org_box_h(b[1], w_, pt) for b, w_ in r) for r in rows]
            grp = len(rows) > 1
            plan[(k, lv)] = (rows, hs, grp, g)
            need[lv] = max(need[lv], sum(hs) + ORG_VGAP * (len(rows) - 1) + (Inches(0.2) if grp else 0))
    used = [any(sides[sd][lv] for sd in names if lv < len(sides[sd])) for lv in range(levels)]   # どの側にも箱の無い段は高さを取らない
    tops, cur = [], y + head
    for lv in range(levels):
        tops.append(cur)
        if used[lv]:
            cur += need[lv] + lvl_gap
    frame_h = cur - lvl_gap + Pt(14) - y if any(used) else 0
    ext_need = sum(Pt(30) + sum(org_box_h(b[1], ORG_EXT_W - Pt(20), pt) for b in bs) + Pt(6) * (len(bs) - 1) + Pt(8) for _, bs in ext) \
        + Pt(13) * max(len(ext) - 1, 0)
    frame_h = max(frame_h, ext_need if limit is None else min(ext_need, limit - y))

    def node(nid, label, tbd, bx, by, bw, bh, strong):
        items.append({"type": "node", "id": nid, "role": "体制", "x": bx, "y": by, "w": bw, "h": bh, "text": _fit(label, bw, pt), "pt": pt,
                      "style": "tbd" if tbd else ("node_strong" if strong else "node")})
        if tbd:
            items.append({"type": "tag", "x": bx + bw - Inches(0.55), "y": by - Inches(0.28), "text": "未決"})

    def frame(fid, name, fx, fy, fw, fh):
        items.append({"type": "node", "id": fid, "role": "枠", "x": fx, "y": fy, "w": fw, "h": fh, "style": "frame", "text": ""})
        items.append({"type": "text", "x": fx + Inches(0.08), "y": fy + Inches(0.04), "w": fw - Inches(0.16), "h": Inches(0.3), "text": name,
                      "pt": 12, "bold": True, "color": "ai"})

    for k, side in enumerate(names):
        x0 = x + k * (col_w + gap)
        frame(f"side{k}", side, x0, y, col_w, frame_h)
        prev, below = [], set()   # below: 上から線が来ている箱
        for lv, row in enumerate(sides[side]):
            if not row:
                continue
            rows, hs, grp, g = plan[(k, lv)]
            ids, yy = [], tops[lv] + (Inches(0.1) if grp else 0)
            if grp:
                gid = f"grp{k}_{lv}"
                items.append({"type": "node", "id": gid, "role": "担当のまとまり", "x": x0 + Inches(0.15), "y": tops[lv], "w": col_w - Inches(0.3),
                              "h": need[lv], "style": "frame", "text": ""})
            for r, hh in zip(rows, hs):
                hh = hh if grp else need[lv]   # 同じ段の箱は左右で高さをそろえる（段を結ぶ横の線が折れない）
                bx = x0 + (col_w - _row_span(r, g)) // 2
                for (nid, label, tbd), bw in r:
                    node(nid, label, tbd, bx, yy, bw, hh, lv == 0)
                    ids.append(nid)
                    bx += bw + g
                yy += hh + ORG_VGAP
            if prev:   # parents: 下の段をつなぐ箱（体制図では PM。無ければ先頭の箱）
                main = next((i for i in prev if i in parents), prev[0])
                kids = [gid] if grp else ids
                for up in [main] + [i for i in prev if i != main and i not in below]:   # 上から線の来ない箱も下の段へつなぐ
                    items.append({"type": "tree", "parent": up, "children": kids})
                below = set(ids)
            prev = ids
    if ext:
        fx = x + w - ORG_EXT_W
        bw = ORG_EXT_W - Pt(20)
        mins = [[org_box_h(b[1], bw, pt) for b in bs] for _, bs in ext]
        needs = [Pt(38) + sum(m) + Pt(6) * (len(m) - 1) for m in mins]
        avail = frame_h - Pt(13) * (len(ext) - 1)
        if max(needs) <= avail // len(ext):   # どの枠も入るなら同じ高さ
            heights = [avail // len(ext)] * len(ext)
        else:   # 人数の多い枠に高さを回す
            spare = max(avail - sum(needs), 0) // len(ext)
            heights = [n_ + spare for n_ in needs]
        fy = y
        for k, ((side, boxes), fh, m) in enumerate(zip(ext, heights, mins)):
            frame(f"ext{k}", side, fx, fy, ORG_EXT_W, fh)
            gaps = Pt(6) * (len(boxes) - 1)
            share = (fh - Pt(38) - gaps) // len(boxes)
            hs = [max(h_, min(Pt(76), share)) for h_ in m]
            if sum(hs) + gaps > fh - Pt(38):
                hs = m
            by = fy + Pt(30) + max((fh - Pt(38) - sum(hs) - gaps) // 2, 0)
            for (nid, label, tbd), bh in zip(boxes, hs):
                node(nid, label, tbd, fx + Pt(10), by, bw, bh, False)
                by += bh + Pt(6)
            fy += fh + Pt(13)
    if boss:
        a, b, text = boss
        frames = [it for it in items if it.get("role") == "枠"]
        items.append({"type": "edge", "from": a, "to": b, "from_side": "right", "to_side": "left", "label": text, "arrow": "both",
                      **_org_label_at(items, a, b, text, (frames[0]["x"] + frames[0]["w"] + frames[1]["x"]) // 2)})
    return items


def _org_label_at(items, a, b, text, mid):
    """2 つの箱を結ぶ線の名前の置き方。中心は枠と枠の間の中央、そこだと端の箱にかかるときは箱と箱の間の中央。
    幅は箱と箱の間まで（名前が長ければ折って線の上に積む）。"""
    ends = {it["id"]: it for it in items if it.get("role") == "体制"}
    lo, hi = ends[a]["x"] + ends[a]["w"], ends[b]["x"]
    half = label_w(text, SIZES["note"]) // 2
    fits = mid is not None and lo <= mid - half and mid + half <= hi
    return {"label_x": mid if fits or mid is None else (lo + hi) // 2, "label_max": hi - lo}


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
        # 凡例は行を低くした形（業務フローの凡例と同じ）。図の下端を帯から離した分（FIG_BOTTOM）を凡例で取り戻し、区画の高さを保つ
        leg, leg_h = legend_items([(k, v, "elem") for k, v in ELEM_KINDS.items()] + [(("rect", "tbd"), "破線 = 未決（TBD）", "shape")],
                                  x, 0, w, compact=True)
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
        name = human(name)   # 人の ID の括弧を先に除いてから折る（後で消すと空の行が残る）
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
                              + [(("rect", "tbd"), "破線 = 未決（TBD）", "shape")], x, 0, w, compact=True)
    for it in leg:
        it["y"] += y + h - leg_h
    ms = [dict(m, full=f"（{m['layer']}）{m['full']}", label=(f"（{m['layer']}）{m['label']}" if m.get("label") else None)) for m in members]
    return _zone("横断（全体にかかる）", ms, x, y, w, h - leg_h - Inches(0.1), cols=3, dash=True) + leg


def short_choice(full):
    """全体図の箱用の言い回し: 案の文の最初の 1 文から括弧書きと「TBD:」を外したもの（言葉は足さない。全文は付録の表）。"""
    t = re.sub(r"^TBD:\s*", "", str(full))
    t = t.split("。")[0]
    prev = None
    while prev != t:
        prev, t = t, re.sub(r"（[^（）]*）|\([^()]*\)", "", t)
    return t.strip()


def _zone(name, members, x, y, w, h, cols=None, dash=False, gap=None):
    """区画の中に要素を並べる。文字は名前が主・ID は灰色の 2 行目。名前は label → 全文 → 最初の 1 文（括弧書きを外す）→ 区画の名前の順に、
    箱に入るものを使う（切らない。ID だけにはしない）。"""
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
        sc = short_choice(m["full"])
        cands = ([m["label"]] if m.get("label") else [m["full"]]) + ([sc] if sc and not m.get("label") else [])
        id_h = text_h(m["id"], tw, 10, pad=0)
        text, short_used = None, False
        for k, cand in enumerate(cands):
            cand = human(cand) if cand else cand
            if cand and text_h(cand, tw, 10, pad=Inches(0.04)) + id_h <= th:
                text = [cand, {"t": m["id"], "muted": True}]
                short_used = k > 0 and not m.get("label")
                break
        if text is None:  # 名前が入らない小さな箱: 形の名前と灰色の ID（2 行）→ 形の名前だけ。ID だけの箱にしない。全文は付録の表
            kw = ELEM_KINDS.get(kind, "") or "要素"
            if text_h(kw, tw, 10, pad=Inches(0.04)) + id_h <= th:
                text = [kw, {"t": m["id"], "muted": True}]
            elif text_h(kw, tw, 10, pad=Inches(0.04)) <= th or "の" not in kw:
                text = [kw]
            else:   # 形の名前も 1 行に入らない: 「の」の後ろだけ（ファイルの置き場 → 置き場）。凡例に形の全部の名前がある
                text = [kw.split("の")[-1]]
            short_used = True
        els = elem_items(kind, m["id"], x + Inches(0.08) + c * (bw + gap), top + r * (bh + gap), bw, bh, text, m.get("tbd"), icons=m.get("icons", ()))
        els[0]["short"] = short_used
        items += els
    return items


# ---------------------------------------------------------------- 業務フロー（配置。スイムレーン）
KIND_JA = {"作業": "task", "判断": "decision", "帳票": "document", "連携": "external", "開始": "start", "終了": "end", "システム": "system"}
SIDE_ORDER = {"社外の人": 0, "社内の人": 1, "新しいシステム": 2, "外部のシステム": 3, "未定": 4}


def side_guess(sh, lane_rules=None):
    """stakeholders に side が無い人の、レーンの種類の推し方。
    部署（dept）・役割が、対応表で「社外の人」のレーンの言葉（match）に当たれば社外の人。当たらず部署があれば社内の人。部署も無ければ推さない。"""
    words = " ".join(str(sh.get(k) or "") for k in ("dept", "role", "label"))
    ext = [w for r in (lane_rules or []) if len(r) > 3 and r[3] == "社外の人" for w in ([r[0]] + list(r[1] or []))]
    if any(w and w in words for w in ext):
        return "社外の人"
    return "社内の人" if str(sh.get("dept") or "").strip() else None


def lane_of(actor, shs, ars=None):
    """手順の actor（SH・AR・外部のシステム・システム・TBD）からレーンを決める。組織・役割・種類を返す。"""
    a = str(actor or "TBD").strip()
    if a in shs:
        sh = shs[a]
        side = sh.get("side")
        typ = "社内の人" if side in ("発注元", "開発側") else ("社外の人" if side in ("発注元の取引先", "関係する外部") else "未定")
        return {"key": a, "org": str(sh.get("dept") or "—"), "role": str(sh.get("role", a)), "rid": a, "type": typ}
    if a in ("システム", "新しいシステム") or a.startswith("AR-"):
        ar = (ars or {}).get(a, {}) if a.startswith("AR-") else {}
        # レーンの名前は役割（「システム」か AR の label）。AR の ID と区画（layer）は灰色の 2 行目（ID だけをレーンの名前にしない）
        # AR ごとに 1 本のレーン。まとめると、最初に出たシステムの名前の帯に、別のシステムの手順が入る
        return {"key": a if ar else "SYS", "org": str(ar.get("layer") or "自動の処理"), "role": str(ar.get("label") or "システム"),
                "rid": a if a.startswith("AR-") else None, "type": "新しいシステム"}
    if a.startswith("LANE:"):  # 対応表のレーンの名前だけで、actor の ID が無い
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
        notes.append("手順の流れの記載が無い（開始・終了・分岐・手段は不明）")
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
    num = 0
    start_step, end_steps = None, []
    for i, s in enumerate(steps_src, 1):
        if isinstance(s, str):
            s = {"step": s}
        raw = str(s.get("id") or f"S{i}")
        sid = raw if raw.startswith(f"{pid}-") else f"{pid}-{raw}"   # 手順の ID は BP-NN-SNN（スキーマ）でも SNN でもよい
        kind = KIND_JA.get(str(s.get("kind", "")), s.get("kind") or "task")
        if kind == "start" and start_step is None:   # flow の中の開始の端子（スキーマ 2026-12-19）
            start_step = (sid, s)
            continue
        if kind == "end":   # flow の中の終了の端子: outcomes と結ぶ
            end_steps.append((sid, s))
            continue
        num += 1
        actor = s.get("actor") or s.get("by")
        means = s.get("means")
        from_rfp = None if actor else actor_from_rfp(s, rfp, shs, lane_rules)
        if from_rfp:
            actor, m_, rid = from_rfp
            means = means or m_
            if "担当は RFP の書き方から取った" not in notes:
                notes.append("担当は RFP の書き方から取った")
        actor = actor or ("システム" if kind == "system" else "TBD")
        text = s.get("step") or s.get("text") or s.get("label") or ""
        # 箱の文字: label（短い名前）、無ければ全文。1 枚に入らないときだけ draw_flow が ID に替える（box_short）
        box = s.get("label") or text
        box_short = s.get("label") or (text if len(str(text)) <= BOX_MAX else str(s.get("id") or f"S{i}"))
        fn = s.get("fn") or []
        ln = lane_of(actor, shs, ars)
        if s.get("_guess"):  # 原本に actor が無く、文の書き出しから推した仮の担当
            ln = dict(ln, key=ln["key"] + "#推定", guess=True)   # 「推定」は ID にくっつけず、レーンの見出しの小さな札で出す
            msg = "担当の「推定」は、担当の記載が無い手順を文から仮に推したもの"
            if msg not in notes:
                notes.append(msg)
        over = next((r[3] for r in (lane_rules or []) if len(r) > 3 and r[3] and r[2] == actor), None)
        if over and ln["type"] == "未定":  # 原本に side が無いときだけ、対応表のレーンの種類で補う
            ln = dict(ln, type=over)
            if "社内・社外の別は個別に指定した" not in notes:
                notes.append("社内・社外の別は個別に指定した")
        elif ln["type"] == "未定" and actor in shs:   # side も対応表も無い人: 部署・役割から推す（スキーマ「無ければ部署と役割から推す」）
            guess_t = side_guess(shs[actor], lane_rules)
            if guess_t:
                ln = dict(ln, type=guess_t)
                msg = "社内・社外は部署から推した"
                if msg not in notes:
                    notes.append(msg)
        nodes.append({"id": sid, "src": s, "kind": kind, "lane": ln, "text": human(text), "box": human(box), "box_short": human(box_short), "means": means,
                      "fn": fn if isinstance(fn, list) else [fn], "tbd": "TBD" in str(text), "num": num})
        ids.append(sid)
    outs = []
    oc_of_end = {str(s_.get("outcome")): sid_ for sid_, s_ in end_steps if s_.get("outcome")}
    for j, o in enumerate(outcomes or [], 1):
        o = o if isinstance(o, dict) else {"text": o}
        oid = str(o.get("id") or f"E{j}")
        outs.append({"id": oc_of_end.get(oid) or f"{pid}-{oid}", "kind": "end", "oc": oid,
                     "text": "終了: " + human(o.get("label") or o.get("result") or o.get("text") or "")})
    for sid_, s_ in end_steps:   # outcome を持たない終了の手順は、その手順の文で終了の端子にする
        if not s_.get("outcome") or str(s_["outcome"]) not in {o.get("oc") for o in outs}:
            outs.append({"id": sid_, "kind": "end", "text": "終了: " + human(s_.get("label") or s_.get("step") or s_.get("text") or "")})
    if not outs:
        outs = [{"id": f"{pid}-END", "kind": "end", "text": "終了（結果不明）"}]
        if steps_src and flow is not None:
            notes.append("終わりの結果の記載が無い: 終了は「結果不明」")
    st_text = trigger or (start_step[1].get("label") or start_step[1].get("step") if start_step else None)
    start = {"id": start_step[0] if start_step else f"{pid}-START", "kind": "start", "text": ("開始: " + human(st_text)) if st_text else "開始（きっかけ不明）"}
    if not st_text and flow is not None:
        notes.append("きっかけの記載が無い: 開始は「きっかけ不明」")
    first_lane = nodes[0]["lane"] if nodes else lane_of("TBD", shs)
    if start_step and (start_step[1].get("actor") or start_step[1].get("by")):
        a_ = start_step[1].get("actor") or start_step[1].get("by")
        # 同じ担当の手順があればそのレーン（対応表のレーンの種類の補いも同じ）。無ければ担当から作る
        first_lane = next((n["lane"] for n in nodes if (n["src"].get("actor") or n["src"].get("by")) == a_), None) or lane_of(a_, shs, ars)
        over = next((r[3] for r in (lane_rules or []) if len(r) > 3 and r[3] and r[2] == a_), None)
        if over and first_lane["type"] == "未定":
            first_lane = dict(first_lane, type=over)
    start["lane"] = first_lane
    local = {}
    for n in nodes + [o for o in outs] + [start]:
        local[n["id"]] = n["id"]
        if n["id"].startswith(f"{pid}-"):
            local[n["id"][len(pid) + 1:]] = n["id"]   # 「S03」でも「BP-01-S03」でも引ける
        if n.get("oc"):
            local[n["oc"]] = n["id"]   # next: OC-2 で終了へ

    def ref(t):
        t = str(t)
        return local.get(t) or (t if t.startswith(pid) else None)

    snx = (start_step[1].get("next") if start_step else None)
    if snx and any(ref(t) for t in (snx if isinstance(snx, list) else [snx])):
        edges += [{"from": start["id"], "to": ref(t)} for t in (snx if isinstance(snx, list) else [snx]) if ref(t)]
    elif nodes:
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
                edges.append({"from": n["id"], "to": t, "label": human(b.get("when", ""))})
            else:
                notes.append(f"{n['id']} の分岐の行き先 {b.get('to')} の記載が無い")
        nx = s.get("next")
        if nx:
            for t in (nx if isinstance(nx, list) else [nx]):
                if ref(t):
                    edges.append({"from": n["id"], "to": ref(t)})
        elif not dict_br:
            edges.append({"from": n["id"], "to": nodes[k + 1]["id"] if k + 1 < len(nodes) else outs[0]["id"]})
    if loose:
        notes.append("行き先の記載が無い分岐: " + "・".join(loose))
    order = [start["id"]] + ids + [o["id"] for o in outs]
    idx = {nid: i for i, nid in enumerate(order)}
    for o in outs:
        preds = [e["from"] for e in edges if e["to"] == o["id"]]
        pl = next((n["lane"] for n in nodes if n["id"] in preds), nodes[-1]["lane"] if nodes else first_lane)
        o["lane"] = pl
    for e in edges:   # 戻る向き（back）は線の引き方だけに使う。「差し戻し」の札は原本に無いので自動で付けない（札は原本の branch.when だけ）
        e["back"] = idx[e["to"]] <= idx[e["from"]]
    allnodes = [start] + nodes + outs
    for n in allnodes:
        n.setdefault("tbd", False)
    # 業務の区分（上の帯）: BP の phases（並びの順 = 左から）と手順の phase（ID か名前）。phase の無い手順は直前の手順の区分。
    # phases が無ければ BP の名前を 1 つの区分にする
    phs = [p_ if isinstance(p_, dict) else {"name": str(p_)} for p_ in (bp.get("phases") or [])]
    ph_name = {str(p_.get("id")): str(p_.get("name")) for p_ in phs if p_.get("id")} | {str(p_.get("name")): str(p_.get("name")) for p_ in phs}
    cur_ph = str(phs[0]["name"]) if phs else str(bp.get("name") or bp["id"])
    if phs and not any(n["src"].get("phase") for n in nodes):
        notes.append("業務の区分の記載が無い手順がある: 帯は最初の区分だけ")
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


def fn_line(n):
    """箱の下の灰色の小さな行: 画面・処理の機能の短い名前（原本の機能の label）を 1 つ。ID は出さない（オーナー方針「ID だらけにしない」）。
    label の無い機能・手順の名前と同じ言葉なら出さない。"""
    if not (n.get("fn") and n.get("means") in ("screen", "auto")):
        return ""
    fns = n["fn"] if isinstance(n["fn"], list) else [n["fn"]]
    lab = next((LABELS[str(x)] for x in fns if str(x) in LABELS), "")
    if not lab or lab in str(n.get("box") or n.get("text") or ""):
        return ""
    return f"機能: {lab}" + (" ほか" if len(fns) > 1 else "")


def box_lines(n):
    """箱に描く行: 手順の名前（丸数字つき）と、あれば灰色の FN の行。"""
    t = box_text(n)
    f = fn_line(n) if n["kind"] not in ("start", "end", "offpage", "decision") else ""
    return [t, {"t": f, "muted": True}] if f else t


def badge_lines(n, cw):
    """手段の札の行: 手段の言葉だけ（「画面」「自動」）。FN の ID は箱の下の灰色の行（fn_line）。"""
    m = n.get("means")
    return [MEANS.get(m, str(m)) if m else "手段 未定"]


def badge_h(n, cw):
    """手段の札の高さ。"""
    return max(Inches(0.24), sum(text_h(t, cw - Inches(0.38), 10, pad=0) for t in badge_lines(n, cw)) + Inches(0.05))  # 文字の枠（cw - 0.3）の内側


def _node_size(n, cw, pt):
    """手順の形と、全文が入る高さ。"""
    k = n["kind"]
    t0 = box_text(n)  # 描くときの番号も含めた、箱に出す文字

    def kt(w_):   # 描くときと同じ禁則の改行を入れてから測る
        return kinsoku(t0, w_, pt)
    t = t0
    if k == "decision":
        tw = int(cw * 0.5) - Inches(0.12)  # ひし形の文字の入る所は幅の半分。そこから左右の余白
        return "diamond", max(Inches(0.7), 2 * text_h(kt(tw), tw, pt, pad=Inches(0.04)))
    if k in ("start", "end"):
        return "terminator", max(Inches(0.42), text_h(kt(int(cw * 0.78) - Inches(0.1)), int(cw * 0.78) - Inches(0.1), pt, pad=Inches(0.1)))  # 太字の分を見込む
    if k == "offpage":
        return "offpage", max(Inches(0.5), int(text_h(t, cw - Inches(0.1), pt, pad=Inches(0.08)) * 1.4))
    badge = badge_h(n, cw) + Inches(0.04) + (text_h(fn_line(n), cw - Inches(0.1), pt, pad=0) if fn_line(n) else 0)
    if k == "document":
        return "document", max(Inches(0.6), int((badge + text_h(t, cw - Inches(0.1), pt, pad=Inches(0.08))) * 1.28))
    if k == "external":
        return "external", max(Inches(0.55), badge + text_h(kt(int(cw * 0.75) - Inches(0.12)), int(cw * 0.75) - Inches(0.12), pt, pad=Inches(0.08)))  # 両脇の線の内（3/4）
    return "rect", max(Inches(0.5), badge + text_h(kt(cw - Inches(0.1)), cw - Inches(0.1), pt, pad=Inches(0.08)))


FLOW_LEGEND = [("user_ext", "社外の人", "icon"), ("user", "社内の人", "icon"), ("newsys", "新しいシステム", "icon"), ("extsys", "外部のシステム", "icon"),
               ("unknown", "未定", "icon"), (("terminator", "start"), "開始", "shape"), (("terminator", "end"), "終了（太線）", "shape"),
               (("diamond", "node"), "分岐（出口に条件）", "shape"), (("document", "node"), "帳票", "shape"), (("offpage", "node"), "別の段・枚へ", "shape"),
               (("rect", "tbd"), "未決（破線）", "shape"),
               ("manual", "手作業", "icon"), ("screen", "画面（FN）", "icon"), ("auto", "自動（FN）", "icon"), ("external", "外部のシステム", "icon"),
               ("paper", "紙", "icon"), ("phone", "電話", "icon"), ("fax", "FAX", "icon"), ("email", "メール", "icon")]




PHASE_H = Inches(0.24)   # 業務の区分の帯（1 段・細く）
LANE_W = Inches(1.3)     # レーンの見出しの幅
BOX_MAX = 20             # 全文では 1 枚に入らないとき、これより長い文で label（短い名前）が無ければ箱には ID だけを出す（全文は手順の表）
ID_NOTE = "番号だけの箱は、文が長く 1 枚に入らない手順。全文は手順の表"
MIN_W = {"rect": Inches(0.8), "decision": Inches(1.1), "term": Inches(0.8), "offpage": Inches(0.65)}
MAX_W = {"rect": Inches(4.2), "decision": Inches(2.6), "term": Inches(1.6), "offpage": Inches(0.95)}
ROW_GAP = Inches(0.1)    # 同じ枚で 2 段に折り返したときの段の間


def circled(num):
    """手順の番号の小さな印（①〜⑳。21 以上は「(21)」）。"""
    try:
        k = int(num)
    except (TypeError, ValueError):
        return ""
    return chr(0x2460 + k - 1) if 1 <= k <= 20 else f"({k})"


def box_text(n):
    """箱に出す文字。手順は「丸数字 短い名前」（番号は従の印）、分岐は問い、開始・終了・印はそのまま。"""
    if n["kind"] in ("start", "end", "offpage"):
        return n["text"]
    b = n.get("box") or n["text"]
    return b if n["kind"] == "decision" else f"{circled(n['num'])} {b}".strip()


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


def _rid(l):
    """レーンの 2 行目に出す ID。人（SH）は出さない（呼び名が 1 行目にある）。システム（AR）等はそのまま。"""
    r = l.get("rid")
    if not r or PEOPLE.is_person(r) or SH_RE.fullmatch(str(r)):
        return ""
    lab = LABELS.get(str(r)) or (NAMES.get(str(r)) or ("",))[0]   # システム（AR）は構成要素の短い名前。無ければ出さない（ID だけの行にしない）
    if len(lab) > LABEL_MAX:   # 図のレーンの札に入らない長い名前は出さない（「…」で切らない）
        lab = ""
    return "" if (not lab or lab == l.get("role")) else lab


def _sub_line(l):
    """レーンの見出しの 2 行目: ID と組織（ID は役割の名前と行を分ける）。システムのレーンは種類がアイコンで分かるので出さない。"""
    rid = _rid(l)
    if l.get("type") in ("新しいシステム", "外部のシステム"):
        # システムのレーンの 2 行目は、構成の要素の名前が 1 行目（役割）と違うときだけ。構成の層（「全体」など）は読み手に意味が無いので出さない
        return rid if rid and rid not in str(l.get("role", "")) else ""
    org = l.get("org") if l.get("org") not in (None, "—") and str(l.get("org")) not in str(l.get("role", "")) else None  # 役割の名前に含まれる組織は繰り返さない
    if org is not None and str(org).strip().upper().startswith("TBD"):
        org = "組織は未定"
    full = "・".join(x for x in (rid, org) if x) or ""
    if org and rid and est_lines(full, LANE_W - Inches(0.43), 10) > 1:
        return rid  # 組織が長く 1 行に入らなければ ID だけ
    return full


def role_text(l, lane_w=LANE_W, pt=10):
    """レーンの見出しの役割の名前。行末に開き括弧・行頭に閉じ括弧が来ないよう改行を入れる（箱の文字と同じ禁則）。"""
    return kinsoku(l["role"], lane_w - Inches(0.43), pt)


def _role_h(l, lane_w=LANE_W, pt=10):
    tw = lane_w - Inches(0.43)  # 文字の枠（lane_w - 0.34）から内側の余白を引いた幅
    return text_h(role_text(l, lane_w, pt), tw, pt, pad=Inches(0.06))


def _site_d(it, side):
    x, y, w, h = it["x"], it["y"], it["w"], it["h"]
    return {"top": (x + w // 2, y), "bottom": (x + w // 2, y + h), "left": (x, y + h // 2), "right": (x + w, y + h // 2)}[side]


def route_points(a, b, a_side, b_side, via=None):
    """route() が描く折れ線の点（図形の一覧の dict で計算する）。右 → 左の折れ線は PowerPoint の既定どおり真ん中で折れる。"""
    p, q = _site_d(a, a_side), _site_d(b, b_side)
    if a_side == "right" and b_side == "left" and q[0] > p[0]:
        if abs(p[1] - q[1]) < Inches(0.02):
            return [p, q]
        mx = (p[0] + q[0]) / 2
        return [p, (mx, p[1]), (mx, q[1]), q]
    pts = [p]
    if a_side == "bottom" and b_side == "left" and q[0] < p[0]:
        my = via if via is not None else max(p[1], q[1]) + Inches(0.2)
        mx = q[0] - BACK_LEFT
        pts += [(p[0], my), (mx, my), (mx, q[1])]
    elif a_side in ("bottom", "top") and b_side in ("bottom", "top"):
        if a_side == b_side:
            my = via if via is not None else ((max(p[1], q[1]) + Inches(0.2)) if a_side == "bottom" else (min(p[1], q[1]) - Inches(0.2)))
        else:
            my = via if via is not None else (p[1] + q[1]) // 2
        pts += [(p[0], my), (q[0], my)]
    elif a_side in ("bottom", "top") and b_side in ("left", "right"):
        pts += [(p[0], q[1])]
    elif a_side in ("left", "right") and b_side in ("bottom", "top"):
        pts += [(q[0], p[1])]
    else:
        mx = via if via is not None else max(p[0], q[0]) + Inches(0.2)
        pts += [(mx, p[1]), (mx, q[1])]
    pts.append(q)
    return [pt for i, pt in enumerate(pts) if i == 0 or pt != pts[i - 1]]


def _segs_cross(s1, s2) -> bool:
    """2 本の線分が、端以外の所で交わるか（縦・横の線を想定。重なって走る場合も数える）。"""
    (a, b), (c, d) = s1, s2
    def orient(p, q, r):
        v = (q[0] - p[0]) * (r[1] - p[1]) - (q[1] - p[1]) * (r[0] - p[0])
        return 0 if abs(v) < 1 else (1 if v > 0 else -1)
    o1, o2, o3, o4 = orient(a, b, c), orient(a, b, d), orient(c, d, a), orient(c, d, b)
    if o1 * o2 < 0 and o3 * o4 < 0:
        return True
    if o1 == o2 == 0:   # 同じ直線の上: 長さのある重なり
        ax = sorted([(a[0], a[1]), (b[0], b[1])]); cx = sorted([(c[0], c[1]), (d[0], d[1])])
        lo, hi = max(ax[0], cx[0]), min(ax[1], cx[1])
        return (hi[0] - lo[0]) + (hi[1] - lo[1]) > Inches(0.05)
    return False


def _box_rect_d(it):
    x, y, w, h = it["x"], it["y"], it["w"], it["h"]
    if it.get("shape") == "diamond":
        return (x + w / 4, y + h / 4, x + 3 * w / 4, y + 3 * h / 4)
    m = Inches(0.04)
    return (x + m, y + m, x + w - m, y + h - m)


U_GAP = Inches(0.22)     # 上・下を回る線の通り道
STACK_GAP = Inches(0.2)
BACK_LEFT = Inches(0.07)  # 戻る線を行き先の左の辺へ入れるとき、箱の左の外を通る幅  # 箱の上に重ねた入りの印と箱の間（短い縦の線）
U_LABEL = Inches(0.3)    # 回る線に条件の札があるときの、札の分の通り道


# ---------------------------------------------------------------- 端の違う線どうしが重ならないようにずらす
NUDGE_STEPS = (3, 5, 7, 10, 14, 21, 28)   # 重なる線を横にずらす幅（pt。小さい方から。重なりの決めの間 2pt より広く）
NUDGE_TIP = Pt(4)     # ずらしても、矢じりの側の線分はこの長さを残す（元が短ければ元の長さ）
NUDGE_STUB = Pt(0.5)  # ほかの線分は、向きが変わらなければよい（列の間は約 7pt で、曲がりの間は 3.6pt しか無い）
PORT_MARGIN = 0.15    # ずらした端は、辺の両端からこの割合より内側


def _port(box, side, pt):
    """線の端を辺の上の pt の位置へ移すときの点（ひし形・端子・別の枚の形は、外形の上に合わせる）。辺からはみ出すなら None。"""
    x, y, w, h = box["x"], box["y"], box["w"], box["h"]
    shape = box.get("shape")
    if side in ("top", "bottom"):
        d = abs(pt[0] - (x + w / 2))
        if d > w * (0.5 - PORT_MARGIN):
            return None
        drop = 0.0
        if shape == "diamond":
            drop = (h / 2) * d / (w / 2)
        elif shape == "offpage" and side == "bottom":   # 下が尖った形（尖りの深さは高さの 2 割）
            drop = h * 0.2 * d / (w / 2)
        return (pt[0], y + h - drop if side == "bottom" else y + drop)
    d = abs(pt[1] - (y + h / 2))
    if d > h * (0.5 - PORT_MARGIN):
        return None
    drop = 0.0
    if shape == "diamond":
        drop = (w / 2) * d / (h / 2)
    elif shape == "terminator":   # 両端が丸い形（丸みの幅は箱の幅の 0.16）
        drop = w * 0.16 * (1 - math.sqrt(max(0.0, 1 - (d / (h / 2)) ** 2)))
    return (x + w - drop if side == "right" else x + drop, pt[1])


def _vertical(a, b) -> bool:
    return _heading(a, b)[0] == 0


def _coincide(s1, s2) -> bool:
    """2 本の線分が同じ直線の上で、長さのある部分を共有するか。"""
    span = _shared_span(s1, s2, 100)
    return span is not None and span[2] - span[1] > 100


def _moved(routes, boxes, i, k, delta):
    """routes[i] の k 番目の線分を横に delta だけ動かした道の一覧。同じ所から出る・同じ所へ入る線で同じ線分を走るもの（幹・合流）は
    一緒に動かす（動かす線と端の違う線は、間に別の線があっても一緒にしない）。端が辺からはみ出す・隣の線分が逆向きや短すぎになるときは None。"""
    base = routes[i]
    seg = (base["pts"][k], base["pts"][k + 1])
    group = {(i, k)}
    grew = True
    while grew:
        grew = False
        for j, r in enumerate(routes):
            if r["from"] != base["from"] and r["to"] != base["to"]:
                continue
            for m in range(len(r["pts"]) - 1):
                if (j, m) in group:
                    continue
                for gi, gk in list(group):
                    g = routes[gi]
                    if (r["from"] == g["from"] or r["to"] == g["to"]) and _coincide((r["pts"][m], r["pts"][m + 1]),
                                                                                   (g["pts"][gk], g["pts"][gk + 1])):
                        group.add((j, m))
                        grew = True
                        break
    axis = 0 if _vertical(*seg) else 1   # 動かす向きの軸
    new = [dict(r, pts=list(r["pts"])) for r in routes]
    for j, m in sorted(group):
        r, pts = new[j], new[j]["pts"]
        old = routes[j]["pts"]
        for n_ in (m, m + 1):
            q = list(pts[n_])
            q[axis] = old[n_][axis] + delta
            pts[n_] = tuple(q)
        for end, n_, side, box in ((m == 0, m, r["from_side"], r["from"]), (m == len(pts) - 2, m + 1, r["to_side"], r["to"])):
            if not end:
                continue
            if (side in ("top", "bottom")) != (axis == 0):
                return None
            q = _port(boxes[box], side, pts[n_])
            if q is None:
                return None
            pts[n_] = q
    for j in {j for j, _ in group}:
        pts, old = new[j]["pts"], routes[j]["pts"]
        for n_ in range(len(pts) - 1):
            was, now = _length(old[n_], old[n_ + 1]), _length(pts[n_], pts[n_ + 1])
            keep = NUDGE_TIP if n_ == len(pts) - 2 else NUDGE_STUB
            if _heading(old[n_], old[n_ + 1]) != _heading(pts[n_], pts[n_ + 1]) or now < min(was, keep) - 1:
                return None
        new[j]["moved"] = True
    return new


def _through(route, boxes) -> set:
    """道が文字の所を横切る箱の id。両端の箱は、端の線分でない所が中を通るときだけ数える（検査 line_crossings と同じ数え方に合わせる）。"""
    pts = route["pts"]
    out = set()
    for k in range(len(pts) - 1):
        for bid, b in boxes.items():
            if (bid == route["from"] and k == 0) or (bid == route["to"] and k == len(pts) - 2):
                continue
            if _cross((pts[k], pts[k + 1]), _box_rect_d(b)):
                out.add(bid)
    return out


def _line_score(routes, boxes, memo: dict):
    """少ないほどよい: (線が箱の文字を横切る数, 端の違う線どうしが重なる組の数, 重なる長さ, 分かれた後にまた重なる組の数, 交わる組の数) と、
    端の違う重なる組の一覧。memo: 道（と 2 本の組）ごとの結果の控え（ずらす所を試すたびに、動かない道は数え直さない）。"""
    near, run = Pt(OVERLAP_NEAR_PT), Pt(OVERLAP_RUN_PT)
    keys = [(r["from"], r["to"], tuple(r["pts"])) for r in routes]

    def pair(a, b):
        same_from, same_to = a[0] == b[0], a[1] == b[1]
        over = _overlaps_outside(a[2], b[2], same_from, same_to, near, run)
        if same_from or same_to:
            return 0, 0.0, int(over), 0
        segs_a, segs_b = list(zip(a[2], a[2][1:])), list(zip(b[2], b[2][1:]))
        length = sum(sp[2] - sp[1] for x in segs_a for y in segs_b for sp in [_shared_span(x, y, near)] if sp) if over else 0.0
        return int(over), length, 0, int(any(_segs_cross(x, y) for x in segs_a for y in segs_b))

    hits, bad, length, again, cross = 0, [], 0.0, 0, 0
    for i, a in enumerate(keys):
        if a not in memo:
            memo[a] = len(_through(routes[i], boxes))
        hits += memo[a]
        for j in range(i + 1, len(keys)):
            k = (a, keys[j])
            if k not in memo:
                memo[k] = pair(a, keys[j])
            over, n_, ag, cr = memo[k]
            if over:
                bad.append((i, j))
            length, again, cross = length + n_, again + ag, cross + cr
    return (hits, len(bad), length, again, cross), bad


def _over_frame(pts, frame) -> float:
    """道の点が、図の枠の内側（縁から DETOUR_INSET_X・DETOUR_INSET_Y）より外へ出る幅。"""
    left, top, right, bottom = frame[:4]
    return max(max(left + DETOUR_INSET_X - x, x - right + DETOUR_INSET_X, top + DETOUR_INSET_Y - y, y - bottom + DETOUR_INSET_Y, 0) for x, y in pts)


def separate_lines(routes, boxes, frame=None):
    """業務フローの端の違う線どうし（出る所も入る所も違う）が重なって走る所を、どちらかの線分を横にずらして分ける。
    routes: [{"from","to","from_side","to_side","pts"}]。boxes: id → 箱（図形の一覧の dict）。返す: 道の一覧（動かした道は "moved"）。
    重なりが無ければ何も動かさない。枝分かれの幹と合流はまとめて動かすので、形は変わらない。
    ずらす幅は小さい方を選び、同じなら入る線（矢じりの側の線分）を動かして、出る線の位置（辺の中央）を残す。
    frame（左, 上, 右, 下, …）があれば、線を図の枠の外（区分の帯・レーン名の列）の方へはずらさない。"""
    run = Pt(OVERLAP_RUN_PT)
    memo: dict = {}
    for _ in range(4 * len(routes)):
        score, bad = _line_score(routes, boxes, memo)
        if not bad:
            break
        best = None
        for i, j in bad:
            for x, y in ((i, j), (j, i)):
                pts = routes[x]["pts"]
                for k in range(len(pts) - 1):
                    seg = (pts[k], pts[k + 1])
                    spans = [_shared_span(seg, o, Pt(OVERLAP_NEAR_PT)) for o in zip(routes[y]["pts"], routes[y]["pts"][1:])]
                    if not any(sp and sp[2] - sp[1] > run for sp in spans):
                        continue
                    inner = 0 if k == len(pts) - 2 else 1 if k else 2   # 入る線の端 → 途中 → 出る線の端の順に選ぶ
                    for step in (v for n_ in NUDGE_STEPS for v in (n_, -n_)):
                        new = _moved(routes, boxes, x, k, Pt(step))
                        # 箱の文字を新しく横切る道は選ばない
                        if new is None or any(n_.get("moved") and not _through(n_, boxes) <= _through(o, boxes) for n_, o in zip(new, routes)):
                            continue
                        if frame and any(n_.get("moved") and _over_frame(n_["pts"], frame) > _over_frame(o["pts"], frame) + 1 for n_, o in zip(new, routes)):
                            continue
                        sc = _line_score(new, boxes, memo)[0]
                        key = (sc, abs(step), inner)
                        if sc < score and (best is None or key < best[0]):
                            best = (key, new)
        if best is None:
            break
        routes = best[1]
    return routes


# ---------------------------------------------------------------- 箱を横切る線を、箱の間の通り道で引き直す
DETOUR_MARGIN = Pt(1)       # 引き直す線は、箱の外形からこれより離す
DETOUR_BEND = 15.0          # 道を選ぶときの重み（長さ 1pt を 1 とする）: 曲がり 1 つ
DETOUR_CROSS = 300.0        # 　ほかの線と交わる 1 か所
DETOUR_OVERLAP = 2000.0     # 　端の違う線と重なって走る 1 か所
DETOUR_SIDE = 10.0          # 　出る辺・入る辺を元と変える
DETOUR_MIXED = 300.0        # 　ほかの線が逆向きに使う辺（入る線のある辺から出る・出る線のある辺へ入る）
DETOUR_HUG = 20.0           # 　箱の縁に DETOUR_NEAR より近く沿って走る長さ 1pt
DETOUR_NEAR = Pt(3)         # 線と箱の縁の間がこれより狭いと、縁に沿って見える
DETOUR_BESIDE = 10.0         # 　出る所か入る所が同じ線と、重ならずに 4pt 未満の間で並んで走る長さ 1pt（1 本の線に見えて行き先が読めない）
DETOUR_SHORT = 500.0        # 　入る辺への最後の線分が、矢じりの長さ（NUDGE_TIP）より短い
DETOUR_INSET_Y = Pt(3)      # 引き直す線の点は、図の枠の上下の縁からこれより内側（外は区分の帯。矢じりが帯にかかる）
DETOUR_INSET_X = Pt(2)      # 　左右の縁から（1 列目の箱の左の辺へ矢じりの長さを残して入れる幅。箱は縁から約 6.5pt）
_OUT = {"top": (0, -1), "bottom": (0, 1), "left": (-1, 0), "right": (1, 0)}


def _corridors(spans, lo, hi) -> list:
    """lo〜hi のうち、spans（箱のある区間）の無い所ごとに、1/4・1/2・3/4 の位置。"""
    free, cur = [], lo
    for a, b in sorted(spans):
        if a > cur:
            free.append((cur, min(a, hi)))
        cur = max(cur, b)
    if hi > cur:
        free.append((cur, hi))
    return [int(a + (b - a) * f) for a, b in free if b - a > 2 * DETOUR_MARGIN for f in (0.25, 0.5, 0.75)]


def _hug(u, v, box) -> float:
    """線分 u-v が、箱の縁と平行に DETOUR_NEAR より近く沿って走る長さ。"""
    k = 0 if abs(u[1] - v[1]) < 1 else 1   # 線分の向き（0=横）
    at, size = (box["x"], box["y"]), (box["w"], box["h"])
    o = 1 - k
    if min(abs(u[o] - at[o]), abs(u[o] - at[o] - size[o])) >= DETOUR_NEAR:
        return 0
    return max(0, min(max(u[k], v[k]), at[k] + size[k]) - max(min(u[k], v[k]), at[k]))


def _passes(u, v, p, q) -> bool:
    """線分 u→v が、直角に向き合う線分 p-q を通り抜けるか（通り道の点の上で交わるときも、着いた側で 1 回だけ数える）。"""
    k = 0 if abs(u[1] - v[1]) < 1 else 1   # 進む向きの軸
    o = 1 - k
    if abs(p[k] - q[k]) >= 1 or abs(p[o] - q[o]) < 1 or not min(p[o], q[o]) < u[o] < max(p[o], q[o]):
        return False
    return min(u[k], v[k]) < p[k] < max(u[k], v[k]) or p[k] == v[k]


def _passes_same(u, v, p, q, straight) -> bool:
    """端の同じ線との交わり。合流・分かれ（線の上で曲がる）は数えず、通り抜けるときだけ数える。straight: u まで v と同じ向きで来た。"""
    k = 0 if abs(u[1] - v[1]) < 1 else 1
    o = 1 - k
    if abs(p[k] - q[k]) >= 1 or abs(p[o] - q[o]) < 1 or not min(p[o], q[o]) < u[o] < max(p[o], q[o]):
        return False
    return min(u[k], v[k]) < p[k] < max(u[k], v[k]) or (straight and abs(p[k] - u[k]) < 1)


def _find_path(route, others, boxes, frame, used, rects, labels=()):
    """route の両端の箱を結ぶ、rects（id → 通れない矩形）を通らない一番よい道。frame: (左, 上, 右, 下, レーンの境の y)。
    道の点は図の枠の内側に限る。枠に近くて矢じりの長さが取れない辺・出られない辺は使わず、別の辺を選ぶ。
    used: (出る辺の使用, 入る辺の使用)。返す: (点の列, 出る辺, 入る辺)。道が無ければ None。"""
    a, b = boxes[route["from"]], boxes[route["to"]]
    left, top, right, bottom, borders = frame
    near, pt_ = Pt(OVERLAP_NEAR_PT), Pt(1)
    tip = NUDGE_TIP + Pt(0.1)   # 入る辺の手前で、矢じりの長さを残して曲がれる通り道
    lo, hi = (left + DETOUR_INSET_X, top + DETOUR_INSET_Y), (right - DETOUR_INSET_X, bottom - DETOUR_INSET_Y)

    def inside(p):
        return all(lo[k] <= p[k] <= hi[k] for k in (0, 1))

    starts = {s: p for s in _OUT for p in [_site_d(a, s)] if inside(p)}
    goals, tips = {}, {}
    for s_, (dx, dy) in _OUT.items():
        q = _site_d(b, s_)
        t = (q[0] + dx * tip, q[1] + dy * tip)
        if inside(q) and inside(t):
            goals[s_], tips[s_] = q, t
    axes = []
    for k, (pos, size, edge) in enumerate((("x", "w", (left, right)), ("y", "h", (top, bottom)))):
        free = set(_corridors([(c[pos], c[pos] + c[size]) for c in boxes.values()], *edge)) | {t[k] for t in tips.values()}
        axes.append(sorted({v for v in free if lo[k] <= v <= hi[k]} | {p[k] for p in (*starts.values(), *goals.values())}))
    xs, ys = axes
    ix = {v: i for i, v in enumerate(xs)}
    iy = {v: i for i, v in enumerate(ys)}
    osegs = [(o, seg) for o in others for seg in zip(o["pts"], o["pts"][1:])]

    def on_port(u, v, port, side):
        """線分 u-v が、port から辺の外へ出る向きの直線の上にあるか（自分の箱の端の線分）。"""
        dx, dy = _OUT[side]
        return all((abs(q[0] - port[0]) < 1 and (q[1] - port[1]) * dy >= 0) if dx == 0
                   else (abs(q[1] - port[1]) < 1 and (q[0] - port[0]) * dx >= 0) for q in (u, v))

    memo: dict = {}

    def seg_cost(u, v):
        """線分の重み（箱を除く）。"""
        k = (u, v) if u < v else (v, u)
        if k not in memo:
            c = _length(u, v) / pt_
            if abs(u[1] - v[1]) < 1:   # レーンの境の線から離れるほどよい。図の外枠（区分の帯の下・図の下の端）は線が枠に見えるので、もっと避ける
                for n_, by in enumerate(borders):
                    d = abs(u[1] - by)
                    if d < Pt(4):
                        c += (3 if n_ in (0, len(borders) - 1) else 1.5) * (1 - d / Pt(4)) * _length(u, v) / pt_
            else:   # レーン名の列の縁と図の右の端も、図の外枠と同じだけ避ける
                d = min(abs(u[0] - left), abs(u[0] - right))
                if d < Pt(4):
                    c += 3 * (1 - d / Pt(4)) * _length(u, v) / pt_
            c += DETOUR_HUG * sum(_hug(u, v, bx) for bx in boxes.values()) / pt_
            for o, (p_, q_) in osegs:
                same = o["from"] == route["from"] or o["to"] == route["to"]
                sp = _shared_span((u, v), (p_, q_), Pt(4))
                if sp and sp[2] - sp[1] > 100:
                    off = 1 - sp[0]
                    apart = abs(u[off] - p_[off])
                    if same:   # 幹・合流は同じ所を走ってよい。ずれて並ぶと 1 本の線に見える
                        if apart >= 100:
                            c += DETOUR_BESIDE * (sp[2] - sp[1]) / pt_
                    elif apart < near:
                        c += DETOUR_OVERLAP
                    else:
                        c += 0.5 * (sp[2] - sp[1]) / pt_
            c += DETOUR_CROSS * sum(_cross((u, v), r) for r in labels)
            memo[k] = c
        return memo[k]

    def side_cost(side, orig, mine, theirs, box):
        return (0 if side == orig else DETOUR_SIDE) + (DETOUR_MIXED if (box, side) in theirs else 0) + (0 if (box, side) not in mine or side == orig else DETOUR_SIDE)

    outs, ins = used
    heap, best, seq = [], {}, 0
    for fs, p_ in starts.items():
        st = (ix[p_[0]], iy[p_[1]], _OUT[fs], fs)
        cost = side_cost(fs, route["from_side"], outs, ins, route["from"])
        best[st] = (cost, None)
        seq += 1
        heapq.heappush(heap, (cost, seq, st))
    goal_at = {(ix[q[0]], iy[q[1]]): ts for ts, q in goals.items()}
    done = None
    while heap:
        cost, _, st = heapq.heappop(heap)
        if st == "goal":
            break
        if cost > best[st][0]:
            continue
        i, j, d, fs = st
        u = (xs[i], ys[j])
        ts = goal_at.get((i, j))
        if ts and d == (-_OUT[ts][0], -_OUT[ts][1]):
            total = cost + side_cost(ts, route["to_side"], ins, outs, route["to"])
            if done is None or total < done[0]:
                done = (total, st, ts)
                seq += 1
                heapq.heappush(heap, (total, seq, "goal"))
        at_start = best[st][1] is None
        for nd in _OUT.values():
            if nd == (-d[0], -d[1]) or (at_start and nd != d):
                continue
            ni, nj = i + nd[0], j + nd[1]
            if not (0 <= ni < len(xs) and 0 <= nj < len(ys)):
                continue
            v = (xs[ni], ys[nj])
            blocked = False
            for bid, r in rects.items():
                if _cross((u, v), r):
                    if (bid == route["from"] and on_port(u, v, starts[fs], fs)) or (
                            bid == route["to"] and any(on_port(u, v, q, s_) for s_, q in goals.items())):
                        continue
                    blocked = True
                    break
            if blocked:
                continue
            straight = nd == d and not at_start
            c = cost + seg_cost(u, v) + (DETOUR_BEND if nd != d else 0) + DETOUR_CROSS * sum(
                (_passes(u, v, p_, q_) if o["from"] != route["from"] and o["to"] != route["to"]
                 else 0.5 * _passes_same(u, v, p_, q_, straight)) for o, (p_, q_) in osegs)
            if nd != d and any(nd == (-_OUT[s_][0], -_OUT[s_][1]) and (abs(u[0] - q[0]) < 1 or abs(u[1] - q[1]) < 1) and _length(u, q) < NUDGE_TIP
                               for s_, q in goals.items()):
                c += DETOUR_SHORT
            nst = (ni, nj, nd, fs)
            if nst not in best or c < best[nst][0]:
                best[nst] = (c, st)
                seq += 1
                heapq.heappush(heap, (c, seq, nst))
    if done is None:
        return None
    _, st, ts = done
    fs, pts = st[3], []
    while st is not None:
        pts.append((xs[st[0]], ys[st[1]]))
        st = best[st][1]
    return _collapse(pts[::-1]), fs, ts


def detour_lines(routes, boxes, frame, labels=()):
    """箱の文字の所を横切る道（_through）を、箱と箱の間の通り道（列の間・段の間）を通る道に引き直す。
    出る辺・入る辺も変えてよい。横切らない道は動かさない。まず箱の外形を避け、道が無ければ文字の所だけを避ける。
    labels: [((出る箱, 入る箱), 矩形)] 条件の札の置く予定の所（引き直さない線の札は、なるべく横切らない）。
    返す: 道の一覧（引き直した道は "detoured"）。"""
    routes = [dict(r) for r in routes]
    bad = [i for i, r in enumerate(routes) if _through(r, boxes)]
    pending = set(bad)
    wide = {k: (b["x"] - DETOUR_MARGIN, b["y"] - DETOUR_MARGIN, b["x"] + b["w"] + DETOUR_MARGIN, b["y"] + b["h"] + DETOUR_MARGIN) for k, b in boxes.items()}
    narrow = {k: _box_rect_d(b) for k, b in boxes.items()}
    for i in bad * 2:   # 2 回目は、引き直した道が出そろった所で選び直す
        r = routes[i]
        others = [o for j, o in enumerate(routes) if j != i and j not in pending]
        rest = [o for j, o in enumerate(routes) if j != i]
        used = ({(o["from"], o["from_side"]) for o in rest}, {(o["to"], o["to_side"]) for o in rest})
        kept = {(o["from"], o["to"]) for o in others}
        for rects in (wide, narrow):
            got = _find_path(r, others, boxes, frame, used, rects, [rc for k, rc in labels if k in kept and k != (r["from"], r["to"])])
            if got and not _through(dict(r, pts=got[0]), boxes):
                r.update(pts=got[0], from_side=got[1], to_side=got[2], detoured=True)
                break
        pending.discard(i)
    return routes


def keep_tips(routes, base, boxes):
    """引き直した線がどいて要らなくなったずらしのうち、矢じりの側の線分を NUDGE_TIP 以上にしていたものは、重なりや交わりが増えなければ残す。
    routes: 引き直してから separate_lines した道。base: 引き直さずに separate_lines した道（同じ並び）。引き直した道は変えない。"""
    memo: dict = {}
    for i, (r, b) in enumerate(zip(routes, base)):
        if r.get("detoured") or not b.get("moved") or not _length(*routes[i]["pts"][-2:]) < NUDGE_TIP <= _length(*b["pts"][-2:]):
            continue
        trial = routes[:i] + [dict(r, pts=b["pts"], moved=True)] + routes[i + 1:]
        if _line_score(trial, boxes, memo)[0] <= _line_score(routes, boxes, memo)[0]:
            routes = trial
    return routes


def _label_spots(pts, lw, h):
    """道に沿った、条件の札の置き場所の候補（出口の側の線分から）。横の線分は上と下、縦の線分は右と左で、
    始まりの側・中ほど・終わりの側を先に、その後で線分に沿って細かく、最後に線へ寄せて（札の余白が線にかかる所まで）。"""
    step = Inches(0.12)
    first, fine, tight = [], [], []
    for a, b in zip(pts, pts[1:]):
        across = abs(a[1] - b[1]) < 1
        k, size = (0, lw) if across else (1, h)
        lo, hi = sorted((a[k], b[k]))
        g = Inches(0.03)
        start, end = (lo + g, hi - size - g) if b[k] > a[k] else (hi - size - g, lo + g)

        def both(v, gap):
            if across:
                return [(v, a[1] - h - gap), (v, a[1] + gap)]
            return [(a[0] + gap, v), (a[0] - lw - gap, v)]
        for v in (start, (lo + hi) // 2 - size // 2, end):
            first += both(v, g)
        for v in range(int(lo - size // 2), int(hi - size // 2), int(step)):
            fine += both(v, g)
            tight += both(v, -Inches(0.02))
    return first + fine + tight


def _labels_past_fork(items, routes):
    """引き直した線の出る手順では、条件の札の候補を、同じ幹を走る線との分かれ目より先の所から試す（手前に置くと、どの線の条件か読めない）。"""
    moved = {r["from"] for r in routes if r.get("detoured")}
    for lb in items:
        if lb.get("name") != "条件" or "_own" not in lb or lb["_own"][0] not in moved:
            continue
        own = next((r for r in routes if (r["from"], r["to"]) == lb["_own"]), None)
        if own is None:
            continue
        fork = max([_trunk(own["pts"], r["pts"], Pt(OVERLAP_NEAR_PT)) for r in routes if r is not own and r["from"] == own["from"]] or [0])
        if not fork:
            continue

        def gap(c, pts):
            """点 c から道までの距離と、その所の道に沿った位置。"""
            best, at = (math.inf, 0), 0
            for a, b in zip(pts, pts[1:]):
                q = tuple(min(max(c[k], min(a[k], b[k])), max(a[k], b[k])) for k in (0, 1))
                d = math.hypot(c[0] - q[0], c[1] - q[1])
                if d < best[0]:
                    best = (d, at + _length(a, q))
                at += _length(a, b)
            return best

        def worse(spot):
            c = (spot[0] + lb["w"] // 2, spot[1] + lb["h"] // 2)
            d, at = gap(c, own["pts"])
            return at < fork, any(gap(c, r["pts"])[0] < d - Pt(1) for r in routes if r is not own)
        lb["_alts"] = sorted(lb["_alts"], key=worse)
        lb["x"], lb["y"] = lb["_alts"][0]


def _labels_in_frame(items, frame):
    """引き直しのある図では、条件の札の候補のうち図の枠（左, 上, 右, 下）の中のものを先に試す。
    引き直した線がどくと、区分の帯の上やレーン名の列にかかる候補が選ばれることがある。"""
    left, top, right, bottom = frame
    m = Inches(0.03)
    for lb in items:
        if lb.get("name") == "条件" and "_alts" in lb:
            lb["_alts"] = sorted(lb["_alts"], key=lambda c: not (left <= c[0] + m and top <= c[1] + m
                                                                 and c[0] + lb["w"] - m <= right and c[1] + lb["h"] - m <= bottom))
            lb["x"], lb["y"] = lb["_alts"][0]


def flow_sides(nodes, edges, keys):
    """線の出る辺・入る辺を決める。返す: [(線, 出る辺, 入る辺, 同じ辺から 2 本目か)]。
    前へは右 → 左。同じレーンで間に箱がある・右が使用済みなら上（上が使われていれば下）を回る。差し戻しは下 → 下。
    別のレーンは下・上 → 左（同じ列なら下 → 上の縦の短い線）。入りの印の縦の線を先に決め、その辺を出口に使わない。"""
    pos = {n["id"]: (n["col"], keys.index(n["lane"]["key"])) for n in nodes}
    pos_y = {n["id"]: (-1 if n.get("_above") else 0) for n in nodes}   # 箱の上に重ねた印は上
    vin = {n["id"] for n in nodes if n.get("kind") == "offpage" and n.get("_in_to")}

    def order(e):
        if e["from"] not in pos or e["to"] not in pos:
            return 3
        (c1, l1), (c2, l2) = pos[e["from"]], pos[e["to"]]
        if e["from"] in vin and c1 == c2:
            return 0
        return 1 if (not e.get("back") and l1 == l2 and c2 > c1) else 2
    used, outs, out = {}, {}, []   # used: 使った辺（出入り）、outs: 出口に使った辺
    for e in sorted(edges, key=order):
        if e["from"] not in pos or e["to"] not in pos:
            continue
        (c1, l1), (c2, l2) = pos[e["from"]], pos[e["to"]]
        uf, ut = used.setdefault(e["from"], set()), used.setdefault(e["to"], set())
        if e.get("back") and c2 <= c1:   # 手順の順で戻る線でも、図の上で右へ進むなら前へ進む線と同じに引く
            fs, ts = "bottom", "bottom"
            if "bottom" in outs.get(e["to"], set()) and "left" not in ut and c2 < c1:   # 行き先の下の辺が出口: 左の辺から入れる（入りと出が同じ角に重ならない）
                ts = "left"
        elif l1 == l2 and c1 == c2:   # 行き先の箱の上に重ねた入りの印: 短い縦の線
            fs, ts = ("bottom", "top") if pos_y.get(e["from"], 0) <= pos_y.get(e["to"], 0) else ("top", "bottom")
        elif l1 == l2:
            between = any(p_[1] == l1 and min(c1, c2) < p_[0] < max(c1, c2) for p_ in pos.values())
            if "right" not in uf and not between:
                fs, ts = "right", "left"
            else:   # 上を回る。上が使われていれば下を回る
                fs = ts = "bottom" if ("top" in uf or "top" in ut) else "top"
        else:
            fs0, tside = ("bottom", "top") if l2 > l1 else ("top", "bottom")
            lo_l, hi_l = sorted((l1, l2))

            def clear(lane, cols):
                cols = set(cols)
                return not any(p_[1] == lane and p_[0] in cols for p_ in pos.values())
            mids = range(lo_l + 1, hi_l)
            if c2 > c1 and "right" not in uf and clear(l1, range(c1 + 1, c2)) and (
                    c2 - c1 == 1 or all(clear(k, range(c1 + 1, c2)) for k in range(lo_l, hi_l + 1))):
                fs, ts = "right", "left"   # 右 → 折れ → 左（通る所に箱が無い）
            elif c2 > c1 and fs0 not in uf and all(clear(k, [c1]) for k in mids) and clear(l2, range(c1, c2)):
                fs, ts = fs0, "left"       # 先に縦、行き先のレーンを横に
            elif c2 > c1 and "right" not in uf and tside not in outs.get(e["to"], set()) and clear(l1, range(c1 + 1, c2 + 1)) and all(clear(k, [c2]) for k in mids):
                fs, ts = "right", tside    # 出るレーンを横に、行き先の列で縦に入る
            else:
                fs, ts = fs0, "left"
                if fs in uf or ("right" not in uf and c2 > c1):
                    fs = "right" if "right" not in uf else fs
                if c1 == c2 and fs in ("bottom", "top"):   # 同じ列の上下: 縦の短い線で行き先の上（下）の辺に入れる（箱の中を通らない）
                    ts = tside
        again = fs in uf
        uf.add(fs)
        ut.add(ts)
        outs.setdefault(e["from"], set()).add(fs)
        out.append((e, fs, ts, again))
    return out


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
    heads = {l["key"]: max(Inches(0.45), Inches(0.06) + _role_h(l, lane_w) + (text_h(_sub_line(l), lane_w - Inches(0.43), 10, pad=Inches(0.04)) if _sub_line(l) else 0)
                           + (Inches(0.1) if l.get("guess") else 0))   # 推定の札は ID と同じ行（札の方が少し高い）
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
    # 上を回る線も同じ: 通り道を線の下（上）にある箱の上にだけ取る。条件の札があれば札の分も（札は線の外側に置く）
    sides = flow_sides(nodes, edges, keys)
    chan, tchan = {}, {}
    uoff, placed = {}, {}   # 同じレーン・同じ側で列の範囲が重なる回る線は、外へ段をずらす（線どうしが重なって行き先が読めなくなる）
    for i_, (e, fs, ts, _) in enumerate(sides):
        if (fs == ts and fs in ("top", "bottom")) or (fs == "bottom" and ts == "left" and e.get("back")):
            lo_, hi_ = sorted((colof[e["from"]], colof[e["to"]]))
            pl = placed.setdefault((lanek[e["from"]], fs), [])
            off = max([o + st for lo2, hi2, o, st in pl if lo2 <= hi_ and lo_ <= hi2] or [0])
            step = U_GAP + (U_LABEL if e.get("label") else 0)
            pl.append((lo_, hi_, off, step))
            uoff[i_] = off
            need = off + step
            d_ = chan if fs == "bottom" else tchan
            for n in nodes:
                if n["lane"]["key"] == lanek[e["from"]] and lo_ <= n["col"] <= hi_:
                    d_[n["id"]] = max(d_.get(n["id"], 0), need)
    lane_hs, centers = [], {}
    for l in lanes:
        ln_ = [n for n in nodes if n["lane"]["key"] == l["key"]]
        A = max([sizes[n["id"]][1] / 2 + tchan.get(n["id"], 0) for n in ln_ if not n.get("_above")]
                + [sizes[n["_above"]][1] / 2 + STACK_GAP + sizes[n["id"]][1] + tchan.get(n["id"], 0) for n in ln_ if n.get("_above")] or [0])
        B = max([sizes[n["id"]][1] / 2 + chan.get(n["id"], 0) for n in ln_] or [0])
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
                      "text": role_text(l, lane_w), "pt": 10, "color": "ink", "bold": True})
        if _sub_line(l):
            items.append({"type": "text", "x": x + Inches(0.32), "y": lys[i] + Inches(0.03) + rh_, "w": lane_w - Inches(0.34),
                          "h": text_h(_sub_line(l), lane_w - Inches(0.43), 10, pad=Inches(0.04)), "text": _sub_line(l), "pt": 10})
        if l.get("guess"):  # 担当を文から推した: ID にくっつけず、ID の右に小さな札
            sl = _sub_line(l)
            items.append({"type": "tag", "x": x + Inches(0.32) + (label_w(sl, 10) + Inches(0.06) if sl else 0), "y": lys[i] + Inches(0.03) + rh_, "text": "推定"})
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
        if lab != name and est_lines(lab, bx2 - bx - Inches(0.1), 10) > 1:   # 帯は 1 行の高さ。「（続き）」が入らなければ名前だけ（題に「続き」がある）
            lab = name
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
        if n.get("_above"):   # 行き先の箱の上の隙間
            ny = int(lys[li] + centers[n["lane"]["key"]] - sizes[n["_above"]][1] / 2 - STACK_GAP - nh)
        style = {"start": "start", "end": "end"}.get(n["kind"], "tbd" if n["tbd"] else "node")
        role = {"start": "開始", "end": "終了", "decision": "分岐", "offpage": "別の枚"}.get(n["kind"], "手順")
        tw_ = {"diamond": int(cw * 0.5) - Inches(0.12), "terminator": int(cw * 0.78) - Inches(0.1), "external": int(cw * 0.75) - Inches(0.12)}.get(shape, cw - Inches(0.1))
        bl = box_lines(n)   # 行頭に閉じ括弧が落ちないよう、見積もりと同じ幅で折り目を決める
        bl = [kinsoku(bl[0], tw_, pt)] + bl[1:] if isinstance(bl, list) else kinsoku(bl, tw_, pt)
        node = {"type": "node", "id": n["id"], "role": role, "x": nx, "y": ny, "w": cw, "h": nh, "shape": shape, "pt": pt, "text": bl, "style": style}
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
    nodeit = {it["id"]: it for it in items if it["type"] == "node" and it.get("id") in colof}
    placed_segs = []   # (線の両端の id, 線分) 線どうしの交差を避けるのに使う
    exits_ = {}
    for e, fs, ts, _ in sides:
        exits_.setdefault(e["from"], set()).add(fs)
    for i_, (e, fs, ts, again) in enumerate(sides):
        via = None
        a_, b_ = nodeit.get(e["from"]), nodeit.get(e["to"])
        if a_ is not None and b_ is not None and lanek[e["from"]] != lanek[e["to"]] and colof[e["to"]] > colof[e["from"]]:
            # 別のレーンへ前に進む線: 箱を横切らない道の中から、ほかの線と交わらない道を選ぶ（無ければ交わりの少ない道）
            fs0, tside = ("bottom", "top") if keys.index(lanek[e["to"]]) > keys.index(lanek[e["from"]]) else ("top", "bottom")
            cands = [(fs, ts)] + [c for c in (("right", "left"), (fs0, "left"), ("right", tside)) if c != (fs, ts)
                                  and (c[0] not in exits_.get(e["from"], set()) or c[0] == fs) and c[1] not in exits_.get(e["to"], set())]
            boxes_ = [it for k_, it in nodeit.items() if k_ not in (e["from"], e["to"])]

            def score(c):
                pts = route_points(a_, b_, c[0], c[1])
                sg = list(zip(pts, pts[1:]))
                if any(_cross(g, _box_rect_d(bx)) for g in sg for bx in boxes_):
                    return None
                return sum(1 for ends, g2 in placed_segs if ends[0] != e["from"] and ends[1] != e["to"] for g in sg if _segs_cross(g, g2))
            sc = [(score(c), k_, c) for k_, c in enumerate(cands)]
            ok_ = [x_ for x_ in sc if x_[0] is not None]
            if ok_:
                best = min(ok_)
                if best[2] != (fs, ts):
                    exits_[e["from"]].discard(fs)
                    fs, ts = best[2]
                    exits_[e["from"]].add(fs)
        if ((fs == ts and fs in ("top", "bottom")) or (fs == "bottom" and ts == "left" and e.get("back"))) and lanek[e["from"]] == lanek[e["to"]]:   # 回る高さは、間の箱も全部よける。重なる線は段をずらす
            lo_, hi_ = sorted((colof[e["from"]], colof[e["to"]]))
            span = [nodeit[n["id"]] for n in nodes if n["lane"]["key"] == lanek[e["from"]] and lo_ <= n["col"] <= hi_ and n["id"] in nodeit]
            via = (min(it["y"] for it in span) - Inches(0.2) - uoff.get(i_, 0)) if fs == "top" else (max(it["y"] + it["h"] for it in span) + Inches(0.2) + uoff.get(i_, 0))
        items.append({"type": "edge", "from": e["from"], "to": e["to"], "from_side": fs, "to_side": ts, "via": via,
                      "name": ("戻る線:" if e.get("back") else "線:") + f"{e['from']}→{e['to']}"})
        if a_ is not None and b_ is not None:
            pts_ = route_points(a_, b_, fs, ts, via)
            placed_segs += [((e["from"], e["to"]), g) for g in zip(pts_, pts_[1:])]
        if e.get("label"):  # 条件のラベルは出口のすぐ脇に置く
            src = next(it for it in items if it.get("id") == e["from"] and it["type"] == "node")
            lw = label_w(e["label"], 10)
            dst = next((it for it in items if it.get("id") == e["to"] and it["type"] == "node"), None)
            if again and dst is not None and ts == "left":   # 2 本目は行き先の入口の手前（矢じりの上）に置く
                lx, ly = dst["x"] - lw - Inches(0.04), dst["y"] + dst["h"] // 2 - Inches(0.28)
            elif fs == "right":  # ひし形の右の角のすぐ上（角の近くは空いている）から
                lx, ly = src["x"] + src["w"] - (Inches(0.08) if src.get("shape") == "diamond" else -Inches(0.02)), src["y"] + src["h"] // 2 - Inches(0.28)
            elif fs == ts and fs in ("top", "bottom"):   # 回る線: 札は横の線の外側（上を回れば上、下なら下）に、縦の線の右に少し離して
                my_ = via if via is not None else ((min(src["y"], dst["y"]) - Inches(0.2)) if fs == "top" else (max(src["y"] + src["h"], dst["y"] + dst["h"]) + Inches(0.2)))
                lx = src["x"] + src["w"] // 2 + Inches(0.08)
                if dst["x"] + dst["w"] // 2 < src["x"] + src["w"] // 2:   # 左へ回る線は、札も縦の線の左（横の線に沿う側）
                    lx = src["x"] + src["w"] // 2 - Inches(0.08) - lw
                ly = (my_ - Inches(0.3)) if fs == "top" else (my_ + Inches(0.04))
            elif fs == "bottom":
                lx, ly = src["x"] + src["w"] // 2 + Inches(0.05), src["y"] + src["h"] + Inches(0.06)   # レーンの境の線に重ねない
            else:
                lx, ly = src["x"] + src["w"] // 2 + Inches(0.05), src["y"] - Inches(0.26)
            px_, py_ = _site_d(src, fs)
            H_ = Inches(0.26)
            alts = [(lx, ly),   # 決めた所が線・箱・ほかの札に重なれば、出口のまわりの別の所へ（上下・左右を入れ替える）
                    (px_ - Inches(0.08), py_ + Inches(0.02)), (px_ - Inches(0.08), py_ - Inches(0.28)),
                    (px_ + Inches(0.05), py_ - H_ - Inches(0.02)), (px_ - lw - Inches(0.05), py_ - H_ - Inches(0.02)),
                    (px_ + Inches(0.05), py_ + Inches(0.04)), (px_ - lw - Inches(0.05), py_ + Inches(0.04)),
                    (px_ + Inches(0.05), py_ - 2 * H_ - Inches(0.04)), (px_ - lw - Inches(0.05), py_ - 2 * H_ - Inches(0.04))]
            items.append({"type": "text", "x": lx, "y": ly, "w": lw, "h": H_, "text": e["label"], "pt": 10, "bold": True, "color": "ink", "name": "条件",
                          "_alts": alts, "_own": (e["from"], e["to"])})
    # 端の違う線どうしが重なる所は、線を横にずらす（出る所・入る所の辺の上の位置か、途中の通り道の位置）
    lines_ = [it for it in items if it["type"] == "edge" and it["from"] in nodeit and it["to"] in nodeit]
    routes = [{"from": it["from"], "to": it["to"], "from_side": it["from_side"], "to_side": it["to_side"],
               "pts": _collapse(route_points(nodeit[it["from"]], nodeit[it["to"]], it["from_side"], it["to_side"], it["via"]))} for it in lines_]
    if not probe:   # 高さを見積もるだけの呼び出しでは引き直さない（引き直しても高さは変わらない）
        frame = (x + lane_w, y, x + w, cur, lys + [cur])
        spots_ = [(lb["_own"], (lb["x"], lb["y"], lb["x"] + lb["w"], lb["y"] + lb["h"])) for lb in items if lb.get("name") == "条件" and "_own" in lb]
        drawn = detour_lines(routes, nodeit, frame, spots_)
        if any(r.get("detoured") for r in drawn):
            routes = keep_tips(separate_lines(drawn, nodeit, frame), separate_lines(routes, nodeit), nodeit)
        else:
            routes = separate_lines(drawn, nodeit)
    for it, r in zip(lines_, routes):
        if r.get("detoured"):
            it.update(from_side=r["from_side"], to_side=r["to_side"], via=None)
        for lb in items:   # 条件の札の置き場所に、道に沿った所を足す（引き直した線はそこを先に試す）
            if lb.get("name") == "条件" and lb.get("_own") == (r["from"], r["to"]):
                spots = _label_spots(r["pts"], lb["w"], lb["h"])
                if r.get("detoured"):
                    lb["x"], lb["y"] = spots[0]
                    lb["_alts"] = spots + lb["_alts"]
                else:
                    lb["_alts"] = lb["_alts"] + spots
        if r.get("moved") or r.get("detoured"):
            it["pts"] = r["pts"]
    _labels_past_fork(items, routes)
    if any(r.get("detoured") for r in routes):
        _labels_in_frame(items, (x + lane_w, y, x + w, cur))
    placed_segs = [((r["from"], r["to"]), g) for r in routes for g in zip(r["pts"], r["pts"][1:])]
    # 札の置き直し: 線（全部引いた後）・箱の文字の所・先に置いた札に重ならない最初の所
    boxes_all = list(nodeit.values())
    thick_ = [(it["x1"], it["y1"] - Pt(2), it["x2"], it["y2"] + Pt(2)) for it in items if it.get("name") == "社外と社内の境"]
    fixed_ = []
    for it in items:
        if it.get("name") != "条件" or "_alts" not in it:
            continue
        m_ = Inches(0.03)
        ok_ = []   # 重ならない所。ひし形の斜めの辺にもかからない所を先に選び、無ければ最初の所
        for ax, ay in it["_alts"]:
            r_ = (ax + m_, ay + m_, ax + it["w"] - m_, ay + it["h"] - m_)
            if any(_cross(g, r_) for _, g in placed_segs):
                continue
            if any(_overlap(r_, _box_rect_d(bx)) for bx in boxes_all) or any(_overlap(r_, f_) for f_ in fixed_ + thick_):
                continue
            ok_.append((ax, ay))
            if (ax, ay) == it["_alts"][0] or not any(_in_diamond(r_, bx) for bx in boxes_all):
                ok_ = [(ax, ay)]
                break
        if ok_:
            it["x"], it["y"] = ok_[0]
        fixed_.append((it["x"], it["y"], it["x"] + it["w"], it["y"] + it["h"]))
        it.pop("_alts", None)
        it.pop("_own", None)
    return items, cur - y0_band


def _in_diamond(r, box) -> bool:
    """四角 r が、ひし形の箱（中の文字の所だけでなく斜めの辺まで）にかかるか。"""
    if box.get("shape") != "diamond":
        return False
    a, b = box["w"] / 2, box["h"] / 2
    cx, cy = box["x"] + a, box["y"] + b
    near = lambda c, lo, hi: min(max(c, lo), hi) - c  # noqa: E731
    return abs(near(cx, r[0], r[2])) / a + abs(near(cy, r[1], r[3])) / b < 1


def _overlap(r1, r2) -> bool:
    return r1[0] < r2[2] and r2[0] < r1[2] and r1[1] < r2[3] and r2[1] < r1[3]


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
        outs_ = {}   # 同じレーンで行き先の印（「2 枚目へ」）が同じなら 1 つにまとめる
        for e in edges:  # 段・枚をまたぐ線は印でつなぐ
            if e["from"] in ids and e["to"] not in ids:
                tgt = next(n for n in nodes if n["id"] == e["to"])
                src = next(n for n in pn if n["id"] == e["from"])
                txt = mark(next(n["col"] for n in nodes if n["id"] == e["from"]), tgt["col"], True)
                key = (src["lane"]["key"], txt)
                oid = outs_.get(key) or f"off:{e['from']}>{e['to']}"
                if key not in outs_:
                    outs_[key] = oid
                    extra.append(dict(kind="offpage", id=oid, lane=src["lane"], col=last + 1, tbd=False, phase=src.get("phase"), text=txt))
                pe.append(dict(e, to=oid, back=False, label=e.get("label") if not e.get("back") else e.get("label")))
            elif e["to"] in ids and e["from"] not in ids:
                srcn = next(n for n in nodes if n["id"] == e["from"])
                tgt = next(n for n in pn if n["id"] == e["to"])
                txt = mark(srcn["col"], next(n["col"] for n in nodes if n["id"] == e["to"]), False)
                key = ("in", tgt["lane"]["key"], txt, e["to"])   # 入ってくる印は行き先の手順ごと（同じ手順へ複数から来ても 1 つ）
                oid = outs_.get(key) or f"off:{e['from']}<{e['to']}"
                if key not in outs_:
                    outs_[key] = oid
                    extra.append(dict(kind="offpage", id=oid, lane=tgt["lane"], col=0, tbd=False, phase=tgt.get("phase"), text=txt, _in_to=e["to"]))
                pe.append(dict({k: v for k, v in e.items() if k != "label"}, **{"from": oid}, back=False))
        allp = pn + extra
        used = set()
        lkeys = [l["key"] for l in lanes]
        for n in sorted(allp, key=lambda n: (n["kind"] == "offpage", n["col"])):
            if n.get("_in_to"):   # 入りの印は行き先の手順のすぐ上か下（同じ列の空き）に置き、短い縦の線で入れる。他の箱の前を横切らない
                t_ = next(m for m in allp if m["id"] == n["_in_to"])
                li, c_ = lkeys.index(t_["lane"]["key"]), t_["col"]
                # 行き先の手順から上・下のレーンへ出入りする線がある側には置かない（その線が印の箱を縦に横切るため）
                busy = set()
                for e_ in pe:
                    o_ = e_["to"] if e_["from"] == t_["id"] else e_["from"] if e_["to"] == t_["id"] else None
                    on = next((m for m in allp if m["id"] == o_), None)
                    if on is not None and on["lane"]["key"] in lkeys and on["lane"]["key"] != t_["lane"]["key"]:
                        busy.add(1 if lkeys.index(on["lane"]["key"]) > li else -1)
                hit = None
                # 順: 線の無い側の上下のレーン → 同じレーンの左の空き（横の短い線で入れる）→ 線のある側のレーン → 箱の上の隙間
                left_free = c_ >= 1 and (c_ - 1, t_["lane"]["key"]) not in used and not any(
                    e_["to"] == t_["id"] and e_["from"] in ids for e_ in pe)
                # 段の折り返し（同じ枚の「上の段から」）は前のとおり。枚をまたぐ印だけ、線の無い側と左の空きを先に探す
                for avoid in ((busy, "left", set()) if "枚目" in str(n.get("text", "")) else (set(),)):
                    if avoid == "left":
                        if left_free:
                            hit = "left"
                            break
                        continue
                    for d in range(1, len(lkeys)):
                        for j in (li - d, li + d):
                            if (1 if j > li else -1) in avoid:
                                continue
                            if 0 <= j < len(lkeys) and (c_, lkeys[j]) not in used and all(
                                    (c_, lkeys[k]) not in used for k in range(min(li, j) + 1, max(li, j))):
                                hit = j
                                break
                        if hit is not None:
                            break
                    if hit is not None:
                        break
                if hit == "left":
                    n["lane"], n["col"] = t_["lane"], c_ - 1
                elif hit is not None:
                    n["lane"], n["col"] = next(l for l in lanes if l["key"] == lkeys[hit]), c_
                else:   # 上下のレーンに空きが無い: 行き先の箱の上の隙間に重ねて置く（同じ列・同じレーン。レーンの左端にしない）
                    n["lane"], n["col"], n["_above"] = t_["lane"], c_, t_["id"]
                    continue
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
def money_rows(rows, tax_rate=0.10):
    """rows: [(工程, 金額 or None, 金額が未定の作業の数)] → 表の行と太字の行。客先向けなので人日と単価は出さない（決定 96）。"""
    data, emph, tot_a, tot_t = [], set(), 0.0, 0
    known = any(a is not None for _, a, _ in rows)
    for i, (ph, amt, tbd) in enumerate(rows):
        tot_a += amt or 0
        tot_t += tbd
        data.append([ph, EST.sen(amt) if amt is not None else "—（金額未定）", fmt_cell(tbd) if tbd else "—"])
        if tbd:
            emph.add((i, 2))
    n = len(data)
    data.append(["合計（税抜・金額が未定の作業は含まない）", EST.sen(tot_a) if known else "—", fmt_cell(tot_t) if tot_t else "—"])
    data.append([f"消費税（{tax_rate * 100:g}%）", EST.sen(tot_a * tax_rate) if known else "—", ""])
    data.append([TAXED_ROW, EST.sen(tot_a * (1 + tax_rate)) if known else "—", ""])
    return data, emph, (n, n + 1, n + 2)


def money_note(rows, tax_rate=0.10) -> str | None:
    """money_rows の表の、切り捨てで見えなくなる円を残す注。内訳の和と合計が合わないときは、そのことも書く（升の数は動かさない）。"""
    parts = [a for _, a, _ in rows if a is not None]
    if not parts:
        return None
    tot = sum(parts)
    return "。".join(x for x in (EST.tax_note(tot * tax_rate, tot * (1 + tax_rate)),
                                EST.sum_note([(parts, tot), ([tot, tot * tax_rate], tot * (1 + tax_rate))])) if x) or None


TAXED_ROW = "合計（税込）"
MONEY_COLS = ["工程", "金額（千円・税抜）", "金額が未定の作業（件）"]
MONEY_W = [5, 2.6, 2.4]


def money_cols(rows) -> list[str]:
    """税込の行がある表は、列名に税抜と書かない（税抜・税込は行の名前で示す）。"""
    return ["工程", "金額（千円）", MONEY_COLS[2]] if any(r[0] == TAXED_ROW for r in rows) else MONEY_COLS
MONEY_A = ["l", "r", "r"]


def layout_bars(rows, x, y, w, h, unit="人日"):
    items = []
    mx = max([d for _, d, _ in rows] + [1])
    lab_w, num_w = Inches(2.6), Inches(2.9)   # 右に数の札を置く分を空ける
    bar_w = w - lab_w - num_w
    hs = [text_h(n, lab_w - Inches(0.1), SIZES["box"]) for n, _, _ in rows]
    rh = min(Inches(0.46), h // max(len(rows), 1))
    while rh > Inches(0.3) and sum(max(rh, x_) for x_ in hs) > h:   # 名前が折り返す行の分を詰める
        rh -= Inches(0.02)
    yy = y
    for i, (n, d, tbd) in enumerate(rows):
        rhi = max(rh, hs[i])   # 名前が折り返す行は高くし、次の行を下げる（名前が次の行の名前に重なった。2026-12-20 試しの写し）
        items.append({"type": "text", "x": x, "y": yy, "w": lab_w, "h": rhi, "text": n, "pt": SIZES["box"], "color": "ink", "valign": "middle"})
        bw_ = int(bar_w * d / mx) if d else 0
        by_ = yy + (rhi - rh) // 2
        if bw_:
            items.append({"type": "node", "id": f"bar{i}", "role": "棒", "x": x + lab_w, "y": by_ + Inches(0.09), "w": bw_, "h": rh - Inches(0.18), "text": "", "style": "bar"})
        gap_ = "" if unit.startswith("（") else " "
        lab = (f"{fmt_cell(d)}{gap_}{unit}" + (f"（未計上 {tbd} 行）" if tbd else "")) if (d or not tbd) else f"—（全 {tbd} 行が TBD）"
        items.append({"type": "text", "x": x + lab_w + bw_ + Inches(0.06), "y": by_, "w": num_w - Inches(0.1), "h": rh, "text": lab, "pt": SIZES["box"], "color": "ink", "valign": "middle"})
        yy += rhi
    return items


# ---------------------------------------------------------------- 「型」の見本（様式のファイルに入れる）
SAMPLE_FLOW = HERE / "templates/slides/sample-flow.yaml"
SAMPLE_COSTS = HERE / "templates/slides/sample-costs.yaml"
SAMPLE_SCHEDULE = HERE / "templates/slides/sample-schedule.yaml"


LANE_TYPE_ORDER = {"社外の人": 0, "社内の人": 1, "新しいシステム": 2, "外部のシステム": 3, "未定": 4}


def layout_overview(procs, x, y, w, h, pt=10):
    """業務の全体の流れ（HTML の process_map と同じ形）: 上に業務の矢じりの帯を左から並べ、行は担当
    （社外 → 社内 → システム → 外部 → 未定）、セルにその担当の手順の名前を順に並べる（丸数字は業務の中の手順の番号）。
    帯は業務の名前が主で、ID は灰色の 2 行目。高さを使い切る。
    procs: [{"id", "name", "next": [BP の ID], "cells": {レーンの key: [(番号, 手順の名前)]}}]。
    返す: (図形の一覧, 高さ, つながりが原本にあるか, 高さに入ったか)。"""
    items = []
    n = len(procs)
    if not n:
        return items, 0, False, True
    lanes = {}
    for p in procs:
        for k, l in p["lanes"].items():
            lanes.setdefault(k, l)
    order = sorted(lanes, key=lambda k: (LANE_TYPE_ORDER.get(lanes[k]["type"], 9), list(lanes).index(k)))

    def sub(l):  # 2 行目はシステムの ID だけ（灰色）。人は呼び名だけで ID を出さない
        return _rid(l)

    tip = Inches(0.1)
    gap = Inches(0.08)
    ids_ = [p["id"] for p in procs]
    # 隣の業務へのつながりは帯の矢じりが示す。離れた業務へは帯の 2 行目に「→ 名前」と書く（線は引かない）
    far = {p["id"]: [t for t in p["next"] if t in ids_ and ids_.index(t) != ids_.index(p["id"]) + 1] for p in procs}
    nm = {p["id"]: p["name"] for p in procs}
    head_txt = {p["id"]: [{"t": p["name"], "bold": True}, {"t": p["id"] + "".join(f" → {nm[t]}" for t in far[p["id"]]), "muted": True}] for p in procs}
    given = any(t in ids_ for p in procs for t in p["next"])

    def cell_lines(c):
        return [f"{circled(num)} {txt}".strip() for num, txt in c]

    def head_h(l, lane_w):
        sub_h = text_h(sub(l), lane_w - Inches(0.43), pt, pad=Inches(0.04)) if sub(l) else 0
        return _role_h(l, lane_w, pt) + (max(sub_h, Inches(0.3)) if l.get("guess") else sub_h) + Inches(0.06)   # 推定の札は ID と同じ行

    def band_need(p, cw):
        return sum(text_h(line_text(t), int(cw) - 2 * tip - Inches(0.08), pt, pad=0) for t in head_txt[p["id"]]) + Inches(0.08)

    def geom(lane_w):
        # 列の幅は業務ごとに変える: 帯の高さ（全ての業務で同じ）を低い方から試し、各業務がその高さに入る最小の幅の和が収まる所で決める。
        # 次に、手順の多い業務へ残りの幅を配る（セルの行数が減る）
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
                load = [max([sum(len(t) for _, t in c) for c in p["cells"].values()] or [1]) for p in procs]
                spare = room_w - sum(ws)
                widths = [wi + spare * ld / sum(load) for wi, ld in zip(ws, load)]
                break
        if widths is None:
            widths = [room_w / n] * n
        band_h = max(Inches(0.42), max(band_need(p, cw) for p, cw in zip(procs, widths)))
        colw = widths

        def cell_h(c, i):
            tw = int(colw[i] - Inches(0.1)) - Inches(0.12)
            return sum(text_h(t, tw, pt, pad=0) for t in cell_lines(c)) + Inches(0.1)
        need = {}
        for k in order:
            need[k] = max([head_h(lanes[k], lane_w), Inches(0.42)] + [cell_h(p["cells"][k], i) + Inches(0.08) for i, p in enumerate(procs) if p["cells"].get(k)])
        return {"lane_w": lane_w, "colw": colw, "band_h": band_h, "need": need, "total": band_h + gap + sum(need.values())}

    cands = [geom(Inches(lw_)) for lw_ in (1.3, 1.5, 1.7, 1.9)]
    g = next((c for c in cands if c["total"] <= h), min(cands, key=lambda c: c["total"]))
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
        rh_ = _role_h(l, lane_w, pt)
        items.append({"type": "text", "x": x + Inches(0.32), "y": ly + Inches(0.03), "w": lane_w - Inches(0.34), "h": rh_, "text": role_text(l, lane_w, pt), "pt": pt,
                      "color": "ink", "bold": True})
        if sub(l):
            items.append({"type": "text", "x": x + Inches(0.32), "y": ly + Inches(0.03) + rh_, "w": lane_w - Inches(0.34),
                          "h": text_h(sub(l), lane_w - Inches(0.43), pt, pad=Inches(0.04)), "text": sub(l), "pt": pt})
        if l.get("guess"):   # ID の右に小さな札（ID にはくっつけない）
            items.append({"type": "tag", "x": x + Inches(0.32) + (label_w(sub(l), pt) + Inches(0.06) if sub(l) else 0), "y": ly + Inches(0.03) + rh_, "text": "推定"})
        if li and LANE_TYPE_ORDER.get(lanes[order[li - 1]]["type"]) == 0 and l["type"] != "社外の人":
            items.append({"type": "rule", "x1": x, "y1": ly, "x2": x + w, "y2": ly, "w": 2.75, "name": "社外と社内の境"})
        for i, p in enumerate(procs):
            c = p["cells"].get(k)
            if not c:
                continue
            tw_ = xs[i + 1] - xs[i] - Inches(0.22)
            lines_c = cell_lines(c)
            ch = sum(text_h(t, tw_, pt, pad=0) for t in lines_c) + Inches(0.1)
            cx = xs[i] + Inches(0.05)
            items.append({"type": "node", "id": f"ov{p['id']}#{li}", "role": f"担当の手順:{p['id']}", "x": cx, "y": ly + (rh - ch) // 2, "w": xs[i + 1] - xs[i] - Inches(0.1), "h": ch,
                          "text": lines_c, "style": "tbd" if l["type"] == "未定" else "node", "pt": pt, "align": "left",
                          "inset": (Inches(0.06), Inches(0.04), Inches(0.06), Inches(0.04))})
        ly += rh
    for i in range(1, n):  # 業務の境の薄い縦線（行の下まで）
        bx = xs[i]
        items.append({"type": "rule", "x1": bx, "y1": top, "x2": bx, "y2": ly, "w": 0.75, "name": "業務の境", "dash": True, "color": "rule"})
    return items, ly - y, given, g["total"] <= h


def short_step(text, role):
    """原本に label（短い名前）が無い手順の、全体の流れ用の言い回し: 括弧書き（TBD・問合せの ID など）と、書き出しの担当（「営業事務が」）を省く。
    言葉は足さない（原本の文の一部だけ）。全文は各業務の枚と付録の表。"""
    t = str(text)
    prev = None
    while prev != t:
        prev, t = t, re.sub(r"（[^（）]*）|\([^()]*\)", "", t)
    base = re.sub(r"（[^（）]*）", "", str(role or "")).strip()
    for who in (base, "システム"):
        if who and t.startswith(who + "が"):
            t = t[len(who) + 1:]
            break
    return t.strip() or str(text)


def overview_procs(processes, shs, lane_rules=None, rfp=None, ars=None):
    """業務ごとに、担当（レーン）別の手順の名前（label、無ければ short_step）を集める。返す: (業務の一覧, label の無い手順の数)。"""
    out, derived = [], 0
    for bp in processes:
        lanes, nodes, _, _ = parse_flow(bp, shs, ars or {}, lane_rules, rfp)
        steps = [n for n in nodes if n["kind"] not in ("start", "end", "offpage")]
        cells, lmap = {}, {}
        for n_ in steps:
            k = n_["lane"]["key"]
            lmap.setdefault(k, n_["lane"])
            lab = (n_.get("src") or {}).get("label")
            derived += not lab
            cells.setdefault(k, []).append((n_.get("num"), str(lab) if lab else short_step(n_["text"], n_["lane"].get("role"))))
        nx = bp.get("next_process") or []
        out.append({"id": bp["id"], "name": str(bp.get("name", "")), "cells": cells, "lanes": lmap, "steps": len(steps),
                    "next": nx if isinstance(nx, list) else [nx]})
    return out, derived


def overview_pages(procs, x, y, w, h):
    """全体の流れを入れる: 字を 12pt から 10pt まで下げ、それでも入らなければ業務を 2 枚、3 枚… に分ける（並び順のまま。
    分け目は入る所を探し、枚ごとの業務の数がなるべくそろう所）。返す: [(図形の一覧, 業務の一覧, pt, つながり)]。"""
    import itertools
    n = len(procs)
    memo = {}

    def lay(a, z, pt):
        if (a, z, pt) not in memo:
            memo[(a, z, pt)] = layout_overview(procs[a:z], x, y, w, h, pt)
        return memo[(a, z, pt)]
    for k in range(1, max(1, n) + 1):
        for pt in ((12, 11, 10) if k == 1 else (10,)):   # 分けるのは 10pt でも入らないとき。分けた枚も 10pt（枚ごとに字の大きさを変えない）
            best = None
            for cuts in itertools.combinations(range(1, n), k - 1):
                bounds = list(zip((0,) + cuts, cuts + (n,)))
                if all(lay(a, z, pt)[3] for a, z in bounds):
                    spread = max(z - a for a, z in bounds) - min(z - a for a, z in bounds)
                    if best is None or spread < best[0]:
                        best = (spread, bounds)
            if best:
                return [(lay(a, z, pt)[0], procs[a:z], pt, lay(a, z, pt)[2]) for a, z in best[1]]
    return [(lay(i, i + 1, 10)[0], procs[i:i + 1], 10, False) for i in range(n)]


def draw_overview(deck, processes, shs, ars, title, detail, lane_rules=None, rfp=None, covers=None, source=None):
    procs, derived = overview_procs(processes, shs, lane_rules, rfp, ars)
    pages = overview_pages(procs, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP)
    given = any(t in [p["id"] for p in procs] for p in procs for t in p["next"])
    note = ("凡例: 帯は業務の並び順（左から）。隣の業務へのつながりは帯の矢じり、離れた業務へは帯の「→ 名前」" if given else
            "未確認: 業務の間のつながりの記載が無い。帯は並び順で、つながりを表さない（仮）")
    note += "。セルはその担当の手順（丸数字は業務の中の順番）"
    if derived:
        note += f"。手順 {derived} つは、文の括弧書きと書き出しの担当を省いた"
    note += "。全文は各業務の枚と付録の表"
    out = []
    for k, (its, grp, pt, _) in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=covers if k == 0 else None, detail=detail, note=note, source=source)
        draw_layout(s, its)
        out.append(s)
    return out[0] if out else None


def draw_flow(deck, bp, shs, ars, title, detail, lane_rules=None, covers=None, source=None, extra_note=None, rfp=None):
    """1 つの業務を、全文が入る枚数に分けて描く。返す: 描いた枚数。"""
    lanes, nodes, edges, notes = parse_flow(bp, shs, ars, lane_rules, rfp)
    pages = flow_pages(lanes, nodes, edges, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP)
    short = [n for n in nodes if n.get("box_short") and n["box_short"] != n.get("box")]
    if len(pages) > 1 and short:  # 全文では 1 枚に入らない: 長い文で label の無い箱を ID にして試す
        keep = {n["id"]: n["box"] for n in short}
        for n in short:
            n["box"] = n["box_short"]
        p2 = flow_pages(lanes, nodes, edges, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP)
        if len(p2) < len(pages):
            pages = p2
            notes = notes + [ID_NOTE]
        else:
            for n in short:
                n["box"] = keep[n["id"]]
    note = "・".join(([extra_note] if extra_note else []) + notes) or None
    if note and any("記載が無い" in x for x in notes):
        note = "未確認: " + note
    for k, (its, _, _) in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=covers, detail=detail, note=note, source=source)
        draw_layout(s, its)
    return len(pages), lanes, nodes, edges, notes


def _pattern_slides(prs):
    load_doc_names(HERE)   # 見本の下の帯も「文書の名前 §…（ID）」の形で見せる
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
                  "図の箱の文字は切らない。入らなければ箱を伸ばすか、図を分けるか、原本の短い名前を出す"])
    tag(s, Inches(9.7), Inches(5.6), "未決")
    tag(s, Inches(10.5), Inches(5.6), "仮", dash=False)
    textbox(s, Inches(11.0), Inches(5.6), Inches(1.8), Inches(0.3), "← 印の見本", pt=SIZES["note"], color=MUTED)
    sm = schedule_model(yaml.safe_load(SAMPLE_SCHEDULE.read_text(encoding="utf-8")))
    s = d.add("図・表", "大日程の型: 月ごとの列にフェーズの矢羽根、右にフェーズゲート、下に里程標", detail="DOC-P01 第 1 部・PH-N",
              note="・".join(schedule_notes(sm)))
    draw_schedule(s, sm, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP)
    s = d.add("図・表", "体制図の型: 発注元と開発側を左右に、上から決める人・窓口と PM・担当", detail="DOC-P01 §体制・SH-NN")
    items = layout_org({"発注元": [[("o1", "決裁者\nSH-NN", True)], [("o2", "発注の窓口\nSH-NN", False)], [("o3", "業務の担当\nSH-NN", False), ("o4", "業務の担当\nSH-NN", False)]],
                        "開発側": [[], [("v2", "開発側の PM\nSH-NN", False)], [("v3", "要件定義チーム\nSH-NN", False), ("v4", "設計・実装チーム\nSH-NN", False)]]},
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
                               [("e1", "外部のシステム", "AR-09")], [("u1", "AR-01"), ("u2", "AR-02")], MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP))
    s = d.add("図・表", "形の一覧: 要素の種類・レーンの種類・対応の手段（オーナーと形を決めるための一覧）", detail="templates/slides/README.md")
    y0 = BODY_TOP
    for head, entries in (("全体図の要素の種類", [(k, f"{k}: {v}", "elem") for k, v in ELEM_KINDS.items()]),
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
    draw_overview(d, sf["processes"], shs, {}, "業務の全体の流れの型: 業務を矢じりの帯で左から並べ、担当ごとの手順の名前を順に並べる",
                  "DOC-R01 §3・BP-NN")
    bp1 = next(p_ for p_ in sf["processes"] if p_["id"] == "BP-S1")
    draw_flow(d, bp1, shs, {}, "業務フローの型: 上の帯に業務の区分、開始から終了まで、誰が何で対応し、どこで分かれて戻るか",
              "DOC-R01 §3・BP-NN")
    s = d.add("図・表", "金額の型: 工程ごとの金額。税は別の行。人日と単価は客先向けの文書に出さない（社内用の見積内訳に出す）",
              detail="DOC-P01 §見積", note="金額が決まっていない間は「—（金額未定）」と書く")
    data, emph, strong = money_rows([("工程 A", 1200000, 0), ("工程 B", 2050000, 2)])
    table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, money_cols(data), data, MONEY_W, MONEY_A, emph=emph, strong_rows=strong)
    tag(s, W - MARGIN - Inches(1.6), TITLE_TOP + TITLE_H + Inches(0.14), "仮（数字は案）", dash=False)
    sc = yaml.safe_load(SAMPLE_COSTS.read_text(encoding="utf-8"))
    draw_costs(d, sc["costs"], sc["assumptions"], "DOC-P01 §見積・CT-NN", None)
    d.finish()


# ---------------------------------------------------------------- 原本の YAML を読む
def find_source(root, rel):
    """原本のパス。無ければ同じ工程のフォルダ（docs/01-requirements など、先頭 2 段が同じ）の下を同じ名前で探す
    （置き場所を変えた原本を読むため）。別の工程の同じ名前のファイル（要件と設計の architecture.yaml）は拾わない。"""
    root = pathlib.Path(root)
    p = root / rel
    if p.exists():
        return p
    head = pathlib.PurePosixPath(rel).parts[:2]
    base = root.joinpath(*head) if len(head) == 2 else None
    if base is None or not base.is_dir():
        return None
    hits = sorted(base.rglob(pathlib.PurePosixPath(rel).name))
    return hits[0] if hits else None


READ: set = set()   # 今の生成で読んだ原本（root からの相対パス）。pptx のプロパティに指紋を残す
NAMES: dict = {}    # 原本の ID → (名前, 原本の相対パス)。表のセルで ID だけを出さず「名前（ID）」にする（名前の長さで落とさない）
LABEL_MAX = 30      # 図の札に NAMES の名前を借りるときの上限の字数（超えれば借りない）
DOC_NAMES: dict = {}  # 成果物 ID → 名前（目録から）。下の帯の「詳細」を名前が先の形にする
NAME_KEYS = ("label", "name", "term", "role", "title", "requirement", "layer")   # 短い名前を持つ欄（順に探す）。本文の長い欄（text・question 等）は使わない


LABELS: dict[str, str] = {}   # ID → 原本の label（図の箱に入れる短い名前）


def index_names(root: pathlib.Path) -> None:
    """docs/ の原本の YAML から、ID → 短い名前の辞書を作る。BR のように名前の欄が無い項目は、業務（process）の名前を借りる。"""
    NAMES.clear()
    LABELS.clear()
    found, refs = {}, {}
    rootp = pathlib.Path(root)
    for f in sorted((rootp / "docs").rglob("*.yaml")) if (rootp / "docs").exists() else []:
        try:
            d = yaml.safe_load(f.read_text(encoding="utf-8"))
        except MemoryError:
            raise
        except Exception:
            continue
        rel = f.relative_to(rootp).as_posix()

        def walk(x):
            if isinstance(x, dict):
                i = x.get("id")
                if isinstance(i, str) and ID_ONLY.match(i):
                    nm = next((str(x[k]) for k in NAME_KEYS if isinstance(x.get(k), (str, int)) and str(x[k]).strip()), None)
                    if nm:   # 長い名前も名前を主に出す（表のセルでは折り返す。略さない）。図の箱は LABEL_MAX で見る
                        found.setdefault(i, (nm, rel))
                    if isinstance(x.get("label"), str) and x["label"].strip():
                        LABELS.setdefault(i, x["label"].strip())   # 図に入れる短い名前（原本の label だけ）
                    elif isinstance(x.get("process"), str):
                        refs.setdefault(i, (x["process"], rel))
                for v in x.values():
                    walk(v)
            elif isinstance(x, list):
                for v in x:
                    walk(v)
        walk(d)
    for i, (pid, rel) in refs.items():
        if pid in found and i not in found:
            found[i] = (f"{found[pid][0]}の要件", rel)
    NAMES.update(found)
    # 画面の名前は画面一覧を正にする（同じ番号は要件の想定の画面にもあり、先に読んだ方の古い名前が出ないようにする）
    listed = rootp / "docs/02-design/02-screens/screens.yaml"
    d = yaml.safe_load(listed.read_text(encoding="utf-8")) if listed.is_file() else None
    for r in (d.get("items") if isinstance(d, dict) else None) or []:
        if isinstance(r, dict) and isinstance(r.get("id"), str) and str(r.get("name") or "").strip():
            NAMES[r["id"]] = (str(r["name"]), listed.relative_to(rootp).as_posix())


def named(v):
    """セルの値が ID だけ（または ID の並び）なら名前にする: 1 つなら「名前（ID）」、並びなら「名前、名前」（並びの ID は図・付録の一覧にある）。
    名前が原本に無い ID（RFP・問合せ等の本文しか無いもの）はそのまま。"""
    if isinstance(v, str) and "・" in v and ID_ONLY.match(v):
        v = [x.strip() for x in v.split("・")]
    ids = v if isinstance(v, list) else ([v] if isinstance(v, str) else None)
    if not ids or not all(isinstance(x, str) and ID_ONLY.match(x) for x in ids):
        return v
    if all(PEOPLE.is_person(x) for x in ids):   # 人は呼び名だけ（ID を出さない）
        return "、".join(PEOPLE.names(ids))
    if not any(x in NAMES or PEOPLE.is_person(x) for x in ids):
        return v
    for x in ids:
        if x in NAMES:
            READ.add(NAMES[x][1])
    if len(ids) == 1:
        return f"{NAMES[ids[0]][0]}（{ids[0]}）"
    return "、".join(PEOPLE.name(x) if PEOPLE.is_person(x) else (NAMES[x][0] if x in NAMES else x) for x in ids)


def detail_text(detail: str) -> str:
    """下の帯の「詳細」を、文書の名前が先・ID が後ろの形にする。
    「DOC-R01 第 3 部（業務要件と業務フロー）・BP-01」→「業務要件定義書 第 3 部（DOC-R01・BP-01）」"""
    segs = [x.strip() for x in str(detail).split("・")]
    out = []
    for seg in segs:
        m = re.match(r"^(DOC-[A-Z0-9]+(?:-[A-Z0-9]+)*)\s*(.*)$", seg)
        m2 = re.match(r"^(.*?)\s+(DOC-[A-Z0-9]+(?:-[A-Z0-9]+)*)$", seg)
        if m and DOC_NAMES.get(m.group(1)):
            rest = re.sub(r"\s*（[^（）]*）", "", m.group(2)).strip()   # 部の名前の括弧書きは省く（目次と章扉にある）。帯は短く
            out.append([f"{DOC_NAMES[m.group(1)]} {rest}".strip(), [m.group(1)]])
        elif m2 and DOC_NAMES.get(m2.group(2)):
            out.append([m2.group(1).strip() or DOC_NAMES[m2.group(2)], [m2.group(2)]])
        elif ID_ONLY.match(seg) and out:
            out[-1][1].append(seg)
        else:
            out.append([seg, []])
    return "・".join(t + (f"（{'・'.join(ids)}）" if ids else "") for t, ids in out)


def load_doc_names(root: pathlib.Path) -> None:
    DOC_NAMES.clear()
    for c in (HERE / "docs/documents.yaml", pathlib.Path(root) / "docs/documents.yaml"):
        if c.exists():
            for d in (yaml.safe_load(c.read_text(encoding="utf-8")) or {}).get("documents") or []:
                if d.get("id") and d.get("name"):
                    DOC_NAMES[str(d["id"])] = str(d["name"])


VIEW = None   # 分けた版（サブシステムごと）を作るとき、読んだ原本を絞る関数 (相対パス, 中身) -> 中身。render が variant で入れる


def load_yaml(root: pathlib.Path, rel: str):
    p = find_source(root, rel)
    if p is None:
        return None
    try:
        key = p.resolve().relative_to(pathlib.Path(root).resolve()).as_posix()
    except ValueError:
        key = str(p)
    READ.add(key)
    data = yaml.safe_load(p.read_text(encoding="utf-8"))
    if p.name == "plan.yaml":   # フェーズゲートの版は呼び名で出す
        data = REV.gate_words(data)
    if p.name == "inquiries.yaml":   # 内部の問合せは客先向けのスライドに出さない
        data = INQ.client_view(data)
    return VIEW(key, data) if VIEW else data


def _whole_yaml(root: pathlib.Path, rel: str):
    """分けた版でも、絞る前の原本を読む（版をまたぐ対応を引くため）。"""
    global VIEW
    view, VIEW = VIEW, None
    try:
        return load_yaml(root, rel)
    finally:
        VIEW = view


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


# ---------------------------------------------------------------- 見本を作る（対応表に従う）
def only_excluded(m: dict, variant: dict | None) -> dict[str, list[dict]]:
    """節を絞る版で、除いた枚だけが受け持つ記載事項を理由つきの対象外にする。{一覧のファイル: [{id, reason}]}。"""
    only = set((variant or {}).get("only") or [])
    if not only:
        return {}
    def covers(x):
        return [str(c) for c in x.get("covers") or []]
    slides = m.get("slides") or []
    dropped = [c for x in slides if x.get("type") == "manage" and x.get("part") not in only for c in covers(x)]
    out: dict[str, list[dict]] = {}
    for spec in m.get("checklists") or []:
        prefix = spec.get("prefix", "")
        ids = [prefix + i for i in checklist_ids(load_checklist(spec["file"]))]
        out[spec["file"]] = [{"id": i, "reason": str(variant.get("reason") or "テーラリングで作らない節")}
                             for i in ids if any(fnmatch.fnmatchcase(i, p) for p in dropped)]
    return out


def variant_slides(root: pathlib.Path, m: dict, variant: dict) -> dict:
    """分けた版（tools/subsystems.py の slide_variant）の対応表: 文書の ID と題を替え、全体の版を参照する章の枚を除き、
    行の無い表・集計の枚を除き（絞った原本で 0 件）、中身の無くなった章の扉を除き、構成・範囲・参照の枚を足す。
    詳細の帯の成果物 ID も、この版の ID にする。"""
    m = dict(m)
    old_id = m["document"]["id"]
    m["document"] = {**m["document"], **{k: v for k, v in variant["doc"].items() if v}}
    skip = set(variant.get("skip") or [])
    only = set(variant.get("only") or [])   # テーラリングで節を絞る版（tools/tailor.py の slide_variant）
    gone = only_excluded(m, variant)
    if gone:
        m["checklists"] = [{**c, "excluded": list(c.get("excluded") or []) + gone.get(c["file"], [])} for c in m.get("checklists") or []]
    new_id = m["document"]["id"]
    out = []
    for sec in m["slides"]:
        sec = dict(sec)
        if only and sec["type"] == "manage" and sec.get("part") not in only:
            continue
        if sec["type"] == "chapter" and sec.get("title") in (variant.get("rename") or {}):
            sec["title"] = variant["rename"][sec["title"]]
        names = [pathlib.PurePosixPath(x).name for x in sec_sources(sec)]
        if sec["type"] != "chapter" and names and skip and all(n in skip for n in names):
            continue
        if sec["type"] in ("table", "tally", "screens", "screen_flow") and isinstance(sec.get("source"), str) \
                and source_exists(root, sec["source"]) and not select_items(root, sec):
            continue
        if new_id != old_id and isinstance(sec.get("detail"), str):
            sec["detail"] = re.sub(rf"{re.escape(old_id)}(?![-A-Z0-9])", new_id, sec["detail"])
        out.append(sec)
    keep = []
    for i, sec in enumerate(out):   # 次が章の扉か付録か終わりなら、中身の無い章
        nxt = out[i + 1] if i + 1 < len(out) else None
        if sec["type"] == "chapter" and (nxt is None or nxt["type"] in ("chapter", "appendix") or (only and nxt["type"] == "checklist_map")):
            continue
        keep.append(sec)
    at = next((i for i, x in enumerate(keep) if x["type"] == "appendix"), len(keep))
    m["slides"] = list(variant.get("prepend") or []) + keep[:at] + list(variant.get("append") or []) + keep[at:]
    return m


def render(root: pathlib.Path, out: pathlib.Path, mapping_path: pathlib.Path = MAPPING, template: pathlib.Path = TEMPLATE,
           file_name: str | None = None, variant: dict | None = None) -> dict:
    """対応表 1 つから pptx を 1 つ作る。file_name: 出力のファイル名（省略すると {文書 ID}_{file_name}.pptx）。
    variant: 分けた版（tools/subsystems.py の slide_variant）。原本を絞って読み、枚を足し引きする。"""
    global VIEW
    m = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    READ.clear()
    VIEW = variant.get("view") if variant else None
    try:
        return _render(root, out, m, mapping_path, template, file_name, variant)
    finally:
        VIEW = None


def _opened(cat: dict, doc: dict) -> bool:
    """Pages に出すと決めた社内向けの文書か（目録の文書に付いたテーラリングの値。render.py が渡す目録。tools/tailor.py の published）。"""
    d = next((x for x in (cat or {}).get("documents") or [] if isinstance(x, dict) and x.get("id") == doc.get("id")), None)
    d = d or doc
    return tailor.published(d) or bool(tailor.private_only(d))   # 非公開のサイトでだけ載るものも Pages には載り得る


def cover_text(revs: list) -> str:
    """表紙の版の行。改版履歴の最後の行と同じ版を出す（「案」は承認の前）。"""
    if not revs:
        return "版: 作業中（未承認）"
    v = str(revs[-1][0])
    return f"版: {v}（{'承認前' if v.endswith('案') else '承認済'}）"


def _render(root, out, m, mapping_path, template, file_name, variant) -> dict:
    global PEOPLE
    PEOPLE = PPL.load_names(root) if hasattr(PPL, "load_names") else PPL.load(root)   # 人の呼び名と、人以外の ID の名前（文の言い換え）
    index_names(root)
    load_doc_names(root)
    if variant:
        for rel in mapping_sources(mapping_path) + list(variant.get("reads") or []):   # 除いた枚の原本も、作った元として指紋に残す
            if source_exists(root, rel):
                load_yaml(root, rel)
        m = variant_slides(root, m, variant)
        DOC_NAMES.update({str(k): str(v) for k, v in (variant.get("doc_names") or {}).items()})
        DOC_NAMES[m["document"]["id"]] = str(variant["doc"].get("title") or DOC_NAMES.get(m["document"]["id"], ""))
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
    deck.mapping_path = pathlib.Path(mapping_path)
    proj = load_yaml(root, "project.yaml") or {}
    s = deck.add("表紙", doc["title"])
    pj = proj.get("project", proj) if isinstance(proj, dict) else {}
    revs, by = ((FRONT.get(doc["id"]) or {}).get(k) for k in ("revisions", "byline"))
    cover = cover_text(revs or [])   # 版は render.py が渡す改版履歴の行から（原本が変わったかは render.py が知っている）
    if revs is None:   # render.py を通さずに作るとき: 承認のタグと改版の記録から（承認前の行は出さない）
        who = PPL.load(root)
        made = REV.rows(root, doc["id"], "spec" if doc["id"].split("-")[1][:1] in "DTB" else "req", [], None, "", who.byname)
        revs, by = REV.table_rows(made), REV.byline(made, who)
    cat = (FRONT.get(doc["id"]) or {}).get("catalog") or load_yaml(root, "docs/documents.yaml") or {}   # render.py は分けた版を含む目録を渡す
    s.placeholders[1].text = "\n".join([str(pj.get("name") or doc.get("project", "案件の名前")),
                                        cover, f"文書 ID: {doc['id']}"]
                                       + ([("社内用（客先には出さない）" if _opened(cat, doc) else "社内用（客先と Pages には出さない）")]
                                          if str(doc.get("audience") or "") == "社内" else []))
    global REF
    REF = REFS.Refs(root, cat, REFS.load_inputs(root))
    if doc["id"] in tailor.REFERRING:   # 対応表の冒頭の文も、目録と同じく作らない文書を名指ししない
        gone = tailor.uncreated(cat)
        m["slides"] = [{**x, "lead": tailor.without_mentions(str(x["lead"]), gone)} if x.get("lead") else x for x in m["slides"]]
    front_pages(deck, root, cat, doc["id"], revs, by)
    toc_at = len(prs.slides)
    deck.front = False
    for sec in m["slides"]:
        if sec["type"] == "chapter":
            deck.chapter_slide(sec["title"], sec.get("lead", ""), sec.get("no"))
            continue
        if sec["type"] != "appendix" and not sec.get("appendix"):   # 付録は自分で章を立て、表ごとに節にする
            deck.section(sec_name(sec))
        paths = sec_sources(sec)
        with with_lead(deck, lead_text(root, sec)):
            if paths and not any(source_exists(root, p_) for p_ in paths):
                missing_source_slide(deck, sec, paths)
                continue
            RENDERERS[sec["type"]](deck, root, sec)
    toc_pages(deck, toc_at)
    fill_pages(deck)
    deck.finish()
    humanize_deck(prs)
    own, *base = points_docs(mapping_path, variant)
    points = SP.apply(prs, SP.load(root, own), put_lead, lead_room, lead_fits, [p for d in base for p in SP.load(root, d)])
    _fix_props(prs, doc["title"])
    out.mkdir(parents=True, exist_ok=True)
    path = out / (file_name or f"{doc['id']}_{doc.get('file_name', 'slides')}.pptx")
    prs.save(path)
    covers = sorted({c for x in deck.slides for c in x["covers"]})
    return {"path": str(path), "slides": len(prs.slides), "covers": covers, "revisions": revs, "byline": by, "catalog": cat, "doc": own, "points": points, "warnings": deck.warns, "shot_refs": deck.shot_refs}


# ---------------------------------------------------------------- 文書の作り（オーナー 2026-12-20）
# 表紙 → この文書について → この文書の位置づけ → 改版履歴 → 目次 → 本編。本編の枚は題の上に目次の項目と同じ見出し。
REF = REFS.Refs()   # 根拠の ID → 文書の名前と節・頁（render が案件で入れ替える）
FRONT: dict = {}    # 文書 ID → {"revisions": 改版履歴の行（revisions.COLUMNS の順）, "catalog": 目録}。render.py が承認の状態と、分けた版を含む目録を入れる


def sec_name(sec) -> str:
    """目次の 2 段目の名前: 対応表の toc（無ければ label、無ければ種類の名前）。題の {n} などの差し込みは使わない（件数で目次が揺れないため）。"""
    if sec["type"] == "manage" and sec.get("module") == "plan_docs" and not (sec.get("toc") or sec.get("label")):
        import plan_docs as PD   # 全体テスト計画・移行計画の節は節の名前（テストの段と V 字など）
        return PD.TITLES[sec["kind"]].get(sec.get("part"), TYPE_LABEL["manage"])
    if sec["type"] == "manage" and not (sec.get("toc") or sec.get("label")):   # PJ の目標・運営の節は節の名前（品質管理など）
        import pj_manage as PM
        return {"project_goals": "PJ の目標と達成基準"}.get(sec.get("part"), PM.TITLES.get(sec.get("part"), TYPE_LABEL["manage"]))
    return str(sec.get("toc") or sec.get("label") or TYPE_LABEL.get(sec["type"], sec["type"]))


def lead_text(root, sec) -> str:
    """節の冒頭の文（対応表の lead）。題と同じ差し込み（{n}・{total}・{tbd}・{dist:欄}・{count:欄=正規表現}）を原本の件数で埋める。"""
    t = sec.get("lead")
    if not t or sec["type"] == "chapter":
        return ""
    t = str(t).strip()
    if "{" in t and isinstance(sec.get("source"), str) and source_exists(root, sec["source"]):
        items = select_items(root, sec)
        t = _fill_title(t, [[json.dumps(it, ensure_ascii=False, default=str)] for it in items], len(items), items)
    return LB.end_maru(human(t))


def front_pages(deck, root, cat, doc_id, revs, by=None):
    """目次の前の 3 枚: この文書について（目的・概要・読む人・作成者とレビュー者と承認者・根拠の表し方）・この文書の位置づけ（関連の図）・改版履歴。"""
    d = next((x for x in cat.get("documents") or [] if isinstance(x, dict) and x.get("id") == doc_id), {})
    people_heads = [h for h, _ in by or []]
    paras = doc_map.about_sentences({**d, "byline": by}, REF.inputs.values())
    if paras:
        s = deck.add("図・表", "この文書について")
        bw = min(W - 2 * MARGIN, cap_w(SIZES["body"]))   # 1 行 LB.BODY_MAX 字まで（オーナー指摘 115）
        tb = s.shapes.add_textbox(int(MARGIN), int(BODY_TOP), int(bw), int(BODY_BOTTOM - BODY_TOP))
        tb.name = "この文書について"
        tf = tb.text_frame
        tf.word_wrap = True
        for i, (h_, t_) in enumerate(paras):
            p = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            p.space_after = Pt(4 if h_ in people_heads[:-1] else 10)   # 人の行は続けて並べる
            if h_ in people_heads:   # 名前は本文の字、所属は小さい字で添える
                bits = [x for x in re.split(r"(（[^）]*）)", t_) if x]
                _put_rich(p, [(h_ + "　", SIZES["body"], True, AI)]
                          + [(x, SIZES["note"] if x[0] == "（" else SIZES["body"], False, MUTED if x[0] == "（" else INK) for x in bits],
                          bw - Inches(0.2))
                continue
            _put_rich(p, [(h_ + "　", SIZES["body"], True, AI), (LB.end_maru(human(t_)), SIZES["body"], False, INK)], bw - Inches(0.2))
    m = doc_map.model(cat, REFS.load_inputs(root))
    # 図の箱に含む文書の表は、成果物の全体を説明する資料（目録で map_names の文書）だけに出す。ほかの資料は、表のある資料を案内する
    tables = [d for d in cat.get("documents") or [] if d.get("map_names") and not d.get("supplement") and d.get("status") != "廃止" and not tailor.excluded(d)]
    whole = any(d.get("id") == doc_id for d in tables)
    if doc_id in m["docs"] or (whole and m["edges"]):
        # 図は全部の文書で同じ絵（字と配置は目録だけで決める）で、違うのは太い枠だけ（オーナー指摘 103）。1 枚に下限（style.yaml の
        # size.doc_map.slide_min）以上の字で入らなければ、線を束ねた全体図の枚と、この文書の分野の図の枚に分ける（doc_map_grid.plan）。
        # 冒頭の文は引き継ぐものまで書き、図の上に入らなければ、フェーズの文、引き継ぐもの、相手の名前の順に省く
        p = doc_map_plan(m)
        title, texts = DOC_MAP_TITLES[0], ["".join(doc_map.position_text(m, doc_id, what=w_, names=n_, phase=p_, note=False))
                                      for w_, n_, p_ in ((True, True, True), (True, True, False), (False, True, True), (False, True, False), (False, False, False))]
        if doc_id not in m["docs"]:   # 自分の箱が無い資料（成果物定義書）
            title, texts = DOC_MAP_TITLES[1], ["この案件で作る成果物と、どの成果物の内容をどの成果物が引き継ぐかを、フェーズと分野に分けて示す。"]
        held = DMG.inside(p)
        first = str(tables[0].get("name") or "") if tables else ""
        first = (" " if first[:1].isascii() else "") + first if first else ""
        where = "名前は次の枚" if whole and not p["details"] else "名前は後の表" if whole else "名前は" + first if first else "名前はノート"
        room = TABLE_ROOM - Pt(p["lay"]["h"] * p["lay"]["scale"])
        text = next((t_ for t_ in texts if BODY_TOP + lead_box(t_, wide=True) + LEAD_GAP <= room), texts[-1])
        with with_lead(deck, text, wide=True):   # 位置づけの枚だけ冒頭の文を本文の幅いっぱいに置く（115 の文の幅の上限を当てると図が入らない）
            s = deck.add("図・表", title)
            doc_map_key(s, p, doc_id, DMG.legend(p["lay"], where, "次の枚の"))
            draw_doc_map(s, p["m"], p["lay"], doc_id, MARGIN, BODY_TOP, W - 2 * MARGIN)
        if held:
            s.notes_slide.notes_text_frame.text = "図の箱に含む文書\n" + "\n".join(f"{n}＋{len(ns)}: {'、'.join(ns)}" for n, ns in held)
        me = p["m"]["box_of"].get(doc_id, doc_id)
        area = p["m"]["docs"][me]["area"] if me in p["m"]["docs"] else None
        part = p["details"].get(area)
        if part and DMG.box_of(part["m"], me) in part["m"]["order"]:
            with with_lead(deck, f"「{area}」の分野の文書と、線でつながるほかの分野の文書（灰色の字）の引き継ぎを示す。", wide=True):
                s = deck.add("図・表", "この文書の位置づけ（分野の図）")
                doc_map_key(s, part, doc_id, DMG.legend(part["lay"], where))
                draw_doc_map(s, part["m"], part["lay"], doc_id, MARGIN, BODY_TOP, W - 2 * MARGIN)
        if held and whole:
            with with_lead(deck, "前の図で名前の後に「＋2」のように冊数を付けた箱と、その箱に含む文書を示す。"):
                cells = [[f"{n}＋{len(ns)}", "、".join(ns)] for n, ns in held]
                half = (len(cells) + 1) // 2   # 1 枚に収めるため、左右 2 組に分けて並べる（左を上から下、次に右）
                paged_table(deck, "図の箱に含む文書", ["図の箱", "含む文書"] * 2,
                            [a + (cells[half + k] if half + k < len(cells) else ["", ""]) for k, a in enumerate(cells[:half])], [2.3, 3.8] * 2, ["l"] * 4)
    with with_lead(deck, REV.lead(revs)):
        paged_table(deck, "改版履歴", REV.HEAD, revs or REV.EMPTY, REV_WIDTHS, ["c", "c", "l", "l", "l", "l", "l"])


REV_WIDTHS = [0.75, 1.2, 1.4, 3.9, 1.95, 1.95, 1.15]   # 改版履歴の列の幅（in。revisions.COLUMNS の順。計 12.3 で本文の幅）
DOC_MAP_MIN_PT = float(((_STYLE.get("size") or {}).get("doc_map") or {}).get("slide_min", MIN_PT))   # 位置づけの図の字の下限
DOC_MAP_TITLES = ("この文書の位置づけ", "成果物の関連の図")   # 図の枚の題（字の下限を別にする検査も見る）
DOC_MAP_LEADS = (4, 3, 2)   # 冒頭の文に見込む行数。図の字が 10pt 以上になる一番多い行数、無ければ図の字が一番大きくなる行数で配置を決める
CLOUD_MIN_PT = float(((_STYLE.get("size") or {}).get("cloud_overview") or {}).get("slide_min", MIN_PT))   # クラウドの構成図の字の下限


SYSTEM_FLOW_MIN_PT = float(((_STYLE.get("size") or {}).get("system_flow") or {}).get("slide_min", MIN_PT))   # 業務の全体の図の字の下限


def is_cloud_shape(name: str) -> bool:
    """クラウドの構成図（tools/cloud_figure.py の draw_slide）の図形の名前か。字の下限を別にする検査で使う。
    「区画」はエスカレーションの図も使うので、構成図の枚（「構成:」の箱がある枚）でだけ当てる（check_pptx）。"""
    return name.startswith(("構成:", "構成の字:", "構成の札:", "構成の重ね:", "区画", "流れの名前:"))


def doc_map_room(lines: int) -> float:
    """冒頭の文が lines 行のときに、図に使える高さ（pt）。図の配置を目録だけで決めるための見込み。"""
    per = int((W - 2 * MARGIN - Inches(0.08)) / Pt(LEAD_PT))   # 1 行の字数の見込み
    return (TABLE_ROOM - BODY_TOP - lead_box("あ" * (per * lines - per // 2), wide=True) - LEAD_GAP) / Pt(1)


def is_doc_map_shape(name: str) -> bool:
    """位置づけの図（draw_doc_map）の図形の名前か。字の下限を別にする検査で使う。"""
    return name.startswith(("文書:", "文書の", "線:")) or name in ("フェーズ", "分野", "帯の名前")


def doc_map_key(slide, p, doc_id, text):
    """位置づけの図の読み方を、図の下の帯の所に置く。自分の箱が無い文書（サブシステム別の版など）は、どの箱に含むかを言う。"""
    gap = Inches(0.3)   # 左に箱の読み方、右に「＋2」と束ねた線の読み方（1 つにつなぐと 2 行に入らない文書がある）
    half = int((W - 2 * MARGIN - gap) / 2)
    for k, t in enumerate(x for x in (DMG.key_of(p["m"], doc_id) + DMG.empty_key(p["lay"]), text) if x):
        textbox(slide, MARGIN + k * (half + gap), NOTE_TOP, half, Inches(0.46), t, pt=SIZES["note"], color=MUTED, name="詳細と注記", breaks="")


def _flat(c):
    """線の影（テーマの線の飾り）を消す。細い線を並べる図では影が線の重なりに見える。"""
    ref = c._element.find(qn("p:style") + "/" + qn("a:effectRef"))
    if ref is not None:
        ref.set("idx", "0")
    return c


_DOC_MAP_PLANS: dict = {}   # 図は目録だけで決まるので、同じ目録の 2 冊目からは計算し直さない


def doc_map_plan(m) -> dict:
    """位置づけの図の形（doc_map_grid.plan）。字の大きさは 0.1pt 刻みに切り下げる。"""
    key = json.dumps({**{k: m[k] for k in ("phases", "docs", "order", "edges", "members", "areas")}, "settled": (m.get("settled") or {}).get("order"),
                      "early": (m.get("early") or {}).get("edges")}, ensure_ascii=False, sort_keys=True, default=str)
    if key not in _DOC_MAP_PLANS:
        width, rooms = (W - 2 * MARGIN) / Pt(1), tuple(doc_map_room(n) for n in DOC_MAP_LEADS)
        web = DMG.web_plan(m)   # 画面の図と同じ並びにする
        # 後で足した線があるときは、線の無いときの図の列の幅のまま組む（足した線が箱の幅を取って、名前の折れが増えないように）
        early = m.get("early")
        p = DMG.carry(m, _fit_doc_map(early, DMG.same_boxes(web, early), width, rooms), width, rooms, DOC_MAP_MIN_PT) if early else None
        _DOC_MAP_PLANS[key] = p or _fit_doc_map(m, web, width, rooms)
    return _DOC_MAP_PLANS[key]


def _fit_doc_map(m, web: dict, width: float, rooms: tuple) -> dict:
    p = DMG.plan(m, width, rooms, DOC_MAP_MIN_PT, part_h=doc_map_room(1), like=web)
    if not p["bundle"]:   # 語の途中で折れる箱は、語の切れ目で 1 行多く折るか、列の幅の配り直しで直る分を直す
        tall = p["lay"]["h"] * p["lay"]["scale"]   # 今の図の高さ。これが入る段の枠を超えて高くしない（冒頭の文の場所を減らさない）
        DMG.respread(p, width, min((r for r in rooms if r >= tall - 0.01), default=tall), DOC_MAP_MIN_PT)
    for x in [p, *p["details"].values()]:
        x["lay"]["scale"] = math.floor(x["lay"]["scale"] * DMG.FONT * 10 + 0.05) / 10 / DMG.FONT
    return p


def draw_doc_map(slide, m, lay, doc_id, x0, y0, w):
    """成果物の関連の図（doc_map_grid の配置）を、編集できる図形で描く（pt で配置して EMU に）。
    箱は書類の形で「文書:ID」（2 冊以上を含む箱は、奥に「文書の重ね:ID」を 2 枚）、小さな行を並べる枠は「文書の枠:…」、
    線は「線:元→先」（1 本を折れ目で分け、（k/n）を付ける）。doc_id: 太い枠にする文書（自分の箱が無ければ、含める箱）。"""
    S = lay["scale"]
    pt = round(DMG.FONT * S, 1)
    ox, oy = x0 + max(0, int((w - Pt(lay["w"] * S)) / 2)), y0
    focus = DMG.box_of(m, doc_id)

    def P(x, y):
        return int(ox + Pt(1) * x * S), int(oy + Pt(1) * y * S)

    def Q(v):   # 図の中の長さ（pt）
        return int(Pt(1) * v * S)

    def words(lines, bold=False, muted=False):
        return [{"t": t, "pt": pt, "bold": bold, "muted": muted} for t in lines]
    for k, a in enumerate(lay["areas"]):
        if k:
            y = a["y"] - DMG.AREA_GAP / 2
            _flat(_seg(slide, P(0, y), P(lay["w"], y), color=RULE, name="分野の境")).line.width = Pt(0.75)
        if len(lay["areas"]) > 1:
            box(slide, *P(0, a["y"] + 0.5), Q(doc_map.text_w(a["name"], DMG.FONT) * 1.08 + 4), Q(DMG.LABEL_H), words([a["name"]], bold=True), fill=None, line=None,
                align=PP_ALIGN.LEFT, color=AI, inset=(Q(2), 0, 0, 0), name="分野")
    for h in lay["heads"]:   # 全部のフェーズを切れ目なく続く矢羽根で。文書の無いフェーズは枠だけ
        box(slide, *P(h["x"], 0), Q(h["w"] + (0 if h["last"] else DMG.TIP)), Q(h["h"]), words([h["name"]], bold=bool(h["span"]), muted=not h["span"]),
            shape=MSO_SHAPE.PENTAGON if h["first"] else MSO_SHAPE.CHEVRON, adj=[DMG.TIP / h["h"]], fill=AI if h["span"] else PAPER, color=PAPER,
            line=PAPER if h["span"] else RULE, line_w=1.25 if h["span"] else 0.75, name="フェーズ", inset=(0, 0, 0, 0))
    for e in lay["edges"]:   # 線は箱より先に置く（箱の下になる）。色と太さは全部同じ
        pts = [P(*q) for q in e["pts"]]
        n = len(pts) - 1
        for k in range(n):
            c = _flat(_seg(slide, pts[k], pts[k + 1], arrow=(k == n - 1), color=AI,
                           name=f"線:{e['u']}→{e['v']}" + (f"（{k + 1}/{n}）" if n > 1 else "")))
            c.line.width = Pt(DMG.LINE_W)
    for u, b in lay["boxes"].items():
        if b["shape"] == "frame":
            box(slide, *P(b["x"], b["y"]), Q(b["w"]), Q(b["h"]), fill=PAPER, line=RULE, name=f"文書の{u}")
            for r in b["rows"][1:]:
                if "dx" not in r:
                    _flat(_seg(slide, P(b["x"] + 3, b["y"] + r["dy"]), P(b["x"] + b["w"] - 3, b["y"] + r["dy"]), color=RULE, name="文書の仕切り")).line.width = Pt(0.5)
    for _u, b, r in DMG.rows(lay):
        i = r["id"]
        hot, ext = i == focus, i in (m.get("ext") or ())
        sheet = b["shape"] in ("doc", "multi")
        x, y, bw, bh = DMG.front(b) if sheet else DMG.row_rect(b, r)
        shape = MSO_SHAPE.FLOWCHART_DOCUMENT if sheet else MSO_SHAPE.RECTANGLE
        for k in (2, 1) if b["shape"] == "multi" else ():
            box(slide, *P(x + k * DMG.STACK, y - k * DMG.STACK), Q(bw), Q(bh), fill=AI_TINT if hot else PAPER, shape=shape, line=AI if hot else MUTED, line_w=0.75,
                name=f"文書の重ね:{i}")
        tx, ty = DMG.text_at(b, r)
        lines = DMG.focus_lines(m, b, r, doc_id) if hot else r["lines"]
        box(slide, *P(x, y), Q(bw), Q(bh), words(lines, bold=hot, muted=ext), shape=shape,
            fill=AI_TINT if hot else PAPER if sheet or b["shape"] == "chip" or "dx" in r else None,
            line=AI if hot else MUTED if sheet else RULE if b["shape"] == "chip" or "dx" in r else None, line_w=2.25 if hot else 0.75,
            align=PP_ALIGN.LEFT, anchor=MSO_ANCHOR.TOP, inset=(Q(tx - x), Q(ty - y), 0, 0), name=f"文書:{i}", dash=bool(m["docs"][i].get("input")) or ext)
    bd = lay.get("band")
    if bd:
        box(slide, *P(0, bd["y"] + 1), Q(bd["label_w"]), Q(bd["row_h"]), words([bd["label"]], muted=True), fill=None, line=None, align=PP_ALIGN.LEFT, inset=(0, 0, 0, 0),
            name="帯の名前")


def toc_pages(deck, at):
    """目次の枚（章「1.」・節「1-1」・項「1-1-1」と頁）。全部の枚を作った後で、表紙の後の 3 枚の次（at）へ動かす。
    2 段組みで、入らなければ枚を足す。"""
    deck.toc = [e for e in deck.toc if e.get("no") is not None and e.get("slide") is not None]   # 枚の無い節は目次に出さない
    if not deck.toc:
        return
    pts = {1: SIZES["body"] - 1, 2: SIZES["table"], 3: MIN_PT}
    indent = {1: 0, 2: Inches(0.3), 3: Inches(0.6)}
    gap = Inches(0.4)
    col_w = int((W - 2 * MARGIN - gap) / 2)
    page_w = Inches(0.8)
    room = BODY_BOTTOM - BODY_TOP
    rows = []
    for e in deck.toc:
        tw = col_w - indent[e["lv"]] - page_w
        hh = text_h(deck.toc_text(e), tw, pts[e["lv"]], pad=Inches(0.06)) + (Inches(0.06) if e["lv"] == 1 else 0)
        rows.append((e, hh))
    pages, cols, cur, used = [], [], [], 0
    for e, hh in rows:
        if cur and used + hh > room:
            cols.append(cur)
            cur, used = [], 0
        cur.append((e, hh))
        used += hh
    if cur:
        cols.append(cur)
    pages = [cols[k:k + 2] for k in range(0, len(cols), 2)]
    n_toc = len(pages)
    made = []
    for k, cols_ in enumerate(pages):
        s = deck.add("目次", "目次" if len(pages) == 1 else f"目次（{k + 1}/{len(pages)}）")
        for ph in list(s.placeholders):
            if ph.placeholder_format.idx != 0:
                ph._element.getparent().remove(ph._element)
        for j, col in enumerate(cols_):
            x = MARGIN + j * (col_w + gap)
            y = BODY_TOP
            for e, hh in col:
                lv = e["lv"]
                top = y + (Inches(0.06) if lv == 1 and y > BODY_TOP else 0)
                tw = col_w - indent[lv] - page_w
                textbox(s, x + indent[lv], top, tw, hh, deck.toc_text(e), pt=pts[lv], bold=lv == 1, color=AI if lv == 1 else INK, name="目次の項目")
                page = e.get("slide")
                if page is not None:
                    page = page + 1 + (n_toc if page >= at else 0)
                    textbox(s, x + col_w - page_w, top, page_w, hh, f"p.{page}", pt=pts[lv], color=MUTED, align=PP_ALIGN.RIGHT, name="目次の頁")
                y += hh
        made.append(s)
    lst = deck.prs.slides._sldIdLst
    ids = list(lst)
    for k, el in enumerate(ids[-n_toc:]):
        lst.remove(el)
        lst.insert(at + k, el)
    deck.toc_count = n_toc


_PG = r"p\." + REFS.PAGE_OPEN + r"[^" + REFS.PAGE_CLOSE + r"]+" + REFS.PAGE_CLOSE
PAGE_RUN = re.compile(r"本書 " + _PG + r"(?:・" + _PG + r")*")   # 後ろの「・RFP §2.1」の区切りは残す


def fill_pages(deck):
    """根拠の「本書 p.⟦ID⟧」を、その ID の行がある枚の番号にする（目次を入れた後の番号）。見つからなければ章で言う。"""
    slides = list(deck.prs.slides)
    where: dict[str, int] = {}

    def texts(shp):
        if shp.has_text_frame:
            yield from (r for p in shp.text_frame.paragraphs for r in p.runs)
        if getattr(shp, "has_table", False) and shp.has_table:
            for row in shp.table.rows:
                for c in row.cells:
                    yield from (r for p in c.text_frame.paragraphs for r in p.runs)
    for n, sl in enumerate(slides, 1):
        for shp in sl.shapes:
            for r in texts(shp):
                if REFS.PAGE_OPEN in r.text:
                    continue
                for rid in id_shapes.BODY_RE.findall(r.text):
                    where.setdefault(rid, n)

    def sub(m_):
        ids = [REFS.untoken_id(x) for x in REFS.PAGE_TOKEN.findall(m_.group(0))]
        pages = list(dict.fromkeys(where[i] for i in ids if i in where))
        if pages:
            return "本書 " + "・".join(f"p.{p}" for p in sorted(pages))
        parts = list(dict.fromkeys(REF.home[i][1] for i in ids if i in REF.home and REF.home[i][1]))
        return "本書 " + "・".join(f"{REFS._part(p)} 章" for p in parts) if parts else "本書"
    def sub_one(m_):
        # 文節の改行（指摘 115）で「本書 p.⟦A⟧・」と「p.⟦B⟧・」が別の run に分かれると、2 つ目以降には「本書」が無い。
        # その入れ物も 1 つずつ番号にする（見つからなければ章、それも無ければ「本書」）
        rid = REFS.untoken_id(REFS.PAGE_TOKEN.search(m_.group(0)).group(1))
        if rid in where:
            return f"p.{where[rid]}"
        part = REF.home.get(rid, ("", ""))[1]
        return f"{REFS._part(part)} 章" if part else "本書"
    def paras(shp):
        if shp.has_text_frame:
            yield from shp.text_frame.paragraphs
        if getattr(shp, "has_table", False) and shp.has_table:
            for row in shp.table.rows:
                for c in row.cells:
                    yield from c.text_frame.paragraphs
    for sl in slides:
        for shp in sl.shapes:
            for p in paras(shp):
                if not any(REFS.PAGE_OPEN in r.text for r in p.runs):
                    continue
                seen: set[str] = set()
                for r in p.runs:
                    t = re.sub(_PG, sub_one, PAGE_RUN.sub(sub, r.text)) if REFS.PAGE_OPEN in r.text else r.text
                    # 分かれた run で同じ頁が二度出たら（「本書 p.70・」「p.70・」）、後の方を消す
                    def dedupe(m_):
                        if m_.group(1) in seen:
                            return ""
                        seen.add(m_.group(1))
                        return m_.group(0)
                    r.text = re.sub(r"p\.(\d+)・?", dedupe, t)
                last = next((r for r in reversed(p.runs) if r.text), None)
                if last is not None and last.text.endswith("・"):   # 消した頁が最後だったときの区切りの残り
                    last.text = last.text[:-1]


VALUE_TEXT: dict = {}   # 欄の名前 → 決まった値（英字の記号）を人が読む言葉にする関数（例 deploy_mode の aws → AWS へのデプロイ。tools/infra_docs.py が足す）


def value_text(key, v) -> str | None:
    fn = VALUE_TEXT.get(str(key))
    return fn(v) if fn and isinstance(v, (str, int)) and not isinstance(v, bool) and str(v).strip() else None


def ref_cell(deck, col, v) -> str | None:
    """表の根拠の列（欄の名前が source・basis・rfp など、または列の指定に ref: true）の升。根拠でなければ None。"""
    if not (col.get("ref") or str(col["key"]).split(".")[0] in REFS.REF_KEYS):
        return None
    return ref_text(deck, v)


def ref_text(deck, v) -> str | None:
    """根拠の欄の値を「文書の名前と節・頁」に。根拠の ID でなければ None（ふつうの升として出す）。"""
    ids = REFS._ids(v)
    if not ids or not all(REF.is_ref(i) for i in ids):
        return None
    mine = {i for i in ids if REF.home.get(i, ("",))[0] == deck.doc_id}
    return REF.slide_text(ids, mine)


def sec_sources(sec) -> list:
    src = sec.get("source")
    vals = [src] if isinstance(src, str) else list(src.values()) if isinstance(src, dict) else []
    return [v for v in vals if isinstance(v, str)]


def source_exists(root, rel) -> bool:
    return find_source(root, rel) is not None


ID_COLS = re.compile(r"^(ID|#|根拠|RFP|問合せ|未決|出典|決定|要望|関連|元|FN|BR|SC)\b|の ID$|（ID）$")
PROSE_ID = id_shapes.PROSE_RE


def prose_ids(path) -> list[dict]:
    """スライドの文（灰色の小さな ID の札・ID の列・ID だけの升を除く）に残った ID（FN-001 など）を拾う。文書の ID（DOC-）は除く。"""
    prs = Presentation(str(path))
    out = []
    for n, sl in enumerate(prs.slides, 1):
        for shp in sl.shapes:
            if shp.has_text_frame:
                for para in shp.text_frame.paragraphs:
                    for r in para.runs:
                        muted = r.font.color is not None and r.font.color.type is not None and r.font.color.rgb == MUTED
                        if not muted and not ID_ONLY.match(r.text) and PROSE_ID.search(r.text):
                            out.append({"slide": n, "shape": shp.name, "id": PROSE_ID.search(r.text).group(0), "text": r.text[:50]})
            if getattr(shp, "has_table", False) and shp.has_table:
                rows = list(shp.table.rows)
                head = [c.text for c in rows[0].cells]
                for row in rows[1:]:
                    for j, c in enumerate(row.cells):
                        if (j < len(head) and ID_COLS.search(head[j].strip())) or ID_ONLY.match(c.text) or not PROSE_ID.search(c.text):
                            continue
                        out.append({"slide": n, "shape": shp.name, "col": head[j] if j < len(head) else "", "id": PROSE_ID.search(c.text).group(0), "text": c.text[:50]})
    return out


def humanize_deck(prs):
    """仕上げ: 文の中に残った人の ID（SH-NN）を呼び名にする（「営業事務（SH-02）」は括弧ごと消す）。表の升・図の箱・帯の全部。"""
    def fix_tf(tf):
        for para in tf.paragraphs:
            for r in para.runs:   # 字の大きさ・色は run ごとに持つので run ごとに置き換える
                muted = r.font.color is not None and r.font.color.type is not None and r.font.color.rgb == MUTED
                if not muted and PROSE_ID.search(r.text):
                    r.text = human(r.text)   # 文の中の ID を日本語に（ID だけの文字はそのまま。灰色の小さな ID の札は触らない）
                if SH_RE.search(r.text):
                    r.text = PEOPLE.humanize(r.text)
                if YAML_RE.search(r.text):
                    r.text = yaml_word(r.text)
            # 括弧ごと消えて空になった行（「（SH-12）」だけだった行）は、前の改行ごと除く（空の行を残さない）
            for r in [r for r in para.runs if not r.text]:
                prev = r._r.getprevious()
                if prev is not None and prev.tag == qn("a:br"):
                    prev.getparent().remove(prev)
                    r._r.getparent().remove(r._r)
            # 消した後に行が「医療機関の 」のように空白で終わるときは落とす
            for r in para.runs:
                nxt = r._r.getnext()
                if r.text.endswith(" ") and (nxt is None or nxt.tag == qn("a:br")):
                    r.text = r.text.rstrip(" ")
    for sl in prs.slides:
        for shp in sl.shapes:
            if shp.has_text_frame:
                fix_tf(shp.text_frame)
                if shp.name.startswith("アイコン:unknown"):   # 「?」の印は小さな丸に入れる飾り。枠に合わせて縮める指定にする（visual_check の P1 は縮める枠を見ない）
                    shp.text_frame.auto_size = MSO_AUTO_SIZE.TEXT_TO_FIT_SHAPE
            if getattr(shp, "has_table", False) and shp.has_table:
                for row in shp.table.rows:
                    for c in row.cells:
                        fix_tf(c.text_frame)


def missing_source_slide(deck, sec, paths):
    """原本の YAML がまだ無い枚。空の表や図を出さず、何を作ればこの枚が埋まるかを書く。"""
    lab = sec.get("label") or (re.split(r"[:：]", str(sec["title"]))[0] if sec.get("title") else TYPE_LABEL.get(sec["type"], sec["type"]))
    s = deck.add("本文", f"{lab}: 原本がまだ無い", covers=sec.get("covers"), detail=sec.get("detail"), source=sec.get("source_label"))
    body_text(s, [f"{lab}の元になる記録がまだ無い（この枚は空の表や図を出さない）",
                  f"記録ができると、この枚に「{TYPE_LABEL.get(sec['type'], sec['type'])}」を出す"])


def _msg(sec, default):
    return sec.get("message") or default


def org_member(kickoff, x: dict, role: str) -> str:
    """名前の無い参画者の 1 行（小さく）。人数のある集まりは「部署・役割（N 人）」、1 人は「部署・役割（名前は未確認）」。
    役割が組の役割と同じなら役割を省く（部署を落とさない。お試し案件の形）。"""
    dept = str(x.get("dept") or "").strip()
    dept = "" if dept in ("", "TBD") else dept
    r = str(x.get("label") or x.get("role") or "").strip()
    head = "・".join(v for v in (dept, "" if r == role else r) if v)
    tail = f"{x.get('count')} 人" if kickoff.is_group(x) else "名前は未確認"
    return f"{head}（{tail}）" if head else tail


def _org_label(lines: list[tuple], pt=SIZES["box"], tight: bool = False) -> list[dict]:
    """org_layout.org_box_text の行を、図形の文字（名前と組の名前は太字の主、ほかは小さく灰色）にする。tight: 名前の行の余りの幅を取らない（org_box_w）。"""
    small = max(MIN_PT, pt - 2)
    out = []
    for kind, v in lines:
        if kind in ("name", "title"):   # 組の名前は箱の幅で折ってよい（人の名前は折らない）
            out.append({"t": v, "pt": pt, "bold": True, "wrap": kind == "title", **({"tight": True} if tight and kind == "name" else {})})
        elif kind == "role":   # 箱を広げず、入らなければ文節で折る
            out.append({"t": v, "pt": small, "muted": True, "wrap": True})
        elif kind == "last":
            out.append({"t": v[0], "alt": v[1], "pt": small, "muted": True})   # 幅は代わりの文で決める
        else:
            out.append({"t": v, "pt": small, "muted": True})
    return out


def _org_items(chart: dict, mode: str, tall: int, compact: bool = False, limit: int | None = None, name_cap: int | None = None, line_cap: int = 1):
    """体制図の図形の一覧。mode・compact・name_cap・line_cap は org_layout.org_box_text の出し方。"""
    import org_layout
    box_ = lambda b: (b["id"], _org_label(org_layout.org_box_text(b, mode, compact, name_cap, line_cap=line_cap), tight=org_layout.is_group_box(b)), b["tbd"])
    sides = {side: [[box_(b) for b in row] for row in levels] for side, levels in chart["sides"]}
    ext = [(side, [box_(b) for b in boxes]) for side, boxes in chart["ext"]]
    boss = None
    if chart["boss"] and list(sides)[:2] == list(org_layout.INNER_SIDES):
        boss = (*chart["boss_ids"], chart["boss"])
    items = layout_org(sides, MARGIN, BODY_TOP, W - 2 * MARGIN, parents=chart["pm"], ext=ext, boss=boss, tall=tall,
                       limit=limit or FIG_BOTTOM)
    # 問合せ・回答の矢印は向かい合う箱どうしを結ぶ（左の側は一番右の箱、ほかは一番左の箱。間の箱を矢印が通らない）
    mids = chart["mids"]
    ms = [(mids.get(k) or (None,))[0] for k in sides]
    frames = [it for it in items if it.get("role") == "枠"]   # 左から順の側の枠
    for j, (a, b) in enumerate(zip(ms, ms[1:])):
        if a and b:
            gap = ((frames[j]["x"] + frames[j]["w"] + frames[j + 1]["x"]) // 2) if j + 1 < len(frames) else None   # 札は枠と枠の間の中央（枠の線にかけない）
            items.append({"type": "edge", "from": a, "to": b, "from_side": "right", "to_side": "left", "label": "問合せ・回答",
                          **_org_label_at(items, a, b, "問合せ・回答", gap),
                          "arrow": "both"})   # 問合せと回答なので両向き
    return items


def _org_bad(items, chart, limit):
    """(2 つの側の枠, 社外の枠) が入らないか。入らない = 箱が下の限りや枠を越える・細く高い。"""
    ext_ids = {b["id"] for _, bs in chart["ext"] for b in bs}
    nodes = [it for it in items if it.get("role") == "体制"]
    frames = [it for it in items if it.get("role") == "枠" and it["id"].startswith("ext")]
    slim = lambda it: it["h"] > it["w"] * 1.5
    side_bad = any(slim(n) or n["y"] + n["h"] + Pt(14) > limit for n in nodes if n["id"] not in ext_ids)
    ext_bad = any(slim(n) or n["y"] + n["h"] > limit or not any(f["y"] <= n["y"] and n["y"] + n["h"] <= f["y"] + f["h"] for f in frames)
                  for n in nodes if n["id"] in ext_ids)
    return side_bad, ext_bad


def _org_fit(chart: dict, room: int):
    """体制図の 1 枚目を room（図の下の限り）に入れる。どの箱・どの段も入る分だけ出し、残りは「ほか N」にする（字は縮めない）。
    順に: 上の 2 段の箱を 1 行に保つ → 上の 2 段の箱の名前を入る数までにする → 担当の箱に並べる行（名前か、役割と人数）を入る数までにする →
    1 行でも入らなければ組をまとめる → 社外は部署を表へ送り、それでも入らなければ箱をまとめる。
    返す: (図形の一覧, 案内の文, 表の頁が要るか)。"""
    import kickoff
    import org_layout
    steps = (("names", 96), ("names", 72), ("names", 0), ("count", 0), ("top", 0))
    boxed = [p for _, levels in chart["sides"] for row in levels for b in row for p in b["people"]] + \
            [p for _, bs in chart["ext"] for b in bs for p in b["people"]]
    line_h = text_h("あ", W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04))
    most_teams = max((len(levels[2]) for _, levels in chart["sides"]), default=0)
    most_ext = max((len(bs) for _, bs in chart["ext"]), default=0)
    upper: dict = {}

    most_lines = max((len(b["people"]) for _, levels in chart["sides"] for b in levels[2]), default=1)

    def build(step, team_cap=None, ext_cap=None, compact=False, name_cap=None, line_cap=1):
        mode, tall = steps[step]
        view = org_layout.org_fold(chart, team_cap, ext_cap, upper)
        if not (chart["sides"] or chart["ext"]):
            return view, [], "", False
        items = _org_items(view, mode, tall, compact, room - line_h, name_cap, line_cap)
        shown = "\n".join(ln["t"] for it in items if it.get("role") == "体制" for ln in it["text"])
        team_more = any(b.get("more") for _, levels in view["sides"] for b in levels[2])
        tight = re.sub(r"[^\S\n]+", "", shown)   # 役割と並べた名前は、離さない空きで書いてある
        hidden = any(re.sub(r"\s+", "", str(p.get("name"))) not in tight for p in boxed if kickoff.has_name(p))
        no_dept = [p for p in boxed if org_layout.dept_of(p) and org_layout.dept_of(p) not in shown]
        dept_moved = compact or any(kickoff.has_name(p) for p in no_dept)
        said = [w for w, on in (("組", team_more), ("名前", hidden), ("役割", bool(re.search(r"ほか \d+ 役割", shown))), ("部署", dept_moved)) if on]
        if not said and "（次の枚）" in shown:
            said = ["人"]
        guide = f"1 枚目に出し切れない{'・'.join(said)}は、続く枚の表に示す。" if said else ""
        return view, items, guide, bool(said or no_dept)

    def limit_of(guide):   # 案内の場所も先に取る
        return room - (text_h(guide, W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04)) if guide else 0)

    def side_bad(built):
        view, items, guide, _ = built
        return _org_bad(items, view, limit_of(guide))[0]

    # 上の 2 段は 1 行に保つ（折ると、上下の線が下の行の箱の字を横切る）
    for _ in range(sum(len(levels[0]) + len(levels[1]) for _, levels in chart["sides"])):
        view, items, _, _ = build(len(steps) - 1, 1, None, True)
        at = {it["id"]: it["y"] for it in items if it.get("role") == "体制"}
        wrapped = [(k, lv, len(row)) for k, (_, levels) in enumerate(view["sides"]) for lv, row in enumerate(levels[:2])
                   if len({at[b["id"]] for b in row if b["id"] in at}) > 1]
        if not wrapped:
            break
        upper.update({(k, lv): max(n - 1, 1) for k, lv, n in wrapped})
    # 上の 2 段の 1 つの箱の名前は、下の段を最も小さくしても入らない数までは出さない
    most_names = max((sum(1 for p in b["people"] if kickoff.has_name(p))
                      for _, levels in chart["sides"] for row in levels[:2] for b in row), default=0)
    name_cap = most_names or None
    while name_cap and name_cap > 1 and side_bad(build(len(steps) - 1, 2, None, True, name_cap)):
        name_cap -= 1
    # 担当の箱は、組をまとめずに入る一番多い行の数まで。1 人の組の名前を消す出し方（count・top）は、行を 1 つに減らしても入らないときだけ試す
    team_cap, line_cap, fits = None, 1, lambda i, cap, teams=None: not side_bad(build(i, teams, None, False, name_cap, cap))
    found = next((([i for i in same if fits(i, cap)][0], cap) for same in ((0, 1, 2), (3,), (4,)) for cap in range(most_lines, 0, -1) if fits(same[-1], cap)), None)
    if found:
        step, line_cap = found
    else:
        for team_cap, step in ((c, i) for c in range(max(most_teams - 1, 1), 0, -1) for i in range(len(steps))):
            if fits(step, 1, team_cap):
                break
        while line_cap < most_lines and fits(step, line_cap + 1, team_cap):
            line_cap += 1
    compact, ext_cap = False, None
    while True:
        built = build(step, team_cap, ext_cap, compact, name_cap, line_cap)
        view, items, guide, detail = built
        if not _org_bad(items, view, limit_of(guide))[1]:
            break
        if not compact:
            compact = True
        elif (ext_cap or most_ext) > 1:
            ext_cap = (ext_cap or most_ext) - 1
        else:
            break
    return items, guide, detail


def _org_notes(unassigned):
    return ["担当が決まっていない役割: " + "・".join(unassigned)] if unassigned else []


def _org_link(sides, mids) -> str:
    """冒頭の文の、問合せ・回答の矢印の説明（線の端に合わせる。線が無ければ空）。"""
    ends = [(k, mids[k][1]) for k in sides if k in mids]
    if len(ends) < 2 or len(ends) != len(sides):
        return ""
    if all(kd == "窓口" for _, kd in ends):
        what = f"{len(ends)} つの窓口"
    else:
        what = "と".join(f"{k}の" + (" " if re.match(r"[A-Za-z0-9]", kd) else "") + kd for k, kd in ends)
        what += " " if re.search(r"[A-Za-z0-9]$", what) else ""
    return f"{what}をつなぐ両向きの矢印は、問合せと回答の流れである"


def _org_unsided(kickoff, unsided, y):
    """所属（side）の無い参画者の枠（図の下。黙って空にしない）。名前が無ければ部署・役割と人数か「名前は未確認」。"""
    import org_layout
    if not unsided:
        return None
    everyone = [x for _, people in unsided for x in people]
    ents, n, seen = [], 0, set()
    for role, people in unsided:
        for x in people or [{}]:
            if x.get("id") and x["id"] in seen:   # 2 つの役割にいる人は 1 度だけ数える（rev105 V4）
                continue
            seen.add(x.get("id"))
            if not org_layout.part_of(x, everyone):   # 元の行もこの枠にいる内数の行は、二重に数えない
                n += int(x.get("count")) if kickoff.is_group(x) else 1
            dept = str(x.get("dept") or "").strip()
            ents.append(f"{str(x.get('name')).strip()}（{'・'.join(v for v in (role, dept) if v and v != 'TBD')}）" if kickoff.has_name(x)
                        else org_member(kickoff, x, ""))
    sub = max(MIN_PT, SIZES["box"] - 2)
    label = [{"t": f"所属が未記入（{n} 人）", "pt": SIZES["box"], "bold": True}, {"t": "、".join(ents), "pt": sub},
             {"t": "参画者の表に所属（発注元か開発側）を書くと、図の左右に出る。", "pt": sub, "muted": True}]
    w = W - 2 * MARGIN
    return {"type": "node", "id": "unsided", "role": "所属が未記入", "x": MARGIN, "y": y, "w": w, "h": org_box_h(label, w), "text": label,
            "style": "tbd", "align": "left"}


def _org_detail_page(deck, sec, rows):
    """組ごとの名前と部署の表（組織図の箱に出さない細目）。"""
    keep, deck.lead_text = deck.lead_text, "組ごとに、名前か人数と、部署・役割を示す。"
    paged_table(deck, "体制: 組ごとの名前と部署", ["側", "組", "名前か人数", "部署", "役割"], rows, [1.7, 3.0, 1.7, 2.8, 2.8],
                detail=sec.get("detail"), source=sec.get("source_label"))
    deck.lead_text = keep


def r_org(deck, root, sec):
    import kickoff
    import org_layout
    st = load_yaml(root, sec["source"]["stakeholders"]) or {}
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    # 左右は参画者の表の side だけで決める（部署の文字の会社名で分けない。side の無い役割は図の下に出し、検査 PK7 が知らせる。独立レビュー T2）
    chart = org_layout.org_chart(st.get("items", []), pl.get("team", []), st.get("meetings", []), sec.get("levels"))
    sides = dict(chart["sides"])
    if getattr(deck, "lead_text", None) and "{org_link}" in deck.lead_text:   # 冒頭の文の矢印の説明は、線の端（窓口か PM か）に合わせる
        link = _org_link(sides, chart["mids"])
        deck.lead_text = re.sub(r"\{org_link\}。?", link + "。" if link else "", deck.lead_text).strip()
    present = [k for k in sides if k in org_layout.INNER_SIDES]
    if len(present) == 1 and getattr(deck, "lead_text", None):   # 片方の側しか無いのに「左が発注元、右が開発側」と言わない
        deck.lead_text = deck.lead_text.replace("発注元と開発側の体制", f"{present[0]}の体制").replace("左が発注元、右が開発側で、", "")
    notes = _org_notes(chart["unassigned"])
    notes += [f"このほかの{side}の利用者: " + "・".join(org_layout.role_of(p) for p in ps) for side, ps in chart["others"].items()]
    outside = sum(len(ps) for ps in chart["outside"].values())   # 人数は、組にいる人と重なっていると事実とずれる。役割の数で言う
    if outside:
        said = f"組に入っていない役割: {outside} つ（次の枚の表）"
        joined = f"{notes[-1]}　／　{said}" if notes else ""   # 「。」でつなぐと置くときに折れる
        if joined and est_lines(joined, W - 2 * MARGIN, SIZES["note"]) == 1:   # 今ある注記の行に続け、図の場所を削らない
            notes[-1] = joined
        else:
            notes.append(said)
    ub = _org_unsided(kickoff, chart["unsided"], 0)
    note_h = sum(text_h(t, W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04)) for t in notes) + (ub["h"] + Inches(0.08) if ub else 0)
    items, guide, sent = _org_fit(chart, FIG_BOTTOM - note_h - Inches(0.08))
    detail = bool(chart["others"] or chart["outside"]) or sent
    meets = st.get("meetings", [])
    title = _msg(sec, f"体制: 役割 {chart['roles']} つを会議体 {len(meets)} つでつなぐ。未決の箱 {chart['tbd']}・担当未定の役割 {len(chart['unassigned'])}")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    y = (items_bottom(items) if items else BODY_TOP) + Inches(0.08)
    if ub:   # 所属の無い参画者の枠（図の下）
        ub["y"] = y
        items = items + [ub]
        y += ub["h"] + Inches(0.08)
    draw_layout(s, items)
    for txt in notes:
        hh = text_h(txt, W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04))
        textbox(s, MARGIN, y, W - 2 * MARGIN, hh, txt, pt=SIZES["note"], color=MUTED)
        y += hh
    if guide:
        hh = text_h(guide, W - 2 * MARGIN, SIZES["note"], pad=Inches(0.04))
        textbox(s, MARGIN, y, W - 2 * MARGIN, hh, guide, pt=SIZES["note"], color=MUTED, name="続く枚の案内")
        y += hh
    y += Inches(0.15)
    if detail:
        _org_detail_page(deck, sec, org_layout.org_detail_rows(chart))
        y = FIG_BOTTOM + 1   # 会議体の表は組の表の後の枚へ
    # 会議体は名前・目的・頻度の要約だけ。出る人・時期・ここで決めることなどの詳細は会議体一覧の Excel（DOC-R13。オーナー指摘 101。2026-12-20）。
    # 出る人は「会議体の出席」の枚（役割 × 会議体）でも見られる
    carry = None   # 図の下に入らない注記は、次の枚（会議体の一覧）の表の上へ送る
    if sec.get("meetings_note") and meets:
        mw = min(W - 2 * MARGIN, cap_w(SIZES["note"]))   # 1 行 LB.BODY_MAX 字まで（オーナー指摘 115）
        hh = text_h(sec["meetings_note"], mw, SIZES["note"], pad=Inches(0.04))
        if y + hh <= TABLE_ROOM:
            textbox(s, MARGIN, y, mw, hh, sec["meetings_note"], pt=SIZES["note"], color=MUTED, name="会議体の詳細の置き場所")
            y += hh
        else:
            carry = sec["meetings_note"]
    heads = ["会議体", "目的", "頻度"]
    rows = [[x["name"], str(x.get("purpose", "—")), x.get("frequency", "—")] for x in meets]
    widths = [2.6, 6.2, 3.2]
    ws = col_ws(W - 2 * MARGIN, widths)
    k = 0 if (carry or detail) else split_rows([row_height(r, ws, SIZES["table"]) for r in rows], (TABLE_ROOM - BODY_TOP) / ROW_SCALE - HEAD_H,
                                              first=(TABLE_ROOM - y) / ROW_SCALE - HEAD_H, can_skip=True)[0]
    fit_rows = rows[:k]
    if fit_rows:
        table(s, MARGIN, y, W - 2 * MARGIN, heads, fit_rows, widths)
    rest = rows[len(fit_rows):]
    if rest:   # 会議体の枚の冒頭の文は会議体を言う（矢印の無い枚で矢印を説明しない）
        keep, deck.lead_text = deck.lead_text, "発注元と開発側をつなぐ会議体の名前・目的・頻度を示す。"
        paged_table(deck, "体制: 会議体の一覧" + ("の残り" if fit_rows else ""), heads, rest, widths, detail=sec.get("detail"), top_note=carry)
        deck.lead_text = keep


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
                with pdf_guard.guard():
                    doc = pymupdf.open(str(ICONS / f))
                    doc[0].get_pixmap(dpi=144, alpha=True).save(str(png))
            except MemoryError:
                raise
            except OSError:
                raise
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
    items = layout_arch(users, zones, ext, links, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP, cross_elsewhere=sep)
    n_short = sum(1 for it in items if it.get("short"))
    notes = [sec.get("note")] if sec.get("note") else []
    if n_short:
        notes.append(f"文の長い要素 {n_short} は、案の最初の 1 文か形の名前で示した（全文は付録の表）")
    if inferred:
        notes.append(f"未確認: 要素の種類は推定（{inferred} 件）")
    title = _msg(sec, f"全体図: 要素 {n} のうち {tbd_n} が未決（破線）。利用者 {len(users)}・外部のシステム {len(ext)}")
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note="・".join(notes) or None, source=sec.get("source_label"))
    draw_layout(s, items)
    if sep:
        s2 = deck.add("図・表", f"全体図（続き）: 全体にかかる要素 {len(cross)} のうち {sum(m['tbd'] for m in cross)} が未決",
                      covers=sec.get("covers"), detail=sec.get("detail"), note="・".join(x for x in notes if "最初の 1 文" not in x) or None, source=sec.get("source_label"))
        draw_layout(s2, layout_cross(cross, MARGIN, BODY_TOP, W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP))
    if sec.get("appendix", True):
        deck.appendix.append(("全体図の各要素の案", ["ID", "区画", "形", "案（TBD は未決）"],
                              [[it["id"], it.get("layer", ""), ELEM_KINDS.get(it.get("kind") or infer_kind(it.get("layer", ""), it.get("choice", ""))),
                                str(it.get("choice", ""))] for it in a.get("items", [])], [0.9, 1.6, 1.5, 8.0], None))


# ---------------------------------------------------------------- 大日程（master_schedule）
MONTH_RE = re.compile(r"(\d{4})-(\d{1,2})")
GATE_RE = re.compile(r"(?:フェーズゲート|関門)\s*\d*\s*[:：]\s*([^（(]+)[（(].*?(?:タグ\s*)?([a-z]+/v\d+)")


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
            phases.append({"id": str(p.get("id", "")), "name": str(p.get("name", "")), "label": str(p.get("label") or ""), "s": s_, "e": e_, "s_tbd": s_ is None, "e_tbd": e_ is None,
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
            phases.append({"id": f"WBS {k}", "name": re.sub(r"（.*", "", str(top.get("task", ""))).strip() or str(top.get("task", "")), "s": s_, "e": e_, "s_tbd": _ym(top.get("start")) is None,
                           "e_tbd": _ym(top.get("end")) is None, "gate": gate, "status": str(top.get("status") or ""), "inquiry": None})
        from_wbs = True
    # 里程標: milestones（name・date）と dates（what・date）。HTML の大日程と同じ
    mils = [{"name": str(m.get("name") or m.get("what") or ""), "m": _ym(m.get("date")), "gate": str(m.get("gate") or ""), "date": str(m.get("date") or "")}
            for m in list(plan.get("milestones") or []) + list(plan.get("dates") or []) if isinstance(m, dict)]
    known = [v for p in phases for v in (p["s"], p["e"]) if v is not None] + [m["m"] for m in mils if m["m"] is not None]
    t = today or datetime.date.today()
    tm = t.year * 12 + t.month - 1
    f_ = _ym(ms.get("from")) if ms.get("from") else (min(known) if known else tm)
    to_ = _ym(ms.get("to")) if ms.get("to") else (max(known) if known else f_ + 12)
    to_ = max(to_, f_ + 12)  # 1 年より短い日程でも 13 か月の格子で見せる（先の見通しの枠）
    return {"from": f_, "to": to_, "phases": phases, "milestones": mils, "from_wbs": from_wbs, "today": tm, "today_day": t.day}


SCHED_ROW_FLOORS = (Inches(0.38), Inches(0.33))   # 大日程のフェーズの行の高さの下限（矢羽根が入る高さ）。入らなければ次の値に下げる
PP_WIDTH = 1 / 1.12   # PowerPoint の字は LibreOffice の見積もりより 1 割ほど広い（label_w と同じ倍率）。行の折り返しはこの幅で見積もる
MIL_LANES = 2   # 里程標の名前を◆の下に並べる段の数の上限。入らない分は表の下の「里程標の一覧」へ


def mil_lanes(ml, mw, f_, grid_w, pt, max_lanes=MIL_LANES):
    """里程標の名前を◆の下に置く。隣の月の名前と重なれば下の段へ回す（max_lanes 段まで）。
    返す: ([(m, x, y, 幅, 高さ)]（x は格子の左端から）, 行の高さ, 入らなかった里程標)。"""
    pad = Inches(0.08)
    out, lanes, over = [], [], []   # lanes: [(右端, 段の上, 段の高さ)]
    for m in sorted(ml, key=lambda m_: m_["m"]):
        cx = int(mw * (m["m"] - f_ + 0.5))
        tw = int(min(label_w(m["name"], pt) + pad, max(mw * 3, Inches(1.4)), grid_w))
        th = text_h(m["name"], tw - Inches(0.04), pt, pad=pad)
        lx = max(0, min(cx - tw // 2, int(grid_w) - tw))
        k = next((i for i, ln in enumerate(lanes) if ln[0] + Inches(0.04) <= lx), None)
        if k is None and len(lanes) >= max_lanes:
            over.append(m)
            continue
        if k is None:
            top = (lanes[-1][1] + lanes[-1][2]) if lanes else 0
            lanes.append([0, top, th])
            k = len(lanes) - 1
        lanes[k][0] = lx + tw
        lanes[k][2] = max(lanes[k][2], th)
        out.append((m, lx, k, tw, th))
    # 段の高さが後で伸びたら、下の段の上を詰め直す
    tops, cur = [], 0
    for ln in lanes:
        tops.append(cur)
        cur += ln[2]
    fixed = [(m, lx, tops[k], tw, th) for m, lx, k, tw, th in out]
    return fixed, Inches(0.22) + cur + Inches(0.04), over


def phase_spans(model):
    """（spans を持つ model はそれを返す）各フェーズを描く月の範囲 (始め, 終わりの次) を小数の月で返す。分かっている月はそのまま。
    分からない端は HTML の大日程（diagrams.fig_master_schedule）と同じく、前のフェーズの終わりから次に分かっている月までを
    並びの順に等分して置く。位置と長さは期間を表さない（注に書く）。"""
    if model.get("spans"):
        return model["spans"]
    ph = model["phases"]
    lo, hi = model["from"], model["to"] + 1
    out = []
    for i, p in enumerate(ph):
        prev = out[-1][1] if out else lo
        if p["s"] is not None:
            s = float(p["s"])
        elif p["e"] is not None:
            s = min(prev, p["e"] + 1 - 1.0)   # 終わりだけ分かる: 前の終わりから（終わりより後なら 1 か月前から）
        else:
            s = prev
        if p["e"] is not None:
            e = float(p["e"] + 1)
        else:
            t, k = hi, len(ph) - i
            for j in range(i + 1, len(ph)):
                q = ph[j]
                if q["s"] is not None and q["s"] > s:
                    t, k = q["s"], j - i
                    break
                if q["e"] is not None and q["e"] + 1 > s:
                    t, k = q["e"] + 1, j - i + 1
                    break
            e = s + max(0.6, (t - s) / max(k, 1))
        s = min(max(s, lo), hi - 0.6)
        e = min(max(e, s + 0.6), hi)
        out.append((s, e))
    return out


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
    # 行の名前: 大日程のフェーズは名前だけ（ID を出すと名前に置き換えられて「提案と契約 提案と契約」になる）。WBS の作業は番号も
    labels = {p["id"]: (f"{p['id']} {p['name']}" if p["id"].startswith("WBS") else (p["name"] or p["id"])) for p in ph}
    # 里程標の名前は◆の下に 2 段まで。入らない分は「里程標の一覧」（名前・日付）の小さな表を大日程の表の下に置く。
    # フェーズが多くて入らなければ名前の段を 1 段・0 段に減らし、それでも一覧が入らなければ一覧は次の枚（model["_ms_over"]、呼ぶ側が足す）
    lst_cols = ["里程標", "日付"] * 2
    lst_w = [3, 1.2, 3, 1.2]

    def lst_rows(ov):
        r_ = [[m["name"], m["date"] or _ym_text(m["m"])] for m in sorted(ov, key=lambda m_: m_["m"])]
        half = (len(r_) + 1) // 2
        return [r_[i] + (r_[i + half] if i + half < len(r_) else ["", ""]) for i in range(half)]

    # 行の高さは字の見積もり（row_height）に初めの倍率（ROW_SCALE_BASE）を掛けてファイルに書く。行は 1〜2 行の字で、PowerPoint の
    # 字の高さはこれより低いので伸びない。PowerPoint の測りで他の表のために上げた倍率（ROW_SCALE）は使わない（上げると大日程が入らなくなる）。
    # 折り返しは PowerPoint の字の幅（LibreOffice より広い）を見込み、列の幅を狭めて見積もる
    def fit(name_w, gate_w, lanes_, floor=SCHED_ROW_FLOORS[0]):
        mw = (w - name_w - gate_w) / n
        # 里程標の行は「里程標」の字が入る高さより低くしない（低いと PowerPoint が行を伸ばし、表が下の帯に届く）
        mil_h = max(mil_lanes(ml, mw, f_, w - name_w - gate_w, pt, lanes_)[1], int(row_height(["里程標"], [int(name_w * PP_WIDTH)], tp) * ROW_SCALE_BASE)) if ml else 0
        need = [max(floor, int(row_height([labels[p["id"]], p["gate"] or "—"], [int(name_w * PP_WIDTH), int(gate_w * PP_WIDTH)], tp) * ROW_SCALE_BASE)) for p in ph]
        return mw, mil_h, need, head_h + mil_h + sum(need)

    # フェーズの名前とフェーズゲートの列を広げて行の高さを抑える（月の列は 0.42in 以上を残す）。入る最初の幅を採る。
    # 入らなければ里程標の名前の段を減らし、それでも入らなければ行の下限を下げる（冒頭の文・見出しで本文が低い枚）
    cands = [(Inches(a_), Inches(b_)) for a_, b_ in ((2.3, 1.5), (2.8, 1.8), (3.3, 2.0))]
    cands = [c for c in cands if (w - c[0] - c[1]) / n >= Inches(0.42)] or cands[:1]
    h0, choice = h, None
    for floor in SCHED_ROW_FLOORS:
        for lanes_ in ((MIL_LANES, 1, 0) if ml else (MIL_LANES,)):
            for here in (True, False):
                for c in cands:
                    ov_ = mil_lanes(ml, (w - c[0] - c[1]) / n, f_, w - c[0] - c[1], pt, lanes_)[2] if ml else []
                    lh_ = (table_height(lst_rows(ov_), lst_w, w, SIZES["note"]) * ROW_SCALE + Inches(0.12)) if (ov_ and here) else 0
                    if fit(*c, lanes_, floor)[3] <= h0 - lh_:
                        choice = (c, lanes_, here, lh_, floor)
                        break
                if choice:
                    break
            if choice:
                break
        if choice:
            break
    model["_fit"] = choice is not None   # 呼ぶ側（r_master_schedule）が、入らなければフェーズの行で枚を分ける
    if choice is None:   # どれでも入らない: 一番詰めた形で描く（崩れの検査で拾う）
        choice = (cands[-1], 0, False, 0, SCHED_ROW_FLOORS[-1])
    (name_w, gate_w), mlanes, list_here, lst_h, floor = choice
    h = h0 - lst_h
    mw, mil_h, need, _ = fit(name_w, gate_w, mlanes, floor)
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
                txt = "フェーズゲート" if last else ""
            else:
                m = f_ + j - 1
                lead = j == 1 or (kind == "year" and m % 12 == 0) or (kind == "q" and m % 3 == 0)  # まとめる列の先頭だけに書く（結合で文字が重ならない）
                span = 1
                if kind == "year" and lead:   # 結合する列の数（年の残りの月）。入らなければ「年」を外し、それでも入らなければ下 2 桁
                    span = min(12 - m % 12, to_ - m + 1)
                yl = next((c_ for c_ in (f"{m // 12} 年", f"{m // 12}", f"'{m // 12 % 100:02d}") if est_lines(c_, int(mw * span) - Inches(0.14), tp) == 1), f"'{m // 12 % 100:02d}")
                txt = {"year": yl if lead else "", "q": f"Q{m % 12 // 3 + 1}" if lead else "",
                       "month": f"{m % 12 + 1}月" if est_lines("12月", int(mw) - Inches(0.14), tp) == 1 else f"{m % 12 + 1}"}[kind]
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
    spans = phase_spans(model)

    def X(v):
        return x + name_w + int(mw * (v - f_))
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
        # 月の分からない端は、並びの順に前後の分かっている月の間を等分して置く（HTML の大日程と同じ。長さと位置は期間を表さない）
        s_, e_ = spans[i]
        ax, ax2 = X(s_) + Inches(0.03), X(e_) - Inches(0.03)
        tbd = p["s_tbd"] or p["e_tbd"]
        shape = "chevron" if first_drawn else "pentagon"
        first_drawn = True
        inner = ax2 - ax - 2 * tip - Inches(0.08)
        # 矢羽根の中の名前: 全部の名前 → 短い名前（label）→ 括弧書きを外した名前 → 先頭の語（「結合テスト」→「結合」）の順で 1 行に入るものを出す。
        # どれも入らなければ出さない（左の列に名前がある）
        nm = p["name"]
        head = re.match(r"^(.+?)(?:テスト|の|（|\(|・|\s)", nm)
        cands_ = [nm, p.get("label") or "", re.sub(r"[（(].*", "", nm).strip(), head[1] if head else ""]
        txt = next((c_ for c_ in cands_ if c_ and inner > 0 and Pt(pt) * text_width_em(c_) * 1.05 + Inches(0.04) <= inner), "")   # 1 行に入る（text_h は細い枠を 0.3in とみなすので使わない）
        items.append({"type": "node", "id": f"PH{i}", "role": f"矢羽根:{p['id']}", "x": ax, "y": ay, "w": ax2 - ax, "h": ah, "text": txt,
                      "style": "arrow_tbd" if tbd else "arrow", "pt": pt, "shape": shape, "adj": [tip / ah],
                      "inset": (Inches(0.04), Inches(0.01), Inches(0.04), Inches(0.01))})
        # 札: 終了の未決と「仮」は矢羽根の右、開始の未決は左。右に入らなければ左へ回す
        both = p["s"] is None and p["e"] is None
        rt = (["期間 未決"] if both else ["終了 未決"] if p["e_tbd"] else []) + (["仮"] if p["status"] == "仮" else [])
        lt = ["開始 未決"] if p["s_tbd"] and not both else []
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
        placed, _, over = mil_lanes(ml, mw, f_, w - name_w - gate_w, pt, mlanes)
        for k, m in enumerate(over):   # 名前の入らない里程標も◆は月の列に置く（名前と日付は下の一覧）
            cx = xs[m["m"] - f_] + int(mw / 2)
            d_ = Inches(0.18)
            items.append({"type": "node", "id": f"MSo{k}", "role": f"里程標:{m['name']}", "x": cx - d_ // 2, "y": my + Inches(0.04), "w": d_, "h": d_,
                          "text": "", "style": "milestone", "shape": "diamond"})
        model["_ms_over"] = [] if list_here else over
        if over and list_here:
            ty_ = y + int(sum(hts)) + Inches(0.12)
            tb_ = table(slide, x, ty_, w, lst_cols, lst_rows(over), widths=lst_w, pt=SIZES["note"])
            tb_.name = "表:里程標の一覧"
        for k, (m, lx, ly, tw_, th_) in enumerate(placed):
            cx = xs[m["m"] - f_] + int(mw / 2)
            d_ = Inches(0.18)
            items.append({"type": "node", "id": f"MS{k}", "role": f"里程標:{m['name']}", "x": cx - d_ // 2, "y": my + Inches(0.04), "w": d_, "h": d_,
                          "text": "", "style": "milestone", "shape": "diamond"})
            items.append({"type": "text", "x": xs[0] + lx, "y": my + Inches(0.22) + ly, "w": tw_, "h": th_,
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
        msg.append("WBS の一番上の階層から作った（名前の括弧書きは省いた）")
    tbd = [p["id"] + (f"（{p['inquiry']}）" if p.get("inquiry") else "") for p in model["phases"] if p["s_tbd"] or p["e_tbd"]]
    if tbd:
        msg.append("破線と「未決」は月が TBD" + (": " + "・".join(tbd) if len(tbd) <= 3 else f"（{len(tbd)} つ）")
                   + "。前後の分かる月の間に順に等分して置いた（長さと位置は期間を表さない）")
    tm, f_, to_ = model["today"], model["from"], model["to"]
    if f_ <= tm <= to_:   # 線を引かないときは何も書かない
        msg.append(f"赤の縦線は作った日（{_ym_text(tm)}）")
    return msg


def schedule_title(model):
    n = model["to"] - model["from"] + 1
    tbd = sum(1 for p in model["phases"] if p["s_tbd"] or p["e_tbd"])
    return f"大日程: {_ym_text(model['from'])}〜{_ym_text(model['to'])}（{n} か月）。フェーズ {len(model['phases'])}" + (f"、うち {tbd} の月が未決" if tbd else "")


def schedule_parts(deck, model) -> list[dict]:
    """大日程を何枚に分けるか。1 枚の表に入れば [model]。入らなければ、フェーズの行を前から同じ数ずつ分けた枚（月の列は同じ。
    里程標は最後の枚）。字は表の字のまま下げない（MIN_PT）。入るかは、同じ寸法の白紙の枚に描いて draw_schedule の判定で見る。"""
    ph = model["phases"]

    def fits(m) -> bool:
        prs = Presentation()
        prs.slide_width, prs.slide_height = deck.prs.slide_width, deck.prs.slide_height
        s = prs.slides.add_slide(prs.slide_layouts[6])
        m = copy.deepcopy(m)
        draw_schedule(s, m, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
        return bool(m.get("_fit", True))

    if len(ph) <= 1 or fits(model):
        return [model]
    for c in range(2, len(ph) + 1):
        size = -(-len(ph) // c)
        chunks = [ph[i:i + size] for i in range(0, len(ph), size)]
        parts = [dict(model, phases=ch, milestones=model["milestones"] if j == len(chunks) - 1 else []) for j, ch in enumerate(chunks)]
        if all(fits(p) for p in parts):
            return parts
    return [model]


def r_master_schedule(deck, root, sec):
    plan = load_yaml(root, sec["source"]["plan"]) or {}
    model = schedule_model(plan)
    if not model["phases"]:
        deck.add("本文", _msg(sec, "大日程: 原本にフェーズが無い"), covers=sec.get("covers"), detail=sec.get("detail"),
                 note="PJ 計画に大日程も WBS の一番上の階層も無い", source=sec.get("source_label"))
        return
    note = "凡例: " + "・".join(schedule_notes(model) + ([sec["note"]] if sec.get("note") else []))
    parts = schedule_parts(deck, model)
    title = _msg(sec, schedule_title(model))
    over = []
    for k, part in enumerate(parts, 1):
        s = deck.add("図・表", title + (f"（{k}/{len(parts)}）" if len(parts) > 1 else ""), covers=sec.get("covers"), detail=sec.get("detail"),
                     note=note, source=sec.get("source_label"))
        draw_schedule(s, part, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)
        over += part.get("_ms_over") or []
    if over:   # 大日程の表の下に入らなかった里程標の名前と日付
        ov = sorted(over, key=lambda m_: m_["m"])
        paged_table(deck, f"里程標の一覧 {len(ov)} 件（大日程の続き。◆は大日程の月の列にある）", ["里程標", "日付"],
                    [[m["name"], m["date"] or _ym_text(m["m"])] for m in ov], widths=[4, 1.5], detail=sec.get("detail"), source=sec.get("source_label"))


def _has_steps(m: dict) -> bool:
    return any(isinstance(sl, dict) and sl.get("type") == "item_tables" and sl.get("style") == "sentences" for sl in m.get("slides") or [])


def _shots_digest(root: pathlib.Path, mapping_path: pathlib.Path) -> str | None:
    """手順の頁に載る画面の写しの控え（原本の置き場の物なので、どの場所で比べても同じ）。写しを使わない対応表は None（比べない）。"""
    if not _has_steps(yaml.safe_load(pathlib.Path(mapping_path).read_text(encoding="utf-8"))):
        return None
    import manual_shots as MS
    return MS.digest(pathlib.Path(root))


def select_items(root, sec):
    """表・集計の行を原本から取り出す。path（点で区切る）か parts（[{path, tag}]: 複数の欄を 1 つの表に。_tag に区分の名前）。
    where（{key: 正規表現}）で絞り、sort（[{key, order}]）で並べる。文字列の行は {"_": 文字列} にする（key "." で読む）。"""
    d = load_yaml(root, sec["source"]) or {}

    def at(path):
        v = d
        for k in str(path).split("."):
            v = v.get(k, []) if isinstance(v, dict) else []
        return v or []
    items = []
    for part in sec.get("parts") or [{"path": sec.get("path", "items"), "tag": None}]:
        for no, it in enumerate(at(part["path"]), 1):
            it = dict(it) if isinstance(it, dict) else {"_": it}
            it["_no"], it["_fno"] = str(no), f"F{no}"   # 原本の並びの番号（図の番号と表の行を合わせる。クラウドの構成図）
            if part.get("tag"):
                it["_tag"] = part["tag"]
            it["_tbd"] = "TBD を含む" if "TBD" in json.dumps(it, ensure_ascii=False, default=str) else "TBD なし"
            items.append(it)
    if sec.get("open_only"):   # 範囲の論点の表: もう決まった物を未決として出さない（範囲の図と同じ判定）
        items = RM.open_points(items)
    for key, pat in (sec.get("where") or {}).items():
        items = [it for it in items if re.search(str(pat), fmt_cell(_get(it, key)))]
    if sec.get("by_process"):   # 業務単位: _process（業務の名前の並び）を足し、最初の業務の順に並べる（tools/req_model.py）
        items = by_process(root, sec, items)
    for rule in reversed(sec.get("sort") or []):
        order = [str(x) for x in rule.get("order", [])]
        items.sort(key=lambda it: order.index(str(_get(it, rule["key"]))) if str(_get(it, rule["key"])) in order else len(order))
    return items


def _fill_title(text, rows, total, items=None):
    """題の差し込み: {n} 出した行の数・{total} 全部の数・{tbd} TBD を含む行の数・{dist:key} 値ごとの数・{count:key=値} その値の数・
    {tbd?ある時の文|0 の時の文}（ある時の文の # は TBD の数。「0 つが未決」のような言い回しにしない）。"""
    tbd = sum(1 for r in rows if any(isinstance(v, str) and "TBD" in v for v in r))
    items = items or []
    text = re.sub(r"\{tbd\?([^|}]*)\|([^}]*)\}", lambda m_: m_[1].replace("#", str(tbd)) if tbd else m_[2], str(text))

    def dist(key):
        c = {}
        for it in items:
            v = fmt_cell(_get(it, key))
            c[v] = c.get(v, 0) + 1
        return "・".join(f"{k} {v}" for k, v in sorted(c.items(), key=lambda kv: -kv[1]))
    text = re.sub(r"\{dist:([^}]+)\}", lambda m_: dist(m_[1]), str(text))
    text = re.sub(r"\{count:([^=}]+)=([^}]*)\}", lambda m_: str(sum(1 for it in items if re.search(m_[2], fmt_cell(_get(it, m_[1]))))), text)
    return text.replace("{n}", str(len(rows))).replace("{total}", str(total)).replace("{tbd}", str(tbd))


def r_table(deck, root, sec):
    items = select_items(root, sec)
    cols = sec["columns"]
    def cell(c, it):
        return ref_cell(deck, c, _get(it, c["key"])) or value_text(c["key"], _get(it, c["key"])) or \
            fmt_cell(_get(it, c["key"]) if c["key"] in ("id", ".") or c.get("raw") else named(_get(it, c["key"])), c.get("kind"))
    all_rows = [[cell(c, it) for c in cols] for it in items]
    labels, note = [c["label"] for c in cols], sec.get("note")
    for j, c in enumerate(cols):   # 原本の文の金額（「約 18 万円」）は、列名の単位の数にする。読み切れない値があれば原文のまま
        if c.get("money") != "千円":
            continue
        in_sen, got, lost = EST.monthly_column([_get(it, c["key"]) for it in items], [it.get("item") or it.get("id") or "" for it in items])
        for row, v in zip(all_rows, got):
            row[j] = v
        if not in_sen:
            labels[j] = labels[j].replace("（千円）", "")
        if lost:
            note = "。".join(x for x in (note, lost) if x)
    rows = all_rows[: sec["limit"]] if sec.get("limit") else all_rows
    idx = next((i for i, c in enumerate(cols) if c["key"] == "id"), None)
    prefix = sec.get("cover_prefix")
    emph_of = lambda ch: {(ri, cj) for ri, r in enumerate(ch) for cj, v in enumerate(r) if isinstance(v, str) and v.startswith("TBD")}
    target = deck.appendix if sec.get("appendix") else None
    title = _fill_title(sec["title"], rows, len(all_rows), items)
    args = (title, labels, rows, [c.get("width", 1) for c in cols], [c.get("align", "l") for c in cols])
    cov = (lambda ch: [f"{prefix}{r[idx]}" for r in ch]) if (prefix and idx is not None) else None
    if not rows and sec.get("if_none"):   # 0 件のときは空の表でなく、無いと書く
        args = args[:2] + ([[sec["if_none"] if i == 1 else "—" for i in range(len(cols))]],) + args[3:]
        cov = None
    if target is not None:
        target.append(args + (cov,))
        return
    paged_table(deck, *args[:2], args[2], args[3], args[4], covers_of=cov or (lambda ch: sec.get("covers", [])),
                detail=sec.get("detail"), note=note, source=sec.get("source_label"), emph_of=emph_of)
    if sec.get("limit") and len(all_rows) > len(rows) and sec.get("rest_title"):   # 上位だけ本編に出し、全件は付録へ
        deck.appendix.append((_fill_title(sec["rest_title"], all_rows, len(all_rows), items),) + args[1:2] + (all_rows,) + args[3:] + (cov,))


def r_item_tables(deck, root, sec):
    """1 件に 1 つの表（操作マニュアルの、したいことごとの操作）。題は title の {欄} をその件の値にし、above の欄を表の上に「見出し: 値」で出す。
    rows は件の中の並びの欄。列の _no は件の中の番号。style: sentences は、表にせず番号つきの文と画面の写しで出す（r_item_steps）。"""
    if sec.get("style") == "sentences":
        r_item_steps(deck, root, sec)
        return
    cell = lambda it, k: str(it["_no"]) if k == "_no" else (value_text(k, _get(it, k)) or fmt_cell(named(_get(it, k))))   # noqa: E731
    for it in select_items(root, sec):
        rows = [r if isinstance(r, dict) else {"_": r} for r in it.get(sec["rows"]) or []]
        title = re.sub(r"\{(\w+)\}", lambda m_, it=it: fmt_cell(named(_get(it, m_[1]))), sec["title"])
        above = "\n".join(f"{a['label']}: {cell(it, a['key'])}" for a in sec.get("above") or [] if _get(it, a["key"]))
        paged_table(deck, title, [c["label"] for c in sec["columns"]],
                    [[cell({**r, "_no": n}, c["key"]) for c in sec["columns"]] for n, r in enumerate(rows, 1)],
                    [c.get("width", 1) for c in sec["columns"]], covers_of=lambda ch: sec.get("covers", []), detail=sec.get("detail"),
                    note=sec.get("note"), source=sec.get("source_label"), top_note=above or None)


# ---------------------------------------------------------------- 操作マニュアルの手順（番号つきの文と、画面の写し）
STEP_PT, TALL_PT = 14, 18          # 画面の写しと並べる頁の字・画面の無い手順だけの頁の字
STEP_MOST = 6                      # 1 枚の手順の数の上限（超える分は、同じ画面をもう一度出して番号を続ける。字を小さくして詰めない）
STEP_X, STEP_W, STEP_GAP, STEP_RIGHT = Inches(0.4), Inches(4.0), Inches(0.28), Inches(0.35)
STEP_BOTTOM = Inches(6.98)
STEP_RED = RGBColor(0xE0, 0x00, 0x1B)   # 写しの上の印。画面の色と重ならない赤
MARK_D = Inches(0.26)
STEP_NONE = ("", "—", "-", "なし", "特になし")


def _step_no(n: int) -> str:
    return chr(0x2775 + n) if n <= 10 else (chr(0x24EB + n - 11) if n <= 20 else f"{n}.")


def _step_lines(v) -> list[str]:
    """原本の値（文・文の並び・改行のある文）を、客先向けに整えた行にする（内の番号と道具の字は表と同じ整え方で外す）。"""
    parts = v if isinstance(v, list) else str(v or "").split("\n")
    return [t for t in (fmt_cell(str(x).strip()).strip() for x in parts if str(x).strip()) if t not in STEP_NONE]


def _step_text(r: dict) -> tuple[str, str]:
    """手順の文（すること。どうなるか。）と注意。並びと改行は、段落の中の改行（\v）で 1 行ずつにする。"""
    do, expect, note = (_step_lines(r.get(k)) for k in ("do", "expect", "note"))
    sep = "\v" if len(do) > 1 or len(expect) > 1 else ""
    return sep.join(x.rstrip("。") + "。" for x in (*do, *expect)), "\v".join(note)


def _step_h(r: dict, width, pt, gap) -> int:
    inner = width - Inches(0.46)
    text, note = _step_text(r)
    h = est_lines(text, inner, pt) * Pt(pt * 1.3) + Pt(gap)
    if note:
        h += est_lines("注意: " + note, inner, pt - 2) * Pt((pt - 2) * 1.3)
    return int(h)


def _step_pages(rows: list, width, room, pt, gap) -> list[list]:
    """rows は [(番号, 手順)]。高さと数の上限で頁に分ける。"""
    out, cur, used = [], [], 0
    for n, r in rows:
        h = _step_h(r, width, pt, gap)
        if cur and (used + h > room or len(cur) >= STEP_MOST):
            out.append(cur)
            cur, used = [], 0
        cur.append((n, r))
        used += h
    return out + [cur] if cur else out


def _step_box(slide, rows: list, x, y, w, h, pt, gap) -> None:
    tb = slide.shapes.add_textbox(x, y, w, h)
    tb.name = "手順の文"
    tf = tb.text_frame
    tf.word_wrap = True
    tf.margin_left = tf.margin_right = Inches(0.04)
    tf.margin_top = tf.margin_bottom = 0
    hang = Inches(0.36)

    def paragraph(first: bool, indent):
        p = tf.paragraphs[0] if first else tf.add_paragraph()
        pPr = p._p.get_or_add_pPr()
        pPr.set("marL", str(int(hang)))
        pPr.set("indent", str(int(-indent)))
        return p
    for k, (n, r) in enumerate(rows):
        text, note = _step_text(r)
        p = paragraph(k == 0, hang)
        tabs = etree.SubElement(p._p.get_or_add_pPr(), qn("a:tabLst"))
        etree.SubElement(tabs, qn("a:tab")).set("pos", str(int(hang)))
        head = p.add_run()
        head.text = _step_no(n) + "\t"
        _font(head, pt + 2, False, STEP_RED)
        _put_runs(p, text, w - Inches(0.46), pt, False, INK)
        p.space_after = Pt(2 if note else gap)
        if note:
            q = paragraph(False, 0)
            _put_runs(q, "注意: " + note, w - Inches(0.46), pt - 2, False, MUTED)
            q.space_after = Pt(gap)


def _mark_spots(image, frames: list, d: float) -> list[tuple[float, float]]:
    """番号の丸の左上（写しの画素）。枠の周りのうち、字や線にも、ほかの枠や丸にも掛からない所を選ぶ。"""
    side = int(d) + 2                  # 写しの左右の外にも置ける
    pad = PILImage.new("L", (image.width + 2 * side, image.height), 255)
    pad.paste(image.convert("L"), (side, 0))
    px = pad.load()

    def ink(x0: int, y0: int, n: int) -> float:
        if x0 < 0 or y0 < 0 or x0 + n > pad.width or y0 + n > pad.height:
            return 10.0
        c = sum(abs(px[i, j] - px[i + 1, j]) > 20 or abs(px[i, j] - px[i, j + 1]) > 20 for j in range(y0, y0 + n - 1) for i in range(x0, x0 + n - 1))
        return c / ((n - 1) ** 2)
    taken: list = []
    for k, (x0, y0, x1, y1) in enumerate(frames):
        cx, cy, g = (x0 + x1) / 2, (y0 + y1) / 2, 3
        spots = [(x0 - d - g, cy - d / 2, 0), (x1 + g, cy - d / 2, 0), (x0 - d * 0.7, y0 - d * 0.7, 0.005), (cx - d / 2, y1 + g, 0.005),
                 (cx - d / 2, y0 - d - g, 0.005), (x1 + g + d * 0.6, cy - d / 2, 0.008), (x1 - d - g, cy - d / 2, 0.02),
                 (x1 - d * 0.3, y0 - d * 0.7, 0.01), (x0 + g, y1 + g, 0.01)]

        def score(c, k=k):
            b = (c[0] + 4, c[1] + 4, c[0] + d - 4, c[1] + d - 4)
            hit = any(b[0] < o[2] and b[2] > o[0] and b[1] < o[3] and b[3] > o[1] for i, o in enumerate(frames) if i != k)
            hit = hit or any((c[0] - tx) ** 2 + (c[1] - ty) ** 2 < (d * 0.97) ** 2 for tx, ty in taken)
            e = ink(int(c[0]) + side, int(c[1]), int(d))
            return e + (0.3 if e > 0.01 else 0.0) + c[2] + (1.0 if hit else 0.0)
        best = min(spots, key=score)
        taken.append((best[0], best[1]))
    return taken


def _shot_picture(slide, path: pathlib.Path, marks: list, x, y, w, h, alt: str) -> None:
    """写しを幅と高さに収めて置き、marks [(番号, [x, y, 幅, 高さ])]（写しの画素）に枠と番号を描く。画像には焼き込まない。"""
    with PILImage.open(path) as opened:
        image = opened.convert("RGB")
    scale = min(w / image.width, h / image.height)
    pw, ph = int(image.width * scale), int(image.height * scale)
    left = int(x + (w - pw) / 2)
    pic = slide.shapes.add_picture(str(path), left, int(y), pw, ph)
    pic.name = "画面の写し"
    pic._element.nvPicPr.cNvPr.set("descr", alt)   # 代替テキスト。指定しないと、写しのファイルの名前（内の番号）が出る
    pic.line.color.rgb = RGBColor(0x8A, 0x8F, 0x98)
    pic.line.width = Pt(0.75)
    frames = [(max(0, bx - 4), max(0, by - 3), min(image.width, bx + bw + 4), min(image.height, by + bh + 3)) for _, (bx, by, bw, bh) in marks]
    for (n, _), (x0, y0, x1, y1), (sx, sy) in zip(marks, frames, _mark_spots(image, frames, MARK_D / scale)):
        fr = slide.shapes.add_shape(MSO_SHAPE.RECTANGLE, int(left + x0 * scale), int(y + y0 * scale), int((x1 - x0) * scale), int((y1 - y0) * scale))
        fr.name = f"印の枠 {n}"
        fr.fill.background()
        fr.line.color.rgb = STEP_RED
        fr.line.width = Pt(1.75)
        fr.shadow.inherit = False
        dot = slide.shapes.add_shape(MSO_SHAPE.OVAL, int(left + sx * scale), int(y + sy * scale), MARK_D, MARK_D)
        dot.name = f"印 {n}"
        dot.fill.solid()
        dot.fill.fore_color.rgb = STEP_RED
        dot.line.color.rgb = RGBColor(0xFF, 0xFF, 0xFF)
        dot.line.width = Pt(1)
        dot.shadow.inherit = False
        tf = dot.text_frame
        tf.margin_left = tf.margin_right = tf.margin_top = tf.margin_bottom = 0
        tf.word_wrap = False
        tf.vertical_anchor = MSO_ANCHOR.MIDDLE
        p = tf.paragraphs[0]
        p.alignment = PP_ALIGN.CENTER
        r = p.add_run()
        r.text = str(n)
        _font(r, 11, True, RGBColor(0xFF, 0xFF, 0xFF))


def r_item_steps(deck, root, sec):
    """1 件の操作を番号つきの短い文で左に書き、右に画面の写しと印を置く（操作マニュアル DOC-O03）。
    写しは手順が指した物だけ（tools/manual_shots.py）。同じ写しを指す続きの手順は 1 枚にまとめ、写しの無い手順は、
    同じ画面なら前の写しの頁に続け、そうでなければ文だけの頁にする。"""
    import evidence_capture as EC
    import manual_shots as MS
    items = select_items(root, sec)
    shots, found = MS.resolve(root, items)
    deck.warns += [{"kind": "画面の写し", "text": msg} for _, _, _, msg in found]
    if old := MS.behind(root, items):
        deck.warns.append({"kind": "画面の写し", "text": f"撮り直した写しを原本の置き場へ写していない（{len(old)} 件: {'・'.join(old[:8])}）。{MS.KEEP}"})
    deck.shot_refs += MS.placed(items, shots)
    if shots:
        deck.warns.append({"kind": "画面の写しの大きさ", "text": MS.total(v["image"] for v in shots.values())})
    listed = load_yaml(root, EC.SCREEN_LIST) or {}
    screens = {str(x.get("id")): str(x.get("name") or "") for x in listed.get("items") or [] if isinstance(x, dict)}
    for it in items:
        rows = [(n, r if isinstance(r, dict) else {"do": str(r)}) for n, r in enumerate(it.get(sec["rows"]) or [], 1)]
        name = re.sub(r"\{(\w+)\}", lambda m_, it=it: fmt_cell(named(_get(it, m_[1]))), sec["title"])
        above = "\n".join(f"{a['label']}: {value_text(a['key'], _get(it, a['key'])) or fmt_cell(named(_get(it, a['key'])))}"
                          for a in sec.get("above") or [] if _get(it, a["key"]))
        groups: list = []   # [(写し | None, 画面の番号, [(番号, 手順)])]
        for n, r in rows:
            pic = shots.get((str(it.get("id") or ""), n))
            image, screen = pic and pic["image"], str(r.get("screen") or "")
            last = groups[-1] if groups else None
            if last and (last[0] == image if image else last[0] is None or (screen != "" and last[1] == screen)):
                last[2].append((n, r))
            else:
                groups.append((image, screen, [(n, r)]))
        top = BODY_TOP - Inches(0.05)
        bottom = NOTE_TOP - Inches(0.06) if sec.get("note") else STEP_BOTTOM
        # 題が長いときは、行う人と使う画面を題の横に置かず、1 枚目の文の上に置く
        beside = MARGIN + Pt(text_width_em(name + "（00/00）") * SIZES["title"]) < Inches(7.3)
        head_h = 0 if beside or not above else int(est_lines(above, STEP_W - Inches(0.08), SIZES["note"]) * Pt(SIZES["note"] * 1.3) + Pt(10))
        pages: list = []    # [(写し | None, [(番号, 手順)])]
        for image, _, mine in groups:
            room = bottom - top - (0 if pages else head_h)
            if image:
                pages += [(image, p) for p in _step_pages(mine, STEP_W, room - Inches(0.05), STEP_PT, 10)]
            else:
                pages += [(None, p) for p in _step_pages(mine, Inches(10.5), room - Inches(0.2), TALL_PT, 30)]
        for k, (image, mine) in enumerate(pages or [(None, [])], 1):
            title = name if len(pages) <= 1 else f"{name}（{k}/{len(pages)}）"
            s = deck.add("図・表", title, covers=sec.get("covers", []), note=sec.get("note"))
            down = 0
            if k == 1 and above:
                if beside:
                    textbox(s, Inches(7.4), Inches(0.3), W - Inches(7.9), Inches(0.66), above, pt=SIZES["note"], color=MUTED,
                            align=PP_ALIGN.RIGHT, anchor=MSO_ANCHOR.MIDDLE, name="行う人と画面")
                else:
                    textbox(s, STEP_X, top, STEP_W, head_h, above, pt=SIZES["note"], color=MUTED, name="行う人と画面")
                    down = head_h
            if not image:
                if mine:
                    _step_box(s, mine, STEP_X, top + down + Inches(0.2), Inches(10.5), bottom - top - down - Inches(0.2), TALL_PT, 30)
                continue
            _step_box(s, mine, STEP_X, top + down + Inches(0.05), STEP_W, bottom - top - down - Inches(0.05), STEP_PT, 10)
            at = STEP_X + STEP_W + STEP_GAP
            marks = [(n, box) for n, _ in mine for box in (shots.get((str(it.get("id") or ""), n)) or {}).get("marks", [])]
            nums = f"{mine[0][0]}" if len(mine) == 1 else f"{mine[0][0]}〜{mine[-1][0]}"
            screen = screens.get(str(mine[0][1].get("screen") or ""), "")
            _shot_picture(s, image, marks, at, top, int(W - at - STEP_RIGHT), bottom - top, f"{fmt_cell(screen) if screen else '操作'}の画面（手順 {nums}）")


def _get(it, key):
    if key == ".":
        return it.get("_", it) if isinstance(it, dict) else it
    if key.startswith("_") and isinstance(it, dict):
        return it.get(key)
    v = it
    for k in key.split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


def r_matrix(deck, root, sec):
    """会議体の出席: 行は役割（名前が主・ID は括弧）、列は会議体の名前。見出しに ID や番号だけを置かない。"""
    st = load_yaml(root, sec["source"]) or {}
    meets = st.get("meetings", [])
    people = sorted({a for m_ in meets for a in (m_.get("attendees") or []) if isinstance(a, str) and re.match(id_shapes.of("SH"), a)}, key=lambda x: int(x.split("-")[1]))
    roles = {x["id"]: x["role"] for x in st.get("items", [])}
    cols = ["役割 ＼ 会議体"] + [str(m_["name"]) for m_ in meets]
    rows = [[f"{roles.get(p_, p_)}（{p_}）"] + ["○" if p_ in (m_.get("attendees") or []) else "" for m_ in meets] for p_ in people]
    title = _msg(sec, f"会議体の出席: 会議体 {len(meets)} つに役割 {len(people)} が出る（○ = 出席）")
    paged_table(deck, title, cols, rows, [4.0] + [1.2] * len(meets), ["l"] + ["c"] * len(meets),
                covers_of=lambda ch: sec.get("covers", []), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))


def r_compare(deck, root, sec):
    a = load_yaml(root, sec["source"]) or {}
    for it in a.get("items", []):
        if it["id"] not in sec.get("ids", []):
            continue
        rows = [[choice_text(it), "採る（案）", str(it.get("reason", ""))]]
        for rj in it.get("rejected", []) or []:
            name, _, why = str(rj).partition(":")
            rows.append([name.strip(), "捨てる", why.strip()])
        name = f"「{it['label']}」を採り、" if it.get("label") else "案を 1 つ採り、"
        subj = it.get("layer") or it.get("label") or it["id"]
        title = _msg(sec, f"{subj}の方式: {name}{len(rows) - 1} 案を捨てる（案）")   # 名前（区画）が先。AR の ID は下の帯
        paged_table(deck, title, ["案", "判断", "理由"], rows, [4.4, 1.1, 6.5], ["l", "c", "l"],
                    detail=(f"{sec['detail']}・{it['id']}" if sec.get("detail") else it["id"]), note=sec.get("note"), source=sec.get("source_label"))


# ---------------------------------------------------------------- 業務全体図（HTML の diagrams.fig_business_overview と同じ組み立てと配置。tools/business_overview.py）
def _bo_width(text, pt) -> float:
    """1 行の字の幅（pt）。PowerPoint は LibreOffice より 1 割ほど広いので見込む。"""
    return text_width_em(text) * pt * 1.12


def _bo_items(m, g, x0, y0) -> list[dict]:
    """business_overview.layout の結果（単位 pt）→ 図形の一覧。箱は「全体:{key}」、線は「線:{a}→{b}」。"""
    import business_overview as BO
    fs = g["fs"]

    def X(v):
        return int(x0 + Pt(v))

    def Y(v):
        return int(y0 + Pt(v))

    def D(v):
        return int(Pt(v))

    def node(nid_, x, y, w, h, style, shape="rect", role="全体", **k):
        return {"type": "node", "id": nid_, "role": role, "x": X(x), "y": Y(y), "w": D(w), "h": D(h), "text": "", "style": style,
                "shape": shape, **k}

    def words(x, y, w, h, t, size, bold=False, align="left", color="ink"):
        h = max(h, size * 1.3 + 3)   # 枠の上下の余白（約 3pt）の分を足す。足りないと崩れの検査で「あふれる見込み」になる
        return {"type": "text", "x": X(x), "y": Y(y - 1), "w": D(w), "h": D(h), "text": t, "pt": size, "bold": bold, "align": align,
                "color": color, "name": "全体の字"}

    fx, fy, fw, fh = g["frame"]
    items = [node("frame", fx, fy, fw, fh, "system", role="全体の枠")]
    items.append(node("scope", *g["scope"], "scope", role="全体の範囲"))
    lx, ly, lw, lh = g["scope_label"]
    items.append(words(lx, ly + 2, lw + fs * 3, lh, "この案件の範囲", fs, True))
    tx, ty, tw, th = g["title"]
    items += icon_items("newsys", X(tx + 2), Y(ty + 3), D(fs + 3), "全体の印")
    items.append(words(tx + fs + 10, ty + 1, tw + fs * 2, fs * 1.8, m["system"], fs + 1, True))
    for b in g["boxes"]:
        x, y, w, h, kind, n = b["x"], b["y"], b["w"], b["h"], b["kind"], b["node"]
        if kind == "proc":
            items.append(node(b["key"], x, y, w, h, "tbd" if n.get("ghost") else "node_strong", "round", adj=[0.14]))
        elif kind == "org":
            items.append(node(b["key"], x, y, w, h, "actor"))
        else:
            items.append(node(b["key"], x, y, w, h, "system", "external"))
        yy = y + (h - BO._rows_height(b["rows"], fs)) / 2 + fs * 0.6
        for i, r in enumerate(b["rows"]):
            if r.get("big"):
                s_ = r["size"]
                items += icon_items(r["big"], X(x + w / 2 - s_ / 2), Y(yy - 1), D(s_), f"全体の印:{b['key']}")
                yy += s_ + fs * 0.2
                continue
            size = r["size"]
            iw = fs * 1.6 if r["icon"] else 0
            tw_ = max(_bo_width(t, size) for t in r["lines"]) + 7
            left = x + (w - tw_ - iw) / 2
            if r["icon"]:
                items += icon_items(r["icon"] if r["icon"] != "app" else "newsys", X(left), Y(yy + size * 0.18), D(size * 1.02),
                                    f"全体の印:{b['key']}:{i}")
            for t in r["lines"]:
                if r["icon"]:
                    items.append(words(left + iw - 2, yy, tw_ + 4, size * 1.3, t, size, r["bold"]))
                else:
                    items.append(words(x + 1, yy, w - 2, size * 1.3, t, size, r["bold"], "center"))
                yy += size * 1.3
            yy += fs * 0.2
    for r in g["routes"]:
        items.append({"type": "edge", "from": r["a"], "to": r["b"], "pts": [(X(a), Y(b_)) for a, b_ in r["pts"]],
                      "arrow": r["directed"], "dash": not r["stated"], "name": f"線:{r['a']}→{r['b']}"})
    for i, lb in enumerate(g["labels"]):
        ix = 0.0
        icon = BO.BY_GLYPH.get(lb["by"])
        if icon and not lb["mark"]:
            items += icon_items(icon, X(lb["x"] + 0.5), Y(lb["y"] + 2), D(fs - 2), f"全体の印:札{i}")
            ix = fs * 1.4
        for k, line in enumerate(lb["lines"]):
            ls = g["label_size"]
            items.append(words(lb["x"] + ix - 2, lb["y"] + ls * 1.25 * k, lb["w"] - ix + 6, ls * 1.3, line, ls))
    return items


def _bo_legend(m, x, y, w) -> tuple[list[dict], int]:
    import business_overview as BO
    entries = [(("round", "node_strong"), "業務", "shape"), (("rect", "system"), "作るシステム", "shape"),
               (("external", "system"), "外のシステム", "shape"), ("user_ext", "社外の組織・人", "icon"), ("user", "担当", "icon"),
               ("office", "拠点", "icon")]   # 範囲の枠は図の中の名札で示すので、凡例に重ねない
    if any(ln["stated"] and not ln["directed"] for ln in m["links"]):
        entries.append(("solid", "向き未記載", "rule"))
    if any(not ln["stated"] for ln in m["links"]):
        entries.append(("dash", "渡すもの未記載", "rule"))
    entries += [(BO.BY_GLYPH[k], BO.BY_NAME[k], "icon") for k in BO.BY_GLYPH if any(ln["by"] == k and ln["what"] for ln in m["links"])]
    return legend_items(entries, x, y, w, pt=MIN_PT, compact=True)


def _bo_layout(m, W_pt, H_pt, fs):
    """スライドの幅に合わせた配置（外の組織・システムの列と線の隙間を HTML より詰める）。隙間は広い方から試す（枚の高さを使う）。"""
    import business_overview as BO
    n = len(m["procs"])
    cols = [2] if n <= 4 else [3, 4] if n <= 9 else [4, 5]
    return BO.best_layout(m, W=W_pt, fs=fs, measure=_bo_width, cols_list=cols, max_h=H_pt, gaps=(6.0, 4.4, 3.4, 2.8, 2.2, 1.8),
                          ext_w=94, channel=58, gap_x=48)


def _bo_under(m, g) -> list[str]:
    """図と凡例の下に置く文（番号にした札・引けなかったつながり・描かない業務）。"""
    import business_overview as BO
    nm = BO.names(m)
    out = []
    if g["marks"]:
        out.append("番号の渡すもの: " + "／".join(f"{k} {v}" for k, v in g["marks"]))
    if g["missed"]:
        out.append("図に引けなかったつながり（表にはある）: " + "／".join(f"{nm.get(x['a'], x['a'])} → {nm.get(x['b'], x['b'])}" for x in g["missed"]))
    if m.get("excluded") and (m.get("page") or (1, 1))[0] == 1:
        out.append("全体図に描かない業務: " + "、".join(n for n, _ in m["excluded"]))
    return out


def _bo_under_h(m, g, W_pt) -> float:
    text = "　".join(_bo_under(m, g))
    return math.ceil(_bo_width(text, MIN_PT) / W_pt) * MIN_PT * 1.45 if text else 0.0


def _bo_fit(m, W_pt, H_pt):
    """図と下の文が高さに入る配置（引けない線と番号の札が少ない方、同じなら大きい字）。入らなければ None。
    引けない線は図の下の文に回すので、それだけでは分けない（全体図は 1 枚で書く）。"""
    best = None
    for fs in (12, 11, MIN_PT):
        for spare in (0, 1, 2):   # 下の文に使う行の分だけ、図の高さを詰めて組み直す
            g = _bo_layout(m, W_pt, H_pt - spare * MIN_PT * 1.45, fs)
            if g["H"] + _bo_under_h(m, g, W_pt) > H_pt:
                continue
            key = (len(g["missed"]), len(g["marks"]))
            if best is None or key < best[0]:
                best = (key, g)
            break
        if best and best[0] == (0, 0):
            break
    return best[1] if best else None


def r_business_overview(deck, root, sec):
    """業務全体図の枚。業務が多くて下限の字でも高さに入らないときだけ、業務を並び順に 2 枚、3 枚… に分ける
    （別の枚の業務は名前だけの破線の箱で残す）。担当・拠点・使うシステム・相手の表は付録に出す。
    原本に記載が無くて描けない・向きや中身を示せない項目は、枚の下の帯の「未確認」に出す（長ければ件数だけにして、全文は付録）。"""
    import business_overview as BO
    import diagrams as DG
    src = sec["source"]
    data = {k: load_yaml(root, v) or {} for k, v in (
        ("business-requirements", src["business"]),
        ("stakeholders", src.get("stakeholders", "docs/01-requirements/02-business/stakeholders.yaml")),
        ("functional-requirements", src.get("functional", "docs/01-requirements/03-system/functional-requirements.yaml")),
        ("architecture", src.get("architecture", "docs/01-requirements/03-system/architecture.yaml")))}
    DG.set_people(data)
    m = BO.model(data, DG.flow_model)
    if not m or not m["procs"]:
        missing_source_slide(deck, sec, sec_sources(sec))
        return
    title = _msg(sec, f"業務全体図: {m['system'] + 'の ' if m['named'] else ''}{count_of(len(m['procs']), '業務')}と、社内外のやり取り")
    W_pt = (W - 2 * MARGIN) / Pt(1)
    gaps = BO.gaps(m)
    full = "未確認: " * bool(gaps) + "　".join(head + (": " + "・".join(f"{n}（{i}）" if i else n for n, i in items) if items else "") for _, head, items in gaps)
    half = (W - 2 * MARGIN - Inches(0.3)) // 2 - Inches(0.08)   # 下の帯の半分（詳細と並ぶ幅）に 2 行まで
    long = bool(full) and est_lines(full, half, SIZES["note"], "") > 2
    note = "未確認: " + "　".join(head + (f" {len(items)} 件" if items else "") for _, head, items in gaps) + "（内容は付録）" if long else full
    legend_h = _bo_legend(m, MARGIN, BODY_TOP, W - 2 * MARGIN)[1]
    H_pt = (FIG_BOTTOM - BODY_TOP - legend_h - Inches(0.04)) / Pt(1)
    g = _bo_fit(m, W_pt, H_pt)
    pages = [(m, g)] if g else []
    k = 2
    while not pages:
        parts = BO.split_pages(m, k)
        fits = [(p, _bo_fit(p, W_pt, H_pt)) for p in parts]
        if all(f for _, f in fits):
            pages = fits
        elif len(parts) >= len(m["procs"]):   # 業務 1 つずつでも入らないときは、はみ出しを崩れの検査で拾う
            pages = [(p, f or _bo_layout(p, W_pt, H_pt, MIN_PT)) for p, f in fits]
        k += 1
    for i, (pm_, g_) in enumerate(pages):
        s = deck.add("図・表", title + (f"（{i + 1}/{len(pages)}）" if len(pages) > 1 else ""), covers=sec.get("covers"),
                     detail=sec.get("detail"), source=sec.get("source_label"), note=(note or None) if i == 0 else None)
        items = _bo_items(pm_, g_, MARGIN, BODY_TOP)
        ly = BODY_TOP + int(Pt(g_["H"])) + Inches(0.04)
        leg, lh_ = _bo_legend(pm_, MARGIN, ly, W - 2 * MARGIN)
        text = "　".join(_bo_under(pm_, g_))
        if text:
            leg.append({"type": "text", "x": MARGIN, "y": ly + lh_, "w": W - 2 * MARGIN, "h": int(Pt(_bo_under_h(pm_, g_, W_pt))),
                        "text": text, "pt": MIN_PT})
        draw_layout(s, items + leg)
    if long:
        deck.appendix.append(("業務全体図で原本に記載が無い項目", ["内容"],
                              [[head + (": " + "・".join(f"{n}（{i}）" if i else n for n, i in items) if items else "")] for _, head, items in gaps],
                              [12.2], ["l"]))
    deck.appendix.append(("業務ごとの担当・拠点・使うシステム・やり取り（← は受け取る、→ は渡す）",
                          ["業務", "担当", "拠点", "使うシステム", "やり取りの相手と渡すもの"],
                          [[r["name"], "・".join(r["actors"]) or ("システム処理" if r["systems"] else "—"), "・".join(r["places"]) or "—", "・".join(r["systems"]) or "—",
                            "／".join(r["exchanges"]) or "—"] for r in BO.table_rows(m)],
                          [1.8, 2.2, 1.6, 2.2, 4.6], ["l", "l", "l", "l", "l"]))


def r_flow(deck, root, sec):
    b = load_yaml(root, sec["source"]["business"]) or {}
    st = load_yaml(root, sec["source"].get("stakeholders", "docs/01-requirements/02-business/stakeholders.yaml")) or {}
    shs = {x["id"]: x for x in st.get("items", [])}
    lane_rules = [(l["name"], l["match"], l.get("actor"), l.get("type")) for l in sec.get("lanes", [])]
    rf = load_yaml(root, sec["source"].get("rfp", "docs/01-requirements/00-input/rfp-items.yaml")) or {}
    rfp = {str(x.get("id")): x for x in rf.get("items", []) if isinstance(x, dict)}
    ar_ = load_yaml(root, sec["source"].get("architecture", "docs/01-requirements/03-system/architecture.yaml")) or {}
    ars = {str(x.get("id")): x for x in ar_.get("items", []) if isinstance(x, dict)}
    procs = [bp for bp in b.get("processes", []) if not sec.get("ids") or bp["id"] in sec["ids"]]
    if sec.get("overview", True) and procs:
        deck.sub("業務の全体の流れ")
        draw_overview(deck, procs, shs, ars, _msg({}, f"業務の全体の流れ: {count_of(len(procs), '業務')}と、業務の間のつながり"), sec.get("detail"), lane_rules, rfp,
                      sec.get("covers"), sec.get("source_label"))
    for bp in procs:
        lanes, nodes, edges, notes = parse_flow(bp, shs, ars, lane_rules, rfp)
        steps = [n for n in nodes if n["kind"] not in ("start", "end")]
        tbd_n = sum(n["tbd"] for n in steps)
        n_dec = sum(n["kind"] == "decision" for n in steps)
        title = _msg(sec, f"{bp['name']}: 手順 {len(steps)}・担当 {len(lanes)}・分岐 {n_dec}" + (f"、うち {tbd_n} が未決" if tbd_n else ""))   # 名前が先。業務の ID は下の帯
        deck.sub(bp["name"])
        draw_flow(deck, bp, shs, ars, title, (sec.get("detail") or "") + f"・{bp['id']}", lane_rules, sec.get("covers"), sec.get("source_label"), sec.get("note"), rfp)
        deck.appendix.append((f"{bp['name']}の手順（原文）", ["#", "担当", "手段", "手順（原文）"],
                              [[str(n["num"]), n["lane"]["role"], MEANS.get(n.get("means"), n.get("means") or "—"), n["text"]] for n in steps],
                              [0.5, 2.2, 1.2, 8.1], ["r", "l", "l", "l"]))


def day_rate_of(e: dict):
    """見積の原本の 1 人日の単価（円）。method.day_rate、無ければ単金（rates）が 1 つの単価にそろうときだけその日割り。決まらなければ None。"""
    v = EST.day_rate(e)
    return round(v) if v is not None else None


def r_money(deck, root, sec):
    """PJ 計画書の見積（客先向け）: 開発の金額は工程ごとの合計だけ。人日・単金・作業日数は出さない（人日と金額が並ぶと単金が割り出せる）。
    内訳と根拠は社内用の見積内訳（type: estimate_internal）。オーナー指摘 2026-12-20・決定 96"""
    e = load_yaml(root, sec["source"]["estimate"]) or {}
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    meth = e.get("method") or {}
    phases = [r for r in EST.plan_by_phase(e, pl) if r["days"] or r["tbd"]]
    price = EST.day_rate(e)
    rows = [(r["name"], r["amount"] if price else None, r["tbd"]) for r in phases]
    tot = sum(a or 0 for _, a, _ in rows)
    tbd = sum(t for _, _, t in rows)
    tax = EST.tax_rate(e)
    title = _msg(sec, (f"見積: 開発の金額は {EST.sen_yen(tot, '税抜')}" + (f"。金額が未定の作業 {tbd} 件は含まない" if tbd else ""))
                 if price else f"見積: 開発の金額はまだ決まっていない（工程 {len(rows)} つ）")
    data, emph, strong = money_rows(rows, tax)
    exact = money_note(rows, tax) if price else None
    note = "・".join(x for x in (sec.get("note"), exact) if x) or None
    tot_w = sum(MONEY_W)

    def need_of(pt_):
        return HEAD_H + sum(row_height(r, [int((W - 2 * MARGIN) * k / tot_w) for k in MONEY_W], pt_) for r in data) * ROW_SCALE
    # 合計と同じ枚に置きたいので、1 枚に入らなければ先に字を下限（MIN_PT）まで下げてみる。それでも入らなければ行で枚を分ける
    pt = next((p_ for p_ in range(int(SIZES["table"]), MIN_PT - 1, -1) if BODY_TOP + need_of(p_) <= TABLE_ROOM), None)
    if pt is not None:
        need = need_of(pt)
        s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=note, source=sec.get("source_label"))
        # 「仮」の札は表の上の隙間に置く（冒頭の文と重ねない）。隙間を取ると表が下の帯に届くときは、札を題の下の帯に置いて表を上げる
        gap = Inches(0.3) if BODY_TOP + Inches(0.3) + need <= TABLE_ROOM else 0
        table(s, MARGIN, BODY_TOP + gap, W - 2 * MARGIN, money_cols(data), data, MONEY_W, MONEY_A, pt=pt, emph=emph, strong_rows=strong)
    else:   # 工程が多くて 1 枚に入らない: ほかの長い表と同じく字を下げるか行で枚を分ける（見出しを繰り返し、合計の行は最後の枚）
        gap = 0
        s = paged_table(deck, title, MONEY_COLS, data, MONEY_W, MONEY_A, covers_of=lambda _c: sec.get("covers") or [], detail=sec.get("detail"), note=sec.get("note"),
                        source=sec.get("source_label"), strong_last=True, cols_of=money_cols,   # 注は、税込の行がある枚にだけ
                        note_of=lambda c: note if any(r[0] == TAXED_ROW for r in c) else sec.get("note"))[0]
    if meth.get("status"):
        draft_tag(s, (BODY_TOP + Inches(0.02)) if gap else TITLE_TOP + TITLE_H + Inches(0.14))
    if price and rows:
        big = max(rows, key=lambda r: r[1] or 0)
        s2 = deck.add("図・表", f"工程ごとの開発の金額: 最も大きいのは「{big[0]}」の {EST.sen_yen(big[1] or 0)}",
                      detail=sec.get("detail"), source=f"{sec.get('source_label')}（単位: 千円・税抜）")
        draw_layout(s2, layout_bars([(n, EST.thousand(a or 0), t) for n, a, t in rows], MARGIN, BODY_TOP + Inches(0.1), W - 2 * MARGIN,
                                    BODY_BOTTOM - BODY_TOP - Inches(0.2), unit="（千円）"))
    pre = [str(x) for x in meth.get("common_assumptions", []) or []]
    inc = [x for x in pre if not re.search(r"含めない|含まない", x)]
    exc = [x for x in pre if re.search(r"含めない|含まない", x)]
    sizes = [(str(r.get("unit")), EST._held(r)) for r in EST.size_rows(e)]
    lead_ = "・".join(f"{u} {EST.d1(v)}" for u, v in sizes if v is not None)
    if lead_:   # 何画面・何機能分の見積か（承認の後に増えた分の扱いと対で）
        sb = e.get("scope_basis") if isinstance(e.get("scope_basis"), dict) else {}
        inc = [f"この見積は、{lead_} の規模を前提とする。"] + ([str(sb["change_note"])] if sb.get("change_note") else []) + inc
    at = meth.get("assumed_total") or {}
    if at.get("note"):   # 見積の合計の範囲（人日は出さない）
        inc.append(f"見積の合計の範囲: {str(at['note']).rstrip('。')}。")
    s3 = deck.add("2 段", f"見積の前提 {len(inc)} 件と、含めないもの {len(exc)} 件", detail=sec.get("detail"), source=sec.get("source_label"))
    phs = [p for p in s3.placeholders if p.placeholder_format.idx != 0]
    for ph, head, items in ((phs[0], "前提", inc), (phs[1], "含めないもの（除外）", exc)):
        below_lead(ph)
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
            r.text = LB.end_maru(x)
            _font(r, 12)
    # 開発の金額だけでなく、クラウド利用料などのランニングの費用と総額（TCO）も出す
    r_costs(deck, root, dict(sec, dev_total=tot if price else None))


# ---------------------------------------------------------------- ランニングの費用と総額（TCO）
COST_CATS = ["初期費用", "クラウド利用料", "SaaS・ライセンス", "保守・運用", "回線・通信"]
ENVS = ["本番", "検証", "開発", "PoC"]
COST_COLS = ["分類", "項目", "環境", "単価", "数量・単位", "月額（千円）", "年額（千円）", "注"]   # 単価の単位は列名に足す（cost_cols）
COST_W = [2.3, 2.8, 0.8, 1.5, 1.5, 1.3, 1.5, 0.5]
COST_A = ["l", "l", "c", "r", "r", "r", "r", "c"]


def _num(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def _price(c, unit):
    """単価の升（EST.cost_cell）。数のままの升は、3 桁で区切り、小数の後ろの 0 を落とす。"""
    v = EST.cost_cell(c, "unit_price", unit)
    if not _num(v):
        return fmt_cell(v)
    return f"{v:,.4f}".rstrip("0").rstrip(".") if v != int(v) else f"{int(v):,}"


def cost_cols(costs) -> list[str]:
    """ランニングの費用の表の列名。単価の升の全部が同じ単位なら、列名に書く。"""
    unit = EST.column_unit([c for c in costs if c.get("kind") in ("月額", "年額")], "unit_price")
    return [f"{h}（{unit}）" if unit and h == "単価" else h for h in COST_COLS]


def cost_table(costs, assumptions):
    """ランニングの費用の表。返す: (行, 太字の行, 下線の升, 注の一覧, 未計上の数)。分類ごとに小計、最後に月額・年額の合計と税。"""
    fx = assumptions.get("fx") or {}
    tax = assumptions.get("tax_rate", 0.10)
    run = [c for c in costs if c.get("kind") in ("月額", "年額")]
    cats = [k for k in COST_CATS if any(c.get("category") == k for c in run)] + sorted({c.get("category", "—") for c in run} - set(COST_CATS))
    rows, strong, emph, notes, tbd_n = [], [], set(), [], 0
    unit = EST.column_unit(run, "unit_price")
    tm = ty = 0.0
    for cat in cats:
        sm = sy = 0.0
        for j, c in enumerate(sorted([c for c in run if c.get("category") == cat], key=lambda c: (ENVS.index(c["env"]) if c.get("env") in ENVS else 9, c.get("id", "")))):
            a = EST.cost_yen(c, fx)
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
            rows.append([cat if j == 0 else "", c.get("item", ""), c.get("env", "—"), _price(c, unit),
                         (f"{fmt_cell(qty)} {c.get('unit', '')}".strip() if qty is not None else (c.get("unit") or "—")),
                         EST.sen(m) if m is not None else ("—" if a is not None else "TBD"),
                         EST.sen(y) if y is not None else "TBD", str(len(notes))])
            if a is None:
                emph |= {(len(rows) - 1, 5), (len(rows) - 1, 6)}
        rows.append([f"小計: {cat}", "", "", "", "", EST.sen(sm), EST.sen(sy), ""])
        strong.append(len(rows) - 1)
        tm += sm
        ty += sy
    for lab, m, y in (("合計（税抜・TBD は除く）", tm, ty), (f"消費税（{int(tax * 100)}%）", tm * tax, ty * tax), ("合計（税込）", tm * (1 + tax), ty * (1 + tax))):
        rows.append([lab, "", "", "", "", EST.sen(m), EST.sen(y), ""])
        strong.append(len(rows) - 1)
    return rows, strong, emph, notes, tbd_n, ty


def cost_note(costs, assumptions) -> str | None:
    """ランニングの費用の表の、消費税と税込で切り捨てる円を残す注（月額・年額の順）。"""
    tax = assumptions.get("tax_rate", 0.10)
    run = [(c["kind"], EST.cost_yen(c, assumptions.get("fx") or {})) for c in costs if c.get("kind") in ("月額", "年額")]
    tm = sum(a for k, a in run if k == "月額" and a is not None)
    ty = sum(a * 12 if k == "月額" else a for k, a in run if a is not None)
    lost = [f"{lab} {round(t * (1 + tax)):,} 円（消費税 {round(t * tax):,} 円）" for lab, t in (("月額", tm), ("年額", ty))
            if EST.cut(t * tax) or EST.cut(t * (1 + tax))]
    return f"{EST.CUT_NOTE}税込の正確な額は " + "・".join(lost) if lost else None


def tco_rows(costs, assumptions, dev_total=None):
    """総額（TCO）: 区分 × 年。返す: (見出し, 行, 太字の行, 下線の升, 棒の系列 [(名前, [年ごとの額])])。"""
    fx = assumptions.get("fx") or {}
    years = int(assumptions.get("years") or 5)
    start = int(assumptions.get("running_from_year") or 1)
    init = [EST.cost_yen(c, fx) for c in costs if c.get("kind") == "初期"]
    init_sum = sum(a for a in init if a is not None)
    _, _, _, _, _, run_y = cost_table(costs, assumptions)
    dev = dev_total if _num(dev_total) else assumptions.get("dev_total")
    series = [("初期費用", [init_sum if y == 1 else 0 for y in range(1, years + 1)]),
              ("開発費", [float(dev) if (_num(dev) and y == 1) else 0 for y in range(1, years + 1)]),
              ("ランニング", [run_y if y >= start else 0 for y in range(1, years + 1)])]
    cols = ["区分"] + [f"{y} 年目" for y in range(1, years + 1)] + [f"{years} 年の合計"]   # 単位は表の右上に 1 回（TCO_UNIT）
    rows, emph = [], set()
    for i, (name, vals) in enumerate(series):
        unknown = (name == "開発費" and not _num(dev)) or (name == "初期費用" and None in init)
        cells = [EST.sen(v) if v else "—" for v in vals]
        if name == "開発費" and not _num(dev):
            cells[0] = "TBD（単価未定）"
            emph.add((i, 1))
        rows.append([name + ("（一部 TBD）" if unknown and name != "開発費" else "")] + cells + [EST.sen(sum(vals)) + ("＋TBD" if unknown else "")])
    tot = [sum(s[1][k] for s in series) for k in range(years)]
    rows.append(["合計"] + [EST.sen(v) for v in tot] + [EST.sen(sum(tot))])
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
    bw = int(slot * 0.28)   # 棒の右に円の額（9 桁）が入る幅を空ける
    items = []
    for k in range(n):
        bx = x + k * slot + Inches(0.3)
        base = y + leg_h + lab_h + area
        for j, (name, vals) in enumerate(series):
            v = vals[k]
            if not v:
                continue
            hh = max(int(area * v / mx), Inches(0.04))
            base -= hh
            items.append({"type": "node", "id": f"棒:{k + 1}年目:{name}", "role": "棒", "x": bx, "y": base, "w": bw, "h": hh, "text": "", "style": styles[j]})
            # 区分の額の札: 幅は文字から測る。棒の右に 1 行で入ればそこ、入らなければ棒の中に 2 行（区分の名前と額）、それも無理なら出さない（表にある）
            one = f"{name} {EST.sen_yen(v)}"
            two = [name, EST.sen_yen(v)]
            side_w = min(slot - bw - Inches(0.1), x + w - (bx + bw + Inches(0.04)))   # 右端の年は枠の端まで
            if hh >= Inches(0.26) and label_w(one, 10) + Inches(0.06) <= side_w:
                items.append({"type": "text", "x": bx + bw + Inches(0.04), "y": base + hh // 2 - Inches(0.13), "w": int(label_w(one, 10) + Inches(0.06)), "h": Inches(0.26),
                              "text": one, "pt": 10, "color": "muted", "valign": "middle"})
            elif hh >= Inches(0.44) and max(label_w(t_, 10) for t_ in two) <= side_w:   # 右に 2 行（label_w は余白を含む）
                items.append({"type": "text", "x": bx + bw + Inches(0.04), "y": base + hh // 2 - Inches(0.22), "w": int(min(max(label_w(t_, 10) for t_ in two) + Inches(0.06), side_w)),
                              "h": Inches(0.44), "text": "\n".join(two), "pt": 10, "color": "muted", "valign": "middle"})
            elif hh >= Inches(0.5) and max(label_w(t_, 10) for t_ in two) + Inches(0.08) <= bw:
                items.append({"type": "text", "x": bx, "y": base + hh // 2 - Inches(0.22), "w": bw, "h": Inches(0.44), "text": "\n".join(two), "pt": 10,
                              "color": "paper" if styles[j] == "bar" else "ink", "align": "center", "valign": "middle", "name": "棒の札"})
        items.append({"type": "text", "x": bx, "y": base - lab_h, "w": slot - Inches(0.3), "h": lab_h, "text": EST.sen_yen(tots[k]),
                      "pt": pt, "bold": True, "align": "left", "valign": "middle"})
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
    fx_note = (f"為替の前提: 1 USD = {fx.get('usd_jpy')} 円（{fx.get('date', '日付の記載が無い')}{('・' + fx['note']) if fx.get('note') else ''}）"
               if any(c.get("currency") == "USD" for c in costs) else None)
    if any(c.get("currency") == "USD" for c in costs) and not fx.get("usd_jpy"):
        fx_note = "未確認: 為替の前提の記載が無い（USD の行は円にできず TBD）"
    note = "・".join(x for x in (fx_note, "注の番号は次の「費用の根拠」の表") if x)
    exact = cost_note(costs, assumptions)
    title = f"ランニングの費用: 年 {EST.sen_yen(run_y, '税抜・仮')}。未計上 {tbd_n} 行"
    made = []
    ws = col_ws(W - 2 * MARGIN, COST_W)
    avail = (TABLE_ROOM - BODY_TOP - Inches(0.3) - HEAD_H) / ROW_SCALE
    chunks, at = [], 0
    for n_ in split_rows([row_height(r, ws, SIZES["table"]) for r in rows], avail):
        chunks.append(list(range(at, at + n_)))
        at += n_
    for k, idx in enumerate(chunks):
        t = title if len(chunks) == 1 else (f"{title}（{k + 1}/{len(chunks)}）" if k == 0 else f"{title}（続き {k + 1}/{len(chunks)}）")
        taxed = exact if any(rows[i][0] == TAXED_ROW for i in idx) else None
        s = deck.add("図・表", t, covers=covers, detail=detail, note="・".join(x for x in (note, taxed) if x), source=source)
        sub = [rows[i] for i in idx]
        table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, cost_cols(costs), sub, COST_W, COST_A,
              strong_rows=[idx.index(i) for i in strong if i in idx], emph={(idx.index(r), c) for r, c in emph if r in idx})
        if str(assumptions.get("status", "")) == "仮" or any(str(c.get("status")) == "仮" for c in costs):
            draft_tag(s, BODY_TOP + Inches(0.02))   # 表の上の隙間（0.3in）に置く。冒頭の文と重ねない
        made.append(s)
    paged_table(deck, "費用の根拠（注）: 料金表の URL・取得日・前提の利用量", ["注", "ID", "項目", "根拠"], notes, [0.6, 1.0, 2.6, 8.1], ["c", "l", "l", "l"],
                detail=detail, source=source)
    cols, trows, tstrong, temph, series = tco_rows(costs, assumptions, dev_total)
    years = len(series[0][1])
    tot = sum(sum(s[1]) for s in series)
    s = deck.add("図・表", f"総額（TCO）: {years} 年で {EST.sen_yen(tot, '税抜・仮。TBD の行は含まない')}",
                 covers=covers, detail=detail, note=fx_note, source=source)
    gs = table(s, MARGIN, BODY_TOP + Inches(0.3), W - 2 * MARGIN, cols, trows, [2.6] + [1.3] * years + [1.7], ["l"] + ["r"] * (years + 1),
               strong_rows=tstrong, emph=temph)
    unit_tag(s, draft_tag(s, BODY_TOP + Inches(0.02)), TCO_UNIT)
    y0 = BODY_TOP + Inches(0.3) + int(sum(r.height for r in gs.table.rows) * ROW_SCALE) + Inches(0.2)
    draw_layout(s, layout_stack(series, MARGIN, y0, W - 2 * MARGIN, FIG_BOTTOM - y0))
    return made


def r_costs(deck, root, sec):
    e = load_yaml(root, sec["source"]["estimate"]) or {}
    costs = e.get("costs") or []
    if not costs:
        s = deck.add("本文", "ランニングの費用: クラウド利用料などの費用が原本に無い", covers=sec.get("covers"), detail=sec.get("detail"),
                     source=sec.get("source_label"), note="見積に費用（初期・月額）と前提を足すと、費用の表と総額（TCO）の表・棒を出す")
        body_text(s, ["クラウド利用料（例: AWS の ECS・RDS・S3・データ転送）・SaaS とライセンス・保守と運用・回線と通信が、原本に書かれていない",
                      "環境（本番・検証・開発・PoC）ごとに、単価・数量・単位・根拠（料金表の URL と取得日・前提の利用量）を書く",
                      "総額（TCO）は 初期費用・開発費・ランニング × 年数（既定 5 年）で出す。為替の前提（率と日付）も書く"])
        return
    costs = EST.mask_costs(costs)   # 人の作業の費用（保守など）は単価と数量を出さない（単価が単金になる）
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
    """箇条書き。lines（対応表に書いた文）か source + path（原本の文の一覧。key で辞書の欄を読む）。"""
    lines = list(sec.get("lines", []))
    if sec.get("source"):
        items = select_items(root, sec)
        lines += [fmt_cell(_get(it, sec.get("key", "."))) for it in items]
    title = _fill_title(sec["title"], [[x] for x in lines], len(lines))
    if not lines:
        lines = [sec.get("empty", "原本に書かれていない")]
    s = deck.add("本文", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    body_text(s, lines, pt=sec.get("pt", SIZES["body"]))


def r_appendix(deck, root, sec):
    """付録: 本編の図・表で受け持たなかった詳細の表をまとめて出す（記載事項の網羅はここでも受け持てる）。"""
    deck.chapter_slide(sec.get("title", "付録: 詳細の表"), sec.get("lead", "本編の図・表の元になった詳細。原本の ID で文書と突き合わせる"))
    for entry in deck.appendix:
        title, cols, rows, widths, align = entry[:5]
        cov = entry[5] if len(entry) > 5 else None
        deck.section(re.sub(r"[:：].*$", "", title) if len(title) > 24 else title)
        emph_of = lambda ch: {(ri, cj) for ri, r in enumerate(ch) for cj, v in enumerate(r) if isinstance(v, str) and v.startswith("TBD")}
        paged_table(deck, "付録: " + title, cols, rows, widths, align, covers_of=cov, emph_of=emph_of)
    deck.appendix = []


TYPE_LABEL = {"business_overview": "業務全体図", "org": "体制図", "arch": "アーキテクチャ全体図", "table": "表", "matrix": "会議体の表", "compare": "比較表", "flow": "業務フロー",
              "money": "見積・費用", "nfr_grade": "非機能要求グレード", "bullets": "本文", "master_schedule": "大日程", "tally": "件数の表",
              "gates": "里程標とフェーズゲート", "wbs": "WBS", "points": "要点", "screens": "画面と使う人の表", "states": "状態の遷移", "manage": "PJ の運営", "item_tables": "1 件ごとの表"}


def group_mappings(mapping_path, file: str, group) -> list:
    """同じフォルダの対応表のうち、同じ記載事項の一覧を同じ group で持つもの。返す: [(文書 ID, 対応表, 一覧の指定)]。"""
    if not group or not mapping_path:
        return []
    out = []
    mp = pathlib.Path(mapping_path)
    for op in sorted(mp.parent.glob("*.yaml")):
        if op.resolve() == mp.resolve():
            continue
        try:
            om = yaml.safe_load(op.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        if not (isinstance(om, dict) and om.get("document") and om.get("slides")):
            continue
        sp = next((c for c in om.get("checklists", []) if c["file"] == file and c.get("group") == group), None)
        if sp:
            out.append((om["document"]["id"], om, sp))
    return out


def _sec_label(x) -> str:
    t = str(x.get("title") or "")
    return x.get("label") or (re.split(r"[:：]", t)[0] if re.search(r"[:：]", t) else None) \
        or (t if t and "{" not in t else TYPE_LABEL.get(x["type"], x["type"]))


def guide_places(m: dict, sec: dict, mapping_path=None) -> dict:
    """ガイドの文書 ID → 置き場所の文字。スライドで受け持つもの（他の枚の covers）を先に、残りを places から。
    一覧の指定に group があれば、同じ group の他の文書のスライドの枚も「DOC-… の「…」の枚」として出す。"""
    prefix = sec.get("prefix", "GUIDE:")
    out = {}
    spec = next((c for c in m.get("checklists", []) if c["file"] == sec.get("checklist")), {})
    srcs = [(None, m)] + [(did, om) for did, om, _ in group_mappings(mapping_path, sec.get("checklist"), spec.get("group"))]
    for did_, mm in srcs:
        for x in mm.get("slides", []):
            for c in x.get("covers", []) or []:
                if c.startswith(prefix):
                    did = c[len(prefix):].split("-")[0].rstrip("*")
                    where = "この資料の" if did_ is None else f"{did_} のスライドの"
                    out.setdefault(did, f"{where}「{_sec_label(x)}」の枚" + (f"・詳細 {x['detail']}" if x.get("detail") else ""))
    for did, v in (sec.get("places") or {}).items():
        v = v if isinstance(v, dict) else {"place": v}
        if did not in out and v.get("place"):
            out[did] = v["place"]   # part: false（専用の部が無い）は対応表を直す側の覚え書きで、文書には出さない
    return out


def guide_covers(m: dict, sec: dict) -> list:
    prefix = sec.get("prefix", "GUIDE:")
    return [p for did in guide_places(m, sec) for p in (f"{prefix}{did}", f"{prefix}{did}-*")]


def r_guide_map(deck, root, sec):
    """付録: 要件定義ガイドの各文書の主な記載項目を、どこに書くか（この資料の枚か詳細の文書の部か）の表で示す。
    置き場所の無い文書は「未定」と出し、網羅の検査で残りとして数える。"""
    m = deck.mapping or {}
    cl = load_checklist(sec["checklist"])
    places = guide_places(m, sec, getattr(deck, "mapping_path", None))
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


# ---------------------------------------------------------------- 集計の表（件数のマトリクス）
def _sort_items(items, rule):
    if rule.get("by") == "len":
        return sorted(items, key=lambda it: len(_get(it, rule["key"]) or []), reverse=bool(rule.get("desc", True)))
    return items


def _fit_rows(rows, ws, y):
    out = []
    for r in rows:
        if y + int(sum(row_height(x, ws, SIZES["table"]) for x in out + [r]) * ROW_SCALE) + HEAD_H > TABLE_ROOM:
            break
        out.append(r)
    return out


# 件数の表で、対応表に row_label・col_label が無いときの呼び名（原本の項目名は人が読む面に出さない）
KEY_JA = {"stage": "段階", "kind": "種類", "impact": "影響", "likelihood": "起こりやすさ", "handling": "扱い", "status": "状態",
          "influence": "影響度", "interest": "関心度", "entity": "データ", "ops": "操作", "_tbd": "TBD の有無", "priority": "優先度", "owner": "担当"}


def r_tally(deck, root, sec):
    """件数の表: rows の値 × cols の値の件数（計つき）。then があれば、下に上位の行の表を出す（入るだけ）。"""
    items = select_items(root, sec)
    rk, ck = sec["rows"], sec["cols"]
    rl, cl = sec.get("row_label") or KEY_JA.get(rk, "行の項目"), sec.get("col_label") or KEY_JA.get(ck, "列の項目")

    def vals(key, order):
        seen = list(dict.fromkeys(fmt_cell(_get(it, key)) for it in items))
        order = [str(x) for x in (order or [])]
        return [v for v in order if v in seen] + [v for v in seen if v not in order]
    rv, cv = vals(rk, sec.get("row_order")), vals(ck, sec.get("col_order"))
    if items and (rv == ["—"] or cv == ["—"]):   # 集計する欄が原本に無い。空の表を出さず、無い欄を書く
        lack = [lb for v, lb in ((rv, rl), (cv, cl)) if v == ["—"]]
        s = deck.add("本文", f"{sec.get('label') or '件数の表'}: {'・'.join(lack)} がまだ無い", covers=sec.get("covers"),
                     detail=sec.get("detail"), source=sec.get("source_label"))
        body_text(s, [f"{yaml_word(sec['source'])}の {len(items)} 件に {'・'.join(lack)} が無いため、件数の表を作れない",
                      f"書き足すと、{rl} × {cl} の件数の表を出す"])
        return
    cnt = {}
    for it in items:
        k = (fmt_cell(_get(it, rk)), fmt_cell(_get(it, ck)))
        cnt[k] = cnt.get(k, 0) + 1
    rows = [[r] + [str(cnt.get((r, c), "")) or "" for c in cv] + [str(sum(cnt.get((r, c), 0) for c in cv))] for r in rv]
    rows.append(["計"] + [str(sum(cnt.get((r, c), 0) for r in rv)) for c in cv] + [str(len(items))])
    title = _fill_title(len_fill(root, sec, sec["title"]), rows, len(items), items)
    s = deck.add("図・表", title, covers=sec.get("covers"), detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
    widths = [sec.get("corner_width", 2.6)] + [1.3] * len(cv) + [1.0]
    tw = min(W - 2 * MARGIN, int(Inches(sum(widths) * 0.85)))
    gs = table(s, MARGIN, BODY_TOP, tw, [sec.get("corner", f"{rl} ＼ {cl}")] + cv + ["計"], rows, widths, ["l"] + ["c"] * (len(cv) + 1),
               strong_rows=[len(rows) - 1])
    y = BODY_TOP + int(sum(r.height for r in gs.table.rows) * ROW_SCALE) + Inches(0.25)
    th = sec.get("then")
    if th:
        sub = dict(sec, **th)
        its = select_items(root, sub)
        for rule in th.get("sort") or []:
            its = _sort_items(its, rule)
        cols = th["columns"]
        ws = col_ws(W - 2 * MARGIN, [c.get("width", 1) for c in cols])
        trs = [[fmt_cell(_get(it, c["key"]) if c["key"] in ("id", ".") or c.get("raw") else named(_get(it, c["key"])), c.get("kind"))
                if c.get("by") != "len" else str(len(_get(it, c["key"]) or [])) for c in cols]
               for it in its]
        lab_h = text_h(th["title"], W - 2 * MARGIN, SIZES["body"], pad=Inches(0.04))
        fit = _fit_rows(trs[: th.get("limit", len(trs))], ws, y + lab_h)
        if fit:
            textbox(s, MARGIN, y, W - 2 * MARGIN, lab_h, _fill_title(th["title"], fit, len(trs), its), pt=SIZES["body"], bold=True, color=AI)
            table(s, MARGIN, y + lab_h, W - 2 * MARGIN, [c["label"] for c in cols], fit, [c.get("width", 1) for c in cols],
                  [c.get("align", "l") for c in cols])


# ---------------------------------------------------------------- 里程標とフェーズゲート
def _gate_meeting(pl, wbs):
    for m in pl.get("meetings") or []:
        if f"（{wbs}）" in str(m.get("decides_here", "")):
            return str(m.get("name"))
    return "—"


def r_gates(deck, root, sec):
    """里程標（plan.yaml の milestones・dates）とフェーズゲート（schedule の gate を持つ行）を 1 つの表に。フェーズゲートを決める会議体は meetings の decides_here から。"""
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    rows = []
    for d in list(pl.get("milestones") or []) + list(pl.get("dates") or []):
        if not isinstance(d, dict):
            continue
        raw = [*(d.get("source") or []), *([d["inquiry"]] if d.get("inquiry") else []), *([d["question"]] if d.get("question") else [])]
        ref = ref_text(deck, raw) or fmt_cell(raw)   # 根拠は文書の名前と節・番号
        rows.append(["里程標", fmt_cell(d.get("date")), str(d.get("name") or d.get("what") or ""), "—", ref])
    for r in pl.get("schedule") or []:
        if r.get("gate"):
            g = GATE_RE.search(str(r.get("task", "")))
            name = g[1].strip() if g else re.sub(r"（.*", "", str(r.get("task", "")))
            when = fmt_cell(r.get("end")) if r.get("end") else "—"
            raw = [*(r.get("inquiry") or []), *(r.get("question") or [])]
            rows.append(["フェーズゲート", when, f"WBS {r['wbs']} {name}", f"{r['gate']}・{_gate_meeting(pl, r['wbs'])}",
                         ref_text(deck, raw) or fmt_cell(raw)])
    n_ms = sum(1 for r in rows if r[0] == "里程標")
    known = sum(1 for r in rows if _ym(r[1]) is not None)
    title = _msg(sec, f"里程標 {n_ms}・フェーズゲート {len(rows) - n_ms}。月が決まっているのは {known}" + (f"、残り {len(rows) - known} は TBD" if len(rows) > known else ""))
    paged_table(deck, title, ["種類", "時期", "名前", "承認・決める会議体", "根拠・問合せ"], rows, [1.0, 1.9, 3.9, 2.9, 2.3],
                ["c", "l", "l", "l", "l"], covers_of=lambda ch: sec.get("covers", []), detail=sec.get("detail"), note=sec.get("note"),
                source=sec.get("source_label"), emph_of=lambda ch: {(ri, 1) for ri, r in enumerate(ch) if "TBD" in r[1]})


# ---------------------------------------------------------------- WBS（上の階層の表と、作業のガント）
def r_wbs(deck, root, sec):
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    sched = pl.get("schedule") or []
    tops = [r for r in sched if "." not in str(r.get("wbs", ""))]
    kids = lambda k: [r for r in sched if str(r.get("wbs", "")).startswith(f"{k}.")]  # noqa: E731
    rows = []
    for t in tops:
        k = str(t["wbs"])
        ks = kids(k)
        gates = [f"{r['gate']}" for r in ks if r.get("gate")]
        rows.append([k, human(t.get("task", "")), fmt_cell(t.get("start")), fmt_cell(t.get("end")), fmt_cell(named(t.get("by"))), str(len(ks)), fmt_cell(gates)])
    tbd = sum(1 for r in rows if "TBD" in r[2] or "TBD" in r[3])
    title = _msg(sec, f"WBS: 一番上の作業 {len(rows)}（下の作業 {len(sched) - len(rows)}）" + (f"。{tbd} は開始か終了の月が TBD" if tbd else ""))
    paged_table(deck, title, ["WBS", "作業", "開始", "終了", "担当", "下の作業", "フェーズゲート"], rows, [0.6, 4.6, 1.6, 1.6, 1.6, 0.9, 1.1],
                ["c", "l", "l", "l", "l", "c", "l"], covers_of=lambda ch: sec.get("covers", []), detail=sec.get("detail"),
                note=sec.get("note"), source=sec.get("source_label"), emph_of=lambda ch: {(ri, cj) for ri, r in enumerate(ch) for cj in (2, 3) if "TBD" in r[cj]})
    if not sec.get("gantt", True) or not tops:
        return
    base = schedule_model(pl)
    top_span = dict(zip([str(t["wbs"]) for t in tops], phase_spans(base)))
    # 作業の行（2 つ目の階層）。月が分からない端は親のフェーズの範囲（大日程の置き方）に合わせる
    groups = []
    for t in tops:
        k = str(t["wbs"])
        ps, pe = top_span[k]
        ph, sp = [], []
        for r in [x for x in kids(k) if str(x["wbs"]).count(".") == 1]:
            s_, e_ = _ym(r.get("start")), _ym(r.get("end"))
            a = float(s_) if s_ is not None else (float(e_) if e_ is not None and e_ < ps else ps)
            b = float(e_ + 1) if e_ is not None else max(pe, a + 0.6)
            ph.append({"id": str(r["wbs"]), "name": human(r.get("task", "")), "s": s_, "e": e_, "s_tbd": s_ is None, "e_tbd": e_ is None,
                       "gate": str(r.get("gate") or ""), "status": str(r.get("status") or ""), "inquiry": None})
            sp.append((max(a, base["from"]), min(max(b, a + 0.6), base["to"] + 1)))
        groups.append((k, ph, sp))
    # 枚に分ける（グループごとにまとめ、1 枚に入らなければ割る）
    tp = SIZES["table"]
    need = lambda p_: max(Inches(0.38), int(row_height([f"{p_['id']} {p_['name']}", p_["gate"] or "—"], [int(Inches(3.3)), int(Inches(2.0))], tp) * ROW_SCALE))  # noqa: E731
    head = row_height(["2027 年"], [int(Inches(1))], tp) * (3 if base["to"] - base["from"] + 1 > 18 else 2)
    room = TABLE_ROOM - BODY_TOP - head
    pages, cur, used = [], [], 0
    for k, ph, sp in groups:
        gh = sum(need(p_) for p_ in ph)
        if cur and used + gh > room and gh <= room:   # まとまり（一番上の作業）が次の枚に丸ごと入るなら、途中で割らずに枚を替える
            pages.append(cur)
            cur, used = [], 0
        for p_, s_ in zip(ph, sp):
            h_ = need(p_)
            if cur and used + h_ > room:
                pages.append(cur)
                cur, used = [], 0
            cur.append((k, p_, s_))
            used += h_
    if cur:
        pages.append(cur)
    for i, pg in enumerate(pages):
        ks = list(dict.fromkeys(k for k, _, _ in pg))
        ph = [p_ for _, p_, _ in pg]
        m2 = dict(base, phases=ph, spans=[s_ for _, _, s_ in pg], milestones=[])
        nt = sum(1 for p_ in ph if p_["s_tbd"] or p_["e_tbd"])
        rng = f"WBS {ks[0]}" if len(ks) == 1 else f"WBS {ks[0]}〜{ks[-1]}"
        t = f"WBS のガント（{rng}）: 作業 {len(ph)}、うち {nt} の月が TBD" + (f"（{i + 1}/{len(pages)}）" if len(pages) > 1 else "")
        note = "凡例: 月が TBD の作業は、親のフェーズを大日程に置いた範囲いっぱいに破線で置いた。破線の長さと位置は期間を表さない"
        s = deck.add("図・表", t, covers=sec.get("covers"), detail=sec.get("detail"), note=note, source=sec.get("source_label"))
        draw_schedule(s, m2, MARGIN, BODY_TOP, W - 2 * MARGIN, BODY_BOTTOM - BODY_TOP)


# ---------------------------------------------------------------- 記載事項の一覧の項目と置き場所（見出しの一覧の形）
def checklist_places(m: dict, sec: dict) -> dict:
    """項目の ID → 置き場所の文字。この資料の枚の covers が先、残りを places から。part: false は専用の部・欄が無い。"""
    cl = load_checklist(sec["checklist"])
    prefix = sec.get("prefix", "")
    ids = checklist_ids(cl)
    out = {}
    for x in m.get("slides", []):
        lab = _sec_label(x)
        for c in x.get("covers", []) or []:
            if not c.startswith(prefix):
                continue
            for i in ids:
                if fnmatch.fnmatchcase(prefix + i, c):
                    out.setdefault(i, f"この資料の「{lab}」の枚")
    for i, v in (sec.get("places") or {}).items():
        v = v if isinstance(v, dict) else {"place": v}
        if i not in out and v.get("place"):
            out[i] = v["place"]
    return out


def r_checklist_map(deck, root, sec):
    """付録: 記載事項の一覧（見出しの形）の各項目を、この資料のどの枚か、どの文書に書くかの表にする。対象外は理由を出す。"""
    m = deck.mapping or {}
    cl = load_checklist(sec["checklist"])
    places = checklist_places(m, sec)
    spec = next((c for c in m.get("checklists", []) if c["file"] == sec["checklist"]), {})
    excl = {e["id"]: e.get("reason", "") for e in spec.get("excluded", [])}
    prefix = sec.get("prefix", "")
    rows = []
    for it in cl.get("items", []):
        lv = int(it.get("level", 1))
        pl = places.get(it["id"]) or (f"対象外: {excl[prefix + it['id']]}" if prefix + it["id"] in excl else "未定（置き場所を決める）")
        rows.append([str(it.get("number", it["id"])), "　" * (lv - 1) + str(it["name"]), pl])
    deck.appendix.append((sec.get("title", "記載事項と置き場所"), ["番号", "見出し", "置き場所"], rows, [0.9, 4.2, 6.9], ["l", "l", "l"], None))


# ---------------------------------------------------------------- 文で読む項目（目的・背景・前提・制約・方針）は表にせず箇条書き
ORDINAL = ["第一に、", "第二に、", "第三に、", "第四に、", "第五に、"]   # 文章の段落が 2〜5 つで 1 文ずつのとき


def _ids_text(it, keys):
    out = []
    for k in keys or []:
        v = _get(it, k)
        vs = v if isinstance(v, list) else ([v] if v not in (None, "", []) else [])
        out += [str(x.get("id") if isinstance(x, dict) else x) for x in vs]
    return "・".join(dict.fromkeys(x for x in out if x and x != "None"))


def r_points(deck, root, sec):
    """箇条書きの文。1 項目 1 段落: 文（主）、補い（「測り方: …」など）、出典の ID（後ろに小さく灰色）。group の値ごとに小見出し。
    入らなければ次の枚に続ける。表にするのは ID と複数の属性で比べる項目だけ（オーナー指摘 2026-12-19）。"""
    items = select_items(root, sec)
    key = sec.get("text", "text")
    extra = sec.get("extra") or []
    grp = sec.get("group")
    gorder = sec.get("group_order") or []
    flat = [[fmt_cell(_get(it, k_)) for k_ in [key] + [e["key"] for e in extra]] for it in items]
    title = _fill_title(sec["title"], flat, len(items), items)
    if not items:
        s = deck.add("本文", title + ("" if "無い" in title else "（原本に項目が無い）"), covers=sec.get("covers"), detail=sec.get("detail"), source=sec.get("source_label"))
        body_text(s, [f"{sec.get('source')} に項目が無い"])
        return
    groups = {}
    for it in items:
        groups.setdefault(str(_get(it, grp)) if grp else "", []).append(it)
    order = [g for g in gorder if g in groups] + [g for g in groups if g not in gorder]
    pt = SIZES["body"]
    idpt = max(MIN_PT, SIZES["note"])
    width = min(W - 2 * MARGIN, cap_w(pt))   # 1 行 LB.BODY_MAX 字まで（オーナー指摘 115）
    paras = []   # (種類, 文の部品, 高さ)
    prose = sec.get("style") == "prose"
    pitems = []  # 文章のとき: (区分, 文, 根拠)
    for g in order:
        if grp and not prose:
            heading = sec.get("group_labels", {}).get(g, g)
            paras.append(("h", [(f"{heading}（{len(groups[g])}）", pt, True, AI)], text_h(heading, width - Inches(0.2), pt, pad=Inches(0.06))))
        for it in groups[g]:
            main = fmt_cell(named(_get(it, key)) if key not in ("id",) else _get(it, key))
            if main == "—" and isinstance(it, dict) and it.get("_"):
                main = str(it["_"])
            runs = [(main, pt, False, INK)]
            for e in extra:
                v = _get(it, e["key"])
                if v not in (None, "", []):
                    runs.append((f"（{e['label']}: {fmt_cell(named(v))}）" if e.get("label") else f"（{fmt_cell(named(v))}）", pt, False, INK))
            ids = _ids_text(it, sec.get("ids"))
            rt = ref_text(deck, [x for x in re.split("・", ids) if REFS.ID_RE.match(x)]) if ids else None
            if rt:
                ids = rt   # 根拠は文書の名前と節・頁（オーナー 2026-12-20）
            if prose:   # 文章で読ませる（背景・目的）: 文を続け、根拠は段落の後ろに括弧で。段落は根拠（節）ごと（下でまとめる）
                sent = main.rstrip("。") + "。"
                for e in extra:
                    v = _get(it, e["key"])
                    if v not in (None, "", []):
                        sent += f"{e.get('label') or ''}{'は、' if e.get('label') else ''}{fmt_cell(named(v)).rstrip('。')}。"
                pitems.append((g, sent, ids))
                continue
            # 文末は「。」（括弧の補足の後に付ける。根拠はその後ろの小さな字）
            body = LB.end_maru("".join(r[0] for r in runs))
            if body.endswith("。") and not "".join(r[0] for r in runs).rstrip().endswith("。"):
                runs.append(("。", pt, False, INK))
            if ids:
                runs.append((f"  {ids}", idpt, False, MUTED))
            txt = "".join(r[0] for r in runs)
            paras.append(("p", runs, text_h(txt, width - Inches(0.2) - bullet_indent(pt), pt, pad=Inches(0.06))))
    if pitems:   # 同じ根拠（RFP の同じ節など）が続く文を 1 段落にまとめる。段落が 1 文ずつで 2〜5 つなら「第一に、」で並べる
        blocks = []
        for g, sent, ids in pitems:
            if blocks and blocks[-1][0] == g and blocks[-1][2] == ids and ids:
                blocks[-1][1].append(sent)
            else:
                blocks.append((g, [sent], ids))
        ordinal = 2 <= len(blocks) <= 5 and all(len(b[1]) == 1 for b in blocks)
        last_g = None
        for k, (g, sents, ids) in enumerate(blocks):
            if grp and g != last_g:   # 区分の小見出し（文章のときもまとめた段落の前に）
                heading = sec.get("group_labels", {}).get(g, g)
                paras.append(("h", [(f"{heading}（{len(groups[g])}）", pt, True, AI)], text_h(heading, width - Inches(0.2), pt, pad=Inches(0.06))))
                last_g = g
            runs = [((ORDINAL[k] if ordinal else "") + "".join(sents), pt, False, INK)]
            if ids:
                runs.append((f"（{ids}）", idpt, False, MUTED))
            txt = "".join(r[0] for r in runs)
            paras.append(("p", runs, text_h(txt, width - Inches(0.2), pt, pad=Inches(0.1))))
    pages, cur, used = [], [], 0
    room = BODY_BOTTOM - BODY_TOP
    for kind, runs, hh in paras:
        if cur and used + hh > room * 0.95:
            pages.append(cur)
            cur, used = [], 0
            if kind == "p" and grp:   # 続きの枚にも小見出しを繰り返す
                last_h = next((x for x in reversed([q for pg in pages for q in pg]) if x[0] == "h"), None)
                if last_h:
                    cur.append(("h", [(last_h[1][0][0].replace("（", "（続き・", 1), pt, True, AI)], last_h[2]))
                    used += last_h[2]
        cur.append((kind, runs, hh))
        used += hh
    if cur:
        pages.append(cur)
    for k, pg in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        s_ = deck.add("図・表", t, covers=sec.get("covers") if k == 0 else None, detail=sec.get("detail"), note=sec.get("note"), source=sec.get("source_label"))
        tb = s_.shapes.add_textbox(int(MARGIN), int(BODY_TOP), int(width), int(BODY_BOTTOM - BODY_TOP))
        tb.name = "箇条書き"
        tf = tb.text_frame
        tf.word_wrap = True
        for i, (kind, runs, _) in enumerate(pg):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.space_after = Pt((8 if prose else 4) if kind == "p" else 2)
            para.space_before = Pt(6 if (kind == "h" and i) else 0)
            ind = 0
            if kind == "p" and not prose:
                _bullet(para, pt)
                ind = bullet_indent(pt)
            _put_rich(para, runs, width - Inches(0.2) - ind)   # 枠の左右の余白（既定 0.1in ずつ）の内側


# ---------------------------------------------------------------- 画面（想定）: 画面と使う人の表・機能要件と画面の対応の表
# 行が画面・列が使う人の表にまとめる（2026-12-26。画面数の表・図・画面の一覧はやめた）。組み立ては tools/screen_table.py（HTML の図と共通）。
ST_PT = MIN_PT                    # 表の字。行の多い案件でも読める下限で、枚を増やさない
ST_LINE = Pt(ST_PT * 1.3)         # 1 行の高さ
ST_PAD = Pt(4)                    # 升の上下の余り
ST_SIDE, ST_SIDE_NARROW = Pt(4), Pt(1)   # 升の左右の余白（○ の列は狭く）
ST_SCALE = 1.1                    # PowerPoint が行を伸ばす分の見込み（ROW_SCALE と同じ考え。行の高さは行の数で決めているので小さめ）
ST_GAP = Pt(12)                   # 表と表の間
ST_GREY = RGBColor(0xEE, 0xEE, 0xEE)
ST_WIDE = {"group": 60, "name": 108, "does": 180, "fn": 156, "id": 48}   # 列の幅（pt）。合計に残る幅が使う人の列


@dataclasses.dataclass
class StCell:
    lines: list                   # 行ごとの run の並び [[str, …], …]
    align: str = "l"
    narrow: bool = False

    @property
    def height(self) -> int:
        return len(self.lines)


def _st_text(text, width_pt, align="l", maru=True) -> StCell:
    """文の升: 列の幅で文節の区切りに折る。maru: 文なら「。」で終える。"""
    text = human(str(text)) if str(text).strip() else str(text)
    if maru:
        text = LB.maru_if_sentence(text)
    inner = Pt(width_pt) - 2 * ST_SIDE
    lines = [ln for seg in text.split("\n") for ln in wrap_lines(seg, inner, ST_PT)] or [""]
    return StCell([[ln] for ln in lines], align)


def _st_does(text, width_pt) -> StCell:
    """「できること」の升: 1 文なら文末の「。」を付けず（原本にあっても外す）、2 文以上は文の升の決まりのまま。"""
    one = str(text).strip().rstrip("。")
    return _st_text(text, width_pt) if "。" in one else _st_text(one, width_pt, maru=False)


def _st_ids(ids, width_pt, tbd=False) -> StCell:
    """番号の並びの升: 番号の途中では折らず、「、」の後で折る。tbd: 番号の決まっていない物があれば、末に「未定」を添える。"""
    ids = [*ids, "未定"] if tbd else ids
    if not ids:
        return StCell([["—"]])
    room = (Pt(width_pt) - 2 * ST_SIDE) / Pt(ST_PT)
    lines, cur = [], ""
    for k, i in enumerate(ids):
        part = i + ("、" if k + 1 < len(ids) else "")
        if cur and text_width_em(cur + part) > room:
            lines.append(cur)
            cur = ""
        cur += part
    lines.append(cur)
    # 行の末の「、」は run を分ける（番号だけの run は、画面や機能の名前に言い換えない）
    runs = [[ln[:-1], "、"] if ln.endswith("、") else [ln] for ln in lines]
    if tbd and runs[-1][0].endswith("、未定"):   # 「未定」も run を分ける（同じ run にあると、番号が名前に言い換わる）
        runs[-1] = [runs[-1][0][:-len("、未定")], "、", "未定"]
    return StCell(runs)


def _st_id_width(ids, at_least: float, more: str = "") -> float:
    """番号の列の幅（pt）。番号の途中で折れない幅にする。"""
    return max([at_least] + [-int(-(text_width_em(str(i) + more) * ST_PT * 1.15 + 2 * ST_SIDE / Pt(1) + 2) // 1) for i in ids])


def _st_head_name(name: str, width_pt: float) -> list[str]:
    """使う人の列の見出し。「の」「・」の後で折り、それでも入らない塊は同じ長さに分ける。"""
    per = max(2, int((width_pt - 2 * ST_SIDE_NARROW / Pt(1)) / ST_PT))
    if LB.zen(name) <= per:
        return [name]
    lines, cur = [], ""
    for piece in [x for x in re.split(r"(?<=[の・])", name) if x]:
        if cur and LB.zen(cur + piece) <= per:
            cur += piece
            continue
        if cur:
            lines.append(cur)
        n = max(1, -int(-LB.zen(piece) // per))
        size = -(-len(piece) // n)
        chunks = [piece[i:i + size] for i in range(0, len(piece), size)]
        lines += chunks[:-1]
        cur = chunks[-1]
    return LB.mend(name, lines + [cur], per)


def _st_head_width(lines: list[str], width_pt: float) -> float:
    """使う人の列の幅（pt）。隣の見出しとくっつかないように、一番長い行の左右に字の 4 分の 1 ずつ（隣と合わせて半分）を空ける。"""
    return max(width_pt, max(text_width_em(x) for x in lines) * ST_PT + ST_PT * 0.5)


def _st_height(cells) -> int:
    return int(ST_LINE * max(c.height for c in cells) + ST_PAD)


@dataclasses.dataclass
class StBlock:
    """1 つの表。head と rows は升（StCell）。group_col: 同じ組の 2 行目からは 1 列目を空ける。"""
    widths: list                  # pt
    head: list
    rows: list
    groups: list                  # 行ごとの組の名前（1 列目に出す。組の無い表は None）
    grey: set = dataclasses.field(default_factory=set)

    def body(self, idx) -> list:
        """行の番号の並びを、枚に置く形にする（組の名前は組の最初の行と、枚の最初の行に書く）。"""
        out, last = [], None
        for i in idx:
            row = list(self.rows[i])
            g = self.groups[i]
            if g is not None:
                row[0] = _st_text(g if g != last else "", self.widths[0])
                last = g
            out.append(row)
        return out

    def height(self, idx) -> int:
        return _st_height(self.head) + sum(_st_height(r) for r in self.body(idx))


def _st_paginate(block: StBlock, room: int) -> list[list[int]]:
    """行を枚に分ける。組は切らない（1 組が 1 枚を超えるときだけ分ける）。枚の数を最少にし、次に行の数をそろえる（同じなら後の枚を多く）。"""
    n = len(block.rows)
    fits = lambda idx: block.height(idx) * ST_SCALE <= room   # noqa: E731
    if fits(range(n)):
        return [list(range(n))]
    units: list[list[int]] = []
    for i in range(n):
        if units and block.groups[i] is not None and block.groups[units[-1][0]] == block.groups[i]:
            units[-1].append(i)
        else:
            units.append([i])
    cut = []
    for u in units:
        if fits(u):
            cut.append(u)
            continue
        k = 2
        while True:
            size = -(-len(u) // k)
            parts = [u[a:a + size] for a in range(0, len(u), size)]
            if size <= 1 or all(fits(p) for p in parts):
                break
            k += 1
        cut += parts
    best: dict = {len(cut): (0, 0, ())}
    for a in range(len(cut) - 1, -1, -1):
        cands, idx = [], []
        for b in range(a, len(cut)):
            idx = idx + cut[b]
            if b > a and not fits(idx):
                break
            pages, most, counts = best[b + 1]
            cands.append((pages + 1, max(len(idx), most), (len(idx), *counts)))
        best[a] = min(cands)
    out, at = [], 0
    flat = [i for u in cut for i in u]
    for k in best[0][2]:
        out.append(flat[at:at + k])
        at += k
    return out


def _st_loose(blocks, side: bool, room: int) -> int:
    """枚に余りがあれば、本文の行を少しだけ（2pt まで）広げる。枚の分け方は詰めた高さで決めるので、枚の数は変わらない。"""
    if side:
        return max(0, min([Pt(2)] + [int((room / ST_SCALE - b.height(i)) / max(1, len(i))) for b, i in blocks]))
    spare = room / ST_SCALE - sum(b.height(i) for b, i in blocks) - ST_GAP * (len(blocks) - 1)
    return max(0, min(Pt(2), int(spare / max(1, sum(len(i) for _, i in blocks)))))


ST_TABLE = "表:画面と使う人"    # 余白の小さい表の名前。崩れの検査（check_pptx）は、この名前の表を升の実の余白で測る


def _st_row_need(cells, ws) -> int:
    """詰めた表の 1 行に要る高さ。升の実の余白で、行の数を数え直す（字の大きさ ST_PT、1 行は 1.3 倍）。"""
    lines = max(est_lines(c.text, max(w - c.margin_left - c.margin_right, Pt(ST_PT * 2)), ST_PT, "") for c, w in zip(cells, ws))
    return int(ST_LINE * lines + max(c.margin_top + c.margin_bottom for c in cells))


def _st_draw(slide, x, y, block: StBlock, idx, loose: int = 0) -> int:
    """表を置く。返す: 表の高さ（PowerPoint が伸ばす分を見込む）。"""
    rows = [block.head] + block.body(idx)
    ws = [int(Pt(w)) for w in block.widths]
    hts = [_st_height(r) + (loose if i else 0) for i, r in enumerate(rows)]
    gs = slide.shapes.add_table(len(rows), len(ws), int(x), int(y), sum(ws), sum(hts))
    gs.name = ST_TABLE
    t = gs.table
    tblPr = t._tbl.tblPr
    tblPr.set("firstRow", "1")
    tblPr.set("bandRow", "0")
    sid = tblPr.find(qn("a:tableStyleId"))
    if sid is not None:
        sid.text = "{5940675A-B579-460E-94D1-54222C63F5DA}"
    for j, w in enumerate(ws):
        t.columns[j].width = w
    for i, h in enumerate(hts):
        t.rows[i].height = h
    amap = {"l": PP_ALIGN.LEFT, "r": PP_ALIGN.RIGHT, "c": PP_ALIGN.CENTER}
    for i, row in enumerate(rows):
        for j, cell in enumerate(row):
            c = t.cell(i, j)
            c.text = ""
            c.margin_left = c.margin_right = ST_SIDE_NARROW if cell.narrow else ST_SIDE
            c.margin_top = c.margin_bottom = Pt(1)
            c.vertical_anchor = MSO_ANCHOR.MIDDLE
            c.text_frame.word_wrap = True
            p = c.text_frame.paragraphs[0]
            p.alignment = amap[cell.align]
            for k, line in enumerate(cell.lines):
                if k:
                    p.add_line_break()
                for text in line:
                    if not text:
                        continue
                    r = p.add_run()
                    r.text = text
                    _font(r, ST_PT, i == 0, MUTED if text == "—" else INK)
            # 空の升は段落の終わりの字の大きさで行の高さが決まる（指定が無いと 18pt になり、表が下へ伸びる）
            end = p._p.find(qn("a:endParaRPr"))
            if end is None:
                end = etree.SubElement(p._p, qn("a:endParaRPr"))
            end.set("sz", str(ST_PT * 100))
            c.fill.solid()
            grey = i > 0 and idx[i - 1] in block.grey
            c.fill.fore_color.rgb = AI_TINT if i == 0 else (ST_GREY if grey else PAPER)
            _cell_borders(c, top=AI if i == 0 else None, bottom=AI if i == 0 else RULE, w=HEAD_RULE_PT if i == 0 else ROW_RULE_PT)
    return int(sum(hts) * ST_SCALE)


def _st_device_width(scs, most: int) -> int:
    """端末の列の幅（pt）。「PC」「未定」だけなら狭くし、使う人の列に幅を回す。"""
    wide = max(text_width_em(screen_table.devices_word(sc["devices"])) for sc in scs) * ST_PT
    return min(most, max(36, -int(-(wide + 2 * ST_SIDE / Pt(1) + 4) // 1)))


def _st_columns(n: int, dev: int, wide_user: int, id_w: float):
    """使う人の列の幅（pt）と、できること・機能要件の列の幅。列に並べきれないときは None（使う人を文の列にする）。"""
    total = (W - 2 * MARGIN) / Pt(1)
    fixed = ST_WIDE["group"] + ST_WIDE["name"] + id_w + dev
    avail, want = total - fixed, ST_WIDE["does"] + ST_WIDE["fn"]
    if not n:
        return 0, avail - ST_WIDE["fn"], ST_WIDE["fn"]
    for least in (33.0, 28.0):   # 33pt: 見出しに 3 字が入る幅（「情シス」を割らない）。人が多ければ 28pt まで詰める
        u = min(wide_user, max(least, (avail - want) / n))
        rest = avail - u * n
        if rest >= want:
            does = ST_WIDE["does"] + (rest - want) * 0.6
            return u, does, rest - does
        fn = max(100.0, ST_WIDE["fn"] - (want - rest) * 0.5)
        if rest - fn >= 130:
            return u, rest - fn, fn
    return None


def _st_screens(m, scs, users, head0, dev_col: bool, wide_user: int, dev_w: int) -> StBlock:
    """画面の表（社内・社外）。users: 列にする人。"""
    id_w = _st_id_width([sc["id"] for sc in m["screens"]], ST_WIDE["id"])
    cols = _st_columns(len(users), dev_w if dev_col else 0, wide_user, id_w)
    if cols is None:
        does, fn = ST_WIDE["does"], ST_WIDE["fn"]
        who = (W - 2 * MARGIN) / Pt(1) - sum(ST_WIDE.values()) - (id_w - ST_WIDE["id"]) - (dev_w if dev_col else 0)
        user_heads, user_w = [_st_text("使う人", who)], [who]
    else:
        u, does, fn = cols
        heads = [_st_head_name(m["users"][i]["head"], u) for i in users]
        user_w = [_st_head_width(lines, u) for lines in heads]
        extra = sum(user_w) - u * len(users)     # 広げた分は、できることと機能要件の列から分ける
        does, fn = does - extra * 0.6, fn - extra * 0.4
        user_heads = [StCell([[x] for x in lines], "c", True) for lines in heads]
    widths = [ST_WIDE["group"], ST_WIDE["name"], does, fn, *user_w, *([dev_w] if dev_col else []), id_w]
    head = [_st_text(h, w) for h, w in zip((head0, "画面", "できること", "機能要件"), widths)]
    head += user_heads + ([_st_text("端末", dev_w, "c")] if dev_col else []) + [_st_text("ID", id_w)]
    rows = []
    for sc in scs:
        row = [_st_text("", widths[0]), _st_text(screen_table.screen_name(sc), widths[1]), _st_does(sc["does"], does), _st_ids(sc["fns"], fn, sc["tbd_fns"])]
        if cols is None:
            row.append(_st_text("、".join(m["users"][i]["name"] for i in sc["users"]) or "未定", user_w[0]))
        else:
            row += [StCell([["○" if i in sc["users"] else ""]], "c", True) for i in users]
        if dev_col:
            row.append(_st_text(screen_table.devices_word(sc["devices"]), dev_w, "c"))
        rows.append(row + [StCell([[sc["id"]]])])
    return StBlock(widths, head, rows, [sc["group"] for sc in scs])


def _st_common(m, scs) -> StBlock:
    id_w = _st_id_width([sc["id"] for sc in m["screens"]], ST_WIDE["id"])
    widths = [ST_WIDE["group"], ST_WIDE["name"], ST_WIDE["does"], ST_WIDE["fn"], 192 - (id_w - ST_WIDE["id"]), 144, id_w]
    head = [_st_text(h, w, "c" if h in ("使う人", "端末") else "l") for h, w in zip(("共通", "画面", "できること", "機能要件", "使う人", "端末", "ID"), widths)]
    rows = [[_st_text("", widths[0]), _st_text(screen_table.screen_name(sc), widths[1]), _st_does(sc["does"], widths[2]), _st_ids(sc["fns"], widths[3], sc["tbd_fns"]),
             _st_text(screen_table.who_text(sc, m), widths[4], "c"), _st_text(screen_table.devices_word(sc["devices"]), widths[5], "c"),
             StCell([[sc["id"]]])] for sc in scs]
    return StBlock(widths, head, rows, ["共通"] * len(scs))


ST_MAP_WIDTHS = (56, 156, 76)     # 対応の表の 1 組の列（ID・機能要件・画面）。ID の列は、字の幅が見積もりより広い描き方でも番号が折れない幅
ST_MAP_SETS = 3                   # 横に並べる組の数


def _st_map_widths(m) -> list:
    """対応の表の 1 組の列の幅（ID・機能要件・画面の ID）。番号が長ければ、名前の列を狭めて番号の列を広げる。"""
    total = sum(ST_MAP_WIDTHS)
    a = _st_id_width([f["id"] for f in m["fns"]], ST_MAP_WIDTHS[0])
    c = _st_id_width([i for f in m["fns"] for i in f["screens"]], ST_MAP_WIDTHS[2], " ほか 9")
    if any(f["elsewhere"] for f in m["fns"]):    # 分けた版: 「SC-01 ほか 9（別の版）」が 1 行に入る幅
        c = max(c, _st_id_width([i for f in m["fns"] for i in f["elsewhere"]], ST_MAP_WIDTHS[2], " ほか 9（別の版）"))
    return [a, total - a - c, c]


def _st_map_row(f, widths) -> list:
    lines = []
    for ids, tail in ((f["screens"], ""), (f["elsewhere"], "（別の版）")):
        if ids:   # 番号と「ほか N」は run を分ける（番号だけの run は、画面の名前に言い換えない）
            rest = (f" ほか {len(ids) - 1}" if len(ids) > 1 else "") + tail
            lines.append([ids[0], rest] if rest else [ids[0]])
    where = StCell(lines) if lines else _st_text(f["reason"], widths[2])
    return [StCell([[f["id"]]]), _st_text(f["name"], widths[1]), where]


def _st_map_pages(m, room: int) -> list[list[StBlock]]:
    """対応の表を枚に分ける。枚ごとに、行の数をそろえた 3 組を横に並べる。"""
    widths = _st_map_widths(m)
    rows = [_st_map_row(f, widths) for f in m["fns"]]
    head = [_st_text(h, w) for h, w in zip(("ID", "機能要件", "画面の ID"), widths)]
    if not rows:
        return []
    pages = 1
    while True:
        per_page = -(-len(rows) // pages)
        out = []
        for a in range(0, len(rows), per_page):
            chunk = list(range(a, min(a + per_page, len(rows))))
            size = -(-len(chunk) // ST_MAP_SETS)
            blocks = []
            for b in range(0, len(chunk), size):
                ids = chunk[b:b + size]
                blocks.append(StBlock(list(widths), head, [rows[i] for i in ids], [None] * len(ids),
                                      {k for k, i in enumerate(ids) if not m["fns"][i]["screens"] and not m["fns"][i]["elsewhere"]}))
            out.append(blocks)
        if per_page <= ST_MAP_SETS or all(b.height(range(len(b.rows))) * ST_SCALE <= room for p in out for b in p):
            return out
        pages += 1


def _st_group_title(groups) -> str:
    """題に出す業務の組の名前（組の名前の「・」より前をつなぐ）。長ければ先頭の 3 つ。"""
    heads = list(dict.fromkeys(g.split("・")[0] for g in groups))
    t = "・".join(heads)
    return t if LB.zen(t) <= 16 else "・".join(heads[:3]) + "ほか"


def r_screens(deck, root, sec):
    """システム要件の「画面（想定）」: 画面と使う人の表（社内は業務ごと、社外と共通は別の表）と、機能要件と画面の対応の表。"""
    doc = load_yaml(root, sec["source"]) or {}
    sh = [x for p in sec.get("with") or [] for x in ((load_yaml(root, p) or {}).get("items") or [])]
    br = load_yaml(root, sec["by_process"]) if sec.get("by_process") else {}
    whole = _whole_yaml(root, sec["source"])
    asked = None
    if any(sc.get("inquiry") for sc in (doc.get("screens") or []) if isinstance(sc, dict)):
        asked = (_whole_yaml(root, "docs/01-requirements/shared/inquiries.yaml") or {}).get("items")
    m = screen_table.build(doc, sh, (br or {}).get("processes") or [], whole, asked)
    covers = sec.get("covers")
    if not m["screens"] and not m["split"]:
        s = deck.add("本文", f"{sec.get('label', '画面（想定）')}: 原本がまだ無い", covers=covers, detail=sec.get("detail"), source=sec.get("source_label"))
        body_text(s, [f"{human(str(sec['source']))} に画面（SC-NN）が無い。画面の書き方で足すと、画面と使う人の表と、機能要件との対応の表が出る"])
        return
    room = TABLE_ROOM - BODY_TOP
    internal, external, common = screen_table.segments(m)
    specs = []   # [(題, [(表, 行の番号)], 横に並べるか, 注記)]
    if internal:
        used = [u for u in m["users"] if any(u in sc["users"] for sc in internal)]
        users = [u for u in m["users"] if not m["users"][u]["ext"] or u in used]
        users = [u for u in users if any(u in sc["users"] for sc in m["screens"])]
        kinds = {tuple(sc["devices"]) for sc in internal}
        dev = screen_table.device_column(internal)
        block = _st_screens(m, internal, users, "業務", dev, 48, _st_device_width(internal, 96))
        for idx in _st_paginate(block, room):
            scs = [internal[i] for i in idx]
            notes = []
            if not dev and next(iter(kinds)):
                notes.append(f"社内の画面は {screen_table.devices_word(list(next(iter(kinds))))} で使う")
            if any(not sc["users"] for sc in scs):
                notes.append("○ の無い画面は、使う人が未定")
            notes += screen_table.open_notes(scs)
            specs.append((f"画面と使う人: 社内の{_st_group_title([sc['group'] for sc in scs])} {len(scs)} 画面", [(block, idx)], False,
                          "注: " + "。".join(notes) if notes else ""))
    pair = []
    if external:
        users = [u for u in m["external"] if any(u in sc["users"] for sc in external)]
        pair.append((_st_screens(m, external, users, m["ext_label"], True, 64, 144 if len(users) <= 3 else 96),
                     f"{m['ext_label']}向け", len(external)))
    if common:
        pair.append((_st_common(m, common), "共通の", len(common)))
    title = lambda parts: "画面と使う人: " + "と".join(f"{w} {k} 画面" if w.endswith("向け") else (f"共通 {k} 画面" if len(parts) > 1 else f"共通の {k} 画面")   # noqa: E731
                                                  for _, w, k in parts)
    if pair and sum(b.height(range(len(b.rows))) * ST_SCALE for b, _, _ in pair) + ST_GAP * (len(pair) - 1) <= room:
        notes = screen_table.open_notes(external + common)
        specs.append((title(pair), [(b, list(range(len(b.rows)))) for b, _, _ in pair], False, "注: " + "。".join(notes) if notes else ""))
    else:
        for b, w, _ in pair:
            scs = common if w == "共通の" else external
            for idx in _st_paginate(b, room):
                notes = screen_table.open_notes([scs[i] for i in idx])
                specs.append((title([(b, w, len(idx))]), [(b, idx)], False, "注: " + "。".join(notes) if notes else ""))
    for blocks in _st_map_pages(m, room):
        legend = screen_table.map_note(m)
        specs.append((screen_table.map_title(m), [(b, list(range(len(b.rows)))) for b in blocks], True,
                      "凡例: " + legend if legend else ""))
    for k, (t, blocks, side, note) in enumerate(specs):
        if len(specs) > 1:
            t += f"（{k + 1}/{len(specs)}）"
        s = deck.add("図・表", t, covers=covers if k == 0 else [], detail=sec.get("detail"), source=sec.get("source_label"), note=sec.get("note") or note or None)
        x, y = MARGIN, BODY_TOP
        loose = _st_loose(blocks, side, room)
        for block, idx in blocks:
            h = _st_draw(s, x, y, block, idx, loose)
            if side:
                x += Pt(sum(block.widths)) + ST_GAP
            else:
                y += h + ST_GAP


# ---------------------------------------------------------------- 状態遷移図（業務の対象ごとに 1 枚。組み立てと配置は tools/state_fig.py。HTML と同じ座標）
STATE_STYLE = {"main": dict(fill=AI_TINT, line=AI, line_w=2, bold=True), "stage": dict(fill=AI_TINT, line=AI, line_w=2),
               "side": dict(fill=PAPER, line=MUTED), "ghost": dict(fill=PAPER, line=MUTED, dash=True)}


def _state_mark(slide, kind, x, y, r, name):
    """始まり（黒丸）・終わり（二重丸）。x・y は真ん中。"""
    box(slide, x - r, y - r, 2 * r, 2 * r, fill=INK if kind == "start" else PAPER, line=INK, shape=MSO_SHAPE.OVAL, name=name)
    if kind == "end":
        box(slide, x - r // 2, y - r // 2, r, r, fill=INK, line=INK, shape=MSO_SHAPE.OVAL, name=name + "（中）")


def _state_line(slide, pts, main, name):
    """矢印 1 本を 1 つの図形で描く（人が 1 つの物として動かせる。折れ線のコネクタは PowerPoint が描き直すと形が崩れる）。"""
    fb = slide.shapes.build_freeform(*pts[0])
    fb.add_line_segments(pts[1:], close=False)
    s = fb.convert_to_shape()
    s.name = name
    s.fill.background()
    s.shadow.inherit = False
    _line_style(s, AI if main else MUTED, arrow=True, w=2.25 if main else 1.25)


def _state_legend(slide, y, items):
    x = MARGIN + Inches(0.05)

    def word(t):
        nonlocal x
        w = int(Pt(SIZES["note"]) * text_width_em(t) * 1.06) + Inches(0.1)
        textbox(slide, x, y - Inches(0.12), w, Inches(0.24), t, pt=SIZES["note"], color=MUTED, anchor=MSO_ANCHOR.MIDDLE, name="凡例")
        x += w + Inches(0.22)
    for kind, t in items:
        if kind in ("start", "end"):
            r = Inches(0.08 if kind == "start" else 0.11)
            _state_mark(slide, kind, x + r, y, r, "凡例の印")
            x += 2 * r + Inches(0.04)
        else:
            box(slide, x, y - Inches(0.09), Inches(0.32), Inches(0.18), shape=MSO_SHAPE.ROUNDED_RECTANGLE, adj=[0.25], name="凡例の箱", **STATE_STYLE[kind])
            x += Inches(0.36)
            if kind != "ghost":
                _state_line(slide, [(x, y), (x + Inches(0.4), y)], kind == "main", "凡例の線")
                x += Inches(0.44)
        word(t)


def r_states(deck, root, sec):
    """業務の対象の状態遷移図。対象ごとに 1 枚（同じ対象が 2 つの業務にあれば 1 枚にまとめる）。1 枚に入らなければ全体の 1 枚と段階ごとの枚、
    それでも入らない対象は表の枚にする（どの対象も必ず出す。遷移がまだ無い対象は箱だけ）。
    誰が・詳しい条件・関わる機能は図に書かず、注記で Excel の「状態」のシートを指す。"""
    global BODY_TOP
    ms = STF.subjects(load_yaml(root, sec["source"]) or {}, say=human)
    named = []      # 状態の並びがどの対象にも無いときも、対象の名前は出す
    if not any(m["order"] for m in ms):
        named, ms = [m["of"] for m in ms], []
    first = True
    said = sec.get("note")
    has_fr = bool(RM.rows(load_yaml(root, STATE_FR)))
    if not said or str(said).strip().rstrip("。") == STF.EXCEL_NOTE:      # 案件が書き替えていない注は、機能要件の有無で切り替える
        said = STF.excel_note(has_fr)
    for m in ms:
        deck.sub(f"{m['of']}の状態")
        ids = [p["id"] for p in m["processes"] if p["id"]]
        det = "・".join(([sec["detail"]] if sec.get("detail") else []) + ids)
        floor = FIG_BOTTOM - Inches(0.18)      # 凡例の線の高さ
        for sh in STF.sheets(m, *STF.SIZE):
            note = "。".join(x for x in (said, STF.stay(m, sh).rstrip("。"), STF.missed_note(sh, has_fr)) if x) + "。" if m["edges"] else None
            keep = getattr(deck, "lead_text", None)
            box_, top = deck.lead, BODY_TOP + Inches(0.05)
            if box_:       # 冒頭の文は対象ごとに変える
                deck.lead_text = STF.lead(m, sh)
                deck.lead = (box_[0], lead_box(deck.lead_text))
                top = sum(deck.lead) + LEAD_GAP
            covers = sec.get("covers") if first else None
            first = False
            if sh["kind"] == "table":
                body, BODY_TOP = BODY_TOP, top
                try:
                    paged_table(deck, STF.heading(m, sh), STF.TABLE_COLS, STF.table_cells(sh), STF.TABLE_W, detail=det, note=note, source=sec.get("source_label"),
                                covers_of=lambda ch: covers or [])
                finally:
                    BODY_TOP = body
                deck.lead, deck.lead_text = box_, keep
                continue
            s = deck.add("図・表", STF.heading(m, sh), covers=covers, detail=det, note=note, source=sec.get("source_label"))
            deck.lead, deck.lead_text = box_, keep
            draw_states(s, sh, MARGIN, top)
            _state_legend(s, floor, STF.legend(m, sh))
    if first:
        s = deck.add("本文", "状態の遷移: 原本がまだ無い", covers=sec.get("covers"), detail=sec.get("detail"), source=sec.get("source_label"))
        body_text(s, ["業務の対象の状態と遷移が、まだ書かれていない"] + ([f"対象: {'・'.join(named)}"] if named else []))


STATE_FR = "docs/01-requirements/03-system/functional-requirements.yaml"      # 状態の図の注を決めるのに読む


def draw_states(slide, sh, x0, y0):
    """state_fig の配置（inch）を、PowerPoint の図形で描く。"""
    def at(p):
        return x0 + Inches(p[0]), y0 + Inches(p[1])
    for ln in sh["lines"]:
        name = f"遷移:{ln['from']}→{ln['to']}" if ln["count"] or ln.get("arrival") or ln["to"] == "終わり" or sh["kind"] == "overview" else f"入口→{ln['to']}"
        _state_line(slide, [at(p) for p in ln["pts"]], ln["main"], name)
    for b in sh["boxes"]:
        x, y = at((b["x"], b["y"]))
        st = STATE_STYLE[b["role"]]
        text = [{"t": t, "bold": b["role"] == "main" or (b["role"] == "stage" and i == 0)} for i, t in enumerate(b["lines"])]
        box(slide, x, y, Inches(b["w"]), Inches(b["h"]), text, pt=b["pt"], shape=MSO_SHAPE.ROUNDED_RECTANGLE, adj=[0.25 if b["h"] < 0.8 else 0.08],
            name=f"状態:{b['state']}", **st)
    for k in sh["marks"]:
        x, y = at((k["x"], k["y"]))
        _state_mark(slide, k["kind"], x, y, Inches(k["r"]), "始まり" if k["kind"] == "start" else "終わり")
    al = {"left": PP_ALIGN.LEFT, "right": PP_ALIGN.RIGHT, "center": PP_ALIGN.CENTER}
    for t in sh["labels"]:
        x, y = at((t["x"], t["y"]))
        textbox(slide, x, y, Inches(t["w"]), Inches(t["h"]), list(t["lines"]), pt=t["pt"], align=al[t["align"]], name="きっかけ", breaks="")


# ---------------------------------------------------------------- PJ の目標と運営（文＋表、文＋絵。tools/pj_manage.py）
DATE_RE = re.compile(r"\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?|\d{1,2}:\d{2}|\d{1,3}(?:,\d{3})+(?: ?円|（千円[^（）]*）)?|\d{1,3}（千円[^（）]*）")   # 途中で折らない日付・時刻・金額


def _auto_widths(cols, rows, width=None, pt=None):
    """列の幅の比。短い列（中身が 8 字まで）は 1 行で収まる幅、残りを長い文の列に長さの平方根の比で分ける。"""
    width = width or (W - 2 * MARGIN)
    pt = pt or SIZES["table"]
    ems = [max([text_width_em(str(h))] + [text_width_em(str(r[j])) for r in rows]) for j, h in enumerate(cols)]
    pad = Inches(0.3)   # 升の左右の余白（0.07in × 2）と字の幅のぶれ
    short = {j: int(Pt(pt) * e * 1.12) + pad for j, e in enumerate(ems) if e <= 8}
    rest = width - sum(short.values())
    longs = {j: max(e, 8) ** 0.5 for j, e in enumerate(ems) if j not in short}
    tot = sum(longs.values()) or 1
    # 日付・時刻・金額が 1 行に入る幅。狭いと PowerPoint が「-」や「,」の後で折る
    dates = {j: max([text_width_em(m) for r in rows for m in DATE_RE.findall(str(r[j]))] or [0]) for j in longs}
    least = [max(Inches(1.0), int(Pt(pt) * dates[j] * 1.12) + pad) if j in longs else 0 for j in range(len(cols))]
    return [short[j] if j in short else max(int(rest * longs[j] / tot), least[j]) for j in range(len(cols))]


ESC_TINT = {"開発側": AI}


def esc_label(e):
    return f"{circled(e['no'])} {e['within'] or '時間が未定'}", f"判断の基準: {e['when'] or '未定'}"


def esc_layout(em, w, pt):
    """エスカレーションの図の配置（左上を 0 とした EMU）。体制図の並び（左に発注元・右に開発側、上ほど決める人）に、上げる道の矢印を重ねる。
    HTML（diagrams.fig_escalation）と同じ並び。返り値: {"h", "px", "pw", "cw", "lw", "vw", "top", "rh", "boxes", "others"}"""
    sides, tiers = em["sides"], em["tiers"]
    gut, gap = Inches(0.9), Inches(2.4)
    pw = (w - gut - gap * (len(sides) - 1)) // max(1, len(sides))
    cw = min(Inches(2.7), pw - Inches(0.2))
    lw, vw = gap - Inches(0.16), min(Inches(2.3), pw // 2 - Inches(0.1))
    lpt = max(MIN_PT, pt - 2)
    by_cell = {}
    for n in em["nodes"]:
        by_cell.setdefault((n["side"], n["tier"]), []).append(n)
    rh = {}
    for tr in tiers:
        hs = [Inches(0.45)]
        for sd in sides:
            hs += [text_h(n["label"], cw - Inches(0.1), pt) for n in by_cell.get((sd, tr), [])]
        rh[tr] = max(hs)

    def lab_h(e, ww):
        a, b = esc_label(e)
        return text_h(a, ww, lpt, pad=0) + text_h(b, ww, lpt, pad=0) + Inches(0.1)
    gap_y = max(Inches(0.6), max(lab_h(e, min(lw, vw)) for e in em["edges"]) + Inches(0.2))
    top, y = {}, Inches(0.32)
    for tr in tiers:
        top[tr] = y
        y += rh[tr] + gap_y
    px = {sd: gut + i * (pw + gap) for i, sd in enumerate(sides)}
    boxes, others = {}, []
    for i, sd in enumerate(sides):
        inner_right = i == 0 and len(sides) > 1
        for tr in tiers:
            ns = by_cell.get((sd, tr), [])
            g8 = Inches(0.1)
            for k, n in enumerate(ns):
                bx = px[sd] + pw - g8 - (k + 1) * cw - k * g8 if inner_right else px[sd] + g8 + k * (cw + g8)
                boxes[n["key"]] = (bx, top[tr], cw, rh[tr], n, tr)
            rest = em["others"].get((sd, tr))
            used = len(ns) * (cw + g8)
            ow = pw - 2 * g8 - used
            if rest and ow >= Inches(1.3):
                others.append((px[sd] + g8 if inner_right else px[sd] + g8 + used, top[tr], ow, rh[tr], rest))
    h = y - gap_y + Inches(0.15)
    # 区画の間を通る札は、矢印の真ん中から下へ伸びるので、図の下の端を超えないように測る
    for e in em["edges"]:
        a, b = boxes[e["a"]], boxes[e["b"]]
        if a[4]["side"] != b[4]["side"] and a[5] == b[5]:
            h = max(h, a[1] + min(a[3], b[3]) // 2 + Inches(0.08) + lab_h(e, lw))
    return {"h": h, "px": px, "pw": pw, "cw": cw, "lw": lw, "vw": vw, "top": top, "rh": rh, "boxes": boxes, "others": others,
            "lab_h": lab_h, "gut": gut, "lpt": lpt}


def esc_need(em, w, pt):
    """エスカレーションの図に要る高さ（EMU）。"""
    return esc_layout(em, w, pt)["h"]


def draw_escalation(slide, em, x, y, w, pt):
    """体制図の並び（左に発注元・右に開発側の区画、上から 決める人・窓口と PM・担当）に、上げる道を番号つきの矢印で重ねる。
    矢印の脇に上げるまでの時間と判断の基準。上げる道に出ない人は段ごとに「ほか N」の破線の箱（体制図を参照）。"""
    import pj_manage as PM
    L = esc_layout(em, w, pt)
    sides, tiers, pw = em["sides"], em["tiers"], L["pw"]
    for sd in sides:
        fr = box(slide, x + L["px"][sd], y, pw, L["h"], "", fill=None, line=RULE, name=f"区画:{sd}")
        fr.text_frame.text = ""
        textbox(slide, x + L["px"][sd] + Inches(0.08), y + Inches(0.03), pw - Inches(0.16), Inches(0.3), sd, pt=pt - 1, bold=True,
                color=ESC_TINT.get(sd, INK), name="区画の名前")
    for tr in tiers:
        textbox(slide, x, y + L["top"][tr] + L["rh"][tr] // 2 - Inches(0.15), L["gut"] - Inches(0.08), Inches(0.3), PM.ESC_TIERS[tr],
                pt=pt - 1, bold=True, color=MUTED, name="段の名前")
    shp = {}
    for key, (bx, by, bw, bh, n, tr) in L["boxes"].items():
        shp[key] = box(slide, x + bx, y + by, bw, bh, n["label"], pt=pt, fill=AI_TINT if tr == 0 else PAPER, line=AI,
                       bold=tr == 0, line_w=1.5, name=f"エスカレーション:{n['label']}")
    for ox, oy, ow, oh, rest in L["others"]:
        box(slide, x + ox, y + oy, ow, oh, [{"t": f"ほか {len(rest)}", "pt": pt - 1}, {"t": "体制図を参照", "pt": L["lpt"], "muted": True}],
            pt=pt - 1, fill=PAPER, line=RULE, dash=True, name="上げる道に出ない人")
    side_of_key = {n["key"]: n["side"] for n in em["nodes"]}
    order = {sd: i for i, sd in enumerate(sides)}
    for e in em["edges"]:
        a, b = shp[e["a"]], shp[e["b"]]
        sa, sb = side_of_key[e["a"]], side_of_key[e["b"]]
        lw_ = L["vw"]
        if sa == sb:
            if a.top > b.top:
                sides_ = ("top", "bottom")
            elif a.top < b.top:
                sides_ = ("bottom", "top")
            else:
                sides_ = ("right", "left") if a.left < b.left else ("left", "right")
            route(slide, a, b, *sides_, name="上げる向き")
            p, q = _site(a, sides_[0]), _site(b, sides_[1])
            left = order[sa] == 0 and len(sides) > 1
            cx = p[0] - Inches(0.1) - lw_ // 2 if left else p[0] + Inches(0.1) + lw_ // 2
            lo, hi = x + L["px"][sa] + lw_ // 2 + Inches(0.05), x + L["px"][sa] + pw - lw_ // 2 - Inches(0.05)
            cx = min(max(cx, lo), hi)
            hh = L["lab_h"](e, lw_)
            ly = (p[1] + q[1]) // 2 - hh // 2
        else:
            a_left = order[sa] < order[sb]
            lo_, hi_ = (sa, sb) if a_left else (sb, sa)
            gx = x + (L["px"][lo_] + pw + L["px"][hi_]) // 2
            if a.top == b.top:
                route(slide, a, b, *(("right", "left") if a_left else ("left", "right")), name="上げる向き")
                ly = min(_site(a, "right")[1], _site(b, "left")[1]) + Inches(0.08)
            else:
                route(slide, a, b, *(("right", "left") if a_left else ("left", "right")), via=gx, name="上げる向き")
                ly = (_site(a, "right")[1] + _site(b, "left")[1]) // 2 - L["lab_h"](e, L["lw"]) // 2
            lw_, cx = L["lw"], gx
            hh = L["lab_h"](e, lw_)
        t1, t2 = esc_label(e)
        tb = slide.shapes.add_textbox(int(cx - lw_ // 2), int(ly), int(lw_), int(hh))
        tb.name = "上げる基準"
        tb.fill.solid()
        tb.fill.fore_color.rgb = PAPER
        tf = tb.text_frame
        tf.word_wrap = True
        tf.margin_left = tf.margin_right = Inches(0.04)
        tf.margin_top = tf.margin_bottom = Inches(0.02)
        for i, (t_, bold) in enumerate(((t1, True), (t2, False))):
            para = tf.paragraphs[0] if i == 0 else tf.add_paragraph()
            para.alignment = PP_ALIGN.CENTER
            _put_runs(para, human(t_), int(lw_) - Inches(0.08), L["lpt"], bold, INK if i == 0 else MUTED)   # 文節の区切りで折る（オーナー指摘 115）
    return L["h"]


def doc_need(w, pt):
    return Inches(3.0)


def draw_doc_review(slide, plan, x, y, w, pt):
    """文書のレビューの流れ: 作成者 → 3 つのフォルダ（置き場所の破線の枠）を番号の順に移す。完了の後の改版は下を回る破線。"""
    import pj_manage as PM
    d = ((plan.get("management") or {}).get("documents") or {}) if isinstance(plan, dict) else {}
    fold = PM.folders(d)
    steps = PM.doc_flow(plan)
    place = d.get("place") if isinstance(d.get("place"), dict) else {"name": d.get("place")}
    pname = str(place.get("name") or "レビューの依頼の場所")
    aw, gap = Inches(1.3), Inches(1.15)
    fw = int((w - aw - gap * 3) / 3)
    fh = Inches(0.8)
    keys = list(PM.DEFAULT_FOLDERS)
    xs = {k: x + aw + gap + i * (fw + gap) for i, k in enumerate(keys)}
    top = y + Inches(0.75)   # 枠の上に置き場所の名前、その下に移す人の札、その下にフォルダ
    fx = xs[keys[0]] - Inches(0.12)   # 置き場所の枠の左端（作成者の箱と最初の矢印の札は枠の外）
    fr = box(slide, fx, y, w - (fx - x), Inches(2.25), "", fill=None, line=AI, dash=True,
             name="置き場所の枠")
    fr.text_frame.text = ""
    where = f"{pname}（{place.get('where')}）" if place.get("where") else pname
    textbox(slide, fx + Inches(0.08), y + Inches(0.04), w - (fx - x) - Inches(0.16), Inches(0.3), where, pt=pt - 1, bold=True, color=AI,
            name="置き場所")
    author = box(slide, x, top, aw, fh, PM.roles(d)["author"], pt=pt, fill=PAPER, line=INK, name="作成者")
    shp = {"_author": author}
    for k in keys:
        shp[k] = box(slide, xs[k], top, fw, fh, [{"t": fold[k], "pt": pt, "bold": True}, {"t": PM.FOLDER_MEANING[k], "pt": max(MIN_PT, pt - 2)}],
                     pt=pt, fill=AI_TINT if k == "done" else PAPER, line=AI, line_w=1.5 if k == "done" else 1.0, name=f"フォルダ:{fold[k]}")
    notes = {k: [] for k in keys}
    prev, back = "_author", []
    for s_ in steps:
        k = s_.get("_key") if s_.get("_key") in fold else None
        if k is None:
            continue
        lab = f"{circled(s_['_no'])} {fmt_cell(named(s_['_who']))}"
        if k == prev:
            notes[k].append(f"{lab}: {s_['_text']}")
        elif prev == "_author" or keys.index(k) > keys.index(prev):
            a, b = shp[prev], shp[k]
            _seg(slide, _site(a, "right"), _site(b, "left"), begin=(a, "right"), end=(b, "left"), arrow=True, name="文書を移す")
            lx0, lx1 = a.left + a.width, (fx if prev == "_author" else b.left)
            textbox(slide, lx0, top - Inches(0.3), lx1 - lx0, Inches(0.28), lab, pt=pt - 1, bold=True,
                    align=PP_ALIGN.CENTER, name="移す人")
        else:
            back.append((prev, k, f"{lab}: {s_['_text']}"))
        prev = k
    nw = int(fw * 0.64)
    for k in keys:
        if notes[k]:
            t = "\n".join(notes[k])
            textbox(slide, xs[k], top + fh + Inches(0.05), nw, text_h(t, nw, pt - 2), t, pt=max(MIN_PT, pt - 2), color=INK, name="留まる段")
    by = y + Inches(2.45)
    for i, (a, b, t) in enumerate(back):
        yb = by + i * Inches(0.45)
        xa = xs[a] + int(fw * 0.84)
        xb = xs[b] + int(fw * 0.84)
        sa, sb = shp[a], shp[b]
        _seg(slide, (xa, sa.top + sa.height), (xa, yb), dash=True, name="改版の戻り")
        _seg(slide, (xa, yb), (xb, yb), dash=True, name="改版の戻り")
        _seg(slide, (xb, yb), (xb, sb.top + sb.height), dash=True, arrow=True, name="改版の戻り")
        textbox(slide, xb + Inches(0.1), yb + Inches(0.03), xa - xb - Inches(0.2), Inches(0.3), t, pt=pt - 1, align=PP_ALIGN.CENTER, name="改版")
    return by + len(back) * Inches(0.45) - y


def mflow_layout(plan, skey, w, pt):
    """課題管理・リスク管理の流れ（HTML の diagrams._fig_mgmt_flow と同じ並び）の寸法: 台帳の帯の高さ・箱の幅・箱の高さ・箱の下の文の高さ。"""
    import pj_manage as PM
    rows = PM.section_rows(skey, "flow", plan)
    conf = PM.mgmt_conf(skey, plan)
    lg = conf.get("ledger") if isinstance(conf.get("ledger"), dict) else {}
    band = f"台帳: {lg.get('name') or ''}" + (f"。置き場所: {lg['where']}" if lg.get("where") else "")
    sub = str(lg.get("customer") or "")
    gap = Inches(0.32)
    n = max(1, len(rows))
    bw = int((w - gap * (n - 1)) / n)
    spt = max(MIN_PT, pt - 2)
    bh_ = text_h(band, w - Inches(0.2), pt - 1, pad=Inches(0.06)) + (text_h(sub, w - Inches(0.2), spt, pad=Inches(0.06)) if sub else 0) + Inches(0.06)
    labs = [(f"{r['_no']} {r.get('step') or ''}", fmt_cell(named(r.get("who")))) for r in rows]
    h = max([text_h(a_, bw - Inches(0.1), pt) + text_h(b_, bw - Inches(0.1), spt) + Inches(0.06) for a_, b_ in labs] or [0])
    h = max(h, Inches(0.6))
    under = ["\n".join(([f"場: {r['place']}"] if r.get("place") else []) +   # 場も期限も、書いてある段だけに出す
                       ([f"期限: {r['within']}"] if r.get("within") and str(r["within"]) != "—" else [])) for r in rows]
    uh = max([text_h(u, bw, spt) for u in under if u] or [0])
    return {"rows": rows, "lg": lg, "band": band, "sub": sub, "gap": gap, "bw": bw, "bh": bh_, "h": h, "labs": labs, "under": under,
            "uh": uh, "spt": spt, "drop": Inches(0.32)}


def mflow_need(plan, skey, w, pt):
    m = mflow_layout(plan, skey, w, pt)
    return (m["bh"] + m["drop"] + m["h"] + Inches(0.06) + m["uh"]) if m["rows"] else 0


def draw_mflow(slide, plan, skey, x, y, w, pt):
    """課題管理・リスク管理の流れ: 上に台帳の帯、下に段の箱を左から右へ。各段から台帳へは破線（台帳に書く）。
    ほかの節へつなぐ段（エスカレーション・課題管理）は灰の破線の箱。箱の下に連携の場と期限（オーナー指摘 98。2026-12-20）。"""
    m = mflow_layout(plan, skey, w, pt)
    if not m["rows"]:
        return 0
    band = box(slide, x, y, w, m["bh"], "", fill=AI_TINT, line=AI, name="台帳")
    band.text_frame.text = ""
    th = text_h(m["band"], w - Inches(0.2), pt - 1, pad=Inches(0.06))
    textbox(slide, x + Inches(0.1), y + Inches(0.02), w - Inches(0.2), th, m["band"], pt=pt - 1, bold=True, color=AI, name="台帳の名前")
    if m["sub"]:
        textbox(slide, x + Inches(0.1), y + Inches(0.02) + th, w - Inches(0.2), text_h(m["sub"], w - Inches(0.2), m["spt"], pad=Inches(0.06)), m["sub"],
                pt=m["spt"], color=INK, name="発注元とのやり取り")
    top = y + m["bh"] + m["drop"]
    shapes = []
    for i, (r, (a_, b_)) in enumerate(zip(m["rows"], m["labs"])):
        bx = x + i * (m["bw"] + m["gap"])
        oth = bool(re.search(r"エスカレーション|課題管理", str(r.get("place") or "")))
        s_ = box(slide, bx, top, m["bw"], m["h"], [{"t": a_, "pt": pt, "bold": True}, {"t": b_, "pt": m["spt"]}], pt=pt,
                 fill=PAPER, line=MUTED if oth else AI, dash=oth, line_w=1.5, name=f"段:{r.get('step')}")
        shapes.append(s_)
        cx = bx + m["bw"] // 2
        _seg(slide, (cx, top), (cx, y + m["bh"]), dash=True, arrow=True, name="台帳に書く")
        textbox(slide, bx, top + m["h"] + Inches(0.06), m["bw"], m["uh"], m["under"][i], pt=m["spt"], color=INK, name="連携の場")
    for a_, b_ in zip(shapes, shapes[1:]):
        _seg(slide, _site(a_, "right"), _site(b_, "left"), begin=(a_, "right"), end=(b_, "left"), arrow=True, name="次の段へ")
    return top + m["h"] + Inches(0.06) + m["uh"] - y


# ---------------------------------------------------------------- 全体テスト計画・移行計画の図（tools/plan_docs.py。オーナー 2026-12-20）
def vmodel_need(m, w, pt):
    """V 字に要る高さ（EMU）と、段ごとの高さ・箱の幅・ずらし・矢印の上の札の幅。"""
    rows = m["rows"]
    bw, step = Inches(2.6), Inches(0.45)
    lab_w = max(Inches(1.6), w - 2 * bw - 2 * step * (len(rows) - 1) - Inches(0.3))
    hs = [max(Inches(0.5), text_h(r["left"], bw - Inches(0.1), pt), text_h("・".join(r["right"]), bw - Inches(0.1), pt),
              text_h(r["spec"], lab_w, pt - 2, pad=Inches(0.04)) * 2 + Inches(0.1) if r["spec"] else 0) for r in rows]
    gap, bh = Inches(0.22), Inches(0.42)
    return sum(hs) + gap * len(rows) + bh, hs, bw, step, lab_w, gap, bh


def draw_vmodel(slide, m, x, y, w, pt):
    """V 字: 左に工程（上から下へ）、下に実装、右にテストの段（下から上へ）。同じ高さの左と右を破線の矢印で結び、上に仕様書を書く。"""
    total, hs, bw, step, lab_w, gap, bh = vmodel_need(m, w, pt)
    rows = m["rows"]
    tops, cy = [], y
    for h in hs:
        tops.append(cy)
        cy += h + gap
    L, R = [], []
    for i, r in enumerate(rows):
        lx, rx = x + i * step, x + w - bw - i * step
        L.append(box(slide, lx, tops[i], bw, hs[i], r["left"], pt=pt, fill=PAPER, line=INK, name=f"V 字の工程:{r['left']}"))
        R.append(box(slide, rx, tops[i], bw, hs[i], "・".join(r["right"]), pt=pt, fill=AI_TINT, line=AI, bold=True,
                     name=f"V 字のテストの段:{'・'.join(r['right'])}"))
        _seg(slide, _site(L[i], "right"), _site(R[i], "left"), begin=(L[i], "right"), end=(R[i], "left"), arrow=True, dash=True,
             name="V 字の確かめる向き")
        if r["spec"]:
            sx0, sx1 = lx + bw + Inches(0.08), rx - Inches(0.08)
            th = text_h(r["spec"], sx1 - sx0, max(MIN_PT, pt - 2), pad=Inches(0.04))
            textbox(slide, sx0, tops[i] + hs[i] // 2 - th - Inches(0.04), sx1 - sx0, th, r["spec"], pt=max(MIN_PT, pt - 2),
                    align=PP_ALIGN.CENTER, name="V 字の仕様書")
    bx = x + w // 2 - bw // 2
    bottom = box(slide, bx, cy, bw, bh, m["bottom"], pt=pt, fill=PAPER, line=INK, name="V 字の実装")
    seq_l, seq_r = L + [bottom], [bottom] + list(reversed(R))
    for a, b in zip(seq_l, seq_l[1:]):
        _seg(slide, _site(a, "bottom"), _site(b, "top") if b is not bottom else _site(b, "left"), begin=(a, "bottom"),
             end=(b, "top") if b is not bottom else (b, "left"), arrow=True, color=INK, name="V 字の作る向き")
    for a, b in zip(seq_r, seq_r[1:]):
        _seg(slide, _site(a, "right") if a is bottom else _site(a, "top"), _site(b, "bottom"),
             begin=(a, "right") if a is bottom else (a, "top"), end=(b, "bottom"), arrow=True, name="V 字の確かめる順")
    return total


def migration_need(m, w, pt):
    cw, sw = int(w * 0.27), int(w * 0.24)
    dpt = max(MIN_PT, pt - 1)
    dh = [max(Inches(0.3), text_h(d, cw - Inches(0.35), dpt, pad=Inches(0.08))) for d in m["data"]]
    col = Inches(0.4) + sum(dh) + Inches(0.06) * len(dh) + Inches(0.08)
    sh = [max(Inches(0.42), text_h(f"① {s_}", sw - Inches(0.1), pt)) for s_ in m["steps"]]
    mid = sum(sh) + Inches(0.25) * (len(sh) - 1)
    body = max(col, mid + Inches(0.3))
    oh = 0
    if m["others"]:
        n = len(m["others"])
        ow = (w - Inches(0.15) * (n - 1)) // n
        oh = Inches(0.32) + max(text_h(k_, ow - Inches(0.2), dpt) + text_h(w_, ow - Inches(0.2), dpt) for k_, w_ in m["others"])
    return body + (oh + Inches(0.12) if oh else 0), dict(cw=cw, sw=sw, dh=dh, sh=sh, body=body, mid=mid, oh=oh, dpt=dpt)


def draw_migration(slide, m, x, y, w, pt):
    """移行の全体像: 左にいまのシステムと移すデータ、中に移す手順、右に新しいシステム。下にデータ以外に移すもの。"""
    total, g = migration_need(m, w, pt)
    cw, sw, body = g["cw"], g["sw"], g["body"]
    box(slide, x, y, cw, body, "", fill=PAPER, line=INK, name="移行元の枠")
    box(slide, x + w - cw, y, cw, body, "", fill=AI_TINT, line=AI, name="移行先の枠")
    for bx_, title in ((x, m["from"]), (x + w - cw, m["to"])):
        textbox(slide, bx_ + Inches(0.08), y + Inches(0.04), cw - Inches(0.16), Inches(0.32), title, pt=pt, bold=True,
                align=PP_ALIGN.CENTER, name="移行の枠の名前")
    yy = y + Inches(0.4)
    for d, h in zip(m["data"], g["dh"]):
        box(slide, x + Inches(0.15), yy, cw - Inches(0.3), h, d, pt=g["dpt"], fill=PAPER, line=MUTED, name="移すデータ")
        box(slide, x + w - cw + Inches(0.15), yy, cw - Inches(0.3), h, d, pt=g["dpt"], fill=PAPER, line=AI, name="移したデータ")
        yy += h + Inches(0.06)
    sx = x + w // 2 - sw // 2
    sy = y + (body - g["mid"]) // 2
    shapes = []
    for k, (s_, h) in enumerate(zip(m["steps"], g["sh"])):
        shapes.append(box(slide, sx, sy, sw, h, f"{circled(k + 1)} {s_}", pt=pt, fill=PAPER, line=AI, name="移す手順"))
        if k:
            _seg(slide, _site(shapes[k - 1], "bottom"), _site(shapes[k], "top"), begin=(shapes[k - 1], "bottom"), end=(shapes[k], "top"),
                 arrow=True, name="移す順")
        sy += h + Inches(0.25)
    a0 = _site(shapes[0], "left")
    _seg(slide, (x + cw, a0[1]), a0, end=(shapes[0], "left"), arrow=True, name="移す順")
    a1 = _site(shapes[-1], "right")
    _seg(slide, a1, (x + w - cw, a1[1]), begin=(shapes[-1], "right"), arrow=True, name="移す順")
    if m["others"]:
        oy = y + body + Inches(0.12)
        textbox(slide, x, oy, w, Inches(0.28), "データのほかに移すもの", pt=pt - 1, bold=True, color=AI, name="ほかに移すもの")
        n = len(m["others"])
        ow = (w - Inches(0.15) * (n - 1)) // n
        oh = g["oh"] - Inches(0.32)
        for i, (k_, w_) in enumerate(m["others"]):
            box(slide, x + i * (ow + Inches(0.15)), oy + Inches(0.3), ow, oh, [{"t": k_, "bold": True, "pt": g["dpt"]}, {"t": w_, "pt": g["dpt"]}],
                pt=g["dpt"], fill=PAPER, line=MUTED, name="ほかに移すもの")
    return total


CUT_PER = 5   # 切り替えのタイムラインの 1 段に並べる数


def cutover_need(steps, w, pt):
    cw = w // CUT_PER
    tpt = max(MIN_PT, pt - 1)
    rows = []
    for r0 in range(0, len(steps), CUT_PER):
        seg = steps[r0:r0 + CUT_PER]
        th = max(text_h(s_["time"] + ("（判断）" if s_["judge"] else ""), cw - Inches(0.1), tpt, pad=0)
                 + text_h(s_["what"], cw - Inches(0.1), tpt, pad=0) + Inches(0.12) for s_ in seg)
        rows.append(Inches(0.3) + Inches(0.42) + th)
    return sum(rows) + Inches(0.12) * (len(rows) - 1), rows, cw, tpt


def draw_cutover(slide, steps, x, y, w, pt):
    """切り替えのタイムライン: 日付の帯 → 時刻の線（丸は作業・ひし形は判断）→ 時刻・すること。1 段に 5 つ。誰がは下の表。"""
    total, rows, cw, tpt = cutover_need(steps, w, pt)
    yy = y
    for ri, r0 in enumerate(range(0, len(steps), CUT_PER)):
        seg = steps[r0:r0 + CUT_PER]
        k = 0
        while k < len(seg):
            j = k
            while j + 1 < len(seg) and seg[j + 1]["day"] == seg[k]["day"]:
                j += 1
            box(slide, x + k * cw + Inches(0.03), yy, (j - k + 1) * cw - Inches(0.06), Inches(0.26), seg[k]["day"] or "日付なし",
                pt=tpt, fill=AI_TINT, line=None, bold=True, name="切り替えの日")
            k = j + 1
        ly = yy + Inches(0.3) + Inches(0.18)
        _seg(slide, (x, ly), (x + len(seg) * cw - Inches(0.05), ly), arrow=True, color=MUTED, name="時刻の向き")
        for i, s_ in enumerate(seg):
            cx = x + i * cw + cw // 2
            d = Inches(0.24) if s_["judge"] else Inches(0.14)
            box(slide, cx - d // 2, ly - d // 2, d, d, "", fill=AI if s_["judge"] else PAPER, line=AI if s_["judge"] else INK,
                shape=MSO_SHAPE.DIAMOND if s_["judge"] else MSO_SHAPE.OVAL, name="判断の時刻" if s_["judge"] else "作業の時刻")
            ty = ly + Inches(0.22)
            lines = [{"t": s_["time"] + ("（判断）" if s_["judge"] else ""), "bold": True, "pt": tpt},
                     {"t": s_["what"], "pt": tpt}]   # 誰がは下の表（枚の高さに収めるため図には出さない）
            th = rows[ri] - Inches(0.3) - Inches(0.42)
            box(slide, x + i * cw + Inches(0.04), ty, cw - Inches(0.08), th, lines, pt=tpt, fill=None, line=None,
                anchor=MSO_ANCHOR.TOP, name="切り替えの段")
        yy += rows[ri] + Inches(0.12)
    return total


def migtools_need(lanes, w, pt):
    """移行ツールの構成の図に要る高さ（EMU）と割り付け。"""
    flow = [ln for ln in lanes if ln["kind"] != "照合"]
    check = next((ln for ln in lanes if ln["kind"] == "照合"), {"tools": []})
    ew, gap = Inches(1.3), Inches(0.3)
    lw = (w - 2 * ew - gap * (len(flow) + 1)) // max(1, len(flow))
    tpt = max(MIN_PT, pt - 1)
    hs = {id(ln): [max(Inches(0.4), text_h(t["name"], lw - Inches(0.2), tpt)) for t in ln["tools"]] for ln in flow}
    body = max([Inches(0.4) + sum(h + Inches(0.08) for h in hs[id(ln)]) + Inches(0.06) for ln in flow] + [Inches(1.2)])
    names = "・".join(t["name"] for t in check["tools"])
    ch = max(Inches(0.45), text_h("照合: " + names, w - 2 * ew - Inches(0.4), tpt)) if names else 0
    return body + (ch + Inches(0.2) if ch else 0), {"flow": flow, "names": names, "ew": ew, "gap": gap, "lw": lw, "tpt": tpt,
                                                    "hs": hs, "body": body, "ch": ch}


def draw_migtools(slide, lanes, x, y, w, pt):
    """移行ツールの構成: いまのシステム → 抽出 → 変換 → 投入 → 新しいシステム の段にツールを並べ、照合は下の段で両端を突き合わせる。"""
    total, g = migtools_need(lanes, w, pt)
    ew, gap, lw, tpt, body = g["ew"], g["gap"], g["lw"], g["tpt"], g["body"]
    mid = y + body // 2
    src = box(slide, x, mid - Inches(0.35), ew, Inches(0.7), "いまのシステム", pt=tpt, fill=PAPER, line=INK, name="移行元")
    dst = box(slide, x + w - ew, mid - Inches(0.35), ew, Inches(0.7), "新しいシステム", pt=tpt, fill=AI_TINT, line=AI, name="移行先")
    prev = src
    for i, ln in enumerate(g["flow"]):
        lx = x + ew + gap + i * (lw + gap)
        lane = box(slide, lx, y, lw, body, "", fill=None, line=MUTED, name=f"移行ツールの段:{ln['kind']}")
        textbox(slide, lx, y + Inches(0.04), lw, Inches(0.3), ln["kind"], pt=pt, bold=True, align=PP_ALIGN.CENTER, name="段の名前")
        yy = y + Inches(0.4)
        if not ln["tools"]:
            textbox(slide, lx, yy, lw, Inches(0.3), "ツールが無い", pt=tpt, color=MUTED, align=PP_ALIGN.CENTER, name="ツールが無い")
        for t, h in zip(ln["tools"], g["hs"][id(ln)]):
            box(slide, lx + Inches(0.1), yy, lw - Inches(0.2), h, t["name"], pt=tpt, fill=PAPER, line=AI, name="移行ツール")
            yy += h + Inches(0.08)
        _seg(slide, _site(prev, "right"), (lx, mid), begin=(prev, "right"), arrow=True, name="データの流れ")
        prev = lane
    _seg(slide, _site(prev, "right"), _site(dst, "left"), begin=(prev, "right"), end=(dst, "left"), arrow=True, name="データの流れ")
    if g["names"]:
        cy = y + body + Inches(0.2)
        chk = box(slide, x + ew + Inches(0.2), cy, w - 2 * ew - Inches(0.4), g["ch"], "照合: " + g["names"], pt=tpt, fill=PAPER, line=AI,
                  name="照合のツール")
        for end, side in ((src, "left"), (dst, "right")):
            ex, ey = _site(end, "bottom")
            cx_, cy_ = _site(chk, side)
            _seg(slide, (ex, ey), (ex, cy_), begin=(end, "bottom"), dash=True, color=MUTED, name="照合で突き合わせる")
            _seg(slide, (ex, cy_), (cx_, cy_), end=(chk, side), arrow=True, dash=True, color=MUTED, name="照合で突き合わせる")
    return total


PLAN_FIGS = {   # 対応表の figure → (要る高さ, 描く)。tools/plan_docs.py のモデル
    "v_model": (lambda PD, src, w, pt: vmodel_need(PD.v_model(src), w, pt)[0] if PD.v_model(src)["rows"] else 0,
                lambda PD, s, src, x, y, w, pt: draw_vmodel(s, PD.v_model(src), x, y, w, pt)),
    "migration": (lambda PD, src, w, pt: migration_need(PD.migration_model(src), w, pt)[0] if PD.migration_model(src)["data"] else 0,
                  lambda PD, s, src, x, y, w, pt: draw_migration(s, PD.migration_model(src), x, y, w, pt)),
    "cutover": (lambda PD, src, w, pt: cutover_need(PD.cutover_model(src), w, pt)[0] if PD.cutover_model(src) else 0,
                lambda PD, s, src, x, y, w, pt: draw_cutover(s, PD.cutover_model(src), x, y, w, pt)),
    "mig_tools": (lambda PD, src, w, pt: migtools_need(PD.MD.tools_model(src), w, pt)[0] if any(ln["tools"] for ln in PD.MD.tools_model(src)) else 0,
                  lambda PD, s, src, x, y, w, pt: draw_migtools(s, PD.MD.tools_model(src), x, y, w, pt)),
}


def dflow_layout(plan, kind, w, pt):
    """開発計画の図（工程の流れ・環境の分け方・変更の流れ。HTML の diagrams._fig_dev と同じ並び）の寸法。"""
    import pj_manage as PM
    d = PM.dev_flow(kind, plan, name=lambda v: fmt_cell(named(v)))
    boxes = d["boxes"]
    n = max(1, len(boxes))
    cols = n if n <= PM.DEV_ROW_MAX else (n + 1) // 2   # 2 段に分ける（HTML の diagrams._fig_dev と同じ）
    gap = Inches(0.32 if cols <= 5 else 0.24)
    bw = int((w - gap * (cols - 1)) / cols)
    spt = max(MIN_PT, pt - 2)
    h = max([text_h(b["head"], bw - Inches(0.1), pt) + (text_h(b["sub"], bw - Inches(0.1), spt) if b["sub"] else 0) + Inches(0.08)
             for b in boxes] or [0])
    h = max(h, Inches(0.6))
    under = ["\n".join(b["under"]) for b in boxes]
    uh = max([text_h(u, bw, spt) for u in under if u] or [0])
    skip = Inches(0.26) if any(b["dashed"] for b in boxes) else 0
    step = skip + h + Inches(0.06) + uh   # 1 段の高さ
    rows = (n + cols - 1) // cols
    total = step * rows + Inches(0.1) * (rows - 1)
    return {"boxes": boxes, "cols": cols, "gap": gap, "bw": bw, "h": h, "under": under, "uh": uh, "spt": spt, "skip": skip,
            "step": step + Inches(0.1), "total": total}


def dflow_need(plan, kind, w, pt):
    m = dflow_layout(plan, kind, w, pt)
    return m["total"] if m["boxes"] else 0


def draw_dflow(slide, plan, kind, x, y, w, pt):
    """箱を左から右へ。必要なときだけ使う箱（破線）は本線から外し、本線の矢印はその上を通す。"""
    m = dflow_layout(plan, kind, w, pt)
    if not m["boxes"]:
        return 0
    shapes, cols = [], m["cols"]
    xs = [x + (i % cols) * (m["bw"] + m["gap"]) for i in range(len(m["boxes"]))]
    ys = [y + (i // cols) * m["step"] for i in range(len(m["boxes"]))]   # 段の上端
    for i, b in enumerate(m["boxes"]):
        top = ys[i] + m["skip"]
        body = [{"t": b["head"], "pt": pt, "bold": True}] + ([{"t": b["sub"], "pt": m["spt"]}] if b["sub"] else [])
        shapes.append(box(slide, xs[i], top, m["bw"], m["h"], body, pt=pt, fill=PAPER, line=MUTED if b["dashed"] else AI,
                          dash=b["dashed"], line_w=1.5, name=f"{'版' if kind == 'doc_versions' else '開発'}の箱:{i + 1}"))
        if m["under"][i]:
            textbox(slide, xs[i], top + m["h"] + Inches(0.06), m["bw"], m["uh"], m["under"][i], pt=m["spt"], color=INK, name="箱の下の文")
    main = [i for i, b in enumerate(m["boxes"]) if not b["dashed"]]
    for a, b in zip(main, main[1:]):
        if a // cols != b // cols:   # 段をまたぐ線は引かない（番号が順を示す）
            continue
        if b == a + 1:
            _seg(slide, _site(shapes[a], "right"), _site(shapes[b], "left"), begin=(shapes[a], "right"), end=(shapes[b], "left"),
                 arrow=True, name="次の箱へ")
        else:
            xa, xb, top = xs[a] + m["bw"] // 2, xs[b] + m["bw"] // 2, ys[a] + m["skip"]
            _seg(slide, (xa, top), (xa, ys[a] + Inches(0.06)), name="次の箱へ")
            _seg(slide, (xa, ys[a] + Inches(0.06)), (xb, ys[a] + Inches(0.06)), name="次の箱へ")
            _seg(slide, (xb, ys[a] + Inches(0.06)), (xb, top), arrow=True, name="次の箱へ")
    for i, b in enumerate(m["boxes"]):
        if b["dashed"] and i % cols:
            _seg(slide, _site(shapes[i - 1], "right"), _site(shapes[i], "left"), begin=(shapes[i - 1], "right"), end=(shapes[i], "left"),
                 arrow=True, dash=True, color=MUTED, name="必要なときの道")
    return m["total"]


def manage_source(root, sec) -> dict:
    """運営の枚の原本。PJ 計画の原本には PJ 開始前の取り決めを添える（文書の HTML と同じ。tools/kickoff.py の attach）。"""
    import kickoff
    src = load_yaml(root, sec["source"]) or {}
    if isinstance(src, dict) and pathlib.PurePosixPath(sec["source"]).name == "plan.yaml":
        ko = kickoff.load(root)
        src = kickoff.attach({sec["source"]: dict(src), kickoff.FILE: ko})[sec["source"]] if ko else src
    return src


def title_count(part: str, src: dict, tables: list) -> int:
    """運営の枚の題の {n}。ふつうは最初の表の行の数。コミュニケーションは連絡と報告の行の数（添えた取り決めの表を数えない）。"""
    if part == "communication":
        import pj_manage as PM
        return len(PM.section_rows("communication", "channels", src)) if isinstance(src, dict) else 0
    return len(tables[0][2]) if tables else 0


def r_manage(deck, root, sec):
    """PJ の目標と達成基準・PJ の運営の 1 つの節・決定の記録の要約を、文＋表（＋図）の枚にする。
    各枚の上に「何を言いたいか・どう読むか」の文（節の lead）を置く。入らない表は次の枚へ（続き）。"""
    import pj_manage as PM
    part = sec["part"]
    PM.use_origins(root)   # 文書管理のフォルダ構成は案件の目録から、開発計画の環境はインフラ方針から
    src = manage_source(root, sec)
    PD = None
    if sec.get("module") == "plan_docs":   # 全体テスト計画・移行計画（tools/plan_docs.py。kind は test か migration）
        import plan_docs as PD
        READ.add(sec["source"])
        reqs = {k: load_yaml(root, f"docs/01-requirements/{d}/{k}.yaml") for d, k in
                (("02-business", "business-requirements"), ("03-system", "nonfunctional-requirements"))}
        if sec["kind"] == "migdesign":   # 移行設計書: 移行計画・対応表・移行ツールの設計・エンティティも読む（tools/mig_design.py）
            import mig_design as MD
            for k, rel in (("migration-plan", MD.PLAN_FILE), ("migration-mapping", MD.MAP_FILE), ("migration-tools", MD.TOOLS_FILE)):
                reqs[k] = load_yaml(root, rel) if find_source(root, rel) else None
            reqs["_entities"] = MD.load_entities(root)
        parts = PD.section_parts(sec["kind"], part, src, data=reqs)
    elif part == "project_goals":
        parts = PM.goal_parts(src)
        import plan_docs   # 品質の目標の要約と全体テスト計画書への参照（オーナー 2026-12-20 昼）
        tp = load_yaml(root, plan_docs.TEST_FILE) if find_source(root, plan_docs.TEST_FILE) else None
        if isinstance(tp, dict) and isinstance(tp.get("quality"), dict):
            nf = load_yaml(root, "docs/01-requirements/03-system/nonfunctional-requirements.yaml")
            qn = plan_docs.quality_note(tp, {"nonfunctional-requirements": nf})
            parts = parts + ([("note", qn)] if qn else [])
    elif part == "decisions":
        parts = PM.decision_summary_parts(src)
    else:
        parts = PM.section_parts(part, src)
    if part == "documents":   # フォルダ構成は段のフォルダを工程の 1 行にまとめる（段ごとの行は文書の表）
        parts = [("table", p[1], PM.slide_layout_rows(p[2])) if p[0] == "table" and k and parts[k - 1] == ("h", "フォルダ構成と配置") else p
                 for k, p in enumerate(parts)]
    # 読み方の文: 対応表の節に lead があれば、それを冒頭の文として描く（render の with_lead）ので、ここでは描かない（二重にしない）
    lead = "" if sec.get("lead") else next((p[1] for p in parts if p[0] == "lead"), "")
    lead = LB.end_maru(lead) if lead else ""   # 冒頭の文は「。」で終える（131）
    texts, tables, cur_h = [], [], None
    for p in parts:
        if p[0] in ("p", "note", "empty"):
            texts.append((p[0] != "empty", LB.end_maru(human(str(p[1])))))   # (段落の箇条書きにするか, 文)
        elif p[0] == "list":
            texts += [(True, LB.end_maru(human(str(x)))) for x in p[1] if x]
        elif p[0] == "h":
            cur_h = p[1]
        elif p[0] == "table" and p[2]:   # 根拠の列は文書の名前と節・番号（「決定の記録 No.1」。オーナー 2026-12-20）
            keep = [j for j, c in enumerate(p[1]) if not (PD and c in PD.ID_COLS)]   # ID だけの列は名前に置き換わって重なるので出さない
            rows = [[(ref_text(deck, r[j]) if str(p[1][j]) in REFS.REF_LABELS else None) or fmt_cell(named(r[j])) for j in keep]
                    for r in p[2]]
            tables.append((cur_h, [p[1][j] for j in keep], rows))
            cur_h = None
    n_first = title_count(part, src, tables)
    total = PM.decision_summary(src)["total"] if part == "decisions" else n_first
    title = _fill_title(sec.get("title") or (PD.TITLES[sec["kind"]].get(part, part) if PD else PM.TITLES.get(part, part)), [[]] * n_first, total)
    width = W - 2 * MARGIN
    pt, tpt = SIZES["body"] - 2, SIZES["table"]
    room_bottom = TABLE_ROOM
    pages = []   # 各枚: [(上端の y, "text", 文, pt, 色) | (y, "fig") | (y, "table", 見出し, 列, 行, 列の幅, 見出しの高さ)]。置く所は割り付けで決め、描くときはそのまま使う
    lead_h = text_h(lead, min(width, cap_w(pt)) - Inches(0.08), pt, pad=Inches(0.06)) if lead else 0
    with_lead_ = BODY_TOP + (lead_h + Inches(0.12) if lead else 0)
    nxt = sec.get("lead_next") or lead   # 2 枚目からの冒頭の文（lead_next があれば短い 1 行にして、表を置く所を空ける）
    next_h = text_h(nxt, min(width, cap_w(pt)) - Inches(0.08), pt, pad=Inches(0.06)) if nxt else 0
    fresh = BODY_TOP + (next_h + Inches(0.12) if nxt else 0)   # 2 枚目から本文を置き始める高さ

    heads_ = []   # 各枚の冒頭の文の行の数（0 か 1）

    def new_page():
        t, y = (nxt, fresh) if pages else (lead, with_lead_)
        pages.append([(BODY_TOP, "text", t, pt, AI, False)] if t else [])
        heads_.append(1 if t else 0)
        return y

    def busy():
        return len(pages[-1]) > heads_[-1]
    y = new_page()
    for bul, t in texts:
        h = text_h(t, min(width, cap_w(pt - 1)) - Inches(0.08) - (bullet_indent(pt - 1) if bul else 0), pt - 1, pad=Inches(0.06))
        if y + h > room_bottom and busy():
            y = new_page()
        pages[-1].append((y, "text", t, pt - 1, INK, bul))
        y += h
    fig = sec.get("figure")
    nodes = None
    if fig == "escalation":
        import diagrams as DG
        st = load_yaml(root, "docs/01-requirements/02-business/stakeholders.yaml") or {}
        shs_ = {str(x.get("id")): x for x in (st.get("items") or []) if isinstance(x, dict)}
        nodes = PM.escalation_org(src, st, side_of=DG.side_of,   # 人は体制図と同じ短い呼び名（label か role）
                                  name=lambda k: str(shs_[k].get("label") or shs_[k].get("role") or k) if k in shs_ else fmt_cell(named(k)))
        nodes = nodes if nodes["edges"] else None
        fh = esc_need(nodes, width, SIZES["box"]) if nodes else 0
    elif fig == "doc_review":
        fh = doc_need(width, SIZES["box"]) if PM.has_management(src) else 0
    elif fig in ("change_flow", "issue_flow", "risk_flow", "review_flow"):   # 課題管理・リスク管理の流れ（オーナー指摘 98）
        fh = mflow_need(src, part, width, SIZES["box"])
    elif fig in PM.DEV_FIGS:   # 開発計画の図（工程・環境・変更の流れ）
        fh = dflow_need(src, fig, width, SIZES["box"])
    elif fig in PLAN_FIGS and PD:
        fh = PLAN_FIGS[fig][0](PD, src, width, SIZES["box"])
    else:
        fh = 0
    if fh:
        if y + Inches(0.1) + fh > FIG_BOTTOM and busy():
            y = new_page()
        pages[-1].append((y + Inches(0.1), "fig"))
        y += Inches(0.1) + fh + Inches(0.2)
    for head, cols, rows in tables:
        tpt_ = tpt
        widths = _auto_widths(cols, rows, width, tpt_)
        hh = text_h(head, width, pt, pad=Inches(0.04)) if head else 0
        need = lambda rs, w_=None, p_=None: hh + int(table_height(rs, w_ or widths, width, p_ or tpt_) * ROW_SCALE)  # noqa: E731
        rest = list(rows)
        only_text = busy() and all(el[1] == "text" for el in pages[-1])
        if only_text and y + need(rest) > room_bottom and fresh + need(rest) <= room_bottom:
            # 文だけの枚の後ろに、1 枚に入る表を送ると前の枚がほぼ空になる（試しの指摘 9a）。字を 1 段ずつ下げて同じ枚に収める
            for p_ in range(tpt - 1, MIN_PT - 1, -1):
                w_ = _auto_widths(cols, rows, width, p_)
                if y + need(rest, w_, p_) <= room_bottom:
                    tpt_, widths = p_, w_
                    break
        if busy() and y + need(rest) > room_bottom and fresh + need(rest) <= room_bottom:   # 次の枚なら割らずに入る表は、割らずに送る
            y = new_page()
        ws_ = col_ws(width, widths, tpt_)
        cap = lambda y_: (room_bottom - y_ - hh) / ROW_SCALE - HEAD_H  # noqa: E731  この高さから置くとき、行に使える高さ
        sizes = split_rows([row_height(r, ws_, tpt_) for r in rest], cap(fresh), first=cap(y), can_skip=busy())
        small = one_page_pt(rest, sizes, tpt_, cap(fresh), width, lambda p_: _auto_widths(cols, rows, width, p_))
        if small != tpt_:
            tpt_, widths = small, _auto_widths(cols, rows, width, small)
            sizes = split_rows([row_height(r, col_ws(width, widths, small), small) for r in rest], cap(fresh), first=cap(y), can_skip=busy())
        for i_, k in enumerate(sizes):
            if i_:
                if sizes[i_ - 1]:
                    head = (head or "").removesuffix("（続き）") + "（続き）"
                y = new_page()
            if k:   # 0 は、図・文の下に下限の行が入らず次の枚の頭から始める
                chunk, rest = rest[:k], rest[k:]
                pages[-1].append((y, "table", head, cols, chunk, widths, hh, tpt_))
                y += need(chunk) + Inches(0.12)
    for i, pg in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{i + 1}/{len(pages)}）" if i == 0 else f"{title}（続き {i + 1}/{len(pages)}）")
        s = deck.add("図・表", t, covers=sec.get("covers") if i == 0 else None, detail=sec.get("detail"), note=sec.get("note"),
                     source=sec.get("source_label"))
        for el in pg:
            yy = el[0]
            if el[1] == "text":
                _, _, txt, tpt_, col, bul = el
                tw_ = min(width, cap_w(tpt_))   # 文は 1 行 LB.BODY_MAX 字まで（オーナー指摘 115。割り付けと同じ幅）
                ind = bullet_indent(tpt_) if bul else 0
                h = text_h(txt, tw_ - Inches(0.08) - ind, tpt_, pad=Inches(0.06))
                lead_ = col == AI   # 節の読み方の文。色はほかの冊・節の冒頭の文とそろえる
                tb_ = textbox(s, MARGIN, yy, tw_, h, txt, pt=tpt_, color=INK if lead_ else col, name="冒頭の文" if lead_ else "箇条書き", indent=ind)
                if bul:
                    for q in tb_.text_frame.paragraphs:
                        _bullet(q, tpt_)
            elif el[1] == "fig":
                if fig == "escalation" and nodes:
                    draw_escalation(s, nodes, MARGIN, yy, width, SIZES["box"])
                elif fig == "doc_review":
                    draw_doc_review(s, src, MARGIN, yy, width, SIZES["box"])
                elif fig in ("change_flow", "issue_flow", "risk_flow", "review_flow"):
                    draw_mflow(s, src, part, MARGIN, yy, width, SIZES["box"])
                elif fig in PM.DEV_FIGS:
                    draw_dflow(s, src, fig, MARGIN, yy, width, SIZES["box"])
                elif fig in PLAN_FIGS and PD:
                    PLAN_FIGS[fig][1](PD, s, src, MARGIN, yy, width, SIZES["box"])
            elif el[1] == "table":
                _, _, head, cols, chunk, widths, hh, tpt_ = el
                if head:
                    textbox(s, MARGIN, yy, width, hh, head, pt=pt, bold=True, color=AI, name="表の見出し")
                    yy += hh
                emph = {(ri, cj) for ri, r in enumerate(chunk) for cj, v in enumerate(r) if isinstance(v, str) and v.startswith("TBD")}
                table(s, MARGIN, yy, width, cols, chunk, widths, pt=tpt_, emph=emph)


# ---------------------------------------------------------------- 機能要件を業務単位に・画面の遷移図（オーナー指摘 2026-12-20）
import req_model as RM  # noqa: E402  （HTML・Excel・spec_check と同じ組み立て）


def by_process(root, sec, items):
    """機能要件の行に _process（業務の名前の並び。複数の業務にまたがる機能は全部）を足し、最初の業務の順 → 原本の順に並べる。
    業務は 機能要件 → 業務要件（br）→ 業務（process）でたどる。sec の by_process は業務要件の YAML。"""
    br = load_yaml(root, sec["by_process"]) or {}
    fr = {"items": [it for it in items if isinstance(it, dict)]}
    fps = RM.fn_processes(fr, br)
    names = RM.process_names(br)
    rank = {b: i for i, b in enumerate(names)}
    pos = {id(it): i for i, it in enumerate(items)}
    for it in items:
        ps = fps.get(str(it.get("id")), [])
        it["_process"] = [names.get(b, b) for b in ps] or ["（業務が引けない）"]
        it["_process_rank"] = rank.get(ps[0], len(rank)) if ps else len(rank) + 1
        READ.add(sec["by_process"])
    return sorted(items, key=lambda it: (it["_process_rank"], pos[id(it)]))


def len_fill(root, sec, text):
    """題の {len:欄}（原本のその欄の行の数。消した行は数えない。例 {len:screens} = 画面一覧の画面の数）。"""
    if "{len:" not in str(text):
        return text
    d = load_yaml(root, sec["source"]) or {}
    return re.sub(r"\{len:([^}]+)\}", lambda m_: str(len(RM.live(RM.rows(d, m_[1])))), str(text))


SF_GX, SF_GY = Inches(0.5), Inches(0.24)   # 画面の遷移図: 列の間（縦の通り道）・段の間（横の通り道）


def _sf_box_text(s):
    ty = RM.stype(s)
    return [{"t": str(s.get("label") or s.get("name") or s.get("id")), "bold": True},
            {"t": f"［{ty or '種類 未定'}］ {s.get('id')}", "muted": True}]


def screen_flow_plan(scs, edges, room_w, room_h, pt=10):
    """画面の遷移図を枚に分けて配置する。返す: [(画面の並び, 箱 {id: (x, y)}, 線, 箱の幅, 箱の高さ)]（座標は図の左上から）。
    1 枚に入る段の数を超えるときは、ログイン・メニューの下の枝ごとに枚を分ける（ログイン・メニューは枚ごとに描く）。"""
    by = {str(s["id"]): s for s in scs}
    ids = list(by)
    layer = RM.screen_layers(scs, edges)
    ncol = max(layer.values()) + 1 if layer else 1
    bw = min(Inches(2.3), int((room_w - (ncol - 1) * SF_GX) / max(ncol, 1)))
    bh = max(Inches(0.5), max(sum(text_h(line_text(l_), bw - Inches(0.12), pt, pad=0) for l_ in _sf_box_text(s)) + Inches(0.1) for s in scs))
    max_rows = max(1, int((room_h - SF_GY) // (bh + SF_GY)))
    types = {i: RM.stype(by[i]) for i in ids}
    pages = RM.flow_pages(ids, types, edges, layer, max_rows)
    out = []
    for pg in pages:
        sel = set(pg)
        sub = [by[i] for i in pg]
        es = [e for e in edges if e["from"] in sel and e["to"] in sel]
        ly = RM.screen_layers(sub, es)
        grid = RM.flow_grid(pg, es, ly)
        nc = max(k for k, _ in grid.values()) + 1
        bw_ = min(Inches(2.6), int((room_w - (nc - 1) * SF_GX) / nc))
        boxes, routes = RM.flow_routes(grid, es, bw=bw_, bh=bh, gx=SF_GX, gy=SF_GY)
        out.append((pg, boxes, routes, bw_, bh))
    return out


def r_screen_flow(deck, root, sec):
    """想定の画面の遷移図: ログイン → メニュー → 検索と一覧 → 照会 → 登録・更新 の順に左から列を作り、遷移を矢印で結ぶ。
    原本の遷移先（to）は実線、種類から推した遷移は破線（推定）。線は列の間・段の間だけを通り、箱を横切らない。戻る遷移は描かない。"""
    d = load_yaml(root, sec["source"]) or {}
    scs = [s for s in RM.live(RM.rows(d, sec.get("path", "screens"))) if s.get("id")]
    if not scs:
        s = deck.add("本文", f"{sec.get('label', '画面の遷移（想定）')}: 原本がまだ無い", covers=sec.get("covers"), detail=sec.get("detail"),
                     source=sec.get("source_label"))
        body_text(s, ["画面一覧（SC-NN）が無い。画面と遷移先を書くと、画面の遷移図が出る"])
        return
    READ.add(sec["source"])
    edges = RM.screen_edges(scs)
    n_inf = sum(1 for e in edges if e["inferred"])
    room_w, room_h = W - 2 * MARGIN, FIG_BOTTOM - BODY_TOP
    plan = screen_flow_plan(scs, edges, room_w, room_h)
    n_back = sum(1 for _, _, rs, _, _ in plan for r in rs if r["back"])
    note = ("凡例: 実線は記載した遷移先、破線は遷移先の記載が無く画面の種類から推した遷移（推定）。藍の塗りはログイン・メニュー"
            + (f"。戻る遷移 {n_back} 本は描いていない" if n_back else "") + "。画面の項目と細かな遷移は設計で決める")
    by = {str(s["id"]): s for s in scs}
    for k, (pg, boxes, routes, bw, bh) in enumerate(plan):
        t = f"画面の遷移（想定）: 画面 {len(scs)}・遷移 {len(edges)}" + (f"（うち推定 {n_inf}）" if n_inf else "")
        if len(plan) > 1:   # メニューごとに枚を分けた。題にどのメニューからかを書く
            menus = [str(by[i].get("label") or by[i].get("name")) for i in pg if RM.stype(by[i]) == "メニュー"]
            t = (t + "。" if k == 0 else "画面の遷移（想定・続き）: ") + ("・".join(menus) or "その他の画面") + f"から（{k + 1}/{len(plan)}）"
        sel = set(pg)
        outs = [e for e in edges if e["from"] in sel and e["to"] not in sel   # 枚をまたぐ遷移（行き先が別の枚）は注記に名前で書く
                and RM.stype(by[e["from"]]) not in RM.HUB_TYPES]                # ログイン → 別のメニュー は枚ごとに描くので除く
        nm = lambda i: str(by[i].get("label") or by[i].get("name") or i)  # noqa: E731
        moves = [f"{nm(e['from'])} → {nm(e['to'])}" for e in outs]
        pnote = note + ("。別の枚へ続く遷移: " + "、".join(moves) if moves else "")
        band = (f"詳細: {detail_text(sec['detail'])}　｜　" if sec.get("detail") else "") + note_line(pnote)
        later = moves and est_lines(band, W - 2 * MARGIN - Inches(0.08), SIZES["note"], "") > 2   # 下の帯は 2 行まで。入らなければ次の枚へ送る
        if later:
            pnote = note + "。別の枚へ続く遷移は次の枚に示す"
        s = deck.add("図・表", t, covers=sec.get("covers") if k == 0 else None, detail=sec.get("detail"), note=pnote, source=sec.get("source_label"))
        x0, y0 = MARGIN, BODY_TOP
        shapes = {}
        for i, (x, y) in boxes.items():
            sc = by[i]
            hub = RM.stype(sc) in RM.HUB_TYPES
            st = dict(STYLE["system" if hub else ("tbd" if "未決" in str(sc.get("name")) else "node")])
            shapes[i] = box(s, x0 + x, y0 + y, bw, bh, _sf_box_text(sc), pt=10, name=f"画面遷移:{i}", **st)
        for r in routes:
            if r["back"] or len(r["pts"]) < 2:
                continue
            pts = [(x0 + px, y0 + py) for px, py in r["pts"]]
            n = len(pts) - 1
            # 箱へ入る高さを分けた線（同じ箱へ 2 本以上）は、辺の中央へ貼ると端が中央へ動いて斜めになるので貼らない
            mid = abs(r["pts"][-1][1] - (boxes[r["to"]][1] + bh / 2)) < 1
            for j in range(n):
                _seg(s, pts[j], pts[j + 1], (shapes[r["from"]], "right") if j == 0 else None,
                     (shapes[r["to"]], "left") if j == n - 1 and mid else None,
                     arrow=j == n - 1, dash=r["inferred"], name=f"線:{r['from']}→{r['to']}（{j + 1}/{n}）")
        if later:
            s2 = deck.add("本文", f"画面の遷移（想定・続き）: 別の枚へ続く遷移 {len(moves)} 本", detail=sec.get("detail"), source=sec.get("source_label"))
            body_text(s2, moves)


RENDERERS = {"master_schedule": r_master_schedule, "tally": r_tally, "gates": r_gates, "wbs": r_wbs, "checklist_map": r_checklist_map, "org": r_org, "arch": r_arch, "table": r_table, "item_tables": r_item_tables, "matrix": r_matrix, "compare": r_compare, "flow": r_flow,
             "money": r_money, "nfr_grade": r_nfr, "bullets": r_bullets, "appendix": r_appendix, "guide_map": r_guide_map,
             "points": r_points, "screens": r_screens, "states": r_states, "manage": r_manage}
RENDERERS["screen_flow"] = r_screen_flow


def r_system_flow(deck, root, sec):
    """システム化業務フロー（誰が・どのシステムを使うか。全体 = 業務の単位。tools/system_flow.py）: 図の枚と、対の表の枚。"""
    import diagrams as DG
    import system_flow as SF
    data = {pathlib.PurePosixPath(p).stem: load_yaml(root, p) or {} for p in [sec["source"], *(sec.get("with") or [])]}
    DG.set_people(data)
    m = SF.overview_model(data, SF.Refs(data, "req"))
    lab = sec.get("label") or TYPE_LABEL[sec["type"]]
    if not m:
        s = deck.add("本文", lab, covers=sec.get("covers"), detail=sec.get("detail"))
        box(s, MARGIN, BODY_TOP, W - 2 * MARGIN, Inches(1.2), "業務の手順の流れがまだ無い", dash=True)
        return
    width = W - 2 * MARGIN
    # 上部の文は、続く業務と随時の業務の段の数（データから）。凡例は文の右の同じ行に置き、図は文のすぐ下から、下の文書の名前・頁の線の手前まで使う
    top, _ = deck.lead or (BODY_TOP, 0)
    for short in (False, True):
        lead = SF.overview_lead(m, short)
        lead_w = label_w(lead, LEAD_PT) + Inches(0.2)
        pages = SF.layout(m, SF.OVERVIEW_H, width / Pt(1), lead_w=lead_w / Pt(1) + 4)
        if all(p["legend_at"]["items"][0][0] * Pt(1) >= lead_w for p in pages if p["legend_at"]["items"]):
            break
    keep = deck.lead, deck.lead_text, deck.lead_w
    title = f"{lab}: {count_of(len(m['bands']), '業務')}で、誰がどのシステムを使うか"
    for page in pages:
        if page["pages"] > 1:   # 分けた枚は、題も文もその枚の中身を言う。凡例の位置は、どの枚でも文の長さによらず同じ
            words, lead = SF.page_words(m, page)
            title, lead_w = f"{lab}（{page['page']}/{page['pages']}）: {words}", Pt(SF.O_LEAD_W)
            page["legend_at"] = SF.legend_right(page["legend"], page["right"], SF.O_LEAD_W + 4)
        deck.lead, deck.lead_text, deck.lead_w = (top, text_h(lead, lead_w - Inches(0.08), LEAD_PT, pad=Inches(0.1))), lead, lead_w
        s = deck.add("図・表", title, covers=sec.get("covers"))   # 詳しい流れの場所は対の表の枚に書く
        SF.draw_pptx(sys.modules[__name__], s, page, int(MARGIN + (width - Pt(page["w"])) / 2), top)
    deck.lead, deck.lead_text, deck.lead_w = keep
    cols = SF.cols_for(m)
    wide = {"bp": 1.4, "who": 4.0, "func": 3.0, "ext": 2.0, "detail": 1.6}
    table = SF.table_rows(data, m)
    rows = [[r[k] for k, _ in cols] for r in table]
    note = SF.missing_note(table)
    lead_table(deck, f"{lab}の対の表（業務ごと）",
               "図の業務を 1 行ずつにした。担当の作業・システムがすること・外部の相手は省かずに全部を並べた。" + (f"{note}。" if note else "")
               + "".join(f"{x}。" for x in m["notes"]),
               [t for _, t in cols], rows, [wide[k] for k, _ in cols], detail=sec.get("detail"), covers=sec.get("covers"))


RENDERERS["system_flow"] = r_system_flow
TYPE_LABEL["system_flow"] = "システム化業務フロー"
RENDERERS["business_overview"] = r_business_overview
TYPE_LABEL["screen_flow"] = "画面の遷移図"


# ---------------------------------------------------------------- 社内用の見積内訳（DOC-P90。オーナー指摘 2026-12-20「単金は内部の管理」）
# PJ 計画書（客先向け）には開発の金額のサマリと前提だけを出し、ここに規模 × 作業日数 → 工数、単金 → 金額、工程・役割ごとの内訳、
# 予備費・リスクの積み、計画値と算出の差と理由、前提と根拠を出す。原本は見積の原本 1 つ（tools/estimate.py の internal_model）。
EST_INTERNAL_PARTS = ("sizes", "rates", "by_phase", "by_role", "reserves", "pricing", "gap", "basis", "items")


def _yen(v) -> str:
    """単金・1 人日の単価（円のまま）。金額は EST.sen・EST.sen_yen。"""
    return "—" if v is None else fmt_cell(round(v), "money")


def _source_kind(basis: str) -> str:
    """根拠の種類: 引用（決定の記録・資料・URL）か自社か。"""
    b = str(basis or "")
    if not b:
        return "未記入"
    if "架空" in b:
        return "架空の目安（案件の値に直す）"
    if re.search(rf"{id_shapes.of('DC')}|https?://|出典|資料|料金表", b):
        return "引用"
    return "自社の判断"


def r_estimate_internal(deck, root, sec):
    e = load_yaml(root, sec["source"]["estimate"]) or {}
    pl = load_yaml(root, sec["source"]["plan"]) or {}
    m = EST.internal_model(e, pl)
    res = m["calc"]
    part = sec.get("part")
    det, src = sec.get("detail"), sec.get("source_label")
    if part not in EST_INTERNAL_PARTS:
        raise ValueError(f"estimate_internal の part は {EST_INTERNAL_PARTS} のどれか（{part}）")
    names = {str(t.get("key")): str(t.get("name") or t.get("key")) for t in EST.types_of(e)}
    dpm_ = EST.days_per_month(e)
    mh = EST.mm_head(dpm_)
    days_mm = lambda d: f"{EST.d1(d)} 人日（換算 {EST.mm(d, dpm_)} 人月）"
    if part == "sizes":
        rows = []
        for r in res["rows"]:
            ratio = r["size"] == "比率"
            size = f"他の作業の {r['qty'] * 100:g}%" if ratio else (EST.FIXED if r["size"] == EST.FIXED else f"{r['size']} {EST.d1(r['qty'])}")
            roles = "・".join(f"{k} {v * 100:g}%" if len(r["share"]) > 1 else k for k, v in r["share"].items()) or "—"
            rows.append([r["phase"], names.get(r["key"], r["key"]), size, "—" if ratio else EST.d1(r["unit_days"]), EST.d1(r["days"]),
                         EST.mm(r["days"], dpm_), roles])
        if not rows:
            s = deck.add("本文", "規模 × 作業日数 → 工数: 作業日数の標準がまだ無い", covers=sec.get("covers"), detail=det, source=src)
            body_text(s, ["作業の種類ごとの、規模の 1 単位あたりの日数がまだ無い。見積の原本に足すと、ここに規模 × 日数で工数を出す"])
            return
        paged_table(deck, f"規模 × 作業日数 → 工数: {len(rows)} 種類で {days_mm(res['days'])}（算出）",
                    ["工程", "作業の種類", "規模", "1 単位あたり（人日）", "工数（人日）", mh, "役割"], rows,
                    [1.6, 3.0, 1.7, 1.4, 1.2, 1.4, 1.9], ["l", "l", "l", "r", "r", "r", "l"], detail=det, source=src)
    elif part == "rates":
        rt = m["rates"]
        unit, dpm = str(rt.get("unit") or "人月"), EST.num(rt.get("days_per_month")) or 20
        rows = [[str(r.get("role")), _yen(EST.num(r.get("rate"))),
                 _yen(EST.num(r.get("rate")) / dpm if unit == "人月" and EST.num(r.get("rate")) is not None else EST.num(r.get("rate"))),
                 str(r.get("basis") or "—"), _source_kind(r.get("basis"))]
                for r in rt.get("roles") or [] if isinstance(r, dict)]
        paged_table(deck, f"役割ごとの単金: {len(rows)} 役割（1 {unit}・税抜。1 人月 = {EST.d1(dpm)} 人日）",
                    ["役割", f"単金（円／{unit}）", "1 人日あたり（円）", "根拠", "根拠の種類"], rows or [["—", "—", "—", "単金がまだ無い", "未記入"]],
                    [2, 2, 2, 3.4, 2.2], ["l", "r", "r", "l", "l"], detail=det, source=src)
    elif part == "by_phase":
        tot = res["amount"] or 0
        rows = [[k, EST.d1(v["days"]), EST.mm(v["days"], dpm_), EST.sen(v["amount"]), f"{v['amount'] / tot * 100:.1f}" if tot else "—"]
                for k, v in res["by_phase"].items()]
        rows.append(["合計（税抜）", EST.d1(res["days"]), EST.mm(res["days"], dpm_), EST.sen(tot), "100" if tot else "—"])
        big = max(res["by_phase"].items(), key=lambda kv: kv[1]["amount"]) if res["by_phase"] else ("—", {"amount": 0})
        paged_table(deck, f"工程ごとの工数と金額（算出）: 最も大きいのは「{big[0]}」の {EST.sen_yen(big[1]['amount'])}",
                    ["工程", "工数（人日）", mh, "金額（千円・税抜）", "構成比（%）"], rows, [3.6, 1.6, 2, 2.4, 1.2], ["l", "r", "r", "r", "r"],
                    detail=det, source=src)
    elif part == "by_role":
        rpd = EST.rate_per_day(e)
        rows = [[k, EST.d1(v["days"]), EST.mm(v["days"], dpm_), _yen(rpd.get(k)), EST.sen(v["amount"])] for k, v in res["by_role"].items()]
        rows.append(["合計（税抜）", EST.d1(res["days"]), EST.mm(res["days"], dpm_), "", EST.sen(res["amount"])])
        paged_table(deck, f"役割ごとの工数と金額（算出）: {len(res['by_role'])} 役割で {EST.sen_yen(res['amount'])}",
                    ["役割", "工数（人日）", mh, "1 人日あたり（円）", "金額（千円・税抜）"], rows, [2.4, 1.6, 2.2, 2, 2.4],
                    ["l", "r", "r", "r", "r"], detail=det, source=src)
        if res["problems"]:
            s = deck.add("本文", f"算出できなかったもの {len(res['problems'])} 件", detail=det, source=src)
            body_text(s, res["problems"])
    elif part == "reserves":
        rs_ = m["reserves"]
        if not rs_:
            s = deck.add("本文", "予備費・リスクの積み: まだ置いていない", covers=sec.get("covers"), detail=det, source=src)
            body_text(s, [f"開発の金額（計画値）は {EST.sen_yen(m['plan_amount'], '税抜')}。予備費とリスクの積みはまだ置いていない",
                          "見積の原本に予備費・リスクの積み（名前・種類・開発の金額に掛ける率か金額・根拠・関係するリスク）を足すと、ここに積み方と金額を出す"])
            return
        add = sum(r["amount"] or 0 for r in rs_)
        rows = [[r["name"], r["kind"], r["how"], EST.sen(r["amount"]), r["basis"] or "—", "・".join(r["risks"]) or "—"] for r in rs_]
        rows += [["開発の金額（計画値・税抜）", "", "", EST.sen(m["plan_amount"]), "", ""],
                 ["積みの合計", "", "", EST.sen(add), "", ""],
                 ["社内の見込み（計画値 + 積み）", "", "", EST.sen(m["plan_amount"] + add), "", ""]]
        paged_table(deck, f"予備費・リスクの積み: {len(rs_)} 件で {EST.sen(add)}（千円・計画値の {add / m['plan_amount'] * 100:.1f}%）" if m["plan_amount"]
                    else f"予備費・リスクの積み: {len(rs_)} 件で {EST.sen_yen(add)}",
                    ["名前", "種類", "積み方", "金額（千円）", "根拠", "関係するリスク"], rows, [2.6, 1.2, 2.2, 1.8, 3.2, 1.6],
                    ["l", "l", "l", "r", "l", "l"], detail=det, source=src,
                    note="積みは客先向けの見積（PJ 計画書）の金額に入れない。社内の見込みとして管理する")
    elif part == "pricing":   # 利益率・原価・提示額の目安（PJ 開始前の取り決めの社内の見積。backlog 116）
        pr = m.get("pricing") or []
        if not pr:
            s = deck.add("本文", "利益率と提示額の目安: まだ置いていない", covers=sec.get("covers"), detail=det, source=src)
            body_text(s, ["見積の原本の社内の節 pricing に利益率の想定（margin_rate）と原価の割合（cost_ratio）を書くと、ここに原価・提示額の目安・今の金額との差を出す"])
            return
        rows = [[r["item"], EST.sen(r["amount"]) if r["amount"] is not None else "—", r["value"].rstrip("%") or "—", r["note"]] for r in pr]
        amount = {r["item"]: r["amount"] for r in pr}
        base, cost, add = (amount.get(k) for k in ("今の開発の金額（客先向け）", "原価", "予備費・リスクの積み"))
        exact = "。".join(x for x in (EST.exact_note([(r["item"], r["amount"]) for r in pr]),
                                     EST.sum_note([([cost, add, amount.get("今の金額での利益")], base)])) if x)
        gap_ = next((r["amount"] for r in pr if r["item"].startswith("差")), 0) or 0
        paged_table(deck, "利益率と提示額の目安: " + ("今の金額では想定の利益率に届かない" if gap_ > 0 else "今の金額で想定の利益率に届く"),
                    ["項目", "金額（千円・税抜）", "率（%）", "求め方"], rows, [3.2, 2.2, 1.2, 5.4], ["l", "r", "r", "l"], detail=det, source=src,
                    note="・".join(x for x in ("客先向けの金額（PJ 計画書）は変えない。差は社内で値付けを決めるための目安", exact) if x))
    elif part == "gap":
        rows = []
        for g in m["gap"]:
            if not any((g["plan_days"], g["calc_days"])):
                continue
            da = None if g["plan_amount"] is None or g["calc_amount"] is None else g["calc_amount"] - g["plan_amount"]
            rows.append([g["name"], EST.d1(g["plan_days"]), EST.mm(g["plan_days"], dpm_), EST.sen(g["plan_amount"]),
                         EST.d1(g["calc_days"]), EST.mm(g["calc_days"], dpm_), EST.sen(g["calc_amount"]),
                         ("+" if da and da > 0 else "") + EST.sen(da) if da is not None else "—", g["reason"] or "未記入"])
        d_all = res["amount"] - m["plan_amount"] if m["plan_amount"] else None
        rows.append(["合計", EST.d1(m["plan_days"]), EST.mm(m["plan_days"], dpm_), EST.sen(m["plan_amount"]),
                     EST.d1(res["days"]), EST.mm(res["days"], dpm_), EST.sen(res["amount"]),
                     ("+" if d_all and d_all > 0 else "") + EST.sen(d_all) if d_all is not None else "—", m["gap_total_reason"] or "未記入"])
        miss = sum(1 for r in rows if r[-1] == "未記入")
        paged_table(deck, f"計画値 {EST.sen_yen(m['plan_amount'])}と算出 {EST.sen_yen(res['amount'])}の差"
                    + (f"（理由の未記入 {miss} 行）" if miss else ""),
                    ["工程", "計画値（人日）", EST.mm_head(dpm_, "計画の"), "計画値（千円）", "算出（人日）", EST.mm_head(dpm_, "算出の"),
                     "算出（千円）", "差（千円）", "理由"], rows,
                    [1.7, 1.0, 1.3, 1.5, 1.0, 1.3, 1.5, 1.7, 2.3], ["l", "r", "r", "r", "r", "r", "r", "r", "l"], detail=det, source=src,
                    note="計画値は WBS ごとの工数の積み上げ × 1 人日の単価。算出は規模 × 作業日数 × 役割ごとの単金")
    elif part == "basis":
        rows = []
        for r in EST.size_rows(e):
            rows.append(["規模", f"{r.get('unit')} {EST.d1(EST._held(r))}", str(r.get("reason") or r.get("from") or "—"),
                         "自社の判断" if r.get("override") is not None else "引用（画面一覧・機能要件から数えた）"])
        wd = e.get("work_days") if isinstance(e.get("work_days"), dict) else {}
        if wd:
            rows.append(["作業日数の標準", f"{len(EST.types_of(e))} 種類", str(wd.get("basis") or "—"), _source_kind(wd.get("basis"))])
        for r in (m["rates"].get("roles") or []):
            if isinstance(r, dict):
                rows.append(["単金", str(r.get("role")), str(r.get("basis") or "—"), _source_kind(r.get("basis"))])
        if m["day_rate"]:
            rows.append(["1 人日の単価（計画値）", f"{_yen(m['day_rate'])} 円", "計画値（WBS ごとの見積の工数）に掛ける単価。見積の原本に置いた値",
                         "自社の判断"])
        for x in m["internal_notes"]:
            rows.append(["社内の前提", "", x, _source_kind(x)])
        sb = e.get("scope_basis") if isinstance(e.get("scope_basis"), dict) else {}
        rows.append(["承認の後に増えた分", "", str(sb.get("change_note") or EST.CHANGE_NOTE), "自社の判断（客先向けの前提にも出す）"])
        paged_table(deck, f"前提と根拠: {len(rows)} 件（引用 {sum(1 for r in rows if r[3].startswith('引用'))}・"
                    f"自社 {sum(1 for r in rows if r[3].startswith('自社'))}・架空 {sum(1 for r in rows if r[3].startswith('架空'))}）",
                    ["区分", "値", "根拠・出典", "根拠の種類"], rows, [2, 2, 5.6, 2.6], ["l", "l", "l", "l"], detail=det, source=src)
    elif part == "items":
        amounts = EST.item_amounts(e, pl)   # 行は千円の単位で、工程ごとの和が工程の金額と同じ
        rows = [[str(it.get("id") or "—"), str(it.get("wbs") or "—"), EST.d1(EST.num(it.get("effort_days"))),
                 EST.mm(EST.num(it.get("effort_days")), dpm_), EST.sen(amounts.get(i)) if i in amounts else "—",
                 str(it.get("basis") or "—")] for i, it in enumerate(e.get("items") or []) if isinstance(it, dict)]
        paged_table(deck, f"計画値の内訳: {len(rows)} 行で {days_mm(m['plan_days'])}・{EST.sen_yen(m['plan_amount'])}",
                    ["ID", "WBS", "工数（人日）", mh, "金額（千円）", "根拠"], rows or [["—", "—", "—", "—", "—", "行が無い"]],
                    [1.0, 1.0, 1.2, 1.6, 1.6, 5.8], ["l", "l", "r", "r", "r", "l"], detail=det, source=src)


RENDERERS["estimate_internal"] = r_estimate_internal
TYPE_LABEL["estimate_internal"] = "見積の内訳（社内用）"


# ---------------------------------------------------------------- サブシステムごとに分けた版（tools/subsystems.py の slide_variant が足す枚）
def _owner(v) -> str:
    vals = v if isinstance(v, list) else ([v] if v not in (None, "") else [])
    return "・".join(PEOPLE.name(x) if PEOPLE.is_person(x) else str(x) for x in vals) or "—"


def _count_text(c: dict) -> str:
    import subsystems as SS
    return SS.count_text(c or {})


def lead_table(deck, title, lead, cols, rows, widths, align=None, detail=None, covers=None):
    """上に「何を言いたいか・どう読むか」の文、下に表の枚。入らない行は次の枚へ（続き。文は繰り返さず、表を上へ詰める。
    1 枚に載せる行の数は文のある枚と同じ: 行の割り方が変わると、続きの枚に書いた要点の文が当たらなくなる）。"""
    width = W - 2 * MARGIN
    pt = SIZES["body"] - 2
    lead = LB.end_maru(human(lead))
    lh = text_h(lead, width, pt, pad=Inches(0.06))
    top = BODY_TOP + lh + Inches(0.12)
    ws = col_ws(width, widths)
    avail = (TABLE_ROOM - top - HEAD_H) / ROW_SCALE
    cut = [[human(c) if isinstance(c, str) else c for c in r] for r in rows]
    pages, at = [], 0
    for k in split_rows([row_height(r, ws, SIZES["table"]) for r in cut], avail):
        pages.append(cut[at:at + k])
        at += k
    made = []
    for k, chunk in enumerate(pages):
        t = title if len(pages) == 1 else (f"{title}（{k + 1}/{len(pages)}）" if k == 0 else f"{title}（続き {k + 1}/{len(pages)}）")
        sl = deck.add("図・表", t, covers=covers or [], detail=detail)
        if k == 0:
            textbox(sl, MARGIN, BODY_TOP, width, lh, lead, pt=pt, color=AI, name="この頁で言うこと")
        table(sl, MARGIN, BODY_TOP if k else top, width, cols, chunk, widths, align)
        made.append(sl)
    return made


def r_subsystems(deck, root, sec):
    """全体の版: サブシステムの一覧（文＋表）と、構成の図（文＋絵。やり取りの番号つきの矢印と共通の部分の帯）。"""
    rows = sec.get("rows") or []
    nm = sec.get("names") or {}
    n = sum(1 for r in rows if r["id"] in nm)
    multi = sec.get("multi") or []
    lead = (f"システム要件を {n} 個のサブシステムに分けて書く。各版にはそのサブシステムの行だけを載せ、"
            "ログイン・メニューの画面や非機能要件・アーキテクチャなど全サブシステムに共通の行はこの全体の版に載せる。"
            f"複数のサブシステムに属する行（{len(multi)} 件）は、属する全部の版に載せた。")
    trows = [[r["name"], r.get("scope") or "—", _owner(r.get("owner")), _count_text(r.get("counts")),
              (r["doc"]["name"] if r.get("doc") else ("この全体の版" if r["id"] == "共通" else "—"))] for r in rows]
    lead_table(deck, f"サブシステム {n} 個と共通の部分", lead, ["サブシステム", "受け持つ範囲", "持ち主", "行の数", "版"], trows,
               [2.0, 4.2, 1.8, 2.2, 2.2], detail=sec.get("detail"))
    # 構成の図
    defs = [r for r in rows if r["id"] in nm]
    lns = [x for x in sec.get("links") or [] if x["from"] in nm and x["to"] in nm and x["from"] != x["to"]]
    sl = deck.add("図・表", "サブシステムの構成とやり取り", detail=sec.get("detail"))
    width = W - 2 * MARGIN
    pt = SIZES["body"] - 2
    lead2 = human("箱がサブシステム（版を分ける単位）、上を回る矢印がサブシステムの間のやり取り（番号は下の表）、"
                  "下の帯が全サブシステムに共通の部分である。共通の部分は全体の版に載せる。")
    lh = text_h(lead2, width, pt, pad=Inches(0.06))
    textbox(sl, MARGIN, BODY_TOP, width, lh, lead2, pt=pt, color=AI, name="この頁で言うこと")
    gap = Inches(0.35)
    k = len(defs)
    bw = min(Inches(2.6), int((width - (k - 1) * gap) / max(k, 1)))
    x0 = MARGIN + int((width - (k * bw + (k - 1) * gap)) / 2)
    lv = Inches(0.26)
    y_lines = BODY_TOP + lh + Inches(0.2)
    top = y_lines + len(lns) * lv + (Inches(0.12) if lns else 0)
    bpt = SIZES["box"]
    texts = {r["id"]: [{"t": r["name"], "bold": True}, {"t": _count_text(r.get("counts")), "pt": max(MIN_PT, bpt - 2), "muted": True}] for r in defs}
    bh = max(text_h(r["name"], bw - Inches(0.1), bpt) + text_h(_count_text(r.get("counts")), bw - Inches(0.1), max(MIN_PT, bpt - 2)) for r in defs) if defs else Inches(0.6)
    shapes, xs = {}, {}
    for i, r in enumerate(defs):
        xs[r["id"]] = x0 + i * (bw + gap)
        shapes[r["id"]] = box(sl, xs[r["id"]], top, bw, bh, texts[r["id"]], pt=bpt, fill=AI_TINT, line=AI, name=f"サブシステム:{r['name']}")
    import subsystems as SS
    for e in SS.link_layout([r["id"] for r in defs], lns):   # 長い線ほど上の段・外側の口（HTML の図と同じ置き方）
        x = e["link"]
        (ka, na), (kb, nb) = e["from_port"], e["to_port"]
        xa = xs[x["from"]] + int(bw * (ka + 1) / (na + 1))
        xb = xs[x["to"]] + int(bw * (kb + 1) / (nb + 1))
        ly = y_lines + e["level"] * lv + Inches(0.12)
        _seg(sl, (xa, top), (xa, ly), name="やり取り")
        _seg(sl, (xa, ly), (xb, ly), name="やり取り")
        _seg(sl, (xb, ly), (xb, top), arrow=True, name="やり取り")
        textbox(sl, min(xa, xb) + abs(xb - xa) // 2 - Inches(0.2), ly - Inches(0.25), Inches(0.4), Inches(0.24), circled(e["no"]),
                pt=MIN_PT, bold=True, color=AI, align=PP_ALIGN.CENTER, name="やり取りの番号")
    cy = top + bh + Inches(0.35)
    com = next((r for r in rows if r["id"] == "共通"), {})
    ctext = [{"t": "共通の部分（全体の版）", "bold": True},
             {"t": f"{com.get('scope') or ''}（{_count_text(com.get('counts'))}）", "pt": max(MIN_PT, bpt - 2), "muted": True}]
    ch = text_h(ctext[0]["t"], width - Inches(0.2), bpt) + text_h(ctext[1]["t"], width - Inches(0.2), max(MIN_PT, bpt - 2))
    for r in defs:
        cx = xs[r["id"]] + bw // 2
        _seg(sl, (cx, top + bh), (cx, cy), dash=True, arrow=True, color=MUTED, name="共通の部分を使う")
    box(sl, MARGIN, cy, width, ch, ctext, pt=bpt, fill=PAPER, line=MUTED, dash=True, name="共通の部分")
    ty = cy + ch + Inches(0.15)
    lrows = [[circled(i), nm.get(x["from"], x["from"]), nm.get(x["to"], x["to"]), x.get("what") or "—"] for i, x in enumerate(lns, 1)]
    if lrows:
        lw = [0.6, 2.2, 2.2, 7.0]
        if ty + (table_height(lrows, lw, width) * ROW_SCALE) <= TABLE_ROOM:
            table(sl, MARGIN, ty, width, ["番号", "から", "へ", "やり取りするもの"], lrows, lw, ["c", "l", "l", "l"])
        else:   # 図の下に入らなければ、次の枚に文と表で出す
            lead_table(deck, "サブシステムの間のやり取り", "前の枚の図の矢印の番号ごとに、どのサブシステムからどのサブシステムへ何を渡すかを並べた。",
                       ["番号", "から", "へ", "やり取りするもの"], lrows, lw, ["c", "l", "l", "l"], detail=sec.get("detail"))


def r_subsystem_card(deck, root, sec):
    """サブシステム別の版の冒頭: このサブシステムが受け持つ範囲・業務・持ち主・行の数・やり取り（文＋表）。"""
    nm = sec.get("names") or {}
    me = sec.get("ss")
    lead = (f"この版は「{sec.get('name')}」に属する機能・画面などの行だけを載せる。ほかのサブシステムにも属する行は、属する全部の版に載せた。"
            f"全サブシステムに共通の部分（ログイン・メニュー・非機能要件・アーキテクチャ・技術スタック・用語・範囲）は{sec.get('whole')}を見る。")
    lns = sec.get("links") or []
    rows = [["受け持つ範囲", sec.get("scope") or "—"],
            ["業務", "、".join(str(named(x)) for x in sec.get("processes") or []) or "—"],
            ["持ち主", _owner(sec.get("owner"))],
            ["行の数", _count_text(sec.get("counts"))]]
    for x in lns:
        other = x["to"] if x["from"] == me else x["from"]
        way = "へ渡す" if x["from"] == me else "から受ける"
        rows.append([f"{nm.get(other, other)}{way}", x.get("what") or "—"])
    rows.append(["共通の部分", f"{sec.get('whole')}（{sec.get('whole_id')}）"])
    lead_table(deck, f"{sec.get('name')}の範囲", lead, ["項目", "中身"], rows, [2.6, 9.4], detail=sec.get("detail"))


def r_subsystem_refs(deck, root, sec):
    """サブシステム別の版の終わり: 全体の版を参照する章の一覧（文＋表）。"""
    lead = (f"次の章は全サブシステムに共通なので、この版には載せていない。{sec.get('whole')}の同じ章を見る。"
            f"「{sec.get('name')}」に固有の値があれば、原本の行にこのサブシステムを割り当てるとこの版に載る。")
    rows = [[f"第 {p} 部", n, f"{sec.get('whole')} 第 {p} 部"] for p, n in sec.get("parts") or []]
    lead_table(deck, "共通の部分は全体の版を見る", lead, ["章", "中身", "見る所"], rows or [["—", "—", "—"]], [1.4, 4.6, 6.0],
               detail=sec.get("detail"))


RENDERERS.update({"subsystems": r_subsystems, "subsystem_card": r_subsystem_card, "subsystem_refs": r_subsystem_refs})


# ---------------------------------------------------------------- 成果物定義書（DOC-X04。中身は tools/deliverable_spec.py）
def _definition_inputs(root):
    """目録（render.py は分けた版を含むテーラリング済みの目録を渡す）・記載の定義・承認する人・作成の時期。読んだ原本は指紋に残る。"""
    import deliverable_spec as DS_
    import render_forms
    import tailor
    cat = (FRONT.get(DS_.DOC_ID) or {}).get("catalog") or render_forms.load_catalog(root)[0]
    for rel in ("docs/documents.yaml", "docs/templates/templates.yaml", tailor.FILE, "project.yaml", DS_.DEFAULT_FILE, DS_.PROJECT_FILE):
        if source_exists(root, rel):
            load_yaml(root, rel)
    phases = load_yaml(root, "docs/00-project/phases.yaml") or {}
    approvers = DS_.phase_approvers(phases)
    return (DS_, cat, {k: PEOPLE.humanize(v) if SH_RE.search(v) else v for k, v in approvers.items()},
            DS_.definitions(root), DS_.phase_dates(phases))


def _named_table(made, name):
    for s in made:   # 成果物一覧との突き合わせ（spec_check の N3）が読む目印
        for shp in s.shapes:
            if shp.name == "表":
                shp.name = name


def r_deliverable_overview(deck, root, sec):
    DS_, cat, approvers, defs, dates = _definition_inputs(root)
    cols, rows, widths = DS_.overview(cat, approvers, defs, dates)
    made = paged_table(deck, str(sec.get("title") or "作成する成果物の一覧"), cols, rows, widths, ["l"] * len(cols),
                       detail=sec.get("detail"), pt=MIN_PT, foot_note="\n".join(DS_.COMMON_NOTES))
    _named_table(made, DS_.OVERVIEW_TABLE)


def _block_table(slide, y, blocks, ws, pt):
    """[(見出しの行, 章の行)] を 1 つの表にする。見出しの行は太字にして地の色を付ける。"""
    rows, heads = [], []
    for head, parts in blocks:
        heads.append(len(rows))
        rows.append(head)
        rows += parts
    gs = table(slide, MARGIN, y, sum(ws), PART_COLS_SHOWN, rows, ws, ["l"] * len(ws), pt, strong_rows=heads)
    for i in heads:
        for j in range(len(ws)):
            c = gs.table.cell(i + 1, j)
            c.fill.solid()
            c.fill.fore_color.rgb = AI_TINT
        c = gs.table.cell(i + 1, 0)   # 見出しの行は ID を残す（table は文の中の ID を名前に置き換える）
        c.text = ""
        did, _, name = rows[i][0].partition(" ")
        _put_runs(c.text_frame.paragraphs[0], did, ws[0] - Inches(0.14), pt, bold=True, color=INK)
        _put_runs(c.text_frame.add_paragraph(), name, ws[0] - Inches(0.14), pt, bold=True, color=INK)   # 段落を分ける（改行の検査が折り返しと取らない）
    return gs


def _packed_blocks(deck, title, blocks, sec, pt=MIN_PT):
    """成果物ごとの塊（見出しの行 + 章の行）を、1 枚に入るだけ詰めて枚に分ける。塊が 1 枚に入らないときだけ章の行で分ける。"""
    ws = col_ws(int(W - 2 * MARGIN), PART_WIDTHS_SHOWN, pt)
    avail = (TABLE_ROOM - BODY_TOP - HEAD_H) / ROW_SCALE
    clean = lambda r: [LB.maru_if_sentence(human(c)) for c in r]  # noqa: E731
    head_of = lambda h: [h[0], *clean(h[1:])]   # noqa: E731
    units = []   # 動かせる単位: (見出しの行, 章の行, 高さ)。1 枚に入らない塊だけ、見出しを繰り返して分ける
    for head, parts in blocks:
        head = head_of(head)
        hh = row_height(head, ws, pt)
        rows = [x for r0 in parts for x in split_tall_row(clean(r0), ws, pt, avail - hh)]
        take, size = [], hh
        for r in rows:
            h = row_height(r, ws, pt)
            if take and size + h > avail:
                units.append((head, take, size))
                if not head[0].endswith("（続き）"):
                    head = [f"{head[0]}（続き）", *head[1:]]
                take, size = [], row_height(head, ws, pt)
            take.append(r)
            size += h
        units.append((head, take, size))
    pages, at = [], 0
    for k in split_rows([u[2] for u in units], avail, weights=[1 + len(u[1]) for u in units]):
        pages.append([(h, t) for h, t, _ in units[at:at + k]])
        at += k
    for k, chunk in enumerate(pages):
        t = title if len(pages) == 1 else f"{title}（{k + 1}/{len(pages)}）"
        s = deck.add("図・表", t, detail=sec.get("detail"))
        _block_table(s, BODY_TOP, chunk, ws, pt).name = PARTS_NAME


def _definition_pages(deck, DS_, cat, defs, docs, suffix, sec):
    by_stage: dict[str, list] = {}
    for d in docs:
        by_stage.setdefault(DS_.stage_name(d, cat), []).append(d)
    for stage, ds in by_stage.items():
        deck.section(f"{stage}の成果物{suffix}")
        _packed_blocks(deck, f"{stage}の成果物の記載の定義{suffix}",
                       [(DS_.block_head(defs, d), DS_.part_rows(defs, d)) for d in ds], sec)


def r_deliverable_parts(deck, root, sec):
    """作成することが決まった成果物の定義。続けて、確定待ちの節（案が作成するの成果物の一覧と定義）。"""
    DS_, cat, approvers, defs, dates = _definition_inputs(root)
    global PART_COLS_SHOWN, PART_WIDTHS_SHOWN, PARTS_NAME
    PART_COLS_SHOWN, PART_WIDTHS_SHOWN, PARTS_NAME = DS_.PART_COLS, DS_.PART_WIDTHS, DS_.PARTS_TABLE
    _definition_pages(deck, DS_, cat, defs, DS_.confirmed(cat), "", sec)
    cols, rows, widths = DS_.pending_rows(cat, approvers, defs, dates)
    if not rows:
        return
    deck.chapter_slide("作成の要否の確定待ち", "次の成果物は作成する案で、まだ決まっていない。記載の定義と合わせて発注元と確認して決める。")
    deck.section("確定待ちの一覧")
    made = paged_table(deck, "作成の要否の確定待ちの一覧", cols, rows, widths, ["l"] * len(cols), detail=sec.get("detail"), pt=MIN_PT)
    _named_table(made, DS_.PENDING_TABLE)
    _definition_pages(deck, DS_, cat, defs, DS_.waiting(cat), "（確定待ち・案は作成する）", sec)


PART_COLS_SHOWN: list = []
PART_WIDTHS_SHOWN: list = []
PARTS_NAME = ""


RENDERERS.update({"deliverable_overview": r_deliverable_overview, "deliverable_parts": r_deliverable_parts})
TYPE_LABEL.update({"deliverable_overview": "成果物の一覧", "deliverable_parts": "成果物ごとの定義"})
TYPE_LABEL.update({"subsystems": "サブシステムの構成", "subsystem_card": "サブシステムの範囲", "subsystem_refs": "共通の部分の参照"})

# ---------------------------------------------------------------- 人が読む成果物の置き場（オーナーの指示 2026-12-19）
def deliverable_dir(root: pathlib.Path, doc: dict) -> pathlib.Path:
    """文書（id と file_name を持つ項目）のフォルダ（tools/deliverable_paths.py の doc_dir）。"""
    m = re.match(r"^DOC-([A-Z])\d", str(doc.get("id", "")))
    if not m or m.group(1) not in DP.LETTERS:
        raise ValueError(f"工程の文字が分からない文書 ID: {doc.get('id')}")
    return root / DP.OUT / DP.doc_dir(doc)


# ---------------------------------------------------------------- 対応表を全部回す・作った元の指紋（render.py の入口と --check が使う）
STAMP_KEY = "growthnow-slides"


def mappings(folder: pathlib.Path = SLIDES_DIR) -> dict:
    """templates/slides/ の対応表（document.id を持つ YAML）。返す: {文書 ID: パス}。見本の原本（sample-*.yaml）は document を持たないので入らない。"""
    out = {}
    for p in sorted(pathlib.Path(folder).glob("*.yaml")):
        try:
            m = yaml.safe_load(p.read_text(encoding="utf-8"))
        except yaml.YAMLError:
            continue
        did = ((m or {}).get("document") or {}).get("id") if isinstance(m, dict) else None
        if did:
            if did in out:
                raise ValueError(f"文書 ID {did} の対応表が 2 つある: {out[did].name}・{p.name}")
            out[did] = p
    return out


_mappings_orig = mappings


def mapping_sources(mapping_path: pathlib.Path) -> list:
    """対応表の source に書かれた原本のパス（root からの相対）。文書が「未着手」（原本がまだ無い）かを見るのに使う。"""
    m = yaml.safe_load(pathlib.Path(mapping_path).read_text(encoding="utf-8"))
    out = []
    for sec in m.get("slides", []):
        src = sec.get("source")
        vals = [src] if isinstance(src, str) else list(src.values()) if isinstance(src, dict) else []
        vals += [sec[k] for k in ("by_process", "states_source") if isinstance(sec.get(k), str)]   # 業務単位の表・画面の遷移が引く業務要件
        vals += [STATE_FR] if sec.get("type") == "states" else []     # 状態の図の注は、機能要件の有無で変わる
        out += [v for v in vals if isinstance(v, str) and v.endswith((".yaml", ".yml"))]
    return list(dict.fromkeys(out))


def _sha(path: pathlib.Path) -> str:
    return hashlib.sha256(pathlib.Path(path).read_bytes()).hexdigest()[:16]


def generator_digest(mapping_path: pathlib.Path, template: pathlib.Path = TEMPLATE, variant: dict | None = None) -> str:
    """生成器の版: この生成器・様式の決め事・様式の pptx・対応表・記載事項の一覧の中身の指紋。どれかが変われば作り直しが要る。
    分けた版（variant）は、分け方の生成器（tools/subsystems.py）と版の名前も入れる。
    ほかの生成器（.py）は丸ごとでなく、この生成器から届く定義だけを入れる（同じファイルの Excel・Word・HTML 向けの直しで古くしない。
    tools/gen_fingerprint.py）。"""
    m = yaml.safe_load(pathlib.Path(mapping_path).read_text(encoding="utf-8"))
    files = [pathlib.Path(__file__).resolve(), pathlib.Path(DS.__file__).resolve(), DS.STYLE, pathlib.Path(template), pathlib.Path(mapping_path),
             pathlib.Path(doc_map.__file__).resolve(), pathlib.Path(DMG.__file__).resolve(), pathlib.Path(REFS.__file__).resolve(), pathlib.Path(REV.__file__).resolve()]
    files += [CHECKLISTS / c["file"] for c in m.get("checklists", [])]
    files += [pathlib.Path(RM.__file__).resolve(), RM.COMMON_SCREENS]   # 機能要件の業務単位・画面の遷移の組み立て
    files.append(pathlib.Path(screen_table.__file__).resolve())            # 画面と使う人の表の組み立て
    if _has_steps(m):
        files.append(pathlib.Path(__file__).resolve().parent / "manual_shots.py")   # 手順と画面の写しのつなぎ
    if variant:
        files.append(pathlib.Path(__file__).resolve().parent / "subsystems.py")
    if any(isinstance(sl, dict) and sl.get("type") == "manage" for sl in m.get("slides") or []):
        files.append(pathlib.Path(__file__).resolve().parent / "pj_manage.py")   # PJ の運営の枚（PJ 計画書だけ。運営の文が変われば作り直す）
    if any(isinstance(sl, dict) and str(sl.get("type")).startswith("deliverable_") for sl in m.get("slides") or []):
        here = pathlib.Path(__file__).resolve().parent   # 成果物定義書の中身（記載の定義の原本は指紋に残る）
        files.append(here / "deliverable_spec.py")
    if any(isinstance(sl, dict) and sl.get("type") == "environments" for sl in m.get("slides") or []):
        files.append(pathlib.Path(__file__).resolve().parent / "infra_docs.py")   # 環境の全体像の枚（インフラ方針書・インフラ設計書だけ）
    if any(isinstance(sl, dict) and sl.get("type") == "system_flow" for sl in m.get("slides") or []):
        files.append(pathlib.Path(__file__).resolve().parent / "system_flow.py")   # システム化業務フローの枚（配置と描画）
    me = pathlib.Path(__file__).resolve()
    used = FP.reachable(me.parent, me.stem, (("subsystems", "slide_variant"),) if variant else ())
    h = hashlib.sha256()
    if variant:
        h.update(str(variant.get("key", "")).encode() + b"\0")
    for f in files:
        if f.suffix == ".py" and f.parent == me.parent and f.stem in used:
            body = used[f.stem].encode()
        else:
            body = f.read_bytes() if f.exists() else b"(none)"
        h.update(f.name.encode() + b"\0" + body + b"\0")
    return h.hexdigest()[:16]


def write_stamp(path: pathlib.Path, info: dict) -> None:
    """作った元（原本の YAML の指紋・生成器の版・網羅の残り）を pptx の文書のプロパティ（コメント）に書く。"""
    prs = Presentation(str(path))
    cp = prs.core_properties
    cp.comments = "-"   # 要素を作る（python-pptx は 255 字までしか受けないので、中身は要素に直に書く。OOXML の dc:description に字数の上限は無い）
    el = cp._element.find(qn("dc:description"))
    el.text = json.dumps({STAMP_KEY: info}, ensure_ascii=False, sort_keys=True)
    prs.save(str(path))


def read_stamp(path: pathlib.Path) -> dict | None:
    try:
        raw = Presentation(str(path)).core_properties.comments or ""
        return (json.loads(raw) or {}).get(STAMP_KEY)
    except (ValueError, KeyError, OSError, AttributeError):
        return None


def revisions_digest(rows, strict: bool = False, byline=None) -> str:
    """改版履歴の行と表紙の人（byline）の指紋。strict=False は --check と同じく、版の「案」・日付・〔原本の変更 N 件〕を比べない
    （承認のタグを打った直後に作り直しを求めない）。strict=True は作り直すかの判断（render.py）に使い、タグを打てば作り直す。"""
    t = json.dumps([rows or [], [list(x) for x in byline or []]], ensure_ascii=False)
    if not strict:
        t = re.sub(r"(?<![\w.])v(\d+)案", r"v\1", t)
        t = REV.GIT_NOTE.sub("", t)
        t = re.sub(r"\d{4}-\d{2}-\d{2}", "", t)
    return hashlib.sha256(t.encode()).hexdigest()[:16]


def map_digest(root: pathlib.Path, cat: dict) -> str:
    """成果物の関連の図（位置づけの枚）の中身の指紋。目録に文書が増える（サブシステムごとに分けた版など）と変わる。"""
    m = doc_map.model(cat or {}, REFS.load_inputs(root))
    t = json.dumps({"phases": m["phases"], "docs": m["docs"], "edges": m["edges"], "links": m["links"], "names": m["names"], "areas": m["areas"]}, ensure_ascii=False, sort_keys=True, default=str)
    return hashlib.sha256(t.encode()).hexdigest()[:16]


def stale_reasons(root: pathlib.Path, path: pathlib.Path, mapping_path: pathlib.Path, template: pathlib.Path = TEMPLATE,
                  revisions=None, strict: bool = False, variant: dict | None = None, catalog: dict | None = None, byline=None) -> list:
    """pptx が今の原本・生成器で作ったものか。違えば理由の一覧（空なら新しい）。網羅の残りもここで拾う。
    revisions・byline: いまの改版履歴の行と表紙の人（render.py が渡す）。strict は revisions_digest を参照。
    variant: 分けた版（tools/subsystems.py の slide_variant）。catalog: 位置づけの図に使う目録（render.py は分けた版を含む目録を渡す）。"""
    st = read_stamp(path)
    if not st:
        return ["作った元の記録（文書のプロパティ）が無い。render.py で作り直す"]
    out = []
    if revisions is not None and st.get("revisions_strict" if strict else "revisions") != revisions_digest(revisions, strict, byline):
        out.append("改版履歴（承認のタグ・改版の記録）か表紙の人が、作った後に変わった")
    if st.get("generator") != generator_digest(mapping_path, template, variant):
        out.append("生成器・様式・対応表・記載事項の一覧のどれかが、作った後に変わった")
    shots = _shots_digest(root, mapping_path)
    if shots is not None and st.get("shots", "") != shots:
        out.append("画面の写しが、作った後に変わった")
    if catalog is not None and st.get("map") != map_digest(root, catalog):
        out.append("成果物の関連（位置づけの図）が、作った後に変わった")
    for rel, h in sorted((st.get("sources") or {}).items()):
        f = pathlib.Path(root) / rel
        if not f.exists():
            out.append(f"元にした原本が無くなった: {rel}")
        elif _sha(f) != h:
            out.append(f"元にした原本が変わった: {rel}")
    for rel in mapping_sources(mapping_path):
        if rel not in (st.get("sources") or {}) and (pathlib.Path(root) / rel).exists():
            out.append(f"作った後に原本が増えた: {rel}")
    pt = st.get("points") or {}
    if pt.get("digest", "") != SP.digest(root, points_docs(mapping_path, variant)):
        out.append(f"スライドの上部の文の原本（{SP.DIR}/）が、作った後に変わった")
    if pt.get("bad"):
        out.append(f"スライドの上部の文に、書き直し・誤りが {len(pt['bad'])} 件ある（{pt['bad'][0]}）")
    if st.get("missing"):
        out.append(f"必須の記載事項の一覧に残りがある（{st['missing']} 件）")
    return out


def _lost_shots(root: pathlib.Path, out_file: pathlib.Path, mapping_path: pathlib.Path) -> list:
    """前に作った文書が載せた写しのうち、原本がまだ指しているのに置き場に無い物（黙って写しの無い文書にしない）。"""
    st = read_stamp(out_file) if pathlib.Path(out_file).is_file() else None
    if not st or not st.get("shot_refs") or not _has_steps(yaml.safe_load(pathlib.Path(mapping_path).read_text(encoding="utf-8"))):
        return []
    import manual_shots as MS
    return MS.lost(pathlib.Path(root), st["shot_refs"])


def build(root: pathlib.Path, out_file: pathlib.Path, mapping_path: pathlib.Path, office_fit: str = "off", template: pathlib.Path = TEMPLATE,
          variant: dict | None = None) -> dict:
    """対応表 1 つから pptx を作り、Office で測って直し（auto で Office があるときだけ）、網羅と崩れを検査し、作った元を記録する。
    返す: {path, slides, coverage, missing（必須の一覧の残りの数）, issues（崩れ）, fit}。"""
    global ROW_SCALE
    ROW_SCALE = ROW_SCALE_BASE   # 前の対応表で上げた倍率を持ち越さない
    out_file = pathlib.Path(out_file)
    out_file.parent.mkdir(parents=True, exist_ok=True)
    if gone := _lost_shots(root, out_file, mapping_path):
        return {"path": str(out_file), "slides": len(Presentation(str(out_file)).slides), "coverage": {}, "missing": 0, "issues": [],
                "fit": {"office": False, "issues": []}, "points": {"empty": [], "bad": []}, "kept_old": gone,
                "warnings": [{"kind": "画面の写し", "text": f"原本が指す画面の写しが置き場に無いので、前に作った物を残した（{'・'.join(gone[:8])}）。撮り直して写す"}]}
    res = render(root, out_file.parent, pathlib.Path(mapping_path), template, file_name=out_file.name, variant=variant)
    fit = {"office": False, "issues": []}
    if office_fit == "auto":
        def again():
            res.update(render(root, out_file.parent, pathlib.Path(mapping_path), template, file_name=out_file.name, variant=variant))
        fit = fit_with_office(again, out_file)
    read = sorted(READ)
    cov = coverage(pathlib.Path(mapping_path), res["covers"])
    missing = sum(len(v["missing"]) for v in cov.values() if v["required"])
    flow_fatal = flow_overlap_fatal(root)
    issues = check_pptx(out_file, flow_fatal=flow_fatal) + fit["issues"]
    write_stamp(out_file, {"generator": generator_digest(mapping_path, template, variant), "missing": missing,
                           "revisions": revisions_digest(res.get("revisions"), byline=res.get("byline")),
                           "revisions_strict": revisions_digest(res.get("revisions"), True, res.get("byline")),
                           "map": map_digest(root, res.get("catalog") or {}),
                           "shots": _shots_digest(root, mapping_path) or "", "shot_refs": res.get("shot_refs") or [],
                           "points": {"digest": SP.digest(root, points_docs(mapping_path, variant)), "bad": res["points"]["bad"]},
                           "base": IB.item_base(root, [r for r in read if (pathlib.Path(root) / r).exists()]),   # 取り込みの前の確かめ（import_base）
                           "sources": {r: _sha(pathlib.Path(root) / r) for r in read if (pathlib.Path(root) / r).exists()}})
    return {"path": str(out_file), "slides": res["slides"], "coverage": cov, "missing": missing, "issues": issues, "fit": fit, "points": res["points"],
            "warnings": res.get("warnings", []) + pptx_warnings(out_file, flow_fatal)
            + [{"kind": "上部の文の書き直し・誤り（render.py --check で止まる）", "text": b} for b in res["points"]["bad"]]}


# ---------------------------------------------------------------- 網羅の検査
def declared_covers(m: dict) -> list:
    """対応表が受け持つと書いた ID（枚の covers・ガイドの置き場所・見出しの置き場所）。"""
    declared = [c for sec in m["slides"] for c in sec.get("covers", [])]
    declared += [c for sec in m["slides"] if sec["type"] == "guide_map" for c in guide_covers(m, sec)]
    declared += [sec.get("prefix", "") + i for sec in m["slides"] if sec["type"] == "checklist_map" for i in checklist_places(m, sec)]
    return declared


def coverage(mapping_path: pathlib.Path = MAPPING, rendered_covers: list | None = None) -> dict:
    """記載事項の一覧の全項目が、どれかのスライド（本編か付録）で受け持たれるか、理由つきの対象外かを見る。
    一覧の指定に group があれば、同じフォルダの対応表のうち同じ一覧・同じ group を持つものを合わせて見る（文書をまたいで受け持つ）。"""
    mapping_path = pathlib.Path(mapping_path)
    m = yaml.safe_load(mapping_path.read_text(encoding="utf-8"))
    declared = declared_covers(m)
    done = set(rendered_covers or [])
    res = {}
    for spec in m.get("checklists", []):
        cl = load_checklist(spec["file"])
        prefix = spec.get("prefix", "")
        ids = [prefix + i for i in checklist_ids(cl)]
        excluded = {e["id"]: e.get("reason", "") for e in spec.get("excluded", [])}
        declared_all, shared = list(declared), []
        for did_, om, os_ in group_mappings(mapping_path, spec["file"], spec.get("group")):
            shared.append(did_)
            declared_all += declared_covers(om)
            excluded.update({e["id"]: e.get("reason", "") for e in os_.get("excluded", [])})
        if spec.get("owner"):   # 一覧を丸ごと別の文書が受け持つ（例: 非機能要求グレードは DOC-R11-IPA の活用シート）。その文書が作られているかは render.py --check が見る
            res[spec["file"]] = {"required": spec.get("required", True), "total": len(ids), "missing": [], "excluded": 0, "group": None,
                                 "shared_with": [], "own": 0, "owner": spec["owner"], "exclusions_without_reason": []}
            continue
        missing, n_excl = [], 0
        for i in ids:
            if i in done or any(fnmatch.fnmatchcase(i, p) for p in declared_all):
                continue
            if any(fnmatch.fnmatchcase(i, p) for p in excluded):
                n_excl += 1
                continue
            missing.append(i)
        mine = sum(1 for i in ids if any(fnmatch.fnmatchcase(i, p) for p in declared))
        res[spec["file"]] = {"required": spec.get("required", True), "total": len(ids), "missing": missing, "excluded": n_excl,
                             "group": spec.get("group"), "shared_with": shared, "own": mine,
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


FLOW_BOX = ("手順:", "分岐:", "開始:", "終了:", "別の枚:", "画面遷移:", "構成:", "全体:")   # 構成: はクラウドの構成図（tools/cloud_figure.py）の箱。全体: は業務全体図


def _segments(shp):
    """線（コネクタ）の通る線分。直線はそのまま、折れ線（bentConnector3）は 横 → 縦 → 横 の 3 本（つなぐ所は調整値の位置）。"""
    try:
        x1, y1, x2, y2 = shp.begin_x, shp.begin_y, shp.end_x, shp.end_y
    except AttributeError:
        return []
    geom = shp._element.spPr.find(qn("a:prstGeom"))
    prst = geom.get("prst") if geom is not None else "line"
    if prst.startswith("bentConnector"):
        gd = geom.find(qn("a:avLst") + "/" + qn("a:gd")) if geom.find(qn("a:avLst")) is not None else None
        a = int(gd.get("fmla").split()[-1]) / 100000 if gd is not None else 0.5
        mx = x1 + (x2 - x1) * a
        return [((x1, y1), (mx, y1)), ((mx, y1), (mx, y2)), ((mx, y2), (x2, y2))]
    return [((x1, y1), (x2, y2))]


def _text_rect(shp):
    """箱・ひし形の文字の所（少し内側）。ひし形は中の半分。"""
    x, y, w, h = shp.left, shp.top, shp.width, shp.height
    if shp.name.startswith("分岐:"):
        return (x + w / 4, y + h / 4, x + 3 * w / 4, y + 3 * h / 4)
    m = Inches(0.04)
    return (x + m, y + m, x + w - m, y + h - m)


def _cross(seg, r) -> bool:
    """線分が矩形の内側を通るか（Liang–Barsky。辺に触れるだけは数えない）。"""
    (x1, y1), (x2, y2) = seg
    dx, dy = x2 - x1, y2 - y1
    t0, t1 = 0.0, 1.0
    for p_, q_ in ((-dx, x1 - r[0]), (dx, r[2] - x1), (-dy, y1 - r[1]), (dy, r[3] - y1)):
        if p_ == 0:
            if q_ <= 0:
                return False
            continue
        t = q_ / p_
        if p_ < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
        if t0 >= t1:
            return False
    return t1 - t0 > 1e-6


def line_crossings(slide) -> list[dict]:
    """業務フローの線が、箱・ひし形の文字の所や条件の札を横切っていないか（致命）。線の始点・終点の箱は除く。"""
    boxes = [sh for sh in slide.shapes if sh.name.startswith(FLOW_BOX) and sh.width]
    labels = [sh for sh in slide.shapes if (sh.name == "条件" or sh.name.startswith("流れの名前:")) and sh.width]   # 流れの名前: クラウドの構成図の線の名前
    out = []
    for c in slide.shapes:
        if not (c.name.startswith(("線:", "戻る線:")) and hasattr(c, "begin_x")):
            continue
        nm_ = re.sub(r"（\d+/\d+）$", "", c.name)   # 折れ線を分けた線は名前の後ろに（i/n）
        ends = set(nm_.split(":", 1)[1].split("→")) if "→" in nm_ else set()
        for seg in _segments(c):
            for b in boxes:
                if b.name.split(":", 1)[1] in ends:
                    continue
                if _cross(seg, _text_rect(b)):
                    out.append({"kind": "線が箱の文字を横切る", "shape": c.name, "text": b.name, "fatal": True})
            for lb in labels:
                if lb.name.partition("@")[2] == nm_.partition(":")[2]:   # 線の上に置いた自分の番号（構成図）
                    continue
                m = Inches(0.03)
                if _cross(seg, (lb.left + m, lb.top + m, lb.left + lb.width - m, lb.top + lb.height - m)):
                    out.append({"kind": "線が条件の札に重なる" if lb.name == "条件" else "線が線の名前に重なる", "shape": c.name,
                                "text": lb.text_frame.text, "fatal": True})
    seen, uniq = set(), []
    for o in out:
        k_ = (o["kind"], o["shape"], o["text"])
        if k_ not in seen:
            seen.add(k_)
            uniq.append(o)
    return uniq


OVERLAP_NEAR_PT, OVERLAP_RUN_PT = 2.0, 3.0   # tools/cloud_figure.py の RUN_NEAR・RUN_MIN と同じ決め
FLOW_NODES = ("手順:", "分岐:", "開始:", "終了:", "別の枚:")   # 業務フローの枚の箱（画面の遷移図・成果物の関連の図は含めない）


def flow_overlap_fatal(root) -> bool:
    """業務フローの線の重なりを致命にするか。既定は致命で、project.yaml の checks.flow_line_overlap: warn のときだけ警告にする。"""
    p = pathlib.Path(root) / "project.yaml"
    if not p.is_file():
        return True
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    checks = d.get("checks") if isinstance(d, dict) else None
    return not (isinstance(checks, dict) and checks.get("flow_line_overlap") == "warn")


def _paths(slide) -> dict[str, list[list]]:
    """線の名前 → 出る所から入る所へ順に並べた道（点の列）のリスト。
    直線を組み合わせた線は名前の後ろの（i/n）が 1 から始まる所で道を分ける（同じ名前の線が 2 本あっても混ぜない）。
    同じ向きに続く線分は 1 本にする。"""
    paths: dict[str, list[list]] = {}
    for c in slide.shapes:
        if not (c.name.startswith(("線:", "戻る線:")) and hasattr(c, "begin_x")):
            continue
        m = re.search(r"（(\d+)/\d+）$", c.name)
        lst = paths.setdefault(c.name[:m.start()] if m else c.name, [])
        if not lst or not m or m.group(1) == "1":
            lst.append([])
        for seg in _segments(c):
            lst[-1].extend(seg)
    return {k: [_collapse(pts) for pts in v] for k, v in paths.items()}


def _collapse(pts) -> list:
    """道の点の列から、長さの無い線分を除き、同じ向きに続く線分を 1 本にする。"""
    out: list = []
    for a, b in zip(pts, pts[1:]):
        if _length(a, b) < 1:
            continue
        if not out:
            out.append(a)
        if len(out) > 1 and _heading(out[-2], out[-1]) == _heading(a, b):
            out[-1] = b
        else:
            out.append(b)
    return out


def _length(a, b) -> float:
    return max(abs(b[0] - a[0]), abs(b[1] - a[1]))   # 線は縦か横（わずかな傾きは長い方の向き）


def _heading(a, b) -> tuple[int, int]:
    dx, dy = b[0] - a[0], b[1] - a[1]
    return ((dx > 0) - (dx < 0), 0) if abs(dx) >= abs(dy) else (0, (dy > 0) - (dy < 0))


def _trunk(p: list, q: list, near: float) -> float:
    """2 本の道が始まりの点から分かれずに一緒に走る長さ（始まりが離れていれば 0）。終わりの側は逆順にして渡す。"""
    if len(p) < 2 or len(q) < 2 or abs(p[0][0] - q[0][0]) >= near or abs(p[0][1] - q[0][1]) >= near:
        return 0.0
    run = 0.0
    for i in range(min(len(p), len(q)) - 1):
        if _heading(p[i], p[i + 1]) != _heading(q[i], q[i + 1]):
            break
        l1, l2 = _length(p[i], p[i + 1]), _length(q[i], q[i + 1])
        run += min(l1, l2)
        if abs(l1 - l2) >= near:   # ここで片方だけが曲がる（分かれる）
            break
    return run


def _shared_span(s1, s2, near: float):
    """並んで走る 2 本の線分の共有する区間。返す: (軸 0=横・1=縦, 始まり, 終わり)。共有しなければ None。"""
    (a, b), (c, d) = s1, s2
    for k, o in ((0, 1), (1, 0)):
        if abs(a[o] - b[o]) < 1 and abs(c[o] - d[o]) < 1 and abs(a[k] - b[k]) >= 1 and abs(c[k] - d[k]) >= 1 and abs(a[o] - c[o]) < near:
            lo, hi = max(min(a[k], b[k]), min(c[k], d[k])), min(max(a[k], b[k]), max(c[k], d[k]))
            return (k, lo, hi) if hi > lo else None
    return None


def _overlaps_outside(p: list, q: list, same_from: bool, same_to: bool, near: float, run: float) -> bool:
    """道 p と q が、枝分かれの幹（同じ所から出るとき）と合流（同じ所へ入るとき）の外で run を超えて重なるか。"""
    head = _trunk(p, q, near) if same_from else 0.0
    tail = _trunk(p[::-1], q[::-1], near) if same_to else 0.0

    def segs(path):
        at = 0.0
        for a, b in zip(path, path[1:]):
            yield a, b, at
            at += _length(a, b)
    lp, lq = sum(_length(a, b) for a, b in zip(p, p[1:])), sum(_length(a, b) for a, b in zip(q, q[1:]))
    for a, b, at1 in segs(p):
        for c, d, at2 in segs(q):
            span = _shared_span((a, b), (c, d), near)
            if span is None:
                continue
            k, lo, hi = span
            d1, d2 = 1 if b[k] > a[k] else -1, 1 if d[k] > c[k] else -1
            # 道のりは区間の中で位置の一次式（at + (x - 端) * 向き）。幹・合流に入る x の範囲を出して、残りの長さを見る
            excused = []
            if head:   # 道のり <= 幹の長さ
                x0, x1 = lo, hi
                for start, at, sign in ((a, at1, d1), (c, at2, d2)):
                    edge = start[k] + sign * (head + 1 - at)
                    x0, x1 = (x0, min(x1, edge)) if sign > 0 else (max(x0, edge), x1)
                excused.append((x0, x1))
            if tail:   # 終わりまでの残り <= 合流の長さ
                x0, x1 = lo, hi
                for start, at, sign, total in ((a, at1, d1, lp), (c, at2, d2, lq)):
                    edge = start[k] + sign * (total - tail - 1 - at)
                    x0, x1 = (max(x0, edge), x1) if sign > 0 else (x0, min(x1, edge))
                excused.append((x0, x1))
            left, end = hi - lo, lo
            for x0, x1 in sorted(e for e in excused if e[1] > e[0]):
                left -= max(0.0, x1 - max(x0, end))
                end = max(end, x1)
            if left > run:
                return True
    return False


def line_overlaps(slide, everywhere: bool = False, flow_fatal: bool = True) -> list[dict]:
    """線どうしが重なって走る所（visual_check の P5 の仲間）: 間 2pt 未満で並び、同じ線分を 3pt を超えて共有する。
    返す各件の fatal が True なら致命、False なら警告。
    - クラウドの構成図の枚（「構成:」の箱がある枚）: すべて致命。同じ所から出る・入る線どうしも数える（束になると追えない）
    - 業務フローの枚（手順・分岐・開始・終了・別の枚の箱がある枚）:
        同じ所から出る線の分かれるまでの区間（枝分かれの幹）と、同じ所へ入る線の合流してからの区間は通す。
        出る所か入る所が同じ線が、幹・合流の外でまた重なる: 警告。
        出る所も入る所も違う線どうし: 致命（flow_fatal=False〈project.yaml の checks.flow_line_overlap: warn〉なら警告）
    - 他の枚は見ない（everywhere=True で全部の枚を構成図と同じに見る）"""
    cloud = everywhere or any(x.name.startswith("構成:") for x in slide.shapes)
    if not cloud and not any(x.name.startswith(FLOW_NODES) for x in slide.shapes):
        return []
    near, run = Pt(OVERLAP_NEAR_PT), Pt(OVERLAP_RUN_PT)
    paths = _paths(slide)
    names = list(paths)
    out = []
    for i, a in enumerate(names):
        for b in names[i + 1:]:
            fa, _, ta = a.split(":", 1)[1].partition("→")
            fb, _, tb = b.split(":", 1)[1].partition("→")
            same_from, same_to = not cloud and bool(ta and tb) and fa == fb, not cloud and bool(ta) and ta == tb
            if not any(_overlaps_outside(p, q, same_from, same_to, near, run) for p in paths[a] for q in paths[b]):
                continue
            if cloud:
                kind, fatal = "線どうしが重なって走る", True
            elif same_from or same_to:
                kind, fatal = "同じ箱につながる線が分かれ目・合流の外で重なる（警告）", False
            else:
                kind, fatal = "線どうしが重なって走る" + ("" if flow_fatal else "（警告）"), flow_fatal
            out.append({"kind": kind, "shape": a, "text": b, "fatal": fatal})
    return out


def line_cross_warnings(slide) -> list[dict]:
    """業務フローの線どうしが交わる所（警告）。同じ手順から出る・同じ手順へ入る線どうしは数えない。
    生成では交わらない道を選び、避けられないときだけ残る。"""
    edges_ = {}
    for c in slide.shapes:
        if c.name.startswith(("線:", "戻る線:")) and hasattr(c, "begin_x"):
            nm_ = re.sub(r"（\d+/\d+）$", "", c.name)
            if nm_.count("→") != 1:   # 業務フローの線（両端の手順が名前にある）だけ
                continue
            edges_.setdefault(nm_, []).extend(_segments(c))
    for k_, sg in edges_.items():   # 1 本の線を分けて描いた継ぎ目で交わりを見落とさないよう、同じ向きで続く線分をつなぐ
        merged = True
        while merged:
            merged = False
            for i in range(len(sg)):
                for j in range(len(sg)):
                    if i == j:
                        continue
                    (a, b), (c, d) = sg[i], sg[j]
                    same_x = abs(a[0] - b[0]) < 1 and abs(c[0] - d[0]) < 1 and abs(a[0] - c[0]) < 1
                    same_y = abs(a[1] - b[1]) < 1 and abs(c[1] - d[1]) < 1 and abs(a[1] - c[1]) < 1
                    if (same_x or same_y) and (abs(b[0] - c[0]) < 1 and abs(b[1] - c[1]) < 1):
                        sg[i] = (a, d)
                        del sg[j]
                        merged = True
                        break
                if merged:
                    break
    names = list(edges_)
    out = []
    for i, a in enumerate(names):
        fa, ta = a.split(":", 1)[1].split("→")
        for b in names[i + 1:]:
            fb, tb = b.split(":", 1)[1].split("→")
            if fa == fb or ta == tb:   # 同じ所から出る・同じ所へ入る線は途中で合わさるので数えない
                continue
            if any(_segs_cross(g1, g2) for g1 in edges_[a] for g2 in edges_[b]):
                out.append({"kind": "線どうしが交わる（警告）", "shape": a, "text": b})
    return out


BARE_SKIP = ("題", "見出し", "詳細と注記", "フッタ", "ページ")


def bare_slides(prs) -> list[dict]:
    """文の無い枚（表だけ・図だけ）の警告。本文の枚で、題・見出し・下の帯・フッタの他に文の枠（冒頭の文・箇条書き・本文）が無いもの。
    オーナー 2026-12-20「表だけ・図だけの頁を作らない」。節のどの枚にも文が無ければ対応表の節に lead、続きの枚なら要点の文（slide_points.py）を書くと消える。"""
    out, led = [], set()   # led: 文のある枚を持つ目次の項目
    for n, sl in enumerate(prs.slides, 1):
        if sl.slide_layout.name in ("表紙", "章扉", "目次"):
            continue
        has_fig = any(getattr(x, "has_table", False) and x.has_table for x in sl.shapes) or \
            any(x.name.startswith(("線:", "文書:") + FLOW_BOX) for x in sl.shapes)
        texts = [x for x in sl.shapes if x.has_text_frame and x.text_frame.text.strip() and not x.is_placeholder
                 and x.name in ("冒頭の文", "箇条書き", "この文書について")]
        body = [x for x in sl.placeholders if x.placeholder_format.idx == 1 and x.text_frame.text.strip()]
        head = next((x.text_frame.text for x in sl.shapes if x.name == "見出し"), None)
        if texts or body:
            led.add(head)
        elif has_fig:
            title = sl.shapes.title.text_frame.text[:30] if sl.shapes.title is not None else ""
            out.append({"slide": n, "kind": f"文の無い枚（表・図だけ。{f'{SP.DIR}/ に要点の文を書く' if head in led else '対応表の節に lead を書く'}）", "shape": "", "text": title})
    return out


def pptx_warnings(path: pathlib.Path, flow_fatal: bool = True) -> list[dict]:
    """失敗にしない見落とし: 線どうしの交わり・業務フローの線の重なりのうち警告のもの・表の升に原本の項目名（原本の文に書かれた項目名。直すのは原本の側）。"""
    prs = Presentation(str(path))
    out = [dict(w_, slide=n) for n, s in enumerate(prs.slides, 1) for w_ in line_cross_warnings(s)]
    out += [dict(w_, slide=n) for n, s in enumerate(prs.slides, 1) for w_ in line_overlaps(s, flow_fatal=flow_fatal) if not w_["fatal"]]
    out += bare_slides(prs)
    for n, s in enumerate(prs.slides, 1):
        for shp in s.shapes:
            if shp.has_table:
                for r in shp.table.rows:
                    for c in r.cells:
                        m = KEY_RE.search(c.text)
                        if m:
                            out.append({"slide": n, "kind": "表の升に原本の項目名（警告）", "shape": shp.name, "text": c.text[max(0, m.start() - 15):m.end() + 10]})
    return out


def toc_mismatches(prs) -> list[dict]:
    """目次と見出しの突き合わせ（致命）: 目次より後の本文の枚は、題の上の見出しが目次のどれかの項目と同じ文字であること。
    章扉は「章の番号. 題」が目次の章の項目と同じであること。目次の項目に頁があれば、その頁の見出し（章扉は章）と同じであること。"""
    slides = list(prs.slides)
    tocs = [n for n, sl in enumerate(slides, 1) if sl.slide_layout.name == "目次"]
    if not tocs:
        return [{"slide": 1, "kind": "目次が無い", "shape": "", "fatal": True}]
    items, pages = set(), []
    for n in tocs:
        shapes = list(slides[n - 1].shapes)
        for k, shp in enumerate(shapes):
            if shp.name == "目次の項目":
                t = shp.text_frame.text.replace("\v", "").strip()   # 段落の中の改行（文節で折った所）は見ない
                items.add(t)
                nxt = shapes[k + 1] if k + 1 < len(shapes) else None
                if nxt is not None and nxt.name == "目次の頁":
                    pages.append((t, int(re.sub(r"\D", "", nxt.text_frame.text) or 0), n))
    out = []
    shown = {}
    for n, sl in enumerate(slides, 1):
        if n <= tocs[-1] or sl.slide_layout.name in ("表紙", "目次"):
            continue
        if sl.slide_layout.name == "章扉":
            num = next((x.text_frame.text.strip() for x in sl.shapes if x.name == "章の番号"), "")
            ttl = sl.shapes.title.text_frame.text.replace("\v", "").strip() if sl.shapes.title is not None else ""
            t = f"{num}. {ttl}"
        else:
            t = next((x.text_frame.text.replace("\v", "").strip() for x in sl.shapes if x.name == "見出し"), None)
            if t is None:
                out.append({"slide": n, "kind": "見出しが無い（目次の項目を出す）", "shape": "", "fatal": True})
                continue
        shown.setdefault(n, t)
        if t not in items:
            out.append({"slide": n, "kind": "見出しが目次に無い", "shape": "見出し", "text": t, "fatal": True})
    for t, pg, n in pages:
        if pg < 1 or pg > len(slides):
            out.append({"slide": n, "kind": "目次の頁が無い枚を指す", "shape": "目次の頁", "text": f"{t} p.{pg}", "fatal": True})
        elif shown.get(pg) != t and not shown.get(pg, "").startswith(t.split(" ")[0].rstrip(".") + "-"):
            # 項目の頁は、その項目（か、その下の項目）が最初に見出しに出る枚
            out.append({"slide": n, "kind": "目次の頁と見出しが合わない", "shape": "目次の頁", "text": f"{t} → p.{pg}（{shown.get(pg, '見出しなし')}）", "fatal": True})
    return out


DOC_MAP_HINT = "位置づけの図の字が、線を束ねた全体図か分野の図で下限を割る。目録（docs/documents.yaml）の map: false と map_with で、近い文書を 1 つの箱に含める"


def doc_map_crossings(slide) -> list[dict]:
    """位置づけの図の線が、つながない箱を横切っていないか（枠の線に触れるだけのものは数えない）。"""
    boxes = [x for x in slide.shapes if x.name.startswith(("文書:", "文書の枠:")) and x.width]
    out = []
    for c in slide.shapes:
        if not (c.name.startswith("線:") and hasattr(c, "begin_x")):
            continue
        ends = set(re.sub(r"（\d+/\d+）$", "", c.name).split(":", 1)[1].split("→"))
        for b in boxes:
            u = b.name.removeprefix("文書の").removeprefix("文書:")
            g = Pt(1)
            if u not in ends and any(_cross(seg, (b.left + g, b.top + g, b.left + b.width - g, b.top + b.height - g)) for seg in _segments(c)) \
                    and not any(e.startswith("枠:") and _inside(b, next((x for x in boxes if x.name == f"文書の{e}"), None)) for e in ends):
                out.append({"kind": "線が箱を横切る", "shape": c.name, "text": b.name, "fatal": True})
    return out


def _inside(a, b) -> bool:
    return b is not None and a.left >= b.left and a.top >= b.top and a.left + a.width <= b.left + b.width + 1 and a.top + a.height <= b.top + b.height + 1


def check_pptx(path: pathlib.Path, toc: bool = True, flow_fatal: bool = True) -> list[dict]:
    """ファイルだけで見る崩れ: スライドの外・10pt 未満・文字のあふれ（見込み）・「…」で切った文字・表のはみ出し・3 行になる題・
    目次と見出しの不一致（toc=False は様式の型の見本だけ。見本は目次と本編を持たない）。"""
    prs = Presentation(str(path))
    sw, sh = prs.slide_width, prs.slide_height
    out = toc_mismatches(prs) if toc else []
    for n, s in enumerate(prs.slides, 1):
        out += [dict(x, slide=n) for x in line_crossings(s)]
        out += [dict(x, slide=n) for x in line_overlaps(s, flow_fatal=flow_fatal) if x["fatal"]]
        band = next((x.top for x in s.shapes if x.name == "詳細と注記"), NOTE_TOP) - Pt(2)   # PowerPoint で測る検査と同じ限り
        pos = s.shapes.title is not None and s.shapes.title.text_frame.text.startswith(DOC_MAP_TITLES)
        cloud = any(x.name.startswith("構成:") for x in s.shapes)   # クラウドの構成図の枚
        sysflow = any(x.name.startswith("システム化業務フロー:") for x in s.shapes)   # 業務の全体の図の枚
        bare = sysflow and not any(x.name == "詳細と注記" for x in s.shapes)   # 下の帯が無い枚は、文書の名前と頁の手前まで図に使う
        if bare:
            out += [{"slide": n, "kind": "図が下の帯に重なる", "shape": x.name, "over_pt": round((x.top + x.height - FOOT_TOP) / 12700, 1)}
                    for x in s.shapes if ":" in x.name and x.top + x.height > FOOT_TOP - Pt(2)]
        out += [dict(x, slide=n) for x in doc_map_crossings(s)] if pos else []
        for shp in s.shapes:
            if shp.width is None:
                continue
            if ":" in shp.name and not shp.has_table and not bare and shp.top < band < shp.top + shp.height:
                out.append({"slide": n, "kind": "図が下の帯に重なる", "shape": shp.name,
                            "over_pt": round((shp.top + shp.height - band) / 12700, 1),
                            **({"hint": DOC_MAP_HINT} if pos and is_doc_map_shape(shp.name) else {})})
            if shp.left < 0 or shp.top < 0 or shp.left + shp.width > sw + 1 or shp.top + shp.height > sh + 1:
                out.append({"slide": n, "kind": "スライドの外", "shape": shp.name})
            if shp.has_text_frame:
                for p in shp.text_frame.paragraphs:
                    for r in p.runs:
                        lo = DOC_MAP_MIN_PT if pos and is_doc_map_shape(shp.name) else CLOUD_MIN_PT if cloud and is_cloud_shape(shp.name) \
                            else SYSTEM_FLOW_MIN_PT if sysflow and shp.name.startswith(("システム化業務フロー:", "手順:", "開始:", "凡例:", "アイコン:")) else MIN_PT   # 位置づけの図・クラウドの構成図だけ下限が別（style.yaml の size.doc_map・cloud_overview）
                        if r.font.size is not None and r.font.size.pt < lo - 0.01:
                            out.append({"slide": n, "kind": f"{lo:g}pt 未満の字", "shape": shp.name, "pt": r.font.size.pt,
                                        **({"hint": DOC_MAP_HINT} if pos and is_doc_map_shape(shp.name) else {})})
                txt = shp.text_frame.text
                for kind_, rx in (("人の ID（SH-NN）が見える", SH_RE), ("YAML の名前が見える", YAML_RE), ("原本の項目名が見える", KEY_RE)):
                    if rx.search(txt) and not shp.name.startswith("コード"):
                        out.append({"slide": n, "kind": kind_, "shape": shp.name, "text": rx.search(txt).group(0), "fatal": True})
                if any(e in txt for e in ELLIPSIS):
                    out.append({"slide": n, "kind": "「…」で切った文字", "shape": shp.name, "text": txt[:40]})
                if txt.strip() and shp.height:
                    iw, ih = _inner(shp)
                    need = 0
                    # 題と下の帯の注記は「。」「、」で必ず改行する決まりの外（描くときと同じ数え方。131）
                    br = "" if shp.name in ("詳細と注記", "凡例") or (shp.is_placeholder and shp.placeholder_format.idx == 0) else None
                    for p in shp.text_frame.paragraphs:
                        pt = max([r.font.size.pt for r in p.runs if r.font.size] or [SIZES["body"]])
                        need += Pt(pt * 1.25) * est_lines(p.text or " ", iw, pt, br)
                    if shp.is_placeholder:
                        if shp.placeholder_format.idx == 0 and need > Pt(SIZES["title"] * 1.25) * 2 + Inches(0.05):
                            out.append({"slide": n, "kind": "題が 3 行以上", "shape": shp.name, "text": txt[:40]})
                    elif need > ih * 1.08:
                        out.append({"slide": n, "kind": "文字が枠からあふれる見込み", "shape": shp.name, "text": txt[:40]})
            if shp.has_table:
                t = shp.table
                if shp.left + sum(c.width for c in t.columns) > sw + 1:
                    out.append({"slide": n, "kind": "表が右へはみ出す", "shape": shp.name})
                cw = [c.width for c in t.columns]

                def span_ws(r):   # 結合した升は、またがる列の幅の合計で測る（結合で隠れた升は文字が無い）
                    out = []
                    for j, c in enumerate(r.cells):
                        out.append(sum(cw[j:j + c.span_width]) if c.is_merge_origin else cw[j])
                    return out
                sizes = [x.font.size.pt for r in t.rows for c in r.cells for p in c.text_frame.paragraphs for x in p.runs if x.font.size]
                tpt = max(sizes) if sizes else SIZES["table"]   # 小さい字の表は、その字で高さを見積もる
                if shp.name == ST_TABLE:
                    need = sum(max(_st_row_need(list(r.cells), cw), r.height) for r in t.rows)
                else:
                    need = sum(max(row_height([c.text for c in r.cells], span_ws(r), tpt), r.height) for r in t.rows)
                if shp.top + need > min(BODY_BOTTOM + Inches(0.12), band):
                    out.append({"slide": n, "kind": "表が下へはみ出す見込み", "shape": shp.name,
                                "over_pt": round((shp.top + need - band) / 12700, 1)})
                for r in t.rows:
                    for c in r.cells:
                        if any(e in c.text for e in ELLIPSIS):
                            out.append({"slide": n, "kind": "「…」で切った文字（表）", "shape": shp.name, "text": c.text[:40]})
                        for kind_, rx in (("人の ID（SH-NN）が見える（表）", SH_RE), ("YAML の名前が見える（表）", YAML_RE)):
                            if rx.search(c.text):
                                out.append({"slide": n, "kind": kind_, "shape": shp.name, "text": rx.search(c.text).group(0), "fatal": True})
    return out


# ---------------------------------------------------------------- 見た目の確認（PDF → PNG）
@pdf_guard.guard()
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
    bare = {x["slide"] for x in m["shapes"] if x["name"].startswith("システム化業務フロー:")} - set(note)   # 業務の全体の図の枚は、下の帯が無い
    out = []
    for x in m["shapes"]:
        if x["name"] == "詳細と注記" or not (x["table"] or ":" in x["name"]):
            continue
        lim = note.get(x["slide"], (FOOT_TOP if x["slide"] in bare else NOTE_TOP) / 12700) - 2  # ポイント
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


@pdf_guard.guard()
def visual(path: pathlib.Path, out: pathlib.Path, soffice: str | None = None, dpi=100, engine: str = "libreoffice") -> dict:
    """PNG にして見る。engine: libreoffice（既定）・office（本物の PowerPoint。Windows の Office が要る）・auto（Office があれば office）。"""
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
    pdf = out / (path.stem + ".pdf")
    mine = re.compile(rf"{re.escape(path.stem)}(\.pdf|-\d{{3,}}\.png)")
    for p in out.iterdir():   # 本が開けないときに、前の回の PDF と画像を新しい結果と見ない
        if mine.fullmatch(p.name):
            p.unlink()
    r = subprocess.run([soffice, "--headless", "--convert-to", "pdf", "--outdir", str(out), str(path)], capture_output=True, text=True, timeout=600)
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


def coverage_line(f, v_) -> str:
    if v_.get("owner"):
        return f"{f}: 全 {v_['total']}・受け持ち {v_['owner']}（スライドでは並べない）"
    grp = f"・この文書で受け持つ {v_['own']}（{'・'.join(v_['shared_with'])} と合わせて見る）" if v_.get("shared_with") else ""
    return (f"{f}: 全 {v_['total']}・残り {len(v_['missing'])}・対象外 {v_['excluded']}{grp}（{'必須' if v_['required'] else '候補'}）"
            + (f" 例 {v_['missing'][:5]}" if v_["missing"] else ""))


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    sub = ap.add_subparsers(dest="cmd", required=True)
    t = sub.add_parser("template")
    t.add_argument("--out", default=str(TEMPLATE))
    t.add_argument("--office-fit", choices=["auto", "off"], default="off", help="auto: PowerPoint（本物の Office）があれば実際の高さを測り、表が帯に重なれば作り直す（既定は off）")
    r = sub.add_parser("render")
    r.add_argument("--root", default=".")
    r.add_argument("--out", default=None, help="出力先。省略すると <root>/deliverables/{工程}/{文書のフォルダ}/（文書 ID の工程の文字で決める）")
    r.add_argument("--mapping", default=None, help="対応表を 1 つだけ回す。省略すると templates/slides/ の対応表（document.id を持つもの）を全部")
    r.add_argument("--office-fit", choices=["auto", "off"], default="off", help="auto: PowerPoint（本物の Office）があれば実際の高さを測り、表が帯に重なれば作り直す（既定は off）")
    c = sub.add_parser("coverage")
    c.add_argument("--mapping", default=None, help="省略すると templates/slides/ の対応表を全部")
    k = sub.add_parser("check")
    k.add_argument("pptx")
    v = sub.add_parser("visual")
    v.add_argument("pptx")
    v.add_argument("--out", required=True)
    v.add_argument("--engine", choices=["auto", "office", "libreoffice"], default="libreoffice", help="既定は libreoffice。auto: Windows の PowerPoint があれば office")
    a = ap.parse_args(argv)
    if a.cmd == "template":
        p = build_template(pathlib.Path(a.out))
        fit = fit_with_office(lambda: build_template(pathlib.Path(a.out)), p) if a.office_fit == "auto" else {"office": False, "issues": []}
        prs = Presentation(str(p))
        print(f"様式: {p}（レイアウト {len(prs.slide_layouts)}・型の見本 {len(prs.slides)} 枚）")
        _print_fit(fit)
        bad = check_pptx(p, toc=False) + fit["issues"]
        print(f"崩れの検査（ファイル）: {len(bad)} 件")
        for b in bad:
            print("  ", b)
        return 1 if bad else 0
    if a.cmd == "render":
        import render_forms
        root = pathlib.Path(a.root).resolve()
        maps = [pathlib.Path(a.mapping)] if a.mapping else list(mappings().values())   # 省略すると templates/slides/ の対応表を全部
        fail = 0
        for mp in maps:
            doc = yaml.safe_load(mp.read_text(encoding="utf-8"))["document"]
            entry = next((d for d in render_forms.load_catalog(root)[0].get("documents") or [] if d.get("id") == doc["id"]), doc)
            out = pathlib.Path(a.out) if a.out else deliverable_dir(root, entry)
            res = build(root, out / f"{doc['id']}_{doc.get('file_name', 'slides')}.pptx", mp, a.office_fit)
            _print_fit(res["fit"])
            print(f"見本: {res['path']}（{res['slides']} 枚・対応表 {mp.name}）")
            for f, v_ in res["coverage"].items():
                print("網羅 " + coverage_line(f, v_))
            print(f"崩れの検査（ファイル）: {len(res['issues'])} 件")
            for b in res["issues"][:30]:
                print("  ", b)
            if res.get("warnings"):
                print(f"警告（失敗にしない）: {len(res['warnings'])} 件")
                for b in res["warnings"][:30]:
                    print("  ", b)
            fail |= bool(res["issues"] or res["missing"])
        return 1 if fail else 0
    if a.cmd == "coverage":
        bad = False
        for mp in ([pathlib.Path(a.mapping)] if a.mapping else list(mappings().values())):
            for f, v_ in coverage(mp).items():
                print(f"{mp.name} " + coverage_line(f, v_))
                bad |= bool(v_["missing"] and v_["required"])
        return 1 if bad else 0
    if a.cmd == "check":
        bad = check_pptx(pathlib.Path(a.pptx), flow_fatal=flow_overlap_fatal(pathlib.Path.cwd()))
        for b in bad:
            print(b)
        print(f"崩れ {len(bad)} 件")
        return 1 if bad else 0
    if a.cmd == "visual":
        res = visual(pathlib.Path(a.pptx), pathlib.Path(a.out), engine=a.engine)
        print(json.dumps({k_: v_ for k_, v_ in res.items() if k_ != "pngs"}, ensure_ascii=False, indent=1)[:3000])
        return 1 if res.get("issues") or res.get("error") else 0
    return 2


# インフラ方針書・インフラ設計書の環境の全体像（tools/infra_docs.py。オーナー指示 2026-12-20）
import infra_docs as _infra_docs  # noqa: E402
_infra_docs.register_slides(sys.modules[__name__])

if __name__ == "__main__":
    sys.exit(main())
