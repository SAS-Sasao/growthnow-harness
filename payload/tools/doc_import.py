#!/usr/bin/env python3
"""doc_import — 人が手で直した文書（PowerPoint・Excel・HTML・Word）の直しを、原本の YAML に取り込む。

人が直すのは生成物（deliverables/）だが、生成物は原本の YAML から毎回作り直すので、直接の直しは次の作り直しで消える。
そこで、直した文書を決まった置き場所に置き、直しを原本の YAML の項目に戻してから全文書を作り直す
（同じ項目を使う HTML・Excel・他の文書にも直しが波及する）。

  python tools/doc_import.py                  # deliverables/_incoming/ に置いた文書の「取り込みの案」を出す（原本は変えない）
  python tools/doc_import.py FILE ...         # 指定した文書だけ
  python tools/doc_import.py --apply          # 対応づけが 1 つに決まった差を原本に書き戻し、render で全文書を作り直し、
                                              # 置いた文書を deliverables/_incoming/done/{日時}/ に移す
  python tools/doc_import.py --apply --plan out/doc-import/plan.json   # 人が候補を選んだ案（choose）で書き戻す
  python tools/doc_import.py --apply --accept-changed-base   # 原本が変わった・作った元が分からないときも、人が確かめて書く
  python tools/doc_import.py --init           # 置き場所（deliverables/_incoming/）と説明の README を作る

取り込みの流れ:
1. 置いた文書のファイル名の先頭（DOC-R02_… の成果物 ID）と拡張子で、いまの原本から作り直した同じ文書（一時フォルダ）を選ぶ
2. 両方から文字の単位を取り出して突き合わせる。スライドは図形ごと（表はセルごと）、Excel はセル、HTML・Word は段落と表のセル。
   行は ID（無ければ先頭の列の名前）で、スライドは題の並びで対応づけるので、行・枚の並びが変わっても追える
3. 変わった文字の範囲ごとに、その文字を作った原本の YAML の項目を探す。生成器は「どの項目から作ったか」を持たないので、
   項目の値（と、人の ID → 呼び名・文の ID → 名前・数の桁区切りの置き換え）がその範囲を含むものを候補にし、
   同じ行・図形の ID や名前・表の列の見出し（項目名の和名）・その文書の元の YAML かで順位を付ける。
   置き換えた形の値は、直しを逆に当てて元の形に戻せたもの（戻した値をもう一度置き換えると直した文字になるもの）だけを候補にする
4. 1 つに決まれば「取り込める差」、候補が並べば「候補が複数」（人が選ぶ）、無ければ「取り込めない差」（行・図形を足した・消した、
   生成器が数えた数・複数の項目にまたがる直し・図の中の文字 など）として一覧にする
5. --apply: 原本の YAML は該当の値の文字の範囲だけを置き換える（コメント・並び・他の行の書き方は変えない）。
   書き換えた後に読み直し、狙った項目だけが変わったことを確かめる（確かめられなければ書かない）

案（plan.md・plan.json）は out/doc-import/ に出す。--apply の後は done/{日時}/ に、置いた文書と案を残す（誰が何を直したかの記録）。
"""
from __future__ import annotations

import argparse
import contextlib
import copy
import dataclasses
import datetime as dt
import difflib
import html as H
import html.parser
import json
import pathlib
import re
import shutil
import sys
import tempfile
import unicodedata

import id_shapes

import source_yaml as yaml

import deliverable_paths as DP
import import_base as IB
import lead_authority as LA
import people

ROOT = pathlib.Path(__file__).resolve().parent.parent
INCOMING = f"{DP.OUT}/{DP.INCOMING}"
DONE = DP.DONE
PLAN_DIR = "out/doc-import"
KINDS = (".pptx", ".xlsx", ".html", ".docx")
DOC_RE = re.compile(r"^_?(DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)_")   # 先頭の _ は Pages に出さない文書（社内向け・テーラリング）
ID_RE = id_shapes.TEXT_RE
SEP = set("\n、・→／/,，。（）()「」[]【】:：;； 　|｜")
NIL = {"—", "-", "－"}
HARNESS = "GrowthNow ハーネス"
README = f"""# 取り込むものの置き場所

人が置くものは全部ここ（`{INCOMING}/`）の下に揃える。取込の入口は Skill `/doc-import`（フォルダの種類で振り分ける）。

| フォルダ | 置くもの | 道具 |
|---|---|---|
| ここ（直下） | 手で直した文書（PowerPoint・Excel・HTML・Word。生成したときの名前のまま） | `tools/doc_import.py` |
| `minutes/` | 議事録（.md・.txt・.docx・.pdf）。ファイル名は `{{開催日}}_{{会議の名前}}.md` がよい | `tools/intake.py` |
| `inquiries/` | 客先が回答を書いて返した問合せ一覧の Excel（回答・回答日・回答者の列） | `tools/intake.py` |
| `wbs/` | 直した WBS の Excel（DOC-P02。状況・日付・実績・担当者・行の足し引き。1 つだけ） | `tools/wbs_sync.py` |

- 手で直した文書: ファイル名は生成したときのまま（`DOC-R02_システム要件定義書.pptx` のように成果物 ID で始まる）にする。
  直せるのは文字だけ。行・図形・枚を足す・消す直しは取り込めない（一覧に出る。原本の YAML で直す）
- 文書を作った後・案を作った後に原本が変わっていれば、書き戻しは止まる（新しい値を古い値に戻さないため）。作り直した文書に直しを移す
- 議事録・問合せの回答: 回答は問合せ一覧へ、決まったことは決定の記録へ、宿題は課題管理簿へ入れる案を出す。
  原本の要件の項目は書き換えず、回答・発言とのつながりを示せる項目だけを「見直す候補」として出す
- 取り込んだものは `done/{{日時}}/`（議事録・問合せの回答は `done/{{日時}}/{{種類}}/`）に、取り込みの案と一緒に移る
- 取り込んだ原文は done/ に Git で残る（客先の文書が入るので、リポジトリの公開範囲に注意）
- このフォルダは名前が `_` で始まるので、Pages には出ない（render.py も生成物として扱わない）
"""


# ---------------------------------------------------------------- 文字の単位
@dataclasses.dataclass
class Unit:
    group: str            # 枚・シート・章（並びで対応づける）
    key: tuple            # 枚・シート・章の中での対応づけの鍵
    text: str
    where: str            # 人に見せる場所
    ctx: list[str] = dataclasses.field(default_factory=list)   # 同じ行・図形の文字（ID と名前で候補を絞る）
    header: str = ""      # 表の列の見出し
    seq: bool = False     # 鍵でなく並びで対応づける（HTML・Word の段落）
    row: str = ""         # 行の主（行の ID か先頭の列の名前。図形なら図形の名前）


