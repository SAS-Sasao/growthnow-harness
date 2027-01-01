"""計画の写しの値を機械で全部たどり、1 つずつ変えて、差の 1 枚のどこかに出るか、理由つきで出さないと決めた一覧に入ることを見る（tools/plan_review.py）。

項目の名前を試験に並べない。写しに項目が増えれば、この試験が自分で見に行く。
"""
import copy
import datetime as dt
import re

import pytest
import yaml

import plan_review as PV
import replan_case as C
from test_plan_review_cases import edit
from test_plan_review_line import D, ON, approve, one, propose, reason, sheet  # noqa: F401

OTHER = "ほかの動き"


@pytest.fixture(scope="module")
def full(tmp_path_factory):
    """写しのどの項目にも中身がある計画。第 1 版を承認し、何も変えない第 2 版の案を出した所。"""
    root = C.make(tmp_path_factory.mktemp("leaves"), approved=False)

    def fill(p):
        p.update(dates=[{"what": "保守の期限", "date": "2028-03-31"}, {"what": "教育の開始", "date": "2027-10-01"}], assumptions=["今の機器を使い続ける", "土日は作業しない"],
                 staffing=[{"team": "設計", "count": 5, "side": "開発側"}, {"team": "情報システム部", "count": 2, "side": "発注元"}])
        p["wbs"]["holidays"] = [{"date": "2027-10-18", "name": "休み"}, {"date": "2027-10-19", "name": "休み"}]
        p["milestones"][1].update(gate="req/v1", actual="2027-02-26")
        p["master_schedule"]["phases"][1].update(gate="spec/v1")
        for x in p["wbs"]["items"]:
            x["effort"] = 3
        x = p["wbs"]["items"][3]
        x["steps"] = [{"step": "作成", "start": x["start"], "end": "2027-09-10"}, {"step": "レビュー", "start": "2027-09-13", "end": x["end"]}]
    edit(root, C.PLAN, fill)
    edit(root, C.RISKS, lambda r: r["items"].append({**r["items"][0], "id": "RK-90", "text": "終わった事", "status": "完了"}))
    C.approve_first(root)
    propose(root)
    return root


def leaves(v, path=()):
    """写しの値を全部たどる: (場所, 値)。入れ物も 1 つと数える。"""
    yield path, v
    for k, x in v.items() if isinstance(v, dict) else enumerate(v) if isinstance(v, list) else ():
        yield from leaves(x, (*path, k))


def at(v, path):
    for k in path:
        v = v[k]
    return v


def fixed(doc, path):
    """形の決まった行の欄か（写しを取る道具が必ず書くので、欄ごと消えた形や入れ替わった形は無い）: 並びの中の行が持つ欄と、作業の行 [フェーズ, 名前, 名前の並び, 手順の並び] の中。"""
    if path[0] == "works":
        return len(path) not in (1, 2) and not (len(path) == 4 and path[2] == 3)
    return len(path) > 1 and isinstance(at(doc, path[:-1]), dict) and isinstance(at(doc, path[:-2]), list)


def changes(doc):
    """(場所, 何をしたか, 変えた写し)。消す・別の値にする・空にする・先の日と前の日にする・並びを移す・1 つ足す。"""
    for path, v in leaves(doc):
        if not path or path[0] in ("version", "taken_on"):
            continue

        def made(f, path=path):
            new = copy.deepcopy(doc)
            f(at(new, path[:-1]), path[-1])
            return new
        if not fixed(doc, path):
            yield path, "消す", made(lambda box, k: box.pop(k))
        if isinstance(v, list) and len(v) > 1 and not fixed(doc, (*path, 0)):
            yield path, "並びを移す", made(lambda box, k: box.__setitem__(k, box[k][::-1]))
        if isinstance(v, (int, float)) and not isinstance(v, bool):
            for n in (v + 1, v / 2):
                yield path, f"{n}", made(lambda box, k, n=n: box.__setitem__(k, n))
        elif isinstance(v, str):
            for x in ("別の値", "", *(("2028-12-28", "2027-01-04") if PV._date(v) else ("2028-12", "2027-01") if re.fullmatch(r"\d{4}-\d\d", v) else ())):
                if x != v:
                    yield path, x, made(lambda box, k, x=x: box.__setitem__(k, x))
        elif isinstance(v, dict):
            yield path, "知らない項目を足す", made(lambda box, k: box[k].update(atarashii="足した値" if isinstance(box, list) else copy.deepcopy([*box[k].values()][-1])))
    yield (), "知らない項目を足す", {**doc, "atarashii": [{"name": "甲", "ikura": 3}]}


