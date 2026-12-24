"""生成 → 手で直した文書・問合せの回答・議事録・レビュー指摘表の取り込み → 作り直し、の往復（backlog 123）。

小さな案件を 1 周させる。置き場所は LAYOUTS に書き、前の構成（current）と新しい構成（new）で同じ手順を回す。
new は構成を切り替える PR で、new_inbox（文書のディレクトリの _取込/）は受け口を足す PR で通す。
"""
import dataclasses
import datetime as dt
import hashlib
import pathlib
import shutil

import doc_import as di
import intake as IK
import openpyxl
import pytest
import relayout_case as C
import render
import review_sheet as RS
import site_links
import spec_check
import visual_check as V
import yaml
from test_doc_import import edit_pptx
from test_review_sheet import PLAN_YAML, _fill, _log


@dataclasses.dataclass(frozen=True)
class Layout:
    """deliverables/ からの置き場所。"""
    templates: dict[str, str]   # 文書 ID → 雛形の置き場所
    received: dict[str, str]    # 文書 ID → 取り込んだ台帳の置き場所
    summary: str                # 全シート集計
    inbox: dict[str, str]       # 手で直した文書・台帳を置く場所（文書 ID → 場所）


R01 = "20-要件定義/DOC-R01_業務要件定義書"
R02 = "20-要件定義/DOC-R02_システム要件定義書"
D11 = "30-設計/DOC-D11_機能一覧"
P11 = "10-PJ管理/DOC-P11_問合せ一覧"
NAME = "DOC-P15_レビュー指摘の集計.xlsx"
NEW_REVIEW = {"DOC-R01": f"{R01}/_レビュー", "DOC-R02": f"{R02}/_レビュー"}
NEW = Layout(templates={k: f"{v}/雛形" for k, v in NEW_REVIEW.items()}, received=NEW_REVIEW,
             summary=f"10-PJ管理/DOC-P15_レビュー指摘表/_集計/{NAME}",
             inbox={"DOC-R01": "_incoming", "DOC-D11": "_incoming", "DOC-P11": "_incoming/inquiries",
                    "review:DOC-R01": "_incoming/review", "review:DOC-R02": "_incoming/review"})
LAYOUTS = {
    "current": Layout(templates={"DOC-R01": "10-pm/_review/雛形", "DOC-R02": "10-pm/_review/雛形"},
                      received={"DOC-R01": "10-pm/_review/取り込んだ台帳", "DOC-R02": "10-pm/_review/取り込んだ台帳"},
                      summary=f"10-pm/_review/{NAME}", inbox=NEW.inbox),
    "new": NEW,
    "new_inbox": dataclasses.replace(NEW, inbox={"DOC-R01": f"{R01}/_取込", "DOC-D11": "_incoming", "DOC-P11": f"{P11}/_取込",
                                                 "review:DOC-R01": f"{R01}/_取込", "review:DOC-R02": "_incoming/review"}),
}

REQ = "docs/01-requirements"
SOURCES = {
    **{k: C.SOURCES[k] for k in ("project.yaml", f"{REQ}/02-business/business-requirements.yaml",
                                 "docs/02-design/01-functions/functions.yaml")},
    f"{REQ}/shared/inquiries.yaml": """
        meta: {title: 問合せ一覧, renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]}
        items:
          - id: INQ-001
            question: 受注の締めは何時か
            status: 回答待ち
            blocks: [FN-001]
            stage: 要件
            due: TBD
    """,
    f"{REQ}/02-business/stakeholders.yaml": """
        meta: {title: 関係者, renders_to: [{doc: DOC-R01, part: "2"}]}
        items:
          - {id: SH-01, role: 営業事務, label: 営業事務}
          - {id: SH-06, role: 情報システム部（発注の窓口）, abbr: 情シス}
          - {id: SH-16, role: 開発側の PM}
          - {id: SH-17, role: 要件定義チーム}
    """,
    f"{REQ}/03-system/functional-requirements.yaml": """
        meta: {title: 機能要件, renders_to: [{doc: DOC-R02, part: "2"}]}
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001], inquiry: [INQ-001]}
    """,
    f"{REQ}/04-plan/plan.yaml": PLAN_YAML,
    f"{REQ}/04-plan/risks.yaml": C.SOURCES[f"{REQ}/04-plan/risks.yaml"],
    # 取り込みは行を末に足すので、空でない並びにする
    f"{REQ}/00-input/intake.yaml": """
        meta: {title: 取り込みの記録}
        items:
          - {id: IN-001, kind: 前提, sort: 内容, text: 医療機器の卸, source: [RFP-001]}
    """,
    "docs/00-project/decisions.yaml": """
        meta: {title: 決定の記録, renders_to: [{doc: DOC-P14, part: "1"}]}
        items:
          - id: DC-001
            decision: 範囲を決める
            decided_on: "2027-01-10"
            decided_by: ステアリング会議
            basis: [INQ-001]
            affects: [FN-001]
            supersedes: []
    """,
}
MINUTES = """# 要件定義の定例 議事録

- 日時: 2027-02-05 15:00〜16:00
- 出席: 情シス、開発側の PM

## 決定
- 受注の締めは 17 時とする（INQ-001）
"""


