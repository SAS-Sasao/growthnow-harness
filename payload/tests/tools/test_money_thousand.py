"""費用の金額は千円で書く（553）。

決まり（了承した見本）: 千円未満は切り捨て、消費税と税込の正確な円は注に残す。文・題・図は「9,808（千円）」、表は列名か右上に「千円」を
1 回書き升は数だけ。税込の行が入る表の列名は「金額（千円）」。1 人日の単価・単金と客先の業務の金額は円のまま。費用の表の「単価」の列は、
その表の単価が全部 1,000 円の倍数なら千円、1 つでも端数があれば列の全部を円のまま（1 つの列に 2 つの単位を混ぜない）。
計算（千円の切り上げ）は変えない。
"""
import ast
import copy
import html as html_
import pathlib
import re

import pytest
import yaml

import change_log as CL
import diagrams as dg
import estimate
import kickoff
import render as R

TOOLS = pathlib.Path(estimate.__file__).resolve().parent

PLAN = {"schedule": [{"wbs": "2", "task": "要件定義"}, {"wbs": "3", "task": "設計"}, {"wbs": "9", "task": "プロジェクト管理"}]}
# 要件定義 18,051,000・設計 623,000・PJ 管理 28,384,000 = 税抜 47,058,000。消費税 4,705,800・税込 51,763,800 は千円で割り切れない
EST = {
    "method": {"day_rate": 62244, "status": "案"},
    "cost_basis": {"years": 5, "tax_rate": 0.1, "currency": "円（税抜）"},
    "assumptions": {"years": 5},
    "rates": {"unit": "人月", "days_per_month": 20, "roles": [{"role": "SE", "rate": 1234567}, {"role": "PM", "rate": 1600000}]},
    "work_days": {"types": [{"key": "設計-画面", "phase": "設計", "size": "画面", "role": "SE", "per_unit": 3},
                            {"key": "管理", "phase": "プロジェクト管理", "ratio": 0.1, "roles": {"PM": 1}}]},
    "scope_basis": {"sizes": [{"unit": "画面", "count": 3}]},
    "items": [{"id": "ES-01", "wbs": "2.1", "effort_days": 290}, {"id": "ES-02", "wbs": "3.1", "effort_days": 7},
              {"id": "ES-03", "wbs": "3.2", "effort_days": 3}, {"id": "ES-04", "wbs": "9", "effort_days": 456}],
    "reserves": [{"name": "予備費", "kind": "予備費", "ratio": 0.05}],
    "pricing": {"margin_rate": 0.2, "cost_ratio": 0.7123},
    "costs": [
        {"id": "CT-01", "item": "サーバ", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": 90000, "quantity": 2,
         "amount": 180000, "unit": "台", "basis": "試し"},
        {"id": "CT-02", "item": "初期の設定", "category": "保守・運用", "env": "本番", "kind": "初期", "amount": 2001000, "basis": "試し"},
    ],
}
CUSTOMER_TOTAL, TAX, GROSS = 47058000, 4705800, 51763800
TAX_NOTE = f"千円未満は切り捨て。税込の正確な額は {GROSS:,} 円（消費税 {TAX:,} 円）"
# 円のまま出してよい値（単価・単金・1 人日の単価）
UNIT_PRICES = {90000, 1234567, 1600000, 62244, 61728, 80000}


def yen_amounts(text: str) -> list[str]:
    """円で書いた金額。正確な額を残す注と、単価・単金の値は除く。"""
    text = re.sub(r"税込の正確な額は [\d,]+ 円（消費税 [\d,]+ 円）|正確な額は[^。\n]*", "", text)
    return [m[0] for m in re.finditer(r"(?<![\d,.])(\d[\d,]*(?:\.\d+)?) ?(?:万|百万|億)?円", text)
            if int(float(m[1].replace(",", ""))) not in UNIT_PRICES]


def big_yen(text: str) -> list[str]:
    """単位の無い、円のままの大きい数（千円にした表に円の数が残っていないか）。"""
    text = re.sub(r"税込の正確な額は [\d,]+ 円（消費税 [\d,]+ 円）|正確な額は[^。\n]*", "", text)
    known = {CUSTOMER_TOTAL, TAX, GROSS, 18051000, 623000, 28384000, 2001000, 180000, 2160000}
    return [m[0] for m in re.finditer(r"(?<![\d,.])\d[\d,]*", text) if int(m[0].replace(",", "")) in known and m[0] not in ("623,000",)]


def plain(markup: str) -> str:
    return html_.unescape(re.sub(r"<[^>]+>", " ", markup))


# ---------------------------------------------------------------- 数と注の決まり
def test_千円の数は_千円未満を切り捨てる():
    assert [estimate.sen(v) for v in (157233000, 15723300.000000002, 172956999, 999, -1500, 0, None)] == \
        ["157,233", "15,723", "172,956", "0", "-1", "0", "—"]


def test_消費税と税込が割り切れないときは_正確な円を注に残す():
    assert estimate.tax_note(15723300, 172956300) == "千円未満は切り捨て。税込の正確な額は 172,956,300 円（消費税 15,723,300 円）"
    assert estimate.tax_note(15723000, 172956000) is None


def test_切り捨てた数の和が合計と合わないときは_数を動かさず注に書く():
    mismatch = "千円未満を切り捨てたので、合計が内訳の和と合わない所がある"
    assert estimate.sum_note([([1500, 1500], 3000)]) == mismatch                      # 1 + 1 と 3
    assert estimate.sum_note([([1000, 2000], 3000), ([1999, 1000], 2999)]) is None    # 1 + 1 = 2
    assert estimate.sum_note([([1000, 2000], 3000), ([1999, 1001], 3000)]) == mismatch


