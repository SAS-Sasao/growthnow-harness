"""テストの証跡の判定に足した軸（記録の無い PC・時刻・実際の値・段の名前・JSON の書き方・版の在りか）。

test_evidence_gate.py の決定表は、記録の行の形を軸にした。ここは、その表に無かった軸を機械で組み合わせ、
そろっていないのに OK・済み・満たすになる形が 0 であることを見る。答え（want）は、ここに書いた決まりだけから出す。
"""
import itertools
import json
import pathlib
import re
import subprocess

import pytest
import yaml
from openpyxl import Workbook, load_workbook

import doc_layout as DL
import evidence_book as EB
import evidence_capture as EC
import phase_close as PC
import stage_report as SR
import test_evidence_book as TE
import test_evidence_gate as TG
from test_evidence_book import clock  # noqa: F401  時計を見本の日付に合わせる

ROOT = pathlib.Path(__file__).resolve().parents[2]
HOME = "/" + "home/someone/app"   # 手元の PC のパスの見本（そのまま書くと、公開の検査に当たる）
TRIAL = pathlib.Path.home() / "growthnow-trial-app"


def _ok_records() -> list[dict]:
    """IT-01 の 3 パターンが全部 OK の記録。"""
    return [dict(r, result="OK") if r.get("result") else r for r in TE.good_records()]


def _write(root: pathlib.Path, rel: str, d) -> None:
    (root / rel).parent.mkdir(parents=True, exist_ok=True)
    (root / rel).write_text(yaml.safe_dump(d, allow_unicode=True, sort_keys=False), encoding="utf-8")


def _edit(root: pathlib.Path, rel: str, fn) -> None:
    d = yaml.safe_load((root / rel).read_text(encoding="utf-8"))
    fn(d)
    _write(root, rel, d)


def _passes(root: pathlib.Path, phase: str) -> tuple[bool, bool]:
    """（段の検査に誤りが無いか, フェーズ完了が満たすか）。"""
    return TG._stage_errors(root) == [], (TG._phase(root, phase) or ("", ""))[0] == PC.MET


# ---------------------------------------------------------------- 軸: 記録の有無 × 仕様の変化 × 集計に無い回
def _swap_ids(items: list[dict]) -> None:
    a, b = items[0]["patterns"][0], items[0]["patterns"][2]
    a["id"], b["id"] = b["id"], a["id"]


SPEC_CHANGES = {
    "変化なし": lambda items: None,
    "期待値の文": lambda items: items[0]["patterns"][0]["expected"].__setitem__(0, "画面に「保留にしました」が出る"),
    "番号の入れ替わり": _swap_ids,
    "番号と手順の差し替え": lambda items: items[0]["patterns"][0].update(id="P9", steps=["別の操作をする"]),
    "件数": lambda items: items[0]["patterns"].append(dict(items[0]["patterns"][0], id="P9")),
}


@pytest.mark.parametrize("records", ["ある", "無い", "一部だけ"])
def test_集計した後に変わった物は_記録の無い_PC_でも_合格と満たすにならない(tmp_path, records):
    wrong = []
    for n, (change, extra) in enumerate(itertools.product(SPEC_CHANGES, ("無い", "OK の回", "NG の回", "同じ名前の別の回"))):
        root = TG.staged(tmp_path / str(n), levels=("内部結合テスト",))
        TE.run_dir(root, "order-2", _ok_records(), TE.LATE)
        SR.collect(root)
        gone = {"ある": [], "無い": ["order", "order-2"], "一部だけ": ["order"]}[records]
        for name in gone:
            (root / "out/evidence" / name).rename(root / f"out/別の場所-{name}")
        _edit(root, EB.SPEC, lambda d: SPEC_CHANGES[change](d["items"]))
        if extra == "同じ名前の別の回":
            if not gone:
                continue   # その名前のフォルダがもうある
            TE.run_dir(root, gone[0], TE.good_records(), dict(TE.LATE, started="2028-02-18T10:00:00+09:00", finished="2028-02-18T10:20:00+09:00"))
        elif extra != "無い":
            TE.run_dir(root, "order-3", _ok_records() if extra == "OK の回" else TE.good_records(),
                       dict(TE.LATE, started="2028-02-17T10:00:00+09:00", finished="2028-02-17T10:20:00+09:00"))
        want = change == "変化なし" and extra == "無い"
        if (got := _passes(root, "内部結合テスト")) != (want, want):
            wrong.append((change, extra, got, TG._stage_errors(root)[:1]))
    assert wrong == []


def _unit_stage(tmp: pathlib.Path, n_case: int = 3, junit: bool = True) -> pathlib.Path:
    root = TG.staged(tmp, levels=("単体テスト",))
    _write(root, "specs/unit/FN-001.yaml", {"items": [{"id": f"UT-00{i}", "fn": ["FN-001"], "expected": f"値 {i}"} for i in range(1, n_case + 1)]})
    if junit:
        _junit(root, n_case)
    return root


def _junit(root: pathlib.Path, n: int = 3, commit: str | None = TE.RUN["commit"], stamp: str = "2028-02-15T10:05:00+09:00", head: dict | None = None) -> None:
    EC.unit_head(root, head or TE.RUN)
    prop = f'<properties><property name="commit" value="{commit}"/></properties>' if commit is not None else ""
    cases = "".join(f'<testcase classname="t" name="test_ut_00{i}_a"/>' for i in range(1, n + 1))
    (root / "out/evidence/unit/junit.xml").write_text(f'<testsuites><testsuite timestamp="{stamp}">{prop}{cases}</testsuite></testsuites>', encoding="utf-8")


@pytest.mark.parametrize("change", ["変化なし", "文", "番号", "件数"])
@pytest.mark.parametrize("records", ["ある", "無い"])
def test_単体テストの段も_集計の後にケースが変われば_記録の無い_PC_で合格にならない(tmp_path, records, change):
    root = _unit_stage(tmp_path)
    SR.collect(root)
    if records == "無い":
        (root / "out/evidence").rename(root / "out/別の場所")

    def edit(d):
        if change == "件数":
            d["items"].append({"id": "UT-004", "expected": "x"})
        elif change != "変化なし":
            d["items"][0].update({"expected": "違う値"} if change == "文" else {"id": "UT-009"})
    _edit(root, "specs/unit/FN-001.yaml", edit)
    want = change == "変化なし"
    assert _passes(root, "単体テスト") == (want, want), TG._stage_errors(root)


def test_集計に_1_件ずつの控えが無い古い集計では_合格にできない(tmp_path):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    SR.collect(root)
    d = yaml.safe_load((root / SR.COUNTS).read_text(encoding="utf-8"))
    for r in d["levels"]:
        r.pop("items")
    d["digest"] = SR._digest(d["levels"])
    _write(root, SR.COUNTS, d)
    assert any("collect" in e for e in TG._stage_errors(root)), TG._stage_errors(root)
    assert any("前の版の道具で集計した" in e and "stage_report.py collect" in e for e in TG._stage_errors(root))   # 手で書き換えた時の文と取り違えない


