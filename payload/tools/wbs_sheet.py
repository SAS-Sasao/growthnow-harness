#!/usr/bin/env python3
"""wbs_sheet — WBS の Excel（DOC-P02。自前の様式）。原本は plan.yaml の wbs（形は schemas.md の「詳細な WBS」）。

PJ 計画書の WBS は大日程（schedule の上の段）だけを持ち、作業の細かい分解と予実はこの Excel で持つ（2026-12-20 オーナー指摘）。

段（2026-12-22 オーナー決定。指摘 138）:
  L1 = フェーズ（schedule の一番上の段）・L2 = 領域（area）・L3 = 作業範囲（scope）・L4 = タスク（task）・
  L5 = 成果物（deliverable。文書なら文書 ID・名前・章の範囲）・L6 = 作業の段（steps）。
  日付と状況と遅延を持つのは L1（L6 のまとめ）と L6 の行だけ。L2〜L5 の行は空欄

シート:
- フェーズごとのシート（L1 = schedule の一番上の段）
  見える列: L1・L2 領域・L3・L4・L5 成果物・L6 作業・チーム・担当者・状況（プルダウン）・
      予定の開始・予定の終了・実績の開始・実績の終了・遅延（日）。右に日単位の線表（月・週・日の見出し）。見出しの上に色の凡例
  隠した列（遅延の右。グループにしない隠した列）: 段・元の順。並べ替えの戻しと集計に使う
  - 行と列のグループ（＋／−）は付けない（2026-12-20 オーナー指摘 106「グループ化機能はいらない」）
  - L1〜L5 は、その段の行とその下の全部の行に値を書く（空欄にしない。絞り込み・並べ替えで値が残る。オーナー指摘 108）。
    同じ値が続くかたまりの最初の行（その段の行）だけ黒字で、狭い幅の列から右の空いた列へはみ出して読ませる（線表を広く見せる。8d）。
    2 行目からは字の色を行の背景の色にして見せない。見せ方は条件付き書式（上の行と同じ値で、上の行が見えていれば背景の色・
    それ以外は黒）で持ち、並べ替え・絞り込みの後も、かたまりの最初の見える行が黒になる。元の順の見え方はセルの字の色にも入れておく
    （条件付き書式を読まない道具と visual_check のため）。文の列は折り返さず 1 行。L6・チーム・担当者は、同じ行の右に値があるので
    一番長い値の幅（シートごと）
  - 行の背景の色: 各段の行に付ける。L1 が一番濃く、下がるほど薄く、L5・L6 の行は L4 と同じ（指摘 138 e）
  - WBS 番号（目次と同じ形「2」「2-1」「2-1-1」…。段の数だけつなぐ）は表に置かず、別紙「WBS 番号の一覧」に 1 行 1 件で出す（106）。
    一覧には文書 ID・章の範囲・ファイルの列も持つ。フェーズのシートの行とは「元の順」の番号でつなぐ
  - L5 の文書の行は、セルのコメントに章の名前とファイルの置き場所を持つ
  - チームは by（無ければ person の PJ の体制の所属）、担当者は person（8f）
  - L6 の名前が既定の作業より長いときは「（2 回目）」を「 2」に縮め、元の名前はセルのコメントに
  - L1 の行は下の L6 の行のまとめを数式で持つ（予定・実績の開始 = 最小、終了 = 最大、状況 = まとめ）。
    遅延は自分の予定の終了と実績の終了（終わっていなければ L6 の最後の実績と今日の遅い方）で決める（L6 の遅延の最大にしない）
  - 作業に分けない成果物は、L5 の行の下に L6 の列が「一括」の 1 行（その行で予実を持つ）
  - 遅延: 遅れなしは空白。終わった作業は 実績の終了 − 予定の終了、終わっていない作業は今日が予定の終了を過ぎたら 今日 − 予定の終了。
    暦日か営業日かは「休日」のシートで切り替える（既定は暦日）。1 以上は赤字（8h）
  - 線表（矢羽根）: 1 行の上の段 = 予定（状況の淡い色）、下の段 = 実績（状況の濃い色。指摘 138 b）。条件付き書式で状況と日付から描く
    （状況と日付を直せば色と長さが変わる）。予定の終了を過ぎた実績は赤、終わっていないのに予定の終了を過ぎた日は上の段を薄い赤。
    土日と休日は薄い網、今日の列は薄い橙
  - 色は _fill・dxf・legend の 1 か所の定義から、本体の書式と凡例の両方を作る（8e）
- 集計: フェーズ別・状況別・領域別の件数と完了の割合、チーム別と担当者別の件数と遅れ（遅れは赤字）、レビューと指摘の修正の件数、予定と実績の累計（週ごと）。
  数式で各フェーズのシートを数える（L6 の行 = 隠した段の列が 6）。グラフ付き
- WBS 番号の一覧: WBS 番号・段・L1〜L6 の名前・文書 ID・章・ファイル・チーム・担当者・シート・元の順（フェーズのシートの隠した列と同じ番号）。
  値だけ（数式なし）

成果物の行（L5）の文書: 行の doc（文書 ID）と parts（章の範囲。「1-3」「3」「1・4」）で書く。無ければ key（{工程}:{文書 ID}#{章の範囲}）、
それも無ければ deliverable（文書 ID・目録の名前・「名前（章の範囲か対象）」）から引く。どれにも当たらない行は deliverable のまま出す
（原本の前の形はそのまま読める）。目録に無い文書・章、作らない（廃止の）文書、生成の後にファイルが無い行は check_docs が知らせる（W7〜W9）
- チームと担当者: チームの一覧（短い呼び名・元の呼び名）と担当者の一覧（所属のチーム）。人が見て直すシート。フェーズのシートの
  チーム・担当者の列の入力規則の元（名前つき範囲 L_wbs_team・L_wbs_person。値の数で伸び縮みする。2026-12-20 オーナー指摘 109）
- 休日: 遅延の数え方（暦日・営業日）と休日の一覧
- リスト（隠したシート）: docs/lists.yaml の決まった一覧（状況・領域・遅延の数え方）

使い方:
  render.py が目録の xlsx: wbs の文書（DOC-P02）を作るときに build() を呼ぶ
  uv run python tools/wbs_sheet.py --sample out.xlsx     # 見本（templates/sheets/sample-wbs.yaml）から作る
"""
from __future__ import annotations

import argparse
import datetime as dt
import fnmatch
import functools
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import doc_layout as DL  # noqa: E402
import doc_style as ST  # noqa: E402
import tailor  # noqa: E402

HERE = pathlib.Path(__file__).resolve().parent.parent
SAMPLE = HERE / "templates/sheets/sample-wbs.yaml"

DEFAULT_STEPS = ["作成", "内部レビュー", "内部指摘の修正", "客先レビュー", "客先指摘の修正"]
DEFAULT_SPLIT = {"作成": 5, "内部レビュー": 1, "内部指摘の修正": 1, "客先レビュー": 2, "客先指摘の修正": 1}
ONE_ROW = "一括"          # 作業に分けない成果物の行の L6
STATUSES = ["未着手", "作業中", "レビュー中", "完了", "保留"]
AREAS = ["アプリ", "インフラ", "共通"]
DELAY_MODES = ["暦日", "営業日"]
DEFAULT_LISTS = {
    "wbs_status": {"label": "WBS の状態", "values": STATUSES},
    "wbs_area": {"label": "WBS の領域", "values": AREAS},
    "delay_count": {"label": "遅延の数え方", "values": DELAY_MODES},
}
# 汎用版で言い換えたフェーズの名前（古い名前 → 新しい名前）。案件の原本に古い名前が残っていても作れるが、spec_check の W2 で知らせる
OLD_PHASE_NAMES = {"稼働後の支え": "運用保守"}   # 2026-12-20 オーナー指摘 107
BASE_SHEET = "取込の基準"   # 隠したシート。Excel で直した WBS を原本に取り込むとき（tools/wbs_sync.py）の、作ったときの値
RESERVED = {"WBS 番号の一覧", "チームと担当者", "集計", "休日", "出典と生成", DL.LIST_SHEET, BASE_SHEET}

# 列（1 から）。見える左の表の列、並べ替えの戻しと集計の列（非表示）、線表の最初の列
# 日付を西暦 4 桁の普通の字で出す分（backlog 340）、見出しが 2 字の L1・L3 と状況の列を詰めた。
# L2 は「領域」の 2 字が要り、L4 は L2 と同じ幅にそろえる（106）
COLS = [("L1", "L1", 3.5), ("L2", "L2\n領域", 4.5), ("L3", "L3", 3.5), ("L4", "L4", 4.5), ("L5", "L5\n成果物", 6.5),
        ("L6", "L6 作業", 6), ("by", "チーム", 6.5), ("person", "担当者", 6.5),
        ("status", "状況", 10),   # 「レビュー中」（5 字）が入る幅。7.5 では隣の日付に隠れる（2026-12-20 確かめ）。11 → 10（backlog 340）
        ("ps", "予定の開始", 10), ("pe", "予定の終了", 10), ("as", "実績の開始", 10), ("ae", "実績の終了", 10),
        ("delay", "遅延（日）", 6)]
# 見える面の L1〜L5 は全部の行に値を書き、かたまりの 2 行目からは字を背景の色にする（2026-12-20 オーナー指摘 108）。
# そのため絞り込みは見える列で足り、絞り込み用の隠した列は持たない。段と元の順は遅延の右の非表示の列
# （グループにしない。106）。WBS 番号の列は表から外し、別紙「WBS 番号の一覧」に出す（106）
LABEL = {k: v for k, v, _ in COLS}
HIDDEN = [("level", "段", 4.5), ("order", "元の順", 6)]
ALL = COLS + HIDDEN
C = {k: i for i, (k, _, _) in enumerate(ALL, 1)}
LEAF = 6                  # 作業の段（日付と状況を持つ）。L1 はその まとめ
TEXT_KEYS = ("L1", "L2", "L3", "L4", "L5", "L6", "by", "person")
NARROW_KEYS = ("L1", "L2", "L3", "L4", "L5")    # 狭い幅に固定する列（各段の行の名前は右の空いた列へはみ出して見せる）
PATH_KEYS = ("L1", "L2", "L3", "L4", "L5")      # その段の行と下の全部の行に値を書く列（かたまりの 2 行目から字を背景の色に。108）
KEY_LEVEL = {k: i for i, k in enumerate(PATH_KEYS, 1)}   # PATH_KEYS の列が始まる段
OWN = {1: ("L1",), 2: ("L2",), 3: ("L3",), 4: ("L4",), 5: ("L5",), 6: ("L6", "by", "person")}   # 段ごとに見える面へ書く列
G0 = len(ALL) + 1                                 # 線表の最初の列
HEAD = 7                                          # 左の表の見出しの行（線表の日の行）。1 = 題・2 = 文・3〜6 = 色の凡例（線表は 5 が月・6 が週）
FIRST = HEAD + 1
SPARE = 200                                       # 数式・入力規則・条件付き書式を、最終行のあとこの行数まで付ける（行を足しても効く）
DAY_W = 3.4                                       # 日の列の幅（2 桁の日が 10pt で入る幅。2.9 では 22〜30 日が「#」になった）
MAX_TEXT_W = 28                                   # L6・チーム・担当者の列の幅の上限
DATE_FMT = "yyyy/m/d"
DATE_KEYS = ("ps", "pe", "as", "ae")
PHASE_DATE_FMT = DATE_FMT   # フェーズのシートの日付。全部のシートで西暦 4 桁の年を出す（backlog 340）
DATE_PT = ST.pt("table", "excel")   # 日付の 4 列の字の大きさ。ほかの列と同じ 10pt。入る幅は字を小さくせず、余っている列から回して作る
DATE_W = DL.date_width(DATE_PT)   # 日付の 4 列の幅（一番幅を取る「2026/12/28」が本物の Excel で「#######」にならない幅）
DATE_W_WAS = 10               # 日付の列の前の幅。広げた分は余っている列から回し、左の表の全体の幅を変えない（column_widths）
DATE_COLS = tuple(C[k] for k in DATE_KEYS)
NAME_HOLIDAYS = "休日一覧"
NAME_MODE = "遅延の数え方"


# ---------------------------------------------------------------- 成果物の行（L5）の文書
DOC_ID = re.compile(r"DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?")
KEY_DOC = re.compile(r"^[^:]+:(DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)(?:#(.*))?$")   # {工程}:{文書 ID}#{章の範囲}
PART_NO = re.compile(r"\d+(?:\.\d+)*")
MAX_DOC_ROWS = 3   # 1 つの文書を章の範囲で分ける行の上限（オーナー決定 2026-12-23）


def default_catalog() -> dict:
    import render_forms
    return render_forms.load_catalog(HERE)[0] or {}


def catalog_docs(catalog: dict | None) -> dict[str, dict]:
    """目録 → {文書 ID: 文書}。前の ID（formerly）でも引ける。"""
    docs = [d for d in (catalog or {}).get("documents") or [] if isinstance(d, dict) and d.get("id")]
    out = {str(o): d for d in docs for o in d.get("formerly") or []}
    out.update({str(d["id"]): d for d in docs})
    return out


def part_ranges(v) -> list[tuple[str, str]] | None:
    """章の範囲の書き方 → [(始め, 終わり)]。「1-3」「1〜3 章」「第 3 章」「1・4」・数・並び。読めなければ None。"""
    if isinstance(v, (list, tuple)):
        v = "・".join(str(x) for x in v)
    t = re.sub(r"[第章\s]", "", str(v if v is not None else ""))
    if not t:
        return None
    out = []
    for tok in re.split(r"[,、・]", t):
        ends = re.split(r"[-〜～~–]", tok)
        if len(ends) > 2 or not all(PART_NO.fullmatch(e) for e in ends):
            return None
        out.append((ends[0], ends[-1]))
    return out


def parts_of_text(text: str, d: dict) -> list[tuple[str, str]] | None:
    """「名前（…）」の括弧の中 → 章の範囲。「3 章」「1〜3 章」か、章の名前（「の章」は付いていてよい）。当たらなければ None。"""
    if "章" in text:
        got = part_ranges(text)
        if got:
            return got
    names = {str(p.get("name")): str(p.get("part")) for p in d.get("parts") or [] if isinstance(p, dict)}
    hit = [names.get(re.sub(r"の章$", "", t.strip())) for t in re.split(r"[・、,]", text)]
    return [(x, x) for x in hit] if hit and all(hit) else None


def parts_label(nos: list[str], d: dict) -> str:
    """章の番号の並び → 「1〜3 章」（目録の順で続くとき）か「1・4 章」。"""
    order = [str(p.get("part")) for p in d.get("parts") or []]
    if not nos:
        return ""
    at = [order.index(n) for n in nos]
    if len(nos) > 1 and at == list(range(at[0], at[0] + len(at))):
        return f"{nos[0]}〜{nos[-1]} 章"
    return f"{'・'.join(nos)} 章"


