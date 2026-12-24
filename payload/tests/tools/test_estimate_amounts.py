"""客先に出す見積の金額は千円の単位で切り上げ、合計は切り上げた内訳の和にする（backlog 141・338）。

計算の関数ではなく、客先向けの出力（PJ 計画書の表・見積の内訳の図・スライド）の字を読んで確かめる。
141 は「対応」の記録でも、出力の経路が切り上げを呼んでいなかった。"""
import copy
import html as html_
import re

import pytest
import yaml

import diagrams as dg
import estimate

EST = {
    "method": {"day_rate": 62244, "status": "案"},
    "cost_basis": {"years": 5, "tax_rate": 0.1, "fx": {"usd_jpy": 150, "as_of": "2026-12-01"}},
    "assumptions": {"years": 5, "fx": {"usd_jpy": 150, "date": "2026-12-01"}},
    "items": [{"id": "ES-01", "wbs": "2.1", "effort_days": 290}, {"id": "ES-02", "wbs": "3.1", "effort_days": 7},
              {"id": "ES-03", "wbs": "3.2", "effort_days": 3}, {"id": "ES-04", "wbs": "9", "effort_days": 456}],
    "costs": [
        {"id": "CT-01", "item": "サーバ", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": 333, "quantity": 7,
         "amount": 2331, "basis": "試し"},
        {"id": "CT-02", "item": "診断", "category": "保守・運用", "env": "本番", "kind": "年額", "amount": 1500500, "basis": "試し"},
        {"id": "CT-03", "item": "初期の設定", "category": "保守・運用", "env": "本番", "kind": "初期", "amount": 2000001, "basis": "試し"},
        {"id": "CT-04", "item": "時間の課金", "category": "クラウド利用料", "env": "検証", "kind": "月額", "currency": "USD",
         "unit_price": 0.0416, "quantity": 730, "basis": "試し（USD）"},
    ],
}
PLAN = {"schedule": [{"wbs": "2", "task": "要件定義"}, {"wbs": "3", "task": "設計"}, {"wbs": "9", "task": "プロジェクト管理"}]}


def yen_values(text: str) -> list[int]:
    return [int(x.replace(",", "")) for x in re.findall(r"(\d[\d,]*) ?円", text)]


def man_values(text: str) -> list[int]:
    return [round(float(x.replace(",", "")) * 10000) for x in re.findall(r"(\d[\d,]*(?:\.\d+)?) ?万", text)]


def not_1000(values) -> list:
    return [v for v in values if v % 1000]


def _rows(parts) -> list[list[str]]:
    return next(p[2] for p in parts if p[0] == "table")


def _n(cell: str) -> int:
    return int(re.sub(r"[^\d]", "", cell))


def test_PJ_計画書の工程ごとの金額は千円で切り上げ_合計は行の和():
    parts = estimate.customer_parts("method", EST["method"], EST, PLAN)
    rows = _rows(parts)
    phases, total, tax, gross = rows[:-3], _n(rows[-3][1]), _n(rows[-2][1]), _n(rows[-1][1])
    assert [r[0] for r in phases] == ["要件定義", "設計", "プロジェクト管理"]
    assert not_1000([_n(r[1]) for r in phases] + [total]) == []
    assert _n(phases[0][1]) == 18051000                    # 290 人日 × 62,244 = 18,050,760 を千円で切り上げ
    assert total == sum(_n(r[1]) for r in phases)
    assert tax == total // 10 and gross == total + tax     # 消費税は切り上げた税抜の合計に掛ける（もう丸めない）
    lead = next(p[1] for p in parts if p[0] == "p")
    assert yen_values(lead) == [total]


def test_費用の表に出る金額は千円で切り上げる_単価は変えない():
    m = {c["id"]: c for c in estimate.mask_costs(EST["costs"])}
    assert [m[k]["amount"] for k in ("CT-01", "CT-02", "CT-03")] == [3000, 1501000, 2001000]
    assert m["CT-01"]["unit_price"] == 333 and "amount" not in m["CT-04"]   # 単価は原本のまま。USD の行は円にする所で切り上げる
    assert EST["costs"][0]["amount"] == 2331                                # 原本は変えない