def shown(root):
    return [list(x) for rows in PV.diff_of(root, "2").values() for x in rows]


def test_写しの値を_1_つずつ変えると_差のどこかに出るか_出さないと決めた一覧に入る(full):
    path = PV.copy_path(full, 2)
    text = path.read_text(encoding="utf-8")
    doc, plain, always, silent, hidden, n = yaml.safe_load(text), shown(full), PV.left_out(full, "2"), [], {}, 0
    assert {x for _, x in always} == {"version", "taken_on"}                                 # 何も変えなければ、写しの番号と日だけが違う
    assert OTHER not in {k for k, v in PV.diff_of(full, "2").items() if v}
    assert all(doc.get(k) for k in doc), [k for k in doc if not doc.get(k)]                # 中身の無い項目があれば、見ていない値が残る
    try:
        for i, (where, how, new) in enumerate(changes(doc)):
            path.write_text(f"# {i}\n" + yaml.safe_dump(new, allow_unicode=True, sort_keys=False), encoding="utf-8")
            PV._load.cache_clear() if hasattr(PV._load, "cache_clear") else None
            n += 1
            assert PV.unsorted(full, "2") == [], (where, how)
            why = [x for x in PV.left_out(full, "2") if x not in always]
            if shown(full) == plain:
                if not why:
                    silent.append((where, how))
                for reason_, _ in why:
                    hidden.setdefault(reason_, set()).add(where[0])
    finally:
        path.write_text(text, encoding="utf-8")
    print(n, {k: sorted(v) for k, v in hidden.items()})
    assert n > 200 and silent == []
    assert set().union(*hidden.values()) <= {"works", "ended", "work", "milestones", "dates", "cost", "staffing", "meetings", "risks", "phases", "holidays", "assumptions", "closed"}


def test_出さない一覧には_どれも理由がある():
    assert PV.LEFT_OUT and all(len(why) > 8 for _, why in PV.LEFT_OUT)
    # 差に出さない値を増やすのは決めごとなので、この試験も一緒に直す（道具だけを直して、黙って広げない）
    assert [rule for rule, _ in PV.LEFT_OUT] == [("version",), ("taken_on",), ("ended",), ("work",), ("works", None, "phase"), ("works", None, "steps", None, "days"), ("phases", None, "uid"), ("milestones", None, "uid"), ("risks", None, "id"), (PV.ORDER,)]


def test_動きが残れば_承認を断る(one, monkeypatch, capsys):   # noqa: F811
    """道具の側で「ほかの動き」へ送り損ねた値があっても、黙って通さない。"""
    edit(one, C.PLAN, lambda p: p["staffing"][0].update(side="発注元"))
    propose(one)
    reason(one)
    monkeypatch.setattr(PV, "_other_lines", lambda *a, **k: [])
    capsys.readouterr()
    assert not approve(one) and "差のどこにも出ていない" in capsys.readouterr().out


def test_違いを値まで分けられなければ_項目の名前を挙げて承認を断る(one, monkeypatch, capsys):   # noqa: F811
    """値の比べ方に漏れがあって体制の違いが 1 つも見つからなくても、中身が違う項目は残る。"""
    edit(one, C.PLAN, lambda p: p["staffing"][0].update(side="発注元"))
    propose(one)
    reason(one)
    whole = PV._leaves
    monkeypatch.setattr(PV, "_leaves", lambda *a, **k: ({p: v for p, v in whole(*a, **k)[0].items() if p[0] != "staffing"}, whole(*a, **k)[1]))
    capsys.readouterr()
    assert PV.unsorted(one, "2") == ["staffing"]
    assert not approve(one) and "差のどこにも出ていない" in capsys.readouterr().out


