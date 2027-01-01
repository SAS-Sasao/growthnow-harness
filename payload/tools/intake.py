#!/usr/bin/env python3
"""intake — 議事録と、客先が回答を書いて返した問合せ一覧の Excel を、いつでも（要件定義の PR がマージされた後でも）取り込む。

人が置くものは全部 deliverables/_incoming/ の下に揃える（取込の入口は Skill /doc-import。フォルダの種類で振り分ける）:
  deliverables/_incoming/               手で直した文書（tools/doc_import.py）
  deliverables/_incoming/minutes/       議事録（.md・.txt・.docx・.pdf）          ← この道具
  deliverables/_incoming/inquiries/     回答を書いて返ってきた問合せ一覧（.xlsx） ← この道具
  deliverables/_incoming/done/{日時}/{種類}/   取り込んだもの（と取り込みの案）

  python tools/intake.py                 # 置いたものを読み、取り込みの案（out/intake/plan.md・plan.json）を出す。原本は変えない
  python tools/intake.py --apply         # 案のうち status が ok の行を原本に書き、全文書を作り直し、置いたものを done/ に移す
  python tools/intake.py --apply --accept-changed-base   # 案の後に原本が変わっていても、人が確かめて書く
  python tools/intake.py --apply --plan out/intake/plan.json   # 人が status（ok/skip）や inq（当てる問合せ）を直した案で書く
  python tools/intake.py --init          # 置き場所（minutes/・inquiries/）と説明の README を作る

案に出すもの（オーナー 2026-12-20「取込際に成果物を横断して確認してほしいものの、何でもかんでも更新すればいいわけではない。
あくまでも影響がある個所を更新」）:
- 問合せの回答: 回答・回答日・回答者を問合せ一覧（shared/inquiries.yaml）に戻し、状態を回答済にする（行は INQ 番号で対応づける）
- 回答で見直しが要りそうな原本の項目（影響の候補）: 根拠を示せるものだけ。問合せの止まるもの（blocks）・行の inquiry/question などで
  問合せを指す行・回答の文が ID で名指しした行。各行に「なぜ影響があるか」を書く。**原本の項目は書き換えない**（直すのは人・/doc-talk・担当のチーム）
- 確かめた（変えない）: 影響の候補を参照しているだけの行（間接）・名前が文に出るだけの行。書き換えない
- 回答が新しい問いを生むもの・客先が Excel に足した行・議事録の新しい要望: 問合せの候補（C-TK-NN）にし、--apply で inquiries merge に流す
- 議事録: 回答に当たる発言 → 上と同じ。決まったこと → 決定の記録（decisions.yaml）に足す。宿題・課題 → 課題管理簿の元（risks.yaml の課題）に足す。
  どの発言も入力の整理（intake.yaml。RFP 対応表の「入力の整理」）に、どのファイルの何行目かとともに残す
- 知らせ: 客先が足した行・列、問合せ一覧に無い INQ 番号、当てられなかった発言（plan.json の inq に人が書けば取り込む）

同じものを 2 回置いても二重に書かない（2026-12-21 試しの写しで見つけた）: 入力の整理に元のファイル（done/{日時}/ を除く）と行と本文が同じ行が
あるか、決定・課題・問合せ（と候補）に本文が同じ行があれば「取り込み済み」として飛ばし、案に件数と行き先の ID を出す。
人が確かめる（confirm）のまま書かなかった回答だけは案に出し続ける（入力の整理の行は足さない）。
--apply で書くのは、問合せ一覧の回答した行の answer・status と、決定・課題・入力の整理・候補の行の追加だけ。
書く前後で原本を読み直し、狙った項目以外が変わっていないことを確かめる（確かめられなければ書かない）。
作り直しの前後の生成物を比べ、変わった生成物が「書いた原本を使う文書」だけであることを確かめる（理由の無い変化を数えて出す）。
"""
from __future__ import annotations

import argparse
import datetime as dt
import hashlib
import json
import pathlib
import re
import shutil
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import id_shapes  # noqa: E402
import pdf_guard
import deliverable_paths as DP  # noqa: E402
import impact  # noqa: E402
import import_base as IB  # noqa: E402
import inquiries as INQ  # noqa: E402
import lead_authority as LA  # noqa: E402
import source_yaml as yaml  # noqa: E402
from spec_check import LABEL_MAX, items_of  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
INCOMING = f"{DP.OUT}/{DP.INCOMING}"
DONE = "done"
KINDS = {"minutes": (".md", ".txt", ".docx", ".pdf"), "inquiries": (".xlsx",)}
PLAN_DIR = "out/intake"
FILES = {
    "inq": "docs/01-requirements/shared/inquiries.yaml",
    "dec": "docs/00-project/decisions.yaml",
    "risk": "docs/01-requirements/04-plan/risks.yaml",
    "intake": "docs/01-requirements/00-input/intake.yaml",
    "people": "docs/01-requirements/02-business/stakeholders.yaml",
    "lists": "docs/lists.yaml",
}
CAND_FILE = "docs/01-requirements/shared/candidates/intake.yaml"
CAND_PREFIX = "C-TK"
INQ_ID = re.compile(rf"\b{id_shapes.of('INQ')}\b")
ANY_ID = id_shapes.ROW_RE   # 画面の SC-NN（2 桁）も含める。原本に在る ID だけを使う
DATE_RE = re.compile(r"(\d{4})\s*[-/年.]\s*(\d{1,2})\s*[-/月.]\s*(\d{1,2})")
ASK_RE = re.compile(r"[^。！？!?\n]*[？?]")
# 議事録の見出しの種類（見出しの言葉 → 発言の種類）
HEADS = [("decision", re.compile(r"決定|決まった")),
         ("homework", re.compile(r"宿題|ToDo|TODO|アクション|対応事項|持ち帰り|課題")),
         ("requirement", re.compile(r"要望|要件の追加|変更の依頼|追加の依頼|新しい要件")),
         ("answer", re.compile(r"確認事項|回答|問合せ|問い合わせ|Q&A|質疑"))]
KIND_JA = {"answer": "回答", "requirement": "要望", "decision": "決定", "homework": "課題"}
# 問合せ一覧の Excel の列（render.py の inquiries_xlsx と同じ見出し）
XLSX_COLS = {"ID": "id", "種類": "kind", "問い": "question", "推す案": "proposal", "代案": "alternatives",
             "当てはまった理由": "reason", "出典": "source", "止まるもの": "blocks", "段": "stage", "回答期限": "due",
             "状態": "status", "回答": "answer", "回答日": "answered_on", "回答者": "by", "反映先": "reflected_to",
             "回答の要る時期": "needed_by", "回答する側": "answer_by"}
TRIAGE_COLS = {"needed_by": "回答の要る時期", "answer_by": "回答する側"}   # 原本と違っていても取り込まず、知らせる
SKIP_SHEETS = {"改版履歴", "出典と生成", "リスト"}
from doc_import import README  # noqa: E402  置き場所の説明は 1 つ（手で直した文書と共通）


# ---------------------------------------------------------------- 読む
def load(root: pathlib.Path, rel: str):
    p = root / rel
    if not p.exists():
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def norm(s) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def iso(v) -> str | None:
    if v in (None, ""):
        return None
    if isinstance(v, dt.datetime):
        return v.date().isoformat()
    if isinstance(v, dt.date):
        return v.isoformat()
    m = DATE_RE.search(str(v))
    if m:
        return f"{int(m.group(1)):04d}-{int(m.group(2)):02d}-{int(m.group(3)):02d}"
    return None


@pdf_guard.guard()
def minutes_lines(path: pathlib.Path) -> list[str]:
    """議事録を行の並びに（見出しは「# 」で始める）。"""
    suf = path.suffix.lower()
    if suf in (".md", ".txt"):
        return path.read_text(encoding="utf-8", errors="ignore").splitlines()
    if suf == ".docx":
        from docx import Document
        out = []
        for p in Document(str(path)).paragraphs:
            t = p.text.strip()
            if not t:
                out.append("")
            elif (p.style.name or "").lower().startswith(("heading", "title", "見出し", "表題")):
                out.append("# " + t)
            elif (p.style.name or "").lower().startswith(("list", "箇条書き")):
                out.append("- " + t)
            else:
                out.append(t)
        return out
    if suf == ".pdf":
        import pymupdf
        out = []
        with pymupdf.open(str(path)) as doc:
            for page in doc:
                out += page.get_text().splitlines()
        return out
    return []


