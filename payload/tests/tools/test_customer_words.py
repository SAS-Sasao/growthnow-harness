"""客先が読む文書に、道具の操作の語が出ない（tools/customer_words.py・spec_check の N5）。"""
import pathlib
import subprocess

import pytest
import yaml

import customer_words as CW
import deliverable_paths as DP
import openpyxl
import render_forms
import revisions as REV
import spec_check
from pptx import Presentation
from pptx.util import Inches

ROOT = pathlib.Path(__file__).resolve().parents[2]
PM = DP.STAGES["P"]
DECISIONS = f"{PM}/DOC-P14_決定の記録.html"


def broken(root: pathlib.Path) -> pathlib.Path:
    """道具の操作の語を入れた、崩した見本の deliverables/ を持つ案件。"""
    out = root / "deliverables"
    (out / PM).mkdir(parents=True)
    (out / DECISIONS).write_text("<p>まだ版が無い。承認の&#12479;&#12464;を打つ<b>か</b>、記録に書く。</p>", encoding="utf-8")
    deck = Presentation()
    box = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    box.text_frame.text = "判定の基準は spec_check で確かめる"
    deck.save(out / "DOC-R01_業務要件定義書.pptx")
    wb = openpyxl.Workbook()
    wb.active.append(["原本（YAML）から作った"])
    wb.save(out / "DOC-X01_成果物一覧.xlsx")
    # ここから下は出してよい: 作る側の頁・社内向け・案件のファイル名と設計の言葉
    (out / "_trace.html").write_text("uv run python tools/render.py で作り直す", encoding="utf-8")
    (out / PM / "_DOC-P90_見積内訳_社内用.html").write_text("spec_check", encoding="utf-8")
    (out / "DOC-D01_方式設計書.html").write_text("API の定義は openapi.yaml に置き、リリースのタグを打ち検証へ出す", encoding="utf-8")
    return root


def test_崩した見本の道具の語を見つける(tmp_path):
    got = CW.scan(broken(tmp_path) / "deliverables")
    assert sorted(got) == [DECISIONS, "DOC-R01_業務要件定義書.pptx", "DOC-X01_成果物一覧.xlsx"]
    assert got[DECISIONS] == ["承認のタグ"]


def test_内部管理の成果物は見ない(tmp_path):
    got = CW.scan(broken(tmp_path) / "deliverables", internal={"DOC-R01"})
    assert "DOC-R01_業務要件定義書.pptx" not in got and len(got) == 2


def test_spec_check_の_N5_は道具の語のある文書を知らせる(tmp_path):
    rep = spec_check.Report()
    spec_check.check_customer_words(spec_check.Repo(broken(tmp_path), rep), rep)
    got = [i for i in rep.items if i["code"] == "N5"]
    assert len(got) == 3 and all(i["level"] != "error" for i in got)


def test_道具が書く固定の文に道具の語が無い():
    wb = openpyxl.Workbook()
    ws = render_forms.revision_sheet(wb, [])
    texts = [REV.lead([]), render_forms.GENERATOR] + [str(c.value) for row in ws.iter_rows() for c in row if c.value]
    assert [t for t in texts if CW.find(t)] == []
    assert REV.lead([]) == "初版の承認前のため、改版の記録はまだ無い。"


@pytest.mark.parametrize("text", [
    "設計の前提を AI エージェントがそろえる", "設計チームの Claude", "AI が下書きし、人が直す",
    "LLM で分類する", "生成: GrowthNow ハーネス", "PR を main に取り込み CI を通す", "版は spec/v1 から", "承認の後は req/vN とそろえる",
    "pm-planner が作る", "承認のタグ（req/vN）", "版のタグは打たない", "フェーズゲートのタグ", "タグで版を付ける", "タグ 要件定義 v1",
    "req/ と spec/ の版を分ける"])
def test_社内の語を見つける(text):
    assert CW.find(text), text


