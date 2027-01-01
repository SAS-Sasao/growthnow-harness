"""この文書の項目が、どの要件・どの問合せで決まったか（「出典と生成」のシートと、HTML の頁の末尾の表）。

1 行 = この文書の項目 1 つ × 決めた所 1 つ。番号だけにせず概要を添える。
- 決めた所は、システム要件定義書の機能要件・画面一覧の行、業務要件定義書の業務要件、問合せ一覧の問合せ。開発側だけで決めたこと（決定の記録）は出さない。
- 問合せの概要は原本の summary（任意の欄）。無ければ「概要なし」と書く（問いの文を代わりにしない。足し忘れは spec_check B2 が知らせる）。
- 問合せは、項目の側の inquiry と、問合せの側の reflected_to（反映した項目の ID）の両方から引く（同じ問合せは 1 行）。blocks（回答を待っている印）は引かない。
- 社内のみの問合せ（answer_by: 内部）と、削除した問合せは客先の本に出さない。
- 紐づけの無い項目は「紐づけなし」と書き、使う機能の名前を示す。
出すのは、業務ごとの基本設計書（design_books.py）とシステム要件定義書（req_sheet.py）の Excel と、同じ 2 種の文書の HTML の頁の末尾だけ。
"""
from __future__ import annotations

import html as _html
import re

import req_model as RM

NONE = "紐づけなし"
NO_SUMMARY = "概要なし"
HEADS = ("この文書の章", "項目", "決まった所", "ID", "概要", "決まった日")
WIDTHS = (15, 27, 21, 12, 64, 22)
TITLE = "どこで決まったか"
ANCHOR = "decided"   # HTML の目次からの行き先
BR_PLACE = "業務要件定義書\n3-1 業務要件"
FN_PLACE = "システム要件定義書\n機能要件"
SC_PLACE = "システム要件定義書\n画面一覧"
INQ_PLACE = "問合せ一覧"

# 1 件の項目: (この文書の章, 項目の名前, [(決まった所, ID, 概要, 決まった日), …])
Item = tuple[str, str, list[tuple[str, str, str, str]]]


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _ids(v) -> list[str]:
    return [_s(x) for x in (v if isinstance(v, list) else [v]) if _s(x)]


def _first(text) -> str:
    """最初の文（「。」まで。行は 1 つにつなぐ）。"""
    return re.sub(r"\s+", " ", _s(text)).split("。")[0]


def _order(rid: str) -> list:
    """番号の順（INQ-99 → INQ-100 → INQ-1000）。"""
    return [(0, int(x), "") if x.isdigit() else (1, 0, x) for x in re.split(r"(\d+)", rid)]


def _inquiries():
    """問合せの道具は、読み込むと命名の決まり（templates/standards/naming.yaml）を読む。出典の表を作るときにだけ読む
    （成果物を移すだけの道具は、古い版の案件を同期する途中でそのファイルが無くても動く）。"""
    try:
        import inquiries
    except FileNotFoundError as e:
        raise SystemExit(f"出典の表（どこで決まったか）を作れない: {e.filename} が無い。道具の同期をして templates/standards を取り込む") from None
    return inquiries


def without_summary(doc):
    """文書の問合せの表に使う中身（概要の欄を除く。概要は「どこで決まったか」の表にだけ出す）。"""
    if isinstance(doc, dict) and isinstance(doc.get("items"), list):
        return {**doc, "items": [{k: v for k, v in r.items() if k != "summary"} if isinstance(r, dict) else r for r in doc["items"]]}
    return doc


_BP_PART = re.compile(r"(BP-\d+)(?:\.states\b|-S\d+$)")


def _live(rows) -> dict[str, dict]:
    return {_s(r.get("id")): r for r in rows or [] if isinstance(r, dict) and _s(r.get("status")) != "削除"}


