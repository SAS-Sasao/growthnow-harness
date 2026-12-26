"""スライドの上部の文（冒頭の文）が、枚ごとにその 1 枚の要点を言うこと（tools/slide_points.py。後でやること 500）。

- 要点の文は、文書を作る人が原本 docs/00-project/slide-points/{文書 ID}.yaml に、どの行・どの図について書いたか（rows）と一緒に書く
- 前の枚と同じ文は出さない。要点の文がまだ無い枚は空にし、数えて知らせる
- 表の行の中身や枚の割り方が変わったら、古い文を出さず、書き直しが要ると言う（作るときは知らせ、render.py --check で止める）
- 文の中の数・日付・「」の中の名前は、同じ枚の表か図にある
"""
import copy
import re
from pathlib import Path

import pytest
import yaml

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

import render_slides as rs  # noqa: E402
import slide_points as SP  # noqa: E402

SCOPE = "範囲"


def _w(root: Path, rel: str, data) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


LONG = "画面から登録した内容を担当の課長が確かめ、確かめた日と確かめた人の名前を記録に残してから次の業務へ渡す"


def _case(root: Path) -> Path:
    """対象の 5 種類（目標・範囲の対象・範囲の対象外・日程・体制）が、どれも 2 枚以上になる量の原本。"""
    r = "docs/01-requirements"
    _w(root, "project.yaml", {"project": {"name": "テストの案件"}})
    inside = ["受注", "出荷の指示", "在庫の照会", "請求と売上", "入金の消し込み", "返品", "マスタの登録", "帳票の出力", "仕訳の連携", "利用者の教育"]
    outside = ["仕入と買掛", "会計の業務", "倉庫の中の作業", "端末の調達・配布・設定", "取引先への案内", "稼働の後の機能の追加"]
    _w(root, f"{r}/01-requests/scope.yaml", {
        "in_scope": [{"item": f"{x}（{LONG}。{LONG}）", "source": ["RFP-001"] if i % 3 == 0 else ["RQ-001"]} for i, x in enumerate(inside)],
        "out_of_scope": [{"item": x, "reason": (f"RFP §2.2 で対象外。{LONG}。{LONG}" if i in (0, 1, 4) else f"{LONG}。{LONG}"), "source": ["RQ-002"]}
                         for i, x in enumerate(outside)]})
    phases = [("提案と契約", 1, 3), ("要件定義", 3, 5), ("基本設計", 6, 8), ("詳細設計", 7, 8), ("実装", 7, 10), ("内部結合テスト", 10, 11),
              ("外部結合テスト", 10, 11), ("総合テスト", 11, 12), ("受入テスト", 12, 12), ("移行のリハーサル", 11, 12), ("切り替え", 13, 13), ("運用保守", 13, 15)]
    ym = lambda m: f"{2027 + (m - 1) // 12}-{(m - 1) % 12 + 1:02d}"  # noqa: E731
    miles = ["RFP の発行", "提案の締め切り", "選定の結果の通知", "契約", "要件の承認", "形式の取り決めの期限", "帳票の項目の受け取り", "設計の承認", "受入の承認",
             "切り替えの判定", "稼働", "戻すかの判定", "前のシステムの停止", "保守の開始"]
    days = ["2027-01-10", "2027-02-14", "2027-02-26", "2027-03-05", "2027-05-28", "2027-05-31", "2027-06-30", "2027-08-27", "2027-12-20", "2027-12-24",
            "2028-01-11", "2028-01-25", "2028-03-31", "2028-04-01"]
    dept = ["営業本部", "物流部", "経理部", "品質保証部"]
    people = [{"id": "SH-01", "role": "決裁者", "dept": "経営層", "side": "発注元"},
              {"id": "SH-02", "role": "窓口", "dept": "情報システム部", "side": "発注元", "count": 9},
              {"id": "SH-03", "role": "開発側の PM", "dept": "開発部", "side": "開発側"}]
    people += [{"id": f"SH-{10 + i}", "role": f"{d}の担当", "dept": d, "side": "発注元", "count": 5 + i} for i, d in enumerate(dept)]
    people += [{"id": f"SH-{20 + i}", "role": x, "dept": "開発部", "side": "開発側", "count": 4 + i} for i, x in enumerate(["設計", "実装", "テスト", "移行"])]
    meets = [{"name": n, "purpose": f"{LONG}。{LONG}", "frequency": f, "attendees": ["SH-02", "SH-03"]}
             for n, f in (("ステアリング会議", "月 1 回"), ("要件定義の定例", "週 1 回（案）"), ("分科会（受注・マスタ）", "週 1 回（案）"), ("分科会（出荷・在庫）", "週 1 回"),
                          ("分科会（請求）", "隔週（案）"), ("外部連携の調整会議", "隔週"), ("移行の調整会議", "月 1 回"), ("品質の会議", "月 1 回"), ("開発の定例", "週 1 回"))]
    _w(root, f"{r}/02-business/stakeholders.yaml", {"items": people, "meetings": meets})
    goal = lambda a: {"aspect": a, "goal": f"{a}を守る。{LONG}", "criteria": f"{LONG}。{LONG}。{LONG}", "measure": LONG, "when": "受入の承認の日", "basis": ["DC-001"]}  # noqa: E731
    _w(root, f"{r}/04-plan/plan.yaml", {
        "project_goals": {"policy": "。".join([LONG] * 5), "items": [goal(a) for a in ("納期", "範囲", "品質", "費用")]},
        "master_schedule": {"from": "2027-01", "to": "2028-04", "phases": [
            {"id": f"PH-{i}", "name": n, "start": ym(a), "end": ym(b), **({"gate": "受入"} if n == "受入テスト" else {})} for i, (n, a, b) in enumerate(phases, 1)]},
        "milestones": [{"name": n, "date": d} for n, d in zip(miles, days)],
        "team": [{"role": "経営層・決裁者", "who": "SH-01", "duty": "承認"}, {"role": "発注の窓口", "who": "SH-02", "duty": "回答"},
                 {"role": "開発側の PM", "who": "SH-03", "duty": "計画"}]
        + [{"role": f"{d}の業務の担当", "who": [f"SH-{10 + i}"] + [f"SH-{10 + (i + 1) % 4}"], "duty": "確認"} for i, d in enumerate(dept)]
        + [{"role": f"{x}チーム", "who": [f"SH-{20 + i}"], "duty": "開発"} for i, x in enumerate(["設計", "実装", "テスト", "移行"])]})
    return root


