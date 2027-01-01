"""版を上げて遅れを消せないこと・名前の直しを結ぶ記録・外す記録・知らせの黙り方（tools/plan_review.py）。4 回目のレビューの起こし方をそのまま試験にする。"""
import datetime as dt

import pytest

import phase_close as PC
import phase_report as PR
import plan_review as PV
import replan_case as C
from test_plan_review_cases import CUT, _put, _rename, edit, said, stone
from test_plan_review_judge import LATE, OVERDUE, PH, _rest, approve_change, clean, mark, results

D = dt.date.fromisoformat
MET, UNMET, UNKNOWN, OUT = PC.RESULTS
DESIGN = {"id": "PH-3", "name": "設計", "start": "2027-06", "end": "2027-08", "wbs": ["3"]}


@pytest.fixture
def one(tmp_path):
    return clean(C.make(tmp_path))


@pytest.fixture(scope="module")
def trial_(tmp_path_factory):
    root = C.make(tmp_path_factory.mktemp("trial"), approved=False)
    _put(root, "before")
    C.approve_first(root)
    return root, C.read(root, PV.FILE)


@pytest.fixture
def trial(trial_):
    root, record = trial_
    C.write(root, PV.FILE, record)
    _put(root, "before")
    return root


def late(root):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][1].update(status="未着手", actual_start="", actual_end=""))


def rows_of(root, rid):
    return {x[0]: x[1:] for x in PV.move_rows(root, rid)}


def version(root, on, rid="2", origin="新しい作業", **notes):
    """今の計画で版を上げ、足した作業の元（origin。値か、行を受けて値を返す関数）と理由を書いて、双方の承認まで進める。返すのは 2 つの承認の終了の値。"""
    assert PV.propose(root, trigger="変更", reason="別の件", today=D(on)) == 0
    C.origins(root, rid, origin)
    have = C.read(root, PV.FILE)["reviews"][-1]["notes"]
    have += [{"part": "日程", "item": x} for x in PV._stirred(PV.move_rows(root, rid)) if x not in {n["item"] for n in have}]      # 延びた作業の行は、元を書いた後に要ると分かる
    C.human(root, rid, contract_change="不要", alternatives=C.ALTERNATIVES, notes=[{**n, "why": notes.get("why", "")} for n in have])
    return [PV.approve(root, rid, side, "人", on) for side in ("受託側", "発注元")]


# ---------------------------------------------------------------- 版を上げるとき
@pytest.mark.parametrize("how, item", [("延ばす", "延びた作業"), ("消す", "消えた作業"), ("日を未定にする", "延びた作業"), ("残りを次へ足す", "延びた作業")])
def test_遅れた作業を延ばすか消して版を上げると_動きが必ず差に出て_理由が無ければ承認できない(one, how, item, capsys):
    late(one)
    change = {"延ばす": lambda p: p["wbs"]["items"][1].update(end="2027-08-31"), "消す": lambda p: p["wbs"]["items"].pop(1),
              "日を未定にする": lambda p: p["wbs"]["items"][1].update(end="未定"),
              "残りを次へ足す": lambda p: (p["wbs"]["items"][1].update(status="完了", actual_end="2027-05-28"), _rest(p))}[how]
    edit(one, C.PLAN, change)
    capsys.readouterr()
    assert version(one, "2027-07-30", origin=lambda x: [C.mark_in(one, 1, "要件定義", "要件 2")]) == [1, 1]
    assert item in capsys.readouterr().out
    rows = rows_of(one, "2")
    assert rows[item][1] == "1 件" and rows[item][2].startswith("要件定義 1 件")
    assert any(c == "PV1" and item in m for _, c, m in said(one, "2027-07-30"))
    assert PV.baseline(one)["version"] == 1                          # 基準は動いていない
    have = C.read(one, PV.FILE)["reviews"][-1]["notes"]
    C.human(one, "2", notes=[{**n, "why": "発注元と決めた"} for n in have])
    assert [PV.approve(one, "2", s, "人", "2027-07-30") for s in ("受託側", "発注元")] == [0, 0]


def test_動きが無ければ_0_件と変わらないを出し_理由を求めない(one):
    assert version(one, "2027-06-04") == [0, 0]
    assert rows_of(one, "2") == {"延びた作業": ["—", "0 件", "変わらない"], "消えた作業": ["—", "0 件", "変わらない"]}


