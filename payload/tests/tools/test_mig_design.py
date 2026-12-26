"""移行設計書・データ移行の対応表・移行ツール詳細設計書（tools/mig_design.py。オーナー指摘 2026-12-20 昼「設計の中に移行ツールの設計が入っていないかも」）。

移行計画書（要件定義）のデータの行を、移行のまとまり・移行ツール（抽出・変換・投入・照合）・対応表に下ろす。
節は文＋表（plan_docs と同じ組み立て）、対応表と移行ツール詳細設計書は Excel、spec_check の Z5 が欠けとつながりを見る。
移行のテストは、移行リハーサルを全体テスト計画の段、移行ツールのつなぎを結合テストのシナリオ（migration）に置く。
"""
import copy
import html as H
import re
from pathlib import Path

import design_books as DB
import diagrams as dg
import mig_design as MD
from conftest import graded
import plan_docs as pd
import pytest
import wbs_plan as W
import yaml

ROOT = Path(__file__).resolve().parents[2]

PLAN = {"policy": {"approach": "一括"},
        "data": [{"id": "MP-01", "name": "医療機関のマスタ", "count": "1,200"},
                 {"id": "MP-02", "name": "受注の取引", "count": "約 360 万件"}],
        "rehearsals": [{"name": "1 回目"}, {"name": "2 回目"}]}
ENTS = {"EN-001": {"id": "EN-001", "name": "受注", "attributes": [
            {"name": "受注番号", "column": "order_no", "pk": True}, {"name": "医療機関", "column": "customer_code", "required": True},
            {"name": "状態", "column": "status"}]},
        "EN-002": {"id": "EN-002", "name": "医療機関", "attributes": [
            {"name": "医療機関コード", "column": "customer_code", "pk": True}, {"name": "名前", "column": "name"}]}}
DESIGN = {
    "meta": {"title": "移行設計"},
    "policy": {"approach": "一括", "text": "変換は置き場で行い、通った行だけを本番の表に入れる", "plan": ["MP-01", "MP-02"],
               "principles": ["投入は洗い替えでやり直せる形にする"]},
    "sets": [{"id": "MS-01", "name": "医療機関", "plan": "MP-01", "source": "得意先マスタ", "count": "1,200", "entities": ["EN-002"],
              "when": "先に移す", "load": "洗い替え"},
             {"id": "MS-02", "name": "受注", "plan": "MP-02", "source": "受注ヘッダ", "count": "約 360 万件", "entities": ["EN-001"],
              "when": "本番の日", "load": "洗い替え"}],
    "rules": [{"id": "MR-01", "name": "名前の揺れの寄せ", "kind": "クレンジング", "sets": ["MS-01"], "rule": "重なりを 1 つに寄せる"}],
    "codes": [{"id": "MC-01", "name": "受注の状態", "old": "受注区分", "new": "受注の状態", "map": "0→登録・1→確定", "owner": "設計の担当"}],
    "tools": [{"id": "MIG-01", "name": "読み込み", "kind": "抽出", "sets": ["MS-01", "MS-02"], "input": "CSV", "output": "置き場"},
              {"id": "MIG-02", "name": "変換", "kind": "変換", "sets": ["MS-01", "MS-02"], "input": "置き場", "output": "変換済み",
               "rules": ["MR-01"], "codes": ["MC-01"]},
              {"id": "MIG-03", "name": "投入", "kind": "投入", "sets": ["MS-01", "MS-02"], "input": "変換済み", "output": "本番の表"},
              {"id": "MIG-04", "name": "照合", "kind": "照合", "sets": ["MS-01", "MS-02"], "input": "本番の表", "output": "照合の結果"}],
    "steps": [{"no": "1", "what": "読み込む", "tools": ["MIG-01"], "time": "2 時間"},
              {"no": "2", "what": "変換して入れる", "tools": ["MIG-02", "MIG-03"], "time": "8 時間"},
              {"no": "3", "what": "照合する", "tools": ["MIG-04"], "time": "4 時間"}],
    "rehearsals": {"count": 2, "text": "移行計画の 2 回と同じ"},
    "verify": [{"what": "件数", "how": "表ごとに並べる", "sets": ["MS-01", "MS-02"], "tool": "MIG-04", "criteria": "差 0"}],
    "fallback": {"policy": "新しいシステムの表を空にする", "steps": [{"step": "受付を止める", "within": "30 分"}]},
}
MAPPING = {"items": [
    {"id": "MAP-001", "set": "MS-01", "old_table": "TKS", "old_field": "CD", "old_name": "得意先コード", "entity": "EN-002", "attr": "customer_code",
     "rule": "そのまま"},
    {"id": "MAP-002", "set": "MS-01", "old_table": "TKS", "old_field": "FAX", "old_name": "FAX 番号", "unmapped": "移さない（使わない）"},
    {"id": "MAP-003", "set": "MS-02", "old_table": "JUC", "old_field": "NO", "old_name": "受注番号", "entity": "EN-001", "attr": "order_no",
     "rule": "頭に M"},
    {"id": "MAP-004", "set": "MS-02", "old_table": "JUC", "old_field": "TKS", "old_name": "得意先コード", "entity": "EN-001", "attr": "customer_code",
     "rule": "そのまま", "rules": ["MR-01"]},
    {"id": "MAP-005", "set": "MS-02", "old_table": "JUC", "old_field": "KBN", "old_name": "受注区分", "entity": "EN-001", "attr": "status",
     "rule": "読み替え", "codes": ["MC-01"]}]}
