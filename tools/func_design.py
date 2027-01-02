#!/usr/bin/env python3
"""func_design — 機能仕様・バックエンドの処理・異常とデータの保護・画面の入出力（オーナー指摘 2026-12-21「設計チームを回す前」）。

オーナーの指摘（要点）:
  - 機能仕様書のような言葉で各モジュール（受注機能・出荷機能・商品マスタ機能）を説明する文書が無い
  - バックエンド側の処理の説明がなさすぎる
  - データ異常などでトランザクションが途中で止まった場合のデータ保護。楽観ロックか悲観ロックか
  - 画面の In/Out・IF の情報が足りない。受注検索の画面は受注番号だけでは使いにくい。受注日・登録担当者・商品でも探せないと駄目

原本と文書:
  - 機能仕様（業務ごとの言葉の説明）: docs/02-design/01-functions/function-specs.yaml → 業務ごとの基本設計書（DOC-D03）の「機能仕様」
  - バックエンドの処理: functions.yaml の行の backend → 基本設計書の「バックエンドの処理」（段の順・テーブルと順・トランザクションの範囲・保護の方式）
    と機能詳細設計書（DOC-D21）の「バックエンドの処理」（段ごとの条件・キー・失敗したとき）
  - 異常とデータの保護: 設計の architecture.yaml の data_protection（DP-NN）→ 方式設計書（DOC-D01）の 6 章
  - 画面の入出力: 画面の詳細（specs/design/{業務}/screens/*.yaml）の search・list・fields の io・events の api / fn
    → 画面詳細設計書（DOC-D23）の「検索条件」「一覧」と、基本設計書の「画面」

spec_check の検査（このモジュールの checks が返す。警告の重さは templates/standards/check-levels.yaml）:
  D16  異常とデータの保護: 方式設計書に節が無い・点検表（templates/checklists/data-protection.yaml）の項目の欠け
      ・排他の方式が楽観ロックでも悲観ロックでもない（エラー）・使う基準（when）が無い・
      楽観ロックを使う機能が更新するエンティティに版の列が無い
  D17 画面の入出力: 検索の画面（検索と一覧・マスタの保守）に検索条件が無い・検索条件が番号 1 つだけ（番号・コードだけ）・
      日付の範囲が無い・一覧の列・並び順・件数（ページ）が無い・画面が呼ぶ API・機能が無い（どれも警告。オーナーの指摘どおり）。
      候補は画面の機能が読むエンティティの属性（日付・ほかのエンティティを指す項目・状態）から出す
  D18 機能仕様とバックエンドの処理: 業務に機能仕様が無い・7 つの項目の欠け / 機能にバックエンドの処理が無い・
      トランザクションの範囲・保護の方式が無い（更新のある機能）・CRUD と更新の段の食い違い /
      知らない段の種類・方式設計書に無い DP・外部 IF 一覧に無い IF（エラー）
"""
from __future__ import annotations

import functools
import pathlib
import re

import source_yaml as yaml

import common_scan  # 型の既定の件数（画面が page を書かなければ型の値）

HERE = pathlib.Path(__file__).resolve().parent.parent
PROTECTION_CHECKLIST = HERE / "templates/checklists/data-protection.yaml"
COMMON_SCREENS = HERE / "templates/checklists/common-screens.yaml"

# 機能仕様（業務ごとの言葉の説明）の項目: キー → 人が読む名前
SPEC_ITEMS = (("purpose", "目的"), ("users", "使う人と場面"), ("flow", "処理の流れ"), ("data", "扱うデータ"),
              ("rules", "業務ルール"), ("relations", "他の機能との関わり"), ("exceptions", "例外"))
# バックエンドの処理の段（オーナーの言った順: 入力の検査 → 業務ルール → 計算 → データの更新 → 外部 IF → 結果の返し方）
STEP_KINDS = ("検査", "読む", "業務ルール", "計算", "更新", "外部 IF", "返す")
LOCKS = ("楽観ロック", "悲観ロック")
SEARCH_KINDS = ("一致", "部分一致", "範囲", "選択", "複数選択")
OP_NAMES = {"C": "作る", "R": "読む", "U": "更新", "D": "消す"}
VERSION_NAMES = ("版", "version")   # 楽観ロックの版の列（データ設計の標準 templates/standards/data.yaml の共通カラム。名前か列名で当てる）


def s(v) -> str:
    return "" if v is None else str(v).strip()


def as_list(v) -> list:
    if v is None or v == "":
        return []
    return v if isinstance(v, list) else [v]


def empty(v) -> bool:
    return v is None or (isinstance(v, (str, list, dict)) and not v)