def norm(s) -> str:
    s = str(s if s is not None else "").replace("\r\n", "\n").replace("\r", "\n").replace("\v", "\n").replace("\xa0", " ")
    return "\n".join(x.rstrip() for x in s.split("\n")).strip()


def flat(s: str) -> str:
    return s.replace("\n", "")


def row_key(cells: list[str], seen: dict) -> str:
    """表の行の鍵: 行の中の最初の ID。無ければ先頭の空でない列の文字。同じ鍵が続けば番号を付ける。"""
    k = ""
    for c in cells:
        m = ID_RE.search(c or "")
        if m:
            k = m.group(1)
            break
    if not k:
        k = next((c for c in cells if c and c not in NIL), "")
    n = seen.get(k, 0)
    seen[k] = n + 1
    return f"{k}#{n}" if n else k


def _shapes(shapes):
    for sh in shapes:
        if getattr(sh, "shape_type", None) == 6:   # グループ
            yield from _shapes(sh.shapes)
        else:
            yield sh


def pptx_units(path: pathlib.Path) -> list[Unit]:
    from pptx import Presentation
    prs = Presentation(str(path))
    out = []
    for n, slide in enumerate(prs.slides, 1):
        title = ""
        try:
            if slide.shapes.title is not None:
                title = norm(slide.shapes.title.text_frame.text)
        except (AttributeError, KeyError):
            title = ""
        g = title or f"(題なし {n})"
        label = f"スライド {n}「{title[:30]}」" if title else f"スライド {n}"
        for sh in _shapes(slide.shapes):
            if getattr(sh, "has_table", False) and sh.has_table:
                tbl = sh.table
                head = [norm(c.text) for c in tbl.rows[0].cells] if len(tbl.rows) else []
                seen: dict = {}
                for r, row in enumerate(tbl.rows):
                    cells = [norm(c.text) for c in row.cells]
                    rk = row_key(cells, seen) if r else "#head"
                    for c, t in enumerate(cells):
                        if t:
                            out.append(Unit(g, ("t", sh.shape_id, rk, c), t, f"{label}の表の {r + 1} 行 {c + 1} 列",
                                            ctx=cells + [sh.name], header=head[c] if r and c < len(head) else "",
                                            row=rk.split("#")[0]))
            elif getattr(sh, "has_text_frame", False) and sh.has_text_frame:
                t = norm(sh.text_frame.text)
                if t:
                    out.append(Unit(g, ("x", sh.shape_id), t, f"{label}の図形「{t.splitlines()[0][:20]}」",
                                    ctx=[sh.name, title], row=sh.name))
    return out


def xlsx_units(path: pathlib.Path) -> list[Unit]:
    import openpyxl
    wb = openpyxl.load_workbook(str(path), data_only=True)
    out = []
    for ws in wb.worksheets:
        if ws.sheet_state != "visible":
            continue
        rows = [[norm(v) if v is not None else "" for v in r] for r in ws.iter_rows(values_only=True)]
        head, hrow = [], -1
        for i, r in enumerate(rows[:6]):
            if sum(1 for x in r if x) >= 2:
                head, hrow = r, i
                break
        seen: dict = {}
        for i, r in enumerate(rows):
            rk = row_key(r, seen) if i != hrow else "#head"
            for c, t in enumerate(r):
                if t:
                    col = openpyxl.utils.get_column_letter(c + 1)
                    out.append(Unit(ws.title, ("c", rk, col), t, f"シート「{ws.title}」の {col}{i + 1}",
                                    ctx=r, header=head[c] if i > hrow >= 0 and c < len(head) else "", row=rk.split("#")[0]))
    return out


class _Html(html.parser.HTMLParser):
    BLOCK = {"p", "li", "td", "th", "h1", "h2", "h3", "h4", "h5", "h6", "dt", "dd", "figcaption", "caption", "summary"}
    SKIP = {"script", "style", "svg", "nav", "noscript", "template"}

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.units: list[Unit] = []
        self.group = "(表紙)"
        self.stack: list[list] = []      # [tag, 文字の断片]
        self.skip = 0
        self.tables: list[dict] = []     # 入れ子の表の stack
        self.tcount = 0
        self.bcount = 0

    def handle_starttag(self, tag, attrs):
        if tag in self.SKIP:
            self.skip += 1
            return
        if self.skip:
            return
        a = dict(attrs)
        if tag == "table":
            self.tcount += 1
            self.tables.append({"n": self.tcount, "head": [], "rows": [], "row": None, "seen": {}, "in_head": False})
        elif tag == "thead" and self.tables:
            self.tables[-1]["in_head"] = True
        elif tag == "tr" and self.tables:
            self.tables[-1]["row"] = {"id": (a.get("id") or "").removeprefix("id-"), "cells": [], "th": 0, "td": 0}
        if tag in ("td", "th") and self.tables and self.tables[-1]["row"] is not None:
            self.tables[-1]["row"][tag] += 1
        elif tag in ("br",) and self.stack:
            self.stack[-1][1].append("\n")
        if tag in self.BLOCK:
            self.stack.append([tag, []])

    def handle_endtag(self, tag):
        if tag in self.SKIP:
            self.skip = max(0, self.skip - 1)
            return
        if self.skip:
            return
        if tag in self.BLOCK and self.stack:
            # 閉じ忘れに強くする: 同じ tag まで戻る
            while self.stack and self.stack[-1][0] != tag:
                self.stack.pop()
            if not self.stack:
                return
            t, parts = self.stack.pop()
            text = norm(re.sub(r"[ \t]+", " ", "".join(parts)))
            if t in ("td", "th") and self.tables and self.tables[-1]["row"] is not None:
                self.tables[-1]["row"]["cells"].append(text)
            elif text:
                if t == "h2":
                    self.group = text
                self.bcount += 1
                self.units.append(Unit(self.group, ("b",), text, f"章「{self.group[:30]}」の「{text[:20]}」", ctx=[text], seq=True))
        elif tag == "thead" and self.tables:
            self.tables[-1]["in_head"] = False
        elif tag == "tr" and self.tables and self.tables[-1]["row"] is not None:
            tb = self.tables[-1]
            row = tb["row"]
            tb["row"] = None
            if tb["in_head"] or (not tb["head"] and not tb["rows"] and row["th"] and not row["td"]):
                tb["head"] = row["cells"]
                return
            tb["rows"].append(row)
            rk = row["id"] or row_key(row["cells"], tb["seen"])
            for c, t in enumerate(row["cells"]):
                if t:
                    h = tb["head"][c] if c < len(tb["head"]) else ""
                    self.units.append(Unit(self.group, ("t", tb["n"], rk, c), t,
                                           f"章「{self.group[:30]}」の表の行「{row['cells'][0][:15] if row['cells'] else ''}」の「{h or c + 1}」",
                                           ctx=row["cells"] + [row["id"]], header=h, row=rk.split("#")[0]))
        elif tag == "table" and self.tables:
            self.tables.pop()

    def handle_data(self, data):
        if self.skip or not self.stack:
            return
        self.stack[-1][1].append(data)