def deliverable_ref(it: dict, docs: dict[str, dict]) -> dict:
    """成果物の行 → {doc: 文書の ID, d: 目録の文書, parts: 章の番号の並び, target: 対象（1 件 1 ファイルの文書の行など）,
    problems: [目録と合わない所の文], unit: 分ける単位の ID}。原本の doc・parts → key → deliverable の順で引く。文書でなければ doc は空。
    ファイルを単位で分ける文書（目録の each・split）の key の # の後ろは、章の範囲でなく単位の ID（SS-01 など）。"""
    out = {"doc": "", "d": None, "parts": [], "target": "", "problems": [], "unit": ""}
    doc, want = _s(it.get("doc")), it.get("parts")
    m = KEY_DOC.match(_s(it.get("key")))
    if m:
        doc = doc or m[1]
        want = m[2] if want in (None, "") else want
    deliv = _s(it.get("deliverable"))
    paren = ""
    head = re.match(rf"^({DOC_ID.pattern})\s*(.*)$", deliv)
    if head:   # 「DOC-R01」「DOC-R01 1〜3 章」「DOC-D23（ログイン）」
        doc = doc or head[1]
        rest = head[2].strip()
        if rest[:1] in "（(" and rest[-1:] in "）)":
            paren = rest[1:-1]
        elif rest and want in (None, ""):
            want = rest
    else:
        best = ("", "", "")
        for did, d in docs.items():
            name = _s(d.get("name"))
            if not name or did != str(d.get("id")) or len(name) <= len(best[1]):
                continue
            if deliv == name:
                best = (did, name, "")
            elif deliv.startswith((name + "（", name + "(")) and deliv[-1:] in "）)":
                best = (did, name, deliv[len(name) + 1:-1])
        if best[0] and (not doc or doc == best[0]):
            doc, paren = best[0], best[2]
    if not doc:
        return out
    out["doc"] = doc
    d = docs.get(doc)
    if d is None:
        out["problems"].append(f"文書 ID「{doc}」が目録（documents.yaml）に無い")
        out["target"] = paren
        return out
    out["d"], out["doc"] = d, str(d.get("id"))
    if (d.get("each") or d.get("split")) and m and m[2] and want == m[2] and part_ranges(want) is None:
        out["unit"], want = m[2], None
    ranges = None
    if want not in (None, "", []):
        ranges = part_ranges(want)
        if ranges is None:
            out["problems"].append(f"章の範囲「{want}」が読めない（「1-3」「3」「1・4」の形で書く）")
        out["target"] = paren
    elif paren:
        if d.get("each") and not d["each"].get("only_large"):
            out["target"] = paren
        else:
            ranges = parts_of_text(paren, d)
            if ranges is None:
                out["target"] = paren
                # 道具（wbs_plan）が作った行の括弧は対象の名前（シナリオ名など）。人の行の括弧は章の指定として目録と合わせる
                # 作業範囲の名前で始まる括弧（「受注の章」「移行の要件」）は担当分の指し方で、章の指定ではない（番号を書けば章と読む）
                scope = _s(it.get("scope"))
                own = (scope not in ("", "共通") and re.match(re.escape(scope) + r"($|[の・（( 　])", paren) is not None
                       and not re.search(r"\d", paren))
                if d.get("parts") and not own and ("章" in paren or not _s(it.get("from"))):
                    out["problems"].append(f"「{paren}」は {out['doc']} の章（目録の parts）に無い")
    order = [str(p.get("part")) for p in d.get("parts") or [] if isinstance(p, dict)]
    for a, b in ranges or []:
        if a not in order or b not in order or order.index(a) > order.index(b):
            label = a if a == b else f"{a}〜{b}"
            out["problems"].append(f"章 {label} が {out['doc']} の章（{'・'.join(order) or '章を持たない'}）に無い")
            continue
        out["parts"] += [n for n in order[order.index(a):order.index(b) + 1] if n not in out["parts"]]
    return out


def unit_of(it: dict, docs: dict[str, dict]) -> str:
    """行が指す単位（key の単位の ID。無ければ deliverable の括弧の名前）。単位を書いていなければ空。"""
    ref = deliverable_ref(it, docs)
    return ref["unit"] or ref["target"]


def has_actual(it: dict) -> bool:
    """行か作業の段に、実績か状況が入っている。"""
    if any(it.get(k) for k in ("actual_start", "actual_end", "status")):
        return True
    return any(isinstance(x, dict) and (x.get("actual_start") or x.get("actual_end") or x.get("status")) for x in it.get("steps") or [])


def deliverable_label(it: dict, ref: dict, say) -> str:
    """L5 の見せる名前: 文書なら「DOC-R01 業務要件定義書（1〜3 章）」「DOC-D23 画面詳細設計書（ログイン）」。ほかは deliverable のまま。"""
    deliv = _s(it.get("deliverable"))
    d = ref["d"]
    if d is None:
        return (say(deliv) if deliv else ref["doc"]) or "—"
    label = f"{ref['doc']} {d.get('name')}"
    inner = ([parts_label(ref["parts"], d)] if ref["parts"] else []) + ([say(ref["target"])] if ref["target"] else [])
    return label + (f"（{'・'.join(inner)}）" if inner else "")   # 「DOC-R01 業務要件定義書（1〜3 章）」（backlog 341）


def of_items(ref: dict) -> bool:
    """成果物の行のファイルが 1 件 1 ファイル（目録の each）の方か。"""
    d = ref["d"]
    return bool(d.get("each") and (ref["target"] or not d["each"].get("only_large")))


def files_of(ref: dict) -> tuple[str, str]:
    """(置き場所の書き方, 探す形)。文書でなければ ("", "")。探す形は deliverables/ からの glob。"""
    d = ref["d"]
    if d is None:
        return "", ""
    import design_books
    if of_items(ref):
        target = design_books.safe_file(ref["target"]) if ref["target"] else ""
        pat = DP.item_file(d, f"*{target}")
        shown = f"{DP.OUT}/{pathlib.PurePosixPath(pat).parent}/" + (f"（{ref['target']}）.xlsx" if target else "")
        return shown, pat
    stem = DP.file_stem(d)
    kinds = [str((d.get("form") or {}).get("kind", "docx"))] if d.get("form") else [str(x) for x in d.get("formats") or []]
    return f"{DP.join(DP.OUT, DP.doc_dir(d), stem)}（{'・'.join(kinds)}）", DP.join(DP.doc_dir(d), f"{stem}.*")


def has_file(base: pathlib.Path, ref: dict) -> bool:
    """成果物の行のファイルが base（deliverables/）の下にあるか（W9）。"""
    import design_books
    d = ref["d"]
    if of_items(ref):   # 1 件 1 ファイルは名前が文書 ID で始まらないので、置き場所を見る
        folder = (base / DP.item_file(d, "*")).parent
        tail = design_books.safe_file(ref["target"]) + ".xlsx" if ref["target"] else ""
        own = tuple(f"{u}{ref['doc']}{sep}" for u in ("", "_") for sep in "_-")   # 文書そのもの（サブシステム別の版も）は 1 件に数えない
        names = [p.name for p in folder.glob("*.xlsx") if not p.name.startswith(own)]
        return any(not tail or n == tail or n.endswith("_" + tail) for n in names)
    stem = DP.file_stem(d)
    return any(p.name.startswith((f"{stem}.", f"_{stem}.")) for p in DP.find_files(base, ref["doc"]))


def off_activities(root: pathlib.Path) -> list[tuple[str, list[str]]]:
    """テーラリングで作らないとした作業と、当たる行の key の形。"""
    tbl = tailor.table(root)
    mine = tailor.rows(tailor.load(root), "activities", "activity")
    return [(a["activity"], tailor.activity_keys(tbl, a["activity"], mine.get(a["activity"])))
            for a in tailor.activity_rows(root) if a["create"] != "作成する"]


def check_docs(plan: dict, catalog: dict | None = None, root: pathlib.Path | None = None) -> list[tuple[str, str, str]]:
    """成果物の行の文書の検査: W7 文書 ID・章が目録に無い / W8 作らない文書（廃止・テーラリング）の行と、内部管理の文書の客先の作業 /
    W9 生成の後にファイルが無い。
    W9 は、一度でも生成した案件（deliverables/ にファイルがある）で、作成の作業（最初の作業）が終わった行だけを見る。"""
    wbs = plan.get("wbs") if isinstance(plan, dict) else None
    if not isinstance(wbs, dict):
        return []
    docs = catalog_docs(catalog if catalog is not None else default_catalog())
    base = root / DP.OUT if root else None
    rendered = bool(base and base.is_dir() and any(p.is_file() for p in base.rglob("*.*")))
    out: list[tuple[str, str, str]] = []
    seen: set[str] = set()
    off = off_activities(root) if root else []
    for i, it in enumerate(wbs.get("items") or [], 1):
        if not isinstance(it, dict):
            continue
        key = _s(it.get("key"))
        name = next((a for a, pats in off if key and any(fnmatch.fnmatchcase(key, p) for p in pats)), "")
        if name:
            out.append(("warn", "W8", f"WBS「{_s(it.get('task')) or f'{i} 行目'}」: {name}はテーラリングで「作成しない」とした作業。"
                                      "行を消すか、テーラリングを直す"))
            continue
        ref = deliverable_ref(it, docs)
        where = f"WBS「{_s(it.get('task')) or f'{i} 行目'}」の成果物「{_s(it.get('deliverable')) or ref['doc']}」"
        out += [("warn", "W7", f"{where}: {x}") for x in ref["problems"]]
        d = ref["d"]
        if d is None:
            continue
        if _s(d.get("status")) == "廃止":
            out.append(("warn", "W8", f"{where}: {ref['doc']} は作らない文書（目録で廃止）。行を消すか、作る文書に直す"))
            continue
        if tailor.excluded(d):
            out.append(("warn", "W8", f"{where}: {ref['doc']} はテーラリングで「{tailor.info(d)['create']}」とした文書。行を消すか、テーラリングを直す"))
            continue
        if tailor.info(d).get("show") == "内部管理":
            customer = [x["step"] for x in expand(it, wbs) if x["step"].startswith("客先")]
            if customer:
                out.append(("warn", "W8", f"{where}: {ref['doc']} は内部管理の文書なのに、客先の作業（{'・'.join(customer)}）がある。"
                                          "steps から外すか、テーラリングの顧客提示を直す"))
        if not rendered or ref["problems"]:
            continue
        leaves = expand(it, wbs)
        if not leaves or not (leaves[0]["status"] == "完了" or leaves[0]["actual_end"]):
            continue
        shown, pat = files_of(ref)
        if pat in seen:
            continue
        seen.add(pat)
        if not has_file(base, ref):
            out.append(("warn", "W9", f"{where}: 作成は終わっているが、生成したファイルが無い（{shown}）。render で作り直すか、行を直す"))
    return out + chapter_rows(wbs, docs, root) + (unit_rows(root, wbs, docs) if root else [])


MAX_DOC_ROWS = 3   # 1 文書の章の行の上限（tools/wbs_catalog.py の分け方と同じ）


REQ_DOC = re.compile(r"^DOC-R\d")   # 要件定義の工程の文書（番号が R の文書）。章の範囲で分けてよいのはこれだけ（オーナー決定 2026-12-23）


def chapter_rows(wbs: dict, docs: dict[str, dict], root: pathlib.Path | None = None) -> list[tuple[str, str, str]]:
    """W10: 同じ文書を章の範囲で分けた行が上限より多い（手で足した行も数える）。
    要件定義の文書（R 系）は、同じフェーズの行を全部数え、次のどれかがあれば止める（backlog 341。オーナー 2026-12-24「受注って
    色んなページにまたがるから、どこを誰が担当か分けにくい」: 行ごとの担当の範囲が、文書の連続した頁＝章の範囲で切れていること）。
    - 上限（MAX_DOC_ROWS）を超える
    - 章の範囲でない分け方（業務・機能の名前の「（受注の章）」など。1 行でも）、2 行以上に分けた中の文書全体の行
    - 1 行の中で章が続いていない（「1・4」）、行どうしで章が重なる、分けた行の全部で文書の全部の章を覆わない
    業務・サブシステムでファイルが分かれる文書（目録の each・split）の単位の行は W11 で見るので数えない（root が無ければ単位を
    引けないので、括弧の対象を持つ行は数えない）。番号の誤りで章が読めない行は W7 で出す（章の範囲でない分け方には数えない）。
    行ごとの担当（チーム）の空は W2 で出す。ほかの文書は、章の範囲で分けた行だけを文書ごとに数える（前のまま）。"""
    got: dict[tuple[str, str], list[dict]] = {}
    cache: dict = {"catalog": {"documents": list({id(d): d for d in docs.values()}.values())}}
    for it in wbs.get("items") or []:
        if not isinstance(it, dict):
            continue
        ref = deliverable_ref(it, docs)
        if ref["d"] is None or ref["unit"] or tailor.excluded(ref["d"]):
            continue
        d = ref["d"]
        if REQ_DOC.match(ref["doc"]):
            if ref["target"] and (d.get("each") or d.get("split")):
                if root is None or any(ref["target"] in u for u in units_of(root, d, cache)[1]):
                    continue
            bad_no = not ref["parts"] and not ref["target"] and bool(ref["problems"])   # 章の番号の誤り（W7 で出す）
            by_chapter = (bool(ref["parts"]) and not ref["target"]) or bad_no
            label = "章の番号の誤り" if bad_no else parts_label(ref["parts"], d) if by_chapter else \
                "・".join(x for x in (parts_label(ref["parts"], d), ref["target"]) if x) or "全体"
            got.setdefault((ref["doc"], _s(it.get("phase"))), []).append(
                {"label": label, "chapter": by_chapter, "target": bool(ref["target"]), "bad": bad_no, "at": _part_index(ref["parts"], d)})
        elif ref["parts"]:
            got.setdefault((ref["doc"], ""), []).append({"label": parts_label(ref["parts"], d), "chapter": True, "target": False,
                                                         "bad": False, "at": None})
    out = []
    for (did, _), x in got.items():
        why = []
        if len(x) > MAX_DOC_ROWS:
            why.append(f"章で分けた行が {len(x)} 行ある（上限 {MAX_DOC_ROWS} 行）")
        odd = [r["label"] for r in x if r["target"] or (not r["chapter"] and len(x) > 1)]
        if odd:
            why.append(f"章の範囲でない分け方（{'・'.join(odd)}）がある")
        if REQ_DOC.match(did) and len(x) > 1 and all(r["chapter"] for r in x) and not any(r["bad"] for r in x):
            order = [str(p.get("part")) for p in docs[did].get("parts") or [] if isinstance(p, dict)]
            gap = [r["label"] for r in x if r["at"] and r["at"] != list(range(r["at"][0], r["at"][-1] + 1))]
            if gap:
                why.append(f"章が続いていない行（{'・'.join(gap)}）がある")
            seen: dict[int, int] = {}
            for r in x:
                for i in r["at"] or []:
                    seen[i] = seen.get(i, 0) + 1
            dup = [order[i] for i in sorted(seen) if seen[i] > 1]
            if dup:
                why.append(f"章 {'・'.join(dup)} が 2 つ以上の行に入っている")
            miss = [n for i, n in enumerate(order) if i not in seen]
            if miss:
                why.append(f"章 {'・'.join(miss)} がどの行にも無い")
        if not why:
            continue
        if len(x) > 1 and len(x) <= MAX_DOC_ROWS:
            why.insert(0, f"{len(x)} 行に分けている")
        text = "。".join(why)
        out.append(("warn", "W10", f"WBS: {did} を{' ' if text[:1].isdigit() else ''}{text}: {'・'.join(r['label'] for r in x)}。"
                                   f"目次の章の連続した範囲（「1-3」の形）で、重ならず全部の章を覆う {MAX_DOC_ROWS} 行以内にまとめる"
                                   f"（分ける区切りが無ければ 1 行）"))
    return out


def _part_index(nos: list[str], d: dict) -> list[int]:
    """章の番号の並び → 目録の順の位置。章を指せば、その下の節（「2」なら「2.1」）も含める（章で切れば節も一緒に担当する）。"""
    order = [str(p.get("part")) for p in d.get("parts") or [] if isinstance(p, dict)]
    at = {i for i, n in enumerate(order) for x in nos if n == x or n.startswith(x + ".")}
    return sorted(at)


