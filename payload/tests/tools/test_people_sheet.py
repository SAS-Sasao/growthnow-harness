"""ステークホルダー一覧・会議体一覧の Excel と、業務要件定義書の 2 章の要約（オーナー指摘 101。2026-12-20）。"""
import re
from pathlib import Path

import pytest
import yaml

import people_sheet as ps

ROOT = Path(__file__).resolve().parents[2]

ST = {
    "items": [
        {"id": "SH-01", "role": "営業", "label": "営業", "dept": "営業本部", "count": 80, "decides": ["契約の単価"],
         "interests": ["単価の誤りが無くなること"], "meetings": ["要件定義の定例"]},
        {"id": "SH-16", "role": "開発側の PM", "label": "開発側の PM", "dept": "GrowthNow", "decides": [], "interests": []},
    ],
    "meetings": [{"name": "要件定義の定例", "purpose": "進み具合の確認", "frequency": "週 1 回", "attendees": ["SH-01", "SH-16"]}],
    "communication": [{"what": "問合せ一覧の送付", "from": "SH-16", "to": "SH-01"}],
}
PLAN = {"meetings": [{"name": "要件定義の定例", "phase": "要件定義", "decides_here": "問合せの回答"},
                     {"name": "ステアリング会議", "frequency": "月 1 回", "decides_here": "承認"}]}


def test_行は名前が主で_連絡と会議体の詳細を持つ():
    rows = ps.stakeholder_rows(ST, side_of=lambda it: "開発側" if it.get("dept") == "GrowthNow" else "発注元")
    assert [r["_name"] for r in rows] == ["営業", "開発側の PM"] and [r["_side"] for r in rows] == ["発注元", "開発側"]
    assert rows[0]["_contact"] and rows[0]["_contact"][0].startswith("← ") and "問合せ一覧の送付" in rows[0]["_contact"][0]
    cols = [c[0] for c in ps.columns("stakeholders", rows)]
    assert cols[0] == "_name" and "id" not in cols and "dept" in cols and "interests" in cols and "influence" in cols and "reports_to" not in cols   # 空の列は出さない（影響度・関心度は出す）
    ms = ps.meeting_rows(ST, PLAN)
    assert [m["name"] for m in ms] == ["要件定義の定例", "ステアリング会議"]   # 関係者の原本が先、PJ 計画にだけある会議体は後
    assert ms[0]["_decides"] == "問合せの回答" and ms[0]["_phase"] == "要件定義" and ms[1]["frequency"] == "月 1 回"


def test_Excel_を作る(tmp_path, monkeypatch):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    import people
    import render_forms
    monkeypatch.setattr(render_forms, "PEOPLE", people.People(ST["items"]))   # render が原本から読み込むのと同じ
    for kind, title in (("stakeholders", "ステークホルダー一覧"), ("meetings", "会議体一覧")):
        out = tmp_path / f"{kind}.xlsx"
        w = ps.build(kind, {"stakeholders": ST, "plan": PLAN}, out, "2026-12-20")
        assert out.exists(), w
        ws = load_workbook(out)[title]
        head = [c.value for c in ws[1]]
        assert head[0] in ("呼び名", "会議体") and ws.max_row == (3 if kind == "stakeholders" else 3)
        if kind == "stakeholders":
            row = {h: c.value for h, c in zip(head, ws[2])}
            assert "ID" not in row and row["呼び名"] == "営業" and row["関心事"] == "単価の誤りが無くなること"
        else:
            row = {h: c.value for h, c in zip(head, ws[2])}
            assert row["出る人"] == "営業・開発側の PM（名前は未確認）"   # 出る人は名前で（オーナーの決め 2026-12-25）。人数のある集まりは呼び名だけ
    assert ps.build("meetings", {"stakeholders": {}, "plan": {}}, tmp_path / "x.xlsx")   # 行が無ければ作らず警告
    assert not (tmp_path / "x.xlsx").exists()


def test_業務要件定義書の_2_章は要約の列だけで_詳細は_Excel():
    import render
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}
    assert docs["DOC-R12"]["xlsx"] == "stakeholders" and docs["DOC-R13"]["xlsx"] == "meetings"
    p2 = next(p for p in docs["DOC-R01"]["parts"] if p["part"] == "2")
    html = render.body_html("docs/01-requirements/02-business/stakeholders.yaml", ST, part=p2)
    text = re.sub(r"<[^>]+>", " ", html)
    for t in ("契約の単価", "進み具合の確認", "週 1 回", "ステークホルダー一覧（Excel。DOC-R12）", "会議体一覧（Excel。DOC-R13）"):
        assert t in text, t
    for t in ("営業本部", "単価の誤りが無くなること"):   # 部署・関心事は Excel だけ
        assert t not in text, t
    assert 'id="id-SH-01"' in html   # 他の文書からのリンクの行き先は残る


def test_会議体一覧の出る人は名前が先で役割を括弧に_分からなければ役割に名前は未確認():
    """独立レビュー T2（2026-12-25）: 名前が主。人数のある集まりは呼び名だけ。"""
    st = {"items": [{"id": "SH-01", "role": "営業", "name": "佐藤 一郎"}, {"id": "SH-02", "role": "開発側の PM"},
                    {"id": "SH-03", "role": "倉庫", "count": 5}],
          "meetings": [{"name": "定例", "attendees": ["SH-01", "SH-02", "SH-03"]}]}
    assert ps.meeting_rows(st, {})[0]["attendees"] == "佐藤 一郎（営業）・開発側の PM（名前は未確認）・倉庫"