@pytest.mark.parametrize("key, value", [("ok", 2), ("planned", 4)])
def test_件数だけを書き換えて控えの印を作り直しても_1_件ずつの控えと合わなければ通さない(tmp_path, key, value):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    SR.collect(root)
    (root / "out/evidence").rename(root / "out/別の場所")   # 記録の無い PC。手元の記録とは比べられない
    d = yaml.safe_load((root / SR.COUNTS).read_text(encoding="utf-8"))
    d["levels"][0][key] = value
    d["digest"] = SR._digest(d["levels"])
    _write(root, SR.COUNTS, d)
    assert any("控えの数が合わない" in e for e in TG._stage_errors(root)), TG._stage_errors(root)
    assert _passes(root, "内部結合テスト") == (False, False)


def test_フェーズ完了は_報告書の検査を通っても_手で数えた出どころが欠ければ満たすにしない(tmp_path, monkeypatch):
    """報告書の検査（TR3）が先に止める。その検査が緩んでも、フェーズ完了だけで止まる。"""
    root = TG.staged(tmp_path, levels=("総合テスト",))
    TG._stage(root, counts={k: v for k, v in TG.HAND.items() if k != "counted_by"})
    monkeypatch.setattr(SR, "check", lambda root: [])
    row = TG._phase(root, "総合テスト")
    assert row[0] == PC.UNMET and "数えた場所・日・人のそろわない段: 総合テスト" in row[1], row


def test_本物の相手で済んでいないパターンの合格は_件数が合っていても通さない(tmp_path):
    """原本の回した記録（ran）を、集計の後に消した。件数は同じまま。"""
    root = TG.staged(tmp_path, levels=("外部結合テスト",))
    SR.collect(root)
    assert _passes(root, "外部結合テスト") == (True, True)
    (root / "out/evidence").rename(root / "out/別の場所")
    _edit(root, TG.XT, lambda d: d["items"][0]["patterns"][0].update(ran=[]))
    assert any("本物の相手" in e for e in TG._stage_errors(root)) and TG._phase(root, "外部結合テスト")[0] == PC.UNMET


# ---------------------------------------------------------------- 軸: 手書きの件数の出どころ（場所・日・人）× 段
WHERE = {"place": "手の記録", "counted_on": "2028-02-16", "counted_by": "担当"}


@pytest.mark.parametrize("level", ["単体テスト", "内部結合テスト", "外部結合テスト", "結合テスト", "総合テスト", "受入テスト"])
def test_手書きの件数は_総合と受入だけ_場所と日と人がそろえば満たす(tmp_path, level):
    wrong = []
    for n, miss in enumerate(itertools.chain.from_iterable(itertools.combinations(WHERE, k) for k in range(4))):
        root = TG.staged(tmp_path / str(n), levels=(level,))
        (root / "out/evidence").rename(root / "out/別の場所")
        TG._stage(root, counts={k: v for k, v in TG.HAND.items() if k not in miss})
        want = level in ("総合テスト", "受入テスト") and not miss
        if (got := _passes(root, level)) != (want, want):
            wrong.append((miss, got))
    assert wrong == []


def test_フェーズ完了は_段ごとに件数の出どころを言い_手書きを実行の記録と書かない(tmp_path, capsys):
    root = TG.staged(tmp_path, levels=("内部結合テスト", "総合テスト"))
    SR.collect(root)
    TG._stage(root, n=1, counts=TG.HAND)
    shown = {}
    both = {"PH-5": "内部結合テスト", "PH-6": "総合テスト"}   # 計画の段が、全部どれかのフェーズに当たる大日程
    _write(root, PC.PLAN, {"master_schedule": {"phases": [{"id": i, "name": n} for i, n in both.items()]}})
    for pid, name in both.items():
        _, a, results, _ = PC.evaluate(root, {"id": pid, "name": name}, [], None)
        PC._show(pid, {"name": name}, a, results)
        shown[name] = next(ln for ln in capsys.readouterr().out.splitlines() if "テストの段" in ln)
    assert all("テストの段が終わっている" in ln for ln in shown.values()), shown
    assert "実行の記録から数えた" in shown["内部結合テスト"] and "手で記入" not in shown["内部結合テスト"]
    assert "満たす（手で記入: 手の記録・2028-02-16・担当）" in shown["総合テスト"] and "実行の記録から数えた" not in shown["総合テスト"]


@pytest.mark.parametrize("name, lone", [("総合テスト", "内部結合テスト"), ("内部結合テスト", "総合テスト")])
def test_大日程のフェーズが_1_つで_もう_1_つの段がどこにも当たらなければ_満たすと言わない(tmp_path, name, lone):
    root = TG.staged(tmp_path, levels=("内部結合テスト", "総合テスト"))
    SR.collect(root)
    TG._stage(root, n=1, counts=TG.HAND)
    r, why = TG._phase(root, name)
    assert r == PC.UNKNOWN and f"どのフェーズにも当たらない段がある: {lone}（合格）" in why and "test_level" in why, (r, why)


def test_検査は_手で数えた段を_1_行で知らせ_止めない(tmp_path):
    root = TG.staged(tmp_path, levels=("総合テスト",))
    TG._stage(root, counts=TG.HAND)
    got = [(lv, msg) for lv, _, _, msg in SR.check(root) if "手で記入" in msg]
    assert len(got) == 1 and got[0][0] == "warn" and all(v in got[0][1] for v in WHERE.values()), got


@pytest.mark.parametrize("day", ["きのう", "未定", "2028-13-40"])
def test_手で数えた日は_日付でなければ通さない(tmp_path, day):
    root = TG.staged(tmp_path, levels=("総合テスト",))
    TG._stage(root, counts=dict(TG.HAND, counted_on=day))
    assert _passes(root, "総合テスト") == (False, False)


# ---------------------------------------------------------------- 軸: 段の名前（決まった値の有無）
ODD_NAMES = ["結合試験", "内部結合試験", "統合テスト", "連携テスト", "機能間テスト", "システム間連携テスト", "ITa", "IT", "サイクルテスト", "内部結合・総合テスト", "性能テスト"]


@pytest.mark.parametrize("name", ODD_NAMES)
def test_どの段か決まらない名前は_手書きの件数で合格にも満たすにもならない(tmp_path, name):
    root = TG.staged(tmp_path, levels=(name,))
    TG._stage(root, counts=TG.HAND)
    errs = TG._stage_errors(root)
    assert any("test_level" in e and "内部結合テスト" in e for e in errs), errs
    row = TG._phase(root, name)
    assert row is not None and row[0] != PC.MET, row   # 関門の行が消えない


