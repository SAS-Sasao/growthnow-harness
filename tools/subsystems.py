#!/usr/bin/env python3
"""subsystems — システム要件定義書をサブシステムごとに分けて作る（オーナー回答 2026-12-20「大規模になるほどサブシステムごと」）。

原本の形（.claude/skills/req-docs/references/schemas.md「サブシステム」）:
  - 定義はアーキテクチャの原本（docs/01-requirements/03-system/architecture.yaml）の subsystems に置く
      subsystems: [{id: SS-01, name, label, scope, owner, processes: [BP-01…], links: [{to: SS-02, what}]}]
      subsystems_common: {owner, scope}   # 共通の部分の持ち主（任意）
  - システム要件の行は subsystem で属する先を持つ: SS-01 / [SS-01, SS-02]（複数に属する）/ 共通（全体に共通）
  - 機能要件（items）と想定の画面（screens）は割り当てが要る（無いと spec_check の H1）。
    非機能要件・アーキテクチャ・技術スタック・用語・範囲は書かなければ共通（全体の版に載る）

生成（tools/render.py が呼ぶ）:
  - 定義が無ければ今までどおり 1 冊
  - 定義があれば、目録で split を持つ文書（DOC-R02）を「全体の版」（もとの ID）と「サブシステム別の版」（ID-SS01 …）に分ける
    全体の版: サブシステムの構成（一覧・関係の図・各版への参照）＋ 共通の行（と割り当ての無い行）
    サブシステム別の版: そのサブシステムの行（複数に属する行は属する全部の版に載る）。共通の章は全体の版を参照

使い方（割り当ての案を出して原本に書く。/req-team の「サブシステムごとに作る」モードが使う）:
  uv run python tools/subsystems.py survey             # 業務ごとの機能・画面の数と使う人（分け方を決める材料）
  uv run python tools/subsystems.py suggest            # 割り当ての案（.claude/state/tmp/subsystems-plan.yaml にも書く）
  uv run python tools/subsystems.py apply [--plan P]   # 案を原本に書く（subsystem の無い行だけ。人が案を直してから）
  uv run python tools/subsystems.py status             # サブシステムごとの件数・割り当ての無い行
"""
from __future__ import annotations

import argparse
import copy
import html
import pathlib
import re
import sys

sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
import deliverable_paths as DP  # noqa: E402
import id_shapes  # noqa: E402
import req_model as RM  # noqa: E402
import source_yaml as yaml  # noqa: E402
import tailor  # noqa: E402

ROOT = pathlib.Path(__file__).resolve().parent.parent
COMMON = "共通"
KEY = "subsystem"
DEF_FILE = "architecture.yaml"                       # 定義の置き場所（要件の 03-system）
DEF_DIR = "docs/01-requirements/03-system"
SS_ID = re.compile(rf"^{id_shapes.FORMAT['SS']}$")
# 行を絞るファイルと項目（{ファイル名: (項目, …)}）。必須は割り当てが要るもの
ROW_KEYS = {"functional-requirements.yaml": ("items", "screens"), "nonfunctional-requirements.yaml": ("items",),
            "architecture.yaml": ("items",), "tech-stack.yaml": ("items",)}
REQUIRED = {"functional-requirements.yaml": ("items", "screens")}
WHOLE = ("architecture.yaml", "tech-stack.yaml")     # 図が全体で 1 枚の原本。サブシステム別の版では全体の版を参照
COMMON_SCREEN_TYPES = ("ログイン・認証", "メニュー")  # どのサブシステムにも入口になる画面（割り当ての案は共通）
PLAN = ".claude/state/tmp/subsystems-plan.yaml"
NAMES_KEY = "(subsystems:others)"                    # 絞った版で落とした行の名前（ID を名前で見せるため。.yaml で終わらない）


# ---------------------------------------------------------------- 定義と割り当て
def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _fname(rel) -> str:
    """原本のファイル名（{相対パス: 中身} でも {stem: 中身}（diagrams.load_data の形）でも）。"""
    n = pathlib.PurePosixPath(str(rel)).name
    return n if n.endswith(".yaml") or n.startswith("(") else f"{n}.yaml"


def definitions(docs) -> list[dict]:
    """原本の集まり（{相対パス: 中身} か {ファイル名の stem: 中身}）から、サブシステムの定義の並び。無ければ []。"""
    for rel, doc in (docs or {}).items():
        name = pathlib.PurePosixPath(str(rel)).name
        if name in (DEF_FILE, "architecture") and isinstance(doc, dict) and isinstance(doc.get("subsystems"), list):
            if "/" in str(rel) and not str(rel).startswith(DEF_DIR):
                continue   # 設計の architecture.yaml は見ない
            return [x for x in doc["subsystems"] if isinstance(x, dict) and _s(x.get("id"))]
    return []


def common_info(docs) -> dict:
    for rel, doc in (docs or {}).items():
        if pathlib.PurePosixPath(str(rel)).name in (DEF_FILE, "architecture") and isinstance(doc, dict) \
                and isinstance(doc.get("subsystems_common"), dict):
            return doc["subsystems_common"]
    return {}


def of(row) -> list[str]:
    """行の属する先: [] 割り当て無し・["共通"]・["SS-01", …]。"""
    if not isinstance(row, dict):
        return []
    v = row.get(KEY)
    vals = v if isinstance(v, list) else ([v] if v not in (None, "") else [])
    return [x for x in dict.fromkeys(_s(x) for x in vals) if x]


def in_ss(row, ss: str) -> bool:
    return ss in of(row)


def in_whole(row) -> bool:
    """全体の版に載るか: 共通と、割り当ての無い行（割り当て漏れを落とさない。spec_check の H1 が警告する）。"""
    o = of(row)
    return not o or COMMON in o


def short(ss_id: str) -> str:
    """成果物 ID の後ろに付ける形: SS-01 → SS01。"""
    return _s(ss_id).replace("-", "")