@pytest.mark.parametrize("text", [
    "開発側の PM とチーム", "インフラの担当", "openapi.yaml に API を書く", "CI/CD の流れ", "テストハーネス",
    "受入の関門で PR を承認する", "プルリクエストで 1 人以上のレビュー", "ユーザーエージェントごとの表示", "IC タグを読み取る", "値札タグの印字", "HTML のタグ", "リリースのタグを打ち検証へ出す", "PRIMARY KEY", "AIM という略号"])
def test_客先の言葉と設計の言葉は当てない(text):
    assert CW.find(text) == [], text


@pytest.mark.parametrize("text", ["設計チームの台帳", "PJ 管理チームが書く", "実装チームに渡す"])
def test_体制に無いチームの呼び名は当てる(text):
    assert CW.find(text), text


def test_体制に定義した役割の名前のチームは当てない(tmp_path):
    """体制（ステークホルダーの役割と呼び名、PJ 計画書の体制）にある名前は、案件の正しい名前。無いチームの呼び名は当てる。"""
    p = tmp_path / "docs/01-requirements/02-business/stakeholders.yaml"
    p.parent.mkdir(parents=True)
    p.write_text("items:\n- {id: SH-18, role: 開発側の設計チーム・実装チーム, label: 開発側の設計・実装チーム}\n", encoding="utf-8")
    q = tmp_path / "docs/01-requirements/04-plan/plan.yaml"
    q.parent.mkdir(parents=True)
    q.write_text("team:\n- {role: 開発側の要件定義チーム, who: SH-17}\n", encoding="utf-8")
    for definition in (False, True):
        assert CW.find("開発側の設計チームと実装チーム、開発側の要件定義チーム", tmp_path, definition) == []
        assert CW.find("PJ 管理チームと開発側の設計チーム", tmp_path, definition) == ["PJ 管理チーム"]


@pytest.mark.parametrize("text", ["PR を出して取り込む", "プルリクエストで直す"])
def test_定義書では開発の手順の語も当てる(text):
    assert CW.find(text, definition=True), text


@pytest.mark.listing
def test_担当の呼び名は_全部の担当の定義の名前を表が受け持つ():
    agents = sorted(p.stem for p in (ROOT / ".claude/agents").glob("*.md"))
    assert agents and [a for a in agents if not CW.find(f"{a} が作る")] == []


def test_スライドと様式の文の版の略号は_フェーズゲートの呼び名にする():
    """言い換えは revisions.gate_words の 1 か所（plan.yaml の外の文に書かれた req/v1 も同じ呼び名にする）。"""
    import render_slides
    assert render_forms.human("spec/v1") == "設計の承認" and render_slides.human("req/v2") == "要件の承認（第 2 版）"


def test_成果物一覧の版の列は承認済みの版と呼び_凡例に形を書く():
    cat = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
    legend = yaml.safe_dump(cat, allow_unicode=True, width=1000)
    assert "承認済みの版は v1・v2 の形で示す" in legend and "承認した版" not in legend


@pytest.mark.parametrize("text", ["対応工数を書く", "障害の密度", "1 時間あたりの指摘の数"])
def test_工数と指摘の指標は客先と共有する語なので当てない(text):
    assert CW.find(text, definition=True) == [] and CW.find(text) == [], text


def test_定義書だけは道具や原本の名前も当てる(tmp_path):
    out = tmp_path / "deliverables"
    out.mkdir()
    for name in ("DOC-X04_成果物定義書.html", "DOC-D01_方式設計書.html"):
        (out / name).write_text("<p>原本の YAML は templates/standards/x.yaml</p>", encoding="utf-8")
    got = CW.scan(out)
    assert "原本" in got["DOC-X04_成果物定義書.html"] and "原本" not in got["DOC-D01_方式設計書.html"]


