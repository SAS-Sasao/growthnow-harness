#!/usr/bin/env python3
"""change_sheet — 変更管理台帳（DOC-P18）の本に、変更 1 件につき 1 枚足す「CR-NNN の中身」のシート。

中身は変更のファイル（docs/00-project/changes/CR-NNN.yaml。tools/change_file.py）と原本から引き、ここでは並べ方だけを決める。
表の部品は「機能要件」のシート（tools/anchor_sheet.py）と同じで、列の幅だけが違う（doc_layout.SHEET_WIDTHS の change）。
書く物の無い節は出さない。費用・日程・承認は「影響と承認」のシートにだけ書く。
"""
from __future__ import annotations

import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import anchor_sheet as AS  # noqa: E402
import change_file as CF  # noqa: E402

KIND = "change"
LEAD = ("1 件の変更について、前と後、守る原則、影響する所、受け入れの条件を示す。前の文がある変更は、後の文の変わる所を太字にした。"
        "承認の後に、この中身を要件定義書と設計書へ移す。")
ELSEWHERE = "「2. 影響と承認」のシートに書く。"
s, _dicts, _list = CF.s, CF._dicts, CF._list


class _Numbered:
    """anchor_sheet へ渡す本。シートの番号だけを「4-1」「4-2」の枝番にする。"""

    def __init__(self, bk, sub: int):
        self.bk, self.sub = bk, sub

    def _new(self, name: str, lead: str):
        return self.bk._new(name, lead, self.sub)

    def __getattr__(self, name):
        return getattr(self.bk, name)


def _stop(text: str) -> str:
    """文の終わりに「。」を足す。下に別の文が続く升で、漢字で終わる文が次の行につながって見えないようにする。"""
    return text if not text or re.search(r"[。．.！？!?）)」』]$", text) else text + "。"


def _one(label: str, text: str) -> tuple:
    return label, [("", [(2, 5, [text])])]


def _table(label: str, heads: list[str], rows: list[list]) -> list[tuple]:
    """番号と 3 列の表。行が無ければ、節ごと出さない。"""
    cells = lambda vs: [(c, c, v if isinstance(v, list) else [v]) for c, v in enumerate(vs, 2)]   # noqa: E731
    return [(label, [("head", cells(heads))] + [("", cells(r)) for r in rows])] if rows else []


def _values(doc: dict, src: CF.Source) -> list[list]:
    """残す値・今の値と、もう残している値（データの項目の snapshot と、master_values の into から引く）。"""
    rows, at = [], []
    for m in _dicts(doc.get("master_values")):
        fk, kept = s(m.get("fk")), _list(m.get("keep"))
        names = "・".join(map(s, kept or _list(m.get("live"))))
        what = names if "・" in fk or names.startswith(fk) else f"{fk}の{names}"
        when = s(m.get("from")) or f"{s(m.get('when'))}の値"
        rows.append([what, [f"残す（{src.name(s(m.get('at')))}に）", when] if kept else "残さない。今のマスタの値を出す", s(m.get("reason"))])
        at += [s(m.get("at"))] if kept and s(m.get("at")) not in at else []
    for i in at:
        attrs = [a for row in src.recs.get(i, {}).values() for a in _dicts(row.get("attributes"))]
        into = {s(x): s(d.get("reason")) for a in attrs for d in CF.MV._dicts(a.get("master_values")) for x in _list(d.get("into"))}
        why = lambda a: s(a.get("snapshot")) or into.get(s(a.get("name")), "")   # noqa: E731
        have = [a for a in attrs if why(a)]
        whys = list(dict.fromkeys(map(why, have)))
        if have:
            rows.append(["・".join(s(a.get("name")) for a in have), f"今も{src.name(i)}に残している。変えない",
                         [*map(_stop, whys[:-1]), *whys[-1:]]])
    return [[f"値 {i}", *r] for i, r in enumerate(rows, 1)]


def _principles(doc: dict, src: CF.Source) -> list[tuple]:
    """守る原則の節。機能ごとに 1 つ。関わらない原則は番号だけを 1 行にまとめる。"""
    by: dict[tuple[str, str], list[dict]] = {}
    for p in _dicts(doc.get("principles")):
        rid = src.by_name(p)
        by.setdefault((rid, src.name(rid) if rid else s(p.get("name"))), []).append(p)
    out = []
    for (rid, name), ps in by.items():
        now = {s(x.get("number")): s(x.get("text")) for row in src.recs.get(rid, {}).values() for x in _dicts(row.get("principles"))}
        rows = [[f"原則 {s(p.get('number'))}", now.get(s(p.get("number"))) or s(p.get("text")) or "（まだ無い。新しく足す）", s(p.get("effect")), s(p.get("how"))] for p in ps]
        rest = [n for n in now if n not in {s(p.get("number")) for p in ps}]
        if rest:
            rows.append(["ほか", f"原則 {'・'.join(rest)}", "関わらない", "—"])
        out += _table(f"守る原則\n（{name}）", ["番号", "原則", "この変更では", "守り方"], rows)
    return out