def test_原本の自由な文の金額は_千円の数だけにする():
    cases = {"約 18 万円": "約 180", "約 0.5 万円": "約 5", "約 3 万円（性能のテストの月は約 10 万円を足す）": "約 30（性能のテストの月は約 100 を足す）",
             "3〜5 万円": "30〜50", "1,500 円": "1", "300 円": "0.3", "年 1.2 百万円": "年 1,200", "TBD": "TBD", "別途": "別途"}
    assert {k: estimate.sen_text(k) for k in cases} == cases


# ---------------------------------------------------------------- 客先向けの出力
def _case(tmp_path, est=EST, extra=None, plan=PLAN):
    root = tmp_path / "case"
    for rel, data in {"project.yaml": {"project": {"name": "テストの案件"}}, "docs/01-requirements/04-plan/plan.yaml": plan,
                      "docs/01-requirements/04-plan/estimate.yaml": est, **(extra or {})}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data, allow_unicode=True), encoding="utf-8")
    return root


def _deck(tmp_path, mapping, est=EST, plan=PLAN):
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    res = rs.build(_case(tmp_path, est, plan=plan), tmp_path / "out" / f"{mapping}.pptx", rs.SLIDES_DIR / f"{mapping}.yaml", office_fit="off")
    out = []
    joined = lambda t: t.replace("\x0b", "")   # 題や升の中の行替え（<a:br/>）は、比べる前に除く
    for s in Presentation(str(res["path"])).slides:
        out.append({"title": joined(s.shapes.title.text) if s.shapes.title is not None else "",
                    "texts": [joined(sh.text_frame.text) for sh in s.shapes if sh.has_text_frame],
                    "tables": [[[joined(c.text) for c in r.cells] for r in sh.table.rows] for sh in s.shapes if sh.has_table]})
    return out


def _all_text(slide) -> str:
    return "\n".join(slide["texts"] + ["｜".join(r) for t in slide["tables"] for r in t])


def _money_slides(deck):
    return [s for s in deck if re.search(r"見積|開発の金額|費用|TCO", s["title"])]


def test_PJ_計画書のスライドは_題も表も図も千円(tmp_path):
    deck = _money_slides(_deck(tmp_path, "p01"))
    titles = [s["title"] for s in deck]
    assert "見積: 開発の金額は 47,058（千円・税抜）" in titles
    assert "工程ごとの開発の金額: 最も大きいのは「プロジェクト管理」の 28,384（千円）" in titles
    assert [t for t in titles if t.startswith("ランニングの費用: 年 2,160（千円・税抜・仮）。")]
    assert "総額（TCO）: 5 年で 59,859（千円・税抜・仮。TBD の行は含まない）" in titles
    for s in deck:
        assert yen_amounts(_all_text(s)) == [], s["title"]
        assert big_yen(_all_text(s)) == [], s["title"]

    money = next(s for s in deck if s["title"].startswith("見積: "))
    table = money["tables"][0]
    assert table[0] == ["工程", "金額（千円）", "金額が未定の作業（件）"]   # 税込の行がある表
    assert [r[1] for r in table[1:]] == ["18,051", "623", "28,384", "47,058", "4,705", "51,763"]
    assert f"注: {TAX_NOTE}" in "\n".join(money["texts"])
    bars = next(s for s in deck if s["title"].startswith("工程ごとの"))
    assert "28,384（千円）" in _all_text(bars)

    cost = next(s for s in deck if s["title"].startswith("ランニング"))["tables"][0]
    assert cost[0][5:7] == ["月額（千円）", "年額（千円）"]
    assert cost[0][3] == "単価（千円）" and cost[1][3] == "90"            # 単価が全部 1,000 円の倍数の表は千円。単位は列名
    assert cost[1][5:7] == ["180", "2,160"]

    tco = next(s for s in deck if s["title"].startswith("総額"))
    assert tco["tables"][0][0][0] == "区分"
    assert "（単位：千円・税抜）" in tco["texts"]                          # 金額だけの表は、単位を右上に 1 回
    assert "2,160（千円）" in _all_text(tco)


def test_税込の行が別の枚に分かれるときは_前の枚の列名は税抜(tmp_path):
    plan = {"schedule": [{"wbs": str(n), "task": f"工程 {n:02d} の作業"} for n in range(1, 31)]}
    est = dict(EST, items=[{"id": f"ES-{n}", "wbs": f"{n}.1", "effort_days": 10} for n in range(1, 31)], reserves=[], costs=[])
    deck = _deck(tmp_path, "p01", est, plan)
    tables = [t for s in deck if s["title"].startswith("見積: ") for t in s["tables"]]
    assert len(tables) > 1
    assert [t[0][1] for t in tables] == ["金額（千円・税抜）"] * (len(tables) - 1) + ["金額（千円）"]


def test_社内用の見積内訳のスライドも千円_単金と人日の単価は円(tmp_path):
    deck = _deck(tmp_path, "p90")
    for s in deck:
        assert yen_amounts(_all_text(s)) == [], s["title"]
    heads = [h for s in deck for t in s["tables"] for h in t[0]]
    assert "金額（千円・税抜）" in heads and "金額（千円）" in heads and "計画値（千円）" in heads and "差（千円）" in heads
    assert "1 人日あたり（円）" in heads and [h for h in heads if h.startswith("単金（円／")]
    assert not [h for h in heads if re.search(r"(金額|計画値|算出|差)（円", h)]
    rates = next(t for s in deck for t in s["tables"] if t[0][1].startswith("単金（円／"))
    assert rates[1][1:3] == ["1,234,567", "61,728"]
    reserve = next(s for s in deck if s["title"].startswith("予備費・リスクの積み"))
    assert re.fullmatch(r"予備費・リスクの積み: 1 件で 2,353（千円・計画値の 5\.0%）", reserve["title"])
    pricing = next(s for s in deck if s["title"].startswith("利益率と提示額の目安"))
    assert "千円未満は切り捨て" in _all_text(pricing)                      # 原価は千円で割り切れない


