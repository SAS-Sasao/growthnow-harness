"""前の構成の deliverables/ を新しい構成に移す（tools/deliverable_paths.py の migrate。backlog 123。定義の 6.5）。

前の構成の案件は relayout_case.legacy_case が作る（前のパスと移す先は relayout_case.MOVES に固定して持つ）。
道具の呼び方: `deliverable_paths.py migrate --root <案件>`（続きから・べき等）・`migrate --undo`（移す前に戻す）。
"""
import hashlib
import re
import importlib
import pathlib

import pytest
import relayout_case as C
import yaml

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


def test_土台の台帳は同じ中身を_1_回だけ作り_案件ごとに別のファイルで置く(tmp_path, monkeypatch):
    """台帳を作るのに 1 冊で約 1 秒かかる。案件ごとに作り直すと、このファイルだけで CI の 1 組の時間を決めてしまう。"""
    import review_sheet
    made = []

    def build(p, d, people, lists, today, internal):
        made.append((d["id"], internal))
        p.write_text(f"{d} {people} {lists} {today} {internal}", encoding="utf-8")
    monkeypatch.setattr(C, "_LEDGERS", {})
    monkeypatch.setattr(review_sheet, "build", build)

    def ledgers(root):
        return {p: p.read_text(encoding="utf-8") for d in ("_review", "_レビュー") for p in root.rglob(f"{d}/**/*.xlsx") if "集計" not in p.name}
    one, two = C.legacy_case(tmp_path / "1"), flat_case(tmp_path / "2")
    assert len(ledgers(two)) > len(ledgers(one)) == 2 * (len(C.TEMPLATES) + len(C.RECEIVED))
    assert len(made) == len(set(made)) < len(ledgers(one))
    for p, body in {**ledgers(one), **ledgers(two)}.items():   # どの台帳も、そのファイルの ID と、社内の台帳かに合う中身
        did = re.search(r"DOC-(?!P15)[A-Z]\d+", p.name).group(0)
        assert body == f"{ {'id': did, 'name': did} } [] None {C.TODAY} {review_sheet.is_internal(p)}", p
    first = min(ledgers(one))
    first.write_text("書き換えた", encoding="utf-8")   # 1 つの案件で書き換えても、ほかの案件に響かない
    three = C.legacy_case(tmp_path / "3")
    assert (three / first.relative_to(one)).read_text(encoding="utf-8") != "書き換えた"


def test_土台の使い回した台帳は_道具で作り直した物と同じ(tmp_path, monkeypatch):
    """作る道具が、覚える鍵に無い物（置き場所など）にも依るようになったら、使い回しをやめるか鍵に足す。"""
    import review_sheet
    monkeypatch.setattr(C, "_LEDGERS", {})
    for d in ("はじめ", "別の場所", "作り直し"):
        (tmp_path / d).mkdir()
    C._ledger(tmp_path / "はじめ/DOC-R01_レビュー指摘表.xlsx", "DOC-R01")
    kept, fresh = tmp_path / "別の場所/DOC-R01_レビュー指摘表.xlsx", tmp_path / "作り直し/DOC-R01_レビュー指摘表.xlsx"
    C._ledger(kept, "DOC-R01")
    review_sheet.build(fresh, {"id": "DOC-R01", "name": "DOC-R01"}, [], None, C.TODAY, internal=review_sheet.is_internal(fresh))
    assert len(C._LEDGERS) == 1 and kept.read_bytes() == fresh.read_bytes()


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


def test_移し替えの記録に_lock_の版を残す(tmp_path):
    root = C.legacy_case(tmp_path)
    (root / ".harness").mkdir()
    (root / ".harness/lock.yaml").write_text("harness_version: 9.8.7\nfiles: {}\n", encoding="utf-8")
    assert migrate(root) == 0
    items = yaml.safe_load((root / "deliverables/_移動の記録.yaml").read_text(encoding="utf-8"))["items"]
    assert [x["version"] for x in items] == ["9.8.7"]


# 移す対象でないもの（人が置いた図・前の構成のフォルダの _ で始まるフォルダ）
LEFT = ["30-design/図/手書き.png", "30-design/_incoming/memo.md", "10-pm/_review/メモ.txt", "99-補足資料/memo.png"]


