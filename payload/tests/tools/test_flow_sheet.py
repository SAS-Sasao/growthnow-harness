import pathlib

import pytest
import yaml
from openpyxl import load_workbook

import diagrams as dg
import flow_sheet as fs

ROOT = pathlib.Path(__file__).resolve().parents[2]


def _sample() -> dict:
    y = yaml.safe_load((ROOT / "templates/slides/sample-flow.yaml").read_text(encoding="utf-8"))
    return {"business-requirements": {"processes": y["processes"]}, "stakeholders": {"items": y["stakeholders"]}}


def test_業務の並びは_next_process_を辿る():
    data = _sample()
    ps = data["business-requirements"]["processes"]
    ps.reverse()   # 書いた順を逆にしても、つながりの順に並ぶ
    assert [b["id"] for b in fs.process_order(data)] == ["BP-S0", "BP-S1", "BP-S2"]


def test_業務一覧と全体業務フローの_2_シートを作る(tmp_path):
    p = tmp_path / "r01.xlsx"
    assert fs.build(_sample(), p, "2026-12-19") == []
    wb = load_workbook(p, rich_text=True)
    assert wb.sheetnames[:2] == ["業務一覧", "全体業務フロー"]
    ls = wb["業務一覧"]
    heads = [c.value for c in ls[1]]
    assert heads[0] == "業務" and heads[-1] == "ID"                  # 名前が主、ID は右の列
    assert ls.cell(row=3, column=1).value == "受注登録（見本）" and ls.cell(row=3, column=10).value == "BP-S1"
    assert ls.cell(row=3, column=7).value == 2                       # 分岐の数
    assert ls.cell(row=3, column=9).value == "出荷（見本）"           # 次の業務は名前
    fw = wb["全体業務フロー"]
    head = [str(c.value) for c in fw[1]]
    assert head[:2] == ["業務", "業務の区分"] and head[-2:] == ["手段", "次へ／分岐の行き先"]   # 問合せの ID の列は無い
    assert any(h.startswith("営業事務") for h in head) and not any("SH-" in h for h in head)   # 人は呼び名だけ（ID を出さない）
    vals = [str(c.value) for row in fw.iter_rows(min_row=2) for c in row if c.value is not None]
    assert "▶ 開始: FAX で注文が届く" in vals and "◇ 承認するか" in vals and "受注を入れる" in vals
    assert "■ 終了: 受注を断る" in vals
    assert any("承認しない → 受注を断る" in v for v in vals)           # 分岐の行き先は名前
    assert any(v.startswith("次の業務へ: 出荷") for v in vals)
    assert not any(v.startswith("手順") or v.startswith("BP-S") for v in vals)   # 番号・ID だけのセルは無い
    assert any(str(r).startswith("A") for r in fw.merged_cells.ranges)            # 業務の列は結合して帯
    assert fw.page_setup.orientation == "portrait" and fw.print_title_rows.replace("$", "") == "1:1"
    assert str(fw.page_setup.paperSize) == str(fw.PAPERSIZE_A3)


def test_全体業務フローは手順の少ない人とシステムの列をまとめ_未決は札で出す(tmp_path):
    import copy
    data = copy.deepcopy(_sample())
    br = data["business-requirements"]["processes"]
    sh = data["stakeholders"]["items"]
    steps = br[0]["flow"]["steps"]
    for i in range(6):   # 手順 1 つだけの社内の人を 6 人足す
        sh.append({"id": f"SH-9{i}", "role": f"担当{i}", "dept": "営業部", "side": "発注元"})
        steps.insert(1, {"id": f"SX{i}", "kind": "task", "actor": f"SH-9{i}", "means": "manual", "step": f"確かめる{i}",
                         "phase": steps[0].get("phase")})
    data["inquiries"] = {"items": [{"id": "INQ-901", "status": "未回答"}]}
    steps[0]["inquiry"] = ["INQ-901"]
    p = tmp_path / "g.xlsx"
    assert fs.build(data, p, "2026-12-19") == []
    fw = load_workbook(p, rich_text=True)["全体業務フロー"]
    head = [str(c.value) for c in fw[1]]
    lanes = head[2:-2]
    assert len(lanes) <= fs.MAX_LANES and any(h.startswith("その他の社内") for h in head)
    vals = [str(c.value) for row in fw.iter_rows(min_row=2) for c in row if c.value is not None]
    assert any("確かめる0" in v and "担当0" in v for v in vals)          # まとめた列の箱に呼び名
    assert any(v.startswith("［未決］") for v in vals)                    # 答えの出ていない問合せは札
    assert not any("INQ-" in v for v in vals)                             # 問合せの ID は出さない


