"""mig_books — 現行の引き継ぎの文書（現行資産一覧など）の章の表。design_books の view_rows から呼ぶ（view は legacy_ で始まる）。

現行仕様書（DOC-R05）は 1 冊の Excel に業務ルールを業務ごとのシートで持つ。業務ルールの行が多い案件（目安は
templates/standards/tailoring-defaults.yaml の legacy_spec_split）は、業務ごとに 1 ファイルに分ける。
"""
from __future__ import annotations

import types

import legacy
import tailor

REQ_STEMS = ("legacy-assets", "legacy-spec", "legacy-coverage")   # design_books の Model が読む要件の側の原本
VIEW_SOURCES = {
    **{v: (("req:legacy-assets",), ()) for v in ("legacy_assets", "legacy_survey", "legacy_data")},
    **{v: (("req:legacy-assets", "req:legacy-spec"), ()) for v in ("legacy_businesses", "legacy_rules", "legacy_dictionary", "legacy_behaviors", "legacy_inquiries")},
    "legacy_uncovered": (("req:legacy-assets", "req:legacy-spec", "req:legacy-coverage"), ()),
}
s = legacy.s
SPLIT = {"max_rules": 200}   # 業務ルールの行がこれを超えたら、業務ごとのファイルに分ける
COMMON = "共通"   # 分けるときに、どの業務とも言えない行を入れる業務
SPEC_VIEWS = ("legacy_businesses", "legacy_rules", "legacy_dictionary", "legacy_behaviors", "legacy_uncovered", "legacy_inquiries")


def _join(v) -> str:
    return "\n".join(s(x) for x in v) if isinstance(v, list) else s(v)


def _marks(x: dict) -> str:
    return "\n".join(t for t, on in (("一式に無い（足りない）", x.get("missing")), ("どこからも呼ばれない", x.get("unused"))) if on)


def _note(x: dict) -> str:
    reason = f"移さない理由: {legacy.reason_label(x)}" if legacy.reason_label(x) else ""
    return "\n".join(t for t in (reason, s(x.get("note")), s(x.get("auto_note"))) if t)


def _asset_names(m) -> dict[str, str]:
    return {s(x.get("id")): s(x.get("name")) for x in legacy.rows(m.y.get("req:legacy-assets") or {})}


def _evidence(m, row: dict) -> tuple[str, str]:
    """(根拠: 資産の名前と行の範囲, 資産の ID)。"""
    names = _asset_names(m)
    ev = legacy.evidences(row)
    return ("\n".join(f"{names.get(s(e.get('asset')), s(e.get('asset')))} {s(e.get('lines'))} 行".strip() for e in ev),
            "\n".join(dict.fromkeys(s(e.get("asset")) for e in ev)))


def _sure(x: dict) -> str:
    if s(x.get("confidence")) == "根拠なし":
        return f"根拠なし → {s(x.get('inquiry')) or '問合せの番号が無い'}"
    return "根拠あり"


def _review(x: dict) -> str:
    r = x.get("review") if isinstance(x.get("review"), dict) else {}
    who = " ".join(t for t in (s(r.get("by")), s(r.get("date"))) if t)
    result = s(r.get("result")) or "未確認"
    return f"{result}（{who}）" if who else result


RULE_COLS = [("業務", 14, "text"), ("機能", 16, "text"), ("ルール", 46, "text"), ("条件", 24, "text"), ("根拠", 20, "text"),
             ("確かさ", 18, "text"), ("読み合わせ", 18, "text"), ("資産の ID", 9, "short"), ("ID", 8, "id")]


def _by_business(spec: dict) -> dict[str, list[dict]]:
    """業務 → 行。業務の順は原本に初めて出た順。"""
    by: dict[str, list[dict]] = {}
    for x in legacy.rows(spec):
        by.setdefault(s(x.get("business")) or "—", []).append(x)
    return by


def _rules(m, spec: dict) -> list[list]:
    out = []
    for x in [x for xs in _by_business(spec).values() for x in xs]:
        basis, asset = _evidence(m, x)
        out.append([s(x.get("business")) or "—", s(x.get("function")), s(x.get("statement")), s(x.get("condition")), basis or "—",
                    _sure(x), _review(x), asset or "—", s(x.get("id"))])
    return out


def _asset_business(m) -> dict[str, str]:
    """資産の ID → 業務の名前（分からない資産は共通）。"""
    out = {}
    for x in legacy.rows(m.y.get("req:legacy-assets") or {}):
        biz = s(x.get("business"))
        out[s(x.get("id"))] = biz if biz and biz != "unknown" else COMMON
    return out


def _businesses_of(row: dict, assets: dict[str, str]) -> list[str]:
    """その行が入る業務。行に書いた業務が勝ち、無ければ根拠の資産の業務。"""
    if s(row.get("business")):
        return [s(row.get("business"))]
    got = dict.fromkeys(assets.get(s(e.get("asset")), COMMON) for e in legacy.evidences(row))
    return list(got) or [COMMON]


