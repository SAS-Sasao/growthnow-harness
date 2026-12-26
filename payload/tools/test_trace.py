#!/usr/bin/env python3
"""test_trace — 要件と設計の部品が、どのテストで確かめられるかの表と、テストの抜け・書き方の検査（オーナー指摘 2026-12-21）。

オーナー:「RFP からシステム要件にした内容は、設計チームでアプリケーションとしての設計をしているか・抜け漏れは無いか・
詳細設計から実装できるかをよく考慮してほしい」「テストも同様だよ！」。設計の側の点検は night-design・night-reqdocs の担当で、
ここはテストの側（確かめる対象 → 総合テストの観点 T02・結合テストのシナリオ T03・単体テストのケース T04）。

確かめる対象（行）:
  要件      機能要件（FN）・非機能要件（NF）・業務ルールのある業務要件（BR）・業務の状態の移り（BP の transitions）
  設計の部品 機能（FN）・画面（SC）・API（x-id）・バッチ（BT）・外部 IF（IF）・決定表（RL）・エンティティ（EN）・
            方式の横断の決め（排他・異常時の戻し。architecture の data_protection〔DP-NN〕と crosscutting）
テストの段（列）:
  T02 総合テストの観点（test-plan.yaml の system_test.viewpoints。req で要件を指す）
  T02 には総合テストの原本（system-tests.yaml）のパターンも入る（手順の作業と期待の文で、業務の状態の移りに当てる）
  T03 結合テストのシナリオのパターン（内部結合は integration-tests.yaml、外部結合は external-tests.yaml。fn・screens・apis・batches・interfaces で部品を指す）
  T04 単体テストのケース（specs/unit。fn・from・target で部品を指す）
異常系と境界値（観点の種類 aspect。T02 の観点・T03 のパターン・T04 のケースに書く）:
  入力の誤り・境界値・排他の衝突・途中で止まったときの戻し・二重登録・権限（と 正常）。
  部品に要る観点の種類は設計から導く（下の needs_of）。T04 の技法（technique）の 境界値・権限 は同じ観点の種類として数える。

検査（spec_check が呼ぶ。設計の原本 functions.yaml がある案件だけ）:
  TC1 確かめるテストの段の抜け: 結合テストで通らない機能・画面・API・バッチ / 単体テストの無い機能（単体テストの仕様を書き始めた後）/
      総合テストの観点の無い業務ルールの業務要件 / どのテストでも確かめない業務の状態の移り（警告）
  TC2 異常系と境界値の抜け: 部品に要る観点の種類を確かめるテストが無い・機能のエラー（errors のコード）を確かめるテストが無い・
      方式の横断の決め（排他・異常時の戻し）を確かめるテストが無い（警告）/ 知らない観点の種類（エラー）
  TC3 実行できる書き方か: 前提のデータが無いか具体的でない・入力の値が無い・期待する結果や合否の基準が「正しく動くこと」の形・
      データを書く機能の結合テストに DB の状態の期待が無い・外部 IF をまたぐのに外への送りの期待が無い・
      単体テストに呼ぶ所（モジュール・関数）が無い（警告）
  TC4 回答待ちのテスト（汎用版 0.4.3。試しの案件の独立レビュー R3-01・R3-03）: 期待値が問合せの回答待ちなのに行に pending（INQ-NNN）が無い /
      pending の問合せが一覧に無い・もう回答が出ている / 回答待ちのテストの一覧（問合せごと。合否から外し、TC5・TC6 でも見ない）（警告）
  TC5 同じ決定表の規則を引く単体テストどうしで、期待する状態が食い違う（規則は from の RL-NN#Rn か、期待するエラーの機能の errors の when が
      その機能の決定表の規則の when と語で重なるもの）（警告）
  TC6 結合テストのパターンが期待するエラーのコードが、通る機能・API・バッチのどれの errors にも無い / 異常系のパターンが当たるのが
      バッチの errors だけで、そのバッチを受け持つ機能の errors に無い（機能の設計から作ると、その期待を満たさない）（警告）
  外部 IF をまたぐシナリオの有無は D6、機能要件と非機能要件の観点の有無は Z2、決定表・状態の遷移・API のエラー・項目の範囲の
  単体テストの数は U1 が見るので、ここでは言わない（表には出す）。

使い方:
  uv run python tools/test_trace.py                # 表（Markdown）を出す
  uv run python tools/test_trace.py --gaps         # 足りない行だけ
  uv run python tools/test_trace.py --check        # TC1〜TC6 の検査だけ（spec_check と同じ）
  uv run python tools/test_trace.py --pending      # 回答待ちのテストの一覧（PR の本文に貼る。合否から外したもの）
"""
from __future__ import annotations

import argparse
import pathlib
import re
import sys
import id_shapes

import naming

ASPECTS = ("正常", "入力の誤り", "境界値", "排他の衝突", "途中で止まったときの戻し", "二重登録", "権限")
TECHNIQUE_ASPECT = {"境界値": "境界値", "権限": "権限"}   # 単体テストの技法のうち、観点の種類として数えるもの
def _levels() -> tuple:
    """テストの側の段（文書 → 段の名前）。名前はフェーズの原本から引く（T03 の結合テストのシナリオは内部結合テストと外部結合テストの両方。
    独立レビュー F7: 文字で書いた「結合テスト」が原本の段と食い違っていた）。"""
    import wbs_phases
    ph = wbs_phases.load_phases()
    by = {p.get("prefix"): p["name"] for p in ph if p.get("prefix")}
    unit = next(p["name"] for p in ph if p.get("wbs_group"))
    return (("T02", by["st"]), ("T03", f"{by['it']}・{by['xt']}"), ("T04", unit))