def test_移さずに残るファイルは_migrate_と_refs_と_check_が知らせる(tmp_path, capsys):
    import render
    root = C.legacy_case(tmp_path)
    out = root / "deliverables"
    for rel in LEFT:
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text("人が置いた", encoding="utf-8")
    assert migrate(root) == 0
    said = capsys.readouterr().out
    assert all(x in said for x in LEFT), said
    assert dp().main(["refs", "--root", str(root)]) == 0
    said = capsys.readouterr().out
    assert all(x in said for x in LEFT), said
    for p in [p for p in out.rglob("*") if p.is_file() and p.read_bytes().startswith("前の構成の仮の中身".encode())]:
        p.unlink()   # 土台の仮の中身は Office のファイルとして読めないので、作り直しに任せる
    capsys.readouterr()
    assert render.main(["--root", str(root)]) == 0
    said = capsys.readouterr().out
    assert [said.count(f"deliverables/{x}\n") for x in LEFT] == [1] * len(LEFT), said   # 作り直した後も全部を 1 回ずつ（同期の PR の本文が読む）
    assert all((out / x).is_file() for x in LEFT)   # 作り直しても消さない
    assert render.main(["--check", "--root", str(root)]) == 0   # 知らせるだけで、止めない
    said = capsys.readouterr().out
    assert [said.count(f"deliverables/{x}\n") for x in LEFT] == [1] * len(LEFT), said   # 2 つの知らせに同じ物を重ねない


def test_refs_はフォルダだけの前のパスを一覧に出し_書き換えない(tmp_path, capsys):
    root = C.legacy_case(tmp_path)
    assert migrate(root) == 0
    doc = root / "docs/templates/README.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    text = "例 DOC-R00-DS → `20-requirements/`\nsrc/x10-pm/ は別のもの\n"
    doc.write_text(text + "[計画書](deliverables/10-pm/DOC-P01_PJ計画書.html)\n", encoding="utf-8")
    capsys.readouterr()
    assert dp().main(["refs", "--apply", "--root", str(root)]) == 0
    said = capsys.readouterr().out
    folders = said.split("前のパスを指している所")[0]
    assert "docs/templates/README.md:1: 20-requirements/" in folders
    assert "README.md:2:" not in folders and "README.md:3:" not in folders   # 3 行目はファイルのパスとして直す
    assert doc.read_text(encoding="utf-8") == text + f"[計画書](deliverables/{C.MOVES['10-pm/DOC-P01_PJ計画書.html']})\n"


# ---------------------------------------------------------------- 段のフォルダの前の構成（2026-12-25 まで）から移す
def flat_case(tmp_path: pathlib.Path) -> pathlib.Path:
    return C.legacy_case(tmp_path, C.MOVES_FLAT, C.STAYS_FLAT)


def test_段のフォルダの前の土台は_移す先と_1_対_1(tmp_path):
    root = flat_case(tmp_path)
    assert C.tree(root / "deliverables") == sorted([*C.MOVES_FLAT, *C.STAYS_FLAT])
    assert len(set(C.MOVES_FLAT.values())) == len(C.MOVES_FLAT) and not set(C.MOVES_FLAT) & set(C.MOVES_FLAT.values())
    assert not set(C.MOVES_FLAT.values()) & set(C.STAYS_FLAT)


def test_段のフォルダの前の構成は_設計とテストの文書を段のフォルダへ移し_名前を変えた文書は名前も変える(tmp_path):
    root = flat_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert dp().pending(out, yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))).startswith("前の構成のまま")
    assert migrate(root) == 0
    assert after(out) == {C.MOVES_FLAT.get(k, k): v for k, v in before.items()}
    left = sorted(p.name for p in (out / "30-設計").iterdir())
    assert left == ["31-基本設計", "32-詳細設計"], left   # 前の文書のフォルダは空になって消える
    assert sorted(p.name for p in (out / "40-テスト").iterdir()) == ["41-単体テスト", "42-内部結合テスト"]
    assert not (out / "60-インフラ").exists() and not (out / "99-補足資料").exists()   # フェーズに無いフォルダは空になって消える
    assert not any(p.name.startswith("DOC-P03") for p in (out / "10-PJ管理").iterdir())
    assert migrate(root) == 0 and after(out) == {C.MOVES_FLAT.get(k, k): v for k, v in before.items()}   # 2 回目は何もしない


def test_段のフォルダの前の構成も_戻せる(tmp_path):
    root = flat_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert migrate(root) == 0
    assert migrate(root, "--undo") == 0
    assert after(out) == before


