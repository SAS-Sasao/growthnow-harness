#!/usr/bin/env python3
"""onboarding — 案件概要（DOC-X05）。途中から入る開発側の人が最初に読む 1 枚の HTML を、原本の YAML から作る。

  uv run python tools/onboarding.py --check          # 欠け（OB-C1）と影響の要確認の残り（OB-C5）を出す
  uv run python tools/onboarding.py --check --gate   # フェーズゲート・凍結の前: 2・3・8・9 章の欄の欠けと要確認の残りをエラーに

頁は tools/render.py が回すたびに作り直す（決まった変換。文を生成する仕組みは使わない。同じ原本からは同じ頁）。
社内向けの文書（目録の audience: 社内）なので、名前が _ で始まり Pages と成果物一覧に出ない。
設計は汎用版の docs/onboarding-design.md（3 章 目次・4 章 作り直しの契機・5 章 検査・7 章 見た目）。

決まり:
  - 原本に無い事実を足さない。数は数えた値だけ。欠けは欠けと書く（推測で埋めない。章は消さない）
  - 人は呼び名で出す（stakeholders の ID を見せない）。ID は定義のある文書へのリンク（render の resolve_links が張る）
  - 図は既存の部品（tools/diagrams.py）だけを使う
  - 頁の文は、はじめて参画する人に向けて書く。「原本」「YAML」のような作る側の語を使わない（spec_check の N5 が customer-words.yaml の
    overview で止める）。同じ章で対になる節・並べて比べる節は、どちらも表にする（tests/tools/test_onboarding.py）
"""
from __future__ import annotations

import argparse
import datetime as dt
import html
import pathlib
import re
import sys
from typing import Any, Callable

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import source_yaml as yaml  # noqa: E402
import id_shapes  # noqa: E402
import naming  # noqa: E402
import tailor  # noqa: E402
import people  # noqa: E402
import impact as IMP  # noqa: E402  記録の状態の名前（要確認・後の段で確かめる・確認済）

_LOADER = getattr(yaml, "CSafeLoader", yaml.SafeLoader)   # 全部の原本を読むので libyaml を使う（tools/impact.py と同じ）
DOC_ID = "DOC-X05"
REVIEWS = IMP.REVIEWS
REVISIONS = "docs/00-project/revisions.yaml"
RUNS = "docs/00-project/runs/"
DONE_INQ = {"回答済", "反映済", "仮置き", "取り下げ"}   # spec_check.DONE_INQ に取り下げを足したもの（回答を待っていない）
OPEN_RISK = {"未着手", "対応中"}
IMPACT_ORDER = {"高": 0, "中": 1, "低": 2}
GLOSSARY_TOP = 20
INQUIRIES_TOP = 20   # 回答の無い問合せは期限の近い順にこの数まで。全部は問合せ一覧（DOC-P11）
NEXT_Q = "次のマイルストーンは何か"
GOLIVE_NAMES = ("稼働", "本稼働", "稼働開始")
NOT_WRITTEN = "まだ書かれていない"
SHORT = 80           # 問いの文はこの字数で切る（全文は問合せ一覧）
DECISIONS_TOP = 10
BY_SHORT = 30        # 決定の表の決めた人がこの字数を超えたら、但し書き（括弧から後ろ）を外す（全文は決定の記録）
MAKER_NOTE = re.compile(r'<p class="fig-note">(?:短い名前の無い長い文|推したもの|アイコンの対応が無い|画面・機能・データは)(?:(?!</p>).)*</p>\n?', re.S)
CHANGES = "要件や決定の変更のうち、後の工程の文書への反映をまだ確かめていない物"   # 影響の「要確認の組」の、頁での呼び方
AFFECTS_TOP = 5      # 決定の表の影響する ID はこの数まで（表が枠をはみ出していた。独立レビュー rev83 の指摘 9）
# 作った日で変わる所（次のマイルストーン・大日程の今日の線）の印。render.py --check は比べる前に印の間を除く
# （日をまたいで回すと作り直しを求めて CI が落ちていた。独立レビュー rev83 の指摘 5）
DATED_OPEN, DATED_CLOSE = "<!--dated-->", "<!--/dated-->"

GUIDE = "<!--id-guide-->"   # ID の読み方を入れる所（頁に出た ID の種類を数えてから、最後に入れる）

# 章: (アンカー, 名前, 冒頭の文)
CHAPTERS = [
    ("ob-read", "この文書と読む順", "この頁は、要件・設計・計画の文書の要点を 1 枚にまとめた物である。詳しい中身は、各章からリンクした文書にある。最初の 1 時間・1 日目・1 週目の順に読み、各段の問いに答えられれば次へ進む。"),
    ("ob-goal", "目的と目標", "発注元の業務の目的（何を・どう測るか）と、開発側が約束した目標（納期・範囲・品質・費用）と判定の時期を示す。"),
    ("ob-scope", "範囲", "システムで作るもの（中身と対応する業務つき）と作らないもの（理由つき）、前提と制約を示す。作らないものを知ることが、範囲を知ることの半分である。"),
    ("ob-business", "業務の全体", "誰がどこで何をしていて、どの業務をシステムが受け持つかと、業務の端から端までの流れを図で示し、業務ごとの業務要件の数を表にする。"),
    ("ob-system", "システムの全体", "アプリの構成と技術を示す。設計の前は要件の案、設計の後は設計の値を出し、どちらの値かを章の頭に示す。"),
    ("ob-infra", "インフラの全体", "クラウドの構成と環境の一覧を示す。設計の前はインフラ方針、設計の後はインフラ設計の値を出す。"),
    ("ob-size", "作るものの規模", "作るものの数を、数え方と載っている文書と一緒に示す。文書がまだ無いものは「まだ無い」と書き、0 件とは書かない。"),
    ("ob-team", "体制と会議体", "誰が何を担い、何をどの会議体で決めるかと、分からないことを聞く窓口を示す。"),
    ("ob-schedule", "日程と今の位置", "フェーズごとの大日程とマイルストーン、今日の位置を示す。"),
    ("ob-decided", "決まったこと", "決定の記録の数（分野ごと）と、新しい順の主な決定を示す。置き換えられた決定は除く。経緯（決めた日・決めた人・根拠）が欠けている決定には「経緯が無い」と付ける。"),
    ("ob-open", "まだ決まっていないこと", "回答の無い問合せ（送付済とまだ送っていないもの）、対応中・未着手のリスク、設計の課題を示す。無いときも 0 件と書き、章は消さない。"),
    ("ob-terms", "最初に覚える言葉", f"確定した用語のうち、案件の文書で多く使われる順に {GLOSSARY_TOP} 語と、避ける言い方を示す。"),
    ("ob-change", "前回からの変化", "最新の承認と改版の記録、要件や決定の変更のうち後の工程の文書（設計・テストなど）への反映をまだ確かめていない物の数を示す。"),
    ("ob-where", "どこに何があるか", "工程ごとの成果物（名前・何が書いてあるか・状態）と、成果物の関連を示す。"),
]


# ---------------------------------------------------------------- 原本の読み方
def _s(v) -> str:
    """表に出す文字。None と空は空。並びは「・」でつなぐ。"""
    if v is None:
        return ""
    if isinstance(v, (list, tuple)):
        return "・".join(x for x in (_s(i) for i in v) if x)
    if isinstance(v, dict):
        return _s(v.get("text") or v.get("name") or v.get("label") or v.get("item") or "")
    return str(v).strip()


def _list_of(v) -> list:
    """並びの欄。1 つだけの書き方（basis: RFP-002）は 1 件の並びとして読む（1 字ずつに割らない。spec_check.as_list と同じ）。"""
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _texts(v):
    """原本の中の文字（キーと値）を全部。日付のキーなど JSON にできない形でも落ちない（独立レビュー rev83 の指摘 4）。"""
    if isinstance(v, dict):
        for k, x in v.items():
            yield str(k)
            yield from _texts(x)
    elif isinstance(v, (list, tuple)):
        for x in v:
            yield from _texts(x)
    elif v is not None:
        yield str(v)