# ---------------------------------------------------------------- テスト仕様書と成績書（backlog 350）
TEST_DOCS = ("DOC-T03", "DOC-T04", "DOC-T06", "DOC-T07")   # 結合・単体のテスト仕様書と成績書。発注元の受入で読まれる


def catalog_texts(path: pathlib.Path) -> dict[str, list[str]]:
    """目録（docs/documents.yaml）の、テスト仕様書と成績書の名前・概要・章の名前と導入の文。"""
    out = {}
    for d in yaml.safe_load(path.read_text(encoding="utf-8"))["documents"]:
        if d.get("id") in TEST_DOCS:
            out[d["id"]] = [str(d.get(k, "")) for k in ("name", "summary")] + [
                str(p.get(k, "")) for p in d.get("parts") or [] for k in ("name", "lead", "no_figure")]
    return out


def test_テスト仕様書と成績書の目録の文に社内の語が無い():
    """生成した頁の導入の文（例: 結合テスト仕様書 3 章）は目録から写るので、目録の文で止める。"""
    got = catalog_texts(ROOT / "docs/documents.yaml")
    assert sorted(got) == sorted(TEST_DOCS)
    assert {k: [w for t in v for w in CW.find(t, ROOT)] for k, v in got.items() if any(CW.find(t, ROOT) for t in v)} == {}


def test_目録の検査は_試しの案件にあった_AI_用の導入の文を見つける(tmp_path):
    """直す前の文（試しの案件の写しに残っていた）で、上の検査が落ちることを確かめておく。"""
    p = tmp_path / "documents.yaml"
    p.write_text(yaml.safe_dump({"documents": [{"id": "DOC-T03", "name": "結合テスト仕様書", "parts": [
        {"part": "3", "name": "受け入れのシナリオとの対応", "lead": "AI 用の受け入れのシナリオ（画面をまたぐもの）が、どの結合テストのシナリオで確かめられるかを示す。"}]}]},
        allow_unicode=True), encoding="utf-8")
    assert [w for t in catalog_texts(p)["DOC-T03"] for w in CW.find(t)] == ["AI"]


def test_テスト仕様書と成績書の定義の文に社内の語が無い():
    defs = yaml.safe_load((ROOT / "templates/standards/deliverable-definitions.yaml").read_text(encoding="utf-8"))
    rows = [d for d in defs["documents"] if d.get("id") in TEST_DOCS]
    assert len(rows) == len(TEST_DOCS)
    assert {d["id"]: CW.find(yaml.safe_dump(d, allow_unicode=True), ROOT, definition=True) for d in rows
            if CW.find(yaml.safe_dump(d, allow_unicode=True), ROOT, definition=True)} == {}


@pytest.mark.skipif(not (ROOT.parent / "docs/templates/blank/40-テスト").is_dir(), reason="汎用版のリポジトリでだけ確認する（見本は汎用版のルートに置く）")
def test_テスト仕様書と成績書の見本に社内の語が無い():
    blank = ROOT.parent / "docs/templates/blank/40-テスト"
    dirs = [p for p in blank.glob("*/*") if p.is_dir() and p.name.split("_")[0] in TEST_DOCS]   # 段のフォルダの下（結合テスト成績書は 2 つの段にある）
    assert {p.name.split("_")[0] for p in dirs} == set(TEST_DOCS)
    assert {p.relative_to(blank).as_posix(): CW.scan(p) for p in dirs if CW.scan(p)} == {}


def test_成績書が書く文に社内の語が無い(tmp_path):
    """実施の記録の版（spec/v3）は、発注元が読む呼び名（設計の承認（第 3 版））にして書く。
    直す前は「仕様のタグ spec/v3」と書き、この検査で落ちた（2026-12-25）。"""
    import evidence_book as EB
    import test_evidence_book as TE
    root = TE.data_project(tmp_path)
    TE._db_run(root)
    out = tmp_path / "book"
    EB.build_it(root, out, today="2028-02-16")
    assert list(out.glob("DOC-T06_*.xlsx")) and CW.scan(out) == {}