def units_of(root: pathlib.Path, d: dict, cache: dict) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """業務かサブシステムでファイルが分かれる文書の単位 → (ファイルになる単位 [(ID, 名前)], 行が指してよい単位)。分かれない文書は空。"""
    import source_yaml as yaml

    if d.get("split"):
        import subsystems
        p = root / "docs/01-requirements/03-system/architecture.yaml"
        arch = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
        units = [(_s(u.get("id")), _s(u.get("name")) or subsystems.label(u)) for u in subsystems.definitions({"architecture.yaml": arch})] \
            if arch else []
        return units, units
    each = d.get("each") if isinstance(d.get("each"), dict) else {}
    if each.get("of") == "businesses":
        import design_books
        if "biz" not in cache:
            p = root / "project.yaml"
            proj = (yaml.safe_load(p.read_text(encoding="utf-8")) or {}) if p.is_file() else {}
            m = design_books.Model(root, cache.get("catalog"), proj.get("project") or {})
            made = "design" if m.items("screens") or m.items("functions") else "req"   # 生成器がファイルにする方
            cache["biz"] = [[(_s(g["id"]), _s(g["name"])) for g in m.businesses(x)] for x in (made, "design", "req")]
        made, design, req = cache["biz"]
        return made, made + design + req
    return [], []


def unit_rows(root: pathlib.Path, wbs: dict, docs: dict[str, dict]) -> list[tuple[str, str, str]]:
    """W11: 業務・サブシステムで分かれる文書の行とファイルが 1 対 1 でない（単位に無い行・行の無いファイル・同じ単位の 2 行）。
    業務で分かれる文書は、単位の行が 1 つでもあるときだけ見る（文書の行 1 本の段は分ける前）。"""
    out: list[tuple[str, str, str]] = []
    cache: dict = {"catalog": {"documents": list({id(d): d for d in docs.values()}.values())}}
    rows: dict[str, list[tuple[dict, dict]]] = {}
    for it in wbs.get("items") or []:
        if isinstance(it, dict):
            ref = deliverable_ref(it, docs)
            if ref["d"] is not None and not tailor.excluded(ref["d"]) and _s(ref["d"].get("status")) != "廃止":
                rows.setdefault(ref["doc"], []).append((it, ref))
    for did, got in rows.items():
        d = got[0][1]["d"]
        if not (d.get("split") or d.get("each")):
            continue
        files, allowed = units_of(root, d, cache)
        if not files:
            continue
        seen: dict[str, int] = {}
        per_unit = 0
        for it, ref in got:
            word = ref["unit"] or ref["target"]
            tail = _s(it.get("key")).partition(":")[2]
            hit = next((uid for uid, name in allowed if word in (uid, name) or (not word and tail == uid)), "")
            if hit:
                per_unit += 1
                if not ref["parts"]:
                    seen[hit] = seen.get(hit, 0) + 1
            elif word and not ref["parts"]:
                per_unit += 1
                out.append(("warn", "W11", f"WBS: {did} の行「{_s(it.get('deliverable'))}」に当たるファイルが無い（分ける単位に「{word}」が無い）"))
        if not per_unit and not d.get("split"):
            continue
        out += [("warn", "W11", f"WBS: {did} の「{dict(files).get(u, u)}」の行が {n} 行ある（1 ファイルは 1 行）") for u, n in seen.items() if n > 1]
        missing = [name for uid, name in files if uid not in seen]
        if missing:
            out.append(("warn", "W11", f"WBS: {did} はファイルがあるのに WBS の行が無い: {'・'.join(missing)}"))
    return out


# ---------------------------------------------------------------- 原本 → 行
def to_date(v) -> dt.date | None:
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    m = re.match(r"^\s*(\d{4})-(\d{1,2})-(\d{1,2})\s*$", str(v or ""))
    if not m:
        return None
    try:
        return dt.date(int(m[1]), int(m[2]), int(m[3]))
    except ValueError:
        return None


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def phases_of(plan: dict) -> list[tuple[str, str, dt.date | None, dt.date | None]]:
    """schedule の一番上の段（wbs が "1" "2" のような 1 段）: [(番号, 名前, 開始, 終了)]。"""
    out = []
    for r in (plan.get("schedule") or []) if isinstance(plan, dict) else []:
        if isinstance(r, dict) and re.fullmatch(r"\d+", _s(r.get("wbs"))):
            out.append((_s(r["wbs"]), _s(r.get("label") or r.get("task")), to_date(r.get("start")), to_date(r.get("end"))))
    return out


def resolve_phase(v, phases) -> tuple[str, bool]:
    """phase の値（schedule の番号か名前）→ (フェーズの名前, schedule にあったか)。"""
    key = _s(v)
    for no, name, _, _ in phases:
        if key == no or key == name:
            return name, True
    return key, False


def allocate(start: dt.date | None, end: dt.date | None, weights: list[float]) -> list[tuple[dt.date | None, dt.date | None]]:
    """start〜end（両端を含む）を weights の比で前から順に割り振る。どの作業も 1 日以上（日数が足りなければ重ねる）。"""
    if not start or not end or end < start or not weights:
        return [(None, None)] * len(weights)
    days = (end - start).days + 1
    total = sum(weights) or 1
    out, acc = [], 0.0
    for w in weights:
        a = round(days * acc / total)
        acc += w
        b = round(days * acc / total) - 1
        a = min(a, days - 1)
        b = min(max(b, a), days - 1)
        out.append((start + dt.timedelta(days=a), start + dt.timedelta(days=b)))
    return out


def step_role(step: str) -> str:
    """作業の名前 → 担当の役（客先のレビュー = approver・レビュー = reviewer・それ以外 = by）。"""
    if "レビュー" in step:
        return "approver" if "客先" in step else "reviewer"
    return "by"


def leaf_status(x: dict) -> str:
    """状況: 書いてあればそれ。無ければ実績から（実績の終了 → 完了・実績の開始 → 作業中・どちらも無い → 未着手）。"""
    if _s(x.get("status")):
        return _s(x["status"])
    if to_date(x.get("actual_end")):
        return "完了"
    if to_date(x.get("actual_start")):
        return "作業中"
    return "未着手"


def expand(item: dict, wbs: dict) -> list[dict]:
    """成果物（L5）1 つ → L6 の作業の並び。steps が無ければ既定の 5 つ、[] なら「一括」の 1 行。"""
    defaults = {"by": item.get("by"), "reviewer": item.get("reviewer", wbs.get("reviewer")),
                "approver": item.get("approver", wbs.get("approver"))}
    steps = item.get("steps", None)
    if isinstance(steps, list) and not steps:
        return [{"step": ONE_ROW, "by": item.get("by"), "person": item.get("person"),
                 "start": to_date(item.get("start")), "end": to_date(item.get("end")),
                 "actual_start": to_date(item.get("actual_start")), "actual_end": to_date(item.get("actual_end")),
                 "status": leaf_status(item), "explicit": True}]
    if not isinstance(steps, list):
        steps = list(wbs.get("steps") or DEFAULT_STEPS)
    split = {**DEFAULT_SPLIT, **(wbs.get("split") or {})}
    rows = []
    for s in steps:
        x = dict(s) if isinstance(s, dict) else {"step": s}
        x["step"] = _s(x.get("step"))
        rows.append(x)
    base = re.compile(r"[（(].*$")   # 「客先レビュー（2 回目）」は「客先レビュー」の比で割り振る
    weights = [float(split.get(x["step"], split.get(base.sub("", x["step"]), 1)) or 1) for x in rows]
    slots = allocate(to_date(item.get("start")), to_date(item.get("end")), weights)
    out = []
    for x, (a, b) in zip(rows, slots):
        by = x.get("by") if "by" in x else defaults[step_role(x["step"])]
        # 担当者（個人）: 作業に書けばそれ。作成・修正は成果物の person（作業にチームを書いたときは継がない）。レビューは書いたときだけ
        person = x.get("person") if "person" in x else (item.get("person") if step_role(x["step"]) == "by" and "by" not in x else None)
        out.append({"step": x["step"], "by": by, "person": person,
                    "start": to_date(x.get("start")) or a, "end": to_date(x.get("end")) or b,
                    "actual_start": to_date(x.get("actual_start")), "actual_end": to_date(x.get("actual_end")),
                    "status": leaf_status(x), "explicit": bool(x.get("start") or x.get("end"))})
    return out


def number(rows: list[dict], top: str) -> None:
    """各行に WBS 番号（目次と同じ形: L1 = 「2」、L2 = 「2-1」、L3 = 「2-1-1」…）を振る。L1 は大日程の番号（無ければシートの順）。
    会議で「2-1-3 の行」と指すため（2026-12-20 オーナー指摘 8g）。並べ替えの後に戻すキーは非表示の「元の順」の列（番号の文字の順は 10 以上で崩れる）。"""
    cnt = [0] * (LEAF + 1)
    for r in rows:
        lv = r["level"]
        if lv == 1:
            cnt = [0] * (LEAF + 1)
            r["wbs"] = top
            continue
        cnt[lv] += 1
        for k in range(lv + 1, LEAF + 1):
            cnt[k] = 0
        r["wbs"] = "-".join([top] + [str(cnt[k]) for k in range(2, lv + 1)])


def team_of(plan: dict) -> dict[str, str]:
    """PJ の体制（plan.yaml の team: [{role, who}]）から、人 → チーム（role）の引き当て。who は 1 人か並び。
    同じ人が複数の行にいれば最初の行（体制の上の行）を使う。"""
    out: dict[str, str] = {}
    for r in (plan.get("team") or []) if isinstance(plan, dict) and isinstance(plan.get("team"), list) else []:
        if not isinstance(r, dict) or not _s(r.get("role")):
            continue
        ws = r.get("who")
        for w in ws if isinstance(ws, list) else [ws]:
            if _s(w):
                out.setdefault(_s(w), _s(r["role"]))
    return out


def leaf_team(lf: dict, teams: dict[str, str]):
    """作業のチーム: by（チーム）があればそれ。無ければ担当者（person）の体制の所属（並びなら、引けた最初の 1 つ）。引けなければ None。"""
    if lf.get("by") not in (None, "", []):
        return lf["by"]
    ps = lf.get("person") if isinstance(lf.get("person"), list) else [lf.get("person")]
    return next((teams[_s(x)] for x in ps if _s(x) in teams), None)


def model(plan: dict, doc_names: dict | None = None, who=None, say=None, team=None, full=None, catalog: dict | None = None) -> dict:
    """plan → {"sheets": [{"name", "phase", "start", "end", "rows"}], "first", "last", "holidays", "mode", "owners", "people"}。
    rows の 1 行: {level, wbs, L1, L2, L3, L4, L5, L6, by, person, status, ps, pe, as, ae, doc, parts, file}
    （L1 の行の数値は Excel の数式で出す。L2〜L5 の行は日付と状況を持たない）。
    by はチーム（items の by・reviewer・approver。無ければ担当者の体制の所属を引く。team で短い呼び名に）、person は担当者（個人。who で呼び名に）。
    owners はチームの並び、people は担当者の並び（集計のチーム別・担当者別）。
    full（任意）は元の呼び名: 短い呼び名と違えば by_full・person_full に持ち、Excel のセルのコメントに出す。
    catalog は文書の目録（無ければ汎用版の docs/documents.yaml と docs/templates/templates.yaml）。"""
    doc_names = doc_names or {}
    who = who or (lambda v: "・".join(map(str, v)) if isinstance(v, list) else _s(v))
    team = team or who
    say = say or (lambda v: _s(v))
    docs = catalog_docs(catalog if catalog is not None else default_catalog())
    for did, name in doc_names.items():   # 目録の名前が渡されればそれを使う（案件が名前を変えた場合）
        if did in docs and name:
            docs[did] = {**docs[did], "name": name}
    wbs = plan.get("wbs") if isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) else {}
    phases = phases_of(plan)
    items = [x for x in wbs.get("items") or [] if isinstance(x, dict)]
    at = {id(x): i for i, x in enumerate(wbs.get("items") or []) if isinstance(x, dict)}   # 原本の何番目の行か（取り込みの突き合わせ）
    groups: dict[str, dict] = {}
    order = {name: i for i, (_, name, _, _) in enumerate(phases)}
    for it in items:
        name, _ = resolve_phase(it.get("phase"), phases)
        name = name or "フェーズ未設定"
        g = groups.setdefault(name, {"name": name, "tree": {}})
        # 領域 → 作業範囲 → タスク → [items]（最初に出た順）
        g["tree"].setdefault(_s(it.get("area")) or "領域未設定", {}).setdefault(say(it.get("scope")) or "作業範囲未設定", {}) \
            .setdefault(say(it.get("task")) or "タスク未設定", []).append(it)
    sheets, owners, people, dates = [], [], [], []
    teams = team_of(plan)
    for name in sorted(groups, key=lambda n: (order.get(n, len(order)), list(groups).index(n))):
        rows = [{"level": 1, "L1": name}]
        for area, l3s in groups[name]["tree"].items():
            rows.append({"level": 2, "L1": name, "L2": area})
            for scope, l4s in l3s.items():
                rows.append({"level": 3, "L1": name, "L2": area, "L3": scope})
                for task, its in l4s.items():
                    rows.append({"level": 4, "L1": name, "L2": area, "L3": scope, "L4": task})
                    for it in its:
                        ref = deliverable_ref(it, docs)
                        l5 = deliverable_label(it, ref, say)
                        path = {"L1": name, "L2": area, "L3": scope, "L4": task, "L5": l5}
                        leaves = expand(it, wbs)
                        info = {}
                        if ref["d"] is not None:
                            info = {"doc": ref["doc"], "parts": parts_label(ref["parts"], ref["d"]), "file": files_of(ref)[0]}
                        # L5 の行は「一括」の成果物にも作る（成果物の名前を右の空いた列へはみ出して見せる。チームは L6 の行に出す）
                        note = say(it.get("note")) if it.get("note") not in (None, "") else None
                        note = note if note != l5 else None
                        tips = [note] if note else []
                        if ref["d"] is not None:
                            chapters = [f"{p.get('part')} {p.get('name')}" for p in ref["d"].get("parts") or []
                                        if str(p.get("part")) in ref["parts"]]
                            tips += (["章: " + "／".join(chapters)] if chapters else []) + ["ファイル: " + info["file"]]
                        rows.append({"level": 5, **path, **info, "item": at[id(it)],
                                     **({"L5_full": "\n".join(tips)} if tips else {})})   # セルのコメント
                        for step_no, lf in enumerate(leaves):
                            raw_tm = leaf_team(lf, teams)
                            tm = team(raw_tm) or None
                            ps = who(lf.get("person")) or None
                            longer = {}
                            if full:
                                for key, raw, shown in (("by_full", raw_tm, tm), ("person_full", lf.get("person"), ps)):
                                    f = full(raw) if raw not in (None, "", []) else None
                                    if f and f != shown:
                                        longer[key] = f
                            if tm and tm not in owners:
                                owners.append(tm)
                            if ps and ps not in people:
                                people.append(ps)
                            rows.append({"level": LEAF, **path, **info, "item": at[id(it)], "step_no": step_no,
                                         "raw_by": raw_tm, "raw_person": lf.get("person"),
                                         "L6": lf["step"], "by": tm, "person": ps, **longer,
                                         "status": lf["status"],
                                         "ps": lf["start"], "pe": lf["end"], "as": lf["actual_start"], "ae": lf["actual_end"]})
                            dates += [x for x in (lf["start"], lf["end"], lf["actual_start"], lf["actual_end"]) if x]
        ph = next((p for p in phases if p[1] == name), None)
        number(rows, ph[0] if ph else str(len(sheets) + 1))
        sheets.append({"name": name, "phase": ph[0] if ph else "", "start": ph[2] if ph else None, "end": ph[3] if ph else None,
                       "rows": rows})
    lo, hi = to_date(wbs.get("from")), to_date(wbs.get("to"))
    first = lo or (min(dates) if dates else None)
    last = hi or (max(dates) if dates else None)
    if first and last:
        first = first.replace(day=1)
        nxt = (last.replace(day=28) + dt.timedelta(days=4)).replace(day=1)
        last = nxt - dt.timedelta(days=1)
    hol = []
    for h in wbs.get("holidays") or []:
        d = to_date(h.get("date") if isinstance(h, dict) else h)
        if d:
            hol.append((d, _s(h.get("name")) if isinstance(h, dict) else ""))
    mode = _s(wbs.get("delay_days")) or "暦日"
    return {"sheets": sheets, "first": first, "last": last, "holidays": sorted(hol), "mode": mode if mode in DELAY_MODES else "暦日",
            "owners": owners, "people": people, "areas": [a for a in AREAS if any(r.get("L2") == a for s in sheets for r in s["rows"])]}


