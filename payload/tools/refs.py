"""refs — 根拠の ID（RFP-018・INQ-027・RQ-005 など）を、人が読む形（文書の名前と節・頁）にする。

オーナー指摘 2026-12-20「根拠の ID は文書名とページ数などで表現する」:
- RFP などの入力の文書: 「RFP §1.3」（入力の文書の短い名前 + 原本の source.loc の節）。同じ節の ID は 1 つにまとめる。
  入力の文書の名前は project.yaml の inputs（`{id, label, name, file}`）。無ければ RFP の頭の ID は「RFP」
- 案件の中の ID（要望・問合せ・決定・業務要件など）: その ID を定義している文書と章（原本の meta.renders_to）
  - PowerPoint: 同じスライドの文書の中に定義の行があれば「本書 p.23」（頁は作った後に埋める: `PAGE_TOKEN`）、
    無ければ「問合せ一覧 1 章」
  - HTML: 「問合せ一覧 1 章」を定義の行へのリンクにする（どの頁かは render.resolve_links が張り直す）
"""
from __future__ import annotations

import html
import pathlib
import re
import id_shapes

import source_yaml as yaml

import tailor
from inquiries import HIDDEN

ID_RE = id_shapes.PARTS_RE
SEC_RE = re.compile(r"(§\s*\d+(?:\.\d+)*)")
PAGE_OPEN, PAGE_CLOSE = "⟦", "⟧"   # スライドの頁の番号の入れ物（作った後に render_slides が番号にする）
PAGE_TOKEN = re.compile(PAGE_OPEN + r"([^" + PAGE_CLOSE + r"]+)" + PAGE_CLOSE)
REF_KEYS = ("source", "sources", "basis", "rfp", "evidence")   # 根拠の欄（表の列・文の後ろの札）
REF_LABELS = ("根拠",)   # 生成器が見出しを日本語にして渡す表（PJ の目標など）の根拠の列


def _walk(x, fn):
    if isinstance(x, dict):
        fn(x)
        for v in x.values():
            _walk(v, fn)
    elif isinstance(x, list):
        for v in x:
            _walk(v, fn)