def test_フェーズの終わりの動きは_同じ日の区切りの行が無いときだけ出す(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][2].update(end="2027-09-17"))       # 区切り（設計の承認）は 2027-08-27 のまま
    PV.propose(one, trigger="変更", reason="設計が延びた", today=D("2027-06-04"))
    assert rows_of(one, "2")["フェーズの終わり（設計）"] == ["2027-08-27", "2027-09-17", "3 週間遅らせる"]
    stone(one, 2, date="2027-09-17")                                                  # 区切りも同じ日だけ動かす
    PV.propose(one, rid="2", today=D("2027-06-04"))
    assert "フェーズの終わり（設計）" not in rows_of(one, "2") and rows_of(one, "2")["延びた作業"][1] == "1 件"
    stone(one, 2, date="2027-09-10")                                                  # 後の日だけが違う
    PV.propose(one, rid="2", today=D("2027-06-04"))
    assert "フェーズの終わり（設計）" in rows_of(one, "2")
    stone(one, 2, date="2027-09-17", name="設計の完了")                                # 前の日を持つ同じ区切りが無い
    PV.propose(one, rid="2", today=D("2027-06-04"))
    assert "フェーズの終わり（設計）" in rows_of(one, "2")


def test_少しずつ延ばして版を重ねても_始めの計画からの遅れが根拠に残る(one):
    late(one)
    for i, (on, end) in enumerate([("2027-06-04", "2027-06-11"), ("2027-06-25", "2027-07-02"), ("2027-07-16", "2027-07-23")], 2):
        edit(one, C.PLAN, lambda p: p["wbs"]["items"][1].update(end=end))
        assert version(one, on, str(i), why="回答を待った") == [0, 0]
    got = results(one, D("2027-07-30"))
    assert "始めの計画（第 1 版）からの遅れは 45 営業日" in got["予定と実績"][1]
    assert "始めの計画（第 1 版）からの遅れは 45 営業日" in PR._plan(one, PH, got, D("2027-07-30"))[0][2]


def test_始めの計画の作業に確かめられない物があれば_遅れの日数に添える(one):
    note = "（始めの計画の作業に、確かめられない物がある）"
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][2].update(end="2027-09-03"))
    assert version(one, "2027-06-04", why="設計が延びた") == [0, 0]
    got = results(one, D("2027-06-07"))
    assert "始めの計画（第 1 版）からの遅れは" in got["予定と実績"][1] and note not in got["予定と実績"][1]
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].pop(1))                 # 第 1 版にあった「要件 2」を消して、第 3 版を承認する
    assert version(one, "2027-06-08", "3", why="要件 1 にまとめた") == [0, 0]
    got = results(one, D("2027-06-09"))
    assert note in got["予定と実績"][1] and note in PR._plan(one, PH, got, D("2027-06-09"))[0][2]


def test_名前を直して結んだ作業は_版の差でも消えたことにしない(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][1].update(deliverable="要件の決め 2"))
    rows = PV.judge(one, D("2027-06-04"))
    PV.link(one, {mark([r for r in rows if r["approved"]], "要件 2"): [mark([r for r in rows if not r["approved"]], "要件の決め 2")]}, "PM", "2027-06-04")
    PV.propose(one, trigger="変更", reason="別の件", today=D("2027-06-04"))
    assert rows_of(one, "2")["消えた作業"][1] == "0 件"


# ---------------------------------------------------------------- 見直しを起こしたことは、結果を変えない
def test_見直しを起こしても_越えた遅れは満たさないのまま(one):
    late(one)
    day, was = D("2027-06-28"), results(one, D("2027-06-28"))["予定と実績"]
    assert was[0] == UNMET
    for trigger in ("リスクか課題", "遅れ"):
        PV.propose(one, trigger=trigger, reason="x", keep=True, today=day)
        assert results(one, day)["予定と実績"] == was


def test_検査の知らせを黙らせるのは_越えた項目を持つ遅れの見直しだけ(one):
    late(one)
    over = lambda day: [m for _, c, m in said(one, day) if c == "PV5"]   # noqa: E731
    PV.propose(one, trigger="リスクか課題", reason="関係ない", keep=True, today=D("2027-06-28"))
    assert any("要件定義" in m for m in over("2027-06-28"))
    PV.propose(one, trigger="遅れ", reason="要件 2 の遅れ", keep=True, today=D("2027-06-28"))
    assert over("2027-06-28") == [] and any("要件定義" in m for m in over("2027-07-13"))     # 2 週を過ぎたら、また知らせる
    stone(one, 3, date="2027-12-17")                                                          # 後から越えた区切りは、黙らせない
    assert any("実装の終わり" in m and "要件定義" not in m for m in over("2027-06-29"))


