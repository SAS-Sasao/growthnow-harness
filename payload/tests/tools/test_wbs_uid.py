"""作業の行と大日程のフェーズの、変わらない印 uid を振る（tools/wbs_uid.py）。

- 空の行だけに振る。ほかの行・注記・並び・改行の形は 1 字も変えない
- 一度使った印は、行を消しても使い回さない（計画の版の写しと、見直しの記録に残る印も見る）
- 見直しを始めていない案件には、何も書かない
- WBS を作る・直すほかの道具は、uid を落とさず、写して重ねない
"""
import datetime as dt
import re

import pytest
import yaml
from openpyxl import load_workbook

import plan_review as PV
import replan_case as C
import test_wbs_catalog as TC
import test_wbs_phases as TP
import test_wbs_sync as TS
import wbs_phases as P
import wbs_plan as W
import wbs_sheet as WS
import wbs_sync as S
import wbs_uid as U
from test_render import make

WORK, PHASE = re.compile(r"w-[0-9a-f]{8}"), re.compile(r"p-[0-9a-f]{8}")
TEXT = """\
# 始めの注記
meta: {title: PJ 計画}
master_schedule:
  phases:
    - {id: PH-1, name: 設計, start: "2027-06", end: "2027-08", wbs: ["1"]}   # 1 行の書き方
    - id: PH-2
      name: 実装
      wbs: ['2']
schedule:
  - {wbs: "1", task: 設計}
wbs:
  reviewer: SH-01
  items:
    # 人が書いた行
    - {phase: "1", task: 受注, deliverable: '受注, {画面}', steps: [作成, {step: レビュー, end: 2027-07-01}]}   # 後ろの注記
    - key: req:x
      phase: "1"
      # 中の注記
      task: 出荷
      deliverable: |
        出荷の
        画面
      steps:
        - 作成
    - {phase: "2", task: 印が先にある, uid: w-0000000a}

    - {phase: "2", task: 印が空, uid: , start: 2027-08-01}
    - {
        phase: "2",
        task: 折り返した行,
      }
    - uid:
      phase: "2"
      task: 印が空で複数行
risks: []   # 終わりの注記
"""


def _put(root, text=TEXT, started=True):
    p = root / C.PLAN
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(text.encode())
    if started:
        C.write(root, PV.FILE, {"reviews": []})
    return p


def _rows(root):
    d = yaml.safe_load((root / C.PLAN).read_text(encoding="utf-8"))
    return d["wbs"]["items"], d["master_schedule"]["phases"]


def _bare(rows):
    return [{k: v for k, v in r.items() if k != "uid"} for r in rows]


@pytest.mark.parametrize("nl", ["\n", "\r\n"], ids=["LF", "CRLF"])
def test_空の行だけに振り_ほかの字は変えない(tmp_path, nl):
    p = _put(tmp_path, TEXT.replace("\n", nl))
    before = p.read_bytes().decode()
    was = [_bare(x) for x in _rows(tmp_path)]
    assert len(U.stamp(tmp_path)) == 7                                             # 作業 5 件とフェーズ 2 件
    after = p.read_bytes().decode()
    items, phases = _rows(tmp_path)
    assert [_bare(items), _bare(phases)] == was
    assert all(WORK.fullmatch(x["uid"]) for x in items) and all(PHASE.fullmatch(x["uid"]) for x in phases)
    assert len({x["uid"] for x in items + phases}) == 8 and items[2]["uid"] == "w-0000000a"
    mark = r"uid: [wp]-(?!0000000a)[0-9a-f]{8}"                                      # 足した字だけを除けば、元の字に戻る
    gone = after.replace("uid: " + items[3]["uid"] + ",", "uid: ,").replace("- uid: " + items[5]["uid"], "- uid:")   # 空の欄を埋めた 2 行
    gone = re.sub(", " + mark, "", re.sub(rf"(?m)^ +{mark}\r?\n", "", gone))
    assert gone == before
    assert after.count("\r\n") == (after.count("\n") if nl == "\r\n" else 0)
    for note in ("# 始めの注記", "# 1 行の書き方", "# 人が書いた行", "# 後ろの注記", "# 中の注記", "# 終わりの注記"):
        assert after.count(note) == 1


