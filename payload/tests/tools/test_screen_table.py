"""システム要件定義書のスライドの「画面と使う人」の表と、機能要件と画面の対応の表（tools/screen_table.py）。

画面数の表・使う人 → 画面 → 機能の図・画面の一覧（試しの案件で 35 枚）を、行が画面・列が使う人の表に替える。
ここで守るのは、原本の画面・人・機能要件の番号が 1 つも落ちないことと、大きさが違っても同じ読み方ができること。
"""
import re
from pathlib import Path

import pytest
import yaml

pptx = pytest.importorskip("pptx")
from pptx import Presentation  # noqa: E402

import diagrams as dg  # noqa: E402
import inquiries as INQ  # noqa: E402
import render_slides as rs  # noqa: E402
import screen_table  # noqa: E402
import spec_check  # noqa: E402
import subsystems as SS  # noqa: E402

R = "docs/01-requirements"
FR = f"{R}/03-system/functional-requirements.yaml"
TITLE = "画面と使う人"
FNT = "機能要件 "


def _w(root: Path, rel: str, data) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


STAKEHOLDERS = [
    {"id": "SH-01", "role": "営業", "dept": "営業本部", "side": "発注元"},
    {"id": "SH-02", "role": "営業事務", "dept": "業務課", "side": "発注元"},
    {"id": "SH-03", "role": "物流センターの事務", "abbr": "物流の事務", "dept": "物流部", "side": "発注元"},
    {"id": "SH-04", "role": "経理", "dept": "経理", "side": "発注元"},
    {"id": "SH-19", "role": "経理の課長（与信の承認）", "abbr": "経理課長", "dept": "経理", "side": "発注元"},
    {"id": "SH-22", "role": "経理（郵送の封入・発送）", "abbr": "経理発送", "dept": "経理", "side": "発注元"},
    {"id": "SH-08", "role": "医療機関の注文の担当者", "org": "医療機関", "dept": "病院", "side": "発注元の取引先"},
    {"id": "SH-09", "role": "医療機関の消費の担当者", "dept": "医療機関（病院）", "side": "発注元の取引先"},
]
INTERNAL = ["SH-01", "SH-02", "SH-03", "SH-04", "SH-19", "SH-22"]
EXTERNAL = ["SH-08", "SH-09"]
HEAD_NAME = {"SH-01": "営業", "SH-02": "営業事務", "SH-03": "物流の事務", "SH-04": "経理", "SH-19": "経理課長", "SH-22": "経理発送",
             "SH-08": "医療機関の注文の担当者", "SH-09": "医療機関の消費の担当者"}
PROCESSES = [{"id": "BP-01", "name": "受注"}, {"id": "BP-07", "name": "マスタ管理"}, {"id": "BP-09", "name": "全体（受注から請求まで）"}]


def _fn(i, name, kind="機能", **more):
    return {"id": i, "name": name, "kind": kind, **more}


ITEMS = [
    _fn("FN-001", "受注登録（営業事務）"), _fn("FN-002", "単価適用"), _fn("FN-003", "受注確定"), _fn("FN-004", "商品マスタ管理"),
    _fn("FN-005", "ログイン・アクセス制御"), _fn("FN-006", "EDI 注文受信", "外部IF"), _fn("FN-007", "出荷実績データ", "データ"),
    _fn("FN-008", "請求書", "帳票"), _fn("FN-009", "出荷指示作成", no_screen="バッチで作る"), _fn("FN-010", "受注の画面", "画面", status="削除"),
    _fn("FN-012", "移行データ取込"),
]
NO_SCREEN = {"FN-006": "外部 IF", "FN-007": "データ", "FN-008": "帳票", "FN-009": "バッチで作る", "FN-012": "未記入"}


def _sc(i, name, users, type_="登録・更新", fns=(), bp="BP-01", device=("PC",), **more):
    return {"id": i, "name": name, "users": list(users), "type": type_, "device": list(device), "functions": list(fns), "bp": [bp], "status": "想定", **more}


ALL3 = ("PC", "スマートフォン", "タブレット")
SCREENS = [
    _sc("SC-01", "受注登録", ["SH-02"], fns=["FN-001", "FN-002"], summary="電話の注文を登録", purpose="営業事務が電話の注文を登録する"),
    _sc("SC-02", "Web 注文", ["SH-08"], fns=["FN-002"], device=("PC", "スマートフォン"),
        purpose="医療機関の担当者が Web から注文を出す（スマートフォンでも使う）。緊急の受注もある"),
    _sc("SC-03", "受注検索", ["SH-01", "SH-02", "SH-03"], "検索と一覧", ["FN-003"], purpose="受注を探して一覧で見る"),
    _sc("SC-04", "商品マスタ", ["SH-04"], fns=["FN-004"], bp="BP-07", group="マスタ"),
    _sc("SC-05", "引き上げ登録", ["TBD"]),
    _sc("SC-06", "保留受注承認", ["SH-19"], "承認", ["FN-003"]),
    _sc("SC-07", "請求書の発送", ["SH-22"], "帳票の出力", ["FN-003"], bp="BP-09"),
    _sc("SC-08", "消費報告", ["SH-09"], fns=["FN-003"], device=("タブレット",)),
    _sc("SC-11", "ログイン", INTERNAL + EXTERNAL, "ログイン・認証", ["FN-005"], bp="BP-09", device=ALL3),
    _sc("SC-14", "社内メニュー", INTERNAL, "メニュー", ["FN-005"], bp="BP-09"),
    _sc("SC-15", "医療機関メニュー", EXTERNAL, "メニュー", ["FN-005"], bp="BP-09", device=ALL3),
    _sc("SC-99", "消した画面", ["SH-02"], fns=["FN-001"], status="削除"),
]
COMMON_IDS = ["SC-11", "SC-14", "SC-15"]


def make(tmp_path, screens=SCREENS, items=ITEMS, people=STAKEHOLDERS) -> Path:
    root = tmp_path / "case"
    _w(root, "project.yaml", {"project": {"name": "テストの案件"}})
    _w(root, f"{R}/02-business/stakeholders.yaml", {"items": people})
    _w(root, f"{R}/02-business/business-requirements.yaml", {"processes": PROCESSES})
    _w(root, FR, {"items": items, "screens": screens})
    return root