def test_段のフォルダの前の構成を指すパスを_refs_が書き換え_フォルダで指す書き方も直す(tmp_path, capsys):
    root = flat_case(tmp_path)
    assert migrate(root) == 0
    doc = root / "docs/notes.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("[機能一覧](deliverables/30-設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html)\n"
                   "機能詳細設計書は deliverables/30-設計/DOC-D21_機能詳細設計書/ の下\n"
                   "結合テスト: deliverables/40-テスト/DOC-T03_結合テスト仕様書/DOC-T03_結合テスト仕様書.xlsx\n"
                   "知らない: 30-設計/DOC-D99_知らない/x.html\n", encoding="utf-8")
    capsys.readouterr()
    assert dp().main(["refs", "--apply", "--root", str(root)]) == 0
    said = capsys.readouterr().out
    assert doc.read_text(encoding="utf-8").splitlines()[:3] == [
        "[機能一覧](deliverables/30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html)",
        "機能詳細設計書は deliverables/30-設計/32-詳細設計/DOC-D21_機能詳細設計書/ の下",
        "結合テスト: deliverables/40-テスト/42-内部結合テスト/DOC-T03_内部結合テスト仕様書/DOC-T03_内部結合テスト仕様書.xlsx"]
    folders = said.split("前のパスを指している所")[0]
    assert "docs/notes.md:4: 30-設計/DOC-D99_知らない/x.html" in folders   # 行き先の決まらない前のパスは一覧に出すだけ


def test_英語の工程のフォルダの構成からも_段のフォルダへ直に移す(tmp_path):
    """0.7 の前の構成（30-design・40-test）は、段のフォルダの前の構成を通らずに今の置き場所へ移す。"""
    root = C.legacy_case(tmp_path)
    out = root / "deliverables"
    (out / "40-test/DOC-T03_結合テスト仕様書.html").write_text("前の結合テスト仕様書", encoding="utf-8")
    assert migrate(root) == 0
    assert (out / "40-テスト/42-内部結合テスト/DOC-T03_内部結合テスト仕様書/DOC-T03_内部結合テスト仕様書.html").read_text(
        encoding="utf-8") == "前の結合テスト仕様書"
    assert (out / "30-設計/32-詳細設計/DOC-D21_機能詳細設計書/FN-001_受注登録.xlsx").is_file()
    assert (out / "40-テスト/41-単体テスト/DOC-T04_単体テスト仕様書/FN-001_受注登録.xlsx").is_file()
    assert not any(p.name.startswith("DOC-") for p in (out / "30-設計").iterdir())


# ---------------------------------------------------------------- どちらの構成からも 1 回で移り、数と中身が変わらない（オーナー 2026-12-25「フェーズ準拠で分ける」）
NEW_TOP = {"00-共通", "10-PJ管理", "20-要件定義", "30-設計", "40-テスト", "50-実装", "60-移行", "70-運用保守", "90-その他",
           "DOC-X01_成果物一覧.xlsx", "_trace.html", "assets", "index.html", "_incoming", "_移動の記録.yaml"}


@pytest.mark.parametrize("case", ["英語の構成", "1 つ前の構成"])
def test_どちらの構成からも_1_回で今の木に移り_移す前と後で数と中身のハッシュが一致する(tmp_path, case):
    import collections
    root = C.legacy_case(tmp_path) if case == "英語の構成" else flat_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert migrate(root) == 0
    got = after(out)
    assert len(got) == len(before)
    assert collections.Counter(got.values()) == collections.Counter(before.values())
    assert {p.name for p in out.iterdir()} <= NEW_TOP, sorted(p.name for p in out.iterdir())
    assert dp().pending(out, yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))) == ""
    assert migrate(root) == 0 and after(out) == got   # 2 回目は何もしない