def test_線を越える前に起こした遅れの見直しは_後から越えた分を黙らせない(one):
    late(one)
    PV.propose(one, trigger="遅れ", reason="早めに起こした", keep=True, today=D("2027-05-28"))
    assert [m for _, c, m in said(one, "2027-06-11") if c == "PV5"]


# ---------------------------------------------------------------- 結ぶ記録
def _renamed(root, **fields):
    edit(root, C.PLAN, lambda p: p["wbs"]["items"][1].update(deliverable="要件の決め 2", **fields))
    rows = PV.judge(root, D("2027-06-04"))
    return mark([r for r in rows if r["approved"]], "要件 2"), mark([r for r in rows if not r["approved"]], "要件の決め 2")


def test_結んでも遅れは付いていく(one):
    a, b = _renamed(one, status="未着手", actual_start="", actual_end="", end="2027-08-31")
    assert PV.link(one, {a: [b]}, "PM", "2027-06-04") == 0
    r, why = results(one, D("2027-06-28"))["予定と実績"]
    assert r == UNMET and "要件定義 " in why


def test_雛形の空の欄がある原本にも_結んだ記録を足せる(one):
    """雛形は linked: [] と注記を持つ。欄が 2 つにならず、ほかの行も残る。"""
    path = one / PV.FILE
    path.write_text(path.read_text(encoding="utf-8") + "linked: []   # 任意\ndropped: []\n", encoding="utf-8")
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][1].update(deliverable="まとめ", end="2027-06-01"))
    (was,) = PV._unfound(one)
    new = next(r for r in PV.judge(one, D("2027-07-30")) if not r["approved"])
    assert PV.link(one, {was["mark"]: [new["mark"]]}, "PM", "2027-07-30") == 0
    assert path.read_text(encoding="utf-8").count("linked:") == 1 and [x["work"] for x in C.read(one, PV.FILE)["linked"]] == [was["mark"]]
    assert PV._unfound(one) == [] and C.read(one, PV.FILE)["dropped"] == []


def test_2_つに分けた作業は_全部が終わって初めて終わった物になる(one):
    def split(p):
        a = p["wbs"]["items"].pop(1)
        p["wbs"]["items"] += [{**a, "deliverable": "要件 2 前半"}, {**a, "deliverable": "要件 2 後半", "status": "未着手", "actual_start": "", "actual_end": ""}]
    edit(one, C.PLAN, split)
    rows = PV.judge(one, D("2027-06-04"))
    a = next(r["mark"] for r in rows if r["approved"] and r["name"] == "要件 2")
    assert PV.link(one, {a: [mark(rows, "要件 2 前半"), mark(rows, "要件 2 後半")]}, "PM", "2027-06-04") == 0
    kind = lambda day: next(r["kind"] for r in PV.judge(one, D(day)) if r["approved"] and r["mark"] == a)   # noqa: E731
    assert kind("2027-06-04") == OVERDUE
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][-1].update(status="完了", actual_end="2027-06-02"))
    assert kind("2027-06-04") == LATE                          # 遅い方の日で数える


@pytest.mark.parametrize("bad", ["知らない印", "ほかの作業と同じ名前の作業", "見つかっている作業", "人が無い", "日が無い"])
def test_結べない物は書かない(one, bad):
    a, b = _renamed(one)
    before = (one / PV.FILE).read_text(encoding="utf-8")
    other = mark(PV.judge(one, D("2027-06-04")), "設計")
    args = {"知らない印": ({a: ["abcdefabcdef"]}, "PM", "2027-06-04"), "ほかの作業と同じ名前の作業": ({a: [other]}, "PM", "2027-06-04"),
            "見つかっている作業": ({other: [b]}, "PM", "2027-06-04"), "人が無い": ({a: [b]}, "", "2027-06-04"), "日が無い": ({a: [b]}, "PM", "来週")}[bad]
    assert PV.link(one, *args) == 1 and (one / PV.FILE).read_text(encoding="utf-8") == before


def test_手で書いた欠けのある結びは使わず_知らせる(one):
    a, b = _renamed(one)
    C.write(one, PV.FILE, {**C.read(one, PV.FILE), "linked": [{"version": 1, "work": a, "to": [b], "by": "", "on": "2027-06-04"}]})
    assert results(one, D("2027-06-04"))["予定と実績"][0] == UNKNOWN and any("結んだ" in m for *_, m in said(one, code="PV1"))