def deck(tmp_path, **kw):
    """R02 の対応表から、章の扉と画面の節だけを残して作る。"""
    root = make(tmp_path, **kw)
    m = yaml.safe_load((rs.SLIDES_DIR / "r02.yaml").read_text(encoding="utf-8"))
    sec = next(s for s in m["slides"] if s["type"] == "screens")
    m.pop("checklists", None)
    m["slides"] = [{"type": "chapter", "title": "機能要件"}, sec]
    mp = tmp_path / "solo" / "r02.yaml"
    mp.parent.mkdir(exist_ok=True)
    mp.write_text(yaml.safe_dump(m, allow_unicode=True, sort_keys=False), encoding="utf-8")
    res = rs.render(root, tmp_path / "out", mp, rs.build_template(tmp_path / "t.pptx"))
    return res["path"]


def flat(t):
    return re.sub(r"[\v\n]", "", t)


def pages(path, prefix):
    """題が prefix で始まる枚。[(題, [表の図形], 枚)]"""
    out = []
    for s in Presentation(str(path)).slides:
        t = s.shapes.title.text if s.shapes.title is not None else ""
        if t.startswith(prefix):
            out.append((flat(t), sorted((sh for sh in s.shapes if sh.has_table), key=lambda x: x.top), s))
    return out


def grid(shape):
    return [[c.text for c in row.cells] for row in shape.table.rows]


def screen_table_rows(path):
    """画面の表の行を、見出しの名前で引ける形に。{画面の ID: {見出し: 升の文字}}（同じ ID が 2 回出たら失敗）。"""
    out = {}
    for _, tables, _ in pages(path, TITLE):
        for tb in tables:
            g = grid(tb)
            head = [flat(h) for h in g[0]]
            for row in g[1:]:
                rec = dict(zip(head, row))
                sid = rec["ID"]
                assert sid not in out, f"{sid} が 2 回出ている"
                out[sid] = rec
    return out


def users_of(rec, screen):
    """その行が示す使う人の ID。○ の列か、使う人の文。"""
    if "使う人" in rec:
        t = flat(rec["使う人"])
        if t == "全員":
            return set(INTERNAL + EXTERNAL)
        if t == "社内の全員":
            return set(INTERNAL)
        if t == "医療機関の全員":
            return set(EXTERNAL)
        return {u for u, n in HEAD_NAME.items() if n in t.split("、")}
    return {u for u, n in HEAD_NAME.items() if rec.get(n) == "○"}


def fn_ids(text):
    return re.findall(r"FN-\d+", flat(text))


def map_rows(path):
    """対応の表。{機能要件の ID: (名前, 画面の升, 灰色か)}"""
    out = {}
    for _, tables, _ in pages(path, FNT):
        for tb in tables:
            g = grid(tb)
            assert [flat(h) for h in g[0]] == ["ID", "機能要件", "画面の ID"]
            for i, row in enumerate(g[1:], 1):
                c = tb.table.cell(i, 0)
                grey = c.fill.fore_color.rgb != rs.PAPER
                assert row[0] not in out
                out[row[0]] = (flat(row[1]), flat(row[2]), grey)
    return out


def assert_fits(path):
    for s in Presentation(str(path)).slides:
        tables = sorted((sh for sh in s.shapes if sh.has_table), key=lambda x: x.top)
        for k, tb in enumerate(tables):
            bottom = tb.top + sum(r.height for r in tb.table.rows)
            assert bottom <= rs.TABLE_ROOM, f"{s.shapes.title.text}: 表が下の帯に掛かる"
            below = [x for x in tables[k + 1:] if x.left < tb.left + tb.width and tb.left < x.left + x.width]
            assert all(x.top >= bottom for x in below), f"{s.shapes.title.text}: 表が重なる"
    assert [x for x in rs.check_pptx(path, toc=False) if x.get("fatal") or "字" in x["kind"] or "重なる" in x["kind"] or "はみ出す" in x["kind"]] == []   # render.py が止める崩れ


# ---------------------------------------------------------------- 形


def test_画面の節は_画面と使う人の表と対応の表になり_図と画面の一覧を出さない(tmp_path):
    path = deck(tmp_path)
    titles = [flat(s.shapes.title.text) for s in Presentation(str(path)).slides if s.shapes.title is not None]
    assert not [t for t in titles if "使う人 → 画面" in t or t.startswith("画面の一覧") or t.startswith("画面（想定）:")]
    scr, fnm = pages(path, TITLE), pages(path, FNT)
    assert scr and fnm
    n = len(scr) + len(fnm)
    assert [t[t.rindex("（"):] for t, _, _ in scr + fnm] == [f"（{k}/{n}）" for k in range(1, n + 1)]
    assert_fits(path)


def test_番号は原本から_1_つも落ちない(tmp_path):
    path = deck(tmp_path)
    live = [s for s in SCREENS if s.get("status") != "削除"]
    rows = screen_table_rows(path)
    assert sorted(rows) == sorted(s["id"] for s in live) and len(rows) == 11          # 画面: 消した行を除いて全部が 1 回
    got_pairs = {(sid, f) for sid, rec in rows.items() for f in fn_ids(rec["機能要件"])}
    want_pairs = {(s["id"], f) for s in live for f in s["functions"]}
    assert got_pairs == want_pairs and len(want_pairs) == 11                          # 画面と機能要件の組
    got_users = {(sid, u) for sid, rec in rows.items() for u in users_of(rec, sid)}
    want_users = {(s["id"], u) for s in live for u in s["users"] if u != "TBD"}
    assert got_users == want_users                                                    # 画面と使う人の組
    m = map_rows(path)
    assert sorted(m) == sorted(x["id"] for x in ITEMS if x.get("status") != "削除") and len(m) == 10
    title = pages(path, FNT)[0][0]
    assert title.startswith("機能要件 10 件と画面の対応: 5 件が画面に載る")


