"""インフラ方針書（DOC-I01）・インフラ設計書（DOC-I02）・環境一覧（DOC-I11）・パラメータシート（DOC-I12）と、
spec_check の I1・I2・I3（tools/infra_docs.py。オーナー指示 2026-12-20）。"""
import copy
import pathlib

import pytest
import yaml

import diagrams as dg
import infra_docs as I
import render_slides as rs
import spec_check
from conftest import graded

ROOT = pathlib.Path(__file__).resolve().parents[2]

ENVS = [
    {"id": "ENV-01", "name": "PoC", "role": "画面を確かめる", "place": "Vercel ＋ Neon", "deploy_mode": "poc"},
    {"id": "ENV-02", "name": "開発", "role": "ループの出す先", "place": "AWS 東京", "deploy_mode": "aws"},
    {"id": "ENV-03", "name": "検証", "role": "結合と総合のテスト", "place": "AWS 東京", "promote_from": "ENV-02"},
    {"id": "ENV-04", "name": "本番", "role": "業務で使う", "place": "AWS 東京", "promote_from": "ENV-03"},
    {"id": "ENV-05", "name": "DR の待機", "role": "地域ごと止まったときに再開する", "place": "AWS 大阪", "copies_from": "ENV-04"},
]
ROW = {"name": "x", "policy": "y", "nf": ["NF-01"]}
POLICY = {
    "meta": {"title": "インフラ方針"},
    "principles": [{"id": "IP-01", "name": "国内に置く", "text": "国内の地域に置く"}],
    "environments": ENVS,
    "selection": [{"id": "IP-11", "name": "クラウド", "policy": "AWS", "reason": "国内に 2 地域"}],
    # クラウドの構成図の原本（2026-12-21。記載事項 IP.2.2・IP.2.3）
    "cloud": {"provider": "AWS", "env": "ENV-04", "region": "東京", "zones": ["ゾーン A（1a）", "ゾーン C（1c）"]},
    "components": [{"id": "CP-01", "name": "利用者", "area": "user", "does": "画面を使う"},
                   {"id": "CP-02", "name": "画面と API", "tech": "ECS on Fargate", "area": "app", "zones": "all", "does": "画面と API を動かす"}],
    "flows": [{"id": "FL-01", "from": "CP-01", "to": "CP-02", "what": "HTTPS"}],
    "availability": [{"id": "IP-21", **ROW, "name": "アプリの冗長"}],
    "backup": [{"id": "IP-31", **ROW, "name": "DB のバックアップ"}, {"id": "IP-32", **ROW, "name": "災害の対策"}],
    "security": [{"id": f"IP-4{i}", **ROW, "name": n} for i, n in enumerate(I.SEC_AREAS + ("ネットワークの分離",))],
    "operations": [{"id": "IP-51", **ROW, "name": "監視"}],
    "cost": [{"id": "IP-61", **ROW, "name": "費用の抑え方"}],
    "iac": [{"id": "IP-71", **ROW, "name": "IaC で作る範囲"}],
    "nonfunctional": [{"nf": "NF-01", "meets": "2 つのゾーン", "in_policy": ["IP-21"]}],
    "open_questions": [{"question": "アカウントは誰が持つか", "blocks": "開発の環境"}],
}
DESIGN = {
    "meta": {"title": "インフラ設計"},
    "environments": [{"id": e["id"], "name": e["name"], "region": "ap-northeast-1", "url": f"https://{i}.example.jp", "account": f"acct-{i}",
                      **({"deploy_mode": e["deploy_mode"]} if e.get("deploy_mode") else {})} for i, e in enumerate(ENVS)],
    "network": [{"id": "NW-01", "env": "ENV-04", "name": "本番の VPC", "cidr": "10.0.0.0/16", "routing": "公開のサブネットだけ外へ"}],
    "traffic": [{"id": "TR-01", "env": "ENV-04", "from": "インターネット", "to": "ロードバランサー", "port": 8080}],
    "services": [{"id": "SV-01", "env": "ENV-04", "name": "画面と API", "service": "ECS", "size": "1 vCPU", "units": "2"}],
    "iam": [{"id": "IM-01", "env": "ENV-04", "name": "デプロイのロール", "allows": "サービスの更新だけ"}],
    "secrets": [{"id": "SK-01", "name": "DB のパスワード", "place": "Secrets Manager"}],
    "encryption": [{"id": "EC-01", "of": "DB", "method": "保存の暗号化"}],
    "monitoring": [{"id": "MN-01", "env": "ENV-04", "item": "死活", "threshold": "2 回続けて応答なし", "notify": "保守"}],
    "backup": [{"id": "BK-01", "env": "ENV-04", "of": "DB", "frequency": "毎日", "keep": "7 世代"}],
    "deploy_flow": [{"id": "DF-01", "step": "本番へ", "action": "同じイメージを上げる", "env": ["ENV-03", "ENV-04"]},
                    {"id": "DF-02", "step": "ローカル", "action": "手元で確かめる", "env": "—"}],
    "costs": [{"id": "CS-01", "env": "ENV-04", "item": "アプリ", "monthly": "約 6 万円"}],
}