def doc_file(out: pathlib.Path, did: str, ext: str) -> pathlib.Path:
    """生成した文書の 1 つ（_ で始まるフォルダの中は見ない）。"""
    hits = [p for p in out.rglob(f"{did}_*.{ext}") if p.is_file() and not any(x.startswith("_") for x in p.relative_to(out).parts)]
    assert len(hits) == 1, (did, ext, hits)
    return hits[0]


def digest(base: pathlib.Path, part: str) -> dict[str, str]:
    """名前に part を含むディレクトリの下の全部のファイルの指紋。"""
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in base.rglob("*") if p.is_file() and part in p.relative_to(base).parts[:-1]}


def review_digest(base: pathlib.Path) -> dict[str, str]:
    return {**digest(base, "_review"), **digest(base, "_レビュー"), **digest(base, "_集計"), **digest(base, "_incoming")}


def spec_errors(root: pathlib.Path) -> set[tuple[str, str]]:
    return {(i["code"], i["where"]) for i in spec_check.run(root, None, False).items if i["level"] == "error"}


def yaml_of(root: pathlib.Path, rel: str) -> dict:
    return yaml.safe_load((root / rel).read_text(encoding="utf-8"))


def rows_of(n: int) -> list[dict]:
    return [{"no": i + 1, "round": 1, "by": "情シス", "where": "3-1 BR-001", "what": f"指摘 {i + 1}", "status": "対応中",
             "answer": "直す", "handler": "要件定義チーム"} for i in range(n)]


HEAD = {"reviewers": ["情シス"], "handlers": ["要件定義チーム"], "raised": "2027-04-13", "reviewed": "2027-04-12"}
# 指摘の回が「レビューの記録」の客先の回を指していないと、社内と客先の振り分けができず取り込めない（RV16）
LOG = [{"round": 1, "rtype": "客先", "person": "情シス", "work": "レビュー", "date": "2027-04-12"}]