def test_社内は業務ごと_社外と共通は別の表(tmp_path):
    path = deck(tmp_path)
    scr = pages(path, TITLE)
    heads = [[flat(h) for h in grid(tb)[0]] for _, tables, _ in scr for tb in tables]
    internal = heads[0]
    assert internal[:4] == ["業務", "画面", "できること", "機能要件"] and internal[-1] == "ID" and "端末" not in internal
    assert internal[4:-1] == [HEAD_NAME[u] for u in INTERNAL]
    external = next(h for h in heads if h[0] == "医療機関")
    assert external == ["医療機関", "画面", "できること", "機能要件", HEAD_NAME["SH-08"], HEAD_NAME["SH-09"], "端末", "ID"]
    common = next(h for h in heads if h[0] == "共通")
    assert common == ["共通", "画面", "できること", "機能要件", "使う人", "端末", "ID"]
    rows = screen_table_rows(path)
    assert [rows[i]["使う人"] for i in COMMON_IDS] == ["全員", "社内の全員", "医療機関の全員"]
    assert flat(rows["SC-11"]["端末"]) == "PC・スマホ・タブレット" and flat(rows["SC-08"]["端末"]) == "タブレット"
    assert flat(rows["SC-01"]["業務"]) == "受注" and flat(rows["SC-04"]["業務"]) == "マスタ"   # 欄が無ければ業務の名前、あれば group
    assert flat(rows["SC-03"]["業務"]) == ""                                          # 同じ業務の 2 行目からは書かない
    assert flat(rows["SC-02"]["医療機関"]) == "受注"
    title = scr[0][0]
    assert title.startswith("画面と使う人: 社内の受注・マスタ・全体 6 画面")          # 社外 2・共通 3 は別の表
    assert any(t.startswith("画面と使う人: 医療機関向け 2 画面と共通 3 画面") for t, _, _ in scr)
    note = " ".join(flat(sh.text_frame.text) for _, _, s in scr for sh in s.shapes if sh.name == "詳細と注記")
    assert "社内の画面は PC で使う" in note and "使う人が未定" in note and "画面一覧（DOC-D13）" in note


def test_できることは_summary_が無ければ目的の最初の文から_どちらも無ければ機能の名前(tmp_path):
    rows = screen_table_rows(deck(tmp_path))
    assert flat(rows["SC-01"]["できること"]) == "電話の注文を登録"
    assert flat(rows["SC-02"]["できること"]) == "医療機関の担当者が Web から注文を出す"   # 最初の文。括弧書きは外す
    assert flat(rows["SC-04"]["できること"]) == "商品マスタ管理"
    assert rows["SC-05"]["できること"] == "—"


def test_できることは_1_文なら句点を付けず_2_文以上は文の間の句点を残す(tmp_path):
    words = {"SC-01": "医療機関ごとの受注の状態を一覧で見る", "SC-02": "Web で注文を出して内容を確かめる。",
             "SC-03": "電話の注文を受ける。内容は後で直せる", "SC-04": "商品を登録", "SC-11": "利用者の名前と合言葉でログインする"}
    rows = screen_table_rows(deck(tmp_path, screens=[{**s, "summary": words[s["id"]]} if s["id"] in words else s for s in SCREENS]))
    assert flat(rows["SC-01"]["できること"]) == "医療機関ごとの受注の状態を一覧で見る"
    assert flat(rows["SC-02"]["できること"]) == "Web で注文を出して内容を確かめる"
    assert flat(rows["SC-03"]["できること"]) == "電話の注文を受ける。内容は後で直せる。"   # 2 文以上はスライド全体の決まりのまま
    assert flat(rows["SC-04"]["できること"]) == "商品を登録"
    assert flat(rows["SC-11"]["できること"]) == "利用者の名前と合言葉でログインする"       # 共通の表も同じ


NARROW_PEOPLE = [{"id": f"SH-{k:02d}", "role": r, "side": "発注元"} for k, r in enumerate(
    ["営業", "営業事務", "物流の事務", "経理", "経理の課長", "経理の発送", "品証の薬事", "情シス", "本社の商品部", "預託の営業"], 1)
] + [{"id": f"SH-{k}", "role": r, "org": "医療機関", "side": "発注元の取引先"} for k, r in zip((11, 12, 13), ("注文の担当者", "消費の担当者", "請求の担当者"))]


def head_gaps(tb):
    """使う人の見出しの隣どうしの空き（EMU）。見出しは中央寄せなので、列の幅から一番長い行を引いた余りの半分ずつ。"""
    head = [flat(h) for h in grid(tb)[0]]
    names = {p["role"] for p in NARROW_PEOPLE}
    cols = [j for j, h in enumerate(head) if h in names]
    out = []
    for a, b in zip(cols, cols[1:]):
        if b != a + 1:
            continue
        room = []
        for j in (a, b):
            c = tb.table.cell(0, j)
            pt = c.text_frame.paragraphs[0].runs[0].font.size.pt
            wide = max(rs.text_width_em(x) for x in re.split(r"[\v\n]", c.text)) * pt * 12700
            room.append((tb.table.columns[j].width - wide) / 2)
        out.append((head[a], head[b], sum(room), pt * 12700 / 2))
    return out


def test_使う人の見出しは_隣との間に字の半分以上の空きが取れる(tmp_path):
    inside = [p["id"] for p in NARROW_PEOPLE[:10]]
    scs = [_sc("SC-01", "受注登録", inside[:3], fns=["FN-001"]), _sc("SC-02", "請求", inside[3:], fns=["FN-001"]),
           _sc("SC-03", "Web 注文", ["SH-11", "SH-12", "SH-13"], fns=["FN-002"])]
    path = deck(tmp_path, screens=scs, people=NARROW_PEOPLE)
    tables = [tb for _, ts, _ in pages(path, TITLE) for tb in ts]
    gaps = [g for tb in tables for g in head_gaps(tb)]
    assert len(gaps) == 9 + 2                                                  # 社内 10 人と社外 3 人の隣どうし
    assert [(a, b, gap / 12700) for a, b, gap, need in gaps if gap < need] == []
    sw = Presentation(str(path)).slide_width
    assert all(tb.left + sum(c.width for c in tb.table.columns) <= sw - rs.MARGIN + 100 for tb in tables)   # 広げた分は他の列から分ける
    assert_fits(path)


def test_端末の列があっても_使う人の見出しは_2_行までで_端末の列は中身の幅にする(tmp_path):
    inside = [p["id"] for p in NARROW_PEOPLE[:10]]
    scs = [_sc("SC-01", "受注登録", inside[:3], fns=["FN-001"]), _sc("SC-02", "請求", inside[3:], fns=["FN-001"], device=("TBD",))]
    tb = pages(deck(tmp_path, screens=scs, people=NARROW_PEOPLE), TITLE)[0][1][0]
    head = [flat(h) for h in grid(tb)[0]]
    assert head[-2:] == ["端末", "ID"]
    assert max(len(re.split(r"[\v\n]", h)) for h in grid(tb)[0]) <= 2
    assert tb.table.columns[len(head) - 2].width <= rs.Pt(48)      # 「PC」「未定」だけなら狭い列
    assert all(gap >= need for _, _, gap, need in head_gaps(tb))