def test_PJ_計画書の_HTML_と_Word_の元の文と表も千円():
    parts = estimate.customer_parts("method", EST["method"], EST, PLAN)
    lead = next(p[1] for p in parts if p[0] == "p")
    assert lead.startswith("開発の金額は 47,058（千円・税抜）である。")
    head, rows = next((p[1], p[2]) for p in parts if p[0] == "table")
    assert head == ["工程", "金額（千円）", "金額が未定の作業（件）"]
    assert all(re.fullmatch(r"\d+|—|", r[2]) for r in rows), rows
    assert [r[1] for r in rows] == ["18,051", "623", "28,384", "47,058", "4,705", "51,763"]
    assert ("note", TAX_NOTE) in parts
    text = estimate.parts_html(parts, html_.escape)
    assert yen_amounts(plain(text)) == [] and big_yen(plain(text)) == []


def test_規模からの算出の節も千円():
    res = estimate.calc(EST)
    parts = estimate.section_parts("calculated", estimate.snapshot(res, "2026-12-01"), EST)
    lead = next(p[1] for p in parts if p[0] == "p")
    head, rows = next((p[1], p[2]) for p in parts if p[0] == "table")
    assert f"{estimate.sen(res['amount'])}（千円）" in lead and head[-1] == "金額（千円）"
    assert yen_amounts(lead) == [] and all(re.fullmatch(r"[\d,]+", r[-1]) for r in rows)


def test_PJ_計画書の_HTML_の費用の一覧は_金額も単価も千円():
    text = R.body_html("docs/01-requirements/04-plan/estimate.yaml", {"costs": copy.deepcopy(EST["costs"])})
    assert "金額（千円）" in text and "単価（千円）" in text and "単価（円）" not in text
    assert big_yen(plain(text)) == [] and "90000" not in plain(text).replace(",", "")
    assert re.search(r"(?<!\d)2,?001(?!\d)", plain(text))


def _fraction_costs(**extra):
    """単価の 1 つに千円未満の端数がある費用。端数の無い行が並んでいても、列の全部を円のままにする。"""
    return dict(EST, costs=[dict(EST["costs"][0], unit_price=90500, amount=181000),
                            {"id": "CT-03", "item": "監視", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": 40000,
                             "quantity": 1, "unit": "式", "amount": 40000, "basis": "試し", **extra}, EST["costs"][1]])


def test_単価に端数がある表のスライドは_列名に円を書き升は数だけ(tmp_path):
    cost = next(s for s in _deck(tmp_path, "p01", _fraction_costs()) if s["title"].startswith("ランニング"))["tables"][0]
    assert cost[0][3] == "単価（円）" and [r[3] for r in cost[1:3]] == ["90,500", "40,000"]
    assert cost[1][5:7] == ["181", "2,172"]                                # 金額の列は千円のまま


USD_ASSUMPTIONS = {"years": 5, "fx": {"usd_jpy": 150, "date": "2026-12-01"}}


def _cost_slide(tmp_path, prices):
    """単価と通貨の並びで作った費用の表（1 枚目）。"""
    costs = [{"id": f"CT-{n:02d}", "item": f"費目{n}", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": p,
              "quantity": 1, "unit": "式", "amount": p, "basis": "試し", **({"currency": "USD"} if usd else {})}
             for n, (p, usd) in enumerate(prices, 1)]
    deck = _deck(tmp_path, "p01", dict(EST, costs=costs, assumptions=USD_ASSUMPTIONS))
    return next(s for s in deck if s["title"].startswith("ランニング"))["tables"][0]


@pytest.mark.parametrize("prices, head, cells", [
    ([(90000, False), ("TBD", False)], "単価（千円）", ["90", "未定"]),          # 数でない値の升は今の文（TBD は「未定」）のまま
    ([(60, True), (1200.5, True), ("TBD", True)], "単価（USD）", ["60", "1,200.5", "未定"]),
    ([(60, True), (50000, False)], "単価", ["60 USD", "50,000 円"]),            # 単位が行で分かれる表だけ、升に単位を書く
])
def test_費用の表の単価の列は_全部の升が同じ単位なら列名に書く(tmp_path, prices, head, cells):
    table = _cost_slide(tmp_path, prices)
    assert table[0][3] == head and [r[3] for r in table[1:1 + len(cells)]] == cells


def test_ドルだけの費用の一覧は_単価と金額の列名に_USD_を書く():
    rows = [{"id": "CT-1", "item": "a", "kind": "月額", "unit_price": 60, "currency": "USD", "quantity": 2, "amount": 120},
            {"id": "CT-2", "item": "b", "kind": "月額", "unit_price": "TBD", "currency": "USD", "amount": "TBD"}]
    table = _html_table(R.body_html("docs/01-requirements/04-plan/estimate.yaml", {"costs": rows}))
    assert _cells(table, "単価（USD）") == ["60", "TBD"] and _cells(table, "金額（USD）") == ["120", "TBD"]


def test_単価に端数がある費用の一覧は_単価の列が円のまま():
    text = R.body_html("docs/01-requirements/04-plan/estimate.yaml", {"costs": copy.deepcopy(_fraction_costs()["costs"])})
    assert "単価（円）" in text and "単価（千円）" not in text and "金額（千円）" in text
    assert "90500" in plain(text).replace(",", "") and "40000" in plain(text).replace(",", "")


@pytest.mark.parametrize("prices, thousand", [([90000, 250000], True), ([90000, 250500], False), ([0.025, 60000], False),
                                              ([90000, "TBD", None], True), (["TBD", None], False)])
def test_単価の列を千円にするのは_数の単価が全部_1000_円の倍数のときだけ(prices, thousand):
    rows = [{"unit_price": p} if p is not None else {} for p in prices]
    assert estimate.price_in_sen(rows) is thousand
    assert estimate.price_in_sen(rows + [{"unit_price": 60000, "currency": "USD"}]) is False   # ドルの行がある列は換えない