@pytest.mark.parametrize("name, value, hand", [("結合試験", "内部結合テスト", False), ("ITa", ["内部結合テスト"], False), ("性能テスト", "総合テスト", True)])
def test_段に決まった値を書けば_その段の決まりで見る(tmp_path, name, value, hand):
    root = TG.staged(tmp_path, levels=(name,))
    TG._stage(root, test_level=value, counts=TG.HAND)
    assert _passes(root, name) == (hand, hand), TG._stage_errors(root)
    if not hand:
        _edit(root, SR.FILE, lambda d: d["stages"][0].pop("counts"))
        SR.collect(root)
        assert _passes(root, name) == (True, True), TG._stage_errors(root)
        assert SR.record_counts(root, name)["planned"] == 3


@pytest.mark.parametrize("name, value", [("結合試験", "結合"), ("結合試験", "総合テスト"), ("内部結合テスト", "総合テスト"), ("単体試験", "受入テスト"), ("総合テスト", "なし"),
                                         ("内部結合・総合テスト", ["内部結合テスト", "総合テスト"])])
def test_決まっていない値と_名前に合わない値と_数え方の違う段の束ねは_通さない(tmp_path, name, value):
    root = TG.staged(tmp_path, levels=(name,))
    TG._stage(root, test_level=value, counts=TG.HAND)
    assert _passes(root, name) == (False, False)


@pytest.mark.parametrize("value", [["内部結合テスト", "総合テスト"], ["単体テスト", "内部結合テスト"], ["単体テスト", "総合テスト"]])
def test_数え方の違う段を束ねたら_片方の記録を集計しても_通さない(tmp_path, value):
    """片方だけの件数で、両方の段が済んだように見えるのを止める。"""
    root = _unit_stage(tmp_path)
    _edit(root, SR.PLAN, lambda d: d["levels"][0].update(name="まとめの確認"))
    _edit(root, SR.FILE, lambda d: d["stages"][0].update(level="まとめの確認", test_level=value))
    SR.collect(root)
    assert any("数え方が違う" in e for e in TG._stage_errors(root)), TG._stage_errors(root)
    assert _passes(root, "まとめの確認") == (False, False)


@pytest.mark.parametrize("verdict, want", [("合格", PC.MET), ("条件付き合格", PC.MET), ("不合格", PC.UNMET), ("", PC.UNKNOWN)])
def test_フェーズ完了は_件数がそろっていても_段の判定が合格でなければ満たすにしない(tmp_path, verdict, want):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    SR.collect(root)
    TG._stage(root, verdict=verdict, **({"summary": "残る不具合は無い"} if verdict == "条件付き合格" else {}))
    if verdict == "不合格":
        _edit(root, SR.FILE, lambda d: d["stages"][0]["exit"][0].update(result="満たさない"))
    row = TG._phase(root, "内部結合テスト")
    assert row[0] == want, (row, TG._stage_errors(root))
    if verdict == "不合格":
        assert "合格でない段: 内部結合テスト" in row[1], row   # ほかの誤りで落ちたのではない


def test_下書きは_名前から決まる段にだけ_決まった値を入れる(tmp_path):
    _write(tmp_path, SR.PLAN, {"levels": [{"name": n, "exit": ["x"]} for n in ("結合テスト", "結合試験", "総合テスト")]})
    SR.init(tmp_path)
    got = {s["level"]: s.get("test_level") for s in yaml.safe_load((tmp_path / SR.FILE).read_text(encoding="utf-8"))["stages"]}
    assert got == {"結合テスト": ["内部結合テスト", "外部結合テスト"], "結合試験": [], "総合テスト": ["総合テスト"]}


@pytest.mark.parametrize("name", ["=1+1", "架空の案件 taro@example.com"])
def test_共通の道具が書く表紙の値も_保存の前に見直す(tmp_path, name):
    """表紙・目次・出典は共通の道具が書くので、成績書のセルに書く口を通らない。"""
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    _write(root, "project.yaml", {"project": {"name": name}})
    for made in EB.build_it(root, root / "b", today="2028-02-16"):
        cells = [c for ws in load_workbook(made) for row in ws.iter_rows() for c in row if c.value is not None]
        assert any(str(c.value).startswith(name[:4]) for c in cells)   # 案件の名前は表紙に出ている
        assert not [c.coordinate for c in cells if c.data_type == "f" or "taro@" in str(c.value)]


# ---------------------------------------------------------------- 落ちた時の文だけで抜けられる
def _follow(root: pathlib.Path, rounds: int = 6) -> list[str]:
    """誤りの文に書いてある「次に打つ物」だけを、上から 1 つずつ行う。進まなくなったら、最後の手（未判定に戻す）を行う。"""
    done: set[str] = set()
    for _ in range(rounds):
        errs = TG._stage_errors(root)
        if not errs:
            return []
        e = errs[0]
        assert "次に打つ物" in e, e
        for cmd in re.findall(r"`uv run python (tools/\w+\.py) ([\w-]+)", e):
            assert (ROOT / cmd[0]).is_file() and cmd[1] in (ROOT / cmd[0]).read_text(encoding="utf-8"), cmd
        name = re.search(re.escape(SR.FILE) + r" ([^:]+):", e)
        if "stage_report.py collect`" in e and "collect" not in done:
            done.add("collect")
            SR.main(["collect", "--root", str(root)])
            continue
        key, value = re.search(r"この段の `(\w+)` を `(.*?)` に戻す", e).groups()
        _edit(root, SR.FILE, lambda d: next(s for s in d["stages"] if s["level"] == name.group(1)).update({key: yaml.safe_load(value)}))
    return TG._stage_errors(root)


@pytest.mark.parametrize("shape", ["手書きだけ", "記録も手書きもある", "集計の後に仕様が変わった", "集計の後に不合格", "段が決まらない", "単体の手書き", "原本の回した記録が無い", "同じ番号が 2 つの段"])
def test_落ちた時の文だけを読んで_抜けられる(tmp_path, shape):
    root = {"段が決まらない": lambda: TG.staged(tmp_path, levels=("結合試験",)), "単体の手書き": lambda: _unit_stage(tmp_path, junit=False),
            "原本の回した記録が無い": lambda: TG.staged(tmp_path, levels=("外部結合テスト",))}.get(shape, lambda: TG.staged(tmp_path, levels=("内部結合テスト",)))()
    if shape in ("手書きだけ", "段が決まらない", "単体の手書き"):
        (root / "out/evidence").rename(root / "out/別の場所")
        TG._stage(root, counts=TG.HAND)
    elif shape == "記録も手書きもある":
        TG._stage(root, counts=TG.HAND)
    else:
        SR.collect(root)
        if shape == "集計の後に仕様が変わった":
            _edit(root, EB.SPEC, lambda d: SPEC_CHANGES["期待値の文"](d["items"]))
        elif shape == "集計の後に不合格":
            TE.run_dir(root, "order-2", TE.good_records(), TE.LATE)
        elif shape == "原本の回した記録が無い":
            _edit(root, TG.XT, lambda d: d["items"][0]["patterns"][0].update(ran=[]))
        else:
            _edit(root, TG.XT, lambda d: d["items"][0].update(id="IT-01"))
    assert TG._stage_errors(root), shape
    assert _follow(root) == []


