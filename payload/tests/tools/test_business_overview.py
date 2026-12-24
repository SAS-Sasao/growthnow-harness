"""業務全体図（tools/business_overview.py・diagrams の business_overview・スライドの business_overview・DOC-R01 の 3 章）。"""
import itertools
import pathlib
import re
import xml.etree.ElementTree as ET

import pytest
import yaml

import business_overview as BO
import diagrams as dg
import render
import render_slides as rs
import spec_check

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]


def _data() -> dict:
    def flow(*steps):
        return [{"id": f"S{i:02d}", "actor": a, "action": "処理する", "means": m} for i, (a, m) in enumerate(steps, 1)]

    return {
        "stakeholders": {"items": [
            {"id": "SH-01", "role": "営業事務", "dept": "営業部", "location": "本社（13 名）"},
            {"id": "SH-02", "role": "倉庫の係", "dept": "物流部", "location": ["物流センター（2 拠点）"]},
            {"id": "SH-03", "role": "注文の担当者", "dept": "医療機関（病院・診療所）", "location": "医療機関（600 機関）", "side": "発注元の取引先"},
            {"id": "SH-04", "role": "請求書の受け手", "dept": "医療機関（病院）", "org": "医療機関", "side": "発注元の取引先"},
        ]},
        "business-requirements": {
            "overview": {"system": "販売管理システム", "parties": [{"name": "銀行", "kind": "org"}],
                         "links": [{"from": "SH-03", "to": "BP-01", "what": "注文", "by": "fax"},
                                   {"from": "BP-03", "to": "SH-04", "what": "請求書", "by": "paper"}]},
            "items": [{"id": "BR-001", "process": "BP-01"}, {"id": "BR-002", "process": "BP-02"}, {"id": "BR-003", "process": "BP-03"}],
            "processes": [
                {"id": "BP-01", "name": "受注", "order": 1, "next_process": ["BP-02"],
                 "flow": flow(("SH-03", "phone"), ("SH-01", "screen"))},
                {"id": "BP-02", "name": "出荷", "order": 2, "next_process": ["BP-03"], "flow": flow(("SH-02", "screen"))},
                {"id": "BP-03", "name": "請求", "order": 3, "places": ["本社"], "flow": flow(("SH-01", "screen"), ("SH-04", "paper"))},
                {"id": "BP-04", "name": "移行", "order": 4, "on_overview": False, "on_overview_note": "日々の業務ではない",
                 "flow": flow(("SH-01", "screen"))},
            ],
        },
        "functional-requirements": {"items": [
            {"id": "FN-001", "kind": "外部IF", "br": ["BR-002"], "name": "出荷の指示の連携", "counterpart": "倉庫管理のシステム", "direction": "out"},
            {"id": "FN-002", "kind": "外部IF", "br": ["BR-003"], "name": "入金の明細の取込", "counterpart": "銀行", "direction": "in"},
            {"id": "FN-003", "kind": "外部IF", "br": ["BR-001"], "name": "相手の書いていない連携"},
        ]},
    }


def _model(data=None):
    data = data or _data()
    dg.set_people(data)
    return BO.model(data, dg.flow_model)


def _links(m):
    nm = BO.names(m)
    return {(nm[x["a"]], nm[x["b"]], "・".join(x["what"])) for x in m["links"]}


def test_業務の担当と拠点は手順の担当とステークホルダーから組み立てる():
    m = _model()
    p = {x["id"]: x for x in m["procs"]}
    assert list(p) == ["BP-01", "BP-02", "BP-03"]                 # order の順。on_overview: false は描かない
    assert p["BP-01"]["actors"] == ["営業事務"] and p["BP-01"]["places"] == ["本社"]
    assert p["BP-02"]["actors"] == ["倉庫の係"] and p["BP-02"]["places"] == ["物流センター"]
    assert p["BP-03"]["places"] == ["本社"]                       # places があればそれ
    assert m["excluded"] == [("移行", "日々の業務ではない")]
    assert m["system"] == "販売管理システム"


