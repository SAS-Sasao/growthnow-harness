"""スライドの上部の文（冒頭の文）が、枚ごとにその枚の中身を言うこと（tools/page_lead.py と対応表の lead_pages。後でやること 500）。

- 節の 1 枚目は対応表の文のまま。2 枚目からは、その枚の表・図の値から作る
- 文に入れた名前と数は、同じ枚の表か図にある
- 文を替えても、枚の数・表と図の位置・字の大きさは変わらない
"""
import re
from pathlib import Path

import pytest
import yaml

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

import page_lead as PL  # noqa: E402
import render_slides as rs  # noqa: E402

P01 = rs.SLIDES_DIR / "p01.yaml"
GOALS, SCOPE, SCHEDULE, ORG = "PJ の目標と達成基準", "範囲", "大日程", "体制図"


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


def _render(tmp: Path, root: Path, name: str, strip=False):
    """対応表 p01 から、枚ごとの文（lead_pages）を持つ節と章だけを取り出して作る。strip: 枚ごとの文を外す（直す前の形）。"""
    m = yaml.safe_load(P01.read_text(encoding="utf-8"))
    secs = [s for s in m["slides"] if s["type"] == "chapter" or s.get("lead_pages")]
    m["slides"] = [{k: v for k, v in s.items() if not (strip and k == "lead_pages")} for s in secs]
    m["checklists"] = []
    mp = tmp / f"{name}.yaml"
    mp.write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False), encoding="utf-8")
    res = rs.render(root, tmp / name, mp, rs.TEMPLATE, file_name="p.pptx")
    return Presentation(res["path"]), res