def label(d: dict) -> str:
    return _s(d.get("label") or d.get("name") or d.get("id"))


# ---------------------------------------------------------------- 絞った原本
def _rows(doc, key) -> list:
    v = doc.get(key) if isinstance(doc, dict) else None
    return v if isinstance(v, list) else []


def filter_doc(name: str, doc, ss: str | None):
    """1 つの原本を絞る。ss=None は全体の版（共通と割り当て無し）、ss は そのサブシステムの行。"""
    if not isinstance(doc, dict) or doc.get("_broken") or name not in ROW_KEYS:
        return doc
    out = dict(doc)
    for key in ROW_KEYS[name]:
        rows = _rows(doc, key)
        if not rows:
            continue
        out[key] = [r for r in rows if not isinstance(r, dict) or (in_whole(r) if ss is None else in_ss(r, ss))]
    if ss is not None and name == "functional-requirements.yaml":
        out.pop("screens_excluded", None)   # 共通の画面の除外の理由は全体の版にだけ載せる
    return out


def _show(rows: list, names: dict[str, str]) -> list:
    """人が読む面に出す写し: subsystem を ID でなく名前にする（SS-01 → 受注と出荷、共通 → 共通）。"""
    out = []
    for r in rows:
        if isinstance(r, dict) and of(r):
            r = {**r, KEY: "・".join(names.get(x, x) for x in of(r))}
        out.append(r)
    return out


def _ids(doc, keys) -> set[str]:
    return {_s(r.get("id")) for k in keys for r in _rows(doc, k) if isinstance(r, dict) and r.get("id")}


def _inq_refs(doc, keys) -> set[str]:
    out: set[str] = set()
    for k in keys:
        for r in _rows(doc, k):
            if isinstance(r, dict):
                out |= {_s(x) for x in RM.as_list(r.get("inquiry")) if _s(x)}
    return out


def view(srcs: dict, ss: str | None) -> dict:
    """{相対パス: 中身} を、全体の版（ss=None）かサブシステム別の版の分に絞る。
    サブシステム別の版では、問合せは「その版の行が指す・その版の行を止めている」ものだけ。
    落とした行の名前は NAMES_KEY に残す（他の版の機能を名前で見せる。リンクは他の版の頁へ張られる）。"""
    out: dict = {}
    dropped: list[dict] = []
    kept: set[str] = set()
    refs: set[str] = set()
    for rel, doc in srcs.items():
        name = pathlib.PurePosixPath(str(rel)).name
        if name not in ROW_KEYS or not isinstance(doc, dict) or doc.get("_broken"):
            out[rel] = doc
            continue
        if ss is not None and name in WHOLE:
            out[rel] = doc   # 章ごと全体の版を参照する（render の split で見せない）。原本はそのまま渡す
            continue
        f = filter_doc(name, doc, ss)
        names = {_s(x["id"]): _s(x.get("name")) or label(x) for x in definitions(srcs)}
        out[rel] = {k: (_show(v, names) if k in ROW_KEYS[name] and isinstance(v, list) else v) for k, v in f.items()}
        keys = ROW_KEYS[name]
        before = {_s(r.get("id")): r for k in keys for r in _rows(doc, k) if isinstance(r, dict) and r.get("id")}
        after = _ids(f, keys)
        kept |= after
        refs |= _inq_refs(f, keys)
        dropped += [{"id": i, "name": r.get("name"), "label": r.get("label")} for i, r in before.items() if i not in after]
    if ss is not None:
        for rel, doc in list(out.items()):
            if pathlib.PurePosixPath(str(rel)).name == "inquiries.yaml" and isinstance(doc, dict) and not doc.get("_broken"):
                keep = [q for q in _rows(doc, "items") if isinstance(q, dict)
                        and (_s(q.get("id")) in refs or {_s(x) for x in RM.as_list(q.get("blocks"))} & kept)]
                out[rel] = {**doc, "items": keep}
    if dropped:
        out[NAMES_KEY] = {"items": dropped}
    return out


def data_view(data: dict, ss: str | None) -> dict:
    """diagrams.load_data の形（{ファイル名の stem: 中身}）を絞る。図・Excel・スライドが使う。"""
    srcs = {f"{DEF_DIR}/{k}.yaml" if f"{k}.yaml" in ROW_KEYS else k: v for k, v in data.items()}
    if any(pathlib.PurePosixPath(k).name == "inquiries" for k in data):
        srcs = {("docs/01-requirements/shared/inquiries.yaml" if k == "inquiries" else k): v for k, v in srcs.items()}
    got = view(srcs, ss)
    back = {}
    for k, v in got.items():
        if k == NAMES_KEY:
            continue
        stem = pathlib.PurePosixPath(k).stem if str(k).endswith(".yaml") else k
        back[stem] = v
    return back


# ---------------------------------------------------------------- 数え上げ
def counts(srcs: dict) -> dict[str, dict[str, int]]:
    """{SS-01|共通|未割り当て: {機能: n, 帳票: n, データ: n, 外部IF: n, 画面: n, 非機能: n}}。複数に属する行はそれぞれに数える。"""
    defs = definitions(srcs)
    out: dict[str, dict[str, int]] = {_s(d["id"]): {} for d in defs}
    out[COMMON] = {}
    out["未割り当て"] = {}
    for rel, doc in srcs.items():
        name = _fname(rel)
        if name not in ("functional-requirements.yaml", "nonfunctional-requirements.yaml") or not isinstance(doc, dict):
            continue
        for key in ROW_KEYS[name]:
            for r in RM.live([x for x in _rows(doc, key) if isinstance(x, dict)]):
                kind = "画面" if key == "screens" else ("非機能" if name.startswith("non") else _s(r.get("kind")) or "機能")
                o = of(r) or (["未割り当て"] if key in REQUIRED.get(name, ()) else [COMMON])   # 非機能要件は書かなければ共通
                for t in o:
                    out.setdefault(t, {})
                    out[t][kind] = out[t].get(kind, 0) + 1
    return out