NAME_LIMIT = 16   # チーム・担当者の呼び名の幅の目安（全角 8 字。超えると spec_check の W3）


def long_names(plan: dict, who=None, team=None) -> list[tuple[str, str]]:
    """Excel のチーム・担当者の列に出す呼び名のうち、全角 8 字分を超えるもの: [(原本の値, 出す呼び名)]（重ならない）。"""
    who = who or (lambda v: "・".join(map(str, v)) if isinstance(v, list) else _s(v))
    team = team or who
    out, seen = [], set()
    teams = team_of(plan)
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    for it in [x for x in wbs.get("items") or [] if isinstance(x, dict)]:
        for lf in expand(it, wbs):
            for raw, fn in ((leaf_team(lf, teams), team), (lf.get("person"), who)):
                if raw in (None, "", []):
                    continue
                shown = fn(raw) or ""
                key = str(raw)
                if key not in seen and DL.dwidth(shown) > NAME_LIMIT:
                    seen.add(key)
                    out.append((key, shown))
    return out


# ---------------------------------------------------------------- 検査（spec_check の W から呼ぶ）
def _plain_task(v) -> str:
    """作業の名前を比べる形（空白と括弧の中の補足を除く）。"""
    return re.sub(r"\s|（[^（）]*）|\([^()]*\)", "", _s(v))


def check(plan: dict, statuses: list[str] | None = None) -> list[tuple[str, str, str]]:
    """[(error|warn, コード, 中身)]。W1 = 作れない・逆の日付（エラー）/ W2 = 抜け・食い違い（警告）。"""
    out: list[tuple[str, str, str]] = []
    for no, name, _, _ in phases_of(plan):   # 改めた名前（汎用版で言い換えた）のフェーズ。読めるが新しい名前に寄せる
        if name in OLD_PHASE_NAMES:
            out.append(("warn", "W2", f"フェーズ {no} の名前「{name}」は古い言い方。「{OLD_PHASE_NAMES[name]}」に改める"
                                      "（WBS の Excel のシート名・位置づけの図の横軸に出る）"))
    wbs = plan.get("wbs") if isinstance(plan, dict) else None
    if wbs is None:
        return out
    if not isinstance(wbs, dict):
        return [("error", "W1", "wbs の形が違う（steps・items などを持つ辞書にする）")]
    statuses = statuses or STATUSES
    phases = phases_of(plan)
    sched = [r for r in plan.get("schedule") or [] if isinstance(r, dict)]
    teams = team_of(plan)
    if _s(wbs.get("delay_days")) and _s(wbs.get("delay_days")) not in DELAY_MODES:
        out.append(("warn", "W2", f"wbs の delay_days「{wbs.get('delay_days')}」は 暦日・営業日 のどちらでもない（暦日で数える）"))
    used: set[str] = set()
    tasks: dict[str, list[str]] = {}   # フェーズの番号 → wbs のタスクの名前（W2 の二重の知らせで、重なる物を挙げる）
    for i, it in enumerate(wbs.get("items") or [], 1):
        if not isinstance(it, dict):
            out.append(("error", "W1", f"wbs の {i} 行目が辞書でない"))
            continue
        name = _s(it.get("task")) or f"{i} 行目"
        where = f"WBS「{name}」"
        if not _s(it.get("phase")):
            out.append(("error", "W1", f"{where} に L1 のフェーズ（phase）が無い"))
        else:
            ph, known = resolve_phase(it.get("phase"), phases)
            if phases and not known:
                out.append(("error", "W1", f"{where} のフェーズ「{it.get('phase')}」が schedule の一番上の段に無い"))
            if known:
                no = next(p[0] for p in phases if p[1] == ph)
                used.add(no)
                tasks.setdefault(no, []).append(_plain_task(it.get("task")))
        if not _s(it.get("task")):
            out.append(("error", "W1", f"wbs の {i} 行目に L4 のタスク（task）が無い"))
        if not _s(it.get("area")):
            out.append(("warn", "W2", f"{where} に L2 の領域（area: アプリ・インフラ・共通）が無い"))
        if not _s(it.get("scope")):
            out.append(("warn", "W2", f"{where} に L3 の作業範囲（scope。機能の単位。要件定義なら「共通」が多い）が無い"))
        if not _s(it.get("deliverable")) and not _s(it.get("doc")):
            out.append(("warn", "W2", f"{where} に L5 の成果物（deliverable）が無い（成果物の無い作業は、議事録などの記録を書く）"))
        s, e = to_date(it.get("start")), to_date(it.get("end"))
        if s and e and s > e:
            out.append(("error", "W1", f"{where} の予定の開始 {s} が終了 {e} より後"))
        steps = it.get("steps")
        if steps is not None and not isinstance(steps, list):
            out.append(("error", "W1", f"{where} の steps が並び（[...]）でない"))
            continue
        for lf in expand(it, wbs):
            w = f"{where} の「{lf['step']}」"
            if lf["start"] and lf["end"] and lf["start"] > lf["end"]:
                out.append(("error", "W1", f"{w} の予定の開始 {lf['start']} が終了 {lf['end']} より後"))
            if lf["actual_start"] and lf["actual_end"] and lf["actual_start"] > lf["actual_end"]:
                out.append(("error", "W1", f"{w} の実績の開始 {lf['actual_start']} が終了 {lf['actual_end']} より後"))
            if lf["actual_end"] and not lf["actual_start"]:
                out.append(("warn", "W2", f"{w} に実績の終了があるのに開始が無い"))
            if not lf["start"] or not lf["end"]:
                out.append(("warn", "W2", f"{w} の予定の開始・終了が無い（{name} の start・end か、作業ごとの日付を書く）"))
            if not leaf_team(lf, teams):
                role = {"reviewer": "reviewer（内部レビューの担当）", "approver": "approver（客先レビューの担当）"}.get(step_role(lf["step"]), "by")
                hint = "。担当者（person）だけ書くなら、PJ の体制（team の who）に入れるとチームを引ける" if _s(lf.get("person")) else ""
                out.append(("warn", "W2", f"{w} の担当が空（{role} にチームを書く。wbs に既定を書いてもよい{hint}）"))
            st = lf["status"]
            if st not in statuses:
                out.append(("warn", "W2", f"{w} の状況「{st}」が一覧（{'・'.join(statuses)}）に無い"))
            elif st == "完了" and not lf["actual_end"]:
                out.append(("warn", "W2", f"{w} は完了だが、実績の終了が無い"))
            elif lf["actual_end"] and st not in ("完了",):
                out.append(("warn", "W2", f"{w} に実績の終了があるのに、状況が「{st}」（完了にするか、実績の終了を消す）"))
        ph = next((p for p in phases if resolve_phase(it.get("phase"), phases)[0] == p[1]), None)
        if ph and ph[2] and ph[3] and s and e and (s < ph[2] or e > ph[3]):
            out.append(("warn", "W2", f"{where} の予定（{s}〜{e}）がフェーズ「{ph[1]}」の期間（{ph[2]}〜{ph[3]}）の外にはみ出す"))
    for no in sorted(used):
        kids = [r for r in sched if _s(r.get("wbs")).startswith(no + ".")]
        if kids:
            same = [_s(r.get("task")) for r in kids
                    if (a := _plain_task(r.get("task"))) and any(b and (a in b or b in a) for b in tasks.get(no, []))]
            names = "・".join(f"「{x}」" for x in same[:5]) + (f" ほか {len(same) - 5} 件" if len(same) > 5 else "")
            out.append(("warn", "W2", f"フェーズ {no} の作業が schedule（{len(kids)} 行）と wbs の両方にある。"
                                      "schedule は大日程（一番上の段）だけにし、細かい作業は wbs に寄せる（二重に持たない）"
                                      + (f"。同じ名前の作業: {names}" if same else "")))
    return out


# ---------------------------------------------------------------- Excel
@functools.lru_cache(maxsize=None)
def _font(**kw):   # 返した物は、ほかのセルにも使うので書き換えない（_fill も同じ）
    from openpyxl.styles import Font
    return Font(name=ST.font(), sz=kw.pop("sz", ST.pt("table", "excel")), **kw)


def _argb(name: str) -> str:
    return "FF" + ST.color(name).lstrip("#").upper()


def _mix(a: str, b: str, t: float) -> str:
    return "FF" + ST.mix(ST.color(a), ST.color(b), t).lstrip("#").upper()


def sheet_title(name: str, taken: set[str]) -> str:
    t = re.sub(r"[\[\]:*?/\\]", "・", name).strip("'") or "フェーズ"
    t = t[:31]
    base, n = t, 2
    while t in taken or t in RESERVED:
        sfx = f"（{n}）"
        t = base[:31 - len(sfx)] + sfx
        n += 1
    taken.add(t)
    return t


def quote(ws_title: str) -> str:
    return "'" + ws_title.replace("'", "''") + "'"


def days_of(m: dict) -> list[dt.date]:
    if not m["first"] or not m["last"]:
        return []
    n = (m["last"] - m["first"]).days + 1
    return [m["first"] + dt.timedelta(days=i) for i in range(n)]


SHEET_MARGIN = 14   # フェーズのシートの線表で、最後の日付の後に足す日数（遅れて実績が延びたときに見える分）


def sheet_days(m: dict, sh: dict) -> list[dt.date]:
    """フェーズのシートの線表の日付: そのフェーズの作業の日付（予定・実績）と大日程の期間だけ（全シート共通の範囲にしない）。
    始めはその週の月曜、終わりは最後の日付から SHEET_MARGIN 日後の日曜。日付が 1 つも無ければ全体の範囲。"""
    ds = [r[k] for r in sh["rows"] if r.get("level") == LEAF for k in ("ps", "pe", "as", "ae") if isinstance(r.get(k), dt.date)]
    ds += [d for d in (sh.get("start"), sh.get("end")) if isinstance(d, dt.date)]
    if not ds:
        return days_of(m)
    a = min(ds) - dt.timedelta(days=min(ds).weekday())
    b = max(ds) + dt.timedelta(days=SHEET_MARGIN)
    b += dt.timedelta(days=6 - b.weekday())
    return [a + dt.timedelta(days=i) for i in range((b - a).days + 1)]


def blocks(rows: list[dict]) -> list[int]:
    """各行のまとめの範囲の最後の行の番号（0 から）。L1〜L5 の行: 次の同じか上の段の行の手前まで。L6: 自分。"""
    ends = []
    for i, r in enumerate(rows):
        j = i
        if r["level"] < LEAF:
            while j + 1 < len(rows) and rows[j + 1]["level"] > r["level"]:
                j += 1
        ends.append(j)
    return ends


def L(key: str) -> str:
    from openpyxl.utils import get_column_letter
    return get_column_letter(C[key])


def leaf_delay(r: int) -> str:
    pe, ae = f"{L('pe')}{r}", f"{L('ae')}{r}"
    late_done = f'IF({NAME_MODE}="営業日",NETWORKDAYS({pe}+1,{ae},{NAME_HOLIDAYS}),{ae}-{pe})'
    late_open = f'IF({NAME_MODE}="営業日",NETWORKDAYS({pe}+1,TODAY(),{NAME_HOLIDAYS}),TODAY()-{pe})'
    return (f'=IF(NOT(ISNUMBER({pe})),"",IF(ISNUMBER({ae}),IF({ae}>{pe},{late_done},""),'
            f'IF(TODAY()>{pe},{late_open},"")))')


def summary_delay(r: int, a: int, b: int) -> str:
    """L1 の行の遅延: 自分の予定の終了（L6 の予定の終了の最大）と、自分の実績の終了で決める（L6 の遅延の最大にしない。
    途中の作業が遅れても、まとめの終わりが予定に収まれば遅れではない。判断の記録 8b）。
    実績の終了が無い（終わっていない）ときは、L6 の最後の実績の終了と今日の遅い方を使う（終わっていない作業と同じく、今日が予定を過ぎれば遅れ）。"""
    pe, ae = f"{L('pe')}{r}", f"{L('ae')}{r}"
    rng = f"{L('ae')}{a}:{L('ae')}{b}"
    ref = f'IF(ISNUMBER({ae}),{ae},MAX(TODAY(),IF(COUNT({rng})>0,MAX({rng}),0)))'
    late = f'IF({NAME_MODE}="営業日",NETWORKDAYS({pe}+1,{ref},{NAME_HOLIDAYS}),{ref}-{pe})'
    return f'=IF(NOT(ISNUMBER({pe})),"",IF({ref}>{pe},{late},""))'


def summary_status(a: int, b: int) -> str:
    """L1 の行の状況: 下の L6 の行（段の列が LEAF）の状況のまとめ。間の L2〜L5 の行は状況が空なので、段の列で絞って数える。"""
    rng = f"{L('status')}{a}:{L('status')}{b}"
    lv = f"{L('level')}{a}:{L('level')}{b}"
    n = f"COUNTIF({lv},{LEAF})"
    cnt = lambda v: f'COUNTIFS({rng},"{v}",{lv},{LEAF})'   # noqa: E731
    blank = cnt("")
    return (f'=IF({cnt("完了")}={n},"完了",IF({cnt("未着手")}+{blank}={n},"未着手",'
            f'IF(AND({cnt("保留")}>0,{cnt("作業中")}+{cnt("レビュー中")}=0),"保留",'
            f'IF(AND({cnt("レビュー中")}>0,{cnt("作業中")}=0,{cnt("未着手")}+{blank}=0),"レビュー中","作業中"))))')


