"""mig_books — 現行の引き継ぎの文書（現行資産一覧など）の章の表。design_books の view_rows から呼ぶ（view は legacy_ で始まる）。"""
from __future__ import annotations

import legacy

REQ_STEMS = ("legacy-assets", "legacy-spec", "legacy-coverage")   # design_books の Model が読む要件の側の原本
VIEW_SOURCES = {
    **{v: (("req:legacy-assets",), ()) for v in ("legacy_assets", "legacy_survey", "legacy_data")},
    **{v: (("req:legacy-assets", "req:legacy-spec"), ()) for v in ("legacy_businesses", "legacy_rules", "legacy_dictionary", "legacy_behaviors", "legacy_inquiries")},
    "legacy_uncovered": (("req:legacy-assets", "req:legacy-spec", "req:legacy-coverage"), ()),
}
s = legacy.s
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
        for aid, reason in reasons.items():   # 分母から外した資産（率の表に無いもの）
            out.append([names.get(aid, aid), "—", "—", reason or "理由が無い", aid])
        note = "" if m.y.get("req:legacy-coverage") else "率はまだ数えていない（tools/legacy_scan.py --coverage --write）。"
        return cols, out, note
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
