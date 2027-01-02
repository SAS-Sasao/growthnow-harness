"""design_books — 基本設計・詳細設計の一覧と個別の設計書、内部結合・外部結合テスト仕様書・単体テスト仕様書（オーナー指摘 2026-12-20）。

「基本設計書 1 冊だけは誤り。機能一覧・機能設計書・画面一覧・画面設計書… 基本設計からは機能ごとに成果物も作成する。
テスト仕様書なども設計から作成する」を受けて、目録（docs/documents.yaml）の次の 3 つの書き方を受け持つ:

- 章の `view`: 一覧の HTML の表（VIEWS）。原本の YAML をそのまま並べず、名前を主にし、個別の設計書のファイルへのリンクの列を付ける
- `xlsx: design`: 一覧の Excel。表紙（この文書について・位置づけ・目次）→ 章ごとのシート（HTML の章と同じ番号と名前）→ 改版履歴 → 出典と生成
- `each: {of, list, folder}`: 1 件 1 ファイルの Excel（例 deliverables/30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx）。
  表紙・番号つきのシート・改版履歴・出典と生成。シートの 1 行目の見出しは表紙の目次の項目と同じ文字（toc_mismatches が確かめる）

参照の表し方: 一覧と個別の設計書どうしは ID でなく「受注登録（機能一覧 No.1）」の形（名前 + 一覧の名前 + No.）。
No. は ID の番号の部分（FN-001 → 1。tools/refs.py の「決定の記録 No.4」と同じ考え）。個別の設計書のある行はファイルへのリンク。

原本: docs/02-design/ の基本設計の YAML、specs/design/{業務}/ の詳細（エンティティ・画面の詳細・業務ルール・API）、
specs/unit/ の単体テスト仕様、specs/features/ の受け入れのシナリオ（@api・@e2e）、要件の機能要件・業務要件。
形は .claude/skills/design-docs/references/schemas.md。
"""
from __future__ import annotations

import html
import pathlib
import posixpath
import re
import urllib.parse
import id_shapes

import source_yaml as yaml

import data_std  # データ設計の標準（共通カラム・履歴テーブル。オーナー指摘 2026-12-21）
import deliverable_paths as DP
import doc_layout as DL
import doc_map
import doc_style as ST
import func_design as FD
import line_breaks as LB
import mig_books as MIG
import tailor
import unit_title
import common_scan as UIP  # 画面の型と共通部品（DOC-D13 の 3・4 章・画面詳細設計書）
import people

DESIGN = "docs/02-design"
EMPTY = "（該当なし・未定）"
TOC_SHEET = "表紙"
NUM_RE = re.compile(r"-(?:[A-Z]{0,3})?(\d+)$")
TYPE_RE = re.compile(r"^\s*(\w+)\s*(?:\((.*)\))?\s*$")
TYPE_NAMES = {"string": "文字列", "integer": "整数", "int": "整数", "decimal": "小数", "number": "数値", "date": "日付",
              "timestamp": "日時", "datetime": "日時", "time": "時刻", "boolean": "真偽", "bool": "真偽", "enum": "区分",
              "text": "文字列（長文）", "object": "まとまり", "array": "並び", "bigint": "整数（大）"}
OPS = (("C", "作る"), ("R", "読む"), ("U", "更新"), ("D", "消す"))
COMMON = "共通"
COMMON_WORDS = ("全体", "横断", "共通")                    # この言葉を名前に含む要件の業務は、共通の基本設計書に入れる
HUB_TYPES = ("ログイン・認証", "メニュー", "ログイン", "認証")   # 共通の基本設計書に入れる画面の種類
BIZ_KINDS = ("functions", "screens", "reports", "batches", "interfaces")


# ---------------------------------------------------------------- 小さな道具
def s(v) -> str:
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "・".join(x for x in (s(i) for i in v) if x)
    if isinstance(v, dict):
        return "、".join(f"{k}: {s(x)}" for k, x in v.items() if s(x))
    return re.sub(r"[ \t]+", " ", str(v)).strip()


def lines(v) -> str:
    if isinstance(v, (list, tuple)):
        return "\n".join(x for x in (s(i) for i in v) if x)
    return s(v)


def as_list(v) -> list:
    if v in (None, "", []):
        return []
    return list(v) if isinstance(v, (list, tuple)) else [v]


def list_no(rid) -> str:
    """一覧の No.: ID の番号の部分（FN-001 → 1・SC-01 → 1・IF-02 → 2）。番号が無ければ ID のまま。"""
    m = NUM_RE.search(str(rid or ""))
    return str(int(m.group(1))) if m else str(rid or "")


def safe_file(name: str, n: int = 40) -> str:
    """ファイル名に使えない字と空白を除く（Windows でも開ける名前）。"""
    return DP.safe_name(name)[:n].rstrip(".") or "名前なし"


def type_parts(t) -> tuple[str, str, str]:
    """型の書き方（string(20)・decimal(12,0)・enum(登録,確定)）→ (型の名前, 桁, 取りうる値)。"""
    m = TYPE_RE.match(str(t or ""))
    if not m:
        return s(t), "", ""
    base, arg = m.group(1).lower(), (m.group(2) or "").strip()
    name = TYPE_NAMES.get(base, s(t))
    if base == "enum":
        return name, "", "・".join(x.strip() for x in arg.split(",") if x.strip())
    return name, arg, ""


class Link:
    """表のセルの文字と、リンク先（deliverables/ からのパスか、同じブックのシート "#'名前'!A1"）。"""

    def __init__(self, text: str, target: str | None):
        self.text, self.target = text, target

    def __str__(self) -> str:
        return self.text


def cell_text(v) -> str:
    if isinstance(v, Link):
        return v.text
    if isinstance(v, list):
        return "\n".join(cell_text(x) for x in v)
    return "" if v is None else str(v)


# ---------------------------------------------------------------- 原本
class Model:
    """設計の原本の読み込みと、ID → 名前・一覧の番号・個別の設計書のファイル。

    root を渡さなければ空。テストは y・entities などを直に入れてから index() を呼ぶ。"""

    def __init__(self, root=None, catalog: dict | None = None, project: dict | None = None, place=None):
        self.root = pathlib.Path(root) if root else None
        self.catalog = catalog or {}
        self.project = project or {}
        self.biz = str(self.project.get("business") or "main")
        self.place = place or DP.doc_dir   # render は自分の place を渡す（雛形の道具が差し替える）
        self.y: dict[str, dict] = {}        # 原本のファイル名（拡張子なし）→ 中身（docs/02-design と要件の一部）
        self.paths: dict[str, str] = {}     # 同じ → 相対パス
        self.entities: list[dict] = []
        self.screen_details: dict[str, dict] = {}
        self.rules: dict[str, dict] = {}
        self.openapi: dict = {}
        self.units: list[dict] = []
        self.features: list[dict] = []
        self.spec_files: dict[str, list[str]] = {}   # 詳細の種類 → 相対パス
        self._cache: dict = {}
        if self.root:
            self._load()
        self.index()

    # -- 読み込み
    def _yaml(self, p: pathlib.Path):
        try:
            return yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            return None

    def _load(self) -> None:
        root = self.root
        for p in sorted((root / DESIGN).rglob("*.yaml")) if (root / DESIGN).is_dir() else []:
            d = self._yaml(p)
            if isinstance(d, dict):
                self.y.setdefault(p.stem, d)
                self.paths.setdefault(p.stem, p.relative_to(root).as_posix())
        for stem in ("functional-requirements", "business-requirements", "stakeholders", "glossary", "data-model", "test-plan", *MIG.REQ_STEMS):
            for p in sorted((root / "docs/01-requirements").rglob(f"{stem}.yaml")) if (root / "docs/01-requirements").is_dir() else []:
                d = self._yaml(p)
                if isinstance(d, dict):
                    self.y.setdefault("req:" + stem, d)
                    self.paths.setdefault("req:" + stem, p.relative_to(root).as_posix())
        d = self._yaml(root / MIG.DECISIONS)
        if isinstance(d, dict):   # 決定の名前を出す表（トレーサビリティマトリックス）が使う
            self.y["pj:decisions"] = d
            self.paths["pj:decisions"] = MIG.DECISIONS
        sd = root / "specs/design" / self.biz
        for kind in ("entities", "screens", "rules"):
            files = sorted((sd / kind).glob("*.yaml")) if (sd / kind).is_dir() else []
            self.spec_files[kind] = [p.relative_to(root).as_posix() for p in files]
            for p in files:
                d = self._yaml(p)
                if not isinstance(d, dict) or not d.get("id"):
                    continue
                d = {**d, "_rel": p.relative_to(root).as_posix()}
                if kind == "entities":
                    self.entities.append(d)
                elif kind == "screens":
                    self.screen_details[str(d["id"])] = d
                else:
                    self.rules[str(d["id"])] = d
        if (sd / "openapi.yaml").exists():
            self.openapi = self._yaml(sd / "openapi.yaml") or {}
            self.spec_files["openapi"] = [(sd / "openapi.yaml").relative_to(root).as_posix()]
        files = sorted((root / "specs/unit").rglob("*.yaml")) if (root / "specs/unit").is_dir() else []
        self.spec_files["units"] = [p.relative_to(root).as_posix() for p in files]
        for p in files:
            d = self._yaml(p)
            for it in (d.get("items") or []) if isinstance(d, dict) else []:
                if isinstance(it, dict) and it.get("id"):
                    self.units.append({**it, "_rel": p.relative_to(root).as_posix()})
        files = sorted((root / "specs/features").rglob("*.feature")) if (root / "specs/features").is_dir() else []
        self.spec_files["features"] = [p.relative_to(root).as_posix() for p in files]
        for p in files:
            self.features += parse_feature(p.read_text(encoding="utf-8"), p.relative_to(root).as_posix())

    # -- 索引
    def items(self, stem: str, key: str = "items") -> list[dict]:
        d = self.y.get(stem)
        v = d.get(key) if isinstance(d, dict) else None
        return [x for x in v if isinstance(x, dict) and str(x.get("status") or "") != "削除"] if isinstance(v, list) else []

    def levels(self) -> dict:
        """テストの段（内部結合・外部結合）ごとのシナリオ。段を返す所は level_cover.scenario_levels の 1 つ。"""
        import level_cover
        xt = self.y.get("external-tests")
        return level_cover.scenario_levels({"items": self.items("integration-tests")},
                                           {**xt, "items": self.items("external-tests")} if isinstance(xt, dict) and xt else None)

    def index(self) -> None:
        self._cache = {}
        self.pp = people.People(self.items("req:stakeholders"))
        self.fr = {s(x.get("id")): x for x in self.items("req:functional-requirements")}
        self.fr_screens = {s(x.get("id")): x for x in self.items("req:functional-requirements", "screens")}
        self.br = {s(x.get("id")): x for x in self.items("req:business-requirements")}
        self.bp = {s(x.get("id")): x for x in self.items("req:business-requirements", "processes")}
        self.ent_by_name = {s(e.get("name")): e for e in self.entities}
        self.ent_by_id = {s(e.get("id")): e for e in self.entities}
        # データモデル（概念。要件定義の DOC-R04）: 概念のエンティティ CE-NNN と主題領域 DA-NN
        self.concepts = {s(x.get("id")): x for x in self.items("req:data-model")}
        self.areas = {s(x.get("id")): x for x in self.items("req:data-model", "areas")}
        self.apis = list(self.api_ops())
        self.names: dict[str, str] = {}
        for stem in ("functions", "batches", "screens", "reports", "interfaces", "modules", "integration-tests"):
            for x in self.items(stem):
                self.names[s(x.get("id"))] = s(x.get("name"))
        for x in self.items("architecture"):
            self.names.setdefault(s(x.get("id")), s(x.get("title") or x.get("name")))
        for e in self.entities:
            self.names[s(e.get("id"))] = s(e.get("name"))
        for rid, r in self.rules.items():
            self.names[rid] = s(r.get("name"))
        for a in self.apis:
            self.names[a["id"]] = a["name"]
        for fid, f in self.fr.items():
            self.names.setdefault(fid, s(f.get("label") or f.get("name")))
        for sid, sc in self.fr_screens.items():
            self.names.setdefault(sid, s(sc.get("label") or sc.get("name")))
        for bid, b in self.br.items():
            self.names.setdefault(bid, s(b.get("title") or b.get("label") or b.get("name") or b.get("requirement")))
        for u in self.units:
            self.names[s(u.get("id"))] = s(u.get("name") or u.get("id"))
        for key in ("sets", "rules", "codes", "tools"):   # 移行設計（tools/mig_design.py）の MS・MR・MC・MIG
            for x in self.items("migration-design", key):
                self.names[s(x.get("id"))] = s(x.get("name"))
        # 目録: 一覧の view → 文書、個別の設計書の種類 → 文書
        self.view_doc: dict[str, dict] = {}
        self.set_doc: dict[str, dict] = {}
        for d in self.catalog.get("documents") or []:
            if not isinstance(d, dict) or d.get("status") == "廃止" or tailor.excluded(d):
                continue
            for p in d.get("parts") or []:
                if isinstance(p, dict) and p.get("view"):
                    self.view_doc.setdefault(str(p["view"]), d)
            ea = d.get("each")
            if isinstance(ea, dict) and ea.get("of"):
                self.set_doc[str(ea["of"])] = d

    def api_ops(self):
        for path, ops in ((self.openapi or {}).get("paths") or {}).items():
            for method, op in (ops or {}).items():
                if isinstance(op, dict) and op.get("x-id"):
                    yield {"id": str(op["x-id"]), "name": s(op.get("summary") or op.get("operationId") or op["x-id"]),
                           "op": f"{method.upper()} {path}", "fn": as_list(op.get("x-fn")),
                           "errors": as_list(op.get("x-error-codes")), "raw": op}

    # -- 名前と番号
    LIST_OF = {"FN": "functions", "BT": "batches", "SC": "screens", "RP": "reports", "IF": "interfaces", "API": "apis",
               "EN": "entities", "MD": "modules", "IT": "it_scenarios", "XT": "xt_scenarios", "ST": "st_scenarios", "ADR": "adr", "TS": "tech_stack"}

    def list_name(self, rid: str) -> str:
        """その ID の行がある一覧の短い名前（機能一覧・画面一覧…）。目録に無ければ空。"""
        view = self.LIST_OF.get(str(rid).split("-")[0])
        d = self.view_doc.get(view or "")
        return re.sub(r"（.*?）", "", str(d.get("name", ""))).strip() if d else ""

    def name(self, rid) -> str:
        rid = s(rid)
        if rid.startswith("SH-"):
            return self.pp.name(rid)
        return self.names.get(rid) or rid

    def ref(self, rid) -> str:
        """「受注登録（機能一覧 No.1）」。一覧の無い ID は名前だけ（名前も無ければ ID）。"""
        rid = s(rid)
        if not rid:
            return ""
        nm = self.name(rid)
        ln = self.list_name(rid)
        if ln and nm != rid:
            return f"{nm}（{ln} No.{list_no(rid)}）"
        return nm

    def refs(self, ids) -> str:
        return "\n".join(self.ref(i) for i in as_list(ids) if s(i))

    def who(self, v) -> str:
        return "・".join(self.pp.name(x) if s(x).startswith("SH-") else s(x) for x in as_list(v) if s(x))

    # -- 個別の設計書のファイル
    # -- データモデル（論理は基本設計のエンティティ一覧、物理は詳細設計のテーブル一覧。オーナーとの話 2026-12-20）
    def concepts_of(self, e: dict) -> list[str]:
        """設計のエンティティの元の概念のエンティティ（concept: CE-NNN。1 つか並び）。"""
        return [s(x) for x in as_list(e.get("concept")) if s(x)]

    def area_of(self, e: dict) -> tuple[str, str]:
        """エンティティの主題領域 (ID, 名前)。元の概念のエンティティ（concept。並びなら先頭から）の主題領域 → 作る機能の業務 → その他。
        主題領域は設計のエンティティには書かない（概念データモデルと二重に持つと食い違う。night-reqdocs と合わせた）。
        物理 ER 図はこの単位で分けて描く（数百のテーブルでも 1 枚に詰めない）。"""
        a = ""
        for c in self.concepts_of(e):
            a = s((self.concepts.get(c) or {}).get("area"))
            if a:
                break
        if a:
            return a, s((self.areas.get(a) or {}).get("name")) or a
        for c in self.crud():
            if s(c.get("entity")) in (s(e.get("name")), s(e.get("id"))) and "C" in s(c.get("ops")):
                g = self.business_of(c.get("fn"))
                if g and g["id"] != COMMON:
                    return g["id"], g["name"]
        return "", "その他"

    def data_areas(self) -> list[tuple[str, str]]:
        """エンティティのある主題領域を、概念のモデルの並び → 業務の並び → その他の順で。"""
        got = list(dict.fromkeys(self.area_of(e) for e in self.entities))
        order = {a: k for k, a in enumerate(self.areas)}
        return sorted(got, key=lambda a: (0, order[a[0]]) if a[0] in order else ((2, 0) if not a[0] else (1, a[0])))

    def multiplicity(self, e: dict, a: dict) -> tuple[str, str]:
        """外部キー a の関連の多重度 (指す側, 指される側)。決め方は ER 図と同じ（tools/er_diagram.py）。"""
        import er_diagram as ER
        group = next((g for _, g, _ in ER.groups_of(self, e) if any(x is a for x in g)), [a])
        mine, theirs, _ = ER.ends_of(e, group)
        return ER.WORDS[mine], ER.WORDS[theirs]

    def kind_items(self, kind: str) -> list[dict]:
        if kind == "entities":
            return [e for e in self.entities]
        if kind == "units":
            return self.unit_groups()
        if kind == "businesses":
            return self.businesses()
        if kind == "legacy_businesses":
            return MIG.split_businesses(self)
        if kind == "migration_tools":
            return self.mig_tools()
        return self.items(kind)

    def mig_tools(self) -> list[dict]:
        """移行ツール（移行設計の tools の行）に、移行ツールの設計（migration-tools.yaml）の同じ ID の行を重ねる。"""
        det = {s(x.get("id")): x for x in self.items("migration-tools")}
        return [{**t, **det.get(s(t.get("id")), {})} for t in self.items("migration-design", "tools")]   # 入力と出力は詳細の方が細かい

    def unit_groups(self) -> list[dict]:
        """単体テスト仕様を機能ごとに束ねる（機能に付かないケースはモジュールごと）。並びは機能の ID の順。"""
        groups: dict[str, dict] = {}
        for u in self.units:
            key = unit_title.book_key(u)          # 題の重なり（spec_check の U7）も同じ分け方で見る
            g = groups.setdefault(key, {"id": key, "name": self.name(key) if key != "共通" else "機能に付かないケース", "units": []})
            g["units"].append(u)
        return [groups[k] for k in sorted(groups)]

    def item_file(self, kind: str, rid) -> str | None:
        """deliverables/ からの個別の設計書のパス（目録に each が無い・行が無ければ None）。"""
        d = self.set_doc.get(kind)
        if not d:
            return None
        rid = s(rid)
        it = next((x for x in self.kind_items(kind) if s(x.get("id")) == rid), None)
        if it is None:
            return None
        if rid == s(it.get("name")):   # 行に書いた業務・共通（ID の無い業務）は名前だけ
            name = safe_file(rid)
        else:
            head = s(it.get("code")) or rid   # 業務は業務の ID（○○マスタは親の業務の ID の枝番）
            name = f"{safe_file(head, 20)}_{safe_file(it.get('name'))}"
        return DP.item_file(d, name, base=self.place(d))

    def set_name(self, kind: str, default: str) -> str:
        """個別の設計書の種類 → 目録の文書の名前（列の見出し・リンクの先の名前。目録が変わっても合う）。"""
        return s((self.set_doc.get(kind) or {}).get("name")) or default

    def business_link(self, rid):
        """その行が入る業務の基本設計書へのリンク（業務の名前）。業務の基本設計書が目録に無ければ名前だけ。"""
        g = self.business_of(rid)
        if not g:
            return "—"
        p = self.item_file("businesses", g["id"])
        return Link(g["name"], p) if p else g["name"]

    def file_of(self, rid) -> str | None:
        """ID の種類から個別の設計書（FN → 機能詳細設計書・SC → 画面詳細設計書 …）。"""
        kind = {"FN": "functions", "BT": "batches", "SC": "screens", "RP": "reports", "IF": "interfaces",
                "EN": "entities", "MIG": "migration_tools"}.get(s(rid).split("-")[0])
        if kind == "screens" and s(rid) not in {s(x.get("id")) for x in self.items("screens")}:
            return None
        return self.item_file(kind, rid) if kind else None

    def entity(self, ref) -> dict | None:
        """エンティティを ID か名前で。"""
        ref = s(ref)
        return self.ent_by_id.get(ref) or self.ent_by_name.get(ref)

    def crud(self) -> list[dict]:
        return self.items("crud")

    # -- 業務（業務ごとの基本設計書。オーナー指摘 2026-12-20「1 業務レベルでまとめて。受注／在庫／○○マスタみたいな」）
    def _bp_kind(self, bid) -> str:
        """要件の業務（BP）の扱い: common（全体・横断・共通 → 共通の基本設計書）/ master（○○マスタごとに分ける）/ bp / 空（無い）。"""
        n = s((self.bp.get(s(bid)) or {}).get("name"))
        if not n:
            return ""
        if any(w in n for w in COMMON_WORDS):
            return "common"
        return "master" if "マスタ" in n else "bp"

    def _norm(self, source: str) -> dict[str, list[dict]]:
        """業務に分ける行を種類ごとに同じ形に: {id, name, type, fn, screens, batches, business}。source は design（設計の原本）か req（要件の想定）。"""
        if source == "req":
            scs = [{"id": s(x.get("id")), "name": s(x.get("label") or x.get("name")), "type": s(x.get("type")),
                    "fn": [s(f) for f in as_list(x.get("functions"))], "business": s(x.get("business"))} for x in self.fr_screens.values()]
            by_kind = lambda k: [f for f in self.fr.values() if s(f.get("kind")) == k]
            fns = [{"id": s(f.get("id")), "name": s(f.get("label") or f.get("name")), "business": s(f.get("business")),
                    "screens": [x["id"] for x in scs if s(f.get("id")) in x["fn"]], "batches": []} for f in by_kind("機能")]
            one = lambda f: {"id": s(f.get("id")), "name": s(f.get("label") or f.get("name")), "fn": [s(f.get("id"))], "business": s(f.get("business"))}
            return {"functions": fns, "screens": scs, "reports": [one(f) for f in by_kind("帳票")], "batches": [],
                    "interfaces": [one(f) for f in by_kind("外部IF")]}
        fns = [{"id": s(f.get("id")), "name": s(f.get("name")), "business": s(f.get("business")),
                "screens": [s(x) for x in as_list(f.get("screens"))], "batches": [s(x) for x in as_list(f.get("batches"))]}
               for f in self.items("functions")]
        scs = [{"id": s(x.get("id")), "name": s(x.get("name")), "type": _screen_type(self, x), "fn": [s(f) for f in as_list(x.get("fn"))],
                "business": s(x.get("business"))} for x in self.items("screens")]
        other = lambda stem: [{"id": s(x.get("id")), "name": s(x.get("name")), "fn": [s(f) for f in as_list(x.get("fn"))],
                               "business": s(x.get("business"))} for x in self.items(stem)]
        return {"functions": fns, "screens": scs, "reports": other("reports"), "batches": other("batches"), "interfaces": other("interfaces")}

    def businesses(self, source: str = "design") -> list[dict]:
        """業務ごとの基本設計書の単位: [{id, name, bp, about, functions, screens, reports, batches, interfaces: [ID]}]。

        業務は要件の業務（BP）。名前に「マスタ」を含む業務は画面ごとに「○○マスタ」の業務に分ける（種類が「マスタの保守」の画面は
        もとの業務に残す）。ログイン・メニューの画面と、名前に「全体」「横断」「共通」を含む業務は「共通」。行に business（業務の名前）を
        書けばそれが勝つ。機能は機能要件の業務要件の業務 → 画面の業務の順に引き、引けなければ共通。帳票・バッチ・外部 IF は関わる機能の業務。
        並びは要件の業務の順（分けたマスタはもとの業務の位置）、行に書いた業務、共通の順。"""
        key = ("_biz", source)
        if key in self._cache:
            return self._cache[key]
        n = self._norm(source)
        groups: dict[str, dict] = {}
        bp_order = {bid: i for i, bid in enumerate(self.bp)}
        bp_by_name = {s(p.get("name")): bid for bid, p in self.bp.items()}

        def grp(gid: str, name: str, bp: str = "", rank: tuple = (90,)) -> str:
            if gid not in groups:
                groups[gid] = {"id": gid, "name": name, "bp": bp, "rank": rank,
                               "about": s((self.bp.get(bp) or {}).get("description") or (self.bp.get(bp) or {}).get("purpose")),
                               **{k: [] for k in BIZ_KINDS}}
            return gid

        def common() -> str:
            return grp(COMMON, COMMON, "", (99,))

        def of_bp(bid: str) -> str:
            return grp(bid, s(self.bp[bid].get("name")), bid, (bp_order.get(bid, 80), 0))

        def named(name: str) -> str:
            if name == COMMON:
                return common()
            if name in bp_by_name:
                return of_bp(bp_by_name[name])
            return grp(name, name, "", (85,))

        def from_br(fid: str) -> tuple[str, str]:   # (BP, 扱い)。機能要件 → 業務要件 → 業務
            for b in as_list((self.fr.get(fid) or {}).get("br")):
                bid = s((self.br.get(s(b)) or {}).get("process"))
                if self._bp_kind(bid):
                    return bid, self._bp_kind(bid)
            return "", ""

        screen_of: dict[str, str] = {}
        for x in n["screens"]:
            rq = self.fr_screens.get(x["id"]) or {}
            if x["business"]:
                g = named(x["business"])
            elif x["type"] in HUB_TYPES or any(h in x["name"] for h in ("ログイン", "メニュー")):
                g = common()
            else:
                g = ""
                for b in as_list(rq.get("bp")):
                    k = self._bp_kind(b)
                    if k == "common":
                        g = common()
                    elif k == "master" and "マスタの保守" not in x["type"]:
                        g = grp(x["id"], x["name"], s(b), (bp_order.get(s(b), 80), 1 + len(groups)))
                    elif k:
                        g = of_bp(s(b))
                    if g:
                        break
                if not g:   # 画面に業務が無ければ載る機能の業務
                    for f in x["fn"]:
                        bid, k = from_br(f)
                        if k == "bp":
                            g = of_bp(bid)
                            break
                g = g or common()
            screen_of[x["id"]] = g
            groups[g]["screens"].append(x["id"])
        fn_of: dict[str, str] = {}
        for f in n["functions"]:
            if f["business"]:
                g = named(f["business"])
            else:
                bid, k = from_br(f["id"])
                mine = [screen_of[x] for x in f["screens"] if screen_of.get(x, COMMON) != COMMON]
                if k == "master":
                    g = next((x for x in mine if groups[x]["bp"] == bid), of_bp(bid))
                elif k == "common":
                    g = common()
                elif k == "bp":
                    g = of_bp(bid)
                else:
                    g = mine[0] if mine else common()
            fn_of[f["id"]] = g
            groups[g]["functions"].append(f["id"])
        for kind in ("reports", "batches", "interfaces"):
            for x in n[kind]:
                g = named(x["business"]) if x["business"] else next((fn_of[f] for f in x["fn"] if fn_of.get(f, COMMON) != COMMON), common())
                groups[g][kind].append(x["id"])
        out = sorted((g for g in groups.values() if any(g[k] for k in BIZ_KINDS)), key=lambda g: g["rank"])
        # 業務の ID（ファイル名・一覧の「業務の ID」）: 画面ごとに分けた○○マスタの業務は、画面の ID でなく親の業務の ID に
        # 枝番を付ける（BP-07-1。2026-12-21 試しの案件の設計チームの初回のレビュー R4-04「業務と画面の ID が同じ並びに出る」）。
        # 枝番はもとの業務の中の並び（画面の一覧の順）。id（WBS の行のキー・業務の引き当て）は画面の ID のまま変えない
        seq: dict[str, int] = {}
        for g in out:
            if g["bp"] and g["id"] != g["bp"]:
                seq[g["bp"]] = seq.get(g["bp"], 0) + 1
                g["code"] = f"{g['bp']}-{seq[g['bp']]}"
            else:
                g["code"] = g["id"]
        self._cache[key] = out
        self._cache[("_bizof", source)] = {rid: g["id"] for g in out for k in BIZ_KINDS for rid in g[k]}
        return out

    def business_of(self, rid, source: str = "design") -> dict | None:
        """その行（機能・画面・帳票・バッチ・外部 IF）が入る業務。"""
        self.businesses(source)
        gid = self._cache[("_bizof", source)].get(s(rid))
        return next((g for g in self._cache[("_biz", source)] if g["id"] == gid), None)

    def entities_of(self, g: dict) -> list[tuple[str, dict]]:
        """業務の機能が使うエンティティ: [(名前, {機能の ID: 操作 CRUD})]（CRUD マトリックスの、その業務の機能の行）。"""
        fns = set(g.get("functions") or [])
        out: dict[str, dict] = {}
        for c in self.crud():
            if s(c.get("fn")) in fns:
                out.setdefault(s(c.get("entity")), {})[s(c.get("fn"))] = s(c.get("ops"))
        return list(out.items())

    def sources_of(self, d: dict) -> list[str]:
        """文書の元の原本（版と改版履歴に使う。deliverables の作り直しの判定）。"""
        stems = set()
        spec = set()
        views = [str(p.get("view")) for p in d.get("parts") or [] if isinstance(p, dict) and p.get("view")]
        ea = d.get("each") if isinstance(d.get("each"), dict) else {}
        for v in views + ([f"each:{ea.get('of')}"] if ea else []):
            stems |= set(VIEW_SOURCES.get(v, ((), ()))[0])
            spec |= set(VIEW_SOURCES.get(v, ((), ()))[1])
        # 任意の欄が効く案件だけ、足す元の原本（欄の無い案件の版と改版履歴は変えない）
        if "modules" in views and any(as_list(x.get("container")) for x in self.items("modules")):
            stems.add("architecture")
        if {"apis", "api_defs"} & set(views) and (self.y.get("architecture") or {}).get("http_api") is False:
            stems |= {"architecture", "interfaces"}
        stems |= {a for k, aux in MIG.AUX_SOURCES.items() if k in stems and k in self.paths for a in aux}
        out = [self.paths[x] for x in sorted(stems) if x in self.paths]
        for k in sorted(spec):
            out += self.spec_files.get(k, [])
        return list(dict.fromkeys(out))