def phase_sheet(wb, ws, sh: dict, m: dict, lists: dict, widths: dict[str, float], lay: dict) -> list[str]:
    from openpyxl.comments import Comment
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    from openpyxl.worksheet.datavalidation import DataValidation
    warns = []
    rows = sh["rows"]
    days = sheet_days(m, sh)   # 線表はこのフェーズの期間だけ（2026-12-20 試しの指摘 8a）
    last = FIRST + len(rows) - 1
    spare = last + SPARE
    nv = len(COLS)             # 見える左の表の列の数（遅延まで）
    heads = headers(sh)
    dfmt = PHASE_DATE_FMT
    vis_w = [widths.get(k, w) for k, _, w in COLS]
    # ---- 見出し（左）
    t = ws.cell(row=1, column=1, value=f"{sh['name']} の WBS")
    ST.excel_title(t)
    note = ("段は L1 = フェーズ・L2 = 領域・L3 = 作業範囲・L4 = タスク・L5 = 成果物・L6 = 作業の段。"
            "日付・状況・遅延は L1（L6 のまとめ）と L6 の行だけに持つ。"
            "線表の 1 行は上の段が予定、下の段が実績。"
            "WBS 番号・文書 ID・ファイルは別紙「WBS 番号の一覧」にある（元の順の番号でこのシートの行とつながる）。"
            "L1〜L5 の名前は全部の行に入れ、同じ名前が続く 2 行目からは字を背景と同じ色にした（絞り込みに使える）。"
            "段で絞り込むときと、並べ替えた後に元の順へ戻すときは、遅延の右の隠した列（段・元の順）を再表示する。")
    width_left = sum(vis_w)
    nc = ws.cell(row=2, column=1, value=DL.hard_wrap(note, width_left * 0.9))
    ST.excel_note(nc)
    for r_ in (1, 2):
        ws.merge_cells(start_row=r_, end_row=r_, start_column=1, end_column=nv)
    ws.row_dimensions[1].height = DL.row_height_pt(1, ST.pt("h3", "word"))
    ws.row_dimensions[2].height = DL.row_height_pt(DL.lines_needed(nc.value, width_left), ST.pt("note", "excel"))
    for r_ in range(3, HEAD):
        ws.row_dimensions[r_].height = 18
    for j, (k, label, w) in enumerate(ALL, 1):
        ws.cell(row=HEAD, column=j, value=heads[k])
        ws.column_dimensions[get_column_letter(j)].width = widths.get(k, w)
    left = legend(ws, 3, vis_w)
    if left:
        warns.append(f"色の凡例が見出しの上の行に入りきらない（{left} 件を出せなかった）")
    # ---- 行
    ends = blocks(rows)
    for i, row in enumerate(rows):
        r = FIRST + i
        for k in OWN[row["level"]]:   # 見える面は自分の段の列だけ（名前を右の空いた列へはみ出して読ませる）
            v = row.get(k)
            if v not in (None, ""):
                c = ws.cell(row=r, column=C[k], value=l6_short(v) if k == "L6" else v)
                longer = v if c.value != v else row.get(f"{k}_full")
                if longer:   # 縮めた L6 の名前・短い呼び名のチームと担当者・成果物の章とファイル: コメントに
                    c.comment = Comment(longer, "WBS")
        for k in PATH_KEYS:   # 上の段の名前も書く（空欄にしない。字の色はあとで。108）
            if KEY_LEVEL[k] < row["level"] and row.get(k) not in (None, ""):
                ws.cell(row=r, column=C[k], value=row[k])
        ws.cell(row=r, column=C["level"], value=row["level"])
        ws.cell(row=r, column=C["order"], value=i + 1)
        if row["level"] == LEAF:
            ws.cell(row=r, column=C["status"], value=row.get("status") or "未着手")
            for k in ("ps", "pe", "as", "ae"):
                if row.get(k):
                    ws.cell(row=r, column=C[k], value=row[k])
            ws.cell(row=r, column=C["delay"], value=leaf_delay(r))
        elif row["level"] == 1:   # 日付・状況・遅延のまとめは L1 だけ（L2〜L5 は空欄。指摘 138 c）
            a, b = r + 1, FIRST + ends[i]
            if b < a:
                continue
            rng = lambda k, a=a, b=b: f"{L(k)}{a}:{L(k)}{b}"   # noqa: E731
            ws.cell(row=r, column=C["status"], value=summary_status(a, b))
            ws.cell(row=r, column=C["ps"], value=f'=IF(COUNT({rng("ps")})=0,"",MIN({rng("ps")}))')
            ws.cell(row=r, column=C["pe"], value=f'=IF(COUNT({rng("pe")})=0,"",MAX({rng("pe")}))')
            ws.cell(row=r, column=C["as"], value=f'=IF(COUNT({rng("as")})=0,"",MIN({rng("as")}))')
            ws.cell(row=r, column=C["ae"], value=f'=IF(AND({L("status")}{r}="完了",COUNT({rng("ae")})>0),MAX({rng("ae")}),"")')
            ws.cell(row=r, column=C["delay"], value=summary_delay(r, a, b))
    ST.excel_table(ws, HEAD, 1, last, len(ALL), id_col=None)
    for i, row in enumerate(rows):
        r = FIRST + i
        for k in ("ps", "pe", "as", "ae"):
            ws.cell(row=r, column=C[k]).number_format = dfmt
            ws.cell(row=r, column=C[k]).font = _font(sz=DATE_PT)
        ws.cell(row=r, column=C["delay"]).number_format = "0;-0;;@"
        for k, _, _ in ALL:   # 全部の列を折り返さない（1 行）
            right = k in ("ps", "pe", "as", "ae", "delay", "level", "order")
            ws.cell(row=r, column=C[k]).alignment = Alignment(horizontal="right" if right else "left", vertical="center", wrap_text=False)
        bold = row["level"] < LEAF   # 段の開始の行は太字
        for j in range(1, nv + 1):   # 行の背景の色: 段が下がるほど薄く、L5・L6 は L4 と同じ（指摘 138 e）
            c = ws.cell(row=r, column=j)
            c.fill = _fill(level_fill(row["level"]))
            if bold:
                c.font = _font(bold=True, color=ST.color("ink"), **({"sz": DATE_PT} if j in DATE_COLS else {}))
    repeat_colors(ws, rows)
    for r in range(FIRST, last + 1):   # 1 行の高さ（文は折り返さない。線表の上下 2 段が見える高さ）
        ws.row_dimensions[r].height = 18
    ws.row_dimensions[HEAD].height = DL.row_height_pt(max(DL.lines_needed(heads[k], widths.get(k, w)) for k, _, w in COLS),
                                                      ST.pt("table", "excel"))
    # 絞り込みと並べ替えの列（段・元の順）は隠した列。行と列のグループ（＋／−）は付けない（2026-12-20 オーナー指摘 106）
    for k, _, _ in HIDDEN:
        ws.column_dimensions[L(k)].hidden = True
    # ---- 状況と実績の食い違い（L6 の行だけ）・日付の前後が逆
    warnfill = dxf("warn")
    st, ae, as_ = f"${L('status')}{FIRST}", f"${L('ae')}{FIRST}", f"${L('as')}{FIRST}"
    lv = f"${L('level')}{FIRST}"
    ws.conditional_formatting.add(f"{L('status')}{FIRST}:{L('status')}{spare}", Rule(
        type="expression", formula=[f'AND({lv}={LEAF},OR(AND(ISNUMBER({ae}),{st}<>"完了"),AND({st}="完了",NOT(ISNUMBER({ae})))))'], dxf=warnfill))
    ps, pe = f"${L('ps')}{FIRST}", f"${L('pe')}{FIRST}"
    ws.conditional_formatting.add(f"{L('ps')}{FIRST}:{L('pe')}{spare}", Rule(
        type="expression", formula=[f"AND(ISNUMBER({ps}),ISNUMBER({pe}),{ps}>{pe})"], dxf=warnfill))
    ws.conditional_formatting.add(f"{L('as')}{FIRST}:{L('ae')}{spare}", Rule(
        type="expression", formula=[f"AND(ISNUMBER({as_}),ISNUMBER({ae}),{as_}>{ae})"], dxf=warnfill))
    # ---- L1〜L5: かたまりの 2 行目からは字を背景の色に（並べ替え・絞り込みの後も、かたまりの最初の見える行を黒に。108）
    repeat_rules(ws, spare)
    # ---- 遅延が 1 日以上なら赤字（L1 のまとめの行にも。線表の「予定の終了を過ぎた実績」と同じ赤。オーナー指摘 8h）
    dl = f"${L('delay')}{FIRST}"
    ws.conditional_formatting.add(f"{L('delay')}{FIRST}:{L('delay')}{spare}", Rule(
        type="expression", formula=[f"AND(ISNUMBER({dl}),{dl}>=1)"], dxf=dxf("delay")))
    # ---- 入力規則: 状況・領域のプルダウン、日付
    for key, name in (("status", "wbs_status"), ("L2", "wbs_area")):
        w = DL.add_dropdown(wb, ws, C[key], FIRST, spare, name, lists)
        if w:
            warns.append(w)
    dv = DataValidation(type="date", operator="greaterThan", formula1="DATE(2000,1,1)", allow_blank=True, showErrorMessage=True,
                        errorStyle="stop", errorTitle="日付ではない", error="日付（例 2027/4/1）を入れてください。")
    dv.add(f"{L('ps')}{FIRST}:{L('ae')}{spare}")
    ws.add_data_validation(dv)
    # ---- 線表
    if days:
        gantt(ws, days, last, spare, sh)
    # ---- 印刷・画面
    ws.auto_filter.ref = f"A{HEAD}:{L('order')}{last}"
    ws.freeze_panes = ws.cell(row=FIRST, column=G0).coordinate
    if days and sh.get("start") and days[0] <= sh["start"] <= days[-1]:   # 開いたとき、線表をフェーズの始めの週から見せる
        mon = sh["start"] - dt.timedelta(days=sh["start"].weekday())
        col = G0 + max(0, (mon - days[0]).days)
        ws.sheet_view.pane.topLeftCell = f"{get_column_letter(col)}{FIRST}"
    DL.print_setup(ws, (1, HEAD), ST.excel_page({**lay, "paper": "A3", "orientation": "landscape"}))
    ws.print_title_cols = f"A:{L('order')}"
    ws.sheet_view.zoomScale = 90
    return warns


def level_fill(level) -> str:
    """段 → 行の背景の塗りの名前。L1 が一番濃く、L2・L3・L4 と薄く、L5・L6 は L4 と同じ。"""
    return f"l{min(int(level), 4)}"


def _bg(level) -> str:
    """行の背景の色（ARGB）。"""
    return _fill(level_fill(level)).fgColor.rgb


def repeat_colors(ws, rows: list[dict]) -> None:
    """L1〜L5 の列で、上の行と同じ値のセルの字を行の背景の色にする（元の順の見え方。条件付き書式を読まない道具のため）。"""
    for k in PATH_KEYS:
        prev = None
        for i, row in enumerate(rows):
            c = ws.cell(row=FIRST + i, column=C[k])
            if c.value not in (None, "") and c.value == prev:
                f = c.font
                c.font = _font(bold=bool(f.b), color=_bg(row["level"]), sz=f.sz)
            prev = c.value


def repeat_rules(ws, spare: int) -> None:
    """L1〜L5 の列の条件付き書式: 値が上の行と同じで、上の行が見えている（絞り込みで隠れていない）→ 字を行の背景の色に。
    それ以外の値のあるセル → 黒。上の行が見えているかは、空にならない元の順の列の SUBTOTAL(103) で見る。"""
    from openpyxl.formatting.rule import Rule
    o, lv = L("order"), L("level")
    for k in PATH_KEYS:
        col = L(k)
        rng = f"{col}{FIRST}:{col}{spare}"
        cur, up = f"{col}{FIRST}", f"{col}{FIRST - 1}"
        same = f'{cur}<>"",{cur}={up},SUBTOTAL(103,${o}{FIRST - 1})=1'
        for n in (1, 2, 3):
            ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"AND({same},${lv}{FIRST}={n})"], stopIfTrue=True,
                                                    dxf=_font_dxf(_bg(n))))
        ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"AND({same})"], stopIfTrue=True,
                                                dxf=_font_dxf(_bg(4))))
        ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f'{cur}<>""'], stopIfTrue=True,
                                                dxf=_font_dxf(_argb("ink"))))


def _font_dxf(argb: str):
    from openpyxl.styles.differential import DifferentialStyle
    return DifferentialStyle(font=_dxf_font(argb))


def _dxf_font(argb: str, bold: bool = False):
    from openpyxl.styles import Font
    return Font(color=argb, bold=bold or None)


def _grad(top: str, bottom: str):
    """上の段と下の段の 2 色（境目をはっきりさせたグラデーション）。条件付き書式の塗り。"""
    from openpyxl.styles import GradientFill
    from openpyxl.styles.colors import Color
    from openpyxl.styles.fills import Stop
    return GradientFill(degree=90, stop=(Stop(Color(rgb=top), 0), Stop(Color(rgb=top), 0.499),
                                         Stop(Color(rgb=bottom), 0.501), Stop(Color(rgb=bottom), 1)))


# ---------------------------------------------------------------- 線表の条件（WBS は日の升。移行手順書 runbook_sheet.py は分の升）
def timeline_exprs(head: str, ps: str, pe: str, as_: str, ae: str, unit_min: int | None = None) -> tuple[str, str, str, str]:
    """升が (予定, 実績, 予定の終了を過ぎた実績, 未完で超過) かの式。head は升の始まりの日付（時刻）の参照。
    unit_min が無ければ 1 升 = 1 日（終了の日を含む。今は TODAY()）、あれば 1 升 = unit_min 分（終了の時刻は含まない。今は NOW()）。"""
    have = f"ISNUMBER({ps}),ISNUMBER({pe})"
    if unit_min is None:
        plan = f"AND({have},{head}>={ps},{head}<={pe})"
        act = f"AND(ISNUMBER({as_}),{head}>={as_},{head}<=IF(ISNUMBER({ae}),{ae},TODAY()))"
        late = f"AND({act},ISNUMBER({pe}),{head}>{pe})"
        over = f"AND(ISNUMBER({pe}),NOT(ISNUMBER({ae})),{head}>{pe},{head}<=TODAY())"
        return plan, act, late, over
    end = f"({head}+{unit_min}/1440)"
    eps = "1/86400"   # 日付の小数の誤差
    plan = f"AND({have},{head}<{pe}-{eps},{end}>{ps}+{eps})"
    act = f"AND(ISNUMBER({as_}),{head}<IF(ISNUMBER({ae}),{ae},NOW())-{eps},{end}>{as_}+{eps})"
    late = f"AND({act},ISNUMBER({pe}),{head}>={pe}-{eps})"
    over = f"AND(ISNUMBER({pe}),NOT(ISNUMBER({ae})),{head}>={pe}-{eps},{head}<=NOW())"
    return plan, act, late, over


def timeline_rules(plan: str, act: str, late: str, over: str, st: str, statuses: list[tuple[str, int]]) -> list[tuple[str, str]]:
    """(式, 塗りの名前) を強い順に。statuses は (状況の値, 色の番号〈STATUSES の番号〉)。"""
    rules = [(f"AND({over},{late})", "over_late"), (late, "late"), (over, "over")]
    for name, i in statuses:   # 状況ごとの色（指摘 138 b）。未着手（と一覧に無い状況）は下の既定の規則
        is_st = f'{st}="{name}"'
        rules += [(f"AND({is_st},{plan},{act})", f"plan_act{i}"), (f"AND({is_st},{plan})", f"plan{i}"), (f"AND({is_st},{act})", f"act{i}")]
    rules += [(f"AND({plan},{act})", "plan_act0"), (plan, "plan0"), (act, "act0")]
    return rules


def add_timeline(ws, body: str, rules: list[tuple[str, str]]) -> None:
    from openpyxl.formatting.rule import Rule
    for f, key in rules:
        ws.conditional_formatting.add(body, Rule(type="expression", formula=[f], stopIfTrue=True, dxf=dxf(key)))


def gantt(ws, days: list[dt.date], last: int, spare: int, sh: dict) -> None:
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment, PatternFill
    from openpyxl.utils import get_column_letter
    lastc = G0 + len(days) - 1
    head_fill = PatternFill("solid", fgColor=ST.color("indigo_light"))
    # 月（1 行目）・週（2 行目。月曜の日付）・日（3 行目。日付の値を持ち、線表の式が読む）
    runs: dict[str, list] = {"m": [], "w": []}
    for i, d in enumerate(days):
        col = G0 + i
        if i == 0 or d.day == 1:
            runs["m"].append([col, col, f"{d.year}年{d.month}月"])
        else:
            runs["m"][-1][1] = col
        if i == 0 or d.weekday() == 0:
            runs["w"].append([col, col, f"{d.month}/{d.day}"])
        else:
            runs["w"][-1][1] = col
        c = ws.cell(row=HEAD, column=col, value=d)
        c.number_format = "d"
        c.font = _font()
        c.alignment = Alignment(horizontal="center", vertical="center")
        ws.column_dimensions[get_column_letter(col)].width = DAY_W
    for row, key in ((HEAD - 2, "m"), (HEAD - 1, "w")):
        for a, b, label in runs[key]:
            if key == "w" and b - a < 2:   # 3 日未満の端の週は札を出さない（狭くて入らない）
                label = None
            if key == "m" and label and DL.dwidth(label) * 1.1 + 1 > (b - a + 1) * DAY_W:   # 端の短い月（線表はフェーズの期間だけ）は「2027/5」に。太字の分を見込む
                y, mo = label.rstrip("月").split("年", 1)   # 年は落とさない（backlog 340: 年をまたぐシートで月だけだと読み違える）
                short = f"{y}/{mo}"
                label = short if DL.dwidth(short) * 1.1 + 1 <= (b - a + 1) * DAY_W else None
            c = ws.cell(row=row, column=a, value=label)
            c.font = _font(bold=(key == "m"), color=ST.color("ink"))
            c.alignment = Alignment(horizontal="left", vertical="center")
            if key == "m":
                c.fill = head_fill
            if b > a:
                ws.merge_cells(start_row=row, end_row=row, start_column=a, end_column=b)
    rng = f"{get_column_letter(G0)}{HEAD}:{get_column_letter(lastc)}{spare}"
    body = f"{get_column_letter(G0)}{FIRST}:{get_column_letter(lastc)}{spare}"
    day = f"{get_column_letter(G0)}${HEAD}"
    ps, pe, as_, ae = (f"${L(k)}{FIRST}" for k in ("ps", "pe", "as", "ae"))
    st = f"${L('status')}{FIRST}"
    plan, act, late, over = timeline_exprs(day, ps, pe, as_, ae)
    add_timeline(ws, body, timeline_rules(plan, act, late, over, st, [(name, i) for i, name in enumerate(STATUSES[1:], 1)]))
    ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"{day}=TODAY()"], stopIfTrue=True, dxf=dxf("today")))
    ws.conditional_formatting.add(rng, Rule(type="expression", formula=[f"OR(WEEKDAY({day},2)>5,COUNTIF({NAME_HOLIDAYS},{day})>0)"],
                                            dxf=dxf("off")))


