"""クラウドの構成図（cloud_overview。tools/cloud_figure.py）と spec_check の I4・I5・I3（オーナー指示 2026-12-21
「インフラ方針書にクラウド環境の全体図がほしい」）。図の値は架空の構成。"""
import copy
import pathlib
import re

import pytest
import yaml

import cloud_figure as CF
from conftest import graded
import diagrams as dg
import infra_docs as I
import render_slides as rs

ROOT = pathlib.Path(__file__).resolve().parents[2]


def C(i, name, area, does="", tech="", zones=None, source=None):
    r = {"id": f"CP-{i:02d}", "name": name, "area": area}
    for k, v in (("does", does), ("tech", tech), ("zones", zones), ("source", source)):
        if v:
            r[k] = v
    return r


def F(i, a, b, what):
    return {"id": f"FL-{i:02d}", "from": f"CP-{a:02d}", "to": f"CP-{b:02d}", "what": what}


COMPONENTS = [
    C(1, "社内の利用者", "user", "本社・営業所・倉庫の PC で使う"),
    C(2, "医療機関の担当者", "user", "注文と消費の報告をする"),
    C(3, "配信と WAF", "edge", "画面を配信し、不正な通信を止める", "Amazon CloudFront・AWS WAF"),
    C(4, "ロードバランサー", "public", "2 つのゾーンのコンテナへ振り分ける", "ALB", "all", ["AR-21"]),
    C(5, "画面と API", "app", "画面と API を動かすコンテナ", "ECS on Fargate", "all", ["AR-06"]),
    C(6, "定時のジョブ", "app", "連携の送り受けと月末の締め", "AWS Fargate"),
    C(7, "DB", "data", "書き込みと読み取りの 2 台", "Aurora PostgreSQL", "all", ["AR-07"]),
    C(8, "ファイルの置き場", "regional", "請求書の PDF と連携のファイル", "Amazon S3"),
    C(9, "医療機関の認証", "regional", "担当者のログインと多要素認証", "Amazon Cognito"),
    C(10, "秘密情報", "regional", "DB のパスワードと SFTP の鍵", "AWS Secrets Manager"),
    C(11, "監視とログ", "regional", "死活・応答の時間・失敗を見て知らせる", "Amazon CloudWatch"),
    C(12, "スケジューラ", "regional", "定時のジョブを起動する", "Amazon EventBridge"),
    C(13, "倉庫管理のシステム", "external", "出荷の指示と実績を SFTP で受け渡す"),
    C(14, "社内の認証の仕組み", "external", "社内の利用者のシングルサインオン"),
]
FLOWS = [F(1, 1, 3, "社内の画面"), F(2, 2, 3, "注文と報告"), F(3, 3, 4, "HTTPS"), F(4, 4, 5, "振り分け"), F(5, 5, 7, "業務のデータ"),
         F(6, 6, 7, "連携と締め"), F(7, 5, 8, "PDF"), F(8, 6, 13, "SFTP"), F(9, 5, 9, "ログインの確かめ"), F(10, 5, 10, "秘密の読み取り"),
         F(11, 5, 11, "ログ"), F(12, 5, 14, "シングルサインオン"), F(13, 12, 6, "起動"), F(14, 6, 8, "連携のファイル")]
POLICY = {
    "cloud": {"provider": "AWS", "env": "ENV-05", "account": "本番のアカウント", "region": "東京（ap-northeast-1）",
              "zones": ["ゾーン A（1a）", "ゾーン C（1c）"]},
    "components": COMPONENTS,
    "flows": FLOWS,
}
DESIGN = {
    "network": [{"id": "NW-02", "env": "ENV-05", "name": "公開のサブネット", "cidr": "10.50.0.0/24・10.50.1.0/24", "area": "public"},
                {"id": "NW-03", "env": "ENV-05", "name": "アプリのサブネット", "cidr": "10.50.10.0/24・10.50.11.0/24", "area": "app"},
                {"id": "NW-09", "env": "ENV-02", "name": "開発のサブネット", "cidr": "10.20.0.0/24", "area": "public"}],
    "traffic": [{"id": "TR-03", "env": "ENV-05", "from": "ロードバランサー", "to": "アプリ", "port": "8080", "flow": "FL-04"}],
    "services": [{"id": "SV-01", "env": "ENV-05", "name": "画面と API", "service": "ECS on Fargate", "size": "1 vCPU・2 GB",
                  "units": "2（最大 6）", "component": "CP-05"}],
}


