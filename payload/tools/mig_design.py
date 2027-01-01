"""mig_design — 設計チームが作る移行の設計（オーナー指摘 2026-12-20 昼「設計の中に移行ツールの設計が入っていないかも」）。

移行計画書（DOC-P03。要件定義）から下を、設計の 3 つの文書でつなぐ:
  基本設計 移行設計書（DOC-D04。HTML・PowerPoint）  原本 docs/02-design/08-migration/migration-design.yaml
  基本設計 データ移行の対応表（DOC-D10。Excel・HTML）  原本 docs/02-design/08-migration/migration-mapping.yaml
  詳細設計 移行ツール詳細設計書（DOC-D27。1 ツール 1 ファイルの Excel） 原本 docs/02-design/08-migration/migration-tools.yaml

ID: 移行するデータのまとまり MS-NN・変換のルール MR-NN・コードの読み替え MC-NN・移行ツール MIG-NN・対応表の行 MAP-NNN。
移行計画のデータの行は MP-NN（migration-plan.yaml の data の id）。新の側はエンティティ（specs/design/{業務}/entities の EN-NNN）と属性。

移行設計書の節の組み立ては tools/plan_docs.py と同じ（文＋表。kind は migdesign）。この module は節の定義・組み立てた行・
検査（spec_check の Z5）を持ち、plan_docs の KINDS に登録される。対応表と移行ツール詳細設計書の Excel は tools/design_books.py の
view（mig_map）と個別の設計書（migration_tools）が作る。
"""
from __future__ import annotations

import pathlib
import re
import id_shapes

import source_yaml as yaml

FILE = "docs/02-design/08-migration/migration-design.yaml"
MAP_FILE = "docs/02-design/08-migration/migration-mapping.yaml"
TOOLS_FILE = "docs/02-design/08-migration/migration-tools.yaml"
PLAN_FILE = "docs/01-requirements/04-plan/migration-plan.yaml"
TOOL_KINDS = ("抽出", "変換", "投入", "照合")
RULE_KINDS = ("変換", "クレンジング", "洗い替え")
LOADS = ("洗い替え", "追加", "差分")
CODE = "Z5"
TEXT_ID = re.compile(rf"(?<![A-Za-z0-9]){id_shapes.of('MS', 'MR', 'MC', 'MIG', 'MAP', 'MP', 'EN')}")   # 人が読む文に混ざった移行と設計の ID

