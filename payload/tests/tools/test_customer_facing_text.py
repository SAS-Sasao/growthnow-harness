"""道具が客先向けの文書に出す固定の文に、作る側の覚え書き・消した番号の跡・途中で折れた日付が無い。"""
import pathlib
import re
import types
import zipfile

import customer_words as CW
import inquiries
import line_breaks as LB
import people
import pytest
import render
import render_forms
import render_slides as RS
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
CATALOG = yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))
MAKER = re.compile(r"原本|オーナー|指摘 ?\d|tools/|0\.\d+\.x|\.ya?ml")


# ---- 目録の様式の欄 ----
def _shown() -> list[tuple[str, str]]:
    out = []
    for d in CATALOG["documents"]:
        if d.get("audience") == "社内":
            continue
        out.append((d["id"], render_forms.human(d.get("template"))))
        out += [(d["id"], render_forms.human(p.get("lead"))) for p in d.get("parts") or [] if isinstance(p, dict)]
    return out


def test_目録の様式の欄に作る側の覚え書きが無い():
    rows = [(d["id"], render_forms.human(d.get("template"))) for d in CATALOG["documents"] if d.get("audience") != "社内"]
    assert rows and [(i, t) for i, t in rows if MAKER.search(t)] == []


def test_目録の客先に出る文に社内の語と壊れた文が無い():
    assert [(i, CW.find(t) + CW.broken(t)) for i, t in _shown() if CW.find(t) + CW.broken(t)] == []
    legend = yaml.safe_dump(CATALOG.get("legend"), allow_unicode=True, width=10000)
    assert CW.broken("\n".join(render_forms.human(x) for x in legend.splitlines())) == []


# ---- 内部の問合せの番号 ----
@pytest.mark.parametrize("text, want", [
    ("INQ-004・INQ-005・INQ-006", "INQ-004・INQ-006"),
    ("INQ-005・INQ-006", "INQ-006"),
    ("INQ-004・INQ-005", "INQ-004"),
    ("INQ-115〜119 を参照", "INQ-115・INQ-116・INQ-118・INQ-119 を参照"),
    ("保存しない（INQ-005・DC-199）。", "保存しない（DC-199）。"),
    ("保存しない（INQ-005）。", "保存しない。"),
    ("問合せ INQ-005〜006 の決め", "問合せ INQ-006 の決め"),
    ("問合せ INQ-005 の決め（DC-199）を写した", "開発側の確認事項の決め（DC-199）を写した"),
    ("扱いは INQ-005 で確かめる", "扱いは開発側の確認事項で確かめる"),
    ("INQ-005、INQ-117", "—"),
    ("INQ-005", "—"),
    ("MD-30, INQ-005, ENV-01", "MD-30, ENV-01"),
    ("INQ-0050 と INQ-050", "INQ-0050 と INQ-050"),
])
def test_内部の問合せの番号は前後の語ごと落とす(text, want):
    assert inquiries.hide_ids(text, {5, 117}) == want


def test_内部の問合せのリンクも前後ごと落とす():
    a, b = '<a class="ref" href="#id-INQ-005" title="x">No.5</a>', '<a class="ref" href="#id-INQ-006">No.6</a>'
    hide = lambda t: inquiries.hide_ids(t, {5})   # noqa: E731
    assert hide(f"<td>{a}・{b}</td>") == f"<td>{b}</td>" == hide(f"<td>{b}・{a}</td>")
    assert hide(f"<td>{a}</td>") == "<td>—</td>" and hide('<i title="INQ-005">x</i>') == '<i title="">x</i>'


def test_字を番号で書いた_Excel_の中の範囲も直す(tmp_path):
    """openpyxl は日本語を &#12316; の形で書くので、そのまま探すと範囲の頭だけが消える。"""
    import openpyxl
    p = tmp_path / "a.xlsx"
    wb = openpyxl.Workbook()
    wb.active["A1"] = "問合せ INQ-198〜206 の決め & 写し"
    wb.save(p)
    inquiries.hide_in_file(p, set(range(198, 207)) - {201})
    assert openpyxl.load_workbook(p).active["A1"].value == "問合せ INQ-201 の決め & 写し"
    assert zipfile.ZipFile(p).testzip() is None


