"""客先の設計書の 3 か所（モジュール設計書の「構成要素」の列・IF 詳細設計書の取り決めのファイル・API 一覧の HTTP の無い案件の 1 文）。

仕様は specs/design_components.yaml で、表の 1 行が試験 1 件になる。原本は test_design_books.py の見本に欄を足して作る。
"""
import pathlib
import re
import textwrap

import design_books as DB
import pytest
import render
import spec_check
import yaml
from openpyxl import load_workbook
from test_design_books import DESIGN
from test_render import make

HERE = pathlib.Path(__file__).resolve().parent
SPEC = yaml.safe_load((HERE / "specs/design_components.yaml").read_text(encoding="utf-8"))
ARCH = "docs/02-design/00-architecture/architecture.yaml"
MODULES = "docs/02-design/05-modules/modules.yaml"
IFS = "docs/02-design/03-interfaces/interfaces.yaml"
API = "specs/design/main/openapi.yaml"
IF_BOOK = "30-設計/32-詳細設計/DOC-D25_IF詳細設計書/IF-01_倉庫への出荷指示.xlsx"


def dump(data) -> str:
    return yaml.safe_dump(data, allow_unicode=True, sort_keys=False)


def project(containers=None, modules=None, interface=None, http_api=None, ops=True, interfaces=True, kinds=("api", "db")) -> dict:
    """kinds は方式の図の要素。既定はプログラムを置く構成要素が 1 つ（書き忘れの知らせを、ほかの確かめに混ぜない）。"""
    files = dict(DESIGN)
    arch = {"meta": {"title": "方式", "renders_to": [{"doc": "DOC-D01", "part": "1"}]},
            "diagram": {"layers": [{"id": "L1", "name": "アプリ", "components":
                                    [{"id": f"c{k}", "name": f"要素{k}", "kind": x} for k, x in enumerate(kinds, 1)]}], "flows": []},
            "containers": [c if isinstance(c, dict) else {"name": c, "tech": "x", "responsibility": "x"} for c in containers or ["業務の API"]]}
    if http_api is not None:
        arch["http_api"] = http_api
    files[ARCH] = dump(arch)
    rows = []
    for k, c in enumerate(modules if modules is not None else [None], 1):
        row = {"id": f"MD-{k:02d}", "name": f"mod{k}", "label": f"まとまり{k}", "layer": "domain", "depends_on": [], "classes": []}
        if c == "削除":
            row["status"] = "削除"
        elif c is not None:
            row["container"] = c
        rows.append(row)
    files[MODULES] = dump({"meta": {"title": "モジュール構成", "renders_to": [{"doc": "DOC-D02", "part": "1"}]}, "items": rows})
    if interface or not interfaces:
        doc = yaml.safe_load(textwrap.dedent(files[IFS]))
        doc["items"][0].update(interface or {})
        doc["items"] = doc["items"] if interfaces else []
        files[IFS] = dump(doc)
    if not ops:
        files[API] = dump({"openapi": "3.1.0", "info": {"title": "x", "version": "1"}, "paths": {}})
    return files


def model(tmp_path, files) -> DB.Model:
    tmp_path.mkdir(exist_ok=True)
    root = make(tmp_path, files)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    return DB.Model(root, cat, {"business": "main"})


def cases(key):
    return [pytest.param(x, id=x["id"]) for x in SPEC[key]]


# ---------------------------------------------------------------- モジュール設計書の列
USUAL = ["No.", "モジュール", "層", "依存する先", "主なクラス", "受け持つ機能", "ID"]


@pytest.mark.parametrize("case", cases("column"))
def test_構成要素の列(tmp_path, case):
    m = model(tmp_path, project(containers=case["containers"], modules=case["modules"]))
    cols, rows, _ = DB.view_rows(m, "modules")
    heads = [c[0] for c in cols]
    if case["expect"] is None:
        assert heads == USUAL
        return
    assert heads == USUAL[:2] + ["構成要素"] + USUAL[2:]
    assert [DB.cell_text(r[2]) for r in rows] == case["expect"]
    html = DB.view_html(m, "modules", "a/b.html")
    assert "構成要素" in html and not re.search(r">(api|job)<", html)