def multi_rows(srcs: dict) -> list[tuple[str, str, list[str]]]:
    """複数のサブシステムに属する行: [(ID, 名前, [SS…])]。"""
    out = []
    for rel, doc in srcs.items():
        name = _fname(rel)
        for key in ROW_KEYS.get(name, ()):
            for r in _rows(doc, key):
                o = [x for x in of(r) if x != COMMON]
                if isinstance(r, dict) and len(o) > 1:
                    out.append((_s(r.get("id")), _s(r.get("label") or r.get("name")), o))
    return out


# ---------------------------------------------------------------- 目録を分ける（render.py）
def html_name(d: dict) -> str:
    """その版の HTML のファイル名（同じフォルダの中なので名前だけで張れる）。"""
    return f"{DP.file_stem(d)}.html"


def _link(d: dict, text: str, part: str | None = None) -> str:
    return f'<a href="{html.escape(html_name(d))}{"#p" + html.escape(part) if part else ""}">{html.escape(text)}</a>'


def expand(catalog: dict, parts: dict, srcs: dict) -> tuple[dict, dict, dict]:
    """目録で split を持つ文書を、全体の版とサブシステム別の版に分ける。返す: (目録, {(文書, 章): [原本]}, {文書 ID: 絞った原本})。
    サブシステムの定義が無ければ、目録も章もそのまま（1 冊）。"""
    defs = definitions(srcs)
    if not defs or not any(isinstance(d.get("split"), dict) for d in catalog.get("documents") or []):
        return catalog, parts, {}
    arch_rel = next((r for r in srcs if pathlib.PurePosixPath(r).name == DEF_FILE and str(r).startswith(DEF_DIR)), None)
    cnt = counts(srcs)
    docs, views = [], {}
    parts = dict(parts)
    for d in catalog.get("documents") or []:
        sp = d.get("split") if isinstance(d.get("split"), dict) else None
        if not sp or d.get("status") == "廃止" or tailor.excluded(d):
            docs.append(d)
            continue
        row_parts = [str(x) for x in sp.get("rows") or []]
        whole_figs = {str(x) for x in sp.get("whole_figures") or []}
        base_name = _s(d.get("file_name") or d.get("name"))
        subs = []
        for s in defs:
            sid = _s(s["id"])
            sub = {k: v for k, v in d.items() if k not in ("split", "formerly", "refs", "parts")}
            sub["id"] = f"{d['id']}-{short(sid)}"
            sub["name"] = f"{d['name']}（{_s(s.get('name')) or label(s)}）"
            sub["file_name"] = f"{base_name}_{_s(s.get('name')) or label(s)}"
            nm = _s(s.get("name")) or label(s)
            owner = "・".join(RM.as_list(s.get("owner")))
            # この文書について（目的・概要・読む人）: そのサブシステムの範囲と持ち主を入れる（docstruct の about_sentences が読む）
            sub["purpose"] = (f"システム要件定義書のうち、サブシステム「{nm}」"
                              + (f"（{_s(s.get('scope'))}）" if _s(s.get("scope")) else "")
                              + "について、システムが何をするか（機能・画面・非機能）を決める文書である。"
                              + (f"このサブシステムの持ち主は{owner}である。" if owner else "")
                              + "全サブシステムに共通の部分（範囲・非機能要件・アーキテクチャ・技術スタック・用語）は全体の版で決める。")
            sub["summary"] = f"サブシステム「{nm}」に属する機能要件・想定の画面・非機能要件・未決と問合せ"
            sub["readers"] = ([{"who": owner, "why": "受け持つサブシステムの機能・画面を確かめ、設計に引き継ぐ"}] if owner else []) + \
                [r for r in d.get("readers") or [] if isinstance(r, dict)]
            # 成果物の関連の図: 全体の版の下に並べ（全体の版 → この版）、設計へは基本設計の文書（方式設計書・各一覧）にだけ引き継ぐ（公的な様式・活用シートは全体の版から）
            sub["feeds"] = [f for f in d.get("feeds") or [] if isinstance(f, dict) and str(f.get("to") or "").startswith("DOC-D")]
            sub["subsystem"] = sid
            sub["split_label"] = "サブシステム別"   # 成果物の関連の図の列の名前（もとのフェーズ・サブシステム別）
            sub["split_of"] = d["id"]
            sub["dir_name"] = DP.dir_name(d)   # 版は元の文書のフォルダに置く
            subs.append((s, sub))
        whole = {k: v for k, v in d.items() if k != "split"}
        whole["name"] = f"{d['name']}（全体）"
        whole["dir_name"] = DP.dir_name(d)
        whole["file_name"] = f"{base_name}_全体"
        whole["summary"] = (f"サブシステムの構成（{len(defs)} 個の分け方・やり取り・各版）、システム化の範囲、全サブシステムに共通の機能要件と想定の画面、"
                            "非機能要件、アーキテクチャ全体図、技術スタックの案、未決と問合せ")
        whole["feeds"] = list(d.get("feeds") or []) + [{"to": sub["id"], "what": "構成と共通の部分を前提に、サブシステムの行を分けて載せる"}
                                                      for _, sub in subs]
        ov = {"part": "0", "name": _s(sp.get("overview")) or "サブシステムの構成", "keys": ["subsystems", "subsystems_common"],
              "subsystem_overview": True, "section_name": "サブシステムの一覧とやり取り",   # 0-1 の節（原本の題「アーキテクチャ」ではなく）
              "lead": (f"システム要件を {len(defs)} 個のサブシステムに分けた。図でサブシステムの分け方とやり取りをつかみ、"
                       "表で各サブシステムの範囲・持ち主・行の数と、それぞれの版を確かめる。全サブシステムに共通の行は、この全体の版の各章に載せる。"),
              "figures": [{"kind": "subsystems", "purpose": "どのサブシステムに分けたか・何をやり取りするか・共通の部分は何か",
                           "detail": "下のサブシステムの一覧"}]}
        refs = "・".join(_link(sub, f"{_s(s.get('name')) or label(s)}") for s, sub in subs)
        wparts = [ov]
        for p in d.get("parts") or []:
            p = dict(p)
            if str(p["part"]) in row_parts:
                p["split_note"] = (f'<p class="fig-note">この章は全サブシステムに共通の行だけを載せる。サブシステムごとの行は各版にある: {refs}</p>')
            wparts.append(p)
        whole["parts"] = wparts
        if arch_rel:
            parts[(d["id"], "0")] = [arch_rel]
        docs.append(whole)
        views[d["id"]] = view(srcs, None)
        for s, sub in subs:
            sid = _s(s["id"])
            c = cnt.get(sid, {})
            sparts = []
            for p in d.get("parts") or []:
                p = dict(p)
                pn = str(p["part"])
                if pn in row_parts:
                    p["split_note"] = (f'<p class="fig-note">この版は「{html.escape(_s(s.get("name")) or label(s))}」の行だけを載せる'
                                       f'（{html.escape("・".join(f"{k} {v}" for k, v in c.items()) or "行は無い")}）。'
                                       f'全サブシステムに共通の行は{_link(whole, "全体の版", pn)}の同じ章にある。'
                                       'ほかのサブシステムにも属する行は、属する全部の版に載せた。</p>')
                    if pn in whole_figs:
                        p["figures"] = []
                    parts[(sub["id"], pn)] = list(parts.get((d["id"], pn), []))
                else:
                    p["split_note"] = f'<p class="fig-note">この章は全サブシステムに共通。{_link(whole, "全体の版", pn)}の同じ章を参照する。</p>'
                    p["see_only"] = True
                    p["figures"] = []
                sparts.append(p)
            sub["parts"] = sparts
            docs.append(sub)
            views[sub["id"]] = view(srcs, sid)
    return {**catalog, "documents": docs}, parts, views