def html_units(path: pathlib.Path) -> list[Unit]:
    p = _Html()
    p.feed(path.read_text(encoding="utf-8", errors="ignore"))
    # 表の番号は章ごとに数え直す（前の章に表を足しても後ろの章の鍵がずれないように）
    first: dict = {}
    for u in p.units:
        if u.key[0] == "t":
            first.setdefault((u.group, u.key[1]), len([k for k in first if k[0] == u.group]))
            u.key = ("t", first[(u.group, u.key[1])], u.key[2], u.key[3])
    return p.units


def docx_units(path: pathlib.Path) -> list[Unit]:
    from docx import Document
    d = Document(str(path))
    out = []
    group = "(表紙)"
    body = d.element.body
    tn = 0
    for el in body.iterchildren():
        tag = el.tag.rsplit("}", 1)[-1]
        if tag == "p":
            from docx.text.paragraph import Paragraph
            p = Paragraph(el, d)
            t = norm(p.text)
            if not t:
                continue
            st = (p.style.name if p.style is not None else "") or ""
            if st.startswith(("Heading", "見出し", "Title", "表題")):
                group = t
                tn = 0
            out.append(Unit(group, ("b",), t, f"章「{group[:30]}」の「{t[:20]}」", ctx=[t], seq=True))
        elif tag == "tbl":
            from docx.table import Table
            tb = Table(el, d)
            tn += 1
            seen: dict = {}
            head = []
            for r, row in enumerate(tb.rows):
                cells = [norm(c.text) for c in row.cells]
                if r == 0:
                    head = cells
                rk = row_key(cells, seen) if r else "#head"
                for c, t in enumerate(cells):
                    if t:
                        out.append(Unit(group, ("t", tn, rk, c), t, f"章「{group[:30]}」の表 {tn} の {r + 1} 行 {c + 1} 列",
                                        ctx=cells, header=head[c] if r and c < len(head) else "", row=rk.split("#")[0]))
    return out


EXTRACT = {".pptx": pptx_units, ".xlsx": xlsx_units, ".html": html_units, ".docx": docx_units}


def edited_by(path: pathlib.Path) -> str:
    """文書のプロパティの「最終更新者」。生成器が書いた値のままなら空。"""
    try:
        if path.suffix == ".pptx":
            from pptx import Presentation
            v = Presentation(str(path)).core_properties.last_modified_by
        elif path.suffix == ".docx":
            from docx import Document
            v = Document(str(path)).core_properties.last_modified_by
        elif path.suffix == ".xlsx":
            import openpyxl
            v = openpyxl.load_workbook(str(path), read_only=True).properties.lastModifiedBy
        else:
            return ""
    except Exception:   # noqa: BLE001 壊れたプロパティでも取り込みは止めない
        return ""
    v = (v or "").strip()
    return "" if not v or v.startswith(HARNESS) or v in ("python-docx", "openpyxl", "python-pptx") else v


# ---------------------------------------------------------------- 突き合わせ
def _pair_seq(a: list, b: list, ka, kb):
    """並びで対応づける。返す: [(a の要素 | None, b の要素 | None)]"""
    sm = difflib.SequenceMatcher(None, [ka(x) for x in a], [kb(x) for x in b], autojunk=False)
    out = []
    for tag, i1, i2, j1, j2 in sm.get_opcodes():
        if tag == "equal":
            out += list(zip(a[i1:i2], b[j1:j2]))
        else:
            xs, ys = a[i1:i2], b[j1:j2]
            n = min(len(xs), len(ys)) if tag == "replace" else 0
            out += list(zip(xs[:n], ys[:n])) + [(x, None) for x in xs[n:]] + [(None, y) for y in ys[n:]]
    return out


def align(base: list[Unit], edit: list[Unit]) -> list[tuple[Unit | None, Unit | None]]:
    def groups(us):
        order, by = [], {}
        for u in us:
            if u.group not in by:
                order.append(u.group)
                by[u.group] = []
            by[u.group].append(u)
        return [(g, by[g]) for g in order]
    out = []
    for ga, gb in _pair_seq(groups(base), groups(edit), lambda g: g[0], lambda g: g[0]):
        ua, ub = (ga[1] if ga else []), (gb[1] if gb else [])
        # 鍵で対応づける単位
        ka = {u.key: u for u in ua if not u.seq}
        kb = {u.key: u for u in ub if not u.seq}
        for k in ka.keys() & kb.keys():
            out.append((ka[k], kb[k]))
        # 鍵が合わない単位は、同じ図形・表の同じ列の中で並びの順に組む（行の鍵の文字を直した場合）
        rest_a = [ka[k] for k in ka if k not in kb]
        rest_b = [kb[k] for k in kb if k not in ka]
        slot = lambda u: (u.key[0], u.key[1], u.key[-1]) if u.key[0] in ("t", "c") else u.key   # noqa: E731
        for s in dict.fromkeys(slot(u) for u in rest_a + rest_b):
            xa = [u for u in rest_a if slot(u) == s]
            xb = [u for u in rest_b if slot(u) == s]
            out += _pair_seq(xa, xb, lambda u: u.text, lambda u: u.text)
        # 段落は並びで
        out += _pair_seq([u for u in ua if u.seq], [u for u in ub if u.seq], lambda u: u.text, lambda u: u.text)
    return out


# ---------------------------------------------------------------- 原本の項目
@dataclasses.dataclass
class Leaf:
    file: str
    path: tuple
    value: object
    owners: list            # 近い順の祖先の ID
    key: str                # 最後の項目名（列の見出しとの照合）
    shows: list             # [(種類, 見える文字)]


def path_text(path: tuple, data) -> str:
    """人が YAML で探せる形: items[FN-001].label"""
    out, x = "", data
    for p in path:
        if isinstance(p, int):
            y = x[p] if isinstance(x, list) and p < len(x) else None
            ident = y.get("id") if isinstance(y, dict) and isinstance(y.get("id"), str) else None
            out += f"[{ident}]" if ident else f"[{p}]"
            x = y
        else:
            out += ("." if out else "") + str(p)
            x = x.get(p) if isinstance(x, dict) else None
    return out


def get_at(data, path):
    for p in path:
        data = data[p]
    return data


def set_at(data, path, value):
    get_at(data, path[:-1])[path[-1]] = value


def leaves(srcs: dict[str, object], names: people.Names) -> list[Leaf]:
    out = []

    def walk(rel, x, path, owners):
        if isinstance(x, dict):
            own = [x["id"]] + owners if isinstance(x.get("id"), str) else owners
            for k, v in x.items():
                if not path and k == "meta":
                    continue
                walk(rel, v, path + (k,), own)
        elif isinstance(x, list):
            for i, v in enumerate(x):
                walk(rel, v, path + (i,), owners)
        elif isinstance(x, (str, int, float)) and not isinstance(x, bool):
            key = next((p for p in reversed(path) if isinstance(p, str)), "")
            if key == "id":
                return   # ID は文書の上で書き換えさせない（つなぎが切れる）
            out.append(Leaf(rel, path, x, owners, key, shows(x, names)))

    for rel, data in srcs.items():
        walk(rel, data, (), [])
    return out