def test_列を足しても_ほかの列の値は変わらない(tmp_path):
    two = ["業務の API", "夜間の処理"]
    a = DB.view_rows(model(tmp_path / "a", project(containers=two, modules=[None, None])), "modules")[1]
    b = DB.view_rows(model(tmp_path / "b", project(containers=two, modules=two)), "modules")[1]
    assert [r[:2] + r[3:] for r in b] == a


# ---------------------------------------------------------------- IF 詳細設計書の 2 行
@pytest.mark.parametrize("case", cases("agreement"))
def test_取り決めのファイルの行(tmp_path, case):
    root = make(tmp_path, project(interface=case["fields"]))
    out = root / "deliverables"
    render.render(root, out, today="2026-12-20", office_fit="off")
    ws = load_workbook(out / IF_BOOK)["1.概要"]
    pairs = [[ws.cell(r, 1).value, ws.cell(r, 2).value] for r in range(5, ws.max_row + 1)]
    names = [k for k, _ in pairs]
    usual = ["IF", "相手", "向き", "方式", "頻度", "ファイル・電文の形", "関わる機能", "API"]
    assert [n for n in names if n in usual] == usual
    assert [p for p in pairs if p[0] not in usual] == case["expect"]
    if case["expect"]:
        k = names.index("ファイル・電文の形")
        assert names[k + 1:k + 3] == [x[0] for x in case["expect"]]
    assert dict(pairs)["ファイル・電文の形"] == case["fields"].get("format", "—")


# ---------------------------------------------------------------- API 一覧の「該当なし」と 1 文
AGREED = {"method": "gRPC", "agreement": {"file": "specs/contracts/stock.proto"}}


@pytest.mark.parametrize("case", cases("no_http"))
def test_HTTP_の無い案件の_API_一覧(tmp_path, case):
    root = make(tmp_path, project(http_api=case["http_api"], ops=case["ops"], interfaces=case["interfaces"],
                                  interface=AGREED if case["agreement"] else None))
    out = root / "deliverables"
    render.render(root, out, today="2026-12-20", office_fit="off")
    pages = list(out.rglob("DOC-D16_*.html"))
    books = list(out.rglob("DOC-D16_*.xlsx"))
    html = pages[0].read_text(encoding="utf-8") if pages else ""
    cells = [str(c.value) for p in books for ws in load_workbook(p).worksheets for row in ws.iter_rows() for c in row if c.value]
    said = [re.sub(r"\s", "", t) for t in cells if "HTTP のほかの方式" in t]
    want = re.sub(r"\s", "", SPEC["note"])
    assert said == ([want] if case["note"] else [])
    assert ("HTTP のほかの方式" in html) == case["note"]
    empty = r'<td[^>]*colspan="6"[^>]*>該当なし</td>'
    if not case["none"]:
        assert not re.search(empty, html) and "該当なし" not in cells
        return
    assert books, "HTTP の API が無くても Excel を作る"
    first, second = html[html.index('id="p1"'):html.index('id="p2"')], html[html.index('id="p2"'):]
    for part in (first, second):
        assert re.search(empty, part) and "まだ書いていない" not in part
    if case["note"]:
        assert first.index("<table") < first.index("HTTP のほかの方式")
        assert want in re.sub(r"\s", "", re.sub(r"<[^>]+>", "", first))
    wb = load_workbook(books[0])
    for name in ("1.API 一覧", "2.API の定義"):
        ws = wb[name]
        assert ws["A5"].value == "該当なし" and "A5:F5" in [str(x) for x in ws.merged_cells.ranges], name   # 細い列で折り返さない
    assert [c.value for c in wb["1.API 一覧"][4]] == ["No.", "API", "操作", "受け持つ機能", "業務のエラー", "ID"]