TOOLS = {"items": [{"id": f"MIG-0{i}", "process": ["読む", "書く"], "input": ["a"], "output": ["b"],
                    "errors": [{"when": "足りない", "action": "止める"}], "rerun": "空にしてから"} for i in range(1, 5)]}
TESTPLAN = {"levels": [{"name": "移行リハーサル", "exit": "件数と金額の差 0"}]}
ITS = {"items": [{"id": "IT-05", "name": "移行の通し", "kind": "移行", "fn": ["FN-044"], "migration": ["MIG-01", "MIG-02", "MIG-03", "MIG-04"],
                  "patterns": [{"id": "P1", "name": "全件", "steps": ["流す"], "expected": ["差 0"]}]}]}


def data(**over):
    d = {"migration-plan": PLAN, "migration-mapping": MAPPING, "migration-tools": TOOLS, "_entities": ENTS, "test-plan": TESTPLAN,
         "integration-tests": ITS}
    d.update(over)
    return d


def codes(res, level=None):
    return [m for lv, c, m in res if c == "Z5" and (level is None or lv == level)]


# ---------------------------------------------------------------- 検査（Z5）
def test_そろった移行設計は_Z5_が何も言わない():
    assert codes(MD.check(DESIGN, data())) == []
    assert codes(pd.check("migdesign", DESIGN, None, pd.load_checklist(ROOT, "migdesign"), data())) == []


def test_原本が無いのは設計に入った後だけ言い_release_spec_ではエラー():
    assert MD.check(None, data(), exists=False) == []
    assert codes(MD.check(None, data(), exists=False, design_started=True), "warn")
    assert codes(graded(MD.check(None, data(), "spec", exists=False), "spec"), "error")


def test_移行計画のデータの行を受け持つまとまりが無ければ言い_知らない_ID_はエラー():
    d = copy.deepcopy(DESIGN)
    d["sets"][1]["plan"] = "MP-09"
    d["sets"][1]["entities"] = ["EN-009"]
    d["tools"][1]["rules"] = ["MR-09"]
    msgs = codes(MD.check(d, data()))
    assert any("受注の取引" in m and "受け持つ移行のまとまりが無い" in m for m in msgs)
    errs = codes(MD.check(d, data()), "error")
    assert any("MP-09" in m for m in errs) and any("EN-009" in m for m in errs) and any("MR-09" in m for m in errs)
    noid = copy.deepcopy(PLAN)
    noid["data"] = [{"name": "医療機関のマスタ"}]
    assert any("ID（MP-NN）が無い" in m for m in codes(MD.check(DESIGN, data(**{"migration-plan": noid}))))


def test_まとまりごとに抽出_変換_投入_照合のツールがそろう():
    d = copy.deepcopy(DESIGN)
    d["tools"] = [t for t in d["tools"] if t["kind"] != "照合"]
    d["steps"][2]["tools"] = []
    d["verify"][0]["tool"] = ""
    assert any("照合のツールが無い" in m for m in codes(MD.check(d, data())))
    d["tools"][0]["kind"] = "取り出し"
    assert any("役割が" in m for m in codes(MD.check(d, data()), "error"))


def test_対応表は行き先か対応しない理由を持ち_属性はエンティティにあるものを指す():
    m = copy.deepcopy(MAPPING)
    m["items"][1].pop("unmapped")
    m["items"][2]["attr"] = "order_number"
    res = MD.check(DESIGN, data(**{"migration-mapping": m}))
    assert any("MAP-002" in x and "対応しない理由" in x for x in codes(res))
    assert any("MAP-003" in x and "order_number" in x for x in codes(res, "error"))
    assert any("必須の属性 order_no" in x for x in codes(res))   # 受注番号の行が無くなった
    assert any("対応表の原本" in x for x in codes(MD.check(DESIGN, data(**{"migration-mapping": None}))))