def _flat(t: str) -> str:
    return re.sub(r"[\v\n]", "", t)


def _lead(s):
    return next((_flat(x.text_frame.text) for x in s.shapes if x.name == "冒頭の文"), "")


def _in(prs, section):
    return [s for s in prs.slides if any(x.name == "見出し" and x.text_frame.text.endswith(f" {section}") for x in s.shapes)]


def _p01(tmp: Path) -> Path:
    """範囲の節だけの対応表（表が何枚にも割れる節）。"""
    m = yaml.safe_load((rs.SLIDES_DIR / "p01.yaml").read_text(encoding="utf-8"))
    m["slides"] = [s for s in m["slides"] if s["type"] == "chapter" or rs.sec_name(s) == SCOPE][:3] + [s for s in m["slides"] if rs.sec_name(s) == SCOPE]
    m["slides"] = [s for i, s in enumerate(m["slides"]) if s not in m["slides"][:i]]
    m["checklists"] = []
    mp = tmp / "p01.yaml"
    mp.write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return mp


def _build(root, mp, out):
    res = rs.build(root, out, mp)
    return Presentation(res["path"]), res


@pytest.fixture()
def case(tmp_path):
    return _case(tmp_path / "case"), _p01(tmp_path)


@pytest.mark.parametrize("doc", sorted(rs.mappings()))
def test_どの冊でも_同じ文が_2_枚以上に出ず_空の枚を数える(doc, tmp_path):
    """冊の名前は書かない。対応表（templates/slides/）を足せば、その冊にも当たる。"""
    root = _case(tmp_path / "case")
    res = rs.render(root, tmp_path, rs.mappings()[doc], file_name="x.pptx")
    prs = Presentation(res["path"])
    leads = [t for t in map(_lead, prs.slides) if t]
    assert len(set(leads)) == len(leads), [t for t in set(leads) if leads.count(t) > 1]
    assert res["points"]["bad"] == []
    for no, _ in res["points"]["empty"]:
        assert _lead(prs.slides[no - 1]) == ""
    # 上部の文は、書いた人や節の種類によらず 1 種類の色と大きさ
    looks = {(str(r.font.color.rgb), r.font.size) for s in prs.slides for x in s.shapes if x.name == "冒頭の文" for q in x.text_frame.paragraphs for r in q.runs}
    assert len(looks) <= 1, looks
    said = [_flat(x.text_frame.text) for s in prs.slides for x in s.shapes if x.name == "この頁で言うこと"]
    assert len(set(said)) == len(said), "表の前の説明が続きの枚でも繰り返されている"
    # 下の帯: 凡例や補足に「未確認」と付けない。道具が書く文に作る側の語（原本）を出さない（社内用の冊は除く）
    band = [_flat(x.text_frame.text) for s in prs.slides for x in s.shapes if x.name == "詳細と注記"] + said
    legend = ("◇ は", "画面の箱は", "実線は", "赤の縦線は", "帯は業務の並び順", "行き先の画面の（推定）は", "行・列の数の和は")
    assert [t for t in band for k in legend if k in t and "未確認: " in t.split(k)[0]] == []
    if not str(yaml.safe_load(Path(rs.mappings()[doc]).read_text(encoding="utf-8"))["document"].get("file_name", "")).endswith("社内用"):
        assert [t for t in band if "原本" in t] == []