def shows(v, names: people.Names) -> list[tuple[str, str]]:
    """原本の値が人が読む面でどう見えるか（生成器が通す置き換え）。"""
    res: list[tuple[str, str]] = []

    def add(kind, s):
        s = norm(s)
        if s and s not in NIL and all(s != x for _, x in res):
            res.append((kind, s))
    if isinstance(v, (int, float)):
        add("num", f"{v:,}" if isinstance(v, int) else f"{v:,.2f}".rstrip("0").rstrip("."))
        add("raw", str(v))
        return res
    s = str(v)
    add("raw", s)
    if ID_RE.search(s):
        if ID_RE.fullmatch(s.strip()):
            add("name", names.name(s.strip()))
        add("human", names.humanize(s))
        add("prose", names.prose(s))
    return res


def transform(kind: str, v, names: people.Names) -> str:
    if kind == "num":
        return f"{v:,}" if isinstance(v, int) else (f"{v:,.2f}".rstrip("0").rstrip(".") if isinstance(v, float) else str(v))
    s = str(v)
    if kind == "name":
        return norm(names.name(s.strip()))
    if kind == "human":
        return norm(names.humanize(s))
    if kind == "prose":
        return norm(names.prose(s))
    return norm(s)


def as_number(s: str, old):
    t = s.replace(",", "").strip()
    try:
        return int(t) if isinstance(old, int) else float(t)
    except ValueError:
        try:
            return float(t)
        except ValueError:
            return s


def invert(leaf: Leaf, kind: str, shown: str, new_shown: str, names: people.Names):
    """見える文字の直し（shown → new_shown）を原本の値に戻す。戻せなければ None。"""
    v = leaf.value
    if kind == "num" or (kind == "raw" and isinstance(v, (int, float))):
        nv = as_number(new_shown, v)
        return nv if transform(kind, nv, names) == new_shown or norm(nv) == new_shown else None
    raw = str(v)
    if kind == "raw" and "\n" not in raw:
        return new_shown
    # 置き換えた形（呼び名・名前）や複数行の値: 変わった所を前後の文字ごと原本の値から探して置き換える
    sm = difflib.SequenceMatcher(None, shown, new_shown, autojunk=False)
    ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
    nv = raw
    for tag, i1, i2, j1, j2 in reversed(ops):
        done = False
        for c in range(0, 8):
            left, right = shown[max(0, i1 - c):i1], shown[i2:i2 + c]
            pat = left + shown[i1:i2] + right
            if not pat or nv.count(pat) != 1:
                continue
            at = nv.index(pat)
            nv = nv[:at] + left + new_shown[j1:j2] + right + nv[at + len(pat):]
            done = True
            break
        if not done:
            return None
    if transform(kind, nv, names) != new_shown:
        return None
    return nv


# Excel の業務の一覧（tools/flow_sheet.py の LIST_COLS）は列の見出しを和名で直に持つ。見出し → 元の項目名
FLOW_HEADS = {"業務": {"name", "label"}, "業務の区分": {"phases", "name"}, "きっかけ": {"trigger"}, "終わり": {"outcomes", "result", "outcome"},
              "主な担当": {"actor"}, "次の業務": {"next_process"}}


# ---------------------------------------------------------------- 差 → 項目
@dataclasses.dataclass
class Change:
    where: str
    old: str
    new: str
    status: str = "unmapped"     # ok・ambiguous・conflict・unmapped
    why: str = ""
    candidates: list = dataclasses.field(default_factory=list)   # [{file, path, path_text, old, new, score}]
    choose: int | None = None
    source: str = ""


def _occurrences(text: str, d: str):
    """text（改行あり）の中の d（改行なし）の出現。生成器が箱の中で折り返した改行は無視する。返す: [(始まり, 終わり)]"""
    if flat(d) not in flat(text):
        return []
    pat = "\n?".join(re.escape(ch) for ch in d)
    return [(m.start(), m.end()) for m in re.finditer(pat, text)]


def _line(text: str, i: int, j: int) -> str:
    """直した所を含む行（人に前と後を見せる）。"""
    s = text.rfind("\n", 0, i) + 1
    e = text.find("\n", j)
    return text[s: e if e >= 0 else len(text)] or "（空）"


def _delimited(text: str, s: int, e: int) -> bool:
    return (s == 0 or text[s - 1] in SEP) and (e == len(text) or text[e] in SEP)