# 一覧の view・個別の設計書 → 元の原本（docs/02-design のファイル名・specs の詳細の種類）
VIEW_SOURCES = {
    "functions": (("functions",), ()), "batches": (("batches",), ()), "screens": (("screens",), ("screens",)),
    "transitions": (("screens",), ("screens",)), "reports": (("reports",), ()), "interfaces": (("interfaces",), ()),
    "ui_design": (("ui-parts", "screens"), ("screens",)), "ui_messages": (("ui-parts", "screens"), ("screens", "openapi")),
    "dataflow": (("interfaces",), ()), "apis": ((), ("openapi",)), "api_defs": ((), ("openapi",)),
    "entities": (("crud",), ("entities",)), "relations": ((), ("entities",)), "tables": ((), ("entities",)), "crud": (("crud",), ("entities",)),
    "modules": (("modules", "functions"), ()), "classes": (("modules",), ()),
    "arch_containers": (("architecture",), ()), "arch_crosscutting": (("architecture",), ()), "arch_sizing": (("architecture",), ()),
    "arch_protection": (("architecture",), ()),
    "adr": (("architecture",), ()), "tech_stack": (("tech-stack",), ()),
    "it_scenarios": (("integration-tests",), ()), "it_patterns": (("integration-tests",), ()),
    "it_gherkin": (("integration-tests",), ("features",)),
    "it_links": (("integration-tests", "screens", "functions"), ()),   # テストの段ごとの仕様書（tools/level_cover.py の導き方）
    "xt_partners": (("external-tests", "interfaces"), ()), "xt_scenarios": (("external-tests", "integration-tests"), ()),
    "xt_patterns": (("external-tests", "integration-tests"), ()),   # 前の版の形（外部 IF を通る結合テスト）も外部結合（level_cover.scenario_levels）
    "xt_cover": (("external-tests", "interfaces", "integration-tests"), ()),
    "st_scenarios": (("system-tests",), ()), "st_steps": (("system-tests",), ()), "st_cover": (("system-tests",), ()),
    "businesses": (("functions", "screens", "reports", "batches", "interfaces", "crud"), ()),
    "each:businesses": (("functions", "screens", "reports", "batches", "interfaces", "crud", "function-specs", "architecture"),
                        ("screens", "rules", "entities")),
    "each:functions": (("functions", "crud", "screens", "batches", "architecture"), ("rules", "openapi", "entities", "units")),
    "each:batches": (("batches", "functions"), ()), "each:screens": (("screens", "functions"), ("screens",)),
    "each:reports": (("reports", "functions"), ()), "each:interfaces": (("interfaces", "functions"), ()),
    "mig_map": (("migration-mapping", "migration-design"), ("entities",)),
    "mig_unmapped": (("migration-mapping", "migration-design"), ("entities",)),
    "each:migration_tools": (("migration-design", "migration-tools", "migration-mapping"), ()),
    "each:entities": (("crud", "functions"), ("entities",)), "each:units": (("functions", "modules"), ("units", "rules", "entities", "openapi")),
}
VIEW_SOURCES.update(MIG.VIEW_SOURCES)   # 現行の引き継ぎの章（tools/mig_books.py）


def parse_feature(text: str, rel: str) -> list[dict]:
    """受け入れのシナリオ（Gherkin）を、シナリオごとの {file, name, tags, steps} に（文の並びだけ。構文の検査は spec_check）。"""
    out, ftags, pend, cur = [], [], [], None
    for line in text.splitlines():
        t = line.strip()
        if not t or t.startswith("#"):
            continue
        if t.startswith("@"):
            pend += t.split()
        elif t.startswith(("機能", "Feature")):
            ftags, pend = pend, []
        elif t.startswith(("シナリオ", "Scenario")):
            cur = {"file": rel, "name": t.split(":", 1)[-1].split("：", 1)[-1].strip(), "tags": ftags + pend, "steps": []}
            out.append(cur)
            pend = []
        elif cur is not None and re.match(r"^(前提|もし|ならば|かつ|しかし|但し|ただし|Given|When|Then|And|But)", t):
            cur["steps"].append(t)
    return out


# ---------------------------------------------------------------- 画面の型と共通部品（DOC-D13 の 3・4 章。原本は ui-parts.yaml）
SLOT_NAMES = {"extra": "追加の区画", "detail": "選んだ 1 件の区画", "bulk": "一括の操作の区画", "tabs": "切り替えの区画",
              "report": "帳票の選択", "preview": "見本", "header": "伝票の見出し", "lines": "明細", "summary": "合計と確認の結果",
              "sections": "区画ごとの入力", "notices": "知らせ", "menu": "業務の入口", "entry": "入口", "result": "結果", "reason": "理由と直し"}
DEFAULT_NAMES = {"size": "1 ページの件数", "max": "画面の上限", "csv_max": "CSV の上限", "row_height": "行の高さ"}
STYLE_NAMES = {"color": "配色", "colour": "配色", "concept": "考え方", "device": "端末ごとの扱い", "keyboard": "キーボードの操作",
               "layout": "配置", "motion": "動き", "type": "文字", "font": "文字", "typography": "文字", "words": "文言",
               "spacing": "余白", "density": "詰め方", "accessibility": "見やすさへの配慮"}


def ui_model(m: Model) -> UIP.UI:
    return UIP.UI(m.y.get(UIP.STEM))


def _screen_names(m: Model, ids) -> str:
    return name_list([m.name(i) for i in ids]) or "—"


SC_LIST_RE = re.compile(rf"\b{id_shapes.of('SC', capture=True)}((?:[・、,]\d+)*)(?![0-9])")


def _screen_ids_to_names(m: Model, text: str) -> str:
    """文の中の画面の ID（SC-02・04 の略した並びも）を画面の名前にする。無い ID があれば、その並びはそのまま。"""
    known = {s(x.get("id")) for x in m.items("screens")}

    def names(x) -> str:
        ids = [f"SC-{n}" for n in [x.group(1), *re.findall(r"\d+", x.group(2))]]
        return "・".join(m.name(i) for i in ids) if set(ids) <= known else x.group(0)
    return SC_LIST_RE.sub(names, text)


def _style_rows(m: Model) -> list[list]:
    style = (m.y.get("screens") or {}).get("style")
    if isinstance(style, dict):
        rows = []
        for k, v in style.items():
            key = s(k)
            label = STYLE_NAMES.get(key.lower(), "方針" if key.isascii() else key)
            rows.append([label, _screen_ids_to_names(m, "\n".join(s(x) for x in as_list(v)))])
        return rows
    return [["方針", _screen_ids_to_names(m, s(v))] for v in as_list(style)]


def _default_text(d: dict) -> str:
    return "\n".join(f"{DEFAULT_NAMES.get(s(k), '値')}: {f'{v:,}' if isinstance(v, int) and not isinstance(v, bool) else s(v)}"
                     for k, v in (d or {}).items()) or "—"


TOKEN_GROUPS = {"color": "色", "font": "文字の大きさ", "space": "余白", "size": "寸法"}


def _rule_lines(p: dict) -> str:
    out = []
    for r in UIP.rule_rows(p):
        text = s(r.get("rule"))
        if text:
            out.append(f"使いやすさ（WCAG 2.2 の {s(r.get('sc'))}）: {text}" if s(r.get("sc")) else text)
    return "\n".join(out)


def _token_name(path: str) -> tuple[str, str]:
    """トークンの道（color.role.文字）→ (種類の日本語, 名前)。"""
    parts = path.split(".")
    group = TOKEN_GROUPS.get(parts[0], "寸法" if parts[0].isascii() else parts[0])
    name = "・".join(x for x in parts[1:] if x not in ("base", "role")) or parts[-1]
    return group, name


def _token_value_text(ui: UIP.UI, path: str) -> str:
    raw = ui.tokens[path]["value"]
    v = UIP.token_value(ui.tokens, path)
    if isinstance(v, dict):
        text = UIP.hex_of(v) or f"{s(v.get('value'))}{s(v.get('unit'))}"
    else:
        text = UIP.hex_of(v) or s(v)
    alias = UIP.ALIAS_RE.match(s(raw)) if isinstance(raw, str) else None
    return f"{text}（{_token_name(alias.group(1))[1]}）" if alias else text or "—"


def _token_rows(ui: UIP.UI) -> list[list]:
    """意味の名前（role）があれば、色は意味の名前の行だけを出す（素の値は括弧の中に出る）。"""
    roles = {path.split(".")[0] for path in ui.tokens if ".role." in path}
    rows = []
    for path, t in ui.tokens.items():
        if path.split(".")[0] in roles and ".role." not in path:
            continue
        group, name = _token_name(path)
        rows.append([group, name, _token_value_text(ui, path), t["description"] or "—"])
    return rows


def _contrast_text_rows(ui: UIP.UI) -> list[list]:
    rows = []
    for r in UIP.contrast_rows(ui):
        ratio = "—" if r["ratio"] is None else f"{r['ratio']:.1f} 対 1"
        ok = "—" if r["ratio"] is None else "満たす" if r["ratio"] >= r["min"] else "満たさない"
        rows.append([f"{_token_name(r['fg'])[1]} と {_token_name(r['bg'])[1]}", r["use"] or "—", ratio, f"{r['min']} 対 1 以上", ok])
    return rows


def _live(ui: UIP.UI, rows: dict) -> dict:
    """廃止にした型・部品・共通メッセージは文書に出さない。"""
    return {k: v for k, v in rows.items() if k not in ui.retired}