def test_インフラの費用の月額は_列名に千円を書き升は数だけ(tmp_path):
    doc = {"costs": [{"id": "CS-01", "env": "ENV-04", "item": "受入", "monthly": "約 18 万円", "basis": "試し"},
                     {"id": "CS-02", "env": "ENV-03", "item": "検証", "monthly": "約 3 万円（性能のテストの月は約 10 万円を足す）", "basis": "試し"}]}
    before = copy.deepcopy(doc)
    text = plain(R.body_html("docs/02-design/07-infra/infra-design.yaml", doc))
    assert "月額（千円）" in text and "約 180" in text and "約 30（性能のテストの月は約 100 を足す）" in text
    assert yen_amounts(text) == [] and doc == before                       # 原本は変えない
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    root = _case(tmp_path, extra={"docs/02-design/07-infra/infra-design.yaml": doc})
    res = rs.build(root, tmp_path / "out" / "i.pptx", rs.SLIDES_DIR / "i02.yaml", office_fit="off")
    tables = [[[c.text for c in r.cells] for r in sh.table.rows] for s in Presentation(str(res["path"])).slides for sh in s.shapes if sh.has_table]
    cost = next(t for t in tables if "月額（千円）" in t[0])
    k = cost[0].index("月額（千円）")
    assert [r[k].replace("\n", "").replace("\x0b", "") for r in cost[1:]] == ["約 180", "約 30（性能のテストの月は約 100 を足す）"]


def test_見積の内訳の図も千円():
    svg = dg.render_figure("estimate", {"estimate": copy.deepcopy(EST), "plan": PLAN}, doc_id="T")
    text = plain(svg)
    assert "開発の金額の合計 47,058（千円・税抜。金額が未定の作業は含まない）" in text
    assert "(a) 開発の金額（工程ごと・千円・税抜）" in text and "(b) 費用（千円・税抜。" in text
    assert "18,051（千円）" in text and "初期費用: 2,001（千円）" in text
    assert yen_amounts(text) == [] and big_yen(text) == []


def test_変更の記録の台帳の費用も千円(tmp_path):
    from openpyxl import load_workbook
    data = {"changes": {"items": [{"id": "CR-001", "raised_on": "2026-12-16", "requested_by": "情シス", "title": "返品の画面", "kind": "追加",
                                   "impact": {"cost_effect": "有", "cost_amount": 300500}, "decision": "承認"},
                                  {"id": "CR-002", "raised_on": "2026-12-18", "requested_by": "情シス", "title": "帳票の列", "kind": "追加",
                                   "impact": {"cost_effect": "有", "cost_amount": 200500}, "decision": "承認"}]}}
    out = tmp_path / "cr.xlsx"
    assert CL.build(data, {"id": "DOC-P13", "name": "変更の記録", "layout": {}}, out, "2026-12-24", "v1", "試し", root=tmp_path) == []
    wb = load_workbook(out)
    rows = list(wb["2.影響と承認"].iter_rows(values_only=True))
    at = next(r.index("費用の影響") for r in rows if "費用の影響" in r)       # 列の並びでなく、見出しで探す
    cost = next(r for r in rows if r[0] == "CR-001")[at]
    assert "300（千円）" in cost and "300,500" not in cost
    notes = "\n".join(str(c) for row in wb["2.影響と承認"].iter_rows(values_only=True) for c in row if c is not None)
    assert "正確な額は" in notes and "300,500 円" in notes.replace("\n", "")
    summary = wb["3.判断ごとのまとめ"]
    cells = [c for row in summary.iter_rows(values_only=True) for c in row if c is not None]
    assert "費用の額の合計（千円）" in cells and 501 in cells                  # 500,000 + 1,000 → 合計 501,000
    text = "".join(str(c) for c in cells).replace("\n", "")
    assert "千円未満を切り捨てたので、合計が内訳の和と合わない所がある" in text   # 台帳の行の 300 + 200 と、まとめの 501


# ---------------------------------------------------------------- 社内だけの値の見張り
@pytest.mark.parametrize("seg", ["予備費は 2,353（千円）", "予備費は 2,353（千円・税抜）", "予備費 2,353 千円", "予備費は 2,352,900 円"])
def test_社内だけの金額は_千円で書いても見つける(seg):
    assert any(r.search(seg) for r in kickoff._amount_res(2352900))


# 表は列名か右上に千円を 1 回書き、升は数だけになる。升の数だけでも、社内だけの金額を見つける（PK4。金額の漏れに直結する所）
LEAK_EST = {"method": {"day_rate": 50000}, "items": [{"wbs": "1", "effort_days": 100}],
            "reserves": [{"name": "予備", "kind": "予備費", "amount": 250000}], "pricing": {"margin_rate": 0.25}}


def _write_leak(path: pathlib.Path, unit: str, rows: list[list]) -> None:
    """客先向けの生成物の形を、拡張子ごとに作る。unit は表の外か見出しに 1 回書く単位。"""
    if path.suffix == ".html":
        body = "".join("<tr>" + "".join(f"<td>{c}</td>" for c in r) + "</tr>" for r in rows)
        path.write_text(f"<p>{unit}</p><table>{body}</table>", encoding="utf-8")
    elif path.suffix == ".pptx":
        pptx = pytest.importorskip("pptx")
        prs = pptx.Presentation()
        sl = prs.slides.add_slide(prs.slide_layouts[6])
        sl.shapes.add_textbox(0, 0, 3000000, 300000).text_frame.text = unit
        t = sl.shapes.add_table(len(rows), 2, 0, 400000, 6000000, 800000).table
        for i, r in enumerate(rows):
            for j, c in enumerate(r):
                t.cell(i, j).text = str(c)
        prs.save(path)
    elif path.suffix == ".docx":
        docx = pytest.importorskip("docx")
        d = docx.Document()
        d.add_paragraph(unit)
        t = d.add_table(rows=len(rows), cols=2)
        for i, r in enumerate(rows):
            for j, c in enumerate(r):
                t.cell(i, j).text = str(c)
        d.save(path)
    else:
        openpyxl = pytest.importorskip("openpyxl")
        wb = openpyxl.Workbook()
        wb.active.append([unit])
        for r in rows:
            wb.active.append([int(c.replace(",", "")) if c.replace(",", "").isdigit() else c for c in r])
        wb.save(path)