def _rows(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def find(srcs: dict, tail: str) -> tuple[str | None, Any]:
    """末尾がこのパスの原本（rel, 中身）。無ければ (None, None)。"""
    hits = sorted(r for r in srcs if r == tail or r.endswith("/" + tail))
    return (hits[0], srcs[hits[0]]) if hits else (None, None)


def _doc(srcs: dict, tail: str) -> dict:
    _rel, d = find(srcs, tail)
    return d if isinstance(d, dict) and not d.get("_broken") else {}


def extra_sources(root: pathlib.Path) -> dict:
    """render の原本（tools/render.py の sources）が文書の元として除く、改版の記録と設計の実行の記録を足す。"""
    out = {}
    for p in [root / REVISIONS, *sorted((root / RUNS).glob("*-design.yaml"))]:
        if p.exists():
            try:
                out[p.relative_to(root).as_posix()] = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
            except yaml.YAMLError:
                out[p.relative_to(root).as_posix()] = {"_broken": True}
    return out


def load_sources(root: pathlib.Path) -> tuple[dict, dict]:
    """--check 用: docs/ の下の原本と project.yaml の project。"""
    srcs = {}
    for p in sorted((root / "docs").rglob("*.yaml")):
        rel = p.relative_to(root).as_posix()
        if "/rendered/" in rel or rel.startswith("docs/templates/"):
            continue
        try:
            srcs[rel] = yaml.load(p.read_text(encoding="utf-8"), Loader=_LOADER) or {}
        except yaml.YAMLError:
            srcs[rel] = {"_broken": True}
    pj = root / "project.yaml"
    project = ((yaml.safe_load(pj.read_text(encoding="utf-8")) or {}).get("project") or {}) if pj.exists() else {}
    return srcs, project


def figure_data(srcs: dict, design: bool = False) -> dict:
    """図の部品（tools/diagrams.py）に渡す原本（拡張子を除いたファイル名 → 中身。工程の若い方が勝つ。design なら設計の方式）。"""
    data: dict = {}
    for rel in sorted(srcs):
        if isinstance(srcs[rel], dict) and not srcs[rel].get("_broken"):
            data.setdefault(pathlib.PurePosixPath(rel).stem, srcs[rel])
    if design:
        arch = _doc(srcs, "02-design/00-architecture/architecture.yaml")
        if arch:
            data["architecture"] = arch
    if isinstance(data.get("scope"), dict):   # 範囲の図は論点を全部「未決」と数えるので、決まった物を渡さない
        data["scope"] = {**data["scope"], "items": [q for q in _list_of(data["scope"].get("items")) if not _settled(q)]}
    return data


def _settled(q: Any) -> bool:
    """もう決まった（か消した）論点か。決定済みの状態・答え・決めた日のどれかがあれば決まったと読む。"""
    return isinstance(q, dict) and bool(_s(q.get("status")).startswith(("決定", "削除")) or _s(q.get("answer")) or _s(q.get("decided_on")))


# ---------------------------------------------------------------- 中身（モデル）
def _humanize(v: Any, ppl: "people.People") -> Any:
    if isinstance(v, str):
        return ppl.humanize(v)
    if isinstance(v, list):
        return [_humanize(x, ppl) for x in v]
    if isinstance(v, tuple):
        return tuple(_humanize(x, ppl) for x in v)
    if isinstance(v, dict):
        return {k: _humanize(x, ppl) for k, x in v.items()}
    return v


def owners(catalog: dict) -> list[tuple[str, str, str]]:
    """(想定の原本のパス, 文書 ID, 文書の名前)。目録の章の expects から。人の頁では原本のファイル名でなく文書の名前で示す
    （原本との対応は社内向けの対応表 _trace.html が持つ。tests/tools/test_render_human.py の決まり）。"""
    out = []
    for d in catalog.get("documents") or []:
        if d.get("status") == "廃止" or d.get("supplement") or d.get("id") == DOC_ID:
            continue
        for part in d.get("parts") or []:
            for e in (part.get("expects") or []) if isinstance(part, dict) else []:
                out.append((_s(e), _s(d.get("id")), _s(d.get("name"))))
    return out


def owner(m: dict, tail: str) -> tuple[str, str] | None:
    """末尾がこのパスの原本を元にする最初の文書（ID, 名前）。"""
    return next(((i, n) for e, i, n in m.get("owners") or [] if e == tail or e.endswith("/" + tail)), None)


def _latest_approval(revs: list[dict]) -> dict | None:
    done = [r for r in revs if r.get("approved_by") and r.get("version")]
    return done[-1] if done else None


def _impact(srcs: dict, doc_of_rel: dict) -> dict:
    """影響の確かめの記録の数え。記録が無い・読めない・状態が決まった語でない・人と結果の無い確認済のときは unknown に
    理由を持ち、頁は 0 件と見せず「未確認」と出す（独立レビュー rev83 の指摘 2・7）。承認も設計の実行もまだ無い案件で
    記録が無いのは needed が偽（記録の前。止めない）。"""
    rel, raw = find(srcs, REVIEWS)
    approved = _latest_approval(_rows(_doc(srcs, REVISIONS).get("revisions"))) is not None
    ran = any(r.startswith(RUNS) and r.endswith("-design.yaml") for r in srcs)
    needed = approved or ran
    unknown = None
    plain = "記録に、状態か確かめた人の書かれていない行があるので"   # 頁に出す理由（unknown は検査の道具が出す）
    items: list[dict] = []
    if rel is None:
        unknown = "記録が無い" if needed else None
        plain = "記録が無いので"
    elif not isinstance(raw, dict) or raw.get("_broken"):
        unknown = "記録が読めない"
        plain = "記録が読めないので"
    elif raw.get("items") is not None and not isinstance(raw.get("items"), list):
        unknown = "記録の items が並びでない"
        plain = "記録の書き方が決まりと違うので"
    else:
        items = _rows(raw.get("items"))
        bad = [i for i in items if i.get("status") not in (IMP.STALE, IMP.DEFERRED, IMP.DONE)]
        thin = [i for i in items if i.get("status") == IMP.DONE and not (_s(i.get("by")) and _s(i.get("result")) in IMP.RESULTS)]
        why = ([f"状態が決まった語でない組 {len(bad)} 件"] if bad else []) + \
              ([f"確かめた人か結果の無い確認済 {len(thin)} 件"] if thin else [])
        unknown = "・".join(why) or None
    stale = [i for i in items if i.get("status") == IMP.STALE]
    later = [i for i in items if i.get("status") == IMP.DEFERRED]
    done = [i for i in items if i.get("status") == IMP.DONE]
    by_file: dict[str, dict] = {}
    for i in stale + later:
        f = _s(i.get("file"))
        g = by_file.setdefault(f, {"file": f, "stage": _s(i.get("stage")), "docs": list(doc_of_rel.get(f) or []), "count": 0,
                                   "origins": []})
        g["count"] += 1
        if _s(i.get("origin")) not in g["origins"]:
            g["origins"].append(_s(i.get("origin")))
    return {"recorded": rel is not None, "needed": needed, "unknown": unknown, "plain": plain,
            "stale": len(stale) + len(later), "later": len(later), "done": len(done),
            "by_file": sorted(by_file.values(), key=lambda g: (-g["count"], g["file"]))}


def impact_label(imp: dict) -> str:
    """反映をまだ確かめていない変更の数の言い方。数えられないときは 0 件と書かず「〜ので数は分からない」、記録の前はそう書く。"""
    if imp["unknown"]:
        return f'{imp["plain"]}数は分からない'
    if not imp["recorded"]:
        return "まだ無い（承認と設計がこれからのため）"
    return f'{imp["stale"]} 件'


def _terms(srcs: dict) -> list[dict]:
    gl_rel, gl = find(srcs, "glossary.yaml")
    items = [t for t in _rows((gl or {}).get("items") if isinstance(gl, dict) else None)
             if _s(t.get("status")) == "確定" and _s(t.get("term"))]
    corpus = "\n".join("\n".join(_texts(d)) for r, d in sorted(srcs.items()) if r != gl_rel)
    for t in items:
        t["_count"] = corpus.count(_s(t["term"]))
    return sorted(items, key=lambda t: (-t["_count"], _s(t.get("id"))))[:GLOSSARY_TOP]


def _design_issues(srcs: dict) -> tuple[str | None, list[str]]:
    runs = sorted(r for r in srcs if r.startswith(RUNS) and r.endswith("-design.yaml"))
    for rel in reversed(runs):
        d = srcs[rel]
        if isinstance(d, dict) and "design_issues" in d:
            return _s(d.get("run_id")) or pathlib.PurePosixPath(rel).stem, [_s(x) for x in _list_of(d.get("design_issues")) if _s(x)]
    return (None, []) if not runs else ("", [])


def _refs(x) -> list[str]:
    """行の根拠（source）と決定（decided_by）の ID。"""
    return [_s(i) for k in ("source", "decided_by") for i in _list_of(x.get(k)) if _s(i)] if isinstance(x, dict) else []


def _in_scope(scope: dict, br: dict) -> list[dict]:
    """作るもの: 短い名前・中身・対応する業務。業務は、行の根拠（要望・RFP の項目・問合せ）を引いている業務要件の業務（推して足さない）。"""
    names = {_s(p.get("id")): _s(p.get("name")) for p in _rows(br.get("processes"))}
    links = [(_s(i.get("process")), {_s(x) for k in ("requests", "source", "inquiry") for x in _list_of(i.get(k))}) for i in _rows(br.get("items"))]
    out = []
    for x in _list_of(scope.get("in_scope")):
        if not isinstance(x, dict):
            x = {"item": x}
        item, label = _s(x.get("item")), _s(x.get("label"))
        src = {_s(s) for s in _list_of(x.get("source")) if _s(s)}
        hit = {p for p, refs in links if src & refs}
        out.append({"name": label or item, "text": item if label and label != item else "",
                    "business": [n for p, n in names.items() if p in hit]})
    return out


def model(srcs: dict, catalog: dict, project: dict, today: str, made: dict | None = None,
          doc_of_rel: dict | None = None, public: bool = False) -> dict:
    """頁の中身（章ごとの値）。原本に無い値は None か空のまま持ち、欠けの書き方は body_html が決める。
    public: 公開のサイトに出す版。「どこに何があるか」から、公開に載らない社内向けの文書の行を外す（統括 2026-12-25。
    見積内訳の説明の「単金」などを公開に出さない。社内のサイトに出す版は全部載せる）。"""
    doc_of_rel = doc_of_rel or {}
    plan = _doc(srcs, "04-plan/plan.yaml")
    scope = _doc(srcs, "scope.yaml")
    br = _doc(srcs, "business-requirements.yaml")
    sh = _doc(srcs, "stakeholders.yaml")
    ppl = people.People(_rows(sh.get("items")))
    who = lambda v: "・".join(ppl.name(x) for x in (v if isinstance(v, list) else [v]) if _s(x))   # noqa: E731
    revs = _rows(_doc(srcs, REVISIONS).get("revisions"))
    approval = _latest_approval(revs)
    imp = _impact(srcs, doc_of_rel)
    m: dict[str, Any] = {"today": today, "project": project or {}, "catalog": catalog, "made": made, "public": public,
                         "approval": approval, "revisions": revs[-5:], "impact": imp, "stale_pairs": imp["stale"],
                         "owners": owners(catalog)}
    # 2 目的と目標
    purpose = plan.get("purpose")
    m["purpose"] = ([{"text": _s(p.get("text")), "measure": _s(p.get("measure"))} for p in _rows(purpose)]
                    or ([{"text": _s(purpose), "measure": ""}] if _s(purpose) else []))
    goals = plan.get("project_goals") if isinstance(plan.get("project_goals"), dict) else {}
    m["goal_policy"] = _s(goals.get("policy"))
    m["goals"] = [{k: _s(g.get(k)) for k in ("aspect", "goal", "criteria", "when")} for g in _rows(goals.get("items"))]
    m["has_plan"] = bool(plan)
    # 3 範囲
    m["has_scope"] = bool(scope)
    m["in_scope"] = _in_scope(scope, br)
    m["out_scope"] = [{"item": _s(x.get("item")), "reason": _s(x.get("reason"))} if isinstance(x, dict) else {"item": _s(x), "reason": ""}
                      for x in _list_of(scope.get("out_of_scope"))]
    m["premises"] = [{"kind": kind, "text": _s(x), "basis": _refs(x)} for kind, key in (("前提", "assumptions"), ("制約", "constraints"))
                     for x in _list_of(scope.get(key)) if _s(x)]
    # 4 業務の全体
    items = _rows(br.get("items"))
    m["has_business"] = bool(br)
    m["processes"] = [{"id": _s(p.get("id")), "name": _s(p.get("name")),
                       "count": sum(1 for i in items if _s(i.get("process")) == _s(p.get("id")))} for p in _rows(br.get("processes"))]
    # 5・6 システムとインフラ（設計の値があれば設計、無ければ要件の案）
    d_arch, r_arch = _doc(srcs, "02-design/00-architecture/architecture.yaml"), _doc(srcs, "03-system/architecture.yaml")
    d_ts, r_ts = _doc(srcs, "02-design/00-architecture/tech-stack.yaml"), _doc(srcs, "03-system/tech-stack.yaml")
    m["system_stage"] = "設計の値" if d_arch else "要件の案" if r_arch else None
    if d_arch:
        m["containers"] = [{"name": _s(c.get("name")), "tech": _s(c.get("tech")), "what": _s(c.get("responsibility"))}
                           for c in _rows(d_arch.get("containers"))]
    else:
        m["containers"] = [{"name": _s(a.get("layer")), "tech": _s(a.get("choice")), "what": _s(a.get("id"))}
                           for a in _rows(r_arch.get("items"))]
    m["tech"] = [{"layer": _s(t.get("layer")), "choice": _s(t.get("choice")), "status": _s(t.get("status"))}
                 for t in _rows((d_ts or r_ts).get("items"))]
    d_inf, r_inf = _doc(srcs, "07-infra/infra-design.yaml"), _doc(srcs, "04-plan/infra-policy.yaml")
    m["infra_stage"] = "設計の値" if d_inf else "要件の案" if r_inf else None
    m["environments"] = [{"id": _s(e.get("id")), "name": _s(e.get("name")), "role": _s(e.get("role") or e.get("purpose")),
                          "place": _s(e.get("place") or e.get("account"))} for e in _rows((d_inf or r_inf).get("environments"))]
    # 7 規模
    size_rows = [("要件", "業務", "business-requirements.yaml", "processes"), ("要件", "業務要件", "business-requirements.yaml", "items"),
                 ("要件", "機能要件", "functional-requirements.yaml", "items"), ("要件", "想定の画面", "functional-requirements.yaml", "screens"),
                 ("要件", "概念エンティティ", "data-model.yaml", "items"),
                 ("設計", "機能（設計）", "02-design/01-functions/functions.yaml", "items"),
                 ("設計", "画面（設計）", "02-design/02-screens/screens.yaml", "items"),
                 ("設計", "帳票", "02-design/02-screens/reports.yaml", "items"),
                 ("設計", "バッチ", "02-design/01-functions/batches.yaml", "items"),
                 ("設計", "外部 IF", "02-design/03-interfaces/interfaces.yaml", "items"),
                 ("設計", "機能とデータの組（どの機能がどのデータを作る・読む・直す・消すか）", "02-design/04-data/crud.yaml", "items")]
    m["size"] = []
    for stage, what, tail, key in size_rows:
        rel, d = find(srcs, tail)
        n = len(d.get(key) or []) if isinstance(d, dict) and isinstance(d.get(key), list) else None
        m["size"].append({"stage": stage, "what": what, "count": n if rel else None, "rel": rel, "key": key,
                          "field": {"processes": "業務の一覧の行の数", "screens": "想定の画面の一覧の行の数"}.get(key, "一覧の行の数"),
                          "docs": list(doc_of_rel.get(rel) or []) if rel else []})
    # 8 体制と会議体
    m["team"] = [{"role": _s(t.get("role")), "who": who(t.get("who")), "duty": _s(t.get("duty"))} for t in _rows(plan.get("team"))]
    m["meetings"] = [{"name": _s(x.get("name")), "when": _s(x.get("frequency") or x.get("cadence")),
                      "decides": _s(x.get("decides_here") or x.get("purpose"))} for x in _rows(plan.get("meetings"))]
    m["deciders"] = [{"who": ppl.name(_s(x.get("id"))) or _s(x.get("label")), "decides": _s(x.get("decides"))}
                     for x in _rows(sh.get("items")) if x.get("decides")]
    ob = plan.get("onboarding") if isinstance(plan.get("onboarding"), dict) else {}
    c = ob.get("contact") if isinstance(ob.get("contact"), dict) else {}
    m["contact"] = {"who": who(c.get("who")), "where": _s(c.get("where"))} if _s(c.get("who")) else None
    # 9 日程
    ms = plan.get("master_schedule") if isinstance(plan.get("master_schedule"), dict) else {}
    m["phases"] = [{k: _s(p.get(k)) for k in ("name", "start", "end", "status")} for p in _rows(ms.get("phases"))]
    m["milestones"] = [{"name": _s(x.get("name")), "date": _s(x.get("date")), "gate": _s(x.get("gate"))} for x in _rows(plan.get("milestones"))]
    m["next_milestone"] = next((x for x in sorted(m["milestones"], key=lambda x: x["date"])
                                if re.fullmatch(r"\d{4}-\d{2}-\d{2}", x["date"]) and x["date"] >= today), None)
    # 10 決まったこと
    decs = _rows(_doc(srcs, "decisions.yaml").get("items"))
    replaced = {_s(s) for d in decs for s in _list_of(d.get("supersedes"))}
    live = [d for d in decs if _s(d.get("id")) not in replaced]
    m["has_decisions"] = bool(_doc(srcs, "decisions.yaml"))
    m["decision_areas"] = {}
    for d in live:
        a = _s(d.get("area")) or "分野の記載なし"
        m["decision_areas"][a] = m["decision_areas"].get(a, 0) + 1
    m["n_decisions"] = len(live)
    m["decisions"] = [{"id": _s(d.get("id")), "decision": _s(d.get("decision")), "on": _s(d.get("decided_on")),
                       "by": who(d.get("decided_by")), "basis": [_s(x) for x in _list_of(d.get("basis"))],
                       "affects": [_s(x) for x in _list_of(d.get("affects"))], "supersedes": [_s(x) for x in _list_of(d.get("supersedes"))],
                       "lacks": [w for w, k in (("決めた日", "decided_on"), ("決めた人", "decided_by"), ("根拠", "basis")) if not d.get(k)]}
                      for d in sorted(live, key=lambda d: (_s(d.get("decided_on")), _s(d.get("id"))), reverse=True)[:DECISIONS_TOP]]
    # 11 まだ決まっていないこと
    inq = _rows(_doc(srcs, "inquiries.yaml").get("items"))
    m["inquiries"] = sorted(
        [{"id": _s(i.get("id")), "question": _s(i.get("question")), "side": "内部" if _s(i.get("answer_by")) == "内部" else "顧客",
          "due": _s(i.get("due")), "blocks": [_s(x) for x in _list_of(i.get("blocks"))], "status": _s(i.get("status"))}
         for i in inq if naming.sumi(i.get("status")) not in DONE_INQ],
        key=lambda i: (not re.fullmatch(r"\d{4}-\d{2}-\d{2}", i["due"]), i["due"], i["id"]))
    risks = _rows(_doc(srcs, "risks.yaml").get("items"))
    m["risks"] = sorted([{"id": _s(r.get("id")), "label": _s(r.get("label") or r.get("text")), "impact": _s(r.get("impact")),
                          "status": _s(r.get("status")), "owner": who(r.get("owner"))}
                         for r in risks if _s(r.get("status")) in OPEN_RISK],
                        key=lambda r: (IMPACT_ORDER.get(r["impact"], 9), r["id"]))
    m["issues_run"], m["issues"] = _design_issues(srcs)
    # 12 言葉
    m["has_glossary"] = bool(_doc(srcs, "glossary.yaml"))
    m["terms"] = [{"term": _s(t.get("term")), "definition": _s(t.get("definition")), "avoid": _s(t.get("avoid")), "count": t["_count"]}
                  for t in _terms(srcs)]
    # 14 どこに何があるか
    docs = []
    for d in catalog.get("documents") or []:
        if d.get("status") == "廃止" or d.get("supplement") or d.get("id") == DOC_ID:
            continue
        if public and tailor.internal(d) and not tailor.published(d):
            continue
        files = (made or {}).get(d["id"])
        docs.append({"id": d["id"], "name": _s(d.get("name")), "stage": _s(d.get("stage")) or "—", "summary": _s(d.get("summary")),
                     "internal": tailor.internal(d),
                     "state": None if made is None else ("作った" if files else "まだ無い")})
    m["documents"] = docs
    # 1 読む順の問い（答えは 2〜11 章の原本の欄から。無ければ問いを出さない）
    q = []
    # 答えに自信が無いときは別の目標・会議体を当てず「原本に書かれていない」と出す（独立レビュー rev83 の指摘 6）。
    # 稼働の日はマイルストーンの名前が稼働そのもののときだけ（「稼働判定」や納期の別の目標を当てない）
    golive = next((x["date"] for x in m["milestones"] if x["name"] in GOLIVE_NAMES and x["date"]), None)
    q.append(("最初の 1 時間", "稼働はいつか", golive or NOT_WRITTEN, "ob-schedule"))
    if m["out_scope"]:
        q.append(("最初の 1 時間", "システムで作らないものは何か", "・".join(o["item"] for o in m["out_scope"][:5]), "ob-scope"))
    if m["contact"]:
        q.append(("最初の 1 時間", "分からないことは誰に聞くか", f'{m["contact"]["who"]}（{m["contact"]["where"]}）' if m["contact"]["where"]
                  else m["contact"]["who"], "ob-team"))
    appr = next((x for x in m["meetings"] if "要件" in x["decides"] and "承認" in x["decides"]), None)
    q.append(("1 日目", "要件の承認はどの会議体でするか", appr["name"] if appr else NOT_WRITTEN, "ob-team"))
    sent = sum(1 for i in m["inquiries"] if naming.sumi(i["status"]) == "送付済")
    q.append(("1 日目", "回答の無い問合せは何件で、そのうち送ってあるのは何件か", f'{len(m["inquiries"])} 件（送付済 {sent} 件）', "ob-open"))
    if m["next_milestone"]:
        q.append(("1 日目", NEXT_Q, f'{m["next_milestone"]["name"]}（{m["next_milestone"]["date"]}）', "ob-schedule"))
    q.append(("1 週目", f"{CHANGES}は何件か", impact_label(imp), "ob-change"))
    m["questions"] = q
    # 原本の文の中の人の ID（SH-NN）は呼び名にする（目録・案件の定義・文書の対応は人の文でないので触らない）
    keep = {"catalog", "project", "owners", "made", "public"}
    for k in [k for k in m if k not in keep]:
        m[k] = _humanize(m[k], ppl)
    return m


# ---------------------------------------------------------------- HTML
def esc(v) -> str:
    return html.escape(str(v))


def _ids(ids: list[str]) -> str:
    return " ".join(f'<span class="idg"><a class="idl" href="#id-{esc(i)}">{esc(i)}</a></span>' for i in ids if i)


def _table(label: str, heads: list[tuple[str, str]], rows: list[list[str]]) -> str:
    """表（rows のセルは HTML）。heads は (見出し, 列の種類 id/short/mid/text/num)。"""
    th = "".join(f'<th class="c-{k}" scope="col">{esc(h)}</th>' for h, k in heads)
    body = "".join("<tbody class=\"rec\"><tr>" + "".join(
        f'<td class="c-{k}" data-label="{esc(h)}">{c if c != "" else "—"}</td>' for (h, k), c in zip(heads, r)) + "</tr></tbody>"
        for r in rows)
    return (f'<div class="table-wrap" tabindex="0" role="region" aria-label="{esc(label)}"><table class="rt">'
            f"<thead><tr>{th}</tr></thead>{body}</table></div>")


def _short(text: str, n: int = SHORT) -> str:
    return text if len(text) <= n else text[:n].rstrip() + "…"


def _who(by: str) -> str:
    """決めた人。長いときは、文の途中で切らず但し書きを外す。"""
    head = re.split(r"[（(]", by, maxsplit=1)[0].strip()
    return _short(head if len(by) > BY_SHORT and head else by, BY_SHORT)


def _dated(fragment: str) -> str:
    return f"{DATED_OPEN}{fragment}{DATED_CLOSE}" if fragment else ""


def _p(text: str, cls: str = "") -> str:
    return f'<p{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{esc(text)}</p>'


def _ph(html: str, cls: str = "") -> str:
    """中身が HTML の段落（リンクを含む文）。"""
    return f'<p{f" class={chr(34)}{cls}{chr(34)}" if cls else ""}>{html}</p>'


def _doc_links(ids: list[str], href: Callable[[str], str | None] | None) -> str:
    out = []
    for i in ids:
        h = href(i) if href else None
        out.append(f'<a href="{esc(h)}">{esc(i)}</a>' if h else esc(i))
    return "・".join(out)


def _seen_ids(body: str) -> dict[str, str]:
    """頁の文に出る文書の中の ID の種類 → 最初に出た ID（tools/id_shapes.py の種類の順）。"""
    seen: dict[str, str] = {}
    for m in id_shapes.TEXT_RE.finditer(html.unescape(re.sub(r"<[^>]+>", " ", body))):
        got = id_shapes.PARTS_RE.match(m.group(1))
        if got and got["num"][0].isdigit():
            seen.setdefault(got["head"], f'{got["head"]}-{got["num"].split("-")[0]}')
    return {k: seen[k] for k in id_shapes.KINDS if k in seen}


def _id_guide(m: dict, body: str, href: Callable[[str], str | None] | None) -> str:
    """ID の読み方: 文書の ID の組み立て（目録の legend）と、この頁に出る文書の中の ID の種類（名前と文書は id_shapes の 1 か所）。"""
    lg = m["catalog"].get("legend") if isinstance(m["catalog"].get("legend"), dict) else {}
    def plain(v) -> str:   # 最初の文だけ。長い但し書きは成果物一覧の凡例にある
        s = _s(v)
        head = s.split("（", 1)[0].strip()
        return head if len(s) > 24 and head else s.split("。", 1)[0]
    rows = [[part, esc(k), esc(plain(v))] for part, key in (("工程の文字", "stages"), ("番号", "numbers"), ("様式の記号", "forms"))
            for k, v in (lg.get(key) or {}).items()]
    out = ["<h3>ID の読み方</h3>",
           _p("文書と、文書の中の 1 行ずつには ID が付いている。下線の付いた ID を押すと、その ID の載っている所へ移る。")]
    if rows:
        ex = next((d for d in m["documents"] if re.fullmatch(r"DOC-[A-Z]\d{2}", d["id"]) and d["id"][4] in (lg.get("stages") or {})
                   and d["id"][4] == "R"), None)
        how = "文書の ID は「DOC-」の後に、工程の文字と 2 桁の番号を付けた物である。"
        if ex:
            how += f'例えば {ex["id"]} は、工程が {ex["id"][4]}（{plain(lg["stages"][ex["id"][4]])}）、番号が {ex["id"][5:]} の「{ex["name"]}」である。'
        out.append("<h4>文書の ID</h4>" + _p(how) + _table("文書の ID", [("部分", "short"), ("書き方", "short"), ("意味", "text")], rows))
    names = {_s(d.get("id")): _s(d.get("name")) for d in m["catalog"].get("documents") or [] if isinstance(d, dict)}
    hidden = {_s(d.get("id")) for d in m["catalog"].get("documents") or []
              if isinstance(d, dict) and m.get("public") and tailor.internal(d) and not tailor.published(d)}

    def where(kind: str) -> str:
        docs = [i for i in id_shapes.KIND_DOCS[kind] if i in names and i not in hidden]
        return "<br>".join(f"{_doc_links([i], href)} {esc(names[i])}" for i in docs) or "公開していない文書"
    seen = _seen_ids(body)
    if seen:
        out.append("<h4>文書の中の ID</h4>" + _p("頭の文字が、何の番号かを表す。この頁に出る物だけを示す。ほかの物は成果物一覧の凡例にある。")
                   + _table("文書の中の ID", [("頭の文字", "short"), ("何の番号か", "text"), ("例", "id"), ("一覧が載っている文書", "text")],
                            [[k, esc(id_shapes.KIND_NAMES[k]), _ids([i]), where(k)] for k, i in seen.items()]))
    return "".join(out)


def _flow_home(m: dict, href: Callable[[str], str | None] | None) -> str:
    """システム化業務フロー（業務の全体）の元の節への案内。節は目録の図の置き場所から引く。"""
    for d in m["catalog"].get("documents") or []:
        for part in (d.get("parts") or []) if isinstance(d, dict) and d.get("status") != "廃止" else []:
            if isinstance(part, dict) and any(isinstance(f, dict) and f.get("kind") == "system_flow" for f in part.get("figures") or []):
                h = href(_s(d.get("id"))) if href else None
                name = f'{_s(d.get("id"))} {_s(d.get("name"))}の「{_s(part.get("name"))}」'
                link = f'<a href="{esc(h)}#p{esc(_s(part.get("part")))}">{esc(name)}</a>' if h else esc(name)
                return _ph(f"システム化業務フローの元の節（図と対になる表がある）: {link}", "meta")
    return ""


def _fig(figure: Callable | None, kind: str, purpose: str, **kw) -> str:
    """図。作る側への注記（短い名前やアイコンの書き足し・推したもの）と、この頁に無い「下の表」への案内は外す（読む人には使えない）。"""
    return MAKER_NOTE.sub("", figure(kind, purpose=purpose, **kw)) if figure else ""


def default_figure(srcs: dict, today: str) -> Callable:
    import diagrams

    def fig(kind: str, purpose: str = "", design: bool = False, of: str | None = None, **opts) -> str:
        return diagrams.render_figure(kind, figure_data(srcs, design), doc_id=DOC_ID, of=of, purpose=purpose, **opts)
    return fig


def body_html(m: dict, figure: Callable | None = None, map_figure: str = "",
              href: Callable[[str], str | None] | None = None) -> tuple[str, list[tuple[int, str, str, str]]]:
    """章の HTML と目次（段, 番号, 名前, アンカー）。figure(kind, purpose=, design=, of=, **opts) は図の HTML を返す。"""
    pj = m["project"]
    out: list[str] = []
    toc: list[tuple[int, str, str, str]] = []
    appr = m["approval"]
    approved = f'{_s(appr["version"])}（{_s(appr.get("date")) or "日付の記載が無い"}）' if appr else ""
    # 記録が無いときの「分からない」は、読む前の人には何のことか分からないので帯に出さず、13 章だけに書く
    pending = "" if not m["impact"]["recorded"] else f"<span>{esc(CHANGES)} {esc(impact_label(m['impact']))}</span>"
    out.append('<div class="fresh">'
               f'<span>作った日 {esc(m["today"])}</span>'
               f'<span>最新の承認 {esc(approved) or "無い（作成中）"}</span>{pending}</div>')

    def doc_of(tail: str, label: str) -> str:
        o = owner(m, tail)
        return f"{_doc_links([o[0]], href)} {esc(o[1])}" if o else esc(label)

    def missing(tail: str, label: str, what: str, before: str = "") -> str:
        return _ph(f"{esc(before)}{doc_of(tail, label)}がまだ無い。{esc(what)}", "empty")

    def src(tail: str, label: str, fields: str) -> str:
        trace = "" if m.get("public") else "。元のファイルは「原本との対応（社内向け）」にある"   # 公開の版は公開の木に無い頁を案内しない
        return _ph(f"元の文書: {doc_of(tail, label)}（{esc(fields)}）{trace}", "meta")

    def chapter(i: int, body: str) -> None:
        anchor, name, lead = CHAPTERS[i]
        toc.append((1, str(i + 1), name, anchor))
        out.append(f'<h2 id="{anchor}"><span class="no">{i + 1}</span>{esc(name)}</h2>{_p(lead, "sec-lead")}{body}')

    # 1 この文書と読む順
    stages = {"最初の 1 時間": [2, 3, 8], "1 日目": [4, 5, 6, 7, 9, 10, 11], "1 週目": [12, 13, 14]}
    b = []
    for st, chs in stages.items():
        links = "・".join(f'<a href="#{CHAPTERS[c - 1][0]}">{c} {esc(CHAPTERS[c - 1][1])}</a>' for c in chs)
        qs = "".join((_dated if qq == NEXT_Q else str)(
            f'<li>{esc(qq)}<details><summary>答え</summary><p>{esc(a)}（<a href="#{anc}">{esc(CHAPTERS[[c[0] for c in CHAPTERS].index(anc)][1])}</a>）</p></details></li>')
            for s, qq, a, anc in m["questions"] if s == st)
        b.append(f'<h3>{esc(st)}</h3><p>読む章: {links}</p>' + (f"<p>確かめの問い:</p><ul>{qs}</ul>" if qs else ""))
    chapter(0, "".join(b) + GUIDE)
    # 2 目的と目標
    b = [_table("案件", [("項目", "short"), ("値", "text")],
                [["案件の名前", esc(_s(pj.get("name")))], ["業務の分野", esc(_s(pj.get("domain")))],
                 ["作り方", esc({"standard": "新しく作る（スクラッチ開発）", "migration": "いまのシステムから移す（マイグレーション）"}.get(_s(pj.get("project_type")), _s(pj.get("project_type"))))]])]
    if not m["has_plan"]:
        b.append(missing("04-plan/plan.yaml", "PJ 計画", "PJ 計画で決める"))
    else:
        b.append("<h3>目的</h3>")
        b.append(_table("目的", [("目的", "text"), ("どう測るか", "text")], [[esc(p["text"]), esc(p["measure"])] for p in m["purpose"]])
                 if m["purpose"] else _p("目的がまだ書かれていない（PJ 計画書で決める）", "empty"))
        b.append("<h3>目標</h3>")
        if m["goal_policy"]:
            b.append(_p(m["goal_policy"]))
        b.append(_table("目標", [("観点", "short"), ("目標", "text"), ("達成の基準", "text"), ("判定の時期", "mid")],
                        [[esc(g["aspect"]), esc(g["goal"]), esc(g["criteria"]), esc(g["when"])] for g in m["goals"]])
                 if m["goals"] else _p("目標がまだ書かれていない（PJ 計画書で決める）", "empty"))
        b.append(src("04-plan/plan.yaml", "PJ 計画", "目的と PJ の目標"))
    chapter(1, "".join(b))
    # 3 範囲
    if not m["has_scope"]:
        b = [missing("scope.yaml", "範囲の整理", "要件定義の範囲の整理で作る")]
    else:
        b = [_fig(figure, "scope", "システムで作る範囲と作らない範囲")]
        b.append("<h3>作るもの</h3>" + (_p("対応する業務は、同じ要望や RFP の項目を根拠に持つ業務要件の業務を示す。「—」は、中身か、結び付く業務要件が書かれていないことを表す。", "meta") + _table("作るもの", [("作るもの", "mid"), ("中身", "text"), ("対応する業務", "mid")],
                                              [[esc(x["name"]), esc(x["text"]), "<br>".join(esc(n) for n in x["business"])] for x in m["in_scope"]])
                                       if m["in_scope"] else _p("作るものの定めが無い", "empty")))
        b.append("<h3>作らないもの</h3>" + (_table("作らないもの", [("作らないもの", "text"), ("理由", "text")],
                                                  [[esc(o["item"]), esc(o["reason"])] for o in m["out_scope"]])
                                           if m["out_scope"] else _p("対象外の定めが無い（作らないものが無いのは欠けと読む）", "tag")))
        b.append("<h3>前提と制約</h3>" + (_table("前提と制約", [("区分", "short"), ("内容", "text"), ("根拠", "refs")],
                                                [[x["kind"], esc(x["text"]), _ids(x["basis"])] for x in m["premises"]])
                                          if m["premises"] else _p("前提と制約の定めが無い", "empty")))
        b.append(src("scope.yaml", "範囲の整理", "対象・対象外・前提・制約"))
    chapter(2, "".join(b))
    # 4 業務の全体
    if not m["has_business"]:
        b = [missing("business-requirements.yaml", "業務要件", "", before="業務要件定義の前。")]
    else:
        b = [_fig(figure, "business_overview", "誰がどこで何をしていて、どの業務をシステムが受け持つか"),
             _fig(figure, "system_flow", "業務の端から端までの流れで、誰がどのシステムで何をするか"), _flow_home(m, href),
             _fig(figure, "process_map", "業務の並びと関わる人"),
             _table("業務ごとの業務要件", [("ID", "id"), ("業務", "mid"), ("業務要件の数", "num")],
                    [[_ids([p["id"]]), esc(p["name"]), str(p["count"])] for p in m["processes"]]),
             src("business-requirements.yaml", "業務要件", "業務の一覧と、業務ごとの業務要件の数")]
    chapter(3, "".join(b))
    # 5 システムの全体
    if not m["system_stage"]:
        b = [missing("03-system/architecture.yaml", "アーキテクチャの案", "要件定義のアーキテクチャの案で作る")]
    else:
        b = [f'<p><span class="tag">{esc(m["system_stage"])}</span></p>',
             _fig(figure, "architecture", "利用者からデータまでの層と、各層の技術", design=m["system_stage"] == "設計の値"),
             _table("構成", [("構成の要素", "mid"), ("技術", "text"), ("受け持ち", "text")],
                    [[esc(c["name"]), esc(c["tech"]), esc(c["what"])] for c in m["containers"]])]
        if m["tech"]:
            b.append("<h3>技術スタック</h3>" + _table("技術スタック", [("層", "short"), ("選んだもの", "text"), ("状態", "short")],
                                                    [[esc(t["layer"]), esc(t["choice"]), esc(t["status"])] for t in m["tech"]]))
    chapter(4, "".join(b))
    # 6 インフラの全体
    if not m["infra_stage"]:
        b = [missing("04-plan/infra-policy.yaml", "インフラ方針", "要件定義のインフラ方針で作る")]
    else:
        b = [f'<p><span class="tag">{esc(m["infra_stage"])}</span></p>',
             _fig(figure, "cloud_overview", "クラウドの中のどこに何を置き、どう通信するか",
                  of="design" if m["infra_stage"] == "設計の値" else None),
             _table("環境", [("ID", "id"), ("環境", "short"), ("役割", "text"), ("置き場所", "mid")],
                    [[esc(e["id"]), esc(e["name"]), esc(e["role"]), esc(e["place"])] for e in m["environments"]])
             if m["environments"] else _p("環境の一覧がまだ無い", "empty")]
    chapter(5, "".join(b))
    # 7 規模
    b = [_table("作るものの規模", [("段", "short"), ("もの", "mid"), ("数", "num"), ("数え方", "text"), ("文書", "mid")],
                [[esc(r["stage"]), esc(r["what"]), esc(r["count"]) if r["count"] is not None else "—（まだ無い）",
                  esc(r["field"]) if r["rel"] else "", _doc_links(r["docs"], href)] for r in m["size"]])]
    chapter(6, "".join(b))
    # 8 体制と会議体
    b = [_fig(figure, "org", "誰が何を決めるか")]
    b.append("<h3>役割と担当</h3>" + (_table("体制", [("役割", "mid"), ("担当", "mid"), ("受け持ち", "text")],
                                            [[esc(t["role"]), esc(t["who"]), esc(t["duty"])] for t in m["team"]])
                                     if m["team"] else _p("体制がまだ書かれていない（PJ 計画書で決める）", "empty")))
    b.append("<h3>会議体</h3>" + (_table("会議体", [("会議体", "mid"), ("頻度", "short"), ("ここで決めること", "text")],
                                        [[esc(x["name"]), esc(x["when"]), esc(x["decides"])] for x in m["meetings"]])
                                 if m["meetings"] else _p("会議体がまだ書かれていない（PJ 計画書で決める）", "empty")))
    if m["deciders"]:
        b.append("<h3>誰が何を決めるか</h3>" + _table("決める人", [("人", "mid"), ("決めること", "text")],
                                                    [[esc(x["who"]), esc(x["decides"])] for x in m["deciders"]]))
    b.append("<h3>質問の窓口</h3>" + (_table("質問の窓口", [("聞く人", "mid"), ("聞く場所", "text")], [[esc(m["contact"]["who"]), esc(m["contact"]["where"])]])
                                    if m["contact"] else _p("質問の窓口が決まっていない。開発側の PM に確かめる", "tag")))
    chapter(7, "".join(b))
    # 9 日程
    day = dt.date.fromisoformat(m["today"]) if re.fullmatch(r"\d{4}-\d{2}-\d{2}", m["today"]) else None
    # 比べないのは今月の線だけ（図の全体を囲むと、フェーズの日付の作り直し忘れが止まらない。見直し 4904f372 の B）
    b = [_fig(figure, "master_schedule", "フェーズごとの大日程と今日の位置", dated=_dated, **({"today": day} if day else {}))
         if m["phases"] else ""]
    b.append(_dated(_p(f'今日（{m["today"]}）の次のマイルストーン: {m["next_milestone"]["name"]}（{m["next_milestone"]["date"]}）')
                    if m["next_milestone"] else _p(f'今日（{m["today"]}）より後のマイルストーンが無い', "empty")))
    b.append(_table("マイルストーン", [("マイルストーン", "mid"), ("日付", "short"), ("承認", "short")],
                    [[esc(x["name"]), esc(x["date"]), esc(x["gate"])] for x in m["milestones"]])
             if m["milestones"] else _p("マイルストーンがまだ書かれていない（PJ 計画書で決める）", "empty"))
    chapter(8, "".join(b))
    # 10 決まったこと
    if not m["has_decisions"]:
        b = [missing("00-project/decisions.yaml", "決定の記録", "決まったことは決定の記録に残す")]
    else:
        areas = "・".join(f"{a} {n}" for a, n in sorted(m["decision_areas"].items(), key=lambda x: (-x[1], x[0])))
        b = [_p(f'決定 {m["n_decisions"]} 件（置き換えられた決定を除く）。分野ごと: {areas or "—"}'),
             _ph(f'新しい順に {DECISIONS_TOP} 件まで、決めたことは {SHORT} 字までを出す。全文と全件は決定の記録'
                 f'（{_doc_links(["DOC-P14"], href)}）にある。影響する ID は {AFFECTS_TOP} 件までと件数を出す。', "meta"),
             # 列は 6 つにし、参照の列は幅に上限のある c-refs にする。経緯の欠けの札は ID の列（折り返さない）でなく決めたことの列に
             # 置く（1280px 幅で表が枠を超えていた。見直し 4904f372 の C）
             _table("新しい順の主な決定", [("ID", "id"), ("決めたこと", "text"), ("決めた日と人", "refs"), ("根拠", "refs"),
                                          ("影響する ID", "refs"), ("置き換えた決定", "refs")],
                    [[_ids([d["id"]]),
                      esc(_short(d["decision"])) + "".join(f' <span class="tag">経緯が無い（{esc(x)}）</span>' for x in d["lacks"]),
                      esc(d["on"]) + ("<br>" + esc(_who(d["by"])) if d["by"] else ""), _ids(d["basis"]),
                      (f'{len(d["affects"])} 件 ' + _ids(d["affects"][:AFFECTS_TOP])) if d["affects"] else "", _ids(d["supersedes"])]
                     for d in m["decisions"]])]
    chapter(9, "".join(b))
    # 11 まだ決まっていないこと
    sent = sum(1 for i in m["inquiries"] if naming.sumi(i["status"]) == "送付済")
    b = [f'<h3>回答の無い問合せ: {len(m["inquiries"])} 件（送付済 {sent} 件・まだ送っていないもの {len(m["inquiries"]) - sent} 件）</h3>']
    if len(m["inquiries"]) > INQUIRIES_TOP:
        b.append(f'<p class="meta">期限の近い順に {INQUIRIES_TOP} 件を出す。残り {len(m["inquiries"]) - INQUIRIES_TOP} 件と問いの全文は'
                 f'問合せ一覧（{_doc_links(["DOC-P11"], href)}）にある。</p>')
    if m["inquiries"]:
        b.append(_table("回答の無い問合せ", [("ID", "id"), ("問い", "text"), ("状態", "short"), ("回答する側", "short"), ("期限", "short"),
                                           ("止めているもの", "mid")],
                        [[_ids([i["id"]]), esc(_short(i["question"])), esc(i["status"]), esc(i["side"]), esc(i["due"]),
                          (f'{len(i["blocks"])} 件 ' + _ids(i["blocks"][:5])) if i["blocks"] else ""] for i in m["inquiries"][:INQUIRIES_TOP]]))
    b.append(f'<h3>対応中・未着手のリスク: {len(m["risks"])} 件</h3>')
    if m["risks"]:
        b.append(_table("リスク", [("ID", "id"), ("リスク", "text"), ("影響", "short"), ("状態", "short"), ("担当", "mid")],
                        [[_ids([r["id"]]), esc(r["label"]), esc(r["impact"]), esc(r["status"]), esc(r["owner"])] for r in m["risks"]]))
    b.append(f'<h3>設計の課題: {len(m["issues"])} 件</h3>')
    if m["issues_run"] is None:
        b.append(_p("設計はまだ始まっていない", "empty"))
    elif m["issues_run"] == "":
        b.append(_p("設計の作業の記録に、課題が書かれていない", "empty"))
    else:
        b.append(_p(f'設計の作業で見つかり、まだ決着していない課題（設計の作業の記録 {m["issues_run"]} から）', "meta") + (
            _table("設計の課題", [("No", "num"), ("課題", "text"), ("関わる ID", "refs")],
                   [[str(n), esc(x), _ids(list(dict.fromkeys(id_shapes.REF_RE.findall(x)))[:AFFECTS_TOP])] for n, x in enumerate(m["issues"], 1)])
            if m["issues"] else ""))
    chapter(10, "".join(b))
    # 12 言葉
    if not m["has_glossary"]:
        b = [missing("shared/glossary.yaml", "用語集", "", before="用語集の前。")]
    else:
        b = [_table("最初に覚える言葉", [("用語", "short"), ("意味", "text"), ("避ける言い方", "mid"), ("使われている回数", "num")],
                    [[esc(t["term"]), esc(t["definition"]), esc(t["avoid"]), str(t["count"])] for t in m["terms"]])
             if m["terms"] else _p("確定した用語がまだ無い", "empty")]
    chapter(11, "".join(b))
    # 13 前回からの変化
    imp = m["impact"]
    b = []
    if appr:
        b.append(_p(f"最新の承認: {approved}"))
        b.append(_table("改版の記録（新しい 5 件）", [("版", "short"), ("日付", "short"), ("文書", "mid"), ("変更の概要", "text")],
                        [[esc(_s(r.get("version"))), esc(_s(r.get("date"))), esc(_s(r.get("docs"))), esc(_s(r.get("summary")))]
                         for r in reversed(m["revisions"])]))
    else:
        b.append(_p("承認の記録が無い（最初の版）", "empty"))
    if imp["unknown"]:
        b.append(f"<h3>{esc(CHANGES)}: {esc(impact_label(imp))}</h3>")
        b.append(_p("数が分かるまでは、反映の漏れが残っているかもしれないものとして読む。次の承認の前に、開発側が確かめて記録する", "empty"))
    elif not imp["recorded"]:
        b.append(f"<h3>{esc(CHANGES)}: {esc(impact_label(imp))}</h3>")
    else:
        b.append(f'<h3>{esc(CHANGES)}: {esc(impact_label(imp))}</h3>')
        b.append(_p(f'うち、もっと後の工程で確かめると決めた物 {imp["later"]} 件。ほかに、確かめ終えた物 {imp["done"]} 件', "meta"))
        if imp["by_file"]:
            names = {d["id"]: d["name"] for d in m["documents"]}
            b.append(_table("反映をまだ確かめていない文書", [("確かめる文書", "text"), ("工程", "short"), ("件数", "num"), ("変わった要件・決定", "refs")],
                            [["<br>".join(f"{_doc_links([i], href)} {esc(names.get(i, ''))}" for i in g["docs"]) or "文書に載っていない定義",
                              esc(g["stage"]), str(g["count"]), _ids(g["origins"][:5])] for g in imp["by_file"]]))
    chapter(12, "".join(b))
    # 14 どこに何があるか
    b = [map_figure]
    by_stage: dict[str, list[dict]] = {}
    for d in m["documents"]:
        by_stage.setdefault(d["stage"], []).append(d)
    heads = [("成果物", "mid"), ("何が書いてあるか", "text")] + ([("状態", "short")] if m["made"] is not None else [])
    for st, ds in by_stage.items():
        b.append(f"<h3>{esc(st)}</h3>")
        b.append(_table(f"{st}の成果物", heads,
                        [[(_doc_links([d["id"]], href) + " " + esc(d["name"]) + (' <span class="tag">社内向け</span>' if d["internal"] else "")),
                          esc(d["summary"])] + ([esc(d["state"])] if m["made"] is not None else []) for d in ds]))
    chapter(13, "".join(b))
    page = "".join(out)
    return page.replace(GUIDE, _id_guide(m, page, href), 1), toc


# ---------------------------------------------------------------- 検査（OB-C1・OB-C5）
def findings(srcs: dict) -> list[tuple[str, str, str]]:
    """(番号, 場所, 文)。番号は spec_check と check-levels.yaml の番号:
    OB1 書いた原本の 2・3・8・9 章の元の欄の欠け（高。フェーズゲートでエラー）/ OB2 質問の窓口・決定の根拠の欠けと、
    PJ 計画・範囲の原本そのものが無いこと（低。止めない。設計 2 章 OB-8・5 章）/
    OB5 影響の要確認の組の残り（高）。OB-C2（作り直し忘れ）は render.py --check、OB-C3（社内向けの扱い）は目録と build_pages、
    OB-C4（リンク切れ）は site_links が見る。"""
    out: list[tuple[str, str, str]] = []
    plan_rel, _ = find(srcs, "04-plan/plan.yaml")
    scope_rel, _ = find(srcs, "scope.yaml")
    plan, scope = _doc(srcs, "04-plan/plan.yaml"), _doc(srcs, "scope.yaml")
    where_plan = plan_rel or "docs/01-requirements/04-plan/plan.yaml"
    if not plan:   # 原本そのものが無い: 止めない（PJ 計画の検査 O1〜O3・Z1〜Z5 も plan.yaml の無い案件を見ない）
        out.append(("OB2", where_plan, "plan.yaml がまだ無い（案件概要の 2・8・9 章は「まだ無い」と出る）"))
        out.append(("OB2", where_plan, "質問の窓口（plan.yaml の onboarding.contact）が無い（案件概要の 8 章）"))
    # 欄があるかでなく、頁に出る値があるかで見る（空の行・方針だけの目標・フェーズの無い大日程を通していた。
    # 独立レビュー rev83 の指摘 10）。値は頁と同じ model から取る
    pm = model(srcs, {}, {}, "") if (plan or scope) else {}
    shown = {"purpose": any(x["text"] for x in pm.get("purpose") or []),
             "project_goals": any(g["goal"] for g in pm.get("goals") or []),
             "team": any(t["role"] or t["who"] for t in pm.get("team") or []),
             "meetings": any(x["name"] for x in pm.get("meetings") or []),
             "master_schedule": any(x["name"] for x in pm.get("phases") or []),
             "milestones": any(x["name"] and x["date"] for x in pm.get("milestones") or []),
             "in_scope": any(x["name"] for x in pm.get("in_scope") or []),
             "out_of_scope": any(o["item"] for o in pm.get("out_scope") or [])}
    if plan:
        for key, ch in (("purpose", 2), ("project_goals", 2), ("team", 8), ("meetings", 8), ("master_schedule", 9), ("milestones", 9)):
            if not shown[key]:
                out.append(("OB1", where_plan, f"plan.yaml の {key} に頁に出す値が無い（案件概要の {ch} 章）"))
        c = (plan.get("onboarding") or {}).get("contact") if isinstance(plan.get("onboarding"), dict) else None
        if not (isinstance(c, dict) and _s(c.get("who"))):
            out.append(("OB2", where_plan, "質問の窓口（plan.yaml の onboarding.contact）が無い（案件概要の 8 章）"))
    where_scope = scope_rel or "docs/01-requirements/01-requests/scope.yaml"
    if not scope:
        out.append(("OB2", where_scope, "scope.yaml がまだ無い（案件概要の 3 章は「まだ無い」と出る）"))
    else:
        for key in ("in_scope", "out_of_scope"):
            if not shown[key]:
                out.append(("OB1", where_scope, f"scope.yaml の {key} に頁に出す値が無い（案件概要の 3 章）"))
    dec_rel, _ = find(srcs, "decisions.yaml")
    for d in _rows(_doc(srcs, "decisions.yaml").get("items")):
        lack = [w for w, k in (("決めた日", "decided_on"), ("決めた人", "decided_by"), ("根拠", "basis")) if not d.get(k)]
        if lack:
            out.append(("OB2", dec_rel or "", f"{_s(d.get('id'))} の経緯が無い（{'・'.join(lack)}。案件概要の 10 章に札が付く）"))
    imp = _impact(srcs, {})
    stale, later = imp["stale"], imp["later"]
    if imp["unknown"]:
        out.append(("OB5", REVIEWS, f"影響の確かめの記録で要確認の組の数を確かめられない（{imp['unknown']}。"
                                    "tools/impact.py --stage … --record で記録を作り直し、confirm で確認済にする）"))
    elif stale:
        out.append(("OB5", REVIEWS, f"影響の要確認の組が {stale} 件残っている（うち後の段で確かめる組 {later} 件。"
                                    "tools/impact.py --stage で確かめ、confirm で確認済にする）"))
    return out


def check(srcs: dict, gate: bool = False) -> list[tuple[str, str, str]]:
    """(強さ, 検査, 文)。OB-C1 原本の欄の欠け（2・3・8・9 章の欄はフェーズゲートでエラー。窓口と決定の根拠は警告のまま）、
    OB-C5 影響の要確認の残り（フェーズゲートでエラー）。"""
    hard = "エラー" if gate else "警告"
    names = {"OB1": (hard, "OB-C1"), "OB2": ("警告", "OB-C1"), "OB5": (hard, "OB-C5")}
    return [(*names[code], msg) for code, _where, msg in findings(srcs)]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=".")
    ap.add_argument("--check", action="store_true", help="欠け（OB-C1）と要確認の残り（OB-C5）を出す")
    ap.add_argument("--gate", action="store_true", help="フェーズゲート・凍結の前: 2・3・8・9 章の欄の欠けと要確認の残りをエラーにする")
    a = ap.parse_args(argv)
    if not a.check:
        ap.print_help()
        return 0
    srcs, _project = load_sources(pathlib.Path(a.root))
    found = check(srcs, gate=a.gate)
    for lv, code, msg in found:
        print(f"{lv} {code}: {msg}")
    print(f"onboarding: エラー {sum(1 for x in found if x[0] == 'エラー')} 件・警告 {sum(1 for x in found if x[0] == '警告')} 件")
    return 1 if any(x[0] == "エラー" for x in found) else 0


if __name__ == "__main__":
    sys.exit(main())