def _widely_used(ui: UIP.UI) -> list[tuple[str, list[str]]]:
    """ほとんどの型（6 分の 5 以上で 3 型以上）で使う部品と、使わない型の名前。型の表の列には出さず、表の前の文にまとめる。"""
    pats = _live(ui, ui.patterns)
    need = max(3, -(-len(pats) * 5 // 6))
    out = []
    for pid in _live(ui, ui.parts):
        lack = [s(p.get("name")) for p in pats.values() if pid not in map(s, as_list(p.get("parts")))]
        if len(pats) - len(lack) >= need:
            out.append((pid, lack))
    return out


def ui_common_lead(m: Model) -> str:
    ui = ui_model(m)
    names = [f"{s(ui.parts[pid].get('name'))}（{'・'.join(lack) + 'を除く' if lack else 'すべての型'}）" for pid, lack in _widely_used(ui)]
    return f"次の部品はほとんどの型で使うので、表の列には型ごとに違う部品だけを示す。{'、'.join(names)}。" if names else ""


def _used_screens(m: Model, ids: list) -> str:
    """部品を使う画面。ほとんどの画面で使う部品は、数と使わない画面で示す（全画面の名前を並べない）。"""
    total = list(m.screen_details)
    lack = [i for i in total if i not in set(ids)]
    if len(total) > 5 and len(ids) >= len(total) * 0.8:
        if not lack:
            return f"全 {len(total)} 画面"
        tail = f"\n（{'・'.join(m.name(i) for i in lack)}を除く）" if len(lack) <= 5 else ""
        return f"全 {len(total)} 画面のうち {len(ids)} 画面{tail}"
    return _screen_names(m, ids)


def ui_blocks(m: Model) -> list[tuple[str, list[tuple[str, float, str]], list[list]]]:
    """画面の型・共通部品・書式・見た目の方針の表。[(見出し, 列, 行)]。行の無い表は出さない。"""
    ui = ui_model(m)
    if not ui.exists:
        return []
    used = {r["id"]: r["screens"] for r in UIP.uses(m.screen_details, ui.doc, m.openapi)}
    widely = {pid for pid, _ in _widely_used(ui)}
    out = []
    pats = []
    for pid, p in _live(ui, ui.patterns).items():
        areas = " → ".join(s(a) for a in as_list(p.get("areas")))
        slots = "・".join(SLOT_NAMES.get(s(x), "追加の区画") for x in as_list(p.get("slots")))
        parts = "・".join(s(x.get("name")) for x in ui.pattern_parts(pid) if s(x.get("id")) not in widely | set(ui.retired))
        pats.append([s(p.get("name")), "\n".join(x for x in (areas, slots and f"差し込む区画: {slots}", s(p.get("use"))) if x) or "—",
                     parts or "—", _screen_names(m, used.get(pid, [])), pid])
    out.append(("画面の型", [("型", 22, "text"), ("区画の並びと使う場面", 46, "text"), ("型ごとに違う部品" if widely else "使う部品", 30, "text"),
                          ("使う画面", 24, "text"), ("ID", 8, "id")], pats))
    parts = [[s(p.get("name")), _rule_lines(p) or "—", _default_text(p.get("defaults") or {}),
              _used_screens(m, used.get(pid, [])), pid] for pid, p in _live(ui, ui.parts).items()]
    out.append(("共通部品", [("部品", 22, "text"), ("決め事", 46, "text"), ("既定の値", 30, "text"), ("使う画面", 24, "text"), ("ID", 8, "id")], parts))
    fmts = [[s(f.get("name")), s(f.get("format"))] for f in as_list(ui.doc.get("formats")) if isinstance(f, dict)]
    out.append(("書式", [("項目の種類", 22, "text"), ("表し方", 100, "text")], fmts))
    out.append(("見た目の方針", [("項目", 22, "text"), ("方針", 100, "text")], _style_rows(m)))
    out.append(("色と寸法", [("種類", 14, "text"), ("名前", 18, "text"), ("値", 24, "text"), ("使う所", 46, "text")], _token_rows(ui)))
    acc = ui.doc.get("accessibility") if isinstance(ui.doc.get("accessibility"), dict) else {}
    out.append(("使いやすさの基準", [("項目", 22, "text"), ("内容", 100, "text")],
                [[label, s(acc.get(k))] for k, label in (("target", "目標"), ("basis", "根拠")) if s(acc.get(k))]))
    out.append(("文字と地の対比", [("組", 30, "text"), ("使う所", 30, "text"), ("明るさの比", 12, "short"), ("基準", 14, "short"),
                            ("判定", 10, "short")], _contrast_text_rows(ui)))
    return [b for b in out if b[2]]


def ui_message_rows(m: Model) -> list[list]:
    ui = ui_model(m)
    used = {r["id"]: r["screens"] for r in UIP.uses(m.screen_details, ui.doc, m.openapi)}
    return [[str(k), s(x.get("text")), s(x.get("kind")), s(x.get("when")) or "—", s(x.get("code")) or "—",
             _screen_names(m, used.get(cid, [])), cid] for k, (cid, x) in enumerate(ui.live.items(), 1)]


# ---------------------------------------------------------------- 一覧の表（HTML と Excel で同じ列）
def _fn_summary(m: Model, f: dict) -> str:
    fr = m.fr.get(s(f.get("id"))) or {}
    return s(f.get("summary") or fr.get("description") or "→".join(s(x if not isinstance(x, dict) else x.get("step")) for x in as_list(f.get("process"))))


def _link(m: Model, kind: str, rid, text: str | None = None):
    p = m.item_file(kind, rid)
    return Link(text or posixpath.basename(p), p) if p else "—"


NAMES_PER_LINE = 20   # 1 行に 1 つで並べる名前の数の上限。超えると 1 つのセルが Excel の行の高さの上限（409pt）に届く


def name_list(names: list[str]) -> str:
    """セルに並べる名前。ふだんは 1 行に 1 つ、多いときは「・」でつなぐ。"""
    return ("\n" if len(names) <= NAMES_PER_LINE else "・").join(names)


def _names(m: Model, ids) -> str:
    return name_list([m.name(i) for i in as_list(ids) if s(i)])


def _prev_screens(m: Model, sid: str) -> list[str]:
    return [s(x.get("id")) for x in m.items("screens") if sid in [s(n) for n in as_list(x.get("next"))]]


def _screen_type(m: Model, sc: dict) -> str:
    return s(sc.get("type") or (m.fr_screens.get(s(sc.get("id"))) or {}).get("type"))


def _fk(a: dict) -> tuple[str, str]:
    """属性の外部キー（EN-002.customer_code）→ (エンティティの名前, 属性の名前か列)。"""
    v = s(a.get("fk"))
    if not v:
        return "", ""
    en, _, col = v.partition(".")
    return en, col


# ---------------------------------------------------------------- テストの段ごとの仕様書（内部結合 T03・外部結合 T08・総合 T10）
_RECORD = [("結果", 8, "short"), ("確認日", 11, "short"), ("確認者", 12, "text")]
RECORD_COLS = {"it_patterns": _RECORD, "xt_patterns": _RECORD + [("相手の確認者", 12, "text")], "st_steps": _RECORD}
LEVEL_VIEWS = ("it_links", "xt_partners", "xt_scenarios", "xt_patterns", "xt_cover", "st_scenarios", "st_steps", "st_cover")


class _LevelRepo:
    """tools/level_cover.py の導き方を、design_books の原本の読み込み（Model）で使うための口。"""

    def __init__(self, m: Model):
        self.m = m
        self.req = {"business-requirements.yaml": m.y.get("req:business-requirements") or {}, "test-plan.yaml": m.y.get("req:test-plan") or {}}

    def d(self, name: str) -> dict:
        return self.m.y.get(name.removesuffix(".yaml")) or {}


def _level_rows(m: Model, level: str) -> list[dict]:
    import level_cover
    return [r for r in level_cover.derive(_LevelRepo(m)) if r["level"] == level]


def _cover_cell(m: Model, r: dict, stem: str) -> str:
    if r["excluded"]:
        return f"外した（{r['excluded']}）"
    names = {s(t.get("id")): s(t.get("name")) for t in m.items(stem) + (m.levels()["外部結合"] if stem == "external-tests" else [])}
    hit = [f"{names.get(c.split()[0], c)}（No.{list_no(c.split()[0])}）" for c in r["covered_by"]]
    unc = [f"{names.get(c, c)}（No.{list_no(c)}。両方を含むが、通るかは未確認）" for c in r.get("unconfirmed") or [] if c not in r["covered_by"]]
    out = "\n".join(dict.fromkeys(hit + unc))
    if not out and r.get("optional"):
        return "要らない（メニューの行き来）" if r["kind"] == "画面の遷移" else "要らない（渡す業務のデータが無い）"
    return out or "無い（足す候補）"


def level_rows(m: Model, view: str) -> tuple[list, list, str]:
    note = ""
    if view == "it_links":
        cols = [("区分", 18, "text"), ("つながり", 34, "text"), ("ID", 22, "id"), ("つなぎを申告した内部結合テスト", 36, "text")]
        rows = [[r["kind"], r["label"], r["target"], _cover_cell(m, r, "integration-tests")] for r in _level_rows(m, "内部結合")]
        note = ("つながりは、画面一覧の遷移と、業務フローの機能の受け渡し（順・同じ手順・業務をまたぐ・データの受け渡し）から導いた。"
                "シナリオの名前の列は、パターンにそのつながりを書いた（申告した）もの。手順との照合はしていない。外の相手（外部 IF）は模擬に置き換えて通す。")
        return cols, rows, note
    if view == "xt_partners":
        cols = [("外部 IF", 22, "text"), ("相手のシステム", 26, "text"), ("向き", 6, "short"), ("受け渡しの方式", 24, "text"), ("環境", 14, "short"),
                ("相手の窓口", 20, "text"), ("つなぐ日程", 18, "text"), ("テストのデータ", 26, "text"), ("相手の準備", 28, "text")]
        ifs = {s(i.get("id")): i for i in m.items("interfaces")}
        pts = {s(x.get("interface")): x for x in m.items("external-tests", "partners")}
        rows = []
        for iid, itf in ifs.items():
            pt = pts.get(iid) or {}
            env = s(pt.get("environment")) or "未定"
            if env == "模擬" and s(pt.get("reason")):
                env = f"模擬（{s(pt.get('reason'))}）"
            rows.append([m.ref(iid) or s(itf.get("name")), s(itf.get("partner")) or "—", s(itf.get("direction")) or "—", s(itf.get("method")) or "—",
                         env, s(pt.get("window")) or "未定", s(pt.get("schedule")) or "未定", s(pt.get("data")) or "—", s(pt.get("ready")) or "—"])
        note = "環境は、相手の検証環境・本番の相手・模擬のどれか。模擬は相手が環境を出せないときだけで、理由を添える。未定の行は、相手と決めてからつなぐ。"
        return cols, rows, note
    if view == "xt_scenarios":
        cols = [("No.", 5, "short"), ("シナリオ", 30, "text"), ("通す外部 IF", 26, "text"), ("関わる機能", 28, "text"), ("パターン", 8, "short"), ("ID", 8, "id")]
        rows = [[list_no(t.get("id")), s(t.get("name")), _names(m, t.get("interfaces")) or "—", _names(m, t.get("fn")) or "—",
                 str(len([p for p in t.get("patterns") or [] if isinstance(p, dict)])), s(t.get("id"))] for t in m.levels()["外部結合"]]
        return cols, rows, note
    if view == "xt_patterns":
        cols = [("シナリオ", 22, "text"), ("パターン", 18, "text"), ("観点", 10, "short"), ("前提", 24, "text"), ("手順", 36, "text"), ("入力", 22, "text"),
                ("期待値", 34, "text")]
        rows = []
        for t in m.levels()["外部結合"]:
            for p in [p for p in t.get("patterns") or [] if isinstance(p, dict)]:
                steps = "\n".join(f"{k}. {s(x)}" for k, x in enumerate(as_list(p.get("steps")), 1))
                rows.append([f"{s(t.get('name'))}（No.{list_no(t.get('id'))}）", s(p.get("name") or p.get("id")), s(p.get("aspect")) or "—",
                             s(p.get("precondition") or t.get("precondition")) or "—", steps or "—", lines(p.get("input")) or "—",
                             lines(p.get("expected")) or "（期待値が無い）"])
        import level_cover
        if rows:
            note = level_cover.run_line(_LevelRepo(m)) + "。"
        return cols, rows, note
    if view == "xt_cover":
        cols = [("外部 IF", 24, "text"), ("要る観点", 34, "text"), ("確かめる外部結合テスト", 30, "text"), ("足りない観点", 26, "text")]
        rows = []
        for r in _level_rows(m, "外部結合"):
            lack = "シナリオが無い" if "シナリオ" in r["lack"] else "・".join(r["lack"]) or "なし"
            lack += "".join(f"\n{a}は外した（{w}）" for a, w in (r.get("excluded_aspects") or {}).items())
            rows.append([m.ref(r["target"]) or r["label"], "・".join(r.get("needs") or []), _cover_cell(m, r, "external-tests"),
                         f"外した（{r['excluded']}）" if r["excluded"] else lack])
        note = "要る観点は、外部 IF の設計（受け渡しの方式・形式・エラーの扱い・再送・向き）から導いた。"
        return cols, rows, note
    if view == "st_scenarios":
        cols = [("No.", 5, "short"), ("シナリオ", 30, "text"), ("通す業務フロー", 26, "text"), ("演じる担当", 20, "text"), ("環境", 22, "text"),
                ("総合テストの観点", 28, "text"), ("パターン", 8, "short"), ("ID", 8, "id")]
        bp = {k: s(v.get("name")) for k, v in m.bp.items()}
        rows = [[list_no(t.get("id")), s(t.get("name")), "\n".join(f"{bp.get(s(b), s(b))}" for b in as_list(t.get("processes"))) or "—",
                 m.who(t.get("roles")) or "—", s(t.get("environment")) or "—", lines(t.get("viewpoints")) or "—",
                 str(len([p for p in t.get("patterns") or [] if isinstance(p, dict)]) or 1), s(t.get("id"))] for t in m.items("system-tests")]
        return cols, rows, note
    if view == "st_steps":
        cols = [("シナリオ", 22, "text"), ("パターン", 18, "text"), ("行き着く終わり", 20, "text"), ("No.", 5, "short"), ("業務の手順", 14, "id"),
                ("担当", 14, "text"), ("操作", 34, "text"), ("期待値", 34, "text")]
        rows = []
        for t in m.items("system-tests"):
            for p in [p for p in t.get("patterns") or [] if isinstance(p, dict)] or [t]:
                for k, st in enumerate([x for x in as_list(p.get("steps")) if isinstance(x, dict)], 1):
                    rows.append([f"{s(t.get('name'))}（No.{list_no(t.get('id'))}）", s(p.get("name") or p.get("id")) or "—",
                                 "\n".join(_outcome_name(m, o) for o in as_list(p.get("outcomes"))) or "—", str(k), s(st.get("flow")) or "—",
                                 m.who(st.get("who")) or "—", s(st.get("step")), lines(st.get("expected")) or "（期待値が無い）"])
        return cols, rows, note
    if view == "st_cover":
        cols = [("区分", 16, "text"), ("対象", 36, "text"), ("ID", 18, "id"), ("確かめる総合テスト", 34, "text")]
        rows = [[r["kind"], r["label"], r["target"], _cover_cell(m, r, "system-tests")] for r in _level_rows(m, "総合")]
        note = "対象は、業務要件の業務フローと業務の終わり、総合テストの観点表の観点から導いた。"
        return cols, rows, note
    return [], [], ""


def _outcome_name(m: Model, key) -> str:
    b, _, oc = s(key).partition("#")
    proc = m.bp.get(b) or {}
    res = next((s(o.get("result")) for o in as_list(proc.get("outcomes")) if isinstance(o, dict) and s(o.get("id")) == oc), "")
    return f"{s(proc.get('name')) or b}: {res or oc}"


def view_rows(m: Model, view: str) -> tuple[list[tuple[str, float, str]], list[list], str]:
    """(列 [(見出し, Excel の幅, 種類 text/id/short/link/mark/num)], 行, 表の後ろの注記)。行が無ければ空の並び。"""
    if view in MIG.VIEWS:
        return MIG.view_rows(m, view)
    note = ""
    if view == "ui_messages":
        cols = [("No.", 5, "short"), ("文言", 50, "text"), ("種類", 8, "short"), ("出る場面", 28, "text"), ("エラーのコード", 24, "text"),
                ("使う画面", 24, "text"), ("ID", 10, "id")]
        rows = ui_message_rows(m)
        note = ("同じ場面の知らせは、この一覧の文言を全部の画面で使う。「{…}」の所は画面ごとの言葉を入れる。"
                "画面だけの文言は画面詳細設計書のメッセージにある。")
        return cols, rows, note if rows else ""
    if view == "ui_design":
        cols = [("区分", 14, "text"), ("名前", 22, "text"), ("内容", 80, "text")]
        return cols, [[t, r[0], r[1]] for t, _, rows_ in ui_blocks(m) for r in rows_], ""
    if view == "functions":
        cols = [("No.", 5, "short"), ("機能", 24, "text"), ("業務", 16, "link"), ("処理の概要", 46, "text"), ("使う画面", 24, "text"),
                ("バッチ・API", 22, "text"), ("業務ルール", 20, "text"), (m.set_name("functions", "機能詳細設計書"), 26, "link"),
                (m.set_name("units", "単体テスト仕様書"), 26, "link"), ("ID", 9, "id")]
        ut = {s(g["id"]) for g in m.unit_groups()}
        rows = [[list_no(f.get("id")), s(f.get("name")), m.business_link(f.get("id")), _fn_summary(m, f), _names(m, f.get("screens")),
                 _names(m, as_list(f.get("batches")) + as_list(f.get("apis"))), _names(m, f.get("rules")),
                 _link(m, "functions", f.get("id")), _link(m, "units", f.get("id")) if s(f.get("id")) in ut else "—", s(f.get("id"))]
                for f in m.items("functions")]
    elif view == "businesses":
        cols = [("No.", 5, "short"), ("業務", 20, "text"), ("機能", 30, "text"), ("画面", 30, "text"), ("帳票・バッチ・外部 IF", 30, "text"),
                ("使うエンティティ", 24, "text"), (m.set_name("businesses", "基本設計書"), 28, "link"), ("業務の ID", 9, "short")]
        rows = [[str(k), g["name"], _names(m, g["functions"]) or "—", _names(m, g["screens"]) or "—",
                 _names(m, g["reports"] + g["batches"] + g["interfaces"]) or "—", "\n".join(e for e, _ in m.entities_of(g)) or "—",
                 _link(m, "businesses", g["id"]), g["code"] if g["id"] != g["name"] else "—"]
                for k, g in enumerate(m.businesses(), 1)]
        note = ("業務は要件の業務の単位。名前に「マスタ」を含む業務は画面ごと（医療機関マスタ・商品マスタなど）に分け、ログイン・メニューと業務をまたぐものは「共通」に入れる。"
                "機能・画面ごとの詳しい設計は各行の詳細設計書（機能一覧・画面一覧のリンク）にある。")
    elif view == "batches":
        cols = [("No.", 5, "short"), ("バッチ", 24, "text"), ("起動", 18, "text"), ("入力", 26, "text"), ("出力", 26, "text"),
                ("関わる機能", 24, "text"), (m.set_name("batches", "バッチ詳細設計書"), 26, "link"), ("ID", 8, "id")]
        rows = [[list_no(b.get("id")), s(b.get("name")), s(b.get("trigger")), lines(b.get("input")), lines(b.get("output")),
                 _names(m, b.get("fn")), _link(m, "batches", b.get("id")), s(b.get("id"))] for b in m.items("batches")]
    elif view == "screens":
        cols = [("No.", 5, "short"), ("画面", 24, "text"), ("業務", 16, "link"), ("種類", 12, "text"), ("使う人", 20, "text"), ("載る機能", 28, "text"),
                ("次の画面", 26, "text"), (m.set_name("screens", "画面詳細設計書"), 26, "link"), ("ID", 8, "id")]
        rows = [[list_no(x.get("id")), s(x.get("name")), m.business_link(x.get("id")), _screen_type(m, x), m.who(x.get("roles") or x.get("users")),
                 _names(m, x.get("fn")), _names(m, x.get("next")), _link(m, "screens", x.get("id")), s(x.get("id"))]
                for x in m.items("screens")]
    elif view == "transitions":
        cols = [("No.", 5, "short"), ("画面", 26, "text"), ("行き先の画面", 26, "text"), ("きっかけ", 40, "text"), ("ID", 14, "id")]
        rows, k = [], 0
        for x in m.items("screens"):
            sid = s(x.get("id"))
            evs = [e for e in (m.screen_details.get(sid) or {}).get("events") or [] if isinstance(e, dict)]
            for to in as_list(x.get("next")):
                k += 1
                why = "\n".join(s(e.get("trigger")) for e in evs if s(e.get("next")) == s(to)) or "—"
                rows.append([str(k), m.name(sid), m.name(to), why, f"{sid} → {s(to)}"])
        note = f"きっかけは{m.set_name('screens', '画面詳細設計書')}の動き（ボタン・イベント）から。「—」は画面の詳細に動きがまだ無い遷移。"
    elif view == "reports":
        cols = [("No.", 5, "short"), ("帳票", 24, "text"), ("出し方", 18, "text"), ("主な項目", 40, "text"), ("関わる機能", 24, "text"),
                (m.set_name("reports", "帳票詳細設計書"), 26, "link"), ("ID", 8, "id")]
        rows = [[list_no(r.get("id")), s(r.get("name")), s(r.get("trigger")),
                 "・".join(s(x.get("name") if isinstance(x, dict) else x) for x in as_list(r.get("fields"))),
                 _names(m, r.get("fn")), _link(m, "reports", r.get("id")), s(r.get("id"))] for r in m.items("reports")]
    elif view == "interfaces":
        cols = [("No.", 5, "short"), ("IF", 26, "text"), ("相手", 22, "text"), ("向き", 8, "short"), ("方式", 18, "text"),
                ("頻度", 12, "text"), ("関わる機能", 24, "text"), (m.set_name("interfaces", "IF 詳細設計書"), 26, "link"), ("ID", 8, "id")]
        rows = [[list_no(i.get("id")), s(i.get("name")), s(i.get("partner")), s(i.get("direction")), s(i.get("method")),
                 s(i.get("frequency")), _names(m, i.get("fn")), _link(m, "interfaces", i.get("id")), s(i.get("id"))]
                for i in m.items("interfaces")]
    elif view == "dataflow":
        cols = [("No.", 5, "short"), ("相手", 22, "text"), ("流れ", 22, "text"), ("何を", 30, "text"), ("頻度", 12, "text"),
                ("こちらのデータ", 30, "text"), ("ID", 8, "id")]
        rows = []
        for i in m.items("interfaces"):
            out = s(i.get("direction")) in ("送る", "出力", "out")
            ents = list(dict.fromkeys(s(f.get("to")).split(".")[0] for f in i.get("fields") or [] if isinstance(f, dict) and s(f.get("to"))))
            rows.append([list_no(i.get("id")), s(i.get("partner")), "本システム → 相手" if out else "相手 → 本システム",
                         s(i.get("name")), s(i.get("frequency")), "・".join(ents) or "—", s(i.get("id"))])
    elif view == "apis":
        cols = [("No.", 5, "short"), ("API", 26, "text"), ("操作", 30, "text"), ("受け持つ機能", 26, "text"), ("業務のエラー", 26, "text"),
                ("ID", 9, "id")]
        rows = [[list_no(a["id"]), a["name"], a["op"], _names(m, a["fn"]), "\n".join(map(s, a["errors"])) or "—", a["id"]] for a in m.apis]
        note = no_http_api_note(m)
    elif view == "api_defs":
        cols = [("API", 24, "text"), ("区分", 8, "short"), ("項目", 22, "text"), ("型", 12, "text"), ("必須", 6, "short"), ("説明", 40, "text")]
        rows = []
        for a in m.apis:
            for kind, name, typ, req, desc in api_fields(a["raw"]):
                rows.append([a["name"], kind, name, typ, req, desc])
    elif view == "entities":
        # 論理データモデル（基本設計）: エンティティ・主キー・主題領域・元の概念のエンティティ。列・型・桁は詳細設計のテーブル定義書
        cons = any(m.concepts_of(e) for e in m.entities)
        cols = ([("No.", 5, "short"), ("エンティティ", 22, "text"), ("主題領域", 14, "text"), ("主キー", 20, "text")] +
                ([("概念のエンティティ", 20, "text")] if cons else []) +
                [("状態", 20, "text"), ("作る機能", 26, "text"), (m.set_name("entities", "テーブル定義書"), 28, "link"), ("ID", 9, "id")])
        rows = []
        for e in m.entities:
            st = e.get("states") if isinstance(e.get("states"), dict) else {}
            mk = [m.name(c.get("fn")) for c in m.crud() if s(c.get("entity")) in (s(e.get("name")), s(e.get("id"))) and "C" in s(c.get("ops"))]
            pk = "・".join(s(a.get("name")) for a in e.get("attributes") or [] if isinstance(a, dict) and a.get("pk"))
            con = "\n".join(f"{s((m.concepts.get(c) or {}).get('name')) or c}（{c}）" for c in m.concepts_of(e)) or "—"
            rows.append([list_no(e.get("id")), s(e.get("name")), m.area_of(e)[1], pk or "—"] + ([con] if cons else []) +
                        [(f"{s(st.get('field'))}（遷移 {len(st.get('transitions') or [])}）" if st else "—"),
                         "\n".join(dict.fromkeys(mk)) or "—", _link(m, "entities", e.get("id")), s(e.get("id"))])
        if m.concepts and not cons:
            note = "どのエンティティにも元の概念のエンティティが書かれていない（要件定義のデータモデル（概念）とのつながりが追えない）。"
    elif view == "relations":
        import er_sheets
        cols, rows, note = er_sheets.relation_rows(m)
    elif view == "tables":
        # 物理データモデル（詳細設計）: テーブルの一覧。列・型・桁・キーはテーブル定義書
        cols = [("No.", 5, "short"), ("テーブル", 18, "text"), ("エンティティ", 20, "text"), ("主題領域", 14, "text"), ("列の数", 7, "short"),
                ("主キー", 20, "text"), ("外部キーの参照先", 26, "text"), (m.set_name("entities", "テーブル定義書"), 28, "link"), ("ID", 9, "id")]
        rows = []
        order = m.data_areas()
        std = data_std.load_standard()
        n_hist = 0
        for e in sorted(m.entities, key=lambda e: (order.index(m.area_of(e)), s(e.get("id")))):
            at = data_std.physical_attributes(e, std)
            refs = []
            for a in at:
                en, col = _fk(a)
                if en:
                    tgt = m.entity(en)
                    refs.append(f"{s(a.get('column')) or s(a.get('name'))} → {(s(tgt.get('table')) or s(tgt.get('name'))) if tgt else en}.{col}")
            rows.append([list_no(e.get("id")), s(e.get("table")) or "—", s(e.get("name")), m.area_of(e)[1], str(len(at)),
                         "・".join(s(a.get("column")) or s(a.get("name")) for a in at if a.get("pk")) or "—", "\n".join(refs) or "—",
                         _link(m, "entities", e.get("id")), s(e.get("id"))])
            h = data_std.history_table(e, std)
            if h:   # 履歴テーブルは元のテーブルの次の行（定義は元のテーブルのテーブル定義書の「履歴テーブル」のシート）
                n_hist += 1
                rows.append(["", h["table"], h["name"], m.area_of(e)[1], str(len(h["attributes"]) + len(h["_common"])), "history_no", "—",
                             _link(m, "entities", e.get("id")), s(e.get("id"))])
        com = [s(c.get("name")) for c in std.get("common_columns") or [] if isinstance(c, dict)]
        note = ("並びは主題領域ごと。物理 ER 図も主題領域ごと（1 頁に入りきらないときは頁を分ける）。表の作成の文（DDL）は、この定義から機械で作る（詳細設計の終わり）。"
                f"列の数は、どのテーブルにも付く共通の列 {len(com)} 個（{'・'.join(com)}）を含む。"
                + (f"履歴テーブル {n_hist} 個は、元のテーブルの次の行に置いた（直すたびに直した後の行の写しを足す）。" if n_hist else ""))
    elif view == "crud":
        ents = [s(e.get("name")) for e in m.entities] or list(dict.fromkeys(s(c.get("entity")) for c in m.crud()))
        cols = [("機能", 26, "text")] + [(e, max(8, min(14, 2 * len(e))), "mark") for e in ents]
        fns = list(dict.fromkeys(s(c.get("fn")) for c in m.crud()))
        ops = {(s(c.get("fn")), s(c.get("entity"))): s(c.get("ops")) for c in m.crud()}
        rows = [[m.ref(f)] + [ops.get((f, e), "") for e in ents] for f in fns]
        lack = [e for e in ents if not any("C" in ops.get((f, e), "") for f in fns)]
        note = ("作る（C）機能の無いエンティティ: " + "・".join(lack) + f"（移行・外部 IF で入るなら{m.set_name('interfaces', 'IF 詳細設計書')}に書く）") if lack else "どのエンティティにも作る（C）機能がある。"
    elif view == "modules":
        cols = [("No.", 5, "short"), ("モジュール", 18, "text"), ("層", 12, "text"), ("依存する先", 22, "text"), ("主なクラス", 26, "text"),
                ("受け持つ機能", 30, "text"), ("ID", 8, "id")]
        rows = [[list_no(x.get("id")), s(x.get("name")), LAYER_NAMES.get(s(x.get("layer")), s(x.get("layer"))), _names(m, x.get("depends_on")) or "—",
                 "・".join(s(c.get("name")) for c in x.get("classes") or [] if isinstance(c, dict)),
                 "\n".join(m.name(f.get("id")) for f in m.items("functions") if s(f.get("module")) == s(x.get("id"))) or "—", s(x.get("id"))]
                for x in m.items("modules")]
        placed = [container_names(m.y.get("architecture"), x) for x in m.items("modules")]
        if len({n for names in placed for n in names} & known_containers(m.y.get("architecture"))) > 1:   # 入る先が 1 つだけ・書いていない案件は、列を出さない
            cols.insert(2, ("構成要素", 16, "text"))
            for r, names in zip(rows, placed):
                r.insert(2, name_list(names) or "—")
    elif view == "classes":
        cols = [("モジュール", 18, "text"), ("クラス", 20, "text"), ("種類", 12, "text"), ("業務の言葉", 24, "text")]
        gl = {s(t.get("id")): s(t.get("term") or t.get("name")) for t in m.items("req:glossary")}
        rows = [[s(x.get("name")), s(c.get("name")), s(c.get("kind")), gl.get(s(c.get("term")), s(c.get("term"))) or "—"]
                for x in m.items("modules") for c in x.get("classes") or [] if isinstance(c, dict)]
    elif view == "arch_containers":
        cols = [("構成要素", 20, "text"), ("技術", 22, "text"), ("受け持ち", 50, "text")]
        rows = [[s(c.get("label") or c.get("name")), s(c.get("tech")), s(c.get("responsibility"))] for c in m.items("architecture", "containers")]
    elif view == "arch_crosscutting":
        cols = [("項目", 18, "text"), ("決め事", 70, "text")]
        rows = [[s(c.get("topic")), s(c.get("decision")) or "TBD"] for c in m.items("architecture", "crosscutting")]
    elif view == "arch_protection":   # 異常とデータの保護（オーナー指摘 2026-12-21。tools/func_design.py）
        cols = [("No.", 5, "short"), ("項目", 16, "text"), ("方式", 12, "text"), ("どの処理で使うか（基準）", 34, "text"), ("決め事", 50, "text"),
                ("使う処理の例", 26, "text"), ("ID", 8, "id")]
        rows = [[list_no(x.get("id")), s(x.get("topic")), s(x.get("method")) or "—", s(x.get("when")) or "—", s(x.get("decision")) or "TBD",
                 lines(x.get("applies")) or "—", s(x.get("id"))] for x in m.items("architecture", "data_protection")]
    elif view == "arch_sizing":
        cols = [("項目", 24, "text"), ("値", 24, "text"), ("根拠の非機能要件", 36, "text")]
        rows = [[s(c.get("item")), s(c.get("value")), _names(m, c.get("nf")) or "—"] for c in m.items("architecture", "sizing")]
    elif view == "adr":
        cols = [("No.", 5, "short"), ("決めること", 22, "text"), ("背景", 34, "text"), ("選択肢", 26, "text"), ("決定", 30, "text"),
                ("結果", 30, "text"), ("ID", 9, "id")]
        rows = [[list_no(a.get("id")), s(a.get("title")), s(a.get("context")), lines(a.get("options")), s(a.get("decision")),
                 s(a.get("consequences")), s(a.get("id"))] for a in m.items("architecture") if s(a.get("id")).startswith("ADR")]
    elif view == "tech_stack":
        cols = [("層", 14, "text"), ("技術", 26, "text"), ("版", 10, "short"), ("状態", 8, "short"), ("非機能要件", 28, "text"), ("ID", 8, "id")]
        rows = [[s(t.get("layer")), s(t.get("choice")), s(t.get("version")) or "—", s(t.get("status")), _names(m, t.get("nf")) or "—",
                 s(t.get("id"))] for t in m.items("tech-stack")]
    elif view == "it_scenarios":
        cols = [("No.", 5, "short"), ("シナリオ", 28, "text"), ("種類", 10, "short"), ("またぐ機能", 30, "text"), ("画面", 24, "text"),
                ("外部 IF", 20, "text"), ("パターン", 8, "short"), ("ID", 8, "id")]
        rows = [[list_no(t.get("id")), s(t.get("name")), s(t.get("kind")), _names(m, t.get("fn")), _names(m, t.get("screens")) or "—",
                 _names(m, t.get("interfaces")) or "—", str(len([p for p in t.get("patterns") or [] if isinstance(p, dict)])), s(t.get("id"))]
                for t in m.levels()["内部結合"]]
    elif view == "it_patterns":
        cols = [("シナリオ", 22, "text"), ("パターン", 18, "text"), ("前提", 26, "text"), ("手順", 40, "text"), ("入力", 24, "text"),
                ("期待値", 34, "text")]
        rows = []
        for t in m.levels()["内部結合"]:
            for p in t.get("patterns") or []:
                if isinstance(p, dict):
                    steps = "\n".join(f"{k}. {s(x)}" for k, x in enumerate(as_list(p.get("steps")), 1))
                    rows.append([f"{s(t.get('name'))}（No.{list_no(t.get('id'))}）", s(p.get("name") or p.get("id")),
                                 s(p.get("precondition") or t.get("precondition")) or "—", steps or "—", lines(p.get("input")) or "—",
                                 lines(p.get("expected")) or "（期待値が無い）"])
    elif view == "it_gherkin":
        cols = [("受け入れのシナリオ", 34, "text"), ("種類", 10, "short"), ("関わる機能", 26, "text"), ("確かめる結合テスト", 30, "text")]
        rows = []
        its = m.levels()["内部結合"]
        for sc in m.features:
            kinds = [t for t in sc["tags"] if t in ("@api", "@e2e")]
            if not kinds or any(t in ("@外部結合", "@総合") for t in sc["tags"]):   # 外部結合・総合の段のシナリオはその段の仕様書
                continue
            fns = [t[1:] for t in sc["tags"] if t.startswith("@FN-")]
            hit = [t for t in its if sc["name"] in [s(x) for x in as_list(t.get("scenarios"))]]
            rows.append([sc["name"], "・".join({"@api": "API", "@e2e": "画面"}[k] for k in kinds), _names(m, fns) or "—",
                         "\n".join(f"{s(t.get('name'))}（No.{list_no(t.get('id'))}）" for t in hit) or "対応なし（足す候補）"])
        note = "受け入れのシナリオは、自動テストで使う形（Gherkin）で書いてある。種類は、画面をまたいで確かめるもの（画面）と API をまたいで確かめるもの（API）。"
    elif view in LEVEL_VIEWS:
        cols, rows, note = level_rows(m, view)
    elif view in ("mig_map", "mig_unmapped"):   # データ移行の対応表（tools/mig_design.py。オーナー 2026-12-20 昼）
        sets = {s(x.get("id")): x for x in m.items("migration-design", "sets")}
        maps = m.items("migration-mapping")

        def new_of(r):
            e = m.entity(r.get("entity"))
            if not e:
                return "—", "—"
            a = next((a for a in e.get("attributes") or [] if isinstance(a, dict) and s(r.get("attr")) in (s(a.get("column")), s(a.get("name")))), None)
            return s(e.get("name")), (f"{s(a.get('name'))}（{s(a.get('column'))}）" if a and s(a.get("column")) else s(r.get("attr")) or "—")
        if view == "mig_map":
            cols = [("No.", 5, "short"), ("まとまり", 18, "text"), ("いまの表", 12, "text"), ("いまの項目", 20, "text"),
                    ("新しいエンティティ", 16, "text"), ("新しい属性", 20, "text"), ("変換のルール", 34, "text"), ("既定値", 16, "text"),
                    (m.set_name("migration_tools", "移行ツール詳細設計書"), 24, "link"), ("ID", 9, "id")]
            rows = []
            rules_of = {s(x.get("id")): x for x in m.items("migration-design", "rules")}
            codes_of = {s(x.get("id")): x for x in m.items("migration-design", "codes")}
            for k, r in enumerate(maps, 1):
                en, at = new_of(r)
                old = s(r.get("old_name")) + (f"（{s(r.get('old_field'))}）" if s(r.get("old_field")) else "")
                tool = next((t for t in m.items("migration-design", "tools")
                             if s(t.get("kind")) == "変換" and s(r.get("set")) in [s(x) for x in as_list(t.get("sets"))]), None)
                refs = [s((by.get(x) or {}).get("name")) for by, key in ((rules_of, "rules"), (codes_of, "codes")) for x in map(s, as_list(r.get(key)))]
                refs = [x for x in refs if x and x not in s(r.get("rule"))]   # 名前で示す（ID は出さない）
                rule = s(r.get("rule")) or ("対応しない: " + s(r.get("unmapped")) if s(r.get("unmapped")) else "—")
                rule += f"（{'・'.join(refs)}）" if refs and rule != "—" else ""
                rows.append([str(k), s((sets.get(s(r.get("set"))) or {}).get("name")) or s(r.get("set")), s(r.get("old_table")) or "—", old or "—",
                             en, at, rule, s(r.get("default")) or "—",
                             _link(m, "migration_tools", tool.get("id")) if tool else "—", s(r.get("id"))])
            note = "1 行 = いまの項目 1 つ。新しい属性が「—」の行は、行き先がまだ無い（対応しない項目の章に理由）。変換のルールの詳しい手順は" + m.set_name("migration_tools", "移行ツール詳細設計書") + "にある。"
        else:
            cols = [("No.", 5, "short"), ("まとまり", 18, "text"), ("いまの表", 12, "text"), ("いまの項目", 22, "text"),
                    ("扱い", 60, "text"), ("ID", 9, "id")]
            rows = [[str(k), s((sets.get(s(r.get("set"))) or {}).get("name")) or s(r.get("set")), s(r.get("old_table")) or "—",
                     s(r.get("old_name")) or s(r.get("old_field")) or "—", s(r.get("unmapped")), s(r.get("id"))]
                    for k, r in enumerate([r for r in maps if s(r.get("unmapped"))], 1)]
    else:
        return [], [], f"知らない表の種類: {view}"
    return cols, rows, note


def container_names(architecture, module: dict) -> list[str]:
    """モジュールの container の欄 → 方式設計書 1 章の構成要素の名前（短い名前があればそれ）。表に無い名前は書いたまま（spec_check の D26）。"""
    rows = (architecture or {}).get("containers") if isinstance(architecture, dict) else None
    shown = {s(c.get(k)): s(c.get("label") or c.get("name")) for c in rows or [] if isinstance(c, dict) for k in ("name", "label") if s(c.get(k))}
    return list(dict.fromkeys(shown.get(s(v), s(v)) for v in as_list(module.get("container")) if s(v)))


def known_containers(architecture) -> set[str]:
    """方式設計書 1 章の構成要素の、表に出す名前。列の数はこの中の名前だけで数える（打ち間違いで列を出さない）。"""
    rows = (architecture or {}).get("containers") if isinstance(architecture, dict) else None
    return {s(c.get("label") or c.get("name")) for c in rows or [] if isinstance(c, dict) and s(c.get("label") or c.get("name"))}


API_VIEWS = ("apis", "api_defs")   # API 一覧の 2 つの章


def no_http_api(m: Model) -> bool:
    """HTTP の API が無い案件（architecture.yaml の http_api: false で、操作も無い）。API 一覧の章は「該当なし」。"""
    arch = m.y.get("architecture") or {}
    return arch.get("http_api") is False and not m.apis


def no_http_api_note(m: Model) -> str:
    """HTTP の API が無い案件の API 一覧の 1 文。取り決めのファイル（agreement）があるつなぎが 1 つ以上あるときだけ出す。
    CSV の受け渡しと夜間の処理だけの案件に「HTTP のほかの方式でやり取りする」と書くと、事実と合わないことがある。"""
    if not no_http_api(m) or not any(agreement_pairs(m, i) for i in m.items("interfaces")):
        return ""
    listed = re.sub(r"（.*?）", "", str((m.view_doc.get("interfaces") or {}).get("name") or "外部 IF 一覧")).strip()
    return ("このシステムの API は HTTP のほかの方式でやり取りする。"
            f"一覧は「{listed}」、項目は「{m.set_name('interfaces', 'IF 詳細設計書')}」に示す。")


NONE_HERE = "該当なし"   # HTTP の API が無い案件の一覧の、空の行
AGREEMENT_CHECK = "取り決めのファイルが変わるたびに、項目の対応の表と見比べる"


def agreement_pairs(m: Model, i: dict) -> list[tuple[str, str]]:
    """IF の概要に足す 2 行。interfaces.yaml の agreement（取り決めのファイル）があるつなぎだけ（方式の名前からは推し量らない）。"""
    a = i.get("agreement")
    if not isinstance(a, dict) or not s(a.get("file")).strip():
        return []
    people_ids = {s(x.get("id")) for x in m.items("req:stakeholders")}   # 居ない関係者の番号は客先の文書に出さない（spec_check の D5）
    version, owner = s(a.get("version")), m.who([x for x in as_list(a.get("owner")) if not s(x).startswith("SH-") or s(x) in people_ids])
    value = pathlib.PurePosixPath(s(a.get("file"))).name + (f" {version}" if version else "") + (f"（{owner}が管理）" if owner else "")
    return [("取り決めのファイル", value), ("設計書との照合", s(a.get("check")) or AGREEMENT_CHECK)]


LAYER_NAMES = {"domain": "業務の中心", "application": "処理の流れ", "adapter": "外とのつなぎ", "infrastructure": "基盤", "ui": "画面"}


def api_fields(op: dict) -> list[tuple[str, str, str, str, str]]:
    """OpenAPI の操作 → [(区分, 項目, 型, 必須, 説明)]。入力（引数・本文）・出力（200 番台）・業務のエラー。"""
    out = []
    for p in op.get("parameters") or []:
        if isinstance(p, dict):
            sch = p.get("schema") or {}
            out.append(("入力", s(p.get("name")), s(sch.get("type")), "○" if p.get("required") else "", s(p.get("description"))))

    def props(sch: dict, kind: str):
        req = set(as_list(sch.get("required")))
        for k, v in (sch.get("properties") or {}).items():
            v = v if isinstance(v, dict) else {}
            out.append((kind, s(v.get("title") or k), s(v.get("type")), "○" if k in req else "", s(v.get("description"))))
    body = ((op.get("requestBody") or {}).get("content") or {})
    for c in body.values():
        if isinstance(c, dict):
            props(c.get("schema") or {}, "入力")
    for code, r in (op.get("responses") or {}).items():
        if str(code).startswith("2") and isinstance(r, dict):
            for c in (r.get("content") or {}).values():
                if isinstance(c, dict):
                    props(c.get("schema") or {}, "出力")
    for e in as_list(op.get("x-error-codes")):
        out.append(("エラー", s(e), "", "", "業務のエラー（単体テストの出どころ）"))
    return out


# ---------------------------------------------------------------- HTML（一覧の章）
def _href(target: str, at: str) -> str:
    rel = posixpath.relpath(target, posixpath.dirname(at) or ".")
    return urllib.parse.quote(rel)


def view_html(m: Model, view: str, at: str) -> str:
    """一覧の章の表。名前が主で、ID は右端の細い列。個別の設計書はファイルへのリンク。ID のセルに id="id-…" を付ける。"""
    if view == "ui_design":   # 型・部品・書式・見た目の方針の 4 つの表
        blocks = ui_blocks(m)
        if not blocks:
            return '<p class="empty">この章はまだ書いていない</p>'
        lead = ui_common_lead(m)
        return "".join(f"<h3>{html.escape(t)}</h3>" + (f"<p>{html.escape(lead)}</p>" if t == "画面の型" and lead else "")
                       + _table_html(cols, rows, f"v-{view}-{k}", t, at) for k, (t, cols, rows) in enumerate(blocks, 1))
    cols, rows, note = view_rows(m, view)
    if not rows and not (view in API_VIEWS and no_http_api(m)):   # HTTP の API が無い案件は、見出しと「該当なし」の表を出す
        return '<p class="empty">この章はまだ書いていない</p>'
    out = _table_html(cols, rows, f"v-{view}", view_title(m, view), at)
    if not rows:   # 見出しの下に、全部の列をまたぐ 1 行
        out = out.replace("</table>", f'<tbody class="rec"><tr><td class="c-text" colspan="{len(cols)}">{NONE_HERE}</td></tr></tbody></table>', 1)
    if note:
        out += f'<p class="fig-note">{html.escape(note)}</p>'
    return out


def _table_html(cols, rows, tid: str, title: str, at: str) -> str:
    esc = html.escape
    kinds = {"text": "c-text", "id": "c-id", "short": "c-short", "link": "c-mid", "mark": "c-short", "num": "c-num"}
    head = "".join(f'<th class="{kinds.get(k, "c-text")}" scope="col">{esc(h)}</th>' for h, _, k in cols)
    body = []
    for r in rows:
        tds = []
        for (h, _, k), v in zip(cols, r):
            lab = f' data-label="{esc(h)}"'
            if isinstance(v, Link):
                inner = f'<a href="{esc(_href(v.target, at))}">{esc(v.text)}</a>' if v.target else esc(v.text)
            else:
                t = cell_text(v)
                inner = esc(t).replace("\n", "<br>") if t else '<span class="nil">—</span>'
            ida = f' id="id-{esc(cell_text(v))}"' if k == "id" and id_shapes.WORDED_RE.fullmatch(cell_text(v)) else ""
            tds.append(f'<td class="{kinds.get(k, "c-text")}"{ida}{lab}>{inner}</td>')
        body.append('<tbody class="rec"><tr>' + "".join(tds) + "</tr></tbody>")
    n = len(rows)
    filt = ""
    if n > 12:
        filt = (f'<div class="tbar"><label>表の中を絞り込む <input type="search" data-filter="{esc(tid)}" placeholder="名前・ID"></label>'
                f'<span class="count" id="{esc(tid)}-n" aria-live="polite">{n} 件</span></div>')
    return (f'{filt}<div class="table-wrap{" tall" if n > 12 else ""}" tabindex="0" role="region" aria-label="{esc(title)}（{n} 件）">'
            f'<table class="rt" id="{esc(tid)}"><thead><tr>{head}</tr></thead>{"".join(body)}</table></div>')


def view_title(m: Model, view: str) -> str:
    d = m.view_doc.get(view) or {}
    p = next((p for p in d.get("parts") or [] if isinstance(p, dict) and p.get("view") == view), {})
    return str(p.get("name") or view)


# ---------------------------------------------------------------- Excel（表紙・目次・番号つきのシート）
class Book:
    """1 冊の Excel。表紙（この文書について・位置づけ・目次）を先頭に、番号つきのシートを順に足す。
    シートの名前は「1.概要」、1 行目の見出しは「1. 概要」で、表紙の目次の項目と同じ文字にする。"""
    COVER_COLS = (20, 34, 56)   # 表紙の 3 列の幅（項目・値・値の続き）。狭く刷りたい文書は子のクラスで変える
    SOURCE_WIDTH = 88           # 「出典と生成」のシートの幅
    COVER_SCALE = 0.576         # 表紙を A4 縦の横 1 頁に収めたときの縮み（本物の Excel 16.0 で 10pt が 5.76pt に刷れた。幅 110）

    def __init__(self, title: str, cover: list[tuple[str, str]], about: list[tuple[str, str]], position: str):
        from openpyxl import Workbook
        self.wb = Workbook()
        ST.excel_workbook(self.wb)
        self.title, self.cover, self.about, self.position = title, cover, about, position
        self.toc: list[tuple[str, str, str]] = []   # (目次の文字, シート名, 何が書いてあるか)
        self.chapter = 0
        self.cover_ws = self.wb.active
        self.cover_ws.title = TOC_SHEET
        self.drawings: dict = {}   # シート名 → system_flow.Drawing（保存した後に部品を足す）
        self.scales: dict = {}     # シート名 → (印刷の縮尺 %, 用紙)。図の字の大きさを決めて刷るシート（er_sheets）

    def _new(self, name: str, lead: str, sub: int = 0):
        """sub は 1 つの章を何枚かに分けるときの枝番（1 始まり。1 枚目で章の番号が進む）。"""
        if sub <= 1:
            self.chapter += 1
        n = f"{self.chapter}-{sub}" if sub else str(self.chapter)
        label = f"{n}. {name}"
        sheet = re.sub(r"[\[\]:*?/\\]", "", f"{n}.{name}")[:31].rstrip("'")   # シートの名前は ' で終われない
        ws = self.wb.create_sheet(sheet)
        self.toc.append((label, sheet, lead))
        ST.excel_title(ws.cell(row=1, column=1, value=label))
        return ws, lead

    def table(self, name: str, lead: str, cols: list[tuple[str, float, str]], rows: list[list], note: str = "",
              base: str = "", freeze: bool = True, sub: int = 0, whole: str = "") -> None:
        """表のシート。1 行目 見出し・2 行目 冒頭の文・4 行目 表の見出し・5 行目から本体。base は deliverables/ からのこのブックのパス（リンクを相対にする）。"""
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
        ws, lead = self._new(name, lead, sub)
        whole = "" if rows else whole   # 行が無いとき、全部の列をまたいで出す字（先頭の細い列に入れると折り返す）
        if not rows:
            rows = [["" if whole else EMPTY] + [""] * (len(cols) - 1)]
        widths = DL.number_widths(ws, [(h, w) for h, w, _ in cols], [[cell_text(v) for v in r] for r in rows])
        cols = [(h, w, kind) for (h, _, kind), w in zip(cols, widths)]
        if len(cols) == 2:
            rows = _split_tall(ws, rows, cols[1][1])
        for j, (h, w, _) in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
            ws.cell(row=4, column=j, value=h)
        if len(cols) > 1:   # 見出しは表の幅いっぱい（隣の空のセルへはみ出さない）
            ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(cols))
        self._lead(ws, lead, len(cols))
        for i, r in enumerate(rows, 5):
            for j, v in enumerate(r, 1):
                kind = cols[j - 1][2]
                c = ws.cell(row=i, column=j, value=cell_text(v) or None)
                if c.data_type == "f":   # 「=」で始まる文を数式にしない
                    c.data_type = "s"
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if kind in ("mark", "short") else None)
                if isinstance(v, Link) and v.target:
                    _hyperlink(c, v.target, base)
        last = 4 + len(rows)
        id_col = next((j for j, c in enumerate(cols, 1) if c[2] == "id"), None)
        ST.excel_table(ws, 4, 1, last, len(cols), id_col=id_col)
        for j, (_, _, kind) in enumerate(cols, 1):   # 列の見出しと値の寄せをそろえる: 数の列は値が字（未集計など）でも右、区分の列は中央
            if kind == "num":
                for i in range(4, last + 1):
                    c = ws.cell(row=i, column=j)
                    c.alignment = Alignment(wrap_text=True, vertical=c.alignment.vertical, horizontal="right", indent=1)
            elif kind in ("mark", "short"):
                c = ws.cell(row=4, column=j)
                c.alignment = Alignment(wrap_text=True, vertical=c.alignment.vertical, horizontal="center")
        for row in ws.iter_rows(min_row=5, max_row=last, max_col=len(cols)):   # 右寄せの値と、右隣の左寄せの字が 1 つの語に見えないように余白を取る
            for c in row:
                if c.alignment.horizontal == "right":
                    c.alignment = Alignment(wrap_text=True, vertical=c.alignment.vertical, horizontal="right", indent=1)
        for i in range(5, last + 1):   # リンクは藍の下線（表の体裁の後で）
            for j, v in enumerate(rows[i - 5], 1):
                if isinstance(v, Link) and v.target:
                    f = ws.cell(row=i, column=j).font
                    ws.cell(row=i, column=j).font = Font(name=f.name, sz=f.sz, color=ST.color("indigo"), underline="single")
        ws.auto_filter.ref = f"A4:{get_column_letter(len(cols))}{last}"
        DL.fit_rows(ws, 5, last)
        if whole:
            ws.cell(row=5, column=1, value=whole).alignment = Alignment(vertical="top", horizontal="center")
            ws.merge_cells(start_row=5, end_row=5, start_column=1, end_column=len(cols))
        if note:   # 1 行の高さの上限に入らない長い注は、次の行に続ける（切れて読めない額を作らない）
            size = ST.pt("note", "excel")
            most = int((DL.MAX_ROW_PT - DL.PAD_PT) / (size * DL.LINE))
            lines = DL.hard_wrap(note, sum(w for _, w, _ in cols[:8]) * 0.85).split("\n")
            for k in range(0, len(lines), most):
                at, chunk = last + 2 + k // most, lines[k:k + most]
                ST.excel_note(ws.cell(row=at, column=1, value="\n".join(chunk)))
                ws.merge_cells(start_row=at, end_row=at, start_column=1, end_column=min(len(cols), 8))
                ws.row_dimensions[at].height = DL.row_height_pt(len(chunk), size)
        DL.print_setup(ws, (4, 4), {"orientation": "landscape", "fit_width": True}, freeze="A5" if freeze else None)

    def system_flow(self, name: str, lead: str, pages, cols: list[tuple[str, float]], rows: list[list]) -> None:
        """システム化業務フローのシート: 上に図（図形。tools/system_flow.py の頁を縦に並べる。pages は、図の上の行の高さを受けて頁の並びを返す関数）、下に図の手順と同じ番号の対の表。"""
        from openpyxl.styles import Alignment
        from openpyxl.utils import get_column_letter
        from openpyxl.worksheet.pagebreak import Break

        import system_flow as SF
        ws, lead = self._new(name, lead)
        cols = list(zip((h for h, _ in cols), DL.number_widths(ws, cols, [[cell_text(v) for v in r] for r in rows], paper="A3")))
        for j, (h, w) in enumerate(cols, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=len(cols))
        self._lead(ws, lead, len(cols))
        ws.row_dimensions[1].height, ws.row_dimensions[3].height = 24.0, 8.0
        y = 24.0 + ws.row_dimensions[2].height + 8.0
        draw = SF.Drawing(ST.color("ink"), ST.color("indigo"), ST.color("indigo_light"), ST.color("rule"), ST.font())
        r, row_h, gap = 4, SF.ROW_PT, 3.0
        for page in pages(y):
            if r > 4:
                ws.row_breaks.append(Break(id=r - 1))
            n, start = SF.sheet_rows(page["h"]), len(draw.items)
            draw.page(page, 2.0, y + gap)
            draw.tie(start, r, n, len(cols), (0.0, y + gap, max(SF.SHEET_W, page["right"] + 2.0), n * row_h - 2 * gap), gap)
            for i in range(r, r + n):
                ws.row_dimensions[i].height = row_h
            r += n
            y += n * row_h
        self.drawings[ws.title] = draw
        ws.row_breaks.append(Break(id=r - 1))
        head = r
        for j, (h, _) in enumerate(cols, 1):
            ws.cell(row=head, column=j, value=h)
        for i, row in enumerate(rows, head + 1):
            for j, v in enumerate(row, 1):
                c = ws.cell(row=i, column=j, value=cell_text(v) or None)
                c.alignment = Alignment(wrap_text=True, vertical="top", horizontal="center" if j == 1 else None)
        last = head + max(len(rows), 1)
        ST.excel_table(ws, head, 1, last, len(cols))
        DL.fit_rows(ws, head + 1, last)
        # 図の字（10pt）を縮めずに印刷する: A3 の横にし、余白を狭める（A4 では表の幅に合わせて図も半分ほどに縮む）
        for side in ("left", "right", "top", "bottom"):
            setattr(ws.page_margins, side, 0.5)
        DL.print_setup(ws, None, {"orientation": "landscape", "paper": "A3", "fit_width": True}, freeze=None)

    def stacked(self, name: str, lead: str, blocks: list[tuple[str, list[tuple[str, float, str]], list[list]]], sub: int = 0) -> None:
        """1 枚のシートに、見出しの付いた表を縦に並べる（画面の型と共通部品の章）。列の幅はいちばん列の多い表で決め、
        列の少ない表は最後の列を右端まで結合する。"""
        from openpyxl.styles import Alignment, Font
        from openpyxl.utils import get_column_letter
        ws, lead = self._new(name, lead, sub)
        blocks = blocks or [("", [("区分", 16, "text"), ("内容", 80, "text")], [])]   # 原本の無い案件もシートの形はそろえる
        ncol = max(len(c) for _, c, _ in blocks)
        widest = next(c for _, c, _ in blocks if len(c) == ncol)
        widths = DL.number_widths(ws, [(h, w) for h, w, _ in widest], [[cell_text(v) for v in r] for _, _, rs in blocks for r in rs])
        widest = [(h, w, kind) for (h, _, kind), w in zip(widest, widths)]
        for j, (_, w, _) in enumerate(widest, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=ncol)
        self._lead(ws, lead, ncol)
        r = 4
        spans: list[tuple[int, int]] = []   # 表ごとの（見出しの行, 最後の行）
        for title, cols, rows in blocks:
            c = ws.cell(row=r, column=1, value=title or None)
            c.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("indigo"))
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=ncol)
            head = r + 1
            for i, row in enumerate([[h for h, _, _ in cols]] + (rows or [[EMPTY] + [""] * (len(cols) - 1)])):
                y = head + i
                for j, v in enumerate(row, 1):
                    cell = ws.cell(row=y, column=j, value=cell_text(v) or None)
                    cell.alignment = Alignment(wrap_text=True, vertical="top")
            last = head + max(len(rows), 1)
            if len(cols) < ncol:
                for y in range(head, last + 1):
                    ws.merge_cells(start_row=y, end_row=y, start_column=len(cols), end_column=ncol)
            ST.excel_table(ws, head, 1, last, ncol, id_col=len(cols) if cols[-1][2] == "id" else None)
            DL.fit_rows(ws, head, last)
            spans.append((r, last))
            r = last + 2
        DL.print_setup(ws, None, {"orientation": "landscape", "fit_width": True}, freeze="A4")
        _break_before(ws, spans)

    def kv(self, name: str, lead: str, pairs: list[tuple[str, object]], base: str = "", sub: int = 0) -> None:
        """項目と内容の 2 列のシート（概要など。文で読む項目）。後に図と表のシート（extras）を足すときは sub=1（章の 1 枚目）。"""
        self.table(name, lead, [("項目", 20, "label"), ("内容", 84, "text")], [[k, v] for k, v in pairs], base=base, freeze=False, sub=sub)
        ws = self.wb[self.toc[-1][1]]
        for i in range(5, ws.max_row + 1):   # 項目の列は見出しの色（項目と内容の表）
            ST.excel_label(ws.cell(row=i, column=1))
        DL.fit_rows(ws, 5, ws.max_row)

    def items(self, name: str, lead: str, groups: list[tuple[str, list[tuple]]], sub: int = 0) -> None:
        """1 件を 1 行にする項目と内容のシート。groups = [(項目, 行の並び)]。行は ("full", 文)・("no", 番号, 文)・("pair", 見出し, 内容)。
        項目の名前は全部の行に書く（2 行目からは薄い字。doc_style.excel_repeat_labels）。改行はスライドの決まり（line_breaks.wrap）。
        1 行の高さの上限（409pt）を超える文は、番号と見出しを付けない続きの行に分ける。"""
        from openpyxl.styles import Alignment
        from openpyxl.utils import get_column_letter
        ws, lead = self._new(name, lead, sub)
        for j, w in enumerate(ITEM_WIDTHS, 1):
            ws.column_dimensions[get_column_letter(j)].width = w
        ws.merge_cells("A1:D1")
        self._lead(ws, lead, len(ITEM_WIDTHS), most=DL.ITEM_LEAD)
        ws["A4"], ws["B4"] = "項目", "内容"
        ws.merge_cells("B4:D4")
        size = float(ST.excel_fonts()[0].sz)
        most = int((DL.MAX_ROW_PT - DL.PAD_PT) / (size * DL.LINE))
        r, spans, marks = 5, [], []
        for label, rows in groups:
            top = r
            for kind, *parts in rows or [("full", EMPTY)]:
                cells = []   # 列のかたまりごとの (左の列, 右の列, 行に分けた中身)
                for (c1, c2, per), text in zip(DL.ITEM_PARTS[kind], parts):
                    text = str(text) if str(text).strip() else EMPTY
                    width = DL.text_width_pt(ws, sum(ITEM_WIDTHS[c1 - 1:c2]), 0 if per is None else ST.excel_pad())
                    lines = [str(text)] if per is None else _item_lines(text, per)
                    cells.append((c1, c2, _row_chunks(lines, [DL.text_lines(x, width, size) for x in lines], most)))
                for k in range(max(len(chunks) for _, _, chunks in cells)):
                    high = 1
                    for c1, c2, chunks in cells:
                        text, n = chunks[k] if k < len(chunks) else ([], 0)
                        cell = ws.cell(row=r, column=c1, value="\n".join(text) or None)
                        if cell.data_type == "f":   # 「=」で始まる文を数式にしない
                            cell.data_type = "s"
                        if c2 > c1:
                            ws.merge_cells(start_row=r, end_row=r, start_column=c1, end_column=c2)
                        high = max(high, n)
                    ws.row_dimensions[r].height = DL.row_height_pt(high, size)
                    if kind == "no":
                        marks.append(r)
                    r += 1
            ws.cell(row=top, column=1, value=label)
            spans.append((top, r - 1))
        ST.mark_items(ws)
        ST.excel_table(ws, 4, 1, r - 1, len(ITEM_WIDTHS), label_col=True, kind="items")
        for i in range(5, r):
            for c in range(2, len(ITEM_WIDTHS) + 1):
                ws.cell(row=i, column=c).alignment = Alignment(wrap_text=True, vertical="top", horizontal="left", indent=ST.excel_pad())
        # 項目の列は列の幅が狭くても内容の列と同じ字下げにする（字が枠の線に寄らないように）
        ws["A4"].alignment = Alignment(wrap_text=True, vertical="center", horizontal="left", indent=ST.excel_pad())
        for i in range(5, r):
            ws.cell(row=i, column=1).alignment = Alignment(wrap_text=True, vertical="top", horizontal="left", indent=ST.excel_pad())
        for i in marks:
            ws.cell(row=i, column=2).alignment = Alignment(wrap_text=True, vertical="top", horizontal="center")
        for top, last in spans:
            ST.excel_repeat_labels(ws, top, last)
        DL.print_setup(ws, (4, 4), {"orientation": "landscape", "fit_width": True}, freeze="A5")

    def extras(self, items: list[tuple]) -> None:
        """直前の項目と内容のシート（kv の sub=1）の後に、言葉の説明を補う図と表を 1 つ 1 枚のシートで足す
        （("figure", 見出し, PNG, (幅, 高さ), シートの名前) / ("table", 見出し, [(項目, 内容)], シートの名前)）。

        印刷タイトルはシートに 1 つだけなので、1 枚に積むと続きの頁の列の見出しが違う表のものになるか、無くなる。"""
        if not items:
            return
        import io

        from openpyxl.drawing.image import Image as XLImage
        from openpyxl.styles import Font
        names = [it[4] if it[0] == "figure" else it[3] for it in items]
        after = None   # 図のシートの下に書く「表は次のシート」の行（次のシートを作ってから書く）
        for i, it in enumerate(items):
            sub = i + 2
            if it[0] == "table":
                self.table(names[i], f"{it[1]}。", [("ID・名前", 20, "label"), ("内容", 84, "text")], [[k, v] for k, v in it[2]], sub=sub)
            else:
                ws, lead = self._new(names[i], "機能仕様の処理の流れを図で示す。", sub=sub)
                ws.column_dimensions["A"].width = 20
                ws.column_dimensions["B"].width = 84
                ws.merge_cells("A1:B1")
                self._lead(ws, lead, 2)
                c = ws.cell(row=4, column=1, value=it[1])
                c.font = Font(name=ST.font(), sz=ST.pt("body", "excel"), bold=True, color=ST.color("indigo"))
                ws.merge_cells("A4:B4")
                # 行の並びは画像の有無に依らず決める（大きさ it[3] は字体なしで計算した値。字体の無い CI でも中身を合わせる）
                img = None
                if it[2]:
                    try:
                        img = XLImage(io.BytesIO(it[2]))
                    except MemoryError:
                        raise
                    except Exception:   # 画像を読めない（Pillow が無い等）ときは載せない（文と表は残る）
                        img = None
                size = it[3] or (img and (img.width, img.height))
                r = 5
                if size:
                    w, h = size
                    k = min(1.0, 760 / w)
                    if img is not None:
                        img.width, img.height = int(w * k), int(h * k)
                        ws.add_image(img, "A5")
                    r = DL.hold_rows(ws, 5, h * k)
                after = (ws, r)
                DL.print_setup(ws, None, {"orientation": "portrait", "fit_width": True})
                ws.page_setup.fitToHeight = 1   # 図は 1 頁に収める（頁をまたぐと図が切れる）
                continue
            if after:
                ws, r = after
                label, sheet, _ = self.toc[-1]
                c = ws.cell(row=r, column=1, value=f"表は次のシート「{label}」にある。")
                ST.excel_note(c)
                ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
                _hyperlink(c, sheet_ref(sheet), "")
                after = None

    def sections(self, name: str, lead: str, blocks: list[tuple[str, list[tuple[str, object]]]], base: str = "") -> None:
        """節を縦に並べるシート（業務の基本設計書の機能: 機能ごとの節）。1 節 = 見出しの行（節の名前）＋ 項目と内容の行。"""
        from openpyxl.styles import Alignment, Font
        ws, lead = self._new(name, lead)
        ws.column_dimensions["A"].width = 20
        ws.column_dimensions["B"].width = 84
        ws.merge_cells(start_row=1, end_row=1, start_column=1, end_column=2)
        self._lead(ws, lead, 2)
        r = 4
        for title, pairs in blocks or [(EMPTY, [])]:
            pairs = _split_tall(ws, pairs, 84)
            head = r
            ws.cell(row=r, column=1, value=title)
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
            r += 1
            for k, v in pairs:
                ws.cell(row=r, column=1, value=k)
                c = ws.cell(row=r, column=2, value=cell_text(v) or None)
                c.alignment = Alignment(wrap_text=True, vertical="top")
                if isinstance(v, Link) and v.target:
                    _hyperlink(c, v.target, base)
                r += 1
            ST.excel_table(ws, head, 1, r - 1, 2, label_col=True)
            for rr in range(head + 1, r):
                v = pairs[rr - head - 1][1]
                if isinstance(v, Link) and v.target:
                    f = ws.cell(row=rr, column=2).font
                    ws.cell(row=rr, column=2).font = Font(name=f.name, sz=f.sz, color=ST.color("indigo"), underline="single")
            DL.fit_rows(ws, head, r - 1)
            r += 1
        DL.print_setup(ws, None, {"orientation": "portrait", "fit_width": True})

    def _lead(self, ws, lead: str, ncol: int, most: float | None = None) -> None:
        from openpyxl.styles import Alignment
        width = max(60.0, sum(ws.column_dimensions[c].width or 9 for c in "ABCDEFGH"[:max(1, min(ncol, 8))]))
        text = DL.hard_wrap(lead, min(width * 0.9, most or width))
        c = ws.cell(row=2, column=1, value=text)
        c.alignment = Alignment(wrap_text=True, vertical="top")
        ws.merge_cells(start_row=2, end_row=2, start_column=1, end_column=max(1, min(ncol, 8)))
        ws.row_dimensions[2].height = DL.row_height_pt(text.count("\n") + 1, ST.pt("body", "excel"))

    def finish(self, path: pathlib.Path, today: str, note: str, lay: dict | None = None, items: list | None = None) -> None:
        import render_forms
        render_forms.source_sheet(self.wb, note, {"date": today}, items, self.SOURCE_WIDTH)   # 改版履歴（render が入れた行）と出典と生成
        extra = [n for n in ("改版履歴", "出典と生成") if n in self.wb.sheetnames]
        self._cover(extra)
        render_forms.finish_book(self.wb, lay or {})
        self._before_save()
        for name, (scale, paper) in self.scales.items():
            import er_sheets
            er_sheets.page_setup(self.wb[name], scale, paper)
        self.wb.properties.creator = self.wb.properties.lastModifiedBy = render_forms.GENERATOR
        self.wb.properties.created = self.wb.properties.modified = render_forms.stamp(today)
        self.wb.properties.title = self.title
        path.parent.mkdir(parents=True, exist_ok=True)
        self.wb.save(path)
        if self.drawings:
            import system_flow
            system_flow.add_drawings(path, self.drawings)
        render_forms.fix_zip(path, render_forms.stamp(today))

    def _before_save(self) -> None:
        """行の高さと紙の向きが決まった後、保存の前に足す直し（冊の種類ごと）。"""

    def _cover(self, extra: list[str]) -> None:
        from openpyxl.styles import Alignment, Font
        ws = self.cover_ws
        wa, wb_, wc = self.COVER_COLS
        ws.column_dimensions["A"].width = wa
        ws.column_dimensions["B"].width = wb_
        ws.column_dimensions["C"].width = wc
        ST.excel_title(ws.cell(row=1, column=1, value=self.title))
        ws.merge_cells("A1:C1")   # 見出しは表の幅いっぱい（隣の空のセルへはみ出さない）
        r = 3
        top = r
        for k, v in self.cover:
            ws.cell(row=r, column=1, value=k)
            ws.cell(row=r, column=2, value=v)
            ws.merge_cells(start_row=r, end_row=r, start_column=2, end_column=3)
            r += 1
        if r > top:   # 表紙に書く項目が無い本には、表も線も無い
            ST.excel_table(ws, top, 1, r - 1, 3, label_col=True, head=False)
        r += 1
        sections = [("この文書について", self.about), ("この文書の位置づけ", [("位置づけ", self.position)] if self.position else [])]
        for head, pairs in sections:
            if not pairs:
                continue
            ST.excel_title(ws.cell(row=r, column=1, value=head))
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=3)
            r += 1
            first = r
            for k, v in pairs:
                ws.cell(row=r, column=1, value=k)
                ws.cell(row=r, column=2, value=DL.hard_wrap(v, round((wb_ + wc) * 86 / 90)))
                ws.merge_cells(start_row=r, end_row=r, start_column=2, end_column=3)
                r += 1
            ST.excel_table(ws, first, 1, r - 1, 3, label_col=True, head=False)
            DL.fit_rows(ws, first, r - 1, [1, 2])
            r += 1
        ST.excel_title(ws.cell(row=r, column=1, value="目次"))
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=3)
        toc_top = r
        r += 1
        head = r
        for j, h in enumerate(("番号と名前", "", "何が書いてあるか"), 1):
            ws.cell(row=r, column=j, value=h or None)
        ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
        r += 1
        for label, sheet, lead in self.toc + [(n, n, {"改版履歴": "版ごとの日付・改版した所・変更の概要・改版者・レビュー者・承認者",
                                                       "出典と生成": "この文書の元になる資料と更新日"}.get(n, "")) for n in extra]:
            c = ws.cell(row=r, column=1, value=label)
            _hyperlink(c, sheet_ref(sheet), "")
            ws.merge_cells(start_row=r, end_row=r, start_column=1, end_column=2)
            d = ws.cell(row=r, column=3, value=DL.hard_wrap(_first_sentence(lead), round(wc * 54 / 56)))
            d.alignment = Alignment(wrap_text=True, vertical="top")
            r += 1
        ST.excel_table(ws, head, 1, r - 1, 3)
        DL.fit_rows(ws, head + 1, r - 1, [1, 3])
        for rr in range(head + 1, r):
            f = ws.cell(row=rr, column=1).font
            ws.cell(row=rr, column=1).font = Font(name=f.name, sz=f.sz, color=ST.color("indigo"), underline="single")
        DL.fit_rows(ws, 3, top + len(self.cover) - 1, [1, 2])
        DL.print_setup(ws, None, {"orientation": "portrait", "fit_width": True}, freeze="A2")   # 目次が長くても文書の名前が見えるように
        # 目次の最後の 1〜2 行だけが次の頁に送られ、ほぼ白紙の頁になる崩れを止める（入るなら目次ごと次の頁から始める）
        DL.settle_rows(ws)
        DL.keep_block(ws, toc_top, r - 1, DL.page_room_pt(ws, self.COVER_SCALE))