class People:
    """発言者・回答者・担当の言葉を関係者（SH）に当てる。1 つに決まらなければ言葉のまま。"""

    def __init__(self, doc: dict):
        self.rows = [r for r in items_of(doc) if r.get("id")]
        self.meetings = [m for m in (doc.get("meetings") or []) if isinstance(m, dict) and m.get("name")] if isinstance(doc, dict) else []

    def match(self, text: str) -> str | None:
        t = norm(text)
        if not t:
            return None
        for keys in (("abbr", "label", "role"), ("dept",)):
            hit = {r["id"] for r in self.rows for k in keys if r.get(k) and norm(r[k]) == t}
            if len(hit) == 1:
                return hit.pop()
        hit = {r["id"] for r in self.rows for k in ("abbr", "label", "dept") if r.get(k) and len(norm(r[k])) >= 3 and norm(r[k]) in t}
        return hit.pop() if len(hit) == 1 else None

    def meeting(self, text: str) -> str | None:
        t = norm(text)
        best = None
        for m in self.meetings:
            n = norm(m["name"])
            if n and n in t and (best is None or len(n) > len(norm(best))):
                best = m["name"]
        return best


# ---------------------------------------------------------------- 横断の確かめ（根拠のある影響と、確かめただけのもの）
class Index:
    def __init__(self, root: pathlib.Path):
        snap = impact.snapshot(root, None)
        self.recs = impact.records(snap)
        for rel, text in snap.items():   # items 以外の並び（画面一覧 screens など）の行も ID で引けるように
            try:
                doc = yaml.safe_load(text) if rel.endswith(".yaml") else None
            except yaml.YAMLError:
                continue
            for k, v in (doc.items() if isinstance(doc, dict) else []):
                if k != "items" and isinstance(v, list):
                    for row in v:
                        if isinstance(row, dict) and isinstance(row.get("id"), str) and ANY_ID.fullmatch(row["id"]):
                            self.recs.setdefault(row["id"], {}).setdefault(rel, row)
        self.refs: dict[str, list[tuple[str, str, str]]] = {}   # 参照される ID → [(参照する ID, ファイル, キー)]
        for i, files in self.recs.items():   # つながりの項目（値が ID か ID の並び）だけを見る。文の中の ID は見ない
            for rel, row in files.items():
                for key, v in row.items():
                    vals = v if isinstance(v, list) else [v]
                    if key == "id" or not vals or not all(isinstance(x, str) and ANY_ID.fullmatch(x.strip()) for x in vals):
                        continue
                    for ref in vals:
                        if ref.strip() != i:
                            self.refs.setdefault(ref.strip(), []).append((i, rel, key))
        self.names: list[tuple[str, str, str]] = []   # (名前, ID, ファイル)
        for i, files in self.recs.items():
            for rel, row in files.items():
                for k in ("name", "label", "title"):
                    v = row.get(k)
                    if isinstance(v, str) and len(norm(v)) >= 4:
                        self.names.append((norm(v), i, rel))
        self.docs_of = docs_of_files(root)

    def file_of(self, i: str) -> str:
        return sorted(self.recs.get(i, {"": None}))[0]

    def label(self, i: str) -> str:
        for row in self.recs.get(i, {}).values():
            for k in ("name", "label", "title", "question", "decision", "text"):
                if isinstance(row.get(k), str):
                    v = row[k].strip()
                    return v if len(v) <= 40 else v[:39] + "（略）"
        return ""

    def assess(self, text: str, inqs: list[str], exclude: set[str] = frozenset()) -> tuple[list[dict], list[dict]]:
        """(影響の候補, 確かめた〈変えない〉)。影響の候補は根拠のつながりがあるものだけ。"""
        hits: dict[str, dict] = {}

        def add(i, why):
            if i in exclude or i in inqs or i not in self.recs:
                return
            e = hits.setdefault(i, {"id": i, "name": self.label(i), "file": self.file_of(i), "why": []})
            if why not in e["why"]:
                e["why"].append(why)
        for q in inqs:
            row = next(iter(self.recs.get(q, {}).values()), {})
            for b in row.get("blocks") or []:
                for i in ANY_ID.findall(str(b)):
                    add(i, f"問合せ {q} の止まるもの（blocks）に入っている")
            for who, _, key in self.refs.get(q, []):
                if key in ("inquiry", "question", "source", "basis", "decided_by", "reflected_to"):
                    add(who, f"この行が {key} で問合せ {q} を指している")
        for i in sorted(set(ANY_ID.findall(text or ""))):
            if i not in inqs:
                add(i, "文が ID で名指ししている")
        found = list(hits.values())
        seen = set(hits) | set(inqs) | set(exclude)
        checked: dict[str, dict] = {}
        for e in found:
            for who, rel, key in self.refs.get(e["id"], []):
                if who not in seen and who not in checked and not who.startswith(("DC-", "INQ-", "IN-")):
                    checked[who] = {"id": who, "name": self.label(who), "file": rel,
                                    "why": f"{e['id']} を {key} で参照しているだけ（回答・発言とは直接つながらない）"}
        t = norm(text)
        for name, i, rel in self.names:
            if name in t and i not in seen and i not in checked:
                checked[i] = {"id": i, "name": self.label(i), "file": rel, "why": "名前が文に出るが、問合せ・発言とのつながり（ID）は無い"}
        return found, sorted(checked.values(), key=lambda x: x["id"])


def docs_of_files(root: pathlib.Path) -> dict[str, list[str]]:
    """原本のファイル → それを章に入れる文書の ID。"""
    try:
        import render
        import render_forms
        catalog, _ = render_forms.load_catalog(root)
        parts, _ = render.assign(catalog, render.sources(root))
    except Exception:   # noqa: BLE001  目録が読めなくても案は出す（文書の列が空になる）
        return {}
    out: dict[str, list[str]] = {}
    for (doc, _), rels in parts.items():
        for r in rels:
            if doc not in out.setdefault(r, []):
                out[r].append(doc)
    return out


# ---------------------------------------------------------------- 問合せ一覧の Excel
def read_inquiry_book(path: pathlib.Path) -> tuple[list[dict], list[str], list[str], list[str], list[str]]:
    """(行, 知っている列の見出し, 客先が足した列の見出し, 読んだシート, 読めなかったシート)。
    ID と回答の見出しを持つシートは全部読む（顧客回答・内部回答など。backlog 137）。
    行は {"sheet": シート名, "row": 行番号, "cells": {キー: 値}, "extra": {見出し: 値}}。"""
    from openpyxl import load_workbook
    wb = load_workbook(str(path), data_only=True)
    rows, known, extra, read, skipped = [], [], [], [], []
    for ws in wb.worksheets:
        heads, head_row = {}, 0
        for hr in range(1, min(ws.max_row, 10) + 1):
            found = {c.column: str(c.value).strip() for c in ws[hr] if c.value not in (None, "")}
            if "ID" in found.values() and "回答" in found.values():
                heads, head_row = found, hr
                break
        if not heads:
            if ws.title not in SKIP_SHEETS and ws.sheet_state == "visible":
                skipped.append(ws.title)
            continue
        read.append(ws.title)
        known += [h for h in heads.values() if h in XLSX_COLS and h not in known]
        extra += [h for h in heads.values() if h not in XLSX_COLS and h not in extra]
        for r in range(head_row + 1, ws.max_row + 1):
            cells, ex = {}, {}
            for col, h in heads.items():
                v = ws.cell(row=r, column=col).value
                if v in (None, ""):
                    continue
                if h in XLSX_COLS:
                    cells[XLSX_COLS[h]] = v
                else:
                    ex[h] = v
            if cells or ex:
                rows.append({"sheet": ws.title, "row": r, "cells": cells, "extra": ex})
    return rows, known, extra, read, skipped