def test_2_回移した案件の英語のパスも_refs_が今の置き場所まで_1_回で書き換える(tmp_path, capsys):
    """英語の構成 → 1 つ前の構成（前の版の移し替えの記録）→ 今の構成。行き先が別の行の移す前なら、最後までたどる（独立レビュー 3）。"""
    root = flat_case(tmp_path)
    out = root / "deliverables"
    first = [{"from": k, "to": C.v08(v), "sha256": "0" * 64} for k, v in C.MOVES.items()]
    (out / "_移動の記録.yaml").write_text(yaml.safe_dump({"meta": {"title": "前の版"}, "items": [
        {"date": "2026-12-20", "version": "0.8.2", "status": "済", "count": len(first), "moves": first}]},
        allow_unicode=True, sort_keys=False), encoding="utf-8")
    assert migrate(root) == 0
    doc = root / "docs/notes.md"
    doc.parent.mkdir(parents=True, exist_ok=True)
    doc.write_text("[機能一覧](deliverables/30-design/DOC-D11_機能一覧.html)\n"
                   "方針: deliverables/60-infra/DOC-I01_インフラ方針書.html\n"
                   "計画: deliverables/10-pm/DOC-P03_移行計画書.pptx\n"
                   "機能詳細設計書は deliverables/30-design/機能詳細設計書/ の下\n", encoding="utf-8")
    capsys.readouterr()
    assert dp().main(["refs", "--apply", "--root", str(root)]) == 0
    lines = doc.read_text(encoding="utf-8").splitlines()
    assert lines == ["[機能一覧](deliverables/30-設計/31-基本設計/DOC-D11_機能一覧/DOC-D11_機能一覧.html)",
                     "方針: deliverables/20-要件定義/DOC-I01_インフラ方針書/DOC-I01_インフラ方針書.html",
                     "計画: deliverables/60-移行/DOC-P03_移行計画書/DOC-P03_移行計画書.pptx",
                     "機能詳細設計書は deliverables/30-設計/32-詳細設計/DOC-D21_機能詳細設計書/ の下"]
    for x in lines:   # 書き換えた先は、どれも今あるファイルかフォルダ
        path = x.split("deliverables/", 1)[1].split(")")[0].split(" ")[0]
        assert (out / path).exists(), path


def test_案件が足した段の無い文書は工程の直下が今の置き場所で_残りものとは言わず_段が決まらないと出す(tmp_path):
    """目録に phase・test_level の無い設計とテストの文書は、工程のフォルダの直下に置く。そこを前の構成の残りとは言わない（独立レビュー 9）。"""
    m = dp()
    root = C.make(tmp_path)
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    cat["documents"].append({"id": "DOC-T50", "name": "性能テスト仕様書", "stage": "テスト", "formats": ["html"]})
    (root / "docs/documents.yaml").write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
    f = root / "deliverables/40-テスト/DOC-T50_性能テスト仕様書/DOC-T50_性能テスト仕様書.html"
    f.parent.mkdir(parents=True)
    f.write_text("案件の文書", encoding="utf-8")
    assert m.doc_dir(cat["documents"][-1]) == "40-テスト/DOC-T50_性能テスト仕様書"
    assert m.leftovers(root / "deliverables", cat) == []
    assert [x.split(":")[0] for x in m.undecided(cat)] == ["DOC-T50"]
    assert "test_level" in m.undecided(cat)[0]


# ---------------------------------------------------------------- 目録に段の表が無い（同期で前の目録が衝突として残った案件）
# 案件が docs/documents.yaml を直していると、同期は目録を上書きせず .harness/conflicts/ に置く。前の目録には段の表
# （legend.by_phase・legend.subfolders）が無いので、道具の表が空になる。そのまま移すとインフラの文書が 90-その他 へ入る（#106 の 3 回目のレビュー 3-1）
GAP_SAYS = ("legend.by_phase", "legend.subfolders", ".harness/conflicts/docs/documents.yaml", "目録の衝突を先に解いてから",
            "tools/render.py", "文書の行の phase・test_level も新しい目録から写す")


@pytest.fixture
def no_tables(monkeypatch):
    monkeypatch.setattr(dp(), "BY_PHASE", {})
    monkeypatch.setattr(dp(), "LEVELS", {})


def test_目録に段の表が無いと_1_件も移さずに止め_解く所と打つ命令を出す(tmp_path, capsys, no_tables):
    root = flat_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert migrate(root) != 0
    assert snapshot(out) == before   # 移動の記録も書かない
    said = capsys.readouterr().out
    assert all(x in said for x in GAP_SAYS), said
    assert dp().pending(out, yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))).startswith(dp().LEGEND_GAP)


def test_目録に段の表が無いと_作り直しは何も作らずに止まり_check_も同じ案内を出す(tmp_path, capsys, no_tables):
    import render
    root = flat_case(tmp_path)
    out = root / "deliverables"
    before = snapshot(out)
    assert render.main(["--root", str(root)]) == 1
    assert snapshot(out) == before
    said = capsys.readouterr().out
    assert all(x in said for x in GAP_SAYS) and not any(x.startswith("render: ") for x in said.splitlines()), said
    elsewhere = tmp_path / "別の出し先"
    assert render.main(["--root", str(root), "--out", str(elsewhere)]) == 1 and not elsewhere.exists()   # 移さない出し先でも作らない
    capsys.readouterr()
    assert render.main(["--check", "--root", str(root)]) == 1
    said = capsys.readouterr().out
    assert all(x in said for x in GAP_SAYS), said