# 1 件 1 行のシート（Book.items）の列の幅（項目・番号・見出し・内容）。行の形ごとの列と 1 行の字数は doc_layout.ITEM_PARTS（検査も使う）
ITEM_WIDTHS = (17.5, 5.25, 24.5, 68.25)   # 紙の幅に合わせて印刷するので、合計を大きくすると紙の字が小さくなる


def _item_lines(text: str, per: float) -> list[str]:
    """1 件の文を行にする。原本の折り返しが残した「。」の後の空白は落とす。折った所のほかの空白は前の行の末尾に残す。"""
    return [x for para in str(text).split("\n") for x in LB.wrap_keeping_urls(re.sub(r"。[ 　]+", "。", para.strip()), per)]


def _row_chunks(lines: list[str], counts: list[int], most: int) -> list[tuple[list[str], int]]:
    """行の並びを、描いたときの行数 counts の合計が most 以下のかたまりにする。切るのはなるべく「。」で終わる行の後。"""
    out, start = [], 0
    while start < len(lines):
        end, used = start, 0
        while end < len(lines) and used + counts[end] <= most:
            used += counts[end]
            end += 1
        end = max(end, start + 1)
        if end < len(lines):
            end = next((e for e in range(end, start, -1) if lines[e - 1].rstrip(LB.CLOSE_BR).endswith("。")), end)
        out.append((lines[start:end], sum(counts[start:end])))
        start = end
    return out


