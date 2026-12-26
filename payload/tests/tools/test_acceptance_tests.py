"""受入テスト仕様書（DOC-T09。オーナー 2026-12-25「テストも単体テスト/内結テスト/外結/総合テスト/受入テストとかで分けてほしい」）。

受入テストは発注元が業務の担当の目で行い、開発側は仕様書の案・環境・問合せの受付で支える。
原本は docs/02-design/06-tests/acceptance-tests.yaml。置き場所は 40-テスト/45-受入テスト/（tools/deliverable_paths.py）。
"""
import relayout_case as C
import render
import yaml

CATALOG = yaml.safe_load(C.CATALOG.read_text(encoding="utf-8"))
DOC = next((d for d in CATALOG["documents"] if d["id"] == "DOC-T09"), {})   # 無ければ下の試験が落ちる（集めで止めない）
SOURCE = "docs/02-design/06-tests/acceptance-tests.yaml"
BODY = """
    meta: {title: 受入テスト, renders_to: [{doc: DOC-T09, part: "1"}, {doc: DOC-T09, part: "2"}]}
    policy:
      who: 発注元の受注の担当と経理の担当
      support: 開発側は受入テストの環境とデータを用意し、問合せを受ける
      accept: 全シナリオが合格し、業務に影響のある不具合が 0 件
    items:
      - id: AT-01
        name: 受注から請求まで 1 か月を回す
        process: BP-01
        br: [BR-001, BR-002]
        actor: 営業事務
        steps: [受注を登録する, 月末に請求書を発行する]
        expected: [請求書の金額が受注の合計と合う]
        criteria: 請求書の金額が 1 円も違わない
"""


def test_目録は受入テスト仕様書を受入テストの段に置き_発注元が行う段と書く():
    assert DOC.get("test_level") == "受入テスト" and DOC.get("stage") == "テスト"
    assert DOC.get("formats") == ["html"]
    assert DOC.get("parts") and all(SOURCE in p.get("expects", []) for p in DOC["parts"])
    assert "発注元" in DOC.get("purpose", "")
    assert "acceptance-tests.yaml" in CATALOG["layout"]["docs/02-design"]["06-tests"]


def test_受入テスト仕様書は原本から作り_受入テストの段のフォルダに出る(tmp_path):
    sources = {**C.SOURCES, SOURCE: BODY}
    root = C.make(tmp_path, sources)
    out = root / "deliverables"
    res = render.render(root, out, today="2026-12-25", office_fit="off")
    assert res["errors"] == [], res["errors"]
    page = (out / "40-テスト/45-受入テスト/DOC-T09_受入テスト仕様書/DOC-T09_受入テスト仕様書.html").read_text(encoding="utf-8")
    for w in ("受注から請求まで 1 か月を回す", "請求書の金額が 1 円も違わない", "発注元の受注の担当と経理の担当", "合否の基準"):
        assert w in page, w


def test_原本の形は設計の_schemas_md_にあり_空の見本を作れる():
    import blank_templates as BT
    text = (C.PAYLOAD / ".claude/skills/design-docs/references/schemas.md").read_text(encoding="utf-8")
    assert "acceptance-tests.yaml" in text
    shape = BT.shapes(C.PAYLOAD)[("design", "acceptance-tests")]["data"]
    assert {"policy", "items"} <= set(shape) and {"br", "steps", "expected", "criteria"} <= set(shape["items"][0])


# ---------------------------------------------------------------- 結合テストを 2 冊に分けた後の、客先が読む目録の文（独立レビュー 5〜7）
def _doc(did: str) -> dict:
    return next((d for d in CATALOG["documents"] if d["id"] == did), {})


def test_外部_IF_一覧の引き継ぎ先は外部結合テスト仕様書():
    to = [f["to"] if isinstance(f, dict) else f for f in _doc("DOC-D15").get("feeds") or []]
    assert "DOC-T08" in to and "DOC-T03" not in to, to


def test_外部_IF_一覧の位置づけの文は_組の箱に含めた外部結合テスト仕様書への引き継ぎを書く():
    """外部結合テスト仕様書は関連の図で外部 IF 一覧の箱に含める（map_with）。箱の中の引き継ぎを落とすと、両方の客先向けの
    位置づけに「内容を受ける次の成果物は、目録にまだ無い」と出る（2026-12-25 に作り直した雛形で見つけた）。"""
    import design_books
    import doc_map
    m = doc_map.model(CATALOG)
    d15 = "".join(doc_map.position_text(m, "DOC-D15"))
    assert "外部結合テスト仕様書（外部 IF をまたぐ流れを外部結合テストのシナリオにする）へ引き継ぐ" in d15, d15
    assert "目録にまだ無い" not in d15, d15
    t08 = design_books.position_of(design_books.Model(catalog=CATALOG), _doc("DOC-T08"), m)
    assert "外部 IF 一覧の内容は、外部結合テスト仕様書" in t08 and "目録にまだ無い" not in t08, t08


def test_全体テスト計画書の目的は今の仕様書の名前で書く():
    purpose = str(_doc("DOC-T01").get("purpose"))
    assert "内部結合" in purpose and "外部結合" in purpose
    assert "、結合テスト仕様書" not in purpose and "は、結合テスト仕様書" not in purpose, purpose


def test_結合テスト仕様書の様式の文に原本の項目名と振り分けの決まりを出さない():
    for did in ("DOC-T03", "DOC-T08"):
        text = str(_doc(did).get("template"))
        assert "level" not in text and "原本" not in text, (did, text)