def groups(row: dict, doc: dict, src: CF.Source, root) -> list[tuple]:
    """シートの節の並び（anchor_sheet._groups と同じ形）。"""
    changes = [[f"変更 {i}", s(c.get("name")) + "（新しい機能）" if s(c.get("at")) == CF.NEW else src.name(s(c.get("at"))),
                s(c.get("before")) or "（無い。新しく足す）", s(c.get("after")) or ("（まだ書いていない）" if "after" in c else "（消す）")]
               for i, c in enumerate(_dicts(doc.get("changes")), 1)]
    asks = [[f"確認 {i}", s(q.get("ask")), [_stop(s(q.get("propose"))), *([f"決まったこと: {s(q['answer'])}"] if s(q.get("answer")) else [])], s(q.get("stops"))] for i, q in enumerate(_dicts(doc.get("questions")), 1)]
    hits = [[f"影響 {i}", kind, "・".join(names), what] for i, (kind, names, what) in enumerate(CF.effects(root, doc, src), 1)]
    tests = [[f"条件 {i}", s(a.get("given")), s(a.get("when")), s(a.get("then"))] for i, a in enumerate(_dicts(doc.get("acceptance")), 1)]
    reason = s(row.get("reason"))
    return [_one("なぜ変えるか", reason + ("" if not reason or reason.endswith("。") else "。") or "—"), _one("基準にした版", CF.CL.version_text(row.get("baseline")) or "—"),
            *_table("決めてほしいこと", ["番号", "決めること", "開発側の案", "これで決まるもの"], asks),
            *_table("機能の決まりの\n前と後", ["番号", "機能", "前", "後"], changes),
            *_table("残す値と\n今の値", ["番号", "値", "扱い", "理由"], _values(doc, src)),
            *_principles(doc, src),
            *_table("影響する所", ["番号", "種類", "対象", "変わること"], hits),
            *_table("受け入れの条件", ["番号", "前提", "すること", "確かめる結果"], tests),
            _one("費用・日程・承認", ELSEWHERE)]


def _bold_new(ws, title: str, changes: list[dict]) -> None:
    """前の文がある変更は、後の文を「。」と「、」で区切り、前に無い所を太字にする（折り返しの改行はそのまま残す）。"""
    from openpyxl.cell.rich_text import CellRichText, TextBlock
    from openpyxl.cell.text import InlineFont
    fresh: list[bool] | None = None
    k = 0
    for r in range(5, ws.max_row + 1):
        no, cell = s(ws.cell(row=r, column=2).value), ws.cell(row=r, column=5)
        if s(ws.cell(row=r, column=1).value) == title:   # 頁をまたいだ見出しの行。変更の続きは切れない
            continue
        if no:
            c = changes[int(no[3:]) - 1] if no.startswith("変更 ") else {}
            old, k = CF._flat(c.get("before")), 0
            fresh = [new for x in re.split(r"[。、]", s(c.get("after"))) for new in [CF._flat(x) not in old] * (len(x) + 1)] if old and s(c.get("after")) else None
        if not fresh or not isinstance(cell.value, str):
            continue
        runs: list[list] = []
        for ch in cell.value:
            bold = runs[-1][0] if ch == "\n" and runs else fresh[min(k, len(fresh) - 1)]
            k += ch != "\n"
            if runs and runs[-1][0] == bold:
                runs[-1][1] += ch
            else:
                runs.append([bold, ch])
        if any(b for b, _ in runs):
            cell.value = CellRichText(*[TextBlock(InlineFont(rFont=cell.font.name, sz=cell.font.sz, b=b), t) for b, t in runs])


def add(bk, row: dict, doc: dict, src: CF.Source, root, sub: int) -> None:
    cid = s(row.get("id"))
    title = f"{cid} {s(row.get('title'))}"
    ws = AS.add_table(_Numbered(bk, sub), f"{cid} の中身", LEAD, title, groups(row, doc, src, root), KIND)
    _bold_new(ws, title, _dicts(doc.get("changes")))