def test_見積の内訳の図の金額は千円の倍数で_合計は内訳の和():
    data = {"estimate": copy.deepcopy(EST), "plan": PLAN}
    svg = dg.render_figure("estimate", data, doc_id="T")
    text = html_.unescape(re.sub(r"<[^>]+>", " ", svg))
    assert yen_values(text) and man_values(text)
    assert not_1000(yen_values(text)) == [] and not_1000(man_values(text)) == []
    total = sum(_n(r[1]) for r in _rows(estimate.customer_parts("method", EST["method"], EST, PLAN))[:-3])
    assert f"開発の金額の合計 {total:,} 円" in text                  # PJ 計画書の表と同じ数
    init, dev, run = (int(x.replace(",", "")) for x in re.search(
        r"初期費用: ([\d,]+) 円\s*開発: ([\d,]+) 円\s*ランニング[^:]*: ([\d,]+) 円", text).groups())
    assert dev == total and init == 2001000
    # 月額 3,000 + USD 0.0416 × 730 × 150 = 4,555.2 → 5,000。年額 1,501,000。5 年
    assert run == ((3000 + 5000) * 12 + 1501000) * 5
    assert int(re.search(r"5 年の総額[^:]*: ([\d,]+) 円", text).group(1).replace(",", "")) == init + dev + run


def test_スライドの金額は千円の倍数で_合計は内訳の和(tmp_path):
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    root = tmp_path / "case"
    for rel, data in {"project.yaml": {"project": {"name": "テストの案件"}},
                      "docs/01-requirements/04-plan/plan.yaml": PLAN,
                      "docs/01-requirements/04-plan/estimate.yaml": EST}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    res = rs.build(root, tmp_path / "out" / "p.pptx", rs.SLIDES_DIR / "p01.yaml", office_fit="off")
    titles, tables, labels = [], [], []
    for s in Presentation(str(res["path"])).slides:
        title = s.shapes.title.text if s.shapes.title is not None else ""
        if not re.search(r"見積|開発の金額|費用|TCO", title):
            continue
        titles.append(title)
        labels += [sh.text_frame.text for sh in s.shapes if sh.has_text_frame]
        tables += [[[c.text for c in r.cells] for r in sh.table.rows] for sh in s.shapes if sh.has_table]
    assert not_1000(yen_values(" ".join(titles))) == [] and man_values(" ".join(labels))
    assert not_1000(man_values(" ".join(labels))) == []
    # 万円の字は端数を丸めず、表の円の数と同じ値（28,384,000 円を 2,838 万円にしない）
    in_tables = {_n(c) for t in tables for r in t[1:] for c in r if re.fullmatch(r"[\d,]+", c)}
    assert sorted(set(man_values(" ".join(labels + titles))) - in_tables - {0}) == []
    money = next(t for t in tables if t[0][:2] == ["工程", "金額（円・税抜）"])
    phases = [_n(r[1]) for r in money[1:-3]]
    total = _n(money[-3][1])
    assert not_1000(phases) == [] and total == sum(phases) == 18051000 + 623000 + 28384000
    tco = next(t for t in tables if t[0][0] == "区分（円・税抜）")
    cells = [_n(c) for r in tco[1:] for c in r[1:] if re.search(r"\d", c)]
    assert not_1000(cells) == []
    body, grand = tco[1:-1], tco[-1]
    for k in range(1, len(grand)):
        assert _n(grand[k]) == sum(_n(r[k]) for r in body if re.search(r"\d", r[k]))
    cost = next(t for t in tables if "月額（円）" in t[0])
    for k in (cost[0].index("月額（円）"), cost[0].index("年額（円）")):
        vals = [_n(r[k]) for r in cost[1:] if re.search(r"\d", r[k]) and not r[0].startswith("消費税") and not r[0].startswith("合計（税込）")]
        assert not_1000(vals) == []
        items = [_n(r[k]) for r in cost[1:] if not re.match(r"小計|合計|消費税", r[0]) and re.search(r"\d", r[k])]
        assert _n(next(r for r in cost if r[0].startswith("合計（税抜"))[k]) == sum(items)