def overview_rows(srcs: dict, catalog_docs: list[dict] | None = None, base_id: str = "") -> list[dict]:
    """全体の版の一覧の行: [{id, name, label, scope, owner, processes, counts, doc}]。共通の行も最後に足す。"""
    defs = definitions(srcs)
    cnt = counts(srcs)
    by_ss = {_s(d.get("subsystem")): d for d in catalog_docs or [] if d.get("subsystem")}
    out = []
    for s in defs:
        sid = _s(s["id"])
        out.append({"id": sid, "name": _s(s.get("name")) or label(s), "label": label(s), "scope": _s(s.get("scope")),
                    "owner": s.get("owner"), "processes": RM.as_list(s.get("processes")), "counts": cnt.get(sid, {}),
                    "doc": by_ss.get(sid)})
    ci = common_info(srcs)
    out.append({"id": COMMON, "name": "共通の部分", "label": "共通", "scope": _s(ci.get("scope")) or
                "全サブシステムに共通の機能・画面・非機能要件・アーキテクチャ・技術スタック・用語・範囲",
                "owner": ci.get("owner"), "processes": [], "counts": cnt.get(COMMON, {}), "doc": None})
    if cnt.get("未割り当て"):
        out.append({"id": "未割り当て", "name": "割り当ての無い行", "label": "未割り当て", "scope": "全体の版に仮に載せている。割り当てを決める",
                    "owner": None, "processes": [], "counts": cnt["未割り当て"], "doc": None})
    return out


def count_text(c: dict) -> str:
    order = ["機能", "画面", "帳票", "データ", "外部IF", "非機能"]
    keys = [k for k in order if c.get(k)] + [k for k in c if k not in order and c.get(k)]
    return "・".join(f"{k} {c[k]}" for k in keys) or "—"


def links_of(srcs: dict) -> list[dict]:
    """サブシステムの間のつながり: [{from, to, what}]（定義の links。自分へ・定義に無い先は除く）。"""
    out = []
    known = {_s(s["id"]) for s in definitions(srcs)}
    for s in definitions(srcs):
        for ln in s.get("links") or []:
            if isinstance(ln, dict) and _s(ln.get("to")) in known and _s(ln.get("to")) != _s(s["id"]):   # 知らない先は spec_check の H3
                out.append({"from": _s(s["id"]), "to": _s(ln["to"]), "what": _s(ln.get("what"))})
    return out


def _html_table(esc, cols: list[tuple[str, str]], rows: list[list[str]], aria: str) -> str:
    """文書の表と同じ形（1 行 = 1 つの tbody.rec。狭い画面では項目名つきの札になる）。セルは HTML のまま受ける。"""
    head = "".join(f'<th class="{c}" scope="col">{esc(h)}</th>' for h, c in cols)
    body = "".join('<tbody class="rec"><tr>' + "".join(f'<td class="{c}" data-label="{esc(h)}">{v}</td>' for (h, c), v in zip(cols, r))
                   + "</tr></tbody>" for r in rows)
    return (f'<div class="table-wrap" tabindex="0" role="region" aria-label="{esc(aria)}"><table class="rt"><thead><tr>{head}</tr></thead>'
            f"{body}</table></div>")


