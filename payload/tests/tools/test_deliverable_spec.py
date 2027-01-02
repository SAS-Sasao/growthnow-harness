"""成果物定義書（DOC-X04。tools/deliverable_spec.py）: 対象は成果物一覧で「作成する」成果物だけ・中身は目録から組み立てる。"""
import pathlib
import re
import textwrap

import check_levels
import customer_words as CW
import deliverable_paths as DP
import deliverable_spec as DS
import openpyxl
import pj_manage
import pytest
import render
import render_forms
import render_slides
import spec_check
import yaml
from pptx import Presentation

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = ROOT / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない

HOURS_TOTAL = "人・所属ごとの工数の集計"


def make(tmp: pathlib.Path, files: dict[str, str] | None = None) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: 試しの案件, project_type: standard, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    (tmp / "docs/lists.yaml").write_text(LISTS.read_text(encoding="utf-8"), encoding="utf-8")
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


def test_対象は作成する顧客提示の成果物だけで_社内向けと補足資料と廃止は載せない(tmp_path):
    cat = catalog(make(tmp_path, {"docs/00-project/tailoring.yaml": """
        items:
          - {doc: DOC-X02, create: 作成しない, reason: 用語は少ないので作らない}
          - {doc: DOC-P14, show: 内部管理}
        """}))
    ids = [d["id"] for d in DS.targets(cat)]
    assert "DOC-X04" in ids and "DOC-X01" in ids and "DOC-P01" in ids
    for gone in ("DOC-X02", "DOC-P14", "DOC-P90", "DOC-R00-DS", "DOC-R03"):   # 作らない・内部管理・社内向け・補足資料・廃止
        assert gone not in ids, gone


def test_並びは成果物一覧と同じ(tmp_path):
    assert DS.STAGE_ORDER == render.STAGE_ORDER
    cat = catalog(make(tmp_path, TAILOR))
    rows = render.deliverable_rows(tmp_path, cat, {}, {}, "2026-12-24")
    # 要否の欄が空の行（成果物一覧そのもの）は、いつも作る
    listed = [r["id"] for r in rows if r["create"] not in ("作成しない", "ほかで代える") and r["show"] != "内部管理"
              and r["status"] != "廃止"]
    assert [d["id"] for d in DS.targets(cat)] == listed


@pytest.mark.listing
def test_汎用版の定義は目録の全成果物の全章にあり_道具の名前や図表の形の説明を書かない(tmp_path):
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    for d in DS.documents(cat):
        if not DS.listed(d) or d.get("status") == "廃止":
            continue
        mine = defs.get(d["id"])
        assert mine and mine["grain"], d["id"]
        chapters = [str(p["part"]) for p in d.get("parts") or []]
        assert not [c for c in chapters if c not in mine["parts"]], d["id"]
        assert mine["parts"], d["id"]
        for key, row in mine["parts"].items():
            assert DS.items_text(row) and row.get("scope"), (d["id"], key)
            assert key.startswith("name:") or key in chapters, (d["id"], key)
            text = DS.items_text(row) + str(row["scope"]) + mine["grain"]
            assert not CW.find(text, definition=True) and not re.search(r"表の列|図「|図で|表で|未定", text), (d["id"], text)


def test_定義の表は章と記載項目と範囲と粒度を出す(tmp_path):
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    docs = {d["id"]: d for d in DS.targets(cat)}
    assert DS.PART_COLS == ["成果物／章", "形式と作成の単位／記載項目", "検収と確認の方法／範囲と粒度"]   # 見出しの行の中身も名前に含める
    rows = {r[0].split(" ", 1)[0]: r for r in DS.part_rows(defs, docs["DOC-R01"])}
    assert rows["3"][0].endswith("業務要件と業務フロー") and "／業務ごとの手順と担当と分岐／" in rows["3"][1] and rows["3"][2]
    d21 = [r[0] for r in DS.part_rows(defs, docs["DOC-D21"])]
    assert d21[0] == "概要" and "処理の手順と業務ルール" in d21
    assert "作成の単位: 機能ごとに 1 ファイル" in DS.block_head(defs, docs["DOC-D21"])[1]