class Refs:
    def __init__(self, root: pathlib.Path | str | None = None, catalog: dict | None = None, inputs: list | None = None):
        self.inputs: dict[str, dict] = {}       # ID の頭 → {label, name, file}
        self.loc: dict[str, tuple[str, str]] = {}   # 入力の項目の ID → (入力の頭, 節)
        self.home: dict[str, tuple[str, str]] = {}  # 案件の中の ID → (文書 ID, 章)
        self.doc_names: dict[str, str] = {}
        self.html_docs: set[str] = set()
        self.hidden: set[str] = set()           # 内部で答える問合せ（客先向けには番号を出さない）
        self.lists: set[str] = set()            # 章が 1 つだけの文書（問合せ一覧・用語集・決定の記録など。ID の定義の場所に優先する）
        for d in (catalog or {}).get("documents") or []:
            if isinstance(d, dict) and d.get("id"):
                self.doc_names[str(d["id"])] = short_doc_name(d)
                if "html" in (d.get("formats") or []) and d.get("status") != "廃止" and not tailor.excluded(d):
                    self.html_docs.add(str(d["id"]))
                    if len(d.get("parts") or []) == 1:
                        self.lists.add(str(d["id"]))
        for x in inputs or []:
            if isinstance(x, dict) and x.get("id"):
                self.inputs[str(x["id"])] = {"label": str(x.get("label") or x["id"]), "name": str(x.get("name") or ""),
                                             "file": str(x.get("file") or "")}
        if "RFP" not in self.inputs:
            self.inputs["RFP"] = {"label": "RFP", "name": "", "file": ""}
        if root is not None:
            self._index(pathlib.Path(root))

    def _index(self, root: pathlib.Path) -> None:
        for p in sorted((root / "docs").rglob("*.yaml")) if (root / "docs").is_dir() else []:
            if "templates" in p.parts:
                continue
            try:
                doc = yaml.safe_load(p.read_text(encoding="utf-8"))
            except (yaml.YAMLError, UnicodeDecodeError):
                continue
            if not isinstance(doc, dict):
                continue
            meta = doc.get("meta") if isinstance(doc.get("meta"), dict) else {}
            rt = [r for r in meta.get("renders_to") or [] if isinstance(r, dict) and r.get("doc")]
            # その ID の「定義の場所」: 原本だけを出す一覧の文書（問合せ一覧・用語集など）を先に、無ければ最初の文書
            homes = sorted(rt, key=lambda r: (0 if str(r["doc"]) in self.lists else 1 if str(r["doc"]) in self.html_docs else 2))

            def visit(x):
                i = x.get("id")
                if not isinstance(i, str) or not ID_RE.match(i):
                    return
                if i.startswith("INQ-") and x.get("answer_by") == "内部":
                    self.hidden.add(i)
                    return
                src = x.get("source")
                head = i.split("-")[0]
                if head in self.inputs and isinstance(src, dict) and src.get("loc"):
                    self.loc.setdefault(i, (head, str(src["loc"])))
                if homes:
                    self.home.setdefault(i, (str(homes[0]["doc"]), str(homes[0].get("part", ""))))
            _walk(doc.get("items") if "items" in doc else doc, visit)

    # ------------------------------------------------------------ 共通
    def section(self, rid: str) -> tuple[str, str] | None:
        """入力の文書の項目なら (短い名前, 節)。節は loc の「§1.3」の部分（無ければ loc の最初の語）。"""
        head = rid.split("-")[0]
        if head not in self.inputs:
            return None
        loc = self.loc.get(rid, ("", ""))[1]
        m = SEC_RE.search(loc)
        sec = m.group(1).replace(" ", "") if m else (loc.split()[0] if loc else "")
        return self.inputs[head]["label"], sec

    def in_list(self, rid: str) -> bool:
        """入力の文書の項目か、一覧の文書（決定の記録・問合せ一覧など）に定義がある ID か。番号だけの列でも名前と番号で出せるもの。"""
        return str(rid) in self.hidden or bool(self.section(rid)) or self.home.get(str(rid), ("",))[0] in self.lists

    def is_ref(self, rid: str) -> bool:
        return str(rid) in self.hidden or bool(ID_RE.match(str(rid))) and (str(rid).split("-")[0] in self.inputs or str(rid) in self.home)

    def place(self, rid: str) -> tuple[str, str]:
        """(文書の名前, 節・章・番号)。一覧の文書（決定の記録・問合せ一覧など章が 1 つの文書）は「No.27」（ID の番号）で示す。"""
        if rid in self.hidden:
            return HIDDEN, ""
        s = self.section(rid)
        if s:
            return s
        if rid in self.home:
            doc, part = self.home[rid]
            if doc in self.lists:
                return self.doc_names.get(doc, doc), f"No.{list_no(rid)}"
            return self.doc_names.get(doc, doc), (f"{_part(part)} 章" if part else "")
        return rid, ""

    def groups(self, ids) -> list[tuple[str, list[str], list[str]]]:
        """[(見出し, [節や頁], [元の ID])]。同じ文書の同じ節は 1 つにまとめる（並びは最初に出た順）。"""
        out: dict[str, tuple[list[str], list[str]]] = {}
        for rid in _ids(ids):
            key, sec = self.place(rid)
            secs, raw = out.setdefault(key, ([], []))
            if sec and sec not in secs:
                secs.append(sec)
            raw.append(rid)
        return [(k, v[0], v[1]) for k, v in out.items()]

    # ------------------------------------------------------------ PowerPoint
    def slide_text(self, ids, in_deck=None) -> str:
        """スライドの文字。in_deck: このスライドの文書に定義の行がある ID の集合（あれば「本書 p.⟦ID⟧」。頁は後で埋める）。"""
        parts = []
        local = [r for r in _ids(ids) if in_deck and r in in_deck and not self.section(r)]
        if local:
            parts.append("本書 " + "・".join(f"p.{PAGE_OPEN}{token_id(r)}{PAGE_CLOSE}" for r in local))
        rest = [r for r in _ids(ids) if r not in local]
        for key, secs, _ in self.groups(rest):
            if key == HIDDEN:   # 内部の問合せは出さない
                continue
            parts.append(f"{key} {'・'.join(secs)}".strip())
        return "・".join(parts) or ("—" if _ids(ids) else "")

    # ------------------------------------------------------------ HTML
    def html(self, ids, esc=html.escape) -> str:
        """HTML の文字。節・章を定義の行へのリンクに（#id-{ID}。どの頁かは resolve_links が張り直す）。"""
        out = []
        for key, secs, raw in self.groups(ids):
            if key == HIDDEN:   # 内部の問合せは出さない
                continue
            first = {}
            for rid in raw:
                first.setdefault(self.place(rid)[1], rid)
            title = self.inputs.get(raw[0].split("-")[0], {}).get("name") if self.section(raw[0]) else ""
            links = [f'<a class="ref" href="#id-{esc(first[s])}" title="{esc("・".join(r for r in raw))}">{esc(s)}</a>'
                     for s in secs] or [f'<a class="ref" href="#id-{esc(raw[0])}" title="{esc("・".join(raw))}">{esc(key)}</a>']
            head = f'<span title="{esc(title)}">{esc(key)}</span> ' if secs else ""
            out.append(f'<span class="refgrp">{head}{"・".join(links)}</span>')
        return "、".join(out) or ("—" if _ids(ids) else "")


def token_id(rid: str) -> str:
    """頁の入れ物の中の ID（文の ID を言い換える仕上げ（people.prose）に消されないよう「-」を「_」に）。"""
    return str(rid).replace("-", "_")


def untoken_id(t: str) -> str:
    return str(t).replace("_", "-")


def _ids(v) -> list[str]:
    if v is None:
        return []
    if isinstance(v, str):
        v = [x.strip() for x in re.split(r"[,、・\s]+", v) if x.strip()]
    if isinstance(v, dict):
        v = [v.get("id")] if v.get("id") else []
    return list(dict.fromkeys(str(x) for x in v if isinstance(x, str) and ID_RE.match(x.strip())))


def list_no(rid: str) -> str:
    """一覧の文書の番号: ID の番号の部分（DC-001 → 1、INQ-027 → 27、Q-04 → 4。数字だけでなければそのまま）。"""
    m = ID_RE.match(str(rid))
    num = m.group("num") if m else str(rid)
    return str(int(num)) if num.isdigit() else num


def _part(p: str) -> str:
    return str(p).replace(".", "-")


def short_doc_name(d: dict) -> str:
    """根拠に出す文書の名前（括弧書きを外す）。"""
    return re.sub(r"（.*?）|\(.*?\)", "", str(d.get("name", d.get("id", "")))).strip()


def load_inputs(root: pathlib.Path | str | None) -> list[dict]:
    """project.yaml の inputs（案件の入力の文書）。"""
    if root is None:
        return []
    p = pathlib.Path(root) / "project.yaml"
    if not p.exists():
        return []
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError:
        return []
    v = d.get("inputs") if isinstance(d, dict) else None
    return [x for x in v or [] if isinstance(x, dict)]