def test_社内の画面に端末が複数あれば端末の列を出す(tmp_path):
    scs = [dict(SCREENS[0]), _sc("SC-21", "在庫照会", ["SH-03"], "照会", device=("PC", "タブレット"))]
    path = deck(tmp_path, screens=scs)
    head = [flat(h) for h in grid(pages(path, TITLE)[0][1][0])[0]]
    assert head[-2:] == ["端末", "ID"]
    assert flat(screen_table_rows(path)["SC-21"]["端末"]) == "PC・タブレット"


# ---------------------------------------------------------------- 画面を持たない機能要件


def test_画面を持たない機能要件は灰色で_画面の代わりの種類を出す(tmp_path):
    m = map_rows(deck(tmp_path))
    assert {k: v[1] for k, v in m.items() if v[2]} == NO_SCREEN
    notes = " ".join(band_notes(tmp_path / "out", FNT))
    assert "画面との対応が未記入: 1 件" in notes
    assert m["FN-001"] == ("受注登録", "SC-01", False)
    assert m["FN-002"][1] == "SC-01 ほか 1" and m["FN-005"][1] == "SC-11 ほか 2"


def test_画面に機能が結ばれていない(tmp_path):
    scs = [{**s, "functions": []} for s in SCREENS]
    path = deck(tmp_path, screens=scs)
    assert {rec["機能要件"] for rec in screen_table_rows(path).values()} == {"—"}
    m = map_rows(path)
    assert len(m) == 10 and all(v[2] for v in m.values())
    assert "0 件が画面に載る" in pages(path, FNT)[0][0]
    assert_fits(path)


def test_画面の無い案件は_原本に無いことを_1_枚で言う(tmp_path):
    path = deck(tmp_path, screens=[])
    assert not pages(path, TITLE) and not pages(path, FNT)
    assert any("原本がまだ無い" in s.shapes.title.text for s in Presentation(str(path)).slides if s.shapes.title is not None)


def test_社外の画面が無ければ社外の表を出さない(tmp_path):
    scs = [s for s in SCREENS if s["id"] in ("SC-01", "SC-03", "SC-14")]
    path = deck(tmp_path, screens=scs)
    heads = [flat(grid(tb)[0][0]) for _, tables, _ in pages(path, TITLE) for tb in tables]
    assert heads == ["業務", "共通"]
    assert any(t.startswith("画面と使う人: 共通の 1 画面") for t, _, _ in pages(path, TITLE))


# ---------------------------------------------------------------- 大きい案件