def test_案件の定義は同じ章を差し替え_無い章を足す(tmp_path):
    root = make(tmp_path, {
        DS.DEFAULT_FILE: (ROOT / DS.DEFAULT_FILE).read_text(encoding="utf-8"),
        DS.PROJECT_FILE: """
            documents:
              - id: DOC-R01
                parts:
                  - {part: "5", items: [医療機器の業界の言葉の意味]}
                  - {name: 付録, items: [現行の帳票の見本], scope: 現行の帳票の全部}
            """})
    cat = catalog(root)
    rows = DS.part_rows(DS.definitions(root), next(d for d in DS.targets(cat) if d["id"] == "DOC-R01"))
    by = {r[0]: r for r in rows}   # 名前だけの章を足したので、章の番号は付かない
    term = next(r for r in rows if r[1] == "医療機器の業界の言葉の意味")
    assert term[2] == "この文書で使う言葉" and not term[0][:1].isdigit()   # 書いた項目だけを差し替える
    assert by["付録"][1] == "現行の帳票の見本"


def test_templates_の無い置き場所では道具の側の既定の定義を使う(tmp_path):
    assert "DOC-R01" in DS.definitions(make(tmp_path))   # 雛形集の一時の案件は templates/ を持たない


def test_節を絞った成果物は作る章だけを定義する(tmp_path):
    cat = catalog(make(tmp_path, {"project.yaml": "project: {name: 試し, data_migration: 無}\n"}))
    p03 = next(d for d in DS.targets(cat) if d["id"] == "DOC-P03")
    rows = DS.part_rows(DS.definitions(ROOT), p03)
    assert [r[0] for r in rows] == ["3 切り替え・切り戻し"]


def test_承認する人は常に列を出し_分からなければ未定(tmp_path):
    cat = catalog(make(tmp_path))
    docs = {d["id"]: d for d in DS.targets(cat)}
    ap = DS.phase_approvers({"phases": [{"id": "PH-2", "name": "要件定義", "approver": "ステアリングコミッティ"},
                                        {"id": "PH-3", "name": "基本設計", "approver": ""}]})
    assert DS.approver(docs["DOC-R01"], ap) == "ステアリングコミッティ"
    assert DS.approver(docs["DOC-D01"], ap) == "" and DS.approver(docs["DOC-X01"], ap) == ""
    defs = DS.definitions(ROOT)
    cols, rows, widths = DS.overview(cat, ap, defs, {})
    pcols, prow, _ = DS.pending_rows(cat, ap, defs, {})
    assert cols[-1] == "承認する人" and len(cols) == len(widths) == len(rows[0])
    by = {r[0]: r[-1] for r in [*rows, *prow]}
    assert by["DOC-R01"] == "ステアリングコミッティ" and by["DOC-D01"] == DS.UNKNOWN
    cols2, rows2, _ = DS.overview(cat, {}, defs, {})
    got = {r[0]: r[-1] for r in rows2}
    assert cols2[-1] == "承認する人" and got.pop(DS.DOC_ID) == "発注元の PM"   # 定義書そのものは目録に書いてある
    assert set(got.values()) == {DS.UNKNOWN}


def test_要否を人が決めていない成果物は作成するに数えず_確定待ちにする(tmp_path):
    cat = catalog(make(tmp_path, {"docs/00-project/tailoring.yaml": """
        items:
          - {doc: DOC-P01, create: 作成する, decided_on: 2026-12-24}
          - {doc: DOC-R01, auto: true, create: 作成する}
          - {doc: DOC-X02, create: 作成しない, reason: 用語は少ない}
        """}))
    sure, wait = [d["id"] for d in DS.confirmed(cat)], [d["id"] for d in DS.pending(cat)]
    assert "DOC-P01" in sure and "DOC-X01" in sure and "DOC-X04" in sure and "DOC-R01" not in sure
    assert "DOC-R01" in wait and "DOC-D01" in wait and "DOC-X02" not in wait + sure
    assert not set(sure) & set(wait)


def test_管理文書は納入物と分け_検収の基準でなく会議と頻度と承認を書く(tmp_path):
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    docs = {d["id"]: d for d in DS.targets(cat)}
    for did in ("DOC-P11", "DOC-P12-DS", "DOC-P13-DS", "DOC-P14", "DOC-P15", "DOC-P16"):
        assert DS.kind(defs, docs[did]) == DS.ADMIN, did
        head = "".join(DS.block_head(defs, docs[did]))
        assert all(w in head for w in ("確かめる会議", "頻度", "発注元の承認")) and "検収の基準" not in head, (did, head)
    for did, d in docs.items():
        if DS.kind(defs, d) == DS.DELIVERABLE:
            assert DS.block_head(defs, d)[2].startswith("検収の基準: "), did
    d = docs["DOC-P15"]
    assert HOURS_TOTAL in str(DS.part_rows(defs, d))   # workload is kept in the ledger and shared with the customer
    assert all("発注元と共有する" in str(DS.part_rows(defs, docs[x])) for x in ("DOC-P12-DS", "DOC-P13-DS"))