def test_社外の組織と外のシステムとやり取りを組み立てる():
    m = _model()
    assert {o["name"] for o in m["orgs"]} == {"医療機関", "銀行"}    # 部署の括弧は落とし、org でまとめる
    assert [s["name"] for s in m["systems"]] == ["倉庫管理のシステム"]  # 組織と書いた相手（銀行）はシステムにしない
    got = _links(m)
    assert ("医療機関", "受注", "注文") in got and ("請求", "医療機関", "請求書") in got
    assert ("出荷", "倉庫管理のシステム", "出荷の指示") in got and ("銀行", "請求", "入金の明細") in got
    assert ("受注", "出荷", "") in got
    assert m["unknown_if"] == [("相手の書いていない連携", "FN-003")] and m["unresolved"] == []


def test_渡すものの記載が無い社外の担当は向きを作らない():
    d = _data()
    d["business-requirements"]["overview"]["links"] = []
    m = _model(d)
    assert any(not x["stated"] for x in m["links"])
    rows = {r["id"]: r for r in BO.table_rows(m)}
    assert any("渡すものの記載が無い" in x for x in rows["BP-01"]["exchanges"])


def test_対になる表は業務ごとの担当_拠点_システム_相手():
    rows = {r["id"]: r for r in BO.table_rows(_model())}
    assert rows["BP-02"]["systems"] == ["販売管理システム", "倉庫管理のシステム"]
    assert "← 銀行: 入金の明細" in rows["BP-03"]["exchanges"] and "→ 医療機関: 請求書" in rows["BP-03"]["exchanges"]
    html = dg.business_overview_table_html(_data())
    assert 'href="#id-BP-01"' in html and "使うシステム" in html and "移行" not in html


def _rects_overlap(a, b):
    return a[0] < b[0] + b[2] and a[0] + a[2] > b[0] and a[1] < b[1] + b[3] and a[1] + a[3] > b[1]


def _check_geometry(g):
    boxes = [(b["x"], b["y"], b["w"], b["h"]) for b in g["boxes"]]
    for a, b in itertools.combinations(boxes, 2):
        assert not _rects_overlap(a, b), (a, b)
    for x, y, w, h in boxes:
        assert x >= -0.01 and x + w <= g["W"] + 0.01 and y >= 0 and y + h <= g["H"]
    segs = []
    for i, r in enumerate(g["routes"]):
        for p, q in zip(r["pts"], r["pts"][1:]):
            assert p[0] == q[0] or p[1] == q[1], "線は縦か横"
            seg = (min(p[0], q[0]), min(p[1], q[1]), abs(p[0] - q[0]), abs(p[1] - q[1]))
            for bx, by, bw, bh in boxes:   # 箱の中は通らない（端の辺に触れるのは可）
                assert not _rects_overlap(seg, (bx + 0.6, by + 0.6, bw - 1.2, bh - 1.2)), (r["a"], r["b"], seg)
            segs.append((i, p, q))
    for (i, a, b), (j, c, d) in itertools.combinations(segs, 2):   # 別の線が同じ所を重ねて走らない
        if i != j and a[0] == b[0] == c[0] == d[0]:
            assert min(max(a[1], b[1]), max(c[1], d[1])) - max(min(a[1], b[1]), min(c[1], d[1])) <= 0.5
        if i != j and a[1] == b[1] == c[1] == d[1]:
            assert min(max(a[0], b[0]), max(c[0], d[0])) - max(min(a[0], b[0]), min(c[0], d[0])) <= 0.5
    labels = [(lb["x"], lb["y"], lb["w"], lb["h"]) for lb in g["labels"]]
    for a, b in itertools.combinations(labels, 2):
        assert not _rects_overlap(a, b), (a, b)
    for lb in labels:
        for b in boxes:
            assert not _rects_overlap(lb, b), (lb, b)
        for _, p, q in segs:
            assert not _rects_overlap(lb, (min(p[0], q[0]), min(p[1], q[1]), abs(p[0] - q[0]) or 0.1, abs(p[1] - q[1]) or 0.1)), lb
    sx, sy, sw, sh = g["scope"]
    for b in g["boxes"]:   # 業務は範囲の内側、社外の組織と外のシステムは外側
        inside = b["x"] >= sx and b["x"] + b["w"] <= sx + sw
        assert inside == (b["kind"] == "proc"), b["key"]


