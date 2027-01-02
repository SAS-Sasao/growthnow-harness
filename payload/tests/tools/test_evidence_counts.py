"""集計した件数が、後から黙って合格に戻らないこと（NG の回を消して集計し直す・集計の後に回答待ちを足す）。

どれも、記録の無い PC（CI など）でも止まることを見る。
"""
import pathlib
import subprocess

import pytest
import yaml

import evidence_book as EB
import phase_close as PC
import stage_report as SR
import test_evidence_axes as TA
import test_evidence_book as TE
import test_evidence_gate as TG
from test_evidence_book import clock  # noqa: F401  時計を見本の日付に合わせる

LV = "内部結合テスト"
THIRD = dict(TE.LATE, started="2028-02-17T10:00:00+09:00", finished="2028-02-17T10:20:00+09:00")


def _hide(root: pathlib.Path, name: str) -> None:
    (root / "out/evidence" / name).rename(root / f"out/別の場所-{name}")


def _ng_then_gone(root: pathlib.Path) -> pathlib.Path:
    """OK の回 → 後の NG の回を集計 → NG の回のフォルダだけを除いて、集計し直す。"""
    TE.run_dir(root, "order-2", TE.good_records(), TE.LATE)   # P2 か P3 に NG がある
    SR.collect(root)
    assert TA._passes(root, LV) == (True, True) or SR.counted(root)[0][LV]["ng"] > 0
    _hide(root, "order-2")
    return root


@pytest.mark.parametrize("records", ["ある", "無い"])
def test_NG_の回を除いて集計し直しても_前の回の_OK_では合格に戻らない(tmp_path, records):
    root = TG.staged(tmp_path, levels=(LV,))
    SR.collect(root)
    assert TA._passes(root, LV) == (True, True)
    _ng_then_gone(root)
    said = SR.collect(root)
    assert "order-2" in said, said   # 集計した時にも、無くなった回の名前を言う
    SR.collect(root)   # もう 1 回集計しても、消えない
    if records == "無い":
        _hide(root, "order")
    errs = TG._stage_errors(root)
    assert any("前に集計した回より古い" in e and "次に打つ物" in e for e in errs), errs
    assert TA._passes(root, LV) == (False, False)


def test_NG_の後に取り直した新しい回なら_前の回のフォルダが無くても合格(tmp_path):
    root = _ng_then_gone(TG.staged(tmp_path, levels=(LV,)))
    TE.run_dir(root, "order-3", TA._ok_records(), THIRD)
    SR.collect(root)
    assert TA._passes(root, LV) == (True, True), TG._stage_errors(root)


def test_NG_の回のフォルダを戻せば_NG_のまま(tmp_path):
    root = _ng_then_gone(TG.staged(tmp_path, levels=(LV,)))
    SR.collect(root)
    (root / "out/別の場所-order-2").rename(root / "out/evidence/order-2")
    SR.collect(root)
    assert SR.counted(root)[0][LV]["ng"] == 1 and not any("古い" in e for e in TG._stage_errors(root))


def test_単体テストも_前に集計した回より古い結果に戻したら合格にならない(tmp_path):
    root = TA._unit_stage(tmp_path)
    SR.collect(root)
    old = {n: (root / "out/evidence/unit" / n).read_bytes() for n in ("run.json", "junit.xml")}
    assert TA._passes(root, "単体テスト") == (True, True)
    TA._junit(root, commit=TE.LATE["commit"], stamp="2028-02-16T10:05:00+09:00", head=TE.LATE)
    SR.collect(root)
    assert TA._passes(root, "単体テスト") == (True, True), TG._stage_errors(root)
    for n, b in old.items():
        (root / "out/evidence/unit" / n).write_bytes(b)
    SR.collect(root)
    assert TA._passes(root, "単体テスト") == (False, False)


CHANGES = {
    "回答待ち": lambda it: it["patterns"][0].update(pending=["INQ-145"]),
    "シナリオの回答待ち": lambda it: it.update(pending=["INQ-145"]),
    "取る物を足す": lambda it: it["patterns"][0].update(evidence=[{"step": 1, "log": True}]),
}


@pytest.mark.parametrize("records", ["ある", "無い"])
@pytest.mark.parametrize("change", CHANGES)
def test_集計の後に_判定を変える欄を足したら_記録の無い_PC_でも合格にならない(tmp_path, change, records):
    root = TG.staged(tmp_path, levels=(LV,))
    SR.collect(root)
    assert TA._passes(root, LV) == (True, True)
    if records == "無い":
        _hide(root, "order")
    TA._edit(root, EB.SPEC, lambda d: CHANGES[change](d["items"][0]))
    assert TA._passes(root, LV) == (False, False), change
    assert any("IT-01 P1" in e for e in TG._stage_errors(root))


def test_判定を変えない欄を直しても_集計し直しにならない(tmp_path):
    root = TG.staged(tmp_path, levels=(LV,))
    SR.collect(root)
    TA._edit(root, EB.SPEC, lambda d: d["items"][0]["patterns"][0].update(decided_by=["DC-001"]))
    assert TA._passes(root, LV) == (True, True), TG._stage_errors(root)