def test_文の無い枚は空にし_枚の数と表の位置は変えない(case, tmp_path, monkeypatch):
    root, mp = case
    after, res = _build(root, mp, tmp_path / "a" / "x.pptx")
    monkeypatch.setattr(SP, "apply", lambda *a, **k: {"placed": 0, "bad": [], "empty": []})
    before, _ = _build(root, mp, tmp_path / "b" / "x.pptx")
    assert len(after.slides) == len(before.slides)
    pages = _in(after, SCOPE)
    assert len(pages) >= 3 and _lead(pages[0]) and not any(_lead(s) for s in pages[1:])
    assert len(res["points"]["empty"]) == len(pages) - 1
    geo = lambda s: [(x.name, x.left, x.top, x.width, x.height) for x in s.shapes if x.name != "冒頭の文"]  # noqa: E731
    assert [geo(s) for s in after.slides] == [geo(s) for s in before.slides]
    assert res["issues"] == []


def _write(root, mp, texts: dict | None = None):
    """書く所を作り（skeleton）、空の文へ順に文を入れる。"""
    got = SP.refresh(root, mp)
    data = SP.load(root, "DOC-P01")
    for p in data:
        if not p["text"]:
            name = next(k for k in p["rows"] if not k.startswith(SP.HEAD_ROW)).split("｜")[1][:3]
            p["text"] = (texts or {}).get(name) or f"「{name}」から始まる業務の扱いを、契約の前に決めておく。"
    SP.save(root, "DOC-P01", data)
    return got


def test_書く所を作り_書いた文が_その行の載った枚に同じ枠と字で出る(case, tmp_path):
    root, mp = case
    _write(root, mp)
    prs, res = _build(root, mp, tmp_path / "x.pptx")
    pages = _in(prs, SCOPE)
    assert res["points"] == {**res["points"], "bad": [], "empty": [], "placed": len(pages) - 1}
    for s in pages[1:]:
        lead = next(x for x in s.shapes if x.name == "冒頭の文")
        first = next(x for x in s.shapes if x.has_table).table.cell(1, 1).text_frame.text
        assert _flat(first)[:3] in _flat(lead.text_frame.text)
        assert {r.font.size.pt for p in lead.text_frame.paragraphs for r in p.runs} == {rs.LEAD_PT}
    boxes = {(x.left, x.top, x.width, x.height) for s in pages for x in s.shapes if x.name == "冒頭の文"}
    assert len(boxes) == 1
    assert rs.stale_reasons(root, tmp_path / "x.pptx", mp) == []


def test_行の中身が変わったら_古い文を出さず_どこを書き直すかを言い_check_で止まる(case, tmp_path):
    root, mp = case
    _write(root, mp)
    f = root / "docs/01-requirements/01-requests/scope.yaml"
    d = yaml.safe_load(f.read_text(encoding="utf-8"))
    d["out_of_scope"][-1]["reason"] = d["out_of_scope"][-1]["reason"].replace("課長", "部長")   # 最後の枚の行だけ。割り方は同じ
    f.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    prs, res = _build(root, mp, tmp_path / "x.pptx")
    bad = res["points"]["bad"]
    assert len(bad) == 1 and "書き直しが要る" in bad[0] and SCOPE in bad[0] and "稼働の後" in bad[0], bad
    assert _lead(_in(prs, SCOPE)[-1]) == ""
    assert any("上部の文" in x and "稼働の後" in x for x in rs.stale_reasons(root, tmp_path / "x.pptx", mp))
    SP.refresh(root, mp)   # 書く所を作り直すと、前の文は before に移り、文は空になる
    todo = [p for p in SP.load(root, "DOC-P01") if not p["text"]]
    assert len(todo) == 1 and todo[0]["before"]
    _, res = _build(root, mp, tmp_path / "x.pptx")
    assert res["points"]["bad"] == [] and len(res["points"]["empty"]) == 1


