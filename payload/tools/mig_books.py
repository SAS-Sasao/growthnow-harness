"""mig_books — 現行の引き継ぎの文書（現行資産一覧など）の章の表。design_books の view_rows から呼ぶ（view は legacy_ で始まる）。"""
from __future__ import annotations

import legacy

REQ_STEMS = ("legacy-assets", "legacy-spec")   # design_books の Model が読む要件の側の原本
VIEW_SOURCES = {v: ((f"req:{stem}",), ()) for stem, views in
                (("legacy-assets", ("legacy_assets", "legacy_survey", "legacy_data")),) for v in views}
s = legacy.s


def _join(v) -> str:
    return "\n".join(s(x) for x in v) if isinstance(v, list) else s(v)


def _marks(x: dict) -> str:
    return "\n".join(t for t, on in (("一式に無い（足りない）", x.get("missing")), ("どこからも呼ばれない", x.get("unused"))) if on)


def _note(x: dict) -> str:
    reason = f"移さない理由: {s(x.get('reason'))}" if s(x.get("reason")) else ""
    return "\n".join(t for t in (reason, s(x.get("note")), s(x.get("auto_note"))) if t)


def view_rows(m, view: str) -> tuple[list[tuple[str, float, str]], list[list], str]:
    """(列 [(見出し, Excel の幅, 種類)], 行, 表の後ろの注記)。"""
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