def big():
    screens, items = [], []
    for k in range(1, 61):
        fns = [f"FN-{k:03d}"] + ([f"FN-{k + 60:03d}", f"FN-{k + 120:03d}", f"FN-{k + 180:03d}", f"FN-{k + 240:03d}"] if k % 7 == 0 else [])
        items += [_fn(f, f"機能の {f[3:]} の登録") for f in fns]
        screens.append(_sc(f"SC-{k:03d}", f"画面の {k}", [INTERNAL[k % 6]], fns=fns, bp=PROCESSES[k // 30]["id"],
                           purpose=f"{k} 番目の対象を登録する"))
    return screens, sorted(items, key=lambda x: x["id"])


def test_1_枚に入らない案件は続きの枚に分け_見出しと列の並びは同じで_何も落ちない(tmp_path):
    screens, items = big()
    path = deck(tmp_path, screens=screens, items=items)
    scr, fnm = pages(path, TITLE), pages(path, FNT)
    assert len(scr) >= 4 and len(fnm) >= 2
    heads = [grid(tb)[0] for _, tables, _ in scr for tb in tables]
    widths = [[c.width for c in tb.table.columns] for _, tables, _ in scr for tb in tables]
    assert all(h == heads[0] for h in heads) and all(w == widths[0] for w in widths)
    assert all(flat(grid(tables[0])[1][0]) for _, tables, _ in scr)          # 続きの枚の 1 行目にも業務を書く
    rows = screen_table_rows(path)
    assert len(rows) == 60
    assert {(i, f) for i, r in rows.items() for f in fn_ids(r["機能要件"])} == {(s["id"], f) for s in screens for f in s["functions"]}
    assert sorted(map_rows(path)) == sorted(x["id"] for x in items)
    assert_fits(path)


def test_長い番号の並びは番号の途中で折れない(tmp_path):
    items = [_fn(f"FN-SALES-{k:03d}", f"受注の機能 {k}") for k in range(1, 13)]
    scs = [_sc("SC-SALES-01", "受注登録", ["SH-02"], fns=[x["id"] for x in items])]
    path = deck(tmp_path, screens=scs, items=items)
    tb = pages(path, TITLE)[0][1][0]
    head = [flat(c) for c in grid(tb)[0]]
    j = head.index("機能要件")
    cell = tb.table.cell(1, j)
    lines = [x for x in re.split(r"[\v\n]", cell.text) if x]
    assert len(lines) > 1 and all(re.fullmatch(r"(FN-SALES-\d{3}、)*FN-SALES-\d{3}、?", x) for x in lines)
    room = (tb.table.columns[j].width - cell.margin_left - cell.margin_right) / 12700
    pt = cell.text_frame.paragraphs[0].runs[0].font.size.pt
    assert all(rs.text_width_em(x) * pt <= room for x in lines)
    for _, tables, _ in pages(path, FNT):
        for t in tables:
            for i in range(1, len(t.table.rows)):
                c = t.table.cell(i, 0)
                assert not re.search(r"[\v\n]", c.text)
                room = (t.table.columns[0].width - c.margin_left - c.margin_right) / 12700
                assert rs.text_width_em(c.text) * c.text_frame.paragraphs[0].runs[0].font.size.pt <= room
    assert_fits(path)


def test_使う人が多い案件は使う人を文の列にし_全員の名前を出す(tmp_path):
    people = [{"id": f"SH-{k:02d}", "role": f"担当{k:02d}", "side": "発注元"} for k in range(1, 25)]
    scs = [_sc(f"SC-{k:02d}", f"画面{k:02d}", [f"SH-{k:02d}", f"SH-{k + 1:02d}"], fns=["FN-001"]) for k in range(1, 24)]
    path = deck(tmp_path, screens=scs, people=people)
    rows = screen_table_rows(path)
    assert len(rows) == 23
    for k in range(1, 24):
        assert flat(rows[f"SC-{k:02d}"]["使う人"]).split("、") == [f"担当{k:02d}", f"担当{k + 1:02d}"]
    assert_fits(path)


def test_使う人が_12_人なら_列のまま全員が並ぶ(tmp_path):
    people = [{"id": f"SH-{k:02d}", "role": f"担当{k:02d}", "side": "発注元"} for k in range(1, 13)]
    scs = [_sc(f"SC-{k:02d}", f"画面{k:02d}", [f"SH-{k:02d}"], fns=["FN-001"]) for k in range(1, 13)]
    path = deck(tmp_path, screens=scs, people=people)
    head = [flat(h) for h in grid(pages(path, TITLE)[0][1][0])[0]]
    assert head[4:-1] == [f"担当{k:02d}" for k in range(1, 13)]
    rows = screen_table_rows(path)
    assert all([n for n in head[4:-1] if rows[f"SC-{k:02d}"][n] == "○"] == [f"担当{k:02d}"] for k in range(1, 13))
    assert_fits(path)


# ---------------------------------------------------------------- HTML の同じ図と検査


def test_HTML_の画面の図は同じ表になり_番号が落ちない():
    data = {"stakeholders": {"items": STAKEHOLDERS}, "business-requirements": {"processes": PROCESSES},
            "functional-requirements": {"items": ITEMS, "screens": SCREENS}}
    html = dg.render_figure("screen_map", data, doc_id="DOC-R02")
    assert "<svg" not in html and html.count("<table") >= 2
    plain = re.sub(r"<[^>]+>", " ", html)
    for s in SCREENS:
        assert (f'href="#id-{s["id"]}"' in html) == (s.get("status") != "削除")
    for x in ITEMS:
        assert (x["id"] in plain) == (x.get("status") != "削除")
    assert "営業事務" in plain and "医療機関向け" in plain and "未記入" in plain and "処理のみ" not in plain
    assert "画面との対応が未記入: 1 件" in plain
    assert not re.search(r"SH-\d", plain) and ".yaml" not in plain


def test_検査_画面を持たない機能と帳票に理由が無ければ知らせる(tmp_path):
    root = make(tmp_path)
    msgs = [i for i in spec_check.run(root, None, False).items if i["code"] == "V5"]
    text = " ".join(i["msg"] for i in msgs)
    assert msgs and all(i["level"] in ("warn", "info") for i in msgs)
    assert "FN-008" in text and "FN-012" in text                  # 帳票・機能で理由が無い
    assert "FN-009" not in text and "FN-006" not in text and "FN-007" not in text and "FN-001" not in text
    none = make(tmp_path / "b", screens=[])
    assert not [i for i in spec_check.run(none, None, False).items if i["code"] == "V5"]   # 画面一覧が無ければ見ない（V2 が言う）


# ---------------------------------------------------------------- 未定・根拠の無い物・分けた版


def band_notes(out_dir, prefix):
    """題が prefix で始まる枚の、下の帯の文。"""
    path = next(Path(out_dir).glob("*.pptx"))
    return [flat(sh.text_frame.text) for _, _, s in pages(path, prefix) for sh in s.shapes if sh.name == "詳細と注記"]


def all_text(path):
    out = []
    for s in Presentation(str(path)).slides:
        for sh in s.shapes:
            if sh.has_table:
                out += [flat(c.text) for row in sh.table.rows for c in row.cells]
            elif sh.has_text_frame:
                out.append(flat(sh.text_frame.text))
    return " ".join(out)


def _data(screens, items=ITEMS, people=STAKEHOLDERS, **more):
    return {"stakeholders": {"items": people}, "business-requirements": {"processes": PROCESSES},
            "functional-requirements": {"items": items, "screens": screens}, **more}


def html_tables(html):
    """[(表の題, 見出し, [升の HTML の並び])]。"""
    out = []
    for t in re.findall(r"<table.*?</table>", html, re.S):
        cap = re.sub(r"<[^>]+>", "", re.search(r"<caption>(.*?)</caption>", t, re.S).group(1))
        head = [re.sub(r"<[^>]+>", "", x) for x in re.findall(r"<th[^>]*>(.*?)</th>", t, re.S)]
        rows = [re.findall(r"<td[^>]*>(.*?)</td>", r, re.S) for r in re.findall(r"<tr[^>]*>(.*?)</tr>", t, re.S) if "<td" in r]
        out.append((cap, head, rows))
    return out


def links_in(cell):
    return re.findall(r'href="#id-([^"]+)"', cell)


def test_HTML_の表の中身は原本と一致する():
    live = [s for s in SCREENS if s.get("status") != "削除"]
    tables = html_tables(dg.render_figure("screen_map", _data(SCREENS), doc_id="DOC-R02"))
    pairs, users, seen = set(), set(), []
    for _, head, rows in tables:
        if head[0] == "ID":
            continue
        for row in rows:
            rec = dict(zip(head, row))
            sid = links_in(rec["ID"])[0]
            seen.append(sid)
            pairs |= {(sid, f) for f in links_in(rec["機能要件"])}
            plain = {k: re.sub(r"<[^>]+>", "", v) for k, v in rec.items()}
            users |= {(sid, u) for u in users_of(plain, sid)}
    assert sorted(seen) == sorted(s["id"] for s in live)
    assert pairs == {(s["id"], f) for s in live for f in s["functions"]}
    assert users == {(s["id"], u) for s in live for u in s["users"] if u != "TBD"}
    fmap = {links_in(r[0])[0]: links_in(r[2]) for _, head, rows in tables if head[0] == "ID" for r in rows}
    ids = [x["id"] for x in ITEMS if x.get("status") != "削除"]
    assert fmap == {i: [s["id"] for s in live if i in s["functions"]] for i in ids}


TWINS = STAKEHOLDERS + [{"id": "SH-31", "role": "経理（郵送）", "dept": "経理", "side": "発注元"},
                        {"id": "SH-32", "role": "経理（入金）", "dept": "経理", "side": "発注元"}]


def test_括弧を外すと同じ呼び名になる人は_外さない(tmp_path):
    scs = [_sc("SC-01", "請求書の発送", ["SH-31"], fns=["FN-001"]), _sc("SC-02", "入金消込", ["SH-32"], fns=["FN-001"])]
    head = [flat(h) for h in grid(pages(deck(tmp_path, screens=scs, people=TWINS), TITLE)[0][1][0])[0]]
    assert head[4:-1] == ["経理（郵送）", "経理（入金）"]
    html = dg.render_figure("screen_map", _data(scs, people=TWINS), doc_id="DOC-R02")
    assert html_tables(html)[0][1][4:-1] == ["経理（郵送）", "経理（入金）"]


def test_端末が未定なら_未定と書いて_件数と問合せを注に出す(tmp_path):
    scs = [{**SCREENS[0], "device": ["TBD"], "inquiry": ["INQ-005"]}, {**SCREENS[5], "device": ["PC", "TBD"]}]   # 2 つとも社内の表の画面
    path = deck(tmp_path, screens=scs)
    rows = screen_table_rows(path)
    assert flat(rows["SC-01"]["端末"]) == "未定" and flat(rows["SC-06"]["端末"]) == "PC・未定"
    notes = " ".join(band_notes(tmp_path / "out", TITLE))
    assert "端末が未定の画面: 2 画面（問合せ INQ-005）" in notes and "社内の画面は" not in notes
    assert "TBD" not in all_text(path)
    html = dg.render_figure("screen_map", _data(scs), doc_id="DOC-R02")
    assert "TBD" not in html and "端末が未定の画面: 2 画面（問合せ INQ-005）" in re.sub(r"<[^>]+>", "", html)
    every = tmp_path / "every"
    path = deck(every, screens=[{**SCREENS[0], "device": ["TBD"]}])     # 社内の画面が全部未定でも、列を出して未定と書く
    assert flat(screen_table_rows(path)["SC-01"]["端末"]) == "未定" and "TBD" not in all_text(path)


def test_使う人の一部が未定の画面は_印を付けて注に書く(tmp_path):
    scs = [{**SCREENS[0], "users": ["SH-01", "TBD"], "inquiry": ["INQ-007", "INQ-900"]}, SCREENS[4], SCREENS[2]]
    q = {"items": [{"id": "INQ-007", "question": "誰が使うか"}, {"id": "INQ-900", "question": "社内の確認", "answer_by": INQ.INTERNAL}]}
    root = make(tmp_path, screens=scs)
    _w(root, f"{R}/shared/inquiries.yaml", q)
    m = yaml.safe_load((rs.SLIDES_DIR / "r02.yaml").read_text(encoding="utf-8"))
    m.pop("checklists", None)
    m["slides"] = [{"type": "chapter", "title": "機能要件"}, next(x for x in m["slides"] if x["type"] == "screens")]
    mp = tmp_path / "solo" / "r02.yaml"
    _w(tmp_path, "solo/r02.yaml", m)
    path = rs.render(root, tmp_path / "out", mp, rs.build_template(tmp_path / "t.pptx"))["path"]
    rows = screen_table_rows(path)
    assert flat(rows["SC-01"]["画面"]) == "受注登録（未定あり）" and rows["SC-01"]["営業"] == "○"
    assert flat(rows["SC-05"]["画面"]) == "引き上げ登録"          # 全員が未定の画面は、○ の無いことで分かる
    want = "（未定あり）の画面は、使う人の一部が未定: 1 画面（問合せ INQ-007）"
    assert want in " ".join(band_notes(tmp_path / "out", TITLE)) and "INQ-900" not in all_text(path)
    html = dg.render_figure("screen_map", _data(scs, inquiries=q), doc_id="DOC-R02")
    plain = re.sub(r"<[^>]+>", "", html)
    assert "受注登録（未定あり）" in plain and want in plain and "INQ-900" not in plain


def test_削除の機能要件は画面の行に出さず_入れ子の括弧も外す(tmp_path):
    items = [_fn("FN-001", "受注登録（営業（本社））"), _fn("FN-010", "消した機能", status="削除")]
    path = deck(tmp_path, screens=[_sc("SC-01", "受注登録", ["SH-02"], fns=["FN-001", "FN-010"])], items=items)
    assert fn_ids(screen_table_rows(path)["SC-01"]["機能要件"]) == ["FN-001"]
    assert map_rows(path)["FN-001"][0] == "受注登録"


def test_検査_表に出る言葉は種類に合わせて言う(tmp_path):
    """帳票の行は、対応の表に「未記入」でなく「帳票」と出る。知らせの文も同じ言葉にする。"""
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path), None, False).items if i["code"] == "V5"]
    report, plain = next(m for m in msgs if "（種類 帳票）" in m), next(m for m in msgs if "（種類 帳票）" not in m)
    assert "「帳票」と出る" in report and "未記入" not in report
    assert "「未記入」と出る" in plain