def test_二度目は_1_字も書かない(tmp_path):
    p = _put(tmp_path)
    U.stamp(tmp_path)
    text, at = p.read_bytes(), p.stat().st_mtime_ns
    assert U.stamp(tmp_path) == [] and (p.read_bytes(), p.stat().st_mtime_ns) == (text, at)


def test_見直しを始めていない案件には_何も書かない(tmp_path):
    p = _put(tmp_path, started=False)
    before = p.read_bytes()
    assert not U.started(tmp_path) and U.keep(tmp_path) == [] and p.read_bytes() == before


def test_使った印は_写しと記録に残る物も避ける(tmp_path, monkeypatch):
    _put(tmp_path)
    C.write(tmp_path, "docs/00-project/plan-baselines/v1.yaml", {"version": 1, "works": {"w-00000001": []}})
    C.write(tmp_path, PV.FILE, {"reviews": [], "dropped": [{"works": ["w-00000002"]}]})
    draw = iter([1, 2, 10, 3, 3, *range(4, 99)])                                   # くじが、使った印と同じ値を出しても
    monkeypatch.setattr(U, "_draw", lambda: f"{next(draw):08x}")
    U.stamp(tmp_path)
    used = [x["uid"] for rows in _rows(tmp_path) for x in rows]
    assert len(set(used)) == 8 and not {"w-00000001", "w-00000002"} & set(used)


def test_書いた後に読み直して_ほかが変わっていれば_書かない(tmp_path, monkeypatch):
    p = _put(tmp_path)
    before = p.read_bytes()
    real = U._insert
    monkeypatch.setattr(U, "_insert", lambda *a: real(*a).replace("受注", "受注者"))
    with pytest.raises(ValueError, match="uid"):
        U.stamp(tmp_path)
    assert p.read_bytes() == before


def test_重なった印は_どの行かを言う(tmp_path):
    row = '    - {phase: "1", task: %s, deliverable: 画面, uid: w-00000001}\n'
    _put(tmp_path, "wbs:\n  items:\n" + row % "受注" + row % "写した受注")
    (said,) = U.doubles(yaml.safe_load((tmp_path / C.PLAN).read_text(encoding="utf-8")))
    assert all(w in said for w in ("w-00000001", "受注", "写した受注"))


# ---------------------------------------------------------------- 命令
def test_init_と_propose_が_空の行に振る(tmp_path):
    root = C.make(tmp_path, approved=False)
    plan = C.read(root, C.PLAN)
    for x in plan["wbs"]["items"] + plan["master_schedule"]["phases"]:
        x.pop("uid", None)
    C.write(root, C.PLAN, plan)
    assert PV.init(root) == 0                                                       # 記録がもうあっても、空の行には振る
    items, phases = _rows(root)
    assert all(WORK.fullmatch(x["uid"]) for x in items) and all(PHASE.fullmatch(x["uid"]) for x in phases)
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"].append({k: v for k, v in plan["wbs"]["items"][0].items() if k != "uid"})
    C.write(root, C.PLAN, plan)
    assert PV.propose(root, trigger="契約", reason="始めの計画", today=C.REQ_END) == 0
    assert set(PV.copy_of(root, 1)["works"]) == {x["uid"] for x in _rows(root)[0]} and len(_rows(root)[0]) == len(items) + 1


def test_重なった印のある計画から_写しは取れない(tmp_path, capsys):
    root = C.make(tmp_path)
    plan = C.read(root, C.PLAN)
    plan["wbs"]["items"].append({**plan["wbs"]["items"][0], "task": "写した行"})
    C.write(root, C.PLAN, plan)
    text = (root / C.PLAN).read_bytes()
    assert PV.propose(root, trigger="変更", reason="足した", today=C.RAISED) == 1
    assert "写した行" in capsys.readouterr().out and (root / C.PLAN).read_bytes() == text
    assert not PV.copy_of(root, 2) and "PV11" in {c for lv, c, _ in PV.check(root, C.RAISED) if lv == "error"}