# ---------------------------------------------------------------- 議事録
def parse_minutes(lines: list[str], pp: People) -> dict:
    title, held_on, kind = "", None, "other"
    head_text = []
    items: list[dict] = []
    for n, raw in enumerate(lines, 1):
        s = raw.strip()
        if not s:
            continue
        h = re.match(r"^(#{1,6}\s*|■\s*|【)(.+?)】?\s*$", s) or re.match(r"^([^-・*0-9①-⑳].{0,20}?)[:：]\s*$", s)
        if h:
            text = h.group(2) if h.lastindex and h.lastindex >= 2 else h.group(1)
            if not title:
                title = text.strip()
                continue
            kind = next((k for k, rx in HEADS if rx.search(text)), "other")
            continue
        if not title:
            title = s
            continue
        if re.match(r"^[-・*•]\s*(日時|日付|開催日|開催)", s) or re.match(r"^(日時|日付|開催日|開催)", s):
            held_on = held_on or iso(s)
        if re.match(r"^[-・*•]?\s*(日時|日付|開催|場所|出席|参加|欠席|記録|作成)", s):
            head_text.append(s)
            continue
        b = re.match(r"^(?:[-・*•]|\d+[.)．]|[①-⑳])\s*(.+)$", s)
        if b:
            items.append({"kind": kind, "line": n, "text": b.group(1).strip()})
        elif items and items[-1]["line"] >= n - 3 and raw.startswith((" ", "\t", "　")):
            items[-1]["text"] += " " + s
        else:
            items.append({"kind": kind, "line": n, "text": s, "loose": True})
    held_on = held_on or iso(title)
    meeting = pp.meeting(title) or pp.meeting(" ".join(head_text))
    return {"title": title, "held_on": held_on, "meeting": meeting, "head": head_text, "items": items}


def speaker(text: str, pp: People) -> tuple[str, str | None, str]:
    """（文, 発言者の SH か None, 発言者の言葉）。文の末の（…）を発言者として外す。"""
    m = re.search(r"[（(]([^（）()]{2,30})[）)]\s*$", text)
    if m and not re.search(r"担当[:：]|期限[:：]", m.group(1)):
        sh = pp.match(m.group(1))
        if sh or re.search(r"部|課|室|担当|PM|チーム|営業|経理|物流|発注元|開発側", m.group(1)):
            return text[:m.start()].strip(), sh, m.group(1).strip()
    return text, None, ""


def match_inquiry(text: str, inq_rows: dict[str, dict]) -> str | None:
    ids = INQ_ID.findall(text)
    if ids:
        return ids[0]
    for q in re.findall(r"「([^」]{4,40})」", text):   # 問いの名前（label）か問いの文の一部
        hit = [i for i, r in inq_rows.items() if norm(q) and (norm(q) == norm(r.get("label")) or norm(q) in norm(r.get("question")))]
        if len(hit) == 1:
            return hit[0]
    return None


def answer_text(text: str) -> str:
    t = INQ_ID.sub("", text)
    t = re.sub(r"^[\s（(][^）)]{0,30}[）)]", "", t.strip())   # INQ の後の（名前）
    t = re.sub(r"^「[^」]{0,40}」", "", t.strip())
    return t.strip(" :：、").strip()


# ---------------------------------------------------------------- 案を作る
class Seq:
    def __init__(self, text: str, prefix: str, width: int):
        nums = [int(n) for n in re.findall(rf"\b{id_shapes.of(prefix, capture=True)}\b", text)]
        self.n, self.prefix, self.width = max(nums, default=0), prefix, width

    def next(self) -> str:
        self.n += 1
        return f"{self.prefix}-{self.n:0{self.width}d}"


def width_of(text: str, prefix: str, default: int) -> int:
    m = re.search(rf"\b{id_shapes.of(prefix, capture=True)}\b", text)
    return len(m.group(1)) if m else default


def _src_key(file: str) -> str:
    """入力の整理の source.file から、取り込みの日時のフォルダを除いた部分（minutes/2027-06-04_定例.md）。"""
    f = str(file or "").replace("\\", "/")
    f = re.sub(r"^\{done\}/", "", f)
    return re.sub(r"^.*?/" + re.escape(DONE) + r"/[^/]+/", "", f)


def taken_index(root: pathlib.Path) -> dict:
    """取り込み済みの判定に使う索引（同じ取り込みを 2 回回しても二重に書かないため）:
    records 入力の整理の (元のファイル・行・正規化した本文) → IN / dec 決定の正規化した本文 → DC /
    issue 課題の正規化した本文 → IS / q 問合せと問合せの候補の正規化した問い → INQ か候補の ID。"""
    out: dict[str, dict] = {"records": {}, "dec": {}, "issue": {}, "q": {}}
    for r in items_of(load(root, FILES["intake"])):
        for s_ in r.get("source") or []:
            if isinstance(s_, dict) and s_.get("file"):
                out["records"][(_src_key(s_["file"]), str(s_.get("loc") or ""), norm(r.get("text")))] = str(r.get("id"))
    for r in items_of(load(root, FILES["dec"])):
        out["dec"].setdefault(norm(r.get("decision")), str(r.get("id")))
    for r in items_of(load(root, FILES["risk"])):
        out["issue"].setdefault(norm(r.get("text")), str(r.get("id")))
    rows = items_of(load(root, FILES["inq"]))
    if (root / INQ.CAND_DIR).is_dir():
        for cf in sorted((root / INQ.CAND_DIR).glob("*.yaml")):
            rows += items_of(yaml.safe_load(cf.read_text(encoding="utf-8")) or {})
    for r in rows:
        if r.get("question"):
            out["q"].setdefault(norm(r.get("question")), str(r.get("id")))
    return out