class Sources:
    """要件と問合せの原本を、ID で引けるようにしたもの。"""

    def __init__(self, br=(), fn=(), screens=(), inquiries=()):
        self.br, self.fn, self.screens = _live(br), _live(fn), _live(screens)
        self.inquiries = _live(inquiries)
        is_internal = _inquiries().is_internal
        self.internal = {k for k, r in self.inquiries.items() if is_internal(r)}
        self.reflected: dict[str, list[str]] = {}   # 項目の ID → その項目に反映したと書いた問合せ
        for iid, r in self.inquiries.items():
            for target in _ids(r.get("reflected_to") or []):
                of_business = _BP_PART.match(target)   # 業務の状態・手順に反映した問合せは、その業務の行に出す
                self.reflected.setdefault(of_business[1] if of_business else target, []).append(iid)

    def br_row(self, rid: str):
        r = self.br.get(rid)
        return (BR_PLACE, rid, _first(r.get("title") or r.get("label")) or NO_SUMMARY, "—") if r else None

    def fn_row(self, rid: str):
        r = self.fn.get(rid)
        return (FN_PLACE, rid, _first(r.get("description") or r.get("label") or r.get("name")) or NO_SUMMARY, "—") if r else None

    def screen_row(self, rid: str):
        r = self.screens.get(rid)
        if not r:
            return None
        return (SC_PLACE, rid, _first(r.get("purpose") or r.get("description") or r.get("label") or r.get("name")) or NO_SUMMARY, "—")

    def inquiry_row(self, rid: str):
        if rid in self.internal:
            return None
        r = self.inquiries.get(rid)
        if r is None:
            return None
        day = _s((r.get("answer") if isinstance(r.get("answer"), dict) else {}).get("answered_on"))
        status = _s(r.get("status"))
        status = status[:-1] if status.endswith("済み") else status   # 前の書き方（「回答済み」）も今の書き方にそろえる
        if status in ("下書き", "送付済"):
            day = "回答待ち"
        elif status == "仮置き":
            day = f"{day}\n（仮置き。回答待ち）" if day else "仮置き。回答待ち"
        return (INQ_PLACE, rid, _s(r.get("summary")) or NO_SUMMARY, day or "—")

    def rows(self, fns=(), screens=(), brs=(), inquiries=(), uses: str = "", own: str = "") -> list[tuple[str, str, str, str]]:
        """項目 1 つの行。並びは、項目のもとの機能・画面の行、業務要件、問合せ（番号の順）。無ければ「紐づけなし」の 1 行。
        own は項目の ID（この ID を reflected_to に書いた問合せも足す）。"""
        out = [self.fn_row(i) for i in dict.fromkeys(fns)] + [self.screen_row(i) for i in dict.fromkeys(screens)]
        out += [self.br_row(i) for i in dict.fromkeys(brs)] + [self.inquiry_row(i) for i in sorted({*inquiries, *self.reflected.get(own, [])}, key=_order)]
        out = [r for r in out if r]
        return out or [(NONE, "—", f"使う機能: {uses or '—'}", "—")]


# ---------------------------------------------------------------- 業務ごとの基本設計書
def design_sources(m) -> Sources:
    """design_books.Model から。問合せは原本の置き場所から読む。"""
    doc = None
    if m.root:
        for p in sorted((m.root / "docs/01-requirements").rglob("inquiries.yaml")):
            if "candidates" not in p.parts:
                doc = m._yaml(p)
                break
    return Sources(m.br.values(), m.fr.values(), m.fr_screens.values(), (doc or {}).get("items") if isinstance(doc, dict) else ())


def _business_overview(src: Sources, m, g: dict) -> list[tuple[str, str, str, str]]:
    bp = _s(g.get("bp"))
    brs = [k for k, b in src.br.items() if bp and _s(b.get("process")) == bp]
    fn_names = "・".join(m.name(f) for f in g.get("functions") or [])
    return src.rows(brs=brs, inquiries=_ids((m.bp.get(bp) or {}).get("inquiry") or []), uses=fn_names, own=bp)