# ---------------------------------------------------------------- WBS を作る・直すほかの道具
def _start(root):
    """見直しを始めた案件にする（印も振る）。"""
    C.write(root, PV.FILE, {"reviews": []})
    U.stamp(root)
    return {r["key"]: r["uid"] for r in _plan(root) if r.get("key")}


def _plan(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))["wbs"]["items"]


def _full(rows):
    uids = [r.get("uid") for r in rows]
    return all(uids) and len(set(uids)) == len(uids)


def test_目録から起こす道具は_key_を直した行の印を引き継ぎ_足した行に新しい印を振る(tmp_path):
    root = TC._root(tmp_path)
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    was = _start(root)
    p = root / W.PLAN
    p.write_text(re.sub(r"key: '?mig:DOC-P06'?,", "key: mig:P06,", p.read_text(encoding="utf-8")), encoding="utf-8")
    assert W.main(["from-catalog", "--root", str(root), "--write"]) == 0
    assert {r["key"]: r["uid"] for r in _plan(root) if r.get("key")} == was
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    now = {r["key"]: r["uid"] for r in _plan(root) if r.get("key")}
    assert _full(_plan(root)) and len(now) > len(was)
    assert all(now[k] == was[k] for k in now.keys() & was.keys())                   # key が同じ行は、置き換えても同じ印
    assert not {now[k] for k in now.keys() - was.keys()} & set(was.values())        # 新しい key の行は、新しい印


def test_仮の行を設計の行で置き換えても_key_が同じなら印を引き継ぐ(tmp_path):
    from test_wbs_plan import _case
    root = _case(tmp_path)
    assert W.main(["from-requirements", "--root", str(root), "--write"]) == 0        # 要件の段で起こした仮の行
    was, draft = _start(root), {r["key"]: r for r in _plan(root) if r.get("key")}
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    now = {r["key"]: r for r in _plan(root) if r.get("key")}
    assert now["impl:FN-001"]["task"] != draft["impl:FN-001"]["task"]                 # 置き換わった
    assert all(now[k]["uid"] == was[k] for k in now.keys() & was.keys()) and _full(_plan(root))


def test_消した後に同じ_key_で足し直された行は_新しい印を持つ(tmp_path):
    from test_wbs_plan import _case
    root = _case(tmp_path)
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    was = _start(root)
    p = root / W.PLAN
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    gone = next(r for r in d["wbs"]["items"] if str(r.get("key", "")).startswith("impl:"))
    d["wbs"]["items"].remove(gone)
    p.write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    C.write(root, PV.FILE, {"reviews": [], "dropped": [{"works": [gone["uid"]]}]})
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    back = next(r for r in _plan(root) if r.get("key") == gone["key"])
    assert back["uid"] and back["uid"] not in was.values()


def test_見直しを始めていない案件の_WBS_には_印を足さない(tmp_path):
    from test_wbs_plan import _case
    root = _case(tmp_path)
    assert W.main(["from-design", "--root", str(root), "--write"]) == 0
    assert "uid" not in (root / W.PLAN).read_text(encoding="utf-8")


def test_Excel_の読み戻しは_印を保ち_足した行に新しい印を振る(tmp_path):
    root = TS._case(tmp_path)
    _start(root)
    was = [r["uid"] for r in _plan(root)]
    path = TS._excel(root)
    wb = load_workbook(path)
    assert not any("w-" in str(c.value or "") or str(c.value) == "uid" for ws in wb for row in ws.iter_rows() for c in row)   # 本に印は出さない
    ws = wb["要件定義"]
    ws.cell(TS._row(ws, "要件の整理", "作成"), WS.C["status"], value="完了")
    n = ws.max_row + 1
    for k, v in (("L2", "共通"), ("L3", "共通"), ("L4", "会議"), ("L5", "議事録の型"), ("L6", "作成")):
        ws.cell(n, WS.C[k], value=v)
    wb.save(path)
    assert S.run(root, True) == 0
    rows = _plan(root)
    assert [r["uid"] for r in rows][:3] == was and len(rows) == 4 and _full(rows) and not rows[3].get("key")