LEVELS = _levels()
VAGUE = re.compile(r"正しく|正常に|適切に?|問題なく|問題(が|は)?無い|問題ない|想定(どおり|通り)|仕様(どおり|通り)|期待(どおり|通り)|"
                   r"うまく|ちゃんと|きちんと|動作する|動くこと|エラーにならない|^\s*(OK|成功|可)\s*$")
CONCRETE = re.compile(rf"\d|「|『|架空|{id_shapes.ACRONYM_NUMBER}")   # 数・名前（かぎ括弧）・架空のデータ・ID
DB_WORDS = re.compile(r"状態|件数|\d+\s*件|行|記録|登録され|残る|残り|表に|履歴|消え|増え|減")
OUT_WORDS = re.compile(r"ファイル|送|受け取|連携|取り込|届|出力|通知|メール")
COMPARE = re.compile(r"<=|>=|<|>|以上|以下|未満|超え|を超|より(多|少|大|小)")
CODE = {"cover": "TC1", "aspect": "TC2", "write": "TC3", "pending": "TC4", "conflict": "TC5", "unknown_error": "TC6"}
PENDING_TEXT = re.compile(rf"回答待ち|{id_shapes.of('INQ')}\s*の(回答|推す案)|回答で(見直|変わ)")   # 期待値が問合せの回答待ちと書いた文
INQ_ID = re.compile(rf"\b{id_shapes.of('INQ')}\b")
PENDING_ID = re.compile(rf"^({id_shapes.of('INQ')}|{id_shapes.CANDIDATE_LOOSE})$")   # 問合せか、採番前の問合せの候補（shared/candidates/）
ANSWERED = {"回答済", "反映済"}   # 回答が出た問合せ（仮置きは回答待ちのまま扱う）
ERR_CODE = re.compile(r"\b[A-Z][A-Z0-9]*(?:_[A-Z0-9]+)+\b")   # エラーのコード（英大文字とアンダースコア）
OWN_CHECK = ("external-tests.yaml", "system-tests.yaml")   # 書き方を level_cover が見る原本（ここでは表と抜けにだけ使う）
SAME_WHEN = 0.5   # 語の重なり（2 文字の組の含まれる割合）がこれ以上なら、同じ条件と見る


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _list(v) -> list:
    if v is None:
        return []
    return v if isinstance(v, list) else [v]


def _items(doc) -> list[dict]:
    return [i for i in (doc.get("items") or []) if isinstance(i, dict)] if isinstance(doc, dict) else []


def _empty(v) -> bool:
    return v is None or v in ("", [], {}) or (isinstance(v, str) and v.strip().upper() == "TBD")


def _pending(*rows) -> list[str]:
    """行の pending（問合せの ID か、その並び）。シナリオの pending はパターンの全部に効く。"""
    return list(dict.fromkeys(_s(x) for r in rows if isinstance(r, dict) for x in _list(r.get("pending")) if _s(x)))


def _bigrams(t: str) -> set[str]:
    t = re.sub(r"[\s（）()「」『』、。・,.:：]", "", _s(t))
    return {t[i:i + 2] for i in range(len(t) - 1)}


def _within(a: str, b: str) -> float:
    """a の語（2 文字の組）のうち b にもあるものの割合。"""
    x = _bigrams(a)
    return len(x & _bigrams(b)) / len(x) if x else 0.0


def _text(v) -> str:
    if isinstance(v, dict):
        return " ".join(f"{k} {_text(x)}" for k, x in v.items())
    if isinstance(v, list):
        return " ".join(x for x in (_text(y) for y in v) if x)
    return _s(v)