@pytest.mark.parametrize("layout", [
    "current",
    pytest.param("new", marks=pytest.mark.xfail(strict=True, reason="backlog 123: PR-3 で通す")),
    pytest.param("new_inbox", marks=pytest.mark.xfail(strict=True, reason="backlog 123（定義の 2 章の D）: PR-4 で通す")),
])
def test_生成から取り込みの往復(tmp_path, layout):
    lay = LAYOUTS[layout]
    root = C.make(tmp_path / "case", SOURCES)
    out = root / "deliverables"
    inbox = {k: out / v for k, v in lay.inbox.items()}

    # 1 生成
    res = render.render(root, out, office_fit="off")
    assert res["errors"] == [], res["errors"]
    assert render.check(root, out) == []
    templates = {did: out / d / f"DOC-P15_レビュー指摘表_{doc_file(out, did, 'html').stem}.xlsx" for did, d in lay.templates.items()}
    for did, t in templates.items():
        assert t.is_file(), (did, C.tree(out))
    assert not [p for p in out.rglob("DOC-P15_レビュー指摘表_DOC-P11_*")]
    before_errors = spec_errors(root)

    # 2 手で直した文書（PowerPoint と Excel）
    pptx, xlsx = doc_file(out, "DOC-R01", "pptx"), doc_file(out, "DOC-D11", "xlsx")
    for k in ("DOC-R01", "DOC-D11"):
        inbox[k].mkdir(parents=True, exist_ok=True)
    assert edit_pptx(pptx, inbox["DOC-R01"] / pptx.name, "受注の登録に時間がかかる", "受注の登録に手間がかかる") >= 1
    wb = openpyxl.load_workbook(xlsx)
    hit = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value == "受注を作る"]
    assert hit
    hit[0].value = "受注を作成する"
    wb.save(inbox["DOC-D11"] / xlsx.name)
    assert di.main(["--root", str(root), "--apply"]) == 0
    assert "受注の登録に手間がかかる" in (root / f"{REQ}/02-business/business-requirements.yaml").read_text(encoding="utf-8")
    assert "受注を作成する" in (root / "docs/02-design/01-functions/functions.yaml").read_text(encoding="utf-8")
    done = out / "_incoming/done"
    assert {pptx.name, xlsx.name} <= {p.name for p in done.rglob("*")}
    assert not (inbox["DOC-R01"] / pptx.name).exists() and not (inbox["DOC-D11"] / xlsx.name).exists()

    # 3 問合せの回答と議事録
    book = doc_file(out, "DOC-P11", "xlsx")
    wb = openpyxl.load_workbook(book)
    ws = wb["問合せ一覧"]
    head = {c.value: c.column for c in ws[1] if c.value}
    row = next(r for r in range(2, ws.max_row + 1) if ws.cell(row=r, column=head["ID"]).value == "INQ-001")
    ws.cell(row=row, column=head["回答"], value="17 時に締める")
    ws.cell(row=row, column=head["回答日"], value=dt.datetime(2027, 2, 3))
    ws.cell(row=row, column=head["回答者"], value="情シス")
    inbox["DOC-P11"].mkdir(parents=True, exist_ok=True)
    wb.save(inbox["DOC-P11"] / book.name)
    minutes = out / "_incoming/minutes/2027-02-05_要件定義の定例.md"
    minutes.parent.mkdir(parents=True, exist_ok=True)
    minutes.write_text(MINUTES, encoding="utf-8")
    assert IK.main(["--root", str(root), "--apply", "--no-render", "--today", "2027-02-06"]) == 0
    inq = next(r for r in yaml_of(root, f"{REQ}/shared/inquiries.yaml")["items"] if r["id"] == "INQ-001")
    assert inq["status"] == "回答済" and inq["answer"]["text"] == "17 時に締める"
    assert not (inbox["DOC-P11"] / book.name).exists() and not minutes.exists()

    # 4 レビュー指摘表
    ledgers = {}
    for did, n in (("DOC-R01", 2), ("DOC-R02", 1)):
        k = f"review:{did}"
        inbox[k].mkdir(parents=True, exist_ok=True)
        ledgers[did] = inbox[k] / templates[did].name
        shutil.copy(templates[did], ledgers[did])
        _fill(ledgers[did], HEAD, rows_of(n))
        _log(ledgers[did], LOG)
    template_bytes = {did: t.read_bytes() for did, t in templates.items()}
    assert RS.main(["check", "--root", str(root), "--today", "2027-04-20"]) == 0
    assert RS.main(["import", "--root", str(root), "--today", "2027-04-20", "--apply", "--no-render"]) == 0
    for did in ("DOC-R01", "DOC-R02"):
        assert (out / lay.received[did] / templates[did].name).is_file(), C.tree(out)
        assert not ledgers[did].exists()
    assert (out / lay.summary).is_file()
    assert {did: t.read_bytes() for did, t in templates.items()} == template_bytes
    steps = {x["task"]: x.get("steps") for x in yaml_of(root, f"{REQ}/04-plan/plan.yaml")["wbs"]["items"]}
    assert any(isinstance(s, dict) and s["step"] == "客先レビュー" for s in steps["業務要件の作成"])
    assert steps["問合せの管理"] == []

    # 5 もう一度生成
    kept = review_digest(out)
    res = render.render(root, out, office_fit="off")
    assert res["errors"] == [], res["errors"]
    assert review_digest(out) == kept
    assert "17 時に締める" in doc_file(out, "DOC-P11", "html").read_text(encoding="utf-8")
    assert "受注の登録に手間がかかる" in doc_file(out, "DOC-R01", "html").read_text(encoding="utf-8")
    assert render.check(root, out) == []

    # 6 2 回目の取り込み（取り込んだ台帳は入れ替わり、増えない）
    ledger = inbox["review:DOC-R01"] / templates["DOC-R01"].name
    shutil.copy(out / lay.received["DOC-R01"] / ledger.name, ledger)
    _fill(ledger, HEAD, rows_of(3))
    assert RS.main(["import", "--root", str(root), "--today", "2027-04-21", "--apply", "--no-render"]) == 0
    assert len(list((out / lay.received["DOC-R01"]).glob("DOC-P15_レビュー指摘表_DOC-R01_*.xlsx"))) == 1
    sheet = openpyxl.load_workbook(out / lay.summary)["成果物ごと"]
    r = next(r for r in range(5, 60) if sheet.cell(row=r, column=2).value == "DOC-R01")
    assert sheet.cell(row=r, column=10).value == 3

    # 7 検査
    render.render(root, out, office_fit="off")
    assert site_links.check(out) == []
    assert spec_errors(root) <= before_errors, spec_errors(root) - before_errors
    if V.soffice() and V.jp_fonts():   # 全部を PDF にすると 10 分かかるので、往復で触った文書だけを見る
        seen = [doc_file(out, "DOC-R01", "pptx"), doc_file(out, "DOC-D11", "xlsx"), doc_file(out, "DOC-P11", "xlsx"), out / lay.summary]
        rep = V.run(root, [str(p) for p in seen], tmp_path / "visual", html=False, engine="libreoffice")
        assert len(rep["files"]) == len(seen)
        fatal = [(f["file"], i) for f in rep["files"] for i in f["issues"] if i["level"] == "fatal"]
        assert not fatal, fatal