@pytest.fixture(scope="module")
def made(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("lead")
    root = _case(tmp / "case")
    after, res = _render(tmp, root, "after")
    before, _ = _render(tmp, root, "before", strip=True)
    return {"after": after, "before": before, "res": res}


def _flat(t: str) -> str:
    return re.sub(r"[\v\n]", "", t)


def _shape(s, name):
    return next((_flat(x.text_frame.text) for x in s.shapes if x.name == name), "")


def _pages(prs, section):
    return [s for s in prs.slides if _shape(s, "見出し").endswith(f" {section}")]


def _content(s) -> str:
    """枚の表と図と題の文字（冒頭の文・見出し・下の帯を除く）。括弧書きは外した形も足す。"""
    out = [s.shapes.title.text]
    for x in s.shapes:
        if x.has_table:
            out += [_flat(c.text) for r in x.table.rows for c in r.cells]
        elif x.has_text_frame and x.name not in ("冒頭の文", "見出し", "フッタ", "ページ", "詳細と注記"):
            out.append(_flat(x.text_frame.text))
    t = "｜".join(out)
    return t + "｜" + re.sub(r"（[^（）]*）", "", t)


def test_対象の_5_種類は_対応表に枚ごとの文を持つ():
    secs = {rs.sec_name(s) for s in yaml.safe_load(P01.read_text(encoding="utf-8"))["slides"] if s.get("lead_pages")}
    assert {GOALS, SCOPE, SCHEDULE, ORG} <= secs


@pytest.mark.parametrize("section", [GOALS, SCOPE, SCHEDULE, ORG])
def test_同じ文が_2_枚以上に出ない(made, section):
    pages = _pages(made["after"], section)
    leads = [_shape(s, "冒頭の文") for s in pages]
    assert len(pages) >= 2 and all(leads), leads   # 見本の量が足りず 1 枚になったら、この試験は何も見ていない
    assert len(set(leads)) == len(leads), leads
    assert PL.repeats(made["res"]["leads"]) == []


def test_直す前の形は_同じ文の枚を見つける(made):
    leads = [_shape(s, "冒頭の文") for s in _pages(made["before"], SCOPE)]
    assert len(set(leads)) == 1 and len(leads) > 1
    assert PL.repeats([(i, SCOPE, t) for i, t in enumerate(leads, 1)])


@pytest.mark.parametrize("section", [GOALS, SCOPE, SCHEDULE, ORG])
def test_節の_1_枚目は_前と同じ文である(made, section):
    assert _shape(_pages(made["after"], section)[0], "冒頭の文") == _shape(_pages(made["before"], section)[0], "冒頭の文")


def test_文を替えても_枚の数と置き場所と字の大きさは変わらない(made):
    a, b = list(made["after"].slides), list(made["before"].slides)
    assert len(a) == len(b)
    geo = lambda x: (x.name, x.left, x.top, x.width, x.height)  # noqa: E731
    pts = lambda x: {r.font.size for p in x.text_frame.paragraphs for r in p.runs} if x.has_text_frame else set()  # noqa: E731
    changed = 0
    for s, t in zip(a, b):
        assert [geo(x) for x in s.shapes] == [geo(x) for x in t.shapes]   # 図形の並びの順（読み上げの順）も同じ
        for x, y in zip(s.shapes, t.shapes):
            assert pts(x) == pts(y), (x.name, pts(x), pts(y))
            if x.name == "冒頭の文":
                changed += x.text_frame.text != y.text_frame.text
                inner = x.width - rs.Inches(0.08)
                assert rs.est_lines(_flat(x.text_frame.text), inner, 12) * rs.Pt(12 * 1.3) <= x.height, x.text_frame.text   # 枠からあふれない
    assert changed >= 6
    assert rs.check_pptx(made["res"]["path"], toc=False) == []


def test_文に入れた名前と数は_同じ枚の表か図にある(made):
    n = 0
    for section in (GOALS, SCOPE, SCHEDULE, ORG):
        for s in _pages(made["after"], section)[1:]:
            lead, body = _shape(s, "冒頭の文"), _content(s)
            for name in re.findall(r"「([^」]+)」", lead):
                assert name in body, (name, lead)
                n += 1
            rows = [len(x.table.rows) - 1 for x in s.shapes if x.has_table] + [sum(x.name.startswith("体制:") for x in s.shapes)]
            for num in re.findall(r"\d+", lead):   # 数は、枚の文字にあるか、行・箱の数（区分ごとの数を含む）
                counts = {str(k) for r in rows for k in range(1, r + 1)}
                assert num in re.findall(r"\d+", body) or num in counts, (num, lead)
                n += 1
    assert n > 10


def test_範囲の対象の枚と対象外の枚は_行の数と名前が合う(made):
    seen = set()
    for s in _pages(made["after"], SCOPE)[1:]:
        lead = _shape(s, "冒頭の文")
        rows = [[_flat(c.text) for c in r.cells] for r in next(x for x in s.shapes if x.has_table).table.rows][1:]
        for tag in ("対象", "対象外"):
            k = sum(r[0] == tag for r in rows)
            m = re.search(rf"(?:^|。)この頁の{tag}は、[^。]*の (\d+) 項目である", lead)   # 題の全体の数と取り違えないよう「この頁の」と言う
            assert (int(m[1]) if m else 0) == k, (tag, k, lead)
            seen.add(tag) if k else None
        k = sum(r[0] == "対象外" and "RFP §" in r[2] for r in rows)
        assert ("RFP の節を挙げた" in lead) == bool(k), lead
    assert seen == {"対象", "対象外"}


def test_日程の枚は_その枚のフェーズと月を言い_無い記号を説明しない(made):
    pages = _pages(made["after"], SCHEDULE)
    chart = [s for s in pages[1:] if s.shapes.title.text.startswith("大日程")]
    lists = [s for s in pages[1:] if "里程標の一覧" in s.shapes.title.text]
    assert chart and lists
    last = _shape(chart[-1], "冒頭の文")
    assert "「運用保守」" in last or "運用保守" in last
    assert re.search(r"2028 年 3 月まで", last)
    for s in lists:
        t = _shape(s, "冒頭の文")
        assert "◆" not in t and "帯" not in t and "日付" in t, t


def test_体制の組の枚は_名前の無い組を_名前を示すと言わない(made):
    pages = [s for s in _pages(made["after"], ORG) if "担当の組と名前" in s.shapes.title.text]
    assert pages
    for s in pages:
        t = _shape(s, "冒頭の文")
        assert "人数" in t and "名前と" not in t, t


def test_客先が読む文に_枚という数え方を使わない(made):
    for s in made["after"].slides:
        assert "枚" not in _shape(s, "冒頭の文"), _shape(s, "冒頭の文")


def test_体制の箱の中身は_名前の有無で言い分ける():
    import kickoff
    people = {"SH-1": {"id": "SH-1", "name": "佐藤 一郎"}, "SH-2": {"id": "SH-2", "role": "営業", "count": 5}, "SH-3": {"id": "SH-3", "role": "経理"}}
    plan = {"team": [{"role": "甲", "who": "SH-1"}, {"role": "乙", "who": ["SH-2"]}, {"role": "丙", "who": ["SH-1", "SH-2"]}, {"role": "丁", "who": "SH-3"}]}
    got = PL.org_boxes(kickoff, plan, people)
    assert got == {"team0": ["甲", "名前と、役割・部署"], "team1": ["乙", "部署・役割と人数"], "team2": ["丙", ""], "team3": ["丁", ""]}


# ---------------------------------------------------------------- 文を作る部品
T = [(["区分", "項目", "理由"], [["対象", "受注（画面から登録する。電話も含む。ほかにも長い説明が続く）と出荷", "—"], ["対象外", "仕入", "RFP §2 で対象外"], ["対象外", "会計", "別の案件"]])]


def _say(sentences, tables=T, fits=lambda t: True):
    return PL.compose(sentences, tables, fits)


def test_差し込む値が枚に無い文は出さない():
    assert _say([{"text": "{names:項目}を示す。"}, {"text": "{n:区分=無い}件ある。"}, {"text": "{names:無い欄}である。"}]) == "受注と出荷・仕入・会計を示す。"
    assert _say([{"needs": ["無い欄"], "text": "◆は印である。"}]) == ""


def test_行を絞り_数と割合を出す():
    out = {"where": {"区分": "^対象外$"}}
    assert _say([{**out, "text": "対象外の {n} 項目は{names:項目}である。"}, {**out, "text": "{of:項目|理由=RFP}、RFP を挙げた。"}]) == \
        "対象外の 2 項目は仕入・会計である。このうち 1 項目は、RFP を挙げた。"
    assert _say([{"where": {"項目": "仕入"}, "text": "{of:項目|理由=RFP}、RFP を挙げた。"}]) == "この 1 項目は、RFP を挙げた。"
    assert _say([{"text": "{of:項目|区分=対象}、枠の中にある。"}]) == "3 項目とも、枠の中にある。"


def test_名前に中黒があれば_かぎ括弧で区切る():
    t = [(["名前"], [["調達・設定"], ["案内"]])]
    assert _say([{"text": "{names:名前}を示す。"}], t) == "「調達・設定」「案内」を示す。"


def test_長い名前は_かぎ括弧で区切り_英数の値の前後は空ける():
    t = [(["名前", "日"], [["社内の利用者への操作の説明", "2027-10"], ["案内", "2028-03"]])]
    assert _say([{"text": "{names:名前}を示す。"}], t) == "「社内の利用者への操作の説明」「案内」を示す。"
    assert _say([{"text": "期間は{min:日}から{max:日}までである。"}], t) == "期間は 2027-10 から 2028-03 までである。"


def test_短くした名前が重なるときは_元の名前を使う():
    t = [(["名前"], [["業務の分科会（受注とマスタと単価と与信の限度）"], ["業務の分科会（出荷と在庫と回収と使用期限の制御）"]])]
    assert "受注とマスタ" in _say([{"text": "{names:名前}を示す。"}], t)


def test_入らないときは_後回しの文を外し_それでも入らなければ名前を減らす():
    s = [{"text": "{names:項目}を示す。"}, {"text": "{n} 行ある。", "omit": 1}]
    assert _say(s, fits=lambda t: len(t) <= 16) == "受注と出荷・仕入・会計を示す。"
    assert _say(s, fits=lambda t: len(t) <= 12) == "受注と出荷などを示す。"


def test_続きの行は数えず_初めと終わりの分からない行があれば期間を言わない():
    t = [(["区分", "項目"], [["対象（続き）", "前の枚の残り"], ["対象", "受注"]])]
    assert _say([{"text": "{n} 項目は{names:項目}である。"}], t) == "1 項目は受注である。"
    p = [(["フェーズ", "始まり"], [["設計", "2027 年 10 月"], ["実装", ""]])]
    assert _say([{"text": ["{min:始まり}に始まる。", "{span:フェーズ}を示す。"]}], p) == "設計から実装までを示す。"
    p[0][1][1][1] = "2027 年 9 月"
    assert _say([{"text": "{min:始まり}に始まる。"}], p) == "2027 年 9 月に始まる。"


def test_対応表の書き方の誤りと_中身の無い言い回しを止める():
    for m in rs.mappings().values():
        for sec in yaml.safe_load(m.read_text(encoding="utf-8"))["slides"]:
            assert PL.problems(sec.get("lead_pages") or []) == [], (m.name, rs.sec_name(sec))
    assert PL.problems([{"text": "前の頁の続きである。"}])
    assert PL.problems([{"text": "続きを{names:項目}で示す。"}])
    assert PL.problems([{"text": "この枚の表を示す。"}])   # 差し込みが 1 つも無い文は、どの枚でも同じになる
    assert PL.problems([{"text": "{nemes:項目}を示す。"}])
    assert PL.problems([{"txt": "{names:項目}を示す。"}])