SECTIONS: list[dict] = [
    {"key": "policy", "title": "移行の方式",
     "read": "移行計画で決めた方式（一括か段階か・並行して動かすか）を、どの道具とどの順で実現するかの考え方を決める。表は移行計画との対応",
     "texts": [("policy.text", None)], "lists": [("policy.principles", "守ること")],
     "tables": [("_md_policy", "移行計画との対応", [("_item", "項目"), ("_text", "内容")])]},
    {"key": "sets", "title": "移行の対象と件数",
     "read": "移すデータを、まとまりごとに、いまの置き場・件数の見込み・新しいシステムのどのエンティティに入れるか・入れ方で決める。"
             "左の列は移行計画のデータの行に当たる",
     "texts": [], "lists": [],
     "tables": [("_md_sets", "移すデータのまとまり", [("name", "まとまり"), ("_plan", "移行計画のデータ"), ("source", "いまの置き場"),
                                                 ("count", "件数の見込み"), ("_entities", "新しいエンティティ"), ("when", "いつ移す"),
                                                 ("load", "入れ方"), ("note", "注"), ("id", "ID")])]},
    {"key": "entities", "title": "いまのデータと新しいデータの対応",
     "read": "いまの表と新しいエンティティの対応を、エンティティの単位で示す。項目の単位の対応はデータ移行の対応表（Excel）にあり、右の列はその行の数",
     "texts": [], "lists": [],
     "tables": [("_md_entities", "エンティティの対応", [("_entity", "新しいエンティティ"), ("_old", "いまの表"), ("_set", "まとまり"),
                                                    ("_rows", "対応表の行数（行）"), ("_unmapped", "対応しない項目の数（項目）")])]},
    {"key": "rules", "title": "変換と洗い替えのルール",
     "read": "移すときにデータをどう変えるか（変換）、何を外すか（クレンジング）、入れ直すか足すか（洗い替え）を決める",
     "texts": [], "lists": [],
     "tables": [("_md_rules", "ルール", [("name", "ルール"), ("kind", "種類"), ("_sets", "当てるまとまり"), ("rule", "内容"), ("id", "ID")])]},
    {"key": "codes", "title": "コードの読み替え",
     "read": "いまのシステムのコードを新しいシステムのコードに読み替える表を決める。読み替えの表を誰が作るかを右の列で確かめる",
     "texts": [], "lists": [],
     "tables": [("codes", "コードの読み替え", [("name", "コード"), ("old", "いま"), ("new", "新しい"), ("map", "読み替え"), ("owner", "作る人"), ("note", "注"),
                                            ("id", "ID")])]},
    {"key": "tools", "title": "移行ツールの構成",
     "read": "抽出・変換・投入・照合の 4 つの役割ごとに、移行ツールを決める。図で流れの順をつかみ、表で各ツールの入力と出力を確かめる。"
             "ツールごとの処理の手順は移行ツール詳細設計書にある",
     "texts": [], "lists": [],
     "tables": [("_md_tools", "移行ツール", [("name", "ツール"), ("kind", "役割"), ("_sets", "扱うまとまり"), ("input", "入力"), ("output", "出力"),
                                           ("_book", "移行ツール詳細設計書"), ("id", "ID")])],
     "figure": "mig_tools"},
    {"key": "steps", "title": "移行の手順とリハーサル",
     "read": "移行の当日にツールをどの順で流すか、各段にかかる時間の見込みを決める。同じ手順を移行リハーサルで通す",
     "texts": [("rehearsals.text", "移行リハーサル")], "lists": [],
     "tables": [("_md_steps", "移行の手順", [("no", "段"), ("what", "すること"), ("_tools", "使うツール"), ("who", "誰が"), ("time", "時間の見込み")])]},
    {"key": "verify", "title": "検証の方法",
     "read": "移したデータが正しいことを、件数・金額の合計・抜き取りで確かめる方法と、合格の基準を決める",
     "texts": [], "lists": [],
     "tables": [("_md_verify", "検証", [("what", "確かめること"), ("how", "確かめ方"), ("_sets", "対象"), ("_tool", "使うツール"), ("criteria", "合格の基準")])]},
    {"key": "fallback", "title": "切り戻し",
     "read": "移行がうまく行かないとき、新しいシステムの側で何をして戻すかを決める。戻すかの判断は移行計画書の切り戻しの条件による",
     "texts": [("fallback.policy", None)], "lists": [],
     "tables": [("fallback.steps", "新しいシステムの側の戻し方", [("step", "すること"), ("who", "誰が"), ("within", "時間")])]},
]
KEYS = {"meta", "policy", "sets", "rules", "codes", "tools", "steps", "rehearsals", "verify", "fallback"}
KIND = {"file": FILE, "stem": "migration-design", "title": "移行設計", "sections": SECTIONS,
        "checklist": "templates/checklists/migration-design.yaml", "code": CODE, "keys": KEYS}


