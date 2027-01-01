"""req_sheet — システム要件定義書（DOC-R02）の Excel（オーナー指摘 2026-12-20）。

スライドでは表しにくい細かい表を Excel に置く。中身は原本の YAML から作り、新しい事実は足さない。

- 機能要件: 1 行 = 1 機能。業務 → 機能 → 種類 → 処理概要 の並び（業務の順 → 原本の順。tools/req_model.py の fn_by_process）。
  複数の業務にまたがる機能は「業務」の欄に業務を全部書き（改行で区切る）、右の業務ごとの印の列（●）にも全部付ける。
  印の列で絞り込めば、どの業務を選んでもその業務に入る機能が全部出る（業務の欄の「…を含む」の絞り込みでも同じ）
- 画面一覧: 1 行 = 1 画面（想定）。種類にプルダウン（docs/lists.yaml の screen_type）
- 画面の遷移: 1 行 = 1 遷移。原本の遷移先か、種類から推したもの（推定）か
- 状態: 1 行 = 業務の対象の状態の 1 遷移。業務・対象・遷移元・遷移先・きっかけ・判断・条件・誰が・関わる機能・問合せ（社内向けの番号は出さない）。
  業務と対象にプルダウン（この表の値）。関わる機能は遷移の fn、無ければ業務と対象の名前から推したもの（「推定」）

- サブシステム（分けた版のときだけ。tools/subsystems.py）: 全体の版はサブシステムの一覧のシートを先頭に置く。
  サブシステム別の版は、機能要件・画面がその版の行だけになり、状態はそのサブシステムの業務の分だけにする

体裁は templates/style.yaml（doc_style）。各シートは見出しの行を固定し、絞り込み（オートフィルタ）を付ける。

使い方（render.py から呼ぶ）:
  req_sheet.build(data, path, today, lay, lists) -> list[str]（警告。機能要件が無ければ作らず理由を返す）
"""
from __future__ import annotations

import pathlib

import diagrams as DG
import doc_layout as DL
import doc_style as ST
import origins
import req_model as RM

# 列: (見出し, 幅, 種類)。種類 id は ID の列（右の細い列・文を言い換えない）、text は文、mark は業務ごとの印
FN_COLS = [("業務", 16, "text"), ("機能", 26, "text"), ("種類", 8, "text"), ("処理概要", 56, "text"), ("使う人", 18, "text"),
           ("入力", 30, "text"), ("出力", 30, "text"), ("決まり", 40, "text"), ("量", 30, "text"), ("例外", 40, "text"),
           ("ID", 9, "id")]
SC_COLS = [("画面", 24, "text"), ("種類", 12, "text"), ("使う人", 22, "text"), ("端末", 14, "text"), ("目的", 50, "text"),
           ("載る機能", 36, "text"), ("業務", 18, "text"), ("行き先の画面", 30, "text"), ("ID", 8, "id")]
FL_COLS = [("画面", 26, "text"), ("行き先の画面", 26, "text"), ("遷移の出どころ", 14, "text"), ("元の ID", 9, "id"), ("行き先の ID", 9, "id")]
SS_COLS = [("サブシステム", 22, "text"), ("受け持つ範囲", 50, "text"), ("持ち主", 22, "text"), ("業務", 30, "text"),
           ("行の数", 30, "text"), ("版", 34, "text"), ("ID", 9, "id")]
ST_COLS = [("業務", 16, "text"), ("対象", 10, "text"), ("遷移元", 13, "text"), ("遷移先", 13, "text"), ("きっかけ", 40, "text"),      # 幅の合計 232（A3 横 1 頁）
           ("判断", 30, "text"), ("条件", 30, "text"), ("誰が", 22, "text"), ("関わる機能", 36, "text"), ("機能の出どころ", 12, "text"), ("問合せ", 10, "id")]
FALLBACK_LISTS = {"screen_type": {"label": "画面の種類", "values": list(RM.SCREEN_TYPES)},
                  "fn_kind": {"label": "機能要件の種類", "values": ["機能", "帳票", "データ", "外部IF"]}}


def _txt(v) -> str:
    if v in (None, "", []):
        return ""
    if isinstance(v, list):
        return "\n".join(_txt(x) for x in v if _txt(x))
    if isinstance(v, dict):
        return "\n".join(f"{k}: {_txt(x)}" for k, x in v.items() if _txt(x))
    return str(v)


def _names(ids, idx: dict[str, str]) -> str:
    return "\n".join(idx.get(RM.norm(i), RM.norm(i)) for i in RM.as_list(ids) if RM.norm(i))