SHOWN_KEYS = ("text", "name", "what")   # 辞書で書いた 1 件のうち、そのキーの値だけを文として出すもの
FLOW_KEYS = ("id", "step", "text", "name", "who", "screen", "fn", "data")   # 処理の流れを行で書くときのキー


def _shown(x: dict, keys) -> str | None:
    """辞書の 1 件のうち、文として出すキー: 中身のある最初のキー（`- text:` のように空なら、ほかのキーの中身を出す）。"""
    return next((k for k in keys if not empty(x.get(k)) and s(x[k])), None)


def _nested(v) -> bool:
    """シートの 1 行に文として出せない値（辞書か、中に並び・辞書を持つ並び）。"""
    return isinstance(v, dict) or (isinstance(v, list) and any(isinstance(y, (list, dict)) for y in v))


def _pair(k, v, sep: str) -> str:
    """辞書の 1 組を 1 行の文にする。キーに矢印があれば、区切りは「: 」のままにする（矢印を重ねない）。"""
    k = s(k)
    v = "、".join(s(x) for x in v) if isinstance(v, list) else s(v)
    return f"{k}{': ' if '→' in k else sep}{v}" if v else k


def text_lines(v, numbered: bool = False, sep: str = ": ") -> str:
    """文か並びを、人が読む行の文字にする（並びは 1 行 1 つ。numbered なら番号つき）。
    引用符なしの「相手: 内容」は YAML では 1 組の辞書になる。text・name・what の無い辞書は、組を「キー + sep + 値」の文にする（中身を落とさない）。"""
    if isinstance(v, dict):
        return "\n".join(_pair(k, x, sep) for k, x in v.items())
    xs = []
    for x in as_list(v):
        if isinstance(x, dict):
            k = _shown(x, SHOWN_KEYS)
            xs.append(s(x[k]) if k else text_lines({a: b for a, b in x.items() if a not in SHOWN_KEYS}, sep=sep))
        else:
            xs.append(s(x))
    xs = [x for x in xs if x]
    if numbered and len(xs) > 1:
        return "\n".join(f"{k}. {x}" for k, x in enumerate(xs, 1))
    return "\n".join(xs)