def test_対応表と移行ツールの設計の文に_ID_を書けば言う():
    m = copy.deepcopy(MAPPING)
    m["items"][2]["rule"] = "MAP-001 と同じ"
    t = copy.deepcopy(TOOLS)
    t["items"][1]["trigger"] = "MIG-01 の後に起動する"
    msgs = codes(MD.check(DESIGN, data(**{"migration-mapping": m, "migration-tools": t})), "warn")
    assert any("MAP-003" in x and "ID がある" in x for x in msgs) and any("「変換」" in x and "ID がある" in x for x in msgs)
    assert not any("ID がある" in x for x in codes(MD.check(DESIGN, data())))


def test_必須の属性の欠けはエンティティごとに_1_度だけ言う():
    d = copy.deepcopy(DESIGN)
    d["sets"].append({"id": "MS-03", "name": "保管用の受注", "plan": "MP-02", "count": "720 万", "entities": ["EN-001"], "load": "追加"})
    for t in d["tools"]:
        t["sets"].append("MS-03")
    m = copy.deepcopy(MAPPING)
    m["items"] = [x for x in m["items"] if x["id"] != "MAP-003"]
    msgs = [x for x in codes(MD.check(d, data(**{"migration-mapping": m}))) if "必須の属性" in x]
    assert len(msgs) == 1


def test_移行ツールの設計はツールごとにそろい_知らないツールはエラー():
    t = copy.deepcopy(TOOLS)
    t["items"][0].pop("rerun")
    t["items"].append({"id": "MIG-09", "process": ["x"]})
    res = MD.check(DESIGN, data(**{"migration-tools": t}))
    assert any("やり直し" in x for x in codes(res)) and any("MIG-09" in x for x in codes(res, "error"))
    t["items"] = t["items"][1:3]
    assert any("設計（移行ツール詳細設計書の元）が無い" in x for x in codes(MD.check(DESIGN, data(**{"migration-tools": t}))))


def test_移行のテストは全体テスト計画の段と結合テストのシナリオに置く():
    assert any("移行リハーサルが無い" in x for x in codes(MD.check(DESIGN, data(**{"test-plan": {"levels": [{"name": "結合テスト"}]}}))))
    assert any("件数・金額" in x for x in codes(MD.check(DESIGN, data(**{"test-plan": {"levels": [{"name": "移行リハーサル", "exit": "通る"}]}}))))
    its = copy.deepcopy(ITS)
    its["items"][0]["migration"] = ["MIG-01", "MIG-07"]
    res = MD.check(DESIGN, data(**{"integration-tests": its}))
    assert any("MIG-07" in x for x in codes(res, "error"))
    assert any("投入" in x and "結合テストのシナリオが無い" in x for x in codes(res))


def test_方式とリハーサルの回数が移行計画と違えば言う():
    d = copy.deepcopy(DESIGN)
    d["policy"]["approach"] = "段階"
    d["rehearsals"]["count"] = 3
    msgs = codes(MD.check(d, data()), "warn")
    assert any("段階" in x and "一括" in x for x in msgs) and any("3 回" in x for x in msgs)


# ---------------------------------------------------------------- 節（文＋表）
def test_節は文と表で_まとまりは移行計画の名前_全部のまとまりは短く書く():
    def table(rows):
        return "<table>" + "".join("<tr>" + "".join(f"<td>{v}</td>" for v in r.values()) + "</tr>" for r in rows) + "</table>"
    out = pd.section_html("migdesign", DESIGN, H.escape, table, figure=lambda k: f'<figure data-k="{k}"></figure>', data=data())
    text = re.sub(r"<[^>]+>", " ", out)
    for key in ("sets", "rules", "codes", "tools", "verify", "fallback", "unmapped", "yaml", "migration"):
        assert key not in text, key
    assert "医療機関のマスタ" in text and "全部（2 のまとまり）" not in text   # まとまりが 2 つなら名前を並べる
    assert '<figure data-k="mig_tools">' in out and "…" not in text
    rows = MD.derived("_md_entities", DESIGN, data())
    assert {r["_entity"]: (r["_rows"], r["_unmapped"]) for r in rows} == {"医療機関": ("1 行", "無し"), "受注": ("3 行", "無し")}
    d = copy.deepcopy(DESIGN)
    d["sets"].append({"id": "MS-03", "name": "売掛", "plan": "MP-02", "count": "1", "entities": [], "note": "設計中"})
    for t in d["tools"]:
        t["sets"].append("MS-03")
    assert MD.derived("_md_tools", d, data())[0]["_sets"] == "全部（3 のまとまり）"