def test_名前をまとめて直した案件は_候補を見てまとめて結べ_遅れは隠れない(trial, capsys):
    design = {**DESIGN, "gate": "spec/v1"}
    for lag, expected in ((0.0, MET), (0.3, UNMET)):
        _put(trial, "before", _rename(4), late=lag)
        pairs = PV.candidates(trial)
        assert len(pairs) == sum(r["approved"] and not r["now_phase"] for r in PV.judge(trial, CUT) if r["what"] == "作業") > 100
        assert all(b["name"].replace("（改）", "") == a["name"] for a, b in pairs)
        capsys.readouterr()
        PV.main(["check", "--all", "--root", str(trial), "--today", CUT.isoformat()])
        out = capsys.readouterr().out
        assert all(a["mark"] in out and b["mark"] in out for a, b in pairs) and "link --all" in out
        assert PV.main(["link", "--all", "--by", "PM", "--on", CUT.isoformat(), "--root", str(trial)]) == 0
        assert PC.review_results(trial, design, CUT)["予定と実績"][0] == expected
        C.write(trial, PV.FILE, {**C.read(trial, PV.FILE), "linked": []})


# ---------------------------------------------------------------- 外す記録
def _gone(root):
    late(root)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].pop(1))
    return mark([r for r in PV.judge(root, D("2027-06-04"))], "要件 2")


@pytest.mark.parametrize("decision, ok", [("承認", True), ("", False), ("保留", False), ("却下", False)])
def test_外せるのは_承認した変更の番号だけ(one, decision, ok):
    m = _gone(one)
    approve_change(one, decision=decision)
    assert PV.drop(one, [m], "ステアリング会議", "2027-06-04", change="CR-001") == (0 if ok else 1)
    assert PV.drop(one, [m], "ステアリング会議", "2027-06-04") == 1         # 番号の無い道は無い
    assert results(one, D("2027-06-04"))["予定と実績"][0] == (MET if ok else UNKNOWN)
    approve_change(one, decision="却下")                                  # 後から却下されたら、外したことにしない
    assert results(one, D("2027-06-04"))["予定と実績"][0] == UNKNOWN