def test_検査_削除の画面にだけ載る機能も知らせ_直す場所を言う(tmp_path):
    items = ITEMS + [_fn("FN-020", "消した画面の機能")]
    scs = SCREENS + [_sc("SC-98", "消した画面の 2", ["SH-02"], fns=["FN-020"], status="削除")]
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path, screens=scs, items=items), None, False).items if i["code"] == "V5"]
    hit = next(m for m in msgs if "FN-020" in m)
    assert "functions" in hit and "no_screen" in hit and "未記入" in hit


# 分けた版: FN-002 は受注の版の画面にだけ、FN-003 は 3 つの版の画面に、FN-004 は両方の版の画面に載る
SS_ITEMS = [{**_fn("FN-001", "受注登録"), "subsystem": ["SS-01"]}, {**_fn("FN-002", "締め"), "subsystem": ["SS-02"]},
            {**_fn("FN-003", "単価適用"), "subsystem": ["共通"]}, {**_fn("FN-004", "請求書発行"), "subsystem": ["SS-02"]},
            {**_fn("FN-005", "出荷実績データ", "データ"), "subsystem": ["SS-02"]}]
SS_SCREENS = [{**_sc("SC-01", "受注登録", ["SH-02"], fns=["FN-001", "FN-002", "FN-003", "FN-004"]), "subsystem": ["SS-01"]},
              {**_sc("SC-02", "請求書の発行", ["SH-04"], fns=["FN-003", "FN-004"]), "subsystem": ["SS-02"]},
              {**_sc("SC-03", "受注検索", ["SH-01"], "検索と一覧", ["FN-003"]), "subsystem": ["共通"]}]
FULL = {x["id"]: [s["id"] for s in SS_SCREENS if x["id"] in s["functions"]] for x in SS_ITEMS}
IN_VERSION = {None: ({"SC-03"}, ["FN-003"]), "SS-01": ({"SC-01"}, ["FN-001"]), "SS-02": ({"SC-02"}, ["FN-002", "FN-004", "FN-005"])}