def _split_tall(ws, rows: list, width: float) -> list:
    """項目と内容の行のうち、内容が Excel の行の高さの上限（409pt）を超えるものを、改行の所で「（続き）」の行に分ける（超えた分は画面でも紙でも切れる）。"""
    size = ST.pt("table", "excel")
    room = DL.text_width_pt(ws, width, 1)
    most = int((DL.MAX_ROW_PT - DL.PAD_PT) / (size * DL.LINE))
    out = []
    for row in rows:
        k, v = row
        text = "" if isinstance(v, Link) else cell_text(v)
        if DL.text_lines(text, room, size) <= most:
            out.append(row)
            continue
        part, used, parts = [], 0, []
        for para in text.split("\n"):
            n = DL.text_lines(para, room, size)
            if part and used + n > most:
                parts.append("\n".join(part))
                part, used = [], 0
            part.append(para)
            used += n
        parts.append("\n".join(part))
        out += [[k if i == 0 else f"{cell_text(k)}（続き）", x] for i, x in enumerate(parts)]
    return out


def sheet_ref(sheet: str) -> str:
    """同じブックのシートへのリンク先。名前の中の ' は 2 つ重ねる（重ねないと、リンクの式として正しくない）。"""
    return "#'" + sheet.replace("'", "''") + "'!A1"