def html_of(policy, design=None):
    data = {"infra-policy": policy, "infra-design": design}
    return dg.render_figure("cloud_overview", data, doc_id="DOC-I01", **({"of": "design"} if design else {}))


def built(policy, design=None):
    m = CF.model(policy, design)
    return m, CF.build(m, W=980, pts=[12.0], room=None, measure=lambda t, w, s: dg.text_h(t, w, s), textw=CF._html_textw)


def test_原本が無ければ描かない理由():
    assert "fig-missing" in html_of({"cloud": {"provider": "AWS"}})
    assert CF.model({}) is None


def test_要素を区画の入れ子に置き_線は箱を通らず交わらず_名前は線に重ならない():
    m, res = built(POLICY)
    pr = res["problems"]
    assert pr["through"] == [] and pr["unrouted"] == [] and pr["cross"] == [] and pr["label"] == []
    assert pr["overlap"] == [] and CF.overlaps(res["routes"]) == []   # 同じ所から出る線どうしも重ねて走らせない
    lay = res["lay"]
    kinds = {f["kind"] for f in lay["frames"]}
    assert {"cloud", "region", "vpc", "zone", "subnet"} <= kinds
    ids = {b["id"] for b in lay["boxes"]}
    assert {c["id"] for c in COMPONENTS} <= ids
    assert {"CP-04#2", "CP-05#2", "CP-07#2"} <= ids               # 2 つ目のゾーンの写し
    assert "CP-06#2" not in ids                                 # すべてのゾーンに置かない要素は写さない
    vpc = next(f for f in lay["frames"] if f["kind"] == "vpc")
    for b in lay["boxes"]:                                      # VPC の中の区画の箱は VPC の枠の中、地域のサービスは外
        inside = vpc["x"] <= b["x"] and b["x"] + b["w"] <= vpc["x"] + vpc["w"] and vpc["y"] <= b["y"] and b["y"] + b["h"] <= vpc["y"] + vpc["h"]
        assert inside == (b["node"]["area"] in CF.VPC_AREAS), b["id"]
    for lb in res["labels"]:                                    # 線の名前（ID）は箱にも重ならない
        for b in lay["boxes"]:
            assert not CF._overlap((lb["x"], lb["y"], lb["w"], lb["h"]), (b["x"], b["y"], b["w"], b["h"]), 0), (lb, b["id"])


def test_HTML_はアイコンと箱へのリンクと_ID_を出す():
    html = html_of(POLICY)
    assert "fig-missing" not in html and 'id="fig-cloud"' in html
    for c in COMPONENTS:
        assert f'href="#id-{c["id"]}"' in html and f">{c['id']}</text>" in html
    assert "画面を配信し" in html                                # していることが箱に出る
    assert html.count("<svg") > 10                              # サービスのアイコン（AWS）


def test_AWS_でなければアイコン無しの箱で描く():
    pol = copy.deepcopy(POLICY)
    pol["cloud"]["provider"] = "さくらのクラウド"
    for c in pol["components"]:
        c["tech"] = "自前のサーバ" if c.get("tech") else ""
    m, res = built(pol)
    assert not m["aws"] and all(n["icon"] is None for n in m["nodes"] if n["area"] != "user")
    assert res["problems"]["through"] == [] and res["problems"]["unrouted"] == []
    assert "fig-missing" not in html_of(pol)


def test_VPC_もゾーンも無い構成も描ける():
    pol = {"cloud": {"provider": "Vercel ＋ Neon"},
           "components": [C(1, "利用者", "user", "画面を使う"), C(2, "画面と API", "edge", "画面を出す"),
                          C(3, "DB", "regional", "データを持つ"), C(4, "外部", "external", "連携する")],
           "flows": [F(1, 1, 2, "HTTPS"), F(2, 2, 3, "SQL"), F(3, 2, 4, "連携")]}
    m, res = built(pol)
    assert not {f["kind"] for f in res["lay"]["frames"]} & {"vpc", "zone", "subnet"}
    assert res["problems"]["through"] == [] and res["problems"]["unrouted"] == []


def test_知らない区画は地域のサービスに置き_注記に出す():
    pol = copy.deepcopy(POLICY)
    pol["components"][7]["area"] = "どこか"
    m, res = built(pol)
    assert m["guessed"] and any("推したもの" in t for t in CF.notes_of(res, m))