def holiday_sheet(wb, m: dict, lists: dict) -> list[str]:
    from openpyxl.styles import Alignment
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet("休日")
    ws.column_dimensions["A"].width = 16
    ws.column_dimensions["B"].width = 60
    ST.excel_title(ws.cell(row=1, column=1, value="休日と遅延の数え方"))
    ws.merge_cells("A1:B1")
    lead = ("遅延の日数の数え方を選ぶ。暦日（既定）は土日と休日も 1 日と数える。営業日は土日と下の表の休日を除いて数える。"
            "線表では土日と下の表の休日に薄い網を掛ける。")
    c = ws.cell(row=2, column=1, value=DL.hard_wrap(lead, 70))
    ST.excel_note(c)
    ws.merge_cells("A2:B2")
    ws.row_dimensions[2].height = DL.row_height_pt(DL.lines_needed(c.value, 76), ST.pt("note", "excel"))
    ws.cell(row=4, column=1, value="遅延の数え方")
    ws.cell(row=4, column=2, value=m["mode"])
    ST.excel_table(ws, 4, 1, 4, 2, label_col=True, head=False)
    ws.cell(row=6, column=1, value="日付")
    ws.cell(row=6, column=2, value="名前")
    for i, (d, name) in enumerate(m["holidays"], 7):
        ws.cell(row=i, column=1, value=d).number_format = DATE_FMT
        ws.cell(row=i, column=2, value=name or None)
    last = 6 + max(len(m["holidays"]), 1)
    ST.excel_table(ws, 6, 1, last, 2)
    for r in range(7, last + 1):
        ws.cell(row=r, column=1).number_format = DATE_FMT
        ws.cell(row=r, column=1).alignment = Alignment(horizontal="right", vertical="top")
    if not m["holidays"]:
        ws.cell(row=7, column=2, value="（休日を入れていない。営業日で数えるときは、祝日と会社の休みをここに入れる）")
        ST.excel_note(ws.cell(row=7, column=2))
    wb.defined_names[NAME_MODE] = DefinedName(NAME_MODE, attr_text="'休日'!$B$4")
    wb.defined_names[NAME_HOLIDAYS] = DefinedName(NAME_HOLIDAYS, attr_text=f"'休日'!$A$7:$A${7 + max(len(m['holidays']), 1) + SPARE}")
    warns = []
    w = DL.add_dropdown(wb, ws, 2, 4, 4, "delay_count", lists)
    if w:
        warns.append(w)
    DL.fit_rows(ws, 4, last, [1, 2])
    DL.print_setup(ws, None, {"orientation": "portrait"})
    return warns


NUMBER_SHEET = "WBS 番号の一覧"
NUMBER_COLS = [("wbs", "WBS 番号", 12), ("level", "段", 5), ("L1", "L1 フェーズ", 14), ("L2", "L2 領域", 9), ("L3", "L3 作業範囲", 14),
               ("L4", "L4 タスク", 18), ("L5", "L5 成果物", 24), ("doc", "文書 ID", 10), ("parts", "章", 8), ("file", "ファイル", 30),
               ("L6", "L6 作業", 14), ("by", "チーム", 12), ("person", "担当者", 10), ("sheet", "シート", 12), ("order", "元の順", 7)]
NUMBER_MAX_W = 40   # 一覧の列の幅の上限（これより長い名前は折り返す）