def test_段の切り直しは_行の印を保ち_分けたフェーズの印を重ねない(tmp_path):
    plan = TP.PLAN.replace("  phases:\n", "  phases:\n    - {id: PH-1, name: 提案, start: \"2027-02\", end: \"2027-02\", wbs: [\"9\"]}\n", 1)
    root = make(tmp_path, {W.PLAN: plan, "docs/01-requirements/04-plan/test-plan.yaml": TP.TEST_PLAN, "docs/01-requirements/04-plan/estimate.yaml": TP.ESTIMATE})
    _start(root)
    load = lambda: yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))   # noqa: E731
    was, old = [r["uid"] for r in _plan(root)], {p["name"]: p["uid"] for p in load()["master_schedule"]["phases"]}
    assert P.run(root, True, TP.PHASES) == 0
    now = load()["master_schedule"]["phases"]
    assert [r["uid"] for r in _plan(root)] == was and _full(now) and len(now) > len(old)
    for p in now:
        if p["name"] in ("基本設計", "詳細設計"):                                   # 分けた段は、どちらも前の段と別の物
            assert p["uid"] not in old.values()
        elif p["name"] in old:
            assert p["uid"] == old[p["name"]]


def _bundled(tmp_path):
    """設計を束ねた計画（wbs_plan.py phases で分ける前）。"""
    return make(tmp_path, {W.PLAN: TP.PLAN, "docs/01-requirements/04-plan/test-plan.yaml": TP.TEST_PLAN, "docs/01-requirements/04-plan/estimate.yaml": TP.ESTIMATE})


def _master(root):
    return yaml.safe_load((root / W.PLAN).read_text(encoding="utf-8"))["master_schedule"]["phases"]


def test_段の切り直しは_無くなったフェーズの行き先を自分で書き_人は何も書かずに次の案を起こせる(tmp_path, capsys):
    root = _bundled(tmp_path)
    C.write(root, C.FR, C.scope_of(1, 1))
    _start(root)
    C.approve_first(root)
    old = {p["name"]: p["uid"] for p in _master(root)}
    assert P.run(root, True, TP.PHASES) == 0
    now = {p["name"]: p["uid"] for p in _master(root)}
    gone = {n: u for n, u in old.items() if u not in now.values()}
    rows = C.read(root, PV.FILE)["moved_phases"]
    assert gone and {x["uid"]: x["name"] for x in rows} == {u: n for n, u in gone.items()} and all(x["version"] == 1 for x in rows)
    assert all(len(x["to"]) > 1 and set(x["to"]) <= set(now.values()) - set(old.values()) for x in rows)
    assert all(WORK.fullmatch(r["uid"]) for r in _plan(root)) and all(PHASE.fullmatch(u) for u in now.values())
    found = {c for lv, c, _ in PV.check(root, dt.date(2027, 6, 1))}
    assert not {"PV11", "PV13", "PV13.小"} & found
    capsys.readouterr()
    assert PV.propose(root, trigger="変更", reason="段を分けた", today=dt.date(2027, 6, 1)) == 0
    assert C.read(root, PV.FILE)["moved_phases"] == rows and PV.unsourced(root, "2") == []
    assert any(x[0] == "分けたフェーズと行き先" for x in PV.move_rows(root, "2"))


@pytest.mark.parametrize("started", [False, True], ids=["見直しを始めていない", "始めの承認の前"])
def test_承認した計画が無ければ_段の切り直しは今までどおり通り_行き先も書かない(tmp_path, started):
    root = _bundled(tmp_path)
    if started:
        _start(root)
    was = (root / PV.FILE).read_bytes() if started else None
    assert P.run(root, True, TP.PHASES) == 0
    assert ((root / PV.FILE).read_bytes() if started else None) == was
    assert all(bool(p.get("uid")) == started for p in _master(root))


def test_行を足す道具は_見直しを始めた案件の_落ちたフェーズの印を_黙って振らない(tmp_path):
    root = C.make(tmp_path)
    plan = C.read(root, C.PLAN)
    plan["master_schedule"]["phases"][1].pop("uid")
    plan["wbs"]["items"][0].pop("uid")
    C.write(root, C.PLAN, plan)
    assert len(U.keep(root)) == 1
    plan = C.read(root, C.PLAN)
    assert not plan["master_schedule"]["phases"][1].get("uid") and WORK.fullmatch(plan["wbs"]["items"][0]["uid"])