@pytest.mark.parametrize("name", ["_DOC-X05_案件概要.html", "DOC-X05_案件概要.html"])
def test_案件概要は社内の版でも_作り方の語を止める(tmp_path, name):
    """はじめて参画する人が最初に読む頁なので、公開に出さない版（名前が _ で始まる）も見る。別の頁の名前「原本との対応」は出してよい。"""
    out = tmp_path / "deliverables"
    out.mkdir()
    (out / name).write_text("<p>この頁は原本の YAML から作った。元のファイルは「原本との対応（社内向け）」にある</p>", encoding="utf-8")
    assert {"原本", "YAML"} <= set(CW.scan(out, internal={"DOC-X05"}).get(name, []))
    rep = spec_check.Report()
    spec_check.check_customer_words(spec_check.Repo(tmp_path, rep), rep)
    assert [i for i in rep.items if i["code"] == "N5" and "案件概要" in i["msg"] and "原本" in i["msg"]]
    (out / name).write_text("<p>この頁は文書の要点をまとめた。元のファイルは「原本との対応（社内向け）」にある。CI で確かめる</p>", encoding="utf-8")
    want = {} if name.startswith("_") else {name: ["CI"]}                       # 客先向けの語の全部を当てるのは、公開に出す版だけ
    assert CW.scan(out, internal={"DOC-X05"} if name.startswith("_") else frozenset()) == want


def _team_project(root: pathlib.Path, role: str) -> pathlib.Path:
    path = root / "docs/01-requirements/02-business/stakeholders.yaml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f"items:\n  - role: {role}\n", encoding="utf-8")
    return path


def test_体制の原本は文書の数だけ読み直さない(tmp_path, monkeypatch):
    """文書ごとに読み直すと、案件の spec_check の時間の 7 割がここになる。"""
    _team_project(tmp_path, "設計チームのリーダー")
    reads = []
    real = CW.yaml.safe_load
    monkeypatch.setattr(CW.yaml, "safe_load", lambda text: reads.append(1) or real(text))
    for _ in range(20):
        CW.role_names(tmp_path)
    assert len(reads) == 1


def test_体制の原本を直すと読み直す(tmp_path):
    path = _team_project(tmp_path, "設計チームのリーダー")
    assert CW.role_names(tmp_path) == ["設計チームのリーダー"]
    _team_project(tmp_path, "移行の担当")
    assert CW.role_names(tmp_path) == ["移行の担当"]
    path.unlink()
    assert CW.role_names(tmp_path) == []


def test_返した名前を呼んだ側が変えても次に響かない(tmp_path):
    _team_project(tmp_path, "設計チームのリーダー")
    CW.role_names(tmp_path).append("足した名前")
    assert CW.role_names(tmp_path) == ["設計チームのリーダー"]


# ---- 向き先・見る所・足した語・文の壊れ・案件の語 ----
CATALOG = """documents:
  - {id: DOC-P90, name: 見積内訳, audience: 社内}
  - {id: DOC-X05, name: 案件概要, audience: 社内}
  - {id: DOC-P15, name: レビュー指摘表}
  - {id: DOC-P11, name: 問合せ一覧}
"""


def _case(root: pathlib.Path) -> pathlib.Path:
    (root / "docs").mkdir(parents=True, exist_ok=True)
    (root / "docs/documents.yaml").write_text(CATALOG, encoding="utf-8")
    out = root / "deliverables"
    (out / "a/_レビュー/雛形").mkdir(parents=True)
    (out / "b").mkdir()
    return out