def test_並びを変えただけなら_ほかの動きの節は出ない(one):   # noqa: F811
    edit(one, C.PLAN, lambda p: (p["milestones"].reverse(), p["wbs"]["items"].reverse(), p["meetings"].reverse(), p["assumptions"].reverse()))
    propose(one)
    assert OTHER not in [label for label, _ in PV._groups(one, PV.review(one, "2"))] and PV.left_out(one, "2") and approve(one)


# ---------------------------------------------------------------- 13-H1 写しでは変わるのに、どこにも出なかった物
def item(i, **kw):
    return lambda p: p["wbs"]["items"][i].update(kw)


def phase(i, **kw):
    return lambda p: p["master_schedule"]["phases"][i].update(kw)


@pytest.mark.parametrize("change, name, after", [
    (lambda p: p["staffing"][0].update(side="発注元"), "側", "発注元"), (lambda p: p["staffing"][0].update(side=""), "側", "（無い）"),
    (phase(1, id="PH-9"), "番号", "PH-9"), (phase(2, end="2029-01"), "終わり", "2029-01"),
], ids=["人を出す側を替える", "人を出す側を消す", "フェーズの番号を替える", "大日程の終わり"])
def test_13_H1_無くなった_弱くなった物は_理由が無ければ承認できない(one, change, name, after, capsys):   # noqa: F811
    edit(one, C.PLAN, change)
    propose(one)
    capsys.readouterr()
    assert not approve(one) and name in capsys.readouterr().out and reason(one) == 1 and approve(one)
    cells = sheet(one)
    assert any(name in x for x in cells) and after in cells and any("発注元の都合で決め直した" in x for x in cells)


@pytest.mark.parametrize("change, name, before, after", [
    (phase(2, start="2027-10"), "実装", "2027-09", "2027-10"), (phase(2, start=""), "実装", "2027-09", "（無い）"),
    (item(3, start="2027-09-20"), "始めの日", "2027-08-30", "2027-09-20"), (item(3, area="別の領域"), "領域", "アプリ", "別の領域"), (item(3, scope=""), "範囲", "棚卸", "（無い）"),
], ids=["始めの月", "始めの月を消す", "始めの日", "領域", "範囲"])
def test_13_H1_見せるだけの物は_前と後が出て_理由が無くても通る(one, change, name, before, after):   # noqa: F811
    was = C.read(one, C.PLAN)
    before = {"始めの日": was["wbs"]["items"][3]["start"], "領域": was["wbs"]["items"][3]["area"], "範囲": was["wbs"]["items"][3]["scope"]}.get(name, was["master_schedule"]["phases"][2]["start"])
    edit(one, C.PLAN, change)
    propose(one)
    (x,) = PV.diff_of(one, "2")[OTHER]
    assert name in x[0] and x[1:3] == [before, after] and approve(one)


def test_13_H1_成果物の名前を変えると_前と後の名前が出る(one):   # noqa: F811
    did, name = next(iter(PV.copy_of(one, 1)["documents"].items()))
    edit(one, "docs/documents.yaml", lambda d: next(x for x in d["documents"] if x["id"] == did).update(name="別の名前"))
    propose(one)
    (x,) = PV.diff_of(one, "2")[OTHER]
    assert x[1:3] == [name, "別の名前"] and approve(one)


def test_13_H1_工数の行を消しても_社内の理由を求め_差には出さない(tmp_path, capsys):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: [x.update(effort=3) for x in p["wbs"]["items"]])
    C.approve_first(root)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][3].pop("effort"))
    propose(root)
    capsys.readouterr()
    assert not approve(root) and "工数の合計" in capsys.readouterr().out and reason(root, "手間の見込みを直した") == 1 and approve(root)
    assert not any("工数" in x or "手間の見込み" in x for x in sheet(root))