def test_processes_が無ければ作らない(tmp_path):
    w = fs.build({}, tmp_path / "x.xlsx", "2026-12-19")
    assert w and "業務の一覧" in w[0] and ".yaml" not in w[0] and not (tmp_path / "x.xlsx").exists()


@pytest.mark.needs_trial
def test_試しの原本で作れる(tmp_path):
    root = pathlib.Path.home() / "growthnow-trial-app"
    if not root.exists():
        pytest.skip("試しの原本が無い")
    assert fs.build(dg.load_data(root), tmp_path / "t.xlsx", "2026-12-19") == []
    wb = load_workbook(tmp_path / "t.xlsx")
    assert wb["業務一覧"].max_row >= 10


def test_render_は業務要件定義書の_xlsx_に全体業務フローを入れる(tmp_path):
    import shutil

    import render
    root = tmp_path
    (root / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    (root / "docs").mkdir()
    shutil.copy(ROOT / "docs/documents.yaml", root / "docs/documents.yaml")
    shutil.copy(ROOT / "tests/tools/fixtures/lists.yaml", root / "docs/lists.yaml")
    y = yaml.safe_load((ROOT / "templates/slides/sample-flow.yaml").read_text(encoding="utf-8"))
    br = root / "docs/01-requirements/02-business/business-requirements.yaml"
    br.parent.mkdir(parents=True)
    br.write_text(yaml.safe_dump({"processes": y["processes"]}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (br.parent / "stakeholders.yaml").write_text(yaml.safe_dump({"items": y["stakeholders"]}, allow_unicode=True),
                                                 encoding="utf-8")
    out = root / "deliverables"
    render.render(root, out, today="2026-12-19", slides="plan", office_fit="off")   # スライドは作らない（置き場所だけ）
    xs = [p for p in out.rglob("DOC-R01_*.xlsx")]
    assert len(xs) == 1
    assert load_workbook(xs[0]).sheetnames[:2] == ["業務一覧", "全体業務フロー"]


def test_Excel_のセルに_YAML_と人の_ID_を出さない(tmp_path):
    import re
    datas = [_sample()]
    trial = pathlib.Path.home() / "growthnow-trial-app"
    if trial.exists():
        datas.append(dg.load_data(trial))
    for i, data in enumerate(datas):
        p = tmp_path / f"x{i}.xlsx"
        assert fs.build(data, p, "2026-12-19") == []
        wb = load_workbook(p, rich_text=True)
        for ws in wb.worksheets:
            for row in ws.iter_rows():
                for c in row:
                    v = str(c.value or "")
                    assert ".yaml" not in v and not re.search(r"SH-\d", v), (ws.title, c.coordinate, v)
                    assert "next_process" not in v and "原本" not in v, (ws.title, c.coordinate, v)
                    if i and ws.title in ("業務一覧", "全体業務フロー") and ws.cell(row=1, column=c.column).value not in ("ID", "未決・問合せ"):
                        assert not re.search(r"\b(?:FN|BR|AR|INQ|RFP|Q)-\d", v), (ws.title, c.coordinate, v)   # 文に ID を出さない
