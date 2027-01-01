"""成果物の関連の図が、文書が増えても画面とスライドの 1 枚に読める大きさで収まること（オーナー 2026-12-25）。

収まりは「枠からはみ出さない」と「字が下限より小さくない」の両方で見る。測る目録は 3 通り。
A: 同梱の目録 ／ B: 近く足す見込みの文書（4 冊）を 1 冊 1 箱で足したもの ／ C: B の図の文書を 1.5 倍にしたもの
"""
import copy
import itertools
import pathlib
import re

import pytest
import source_yaml as yaml
from pptx import Presentation
from pptx.enum.shapes import MSO_SHAPE
from pptx.oxml.ns import qn

import doc_map
import doc_map_grid as DMG
import refs as REFS
import render
import render_forms
import render_slides as rs
import tailor

RFP = {"id": "RFP", "label": "RFP", "name": "提案依頼書", "file": "samples/rfp/a.md",
       "feeds": [{"to": "DOC-X03", "what": "RFP の項目"}, {"to": "DOC-P01", "what": "業務の目的"}]}


@pytest.fixture
def grid():
    import doc_map_grid
    return doc_map_grid


def _bundled(tmp_path):
    docs = tmp_path / "bundled/docs"
    docs.mkdir(parents=True, exist_ok=True)
    (docs / "documents.yaml").write_bytes((pathlib.Path(render.__file__).resolve().parents[1] / "docs/documents.yaml").read_bytes())
    return render_forms.load_catalog(docs.parent)[0]


def _add(cat, did, name, phase, src=None):
    if any(d.get("id") == did for d in cat["documents"]):   # 目録に入った後は、図の箱にするだけ
        d = next(d for d in cat["documents"] if d.get("id") == did)
        d.pop("map", None)
        d.pop("map_with", None)
    else:
        cat["documents"].append({"id": did, "name": name, "phase": phase})
    if src:
        s = next(d for d in cat["documents"] if d.get("id") == src)
        s["feeds"] = [*(s.get("feeds") or []), {"to": did, "what": "内容"}]


def case(tmp_path, n):
    cat = copy.deepcopy(_bundled(tmp_path))
    if n == "A":
        return cat
    _add(cat, "DOC-T08", "外部結合テスト仕様書", "基本設計", "DOC-D15")
    _add(cat, "DOC-T09", "受入テスト仕様書", "要件定義", "DOC-T01")
    _add(cat, "DOC-P20", "PJ運営ガイドライン", "プロジェクト計画")
    _add(cat, "DOC-X05", "案件概要", "横断")
    if n == "B":
        return cat
    by = {d["id"]: d for d in cat["documents"]}
    for i in doc_map.model(cat)["order"][::2]:   # 図の文書を 1 つおきに写し、同じ元から線を引く
        d = {k: v for k, v in by[i].items() if k in ("phase", "map_group")}
        d.update(id=f"{i}-B", name="別冊 " + doc_map.short_name(by[i])[:8], feeds=(by[i].get("feeds") or [])[:1])
        src = next((s for s in by.values() if any((f["to"] if isinstance(f, dict) else f) == i for f in s.get("feeds") or [])), None)
        if src:
            src["feeds"] = [*src["feeds"], {"to": d["id"], "what": "内容"}]
        cat["documents"].append(d)
    return cat


def _slides(deck, cat, tmp_path, did, monkeypatch):
    monkeypatch.setattr(rs.REFS, "load_inputs", lambda root: [RFP])
    rs.REF = REFS.Refs()
    n0 = len(deck.slides)
    rs.front_pages(deck, tmp_path, cat, did, [])
    return [x["slide"] for x in deck.slides[n0:] if x["title"].startswith("この文書の位置づけ")]


def _fig(slide):
    return [x for x in slide.shapes if rs.is_doc_map_shape(x.name)]


def _pts(slide):
    return [r.font.size.pt for x in _fig(slide) if x.has_text_frame for p in x.text_frame.paragraphs for r in p.runs if r.font.size]


@pytest.fixture
def deck(tmp_path):
    prs = Presentation(str(rs.build_template(tmp_path / "t.pptx")))
    for sid in list(prs.slides._sldIdLst):
        prs.part.drop_rel(sid.rId)
        prs.slides._sldIdLst.remove(sid)
    d = rs.Deck(prs, "DOC-T01", "試し")
    d.add("表紙", "試し")
    return d


# ---------------------------------------------------------------- スライド
@pytest.mark.parametrize("n,pages", [("A", 1), ("B", 1), ("C", 2)])
def test_スライドの図は_9pt_以上で_1_枚に入り_多すぎれば全体図と分野の図の_2_枚になる(deck, tmp_path, monkeypatch, n, pages):
    cat = case(tmp_path, n)
    m = doc_map.model(cat, [RFP])
    slides = _slides(deck, cat, tmp_path, "DOC-R02", monkeypatch)
    assert len(slides) == pages
    for s in slides:
        assert min(_pts(s)) >= 9.0
        for x in _fig(s):
            assert x.left >= rs.MARGIN - 1 and x.left + x.width <= rs.W - rs.MARGIN + rs.Pt(1), x.name
            assert x.top + x.height <= rs.TABLE_ROOM + rs.Pt(1), x.name
    texts = re.sub(r"\s", "", "".join(x.text_frame.text for x in _fig(slides[0]) if x.has_text_frame))
    drawn = rs.doc_map_plan(m)["m"]
    for i in m["order"]:   # 1 枚目に、図に出す文書の名前が全部ある（略さない）。たたんだ文書は、含める箱の名前がある
        assert re.sub(r"\s", "", m["docs"][drawn["box_of"].get(i, i)]["short"]) in texts, i
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert rs.check_pptx(p, toc=False) == []


@pytest.mark.parametrize("n", ["A", "C"])
def test_スライドの図はどの文書でも同じ絵で_この文書だけを太い枠にする(deck, tmp_path, monkeypatch, n):
    cat = case(tmp_path, n)
    seen = []
    for did in ("DOC-R01", "DOC-P12-DS", "DOC-X02"):   # 1 冊の箱・枠の中の行・下の帯
        s = _slides(deck, cat, tmp_path, did, monkeypatch)[0]
        at = DMG.box_of(rs.doc_map_plan(doc_map.model(cat, [RFP]))["m"], did)   # ほかの箱に含めた文書は、含める箱
        assert [x.name for x in _fig(s) if x.name.startswith("文書") and x.line.fill.type and x.line.width == rs.Pt(2.25)] == [f"文書:{at}"]
        seen.append(sorted((x.name, x.left, x.top, x.width, x.height) for x in _fig(s)))
    assert seen[0] == seen[1] == seen[2]


def _phase_names(cat):
    return [p["name"] for p in doc_map.phases(cat)]


@pytest.mark.parametrize("n", ["A", "C"])
def test_スライドのフェーズは_全部の工程を切れ目なく続く矢羽根で並べ_文書の無い工程は細く白くする(deck, tmp_path, monkeypatch, n):
    """オーナー 2026-12-25「上のフェーズは矢羽根形式であらわしたほうがよくね？」「テストフェーズの成果物とか運用保守フェーズに成果物ないんだっけ？」"""
    cat = case(tmp_path, n)
    used = {d["phase"] for d in doc_map.model(cat, [RFP])["docs"].values()}
    slides = _slides(deck, cat, tmp_path, "DOC-R02", monkeypatch)
    first = slides[0]
    for s in slides:
        hs = [x for x in s.shapes if x.name == "フェーズ"]
        assert [x.text_frame.text for x in hs] == _phase_names(cat)
        assert [x.auto_shape_type for x in hs] == [MSO_SHAPE.PENTAGON] + [MSO_SHAPE.CHEVRON] * (len(hs) - 1)   # 編集できる図形
        for a, b in itertools.pairwise(hs):
            tip = a.adjustments[0] * min(a.width, a.height)
            assert abs(a.left + a.width - tip - b.left) <= rs.Pt(0.5) and a.top == b.top and a.height == b.height   # 前の先が次の切り込みに入る
        fill = {x.text_frame.text: str(x.fill.fore_color.rgb) for x in hs}
        for p in _phase_names(cat) if s is first else ():   # 分野の図では、その分野に文書の無い工程も枠だけになる
            assert (fill[p] == str(rs.PAPER)) == (p not in used), p
        assert not any("文書の無いフェーズ:" in x.text_frame.text for x in s.shapes if x.has_text_frame)