def test_記録が無い時の_collect_の文にも_次に打つ物がある(tmp_path):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    (root / "out/evidence").rename(root / "out/別の場所")
    said = SR.collect(root)
    assert "次に打つ物" in said and "evidence.md" in said and '`verdict`' in said, said


@pytest.mark.needs_trial
@pytest.mark.skipif(not (TRIAL / SR.PLAN).is_file(), reason="公開の試しの案件の clone が無い")
def test_お試し案件の写しで_手書きの件数で合格にしていても_文だけを読んで抜けられる(tmp_path):
    import shutil
    for d in ("docs", "specs"):
        shutil.copytree(TRIAL / d, tmp_path / d, ignore=shutil.ignore_patterns("*.xlsx", "*.pdf", "*.png", "*.pptx", "*.docx"), copy_function=shutil.copyfile)
    plan = yaml.safe_load((tmp_path / SR.PLAN).read_text(encoding="utf-8"))
    bugs = {"place": "課題管理の一覧", "counted_on": "2028-02-16", "counted_by": "担当",
            "counts": [{"severity": s["level"], "total": 1, "open": 0} for s in plan["defects"]["severity"]]}
    _write(tmp_path, SR.FILE, {"defect_source": "外部の台帳", "stages": [
        {"level": x["name"], "verdict": "合格", "judged_on": "2028-02-17", "judged_by": "責任者", "external_defects": bugs, "counts": TG.HAND,
         "exit": [{"num": i, "result": "満たす", "evidence": "結果の表"} for i, _ in enumerate(SR.exit_items(x), 1)]} for x in plan["levels"]]})
    before = TG._stage_errors(tmp_path)
    assert before and _follow(tmp_path, rounds=20) == [], before
    left = {s["level"]: s["verdict"] for s in yaml.safe_load((tmp_path / SR.FILE).read_text(encoding="utf-8"))["stages"]}
    assert left["総合テスト"] == "合格" and left["単体テスト"] == "", left


# ---------------------------------------------------------------- 軸: 実際の値
EMPTY = ["無い", None, "", "  ", "\u3000", "\n", []]


@pytest.mark.parametrize("actual", EMPTY)
def test_実際の値の無い期待値は_OK_にならない(tmp_path, actual):
    root = TE.project(tmp_path)
    recs = TE._p1_only(TE.good_records())
    recs[-1].pop("actual")
    if actual != "無い":
        recs[-1]["actual"] = actual
    TE.run_dir(root, "order", recs)
    TE._not_ok(root, "実際の値")


@pytest.mark.parametrize("actual", EMPTY[1:])
def test_記録係は_実際の値が空なら_記録せずに止める(tmp_path, actual):
    root = TE.project(tmp_path)
    rec = EC.Recorder(root, root / "out/evidence/order", TE.RUN, runner=TE.FakeRunner([], []))
    with pytest.raises(ValueError, match="actual"):
        rec.expect("IT-01", "P1", 1, actual=actual, result="OK")
    rec.expect("IT-01", "P1", 1, actual=0, result="OK")   # 0 は値


# ---------------------------------------------------------------- 軸: 時刻
TIMES = {"始まりと同じ": ("2028-02-15T10:00:00+09:00", True), "途中": ("2028-02-15T10:03:00+09:00", True), "UTC で書いた途中": ("2028-02-15T01:03:00+00:00", True),
         "終わりと同じ": ("2028-02-15T10:20:00.900+09:00", True), "始まりの前": ("2028-02-15T09:59:59+09:00", False), "終わりの後": ("2028-02-15T10:20:02+09:00", False),
         "29 年前": ("1999-01-01T00:00:00+09:00", False), "未来": ("2099-01-01T00:00:00+09:00", False), "時差なし": ("2028-02-15T10:03:00", False),
         "読めない": ("きのう", False), "日付だけ": ("2028-02-15", False)}


@pytest.mark.parametrize("name", TIMES)
@pytest.mark.parametrize("line", [0, -1], ids=["手順", "期待値"])
def test_回の始まりから終わりの外と_未来と_読めない時刻は_OK_にならない(tmp_path, name, line):
    at, ok = TIMES[name]
    root = TE.project(tmp_path)
    recs = TE._p1_only(TE.good_records())
    recs[line]["at"] = at
    TE.run_dir(root, "order", recs)
    assert (TE._p1(root)["verdict"] == "OK") == ok, TE._p1(root)["note"]
    assert bool(TE._errors(root)) != ok


@pytest.mark.parametrize("head", [{"started": "2099-01-01T00:00:00+09:00", "finished": "2099-01-01T01:00:00+09:00"}, {"finished": "2028-02-15T09:00:00+09:00"}, {"finished": "きのう"},
                                  {"finished": "2028-02-15T10:20:00"}])
def test_未来に始めた回と_終わりが始まりの前か読めない回は_OK_にならない(tmp_path, head):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()), dict(TE.RUN, **head))
    assert TE._p1(root)["verdict"] == "未実施" and TE._errors(root)


def test_終わりの時刻を書いていない回は_始まりと今の間だけを見る(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()), {k: v for k, v in TE.RUN.items() if k != "finished"})
    assert TE._p1(root)["verdict"] == "OK"


def test_終わりの時刻を書いていない回でも_未来の記録は_OK_にならない(tmp_path):
    root = TE.project(tmp_path)
    recs = TE._p1_only(TE.good_records())
    recs[0]["at"] = TIMES["未来"][0]
    TE.run_dir(root, "order", recs, {k: v for k, v in TE.RUN.items() if k != "finished"})
    assert TE._p1(root)["verdict"] == "未実施" and any("未来の時刻" in e for e in TE._errors(root)), TE._errors(root)


def test_未来に始めた回は_記録の時刻ではなく回の頭の誤りとして言う(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()), dict(TE.RUN, started="2099-01-01T00:00:00+09:00", finished="2099-01-01T01:00:00+09:00"))
    assert any("回の頭の started" in e and "未来" in e for e in TE._errors(root)), TE._errors(root)


def _utc(recs: list[dict]) -> list[dict]:
    return [dict(r, at=r["at"].replace("T10:", "T20:").replace("+09:00", "+00:00")) for r in recs]