def codes(out):
    return [(lv, c.split(".")[0]) for lv, c, _ in out]


def test_環境の並びは反映の流れが_1_段目で_写しは元の真下_単独は_2_段目():
    m = {e["id"]: e for e in I.env_model(POLICY)}
    assert [m[i]["col"] for i in ("ENV-02", "ENV-03", "ENV-04")] == [0, 1, 2]
    assert {m[i]["row"] for i in ("ENV-02", "ENV-03", "ENV-04")} == {0}
    assert (m["ENV-05"]["row"], m["ENV-05"]["col"]) == (1, 2)          # 本番の真下
    assert m["ENV-01"]["row"] == 1 and m["ENV-01"]["col"] != 2         # PoC は流れの外
    assert [i for i, e in m.items() if e["last"]] == ["ENV-04"]        # 太い枠は流れの最後（本番）


def test_設計があれば箱の_2_行目はリージョンとアカウント():
    m = {e["id"]: e for e in I.env_model(POLICY, DESIGN)}
    assert I.env_lines(m["ENV-04"])[1] == "ap-northeast-1・acct-3"
    assert I.env_lines({**m["ENV-04"], "sub": ""})[1] == "AWS 東京"


def test_環境の全体像の図を描ける_方針が無ければ描けない理由():
    html = dg.render_figure("environments", {"infra-policy": POLICY}, doc_id="T")
    assert "fig-missing" not in html and "…" not in html
    assert all(e["name"] in html for e in ENVS) and "反映" in html and "複製" in html
    assert "実装のデプロイ: AWS へのデプロイ" in html
    html2 = dg.render_figure("environments", {"infra-policy": POLICY, "infra-design": DESIGN}, doc_id="T", of="design")
    assert "acct-3" in html2
    assert "fig-missing" in dg.render_figure("environments", {}, doc_id="T")


def test_決まった値は人が読む言葉で出す():
    assert I.mode_text("aws") == "AWS へのデプロイ" and I.mode_text("poc") == "簡易デプロイ（PoC）" and I.mode_text("x") == "x"
    assert rs.value_text("deploy_mode", "local") == "ローカルで実施まで"
    assert rs.value_text("port", 8080) == "8080"                        # 桁の区切りを入れない
    assert rs.value_text("name", "aws") is None


def test_方針の検査_そろっていれば何も言わない():
    assert graded(I.check_policy(POLICY, None, "req", I.load_checklist(ROOT)), "req") == []


def test_方針が無ければ_計画がある案件で警告_要件の承認でエラー():
    assert I.check_policy({}, None, None, has_plan=False) == []
    assert codes(I.check_policy({}, None, None, has_plan=True)) == [("warn", "I1")]
    assert codes(graded(I.check_policy({}, None, "req"), "req")) == [("error", "I1")]


def test_方針の記載事項の空きとセキュリティの観点の欠け():
    doc = copy.deepcopy(POLICY)
    doc["security"] = [r for r in doc["security"] if r["name"] != "ログ"]
    doc.pop("cost")
    cl = I.load_checklist(ROOT)
    out = I.check_policy(doc, None, None, cl)
    msgs = " ".join(m for _, _, m in out)
    assert "ログ" in msgs and "コストの方針" not in msgs and "費用を抑える方針" in msgs
    assert {lv for lv, _, _ in out} == {"warn"}
    assert {lv for lv, _, _ in graded(I.check_policy(doc, None, "req", cl), "req")} == {"error"}