def test_名前を変えて別のフェーズへ移した作業を外しても_増えた作業の件数が同じ根拠に出る(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"][1].update(deliverable="別の名前", phase="3", status="未着手", actual_start="", actual_end="", end="2027-08-20"))
    approve_change(one)
    assert PV.drop(one, [mark(PV.judge(one, D("2027-06-04")), "要件 2")], "PM", "2027-06-04", change="CR-001") == 0
    why = results(one, D("2027-06-04"))["予定と実績"][1]
    assert "外した" in why and "足した 1 件" in why


def test_外した記録は_前の版の分を使わない(one):
    edit(one, C.PLAN, lambda p: p["wbs"]["items"].append({**p["wbs"]["items"][1], "deliverable": "やめる要件"}))
    assert version(one, "2027-06-04", why="足した") == [0, 0]               # 第 2 版には「要件 2」も「やめる要件」もある
    m = _gone(one)
    approve_change(one)
    C.write(one, PV.FILE, {**C.read(one, PV.FILE), "dropped": [{"version": 1, "works": [m], "by": "PM", "on": "2027-05-10", "change": "CR-001"}]})
    assert results(one, D("2027-06-04"))["予定と実績"][0] == UNKNOWN


def test_フェーズでまとめて外せ_check_の_all_は全件を名前と印で出す(tmp_path, capsys):
    root = C.make(tmp_path, approved=False)
    edit(root, C.PLAN, lambda p: p["wbs"]["items"].extend({**p["wbs"]["items"][0], "deliverable": f"部品 {i}"} for i in range(40)))
    C.approve_first(root)
    edit(root, C.PLAN, lambda p: p["wbs"].update(items=p["wbs"]["items"][:4]))
    capsys.readouterr()
    PV.main(["check", "--root", str(root), "--today", "2027-06-04"])
    short = capsys.readouterr().out
    assert "ほか" in short and "check --all" in short                      # 省いたことと、全件の出し方
    PV.main(["check", "--all", "--root", str(root), "--today", "2027-06-04"])
    out = capsys.readouterr().out
    assert all(f"部品 {i}" in out for i in range(40)) and out.count("  印 ") == 40
    approve_change(root)
    cmd = ["drop", "--phase", "要件定義", "--change", "CR-001", "--by", "会議", "--on", "2027-06-04", "--root", str(root)]
    assert PV.main(cmd) == 0 and len(C.read(root, PV.FILE)["dropped"][0]["works"]) == 40


def test_任せている間は_結ぶ記録も道具が断る(one, monkeypatch):
    a, b = _renamed(one)
    before = (one / PV.FILE).read_text(encoding="utf-8")
    monkeypatch.setattr(PV.LA, "unattended", lambda root: True)
    assert PV.main(["link", "--work", a, "--to", b, "--by", "PM", "--on", "2027-06-04", "--root", str(one)]) == 1
    assert (one / PV.FILE).read_text(encoding="utf-8") == before


# ---------------------------------------------------------------- お試し案件の計画で、レビューの起こし方をそのまま起こす
def _design(root):
    got = PC.review_results(root, DESIGN, CUT)
    return got["予定と実績"], PR._plan(root, DESIGN, got, CUT)[0]


def _works(items, phase="3"):
    return [x for r in items if str(r["phase"]) == phase for x in (r["steps"] or [r]) if x["end"] <= CUT.isoformat()]


def test_予定どおり終わったお試し案件は満たし_完了の印だけにすると未確認になる(trial):
    assert _design(trial)[0][0] == MET and _design(trial)[1][1] == "0 営業日"
    n = []

    def bare(p):
        rows = _works(p["wbs"]["items"])
        for x in rows[:len(rows) * 3 // 10]:
            x.pop("actual_end")
            n.append(x)
    edit(trial, C.PLAN, bare)
    (r, why), said_ = _design(trial)
    assert r == UNKNOWN and f"{len(n)} 件" in why and f"{len(n)} 件" in said_[2] and said_[1] == "—"


def test_済んだ記録の無い区切りと_日を未定にした区切り(trial):
    at = next(i for i, m in enumerate(C.read(trial, C.PLAN)["milestones"]) if m["name"] == "設計の承認")
    stone(trial, at, actual="")
    assert _design(trial)[0][0] == UNMET and "22 営業日" in _design(trial)[1][1]      # 2027-08-27 から、祝日 2 日を除く
    for value in ("未定", ""):
        _put(trial, "before")
        for name in ("受入の承認", "稼働"):
            stone(trial, next(i for i, m in enumerate(C.read(trial, C.PLAN)["milestones"]) if m["name"] == name), date=value)
        (r, why), _ = _design(trial)
        assert r == UNKNOWN and "受入の承認" in why and "稼働" in why


def test_終わらない分を名前を残して次へ送ると_作業の条件と予定と実績の両方に件数が出る(trial):
    n = []

    def rest(p):
        mine = [r for r in p["wbs"]["items"] if str(r["phase"]) == "3" and r["end"] <= CUT.isoformat()]
        for r in mine[:len(mine) * 3 // 10]:
            new = {**r, "deliverable": f"{r['deliverable']}（残り）", "phase": "4", "start": "2027-10-01", "end": "2027-10-29", "status": "未着手",
                   "steps": [{"step": s["step"], "start": "2027-10-01", "end": "2027-10-29", "status": "未着手"} for s in r["steps"]]}
            n.extend(new["steps"] or [new])
            p["wbs"]["items"].append(new)
    edit(trial, C.PLAN, rest)
    plan = C.read(trial, C.PLAN)
    got = PC.assess(trial, plan, next(p for p in plan["master_schedule"]["phases"] if p["id"] == "PH-3"), today=CUT)["results"]
    for key in ("予定と実績", "WBS"):
        assert got[key][0] == UNKNOWN and f"{len(n)} 件" in got[key][1], key


def test_遅れた_3_割を延ばして版を上げると_差に件数が出て_理由が無ければ承認できない(trial):
    n = []

    def longer(p):
        rows = _works(p["wbs"]["items"])
        for x in rows[:len(rows) * 3 // 10]:
            x.update(status="未着手", actual_end="", end="2027-10-29")
            n.append(x)
    edit(trial, C.PLAN, longer)
    assert _design(trial)[0][0] == UNMET
    assert version(trial, "2027-09-30") == [1, 1]
    assert rows_of(trial, "2")["延びた作業"][1] == f"{len(n)} 件" and "フェーズの終わり（設計）" in rows_of(trial, "2")
    PV.copy_path(trial, 2).rename(trial / "v2.old.yaml")