def test_社内向けかどうかは名前の頭でなく目録の向き先で決める(tmp_path):
    out = _case(tmp_path)
    bad = "<p>判定は spec_check で見る</p>"
    for rel in ("a/_レビュー/雛形/DOC-P15_レビュー指摘表.html", "a/_DOC-P15_レビュー指摘表.html",   # 客先向け。_ の付いた段と名前でも見る
                "a/_DOC-P90_見積内訳_社内用.html", "a/_DOC-X05_案件概要.html",   # 目録で社内
                "b/DOC-X05_案件概要.html",   # 目録では社内でも、公開に出すと決めた版（_ が無い）は客先も読む
                "a/_DOC-P11_内部問合せ一覧.html", "a/_レビュー/雛形/_DOC-P15_レビュー指摘表_社内_DOC-R01.html", "_trace.html"):   # 社内用の別のファイル
        (out / rel).write_text(bad, encoding="utf-8")
    assert sorted(CW.scan(out, root=tmp_path)) == [
        "a/_DOC-P15_レビュー指摘表.html", "a/_レビュー/雛形/DOC-P15_レビュー指摘表.html", "b/DOC-X05_案件概要.html"]


def test_Excel_の入力規則とコメントも見る(tmp_path):
    from openpyxl.comments import Comment
    from openpyxl.worksheet.datavalidation import DataValidation
    out = _case(tmp_path)
    for name, how in (("DOC-X01_a.xlsx", "error"), ("DOC-X01_b.xlsx", "prompt"), ("DOC-X01_c.xlsx", "comment")):
        wb = openpyxl.Workbook()
        ws = wb.active
        ws["A1"] = "状態"
        if how == "comment":
            ws["A1"].comment = Comment("一覧は docs/lists.yaml", "作成者")
        else:
            dv = DataValidation(type="list", formula1='"a,b"', **{how: "一覧は docs/lists.yaml"})
            dv.add("A2")
            ws.add_data_validation(dv)
        wb.save(out / name)
    got = CW.scan(out, root=tmp_path)
    assert sorted(got) == ["DOC-X01_a.xlsx", "DOC-X01_b.xlsx", "DOC-X01_c.xlsx"] and all("docs/lists.yaml" in w for w in got.values())


def test_PowerPoint_のノートと_HTML_の説明の字とコメントも見る(tmp_path):
    out = _case(tmp_path)
    deck = Presentation()
    deck.slides.add_slide(deck.slide_layouts[6]).notes_slide.notes_text_frame.text = "独立レビューで直した"
    deck.save(out / "DOC-R01_a.pptx")
    (out / "DOC-R01_b.html").write_text('<a title="独立レビューの指摘">x</a>', encoding="utf-8")
    (out / "DOC-R01_c.html").write_text("<!-- 独立レビュー --><p>x</p>", encoding="utf-8")
    assert sorted(CW.scan(out, root=tmp_path)) == ["DOC-R01_a.pptx", "DOC-R01_b.html", "DOC-R01_c.html"]


def test_一緒に配る_css_と_js_のコメントも見る(tmp_path):
    out = _case(tmp_path)
    (out / "assets").mkdir()
    (out / "assets/doc.css").write_text("p{margin:0}  /* 文節で折る（オーナー指摘 115） */", encoding="utf-8")
    (out / "assets/doc.js").write_text("// 図の拡大（tools/fig_zoom.py）\nvar main = 1;", encoding="utf-8")
    assert CW.scan(out, root=tmp_path) == {"assets/doc.css": ["オーナー"], "assets/doc.js": ["tools/fig_zoom.py"]}


@pytest.mark.parametrize("text", [
    "開発側（仮置き。オーナーの許可 2026-12-24）", "オーナー指摘で追加", "開発側（統括の指示による訂正）", "独立レビュー R2-01 を受けて決めた",
    "採り直し（3 回目）の指摘", "問合せ 社内確認中〜206 の決め", "開発側の設計（人の確認は未）", "GrowthNow 台帳 Q38", "社内の未決（cc-sier の N41）",
    "BR-006 は status: 削除 で残す", "target_roles に入れた", "customer_terms に残す", "open_questions と同じ論点", "system_scope で決める",
    "一覧は docs/lists.yaml", "つながりを導く（tools/level_cover.py）", "帳票ごとの項目（reports.yaml）", "（専用の部・欄が無い。足すか書き方を決める）",
    "この文書をどの原本から作ったか", "本表は帳票一覧の原本から作った。", "（原本にまだ無い）"])