class Mapper:
    def __init__(self, root: pathlib.Path):
        import render
        self.root = root
        self.srcs = render.sources(root)
        self.names = people.load_names(root)
        self.leaves = leaves(self.srcs, self.names)
        catalog = yaml.safe_load((root / render.CATALOG).read_text(encoding="utf-8")) if (root / render.CATALOG).exists() else {}
        parts, _ = render.assign(catalog or {}, self.srcs)
        self.doc_files: dict[str, set] = {}
        for (did, _p), rels in parts.items():
            self.doc_files.setdefault(did, set()).update(rels)
        try:
            import render_slides
            for did, mp in render_slides.mappings().items():
                self.doc_files.setdefault(did, set()).update(render_slides.mapping_sources(mp))
        except Exception:   # noqa: BLE001 python-pptx が無くても HTML・Excel は取り込める
            pass
        # 列の見出し → 項目名（render の和名と、スライドの対応表の列）
        self.head_keys: dict[str, set] = {}
        for k, lab in render.LABELS.items():
            self.head_keys.setdefault(str(lab), set()).add(str(k))
        for labs in render.FILE_LABELS.values():   # 原本ごとの見出し（用語集の「当てはまらない例」・移行設計書の「段」など）
            for k, lab in labs.items():
                self.head_keys.setdefault(str(lab), set()).add(str(k))
        try:
            import render_slides
            for mp in render_slides.mappings().values():
                m = yaml.safe_load(mp.read_text(encoding="utf-8")) or {}
                for s in m.get("slides") or []:
                    for c in s.get("columns") or []:
                        if isinstance(c, dict) and c.get("label") and c.get("key"):
                            self.head_keys.setdefault(str(c["label"]), set()).add(str(c["key"]))
        except Exception:   # noqa: BLE001
            pass
        for k, v in FLOW_HEADS.items():
            self.head_keys.setdefault(k, set()).update(v)
        # 名前 → ID（同じ行に名前だけが出る表で、行の持ち主を当てる）
        self.by_label: dict[str, set] = {}
        for i, lab in self.names.label.items():
            self.by_label.setdefault(norm(lab), set()).add(i)
        for i in self.names.by_id:
            self.by_label.setdefault(norm(self.names.name(i)), set()).add(i)

    def ids_of(self, texts) -> set:
        ids = set()
        for t in texts:
            t = t or ""
            ids.update(ID_RE.findall(t))
            ids.update(self.by_label.get(norm(t), ()))
        return ids

    def candidates(self, u: Unit, text: str, i1: int, i2: int, doc_id: str) -> list[dict]:
        ids = self.ids_of(u.ctx)
        rids = self.ids_of([u.row]) if u.row else set()
        hk = self.head_keys.get(u.header, set()) if u.header else set()
        mine = self.doc_files.get(doc_id, set())
        out = []
        for lf in self.leaves:
            for kind, d in lf.shows:
                for s, e in _occurrences(text, d):
                    inside = s <= i1 and i2 <= e if i1 < i2 else s <= i1 <= e
                    if not inside or (i1 == i2 and (i1 == s or i1 == e) and not _delimited(text, s, e)):
                        continue
                    whole = s == 0 and e == len(text)
                    owned = bool(ids & set(lf.owners))
                    row = bool(rids & set(lf.owners))
                    head = bool(hk & {p for p in lf.path if isinstance(p, str)})
                    if len(flat(d)) < 4 and not (whole and (owned or head)):
                        continue   # 短い値（数・TBD・1 語）は、行の持ち主か列の見出しで裏が取れるときだけ
                    score = (8 if whole else 0) + (4 if _delimited(text, s, e) else 0) + (3 if owned else 0) + (2 if row else 0) \
                        + (2 if head else 0) + (1 if lf.file in mine else 0) + (1 if kind == "raw" else 0) + min(len(flat(d)), 60) / 100
                    out.append({"leaf": lf, "kind": kind, "shown": d, "span": (s, e), "score": round(score, 2)})
        return out

    def map_unit(self, u: Unit, new: str, doc_id: str) -> list[Change]:
        """1 つの単位の直しを、項目ごとの直しにする。"""
        old = u.text
        sm = difflib.SequenceMatcher(None, old, new, autojunk=False)
        ops = [o for o in sm.get_opcodes() if o[0] != "equal"]
        # 近い直し（間が 1 字以下）はまとめる
        merged: list[list] = []
        for o in ops:
            if merged and o[1] - merged[-1][2] <= 1:
                merged[-1] = ["replace", merged[-1][1], o[2], merged[-1][3], o[4]]
            else:
                merged.append(list(o))
        # 1. 直しごとに候補（その直しを含む項目の値の出現）を集め、出現ごとに中に入る直しを全部当てて原本の値に戻す
        occ: dict = {}
        for n, (tag, i1, i2, j1, j2) in enumerate(merged):
            for c in self.candidates(u, old, i1, i2, doc_id):
                k = (c["leaf"].file, c["leaf"].path, c["span"])
                occ.setdefault(k, c)
        viable: list[dict] = []
        for k, c in occ.items():
            s, e = c["span"]
            inside = [(n, o) for n, o in enumerate(merged) if (s <= o[1] and o[2] <= e if o[1] < o[2] else s <= o[1] <= e)]
            piece = newpiece = old[s:e]
            for _n, (_t, i1, i2, j1, j2) in sorted(inside, key=lambda x: -x[1][1]):
                newpiece = newpiece[: i1 - s] + new[j1:j2] + newpiece[i2 - s:]
            shown = c["shown"]
            nv = invert(c["leaf"], c["kind"], flat(shown) if "\n" in piece and "\n" not in shown else shown,
                        flat(newpiece) if "\n" not in shown else norm(newpiece), self.names)
            if nv is None or nv == c["leaf"].value:
                continue
            lf = c["leaf"]
            viable.append({"ops": frozenset(n for n, _ in inside), "score": c["score"],
                           "cand": {"file": lf.file, "path": list(lf.path), "path_text": path_text(lf.path, self.srcs[lf.file]),
                                    "old": lf.value, "new": nv, "score": c["score"], "via": c["kind"]}})
        # 2. 直しごとに、戻せた候補のうち一番よいもの（差が 1 未満は並ぶ）。同じ候補の組になる直しは 1 件にまとめる
        groups: dict = {}
        unmapped = []
        for n, (tag, i1, i2, j1, j2) in enumerate(merged):
            vs = [v for v in viable if n in v["ops"]]
            if not vs:
                unmapped.append((i1, i2, j1, j2))
                continue
            vs.sort(key=lambda v: -v["score"])
            top = [v for v in vs if vs[0]["score"] - v["score"] < 1]
            uniq = []
            for v in top:
                if not any(x["cand"]["file"] == v["cand"]["file"] and x["cand"]["path"] == v["cand"]["path"] for x in uniq):
                    uniq.append(v)
            key = tuple((v["cand"]["file"], tuple(v["cand"]["path"])) for v in uniq)
            groups.setdefault(key, {"vs": uniq, "ops": []})["ops"].append((i1, i2, j1, j2))
        res = []
        for g in groups.values():
            i1 = min(o[0] for o in g["ops"])
            i2 = max(o[1] for o in g["ops"])
            j1 = min(o[2] for o in g["ops"])
            j2 = max(o[3] for o in g["ops"])
            ch = Change(u.where, _line(old, i1, i2), _line(new, j1, j2), source=old)
            cs = [v["cand"] for v in g["vs"]]
            if len(cs) == 1:
                ch.status, ch.candidates = "ok", cs
            else:
                ch.status, ch.candidates = "ambiguous", cs
                ch.why = "同じ文字を持つ項目が複数ある（人が選ぶ）"
            res.append(ch)
        for i1, i2, j1, j2 in unmapped:
            res.append(Change(u.where, _line(old, i1, i2), _line(new, j1, j2), why=self._why(old, i1, i2), source=old))
        return res

    def _why(self, old, i1, i2) -> str:
        if re.fullmatch(r"[\d,.\s]+", old[i1:i2] or "x"):
            return "生成器が数えた数か、どの項目の数か決められない"
        return "この文字を持つ原本の項目が見つからない（複数の項目にまたがる直し・生成器が組み立てた文・図の中の文字）"


# ---------------------------------------------------------------- 案
def find_base(fresh: pathlib.Path, f: pathlib.Path) -> pathlib.Path | None:
    m = DOC_RE.match(f.name)
    if not m:
        return None
    hits = [h for h in DP.find_files(fresh, m.group(1), f.suffix[1:])   # 出す・出さないを切り替えた後も探す
            if DOC_RE.match(h.name).group(1) == m.group(1)]
    return hits[0] if len(hits) == 1 else None