# ---------------------------------------------------------------- 文書の元の原本（版と改版履歴・作り直しの判定）
def doc_sources(tmp_path, doc_id, **kw) -> list[str]:
    m = model(tmp_path, project(**kw))
    d = next(x for x in m.catalog["documents"] if x["id"] == doc_id)
    return [pathlib.PurePosixPath(p).name for p in m.sources_of(d)]


def test_欄が効く案件だけ_方式と外部_IF_が元の原本に入る(tmp_path):
    two = ["業務の API", "夜間の処理"]
    assert "architecture.yaml" in doc_sources(tmp_path / "a", "DOC-D02", containers=two, modules=two)
    assert "architecture.yaml" not in doc_sources(tmp_path / "b", "DOC-D02", containers=two, modules=[None, None])
    assert {"architecture.yaml", "interfaces.yaml"} <= set(doc_sources(tmp_path / "c", "DOC-D16", http_api=False, ops=False))
    assert not {"architecture.yaml", "interfaces.yaml"} & set(doc_sources(tmp_path / "d", "DOC-D16"))


# ---------------------------------------------------------------- 検査
def check_files(name) -> dict:
    two = ["業務の API", "夜間の処理"]
    places = ("api", "batch", "db")   # プログラムを置く構成要素が 2 つ
    proto = {"specs/contracts/stock.proto": 'syntax = "proto3";\n'}
    grpc = {"method": "gRPC", "agreement": {"file": "specs/contracts/stock.proto", "version": "第 3 版"}}
    return {
        None: lambda: dict(DESIGN),
        "missing_file": lambda: project(interface=grpc),
        "file": lambda: {**project(interface=grpc), "specs/contracts/stock.proto": 'syntax = "proto3";\n'},
        "no_file_key": lambda: project(interface={"agreement": {"version": "第 3 版"}}),
        "unknown_container": lambda: project(containers=two, modules=["業務の API", "夜の処理"], kinds=places),
        "unfilled": lambda: project(containers=two, modules=[None, None], kinds=places),
        "partial": lambda: project(containers=two, modules=["業務の API", None], kinds=places),
        "one_program": lambda: project(containers=["業務の API", "業務の DB"], modules=[None, None], kinds=("api", "db", "auth", "external")),
        "http_with_ops": lambda: project(http_api=False, ops=True),
        "http_without_if": lambda: project(http_api=False, ops=False, interfaces=False),
        "http_word": lambda: project(http_api="無し"),
        "api_empty": lambda: project(ops=False),
        "http_false": lambda: project(http_api=False, ops=False),
        "api_empty_true": lambda: project(http_api=True, ops=False),
        "unknown_key": lambda: {**project(interface={**grpc, "agreement": {**grpc["agreement"], "versoin": "第 3 版"}}), **proto},
        "unknown_owner": lambda: {**project(interface={**grpc, "agreement": {**grpc["agreement"], "owner": "SH-99"}}), **proto},
        "kind_screen": lambda: project(containers=two, modules=[None, None], kinds=("api", "screen")),
        "kind_app": lambda: project(containers=two, modules=[None, None], kinds=("api", "app")),
        "kind_queue": lambda: project(containers=two, modules=[None, None], kinds=("api", "queue")),
        "by_label": lambda: project(containers=[{"name": "api", "label": "業務の API"}, {"name": "job", "label": "夜間の処理"}], modules=two, kinds=places),
        "removed_module": lambda: project(containers=two, modules=["業務の API", "夜間の処理", "削除"], kinds=places),
        "misspelled_key": lambda: {**project(interface={"method": "gRPC", "agreemnt": grpc["agreement"]}), **proto},
    }[name]()


def findings(root, release=None):
    rep = spec_check.run(root, release, False)
    return [i for i in rep.items if i["code"] == "D26" or (i["code"] == "D5" and ("agreement" in i["msg"] or "取り決め" in i["msg"]))]


@pytest.mark.parametrize("case", cases("check"))
def test_検査(tmp_path, case):
    got = findings(make(tmp_path, check_files(case.get("case"))))
    if not case["code"]:
        assert got == []
        return
    assert [(i["code"], i["level"]) for i in got] == [(case["code"], case["level"])], got
    assert case["says"] in got[0]["msg"]


