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
    assert yen_values(text) and man_values(text) == [] and "万" not in text      # 表示は円にそろえる
    assert not_1000(yen_values(text)) == []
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
    words = re.sub(r"1 USD = [\d,.]+ 円", "", " ".join(titles + labels))   # 為替の前提は金額ではない
    assert "万" not in words + " ".join(c for t in tables for r in t for c in r)      # 表示は円にそろえる
    # 題と図の札の円の数は、表にある数と同じ（値を落とさない）
    in_tables = {_n(c) for t in tables for r in t[1:] for c in r if re.fullmatch(r"[\d,]+", c)}
    assert yen_values(words) and sorted(set(yen_values(words)) - in_tables) == []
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


# ---------------------------------------------------------------- 社内用の見積内訳（P90）と画面の表: 同じ丸め、人日の隣に人月
INTERNAL = {
    **EST,
    "rates": {"unit": "人月", "days_per_month": 20, "roles": [{"role": "SE", "rate": 1234567}, {"role": "PM", "rate": 1600000}]},
    "work_days": {"types": [{"key": "設計-画面", "phase": "設計", "size": "画面", "role": "SE", "per_unit": 3},
                            {"key": "基盤", "phase": "設計", "size": "式", "roles": {"SE": 0.6, "PM": 0.4}, "per_unit": 7},
                            {"key": "管理", "phase": "プロジェクト管理", "ratio": 0.1, "roles": {"PM": 1}}]},
    "scope_basis": {"sizes": [{"unit": "画面", "count": 3}]},
    "items": [{"id": "ES-01", "wbs": "2.1", "effort_days": 10}, {"id": "ES-02", "wbs": "2.2", "effort_days": 3},
              {"id": "ES-03", "wbs": "2.3", "effort_days": 7}, {"id": "ES-04", "wbs": "3.1", "effort_days": 11},
              {"id": "ES-05", "wbs": "9", "effort_days": 456}],
    "reserves": [{"name": "予備費", "kind": "予備費", "ratio": 0.05}, {"name": "手戻り", "kind": "リスク", "ratio": 0.033}],
}


def _day_col(h: str) -> bool:
    """工数の人日の列（1 単位あたりの標準と 1 人日の単価は数えない）。"""
    return ("人日" in h or "日数" in h) and "人月" not in h and not re.search(r"単位あたり|1 人日|出どころ", h)


def unpaired(header: list[str]) -> list[str]:
    """人日の列のうち、すぐ右に人月の列が無いもの。"""
    return [h for i, h in enumerate(header) if _day_col(h) and "人月" not in (header[i + 1] if i + 1 < len(header) else "")]


def _check_mm(header, rows):
    assert unpaired(header) == [], header
    for i, h in enumerate(header):
        if _day_col(h) and "差" not in h:
            for r in rows:
                if re.fullmatch(r"[\d,.]+", r[i]):
                    assert float(r[i + 1].replace(",", "")) == round(float(r[i].replace(",", "")) / 20 + 1e-9, 2), (header, r)


def test_社内用の見積内訳も千円で切り上げ_内訳の和が合い_人日の隣に換算人月がある(tmp_path):
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    root = tmp_path / "case"
    for rel, data in {"project.yaml": {"project": {"name": "テストの案件"}},
                      "docs/01-requirements/04-plan/plan.yaml": PLAN,
                      "docs/01-requirements/04-plan/estimate.yaml": INTERNAL}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    res = rs.build(root, tmp_path / "out" / "p90.pptx", rs.SLIDES_DIR / "p90.yaml", office_fit="off")
    prs = Presentation(str(res["path"]))
    titles = [s.shapes.title.text for s in prs.slides if s.shapes.title is not None]
    tables = [[[c.text for c in r.cells] for r in sh.table.rows] for s in prs.slides for sh in s.shapes if sh.has_table]
    for t in tables:
        _check_mm(t[0], t[1:])
        for i, h in enumerate(t[0]):
            if re.search(r"金額|計画値（円|算出（円|差（円", h):
                assert not_1000([_n(r[i]) for r in t[1:] if re.search(r"\d", r[i])]) == [], (h, t)
    for title in titles:
        assert not_1000(yen_values(title)) == [], title
        if "人日" in title:
            assert "人月" in title, title

    def table(*head):
        return [t for t in tables if all(h in " ".join(t[0]) for h in head)]

    def col(rows, name):
        i = next(k for k, h in enumerate(rows[0]) if h.startswith(name))
        return [_n(r[i]) for r in rows[1:] if re.search(r"\d", r[i])]

    by_phase = table("工程", "構成比")[0]
    by_role = table("役割", "1 人日あたり", "金額")[0]
    assert col(by_phase, "金額")[-1] == sum(col(by_phase, "金額")[:-1]) == col(by_role, "金額")[-1] == sum(col(by_role, "金額")[:-1])
    gap = table("計画値（円）")[0]
    assert col(gap, "計画値（円）")[-1] == sum(col(gap, "計画値（円）")[:-1])
    items = [r for t in table("ID", "WBS", "金額") for r in t[1:]]
    head = table("ID", "WBS", "金額")[0][0]
    assert sum(_n(r[head.index("金額（円）")]) for r in items) == col(gap, "計画値（円）")[-1]