def test_作成の時期の工程の名前は開発計画と同じ(tmp_path):
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    docs = {d["id"]: d for d in DS.targets(cat)}
    for did, phase in (("DOC-R01", "要件定義"), ("DOC-D03", "基本設計"), ("DOC-D23", "詳細設計"), ("DOC-T04", "詳細設計")):
        assert phase in pj_manage.GENERIC_STAGES
        assert DS.when(defs, docs[did], cat, {phase: "2027-06〜2027-08"}) == f"{phase}の工程（2027-06〜2027-08）", did


def test_章の番号は_番号の無い章が混ざる成果物では付けない(tmp_path):
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    for d in DS.targets(cat):
        names = [r[0] for r in DS.part_rows(defs, d)]
        heads = [bool(re.match(r"[0-9]", x)) for x in names]
        assert all(heads) or not any(heads), (d["id"], names)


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
    prs = deck(out)
    sure = overview_ids(prs)
    wait = set(table_ids(prs, DS.PENDING_TABLE))
    assert set(sure) | wait == set(listed) and "DOC-X02" not in listed and "DOC-X02" not in wait


def test_定義書には作成しない成果物を案でも出さない(rendered):
    """客先と合意する文書には作らないものを並べない（オーナー 2026-12-23）。要否の未決は成果物一覧と N6 に残る。"""
    root, out, _ = rendered
    skipped = {d["id"] for d in DS.pending(catalog(root)) if d not in DS.targets(catalog(root))}
    assert skipped, "案が作成しないの未決の成果物が無いと確かめにならない"
    prs = deck(out)
    assert not skipped & set(table_ids(prs, DS.PENDING_TABLE) + overview_ids(prs))
    assert "作成しない" not in deck_text(out)


def deck_text(out: pathlib.Path) -> str:
    texts = []
    for sl in deck(out).slides:
        for sh in sl.shapes:
            if sh.has_text_frame:
                texts.append(sh.text_frame.text)
            if getattr(sh, "has_table", False) and sh.has_table:
                texts += [c.text for row in sh.table.rows for c in row.cells]
    return "\n".join(texts).replace("\x0b", "")


def test_表紙_一覧表_成果物ごとの定義の表を持ち_社内の事情を出さない(rendered):
    _, out, _ = rendered
    all_ = deck_text(out)
    assert "成果物定義書" in all_ and "記載項目" in all_ and "範囲と粒度" in all_
    assert "DOC-P01\nPJ 計画書" in all_ and "形式: HTML" in all_ and "検収の基準: " in all_ and "ステアリングコミッティ" in all_
    assert "DOC-X02" not in all_   # 決めて作らない成果物は出さない
    for bad in ("人の確定", "初期値のまま", "未定の", "原本", "表の列", "図「", "tailoring"):
        assert bad not in all_, bad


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


def test_spec_check_の_N4_は案件の定義の誤りと抜けを知らせる(tmp_path):
    def n4(files):
        sub = tmp_path / str(len(list(tmp_path.iterdir())))
        sub.mkdir()
        root = make(sub, {
            DS.DEFAULT_FILE: (ROOT / DS.DEFAULT_FILE).read_text(encoding="utf-8"), **files})
        rep = spec_check.Report()
        spec_check.check_definitions(spec_check.Repo(root, rep), rep)
        return [i for i in rep.items if i["code"] == "N4"]
    assert n4({}) == []
    got = n4({DS.PROJECT_FILE: """
        documents:
          - {id: DOC-ZZ9, parts: []}
          - id: DOC-R01
            parts:
              - {part: "99", items: [x]}
              - {items: [y]}
        """})
    text = "".join(i["msg"] for i in got)
    assert len(got) == 3 and "DOC-ZZ9" in text and "99" in text and "name も無い" in text
    got = n4({DS.PROJECT_FILE: """
        documents:
          - {id: DOC-R01, parts: [{part: "5", items: [原本の YAML に書く内容]}]}
        """})
    assert len(got) == 1 and "社内の語" in got[0]["msg"]
    short = """
        documents:
          - {id: DOC-X02, parts: [{part: "1", items: [用語], scope: 全部}]}
        """
    got = n4({DS.DEFAULT_FILE: short})
    assert got and any("DOC-R01" in i["msg"] for i in got)