def test_行が減って割り方が変わったら_当たらない文を黙って出さない(case, tmp_path):
    root, mp = case
    _write(root, mp)
    f = root / "docs/01-requirements/01-requests/scope.yaml"
    d = yaml.safe_load(f.read_text(encoding="utf-8"))
    d["in_scope"] = d["in_scope"][1:]
    f.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    prs, res = _build(root, mp, tmp_path / "x.pptx")
    n = len(SP.load(root, "DOC-P01"))
    assert res["points"]["bad"] and res["points"]["placed"] + len(res["points"]["bad"]) == n
    shown = [_lead(s) for s in _in(prs, SCOPE)[1:] if _lead(s)]
    assert len(shown) == res["points"]["placed"]


def test_文の原本を直したら_作り直しが要ると出る(case, tmp_path):
    root, mp = case
    _build(root, mp, tmp_path / "x.pptx")
    assert rs.stale_reasons(root, tmp_path / "x.pptx", mp) == []
    _write(root, mp)   # 後からファイルが増えた
    assert any("上部の文" in x for x in rs.stale_reasons(root, tmp_path / "x.pptx", mp))


# ---------------------------------------------------------------- 文の検査
PAGE = SP.Page(no=1, section="体制", title="体制（2/3）", tables=[[["組", "人数", "頻度", "日"], ["要件定義チーム", "6 人", "週 1 回（案）", "2027-11-30"],
                                                                  ["設計と実装のチーム", "14 人", "月 1 回", "2027-10"], ["保守", "14 人", "隔週（案）", "TBD"], ["移行のチーム", "5 人", "週 1 回（案）", "2027-12"]]],
               figures={}, fits=lambda t: len(t) <= 110, room=(2, 0, 12))


def _bad(text, **kw):
    return SP.check_text({"text": text, **kw}, PAGE)


def test_数と日付と名前は_同じ枚の表か図にある物だけを通す():
    assert _bad("要件定義は 6 人、設計と実装は 14 人で受け持つ。保守は作ったチームがそのまま続ける。") == []
    assert _bad("資料は 2027-11-30 までに出す。設計は 2027 年 10 月に始める。") == []
    assert _bad("「保守」は、作ったチームが続ける。") == []
    assert "7 人" in "".join(_bad("要件定義は 7 人で受け持つ。"))
    assert _bad("要件定義は 4 人で受け持つ。")   # 14 人の中の 4 を拾わない
    assert _bad("資料は 2027-12-01 までに出す。") and _bad("設計は 2027 年 9 月に始める。")
    assert "運用チーム" in "".join(_bad("「運用チーム」が続けて受け持つ。"))
    assert "6 万人" in "".join(_bad("要件定義は 6 万人で受け持つ。")) and _bad("費用は 6 千円である。")
    assert _bad("担当の番号は FN-012 で見る。")   # 番号でなく名前で書く


def test_件数は_行の数か_数え方を添えた数だけを通す():
    assert _bad("4 組のうち、設計と実装が一番多い。") == []
    assert _bad("会議の頻度は 3 つがまだ案で、要件定義の前に決める。")
    assert _bad("会議の頻度は 3 つがまだ案で、要件定義の前に決める。", count={3: "（案）"}) == []
    assert _bad("会議の頻度は 5 つがまだ案で、要件定義の前に決める。", count={5: "（案）"})
    assert _bad("同じ人数の組が 2 つあり、保守へそのまま移る。") == []   # 同じ値の行の数


def test_中身の無い文_名前を並べただけの文_長すぎる文_です_ます_を止める():
    for t in ("前の頁の続きである。", "この頁の表を示す。", "要件定義チーム・設計と実装のチーム・保守・移行のチームの 4 組である。", "この頁は、「要件定義チーム」「設計と実装のチーム」「保守」「移行のチーム」を示す。",
              "要件定義は 6 人で受け持ちます。", "要件定義は 6 人で受け持つ", "要件定義は 6 人で受け持つ。" * 10):
        assert _bad(t), t