def _leak_hits(tmp_path, suffix: str, unit: str, rows: list[list]) -> list[tuple[str, str]]:
    root = tmp_path / "leak"
    plan = root / "docs/01-requirements/04-plan"
    plan.mkdir(parents=True)
    (plan / "estimate.yaml").write_text(yaml.safe_dump(LEAK_EST, allow_unicode=True), encoding="utf-8")
    (root / "deliverables").mkdir()
    _write_leak(root / "deliverables" / f"a{suffix}", unit, rows)
    return [(lv, c) for lv, c, _ in kickoff.exposure(root)]


@pytest.mark.parametrize("suffix", [".html", ".pptx", ".docx", ".xlsx"])
def test_千円の表の升の数だけでも_社内の値付けの語と同じ行ならエラー(tmp_path, suffix):
    assert _leak_hits(tmp_path, suffix, "金額（千円）", [["区分", "金額"], ["予備費", "250"]]) == [("error", "PK4")]


@pytest.mark.parametrize("suffix", [".html", ".pptx", ".docx", ".xlsx"])
def test_千円の表の大きい数は_語が無くても知らせる(tmp_path, suffix):
    assert _leak_hits(tmp_path, suffix, "（単位：千円・税抜）", [["区分", "金額"], ["提示", "7,000"]]) == [("warn", "PK4.値")]


def test_千円と書かない文書の数は_金額とみなさない(tmp_path):
    assert _leak_hits(tmp_path, ".html", "件数", [["区分", "件"], ["予備費", "250"]]) == []


def test_千円の文書でも_語の無い小さい数は知らせない(tmp_path):
    assert _leak_hits(tmp_path, ".html", "金額（千円）", [["区分", "金額"], ["画面", "250"]]) == []


# ---------------------------------------------------------------- 替え漏れの見張り
# 道具の文の中で「円」（千円でない）を書いてよい所。新しく足すときは、単価か、金額でないことを理由に書く
YEN_LITERALS = {
    "diagrams.py": {"円（税抜）": "原本の通貨の欄の既定の値（表示は千円に直す）", r"^円(?:[（(](.*?)[）)])?$": "原本の通貨の欄を読んで千円に直す"},
    "doc_style.py": {r"^[+\-]?(\d{1,3}(,\d{3})+|\d+)(\.\d+)?\s*(%|円|万円|人日|人月|件|日|時間|h)?$": "数の升の見分け"},
    "estimate.py": {"単金（役割ごとの単価・円・税抜）。estimate.py rates set で直す": "単金", "単価（円／人日）": "単金", "単価（円／人月）": "単金",
                    " 円": "単金と、端末に出す算出の確認", "円": "通貨の名前（検査の読み方）",
                    r"))?(?: ?円)?|(?P<a2>": "原本の文の金額を読んで千円に直す", r"))? ?円(?![滑安高台]))": "原本の文の金額を読んで千円に直す",
                    r"[¥￥$＄]|ドル|USD|JPY|EUR|ユーロ|[\d数十百千万億何幾] ?円(?![滑安高])|[\d数十百何幾] ?[万億](?![一全人件回名台社本個])": "読み残した金額らしい字を見つける"},
    "infra_docs.py": {"」を金額として読み切れないので、費用の表は千円にせず原文のまま出る（「約 18 万円」「18〜20 万円」「180000」の形で書く。ドルは円にする）": "原本の書き方の案内"},
    "line_breaks.py": {r"(?P<yen> ?円|（千円[^（）]*）)?[）)」』】〕］\]、。，．・]*": "折り返しの位置"},
    "render.py": {"月の単価（円）": "単価", "単価（円）": "単価"},
    "render_slides.py": {r"\d{4}[-/]\d{1,2}(?:[-/]\d{1,2})?|\d{1,2}:\d{2}|\d{1,3}(?:,\d{3})+(?: ?円|（千円[^（）]*）)?|\d{1,3}（千円[^（）]*）": "折らない金額",
                         "未確認: 為替の前提の記載が無い（USD の行は円にできず TBD）": "為替", " 円（": "為替の前提の率", "円": "単価の通貨",
                         "1 人日あたり（円）": "単金", "単金（円／": "単金", " 円": "1 人日の単価（値付けの内訳）"},
    "slide_points.py": {"人名日時分秒月年週円台回歳社店本冊倍版章節点か%枚": "数の後ろの字の読み方"},
}
EXACT = re.compile(r"正確な額は|税込の正確な額|（消費税 | 円）$")