def build_plan(root: pathlib.Path, files: list[pathlib.Path], today: str) -> dict:
    inq_doc = load(root, FILES["inq"])
    inq_rows = {str(r["id"]): r for r in items_of(inq_doc) if r.get("id")}
    pp = People(load(root, FILES["people"]))
    lists = load(root, FILES["lists"])
    inq_kinds = ((lists.get("lists") or {}).get("inquiry_kind") or {}).get("values") or [] if isinstance(lists, dict) else []
    texts = {k: (root / v).read_text(encoding="utf-8") if (root / v).exists() else "" for k, v in FILES.items()}
    cand_text = "\n".join(p.read_text(encoding="utf-8") for p in (root / INQ.CAND_DIR).glob("*.yaml")) if (root / INQ.CAND_DIR).is_dir() else ""
    seq = {"DC": Seq(texts["dec"], "DC", width_of(texts["dec"], "DC", 3)),
           "IS": Seq(texts["risk"], "IS", width_of(texts["risk"], "IS", 2)),
           "IN": Seq(texts["intake"], "IN", width_of(texts["intake"], "IN", 3)),
           "C": Seq(cand_text, CAND_PREFIX, 2)}
    ix = Index(root)
    shown = shown_answer(root, load(root, FILES["people"]))
    plan = {"people": {r["id"]: r.get("label") or r.get("role") or r["id"] for r in pp.rows}, "made": today, "files": [], "answers": [], "candidates": [], "decisions": [], "issues": [], "records": [],
            "requirements": [], "notices": [], "unsorted": [], "unchanged": [], "taken": [],
            "docs_of": {k: ix.docs_of.get(FILES[k], []) for k in ("inq", "dec", "risk", "intake")}}
    by_inq: dict[str, dict] = {}
    taken = taken_index(root)

    def already(where, what, text, hit) -> bool:
        if hit:
            plan["taken"].append(f"{where}: {what}「{text}」は取り込み済み（{hit}）")
        return bool(hit)

    def answer(inq, text, on, by, by_text, src, where, rel, record=None):
        cur = inq_rows.get(inq) if inq else None
        old = cur.get("answer") if cur else None
        old_text = old.get("text") if isinstance(old, dict) else old
        status = "ok"
        note = ""
        if inq and not cur:
            status, note = "unmatched", f"{inq} は問合せ一覧に無い"
        elif not inq:
            status, note = "unmatched", "どの問合せへの回答か決まらない（plan.json の inq に INQ 番号を書けば取り込む）"
        elif old_text and norm(text) in (norm(old_text), norm(shown(old))):
            plan["unchanged"].append(f"{inq}（{where}）: 回答は原本と同じ")
            return None
        elif old_text:
            status, note = "confirm", "前の回答がある。置き換えるなら status を ok にする"
        if inq and inq in by_inq and status == "ok":
            status, note = "confirm", f"同じ問合せへの回答が {by_inq[inq]['from']['where']} にもある"
        impacts, checked = ix.assess(text, [inq] if inq else [])
        ent = {"key": f"A-{len(plan['answers']) + 1:02d}", "status": status, "note": note, "inq": inq,
               "question": (cur or {}).get("question", ""), "text": text, "answered_on": on, "by": by, "by_text": by_text,
               "source": src, "from": {"file": rel, "where": where}, "old": {"inq": inq, "status": (cur or {}).get("status"), "answer": old_text},
               "reflected_to": (cur or {}).get("reflected_to") or [],
               "impacts": impacts, "checked": checked, "record": record,
               "docs": ix.docs_of.get(FILES["inq"], [])}
        plan["answers"].append(ent)
        if inq and status == "ok":
            by_inq[inq] = ent
        for q in ASK_RE.findall(text):   # 回答が新しい問いを生む。問いの文をそのまま問いにし、元の問合せは理由と出典に持たせる
            q = q.strip()
            if already(where, "回答の中の問い", q, taken["q"].get(norm(q))):
                continue
            candidate("不明確", q, f"{inq + ' の' if inq else ''}回答（{where}）の中の問い", [b for b in ((cur or {}).get("blocks") or [])],
                      where, rel, record, "（回答から）", source=[inq] if inq else [])
        return ent

    def candidate(kind, question, reason, blocks, where, rel, record=None, tag="", proposal="", source=None):
        cid = seq["C"].next()
        row = {"id": cid, "kind": kind if kind in inq_kinds or not inq_kinds else "抜け", "question": question}
        if proposal:
            row["proposal"] = proposal
        row |= {"reason": reason, "blocks": [b for b in blocks if b], "stage": "要件", "due": "TBD"}
        src = ([record] if record else []) + [x for x in source or [] if x]
        if src:
            row["source"] = src
        taken["q"].setdefault(norm(question), cid)   # 同じ回の中の重なりも 1 つに
        plan["candidates"].append({"key": cid, "status": "ok", "row": row, "from": {"file": rel, "where": where}, "tag": tag})
        return cid

    for f in files:
        rel = str(f.relative_to(root)) if f.is_relative_to(root) else str(f)
        kind = f.parent.name
        if kind == "inquiries":
            rows, known, extra, sheets, skipped = read_inquiry_book(f)
            plan["files"].append({"file": rel, "kind": "inquiries", "rows": len(rows), "extra_columns": extra, "sheets": sheets})
            if not rows:
                plan["notices"].append(f"{f.name}: 問合せ一覧の見出し（ID・回答）が見つからない。読まなかった")
                continue
            for t in skipped:
                plan["notices"].append(f"{f.name}: シート「{t}」は見出し（ID・回答）が無く、読まなかった")
            for h in extra:
                plan["notices"].append(f"{f.name}: 客先が列「{h}」を足している（取り込まない。中身は下の表）")
            seen = set()
            for r in rows:
                c, where = r["cells"], f"{f.name}" + (f" の「{r['sheet']}」" if len(sheets) > 1 else "") + f" の {r['row']} 行目"
                for h, v in r["extra"].items():
                    plan["notices"].append(f"{where}（{c.get('id') or 'ID なし'}）の「{h}」: {v}")
                rid = str(c.get("id") or "").strip()
                if not rid:
                    q = str(c.get("question") or c.get("answer") or " ".join(str(v) for v in r["extra"].values())).strip()
                    if q and already(where, "客先が足した行", q, taken["q"].get(norm(q))):
                        continue
                    if q:
                        plan["notices"].append(f"{where}: 客先が行を足している（ID なし）。問合せの候補にした")
                        candidate(str(c.get("kind") or "抜け"), q, f"客先が問合せ一覧の Excel に足した行（{where}）", [], where, rel,
                                  tag="（客先が足した行）")
                    continue
                if not INQ_ID.fullmatch(rid):
                    plan["notices"].append(f"{where}: ID「{rid}」は問合せの番号ではない。読まなかった")
                    continue
                seen.add(rid)
                cur = inq_rows.get(rid) or {}
                for key, head in TRIAGE_COLS.items():
                    v = str(c.get(key) or "").strip()
                    if cur and v and v != str(cur.get(key) or ""):
                        plan["notices"].append(f"{where}（{rid}）: 「{head}」が原本と違う（Excel は {v}・原本は {cur.get(key) or '空'}。取り込まない。直すなら原本の {key}）")
                text = str(c.get("answer") or "").strip()
                if not text:
                    continue
                on = iso(c.get("answered_on"))
                if not on:
                    plan["notices"].append(f"{where}（{rid}）: 回答日が空。取り込んだ日（{today}）にした")
                by_text = str(c.get("by") or "").strip()
                by = pp.match(by_text) if by_text else None
                src = f"問合せ一覧の Excel への回答（{f.name}。{today} に取り込んだ）"
                answer(rid, text, on or today, by, by_text, src, where, rel)
            # 客先向けの一覧は内部の行を持たず、社内用（「内部回答」のシートだけ）は内部の行だけを持つ。持たない側は「Excel に無い行」に数えない
            both = "内部回答" in sheets and len(sheets) > 1
            expected = {i for i, x in inq_rows.items() if both or INQ.is_internal(x) == (sheets == ["内部回答"])}
            missing = sorted(expected - seen)
            if missing and len(missing) < len(expected):
                plan["notices"].append(f"{f.name}: 問合せ一覧にあるのに Excel に無い行が {len(missing)} 件（{missing[0]} ほか）。客先が消したか、古い一覧")
        else:
            lines = minutes_lines(f)
            m = parse_minutes(lines, pp)
            plan["files"].append({"file": rel, "kind": "minutes", "title": m["title"], "held_on": m["held_on"], "meeting": m["meeting"],
                                  "lines": len(lines)})
            if not m["held_on"]:
                plan["notices"].append(f"{f.name}: 開催日が読めない。取り込んだ日（{today}）にした（議事録に「日時: 2027-06-04」の行を書く）")
            if not m["meeting"]:
                plan["notices"].append(f"{f.name}: 会議体の一覧の会議に当たらない（題「{m['title']}」）。決定の記録の「決めた人」は題のまま")
            on = m["held_on"] or today
            meeting = m["meeting"] or m["title"]
            for it in m["items"]:
                text, sh, sp = speaker(it["text"], pp)
                where = f"{f.name} の {it['line']} 行目"
                k = it["kind"]
                inq = match_inquiry(text, inq_rows)
                if k in ("other", "answer") and inq and inq in inq_rows:
                    k = "answer"
                if k == "other":
                    plan["unsorted"].append({"file": rel, "line": it["line"], "text": it["text"]})
                    continue
                hit = taken["records"].get(("minutes/" + f.name, f"{it['line']} 行目", norm(it["text"])))
                if k != "answer" and already(where, KIND_JA[k], it["text"], hit):
                    continue
                if k == "decision" and already(where, "決定", text, taken["dec"].get(norm(text))):
                    continue
                if k == "homework":
                    hw = re.sub(r"[（(]\s*(担当|期限)[:：].*?[）)]\s*$", "", it["text"]).strip()
                    if already(where, "課題", hw, taken["issue"].get(norm(hw))):
                        continue
                if k == "requirement":
                    rq = f"会議（{meeting}・{on}）で「{text}」との要望が出ました。要件に足しますか？（範囲と費用に影響します）"
                    if already(where, "要望", text, taken["q"].get(norm(rq))):
                        continue
                rec_id = seq["IN"].next()
                rec = {"id": rec_id, "kind": KIND_JA[k], "sort": "内容", "text": it["text"],
                       "source": [{"file": "{done}/minutes/" + f.name, "loc": f"{it['line']} 行目"}]}
                to: list[str] = []
                if k == "answer":
                    body = answer_text(text)
                    src = f"議事録「{m['title']}」（{on}）の発言（{f.name} の {it['line']} 行目）"
                    ent = answer(inq, body, on, sh, sp, src, where, rel, hit or rec_id)
                    if inq:
                        to.append(inq)   # 行き先は問合せ（inquiry で指すと blocks とのそろえ〈B1〉の対象になる）
                    if ent is None or hit:   # 原本と同じ回答・入力の整理に残してある発言（回答は人が確かめるまで案に出し続ける）は記録を足さない
                        seq["IN"].n -= 1
                        if hit and ent is not None:
                            plan["taken"].append(f"{where}: 回答の発言は入力の整理に取り込み済み（{hit}）。回答の案だけ出し直した")
                        continue
                elif k == "requirement":
                    impacts, checked = ix.assess(text, [inq] if inq else [])
                    cid = candidate("抜け", rq,
                                    f"議事録の要望（{where}）", [e["id"] for e in impacts], where, rel, rec_id, "（要望）",
                                    "変更の管理の手続きで範囲に入れるかを決め、入れるなら機能要件・画面に足す")
                    to.append(cid)
                    plan["requirements"].append({"key": f"R-{len(plan['requirements']) + 1:02d}", "status": "ok", "text": text,
                                                 "candidate": cid, "from": {"file": rel, "where": where}, "impacts": impacts, "checked": checked})
                elif k == "decision":
                    impacts, checked = ix.assess(text, INQ_ID.findall(text))
                    did = seq["DC"].next()
                    row = {"id": did, "decision": text, "decided_on": on,
                           "decided_by": f"{meeting}（{on} の議事録" + (f"。{sp}" if sp else "") + "）",
                           "basis": [rec_id] + INQ_ID.findall(text), "affects": [e["id"] for e in impacts if "名指し" in " ".join(e["why"])],
                           "supersedes": []}
                    plan["decisions"].append({"key": did, "status": "ok", "row": row, "from": {"file": rel, "where": where},
                                              "impacts": impacts, "checked": checked, "docs": ix.docs_of.get(FILES["dec"], [])})
                    to.append(did)
                else:   # homework
                    raw_t = it["text"]
                    owner_m = re.search(r"担当[:：]\s*([^、,，)）]+)", raw_t)
                    due_m = re.search(r"期限[:：]\s*([^、,，)）]+)", raw_t)
                    body = re.sub(r"[（(]\s*(担当|期限)[:：].*?[）)]\s*$", "", raw_t).strip()
                    owner_t = owner_m.group(1).strip() if owner_m else sp
                    iid = seq["IS"].next()
                    lab = re.split(r"[（(、]", body)[0].strip()
                    row = {"id": iid, "kind": "課題", "text": body}
                    need_label = False
                    if len(body) > 40 and lab != body and len(lab) <= LABEL_MAX:
                        row["label"] = lab   # 図の短い名前（40 字を超える文。spec_check S1）。合わなければ人が plan.json で直す
                    elif len(body) > 40:
                        need_label = True    # 短い名前を作れない。案で知らせ、人が plan.json の row.label に書く
                    row |= {"due": iso(due_m.group(1)) if due_m else "TBD",
                           "owner": pp.match(owner_t) or owner_t or "TBD", "status": "未着手", "source": [rec_id]}
                    if INQ_ID.findall(text):
                        row["inquiry"] = INQ_ID.findall(text)
                    impacts, checked = ix.assess(text, INQ_ID.findall(text))
                    plan["issues"].append({"key": iid, "status": "ok", "row": row, "from": {"file": rel, "where": where},
                                           "impacts": impacts, "checked": checked, "docs": ix.docs_of.get(FILES["risk"], []),
                                           "need_label": need_label})
                    if need_label:
                        plan["notices"].append(f"{where}（{iid}）: 課題の文が {len(body)} 字で、短い名前（label。{LABEL_MAX} 字まで）を作れない。"
                                               "label を足す（plan.json の row.label に書いてから --apply。無いと図で切れ、spec_check S1 が出る）")
                    to.append(iid)
                if to:
                    rec["to"] = to
                plan["records"].append({"key": rec_id, "status": "ok", "row": rec, "from": {"file": rel, "where": where}})
    # 適用の時に確かめるもの（tools/import_base.py）: 書き先の項目の指紋と、置いたものの指紋
    plan["base"] = IB.item_base(root, FILES.values())
    for f in plan["files"]:
        f["sha"] = IB.digest(root / f["file"])
    return plan