def test_同じ文を_2_つの枚に書いたら止める(case, tmp_path):
    root, mp = case
    _write(root, mp)
    data = SP.load(root, "DOC-P01")
    for p in data:
        p["text"] = "契約の前に、発注元と開発側で受け持ちを決めておく。"
    SP.save(root, "DOC-P01", data)
    _, res = _build(root, mp, tmp_path / "x.pptx")
    assert sum("同じ文" in b for b in res["points"]["bad"]) == len(data) - 1
    assert [_flat(_lead(s)) for s in Presentation(tmp_path / "x.pptx").slides].count(data[0]["text"]) == 1   # 2 枚目からは出さない


def test_枠に入る行の数を超えた文は_入らないと言う():
    room = (2, rs.Inches(4), 12)
    assert rs.lead_fits("短い文である。", room) and not rs.lead_fits("枠に入らない長い文を書く。" * 12, room)


def test_サブシステムごとに分けた版は_もとの文書の文を_同じ行の載る枚に使う(case, tmp_path):
    root, mp = case
    _write(root, mp)
    n, variant = len(SP.load(root, "DOC-P01")), {"doc": {"id": "DOC-P01-SALES"}}
    got = SP.survey(root, mp, variant)
    assert (got["doc"], got["placed"], got["bad"]) == ("DOC-P01-SALES", n, [])
    assert rs.render(root, tmp_path, Path(mp), file_name="v.pptx", variant=variant)["points"]["placed"] == n


def test_原本の書き方が違えば_どの冊のどこかを言う(tmp_path):
    p = tmp_path / SP.DIR / "DOC-P01.yaml"
    p.parent.mkdir(parents=True)
    for bad in ("points: {a: 1}", "points: [{section: 範囲, text: あ。}]", "points: [", "points: [{section: 範囲, rows: {a: b}, text: あ。, txet: い}]"):
        p.write_text(bad, encoding="utf-8")
        with pytest.raises(SP.PointsError, match="DOC-P01"):
            SP.load(tmp_path, "DOC-P01")
    p.unlink()
    assert SP.load(tmp_path, "DOC-P01") == []


def test_指紋は_改行と本書の頁の番号で変わらず_行の中身で変わる():
    q = copy.copy(PAGE)
    q.tables = [[r[:] for r in PAGE.tables[0]]]
    q.tables[0][1][2] = "週 1\v回（案）"
    assert list(SP.items(q).values()) == list(SP.items(PAGE).values())
    a, b = copy.copy(PAGE), copy.copy(PAGE)
    a.tables, b.tables = [[["根拠"], ["本書 p.12・p.14"]]], [[["根拠"], ["本書 p.13"]]]
    assert SP.items(a) == SP.items(b)
    q.tables[0][1][1] = "7 人"
    assert list(SP.items(q).values()) != list(SP.items(PAGE).values())


def test_表の見出しの名前か行の順だけが変わっても_書き直しが要る():
    """会議体の表は、列の見出しが会議の名前（原本の値）である。入れ替わると ○ の意味が変わる。"""
    def page(*rows):
        return SP.Page(no=1, section="会議体", title="会議体", tables=[[list(r) for r in rows]], figures={}, room=(3, 0, 12))
    head, a, b = ("役割", "請求の分科会", "仕入の調整会議"), ("経理の課長", "○", ""), ("購買の課長", "", "○")
    p = {"section": "会議体", "text": "経理の課長は請求の分科会に出る。", "rows": SP.items(page(head, a, b))}
    assert SP.judge([page(head, a, b)], [p])["placed"] == 1
    for now, why in ((page((head[0], head[2], head[1]), a, b), "仕入の調整会議"), (page((head[0], "請求の部会", head[2]), a, b), "請求の部会"), (page(head, b, a), "行の順")):
        res = SP.judge([now], [p])
        assert res["placed"] == 0 and len(res["bad"]) == 1 and "書き直しが要る" in res["bad"][0] and why in res["bad"][0], res["bad"]


def test_どの枚にも無い行の文は_消さずに残し_当たる枚が無いと言う(case):
    root, mp = case
    lost = {"section": "無くなった節", "rows": {"xyz": "00000000"}, "text": "無くなった表の要点である。"}
    SP.save(root, "DOC-P01", [lost])
    assert "どの枚にも無い" in SP.survey(root, mp)["bad"][0]
    assert SP.refresh(root, mp)["orphan"] == 1
    assert SP.load(root, "DOC-P01")[-1]["text"] == lost["text"]