def overview_html(srcs: dict, doc_names: dict, esc, people_name=lambda x: x) -> str:
    """全体の版の 0 章の本文（図の後に置く文と表）。doc_names: {SS-01: (文書の名前, html ファイル名)}。"""
    rows = overview_rows(srcs)
    n = len(definitions(srcs))
    multi = multi_rows(srcs)
    nm = {_s(s["id"]): _s(s.get("name")) or label(s) for s in definitions(srcs)}
    body = [f'<p>{n} 個のサブシステムの版には、そのサブシステムに属する機能・画面などの行だけを載せる。'
            '全サブシステムに共通の行（ログインやメニューの画面・非機能要件・アーキテクチャ・技術スタック・用語など）は、この全体の版に載せる。'
            f'複数のサブシステムに属する行は、属する全部の版に載せた（{len(multi)} 件）。</p>']
    trs = []
    for r in rows:
        dn = doc_names.get(r["id"])
        link = f'<a href="{esc(dn[1])}">{esc(dn[0])}</a>' if dn else ("この全体の版" if r["id"] == COMMON else "—")
        owner = "・".join(people_name(x) for x in RM.as_list(r["owner"])) if r["owner"] else "—"
        trs.append([esc(r["name"]), esc(r["scope"]) or "—", esc(owner), esc(count_text(r["counts"])), link,
                    esc(r["id"]) if SS_ID.match(r["id"]) else "—"])
    body.append(_html_table(esc, [("サブシステム", "c-mid"), ("受け持つ範囲", "c-text"), ("持ち主", "c-mid"), ("行の数", "c-mid"),
                                  ("版", "c-mid"), ("ID", "c-short")], trs, "サブシステムの一覧"))
    lns = links_of(srcs)
    if lns:
        body.append("<p>サブシステムの間のやり取りは次のとおり。番号は上の図の矢印の番号である。</p>")
        body.append(_html_table(esc, [("番号", "c-short"), ("から", "c-mid"), ("へ", "c-mid"), ("やり取りするもの", "c-text")],
                                [[str(i), esc(nm.get(x["from"], x["from"])), esc(nm.get(x["to"], x["to"])), esc(x["what"]) or "—"]
                                 for i, x in enumerate(lns, 1)], "サブシステムの間のやり取り"))
    if multi:
        body.append("<p>複数のサブシステムに属する行は次のとおり。どの版でも同じ行を載せ、直すときは原本の 1 か所を直す。</p>")
        body.append(_html_table(esc, [("行", "c-mid"), ("属するサブシステム", "c-mid"), ("ID", "c-short")],
                                [[esc(n_), esc("・".join(nm.get(x, x) for x in o)), esc(i)] for i, n_, o in multi],
                                "複数のサブシステムに属する行"))
    return "".join(body)


def link_layout(ids: list[str], links: list[dict]) -> list[dict]:
    """関係の図の矢印の置き方（HTML の SVG とスライドで同じ）。箱は ids の順に横に並ぶ。
    長いやり取りほど上の段を通し、箱の外側の口を使う（左へ行く線は左の口、右へ行く線は右の口。長い線ほど外側）。
    こうすると線の区間が入れ子になり、交わりにくい。返す: [{link, no（定義の順の番号）, level（0 が一番上）, from_port・to_port: (何番目, 口の数)}]。"""
    pos = {sid: i for i, sid in enumerate(ids)}
    lns = [x for x in links if x["from"] in pos and x["to"] in pos and x["from"] != x["to"]]

    def span(x):
        return abs(pos[x["from"]] - pos[x["to"]])
    ends: dict[str, list[tuple[int, int, int, bool]]] = {sid: [] for sid in ids}
    for i, x in enumerate(lns):
        for me, other, is_from in ((x["from"], x["to"], True), (x["to"], x["from"], False)):
            ends[me].append((i, 1 if pos[other] > pos[me] else -1, span(x), is_from))
    port: dict[tuple[int, bool], tuple[int, int]] = {}
    for sid, es in ends.items():
        left = sorted((e for e in es if e[1] < 0), key=lambda e: (-e[2], e[0]))
        right = sorted((e for e in es if e[1] > 0), key=lambda e: (e[2], -e[0]))
        order = left + right
        for k, e in enumerate(order):
            port[(e[0], e[3])] = (k, len(order))
    rank = {i: r for r, i in enumerate(sorted(range(len(lns)), key=lambda i: (-span(lns[i]), i)))}
    return [{"link": x, "no": i + 1, "level": rank[i], "from_port": port[(i, True)], "to_port": port[(i, False)]}
            for i, x in enumerate(lns)]


# ---------------------------------------------------------------- スライド（render_slides.py の variant）
def slide_variant(d: dict, srcs: dict, catalog: dict) -> dict:
    """分けた版のスライドの作り方（render_slides.build・render・stale_reasons の variant）。
    doc: 文書 ID と題 / view: 原本を読むときに絞る（{相対パス: 中身} を返す関数）/ skip: サブシステム別の版で出さない原本の名前
    （全体の版を参照する章の原本）/ prepend・append: 足す枚（全体の版: サブシステムの構成、別の版: 範囲と共通の部分の参照）/
    key: 生成器の指紋に足す文字（版ごとに作り直しを判定する）。"""
    import copy as _copy
    docs = catalog.get("documents") or []
    ss = _s(d.get("subsystem")) or None
    base_id = d["id"].rsplit("-", 1)[0] if ss else d["id"]
    whole = next((x for x in docs if x["id"] == base_id), d)
    arch_rel = next((r for r in srcs if _fname(r) == DEF_FILE and str(r).startswith(DEF_DIR)), f"{DEF_DIR}/{DEF_FILE}")
    vw = view(srcs, ss)

    def look(rel, data):
        return _copy.deepcopy(vw[rel]) if rel in vw else data
    defs = definitions(srcs)
    nm = {_s(s["id"]): _s(s.get("name")) or label(s) for s in defs}
    rows = overview_rows(srcs, docs)
    lns = links_of(srcs)
    v = {"key": f"{d['id']}:{d.get('name')}", "doc": {"id": d["id"], "title": d["name"], "file_name": d.get("file_name")},
         "from_id": base_id, "view": look, "reads": [arch_rel], "skip": [], "prepend": [], "append": [],
         "doc_names": {base_id: whole["name"]}}
    if ss is None:
        n = len(defs)
        v["prepend"] = [
            {"type": "chapter", "no": 0, "title": "サブシステムの構成",
             "lead": f"システム要件を {n} 個のサブシステムに分けて書く。この全体の版には、構成と、全サブシステムに共通の部分を載せる"},
            {"type": "subsystems", "source": arch_rel, "label": "サブシステムの構成", "rows": rows, "links": lns, "names": nm,
             "multi": multi_rows(srcs), "detail": f"{base_id} 第 0 部（サブシステムの構成）"}]
        return v
    s_def = next((x for x in defs if _s(x["id"]) == ss), {})
    me = next((r for r in rows if r["id"] == ss), {})
    see = [p for p in d.get("parts") or [] if p.get("see_only")]
    v["skip"] = sorted({pathlib.PurePosixPath(str(e)).name for p in see for e in p.get("expects") or []})
    procs = RM.as_list(s_def.get("processes"))
    v["prepend"] = [
        {"type": "chapter", "no": 0, "title": "このサブシステムの範囲",
         "lead": f"この版は「{nm.get(ss, ss)}」の行だけを載せる。全サブシステムに共通の部分は全体の版（{whole['name']}）を見る"},
        {"type": "subsystem_card", "source": arch_rel, "label": "このサブシステムの範囲", "ss": ss, "name": nm.get(ss, ss),
         "scope": _s(s_def.get("scope")), "owner": s_def.get("owner"), "processes": procs, "counts": me.get("counts") or {},
         "links": [x for x in lns if ss in (x["from"], x["to"])], "names": nm, "whole": whole["name"], "whole_id": base_id,
         "detail": f"{base_id} 第 0 部（サブシステムの構成）"}]
    v["append"] = [
        {"type": "chapter", "title": "共通の部分（全体の版を参照）"},
        {"type": "subsystem_refs", "source": arch_rel, "label": "共通の部分の参照", "whole": whole["name"], "whole_id": base_id,
         "parts": [[_s(p.get("part")), _s(p.get("name"))] for p in see], "name": nm.get(ss, ss),
         "detail": f"{base_id}（{whole['name']}）"}]
    return v