# ---- 消した番号の跡 ----
@pytest.mark.parametrize("text, want", [
    ("中身は S3。DC-148。本番の値は未確認", "中身は S3。本番の値は未確認"),
    ("つなぐ（OpenID Connect。DC-147。製品は未確認）。", "つなぐ（OpenID Connect。製品は未確認）。"),
    ("前提: DC-009・DC-049 の保存の期間", "前提: 決定の保存の期間"),
    ("つなぐところは RQ-012・RQ-016・RQ-023 で扱う", "つなぐところは要望で扱う"),
    ("前提として入力の IN-001 に記録し、反映", "前提として入力の整理に記録し、反映"),
    ("受注、RQ-001、出荷", "受注、出荷"),
])
def test_参照だけの番号を消した跡を残さない(text, want):
    got = people.Names([{"id": "IN-001"}]).prose(text)
    assert got.replace(" ", "") == want.replace(" ", "") and CW.broken(got) == []


# ---- 日付と時刻 ----
@pytest.mark.parametrize("text, keep", [
    ("2027-12-25 09:00", ["2027-12-25", "09:00"]), ("2027-12-25", ["2027-12-25"]), ("2027-12-25 全件・2028-01-08 差分", ["2027-12-25", "2028-01-08"]),
    ("2027-12-25（案）", ["2027-12-25"]), ("本番は 2028-01-08 13:30 から", ["2028-01-08", "13:30"]), ("2028/01/08", ["2028/01/08"])])
@pytest.mark.parametrize("per", [10, 8, 6, 5.6])
def test_日付と時刻の途中で折らない(text, keep, per):
    lines = LB.wrap(text, per)
    assert "".join(lines) == text
    assert [k for k in keep if not any(k in ln for ln in lines)] == [], lines


def test_中身から幅を決める表は_日付が_1_行に入る幅を取る():
    long = "説明の長い文が入る列であり、ここに幅が寄る。" * 5
    cols = ["まとまり", "データ", "置き場", "件数", "行き先", "いつ移す", "入れ方", "注", "ID"]
    rows = [["受注の履歴", long, long, "5 年分", long, "2027-12-25 に全件、本番の日に差分", "追加", long, "MD-01"]]
    w = int(RS.W - 2 * RS.MARGIN)
    for pt in (12, 11, 10):
        ws = RS.col_ws(w, RS._auto_widths(cols, rows, w, pt), pt)
        assert any("2027-12-25" in ln for ln in RS._place_lines(rows[0][5], ws[5] - RS.Inches(0.14), pt))
        assert RS._per(ws[5] - RS.Inches(0.14), pt) >= RS.text_width_em("2027-12-25")   # PowerPoint が「-」の後で折らない


# ---- スライド ----
def _boom(*a, **k):
    raise AssertionError("0 件の表は枚を作らない")


def test_大日程の題と注は_未決が無いときと線を引かないときに何も書かない():
    ph = lambda tbd: {"id": "1", "s_tbd": tbd, "e_tbd": False}  # noqa: E731
    model = {"from": 2027 * 12, "to": 2027 * 12 + 11, "today": 2026 * 12, "from_wbs": False, "phases": [ph(False)]}
    assert "未決" not in RS.schedule_title(model) and RS.schedule_notes(model) == []
    assert "うち 1 の月が未決" in RS.schedule_title(dict(model, phases=[ph(True)]))


@pytest.mark.parametrize("name, fn", [("p01.yaml", "checklist_places"), ("r01.yaml", "guide_places")])
def test_付録の置き場所に作る側の覚え書きを出さない(name, fn):
    m = yaml.safe_load((ROOT / "templates/slides" / name).read_text(encoding="utf-8"))
    texts = [t for s in m["slides"] if s.get("type") in ("checklist_map", "guide_map") and (s["type"] == "guide_map") == (fn == "guide_places")
             for t in getattr(RS, fn)(m, s).values()]
    assert texts and [t for t in texts if re.search(r"足すか|専用の部|原本", t)] == []