def test_詳しい版は設計の値を重ねる_環境の違う行は使わない():
    m, res = built(POLICY, DESIGN)
    assert m["detail"]
    assert m["heads"]["public"] == "1a 10.50.0.0/24\n1c 10.50.1.0/24"          # ゾーンごとのアドレス（開発の行は使わない）
    assert next(f for f in m["flows"] if f["id"] == "FL-04")["label"] == "TR-03 ポート 8080"
    assert next(n for n in m["nodes"] if n["id"] == "CP-05")["extra"] == "1 vCPU・2 GB・台数 2（最大 6）"
    assert res["lay"]["compact"]                                               # していることは方針の図にある
    html = html_of(POLICY, DESIGN)
    assert 'id="fig-cloud-design"' in html and "10.50.10.0/24" in html


def test_I4_構成が無い_提供元が無い_は警告で要件の承認ではエラー():
    assert CF.check(None) == []                                                 # 方針そのものが無いのは I1
    out = CF.check({"selection": []})
    assert [(lv, c) for lv, c, _ in out] == [("warn", "I4")]
    assert [(lv, c) for lv, c, _ in graded(CF.check({"selection": []}, release="req"), "req")] == [("error", "I4")]
    pol = copy.deepcopy(POLICY)
    del pol["cloud"]["provider"]
    pol["flows"] = []
    got = CF.check(pol)
    assert {(lv, c) for lv, c, _ in got} == {("warn", "I4")} and len(got) == 2


def test_I4_形の誤りはいつもエラー():
    pol = copy.deepcopy(POLICY)
    pol["components"].append(dict(pol["components"][0]))                       # ID の重なり
    pol["components"].append({"id": "CP-90", "area": "どこか"})                # 名前が無い・知らない区画
    pol["flows"].append({"id": "FL-90", "from": "CP-01", "to": "CP-99"})       # 無い要素を指す
    msgs = [m for lv, c, m in CF.check(pol) if lv == "error" and c == "I4"]
    assert any("2 つある" in m for m in msgs) and any("名前が無い" in m for m in msgs)
    assert any("区画「どこか」" in m for m in msgs) and any("CP-99" in m for m in msgs)


def test_I4_そろっていれば何も言わない():
    arch = {"items": [{"id": "AR-06", "choice": "コンテナ（Amazon ECS on AWS Fargate）"}, {"id": "AR-07", "choice": "Amazon Aurora PostgreSQL"},
                      {"id": "AR-21", "choice": "ロードバランサー"}]}
    assert CF.check(POLICY, arch, {"items": [{"id": "TS-01", "choice": "Python"}]}, release="req") == []


def test_I5_方式設計と技術スタックとの食い違いは警告():
    arch = {"items": [{"id": "AR-06", "choice": "Python と FastAPI のアプリ"},                 # 種類の違う技術だけ → 言わない
                      {"id": "AR-07", "choice": "Amazon DynamoDB に置く"},                    # DB の種類で食い違う
                      {"id": "AR-20", "choice": "Microsoft Azure の東日本に置く"}]}           # クラウドが違う
    ts = {"items": [{"id": "TS-09", "choice": "AWS・Azure・Google Cloud から選ぶ"},            # 候補の中に AWS がある → 言わない
                    {"id": "TS-10", "choice": "Google Cloud の Cloud Run"}]}
    out = CF.check(POLICY, arch, ts)
    msgs = [m for lv, c, m in out if c == "I5"]
    assert all(lv == "warn" for lv, c, _ in out if c == "I5")
    assert any("AR-21 が方式設計" in m for m in msgs)                                         # 根拠の AR が無い
    assert any("「DB」" in m and "Amazon DynamoDB" in m for m in msgs)
    assert not any("「画面と API」" in m for m in msgs)
    assert any("AR-20" in m and "Azure" in m for m in msgs) and any("TS-10" in m for m in msgs)
    assert not any("TS-09" in m for m in msgs)


def test_I3_設計が当てる区画_流れ_要素が方針に無いとエラー():
    des = copy.deepcopy(DESIGN)
    des["network"][0]["area"] = "dmz"
    des["traffic"][0]["flow"] = "FL-99"
    des["services"][0]["component"] = "CP-99"
    out = I.check_cloud_refs(POLICY, des)
    assert len(out) == 3 and all(lv == "error" and c == "I3" for lv, c, _ in out)
    assert I.check_cloud_refs(POLICY, DESIGN) == []