def test_同じ作業の動きは_フェーズごとに_1_行にまとめる(one):   # noqa: F811
    edit(one, C.PLAN, lambda p: [x.update(scope="別の範囲") for x in p["wbs"]["items"]])
    propose(one)
    rows = PV.diff_of(one, "2")[OTHER]
    homes = {v[1] for v in PV.copy_of(one, 1)["works"].values()}
    assert len(rows) == len(homes) and all("範囲" in x[0] and "別の範囲" in " ".join(x) for x in rows)


# ---------------------------------------------------------------- 13-H2 差には出るが、理由の無いまま通った物
@pytest.mark.parametrize("status, said", [("完了", "（終わった）"), ("取り下げ", "（取り下げた）"), ("削除", "（削除した）")])
def test_13_H2_リスクを閉じるときは_理由が要る(one, status, said):   # noqa: F811
    edit(one, C.RISKS, lambda r: r["items"][0].update(status=status))
    propose(one)
    assert [x[2] for x in PV.diff_of(one, "2")["リスク"]] == [said]
    assert not approve(one) and reason(one) == 1 and approve(one)


def test_13_H2_区切りの実績に_写しを取る日より先の日は書けない(one, capsys):   # noqa: F811
    edit(one, C.PLAN, lambda p: p["milestones"][2].update(actual="2030-01-01"))
    assert PV.propose(one, trigger="変更", reason="x", today=D(ON)) == 1 and "設計の承認" in capsys.readouterr().out
    edit(one, C.PLAN, lambda p: p["milestones"][2].pop("actual"))
    propose(one)
    edit(one, C.PLAN, lambda p: p["milestones"][2].update(actual="2030-01-01"))
    assert PV.propose(one, rid="2", today=D(ON)) == 1


def test_13_H2_案を出した後に先の日の実績を書いても_済みとみない(one):   # noqa: F811
    edit(one, C.PLAN, lambda p: p["milestones"][2].update(name="別の区切り"))
    propose(one)
    edit(one, C.PLAN, lambda p: p["milestones"][2].update(actual="2030-01-01"))
    assert not approve(one)


@pytest.mark.parametrize("i", [1, 2], ids=["済み", "まだ"])
def test_13_H2_区切りの日を先へ延ばすときは_済みでも理由が要る(one, i):   # noqa: F811
    edit(one, C.PLAN, lambda p: p["milestones"][i].update(date="2027-12-24"))
    propose(one)
    assert not approve(one) and reason(one) == 1 and approve(one)


def test_13_H2_名前が同じ別の物に_理由を使い回せない(tmp_path):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p.update(dates=[{"what": "稼働", "date": "2028-01-11"}]))
    C.approve_first(root)
    stone = next(i for i, m in enumerate(C.read(root, C.PLAN)["milestones"]) if m["name"] == "稼働")
    edit(root, C.PLAN, lambda p: (p["milestones"][stone].update(date="2028-02-01"), p["dates"][0].update(date="2028-02-08")))
    propose(root)
    d = C.read(root, PV.FILE)
    notes = next(r for r in d["reviews"] if r["id"] == "2")["notes"]
    two = [n for n in notes if n["item"] == "稼働"]
    assert len(two) == 2 and len({n["mark"] for n in two}) == 2                          # 道具が、物ごとの印を付けて置く
    two[0]["why"] = "機器が届かない"
    C.write(root, PV.FILE, d)
    assert not approve(root)
    C.human(root, "2", notes=[{"part": "日程", "item": "稼働", "why": "機器が届かない"}])      # 印の無い 1 行では、どちらの理由か決まらない
    assert not approve(root)
    two[1]["why"] = "教育の日に合わせる"
    C.human(root, "2", notes=notes)
    assert approve(root)
    assert sorted(x[3].split("。")[-1] for x in PV.diff_of(root, "2")["日程"] if x[0] == "稼働") == ["教育の日に合わせる", "機器が届かない"]


# ---------------------------------------------------------------- 要らない理由を求めない
def test_作業を早めて_フェーズの終わりが早まっても_理由を求めない(one):   # noqa: F811
    edit(one, C.PLAN, item(3, end="2027-09-17"))
    propose(one)
    assert any(x[0] == "フェーズの終わり（実装）" and "早める" in x[3] for x in PV.diff_of(one, "2")["日程"])
    assert reason(one) == 0 and approve(one) and not [m for *_, m in PV.check(one, D(ON)) if "の差の理由" in m]