def test_業務の全体の流れは_システムの構成の要素ごとに帯を分ける():
    ars = {"AR-01": {"label": "販売管理のシステム"}, "AR-24": {"label": "移行のジョブ"}}
    a, b, c = (RS.lane_of(x, {}, ars) for x in ("AR-24", "AR-01", "システム"))
    assert len({a["key"], b["key"], c["key"]}) == 3 and (a["role"], b["role"]) == ("移行のジョブ", "販売管理のシステム")
    assert {x["type"] for x in (a, b, c)} == {"新しいシステム"}


@pytest.mark.parametrize("place, want", [(None, False), ("ステアリング会議", True)])
def test_管理の流れの図は_場が決まっていないとき_未定を並べない(place, want):
    import diagrams
    flow = [{"step": "依頼", "who": "依頼する人", "what": "起こす"}, {"step": "判断", "who": "会議", "what": "決める", **({"place": place} if place else {})}]
    plan = {"management": {"issue_change": {"flow": flow}}}
    under = RS.mflow_layout(plan, "issue_change", RS.Inches(12), 12)["under"]
    assert any("場: " in u for u in under) is want
    svg = diagrams._fig_mgmt_flow("issue_change", {"plan": plan}, doc_id="DOC-P01")
    assert ("場: " in svg) is want


# ---- 配る css・js ----
def test_配る_css_と_js_にコメントを残さない():
    css, js = render.shipped(render.CSS), render.shipped(render.JS)
    assert "/*" not in css and not re.search(r"(?m)^\s*//", js)
    assert css.count("{") == re.sub(r"(?s)/\*.*?\*/", "", render.CSS).count("{") and "addEventListener" in js
    assert CW.comments_of(css) == [] and CW.comments_of(js) == []


def test_根拠が全部内部の問合せなら_空の根拠を残さず_横線にする(tmp_path):
    import refs
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs/inquiries.yaml").write_text("items:\n  - {id: INQ-002, answer_by: 内部}\n", encoding="utf-8")
    ref = refs.Refs(tmp_path, {"documents": []})
    assert ref.slide_text(["INQ-002"]) == ref.html(["INQ-002"]) == "—" and ref.slide_text([]) == ref.html([]) == ""


@pytest.mark.parametrize("text, want", [
    ("アカウントの移し方は DC-151。", "アカウントの移し方は決定の記録のとおり。"),
    ("SPF・DKIM は DC-151・DC-152。残りは後で決める", "SPF・DKIM は決定の記録のとおり。残りは後で決める"),
    ("保管のアカウントは DC-098", "保管のアカウントは決定の記録のとおり"),
    ("締め日は INQ-012 と DC-040 で決める", None),
])
def test_番号が文の述部なら_決定の記録のとおり_と書く(text, want):
    got = people.Names([]).prose(text)
    assert CW.broken(got) == [] and "DC-" not in got
    if want:
        assert got.replace(" ", "") == want.replace(" ", "")


def test_金額の途中で折らない_列は金額が_1_行に入る幅を取る():
    long = "説明の長い文が入る列であり、ここに幅が寄る。" * 5
    cols = ["項目", "式", "説明", "根拠", "金額"]
    rows = [["開発", long, long, long, "規模からの算出の合計は 100,389,000 円"]]
    w = int(RS.W - 2 * RS.MARGIN)
    for pt in (12, 10):
        ws = RS.col_ws(w, RS._auto_widths(cols, rows, w, pt), pt)
        assert RS._per(ws[4] - RS.Inches(0.14), pt) >= RS.text_width_em("100,389,000 円")
    assert any("100,389,000" in x for x in LB.wrap("合計は 100,389,000 円である", 8))