def test_作る側の言葉と覚え書きを見つける(text):
    assert CW.find(text), text


@pytest.mark.parametrize("text", [
    "status", "状態（status）", "order_status: varchar(20)", '{"status": "確定"}', "decided_by の列", "プロダクトオーナーの承認", "店舗オーナーへ知らせる",
    "営業統括の承認", "統括部長", "課題管理台帳", "変更管理台帳 1 件", "指摘 12 件", "openapi.yaml と compose.yaml", "ブランチとリポジトリの決まり",
    "レビューの後にプルリクエストを出す", "/api/docs/ を開く", "原本を保管する（契約書の原本）", "マニュアル・規程類の台帳"])
def test_設計書の名前と構成管理の用語は当てない(text):
    assert CW.find(text) == [], text


@pytest.mark.parametrize("text", [
    "SFTP（中身は S3。。本番の値は未確認）", "前提: ・決定の保存の期間", "TBD を ・問合せの答えで埋める", "前提として intake の に記録し",
    "案件の  に置いた様式", "承認（）", "扱い（。後で決める）", "アカウントの移し方は。"])
def test_番号や名前を消した跡の壊れた文を見つける(text):
    assert CW.broken(text), text


@pytest.mark.parametrize("text", [
    "・画面で直す\n・帳票で出す", "受注・出荷・請求", "now() を入れる", "95%・・・・・・18.3日", "次の 3 つ:\n・受注", "A の にがり", "名前　を入れる",
    "対象（・受注・出荷）の外"])
def test_正しい書き方は壊れた文にしない(text):
    assert CW.broken(text) == [], text


def test_壊れた文は_scan_と_N5_に出る(tmp_path):
    out = _case(tmp_path)
    (out / "DOC-D01_方式設計書.html").write_text("<p>中身は S3。。本番の値</p>", encoding="utf-8")
    assert "。。" in CW.scan(out, root=tmp_path)["DOC-D01_方式設計書.html"][0]


def test_案件は足す語と許す語をテーラリングに持てる(tmp_path):
    p = tmp_path / "docs/00-project/tailoring.yaml"
    p.parent.mkdir(parents=True)
    text = "オーナーの承認を受け、旧システムの呼び名で書く"
    assert CW.find(text, tmp_path) == ["オーナー"]
    p.write_text("items: []\nwords:\n  add: ['旧システムの呼び名']\n  allow: ['オーナーの承認']\n", encoding="utf-8")
    assert CW.find(text, tmp_path) == ["旧システムの呼び名"]
    assert CW.find("オーナー指摘で直す", tmp_path) == ["オーナー"]   # 許したのは「オーナーの承認」だけ


def test_テーラリングを書き直しても案件の語は残る_読めない語は知らせる(tmp_path):
    import tailor
    words = {"add": ["旧名"], "allow": ["オーナーの承認"]}
    assert yaml.safe_load(tailor.dump({"items": [], "activities": [], "words": words}, {}))["words"] == words
    p = tmp_path / tailor.FILE
    p.parent.mkdir(parents=True)
    p.write_text("items: []\nwords: {add: ['(閉じない'], allow: 語}\n", encoding="utf-8")
    got = [m for _, c, m in tailor.check(tmp_path, {"documents": []}) if c == "Q4"]
    assert len(got) == 2 and any("閉じない" in m for m in got), got
    assert CW.find("旧名", tmp_path) == []   # 読めない語で止まらない