def test_点検表に構成図の項目がある():
    items = {it["id"]: it for it in I.load_checklist(ROOT)["items"]}
    assert items["IP.2.2"]["key"] == "components" and items["IP.2.3"]["key"] == "flows"
    text = (ROOT / "docs/documents.yaml").read_text(encoding="utf-8")
    assert "kind: cloud_overview, purpose" in text and "kind: cloud_overview, of: design" in text


@pytest.fixture(scope="module")
def deck(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("cloud")
    root = tmp / "case"
    (root / "docs").mkdir(parents=True)
    (root / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    import test_infra_docs as T
    pol = {**copy.deepcopy(T.POLICY), **copy.deepcopy(POLICY)}
    des = copy.deepcopy(T.DESIGN)
    for k, v in DESIGN.items():
        des[k] = des.get(k, []) + v
    for rel, doc in ((I.POLICY_PATH, pol), (I.DESIGN_PATH, des)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    tpl = rs.build_template(tmp / "t.pptx")
    return [rs.render(root, tmp / "out", rs.SLIDES_DIR / f, tpl)["path"] for f in ("i01.yaml", "i02.yaml")]


def test_スライドは_1_枚に収まり_線は箱と線の名前を横切らず_交わらず_字は_8pt_以上(deck):
    from pptx import Presentation
    from pptx.util import Pt
    for path in deck:
        assert [p for p in rs.check_pptx(pathlib.Path(path)) if p.get("fatal") or "クラウド" in str(p)] == [], path
        prs = Presentation(path)
        sl = [s for s in prs.slides if any(sh.name.startswith("構成:") for sh in s.shapes)]
        assert len(sl) == 1, path
        s = sl[0]
        assert rs.line_crossings(s) == [] and rs.line_cross_warnings(s) == [] and rs.line_overlaps(s) == []
        names = {sh.name for sh in s.shapes}
        assert {f"構成:{c['id']}" for c in COMPONENTS} <= names
        assert any(n.startswith("流れの名前:") for n in names) and any(n.startswith("線:CP-") for n in names)
        sizes = [r.font.size for sh in s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
        assert min(sizes) >= Pt(8)
        bottom = max(sh.top + sh.height for sh in s.shapes if sh.name.startswith(("構成", "区画", "線:", "流れの名前:")))
        assert bottom <= rs.BODY_BOTTOM
        text = " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)
        assert ".yaml" not in text and "components" not in text and "regional" not in text


def test_スライドの検査は構成図の線が線の名前を横切ると致命():
    from pptx import Presentation
    from pptx.util import Inches
    prs = Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    a = s.shapes.add_shape(1, Inches(1), Inches(1), Inches(1), Inches(0.5))
    a.name = "構成:CP-01"
    b = s.shapes.add_shape(1, Inches(4), Inches(1), Inches(1), Inches(0.5))
    b.name = "構成:CP-02"
    lb = s.shapes.add_textbox(Inches(2.5), Inches(1.1), Inches(0.6), Inches(0.3))
    lb.name = "流れの名前:FL-09"
    lb.text_frame.text = "ログ"
    rs._seg(s, (Inches(2), Inches(1.25)), (Inches(4), Inches(1.25)), None, None, True, False, rs.INK, "線:CP-01→CP-02（1/1）")
    got = rs.line_crossings(s)
    assert any(g["kind"] == "線が線の名前に重なる" and g["fatal"] for g in got)


def test_入らなければゾーンの帯をまとめ_重ねた箱にする_それでも入らなければしていることを外す():
    m = CF.model(POLICY)
    kw = dict(W=888, measure=lambda t, w, s: dg.text_h(t, w, s), textw=CF._html_textw)
    full = CF.layout(m, pt=9, **kw)
    merged = CF.layout(m, pt=9, zmerge=True, **kw)
    assert merged["h"] < full["h"] and merged["zmerge"]
    assert not any(b["copy"] for b in merged["boxes"])
    assert {b["id"] for b in merged["boxes"] if b.get("stack")} == {"CP-04", "CP-05", "CP-07"}
    assert "重ねた箱" in CF.legend_text(m, True) and "写し" in CF.legend_text(m, False)
    res = CF.build(m, pts=[9.0, 8.5, 8.0], room=merged["h"] + 1, **kw)
    assert res["fit"] and not res["lay"]["compact"]
    tiny = CF.build(m, pts=[8.0], room=60, **kw)       # どれも入らない: いちばん低い置き方で描き、入らないことを返す
    assert not tiny["fit"] and tiny["lay"]["compact"]


def test_8pt_を許すのは構成図の枚の構成図の図形だけ(tmp_path):
    from pptx import Presentation
    from pptx.util import Inches, Pt

    def deck(with_box):
        prs = Presentation()
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if with_box:
            b = s.shapes.add_shape(1, Inches(1), Inches(1), Inches(1), Inches(0.5))
            b.name = "構成:CP-01"
        t = s.shapes.add_textbox(Inches(3), Inches(1), Inches(2), Inches(0.5))
        t.name = "区画の名前"                                   # エスカレーションの図も同じ名前を使う
        t.text_frame.text = "公開のサブネット"
        t.text_frame.paragraphs[0].runs[0].font.size = Pt(8)
        p = tmp_path / f"d{int(with_box)}.pptx"
        prs.save(p)
        return [x for x in rs.check_pptx(p, toc=False) if "未満の字" in x["kind"]]

    assert deck(True) == []
    assert deck(False) and deck(False)[0]["kind"] == f"{rs.MIN_PT:g}pt 未満の字"


# ---- 追いの直し（2026-12-21 スライドの見え方の指摘: 線の束・回り込み・枠の線に沿う線・語の途中の改行）
def _two_box_lay(h1=40.0, h2=60.0, stack=False, frames=()):
    """箱 2 つだけの配置（線の道の検査用）。"""
    def bx(i, x, y, h):
        return {"id": f"CP-{i:02d}", "node": {"id": f"CP-{i:02d}", "area": "app"}, "copy": False, "x": x, "y": y, "w": 80.0, "h": h,
                "lines": [], "stack": stack and i == 1}
    boxes = [bx(1, 20, 40, h1), bx(2, 200, 30, h2)]
    obs = [(b["x"], b["y"], b["w"] + (CF.STACK if b.get("stack") else 0), b["h"] + (CF.STACK if b.get("stack") else 0), b["id"])
           for b in boxes]
    return {"w": 320.0, "h": 160.0, "pt": 9.0, "boxes": boxes, "obstacles": obs, "frames": list(frames)}


def test_向かい合う箱は高さが違っても曲がらずにまっすぐ結ぶ():
    for stack in (False, True):                      # 重ねた箱（すべてのゾーンに置く要素）の右の口は後ろの箱の線から出す
        lay = _two_box_lay(stack=stack)
        r = CF.route_all(lay, [{"id": "FL-01", "from": "CP-01", "to": "CP-02", "label": "振り分け"}])[0]
        assert len(r["pts"]) == 2 and r["pts"][0][1] == r["pts"][1][1], (stack, r["pts"])
        assert r["pts"][0][0] == pytest.approx(100 + (CF.STACK if stack else 0))


def test_同じ所から出る線も重ねて走らせず_間を取ってずらす():
    lay = _two_box_lay()
    flows = [{"id": f"FL-0{i}", "from": "CP-01", "to": "CP-02", "label": ""} for i in (1, 2, 3)]
    rs_ = CF.route_all(lay, flows)
    assert CF.overlaps(rs_) == []
    gap = CF._gap(lay)
    ys = sorted(r["pts"][0][1] for r in rs_)              # 3 本とも別の高さで出る（間は _gap の 6 割以上）
    assert all(b - a >= gap * 0.6 - 1e-6 for a, b in zip(ys, ys[1:])), ys


def test_重なって走る線を数える_同じ所から出る線どうしも():
    a = {"flow": {"id": "FL-01", "from": "CP-01", "to": "CP-02"}, "pts": [(0, 10), (100, 10)]}
    b = {"flow": {"id": "FL-02", "from": "CP-01", "to": "CP-03"}, "pts": [(50, 11), (150, 11)]}   # 間 1・共有 50
    c = {"flow": {"id": "FL-03", "from": "CP-04", "to": "CP-05"}, "pts": [(50, 20), (150, 20)]}   # 間 10
    d = {"flow": {"id": "FL-04", "from": "CP-04", "to": "CP-05"}, "pts": [(98, 30), (200, 30)]}
    e = {"flow": {"id": "FL-05", "from": "CP-06", "to": "CP-05"}, "pts": [(0, 30), (100, 30)]}    # 共有 2（端が触れるだけ）
    assert CF.overlaps([a, b, c, d, e]) == [("FL-01", "FL-02")]


def test_枠の線に沿う線は内か外へずらす():
    fr = {"kind": "vpc", "x": 0.0, "y": 100.0, "w": 320.0, "h": 50.0}
    lay = _two_box_lay(frames=[fr])
    r = {"flow": {"id": "FL-01", "from": "CP-01", "to": "CP-02"}, "pts": [(60.0, 80.0), (60.0, 100.0), (240.0, 100.0), (240.0, 90.0)]}
    assert CF.border_runs(lay, [r]) == [("FL-01", "vpc")]
    moved = CF.nudge(lay, [r])
    assert CF.border_runs(lay, moved) == []
    assert all(abs(y - 100.0) >= CF._gap(lay) - 1e-6 for _, y in moved[0]["pts"][1:3])


def test_アイコンの右で語の途中で折れる名前はアイコンの下に置き_列を広げる():
    def meas(t, w, z):                                        # 1 字 z 幅、字の途中で折る見積もり
        per = max(1, int(w // z))
        return sum(-(-len(x) // per) for x in t.split("\n")) * z * 1.3
    nw, head, _, below = CF.box_parts([("name", "ロードバランサー")], 100, 9, 8, 8, 17, 4, meas, True)
    assert below and nw == 92 and head > 17
    _, _, _, below = CF.box_parts([("name", "ロードバランサー")], 100, 9, 8, 8, 17, 4, meas, False)   # HTML は今までどおり
    assert not below
    assert CF.words("社内の利用者のシングルサインオン") == ["社内の", "利用者の", "シングルサインオン"]
    m = CF.model(POLICY)
    E = 12700
    res = CF.slide_build(m, rs, rs.W - 2 * rs.MARGIN, int(300 * E))
    assert res["problems"]["words"] == []


def test_スライドの検査は構成図の線どうしが重なって走ると致命():
    from pptx import Presentation
    from pptx.util import Inches, Pt

    def slide(with_box, dy):
        prs = Presentation()
        s = prs.slides.add_slide(prs.slide_layouts[6])
        if with_box:
            s.shapes.add_shape(1, Inches(5), Inches(3), Inches(1), Inches(0.5)).name = "構成:CP-09"
        rs._seg(s, (Inches(1), Inches(1)), (Inches(4), Inches(1)), None, None, True, False, rs.INK, "線:CP-01→CP-02（1/2）")
        rs._seg(s, (Inches(2), Inches(1) + Pt(dy)), (Inches(5), Inches(1) + Pt(dy)), None, None, True, False, rs.INK, "線:CP-01→CP-03（1/1）")
        return s

    got = rs.line_overlaps(slide(True, 1))
    assert got and got[0]["kind"] == "線どうしが重なって走る"
    assert rs.line_overlaps(slide(True, 5)) == []            # 間 5pt は別の線
    assert rs.line_overlaps(slide(False, 1)) == []           # 構成図でも業務フローでもない枚は見ない（業務フローの決めは test_line_overlaps.py）
    assert rs.line_overlaps(slide(False, 1), everywhere=True)


def test_HTML_の構成図は_語の区切りで折り直しても_箱と出る中身を変えない(monkeypatch):
    """行の数が変わると箱の高さと線の引き方が変わり、「していること」を外す方が選ばれて中身が消えた（backlog 618）。"""
    import line_breaks as LB

    def shape(html):
        return ([re.sub(r' id="[^"]*"', "", x) for x in re.findall(r"<rect[^>]*>", html)],   # アイコンの id は描くたびの通し番号
                "".join(re.sub(r"<[^>]+>", "", html).split()))

    pol = copy.deepcopy(POLICY)
    for c in pol["components"]:
        if c.get("does"):
            c["does"] += "。受注から入金の消し込みまでの記録を引き当てて確かめる"
    got = html_of(pol)
    monkeypatch.setattr(LB, "mend", lambda text, lines, *a, **k: lines)
    plain = html_of(pol)
    assert shape(got) == shape(plain)