@pytest.mark.parametrize("zone, want, day", [(None, "2028-02-16 05:01:00", "2028-02-16"), ("Asia/Tokyo", "2028-02-16 05:01:00", "2028-02-16"), ("UTC", "2028-02-15 20:01:00", "2028-02-15")])
def test_時差の違う_PC_で取った時刻も_成績書には案件の時刻で出す(tmp_path, zone, want, day):
    root = TE.project(tmp_path)
    if zone:
        _write(root, "project.yaml", {"project": {"name": "試し", "timezone": zone}})
    TE.run_dir(root, "order", _utc(TE._p1_only(TE.good_records())), dict(TE.RUN, started="2028-02-15T20:00:00+00:00", finished="2028-02-15T20:20:00+00:00"))
    wb = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))
    row = next(r for r in wb["1.結果の一覧"].iter_rows(min_row=5, values_only=True) if r[0] == "P1")
    assert row[4] == want
    cover = {r[0]: r[1] for r in wb["表紙"].iter_rows(values_only=True) if r and r[0] and len(r) > 1}
    assert cover["実施日"] == day
    text = "\n".join(str(c) for r in wb["2-1.P1 通常の受注が確定する"].iter_rows(values_only=True) for c in r if c is not None)
    assert want in text and ("T20:" not in text)


def test_読めない時間帯の設定は_検査が言い_日本時間で出す(tmp_path):
    root = TE.project(tmp_path)
    _write(root, "project.yaml", {"project": {"timezone": "日本"}})
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()))
    assert any("timezone" in e for e in TE._errors(root)) and EB.build_it(root, root / "b", today="2028-02-16")


# ---------------------------------------------------------------- 軸: 版が Git に在るか・版の混ざり・途中で切れた回
def _git(root: pathlib.Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t", "-c", "commit.gpgsign=false", *args], cwd=root, check=True, capture_output=True, text=True).stdout.strip()


def _repo(tmp: pathlib.Path) -> tuple[pathlib.Path, str]:
    """spec/v3 のタグと 2 つの commit のある案件。返りの番号は後の commit。"""
    root = TE.project(tmp / "a")
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-qm", "1")
    _git(root, "tag", "spec/v3")
    _git(root, "commit", "-qm", "2", "--allow-empty")
    return root, _git(root, "rev-parse", "HEAD")


@pytest.mark.parametrize("tag, sha, ok", [("spec/v3", "HEAD", True), ("spec/v3", "HEAD7", True), ("spec/v999", "HEAD", False), ("spec/v3", "0000000", False)])
def test_Git_に無いタグと_commit_の回は_OK_にならない(tmp_path, tag, sha, ok):
    root, head = _repo(tmp_path)
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()), dict(TE.RUN, spec_tag=tag, commit={"HEAD": head, "HEAD7": head[:7]}.get(sha, sha)))
    assert (TE._p1(root)["verdict"] == "OK") == ok
    assert bool(TE._errors(root)) != ok


@pytest.mark.parametrize("place", ["Git でない", "浅い clone"])
def test_版が_Git_に在るかを見られない所では_確かめていないと知らせ_判定は変えない(tmp_path, place):
    if place == "Git でない":
        root = TE.project(tmp_path)
    else:
        src, _ = _repo(tmp_path)
        _git(tmp_path, "clone", "-q", "--depth", "1", "--no-tags", f"file://{src}", "b")
        root = tmp_path / "b"
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()))
    assert TE._p1(root)["verdict"] == "OK" and not TE._errors(root)
    assert [lv for lv, _, m in EB.check(root) if "確かめていない" in m] == ["warn"]


def test_後の回が途中で切れたら_届かなかったパターンに前の回の_OK_を使わない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()))
    p3 = [r for r in TE.good_records() if r["pattern"] == "P3"]
    begin = {"kind": "begin", "it": "IT-01", "pattern": "P3", "no": 1, "at": p3[0]["at"]}
    d = TE.run_dir(root, "order-2", [begin], TE.LATE)
    TE._not_ok(root, "途中で切れた")
    d.rename(root / "out/片付けた")
    TE.run_dir(root, "order-3", [begin, *p3], TE.LATE)   # 切れていない回は、前の回の結果を消さない
    assert TE._p1(root)["verdict"] == "OK"


def test_同じ回の中で終わっているパターンは_その後で切れても_OK_のまま(tmp_path):
    root = TE.project(tmp_path)
    recs = TE._p1_only(TE.good_records())
    TE.run_dir(root, "order", recs + [{"kind": "begin", "it": "IT-01", "pattern": "P3", "no": 1, "at": recs[-1]["at"]}])
    assert TE._p1(root)["verdict"] == "OK"


def test_版が_2_つ以上混ざる段は_版の一覧を出して知らせ_止めない(tmp_path):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    TE.run_dir(root, "order-2", [r for r in _ok_records() if r["pattern"] == "P3"], TE.LATE)
    SR.collect(root)
    assert _passes(root, "内部結合テスト") == (True, True)
    got = [msg for lv, _, _, msg in SR.check(root) if lv == "warn" and "版" in msg]
    assert len(got) == 1 and all(x in got[0] for x in ("abc1234", "def5678", "2 つ")), got
    assert all(x in TG._phase(root, "内部結合テスト")[1] for x in ("abc1234", "def5678"))
    files, _ = SR.build(root, {"id": "DOC-T21", "name": "テスト結果報告書"}, root / "o", "2028-03-10")
    text = "\n".join(str(c.value) for w in load_workbook(files[0]) for r in w.iter_rows() for c in r if c.value)
    assert "abc1234" in text and "def5678" in text
    one = TG.staged(tmp_path / "one", levels=("内部結合テスト",))
    SR.collect(one)
    assert not [m for _, _, _, m in SR.check(one) if "版" in m]


@pytest.mark.parametrize("commit, ok", [("abc1234", True), ("abc1234" + "0" * 33, True), ("def5678", False), (None, False), ("", False)])
def test_単体テストは_回の頭と違う版か_版の分からない結果を_OK_にしない(tmp_path, commit, ok):
    root = _unit_stage(tmp_path, junit=False)
    _junit(root, commit=commit)
    st = EB.unit_results(root, root / "out/evidence/unit/junit.xml")
    assert ({g["result"] for g in st["got"].values()} == {"OK"}) == ok and bool(st["errors"]) != ok, st


@pytest.mark.parametrize("stamp, head", [("2099-01-01T00:00:00+09:00", None), ("2099-01-01T00:00:00+09:00", "2098-12-31T00:00:00+09:00")])
def test_単体テストも_未来の時刻の結果を_OK_にしない(tmp_path, stamp, head):
    root = _unit_stage(tmp_path, junit=False)
    _junit(root, stamp=stamp, head=dict(TE.RUN, started=head) if head else None)
    st = EB.unit_results(root, root / "out/evidence/unit/junit.xml")
    assert {g["result"] for g in st["got"].values()} == {"未実施"} and st["errors"]