# ---------------------------------------------------------------- 割り当ての案
def _find(root: pathlib.Path, name: str) -> pathlib.Path | None:
    p = root / DEF_DIR / name
    if p.exists():
        return p
    hits = sorted((root / "docs/01-requirements").rglob(name)) if (root / "docs/01-requirements").exists() else []
    return hits[0] if hits else None


def _load(p: pathlib.Path | None):
    if p is None:
        return {}
    return yaml.safe_load(p.read_text(encoding="utf-8")) or {}


def load(root: pathlib.Path) -> dict:
    """要件の原本（{相対パス: 中身}）。"""
    out = {}
    base = root / "docs/01-requirements"
    for p in sorted(base.rglob("*.yaml")) if base.exists() else []:
        if "candidates" in p.parts:
            continue
        try:
            out[p.relative_to(root).as_posix()] = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
        except yaml.YAMLError:
            out[p.relative_to(root).as_posix()] = {"_broken": True}
    return out


def suggest(root: pathlib.Path) -> list[dict]:
    """割り当ての案: [{file, key, id, name, now, proposal, why}]。
    機能要件: 根拠の業務要件 → 業務 → その業務を受け持つサブシステム（定義の processes）。複数なら複数、業務が引けないか
    全体の業務（どのサブシステムも受け持たない業務）だけなら共通。ログイン・メニューの画面に載る機能は共通。画面: 業務（bp）→ サブシステム、無ければ載る機能の案、
    ログイン・メニューは共通。非機能要件は案を出さない（書かなければ共通）。"""
    fr = _load(_find(root, "functional-requirements.yaml"))
    br = _load(_find(root, "business-requirements.yaml"))
    arch = _load(_find(root, DEF_FILE))
    defs = [x for x in (arch.get("subsystems") or []) if isinstance(x, dict) and x.get("id")]
    by_bp: dict[str, list[str]] = {}
    for s in defs:
        for b in RM.as_list(s.get("processes")):
            by_bp.setdefault(_s(b), []).append(_s(s["id"]))
    pname = RM.process_names(br)
    ssname = {_s(s["id"]): _s(s.get("name")) or label(s) for s in defs}
    fps = RM.fn_processes(fr, br)
    out: list[dict] = []
    fn_prop: dict[str, list[str]] = {}

    def from_bps(bps):
        got = [x for b in bps for x in by_bp.get(_s(b), [])]
        return list(dict.fromkeys(got))
    on_screens: dict[str, set[str]] = {}   # 機能 → 載る画面の種類
    for sc in RM.rows(fr, "screens"):
        for f_ in RM.as_list(sc.get("functions")) + RM.as_list(sc.get("fn")):
            on_screens.setdefault(_s(f_), set()).add(RM.stype(sc))
    for r in RM.live(RM.rows(fr)):
        fid = _s(r.get("id"))
        bps = fps.get(fid) or []
        ss = from_bps(bps)
        prop = ss or [COMMON]
        names = "・".join(pname.get(b, b) for b in bps) or "引けない"
        why = (f"業務（{names}）を受け持つのが{'・'.join(ssname.get(x, x) for x in ss)}" if ss
               else f"業務（{names}）を受け持つサブシステムが無い")
        if on_screens.get(fid, set()) & set(COMMON_SCREEN_TYPES):
            prop, why = [COMMON], "ログイン・メニューの画面に載る（どのサブシステムにも入口になる）"
        fn_prop[fid] = prop
        out.append({"file": "functional-requirements.yaml", "key": "items", "id": fid, "name": _s(r.get("label") or r.get("name")),
                    "now": of(r), "proposal": prop, "why": why})
    for sc in RM.rows(fr, "screens"):
        sid = _s(sc.get("id"))
        if RM.stype(sc) in COMMON_SCREEN_TYPES:
            prop, why = [COMMON], f"画面の種類が「{RM.stype(sc)}」（どのサブシステムにも入口になる）"
        else:
            ss = from_bps(RM.as_list(sc.get("bp")))
            if ss:
                prop = ss
                why = f"画面の業務（{'・'.join(pname.get(_s(b), _s(b)) for b in RM.as_list(sc.get('bp')))}）から"
            else:
                got = [x for f in RM.as_list(sc.get("functions")) + RM.as_list(sc.get("fn")) for x in fn_prop.get(_s(f), [])]
                prop = [x for x in dict.fromkeys(got) if x != COMMON] or [COMMON]
                why = "載る機能の案から" if got else "業務も載る機能も引けない"
        out.append({"file": "functional-requirements.yaml", "key": "screens", "id": sid, "name": _s(sc.get("label") or sc.get("name")),
                    "now": of(sc), "proposal": prop, "why": why})
    return out