def test_方針の形の誤りはいつもエラー():
    doc = copy.deepcopy(POLICY)
    doc["selection"].append({"id": "IP-12", "policy": "名前の無い行"})
    doc["environments"][2] = {**doc["environments"][2], "deploy_mode": "gcp"}
    doc["environments"][3] = {**doc["environments"][3], "promote_from": "ENV-99"}
    doc["environments"][4] = {**doc["environments"][4], "deploy_mode": "aws"}      # aws の出す先が 2 つ
    out = I.check_policy(doc, None, None)
    errs = [m for lv, c, m in out if lv == "error" and c == "I1"]
    assert any("項目 が無い" in m for m in errs)
    assert any("gcp" in m for m in errs)
    assert any("ENV-99" in m for m in errs)
    assert any("aws の出す先が 2 つ" in m for m in errs)


def test_インフラが受ける区分の非機能要件が方針に無いと警告():
    nfr = {"items": [{"id": "NF-01", "category": "可用性"}, {"id": "NF-09", "category": "セキュリティ"}, {"id": "NF-10", "category": "性能・拡張性"}]}
    msgs = [m for _, c, m in I.check_policy(POLICY, nfr, None) if c == "I1"]
    assert len(msgs) == 1 and "NF-09" in msgs[0]


def test_設計の検査_そろっていれば何も言わない():
    assert I.check_design(DESIGN, POLICY, "spec") == []


def test_設計が無ければ_設計の承認でエラー():
    assert I.check_design({}, POLICY, None, has_design=False) == []
    assert codes(I.check_design({}, POLICY, None, has_design=True)) == [("warn", "I2")]
    assert codes(graded(I.check_design({}, POLICY, "spec"), "spec")) == [("error", "I2")]


def test_設計の節が空_無い環境を指す_方針との食い違い():
    doc = copy.deepcopy(DESIGN)
    doc["costs"] = []
    doc["monitoring"][0]["env"] = "ENV-77"
    doc["environments"] = [e for e in doc["environments"] if e["id"] != "ENV-05"] + [{"id": "ENV-09", "name": "余り", "region": "r", "url": "u"}]
    doc["environments"][1] = {**doc["environments"][1], "deploy_mode": "poc"}       # 方針は aws
    out = I.check_design(doc, POLICY, None)
    got = {(lv, c) for lv, c, _ in out}
    msgs = " ".join(m for _, _, m in out)
    assert ("warn", "I2") in got and "コストの見積" in msgs
    assert ("error", "I2") in got and "ENV-77" in msgs
    assert ("warn", "I3") in got and "ENV-09" in msgs and "ENV-05" in msgs
    assert ("error", "I3") in got and "方針（aws）と設計（poc）" in msgs
    assert {lv for lv, c, _ in graded(I.check_design(doc, POLICY, "spec"), "spec") if c == "I3"} == {"error"}


def test_spec_check_は原本の置き場所で_I1_I2_を出す(tmp_path):
    from test_spec_check import OK_REQ, make
    files = dict(OK_REQ)
    files["docs/01-requirements/04-plan/plan.yaml"] = "meta: {title: PJ 計画}\npurpose: []\n"
    root = make(tmp_path, files)
    rep = spec_check.run(root, None, False)
    i1 = [i for i in rep.items if i["code"] == "I1"]
    assert i1 and i1[0]["level"] == "warn" and i1[0]["where"] == I.POLICY_PATH
    assert any(i["code"] == "I1" and i["level"] == "error" for i in spec_check.run(root, "req", False).items)
    assert any(i["code"] == "I2" and i["level"] == "error" for i in spec_check.run(root, "spec", False).items)
    (root / I.POLICY_PATH).write_text(yaml.safe_dump(POLICY, allow_unicode=True), encoding="utf-8")
    (root / I.DESIGN_PATH).parent.mkdir(parents=True)
    (root / I.DESIGN_PATH).write_text(yaml.safe_dump(DESIGN, allow_unicode=True), encoding="utf-8")
    left = [i for i in spec_check.run(root, "spec", False).items if i["code"] in ("I1", "I2", "I3")]
    assert left == [], left