def test_図の線が別の箱を横切れば検査が知らせる(deck, tmp_path, monkeypatch):
    s = _slides(deck, case(tmp_path, "A"), tmp_path, "DOC-R01", monkeypatch)[0]
    b = next(x for x in s.shapes if x.name == "文書:DOC-D01")
    y = int(b.top + b.height / 2)
    rs._seg(s, (b.left - rs.Pt(20), y), (b.left + b.width + rs.Pt(20), y), name="線:DOC-P01→DOC-T04")
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    assert any(x["kind"] == "線が箱を横切る" and x["text"] == "文書:DOC-D01" for x in rs.check_pptx(p, toc=False))


def test_全体図でも下限の字で入らない目録は_検査が小さい字として直し方と一緒に知らせる(deck, tmp_path, monkeypatch):
    names = [f"とても長い名前の成果物 その {k}" for k in range(150)]
    cat = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}, {"name": "基本設計", "letters": ["D"]}]},
           "documents": [{"id": f"DOC-{'RD'[k % 2]}{k + 1:03d}", "name": n} for k, n in enumerate(names)]}
    monkeypatch.setattr(rs.DMG, "groups", lambda m: [])   # たためるまとまりが無いとき
    _slides(deck, cat, tmp_path, "DOC-R001", monkeypatch)
    p = tmp_path / "m.pptx"
    deck.prs.save(p)
    found = [x for x in rs.check_pptx(p, toc=False) if "未満の字" in x["kind"]]
    assert found and all("map_with" in x["hint"] for x in found)


# ---------------------------------------------------------------- 画面（HTML）
def _html(monkeypatch, cat, focus=None):
    monkeypatch.setattr(render, "MAP", doc_map.model(cat, [RFP]))
    monkeypatch.setattr(render, "DOC_HTML", {"DOC-R01": "20-要件定義/a.html"})
    return render.map_figure_html("index.html", focus)


@pytest.mark.parametrize("n,figs", [("A", 1), ("B", 1)])
def test_画面の図は_1366x768_で_12px_以上になる縦横で_全体が_1_画面に入る(tmp_path, monkeypatch, n, figs):
    h = _html(monkeypatch, case(tmp_path, n))
    svgs = re.findall(r"<svg.*?</svg>", h, re.S)
    assert len(svgs) == figs
    w, hh = map(float, re.search(r'viewBox="0 0 ([\d.]+) ([\d.]+)"', svgs[0]).groups())
    k = min(1265 / w, 650 / hh)
    assert min(float(x) for x in re.findall(r'font-size="([\d.]+)"', svgs[0])) * k >= 12.0
    assert "100vh" in svgs[0] and "min-width" not in svgs[0]   # 画面の高さに合わせて縮む


def _columns(cat, inputs):
    """画面の図の、列ごとの上から下の文書の並び（左の列から）。箱の大きさは見ない。"""
    lay = DMG.web_plan(doc_map.model(cat, inputs))["lay"]
    got: dict[float, list] = {}
    for bx in lay["boxes"].values():
        for r in bx["rows"]:
            got.setdefault(round(bx["x"]), []).append((bx["y"] + r["dy"], r.get("dx", 0), r["id"]))
    return [[i for _, _, i in sorted(v)] for _, v in sorted(got.items())]


# 運用保守とテストの結果の文書: (番号, 名前, フェーズ, まとまり, 渡す先)
OPS = [("DOC-O01", "運用・保守設計書", "運用保守", "運用と保守", ("DOC-O02", "DOC-O11")), ("DOC-O02", "運用手順書", "運用保守", "運用と保守", ("DOC-O11",)),
       ("DOC-O03", "操作マニュアル", "運用保守", "運用と保守", ("DOC-O11",)), ("DOC-O11", "引継ぎ一覧", "運用保守", "運用と保守", ()),
       ("DOC-T21", "テスト結果報告書", "テスト", "", ("DOC-P16",))]
OPS_FROM = (("DOC-R02", "DOC-O01"), ("DOC-D01", "DOC-O01"), ("DOC-D22", "DOC-O02"), ("DOC-D23", "DOC-O03"), ("DOC-T01", "DOC-T21"))   # 前からある文書からの線


def _grown(cat, kind):
    """目録に文書を足した写し。held: ほかの箱に含める 1 冊 ／ ops: 運用保守とテストの結果の文書（目録に有る文書と線は足さない）。"""
    c = copy.deepcopy(cat)
    if kind == "ops":
        have = {d.get("id") for d in c["documents"]}
        c["documents"] += [{"id": i, "name": n, "phase": ph, **({"map_group": g} if g else {}), "feeds": []} for i, n, ph, g, _ in OPS if i not in have]
        by = {d.get("id"): d for d in c["documents"]}
        for src, to in [(i, t) for i, *_, tos in OPS if i not in have for t in tos] + list(OPS_FROM):
            fed = by[src].get("feeds") or []
            if to not in [f["to"] if isinstance(f, dict) else f for f in fed]:
                by[src]["feeds"] = [*fed, {"to": to, "what": "内容"}]
    else:
        c["documents"].append({"id": "DOC-Z01", "name": "足した仕様書", "phase": "基本設計", "map": False, "map_with": kind})
    return c


def _before_ops(cat):
    """運用保守とテストの結果の文書が無いときの目録（その文書と、そこへの線を外す）。"""
    ids = {i for i, *_ in OPS}
    c = copy.deepcopy(cat)
    c["documents"] = [d for d in c["documents"] if d.get("id") not in ids]
    for d in c["documents"]:
        if d.get("feeds"):
            d["feeds"] = [f for f in d["feeds"] if (f["to"] if isinstance(f, dict) else f) not in ids]
    return c


@pytest.mark.parametrize("kind", ["DOC-T02", "ops"])
def test_文書を足した写しで_番号は二重にならない(tmp_path, kind):
    ids = [d["id"] for d in _grown(case(tmp_path, "A"), kind)["documents"]]
    assert sorted({i for i in ids if ids.count(i) > 1}) == []


@pytest.mark.parametrize("inputs", [None, [RFP]], ids=["入力なし", "RFP"])
@pytest.mark.parametrize("kind", ["DOC-T02", "DOC-T03", "DOC-D15", "ops"])
def test_目録に文書を足しても_前からある箱の列と上下の順は変わらない(tmp_path, kind, inputs):
    """了承した並び（2026-12-25）を、字が下限を割らない限り保つ。並びは費用（交わり・曲がり・長さ）で選び直されるので、1 冊で入れ替わった。"""
    cat = case(tmp_path, "A")
    cat = _before_ops(cat) if kind == "ops" else cat   # 運用保守の文書は目録に入ったので、外した目録を「足す前」にする
    before, after = _columns(cat, inputs), _columns(_grown(cat, kind), inputs)
    old = {i for col in before for i in col}
    assert [x for x in ([i for i in col if i in old] for col in after) if x] == before


# 場所が足りなくても図から名前を消さない文書: PJ 計画書・WBS・業務要件定義書・システム要件定義書・基本設計書・全体テスト計画書・移行計画書・運用設計書
NAMED = ["DOC-P01", "DOC-P02", "DOC-R01", "DOC-R02", "DOC-D03", "DOC-T01", "DOC-P03", "DOC-O01"]
# 途中で折ると読めなくなる語（折るなら語と語の間で）
WHOLE = ["PJ", "計画書", "定義書", "設計書", "仕様書", "手順書", "方針書", "観点表", "報告書", "対応表", "一覧", "業務", "要件", "システム", "基本", "詳細", "全体", "テスト",
         "移行", "運用", "保守", "非機能", "要求", "グレード", "活用", "シート", "機能", "画面", "内部", "外部", "結合", "単体", "総合", "方式", "論理", "データ", "モデル",
         "概念", "エンティティ", "モジュール", "インフラ", "環境", "操作", "マニュアル", "引継ぎ", "パラメータ", "結果"]
VERSIONS = {"入力なし": (None, None), "RFP": (None, [RFP]), "運用保守": ("ops", None), "運用保守とRFP": ("ops", [RFP])}


@pytest.fixture(params=VERSIONS.values(), ids=VERSIONS.keys())
def version(request, tmp_path):
    """(中身, 画面の図, スライドの図)。運用保守の版は、試験の中で文書を足して作る。"""
    kind, inputs = request.param
    cat = case(tmp_path, "A")
    m = doc_map.model(_grown(cat, kind) if kind else cat, inputs)
    return m, DMG.web_plan(m), rs.doc_map_plan(m)


def test_画面は_12px_スライドは_9pt_以上で_1_枚に入る(version):
    _, web, slide = version
    for p, floor in ((web, DMG.WEB_MIN), (slide, rs.DOC_MAP_MIN_PT)):
        assert not p["bundle"] and len(p["lay"]["hidden"]) == p["lay"]["back"]
        assert p["lay"]["scale"] * DMG.FONT >= floor - 0.005