def test_表の升と使う人に_TBD_だけを出さず_未定と書く(tmp_path):
    prs = RS.Presentation()
    s = prs.slides.add_slide(prs.slide_layouts[6])
    gs = RS.table(s, 0, 0, RS.Inches(8), ["項目", "値"], [["担当", "TBD"], ["費用", "TBD（前提: 月 3 回）"]])
    assert [gs.table.cell(i, 1).text for i in (1, 2)] == ["未定", "TBD（前提: 月 3 回）"]   # 理由の付いた TBD は、用語の決まりのとおり残す
    p = tmp_path / "docs/fr.yaml"
    p.parent.mkdir()
    p.write_text("screens:\n  - {id: SC-01, name: 受注の登録, users: [TBD]}\n", encoding="utf-8")
    import screen_table
    m = screen_table.build(yaml.safe_load(p.read_text(encoding="utf-8")), [], [])
    assert m["screens"][0]["users"] == []   # 画面と使う人の表では ○ を付けず、注記と文の列で「未定」と書く（TBD は出さない）
    assert screen_table.who_text(m["screens"][0], m) == "未定"


@pytest.mark.parametrize("step, tail", [("営業事務が受注を登録する", "分岐 0"), ("営業事務が受注を登録する（TBD）", "分岐 0、うち 1 が未決")])
def test_業務フローの題に_0_の未決を書かない(tmp_path, monkeypatch, step, tail):
    (tmp_path / "b.yaml").write_text(yaml.safe_dump({"processes": [{"id": "BP-01", "name": "受注", "to_be": [step]}]}, allow_unicode=True), encoding="utf-8")
    titles = []
    monkeypatch.setattr(RS, "draw_flow", lambda deck, bp, shs, ars, title, *a: titles.append(title))
    RS.r_flow(types.SimpleNamespace(sub=lambda *a: None, appendix=[]), tmp_path, {"source": {"business": "b.yaml"}, "overview": False})
    assert titles[0].startswith("受注: 手順 1・") and titles[0].endswith(tail)


# ---- 担当がまだ無い業務の図の説明 ----
@pytest.mark.parametrize("flow, has_lane", [([], False), ([{"actor": "営業", "step": "受注を登録する"}], True)])
def test_業務の全体の流れの説明は_担当が無いとき行の文を書かない(flow, has_lane):
    import diagrams
    svg = diagrams.fig_process_map({"business-requirements": {"processes": [{"id": "BP-01", "name": "受注", "flow": flow}]}},
                                   doc_id="DOC-R01")
    assert "業務の全体の流れ" in svg and CW.broken(svg) == [] and "担当で、。" not in svg
    assert ("行は担当で、" in svg) == has_lane


# ---- 番号を消しても、文と箇条書きの区切りは残す ----
@pytest.mark.parametrize("text, want", [
    ("体制は DC-010、単価は DC-011", "体制は決定の記録のとおり、単価は決定の記録のとおり"),
    ("体制は DC-010・DC-012、単価は税抜き", "体制は決定の記録のとおり、単価は税抜き"),
    ("つなぎ方は INQ-166・多要素認証の方式は INQ-169 の回答で確定する", "つなぎ方は問合せ一覧のとおり・多要素認証の方式は問合せの回答で確定する"),
    ("保管は 7 年 DC-003、削除は年 1 回", "保管は 7 年、削除は年 1 回"),
    ("前提 DC-001\n・受注\n・出荷", "前提\n・受注\n・出荷"),
    ("前提\n・DC-001\n・受注", "前提\n・受注"),
    ("対象は DC-001・FN-007。", "対象は受注の登録。"),
    ("対象は DC-001・DC-002・FN-007。", "対象は受注の登録。"),
    ("受注、RQ-001、出荷", "受注、出荷"),
    ("DC-001・要望で扱う", "要望で扱う"),
    ("1. DC-001\n2. DC-002\n3. 受注", "1. 決定の記録のとおり\n2. 決定の記録のとおり\n3. 受注"),
    ("移し方は DC-151\n次の行", "移し方は決定の記録のとおり\n次の行"),
    ("出荷は当日中。DC-009、DC-010。翌日は不可", "出荷は当日中。翌日は不可"),
    ("在庫を持つのは RQ-003。", "在庫を持つのは要望の一覧のとおり。"),
    ("金額は 100,000 円（DC-005）。", "金額は 100,000 円。"),
    ("2027-12-25 DC-005 に決めた", "2027-12-25 決定に決めた"),
    ("最初の段と同じ（DC-001。済みは（注）を見る", "最初の段と同じ（済みは（注）を見る"),
])
def test_番号を消しても_2_つの文と箇条書きをつなげない(text, want):
    assert people.Names([{"id": "FN-007", "name": "受注の登録"}]).prose(text) == want