def test_pytest_の結果の_XML_に_回した時の_commit_が入る(tmp_path):
    """案件に配る tests/conftest.py が書く。回の頭を使い回して pytest だけを回し直したことを、これで見分ける。"""
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests/conftest.py").write_text((ROOT / "tests/conftest.py").read_text(encoding="utf-8"), encoding="utf-8")
    (tmp_path / "tests/test_a.py").write_text("def test_ut_001_x():\n    assert 1\n", encoding="utf-8")
    _git(tmp_path, "init", "-q")
    _git(tmp_path, "add", "-A")
    _git(tmp_path, "commit", "-qm", "1")
    import sys
    subprocess.run([sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--rootdir", str(tmp_path), "--junitxml", str(tmp_path / "j.xml"), "tests"],
                   cwd=tmp_path, capture_output=True, text=True, timeout=60)
    assert f'name="commit" value="{_git(tmp_path, "rev-parse", "HEAD")}"' in (tmp_path / "j.xml").read_text(encoding="utf-8")


# ---------------------------------------------------------------- 注意に出す（止めない）: 同じ画像・前後とも 0 行の DB
def test_同じ回の同じ画像と_前後とも_0_行の_DB_は_注意に出し_判定は変えない(tmp_path):
    root = TE.data_project(tmp_path, evidence=TG.NEED)
    recs = TE._p1_only(TE.good_records())
    d = root / "out/evidence/order"
    d.mkdir(parents=True)
    for n, r in enumerate(x for x in recs if x.get("image")):
        TE.png(d / r["image"], 32, 20, (n * 40, 0, 0))
    (d / "IT-01_P01_S02.log").write_text("api | POST /orders 201\n", encoding="utf-8")
    (d / "IT-01_P01_S02.db.json").write_text(json.dumps(TG._db(after=[]), ensure_ascii=False), encoding="utf-8")
    recs[1] |= {"log": "IT-01_P01_S02.log", "db": "IT-01_P01_S02.db.json"}
    TE.run_dir(root, "order", recs, images=False)
    warns = lambda: [m for lv, _, m in EB.check(root) if lv == "warn"]   # noqa: E731
    assert TE._p1(root)["verdict"] == "OK" and any("0 行" in m and "order_header" in m for m in warns()) and not any("同じ画像" in m for m in warns())
    for r in recs:
        r.pop("sha256", None)
        if r.get("image"):
            TE.png(d / r["image"], 32, 20)
    TE.run_dir(root, "order", recs, images=False)
    same = [m for m in warns() if "同じ画像" in m]
    assert TE._p1(root)["verdict"] == "OK" and len(same) == 1 and "IT-01_P01_S01.png" in same[0], same


# ---------------------------------------------------------------- 軸: 伏せる値の書き方
SECRET = "q9w8e7r6t5y4u3i2"
NAMES = ["cookie", "Cookie", "set-cookie", "authorization", "Authorization", "proxy-authorization", "password", "api_key", "token", "session", "X-Amz-Signature", "PHPSESSID", "AccountKey"]


def _in_json(name: str) -> dict[str, str]:
    one, deep = {name: SECRET}, {"level": "INFO", "headers": {"host": "x", name: SECRET}, "n": 1}
    return {"空白あり": json.dumps(one), "空白なし": json.dumps(one, separators=(",", ":")), "字下げ": json.dumps(one, indent=2), "入れ子": json.dumps(deep), "入れ子の字下げ": json.dumps(deep, indent=2),
            "前に文がある": "api-1  | 2028-02-15T10:00:01Z " + json.dumps(deep), "文字にした JSON": json.dumps({"body": json.dumps(one)}), "コロンの前に空白": f'{{"{name}" : "{SECRET}"}}',
            "配列の中": json.dumps({name: [SECRET, SECRET + "2"]}), "配列の字下げ": json.dumps({name: [SECRET, SECRET + "2"]}, indent=2), "二重の配列": json.dumps({name: [["a"], [SECRET]]}),
            "中の中": json.dumps({name: {"a": {"b": "x"}, "c": SECRET}}), "名前と値の組の配列": json.dumps({"headers": [["host", "x"], [name, SECRET]]}),
            "name と value": json.dumps({"headers": [{"name": name, "value": SECRET}]}), "Python の書き方": str(deep), "Python の組": str([("x", 1), (name, SECRET)]), "バイト列の組": str([(name.encode(), SECRET.encode())]),
            "行の頭に印のある字下げ": "\n".join("api-1  | " + ln for ln in json.dumps({name: {"value": SECRET}}, indent=2).splitlines()),
            "途中で切れた JSON": json.dumps(deep)[:-3], "k=v": f"{name}={SECRET}", "見出し": f"{name}: {SECRET}"}


@pytest.mark.parametrize("name", NAMES)
def test_伏せる名前の値は_JSON_の書き方によらず伏せ_2_回通しても変わらず_JSON_のまま(name):
    left, moved, broken = [], [], []
    for shape, text in _in_json(name).items():
        got = EC.scrub(text)
        if SECRET in got or EC.leaks(got) or not EC.leaks(text):
            left.append((shape, got))
        if EC.scrub(got) != got:
            moved.append((shape, got))
        if shape in ("空白あり", "空白なし", "字下げ", "入れ子", "文字にした JSON", "名前と値の組の配列"):
            try:
                json.loads(got)
            except ValueError:
                broken.append((shape, got))
    assert (left, moved, broken) == ([], [], [])


@pytest.mark.parametrize("text, secret", [
    ("Cookie: sid=3f9a8b7c; lang=ja", "3f9a8b7c"), ("authorization:   Token abcd-EFGH", "abcd-EFGH"), ("GET /x?PHPSESSID=abcdef0123", "abcdef0123"), ("GET /cb?code=SplxlOBeZQQYbYS6&state=xyz", "SplxlOBe"),
    ("GET /cb?state=xyz&code=SplxlOBeZQQYbYS6", "SplxlOBe"), ("https://s3/x?X-Amz-Signature=0f3a9cdeadbeef", "0f3a9cde"), ("AccountName=app;AccountKey=abcd1234abcd==;", "abcd1234"), ("X-Auth-Key: abcdef0123456789", "abcdef01"),
    ("connect.sid=s%3Aabcdef0123", "abcdef0123"), ("q=%7B%22password%22%3A%22hunter2%22%7D", "hunter2"), ("psql --password hunter2secret -h db", "hunter2"),
    ("INSERT INTO users (email, password) VALUES ('a', 'hunter2secret')", "hunter2"), ('{"taro@example.com": {"role": "admin"}}', "taro@")])
def test_前に漏れていた形も伏せる(text, secret):
    got = EC.scrub(text)
    assert secret not in got and EC.leaks(text) and not EC.leaks(got) and EC.scrub(got) == got, got


@pytest.mark.parametrize("text", [
    '{"order_no": "J0000001", "amount": 9000, "items": [["A-1", 2], ["B-2", 3]]}', "api-1  | [INFO] POST /orders 201 12ms", "code=A001 のマスタを開く", "GET /items?code=H000000001", "status=確定 qty=10",
    '{"item_name": "テスト品 X", "warehouse": "東倉庫"}', "token の検証に成功した", "パスワードは 8 文字以上", '{"password": null, "token": ""}', "session started", "signature の照合は省いた", "2028-02-15T10:00:01Z ok",
    '{"columns": ["contact_tel", "memo"]}', "array[0] = {1, 2}"])
def test_業務の値と_値でない言葉は_伏せず_漏れとも数えない(text):
    assert EC.scrub(text) == text and not EC.leaks(text)


def test_崩れた書き方でも_伏せた後に見つける側が鳴らず_2_回目で変わらない():
    """書き方の部品を無作為につなぐ（種は固定）。読めない形は行ごと伏せるので、直しようの無い誤りが残らない。"""
    import random
    rnd, wrong = random.Random(1), []
    parts = ["[INFO]", "{", "}", "[", "(", ")", '"cookie":', "'password':", "token=", "abc123def", "'x'", '"y"', ",", ";", "Cookie: a=b", "\n", "api-1  | ", '{"a":1}', '["cookie","zzzz9999"]',
             ":", "=", "9000.00", '\\"', "＊伏せ＊", "code=A1", "taro@example.com"]
    for _ in range(3000):
        text = "".join(rnd.choice(parts) + rnd.choice(["", " "]) for _ in range(rnd.randint(2, 9)))
        got = EC.scrub(text)
        if EC.leaks(got) or "taro@" in got or EC.scrub(got) != got:
            wrong.append((text, got))
    assert wrong == []


def test_見つける側は_伏せる側の関数を使わない(monkeypatch):
    """伏せる側が素通しになっても、見つける側が鳴る（同じ関数で両方を見ると、漏れを見つけられない）。"""
    for f in ("_text", "_pairs"):
        monkeypatch.setattr(EC, f, lambda t: t)
    silent = [(n, s) for n in NAMES for s, t in _in_json(n).items() if not EC.leaks(t)]
    assert silent == []
    assert EC.leaks("連絡先 taro.yamada@example.com") and EC.leaks("090-1234-5678 に電話") and EC.leaks('{"cookie":＊伏せ＊"sid=abcdef"}')


@pytest.mark.parametrize("column, label", [("tanto_nm", ""), ("kokyaku_mei", ""), ("user_nm", ""), ("jusho", ""), ("col_07", "担当者名"), ("col_08", "お客様の電話番号")])
def test_DB_の列は_略した名前でも_論理名からでも伏せる(tmp_path, column, label):
    root = TE.data_project(tmp_path)
    f = next(p for p in root.glob("specs/design/*/entities/*.yaml") if "order_header" in p.read_text(encoding="utf-8"))
    _edit(root, str(f.relative_to(root)), lambda d: d["attributes"].append({"name": label or "列", "column": column}))
    personal = EC.entities(root)["order_header"]["personal"]
    rows, masked = EC.mask_rows([{"order_no": "J1", column: "山田太郎"}], personal)
    assert rows == [{"order_no": "J1", column: EC.MASK}] and masked == [column]


@pytest.mark.parametrize("secret", ["taro.yamada@example.com", "sk-abcdefghijklmnopqrstuvwxyz", "090-1234-5678", "password=hunter2secret"])
def test_例外の文は_切る前に伏せ_切れ目に値の一部を残さない(secret):
    part = secret[:12]
    for pad in range(240, 300):
        text = next(iter(EC.stop_mark(ValueError("x" * pad + " " + secret)).values()))
        assert part not in text and len(text) <= 300 and not EC.leaks(text), (pad, text[-40:])


# ---------------------------------------------------------------- 冊に出す文と形
@pytest.mark.parametrize("value", ["#N/A", "#REF!", "#DIV/0!", "=1+1"])
def test_誤りの値や式に見える文字は_文字のまま入る(tmp_path, value):
    root = TE.project(tmp_path)
    recs = TE._p1_only(TE.good_records())
    recs[-1]["actual"] = value
    TE.run_dir(root, "order", recs)
    wb = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))
    cells = [c for ws in wb for r in ws.iter_rows() for c in r if c.value == value]
    assert cells and all(c.data_type == "s" for c in cells)


