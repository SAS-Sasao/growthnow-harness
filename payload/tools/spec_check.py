#!/usr/bin/env python3
"""spec_check — 要件・設計・仕様の検査（AI を使わないプログラム）。

見るもの（cc-sier インプリメント設計「エージェントチームとハーネス」の節）:
  R  要件のつながり（§4.5 RFP の行き先・§4.8 業務要件 ⇔ システム要件）
  A  問合せの候補（§4.6 設計に要る項目の欠け・曖昧な言葉）
  T  用語（§4.7）
  D  設計書のつながり（§5.4）
  G  Gherkin（構文・タグ・要件ごとのシナリオ）
  U  単体テスト仕様の網羅（§5.7）と、テストとの対応
  M  原本の YAML の置き場所と meta（どの文書の元か。docs/documents.yaml）
  C  決定の記録（docs/00-project/decisions.yaml）
  B  問合せ・未決と、それを指す行の対応が両方向でそろっているか（tools/inquiries.py link でそろう）
  X  様式（templates/public/・docs/templates/）と対応表（documents.yaml・docs/templates/templates.yaml）の食い違い

使い方:
  python tools/spec_check.py                 # 在るものだけ検査する
  python tools/spec_check.py --release req   # 要件のタグ（req/vN）を打てるか
  python tools/spec_check.py --release spec  # 設計のタグ（spec/vN）を打てるか
  python tools/spec_check.py --json          # hooks 用
終了コード: エラーが 1 件でもあれば 1。
"""
from __future__ import annotations

import argparse
import json
import pathlib
import re
import sys

import yaml

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import render_forms  # noqa: E402

ID_RE = re.compile(
    r"\b(RFP-\d{3}|IN-\d{3}|RQ-\d{3}|TM-\d{3}|SH-\d{2}|Q-\d{2}|INQ-\d{3}|BR-\d{3}|BP-\d{2}|"
    r"FN-\d{3}|NF-\d{2}|AR-\d{2}|IS-\d{2}|RK-\d{2}|ES-\d{2}|BT-\d{2}|SC-\d{3}|RP-\d{2}|"
    r"IF-\d{2}|ADR-\d{3}|MD-\d{2}|EN-\d{3}|API-\d{3}|RL-\d{2}|UT-\d{3}|DC-\d{3}|TS-\d{2})\b"
)
# 外部キーとして ID を持つ項目の名前
REF_KEYS = {
    "to", "source", "requests", "target_roles", "process", "context", "blocks", "reflected_to",
    "br", "fn", "screens", "apis", "batches", "rules", "module", "terms", "nf", "next",
    "inquiry", "question", "depends_on", "x-fn", "decided_by", "affects", "basis", "supersedes",
}
# 用語・曖昧な言葉を見る本文の項目（RFP の写し・要望の原文・問合せは対象外。§4.7）
TEXT_KEYS = {
    "title", "purpose", "problem", "change", "description", "requirement", "name", "rules",
    "inputs", "outputs", "input", "output", "process", "exceptions", "then", "when", "continuity",
    "as_is", "to_be",
}
SKIP_TEXT_FILES = {"rfp-items.yaml", "requests.yaml", "intake.yaml", "inquiries.yaml", "glossary.yaml"}
ALWAYS_EXISTS = {"BR-000"}
REQ_DIR = "docs/01-requirements"
DESIGN_DIR = "docs/02-design"
DECISIONS = "docs/00-project/decisions.yaml"
CATALOG = "docs/documents.yaml"
CANDIDATES = "docs/01-requirements/shared/candidates/"
QUOTE_RE = re.compile(r"「[^「」]*」")
# 設計の側で、要件の ID を引き継いで広げるファイル（新しい ID だけを定義として数える）
EXTENDS = {"functions.yaml", "tech-stack.yaml", "architecture.yaml"}
DONE_INQ = {"回答済み", "反映済み", "仮置き"}


class Report:
    def __init__(self) -> None:
        self.items: list[dict] = []

    def add(self, level: str, code: str, where: str, msg: str) -> None:
        self.items.append({"level": level, "code": code, "where": where, "msg": msg})

    def err(self, code, where, msg):
        self.add("error", code, where, msg)

    def warn(self, code, where, msg):
        self.add("warn", code, where, msg)

    @property
    def errors(self):
        return [i for i in self.items if i["level"] == "error"]

    @property
    def warnings(self):
        return [i for i in self.items if i["level"] == "warn"]


def load_yaml(path: pathlib.Path, rep: Report):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:  # 壊れた YAML はそれ自体がエラー
        rep.err("Y1", str(path), f"YAML を読めない: {str(e).splitlines()[0]}")
        return {}


