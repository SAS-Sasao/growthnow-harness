"""テストの証跡から「OK」と「済み」を出す条件（tools/evidence_book.py・tools/stage_report.py・tools/phase_close.py）。

方法は決定表（方法の台帳 MT-TS-03）: 条件の全部の組み合わせを機械で作り、そろっていない組み合わせが OK になる形が 0 であることを見る。
答え（want）は、ここに書いた決まりだけから出す。判定の道具の関数は答えに使わない。
"""
import itertools
import json
import pathlib

import pytest
import yaml

import evidence_book as EB
import evidence_capture as EC
import phase_close as PC
import stage_report as SR
import test_evidence_book as TE
from test_evidence_book import clock  # noqa: F401  時計を見本の日付に合わせる

XT = "docs/02-design/06-tests/external-tests.yaml"
STEP, WHERE = 2, "order_no = 'J0000001'"
NEED = [{"step": STEP, "db": [{"table": "order_header", "where": WHERE}], "log": True}]
GOOD = "ある"
# 条件ごとの値。はじめの 3 つ（ある・無い・食い違う）は全部の組み合わせ、後ろの形は 1 つずつと 2 つずつで見る
FACTORS = {
    "記録": [GOOD, "無い", "食い違う", "始めの行だけ", "飛ばした"],
    "控え": [GOOD, "無い", "食い違う", "回の控えが無い", "回の控えが違う"],
    "版": [GOOD, "無い", "食い違う", "版が番号でない", "仕様の版が無い", "仕様の版が番号でない", "時差が無い"],
    "画面の写し": [GOOD, "無い", "食い違う", "ファイルが無い", "別の手順の名前", "控えが無い", "開けない"],
    "ログ": [GOOD, "無い", "食い違う", "0 行", "ファイルが無い"],
    "DB の前後": [GOOD, "無い", "食い違う", "前が無い", "後が無い", "別の表", "別の条件", "上限で切れた"],
    "人の判定": [GOOD, "無い", "食い違う", "NG", "決まった値でない"],
}
NG_RESULTS = {"食い違う", "NG"}   # 同じ期待値に NG と OK の両方・NG だけ


def _db(**over) -> dict:
    t = {"table": "order_header", "where": WHERE, "key": ["order_no"], "before": [], "after": [{"order_no": "J0000001", "status": "確定"}]}
    return {"tables": [{k: v for k, v in (t | over).items() if v is not None}]}


@pytest.fixture(scope="module")
def world(tmp_path_factory):
    """IT-01 P1 の手順 2 に、画面・ログ・DB の前後を求める案件。使うファイルを先に全部置き、組み合わせごとに回の頭と記録だけを書き直す。"""
    root = TE.data_project(tmp_path_factory.mktemp("gate"), evidence=NEED)
    d = root / "out/evidence/order"
    d.mkdir(parents=True)
    for n in ("S01", "S02", "S03", "E1"):
        TE.png(d / f"IT-01_P01_{n}.png", 32, 20)
    TE.png(d / "IT-01_P01_S01_別.png", 32, 20)
    (d / "IT-01_P01_S02_壊れ.png").write_bytes(b"")
    (d / "IT-01_P01_S02.log").write_text("api | POST /orders 201\n", encoding="utf-8")
    (d / "IT-01_P01_S02_空.log").write_text("", encoding="utf-8")
    for name, over in {"": {}, "_前が無い": {"before": None}, "_後が無い": {"after": None}, "_別の表": {"table": "shipping_order"},
                       "_別の条件": {"where": "order_no = 'J9999999'"}, "_上限で切れた": {"truncated": True}}.items():
        (d / f"IT-01_P01_S02{name}.db.json").write_text(json.dumps(_db(**over), ensure_ascii=False), encoding="utf-8")
    spec = EB.load_spec(root)
    return root, d, spec, EC.spec_sha(*EC.spec_pattern(root, "IT-01", "P1")), {p.name: EC.sha256(p) for p in d.iterdir()}