def split_businesses(m) -> list[dict]:
    """業務ごとのファイルに分けるときの業務 [{id, name}]。分けない（行が目安以下）なら空。"""
    spec = m.y.get("req:legacy-spec") or {}
    over = tailor.table(m.root).get("legacy_spec_split") if m.root else None
    if len(legacy.rows(spec)) <= {**SPLIT, **(over or {})}["max_rules"]:
        return []
    assets = _asset_business(m)
    names = dict.fromkeys(s(x.get("business")) or COMMON for x in legacy.rows(spec))
    for key in ("dictionary", "behaviors"):
        names.update(dict.fromkeys(b for x in legacy.rows(spec, key) for b in _businesses_of(x, assets)))
    names.update(dict.fromkeys(assets.get(s(x.get("asset")), COMMON) for x in legacy.rows(spec, "not_restored")))
    names.update(dict.fromkeys(assets.get(x["asset"], COMMON) for x in legacy.left_out(m.y.get("req:legacy-assets") or {}, spec)))
    return [{"id": n, "name": n} for n in sorted(names, key=lambda n: n == COMMON)]   # 共通は最後


def business_parts(m, d: dict, business: str):
    """業務ごとのファイルの章: (章, 列, 行, 注記) の並び。その業務の行が無い章は出さない。"""
    spec, assets = m.y.get("req:legacy-spec") or {}, _asset_business(m)
    sub = {k: [x for x in legacy.rows(spec, k) if business in _businesses_of(x, assets)] for k in ("dictionary", "behaviors")}
    sub["items"] = [x for x in legacy.rows(spec) if (s(x.get("business")) or COMMON) == business]
    mine = lambda x: assets.get(s(x.get("asset")), COMMON) == business
    sub["not_restored"] = [x for x in legacy.rows(spec, "not_restored") if mine(x)]
    y = dict(m.y)
    if y.get("req:legacy-coverage"):
        y["req:legacy-coverage"] = {"items": [x for x in legacy.rows(y["req:legacy-coverage"]) if mine(x)]}
    view_model = types.SimpleNamespace(y=y, only=mine)
    for p in d.get("parts") or []:
        view = str(p.get("view") or "")
        if view in SPEC_VIEWS and view != "legacy_businesses":
            cols, rows, note = _spec_rows(view_model, view, sub)
            if rows:
                yield p, cols, rows, note


def _spec_rows(m, view: str, spec: dict) -> tuple[list[tuple[str, float, str]], list[list], str]:
    if view == "legacy_rules":
        return RULE_COLS, _rules(m, spec), ""
    if view == "legacy_businesses":
        cols = [("業務", 20, "text"), ("ルールの数", 10, "short"), ("確認済", 8, "short"), ("根拠なし", 8, "short"), ("根拠に引いた資産", 40, "text")]
        by = _by_business(spec)
        names = _asset_names(m)
        out = []
        for biz, xs in by.items():
            used = dict.fromkeys(names.get(s(e.get("asset")), s(e.get("asset"))) for x in xs for e in legacy.evidences(x))
            out.append([biz, str(len(xs)), str(sum(1 for x in xs if _review(x).startswith("確認済"))),
                        str(sum(1 for x in xs if s(x.get("confidence")) == "根拠なし")), "・".join(used) or "—"])
        split = split_businesses(m) if hasattr(m, "item_file") else []
        if split:   # 業務ごとのファイルへのリンク。業務ルールの無い業務（辞書だけ・復元しない資産だけ）も行にする
            from design_books import Link
            out += [[g["name"], "0", "0", "0", "—"] for g in split if g["name"] not in {r[0] for r in out}]
            cols = cols + [("業務ごとのファイル", 30, "link")]
            for r in out:
                rel = m.item_file("legacy_businesses", COMMON if r[0] == "—" else r[0])
                r.append(Link(rel.rsplit("/", 1)[-1], rel) if rel else "—")
        return cols, out, ""
    if view == "legacy_dictionary":
        cols = [("項目", 20, "text"), ("型", 10, "text"), ("桁", 6, "short"), ("意味", 36, "text"), ("使う資産", 20, "text"), ("根拠", 22, "text"),
                ("資産の ID", 9, "short")]
        names = _asset_names(m)
        out = []
        for x in legacy.rows(spec, "dictionary"):
            basis, asset = _evidence(m, x)
            used = [names.get(s(a), s(a)) for a in x.get("assets") or []]
            out.append([s(x.get("item")), s(x.get("type")), s(x.get("length")), s(x.get("meaning")), "・".join(used), basis or "—", asset or "—"])
        return cols, out, ""
    if view == "legacy_behaviors":
        cols = [("種類", 10, "text"), ("名前", 20, "text"), ("現行の振る舞い", 56, "text"), ("根拠", 22, "text"), ("確かさ", 18, "text"), ("資産の ID", 9, "short")]
        out = []
        for x in legacy.rows(spec, "behaviors"):
            basis, asset = _evidence(m, x)
            out.append([s(x.get("kind")), s(x.get("name")), s(x.get("behavior")), basis or "—", _sure(x), asset or "—"])
        return cols, out, ""
    if view == "legacy_uncovered":
        cols = [("資産", 18, "text"), ("覆っていない行の率", 12, "short"), ("覆っていない行 / 対象の行", 16, "short"), ("復元しない理由", 46, "text"), ("資産の ID", 9, "short")]
        names = _asset_names(m)
        reasons = {s(x.get("asset")): legacy.reason_label(x) for x in legacy.rows(spec, "not_restored")}
        out = []
        for x in legacy.rows(m.y.get("req:legacy-coverage") or {}):
            rate = x.get("uncovered_rate")
            n = f"{int(x.get('total') or 0) - int(x.get('covered') or 0)} / {x.get('total')}"
            n = "一式にファイルが無い" if x.get("missing_file") else "読めないので数えていない" if x.get("unreadable") else n
            out.append([s(x.get("name")), "—" if rate is None else f"{rate}%", n, reasons.pop(s(x.get("asset")), ""), s(x.get("asset"))])
        left = legacy.left_out(m.y.get("req:legacy-assets") or {}, spec)
        only = getattr(m, "only", None)   # 業務ごとのファイルでは、その業務の資産だけ
        if only is not None:
            left = [x for x in left if only(x)]
        for x in left:
            if x["how"] == "移さない":   # 現行資産一覧で移さないと決めた資産（not_restored に行が無くても出す）
                reasons[x["asset"]] = f"移さない: {legacy.reason_label(x)}"
        for aid, reason in reasons.items():   # 率の表に無い資産
            out.append([names.get(aid, aid), "—", "—", reason or "理由が無い", aid])
        notes = [] if m.y.get("req:legacy-coverage") else ["率はまだ数えていない（tools/legacy_scan.py --coverage --write）。"]
        if left:
            notes.append(f"率の分母から外した資産は {len(left)} 件（{legacy.by_reason(left)}）。")
        return cols, out, "".join(notes)
    if view == "legacy_inquiries":
        cols = [("業務", 14, "text"), ("確かめること", 60, "text"), ("問合せ", 12, "short"), ("ID", 8, "short")]
        return cols, [[s(x.get("business")) or "—", s(x.get("statement")), s(x.get("inquiry")) or "—", s(x.get("id"))]
                      for x in legacy.rows(spec) if s(x.get("confidence")) == "根拠なし"], ""
    return [], [], ""