def _hyperlink(c, target: str, base: str) -> None:
    """セルのリンク。# で始まれば同じブックのシート（location）、それ以外は deliverables/ からのパスを、このブックからの相対にする。"""
    from openpyxl.worksheet.hyperlink import Hyperlink
    if target.startswith("#"):
        c.hyperlink = Hyperlink(ref=c.coordinate, location=target[1:])
    else:
        c.hyperlink = posixpath.relpath(target, posixpath.dirname(base) or ".")


def _first_sentence(t: str) -> str:
    t = s(t)
    k = t.find("。")
    return t[:k + 1] if k >= 0 else t


def toc_mismatches(path: pathlib.Path) -> list[str]:
    """表紙の目次の項目と、各シートの 1 行目の見出しが合わないもの（番号つきのシート）。"""
    from openpyxl import load_workbook
    wb = load_workbook(str(path))
    if TOC_SHEET not in wb.sheetnames:
        return ["表紙が無い"]
    ws = wb[TOC_SHEET]
    toc = {}
    for row in ws.iter_rows():
        for c in row:
            if c.hyperlink is not None and c.hyperlink.location:
                sheet = c.hyperlink.location.split("!")[0].strip("'")
                toc[sheet] = str(c.value)
    out = []
    for name in wb.sheetnames:
        if not re.match(r"^\d+(-\d+)?\.", name):
            continue
        a1 = str(wb[name].cell(row=1, column=1).value or "")
        if name not in toc:
            out.append(f"シート「{name}」が目次に無い")
        elif toc[name] != a1:
            out.append(f"シート「{name}」の見出し「{a1}」が目次の「{toc[name]}」と違う")
    return out


# ---------------------------------------------------------------- 文書の冒頭（この文書について・位置づけ）
def about_pairs(d: dict) -> list[tuple[str, str]]:
    return doc_map.about_sentences(d)