# ---------------------------------------------------------------- テストを集める
def tests_of(repo) -> list[dict]:
    """T02・T03・T04 のテストを 1 件 1 つの dict にそろえる。

    level・key（表に出す名前）・where（原本の場所）・fn・screens・apis・batches・interfaces・req・aspect・error・text（期待と名前）。"""
    out: list[dict] = []
    tp = repo.r("test-plan.yaml") or {}
    st = tp.get("system_test") if isinstance(tp, dict) else None
    for n, v in enumerate([x for x in _list((st or {}).get("viewpoints")) if isinstance(x, dict)], 1):
        out.append({"level": "T02", "key": f"{_s(v.get('label')) or _s(v.get('viewpoint'))[:20]}（観点 No.{n}）", "where": repo.rp("test-plan.yaml"),
                    "row": v, "fn": set(), "screens": set(), "apis": set(), "batches": set(), "interfaces": set(),
                    "req": {_s(x) for x in _list(v.get("req"))}, "aspect": _s(v.get("aspect")), "error": _s(v.get("error")),
                    "text": _text([v.get("viewpoint"), v.get("criteria")]), "pending": _pending(v), "expect": _text(v.get("criteria"))})
    # 結合テスト（T03 の列）: 内部結合は integration-tests.yaml、外部結合は external-tests.yaml（外部結合の原本はこれ 1 つ。決め 2026-12-25）
    import level_cover   # 段を返す所は level_cover.scenario_levels の 1 つ（前の版の形の外部結合も同じに数える）
    its_doc, xts_doc = repo.d("integration-tests.yaml"), repo.d("external-tests.yaml")
    lv = level_cover.scenario_levels(its_doc, xts_doc)
    own_ids = {id(x) for x in _items(its_doc)}
    for sc in lv["内部結合"] + lv["外部結合"]:
        src = "integration-tests.yaml" if id(sc) in own_ids else "external-tests.yaml"
        base = {k: {_s(x) for x in _list(sc.get(k))} for k in ("fn", "screens", "apis", "batches", "interfaces")}
        for p in [x for x in _list(sc.get("patterns")) if isinstance(x, dict)]:
            own = {k: base[k] | {_s(x) for x in _list(p.get(k))} for k in base}
            out.append({"level": "T03", "key": f"{_s(sc.get('name'))} の {_s(p.get('name')) or _s(p.get('id'))}（{_s(sc.get('id'))} {_s(p.get('id'))}）",
                        "where": repo.dp(src), "row": p, "scenario": sc, **own, "req": set(), "doc": src,
                        "aspect": _s(p.get("aspect")), "error": _s(p.get("error")), "text": _text([p.get("name"), p.get("expected")]),
                        "pending": _pending(sc, p), "expect": _text(p.get("expected"))})
    # 総合テスト（T02 の列）: 総合テストの原本（system-tests.yaml）のパターン。手順の作業と期待を文として持つ（業務の状態の移りに当てる）
    for sc in _items(repo.d("system-tests.yaml")):
        for p in [x for x in _list(sc.get("patterns")) if isinstance(x, dict)]:
            steps = [x for x in _list(p.get("steps")) if isinstance(x, dict)]
            exp = [p.get("expected")] + [x.get("expected") for x in steps]
            out.append({"level": "T02", "key": f"{_s(sc.get('name'))} の {_s(p.get('name')) or _s(p.get('id'))}（{_s(sc.get('id'))} {_s(p.get('id'))}）",
                        "where": repo.dp("system-tests.yaml"), "row": p, "scenario": sc, "doc": "system-tests.yaml",
                        "fn": set(), "screens": set(), "apis": set(), "batches": set(), "interfaces": set(), "req": set(),
                        "aspect": "", "error": "", "text": _text([p.get("name"), [x.get("step") for x in steps], exp]),
                        "pending": _pending(sc, p), "expect": _text(exp)})
    for where, ut in repo.units:
        tech = _s(ut.get("technique"))
        src = _s(ut.get("from"))
        out.append({"level": "T04", "key": _s(ut.get("id")), "where": where, "row": ut,
                    "fn": {_s(x) for x in _list(ut.get("fn"))}, "screens": {src.split("#")[0]} if src.startswith("SC-") else set(),
                    "apis": {src.split("#")[0]} if src.startswith("API-") else set(), "batches": {_s(x) for x in _list(ut.get("batches"))},
                    "interfaces": set(), "req": set(), "aspect": _s(ut.get("aspect")) or TECHNIQUE_ASPECT.get(tech, ""),
                    "error": _s(ut.get("error")) or (src.split("#", 1)[1] if src.startswith("API-") and "#" in src else ""),
                    "text": _text([ut.get("expected"), src]), "pending": _pending(ut), "expect": _text(ut.get("expected"))})
    return out


# ---------------------------------------------------------------- 確かめる対象と、要る観点の種類
def _crud(repo) -> dict[str, dict[str, str]]:
    """機能 → {エンティティの名前: ops}。"""
    out: dict[str, dict[str, str]] = {}
    for r in _items(repo.d("crud.yaml")):
        out.setdefault(_s(r.get("fn")), {})[_s(r.get("entity"))] = _s(r.get("ops")).upper()
    return out


def _fr(repo) -> dict[str, dict]:
    return {_s(x.get("id")): x for x in _items(repo.r("functional-requirements.yaml"))}


# architecture.yaml の data_protection（DP-NN。設計の側の点検 D16 と同じ置き場）の topic → 確かめる観点の種類
DP_ASPECT = {"排他": "排他の衝突", "途中で止まったとき": "途中で止まったときの戻し", "トランザクションの境界": "途中で止まったときの戻し",
             "バッチの再開": "途中で止まったときの戻し", "二重登録の防止": "二重登録"}


def _dp(repo) -> dict[str, dict]:
    arch = repo.d("architecture.yaml") or {}
    rows = arch.get("data_protection") if isinstance(arch, dict) else None
    return {_s(x.get("id")): x for x in _list(rows) if isinstance(x, dict) and _s(x.get("id"))}


def _fn_protection(fn: dict) -> list[str]:
    """機能が引く DP-NN（backend.protection と backend.steps[].protection）。"""
    be = fn.get("backend") if isinstance(fn.get("backend"), dict) else {}
    refs = list(_list(be.get("protection")))
    for st in _list(be.get("steps")):
        if isinstance(st, dict):
            refs += _list(st.get("protection"))
    return [_s(x) for x in refs if _s(x)]


def needs_of(repo, fn: dict) -> dict[str, str]:
    """機能に要る観点の種類 → 理由（設計から導く）。"""
    fid = _s(fn.get("id"))
    need: dict[str, str] = {}
    crud = _crud(repo).get(fid, {})
    writes = [e for e, ops in crud.items() if set(ops) & set("CUD")]
    screens = [_s(x) for x in _list(fn.get("screens"))]
    by_person = bool(screens or _list(fn.get("apis")))
    inputs = [x for x in _list(fn.get("input")) if isinstance(x, dict)]
    fields = [f for s in screens for f in _list((repo.screens.get(s) or {}).get("fields")) if isinstance(f, dict)]
    if any(x.get("required") for x in inputs + fields) or any(_s(f.get("check")) for f in fields):
        need["入力の誤り"] = "必須の入力や入力の確かめがある"
    bounds = [_s(f.get("name")) for f in inputs + fields if "min" in f or "max" in f]
    rules = [r for r in (repo.rules.get(_s(x)) for x in _list(fn.get("rules"))) if r]
    if bounds:
        need["境界値"] = f"範囲のある項目（{'・'.join(dict.fromkeys(bounds))}）"
    elif any(COMPARE.search(_s(x.get("when"))) for r in rules for x in _list(r.get("rules")) if isinstance(x, dict)):
        need["境界値"] = "業務ルールに大小の比べがある"
    if by_person and any("C" in crud[e] for e in writes):
        need["二重登録"] = "人や外から登録する"
    if any(set(crud[e]) & set("UD") for e in writes):
        need["排他の衝突"] = "同じデータを直す・消す"
    if len(writes) >= 2 or _list(fn.get("batches")) or _list(fn.get("interfaces")):
        need["途中で止まったときの戻し"] = "2 つ以上の表に書く" if len(writes) >= 2 else "バッチか外部 IF を通る"
    fr = _fr(repo).get(fid) or {}
    roles = {_s(x) for x in _list(fr.get("roles"))} | {_s(r) for s in _items(repo.d("screens.yaml")) if _s(s.get("id")) in screens
                                                      for r in _list(s.get("roles"))}
    if roles and by_person:
        need["権限"] = "画面か API から使い、使ってよい役割が決まっている"
    dps = _dp(repo)
    for ref in _fn_protection(fn):
        a = DP_ASPECT.get(_s((dps.get(ref) or {}).get("topic")))
        if a and a not in need:
            need[a] = f"データの保護の決め（{ref}）を引く"
    return need