def test_見出しだけが同じ枚を_近い枚と数えない():
    """列の見出しが同じ別の枚へ、消えた行の文を移さない。"""
    head = ["項目", "内容"]
    gone, other = (SP.Page(no=i, section="範囲", title="", tables=[[head, r]], figures={}) for i, r in ((1, ["移行の対象", "得意先"]), (2, ["通信の経路", "専用線"])))
    p = {"section": "範囲", "text": "得意先だけを移す。", "rows": SP.items(gone)}
    assert SP.nearest(p, [other]) is None
    assert "移行の対象" in SP.judge([other], [p])["bad"][0]


def test_日程の帯の月と_図の線のつなぎ先が変わったら_字が同じでも書き直しが要る(tmp_path):
    from pptx.util import Inches
    def deck(left, to):
        prs = Presentation(str(rs.TEMPLATE))
        s = prs.slides.add_slide(prs.slide_layouts[0])
        for name, x, text in (("見出し", 1, "1-1 日程"), ("冒頭の文", 1, "読み方の文である。"), ("矢羽根:設計", left, "設計"), ("箇条書き", 1, "前提の文"), (f"線:甲→{to}", 3, "")):
            b = s.shapes.add_textbox(Inches(x), Inches(1), Inches(2), Inches(0.5))
            b.name, b.text_frame.text = name, text
        return SP.items(SP.pages(prs)[-1])
    base = deck(2, "乙")
    assert base == deck(2, "乙") and "前提の文" in base
    assert base["図の矢羽根"] != deck(4, "乙")["図の矢羽根"]
    assert base["図の線"] != deck(2, "丙")["図の線"]


def test_文だけを直して確かめるときは描き直さず_原本が変わったら描き直す(case, monkeypatch):
    root, mp = case
    _write(root, mp)
    real, calls = rs.render, []
    monkeypatch.setattr(rs, "render", lambda *a, **k: calls.append(1) or real(*a, **k))
    data = SP.load(root, "DOC-P01")
    data[0]["text"] = "使う人は 987 人である。"
    SP.save(root, "DOC-P01", data)
    got = SP.survey(root, mp)
    assert calls == [] and any("987 人" in b for b in got["bad"]) and got["placed"] == len(data)
    f = root / "docs/01-requirements/01-requests/scope.yaml"
    f.write_text(f.read_text(encoding="utf-8").replace("課長", "部長"), encoding="utf-8")
    assert SP.survey(root, mp)["placed"] == 0 and calls == [1]
    SP.survey(root, mp)
    assert calls == [1]
    monkeypatch.setattr(rs, "generator_digest", lambda *a, **k: "別の版の道具")   # 道具が変わったら、控えを使わない
    SP.survey(root, mp)
    assert calls == [1, 1]


def test_画面の図の凡例は_破線の箱があるときだけ_その意味を書く():
    base = {"id": "SC-01", "name": "受注", "users": ["課長"], "kind": "登録", "devices": ["PC"], "fns": [("受注の登録", "FN-001")]}
    solid, dash = rs.screen_note([dict(base, tbd=False)]), rs.screen_note([dict(base, tbd=False), dict(base, tbd=True)])
    assert solid.startswith("凡例: ") and "破線" not in solid
    assert dash.startswith("凡例: ") and "破線の箱は" in dash
    assert "答え待ち" not in dash and "問合せの記録がある" in dash   # 答えの済んだ問合せの画面も破線になる


def test_続きの枚に道具の決まり文句が残る枚も_書く枚に数える():
    def page(no, lead):
        return SP.Page(no=no, section="体制図", title=f"体制 {no}", tables=[], figures={"箱": [f"チーム {no}"]}, lead=lead, room=(3, 0, 12))
    leads = ["左が発注元、右が開発側である。", "開発側の担当の組ごとに、名前と役割・部署を示す。", "保管の決まりの続き。", "費用が変わる変更は、会議で判断する。"]
    pgs = [page(i, t) for i, t in enumerate(leads, 1)]
    res = SP.judge(pgs, [])
    assert [n for n, _ in res["stock"]] == [2, 3] and res["empty"] == [] and res["put"] == []   # 文は消さない
    text = SP.listing("DOC-P01", {**res, "pages": pgs, "slides": 4})
    assert "書く枚 2 枚" in text and "| 2 | 体制図 |" in text
    done = SP.judge(pgs, [{"section": "体制図", "text": "チーム 2 が受け持つ。", "rows": SP.items(pgs[1])}])
    assert [n for n, _ in done["stock"]] == [3]