def test_移行ツールの図は役割の順に並び_原本が無ければ理由を出す():
    svg = dg.render_figure("mig_tools", {"migration-design": DESIGN}, doc_id="DOC-D04")
    assert "fig-missing" not in svg and "<svg" in svg and "…" not in svg
    labels = re.findall(r">([^<>]+)</t", svg)
    assert labels.index("抽出") < labels.index("変換") < labels.index("投入") and "照合" in labels   # 照合のツールは下の段
    assert "fig-missing" in dg.render_figure("mig_tools", {}, doc_id="DOC-D04")


# ---------------------------------------------------------------- 目録・WBS・Excel
def test_目録は基本設計に移行設計書と対応表_詳細設計に移行ツール詳細設計書を置き_移行計画書から受ける():
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    docs = {d["id"]: d for d in cat["documents"]}
    assert docs["DOC-D04"]["phase"] == "基本設計" and set(docs["DOC-D04"]["formats"]) == {"html", "pptx"}
    assert docs["DOC-D10"]["xlsx"] == "design" and [p["view"] for p in docs["DOC-D10"]["parts"]] == ["mig_map", "mig_unmapped"]
    assert docs["DOC-D27"]["each"]["of"] == "migration_tools" and docs["DOC-D27"]["phase"] == "詳細設計"
    assert any(f["to"] == "DOC-D04" for f in docs["DOC-P03"]["feeds"])
    assert {"migration-design.yaml", "migration-mapping.yaml", "migration-tools.yaml"} <= set(cat["layout"]["docs/02-design"]["08-migration"])
    secs = [k for p in docs["DOC-D04"]["parts"] for k in p["sections"]]
    assert secs == [s["key"] for s in MD.SECTIONS]


def _case(tmp_path):
    from test_render import make
    files = {MD.FILE: yaml.safe_dump(DESIGN, allow_unicode=True), MD.MAP_FILE: yaml.safe_dump(MAPPING, allow_unicode=True),
             MD.TOOLS_FILE: yaml.safe_dump(TOOLS, allow_unicode=True), MD.PLAN_FILE: yaml.safe_dump(PLAN, allow_unicode=True)}
    for eid, e in ENTS.items():
        files[f"specs/design/main/entities/{eid}.yaml"] = yaml.safe_dump(e, allow_unicode=True)
    return make(tmp_path, files)


def test_対応表と移行ツール詳細設計書の_Excel(tmp_path):
    pytest.importorskip("openpyxl")
    from openpyxl import load_workbook
    root = _case(tmp_path)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    m = DB.Model(root, cat, {"business": "main"})
    cols, rows, _ = DB.view_rows(m, "mig_map")
    assert len(rows) == 5 and [c[0] for c in cols][-1] == "ID"
    r = next(r for r in rows if r[-1] == "MAP-001")
    assert r[4] == "医療機関" and r[5] == "医療機関コード（customer_code）"
    assert [x[-1] for x in DB.view_rows(m, "mig_unmapped")[1]] == ["MAP-002"]
    assert next(r for r in rows if r[-1] == "MAP-005")[6] == "読み替え（受注の状態）"   # ルールとコードは ID でなく名前で付く
    assert m.name("MIG-02") == "変換" and m.file_of("MIG-02").endswith("移行ツール詳細設計書/MIG-02_変換.xlsx")
    d = next(x for x in cat["documents"] if x["id"] == "DOC-D27")
    files, warns = DB.build_each(m, d, tmp_path / "out", "2026-12-20", "v1案")
    assert warns == [] and len(files) == 4
    wb = load_workbook(tmp_path / "out" / files[1])
    assert [ws.title for ws in wb.worksheets][1:8] == ["1.概要", "2.入力", "3.処理", "4.出力", "5.変換のルールと読み替え", "6.エラーとやり直し", "7.照合"]
    assert wb["表紙"].freeze_panes == "A2"   # 表紙は文書の名前の行を固定する（目次が長い表紙で E6 にならない）
    flat = [str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None]
    assert "名前の揺れの寄せ" in flat and "受注の状態" in flat and not any(".yaml" in v for v in flat)