def targets_of(repo) -> list[dict]:
    """確かめる対象の行（区分・ID・名前・要るテストの段・要る観点の種類・エラー）。"""
    rows: list[dict] = []
    fns = _items(repo.d("functions.yaml"))
    fn_ids = {_s(f.get("id")) for f in fns}
    fr = _fr(repo)
    for f in fns:
        rows.append({"kind": "機能", "id": _s(f.get("id")), "name": _s(f.get("name")) or _s((fr.get(_s(f.get("id"))) or {}).get("name")),
                     "need": {"T03"} | ({"T04"} if repo.units else set()), "aspects": needs_of(repo, f),
                     "errors": [e for e in _list(f.get("errors")) if isinstance(e, dict) and _s(e.get("code") or e.get("when"))], "row": f,
                     "br": {_s(x) for x in _list((fr.get(_s(f.get("id"))) or {}).get("br"))}})
    for s in _items(repo.d("screens.yaml")):
        rows.append({"kind": "画面", "id": _s(s.get("id")), "name": _s(s.get("name")), "need": {"T03"}, "aspects": {}, "errors": [], "row": s})
    for aid, op in repo.api_ops():
        rows.append({"kind": "API", "id": aid, "name": _s(op.get("summary")) or op.get("_path", ""), "need": {"T03"}, "aspects": {}, "errors": [], "row": op})
    for b in _items(repo.d("batches.yaml")):
        need = {}
        if not _empty(b.get("errors")):
            need["途中で止まったときの戻し"] = "失敗の扱いが決まっている"
        if not _empty(b.get("rerun")):
            need["二重登録"] = "やり直しても二重にしない決めがある"
        rows.append({"kind": "バッチ", "id": _s(b.get("id")), "name": _s(b.get("name")), "need": {"T03"}, "aspects": need, "errors": [], "row": b})
    for i in _items(repo.d("interfaces.yaml")):
        need = {"途中で止まったときの戻し": "エラーと再送の決めがある"} if not (_empty(i.get("errors")) and _empty(i.get("retry"))) else {}
        rows.append({"kind": "外部 IF", "id": _s(i.get("id")), "name": _s(i.get("name")), "need": {"T03"}, "aspects": need, "errors": [],
                     "row": i, "quiet": {"T03"}})   # シナリオの有無は D6 が言う
    for rid, r in repo.rules.items():
        rows.append({"kind": "決定表", "id": rid, "name": _s(r.get("name")), "need": set(), "aspects": {}, "errors": [], "row": r})
    for eid, e in repo.entities.items():
        rows.append({"kind": "エンティティ", "id": eid, "name": _s(e.get("name")), "need": set(), "aspects": {}, "errors": [], "row": e})
    arch = repo.d("architecture.yaml") or {}
    for did, dp in _dp(repo).items():
        a = DP_ASPECT.get(_s(dp.get("topic")))
        if a:
            rows.append({"kind": "方式の横断", "id": did, "name": _text([dp.get("topic"), dp.get("method")]) or did, "need": set(),
                         "aspects": {a: f"データの保護の決め（{_s(dp.get('topic'))}）がある"}, "errors": [], "row": dp, "anywhere": True})
    for c in [x for x in _list(arch.get("crosscutting") if isinstance(arch, dict) else None) if isinstance(x, dict)]:
        t = _text([c.get("topic"), c.get("decision")])
        need = {}
        if "排他" in t or "同時" in t:
            need["排他の衝突"] = "方式に排他の決めがある"
        if re.search(r"戻し|ロールバック|トランザクション|取り消し", t):
            need["途中で止まったときの戻し"] = "方式に異常時の戻しの決めがある"
        if need:
            rows.append({"kind": "方式の横断", "id": _s(c.get("id")) or _s(c.get("topic")), "name": _s(c.get("topic")), "need": set(),
                         "aspects": need, "errors": [], "row": c, "anywhere": True})
    # 要件の側
    br_fn: dict[str, set] = {}
    for fid, x in fr.items():
        for b in _list(x.get("br")):
            br_fn.setdefault(_s(b), set()).add(fid)
    br = repo.r("business-requirements.yaml") or {}
    for b in _items(br):
        if [x for x in _list(b.get("rules")) if _s(x)]:
            rows.append({"kind": "業務ルール", "id": _s(b.get("id")), "name": _s(b.get("label")) or _s(b.get("title")), "need": {"T02"},
                         "aspects": {}, "errors": [], "row": b, "via_fn": br_fn.get(_s(b.get("id")), set())})
    ents = {_s(e.get("name")): eid for eid, e in repo.entities.items()}
    seen: set[tuple[str, str, str]] = set()   # 同じものの状態は業務をまたいで 1 度（受注の状態を受注と出荷の 2 つの業務が書く）
    for p in [x for x in _list(br.get("processes") if isinstance(br, dict) else None) if isinstance(x, dict)]:
        st = p.get("states") if isinstance(p.get("states"), dict) else {}
        for t in [x for x in _list(st.get("transitions")) if isinstance(x, dict)]:
            a, b2 = _s(t.get("from")), _s(t.get("to"))
            if not a or not b2 or a.startswith("（") or (_s(st.get("of")), a, b2) in seen:
                continue
            seen.add((_s(st.get("of")), a, b2))
            rows.append({"kind": "業務の状態の移り", "id": f"{_s(p.get('id'))}#{a}->{b2}", "name": f"{_s(st.get('of'))}: {a} → {b2}",
                         "need": {"any"}, "aspects": {}, "errors": [], "row": t, "entity": ents.get(_s(st.get("of"))), "from": a, "to": b2,
                         "process": _s(p.get("id"))})
    for x in _items(repo.r("functional-requirements.yaml")) + _items(repo.r("nonfunctional-requirements.yaml")):
        i = _s(x.get("id"))
        if i in fn_ids:
            continue   # 設計の機能の行で見る
        rows.append({"kind": "非機能要件" if i.startswith("NF-") else "機能要件（設計に無い）", "id": i, "name": _s(x.get("label")) or _s(x.get("name")),
                     "need": {"T02"}, "aspects": {}, "errors": [], "row": x, "quiet": {"T02"}})   # 観点の有無は Z2 が言う
    return rows


