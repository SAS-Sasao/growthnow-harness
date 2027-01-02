"""集計した件数が、後から黙って合格に戻らないこと（NG の回を消して集計し直す・集計の後に回答待ちを足す）。

どれも、記録の無い PC（CI など）でも止まることを見る。
"""
import pathlib

import pytest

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