def stale_notes(root: pathlib.Path, f: pathlib.Path) -> list[str]:
    """置いた文書の作った元の記録が無い・原本が変わっていれば知らせる（差に原本側の変更が混じる）。"""
    stamp = IB.read_stamp(f)
    if stamp is None:
        return ["この版より前に作った文書か、作った時の原本の記録が無い。--apply はこのままでは書かない"]
    got = IB.changed_items(root, stamp)
    if not got:
        return []
    return [f"この文書を作った後に原本の項目が {len(got)} 件変わった（{'、'.join(got[:5])}{' ほか' if len(got) > 5 else ''}）。"
            "その項目に書く差は、古い値に戻すおそれがある"]


def plan_files(root: pathlib.Path, files: list[pathlib.Path], fresh: pathlib.Path, by: str = "") -> dict:
    mp = Mapper(root)
    plan = {"made": dt.datetime.now().strftime("%Y-%m-%d %H:%M"), "files": []}
    seen: dict = {}
    for f in files:
        ent = {"file": str(f.relative_to(root)) if f.is_relative_to(root) else str(f), "doc": "", "base": "",
               "by": by or edited_by(f), "notes": [], "changes": []}
        plan["files"].append(ent)
        base = find_base(fresh, f)
        if f.suffix not in EXTRACT:
            ent["notes"].append(f"取り込めない形式（{f.suffix}）。取り込めるのは {'・'.join(KINDS)}")
            continue
        if base is None:
            ent["notes"].append("ファイル名から元の文書が分からない（生成したときの名前 DOC-…_….拡張子 のまま置く）")
            continue
        ent["doc"] = DOC_RE.match(f.name).group(1)
        ent["base"] = str(base.relative_to(fresh))
        ent["notes"] += stale_notes(root, f)
        pairs = align(EXTRACT[f.suffix](base), EXTRACT[f.suffix](f))
        for a, b in pairs:
            if a and b and a.text == b.text:
                continue
            if a is None:
                ent["changes"].append(dataclasses.asdict(Change(b.where, "（無し）", b.text, why="足した行・図形・段落（原本の YAML で足す）")))
                continue
            if b is None:
                ent["changes"].append(dataclasses.asdict(Change(a.where, a.text, "（消した）", why="消した行・図形・段落（原本の YAML で消す）")))
                continue
            for ch in mp.map_unit(a, b.text, ent["doc"]):
                d = dataclasses.asdict(ch)
                d.pop("source", None)
                ent["changes"].append(d)
    # 適用の時に確かめるもの: 置いた文書が案を作った時のままか（指紋と刻印）・書き先の項目が文書を作った後に変わったか（since）
    for ent in plan["files"]:
        ent["sha"], ent["stamp"] = IB.digest(root / ent["file"]), IB.read_stamp(root / ent["file"])
        for c in (c for ch in ent["changes"] for c in ch.get("candidates") or []):
            data = yaml.safe_load((root / c["file"]).read_text(encoding="utf-8"))
            c["item"] = IB.item_key(data, c["path"])
            c["since"] = bool(ent["stamp"]) and bool(IB.differences(root, ent["stamp"], [(c["file"], c["item"])]))
    # 同じ項目を、別の場所で違う値に直していれば食い違い
    for ent in plan["files"]:
        for ch in ent["changes"]:
            if ch["status"] != "ok":
                continue
            c = ch["candidates"][0]
            k = (c["file"], tuple(c["path"]))
            seen.setdefault(k, []).append((ch, c["new"]))
    for k, xs in seen.items():
        vals = {json.dumps(v, ensure_ascii=False) for _, v in xs}
        if len(vals) > 1:
            for ch, _ in xs:
                ch["status"] = "conflict"
                ch["why"] = "同じ項目を別の場所で違う値に直している（人が選ぶ）"
        else:
            for ch, _ in xs[1:]:
                ch["status"] = "duplicate"     # 同じ直しが他の場所にもある（1 回だけ書く）
    return plan


def counts(plan: dict) -> dict:
    c = {"ok": 0, "ambiguous": 0, "conflict": 0, "unmapped": 0, "duplicate": 0}
    for ent in plan["files"]:
        for ch in ent["changes"]:
            c[ch["status"]] = c.get(ch["status"], 0) + 1
    return c


def _v(v) -> str:
    s = json.dumps(v, ensure_ascii=False) if not isinstance(v, str) else v
    s = s.replace("\n", "⏎")
    return s if len(s) <= 120 else s[:117] + "..."


def plan_md(plan: dict) -> str:
    c = counts(plan)
    out = [f"# 取り込みの案（{plan['made']}）", "",
           f"取り込める差 {c['ok']} 件・候補が複数 {c['ambiguous']} 件・食い違い {c['conflict']} 件・取り込めない差 {c['unmapped']} 件"
           + (f"・同じ直しの重複 {c['duplicate']} 件" if c.get("duplicate") else ""), "",
           "- 取り込める差は `--apply` で原本の YAML に書き戻す。候補が複数・食い違いは plan.json の `choose` に候補の番号（0 から）を書いてから"
           " `--apply --plan` で書き戻す", "- 取り込めない差は、原本の YAML を直接直す（文書の壁打ちの Skill でもよい）", ""]
    for ent in plan["files"]:
        out += [f"## {ent['file']}", "", f"- 文書: {ent['doc'] or '（不明）'}・比べた元: いまの原本から作り直した {ent['base'] or '—'}",
                f"- 直した人: {ent['by'] or '（文書のプロパティに無い。--by で書く）'}"]
        out += [f"- 注意: {n}" for n in ent["notes"]]
        out.append("")
        groups = [("ok", "取り込める差"), ("ambiguous", "候補が複数（人が選ぶ）"), ("conflict", "食い違い（人が選ぶ）"),
                  ("unmapped", "取り込めない差")]
        for st, title in groups:
            xs = [x for x in ent["changes"] if x["status"] == st]
            if not xs:
                continue
            out += [f"### {title}（{len(xs)} 件）", ""]
            if st == "unmapped":
                out += ["| 場所 | 前 | 後 | 理由 |", "|---|---|---|---|"]
                out += [f"| {x['where']} | {_v(x['old'])} | {_v(x['new'])} | {x['why']} |".replace("\n", " ") for x in xs]
            else:
                out += ["| 場所 | 前 → 後（文書の文字） | 原本 | 項目 | 値の前 → 後 |", "|---|---|---|---|---|"]
                for x in xs:
                    for n, cand in enumerate(x["candidates"]):
                        mark = ("古い値に戻すおそれ: " if cand.get("since") else "") + (f"候補 {n}: " if st != "ok" else "")
                        out.append(f"| {x['where']} | {_v(x['old'])} → {_v(x['new'])} | {cand['file']} | {mark}{cand['path_text']} |"
                                   f" {_v(cand['old'])} → {_v(cand['new'])} |".replace("\n", " "))
            out.append("")
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------- 原本の YAML への書き戻し
def _node_at(node, path):
    for p in path:
        if isinstance(node, yaml.MappingNode):
            hit = None
            for k, v in node.value:
                if isinstance(k, yaml.ScalarNode) and k.value == str(p):
                    hit = v
            if hit is None:
                raise KeyError(p)
            node = hit
        elif isinstance(node, yaml.SequenceNode):
            node = node.value[p]
        else:
            raise KeyError(p)
    if not isinstance(node, yaml.ScalarNode):
        raise KeyError("値でない")
    return node