# ---------------------------------------------------------------- 突き合わせ
def _fn_of(repo) -> dict[str, dict]:
    return {_s(f.get("id")): f for f in _items(repo.d("functions.yaml"))}


def hits(repo, row: dict, tests: list[dict]) -> dict[str, list[dict]]:
    """対象を確かめるテスト（段 → テストの並び）。"""
    kind, rid = row["kind"], row["id"]
    fns = _fn_of(repo)
    out: dict[str, list[dict]] = {lv: [] for lv, _ in LEVELS}
    for t in tests:
        ok = False
        if kind in ("機能",):
            ok = rid in t["fn"] or rid in t["req"] or bool(t["req"] & row.get("br", set()))
        elif kind == "画面":
            ok = rid in t["screens"]
        elif kind == "API":
            ok = rid in t["apis"] or any(rid in [_s(x) for x in _list((fns.get(f) or {}).get("apis"))] for f in t["fn"])
        elif kind == "バッチ":
            bfn = {_s(x) for x in _list(row["row"].get("fn"))}
            ok = rid in t["batches"] or bool(t["level"] == "T03" and bfn & t["fn"])
        elif kind == "外部 IF":
            ok = rid in t["interfaces"]
        elif kind == "決定表" or kind == "エンティティ":
            ok = _s(t["row"].get("from")).startswith(f"{rid}#")
        elif kind == "業務ルール":
            ok = rid in t["req"] or bool(t["req"] & row.get("via_fn", set()))
        elif kind == "業務の状態の移り":
            en = row.get("entity")
            if t["level"] == "T04":
                ok = bool(en) and _s(t["row"].get("from")) == f"{en}#{row['from']}->{row['to']}"
            elif t["level"] == "T03":
                ok = row["to"] in t["text"] and bool(t["fn"])
            else:
                ok = row["to"] in t["text"]
        elif kind in ("非機能要件", "機能要件（設計に無い）"):
            ok = rid in t["req"]
        if ok:
            out[t["level"]].append(t)
    return out


def _aspect_hits(repo, row: dict, tests: list[dict], got: dict[str, list[dict]]) -> dict[str, list[dict]]:
    pool = tests if row.get("anywhere") else [t for lv in got.values() for t in lv]
    return {a: [t for t in pool if t["aspect"] == a] for a in row["aspects"]}


def _error_hit(err: dict, pool: list[dict]) -> bool:
    code, msg = _s(err.get("code")), _s(err.get("message"))
    return any((code and (t["error"] == code or code in t["text"])) or (msg and msg in t["text"]) for t in pool)


def table(repo) -> list[dict]:
    """表の行: 対象と、段ごとのテスト・足りない段・足りない観点の種類・確かめていないエラー。"""
    tests = tests_of(repo)
    out = []
    for row in targets_of(repo):
        got = hits(repo, row, tests)
        need = set(row["need"])
        if "any" in need:
            lack_lv = [] if any(got.values()) else ["any"]
        else:
            lack_lv = [lv for lv, _ in LEVELS if lv in need and not got[lv]]
        ah = _aspect_hits(repo, row, tests, got)
        lack_as = [a for a in row["aspects"] if not ah.get(a)]
        pool = [t for lv in got.values() for t in lv]
        lack_err = [e for e in row["errors"] if not _error_hit(e, pool)]
        out.append(row | {"got": got, "lack_levels": lack_lv, "lack_aspects": lack_as, "lack_errors": lack_err})
    return out


# ---------------------------------------------------------------- 検査（spec_check から呼ぶ）
def _label(row: dict) -> str:
    return f"{row['kind']}「{row['name'] or row['id']}」（{row['id']}）"