def test_1_行に_uid_が_2_つあれば_言って止める(tmp_path):
    p = _put(tmp_path, TEXT.replace("task: 印が先にある, uid: w-0000000a", "task: 印が先にある, uid: w-0000000a, uid: w-0000000b"))
    text = p.read_bytes()
    with pytest.raises(ValueError, match="印が先にある.*2 つ"):
        U.stamp(tmp_path)
    assert p.read_bytes() == text


def test_別名で書いた行は_どの行かを言って止める(tmp_path):
    p = _put(tmp_path, TEXT.replace("    - {phase: \"2\", task: 印が先にある, uid: w-0000000a}\n", "    - &a {phase: \"2\", task: 元の行}\n    - *a\n"))
    text = p.read_bytes()
    with pytest.raises(ValueError, match="別名.*元の行"):
        U.stamp(tmp_path)
    assert p.read_bytes() == text


def test_差の_1_枚にも_発注元が読む文にも_印を出さない(tmp_path):
    from test_plan_review_sheet import DOC
    root = C.sample(tmp_path)
    data = {"plan-reviews": C.read(root, PV.FILE)}
    assert PV.build(data, DOC, tmp_path / "out.xlsx", "2027-05-31", "2", "販売管理（架空）", root=root) == []
    words = " ".join(str(c.value) for ws in load_workbook(tmp_path / "out.xlsx") for r in ws.iter_rows() for c in r if c.value)
    said = " ".join(PV.weigh(root, C.RAISED, "PH-3")["unknown"] + PV.weigh(root, C.RAISED, "PH-3")["works"]["said"])
    assert words and not re.search(r"\b[wp]-[0-9a-f]{8}\b|uid", words + said)


def test_PJ_計画書の元にも_印を渡さない(tmp_path):
    """大日程のフェーズは、計画書の HTML で項目の全部が出る。"""
    import render
    plan = tmp_path / U.PLAN
    plan.parent.mkdir(parents=True)
    plan.write_text("master_schedule:\n  phases:\n    - {id: PH-1, name: 要件定義, uid: p-0a1b2c3d}\nwbs:\n  items:\n    - {phase: '1', deliverable: 決まり, uid: w-0a1b2c3d}\n", encoding="utf-8")
    doc = render.sources(tmp_path)[U.PLAN]
    assert doc == {"master_schedule": {"phases": [{"id": "PH-1", "name": "要件定義"}]}, "wbs": {"items": [{"phase": "1", "deliverable": "決まり"}]}}
    html = render.body_html(U.PLAN, doc)
    assert "要件定義" in html and "0a1b2c3d" not in html and "変わらない印" not in html


def test_大日程に番号の無い工程は_同じ計画の中の同じ名前のフェーズに入れる():
    """大日程のフェーズが工程の下の段の番号（11.4）だけを指す計画。番号で結べる工程は、番号が勝つ。"""
    plan = {"schedule": [{"wbs": "10", "task": "移行"}, {"wbs": "11", "task": "切り替え"}, {"wbs": "12", "task": "保守"}],
            "master_schedule": {"phases": [{"uid": "p-a", "id": "PH-1", "name": "切り替え", "wbs": ["11.4"]}, {"uid": "p-b", "id": "PH-2", "name": "移行", "wbs": ["12"]}]},
            "wbs": {"items": [{"uid": f"w-{n}", "phase": n, "deliverable": "物", "start": "2027-06-01", "end": "2027-06-04", "steps": []} for n in ("10", "11", "12")]}}
    assert {r["uid"]: (r["pid"], r["phase"]) for r in PV.plan_rows(plan)} == {"w-10": ("p-b", "移行"), "w-11": ("p-a", "切り替え"), "w-12": ("p-b", "移行")}
    plan["master_schedule"]["phases"].pop(0)
    assert next(r["pid"] for r in PV.plan_rows(plan) if r["uid"] == "w-11") == "/切り替え"