# ---------------------------------------------------------------- 案を人が読む形に
def _ids(es: list[dict], n: int = 12) -> str:
    out = [f"{e['id']}「{e['name']}」" if e.get("name") else e["id"] for e in es[:n]]
    return "・".join(out) + (f" ほか {len(es) - n} 件" if len(es) > n else "")


def plan_md(plan: dict) -> str:
    c = counts(plan)
    L = ["# 取り込みの案（議事録・問合せの回答）", "",
         f"- 作った日: {plan['made']}",
         "- 置いたもの: " + "・".join(pathlib.PurePosixPath(f["file"]).name for f in plan["files"]),
         f"- 問合せの回答 {c['answers']} 件（そのまま書ける {c['answers_ok']} 件・人が確かめる {c['answers_confirm']} 件・当てられない {c['answers_unmatched']} 件）"
         f"・問合せの候補 {c['candidates']} 件・決定 {c['decisions']} 件・課題 {c['issues']} 件・入力の整理 {c['records']} 件"
         + (f"・取り込み済みで飛ばした {len(plan.get('taken') or [])} 件" if plan.get("taken") else ""),
         "- 原本の要件の項目は書き換えない。「影響の候補」は回答・発言とのつながり（根拠）を示せる項目だけで、見直すのは人・/doc-talk・担当のチーム",
         "- 書かない行は plan.json の status を skip に、当てられない回答は inq に INQ 番号を書いて `--apply --plan out/intake/plan.json`", ""]
    if plan["notices"]:
        L += ["## 知らせ（取り込まない・確かめる）", ""] + [f"- {n}" for n in plan["notices"]] + [""]
    L += ["## 問合せの回答", "", "| 案 | 状態 | 問合せ | 回答 | 回答日 | 回答者 | どこから | 確かめること |", "|---|---|---|---|---|---|---|---|"]
    for a in plan["answers"]:
        who = plan.get("people", {}).get(a["by"], a["by"]) if a.get("by") else a.get("by_text") or ""
        L.append(f"| {a['key']} | {a['status']} | {a['inq'] or '（未定）'} | {a['text']} | {a['answered_on']} | {who} | {a['from']['where']} | {a['note']} |")
    L.append("")
    for a in plan["answers"]:
        L += [f"### {a['key']} {a['inq'] or '（当てる問合せが未定）'} の回答で見直しが要りそうな項目", ""]
        if a["old"]["answer"]:
            L.append(f"- 前の回答: {a['old']['answer']}")
        L += impact_md(a)
    if plan["records"]:
        L += [f"入力の整理の行と作り直しで変わる文書: {'・'.join(ix_docs(plan, 'intake'))}（議事録の発言を残すため）", ""] if ix_docs(plan, "intake") else []
    if plan["candidates"]:
        L += ["## 問合せの候補（--apply で inquiries merge に流し、INQ を振る）", "", "| 候補 | 状態 | 種類 | 問い | 止まるもの | どこから |", "|---|---|---|---|---|---|"]
        L += [f"| {x['key']}{x.get('tag', '')} | {x['status']} | {x['row']['kind']} | {x['row']['question']} | {'・'.join(x['row'].get('blocks') or [])} | {x['from']['where']} |"
              for x in plan["candidates"]] + [""]
    for title, key, col in (("議事録の決まったこと（決定の記録に足す）", "decisions", "decision"), ("議事録の宿題・課題（課題管理簿に足す）", "issues", "text")):
        if plan[key]:
            L += [f"## {title}", ""]
            for x in plan[key]:
                r = x["row"]
                extra = f"（担当 {plan.get('people', {}).get(r.get('owner'), r.get('owner'))}・期限 {r.get('due')}）" if key == "issues" else f"（{r.get('decided_on')}・{r.get('decided_by')}）"
                L += [f"### {x['key']}（{x['status']}）{r[col]}{extra}", "", f"- どこから: {x['from']['where']}"]
                if x.get("need_label"):
                    L.append(f"- label を足す: 文が 40 字を超え、短い名前を作れなかった（plan.json の row.label に {LABEL_MAX} 字までで書く）")
                L += impact_md(x)
    if plan["requirements"]:
        L += ["## 議事録の要望（問合せの候補にした。要件の変更の案）", ""]
        for x in plan["requirements"]:
            L += [f"### {x['key']} {x['text']}", "", f"- どこから: {x['from']['where']}・候補: {x['candidate']}"] + impact_md(x)
    if plan["records"]:
        L += ["## 入力の整理に残す発言（RFP 対応表の「入力の整理」）", "", "| 行 | 種類 | 発言 | 行き先 |", "|---|---|---|---|"]
        L += [f"| {x['key']} | {x['row']['kind']} | {x['row']['text']} | {'・'.join(x['row'].get('to') or x['row'].get('inquiry') or [])} |" for x in plan["records"]] + [""]
    if plan["unsorted"]:
        L += ["## 分けなかった発言（議題・説明など。取り込まない）", ""] + [f"- {pathlib.PurePosixPath(u['file']).name} の {u['line']} 行目: {u['text']}" for u in plan["unsorted"]] + [""]
    if plan.get("taken"):
        tk = plan["taken"]
        L += [f"## 取り込み済みで飛ばした {len(tk)} 件（書かない）", "",
              "前に取り込んだ発言・行と、元のファイルと行と本文（空白を除く）が同じか、決定・課題・問合せの本文が同じもの。", ""]
        L += [f"- {x}" for x in tk] + [""]
    if plan["unchanged"]:
        u = plan["unchanged"]
        L += ["## 原本と同じだった回答（書かない）", "", f"- {len(u)} 件（{u[0]}" + (f" ほか {len(u) - 1} 件" if len(u) > 1 else "") + "。全件は plan.json）", ""]
    L += ["## PR の本文の材料", "", "- 取り込んだもの: " + "・".join(pathlib.PurePosixPath(f["file"]).name for f in plan["files"]),
          "- 回答を入れた問合せ: " + "・".join(a["inq"] for a in plan["answers"] if a["status"] == "ok" and a["inq"]),
          f"- 新しい問合せの候補 {c['candidates']} 件・決定 {c['decisions']} 件・課題 {c['issues']} 件",
          "- 案のまま残したもの: 影響の候補（上の各表）・人が確かめる回答・当てられない発言" + left_over(plan), ""]
    if plan.get("accepted"):
        L += ["## 指定で通した確かめ", ""] + [f"- {x}" for x in plan["accepted"]] + [""]
    return "\n".join(L)