def test_画面の表も人日の隣に換算人月があり_契約の人月と見出しで分ける():
    res = estimate.calc(INTERNAL)
    persons = estimate.by_person(INTERNAL, {"wbs": {"items": [{"phase": "3", "person": "SE1", "effort": 12}]}})
    text = "\n".join([estimate.show_calc(res), estimate.show_by_person(persons),
                      estimate.show_diff({**INTERNAL, "calculated": estimate.snapshot(res, "2026-12-01")}, res)])
    lines = text.splitlines()
    heads = [[c.strip() for c in l.strip("|").split("|")] for i, l in enumerate(lines)
             if l.startswith("|") and i + 1 < len(lines) and lines[i + 1].startswith("|---")]
    assert heads and [h for h in heads if unpaired(h)] == []
    assert "契約の人月（人ごとに 0.5 で切り上げ）" in text and "換算人月（人日÷20）" in text
    assert all("人月" in l for l in lines if l.startswith(("合計:", "人ごとの合計", "うち ", "参考（")))
    parts = estimate.section_parts("calculated", estimate.snapshot(res, "2026-12-01"), INTERNAL)
    for p in parts:
        if p[0] == "table":
            assert unpaired(p[1]) == []
        elif p[0] == "p" and "人日" in p[1]:
            assert "人月" in p[1]


def test_金額の基準は_1_か所で選び_客先向けの出力がそろって切り替わる(monkeypatch):
    rows = [{"no": "2", "name": "要件定義", "days": 1.0, "tbd": 0, "amount": 7000},
            {"no": "3", "name": "設計", "days": 1.0, "tbd": 0, "amount": 5000}]
    assert estimate.AMOUNT_BASIS in estimate.AMOUNT_BASES
    monkeypatch.setitem(estimate.AMOUNT_BASES, estimate.AMOUNT_BASIS, lambda est, plan: copy.deepcopy(rows))
    html_text = estimate.parts_html(estimate.customer_parts("method", EST["method"], EST, PLAN), html_.escape)
    svg = dg.render_figure("estimate", {"estimate": copy.deepcopy(EST), "plan": PLAN}, doc_id="T")
    assert "12,000 円" in html_text and "開発の金額の合計 12,000 円" in svg
    assert estimate.internal_model(EST, PLAN)["plan_amount"] == 12000


def test_1_人月の日数を変えると_見出しと換算の両方が変わる(tmp_path):
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    est = copy.deepcopy(INTERNAL)
    est["rates"]["days_per_month"] = 18
    res = estimate.calc(est)
    persons = estimate.by_person(est, {"wbs": {"items": [{"phase": "3", "person": "SE1", "effort": 12}]}})
    text = "\n".join([estimate.show_calc(res), estimate.show_by_person(persons),
                      estimate.show_diff({**est, "calculated": estimate.snapshot(res, "2026-12-01")}, res)])
    assert "人日÷18" in text and "人日÷20" not in text
    assert f"{res['days']:g} 人日（換算 {res['days'] / 18:.2f} 人月）" in text and "12 | 0.67" in text
    calculated = next(p for p in estimate.section_parts("calculated", estimate.snapshot(res, "2026-12-01"), est) if p[0] == "table")
    assert "換算人月（人日÷18）" in calculated[1]
    assert all(r[2] == f"{float(r[1]) / 18:.2f}" for r in calculated[2])

    root = tmp_path / "case"
    for rel, data in {"project.yaml": {"project": {"name": "テストの案件"}},
                      "docs/01-requirements/04-plan/plan.yaml": PLAN,
                      "docs/01-requirements/04-plan/estimate.yaml": est}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    built = rs.build(root, tmp_path / "out" / "p90.pptx", rs.SLIDES_DIR / "p90.yaml", office_fit="off")
    tables = [[[c.text.replace("\x0b", "") for c in r.cells] for r in sh.table.rows]
              for s in Presentation(str(built["path"])).slides for sh in s.shapes if sh.has_table]
    heads = [h for t in tables for h in t[0] if "換算人月" in h]
    assert heads and all("人日÷18" in h for h in heads)
    for t in tables:
        for i, h in enumerate(t[0]):
            if "換算人月" in h:
                for r in t[1:]:
                    if re.fullmatch(r"[\d,.]+", r[i - 1]):
                        assert float(r[i]) == round(float(r[i - 1].replace(",", "")) / 18 + 1e-9, 2), (t[0], r)