def test_配置は箱が重ならず線が箱を横切らず札が何にも重ならない():
    g = BO.best_layout(_model(), W=980, fs=11.5, measure=dg.text_w)
    assert g["missed"] == []
    assert len(g["routes"]) == len(_model()["links"])
    _check_geometry(g)


def _many(n=14) -> dict:
    d = _data()
    br = d["business-requirements"]
    br["processes"] = [{"id": f"BP-{i:02d}", "name": f"受注と出荷の確認の業務その{i}", "order": i,
                        "next_process": [f"BP-{i + 1:02d}"] if i < n else [],
                        "flow": [{"id": "S01", "actor": "SH-01" if i % 2 else "SH-02", "action": "処理する"}]} for i in range(1, n + 1)]
    br["items"] = [{"id": f"BR-{i:03d}", "process": f"BP-{i:02d}"} for i in range(1, n + 1)]
    br["overview"]["links"] = [{"from": "SH-03", "to": "BP-01", "what": "注文", "by": "fax"},
                              {"from": f"BP-{n:02d}", "to": "SH-04", "what": "請求書", "by": "paper"}]
    return d


def test_通り道がほとんど同じ高さでも2本の線は重ねて走らない():
    """溝と線の口の座標が 1px も離れていないと、別の 2 本が 1 本に見える。"""
    router = BO._Router([0, 50, 100, 150, 200], [0, 40, 100, 100.6, 160], [], 11.5)

    def run(y):   # 2 本目には、ほとんど同じ高さの口（罰なし）と離れた口（罰あり）を渡す
        got = router.route([(0, y, (1, 0), 0), (0, 40, (1, 0), 5)], [(200, y, (-1, 0), 0), (200, 40, (-1, 0), 5)])
        assert got, y
        router.occupy(got[0])
        return got[0]

    first, second = run(100), run(100.6)
    long_first = {p[1] for p, q in zip(first, first[1:]) if p[1] == q[1] and abs(q[0] - p[0]) > 30}
    long_second = {p[1] for p, q in zip(second, second[1:]) if p[1] == q[1] and abs(q[0] - p[0]) > 30}
    assert all(abs(a - b) >= 4 for a in long_first for b in long_second), (first, second)


def test_業務が多くても図は崩れず全部の業務を描く():
    d = _many()
    g = BO.best_layout(_model(d), W=980, fs=11.5, measure=dg.text_w)
    _check_geometry(g)
    assert sum(b["kind"] == "proc" for b in g["boxes"]) == 14
    assert not [x for x in g["missed"] if not x.get("label_only")]


def test_枚に分けると別の枚の業務は名前の箱で残る():
    m = _model(_many())
    pages = BO.split_pages(m, 2)
    own = [p["id"] for pg in pages for p in pg["procs"] if not p.get("ghost")]
    assert own == [p["id"] for p in m["procs"]]                     # どの業務もちょうど 1 枚に
    assert any(p.get("ghost") == "2 枚目の業務" for p in pages[0]["procs"])


def test_HTML_の図は業務全体図の要素をそろえる():
    html = dg.render_figure("business_overview", _data(), doc_id="DOC-R01", purpose="誰がどこで何を", detail="直後の表")
    svgs = [ET.fromstring(s) for s in re.findall(r"<svg.*?</svg>", html, re.S)]
    assert svgs
    text = "".join("".join(t.itertext()) for s in svgs for t in s.iter() if t.tag.rsplit("}", 1)[-1] == "text")
    for w in ("販売管理システム", "この案件の範囲", "受注", "営業事務", "本社", "医療機関", "倉庫管理のシステム", "注文", "請求書",
              "社外の組織・人", "外のシステム"):
        assert w in text, w
    assert 'stroke-dasharray="9 5"' in html and 'href="#id-BP-01"' in html
    assert "全体図に描かない業務: 移行（日々の業務ではない）" in html
    note = re.search(r"相手の記載が無い外部の連携は描いていない.*?</p>", html, re.S).group(0)
    assert "相手の書いていない連携（" in re.sub(r"<[^>]+>", "", note) and "…" not in html   # ID だけを並べない