def _literals(path: pathlib.Path) -> list[tuple[int, str]]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    docs = {id(n.body[0].value) for n in ast.walk(tree) if isinstance(n, (ast.Module, ast.FunctionDef, ast.ClassDef, ast.AsyncFunctionDef))
            and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
    return [(n.lineno, n.value) for n in ast.walk(tree)
            if isinstance(n, ast.Constant) and isinstance(n.value, str) and "円" in n.value and id(n) not in docs]


def test_道具の文に_千円でない円の書き方が足されていない():
    """金額を出す所を足すときは estimate.sen を使う。単価など円のまま書く所は YEN_LITERALS に理由を書く。
    money.py は金額を読む側（検査）なので見ない。kickoff.py の単位の表と、正確な円を残す注の文は数えない。"""
    bad = []
    for f in sorted(TOOLS.glob("*.py")):
        if f.name in ("money.py", "kickoff.py"):
            continue
        for line, text in _literals(f):
            if "円" not in re.sub(r"千円", "", text) or text in YEN_LITERALS.get(f.name, {}) or EXACT.search(text):
                continue
            bad.append((f.name, line, text))
    assert bad == []


# ---------------------------------------------------------------- 原本の月額の書き方の違い（読み違えて 1,000 倍・10 倍にしない）
READABLE = [(180000, "180"), ("180000", "180"), ("180,000", "180"), ("¥180,000", "180"), ("￥180,000", "180"), ("¥180,000円", "180"),
            ("約 18～20 万円", "約 180～200"), ("18 万〜20 万円", "180〜200"), ("18 万円〜20 万円", "180〜200"), ("1 億 2,000 万円", "120,000"),
            ("1 万 5 千円", "15"), ("1 万 5,000 円", "15"), ("１８万円", "180"), ("180 千円", "180"), ("1.5〜2 万円", "15〜20"),
            ("約 18〜20万円程度（税込 22 万円）", "約 180〜200 程度（税込 220）"), ("3 万円×2 台=6 万円", "30×2 台=60"),
            ("5,000 円/月", "5/月"), ("0 円", "0"), ("無料", "無料"), ("別途", "別途"), (None, "—"), ("", "—"),
            ("TBD（有料の枠なら 1 人あたり月 20 ドルの見込み）", "TBD（有料の枠なら 1 人あたり月 20 ドルの見込み）"),
            ("約 2 万円（1 vCPU・2 GB を 4 台。db.r7g.large は 2 台）", "約 20（1 vCPU・2 GB を 4 台。db.r7g.large は 2 台）")]
UNREADABLE = ["月 200 ドル", "20 USD", "$200", "数万円", "十八万円", "18 万", "180（千円）", "月 18,000", "約 180000", "18〜20", "20〜18 万円", "20 万〜18 万円",
              "5,000〜1 万円", "約 18 万から 20 万円", "約 18 万円台", "約 3 万円×2", "約 18 万円 ＋ 従量 200"]


@pytest.mark.parametrize("value, shown", READABLE, ids=[str(v) for v, _ in READABLE])
def test_月額の書き方の違いでも_正しい千円の数になる(value, shown):
    assert estimate.monthly_column([value], ["費目"])[:2] == (True, [shown])


@pytest.mark.parametrize("value", UNREADABLE)
def test_読み切れない月額は_千円の列にしない(value):
    in_sen, cells, note = estimate.monthly_column(["約 18 万円", value, 180000], ["a", "b", "c"])
    assert not in_sen and note is None
    assert cells == ["約 18 万円", value, "180,000 円"]                    # 原文のまま。数だけの値は単位を付ける


def test_月額で千円未満を切ったときは_正確な円を注に残す():
    in_sen, cells, note = estimate.monthly_column([1234567, "約 1,500〜2,500 円", "300 円", "約 18 万円"], ["画面", "DB", "DNS", "受入"])
    assert (in_sen, cells) == (True, ["1,234", "約 1〜2", "0.3", "約 180"])
    assert note == "千円未満は切り捨て。正確な額は 画面 1,234,567 円・DB 1,500 円・DB 2,500 円"


def _infra(values):
    return {"costs": [{"id": f"CS-{n:02d}", "env": "ENV-04", "item": f"費目{n}", **({} if v == "欄なし" else {"monthly": v}), "basis": "試し"}
                      for n, v in enumerate(values, 1)]}


INFRA = "docs/02-design/07-infra/infra-design.yaml"
MIXED = [180000, "¥180,000", "約 18～20 万円", "18 万〜20 万円", "1 億 2,000 万円", "1 万 5 千円", None]
SHOWN = ["180", "180", "約 180～200", "180〜200", "120,000", "15", "—"]


def _cells(table, head):
    k = table[0].index(head)
    return [r[k].replace("\n", "").replace("\x0b", "") for r in table[1:]]


def _infra_deck(tmp_path, doc):
    pytest.importorskip("pptx")
    from pptx import Presentation

    import render_slides as rs
    root = _case(tmp_path, extra={INFRA: doc})
    res = rs.build(root, tmp_path / "out" / "i.pptx", rs.SLIDES_DIR / "i02.yaml", office_fit="off")
    slides = list(Presentation(str(res["path"])).slides)
    tables = [[[c.text for c in r.cells] for r in sh.table.rows] for s in slides for sh in s.shapes if sh.has_table]
    text = "\n".join(sh.text_frame.text for s in slides for sh in s.shapes if sh.has_text_frame).replace("\x0b", "").replace("\n", "")
    return tables, text


def _html_table(markup):
    return [[plain(c).strip() for c in re.findall(r"(?s)<t[hd][^>]*>(.*?)</t[hd]>", row)] for row in re.findall(r"(?s)<tr[^>]*>.*?</tr>", markup)]


def _word(doc):
    docx = pytest.importorskip("docx")
    import render_forms
    d = docx.Document()
    h = {"labels": R.LABELS, "columns": R.columns, "text_of": str, "file_labels": R.file_labels, "layout": {}, "width": 9000}
    els = render_forms._content(d, {}, [(INFRA, doc)], set(), h)
    for el in els:
        d.element.body.insert(len(d.element.body) - 1, el)
    tables = [[[c.text for c in r.cells] for r in t.rows] for t in d.tables]
    return tables, "\n".join(p.text for p in d.paragraphs)


def test_月額の書き方の違いは_HTML_と_Word_とスライドで同じ千円の数(tmp_path):
    doc = _infra(MIXED)
    page = R.body_html(INFRA, copy.deepcopy(doc))
    assert _cells(_html_table(page), "月額（千円）") == SHOWN and "None" not in plain(page)
    assert _cells(_word(copy.deepcopy(doc))[0][0], "月額（千円）") == SHOWN
    tables, _ = _infra_deck(tmp_path, doc)
    assert _cells(next(t for t in tables if "月額（千円）" in t[0]), "月額（千円）") == SHOWN


def test_読み切れない月額がある表は_列名から千円を外して原文を出す(tmp_path):
    doc = _infra(["約 18 万円", "月 200 ドル", 180000])
    want = ["約 18 万円", "月 200 ドル", "180,000 円"]
    for table in (_html_table(R.body_html(INFRA, copy.deepcopy(doc))), _word(copy.deepcopy(doc))[0][0]):
        assert "月額（千円）" not in table[0] and _cells(table, "月額") == want
    tables, _ = _infra_deck(tmp_path, doc)
    cost = next(t for t in tables if "月額" in t[0])
    assert "月額（千円）" not in cost[0] and _cells(cost, "月額") == want


def test_月額の切り捨ての注は_HTML_と_Word_とスライドに出る(tmp_path):
    doc = _infra([1234567, "約 18 万円"])
    note = "千円未満は切り捨て。正確な額は 費目1 1,234,567 円"
    assert note in plain(R.body_html(INFRA, copy.deepcopy(doc)))
    assert note in _word(copy.deepcopy(doc))[1]
    assert note in _infra_deck(tmp_path, doc)[1]


def test_読み切れない月額は_spec_check_が知らせる():
    import infra_docs
    got = [(code, msg) for _, code, msg in infra_docs.check_design(_infra(["約 18 万円", "月 200 ドル", None, "TBD"]), None)
           if "monthly" in msg]
    assert [c for c, _ in got] == ["I2.月額"]
    assert "CS-02" in got[0][1] and "月 200 ドル" in got[0][1]


# ---------------------------------------------------------------- 残りの書き方（ドルが混ざる表・開発費の単位・件数の多い注・日付）
def test_ドルの行がある費用の一覧は_金額と単価の列の全部に単位を書く():
    rows = [{"id": "CT-1", "item": "a", "kind": "月額", "unit_price": 60, "currency": "USD", "quantity": 2, "amount": 120},
            {"id": "CT-2", "item": "b", "kind": "月額", "unit_price": 50000, "quantity": 1, "amount": 50000},
            {"id": "CT-3", "item": "c", "kind": "月額", "unit_price": "TBD", "amount": "TBD"}]
    table = _html_table(R.body_html("docs/01-requirements/04-plan/estimate.yaml", {"costs": rows}))
    assert _cells(table, "金額") == ["120 USD", "50（千円）", "TBD"]
    assert _cells(table, "単価") == ["60 USD", "50,000 円", "TBD"]


@pytest.mark.parametrize("dev, shown", [(30000000, "30,000（千円・税抜）"),
                                        (1234567, "1,234（千円・税抜）。正確な額は 1,234,567 円")])
def test_前提の開発費は_単位を付けて書く(dev, shown):
    doc = {"assumptions": {"years": 5, "dev_total": dev}}
    before = copy.deepcopy(doc)
    text = plain(R.body_html("docs/01-requirements/04-plan/estimate.yaml", doc))
    assert shown in text and f"{dev:,} " not in text.replace("正確な額は " + f"{dev:,} 円", "") and doc == before
    docx = pytest.importorskip("docx")
    import render_forms
    d = docx.Document()
    h = {"labels": R.LABELS, "columns": R.columns, "text_of": R.text_of, "file_labels": R.file_labels, "layout": {}, "width": 9000}
    els = render_forms._content(d, {}, [("docs/01-requirements/04-plan/estimate.yaml", doc)], set(), h)
    for el in els:
        d.element.body.insert(len(d.element.body) - 1, el)
    assert shown in "\n".join(p.text for p in d.paragraphs)


def test_変更の記録の正確な円の注は_件数が多くても切れない(tmp_path):
    from openpyxl import load_workbook

    import doc_layout as DL
    import doc_style as ST
    items = [{"id": f"CR-{n:03d}", "raised_on": "2026-12-16", "title": "返品の画面", "kind": "追加",
              "impact": {"cost_effect": "有", "cost_amount": 1234567}, "decision": "承認"} for n in range(1, 301)]
    out = tmp_path / "cr.xlsx"
    assert CL.build({"changes": {"items": items}}, {"id": "DOC-P13", "name": "変更の記録", "layout": {}}, out, "2026-12-24", "v1", "試し",
                    root=tmp_path) == []
    ws = load_workbook(out)["2.影響と承認"]
    notes = [c for c in ws["A"] if c.row > 305 and isinstance(c.value, str)]
    text = "".join(c.value for c in notes).replace("\n", "")
    assert text.count("1,234,567 円") == 300 and "CR-300" in text
    size = ST.pt("note", "excel")
    for c in notes:
        need = (c.value.count("\n") + 1) * size * DL.LINE + DL.PAD_PT
        assert need <= ws.row_dimensions[c.row].height <= DL.MAX_ROW_PT, (c.coordinate, need)


@pytest.mark.parametrize("seg, seen", [("更新日 2027/01/01", False), ("期限は 2027/1/31 まで", False), ("予備費 2,027", True),
                                       ("予備費 2027", True), ("予備費は 2027/月", True)])
def test_社内だけの値の見張りは_日付の年を金額にしない(seg, seen):
    _, bare = kickoff._thousand_res(2027000)
    assert bool(bare.search(seg)) is seen


def test_どこで決まったかは_HTML_の目次に出る():
    d = {"id": "DOC-R02", "name": "システム要件定義書", "xlsx": "req", "parts": []}
    data = {"functional-requirements": {"items": [{"id": "FN-001", "name": "締め"}]}}
    page = R.document_html(d, {}, {}, set(), {}, "v1", "2027-01-01", data=data, revs=[])
    nav = re.search(r'(?s)<nav class="toc".*?</nav>', page)[0]
    assert "どこで決まったか" in nav
    anchor = re.search(r'href="#([^"]+)"[^>]*>(?:(?!</a>).)*どこで決まったか', nav)[1]
    assert re.search(rf'<details[^>]* id="{anchor}"', page)
    empty = R.document_html(d, {}, {}, set(), {}, "v1", "2027-01-01", data={}, revs=[])
    assert "どこで決まったか" not in empty                                   # 表が無い頁の目次には出さない


# ---------------------------------------------------------------- 作った物の中身で見る（注と列のつなぎ忘れを落とす）
def test_ランニングの費用のスライドは_税込の正確な円を注に残す(tmp_path):
    slide = next(s for s in _deck(tmp_path, "p01", _fraction_costs()) if s["title"].startswith("ランニング"))
    assert "千円未満は切り捨て。税込の正確な額は月額243,100円（消費税22,100円）" in re.sub(r"\s", "", _all_text(slide))


def test_Word_の費用の一覧も_列名に千円を書く():
    docx = pytest.importorskip("docx")
    import render_forms
    d = docx.Document()
    h = {"labels": R.LABELS, "columns": R.columns, "text_of": R.text_of, "file_labels": R.file_labels, "layout": {}, "width": 9000}
    els = render_forms._content(d, {}, [("docs/01-requirements/04-plan/estimate.yaml", {"costs": copy.deepcopy(EST["costs"])})], set(), h)
    for el in els:
        d.element.body.insert(len(d.element.body) - 1, el)
    cells = [c.text for t in d.tables for r in t.rows for c in r.cells]
    assert "金額（千円）" in cells and "単価（千円）" in cells and "180000" not in "".join(cells).replace(",", "")


def test_社内用の見積内訳の割合の列は_列名に割合の単位を書き升は数だけ(tmp_path):
    tables = [t for s in _deck(tmp_path, "p90") for t in s["tables"]]
    seen = []
    for t in tables:
        for k, h in enumerate(t[0]):
            if h in ("構成比", "率") or h.startswith(("構成比（", "率（")):
                seen.append(h)
                assert all(re.fullmatch(r"[\d.]+|—|", r[k]) for r in t[1:]), (h, [r[k] for r in t[1:]])
    assert sorted(set(seen)) == ["構成比（%）", "率（%）"], seen


# ---------------------------------------------------------------- 見積の金額を文で書いた行（引用符付きの数・通貨の記号）
def _quoted_costs(amount, unit_price):
    return [{"id": "CT-01", "item": "サーバ", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": unit_price,
             "quantity": 2, "unit": "台", "amount": amount, "basis": "試し"},
            {"id": "CT-02", "item": "監視", "category": "クラウド利用料", "env": "本番", "kind": "月額", "unit_price": 40000,
             "quantity": 1, "unit": "式", "amount": 40000, "basis": "試し"}]


def _listed(costs):
    """HTML の費用の一覧の表。欄が多いと残りは開く行に回るので、金額の欄だけにして表の列で確かめる。"""
    rows = [{k: r[k] for k in ("id", "item", "kind", "unit_price", "quantity", "amount")} for r in costs]
    return _html_table(R.body_html("docs/01-requirements/04-plan/estimate.yaml", {"costs": rows}))


@pytest.mark.parametrize("amount, price", [("180000", "90000"), ("¥180,000", "￥90,000"), ("180,000 円", "9万円"), ("１８００００", "90,000円")])
def test_文で書いた見積の金額は_数と同じに千円で出し_合計に入れる(tmp_path, amount, price):
    table = _listed(_quoted_costs(amount, price))
    assert _cells(table, "金額（千円）") == ["180", "40"] and _cells(table, "単価（千円）") == ["90", "40"]
    deck = _deck(tmp_path, "p01", dict(EST, costs=_quoted_costs(amount, price)))
    cost = next(s for s in deck if s["title"].startswith("ランニング"))["tables"][0]
    assert cost[0][3] == "単価（千円）" and [r[3] for r in cost[1:3]] == ["90", "40"]
    assert [r[5] for r in cost[1:3]] == ["180", "40"]
    assert next(r for r in cost if r[0].startswith("小計"))[5] == "220"


def test_幅や約を書いた見積の金額は_千円の列では千円の数にする():
    table = _listed(_quoted_costs("約 18〜20 万円", "約 9 万円"))
    assert _cells(table, "金額（千円）") == ["約 180〜200", "40"] and _cells(table, "単価（千円）") == ["約 90", "40"]


@pytest.mark.parametrize("amount, price", [("月 200 ドル", "100 USD"), ("数万円", "18 万"), ("20〜18 万円", "約 180000")])
def test_読み切れない見積の金額がある列は_列名に千円を書かず升に単位を書く(tmp_path, amount, price):
    table = _listed(_quoted_costs(amount, price))
    assert "金額（千円）" not in table[0] and "単価（千円）" not in table[0]
    assert _cells(table, "金額") == [amount, "40（千円）"] and _cells(table, "単価") == [price, "40,000 円"]
    deck = _deck(tmp_path, "p01", dict(EST, costs=_quoted_costs(amount, price)))
    cost = next(s for s in deck if s["title"].startswith("ランニング"))["tables"][0]
    assert cost[0][3] == "単価" and [r[3] for r in cost[1:3]] == [price, "40,000 円"]


def test_読めない金額と合計に入らない金額は_spec_check_が知らせる(tmp_path):
    import spec_check
    rows = [_quoted_costs(v, 90000)[0] | {"id": f"CT-{n:02d}"}
            for n, v in enumerate(["180000", "月 200 ドル", "約 18 万円", "TBD", "別途", None, 180000], 1)]
    root = _case(tmp_path, est=dict(EST, costs=rows))
    got = [i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "K1" and "合計に入らない" in i["msg"]]
    assert [m.split()[0] for m in got] == ["CT-02", "CT-03"], got