def number_sheet(wb, sheets: list[tuple[str, dict]]) -> None:
    """別紙「WBS 番号の一覧」（2026-12-20 オーナー指摘 106: WBS 番号の列は表に要らない、一覧を別紙で）。
    全部の段の行を 1 行 1 件で、名前は段に関わらず全部の列に書く（絞り込みで探せる）。
    元の順はフェーズのシートの隠した「元の順」の列と同じ番号（並べ替えた後もこの番号でつなぐ）。値だけで数式は持たない。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    ws = wb.create_sheet(NUMBER_SHEET)
    for j, (_, label, w) in enumerate(NUMBER_COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=NUMBER_SHEET))
    ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=4)
    note(ws, 2, "WBS 番号（目次と同じ形「2」「2-1」「2-1-1」）と、作業の名前・チーム・担当者の一覧。"
                "フェーズのシートの行とは「シート」と「元の順」でつながる（フェーズのシートの隠した「元の順」の列と同じ番号）。"
                "会議で「2-1-3 の行」と指すときに使う。", len(NUMBER_COLS))
    head = 4
    for j, (_, label, _) in enumerate(NUMBER_COLS, 1):
        ws.cell(row=head, column=j, value=label)
    r = head
    widths = {k: w for k, _, w in NUMBER_COLS}
    for title, sh in sheets:
        for i, row in enumerate(sh["rows"]):
            r += 1
            vals = {**{k: row.get(k) for k in ("wbs", "level", "L1", "L2", "L3", "L4", "L5", "L6", "doc", "parts", "file",
                                                "by", "person")}, "sheet": title, "order": i + 1}
            for j, (k, _, _) in enumerate(NUMBER_COLS, 1):
                v = vals.get(k)
                if v not in (None, ""):
                    ws.cell(row=r, column=j, value=v)
                    widths[k] = min(NUMBER_MAX_W, max(widths[k], DL.dwidth(str(v)) + 1.5))
    last = max(r, head + 1)
    ST.excel_table(ws, head, 1, last, len(NUMBER_COLS), id_col=None)
    for j, (k, _, _) in enumerate(NUMBER_COLS, 1):
        ws.column_dimensions[get_column_letter(j)].width = widths[k]
        for x in range(head + 1, last + 1):
            ws.cell(row=x, column=j).alignment = Alignment(horizontal={"level": "center", "order": "right"}.get(k, "left"),
                                                          vertical="top", wrap_text=True)
    DL.fit_rows(ws, head + 1, last)   # 列の上限より長い名前は折り返して行を高くする（「…」で切らない）
    ws.auto_filter.ref = f"A{head}:{get_column_letter(len(NUMBER_COLS))}{last}"
    DL.print_setup(ws, (1, head), ST.excel_page({"orientation": "landscape", "paper": "A3"}), freeze=f"B{head + 1}")


def item_signature(it: dict) -> list[str]:
    """原本の行を見分ける値（key の無い手の行は、この並びで当てる）。"""
    return [_s(it.get(k)) for k in ("phase", "area", "scope", "task", "deliverable")]


def base_digest(rows) -> str:
    """「取込の基準」の行（シート・元の順・行）の確かめの値。作った後に基準が書き換わっていないかを、取り込みで見る（backlog 164）。"""
    import hashlib
    import json
    text = json.dumps([[str(int(x) if isinstance(x, float) and x.is_integer() else x) for x in r] for r in rows], ensure_ascii=False)
    return "sha256:" + hashlib.sha256(text.encode("utf-8")).hexdigest()


def base_sheet(wb, plan: dict, sheets: list[tuple[str, dict]]) -> None:
    """隠した「取込の基準」: フェーズのシートの L5・L6 の行ごとに 1 行（シート・元の順・その行の中身）。
    人が Excel を直して戻したとき、作ったときの値・人の値・今の原本の値の 3 つを比べるのに使う（tools/wbs_sync.py）。"""
    import json
    items = (plan.get("wbs") or {}).get("items") or []
    ws = wb.create_sheet(BASE_SHEET)
    ws.append(["シート", "元の順", "行"])
    for title, sh in sheets:
        for i, row in enumerate(sh["rows"]):
            if row["level"] < 5:
                continue
            it = items[row["item"]]
            data = {"i": row["item"], "key": _s(it.get("key")), "sig": item_signature(it), "level": row["level"],
                    "names": {k: row[k] for k in PATH_KEYS if row.get(k) not in (None, "")}}
            if row["level"] == LEAF:
                data.update({"n": row["step_no"], "step": row["L6"], "L6": l6_short(row["L6"]),
                             "raw": {"by": row.get("raw_by"), "person": row.get("raw_person")},
                             "v": {"status": row.get("status") or "未着手", "by": row.get("by") or "", "person": row.get("person") or "",
                                   **{k: row[k].isoformat() if row.get(k) else "" for k in DATE_KEYS}}})
            ws.append([title, i + 1, json.dumps(data, ensure_ascii=False, default=str)])
    ws.cell(row=1, column=4, value=base_digest([c.value for c in r[:3]] for r in ws.iter_rows(min_row=2)))
    ws.sheet_state = "veryHidden"   # Excel の画面の「再表示」に出さない（基準を人が触らないように）


TEAM_SHEET = "チームと担当者"
TEAM_HEAD = 4            # 一覧の見出しの行（値は次の行から）
TEAM_ROOM = 30           # 一覧の下に罫だけ引いておく空きの行（足す所を見せる。名前つき範囲は値の数で伸び縮みする）
TEAM_MAX = 1000          # 名前つき範囲が数える最後の行
NAME_TEAM, NAME_PERSON = "L_wbs_team", "L_wbs_person"


def roster(plan: dict, m: dict, who=None, team=None, full=None) -> tuple[list[tuple[str, str]], list[tuple[str, str]]]:
    """チームと担当者の一覧（2026-12-20 オーナー指摘 109）: ([(チーム, 元の呼び名)], [(担当者, 所属のチーム)])。
    チーム = WBS のチームの列に出る値（出た順）と、PJ の体制（plan.yaml の team）の who に書いた関係者（SH の ID）。
    担当者 = WBS の担当者の列に出る値と、体制の who に書いた個人（SH の ID でない値）。所属は体制の role（無ければ WBS で一緒に出たチーム）。
    呼び名は Excel の列と同じ短い呼び名（team・who。SH の ID なら abbr → label → role）。"""
    import people
    who = who or (lambda v: "・".join(map(str, v)) if isinstance(v, list) else _s(v))
    team = team or who
    teams: dict[str, str] = {}
    persons: dict[str, str] = {}
    for sh in m["sheets"]:
        for r in sh["rows"]:
            if r.get("level") != LEAF:
                continue
            if r.get("by"):
                teams.setdefault(r["by"], r.get("by_full") or "")
            if r.get("person"):
                persons.setdefault(r["person"], r.get("by") or "")
    tof = team_of(plan)
    for row in (plan.get("team") or []) if isinstance(plan.get("team"), list) else []:
        if not isinstance(row, dict):
            continue
        ws = row.get("who")
        for w in ws if isinstance(ws, list) else [ws]:
            w = _s(w)
            if not w:
                continue
            if people.SH_ID.fullmatch(w):
                shown = team(w) or w
                long = full(w) if full else None
                teams.setdefault(shown, long if long and long != shown else "")
            else:
                persons.setdefault(who(w) or w, "")
    for raw, role in tof.items():   # 所属が空の担当者は体制の role で埋める
        shown = who(raw) or raw
        if shown in persons and not persons[shown]:
            persons[shown] = team(role) or role
    return list(teams.items()), list(persons.items())


def team_sheet(wb, teams: list[tuple[str, str]], persons: list[tuple[str, str]]) -> None:
    """別紙「チームと担当者」: チームの一覧（A〜B）と担当者の一覧（D〜E）。人が見て直すシート（隠さない）。
    名前つき範囲 L_wbs_team・L_wbs_person は値の数で伸び縮みする（OFFSET と COUNTA。行を足せば入力規則の選択肢に出る）。"""
    from openpyxl.styles import Alignment
    from openpyxl.utils import quote_sheetname
    from openpyxl.workbook.defined_name import DefinedName
    ws = wb.create_sheet(TEAM_SHEET)
    cols = [("A", "チーム", 18), ("B", "元の呼び名", 28), ("C", None, 3), ("D", "担当者", 16), ("E", "所属のチーム", 18)]
    widths = {c: w for c, _, w in cols}
    for c, _, w in cols:
        ws.column_dimensions[c].width = w
    ST.excel_title(ws.cell(row=1, column=1, value=TEAM_SHEET))
    ws.merge_cells("A1:E1")
    ws.column_dimensions["A"].width = widths["A"] = max(widths["A"], *[DL.dwidth(t) + 1.5 for t, _ in teams] or [0])
    ws.column_dimensions["B"].width = widths["B"] = min(NUMBER_MAX_W, max(widths["B"], *[DL.dwidth(f) + 1.5 for _, f in teams] or [0]))
    ws.column_dimensions["D"].width = widths["D"] = max(widths["D"], *[DL.dwidth(n) + 1.5 for n, _ in persons] or [0])
    ws.column_dimensions["E"].width = widths["E"] = max(widths["E"], *[DL.dwidth(t) + 1.5 for _, t in persons] or [0])
    note(ws, 2, "各フェーズのシートのチームと担当者の列は、この一覧から選ぶ（一覧に無い値は入れられない）。"
                "チームや担当者が増えたら、一覧のすぐ下の行に間を空けずに足す（選べる値に出る）。所属のチームはチームの一覧から選ぶ。"
                "元の呼び名は、短い呼び名にしたチームの元の名前。", 5)
    for c, label, _ in cols:
        if label:
            ws[f"{c}{TEAM_HEAD}"] = label
    last = TEAM_HEAD + max(len(teams), len(persons)) + TEAM_ROOM
    for i, (t, f) in enumerate(teams, TEAM_HEAD + 1):
        ws[f"A{i}"], ws[f"B{i}"] = t, (f or None)
    for i, (n, t) in enumerate(persons, TEAM_HEAD + 1):
        ws[f"D{i}"], ws[f"E{i}"] = n, (t or None)
    ST.excel_table(ws, TEAM_HEAD, 1, last, 2)
    ST.excel_table(ws, TEAM_HEAD, 4, last, 5)
    for r in range(TEAM_HEAD + 1, last + 1):
        for c in "ABDE":
            ws[f"{c}{r}"].alignment = Alignment(horizontal="left", vertical="top", wrap_text=True)
    DL.fit_rows(ws, TEAM_HEAD + 1, last)
    sq = quote_sheetname(TEAM_SHEET)
    for name, col in ((NAME_TEAM, "A"), (NAME_PERSON, "D")):
        ref = (f"OFFSET({sq}!${col}${TEAM_HEAD + 1},0,0,"
               f"MAX(1,COUNTA({sq}!${col}${TEAM_HEAD + 1}:${col}${TEAM_MAX})),1)")
        wb.defined_names[name] = DefinedName(name, attr_text=ref)
    roster_dropdown(ws, "E", TEAM_HEAD + 1, TEAM_MAX, NAME_TEAM, "所属のチーム")
    DL.print_setup(ws, (1, TEAM_HEAD), ST.excel_page({"orientation": "portrait", "paper": "A4"}), freeze=f"A{TEAM_HEAD + 1}")


def roster_dropdown(ws, col: str, first: int, last: int, name: str, label: str) -> None:
    from openpyxl.worksheet.datavalidation import DataValidation
    dv = DataValidation(type="list", formula1=name, allow_blank=True, showErrorMessage=True, errorStyle="stop",
                        errorTitle="一覧に無い値", showInputMessage=False,
                        error=f"「{TEAM_SHEET}」のシートの一覧にある{label}を選んでください（無ければ一覧に足してから選ぶ）。")
    dv.add(f"{col}{first}:{col}{max(last, first)}")
    ws.add_data_validation(dv)


def roster_dropdowns(ws, first: int, last: int) -> None:
    """フェーズのシートのチーム・担当者の列の入力規則。"""
    roster_dropdown(ws, L("by"), first, last, NAME_TEAM, "チーム")
    roster_dropdown(ws, L("person"), first, last, NAME_PERSON, "担当者")


def summary_sheet(wb, titles: list[tuple[str, str]], ends: dict[str, int], m: dict) -> None:
    """集計: titles = [(フェーズの名前, シート名)]。ends = シート名 → 数える最後の行。"""
    from openpyxl.chart import BarChart, LineChart, Reference
    from openpyxl.formatting.rule import Rule
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("集計")
    widths = [28, 10, 10, 10, 10, 10, 10, 11]
    for j, w in enumerate(widths, 1):
        ws.column_dimensions[chr(64 + j)].width = w

    def ref(t: str, key: str) -> str:
        return f"{quote(t)}!${L(key)}${FIRST}:${L(key)}${ends[t]}"

    def leaf(t: str, *conds: tuple[str, str]) -> str:
        parts = [f"{ref(t, 'level')},{LEAF}"] + [f"{ref(t, k)},{v}" for k, v in conds]
        return f"COUNTIFS({','.join(parts)})"

    def total(*conds) -> str:
        return "=" + "+".join(leaf(t, *conds) for _, t in titles) if titles else "=0"

    r = 1
    ST.excel_title(ws.cell(row=r, column=1, value="WBS の集計"))
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=8)
    lead = ("各フェーズのシートの作業（L6 の行）を数えた。シートの状況・日付を直すと、この表とグラフも変わる。"
            "遅延は「休日」のシートで選んだ数え方（暦日か営業日）で数える。チームと担当者の並びは作った時のもので、足したら行を足す。")
    note(ws, r + 1, lead, 8)
    r = 4

    def section(r: int, title: str, text: str, heads: list[str]) -> int:
        ST.excel_title(ws.cell(row=r, column=1, value=title))
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=8)   # 題は 1 列に押し込めず、表の幅で 1 行に
        note(ws, r + 1, text, 8)
        for j, h in enumerate(heads, 1):
            ws.cell(row=r + 2, column=j, value=h)
        return r + 2

    # 1. フェーズ別・状況別
    h = section(r, "フェーズ別・状況別の件数", "フェーズごとに、作業の状況の件数と完了の割合を数えた。一番下の行が全体。",
                ["フェーズ"] + STATUSES + ["計", "完了の割合"])
    ws.column_dimensions["I"].width = 11
    rr = h + 1
    for name, t in titles:
        ws.cell(row=rr, column=1, value=name)
        for j, s in enumerate(STATUSES, 2):
            ws.cell(row=rr, column=j, value=f'={leaf(t, ("status", chr(34) + s + chr(34)))}')
        ws.cell(row=rr, column=7, value=f"={leaf(t)}")
        rr += 1
    ws.cell(row=rr, column=1, value="全体")
    for j in range(2, 8):
        col = chr(64 + j)
        ws.cell(row=rr, column=j, value=f"=SUM({col}{h + 1}:{col}{rr - 1})" if rr > h + 1 else 0)
    for x in range(h + 1, rr + 1):
        ws.cell(row=x, column=8, value=f'=IF(G{x}=0,"",E{x}/G{x})')
    table(ws, h, rr, 8, pct=[8])
    for j in range(1, 9):
        ws.cell(row=rr, column=j).font = _font(bold=True, color=ST.color("ink"))
    chart1 = BarChart()
    chart1.type, chart1.grouping, chart1.overlap = "bar", "stacked", 100
    chart1.add_data(Reference(ws, min_col=2, max_col=6, min_row=h, max_row=rr - 1), titles_from_data=True)
    chart1.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=rr - 1))
    style_chart(chart1, [_argb("rule")[2:], ST.color("indigo").lstrip("#"), ST.color("gray").lstrip("#"),
                         ST.color("ink").lstrip("#"), ST.color("warn").lstrip("#")])
    chart1.x_axis.scaling.orientation = "maxMin"
    chart1.height, chart1.width = 7.5, 16
    ws.add_chart(chart1, f"J{r}")
    r = max(rr + 2, r + 16)

    # 2. 領域別
    h = section(r, "領域別の件数", "アプリ・インフラ・共通の別に、作業の件数と完了の割合を数えた。",
                ["領域", "件数", "完了", "完了の割合"])
    rr = h + 1
    for a in m["areas"] or AREAS:
        ws.cell(row=rr, column=1, value=a)
        ws.cell(row=rr, column=2, value=total(("L2", f'"{a}"')))
        ws.cell(row=rr, column=3, value=total(("L2", f'"{a}"'), ("status", '"完了"')))
        ws.cell(row=rr, column=4, value=f'=IF(B{rr}=0,"",C{rr}/B{rr})')
        rr += 1
    table(ws, h, rr - 1, 4, pct=[4])
    r = rr + 1

    # 3. チーム別・担当者別（担当者別は担当者の名前が 1 つ以上あるとき）
    def owner_table(r: int, title: str, text: str, key: str, names: list[str], head: str, chart: bool) -> int:
        h = section(r, title, text, [head, "件数", "完了", "完了の割合", "遅れの件数", "遅延の合計", "遅延の最大"])
        rr = h + 1
        for o in names:
            q = '"' + o.replace('"', '""') + '"'
            ws.cell(row=rr, column=1, value=o)
            ws.cell(row=rr, column=2, value=total((key, q)))
            ws.cell(row=rr, column=3, value=total((key, q), ("status", '"完了"')))
            ws.cell(row=rr, column=4, value=f'=IF(B{rr}=0,"",C{rr}/B{rr})')
            ws.cell(row=rr, column=5, value=total((key, q), ("delay", '">0"')))
            ws.cell(row=rr, column=6, value="=" + "+".join(
                f"SUMIFS({ref(t, 'delay')},{ref(t, 'level')},{LEAF},{ref(t, key)},{q})" for _, t in titles) if titles else 0)
            ws.cell(row=rr, column=7, value="=MAX(" + ",".join(
                f"_xlfn.MAXIFS({ref(t, 'delay')},{ref(t, 'level')},{LEAF},{ref(t, key)},{q})" for _, t in titles) + ")" if titles else 0)
            rr += 1
        end = max(rr - 1, h + 1)
        table(ws, h, end, 7, pct=[4])
        for x in range(h + 1, rr):
            for j in (5, 6, 7):
                ws.cell(row=x, column=j).number_format = "0;-0;;@"
        # 遅れは 1 以上なら赤字（フェーズのシートの遅延（日）と同じ。オーナー指摘 8h）
        ws.conditional_formatting.add(f"E{h + 1}:G{end}", Rule(type="expression", formula=[f"AND(ISNUMBER(E{h + 1}),E{h + 1}>=1)"],
                                                               dxf=dxf("delay")))
        if not chart:
            return rr + 1
        chart2 = BarChart()
        chart2.type, chart2.grouping, chart2.overlap = "bar", "clustered", 0
        chart2.add_data(Reference(ws, min_col=2, max_col=3, min_row=h, max_row=end), titles_from_data=True)
        chart2.add_data(Reference(ws, min_col=5, max_col=5, min_row=h, max_row=end), titles_from_data=True)
        chart2.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=end))
        style_chart(chart2, [_argb("rule")[2:], ST.color("indigo").lstrip("#"), ST.color("ng").lstrip("#")])
        chart2.x_axis.scaling.orientation = "maxMin"
        # 項目の名前（チームの呼び名）を「…」で切らせない: 名前の欄の幅を一番長い名前に合わせて広げる（2026-12-20 試しの指摘 8c）
        longest = max([DL.dwidth(o) for o in names] + [4])
        chart2.height, chart2.width = max(7.5, 0.6 * len(names) + 2), max(16, 9 + longest * 0.3)
        chart2.x_axis.txPr = _axis_text(wrap=False)
        ws.add_chart(chart2, f"J{r}")
        return max(rr + 1, r + int(chart2.height * 2) + 2)

    r = owner_table(r, "チーム別の件数と遅れ",
                    "チームごとに、作業の件数・完了の割合と、遅れている作業の件数・遅延の日数の合計と最大を数えた。遅れは 1 以上を赤字にした。",
                    "by", m["owners"], "チーム", True)
    if m.get("people"):
        r = owner_table(r, "担当者別の件数と遅れ", "担当者ごとに、チーム別と同じ値を数えた。",
                        "person", m["people"], "担当者", False)

    # 4. レビューと指摘の修正
    h = section(r, "レビューと指摘の修正", "レビュー待ちと、指摘を直している作業の件数。2 回目のレビュー（名前が同じで始まる作業）も数える。",
                ["項目", "件数"])
    items = [("状況が「レビュー中」の作業", [("status", '"レビュー中"')]),
             ("内部レビューの途中", [("L6", '"内部レビュー*"'), ("status", '"<>未着手"'), ("status", '"<>完了"')]),
             ("客先レビューの途中", [("L6", '"客先レビュー*"'), ("status", '"<>未着手"'), ("status", '"<>完了"')]),
             ("内部指摘の修正中", [("L6", '"内部指摘の修正*"'), ("status", '"作業中"')]),
             ("客先指摘の修正中", [("L6", '"客先指摘の修正*"'), ("status", '"作業中"')])]
    rr = h + 1
    for label, conds in items:
        ws.cell(row=rr, column=1, value=label)
        ws.cell(row=rr, column=2, value=total(*conds))
        rr += 1
    table(ws, h, rr - 1, 2)
    r = rr + 1

    # 5. 予定と実績の累計
    days = days_of(m)
    h = section(r, "予定と実績の累計の完了の件数（週ごと）",
                "週の終わり（日曜）までに終わる予定の作業と、実際に終わった作業の件数を積み上げた。実績は今週までを出す。",
                ["週の終わり", "予定の累計", "実績の累計"])
    rr = h + 1
    sundays = [d for d in days if d.weekday() == 6]
    for d in sundays:
        ws.cell(row=rr, column=1, value=d).number_format = DATE_FMT
        ws.cell(row=rr, column=2, value="=" + "+".join(
            f'COUNTIFS({ref(t, "level")},{LEAF},{ref(t, "pe")},"<="&A{rr})' for _, t in titles) if titles else 0)
        ws.cell(row=rr, column=3, value=f"=IF(A{rr}-6>TODAY(),NA()," + "+".join(
            f'COUNTIFS({ref(t, "level")},{LEAF},{ref(t, "ae")},"<="&A{rr})' for _, t in titles) + ")" if titles else 0)
        rr += 1
    if sundays:
        table(ws, h, rr - 1, 3)
        for x in range(h + 1, rr):
            ws.cell(row=x, column=1).number_format = DATE_FMT
            ws.cell(row=x, column=1).alignment = Alignment(horizontal="right", vertical="top")
        from openpyxl.styles.differential import DifferentialStyle
        ws.conditional_formatting.add(f"C{h + 1}:C{rr - 1}", Rule(type="expression", formula=[f"ISNA(C{h + 1})"],
                                                                     dxf=DifferentialStyle(font=_dxf_font(_argb("white")))))
        chart3 = LineChart()
        chart3.add_data(Reference(ws, min_col=2, max_col=3, min_row=h, max_row=rr - 1), titles_from_data=True)
        chart3.set_categories(Reference(ws, min_col=1, min_row=h + 1, max_row=rr - 1))
        chart3.x_axis.number_format = DATE_FMT   # 年をまたぐ PJ でも年が読める。表と同じ形（backlog 340）
        chart3.x_axis.majorTimeUnit = "months"
        style_chart(chart3, [ST.color("gray").lstrip("#"), ST.color("indigo").lstrip("#")], line=True)
        chart3.height, chart3.width = 8, 20
        ws.add_chart(chart3, f"E{h}")
    DL.fit_rows(ws, 4, rr, [1])
    DL.print_setup(ws, None, ST.excel_page({"orientation": "landscape", "paper": "A4"}), freeze="A4")   # 題と説明の文を残す


def note(ws, r: int, text: str, span: int) -> None:
    from openpyxl.utils import get_column_letter
    width = sum((ws.column_dimensions[get_column_letter(j)].width or 8.43) for j in range(1, span + 1))
    c = ws.cell(row=r, column=1, value=DL.hard_wrap(text, width * 0.9))
    ST.excel_note(c)
    ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=span)
    ws.row_dimensions[r].height = DL.row_height_pt(DL.lines_needed(c.value, width), ST.pt("note", "excel"))


def table(ws, head: int, last: int, ncol: int, pct: list[int] | None = None) -> None:
    from openpyxl.styles import Alignment
    ST.excel_table(ws, head, 1, last, ncol)
    for r in range(head + 1, last + 1):
        for j in range(2, ncol + 1):
            c = ws.cell(row=r, column=j)
            c.alignment = Alignment(horizontal="right", vertical="top")
            if j in (pct or []):
                c.number_format = "0%"


def _axis_text(wrap: bool = True):
    """軸の字（様式の字体・注記の大きさ）。wrap=False は項目の名前を折り返さず 1 行で出す（Excel が「…」で切るのを防ぐ）。"""
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Font, Paragraph, ParagraphProperties, RichTextProperties
    cp = CharacterProperties(latin=Font(typeface=ST.font()), ea=Font(typeface=ST.font()), sz=int(ST.pt("note", "excel") * 100),
                             solidFill=ST.color("ink").lstrip("#"))
    return RichText(bodyPr=RichTextProperties(wrap="none" if not wrap else "square"),
                    p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])


def style_chart(ch, colors: list[str], line: bool = False) -> None:
    """グラフの字を様式の字体に、系列の色を様式の色に。軸は消さない（openpyxl の既定は消す）。"""
    from openpyxl.chart.text import RichText
    from openpyxl.drawing.text import CharacterProperties, Font, Paragraph, ParagraphProperties
    cp = CharacterProperties(latin=Font(typeface=ST.font()), ea=Font(typeface=ST.font()), sz=int(ST.pt("note", "excel") * 100),
                             solidFill=ST.color("ink").lstrip("#"))
    rt = RichText(p=[Paragraph(pPr=ParagraphProperties(defRPr=cp), endParaRPr=cp)])
    for ax in (ch.x_axis, ch.y_axis):
        ax.delete = False
        ax.txPr = rt
    ch.legend.position = "r" if line else "b"   # 横の棒は値の軸が上に出るため、凡例は下（右だと棒に重なった）
    ch.legend.overlay = False
    ch.legend.txPr = rt
    for s, col in zip(ch.series, colors):
        if line:
            s.graphicalProperties.line.solidFill = col
            s.graphicalProperties.line.width = 28575
            s.smooth = False
        else:
            s.graphicalProperties.solidFill = col
            s.graphicalProperties.line.solidFill = col


def text_width(v: str) -> float:
    """字が 1 行で入る幅（Excel の列幅の単位）。全角 1 字 1.82（visual_check の E1 と同じ数え方。本物の Excel の PDF で測ると
    縮尺 100・30・20% で 1.35 まで。2026-12-25）、半角 1 字 1.0、左右の余白 1.0。余りを持たない下限として使う。"""
    full = sum(1 for ch in v if DL.dwidth(ch) == 2)
    return round(full * 1.82 + (len(v) - full) + 1.0, 1)


L6_W = max(text_width(x) for x in DEFAULT_STEPS + [ONE_ROW])   # L6 の列の幅（既定の作業の名前が入る幅）


def l6_short(name: str) -> str:
    """L6 の作業の見せる名前。既定の作業より長い名前は、末尾の「（2 回目）」を「 2」にして縮める（元の名前はセルのコメントに）。
    縮めても入らない名前はそのまま（列を広げる。「…」で切らない）。"""
    if text_width(name) <= L6_W:
        return name
    m = re.match(r"^(.*?)\s*[（(]\s*(\d+)\s*回目\s*[）)]\s*$", name)
    return f"{m[1]} {m[2]}" if m else name


def headers(sh: dict) -> dict[str, str]:
    """見出しの文字。日付の年はセルに西暦 4 桁で出すので、見出しには付けない（前は 1 つの年のシートだけ「（2027）」を付け、
    年をまたぐシートは「27/11/1」で、シートごとに年の出方が違った。backlog 340）。"""
    out = {k: label for k, label, _ in ALL}
    for k in DATE_KEYS:   # 狭い日付の列: 「予定の」「開始」で折り返す（語の途中で切らない）
        out[k] = out[k].replace("の", "の\n", 1)
    return out


def column_widths(m: dict, sheet: dict | None = None, fit: bool = True) -> dict[str, float]:
    """左の表の列の幅（2026-12-20 オーナー指摘 8d: 狭い固定の幅にし、線表を広く見せる）。
    L1〜L5 は狭い幅に固定: 名前は自分の段の行にだけ書き、右の空いた列へはみ出して読ませる。
    L6・チーム・担当者は、同じ行の右の列に値があってはみ出せないので、一番長い値に合わせる（上限 MAX_TEXT_W。
    「…」で切らない）。sheet を渡すとそのシートの値だけで測る（シートごとに一番狭くする）。"""
    out = {}
    for k, label, w in COLS:
        if k not in TEXT_KEYS:
            continue
        if k in NARROW_KEYS:
            out[k] = w
            continue
        conv = l6_short if k == "L6" else str
        longest = max([0] + [DL.dwidth(conv(str(r.get(k) or ""))) for s in ([sheet] if sheet else m["sheets"]) for r in s["rows"]])
        out[k] = min(MAX_TEXT_W, max(L6_W if k == "L6" else w, longest + 1.5))
    if sheet is not None:
        for k in DATE_KEYS:
            out[k] = DATE_W
        lack = (DATE_W - DATE_W_WAS) * len(DATE_KEYS)
        for k in ("by", "L6", "person", "L3"):   # 広げた分は、字の長さより広く取っている列から回す（回せない分だけ全体が広がる）
            vals = [] if k in NARROW_KEYS else [str(r[k]) for r in sheet["rows"] if r.get(k)]   # L3 の名前は右へはみ出すので見出しだけ
            floor = max(text_width(v) for v in [LABEL[k]] * (k != "L6") + [l6_short(v) if k == "L6" else v for v in vals] + [""])
            give = round(max(0.0, min(lack, out[k] - floor)), 1)
            out[k], lack = round(out[k] - give, 1), round(lack - give, 1)
        extra, _ = spill_need(sheet, out) if fit else (0, "")
        if extra > 0:   # 安全網: L1〜L5 の名前が右の空いた列に入りきらない → L6 の列を広げる（略さない。spec_check の W4）
            out["L6"] = round(out["L6"] + extra + 0.5, 1)
    return out


def spill_need(sheet: dict, widths: dict[str, float]) -> tuple[float, str]:
    """L1〜L5 の行の名前が、右の空いた列に入りきらない幅。右の空いた列は、L1 の行は担当者まで（状況から右はまとめの数式で埋まる）、
    L2〜L5 の行は遅延の列まで（日付と状況を持たないので空いている）。
    (足りない幅（Excel の単位。0 なら足りる）, 一番はみ出す名前)。測り方は visual_check の E1 と同じ（字の大きさの比・5% の余り）。"""
    w = {k: widths.get(k, wd) for k, _, wd in COLS}
    keys = [k for k, _, _ in COLS]
    ratio = ST.pt("table", "excel") / 11
    worst, text = 0.0, ""
    for r in sheet["rows"]:
        if r["level"] >= LEAF:
            continue
        stop = keys.index("person" if r["level"] == 1 else "delay")
        for k in OWN.get(r["level"], ()):
            v = r.get(k)
            if v in (None, ""):
                continue
            room = sum(w[x] for x in keys[keys.index(k):stop + 1])
            short = (DL.dwidth(str(v)) * ratio - 1) / 1.05 - room
            if short > worst:
                worst, text = short, str(v)
    return worst, text


def widened(plan: dict, who=None, say=None, team=None, catalog: dict | None = None) -> list[tuple[str, int, str]]:
    """L6 の列を広げたシート: [(シートの名前, 広げた字数（全角）, 一番はみ出す名前)]。spec_check の W4 が使う。"""
    m = model(plan, None, who, say, team, catalog=catalog)
    out = []
    for sh in m["sheets"]:
        need, text = spill_need(sh, column_widths(m, sh, fit=False))
        if need > 0:
            out.append((sh["name"], -(-int((need + 0.5) * 10) // 20), text))   # 幅 2 で全角 1 字（切り上げ）
    return out


# ---------------------------------------------------------------- 色（線表・左の表の塗りと字の色。凡例も本体もここから作る）
# 状況ごとの色（指摘 138 b）: (濃い色 = 実績・凡例の札, 淡い色 = 予定)。様式の 5 色と意味の色 2 つ（style.yaml）の混ぜ合わせ
STATUS_PALETTE = (   # STATUSES と同じ順
    (("rule", "gray", 0.25), ("rule", "white", 0.0)),       # 未着手: 灰みの薄い青
    (("indigo", "ink", 0.0), ("indigo", "white", 0.45)),    # 作業中: 藍
    (("indigo", "ng", 0.5), ("indigo", "white", 0.55)),     # レビュー中: 藍と赤の間（紫）。淡い色は下で差し替え
    (("gray", "ink", 0.35), ("gray", "white", 0.25)),       # 完了: 濃い灰
    (("warn", "ink", 0.0), ("warn", "white", 0.5)),         # 保留: 橙
)
# 行の背景（指摘 138 e）: 藍に白を混ぜる割合。L1 が一番濃く、L2 → L3 → L4 と薄い。L5・L6 は L4 と同じ
LEVEL_WHITE = {"l1": 0.60, "l2": 0.73, "l3": 0.84, "l4": 0.93}


def _status_colors(i: int) -> tuple[str, str]:
    """状況の番号 → (濃い色, 淡い色) の ARGB。"""
    strong, light = STATUS_PALETTE[i]
    s = _mix(*strong)
    if STATUSES[i] == "レビュー中":   # 淡い色は濃い色（紫）に白を混ぜる
        return s, "FF" + ST.mix("#" + s[2:], ST.color("white"), 0.55).lstrip("#").upper()
    return s, _mix(*light)


@functools.lru_cache(maxsize=None)
def _fill(key: str):
    """塗りの名前 → openpyxl の塗り（条件付き書式とセルの両方に使う）。2 色の組は上の段（予定）と下の段（実績）。
    plan{n}・act{n}・plan_act{n} は状況（STATUSES の n 番目）の色、chip{n} はその凡例の札。"""
    from openpyxl.styles import PatternFill
    W, NG = _argb("white"), _argb("ng")
    over = _mix("ng", "white", 0.45)
    two = {"late": (W, NG), "over": (over, W), "over_late": (over, NG)}
    if key in two:
        return _grad(*two[key])
    m = re.match(r"^(plan_act|plan|act|chip)(\d)$", key)
    if m:
        strong, light = _status_colors(int(m[2]))
        if m[1] == "chip":
            return PatternFill("solid", fgColor=strong, bgColor=strong)
        return _grad(*{"plan": (light, W), "act": (W, strong), "plan_act": (light, strong)}[m[1]])
    solid = {"off": _mix("rule", "white", 0.6), "today": _mix("warn", "white", 0.75), "warn": _mix("warn", "white", 0.8),
             "chip_late": NG, "chip_over": over,
             **{k: _mix("indigo", "white", t) for k, t in LEVEL_WHITE.items()}}
    if key in solid:
        return PatternFill("solid", fgColor=solid[key], bgColor=solid[key])
    return None


FONT_KEYS = {"warn": ("ng", True), "delay": ("ng", True)}   # 字の色を変える印（食い違い・日付が逆 / 遅延が 1 以上）

# 色の凡例（指摘 138 a）: 行ごとの (組の名前, [(塗り, 札の字, 字の色)])。塗りを持たないものは文だけ。本体で使う色はすべてここに載せる（8e）
LEGEND = [
    ("状況の色", [(f"chip{i}", name, "white") for i, name in enumerate(STATUSES)]),
    ("線表", [(None, "上段＝予定（淡）", "ink"), (None, "下段＝実績（濃）", "ink"), ("chip_late", "超過の実績", "white"),
              ("chip_over", "未完で超過", "ink")]),
    ("行の色", [("l1", "L1 フェーズ", "ink"), ("l2", "L2 領域", "ink"), ("l3", "L3 作業範囲", "ink"), ("l4", "L4〜L6", "ink")]),
    ("その他", [("off", "土日・休日", "ink"), ("today", "今日", "ink"), ("warn", "状況と実績の食い違い", "ng"),
                (None, "遅延 1 日以上は赤字", "ng")]),
]


def dxf(key: str):
    """条件付き書式の書式（塗りと字の色）。"""
    from openpyxl.styles import PatternFill
    from openpyxl.styles.differential import DifferentialStyle
    f = _fill(key)
    if isinstance(f, PatternFill):   # 条件付き書式の単色の塗りは bgColor で持つ
        f = PatternFill(bgColor=f.fgColor.rgb)
    font = _dxf_font(_argb(FONT_KEYS[key][0]), bold=FONT_KEYS[key][1]) if key in FONT_KEYS else None
    return DifferentialStyle(fill=f, font=font)


def legend(ws, first: int, widths: list[float], groups: list | None = None) -> int:
    """色の凡例（見出しの上の行。固定の範囲に入るので、スクロールしても見え、印刷の各ページにも出る）。
    1 行 1 組: 左に組の名前、右に色の札（色で塗ったセルの中に意味の字）を並べる。札は入る幅だけ列をまたぎ、白い縦の線で区切る。
    セルは結合しない: 本物の Excel は結合したセルの字を縮尺によらず 0.48pt 上に置くので、2 割ほどに縮めて刷ると字が上に寄って欠ける。
    代わりに「選択範囲内で中央」（centerContinuous）で、またいだ列の真ん中に置く。
    widths = 左の表の列の幅（見える列だけ）。置けなかった項目の数を返す。"""
    from openpyxl.styles import Alignment, Border, Side
    sz = ST.pt("note", "excel")
    gap = Side(style="thick", color=_argb("white"))
    ratio = sz / 11
    left = 0
    for n, (group, items) in enumerate(groups or LEGEND):
        r = first + n
        col = 1

        def put(value, need, fill, color, bold=False, align="centerContinuous"):
            nonlocal col
            span, j = 0.0, col - 1
            while j < len(widths) and span < need:
                span += widths[j]
                j += 1
            if span < need:
                return False
            c = ws.cell(row=r, column=col, value=value)
            c.font = _font(bold=bold, color=ST.color(color), sz=sz)
            for k in range(col, j + 1):
                ws.cell(row=r, column=k).alignment = Alignment(horizontal=align, vertical="center", wrap_text=False)
            if fill:
                last = r == HEAD - 1   # 見出しのすぐ上の行: 太い白い枠は見出しの上の線を隠し、角で切る。下は引かず、縦は細くする
                side, under = (Side(style="thin", color=_argb("white")), None) if last else (gap, gap)
                for k in range(col, j + 1):
                    x = ws.cell(row=r, column=k)
                    x.fill = _fill(fill)
                    x.border = Border(left=side if k == col else None, right=side if k == j else None, top=gap, bottom=under)
            col = j + 1
            return True

        if not put(group, DL.dwidth(group) * ratio + 1, None, "ink", bold=True, align="left"):
            left += len(items)
            continue
        for i, (fill, text, color) in enumerate(items):
            if not put(text, DL.dwidth(text) * ratio + 1.5, fill, color):
                left += len(items) - i
                break
    return left


def build(plan: dict, path: pathlib.Path, today: str = "", lay: dict | None = None, lists: dict | None = None,
          doc_names: dict | None = None, who=None, say=None, team=None, full=None, catalog: dict | None = None) -> list[str]:
    """WBS の Excel を作る。wbs.items が無ければ作らず、理由を返す（空なら作れた）。"""
    import render_forms
    from openpyxl import Workbook
    if not (isinstance(plan, dict) and isinstance(plan.get("wbs"), dict) and plan["wbs"].get("items")):
        return ["WBS: plan.yaml に詳細な WBS（wbs.items）が無い（Excel を作らなかった）"]
    lists = {**DEFAULT_LISTS, **(lists or {})}
    lay = lay or {}
    m = model(plan, doc_names, who, say, team, full, catalog)
    wb = Workbook()
    ST.excel_workbook(wb)
    taken: set[str] = set()
    titles, ends, warns = [], {}, []
    first = True
    for sh in m["sheets"]:
        t = sheet_title(sh["name"], taken)
        ws = wb.active if first else wb.create_sheet(t)
        ws.title = t
        first = False
        titles.append((sh["name"], t))
        ends[t] = FIRST + len(sh["rows"]) - 1 + SPARE
        widths = column_widths(m, sh)   # シートごとに測る（ほかのフェーズの長い名前で、このシートの線表を右へ押さない。8d）
        warns += [f"{t}: {w}" for w in phase_sheet(wb, ws, sh, m, lists, widths, DL.merged_layout(lay, t))]
    summary_sheet(wb, titles, ends, m)
    number_sheet(wb, [(t, sh) for (_, t), sh in zip(titles, m["sheets"])])
    base_sheet(wb, plan, [(t, sh) for (_, t), sh in zip(titles, m["sheets"])])
    teams, persons = roster(plan, m, who, team, full)
    team_sheet(wb, teams, persons)
    for _, t in titles:   # チーム・担当者の列に一覧からの入力規則（行を足しても効くよう SPARE の行まで。109）
        roster_dropdowns(wb[t], FIRST, ends[t])
    warns += holiday_sheet(wb, m, lists)
    render_forms.source_sheet(wb, "本表は PJ 計画の詳細な WBS（フェーズ・領域・作業範囲・タスク・成果物・作業の段と、予定・実績・チーム・担当者）から作った。"
                                  "L1 の行・遅延・線表・集計は数式で、日付と状況を直すと変わる。", {"date": today})
    render_forms.finish_book(wb, lay)
    wb.properties.creator = wb.properties.lastModifiedBy = render_forms.GENERATOR
    wb.properties.created = wb.properties.modified = render_forms.stamp(today)
    wb.save(path)
    render_forms.fix_zip(path, render_forms.stamp(today))
    return [w for w in warns if w]


def main(argv=None) -> int:
    import source_yaml as yaml
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("out", help="作る xlsx")
    ap.add_argument("--sample", action="store_true", help="見本（templates/sheets/sample-wbs.yaml）から作る")
    ap.add_argument("--plan", help="plan.yaml（--sample で無いとき）")
    a = ap.parse_args(argv)
    src = SAMPLE if a.sample or not a.plan else pathlib.Path(a.plan)
    plan = yaml.safe_load(src.read_text(encoding="utf-8")) or {}
    for lv, code, msg in check(plan):
        print(f"{'エラー' if lv == 'error' else '警告'} {code}: {msg}")
    w = build(plan, pathlib.Path(a.out), dt.date.today().isoformat())
    for x in w:
        print(f"警告: {x}")
    print(f"wbs_sheet: {a.out} を作った" if not w or pathlib.Path(a.out).exists() else "wbs_sheet: 作らなかった")
    return 0


if __name__ == "__main__":
    sys.exit(main())