def design_items(m, g: dict, labels: dict[str, str], entities) -> list[Item]:
    """業務の基本設計書 1 冊の項目。labels はシートの名前（番号つき）、entities は [(データの名前, {機能の ID: 操作})]。"""
    src = design_sources(m)
    out: list[Item] = [(labels.get("業務の概要", "業務の概要"), f"{g['name']}（業務の全体）", _business_overview(src, m, g))]
    design = {stem: {_s(x.get("id")): x for x in m.items(stem)} for stem in ("functions", "screens", "reports", "batches", "interfaces")}

    def label_of(*names: str) -> str:
        return next((labels[n] for n in names if n in labels), names[0])

    def name_of(stem: str, rid: str) -> str:
        return _s((design[stem].get(rid) or {}).get("name")) or m.name(rid)

    for stem, key, sheets in (("functions", "functions", ("機能", "機能要件")), ("screens", "screens", ("画面",)),
                              ("reports", "reports", ("帳票",)), ("batches", "batches", ("バッチ",)),
                              ("interfaces", "interfaces", ("外部 IF",))):
        for rid in g.get(key) or []:
            x = design[stem].get(rid) or {}
            inq = _ids(x.get("inquiry") or [])
            if stem == "functions":
                req = m.fr.get(rid) or {}
                rows = src.rows(fns=[rid], brs=_ids(req.get("br") or []), inquiries=inq + _ids(req.get("inquiry") or []), own=rid)
            elif stem == "screens":
                req = m.fr_screens.get(rid) or {}
                rows = src.rows(screens=[rid], inquiries=inq + _ids(req.get("inquiry") or []), own=rid,
                                uses="・".join(m.name(f) for f in _ids(req.get("functions") or x.get("functions") or [])))
            else:
                fns = _ids(x.get("fn") or [])
                rows = src.rows(fns=fns, inquiries=inq, uses="・".join(m.name(f) for f in fns), own=rid)
            out.append((label_of(*sheets), name_of(stem, rid), rows))
    for en, ops in entities:
        e = m.entity(en) or {}
        uses = "・".join(dict.fromkeys(m.name(f) for c in "CRUD" for f, o in ops.items() if c in o))
        out.append((labels.get("データ", "データ"), m.ref(e.get("id")) if e else en, src.rows(inquiries=_ids(e.get("inquiry") or []), uses=uses, own=_s(e.get("id")))))
    return out


def business_list_items(m, groups: list[dict], label: str) -> list[Item]:
    """基本設計書の HTML（業務の一覧）の項目は、業務。各業務の中の項目は、業務ごとの Excel に出る。"""
    src = design_sources(m)
    return [(label, g["name"], _business_overview(src, m, g)) for g in groups]


# ---------------------------------------------------------------- システム要件定義書
def requirement_items(data: dict) -> list[Item]:
    """システム要件定義書の項目は、機能要件と想定の画面。data は {原本の名前（拡張子なし）: 中身}。並びは原本の順。"""
    def get(stem: str, key: str) -> list:
        d = data.get(stem)
        return [r for r in (d.get(key) or []) if isinstance(r, dict)] if isinstance(d, dict) else []
    src = Sources(get("business-requirements", "items"), get("functional-requirements", "items"),
                  get("functional-requirements", "screens"), get("inquiries", "items"))
    name = lambda r: _s(r.get("name") or r.get("label") or r.get("id"))   # noqa: E731
    out: list[Item] = []
    for f in src.fn.values():
        out.append(("機能要件", name(f), src.rows(brs=_ids(f.get("br") or []), inquiries=_ids(f.get("inquiry") or []), uses=name(f), own=_s(f.get("id")))))
    for sc in src.screens.values():
        uses = "・".join(RM.norm((src.fn.get(i) or {}).get("name") or i) for i in _ids(sc.get("functions") or []))
        out.append(("画面一覧", name(sc), src.rows(inquiries=_ids(sc.get("inquiry") or []), uses=uses, own=_s(sc.get("id")))))
    return out


# ---------------------------------------------------------------- 表の文
def lead(items: list[Item]) -> str:
    text = f"この文書の項目 {len(items)} 件が、どの要件・どの問合せで決まったかを示す。"
    lost = [chapter for chapter, _, rows in items if rows[0][0] == NONE]
    if lost:
        kinds = "・".join(dict.fromkeys(re.sub(r"^\d+\.\s*", "", c) for c in lost))
        text += f"\n要件・問合せに直接ひも付かない項目は {len(lost)} 件（{kinds}）で、「{NONE}」と書き、使う機能を示す。"
    return text