def partner(d: dict) -> str:
    """関連の図に出ない文書の代わりの箱（個別の設計書は一覧、map_with はその文書）。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    return str(ea.get("list") or d.get("map_with") or "")


def position_of(m: Model, d: dict, map_model: dict | None) -> str:
    """位置づけの文。関連の図に出ない個別の設計書は、一覧の位置づけを借りて「一覧の 1 行ごとの設計書」と書く。"""
    mm = map_model or {}
    if d["id"] in (mm.get("docs") or {}):
        return "".join(t for t in doc_map.position_text(mm, d["id"]) if not t.startswith("図の"))
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    lid = partner(d)
    lst = next((x for x in m.catalog.get("documents") or [] if isinstance(x, dict) and x.get("id") == lid), None)
    if not lst:
        return ""
    head = (f"この文書は、{d.get('phase') or lst.get('phase') or ''}で{lst['name']}の 1 行ごとに作る個別の設計書である（1 件 1 ファイル）。" if ea.get("list") else
            f"この文書は、{lst['name']}と組で使う{d.get('phase') or lst.get('phase') or ''}の成果物である。成果物一覧の関連の図では{lst['name']}の箱にまとめて示す。")
    # 自分のつながり（目録の feeds）があれば先に言う。無い向きは書かない（一覧の側が受け渡しする）
    prev, nxt = doc_map.neighbors(mm, d["id"]) if mm.get("links") else ([], [])
    say = lambda xs: "、".join(x["name"] + (f"（{x['what']}）" if x["what"] else "") for x in xs)
    head += (f"この文書は、{say(prev)}を受けて作る。" if prev else "") + (f"この文書の内容は、{say(nxt)}へ引き継ぐ。" if nxt else "")
    # 一覧の位置づけの文は一覧を主語にする（「この文書」のままだと個別の設計書のことに読める）
    rest = [t.replace("この文書", lst["name"]).replace("内容は、", f"{lst['name']}の内容は、") for t in doc_map.position_text(mm, lst["id"]) if not t.startswith("図の")] \
        if lst["id"] in (mm.get("docs") or {}) else []
    return head + ("".join(rest) if rest else "")


def _break_before(ws, spans: list[tuple[int, int]]) -> None:
    """縦に並べた表が頁の途中で切れると見出しの行が消えるので、入りきらない表の見出しの前で頁を改める。"""
    from openpyxl.worksheet.pagebreak import Break
    landscape = ws.page_setup.orientation == "landscape"
    a3 = str(ws.page_setup.paperSize) == str(ws.PAPERSIZE_A3)
    long_side, short_side = (1191, 842) if a3 else (842, 595)
    page = (short_side if landscape else long_side) - (ws.page_margins.top + ws.page_margins.bottom) * 72
    scale = min(1.0, DL.printable_width_pt(ws, landscape, a3) / DL.used_width_pt(ws))
    room = page / scale * 0.95

    def height(a: int, b: int) -> float:
        return sum(ws.row_dimensions[y].height or 15 for y in range(a, b + 1))

    used = height(1, spans[0][0] - 1) if spans else 0.0
    for title, last in spans:
        need = height(title, last + 1)
        if used + need > room and title != spans[0][0]:
            ws.row_breaks.append(Break(id=title - 1))
            used = 0.0
        used += need


UI_LONG = 20   # これより行（折り返した後）の多い表は 1 枚のシートにする（見出しの行を頁で繰り返せるのは、1 枚に 1 表のとき）


def _wrapped_lines(cols: list, rows: list[list]) -> int:
    """表を印刷したときのおよその行数。全角 1 字は列の幅 2 つ分。"""
    return sum(max(sum(max(1, -(-len(line) * 2 // int(cols[i][1]))) for line in str(v).split("\n"))
                   for i, v in enumerate(row[:len(cols)])) for row in rows)


def ui_sheets(bk: Book, m: Model, part: dict, rel: str) -> None:
    """画面の型と共通部品の章の Excel。型・部品などの長い表は 1 枚ずつ（番号は 3-1・3-2）、短い表は 1 枚に縦に並べる。"""
    name, lead = str(part["name"]), str(part.get("lead") or "")
    blocks = ui_blocks(m)
    long_ = [b for b in blocks if b[0] in ("画面の型", "共通部品") or _wrapped_lines(b[1], b[2]) > UI_LONG]
    short = [b for b in blocks if b not in long_]
    if not long_:
        bk.stacked(name, lead, short)
        return
    for k, (title, cols, rows) in enumerate(long_, 1):
        text = "\n".join(x for x in (lead if k == 1 else "", ui_common_lead(m) if title == "画面の型" else "") if x)
        bk.table(title, text, cols, rows, base=rel, sub=k)
    if short:
        bk.stacked("書式と見た目の決め", "画面の書式・見た目の方針・使いやすさの基準を示す。", short, sub=len(long_) + 1)


# ---------------------------------------------------------------- 一覧の Excel（xlsx: design）
def list_book(m: Model, d: dict, path: pathlib.Path, rel: str, today: str, ver: str, map_model: dict | None = None,
              project_name: str = "") -> list[str]:
    """一覧の文書の Excel（章ごとのシート。HTML の章と同じ番号と名前）。rel は deliverables/ からのこのファイルのパス。"""
    parts = [p for p in d.get("parts") or [] if isinstance(p, dict) and p.get("view")]
    if not any(view_rows(m, str(p["view"]))[1] or (p["view"] in API_VIEWS and no_http_api(m)) for p in parts):
        return [f"{d['name']}の Excel: 元になる原本が無い（作らなかった）"]
    bk = Book(d["name"], [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    for p in parts:
        if p["view"] == "legacy_rules" and MIG.rule_sheets(bk, m, p, rel):   # 現行の業務ルールは業務ごとに 1 シート
            continue
        if p["view"] == "ui_design":
            ui_sheets(bk, m, p, rel)
            continue
        name, lead = str(p["name"]), str(p.get("lead") or "")
        if p["view"] in ("relations", "tables"):   # 主題領域ごとの ER 図のシート（図と表）を先に
            import er_sheets
            if er_sheets.area_sheets(bk, m, p["view"], rel):
                name, lead = er_sheets.TABLE_NAMES[p["view"]], er_sheets.TABLE_LEADS[p["view"]]
        cols, rows, note = view_rows(m, str(p["view"]))
        if p["view"] in RECORD_COLS:   # テストの時に記入する列（成績）
            cols = cols + RECORD_COLS[p["view"]]
            rows = [r + [""] * len(RECORD_COLS[p["view"]]) for r in rows]
        bk.table(name, lead, cols, rows, note=note, base=rel, whole=NONE_HERE if p["view"] in API_VIEWS and no_http_api(m) else "")
    bk.finish(path, today, f"本表（{d['name']}）は、基本設計と詳細の設計の内容から作った。個別の設計書はリンクの列から開く。")
    return []


# ---------------------------------------------------------------- 個別の設計書（each）
def _pairs_fn(m: Model, f: dict) -> list[tuple[str, object]]:
    fr = m.fr.get(s(f.get("id"))) or {}
    return [("機能", s(f.get("name"))), ("業務", m.business_link(f.get("id"))), ("処理の概要", _fn_summary(m, f) or "—"), ("使う人", m.who(fr.get("roles")) or "—"),
            ("モジュール", m.ref(f.get("module")) or "—"), ("機能一覧", f"No.{list_no(f.get('id'))}（ID {s(f.get('id'))}）")]


def _io_rows(v) -> list[list]:
    out = []
    for k, x in enumerate(as_list(v), 1):
        if isinstance(x, dict):
            out.append([str(k), s(x.get("name")), s(x.get("type")) or "—", "○" if x.get("required") else "", s(x.get("from") or x.get("to") or x.get("note")) or "—"])
        else:
            out.append([str(k), s(x), "—", "", "—"])
    return out


RULE_RE = re.compile(id_shapes.of("RL"))


def fn_book(m: Model, f: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    fid = s(f.get("id"))
    bk = Book(f"{d['name']}　{s(f.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                  ("対象", m.ref(fid)), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この機能が何をするかを示す。手順は 3 の処理、決まりは 5 の業務ルールにある。", _pairs_fn(m, f), base=rel)
    io_cols = [("No.", 5, "short"), ("項目", 30, "text"), ("型", 14, "text"), ("必須", 6, "short"), ("受け取り元・渡し先", 40, "text")]
    bk.table("入力", f"この機能が受け取るものを示す。画面の項目は{m.set_name('screens', '画面詳細設計書')}の項目定義にある。", io_cols, _io_rows(f.get("input")), base=rel)
    steps = []
    for k, x in enumerate(as_list(f.get("process")), 1):
        t = s(x.get("step") if isinstance(x, dict) else x)
        rl = RULE_RE.findall(t) + ([s(x.get("rule"))] if isinstance(x, dict) and x.get("rule") else [])
        steps.append([str(k), re.sub(rf"（{id_shapes.of('RL')}）|\({id_shapes.of('RL')}\)", "", t), "\n".join(m.ref(r) for r in dict.fromkeys(rl)) or "—"])
    bk.table("処理", "この機能が行う手順を順に示す。業務ルールの列は、その手順で当てはめる決まり（詳しくはシート「5. 業務ルール」）である。",
             [("No.", 5, "short"), ("手順", 60, "text"), ("業務ルール", 30, "text")], steps, base=rel)
    bk.table("出力", "この機能が作るもの・返すものを示す。", io_cols, _io_rows(f.get("output")), base=rel)
    rrows = []
    for rid in as_list(f.get("rules")):
        r = m.rules.get(s(rid)) or {}
        for x in r.get("rules") or []:
            if isinstance(x, dict):
                rrows.append([m.name(rid), s(x.get("id")), s(x.get("when")), s(x.get("then"))])
        if not r:
            rrows.append([m.name(rid), "—", "（決定表がまだ無い）", "—"])
    bk.table("業務ルール", "この機能が当てはめる決まりを決定表で示す。1 行が 1 つの規則で、単体テストは規則ごとに 1 つ以上作る。",
             [("業務ルール", 22, "text"), ("規則", 6, "short"), ("条件", 44, "text"), ("結果", 36, "text")], rrows, base=rel)
    b = FD.backend_of(f)
    brows = [[str(k), s(st.get("kind")), s(st.get("what")), FD.step_target(m, st) or "—",
              FD.protection_names(m, st.get("protection")) or "—", s(st.get("detail")) or "—", s(st.get("on_error")) or "—"]
             for k, st in enumerate(FD.steps_of(f), 1)]
    note = "。".join(x for x in (f"トランザクションの範囲: {s(b.get('transaction'))}" if s(b.get("transaction")) else "",
                                 "異常とデータの保護: " + FD.protection_names(m, b.get("protection")).replace("\n", "・") if as_list(b.get("protection")) else "",
                                 f"二重登録の防止: {s(b.get('idempotency'))}" if s(b.get("idempotency")) else "") if x)
    bk.table("バックエンドの処理", "サーバーの側で行う処理を段の順に示す（入力の検査 → 業務ルール → 計算 → データの更新 → 外部 IF → 結果の返し方）。"
             "基本設計書は段の順・更新するテーブルと順・トランザクションの範囲・使う保護の決め事までを決め、この表は段ごとの条件・更新のキー・"
             "失敗したときの扱いまでを決める。表の下にトランザクションの範囲と保護の方式がある。",
             [("No.", 5, "short"), ("段", 10, "short"), ("何をするか", 36, "text"), ("対象", 22, "text"), ("排他・保護", 20, "text"),
              ("条件・キー（詳しく）", 36, "text"), ("失敗したとき", 28, "text")], brows, note=note, base=rel)
    urows = []
    for kind, ids in (("画面", f.get("screens")), ("バッチ", f.get("batches")), ("API", f.get("apis"))):
        for i in as_list(ids):
            urows.append([kind, m.ref(i), _link(m, {"画面": "screens", "バッチ": "batches"}.get(kind, ""), i) if kind != "API" else "API 一覧の定義"])
    bk.table("使う画面とバッチ", "この機能を動かす画面・バッチ・API を示す。設計書の列から、それぞれの設計書を開く。",
             [("種類", 8, "short"), ("名前", 40, "text"), ("設計書", 34, "link")], urows, base=rel)
    crows = []
    for c in m.crud():
        if s(c.get("fn")) == fid:
            e = m.entity(c.get("entity"))
            ops = s(c.get("ops"))
            crows.append([s(c.get("entity"))] + ["●" if k in ops else "" for k, _ in OPS]
                         + [_link(m, "entities", e.get("id")) if e else "（定義が無い）"])
    bk.table("使うエンティティ", "この機能がどのデータを作る・読む・更新する・消すかを示す（CRUD マトリックスのこの機能の行）。",
             [("エンティティ", 24, "text")] + [(n, 7, "mark") for _, n in OPS] + [(m.set_name("entities", "テーブル定義書"), 34, "link")], crows, base=rel)
    erows = [[s(e.get("code")), s(e.get("when")), s(e.get("message")), s(e.get("action")) or "—"]
             for e in f.get("errors") or [] if isinstance(e, dict)]
    have = {r[0] for r in erows}
    for a in m.apis:
        if a["id"] in [s(x) for x in as_list(f.get("apis"))]:
            erows += [[s(c), f"{a['name']}の業務のエラー", "—", "—"] for c in a["errors"] if s(c) not in have]
    bk.table("エラー", f"この機能が返すエラーと、そのときの扱いを示す。メッセージの文言は{m.set_name('screens', '画面詳細設計書')}のメッセージと合わせる。",
             [("コード", 16, "text"), ("起きるとき", 40, "text"), ("メッセージ", 34, "text"), ("扱い", 30, "text")], erows, base=rel)
    fr = m.fr.get(fid) or {}
    req = []
    if fr:
        req.append(["機能要件", s(fr.get("name") or fr.get("label")), "システム要件定義書", f"No.{list_no(fid)}"])
    for b in as_list(fr.get("br")):
        req.append(["業務要件", m.name(b), "業務要件定義書", f"No.{list_no(b)}"])
    for n in as_list(f.get("nf")) + as_list(fr.get("nf")):
        req.append(["非機能要件", m.name(n), "システム要件定義書", f"No.{list_no(n)}"])
    bk.table("関わる要件", f"この機能の元になった要件を示す。要件が変わったら、この{d['name']}と業務の{m.set_name('businesses', '基本設計書')}を見直す。",
             [("区分", 12, "text"), ("名前", 44, "text"), ("文書", 22, "text"), ("No.", 8, "short")], req, base=rel)
    bk.finish(path, today, "この文書の元になる資料は、機能一覧・業務ルール（決定表）・CRUD マトリックス・API の定義・機能要件である。")


def batch_book(m: Model, b: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    bk = Book(f"{d['name']}　{s(b.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                  ("対象", m.ref(b.get("id"))), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "このバッチがいつ動き、何をするかを示す。", [("バッチ", s(b.get("name"))), ("起動", s(b.get("trigger")) or "—"),
                                                             ("処理の概要", s(b.get("summary")) or "—"), ("関わる機能", m.refs(b.get("fn")) or "—")], base=rel)
    io_cols = [("No.", 5, "short"), ("項目", 30, "text"), ("型", 14, "text"), ("必須", 6, "short"), ("受け取り元・渡し先", 40, "text")]
    bk.table("入力", "このバッチが読むものを示す。", io_cols, _io_rows(b.get("input")), base=rel)
    bk.table("処理", "このバッチが行う手順を順に示す。",
             [("No.", 5, "short"), ("手順", 80, "text")], [[str(k), s(x)] for k, x in enumerate(as_list(b.get("process")), 1)], base=rel)
    bk.table("出力", "このバッチが作るものを示す。", io_cols, _io_rows(b.get("output")), base=rel)
    er = [[s(e.get("when")), s(e.get("action"))] for e in b.get("errors") or [] if isinstance(e, dict)]
    if s(b.get("rerun")):
        er.append(["再実行", s(b.get("rerun"))])
    bk.table("エラーと再実行", "失敗したときの扱いと、やり直しの仕方を示す。運用の手順はここを元に書く。",
             [("起きるとき", 34, "text"), ("扱い", 60, "text")], er, base=rel)
    bk.table("関わる機能", "このバッチが受け持つ機能を示す。", [("機能", 44, "text"), (m.set_name("functions", "機能詳細設計書"), 40, "link")],
             [[m.ref(x), _link(m, "functions", x)] for x in as_list(b.get("fn"))], base=rel)
    bk.finish(path, today, "この文書の元になる資料は、バッチ一覧とバッチの設計である。")


def screen_book(m: Model, sc: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    sid = s(sc.get("id"))
    det = m.screen_details.get(sid) or {}
    ui = ui_model(m)
    pat = ui.patterns.get(s(det.get("pattern"))) or {}
    bk = Book(f"{d['name']}　{s(sc.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                   ("対象", m.ref(sid)), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この画面を誰が何のために使い、どの画面から来てどの画面へ行くかを示す。",
          [("画面", s(sc.get("name"))), ("業務", m.business_link(sid)), ("種類", _screen_type(m, sc) or "—")]
          + ([("画面の型", s(pat.get("name")))] if pat else []) + [("使う人", m.who(sc.get("roles") or sc.get("users")) or "—"),
           ("目的", s(det.get("purpose") or sc.get("purpose")) or "—"), ("載る機能", m.refs(sc.get("fn")) or "—"),
           ("前の画面", m.refs(_prev_screens(m, sid)) or "—"), ("次の画面", m.refs(sc.get("next")) or "—")], base=rel)
    lay = det.get("layout") if isinstance(det.get("layout"), dict) else {}
    areas = [a for a in lay.get("areas") or [] if isinstance(a, dict)]
    rows = [[s(a.get("name") or a.get("area")), "・".join(s(x) for x in as_list(a.get("items"))), s(a.get("note")) or "—"] for a in areas]
    if not rows:   # 区画が無ければ項目の area から
        by: dict[str, list[str]] = {}
        for fld in det.get("fields") or []:
            if isinstance(fld, dict) and s(fld.get("area")):
                by.setdefault(s(fld["area"]), []).append(s(fld.get("name")))
        rows = [[k, "・".join(v), "—"] for k, v in by.items()]
    img = s(lay.get("image"))
    bk.table("レイアウト", "画面の区画と、区画ごとに並ぶ項目を上から順に示す。"
             + ("画面の見本の画像は表の下にある。" if img else "画面の見本の画像は、実装の段で撮って足す。"),
             [("区画", 20, "text"), ("並ぶ項目（左から・上から）", 60, "text"), ("補足", 30, "text")], rows, base=rel)
    if img and m.root and (m.root / img).exists():
        _add_image(bk.wb[bk.toc[-1][1]], m.root / img, 5 + len(rows) + 3)
    frows = []
    for k, fld in enumerate([x for x in det.get("fields") or [] if isinstance(x, dict)], 1):
        tname, digits, values = type_parts(fld.get("type"))
        if not values and s(fld.get("type")).lower() == "enum":   # 値の並びは写さず、エンティティの属性から引く
            values = "・".join(UIP.attr_values(m.ent_by_name, s(fld.get("maps_to"))))
        checks = [s(fld.get("check"))] if s(fld.get("check")) else []
        if "min" in fld or "max" in fld:
            checks.append(f"{s(fld.get('min')) or '—'} 〜 {s(fld.get('max')) or '—'}")
        if values:
            checks.append(f"{values} のどれか")
        frows.append([str(k), s(fld.get("name")), s(fld.get("io")) or "入力", tname or "—", s(fld.get("length")) or digits or "—", "○" if fld.get("required") else "",
                      s(fld.get("default")) or "—", "\n".join(checks) or "—", s(fld.get("maps_to")) or "—"])
    bk.table("項目定義", "画面の項目ごとに、入力か表示か・型・桁・必須・初期値・入力のチェックと、値を置くエンティティの属性を示す。入力のチェックは単体テストの出どころになる。",
             [("No.", 5, "short"), ("項目", 20, "text"), ("入出力", 8, "short"), ("型", 10, "text"), ("桁", 6, "short"), ("必須", 6, "short"), ("初期値", 12, "short"),
              ("入力のチェック", 30, "text"), ("エンティティの属性", 24, "text")], frows, base=rel)
    conds = FD.conditions(det)
    lst = UIP.effective_list(det, ui)
    if conds or lst or FD.is_search_screen(m, sc):   # 検索の画面（オーナー指摘 2026-12-21「受注番号だけでは利用しづらい」）
        bk.table("検索条件", "この画面で探すときの条件と、探し方（一致・部分一致・範囲・選択）・初期値・照らすエンティティの属性を示す。"
                 "番号だけでなく、日付の範囲・担当者・取引先・商品・状態でも探せるようにする。",
                 [("No.", 5, "short"), ("条件", 22, "text"), ("探し方", 12, "short"), ("初期値", 20, "text"), ("必須", 6, "short"),
                  ("エンティティの属性", 26, "text"), ("補足", 26, "text")],
                 [[str(k), s(c.get("name")), s(c.get("kind")) or "—", s(c.get("default")) or "—", "○" if c.get("required") else "",
                   s(c.get("maps_to")) or "—", s(c.get("note")) or "—"] for k, c in enumerate(conds, 1)], base=rel)
        bk.kv("一覧", "検索の結果を出す一覧の列（出力の項目）・並び順・件数（1 ページの件数と出せる上限）を示す。",
              [("一覧の列", "・".join(s(x) for x in as_list(lst.get("columns"))) or EMPTY), ("並び順", FD.sort_text(lst) or EMPTY),
               ("件数", FD.page_text(lst) or EMPTY)]
              + ([("並べ替えできる列", s(lst.get("sortable")))] if as_list(lst.get("sortable")) else [])
              + [("一覧から移る先", s(lst.get("next") and m.name(lst.get("next"))) or "—")], base=rel)
    msgs = {x["id"]: x for x in UIP.resolve_messages(det, ui)}
    confirms = {cid: s(x.get("text")) for cid, x in ui.messages.items()} | {k: x["text"] for k, x in msgs.items()}
    acts = [a for a in as_list(det.get("actions")) if isinstance(a, dict)]
    if acts:
        bk.table("操作の帯", "この画面の操作を、主な操作・通常の操作・取り返せない操作・戻るに分けて示す。取り返せない操作は確認の窓を通す。",
                 [("No.", 5, "short"), ("操作", 26, "text"), ("種類", 14, "short"), ("確認の文言", 46, "text"), ("補足", 26, "text")],
                 [[str(k), s(a.get("label")), s(a.get("kind")), confirms.get(s(a.get("confirm")), s(a.get("confirm"))) or "—",
                   s(a.get("note")) or "—"] for k, a in enumerate(acts, 1)], base=rel)
    erows = []
    for k, e in enumerate([x for x in det.get("events") or [] if isinstance(x, dict)], 1):
        mm = msgs.get(s(e.get("message")))
        erows.append([str(k), s(e.get("trigger")), s(e.get("action")), "\n".join(m.name(x) for k2 in ("api", "fn") for x in as_list(e.get(k2))) or "—",
                      m.ref(e.get("next")) if s(e.get("next")) else "（この画面のまま）",
                      s(mm.get("text")) if mm else (s(e.get("message")) or "—")])
    bk.table("動き", "ボタンを押したとき・画面を開いたときなどに、何をして（呼ぶ API・機能）どの画面へ移るかを示す。",
             [("No.", 5, "short"), ("きっかけ", 20, "text"), ("処理", 34, "text"), ("呼ぶ API・機能", 22, "text"), ("移る先", 22, "text"),
              ("メッセージ", 28, "text")], erows, base=rel)
    shared = any(x["common"] for x in msgs.values())   # 共通の文言を使う画面だけ、どちらの文言かの列を足す
    bk.table("メッセージ", "この画面が出すメッセージの文言と、出す時を示す。"
             + ("区分が「共通」の文言は、画面一覧の共通メッセージ一覧の文言である。" if shared else ""),
             [("No.", 5, "short"), ("種類", 10, "short"), ("文言", 50, "text"), ("出す時", 34, "text")]
             + ([("区分", 10, "short")] if shared else []),
             [[list_no(x["id"]) if x["id"] else str(k), x["kind"], x["text"], x["when"] or "—"]
              + (["共通" if x["common"] else "この画面"] if shared else [])
              for k, x in enumerate(msgs.values(), 1)], base=rel)
    bk.table("関わる機能", "この画面に載る機能を示す。", [("機能", 44, "text"), (m.set_name("functions", "機能詳細設計書"), 40, "link")],
             [[m.ref(x), _link(m, "functions", x)] for x in as_list(sc.get("fn"))], base=rel)
    bk.finish(path, today, "この文書の元になる資料は、画面一覧と画面の詳細（項目・動き・メッセージ）である。")


def _add_image(ws, p: pathlib.Path, row: int) -> None:
    try:
        from openpyxl.drawing.image import Image
        im = Image(str(p))
    except MemoryError:
        raise
    except Exception:   # 画像を読めない（Pillow が無い等）ときは載せない（表は残る）
        return
    if im.width > 900:
        k = 900 / im.width
        im.width, im.height = int(im.width * k), int(im.height * k)
    ws.add_image(im, f"A{row}")
    DL.hold_rows(ws, row, im.height)


def report_book(m: Model, r: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    bk = Book(f"{d['name']}　{s(r.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                  ("対象", m.ref(r.get("id"))), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この帳票をいつ・どう出し、誰が使うかを示す。",
          [("帳票", s(r.get("name"))), ("出し方", s(r.get("trigger")) or "—"), ("形式", s(r.get("format")) or "—"),
           ("用紙", s(r.get("paper")) or "—"), ("使う人", m.who(r.get("users")) or "—"), ("関わる機能", m.refs(r.get("fn")) or "—")], base=rel)
    lay = r.get("layout") if isinstance(r.get("layout"), dict) else {}
    bk.table("レイアウト", "帳票の区画と、区画ごとに並ぶ項目を上から順に示す。",
             [("区画", 20, "text"), ("並ぶ項目", 60, "text")],
             [[s(a.get("name") or a.get("area")), "・".join(s(x) for x in as_list(a.get("items")))] for a in lay.get("areas") or [] if isinstance(a, dict)],
             base=rel)
    rows = []
    for k, x in enumerate(as_list(r.get("fields")), 1):
        if isinstance(x, dict):
            rows.append([str(k), s(x.get("name")), s(x.get("maps_to") or x.get("from")) or "—", s(x.get("format")) or "—"])
        else:
            rows.append([str(k), s(x), "—", "—"])
    bk.table("項目", "帳票に出す項目と、値の出どころ（エンティティの属性）・編集の仕方を示す。",
             [("No.", 5, "short"), ("項目", 26, "text"), ("出どころ", 30, "text"), ("編集", 30, "text")], rows, base=rel)
    bk.table("関わる機能", "この帳票を出す機能を示す。", [("機能", 44, "text"), (m.set_name("functions", "機能詳細設計書"), 40, "link")],
             [[m.ref(x), _link(m, "functions", x)] for x in as_list(r.get("fn"))], base=rel)
    bk.finish(path, today, "この文書の元になる資料は、帳票一覧と帳票の設計である。")


def if_book(m: Model, i: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    bk = Book(f"{d['name']}　{s(i.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                  ("対象", m.ref(i.get("id"))), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この IF の相手・向き・方式・頻度を示す。相手のシステムの担当と、この表と 2 の項目の対応で合意する。",
          [("IF", s(i.get("name"))), ("相手", s(i.get("partner")) or "—"), ("向き", s(i.get("direction")) or "—"),
           ("方式", s(i.get("method")) or "—"), ("頻度", s(i.get("frequency")) or "—"), ("ファイル・電文の形", s(i.get("format")) or "—"),
           *agreement_pairs(m, i),
           ("関わる機能", m.refs(i.get("fn")) or "—"), ("API", m.refs(i.get("apis")) or "—")], base=rel)
    rows = []
    for k, f in enumerate([x for x in i.get("fields") or [] if isinstance(x, dict)], 1):
        tname, digits, _ = type_parts(f.get("type"))
        rows.append([str(k), s(f.get("name")), tname or "—", s(f.get("length")) or digits or "—", "○" if f.get("required") else "",
                     s(f.get("to") or f.get("from")) or "—", s(f.get("convert")) or "—"])
    bk.table("項目の対応", "相手の項目と、こちらのデータ（エンティティの属性）の対応を 1 行ずつ示す。変換の列は、そのまま入れないときの決まりである。",
             [("No.", 5, "short"), ("相手の項目", 22, "text"), ("型", 10, "text"), ("桁", 6, "short"), ("必須", 6, "short"),
              ("こちらの項目", 26, "text"), ("変換", 30, "text")], rows, base=rel)
    er = [[s(e.get("when") or e.get("case")), s(e.get("action"))] for e in i.get("errors") or [] if isinstance(e, dict)]
    rt = i.get("retry") if isinstance(i.get("retry"), dict) else {}
    if rt:
        er.append(["再送", "、".join(x for x in (f"{s(rt.get('times'))} 回まで" if s(rt.get("times")) else "",
                                                f"間隔 {s(rt.get('interval'))}" if s(rt.get("interval")) else "",
                                                f"止めた後: {s(rt.get('then'))}" if s(rt.get("then")) else "") if x)])
    bk.table("エラーと再送", "やり取りが失敗したときの扱いと、再送の回数・間隔・止めた後の扱いを示す。",
             [("起きるとき", 34, "text"), ("扱い", 60, "text")], er, base=rel)
    bk.table("関わる機能", "この IF を受け持つ機能を示す。", [("機能", 44, "text"), (m.set_name("functions", "機能詳細設計書"), 40, "link")],
             [[m.ref(x), _link(m, "functions", x)] for x in as_list(i.get("fn"))], base=rel)
    bk.finish(path, today, "この文書の元になる資料は、外部 IF 一覧と外部 IF の設計である。")


def entity_book(m: Model, e: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    """テーブル定義書（詳細設計。物理データモデル）: 1 テーブル 1 ファイル。列・型・桁・キー・必須・外部キー。"""
    st = e.get("states") if isinstance(e.get("states"), dict) else {}
    tbl = s(e.get("table"))
    bk = Book(f"{d['name']}　{s(e.get('name'))}" + (f"（{tbl}）" if tbl else ""),
              [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("対象", m.ref(e.get("id"))), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    cons = [f"{s((m.concepts.get(c) or {}).get('name')) or c}（{c}）" for c in m.concepts_of(e)]
    std = data_std.load_standard()
    hist = data_std.history_of(e)
    htab = data_std.history_table(e, std)
    way = s(hist.get("way"))
    hdesc = ({"履歴テーブル": f"履歴テーブル {htab['table'] if htab else ''}（直すたびに直した後の行の写しを足す）",
              "版の行": f"版の行（適用開始・終了の列 {'・'.join(map(s, hist.get('columns') or []))} で同じキーの行を並べる）",
              "持たない": f"持たない（{s(hist.get('reason')) or '理由が未記入'}）"}.get(way) or (way or "未記入"))
    bk.kv("概要", "このテーブルが何のデータで、論理データモデルのどのエンティティ・どの主題領域に当たるか、履歴をどう持つかを示す。",
          [("テーブル", tbl or "—"), ("エンティティ", s(e.get("name"))), ("主題領域", m.area_of(e)[1]),
           ("分類", data_std.entity_kind(e, m.concepts, m.areas) or "—"),
           ("元の概念のエンティティ", "・".join(cons) or "—"), ("説明", s(e.get("description")) or "—"),
           ("テナントごとに分ける", "分ける" if e.get("tenant") else "分けない"), ("状態を持つ列", s(st.get("field")) or "—"),
           ("履歴の持ち方", hdesc)], base=rel)
    rows = []
    for k, a in enumerate(data_std.physical_attributes(e, std), 1):
        tname, digits, values = type_parts(a.get("type"))
        en, col = _fk(a)
        tgt = m.entity(en) if en else None
        ref = ""
        if en:
            tcol = next((s(x.get("column")) for x in (tgt or {}).get("attributes") or [] if isinstance(x, dict) and col in (s(x.get("name")), s(x.get("column")))), "") or col
            ref = f"{(s(tgt.get('table')) or s(tgt.get('name'))) if tgt else en}.{tcol}" + (f"（{s(tgt.get('name'))}）" if tgt else "")
        rows.append([str(k), s(a.get("column")) or "—", s(a.get("name")), tname or "—", digits or "—", "○" if a.get("pk") else "",
                     "○" if a.get("required") or a.get("pk") else "", ref or "—",
                     "\n".join(x for x in ("共通の列（全テーブル）。" + s(a.get("purpose")) if a.get("_common") else "",
                                           s(a.get("description")), f"{values} のどれか" if values else "") if x) or "—"])
    bk.table("列", "列ごとに、型・桁・キー・必須と、参照先（外部キー）を示す。末尾の共通の列（作成日時・更新日時など）はどのテーブルにも付く。"
             "表の作成の文（DDL）はこの定義から機械で作る。",
             [("No.", 5, "short"), ("列", 16, "text"), ("属性（論理名）", 18, "text"), ("型", 10, "text"), ("桁", 7, "short"), ("主キー", 7, "short"),
              ("必須", 6, "short"), ("外部キーの参照先", 24, "text"), ("説明", 30, "text")], rows, base=rel)
    import er_sheets
    er_sheets.entity_sheet(bk, m, e, bk.toc[-1][1], rel)
    bk.table("状態の遷移", "状態がどこからどこへ移れるかを示す。ここに無い移り方は禁止で、単体テストで禁止も確かめる。",
             [("No.", 5, "short"), ("遷移元", 16, "text"), ("遷移先", 16, "text"), ("誰が", 22, "text"), ("条件", 34, "text")],
             [[str(k), s(t.get("from")), s(t.get("to")), m.who(t.get("by")) or "—", s(t.get("when")) or "—"]
              for k, t in enumerate([x for x in st.get("transitions") or [] if isinstance(x, dict)], 1)], base=rel)
    crows = []
    for c in m.crud():
        if s(c.get("entity")) in (s(e.get("name")), s(e.get("id"))):
            crows.append([m.ref(c.get("fn"))] + ["●" if k in s(c.get("ops")) else "" for k, _ in OPS] + [_link(m, "functions", c.get("fn"))])
    bk.table("使う機能", "このテーブルを使う機能と、作る・読む・更新する・消すの別を示す（CRUD マトリックスのこの列）。",
             [("機能", 30, "text")] + [(n, 7, "mark") for _, n in OPS] + [(m.set_name("functions", "機能詳細設計書"), 34, "link")], crows, base=rel)
    if htab:
        hrows = []
        for k, a in enumerate(htab["attributes"] + htab["_common"], 1):
            tname, digits, values = type_parts(a.get("type"))
            what = ("履歴の列。" + s(a.get("purpose"))) if a.get("_history") else ("共通の列。" + s(a.get("purpose"))) if a.get("_common") else "元のテーブルの列の写し"
            hrows.append([str(k), s(a.get("column")) or "—", s(a.get("name")), tname or "—", digits or "—", "○" if a.get("column") == "history_no" else "",
                          "○" if a.get("required") or a.get("_key") or a.get("column") == "history_no" else "", what])
        bk.table("履歴テーブル", f"元のテーブルの行を登録・更新・削除するたびに、直した後の行の写しを {htab['table']} に 1 行足す。"
                 "いつ・誰が・どのプログラムで・何を直したかを、元のテーブルのキーで引ける（外部キーは付けない。元の行が消えても残す）。",
                 [("No.", 5, "short"), ("列", 16, "text"), ("属性（論理名）", 18, "text"), ("型", 10, "text"), ("桁", 7, "short"), ("主キー", 7, "short"),
                  ("必須", 6, "short"), ("説明", 40, "text")], hrows, base=rel)
    bk.finish(path, today, "この文書の元になる資料は、エンティティの定義（列・型・キー・履歴の持ち方）・データ設計の標準（共通の列）・CRUD マトリックスである。")


def unit_from(m: Model, src: str) -> str:
    """単体テストの出どころ（RL-01#R1 など）を人が読む言葉に。"""
    src = s(src)
    for key, kind in (("patterns", "画面の型"), ("parts", "共通部品"), ("messages", "共通メッセージ")):      # ui-parts.yaml
        for x in m.items("ui-parts", key):
            if s(x.get("id")) == src.partition("#")[0] and (nm := s(x.get("name")) or s(x.get("when"))):
                return f"{kind}「{nm}」" + (f"（{src.partition('#')[2]}）" if "#" in src else "")
    if "#" not in src:
        return m.name(src) if src else "—"
    head, _, tail = src.partition("#")
    nm = m.name(head)
    if head.startswith("RL-"):
        return f"業務ルール「{nm}」の規則 {tail}"
    if head.startswith("EN-"):
        a, _, b = tail.partition("->")
        return f"{nm}の状態「{a}」からの禁止の遷移" if b == "禁止" else f"{nm}の状態の遷移「{a} → {b}」"
    if head.startswith("API-"):
        return f"「{nm}」の業務のエラー {tail}"
    if head.startswith("SC-"):
        return f"画面「{nm}」の項目「{tail}」"
    return f"{nm}（{tail}）"


