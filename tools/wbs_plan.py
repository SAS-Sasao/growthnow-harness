#!/usr/bin/env python3
"""wbs_plan — 設計以降の WBS の行（plan.yaml の wbs.items）の案を、設計の原本（なければ要件の想定）から作る（オーナー指摘 2026-12-20）。

「実装の WBS は L4 が画面（もしくはモジュール）、L5 が機能名」と「基本設計は 1 業務レベルでまとめる。詳細設計書は記載の粒度でいい」
（どちらもオーナー指摘 2026-12-20）を受けて、設計以降の工程の段の意味をそろえる。業務は design_books の Model.businesses と同じ分け方:

| 工程       | L3 作業範囲          | L4 タスク                                     | L5 成果物                                  |
|------------|----------------------|-----------------------------------------------|--------------------------------------------|
| 基本設計   | 業務（共通）         | 業務。共通は方式・一覧・結合テスト仕様書       | 業務ごとの基本設計書。共通は方式設計書・一覧・結合テスト仕様書（シナリオごと） |
| 詳細設計   | 業務（共通）         | 実装と同じ単位（画面・帳票・バッチ・外部 IF・モジュール）。共通は「データ（主題領域）」・モジュール設計書 | 詳細設計書（画面・機能・帳票・バッチ・IF）・単体テスト仕様書（機能ごと）・モジュールの章。データは物理 ER 図（主題領域ごと）・テーブル定義書・DDL |
| 実装       | 業務（共通）         | 画面（画面の無い処理は帳票・バッチ・外部 IF・モジュール） | 機能名（画面・帳票は「画面の表示と入力」「帳票の出力」も） |
| 内部結合テスト・外部結合テスト | 業務 | 内部結合は結合テストの原本（integration-tests）、外部結合は外部結合テストの原本（external-tests）のシナリオ | パターン |
| 総合テスト | 業務（非機能）       | 総合テストの原本（system-tests）のシナリオ。原本がまだ無ければ要件 | パターン。原本がまだ無ければ観点 |
| 受入テスト | 業務（共通）         | 受入テストの実施（発注元）・受入テストの支援（開発側） | 受入テストのシナリオ・問合せと不具合の記録 |

工程の並び・名前・key の頭はフェーズの原本（目録の legend.phases）から読む。大日程の第 1 階層が原本の複数のフェーズを束ねていれば
（「設計」「テスト」）、phases で原本のフェーズごとに分ける（tools/wbs_phases.py。spec_check の W12 が知らせる）。

L6 は工程ごとの既定の並び（KIND_STEPS。plan.yaml の wbs.kind_steps で変えられる）。WBS の Excel（tools/wbs_sheet.py）は変えずに済むよう、
既定と違う並びは行の steps に書き、比は wbs.split に足りない名前だけ足す。

行は key（工程の略 + 原本の ID）で突き合わせる。既存の行は消さない:
- 無い key の行は足す
- この道具が「要件の想定」から作った仮の行（from: 要件の想定、実績なし、1 行の書き方のまま）は、設計の原本ができたら置き換える
- 人が書いた行・直した行は直さず、差だけを見せる。原本から無くなった行も見せるだけ（消すかは人が決める）

使い方:
  uv run python tools/wbs_plan.py from-catalog         # 目録の文書（テーラリングで作るもの）から L5 の粗い行と移行のフェーズ（tools/wbs_catalog.py）
  uv run python tools/wbs_plan.py from-design          # 設計の原本から。差を見せるだけ
  uv run python tools/wbs_plan.py from-design --write  # plan.yaml の wbs に書く
  uv run python tools/wbs_plan.py from-requirements    # 要件の想定の画面・機能要件から仮の行（要件の承認の後）
  uv run python tools/wbs_plan.py phases               # 大日程の第 1 階層を原本のフェーズの単位で切り直す案（tools/wbs_phases.py）
  uv run python tools/wbs_plan.py phases --write       # plan.yaml・全体テスト計画・見積の番号を一緒に直して書く
  uv run python tools/wbs_plan.py deps                 # 作業の前後関係の破れを見せる（tools/wbs_deps.py）
  uv run python tools/wbs_plan.py deps --write         # 並べ替えと日付のずらしを plan.yaml に書く（人が書いた日付は知らせるだけ）
  uv run python tools/wbs_plan.py deps --write --move-human   # 人が書いた日付の行も後ろへずらす
  （from-design・from-requirements の --write の後にも deps --write を回し、作った行を前後関係の矛盾なく置く）
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import design_books as DB  # noqa: E402
import estimate  # noqa: E402
import source_yaml as yaml  # noqa: E402
import tailor  # noqa: E402
import wbs_phases as WPH  # noqa: E402
import wbs_uid  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent


def s_(v) -> str:
    return "" if v is None else str(v).strip()


PLAN = "docs/01-requirements/04-plan/plan.yaml"
TEST_PLAN = "docs/01-requirements/04-plan/test-plan.yaml"
CATALOG = "docs/documents.yaml"
ACCEPT = "docs/02-design/06-tests/acceptance-tests.yaml"   # 受入テストのシナリオの原本（DOC-T09）
# 工程（設計以降で、この道具が行を作るもの）の並び・名前・key の頭はフェーズの原本（目録の legend.phases の prefix）から読む
PHASES = WPH.load_phases()
KINDS = [p["name"] for p in PHASES if p.get("prefix")]
PREFIX = {p["name"]: s_(p["prefix"]) for p in PHASES if p.get("prefix")}
_BY = {v: k for k, v in PREFIX.items()}
INNER, OUTER, SYSTEM_KIND, ACCEPT_KIND = _BY["it"], _BY["xt"], _BY["st"], _BY["at"]   # 内部結合・外部結合・総合・受入テスト（行の作り方が違う）
MIG_PLAN = "docs/01-requirements/04-plan/migration-plan.yaml"
DEFAULT_STEPS = ["作成", "内部レビュー", "内部指摘の修正", "客先レビュー", "客先指摘の修正"]   # wbs_sheet.DEFAULT_STEPS と同じ
_TEST_STEPS = {"steps": ["テストの準備", "テスト実施", "不具合の修正", "再テスト", "結果のレビュー"],
               "split": {"テストの準備": 1, "テスト実施": 3, "不具合の修正": 2, "再テスト": 1, "結果のレビュー": 1}}
# 工程の既定の作業の段（L6）。key の頭で持ち、工程の名前は原本から引く（原本に工程が増えたら test_wbs_plan_levels が止める）
STEPS_BY_PREFIX = {
    "bd": {"steps": DEFAULT_STEPS, "split": {}},
    "dd": {"steps": ["作成", "内部レビュー", "内部指摘の修正"], "split": {}},
    "impl": {"steps": ["実装", "単体テスト作成", "単体テスト実施", "コードレビュー", "指摘の修正"],
             "split": {"実装": 4, "単体テスト作成": 2, "単体テスト実施": 2, "コードレビュー": 1, "指摘の修正": 1}},
    "it": _TEST_STEPS,
    "xt": {"steps": ["相手のシステムとの日程の調整", "テストの準備", "テスト実施", "不具合の修正", "再テスト", "結果のレビュー"],
           "split": {"相手のシステムとの日程の調整": 1, "テストの準備": 1, "テスト実施": 3, "不具合の修正": 2, "再テスト": 1, "結果のレビュー": 1}},
    "st": {"steps": ["テストの準備", "テスト実施", "不具合の修正", "再テスト", "内部レビュー", "客先レビュー"],
           "split": {"テストの準備": 1, "テスト実施": 3, "不具合の修正": 2, "再テスト": 1}},
    # 受入テストの開発側の支援（実施は発注元。IPA 共通フレーム 2013 の 2.3.8 システム受入れ支援）
    "at": {"steps": ["環境とデータの準備", "操作の説明", "問合せへの回答", "不具合の修正", "再テストの支援"],
           "split": {"環境とデータの準備": 2, "操作の説明": 1, "問合せへの回答": 2, "不具合の修正": 2, "再テストの支援": 1}},
    "mig": {"steps": ["リハーサルの準備", "リハーサルの実施", "照合と差の調べ", "手順の直し"],
            "split": {"リハーサルの準備": 1, "リハーサルの実施": 2, "照合と差の調べ": 2, "手順の直し": 1}},
}
KIND_STEPS = {k: STEPS_BY_PREFIX[PREFIX[k]] for k in KINDS if PREFIX[k] in STEPS_BY_PREFIX}
# 受入テストの行: 発注元の実施（1 シナリオ 1 行）と、開発側の支援（業務ごとに 1 行）
ACCEPT_DO, ACCEPT_SUPPORT = "受入テストの実施", "受入テストの支援"
ACCEPT_DO_STEPS = ["テスト実施", "結果の判定", "受入の判断"]
# 工程を受け持つチームを体制の役割から引く言葉（先の語が当たらなければ次の語）。key の頭で持つ
_TEST_TEAM = ("テスト", "実装", "開発")   # テストのチームが無ければ実装のチーム
_WORDS_BY_PREFIX = {"bd": ("設計",), "dd": ("設計", "実装"), "impl": ("実装", "開発", "製造"), "it": _TEST_TEAM,
                    "xt": _TEST_TEAM, "st": _TEST_TEAM, "at": _TEST_TEAM, "mig": ("移行", *_TEST_TEAM[:2])}
TEAM_WORDS = {"要件定義": ("要件",), **{k: _WORDS_BY_PREFIX[PREFIX[k]] for k in KINDS if PREFIX[k] in _WORDS_BY_PREFIX}}
FROM_DESIGN, FROM_REQ, FROM_CATALOG = "設計", "要件の想定", "目録"
DRAFT = "（仮）"
HUB = ("ログイン・認証", "メニュー", "ログイン", "認証")
LISTS = ["DOC-D11", "DOC-D12", "DOC-D13", "DOC-D14", "DOC-D15", "DOC-D16", "DOC-D17", "DOC-D18"]


def s(v) -> str:
    return DB.s(v)


def load(p: pathlib.Path):
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except yaml.YAMLError:
        return None


# ---------------------------------------------------------------- フェーズ → 工程
def kinds_of_name(name: str) -> list[str]:
    """フェーズの名前から、設計以降のどの工程を含むかを推す（フェーズの原本の名前・別名で引く。「設計」だけなら基本設計と詳細設計、
    「テスト」だけなら内部結合・外部結合・総合・受入。単体テストは実装。tools/wbs_phases.py の match）。"""
    return [k for k in WPH.match(name, PHASES) if k in KINDS]


def phase_kinds(plan: dict) -> dict[str, dict]:
    """工程 → {phase: schedule の番号, name, start, end}。wbs.phase_kinds（{番号か名前: 工程か工程の並び}）が勝つ。
    1 つのフェーズに工程が複数あれば、フェーズの期間を工程の数で前から等分する。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    tops = [r for r in plan.get("schedule") or [] if isinstance(r, dict) and re.fullmatch(r"\d+", s(r.get("wbs")))]
    given = wbs.get("phase_kinds") if isinstance(wbs.get("phase_kinds"), dict) else {}
    out: dict[str, dict] = {}
    for r in tops:
        no, name = s(r.get("wbs")), s(r.get("label") or r.get("task"))
        v = given.get(no, given.get(name)) if (no in given or name in given) else None
        vals = v if isinstance(v, list) else [v] if v else None
        # 工程の古い名前（結合テスト = 内部結合と外部結合）も原本の名前で引く（独立レビュー F1: 黙って捨てていた）
        ks = list(dict.fromkeys(y for x in vals for y in ([s(x)] if s(x) in KINDS else kinds_of_name(s(x))))) if vals else kinds_of_name(name)
        a, b = estimate_date(r.get("start")), estimate_date(r.get("end"))
        for i, k in enumerate(ks):
            if k in out:
                continue
            st = en = None
            if a and b:
                days = (b - a).days + 1
                st = a + dt.timedelta(days=days * i // len(ks))
                en = a + dt.timedelta(days=days * (i + 1) // len(ks) - 1)
            out[k] = {"phase": no, "name": name, "start": st, "end": en}
    return out


def estimate_date(v):
    if isinstance(v, dt.datetime):
        return v.date()
    if isinstance(v, dt.date):
        return v
    try:
        return dt.date.fromisoformat(s(v)[:10])
    except ValueError:
        return None


def kind_steps(plan: dict, kind: str) -> tuple[list[str], dict]:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    given = wbs.get("kind_steps") if isinstance(wbs.get("kind_steps"), dict) else {}
    ks = given.get(kind)
    if ks is None:   # 工程の古い名前の鍵（結合テスト）は、その名前が束ねる工程に効く（独立レビュー F1）
        ks = next((v for k, v in given.items() if s(k) not in KINDS and kind in kinds_of_name(s(k))), None)
    base = KIND_STEPS[kind]
    if isinstance(ks, list):
        return [s(x) for x in ks], dict(base["split"])
    if isinstance(ks, dict):
        return [s(x) for x in ks.get("steps") or base["steps"]], {**base["split"], **(ks.get("split") or {})}
    return list(base["steps"]), dict(base["split"])


def team_of(plan: dict, kind: str) -> tuple[str, str]:
    """PJ の体制（plan.yaml の team）から、その工程を受け持つチーム（by: 体制の行の who。SH の ID）と担当者（person: その行の person。
    個人名。無ければ空）。工程の言葉（設計・実装・テスト）と「チーム」を含む役割の行を引く。引けなければ両方空。"""
    rows = [r for r in plan.get("team") or [] if isinstance(r, dict)]
    for w in TEAM_WORDS[kind]:
        for r in rows:
            role = s(r.get("role"))
            if w in role and "チーム" in role:
                who = r.get("who")
                ids = [s(x) for x in who if s(x)] if isinstance(who, list) else [s(who)]
                by = ids[0] if len(ids) == 1 else ids   # 2 つ以上ならそのまま並び（wbs_sheet が「・」でつなぐ）
                return by, s(r.get("person"))
    return "", ""


# ---------------------------------------------------------------- 原本 → 行の案
class Source:
    """設計の原本（mode=design）か要件の想定（mode=req）から、単位（画面・帳票・バッチ・外部 IF・モジュール）と機能を引く。"""

    def __init__(self, root: pathlib.Path, catalog: dict, mode: str):
        proj = load(root / "project.yaml")
        self.m = DB.Model(root, catalog, (proj or {}).get("project") or {} if isinstance(proj, dict) else {})
        self.mode = mode
        self.root = root
        self.catalog = catalog

    # 業務（L3）
    def business_of_br(self, bids) -> str:
        for b in DB.as_list(bids):
            br = self.m.br.get(s(b)) or {}
            p = self.m.bp.get(s(br.get("process")))
            if p:
                return s(p.get("name"))
        return ""

    def groups(self) -> list[dict]:
        """業務ごとの基本設計書の単位（design_books の Model.businesses。要件の段では想定の画面と機能要件から）。"""
        return self.m.businesses("design" if self.mode == "design" else "req")

    def business(self, rid) -> str:
        """その行（機能・画面・帳票・バッチ・外部 IF）の業務の名前。どの業務にも入らなければ共通。"""
        g = self.m.business_of(rid, "design" if self.mode == "design" else "req")
        return g["name"] if g else "共通"

    # 機能と単位
    def functions(self) -> list[dict]:
        if self.mode == "design":
            return [{"id": s(f.get("id")), "name": s(f.get("name")), "raw": f} for f in self.m.items("functions")]
        return [{"id": s(f.get("id")), "name": s(f.get("label") or f.get("name")), "raw": f}
                for f in self.m.fr.values() if s(f.get("kind")) == "機能"]

    def units(self) -> list[dict]:
        """L4 の単位: [{kind: 画面|帳票|バッチ|外部 IF|モジュール|共通, id, name, fns: [機能の ID], doc: 個別の設計書の種類}]。
        機能はどれか 1 つの単位にだけ入る（画面 → 帳票 → バッチ → 外部 IF → モジュール → 共通の処理 の順に先に当たったもの）。"""
        fns = self.functions()
        out: list[dict] = []
        home: dict[str, str] = {}

        def add(kind, rid, name, members, doc, hub=False):
            u = {"kind": kind, "id": rid, "name": name, "fns": [], "doc": doc, "members": list(members), "hub": hub}
            out.append(u)
            for f in members:
                if f in {x["id"] for x in fns} and f not in home:
                    home[f] = rid
                    u["fns"].append(f)
            return u

        if self.mode == "design":
            scs = self.m.items("screens")
            first = {s(f["id"]): [s(x) for x in DB.as_list(f["raw"].get("screens"))] for f in fns}
            for sc in scs:   # 機能の screens の最初の画面を先に
                sid = s(sc.get("id"))
                add("画面", sid, s(sc.get("name")), [f for f, v in first.items() if v and v[0] == sid], "screens",
                    hub=s(sc.get("type")) in HUB or any(h in s(sc.get("name")) for h in ("ログイン", "メニュー")))
            for u, sc in zip(out, scs):
                if not u["hub"]:
                    for f in [s(x) for x in DB.as_list(sc.get("fn"))]:
                        if f not in home and f in {x["id"] for x in fns}:
                            home[f] = u["id"]
                            u["fns"].append(f)
            for rp in self.m.items("reports"):
                add("帳票", s(rp.get("id")), s(rp.get("name")), [s(x) for x in DB.as_list(rp.get("fn"))], "reports")
            for bt in self.m.items("batches"):
                mem = [s(x) for x in DB.as_list(bt.get("fn"))] + [f["id"] for f in fns if s(bt.get("id")) in DB.as_list(f["raw"].get("batches"))]
                add("バッチ", s(bt.get("id")), s(bt.get("name")), mem, "batches")
            for i in self.m.items("interfaces"):
                add("外部 IF", s(i.get("id")), s(i.get("name")), [s(x) for x in DB.as_list(i.get("fn"))], "interfaces")
            for md in self.m.items("modules"):
                mem = [f["id"] for f in fns if s(f["raw"].get("module")) == s(md.get("id"))]
                if [f for f in mem if f not in home]:
                    add("モジュール", s(md.get("id")), s(md.get("name")), mem, None)
        else:
            for sc in self.m.fr_screens.values():
                hub = s(sc.get("type")) in HUB
                add("画面", s(sc.get("id")), s(sc.get("label") or sc.get("name")),
                    [] if hub else [s(x) for x in DB.as_list(sc.get("functions"))], "screens", hub=hub)
            for f in self.m.fr.values():
                k = s(f.get("kind"))
                if k in ("帳票", "外部IF"):
                    add("帳票" if k == "帳票" else "外部 IF", s(f.get("id")), s(f.get("label") or f.get("name")), [],
                        "reports" if k == "帳票" else "interfaces")
        rest = [f["id"] for f in fns if f["id"] not in home]
        if rest:
            add("共通", "", "共通の処理", rest, None)
        return out

    def entities(self) -> list[tuple[str, str]]:
        if self.mode == "design":
            return [(s(e.get("id")), s(e.get("name"))) for e in self.m.entities]
        return [(s(f.get("id")), s(f.get("label") or f.get("name"))) for f in self.m.fr.values() if s(f.get("kind")) == "データ"]

    def data_groups(self) -> list[tuple[str, str, list[tuple[str, str]]]]:
        """詳細設計のデータの行: 主題領域ごとに (領域の ID, 名前, [(テーブルの元の ID, 名前)])。物理 ER 図も主題領域ごと（1 頁に入りきらないときは頁を分ける）。
        要件の段では、データモデル（概念）の主題領域ごとの概念のエンティティ（無ければ種類がデータの機能要件を 1 つのまとまり）。"""
        if self.mode == "design":
            areas = self.m.data_areas()
            return [(aid, an, [(s(e.get("id")), s(e.get("name"))) for e in self.m.entities if self.m.area_of(e) == (aid, an)]) for aid, an in areas]
        if self.m.concepts:
            return [(aid, s(a.get("name")) or aid, [(cid, s(c.get("name"))) for cid, c in self.m.concepts.items() if s(c.get("area")) == aid])
                    for aid, a in self.m.areas.items()]
        ents = self.entities()
        return [("", "", ents)] if ents else []

    def modules(self) -> list[tuple[str, str]]:
        return [(s(x.get("id")), s(x.get("name"))) for x in self.m.items("modules")] if self.mode == "design" else []

    def scenarios(self) -> list[dict]:
        """内部結合テストのシナリオ。段を返す所は level_cover.scenario_levels の 1 つ（design_books.Model.levels）。"""
        return self.m.levels()["内部結合"] if self.mode == "design" else []

    def external(self) -> list[dict]:
        """外部結合テストのシナリオ（external-tests.yaml。外部結合の原本が無い前の版の形では、外部 IF を通る結合テスト）。"""
        return self.m.levels()["外部結合"] if self.mode == "design" else []

    def system(self) -> list[dict]:
        """総合テストのシナリオ（system-tests.yaml）。"""
        return self.m.items("system-tests") if self.mode == "design" else []

    def sizes(self) -> dict[str, int]:
        """規模（見積の sizes と同じ数え方: 消した行を除く。要件では機能要件の種類ごと、設計では設計の原本の件数）。"""
        if self.mode == "req":
            fr = load(next(iter(sorted(self.root.glob("docs/01-requirements/**/functional-requirements.yaml"))), pathlib.Path("_")))
            return {k: v[0] for k, v in estimate.count_sizes(fr or {}).items()}
        return {"画面": len(self.m.items("screens")), "機能": len(self.m.items("functions")), "帳票": len(self.m.items("reports")),
                "外部IF": len(self.m.items("interfaces")), "データ": len(self.m.entities), "バッチ": len(self.m.items("batches")),
                "結合テストのシナリオ": len(self.m.items("integration-tests")),
                "外部結合テストのシナリオ": len(self.m.items("external-tests")), "総合テストのシナリオ": len(self.m.items("system-tests"))}


def scenario_levels(root: pathlib.Path) -> dict[str, str]:
    """テストのシナリオの ID → 段。段は原本で決まる（決め 2026-12-25）: integration-tests.yaml は内部結合テスト（外部 IF を通っても、
    外の相手は模擬）、external-tests.yaml は外部結合テスト、system-tests.yaml は総合テスト。"""
    src = Source(pathlib.Path(root), load(pathlib.Path(root) / CATALOG) or {}, "design")
    out = {s(it.get("id")): INNER for it in src.scenarios()}
    out |= {s(it.get("id")): OUTER for it in src.external()}
    out |= {s(it.get("id")): SYSTEM_KIND for it in src.system()}
    return out


def unit_label(u: dict) -> str:
    return u["name"] if u["kind"] == "共通" else f"{u['name']}（{u['kind']}）"


def proposals(root: pathlib.Path, plan: dict, catalog: dict, mode: str,
              missing: dict[str, int] | None = None) -> tuple[list[dict], dict, dict[str, int]]:
    """行の案 [{key, from, phase, area, scope, task, deliverable, by, person?, start, end, steps?}]、使う L6 の比、規模。
    missing を渡すと、大日程に置くフェーズが無くて作らなかった行の数を工程ごとに足す（黙って落とさない。独立レビュー F9）。"""
    src = Source(root, catalog, mode)
    pk = phase_kinds(plan)
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    default_steps = [s(x) for x in wbs.get("steps") or DEFAULT_STEPS]
    origin = FROM_DESIGN if mode == "design" else FROM_REQ
    draft = "" if mode == "design" else DRAFT
    docs = {s(d.get("id")): d for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("status") != "廃止"
            and not tailor.excluded(d)}
    skip = {s((d.get("each") or {}).get("of")) for d in catalog.get("documents") or []   # テーラリングで作らない 1 件ごとの文書
            if isinstance(d, dict) and d.get("each") and tailor.excluded(d)}
    off = {a["activity"] for a in tailor.activity_rows(root) if a["create"] != "作成する"}   # テーラリングで作らない作業
    rows: list[dict] = []
    split_need: dict[str, float] = {}
    units = src.units()
    fname = {f["id"]: f["name"] for f in src.functions()}

    def row(kind, key, area, scope, task, deliverable, note=None, each=""):
        if each in skip:
            return
        if kind not in pk:
            if missing is not None:
                missing[kind] = missing.get(kind, 0) + 1
            return
        ph = pk[kind]
        steps, split = kind_steps(plan, kind)
        by, person = team_of(plan, kind)
        r = {"key": f"{PREFIX[kind]}:{key}", "from": origin, "phase": ph["phase"], "area": area, "scope": scope or "共通",
             "task": task + draft, "deliverable": deliverable, "note": note, "by": by, "person": person,
             "start": ph["start"], "end": ph["end"]}
        if steps != default_steps:
            r["steps"] = steps
        for st in steps:
            if st in split:
                split_need[st] = split[st]
        rows.append({k: v for k, v in r.items() if v not in (None, "")})

    def scope_of(u):
        """L3: 業務ごとの基本設計書と同じ業務（ログイン・メニューの画面は共通）。画面・帳票・バッチ・外部 IF はその行の業務、
        モジュールと共通の処理は属する機能の業務。"""
        if u.get("hub"):
            return "共通"
        if u["id"]:
            got = src.business(u["id"])
            if got != "共通" or u["kind"] == "画面":
                return got
        return next((src.business(f) for f in u["fns"] + u["members"] if src.business(f) != "共通"), "共通")

    set_name = {kind: s((docs_by_each(catalog, kind) or {}).get("name")) for kind in
                ("businesses", "functions", "screens", "reports", "batches", "interfaces", "entities", "units", "migration_tools")}
    # 基本設計: L3 = 業務・L4 = 業務の基本設計・L5 = 業務ごとの基本設計書。共通は方式・一覧・結合テスト仕様書・移行設計
    if "DOC-D01" in docs:
        row("基本設計", "DOC-D01", "共通", "共通", "方式", "DOC-D01")
    for g in src.groups():
        row("基本設計", g["id"], "アプリ", g["name"], f"{g['name']}の基本設計", f"{set_name['businesses'] or '基本設計書'}（{g['name']}）",
            each="businesses")
    for did in LISTS:
        if did in docs:
            row("基本設計", did, "アプリ", "共通", "一覧", did)
    for it in src.m.items("integration-tests") if mode == "design" else []:   # 前の版の形の外部結合のシナリオも、結合テストの原本の行
        row("基本設計", s(it.get("id")), "アプリ", "共通", "結合テスト仕様書", f"結合テスト仕様書（{s(it.get('name'))}）")
    # 移行（オーナー 2026-12-20 昼「設計の中に移行ツールの設計が入っていないかも」）: L4 = 移行設計・移行ツール・移行のリハーサル
    mig = load(root / MIG_PLAN) or {}
    tools = src.m.items("migration-design", "tools") if mode == "design" else []
    if mig or tools:
        for did in ("DOC-D04", "DOC-D10"):
            if did in docs:
                row("基本設計", did, "アプリ", "共通", "移行設計", did)
    # 詳細設計: L4 = 実装と同じ単位・L5 = 1 件ごとの詳細設計書と単体テスト仕様書。
    # 共通はデータ（物理データモデル: 主題領域ごとに L4、物理 ER 図とテーブル定義書。終わりに DDL）とモジュール設計書
    groups = src.data_groups()
    for aid, an, ents in groups:
        task = f"データ（{an}）" if an else "データ"
        if "DOC-D19" in docs and ents:
            row("詳細設計", f"ER:{aid or 'その他'}", "アプリ", "共通", task, f"物理 ER 図（{an}）" if an else "物理 ER 図")
        for eid, en in ents:
            row("詳細設計", eid, "アプリ", "共通", task, f"{set_name['entities'] or 'テーブル定義書'}（{en}）", each="entities")
    if groups:
        row("詳細設計", "DDL", "アプリ", "共通", "データ", "DDL（表の作成の文）")
    for t in tools:   # 移行ツール詳細設計書（1 ツール 1 ファイル）
        row("詳細設計", s(t.get("id")), "アプリ", "共通", "移行ツール", f"{set_name['migration_tools'] or '移行ツール詳細設計書'}（{s(t.get('name'))}）",
            each="migration_tools")
    for mid, mn in src.modules():
        row("詳細設計", mid, "アプリ", "共通", "モジュール設計書", f"モジュール設計書（{mn}）")
    for u in units:
        sc, task = scope_of(u), unit_label(u)
        if u["doc"]:
            row("詳細設計", u["id"], "アプリ", sc, task, f"{set_name[u['doc']] or u['kind'] + '詳細設計書'}（{u['name']}）", each=u["doc"])
        # 機能の key: 単体テスト仕様書は前の版と同じ dd:FN-001、機能詳細設計書は dd:FD:FN-001（前の版の行の意味を変えない）
        for f in u["fns"]:
            row("詳細設計", f"FD:{f}", "アプリ", sc, task, f"{set_name['functions'] or '機能詳細設計書'}（{fname[f]}）", each="functions")
            row("詳細設計", f, "アプリ", sc, task, f"{set_name['units'] or '単体テスト仕様書'}（{fname[f]}）", each="units")
    # 実装
    for u in units:
        sc, task = scope_of(u), unit_label(u)
        # 画面・帳票はその単位の作り自体も 1 行。バッチ・外部 IF は属する機能が無いときだけ（どの単位も実装の行を 1 つは持つ）
        if u["kind"] == "画面":
            row("実装", u["id"], "アプリ", sc, task, "画面の表示と入力")
        elif u["kind"] == "帳票":
            row("実装", u["id"], "アプリ", sc, task, "帳票の出力")
        elif u["kind"] == "バッチ" and not u["fns"]:
            row("実装", u["id"], "アプリ", sc, task, "バッチの起動と再実行")
        elif u["kind"] == "外部 IF" and not u["fns"]:
            row("実装", u["id"], "アプリ", sc, task, u["name"] if mode == "req" else "連携の送受信")
        for f in u["fns"]:
            row("実装", f, "アプリ", sc, task, fname[f])
    for t in [] if "migration_tools" in skip else tools:   # 移行ツールの開発（抽出・変換・投入・照合）
        row("実装", s(t.get("id")), "アプリ", "共通", "移行ツール", s(t.get("name")))
    if mig and not tools and mode != "design" and "migration_tools" not in skip:   # 要件の想定: 移行ツールの中身はまだ無いので 1 行
        row("実装", "MIG", "アプリ", "共通", "移行ツール", "移行ツール（抽出・変換・投入・照合）")
    # 内部結合・外部結合テスト: L4 = シナリオ・L5 = パターン。段は原本で決まる（integration-tests は内部結合、external-tests は外部結合）
    for kind, items in ((INNER, src.scenarios()), (OUTER, src.external())):
        for it in items:
            fns = [s(x) for x in DB.as_list(it.get("fn"))]
            sc = next((src.business(f) for f in fns if src.business(f) != "共通"), "共通")
            for p in it.get("patterns") or []:
                if isinstance(p, dict):
                    row(kind, f"{s(it.get('id'))}:{s(p.get('id'))}", "アプリ", sc, s(it.get("name")), s(p.get("name")))
    # 総合テスト: 総合テストの原本（system-tests.yaml）があれば L4 = シナリオ・L5 = パターン
    for it in src.system():
        sc = next((s(src.m.bp[s(x)].get("name")) for x in DB.as_list(it.get("processes")) if s(x) in src.m.bp), "") or "共通"
        for p in it.get("patterns") or []:
            if isinstance(p, dict):
                row(SYSTEM_KIND, f"{s(it.get('id'))}:{s(p.get('id'))}", "アプリ", sc, s(it.get("name")), s(p.get("name")))
    # 総合テスト: L4 = 要件・L5 = 観点（全体テスト計画の system_test.viewpoints）
    # 名前は短い名前（要件・観点の label）が先。観点の label があれば、問いの文は行の note（Excel の L5 のセルのコメント）へ。
    # 非機能要件は ID のまま書き、Excel が名前（label → requirement）に言い換える
    # 行の key は観点が指す要件の ID をつないだもの（観点の並びを変えても同じ行に当たる）。同じ要件の観点が 2 つ目からは「#2」…を付ける
    # 総合テストの原本がまだ無ければ: L4 = 要件・L5 = 観点（全体テスト計画の system_test.viewpoints）
    tp = load(root / TEST_PLAN) or {}
    seen: dict[str, int] = {}
    for v in [] if src.system() else ((tp.get("system_test") or {}).get("viewpoints") or []) if isinstance(tp, dict) else []:
        if not isinstance(v, dict):
            continue
        reqs = [s(x) for x in DB.as_list(v.get("req")) if s(x)]
        r0 = reqs[0] if reqs else ""
        k = "+".join(reqs) or "要件なし"
        seen[k] = seen.get(k, 0) + 1
        sc = "非機能" if r0.startswith("NF-") else (src.business_of_br(reqs) or "共通")
        row("総合テスト", k if seen[k] == 1 else f"{k}#{seen[k]}", "アプリ" if not r0.startswith("NF-") else "共通", sc,
            s((src.m.br.get(r0) or {}).get("label")) or src.m.name(r0) or r0 or "要件", s(v.get("label")) or s(v.get("viewpoint")),
            s(v.get("viewpoint")) if s(v.get("label")) else None)
    # 受入テスト: 発注元の実施（1 シナリオ 1 行。担当は全体テスト計画の受入テストの段の owner）と、開発側の支援（業務ごとに 1 行）。
    # 受入テストのシナリオ（DOC-T09）が無ければ、全体テスト計画の受入テストの段から 1 行ずつ（DS-120: 受入テストは職員自らが実施）
    if ACCEPT_KIND in pk:
        lv = next((x for x in (tp.get("levels") or [] if isinstance(tp, dict) else [])
                   if isinstance(x, dict) and ACCEPT_KIND in WPH.match(s(x.get("name")), PHASES)), None)
        acc = load(root / ACCEPT) if mode == "design" else None
        scen = [x for x in (acc.get("items") or [] if isinstance(acc, dict) else []) if isinstance(x, dict) and s(x.get("id"))]
        owner = [s(x) for x in DB.as_list((lv or {}).get("owner")) if s(x)]
        scopes: list[str] = []
        for x in scen or ([{"id": "", "name": "受入テストの結果"}] if lv else []):
            sc = s((src.m.bp.get(s(x.get("process"))) or {}).get("name")) or src.business_of_br(x.get("br")) or "共通"
            scopes.append(sc)
            before = len(rows)
            row(ACCEPT_KIND, f"DO:{s(x['id'])}" if s(x.get("id")) else "DO", "アプリ" if s(x.get("id")) else "共通", sc,
                ACCEPT_DO, s(x.get("name")) or s(x.get("id")))
            if len(rows) > before:
                r = rows[-1]
                r.pop("person", None)
                r["by"] = owner[0] if len(owner) == 1 else owner
                r["steps"] = list(ACCEPT_DO_STEPS)
                if not owner:
                    r.pop("by")
        for sc in dict.fromkeys(scopes):
            row(ACCEPT_KIND, f"SUP:{sc}", "アプリ" if scen else "共通", sc, ACCEPT_SUPPORT, "問合せと不具合の記録")
    # 移行のリハーサル: L4 = 移行のリハーサル・L5 = 回（移行計画書の rehearsals）
    rehearsals = [x for x in (mig.get("rehearsals") or []) if isinstance(x, dict)] if isinstance(mig, dict) else []
    for i, r in enumerate([] if "移行リハーサル" in off else rehearsals, 1):
        row("移行", f"R{i}", "共通", "移行", "移行のリハーサル", s(r.get("name")) or f"{i} 回目", s(r.get("purpose")) or None)
    return rows, split_need, src.sizes()


def docs_by_each(catalog: dict, kind: str) -> dict | None:
    for d in catalog.get("documents") or []:
        if isinstance(d, dict) and d.get("status") != "廃止" and s((d.get("each") or {}).get("of")) == kind:
            return d
    return None


# ---------------------------------------------------------------- 突き合わせ
COMPARE = ("phase", "scope", "task", "deliverable")
REHEARSAL = re.compile(r"^mig:R\d+$")   # 移行のリハーサルの回の行
WHOLE_DOC = re.compile(r"^[a-z]+:(DOC-[A-Z]\d{2})$")   # 文書 1 つの行の key（単位・章の無いもの）


def is_tool_line(it: dict) -> bool:
    return s(it.get("from")) in (FROM_DESIGN, FROM_REQ)


def replaceable(it: dict) -> bool:
    """置き換えてよい仮の行: この道具が要件の想定から作り、実績も状況も入っていない。"""
    if s(it.get("from")) != FROM_REQ:
        return False
    if any(it.get(k) for k in ("actual_start", "actual_end", "status")):
        return False
    return not any(isinstance(x, dict) and (x.get("actual_start") or x.get("actual_end")) for x in it.get("steps") or [])


def coarse_rows(have: dict[str, dict], rows: list[dict], catalog: dict) -> list[dict]:
    """from-catalog の行のうち、細かい行に置き換わるもの（同じ文書の 1 件ごとの行・移行のリハーサルの回の行がある。実績も状況も入っていない）。"""
    import wbs_sheet
    docs = wbs_sheet.catalog_docs(catalog)
    fine = {wbs_sheet.deliverable_ref(r, docs)["doc"] for r in rows if not WHOLE_DOC.match(r["key"])}
    hit = [old for k, old in have.items() for m in [WHOLE_DOC.match(k)] if m and m[1] in fine]
    if any(REHEARSAL.match(r["key"]) for r in rows):
        hit += [x for x in [have.get(f"{PREFIX['移行']}:rehearsal")] if x]
    return [x for x in hit if s(x.get("from")) == FROM_CATALOG and not wbs_sheet.has_actual(x)]


def diff(plan: dict, rows: list[dict], mode: str, catalog: dict | None = None) -> dict:
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    have = {s(x.get("key")): x for x in wbs.get("items") or [] if isinstance(x, dict) and s(x.get("key"))}
    new_keys = {r["key"] for r in rows}
    out = {"add": [], "replace": [], "drop": coarse_rows(have, rows, catalog) if catalog else [], "differ": [], "gone": [], "same": 0,
           "rekey": []}
    covered = {m[1]: x for k, x in have.items() for m in [WHOLE_DOC.match(k)] if m}   # 文書の行（key の工程が違ってもよい）
    rekeyed: set[str] = set()
    for r in rows:
        old = have.get(r["key"])
        if old is None:
            # 結合テストの行は、前の版で全部 it:（内部結合テスト）だった。外部 IF を通るシナリオは xt: になるので、同じ行として key を直す
            # （独立レビュー S1: 切り直しの前に from-design --write を回すと二重になっていた）
            head, _, rest = r["key"].partition(":")
            twin = {PREFIX[INNER]: PREFIX[OUTER], PREFIX[OUTER]: PREFIX[INNER]}.get(head)
            prev = have.get(f"{twin}:{rest}") if twin else None
            if prev is not None and is_tool_line(prev) and f"{twin}:{rest}" not in new_keys:
                out["rekey"].append((prev, r))
                rekeyed.add(f"{twin}:{rest}")
                continue
            m = WHOLE_DOC.match(r["key"])
            if m and m[1] in covered:   # 移行のフェーズに置いた文書の行などを、工程の行として重ねて足さない
                out["same"] += 1
                continue
            out["add"].append(r)
            continue
        ch = [(k, s(old.get(k)), s(r.get(k))) for k in COMPARE if s(old.get(k)) != s(r.get(k))]
        if not ch:
            out["same"] += 1
        elif mode == "design" and replaceable(old):
            out["replace"].append((old, r, ch))
        else:
            out["differ"].append((old, r, ch))
    for k, old in have.items():
        if k not in new_keys and k not in rekeyed and is_tool_line(old) and k.split(":")[0] in PREFIX.values():
            out["gone"].append(old)
    # 人が書いた行（key が無い）で、設計以降のフェーズにあるもの: 細かい行と重なっていないかを人が確かめる
    phases = {r["phase"] for r in rows}
    out["human"] = [x for x in wbs.get("items") or [] if isinstance(x, dict) and not s(x.get("key")) and s(x.get("phase")) in phases]
    return out


# ---------------------------------------------------------------- 書き込み（他の節とコメントを崩さない）
TOP_RE = re.compile(r"^([A-Za-z_][\w-]*):")


def flow(r: dict) -> str:
    def norm(v):
        return v.isoformat() if isinstance(v, dt.date) else v
    return yaml.safe_dump({k: norm(v) for k, v in r.items()}, allow_unicode=True, default_flow_style=True,
                          sort_keys=False, width=10 ** 6).strip()


def write(path: pathlib.Path, d: dict, split_need: dict) -> tuple[int, int]:
    """wbs.items の末尾に足し、置き換えてよい仮の行を 1 行ごと差し替え、置き換わる目録の粗い行（drop）を除き、
    wbs.split に無い名前の比を足す。(足した数, 置き換えた数)。"""
    text = path.read_text(encoding="utf-8")
    lines = text.splitlines()
    tops = [i for i, ln in enumerate(lines) if TOP_RE.match(ln)]
    at = next((i for i in tops if TOP_RE.match(lines[i]).group(1) == "wbs"), None)
    if at is None:
        lines += ["", "wbs:", "  items:"]
        tops.append(len(lines) - 2)
        at = len(lines) - 2
    end = next((i for i in tops if i > at), len(lines))
    while end - 1 > at and (not lines[end - 1].strip() or lines[end - 1].startswith("#")):
        end -= 1
    replaced = 0
    for old, new in d.get("rekey") or []:   # 前の版の it: の行の key を xt: に（行のほかの所は変えない）
        pat = re.compile(rf"(\bkey:\s*)(['\"]?){re.escape(old['key'])}\2(?=[,}}\s]|$)")
        for i in range(at, end):
            if pat.search(lines[i]):
                lines[i] = pat.sub(lambda m, v=new["key"]: f'{m.group(1)}"{v}"', lines[i], count=1)
                break
        for i in range(at, end):   # 先行（after）に書いた key も
            if "after:" in lines[i] and old["key"] in lines[i]:
                lines[i] = re.sub(rf"(['\"]?){re.escape(old['key'])}\1(?=[,\]\s])", f'"{new["key"]}"', lines[i])
    for old, new, _ in d["replace"]:
        pat = re.compile(r"^(\s*)- \{.*\bkey: (['\"]?)" + re.escape(old["key"]) + r"\2[,}]")
        for i in range(at, end):
            mm = pat.match(lines[i])
            if mm and lines[i].rstrip().endswith("}"):
                lines[i] = f"{mm.group(1)}- {flow({**new, **({'uid': old['uid']} if old.get('uid') else {})})}"   # 変わらない印は引き継ぐ（wbs_uid）
                replaced += 1
                break
        else:
            d["differ"].append((old, new, [("書き方", "1 行の形でないため置き換えなかった", "")]))
    for old in d.get("drop") or []:
        pat = re.compile(r"^\s*- \{.*\bkey: (['\"]?)" + re.escape(old["key"]) + r"\1[,}].*\}\s*$")
        hit = next((i for i in range(at, end) if pat.match(lines[i])), None)
        if hit is None:
            d["differ"].append((old, old, [("書き方", "1 行の形でないため除かなかった", "")]))
        else:
            del lines[hit]
            end -= 1
    # items の行
    items_at = next((i for i in range(at + 1, end) if re.match(r"^  items:\s*(\[\])?\s*(#.*)?$", lines[i])), None)
    if items_at is None:
        lines[end:end] = ["  items:"]
        items_at, end = end, end + 1
    elif re.match(r"^  items:\s*\[\]", lines[items_at]):
        lines[items_at] = "  items:"
    indent = next((re.match(r"^(\s*)- ", lines[i]).group(1) for i in range(items_at + 1, end) if re.match(r"^\s*- ", lines[i])), "    ")
    add = [f"{indent}- {flow(r)}" for r in d["add"]]
    # items の終わり（items の後の wbs の別の鍵の前）
    stop = next((i for i in range(items_at + 1, end) if re.match(r"^  [A-Za-z_]", lines[i])), end)
    while stop - 1 > items_at and (not lines[stop - 1].strip() or lines[stop - 1].lstrip().startswith("#")):
        stop -= 1
    lines[stop:stop] = add
    end += len(add)
    # split
    have = ((yaml.safe_load(text) or {}).get("wbs") or {}).get("split") or {}
    need = {k: v for k, v in split_need.items() if k not in have}
    if need:
        sp = next((i for i in range(at + 1, end) if re.match(r"^  split:", lines[i])), None)
        if sp is None:
            lines[at + 1:at + 1] = [f"  split: {flow(need)}   # L6 の期間の比（wbs_plan が設計以降の作業の名前を足した）"]
        elif re.match(r"^  split:\s*\{", lines[sp]):
            m = re.match(r"^  split:\s*(\{.*\})(\s*#.*)?$", lines[sp])
            cur = yaml.safe_load(m.group(1)) if m else {}
            lines[sp] = f"  split: {flow({**cur, **need})}{(m.group(2) or '') if m else ''}"
        else:
            lines[sp + 1:sp + 1] = [f"    {k}: {v}" for k, v in need.items()]
    path.write_text("\n".join(lines).rstrip("\n") + "\n", encoding="utf-8")
    after = yaml.safe_load(path.read_text(encoding="utf-8"))   # 壊していないことを確かめる
    assert isinstance(after, dict) and isinstance((after.get("wbs") or {}).get("items"), list)
    return len(add), replaced


# ---------------------------------------------------------------- 表示
def table(rows: list[dict]) -> list[str]:
    out = ["| 工程 | L3 作業範囲 | L4 タスク | L5 成果物 | チーム |", "|---|---|---|---|---|"]
    rev = {v: k for k, v in PREFIX.items()}
    for r in rows:
        out.append(f"| {rev.get(r['key'].split(':')[0], '')} | {r.get('scope', '')} | {r.get('task', '')} | {r.get('deliverable', '')} | {r.get('by', '')} |")
    return out


def run(root: pathlib.Path, mode: str, do_write: bool) -> int:
    plan_path = root / PLAN
    plan = load(plan_path)
    if not isinstance(plan, dict):
        print(f"wbs_plan: PJ 計画の原本が無い（{PLAN}）", file=sys.stderr)
        return 1
    import render_forms   # 案件の様式の目録とテーラリングを重ねる（作らない文書の行は出さない）
    catalog = render_forms.load_catalog(root if (root / CATALOG).exists() else ROOT)[0]
    pk = phase_kinds(plan)
    if not pk:
        print("wbs_plan: 大日程（schedule の一番上の段）に設計以降の工程が見つからない。wbs.phase_kinds で番号と工程を対応させる", file=sys.stderr)
        return 1
    missing: dict[str, int] = {}
    rows, split_need, sizes = proposals(root, plan, catalog, mode, missing)
    d = diff(plan, rows, mode, catalog)
    print(f"wbs_plan {'from-design' if mode == 'design' else 'from-requirements'}: 元 = {'設計の原本' if mode == 'design' else '要件の想定（仮の行）'}")
    print("  工程とフェーズ: " + "・".join(f"{k} → {v['phase']} {v['name']}" for k, v in pk.items()))
    print("  規模（見積の sizes と同じ数え方）: " + "・".join(f"{k} {v}" for k, v in sizes.items()))
    by_kind = {}
    for r in rows:
        by_kind[r["key"].split(":")[0]] = by_kind.get(r["key"].split(":")[0], 0) + 1
    rev = {v: k for k, v in PREFIX.items()}
    print("  行の案: " + "・".join(f"{rev[k]} {n}" for k, n in by_kind.items()) + f"（L5 の数。合計 {len(rows)}）")
    for k, n in missing.items():
        print(f"  作らない: {k} の行 {n} 行は、大日程の第 1 階層に置くフェーズが無い（第 1 階層に {k} を足すか、wbs.phase_kinds で置くフェーズを決める）")
    if d["rekey"]:
        print(f"  key を直す（前の版の結合テストの行を外部結合テスト・内部結合テストの key に）: {len(d['rekey'])} 行（例 "
              + "・".join(f"{o['key']}→{n['key']}" for o, n in d["rekey"][:5]) + "）")
    print(f"  足す {len(d['add'])}・仮の行を置き換える {len(d['replace'])}・同じ {d['same']}・人の行と違う {len(d['differ'])}・原本に無くなった {len(d['gone'])}")
    for old, new, ch in d["differ"][:30]:
        print(f"  違う（直さない）: {old.get('key')}: " + "・".join(f"{k} 「{a}」→「{b}」" for k, a, b in ch))
    for old in d["drop"]:
        print(f"  目録の粗い行を置き換える: {old.get('key')} {s(old.get('deliverable'))}")
    if d["human"]:
        print(f"  人が書いた行が同じフェーズに {len(d['human'])} 行ある（細かい行と重なるなら、人が消すかまとめる）: "
              + "・".join(f"{s(x.get('task'))} / {s(x.get('deliverable'))}" for x in d["human"][:8]) + (f"（ほか {len(d['human']) - 8} 行）" if len(d["human"]) > 8 else ""))
    for old in d["gone"][:30]:
        print(f"  原本に無くなった（消すかは人が決める）: {old.get('key')} {s(old.get('task'))} / {s(old.get('deliverable'))}")
    if not do_write:
        print("\n".join(table(d["add"][:40])))
        if len(d["add"]) > 40:
            print(f"  ほか {len(d['add']) - 40} 行（--write で書く）")
        return 0
    n_differ = len(d["differ"])
    n_add, n_rep = write(plan_path, d, split_need)
    wbs_uid.keep(root)
    for old, new, ch in d["differ"][n_differ:]:
        print(f"  置き換えなかった: {old.get('key')}: " + "・".join(f"{k} {a}" for k, a, _ in ch))
    print(f"  書いた: {PLAN} に {n_add} 行を足し、{n_rep} 行を置き換えた。日付はフェーズの期間を仮に入れた（担当と日付を割り振る）")
    return 0


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("cmd", choices=["from-catalog", "from-design", "from-requirements", "deps", "phases"])
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--write", "--apply", action="store_true", help="plan.yaml の wbs に書く（無ければ差を見せるだけ）")
    ap.add_argument("--move-human", action="store_true", help="deps: 人が書いた日付の行も後ろへずらす（無ければ知らせるだけ）")
    ap.add_argument("--assign", action="append", default=[], help="phases: 束ねた行の下の行の入り先（番号=フェーズの名前）")
    a = ap.parse_args(argv)
    if a.cmd == "phases":   # 大日程の第 1 階層をフェーズの原本の単位で切り直す（オーナー 2026-12-25）
        rc = WPH.run(pathlib.Path(a.root), a.write, assign=dict(x.split("=", 1) for x in a.assign if "=" in x))
        if rc == 0 and a.write:   # 切り直した行の日付を前後関係の矛盾なく置き直す（独立レビュー S3: 書いた直後は W5 が落ちていた）
            import wbs_deps
            return wbs_deps.run(pathlib.Path(a.root), True, PLAN)
        return rc
    if a.cmd == "deps":   # 作業の前後関係を確かめて直す（tools/wbs_deps.py。オーナー指摘 110）
        import wbs_deps
        return wbs_deps.run(pathlib.Path(a.root), a.write, PLAN, a.move_human)
    if a.cmd == "from-catalog":   # 目録の文書から粗い行（既存の行は並べ替えないので deps は呼ばない）
        import wbs_catalog
        return wbs_catalog.run(pathlib.Path(a.root), a.write)
    rc = run(pathlib.Path(a.root), "design" if a.cmd == "from-design" else "req", a.write)
    if rc == 0 and a.write:   # 作った行を最初から前後関係の矛盾なく並べ、日付を置く（オーナー指摘 110）
        import wbs_deps
        return wbs_deps.run(pathlib.Path(a.root), True, PLAN)   # 計画がフェーズに入りきらなければ 1
    return rc


if __name__ == "__main__":
    sys.exit(main())