@pytest.mark.parametrize("where,text", [("purpose", "案件の目的を AI エージェントがそろえる。"),   # 定義で目的を差し替えると、要点でなくこの文が一覧に出る
                                        ("readers", "設計チームの Claude"), ("grain", "AI が 1 件ずつ")])
def test_出来上がった定義書の全文で_目録と定義の_AI_の語を止める(tmp_path, where, text):
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    r01 = next(d for d in cat["documents"] if d.get("id") == "DOC-R01")
    files = {"docs/00-project/tailoring.yaml": "items:\n  - {doc: DOC-R01, create: 作成する, decided_on: 2026-12-24}\n"}   # 読み手は一覧に出る成果物だけ
    if where == "purpose":
        files[DS.PROJECT_FILE] = yaml.safe_dump({"documents": [{"id": "DOC-R01", "purpose": text}]}, allow_unicode=True)
    elif where == "readers":
        r01["readers"] = [{"who": text, "why": "読む"}]
    else:
        files[DS.PROJECT_FILE] = yaml.safe_dump({"documents": [{"id": "DOC-R01", "grain": text}]}, allow_unicode=True)
    root = make(tmp_path, files)
    (root / "docs/documents.yaml").write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
    out = root / DP.OUT / DP.STAGES["X"]
    out.mkdir(parents=True)
    render_slides.build(root, out / "DOC-X04_成果物定義書.pptx", render_slides.mappings()["DOC-X04"])
    rep = spec_check.Report()
    spec_check.check_customer_words(spec_check.Repo(root, rep), rep)
    assert [i for i in rep.items if i["code"] == "N5" and "DOC-X04" in str(i)], rep.items


def table_ids(prs, name) -> list[str]:
    return [sh.table.cell(i, 0).text for sl in prs.slides for sh in sl.shapes if sh.name == name
            for i in range(1, len(sh.table.rows)) if sh.table.cell(i, 0).text.startswith("DOC-")]


def test_定義の枚は複数の成果物を1枚にまとめる(rendered):
    root, out, _ = rendered
    prs = deck(out)
    heads = [[1 for i in range(len(sh.table.rows)) if sh.table.cell(i, 0).text.startswith("DOC-")]
             for sl in prs.slides for sh in sl.shapes if sh.name == DS.PARTS_TABLE]
    assert heads and max(len(h) for h in heads) >= 2
    n = len(DS.targets(catalog(root)))
    assert len(prs.slides) < n, (len(prs.slides), n)   # 前は成果物ごとに 1 枚以上で、枚数が成果物の数を超えていた


def test_確定待ちは別の節に載せ_spec_check_は承認の関門でエラーにする(rendered):
    root, out, _ = rendered
    prs = deck(out)
    wait = table_ids(prs, DS.PENDING_TABLE)
    assert "DOC-R01" in wait and "DOC-P01" not in wait
    assert "DOC-P01" in overview_ids(prs) and "DOC-R01" not in overview_ids(prs)
    assert "作成の要否の確定待ち" in deck_text(out)
    rep = spec_check.Report()
    spec_check.check_definition_decisions(spec_check.Repo(root, rep), rep)
    got = [i for i in rep.items if i["code"] == "N6"]
    assert got and got[0]["level"] == "warn"
    graded = check_levels.grade([dict(i) for i in got], "req", root)
    assert graded[0]["level"] == "error", graded


@pytest.mark.parametrize("did, hours", [("DOC-P15", "と工数"), ("DOC-P18", "変更の影響（期間・費用）")])
def test_指摘表と変更管理台帳は客先と共有する範囲と工数を書く(did, hours):
    mine = DS.definitions(ROOT)[did]
    text = "".join(DS.items_text(r) + str(r.get("scope")) for r in mine["parts"].values())
    assert "客先と共有するのは" in text and hours in text and "社内用" not in text, (did, text)
    assert did != "DOC-P18" or "工数" not in text   # 変更の影響の工数は、客先に渡す本に出さない
    assert mine["kind"] == DS.ADMIN and mine["meeting"] and mine["approval"]