def _sheet(ws, cols, rows: list[list], *, note: str, lists_cols: dict | None = None, lists: dict | None = None,
           wb=None, freeze: str = "B2") -> list[str]:
    """見出し 1 行 + 本体。文の列の ID を日本語に（人は呼び名・機能は名前）。絞り込み・見出しの固定・印刷の向き。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    widths = DL.number_widths(ws, [(h, w) for h, w, _ in cols], rows, paper="A3")
    for j, ((h, _, _), w) in enumerate(zip(cols, widths), 1):
        ws.cell(row=1, column=j, value=h)
        ws.column_dimensions[get_column_letter(j)].width = w
    for i, r in enumerate(rows, 2):
        for j, v in enumerate(r, 1):
            kind = cols[j - 1][2]
            if isinstance(v, str) and kind == "text":
                v = DG.reader(v)
            c = ws.cell(row=i, column=j, value=v if v not in ("",) else None)
            c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if kind == "mark" else None)
    last = max(len(rows) + 1, 2)
    id_col = next((j for j, c in enumerate(cols, 1) if c[2] == "id"), None)
    ST.excel_table(ws, 1, 1, last, len(cols), id_col=id_col)
    ws.auto_filter.ref = f"A1:{get_column_letter(len(cols))}{last}"
    DL.fit_rows(ws, 1, last)
    nc = ws.cell(row=last + 2, column=1, value=note)
    ST.excel_note(nc)
    ws.merge_cells(start_row=last + 2, end_row=last + 2, start_column=1, end_column=min(len(cols), 8))
    ws.row_dimensions[last + 2].height = DL.row_height_pt(3, ST.pt("note", "excel"))
    DL.print_setup(ws, (1, 1), {"paper": "A3", "orientation": "landscape", "fit_width": True}, freeze=freeze)
    warns = []
    for col_name, list_name in (lists_cols or {}).items():
        j = next((k for k, c in enumerate(cols, 1) if c[0] == col_name), None)
        if j is None:
            continue
        w = DL.add_dropdown(wb, ws, j, 2, last + 50, list_name, lists or {})
        if w:
            warns.append(f"{ws.title}: {w}")
    return warns


def build(data: dict, path: pathlib.Path, today: str = "", lay: dict | None = None, lists: dict | None = None) -> list[str]:
    import render_forms
    from openpyxl import Workbook
    fr = data.get("functional-requirements") if isinstance(data.get("functional-requirements"), dict) else {}
    br = data.get("business-requirements") if isinstance(data.get("business-requirements"), dict) else {}
    if not RM.rows(fr):
        return ["システム要件定義書の Excel: 機能要件が無い（作らなかった）"]
    DG.set_people(data)
    lists = dict(lists or {})
    for k, v in FALLBACK_LISTS.items():   # 案件の lists.yaml に無い一覧は汎用版の既定で（プルダウンが無くならないように）
        lists.setdefault(k, v)
    procs = RM.process_names(br)
    fn_name = {RM.norm(f.get("id")): RM.norm(f.get("label") or f.get("name")) for f in RM.rows(fr)}
    scs = RM.rows(fr, "screens")
    sc_name = {RM.norm(s.get("id")): RM.norm(s.get("label") or s.get("name")) for s in scs}
    wb = Workbook()
    ST.excel_workbook(wb)
    warns: list[str] = []
    split = data.get("_split") if isinstance(data.get("_split"), dict) else None
    first = None
    if split and not split.get("subsystem"):   # 分けた版の全体: サブシステムの一覧（tools/subsystems.py）
        import subsystems as SS
        rows_ = SS.overview_rows(split["srcs"], split.get("docs"))
        first = wb.active
        first.title = "サブシステム"
        n = sum(1 for r in rows_ if SS.SS_ID.match(r["id"]))
        warns += _sheet(first, SS_COLS, [[r["name"], r["scope"], _txt([DG.reader(x) for x in RM.as_list(r["owner"])]),
                                          _names(r["processes"], procs), SS.count_text(r["counts"]),
                                          (f"{r['doc']['name']}（{r['doc']['id']}）" if r.get("doc") else ("この全体の版" if r["id"] == SS.COMMON else "—")),
                                          r["id"] if SS.SS_ID.match(r["id"]) else ""] for r in rows_],
                        note=f"システム要件をサブシステム {n} 個に分けた。各版にはそのサブシステムの行だけを載せ、全サブシステムに共通の行は"
                             "この全体の版に載せる。複数のサブシステムに属する行は属する全部の版に載せた。行の数は機能要件の種類と画面の件数。")

    # 機能要件（業務単位）
    pairs = RM.fn_by_process(fr, br)
    used = [b for b in procs if any(b in ps for _, ps in pairs)]
    cols = FN_COLS + [(procs[b], min(14, max(6, 2 * len(procs[b]))), "mark") for b in used]   # 印の列: 見出しの業務の名前が折り返して読める幅
    rows = []
    for it, ps in pairs:
        rows.append([_names(ps, procs) or "（業務が引けない）", RM.norm(it.get("name") or it.get("label")), RM.norm(it.get("kind") or "機能"),
                     _txt(it.get("description")), _txt(it.get("roles")), _txt(it.get("inputs")), _txt(it.get("outputs")),
                     _txt(it.get("rules")), _txt(it.get("volume")), _txt(it.get("exceptions")), RM.norm(it.get("id"))]
                    + ["●" if b in ps else "" for b in used])
    ws = wb.create_sheet("機能要件") if first is not None else wb.active
    ws.title = "機能要件"
    n_multi = sum(1 for _, ps in pairs if len(ps) > 1)
    warns += _sheet(ws, cols, rows, wb=wb, lists=lists, lists_cols={"種類": "fn_kind"}, freeze="C2",
                    note=f"機能要件 {len(pairs)} 件を業務ごとに並べた（業務 → 機能 → 処理概要）。業務は、機能の根拠の業務要件が属する業務からたどる。"
                         f"複数の業務にまたがる機能 {n_multi} 件は「業務」の欄に全部の業務を書き、最初の業務の所に置いた。"
                         "右の業務ごとの列の ● で絞り込むと、その業務に入る機能が全部出る。画面は「画面一覧」のシートにある。")

    # 画面一覧
    edges = RM.screen_edges(scs)
    to_of: dict[str, list[str]] = {}
    for e in edges:
        to_of.setdefault(e["from"], []).append(sc_name.get(e["to"], e["to"]) + ("（推定）" if e["inferred"] else ""))
    srows = [[RM.norm(s.get("label") or s.get("name")), RM.stype(s), _txt(s.get("users")), "・".join(map(RM.norm, RM.as_list(s.get("device")))),
              _txt(s.get("purpose")), _names(s.get("functions"), fn_name), _names(s.get("bp"), procs),
              "\n".join(to_of.get(RM.norm(s.get("id")), [])), RM.norm(s.get("id"))] for s in scs]
    warns += _sheet(wb.create_sheet("画面一覧"), SC_COLS, srows, wb=wb, lists=lists, lists_cols={"種類": "screen_type"},
                    note=f"想定の画面 {len(scs)}。要件定義の段の想定で、画面の項目と細かな遷移は設計で決める。"
                         "「行き先の画面」の（推定）は、遷移先の記載が無く画面の種類から推したもの。")

    # 画面の遷移
    frows = [[sc_name.get(e["from"], e["from"]), sc_name.get(e["to"], e["to"]), "推定" if e["inferred"] else "記載", e["from"], e["to"]] for e in edges]
    warns += _sheet(wb.create_sheet("画面の遷移"), FL_COLS, frows, wb=wb,
                    note=f"遷移 {len(edges)} 本（うち推定 {sum(1 for e in edges if e['inferred'])}）。推定は、遷移先の記載が無い画面について、"
                         "検索と一覧 → 同じ業務の照会（無ければ登録・更新）・照会 → 同じ業務の登録・更新・ログイン → メニュー・"
                         "メニュー → 他の画面から入らない画面 と推した。図はシステム要件定義書の画面の遷移図。")

    # 状態
    st = RM.state_rows(br, fr)
    if split and split.get("subsystem"):   # サブシステム別の版: そのサブシステムの業務の状態だけ（業務が無ければ版の機能の業務）
        import subsystems as SS
        sdef = next((x for x in SS.definitions(split["srcs"]) if SS._s(x.get("id")) == split["subsystem"]), {})
        mine = {RM.norm(x) for x in RM.as_list(sdef.get("processes"))} or {b for _, ps in pairs for b in ps}
        st = [r for r in st if r["process"] in mine]
    import inquiries as IQ
    inq = data.get("inquiries")      # 問合せ一覧にある客先向けの番号だけを出す（一覧の原本が無ければ、書いた番号のまま）
    shown = None if not isinstance(inq, dict) else {RM.norm(q.get("id")) for q in RM.rows(inq) if not IQ.is_internal(q)}
    trows = [[r["process_name"], r["of"], r["from"], r["to"], r["trigger"], r["decision"], r["when"], _txt(r["by"]),
              _names(r["fns"], fn_name), r["fn_from"], "\n".join(i for i in r["inquiry"] if shown is None or i in shown)] for r in st]
    sws = wb.create_sheet("状態")
    objs = {"st_process": {"label": "業務", "values": list(dict.fromkeys(r[0] for r in trows)) or ["—"]},
            "st_of": {"label": "対象", "values": list(dict.fromkeys(r[1] for r in trows)) or ["—"]}}
    warns += _sheet(sws, ST_COLS, trows, wb=wb, lists={**lists, **objs}, lists_cols={"業務": "st_process", "対象": "st_of"},
                    note=f"業務の対象の状態の遷移 {len(trows)} 行（{len(objs['st_of']['values'])} 対象）。1 行 = 1 遷移。"
                         "判断は分かれ目の問い、条件はその出口の条件。関わる機能は遷移に記載した機能、無ければその業務の機能のうち"
                         "名前・説明・出力に対象の名前が出てくるもの（「推定」）。状態の遷移の図は業務要件定義書にある。"
                         "問合せは、その遷移の決めに関わる問合せの番号（中身は問合せ一覧）。")
    render_forms.source_sheet(wb, "本表はシステム要件定義書の機能要件・想定の画面一覧と、業務要件定義書の業務（業務の順・状態の遷移）から作った。",
                              {"date": today}, origins.requirement_items(data))
    render_forms.finish_book(wb, lay or {})
    for ws_ in wb.worksheets:   # この本は数式を書かない。「=」で始まる原本の文を数式にしない
        ST.excel_no_formulas(ws_)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return warns