def test_長い手順の文でも_行の高さは_Excel_の上限を超えず_写しと見出しは_1_頁に収まる(tmp_path):
    root = TE.project(tmp_path)
    _edit(root, EB.SPEC, lambda d: d["items"][0]["patterns"][0]["steps"].__setitem__(0, "長い手順の文を入れる。" * 300))
    TE.run_dir(root, "order", TE._p1_only(TE.good_records()))
    wb = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))
    assert max((d.height or 0) for ws in wb for d in ws.row_dimensions.values()) <= DL.MAX_ROW_PT
    assert _cut_images(wb["2-1.P1 通常の受注が確定する"]) == []


def test_備考と止まった理由に_内部の語と手元のパスを出さない(tmp_path):
    texts = []
    for n, ran in enumerate(TG.RAN.values()):
        root, _ = TG.outer(tmp_path / str(n), ran, [("本物", "OK")])
        texts += _all_text(root)
    root = TE.project(tmp_path / "stop")
    recs = TE._p1_only(TE.good_records())[:2]
    recs[1] = {k: v for k, v in recs[1].items() if k != "image"} | {"error": f"AssertionError: assert 1 == 2 {HOME}/tests/e2e/test_x.py:12"}
    TE.run_dir(root, "order", recs)
    texts += _all_text(root)
    bad = [t for t in texts if re.search(r"\bran\b|原本|/home\b|/Users\b|[A-Z]:\\", t)]
    assert bad == [] and any("test_x.py:12" in t for t in texts)
    assert HOME not in next(iter(EC.stop_mark(ValueError(f"x {HOME}/a.py")).values()))


def _all_text(root: pathlib.Path) -> list[str]:
    return [str(c.value) for p in EB.build_it_levels(root, root / "b", today="2028-02-16") for ws in load_workbook(p) if not ws.title.startswith(("表紙", "出典"))
            for r in ws.iter_rows() for c in r if c.value is not None]