def _verdict(world, **st) -> str:
    root, d, spec, spec_sha, sums = world
    st = {k: GOOD for k in FACTORS} | st
    meta = dict(TE.RUN)
    meta |= {"版が番号でない": {"commit": "unknown"}, "仕様の版が番号でない": {"spec_tag": "最新"}, "時差が無い": {"started": "2028-02-15T10:00:00"}}.get(st["版"], {})
    drop = {"無い": "commit", "仕様の版が無い": "spec_tag"}.get(st["版"])
    meta = {k: v for k, v in meta.items() if k != drop}
    recs = TE._p1_only(TE.good_records())
    recs[1]["image"] = "IT-01_P01_S02.png"
    r = recs[1] | {"log": "IT-01_P01_S02.log", "db": "IT-01_P01_S02.db.json"}
    pic, log, db = st["画面の写し"], st["ログ"], st["DB の前後"]
    r["image"] = {"無い": None, "ファイルが無い": "IT-01_P01_S02_無.png", "別の手順の名前": "IT-01_P01_S01_別.png", "開けない": "IT-01_P01_S02_壊れ.png"}.get(pic, r["image"])
    r["log"] = {"無い": None, "0 行": "IT-01_P01_S02_空.log", "ファイルが無い": "IT-01_P01_S02_無.log"}.get(log, r["log"])
    r["db"] = None if db == "無い" else r["db"] if db in (GOOD, "食い違う") else f"IT-01_P01_S02_{db}.db.json"
    recs[1] = {k: v for k, v in r.items() if v is not None}
    for x in recs:
        x["sha256"] = {f: sums.get(f, "0" * 64) for k in ("image", "log", "db") if (f := x.get(k))}
    wrong = {"image": pic == "食い違う", "log": log == "食い違う", "db": db == "食い違う"}
    recs[1]["sha256"] = {f: "0" * 64 if any(wrong[k] and recs[1].get(k) == f for k in wrong) else h for f, h in recs[1]["sha256"].items()
                         if not (pic == "控えが無い" and f == recs[1].get("image"))}
    said = st["人の判定"]
    last = recs[-1]
    if said == "無い":
        recs.pop()
    elif said == "食い違う":
        recs.insert(-1, dict(last, result="NG"))
    elif said != GOOD:
        recs[-1] = dict(last, result="NG" if said == "NG" else "合格")
    step = st["記録"]
    begin = {"kind": "begin", "it": "IT-01", "pattern": "P1", "no": STEP, "at": recs[1]["at"]}
    if step == "無い":
        recs.pop(1)
    elif step == "食い違う":
        recs[1]["action"] = "仕様に無い操作をする"
    elif step == "始めの行だけ":
        recs[1] = begin
    elif step == "飛ばした":
        recs[1] = {k: v for k, v in recs[1].items() if k not in ("image", "log", "db", "sha256")} | {"skipped": "Skipped: 環境が無い"}
    other = dict(meta, commit="fffffff") if st["版"] == "食い違う" else meta   # 記録を取った後に、回の頭を別の版へ差し替えた
    for x in recs:
        x |= {"run_sha": EC.run_sha(other), "spec_sha": spec_sha}
        seal = st["控え"]
        if seal == "無い":
            x.pop("spec_sha")
        elif seal == "食い違う":
            x["spec_sha"] = "0" * 16
        elif seal == "回の控えが無い":
            x.pop("run_sha")
        elif seal == "回の控えが違う":
            x["run_sha"] = "0" * 16
    (d / "run.json").write_text(json.dumps(meta, ensure_ascii=False), encoding="utf-8")
    (d / "results.jsonl").write_text("".join(json.dumps(x, ensure_ascii=False) + "\n" for x in recs), encoding="utf-8")
    return EB.results(root, spec, EB.load_runs(root / EB.EVIDENCE))[("IT-01", "P1")]["verdict"]


def _want(st: dict) -> set[str]:
    """答え: 全部そろえば OK。人の判定が NG なら NG。ほかは未実施。"""
    if all(v == GOOD for v in st.values()):
        return {"OK"}
    return {"NG"} if st["人の判定"] in NG_RESULTS else {"未実施"}