def left_over(plan: dict) -> str:
    """取り込みの後に spec_check が出す、人が埋める残り（C1 回答済の問合せに反映先が無い・C2 決定の影響先が空）。"""
    c1 = [a["inq"] for a in plan["answers"] if a["status"] == "ok" and a.get("inq") and not a.get("reflected_to")]
    c2 = [x["key"] for x in plan["decisions"] if x["status"] == "ok" and not x["row"].get("affects")]
    out = ""
    if c1:
        out += f"・反映先（reflected_to）がまだ無い回答済の問合せ {'・'.join(c1)}（spec_check C1。反映した原本の ID を書く）"
    if c2:
        out += f"・影響先（affects）が空の決定 {'・'.join(c2)}（spec_check C2。決定が変える原本の ID を書く）"
    return out


def ix_docs(plan: dict, key: str) -> list[str]:
    return plan.get("docs_of", {}).get(key, [])


def shown_answer(root: pathlib.Path, people_doc: dict):
    """原本の回答を、問合せ一覧の Excel に出る形（人の ID → 呼び名・文の ID → 名前）にする関数。返ってきた Excel と比べるため。"""
    import people
    import render_forms
    render_forms.PEOPLE = people.People(items_of(people_doc))
    names = people.load_names(root)

    def f(v) -> str:
        try:
            return names.prose(render_forms.flat(v) or "")
        except Exception:   # noqa: BLE001  形が崩れていれば比べない（原本の文で比べる）
            return str(v.get("text") if isinstance(v, dict) else v or "")
    return f


def impact_md(x: dict) -> list[str]:
    L = []
    if x.get("impacts"):
        L += ["", "影響の候補（根拠あり。書き換えない。見直す）:", "", "| 項目 | 名前 | 原本 | なぜ影響があるか |", "|---|---|---|---|"]
        L += [f"| {e['id']} | {e['name']} | {e['file']} | {'。'.join(e['why'])} |" for e in x["impacts"]]
    else:
        L += ["", "影響の候補: なし（つながりを示せる項目が無い）"]
    if x.get("checked"):
        L += ["", f"確かめた（変えない）: {_ids(x['checked'])}（参照しているだけ・名前が出るだけ。理由は plan.json）"]
    if x.get("docs"):
        L += ["", f"作り直しで変わる文書: {'・'.join(x['docs'])}"]
    return L + [""]


def counts(plan: dict) -> dict:
    a = plan["answers"]
    return {"answers": len(a), "answers_ok": sum(x["status"] == "ok" for x in a), "answers_confirm": sum(x["status"] == "confirm" for x in a),
            "answers_unmatched": sum(x["status"] == "unmatched" for x in a),
            **{k: sum(x["status"] == "ok" for x in plan[k]) for k in ("candidates", "decisions", "issues", "records")}}


# ---------------------------------------------------------------- 原本に書く（値の範囲だけ。書いた後に読み直して確かめる）
PLAIN = re.compile(r"^[^\s\-?:,\[\]{}#&*!|>'\"%@`0-9][^:#,\[\]{}]*$")


def _q(v) -> str:
    if isinstance(v, str):
        if len(v) <= 12 and PLAIN.match(v) and " " not in v and yaml.safe_load(v) == v:
            return v   # 短い値（状態・種類など）は原本の他の行と同じく引用符なしで
        return json.dumps(v, ensure_ascii=False)
    if v is None:
        return "null"
    return yaml.safe_dump(v, allow_unicode=True, default_flow_style=True, width=1 << 30).strip().removesuffix("...").strip()   # 数は文書の終わりの印が付く


def emit(key, v, ind: str) -> list[str]:
    if isinstance(v, dict):
        out = [f"{ind}{key}:"]
        for k, x in v.items():
            out += emit(k, x, ind + "  ")
        return out
    if isinstance(v, list) and all(not isinstance(x, (dict, list)) for x in v):
        return [f"{ind}{key}: [" + ", ".join(_q(x) if isinstance(x, str) and (not ANY_ID.fullmatch(x) and not re.fullmatch(id_shapes.CANDIDATE, x)) else str(x) for x in v) + "]"]
    if isinstance(v, list):
        out = [f"{ind}{key}:"]
        for x in v:
            if isinstance(x, dict):
                ks = list(x.items())
                out.append(f"{ind}  - " + "{" + ", ".join(f"{k}: {_q(y)}" for k, y in ks) + "}")
            else:
                out.append(f"{ind}  - {_q(x)}")
        return out
    if isinstance(v, str) and (ANY_ID.fullmatch(v) or v in ("TBD",)):
        return [f"{ind}{key}: {v}"]
    return [f"{ind}{key}: {_q(v)}"]


def _last_line(node) -> int:
    """ノードの中身の最後の行（0 から）。"""
    if isinstance(node, yaml.ScalarNode) or getattr(node, "flow_style", False):
        e = node.end_mark
        return e.line - 1 if e.column == 0 and e.line > node.start_mark.line else e.line
    kids = node.value
    if not kids:
        return node.start_mark.line
    last = kids[-1][1] if isinstance(node, yaml.MappingNode) else kids[-1]
    return _last_line(last)


def _seq_node(text: str, key: str):
    root = yaml.compose(text, Loader=yaml.SafeLoader)
    for k, v in root.value:
        if k.value == key:
            return v
    raise KeyError(key)


