"""成果物定義書（DOC-X04。tools/deliverable_spec.py）: 対象は成果物一覧で「作成する」成果物だけ・中身は目録から組み立てる。"""
import pathlib
import re
import textwrap

import deliverable_spec as DS
import openpyxl
import pytest
import render
import render_forms
import spec_check
import yaml
from pptx import Presentation

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs/documents.yaml"


def make(tmp: pathlib.Path, files: dict[str, str] | None = None) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, project_type: standard, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "docs/lists.yaml").write_text((CATALOG.parent / "lists.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in (files or {}).items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


def catalog(root: pathlib.Path) -> dict:
    return render_forms.load_catalog(root)[0]


TAILOR = {"docs/00-project/tailoring.yaml": """
    items:
      - {doc: DOC-X02, create: 作成しない, reason: 用語は少ないので作らない}
      - {doc: DOC-P01, create: 作成する, decided_on: 2026-12-24}
    """}


def test_対象は作成する成果物だけで_社内向けと補足資料と廃止は載せない(tmp_path):
    cat = catalog(make(tmp_path, TAILOR))
    ids = [d["id"] for d in DS.targets(cat)]
    assert "DOC-X04" in ids and "DOC-X01" in ids and "DOC-P01" in ids
    for gone in ("DOC-X02", "DOC-P90", "DOC-R00-DS", "DOC-R03"):   # 作らない・社内向け・補足資料・廃止
        assert gone not in ids, gone
    n = DS.counts(tmp_path, cat)
    assert n["targets"] == len(ids) and n["excluded"] >= 1
    assert n["unconfirmed"] >= 1   # テーラリングが初期値のままの成果物（人の確定前）を一行で出す


def test_並びは成果物一覧と同じ(tmp_path):
    assert DS.STAGE_ORDER == render.STAGE_ORDER
    cat = catalog(make(tmp_path, TAILOR))
    rows = render.deliverable_rows(tmp_path, cat, {}, {}, "2026-12-24")
    # 要否の欄が空の行（成果物一覧そのもの）は、いつも作る
    listed = [r["id"] for r in rows if r["create"] not in ("作成しない", "ほかで代える") and r["status"] != "廃止"]
    assert [d["id"] for d in DS.targets(cat)] == listed


def test_定義の表は目録から組み立て_道具の場所と原本のファイル名を出さない(tmp_path):
    cat = catalog(make(tmp_path))
    src = DS.Source()
    for d in DS.targets(cat):
        for chapter, what, way, origin in DS.part_rows(src, cat, d):
            assert chapter and what and way and origin, d["id"]
            text = "\n".join((what, way, origin, DS.header_text(d, cat)))
            assert not re.search(r"tools/|templates/|\.ya?ml|\b(meta|key_cols|no_figure)\b", text), (d["id"], text)
    r01 = next(d for d in DS.targets(cat) if d["id"] == "DOC-R01")
    rows = {r[0].split(" ", 1)[0]: r for r in DS.part_rows(src, cat, r01)}
    assert rows["3"][1].startswith("業務の全体の流れ")   # 章の lead
    assert "図「業務フロー（スイムレーン）」" in rows["3"][2] and "この業務で誰が何をし" in rows["3"][2]
    assert "図は使わない" in rows["1"][2] and "表の列" in rows["2"][2].replace("「ステークホルダー」", "")
    d11 = next(d for d in DS.targets(cat) if d["id"] == "DOC-D11")
    assert "処理の概要" in DS.part_rows(src, cat, d11)[0][2]   # 生成器の表の見出し
    d21 = next(d for d in DS.targets(cat) if d["id"] == "DOC-D21")
    assert "機能一覧の 1 行ごとに 1 ファイル" in DS.header_text(d21, cat)
    assert DS.part_rows(src, cat, d21)[0][0] == "全体"


def test_承認する人はフェーズの承認の会議体で_分からなければ未定(tmp_path):
    cat = catalog(make(tmp_path))
    docs = {d["id"]: d for d in DS.targets(cat)}
    phases = {"phases": [{"id": "PH-2", "name": "要件定義", "approver": "ステアリングコミッティ"},
                         {"id": "PH-3", "name": "基本設計", "approver": ""}]}
    ap = DS.phase_approvers(phases)
    assert DS.approver(docs["DOC-R01"], ap) == "ステアリングコミッティ"
    assert DS.approver(docs["DOC-D01"], ap) == "未定"      # 会議体が空
    assert DS.approver(docs["DOC-X04"], ap) == "未定"      # 工程をまたぐ文書
    assert DS.approver({**docs["DOC-D01"], "approver": "発注元の情報システムの責任者"}, ap) == "発注元の情報システムの責任者"
    assert DS.phase_approvers({}) == {}


@pytest.fixture(scope="module")
def rendered(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("defdoc"), {**TAILOR, "docs/00-project/phases.yaml": """
        phases:
          - {id: PH-2, name: 要件定義, approver: ステアリングコミッティ}
        """})
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-24")
    return root, out, res


def deck(out: pathlib.Path) -> Presentation:
    return Presentation(str(next(out.rglob("DOC-X04_*.pptx"))))


def overview_ids(prs) -> list[str]:
    return [sh.table.cell(i, 0).text for sl in prs.slides for sh in sl.shapes if sh.name == DS.OVERVIEW_TABLE
            for i in range(1, len(sh.table.rows)) if sh.table.cell(i, 0).text.startswith("DOC-")]


def test_一覧表の成果物は成果物一覧の作成する成果物と同じ(rendered):
    root, out, res = rendered
    assert not [e for e in res["errors"] if "DOC-X04" in e]
    wb = openpyxl.load_workbook(next(out.glob("DOC-X01_*.xlsx")), read_only=True)
    rows = [[str(c or "") for c in r] for r in wb["成果物一覧"].iter_rows(values_only=True)]
    head = next(r for r in rows if "ID" in r and "作成の要否" in r)
    listed = [r[head.index("ID")] for r in rows if r[head.index("ID")].startswith("DOC-")
              and r[head.index("作成の要否")] not in ("作成しない", "ほかで代える") and r[head.index("状態")] != "廃止"]
    assert overview_ids(deck(out)) == listed and "DOC-X02" not in listed


def test_表紙_一覧表_成果物ごとの定義の表を持つ(rendered):
    _, out, _ = rendered
    texts = []
    for sl in deck(out).slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                texts.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                texts += [c.text for row in sh.table.rows for c in row.cells]
    all_ = "\n".join(texts).replace("\x0b", "")
    assert "成果物定義書" in all_ and "何を書くか" in all_ and "どのように書くか" in all_
    assert "PJ 計画書（DOC-P01）の記載の定義" in all_ and "ステアリングコミッティ" in all_
    assert "作成しない・ほかで代える" in all_ and "人の確定が要る" in all_


def test_spec_check_の_N3_は成果物一覧と定義書の食い違いを止める(rendered):
    root, out, _ = rendered

    def n3():
        rep = spec_check.Report()
        spec_check.check_definition_list(spec_check.Repo(root, rep), rep)
        return [i for i in rep.items if i["code"] == "N3"]
    assert n3() == []
    path = next(out.glob("DOC-X01_*.xlsx"))
    wb = openpyxl.load_workbook(path)
    ws = wb["成果物一覧"]
    head = next(r for r in ws.iter_rows() if any(c.value == "作成の要否" for c in r))
    col = {c.value: c.column for c in head}
    row = next(r for r in ws.iter_rows() if r[col["ID"] - 1].value == "DOC-R01")
    ws.cell(row=row[0].row, column=col["作成の要否"], value="作成しない")
    wb.save(path)
    got = n3()
    assert got and "DOC-R01" in got[0]["msg"]