def check(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    """[(level, code, where, msg)]。設計の機能（functions.yaml）がまだ無い案件は見ない。"""
    if not _items(repo.d("functions.yaml")):
        return []
    out: list[tuple[str, str, str, str]] = []
    names = dict(LEVELS)
    for row in table(repo):
        where = _where(repo, row)
        for lv in row["lack_levels"]:
            if lv in row.get("quiet", set()):
                continue
            what = "テストが総合・結合・単体のどれにも" if lv == "any" else names[lv] + "が"
            out.append(("warn", "TC1", where, f"{_label(row)} を確かめる{what}無い"))
        for a in row["lack_aspects"]:
            out.append(("warn", "TC2", where, f"{_label(row)} の「{a}」（{row['aspects'][a]}）を確かめるテストが無い"))
        for e in row["lack_errors"]:
            out.append(("warn", "TC2", where, f"{_label(row)} のエラー「{_s(e.get('message')) or _s(e.get('when'))}」（{_s(e.get('code'))}）を確かめるテストが無い"))
    out += check_writing(repo, release)
    tests = tests_of(repo)
    out += check_pending(repo, tests)
    out += check_unit_conflicts(repo, tests)
    out += check_it_errors(repo, tests)
    return out


def _where(repo, row: dict) -> str:
    k = row["kind"]
    if k in ("機能",):
        return repo.dp("functions.yaml")
    if k == "画面":
        return repo.dp("screens.yaml")
    if k == "バッチ":
        return repo.dp("batches.yaml")
    if k == "外部 IF":
        return repo.dp("interfaces.yaml")
    if k == "方式の横断":
        return repo.dp("architecture.yaml")
    if k in ("業務ルール", "業務の状態の移り"):
        return repo.rp("business-requirements.yaml")
    return _s(row["row"].get("_file")) or "openapi.yaml"


def vague(v) -> list[str]:
    """「正しく動くこと」の形の文（期待する結果・合否の基準）。"""
    return [x for x in (_text(y) for y in _list(v)) if x and VAGUE.search(x)]


def check_writing(repo, release: str | None = None) -> list[tuple[str, str, str, str]]:
    """TC3 実行できる書き方か + TC2 知らない観点の種類。"""
    out: list[tuple[str, str, str, str]] = []
    crud = _crud(repo)
    for t in tests_of(repo):
        r, w, key = t["row"], t["where"], t["key"]
        if t.get("doc") in OWN_CHECK:
            continue   # 外部結合・総合の原本の書き方（観点・期待・前提）は level_cover の LV2・LV3 が見る（同じ検査を 2 つ持たない）
        if t["aspect"] and t["aspect"] not in ASPECTS:
            out.append(("error", "TC2", w, f"{key} の観点の種類「{t['aspect']}」が決まった語（{'・'.join(ASPECTS)}）でない"))
        if t["level"] == "T02":
            for x in vague(r.get("criteria")):
                out.append(("warn", "TC3", w, f"総合テストの観点 {key} の合否の基準「{x}」が具体的でない（数・画面の表示・データの状態で書く）"))
            continue
        for x in vague(r.get("expected")):
            out.append(("warn", "TC3", w, f"{key} の期待する結果「{x}」が具体的でない（画面の表示・データの状態・外への送りを値で書く）"))
        if _empty(r.get("input")):
            out.append(("warn", "TC3", w, f"{key} に入力の値が無い"))
        if t["level"] == "T04":
            tg = r.get("target") if isinstance(r.get("target"), dict) else {}
            if _empty(tg.get("module")) or _empty(tg.get("function")):
                out.append(("warn", "TC3", w, f"{key} に呼ぶ所（モジュールと関数）が無い"))
            continue
        sc = t["scenario"]
        pre = _text([sc.get("precondition"), r.get("precondition")])
        if not pre:
            out.append(("warn", "TC3", w, f"{key} に前提のデータが無い"))
        elif not CONCRETE.search(pre):
            out.append(("warn", "TC3", w, f"{key} の前提のデータ「{pre[:40]}」が具体的でない（架空のデータの名前・件数・値で書く）"))
    for sc in _items(repo.d("integration-tests.yaml")):
        exp = _text([p.get("expected") for p in _list(sc.get("patterns")) if isinstance(p, dict)])
        writes = [e for f in _list(sc.get("fn")) for e, ops in crud.get(_s(f), {}).items() if set(ops) & set("CUD")]
        name = f"結合テスト「{_s(sc.get('name'))}」（{_s(sc.get('id'))}）"
        if writes and exp and not (DB_WORDS.search(exp) or any(e in exp for e in writes)):
            out.append(("warn", "TC3", repo.dp("integration-tests.yaml"),
                        f"{name} は {'・'.join(dict.fromkeys(writes))} に書くのに、期待する結果にデータの状態（どの表に何が何件・どの状態）が無い"))
        if _list(sc.get("interfaces")) and exp and not OUT_WORDS.search(exp):
            out.append(("warn", "TC3", repo.dp("integration-tests.yaml"), f"{name} は外部 IF をまたぐのに、期待する結果に外への送り（ファイル・送った件数）が無い"))
    return out


# ---------------------------------------------------------------- TC4〜TC6（汎用版 0.4.3。試しの案件の独立レビュー R3-01・R3-03）
def _inquiries(repo) -> dict[str, dict]:
    return {_s(x.get("id")): x for x in _items(repo.r("inquiries.yaml"))}


def pending_tests(tests: list[dict]) -> dict[str, list[dict]]:
    """問合せ → その回答待ちのテスト（合否から外すもの）。"""
    out: dict[str, list[dict]] = {}
    for t in tests:
        for q in t["pending"]:
            out.setdefault(q, []).append(t)
    return out


def check_pending(repo, tests: list[dict]) -> list[tuple[str, str, str, str]]:
    """TC4: 期待値が回答待ちなのに pending が無い・pending の問合せが無い・もう回答が出た・回答待ちのテストの一覧。"""
    out: list[tuple[str, str, str, str]] = []
    inq = _inquiries(repo)
    for t in tests:
        if not t["pending"] and PENDING_TEXT.search(t["expect"]):
            ids = list(dict.fromkeys(INQ_ID.findall(t["expect"])))
            what = "合否の基準" if t["level"] == "T02" else "期待する結果"
            out.append(("warn", "TC4", t["where"], f"{t['key']} の{what}が問合せの回答待ちなのに pending が無い（"
                        + (f"pending: {ids[0] if len(ids) == 1 else '[' + ', '.join(ids) + ']'} と書く" if ids else "pending: INQ-NNN と書く")
                        + "。書けば合否から外して一覧に出す）"))
    for q, ts in pending_tests(tests).items():
        keys = "・".join(t["key"] for t in ts[:8]) + (f" ほか {len(ts) - 8} 件" if len(ts) > 8 else "")
        where = ts[0]["where"]
        if not PENDING_ID.match(q):
            out.append(("warn", "TC4", where, f"pending の「{q}」が問合せの ID（INQ-NNN）か問合せの候補（C-XX-NN）の形でない（{keys}）"))
            continue
        row = inq.get(q)
        if q.startswith("INQ-") and inq and row is None:
            out.append(("warn", "TC4", where, f"pending の {q} が問合せの一覧に無い（{keys}）"))
        elif row is not None and naming.sumi(row.get("status")) in ANSWERED:
            out.append(("warn", "TC4", where, f"{q} は{_s(row.get('status'))}。回答待ちのテスト {len(ts)} 件（{keys}）の期待値を回答に直し、pending を外す"))
        else:
            out.append(("warn", "TC4.待ち", where, f"{q} の回答待ちのテストが {len(ts)} 件（{keys}）。合否から外している（回答が出たら期待値を直して pending を外す）"))
    return out


def _states(repo) -> set[str]:
    """エンティティの状態の名前（遷移の移る前と移った先）。"""
    out: set[str] = set()
    for e in repo.entities.values():
        for t in _list((e.get("states") or {}).get("transitions")):
            if isinstance(t, dict):
                out |= {_s(t.get("from")), _s(t.get("to"))}
    return {x for x in out if x and not x.startswith("（")}


def _rule_refs(repo, t: dict, fns: dict) -> dict[str, str]:
    """単体テストが引く決定表の規則（RL-NN#Rn → どう引くか）。from で指していればそれだけ。
    指していなければ、期待するエラーのコードの、機能の errors の when が、その機能の決定表の規則の when と語で重なるもの。"""
    src = _s(t["row"].get("from"))
    if src.startswith("RL-") and "#" in src:
        return {src: "from"}
    codes = set(ERR_CODE.findall(t["expect"])) | ({t["error"]} if t["error"] else set())
    out: dict[str, str] = {}
    for f in sorted(t["fn"]):
        fn = fns.get(f) or {}
        for e in [x for x in _list(fn.get("errors")) if isinstance(x, dict) and _s(x.get("code")) in codes]:
            for rid in _list(fn.get("rules")):
                for row in [x for x in _list((repo.rules.get(_s(rid)) or {}).get("rules")) if isinstance(x, dict)]:
                    if _within(_s(e.get("when")), _s(row.get("when"))) >= SAME_WHEN:
                        out.setdefault(f"{_s(rid)}#{_s(row.get('id'))}", f"機能 {f} のエラー {_s(e.get('code'))} の when が重なる")
    return out


def check_unit_conflicts(repo, tests: list[dict]) -> list[tuple[str, str, str, str]]:
    """TC5: 同じ決定表の規則を引く単体テストどうしで、期待する状態（その決定表の結果に出る状態の名前とエラーのコード）が重ならない。"""
    fns = _fn_of(repo)
    states = _states(repo)
    groups: dict[str, list[tuple[dict, frozenset, str]]] = {}
    for t in tests:
        if t["level"] != "T04" or t["pending"]:
            continue
        for ref, how in _rule_refs(repo, t, fns).items():
            rl = repo.rules.get(ref.split("#")[0]) or {}
            vocab = {x for x in states if x in _text([r.get("then") for r in _list(rl.get("rules")) if isinstance(r, dict)])}
            got = frozenset({x for x in vocab if x in t["expect"]} | set(ERR_CODE.findall(t["expect"])) | ({t["error"]} if t["error"] else set()))
            if got:
                groups.setdefault(ref, []).append((t, got, how))
    out: list[tuple[str, str, str, str]] = []
    for ref, rows in groups.items():
        kinds: dict[frozenset, list[tuple[dict, str]]] = {}
        for t, got, how in rows:
            kinds.setdefault(got, []).append((t, how))
        if not any(not (a & b) for a in kinds for b in kinds if a != b):
            continue
        rid, rn = ref.split("#", 1)
        rl = repo.rules.get(rid) or {}
        row = next((r for r in _list(rl.get("rules")) if isinstance(r, dict) and _s(r.get("id")) == rn), {})
        parts = []
        for got, ts in kinds.items():
            names = "・".join(t["key"] + ("" if how == "from" else f"〈{how}〉") for t, how in ts[:4]) + (f" ほか {len(ts) - 4} 件" if len(ts) > 4 else "")
            parts.append(f"{'・'.join(sorted(got))}（{names}）")
        out.append(("warn", "TC5", rows[0][0]["where"],
                    f"決定表「{_s(rl.get('name')) or rid}」の {rn}（{_s(row.get('when'))[:50]}）を引く単体テストで、期待する状態が違う: "
                    + " ／ ".join(parts) + "。どれかが規則と食い違う（規則か期待値を直す。回答待ちなら pending: INQ-NNN を書く）"))
    return out


def check_it_errors(repo, tests: list[dict]) -> list[tuple[str, str, str, str]]:
    """TC6: 結合テストのパターンが期待するエラーが、通る機能・API・バッチの errors に無い / バッチの errors にだけある。"""
    fns = _fn_of(repo)
    bts = {_s(b.get("id")): b for b in _items(repo.d("batches.yaml"))}
    ops = dict(repo.api_ops())
    arch = repo.d("architecture.yaml") or {}
    common = set(re.findall(r"\b[A-Z][A-Z0-9_]{3,}\b", _text(arch.get("crosscutting") if isinstance(arch, dict) else None)))   # 方式の横断の共通のコード（FORBIDDEN など）
    out: list[tuple[str, str, str, str]] = []
    for t in tests:
        if t["level"] != "T03" or t["pending"] or t.get("doc") in OWN_CHECK:
            continue
        fs = sorted(t["fn"])
        apis = set(t["apis"]) | {_s(a) for f in fs for a in _list((fns.get(f) or {}).get("apis"))}
        known = {_s(e.get("code")) for f in fs for e in _list((fns.get(f) or {}).get("errors")) if isinstance(e, dict)}
        known |= {_s(c) for a in apis for c in _list((ops.get(a) or {}).get("x-error-codes"))} | common
        btext = _text([(bts.get(b) or {}).get("errors") for b in sorted(t["batches"])])
        if t["error"]:
            if t["error"] not in known and t["error"] not in btext:
                out.append(("warn", "TC6", t["where"], (f"{t['key']} が期待するエラー {t['error']} は、通る機能（{'・'.join(fs) or 'なし'}）・API・バッチのどの errors にも、"
                                                        "方式の共通のコードにも無い（設計に無い動きを期待している。機能の errors に足すか、期待を直す）")))
            continue
        if t["aspect"] in ("", "正常"):
            continue
        name = _s(t["row"].get("name"))
        for b in sorted(t["batches"]):
            bt = bts.get(b) or {}
            for e in [x for x in _list(bt.get("errors")) if isinstance(x, dict)]:
                if _within(name, _s(e.get("when"))) < 0.6:
                    continue
                bfn = [_s(x) for x in _list(bt.get("fn")) if _s(x) in fns]
                if bfn and not any(_within(_s(e.get("when")), _s(x.get("when"))) >= SAME_WHEN for f in bfn for x in _list(fns[f].get("errors")) if isinstance(x, dict)):
                    out.append(("warn", "TC6", t["where"], (f"{t['key']} が期待する扱い（バッチ {b} の errors「{_s(e.get('when'))[:40]}」）が、"
                                                            f"そのバッチを受け持つ機能（{'・'.join(bfn)}）の errors に無い"
                                                            "（機能の設計から作ると、この期待を満たさない。機能の errors に足す）")))
    return out


def pending_markdown(tests: list[dict], inq: dict | None = None) -> str:
    """回答待ちのテストの一覧（問合せごと。PR の本文に貼る）。"""
    inq = inq or {}
    lines = ["| 問合せ | 状態 | テスト | 件数 |", "|---|---|---|---|"]
    for q, ts in sorted(pending_tests(tests).items()):
        lines.append(f"| {q} | {_s((inq.get(q) or {}).get('status')) or '—'} | {'・'.join(t['key'] for t in ts)} | {len(ts)} |")
    return "\n".join(lines) if len(lines) > 2 else "回答待ち（pending）のテストは無い"


# ---------------------------------------------------------------- 人が読む表（Markdown）
def _cell(ts: list[dict]) -> str:
    if not ts:
        return "—"
    keys = [t["key"] for t in ts]
    return "・".join(keys[:3]) + (f" ほか {len(keys) - 3} 件" if len(keys) > 3 else "")


def markdown(rows: list[dict], gaps_only: bool = False) -> str:
    names = dict(LEVELS)
    lines = ["| 区分 | 確かめる対象 | " + " | ".join(n for _, n in LEVELS) + " | 足りないもの |", "|---|---|---|---|---|---|"]
    for r in rows:
        lack = [("どのテストも無い" if lv == "any" else f"{names[lv]}が無い") for lv in r["lack_levels"] if lv not in r.get("quiet", set())]
        lack += [f"「{a}」が無い" for a in r["lack_aspects"]]
        lack += [f"エラー「{_s(e.get('message')) or _s(e.get('when'))}」が無い" for e in r["lack_errors"]]
        if gaps_only and not lack:
            continue
        lines.append(f"| {r['kind']} | {r['name'] or r['id']}（{r['id']}） | {_cell(r['got']['T02'])} | {_cell(r['got']['T03'])} | "
                     f"{_cell(r['got']['T04'])} | {'・'.join(lack) or 'なし'} |")
    return "\n".join(lines)


def main(argv=None) -> int:
    sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent))
    import spec_check as SC
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=".")
    ap.add_argument("--gaps", action="store_true", help="足りない行だけ出す")
    ap.add_argument("--check", action="store_true", help="TC1〜TC6 の検査だけ出す")
    ap.add_argument("--pending", action="store_true", help="回答待ち（pending）のテストの一覧だけ出す")
    ap.add_argument("--release", choices=["spec"])
    a = ap.parse_args(argv)
    repo = SC.Repo(pathlib.Path(a.root), SC.Report())
    if a.check:
        import check_levels
        res = check_levels.grade_results(check(repo, a.release), a.release, repo.root)
        for lv, c, w, m in res:
            print(f"{ {'error': 'エラー', 'warn': '警告', 'info': '情報'}[lv]} {c} {w}: {m}")
        print(f"test_trace: エラー {sum(1 for r in res if r[0] == 'error')} 件 / 警告 {sum(1 for r in res if r[0] == 'warn')} 件")
        return 1 if any(r[0] == "error" for r in res) else 0
    if a.pending:
        print(pending_markdown(tests_of(repo), _inquiries(repo)))
        return 0
    print(markdown(table(repo), a.gaps))
    return 0


if __name__ == "__main__":
    sys.exit(main())
