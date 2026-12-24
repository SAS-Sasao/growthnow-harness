"""客先が読む文書に、道具の操作の語が出ない（tools/customer_words.py・spec_check の N5）。"""
import pathlib

import pytest
import yaml

import customer_words as CW
import openpyxl
import render_forms
import revisions as REV
import spec_check
from pptx import Presentation
from pptx.util import Inches

ROOT = pathlib.Path(__file__).resolve().parents[2]


def broken(root: pathlib.Path) -> pathlib.Path:
    """道具の操作の語を入れた、崩した見本の deliverables/ を持つ案件。"""
    out = root / "deliverables"
    (out / "10-pm").mkdir(parents=True)
    (out / "10-pm/DOC-P14_決定の記録.html").write_text("<p>まだ版が無い。承認の&#12479;&#12464;を打つ<b>か</b>、記録に書く。</p>", encoding="utf-8")
    deck = Presentation()
    box = deck.slides.add_slide(deck.slide_layouts[6]).shapes.add_textbox(Inches(1), Inches(1), Inches(6), Inches(1))
    box.text_frame.text = "判定の基準は spec_check で確かめる"
    deck.save(out / "DOC-R01_業務要件定義書.pptx")
    wb = openpyxl.Workbook()
    wb.active.append(["原本（YAML）から作った"])
    wb.save(out / "DOC-X01_成果物一覧.xlsx")
    # ここから下は出してよい: 作る側の頁・社内向け・案件のファイル名と設計の言葉
    (out / "_trace.html").write_text("uv run python tools/render.py で作り直す", encoding="utf-8")
    (out / "10-pm/_DOC-P90_見積内訳_社内用.html").write_text("spec_check", encoding="utf-8")
    (out / "DOC-D01_方式設計書.html").write_text("API の定義は openapi.yaml に置き、リリースのタグを打ち検証へ出す", encoding="utf-8")
    return root


def test_崩した見本の道具の語を見つける(tmp_path):
    got = CW.scan(broken(tmp_path) / "deliverables")
    assert sorted(got) == ["10-pm/DOC-P14_決定の記録.html", "DOC-R01_業務要件定義書.pptx", "DOC-X01_成果物一覧.xlsx"]
    assert got["10-pm/DOC-P14_決定の記録.html"] == ["承認のタグ"]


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


def test_版の略号は工程の名前で出す():
    """req/・spec/ は作る側の版の付け方なので、人が読む面では工程の名前にする（PJ 計画書の大日程のフェーズゲートなど）。"""
    import render_slides
    assert CW.public_versions("req/v1 要件の承認") == "要件定義 v1 要件の承認"
    assert CW.public_versions("版はspec/vNとする") == "版は設計 vNとする"
    assert CW.public_versions("/api/req/v1/orders") == "/api/req/v1/orders"
    assert CW.gate_label("req/v1", "要件の承認") == CW.gate_label("req/v1 要件の承認") == "要件の承認（v1）"
    assert CW.gate_label("spec/v1") == "設計 v1" and CW.gate_label("受入") == "受入" and CW.gate_label("受入", "受入の判定") == "受入 受入の判定"
    assert render_forms.human("spec/v1") == "設計 v1" and render_slides.human("req/v2") == "要件定義 v2"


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