def test_主な文書の名前は_図から消えず_ほかの文書は箱の中の名前として読める(version):
    m, web, slide = version
    want = [i for i in NAMED if i in m["order"]]
    assert len(want) >= 7
    for p in (web, slide):
        shown = {r["id"] for _, _, r in DMG.rows(p["lay"])}
        assert set(want) <= shown, sorted(set(want) - shown)
        held = {i for r in shown for i, _ in p["m"]["members"].get(r, [])}
        assert set(m["order"]) <= shown | held


def _assert_whole(rows):
    """行の切れ目が、途中で折ってはいけない語（WHOLE）の中に無い。"""
    for r in rows:
        name = "".join(r["lines"])
        cuts = list(itertools.accumulate(len(x) for x in r["lines"]))[:-1]   # 行の切れ目の位置
        for word in WHOLE:
            for hit in re.finditer(word, name):
                assert not any(hit.start() < c < hit.end() for c in cuts), r["lines"]


def test_画面の図の箱の名前は_語の途中で折れない(version):
    _assert_whole(r for _, _, r in DMG.rows(version[1]["lay"]))


# スライドで、列の幅の配り直しで語の途中の折れが直る箱（版ごと）。まとめる箱は増やさない決めなので、幅が足りない箱は対象にしない
# 運用保守を足した版で外した 4 箱（単体テスト仕様書・テスト結果報告書・運用・保守設計書・エンティティ一覧）の折れは、次の版の後の課題（545）
SLIDE_FIXED = {
    "入力なし": ["単体テスト仕様書"],
    "RFP": ["単体テスト仕様書", "詳細設計書（機能・画面ほか）", "エンティティ一覧（論理データモデル）"],
    "運用保守": ["詳細設計書（機能・画面ほか）"],
    "運用保守とRFP": ["単体テスト仕様書", "テスト結果報告書"],
}


@pytest.mark.parametrize("name", SLIDE_FIXED)
def test_スライドの箱の名前は_列の幅を配り直して直る分は語の途中で折れない(tmp_path, name):
    kind, inputs = VERSIONS[name]
    cat = case(tmp_path, "A")
    rows = [r for _, _, r in DMG.rows(rs.doc_map_plan(doc_map.model(_grown(cat, kind) if kind else cat, inputs))["lay"])]
    for want in SLIDE_FIXED[name]:
        got = [r for r in rows if "".join(r["lines"]).replace(" ", "").startswith(want)]
        assert got, want
        _assert_whole(got)


# 並びを決めた後に足した線（feeds の late）は、引くが、箱の名前の折れ方は変えない
SOME_NOT_MADE = ["DOC-D05", "DOC-P17", "DOC-R05", "DOC-R06", "DOC-R14", "DOC-R15", "DOC-T05"]   # 一部の文書を作らない案件


@pytest.mark.parametrize("name", [*VERSIONS, "一部の文書を作らない案件"])
def test_後で足した線は引くが_スライドの箱の語の折れを増やさない(tmp_path, name):
    kind, inputs = VERSIONS.get(name, (None, [RFP]))
    cat = case(tmp_path, "A")
    cat = _grown(cat, kind) if kind else cat
    if name not in VERSIONS:
        cat = _without(cat, SOME_NOT_MADE)
    before = copy.deepcopy(cat)
    for d in before["documents"]:
        if d.get("feeds"):
            d["feeds"] = [f for f in d["feeds"] if not f.get("late")]
    (now, split_now), (_, split_before) = (_split_on_slide(c, inputs) for c in (cat, before))
    assert split_now <= split_before
    lay = now["lay"]
    assert "DOC-P03>DOC-P06" in {f"{x['from']}>{x['to']}" for e in lay["edges"] for x in e["of"]}
    assert lay["scale"] * DMG.FONT >= rs.DOC_MAP_MIN_PT and DMG.problems(lay) == []


def test_前の図がどの枠の高さにも合わないときは_同じ並びで組めないと返す(tmp_path):
    """データ移行の無い案件のスライドが作れなくなった（2026-12-26）。落ちずに、いつもの組み方に戻る。"""
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    ref = rs.doc_map_plan(m["early"])
    width, tall = (rs.W - 2 * rs.MARGIN) / rs.Pt(1), ref["lay"]["h"] * ref["lay"]["scale"]
    assert DMG.carry(m, ref, width, (tall - 5, tall - 9), rs.DOC_MAP_MIN_PT) is None


def _split_on_slide(cat, inputs):
    """(スライドの図, 語の途中で折れる箱の文書)。"""
    p = rs.doc_map_plan(doc_map.model(cat, inputs))
    return p, {r["id"] for _, _, r in DMG.rows(p["lay"]) if DMG._mid_word(DMG._label(p["m"], r["id"]), r["lines"])}


# 含めた文書は、自分のフェーズの列の箱に入る（含める先の指定 map_with を、一覧より先に使う）
PHASE_APART = {"DOC-T10", "DOC-T11"}   # 目録の指定で全体テスト計画書の箱に含める（テストの計画と結果は 1 つの箱で読む）


@pytest.mark.parametrize("name", VERSIONS)
def test_含めた文書の箱の列は_その文書のフェーズ(tmp_path, name):
    kind, inputs = VERSIONS[name]
    cat = case(tmp_path, "A")
    m = doc_map.model(_grown(cat, kind) if kind else cat, inputs)
    for p in (DMG.web_plan(m), rs.doc_map_plan(m)):
        box = p["m"]["box_of"]
        assert {i for i, b in box.items() if b != i and m["phase_of"][i] != m["phase_of"][b]} <= PHASE_APART


def test_箱とフェーズの違う文書は_名前の一覧でフェーズも読める(tmp_path):
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    want = ["総合テスト仕様書（基本設計）", "移行と現新比較の結果台帳（移行）"]
    for p in (DMG.web_plan(m), rs.doc_map_plan(m)):
        names = [n for _, ns in DMG.inside(p) for n in ns]
        assert sorted(n for n in names if n.endswith(tuple(f"（{x}）" for x in m["phases"]))) == sorted(want)