def test_取り決めのファイルが無いと設計の承認では誤りになる(tmp_path):
    got = findings(make(tmp_path, check_files("missing_file")), "spec")
    assert [(i["code"], i["level"]) for i in got] == [("D5", "error")], got


def test_取り決めのファイルの場所が絶対パスなら知らせる(tmp_path):
    root = make(tmp_path, {**check_files("file")})
    p = root / IFS
    p.write_text(p.read_text(encoding="utf-8").replace("specs/contracts/stock.proto", str(root / "specs/contracts/stock.proto")), encoding="utf-8")
    assert [(i["code"], i["level"]) for i in findings(root)] == [("D5", "warn")]


@pytest.mark.parametrize("name", ["unfilled", "api_empty"])
def test_知らせるだけの指摘は設計の承認でも止めない(tmp_path, name):
    got = findings(make(tmp_path, check_files(name)), "spec")
    assert [(i["code"], i["level"]) for i in got] == [("D26", "info")], got


# 欄の名前の打ち間違いは、名前の形から推し量る。答えの分かっている入力を機械で作って照らす
def one_typo(word: str) -> set[str]:
    """1 字の抜け・余り・書き違いと、隣の 2 字の入れ替え。"""
    chars = "abcdefghijklmnopqrstuvwxyz_-"
    out = {word[:k] + word[k + 1:] for k in range(len(word))}
    out |= {word[:k] + c + word[k:] for k in range(len(word) + 1) for c in chars}
    out |= {word[:k] + c + word[k + 1:] for k in range(len(word)) for c in chars}
    out |= {word[:k] + word[k + 1] + word[k] + word[k + 2:] for k in range(len(word) - 1)}
    return out - {word}


def misspelled(tmp_path, row: dict) -> list[str]:
    """row の欄を 1 つのつなぎの行に足して検査し、打ち間違いとして知らされた名前を返す。設計の承認でも止めないことも見る。"""
    root = make(tmp_path, project(interface=row))
    got = [i for i in spec_check.run(root, "spec", False).items if i["rule"] == "D5.打ち間違い"]
    assert {i["level"] for i in got} <= {"info"}
    return sorted(re.search(r"欄「(.*?)」", i["msg"]).group(1) for i in got)


def test_agreement_の_1_字の打ち間違いは_どれも知らせる(tmp_path):
    typos = one_typo("agreement") | {"Agreement", "AGREEMENT", "agrement_", "aggreements"}
    assert misspelled(tmp_path, dict.fromkeys(typos, "x")) == sorted(typos)


def test_今ある欄と似た語の欄は_打ち間違いにしない(tmp_path):
    base = pathlib.Path(__file__).resolve().parents[2]
    blank = yaml.safe_load((base / "templates/blank/原本/docs/02-design/03-interfaces/interfaces.yaml").read_text(encoding="utf-8"))
    row = {k: v for k, v in blank["items"][0].items() if k != "id"}
    assert "agreement" in row and len(row) > 10
    similar = {"agreement_id", "agreement_file", "agreed_on", "agreed_with", "argument", "arrangement", "amendment",
             "management", "assignment", "attachment", "acknowledgement", "environment", "payment", "取り決め"}
    assert misspelled(tmp_path, {**dict.fromkeys(similar, "x"), **row}) == []


def test_空の見本は_構成要素の列が出る形で_名前が方式と合う():
    base = pathlib.Path(__file__).resolve().parents[2] / "templates/blank/原本/docs/02-design"
    arch = yaml.safe_load((base / "00-architecture/architecture.yaml").read_text(encoding="utf-8"))
    mods = yaml.safe_load((base / "05-modules/modules.yaml").read_text(encoding="utf-8"))
    known = {c["name"] for c in arch["containers"]}
    written = {m["container"] for m in mods["items"]}
    assert written <= known and len(written) >= 2