def test_業務が無ければ1行の理由():
    assert "業務の一覧が無い" in dg.render_figure("business_overview", {"business-requirements": {"items": []}}, doc_id="T")


def test_DOC_R01_の_3_章の最初の図は業務全体図で表が対になる():
    doc = yaml.safe_load((PAYLOAD / "docs/documents.yaml").read_text(encoding="utf-8"))
    r01 = next(d for d in doc["documents"] if d["id"] == "DOC-R01")
    part = next(p for p in r01["parts"] if str(p["part"]) == "3")
    first = part["figures"][0]
    assert first["kind"] == "business_overview" and first["table"] == "overview"
    assert part["figures"][1]["kind"] == "process_map"            # 流れの図は残し、全体図はその前
    html = render.figures_html(part, _data(), "DOC-R01")[0]
    assert html.index("fig-business-overview") < html.index("bo-table") < html.index("BP-01", html.index("bo-table"))


def _write(root: pathlib.Path, data: dict) -> dict:
    paths = {"business-requirements": "docs/01-requirements/02-business/business-requirements.yaml",
             "stakeholders": "docs/01-requirements/02-business/stakeholders.yaml",
             "functional-requirements": "docs/01-requirements/03-system/functional-requirements.yaml"}
    for k, rel in paths.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(yaml.safe_dump(data[k], allow_unicode=True), encoding="utf-8")
    return {"business": paths["business-requirements"], "stakeholders": paths["stakeholders"],
            "functional": paths["functional-requirements"]}


@pytest.mark.parametrize("n", [3, 14])
def test_スライドは下限の字を割らず線が箱と札を横切らず箱が重ならない(tmp_path, n):
    from pptx import Presentation
    src = _write(tmp_path, _data() if n == 3 else _many(n))
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    pages = []

    class Deck:
        appendix: list = []
        missing: list = []

        def add(self, *a, **k):
            pages.append(prs.slides.add_slide(prs.slide_layouts[6]))
            return pages[-1]

    rs.r_business_overview(Deck(), tmp_path, {"type": "business_overview", "source": src})
    assert pages
    if n == 3:
        assert len(pages) == 1
    for s in pages:
        assert rs.line_crossings(s) == [], rs.line_crossings(s)
        sizes = [r.font.size.pt for sh in s.shapes if sh.has_text_frame for p in sh.text_frame.paragraphs for r in p.runs if r.font.size]
        assert sizes and min(sizes) >= rs.MIN_PT
        boxes = [sh for sh in s.shapes if sh.name.startswith("全体:")]
        for a, b in itertools.combinations(boxes, 2):
            assert not _rects_overlap((a.left, a.top, a.width, a.height), (b.left, b.top, b.width, b.height)), (a.name, b.name)
        for sh in s.shapes:
            assert sh.left + sh.width <= rs.W and sh.top + sh.height <= rs.H, sh.name
    prs.save(tmp_path / "o.pptx")
    bad = [x for x in rs.check_pptx(tmp_path / "o.pptx", toc=False) if x.get("kind") != "題が無い"]
    assert bad == [], bad
    assert Deck.appendix and Deck.appendix[-1][1][0] == "業務"
    Deck.appendix.clear()


def test_スライドの対応表は業務フローの前に業務全体図を置く():
    m = yaml.safe_load((PAYLOAD / "templates/slides/r01.yaml").read_text(encoding="utf-8"))
    types = [s.get("type") for s in m["slides"]]
    assert types.index("business_overview") < types.index("flow")


def test_図の種類は目録の検査と同じ():
    assert "business_overview" in spec_check.FIG_KINDS and "business_overview" in dg.KINDS
    assert "business_overview" in rs.RENDERERS