def unit_book(m: Model, g: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    us = g["units"]
    tech: dict[str, int] = {}
    for u in us:
        tech[s(u.get("technique")) or "—"] = tech.get(s(u.get("technique")) or "—", 0) + 1
    mods = list(dict.fromkeys(s((u.get("target") or {}).get("module")) for u in us if isinstance(u.get("target"), dict)))
    bk = Book(f"{d['name']}　{g['name']}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                          ("対象", m.ref(g["id"]) if g["id"] != "共通" else g["name"]), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この機能の単体テストの範囲を示す。ケースは業務ルール・状態の遷移・業務のエラー・入力のチェックから起こした。",
          [("機能", m.ref(g["id"]) if g["id"] != "共通" else g["name"]), ("モジュール", "\n".join(m.ref(x) for x in mods if x) or "—"),
           ("ケースの数", f"{len(us)} 件"), ("技法ごとの数", "、".join(f"{k} {v} 件" for k, v in tech.items())),
           (m.set_name("functions", "機能詳細設計書"), _link(m, "functions", g["id"]) if g["id"].startswith("FN-") else "—")], base=rel)
    rows = []
    for u in us:
        t = u.get("target") if isinstance(u.get("target"), dict) else {}
        rows.append([list_no(u.get("id")), s(u.get("name")) or unit_from(m, u.get("from")),
                     "\n".join(x for x in (m.name(t.get("module")) if s(t.get("module")) else "", s(t.get("function"))) if x) or "—",
                     s(u.get("technique")) or "—", unit_from(m, u.get("from")),
                     lines([f"{k}: {s(v)}" for k, v in u["input"].items()] if isinstance(u.get("input"), dict) else u.get("input")) or "—",
                     lines(u.get("expected")) or "（期待値が無い）", "", "", "", s(u.get("id"))])
    bk.table("テストケース", "ケースごとに、確かめる部品・技法・出どころ・入力・期待値を示す。結果・確認日・確認者の列は、テストの時に記入する。",
             [("No.", 5, "short"), ("ケース", 28, "text"), ("対象の部品", 20, "text"), ("技法", 12, "text"), ("出どころ", 30, "text"),
              ("入力", 28, "text"), ("期待値", 24, "text"), ("結果", 8, "short"), ("確認日", 11, "short"), ("確認者", 12, "text"), ("ID", 9, "id")],
             rows, base=rel)
    bk.finish(path, today, "本表は実装で使う単体テストの仕様を人が読む形にした。中身は同じで、新しいケースは足さない。")


def _names_inline(m: Model, ids) -> str:
    return "・".join(m.name(i) for i in as_list(ids) if s(i))


def _io_names(v) -> str:
    return "・".join(s(x.get("name") if isinstance(x, dict) else x) for x in as_list(v) if s(x.get("name") if isinstance(x, dict) else x))


def backend_blocks(m: Model, fns: list[dict], detail: bool = False) -> list[tuple[str, list[tuple[str, object]]]]:
    """機能ごとのバックエンドの処理の節（業務ごとの基本設計書）。段は「1. 検査」の形で、更新はテーブルと操作を添える。"""
    out = []
    for f in fns:
        fid = s(f.get("id"))
        b = FD.backend_of(f)
        pairs: list[tuple[str, object]] = []
        for k, st in enumerate(FD.steps_of(f), 1):
            tgt = FD.step_target(m, st)
            pairs.append((f"{k}. {s(st.get('kind'))}", s(st.get("what")) + (f"\n（{tgt.replace(chr(10), '・')}）" if tgt else "")))
        if not pairs:
            pairs.append(("処理", "（バックエンドの処理は未定）"))
        pairs += [("トランザクションの範囲", s(b.get("transaction")) or "—"),
                  ("異常とデータの保護", FD.protection_names(m, as_list(b.get("protection"))
                                                     + [p for st in FD.steps_of(f) for p in as_list(st.get("protection"))]) or "—"),
                  (m.set_name("functions", "機能詳細設計書"), _link(m, "functions", fid))]
        out.append((m.ref(fid), pairs))
    return out


def screen_io_pairs(m: Model, sc: dict) -> list[tuple[str, object]]:
    """画面の入出力（業務ごとの基本設計書の画面の節）。入力・出力の項目は fields の io（入力 / 表示）、出力は一覧の列も。"""
    rid = s(sc.get("id"))
    det = m.screen_details.get(rid) or {}
    flds = [f for f in det.get("fields") or [] if isinstance(f, dict)]
    ins = [s(f.get("name")) for f in flds if s(f.get("io")) != "表示"]
    outs = [s(f.get("name")) for f in flds if s(f.get("io")) in ("表示", "入力と表示")]
    lst = UIP.effective_list(det, ui_model(m))
    pairs: list[tuple[str, object]] = [
        ("目的", s(det.get("purpose") or sc.get("purpose")) or (f"{_names_inline(m, sc.get('fn'))}を行う" if as_list(sc.get("fn")) else "—")),
        ("使う人", m.who(sc.get("roles") or sc.get("users")) or "—"),
        ("入力の項目", "・".join(ins) or "—"),
        ("出力の項目（一覧の列）", "・".join([s(x) for x in as_list(lst.get("columns"))] + outs) or "—")]
    conds = FD.conditions(det)
    if conds or FD.is_search_screen(m, sc):
        pairs += [("検索条件", "・".join(FD.condition_text(c) for c in conds) or "（未定）"),
                  ("並び順と件数", "。".join(x for x in (FD.sort_text(lst), FD.page_text(lst)) if x) or "（未定）")]
    pairs += [("移る先", "・".join(m.name(x) for x in as_list(sc.get("next"))) or "—"),
              ("呼ぶ機能・API", "・".join(m.name(x) for x in FD.calls_of(det)) or _names_inline(m, sc.get("fn")) or "—"),
              ("詳細設計書", _link(m, "screens", rid))]
    return pairs


def system_flow_sheet(bk: Book, m: Model, g: dict) -> None:
    """業務の単位のシステム化業務フロー（手順の粒度）。業務フローの手順が無い業務・業務横断（共通）はシートを作らない。"""
    bp = s(g.get("bp"))
    if not bp or bp == COMMON:
        return
    import diagrams
    import system_flow as SF
    data = {"business-requirements": m.y.get("req:business-requirements"), "stakeholders": m.y.get("req:stakeholders"),
            "functional-requirements": m.y.get("req:functional-requirements"), "data-model": m.y.get("req:data-model"),
            "functions": m.y.get("functions"), "screens": m.y.get("screens"), "crud": m.y.get("crud"),
            **{k: m.y.get(k) for k in ("system-flows", "batches", "interfaces")}}
    found = sorted((m.root / "docs/01-requirements").rglob("architecture.yaml")) if m.root else []
    data["architecture"] = m._yaml(found[0]) if found else None   # 担当が AR（新しいシステム・外部の部品）の手順の列を決める
    diagrams.set_people(data)
    fns = set(g["functions"]) if bp != g["id"] else None   # ○○マスタに分けた業務は、その機能を使う手順だけ
    mm = SF.detail_model(data, SF.Refs(data, "design", m.entities), bp, fns)
    if not mm:
        return
    keys = SF.cols_for(mm)
    width = {"no": 5, "who": 13, "step": 26, "screen": 25, "func": 20, "data": 28, "read": 24, "ext": 11}   # 合計を図の幅にそろえる（広いと印刷で図が縮む）
    table = SF.table_rows(data, mm)
    note = SF.missing_note(table)
    bk.system_flow("システム化業務フロー",
                   f"業務「{g['name']}」の流れを、誰がどの画面の操作で、どのテーブルに書くかで示す。"
                   "下の表は図の手順と同じ番号で、操作・機能・テーブルを省かずに並べた。C は作る、U は直す、D は消す。"
                   "図の「記録用」は受付・送信・ジョブなどの記録の表の数で、名前は下の表にある。" + (f"{note}。" if note else "")
                   + "".join(f"{x}。" for x in mm["notes"]),
                   lambda lead: SF.sheet_pages(mm, lead), [(t, width[k]) for k, t in keys],
                   [[r[k] for k, _ in keys] for r in table])


def business_book(m: Model, g: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    """業務ごとの基本設計書（1 業務 1 ファイル）。この業務の機能・画面・帳票・バッチ・外部 IF・データを「何をするか」まで書く。
    入力のチェック・決定表・項目の型と桁・エラーの文言などの詳しい中身は、各行の詳細設計書（リンク）に任せる。該当の無いシートは作らない。"""
    fns = {s(f.get("id")): f for f in m.items("functions")}
    scs = {s(x.get("id")): x for x in m.items("screens")}
    rps = {s(x.get("id")): x for x in m.items("reports")}
    bts = {s(x.get("id")): x for x in m.items("batches")}
    ifs = {s(x.get("id")): x for x in m.items("interfaces")}
    cover = [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("業務", g["name"])]
    if g.get("bp") and g["bp"] != g["id"]:   # ○○マスタに分けた業務: もとの業務
        cover.append(("要件の業務", m.name(g["bp"]) if m.name(g["bp"]) != g["bp"] else g["bp"]))
    if g.get("about"):
        cover.append(("業務の説明", g["about"]))
    bk = Book(f"{d['name']}　{g['name']}", cover + [("版", ver), ("更新日", today)], about_pairs(d), position_of(m, d, map_model))
    # 1. 機能仕様: この業務（受注機能・出荷機能・商品マスタ機能など）を言葉で説明する（オーナー指摘 2026-12-21。表の羅列だけにしない）
    sp = FD.spec_of(m, g)
    extras = FD.spec_extras(m, g, sp) if sp else []
    bk.items("機能仕様", f"業務「{g['name']}」の機能を、目的・使う人と場面・処理の流れ・扱うデータ・業務ルール・他の機能との関わり・例外の順に言葉で説明する。"
             + ("言葉で伝わりにくい所は、この後の図と表のシートで補う（処理の流れの F1… は図と表と同じ ID）。" if extras else "")
             + "1 つずつの機能・画面の中身は、この後のシートと詳細設計書にある。",
             FD.spec_rows(sp), sub=1 if extras else 0)
    bk.extras(extras)
    # 2. 業務の概要: この業務に入るものの一覧と要件との対応
    rows = []
    for kind, label, ids in (("functions", "機能", g["functions"]), ("screens", "画面", g["screens"]), ("reports", "帳票", g["reports"]),
                             ("batches", "バッチ", g["batches"]), ("interfaces", "外部 IF", g["interfaces"])):
        for rid in ids:
            if kind == "functions":
                fr = m.fr.get(rid) or {}
                what = _fn_summary(m, fns.get(rid) or {"id": rid})
                req = "\n".join([m.ref(rid)] + [m.name(b) for b in as_list(fr.get("br"))]) if fr else "—"
            else:
                x = {"screens": scs, "reports": rps, "batches": bts, "interfaces": ifs}[kind].get(rid) or {}
                what = s(x.get("purpose") or x.get("summary") or (m.screen_details.get(rid) or {}).get("purpose")) or \
                    (f"{_names_inline(m, x.get('fn'))}を受け持つ" if as_list(x.get("fn")) else "—")
                rq = m.fr_screens.get(rid) if kind == "screens" else m.fr.get(rid)
                req = m.ref(rid) if rq else "—"
            rows.append([label, m.ref(rid), what, req, _link(m, kind, rid)])
    ents = m.entities_of(g)
    for en, ops in ents:
        e = m.entity(en)
        rows.append(["データ", m.ref(e.get("id")) if e else en, s((e or {}).get("description")) or "—", "—",
                     _link(m, "entities", e.get("id")) if e else "（定義が無い）"])
    bk.table("業務の概要", f"業務「{g['name']}」で作る機能・画面・帳票・バッチ・外部 IF と、使うデータを示す。関わる要件の列で要件との対応を確かめ、"
             "詳しい設計は詳細設計書の列から開く。", [("種類", 9, "short"), ("名前", 30, "text"), ("何をするか", 46, "text"),
                                                ("関わる要件", 30, "text"), ("詳細設計書", 30, "link")], rows, base=rel)
    system_flow_sheet(bk, m, g)
    # 2. 機能: 機能ごとの節
    def uses(rid: str) -> str:
        did = lambda ops: "・".join(n for c, n in OPS if c in ops.get(rid, ""))  # noqa: E731
        return "・".join(en + (f"（{did(ops)}）" if did(ops) else "") for en, ops in ents if ops.get(rid))

    import function_anchor
    anchored = g["name"] in function_anchor.scope_of(m.project)   # 範囲に入れた業務は「機能要件」のシートにする（無ければ今までどおり）
    blocks = []
    for k, rid in enumerate(g["functions"], 1):
        f = fns.get(rid) or {}
        fr = m.fr.get(rid) or {}
        pairs = [("処理の概要", _fn_summary(m, f) or "—"), ("使う人", m.who(fr.get("roles")) or "—"),
                 ("入力", _io_names(f.get("input")) or "—"), ("出力", _io_names(f.get("output")) or "—"),
                 ("業務ルール", _names_inline(m, f.get("rules")) or "—"),
                 ("動かす画面・バッチ", _names_inline(m, as_list(f.get("screens")) + as_list(f.get("batches"))) or "—"),
                 ("使うデータ", uses(rid) or "—"), ("関わる要件", "・".join([m.name(b) for b in as_list(fr.get("br"))]) or "—"),
                 (m.set_name("functions", "機能詳細設計書"), _link(m, "functions", rid))]
        blocks.append((f"{k}. {m.ref(rid)}", pairs))
    if blocks and anchored:
        import anchor_sheet
        anchor_sheet.add(bk, m, g, fns, uses, rel)
    elif blocks:
        bk.sections("機能", "機能ごとに、何を受け取り何を作るか（処理の概要・入力・出力）と、当てはめる業務ルールの名前を示す。"
                    "処理の手順・決定表・エラーの扱いは詳細設計書にある。", blocks, base=rel)
    if blocks:
        bk.sections("バックエンドの処理", "機能ごとに、サーバーの側で行う処理を、入力の検査 → 業務ルール → 計算 → データの更新（どのテーブルをどの順で）"
                    "→ 外部 IF → 結果の返し方の順に示し、トランザクションの範囲と、方式設計書の異常とデータの保護のどの決め事を使うかを添える。"
                    "段ごとの条件・更新のキー・失敗したときの扱いは機能詳細設計書にある。", backend_blocks(m, [fns.get(r) or {"id": r} for r in g["functions"]]),
                    base=rel)
    if g["screens"]:
        bk.sections("画面", "この業務の画面ごとに、入力の項目・出力の項目（一覧の列）・検索条件・並び順と件数・移る先・呼ぶ機能と API を示す。"
                    "項目の型と入力のチェック・ボタンの動き・メッセージは詳細設計書にある。",
                    [(f"{k}. {m.ref(rid)}", screen_io_pairs(m, scs.get(rid) or {"id": rid})) for k, rid in enumerate(g["screens"], 1)], base=rel)
    if g["reports"]:
        bk.table("帳票", "この業務で出す帳票と、出し方・主な項目を示す。項目の出どころと編集は詳細設計書にある。",
                 [("帳票", 24, "text"), ("出し方", 20, "text"), ("形式", 12, "text"), ("使う人", 16, "text"), ("主な項目", 34, "text"),
                  ("詳細設計書", 28, "link")],
                 [[m.ref(rid), s(rps[rid].get("trigger")) or "—", s(rps[rid].get("format")) or "—", m.who(rps[rid].get("users")) or "—",
                   _io_names(rps[rid].get("fields")) or "—", _link(m, "reports", rid)] for rid in g["reports"] if rid in rps], base=rel)
    if g["batches"]:
        bk.table("バッチ", "この業務のバッチと、いつ動き何をするかを示す。処理の手順・失敗のときの扱いと再実行は詳細設計書にある。",
                 [("バッチ", 24, "text"), ("起動", 18, "text"), ("処理の概要", 40, "text"), ("関わる機能", 26, "text"), ("詳細設計書", 28, "link")],
                 [[m.ref(rid), s(bts[rid].get("trigger")) or "—", s(bts[rid].get("summary")) or "—", _names(m, bts[rid].get("fn")) or "—",
                   _link(m, "batches", rid)] for rid in g["batches"] if rid in bts], base=rel)
    if g["interfaces"]:
        bk.table("外部 IF", "この業務で外部のシステムとやり取りするものと、相手・向き・方式・頻度を示す。項目の対応・エラーと再送は詳細設計書にある。",
                 [("IF", 24, "text"), ("相手", 20, "text"), ("向き", 8, "short"), ("方式", 16, "text"), ("頻度", 12, "text"),
                  ("関わる機能", 24, "text"), ("詳細設計書", 28, "link")],
                 [[m.ref(rid), s(ifs[rid].get("partner")) or "—", s(ifs[rid].get("direction")) or "—", s(ifs[rid].get("method")) or "—",
                   s(ifs[rid].get("frequency")) or "—", _names(m, ifs[rid].get("fn")) or "—", _link(m, "interfaces", rid)]
                  for rid in g["interfaces"] if rid in ifs], base=rel)
    if ents:
        rows = []
        for en, ops in ents:
            e = m.entity(en)
            rows.append([m.ref(e.get("id")) if e else en]
                        + ["\n".join(m.name(f) for f, o in ops.items() if c in o) for c, _ in OPS]
                        + [_link(m, "entities", e.get("id")) if e else "（定義が無い）"])
        bk.table("データ", "この業務の機能が使うデータ（エンティティ）と、どの機能が作る・読む・更新する・消すかを示す（CRUD マトリックスのこの業務の行）。"
                 "列の型と桁・状態の遷移は詳細設計のテーブル定義書にある。",
                 [("エンティティ", 22, "text")] + [(n, 20, "text") for n in ("作る機能", "読む機能", "更新する機能", "消す機能")] + [(m.set_name("entities", "テーブル定義書"), 28, "link")], rows, base=rel)
    import origins
    labels = {label.split(". ", 1)[-1]: label for label, _, _ in bk.toc}   # 出典の表の「この文書の章」は、シートの名前
    bk.finish(path, today, "本表は機能一覧・画面一覧・帳票一覧・バッチ一覧・外部 IF 一覧・CRUD マトリックスと、機能要件・業務要件を"
              "業務ごとに集めて作った。", items=origins.design_items(m, g, labels, ents))


def mig_tool_book(m: Model, t: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    """移行ツール詳細設計書（1 ツール 1 ファイル。バッチ詳細設計書の形。移行設計の tools の行 + migration-tools.yaml の同じ ID の行）。"""
    tid = s(t.get("id"))
    sets = {s(x.get("id")): x for x in m.items("migration-design", "sets")}
    bk = Book(f"{d['name']}　{s(t.get('name'))}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"),
                                                  ("対象", f"{s(t.get('name'))}（{tid}）"), ("版", ver), ("更新日", today)],
              about_pairs(d), position_of(m, d, map_model))
    bk.kv("概要", "この移行ツールが、移行の流れ（抽出・変換・投入・照合）のどこで、どのデータを扱うかを示す。",
          [("移行ツール", s(t.get("name"))), ("役割", s(t.get("kind")) or "—"), ("起動", s(t.get("trigger")) or "—"),
           ("扱うデータのまとまり", "\n".join(s((sets.get(s(x)) or {}).get("name")) or s(x) for x in as_list(t.get("sets"))) or "—"),
           ("注", s(t.get("note")) or "—")], base=rel)
    io_cols = [("No.", 5, "short"), ("項目", 30, "text"), ("型", 14, "text"), ("必須", 6, "short"), ("受け取り元・渡し先", 40, "text")]
    bk.table("入力", "このツールが読むものを示す。", io_cols, _io_rows(t.get("input")), base=rel)
    bk.table("処理", "このツールが行う手順を順に示す。", [("No.", 5, "short"), ("手順", 80, "text")],
             [[str(k), s(x)] for k, x in enumerate(as_list(t.get("process")), 1)], base=rel)
    bk.table("出力", "このツールが作るものを示す。", io_cols, _io_rows(t.get("output")), base=rel)
    rr = []
    for key, kind in (("rules", "ルール"), ("codes", "コードの読み替え")):
        defs = {s(x.get("id")): x for x in m.items("migration-design", key)}
        for x in as_list(t.get(key)):
            r = defs.get(s(x)) or {}
            rr.append([kind if key == "codes" else s(r.get("kind")) or kind, s(r.get("name")) or s(x),
                       s(r.get("rule") or r.get("map")) or "（移行設計に無い）", s(x)])
    bk.table("変換のルールと読み替え", "このツールが当てるルールと、コードの読み替えを示す。項目ごとの対応はデータ移行の対応表にある。",
             [("種類", 12, "text"), ("名前", 24, "text"), ("内容", 56, "text"), ("ID", 8, "id")], rr, base=rel)
    er = [[s(e.get("when")), s(e.get("action"))] for e in t.get("errors") or [] if isinstance(e, dict)]
    if s(t.get("rerun")):
        er.append(["やり直し", s(t.get("rerun"))])
    bk.table("エラーとやり直し", "失敗したときの扱いと、やり直しの仕方を示す。移行リハーサルで確かめる。",
             [("起きるとき", 34, "text"), ("扱い", 60, "text")], er, base=rel)
    vr = [[s(v.get("what")), s(v.get("how")), s(v.get("criteria"))] for v in m.items("migration-design", "verify")
          if tid in [s(x) for x in as_list(v.get("tool"))]]
    if s(t.get("verify")):
        vr.append(["このツールの結果の承認", s(t.get("verify")), "—"])
    bk.table("照合", "このツールの結果を何で確かめるかを示す（移行設計書の検証の方法のうち、このツールを使う行）。",
             [("確かめること", 18, "text"), ("確かめ方", 56, "text"), ("合格の基準", 30, "text")], vr, base=rel)
    bk.finish(path, today, "この文書の元になる資料は、移行設計と移行ツールの設計である。")


def legacy_book(m: Model, g: dict, path, rel, today, ver, d, map_model, project_name) -> None:
    """現行仕様書の業務ごとの 1 ファイル（業務ルールの行が多い案件だけ。tools/mig_books.py の split_businesses）。"""
    bk = Book(f"{d['name']}　{g['name']}", [("案件", project_name or "—"), ("成果物", f"{d['name']}（{d['id']}）"), ("業務", g["name"]),
                                             ("版", ver), ("更新日", today)], about_pairs(d), position_of(m, d, map_model))
    for p, cols, rows, note in MIG.business_parts(m, d, g["id"]):
        bk.table(str(p["name"]), str(p.get("lead") or ""), cols, rows, note=note, base=rel)
    bk.finish(path, today, f"本表は{d['name']}から、業務「{g['name']}」の行を抜き出して作った。")


BUILDERS = {"legacy_businesses": legacy_book, "businesses": business_book, "functions": fn_book, "batches": batch_book, "screens": screen_book, "reports": report_book,
            "interfaces": if_book, "entities": entity_book, "units": unit_book, "migration_tools": mig_tool_book}


def build_each(m: Model, d: dict, out: pathlib.Path, today: str, ver: str, map_model: dict | None = None,
               project_name: str = "") -> tuple[list[str], list[str]]:
    """個別の設計書を 1 件 1 ファイルで作る。返すのは (deliverables/ からのパスの並び, 警告)。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    kind = str(ea.get("of") or "")
    fn = BUILDERS.get(kind)
    if fn is None:
        return [], [f"{d['id']}: 個別の設計書の種類 {kind} を知らない（{'・'.join(BUILDERS)}）"]
    files, warns, seen = [], [], set()
    for it in m.kind_items(kind):
        rel = m.item_file(kind, it.get("id"))
        if not rel:
            continue
        if rel in seen:
            warns.append(f"{d['id']}: ファイル名 {rel} が重なる（ID を確かめる）")
            continue
        seen.add(rel)
        fn(m, it, out / rel, rel, today, ver, d, map_model, project_name)
        files.append(rel)
    return files, warns