def test_移行ツール詳細設計書だけが使う原本も_どの文書にも入らない_YAML_に出さない(tmp_path):
    """migration-tools.yaml は 1 ツール 1 ファイルの移行ツール詳細設計書（each）だけが使う。章の原本でなくても孤立にしない。"""
    pytest.importorskip("openpyxl")
    import render
    root = _case(tmp_path)
    out = tmp_path / "deliverables"
    res = render.render(root, out, today="2026-12-20")
    assert MD.TOOLS_FILE not in res["orphans"]
    assert any(f.endswith(".xlsx") and "移行ツール詳細設計書/" in f for f in dict(res["documents"]).get("DOC-D27", []))
    trace = (out / "_trace.html").read_text(encoding="utf-8")
    listed = trace[trace.index('id="orphans"'):]
    assert "migration-tools.yaml" not in listed[:listed.index("</ul>") if "</ul>" in listed else 200]


def test_移行ツールの設計を章に出しても見出しに_YAML_の項目名を出さない(tmp_path):
    """meta.renders_to が移行設計書の章を指すと、その章に表で出る。見出し・項目の見出し・入れ子の表の題は人の読む名前にする。"""
    pytest.importorskip("openpyxl")
    import render
    root = _case(tmp_path)
    tools = dict(TOOLS, meta={"title": "移行ツールの設計", "renders_to": [{"doc": "DOC-D04", "part": "3"}]})
    (root / MD.TOOLS_FILE).write_text(yaml.safe_dump(tools, allow_unicode=True), encoding="utf-8")
    out = tmp_path / "deliverables"
    render.render(root, out, today="2026-12-20")
    html = next(out.rglob("DOC-D04*.html")).read_text(encoding="utf-8")
    heads = re.findall(r'<th[^>]*>([^<]*)</th>|<dt>([^<]*)</dt>|data-label="([^"]*)"|class="sub-title">([^<]*)<', html)
    heads = {H.unescape(x) for t in heads for x in t if x}
    assert {"入力", "出力", "処理の手順", "やり直し"} <= heads
    assert [h for h in heads if re.search(r"input|output|process|errors|rerun|verify|業務フロー", h)] == []
    assert render.LABELS["process"] == "業務フロー"   # 他の原本の見出しは変わらない


def test_WBS_の行に移行設計_移行ツール_移行のリハーサルが出る(tmp_path):
    root = _case(tmp_path)
    plan = {"team": [{"role": "開発側の設計チーム", "who": "SH-01"}],
            "schedule": [{"wbs": "1", "label": "設計", "start": "2027-06-01", "end": "2027-07-31"},
                         {"wbs": "2", "label": "実装", "start": "2027-08-01", "end": "2027-09-30"},
                         {"wbs": "3", "label": "移行", "start": "2027-10-01", "end": "2027-12-31"}]}
    assert W.kinds_of_name("移行") == ["移行"] and W.kinds_of_name("移行の設計") == ["基本設計", "詳細設計"]
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    rows, _, _ = W.proposals(root, plan, cat, "design")
    keys = {r["key"]: r for r in rows}
    assert keys["bd:DOC-D04"]["task"] == "移行設計" and "bd:DOC-D10" in keys
    assert keys["dd:MIG-01"]["deliverable"] == "移行ツール詳細設計書（読み込み）" and keys["impl:MIG-04"]["deliverable"] == "照合"
    assert [keys[k]["deliverable"] for k in ("mig:R1", "mig:R2")] == ["1 回目", "2 回目"] and keys["mig:R1"]["phase"] == "3"
    req, _, _ = W.proposals(root, plan, cat, "req")
    assert any(r["key"] == "impl:MIG" for r in req)


def test_スライドは崩れず_記載事項を残り_0_で受け持ち_移行ツールの図を描く(tmp_path):
    pytest.importorskip("pptx")
    import render_slides as rs
    from pptx import Presentation
    root = _case(tmp_path)
    res = rs.build(root, tmp_path / "out" / "d04.pptx", rs.SLIDES_DIR / "d04.yaml", office_fit="off")
    assert res["issues"] == [], res["issues"][:3]
    assert res["coverage"]["migration-design.yaml"]["missing"] == []
    prs = Presentation(res["path"])
    assert rs.toc_mismatches(prs) == [] and {w["slide"] for w in rs.bare_slides(prs)} <= {n for n, _ in res["points"]["empty"]}
    names = {sh.name.split(":")[0] for s in prs.slides for sh in s.shapes}
    assert {"移行ツールの段", "照合のツール"} <= names
    texts = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
    cells = " ".join(c.text for s in prs.slides for sh in s.shapes if sh.has_table for r in sh.table.rows for c in r.cells)
    assert "…" not in texts + cells and ".yaml" not in texts + cells
    assert "医療機関のマスタ" in cells and "MIG-" not in cells   # ID だけの列はスライドに出さない