# ---------------------------------------------------------------- Excel
def excel(ws, row: int, items: list[Item]) -> int:
    """row の行から表を書く。返すのは最後の行。項目の章と名前は全部の行に書き、2 行目からは薄い字（doc_style.excel_repeat_labels）。"""
    from openpyxl.styles import Alignment, Font
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.page import PageMargins

    import doc_layout as DL
    import doc_style as ST
    last_col = get_column_letter(len(HEADS))
    for c, w in enumerate(WIDTHS, 1):   # 了承した見本の列の幅（1 単位 = 7px に余白 5px）を、本の標準の字の数字幅に割り直す
        ws.column_dimensions[get_column_letter(c)].width = round((w * 7 + 5) / DL.digit_px(ws), 2)
    ws.page_margins = PageMargins(left=0.5, right=0.5, top=0.55, bottom=0.8)
    ws.oddFooter.center.text = "&P / &N"
    title = ws.cell(row=row, column=1, value=TITLE)
    ST.excel_title(title)
    note = ws.cell(row=row + 1, column=1, value=lead(items))
    ST.excel_note(note)
    for r in (row, row + 1):
        ws.merge_cells(f"A{r}:{last_col}{r}")
    ws.row_dimensions[row + 1].height = DL.row_height_pt(lead(items).count("\n") + 1, DL.font_size(note))
    head = row + 2
    for c, h in enumerate(HEADS, 1):
        ws.cell(row=head, column=c, value=h)
    r, spans = head, []
    for chapter, name, rows in items:
        first = r + 1
        for place, rid, summary, day in rows:
            r += 1
            for c, v in enumerate((chapter if r == first else None, name if r == first else None, place, rid, summary, day), 1):
                ws.cell(row=r, column=c, value=v)
        spans.append((first, r))
    ST.excel_table(ws, head, 1, r, len(HEADS))
    for c in range(1, len(HEADS) + 1):
        ws.cell(row=head, column=c).alignment = Alignment(wrap_text=True, vertical="center", horizontal="center")
    for first, end in spans:
        f = ws.cell(row=first, column=2).font
        ws.cell(row=first, column=2).font = Font(name=f.name, sz=f.sz, color=f.color, bold=True)
        for col in (1, 2):
            ST.excel_repeat_labels(ws, first, end, col)
        for k in range(first, end + 1):
            for col in range(1, len(HEADS) + 1):
                ws.cell(row=k, column=col).alignment = Alignment(wrap_text=True, vertical="center",
                                                                 horizontal="center" if col == 4 else None)
    DL.fit_rows(ws, head, r)
    ws.auto_filter.ref = f"A{head}:{last_col}{r}"
    ws.freeze_panes = f"A{head + 1}"
    ST.excel_no_formulas(ws)
    return r


# ---------------------------------------------------------------- HTML
def on_page(d: dict) -> bool:
    """この表を頁の末尾に足す文書か（システム要件定義書と、業務ごとの基本設計書の頁だけ）。"""
    each = d.get("each")
    return d.get("xlsx") == "req" or (isinstance(each, dict) and each.get("of") == "businesses")


def html(items: list[Item]) -> str:
    """閉じた表（印刷では開く。開け閉めは render.py の JS）。項目の章と名前は全部の行に書き、2 行目からは薄い字。"""
    if not items:
        return ""
    esc = _html.escape
    br = lambda v: esc(v).replace("\n", "<br>")   # noqa: E731
    body = []
    for chapter, name, rows in items:
        for k, (place, rid, summary, day) in enumerate(rows):
            cls = "rep" if k else "item"
            # c-short は折り返さない（原本の改行の所だけで折る）。任せると日付や文書の名前が字の途中で割れる
            cells = [(f"{cls} c-short", chapter), (cls, name), ("c-short", place), ("c-id", rid), ("", summary), ("c-short", day)]
            body.append('<tbody class="rec"><tr>' + "".join(
                f'<td class="{c}" data-label="{esc(h)}">{br(v)}</td>' for h, (c, v) in zip(HEADS, cells)) + "</tr></tbody>")
    n = len(body)
    filt = (f'<div class="tbar"><label>表の中を絞り込む <input type="search" data-filter="origins" placeholder="名前・ID"></label>'
            f'<span class="count" id="origins-n" aria-live="polite">{n} 件</span></div>') if n > 12 else ""
    head = "".join(f'<th scope="col">{esc(h)}</th>' for h in HEADS)
    return (f'<details class="origins" id="{ANCHOR}"><summary>{esc(TITLE)}（{n} 行）</summary><p class="sec-lead">{br(lead(items))}</p>{filt}'
            f'<div class="table-wrap{" tall" if n > 12 else ""}" tabindex="0" role="region" aria-label="{esc(TITLE)}（{n} 件）">'
            f'<table class="rt" id="origins"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div></details>')
