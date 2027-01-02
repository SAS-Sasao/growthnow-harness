"""大日程のフェーズと、計画のテストの段の結び付き。フェーズの名前 × 段の結果の総当たりで、不合格の段がどのフェーズも止めない形（素通り）を 0 にする。

名前から推し量るだけでは、知らない名前（UAT・検収・ST など）のたびに素通りが出た。フェーズの行の test_level に書けばそれだけで決め、
書いていなくて当たらない段が残れば、どのテストのフェーズも「満たす」と言わない。
"""
import itertools
import sys

import pytest
import yaml

import check_levels
import phase_close as PC
import spec_check
import stage_report as SR

STAGES = ["単体テスト", "内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"]
IT = ["内部結合テスト", "外部結合テスト"]
ALL = STAGES[1:]
# テストのフェーズの名前 → 名前だけでは、どのフェーズにも当たらない段
NAMES = {
    ("結合テスト", "総合テスト", "受入テスト"): [],
    ("内部結合テスト", "外部結合テスト", "総合テスト", "受入テスト"): [],
    ("結合テスト（内部）", "結合テスト（外部）", "総合テスト", "受入テスト"): [],
    ("結合テスト", "総合テスト", "受入"): ["受入テスト"],
    ("結合テスト", "総合テスト", "UAT"): ["受入テスト"],
    ("結合テスト", "総合テスト", "検収"): ["受入テスト"],
    ("結合テスト", "総合テスト", "受入確認"): ["受入テスト"],
    ("結合テスト", "総合検証", "検収"): ["総合テスト", "受入テスト"],
    ("結合テスト", "ST", "UAT"): ["総合テスト", "受入テスト"],
    ("結合・総合テスト", "受入テスト"): IT,
    ("結合テスト", "総合テスト"): ["受入テスト"],
    ("結合", "総合", "受入"): ALL,
    ("ITa", "ITb", "ST", "UAT"): ALL,
    ("IT", "ST", "UAT"): ALL,
    ("Integration", "System", "Acceptance"): ALL,
    ("Integration Test", "System Test", "Acceptance Test"): None,   # 英語の別名は原本が決める。素通りだけを見る
    ("結合試験", "総合試験", "受入試験"): None,
    ("テスト",): None,
}
RESULTS = {"不合格": "不合格", "未判定": ""}
TAILS = [(), ("本番稼働",)]