def test_段の表が無いまま移して_90_その他_に入った道具の物だけが_表を戻した後に正しい所へ移る(tmp_path):
    """道具の物は、道具が付ける名前のフォルダの中で、作った物の記録と合う物と、レビュー指摘表の置き場所の物だけ。
    人が置いた物（ID で始まる控えのフォルダ・中身を直した物・メモや画像）は動かさず、同じ中身でも消さない。全体は止まらない。"""
    import made_files
    root = flat_case(tmp_path)
    out = root / "deliverables"
    (out / "90-その他").mkdir()
    for p in sorted((out / "60-インフラ").glob("DOC-I*")):   # 表の無いまま前の道具で移した形（文書のフォルダごと 90-その他 へ）
        p.rename(out / "90-その他" / p.name)
    (out / "60-インフラ").rmdir()
    made = [k for k in snapshot(out) if k.startswith("90-その他/") and "/_レビュー/" not in k]
    made_files.write(root, out, made)   # 移したときに作った物の記録も付いてきた（made_files.follow）
    i01 = "90-その他/DOC-I01_インフラ方針書/DOC-I01_インフラ方針書.html"
    i02 = "90-その他/DOC-I02_インフラ設計書/DOC-I02_インフラ設計書.html"
    human = {
        "90-その他/DOC-I01_インフラ方針書_控え/DOC-I01_インフラ方針書.html": (out / i01).read_bytes(),   # (a) ID で始まる人のフォルダに同じ中身の写し
        "90-その他/DOC-I11_環境一覧/メモ.txt": "人のメモ".encode(),                                      # (c) メモ
        "90-その他/DOC-I11_環境一覧/構成.png": b"\x89PNG\r\n",                                       # (c) 画像
    }
    for rel, body in human.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_bytes(body)
    (out / i02).write_text("人が直した中身", encoding="utf-8")   # (b) 道具の名前のまま中身を直した物
    before = snapshot(out)
    assert migrate(root) == 0   # 止まらない
    stay = {*human, i02}
    want = {(k if k in stay else C.MOVES_FLAT[re.sub(r"^90-その他/", "60-インフラ/", k)]) if k.startswith("90-その他/") else C.MOVES_FLAT.get(k, k): v
            for k, v in before.items()}
    assert after(out) == {k: v for k, v in want.items() if k != made_files.RECORD}, sorted(set(after(out)) ^ set(want))
    assert (out / "30-設計/31-基本設計/DOC-I02_インフラ設計書/_レビュー/雛形").is_dir()   # レビュー指摘表の雛形もいっしょに移る（d）
    assert sorted(dp().leftovers(out)) == sorted(["90-その他/DOC-I11_環境一覧/メモ.txt", "90-その他/DOC-I11_環境一覧/構成.png", i02])
    assert not (out / "60-インフラ").exists()


MADE_HTML = ('<!DOCTYPE html><html lang="ja"><head><link rel="stylesheet" href="../../assets/doc.css"></head><body><main>{}</main>'
             '<script src="../../assets/doc.js"></script></body></html>\n')


def test_作った物の記録が無い案件でも_90_その他_の道具の物だけが移り_人の物は残る(tmp_path):
    """記録（.harness/made-files.txt）の無い案件は、文書の中の印と、移す先が道具の作り得る置き場所と名前か、で見分ける（made_files.own）。"""
    import made_files
    root = C.make(tmp_path)
    out = root / "deliverables"
    i01 = "90-その他/DOC-I01_インフラ方針書"
    files = {
        f"{i01}/DOC-I01_インフラ方針書.html": MADE_HTML.format("道具の物"),            # (d) 道具の物
        f"{i01}/DOC-I01_インフラ方針書_提出版.html": MADE_HTML.format("名前を変えた写し"),   # 人の控え（名前に字を足した）
        f"{i01}/DOC-I01_インフラ方針書.md": "人のメモ\n",                                # 人の物
    }
    for rel, body in files.items():
        (out / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / rel).write_text(body, encoding="utf-8")
    assert made_files.read(root) is None
    assert migrate(root) == 0   # 止まらない（TypeError も出さない）
    assert (out / "20-要件定義/DOC-I01_インフラ方針書/DOC-I01_インフラ方針書.html").read_text(encoding="utf-8") == MADE_HTML.format("道具の物")
    left = {k for k in snapshot(out) if k.startswith("90-その他/")}
    assert left == {f"{i01}/DOC-I01_インフラ方針書_提出版.html", f"{i01}/DOC-I01_インフラ方針書.md"}, left