def ss_case(tmp_path):
    root = make(tmp_path, screens=SS_SCREENS, items=SS_ITEMS)
    _w(root, f"{R}/03-system/architecture.yaml",
       {"subsystems": [{"id": "SS-01", "name": "受注", "processes": ["BP-01"]}, {"id": "SS-02", "name": "請求", "processes": ["BP-07"]}]})
    return root


@pytest.mark.parametrize("ss", [None, "SS-01", "SS-02"])
def test_分けた版の対応の表は_原本の対応と一致する(tmp_path, ss):
    root = ss_case(tmp_path)
    base = {"id": "DOC-R02", "name": "システム要件定義書"}
    d = {**base, "id": f"DOC-R02-{SS.short(ss)}", "subsystem": ss} if ss else base
    m = yaml.safe_load((rs.SLIDES_DIR / "r02.yaml").read_text(encoding="utf-8"))
    m.pop("checklists", None)
    m["slides"] = [{"type": "chapter", "title": "機能要件"}, next(x for x in m["slides"] if x["type"] == "screens")]
    _w(tmp_path, "solo/r02.yaml", m)
    variant = SS.slide_variant(d, SS.load(root), {"documents": [base]})
    path = rs.render(root, tmp_path / "out", tmp_path / "solo/r02.yaml", rs.build_template(tmp_path / "t.pptx"), variant=variant)["path"]
    here, fns = IN_VERSION[ss]

    def part(ids, tail):
        return [ids[0] + (f" ほか {len(ids) - 1}" if len(ids) > 1 else "") + tail] if ids else []
    got = {}
    for _, tables, _ in pages(path, FNT):
        for tb in tables:
            for i in range(1, len(tb.table.rows)):
                c = [tb.table.cell(i, j).text for j in range(3)]
                got[c[0]] = [x.strip() for x in re.split(r"[\v\n]", c[2]) if x.strip()]
    want = {f: (part([x for x in FULL[f] if x in here], "") + part([x for x in FULL[f] if x not in here], "（別の版）")) or ["データ"] for f in fns}
    assert got == want
    n = sum(1 for f in fns if set(FULL[f]) & here)
    assert pages(path, FNT)[0][0].startswith(f"機能要件 {len(fns)} 件と画面の対応: {n} 件がこの版の画面に載る")
    assert "未記入" not in all_text(path)


@pytest.mark.parametrize("ss", [None, "SS-01", "SS-02"])
def test_分けた版の_HTML_の対応の表も_原本の対応と一致する(tmp_path, ss):
    srcs = SS.load(ss_case(tmp_path))
    vw = SS.view(srcs, ss)
    data = {Path(k).stem: v for k, v in vw.items() if str(k).endswith(".yaml")}
    data["_subsystems_srcs"] = srcs
    html = dg.render_figure("screen_map", data, doc_id="DOC-R02")
    here, fns = IN_VERSION[ss]
    cap, _, rows = next(t for t in html_tables(html) if t[1][0] == "ID")
    assert [links_in(r[0])[0] for r in rows] == fns
    for r, f in zip(rows, fns):
        text = re.sub(r"<[^>]+>", "", r[2])
        assert set(links_in(r[2])) == set(FULL[f]) & here                                  # この版の画面はリンク
        assert set(re.findall(r"SC-\d+", text)) == set(FULL[f])                              # 別の版の画面も落とさない
        assert ("（別の版）" in text) == bool(set(FULL[f]) - here)
    assert f"{sum(1 for f in fns if set(FULL[f]) & here)} 件がこの版の画面に載る" in cap


# ---------------------------------------------------------------- 行の無い版、TBD と書いた欄、社外・共通の注


def test_HTML_画面も機能要件の行も無い版は_空の図を出さず_描けないと言う():
    srcs = {"_subsystems_srcs": {FR: {"items": ITEMS, "screens": SCREENS}}}   # 分けた版の、行がまだ無いサブシステム
    html = dg.render_figure("screen_map", _data([], items=[], **srcs), doc_id="DOC-R02", purpose="誰がどの画面を使うか")
    assert "機能要件に想定の画面一覧が無い" in html and "<figure" not in html and "この図で分かること" not in html
    only_fns = dg.render_figure("screen_map", _data([], items=ITEMS[:1], **srcs), doc_id="DOC-R02")   # 機能の行があれば、対応の表を出す
    assert [h[0] for _, h, _ in html_tables(only_fns)] == ["ID"]


TBD_ITEMS = [_fn("FN-001", "受注登録"), _fn("FN-002", "単価適用"), _fn("FN-003", "TBD"),
             _fn("FN-010", "締め", no_screen="TBD"), _fn("FN-011", "出荷の一覧", "帳票", no_screen="未定")]
TBD_PEOPLE = STAKEHOLDERS + [{"id": "SH-41", "role": "注文の担当者", "label": "TBD", "abbr": "TBD", "org": "TBD", "side": "発注元の取引先"}]
TBD_SCREENS = [_sc("SC-01", "受注登録", ["SH-02"], fns=["FN-001", "FN-002", "TBD"], purpose="TBD"),
               _sc("SC-02", "TBD", ["SH-01"], fns=["TBD"], summary="TBD（営業に確認）", group="TBD"),
               _sc("SC-03", "Web 注文", ["SH-41"], fns=["FN-003"], purpose="TBD。")]