def _value(prop: list[str]) -> str:
    return prop[0] if len(prop) == 1 else "[" + ", ".join(prop) + "]"


def apply(root: pathlib.Path, plan: list[dict]) -> tuple[list[str], list[str]]:
    """案を原本に書く（subsystem の無い行だけ。行の最初の id の行の直後に 1 行足す。{…} の 1 行の形なら id の後ろに足す）。
    書いた後に読み直し、全部の行に狙った値が入り、それ以外が変わっていないことを確かめる。確かめられなければ書かない。
    返す: (書いた ID, 書けなかった理由)。"""
    done, why = [], []
    by_file: dict[str, list[dict]] = {}
    for x in plan:
        if x.get("now") or not x.get("proposal"):
            continue
        by_file.setdefault(x["file"], []).append(x)
    for fname, xs in by_file.items():
        p = _find(root, fname)
        if p is None:
            why.append(f"{fname} が無い")
            continue
        text = p.read_text(encoding="utf-8")
        before = yaml.safe_load(text) or {}
        lines = text.split("\n")
        want = {x["id"]: x for x in xs}
        hit: set[str] = set()
        out_lines = []
        for ln in lines:
            m = re.match(r"^(\s*)-(\s+)id:\s*([A-Za-z0-9_.-]+)\s*(#.*)?$", ln)
            mf = re.match(r"^(\s*)-\s*\{\s*id:\s*([A-Za-z0-9_.-]+)\s*,", ln)
            if m and m.group(3) in want and m.group(3) not in hit:
                out_lines.append(ln)
                out_lines.append(" " * (len(m.group(1)) + 1 + len(m.group(2))) + f"{KEY}: {_value(want[m.group(3)]['proposal'])}")
                hit.add(m.group(3))
                continue
            if mf and mf.group(2) in want and mf.group(2) not in hit:
                i = mf.end()
                out_lines.append(ln[:i] + f" {KEY}: {_value(want[mf.group(2)]['proposal'])}," + ln[i:])
                hit.add(mf.group(2))
                continue
            out_lines.append(ln)
        new = "\n".join(out_lines)
        try:
            after = yaml.safe_load(new) or {}
        except yaml.YAMLError as e:
            why.append(f"{fname}: 書いた後に読めない（{str(e).splitlines()[0]}）。書かなかった")
            continue
        ok = True
        for x in xs:
            rows = [r for r in _rows(after, x["key"]) if isinstance(r, dict) and _s(r.get("id")) == x["id"]]
            if not rows or of(rows[0]) != x["proposal"]:
                ok = False
                why.append(f"{fname}: {x['id']} に書けなかった（行の始まりが「- id: {x['id']}」の形でない）")
        stripped = copy.deepcopy(after)
        for k in ROW_KEYS.get(fname, ()):
            for r in _rows(stripped, k):
                if isinstance(r, dict) and _s(r.get("id")) in hit:
                    r.pop(KEY, None)
        if stripped != before:
            ok = False
            why.append(f"{fname}: 割り当て以外が変わる。書かなかった")
        if ok:
            p.write_text(new, encoding="utf-8")
            done += sorted(hit)
    return done, why


def survey(root: pathlib.Path) -> list[dict]:
    """業務ごとの機能・画面の数と使う人（分け方を決める材料）。"""
    fr = _load(_find(root, "functional-requirements.yaml"))
    br = _load(_find(root, "business-requirements.yaml"))
    fps = RM.fn_processes(fr, br)
    out = []
    for bp in RM.process_order(br):
        bid = _s(bp.get("id"))
        fns = [f for f in RM.live(RM.rows(fr)) if bid in (fps.get(_s(f.get("id"))) or [])]
        scs = [s for s in RM.rows(fr, "screens") if bid in [_s(x) for x in RM.as_list(s.get("bp"))]]
        roles = sorted({_s(x) for f in fns for x in RM.as_list(f.get("roles"))
                        if _s(x) and len(_s(x)) <= 16 and ":" not in _s(x) and "：" not in _s(x)})   # 短い呼び名だけ（注記つきの長い書き方は省く）
        out.append({"id": bid, "name": RM.process_name(bp), "fns": len(fns), "screens": len(scs), "roles": roles,
                    "shared": sum(1 for f in fns if len(fps.get(_s(f.get("id"))) or []) > 1)})
    return out