def test_フェーズを分けただけなら_無くなったフェーズ_1_つに理由は_1_行(one):   # noqa: F811
    def cut(p):
        ph, s = p["master_schedule"]["phases"], p["schedule"]
        old = ph[1]
        ph[1:2] = [{**old, "uid": PV.U.NEW_PHASE, "id": "PH-31", "name": "基本設計", "gate": ""}, {**old, "uid": PV.U.NEW_PHASE, "id": "PH-32", "name": "詳細設計", "wbs": ["31"]}]
        row = next(x for x in s if x["wbs"] == "3")
        row["task"] = "基本設計"
        s.append({**row, "wbs": "31", "task": "詳細設計"})
    edit(one, C.PLAN, cut)
    propose(one)
    d, now = C.read(one, PV.FILE), PV.copy_of(one, 2)["phases"]
    assert [n["item"] for n in d["reviews"][-1]["notes"]] == ["フェーズの終わり（設計）"]
    d["moved_phases"][0]["to"] = [p["uid"] for p in now if p["name"] in ("基本設計", "詳細設計")]
    C.write(one, PV.FILE, d)
    assert not approve(one) and reason(one) == 1 and approve(one)


# ---------------------------------------------------------------- 案を出した後に、計画の方が動く
@pytest.mark.parametrize("change", [lambda p: p["master_schedule"]["phases"][1].update(end="2028-12"), lambda p: p["master_schedule"]["phases"][1].update(id="PH-9")], ids=["end", "id"])
def test_案を出した後に弱くなった物があれば_写しの取り直しを求める(one, change, capsys):   # noqa: F811
    propose(one)
    edit(one, C.PLAN, change)
    capsys.readouterr()
    assert not approve(one) and "案を出した後に計画が変わっている" in capsys.readouterr().out
    assert PV.propose(one, rid="2", today=D(ON)) == 0
    assert not approve(one) and "理由が無い" in capsys.readouterr().out


@pytest.mark.parametrize("change", [
    (C.PLAN, lambda p: p["master_schedule"]["phases"][1].update(start="2027-01")), (C.PLAN, lambda p: p["wbs"]["items"][0].update(scope="別の範囲")), (C.RISKS, lambda r: r["items"][0].update(response="別の手当て")),
], ids=["start", "scope", "risk"])
def test_案を出した後の_理由の要らない直しでは_承認を止めない(one, change):   # noqa: F811
    propose(one)
    edit(one, *change)
    assert approve(one)


# ---------------------------------------------------------------- 客先に出す金額は千円で書く
def test_千円に満たない金額の動きは_千円の数と言葉で出し_理由は費用の行で_1_回だけ求める(one):   # noqa: F811
    """見積の金額は千円に切り上げてあるので普段は起きない。写しの金額を直に変えて見る。"""
    propose(one)
    path = PV.copy_path(one, 2)
    doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    doc["cost"][0]["amount"] -= 200
    path.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    (row,) = PV.diff_of(one, "2")[OTHER]
    assert row[0].startswith("工程「") and row[0].endswith("」の金額") and row[1] == row[2] and re.fullmatch(r"[\d,]+（千円）", row[1]) and row[3] == "千円に満たない差"
    assert [p for p, _ in PV.unexplained(one, "2")[0]] == ["費用"] and PV.unsorted(one, "2") == []


# ---------------------------------------------------------------- 大日程のフェーズの番号（フェーズ完了は番号でフェーズを引く）
def more(how, number):
    """「設計」を 2 つに分けるか、フェーズを 1 つ足す。新しいフェーズの番号は number。"""
    def go(p):
        ph, s = p["master_schedule"]["phases"], p["schedule"]
        row = next(x for x in s if x["wbs"] == "3")
        if how == "分ける":
            ph[1].update(uid=PV.U.NEW_PHASE, id="PH-31", name="基本設計")
            row["task"] = "基本設計"
        ph.insert(2, {**ph[1], "uid": PV.U.NEW_PHASE, "id": number, "name": "詳細設計", "wbs": ["31"], "gate": ""})
        s.append({**row, "wbs": "31", "task": "詳細設計"})
    return go