def test_原本のデータは値だけに当て_欄の名前には当てない():
    row = {"id": "DOC-P01", "status": "仮", "phase": "設計", "renders_to": [{"doc": "DOC-P01"}], "parts": [{"part": "1", "purpose": "render.py で作る"}]}
    assert CW.find(yaml.safe_dump(row, allow_unicode=True))[:1] != []   # YAML の字のまま当てると、欄の名前にも当たる
    assert CW.find(CW.values_of(row)) == ["render.py"]


@pytest.mark.parametrize("text", ["その他（　　）", "承認（　　　）印", "こんにちは。", "こんばんは。"])
def test_記入欄とあいさつは壊れた文にしない(text):
    assert CW.broken(text) == []


def test_壊れた文も_案件の許す語で外せる(tmp_path):
    p = tmp_path / CW.TAILORING
    p.parent.mkdir(parents=True)
    assert CW.broken("合言葉は。", tmp_path)
    p.write_text("words: {allow: ['合言葉は。']}\n", encoding="utf-8")
    assert CW.broken("合言葉は。", tmp_path) == [] and CW.broken("移し方は。", tmp_path)


@pytest.mark.parametrize("text", ["店舗のオーナーが発注を承認する", "加盟店のオーナーへ通知する", "営業部の統括の承認", "棚卸の採り直しの指摘", "第三者の独立レビュー",
                                  "契約書の原本から、写しを作る", "application.yaml と deployment.yaml", "template.yaml を直す", "docs/api/ に置く", "templates/deployment.yaml"])
def test_客先の業務と構成の普通の言葉は当てない(text):
    assert CW.find(text) == []


def _git(root: pathlib.Path, *args: str) -> None:
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", "-c", "core.hooksPath=/dev/null", *args],
                   check=True, capture_output=True)


@pytest.fixture(autouse=True)
def _どの枝の_CI_でも同じに(monkeypatch):
    """CI は PR の枝の名前を GITHUB_HEAD_REF で渡す。案件の同期の PR でこの試験を回しても、同じ結果にする。"""
    monkeypatch.delenv("GITHUB_HEAD_REF", raising=False)


def _pr_repo(tmp_path) -> pathlib.Path:
    """崩した見本を main に置き、作業の枝に移った案件。"""
    root = broken(tmp_path)
    _git(root, "init", "-q", "-b", "main")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "base")
    _git(root, "update-ref", "refs/remotes/origin/main", "HEAD")
    _git(root, "switch", "-qc", "work")
    return root


def _commit(root: pathlib.Path) -> None:
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "change")


def _n5(root: pathlib.Path) -> dict:
    rep = spec_check.Report()
    spec_check.check_customer_words(spec_check.Repo(root, rep), rep)
    return {i["where"].removeprefix("deliverables/"): (i["level"], i["msg"]) for i in rep.items if i["code"] == "N5"}


def _levels(root: pathlib.Path) -> dict:
    return {k: v[0] for k, v in _n5(root).items()}


def test_PR_の_CI_では_比べる枝に無かった語だけがエラー_前からある分は警告(tmp_path, monkeypatch):
    """PR では警告だけで通り、仕様の確定の時に初めてエラーになった（backlog 655）。"""
    root = _pr_repo(tmp_path)
    (root / "deliverables" / DECISIONS).write_text("<p>承認のタグを打つ。spec_check で確かめる。</p>", encoding="utf-8")   # 語を足した
    (root / "deliverables/DOC-R02_システム要件定義書.html").write_text("<p>spec_check で確かめる</p>", encoding="utf-8")   # 足した文書
    _commit(root)
    monkeypatch.delenv("GITHUB_BASE_REF", raising=False)
    assert set(_levels(root).values()) == {"warn"}   # PR の外
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    assert _levels(root) == {DECISIONS: "error", "DOC-R02_システム要件定義書.html": "error",
                             "DOC-R01_業務要件定義書.pptx": "warn", "DOC-X01_成果物一覧.xlsx": "warn"}
    new = _n5(root)[DECISIONS][1].split("。")[0]   # エラーの文は、今回足した語を先に言う
    assert "spec_check" in new and "承認のタグ" not in new