def test_同じ番号が_2_つの段にあれば_成績書の道具も段の検査も誤りにする(tmp_path, capsys):
    root = TG.staged(tmp_path, levels=("内部結合テスト",))
    SR.collect(root)
    assert TG._stage_errors(root) == []
    _edit(root, TG.XT, lambda d: d["items"][0].update(id="IT-01"))
    assert any("IT-01" in e and "両方" in e for e in TG._stage_errors(root)), TG._stage_errors(root)
    assert EB.main(["it", "--root", str(root), "--date", "2028-02-16"]) == 1
    said = capsys.readouterr().out
    assert any("[誤り]" in x and "IT-01" in x and "両方" in x for x in said.splitlines()), said   # 片方の段の冊から消えることを、冊を作る道具が言う


# ---------------------------------------------------------------- 本物の Excel で見た所（V1〜V4）
def _cut_images(ws) -> list[tuple]:
    """頁の境にかかる画像（見出しの行から画像の下の端まで）。頁の境は、手で入れた改頁だけを数え、1 頁に入る高さを超える頁も崩れとする。"""
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    tops = [1] + sorted(int(b.id) + 1 for b in ws.row_breaks.brk)
    bad = [("頁が高すぎる", a) for a, b in zip(tops, tops[1:] + [ws.max_row + 1]) if DL.rows_pt(ws, a, b - 1) > room + 1]
    for im in ws._images:
        top, need = im.anchor._from.row, im.anchor.ext.cy / 12700   # 見出しの行（画像の 1 つ上）
        page = max(t for t in tops if t <= top)
        if DL.rows_pt(ws, page, top) + need * EB.ROW_SLACK > room or any(top < t for t in tops if t <= top + 1):
            bad.append(("画像が切れる", top))
    return bad


@pytest.mark.parametrize("lines", range(0, 24, 3))
@pytest.mark.parametrize("size", [(1280, 800), (390, 844), (1280, 4000)], ids=["横長", "スマートフォン", "縦に長い"])
def test_V1_画面の写しは_見出しと一緒に_1_頁に収まり_頁の境は全部手で入れる(tmp_path, lines, size):
    """前の表の高さを少しずつ変え、どこで頁が終わっても切れないことを見る（切れた冊は、頁の終わりの空きの行に境が落ちていた）。"""
    root = TE.project(tmp_path)
    _edit(root, EB.SPEC, lambda d: d["items"][0]["patterns"][0].update(input=[f"入力 {i}" for i in range(lines + 1)]))
    recs = TE._p1_only(TE.good_records())
    d = TE.run_dir(root, "order", recs, images=False)
    for r in recs:
        if r.get("image"):
            TE.png(d / r["image"], *size)
    TE.seal(root, d)
    wb = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))
    ws = wb["2-1.P1 通常の受注が確定する"]
    assert len(ws._images) == 4 and _cut_images(ws) == []
    assert [r for r in range(1, ws.max_row + 1) if ws.row_dimensions[r].height is None] == []   # 高さの無い行は、表示する側で高さが変わり、境がずれる


@pytest.mark.parametrize("left", [30, 12, 1, 0.1])
def test_V1_表の下の空きの行だけを_次の頁の頭に送らない(left):
    """表が頁の端ちょうどで終わると、下の空きの行から次の頁が始まる。そのときは見出しから頁を始める。"""
    ws = Workbook().active
    room = DL.page_room_pt(ws, EB.PRINT_SCALE)
    for r in range(1, 41):   # 表（行 1〜40）・空き（41）・見出しと写し（42〜44）
        ws.cell(row=r, column=1, value=f"行 {r}")
        ws.row_dimensions[r].height = (room - left) / 40   # 表の下に left pt だけ残る
    ws.row_dimensions[41].height = 12
    for r in (42, 43, 44):
        ws.cell(row=r, column=1, value="写し")
        ws.row_dimensions[r].height = 60
    EB._page_groups(ws, [((1,), [("img", 42, 44, 44)])])
    EB._fix_breaks(ws, 44)
    tops = [int(b.id) + 1 for b in ws.row_breaks.brk]
    assert tops == [42], tops


def test_V2_日付と実施者の名前が_語の途中で折れない幅にする(tmp_path):
    need = DL.date_width(10)   # 本物の Excel で測った、10pt の日付（92 px）が入る幅。「（Playwright）」も同じ長さ
    cols = dict(EB.PAT_COLS)
    assert cols["時刻・記録"] >= need + 0.5 and sum(cols.values()) == 61
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    ws = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))["1.結果の一覧"]
    head = {c.value: ws.column_dimensions[c.column_letter].width for c in ws[4]}
    assert list(head) == ["No.", "パターン", "観点", "判定", "実施日時", "実施者", "実施の回", "不具合 No.", "備考"]
    assert head["実施日時"] >= need + 0.5 and head["実施者"] >= need + 0.5 and sum(head.values()) <= EB.WIDE


def test_V2_備考の決まった文は_語の途中で折れない幅にする(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", [r for r in TE.good_records() if r["pattern"] == "P1"])
    ws = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))["1.結果の一覧"]
    c = next(c for c in ws["I"] if c.value == "実施の記録が無い")   # 記録の無いパターンの全部の行に出る文
    assert DL.text_lines(c.value, DL.text_width_pt(ws, ws.column_dimensions["I"].width, c.alignment.indent), c.font.sz) == 1


def test_画像は撮れたが_求めていない記録の取り込みで失敗した手順は_OK_にしない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    assert TE._p1(root)["verdict"] == "OK"
    f = root / "out/evidence/order/results.jsonl"
    rows = [json.loads(x) for x in f.read_text(encoding="utf-8").splitlines()]
    step = next(r for r in rows if r["kind"] == "step" and r["pattern"] == "P1")
    step["capture_error"] = "RuntimeError: ログを取れない"
    f.write_text("".join(json.dumps(r, ensure_ascii=False) + "\n" for r in rows), encoding="utf-8")
    TE._not_ok(root, "取り込みの失敗")


def test_V3_手順と期待値の題は_証跡の見出しと同じ間を空けて表の上に置く(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records())
    ws = load_workbook(next(p for p in EB.build_it(root, root / "b", today="2028-02-16") if "_IT-01_" in p.name))["2-1.P1 通常の受注が確定する"]
    rows = {str(c.value): c for c in ws["A"] if c.value}
    shot = next(c for v, c in rows.items() if v.startswith("【画面】"))
    gap = ws.row_dimensions[shot.row].height - DL.row_height_pt(str(shot.value).count("\n") + 1, 10)
    for title in (EB.STEP_LEAD, "期待値と結果"):
        c = rows[title]
        assert ws.row_dimensions[c.row].height - DL.row_height_pt(1, 10) >= gap > 0 and c.alignment.vertical == "top", title


@pytest.mark.parametrize("tag, want", [("spec/v1", "設計書は承認した時点の版"), ("spec/v3", "設計書は承認した時点の版（第 3 版）")])
def test_V4_版の欄の文は_承認を_2_度言わない(tag, want):
    assert EB._run_text([dict(TE.RUN, spec_tag=tag)]) == f"{want}、プログラムは版 abc1234"