def _flow(v) -> str:
    """流れの形（{…}・[…] の中）でも塊の形でも使える 1 行の書き方。"""
    s = yaml.safe_dump([v], allow_unicode=True, default_flow_style=True, width=1 << 30).strip()
    return s[1:-1]


def _scalar_text(v, node: yaml.ScalarNode, span: str) -> list[str]:
    """置き換える文字の候補（前の書き方に近い順）。"""
    out = []
    if not isinstance(v, str):
        return [_flow(v)]
    if node.style in ("|", ">"):
        head = span.split("\n", 1)[0]
        lines = span.split("\n")[1:]
        ind = next((len(x) - len(x.lstrip(" ")) for x in lines if x.strip()), 2)
        trail = len(span) - len(span.rstrip("\n"))
        body = v[:-1] if v.endswith("\n") else v
        hdr = "|" if v.endswith("\n") else "|-"
        indent_ind = re.search(r"\d", head)
        if indent_ind:
            hdr += indent_ind.group(0)
        out.append(hdr + "\n" + "\n".join((" " * ind + x) if x else "" for x in body.split("\n")) + "\n" * trail)
        out.append(json.dumps(v, ensure_ascii=False) + "\n" * trail)
        return out
    if node.style == '"':
        out.append(json.dumps(v, ensure_ascii=False))
    elif node.style == "'" and "\n" not in v:
        out.append("'" + v.replace("'", "''") + "'")
    out.append(_flow(v))
    out.append(json.dumps(v, ensure_ascii=False))
    return out


def set_values(text: str, edits: list[tuple[list, object]]) -> str:
    """YAML の文字の中で、edits の項目の値の範囲だけを置き換える。読み直して狙った項目だけが変わったことを確かめる。"""
    want = yaml.safe_load(text)
    for path, v in edits:
        set_at(want, path, v)
    for path, v in edits:
        node = _node_at(yaml.compose(text, Loader=yaml.SafeLoader), path)
        s, e = node.start_mark.index, node.end_mark.index
        span = text[s:e]
        ok = False
        for rep in _scalar_text(v, node, span):
            t2 = text[:s] + rep + text[e:]
            try:
                got = get_at(yaml.safe_load(t2), path)
            except (yaml.YAMLError, KeyError, IndexError, TypeError):
                continue
            if got == v:
                text, ok = t2, True
                break
        if not ok:
            raise ValueError(f"書き戻せない: {path}")
    if yaml.safe_load(text) != want:
        raise ValueError("書き戻した後の YAML が、狙った項目以外も変わっている")
    return text


def check_plan(root: pathlib.Path, plan: dict) -> None:
    """案（plan.json は人が手で直せる）の書き先が原本の YAML で、移すファイルが .. で受け口から出ないことを確かめる。
    違えば ValueError（何も書かない）。原本の範囲は、案を作るときに読むもの（render.sources）と同じ。"""
    import render
    root = root.resolve()
    sources = set(render.sources(root))
    again = "案を作り直す: uv run python tools/doc_import.py"
    for ent in plan["files"]:
        if ".." in pathlib.PurePosixPath(str(ent["file"])).parts:
            raise ValueError(f"案の file が受け口の外へ出る形: {ent['file']}（{again}）")
        for ch in ent["changes"]:
            for c in ch.get("candidates") or []:
                rel = str(c.get("file"))
                if rel not in sources or not (root / rel).resolve().is_relative_to(root):
                    raise ValueError(f"案の書き先が原本でない: {rel}（{again}）")


def apply_plan(root: pathlib.Path, plan: dict, accept: bool = False) -> list[dict]:
    """取り込める差（と、人が choose で選んだ候補）を原本に書き戻す。返す: 書いた直しの一覧。
    書く項目が文書を作った後に変わった・作った元が分からないときは、何も書かない（accept は人の指定。通した理由は plan["accepted"]）。
    案の後に文書が置き直された・書き換える値が案の後に変わったときは、指定があっても書かない。"""
    check_plan(root, plan)
    by_file: dict[str, dict] = {}
    writes_of: dict[str, list] = {}   # 置いた文書 → その直し
    for ent in plan["files"]:
        for ch in ent["changes"]:
            if ch["status"] == "ok":
                c = ch["candidates"][0]
            elif ch["status"] in ("ambiguous", "conflict") and isinstance(ch.get("choose"), int) and 0 <= ch["choose"] < len(ch["candidates"]):
                c = ch["candidates"][ch["choose"]]
            else:
                continue
            by_file.setdefault(c["file"], {})[tuple(c["path"])] = c
            if ent.get("sha") != IB.digest(root / ent["file"]):
                raise ValueError(f"{ent['file']} が案を作った後に置き直されたか、無くなった。案を作り直す（--plan を付けずに回す）")
            writes_of.setdefault(ent["file"], []).append(c)
    writes, now = [], {}
    for rel, items in sorted(by_file.items()):
        p = root / rel
        text = p.read_text(encoding="utf-8")
        cur = now[rel] = yaml.safe_load(text)
        edits = []
        for path, c in items.items():
            IB.same(get_at(cur, path), c["old"], f"{rel} の {c['path_text']}")
            if c.get("item") not in (None, IB.item_key(cur, path)):
                raise ValueError(f"{rel} の {c['item']} の並びが案を作った後に変わった（案を作り直す）")
            edits.append((list(path), c["new"]))
        writes.append((p, text, set_values(text, edits), list(items.values())))
    notes: list[str] = []
    for entry, cands in sorted(writes_of.items()):   # 値の確かめが全部通ってから、基準を確かめ、全部通ってから書く
        targets = [(c["file"], IB.item_key(now[c["file"]], c["path"])) for c in cands]
        notes += IB.require(root, IB.read_stamp(root / entry), targets, accept, entry)
    done = []
    for p, read, new, items in writes:
        IB.swap(p, read, new)
        done += items
    plan["accepted"] = notes
    return done


def refusal(plan: dict, e: IB.BaseChanged) -> list[str]:
    """基準で止めたときの理由と、利用者が自分で進める手順。"""
    if e.missing:
        return [f"{e.what}: この版より前に作った文書か、記録が壊れている（作った時の原本の記録が無い）。何も書かなかった",
                "直しは、render.py で作り直した文書に移して置き直し、--plan を付けずに回して案を作り直す", IB.ONLY_HUMAN]
    out = [f"{e}。何も書かなかった", "次の差は、文書を作った後に原本が変わった項目に書く（新しい値を古い値に戻すおそれ）:"]
    for ent in plan["files"]:
        for ch in ent["changes"]:
            for c in ch.get("candidates") or []:
                if ent["file"] == e.what and c.get("since") and ch["status"] != "skip":
                    out.append(f"  - {ch['where']}: {_v(c['old'])} → {_v(c['new'])}（{c['file']} の {c['path_text']}）")
    out.append("自分で直した差でなければ、out/doc-import/plan.json のその差の status を skip にして --apply --plan で書く。"
               "自分の直しなら、render.py で作り直した文書に移して置き直し、--plan を付けずに回す")
    out.append(IB.ONLY_HUMAN)
    return out