def test_条件の全部の組み合わせで_そろっていない物が_OK_になる形は_0(world):
    """7 つの条件 × ある・無い・食い違う = 2,187 通り。"""
    wrong, n = [], 0
    for vs in itertools.product(*(v[:3] for v in FACTORS.values())):
        st = dict(zip(FACTORS, vs))
        n += 1
        if (got := _verdict(world, **st)) not in _want(st):
            wrong.append((st, got))
    assert n == 3 ** 7 and wrong == [], (len(wrong), wrong[:5])


def test_条件の細かい形を_1_つずつと_2_つずつ崩しても_OK_にならない(world):
    bad = [(k, v) for k, vs in FACTORS.items() for v in vs[1:]]
    cases = [dict([a]) for a in bad] + [dict([a, b]) for a, b in itertools.combinations(bad, 2) if a[0] != b[0]]
    full = lambda st: {k: GOOD for k in FACTORS} | st   # noqa: E731
    wrong = [(st, got) for st in cases if (got := _verdict(world, **st)) not in _want(full(st))]
    assert len(cases) > 400 and wrong == [], (len(wrong), wrong[:8])


def test_求めていないログと_DB_は_無くても_OK_だが_あって食い違えば_OK_にしない(tmp_path):
    """条件の要らない物は「無い」で止めない。付いている物が壊れていれば、何を見た記録か分からないので止める。"""
    got = {}
    for name, broken in {"無い": None, "ある": False, "食い違う": True}.items():
        root = TE.project(tmp_path / name)
        recs = TE._p1_only(TE.good_records())
        if broken is not None:
            recs[0]["log"] = "IT-01_P01_S01.log"
            recs[0]["sha256"] = {"IT-01_P01_S01.log": "0" * 64} if broken else {}
            (root / "out/evidence/order").mkdir(parents=True)
            (root / "out/evidence/order/IT-01_P01_S01.log").write_text("x\n", encoding="utf-8")
        TE.run_dir(root, "order", recs)
        got[name] = TE._p1(root)["verdict"]
    assert got == {"無い": "OK", "ある": "OK", "食い違う": "未実施"}


# ---------------------------------------------------------------- 外部結合: 本物の相手で回した物だけを済みに数える
RAN = {"済み": [{"with": "本物", "date": "2028-02-15", "result": "合格"}], "不合格": [{"with": "本物", "date": "2028-02-15", "result": "不合格"}],
       "模擬だけ": [{"with": "模擬", "date": "2028-02-15", "result": "合格"}], "記録の不足": [{"with": "本物", "result": "合格"}], "無い": []}
PARTNERS = [{"interface": "IF-01", "environment": "相手の検証環境", "window": "相手の担当", "schedule": "2028-02-15"}]