# ── 独立レビューの指摘（原本が薄いときに黙って薄くしない・推して描かない） ──

def _slide(tmp_path, data):
    """スライドの枚を作る。返り値は (枚の一覧, 付録)。"""
    from pptx import Presentation
    src = _write(tmp_path, data)
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    pages, notes = [], []

    class Deck:
        appendix: list = []
        missing: list = []

        def add(self, *a, **k):
            pages.append(prs.slides.add_slide(prs.slide_layouts[6]))
            notes.append(k.get("note") or "")   # 下の帯の「未確認」
            return pages[-1]

    rs.r_business_overview(Deck(), tmp_path, {"type": "business_overview", "source": src})
    return pages, notes


def _texts(s):
    return " ".join(sh.text_frame.text for sh in s.shapes if sh.has_text_frame)


def test_スライドでも記載が無くて描けない項目を知らせる(tmp_path):
    d = _data()
    d["business-requirements"]["overview"] = {}   # 呼び名も渡すものも無い → 破線と注記
    pages, notes = _slide(tmp_path, d)
    assert "相手の記載が無い" in notes[0] and "呼び名" in notes[0], notes
    t = _texts(pages[0])
    assert "渡すもの未記載" in t, t                                     # 破線の凡例
    for s in pages:
        for sh in s.shapes:
            assert sh.left + sh.width <= rs.W and sh.top + sh.height <= rs.H, sh.name


def test_引けない線があっても1枚のままにする(monkeypatch):
    """分けるのは箱が高さに入らないときだけ。引けない線は注記に回す。"""
    fake = {"H": 100.0, "missed": [{"a": "x", "b": "y", "what": []}], "marks": []}
    monkeypatch.setattr(BO, "best_layout", lambda *a, **k: dict(fake))
    assert rs._bo_fit(_model(), 900.0, 350.0) is not None
    fake["H"] = 400.0
    assert rs._bo_fit(_model(), 900.0, 350.0) is None


def test_分けた枚は高さの半分以上を使う():
    W_pt, H_pt = (rs.W - 2 * rs.MARGIN) / rs.Pt(1), (rs.FIG_BOTTOM - rs.BODY_TOP - rs.Inches(0.26)) / rs.Pt(1)
    m = _model(_many(24))
    assert rs._bo_fit(m, W_pt, H_pt) is None   # 1 枚には入らない
    k = 2
    while True:
        fits = [rs._bo_fit(p, W_pt, H_pt) for p in BO.split_pages(m, k)]
        if all(fits):
            break
        k += 1
    assert all(f["H"] >= H_pt * 0.5 for f in fits), [round(f["H"]) for f in fits]


def test_向きの記載が無い外部IFは矢じりの無い線にする():
    d = _data()
    d["functional-requirements"]["items"][0].pop("direction")
    m = _model(d)
    nm = BO.names(m)
    got = [x for x in m["links"] if "倉庫管理のシステム" in (nm[x["a"]], nm[x["b"]])]
    assert len(got) == 1 and got[0]["stated"] and not got[0]["directed"], got
    rows = {r["id"]: r for r in BO.table_rows(m)}
    assert any("向きの記載が無い" in x and x.startswith("倉庫管理のシステム") for x in rows["BP-02"]["exchanges"]), rows["BP-02"]
    html = dg.render_figure("business_overview", d, doc_id="DOC-R01")
    assert "向き未記載" in html and "向きの記載が無い外部の連携" in html


def test_HTML_の凡例の破線は図と同じで矢じりが無い():
    d = _data()
    d["business-requirements"]["overview"]["links"] = []   # 破線が出る
    html = dg.render_figure("business_overview", d, doc_id="DOC-R01")
    dashed = [x for x in re.findall(r"<(?:line|path|polyline)\b[^>]*>", html) if "stroke-dasharray=\"4 3\"" in x or "stroke-dasharray=\"5 4\"" in x]
    assert dashed and not any("marker-end" in x for x in dashed), dashed