def load_yaml(p: pathlib.Path) -> dict:
    try:
        d = yaml.safe_load(p.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return {}
    return d if isinstance(d, dict) else {}


def protection_topics(path: pathlib.Path | None = None) -> list[dict]:
    """点検表の項目（topic・why・hint）。案件の写し（templates/checklists/）があればそれを使う。"""
    return [x for x in load_yaml(path or PROTECTION_CHECKLIST).get("items") or [] if isinstance(x, dict) and s(x.get("topic"))]


def search_rule(path: pathlib.Path | None = None) -> dict:
    """共通の画面の点検表の、検索と一覧の項目にある search（検索の条件の点検）。無ければ既定。"""
    for x in load_yaml(path or COMMON_SCREENS).get("items") or []:
        if isinstance(x, dict) and isinstance(x.get("search"), dict):
            return {"types": as_list(x.get("types")), **x["search"]}
    return {}


# ---------------------------------------------------------------- 原本から読む
def specs_by_business(m) -> dict[str, dict]:
    """機能仕様の行を、業務の名前（と業務の ID）で引けるようにする。"""
    out = {}
    for x in m.items("function-specs"):
        for k in (s(x.get("business")), s(x.get("id"))):
            if k:
                out.setdefault(k, x)
    return out


def spec_of(m, g: dict) -> dict:
    by = specs_by_business(m)
    return by.get(g["name"]) or by.get(s(g.get("id"))) or {}


def protections(m) -> list[dict]:
    return m.items("architecture", "data_protection")


def backend_of(f: dict) -> dict:
    b = f.get("backend")
    return b if isinstance(b, dict) else {}


def steps_of(f: dict) -> list[dict]:
    return [x for x in backend_of(f).get("steps") or [] if isinstance(x, dict)]


def step_target(m, st: dict) -> str:
    """段の対象（テーブル・業務ルール・外部 IF・API）を人が読む名前で。"""
    out = []
    if s(st.get("entity")):
        op = OP_NAMES.get(s(st.get("op")).upper()[:1], s(st.get("op")))
        out.append(s(st.get("entity")) + (f"（{op}）" if op else ""))
    for k in ("rule", "interface", "api", "batch"):
        for i in as_list(st.get(k)):
            out.append(m.name(i))
    return "\n".join(out)


def protection_names(m, ids) -> str:
    dp = {s(x.get("id")): x for x in protections(m)}
    out = []
    for i in as_list(ids):
        x = dp.get(s(i))
        if x:
            out.append("・".join(v for v in (s(x.get("topic")), s(x.get("method"))) if v) + f"（{s(x.get('name')) or s(x.get('id'))}）"
                       if s(x.get("name")) else "・".join(v for v in (s(x.get("topic")), s(x.get("method"))) if v))
        else:
            out.append(s(i))
    return "\n".join(out)


# ---------------------------------------------------------------- 画面の入出力
def is_search_screen(m, sc: dict, rule: dict | None = None) -> bool:
    import design_books as DB
    rule = rule if rule is not None else search_rule()
    types = tuple(as_list(rule.get("types"))) or ("検索と一覧", "マスタの保守")
    t = DB._screen_type(m, sc)
    if t:
        return t in types
    return bool(re.search(s(rule.get("name_words")) or "検索|一覧", s(sc.get("name"))))


def conditions(det: dict) -> list[dict]:
    v = det.get("search")
    if isinstance(v, dict):
        v = v.get("conditions")
    return [x if isinstance(x, dict) else {"name": s(x)} for x in as_list(v) if s(x.get("name") if isinstance(x, dict) else x)]


def list_spec(det: dict) -> dict:
    v = det.get("list")
    return v if isinstance(v, dict) else {}


def calls_of(det: dict) -> list[str]:
    """画面が呼ぶ API・機能（動きの api・fn と、画面の calls）。"""
    out = [s(x) for x in as_list(det.get("calls"))]
    for e in det.get("events") or []:
        if isinstance(e, dict):
            out += [s(x) for k in ("api", "fn") for x in as_list(e.get(k))]
    return [x for x in dict.fromkeys(out) if x]


def page_text(lst: dict) -> str:
    pg = lst.get("page")
    if isinstance(pg, dict):
        return "、".join(x for x in (f"1 ページ {s(pg.get('size'))} 件" if s(pg.get("size")) else "",
                                    f"上限 {s(pg.get('max'))} 件" if s(pg.get("max")) else "",
                                    s(pg.get("over")) and f"超えたとき: {s(pg.get('over'))}") if x)
    return s(pg)


def sort_text(lst: dict) -> str:
    out = []
    for x in as_list(lst.get("sort")):
        if isinstance(x, dict):
            out.append(f"{s(x.get('by'))}の{s(x.get('order')) or '昇順'}")
        elif s(x):
            out.append(s(x))
    return "、".join(out)


def condition_text(c: dict) -> str:
    return s(c.get("name")) + (f"（{s(c.get('kind'))}）" if s(c.get("kind")) else "")


def suggest_conditions(m, sc: dict) -> list[str]:
    """検索の候補: 画面の機能が扱う（CRUD の）エンティティと画面の項目の行き先の、日付・ほかのエンティティを指す項目・状態の属性
    （業務の原本から導く。受注の検索なら受注日・医療機関・状態）。作るエンティティを先に並べる（一覧に出すのは機能が作るもの）。"""
    fns = {s(x) for x in as_list(sc.get("fn"))}
    rows = [c for c in m.crud() if s(c.get("fn")) in fns]
    ents = [c.get("entity") for c in rows if "C" in s(c.get("ops")).upper()] + [c.get("entity") for c in rows]
    det = m.screen_details.get(s(sc.get("id"))) or {}
    ents += [s(f.get("maps_to")).split(".")[0] for f in det.get("fields") or [] if isinstance(f, dict) and "." in s(f.get("maps_to"))]
    out = []
    for en in dict.fromkeys(e for e in ents if s(e)):
        e = m.entity(en) or {}
        for a in e.get("attributes") or []:
            if not isinstance(a, dict):
                continue
            t = s(a.get("type")).lower()
            if t.startswith(("date", "timestamp")) or a.get("fk") or t.startswith("enum") or s(a.get("name")).endswith(("状態", "担当者", "者")):
                out.append(s(a.get("name")))
    return list(dict.fromkeys(x for x in out if x))[:8]


# ---------------------------------------------------------------- 検査（spec_check が呼ぶ）
def checks(m, release: str | None = None, protection_path=None, screens_path=None, standard_path=None) -> list[tuple[str, str, str, str]]:
    """返す: [(level error|warn, code, 原本のパス, 文)]。m は design_books.Model。"""
    out: list[tuple[str, str, str, str]] = []
    fns = m.items("functions")
    if not fns:
        return out
    fpath = m.paths.get("functions", "docs/02-design/01-functions/functions.yaml")
    apath = m.paths.get("architecture", "docs/02-design/00-architecture/architecture.yaml")
    spath = m.paths.get("function-specs", "docs/02-design/01-functions/function-specs.yaml")

    # D16 異常とデータの保護（方式設計書）
    dps = protections(m)
    dp_ids = {s(x.get("id")): x for x in dps}
    if not dps:
        out.append(("warn", "D16", apath, "方式設計書に異常とデータの保護（data_protection: トランザクションの境界・排他（楽観ロックか悲観ロックか）・"
                                       "途中で止まったときの戻し方・バッチの再開・二重登録の防止）が無い"))
    else:
        have = {s(x.get("topic")) for x in dps}
        for t in protection_topics(protection_path):
            if s(t.get("topic")) not in have:
                out.append(("warn", "D16", apath, f"異常とデータの保護に「{s(t.get('topic'))}」の決め事が無い（{s(t.get('why'))}）"))
        for x in dps:
            if s(x.get("topic")) == "排他":
                if s(x.get("method")) not in LOCKS:
                    out.append(("error", "D16", apath, f"{s(x.get('id'))} の排他の方式「{s(x.get('method'))}」が楽観ロックでも悲観ロックでもない"))
                if empty(x.get("when")):
                    out.append(("warn", "D16", apath, f"{s(x.get('id'))}（{s(x.get('method'))}）にどの処理で使うかの基準（when）が無い"))
            if empty(x.get("decision")):
                out.append(("warn", "D16", apath, f"{s(x.get('id'))}（{s(x.get('topic'))}）に決め事（decision）が無い"))
    optimistic = {i for i, x in dp_ids.items() if s(x.get("method")) == "楽観ロック"}

    # D18 バックエンドの処理（機能ごと）
    ifs = {s(x.get("id")) for x in m.items("interfaces")}
    crud: dict[str, dict[str, str]] = {}
    for c in m.crud():
        crud.setdefault(s(c.get("fn")), {})[s(c.get("entity"))] = s(c.get("ops")).upper()
    for f in fns:
        fid = s(f.get("id"))
        writes = {e for e, o in crud.get(fid, {}).items() if set(o) & set("CUD")}
        b = backend_of(f)
        if not b:
            out.append(("warn", "D18", fpath, f"{fid}（{s(f.get('name'))}）にバックエンドの処理（backend: 入力の検査 → 業務ルール → 計算 → "
                                            "データの更新 → 外部 IF → 結果の返し方と、トランザクションの範囲・保護の方式）が無い"))
            continue
        steps = steps_of(f)
        kinds = [s(x.get("kind")) for x in steps]
        for k in kinds:
            if k not in STEP_KINDS:
                out.append(("error", "D18", fpath, f"{fid} のバックエンドの処理の段「{k}」は {'・'.join(STEP_KINDS)} のどれでもない"))
        lack = [k for k in ("検査", "返す") if k not in kinds]
        if lack:
            out.append(("warn", "D18", fpath, f"{fid} のバックエンドの処理に{'・'.join(lack)}の段が無い"))
        upd = {s(x.get("entity")) for x in steps if s(x.get("kind")) == "更新" and s(x.get("entity"))}
        if writes - upd:
            out.append(("warn", "D18", fpath, f"{fid} は CRUD で {'・'.join(sorted(writes - upd))} を作る・更新する・消すが、"
                                            "バックエンドの処理に更新の段が無い（どのテーブルをどの順で更新するか）"))
        if crud.get(fid) is not None and upd - set(crud.get(fid, {})):
            out.append(("warn", "D18", fpath, f"{fid} のバックエンドの処理が更新する {'・'.join(sorted(upd - set(crud.get(fid, {}))))} が CRUD マトリックスに無い"))
        if upd or writes:
            if empty(b.get("transaction")):
                out.append(("warn", "D18", fpath, f"{fid} はデータを更新するが、トランザクションの範囲（transaction）が無い"))
            prot = [s(x) for x in as_list(b.get("protection"))] + [s(x) for st in steps for x in as_list(st.get("protection"))]
            if not any(s((dp_ids.get(p) or {}).get("topic")) == "排他" for p in prot):
                out.append(("warn", "D18", fpath, f"{fid} はデータを更新するが、方式設計書の排他の決め事（楽観ロック・悲観ロックの DP）を引いていない"))
            if set(prot) & optimistic:
                for en in sorted(upd | writes):
                    e = m.entity(en)
                    if e and not has_version(e, standard_path):
                        out.append(("warn", "D16", fpath, f"{fid} は楽観ロックで {en} を更新するが、{en} に版の列が無い"
                                                          "（データ設計の標準の共通カラムの版を外している。common_omit から version を消す）"))
        for p in [s(x) for x in as_list(b.get("protection"))] + [s(x) for st in steps for x in as_list(st.get("protection"))]:
            if p and p not in dp_ids:
                out.append(("error", "D18", fpath, f"{fid} が指す {p} が方式設計書の異常とデータの保護に無い"))
        for st in steps:
            for i in as_list(st.get("interface")):
                if s(i) not in ifs:
                    out.append(("error", "D18", fpath, f"{fid} のバックエンドの処理の外部 IF {s(i)} が外部 IF 一覧に無い"))

    # D18 機能仕様（業務ごとの言葉の説明）
    groups = m.businesses()
    names = {g["name"] for g in groups} | {s(g.get("id")) for g in groups}
    for x in m.items("function-specs"):
        if s(x.get("business")) and s(x.get("business")) not in names:
            out.append(("error", "D18", spath, f"機能仕様の業務「{s(x.get('business'))}」が業務ごとの基本設計書の業務に無い"
                                              f"（業務: {'・'.join(g['name'] for g in groups)}）"))
        biz = s(x.get("business")) or s(x.get("id"))
        for key, name in SPEC_ITEMS:
            bad, hidden = unshown(x.get(key), key)
            if bad:
                out.append(("error", "D18", spath, f"業務「{biz}」の機能仕様の{name}に、シートに出せない形がある（{'／'.join(bad)[:80]}）。"
                                                   "1 件は文か「相手: 内容」の 1 組で書く（入れ子にしない）"))
            if hidden:
                out.append(("warn", "D18.仕様", spath, f"業務「{biz}」の機能仕様の{name}の {'・'.join(hidden)} はシートに出ない（文の中に書く）"))
    for g in groups:
        if not (g["functions"] or g["screens"] or g["batches"]):
            continue
        sp = spec_of(m, g)
        if not sp:
            out.append(("warn", "D18", spath, f"業務「{g['name']}」に機能仕様（目的・使う人と場面・処理の流れ・扱うデータ・業務ルール・"
                                            "他の機能との関わり・例外を言葉で説明する節）が無い"))
            continue
        lack = [n for k, n in SPEC_ITEMS if empty(sp.get(k))]
        if lack:
            out.append(("warn", "D18.仕様", spath, f"業務「{g['name']}」の機能仕様に{'・'.join(lack)}が無い"))

    # D17 画面の入出力
    rule = search_rule(screens_path)
    num_re = s(rule.get("number_words")) or r"(番号|コード|ID|No\.?)$"
    date_re = s(rule.get("date_words")) or r"(日|日付|日時|年月|期間)"
    for sc in m.items("screens"):
        sid = s(sc.get("id"))
        det = m.screen_details.get(sid) or {}
        where = s(det.get("_rel")) or m.paths.get("screens", "")
        label = f"{sid}（{s(sc.get('name'))}）"
        if is_search_screen(m, sc, rule):
            conds = conditions(det)
            hint = [h for h in suggest_conditions(m, sc) if h not in {s(c.get('name')) for c in conds}]   # もう条件にあるものは出さない
            cand = f"。候補: {'・'.join(hint)}" if hint else "。目安: " + "・".join(as_list(rule.get("kinds")) or ["日付の範囲", "担当者", "取引先", "商品", "状態"])
            if not conds:
                out.append(("warn", "D17", where, f"{label} は検索の画面だが検索条件（search）が無い{cand}"))
            else:
                if all(re.search(num_re, s(c.get("name"))) for c in conds):
                    what = "番号 1 つだけ" if len(conds) == 1 else "番号・コードだけ"
                    out.append(("warn", "D17", where, f"{label} の検索条件が{what}（{'・'.join(s(c.get('name')) for c in conds)}）。"
                                                      f"番号を知らない人が探せない{cand}"))
                has_range = any(s(c.get("kind")) == "範囲" and (re.search(date_re, s(c.get("name"))) or s(c.get("type")).startswith(("date", "timestamp")))
                                for c in conds)
                if not has_range and not s((det.get("search") or {}).get("no_date") if isinstance(det.get("search"), dict) else ""):
                    out.append(("warn", "D17", where, f"{label} の検索条件に日付の範囲（kind: 範囲。受注日の何日から何日まで など）が無い"))
                for c in conds:
                    if s(c.get("kind")) and s(c.get("kind")) not in SEARCH_KINDS:
                        out.append(("warn", "D17", where, f"{label} の検索条件「{s(c.get('name'))}」の探し方「{s(c.get('kind'))}」は "
                                                          f"{'・'.join(SEARCH_KINDS)} のどれでもない"))
            lst = common_scan.effective_list(det, common_scan.UI(m.y.get(common_scan.STEM)))
            lack = [n for k, n in (("columns", "一覧の列（出力の項目）"), ("sort", "並び順"), ("page", "件数（1 ページの件数・上限）"))
                    if empty(lst.get(k))]
            if lack:
                out.append(("warn", "D17", where, f"{label} の一覧に{'・'.join(lack)}が無い"))
        if det and as_list(sc.get("fn")) and not calls_of(det):
            out.append(("warn", "D17", where, f"{label} の動き（events）に呼ぶ API・機能（api / fn）が無い（画面の入出力と IF の情報が読めない）"))
    return out


def has_version(e: dict, standard_path=None) -> bool:
    """物理の列（エンティティの属性 + データ設計の標準の共通カラム。外した列 common_omit を除く）に版の列があるか。
    共通カラムは tools/data_std.py の physical_attributes が全テーブルに足す（エンティティの YAML には書かない）。"""
    import data_std
    std = data_std.load_standard(standard_path) if standard_path else data_std.load_standard()
    return any(s(a.get("name")) in VERSION_NAMES or s(a.get("column")) in VERSION_NAMES for a in data_std.physical_attributes(e, std))


# ---------------------------------------------------------------- 機能仕様の図と表（言葉の説明を補う。2026-12-21 オーナー「機能仕様は言葉と必要なら絵や票でも説明ね」）
def flow_steps(sp: dict) -> list[dict]:
    """処理の流れの手順。文字列の手順には F1・F2 … を振る（言葉の説明・図の箱・表の行を同じ ID でつなぐ）。"""
    out = []
    for k, x in enumerate(as_list(sp.get("flow")), 1):
        if isinstance(x, dict):
            step = x.get("step") or x.get("text") or x.get("name") or text_lines({a: b for a, b in x.items() if a not in FLOW_KEYS})
            out.append({**x, "id": s(x.get("id")) or f"F{k}", "step": s(step)})
        elif s(x):
            out.append({"id": f"F{k}", "step": s(x)})
    return out


def _texts(v, sep: str = ": ") -> list[str]:
    """文か並びを、1 件ずつの文字にする（読み方は text_lines と同じ）。組が 2 つ以上ある辞書は、1 組を 1 件にする。"""
    if isinstance(v, dict):
        return text_lines(v, sep=sep).split("\n")
    out = []
    for x in as_list(v):
        t = text_lines([x], sep=sep)
        if t:
            out += t.split("\n") if isinstance(x, dict) and not _shown(x, SHOWN_KEYS) else [t]
    return out


def unshown(v, key: str) -> tuple[list[str], list[str]]:
    """機能仕様の 1 項目のうち、シートに書いたとおりに出ない所: (出せない形の値, 出ないキー)。"""
    bad, hidden = [], []
    pairs = isinstance(v, dict) and key != "flow"   # 直に書いた辞書は、全部の組を 1 行ずつ出す（text_lines と同じ）
    for x in as_list(v):
        if isinstance(x, list):
            bad.append(str(x))
            continue
        if not isinstance(x, dict):
            continue
        keys = ("step", "text", "name") if key == "flow" else SHOWN_KEYS
        shown = None if pairs else _shown(x, keys)
        if shown is None:
            bad += [f"{a}: {b}" for a, b in x.items() if _nested(b) and not (key == "flow" and a in FLOW_KEYS)]
            continue
        if isinstance(x[shown], (list, dict)):
            bad.append(f"{shown}: {x[shown]}")
        hidden += [str(k) for k in x if k not in (FLOW_KEYS if key == "flow" else (*SHOWN_KEYS, "id"))]
    return bad, list(dict.fromkeys(hidden))


def spec_rows(sp: dict) -> list[tuple[str, list[tuple]]]:
    """機能仕様のシートの行: [(項目の名前, [行, …])]。1 件を 1 行にする（行の形は design_books.Book.items）。
    処理の流れは ID、業務ルールは 1 からの番号を付け、他の機能との関わりは「相手: 内容」、例外は「起きること → すること」で 2 つの列に分ける。"""
    out = []
    for key, name in SPEC_ITEMS:
        if key == "flow":
            rows = [("no", x["id"], x["step"]) for x in flow_steps(sp)]
        elif key == "rules":
            rows = [("no", str(i), t) for i, t in enumerate(_texts(sp.get(key)), 1)]
        elif key in ("relations", "exceptions"):
            sep = ": " if key == "relations" else " → "
            rows = [("pair", *t.split(sep, 1)) if sep in t else ("full", t) for t in _texts(sp.get(key), sep)]
        else:
            rows = [("full", p) for t in _texts(sp.get(key)) for p in t.split("\n") if p.strip()]
        out.append((name, rows))
    return out


def wants(sp: dict, kind: str, default: bool) -> bool:
    """図・表を出すか。原本の figures（flow・states・screens_data）で決める。書かなければ既定（中身があれば出す）。"""
    f = sp.get("figures")
    return kind in [s(x) for x in as_list(f)] if f is not None else default


FLOW_W, FLOW_BW, FLOW_X0, FLOW_GAP, FLOW_PAD = 640, 520, 90, 22, 12


def _text_w(t: str, size: float) -> float:
    """文字の幅の見積もり（全角 = 字の大きさ、半角 = 0.55 倍）。字体に依らない（図の大きさを字体の有無で変えないため）。"""
    return sum(size if ord(ch) > 0x2000 else size * 0.55 for ch in t)


def _flow_wrap(t: str, size: float, width: float) -> list[str]:
    """文節（tools/line_breaks.py の budoux）で折る。文節が無ければ字で。1 つの文節が幅を超えるときだけ字で折る。"""
    try:
        import line_breaks
        units = line_breaks.phrases(t) or [t]
    except MemoryError:
        raise
    except Exception:   # budoux が無いときは字で折る
        units = list(t)
    lines, cur = [], ""
    for u in units:
        if _text_w(cur + u, size) > width and cur:
            lines.append(cur)
            cur = ""
        while _text_w(u, size) > width:   # 長すぎる文節
            k = max(1, next((i for i in range(len(u), 0, -1) if _text_w(u[:i], size) <= width), 1))
            lines.append(u[:k])
            u = u[k:]
        cur += u
    lines = lines + ([cur] if cur else [])
    try:
        import line_breaks as LB
        return LB.mend(t, lines, width, functools.partial(_text_w, size=size), f"flow:{size}")
    except ImportError:
        return lines


def _flow_layout(steps: list[dict], title: str) -> tuple[list[tuple], int, int] | None:
    """処理の流れの図の配置（箱ごとの ID・本文の行・補足の行・高さ、図の幅・高さ）。字体も Pillow も使わない。"""
    if len(steps) < 2:
        return None
    width = FLOW_BW - 2 * FLOW_PAD
    boxes = []
    for x in steps:
        sub = "　".join(v for v in (f"誰が: {s(x.get('who'))}" if s(x.get("who")) else "",
                                   f"データ: {'・'.join(s(d) for d in as_list(x.get('data')))}" if as_list(x.get("data")) else "") if v)
        main = _flow_wrap(x["step"], 12, width)
        subl = _flow_wrap(sub, 10, width) if sub else []
        h = FLOW_PAD * 2 + len(main) * 17 + len(subl) * 14
        boxes.append((x["id"], main, subl, max(h, 40)))
    top = 36 if title else 12   # 題はシートの見出しの行に出すときは描かない（二重にしない）
    H = top + sum(b[3] for b in boxes) + FLOW_GAP * (len(boxes) - 1) + 12
    return boxes, top, H


def flow_size(steps: list[dict], title: str, scale: float = 1.6) -> tuple[int, int] | None:
    """flow_png が描く画像の大きさ（px）。字体と Pillow が無くても同じ値（Excel のセルの並びをこれで決める）。"""
    lay = _flow_layout(steps, title)
    return None if lay is None else (int(FLOW_W * scale), int(lay[2] * scale))


def flow_png(steps: list[dict], title: str, scale: float = 1.6) -> bytes | None:
    """処理の流れの図（上から下へ手順の箱と矢印。箱の左に ID）。Pillow と日本語の字体が無ければ None（表と文は残る）。
    大きさは flow_size と同じ（折り返しは字体に依らない見積もりで決める）。"""
    lay = _flow_layout(steps, title)
    if lay is None:
        return None
    try:
        from PIL import Image, ImageDraw, ImageFont
    except ImportError:
        return None
    import io

    import doc_map
    import doc_style as ST
    ff = doc_map._font_file(str((ST.load().get("font") or {}).get("family_en") or "BIZ UDPGothic"))
    if ff is None:
        return None
    boxes, top, H = lay
    W, BW, X0, GAP, PAD = FLOW_W, FLOW_BW, FLOW_X0, FLOW_GAP, FLOW_PAD
    hexc = lambda n: "#" + ST.color(n)[-6:]   # noqa: E731
    f_main = ImageFont.truetype(ff[0], int(12 * scale), index=ff[1])
    f_sub = ImageFont.truetype(ff[0], int(10 * scale), index=ff[1])
    f_id = ImageFont.truetype(ff[0], int(12 * scale), index=ff[1])
    im = Image.new("RGB", (int(W * scale), int(H * scale)), "#ffffff")
    dr = ImageDraw.Draw(im)
    P = lambda x, y: (x * scale, y * scale)   # noqa: E731
    if title:
        dr.text(P(12, 10), title, font=f_main, fill=hexc("ink"))
    y = top
    for k, (bid, main, subl, h) in enumerate(boxes):
        dr.rounded_rectangle([P(X0, y), P(X0 + BW, y + h)], radius=int(6 * scale), fill=hexc("indigo_light"),
                             outline=hexc("indigo"), width=max(1, int(1.3 * scale)))
        dr.text(P(X0 - 10, y + h / 2), bid, font=f_id, fill=hexc("indigo"), anchor="rm")
        ty = y + PAD
        for ln in main:
            dr.text(P(X0 + PAD, ty), ln, font=f_main, fill=hexc("ink"))
            ty += 17
        for ln in subl:
            dr.text(P(X0 + PAD, ty), ln, font=f_sub, fill=hexc("gray"))
            ty += 14
        if k < len(boxes) - 1:
            cx, y1, y2 = X0 + BW / 2, y + h, y + h + GAP
            dr.line([P(cx, y1), P(cx, y2 - 6)], fill=hexc("gray"), width=max(1, int(1.4 * scale)))
            dr.polygon([P(cx - 5, y2 - 7), P(cx + 5, y2 - 7), P(cx, y2)], fill=hexc("gray"))
        y += h + GAP
    buf = io.BytesIO()
    im.save(buf, "PNG")
    return buf.getvalue()


def spec_extras(m, g: dict, sp: dict) -> list[tuple]:
    """機能仕様のシートで言葉の説明の下に置く図と表: [("figure", 見出し, png か None, (幅, 高さ)) | ("table", 見出し, [(項目, 内容)])]。
    表は 2 列（ID か名前 → 内容）。末尾はシートの名前。言葉の説明の処理の流れと同じ ID（F1…）で行と箱をつなぐ。"""
    out: list[tuple] = []
    steps = flow_steps(sp)
    if steps and wants(sp, "flow", len(steps) >= 3):
        fs = [dict(x, who=m.who(x.get("who"))) if s(x.get("who")) else x for x in steps]
        size = flow_size(fs, "")
        if size:   # 画像を作れない環境（字体が無い CI）でも見出しと行の並びは同じにする（render --check を合わせる）
            png = flow_png(fs, "")
            if png is None:
                import sys
                print(f"func_design: 業務「{g['name']}」の処理の流れの図を作れなかった（日本語の字体か Pillow が無い）。"
                      "この環境で作った Excel はコミットしない", file=sys.stderr)
            out.append(("figure", f"図 1　業務「{g['name']}」の処理の流れ（箱の F1… は機能仕様の処理の流れ・表 1 と同じ ID）", png, size, "図 1 処理の流れ"))
        if any(isinstance(x, dict) and len(x) > 2 for x in steps):
            rows = []
            for x in steps:
                det = [f"誰が: {m.who(x.get('who'))}" if s(x.get("who")) else "",
                       "画面・機能: " + "・".join(m.ref(i) for i in as_list(x.get("screen")) + as_list(x.get("fn"))) if as_list(x.get("screen")) + as_list(x.get("fn")) else "",
                       f"扱うデータ: {'・'.join(s(d) for d in as_list(x.get('data')))}" if as_list(x.get("data")) else ""]
                rows.append((x["id"], x["step"] + ("\n" + "\n".join(v for v in det if v) if any(det) else "")))
            out.append(("table", "表 1　処理の流れの手順ごとの担当・画面・データ", rows, "表 1 手順ごとの担当"))
    ents = m.entities_of(g)
    st_rows = []
    for en, _ops in ents:
        e = m.entity(en) or {}
        st = e.get("states") if isinstance(e.get("states"), dict) else {}
        tr = [t for t in st.get("transitions") or [] if isinstance(t, dict)]
        if tr:
            def why(t):   # 移るきっかけ（条件か、移す人。人は ID でなく名前）
                v = s(t.get("when")) or m.who(t.get("by"))
                return f"（{v}）" if v else ""
            st_rows.append((s(e.get("name")) or en, "\n".join(f"{s(t.get('from'))} → {s(t.get('to'))}{why(t)}" for t in tr)))
    if st_rows and wants(sp, "states", True):
        out.append(("table", "表 2　この業務で状態が移るデータ（元の状態 → 先の状態）", st_rows, "表 2 状態が移るデータ"))
    sc_rows = []
    for sid in g["screens"]:
        sc = next((x for x in m.items("screens") if s(x.get("id")) == sid), {})
        fns = [s(x) for x in as_list(sc.get("fn"))]
        uses = []
        for en, ops in ents:
            o = "".join(dict.fromkeys(c for f in fns for c in ops.get(f, "")))
            if o:
                uses.append(f"{en}（{'・'.join(OP_NAMES.get(c, c) for c in o)}）")
        sc_rows.append((m.name(sid), "機能: " + ("・".join(m.name(f) for f in fns) or "—") + "\nデータ: " + ("・".join(uses) or "—")))
    if sc_rows and wants(sp, "screens_data", True):
        out.append(("table", "表 3　画面と機能とデータのつながり", sc_rows, "表 3 画面と機能とデータ"))
    return out