# ---------------------------------------------------------------- 入口
def incoming_files(root: pathlib.Path) -> list[pathlib.Path]:
    d = root / INCOMING
    if not d.is_dir():
        return []
    return sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in KINDS and not p.name.startswith(("~$", ".")))


def fresh_render(root: pathlib.Path, out: pathlib.Path) -> None:
    import render
    render.render(root, out, slides="build", office_fit="off")


def former_named(catalog: dict, files: list[pathlib.Path]) -> list[dict]:
    """置いた文書のうち、名前を変える前の名前（目録の former_file_name）のものの文書の項目。
    例 段で分ける前の「結合テスト仕様書」（DOC-T03。内部結合と外部結合の 1 冊）。"""
    out = []
    for d in catalog.get("documents") or []:
        if isinstance(d, dict) and d.get("former_file_name"):
            head = f"{d['id']}_{DP.safe_name(d['former_file_name'])}"
            if any(unicodedata.normalize("NFC", f.name).removeprefix("_").startswith(head + ".") for f in files):
                out.append(d)
    return out


@contextlib.contextmanager
def before_split(ids: list[str]):
    """段で分ける前の形（全部の段のシナリオ）で作り直す間。前の名前の文書は、この形と比べないと行がずれて
    人が直していない所まで差に出る（2026-12-25 の試しで、直した 2 か所に対し取り込める差 76 件）。"""
    import design_books
    was = design_books.ALL_LEVELS
    design_books.ALL_LEVELS = bool(ids) or was
    try:
        yield
    finally:
        design_books.ALL_LEVELS = was


SPLIT_NOTE = ("段で分ける前の名前の文書なので、分ける前の形（内部結合と外部結合の全部のシナリオ）と比べた。"
              "取り込む直しは、どちらの段の行も原本の integration-tests.yaml に入る。次からは今の名前の 2 冊（内部結合・外部結合）を直して置く")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)   # 省略形で権限の表をすり抜けさせない
    ap.add_argument("files", nargs="*", help=f"取り込む文書（省略すると {INCOMING}/ の全部）")
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--apply", action="store_true", help="取り込める差を原本に書き戻し、作り直し、置いた文書を done/ に移す")
    ap.add_argument("--plan", help="--apply で使う案（plan.json。choose で候補を選んだもの）")
    ap.add_argument("--by", default="", help="直した人（文書のプロパティより優先）")
    ap.add_argument("--no-render", action="store_true", help="--apply の後に作り直さない（テスト用）")
    ap.add_argument("--keep", action="store_true", help="--apply の後に置いた文書を done/ に移さない")
    ap.add_argument(IB.ACCEPT, action="store_true", help="原本が変わった・作った元が分からないときも、人が確かめたうえで書く")
    ap.add_argument("--init", action="store_true", help="置き場所と説明の README を作る")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    if a.accept_changed_base and LA.refuse(root, IB.ACCEPT):
        return 1
    if a.init:
        d = root / INCOMING
        for sub in ("", "minutes", "inquiries", "wbs"):   # 議事録・問合せの回答は tools/intake.py、WBS は tools/wbs_sync.py が読む
            (d / sub).mkdir(parents=True, exist_ok=True)
        if not (d / "README.md").exists() or "取り込むものの置き場所" not in (d / "README.md").read_text(encoding="utf-8"):
            (d / "README.md").write_text(README, encoding="utf-8")
        print(f"doc_import: 置き場所 {INCOMING}/ を作った")
        return 0
    files = [pathlib.Path(f).resolve() for f in a.files] if a.files else incoming_files(root)
    if a.plan:
        plan = json.loads(pathlib.Path(a.plan).read_text(encoding="utf-8"))
        files = [root / e["file"] if not pathlib.Path(e["file"]).is_absolute() else pathlib.Path(e["file"]) for e in plan["files"]]
    if not files:
        print(f"doc_import: 取り込む文書が無い（{INCOMING}/ に、直した文書を生成したときの名前で置く）")
        return 0
    if not a.plan:
        import render_forms
        formers = former_named(render_forms.load_catalog(root)[0], files)
        with tempfile.TemporaryDirectory() as tmp, before_split([d["id"] for d in formers]):
            fresh_render(root, pathlib.Path(tmp))
            plan = plan_files(root, files, pathlib.Path(tmp), a.by)
        for ent in plan["files"]:
            if ent.get("doc") in {d["id"] for d in formers}:
                ent["notes"].append(SPLIT_NOTE)
    out = root / PLAN_DIR
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = plan_md(plan)
    (out / "plan.md").write_text(md, encoding="utf-8")
    c = counts(plan)
    print(f"doc_import: 取り込める差 {c['ok']} 件・候補が複数 {c['ambiguous']} 件・食い違い {c['conflict']} 件・取り込めない差 {c['unmapped']} 件"
          f"（案: {PLAN_DIR}/plan.md・plan.json）")
    if not a.apply:
        return 0
    try:
        done = apply_plan(root, plan, a.accept_changed_base)
    except IB.BaseChanged as e:
        print("\n".join(f"doc_import: {x}" for x in refusal(plan, e)))
        return 1
    except ValueError as e:
        print(f"doc_import: 書き戻せない: {e}")
        return 1
    print(f"doc_import: 原本に {len(done)} 件を書き戻した: " + "・".join(sorted({c['file'] for c in done})))
    if plan.get("accepted"):
        md += "\n## 指定で通した確かめ\n\n" + "".join(f"- {x}\n" for x in plan["accepted"])
        (out / "plan.md").write_text(md, encoding="utf-8")
        print("\n".join(f"doc_import: {x}" for x in plan["accepted"]))
    if not a.no_render:
        import render
        res = render.render(root, root / render.OUT, office_fit="off")
        print(f"doc_import: 作り直した（{len(res['documents'])} 文書）" + ("・エラー " + "・".join(res["errors"]) if res["errors"] else ""))
    if not a.keep:
        stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
        dd = root / INCOMING / DONE / stamp
        dd.mkdir(parents=True, exist_ok=True)
        for f in files:
            if f.exists() and DP.in_inbox(root, str(f), ("",)):
                shutil.move(str(f), str(dd / f.name))
        (dd / "plan.md").write_text(md, encoding="utf-8")
        (dd / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"doc_import: 置いた文書と案を {dd.relative_to(root)}/ に移した")
    return 0


if __name__ == "__main__":
    sys.exit(main())