def rule_sheets(bk, m, part: dict, rel: str) -> bool:
    """業務ルールの章は、業務ごとに 1 シートにする。行が無ければ False（呼ぶ側が空の表を出す）。"""
    rows = _rules(m, m.y.get("req:legacy-spec") or {})
    for biz in dict.fromkeys(r[0] for r in rows):
        bk.table(f"{part['name']}（{biz}）", str(part.get("lead") or ""), RULE_COLS, [r for r in rows if r[0] == biz], base=rel)
    return bool(rows)


def view_rows(m, view: str) -> tuple[list[tuple[str, float, str]], list[list], str]:
    """(列 [(見出し, Excel の幅, 種類)], 行, 表の後ろの注記)。"""
    if view in SPEC_VIEWS:
        return _spec_rows(m, view, m.y.get("req:legacy-spec") or {})
    doc = m.y.get("req:legacy-assets") or {}
    if view == "legacy_assets":
        cols = [("資産の名前", 18, "text"), ("種類", 10, "text"), ("業務", 14, "text"), ("行数", 7, "short"), ("呼ぶ先", 20, "text"),
                ("呼ばれる元", 20, "text"), ("使っていない印・足りない印", 16, "text"), ("移す／移さない", 10, "short"), ("備考", 30, "text"), ("ID", 8, "id")]
        out = [[s(x.get("name")), s(x.get("type")), s(x.get("business")) or "—", "—" if x.get("missing") else s(x.get("lines")),
                _join(x.get("calls")), _join(x.get("called_by")), _marks(x), s(x.get("decision")) or "未定", _note(x), s(x.get("id"))]
               for x in legacy.rows(doc)]
        miss = sum(1 for x in legacy.rows(doc) if x.get("missing"))
        note = f"足りない資産が {miss} 件ある。渡してもらうか、移さないと決める。" if miss else ""
        return cols, out, note
    if view == "legacy_survey":
        cols = [("項目", 18, "text"), ("内容", 60, "text"), ("根拠", 26, "text"), ("聞いた相手", 16, "text")]
        return cols, [[s(x.get("item")), s(x.get("content")), _join(x.get("basis")), s(x.get("asked"))] for x in legacy.rows(doc, "survey")], ""
    if view == "legacy_data":
        cols = [("ファイル・表", 20, "text"), ("種類", 10, "text"), ("レイアウト", 36, "text"), ("件数", 10, "short"), ("文字コード", 12, "text"),
                ("保持の期間", 14, "text"), ("根拠", 26, "text")]
        return cols, [[s(x.get("name")), s(x.get("kind")), _join(x.get("layout")), s(x.get("count")) or "—", s(x.get("encoding")) or "—",
                       s(x.get("retention")) or "—", _join(x.get("basis"))] for x in legacy.rows(doc, "data")], ""
    return [], [], ""