def test_TBD_と書いた欄は_客先の表に_TBD_のまま出さない(tmp_path):
    path = deck(tmp_path, screens=TBD_SCREENS, items=TBD_ITEMS, people=TBD_PEOPLE)
    rows = screen_table_rows(path)
    assert flat(rows["SC-01"]["機能要件"]) == "FN-001、FN-002、未定"           # 番号は名前に言い換えない
    assert flat(rows["SC-02"]["機能要件"]) == "未定"
    assert [flat(rows[i]["できること"]) for i in ("SC-01", "SC-02", "SC-03")] == ["未定"] * 3
    assert flat(rows["SC-02"]["画面"]) == "未定"
    assert flat(rows["SC-01"]["業務"]) == "受注" and rows["SC-02"]["業務"] == ""   # 組の名前が未定なら業務の名前（同じ組の 2 行目は書かない）
    assert rows["SC-03"]["注文の担当者"] == "○" and "社外" in rows["SC-03"]                  # 呼び名と所属の TBD は使わない
    m = map_rows(path)
    assert m["FN-003"][0] == "未定" and m["FN-010"][1] == "未記入" and m["FN-011"][1] == "帳票"
    assert "画面との対応が未記入: 1 件" in " ".join(band_notes(tmp_path / "out", FNT))
    assert "TBD" not in all_text(path)
    html = dg.render_figure("screen_map", _data(TBD_SCREENS, items=TBD_ITEMS, people=TBD_PEOPLE), doc_id="DOC-R02")
    plain = re.sub(r"<[^>]+>", " ", html)
    assert "TBD" not in plain and "画面との対応が未記入: 1 件" in plain
    cells = next(r for _, h, rs_ in html_tables(html) if h[0] == "業務" for r in rs_ if links_in(r[-1]) == ["SC-01"])
    assert links_in(cells[3]) == ["FN-001", "FN-002"] and cells[3].endswith("、未定")


def test_業務の名前が_TBD_なら_組は_未定():
    m = screen_table.build({"screens": [_sc("SC-01", "受注登録", ["SH-02"], bp="BP-05")]}, STAKEHOLDERS, [{"id": "BP-05", "name": "TBD"}])
    assert [sc["group"] for sc in m["screens"]] == ["未定"]


def test_検査_no_screen_が_TBD_なら_書いていないのと同じ(tmp_path):
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path, screens=TBD_SCREENS, items=TBD_ITEMS), None, False).items if i["code"] == "V5"]
    assert sorted(re.search(r"FN-\d+", x).group() for x in msgs) == ["FN-010", "FN-011"]


def test_検査の件数は_表の未記入の件数と合う(tmp_path):
    items = [_fn("FN-001", "受注登録"), _fn("FN-030", "種類が空", ""), _fn("FN-031", "知らない種類", "バッチ"), _fn("FN-032", "古い種類", "画面"),
             _fn("FN-033", "実績", "データ"), _fn("FN-034", "連携", "外部IF")]
    scs = [_sc("SC-01", "受注登録", ["SH-02"], fns=["FN-001"])]
    m = screen_table.build({"items": items, "screens": scs}, STAKEHOLDERS, PROCESSES)
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path, screens=scs, items=items), None, False).items if i["code"] == "V5"]
    assert sorted(re.search(r"FN-\d+", x).group() for x in msgs) == ["FN-030", "FN-031", "FN-032"]
    assert m["unfilled"] == len(msgs)


def test_端末の欄が空の画面も_未定と出る表では件数に数える(tmp_path):
    scs = [{**SCREENS[0], "device": []}, {**SCREENS[5], "device": ["TBD"]}]      # 2 つとも社内の表の画面
    path = deck(tmp_path, screens=scs)
    assert [flat(r["端末"]) for r in screen_table_rows(path).values()] == ["未定", "未定"]
    assert "端末が未定の画面: 2 画面" in " ".join(band_notes(tmp_path / "out", TITLE))
    html = dg.render_figure("screen_map", _data(scs), doc_id="DOC-R02")
    assert "端末が未定の画面: 2 画面" in re.sub(r"<[^>]+>", "", html)
    none = tmp_path / "none"                                                  # 端末の列を出さない表では、注も出さない
    path = deck(none, screens=[{**SCREENS[0], "device": []}])
    assert "端末" not in screen_table_rows(path)["SC-01"] and "端末が未定" not in all_text(path)
    assert "端末が未定" not in dg.render_figure("screen_map", _data([{**SCREENS[0], "device": []}]), doc_id="DOC-R02")


def test_別の版の画面だけに載る行は_灰色にしない(tmp_path):
    srcs = SS.load(ss_case(tmp_path))
    vw = SS.view(srcs, "SS-02")
    data = {Path(k).stem: v for k, v in vw.items() if str(k).endswith(".yaml")}
    data["_subsystems_srcs"] = srcs
    html = dg.render_figure("screen_map", data, doc_id="DOC-R02")
    styles = dict(re.findall(r'<tr([^>]*)><td><a href="#id-(FN-\d+)"', html)[i][::-1] for i in range(3))
    assert styles["FN-002"] == "" and styles["FN-004"] == "" and "background" in styles["FN-005"]
    base = {"id": "DOC-R02", "name": "システム要件定義書"}
    m = yaml.safe_load((rs.SLIDES_DIR / "r02.yaml").read_text(encoding="utf-8"))
    m.pop("checklists", None)
    m["slides"] = [{"type": "chapter", "title": "機能要件"}, next(x for x in m["slides"] if x["type"] == "screens")]
    _w(tmp_path, "solo/r02.yaml", m)
    variant = SS.slide_variant({**base, "id": f"DOC-R02-{SS.short('SS-02')}", "subsystem": "SS-02"}, SS.load(tmp_path / "case"), {"documents": [base]})
    path = rs.render(tmp_path / "case", tmp_path / "out", tmp_path / "solo/r02.yaml", rs.build_template(tmp_path / "t.pptx"), variant=variant)["path"]
    assert {k: v[2] for k, v in map_rows(path).items()} == {"FN-002": False, "FN-004": False, "FN-005": True}


@pytest.mark.parametrize("n", [1, 20], ids=["1 枚に収まる", "続きの枚に分かれる"])
def test_社外と共通の表の注は_その枚の未定の画面を数える(tmp_path, n):
    scs = []
    for k in range(1, n + 1):
        scs.append(_sc(f"SC-{100 + k}", f"注文の画面 {k}", ["SH-08", "TBD"], fns=["FN-001"], device=("TBD",)))
        scs.append(_sc(f"SC-{200 + k}", f"認証の画面 {k}", ["SH-08", "TBD"], "ログイン・認証", device=("TBD",)))
    path = deck(tmp_path, screens=scs)
    got = pages(path, TITLE)
    assert len(got) == 1 if n == 1 else len(got) > 2
    for title, tables, slide in got:
        count = sum(len(tb.table.rows) - 1 for tb in tables)
        note = " ".join(flat(sh.text_frame.text) for sh in slide.shapes if sh.name == "詳細と注記")
        assert f"（未定あり）の画面は、使う人の一部が未定: {count} 画面" in note, title
        assert f"端末が未定の画面: {count} 画面" in note, title
    assert sum(len(tb.table.rows) - 1 for _, tables, _ in got for tb in tables) == 2 * n