def items_of(doc) -> list[dict]:
    if isinstance(doc, dict):
        return [i for i in (doc.get("items") or []) if isinstance(i, dict)]
    return []


def walk(obj, key=None):
    """(キー, 値) を再帰でたどる。値は文字列だけ返す。"""
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield from walk(v, k)
    elif isinstance(obj, list):
        for v in obj:
            yield from walk(v, key)
    elif isinstance(obj, str):
        yield key, obj


def as_list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def empty(v) -> bool:
    return v is None or v == "" or v == [] or (isinstance(v, str) and v.strip().upper() == "TBD")


class Repo:
    def __init__(self, root: pathlib.Path, rep: Report):
        self.root = root
        self.rep = rep
        proj = load_yaml(root / "project.yaml", rep) if (root / "project.yaml").exists() else {}
        self.project = proj.get("project", {}) if isinstance(proj, dict) else {}
        self.checks = proj.get("checks", {}) if isinstance(proj, dict) else {}
        self.biz = self.project.get("business", "main")
        self.req: dict[str, dict] = {}
        self.design: dict[str, dict] = {}
        self.entities: dict[str, dict] = {}
        self.rules: dict[str, dict] = {}
        self.screens: dict[str, dict] = {}
        self.openapi: dict = {}
        self.units: list[tuple[str, dict]] = []
        self.features: list[pathlib.Path] = []
        sd = root / "specs/design" / self.biz
        if (root / CATALOG).exists():
            load_yaml(root / CATALOG, rep)   # 読めないときは構文エラーとして出す
        self.catalog, _ = render_forms.load_catalog(root)   # 案件の様式（docs/templates/templates.yaml）を重ねる
        if not (root / CATALOG).exists() and not self.catalog.get("documents"):
            self.catalog = {}
        self.path: dict[tuple[str, str], str] = {}   # (req|design, ファイル名) → 相対パス
        self.req = self._load(REQ_DIR, "req")
        self.design = self._load(DESIGN_DIR, "design")
        self.decisions = load_yaml(root / DECISIONS, rep) if (root / DECISIONS).exists() else {}
        for p in sorted((sd / "entities").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.entities[d["id"]] = d | {"_file": str(p.relative_to(root))}
        for p in sorted((sd / "rules").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.rules[d["id"]] = d | {"_file": str(p.relative_to(root))}
        for p in sorted((sd / "screens").glob("*.yaml")):
            d = load_yaml(p, rep)
            if d.get("id"):
                self.screens[d["id"]] = d | {"_file": str(p.relative_to(root))}
        if (sd / "openapi.yaml").exists():
            self.openapi = load_yaml(sd / "openapi.yaml", rep)
        for p in sorted((root / "specs/unit").rglob("*.yaml")):
            for it in items_of(load_yaml(p, rep)):
                self.units.append((str(p.relative_to(root)), it))
        self.features = sorted((root / "specs/features").rglob("*.feature"))

        # ID の登録簿（定義する場所は 1 つ。functions.yaml と詳細の画面は既存の ID を広げるだけ）
        self.ids: dict[str, str] = {}
        defs = [(self.rp(n), d, False) for n, d in self.req.items()]
        defs += [(self.dp(n), d, n in EXTENDS) for n, d in self.design.items()]
        defs += [(DECISIONS, self.decisions, False)] if self.decisions else []
        for where, doc, extends in defs:
            for it in items_of(doc) + ([i for i in doc.get("processes", []) if isinstance(i, dict)] if isinstance(doc, dict) else []):
                if extends and it.get("id") in self.ids:
                    continue
                self.define(it.get("id"), where)
        for eid, e in self.entities.items():
            self.define(eid, e["_file"])
        for rid, r in self.rules.items():
            self.define(rid, r["_file"])
        for api_id, _op in self.api_ops():
            self.define(api_id, "openapi.yaml")
        for where, ut in self.units:
            self.define(ut.get("id"), where)

    def _load(self, base: str, area: str) -> dict[str, dict]:
        out: dict[str, dict] = {}
        for p in sorted((self.root / base).rglob("*.yaml")):
            rel = str(p.relative_to(self.root))
            if CANDIDATES in rel:
                continue   # 採番前の問合せの候補（tools/inquiries.py merge が取り込む）
            if p.name in out:
                self.rep.err("Y2", rel, f"同じ名前のファイルが 2 つある（{self.path[(area, p.name)]}）")
                continue
            out[p.name] = load_yaml(p, self.rep)
            self.path[(area, p.name)] = rel
        return out

    def expected_dir(self, base: str, name: str) -> str | None:
        for sub, names in ((self.catalog.get("layout") or {}).get(base) or {}).items():
            if name in (names or []):
                return base if sub == "." else f"{base}/{sub}"
        return None

    def rp(self, name: str) -> str:
        """要件のファイルの相対パス（無ければ目録の置き場所）。"""
        return self.path.get(("req", name)) or f"{self.expected_dir(REQ_DIR, name) or REQ_DIR}/{name}"

    def dp(self, name: str) -> str:
        return self.path.get(("design", name)) or f"{self.expected_dir(DESIGN_DIR, name) or DESIGN_DIR}/{name}"

    def define(self, i, where):
        if not i:
            return
        if i in self.ids and self.ids[i] != where:
            self.rep.err("Y2", where, f"{i} が 2 か所で定義されている（{self.ids[i]}）")
        self.ids[i] = where

    def api_ops(self):
        for path, ops in (self.openapi.get("paths") or {}).items():
            for method, op in (ops or {}).items():
                if isinstance(op, dict) and op.get("x-id"):
                    yield op["x-id"], op | {"_path": f"{method.upper()} {path}"}

    def exists(self, i: str) -> bool:
        return i in self.ids or i in ALWAYS_EXISTS

    def r(self, name):
        return self.req.get(name, {})

    def d(self, name):
        return self.design.get(name, {})


# ---------------------------------------------------------------- 検査
def check_refs(repo: Repo, rep: Report):
    """どの文書でも、外部キーの ID が実在するか。"""
    sources = [(repo.rp(n), d) for n, d in repo.req.items()]
    sources += [(repo.dp(n), d) for n, d in repo.design.items()]
    sources += [(DECISIONS, repo.decisions)] if repo.decisions else []
    sources += [(e["_file"], e) for e in list(repo.entities.values()) + list(repo.rules.values()) + list(repo.screens.values())]
    sources += [(w, u) for w, u in repo.units]
    for where, doc in sources:
        for key, val in walk(doc):
            if key not in REF_KEYS:
                continue
            for i in ID_RE.findall(val):
                if not repo.exists(i):
                    rep.err("Y3", where, f"{key} の {i} が見つからない")


def check_requirements(repo: Repo, rep: Report):
    # R1 RFP の全項目に行き先がある（§4.5）
    for it in items_of(repo.r("rfp-items.yaml")):
        route = it.get("route") or {}
        if not as_list(route.get("to")) and not route.get("out_of_scope"):
            rep.err("R1", repo.rp("rfp-items.yaml"), f"{it.get('id')} に行き先（要望・問合せ・対象外と理由）が無い")
    # R2 要件にした要望は、どれかの業務要件につながる（§4.8）
    brs = items_of(repo.r("business-requirements.yaml"))
    linked_rq = {i for br in brs for i in as_list(br.get("requests"))}
    for it in items_of(repo.r("requests.yaml")):
        if it.get("handling") == "要件にした" and it.get("id") not in linked_rq and brs:
            rep.err("R2", repo.rp("requests.yaml"), f"{it['id']} は「要件にした」が、どの業務要件にもつながっていない")
        if it.get("handling") in ("対象外", "未決") and empty(it.get("reason")):
            rep.warn("R2", repo.rp("requests.yaml"), f"{it.get('id')} は{it.get('handling')}だが理由が無い")
    # R3 業務要件 → 誰の業務か
    sh = {i.get("id") for i in items_of(repo.r("stakeholders.yaml"))}
    for br in brs:
        roles = as_list(br.get("target_roles"))
        if not roles:
            rep.err("R3", repo.rp("business-requirements.yaml"), f"{br.get('id')} に改善の対象（target_roles）が無い")
        for r in roles:
            if r not in sh:
                rep.err("R3", repo.rp("business-requirements.yaml"), f"{br.get('id')} の対象 {r} がステークホルダー一覧に無い")
    # R4 業務要件 → システム要件 / R5 システム要件 → 業務要件
    fns = items_of(repo.r("functional-requirements.yaml"))
    nfs = items_of(repo.r("nonfunctional-requirements.yaml"))
    sys_refs = {b for x in fns + nfs for b in as_list(x.get("br"))}
    if fns or nfs:
        for br in brs:
            by_sys = any(isinstance(s, dict) and s.get("by") == "システム" for s in as_list(br.get("system_scope")))
            if by_sys and br.get("id") not in sys_refs:
                rep.err("R4", repo.rp("business-requirements.yaml"), f"{br.get('id')} はシステムでやる業務があるが、どの機能要件・非機能要件にもつながっていない")
    for x in fns:
        if not as_list(x.get("br")):
            rep.err("R5", repo.rp("functional-requirements.yaml"), f"{x.get('id')} に根拠の業務要件（br）が無い")
    for x in nfs:
        if not as_list(x.get("br")):
            rep.err("R5", repo.rp("nonfunctional-requirements.yaml"), f"{x.get('id')} に根拠（業務要件・BR-000・RFP）が無い")


def check_inquiry_candidates(repo: Repo, rep: Report):
    need = ["inputs", "outputs", "rules", "volume", "roles", "exceptions"]
    for x in items_of(repo.r("functional-requirements.yaml")):
        if x.get("kind", "機能") != "機能":
            continue
        miss = [k for k in need if empty(x.get(k))]
        if miss and not x.get("inquiry"):
            rep.warn("A1", repo.rp("functional-requirements.yaml"), f"{x.get('id')} に設計に要る項目が無い: {', '.join(miss)}（問合せの候補）")
    for x in items_of(repo.r("nonfunctional-requirements.yaml")):
        miss = [k for k in ("target", "measure") if empty(x.get(k))]
        if miss and not x.get("inquiry"):
            rep.warn("A1", repo.rp("nonfunctional-requirements.yaml"), f"{x.get('id')} に目標値か測り方が無い（問合せの候補）")
    words = repo.checks.get("ambiguous_words") or []
    for name, doc in repo.req.items():
        if name in SKIP_TEXT_FILES:
            continue
        for key, val in walk(doc):
            if key in TEXT_KEYS:
                bare = QUOTE_RE.sub("", val)   # 「」で囲んだ写しは対象外
                for word in words:
                    if word in bare:
                        rep.warn("A2", repo.rp(name), f"曖昧な言葉「{word}」: {val[:40]}（問合せの候補）")


def term_index(repo: Repo):
    g = items_of(repo.r("glossary.yaml"))
    bad: dict[str, str] = {}
    for t in g:
        for alt in as_list(t.get("avoid")) + as_list(t.get("customer_terms")):
            if alt:
                bad[alt] = t.get("term", "")
    return g, bad


def check_terms(repo: Repo, rep: Report, release: str | None):
    g, bad = term_index(repo)
    if not g:
        return
    terms_all = sorted({t.get("term") for t in g if t.get("term")}, key=len, reverse=True)
    level = repo.checks.get("glossary", "warn")
    add = rep.err if level == "error" else rep.warn
    texts: list[tuple[str, str, str]] = []
    for name, doc in repo.req.items():
        if name not in SKIP_TEXT_FILES:
            texts += [(repo.rp(name), k, v) for k, v in walk(doc)]
    for name, doc in repo.design.items():
        texts += [(repo.dp(name), k, v) for k, v in walk(doc)]
    for e in list(repo.entities.values()) + list(repo.rules.values()):
        texts += [(e["_file"], k, v) for k, v in walk(e)]
    for f in repo.features:
        for line in f.read_text(encoding="utf-8").splitlines():
            if line.strip() and not line.strip().startswith(("#", "@")):
                texts.append((str(f.relative_to(repo.root)), "gherkin", line))
    for where, key, val in texts:
        if key not in TEXT_KEYS and key != "gherkin":
            continue
        bare = QUOTE_RE.sub("", val)
        for alt, term in bad.items():
            if term in bare:
                continue
            text = bare
            for longer in terms_all:
                if alt in longer and longer != alt:
                    text = text.replace(longer, "")   # 避ける語を含む別の用語（例: 取引先コード）は外す
            hit = re.search(rf"(?<![A-Za-z0-9]){re.escape(alt)}(?![A-Za-z0-9])", text) if alt.isascii() else (alt in text)
            if hit:
                add("T1", where, f"「{alt}」は用語集で「{term}」に寄せる言い方: {val.strip()[:40]}")
    # T2 候補のままの用語を使っている（要件のタグを止める）
    cand = {t.get("id") for t in g if t.get("status") != "確定"}
    used = set()
    for name, doc in repo.req.items():
        for key, val in walk(doc):
            if key == "terms":
                used |= set(ID_RE.findall(val))
    hits = sorted(used & cand)
    if release == "req":
        for tid in hits:
            rep.err("T2", repo.rp("glossary.yaml"), f"{tid} は候補のまま要件で使われている（確定は人）")
    elif hits:
        more = "…" if len(hits) > 8 else ""
        rep.warn("T2", repo.rp("glossary.yaml"), f"候補のまま要件で使われている用語が {len(hits)} 件（{', '.join(hits[:8])}{more}）。要件のタグの前に人が確定する")
    # T3 用語の「対応するもの」とエンティティ名
    if repo.entities:
        names = {e.get("name") for e in repo.entities.values()}
        for t in g:
            ent = (t.get("maps_to") or {}).get("entity")
            if ent and ent not in names:
                add("T3", repo.rp("glossary.yaml"), f"{t.get('id')} の対応するエンティティ「{ent}」が設計に無い")


def check_release_req(repo: Repo, rep: Report):
    for it in items_of(repo.r("inquiries.yaml")):
        if it.get("stage") == "要件" and it.get("status") not in DONE_INQ:
            rep.err("R6", repo.rp("inquiries.yaml"), f"{it.get('id')}（止まるもの: 要件）が未回答（{it.get('status')}）。回答か仮置きにするまで要件のタグを打たない")
    for need in ("requests.yaml", "business-requirements.yaml", "functional-requirements.yaml", "nonfunctional-requirements.yaml", "stakeholders.yaml"):
        if need not in repo.req:
            rep.err("R7", "docs/01-requirements/", f"{need} が無い")


def check_release_spec_inquiries(repo: Repo, rep: Report):
    for it in items_of(repo.r("inquiries.yaml")):
        if it.get("stage") == "設計" and it.get("status") not in DONE_INQ:
            rep.err("R6", repo.rp("inquiries.yaml"), f"{it.get('id')}（止まるもの: 設計）が未回答（{it.get('status')}）。回答か仮置きにするまで設計のタグを打たない")


def inquiry_links(repo: Repo):
    """問合せ・未決（INQ・Q）と、それを指す行の対応。tools/inquiries.py link も使う。

    返すもの:
      rows:    行の ID → (ファイル, その行が inquiry・question で指す INQ・Q の集合)
      targets: INQ・Q の ID → (ファイル, blocks の集合)
    """
    rows: dict[str, tuple[str, set]] = {}
    targets: dict[str, tuple[str, set]] = {}
    docs = [(repo.rp(n), n, d) for n, d in repo.req.items()] + [(repo.dp(n), n, d) for n, d in repo.design.items()]
    for where, name, doc in docs:
        own = name in ("inquiries.yaml", "scope.yaml")   # この 2 つの question は問いの本文
        for it in items_of(doc) + ([i for i in doc.get("processes", []) if isinstance(i, dict)] if isinstance(doc, dict) else []):
            iid = it.get("id")
            if not iid:
                continue
            if own and re.match(r"(INQ-\d{3}|Q-\d{2})$", str(iid)):
                targets[iid] = (where, set(ID_RE.findall(" ".join(map(str, as_list(it.get("blocks")))))))
            refs = set()
            for key, val in walk({k: v for k, v in it.items() if not (own and k == "question")}):
                if key in ("inquiry", "question"):
                    refs |= {x for x in ID_RE.findall(val) if re.match(r"(INQ-\d{3}|Q-\d{2})$", x)}
            if refs and iid not in rows:
                rows[iid] = (where, refs)
            elif refs:
                rows[iid] = (rows[iid][0], rows[iid][1] | refs)
    return rows, targets


def check_backrefs(repo: Repo, rep: Report):
    """B1 問合せ・未決の blocks と、行の inquiry・question が両方向でそろっているか。"""
    rows, targets = inquiry_links(repo)
    for tid, (where, blocks) in targets.items():
        for b in sorted(blocks):
            if b in repo.ids and tid not in rows.get(b, ("", set()))[1]:
                rep.warn("B1", where, f"{tid} の blocks に {b} があるが、{b} の inquiry・question が {tid} を指していない（tools/inquiries.py link でそろう）")
    for rid, (where, refs) in rows.items():
        for t in sorted(refs):
            if t in targets and rid not in targets[t][1]:
                rep.warn("B1", where, f"{rid} が {t} を指しているが、{t} の blocks に {rid} が無い（tools/inquiries.py link でそろう）")


def check_design(repo: Repo, rep: Report):
    fn_d = items_of(repo.d("functions.yaml"))
    if not (fn_d or repo.entities):
        return
    req_fn = {x.get("id"): x for x in items_of(repo.r("functional-requirements.yaml"))}
    seen = set()
    for f in fn_d:
        seen.add(f.get("id"))
        if f.get("id") not in req_fn:
            rep.err("D1", repo.dp("functions.yaml"), f"{f.get('id')} が機能要件に無い（機能 ID は要件から引き継ぐ）")
        if not (as_list(f.get("screens")) or as_list(f.get("apis")) or as_list(f.get("batches"))):
            rep.err("D1", repo.dp("functions.yaml"), f"{f.get('id')} に画面・API・バッチのどれもつながっていない")
    for i, x in req_fn.items():
        if x.get("kind", "機能") in ("機能", "画面") and i not in seen and fn_d:
            rep.warn("D1", repo.dp("functions.yaml"), f"機能要件 {i} が機能一覧に無い")
    # D2 CRUD
    names = {e.get("name"): e for e in repo.entities.values()}
    creators = set()
    for c in items_of(repo.d("crud.yaml")):
        if c.get("entity") not in names:
            rep.err("D2", repo.dp("crud.yaml"), f"{c.get('fn')} が使うエンティティ「{c.get('entity')}」が無い")
        if "C" in str(c.get("ops", "")):
            creators.add(c.get("entity"))
    if repo.d("crud.yaml"):
        for n in names:
            if n not in creators:
                rep.warn("D2", repo.dp("crud.yaml"), f"エンティティ「{n}」を作る（C）機能が無い")
    # D3 画面・IF の項目の行き先
    def attr_ok(ref: str) -> bool:
        if "." not in ref:
            return False
        en, at = ref.split(".", 1)
        e = names.get(en)
        return bool(e) and any(a.get("name") == at for a in e.get("attributes", []))
    for sid, s in repo.screens.items():
        if sid not in repo.ids:
            rep.err("D3", s["_file"], f"{sid} が画面一覧に無い")
        for fld in s.get("fields", []):
            if fld.get("maps_to") and not attr_ok(fld["maps_to"]):
                rep.warn("D3", s["_file"], f"項目「{fld.get('name')}」の行き先 {fld['maps_to']} がエンティティの属性に無い")
    for itf in items_of(repo.d("interfaces.yaml")):
        for fld in itf.get("fields", []):
            if fld.get("to") and not attr_ok(fld["to"]):
                rep.warn("D3", repo.dp("interfaces.yaml"), f"{itf.get('id')} の項目「{fld.get('name')}」の行き先 {fld['to']} が無い")


def parse_features(repo: Repo, rep: Report):
    """シナリオごとのタグを返す。gherkin-official があれば構文も検査する。"""
    out = []
    try:
        from gherkin.parser import Parser
        from gherkin.token_scanner import TokenScanner
    except ImportError:
        Parser = None
    for f in repo.features:
        rel = str(f.relative_to(repo.root))
        text = f.read_text(encoding="utf-8")
        if not text.lstrip().startswith("# language: ja"):
            rep.err("G1", rel, "先頭に `# language: ja` が無い")
        if Parser:
            try:
                doc = Parser().parse(TokenScanner(text))
            except Exception as e:  # 構文エラー
                rep.err("G1", rel, "Gherkin の構文: " + " / ".join(l.strip() for l in str(e).splitlines() if l.strip())[:300])
                continue
            feat = doc.get("feature") or {}
            ftags = [t["name"] for t in feat.get("tags", [])]
            for ch in feat.get("children", []):
                blocks = [ch["rule"]] if "rule" in ch else [ch]
                for b in blocks:
                    sc = b.get("scenario")
                    kids = b.get("children", []) if "rule" in ch else []
                    scs = [sc] if sc else [k["scenario"] for k in kids if "scenario" in k]
                    for s in scs:
                        tags = ftags + [t["name"] for t in s.get("tags", [])]
                        whens = [st for st in s.get("steps", []) if st.get("keywordType") == "Action"]
                        out.append((rel, s.get("name", ""), tags, len(whens)))
        else:
            ftags, pend = [], []
            for line in text.splitlines():
                s = line.strip()
                if s.startswith("@"):
                    pend += s.split()
                elif s.startswith("機能"):
                    ftags, pend = pend, []
                elif s.startswith(("シナリオ", "シナリオアウトライン")):
                    out.append((rel, s, ftags + pend, 1))
                    pend = []
    return out


def check_gherkin(repo: Repo, rep: Report, release: str | None):
    if not repo.features:
        if release == "spec":
            rep.err("G3", "specs/features/", "シナリオが 1 本も無い")
        return
    scs = parse_features(repo, rep)
    tagged = set()
    for rel, name, tags, whens in scs:
        ids = [t[1:] for t in tags if ID_RE.fullmatch(t[1:])]
        for i in ids:
            if not repo.exists(i):
                rep.err("G2", rel, f"シナリオ「{name}」のタグ @{i} が要件・設計に無い")
        tagged |= set(ids)
        if not any(i.startswith(("RQ-", "FN-", "NF-")) for i in ids):
            rep.err("G2", rel, f"シナリオ「{name}」に要件 ID のタグが無い")
        if whens > 1:
            rep.warn("G4", rel, f"シナリオ「{name}」の「もし」が {whens} つある（1 シナリオ 1 振る舞い）")
        if "@wip" in tags and release == "spec":
            rep.err("G5", rel, f"シナリオ「{name}」が @wip のまま")
    for x in items_of(repo.r("functional-requirements.yaml")) + items_of(repo.r("nonfunctional-requirements.yaml")):
        if x.get("id") not in tagged:
            (rep.err if release == "spec" else rep.warn)("G3", "specs/features/", f"{x.get('id')} に受け入れのシナリオが無い")


def required_patterns(repo: Repo) -> dict[str, int]:
    """詳細の YAML から、単体テスト仕様に要るパターン（出どころ → 要る数）を数える（§5.7）。"""
    need: dict[str, int] = {}
    for rid, r in repo.rules.items():
        for rule in r.get("rules", []):
            need[f"{rid}#{rule.get('id')}"] = 1
    for eid, e in repo.entities.items():
        st = e.get("states") or {}
        states = set()
        for t in st.get("transitions", []):
            need[f"{eid}#{t.get('from')}->{t.get('to')}"] = 1
            states |= {t.get("from"), t.get("to")}
        for s in sorted(x for x in states if x):
            need[f"{eid}#{s}->禁止"] = 1
    for api_id, op in repo.api_ops():
        for code in op.get("x-error-codes", []) or []:
            need[f"{api_id}#{code}"] = 1
    for sid, s in repo.screens.items():
        for fld in s.get("fields", []):
            if "min" in fld or "max" in fld:
                need[f"{sid}#{fld.get('name')}"] = 2  # しきい値の両側
    return need


def check_unit_spec(repo: Repo, rep: Report, release: str | None):
    need = required_patterns(repo)
    if not need and not repo.units:
        return
    have: dict[str, int] = {}
    for where, ut in repo.units:
        src = ut.get("from", "")
        have[src] = have.get(src, 0) + 1
        if src and src.split("#")[0] not in repo.ids:
            rep.err("U2", where, f"{ut.get('id')} の出どころ {src} が設計に無い")
        if empty(ut.get("expected")):
            rep.err("U2", where, f"{ut.get('id')} に期待値が無い")
    for src, n in sorted(need.items()):
        if have.get(src, 0) < n:
            (rep.err if release == "spec" or repo.units else rep.warn)(
                "U1", "specs/unit/", f"{src} の単体テストのパターンが足りない（要る {n} / ある {have.get(src, 0)}）")


def check_unit_tests(repo: Repo, rep: Report):
    tdir = repo.root / "tests/unit"
    files = [p for p in tdir.rglob("test_*.py") if "internal" not in p.parts]
    if not files:
        return
    spec_ids = {ut.get("id") for _, ut in repo.units}
    found: set[str] = set()
    for p in files:
        for m in re.finditer(r"def (test_\w+)", p.read_text(encoding="utf-8")):
            ids = {f"UT-{n}" for n in re.findall(r"UT_?(\d{3})", m.group(1), flags=re.I)}
            if not ids:
                rep.err("U3", str(p.relative_to(repo.root)), f"{m.group(1)} に UT 番号が無い（仕様の外のテストは tests/unit/internal/ に置く）")
            for i in ids - spec_ids:
                rep.err("U3", str(p.relative_to(repo.root)), f"{m.group(1)} の {i} が単体テスト仕様に無い")
            found |= ids
    for i in sorted(spec_ids - found):
        rep.err("U3", "tests/unit/", f"{i} のテストが無い")


def doc_files(repo: Repo):
    """原本の YAML（領域・ファイル名・相対パス・中身）。"""
    for n, d in repo.req.items():
        yield "req", n, repo.rp(n), d
    for n, d in repo.design.items():
        yield "design", n, repo.dp(n), d
    if repo.decisions:
        yield "project", "decisions.yaml", DECISIONS, repo.decisions


def check_meta(repo: Repo, rep: Report, release: str | None):
    """M1 meta が無い / M2 renders_to が空・目録に無い文書や章 / M3 置き場所が目録と違う。"""
    files = list(doc_files(repo))
    if not files:
        return
    if not repo.catalog:
        rep.warn("M2", CATALOG, "文書の目録が無い（meta.renders_to を確かめられない）")
        return
    docs = {d.get("id"): {str(p.get("part")) for p in d.get("parts") or []} for d in repo.catalog.get("documents") or []}
    bases = {"req": REQ_DIR, "design": DESIGN_DIR, "project": "docs/00-project"}
    for area, name, rel, doc in files:
        strict = (release == "req" and area in ("req", "project")) or (release == "spec" and area in ("design", "project"))
        add = rep.err if strict else rep.warn
        exp = repo.expected_dir(bases[area], name)
        if exp is None:
            rep.warn("M3", rel, f"{name} は目録（{CATALOG}）の layout に無いファイル")
        elif str(pathlib.PurePosixPath(rel).parent) != exp:
            rep.warn("M3", rel, f"置き場所が目録と違う（{exp}/ に置く）")
        meta = doc.get("meta") if isinstance(doc, dict) else None
        if not isinstance(meta, dict):
            add("M1", rel, "meta（どの文書の元か）が無い")
            continue
        targets = as_list(meta.get("renders_to"))
        if not targets:
            add("M2", rel, "meta.renders_to が空")
        for t in targets:
            if not isinstance(t, dict) or t.get("doc") not in docs:
                add("M2", rel, f"目録に無い文書を指している: {t}")
            elif str(t.get("part")) not in docs[t["doc"]]:
                add("M2", rel, f"{t['doc']} に章 {t.get('part')} が無い")


def check_decisions(repo: Repo, rep: Report):
    """C1 回答済みの問合せに決定が無い / C2 決定の記録の必須項目。参照の実在は Y3 が見る。"""
    for it in items_of(repo.r("inquiries.yaml")):
        if it.get("status") in ("回答済み", "反映済み"):
            dcs = [i for v in as_list(it.get("reflected_to")) for i in ID_RE.findall(str(v)) if i.startswith("DC-")]
            if not dcs:
                rep.warn("C1", repo.rp("inquiries.yaml"), f"{it.get('id')} は{it.get('status')}だが、reflected_to に決定の記録（DC）が無い")
    for d in items_of(repo.decisions):
        miss = [k for k in ("decision", "decided_on", "decided_by") if empty(d.get(k))]
        if miss:
            rep.err("C2", DECISIONS, f"{d.get('id')} に {', '.join(miss)} が無い")
        if not as_list(d.get("affects")):
            rep.warn("C2", DECISIONS, f"{d.get('id')} に影響を受ける ID（affects）が無い")


def check_forms(repo: Repo, rep: Report):
    """X1 様式のファイル・見出し・シート・列が対応表と合わない（流し込めない章がある）。"""
    for where, msg in render_forms.validate(repo.root, pathlib.Path(__file__).resolve().parent.parent):
        rep.warn("X1", where, msg)


def run(root: pathlib.Path, release: str | None, build: bool) -> Report:
    rep = Report()
    repo = Repo(root, rep)
    check_refs(repo, rep)
    check_requirements(repo, rep)
    check_inquiry_candidates(repo, rep)
    check_terms(repo, rep, release)
    check_meta(repo, rep, release)
    check_decisions(repo, rep)
    check_backrefs(repo, rep)
    check_forms(repo, rep)
    if release == "req":
        check_release_req(repo, rep)
    if release == "spec":
        check_release_spec_inquiries(repo, rep)
    check_design(repo, rep)
    check_gherkin(repo, rep, release)
    check_unit_spec(repo, rep, release)
    if build:
        check_unit_tests(repo, rep)
    return rep


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(pathlib.Path(__file__).resolve().parent.parent))
    ap.add_argument("--release", choices=["req", "spec"])
    ap.add_argument("--build", action="store_true", help="単体テストと単体テスト仕様の対応も見る")
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args()
    rep = run(pathlib.Path(a.root), a.release, a.build)
    if a.json:
        print(json.dumps({"errors": rep.errors, "warnings": rep.warnings}, ensure_ascii=False))
    else:
        if rep.items:
            print("| 重さ | 検査 | 場所 | 中身 |\n|---|---|---|---|")
            for i in sorted(rep.items, key=lambda x: (x["level"] != "error", x["code"])):
                lv = "エラー" if i["level"] == "error" else "警告"
                print(f"| {lv} | {i['code']} | {i['where']} | {i['msg']} |")
            print()
        print(f"spec-check: エラー {len(rep.errors)} 件 / 警告 {len(rep.warnings)} 件")
    return 1 if rep.errors else 0


if __name__ == "__main__":
    sys.exit(main())