# ---------------------------------------------------------------- 検査（spec_check の H）
def check(req: dict[str, dict], paths: dict[str, str], bps: set[str]) -> list[tuple[str, str, str, str]]:
    """H1 定義があるのに割り当ての無い行（機能要件・画面）/ H2 定義に無いサブシステムを指す行 / H3 定義の形。
    req: {ファイル名: 中身}・paths: {ファイル名: 相対パス}・bps: 業務の ID。返す: [(重さの種類, 検査, 場所, 中身)]。
    重さの種類: "warn"（いつも警告）・"gate"（警告）・"error"。"""
    out: list[tuple[str, str, str, str]] = []
    arch = req.get(DEF_FILE)
    where_def = paths.get(DEF_FILE, f"{DEF_DIR}/{DEF_FILE}")
    defs_raw = arch.get("subsystems") if isinstance(arch, dict) else None
    if defs_raw is None:
        for fname in ROW_KEYS:   # 定義が無いのに subsystem を書いた行
            for key in ROW_KEYS[fname]:
                for r in _rows(req.get(fname), key):
                    if of(r):
                        out.append(("gate", "H2", paths.get(fname, fname),
                                    f"{_s(r.get('id'))} が {KEY}: {'・'.join(of(r))} を持つが、サブシステムの定義（{DEF_FILE} の subsystems）が無い"))
        return out
    if not isinstance(defs_raw, list) or not defs_raw:
        out.append(("error", "H3", where_def, "subsystems が空か並びでない（分けないなら subsystems を消す）"))
        return out
    ids: list[str] = []
    for i, s in enumerate(defs_raw, 1):
        if not isinstance(s, dict):
            out.append(("error", "H3", where_def, f"subsystems の {i} 番目が項目の形でない"))
            continue
        sid = _s(s.get("id"))
        if not SS_ID.match(sid):
            out.append(("error", "H3", where_def, f"サブシステムの ID「{sid}」の形が SS-NN でない"))
        if sid in ids:
            out.append(("error", "H3", where_def, f"サブシステムの ID {sid} が 2 回ある"))
        ids.append(sid)
        for k, w in (("name", "名前"), ("scope", "受け持つ範囲"), ("owner", "持ち主")):
            if not _s(s.get(k)) and not RM.as_list(s.get(k)):
                out.append(("gate", "H3", where_def, f"サブシステム {sid} に{w}（{k}）が無い"))
        if len(label(s)) > 20:
            out.append(("warn", "H3", where_def, f"サブシステム {sid} の短い名前（label）が 20 字を超える（図の箱が大きくなる）"))
        for b in RM.as_list(s.get("processes")):
            if bps and _s(b) not in bps:
                out.append(("gate", "H3", where_def, f"サブシステム {sid} の業務 {b} が業務要件に無い"))
    known = set(ids)
    for s in defs_raw:
        if isinstance(s, dict):
            for ln in s.get("links") or []:
                to = _s(ln.get("to")) if isinstance(ln, dict) else ""
                if to not in known:
                    out.append(("gate", "H3", where_def, f"サブシステム {_s(s.get('id'))} のつながりの先 {to or '（空）'} が定義に無い"))
    for fname, keys in ROW_KEYS.items():
        doc = req.get(fname)
        where = paths.get(fname, f"{DEF_DIR}/{fname}")
        for key in keys:
            lack = []
            for r in _rows(doc, key):
                if not isinstance(r, dict):
                    continue
                o = of(r)
                bad = [x for x in o if x != COMMON and x not in known]
                if bad:
                    out.append(("gate", "H2", where, f"{_s(r.get('id'))} が定義に無いサブシステム {'・'.join(bad)} を指す（定義: {'・'.join(ids)}・共通）"))
                if COMMON in o and len(o) > 1:
                    out.append(("gate", "H2", where, f"{_s(r.get('id'))} が「共通」とサブシステムの両方を指す（どちらかにする）"))
                if not o and key in REQUIRED.get(fname, ()) and _s(r.get("status")) != "削除":
                    lack.append(_s(r.get("id")) or "?")
            if lack:
                what = "画面" if key == "screens" else "機能要件"
                out.append(("gate", "H1", where, f"サブシステムの割り当て（{KEY}）が無い{what} {len(lack)} 件（{', '.join(lack[:8])}"
                                                 f"{' ほか' if len(lack) > 8 else ''}）。案は uv run python tools/subsystems.py suggest"))
    return out


# ---------------------------------------------------------------- 入口
def _table(rows: list[list[str]], head: list[str]) -> str:
    return "\n".join(["| " + " | ".join(head) + " |", "|" + "---|" * len(head)] + ["| " + " | ".join(r) + " |" for r in rows])


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("command", choices=["survey", "suggest", "apply", "status"])
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--plan", default=None, help=f"apply で書く案（既定 {PLAN}）")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    if a.command == "survey":
        rows = survey(root)
        print(_table([[r["name"], str(r["fns"]), str(r["shared"]), str(r["screens"]), "・".join(r["roles"]) or "—", r["id"]] for r in rows],
                     ["業務", "機能", "うち他の業務と共有", "画面", "使う人", "ID"]))
        return 0
    if a.command == "status":
        srcs = load(root)
        if not definitions(srcs):
            print(f"subsystems: 定義が無い（{DEF_DIR}/{DEF_FILE} の subsystems）。システム要件定義書は 1 冊で作る")
            return 0
        rows = overview_rows(srcs)
        print(_table([[r["name"], count_text(r["counts"]), r["id"]] for r in rows], ["サブシステム", "行の数", "ID"]))
        return 0
    plan_path = pathlib.Path(a.plan) if a.plan else root / PLAN
    if a.command == "suggest":
        if not definitions(load(root)):
            print(f"subsystems: 定義が無い（{DEF_DIR}/{DEF_FILE} に subsystems を書いてから案を出す）")
            return 1
        plan = suggest(root)
        plan_path.parent.mkdir(parents=True, exist_ok=True)
        plan_path.write_text(yaml.safe_dump({"plan": plan}, allow_unicode=True, sort_keys=False, width=200), encoding="utf-8")
        print(_table([[x["name"], "・".join(x["now"]) or "—", "・".join(x["proposal"]), x["why"], x["id"]] for x in plan],
                     ["行", "いま", "案", "理由", "ID"]))
        print(f"\n案を {plan_path} に書いた。直してから apply で原本に書く（いま割り当てのある行は書き換えない）")
        return 0
    if not plan_path.exists():
        print(f"subsystems: 案が無い（{plan_path}）。先に suggest")
        return 1
    plan = (yaml.safe_load(plan_path.read_text(encoding="utf-8")) or {}).get("plan") or []
    done, why = apply(root, plan)
    print(f"subsystems: {len(done)} 行に割り当てを書いた")
    for w in why:
        print(f"  書けなかった: {w}")
    return 1 if why else 0


if __name__ == "__main__":
    sys.exit(main())