def other_number(root):
    return C.read(root, C.PLAN)["master_schedule"]["phases"][2]["id"]


@pytest.mark.parametrize("how", ["分ける", "足す"])
@pytest.mark.parametrize("bad", ["無い", "重なる"])
def test_14_H1_フェーズの番号が無いか重なれば_検査で止め_案も承認も断る(one, how, bad, capsys):   # noqa: F811
    number = "" if bad == "無い" else other_number(one)
    before = C.read(one, C.PLAN)
    edit(one, C.PLAN, more(how, number))
    (said,) = [m for lv, c, m in PV.check(one, D(ON)) if (lv, c) == ("error", "PV14") and "番号（id）" in m]
    assert "詳細設計" in said and (not number or number in said)
    capsys.readouterr()
    assert PV.propose(one, trigger="変更", reason="x", today=D(ON)) == 1 and "番号（id）" in capsys.readouterr().out
    C.write(one, C.PLAN, before)
    edit(one, C.PLAN, more(how, "PH-32"))
    propose(one)
    reason(one)
    edit(one, C.PLAN, lambda p: next(x for x in p["master_schedule"]["phases"] if x["name"] == "詳細設計").update(id=number))
    capsys.readouterr()
    assert not approve(one) and "番号（id）" in capsys.readouterr().out


def test_14_H1_始めの計画でも_番号の無いフェーズがあれば案を作らない(tmp_path, capsys):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, phase(1, id=""))
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=D(ON)) == 1 and "番号（id）" in capsys.readouterr().out


@pytest.mark.parametrize("how", ["分ける", "足す"])
def test_14_H1_番号が正しければ鳴らず_増えたフェーズの行に番号と始めの月が出る(one, how):   # noqa: F811
    edit(one, C.PLAN, more(how, "PH-32"))
    edit(one, C.PLAN, lambda p: p["master_schedule"]["phases"][2].update(start="2027-12"))
    assert not [m for _, c, m in PV.check(one, D(ON)) if c == "PV14"]
    propose(one)
    (row,) = [x for x in PV.diff_of(one, "2")["日程"] if x[0] == "増えたフェーズ（詳細設計）"]
    assert "PH-32" in row[3] and "2027-12" in row[3]


def test_足したチームの_人を出す側が出る(one):   # noqa: F811
    edit(one, C.PLAN, lambda p: p["staffing"].append({"team": "教育", "count": 1, "side": "発注元"}))
    propose(one)
    (row,) = PV.diff_of(one, "2")[OTHER]
    assert "教育" in row[0] and "側" in row[0] and row[1:3] == ["（無い）", "発注元"]


# ---------------------------------------------------------------- 行が「見せた」と数えてよいのは、字で出した値だけ
ODD = "知らない値"


def rows_in(doc):
    """写しの、物ごとの行 [(項目, 行を返す関数)]。"""
    for top, v in doc.items():
        if isinstance(v, list) and v and isinstance(v[0], dict):
            yield top, lambda d, top=top: d[top][0]
    uid = next(u for u, v in doc["works"].items() if len(v[3]) == 2)
    yield "works", lambda d: d["works"][uid]


def odd_ones(top):
    """道具の知らない値の足し方。作業の行は並びなので、行・名前の並び・手順の 3 か所。"""
    if top != "works":
        return {"行": lambda row: row.update(atarashii=ODD)}
    return {"行": lambda row: row.append(ODD), "名前の並び": lambda row: row[2].append(ODD), "手順": lambda row: row[3][0].append(ODD)}


