"""diagrams — 原本の YAML から、文書に載せる図（インラインの SVG）を自動の配置で描く。

cc-sier の ERP の図の生成器（tools/visual/gen-erp-diagrams.py）の考え方を汎用にしたもの。
ERP の図は座標を手で決めているが、ここでは件数や文の長さが変わっても崩れないように、配置を計算で決める。

図の役目（オーナーの考え方 2026-12-19）: HTML・PowerPoint は「見せる層」。図で全体を掴ませ、詳細は文書の表で
押さえて認識がずれないようにする。そのため:
- 図の中の要素は必ず原本の ID を持ち、詳細の表の行（`#id-{ID}`）へリンクする。図にしか無い情報は作らない
  （図と表は同じ YAML から出す。ここで新しい事実を足さない。推したもの・原本に無いものは図の下に書く）
- 図の中の文字は「…」で切らない。行に短い名前 `label` があればそれを、無ければ全文を出し、箱は全文が収まる
  高さまで伸ばす（同じ段の箱の高さはそろえる）。`<title>` には常に全文。箱の幅で 4 行を超える文は、図の下に
  「短い名前（label）が無い長い文」として ID を出す
- 図で省いたもの（「他 N 件」）は、図の下に「詳細は表 …」として示す
- 図の下に「この図で分かること」（purpose）を 1〜2 行出せる。文言は目録から渡す

決まり（ERP の図と同じ）:
- 返す HTML の中で `<svg viewBox=...>` は行頭に置く。`role="img"` と `aria-label` を付ける
- 幅は `width:100%;height:auto;max-width:NNNpx`。狭い画面では `.fig-scroll` の中で横に送る
- 色は CSS 変数（--text・--muted・--border・--bg・--bg2・--bg3・--accent）。ライトとダークの両方に効く。
  強調（未決の橙・危険の赤・済の緑・外部の青）は `var(--warn, 既定の色)` の形で、変数が無くても色が出る
- 外部の CDN・フォント・画像を読まない
- 要素の種類ごとの形（人・画面・API・バッチ・DB・保管・キュー・文書・外部のシステム 等）は
  `templates/icons/shapes.yaml` の語彙にそろえる（スライドの生成も同じ名前を使う）。描き方は `shape_svg()`

組み込み口: `render_figure(kind, data, *, doc_id, of=None, purpose=None, detail=None) -> str`。
  data は原本の YAML を「ファイル名の拡張子を除いた名前 → 読んだ中身」にした dict。
  描けないときは、図の代わりに何が足りないかを 1 行の `<p class="fig-missing">` で返す。
  業務フローの詳細の表は `flow_table(data, bp_id)`（行のデータ）・`flow_table_html(data, bp_id)`。

手元で全部の図を見る:
  uv run python tools/diagrams.py --root . --out .claude/state/tmp/diagrams.html
"""
from __future__ import annotations

import argparse
import html
import itertools
import pathlib
import re
import sys
import unicodedata
from typing import Any, Callable
import id_shapes

import source_yaml as yaml

import line_breaks as _lb
import org_layout as _org
from naming import external_if
import people as _people

import doc_style as ST

# ── 色: すべて CSS 変数。固定色は var() の既定の値としてだけ使う ──
T, M = "var(--text)", "var(--muted)"
BD, BD2 = "var(--border)", "var(--border2,var(--muted))"
BG, BG2, BG3 = "var(--bg)", "var(--bg2)", "var(--bg3)"
AC = "var(--accent)"
WARN = "var(--warn,#b9671a)"      # 未決（TBD）
NG = "var(--ng,#b4382f)"          # 危険・高
OK = "var(--ok,#3b7d56)"          # 済・対応あり
INFO = "var(--info,#4f6fa8)"      # 外部・連携
SYSF = f"color-mix(in srgb,{AC} 14%,{BG2})"     # 新しいシステムの塗り
EXTF = f"color-mix(in srgb,{INFO} 13%,{BG2})"   # 外部のシステムの塗り

FONT = "font-family:" + ST.font_css().replace('"', "'")   # 字体は templates/style.yaml（SVG の属性の中なので一重引用符）

ID_RE = id_shapes.FIGURE_RE
TBD_RE = re.compile(r"TBD|未定|未決")
LONG_LINES = 4          # 箱の幅でこの行数を超える文は「label が無い長い文」として図の下に出す
LABEL_MAX = 20          # label の目安の字数（spec_check の警告の閾値）


# ════════════════════════════════════════════════════════════
# 文字: 幅の見積もり・折り返し・ID のリンク
# ════════════════════════════════════════════════════════════
def esc(s: Any) -> str:
    return html.escape(str(s), quote=True)


def norm(s: Any) -> str:
    return re.sub(r"\s+", " ", str(s if s is not None else "")).strip()


def char_w(ch: str, size: float) -> float:
    if ch == " ":
        return size * 0.32
    if unicodedata.east_asian_width(ch) in ("W", "F", "A"):
        return size * 1.0
    return size * 0.6


def _tw(s: str, size: float) -> float:
    return sum(char_w(c, size) for c in s)


def text_w(s: str, size: float) -> float:
    """読み手の言葉に直した後の幅（ID を名前に言い換えると長さが変わるため）。"""
    return _tw(reader(s), size)


def _tokens(s: str) -> list[str]:
    """折り返しの単位。英数字の連なり（ID・数値）は切らない。"""
    return re.findall(r"[A-Za-z0-9][A-Za-z0-9._/:%+\-]*|\s+|.", s)


# ---------------------------------------------------------------- 読み手の言葉（オーナーの方針 2026-12-19）
# 人が読む面（図の文字・注記・表）に、YAML のファイル名・項目名と人の ID（SH-NN）を出さない。
# 人は呼び名（people.py）。YAML の項目名は読み手の言葉に置き換える（「flow（原本）」→「手順の流れ」）。
_PP = _people.People()

FILE_WORDS = {
    "business-requirements": "業務要件", "stakeholders": "ステークホルダーの一覧", "plan": "計画", "architecture": "全体の構成",
    "estimate": "見積", "functional-requirements": "機能要件", "nonfunctional-requirements": "非機能要件", "scope": "範囲",
    "inquiries": "問合せ一覧", "rfp-items": "RFP の項目", "requests": "要望", "risks": "リスク", "glossary": "用語集",
    "intake": "受け付けた資料", "documents": "成果物の目録", "lists": "選択肢の一覧", "data-model": "データモデル（概念）",
}
FIELD_WORDS = {
    "flow": "手順の流れ", "label": "短い名前", "actor": "担当", "actors": "担当", "master_schedule": "大日程",
    "next_process": "次の業務", "phases": "業務の区分", "phase": "業務の区分", "states": "状態", "transitions": "遷移",
    "when": "条件", "decision": "判断の問い", "trigger": "きっかけ", "outcomes": "終わり", "outcome": "終わり",
    "processes": "業務の一覧", "system_scope": "システムの範囲", "to_be": "あるべき姿", "as_is": "今の姿",
    "schedule": "スケジュール", "wbs": "WBS", "milestones": "マイルストーン", "order": "並び順", "means": "手段",
    "counterpart": "相手", "direction": "向き", "target_roles": "対象の人", "members": "体制", "costs": "費用",
    "branch": "分かれ目", "kind": "種類", "shape": "形", "zones": "区画", "zone": "区画", "layers": "層", "of": "対象",
    "by": "担当", "step": "手順の文", "steps": "手順", "items": "項目", "route": "行き先", "source": "出どころ",
    "fn": "機能", "ref": "参照", "org": "組織", "role": "役割", "status": "状態", "unit": "単位", "tech": "技術",
    "reports_to": "上下の関係", "side": "立場", "meetings": "会議体", "attendees": "出席者", "communication": "やり取り",
    "influence": "影響力", "interest": "関心", "effort_days": "工数", "after": "前の作業", "start": "始まり", "end": "終わり",
    "assumed_total": "仮定の合計", "deliverables": "成果物", "out_of_scope": "対象外", "from": "元", "to": "行き先",
    "plan": "計画", "estimate": "見積", "volume": "量", "where": "場所", "on_overview": "全体図に描くか", "places": "拠点",
}


_KEEP = re.compile("\ue000([^\ue001]*)\ue001")
_KEEPREF = re.compile("\ue004([^\ue005]*)\ue005")   # 参照の一覧（問合せの列など）の ID はそのまま残す


def keep_ids(ids) -> str:
    """参照の ID の並び（問合せ・未決の一覧）を、説明の文の ID を消す処理から守って「・」でつなぐ。"""
    return "・".join(f"\ue004{i}\ue005" for i in _as_list(ids) if norm(i))   # nid の「名前（ID）」の ID（見出しの小さな従のリンクとして残す）
_RCACHE: dict[str, str] = {}


def set_people(data: dict | None) -> None:
    """人と ID の呼び名を data（全部の原本）から用意する。図・表を作る入口で呼ぶ。
    説明の文の ID は people.Names.prose で日本語に（名前の ID は名前に、問合せ・RFP などの参照は文から消す）。"""
    global _PP
    rows: list[dict] = []
    stack: list[Any] = list((data or {}).values())
    while stack:
        x = stack.pop()
        if isinstance(x, dict):
            if isinstance(x.get("id"), str):
                rows.append(x)
            stack.extend(x.values())
        elif isinstance(x, list):
            stack.extend(x)
    _PP = _people.Names(rows, _items((data or {}).get("stakeholders"), "items"))
    _RCACHE.clear()


def _field_sp(m: re.Match) -> str:
    """項目名を言い換え、前後の空白は和文どうしなら詰める。"""
    w = FIELD_WORDS.get(m.group(1))
    if not w:
        return m.group(0)
    src = m.string
    left = m.group(0).startswith(" ") and m.start() > 0 and src[m.start() - 1].isascii()
    right = m.group(0).endswith(" ") and m.end() < len(src) and src[m.end()].isascii()
    return (" " if left else "") + w + (" " if right else "")


def reader(s: Any) -> str:
    """人が読む文に直す: 人の ID → 呼び名、YAML のファイル名・項目名 → 読み手の言葉。"""
    if s is None:
        return ""
    src = str(s)
    hit = _RCACHE.get(src)
    if hit is not None:
        return hit
    keep: list[str] = []

    def hold(m: re.Match) -> str:
        keep.append(m.group(1))
        return f"\ue002{len(keep) - 1}\ue003"

    refs: list[str] = []

    def hold_ref(m: re.Match) -> str:
        refs.append(m.group(1))
        return f"\ue006{len(refs) - 1}\ue007"

    s = _KEEPREF.sub(hold_ref, _KEEP.sub(hold, src))
    s = _PP.prose(s) if hasattr(_PP, "prose") else _PP.humanize(s)
    s = _PP.humanize(s)
    if re.search(r"[a-z_]{2,}|原本", s):
        s = _reader_words(s)
    s = re.sub("\ue002(\\d+)\ue003", lambda m: f"（{keep[int(m.group(1))]}）", s)
    s = re.sub("\ue006(\\d+)\ue007", lambda m: refs[int(m.group(1))], s)
    _RCACHE[src] = s
    _RCACHE.setdefault(s, s)   # 直した後の文をもう一度通しても変えない（二度通しで見出しの ID が消えないように）
    return s


def _reader_words(s: str) -> str:
    s = re.sub(r"(?<![A-Za-z0-9_/.-])(?:[\w.-]+/)*([a-z][a-z0-9-]*)\.yaml", lambda m: FILE_WORDS.get(m.group(1), "原本"), s)
    s = re.sub(r"（原本）", "", s)
    s = re.sub(r"原本に無い", "記載が無い", s)
    s = re.sub(r"原本の(注記|行)", r"\1", s)
    s = s.replace("原本の", "").replace("原本に", "").replace("原本", "記載")
    # 「processes（業務の一覧）」のように項目名の後に言い換えがあれば言い換えだけ残す
    s = re.sub(r"(?<![A-Za-z0-9_])([a-z][a-z_]*)(?:\.[a-z_]+)*\s*（([^（）]{1,40})）",
               lambda m: m.group(2) if m.group(1) in FIELD_WORDS else m.group(0), s)
    s = re.sub(r" ?(?<![A-Za-z0-9_./-])([a-z][a-z_]*)(?![A-Za-z0-9_/-]) ?", _field_sp, s)
    s = re.sub(r"([^\s（）]{1,12})（\1）", r"\1", s)   # 「担当（担当）」→「担当」
    return s


def wrap(s: Any, width: float, size: float, max_lines: int | None = None) -> tuple[list[str], bool]:
    """幅に収まるように折り返す。図では max_lines を渡さない（切らない）。返り値は (行, 切ったか)。"""
    s = norm(reader(s))
    lines: list[str] = []
    cur = ""
    for tok in _tokens(s):
        if not cur and tok == " ":
            continue
        if not cur or _tw(cur + tok, size) <= width:
            cur += tok
            while _tw(cur, size) > width and len(cur) > 1:   # 1 つの塊が幅を超える
                i = len(cur)
                while i > 1 and _tw(cur[:i], size) > width:
                    i -= 1
                lines.append(cur[:i])
                cur = cur[i:]
        else:
            lines.append(cur.rstrip())
            cur = tok.lstrip()
    if cur.strip():
        lines.append(cur.rstrip())
    for k in range(1, len(lines)):   # 行頭に閉じ括弧・句読点を置かない（前の行の最後の字を送る）
        if lines[k][:1] in "）)」』】、。，．・：:" and len(lines[k - 1]) > 1:
            if _tw(lines[k - 1] + lines[k][0], size) <= width * 1.08:   # まず前の行にぶら下げる
                lines[k - 1], lines[k] = lines[k - 1] + lines[k][0], lines[k][1:].lstrip()
                continue
            if re.search(r"[A-Za-z0-9-]$", lines[k - 1]):   # 英数字（ID など）は割らない
                continue
            moved = lines[k - 1][-1] + lines[k]
            if _tw(moved, size) <= width:
                lines[k - 1], lines[k] = lines[k - 1][:-1], moved
    for k in range(len(lines) - 1):   # 行末に開き括弧を残さない
        if len(lines[k]) > 1 and lines[k][-1] in "（(「『【" and _tw(lines[k][-1] + lines[k + 1], size) <= width * 1.08:
            lines[k], lines[k + 1] = lines[k][:-1], lines[k][-1] + lines[k + 1]
    lines = [x for x in lines if x]
    cut = max_lines is not None and len(lines) > max_lines
    if cut:
        lines = lines[:max_lines]
        last = lines[-1]
        while last and _tw(last + "…", size) > width:
            last = last[:-1]
        lines[-1] = last + "…"
    return lines or [""], cut


def linkify(s: str, *, color: str = AC) -> str:
    """テキストを SVG の中身にし、ID を詳細の表の行へのリンクにする。"""
    out, pos = [], 0
    for m in ID_RE.finditer(s):
        out.append(esc(s[pos:m.start()]))
        i = m.group(0)
        out.append(f'<a href="#id-{i}"><tspan fill="{M}" font-size="0.82em" font-weight="400" '
                   f'text-decoration="underline">{i}</tspan></a>')   # ID は従: 小さく灰色のリンク
        pos = m.end()
    out.append(esc(s[pos:]))
    return "".join(out)


def text(x: float, y: float, s: Any, *, size: float = 12, fill: str = T, weight: int = 400,
         anchor: str = "start", width: float | None = None, max_lines: int | None = None,
         lh: float = 1.3, link: bool = True, title: str | None = None) -> tuple[str, float, bool]:
    """複数行の文字（y は 1 行目の上端）。切らない（max_lines は互換のため受け取るだけ）。返り値は (SVG, 高さ, False)。"""
    s = reader(s)
    lines = wrap(s, width, size)[0] if width else [norm(s)]
    h = size * lh * len(lines)
    spans = []
    for k, ln in enumerate(lines):
        body = linkify(ln) if link else esc(ln)
        spans.append(f'<tspan x="{x:.1f}" y="{y + size * 0.92 + k * size * lh:.1f}">{body}</tspan>')
    tt = f"<title>{esc(title)}</title>" if title and norm(title) != norm(s) else ""
    svg = (f'<text font-size="{size}" fill="{fill}" font-weight="{weight}" '
           f'text-anchor="{anchor}">{tt}{"".join(spans)}</text>')
    return svg, h, False


def text_h(s: Any, width: float | None, size: float, lh: float = 1.3) -> float:
    """折り返したときの高さ。"""
    return size * lh * (len(wrap(s, width, size)[0]) if width else 1)


def n_lines(s: Any, width: float, size: float) -> int:
    return len(wrap(s, width, size)[0])


def short(s: Any, n: int = 28) -> str:
    """図に出す文字。切らない（2026-12-19 のオーナーの指示）。空白をそろえるだけ。n は互換のため残す。"""
    return norm(s)


def label_of(row: Any, *keys: str) -> str:
    """図に出す文字: 行に `label`（短い名前）があればそれ、無ければ keys の最初の空でない値（全文）。"""
    if not isinstance(row, dict):
        return norm(row)
    if norm(row.get("label")):
        return norm(row.get("label"))
    return full_of(row, *keys)


def full_of(row: Any, *keys: str) -> str:
    """<title> に出す全文。"""
    if not isinstance(row, dict):
        return norm(row)
    for k in keys:
        v = row.get(k)
        if v is not None and norm(v):
            return norm(" ".join(map(str, v)) if isinstance(v, list) else v)
    return ""


def is_tbd(*vals: Any) -> bool:
    return any(v is not None and TBD_RE.search(str(v)) for v in vals)


# ════════════════════════════════════════════════════════════
# 部品: 枠・箱・矢印・凡例・図の包み
# ════════════════════════════════════════════════════════════
def box_need(label: Any, w: float, *, size: float = 11.5, sub: Any = "", lpad: float = 0, rpad: float = 0,
             extra: float = 0) -> float:
    """箱 w の中に label（と sub）を切らずに入れるのに要る高さ。"""
    tw = (w - lpad - rpad - 14) * 0.92
    h1 = text_h(label, tw, size)
    h2 = text_h(sub, tw, size - 2) + 2 if norm(sub) else 0
    return h1 + h2 + 12 + extra


class Fig:
    """1 枚の図を組み立てる。省いたもの・label の無い長い文を数え、図の下に出す。"""

    def __init__(self, kind: str, doc_id: str):
        self.uid = re.sub(r"[^A-Za-z0-9]", "", f"{doc_id}{kind}")[:14] + str(next(_seq))
        self.parts: list[str] = []
        self.omitted: list[str] = []   # 「他 N 件」等で省いた説明
        self.long: list[str] = []      # label が無く、箱の幅で 4 行を超えた文の ID
        self.guessed: list[str] = []   # 原本に無く推したもの（図の下に出す）

    def add(self, s: str) -> None:
        self.parts.append(s)

    def text(self, *a, **k) -> float:
        svg, h, _ = text(*a, **k)
        self.parts.append(svg)
        return h

    def note_long(self, s: Any, width: float, size: float, ref: Any) -> None:
        if ref and n_lines(s, width, size) > LONG_LINES and str(ref) not in self.long:
            self.long.append(str(ref))

    def box(self, x, y, w, h, label, *, sub="", fill=BG2, stroke=BD, dash=False, size=11.5,
            weight=600, max_lines=None, tbd=False, shadow=True, sub_lines=None, href: str | None = None,
            rx: float = 6, lpad: float = 0, rpad: float = 0, title: str | None = None, ref: str | None = None,
            sw: float = 1.3, shape: str | None = None) -> float:
        """箱に見出しと補足。全文が入る高さまで伸ばし、使った高さを返す。tbd=True で橙の破線と「TBD」の札。
        href で箱ごと詳細の行へのリンク。shape を渡すと形（shapes.yaml の語彙）で描く。"""
        dash = dash or tbd
        link = href is None
        need = box_need(label, w, size=size, sub=sub, lpad=lpad, rpad=rpad)
        il, it, ir, ib = shape_inset(shape) if shape else (0, 0, 0, 0)
        h = max(h, need + it + ib)
        if href:
            self.add(f'<a href="{esc(href)}">')
        if title and norm(title) != norm(label):
            self.add(f"<g><title>{esc(reader(title))}</title>")
        sh = f' filter="url(#sh{self.uid})"' if shadow else ""
        col = WARN if tbd else stroke
        if shape:
            self.add(shape_svg(shape, x, y, w, h, stroke=col, fill=fill, dash=dash, sw=sw, extra=sh))
        else:
            self.add(rect(x, y, w, h, fill=fill, stroke=col, dash=dash, extra=sh, rx=rx, sw=sw))
        pad = 7
        bx, bw = x + lpad + il, w - lpad - rpad - il - ir
        tw = (bw - 2 * pad) * 0.92
        h1 = text_h(label, tw, size)
        h2 = text_h(sub, tw, size - 2) + 2 if norm(sub) else 0
        top = y + it + max(pad - 2, (h - it - ib - h1 - h2) / 2)
        self.text(bx + bw / 2, top, label, size=size, weight=weight, width=tw, anchor="middle", link=link)
        if norm(sub):
            self.text(bx + bw / 2, top + h1 + 2, sub, size=size - 2, fill=M, width=tw, anchor="middle", link=link)
        if tbd:
            self.add(tag(x + w - 4, y - 12, "TBD"))
        if title and norm(title) != norm(label):
            self.add("</g>")
        if href:
            self.add("</a>")
        r = ref or (ID_RE.search(str(label)).group(0) if ID_RE.search(str(label)) else
                    (href[4:] if href and href.startswith("#id-") else None))
        self.note_long(label, tw, size, r)
        return h

    def arrow(self, pts, **k) -> None:
        self.add(arrow(pts, uid=self.uid, **k))

    def legend(self, x, y, items, width: float = 980) -> float:
        svg, h = legend(x, y, items, self.uid, width=width)
        self.add(svg)
        return h

    def wrap(self, w, h, label, *, purpose: str | None = None, detail: str | None = None,
             notes: list[str] | None = None, min_w: int = 640, fig_id: str = "", max_w: float | None = None) -> str:
        notes = list(notes or [])
        if self.guessed:
            notes.append("推したもの（原本に無い）: " + "。".join(self.guessed))
        if self.long:
            notes.append(f"短い名前の無い長い文（箱の幅で {LONG_LINES} 行を超える）: {keep_ids(self.long)}。"
                         f"短い名前（{LABEL_MAX} 字まで）を書き足すと、図にはそれを出す")
        if self.omitted:
            where = f"詳細は{detail}" if detail else "詳細は表"
            notes.append(f"図で省いたもの: {'・'.join(self.omitted)}。{where}")
        return svg_wrap(w, h, label, "\n".join(self.parts), self.uid, purpose=purpose,
                        notes=notes, min_w=min_w, fig_id=fig_id, max_w=max_w)


_seq = itertools.count(1)


def rect(x, y, w, h, *, fill=BG2, stroke=BD, sw=1.3, rx=6, dash=False, extra="") -> str:
    d = ' stroke-dasharray="5 4"' if dash else ""
    return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" '
            f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}{extra}/>')


def tag(x, y, label, *, color=WARN, size=9.5) -> str:
    """小さい札（TBD・仮 など）。x は右端。"""
    w = text_w(label, size) + 10
    return (f'<rect x="{x - w:.1f}" y="{y:.1f}" width="{w:.1f}" height="{size + 6:.1f}" rx="3" fill="{color}"/>'
            f'<text x="{x - w / 2:.1f}" y="{y + size + 1.5:.1f}" font-size="{size}" font-weight="700" '
            f'text-anchor="middle" fill="#fff">{esc(label)}</text>')


def arrow(pts, *, color=M, marker="a", uid="", dash=False, sw=1.4, both=False, curve=False) -> str:
    if curve and len(pts) == 3:
        (x1, y1), (cx, cy), (x2, y2) = pts
        d = f"M{x1:.1f},{y1:.1f} Q{cx:.1f},{cy:.1f} {x2:.1f},{y2:.1f}"
    else:
        d = "M" + " L".join(f"{px:.1f},{py:.1f}" for px, py in pts)
    da = ' stroke-dasharray="5 4"' if dash is True else (f' stroke-dasharray="{dash}"' if dash else "")
    ms = f' marker-start="url(#{marker}{uid})"' if both else ""
    me = f' marker-end="url(#{marker}{uid})"' if marker else ""
    return f'<path d="{d}" fill="none" stroke="{color}" stroke-width="{sw}"{da}{ms}{me}/>'


def defs(uid: str) -> str:
    def mk(name: str, color: str, size: int = 7) -> str:
        return (f'<marker id="{name}{uid}" viewBox="0 0 10 10" refX="9" refY="5" '
                f'markerWidth="{size}" markerHeight="{size}" orient="auto-start-reverse">'
                f'<path d="M0 0 L10 5 L0 10 z" fill="{color}"/></marker>')
    return ("<defs>" + mk("a", M) + mk("aT", T) + mk("aA", AC) + mk("aI", INFO) + mk("aW", WARN)
            + f'<filter id="sh{uid}" x="-20%" y="-20%" width="140%" height="150%">'
              f'<feDropShadow dx="0" dy="1.5" stdDeviation="1.8" flood-opacity="0.14"/></filter>'
            + f'<pattern id="hz{uid}" width="6" height="6" patternUnits="userSpaceOnUse" '
              f'patternTransform="rotate(45)"><rect width="6" height="6" fill="{BG2}"/>'
              f'<line x1="0" y1="0" x2="0" y2="6" stroke="{WARN}" stroke-width="2.2" opacity=".6"/></pattern>'
            + "</defs>")


def legend(x, y, items: list[tuple[str, str]], uid: str, *, size=10.5, width: float = 980) -> tuple[str, float]:
    """凡例。items は (見本の種類, 文字)。幅を超えたら次の行へ送る。返り値は (SVG, 高さ)。

    見本の種類: box・sys・ext・tbd・out・hatch・line・dline・proc・scope・diamond・fill:色・shape:形の名前・glyph:印の名前・
    term（開始）・endterm（終了）・dec（判断）・dashline（破線の矢印）・bullet（●）・bullseye（◎）
    """
    o, cx, cy = [], x, y
    for kind, label in items:
        label = reader(label)
        need = 28 + text_w(label, size) + 18
        if cx > x and cx + need > x + width:
            cx, cy = x, cy + 22
        if kind == "box":
            o.append(rect(cx, cy, 22, 13, fill=BG2, stroke=BD, rx=3))
        elif kind == "sys":
            o.append(rect(cx, cy, 22, 13, fill=SYSF, stroke=AC, rx=3))
        elif kind == "ext":
            o.append(rect(cx, cy, 22, 13, fill=EXTF, stroke=INFO, rx=3))
        elif kind == "tbd":
            o.append(rect(cx, cy, 22, 13, fill=BG2, stroke=WARN, rx=3, dash=True))
        elif kind == "out":
            o.append(rect(cx, cy, 22, 13, fill=BG, stroke=BD2, rx=3, dash=True))
        elif kind == "hatch":
            o.append(rect(cx, cy, 22, 13, fill=f"url(#hz{uid})", stroke=WARN, rx=2))
        elif kind == "line":
            o.append(f'<line x1="{cx}" y1="{cy + 6.5}" x2="{cx + 22}" y2="{cy + 6.5}" stroke="{M}" '
                     f'stroke-width="1.4" marker-end="url(#a{uid})"/>')
        elif kind == "dline":
            o.append(f'<line x1="{cx}" y1="{cy + 6.5}" x2="{cx + 22}" y2="{cy + 6.5}" stroke="{INFO}" '
                     f'stroke-width="1.4" stroke-dasharray="4 3"/>')
        elif kind in ("line_na", "dash_na"):   # 矢じりの無い線（業務全体図: 向き未記載・渡すものの記載が無い）
            dash = ' stroke-dasharray="5 4"' if kind == "dash_na" else ""
            o.append(f'<line x1="{cx}" y1="{cy + 6.5}" x2="{cx + 22}" y2="{cy + 6.5}" stroke="{M}" stroke-width="1.4"{dash}/>')
        elif kind == "proc":      # 業務（業務全体図の角の丸い箱）
            o.append(rect(cx, cy - 1, 22, 15, fill=BG, stroke=AC, rx=7))
        elif kind == "scope":     # 範囲の破線
            o.append(f'<rect x="{cx}" y="{cy - 1}" width="22" height="15" rx="3" fill="none" stroke="{OK}" '
                     f'stroke-width="1.8" stroke-dasharray="6 3"/>')
        elif kind == "diamond":
            o.append(f'<path d="M{cx + 11},{cy} L{cx + 18},{cy + 6.5} L{cx + 11},{cy + 13} L{cx + 4},{cy + 6.5} Z" '
                     f'fill="{AC}"/>')
        elif kind == "dec":
            o.append(shape_svg("decision", cx, cy - 2, 22, 17, fill=BG2, stroke=T))
        elif kind == "term":
            o.append(shape_svg("start", cx, cy, 22, 13, fill=BG2, stroke=AC, sw=1.6))
        elif kind == "endterm":
            o.append(shape_svg("end", cx, cy, 22, 13, fill=BG2, stroke=T, sw=2.6))
        elif kind.startswith("shape:"):
            k = kind[6:]
            fill = SYSF if k in ("app", "api", "batch", "screen", "db", "storage", "queue", "auth", "monitor",
                                "network") else EXTF if k == "external" else BG2
            o.append(shape_svg(k, cx, cy - 3, 22, 19, fill=fill, stroke=INFO if k == "external" else AC, sw=1.1))
            o.append(shape_mark(k, cx, cy - 3, 22, 19))
        elif kind.startswith("glyph:"):
            o.append(glyph(kind[6:], cx + 4, cy - 2, 16))
        elif kind == "dashline":
            o.append(f'<line x1="{cx}" y1="{cy + 6.5}" x2="{cx + 22}" y2="{cy + 6.5}" stroke="{M}" '
                     f'stroke-width="1.4" stroke-dasharray="5 4" marker-end="url(#a{uid})"/>')
        elif kind == "bullet":
            o.append(f'<circle cx="{cx + 11}" cy="{cy + 6.5}" r="6" fill="{T}"/>')
        elif kind == "bullseye":
            o.append(f'<circle cx="{cx + 11}" cy="{cy + 6.5}" r="6.5" fill="{BG}" stroke="{T}" stroke-width="1.4"/>'
                     f'<circle cx="{cx + 11}" cy="{cy + 6.5}" r="3.4" fill="{T}"/>')
        elif kind.startswith("fill:"):
            o.append(rect(cx, cy, 22, 13, fill=kind[5:], stroke="none", rx=2))
        o.append(f'<text x="{cx + 28}" y="{cy + 10.5}" font-size="{size}" fill="{M}">{esc(reader(label))}</text>')
        cx += need
    return "".join(o), cy - y + 16


def _linkify_html(s: str) -> str:
    s = reader(s)
    return ID_RE.sub(lambda m: f'<a href="#id-{m.group(0)}">{m.group(0)}</a>', esc(s))


def svg_wrap(w: float, h: float, label: str, body: str, uid: str, *, min_w: int = 640,
             purpose: str | None = None, notes: list[str] | None = None, fig_id: str = "", max_w: float | None = None) -> str:
    """図を figure にする。svg は行頭に置く。図の下に「この図で分かること」と注記を出す。max_w: 広い頁で広げる上限（既定は図の幅）。"""
    body = re.sub(r"<title>(.*?)</title>", lambda m: f"<title>{esc(reader(html.unescape(m.group(1))))}</title>", body,
                  flags=re.S)   # マウスを載せた時の文も読み手の言葉に
    nid = f' id="{esc(fig_id)}"' if fig_id else ""
    cap = f'<figcaption class="fig-purpose">この図で分かること: {_linkify_html(purpose)}</figcaption>\n' if purpose else ""
    nt = "".join(f'<p class="fig-note">{_linkify_html(n)}</p>\n' for n in (notes or []))
    return (f'<figure class="fig"{nid}>\n<div class="fig-scroll" style="overflow-x:auto">\n'
            f'<svg viewBox="0 0 {w:.0f} {h:.0f}" role="img" aria-label="{esc(reader(label))}" '
            f'style="width:100%;height:auto;min-width:{min(min_w, int(w))}px;max-width:{max_w or w:.0f}px;'
            f'display:block;margin:6px auto;{FONT}">\n{defs(uid)}\n{body}\n</svg>\n</div>\n{cap}{nt}</figure>\n')


def missing(title: str, why: str) -> str:
    return f'<p class="fig-missing">図「{esc(reader(title))}」は描けない: {_linkify_html(why)}</p>\n'


def _items(d: Any, key: str = "items") -> list[dict]:
    if isinstance(d, dict):
        v = d.get(key)
        return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []
    return []


def _as_list(v: Any) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _sh_index(data: dict) -> dict[str, dict]:
    return {x.get("id"): x for x in _items(data.get("stakeholders"))}


def nid(name: Any, i: Any) -> str:
    """名前が主、ID は従: 「受注（BP-01）」。ID は linkify で小さく灰色のリンクになる。名前が無ければ ID だけ。"""
    name, i = norm(name), norm(i)
    if i.startswith("SH-"):   # 人は ID で見せない（呼び名だけ）
        return name if name and name != i else _PP.name(i)
    if name and i and name != i:   # 印で囲み、説明の文の ID を消す処理（reader）から守る。描く時に「（ID）」に戻る
        return f"{name}\ue000{i}\ue001"
    return name or (f"\ue004{i}\ue005" if i else "")   # 名前の無い ID は ID のまま（消さない）


def _role_short(sh: dict | None, fallback: str = "", n: int = 14) -> str:
    """SH の図に出す名前（label か role の全文）。"""
    if not sh:
        return fallback
    return label_of(sh, "role", "id")


def _ids_in(*vals: Any) -> list[str]:
    out: list[str] = []
    for v in vals:
        for x in _as_list(v):
            for m in ID_RE.findall(str(x)):
                if m not in out:
                    out.append(m)
    return out
# ════════════════════════════════════════════════════════════
# 技術のアイコン（templates/icons/。出典と条件は同じ場所の NOTICE.md）
# ════════════════════════════════════════════════════════════
ICON_DIR = pathlib.Path(__file__).resolve().parent.parent / "templates" / "icons"
_ICONS: dict | None = None
_icon_seq = itertools.count(1)
# 技術らしい英字の語のうち、技術の名前ではないもの（対応の無い技術の報告から外す）
NOT_TECH = {"API", "CSV", "PDF", "TLS", "EDI", "DB", "PC", "Web", "WEB", "ID", "UI", "URL", "HTTP", "HTTPS", "JSON",
            "XML", "SSO", "IP", "OK", "TBD", "PJ", "PM", "PMO", "RFP", "E2E", "CI", "CD", "SLA", "SLO", "RPO", "RTO",
            "OS", "SaaS", "PaaS", "IaaS", "FAX", "PoC", "AI", "IF", "MFA", "KPI", "GB", "TB", "MB", "Q", "A", "B", "C",
            "Infrastructure", "Code", "Infrastructure as Code"}


def icons() -> dict:
    """icons.yaml を読む。無ければ空（アイコン無しで描く）。"""
    global _ICONS
    if _ICONS is None:
        f = ICON_DIR / "icons.yaml"
        _ICONS = yaml.safe_load(f.read_text(encoding="utf-8")) if f.exists() else {"icons": [], "groups": {}}
    return _ICONS


def _alias_re(a: str) -> re.Pattern:
    if re.fullmatch(r"[\x00-\x7f]+", a):
        return re.compile(r"(?<![A-Za-z0-9])" + re.escape(a) + r"(?![A-Za-z0-9])", re.I)
    return re.compile(re.escape(a))


def find_tech(*texts: Any) -> list[dict]:
    """文の中に出てくる技術（icons.yaml の名前・別名）を、出てきた順に返す。"""
    t = " ".join(str(x) for x in texts if x)
    hits: list[tuple[int, dict]] = []
    for ic in icons().get("icons", []):
        best = None
        for a in [ic["name"], *(ic.get("aliases") or [])]:
            m = _alias_re(a).search(t)
            if m and (best is None or m.start() < best):
                best = m.start()
        if best is not None:
            hits.append((best, ic))
    hits.sort(key=lambda x: x[0])
    out: list[dict] = []
    for _, ic in hits:   # 「Amazon RDS」と「Amazon Aurora」のような重なりはそのまま両方出す
        if ic not in out:
            out.append(ic)
    return out


def unknown_tech(*texts: Any) -> list[str]:
    """アイコンの対応が無い、技術らしい英字の語（報告用）。"""
    t = ID_RE.sub(" ", " ".join(str(x) for x in texts if x))
    known = [_alias_re(a) for ic in icons().get("icons", []) for a in [ic["name"], *(ic.get("aliases") or [])]]
    out: list[str] = []
    for m in re.finditer(r"(?<![A-Za-z0-9])[A-Z][A-Za-z0-9.+#-]{1,}(?:\s[A-Z][A-Za-z0-9.+#-]+)*", t):
        w = m.group(0).strip(".-")
        if w in NOT_TECH or all(p in NOT_TECH for p in w.split()) or any(k.fullmatch(w) or k.search(w) for k in known):
            continue
        if w not in out:
            out.append(w)
    return out


def icon_svg(ic: dict, x: float, y: float, size: float, *, dim: bool = False) -> str:
    """白い板の上にアイコンを置く（ダークでもアイコンの色が沈まない）。dim=True は未決（薄く・破線の板）。"""
    f = ICON_DIR / ic["file"]
    if not f.exists():
        return ""
    src = f.read_text(encoding="utf-8")
    m = re.search(r"<svg\b([^>]*)>(.*)</svg>", src, re.S)
    if not m:
        return ""
    vb = re.search(r'viewBox="([^"]+)"', m.group(1))
    inner = re.sub(r"<title>.*?</title>", "", m.group(2), flags=re.S)
    inner = re.sub(r"<\?xml.*?\?>|<!--.*?-->", "", inner, flags=re.S)
    inner = re.sub(r"\s*\n\s*", " ", inner).strip()   # 1 行にする（図の svg の行頭の開始・終了を崩さない）
    n = next(_icon_seq)
    ids = set(re.findall(r'id="([^"]+)"', inner))
    for i in ids:   # 1 つの文書に同じアイコンが何度も出るので id を重ならないようにする
        inner = inner.replace(f'id="{i}"', f'id="ic{n}{i}"').replace(f"#{i})", f"#ic{n}{i})").replace(f'"#{i}"', f'"#ic{n}{i}"')
    if ic.get("source") == "simple-icons":
        inner = f'<g fill="{esc(ic.get("color", "#333"))}">{inner}</g>'
    pad = size * 0.14
    plate = (f'<rect x="{x:.1f}" y="{y:.1f}" width="{size:.1f}" height="{size:.1f}" rx="{size * 0.2:.1f}" '
             f'fill="#ffffff" stroke="{WARN if dim else BD}" stroke-width="1"'
             f'{" stroke-dasharray=\"3 2\"" if dim else ""}/>')
    op = ' opacity="0.42"' if dim else ""
    return (f'<g{op}><title>{esc(ic["name"])}{"（未決: TBD）" if dim else ""}</title>{plate}'
            f'<svg x="{x + pad:.1f}" y="{y + pad:.1f}" width="{size - 2 * pad:.1f}" height="{size - 2 * pad:.1f}" '
            f'viewBox="{vb.group(1) if vb else "0 0 24 24"}">{inner}</svg></g>')


# ════════════════════════════════════════════════════════════
# 外部のシステム（外部 IF の機能の名前から相手と向きを取る）
# ════════════════════════════════════════════════════════════
def externals(data: dict) -> dict[str, dict]:
    """外部のシステムの名前 → {fns: [{id, what, dir, tbd}], ars: [AR の行]}。

    相手と向きの読み方は naming.external_if（counterpart・direction、名前の「からの／への」、末尾の括弧）。
    """
    ex: dict[str, dict] = {}
    for fn in _items(data.get("functional-requirements")):
        if str(fn.get("kind")) != "外部IF":
            continue
        e = external_if(fn)
        nm = re.sub(r"\s+", " ", str(fn.get("name", ""))).strip()
        cp, d, rest = e["party"] or nm, e["dir"], e["rest"]
        rest = re.sub(r"の(連携|受け取り|送り|送信|受信)$", "", rest)
        ex.setdefault(cp, {"fns": [], "ars": []})["fns"].append(
            {"id": fn.get("id"), "what": rest, "dir": d or "both",
             "tbd": is_tbd(fn.get("inputs"), fn.get("outputs"))})
    for ar in _items(data.get("architecture")):
        if "外部" not in str(ar.get("layer", "")):
            continue
        txt = re.sub(r"[\sの]", "", str(ar.get("choice", "")))
        for name in ex:
            if re.sub(r"[\sの]", "", name) in txt:
                ex[name]["ars"].append(ar)
    return ex




# ════════════════════════════════════════════════════════════
# 形の語彙（templates/icons/shapes.yaml。スライドの生成と同じ名前）
# ════════════════════════════════════════════════════════════
SHAPES_FILE = pathlib.Path(__file__).resolve().parent.parent / "templates" / "icons" / "shapes.yaml"
_SHAPES: dict | None = None


def shapes() -> dict:
    """形の語彙（shapes・means・lanes）。スライドの生成も `from diagrams import shapes` で同じものを読める。"""
    global _SHAPES
    if _SHAPES is None:
        _SHAPES = (yaml.safe_load(SHAPES_FILE.read_text(encoding="utf-8")) if SHAPES_FILE.exists()
                   else {"shapes": {}, "means": {}, "lanes": {}})
    return _SHAPES


SHAPE_KINDS = ("user", "user_ext", "screen", "app", "api", "batch", "db", "storage", "queue", "document",
               "external", "auth", "monitor", "network")
MEANS = ("manual", "screen", "auto", "external", "paper", "phone", "fax", "email")


def shape_name(kind: str) -> str:
    return str((shapes().get("shapes", {}).get(kind) or {}).get("name") or kind)


def means_name(m: str) -> str:
    return str((shapes().get("means", {}).get(m) or {}).get("name") or m)


def shape_inset(kind: str | None) -> tuple[float, float, float, float]:
    """形の中で文字を置かない余白（左・上・右・下）。"""
    return {"screen": (0, 11, 0, 0), "db": (0, 9, 0, 5), "storage": (0, 6, 0, 0), "queue": (8, 0, 14, 0),
            "document": (0, 0, 0, 9), "documents": (4, 0, 0, 12), "external": (9, 0, 9, 0), "batch": (3, 3, 17, 3),
            "auth": (0, 0, 15, 0), "monitor": (0, 0, 15, 0), "network": (0, 0, 15, 0), "api": (5, 0, 5, 0),
            "decision": (0, 0, 0, 0)}.get(kind or "", (0, 0, 0, 0))


def shape_svg(kind: str, x: float, y: float, w: float, h: float, *, stroke: str = BD, fill: str = BG2,
              sw: float = 1.3, dash: bool = False, extra: str = "") -> str:
    """形の外形（文字は描かない）。語彙は shapes.yaml。知らない名前は角丸の四角。"""
    d = ' stroke-dasharray="5 4"' if dash else ""
    st = f'fill="{fill}" stroke="{stroke}" stroke-width="{sw}"{d}{extra}'
    st2 = f'fill="none" stroke="{stroke}" stroke-width="{sw}"{d}'
    if kind in ("start", "end"):
        return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{min(h / 2, 18):.1f}" {st}/>'
    if kind == "decision":
        return (f'<path d="M{x + w / 2:.1f},{y:.1f} L{x + w:.1f},{y + h / 2:.1f} L{x + w / 2:.1f},{y + h:.1f} '
                f'L{x:.1f},{y + h / 2:.1f} Z" {st}/>')
    if kind == "db":
        e = min(7, h / 5)
        return (f'<path d="M{x:.1f},{y + e:.1f} A{w / 2:.1f},{e:.1f} 0 0 1 {x + w:.1f},{y + e:.1f} V{y + h - e:.1f} '
                f'A{w / 2:.1f},{e:.1f} 0 0 1 {x:.1f},{y + h - e:.1f} Z" {st}/>'
                f'<path d="M{x:.1f},{y + e:.1f} A{w / 2:.1f},{e:.1f} 0 0 0 {x + w:.1f},{y + e:.1f}" {st2}/>')
    if kind == "queue":
        e = min(8, w / 6)
        return (f'<path d="M{x + e:.1f},{y:.1f} H{x + w - e:.1f} A{e:.1f},{h / 2:.1f} 0 0 1 {x + w - e:.1f},{y + h:.1f} '
                f'H{x + e:.1f} A{e:.1f},{h / 2:.1f} 0 0 1 {x + e:.1f},{y:.1f} Z" {st}/>'
                f'<path d="M{x + w - e:.1f},{y:.1f} A{e:.1f},{h / 2:.1f} 0 0 0 {x + w - e:.1f},{y + h:.1f}" {st2}/>')
    if kind == "storage":
        t = min(6, h / 5)
        return (f'<path d="M{x:.1f},{y + t:.1f} V{y + h:.1f} H{x + w:.1f} V{y + t:.1f} H{x + w * 0.42:.1f} '
                f'L{x + w * 0.36:.1f},{y:.1f} H{x + 3:.1f} L{x:.1f},{y + t:.1f} Z" {st}/>')
    if kind in ("document", "documents"):
        a = min(6, h / 6)
        def doc(x0, y0, w0, h0, s):
            return (f'<path d="M{x0:.1f},{y0:.1f} H{x0 + w0:.1f} V{y0 + h0 - a:.1f} '
                    f'C{x0 + w0 * 0.75:.1f},{y0 + h0 - 3 * a:.1f} {x0 + w0 * 0.5:.1f},{y0 + h0 + a:.1f} '
                    f'{x0 + w0 * 0.25:.1f},{y0 + h0 - a:.1f} S{x0:.1f},{y0 + h0 - a:.1f} {x0:.1f},{y0 + h0 - a:.1f} Z" {s}/>')
        if kind == "documents":
            return doc(x + 6, y, w - 6, h - 6, st) + doc(x, y + 6, w - 6, h - 6, st)
        return doc(x, y, w, h, st)
    if kind == "external":
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" {st}/>'
                f'<path d="M{x + 6:.1f},{y:.1f} V{y + h:.1f} M{x + w - 6:.1f},{y:.1f} V{y + h:.1f}" {st2}/>')
    if kind == "batch":
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" {st}/>'
                f'<rect x="{x + 3:.1f}" y="{y + 3:.1f}" width="{w - 6:.1f}" height="{h - 6:.1f}" rx="2" {st2}/>')
    if kind == "screen":
        b = min(10, h / 3)
        dots = "".join(f'<circle cx="{x + 6 + k * 5:.1f}" cy="{y + b / 2:.1f}" r="1.4" fill="{stroke}"/>' for k in range(3))
        return (f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="3" {st}/>'
                f'<path d="M{x:.1f},{y + b:.1f} H{x + w:.1f}" {st2}/>' + dots)
    if kind == "api":
        tw_, th_ = 5, min(9, h / 3)
        return (f'<rect x="{x + 4:.1f}" y="{y:.1f}" width="{w - 8:.1f}" height="{h:.1f}" rx="3" {st}/>'
                f'<rect x="{x:.1f}" y="{y + h / 2 - th_ / 2:.1f}" width="{tw_}" height="{th_:.1f}" {st}/>'
                f'<rect x="{x + w - tw_:.1f}" y="{y + h / 2 - th_ / 2:.1f}" width="{tw_}" height="{th_:.1f}" {st}/>')
    rx = 8 if kind in ("task", "user", "user_ext") else 4
    return f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="{rx}" {st}/>'


def shape_mark(kind: str, x: float, y: float, w: float, h: float, col: str = M) -> str:
    """形の右上に添える小さな印（batch の歯車・auth の鍵・monitor の目盛り・network の網）。"""
    mark = (shapes().get("shapes", {}).get(kind) or {}).get("mark")
    if not mark:
        return ""
    s = min(12, h - 6)
    return glyph(mark, x + w - s - 4, y + 3, s, col)


def glyph(name: str, x: float, y: float, s: float = 12, col: str = M) -> str:
    """小さな印（s × s の中）。人・社外の人・画面・歯車・時計・鍵・目盛り・網・手・紙・電話・FAX・メール・外部・DB・文書・未定。"""
    k = s / 12
    sw = max(1.0, 1.1 * k)
    st = f'fill="none" stroke="{col}" stroke-width="{sw:.2f}" stroke-linecap="round" stroke-linejoin="round"'

    def P(d: str) -> str:   # 12 × 12 の座標を s に合わせる
        def sc(m):
            return f"{float(m.group(0)) * k:.2f}"
        return re.sub(r"-?\d+(?:\.\d+)?", sc, d)

    g = f'<g transform="translate({x:.1f},{y:.1f})">'
    if name in ("user", "user_ext"):
        body = (f'<circle cx="{6 * k:.2f}" cy="{3.4 * k:.2f}" r="{2.5 * k:.2f}" {st}/>'
                f'<path d="{P("M1.2 11.5 Q1.5 6.6 6 6.6 Q10.5 6.6 10.8 11.5")}" {st}/>')
        if name == "user_ext":
            bs = max(7.0, 6 * k)
            body += (f'<rect x="{12 * k - bs * 0.55:.2f}" y="{-bs * 0.35:.2f}" width="{bs:.2f}" height="{bs:.2f}" rx="1.5" '
                     f'fill="{WARN}" stroke="none"/>'
                     f'<text x="{12 * k - bs * 0.05:.2f}" y="{bs * 0.5:.2f}" font-size="{bs * 0.82:.1f}" font-weight="700" '
                     f'text-anchor="middle" fill="#fff">外</text>')
        return g + body + "</g>"
    if name in ("screen", "app"):
        return g + (f'<rect x="{0.6 * k:.2f}" y="{1.2 * k:.2f}" width="{10.8 * k:.2f}" height="{7.6 * k:.2f}" rx="{1 * k:.2f}" {st}/>'
                    f'<path d="{P("M4 11 H8 M6 8.8 V11")}" {st}/>' if name == "screen" else
                    f'<rect x="{0.8 * k:.2f}" y="{1.5 * k:.2f}" width="{10.4 * k:.2f}" height="{9 * k:.2f}" rx="{1 * k:.2f}" {st}/>'
                    f'<path d="{P("M0.8 4.2 H11.2")}" {st}/>') + "</g>"
    if name == "gear":
        teeth = "".join(f'<path d="M{6 * k + 3.6 * k * c:.2f},{6 * k + 3.6 * k * s_:.2f} L{6 * k + 5.4 * k * c:.2f},'
                        f'{6 * k + 5.4 * k * s_:.2f}" {st}/>'
                        for c, s_ in ((1, 0), (-1, 0), (0, 1), (0, -1), (.707, .707), (-.707, .707), (.707, -.707), (-.707, -.707)))
        return g + f'<circle cx="{6 * k:.2f}" cy="{6 * k:.2f}" r="{3.4 * k:.2f}" {st}/>' + \
            f'<circle cx="{6 * k:.2f}" cy="{6 * k:.2f}" r="{1.2 * k:.2f}" {st}/>' + teeth + "</g>"
    if name == "clock":
        return g + f'<circle cx="{6 * k:.2f}" cy="{6 * k:.2f}" r="{5 * k:.2f}" {st}/><path d="{P("M6 3 V6 L8.5 7.5")}" {st}/></g>'
    if name == "key":
        return g + f'<circle cx="{3.5 * k:.2f}" cy="{6 * k:.2f}" r="{2.5 * k:.2f}" {st}/><path d="{P("M6 6 H11.5 M9.5 6 V8.5 M11.5 6 V8")}" {st}/></g>'
    if name == "gauge":
        return g + f'<path d="{P("M1 10 A5 5 0 0 1 11 10")}" {st}/><path d="{P("M6 10 L8.8 5.6 M2.5 7 L3.4 7.6 M6 4.6 V5.6 M9.5 7 L8.6 7.6")}" {st}/></g>'
    if name == "net":
        return g + (f'<circle cx="{2 * k:.2f}" cy="{2.5 * k:.2f}" r="{1.6 * k:.2f}" {st}/><circle cx="{10 * k:.2f}" cy="{2.5 * k:.2f}" '
                    f'r="{1.6 * k:.2f}" {st}/><circle cx="{6 * k:.2f}" cy="{9.8 * k:.2f}" r="{1.6 * k:.2f}" {st}/>'
                    f'<path d="{P("M3.6 2.5 H8.4 M2.9 3.9 L5.1 8.4 M9.1 3.9 L6.9 8.4")}" {st}/>') + "</g>"
    if name == "hand":
        return g + f'<path d="{P("M3.5 11.5 L2 7.5 Q1.6 6.4 2.6 6.2 L4 8 V2.2 Q4 1.2 5 1.2 Q6 1.2 6 2.2 V6 V1.6 Q6 0.8 7 0.8 Q8 0.8 8 1.6 V6 V2.4 Q8 1.6 9 1.6 Q10 1.6 10 2.4 V8 Q10 11.5 7.5 11.5 Z")}" {st}/></g>'
    if name == "paper":
        return g + f'<path d="{P("M2 0.8 H7.6 L10.4 3.6 V11.2 H2 Z M7.6 0.8 V3.6 H10.4 M3.8 6 H8.6 M3.8 8.4 H8.6")}" {st}/></g>'
    if name == "phone":
        return g + f'<path d="{P("M2.2 1 L4.4 1 L5.4 3.8 L4 5 Q5 7.4 7 8 L8.2 6.6 L11 7.6 L11 9.8 Q11 11 9.8 11 Q1 10.4 1 2.2 Q1 1 2.2 1 Z")}" {st}/></g>'
    if name == "fax":
        return g + f'<path d="{P("M1 5 H11 V11 H1 Z M3 5 V0.8 H8.2 L9 1.6 V5 M3 7.4 H5 M3 9.2 H5 M7 7.2 H9.4 V9.4 H7 Z")}" {st}/></g>'
    if name == "email":
        return g + f'<path d="{P("M0.8 2.4 H11.2 V9.6 H0.8 Z M0.8 2.6 L6 6.8 L11.2 2.6")}" {st}/></g>'
    if name == "external":
        return g + f'<rect x="{0.6 * k:.2f}" y="{2 * k:.2f}" width="{10.8 * k:.2f}" height="{8 * k:.2f}" rx="1" {st}/><path d="{P("M2.8 2 V10 M9.2 2 V10")}" {st}/></g>'
    # 拠点（shapes.yaml の places）と、渡すもの（データ・物）。業務全体図で使う。どれも自前の線の絵
    if name == "office":
        return g + f'<path d="{P("M2 11.2 V1.2 H8 V11.2 M8 5 H10.6 V11.2 M0.8 11.2 H11.4 M3.6 3.4 H4.4 M5.8 3.4 H6.6 M3.6 5.8 H4.4 M5.8 5.8 H6.6 M4.4 11.2 V8.4 H5.8 V11.2")}" {st}/></g>'
    if name == "store":
        return g + f'<path d="{P("M1 4.4 L2.2 1.2 H9.8 L11 4.4 Q10 5.8 8.8 4.4 Q7.6 5.8 6 4.4 Q4.4 5.8 3.2 4.4 Q2 5.8 1 4.4 M2 5.6 V11 H10 V5.6 M4.8 11 V7.6 H7.2 V11")}" {st}/></g>'
    if name == "warehouse":
        return g + f'<path d="{P("M0.8 4.6 L6 1 L11.2 4.6 M1.8 4 V11.2 H10.2 V4 M3.6 11.2 V6.4 H8.4 V11.2 M3.6 8 H8.4 M3.6 9.6 H8.4")}" {st}/></g>'
    if name == "hospital":
        return g + f'<path d="{P("M1.4 11.2 V1.2 H10.6 V11.2 M0.6 11.2 H11.4 M6 3 V9 M3 6 H9")}" {st}/></g>'
    if name == "factory":
        return g + f'<path d="{P("M0.8 11.2 V5.4 L4 7.4 V5.4 L7.2 7.4 V5.4 H8.4 L8.8 1 H10.6 L11.2 11.2 Z M3 9.4 H4 M6 9.4 H7 M8.6 9.4 H9.4")}" {st}/></g>'
    if name == "place":
        return g + f'<path d="{P("M6 11.4 Q2 7 2 4.8 Q2 0.8 6 0.8 Q10 0.8 10 4.8 Q10 7 6 11.4 Z")}" {st}/><circle cx="{6 * k:.2f}" cy="{4.8 * k:.2f}" r="{1.4 * k:.2f}" {st}/></g>'
    if name == "data":
        return g + f'<path d="{P("M1.5 2.6 C1.5 0.4 10.5 0.4 10.5 2.6 V9.4 C10.5 11.6 1.5 11.6 1.5 9.4 Z M1.5 2.6 C1.5 4.8 10.5 4.8 10.5 2.6 M1.5 6 C1.5 8.2 10.5 8.2 10.5 6")}" {st}/></g>'
    if name == "goods":
        return g + f'<path d="{P("M6 0.8 L11 3.4 V8.8 L6 11.4 L1 8.8 V3.4 Z M1 3.4 L6 6 L11 3.4 M6 6 V11.4")}" {st}/></g>'
    if name == "db":
        return g + f'<path d="{P("M1.5 2.6 A4.5 1.6 0 0 1 10.5 2.6 V9.4 A4.5 1.6 0 0 1 1.5 9.4 Z M1.5 2.6 A4.5 1.6 0 0 0 10.5 2.6")}" {st}/></g>'
    if name == "doc":
        return g + f'<path d="{P("M1.5 1 H10.5 V9.6 Q8.2 8.2 6 9.8 Q3.8 11.4 1.5 9.8 Z")}" {st}/></g>'
    if name == "unknown":
        return g + (f'<circle cx="{6 * k:.2f}" cy="{6 * k:.2f}" r="{5.2 * k:.2f}" {st} stroke-dasharray="{2 * k:.1f} {1.6 * k:.1f}"/>'
                    f'<text x="{6 * k:.2f}" y="{8.6 * k:.2f}" font-size="{7.5 * k:.1f}" font-weight="700" text-anchor="middle" '
                    f'fill="{col}">?</text>') + "</g>"
    return g + f'<rect x="{1 * k:.2f}" y="{1 * k:.2f}" width="{10 * k:.2f}" height="{10 * k:.2f}" rx="2" {st}/></g>'


def _person(cx, cy, col=M) -> str:
    return (f'<circle cx="{cx}" cy="{cy - 9}" r="6" fill="none" stroke="{col}" stroke-width="1.6"/>'
            f'<path d="M{cx - 11},{cy + 11} Q{cx - 10},{cy - 1} {cx},{cy - 1} Q{cx + 10},{cy - 1} {cx + 11},{cy + 11}" '
            f'fill="none" stroke="{col}" stroke-width="1.6"/>')


# ════════════════════════════════════════════════════════════
# 1. 業務フロー（スイムレーン）と手順の詳細の表
# ════════════════════════════════════════════════════════════
STEP_KIND = {"start": "start", "開始": "start", "task": "task", "作業": "task", "decision": "decision",
             "判断": "decision", "system": "system", "システム": "system", "document": "document", "帳票": "document",
             "文書": "document", "external": "external", "外部": "external", "連携": "external", "end": "end",
             "終了": "end"}
LANE_ORDER = {"user_ext": 0, "user": 1, "system": 2, "external": 3, "tbd": 4}
LANE_GROUP = {"user_ext": "社外", "user": "社内", "system": "システム", "external": "外部", "tbd": "未定"}
EXT_SIDES = ("発注元の取引先", "関係する外部")


def step_anchor(bp_id: Any, no: int) -> str:
    """手順の行のアンカー（id 属性の値）。図の箱はここへリンクする。"""
    return f"id-{bp_id}-S{no:02d}"


def _lane_for(data: dict, actor: Any = None, by: Any = None, roles: list | None = None) -> dict:
    """手順を置くレーン（どこの誰）。{key, type, org, role, ref, out, tech}。

    type: user_ext（社外の人）・user（社内の人）・system（新しいシステム）・external（外部のシステム）・tbd（未定）
    """
    shs = _sh_index(data)
    ars = {a.get("id"): a for a in _items(data.get("architecture"))}
    exs = externals(data)

    def sh_lane(sid: str, out: bool = False) -> dict:
        sh = shs[sid]
        side = side_of(sh)
        ext = side in EXT_SIDES
        org = norm(sh.get("org")) or ("" if is_tbd(sh.get("dept")) else norm(sh.get("dept")))
        if not org:
            org = {"開発側": "開発側"}.get(side, side + ("（部署 TBD）" if not ext else ""))
        return {"key": sid, "type": "user_ext" if ext else "user", "org": org, "role": _role_short(sh, sid),
                "ref": sid, "out": out, "tech": None}

    a = norm(actor)
    if a:
        if a in shs:
            return sh_lane(a)
        if a in ars:
            ar = ars[a]
            if zone_of(ar.get("layer")) == "ext" or ar.get("kind") == "external":
                nm = (norm(ar.get("label")) or norm(ar.get("name"))
                      or next((k for k, ex in exs.items() if any(x.get("id") == a for x in ex["ars"])), "")
                      or full_of(ar, "choice"))
                return {"key": a, "type": "external", "org": "外部のシステム", "role": nm, "ref": a, "out": False,
                        "tech": (find_tech(nm) or [None])[0]}
            return {"key": "SYS", "type": "system", "org": "新しいシステム", "role": "システムの処理", "ref": a,
                    "out": False, "tech": None}
        if a in ("システム", "新しいシステム", "system"):
            return {"key": "SYS", "type": "system", "org": "新しいシステム", "role": "システムの処理", "ref": None,
                    "out": False, "tech": None}
        if is_tbd(a):
            return {"key": "TBD", "type": "tbd", "org": "未定", "role": "担当が決まっていない", "ref": None, "out": False,
                    "tech": None}
        return {"key": a, "type": "external", "org": "外部のシステム" if a in exs else "（記載の無い担当）", "role": a,
                "ref": None, "out": False, "tech": (find_tech(a) or [None])[0]}
    b = norm(by)
    if not b or is_tbd(b):
        return {"key": "TBD", "type": "tbd", "org": "未定", "role": "担当が決まっていない", "ref": None, "out": False,
                "tech": None}
    if b in ("システム", "新しいシステム", "system"):
        return {"key": "SYS", "type": "system", "org": "新しいシステム", "role": "システムの処理", "ref": None,
                "out": False, "tech": None}
    ids = [i for i in ID_RE.findall(b) if i in shs]
    if ids:
        return sh_lane(ids[0])
    if b.startswith("人"):
        r = next((i for i in (roles or []) if i in shs), None)
        if r:
            return sh_lane(r, out="範囲の外" in b)
    return {"key": b, "type": "tbd", "org": "未定", "role": b, "ref": None, "out": "範囲の外" in b, "tech": None}


def _resolve_step(ref: Any, bp_id: str, by_no: dict[int, dict], ends: dict[str, dict]) -> dict | None:
    r = norm(ref)
    if r in ends:
        return ends[r]
    m = re.search(r"S(\d+)$", r)
    if m:
        return by_no.get(int(m.group(1)))
    if r.isdigit():
        return by_no.get(int(r))
    return None


def flow_model(data: dict, bp_id: str) -> dict | None:
    """業務フロー 1 つの図と表の元。{bp, nodes, edges, own, trigger, outcomes, how, unknown_lanes}。

    node: {key, no, anchor, kind, text, full, lane, means, fn, ext, group, gtitle, ref, synth, unknown, src}
    edge: {a, b, when, style}   style: seq（手順の流れ）・bound（BR の境目。原本につながりが無い）
    flow があれば flow から（開始・終了・分岐・差し戻しを原本どおり）。無ければ BR の system_scope を BR の順に並べ、
    開始・終了は「不明」の端子を付ける（分岐は推して作らない）。
    """
    bp = next((b for b in _items(data.get("business-requirements"), "processes") if b.get("id") == bp_id), None)
    if not bp:
        return None
    fl = bp.get("flow")
    if isinstance(fl, dict):   # flow: {trigger, outcomes, steps} の書き方（スライドの見本）も読む
        bp = {**bp, "flow": _as_list(fl.get("steps")), "trigger": bp.get("trigger") or fl.get("trigger"),
              "outcomes": bp.get("outcomes") or fl.get("outcomes")}
    exs = list(externals(data))
    nodes: list[dict] = []
    edges: list[dict] = []
    own = isinstance(bp.get("flow"), list) and any(isinstance(s, dict) for s in bp["flow"])
    trigger = norm(bp.get("trigger"))
    outcomes = [o for o in _as_list(bp.get("outcomes")) if isinstance(o, dict)]
    if own:
        steps = [s for s in bp["flow"] if isinstance(s, dict)]
        by_no: dict[int, dict] = {}
        for i, st in enumerate(steps, 1):
            m = re.search(r"S(\d+)$", norm(st.get("id")))
            no = int(m.group(1)) if m else i
            means = norm(st.get("means")).lower() or None
            kind = STEP_KIND.get(norm(st.get("kind")).lower(), "")
            lane = _lane_for(data, st.get("actor"), st.get("by"))
            if kind in ("start", "end") and not norm(st.get("actor")) and not norm(st.get("by")):
                lane = None   # 端子は隣の手順のレーンに置く
            if not kind:
                kind = ("system" if lane and lane["type"] == "system" else
                        "external" if lane and lane["type"] == "external" else "task")
            n = {"key": f"S{no}", "no": no, "anchor": step_anchor(bp_id, no), "kind": kind,
                 "text": label_of(st, "step", "text", "name"), "full": full_of(st, "step", "text", "name"),
                 "lane": lane, "means": means, "fn": _ids_in(st.get("fn")),
                 "ext": [norm(e) for e in _as_list(st.get("system")) if norm(e)], "group": st.get("ref"),
                 "gtitle": "", "ref": st.get("ref") or bp_id, "synth": False, "unknown": False, "src": st,
                 "outcome": norm(st.get("outcome"))}
            if kind == "start" and not norm(st.get("step")) and trigger:
                n["text"] = n["full"] = f"開始: {trigger}"
            if kind == "end" and n["outcome"]:
                oc = next((o for o in outcomes if norm(o.get("id")) == n["outcome"]), None)
                if oc and not norm(st.get("step")):
                    n["text"] = label_of(oc, "result", "text")
                    n["full"] = full_of(oc, "result", "text")
            by_no[no] = n
            nodes.append(n)
        # 終了: end の手順と、next で指された outcomes
        ends = {n["outcome"]: n for n in nodes if n["kind"] == "end" and n["outcome"]}
        synth_ends: list[dict] = []
        for o in outcomes:
            oid = norm(o.get("id"))
            if oid and oid not in ends:
                e = {"key": f"E:{oid}", "no": None, "anchor": None, "kind": "end", "text": label_of(o, "result", "text"),
                     "full": full_of(o, "result", "text"), "lane": None, "means": None, "fn": [], "ext": [], "group": None,
                     "gtitle": "", "ref": bp_id, "synth": True, "unknown": False, "src": o, "outcome": oid}
                ends[oid] = e
                synth_ends.append(e)
        used_ends: set[str] = set()
        for i, n in enumerate(nodes):
            st = n["src"]
            outs: list[tuple[Any, str]] = []
            for br in _as_list(st.get("branch")):
                if isinstance(br, dict):
                    outs.append((br.get("to"), norm(br.get("when"))))
            for nx in _as_list(st.get("next")):
                outs.append((nx, ""))
            if not outs and n["kind"] != "end" and i + 1 < len(nodes):
                outs.append((nodes[i + 1]["key"], ""))
            elif not outs and n["kind"] != "end" and len(outcomes) == 1 and norm(outcomes[0].get("id")):
                outs.append((norm(outcomes[0].get("id")), ""))   # 最後の手順は、結果が 1 つならそこで終わる
            for to, when in outs:
                t = _resolve_step(to, bp_id, by_no, ends)
                if t is None:
                    continue
                if t.get("synth"):
                    used_ends.add(t["key"])
                edges.append({"a": n["key"], "b": t["key"], "when": when, "style": "seq", "missing": False})
        nodes.extend(e for e in synth_ends if e["key"] in used_ends)
        if not any(n["kind"] == "start" for n in nodes):
            s = {"key": "START", "no": None, "anchor": None, "kind": "start",
                 "text": f"開始: {trigger}" if trigger else "開始（きっかけ不明）", "full": "", "lane": None,
                 "means": None, "fn": [], "ext": [], "group": None, "gtitle": "", "ref": bp_id, "synth": True,
                 "unknown": not trigger, "src": None}
            first = next((n for n in nodes if not n["synth"]), None)
            nodes.insert(0, s)
            if first:
                edges.insert(0, {"a": "START", "b": first["key"], "when": "", "style": "seq"})
        if not any(n["kind"] == "end" for n in nodes):
            tails = [n for n in nodes if n["kind"] not in ("end",) and not any(e["a"] == n["key"] for e in edges)]
            e = {"key": "END", "no": None, "anchor": None, "kind": "end", "text": "終了（結果不明）", "full": "",
                 "lane": None, "means": None, "fn": [], "ext": [], "group": None, "gtitle": "", "ref": bp_id,
                 "synth": True, "unknown": True, "src": None}
            nodes.append(e)
            for t in tails[-1:]:
                edges.append({"a": t["key"], "b": "END", "when": "", "style": "seq"})
        how = "業務の flow から（開始・終了・分岐・差し戻しも原本どおり）"
    else:
        brs = [b for b in _items(data.get("business-requirements")) if b.get("process") == bp_id]
        k = 0
        for br in brs:
            roles = _as_list(br.get("target_roles"))
            for st in _as_list(br.get("system_scope")):
                if not isinstance(st, dict):
                    continue
                k += 1
                t = label_of(st, "step")
                lane = _lane_for(data, st.get("actor"), st.get("by"), roles)
                kind = "system" if lane["type"] == "system" else "task"
                nodes.append({"key": f"S{k}", "no": k, "anchor": step_anchor(bp_id, k), "kind": kind, "text": t,
                              "full": full_of(st, "step"), "lane": lane, "means": norm(st.get("means")).lower() or None,
                              "fn": _ids_in(st.get("fn")), "ext": [e for e in exs if e.replace(" ", "") in t.replace(" ", "")],
                              "group": br.get("id"), "gtitle": label_of(br, "title"), "gfull": full_of(br, "title"),
                              "ref": br.get("id"), "synth": False, "unknown": False, "src": st})
        for a, b in zip(nodes, nodes[1:]):
            edges.append({"a": a["key"], "b": b["key"], "when": "",
                          "style": "seq" if a["group"] == b["group"] else "bound"})
        if nodes:
            s = {"key": "START", "no": None, "anchor": None, "kind": "start", "text": "開始（きっかけ不明）", "full": "",
                 "lane": None, "means": None, "fn": [], "ext": [], "group": None, "gtitle": "", "ref": bp_id,
                 "synth": True, "unknown": True, "src": None}
            e = dict(s, key="END", kind="end", text="終了（結果不明）")
            edges.insert(0, {"a": "START", "b": nodes[0]["key"], "when": "", "style": "seq"})
            edges.append({"a": nodes[-1]["key"], "b": "END", "when": "", "style": "seq"})
            nodes = [s] + nodes + [e]
        how = ("業務の手順の流れの記載が無いため、業務要件（BR）のシステムの範囲を BR の順に並べ、担当は BR の対象の人から推した")
    # 業務の区分（phases）: 手順の phase（ID か名前）。無い手順は直前の手順の区分。同じ区分の手順を左右に続けて並べる
    phases = [p for p in _as_list(bp.get("phases")) if isinstance(p, dict) and (norm(p.get("id")) or norm(p.get("name")))]
    pidx: dict[str, int] = {}
    for i, p in enumerate(phases):
        for k in (norm(p.get("id")), norm(p.get("name"))):
            if k:
                pidx[k] = i
    cur = 0
    for n in nodes:
        src = n.get("src") if (not n["synth"] and isinstance(n.get("src"), dict)) else {}
        ph = norm(src.get("phase")) if src else ""
        if ph in pidx:
            cur = pidx[ph]
        n["phase"] = cur
    if phases:
        bk = {n["key"]: n for n in nodes}
        for n in nodes:
            if n["synth"] and n["kind"] == "start":
                n["phase"] = 0
            elif n["synth"] and n["kind"] == "end":
                prv = [bk[e["a"]]["phase"] for e in edges if e["b"] == n["key"] and not bk[e["a"]]["synth"]]
                n["phase"] = max(prv) if prv else len(phases) - 1
        pos = {n["key"]: i for i, n in enumerate(nodes)}
        nodes.sort(key=lambda n: (n["phase"], pos[n["key"]]))
    phase_names = [label_of(p, "name", "id") for p in phases]
    bp_label = nid(label_of(bp, "name"), bp.get("id"))
    for n in nodes:
        n["phase_name"] = phase_names[n["phase"]] if phases else bp_label
    # 端子のレーン: 開始は次の手順の、終了は前の手順のレーン
    by_key = {n["key"]: n for n in nodes}
    for n in nodes:
        if n["lane"] is None:
            if n["kind"] == "start":
                nxt = [by_key[e["b"]] for e in edges if e["a"] == n["key"] and by_key[e["b"]]["lane"]]
                n["lane"] = nxt[0]["lane"] if nxt else _lane_for(data)
            else:
                prv = [by_key[e["a"]] for e in edges if e["b"] == n["key"] and by_key[e["a"]]["lane"]]
                n["lane"] = prv[0]["lane"] if prv else _lane_for(data)
    for n in nodes:   # まだ決まらない端子（終了 → 終了 等）
        if n["lane"] is None:
            n["lane"] = _lane_for(data)
    return {"bp": bp, "nodes": nodes, "edges": edges, "own": own, "trigger": trigger, "outcomes": outcomes,
            "phases": phase_names, "how": how, "unknown_lanes": sum(1 for n in nodes if not n["synth"] and n["kind"] not in ("start", "end")
                                             and n["lane"]["type"] == "tbd")}


def means_label(n: dict) -> str:
    """手段の文字（「画面 FN-002」等）。手段が無ければ空。"""
    m = n.get("means")
    if not m:
        return ""
    fn = "・".join(n.get("fn") or [])
    return means_name(m) + (f" {fn}" if fn else (" （FN 無し）" if m in ("screen", "auto") else ""))


def _lane_sub(lane: dict) -> str:
    """レーンの見出しの 2 行目（小さく灰色）: 組織（「営業部」）。人の ID（SH）は出さない。システム（AR）の ID は小さく従で出す。"""
    org = norm(lane.get("org"))
    ref = norm(lane.get("ref"))
    if ref.startswith("SH-"):
        ref = ""
    if org == norm(lane.get("role")):
        org = ""
    return "・".join(v for v in (org, ref) if v)


def _lane_glyph(lane: dict) -> str:
    return {"user_ext": "user_ext", "user": "user", "system": "app", "external": "external"}.get(lane["type"], "unknown")


def fig_swimlane(data: dict, *, doc_id: str, of: str | None = None, purpose=None, detail=None) -> str:
    bps = _items(data.get("business-requirements"), "processes")
    if not bps:
        return missing("業務フロー", "business-requirements.yaml に processes（業務の一覧）が無い")
    if of == "all":   # 全部の業務を 1 枚に（業務の全体の流れ）
        return fig_process_map(data, doc_id=doc_id, purpose=purpose, detail=detail)
    if of:
        bps = [b for b in bps if b.get("id") == of]
        if not bps:
            return missing("業務フロー", f"{of} が processes に無い")
    out = []
    for bp in bps:
        model = flow_model(data, str(bp.get("id")))
        name = nid(label_of(bp, "name"), bp.get("id"))
        if not model or not any(not n["synth"] for n in model["nodes"]):
            out.append(missing(f"業務フロー {name}",
                               "この業務の手順が無い（processes の flow も、この業務を指す BR の system_scope も無い）"))
            continue
        out.append(_swimlane(name, model, doc_id=doc_id, purpose=purpose, detail=detail))
    return "".join(out)


def _swimlane(name: str, model: dict, *, doc_id, purpose, detail) -> str:
    """業務フローの図。列は「前の手順の次」に詰めて置く（分岐の先はレーンが違えば同じ列に並ぶ）。
    横幅に収まる限り 1 段。超えるときだけ段に分け、段をまたぐ線は連絡の丸（A・B…）でつなぐ。"""
    bp, nodes, edges = model["bp"], model["nodes"], model["edges"]
    f = Fig("swim", doc_id)
    W, STRIP, LW, RM, LP = 980, 22, 146, 26, 22    # 幅・組織の帯・レーンの見出しの右端・右の余白・左の余白
    TW = 10.5
    by_key = {n["key"]: n for n in nodes}
    # レーン（どこの誰）: 社外 → 社内 → 新しいシステム → 外部のシステム → 未定
    lanes: dict[str, dict] = {}
    for n in nodes:
        lanes.setdefault(n["lane"]["key"], n["lane"])
        for e in n["ext"]:
            lanes.setdefault(e, {"key": e, "type": "external", "org": "外部のシステム", "role": e, "ref": None,
                                 "out": False, "tech": (find_tech(e) or [None])[0]})
    order = sorted(lanes, key=lambda k: (LANE_ORDER[lanes[k]["type"]], list(lanes).index(k)))
    lidx = {k: i for i, k in enumerate(order)}
    # 列: 前の手順（並びで先にあるもの）の次の列。同じ列・同じレーンは 1 つだけ。区分（phase）は列を分ける
    pos = {n["key"]: i for i, n in enumerate(nodes)}
    occ: set[tuple[int, str]] = set()
    colof: dict[str, int] = {}
    floor, cur_ph, maxcol = 0, None, -1
    for n in nodes:
        if n["phase"] != cur_ph:
            floor = maxcol + 1 if cur_ph is not None else 0
            cur_ph = n["phase"]
        preds = [colof[e["a"]] + 1 for e in edges
                 if e["b"] == n["key"] and e["a"] in colof and pos[e["a"]] < pos[n["key"]]]
        c = max([floor] + preds)
        keys = [n["lane"]["key"]] + n["ext"]
        while any((c, k) in occ for k in keys):
            c += 1
        occ.update((c, k) for k in keys)
        colof[n["key"]] = c
        maxcol = max(maxcol, c)
    ncol = maxcol + 1
    GAP = 24
    wt = []   # 列の幅の重み: 判断の列は広く（右に条件の札の場所を空ける）、端子だけの列は狭く
    lab_room: dict[str, float] = {}
    for n in nodes:
        if n["kind"] == "decision":
            ws_ = [text_w(e["when"], 9) + 12 for e in edges if e["a"] == n["key"] and e["when"]]
            lab_room[n["key"]] = max(ws_ + [0])
    for c in range(ncol):
        ks = [n["kind"] for n in nodes if colof[n["key"]] == c]
        room = max([lab_room.get(n["key"], 0) for n in nodes if colof[n["key"]] == c] + [0])
        wt.append((1.25 if "decision" in ks else 0.95 if ks and all(k in ("start", "end") for k in ks) else 1.0)
                  + room / 100 * 0.6)
    MINC = 100
    total = sum(wt)
    if LW + LP + RM + total * MINC > 980:   # 段に分けるより先に横に広げる（1300 まで）。それでも超えるときだけ段に分ける
        W = min(1300, int(LW + LP + RM + total * MINC) + 1)
    avail = W - LW - LP - RM
    nb = max(1, -(-int(total * MINC) // int(avail)))
    target = total / nb
    blk_cols: list[list[int]] = [[]]
    acc = 0.0
    for c in range(ncol):
        if blk_cols[-1] and acc + wt[c] > target * 1.02 and len(blk_cols) < nb:
            blk_cols.append([])
            acc = 0.0
        blk_cols[-1].append(c)
        acc += wt[c]
    nb = len(blk_cols)
    colx: dict[tuple[int, int], float] = {}
    colwd: dict[tuple[int, int], float] = {}
    where: dict[int, tuple[int, int]] = {}
    for b_, cs in enumerate(blk_cols):
        unit = min(avail / sum(wt[c] for c in cs), 200)
        xx = LW + LP
        for i, c in enumerate(cs):
            colx[(b_, i)], colwd[(b_, i)] = xx, wt[c] * unit
            where[c] = (b_, i)
            xx += wt[c] * unit
    for n in nodes:
        n["blk"], n["col"] = where[colof[n["key"]]]
        n["bw"] = colwd[(n["blk"], n["col"])] - GAP - lab_room.get(n["key"], 0) * 0.85
    ncols_b = [len(cs) for cs in blk_cols]

    def gapx(b: int, c: int) -> float:   # 段 b の列 c と c+1 の間の通り道の中心（c = -1 は左端）
        return LW + LP if c < 0 else colx[(b, c)] + colwd[(b, c)]

    def span(b: int, c0: int, c1: int) -> tuple[float, float]:
        return colx[(b, c0)], colx[(b, c1)] + colwd[(b, c1)]

    def mh(n: dict) -> float:            # 「何で（手段・FN）」の帯の高さ
        ml = means_label(n)
        return text_h(ml, n["bw"] - 24, 8.5) + 5 if ml else 0

    def need(n: dict) -> float:
        if n["kind"] == "decision":
            return 2 * text_h(n["text"], n["bw"] * 0.46, 9.5) + 16
        if n["kind"] in ("start", "end"):
            return box_need(n["text"], n["bw"], size=9.5, lpad=4, rpad=4)
        sh = {"document": "document", "external": "external", "system": "app"}.get(n["kind"])
        il, it, ir, ib = shape_inset(sh)
        return box_need(n["text"], n["bw"], size=TW, lpad=il, rpad=ir) + it + ib + mh(n)

    HL = LW - STRIP - 32                 # レーンの見出しの文字の幅
    blk_nodes = [[n for n in nodes if n["blk"] == b] for b in range(nb)]
    blanes, RH, HEAD, BAND, BSEG = [], [], [], [], []
    rowh: dict[tuple[int, str], float] = {}   # (段, レーン) → 手順の箱の高さ（同じ行でそろえる）
    for b in range(nb):
        bn = blk_nodes[b]
        used = {n["lane"]["key"] for n in bn} | {e for n in bn for e in n["ext"]}
        blanes.append([k for k in order if k in used])
        hs = {}
        for k in blanes[b]:
            ln = lanes[k]
            head_need = text_h(_lane_sub(ln), HL, 8.5) + text_h(ln["role"], HL, 10) + 12
            body = [need(n) for n in bn if n["lane"]["key"] == k and n["kind"] not in ("start", "end")]
            term = [need(n) for n in bn if n["lane"]["key"] == k and n["kind"] in ("start", "end")]
            ext = [box_need(e, n["bw"] - 16, size=9.5, lpad=9, rpad=9) for n in bn for e in n["ext"] if e == k]
            rowh[(b, k)] = max(body + [36])
            hs[k] = max([head_need, 36] + body + term + ext) + 14
        RH.append(hs)
        groups = []
        bcol = sorted(bn, key=lambda n: n["col"])
        k = 0
        while k < len(bcol) and not model["own"]:
            g = bcol[k]["group"]
            j = k
            while j + 1 < len(bcol) and bcol[j + 1]["group"] == g:
                j += 1
            if g:
                gw = span(b, bcol[k]["col"], bcol[j]["col"])[1] - span(b, bcol[k]["col"], bcol[j]["col"])[0] - 8
                groups.append(text_h(f"{g} {bcol[k]['gtitle']}", gw - 4, 9.5))
            k = j + 1
        HEAD.append((max(groups) + 10) if groups else 0)
        segs: list[list] = []   # 業務の区分の帯: [区分の番号, 名前, 最初の列, 最後の列]
        for n in bcol:
            if segs and segs[-1][0] == n["phase"]:
                segs[-1][3] = n["col"]
            else:
                segs.append([n["phase"], n["phase_name"], n["col"], n["col"]])
        BSEG.append(segs)
        BAND.append(max(text_h(sg[1], span(b, sg[2], sg[3])[1] - span(b, sg[2], sg[3])[0] - 12, 10) for sg in segs) + 6)
    # 出口: 判断は 右・下・上 を行き先のレーンの向きで使い分ける。ほかは右
    for n in nodes:
        outs = [e for e in edges if e["a"] == n["key"]]
        if n["kind"] != "decision":
            for e in outs:
                e["exit"] = "right"
            continue
        free = ["right", "bottom", "top"]
        pref = []
        for e in outs:
            t = by_key[e["b"]]
            if t["blk"] != n["blk"]:
                p = "bottom"
            elif lidx[t["lane"]["key"]] > lidx[n["lane"]["key"]]:
                p = "bottom"
            elif lidx[t["lane"]["key"]] < lidx[n["lane"]["key"]]:
                p = "top"
            else:
                p = "right"
            pref.append(p)
        for e, p in sorted(zip(outs, pref), key=lambda x: x[1] != "right"):
            e["exit"] = p if p in free else (free[0] if free else "right")
            if e["exit"] in free:
                free.remove(e["exit"])
    # 道筋: adj（隣の列）・chan（段の下か上の通り道）・side（段の右端から次の段の左端へ）・conn（連絡の丸）
    uoff = [0.0] * nb
    ooff = [0.0] * nb
    goff: dict[tuple[int, int], int] = {}
    letters = iter("ABCDEFGHIJKLMNOPQRSTUVWXYZ")

    def gslot(b: int, g: int) -> float:
        k = goff.get((b, g), 0)
        goff[(b, g)] = k + 1
        return [0, 5, -5, 10, -10, 14, -14][k % 7]

    for e in edges:
        a, b = by_key[e["a"]], by_key[e["b"]]
        if (a["blk"] == b["blk"] and a["col"] == b["col"]
                and e["exit"] == ("top" if lidx[b["lane"]["key"]] < lidx[a["lane"]["key"]] else "bottom")):
            e["route"] = "vert"   # 同じ列の上か下の手順へはまっすぐ
        elif a["blk"] == b["blk"]:
            e["route"] = "adj" if b["col"] == a["col"] + 1 else "chan"
        elif b["blk"] == a["blk"] + 1 and a["col"] == ncols_b[a["blk"]] - 1 and b["col"] == 0:
            e["route"] = "side"
        else:
            e["route"] = "conn"
        e["g1"] = gslot(a["blk"], a["col"])
        e["g2"] = gslot(b["blk"], b["col"] - 1)
        up = e["exit"] == "top"
        if e["route"] == "chan":
            if up:
                e["off"] = ooff[a["blk"]]
                ooff[a["blk"]] += 8
            else:
                e["off"] = uoff[a["blk"]]
                uoff[a["blk"]] += 8
        elif e["route"] == "conn":
            if up:
                e["off"] = ooff[a["blk"]] + 4
                ooff[a["blk"]] = e["off"] + 22
            else:
                e["off"] = uoff[a["blk"]] + 12
                uoff[a["blk"]] = e["off"] + 14
            e["off2"] = uoff[b["blk"]] + 12
            uoff[b["blk"]] = e["off2"] + 14
        if e["route"] in ("conn", "side"):
            e["letter"] = next(letters, "?")
    # 段の位置
    f.text(0, 2, f"業務フロー {name}", size=14, weight=700)
    tops, btop, ltop, lbot = [], [], [], []
    lane_y: dict[tuple[int, str], float] = {}
    y = 28
    for b in range(nb):
        tops.append(y)
        btop.append(y + HEAD[b])
        ov = (8 + ooff[b]) if ooff[b] else 0
        ltop.append(btop[b] + BAND[b] + 3 + ov)
        yy = ltop[b]
        for k in blanes[b]:
            lane_y[(b, k)] = yy
            yy += RH[b][k]
        lbot.append(yy)
        y = yy + (10 + uoff[b] if uoff[b] else 4) + 14
    H = y
    for b in range(nb):
        prev_grp = None
        for k in blanes[b]:
            ln = lanes[k]
            ly, lh = lane_y[(b, k)], RH[b][k]
            tp = ln["type"]
            fill = {"system": f"color-mix(in srgb,{AC} 5%,{BG})", "external": f"color-mix(in srgb,{INFO} 5%,{BG})",
                    "user_ext": f"color-mix(in srgb,{WARN} 4%,{BG})"}.get(tp, BG)
            f.add(rect(STRIP, ly, W - STRIP, lh, fill=fill, stroke=BD, sw=1, rx=0))
            f.add(rect(STRIP, ly, LW - STRIP, lh, fill=BG3, stroke=BD, sw=1, rx=0))
            gx = STRIP + 5
            if ln.get("tech"):
                f.add(icon_svg(ln["tech"], gx, ly + 6, 20))
            else:
                f.add(glyph(_lane_glyph(ln), gx + 1, ly + 7, 18, AC if tp == "system" else INFO if tp == "external"
                            else WARN if tp == "tbd" else T))
            tx = STRIP + 29
            h1 = f.text(tx, ly + 6, ln["role"], size=10, weight=700, width=HL, link=False)   # 名前が主
            f.text(tx, ly + 8 + h1, _lane_sub(ln), size=8.5, fill=M, width=HL)                # 組織と ID は従
            grp = LANE_GROUP[tp]
            if prev_grp is not None and grp != prev_grp and "社外" in (prev_grp, grp):
                f.add(f'<line x1="0" y1="{ly:.1f}" x2="{W}" y2="{ly:.1f}" stroke="{T}" stroke-width="2.6"/>')
            prev_grp = grp
        # 組織の帯（左の縦の帯）
        bl = blanes[b]
        i = 0
        while i < len(bl):
            g = LANE_GROUP[lanes[bl[i]]["type"]]
            j = i
            while j + 1 < len(bl) and LANE_GROUP[lanes[bl[j + 1]]["type"]] == g:
                j += 1
            y1, y2 = lane_y[(b, bl[i])], lane_y[(b, bl[j])] + RH[b][bl[j]]
            col = {"社外": WARN, "社内": T, "システム": AC, "外部": INFO, "未定": WARN}[g]
            f.add(rect(0, y1, STRIP, y2 - y1, fill=f"color-mix(in srgb,{col} 16%,{BG})", stroke=BD, sw=1, rx=0))
            cy = (y1 + y2) / 2 - len(g) * 11 / 2
            for c_i, ch in enumerate(g):
                f.add(f'<text x="{STRIP / 2}" y="{cy + c_i * 11 + 9:.1f}" font-size="10" font-weight="700" '
                      f'text-anchor="middle" fill="{col}">{esc(ch)}</text>')
            i = j + 1
        # 業務の区分の帯（横軸: 何の業務をしているか）と区分の境の縦の線
        by_ = btop[b]
        f.text(STRIP + 4, by_ + (BAND[b] - 12) / 2, "業務の区分", size=9, fill=M)
        for k_, (pi, pname, c0, c1) in enumerate(BSEG[b]):
            x1, x2 = span(b, c0, c1)
            x1, x2 = x1 + 1, x2 - 1
            f.add(rect(x1, by_, x2 - x1, BAND[b], fill=f"color-mix(in srgb,{AC} {18 if pi % 2 == 0 else 8}%,{BG})",
                       stroke=AC, sw=0.8, rx=3))
            th = text_h(pname, x2 - x1 - 10, 10)
            f.text((x1 + x2) / 2, by_ + (BAND[b] - th) / 2, pname, size=10, weight=700, width=x2 - x1 - 10,
                   anchor="middle")
            if k_ > 0:
                lx = colx[(b, c0)]
                f.add(f'<line x1="{lx:.1f}" y1="{by_ + BAND[b]:.1f}" x2="{lx:.1f}" y2="{lbot[b]:.1f}" stroke="{AC}" '
                      f'stroke-width="1" stroke-dasharray="3 4" opacity=".6"/>')
        # BR の帯（flow が無いとき）
        bcol = sorted(blk_nodes[b], key=lambda n: n["col"])
        k = 0
        while k < len(bcol) and not model["own"]:
            g = bcol[k]["group"]
            j = k
            while j + 1 < len(bcol) and bcol[j + 1]["group"] == g:
                j += 1
            if g:
                x1, x2 = span(b, bcol[k]["col"], bcol[j]["col"])
                x1, x2 = x1 + 4, x2 - 4
                yb = btop[b] - 3
                f.add(f'<path d="M{x1:.1f},{yb:.1f} V{yb - 4:.1f} H{x2:.1f} V{yb:.1f}" fill="none" stroke="{BD2}" stroke-width="1.2"/>')
                f.text(x1 + 2, tops[b], f"{g} {bcol[k]['gtitle']}", size=9.5, fill=M, width=x2 - x1 - 4,
                       title=f"{g} {bcol[k].get('gfull', '')}")
            k = j + 1
    # 手順
    for n in nodes:
        b = n["blk"]
        ly = lane_y[(b, n["lane"]["key"])]
        cy = ly + RH[b][n["lane"]["key"]] / 2
        x = colx[(b, n["col"])] + GAP / 2
        kind = n["kind"]
        tb = n["lane"]["type"] == "tbd" and not n["synth"]
        href = f"#{n['anchor']}" if n["anchor"] else None
        title = n["full"] if n["full"] and n["full"] != n["text"] else None
        if kind in ("start", "end"):
            h = need(n)
            y0 = cy - h / 2
            f.box(x, y0, n["bw"], h, n["text"], size=9.5, weight=700, lpad=4, rpad=4, shadow=False, shape=kind,
                  stroke=M if n["unknown"] else (AC if kind == "start" else T), sw=1.6 if kind == "start" else 3,
                  dash=n["unknown"], fill=BG2, href=href, title=title)
        elif kind == "decision":
            h = rowh[(b, n["lane"]["key"])]
            y0 = cy - h / 2
            if href:
                f.add(f'<a href="{esc(href)}">')
            f.add(shape_svg("decision", x, y0, n["bw"], h, fill=f"color-mix(in srgb,{INFO} 9%,{BG2})", stroke=T, sw=1.4))
            th = text_h(n["text"], n["bw"] * 0.46, 9.5)
            f.text(x + n["bw"] / 2, cy - th / 2, n["text"], size=9.5, weight=700, width=n["bw"] * 0.46, anchor="middle",
                   link=not href, title=title)
            if href:
                f.add("</a>")
        else:
            h = rowh[(b, n["lane"]["key"])]
            y0 = cy - h / 2
            sh = {"document": "document", "external": "external", "system": "app"}.get(kind, "task")
            fill = SYSF if sh == "app" else EXTF if sh == "external" else (BG if n["lane"]["out"] else BG2)
            stroke = AC if sh == "app" else INFO if sh == "external" else (BD2 if n["lane"]["out"] else BD)
            ml = means_label(n)
            hm = mh(n)
            f.box(x, y0, n["bw"], h - hm, n["text"], size=TW, weight=500, shape=sh, fill=fill, stroke=stroke, shadow=False,
                  tbd=tb, dash=n["lane"]["out"], href=href, title=title, ref=n["anchor"][3:] if n["anchor"] else None)
            if ml:   # 何で（手段・FN）
                f.add(rect(x, y0 + h - hm, n["bw"], hm, fill=BG, stroke=stroke, sw=1, rx=3))
                f.add(glyph({"manual": "hand", "screen": "screen", "auto": "gear", "external": "external",
                             "paper": "paper", "phone": "phone", "fax": "fax", "email": "email"}.get(n["means"], "unknown"),
                            x + 4, y0 + h - hm + 2, 12, AC if n["means"] in ("screen", "auto") else M))
                f.text(x + 19, y0 + h - hm + 2, ml, size=8.5, fill=T, width=n["bw"] - 24)
        n["x"], n["y"], n["h"], n["cy"] = x, y0, h, cy
        if n["no"] is not None:   # 番号（表の No と同じ）は箱の左上の丸
            f.add(f'<circle cx="{x + 3:.1f}" cy="{y0 + 3:.1f}" r="7" fill="{BG}" stroke="{M}" stroke-width="1"/>'
                  f'<text x="{x + 3:.1f}" y="{y0 + 6.3:.1f}" font-size="8.5" font-weight="700" text-anchor="middle" '
                  f'fill="{T}">{n["no"]}</text>')
        for e in n["ext"]:   # やり取りする外部のシステム
            ey0 = lane_y[(b, e)]
            eh = box_need(e, (n["bw"] - 16), size=9.5, lpad=9, rpad=9)
            eyy = ey0 + (RH[b][e] - eh) / 2
            f.box(x + 8, eyy, (n["bw"] - 16), eh, e, fill=EXTF, stroke=INFO, size=9.5, weight=600, shadow=False, shape="external")
            up = eyy < y0
            pts = [(x + n["bw"] / 2, y0 + h), (x + n["bw"] / 2, eyy)] if not up else [(x + n["bw"] / 2, y0), (x + n["bw"] / 2, eyy + eh)]
            t = n["full"] or n["text"]
            if re.search(r"受け取|取り込|受け", t) and not re.search(r"送|出す|渡", t):
                pts = pts[::-1]
            both = not re.search(r"送|出す|渡|受け取|取り込|受け", t)
            f.arrow(pts, color=INFO, marker="aI", dash=True, both=both)
    # 線
    entries: dict[str, int] = {}

    def stub(n: dict, side: str) -> list[tuple[float, float]]:
        x, y0, h, cy = n["x"], n["y"], n["h"], n["cy"]
        if side == "right":
            return [(x + n["bw"], cy)]
        xc = x + n["bw"] / 2
        if side == "bottom":
            return [(xc, y0 + h), (xc, y0 + h + 5)]
        return [(xc, y0), (xc, y0 - 5)]

    def label_at(px: float, py: float, s: str, anchor: str = "start") -> None:
        if not s:
            return
        tw = text_w(s, 9) + 8
        lx = px if anchor == "start" else px - tw
        f.add(rect(lx, py - 10.5, tw, 13.5, fill=BG, stroke=T, sw=0.8, rx=3))
        f.add(f'<text x="{lx + tw / 2:.1f}" y="{py:.1f}" font-size="9" font-weight="700" text-anchor="middle" '
              f'fill="{T}">{esc(s)}</text>')

    def cname(n: dict) -> str:
        return f"{n['no']}" if n["no"] is not None else ("終了" if n["kind"] == "end" else "開始")

    def conn(cx_: float, cy_: float, letter: str, note: str) -> None:
        f.add(f'<circle cx="{cx_:.1f}" cy="{cy_:.1f}" r="7" fill="{BG}" stroke="{T}" stroke-width="1.3"/>'
              f'<text x="{cx_:.1f}" y="{cy_ + 3.3:.1f}" font-size="9" font-weight="700" text-anchor="middle" fill="{T}">{letter}</text>'
              f'<text x="{cx_:.1f}" y="{cy_ - 10:.1f}" font-size="8.5" text-anchor="middle" fill="{M}">{esc(note)}</text>')

    def chan_y(b: int, off: float, up: bool) -> float:
        return (ltop[b] - 6 - off) if up else (lbot[b] + 8 + off)

    for e in edges:
        a, b = by_key[e["a"]], by_key[e["b"]]
        dash = "2 3" if e["style"] == "bound" else False
        col = M if e["style"] == "bound" else T
        mk = "a" if e["style"] == "bound" else "aT"
        r = e["route"]
        s0 = stub(a, e["exit"])
        sx, sy = s0[-1]
        xb, yb = b["x"], b["cy"]
        g1 = gapx(a["blk"], a["col"]) + e["g1"]
        g2 = gapx(b["blk"], b["col"] - 1) + e["g2"]
        up = e["exit"] == "top"
        if r == "vert":
            xc = a["x"] + a["bw"] / 2
            ye = b["y"] + b["h"] if up else b["y"]
            f.arrow([(xc, s0[0][1]), (xc, ye + (1 if up else -1))], color=col, marker=mk, dash=dash)
        elif r == "adj":
            gx = g1
            pts = s0 + ([(xb - 1, yb)] if abs(sy - yb) < 1 and e["exit"] == "right" else [(gx, sy), (gx, yb), (xb - 1, yb)])
            f.arrow(pts, color=col, marker=mk, dash=dash)
        elif r == "chan":
            yc = chan_y(a["blk"], e["off"], up)
            f.arrow(s0 + [(g1, sy), (g1, yc), (g2, yc), (g2, yb), (xb - 1, yb)], color=col, marker=mk, dash=dash)
        elif r == "side":
            f.arrow(s0 + [(W - 14, sy)], color=col, marker=None, dash=dash)
            conn(W - 7, sy, e["letter"], f"{cname(b)}へ")
            conn(LW + 8, yb, e["letter"], f"{cname(a)}から")
            f.arrow([(LW + 15, yb), (xb - 1, yb)], color=col, marker=mk, dash=dash)
        else:
            yc1 = chan_y(a["blk"], e["off"], up)
            f.arrow(s0 + [(g1, sy), (g1, yc1), (W - 14, yc1)], color=col, marker=None, dash=dash)
            conn(W - 7, yc1, e["letter"], f"{cname(b)}へ")
            yc2 = chan_y(b["blk"], e["off2"], False)
            conn(LW + 8, yc2, e["letter"], f"{cname(a)}から")
            f.arrow([(LW + 15, yc2), (g2, yc2), (g2, yb), (xb - 1, yb)], color=col, marker=mk, dash=dash)
        entries[b["key"]] = entries.get(b["key"], 0) + 1
        if e["when"]:
            if e["exit"] == "right":   # 出口と通り道の間。上の出口があれば線の下、無ければ線の上
                has_top = any(x["exit"] == "top" for x in edges if x["a"] == a["key"])
                label_at(g1 - 2, sy + 14 if has_top else sy - 6, e["when"], anchor="end")
            elif e["exit"] == "bottom":
                label_at(a["x"] + a["bw"] / 2 + 12, a["y"] + a["h"] - 1, e["when"])
            else:
                label_at(a["x"] + a["bw"] / 2 + 12, a["y"] + 12, e["when"])
    for k, cnt in entries.items():   # 合流の点
        if cnt >= 2:
            n = by_key[k]
            f.add(f'<circle cx="{n["x"] - 5:.1f}" cy="{n["cy"]:.1f}" r="3" fill="{T}"/>')
    # 凡例
    types = {lanes[k]["type"] for k in lanes}
    lg = [(f"glyph:{g}", t) for tp, g, t in (("user_ext", "user_ext", "社外の人"), ("user", "user", "社内の人"),
                                              ("system", "app", "新しいシステム"), ("external", "external", "外部のシステム"),
                                              ("tbd", "unknown", "担当が未定")) if tp in types]
    lg += [("term", "開始"), ("endterm", "終了"), ("dec", "判断（分岐）"), ("box", "人の作業"), ("shape:app", "システムの処理"),
           ("shape:document", "帳票・文書"), ("shape:external", "外部のシステム")]
    lg += [(f"glyph:{g}", f"何で: {means_name(m)}") for m, g in (("manual", "hand"), ("screen", "screen"), ("auto", "gear"),
                                                               ("paper", "paper"), ("phone", "phone"), ("fax", "fax"),
                                                               ("email", "email"))]
    H += f.legend(0, H - 6, lg, width=W)
    steps = [n for n in nodes if not n["synth"]]
    notes = []
    if model["own"]:
        notes.append(f"手順・開始・終了・分岐・差し戻しは{nid(label_of(bp, 'name'), bp.get('id'))}の手順の流れのとおり。丸の番号は下の手順の表の番号と同じ"
                     "（箱を押すとその行へ飛ぶ。全文は表にある）"
                     + ("。段をまたぐ線は同じ文字の丸どうしでつながる" if nb > 1 else ""))
    else:
        notes.append("開始・終了・分岐は記載が無い（業務の手順の流れを書くと出る）。"
                     f"手順は{model['how'][len('業務の flow が無いため、'):]}。BR の境目の点線は並び順で置いたもので、"
                     "つながりは原本に無い。丸の番号は下の手順の表の番号と同じ（箱を押すとその行へ飛ぶ。全文は表にある）"
                     + ("。段をまたぐ線は同じ文字の丸どうしでつながる" if nb > 1 else ""))
    if not model["phases"]:
        notes.append("業務の区分の記載が無いため、帯には業務の名前を出した（業務の区分を書き足すと区分ごとに出る）")
    if not any(n.get("means") for n in steps):
        notes.append("「何で（手段）」の記載が無い（手順に手段と機能を書き足すと箱の下に出る）")
    if model["unknown_lanes"]:
        notes.append(f"担当の記載が無い手順 {model['unknown_lanes']} 件を「未定」のレーンに置いた")
    label = (f"業務フロー {name}。レーン（どこの誰）は " + "・".join(f"{lanes[k]['org']} {lanes[k]['role']}" for k in order)
             + f"。手順は {len(steps)} 個で、{nb} 段に分けて左から右へ読む。"
             + ("業務の区分は " + "→".join(model["phases"]) + "。" if model["phases"] else ""))
    return f.wrap(W, H, label, purpose=purpose, detail=detail, notes=notes, fig_id=f"fig-swim-{bp.get('id')}")


FLOW_COLS = [("no", "No"), ("phase", "業務の区分"), ("who", "誰が（組織・役割）"), ("step", "作業"), ("how", "何で（手段・FN）"), ("inputs", "入力"),
             ("outputs", "出力（帳票）"), ("fn", "関係する機能"), ("rules", "業務ルール"), ("branch", "例外・分岐・次"),
             ("inquiry", "問合せ")]


def _fn_by_br(data: dict) -> dict[str, list[dict]]:
    out: dict[str, list[dict]] = {}
    for fn in _items(data.get("functional-requirements")):
        for b in _as_list(fn.get("br")):
            out.setdefault(str(b), []).append(fn)
    return out


def _fn_vals(fn: dict, key: str, n: int = 4) -> str:
    vs = [norm(v) for v in _as_list(fn.get(key))]
    more = f" ほか {len(vs) - n}" if len(vs) > n else ""
    return f"{fn.get('id')}: " + "・".join(vs[:n]) + more


def flow_table(data: dict, bp_id: str) -> list[dict]:
    """業務フロー 1 つの詳細の表の行。番号と順は図（swimlane）の箱と同じ（同じ flow_model から作る）。

    行: {no, anchor, who, how, lane, kind, step, ref, span, inputs, outputs, fn, rules, branch, inquiry, level}
    level が "step" の値はその手順だけのもの。"br" の値は BR（と、その BR を指す FN）全体のもので、
    同じ BR の手順の先頭の行にだけ入れ、span（まとめる行数）を持たせる（手順ごとに推して割り振らない）。
    """
    model = flow_model(data, bp_id)
    if not model:
        return []
    nodes = [n for n in model["nodes"] if not n["synth"]]
    by_key = {n["key"]: n for n in model["nodes"]}
    brs = {b.get("id"): b for b in _items(data.get("business-requirements"))}
    fnb = _fn_by_br(data)
    rows: list[dict] = []
    for i, n in enumerate(nodes):
        ln = n["lane"]
        who = f"{ln['org']}・{ln['role']}" + (f"（{ln['ref']}）" if ln.get("ref") and ln["ref"] not in ln["role"] else "")
        row = {"no": n["no"], "anchor": n["anchor"], "phase": n["phase_name"], "who": who, "how": means_label(n) or "—", "lane": ln["role"],
               "kind": n["kind"], "lane_type": ln["type"], "step": n["full"] or n["text"], "ref": n["ref"], "span": 1,
               "level": "step"}
        if model["own"]:
            st = n["src"]
            nxt = []
            for e in model["edges"]:
                if e["a"] != n["key"]:
                    continue
                t = by_key[e["b"]]
                if t.get("unknown"):
                    continue
                tgt = str(t["no"]) if t["no"] is not None else t["text"]
                follows = i + 1 < len(nodes) and nodes[i + 1]["key"] == e["b"]
                if e["when"] or not follows:
                    nxt.append((f"{e['when']} → {tgt}" if e["when"] else f"次 → {tgt}"))
            row.update(inputs=_as_list(st.get("input")), outputs=_as_list(st.get("output") or st.get("doc")),
                       fn=n["fn"], rules=_as_list(st.get("rule")),
                       branch=nxt + [norm(x) for x in _as_list(st.get("branch")) if not isinstance(x, dict)]
                       + [norm(x) for x in _as_list(st.get("exception"))],
                       inquiry=_ids_in(st.get("inquiry")))
        else:
            first = i == 0 or nodes[i - 1]["group"] != n["group"]
            row["level"] = "br"
            if first:
                span = 1
                while i + span < len(nodes) and nodes[i + span]["group"] == n["group"]:
                    span += 1
                br = brs.get(n["group"], {})
                fns = fnb.get(str(n["group"]), [])
                row.update(span=span,
                           inputs=[_fn_vals(fn, "inputs") for fn in fns if fn.get("kind") != "帳票" and fn.get("inputs")],
                           outputs=[f"{fn.get('name')}（帳票・{fn.get('id')}）" for fn in fns if fn.get("kind") == "帳票"]
                           + [_fn_vals(fn, "outputs") for fn in fns if fn.get("kind") != "帳票" and fn.get("outputs")],
                           fn=[nid(fn.get("name"), fn.get("id")) for fn in fns],
                           rules=[f"{n['group']}: {r}" for r in _as_list(br.get("rules"))],
                           branch=[f"{fn.get('id')}: {e}" for fn in fns for e in _as_list(fn.get("exceptions"))[:2]],
                           inquiry=_ids_in(br.get("inquiry"), br.get("question")))
            else:
                row.update(span=0, inputs=[], outputs=[], fn=[], rules=[], branch=[], inquiry=[])
        if ln["type"] == "tbd":
            row["branch"] = ["担当が未定"] + list(row["branch"])
        elif ln.get("out"):
            row["branch"] = ["範囲の外（人が行う）"] + list(row["branch"])
        rows.append(row)
    return rows


def flow_table_html(data: dict, bp_id: str, *, caption: str | None = None, more: int = 4) -> str:
    """詳細の表の HTML。行に id（step_anchor）を付ける。BR 単位の値は rowspan でまとめる。"""
    set_people(data)
    rows = flow_table(data, bp_id)
    if not rows:
        return missing(f"業務フローの表 {bp_id}", "この業務の手順が無い")
    model = flow_model(data, bp_id) or {}

    def cell(vals: list, k: str) -> str:
        vals = [v for v in vals if norm(v)]
        if not vals:
            return "—"
        shown = vals if k in ("fn", "inquiry", "branch") else vals[:more]
        li = ("・" if k == "inquiry" else "<br>").join(_linkify_html(keep_ids(v) if k == "inquiry" else str(v)) for v in shown)
        if len(vals) > len(shown):
            li += f'<br><span class="ft-more">他 {len(vals) - len(shown)} 件（元の行を見る）</span>'
        return li

    head = "".join(f'<th class="ft-seq">{esc(lab)}</th>' if k == "no" else f"<th>{esc(lab)}</th>" for k, lab in FLOW_COLS)
    body = []
    for r in rows:
        tds = [f'<td class="ft-no">{r["no"]}</td>', f'<td>{esc(r["phase"])}</td>', f'<td>{_linkify_html(r["who"])}</td>',
               f'<td>{_linkify_html(r["step"])}<br><span class="ft-ref"><a href="#id-{esc(r["ref"])}">{esc(r["ref"])}</a></span></td>',
               f'<td>{_linkify_html(r["how"])}</td>']
        for k, _ in FLOW_COLS[5:]:
            if r["span"] == 0:
                continue
            rs = f' rowspan="{r["span"]}"' if r["span"] > 1 else ""
            tds.append(f"<td{rs}>{cell(r[k], k)}</td>")
        cls = f' class="ft-{r["lane_type"]}"'
        body.append(f'<tr id="{esc(r["anchor"])}"{cls}>' + "".join(tds) + "</tr>")
    notes = []
    if model.get("own"):
        ends = [n["text"] for n in model["nodes"] if n["kind"] == "end"]
        notes.append(f"開始: {model['trigger'] or '（きっかけ不明）'}。終了: {'／'.join(ends) or '（結果不明）'}")
    else:
        notes.append("入力・出力・機能・業務ルール・例外・問合せは BR（とその BR を指す FN）の単位でまとめた（手順ごとには推して割り振らない）。"
                     "「何で（手段）」は原本に無い")
    cap = esc(caption or f"{bp_id} の手順の表（番号は上の図の箱の番号と同じ）")
    cols = "".join(f'<col style="width:{w}%">' for w in (3, 6, 10, 12, 9, 11, 10, 10, 11, 12, 6))
    return (f'<div class="ft-wrap ft-detail"><table class="flow-table"><caption>{cap}</caption><colgroup>{cols}</colgroup>'
            f'<thead><tr>{head}</tr></thead><tbody>{"".join(body)}</tbody></table>'
            + "".join(f'<p class="fig-note">{_linkify_html(n)}</p>' for n in notes) + "</div>\n")


# ════════════════════════════════════════════════════════════
# 1b. 状態の遷移（業務の states）
# ════════════════════════════════════════════════════════════
def fig_process_map(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """業務の全体の流れ。業務（BP）を左から右へ並べ（order があればその順、無ければ processes の順）、
    行は各業務の手順の担当（レーン）。業務どうしのつながりは next_process（無ければ並び順で薄い矢印）。"""
    bps = _items(data.get("business-requirements"), "processes")
    if not bps:
        return missing("業務の全体の流れ", "business-requirements.yaml に processes（業務の一覧）が無い")
    pos0 = {id(b): i for i, b in enumerate(bps)}

    def okey(b: dict) -> tuple:
        o = b.get("order")
        return (0, float(o), pos0[id(b)]) if isinstance(o, (int, float)) else (1, 0.0, pos0[id(b)])

    bps = sorted(bps, key=okey)
    f = Fig("pmap", doc_id)
    STRIP, LW, LP, RM = 22, 146, 10, 16
    cols = []
    lanes: dict[str, dict] = {}
    for bp in bps:
        model = flow_model(data, str(bp.get("id"))) or {"nodes": []}
        steps = [n for n in model["nodes"] if not n["synth"]]
        per: dict[str, list] = {}
        for n in steps:
            lanes.setdefault(n["lane"]["key"], n["lane"])
            per.setdefault(n["lane"]["key"], []).append(n)
        cols.append({"bp": bp, "per": per, "n": len(steps), "phases": model.get("phases") or []})
    order = sorted(lanes, key=lambda k: (LANE_ORDER[lanes[k]["type"]], list(lanes).index(k)))
    MINC = 104
    W = max(980, min(1300, LW + LP + RM + len(cols) * MINC))
    avail = W - LW - LP - RM
    nb = max(1, -(-len(cols) * MINC // int(avail)))
    per_b = -(-len(cols) // nb)
    colw = min(avail / per_b, 220)
    BW = colw - 22
    HL = LW - STRIP - 32
    ids = {str(c["bp"].get("id")): i for i, c in enumerate(cols)}
    # つながり: next_process があればそれ。無い業務は並び順の次へ薄い矢印
    links = []
    implied = False
    for i, c in enumerate(cols):
        nx = [norm(x) for x in _as_list(c["bp"].get("next_process")) if norm(x) in ids]
        if nx:
            links += [(i, ids[x], True) for x in nx]
        elif i + 1 < len(cols):
            links.append((i, i + 1, False))
            implied = True
    f.text(0, 2, "業務の全体の流れ", size=14, weight=700)
    y = 28
    H = y
    for b in range(nb):
        cs = list(range(b * per_b, min(len(cols), (b + 1) * per_b)))
        used = [k for k in order if any(k in cols[i]["per"] for i in cs)]
        heads = [text_h(nid(label_of(cols[i]['bp'], 'name'), cols[i]['bp'].get('id')), BW + 4, 10.5) for i in cs]
        HB = max(heads) + 12
        # 帯の上の弧: next_process（実線）。next_process が 1 つでもあれば、無い業務の並び順のつなぎも点線の弧で出す
        explicit = any(sl for _, _, sl in links)
        far = [(a, z, sl) for a, z, sl in links if a in cs and z in cs and (sl or explicit)]
        lv: list[int] = []
        for k_, (a, z, _) in enumerate(far):   # 重ならない弧は同じ高さに
            lo, hi = min(a, z), max(a, z)
            used_lv = {lv[j] for j, (a2, z2, _) in enumerate(far[:k_]) if not (max(a2, z2) <= lo or min(a2, z2) >= hi)}
            lv.append(min(set(range(len(far) + 1)) - used_lv))
        top = y + (16 + 9 * max(lv) if far else 0)
        cx = {i: LW + LP + (i - cs[0]) * colw + 11 for i in cs}
        # 業務の帯（見出し）: 押すとその業務の節へ
        for i in cs:
            bp = cols[i]["bp"]
            x = cx[i] - 6
            f.add(f'<a href="#id-{esc(str(bp.get("id")))}">')
            f.add(f'<path d="M{x:.1f},{top:.1f} H{x + BW + 4:.1f} L{x + BW + 12:.1f},{top + HB / 2:.1f} '
                  f'L{x + BW + 4:.1f},{top + HB:.1f} H{x:.1f} L{x + 8:.1f},{top + HB / 2:.1f} Z" '
                  f'fill="color-mix(in srgb,{AC} {18 if i % 2 == 0 else 9}%,{BG})" stroke="{AC}" stroke-width="1"/>')
            th = heads[i - cs[0]]
            f.text(x + 8 + (BW - 4) / 2, top + (HB - th) / 2, nid(label_of(bp, "name"), bp.get("id")), size=10.5,
                   weight=700, width=BW + 4, anchor="middle", link=False)
            f.add("</a>")
        # 遠い業務へのつながりは帯の上を回す
        for (a, z, solid), lvl in zip(far, lv):
            yy = top - 8 - 9 * lvl
            xa, xz = cx[a] + BW / 2 + 6, cx[z] + BW / 2 - 6
            f.arrow([(xa, top), (xa, yy), (xz, yy), (xz, top - 1)], color=T if solid else M,
                    marker="aT" if solid else "a", dash=not solid, sw=1.6 if solid else 1.1)
        ly = top + HB + 10
        strips: list[list] = []   # 組織の帯（左の縦の帯）: [区分, 上, 下]
        for k in used:
            ln = lanes[k]
            hh = text_h(_lane_sub(ln), HL, 8.5) + text_h(ln["role"], HL, 10) + 12
            cells = [cols[i]["per"].get(k, []) for i in cs]
            rh = max([hh, 34] + [box_need(_pm_text(c), BW, size=9.5, lpad=2, rpad=2) for c in cells if c]) + 10
            tp = ln["type"]
            fill = {"system": f"color-mix(in srgb,{AC} 5%,{BG})", "external": f"color-mix(in srgb,{INFO} 5%,{BG})",
                    "user_ext": f"color-mix(in srgb,{WARN} 4%,{BG})"}.get(tp, BG)
            f.add(rect(STRIP, ly, W - STRIP, rh, fill=fill, stroke=BD, sw=1, rx=0))
            f.add(rect(STRIP, ly, LW - STRIP, rh, fill=BG3, stroke=BD, sw=1, rx=0))
            g = LANE_GROUP[tp]
            if strips and strips[-1][0] == g:
                strips[-1][2] = ly + rh
            else:
                if strips and "社外" in (strips[-1][0], g):
                    f.add(f'<line x1="0" y1="{ly:.1f}" x2="{W}" y2="{ly:.1f}" stroke="{T}" stroke-width="2.4"/>')
                strips.append([g, ly, ly + rh])
            if ln.get("tech"):
                f.add(icon_svg(ln["tech"], STRIP + 5, ly + 6, 18))
            else:
                f.add(glyph(_lane_glyph(ln), STRIP + 6, ly + 7, 16, AC if tp == "system" else INFO if tp == "external"
                            else WARN if tp == "tbd" else T))
            h1 = f.text(STRIP + 27, ly + 5, ln["role"], size=10, weight=700, width=HL, link=False)
            f.text(STRIP + 27, ly + 7 + h1, _lane_sub(ln), size=8.5, fill=M, width=HL)
            for i, c in zip(cs, cells):
                if not c:
                    continue
                bid = str(cols[i]["bp"].get("id"))
                tb = ln["type"] == "tbd"
                titles = " / ".join(f"{n['no']} {n['full'] or n['text']}" if n["no"] is not None else (n["full"] or n["text"])
                                    for n in c)
                bh = box_need(_pm_text(c), BW, size=9.5, lpad=2, rpad=2)
                f.box(cx[i], ly + (rh - bh) / 2, BW, bh, _pm_text(c), size=9.5, weight=500,
                      fill=SYSF if tp == "system" else EXTF if tp == "external" else BG2,
                      stroke=AC if tp == "system" else INFO if tp == "external" else BD, shadow=False, tbd=tb,
                      href=f"#id-{bid}", title=f"{bid}: {titles}", lpad=2, rpad=2)
            ly += rh
        for g, y1, y2 in strips:
            gcol = {"社外": WARN, "社内": T, "システム": AC, "外部": INFO, "未定": WARN}[g]
            f.add(rect(0, y1, STRIP, y2 - y1, fill=f"color-mix(in srgb,{gcol} 16%,{BG})", stroke=BD, sw=1, rx=0))
            cy = (y1 + y2) / 2 - len(g) * 11 / 2
            for c_i, ch in enumerate(g):
                f.add(f'<text x="{STRIP / 2}" y="{cy + c_i * 11 + 9:.1f}" font-size="10" font-weight="700" '
                      f'text-anchor="middle" fill="{gcol}">{esc(ch)}</text>')
        y = ly + 22
        H = y
    lg = [("box", "業務（押すとその業務の節へ）"), ("box", "その担当がこの業務でする手順（並びの順）")]
    H += f.legend(0, H - 10, lg, width=W)
    notes = []
    if implied and any(sl for _, _, sl in links):
        notes.append("実線の矢印は業務のつながり（次の業務）。つながりの記載が無い業務（"
                     + "・".join(label_of(cols[a]["bp"], "name", "id") for a, _, sl in links if not sl)
                     + "）は並び順の次へ点線でつないだ（その点線はつながりを表さない）")
    elif implied:
        notes.append("業務どうしのつながりの記載が無い。帯は業務の並び順で左から右へ置いた。並び順はつながりを表さない")
    if nb > 1:
        notes.append(f"業務が {len(cols)} 個あり横幅に収まらないため {nb} 段に分けた。上の段の右端から下の段の左端へ続く")
    if any(c["n"] == 0 for c in cols):
        notes.append("手順の無い業務: " + "・".join(label_of(c["bp"], "name", "id") for c in cols if c["n"] == 0)
                     + "（flow も system_scope も無い）")
    who = [f"{lanes[k]['org']} {lanes[k]['role']}" for k in order]   # 手順の記載が無い業務だけのときは空
    label = ("業務の全体の流れ。業務は " + "→".join(nid(label_of(c['bp'], 'name'), c['bp'].get('id')) for c in cols)
             + "。" + (f"行は担当で、{'・'.join(who)}。" if who else ""))
    return f.wrap(W, H, label, purpose=purpose, detail=detail or "各業務の業務フローと手順の表", notes=notes,
                  fig_id="fig-process-map")


def fig_business_overview(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """業務全体図: 作るシステムの枠の中の業務（担当と拠点を添える）、社外の組織と外のシステム、渡すもの、範囲の破線、凡例。
    組み立てと配置は tools/business_overview.py（スライドも同じ）。"""
    import business_overview as BO
    m = BO.model(data, flow_model)
    if not m or not m["procs"]:
        return missing("業務全体図", "business-requirements.yaml に processes（業務の一覧）が無い")
    f = Fig("bizov", doc_id)
    W, FS, TOP = 980, 11.5, 24
    g = BO.best_layout(m, W=W, fs=FS, measure=text_w)
    f.text(0, 2, "業務全体図", size=14, weight=700)
    f.add(f'<g transform="translate(0,{TOP})">')
    fx, fy, fw, fh = g["frame"]
    sx, sy, sw_, sh_ = g["scope"]
    f.add(rect(fx, fy, fw, fh, fill=f"color-mix(in srgb,{AC} 7%,{BG})", stroke=AC, sw=1.8, rx=10))
    f.add(f'<rect x="{sx:.1f}" y="{sy:.1f}" width="{sw_:.1f}" height="{sh_:.1f}" rx="14" fill="none" stroke="{OK}" '
          f'stroke-width="2.2" stroke-dasharray="9 5"/>')
    lx, ly = g["scope_label"][:2]
    f.text(lx + FS * 0.5, ly + 3, "この案件の範囲", size=FS, weight=700, fill=OK, link=False)
    tx, ty = g["title"][:2]
    f.add(glyph("app", tx + 2, ty + 3, FS + 4, AC))
    f.text(tx + FS + 12, ty + 3, m["system"], size=FS + 2, weight=700, link=False)
    nm = BO.names(m)
    proc_ids = {p["id"] for p in m["procs"]}
    for r in g["routes"]:   # 線は箱の下に敷く（箱の中は通らないが、端の印が箱の縁に乗る）
        inner = r["a"] in proc_ids and r["b"] in proc_ids
        col, mk = (T, "aT") if inner else (M, "a")
        f.arrow(r["pts"], color=col, marker=mk if r["directed"] else "", dash=not r["stated"], sw=1.5 if inner else 1.3)
    for b in g["boxes"]:
        x, y, w, h, kind, node = b["x"], b["y"], b["w"], b["h"], b["kind"], b["node"]
        if kind == "proc":
            href = f"#id-{node['id']}"
            f.add(f'<a href="{esc(href)}"><title>{esc(nid(node["name"], node["id"]))}</title>')
            f.add(rect(x, y, w, h, fill=BG2 if node.get("ghost") else BG, stroke=BD2 if node.get("ghost") else AC, sw=1.6,
                       rx=12, dash=bool(node.get("ghost")), extra=f' filter="url(#sh{f.uid})"'))
        elif kind == "org":
            f.add(rect(x, y, w, h, fill=BG2, stroke=T, sw=1.3, rx=4))
        else:
            f.add(shape_svg("external", x, y, w, h, stroke=INFO, fill=EXTF, sw=1.4))
        _bo_rows(f, b, FS)
        if kind == "proc":
            f.add("</a>")
    for lb in g["labels"]:
        x, y, w, h = lb["x"], lb["y"], lb["w"], lb["h"]
        f.add(f'<rect x="{x:.1f}" y="{y:.1f}" width="{w:.1f}" height="{h:.1f}" rx="2" fill="{BG}" opacity="0.94"/>')
        ix = 0.0
        icon = BO.BY_GLYPH.get(lb["by"])
        if icon and not lb["mark"]:
            f.add(glyph(icon, x + 1, y + 1.5, FS - 0.5, M))
            ix = FS * 1.4
        for k, line in enumerate(lb["lines"]):
            f.add(f'<text x="{x + 2 + ix:.1f}" y="{y + 1 + g["label_size"] * (0.92 + 1.25 * k):.1f}" font-size="{g["label_size"]}" '
                  f'fill="{T}">{esc(reader(line))}</text>')
    f.add("</g>")
    H = TOP + g["H"] + 8
    lg = [("proc", "業務（押すとその業務の節へ）"), ("sys", "作るシステム"), ("shape:external", "外のシステム"),
          ("glyph:user_ext", "社外の組織・人"), ("glyph:user", "担当"), ("glyph:office", "拠点（建物の形は場所の種類）"),
          ("line", "やり取りと業務のつながり（札は渡すもの）")]
    if any(r["stated"] and not r["directed"] for r in g["routes"]):
        lg.append(("line_na", "向き未記載"))
    if any(not r["stated"] for r in g["routes"]):
        lg.append(("dash_na", "渡すもの未記載"))
    lg.append(("scope", "この案件の範囲"))
    used = [k for k in BO.BY_GLYPH if any(r["by"] == k and r["text"] for r in g["routes"])]
    lg += [(f"glyph:{BO.BY_GLYPH[k]}", BO.BY_NAME[k]) for k in used]
    H += f.legend(0, H, lg, width=W) + 6
    label = (f"業務全体図。{m['system']}の中の業務は{'・'.join(p['name'] for p in m['procs'])}。"
             + (f"社外の相手は{'・'.join(o['name'] for o in m['orgs'])}。" if m["orgs"] else "")
             + (f"外のシステムは{'・'.join(s['name'] for s in m['systems'])}。" if m["systems"] else ""))
    return f.wrap(W, H, label, purpose=purpose, detail=detail or "直後の表", notes=business_overview_notes(m, g),
                  fig_id="fig-business-overview", min_w=760)


def _bo_rows(f: "Fig", b: dict, FS: float) -> None:
    """業務全体図の箱の中の行（中央寄せ。印のある行は印と文字の組で寄せる）。"""
    import business_overview as BO
    x, y, w, h = b["x"], b["y"], b["w"], b["h"]
    rows = b["rows"]
    yy = y + (h - BO._rows_height(rows, FS)) / 2 + FS * 0.6
    for r in rows:
        if r.get("big"):
            s = r["size"]
            f.add(glyph(r["big"], x + w / 2 - s / 2, yy - 1, s, T if r["big"] == "user_ext" else INFO))
            yy += s + FS * 0.2
            continue
        size = r["size"]
        iw = FS * 1.6 if r["icon"] else 0
        bw = max(text_w(t, size) for t in r["lines"])
        left = x + (w - bw - iw) / 2
        if r["icon"]:
            f.add(glyph(r["icon"], left, yy + size * 0.12, size * 1.08, T if r["icon"] in ("user", "app") else M))
        for t in r["lines"]:
            attr = (f'x="{left + iw:.1f}"' if r["icon"] else f'x="{x + w / 2:.1f}" text-anchor="middle"')
            f.add(f'<text {attr} y="{yy + size * 0.95:.1f}" font-size="{size}" font-weight="{700 if r["bold"] else 400}" '
                  f'fill="{T}">{esc(reader(t))}</text>')
            yy += size * 1.3
        yy += FS * 0.2


def business_overview_notes(m: dict, g: dict | None = None) -> list[str]:
    """図の下に出す注記（番号にした札・引けなかった線・描かない業務・記載が無いもの）。記載が無いものの判定はスライドと BO1 と同じ。"""
    import business_overview as BO
    nm = BO.names(m)
    notes = []
    if g and g["marks"]:
        notes.append("図で番号にした渡すもの: " + "／".join(f"{k} {v}" for k, v in g["marks"]))
    if g and g["missed"]:
        notes.append("図に引けなかったつながり・札（表にはある）: "
                     + "／".join(f"{nm.get(x['a'], x['a'])} → {nm.get(x['b'], x['b'])}" for x in g["missed"]))
    if m["excluded"]:
        notes.append(BO.excluded_note(m["excluded"]))
    for _, head, items in BO.gaps(m):
        notes.append(head + (": " + "・".join(nid(n, i) if i else n for n, i in items) if items else ""))
    return notes


def business_overview_table_html(data: dict) -> str:
    """業務全体図と対になる表: 業務 → 担当・拠点・使うシステム・やり取りの相手（図と同じ原本から）。"""
    import business_overview as BO
    set_people(data)
    m = BO.model(data, flow_model)
    if not m or not m["procs"]:
        return ""
    head = "".join(f"<th>{esc(h)}</th>" for h in ("業務", "担当", "拠点", "使うシステム", "やり取りの相手と渡すもの"))
    body = []
    for r in BO.table_rows(m):
        cells = ["・".join(r["actors"]) or ("システム処理" if r["systems"] else "—"), "・".join(r["places"]) or "—", "・".join(r["systems"]) or "—"]
        ex = "<br>".join(_linkify_html(x) for x in r["exchanges"]) or "—"
        body.append(f'<tr id="bo-{esc(r["id"])}"><td><a href="#id-{esc(r["id"])}">{_linkify_html(r["name"])}</a></td>'
                    + "".join(f"<td>{_linkify_html(c)}</td>" for c in cells) + f"<td>{ex}</td></tr>")
    return (f'<div class="ft-wrap"><table class="flow-table bo-table"><caption>業務ごとの担当・拠点・使うシステム・やり取り'
            f'（← は受け取る、→ は渡す）</caption><colgroup><col style="width:18%"><col style="width:18%"><col style="width:14%">'
            f'<col style="width:18%"><col style="width:32%"></colgroup><thead><tr>{head}</tr></thead>'
            f'<tbody>{"".join(body)}</tbody></table></div>\n')


def _pm_text(c: list) -> str:
    """セルの文字: その担当の手順の名前（label、無ければ全文）を並びの順に「・」でつなぐ。番号は出さない。"""
    return "・".join(n["text"] for n in c)


_COND_RE = re.compile(r"とき|場合|超え|無い|少ない|多い|以上|以下|未満|より")


def _st_who(t: dict, shs: dict) -> str:
    """遷移を誰が行うか。名前が主で ID は従（「営業事務（SH-02）」）。"""
    by = norm(t.get("by"))
    parts = [nid(_role_short(shs.get(i), i), i) for i in ID_RE.findall(by) if i.startswith("SH-")]
    if "システム" in by:
        parts.append("システム")
    if not parts:
        return "未定（TBD）" if is_tbd(by) or not by else by
    return "・".join(parts) + ("（TBD）" if is_tbd(by) else "")


def states_model(bp: dict, shs: dict) -> dict:
    """states を図の部品にする。判断（decision）は同じ from・同じ decision の行を 1 つのひし形にまとめ、
    出口に条件（when）を付ける。同じ行き先への出口は条件を「／」でつなぐ。"""
    stt = bp.get("states") or {}
    order = [norm(s) for s in _as_list(stt.get("order"))]
    trs = [t for t in _as_list(stt.get("transitions")) if isinstance(t, dict)]
    idx = {s: i for i, s in enumerate(order)}
    nodes: dict[str, dict] = {"start": {"kind": "start", "idx": -1.0}}
    for s in order:
        nodes[s] = {"kind": "state", "idx": float(idx[s]), "text": s}
    edges: list[dict] = []
    skipped: list[str] = []
    decs: dict[tuple[str, str], list[dict]] = {}
    for t in trs:
        a, b = norm(t.get("from")), norm(t.get("to"))
        if b not in idx:
            skipped.append(f"{a or '（始まり）'} → {b or '（行き先なし）'}（order に無い）")
            continue
        src = a if a in idx else "start"
        if a and a not in idx and not re.fullmatch(r"[（(]?(始まり|開始|start)[）)]?", a):
            skipped.append(f"{a} → {b}（from が order に無いので開始からにした）")
        if norm(t.get("decision")) and src != "start":
            decs.setdefault((src, norm(t.get("decision"))), []).append(t)
            continue
        if src == b:   # 同じ状態への遷移: 箱の右に小さな輪
            nodes[b].setdefault("loops", []).append({"a": b, "b": b, "when": norm(t.get("when")),
                                                      "trigger": norm(t.get("trigger")), "who": _st_who(t, shs),
                                                      "tbd": is_tbd(t.get("by")), "rows": [t], "cond_prefix": True})
            continue
        edges.append({"a": src, "b": b, "when": norm(t.get("when")), "trigger": norm(t.get("trigger")),
                      "who": _st_who(t, shs), "tbd": is_tbd(t.get("by")), "rows": [t], "cond_prefix": True})
    for k, (a, q) in enumerate(decs):
        rows = decs[(a, q)]
        dk = f"dec{k}"
        nodes[dk] = {"kind": "dec", "idx": idx[a] + 0.5, "text": q, "from": a}
        trig = {norm(t.get("trigger")) for t in rows}
        who = {_st_who(t, shs) for t in rows}
        common_t = trig.pop() if len(trig) == 1 else ""
        common_w = who.pop() if len(who) == 1 else ""
        edges.append({"a": a, "b": dk, "when": "", "trigger": common_t, "who": common_w,
                      "tbd": any(is_tbd(t.get("by")) for t in rows), "rows": rows, "cond_prefix": False})
        by_to: dict[str, list[dict]] = {}
        for t in rows:
            by_to.setdefault(norm(t.get("to")), []).append(t)
        for b, rs in by_to.items():
            whens = [norm(t.get("when")) for t in rs if norm(t.get("when"))]
            edges.append({"a": dk, "b": b, "when": "／".join(whens) or "（条件が原本に無い）", "nowhen": not whens,
                          "trigger": "／".join(norm(t.get("trigger")) for t in rs) if not common_t else "",
                          "who": "・".join(dict.fromkeys(_st_who(t, shs) for t in rs)) if not common_w else "",
                          "tbd": any(is_tbd(t.get("by")) for t in rs), "rows": rs, "cond_prefix": False})
    outs = {s for s in order if any(e["a"] == s for e in edges)}
    finals = [s for s in order if s not in outs]
    for s in finals:
        if any(e["b"] == s for e in edges):   # どこからも来ない状態に終了は付けない
            nodes[f"end:{s}"] = {"kind": "end", "idx": idx[s] + 0.3}
            edges.append({"a": s, "b": f"end:{s}", "when": "", "trigger": "", "who": "", "tbd": False, "rows": [],
                          "plain": True})
    for e in edges:
        e["back"] = nodes[e["b"]]["idx"] <= nodes[e["a"]]["idx"]
    # 条件の分岐が原本に無い（同じ from から複数の行き先があり、trigger が条件らしい）
    nocond = []
    for s in order:
        es = [e for e in edges if e["a"] == s and not e.get("plain") and nodes[e["b"]]["kind"] == "state"]
        if len(es) > 1 and any(not e["when"] and _COND_RE.search(re.sub(r"（[^）]*）|\([^)]*\)", "", e["trigger"])) for e in es):
            nocond.append(s)
    return {"order": order, "nodes": nodes, "edges": edges, "finals": finals, "skipped": skipped,
            "nocond": nocond, "trs": trs, "stt": stt}


def _st_slot(e: dict) -> list[tuple[str, float, int, str]]:
    """矢印の札の行: (文字, 大きさ, 太さ, 色)。条件 → きっかけ → 誰が。"""
    out = []
    if e["when"]:
        out.append(((("条件: " if e.get("cond_prefix") else "") + e["when"]), 9.5, 700, WARN if e.get("nowhen") else T))
    if e["trigger"]:
        out.append((e["trigger"], 9, 400, T))
    if e["who"]:
        out.append(("担当: " + e["who"], 8.5, 400, WARN if e["tbd"] else M))
    return out


def _layout_layers(nodes: dict, ledges: list[tuple[str, str]]) -> tuple[dict, list[list[str]]]:
    """層の割り付け（Sugiyama の簡易版）。ledges は上から下へ向けた辺（戻りは逆向きにしてある）。
    返り値: (各節点の層, 層ごとの並び)。札・中継の節点は呼び出し側で足す。"""
    rank: dict[str, int] = {}
    for n in sorted(nodes, key=lambda k: nodes[k]["idx"]):
        ins = [rank[u] + 2 for u, v in ledges if v == n and u in rank]
        rank[n] = max(ins, default=0)
    return rank, []


def _crossings(layers: list[list[str]], succ: dict) -> int:
    c = 0
    for r in range(len(layers) - 1):
        pos = {n: i for i, n in enumerate(layers[r + 1])}
        segs = [(i, pos[v]) for i, u in enumerate(layers[r]) for v in succ.get(u, []) if v in pos]
        for k, (a1, b1) in enumerate(segs):
            for a2, b2 in segs[k + 1:]:
                if (a1 - a2) * (b1 - b2) < 0:
                    c += 1
    return c


def fig_states(data: dict, *, doc_id: str, of: str | None = None, purpose=None, detail=None) -> str:
    """状態の遷移。上から下へ、開始（●）→ 状態 → 終了（◎）。同じきっかけで条件によって行き先が分かれる所は
    ひし形の判断（decision）を置き、出口に条件（when）を付ける。矢印の札は 条件 → きっかけ（trigger）→ 担当（by）。
    戻る遷移（請求した → 出荷した など）は破線。"""
    bps = [b for b in _items(data.get("business-requirements"), "processes")
           if isinstance(b.get("states"), dict) and (of is None or b.get("id") == of)]
    if not bps:
        return missing("状態の遷移", f"{of or '業務'} に状態の並びと遷移の記載が無い")
    shs = _sh_index(data)
    out = []
    for bp in bps:
        m = states_model(bp, shs)
        order, nodes, edges = m["order"], m["nodes"], m["edges"]
        if not order:
            out.append(missing(f"状態の遷移 {nid(label_of(bp, 'name'), bp.get('id'))}", "states.order が空"))
            continue
        f = Fig("states", doc_id)
        SLOTW, GAP = 210, 16
        # 節点の大きさ
        for k, n in nodes.items():
            if n["kind"] == "state":
                n["w"] = min(170, max(104, text_w(n["text"], 10.5) + 30))
                n["h"] = n["bh"] = max(38, box_need(n["text"], n["w"], size=10.5))
            elif n["kind"] == "dec":
                n["w"] = min(230, max(150, text_w(n["text"], 10) * 0.75 + 60))
                n["h"] = max(58, text_h(n["text"], n["w"] * 0.52, 10) + 34)
            elif n["kind"] == "start":
                n["w"] = n["h"] = 18
            else:
                n["w"] = n["h"] = 22
            n["lw"] = n["rw"] = n["w"] / 2
            if n.get("loops"):   # 輪と札の分だけ右を空ける
                n["loop_lines"] = [ln_ for e in n["loops"] for ln_ in _st_slot(e)]
                lw_ = max(min(SLOTW, max(text_w(x, sz) for x in wrap(s_, SLOTW, sz)[0])) for s_, sz, _, _ in n["loop_lines"])
                n["rw"] += 30 + lw_ + 8
                n["h"] = max(n["h"], sum(text_h(s_, SLOTW, sz) + 1 for s_, sz, _, _ in n["loop_lines"]) + 4)
        # 上から下へ向けた辺（戻りは逆向き）と層
        ledges = [(e["b"], e["a"]) if e["back"] else (e["a"], e["b"]) for e in edges]
        rank, _ = _layout_layers(nodes, ledges)
        # 札（slot）と中継（dummy）を足して、各辺を隣の層どうしの鎖にする
        chains = []
        for k, (e, (u, v)) in enumerate(zip(edges, ledges)):
            ru, rv = rank[u], rank[v]
            if rv - ru < 2:
                rank[v] = rv = ru + 2
            slot_r = ru + 1 if not e["back"] else rv - 1
            chain = [u]
            for r in range(ru + 1, rv):
                nk = f"s{k}" if r == slot_r else f"d{k}_{r}"
                if r == slot_r:
                    lines = _st_slot(e)
                    tw = max([min(SLOTW, max(text_w(ln_, sz) for ln_ in wrap(s, SLOTW, sz)[0])) for s, sz, _, _ in lines]
                             + [0])
                    th = sum(text_h(s, SLOTW, sz) + 1 for s, sz, _, _ in lines)
                    nodes[nk] = {"kind": "slot", "lines": lines, "w": tw + 12 if lines else 2, "h": th + 4 if lines else 4,
                                 "lw": 3, "rw": tw + 10 if lines else 1, "edge": k}
                else:
                    nodes[nk] = {"kind": "dummy", "w": 6, "h": 2, "lw": 3, "rw": 3, "edge": k}
                rank[nk] = r
                chain.append(nk)
            chain.append(v)
            chains.append(chain)
        succ: dict[str, list[str]] = {}
        pred: dict[str, list[str]] = {}
        for ch in chains:
            for a, b in zip(ch, ch[1:]):
                succ.setdefault(a, []).append(b)
                pred.setdefault(b, []).append(a)
        R = max(rank.values()) + 1
        # 並びの初め: 開始から深さ優先（行き先は order の順）
        seen: list[str] = []

        def dfs(n: str) -> None:
            if n in seen:
                return
            seen.append(n)
            for v in sorted(succ.get(n, []), key=lambda x: nodes[x].get("idx", nodes[chains[nodes[x]["edge"]][-1]]["idx"])
                            if "edge" in nodes[x] else nodes[x]["idx"]):
                dfs(v)

        for n in sorted([k for k in nodes if not pred.get(k)], key=lambda k: nodes[k].get("idx", 99)):
            dfs(n)
        layers = [[n for n in seen if rank[n] == r] for r in range(R)]
        best, best_c = [list(x) for x in layers], _crossings(layers, succ)
        for it in range(12):   # 交わりを減らす（重心）
            rng = range(1, R) if it % 2 == 0 else range(R - 2, -1, -1)
            for r in rng:
                ref = layers[r - 1] if it % 2 == 0 else layers[r + 1]
                pos = {n: i for i, n in enumerate(ref)}
                nb = pred if it % 2 == 0 else succ
                cur = {n: i for i, n in enumerate(layers[r])}
                layers[r].sort(key=lambda n: (sum(pos[x] for x in nb.get(n, []) if x in pos)
                                              / max(1, len([x for x in nb.get(n, []) if x in pos]))
                                              if any(x in pos for x in nb.get(n, [])) else cur[n], cur[n]))
            c = _crossings(layers, succ)
            if c < best_c:
                best, best_c = [list(x) for x in layers], c
        layers = best
        # 横の位置: 隣の層の平均へ寄せ、重ならないよう左右から詰めて平均を取る
        X: dict[str, float] = {}
        for L in layers:
            x = 0.0
            for n in L:
                X[n] = x + nodes[n]["lw"]
                x = X[n] + nodes[n]["rw"] + GAP

        def place(L: list[str], want: dict[str, float]) -> None:
            if not L:
                return
            lo = []
            for i, n in enumerate(L):
                v = want[n]
                if i:
                    v = max(v, lo[-1] + nodes[L[i - 1]]["rw"] + GAP + nodes[n]["lw"])
                lo.append(v)
            hi = [0.0] * len(L)
            for i in range(len(L) - 1, -1, -1):
                v = want[L[i]]
                if i < len(L) - 1:
                    v = min(v, hi[i + 1] - nodes[L[i + 1]]["lw"] - GAP - nodes[L[i]]["rw"])
                hi[i] = v
            for i, n in enumerate(L):
                X[n] = (lo[i] + hi[i]) / 2

        for it in range(40):
            down = it % 2 == 0
            rng = range(1, R) if down else range(R - 2, -1, -1)
            for r in rng:
                want = {}
                for n in layers[r]:
                    nb = (pred.get(n, []) if down else succ.get(n, [])) + (
                        (succ.get(n, []) if down else pred.get(n, [])) if it > 24 else [])
                    want[n] = sum(X[x] for x in nb) / len(nb) if nb else X[n]
                place(layers[r], want)
        minx = min(X[n] - nodes[n]["lw"] for n in X)
        maxx = max(X[n] + nodes[n]["rw"] for n in X)
        W = max(980, maxx - minx + 40)
        off = (W - (maxx - minx)) / 2 - minx
        for n in X:
            X[n] += off
        # 縦の位置: 層の帯の高さと、層の間の横線の段
        band_h = [max([nodes[n]["h"] for n in L] + [2]) for L in layers]
        segs: list[list[tuple[float, float, int]]] = [[] for _ in range(R)]   # 層 r と r+1 の間の横線

        def port(n: str, other: str, bottom: bool) -> float:
            nd = nodes[n]
            if nd["kind"] in ("slot", "dummy", "start", "end"):
                return X[n]
            sib = succ.get(n, []) if bottom else pred.get(n, [])
            sib = sorted(sib, key=lambda x: X[x])
            k_, cnt = sib.index(other), len(sib)
            span = nd["w"] * (0.5 if nd["kind"] == "dec" else 0.7)
            return X[n] - span / 2 + span * (k_ + 1) / (cnt + 1) if cnt > 1 else X[n]

        pts_of: list[list[tuple[float, float, str]]] = []
        for ch in chains:
            seq = []
            for a, b in zip(ch, ch[1:]):
                xa, xb = port(a, b, True), port(b, a, False)
                seq.append((a, b, xa, xb))
                if abs(xa - xb) > 0.5:
                    segs[rank[a]].append((min(xa, xb), max(xa, xb), len(pts_of)))
            pts_of.append(seq)
        lv: dict[tuple[int, int], int] = {}
        gap_h = []
        for r in range(R):
            levels: list[list[tuple[float, float]]] = []
            for lo_, hi_, k in sorted(segs[r]):
                for li, occ in enumerate(levels):
                    if all(hi_ < a_ - 6 or lo_ > b_ + 6 for a_, b_ in occ):
                        occ.append((lo_, hi_))
                        lv[(r, k)] = li
                        break
                else:
                    levels.append([(lo_, hi_)])
                    lv[(r, k)] = len(levels) - 1
            gap_h.append(max(14, 10 + len(levels) * 7))
        TOP = 34
        band_y = []
        y = TOP
        for r in range(R):
            band_y.append(y)
            y += band_h[r] + (gap_h[r] if r < R - 1 else 0)
        H = y + 16

        def ny(n: str) -> tuple[float, float]:   # 節点の上端と下端
            r = rank[n]
            if nodes[n]["kind"] in ("slot", "dummy"):
                return band_y[r], band_y[r] + band_h[r]
            h_ = nodes[n].get("bh", nodes[n]["h"])   # 状態は箱の高さ（輪の札の分は含めない）
            t = band_y[r] + (band_h[r] - h_) / 2
            return t, t + h_

        def dec_y(n: str, px: float, bottom: bool) -> float:
            t, b = ny(n)
            cy, hh, hw = (t + b) / 2, (b - t) / 2, nodes[n]["w"] / 2
            d = hh * (1 - min(1.0, abs(px - X[n]) / hw))
            return cy + d if bottom else cy - d

        f.text(0, 4, f"状態の遷移 {nid(label_of(bp, 'name'), bp.get('id'))}"
               + (f"（対象: {m['stt'].get('of')}）" if norm(m['stt'].get('of')) and norm(m['stt'].get('of')) != norm(label_of(bp, 'name')) else ""),
               size=14, weight=700)
        # 線（箱より先に描く）
        for k, (e, seq) in enumerate(zip(edges, pts_of)):
            pts: list[tuple[float, float]] = []
            for a, b, xa, xb in seq:
                ra = rank[a]
                ta, ba = ny(a)
                tb, _ = ny(b)
                ya = dec_y(a, xa, True) if nodes[a]["kind"] == "dec" else ba
                yb = dec_y(b, xb, False) if nodes[b]["kind"] == "dec" else tb
                if nodes[a]["kind"] == "start":
                    ya = ba
                if not pts:
                    pts.append((xa, ya))
                gy = band_y[ra] + band_h[ra]
                if abs(xa - xb) > 0.5:
                    yl = gy + 7 + lv[(ra, k)] * 7
                    pts += [(xa, yl), (xb, yl)]
                pts.append((xb, yb))
            if e["back"]:
                pts = pts[::-1]
            col = WARN if e["tbd"] else M
            f.arrow(pts, color=col, marker="aW" if e["tbd"] else "a", dash=e["back"], sw=1.4)
        # 節点
        for n, nd in nodes.items():
            if n not in X:
                continue
            t, b = ny(n)
            x = X[n]
            if nd["kind"] == "start":
                f.add(f'<circle cx="{x:.1f}" cy="{(t + b) / 2:.1f}" r="9" fill="{T}"/>')
                f.text(x + 14, (t + b) / 2 - 7, "開始", size=9.5, fill=M)
            elif nd["kind"] == "end":
                cy = (t + b) / 2
                f.add(f'<circle cx="{x:.1f}" cy="{cy:.1f}" r="10" fill="{BG}" stroke="{T}" stroke-width="1.6"/>'
                      f'<circle cx="{x:.1f}" cy="{cy:.1f}" r="5.5" fill="{T}"/>')
                f.text(x + 15, cy - 7, "終了", size=9.5, fill=M)
            elif nd["kind"] == "state":
                bh, bt = nd["bh"], t
                f.box(x - nd["w"] / 2, bt, nd["w"], bh, nd["text"], size=10.5, weight=600, fill=BG2,
                      tbd=is_tbd(nd["text"]), shadow=True)
                if nd.get("loops"):
                    rx_ = x + nd["w"] / 2
                    e0 = nd["loops"][0]
                    col = WARN if any(e["tbd"] for e in nd["loops"]) else M
                    f.arrow([(rx_, bt + bh * 0.3), (rx_ + 22, bt + bh * 0.3 - 6), (rx_ + 22, bt + bh * 0.7 + 6),
                             (rx_ + 1, bt + bh * 0.7)], color=col, marker="aW" if col == WARN else "a")
                    yy = (t + b) / 2 - sum(text_h(s_, SLOTW, sz) + 1 for s_, sz, _, _ in nd["loop_lines"]) / 2
                    f.add(f"<g><title>{esc(norm(e0['rows'][0].get('trigger')))}</title>")
                    for s_, sz, wt, colr in nd["loop_lines"]:
                        yy += f.text(rx_ + 30, yy, s_, size=sz, weight=wt, fill=colr, width=SLOTW) + 1
                    f.add("</g>")
            elif nd["kind"] == "dec":
                f.box(x - nd["w"] / 2, t, nd["w"], nd["h"], nd["text"], size=10, weight=600, fill=BG2, stroke=T,
                      shadow=False, shape="decision", lpad=nd["w"] * 0.22, rpad=nd["w"] * 0.22)
            elif nd["kind"] == "slot" and nd["lines"]:
                e = edges[nd["edge"]]
                rows = e["rows"]
                tip = " / ".join(f"{norm(t_.get('from'))} → {norm(t_.get('to'))}: {norm(t_.get('trigger'))}"
                                 + (f"（{norm(t_['by'])}）" if norm(t_.get("by")) else "") + (f" 問合せ {keep_ids(t_.get('inquiry'))}"
                                                              if t_.get("inquiry") else "") for t_ in rows)
                f.add(f"<g><title>{esc(tip)}</title>")
                yy = t + 2
                for s, sz, wt, colr in nd["lines"]:
                    yy += f.text(x + 8, yy, s, size=sz, weight=wt, fill=colr, width=SLOTW) + 1
                f.add("</g>")
        lg = [("box", "状態"), ("dec", "判断（出口に条件）"), ("line", "遷移（札は 条件・きっかけ・担当）"),
              ("dashline", "戻る遷移（破線）"), ("bullet", "開始"), ("bullseye", "終了")]
        if any(e["tbd"] for e in edges):
            lg.append(("tbd", "担当が未定（TBD）"))
        H += f.legend(0, H, lg, width=W)
        ndec = sum(1 for n in nodes.values() if n["kind"] == "dec")
        notes = [f"{nid(label_of(bp, 'name'), bp.get('id'))}の状態 {len(order)}・遷移 {len(m['trs'])}"
                 + (f"・判断 {ndec}" if ndec else "") + "。上から下へ進む。札にマウスを載せると、遷移ごとの問合せを出す"]
        if m["nocond"]:
            notes.append("行き先が分かれる所に条件の記載が無い（" + "・".join(m["nocond"])
                         + " から行き先が分かれ、きっかけに条件らしい言葉がある）。判断のひし形は推さずに、矢印のまま出した")
        if not ndec and any(e["when"] for e in edges):
            notes.append("判断の問いの記載が無いので、ひし形にせず矢印の札に条件を出した")
        if m["skipped"]:
            notes.append("図に出していない遷移: " + "。".join(m["skipped"]))
        if m["stt"].get("note"):
            notes.append(f"原本の注記: {m['stt'].get('note')}")
        out.append(f.wrap(W, H, f"{nid(label_of(bp, 'name'), bp.get('id'))}の状態の遷移。状態は "
                          + "、".join(order) + f"。遷移は {len(m['trs'])} 本"
                          + (f"、判断は {ndec} 個" if ndec else "") + "。"
                          + (f"終わりの状態は {'・'.join(m['finals'])}。" if m["finals"] else ""),
                          purpose=purpose, detail=detail, notes=notes, fig_id=f"fig-states-{bp.get('id')}"))
    return "".join(out)


# ════════════════════════════════════════════════════════════
# 2. アーキテクチャ全体図
# ════════════════════════════════════════════════════════════
ZONES = [  # (キー, 層の名前に含まれる語, 見出し)
    ("entry", ("入り口", "利用者", "画面", "UI"), "利用者の入り口"),
    ("ext", ("外部",), "外部 IF（連携の口）"),
    ("auth", ("認証", "認可"), "認証"),
    ("batch", ("バッチ", "ジョブ"), "バッチ"),
    ("monitor", ("監視", "ログ"), "ログ・監視"),
    ("backup", ("バックアップ",), "バックアップ"),
    ("store", ("保管", "ファイル", "ストレージ"), "保管用のデータ"),
    ("db", ("DB", "データベース"), "DB"),
    ("app", ("アプリ", "API", "サービス"), "アプリ"),
]
ZONE_KIND = {"entry": "screen", "app": "app", "ext": "api", "auth": "auth", "db": "db", "batch": "batch",
             "store": "storage", "backup": "storage", "monitor": "monitor"}


def zone_of(layer: Any) -> str:
    s = str(layer or "")
    for key, words, _ in ZONES:
        if any(w in s for w in words):
            return key
    return "cross"


def ar_kind(ar: dict) -> tuple[str, bool]:
    """AR の形の種類（shapes.yaml の語彙）。kind があればそれ、無ければ区画と文から推す。返り値は (kind, 推したか)。"""
    k = norm(ar.get("kind"))
    if k in SHAPE_KINDS:
        return k, False
    z = zone_of(ar.get("layer"))
    txt = f"{ar.get('layer', '')} {ar.get('choice', '')} {ar.get('name', '')}"
    if re.search(r"キュー|queue|SQS", txt, re.I):
        return "queue", True
    if z == "app" and re.search(r"\bAPI\b", txt) and not re.search(r"画面", str(ar.get("layer", ""))):
        return "api", True
    if z == "cross" and re.search(r"ネットワーク|通信|VPN|回線", txt):
        return "network", True
    if z == "cross" and re.search(r"セキュリティ|認証", txt):
        return "auth", True
    if z == "cross" and re.search(r"運用|監視", txt):
        return "monitor", True
    return ZONE_KIND.get(z, "app"), True


def _ar_fill(kind: str) -> tuple[str, str]:
    if kind == "external":
        return EXTF, INFO
    return (SYSF, AC) if kind in ("app", "api", "batch", "screen") else (BG2, AC)


def fig_architecture(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    ars = [a for a in _items(data.get("architecture")) if not str(a.get("id", "")).startswith("ADR-")]   # 設計の原本は方式の決定（ADR）も items に持つ
    if not ars:
        return missing("アーキテクチャ全体図", "architecture.yaml に items（AR）が無い")
    f = Fig("arch", doc_id)
    zones: dict[str, list[dict]] = {}
    for ar in ars:
        zones.setdefault(zone_of(ar.get("layer")), []).append(ar)
    W = 980
    CX0, CX1 = 150, 800                      # クラウドの枠
    cols = [(165, 196), (377, 196), (589, 196)]
    grid = {"entry": (0, 0), "app": (1, 0), "ext": (2, 0), "auth": (0, 1), "db": (1, 1), "batch": (2, 1),
            "store": (1, 2), "backup": (2, 2)}
    MAXN = 4
    stack_items = _items(data.get("tech-stack"))
    stack_txt: dict[str, str] = {}
    for st in stack_items:
        for i in _ids_in(st.get("ar"), st.get("source"), st.get("related")):
            stack_txt[i] = stack_txt.get(i, "") + " " + " ".join(str(st.get(k, "")) for k in ("name", "choice", "product"))
    guessed = [a.get("id") for a in ars if ar_kind(a)[1]]

    def techs_of(ar: dict) -> list[dict]:
        return find_tech(ar.get("name"), ar.get("choice"), stack_txt.get(str(ar.get("id")), ""))

    def ar_label(ar: dict) -> str:
        return nid(label_of(ar, "name", "choice"), ar.get("id"))

    def ar_need(ar: dict, w: float) -> float:
        k = ar_kind(ar)[0]
        il, it, ir, ib = shape_inset(k)
        lp = 26 if techs_of(ar) else 0
        return max(box_need(ar_label(ar), w, size=10, lpad=il + lp, rpad=ir) + it + ib, 50 if lp else 40)

    def zone_h(key: str) -> float:
        items = zones.get(key, [])
        h = 30 + sum(ar_need(a, cols[0][1] - 16) + 10 for a in items[:MAXN])
        if len(items) > MAXN:
            h += 34
        return max(h, 60) + 4

    rows_h = [max(zone_h(k) for k, (c, r) in grid.items() if r == ri) for ri in range(3)]
    y0 = 64
    row_y = [y0, y0 + rows_h[0] + 26, y0 + rows_h[0] + rows_h[1] + 52]
    zrect: dict[str, tuple[float, float, float, float]] = {}
    mons = zones.get("monitor", [])
    mon_rows = [mons[i:i + 3] for i in range(0, len(mons), 3)]
    mon_rh = [max(ar_need(a, 195) for a in r) for r in mon_rows]
    mon_y = row_y[2] + rows_h[2] + 22
    mon_h = (30 + sum(h + 8 for h in mon_rh) + 4) if mons else 40
    cloud_bottom = mon_y + mon_h + 14
    f.text(0, 4, "アーキテクチャ全体図", size=14, weight=700)
    base = [a for a in ars if zone_of(a.get("layer")) == "cross" and re.search(r"基盤|全体", str(a.get("layer")))]
    f.add(rect(CX0, 34, CX1 - CX0, cloud_bottom - 34, fill=f"color-mix(in srgb,{AC} 4%,{BG})", stroke=AC, sw=1.6, rx=14))
    tech_use: dict[str, tuple[dict, list[tuple[str, bool]]]] = {}
    all_text = " ".join(str(a.get("choice", "")) + " " + str(a.get("name", "")) for a in ars)
    decided = " ".join(str(a.get("choice", "")) for a in ars if not str(a.get("choice", "")).startswith("TBD"))
    decided += " " + " ".join(str(st.get("name", "")) + " " + str(st.get("choice", "")) for st in stack_items
                              if str(st.get("status", "")) == "確定")
    is_aws = any(ic.get("source") == "aws" for ic in find_tech(decided))
    base_txt = ("AWS クラウド" if is_aws else "クラウド") + ("（置き場所は下の「区画をまたぐ決め事」: " + "・".join(f"{a.get('id')}" for a in base) + "）" if base else "")
    gx = CX0 + 14
    if is_aws and icons().get("groups", {}).get("aws_cloud"):
        f.add(icon_svg({"name": "AWS Cloud", "file": icons()["groups"]["aws_cloud"], "source": "aws"}, CX0 + 10, 36, 22))
        gx += 26
    f.text(gx, 40, base_txt, size=11, weight=700, fill=AC)
    ar_pos: dict[str, tuple[float, float, float, float]] = {}

    def draw_ar(ar: dict, x: float, y: float, w: float, h: float) -> None:
        k, _ = ar_kind(ar)
        tb = str(ar.get("choice", "")).startswith("TBD")
        techs = techs_of(ar)
        for ic in techs:
            tech_use.setdefault(ic["name"], (ic, []))[1].append((str(ar.get("id")), tb))
        lp = 26 if techs else 0
        fill, stroke = _ar_fill(k)
        f.box(x, y, w, h, ar_label(ar), size=10, weight=500, tbd=tb, lpad=lp, shape=k, fill=fill, stroke=stroke,
              href=f"#id-{ar.get('id')}", shadow=False, title=full_of(ar, "choice") if norm(ar.get("label")) else None)
        il, it, ir, ib = shape_inset(k)
        f.add(shape_mark(k, x, y, w, h))
        if ar_kind(ar)[1]:   # 形を推した箱は小さな札（ID にはくっつけない）
            f.add(tag(x + 4 + text_w("推定", 8.5) + 10, y - 11, "推定", color=M, size=8.5))
        for j, ic in enumerate(techs[:2]):
            f.add(icon_svg(ic, x + il + 4, y + it + 4 + j * 21, 19, dim=tb))
        if len(techs) > 2:
            f.add(f'<text x="{x + il + 13:.1f}" y="{y + it + 54:.1f}" font-size="8" text-anchor="middle" fill="{M}">+{len(techs) - 2}</text>')
        ar_pos[str(ar.get("id"))] = (x, y, w, h)

    for key, (c, r) in grid.items():
        x, w = cols[c]
        y = row_y[r]
        h = rows_h[r]
        items = zones.get(key, [])
        zrect[key] = (x, y, w, h)
        title = next(t for k, _, t in ZONES if k == key)
        f.add(rect(x, y, w, h, fill=BG, stroke=BD, rx=8, dash=not items))
        f.text(x + 10, y + 7, f"{title}" + (f"（{len(items)}）" if items else "（AR なし）"), size=11, weight=700,
               fill=T if items else M)
        by = y + 30
        for ar in items[:MAXN]:
            bh = ar_need(ar, w - 16)
            draw_ar(ar, x + 8, by, w - 16, bh)
            by += bh + 10
        if len(items) > MAXN:
            rest = items[MAXN:]
            f.text(x + w / 2, by + 2, f"他 {len(rest)} 件（{'・'.join(a.get('id') for a in rest)}）", size=10,
                   fill=M, width=w - 16, anchor="middle")
            f.omitted.append(f"{title}の {len(rest)} 件")
    f.add(rect(165, mon_y, 620, mon_h, fill=BG, stroke=BD, rx=8, dash=not mons))
    f.text(175, mon_y + 7, "ログ・監視（全部の区画を見る）" + (f"（{len(mons)}）" if mons else "（AR なし）"),
           size=11, weight=700)
    yy = mon_y + 28
    for row, rh in zip(mon_rows, mon_rh):
        for i, ar in enumerate(row):
            draw_ar(ar, 175 + i * 203, yy, 195, rh)
        yy += rh + 8

    def edge(a: str, b: str, *, both=False):
        if not zones.get(a) or not zones.get(b):
            return
        ax, ay, aw, ah = zrect[a]
        bx, byy, bw, bh = zrect[b]
        if abs(ay - byy) < 1:
            p = [(ax + aw, ay + 22), (bx - 1, byy + 22)] if ax < bx else [(ax, ay + 22), (bx + bw + 1, byy + 22)]
        elif abs(ax - bx) < 1:
            p = [(ax + aw / 2, ay + ah), (bx + bw / 2, byy - 1)] if ay < byy else [(ax + aw / 2, ay), (bx + bw / 2, byy + bh + 1)]
        else:
            xm = (ax + aw + bx) / 2 if bx > ax else (bx + bw + ax) / 2
            p = [(ax + (aw if bx > ax else 0), ay + ah - 18), (xm, ay + ah - 18), (xm, byy + 22),
                 (bx - 1 if bx > ax else bx + bw + 1, byy + 22)]
        f.arrow(p, both=both)
    edge("entry", "app")
    edge("app", "ext", both=True)
    edge("app", "db", both=True)
    edge("app", "auth")
    edge("batch", "db", both=True)
    edge("db", "backup")
    edge("db", "store")
    for ar in zones.get("entry", [])[:MAXN]:
        x, y, w, h = ar_pos[str(ar.get("id"))]
        cy = y + h / 2
        f.add(glyph("user", 48, cy - 14, 22, M))
        f.text(59, cy + 10, "利用者", size=9, fill=M, anchor="middle")
        f.arrow([(76, cy), (x - 2, cy)])
    # 外部のシステム（枠の外）。連携の FN は箱の中に 1 行ずつ書き、矢印をその行に当てる
    exs = externals(data)
    ey = 64
    EX, EW = 826, 154
    if zones.get("ext"):
        zx, zy, zw, zh = zrect["ext"]
        for name, ex in exs.items():
            fns = ex["fns"]
            tw = EW - 30
            hn = text_h(name, tw, 11)
            meth = "方式: " + ("・".join(_ar_short(a) for a in ex["ars"]) or "AR なし")
            hm = text_h(meth, tw, 9)
            fh = [text_h(nid(fn['what'], fn['id']), tw, 9) + 6 for fn in fns]
            h = 12 + hn + 4 + hm + 8 + sum(fh) + 6
            tb = any(str(a.get("choice", "")).startswith("TBD") for a in ex["ars"])
            f.add(shape_svg("external", EX, ey, EW, h, fill=EXTF, stroke=WARN if tb else INFO, dash=tb))
            if tb:
                f.add(tag(EX + EW - 4, ey - 12, "TBD"))
            f.text(EX + 13, ey + 8, name, size=11, weight=700, width=tw)
            f.text(EX + 13, ey + 12 + hn, meth, size=9, fill=M, width=tw)
            yy = ey + 12 + hn + 4 + hm + 8
            for fn, hh in zip(fns, fh):
                pts = [(zx + zw + 1, yy + 6), (EX - 1, yy + 6)]
                if fn["dir"] == "in":
                    pts = pts[::-1]
                f.arrow(pts, color=INFO, marker="aI", both=fn["dir"] == "both", dash=fn["tbd"])
                f.text(EX + 13, yy, nid(fn['what'], fn['id']), size=9, fill=T, width=tw)
                yy += hh
            ey += h + 16
        f.text(EX, 40, "外部のシステム", size=10, fill=M)
    cross = [a for a in zones.get("cross", [])]
    cy0 = max(cloud_bottom, ey) + 22
    f.text(0, cy0, f"区画をまたぐ決め事（{len(cross)}）", size=11, weight=700)
    yy = cy0 + 22
    for r0 in range(0, len(cross), 4):
        row = cross[r0:r0 + 4]
        rh = max(ar_need(a, 235) for a in row)
        for i, ar in enumerate(row):
            draw_ar(ar, i * 245, yy, 235, rh)
        yy += rh + 10
    for st in stack_items:
        for ic in find_tech(st.get("name"), st.get("choice")):
            tech_use.setdefault(ic["name"], (ic, []))[1].append((str(st.get("id")), str(st.get("status", "")) != "確定"))
    H = yy + 8
    if tech_use:
        f.text(0, H, f"使う技術（{len(tech_use)}。薄いアイコンは案のまま・TBD の AR・TS にだけ出てくるもの）", size=11, weight=700)
        H += 22
        items = list(tech_use.items())
        for r0 in range(0, len(items), 4):
            rh = 26
            for k, (name, (ic, uses)) in enumerate(items[r0:r0 + 4]):
                tx = k * 245
                dim = all(t for _, t in uses)
                f.add(icon_svg(ic, tx, H, 22, dim=dim))
                hh = f.text(tx + 28, H + 4, f"{name}（{'・'.join(dict.fromkeys(i for i, _ in uses))}）", size=10, width=210)
                rh = max(rh, hh + 8)
            H += rh + 4
        H += 2
    used_k = list(dict.fromkeys(ar_kind(a)[0] for a in ars))
    H += f.legend(0, H, [(f"shape:{k}", shape_name(k)) for k in used_k]
                  + [("tbd", "TBD（案のまま）"), ("shape:external", "外部のシステム"), ("dline", "連携（FN）")], width=W) + 6
    notes = ["区画の並びと区画の間の矢印は、汎用の参照構成（入り口 → アプリ → DB 等）。AR が無い区画には線を引かない。"
             "外部との矢印は外部 IF の機能（FN）の向きから引いた"]
    if guessed:
        notes.append(f"「推定」の札の箱（{len(guessed)} 個）は、形の種類を区画の名前と文から推した（AR に種類を書くとそれを使う）")
    unk = unknown_tech(all_text, *[" ".join(str(st.get(k, "")) for k in ("name", "choice", "product")) for st in stack_items])
    if unk:
        notes.append("アイコンの対応が無い技術らしい語（アイコンの対応表に足すと描ける）: " + "・".join(unk))
    if not tech_use:
        notes.append("AR・tech-stack の文に、アイコンのある技術の名前が出てこない（汎用の形で描いた）")
    label = (f"アーキテクチャ全体図。クラウドの枠の中に、利用者の入り口・アプリ・外部 IF・認証・DB・バッチ・保管・バックアップの区画と、"
             f"ログ・監視の帯がある。AR は {len(ars)} 件、うち TBD は "
             f"{sum(1 for a in ars if str(a.get('choice', '')).startswith('TBD'))} 件。外部のシステムは {len(exs)} 個。")
    return f.wrap(W, H, label, purpose=purpose, detail=detail, notes=notes, fig_id="fig-architecture")


# ════════════════════════════════════════════════════════════
# 3. 体制図・ステークホルダーの関係図・影響力 × 関心の地図
# ════════════════════════════════════════════════════════════
def side_of(sh: dict) -> str:
    """人の側。side が無ければ 0.9.0 の前と同じく部署と役割から推す（業務フローのレーン・関係図の色・画面の地図・
    エスカレーション・会議体一覧）。推さないのは体制図だけ（fig_org と render_slides の体制図は org_layout.side_of）。"""
    return _org.side_or_guess(sh)


def _chips(f: Fig, x0: float, y0: float, width: float, ids: list[str], shs: dict, size: float = 9.5) -> float:
    """SH の札を並べる（幅を超えたら次の行。切らない）。使った高さを返す。"""
    cx, cy = x0, y0
    for a in ids:
        sh = shs.get(a)
        lab = a if not sh else nid(_role_short(sh, a), a)
        tw = min(text_w(lab, size) * 1.06 + 20, width)
        lines = wrap(lab, tw - 16, size)[0]
        hh = len(lines) * size * 1.3 + 6
        if cx > x0 and cx + tw > x0 + width:
            cx, cy = x0, cy + 24
        tint = {"開発側": AC, "発注元の取引先": INFO, "関係する外部": M}.get(side_of(sh) if sh else "", BD2)
        f.add(f'<a href="#id-{esc(a)}">' + rect(cx, cy, tw, hh, fill=BG, stroke=tint, rx=9) + "</a>")
        f.text(cx + tw / 2, cy + 3, lab, size=size, anchor="middle", width=tw - 16)
        cx += tw + 5
        if hh > 22:
            cy += hh - 18
    return cy - y0 + 24


def _ar_short(a: dict) -> str:
    """AR を札で示すときの文字。label があれば「名前（ID）」、無ければ「アーキテクチャの決め事（ID）」（全文は長いので図には出さない）。"""
    return nid(norm(a.get("label")) or "アーキテクチャの決め事", a.get("id"))


def _org_svg_parts(kind: str, v, w: float) -> list[tuple[str, str]]:
    """箱の行を「・」の切れ目で詰める（呼び名や組の名前を語の途中で折らない）。名前はそのまま。"""
    words = v if kind == "members" else v.split("・") if kind == "title" else [v]
    size = 11 if kind in ("name", "title") else 9.5
    out, cur = [], ""
    for i, m in enumerate(words):
        cand = f"{cur}・{m}" if cur else m
        if cur and _tw(cand, size) > w - 12:
            out.append((kind, cur + ("・" if kind == "title" else "")))
            cur = m
        else:
            cur = cand
    return out + [(kind, cur)]


def _org_svg_box(f: Fig, side: str, lines: list[tuple], x: float, y: float, w: float, h: float, *, strong: bool, box: dict) -> None:
    """体制図の 1 つの箱（名前と組の名前は太字の主、ほかは小さく灰色）。1 人の箱に短い呼び名があれば、全文の役割は title に置く。"""
    p, tbd = (box["people"] or [{}])[0], box["tbd"]   # まとめた箱は人を持たない
    for kind, v in lines:
        if kind in ("name", "title"):
            f.note_long(v, w - 12, 11, p.get("id"))
    col = WARN if tbd else AC if strong else BD
    href = f"#id-{p['id']}" if p.get("id") else ""
    f.add(f'<g class="org-box" data-side="{esc(side)}">' + (f'<a href="{esc(href)}">' if href else ""))
    if len(box["people"]) == 1 and norm(p.get("label")) and norm(p.get("role")) != norm(p.get("label")):
        f.add(f"<title>{esc(reader(p.get('role')))}</title>")
    f.add(rect(x, y, w, h, fill=BG2, stroke=col, dash=tbd, sw=1.8 if strong else 1.3))
    cy = y + (h - _org_svg_h(lines, w) + 12) / 2
    for kind, txt in (p_ for kind, v in lines for p_ in _org_svg_parts(kind, v, w)):
        main = kind in ("name", "title")
        cy += f.text(x + w / 2, cy, txt, size=11 if main else 9.5, weight=600 if main else 400, fill=T if main else M,
                     width=w - 12, anchor="middle", link=False)
    if href:
        f.add("</a>")
    if tbd:
        f.add(tag(x + w - 4, y - 12, "TBD"))
    f.add("</g>")


def _org_svg_h(lines: list[tuple], w: float) -> float:
    return sum(text_h(txt, w - 12, 11 if kind in ("name", "title") else 9.5)
               for k, v in lines for kind, txt in _org_svg_parts(k, v, w)) + 12


def _org_line(f: Fig, x1: float, y1: float, x2: float, y2: float) -> None:
    f.add(f'<path class="org-line" d="M{x1:.1f},{y1:.1f} L{x2:.1f},{y2:.1f}" fill="none" stroke="{T}" stroke-width="1.3"/>')


def _org_svg_chart(f: Fig, chart: dict, shs: list[dict], W: float) -> float:
    """1 枚の組織図（スライドと同じ形: 左右の枠に 決める人 → 窓口・PM → 担当の組を線でつなぎ、社外の枠は右）。使った下端を返す。"""
    import kickoff
    right = [(name, boxes, False) for name, boxes in chart["ext"]]
    unsided = [s for s in shs if _org.side_of(s) == _org.UNSIDED]   # 所属（side）の無い人は推さずに右の帯の最後に置く（独立レビュー T2）
    if unsided:
        right.append((_org.UNSIDED, [{"id": f"u{s.get('id')}", "title": _org.role_of(s), "people": [s],
                                      "level": 2, "tbd": False, "same_as": None} for s in unsided], True))
    sides = chart["sides"]
    n = max(len(sides), 1)
    ext_w, sep = (190.0, 20.0) if right else (0.0, 0.0)
    gap = 76.0 if right else 100.0
    col_w = (W - ext_w - sep - gap * (n - 1)) / n
    top, head, lv_gap = 36.0, 36.0, 32.0

    def count(boxes: list) -> int:
        """枠の見出しの人数は、枠の中の箱の人数（2 つの箱にいる人は 1 度だけ数える）。"""
        return _org.heads(list({str(p.get("id")): p for b in boxes for p in [*b["people"], *b.get("folded", [])]}.values()))

    def min_w(boxes: list) -> float:
        """箱の幅の下限: 人の名前と組の名前の文節が途中で折れない幅。"""
        words = [v for b in boxes for kind, v in _org.org_box_text(b) if kind == "name"]
        words += [u.strip() for b in boxes for kind, v in _org.org_box_text(b) if kind == "title" for u in _lb.raw_units(v)]
        return max([80.0] + [_tw(w, 11) + 18 for w in words])

    fit = lambda row: max(1, int((col_w - 20 + 10) // (min_w(row) + 10)))   # 1 行に並ぶ箱の数
    upper = {(k, lv): fit(row) for k, (_, levels) in enumerate(sides) for lv, row in enumerate(levels[:2]) if row and len(row) > fit(row)}
    if upper:   # 上の 2 段は 1 行に保つ（折ると、上下の線が下の行の箱の字を横切る）。並ばない箱は「ほか N 人」にまとめる
        chart = _org.org_fold(chart, upper=upper, where="下の表")
        sides = chart["sides"]

    plan, need = {}, [44.0, 44.0, 60.0]
    for k, (side, levels) in enumerate(sides):
        for lv, row in enumerate(levels):
            if not row:
                continue
            per = min(len(row), fit(row))
            bw = min((col_w - 20 - 10 * (per - 1)) / per, max(210.0, min_w(row)) if lv < 2 or per == 1 else col_w)
            rows = [row[i:i + per] for i in range(0, len(row), per)]
            texts = [[_org.org_box_text(b) for b in r] for r in rows]
            hs = [max(_org_svg_h(t, bw) for t in ts) for ts in texts]
            plan[(k, lv)] = (rows, texts, hs, bw)
            need[lv] = max(need[lv], sum(hs) + 10 * (len(rows) - 1) + (12 if len(rows) > 1 else 0))
    used = [any(levels[lv] for _, levels in sides) for lv in range(3)]
    tops, cur = [], top + head
    for lv in range(3):
        tops.append(cur)
        if used[lv]:
            cur += need[lv] + lv_gap
    frame_h = cur - lv_gap + 14 - top if any(used) else 0

    def side_lines(b: dict, un: bool) -> list[tuple]:
        if un and not kickoff.has_name(b["people"][0]) and not isinstance(b["people"][0].get("count"), int):
            return [("title", b["title"]), ("sub", "・".join(v for v in ("名前は未確認", _org.dept_of(b["people"][0])) if v))]
        return _org.org_box_text(b)

    right_hs = [[_org_svg_h(side_lines(b, un), ext_w - 20) for b in bs] for _, bs, un in right]
    needs = [36 + sum(hs) + 6 * (len(hs) - 1) for hs in right_hs]
    frame_h = max(frame_h, sum(needs) + 12 * max(len(right) - 1, 0))

    def frame(name: str, x: float, y: float, w: float, h: float, title: str) -> None:
        tint = {"開発側": AC, "発注元の取引先": INFO, "関係する外部": M}.get(name, T)
        f.add(rect(x, y, w, h, fill=f"color-mix(in srgb,{tint} 5%,{BG})", stroke=BD, rx=10))
        f.text(x + 10, y + 7, title, size=11.5, weight=700, fill=tint)

    pos: dict[str, tuple] = {}
    for k, (side, levels) in enumerate(sides):
        x0 = k * (col_w + gap)
        frame(side, x0, top, col_w, frame_h, f"{side}（{count([b for row in levels for b in row])}）")
        prev, below = [], set()
        for lv, row in enumerate(levels):
            if not row:
                continue
            rows, texts, hs, bw = plan[(k, lv)]
            grp = len(rows) > 1
            yy = tops[lv] + (6 if grp else 0)
            placed = []
            if grp:
                f.add(rect(x0 + 6, tops[lv], col_w - 12, need[lv], fill="none", stroke=BD, rx=8))
                placed.append((f"grp{k}_{lv}", x0 + col_w / 2, tops[lv], need[lv]))
            for r, ts, hh in zip(rows, texts, hs):
                hh = hh if grp else need[lv]   # 同じ段の箱は左右で高さをそろえる
                bx = x0 + (col_w - (bw * len(r) + 10 * (len(r) - 1))) / 2
                for b, lines in zip(r, ts):
                    _org_svg_box(f, side, lines, bx, yy, bw, hh, strong=lv == 0, box=b)
                    pos[b["id"]] = (bx, yy, bw, hh)
                    if not grp:
                        placed.append((b["id"], bx + bw / 2, yy, hh))
                    bx += bw + 10
                yy += hh + 10
            ids = [b["id"] for b in row]
            if prev:
                main = next((i for i in prev if i in chart["pm"]), prev[0])
                for up in [main] + [i for i in prev if i != main and i not in below]:   # 上から線の来ない箱も下の段へつなぐ
                    px, py, pw, ph = pos[up]
                    px, pb = px + pw / 2, py + ph
                    bus = tops[lv] - lv_gap / 2
                    _org_line(f, px, pb, px, bus)
                    xs = [px] + [c[1] for c in placed]
                    _org_line(f, min(xs), bus, max(xs), bus)
                    for _, cx, cy, _h in placed:
                        _org_line(f, cx, bus, cx, cy)
                below = set(ids)
            prev = ids
    if right:
        x0 = W - ext_w
        y = top
        avail = frame_h - 12 * (len(right) - 1)
        if max(needs) <= avail / len(right):   # どの枠も入るなら同じ高さ。そうでなければ人数の多い枠に高さを回す
            heights = [avail / len(right)] * len(right)
        else:
            heights = [n_ + max(avail - sum(needs), 0) / len(right) for n_ in needs]
        for (name, boxes, un), fh, hs in zip(right, heights, right_hs):
            frame(name, x0, y, ext_w, fh, f"{name}（{len(boxes) if un else count(boxes)}）")
            by = y + 28 + max((fh - 36 - sum(hs) - 6 * (len(boxes) - 1)) / 2, 0)
            for b, hh in zip(boxes, hs):
                _org_svg_box(f, name, side_lines(b, un), x0 + 10, by, ext_w - 20, hh, strong=False, box=b)
                by += hh + 6
            y += fh + 12

    def link(a: str, b: str, label: str) -> None:
        if a not in pos or b not in pos:
            return
        ax, ay, aw, ah = pos[a]
        bx, _, _, _ = pos[b]
        yy = ay + ah / 2
        f.arrow([(ax + aw, yy), (bx, yy)], color=AC, marker="aA", both=True)
        f.text(col_w + gap / 2, yy - 16, label, size=10, fill=M, anchor="middle")

    mids = chart["mids"]
    if len(sides) >= 2 and sides[0][0] in mids and sides[1][0] in mids:
        link(mids[sides[0][0]][0], mids[sides[1][0]][0], "問合せ・回答")
    if chart["boss"] and [s for s, _ in sides][:2] == list(_org.INNER_SIDES):
        link(*chart["boss_ids"], chart["boss"])
    return top + max(frame_h, 0)


def _org_svg_rows(f: Fig, chart: dict, y: float, W: float) -> float:
    """組ごとの名前と部署（箱に出さない細目）。使った下端を返す。"""
    rows = _org.org_detail_rows(chart)
    if not rows:
        return y
    f.text(0, y, f"組ごとの名前と部署（{len(rows)}）", size=11.5, weight=700)
    y += 22
    cols = [(10, 110), (130, 230), (370, 120), (500, 230), (740, W - 750)]
    for v, (x, w) in zip(("側", "組", "名前か人数", "部署", "役割"), cols):
        f.text(x, y, v, size=10, weight=700, fill=M)
    y += 18
    for r in rows:
        hh = max(text_h(v, w, 10) for v, (_, w) in zip(r, cols)) + 10
        f.add(rect(0, y, W, hh, fill="none", stroke=BD, rx=4))
        for v, (x, w) in zip(r, cols):
            f.text(x, y + 5, v, size=10, width=w)
        y += hh + 4
    return y + 10


def fig_org(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    st = data.get("stakeholders")
    shs = _items(st)
    if not shs:
        return missing("体制図", "ステークホルダーの一覧が無い")
    idx = _sh_index(data)
    f = Fig("org", doc_id)
    W = 980
    f.text(0, 4, "体制図（ステークホルダーと会議体）", size=14, weight=700)
    chart = _org.org_chart(shs, (data.get("plan") or {}).get("team"), _as_list((st or {}).get("meetings")))
    ybot = _org_svg_chart(f, chart, shs, W)
    for side, ps in chart["others"].items():
        ybot += 8
        ybot += f.text(0, ybot, f"このほかの{side}の利用者: " + "・".join(_org.role_of(p) for p in ps), size=10, fill=M, width=W)
    outside = sum(len(ps) for side, ps in chart["outside"].items() if side != _org.UNSIDED)   # 所属の無い人は右の帯の箱
    if outside:
        ybot += 8
        ybot += f.text(0, ybot, f"組に入っていない役割: {outside} つ（下の表）", size=10, fill=M, width=W)
    ybot = _org_svg_rows(f, chart, ybot + 18, W)
    y_right = ybot
    y = max(ybot, y_right) + 18
    # やり取り（communication）: 誰から → 誰へ を 1 行ずつ（線を図の上に這わせない）
    comms = [c for c in _as_list((st or {}).get("communication")) if isinstance(c, dict)]
    if comms:
        f.text(0, y, f"やり取り（{len(comms)}）— 誰から誰へ何を渡すか", size=11.5, weight=700)
        y += 22
        for c in comms:
            fr, to = _ids_in(c.get("from")), _ids_in(c.get("to"))
            other = [norm(t) for t in _as_list(c.get("to")) if not ID_RE.search(str(t))]
            what = label_of(c, "what")
            hw = text_h(what, 190, 10.5)
            f.add(rect(0, y, W, 10, fill="none", stroke="none"))
            h1 = _chips(f, 210, y + 6, 250, fr, idx)
            f.arrow([(470, y + 15), (500, y + 15)], color=AC, marker="aA", sw=1.8)
            h2 = _chips(f, 510, y + 6, W - 510, to, idx) if to else 0
            if other:
                f.text(510, y + 6 + (h2 if to else 0), "宛先: " + "・".join(other), size=9.5, fill=M,
                       width=W - 510)
                h2 += 18
            hh = max(hw + 12, h1 + 6, h2 + 6, 32)
            f.add(rect(0, y, W, hh, fill="none", stroke=BD, rx=6))
            f.text(10, y + 7, what, size=10.5, weight=700, width=190, title=full_of(c, "what", "how"))
            y += hh + 6
        y += 10
    mts = [m for m in _as_list((st or {}).get("meetings")) if isinstance(m, dict)]
    if mts:
        f.text(0, y, f"会議体（{len(mts)}）と出る人", size=11.5, weight=700)
        y += 22
        for m in mts:
            att = [str(a) for a in _as_list(m.get("attendees"))]
            nm = label_of(m, "name")
            hn = text_h(nm, 170, 10.5)
            hf = text_h(m.get("frequency"), 110, 9.5)
            f.add("<g>")
            hc = _chips(f, 300, y + 6, W - 306, att, idx)
            hh = max(hn + 14, hf + 14, hc + 8)
            f.add(rect(0, y, W, hh, fill="none", stroke=BD, rx=6))
            f.add("</g>")
            href = f"#id-{m.get('id')}" if m.get("id") else None
            if href:
                f.add(f'<a href="{esc(href)}">')
            f.text(10, y + 8, nm, size=10.5, weight=700, width=170, link=not href)
            if href:
                f.add("</a>")
            f.text(186, y + 8, norm(m.get("frequency")), size=9.5, fill=M, width=110)
            y += hh + 6
    H = y + 8
    H += f.legend(0, H, [("box", "人の名前か、組の名前と人数"), ("line", "上下の関係（決める人・窓口と PM・担当の組）"),
                         ("fill:" + AC, "やり取りの向き")], width=W)
    notes = ["区画は参画者の表の所属（side）のとおり。書かれていない人は推さずに「所属が未記入」に置いた。"
             "線は PJ 計画の体制の役割を、決める人・窓口と PM・担当の組の順につないだ。"
             "やり取りは誰から誰へを 1 行ずつ並べた（つながりの線はステークホルダーの関係図にある）"]
    return f.wrap(W, H, f"体制図。ステークホルダー {len(shs)} 人（役割）を発注元・開発側・発注元の取引先・関係する外部に分け、"
                  f"やり取り {len(comms)} 本と会議体 {len(mts)} 個を示す。", purpose=purpose, detail=detail,
                  notes=notes, fig_id="fig-org")


def fig_stakeholders(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """ステークホルダーの関係図（オーナー指摘 100、2026-12-20: 線がごちゃごちゃで分かりづらい → 体制図をベースに）。
    配置は発注元と開発側の体制図（tools/org_layout.py: 左に発注元、右に開発側。上から決める人・窓口と PM・担当）。
    社外の関係者（発注元の取引先・関係する外部）は 2 つの側の外の帯（下）に置く。
    組織の内側の上下は配置で示し、線にしない。会議は線にせず、出る人の箱に会議の番号の札を付ける（下に会議の一覧）。
    線はやり取りだけで、同じ組（誰から → 誰へ）のやり取りは 1 本にまとめ、札にやり取りの番号を並べる。
    ある側の全員へのやり取りは、その側の枠への 1 本にする。線は左右の列の間の通り道だけを縦に走る。"""
    st = data.get("stakeholders") or {}
    shs = _items(st)
    if not shs:
        return missing("ステークホルダーの関係図", "ステークホルダーの一覧が無い")
    mts = [m for m in _as_list(st.get("meetings")) if isinstance(m, dict)]
    comms = [c for c in _as_list(st.get("communication")) if isinstance(c, dict)]
    model = _org.org_model(shs)
    f = Fig("shmap", doc_id)
    W, LW, GW = 980, 560, 100
    RX, RW = LW + GW, W - LW - GW
    f.text(0, 4, "ステークホルダーの関係図（体制の配置と、会議・やり取りでのつながり）", size=14, weight=700)
    meet_no: dict[str, list[int]] = {}
    for k, m in enumerate(mts, 1):
        for a in _as_list(m.get("attendees")):
            meet_no.setdefault(str(a), []).append(k)
    # やり取りの線: (元, 先) の組ごとに 1 本。先が側の全員なら、その側の枠へ
    members = {g["side"]: [str(p.get("id")) for lv in g["levels"] for p in lv] for g in model}
    links: dict[tuple[str, str], list[int]] = {}
    for k, c in enumerate(comms, 1):
        fr, to = _ids_in(c.get("from")), _ids_in(c.get("to"))
        for side, ids in members.items():
            if len(ids) >= 2 and set(ids) <= set(to):
                to = [t for t in to if t not in ids] + [f"side:{side}"]
        for a in fr:
            for b in to:
                links.setdefault((a, b), []).append(k)

    def sub_of(sh: dict) -> str:
        cnt = f"{sh.get('count')} 人" if isinstance(sh.get("count"), int) else ""
        dept = "" if is_tbd(sh.get("dept")) else norm(sh.get("dept"))
        return "・".join(v for v in (dept, cnt) if v) or "部署・人数 TBD"

    CHIP = 15.0   # 会議の番号の札の段の高さ

    def need(sh: dict, bw: float) -> float:
        h = max(36, box_need(nid(_role_short(sh), sh.get("id")), bw, size=10, sub=sub_of(sh), lpad=24))
        return h + (CHIP if meet_no.get(str(sh.get("id"))) else 0)

    pos: dict[str, tuple[float, float, float, float, str]] = {}   # id → (x, y, w, h, 線の出る側 right|left|down)
    frames: dict[str, tuple[float, float, float, float]] = {}
    inner = [g for g in model if not g["ext"]]
    outer = [g for g in model if g["ext"]]
    cols = {g["side"]: (0.0, LW, 3) if i == 0 else (RX, RW, 1) for i, g in enumerate(inner[:2])}
    for g in inner[2:]:
        outer.insert(0, g)
    # 段の高さは左右の列でそろえる（同じ段が横に並ぶ）
    lv_h = []
    for lv in range(len(_org.LEVELS)):
        hs = [0.0]
        for g in inner[:2]:
            x0, cw, nc = cols[g["side"]]
            people = g["levels"][lv]
            bw = (cw - 16 - (nc - 1) * 8) / nc
            rows = [people[i:i + nc] for i in range(0, len(people), nc)]
            hs.append(sum(max(need(p, bw) for p in r) + 10 for r in rows) + (18 if people else 0))
        lv_h.append(max(hs))
    TOP = 40.0
    for g in inner[:2]:
        x0, cw, nc = cols[g["side"]]
        bw = (cw - 16 - (nc - 1) * 8) / nc
        tint = AC if g["side"] == "開発側" else T
        n = sum(len(v) for v in g["levels"])
        h = 28 + sum(lv_h) + 4
        f.add(rect(x0, TOP, cw, h, fill=f"color-mix(in srgb,{tint} 5%,{BG})", stroke=BD, rx=10))
        f.text(x0 + 10, TOP + 7, f"{g['side']}（{n}）", size=11.5, weight=700, fill=tint)
        frames[g["side"]] = (x0, TOP, cw, h, "right" if x0 == 0 else "left")
        y = TOP + 28
        for lv, (lname, _) in enumerate(_org.LEVELS):
            people = g["levels"][lv]
            if people:
                f.text(x0 + 10, y, lname, size=9.5, weight=700, fill=M)
                yy = y + 18
                linked = {a for ab in links for a in ab}
                # 線のある人は通り道（左の列は右端・右の列は左端）の側へ寄せる
                if x0 == 0:
                    people = sorted(people, key=lambda p: str(p.get("id")) in linked)
                rows = [people[i:i + nc] for i in range(0, len(people), nc)]
                for r in rows:
                    rh = max(need(p, bw) for p in r)
                    start = x0 + 8 + (nc - len(r)) * (bw + 8) if x0 == 0 else x0 + 8
                    for i, sh in enumerate(r):
                        bx = start + i * (bw + 8)
                        _sh_box(f, sh, bx, yy, bw, rh, sub_of(sh), meet_no.get(str(sh.get("id")), []), CHIP, g["ext"])
                        edge = ("right" if i == len(r) - 1 else "down") if x0 == 0 else "left"
                        pos[str(sh.get("id"))] = (bx, yy, bw, rh, edge)
                    yy += rh + 10
            y += lv_h[lv]
    bottom = TOP + 28 + sum(lv_h) + 4
    # 社外の側（発注元の取引先・関係する外部）は、2 つの側の外の帯（下）に横に並べる（オーナーの念押し 2026-12-20）
    BAND = bottom + 20 + 6 * len(links)   # 帯の上の間は、帯へ出入りする線の横の通り道（線ごとに高さを変える）
    y = BAND
    if outer:
        counts = [max(1, sum(len(v) for v in g["levels"])) for g in outer]
        avail = W - 12 * (len(outer) - 1)
        x = 0.0
        band_h = 0.0
        for g, n in zip(outer, counts):
            gw = avail * n / sum(counts)
            people = [p for lv in g["levels"] for p in lv]
            nc = max(1, min(len(people), int((gw - 8) // 138)))
            bw = (gw - 16 - (nc - 1) * 8) / nc
            rows = [people[i:i + nc] for i in range(0, len(people), nc)]
            rhs = [max(need(p, bw) for p in r) for r in rows]
            h = 28 + sum(rh + 8 for rh in rhs) + 2
            tint = INFO if g["side"] == "発注元の取引先" else M
            f.add(rect(x, y, gw, h, fill=f"color-mix(in srgb,{tint} 5%,{BG})", stroke=BD, rx=10))
            f.text(x + 10, y + 7, f"{g['side']}（{len(people)}）", size=11.5, weight=700, fill=tint)
            frames[g["side"]] = (x, y, gw, h, "up")
            yy = y + 28
            for r, rh in zip(rows, rhs):
                for i, sh in enumerate(r):
                    bx = x + 8 + i * (bw + 8)
                    _sh_box(f, sh, bx, yy, bw, rh, sub_of(sh), meet_no.get(str(sh.get("id")), []), CHIP, True)
                    pos[str(sh.get("id"))] = (bx, yy, bw, rh, "up")
                yy += rh + 8
            band_h = max(band_h, h)
            x += gw + 12
        y = BAND + band_h
    H = max(bottom, y)
    # やり取りの線: 左右の列の間の通り道（縦の線は組ごとに別の位置）
    drawn = [(a, b, ks) for (a, b), ks in links.items() if a in pos and (b in pos or b[5:] in frames)]
    drawn.sort(key=lambda t: _anchor(pos, frames, t[0])[1])
    lane0, step = LW + 18, (GW - 36) / max(1, len(drawn) - 1) if len(drawn) > 1 else 0
    for i, (a, b, ks) in enumerate(drawn):
        lx = lane0 + i * step if len(drawn) > 1 else LW + GW / 2
        ax, ay = _anchor(pos, frames, a)
        bx, by = _anchor(pos, frames, b)
        # 左の列の内側の箱は、下の行の間（5 の高さ）を通って通り道へ出入りする
        if a in pos and pos[a][4] == "down":
            pts = [(ax, ay), (ax, ay + 5), (lx, ay + 5)]
            ay += 5
        elif _edge(pos, frames, a) == "up":
            gy = BAND - 10 - 6 * i
            pts = [(ax, ay), (ax, gy), (lx, gy)]
            ay = gy
        else:
            pts = [(ax, ay), (lx, ay)]
        if b in pos and pos[b][4] == "down":
            pts += [(lx, by + 5), (bx, by + 5), (bx, by)]
        elif _edge(pos, frames, b) == "up":   # 帯へは上から: 通り道を下り、帯の上の間を横に（組ごとに高さを変える）
            gy = BAND - 10 - 6 * i
            pts += [(lx, gy), (bx, gy), (bx, by)]
            by = gy
        else:
            pts += [(lx, by), (bx, by)]
        f.arrow(pts, color=INFO, marker="aI", sw=1.5)
        tag_txt = "・".join(str(k) for k in ks)
        tw = text_w(tag_txt, 9) + 12
        my = (ay + by) / 2
        f.add(rect(lx - tw / 2, my - 8, tw, 16, fill=BG, stroke=INFO, rx=8))
        f.text(lx, my - 6, tag_txt, size=9, weight=700, fill=INFO, anchor="middle")
    # 会議の一覧とやり取りの一覧（番号は箱の札・線の札と同じ）
    y = H + 18
    if mts:
        f.text(0, y, f"会議（{len(mts)}）— 箱の下の番号の札は、その人が出る会議", size=11.5, weight=700)
        y += 22
        for k, m in enumerate(mts, 1):
            att = [str(a) for a in _as_list(m.get("attendees"))]
            line = f"{k}. {label_of(m, 'name')}（{norm(m.get('frequency')) or '頻度 TBD'}）— 出る人 {len(att)}"
            y += text_h(line, W - 20, 10) + 4
            f.text(10, y - text_h(line, W - 20, 10) - 4, line, size=10, width=W - 20,
                   title=f"{m.get('name')}: {m.get('purpose', '')}")
        y += 10
    if comms:
        f.text(0, y, f"やり取り（{len(comms)}）— 線の札の番号。矢印は誰から誰へ", size=11.5, weight=700)
        y += 22
        for k, c in enumerate(comms, 1):
            fr = "・".join(_role_short(_sh_index(data).get(a), a) for a in _ids_in(c.get("from"))) or norm(c.get("from"))
            to_ids = _ids_in(c.get("to"))
            other = [norm(t) for t in _as_list(c.get("to")) if not ID_RE.search(str(t))]
            to = "・".join([_role_short(_sh_index(data).get(a), a) for a in to_ids] + other)
            when = norm(c.get("when"))
            line = f"{k}. {label_of(c, 'what')}: {fr} → {to}" + (f"（{when}）" if when else "")
            hh = text_h(line, W - 20, 10)
            f.text(10, y, line, size=10, width=W - 20, title=full_of(c, "what", "how"))
            y += hh + 4
        y += 6
    H = y + 4
    H += f.legend(0, H, [("glyph:user", "社内の人"), ("glyph:user_ext", "社外の人"),
                         ("fill:" + INFO, "やり取り（矢印は誰から誰へ。札はやり取りの番号）"),
                         ("box", "段は上から決める人・窓口と PM・担当（上下の関係は線でなく配置で示す）")], width=W) + 6
    no_line = [k for k, c in enumerate(comms, 1) if not any(k in ks for (_, _, ks) in drawn)]
    notes = ["配置は発注元と開発側の体制図と同じ（左が発注元、右が開発側、社外の関係者は下の帯。側は原本の所属（side）のとおりで、無い人は「所属が未記入」。段は原本の記載、無ければ役割から推した）。"
             "会議は線にせず、出る人の箱に会議の番号を付けた。線はやり取りの元と行き先だけから引き、同じ組のやり取りは 1 本にまとめた"]
    if no_line:
        notes.append(f"宛先が人でないやり取り（{'・'.join(map(str, no_line))}）は線を引かず、下の一覧にだけ載せた")
    in_comm = {a for c in comms for a in _ids_in(c.get("from"), c.get("to"))}
    no_link = [str(s.get("id")) for s in shs if str(s.get("id")) not in meet_no and str(s.get("id")) not in in_comm]
    if no_link:
        notes.append(f"どの会議・やり取りにも出てこない人: {'・'.join(_role_short(s) for s in shs if str(s.get('id')) in no_link)}")
    return f.wrap(W, H, f"ステークホルダーの関係図。{len(shs)} 人（役割）を体制図と同じ側と段に置き、会議 {len(mts)} 個を箱の番号で、"
                  f"やり取り {len(comms)} 本を {len(drawn)} 本の線で示す。", purpose=purpose, detail=detail, notes=notes,
                  fig_id="fig-stakeholders")


def _sh_box(f: "Fig", sh: dict, x: float, y: float, w: float, h: float, sub: str, meets: list[int], chip_h: float,
            ext: bool) -> None:
    """関係図の人の箱: 印・名前・部署と人数、下の段に出る会議の番号の札。"""
    key = bool(re.search(r"経営|決裁|窓口|PM", str(sh.get("role"))))
    if meets:
        f.add(rect(x, y, w, h, fill=BG2, stroke=AC if key else BD, rx=6))
    f.box(x, y, w, h - (chip_h if meets else 0), nid(_role_short(sh), sh.get("id")), sub=sub, size=10, weight=600,
          shadow=False, href=f"#id-{sh.get('id')}", stroke="none" if meets else (AC if key else BD),
          fill="none" if meets else BG2, lpad=24, title=full_of(sh, "role") if norm(sh.get("label")) else None)
    f.add(glyph("user_ext" if ext else "user", x + 6, y + (h - (chip_h if meets else 0)) / 2 - 8, 16, AC if key else M))
    cx = x + 26
    for k in meets:
        f.add(f'<circle cx="{cx + 6:.1f}" cy="{y + h - chip_h / 2 - 1:.1f}" r="6.5" fill="color-mix(in srgb,{AC} 14%,{BG})" '
              f'stroke="{AC}" stroke-width="1"/>')
        f.text(cx + 6, y + h - chip_h / 2 - 7, str(k), size=8.5, weight=700, fill=AC, anchor="middle")
        cx += 15


def _edge(pos: dict, frames: dict, key: str) -> str:
    return frames[key[5:]][4] if key.startswith("side:") else pos[key][4]


def _anchor(pos: dict, frames: dict, key: str) -> tuple[float, float]:
    """線のつく点: 左の列は箱の右端（内側の箱は下端の中）、右の列は箱の左端、外の帯は上端の中。側の枠は見出しの高さ。"""
    x, y, w, h, edge = frames[key[5:]] if key.startswith("side:") else pos[key]
    if edge == "up":
        return x + w / 2, y
    if key.startswith("side:"):
        return (x + w, y + 14) if edge == "right" else (x, y + 14)
    if edge == "right":
        return x + w, y + h / 2
    if edge == "down":
        return x + w / 2, y + h
    return x, y + h / 2


_LV = {"低": 0, "小": 0, "low": 0, "中": 1, "medium": 1, "高": 2, "大": 2, "high": 2}
_QUAD = {(2, 2): "重点的に関わる", (2, 0): "満足を保つ", (0, 2): "情報を届ける", (0, 0): "様子を見る"}


def _grid3(f: Fig, items: list[dict], ykey: str, xkey: str, chip, *, W: float = 980, LW: float = 90, TH: float = 40,
           chip_w: float = 0, quad: dict | None = None, tint: str = NG) -> float:
    """3 × 3 のます目（縦 ykey・横 xkey が 高・中・低）。chip(row) -> 札の文字。返り値は使った高さの下端。"""
    cw = (W - LW) / 3
    cells: dict[tuple[int, int], list[dict]] = {}
    for r in items:
        cells.setdefault((_LV[str(r[ykey])], _LV[str(r[xkey])]), []).append(r)
    y = TH + 10
    for i in (2, 1, 0):
        rows_h = []
        for j in range(3):   # ます目の中に札を詰める（切らない）
            cx, cy, rh = 8.0, 8.0, 0.0
            for r in cells.get((i, j), []):
                lab = chip(r)
                tw = min(text_w(lab, 10) + 16, cw - 20) if not chip_w else chip_w
                hh = text_h(lab, tw - 12, 10) + 6
                if cx > 8 and cx + tw > cw - 12:
                    cx, cy = 8.0, cy + rh + 6
                    rh = 0
                r["_pos"] = (cx, cy, tw, hh)
                cx += tw + 6
                rh = max(rh, hh)
            rows_h.append(cy + rh + 8)
        ch = max(rows_h + [70.0]) + (18 if quad else 0)
        f.text(LW / 2, y + ch / 2 - 8, ["低", "中", "高"][i], size=12, weight=700, anchor="middle")
        for j in range(3):
            x = LW + j * cw
            f.add(rect(x, y, cw - 4, ch - 4, fill=f"color-mix(in srgb,{tint} {[3, 8, 16, 26, 38][i + j]}%,{BG})",
                       stroke=BD, rx=4))
            if quad and quad.get((i, j)):
                f.text(x + cw - 10, y + ch - 22, quad[(i, j)], size=9.5, fill=M, anchor="end")
            for r in cells.get((i, j), []):
                px, py, tw, hh = r.pop("_pos")
                f.add(f'<a href="#id-{esc(r.get("id"))}">' + rect(x + px, y + py, tw, hh, fill=BG,
                                                                   stroke=NG if (i + j >= 3 and tint == NG) else BD2, rx=8) + "</a>")
                f.text(x + px + tw / 2, y + py + 3, chip(r), size=10, anchor="middle", width=tw - 12, link=False,
                       title=r.get("_title"))
        y += ch
    return y


def fig_influence(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    shs = _items(data.get("stakeholders"))
    placed = [s for s in shs if str(s.get("influence", "")) in _LV and str(s.get("interest", "")) in _LV]
    if not placed:
        return missing("影響力 × 関心の地図",
                       "ステークホルダーに影響力と関心（高・中・低）の記載が無い（書き足すと描ける）")
    rest = [s for s in shs if s not in placed]
    f = Fig("infl", doc_id)
    W, LW, TH = 980, 90, 40
    cw = (W - LW) / 3
    f.text(0, 4, "影響力 × 関心の地図", size=14, weight=700)
    y = _grid3(f, placed, "influence", "interest", lambda s: nid(_role_short(s), s.get('id')), quad=_QUAD, tint=AC)
    for j in range(3):
        f.text(LW + j * cw + cw / 2, TH - 8, ["低", "中", "高"][j], size=12, weight=700, anchor="middle")
    f.text(W - 4, 8, "関心 →", size=10, fill=M, anchor="end")
    f.add(f'<text x="14" y="{(TH + y) / 2:.1f}" font-size="10" fill="{M}" '
          f'transform="rotate(-90 14 {(TH + y) / 2:.1f})" text-anchor="middle">影響力 →</text>')
    y += 10
    if rest:
        y += f.text(0, y, f"地図に置かない人（影響力・関心の記載が無い {len(rest)}）: " + "・".join(label_of(s, "role", "id") for s in rest),
                    size=10, fill=M, width=W) + 8
    return f.wrap(W, y, f"影響力 × 関心の地図。{len(placed)} 人を影響力（縦）と関心（横）の 3 × 3 のます目に置いた。",
                  purpose=purpose, detail=detail, fig_id="fig-influence")


# ════════════════════════════════════════════════════════════
# 4. スコープ図
# ════════════════════════════════════════════════════════════
def fig_scope(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    import req_model as RM
    sc = data.get("scope")
    ins = _items(sc, "in_scope")
    outs = _items(sc, "out_of_scope")
    qs = [q for q in RM.open_points(_items(sc)) if str(q.get("id", "")).startswith("Q-")]
    if not ins and not outs:
        return missing("スコープ図", "scope.yaml に in_scope・out_of_scope が無い")
    f = Fig("scope", doc_id)
    W = 980
    FX, FW = 0, 640
    f.text(0, 4, "スコープ（対象・対象外・未決）", size=14, weight=700)
    bw = (FW - 36) / 2
    srcs = [_ids_in(it.get("source")) for it in ins]
    rows = [list(range(i, min(i + 2, len(ins)))) for i in range(0, len(ins), 2)]
    rh = [max(box_need(label_of(ins[k], "item"), bw, size=10.5, sub="・".join(srcs[k])) for k in r) for r in rows]
    in_h = 36 + sum(h + 8 for h in rh)
    qw = (W - 40 - 2 * 8) / 3
    qrows = [qs[i:i + 3] for i in range(0, len(qs), 3)]
    qrh = [max(box_need(nid(label_of(q, 'question', 'text'), q.get('id')), qw, size=9.5) for q in r) for r in qrows]
    q_h = (30 + sum(h + 6 for h in qrh)) if qs else 0
    top = 36
    frame_h = in_h + q_h / 2 + 10
    out_h = sum(box_need(label_of(it, "item"), W - FW - 30, size=10.5, sub=f"理由: {norm(it.get('reason'))}") + 8
                for it in outs)
    if qs:   # 未決の帯は対象外の列の下にも重ならないよう、どちらか長い方の下に置く
        frame_h = max(frame_h, 34 + out_h + 8 + q_h / 2)
    f.add(rect(FX, top, FW, frame_h, fill=f"color-mix(in srgb,{OK} 6%,{BG})", stroke=OK, sw=2, rx=12))
    f.text(FX + 14, top + 9, f"この案件の範囲（対象 {len(ins)}）", size=12, weight=700, fill=OK)
    y = top + 34
    for r, h in zip(rows, rh):
        for c, k in enumerate(r):
            it = ins[k]
            src = srcs[k]
            f.box(FX + 12 + c * (bw + 12), y, bw, h, label_of(it, "item"), sub="・".join(src), size=10.5, weight=600,
                  shadow=False, href=f"#id-{src[0]}" if src else None, title=full_of(it, "item"))
        y += h + 8
    ox = FW + 30
    f.text(ox, top + 9, f"対象外（{len(outs)}）", size=12, weight=700, fill=M)
    oy = top + 34
    for it in outs:
        src = _ids_in(it.get("source"))
        sub = f"理由: {norm(it.get('reason'))}"
        h = box_need(label_of(it, "item"), W - ox, size=10.5, sub=sub)
        f.box(ox, oy, W - ox, h, label_of(it, "item"), sub=sub, fill=BG, stroke=BD2, dash=True, size=10.5, shadow=False,
              href=f"#id-{src[0]}" if src else None, title=full_of(it, "item"))
        oy += h + 8
    if qs:
        qy = top + frame_h - q_h / 2
        f.add(rect(10, qy, W - 10, q_h, fill=f"color-mix(in srgb,{WARN} 8%,{BG})", stroke=WARN, sw=1.4, rx=10, dash=True,
                   extra=' data-straddle="1"'))   # 枠の線の上にわざと置く（figure_lint は重なりと数えない）
        f.text(22, qy + 8, f"境目が決まっていないもの（未決 {len(qs)}）— 枠の線の上に置いている", size=11, weight=700, fill=WARN)
        yy = qy + 28
        for r, h in zip(qrows, qrh):
            for c, q in enumerate(r):
                f.box(22 + c * (qw + 8), yy, qw, h, nid(label_of(q, 'question', 'text'), q.get('id')), size=9.5,
                      weight=500, fill=BG2, stroke=WARN, shadow=False, href=f"#id-{q.get('id')}")
            yy += h + 6
        bottom = qy + q_h
    else:
        bottom = top + frame_h
    H = max(bottom, oy) + 14
    na, nc = len(_as_list((sc or {}).get("assumptions"))), len(_as_list((sc or {}).get("constraints")))
    f.text(0, H, f"前提 {na} 件・制約 {nc} 件は図に入れていない", size=10, fill=M)
    f.omitted.append(f"前提 {na} 件・制約 {nc} 件")
    H += 22
    return f.wrap(W, H, f"スコープ図。枠の中に対象 {len(ins)} 件、枠の外に対象外 {len(outs)} 件、枠の線の上に未決 {len(qs)} 件。",
                  purpose=purpose, detail=detail, fig_id="fig-scope")


# ════════════════════════════════════════════════════════════
# 5. 外部 IF の関係図
# ════════════════════════════════════════════════════════════
def fig_interfaces(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    exs = externals(data)
    if not exs:
        return missing("外部 IF の関係図", "functional-requirements.yaml に kind: 外部IF の FN が無い")
    f = Fig("if", doc_id)
    W = 980
    left = [(n, e) for n, e in exs.items() if all(x["dir"] == "in" for x in e["fns"])]
    right = [(n, e) for n, e in exs.items() if (n, e) not in left]
    f.text(0, 4, "外部 IF の関係図", size=14, weight=700)
    sx, sw_ = 400, 180
    LBW = sx - 220 - 16

    def col(items, x, w):
        y, out = 40, {}
        for n, e in items:
            fh = [text_h(nid(fn['what'], fn['id']), LBW, 9.5) + 16 for fn in e["fns"]]
            ars = "・".join(_ar_short(a) for a in e["ars"])
            sub = f"方式: {ars}" if ars else "方式: AR なし"
            h = max(60, box_need(n, w, size=11.5, sub=sub, lpad=9, rpad=9), sum(fh) + 24)
            tb = any(str(a.get("choice", "")).startswith("TBD") for a in e["ars"])
            f.box(x, y, w, h, n, sub=sub, size=11.5, fill=EXTF, stroke=INFO, tbd=tb, shape="external")
            out[n] = (x, y, w, h, fh)
            y += h + 18
        return out, y

    lp, ly = col(left, 0, 220)
    rp, ry = col(right, W - 220, 220)
    H0 = max(ly, ry, 220)
    sy, sh = 40, H0 - 58
    f.box(sx, sy, sw_, sh, "新しいシステム", sub=f"外部 IF の FN {sum(len(e['fns']) for e in exs.values())} 件",
          fill=SYSF, stroke=AC, size=13, shape="app")
    for side, pos in (("L", lp), ("R", rp)):
        for n, (x, y, w, h, fh) in pos.items():
            fns = exs[n]["fns"]
            yy = y + (h - sum(fh)) / 2
            for fn, hh in zip(fns, fh):
                ya = yy + hh - 6
                if side == "L":
                    p = [(x + w + 1, ya), (sx - 1, ya)]
                    tx = x + w + 8
                else:
                    p = [(sx + sw_ + 1, ya), (x - 1, ya)]
                    tx = sx + sw_ + 8
                d = fn["dir"]
                if (side == "L" and d == "out") or (side == "R" and d == "in"):
                    p = p[::-1]
                f.arrow(p, color=INFO, marker="aI", both=d == "both", dash=fn["tbd"])
                f.text(tx, yy, nid(fn['what'], fn['id']), size=9.5, fill=T, width=LBW)
                yy += hh
    H = H0 + 6
    H += f.legend(0, H, [("shape:external", "外部のシステム"), ("shape:app", "新しいシステム"),
                         ("dline", "項目・形式が TBD の連携")], width=W)
    notes = ["相手と向きは外部 IF の機能（FN）の相手と向き（記載が無ければ名前の「〜からの」「〜への」）から。"
             "方式は相手の名前を含む外部 IF の AR"]
    return f.wrap(W, H, f"外部 IF の関係図。新しいシステムを中心に、外部のシステム {len(exs)} 個との連携 "
                  f"{sum(len(e['fns']) for e in exs.values())} 本を向きつきで示す。", purpose=purpose, detail=detail,
                  notes=notes, fig_id="fig-interfaces")


# ════════════════════════════════════════════════════════════
# 想定の画面の地図（functional-requirements の screens。DOC-R02 2.1 章）
# ════════════════════════════════════════════════════════════
SCREEN_TYPE_MARK = {"一覧": "一覧", "登録・更新": "登録", "照会": "照会", "承認": "承認", "帳票の出力": "帳票",
                    "ダッシュボード": "集計", "設定": "設定", "ログイン・認証": "認証", "取り込み": "取込",
                    "メニュー": "メニュー", "検索と一覧": "一覧", "マスタの保守": "マスタ", "利用者と権限": "権限", "通知": "通知"}
DEVICE_MARK = {"PC": "PC", "スマートフォン": "スマホ", "タブレット": "タブ"}


def screen_open(sc: dict) -> bool:
    """有無・分け方・使う人が決まっていない画面（名前に「未決」・使う人が TBD）。問合せがあるだけでは未決にしない。"""
    return "未決" in norm(sc.get("name")) or any(is_tbd(u) for u in _as_list(sc.get("users"))) or not _as_list(sc.get("users"))


def fig_screen_map(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """使う人（左。社外 → 社内）→ 画面（中。種類と端末の札・名前）→ 機能（右。名前）。名前が主、ID は小さく従。

    - 機能は、最初に載る画面の行に並べる（線がなるべく横に流れる）。kind 画面の FN（fn）は画面の箱の中に ID で出す
    - ログイン・認証の画面は全員が使うので、人からの線を引かず箱の中に「全員（N）」と書く
    """
    scs = _items(data.get("functional-requirements"), "screens")
    if not scs:
        return missing("想定の画面の地図", "機能要件に想定の画面一覧が無い")
    shs = _sh_index(data)
    fns = {x.get("id"): x for x in _items(data.get("functional-requirements"))}
    f = Fig("scr", doc_id)
    W = 980
    UX, UW, SX, SW_, FX = 0, 200, 290, 250, 610
    FW = W - FX
    every = [sc for sc in scs if norm(sc.get("type")) == "ログイン・認証"]
    users: list[str] = []
    for sc in scs:
        for u in _as_list(sc.get("users")):
            if norm(u) and norm(u) not in users:
                users.append(norm(u))

    def ext(u):
        return u in shs and side_of(shs[u]) in EXT_SIDES
    first = {u: i for i, u in enumerate(users)}
    users.sort(key=lambda u: (0 if ext(u) else 1, first[u]))
    fids: list[str] = []
    rows: list[tuple[dict, list[str]]] = []
    for sc in scs:
        mine = [norm(x) for x in _as_list(sc.get("functions")) if norm(x) and norm(x) not in fids]
        fids += mine
        rows.append((sc, mine))
    f.text(0, 4, f"想定の画面の地図（画面 {len(scs)}・載る機能 {len(fids)}）", size=14, weight=700)
    f.text(UX, 30, "使う人", size=10.5, fill=M, weight=700)
    f.text(SX, 30, "画面［種類・端末］", size=10.5, fill=M, weight=700)
    f.text(FX, 30, "載る機能", size=10.5, fill=M, weight=700)
    TOP, FH, FG = 50, 0, 4
    spos: dict[str, tuple[float, float]] = {}
    fpos: dict[str, tuple[float, float]] = {}
    y = TOP
    for sc, mine in rows:
        sid = norm(sc.get("id"))
        name = norm(sc.get("label")) or norm(sc.get("name")) or sid
        marks = [SCREEN_TYPE_MARK.get(norm(sc.get("type")), norm(sc.get("type")))] if norm(sc.get("type")) else []
        marks += [DEVICE_MARK.get(norm(d), norm(d)) for d in _as_list(sc.get("device")) if norm(d)]
        ids = " ".join([sid] + [norm(x) for x in _as_list(sc.get("fn")) if norm(x)])
        sub = ("［" + "・".join(m for m in marks if m) + "］ " if marks else "") + ids
        if sc in every:
            sub = f"使う人: 全員（{len([u for u in _as_list(sc.get('users')) if norm(u)])}）　" + sub
        # この画面の行の機能を先に測る（画面の箱と機能の列の高い方が行の高さ）
        fy, fh_ = y, []
        for fid in mine:
            it = fns.get(fid) or {}
            nm = norm(it.get("label")) or norm(it.get("name")) or fid
            fh_.append(max(24, box_need(nid(nm, fid), FW, size=10) ))
        col_h = sum(fh_) + FG * max(0, len(fh_) - 1)
        sh_need = max(46, box_need(name, SW_, size=11.5, sub=sub, rpad=0) + 11)
        row_h = max(sh_need, col_h)
        h = f.box(SX, y + (row_h - sh_need) / 2, SW_, sh_need, name, sub=sub, size=11.5, fill=SYSF, stroke=AC,
                  shape="screen", tbd=screen_open(sc), href=f"#id-{sid}", title=re.sub(rf"\s*[（(]?{id_shapes.of('SH')}[）)]?", "", norm(sc.get("purpose"))) or None, ref=sid)
        spos[sid] = (y + (row_h - sh_need) / 2, h)
        fy = y + (row_h - col_h) / 2
        for fid, hh in zip(mine, fh_):
            it = fns.get(fid) or {}
            nm = norm(it.get("label")) or norm(it.get("name")) or fid
            f.box(FX, fy, FW, hh, nid(nm, fid), size=10, weight=500, fill=BG2, stroke=BD, href=f"#id-{fid}",
                  shadow=False, tbd=not it, ref=fid, rx=4)
            fpos[fid] = (fy, hh)
            fy += hh + FG
        y += max(row_h, h) + 16
    HS = y
    # 人（左）: 画面の列の高さに散らす
    uh = []
    for u in users:
        sh = shs.get(u)
        name = _role_short(sh, u) if sh else ("未定（問合せ中）" if is_tbd(u) else u)
        sub = side_of(sh) if sh else ("" if is_tbd(u) else "人の一覧に無い")   # 人は ID で見せない（オーナー 2026-12-19）
        uh.append((u, name, sub, max(42, box_need(name, UW, size=11, sub=sub, lpad=30))))
    gap = max(12.0, (HS - 16 - TOP - sum(h for *_, h in uh)) / max(1, len(uh) - 1)) if len(uh) > 1 else 0
    gap = min(gap, 70.0)
    upos: dict[str, tuple[float, float]] = {}
    uy = TOP
    for u, name, sub, hh in uh:
        h = f.box(UX, uy, UW, hh, name, sub=sub, size=11, fill=BG2, stroke=WARN if ext(u) else BD, lpad=30,
                  tbd=is_tbd(u), href=None if is_tbd(u) else f"#id-{u}", ref=None)
        f.add(glyph("user_ext" if ext(u) else "user", UX + 9, uy + h / 2 - 9, 18, WARN if ext(u) else M))
        upos[u] = (uy, h)
        uy += h + gap
    # 線: 人 → 画面（ログインの画面は引かない）、画面 → 機能
    for sc in scs:
        sid = norm(sc.get("id"))
        sy, sh_ = spos[sid]
        cy = sy + sh_ / 2
        if sc not in every:
            for u in _as_list(sc.get("users")):
                u = norm(u)
                if u in upos:
                    y0 = upos[u][0] + upos[u][1] / 2
                    f.arrow([(UX + UW + 1, y0), (SX - 3, cy)], color=WARN if ext(u) else M, sw=1.0)
        for x in _as_list(sc.get("functions")):
            x = norm(x)
            if x in fpos:
                y1 = fpos[x][0] + fpos[x][1] / 2
                f.arrow([(SX + SW_ + 1, cy), (FX - 3, y1)], color=AC, sw=1.0)
    H = max(HS, uy) + 4
    lg = [("glyph:user_ext", "社外の人"), ("glyph:user", "社内の人"), ("shape:screen", "画面（想定）"),
          ("box", "機能"), ("dline", "有無・分け方・使う人が未決")]
    H += f.legend(0, H, lg, width=W)
    notes = ["［ ］は画面の種類と端末（登録 = 登録・更新、帳票 = 帳票の出力、認証 = ログイン・認証、スマホ = スマートフォン、タブ = タブレット）。"
             "機能は最初に載る画面の横に置き、2 つ目からの画面からは線だけ引く。"
             "画面は要件定義の段の想定で、設計の画面一覧（DOC-D13）で SC の ID を引き継いで確定する"]
    if every:
        notes.append("ログイン・認証の画面は全員が使うため、人からの線を引いていない（使う人は表を見る）")
    return f.wrap(W, H, f"想定の画面の地図。使う人 {len(users)}、画面 {len(scs)}、載る機能 {len(fids)}。"
                  "使う人から画面へ、画面から載る機能へ線を引く。", purpose=purpose, detail=detail, notes=notes,
                  fig_id="fig-screen-map")


def fig_screen_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """想定の画面の遷移図（オーナー指摘 2026-12-20）。左から ログイン → メニュー → 検索と一覧 → 照会 → 登録・更新 の順に列を作り、
    画面の to（遷移先）を矢印で結ぶ。to の無い画面は種類から推した遷移を破線で描き「推定」とする（tools/req_model.py の screen_edges）。
    メニューが 2 つ以上あれば、メニューごとの段に分けて上から並べる（ログインは段ごとに描く。スライドの枚の分け方と同じ）。
    線は列の間・段の間の通り道だけを通し、箱を横切らない。戻る遷移（左へ戻る線）は描かず、図の下に数を書く。"""
    import req_model as RM
    scs = [s for s in RM.live(_items(data.get("functional-requirements"), "screens")) if norm(s.get("id"))]
    if not scs:
        return missing("想定の画面の遷移図", "機能要件に想定の画面一覧が無い")
    edges = RM.screen_edges(scs)
    by = {norm(s["id"]): s for s in scs}
    ids = list(by)
    layer = RM.screen_layers(scs, edges)
    blocks = RM.flow_pages(ids, {i: RM.stype(by[i]) for i in ids}, edges, layer, max_rows=10 ** 6)
    BW, BH, GX, GY = 170.0, 54.0, 64.0, 26.0
    f = Fig("sflow", doc_id)
    f.text(0, 4, f"想定の画面の遷移図（画面 {len(scs)}・遷移 {len(edges)}）", size=14, weight=700)
    y, W, n_back = 28.0, 640.0, 0
    for k, pg in enumerate(blocks):
        sel = set(pg)
        es = [e for e in edges if e["from"] in sel and e["to"] in sel]
        grid = RM.flow_grid(pg, es, RM.screen_layers([by[i] for i in pg], es))
        if len(blocks) > 1:
            menus = [by[i] for i in pg if RM.stype(by[i]) == "メニュー"]
            head = "・".join(norm(m.get("label") or m.get("name")) for m in menus) or "その他の画面"
            f.text(0, y + 12, f"{k + 1}. {head}から", size=12, weight=700)
            y += 18
        box, routes = RM.flow_routes(grid, es, bw=BW, bh=BH, gx=GX, gy=GY, x0=0, y0=y)
        for r in routes:   # 線を先に（箱が上に来る）
            if r["back"] or not r["pts"]:
                n_back += r["back"]
                continue
            f.arrow(r["pts"], color=M if r["inferred"] else AC, dash=r["inferred"], sw=1.2)
        for i, (x, yy) in box.items():
            sc = by[i]
            ty = RM.stype(sc)
            name = norm(sc.get("label")) or norm(sc.get("name")) or i
            f.box(x, yy, BW, BH, name, sub="［" + (SCREEN_TYPE_MARK.get(ty, ty) or "種類 未定") + "］", size=11,
                  fill=SYSF if ty in RM.HUB_TYPES else BG2, stroke=AC, tbd=screen_open(sc), href=f"#id-{i}", ref=i,
                  sw=1.6 if ty in RM.HUB_TYPES else 1.3)
        ncol = max(c for c, _ in grid.values()) + 1
        nrow = max(r_ for _, r_ in grid.values()) + 1
        W = max(W, ncol * (BW + GX) - GX)
        y += GY + nrow * (BH + GY) + 10
    H = y + 4
    lg = [("box", "画面（想定）"), ("sys", "ログイン・メニュー"), ("line", "遷移（記載した遷移先）"), ("dashline", "遷移（種類から推定）"),
          ("tbd", "有無・分け方・使う人が未決")]
    H += f.legend(0, H, lg, width=W)
    n_inf = sum(1 for e in edges if e["inferred"])
    notes = ["列は左から遷移の順（ログイン → メニュー → 検索と一覧 → 照会 → 登録・更新 など）。［ ］は画面の種類"]
    if len(blocks) > 1:
        notes.append("メニューごとに段を分けた（ログインは段ごとに描く）")
        nm = {i: norm(by[i].get("label") or by[i].get("name")) or i for i in ids}
        outs = list(dict.fromkeys(f"{nm[e['from']]} → {nm[e['to']]}" for pg in blocks for e in edges
                                  if e["from"] in pg and e["to"] not in pg and RM.stype(by[e["from"]]) not in RM.HUB_TYPES))
        if outs:
            notes.append("段をまたぐ遷移（図に線を描いていない）: " + "、".join(outs))
    if n_inf:
        f.guessed.append(f"遷移 {n_inf} 本は、遷移先の記載が無いため画面の種類から推した（破線）。"
                         "推定は 検索と一覧 → 同じ業務で使う人が重なる照会（無ければ登録・更新）・照会 → 登録・更新・ログイン → メニュー・"
                         "メニュー → 他の画面から入らない画面")
    if n_back:
        notes.append(f"戻る遷移 {n_back} 本は図に描いていない（画面一覧の下の遷移の表にある）")
    return f.wrap(W, H, f"想定の画面の遷移図。画面 {len(scs)}、遷移 {len(edges)}（うち推定 {n_inf}）。"
                  "左のログインとメニューから、検索と一覧・照会・登録の画面へ進む順に並べる。",
                  purpose=purpose, detail=detail, notes=notes, fig_id="fig-screen-flow")


# ════════════════════════════════════════════════════════════
# 6. PJ 計画: 工程の流れ と 線表（ガント）
# ════════════════════════════════════════════════════════════
_DATE = re.compile(r"^(\d{4})-(\d{2})(?:-(\d{2}))?")


def _date(v: Any):
    import datetime as _dt
    m = _DATE.match(str(v or ""))
    if not m:
        return None
    return _dt.date(int(m.group(1)), int(m.group(2)), int(m.group(3) or 1))


def _depth(w: str) -> int:
    return str(w).count(".") + 1


def _effort(data: dict) -> tuple[dict[str, float], dict[str, int], dict[str, list[str]]]:
    """WBS ごとの工数（数字の行だけ）と TBD の行の数と ES の ID。下の階層を含めて足す。"""
    num: dict[str, float] = {}
    tbd: dict[str, int] = {}
    ids: dict[str, list[str]] = {}
    for es in _items(data.get("estimate")):
        w = str(es.get("wbs", ""))
        parts = w.split(".")
        for k in range(1, len(parts) + 1):
            key = ".".join(parts[:k])
            ids.setdefault(key, []).append(str(es.get("id")))
            v = es.get("effort_days")
            if isinstance(v, (int, float)):
                num[key] = num.get(key, 0.0) + float(v)
            else:
                tbd[key] = tbd.get(key, 0) + 1
    return num, tbd, ids


def _schedule(data: dict) -> list[dict]:
    return [r for r in _items(data.get("plan"), "schedule") if r.get("wbs") is not None]


def fig_phases(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    rows = _schedule(data)
    phases = [r for r in rows if _depth(r["wbs"]) == 1]
    if not phases:
        return missing("工程の流れ", "plan.yaml の schedule に 1 階層目の WBS（工程）が無い")
    f = Fig("phase", doc_id)
    dels = [d for d in _as_list((data.get("plan") or {}).get("deliverables")) if isinstance(d, dict)]
    W = 980
    n = len(phases)
    nrow = (n + 4) // 5
    per = (n + nrow - 1) // nrow
    cw = (W - 10) / per
    f.text(0, 4, "工程の流れとフェーズゲート", size=14, weight=700)
    y = 36
    for r in range(nrow):
        seg = phases[r * per:(r + 1) * per]
        w = cw - 22
        labs = [label_of(ph, "task") for ph in seg]   # 番号は出さない（並びは矢羽根で分かる）
        CH = max([48] + [text_h(s, w - 40, 11) + 18 for s in labs])
        dmax = 0
        for i, ph in enumerate(seg):
            x = i * cw
            m = CH / 2
            f.add(f'<a href="#id-WBS-{esc(ph["wbs"])}"><path d="M{x:.1f},{y} H{x + w - 16:.1f} L{x + w:.1f},{y + m:.1f} '
                  f'L{x + w - 16:.1f},{y + CH:.1f} H{x:.1f} L{x + 14:.1f},{y + m:.1f} Z" '
                  f'fill="color-mix(in srgb,{AC} {12 + (i % 2) * 8}%,{BG2})" stroke="{AC}" stroke-width="1.3"/></a>')
            th = text_h(labs[i], w - 40, 11)
            f.text(x + w / 2 + 2, y + (CH - th) / 2, labs[i], size=11, weight=700, width=w - 40, anchor="middle",
                   link=False, title=f"{ph['wbs']} {full_of(ph, 'task')}")
            s, e = ph.get("start"), ph.get("end")
            when = f"{s} 〜 {e}" if (s or e) else ""
            dy = y + CH + 4
            dy += f.text(x + w / 2, dy, when, size=9.5, fill=WARN if is_tbd(s, e) else M, width=w, anchor="middle") + 8
            gates = [g for g in rows if str(g["wbs"]).startswith(str(ph["wbs"]) + ".") and g.get("gate")]
            for g in gates:
                gt = f"フェーズゲート {g.get('gate')}（{g['wbs']}）"
                f.add(f'<path d="M{x + 10},{dy + 7} L{x + 17},{dy} L{x + 24},{dy + 7} L{x + 17},{dy + 14} Z" fill="{AC}"/>')
                dy += max(f.text(x + 30, dy - 1, gt, size=9.5, weight=700, fill=AC, width=w - 34, link=False), 14) + 6
            for d in dels:
                dw = str(d.get("wbs", ""))
                if dw == str(ph["wbs"]) or dw.startswith(str(ph["wbs"]) + "."):
                    t = f"成果物: {label_of(d, 'what')}"
                    hh = text_h(t, w - 30, 9.5) + 10
                    f.add(rect(x + 6, dy, w - 12, hh, fill=BG, stroke=BD, rx=4))
                    f.add(f'<path d="M{x + w - 18:.1f},{dy} V{dy + 8} H{x + w - 6:.1f}" fill="none" stroke="{BD}"/>')
                    f.text(x + 12, dy + 5, t, size=9.5, width=w - 30)
                    dy += hh + 6
            dmax = max(dmax, dy - y)
        y += dmax + 20
    H = y
    H += f.legend(0, H, [("diamond", "フェーズゲート"), ("box", "成果物（plan の deliverables）")])
    return f.wrap(W, H, "工程の流れ。" + "、".join(f"{p['wbs']} {label_of(p, 'task')}" for p in phases)
                  + " の順に進み、フェーズゲートと成果物を工程の下に示す。", purpose=purpose, detail=detail, fig_id="fig-phases")


def _month(v: Any) -> int | None:
    """'2027-03'・'2027-03-15'・'2028-01（日は TBD）' → 月の通し番号（年 × 12 + 月 - 1）。TBD は None。"""
    m = re.match(r"\s*(\d{4})-(\d{1,2})", str(v or ""))
    return int(m.group(1)) * 12 + int(m.group(2)) - 1 if m else None


def _ym(k: int) -> str:
    return f"{k // 12}-{k % 12 + 1:02d}"


def _master_phases(data: dict) -> tuple[list[dict], bool]:
    """大日程のフェーズ。master_schedule が無ければ WBS の一番上の階層から作る（戻り値の 2 つ目が True）。"""
    plan = data.get("plan") or {}
    ms = plan.get("master_schedule") if isinstance(plan, dict) else None
    gate_names = {norm(m.get("gate")): label_of(m, "name") for m in _as_list(plan.get("milestones") if isinstance(plan, dict) else None)
                  if isinstance(m, dict) and m.get("gate")}
    out = []
    if isinstance(ms, dict) and _as_list(ms.get("phases")):
        for p in _as_list(ms.get("phases")):
            if not isinstance(p, dict):
                continue
            s, e = _month(p.get("start")), _month(p.get("end"))
            g = norm(p.get("gate"))
            out.append({"id": norm(p.get("id")), "name": label_of(p, "name"), "s": s, "e": e,
                        "s_tbd": s is None, "e_tbd": e is None, "gate": g, "gate_name": gate_names.get(g, ""),
                        "status": norm(p.get("status")), "wbs": [str(w) for w in _as_list(p.get("wbs"))],
                        "why": [norm(x) for x in _as_list(p.get("inquiry")) + _as_list(p.get("question")) if norm(x)]})
        return out, False
    rows = _schedule(data)
    for r in rows:
        w = str(r["wbs"])
        if _depth(w) != 1:
            continue
        fam = [x for x in rows if str(x["wbs"]) == w or str(x["wbs"]).startswith(w + ".")]
        ss = [_month(x.get("start")) for x in fam]
        es = [_month(x.get("end")) for x in fam]
        s = min([v for v in ss if v is not None], default=None)
        e = None if (_month(r.get("end")) is None and any(v is None for v in es)) else max([v for v in es if v is not None] + ([s] if s is not None else []), default=None)
        gates = [x for x in fam if x.get("gate")]
        g = norm(gates[0].get("gate")) if gates else ""
        gname = gate_names.get(g, "")
        if gates and not gname:
            mm = re.search(r"[:：]\s*([^（(]+)", str(gates[0].get("task", "")))
            gname = mm.group(1).strip() if mm else ""
        why = sorted({norm(y) for x in fam for y in _as_list(x.get("inquiry")) + _as_list(x.get("question")) if norm(y)})
        out.append({"id": f"WBS-{w}", "name": label_of(r, "label", "task"), "s": s, "e": e, "s_tbd": s is None,
                    "e_tbd": e is None, "gate": g, "gate_name": gname, "status": norm(r.get("status")), "wbs": [w],
                    "why": why})
    return out, True


def fig_master_schedule(data: dict, *, doc_id: str, of=None, purpose=None, detail=None, today=None, dated=None) -> str:
    """大日程。列は 1 か月ごと（幅はそろえる）、行はフェーズで、期間を矢羽根で描く。
    日付が TBD の端は破線の矢羽根と「未決」の札。位置は並びの順で置いたもので期間を表さない。"""
    import datetime as _dt
    phases, from_wbs = _master_phases(data)
    if not phases:
        return missing("大日程", "plan.yaml に master_schedule も、WBS（schedule）の一番上の階層も無い")
    plan = data.get("plan") or {}
    ms = plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else {}
    # 里程標: milestones（name・date）と dates（what・date）
    stones, stones_tbd = [], []
    for m in _as_list(plan.get("milestones")) + _as_list(plan.get("dates")):
        if not isinstance(m, dict):
            continue
        nm = label_of(m, "name", "what")
        k = _month(m.get("date"))
        (stones if k is not None else stones_tbd).append((k, nm, norm(m.get("gate"))))
    known = [v for p in phases for v in (p["s"], p["e"]) if v is not None] + [k for k, _, _ in stones]
    a0 = _month(ms.get("from")) if ms.get("from") else (min(known) if known else None)
    a1 = _month(ms.get("to")) if ms.get("to") else (max(known) if known else None)
    has_axis = a0 is not None and a1 is not None and a1 >= a0
    nmon = (a1 - a0 + 1) if has_axis else len(phases)
    # TBD の端を並びの順で埋める（前のフェーズの終わりから、次に分かっている月までを等分）
    lo, hi = (a0, a1 + 1) if has_axis else (0, nmon)
    pos = []
    for i, p in enumerate(phases):
        s = p["s"] if p["s"] is not None else (pos[-1][1] if pos else lo)
        if p["e"] is not None:
            e = p["e"] + 1
        else:
            t, k = hi, len(phases) - i
            for j in range(i + 1, len(phases)):
                q = phases[j]
                if q["s"] is not None and q["s"] > s:
                    t, k = q["s"], j - i
                    break
                if q["e"] is not None and q["e"] + 1 > s:
                    t, k = q["e"] + 1, j - i + 1
                    break
            e = s + max(0.6, (t - s) / max(k, 1))
        pos.append((s, max(e, s + 0.6)))
    f = Fig("msched", doc_id)
    W, LW, RM = 980, 168, 12
    colw = (W - LW - RM) / nmon
    if colw < 40 and has_axis:
        W = min(1300, int(LW + RM + nmon * 40))
        colw = (W - LW - RM) / nmon

    def X(v: float) -> float:
        return LW + (v - lo) * colw

    f.text(0, 2, "大日程（フェーズごと・月単位）", size=14, weight=700)
    y = 28
    # 年の行と月の行
    if has_axis:
        k = a0
        while k <= a1:
            yr = k // 12
            k2 = min(a1, yr * 12 + 11)
            x1, x2 = X(k), X(k2 + 1)
            f.add(rect(x1, y, x2 - x1, 20, fill=BG3, stroke=BD, sw=1, rx=0))
            f.text((x1 + x2) / 2, y + 3, f"{yr} 年", size=10.5, weight=700, anchor="middle", width=max(x2 - x1 - 4, 30))
            k = k2 + 1
        for k in range(a0, a1 + 1):
            x1 = X(k)
            f.add(rect(x1, y + 20, colw, 20, fill=BG2, stroke=BD, sw=1, rx=0))
            f.text(x1 + colw / 2, y + 24, f"{k % 12 + 1}月" if colw >= 30 else f"{k % 12 + 1}", size=10,
                   anchor="middle", width=colw)
    else:
        f.add(rect(LW, y, W - LW - RM, 40, fill=BG3, stroke=BD, sw=1, rx=0))
        f.text((LW + W - RM) / 2, y + 12, "期間は未決（月の列を置けない）", size=10.5, weight=700, anchor="middle",
               width=W - LW - RM - 8)
    f.text(6, y + 24, "フェーズ", size=10, fill=M)
    y += 40
    top = y
    RH, BH = 40, 26
    rows_y = []
    for i, (p, (s, e)) in enumerate(zip(phases, pos)):
        tbd = p["s_tbd"] or p["e_tbd"]
        x1, x2 = X(s), X(e)
        gl = (f"{p['gate']} {p['gate_name']}" if p["gate_name"] and p["gate_name"] != p["gate"] else p["gate"]) if p["gate"] else ""
        gw = text_w(gl, 9.5) + 12 if gl else 0
        below = bool(gl) and x2 + 6 + gw > W - 2
        lab_h = text_h(p["name"], LW - 12, 10.5) + 12   # 行の見出しは名前だけ（フェーズの ID は読み手に要らない。ID を出すと名前に言い換えられて二重になる）
        rh = max(RH, lab_h) + (18 if below else 0)
        f.add(rect(0, y, W, rh, fill=BG if i % 2 == 0 else BG2, stroke=BD, sw=0.6, rx=0))
        # 左の列: フェーズの ID と名前（押すと詳細の行へ）
        f.add(f'<a href="#id-{esc(p["id"])}">')
        f.text(6, y + 5, p["name"], size=10.5, weight=700, width=LW - 12, link=False)
        f.add("</a>")
        cy = y + max(RH, lab_h) / 2
        d = min(10, (x2 - x1) / 3)
        notch = d if i > 0 else 0
        pts = (f"M{x1:.1f},{cy - BH / 2:.1f} H{x2 - d:.1f} L{x2:.1f},{cy:.1f} L{x2 - d:.1f},{cy + BH / 2:.1f} "
               f"H{x1:.1f} L{x1 + notch:.1f},{cy:.1f} Z")
        fill = f"color-mix(in srgb,{WARN} 8%,{BG})" if tbd else f"color-mix(in srgb,{AC} {30 if i % 2 == 0 else 20}%,{BG})"
        stroke = WARN if tbd else AC
        dash = ' stroke-dasharray="5 4"' if tbd else ""
        tl = (f"{p['name']}: {_ym(int(s)) if not p['s_tbd'] else 'TBD'} 〜 "
              f"{_ym(int(e) - 1) if not p['e_tbd'] else 'TBD'}" + (f"（未決: {'・'.join(p['why'])}）" if p["why"] else ""))
        f.add(f'<a href="#id-{esc(p["id"])}"><g><title>{esc(tl)}</title><path d="{pts}" fill="{fill}" stroke="{stroke}" '
              f'stroke-width="1.4"{dash}/></g></a>')
        inner = x2 - x1 - d - notch - 8
        if inner >= 24 and text_h(p["name"], inner, 10) <= BH - 4:
            th = text_h(p["name"], inner, 10)
            f.text(x1 + notch + 4 + inner / 2, cy - th / 2, p["name"], size=10, weight=700, width=inner, anchor="middle")
        if tbd:
            f.add(tag(min(x2, W - 4), cy - BH / 2 - 9, "未決"))
        elif p["status"] == "仮":
            f.add(tag(min(x2, W - 4), cy - BH / 2 - 9, "仮", color=M))   # style.yaml marks.tentative: 灰
        if gl:   # フェーズゲートの札（矢羽根の右端の外。入らなければ下の行に右寄せ）
            gx, gy = (x2 + 6, cy - 9) if not below else (W - 2 - gw, cy + BH / 2 + 3)
            f.add(f'<polygon points="{gx + 5:.1f},{gy + 2:.1f} {gx + 9:.1f},{gy + 8:.1f} {gx + 5:.1f},{gy + 14:.1f} '
                  f'{gx + 1:.1f},{gy + 8:.1f}" fill="{T}"/>')
            f.text(gx + 12, gy + 1, gl, size=9.5, weight=700, width=gw)
        rows_y.append(y)
        y += rh
    # 里程標（下の段にまとめる）
    lanes_end: list[float] = []
    if stones and has_axis:
        f.add(rect(0, y, W, 4, fill=BD, stroke=BD, sw=0, rx=0))
        y += 8
        f.text(6, y + 4, "里程標", size=10, fill=M)
        placed = []
        for k, nm, g in sorted(stones):
            if k < a0 or k > a1:
                continue
            cx = X(k) + colw / 2
            lab = f"{nm}（{_ym(k)}）"
            tw = text_w(lab, 9.5)
            lx = cx - 6 if cx + 8 + tw <= W - 2 else cx - 8 - tw
            ln = 0
            while ln < len(lanes_end) and lanes_end[ln] > lx - 6:
                ln += 1
            if ln == len(lanes_end):
                lanes_end.append(0)
            lanes_end[ln] = lx + tw + 6
            placed.append((cx, lx, ln, lab, tw))
        for cx, lx, ln, lab, tw in placed:   # 札ごとの幅（前は最後の札の幅を使っていて、長い札が折り返して重なった）
            yy = y + ln * 18
            f.add(f'<line x1="{cx:.1f}" y1="{top:.1f}" x2="{cx:.1f}" y2="{yy + 2:.1f}" stroke="{T}" stroke-width=".6" '
                  f'stroke-dasharray="2 3" opacity=".5"/>')
            f.add(f'<polygon points="{cx:.1f},{yy:.1f} {cx + 6:.1f},{yy + 6:.1f} {cx:.1f},{yy + 12:.1f} {cx - 6:.1f},{yy + 6:.1f}" '
                  f'fill="{T}"/>')
            if cx + 8 + tw <= W - 2:
                f.text(cx + 8, yy, lab, size=9.5, width=tw + 4)
            else:   # 右端に入らなければ◆の左に
                f.text(cx - 8, yy, lab, size=9.5, width=tw + 4, anchor="end")
        y += max(1, len(lanes_end)) * 18 + 4
    # 今月の縦の線（作った日の月）
    td = today or _dt.date.today()
    tk = td.year * 12 + td.month - 1
    if has_axis and a0 <= tk <= a1:
        tx = X(tk) + colw / 2
        mark = dated or (lambda s: s)   # 作った日で変わる今月の線を囲む印（案件概要は作り直しの検査で比べない。tools/onboarding.py）
        f.add(mark(f'<line x1="{tx:.1f}" y1="{top - 40:.1f}" x2="{tx:.1f}" y2="{y:.1f}" stroke="{NG}" stroke-width="1.6"/>'
                   + tag(tx + text_w("今月", 9.5) / 2 + 5, top - 58, "今月", color=NG)))
    elif has_axis and dated:
        f.add(dated(""))   # 期間の外でも同じ場所に印を置く（月が期間に入ったときに、印の外の改行だけが違わないように）
    H = y + 8
    H += f.legend(0, H, [("box", "フェーズの期間（矢羽根）"), ("tbd", "日付が未決（破線・橙）"), ("dec", "フェーズゲート・里程標（◆）")], width=W)
    notes = []
    if any(p["status"] == "仮" and not (p["s_tbd"] or p["e_tbd"]) for p in phases):
        notes.append("「仮」の札は status が 仮 のフェーズ（月は入っているが承認前）")
    if from_wbs:
        notes.append("大日程は WBS の一番上の作業から作った（フェーズの期間は、その下の作業の始まりと終わりの最小と最大の月）")
    tbd_ph = [p for p in phases if p["s_tbd"] or p["e_tbd"]]
    if tbd_ph and len(tbd_ph) == len(phases) and not any(p["s"] is not None or p["e"] is not None for p in phases):
        notes.append("期間は未決。矢羽根は並びの順に等幅で置いたもので、長さと位置は期間を表さない")
    elif tbd_ph:
        notes.append("期間が未決のフェーズ（" + "・".join(nid(p["name"], p["id"]) for p in tbd_ph) + "）の破線の矢羽根は、前後の分かっている月の間を"
                     "並びの順に等分して置いた。長さと位置は期間を表さない")
    why = sorted({w for p in tbd_ph for w in p["why"]})
    if why:
        notes.append("日付を止めている問合せ・未決: " + keep_ids(why))
    if stones_tbd:
        notes.append("日付が TBD の里程標（図に出していない）: " + "・".join(nm for _, nm, _ in stones_tbd))
    outside = f"作った日の月（{td.year}-{td.month:02d}）は表の期間の外のため、今月の線は出していない"
    if has_axis and not (a0 <= tk <= a1):
        notes.append(outside)
    label = ("大日程。" + (f"{_ym(a0)} から {_ym(a1)} までの {nmon} か月。" if has_axis else "期間は未決。")
             + "フェーズは " + "→".join(p["name"] for p in phases) + "。")
    out = f.wrap(W, H, label, purpose=purpose, detail=detail, notes=notes, fig_id="fig-master-schedule")
    if dated and outside in notes:   # 期間の外の注記も作った日で変わる（見直し 7eb0726f の G）。今月の線と同じ印で囲む
        p_note = f'<p class="fig-note">{_linkify_html(outside)}</p>\n'   # 後ろの改行も印の中（期間に入ると行ごと無くなる）
        assert p_note in out, "大日程の注記の形が変わった（印で囲めない）"
        out = out.replace(p_note, dated(p_note), 1)
    return out


def fig_gantt(data: dict, *, doc_id: str, of=None, purpose=None, detail=None, max_rows: int = 36) -> str:
    rows = [r for r in _schedule(data) if _depth(r["wbs"]) <= 2]
    if not rows:
        return missing("線表", "plan.yaml に schedule（WBS）が無い")
    num, tbd, esids = _effort(data)
    by_w = {str(r["wbs"]): r for r in rows}
    dated = [r for r in rows if _date(r.get("start")) and _date(r.get("end"))]
    date_mode = len(dated) >= 0.6 * len(rows)
    start: dict[str, float] = {}
    end: dict[str, float] = {}
    unknown: set[str] = set()
    if date_mode:
        d0 = min(_date(r["start"]) for r in dated)
        for r in rows:
            w = str(r["wbs"])
            s, e = _date(r.get("start")), _date(r.get("end"))
            if s and e:
                start[w], end[w] = (s - d0).days, (e - d0).days
            else:
                unknown.add(w)
        unit = "日（暦日）"
    else:
        import estimate as _est
        dpm = _est.days_per_month(data.get("estimate") or {})
        unit = f"人日（下段は換算人月 = 人日÷{dpm:g}。工数の累計の目安）"
        children: dict[str, list[str]] = {}
        for r in rows:
            w = str(r["wbs"])
            if _depth(w) == 2:
                children.setdefault(w.split(".")[0], []).append(w)
        visiting: set[str] = set()

        def length(w: str) -> float:
            if _depth(w) == 1 and children.get(w):
                return 0.0
            v = num.get(w, 0.0)
            if v <= 0:
                if tbd.get(w) or not re.search(r"里程標|フェーズゲート|関門", str(by_w[w].get("task", ""))):
                    unknown.add(w)
                    return 0.0
            return v

        def st(w: str) -> float:
            if w in start:
                return start[w]
            if w in visiting:
                return 0.0
            visiting.add(w)
            r = by_w[w]
            aft = [str(a) for a in _as_list(r.get("after"))]
            ends = [fin(a) for a in aft if a in by_w or a.split(".")[0] in by_w]
            if ends:
                s = max(ends)
            elif _depth(w) == 2:
                ph = w.split(".")[0]
                sibs = [c for c in children.get(ph, []) if c != w and _as_list(by_w[c].get("after"))]
                s = min((st(c) for c in sibs), default=st(ph) if _as_list(by_w[ph].get("after")) else 0.0)
            else:
                kids = [c for c in children.get(w, []) if _as_list(by_w[c].get("after"))]
                s = min((st(c) for c in kids), default=0.0)
            start[w] = s
            visiting.discard(w)
            return s

        def fin(w: str) -> float:
            if w not in by_w:
                w = w.split(".")[0]
                if w not in by_w:
                    return 0.0
            if w in end:
                return end[w]
            s = st(w)
            if _depth(w) == 1 and children.get(w):
                e = max([fin(c) for c in children[w]] + [s])
            else:
                e = s + length(w)
            end[w] = e
            return e

        for r in rows:
            fin(str(r["wbs"]))
    total = max(end.values() or [1.0]) or 1.0
    out = []
    chunks = [rows[i:i + max_rows] for i in range(0, len(rows), max_rows)]
    for ci, chunk in enumerate(chunks):
        f = Fig("gantt", doc_id)
        W, LW = 980, 330
        PW = W - LW - 60
        sc = PW / total
        f.text(0, 4, "線表（WBS の 2 階層目まで）" + (f" {ci + 1}/{len(chunks)}" if len(chunks) > 1 else ""),
               size=14, weight=700)
        if not date_mode:
            f.add(tag(W, 4, "仮: 日付が TBD のため長さは工数の比"))
        y0 = 54

        def lab(r: dict) -> str:
            return f"{label_of(r, 'task')}（{r['wbs']}）"   # 名前が主、WBS の番号は従

        rh = [max(20.0, text_h(lab(r), LW - 24 - (0 if _depth(str(r["wbs"])) == 1 else 14), 10) + 8) for r in chunk]
        bottom = y0 + sum(rh)
        step = _nice(total / 6)
        v = 0.0
        while v <= total + 1e-6:
            x = LW + v * sc
            f.add(f'<line x1="{x:.1f}" y1="{y0 - 6}" x2="{x:.1f}" y2="{bottom:.1f}" stroke="{BD}" stroke-dasharray="2 4"/>')
            f.add(f'<text x="{x:.1f}" y="{y0 - 10}" font-size="9" text-anchor="middle" fill="{M}">{v:g}</text>')
            if not date_mode:
                f.add(f'<text x="{x:.1f}" y="{y0 - 1}" font-size="8" text-anchor="middle" fill="{M}">{v / dpm:.2f}</text>')
            v += step
        f.add(f'<text x="{LW + PW:.1f}" y="{y0 - 24}" font-size="9" text-anchor="end" fill="{M}">{esc(unit)}</text>')
        y = y0
        for r, hgt in zip(chunk, rh):
            w = str(r["wbs"])
            top = _depth(w) == 1
            if top:
                f.add(rect(0, y, W, hgt, fill=BG3, stroke="none", rx=0))
            f.add(f'<a href="#id-WBS-{esc(w)}">')
            f.text(4 + (0 if top else 14), y + 4, lab(r), size=10, weight=700 if top else 400,
                   width=LW - 24 - (0 if top else 14), link=False, title=f"{w} {full_of(r, 'task')}")
            f.add("</a>")
            s, e = start.get(w, 0.0), end.get(w, 0.0)
            x = LW + s * sc
            c = y + hgt / 2
            if w in unknown:
                f.add(rect(x, c - 6, 46, 12, fill=f"url(#hz{f.uid})", stroke=WARN, rx=2, sw=1))
                f.add(f'<text x="{x + 50:.1f}" y="{c + 4:.1f}" font-size="9" fill="{WARN}">TBD</text>')
            elif e - s <= 0:
                f.add(f'<path d="M{x},{c - 7:.1f} L{x + 7},{c:.1f} L{x},{c + 7:.1f} L{x - 7},{c:.1f} Z" fill="{AC}"/>')
            elif top:
                f.add(f'<path d="M{x:.1f},{c + 5:.1f} V{c - 4:.1f} H{x + (e - s) * sc:.1f} V{c + 5:.1f}" fill="none" stroke="{T}" stroke-width="2.2"/>')
            else:
                f.add(rect(x, c - 6, max((e - s) * sc, 2), 12, fill=AC, stroke="none", rx=2))
                if num.get(w):
                    f.add(f'<text x="{x + (e - s) * sc + 4:.1f}" y="{c + 4:.1f}" font-size="9" fill="{M}">{num[w]:g}</text>')
            if r.get("gate"):
                gx = LW + e * sc
                f.add(f'<path d="M{gx},{c - 8:.1f} L{gx + 8},{c:.1f} L{gx},{c + 8:.1f} L{gx - 8},{c:.1f} Z" fill="{AC}" stroke="{BG}"/>')
                f.add(f'<text x="{gx + 11:.1f}" y="{c + 4:.1f}" font-size="9.5" font-weight="700" fill="{AC}">{esc(r["gate"])}</text>')
            y += hgt
        H = bottom + 14
        H += f.legend(0, H, [("fill:" + AC, "作業（長さは工数）"), ("diamond", "里程標・フェーズゲート"), ("hatch", "工数 TBD")])
        notes = []
        if not date_mode:
            notes.append("日付の多くが TBD のため、長さは見積の工数の比、並びは作業の前後関係だけから置いた仮の線表。"
                         "前の作業の無い作業は工程の始まりに並べた（並行に進むとは限らない）")
        if len(chunks) > 1:
            f.omitted.append(f"残りの行は続きの図（全 {len(rows)} 行）")
        if any(_depth(str(r["wbs"])) > 2 for r in _schedule(data)):
            f.omitted.append("3 階層目の WBS")
        out.append(f.wrap(W, H, f"線表。WBS {len(chunk)} 行を、{unit}の目盛りで横棒にした。フェーズゲートは菱形。",
                          purpose=purpose if ci == 0 else None, detail=detail, notes=notes,
                          fig_id=f"fig-gantt-{ci + 1}"))
    return "".join(out)


def _nice(v: float) -> float:
    import math
    if v <= 0:
        return 1.0
    p = 10 ** math.floor(math.log10(v))
    for m in (1, 2, 5, 10):
        if v <= m * p:
            return m * p
    return 10 * p


# ════════════════════════════════════════════════════════════
# 7. 見積の内訳（開発の工数・費用〈初期と月額〉・年数での総額）
# ════════════════════════════════════════════════════════════
COST_CATS = [("クラウド利用料", AC), ("SaaS/ライセンス", INFO), ("保守運用", OK), ("回線/通信", WARN), ("その他", M)]
COST_ENVS = ("本番", "検証", "開発", "PoC")


def _cat_of(c: dict) -> str:
    s = norm(c.get("category"))
    for k, _ in COST_CATS:
        if s == k or s.replace("・", "/") == k:
            return k
    if re.search(r"クラウド", s):
        return "クラウド利用料"
    if re.search(r"SaaS|ライセンス", s, re.I):
        return "SaaS/ライセンス"
    if re.search(r"保守|運用", s):
        return "保守運用"
    if re.search(r"回線|通信", s):
        return "回線/通信"
    return "その他"


def yen(v: float) -> str:
    return f"{v:,.0f} 円"


def cost_summary(data: dict) -> dict:
    """費用（costs）を初期・月額に分けて足す。行の金額は千円で切り上げる。年額は 12 で割って（千円で切り上げ）月額の棒にし、
    年の総額は月額 × 12 と年額の和（run_year）で数える。dev は PJ 計画書の開発の金額（工程ごとに切り上げた和）。返り値:
    {rows, init: {env: {cat: 円}}, month: {...}, run_year, tbd: [ID], prov: {(kind, env, cat)}, years, day_rate, dev, phases}"""
    import estimate as _est   # 金額の切り上げと 1 人日の単価（method.day_rate、無ければ単金が 1 つにそろうときの日割り）
    est = data.get("estimate") or {}
    cb = est.get("cost_basis") or {}
    fx = cb.get("fx") if isinstance(cb.get("fx"), dict) else (est.get("assumptions") or {}).get("fx")
    run_year = 0
    rows = [c for c in _as_list(est.get("costs")) if isinstance(c, dict)]
    init: dict[str, dict[str, float]] = {}
    month: dict[str, dict[str, float]] = {}
    tbd: list[str] = []
    prov: set[tuple[str, str, str]] = set()
    for c in rows:
        a = _est.cost_yen(c, fx)
        env = norm(c.get("env")) or "（環境なし）"
        cat = _cat_of(c)
        k = norm(c.get("kind"))
        if a is None:
            tbd.append(str(c.get("id")))
            continue
        if k.startswith("初期"):
            tgt, key = init, "初期"
        elif k.startswith("年"):
            run_year += a
            tgt, key, a = month, "月額", _est.ceil_yen(a / 12)
        else:
            run_year += a * 12
            tgt, key = month, "月額"
        tgt.setdefault(env, {})
        tgt[env][cat] = tgt[env].get(cat, 0.0) + a
        if norm(c.get("status")) != "確定":
            prov.add((key, env, cat))
    years = cb.get("years") if isinstance(cb.get("years"), (int, float)) else 5
    rate = _est.day_rate(est)
    phases = _est.plan_by_phase(est, data.get("plan"))
    return {"rows": rows, "init": init, "month": month, "run_year": run_year, "tbd": tbd, "prov": prov, "years": years,
            "day_rate": rate, "dev": sum(r["amount"] for r in phases) if rate else None,
            "phases": {r["no"]: r["amount"] for r in phases} if rate else {}, "basis": cb}


def fig_estimate(data: dict, *, doc_id: str, of=None, purpose=None, detail=None, level: int = 1,
                 years: int | None = None) -> str:
    est = data.get("estimate")
    items = _items(est)
    cs = cost_summary(data) if est else {"rows": []}
    import estimate as _est
    if not items and not cs["rows"]:
        return missing("見積の内訳", "estimate.yaml に items（ES）も costs（CT）も無い")
    f = Fig("est", doc_id)
    W, LW = 980, 300
    method = (est or {}).get("method") or {}
    f.text(0, 4, "見積の内訳（開発の金額・費用・総額）", size=14, weight=700)
    y = 36
    notes: list[str] = []
    # (a) 開発の金額（工程ごと）。客先向けの文書なので人日は出さない（人日と金額が並ぶと単金が割り出せる。オーナー指摘 2026-12-20・決定 96）
    num, tbd, _ = _effort(data)
    names = {str(r["wbs"]): r for r in _schedule(data)}
    rate = cs.get("day_rate") if est else None
    keys = sorted({k for k in list(num) + list(tbd) if _depth(k) <= level and re.match(r"^\d", k) and (num.get(k) or tbd.get(k))},
                  key=lambda k: [int(x) if x.isdigit() else 0 for x in k.split(".")])
    tot = (cs.get("dev") or 0) if rate else 0
    # 金額は PJ 計画書の表と同じ数え方（一番上の段は plan_by_phase、下の段はその行の人日を千円で切り上げる）
    money = {k: ((cs.get("phases") or {}).get(k, 0) if _depth(k) == 1 else _est.ceil_yen(num.get(k, 0.0) * rate)) for k in keys} if rate else {}
    if items:
        f.text(0, y, "(a) 開発の金額（工程ごと・円・税抜）", size=12, weight=700)
        if is_tbd(method.get("status")) or "案" in str(method.get("status", "")):
            f.add(tag(W, y, "案: " + norm(method.get("status"))))
        y += 24
        if not rate:
            y += f.text(14, y, "開発の金額はまだ決まっていない（決まったら工程ごとの金額を示す）", size=10.5, fill=M, width=W) + 8
        else:
            PW = W - LW - 200
            mx = max([money[k] for k in keys] + [1])
            for k in keys:
                v = money[k]
                n_t = tbd.get(k, 0)
                lab = label_of(names.get(k), "task")
                rh = max(26.0, text_h(lab, LW - 10, 10.5) + 10)
                f.text(0, y + 5, lab, size=10.5, weight=700 if _depth(k) == 1 else 400, width=LW - 10, title=full_of(names.get(k), "task"))
                c = y + rh / 2
                bw = PW * v / mx
                if v > 0:
                    f.add(rect(LW, c - 9, bw, 18, fill=AC, stroke="none", rx=2))
                vl = yen(v) if v else "0"
                f.add(f'<text x="{LW + bw + 6:.1f}" y="{c + 4:.1f}" font-size="10.5" font-weight="700" fill="{T}">{vl}</text>')
                if n_t:
                    tx = LW + bw + 12 + text_w(vl, 10.5)
                    f.add(rect(tx, c - 8, 52, 16, fill=f"url(#hz{f.uid})", stroke=WARN, rx=2, sw=1))
                    f.add(f'<text x="{tx + 58:.1f}" y="{c + 4:.1f}" font-size="9.5" fill="{WARN}">金額が未定 {n_t} 件</text>')
                y += rh
            f.add(f'<line x1="0" y1="{y + 4}" x2="{W}" y2="{y + 4}" stroke="{T}" stroke-width="1.2"/>')
            f.text(0, y + 10, f"開発の金額の合計 {yen(tot)}（税抜。金額が未定の作業は含まない）", size=11.5, weight=700)
            y += 42
            y += f.legend(0, y, [("fill:" + AC, "開発の金額"), ("hatch", "金額が未定の作業")]) + 10
        if level < 3:
            f.omitted.append(f"{level + 1} 階層目より下の作業ごとの金額")
    # (b) 費用: 初期と月額。環境ごとの行に、分類ごとの積み上げ
    if not cs["rows"]:
        notes.append("クラウド利用料などの費用の記載が無い（見積に費用を書くと出る）")
    else:
        cb = cs["basis"]
        cur = norm(cb.get("currency")) or "円（税抜）"
        f.text(0, y, f"(b) 費用（{cur}。初期は一度だけ、月額は毎月。年額は 12 で割って月額にそろえた。金額は千円で切り上げ）", size=12, weight=700,
               width=W)
        y += 24
        ELW = 120
        PW = W - ELW - 150
        for key, tbl in (("初期費用", cs["init"]), ("月額（ランニング）", cs["month"])):
            envs = sorted(tbl, key=lambda e: (COST_ENVS.index(e) if e in COST_ENVS else 9, e))
            f.text(0, y, key, size=11, weight=700)
            y += 20
            if not envs:
                y += f.text(14, y, "この区分の行が無い", size=10, fill=M) + 6
                continue
            mx = max(sum(v.values()) for v in tbl.values()) or 1
            for env in envs:
                vals = tbl[env]
                f.text(14, y + 4, env, size=10.5, weight=700, width=ELW - 18)
                x = ELW
                for cat, col in COST_CATS:
                    a = vals.get(cat, 0.0)
                    if a <= 0:
                        continue
                    w = PW * a / mx
                    pv = (key[:2] if key.startswith("初期") else "月額", env, cat) in cs["prov"]
                    f.add(f"<g><title>{esc(f'{env} {cat} {yen(a)}' + ('（仮を含む）' if pv else ''))}</title>"
                          + rect(x, y, max(w, 1.5), 20, fill=f"color-mix(in srgb,{col} 62%,{BG})",
                                 stroke=WARN if pv else BG, dash=pv, rx=0, sw=1.2) + "</g>")
                    if w > text_w(yen(a), 9) + 8:
                        f.add(f'<text x="{x + w / 2:.1f}" y="{y + 14}" font-size="9" font-weight="700" text-anchor="middle" '
                              f'fill="{T}">{yen(a)}</text>')
                    x += w
                f.add(f'<text x="{x + 6:.1f}" y="{y + 14}" font-size="10.5" font-weight="700" fill="{T}">'
                      f'{esc(yen(sum(vals.values())))}</text>')
                y += 26
            allv = sum(sum(v.values()) for v in tbl.values())
            f.text(14, y, f"合計 {yen(allv)}" + ("／月" if key.startswith("月額") else ""), size=10.5, weight=700, fill=M)
            y += 24
        lg = [("fill:" + f"color-mix(in srgb,{c} 62%,var(--bg))", k) for k, c in COST_CATS]
        y += f.legend(0, y, lg + [("tbd", "仮を含む（status が 仮）")]) + 8
        if cs["tbd"]:
            notes.append(f"金額が無い費用の行（足していない）: {'・'.join(cs['tbd'])}")
        fx = cb.get("fx")
        if isinstance(fx, dict):
            notes.append("為替の前提: " + "・".join(f"{k} {v}" for k, v in fx.items()))
        elif any(re.search(r"USD|ドル|\$", f"{c.get('basis', '')} {c.get('unit_price', '')}") for c in cs["rows"]):
            notes.append("ドル建ての行があるが、為替の前提（cost_basis.fx）が無い")
        # (c) 年数での総額
        yrs = years or cs["years"]
        ini = sum(sum(v.values()) for v in cs["init"].values())
        run = cs["run_year"] * yrs
        dev = cs["dev"]
        parts = [("初期費用", ini, BD2)] + ([("開発", dev, AC)] if dev else []) + [
            (f"ランニング（月額 × 12 × {yrs} 年）", run, INFO)]
        total = sum(v for _, v, _ in parts)
        if total > 0:
            f.text(0, y, f"(c) {yrs} 年の総額（初期 + 開発 + 月額 × 12 × {yrs} 年）: {yen(total)}", size=12, weight=700)
            y += 24
            x = 0.0
            PW2 = W - 4
            for name, v, col in parts:
                w = PW2 * v / total
                f.add(f"<g><title>{esc(f'{name} {yen(v)}')}</title>"
                      + rect(x, y, max(w, 1.5), 24, fill=f"color-mix(in srgb,{col} 45%,{BG})", stroke=BG, rx=0) + "</g>")
                lab = f"{name} {yen(v)}"
                if w > text_w(lab, 9.5) + 8:
                    f.add(f'<text x="{x + w / 2:.1f}" y="{y + 16}" font-size="9.5" font-weight="700" text-anchor="middle" '
                          f'fill="{T}">{esc(lab)}</text>')
                x += w
            y += 30
            y += f.text(0, y, "　".join(f"{n}: {yen(v)}" for n, v, _ in parts), size=10, fill=M, width=W) + 8
            if not dev:
                notes.append("開発の金額は総額に入れていない（開発の金額がまだ決まっていない）")
    label = ((f"見積の内訳。開発の金額を工程ごとに横棒で示す（合計 {yen(tot)}）。" if tot else "見積の内訳。開発の金額はまだ決まっていない。")
             + (f"費用 {len(cs['rows'])} 行を初期と月額に分け、環境ごとに分類の積み上げで示す。" if cs["rows"] else
                "費用の行は無い。"))
    return f.wrap(W, y + 4, label, purpose=purpose, detail=detail, notes=notes, fig_id=f"fig-estimate-{level}")


# ════════════════════════════════════════════════════════════
# 8. リスクの地図
# ════════════════════════════════════════════════════════════
def fig_risks(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    items = _items(data.get("risks"))
    risks = [r for r in items if str(r.get("impact", "")) in _LV and str(r.get("likelihood", "")) in _LV]
    rest = [r for r in items if r not in risks]
    if not risks:
        return missing("リスクの地図", "risks.yaml に impact・likelihood（高・中・低）のある行が無い")
    f = Fig("risk", doc_id)
    W, LW, TH = 980, 90, 40
    cw = (W - LW) / 3
    f.text(0, 4, "リスクの地図（影響 × 起こりやすさ）", size=14, weight=700)
    for r in risks:
        r["_title"] = full_of(r, "text")
    y = _grid3(f, risks, "impact", "likelihood",
               lambda r: nid(label_of(r, "text"), r.get("id")), tint=NG)
    for r in risks:
        r.pop("_title", None)
    for j in range(3):
        f.text(LW + j * cw + cw / 2, TH - 8, ["低", "中", "高"][j], size=12, weight=700, anchor="middle")
    f.text(W - 4, 8, "起こりやすさ →", size=10, fill=M, anchor="end")
    f.add(f'<text x="14" y="{(TH + y) / 2:.1f}" font-size="10" fill="{M}" '
          f'transform="rotate(-90 14 {(TH + y) / 2:.1f})" text-anchor="middle">影響 →</text>')
    y += 10
    if rest:
        y += f.text(0, y, f"地図に置かない行（{len(rest)}）: " + "・".join(f"{r.get('id')}（{r.get('kind', '')}）" for r in rest),
                    size=10, fill=M, width=W) + 8
    nolab = sum(1 for r in risks if not norm(r.get("label")))
    notes = ["札にマウスを載せると、リスクの文を全文で出す"]
    if nolab:
        notes.append(f"札は ID だけ（{nolab} 件。短い名前を書き足すと ID の後に出す）")
    return f.wrap(W, y, f"リスクの地図。影響（縦: 高・中・低）と起こりやすさ（横）の 3 × 3 のます目に、リスク {len(risks)} 件を置いた。"
                  f"右上ほど重い。", purpose=purpose, detail=detail, notes=notes, fig_id="fig-risks")


# ════════════════════════════════════════════════════════════
# 9. RFP の対応の網羅
# ════════════════════════════════════════════════════════════
COVER = [("req", "要件へ", OK), ("reqq", "要件へ（問合せあり）", f"color-mix(in srgb,{OK} 45%,{WARN})"),
         ("inq", "問合せだけ", WARN), ("out", "対象外（理由あり）", BD2), ("none", "行き先なし", NG)]


def cover_of(item: dict) -> str:
    rt = item.get("route")
    if isinstance(rt, dict):
        if rt.get("out_of_scope"):
            return "out"
        to = [str(x) for x in _as_list(rt.get("to"))]
        if not to:
            return "none"
        inq = [x for x in to if re.match(r"^(INQ|Q)-", x)]
        if len(inq) == len(to):
            return "inq"
        return "reqq" if inq else "req"
    return "none"


def fig_rfp(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    items = _items(data.get("rfp-items"))
    if not items:
        return missing("RFP の対応の網羅", "rfp-items.yaml に items（RFP）が無い")
    f = Fig("rfp", doc_id)
    W = 980
    col = {k: c for k, _, c in COVER}
    f.text(0, 4, f"RFP の対応の網羅（{len(items)} 項目）", size=14, weight=700)
    kinds: dict[str, list[dict]] = {}
    for it in items:
        kinds.setdefault(str(it.get("kind", "（種別なし）")), []).append(it)
    y, LW = 36, 110
    PW = W - LW - 60
    for kd, its in kinds.items():
        hk = f.text(0, y + 3, f"{kd}（{len(its)}）", size=10.5, weight=700, width=LW - 6)
        x = LW
        for key, lab, c in COVER:
            n = sum(1 for i in its if cover_of(i) == key)
            if not n:
                continue
            w = PW * n / len(its)
            f.add(rect(x, y, w, 18, fill=c, stroke=BG, rx=0, sw=1))
            if w > 22:
                f.add(f'<text x="{x + w / 2:.1f}" y="{y + 13}" font-size="10" font-weight="700" text-anchor="middle" fill="#fff">{n}</text>')
            x += w
        y += max(26, hk + 10)
    y += 4
    lg_items = [("fill:" + c, f"{lab}（{sum(1 for i in items if cover_of(i) == k)}）") for k, lab, c in COVER]
    y += f.legend(0, y, lg_items) + 14
    f.text(0, y, "項目ごと（押すと RFP 対応表の行へ）", size=11, weight=700)
    y += 20
    per = 5   # 名前（label か文の全文）を出す。ID だけのチップは作らない
    cw = (W - 4) / per
    rows = [items[i:i + per] for i in range(0, len(items), per)]
    for row in rows:
        labs = [nid(label_of(it, "text"), it.get("id")) for it in row]
        chh = max([22.0] + [text_h(s, cw - 14, 10) + 8 for s in labs])
        for i, (it, s) in enumerate(zip(row, labs)):
            x = i * cw
            c = col[cover_of(it)]
            f.add(f'<a href="#id-{esc(it.get("id"))}"><g><title>{esc(full_of(it, "text"))}</title>'
                  + rect(x, y, cw - 4, chh, fill=f"color-mix(in srgb,{c} 22%,{BG})", stroke=c, rx=3) + "</g></a>")
            f.text(x + (cw - 4) / 2, y + 4, s, size=10, width=cw - 14, anchor="middle", link=False)
        y += chh + 4
    H = y + 8
    notes = ["区分は RFP 項目の行き先から: 対象外とされていれば対象外、行き先が問合せ（INQ・Q）だけなら問合せだけ、"
             "要望や要件を指していれば要件へ（問合せも指していれば「問合せあり」）。ます目にマウスを載せると項目の文を全文で出す"]
    return f.wrap(W, H, f"RFP の対応の網羅。{len(items)} 項目を種別ごとの帯グラフと、項目ごとのます目で示す。"
                  + "、".join(f"{lab} {sum(1 for i in items if cover_of(i) == k)} 件" for k, lab, _ in COVER) + "。",
                  purpose=purpose, detail=detail, notes=notes, fig_id="fig-rfp")
# ════════════════════════════════════════════════════════════
# 組み込み口
# ════════════════════════════════════════════════════════════
# ════════════════════════════════════════════════════════════
# 10. PJ の運営: エスカレーションの流れ・文書のレビューの流れ（plan.yaml の management。tools/pj_manage.py）
# ════════════════════════════════════════════════════════════
def _who(v: Any) -> str:
    return reader("・".join(norm(x) for x in v) if isinstance(v, list) else norm(v))


def fig_escalation(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """エスカレーションを体制図の配置に重ねる（オーナー 2026-12-20 昼）。左に発注元・右に開発側の区画、上から 決める人・窓口と PM・担当 の段。
    上げる道を番号つきの矢印で引き、矢印の脇に上げるまでの時間と判断の基準を書く。上げる道に出ない人は段ごとに「ほか N」の薄い箱にまとめる。"""
    import pj_manage as PM
    idx = _sh_index(data)
    em = PM.escalation_org(data.get("plan") or {}, data.get("stakeholders"), side_of=side_of,
                           name=lambda k: _role_short(idx[k]) if k in idx else _who(k))   # 人は体制図と同じ短い呼び名
    if not em["edges"]:
        return missing("エスカレーションの流れ", "PJ の運営のエスカレーションに、誰から・誰への段が無い")
    f = Fig("esc", doc_id)
    sides, tiers = em["sides"], em["tiers"]
    W, GUT, G = 980, 86, 160
    PW = (W - GUT - G * (len(sides) - 1)) / len(sides)
    CW = min(210.0, PW - 16)
    LW = G - 20   # 区画の間に置く札の幅
    VW = min(170.0, PW / 2 - 10)   # 区画の中の縦の矢印の脇の札の幅
    px = {sd: GUT + i * (PW + G) for i, sd in enumerate(sides)}
    tint = {"開発側": AC, "発注元の取引先": INFO, "関係する外部": M}
    f.text(0, 4, "エスカレーションの流れ（体制図の並びに、上げる道を重ねる）", size=14, weight=700)

    def lab(e: dict) -> tuple[str, str]:
        return f"{circled(e['no'])} {e['within'] or '時間が未定'}", f"判断の基準: {e['when'] or '未定'}"

    def lab_h(e: dict, w: float) -> float:
        a, b = lab(e)
        return text_h(a, w, 10.5) + text_h(b, w, 10) + 8

    by_cell: dict[tuple[str, int], list[dict]] = {}
    for n in em["nodes"]:
        by_cell.setdefault((n["side"], n["tier"]), []).append(n)
    # 段ごとの高さ
    rh = {}
    for tr in tiers:
        hs = [46.0]
        for sd in sides:
            for n in by_cell.get((sd, tr), []):
                hs.append(box_need(n["label"], CW, size=11.5) + 4)
            if em["others"].get((sd, tr)):
                hs.append(box_need(f"ほか {len(em['others'][(sd, tr)])}", PW - CW - 32, size=10.5, sub="体制図を参照") + 4)
        rh[tr] = max(hs)
    gap_y = max(64.0, max(lab_h(e, min(LW, VW)) for e in em["edges"]) + 28)
    y0 = 34
    top = {}
    y = y0 + 32
    for tr in tiers:
        top[tr] = y
        y += rh[tr] + gap_y
    bottom = y - gap_y + 14
    # 区画と段の名前
    for sd in sides:
        f.add(rect(px[sd], y0, PW, bottom - y0, fill=f"color-mix(in srgb,{tint.get(sd, T)} 5%,{BG})", stroke=BD, rx=10))
        f.text(px[sd] + 10, y0 + 8, sd, size=11.5, weight=700, fill=tint.get(sd, T))
    for tr in tiers:
        f.text(0, top[tr] + rh[tr] / 2 - 8, PM.ESC_TIERS[tr], size=10.5, fill=M, weight=700, width=GUT - 8)
    # 箱: 上げる道の人は区画の間の側に寄せ、ほかの人は外の側に薄く
    pos: dict[str, tuple[float, float, float, float]] = {}
    for i, sd in enumerate(sides):
        inner_right = i == 0 and len(sides) > 1
        for tr in tiers:
            ns = by_cell.get((sd, tr), [])
            for k, n in enumerate(ns):
                bx = px[sd] + PW - 8 - (k + 1) * CW - k * 8 if inner_right else px[sd] + 8 + k * (CW + 8)
                h = f.box(bx, top[tr], CW, rh[tr], n["label"], size=11.5, fill=SYSF if tr == 0 else BG2,
                          stroke=AC, sw=1.6, shadow=False)
                pos[n["key"]] = (bx, top[tr], CW, h)
            rest = em["others"].get((sd, tr))
            used = len(ns) * (CW + 8)
            ow = PW - 16 - used
            if rest and ow >= 110:
                ox = px[sd] + 8 if inner_right else px[sd] + 8 + used
                f.box(ox, top[tr], ow, rh[tr], f"ほか {len(rest)}", sub="体制図を参照", size=10.5, weight=400,
                      fill=BG, stroke=BD, dash=True, shadow=False, title="・".join(rest))
    # 上げる道
    order = {sd: i for i, sd in enumerate(sides)}
    side_of_key = {n["key"]: n["side"] for n in em["nodes"]}
    ncross = 0
    for e in em["edges"]:
        ax, ay, aw, ah = pos[e["a"]]
        bx, by_, bw, bh = pos[e["b"]]
        sa, sb = side_of_key[e["a"]], side_of_key[e["b"]]
        a1, b1 = lab(e)
        if sa == sb:
            cxa, cxb = ax + aw / 2, bx + bw / 2
            if ay > by_:      # 下から上へ
                p0, p1 = (cxa, ay), (cxb, by_ + bh + 2)
            elif ay < by_:
                p0, p1 = (cxa, ay + ah), (cxb, by_ - 2)
            else:
                p0, p1 = ((ax + aw, ay + ah / 2), (bx - 2, by_ + bh / 2)) if ax < bx else ((ax, ay + ah / 2), (bx + bw + 2, by_ + bh / 2))
            my = (p0[1] + p1[1]) / 2
            pts = [p0, p1] if abs(p0[0] - p1[0]) < 1 or ay == by_ else [p0, (p0[0], my), (p1[0], my), p1]
            f.arrow(pts, color=AC, marker="aA", sw=1.8)
            left = order[sa] == 0 and len(sides) > 1
            lx = p0[0] - 10 - VW / 2 if left else p0[0] + 10 + VW / 2
            lx = min(max(lx, px[sa] + VW / 2 + 4), px[sa] + PW - VW / 2 - 4)
            hh = lab_h(e, VW)
            ly, lw = my - hh / 2, VW
        else:
            a_left = order[sa] < order[sb]
            xa = ax + aw if a_left else ax
            xb = bx - 2 if a_left else bx + bw + 2
            lo, hi = (sa, sb) if a_left else (sb, sa)
            gx = (px[lo] + PW + px[hi]) / 2 + (ncross % 3 - 1) * 12
            ncross += 1
            ya, yb = ay + ah / 2, by_ + bh / 2
            if abs(ya - yb) < 1 or ay == by_:
                yy = min(ya, yb)
                f.arrow([(xa, yy), (xb, yy)], color=AC, marker="aA", sw=1.8)
                ly = yy + 8
            else:
                f.arrow([(xa, ya), (gx, ya), (gx, yb), (xb, yb)], color=AC, marker="aA", sw=1.8)
                ly = (ya + yb) / 2 - lab_h(e, LW) / 2
            lx, lw = (px[lo] + PW + px[hi]) / 2, LW
            hh = lab_h(e, LW)
        f.add(rect(lx - lw / 2 - 3, ly - 3, lw + 6, hh + 2, fill=BG, stroke="none", rx=3))
        h1 = f.text(lx, ly, a1, size=10.5, weight=700, width=lw, anchor="middle",
                    fill=WARN if not e["within"] or is_tbd(e["within"]) else T)
        f.text(lx, ly + h1 + 2, b1, size=10, fill=M, width=lw, anchor="middle")
        bottom = max(bottom, ly + hh + 6)
    H = bottom + 14
    H += f.legend(0, H, [("sys", "上げる道の一番上（決める人の段）"), ("box", "上げる道に出る人"), ("line", "上げる向き（番号は下の表の段）"),
                         ("out", "上げる道に出ない人（体制図を参照）")], width=W)
    notes = ["段は体制図と同じ分け方（役割に 経営・決裁 → 決める人、窓口・PM → 窓口と PM、ほか → 担当）。"
             "人を関係者の一覧の ID で書けば側と段はそこから決まり、文字で書いた人は「開発側」を含むかで側を決める"]
    return f.wrap(W, H, f"エスカレーションの流れ。{len({e['no'] for e in em['edges']})} 段。体制図の並び（{'・'.join(sides)}）に、"
                  "下の人から上の人へ上げる道を番号の順に重ねる。", purpose=purpose, detail=detail, notes=notes, fig_id="fig-escalation")


def _fig_mgmt_flow(skey: str, data: dict, *, doc_id: str, purpose=None, detail=None) -> str:
    """課題管理・リスク管理の流れ（オーナー指摘 98。2026-12-20）。上に台帳の帯、その下に段の箱を左から右へ並べ、
    箱の下に連携の場と期限を書く。ほかの節へつなぐ段（エスカレーション・課題管理）は破線の箱。各段は台帳に書く（破線）。"""
    import pj_manage as PM
    plan = data.get("plan") or {}
    rows = PM.section_rows(skey, "flow", plan)
    title = PM.TITLES[skey]
    if not rows:
        return missing(f"{title}の流れ", f"{title}の段が無い")
    conf = PM.mgmt_conf(skey, plan)
    lg = conf.get("ledger") if isinstance(conf.get("ledger"), dict) else {}
    short = {"issue_change": "change", "issues": "issue", "risks": "risk", "findings": "review"}[skey]   # 図の ID（fig-issue-flow など）
    f = Fig(f"{short}flow", doc_id)
    W, GAP = 980, 30
    n = len(rows)
    BW = (W - GAP * (n - 1)) / n
    f.text(0, 4, f"{title}の流れ（台帳に起こしてから{'監視・クローズ' if skey == 'risks' else '完了'}まで）", size=14, weight=700)
    y0 = 36
    band = f"台帳: {norm(lg.get('name'))}" + (f"。置き場所: {norm(lg.get('where'))}" if norm(lg.get("where")) else "")
    sub = norm(lg.get("customer"))
    bh = text_h(band, W - 24, 12) + (text_h(sub, W - 24, 10.5) + 2 if sub else 0) + 16
    f.add(rect(0, y0, W, bh, fill=f"color-mix(in srgb,{INFO} 7%,{BG})", stroke=INFO, rx=8))
    h1 = f.text(12, y0 + 8, band, size=12, weight=700, fill=INFO, width=W - 24)
    if sub:
        f.text(12, y0 + 8 + h1 + 2, sub, size=10.5, fill=M, width=W - 24)
    top = y0 + bh + 34

    def other(r) -> bool:
        return bool(re.search(r"エスカレーション|課題管理", norm(r.get("place"))))
    labs = [(f"{r['_no']} {norm(r.get('step'))}", _who(r.get("who"))) for r in rows]
    h = max(box_need(a, BW - 8, size=12.5, sub=b) for a, b in labs) + 6
    xs = [i * (BW + GAP) for i in range(n)]
    for i, (r, (a, b)) in enumerate(zip(rows, labs)):
        f.arrow([(xs[i] + BW / 2, top), (xs[i] + BW / 2, y0 + bh + 2)], color=INFO, marker="aA", dash=True, sw=1.1)   # 段 → 台帳に書く
        oth = other(r)
        f.box(xs[i], top, BW, h, a, sub=b, size=12.5, fill=BG if oth else BG2, stroke=M if oth else AC, sw=1.6,
              dash=oth, shadow=False)
        if i:
            f.arrow([(xs[i - 1] + BW, top + h / 2), (xs[i] - 2, top + h / 2)], color=AC, marker="aA", sw=1.8)
    bottom = top + h
    for i, r in enumerate(rows):
        yy = top + h + 8
        if norm(r.get("place")):   # 場も期限も、書いてある段だけに出す
            yy += f.text(xs[i] + 2, yy, f"場: {norm(r.get('place'))}", size=10.5, weight=700, fill=T, width=BW - 4) + 2
        if norm(r.get("within")) and norm(r.get("within")) != "—":
            yy += f.text(xs[i] + 2, yy, f"期限: {norm(r.get('within'))}", size=10, fill=M, width=BW - 4) + 2
        bottom = max(bottom, yy)
    H = bottom + 14
    st = norm(lg.get("states"))
    if st:
        H += f.text(0, H, f"台帳の対応状況: {st}。何をもって完了とするかは下の「完了{'（クローズ）' if skey == 'risks' else ''}の条件」の表",
                    size=11, fill=M, width=W) + 10
    H += f.legend(0, H, [("box", "段（番号は下の表の順）"), ("line", "次の段へ"), ("dashline", "台帳に書く")]
                  + ([("out", "ほかの節へつなぐ段（エスカレーション・課題管理）")] if any(other(r) for r in rows) else []), width=W)
    return f.wrap(W, H + 6, f"{title}の流れ。{n} 段。各段で{norm(lg.get('name')) or '台帳'}に書き、段ごとの連携の場を箱の下に書く。",
                  purpose=purpose, detail=detail, fig_id=f"fig-{short}-flow")


def fig_change_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """範囲・日程・費用を変える依頼の流れ（変更管理台帳 DOC-P18。管理の台帳の設計 2026-12-24）。"""
    return _fig_mgmt_flow("issue_change", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_issue_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_mgmt_flow("issues", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_risk_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_mgmt_flow("risks", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_review_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """客先レビューの指摘の流れ（レビュー指摘表。オーナー指摘 111）。"""
    return _fig_mgmt_flow("findings", data, doc_id=doc_id, purpose=purpose, detail=detail)


def _fig_dev(kind: str, data: dict, *, doc_id: str, purpose=None, detail=None) -> str:
    """開発計画の図（工程の流れ・環境の分け方・変更の流れ）。箱を左から右へ並べ、箱の下に出口や条件を書く。
    必要なときだけ使う箱（破線）は本線から外し、本線の矢印はその上を通す。"""
    import pj_manage as PM
    d = PM.dev_flow(kind, data.get("plan") or {}, name=_who)
    boxes = d["boxes"]
    if not boxes:
        return missing(d["title"], "開発計画の表に行が無い")
    short = {"dev_stages": "dev-stages", "dev_environments": "dev-env", "dev_change_flow": "dev-change", "doc_versions": "doc-versions"}[kind]
    f = Fig(short.replace("-", ""), doc_id)
    W = 980
    n = len(boxes)
    cols = n if n <= PM.DEV_ROW_MAX else (n + 1) // 2   # 箱が多いときは 2 段に分ける（番号が順を示す。段をまたぐ線は引かない）
    GAP = 30 if cols <= 5 else 22
    BW = (W - GAP * (cols - 1)) / cols
    f.text(0, 4, d["title"], size=14, weight=700)
    skip = any(b["dashed"] for b in boxes)
    h = max(box_need(b["head"], BW - 8, size=12.5, sub=b["sub"] or None) for b in boxes) + 8
    xs = [(i % cols) * (BW + GAP) for i in range(n)]
    bottom = 0
    for start in range(0, n, cols):
        row = list(range(start, min(n, start + cols)))
        top = (58 if skip else 38) if not start else bottom + (36 if skip else 18)
        for i in row:
            b = boxes[i]
            f.box(xs[i], top, BW, h, b["head"], sub=b["sub"] or None, size=12.5, fill=BG if b["dashed"] else BG2,
                  stroke=M if b["dashed"] else AC, sw=1.6, dash=b["dashed"], shadow=False)
        mid = top + h / 2
        main = [i for i in row if not boxes[i]["dashed"]]
        for a, b in zip(main, main[1:]):
            if b == a + 1:
                f.arrow([(xs[a] + BW, mid), (xs[b] - 2, mid)], color=AC, marker="aA", sw=1.8)
            else:   # 間の破線の箱の上を通す
                f.arrow([(xs[a] + BW / 2, top), (xs[a] + BW / 2, top - 16), (xs[b] + BW / 2, top - 16), (xs[b] + BW / 2, top - 2)],
                        color=AC, marker="aA", sw=1.8)
        for i in row[1:]:   # 破線の箱へは手前の箱から破線
            if boxes[i]["dashed"]:
                f.arrow([(xs[i - 1] + BW, mid), (xs[i] - 2, mid)], color=M, marker="aA", dash=True, sw=1.4)
        bottom = top + h
        for i in row:
            yy = top + h + 10
            for t in boxes[i]["under"]:
                yy += f.text(xs[i] + 2, yy, t, size=10.5, width=BW - 4) + 4
            bottom = max(bottom, yy)
    H = bottom + 12
    H += f.legend(0, H, d["legend"], width=W)
    return f.wrap(W, H + 6, d["desc"], purpose=purpose, detail=detail, fig_id=f"fig-{short}")


def fig_dev_stages(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_dev("dev_stages", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_dev_environments(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_dev("dev_environments", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_dev_change_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_dev("dev_change_flow", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_doc_versions(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    return _fig_dev("doc_versions", data, doc_id=doc_id, purpose=purpose, detail=detail)


def fig_doc_review(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    import pj_manage as PM
    plan = data.get("plan") or {}
    m = plan.get("management") if isinstance(plan, dict) else None
    dconf = (m or {}).get("documents") if isinstance(m, dict) else None
    if not isinstance(dconf, dict):
        return missing("文書のレビューの流れ", "PJ の運営にレビュー管理（レビューの依頼の場所）が無い")
    folders = PM.folders(dconf)
    steps = PM.doc_flow(plan)
    place = dconf.get("place") if isinstance(dconf.get("place"), dict) else {"name": dconf.get("place")}
    pname = norm(place.get("name")) or "レビューの依頼の場所"
    f = Fig("docrev", doc_id)
    W = 980
    AW, GAP = 120, 96
    FW = (W - AW - 20 - GAP * 3) / 3
    xs = {k: AW + 20 + GAP + i * (FW + GAP) for i, k in enumerate(PM.DEFAULT_FOLDERS)}
    f.text(0, 4, f"文書のレビューの流れ（{pname}の文書ごとのフォルダ）", size=14, weight=700)
    top = 64
    # 同じフォルダに留まる段は、フォルダの箱の下に書く
    notes: dict[str, list[str]] = {k: [] for k in PM.DEFAULT_FOLDERS}
    moves: list[tuple[str, str, dict]] = []   # (元, 先, 段)
    prev = "_author"
    for s in steps:
        k = s.get("_key") if s.get("_key") in folders else None
        if k is None:
            continue
        if k == prev:
            notes[k].append(f"{circled(s['_no'])} {_who(s['_who'])}: {norm(s['_text'])}")
        else:
            moves.append((prev, k, s))
        prev = k
    fh = max(box_need(folders[k], FW, size=12.5, sub=PM.FOLDER_MEANING[k]) for k in folders) + 8
    NW = FW * 0.66   # 留まる段の文は箱の下の左に置き、右は戻りの線を通す
    nh = max([sum(text_h(t_, NW - 8, 10.5) + 2 for t_ in v) + 8 for v in notes.values() if v] or [0])
    # 置き場所の枠
    f.add(rect(AW + 20 + GAP - 24, top - 30, W - (AW + 20 + GAP - 24), fh + nh + 52, fill=BG, stroke=INFO, dash=True))
    f.text(AW + 20 + GAP - 14, top - 24, f"{pname}" + (f"（{norm(place.get('where'))}）" if norm(place.get("where")) else ""),
           size=10.5, fill=INFO, weight=700, width=W - AW - GAP - 20)
    # 作成者
    ah = max(fh, 52)
    f.box(0, top, AW, ah, PM.roles(dconf)["author"], size=12, fill=BG2, stroke=T)
    for k in folders:
        f.box(xs[k], top, FW, fh, folders[k], sub=PM.FOLDER_MEANING[k], size=12.5,
              fill=SYSF if k == "done" else BG2, stroke=AC if k == "done" else BD)
        if notes[k]:
            yy = top + fh + 6
            for t_ in notes[k]:
                yy += f.text(xs[k] + 4, yy, t_, size=10.5, fill=M, width=NW - 8) + 2
    cy = top + fh / 2
    order = list(PM.DEFAULT_FOLDERS)
    back_y = top + fh + nh + 40
    nb = 0
    for a, b, s in moves:
        lab = f"{circled(s['_no'])} {_who(s['_who'])}"
        if a == "_author":
            x0, x1 = AW, xs[b]
            f.arrow([(x0, cy), (x1 - 2, cy)], color=AC, marker="aA", sw=1.6)
            f.text((x0 + x1) / 2, cy - 22, lab, size=10.5, anchor="middle", weight=700)
        elif order.index(b) > order.index(a):
            x0, x1 = xs[a] + FW, xs[b]
            f.arrow([(x0, cy), (x1 - 2, cy)], color=AC, marker="aA", sw=1.6)
            f.text((x0 + x1) / 2, cy - 22, lab, size=10.5, anchor="middle", weight=700)
        else:   # 前のフォルダへ戻る（完了の後の改版・差し戻し）: 枠の下を回る破線
            yb = back_y + nb * 34
            x0, x1 = xs[a] + FW * 0.84, xs[b] + FW * 0.84
            f.arrow([(x0, top + fh), (x0, yb), (x1, yb), (x1, top + fh + 2)], color=WARN, marker="aW", dash=True, sw=1.5)
            f.text((x0 + x1) / 2, yb + 4, f"{lab}: {norm(s['_text'])}", size=10.5, anchor="middle", fill=T, width=x0 - x1 - 20)
            nb += 1
    H = back_y + nb * 34 + 20
    H += f.legend(0, H, [("box", "フォルダ（文書がいまある段）"), ("sys", "レビューが済んだ版"), ("line", "文書を移す（番号は下の表の順）"),
                         ("dashline", "完了の後に内容を変えるとき（版数を上げる）")], width=W)
    return f.wrap(W, H, f"文書のレビューの流れ。{pname}の 3 つのフォルダ（{'・'.join(folders.values())}）を、"
                  "作成者とレビューアが番号の順に文書を移して回す。", purpose=purpose, detail=detail, fig_id="fig-doc-review")


def circled(no: Any) -> str:
    try:
        n = int(str(no))
    except ValueError:
        return str(no)
    return chr(0x2460 + n - 1) if 1 <= n <= 20 else str(n)


# ════════════════════════════════════════════════════════════
# サブシステムの構成（システム要件定義書の全体の版。tools/subsystems.py）
# ════════════════════════════════════════════════════════════
def fig_subsystems(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """サブシステムを横に並べ、やり取り（定義の links）を上を回る矢印で、共通の部分を下の帯で描く。
    矢印の番号は下の表（やり取り）の番号。行の数は全部の原本で数える（render が _subsystems_srcs に入れる）。"""
    import subsystems as SS
    full = data.get("_subsystems_srcs") or data
    defs = SS.definitions(full)
    if not defs:
        return missing("サブシステムの構成", "architecture.yaml に subsystems が無い")
    cnt = SS.counts(full)
    lay = SS.link_layout([SS._s(s["id"]) for s in defs], SS.links_of(full))
    f = Fig("subsys", doc_id)
    W = 980
    n = len(defs)
    GAP = 36
    BW = min(240.0, (W - (n - 1) * GAP) / n)
    x0 = (W - (n * BW + (n - 1) * GAP)) / 2
    xs = {SS._s(s["id"]): x0 + i * (BW + GAP) for i, s in enumerate(defs)}
    f.text(0, 4, f"サブシステムの構成（{n} 個と共通の部分）", size=14, weight=700)
    LV = 26
    top = 40 + len(lay) * LV + (14 if lay else 0)
    subs = {SS._s(s["id"]): SS.count_text(cnt.get(SS._s(s["id"]), {})) for s in defs}
    bh = max(box_need(SS.label(s), BW, size=12.5, sub=subs[SS._s(s["id"])]) for s in defs) + 6
    for s in defs:
        sid = SS._s(s["id"])
        f.box(xs[sid], top, BW, bh, SS.label(s), sub=subs[sid], size=12.5, fill=SYSF, stroke=AC, title=SS._s(s.get("scope")))
    # やり取り: 箱の上の口から出て、段の高さを通り、相手の箱の上の口へ入る（長い線ほど上の段・外側の口。SS.link_layout）
    for e in lay:
        x = e["link"]
        (ka, na), (kb, nb) = e["from_port"], e["to_port"]
        xa = xs[x["from"]] + BW * (ka + 1) / (na + 1)
        xb = xs[x["to"]] + BW * (kb + 1) / (nb + 1)
        ly = 40 + e["level"] * LV
        f.arrow([(xa, top), (xa, ly), (xb, ly), (xb, top - 2)], color=AC, marker="aA", sw=1.5)
        f.text((xa + xb) / 2, ly - 15, circled(e["no"]), size=11, anchor="middle", weight=700, fill=AC)
    # 共通の部分（全体の版）
    cy = top + bh + 44
    ci = SS.common_info(full)
    csub = SS.count_text(cnt.get(SS.COMMON, {}))
    scope = SS._s(ci.get("scope")) or "ログイン・メニュー・非機能要件・アーキテクチャ・技術スタック・用語など"
    ch = box_need("共通の部分（全体の版）", W - 40, size=12, sub=f"{scope}（{csub}）") + 6
    for s in defs:
        cx = xs[SS._s(s["id"])] + BW / 2
        f.arrow([(cx, top + bh), (cx, cy)], color=BD2, dash=True, sw=1.2)
    f.box(20, cy, W - 40, ch, "共通の部分（全体の版）", sub=f"{scope}（{csub}）", size=12, fill=BG2, stroke=BD2, dash=True, shadow=False)
    H = cy + ch + 16
    if cnt.get("未割り当て"):
        f.text(0, H, f"割り当ての無い行（{SS.count_text(cnt['未割り当て'])}）は全体の版に仮に載せている", size=10.5, fill=WARN)
        H += 22
    H += f.legend(0, H, [("sys", "サブシステム（版を分ける単位）"), ("line", "やり取り（番号は下の表）"),
                         ("dashline", "共通の部分を使う")], width=W)
    return f.wrap(W, H + 8, f"サブシステムの構成。サブシステム {n} 個、やり取り {len(lay)} 本、下に共通の部分。",
                  purpose=purpose, detail=detail, fig_id="fig-subsystems")


KINDS: dict[str, tuple[str, Callable[..., str], tuple[str, ...]]] = {
    "business_overview": ("業務全体図", fig_business_overview, ("business-requirements",)),
    "swimlane": ("業務フロー（スイムレーン）", fig_swimlane, ("business-requirements",)),
    "process_map": ("業務の全体の流れ", fig_process_map, ("business-requirements",)),
    "states": ("状態の遷移", fig_states, ("business-requirements",)),
    "architecture": ("アーキテクチャ全体図", fig_architecture, ("architecture",)),
    "org": ("体制図", fig_org, ("stakeholders",)),
    "stakeholders": ("ステークホルダーの関係図", fig_stakeholders, ("stakeholders",)),
    "influence": ("影響力 × 関心の地図", fig_influence, ("stakeholders",)),
    "scope": ("スコープ図", fig_scope, ("scope",)),
    "interfaces": ("外部 IF の関係図", fig_interfaces, ("functional-requirements",)),
    "screen_map": ("想定の画面の地図", fig_screen_map, ("functional-requirements",)),
    "screen_flow": ("想定の画面の遷移図", fig_screen_flow, ("functional-requirements",)),
    "phases": ("工程の流れ", fig_phases, ("plan",)),
    "master_schedule": ("大日程", fig_master_schedule, ("plan",)),
    "gantt": ("線表", fig_gantt, ("plan",)),
    "estimate": ("見積の内訳", fig_estimate, ("estimate",)),
    "risks": ("リスクの地図", fig_risks, ("risks",)),
    "rfp": ("RFP の対応の網羅", fig_rfp, ("rfp-items",)),
    "escalation": ("エスカレーションの流れ", fig_escalation, ("plan",)),
    "doc_review": ("文書のレビューの流れ", fig_doc_review, ("plan",)),
    "change_flow": ("変更管理の流れ", fig_change_flow, ("plan",)),
    "issue_flow": ("課題管理の流れ", fig_issue_flow, ("plan",)),
    "risk_flow": ("リスク管理の流れ", fig_risk_flow, ("plan",)),
    "review_flow": ("客先レビューの指摘の流れ", fig_review_flow, ("plan",)),
    "subsystems": ("サブシステムの構成", fig_subsystems, ("architecture",)),
    "dev_stages": ("開発の工程の流れ", fig_dev_stages, ("plan",)),
    "dev_environments": ("開発の環境の分け方", fig_dev_environments, ("plan",)),
    "dev_change_flow": ("変更の流れ", fig_dev_change_flow, ("plan",)),
    "doc_versions": ("版数の上げ方", fig_doc_versions, ("plan",)),
}
# 基本設計の一覧の図（画面遷移図・ER 図・データフロー。tools/design_figs.py。オーナー 2026-12-20）
from design_figs import KINDS as _DESIGN_KINDS  # noqa: E402
KINDS.update(_DESIGN_KINDS)
# データモデル（概念）の図（主題領域の関係・主題領域ごと。tools/data_model.py。オーナー 2026-12-20）
from data_model import KINDS as _DM_KINDS  # noqa: E402
KINDS.update(_DM_KINDS)


def fig_system_flow(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """システム化業務フロー（誰が・どのシステムを使うか。tools/system_flow.py）。of が無ければ業務の全体。"""
    import system_flow
    return system_flow.figure(data, doc_id=doc_id, of=of, purpose=purpose, detail=detail)


KINDS["system_flow"] = ("システム化業務フロー", fig_system_flow, ("business-requirements",))



# ---------------------------------------------------------------- 全体テスト計画・移行計画の図（tools/plan_docs.py。オーナー 2026-12-20）
def fig_v_model(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """V 字: 左に工程（上から要件定義 → 基本設計 → 詳細設計）、下に実装、右に対になるテストの段（下から上へ）。
    同じ高さの左と右を破線の矢印で結び、矢印の上にその段の仕様書（作る工程）を書く。"""
    import plan_docs as PD
    m = PD.v_model(data.get("test-plan") or {})
    rows = m["rows"]
    if not rows:
        return missing("V 字", "全体テスト計画にテストの段（levels）が無い")
    f = Fig("vmodel", doc_id)
    W, BW, STEP, X0 = 980, 220, 50, 20
    f.text(0, 4, "テストの V 字（左の工程で作った文書を、右の段で確かめる）", size=14, weight=700)
    y = 40
    gap_w = W - 2 * X0 - 2 * BW - 2 * STEP * (len(rows) - 1)
    lab_w = max(140, gap_w - 24)
    tops, hs = [], []
    for i, r in enumerate(rows):
        h = max(48, box_need(r["left"], BW, size=12), box_need("・".join(r["right"]), BW, size=12),
                text_h(r["spec"], lab_w, 10.5) + 22 if r["spec"] else 0)
        tops.append(y)
        hs.append(h)
        y += h + 30
    for i, r in enumerate(rows):
        lx, rx = X0 + i * STEP, W - X0 - BW - i * STEP
        f.box(lx, tops[i], BW, hs[i], r["left"], size=12, fill=BG2, stroke=T)
        f.box(rx, tops[i], BW, hs[i], "・".join(r["right"]), size=12, fill=SYSF, stroke=AC)
        cy = tops[i] + hs[i] / 2
        f.arrow([(lx + BW, cy), (rx - 2, cy)], color=AC, marker="aA", dash=True, sw=1.4)
        if r["spec"]:
            f.text((lx + BW + rx) / 2, cy - text_h(r["spec"], lab_w, 10.5) - 4, r["spec"], size=10.5, anchor="middle", width=lab_w)
        if i + 1 < len(rows):   # 左は下へ・右は上へ
            nlx, nrx = X0 + (i + 1) * STEP, W - X0 - BW - (i + 1) * STEP
            f.arrow([(lx + BW / 2, tops[i] + hs[i]), (nlx + BW / 2, tops[i + 1] - 2)], color=T, marker="aT", sw=1.4)
            f.arrow([(nrx + BW / 2, tops[i + 1]), (rx + BW / 2, tops[i] + hs[i] + 2)], color=AC, marker="aA", sw=1.4)
    n = len(rows)
    bx, bw = W / 2 - BW / 2, BW
    lx_last, rx_last = X0 + (n - 1) * STEP, W - X0 - BW - (n - 1) * STEP
    bh = 46
    f.box(bx, y, bw, bh, m["bottom"], size=12, fill=BG2, stroke=T)
    f.arrow([(lx_last + BW / 2, tops[-1] + hs[-1]), (bx - 2, y + bh / 2)], color=T, marker="aT", sw=1.4)
    f.arrow([(bx + bw + 2, y + bh / 2), (rx_last + BW / 2, tops[-1] + hs[-1] + 2)], color=AC, marker="aA", sw=1.4)
    H = y + bh + 20
    H += f.legend(0, H, [("box", "工程（文書を作る）"), ("sys", "テストの段（確かめる）"),
                         ("dashline", "左の工程で作った仕様で、右の段を確かめる")], width=W)
    levels = [x for r in rows for x in r["right"]]
    return f.wrap(W, H, f"テストの V 字。{'・'.join(levels)}の {len(levels)} 段を、対になる工程と結ぶ。",
                  purpose=purpose, detail=detail, fig_id="fig-v-model")


def fig_migration(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """移行の全体像: 左にいまのシステムと移すデータ、中に移す手順（取り出す → 変換 → 取り込む → 突き合わせる）、右に新しいシステム。
    下の段にデータ以外に移すもの（業務・システム・利用者）。"""
    import plan_docs as PD
    m = PD.migration_model(data.get("migration-plan") or {})
    if not m["data"] and not m["others"]:
        return missing("移行の全体像", "移行計画に移すデータ（data）も移行の対象（targets）も無い")
    f = Fig("mig", doc_id)
    W, CW, SW = 980, 270, 200
    head = "・".join(x for x in (f"方式: {m['approach']}" if m["approach"] else "", f"並行稼働: {m['parallel']}" if m["parallel"] else "") if x)
    f.text(0, 4, "移行の全体像（いまのシステム → 新しいシステム）", size=14, weight=700)
    y0 = 34
    if head:
        y0 += f.text(0, y0, head, size=11, fill=M, width=W) + 6
    # 左: いまのシステムと移すデータ
    inner = CW - 24
    dh = [max(30, box_need(d, inner, size=11)) for d in m["data"]]
    col_h = 34 + sum(dh) + 8 * len(dh) + 6
    sx = (W - SW) / 2
    st_h = [max(40, box_need(s_, SW, size=11.5)) for s_ in m["steps"]]
    mid_h = sum(st_h) + 26 * (len(st_h) - 1)
    H0 = max(col_h, mid_h + 40, 120)
    f.add(rect(0, y0, CW, H0, fill=BG, stroke=T, rx=8))
    f.text(CW / 2, y0 + 8, m["from"], size=12.5, weight=700, anchor="middle", width=CW - 16)
    yy = y0 + 34
    for d, h in zip(m["data"], dh):
        f.box(12, yy, inner, h, d, size=11, fill=BG2, stroke=BD, shadow=False)
        yy += h + 8
    # 右: 新しいシステム
    rx = W - CW
    f.add(rect(rx, y0, CW, H0, fill=SYSF, stroke=AC, rx=8))
    f.text(rx + CW / 2, y0 + 8, m["to"], size=12.5, weight=700, anchor="middle", width=CW - 16)
    yy = y0 + 34
    for d, h in zip(m["data"], dh):
        f.box(rx + 12, yy, inner, h, d, size=11, fill=BG, stroke=AC, shadow=False)
        yy += h + 8
    # 中: 移す手順
    sy = y0 + (H0 - mid_h) / 2
    tops = []
    for k, (s_, h) in enumerate(zip(m["steps"], st_h)):
        tops.append(sy)
        f.box(sx, sy, SW, h, f"{circled(k + 1)} {s_}", size=11.5, fill=BG2, stroke=AC)
        if k:
            f.arrow([(sx + SW / 2, tops[k - 1] + st_h[k - 1]), (sx + SW / 2, sy - 2)], color=AC, marker="aA", sw=1.5)
        sy += h + 26
    f.arrow([(CW, tops[0] + st_h[0] / 2), (sx - 2, tops[0] + st_h[0] / 2)], color=AC, marker="aA", sw=1.6)
    f.arrow([(sx + SW, tops[-1] + st_h[-1] / 2), (rx - 2, tops[-1] + st_h[-1] / 2)], color=AC, marker="aA", sw=1.6)
    H = y0 + H0 + 24
    if m["others"]:
        f.text(0, H, "データのほかに移すもの", size=12, weight=700)
        H += 24
        n = len(m["others"])
        gw = 16
        bw = (W - gw * (n - 1)) / n
        bh = max(box_need(w_, bw, size=11, sub=k_) for k_, w_ in m["others"])
        for i, (k_, w_) in enumerate(m["others"]):
            f.box(i * (bw + gw), H, bw, bh, w_, sub=k_, size=11, fill=BG2, stroke=BD)
        H += bh + 20
    H += f.legend(0, H, [("box", "いまのシステムのデータ"), ("sys", "新しいシステム"), ("line", "移す手順の順")], width=W)
    return f.wrap(W, H, f"移行の全体像。{m['from']}から{m['to']}へ、データ {len(m['data'])} 種を"
                        f"{'・'.join(m['steps'])}の順に移す。", purpose=purpose, detail=detail, fig_id="fig-migration")


def fig_cutover(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """切り替えのタイムライン: 時刻の順に左から右へ。1 段に 5 つまで並べ、多ければ段を下げる。ひし形は判断の時刻。"""
    import plan_docs as PD
    steps = PD.cutover_model(data.get("migration-plan") or {})
    if not steps:
        return missing("切り替えのタイムライン", "移行計画に切り替えの手順（cutover.steps）が無い")
    f = Fig("cutover", doc_id)
    W, PER = 980, 5
    f.text(0, 4, "切り替えのタイムライン（左から時刻の順。ひし形は続けるか戻すかを判断する時刻）", size=14, weight=700)
    y = 36
    for r0 in range(0, len(steps), PER):
        seg = steps[r0:r0 + PER]
        cw = W / PER
        # 日付の帯（同じ日はまとめる）
        k = 0
        while k < len(seg):
            j = k
            while j + 1 < len(seg) and seg[j + 1]["day"] == seg[k]["day"]:
                j += 1
            f.add(rect(k * cw + 2, y, (j - k + 1) * cw - 4, 22, fill=BG2, stroke=BD, rx=4))
            f.text((k + (j - k + 1) / 2) * cw, y + 4, seg[k]["day"] or "日付なし", size=11, weight=700, anchor="middle")
            k = j + 1
        ly = y + 44
        f.arrow([(4, ly), (len(seg) * cw - 6, ly)], color=M, marker="a", sw=1.4)
        th = 0
        for i, s_ in enumerate(seg):
            cx = i * cw + cw / 2
            if s_["judge"]:
                f.add(f'<path d="M{cx},{ly - 11} L{cx + 11},{ly} L{cx},{ly + 11} L{cx - 11},{ly} Z" fill="{AC}"/>')
            else:
                f.add(f'<circle cx="{cx:.1f}" cy="{ly:.1f}" r="6" fill="{BG}" stroke="{T}" stroke-width="1.6"/>')
            ty = ly + 18
            ty += f.text(cx, ty, s_["time"] + ("（判断）" if s_["judge"] else ""), size=11.5, weight=700, anchor="middle",
                         fill=AC if s_["judge"] else T, width=cw - 12) + 2
            ty += f.text(cx, ty, s_["what"], size=11, anchor="middle", width=cw - 14) + 2
            if s_["who"]:
                ty += f.text(cx, ty, _who(s_["who"]), size=10, anchor="middle", fill=M, width=cw - 14)
            th = max(th, ty - ly)
        y = ly + th + 24
    H = y
    H += f.legend(0, H, [("bullet", "作業"), ("diamond", "判断の時刻（続けるか戻すか）")], width=W)
    nj = sum(1 for s_ in steps if s_["judge"])
    return f.wrap(W, H, f"切り替えのタイムライン。{len(steps)} 段のうち判断の時刻が {nj} つ。", purpose=purpose, detail=detail,
                  fig_id="fig-cutover")



def fig_mig_tools(data: dict, *, doc_id: str, of=None, purpose=None, detail=None) -> str:
    """移行ツールの構成（移行設計書 DOC-D04。tools/mig_design.py）: いまのシステム → 抽出 → 変換 → 投入 → 新しいシステム の段に
    ツールを並べ、照合のツールは下の段で両端を突き合わせる。"""
    import mig_design as MD
    lanes = MD.tools_model(data.get("migration-design") or {})
    if not any(ln["tools"] for ln in lanes):
        return missing("移行ツールの構成", "移行設計に移行ツール（tools）が無い")
    f = Fig("migt", doc_id)
    W, EW, GAP = 980, 120, 26
    flow = [ln for ln in lanes if ln["kind"] != "照合"]
    check = next((ln for ln in lanes if ln["kind"] == "照合"), {"tools": []})
    LW = (W - 2 * EW - GAP * (len(flow) + 1)) / len(flow)
    f.text(0, 4, "移行ツールの構成（抽出 → 変換 → 投入、照合で突き合わせる）", size=14, weight=700)
    y0 = 36

    def lane_h(ts):
        return 30 + sum(max(36, box_need(t["name"], LW - 16, size=11)) + 8 for t in ts) + 4 if ts else 70
    H0 = max([lane_h(ln["tools"]) for ln in flow] + [110])
    f.box(0, y0 + H0 / 2 - 30, EW, 60, "いまのシステム", size=11.5, fill=BG2, stroke=T)
    f.box(W - EW, y0 + H0 / 2 - 30, EW, 60, "新しいシステム", size=11.5, fill=SYSF, stroke=AC)
    xs = []
    for i, ln in enumerate(flow):
        x = EW + GAP + i * (LW + GAP)
        xs.append(x)
        f.add(rect(x, y0, LW, H0, fill=BG, stroke=BD, rx=8))
        f.text(x + LW / 2, y0 + 6, ln["kind"], size=12.5, weight=700, anchor="middle", width=LW - 12)
        yy = y0 + 30
        if not ln["tools"]:
            f.text(x + LW / 2, yy + 8, "ツールが無い", size=11, fill=M, anchor="middle", width=LW - 12)
        for t in ln["tools"]:
            h = max(36, box_need(t["name"], LW - 16, size=11))
            f.box(x + 8, yy, LW - 16, h, t["name"], size=11, fill=BG2, stroke=AC, title=f"{t['name']}（{t['id']}）")
            yy += h + 8
    mid = y0 + H0 / 2
    pts = [EW] + [v for x in xs for v in (x, x + LW)] + [W - EW]
    for a, b in zip(pts[0::2], pts[1::2]):
        f.arrow([(a, mid), (b - 2, mid)], color=AC, marker="aA", sw=1.6)
    H = y0 + H0 + 24
    if check["tools"]:
        names = "・".join(t["name"] for t in check["tools"])
        ch = max(40, box_need(names, W - 2 * EW - 40, size=11.5, sub="照合"))
        f.box(EW + 20, H, W - 2 * EW - 40, ch, names, sub="照合", size=11.5, fill=BG2, stroke=AC)
        f.arrow([(EW / 2, y0 + H0 / 2 + 30), (EW / 2, H + ch / 2), (EW + 18, H + ch / 2)], color=M, marker="aA", sw=1.2, dash=True)
        f.arrow([(W - EW / 2, y0 + H0 / 2 + 30), (W - EW / 2, H + ch / 2), (W - EW - 18, H + ch / 2)], color=M, marker="aA", sw=1.2,
                dash=True)
        H += ch + 20
    H += f.legend(0, H, [("box", "移行ツール"), ("line", "データの流れ"), ("dashline", "照合で突き合わせる")], width=W)
    n = sum(len(ln["tools"]) for ln in lanes)
    return f.wrap(W, H, f"移行ツールの構成。{n} 本のツールを、抽出・変換・投入・照合の役割で並べる。", purpose=purpose, detail=detail,
                  fig_id="fig-mig-tools")


FILE_WORDS.update({"test-plan": "全体テスト計画", "migration-plan": "移行計画", "migration-design": "移行設計"})
KINDS.update({   # 全体テスト計画・移行計画の図（tools/plan_docs.py）
    "v_model": ("テストの V 字", fig_v_model, ("test-plan",)),
    "migration": ("移行の全体像", fig_migration, ("migration-plan",)),
    "cutover": ("切り替えのタイムライン", fig_cutover, ("migration-plan",)),
    "mig_tools": ("移行ツールの構成", fig_mig_tools, ("migration-design",)),
})

def render_figure(kind: str, data: dict, *, doc_id: str = "", of: str | None = None,
                  purpose: str | None = None, detail: str | None = None, **opts: Any) -> str:
    """図の HTML（figure 要素）を返す。描けないときは理由の 1 行（p.fig-missing）。

    kind: KINDS のキー。of: 1 つだけ描く対象（業務フロー・状態の遷移なら BP の ID）。
    purpose: 図の下の「この図で分かること」。detail: 省いたものの行き先（例「表 3.2（業務要件の一覧）」）。
    """
    set_people(data)
    if kind not in KINDS:
        return missing(kind, f"知らない図の種類（使えるもの: {'・'.join(KINDS)}）")
    title, fn, needs = KINDS[kind]
    lack = [n for n in needs if not data.get(n)]
    if lack:
        return missing(title, "元になる記載が無い: " + "・".join(FILE_WORDS.get(n, n) for n in lack))
    try:
        return fn(data, doc_id=doc_id, of=of, purpose=purpose, detail=detail, **opts)
    except Exception as e:  # 図が壊れても文書の生成は止めない
        return missing(title, f"描く途中で失敗した（{type(e).__name__}: {e}）")


def load_data(root: pathlib.Path) -> dict[str, Any]:
    """docs/ の下の原本の YAML を、拡張子を除いたファイル名で読む（同じ名前は工程の若い方が勝つ）。"""
    data: dict[str, Any] = {}
    for p in sorted((root / "docs").rglob("*.yaml")):
        if "rendered" in p.parts or "templates" in p.parts:
            continue
        try:
            data.setdefault(p.stem, yaml.safe_load(p.read_text(encoding="utf-8")))
        except yaml.YAMLError:
            continue
    return data


PREVIEW_CSS = """
:root{--bg:#fbfbf8;--bg2:#f1f2ee;--bg3:#e6e9e2;--text:#1d2420;--muted:#5d6862;--border:#d5d9d3;--accent:#2f6b4f}
@media (prefers-color-scheme:dark){:root{--bg:#161a18;--bg2:#202623;--bg3:#2a312d;--text:#e6ebe7;--muted:#9aa59f;--border:#38403b;--accent:#7cc4a0}}
body{margin:0;background:var(--bg);color:var(--text);font-family:@@FONT@@;line-height:1.7}
main{max-width:1040px;margin:0 auto;padding:24px 16px}
h2{font-size:1.15rem;border-bottom:1px solid var(--border);padding-bottom:4px;margin-top:2.5rem}
.fig{margin:1rem 0 2rem}.fig-purpose,.fig-note{font-size:.85rem;color:var(--muted);margin:.25rem 0}
.fig-purpose{color:var(--text)}.fig-missing{color:#b9671a;font-size:.9rem}
a{color:var(--accent)}
.ft-wrap{overflow-x:auto;margin:.5rem 0 2rem}
.flow-table{border-collapse:collapse;font-size:.8rem;min-width:900px;width:100%}
.flow-table caption{text-align:left;font-weight:700;padding:4px 0}
.flow-table th,.flow-table td{border:1px solid var(--border);padding:4px 6px;vertical-align:top;text-align:left}
.flow-table thead th{background:var(--bg3);position:sticky;top:0}
.flow-table tbody tr:nth-child(even) td{background:var(--bg2)}
.flow-table tr:target td{outline:2px solid var(--accent);background:color-mix(in srgb,var(--accent) 12%,var(--bg))}
.flow-table .ft-no{text-align:right;font-weight:700;white-space:nowrap}
.flow-table a{white-space:nowrap}
.flow-table .ft-ref,.flow-table .ft-more{color:var(--muted);font-size:.72rem}
.flow-table tr.ft-tbd td:nth-child(2){color:#b9671a}
"""
PREVIEW_CSS = PREVIEW_CSS.replace("@@FONT@@", ST.font_css())


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="原本の YAML から図を描き、確かめ用の HTML に並べる")
    ap.add_argument("--root", default=".")
    ap.add_argument("--out", default=".claude/state/tmp/diagrams.html")
    ap.add_argument("--kind", action="append", help="描く種類（省略で全部）")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    data = load_data(root)
    parts = []
    for k in a.kind or list(KINDS):
        if k == "swimlane":
            for bp in _items(data.get("business-requirements"), "processes"):
                parts.append(f"<h2>{esc(KINDS[k][0])}（{esc(bp.get('id'))}）</h2>\n"
                             + render_figure(k, data, doc_id="PREVIEW", of=bp.get("id"),
                                             purpose="この業務で誰が何をし、どこからシステムが受け持つか", detail="下の手順の表")
                             + flow_table_html(data, str(bp.get("id"))))
            continue
        parts.append(f"<h2>{esc(KINDS.get(k, (k,))[0])}（{esc(k)}）</h2>\n" + render_figure(k, data, doc_id="PREVIEW"))
    out = pathlib.Path(a.out)
    if not out.is_absolute():
        out = root / out
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("<!DOCTYPE html>\n<html lang=\"ja\"><head><meta charset=\"utf-8\">"
                   "<meta name=\"viewport\" content=\"width=device-width,initial-scale=1\">"
                   f"<title>図の確かめ</title><style>{PREVIEW_CSS}</style></head><body><main>\n"
                   + "".join(parts) + "</main></body></html>\n", encoding="utf-8")
    n_fig = sum(p.count('<figure class="fig"') for p in parts)
    n_miss = sum(p.count("fig-missing") for p in parts)
    print(f"diagrams: 図 {n_fig} 枚・描けなかったもの {n_miss} 件 → {out}")
    return 0


# インフラ方針書・インフラ設計書の環境の全体像（tools/infra_docs.py。オーナー指示 2026-12-20）
import infra_docs as _infra_docs  # noqa: E402
_infra_docs.register(sys.modules[__name__])

if __name__ == "__main__":
    sys.exit(main())