@pytest.fixture
def judge(tmp_path, monkeypatch):
    """(フェーズの行の一覧, {段: 判定}) → {フェーズの名前: 結果と根拠}。件数と報告書の形はそろっている物とし、フェーズの判定だけを見る。"""
    monkeypatch.setattr(SR, "check", lambda root: [])
    monkeypatch.setattr(SR, "counted", lambda root: ({n: {"planned": 1, "done": 1, "ok": 1, "ng": 0, "hold": 0} for n in STAGES}, ""))

    def go(phases, verdicts: dict) -> dict:
        rows = [{"id": f"PH-{i}", **(p if isinstance(p, dict) else {"name": p})} for i, p in enumerate(phases)]
        for rel, d in ((SR.PLAN, {"levels": [{"name": n} for n in verdicts]}), (SR.FILE, {"stages": [{"level": n, "verdict": v} for n, v in verdicts.items()]})):
            (tmp_path / rel).parent.mkdir(parents=True, exist_ok=True)
            (tmp_path / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
        plan = {"master_schedule": {"phases": rows}}
        return {p["name"]: PC.tests_result(tmp_path, plan, p) for p in rows}
    return go


def _plan(names, tail=()) -> list:
    return ["準備", "要件定義", "実装", *names, *tail]


@pytest.mark.parametrize("names", NAMES, ids="・".join)
def test_不合格か未判定の段が_どのフェーズも止めない形は無い(judge, names):
    through = []
    for tail, stage, (word, v) in itertools.product(TAILS, STAGES, RESULTS.items()):
        got = {k: r for k, r in judge(_plan(names, tail), {n: v if n == stage else "合格" for n in STAGES}).items() if r}
        want = (PC.UNMET,) if word == "不合格" else (PC.UNMET, PC.UNKNOWN)
        stop = [k for k, r in got.items() if r[0] in want and stage in r[1]]
        if not stop:
            through.append((stage, word, tail, {k: r[0] for k, r in got.items()}))
    assert through == []


@pytest.mark.parametrize("names", [n for n, lone in NAMES.items() if lone is not None], ids="・".join)
def test_満たすと出るのは_全部の段がどれかのフェーズに当たる時だけ(judge, names):
    for tail in TAILS:
        got = {k: r for k, r in judge(_plan(names, tail), dict.fromkeys(STAGES, "合格")).items() if r}
        assert got, names
        if not NAMES[names]:
            assert {r[0] for r in got.values()} == {PC.MET}, got
            continue
        assert PC.MET not in {r[0] for r in got.values()}, got
        for _, why, _ in got.values():
            assert "test_level" in why and SR.PLAN.split("/")[-1] != "" and all(n in why for n in NAMES[names]), why


@pytest.mark.parametrize("names, levels", [(("結合", "ST", "検収"), [IT, "総合テスト", "受入テスト"]), (("IT", "総合検証", "UAT"), [IT, ["総合テスト"], ["受入テスト"]]),
                                           (("結合・総合", "受入"), [[*IT, "総合テスト"], "受入テスト"]), (("受入テスト", "結合テスト"), [IT, ["総合テスト", "受入テスト"]])], ids=str)
def test_test_level_を書けば_名前によらず_それだけで決まる(judge, names, levels):
    rows = ["準備", "実装", *({"name": n, "test_level": v} for n, v in zip(names, levels)), "本番稼働"]
    good = judge(rows, dict.fromkeys(STAGES, "合格"))
    assert {k: r and r[0] for k, r in good.items()} == {"準備": None, "実装": PC.MET, **dict.fromkeys(names, PC.MET), "本番稼働": None}, good
    for stage, (word, v) in itertools.product(ALL, RESULTS.items()):
        got = judge(rows, {n: v if n == stage else "合格" for n in STAGES})
        own = next(n for n, lv in zip(names, levels) if stage in (lv if isinstance(lv, list) else [lv]))
        assert got[own][0] == (PC.UNMET if word == "不合格" else PC.UNKNOWN) and stage in got[own][1]
        assert all(got[n][0] == PC.MET for n in names if n != own), got


def test_test_level_の段が計画に無い時と_決まっていない値は_満たすと言わない(judge):
    have = {n: "合格" for n in STAGES if n != "受入テスト"}
    r, why, _ = judge(["実装", "結合テスト", "総合テスト", {"name": "検収", "test_level": "受入テスト"}], have)["検収"]
    assert r == PC.UNKNOWN and "計画に段が無い" in why and "受入テスト" in why, why
    r, why, _ = judge(["実装", "結合テスト", "総合テスト", "受入テスト", {"name": "検収", "test_level": "受入れ"}], dict.fromkeys(STAGES, "合格"))["検収"]
    assert r == PC.UNKNOWN and "受入れ" in why and "書ける値" in why, why


def test_計画に無い段は_ほかのフェーズを止めない(judge):
    got = judge(["準備", "実装", "結合テスト", "本番稼働"], {n: "合格" for n in STAGES[:3]})
    assert {k: r and r[0] for k, r in got.items()} == {"準備": None, "実装": PC.MET, "結合テスト": PC.MET, "本番稼働": None}


def test_テストの段が終わらないフェーズには_空の_test_level_を書ける(judge):
    got = judge(["実装", "結合テスト", {"name": "テスト計画", "test_level": []}, "総合テスト", "受入テスト"], dict.fromkeys(STAGES, "合格"))
    assert got["テスト計画"] is None and got["総合テスト"][0] == PC.MET


def test_段の名前が決まらない時は_その段の名前をそのまま書く例を出し_書けば通る(judge):
    have = {**dict.fromkeys(STAGES, "合格"), "移行リハーサル": "合格"}
    rows = ["実装", "結合テスト", "総合テスト", "受入テスト", "移行のリハーサル"]
    r, why, _ = judge(rows, have)["受入テスト"]
    assert r == PC.UNKNOWN and "`test_level: [移行リハーサル]`" in why, why
    got = judge([*rows[:-1], {"name": rows[-1], "test_level": ["移行リハーサル"]}], have)
    assert got["受入テスト"][0] == PC.MET and "移行リハーサル" in got["移行のリハーサル"][1]


# ---------------------------------------------------------------- 当たらない段は、フェーズの完了まで待たずに、計画の検査で知らせる
def _lone_warned(root, phases, levels=STAGES) -> set[str]:
    """計画の検査（check_plan）が「どのフェーズにも当たらない」と知らせた段。"""
    rows = [{"id": f"PH-{i}", **(p if isinstance(p, dict) else {"name": p})} for i, p in enumerate(phases)]
    docs = [(SR.PLAN, {"levels": [{"name": n} for n in levels]})] + ([(PC.PLAN, {"master_schedule": {"phases": rows}})] if phases else [])
    for rel in (SR.PLAN, PC.PLAN):
        (root / rel).unlink(missing_ok=True)
    for rel, d in docs:
        (root / rel).parent.mkdir(parents=True, exist_ok=True)
        (root / rel).write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")
    got = SR.check_plan(root)
    assert {lv for lv, *_ in got} <= {"warn"}, got   # 知らせるだけ。計画の途中の案件を止めない
    return {where.split()[-1] for _, _, where, msg in got if "どのフェーズにも当たらない" in msg and "test_level" in msg}


@pytest.mark.parametrize("names", [n for n, lone in NAMES.items() if lone is not None], ids="・".join)
@pytest.mark.parametrize("impl", ["実装", "構築"])
def test_どのフェーズにも当たらない段は_計画の検査が段の名前で知らせる(tmp_path, names, impl):
    want = set(NAMES[names]) | ({"単体テスト"} if impl == "構築" else set())
    for tail in TAILS:
        assert _lone_warned(tmp_path, ["準備", "要件定義", impl, *names, *tail]) == want, (names, impl, tail)


def test_実装もテストも名前の当たらない大日程では_全部の段を計画の時から知らせる(tmp_path):
    assert _lone_warned(tmp_path, ["要件定義", "設計", "構築", "IT", "ST", "UAT", "本番稼働", "保守"]) == set(STAGES)


def test_test_level_を書くか_大日程がまだ無ければ_当たらない段は知らせない(tmp_path):
    rows = ["要件定義", {"name": "構築", "test_level": "単体テスト"}, {"name": "IT", "test_level": IT}, {"name": "ST", "test_level": "総合テスト"}, {"name": "UAT", "test_level": "受入テスト"}]
    assert _lone_warned(tmp_path, rows) == set()
    assert _lone_warned(tmp_path, []) == set()


def test_当たらない段の知らせは_中の重さで出し_設計書の検査の終わりにも_1_行にまとめる(tmp_path, monkeypatch, capsys):
    """表の多くの行に埋もれると、大日程を書く時に気付かない。"""
    assert _lone_warned(tmp_path, ["要件定義", "構築", "IT", "ST", "UAT"]) == set(STAGES)
    got = check_levels.grade_results(SR.check_plan(tmp_path), None, tmp_path)
    assert got and all(level == "warn" for level, *_ in got), got
    monkeypatch.setattr(sys, "argv", ["spec_check.py", "--root", str(tmp_path)])
    spec_check.main()
    lines = capsys.readouterr().out.strip().splitlines()
    said = [x for x in lines if x.startswith("大日程のどのフェーズにも当たらないテストの段")]
    assert len(said) == 1 and f"{len(STAGES)} 件" in said[0] and "受入テスト" in said[0] and "test_level" in said[0], lines[-5:]
    assert lines.index(said[0]) == len(lines) - 2 and lines[-1].startswith("spec-check:"), lines[-3:]


def test_当たらない段が無ければ_まとめの行は出さない(tmp_path, monkeypatch, capsys):
    assert _lone_warned(tmp_path, ["要件定義", {"name": "構築", "test_level": STAGES}]) == set()
    monkeypatch.setattr(sys, "argv", ["spec_check.py", "--root", str(tmp_path)])
    spec_check.main()
    assert "大日程のどのフェーズにも当たらない" not in capsys.readouterr().out


def test_名前の無い段は_当たらない段として知らせない(tmp_path):
    """空の名前で「test_level: [] と書く」と案内すると、書いた時に「終わる段が無い」の意味になる。"""
    _lone_warned(tmp_path, [{"name": "構築", "test_level": STAGES}], [*STAGES, ""])
    assert [m for *_, m in SR.check_plan(tmp_path) if "どのフェーズにも当たらない" in m] == []