@pytest.mark.parametrize("text, want", [
    ("上限は 5、INQ-005 で決める", "上限は 5、開発側の確認事項で決める"),
    ("2027-12-25、INQ-005 の答えで決める", "2027-12-25、開発側の確認事項の答えで決める"),
    ("画面で確認・INQ-005 で決定", "画面で確認・開発側の確認事項で決定"),
    ("SC-05の画面、INQ-005 で決める", "SC-05の画面、開発側の確認事項で決める"),
    ("詳細は INQ-005・費用は未定", "詳細は開発側の確認事項・費用は未定"),
    ("期限は 2027-12-25・INQ-005", "期限は 2027-12-25"),
    ("SC-05・INQ-005 を直す", "SC-05 を直す"),
    ("NF-U-001、INQ-005 を直す", "NF-U-001 を直す"),
    ("費用は 100、INQ-005 で増減する", "費用は 100、開発側の確認事項で増減する"),
    ("詳細は INQ-005、費用は未定", "詳細は開発側の確認事項、費用は未定"),
    ("INQ-005〜INQ-006、受注", "INQ-006、受注"),
    ("INQ-005\n・受注", "開発側の確認事項\n・受注"),
])
def test_内部の問合せを落とすとき_前が番号でなければ並びとみなさない(text, want):
    assert inquiries.hide_ids(text, {5}) == want


@pytest.mark.parametrize("text", ["期限（2027-12-25）まで", "費用（1,600,000 円）を含む", "本番は「2028-01-08」、戻しは 13:30。", "合計は100,389,000円、税は別"])
@pytest.mark.parametrize("width", [7, 8, 9, 10])
def test_日付と金額の前後で折っても_行の頭に閉じ括弧や句読点を置かない(text, width):
    lines = LB.wrap(text, width)
    assert "".join(lines) == text
    assert not [x for x in lines if x.strip()[:1] in tuple("）」、。") or x.strip()[-1:] in tuple("（「")], lines


# ---- 客先の品番・契約番号と形が同じ番号 ----
@pytest.mark.parametrize("text", ["型番 C-100 を使う", "型番は C-100。", "契約（IN-250）を結ぶ", "棚は Q-12、IS-3 の順"])
def test_台帳に無い番号は客先の品番とみなして残す(text):
    assert people.Names([{"id": "FN-007", "name": "受注の登録"}]).prose(text) == text


def test_台帳にある番号は今までどおり言い換える(tmp_path):
    p = tmp_path / "docs/open.yaml"
    p.parent.mkdir()
    p.write_text("items:\n  - {id: Q-12}\n  - {id: C-100}\n", encoding="utf-8")
    n = people.load_names(tmp_path)
    assert n.prose("扱いは Q-12 で決める") == "扱いは未決の論点で決める" and n.prose("扱い（C-100）と型番 C-200") == "扱いと型番 C-200"


# ---- 状態の図 ----
def test_状態の図の説明は_終わりと担当の記載が無いとき文と括弧を書かない():
    import diagrams
    bp = {"id": "BP-01", "name": "受注", "states": {"order": ["受付", "保留"], "transitions": [
        {"from": "受付", "to": "保留", "trigger": "止める"}, {"from": "保留", "to": "受付", "trigger": "戻す", "by": "営業"}]}}
    svg = diagrams.fig_states({"business-requirements": {"processes": [bp]}}, doc_id="DOC-R01")
    assert "受付" in svg and "終わりの状態は" not in svg and "止める（）" not in svg and "戻す（営業）" in svg
    assert CW.broken(svg) == []
