"""前の構成の deliverables/ を新しい構成に移す（tools/deliverable_paths.py の migrate。backlog 123。定義の 6.5）。

前の構成の案件は relayout_case.legacy_case が作る（前のパスと移す先は relayout_case.MOVES に固定して持つ）。
道具の呼び方: `deliverable_paths.py migrate --root <案件>`（続きから・べき等）・`migrate --undo`（移す前に戻す）。
"""
import hashlib
import importlib
import pathlib

import pytest
import relayout_case as C

def dp():
    return importlib.import_module("deliverable_paths")


def snapshot(base: pathlib.Path) -> dict[str, str]:
    return {p.relative_to(base).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest() for p in base.rglob("*") if p.is_file()}


def migrate(root: pathlib.Path, *args: str) -> int:
    return dp().main(["migrate", "--root", str(root), *args])


def moved(before: dict[str, str]) -> dict[str, str]:
    """移した後の期待（移し替えの記録を除く）。"""
    return {C.MOVES.get(k, k): v for k, v in before.items()}


def after(base: pathlib.Path) -> dict[str, str]:
    return {k: v for k, v in snapshot(base).items() if k != "_移動の記録.yaml"}


def test_土台は前の構成の全部のファイルを作り_移す先は_1_対_1(tmp_path):
    root = C.legacy_case(tmp_path)
    assert C.tree(root / "deliverables") == sorted([*C.MOVES, *C.STAYS])
    assert len(set(C.MOVES.values())) == len(C.MOVES) and not set(C.MOVES) & set(C.MOVES.values())


def test_全部を新しい置き場所に移し_中身は変えない(tmp_path):
    root = C.legacy_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert migrate(root) == 0
    assert after(out) == moved(before)
    assert not any((out / x).exists() for x in ("10-pm", "20-requirements", "30-design", "40-test"))
    assert (out / "_移動の記録.yaml").is_file()


def test_様式の名前を外した版で作り直した案件も_同じ置き場所に移す(tmp_path):
    root = C.legacy_case(tmp_path, C.MOVES_074)
    out = root / "deliverables"
    before = snapshot(out)
    assert set(C.MOVES_074) != set(C.MOVES) and sorted(C.MOVES_074.values()) == sorted(C.MOVES.values())
    assert migrate(root) == 0
    assert after(out) == {C.MOVES_074.get(k, k): v for k, v in before.items()}


def test_2_回目は何もしない(tmp_path):
    root = C.legacy_case(tmp_path)
    assert migrate(root) == 0
    first = snapshot(root / "deliverables")
    assert migrate(root) == 0
    assert snapshot(root / "deliverables") == first


def test_移す先に別の中身があれば_1_件も動かさず止まる(tmp_path, capsys):
    root = C.legacy_case(tmp_path)
    out = root / "deliverables"
    old = "10-pm/DOC-P01_PJ計画書.html"
    (out / C.MOVES[old]).parent.mkdir(parents=True)
    (out / C.MOVES[old]).write_text("別の中身", encoding="utf-8")
    before = snapshot(out)
    assert migrate(root) != 0
    assert snapshot(out) == before
    msg = capsys.readouterr().out
    assert old in msg and C.MOVES[old] in msg


@pytest.mark.parametrize("stop", [1, len(C.MOVES) // 2, len(C.MOVES) - 1])
def test_途中で止まったら_続きから移すか_戻せる(tmp_path, monkeypatch, stop):
    import os
    real, n = os.replace, {"n": 0}

    def failing(src, dst):
        if n["n"] == stop:
            raise OSError("途中で止めた")
        n["n"] += 1
        real(src, dst)

    for name in ("go_on", "undo"):
        root = C.legacy_case(tmp_path / name)
        out = root / "deliverables"
        before = snapshot(out)
        n["n"] = 0
        with monkeypatch.context() as mp:
            mp.setattr(dp().os, "replace", failing)
            with pytest.raises(OSError):
                migrate(root)
        if name == "go_on":
            assert migrate(root) == 0
            assert after(out) == moved(before)
        else:
            assert migrate(root, "--undo") == 0
            assert after(out) == before