def test_フェーズ完了の文にも_古い回に戻ったことが出る(tmp_path):
    root = _ng_then_gone(TG.staged(tmp_path, levels=(LV,)))
    SR.collect(root)
    row = TG._phase(root, LV)
    assert row[0] == PC.UNMET and "前に集計した回より古い" in row[1], row


# ---------------------------------------------------------------- フェーズの完了: 決まらない段の名前・テストでないフェーズ
def _row(root: pathlib.Path, name: str, names: list[str]):
    """大日程に names のフェーズがある案件で、name のフェーズの「テストの段が終わっている」の行（無ければ None）。"""
    plan = {"master_schedule": {"phases": [{"id": f"PH-{i}", "name": n} for i, n in enumerate(names)]}}
    (root / PC.PLAN).parent.mkdir(parents=True, exist_ok=True)
    (root / PC.PLAN).write_text(yaml.safe_dump(plan, allow_unicode=True), encoding="utf-8")
    _, _, results, _ = PC.evaluate(root, {"id": f"PH-{names.index(name)}", "name": name}, [], None)
    return next(((r, why) for c, r, why in results.values() if c.get("check") == "テストの結果"), None)


@pytest.mark.parametrize("phase", ["結合テスト", "内部結合テスト"])
@pytest.mark.parametrize("verdict", ["不合格", "", "合格"])
def test_段の決まらないテストが残るうちは_満たすと言わず_名前と直し方を出す(tmp_path, phase, verdict):
    root = TG.staged(tmp_path, levels=(LV, "連携テスト"))
    TG._stage(root, n=1, verdict=verdict)
    SR.collect(root)
    r, why = _row(root, phase, [phase])
    assert r != PC.MET and "連携テスト" in why and "test_level" in why, (r, why)


def test_決まらない段に_test_level_を書けば_その段の判定で決まる(tmp_path):
    root = TG.staged(tmp_path, levels=(LV, "連携テスト"))
    TG._stage(root, n=1, test_level="外部結合テスト")
    SR.collect(root)
    assert _row(root, "結合テスト", ["結合テスト"])[0] == PC.MET
    TG._stage(root, n=1, verdict="不合格")
    assert _row(root, "結合テスト", ["結合テスト"])[0] == PC.UNMET


def test_どのフェーズにも当たらない段は_テストのフェーズの根拠に出す(tmp_path):
    root = TG.staged(tmp_path, levels=(LV, "性能テスト"))
    TG._stage(root, n=1, test_level="総合テスト", verdict="不合格")
    SR.collect(root)
    r, why = _row(root, LV, ["要件定義", LV])
    assert r == PC.MET and "どのフェーズにも当たらない段" in why and "性能テスト（不合格）" in why, why
    r, why = _row(root, LV, ["要件定義", LV, "総合テスト"])
    assert "性能テスト" not in why, why


PLANS = [["準備", "要件定義", "実装", "結合試験", "総合試験", "受入試験", "保守"], ["準備", "要件定義", "実装", "内部結合テスト", "総合テスト", "本番稼働"]]


@pytest.mark.parametrize("names", PLANS)
def test_テストでないフェーズには_テストの行を出さず_テストのフェーズには必ず出す(tmp_path, names):
    root = TG.staged(tmp_path, levels=(LV, "連携テスト"))
    SR.collect(root)
    got = {n: _row(root, n, names) for n in names}
    assert [n for n in ("準備", "要件定義", "保守", "本番稼働") if got.get(n)] == []
    assert [n for n in names if "試験" in n or "テスト" in n if not got[n]] == []


def test_テストの名前のフェーズが_1_つも無い大日程では_関門の行を黙って消さない(tmp_path):
    root = TG.staged(tmp_path, levels=(LV, "連携テスト"))
    SR.collect(root)
    assert _row(root, "つなぎの確認", ["準備", "つなぎの確認"]) is not None


def test_段と同じ名前のフェーズには_テストの語が無くても行を出す(tmp_path):
    root = TG.staged(tmp_path, levels=("ITa",))
    assert _row(root, "ITa", ["準備", "ITa", "総合テスト"]) is not None
    assert _row(root, "準備", ["準備", "ITa", "総合テスト"]) is None


def test_Git_に無い版の理由の文は_空白で始まらない(tmp_path):
    root = TE.project(tmp_path)
    TE.run_dir(root, "order", TE.good_records(), dict(TE.LATE, commit="0000000"))
    for args in (["init", "-q"], ["-c", "user.name=x", "-c", "user.email=x@example.com", "commit", "-q", "--allow-empty", "-m", "x"], ["tag", TE.LATE["spec_tag"]]):
        subprocess.run(["git", "-C", str(root), *args], check=True)
    whys = [f["why"] for f in EB.inspect(root, EB.load_spec(root), EB.load_runs(root / EB.EVIDENCE)) if "Git に無い" in str(f["why"])]
    assert whys and [w for w in whys if w != w.strip()] == [], whys