def set_fields(text: str, key: str, row_id: str, fields: dict) -> str:
    """key の並びの id=row_id の行で、fields の項目を置き換えるか足す（他の行・項目の書き方は変えない）。"""
    for fk, fv in fields.items():
        seq = _seq_node(text, key)
        item = next((n for n in seq.value if isinstance(n, yaml.MappingNode)
                     and any(k.value == "id" and v.value == row_id for k, v in n.value if isinstance(v, yaml.ScalarNode))), None)
        if item is None or item.flow_style:
            raise ValueError(f"{row_id} の行が見つからないか、1 行の書き方（{{…}}）で書けない")
        lines = text.split("\n")
        col = item.value[0][0].start_mark.column
        new = emit(fk, fv, " " * col)
        hit = next(((k, v) for k, v in item.value if k.value == fk), None)
        if hit:
            s, e = hit[0].start_mark.line, _last_line(hit[1]) + 1
        else:
            s = e = _last_line(item) + 1
        lines[s:e] = new
        text = "\n".join(lines)
    return text


def append_rows(text: str, key: str, rows: list[dict]) -> str:
    seq = _seq_node(text, key)
    if not isinstance(seq, yaml.SequenceNode) or seq.flow_style or not seq.value:
        raise ValueError(f"{key} の並びの末に足せない（空か 1 行の書き方）")
    first = seq.value[0]
    col = first.start_mark.column   # 並びの行の中身の始まり（「- 」の後ろ）。1 行の書き方の行（{…}）でも同じ
    ind = " " * (col - 2)
    out = []
    for r in rows:
        body = []
        for k, v in r.items():
            body += emit(k, v, " " * col)
        body[0] = ind + "- " + body[0][col:]
        out += body
    lines = text.split("\n")
    at = _last_line(seq) + 1
    lines[at:at] = out
    return "\n".join(lines)


def write_checked(path: pathlib.Path, text: str, new: str, want) -> None:
    got = yaml.safe_load(new)
    if got != want:
        raise ValueError(f"{path.name}: 書いた後の YAML が、狙った項目以外も変わっている（書かなかった）")
    IB.swap(path, text, new)


def _drop(refs, dropped: set[str]):
    return [r for r in refs or [] if not (isinstance(r, str) and r in dropped)]


def check_base(root: pathlib.Path, plan: dict, accept: bool) -> list[str]:
    """書く前に全部を確かめる（途中まで書かない）。回答を入れる問合せが案の後に変わっていれば止める（accept は人の指定。
    返すのは記録に残す文）。置いたものが差し替わった・置き換える回答そのものが変わった・足す行の番号がもう使われているときは、
    指定があっても止める。"""
    ok = {k: [x for x in plan[k] if x["status"] == "ok"] for k in ("answers", "candidates", "decisions", "issues", "records")}
    ok["answers"] = [a for a in ok["answers"] if a.get("inq")]
    if not any(ok.values()):
        return []
    for f in plan["files"]:
        if f.get("sha") != IB.digest(root / f["file"]):
            raise ValueError(f"{f['file']} が案を作った後に置き直されたか、無くなった。案を作り直す（--plan を付けずに回す）")
    targets = [(FILES["inq"], f"items/{a['inq']}") for a in ok["answers"]]
    changed = {key for rel, key in targets if IB.differences(root, plan.get("base"), [(rel, key)])}
    rows = {str(r.get("id")): r for r in items_of(load(root, FILES["inq"]))} if ok["answers"] else {}
    for a in ok["answers"]:
        cur = (rows.get(a["inq"]) or {}).get("answer")
        now = cur.get("text") if isinstance(cur, dict) else cur
        old = a.get("old") or {}
        if old.get("inq") == a["inq"]:
            IB.same(now, old.get("answer"), f"{FILES['inq']} の {a['inq']} の回答")
        elif now and f"items/{a['inq']}" in changed:   # 人が当て直した回答は、案の時の値を持たない
            raise ValueError(f"{FILES['inq']} の {a['inq']} には回答がある。案を作った後に変わったので置き換えない（案を作り直す）")
    for key, f in (("decisions", "dec"), ("issues", "risk"), ("records", "intake")):
        used = {str(r.get("id")) for r in items_of(load(root, FILES[f]))} if ok[key] else set()
        for x in ok[key]:
            if str(x["row"].get("id")) in used:
                raise ValueError(f"{FILES[f]} の番号 {x['row'].get('id')} はもう使われている（案を作り直す）")
    return IB.require(root, plan.get("base"), targets, accept, "案を作った後")


def apply_plan(root: pathlib.Path, plan: dict, stamp: str, accept: bool = False) -> dict:
    """status が ok の行を原本に書く。返す: {原本: 書いた件数}。

    案（plan.json は人が手で直せる）の files は後で done/ に移すので、受け口の中でなければ ValueError（何も書かない）。
    書く前に check_base で確かめる。指定で通した理由は plan["accepted"]。"""
    for f in plan["files"]:
        if not DP.in_inbox(root, str(f["file"]), tuple(KINDS)):
            raise ValueError(f"案の files が受け口（{INCOMING}/ の {'・'.join(KINDS)}）の外を指す: {f['file']}"
                             "（案を作り直す: uv run python tools/intake.py）")
    if any(x["status"] == "ok" for x in plan["candidates"]):
        INQ.check_candidates(root)   # 最後の merge で止まると、ほかの原本だけが書かれて残る
    plan["accepted"] = check_base(root, plan, accept)
    done_dir = f"{INCOMING}/{DONE}/{stamp}"
    dropped = {x["key"] for k in ("candidates", "decisions", "issues", "records") for x in plan[k] if x["status"] != "ok"}
    wrote: dict[str, int] = {}
    # 問合せの回答
    ans = [a for a in plan["answers"] if a["status"] == "ok" and a.get("inq")]
    if ans:
        p = root / FILES["inq"]
        text = p.read_text(encoding="utf-8")
        want = yaml.safe_load(text)
        rows = {str(r.get("id")): r for r in items_of(want)}
        new = text
        for a in ans:
            if a["inq"] not in rows:
                raise ValueError(f"{a['inq']} は問合せ一覧に無い")
            val = {"source": a["source"], "text": a["text"], "answered_on": a["answered_on"]}
            if a.get("by") or a.get("by_text"):
                val["by"] = a.get("by") or a.get("by_text")
            fields = {"answer": val}
            if rows[a["inq"]].get("status") != "回答済":
                fields["status"] = "回答済"
            for k, v in fields.items():
                rows[a["inq"]][k] = v
            new = set_fields(new, "items", a["inq"], fields)
        write_checked(p, text, new, want)
        wrote[FILES["inq"]] = len(ans)
    # 足す行（決定・課題・入力の整理）
    for key, rel in (("decisions", FILES["dec"]), ("issues", FILES["risk"]), ("records", FILES["intake"])):
        rows = []
        for x in plan[key]:
            if x["status"] != "ok":
                continue
            r = json.loads(json.dumps(x["row"], ensure_ascii=False).replace("{done}", done_dir))
            for k in ("to", "basis", "source", "affects"):
                if k in r:
                    r[k] = _drop(r[k], dropped)
            rows.append(r)
        if not rows:
            continue
        p = root / rel
        text = p.read_text(encoding="utf-8")
        want = yaml.safe_load(text)
        want["items"] = (want.get("items") or []) + rows
        write_checked(p, text, append_rows(text, "items", rows), want)
        wrote[rel] = len(rows)
    # 問合せの候補 → merge
    cands = [x["row"] for x in plan["candidates"] if x["status"] == "ok"]
    if cands:
        p = root / CAND_FILE
        p.parent.mkdir(parents=True, exist_ok=True)
        head = "# 取込（tools/intake.py）が議事録・問合せの回答から作った問合せの候補。inquiries merge で INQ を振ると消える\n"
        p.write_text(head + yaml.safe_dump({"items": cands}, allow_unicode=True, sort_keys=False, width=1 << 30), encoding="utf-8")
        INQ.merge(root, False)
        wrote[FILES["inq"]] = wrote.get(FILES["inq"], 0) + len(cands)
    return wrote