def test_名前の末尾の括弧を相手として読み_渡すものは名前から取る():
    d = _data()
    d["functional-requirements"]["items"][0] = {"id": "FN-001", "kind": "外部IF", "br": ["BR-002"], "direction": "out",
                                                "name": "出荷指示連携（倉庫管理システム）", "label": "出荷の指示の連携"}
    d["functional-requirements"]["items"][1] = {"id": "FN-002", "kind": "外部IF", "br": ["BR-003"], "direction": "in",
                                                "name": "入金明細取込・消込", "counterpart": "銀行", "label": "入金の明細の取り込み"}
    d["business-requirements"]["processes"][1]["flow"].append({"id": "S02", "actor": "倉庫管理のシステム", "action": "出荷する"})
    m = _model(d)
    assert [s["name"] for s in m["systems"]] == ["倉庫管理システム"]     # 「の」の有無で 2 つにしない
    got = _links(m)
    assert ("出荷", "倉庫管理システム", "出荷指示") in got and ("銀行", "請求", "入金明細") in got, got
    ex = dg.externals(d)
    assert "倉庫管理システム" in ex, list(ex)


def test_spec_check_は業務全体図に要る項目の欠けを知らせる(tmp_path):
    d = _data()
    d["business-requirements"]["overview"] = {"links": [{"from": "BP-01", "to": "どこかの相手", "what": "出荷の指示"},
                                                        {"from": "SH-99", "to": "BP-01", "what": "x"}]}
    d["functional-requirements"]["items"][0].pop("direction")
    _write(tmp_path, d)
    rep = spec_check.run(tmp_path, None, False)
    bo = " ".join(i["msg"] for i in rep.items if i["code"] == "BO1")
    for w in ("呼び名", "相手の書いていない連携", "向き", "渡すもの", "どこかの相手"):
        assert w in bo, (w, bo)
    assert any(i["code"] == "Y3" and "SH-99" in i["msg"] for i in rep.items)
    assert any(i["code"] == "T4" and "出荷の指示" in i["msg"] for i in rep.items), [i["msg"] for i in rep.items if i["code"] == "T4"]


def test_組織の箱の場所は長い説明を出さない():
    assert BO._org_place("保守の会社の事務所（遠隔で対応し、移行の 3 日間は 1 名が本社に詰める）", "外部の会社") == "保守の会社の事務所"
    assert BO._org_place("医療機関（600 機関）", "医療機関") == "600 機関"


def test_業務が10以上でも題の数え方が崩れない(tmp_path):
    from pptx import Presentation
    src = _write(tmp_path, _many(14))
    prs = Presentation()
    prs.slide_width, prs.slide_height = rs.W, rs.H
    titles = []

    class Deck:
        appendix: list = []
        missing: list = []

        def add(self, *a, **k):
            titles.append(a[1])
            return prs.slides.add_slide(prs.slide_layouts[6])

    rs.r_business_overview(Deck(), tmp_path, {"type": "business_overview", "source": src})
    assert titles and all("14 の業務" in t for t in titles), titles
    code = pathlib.Path(rs.__file__).read_text(encoding="utf-8")   # 「つ」は 9 まで。業務の数を題に書く所すべて
    assert not re.search(r"業務 \{[^{}]*\} つ", code)


def test_分けた枚の箱の数を均す():
    def sizes(n, k):
        return [sum(1 for p in pg["procs"] if not p.get("ghost")) for pg in BO.split_pages(_model(_many(n)), k)]

    for n, k in ((13, 4), (10, 4), (14, 3), (21, 3)):
        got = sizes(n, k)
        assert len(got) == k and sum(got) == n and max(got) - min(got) <= 1, (n, k, got)
    # 業務の数が割り切れないときは、別の枚の業務の箱（破線）も足した数がそろう分け方にする
    m = _model(_many(14))
    ids = [p["id"] for p in m["procs"]]
    m["links"] = [{"a": ids[a], "b": ids[b], "what": [], "by": "", "stated": False, "directed": False} for a, b in ((0, 5), (1, 6))]
    drawn = [len(pg["procs"]) for pg in BO.split_pages(m, 3)]
    assert max(drawn) - min(drawn) <= 2, drawn
