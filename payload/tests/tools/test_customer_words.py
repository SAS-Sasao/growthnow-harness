"""客先が読む文書に、道具の操作の語が出ない（tools/customer_words.py・spec_check の N5）。"""
import pathlib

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


@pytest.mark.parametrize("text", ["対応工数を書く", "指摘の密度", "指摘効率"])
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