def test_レビュー指摘表は人ごとの工数と集計を書き_目録の概要も同じ形にする(tmp_path):
    cat = catalog(make(tmp_path))
    d = next(d for d in cat["documents"] if d["id"] == "DOC-P15")
    mine = DS.definitions(ROOT)["DOC-P15"]
    text = "".join(DS.items_text(r) + str(r.get("scope")) for r in mine["parts"].values())
    assert "発注元のレビュー者と工数" in text and "開発側の指摘対応者と工数" in text and HOURS_TOTAL in text
    assert "工数" in d["purpose"] and "発注元と開発側" in d["purpose"] and "社内用" not in d["summary"] + d["purpose"]


def test_定義書そのものの承認する人は目録に書いてある(tmp_path):
    cat = catalog(make(tmp_path))
    d = next(d for d in cat["documents"] if d["id"] == DS.DOC_ID)
    assert DS.approver(d, {}) == "発注元の PM"


@pytest.mark.listing
def test_一覧の要点は全成果物にあり_どの列も1行に収まる(tmp_path):
    """行が折り返すと 1 枚に載る数が減り、読む人が頁をめくり続ける。要点を書き忘れた定義もここで止める。"""
    cat = catalog(make(tmp_path))
    defs = DS.definitions(ROOT)
    for d in DS.documents(cat):
        if DS.listed(d) and d.get("status") != "廃止":
            assert 0 < len(DS.entry(defs, d).get("short_purpose") or "") <= 22, \
                f"{d['id']}: templates/standards/deliverable-definitions.yaml の short_purpose（要点の欄）を 1〜22 字で書く"
    _, rows, widths = DS.overview(cat, {}, defs, {})
    ws = render_slides.col_ws(int(render_slides.W - 2 * render_slides.MARGIN), widths, render_slides.MIN_PT)
    for r in rows:
        for cell, w in zip(r, ws):
            assert render_slides.est_lines(cell, w - render_slides.Inches(0.14), render_slides.MIN_PT) == 1, (r[0], cell)


def test_案件で目的だけを差し替えたら_要点でなく差し替えた全文を一覧に出す(tmp_path):
    root = make(tmp_path, {DS.PROJECT_FILE: """
        documents:
          - {id: DOC-R01, purpose: この案件の業務要件を定める。}
          - {id: DOC-R02, purpose: 長い全文を書く。, short_purpose: この案件の要点。}
        """})
    docs = {d["id"]: d for d in DS.targets(catalog(root))}
    defs = DS.definitions(root)
    assert DS.short_purpose(defs, docs["DOC-R01"]) == "この案件の業務要件を定める。"
    assert DS.short_purpose(defs, docs["DOC-R02"]) == "この案件の要点。"


def test_全成果物を作る案件でも一覧は少ない枚で読め_共通の注記は最後の表の下に置く(tmp_path):
    cat = catalog(make(tmp_path))
    items = "".join(f"  - {{doc: {d['id']}, create: 作成する, decided_on: 2026-12-24}}\n" for d in DS.targets(cat)
                    if d["id"] not in (DS.DOC_ID, "DOC-X01"))
    root = make(tmp_path, {"docs/00-project/tailoring.yaml": "items:\n" + items})
    cat = catalog(root)
    render_slides.FRONT[DS.DOC_ID] = {"revisions": render_forms.REVISIONS, "catalog": cat}
    out = tmp_path / "x04.pptx"
    render_slides.build(root, out, render_slides.mappings()[DS.DOC_ID], "off")
    pages = [(sl, sh) for sl in Presentation(str(out)).slides for sh in sl.shapes if sh.name == DS.OVERVIEW_TABLE]
    counts = [len(sh.table.rows) - 1 for _, sh in pages]
    assert sum(counts) == len(DS.confirmed(cat))
    assert len(pages) <= -(-sum(counts) // 12) and min(counts) >= render_slides.MIN_ROWS, counts
    note = DS.COMMON_NOTES[0][:12]
    has = [any(s.has_text_frame and note in s.text_frame.text.replace("\x0b", "") for s in sl.shapes) for sl, _ in pages]
    assert has == [False] * (len(pages) - 1) + [True]
    sl, table = pages[-1]
    box = next(s for s in sl.shapes if s.name == "表の下の注記")
    assert box.top >= table.top + table.height and box.top + box.height <= render_slides.TABLE_ROOM