# ---------------------------------------------------------------- 小さな道具
def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _rows(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def _ids(v) -> list[str]:
    if isinstance(v, list):
        return [_s(x) for x in v if _s(x)]
    return [x for x in re.split(r"[、,・\s]+", _s(v)) if x]


def empty(v) -> bool:
    return v is None or (isinstance(v, str) and not v.strip()) or v == [] or v == {}


def load_entities(root) -> dict[str, dict]:
    """specs/design/*/entities/*.yaml → {EN-NNN: {name, table, attrs: {列か名前: 属性}}}。"""
    out: dict[str, dict] = {}
    for p in sorted(pathlib.Path(root).glob("specs/design/*/entities/*.yaml")):
        try:
            d = yaml.safe_load(p.read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        if isinstance(d, dict) and d.get("id"):
            out.setdefault(str(d["id"]), entity_info(d))
    return out


def entity_info(d: dict) -> dict:
    attrs = {}
    for a in _rows(d.get("attributes")):
        for k in ("column", "name"):
            if _s(a.get(k)):
                attrs[_s(a.get(k))] = a
    return {"name": _s(d.get("name")) or _s(d.get("id")), "table": _s(d.get("table")), "attrs": attrs}


def entities_of(data: dict | None) -> dict[str, dict]:
    """data の _entities（{ID: エンティティの原本} か {ID: entity_info}）。"""
    ents = (data or {}).get("_entities") or {}
    out = {}
    for k, v in ents.items():
        if isinstance(v, dict):
            out[str(k)] = v if "attrs" in v else entity_info(v)
    return out


def plan_rows(data: dict | None) -> dict[str, dict]:
    """移行計画のデータの行 {MP-NN: 行}。"""
    mp = (data or {}).get("migration-plan")
    return {_s(r.get("id")): r for r in _rows((mp or {}).get("data") if isinstance(mp, dict) else None) if _s(r.get("id"))}


def mapping_rows(data: dict | None) -> list[dict]:
    mm = (data or {}).get("migration-mapping")
    return _rows((mm or {}).get("items") if isinstance(mm, dict) else None)


def tool_details(data: dict | None) -> dict[str, dict]:
    mt = (data or {}).get("migration-tools")
    return {_s(r.get("id")): r for r in _rows((mt or {}).get("items") if isinstance(mt, dict) else None) if _s(r.get("id"))}


def names(doc: dict | None, data: dict | None) -> dict[str, str]:
    """移行設計の ID（MS・MR・MC・MIG）と移行計画のデータ（MP）とエンティティ（EN）→ 名前。"""
    out = {i: _s(r.get("name")) or i for i, r in plan_rows(data).items()}
    out.update({i: e["name"] for i, e in entities_of(data).items()})
    for key in ("sets", "rules", "codes", "tools"):
        for r in _rows((doc or {}).get(key)):
            if _s(r.get("id")):
                out[_s(r["id"])] = _s(r.get("name")) or _s(r["id"])
    return out


def _named(ids, nm: dict) -> str:
    return "・".join(nm.get(i, i) for i in _ids(ids)) or "—"


def _sets_text(ids, doc: dict, nm: dict) -> str:
    """まとまりの並び。全部のまとまりなら「全部（N のまとまり）」と短く書く（表の升が長くなるため）。"""
    all_ = [_s(r.get("id")) for r in _rows(doc.get("sets")) if _s(r.get("id"))]
    got = _ids(ids)
    if len(all_) > 2 and set(got) == set(all_):
        return f"全部（{len(all_)} のまとまり）"
    return _named(got, nm)


# ---------------------------------------------------------------- 組み立てた行
def derived(key: str, doc: dict, data: dict | None) -> list[dict] | None:
    """組み立てた行（_md_ で始まる表）。この module の表でなければ None。"""
    if not key.startswith("_md_"):
        return None
    nm = names(doc, data)
    if key == "_md_policy":
        p = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
        mp = (data or {}).get("migration-plan") or {}
        mpp = mp.get("policy") if isinstance(mp.get("policy"), dict) else {}
        out = []
        if _s(p.get("approach")) or _s(mpp.get("approach")):
            out.append({"_item": "方式", "_text": _s(p.get("approach")) or _s(mpp.get("approach"))})
        if _s(mpp.get("parallel_run")):
            out.append({"_item": "並行稼働（移行計画）", "_text": _s(mpp.get("parallel_run"))})
        if _ids(p.get("plan")):
            out.append({"_item": "移行計画のデータ", "_text": _named(p.get("plan"), nm)})
        rh = doc.get("rehearsals") if isinstance(doc.get("rehearsals"), dict) else {}
        if _s(rh.get("count")):
            out.append({"_item": "移行リハーサルの回数", "_text": f"{_s(rh.get('count'))} 回"})
        return out
    if key == "_md_sets":
        return [dict(r, _plan=_named(r.get("plan"), nm), _entities=_named(r.get("entities"), nm) if _ids(r.get("entities")) else "（エンティティに無い）")
                for r in _rows(doc.get("sets"))]
    if key == "_md_entities":
        maps = mapping_rows(data)
        out = []
        for st in _rows(doc.get("sets")):
            sid = _s(st.get("id"))
            ents = _ids(st.get("entities")) or [""]
            for en in ents:
                rows = [m for m in maps if _s(m.get("set")) == sid and (not en or _s(m.get("entity")) == en)]
                olds = list(dict.fromkeys(_s(m.get("old_table")) for m in rows if _s(m.get("old_table"))))
                un = [m for m in rows if _s(m.get("unmapped"))]
                out.append({"_entity": nm.get(en, en) if en else "（エンティティに無い）", "_old": "・".join(olds) or _s(st.get("source")) or "—",
                            "_set": _s(st.get("name")) or sid, "_rows": str(len(rows)) if rows else "まだ無い",
                            "_unmapped": str(len(un)) if un else "未確認（表の定義を受け取った後に数える）" if any(
                                "TBD" in (_s(m.get("old_table")), _s(m.get("old_field"))) for m in rows) else "無し"})
        return out
    if key == "_md_rules":
        return [dict(r, _sets=_sets_text(r.get("sets"), doc, nm)) for r in _rows(doc.get("rules"))]
    if key == "_md_tools":
        det = tool_details(data)
        return [dict(r, _sets=_sets_text(r.get("sets"), doc, nm), _book="あり" if _s(r.get("id")) in det else "まだ無い")
                for r in sorted(_rows(doc.get("tools")), key=lambda r: TOOL_KINDS.index(_s(r.get("kind"))) if _s(r.get("kind")) in TOOL_KINDS else 9)]
    if key == "_md_steps":
        return [dict(r, _tools=_named(r.get("tools"), nm)) for r in _rows(doc.get("steps"))]
    if key == "_md_verify":
        return [dict(r, _sets=_sets_text(r.get("sets"), doc, nm), _tool=_named(r.get("tool"), nm) if _ids(r.get("tool")) else "（人が見る）")
                for r in _rows(doc.get("verify"))]
    return []


def tools_model(doc: dict | None) -> list[dict]:
    """移行ツールの流れの図: [{kind, tools: [{id, name}]}]（抽出 → 変換 → 投入 → 照合）。"""
    out = []
    for k in TOOL_KINDS:
        ts = [{"id": _s(r.get("id")), "name": _s(r.get("name")) or _s(r.get("id"))} for r in _rows((doc or {}).get("tools")) if _s(r.get("kind")) == k]
        out.append({"kind": k, "tools": ts})
    return out


# ---------------------------------------------------------------- 検査（spec_check の Z5）
def check(doc, data: dict | None, release: str | None = None, exists: bool = True, design_started: bool = False) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。移行設計（Z5）。原本が無いのは、設計の原本がある案件か --release spec のときだけ言う
    （警告）。対応表（migration-mapping.yaml）と移行ツールの設計（migration-tools.yaml）も見る。"""
    strict = release == "spec"   # 原本が無いと言うかどうかだけに使う。重さは優先度の表（check_levels）
    soft = "warn"
    out: list[tuple[str, str, str]] = []
    if not exists or not isinstance(doc, dict) or not doc:
        if design_started or strict:
            out.append((soft, CODE, f"移行設計の原本（{FILE}）が無い。移行計画書のデータを、移行ツール（抽出・変換・投入・照合）と対応表に下ろす"))
        return out
    for key in doc:
        if key not in KEYS:
            out.append(("error", CODE, f"移行設計に知らない項目「{key}」がある（使える項目: {'・'.join(sorted(KEYS - {'meta'}))}）"))
    ids: dict[str, int] = {}
    for key in ("sets", "rules", "codes", "tools"):
        for r in _rows(doc.get(key)):
            i = _s(r.get("id"))
            if not i:
                out.append(("error", CODE, f"移行設計の {key} に ID の無い行がある（{_s(r.get('name')) or '?'}）"))
            ids[i] = ids.get(i, 0) + 1
    for i, n in ids.items():
        if i and n > 1:
            out.append(("error", CODE, f"移行設計の ID {i} が {n} 回ある"))
    sets = {_s(r.get("id")): r for r in _rows(doc.get("sets"))}
    rules = {_s(r.get("id")) for r in _rows(doc.get("rules"))}
    codes = {_s(r.get("id")) for r in _rows(doc.get("codes"))}
    tools = {_s(r.get("id")): r for r in _rows(doc.get("tools"))}
    plan = plan_rows(data)
    ents = entities_of(data)
    # 移行計画とのつながり
    mp = (data or {}).get("migration-plan") if isinstance((data or {}).get("migration-plan"), dict) else {}
    mpp = mp.get("policy") if isinstance(mp.get("policy"), dict) else {}
    p = doc.get("policy") if isinstance(doc.get("policy"), dict) else {}
    if _s(p.get("approach")) and _s(mpp.get("approach")) and _s(p.get("approach")) != _s(mpp.get("approach")):
        out.append(("warn", CODE, f"移行設計の方式「{_s(p.get('approach'))}」が移行計画の方式「{_s(mpp.get('approach'))}」と違う"))
    mp_data = _rows(mp.get("data"))
    if mp_data and not plan:
        out.append((soft, CODE, "移行計画のデータの行に ID（MP-NN）が無い。移行設計のまとまりから指せるように、移行計画の data に id を書く"))
    covered = {x for r in sets.values() for x in _ids(r.get("plan"))}
    for i, r in plan.items():
        if i not in covered:
            out.append((soft, CODE, f"移行計画のデータ「{_s(r.get('name')) or i}」（{i}）を受け持つ移行のまとまりが無い"))
    rh = doc.get("rehearsals") if isinstance(doc.get("rehearsals"), dict) else {}
    n_plan = len(_rows(mp.get("rehearsals")))
    if _s(rh.get("count")) and n_plan and _s(rh.get("count")) != str(n_plan):
        out.append(("warn", CODE, f"移行リハーサルの回数（{_s(rh.get('count'))} 回）が移行計画の移行リハーサル（{n_plan} 回）と違う"))
    # まとまり
    if not sets:
        out.append((soft, CODE, "移行のまとまり（sets）が無い"))
    for sid, r in sets.items():
        lab = _s(r.get("name")) or sid
        for x in _ids(r.get("plan")):
            if plan and x not in plan:
                out.append(("error", CODE, f"まとまり「{lab}」が、移行計画に無い {x} を指す"))
        for x in _ids(r.get("entities")):
            if ents and x not in ents:
                out.append(("error", CODE, f"まとまり「{lab}」が、エンティティに無い {x} を指す"))
        if not _ids(r.get("entities")) and empty(r.get("note")):
            out.append(("warn", CODE, f"まとまり「{lab}」に入れる先のエンティティが無い（設計中なら注に書く）"))
        if _s(r.get("load")) and _s(r.get("load")) not in LOADS:
            out.append(("warn", CODE, f"まとまり「{lab}」の入れ方「{_s(r.get('load'))}」は {'・'.join(LOADS)} のどれでもない"))
        if empty(r.get("count")):
            out.append((soft, CODE, f"まとまり「{lab}」に件数の見込みが無い"))
        roles = {_s(t.get("kind")) for t in tools.values() if sid in _ids(t.get("sets"))}
        miss = [k for k in TOOL_KINDS if k not in roles]
        if tools and miss:
            out.append((soft, CODE, f"まとまり「{lab}」を扱う{'・'.join(miss)}のツールが無い（抽出を発注元が行うときも、受け取って読み込むツールを置く）"))
    # ルール・コード・ツールの参照
    for r in _rows(doc.get("rules")):
        if _s(r.get("kind")) and _s(r.get("kind")) not in RULE_KINDS:
            out.append(("warn", CODE, f"ルール「{_s(r.get('name'))}」の種類「{_s(r.get('kind'))}」は {'・'.join(RULE_KINDS)} のどれでもない"))
        for x in _ids(r.get("sets")):
            if x not in sets:
                out.append(("error", CODE, f"ルール「{_s(r.get('name'))}」が、まとまりに無い {x} を指す"))
    for tid, t in tools.items():
        lab = _s(t.get("name")) or tid
        if _s(t.get("kind")) not in TOOL_KINDS:
            out.append(("error", CODE, f"移行ツール「{lab}」の役割が {'・'.join(TOOL_KINDS)} のどれでもない（{_s(t.get('kind')) or '空'}）"))
        for x in _ids(t.get("sets")):
            if x not in sets:
                out.append(("error", CODE, f"移行ツール「{lab}」が、まとまりに無い {x} を指す"))
        for x in _ids(t.get("rules")):
            if x not in rules:
                out.append(("error", CODE, f"移行ツール「{lab}」が、ルールに無い {x} を指す"))
        for x in _ids(t.get("codes")):
            if x not in codes:
                out.append(("error", CODE, f"移行ツール「{lab}」が、コードの読み替えに無い {x} を指す"))
    used_rules = {x for t in tools.values() for x in _ids(t.get("rules"))} | {x for m in mapping_rows(data) for x in _ids(m.get("rules"))}
    for r in _rows(doc.get("rules")):
        if tools and _s(r.get("id")) not in used_rules:
            out.append(("warn", CODE, f"ルール「{_s(r.get('name'))}」を使う移行ツールも対応表の行も無い"))
    for st in _rows(doc.get("steps")):
        for x in _ids(st.get("tools")):
            if x not in tools:
                out.append(("error", CODE, f"移行の手順 {_s(st.get('no'))} が、移行ツールに無い {x} を指す"))
    in_steps = {x for st in _rows(doc.get("steps")) for x in _ids(st.get("tools"))}
    if _rows(doc.get("steps")):
        for tid, t in tools.items():
            if tid not in in_steps:
                out.append(("warn", CODE, f"移行ツール「{_s(t.get('name')) or tid}」が移行の手順のどの段にも無い"))
    # 検証
    if not _rows(doc.get("verify")):
        out.append((soft, CODE, "検証の方法（verify）が無い。件数と金額の合計の突き合わせを書く"))
    for v in _rows(doc.get("verify")):
        if empty(v.get("criteria")):
            out.append((soft, CODE, f"検証「{_s(v.get('what'))}」に合格の基準が無い"))
        for x in _ids(v.get("tool")):
            if x not in tools:
                out.append(("error", CODE, f"検証「{_s(v.get('what'))}」が、移行ツールに無い {x} を指す"))
    if not any(_s(v.get("what")) in ("件数",) or "件数" in _s(v.get("what")) for v in _rows(doc.get("verify"))) and _rows(doc.get("verify")):
        out.append(("warn", CODE, "検証に件数の突き合わせが無い"))
    if empty(doc.get("fallback")):
        out.append((soft, CODE, "切り戻し（fallback）が無い"))
    out += check_mapping(doc, data, soft)
    out += check_tools(doc, data, soft)
    out += check_tests(doc, data, soft)
    return out


def check_tests(doc: dict, data: dict | None, soft: str) -> list[tuple[str, str, str]]:
    """移行のテストの置き場所（オーナー 2026-12-20 昼）: 移行リハーサルは全体テスト計画の段（levels）の 1 つ、
    移行ツールのつなぎ（抽出から照合まで）は結合テスト仕様書のシナリオ（migration に移行ツールの ID）。"""
    out: list[tuple[str, str, str]] = []
    tools = {_s(r.get("id")): r for r in _rows(doc.get("tools"))}
    tp = (data or {}).get("test-plan")
    if isinstance(tp, dict) and tp:
        lv = [r for r in _rows(tp.get("levels")) if "移行" in _s(r.get("name"))]
        if not lv:
            out.append((soft, CODE, "全体テスト計画の段（levels）に移行リハーサルが無い。移行設計書の手順と検証の方法を通す段を置く"))
        elif not any(re.search(r"件数|金額", _s(r.get("exit"))) for r in lv):
            out.append(("warn", CODE, "全体テスト計画の移行リハーサルの終わりの条件（exit）に、件数・金額の突き合わせが無い（移行設計書の検証の方法）"))
    its = (data or {}).get("integration-tests")
    rows = _rows(its.get("items")) if isinstance(its, dict) else []
    if rows and tools:
        seen = {x for r in rows for x in _ids(r.get("migration"))}
        for x in sorted(seen - set(tools)):
            out.append(("error", CODE, f"結合テストのシナリオが、移行ツールに無い {x} を指す（migration）"))
        miss = [t for i, t in tools.items() if i not in seen]
        if miss:
            names = "・".join(_s(t.get("name")) or _s(t.get("id")) for t in miss)
            out.append((soft, CODE, f"移行ツール {names} を通す結合テストのシナリオが無い（結合テスト仕様書のシナリオの migration に移行ツールの ID を書く）"))
    return out


def check_mapping(doc: dict, data: dict | None, soft: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    mm = (data or {}).get("migration-mapping")
    sets = {_s(r.get("id")): r for r in _rows(doc.get("sets"))}
    if not isinstance(mm, dict) or not mm:
        if sets:
            out.append((soft, CODE, f"データ移行の対応表の原本（{MAP_FILE}）が無い"))
        return out
    ents = entities_of(data)
    rules = {_s(r.get("id")) for r in _rows(doc.get("rules"))}
    codes = {_s(r.get("id")) for r in _rows(doc.get("codes"))}
    seen: dict[str, int] = {}
    rows = mapping_rows(data)
    for m in rows:
        i = _s(m.get("id")) or "?"
        seen[i] = seen.get(i, 0) + 1
        if _s(m.get("set")) not in sets:
            out.append(("error", CODE, f"対応表の {i} が、まとまりに無い {_s(m.get('set')) or '（空）'} を指す"))
        en, at = _s(m.get("entity")), _s(m.get("attr"))
        if en and ents and en not in ents:
            out.append(("error", CODE, f"対応表の {i} が、エンティティに無い {en} を指す"))
        elif en and at and ents and at not in ents[en]["attrs"]:
            out.append(("error", CODE, f"対応表の {i} が、{ents[en]['name']}（{en}）に無い属性 {at} を指す"))
        if (not en or not at) and empty(m.get("unmapped")):
            out.append((soft, CODE, f"対応表の {i}（{_s(m.get('old_name')) or _s(m.get('old_field'))}）に行き先も、対応しない理由（unmapped）も無い"))
        if empty(m.get("rule")) and en and at:
            out.append(("warn", CODE, f"対応表の {i} に変換のルールが無い（そのまま移すなら「そのまま」と書く）"))
        if TEXT_ID.search(_s(m.get("rule")) + _s(m.get("unmapped"))):   # 人が読む欄に ID を並べない（名前は rules・codes から付く）
            out.append(("warn", CODE, f"対応表の {i} の変換のルールか扱いの文に ID がある（ほかの行やルールは名前で書く。ルールとコードは rules・codes に ID を書けば名前が付く）"))
        for x in _ids(m.get("rules")):
            if x not in rules:
                out.append(("error", CODE, f"対応表の {i} が、ルールに無い {x} を指す"))
        for x in _ids(m.get("codes")):
            if x not in codes:
                out.append(("error", CODE, f"対応表の {i} が、コードの読み替えに無い {x} を指す"))
    for i, n in seen.items():
        if n > 1:
            out.append(("error", CODE, f"対応表の ID {i} が {n} 回ある"))
    for sid, st in sets.items():
        for en in _ids(st.get("entities")):
            if not any(_s(m.get("set")) == sid and _s(m.get("entity")) == en for m in rows):
                out.append((soft, CODE, f"まとまり「{_s(st.get('name')) or sid}」の {ents.get(en, {}).get('name', en)}（{en}）に、対応表の行が無い"))
    if ents:   # エンティティごとに 1 度（同じエンティティに入れるまとまりが 2 つあっても）
        for en in dict.fromkeys(x for st in sets.values() for x in _ids(st.get("entities"))):
                e = ents.get(en)
                if not e:
                    continue
                got = {id(e["attrs"][_s(m.get("attr"))]) for m in rows if _s(m.get("entity")) == en and _s(m.get("attr")) in e["attrs"]}
                req = {id(a): _s(a.get("column") or a.get("name")) for a in e["attrs"].values() if a.get("required") or a.get("pk")}
                miss = [nm_ for k, nm_ in req.items() if k not in got]
                if miss:
                    out.append(("warn", CODE, f"{e['name']}（{en}）の必須の属性 {'・'.join(miss)} に、対応表の行が無い（既定値で埋めるなら行を置いて default に書く）"))
    return out


def check_tools(doc: dict, data: dict | None, soft: str) -> list[tuple[str, str, str]]:
    out: list[tuple[str, str, str]] = []
    det = tool_details(data)
    tools = {_s(r.get("id")): r for r in _rows(doc.get("tools"))}
    if not det:
        return out   # 詳細設計の前（--release spec の詳細設計の凍結で言うのは spec_check の側）
    for i, r in det.items():
        if i not in tools:
            out.append(("error", CODE, f"移行ツールの設計の {i} が、移行設計の移行ツールに無い"))
            continue
        lack = [lab for k, lab in (("process", "処理の手順"), ("input", "入力"), ("output", "出力"), ("errors", "エラーのときの扱い"),
                                   ("rerun", "やり直し")) if empty(r.get(k))]
        if lack:
            out.append((soft, CODE, f"移行ツール「{_s(tools[i].get('name')) or i}」の設計に {'・'.join(lack)} が無い"))
        steps = r.get("process") if isinstance(r.get("process"), list) else [r.get("process")]
        text = " ".join(_s(x) for x in [r.get("trigger"), r.get("rerun"), r.get("verify"), *steps] if isinstance(x, str))
        if TEXT_ID.search(text):   # 人が読む欄に ID を並べない
            out.append(("warn", CODE, f"移行ツール「{_s(tools[i].get('name')) or i}」の起動・手順・やり直し・照合の文に ID がある（ほかのツールは名前で書く）"))
    for i, t in tools.items():
        if i not in det:
            out.append((soft, CODE, f"移行ツール「{_s(t.get('name')) or i}」の設計（移行ツール詳細設計書の元）が無い"))
    return out
