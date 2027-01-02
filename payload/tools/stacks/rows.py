"""rows — 赤の確かめの行（{test, kind, reason}）の分けの名前と、許し・数え方・表。red_check と、部品の赤の確かめ（red）が使う。

案件が red_check を直していて同期が前の物を残しても、部品の側が動くように、新しいファイルに置く。標準の部品だけで書く（許しの読み取りを除く）。"""
from __future__ import annotations

import pathlib

MISSING, BROKEN, UNSURE, GREEN, ALLOWED = "未実装", "テストの誤り", "未確認", "通る", "許した"


def read_allow(path: pathlib.Path) -> list[dict]:
    import source_yaml as yaml
    doc = yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    return [x for x in (doc.get("red_allow") if isinstance(doc, dict) else None) or [] if isinstance(x, dict) and str(x.get("reason") or "").strip()]


def allow(rows: list[dict], given: list[dict] | None) -> list[str]:
    """理由を書いた「通る」「未確認」の行を「許した」に替え、使わなかった許しの名前を返す。"""
    used = set()
    for row in rows:
        if row["kind"] not in (GREEN, UNSURE):
            continue
        for a in given or []:
            name = str(a.get("test") or "")
            if row["test"] == name or row["test"].startswith(name + "["):
                row.update(kind=ALLOWED, reason=f"許した理由: {a['reason']}")
                used.add(name)
                break
    return sorted({str(a.get("test")) for a in given or []} - used)


def count(rows: list[dict], unused: list[str] = ()) -> dict:
    counts = {k: sum(r["kind"] == k for r in rows) for k in (MISSING, BROKEN, UNSURE, GREEN, ALLOWED)}
    return {"ok": bool(rows) and not (counts[BROKEN] or counts[UNSURE] or counts[GREEN]), "counts": counts, "rows": rows, "unused_allow": list(unused)}


def to_markdown(res: dict) -> str:
    c, order = res["counts"], {BROKEN: 0, UNSURE: 1, GREEN: 2, ALLOWED: 3, MISSING: 4}
    cell = lambda s: s.replace("|", "\\|").replace("\n", " ")  # noqa: E731
    lines = [f"## 赤の確かめ: {'確かめた' if res['ok'] else '確定しない'}", "",
             f"対象 {len(res['rows'])} 件: 未実装 {c[MISSING]}・テストの誤り {c[BROKEN]}・未確認 {c[UNSURE]}・通る {c[GREEN]}（ほかに理由を書いて許した {c[ALLOWED]}）", ""]
    if not res["rows"]:
        return "\n".join(lines + ["テストが 1 本も無い。"])
    lines += ["| 分け | テスト | 理由 |", "|---|---|---|"]
    lines += [f"| {r['kind']} | {cell(r['test'])} | {cell(r['reason'])} |" for r in sorted(res["rows"], key=lambda r: (order[r["kind"]], r["test"]))]
    if res["unused_allow"]:
        lines += ["", "使わなかった許し: " + ", ".join(res["unused_allow"])]
    return "\n".join(lines)