def test_作り直しや改名だけでは_前からある語でエラーにしない(tmp_path, monkeypatch):
    """道具の同期は文書を作り直して同じ PR に足す。前からある語で、その PR を落とさない。"""
    root = _pr_repo(tmp_path)
    out = root / "deliverables"
    (out / DECISIONS).write_text("<p>まだ版が無い。承認の&#12479;&#12464;を打つ<b>か</b>、記録に書く。</p><footer>次の版</footer>", encoding="utf-8")
    (out / "DOC-R01_業務要件定義書.pptx").rename(out / "DOC-R01_業務要件の定義書.pptx")   # 名前を変え、
    deck = Presentation(out / "DOC-R01_業務要件の定義書.pptx")                          # 中身も作り直す
    for n in range(3):
        deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1)).text_frame.text = f"足した頁 {n}"
    deck.save(out / "DOC-R01_業務要件の定義書.pptx")
    (out / "DOC-R01_業務要件定義書.html").write_text("<p>spec_check で確かめる</p>", encoding="utf-8")   # 同じ文書の別の形を初めて作る
    _commit(root)
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    assert set(_levels(root).values()) == {"warn"}


def test_同じ文書で前からある語の数が増えたらエラー(tmp_path, monkeypatch):
    root = _pr_repo(tmp_path)
    (root / "deliverables" / DECISIONS).write_text("<p>承認のタグを打つ。</p><p>次も承認のタグを打つ。</p>", encoding="utf-8")
    _commit(root)
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    assert _levels(root)[DECISIONS] == "error"


def test_比べる枝が読めなければ_分けられないと_1_件知らせる(tmp_path, monkeypatch):
    root = _pr_repo(tmp_path)
    monkeypatch.setenv("GITHUB_BASE_REF", "nothing")
    got = _n5(root)
    assert {v[0] for v in got.values()} == {"warn"} and "origin/nothing" in got["deliverables"][1]


def test_git_の無い場所では_比べる枝のことを言わない(tmp_path, monkeypatch):
    """PR の CI は GITHUB_BASE_REF を全部の試験と道具に渡す。案件のリポジトリでない場所にまで知らせを足さない。"""
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    got = _n5(broken(tmp_path))
    assert "deliverables" not in got and len(got) == 3


def test_同期の枝では_足した語も警告にする(tmp_path, monkeypatch):
    """同期は様式の変わった文書と新しい文書を作る。原本に前からある語で、案件の同期の PR を落とさない（同期の枝の名前は tools/ci_scope.py）。"""
    root = _pr_repo(tmp_path)
    (root / "deliverables/DOC-R02_システム要件定義書.html").write_text("<p>spec_check で確かめる</p>", encoding="utf-8")   # 新しい文書
    _commit(root)
    monkeypatch.setenv("GITHUB_BASE_REF", "main")
    monkeypatch.setenv("GITHUB_HEAD_REF", "chore/harness-sync-0.12.0-1a2b3c4")
    assert _levels(root)["DOC-R02_システム要件定義書.html"] == "error"   # 名前だけで、同期の記録を変えていない枝は、普段の枝と同じ
    (root / ".harness").mkdir(exist_ok=True)
    (root / ".harness/lock.yaml").write_text("version: 0.12.0\n", encoding="utf-8")   # 同期は記録も書き換える
    _commit(root)
    assert set(_levels(root).values()) == {"warn"}
    assert "spec_check" in _n5(root)["DOC-R02_システム要件定義書.html"][1]
    monkeypatch.setenv("GITHUB_HEAD_REF", "feature/harness-sync-note")
    assert _levels(root)["DOC-R02_システム要件定義書.html"] == "error"