@pytest.mark.parametrize("kind,sheets", [("env", {"環境一覧"}), ("params", {"ネットワーク", "通信の許可", "構成", "権限", "秘密情報", "暗号", "監視", "バックアップ"})])
def test_環境一覧とパラメータシートの_Excel(tmp_path, kind, sheets):
    from openpyxl import load_workbook
    p = tmp_path / "x.xlsx"
    assert I.build_xlsx(kind, {"infra-policy": POLICY, "infra-design": DESIGN}, p, "2026-12-20") == []
    wb = load_workbook(p)
    assert sheets <= set(wb.sheetnames)
    vals = {str(c.value) for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value is not None}
    assert not {"deploy_mode", "routing", "units", "infra-design.yaml"} & vals      # YAML の項目名・ファイル名を出さない
    if kind == "env":
        assert "AWS へのデプロイ" in vals and "本番" in vals and "検証" in vals   # 前の環境は名前で
    else:
        assert "本番" in vals and "ENV-04" not in {str(c.value) for c in wb["監視"]["A"]}
    assert I.build_xlsx(kind, {}, tmp_path / "y.xlsx") and not (tmp_path / "y.xlsx").exists()


def test_対応表の章とスライドの種類():
    assert "environments" in rs.RENDERERS and "environments" in dg.KINDS
    for f in ("i01.yaml", "i02.yaml"):
        m = yaml.safe_load((ROOT / "templates/slides" / f).read_text(encoding="utf-8"))
        # 環境の全体像の図は方針書だけに置く（オーナー指摘 146: 方針書と設計書の重なりを消す）
        assert any(s.get("type") == "environments" for s in m["slides"]) == (f == "i01.yaml"), f
        for s in m["slides"]:
            assert s["type"] in rs.RENDERERS or s["type"] in ("chapter", "appendix"), s["type"]
    cov = rs.coverage(ROOT / "templates/slides/i01.yaml")
    assert cov["infra-policy.yaml"]["missing"] == []


def test_スライドは崩れ_0_で環境の箱と線を描き_YAML_の項目名を出さない(tmp_path):
    from pptx import Presentation
    root = tmp_path / "case"
    (root / "docs").mkdir(parents=True)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, doc in ((I.POLICY_PATH, POLICY), (I.DESIGN_PATH, DESIGN)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tpl = rs.build_template(tmp_path / "t.pptx")
    for f in ("i01.yaml", "i02.yaml"):
        res = rs.render(root, tmp_path / "out", rs.SLIDES_DIR / f, tpl)
        assert rs.check_pptx(pathlib.Path(res["path"])) == [], f
        prs = Presentation(res["path"])
        env = [s for s in prs.slides if any(sh.name.startswith("環境:") for sh in s.shapes)]
        assert len(env) == (1 if f == "i01.yaml" else 0), f
        if env:
            names = {sh.name for sh in env[0].shapes}
            assert {f"環境:{e['name']}" for e in ENVS} <= names
            assert "線:ENV-02→ENV-03" in names and "線:ENV-04→ENV-05" in names
        text = " ".join(sh.text_frame.text for s in prs.slides for sh in s.shapes if sh.has_text_frame)
        assert "deploy_mode" not in text and ".yaml" not in text


def test_自分を指す行は線を引かず_枝分かれでも負の幅の図形を作らない():
    from pptx import Presentation
    from pptx.util import Inches
    one = {"environments": [{"id": "ENV-01", "name": "開発", "promote_from": "ENV-01", "copies_from": "ENV-01"}]}
    assert [(e["promote"], e["copies"]) for e in I.env_model(one)] == [("", "")]
    branch = {"environments": [{"id": i, "name": i, **({"promote_from": p} if p else {})}
                               for i, p in (("ENV-01", ""), ("ENV-02", "ENV-01"), ("ENV-03", "ENV-02"), ("ENV-04", "ENV-02"))]}
    for pol in (one, branch):
        prs = Presentation()
        slide = prs.slides.add_slide(prs.slide_layouts[6])
        placed, _ = I.slide_layout(I.env_model(pol), Inches(0.5), Inches(1.5), Inches(9), rs)
        I.draw_environments(slide, placed, rs)
        assert [s.name for s in slide.shapes if s.width < 0 or s.height < 0] == []