def along(doc, top, row):
    """一緒に起きる、ほかの変更 {呼び名: 写しを直す関数}。同じ行の欄を 1 つずつ・行ごと新しくなる・同じ項目のほかの行が消える。"""
    out = {"無し": lambda d: None}
    if top == "works":
        out |= {f"名前 {i}": lambda d, i=i: row(d)[2].__setitem__(i, "別の名前") for i in range(4)}
        out |= {f"手順の欄 {i}": lambda d, i=i: row(d)[3][0].__setitem__(i, "2029-01-09" if i else "別の手順") for i in range(3)}
        out["別の行の領域"] = lambda d: next(v for v in d["works"].values() if v is not row(d))[2].__setitem__(0, "別の領域")
        out["行ごと新しくなる"] = lambda d: d["works"].update({"w-00000abc": d["works"].pop(next(k for k, v in d["works"].items() if v is row(d)))})
        return out
    for k, v in row(doc).items():
        new = v + 7 if isinstance(v, int) else "2029-01-09" if re.match(r"\d{4}-\d\d-", str(v)) else "2029-01" if re.match(r"\d{4}-\d\d$", str(v)) else {"uid": f"{top[0]}-00000abc"}.get(k, "別の値")
        out[f"欄 {k}"] = lambda d, k=k, new=new: row(d).__setitem__(k, new)
    if len(doc[top]) > 1:
        out["ほかの行が消える"] = lambda d: d[top].pop()
    return out


def claims(root):
    """差の行が「見せた」と数えた値のうち、行の字に無い物。"""
    a, b, names, *_ = PV._two(root, "2")
    leaves, called = PV._leaves(a, b, names)
    homes = {**PV._names_by(a), **PV._names_by(b)}
    look = {("cost", "amount"): lambda v: PV._yen(int(v)), ("milestones", "gate"): PV._gate_text, ("phases", "gate"): PV._gate_text, ("works", "pid"): lambda v: homes.get(v, v)}
    bad = []
    for x in (x for rows in PV.diff_of(root, "2").values() for x in rows if isinstance(x, PV._Line)):
        text = " ".join(x)
        for c in x.covers:
            for v in leaves.get(c, ()):
                if v and (PV.CLOSED.get(v, v) if c[0] == "closed" else look.get((c[0], c[-1]), str)(v)) not in text:
                    bad.append((c, v, text))
    return bad


@pytest.mark.parametrize("side", ["足された", "消えた"])
def test_14_M1_道具の知らない値は_ほかの変更と重なっても_差に出るか承認を止める(full, side):
    paths = [PV.copy_path(full, 1), PV.copy_path(full, 2)]
    texts = [p.read_text(encoding="utf-8") for p in paths]
    at_, n, lost, lies = paths[side == "足された"], 0, [], []
    seen = set()
    try:
        whole = yaml.safe_load(texts[side == "足された"])
        for top, row in rows_in(whole):
            for how, put in odd_ones(top).items():
                for beside, change in along(whole, top, row).items():
                    doc = copy.deepcopy(whole)
                    put(row(doc))
                    change(doc)
                    at_.write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
                    n += 1
                    seen.add(top)
                    if not any(ODD in cell for rows in PV.diff_of(full, "2").values() for x in rows for cell in x) and not PV.unsorted(full, "2"):
                        lost.append((top, how, beside))
                    lies += [(top, how, beside, x) for x in claims(full)]
    finally:
        for p, text in zip(paths, texts):
            p.write_text(text, encoding="utf-8")
    assert seen >= {"dates", "meetings", "risks", "works", "phases", "milestones", "staffing", "cost"} and n > 60
    assert lost == [] and lies == [], (lost, lies[:5])


# ---------------------------------------------------------------- 工数は、金額が一緒に動いても、社内の記録に理由を求める
def test_14_M2_工数の合計が変われば_金額が一緒に動いていても_社内の理由を求める(one, capsys):   # noqa: F811
    def half(e):
        e["method"].update(day_rate=e["method"]["day_rate"] * 2)
        for x in e["items"]:
            x["effort_days"] /= 2
        e["items"][1]["effort_days"] += 0.5
    edit(one, C.EST, half)
    propose(one)
    capsys.readouterr()
    assert not approve(one) and "工数の合計" in capsys.readouterr().out
    assert reason(one, "手間の見込みを直した") == 1 and approve(one) and not any("工数" in x or "手間の見込み" in x for x in sheet(one))