# ---------------------------------------------------------------- 作り直しの前後を比べる
def hashes(d: pathlib.Path) -> dict[str, str]:
    out = {}
    if d.is_dir():
        for p in sorted(d.rglob("*")):
            rel = str(p.relative_to(d))
            folders, name = pathlib.PurePosixPath(rel).parts[:-1], p.name
            # _ のフォルダ（_incoming など）と _trace.html は生成物でない。_DOC-… は Pages に出さない文書なので比べる
            if p.is_file() and not any(x.startswith("_") for x in folders) and (not name.startswith("_") or name.startswith("_DOC-")):
                out[rel] = hashlib.sha256(p.read_bytes()).hexdigest()
    return out


DOC_OF = re.compile(r"(DOC-[A-Z]\d{2}(?:-[A-Z0-9]+)?)")


def compare(before: dict, after: dict, sources: dict[str, list[str]], written: set[str]) -> dict:
    """作り直しの前後で変わった生成物を、書いた原本を使う文書の変化（理由あり）と、それ以外（理由の無い変化）に分ける。"""
    changed = sorted(f for f in set(before) | set(after) if before.get(f) != after.get(f))
    docs_changed, reasoned, unreasoned, rest = set(), [], [], []
    for f in changed:
        m = DOC_OF.match(pathlib.PurePosixPath(f).name.removeprefix("_"))
        used = set(sources.get(m.group(1)) or []) & written if m else set()
        if used:
            docs_changed.add(m.group(1))
            reasoned.append({"file": f, "why": "原本 " + "・".join(sorted(used)) + " を使う"})
        elif m or f.startswith("assets/"):
            unreasoned.append(f)
        else:
            rest.append(f)
    for f in rest:   # 成果物一覧（index.html など）: 文書の版・日付が変わると変わる
        if docs_changed:
            reasoned.append({"file": f, "why": "成果物一覧（変わった文書の版・日付が載る）"})
        else:
            unreasoned.append(f)
    return {"changed": len(changed), "docs": sorted(docs_changed), "reasoned": reasoned, "unreasoned": unreasoned}


# ---------------------------------------------------------------- 入口
def incoming(root: pathlib.Path) -> list[pathlib.Path]:
    out = []
    for kind, sufs in KINDS.items():
        d = root / INCOMING / kind
        if d.is_dir():
            out += sorted(p for p in d.iterdir() if p.is_file() and p.suffix.lower() in sufs and not p.name.startswith(("~$", ".")))
    return out


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter,
                                 allow_abbrev=False)   # 省略形で権限の表をすり抜けさせない
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--apply", action="store_true", help="status が ok の行を原本に書き、作り直し、置いたものを done/ に移す")
    ap.add_argument("--plan", help="--apply で使う案（plan.json。人が status・inq を直したもの）")
    ap.add_argument("--no-render", action="store_true", help="--apply の後に作り直さない（テスト用）")
    ap.add_argument(IB.ACCEPT, action="store_true", help="案の後に原本が変わっていても、人が確かめたうえで書く")
    ap.add_argument("--keep", action="store_true", help="--apply の後に置いたものを done/ に移さない")
    ap.add_argument("--init", action="store_true", help="置き場所と説明の README を作る")
    ap.add_argument("--today", help="取り込んだ日（テスト用。既定は今日）")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root).resolve()
    if a.accept_changed_base and LA.refuse(root, IB.ACCEPT):
        return 1
    if a.init:
        for k in KINDS:
            (root / INCOMING / k).mkdir(parents=True, exist_ok=True)
        rd = root / INCOMING / "README.md"
        if not rd.exists() or "取り込むものの置き場所" not in rd.read_text(encoding="utf-8"):
            rd.write_text(README, encoding="utf-8")
        print(f"intake: 置き場所 {INCOMING}/minutes/・inquiries/ を作った")
        return 0
    today = a.today or dt.date.today().isoformat()
    if a.plan:
        plan = json.loads(pathlib.Path(a.plan).read_text(encoding="utf-8"))
        files = [root / f["file"] for f in plan["files"]]
    else:
        files = incoming(root)
        if not files:
            print(f"intake: 取り込むものが無い（{INCOMING}/minutes/ に議事録、{INCOMING}/inquiries/ に回答の入った問合せ一覧の Excel を置く）")
            return 0
        plan = build_plan(root, files, today)
    out = root / PLAN_DIR
    out.mkdir(parents=True, exist_ok=True)
    (out / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
    md = plan_md(plan)
    (out / "plan.md").write_text(md, encoding="utf-8")
    c = counts(plan)
    print(f"intake: 問合せの回答 {c['answers']} 件（書ける {c['answers_ok']}・確かめる {c['answers_confirm']}・当てられない {c['answers_unmatched']}）"
          f"・問合せの候補 {c['candidates']} 件・決定 {c['decisions']} 件・課題 {c['issues']} 件・入力の整理 {c['records']} 件・知らせ {len(plan['notices'])} 件"
          f"（案: {PLAN_DIR}/plan.md・plan.json）")
    if not a.apply:
        return 0
    import render
    stamp = dt.datetime.now().strftime("%Y%m%d-%H%M%S")
    out_dir = root / render.OUT
    pin = render.source_date(root)   # 前の生成物の日付。比べる作り直しはこの日付で作る（日付だけの差を数えないため）
    before = hashes(out_dir)
    try:
        wrote = apply_plan(root, plan, stamp, a.accept_changed_base)
    except IB.BaseChanged as e:
        print(f"intake: {e}")
        print("intake: 何も書かなかった。置いたものをそのままにして、--plan を付けずに回して案を作り直し、内容を見てから --apply する")
        print("intake: " + IB.ONLY_HUMAN)
        return 1
    except ValueError as e:
        print(f"intake: 書けない: {e}")
        return 1
    print("intake: 原本に書いた: " + "・".join(f"{k}（{v} 件）" for k, v in wrote.items()))
    if plan["accepted"]:
        md = plan_md(plan)
        (out / "plan.md").write_text(md, encoding="utf-8")
        print("\n".join(f"intake: {x}" for x in plan["accepted"]))
    res = None
    if not a.no_render:
        res = render.render(root, out_dir, today=pin, office_fit="off")
        cmp_ = compare(before, hashes(out_dir), res.get("sources") or {}, set(wrote))
        plan["rerender"] = cmp_
        print(f"intake: 作り直した。変わった生成物 {cmp_['changed']} 件（文書 {len(cmp_['docs'])}: {'・'.join(cmp_['docs'])}）・"
              f"理由の無い変化 {len(cmp_['unreasoned'])} 件" + (f"（{'・'.join(cmp_['unreasoned'][:5])}）" if cmp_["unreasoned"] else ""))
        md = plan_md(plan) + "\n## 作り直しの確かめ\n\n" + f"- 変わった生成物 {cmp_['changed']} 件・文書 {'・'.join(cmp_['docs'])}\n" + \
            "".join(f"- {r['file']}: {r['why']}\n" for r in cmp_["reasoned"]) + \
            f"- 理由の無い変化 {len(cmp_['unreasoned'])} 件（前の生成物が原本と合っていないと、ここに出る。先に render.py --check）\n" + \
            "".join(f"  - {u}\n" for u in cmp_["unreasoned"])
        now = render.source_date(root)
        if now != pin:   # 原本を変えたので、生成物の日付は今日になる（全部の文書の日付だけが変わる。中身は上で確かめた）
            render.render(root, out_dir, office_fit="off")
            md += f"- 比べた後に、日付を {now} にして作り直した（日付だけの差。中身は上のとおり）\n"
            print(f"intake: 日付を {now} にして作り直した（日付だけの差）")
    if not a.keep:
        dd = root / INCOMING / DONE / stamp
        for f in files:
            if f.exists() and DP.in_inbox(root, str(f), tuple(KINDS)):
                (dd / f.parent.name).mkdir(parents=True, exist_ok=True)
                shutil.move(str(f), str(dd / f.parent.name / f.name))
        dd.mkdir(parents=True, exist_ok=True)
        (dd / "plan.md").write_text(md, encoding="utf-8")
        (dd / "plan.json").write_text(json.dumps(plan, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        print(f"intake: 置いたものと案を {dd.relative_to(root)}/ に移した")
    return 1 if res and plan.get("rerender", {}).get("unreasoned") else 0


if __name__ == "__main__":
    sys.exit(main())