def outer(tmp: pathlib.Path, ran: list, runs: list[tuple[str | None, str]], shape: str = "新しい形") -> tuple[pathlib.Path, str]:
    """外部結合のシナリオ 1 つ（P1）。ran は原本の回した記録、runs は回ごとの (相手, 判定)。後の回ほど新しい。"""
    root = TE.project(tmp)
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    it = spec["items"].pop()
    it["interfaces"] = ["IF-01"]
    it["patterns"][0]["ran"] = ran
    xid = TE.SHAPES[shape]
    if shape == "新しい形":
        it["id"] = xid
        (root / XT).write_text(yaml.safe_dump({"items": [it], "partners": PARTNERS}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    else:
        spec["items"].append(it)
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    for n, (who, said) in enumerate(runs):
        meta = dict(TE.RUN, started=f"2028-02-15T1{n}:00:00+09:00") | ({"with": who} if who is not None else {})
        recs = TE._outer_records(xid)
        recs[-1]["result"] = said
        TE.run_dir(root, f"xt-{n}", recs, meta)
    return root, xid


def _outer_verdict(root: pathlib.Path, xid: str) -> str:
    return EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[(xid, "P1")]["verdict"]


@pytest.mark.parametrize("shape", TE.SHAPES)
def test_外部結合は_相手と判定と原本の記録の全部の組み合わせで_本物で合格した物だけが_OK(tmp_path, shape):
    wrong = []
    for n, (who, said, ran) in enumerate(itertools.product(("本物", "模擬", None, "相手あり"), ("OK", "NG"), RAN)):
        got = _outer_verdict(*outer(tmp_path / str(n), RAN[ran], [(who, said)], shape))
        want = "NG" if said == "NG" and who != "模擬" else "OK" if (who, said, ran) == ("本物", "OK", "済み") else "未実施"
        if got != want:
            wrong.append((who, said, ran, got, want))
    assert wrong == []


@pytest.mark.parametrize("runs, want", [
    ([("本物", "OK"), ("模擬", "NG")], "OK"), ([("本物", "OK"), ("模擬", "OK")], "OK"), ([("模擬", "OK"), ("本物", "NG")], "NG"),
    ([("本物", "NG"), ("模擬", "OK")], "NG"), ([("本物", "NG"), ("本物", "OK")], "OK"), ([("本物", "OK"), (None, "OK")], "未実施"), ([], "未実施")])
def test_外部結合の判定は_いちばん新しい本物の回で決め_後から模擬で回しても変わらない(tmp_path, runs, want):
    assert _outer_verdict(*outer(tmp_path, RAN["済み"], runs)) == want


@pytest.mark.parametrize("envs, want", [(["相手の検証環境"], "OK"), (["本番の相手"], "OK"), (["模擬"], "未実施"), (["未定"], "未実施"), ([""], "未実施"),
                                       ([], "未実施"), (["相手の検証環境", "模擬"], "未実施")])
def test_本物で回したと書いてあっても_相手の環境が本物と決まっていなければ_OK_にも済んだ数にも入れない(tmp_path, envs, want):
    """環境の行（partners）が無い・本物でない・2 行あってどちらか決まらない外部 IF は、本物で済んだと言えない。"""
    root, xid = outer(tmp_path, RAN["済み"], [("本物", "OK")])
    doc = yaml.safe_load((root / XT).read_text(encoding="utf-8"))
    doc["partners"] = [dict(PARTNERS[0], environment=e) for e in envs]
    (root / XT).write_text(yaml.safe_dump(doc, allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert _outer_verdict(root, xid) == want
    assert SR.record_counts(root, "外部結合テスト")["ok"] == (want == "OK")


def test_模擬で回しただけの外部結合は_未実施の理由と回し方を備考に出す(tmp_path):
    root, xid = outer(tmp_path, RAN["模擬だけ"], [("模擬", "OK")])
    note = EB.results(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE))[(xid, "P1")]["note"]
    assert "模擬" in note and "本物の相手" in note, note


def test_内部結合の判定は_相手の記録に左右されない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records(), dict(TE.RUN, **{"with": "模擬"}))
    assert TE._p1(root)["verdict"] == "OK"


def test_記録係は_外部結合の相手が決まった値で無ければ始めず_環境の指定からは決める(tmp_path, monkeypatch):
    root, xid = outer(tmp_path, [], [])
    monkeypatch.delenv("EXTERNAL_IF_MODE", raising=False)
    fake = TE.FakeRunner([], [])
    with pytest.raises(ValueError, match="相手"):
        with EC.Recorder(root, root / "out/evidence/a", TE.RUN, runner=fake).step(xid, "P1", 1, page=TE.FakePage(), log=False):
            pass
    with pytest.raises(ValueError, match="with"):
        EC.Recorder(root, root / "out/evidence/b", dict(TE.RUN, **{"with": "実機"}), runner=fake)
    for mode, want in (("partner", "本物"), ("mock", "模擬")):
        monkeypatch.setenv("EXTERNAL_IF_MODE", mode)
        EC.Recorder(root, root / f"out/evidence/{mode}", TE.RUN, runner=fake)
        assert json.loads((root / f"out/evidence/{mode}/run.json").read_text(encoding="utf-8"))["with"] == want


def test_回の頭の相手を後から書き換えると_記録と合わなくなる(tmp_path):
    root, xid = outer(tmp_path, RAN["済み"], [("模擬", "OK")])
    f = root / "out/evidence/xt-0/run.json"
    f.write_text(json.dumps(dict(json.loads(f.read_text(encoding="utf-8")), **{"with": "本物"}), ensure_ascii=False), encoding="utf-8")
    assert _outer_verdict(root, xid) == "未実施"


# ---------------------------------------------------------------- 済んだ数（テスト結果報告書・フェーズ完了）
HAND = {"planned": 3, "done": 3, "ok": 3, "place": "手の記録", "counted_on": "2028-02-16", "counted_by": "担当"}


def staged(tmp: pathlib.Path, levels=("内部結合テスト", "外部結合テスト"), ok: bool = True) -> pathlib.Path:
    """内部結合 3 パターン・外部結合 1 パターンの案件。ok なら全部が合格した記録を持つ。"""
    root, xid = outer(tmp, RAN["済み"], [("本物", "OK")] if ok else [("模擬", "OK")])
    spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
    for p in spec["items"][0]["patterns"]:
        p.pop("pending", None)
    (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
    TE.run_dir(root, "order", [dict(r, result="OK") if r.get("result") else r for r in TE.good_records()])
    plan = {"levels": [{"name": n, "exit": ["全部のシナリオを実行した"]} for n in levels], "defects": {"severity": [{"level": "重大"}]}}
    bugs = {"place": "課題管理の一覧", "counted_on": "2028-02-16", "counted_by": "担当", "counts": [{"severity": "重大", "total": 1, "open": 0}]}
    doc = {"defect_source": "外部の台帳", "stages": [{"level": n, "verdict": "合格", "judged_on": "2028-02-17", "judged_by": "責任者",
                                                       "exit": [{"num": 1, "result": "満たす", "evidence": "成績書"}], "external_defects": bugs} for n in levels]}
    for rel, d in ((SR.PLAN, plan), (SR.FILE, doc)):
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")
    return root


def _stage(root: pathlib.Path, n: int = 0, **kv) -> None:
    d = yaml.safe_load((root / SR.FILE).read_text(encoding="utf-8"))
    d["stages"][n] |= kv
    (root / SR.FILE).write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _stage_errors(root: pathlib.Path) -> list[str]:
    return [f"{code} {where}: {msg}" for lv, code, where, msg in SR.check(root) if lv == "error"]


def test_段ごとの件数は_その段のシナリオだけを数え_2_つの段で二重にならない(tmp_path):
    root = staged(tmp_path)
    a, b = SR.record_counts(root, "内部結合テスト"), SR.record_counts(root, "外部結合テスト")
    assert (a["planned"], a["ok"]) == (3, 3) and (b["planned"], b["ok"]) == (1, 1), (a, b)
    both = SR.record_counts(root, "結合テスト")   # 2 つを 1 つの段にまとめた計画
    assert (both["planned"], both["ok"]) == (4, 4), both


def test_模擬で回しただけの外部結合は_済んだ数にも合格の数にも入らない(tmp_path):
    got = SR.record_counts(staged(tmp_path, ok=False), "外部結合テスト")
    assert (got["planned"], got["done"], got["ok"]) == (1, 0, 0)


def test_集計してそろった段は通る(tmp_path):
    root = staged(tmp_path)
    SR.collect(root)
    assert _stage_errors(root) == []


def test_件数の出どころの全部の組み合わせで_手書きの数と食い違う記録では合格にできない(tmp_path):
    """手書き（無い・同じ・違う）× 集計した件数（無い・同じ・古い・書き換え）× この PC の記録（無い・ある）。通ってよいのは、手書きが無く、集計した件数が記録と同じ形だけ。"""
    wrong = []
    for n, (hand, counted, live) in enumerate(itertools.product(("無い", "同じ", "違う"), ("無い", "同じ", "古い", "書き換え"), ("無い", "ある"))):
        root = staged(tmp_path / str(n), levels=("内部結合テスト",))
        if counted != "無い":
            SR.collect(root)
        if counted == "書き換え":
            p = root / SR.COUNTS
            p.write_text(p.read_text(encoding="utf-8").replace("ok: 3", "ok: 2"), encoding="utf-8")
        if counted == "古い":   # 集計の後に、同じ回の記録が不合格に変わった・パターンが増えた
            spec = yaml.safe_load((root / EB.SPEC).read_text(encoding="utf-8"))
            spec["items"][0]["patterns"].append(dict(spec["items"][0]["patterns"][0], id="P9"))
            (root / EB.SPEC).write_text(yaml.safe_dump(spec, allow_unicode=True, sort_keys=False), encoding="utf-8")
        if live == "無い":
            (root / "out/evidence").rename(root / "out/別の場所")
        if hand != "無い":
            _stage(root, counts=dict(HAND, ok=3 if hand == "同じ" else 2))
        passed = _stage_errors(root) == []
        if passed != (hand == "無い" and counted == "同じ"):
            wrong.append((hand, counted, live, passed, _stage_errors(root)[:2]))
    assert wrong == []


def test_集計の後に不合格の回が足されたら_集計し直すまで合格にできない(tmp_path):
    root = staged(tmp_path, levels=("内部結合テスト",))
    SR.collect(root)
    TE.run_dir(root, "order-2", [dict(r) for r in TE.good_records()], TE.LATE)   # P3 が NG
    assert any("集計" in e for e in _stage_errors(root))
    SR.collect(root)
    assert any("不合格 1" in e for e in _stage_errors(root))


def test_集計した回の一部しか無い_PC_では_記録と比べずに_集計した件数を使う(tmp_path):
    root = staged(tmp_path, levels=("内部結合テスト",))
    TE.run_dir(root, "order-2", [dict(r, result="OK") if r.get("result") else r for r in TE.good_records()], TE.LATE)
    SR.collect(root)
    (root / "out/evidence/order-2").rename(root / "out/別の場所")
    assert _stage_errors(root) == []


def test_単体テストの段も_実行の記録があれば道具が数え_手書きを通さない(tmp_path):
    root = staged(tmp_path, levels=("単体テスト",))
    assert SR.record_counts(root, "単体テスト") is None
    u = root / "specs/unit"
    u.mkdir(parents=True)
    (u / "FN-001.yaml").write_text(yaml.safe_dump({"items": [{"id": f"UT-00{n}", "fn": ["FN-001"], "expected": "x"} for n in (1, 2, 3)]}, allow_unicode=True), encoding="utf-8")
    TE.junit(root / "out/evidence/unit/junit.xml")
    EC.unit_head(root, dict(TE.RUN, started="2028-02-15T08:59:00+09:00"))
    got = SR.record_counts(root, "単体テスト")
    assert {k: got[k] for k in ("planned", "done", "ok", "ng", "hold")} == {"planned": 3, "done": 2, "ok": 1, "ng": 1, "hold": 0}
    _stage(root, counts=HAND)
    assert any("集計" in e for e in _stage_errors(root))


PLAN = {"master_schedule": {"phases": [{"id": "PH-5", "name": "結合テスト", "start": "2028-01", "end": "2028-02", "wbs": ["5"]}]}}


def _phase(root: pathlib.Path, name: str = "結合テスト") -> tuple[str, str] | None:
    plan = {"master_schedule": {"phases": [dict(PLAN["master_schedule"]["phases"][0], name=name)]}}
    p = root / PC.PLAN
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    _, _, results, _ = PC.evaluate(root, {"id": "PH-5", "name": name}, [], None)
    return next(((r, why) for c, r, why in results.values() if c.get("check") == "テストの結果"), None)


def test_フェーズ完了は_テストの段の件数を実行の記録から出し_そろわなければ満たすにしない(tmp_path):
    root = staged(tmp_path / "a")
    assert _phase(root)[0] != PC.MET                          # まだ集計していない
    SR.collect(root)
    r, why = _phase(root)
    assert r == PC.MET and "計画 4・合格 4" in why, why       # 内部結合 3 と外部結合 1 を足した数
    _stage(root, counts=HAND)
    assert _phase(root)[0] == PC.UNMET                        # 手書きの件数
    mock = staged(tmp_path / "b", ok=False)
    SR.collect(mock)
    assert _phase(mock)[0] == PC.UNMET                        # 外部結合は模擬だけ
    none = staged(tmp_path / "c")
    SR.collect(none)
    _stage(none, n=1, verdict="")
    assert _phase(none)[0] != PC.MET                          # 判定していない段がある
    assert _phase(root, "要件定義") is None                   # テストの段の無いフェーズ


def test_フェーズ完了は_テスト結果報告書が無いテストのフェーズを_未確認にする(tmp_path):
    root = TE.project(tmp_path)
    assert _phase(root)[0] == PC.UNKNOWN