# ---------------------------------------------------------------- 文書は全部どこかに 1 回だけ出る
def _partners(d):
    """map: false の文書を含める先（each.list・map_with）。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    return [str(x) for x in (ea.get("list"), d.get("map_with")) if x]


def _assert_once(m, cat):
    """作る文書は、箱か箱の中の名前として 1 回だけ出る。出さない理由は、補足資料・廃止・作らない・含める先の指定の無い map: false だけ。"""
    want = [d["id"] for d in cat["documents"]
            if d.get("status") != "廃止" and not d.get("supplement") and not tailor.excluded(d) and (d.get("map") is not False or _partners(d))]
    got = [i for b in m["order"] for i, _ in m["members"][b] if not m["docs"].get(i, {}).get("input")]
    assert sorted(got) == sorted(want), (sorted(set(want) - set(got)), sorted(set(got) - set(want)), sorted({i for i in got if got.count(i) > 1}))


@pytest.mark.parametrize("name", VERSIONS)
def test_作る文書は_画面とスライドの図のどこかに_1_回だけ出る(tmp_path, name):
    kind, inputs = VERSIONS[name]
    cat = case(tmp_path, "A")
    cat = _grown(cat, kind) if kind else cat
    m = doc_map.model(cat, inputs)
    for p in (DMG.web_plan(m), rs.doc_map_plan(m)):
        _assert_once(p["m"], cat)


def _without(cat, ids):
    """ids の文書を「作成しない」にした目録。"""
    c = copy.deepcopy(cat)
    for d in c["documents"]:
        if d["id"] in ids:
            d["tailoring"] = {"create": "作成しない"}
    return c


def test_含める先の文書を作らない案件でも_作る文書は図から消えない(tmp_path):
    cat = case(tmp_path, "A")
    partners = sorted({x for d in cat["documents"] if d.get("map") is False for x in _partners(d)})
    assert len(partners) >= 10
    for ids in [[x] for x in partners] + [partners]:
        c = _without(cat, ids)
        _assert_once(doc_map.model(c, []), c)


# ---------------------------------------------------------------- 文書が増えても組める
def _draws(cat, one_slide=True):
    """画面とスライドの図が組めて、崩れが無く、作る文書が 1 回ずつ出る。画面は 1 枚。one_slide=False: スライドは全体図と分野の図に分かれてよい。"""
    m = doc_map.model(cat, [])
    for p, one in ((DMG.web_plan(m), True), (rs.doc_map_plan(m), one_slide)):
        assert not (one and p["bundle"])
        for x in [p, *p["details"].values()]:
            assert DMG.problems(x["lay"]) == []
        _assert_once(p["m"], cat)


def test_まとまりの文書どうしが枠の外の文書を経て引き継ぐ目録でも_図が組める(tmp_path):
    cat = case(tmp_path, "A")
    doc = lambda i, name, **kw: {"id": i, "name": name, "phase": "要件定義", **kw}   # noqa: E731
    cat["documents"] += [doc("DOC-R91", "対象の一覧", map_group="試し", feeds=[{"to": "DOC-R92", "what": "x"}]),
                         doc("DOC-R92", "方式の案", feeds=[{"to": "DOC-R93", "what": "x"}]), doc("DOC-R93", "確かめの観点", map_group="試し")]
    _, of = DMG._units(doc_map.model(cat, []))
    assert of["DOC-R91"] != of["DOC-R93"]   # 同じ枠にすると、枠と DOC-R92 の間が行き来の輪になる
    _draws(cat)


def test_文書を足した目録で_箱に含めていた文書を_1_冊ずつ箱にしても_図が組める(tmp_path):
    from test_docstruct import MIG_EIGHT
    cat = _grown(case(tmp_path, "A"), "ops")
    for d in cat["documents"]:
        if d.get("id") in MIG_EIGHT:
            for k in ("map", "map_with", "map_group"):
                d.pop(k, None)
    _draws(cat, one_slide=False)   # 箱が多すぎて、主な文書の名前を残すとスライドは 1 枚に入らない


# ---------------------------------------------------------------- 線の向き
def _on_edge(rect, pt, tol):
    """点が四角の縁の上（tol まで）にある。"""
    (x, y, w, h), (px, py) = rect, pt
    return x - tol <= px <= x + w + tol and y - tol <= py <= y + h + tol and not (x + tol < px < x + w - tol and y + tol < py < y + h - tol)


def test_画面の線は_渡す箱から出て_渡し先の箱に矢じりを付ける(version):
    _, web, _ = version
    lay, m = web["lay"], web["m"]
    at = {r["id"]: u for u, b, r in DMG.rows(lay)}
    rect = {u: (b["x"], b["y"], b["w"], b["h"]) for u, b in lay["boxes"].items()}
    paths = re.findall(r'<path class="dm-e"[^>]*>', DMG.svg(lay, m))
    assert len(paths) == len(lay["edges"]) > 0
    for tag in paths:
        pts = [tuple(map(float, x)) for x in re.findall(r"([\d.]+),([\d.]+)", re.search(r' d="([^"]+)"', tag).group(1))]
        assert "marker-end=" in tag and "marker-start=" not in tag
        for pair in re.search(r'data-pairs="([^"]+)"', tag).group(1).split():
            a, b = pair.split("&gt;")
            assert _on_edge(rect[at[a]], pts[0], 2 * DMG.STACK + 1) and _on_edge(rect[at[b]], pts[-1], 2 * DMG.STACK + 1), pair


def test_スライドの線は_渡す箱から出て_渡し先の箱に矢じりを付ける(version, deck):
    _, _, slide = version
    lay, m = slide["lay"], slide["m"]
    rs.REF = REFS.Refs()
    s = deck.prs.slides.add_slide(deck.prs.slides[0].slide_layout)
    rs.draw_doc_map(s, m, lay, "DOC-R02", rs.MARGIN, rs.BODY_TOP, rs.W - 2 * rs.MARGIN)
    tol = int(rs.Pt(1) * (2 * DMG.STACK + 1.5) * lay["scale"])
    shapes = {}
    for x in s.shapes:
        kind, _, key = x.name.partition(":")
        if kind in ("文書", "文書の重ね", "文書の枠"):
            shapes.setdefault(key if kind != "文書の枠" else "枠:" + key, []).append((x.left, x.top, x.width, x.height))
    lines = {}
    for x in s.shapes:
        if x.name.startswith("線:"):
            name, _, part = x.name[2:].partition("（")
            lines.setdefault(name, []).append((int(part.split("/")[0]) if part else 1, x))
    assert len(lines) == len(lay["edges"]) > 0
    for name, segs in lines.items():
        a, b = name.split("→")
        segs = [x for _, x in sorted(segs, key=lambda v: v[0])]
        heads = [(x._element.spPr.find(qn("a:ln")).find(qn("a:headEnd")), x._element.spPr.find(qn("a:ln")).find(qn("a:tailEnd"))) for x in segs]
        assert all(h is None for h, _ in heads) and [t is not None for _, t in heads] == [False] * (len(segs) - 1) + [True], name
        start, end = (segs[0].begin_x, segs[0].begin_y), (segs[-1].end_x, segs[-1].end_y)
        assert any(_on_edge(r, start, tol) for r in shapes[a]) and any(_on_edge(r, end, tol) for r in shapes[b]), name


# ---------------------------------------------------------------- 目録の事実と警告
def test_移行設計書を作らない案件でも_移行手順書は移行計画書からつながる(tmp_path):
    c = _without(case(tmp_path, "A"), ["DOC-D04"])
    assert ("DOC-P03", "DOC-P06") in {(e["from"], e["to"]) for e in doc_map.model(c, [])["edges"]}


def test_目録に無い分野と工程の文字と含める先は_警告に出す(tmp_path):
    cat = case(tmp_path, "A")
    assert doc_map.model(cat, [])["notes"] == []
    cat["documents"] += [{"id": "DOC-Q01", "name": "品質の記録"}, {"id": "DOC-D97", "name": "性能の方針", "phase": "基本設計", "map_area": "性能"},
                         {"id": "DOC-D98", "name": "相手の無い一覧", "phase": "基本設計", "map": False, "map_with": "DOC-NONE"}]
    m = doc_map.model(cat, [])
    assert [sum(k in n for n in m["notes"]) for k in ("DOC-Q01", "性能", "DOC-NONE")] == [1, 1, 1] and len(m["notes"]) == 3
    _assert_once(m, cat)


def test_図の警告は_render_の警告に出る(tmp_path):
    from test_render import FILES, make
    root = make(tmp_path, FILES)
    p = root / "docs/documents.yaml"
    cat = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(d for d in cat["documents"] if d.get("id") == "DOC-R02")["map_area"] = "性能"
    p.write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
    res = render.render(root, tmp_path / "out", today="2026-12-19")
    assert any("DOC-R02" in w and "性能" in w for w in res["warnings"])


def _geometry(h):
    """図の配置（箱・線・字の位置）。強調の色と太さは見ない。"""
    svg = re.search(r"<svg.*?</svg>", h, re.S).group(0)
    return re.search(r'viewBox="([^"]+)"', svg).group(1), sorted(re.findall(r' d="([^"]+)"', svg)), sorted(re.findall(r'<text[^>]* x="([\d.]+)" y="([\d.]+)"', svg))


@pytest.mark.parametrize("n", ["A", "B"])
def test_各文書の頁の図は_成果物一覧と同じ配置(tmp_path, monkeypatch, n):
    """統括の決め 2026-12-25: 一覧と各文書の頁で同じ絵にする。違うのは強調だけ。"""
    cat = case(tmp_path, n)
    want = _geometry(_html(monkeypatch, cat))
    assert want[1] and want[2]
    for did in ("DOC-R01", "DOC-D01", "DOC-P06"):
        assert _geometry(_html(monkeypatch, cat, did)) == want, did


def test_各文書の頁の図は_目次の上に横いっぱいで置く(monkeypatch):
    """目次の右に置くと幅が 990px になり、一覧と同じ大きさで出せない。"""
    h = render.page("題", "<h2>1. 本文</h2>", "<nav class=\"toc\">目次</nav>", "a/b.html", top="<h1>題</h1><svg></svg>")
    assert h.index("<svg") < h.index("<nav") < h.index("1. 本文")
    assert h.index('<header class="page-top">') < h.index("<svg") < h.index("</header>") < h.index('<div class="layout">')


# ---------------------------------------------------------------- 画面とスライドの並び・計算の時間・浮いた箱
def _order(p):
    """図に出ている文書 → (列の左端, 上端)。"""
    return {r["id"]: (round(b["x"], 1), round(b["y"] + r["dy"], 1)) for _, b, r in DMG.rows(p["lay"])}


@pytest.mark.parametrize("n", ["A", "B"])
def test_スライドの箱の並びは_画面と同じ(tmp_path, monkeypatch, n):
    """縦横比と字の下限が違うので大きさと含める数は変わってよいが、両方に出ている箱の上下・左右の順は変えない。"""
    m = doc_map.model(case(tmp_path, n), [RFP])
    monkeypatch.setattr(render, "MAP", m)
    web, sld = render.map_plan(), rs.doc_map_plan(m)
    a, b = _order(web), _order(sld)
    assert set(web["folded"]) <= set(sld["folded"])   # 画面で含めた文書は、スライドでも同じように含める
    for x, y in itertools.combinations(sorted(set(a) & set(b)), 2):
        dx, dy = m["docs"][x], m["docs"][y]
        if (dx["phase"], dx["area"]) != (dy["phase"], dy["area"]) or doc_map.CROSS in (dx["phase"], dy["phase"]):
            continue
        for k in (0, 1):
            if k == 1 and (a[x][0] != a[y][0] or b[x][0] != b[y][0]):
                continue   # 上下は、どちらの図でも同じ列にある箱どうしで比べる
            assert (a[x][k] - a[y][k]) * (b[x][k] - b[y][k]) >= 0, (x, y, a[x], a[y], b[x], b[y])


def test_配置を組む回数は_スライドと画面を合わせて_300_回まで(grid, tmp_path, monkeypatch):
    """時間は機械で変わるので回数で止める（1 回 10〜35 ミリ秒。2026-12-25 に 887 回で 30 秒かかった）。文書の数だけ繰り返しても増えない。"""
    m = doc_map.model(case(tmp_path, "B"), [RFP])
    n, real = [0], grid._build

    def count(*a, **k):
        n[0] += 1
        return real(*a, **k)
    monkeypatch.setattr(grid, "_build", count)
    monkeypatch.setattr(render, "MAP", m)
    monkeypatch.setattr(rs, "_DOC_MAP_PLANS", {})
    for _ in range(5):
        render.map_plan()
        rs.doc_map_plan(m)
    assert 0 < n[0] <= 300


@pytest.mark.listing
def test_同梱の目録のどの箱にも線があるか_下の帯にある(tmp_path, monkeypatch):
    """統括の指摘 2026-12-25「今の画像で移行計画書がどことも線でつながらず浮いている」。"""
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    monkeypatch.setattr(render, "MAP", m)
    for p in (render.map_plan(), rs.doc_map_plan(m)):
        on = {i for e in p["lay"]["edges"] for x in e["of"] for i in (x["from"], x["to"])}
        band = set((p["lay"]["band"] or {}).get("boxes") or {})
        assert [m["docs"][r["id"]]["name"] for _, _, r in DMG.rows(p["lay"]) if r["id"] not in on | band] == []
    linked = {i for e in m["links"] for i in (e["from"], e["to"])}
    assert [d["name"] for i, d in m["docs"].items() if d["phase"] != doc_map.CROSS and i not in linked] == []   # 箱に含めた文書も


def test_ほかの文書を含む箱は_どの図でも冊数を名前の後に出す(tmp_path, monkeypatch):
    """統括の指摘 2026-12-25「重ねた箱は、何冊入っているかが今は見えない」。"""
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    monkeypatch.setattr(render, "MAP", m)
    for p in (render.map_plan(), rs.doc_map_plan(m)):
        seen = 0
        for _, _, r in DMG.rows(p["lay"]):
            n = len({i for i, _ in p["m"]["members"][r["id"]]} - {r["id"]})
            text = r["lines"][-1] if n else "".join(r["lines"])   # 「＋」と数字は同じ行（最後の行）に置く
            assert text.endswith(f"＋{n}") if n else "＋" not in text, (r["id"], n, text)
            seen += bool(n)
        assert seen >= 5


HELD = "図の箱に含む文書"


def _front(deck, cat, tmp_path, did, monkeypatch):
    monkeypatch.setattr(rs.REFS, "load_inputs", lambda root: [RFP])
    rs.REF = REFS.Refs()
    n0 = len(deck.slides)
    rs.front_pages(deck, tmp_path, cat, did, [])
    return deck.slides[n0:]


@pytest.mark.parametrize("did, title", [("DOC-P01", "この文書の位置づけ"), ("DOC-X04", "成果物の関連の図")])
def test_全体を説明する資料では_箱に含めた文書の名前を_次の枚の表で全部読める(deck, tmp_path, monkeypatch, did, title):
    cat = case(tmp_path, "A")
    pages = _front(deck, cat, tmp_path, did, monkeypatch)
    titles = [x["title"] for x in pages]
    at = titles.index(title)
    assert titles[at + 1] == HELD and titles.count(HELD) == 1   # 1 枚に収まる（続きの枚に割れない）
    cells = "".join(c.text for y in pages[at + 1]["slide"].shapes if y.has_table for row in y.table.rows for c in row.cells)
    p = rs.doc_map_plan(doc_map.model(cat, [RFP]))
    inside = [n for b, ms in p["m"]["members"].items() for i, n in ms if i != b]
    assert len(inside) > 20 and [n for n in inside if re.sub(r"\s", "", n) not in re.sub(r"\s", "", cells)] == []
    assert "名前は次の枚" in _text(pages[at]["slide"])


def _text(slide):
    return "".join(x.text_frame.text for x in slide.shapes if x.has_text_frame)


def test_ほかの資料には表の枚を足さず_凡例で成果物定義書を案内する(deck, tmp_path, monkeypatch):
    """統括の決め 2026-12-25: 同じ表が何十冊にも出て、顧客が読む枚数が増える。"""
    cat = case(tmp_path, "A")
    pages = _front(deck, cat, tmp_path, "DOC-R02", monkeypatch)
    assert not [x["title"] for x in pages if x["title"].startswith(HELD)]
    assert "名前は成果物定義書" in _text(next(x["slide"] for x in pages if x["title"] == "この文書の位置づけ"))
    # 成果物定義書を作らない案件では、無い文書を案内しない（PJ 計画書 → それも無ければ発表者ノート）
    cat["documents"] = [d for d in cat["documents"] if d["id"] != "DOC-X04"]
    text = _text(next(x["slide"] for x in _front(deck, cat, tmp_path, "DOC-R02", monkeypatch) if x["title"] == "この文書の位置づけ"))
    assert "名前は PJ 計画書" in text and "成果物定義書" not in text
    for d in cat["documents"]:
        d.pop("map_names", None)
    text = _text(next(x["slide"] for x in _front(deck, cat, tmp_path, "DOC-R02", monkeypatch) if x["title"] == "この文書の位置づけ"))
    assert "名前はノート" in text


def test_成果物定義書の図は_全部の文書で同じ絵で_太い枠の説明を書かない(deck, tmp_path, monkeypatch):
    cat = case(tmp_path, "A")
    a = next(x["slide"] for x in _front(deck, cat, tmp_path, "DOC-X04", monkeypatch) if x["title"] == "成果物の関連の図")
    b = _slides(deck, cat, tmp_path, "DOC-R02", monkeypatch)[0]

    def at(s):   # 図の頭からの位置（冒頭の文の行数で、図の始まる高さは変わる）
        fig = [x for x in _fig(s) if not x.name.startswith("線:")]
        top = min(x.top for x in fig)
        return sorted((x.name, round(x.left / 9525), round((x.top - top) / 9525), round(x.width / 9525), round(x.height / 9525)) for x in fig)
    assert at(a) == at(b) and "太い枠" not in _text(a)
    deck.prs.save(tmp_path / "x.pptx")
    assert rs.check_pptx(tmp_path / "x.pptx", toc=False) == []   # 図の字の下限（9pt）は、この枚にも効く


@pytest.mark.parametrize("n", ["A", "B", "C"])
def test_WBS_はどの図でも自分の箱で出す(grid, tmp_path, n):
    """統括の決め 2026-12-25: 発注元が一番見る成果物なので「PJ計画書＋3」に隠さない。課題・リスクの管理簿は含めてよい。"""
    m = doc_map.model(case(tmp_path, n), [RFP])
    for p in (grid.web_plan(m), rs.doc_map_plan(m), grid.plan(m, 888, 329, 9.0)):
        assert "DOC-P02" in p["m"]["order"] and "DOC-P02" not in p["folded"]


def test_目録で隠さないと決めた文書は_まとまりの中でも箱の名前に残る(grid):
    docs = [{"id": f"DOC-P0{k}", "name": f"計画{k}", "map_group": "計画"} for k in (1, 2, 4, 5)]
    docs[2]["map_keep"] = True
    m = doc_map.model({"documents": docs})
    assert grid.groups(m) == [["DOC-P04", "DOC-P01", "DOC-P02", "DOC-P05"]]
    docs[0]["map_keep"] = True
    assert all(g[0] in ("DOC-P01", "DOC-P04") and not {"DOC-P01", "DOC-P04"} & set(g[1:]) for g in grid.groups(doc_map.model({"documents": docs})))
    assert not any({"DOC-P01", "DOC-P04"} & set(x) for x in grid._merges(doc_map.model({"documents": docs})))


def test_凡例は_その図に実際にある印だけを書く(deck, tmp_path, monkeypatch):
    """統括の指摘 2026-12-25: 図に「＋2」が 1 つも無いのに、凡例が「＋2」を説明していた。"""
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    for x in (DMG.web_plan(m), rs.doc_map_plan(m)):
        marks = {t for _, _, r in DMG.rows(x["lay"]) for t in re.findall(r"＋\d+$", r["lines"][-1])}
        assert marks and set(re.findall(r"＋\d+", DMG.legend(x["lay"]))) <= marks and "＋" in DMG.legend(x["lay"])
    small = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}, {"name": "基本設計", "letters": ["D"]}]},
             "documents": [{"id": "DOC-R01", "name": "要件", "feeds": ["DOC-D01"]}, {"id": "DOC-D01", "name": "設計"}]}
    lay = DMG.web_plan(doc_map.model(small))["lay"]
    assert DMG.legend(lay) == ""   # 線は 1 種類なので、線の読み方は書かない（後でやること 578）
    monkeypatch.setattr(render, "MAP", doc_map.model(small))
    assert "＋" not in re.search(r"<figcaption.*?</figcaption>", render.map_figure_html("index.html"), re.S).group(0)
    s = _slides(deck, small, tmp_path, "DOC-R01", monkeypatch)[0]
    assert not any("＋" in x.text_frame.text for x in s.shapes if x.has_text_frame)


def test_箱に含めた文書の名前は_位置づけの枚の発表者ノートにも出す(deck, tmp_path, monkeypatch):
    cat = case(tmp_path, "A")
    s = _slides(deck, cat, tmp_path, "DOC-R02", monkeypatch)[0]
    note = s.notes_slide.notes_text_frame.text if s.has_notes_slide else ""
    p = rs.doc_map_plan(doc_map.model(cat, [RFP]))
    assert [n for _, ns in DMG.inside(p) for n in ns if n not in note] == []


def test_移行計画書は要件定義_移行手順書は移行の列で_移行設計書を通ってつながる(tmp_path):
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    assert (m["docs"]["DOC-P03"]["phase"], m["docs"]["DOC-P06"]["phase"]) == ("要件定義", "移行")
    got = {(e["from"], e["to"]) for e in m["links"]}
    assert {("DOC-P03", "DOC-T01"), ("DOC-P03", "DOC-D04"), ("DOC-D04", "DOC-P06")} <= got


def test_画面でも多すぎれば_全体図の後に分野ごとの図を並べる(tmp_path, monkeypatch):
    cat = case(tmp_path, "C")
    monkeypatch.setattr(render.DMG, "WEB", (800.0, 500.0))
    h = _html(monkeypatch, cat)
    assert h.count("<svg") >= 3 and "分野ごとの図" in h
    first = re.search(r"<svg.*?</svg>", h, re.S).group(0)
    m = doc_map.model(cat, [RFP])
    boxes = set(re.findall(r'data-doc="([^"]+)"', first))
    assert boxes <= set(m["order"]) and [i for i in m["order"] if i not in boxes and m["docs"][i]["name"] not in first] == []   # 全体図の箱か、箱に触れると出る名前に全部ある


def test_分野の図でも多すぎるときは_近い箱をまとめて下限を守り_まとめた文書の頁にも出す(deck, tmp_path, monkeypatch):
    """2026-12-25: 写す文書の組が 1 冊ずれると、1 つの分野に 32 箱が入り 8.8pt になった。"""
    cat = case(tmp_path, "C")
    m = doc_map.model(cat, [RFP])
    p = rs.doc_map_plan(m)
    assert p["bundle"] and all(x["lay"]["scale"] * DMG.FONT >= 8.995 and DMG.problems(x["lay"]) == [] for x in p["details"].values())
    held = [(a, i) for a, x in p["details"].items() for i in x.get("folded") or [] if m["docs"][i]["area"] == a]
    assert held   # この目録では、分野の図でもまとめている
    s = _slides(deck, cat, tmp_path, held[0][1], monkeypatch)
    assert len(s) == 2 and min(_pts(s[1])) >= 9.0


def test_画面のフェーズも_全部の工程の矢羽根で_名前は目録のものを使う(tmp_path, monkeypatch):
    cat = case(tmp_path, "A")
    names = _phase_names(cat)
    svg = re.search(r"<svg.*?</svg>", _html(monkeypatch, cat), re.S).group(0)
    at = {p: float(x) for p, x in re.findall(r'data-phase="([^"]+)"><path d="M ?([\d.]+)', svg)}   # 描く順でなく、左から右の順
    assert sorted(at, key=at.get) == names and svg.count('class="dm-p') == len(names)
    assert "文書の無いフェーズ:" not in svg
    cat["legend"] = dict(cat.get("legend") or {}, phases=[{"name": "開発" if x == "実装" else x, "letters": []} for x in names])
    svg = re.search(r"<svg.*?</svg>", _html(monkeypatch, cat), re.S).group(0)
    assert "開発" in re.findall(r'data-phase="([^"]+)"', svg)


def test_画面の図の文書は_前後の文書と結びつき_押すとその文書へ飛べる(tmp_path, monkeypatch):
    h = _html(monkeypatch, case(tmp_path, "A"))
    g = re.search(r'<g class="dm-d[^"]*" data-doc="DOC-R01" data-near="([^"]*)"', h)
    assert {"DOC-X03", "DOC-P01", "DOC-R02", "DOC-D03"} <= set(g.group(1).split())   # 触れたときに浮かせる前後の文書
    assert 'href="20-要件定義/a.html"' in h
    assert 'data-ends="' in h                                                          # 線も前後の文書だけを浮かせる
    assert "data-near" in render.JS and "focusin" in render.JS                         # キーボードでも同じ


# ---------------------------------------------------------------- 配置の道具（内の輪）
@pytest.mark.parametrize("n", ["A", "B", "C"])
@pytest.mark.parametrize("bundle", [False, True])
def test_配置は_重なり_箱の横切り_切れた字_斜めの線_戻る線が_0_件で_線を黙って落とさない(grid, tmp_path, n, bundle):
    m = doc_map.model(case(tmp_path, n), [RFP])
    lay = grid.fit(m, 888, 329, bundle=bundle)
    assert grid.problems(lay) == []
    assert lay["w"] * lay["scale"] <= 888.01 and lay["h"] * lay["scale"] <= 329.01
    drawn = {(e["from"], e["to"]) for x in lay["edges"] for e in x["of"]}
    rest = {(e["from"], e["to"]) for e in lay["hidden"] + lay["inner"]}
    assert drawn | rest == {(e["from"], e["to"]) for e in m["edges"]} and not drawn & rest
    assert lay["hidden"] == []
    assert grid.fit(m, 888, 329, bundle=bundle) == lay   # 同じ目録からは同じ図


@pytest.mark.parametrize("n", ["A", "B", "C"])
@pytest.mark.parametrize("bundle", [False, True])
def test_どの矢羽根も自分の工程の列の真上にあり_文書の無い工程は列の側にも同じ幅の空きを取る(grid, tmp_path, n, bundle):
    cat = case(tmp_path, n)
    lay = grid.fit(doc_map.model(cat, [RFP]), 888, 329, bundle=bundle)
    hs = lay["heads"]
    assert [h["name"] for h in hs] == _phase_names(cat)
    assert hs[0]["x"] == 0 and abs(hs[-1]["x"] + hs[-1]["w"] - lay["w"]) < 0.01
    for a, b in itertools.pairwise(hs):
        assert abs(a["x"] + a["w"] - b["x"]) < 0.01                                            # 隣と切れ目が無い
    for h in hs:
        assert doc_map.text_w(h["name"], grid.FONT) * doc_map.FIT <= h["w"] - grid.TIP, h     # 矢の先と切り込みの間に名前が入る
        assert bool(h["span"]) == any(b["phase"] == h["name"] for b in lay["boxes"].values()), h
        for b in lay["boxes"].values():
            assert h["y"] + h["h"] < b["y"]
            if b["phase"] == h["name"]:
                assert h["x"] <= b["x"] + 0.01 and b["x"] + b["w"] <= h["x"] + h["w"] + 0.01, h
            else:                                                                               # 矢羽根の下に、ほかの工程の箱が無い
                assert b["x"] + b["w"] <= h["x"] + 0.01 or h["x"] + h["w"] <= b["x"] + 0.01, (h, b["phase"])


def test_字が下限を割るときは_まとまりを1つの箱にたたみ_それでも割れば行を詰める(grid, tmp_path):
    """場所の作り方の順（親の決定 2026-12-25）: 同じ工程・同じ分野のまとまりを「＋2」の箱に → 行の高さを詰める。"""
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    free = grid.plan(m, 888, 329, 7.0)
    assert not free["bundle"] and free["folded"] == [] and not free["tight"]        # 足りていれば何もしない
    got = grid.plan(m, 888, 329, 9.0)
    assert not got["bundle"] and got["lay"]["scale"] * grid.FONT >= 8.995 and (got["folded"] or got["tight"])
    got = grid.plan(m, 1050, 645, grid.WEB_MIN, 1.6)   # 画面の枠（1260）より狭い所
    assert not got["bundle"] and got["lay"]["scale"] * grid.FONT >= 11.995 and got["folded"]
    assert grid.problems(got["lay"]) == [] and len(got["lay"]["hidden"]) == got["lay"]["back"]
    for i in got["folded"]:   # たたんだ文書は、同じ工程・同じ分野の箱に数えられ、どの箱かを言える
        at = got["m"]["box_of"][i]
        assert at in got["m"]["order"] and i in [x for x, _ in got["m"]["members"][at]]
        assert (m["docs"][i]["phase"], m["docs"][i]["area"]) == (m["docs"][at]["phase"], m["docs"][at]["area"])
        assert m["docs"][at]["short"] in grid.key_of(got["m"], i)


def test_まとまりで足りなければ_同じ工程と分野の箱をたたみ_つながりの多い文書の名前は残す(grid, tmp_path):
    m = doc_map.model(case(tmp_path, "B"), [RFP])
    got = grid.plan(m, 888, 329, 9.0)
    deg = {i: sum(i in (e["from"], e["to"]) for e in m["edges"]) for i in m["order"]}
    extra = set(got["folded"]) - {i for g in grid.groups(doc_map.folded(m)) for i in g}
    assert not got["bundle"] and extra and all(deg[i] <= grid.KEEP for i in extra)
    assert grid.problems(got["lay"]) == [] and len(got["lay"]["hidden"]) == got["lay"]["back"]


def test_たたむと引き継ぎが輪になる組は_たたまない(grid):
    """甲 → 乙 → 丙 の甲と丙を 1 つの箱にすると、甲 ⇄ 乙 の輪になり、左から右へ並べられない。"""
    cat = {"legend": {"phases": [{"name": "要件定義", "letters": ["R"]}]},
           "documents": [{"id": "DOC-R01", "name": "甲", "map_group": "組", "feeds": [{"to": "DOC-R02", "what": "内容"}]},
                         {"id": "DOC-R02", "name": "乙", "feeds": [{"to": "DOC-R03", "what": "内容"}]},
                         {"id": "DOC-R03", "name": "丙", "map_group": "組"}]}
    m = doc_map.model(cat)
    assert grid.groups(m) == []
    assert {frozenset([*t, *t.values()]) for t in grid._merges(m)} == {frozenset(["DOC-R01", "DOC-R02"]), frozenset(["DOC-R02", "DOC-R03"])}


def test_フェーズの文書を全部隠すまとまりは_最後にたたむ(grid):
    """運用保守の 4 冊が最初に 1 箱になり、そのフェーズに何の文書があるかが図から読めなくなった。"""
    f = lambda t: [{"to": t, "what": "内容"}]
    cat = {"legend": {"phases": [{"name": "基本設計", "letters": ["D"]}, {"name": "運用保守", "letters": ["O"]}]},
           "documents": [{"id": "DOC-D01", "name": "甲", "map_group": "設計", "feeds": f("DOC-D03")}, {"id": "DOC-D02", "name": "乙", "map_group": "設計", "feeds": f("DOC-D03")},
                         {"id": "DOC-D03", "name": "丙"}, {"id": "DOC-O01", "name": "丁", "map_group": "運用"}, {"id": "DOC-O02", "name": "戊", "map_group": "運用"}]}
    assert grid.groups(doc_map.model(cat)) == [["DOC-D01", "DOC-D02"], ["DOC-O01", "DOC-O02"]]


def test_行を詰めた配置でも_字は箱に入り_崩れない(grid, tmp_path):
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    a, b = grid.fit(m, 888, 329), grid.fit(m, 888, 329, tight=True)
    assert b["line"] < a["line"] and b["scale"] > a["scale"] and grid.problems(b) == []


def test_崩れの検査は_重なり_横切り_はみ出し_斜めを見つける(grid, tmp_path):
    lay = grid.fit(doc_map.model(case(tmp_path, "A"), [RFP]), 888, 329)
    a, b = lay["boxes"]["DOC-D01"], lay["boxes"]["DOC-D03"]

    def broken(f):
        x = copy.deepcopy(lay)
        f(x)
        return " ".join(grid.problems(x))
    assert "箱が重なる" in broken(lambda x: x["boxes"]["DOC-D01"].update(y=b["y"], x=b["x"]))
    y = a["y"] + a["h"] / 2
    assert "線が箱を横切る" in broken(lambda x: x["edges"].append({"u": "RFP", "v": "DOC-T04", "pts": [(a["x"] - 9, y), (a["x"] + a["w"] + 9, y)]}))
    assert "字が箱からはみ出す" in broken(lambda x: x["boxes"]["DOC-D01"]["rows"][0].update(lines=["とても長い名前" * 9]))
    assert "斜めの線" in broken(lambda x: x["edges"][0].update(pts=[(0, 0), (9, 9)]))
    assert "フェーズの名前が入らない" in broken(lambda x: x["heads"][1].update(w=12.0))
    assert "箱が図の外" in broken(lambda x: x["boxes"]["DOC-D01"].update(x=lay["w"]))


def test_分野は_文書の_map_area_目録の_map_areas_既定の順で決まる():
    docs = [{"id": "DOC-R01", "name": "業務要件定義書", "phase": "要件定義"}, {"id": "DOC-T01", "name": "全体テスト計画書", "phase": "要件定義"},
            {"id": "DOC-R99", "name": "その他", "phase": "要件定義", "map_area": "テスト"}]
    m = doc_map.model({"documents": docs})
    assert [m["docs"][i]["area"] for i in m["order"]] == ["業務と機能", "テスト", "テスト"] and m["areas"][0] == "PJ 管理"
    m = doc_map.model({"legend": {"map_areas": [{"name": "甲", "letters": ["T"]}, {"name": "乙", "default": True}]}, "documents": docs[:2]})
    assert [m["docs"][i]["area"] for i in m["order"]] == ["乙", "甲"]


def test_名前の折り返しは_語の途中と_1_字残りを避け_字を落とさない(grid):
    for s, w in (("業務要件定義書", 52), ("データモデル 概念", 72), ("エンティティ一覧（論理データモデル）", 100), ("全体テスト計画書", 60)):
        got = grid.wrap(s, w)
        assert re.sub(r"\s", "", "".join(got)) == re.sub(r"\s", "", s) and all(len(x) > 1 for x in got)
        assert all(doc_map.text_w(x, 10) <= w for x in got)
    assert grid.wrap("業務要件定義書", 52) == ["業務要件", "定義書"]
    assert not any(re.match("[）」、。ー]", x) for s in ("詳細設計書（機能・画面ほか）", "インフラ設計書") for w in range(40, 120, 4) for x in grid.wrap(s, w))


def test_分野ごとの図は_その分野の線を全部と_つながる相手を出す(grid, tmp_path):
    m = doc_map.model(case(tmp_path, "C"), [RFP])
    p = grid.plan(m, 888, 329, 9.0, part_h=344)
    assert p["bundle"] and set(p["details"]) <= set(m["areas"])
    left, want = {(e["from"], e["to"]) for e in m["edges"]}, set()
    for d in p["details"].values():   # 全体図で束ねた線は、どれかの分野の図に 1 本ずつある（まとめた箱の文書の線は、その箱から出る）
        at = d["m"]["box_of"]
        drawn = {(e["from"], e["to"]) for x in d["lay"]["edges"] for e in x["of"]}
        left -= {(a, b) for a, b in left if (at.get(a, a), at.get(b, b)) in drawn or at.get(a, a) == at.get(b, b)}
        want |= drawn - {(at.get(e["from"], e["from"]), at.get(e["to"], e["to"])) for e in m["edges"]}
    assert left == set() and want == set()
    for d in p["details"].values():
        assert grid.problems(d["lay"]) == [] and d["lay"]["scale"] * grid.FONT >= 9.0


def test_Excel_の関連図も同じ配置で_画像の中に全部の文書の名前が入る(grid, tmp_path):
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    lay = grid.fit(m, *grid.WEB)
    colors = {k: "336699" for k in ("white", "ink", "gray", "rule", "indigo", "indigo_light")}
    data = grid.png(lay, m, colors)
    assert data is None or data[:4] == b"\x89PNG"   # 字体が無い機械では画像を作らない
    assert {r["id"] for b in itertools.chain(lay["boxes"].values(), lay["band"]["boxes"].values()) for r in b["rows"]} == set(m["order"])


# ---------------------------------------------------------------- 箱を持たない文書のつながり
def _held():
    """乙（甲の箱に含める）→ 丙、甲 → 丙、丙 → 台帳（横断）、乙 → 甲（同じ箱）。"""
    f = lambda *xs: [{"to": t, "what": w} for t, w in xs]
    return {"legend": {"phases": [{"name": "基本設計", "letters": ["D"]}, {"name": "運用保守", "letters": ["O"]}]},
            "documents": [{"id": "DOC-D11", "name": "甲"}, {"id": "DOC-D12", "name": "バッチ一覧", "map": False, "map_with": "DOC-D11",
                                                         "feeds": f(("DOC-O01", "運用で見るバッチ"), ("DOC-D11", "まとめ"))},
                          {"id": "DOC-O01", "name": "丙", "feeds": f(("DOC-X01", "完了の根拠"))}, {"id": "DOC-X01", "name": "台帳", "phase": "横断"},
                          {"id": "DOC-D13", "name": "廃止した一覧", "status": "廃止", "feeds": f(("DOC-O01", "昔の内容"))}]}


def test_箱に含めた文書のつながりは_位置づけの文では自分の名前で_図では含める箱から引く():
    m = doc_map.model(_held())
    text = "".join(doc_map.position_text(m, "DOC-O01"))
    assert "この文書は、バッチ一覧（運用で見るバッチ）を受けて作る。" in text and "廃止した一覧" not in text
    assert [(e["from"], e["to"]) for e in m["edges"]] == [("DOC-D11", "DOC-O01")]   # 同じ箱の中と、下の帯の文書への線は引かない


def test_下の帯の文書へのつながりも_位置づけの文に書く():
    m = doc_map.model(_held())
    assert "内容は、台帳（完了の根拠）へ引き継ぐ。" in "".join(doc_map.position_text(m, "DOC-O01"))
    assert "丙（完了の根拠）を受けて作る。" in "".join(doc_map.position_text(m, "DOC-X01"))


def test_同じ箱から同じ相手への線は_1_本にまとめ_引き継ぐものを両方残す():
    cat = _held()
    cat["documents"][0]["feeds"] = [{"to": "DOC-O01", "what": "業務の流れ"}]
    m = doc_map.model(cat)
    assert [(e["from"], e["to"], e["what"]) for e in m["edges"]] == [("DOC-D11", "DOC-O01", "業務の流れ・運用で見るバッチ")]
    assert "この文書は、甲（業務の流れ）、バッチ一覧（運用で見るバッチ）を受けて作る。" in "".join(doc_map.position_text(m, "DOC-O01"))


def test_関連の一覧の表に_目録のつながりが_1_本も落ちずに_文書の名前で載る(tmp_path, monkeypatch):
    cat = _bundled(tmp_path)
    monkeypatch.setattr(render, "MAP", doc_map.model(cat))
    by = {d["id"]: d for d in cat["documents"]}
    inside = set(render.MAP["box_of"])   # 廃止・補足資料のほかの文書
    want = {(by[a]["name"], by[f["to"]]["name"]) for a in by for f in doc_map._feeds(by[a].get("feeds")) if a in inside and f["to"] in inside}
    assert {(r["from"], r["to"]) for r in render.map_rows()} == want
    assert ("現行資産一覧", "非互換の一覧") in want


def test_箱を持たない文書の頁も_自分の渡し先と受け取る元を言う():
    import design_books as DB
    cat = _held()
    cat["documents"].append({"id": "DOC-D14", "name": "つながりの無い一覧", "map": False, "map_with": "DOC-D11"})
    mm = doc_map.model(cat)
    by = {d["id"]: d for d in cat["documents"]}
    text = DB.position_of(DB.Model(catalog=cat), by["DOC-D12"], mm)
    assert "この文書の内容は、甲（まとめ）、丙（運用で見るバッチ）へ引き継ぐ。" in text or "この文書の内容は、丙（運用で見るバッチ）、甲（まとめ）へ引き継ぐ。" in text
    assert "この文書は、案件の最初に作る" not in text   # 受け取る元が目録に無いだけで、最初とは限らない
    assert "この文書の内容は" not in DB.position_of(DB.Model(catalog=cat), by["DOC-D14"], mm)


def test_一覧の図の下の表で_箱に含めた文書の名前を全部読める(tmp_path, monkeypatch):
    """箱は「＋4」とだけ出るので、含めた文書（総合テスト仕様書ほか）が図から消えたように見えないようにする。画面と Excel の両方。"""
    from openpyxl import Workbook
    cat = _bundled(tmp_path)
    monkeypatch.setattr(render, "MAP", doc_map.model(cat, [RFP]))
    monkeypatch.setattr(render, "DOC_HTML", {})
    held = DMG.inside(render.map_plan())
    assert any("総合テスト仕様書（基本設計）" in names for box, names in held if box == "全体テスト計画書")
    h = render.map_section_html()
    assert h.index("<svg") < h.index('aria-label="図の箱に含む文書"')
    table = h.split('aria-label="図の箱に含む文書"')[1].split("</table>")[0]
    for box, names in held:
        row = next(r for r in table.split("<tr>") if f"{box}＋{len(names)}" in r)
        assert all(n in row for n in names), box
    wb = Workbook()
    render.map_sheet(wb, "2026-12-26")
    cells = {str(r[0]): str(r[1]) for r in wb["図の箱に含む文書"].iter_rows(values_only=True) if r[0] and len(r) > 1}
    for box, names in held:
        assert all(n in cells[f"{box}＋{len(names)}"] for n in names), box


# ---------------------------------------------------------------- 線の色と太さ（後でやること 578）
@pytest.mark.parametrize("n", ["A", "C"])
def test_スライドの線は_どの文書の図でも全部同じ色と太さで_線の太さの注を書かない(deck, tmp_path, monkeypatch, n):
    cat = case(tmp_path, n)
    for did in ("DOC-R02", "DOC-P01", "DOC-X04"):   # つながりの多い文書・少ない文書・自分の箱の無い文書
        for s in _slides(deck, cat, tmp_path, did, monkeypatch):
            lines = [x for x in s.shapes if x.name.startswith("線:")]
            assert lines and {(str(x.line.color.rgb), x.line.width) for x in lines} == {(str(rs.AI), rs.Pt(1))}
            notes = "".join(x.text_frame.text for x in s.shapes if x.name == "詳細と注記")
            assert "太い線" not in notes and "細い線" not in notes


@pytest.mark.parametrize("n", ["A", "C"])
def test_画面の図の線も_全部同じ色と太さと矢じりで_線の太さの注を書かない(tmp_path, monkeypatch, n):
    h = _html(monkeypatch, case(tmp_path, n), "DOC-R02")
    for fig in re.findall(r"<svg.*?</svg>", h, re.S):
        lines = re.findall(r'<path class="dm-e"[^>]*? stroke="([^"]+)" stroke-width="([^"]+)"[^>]*? marker-end="url\(#([^"]+)\)"', fig)
        assert len(lines) == fig.count('class="dm-e"') > 0
        assert {(c, w) for c, w, _ in lines} == {(DMG.CSS_COLORS["accent"], "1")} and len({k for _, _, k in lines}) == 1
        assert fig.count("<marker ") == 1
        assert re.findall(r"<marker .*?</marker>", fig, re.S)[0].count(f'fill="{DMG.CSS_COLORS["accent"]}"') == 1   # 矢じりの塗りも、線と同じ色
    assert "太い線" not in h and "細い線" not in h


def test_スライドの関連図の箱は_折り直しで行を増やさない():
    """箱の高さは、字の幅だけで折ったときの行の数で決める。折る所を選び直しても、行は増やさない（増えると、箱の並びが変わる）。"""
    want = {("全体テスト計画書＋4", 76): ["全体テスト", "計画書＋4"], ("エンティティ一覧（論理データモデル）＋1", 86): ["エンティティ", "一覧（論理データ", "モデル）＋1"],
            ("詳細設計書（機能・画面ほか）＋7", 70): ["詳細設計書", "（機能・", "画面ほか）＋7"]}
    for (name, w), lines in want.items():
        DMG._WRAPS.clear()
        assert DMG.wrap(name, w, False) == lines, (name, w)


def test_Excel_の関連図の線も_全部同じ色と太さで描く(tmp_path, monkeypatch):
    image = pytest.importorskip("PIL.ImageDraw")
    m = doc_map.model(case(tmp_path, "A"), [RFP])
    p, seen, line = DMG.web_plan(m), [], image.ImageDraw.line
    monkeypatch.setattr(image.ImageDraw, "line", lambda self, xy, fill=None, width=0, joint=None: (seen.append((fill, width)) if joint else None, line(self, xy, fill, width, joint))[1])
    colors = {"white": "FFFFFF", "indigo": "234E70", "gray": "5E666E", "rule": "C5CCD3", "ink": "1A1A1A"}
    if DMG.png(p["lay"], p["m"], colors) is None:
        pytest.skip("日本語の字体が無い")
    assert len(seen) == len(p["lay"]["edges"]) and set(seen) == {("#234E70", 2)}
