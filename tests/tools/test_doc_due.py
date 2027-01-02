"""tools/doc_due.py（文書を書く時期の決まり。内の輪）。今は目録に due を書いた文書だけに効く。"""
import doc_due as D
import pytest

DOC = {"id": "DOC-O01", "name": "運用・保守設計書", "due": ["総合テスト", "テスト"]}
T21 = {"id": "DOC-T21", "name": "テスト結果報告書", "due": "段ごと"}


def phases(*pairs):
    return {"phases": [{"id": f"PH-{i}", "name": n, "status": s} for i, (n, s) in enumerate(pairs, 1)]}


def levels(docs, ph, written=(), judged=(), plan_levels=("結合テスト", "総合テスト")):
    return [(lv, w) for lv, _, w, _ in D.assess({"documents": docs}, ph, set(written), list(plan_levels), set(judged))]


@pytest.mark.parametrize("status, want", [("未着手", []), ("実施中", [("warn", "DOC-O01")]), ("承認待ち", [("error", "DOC-O01")]),
                                          ("承認済", [("error", "DOC-O01")])])
def test_作るフェーズの状態で重さが決まる(status, want):
    assert levels([DOC], phases(("総合テスト", status))) == want


def test_書いてある文書には何も言わない():
    assert levels([DOC], phases(("総合テスト", "承認済")), written=["DOC-O01"]) == []


def test_due_の無い文書には何も言わない():
    """今ある文書の検査の強さは変えない（広げるかは後でやること 378）。"""
    assert levels([{"id": "DOC-R01", "name": "業務要件定義書"}], phases(("総合テスト", "承認済"))) == []


def test_作らないと決めた文書には何も言わない():
    for create in ("作成しない", "ほかで代える"):
        assert levels([{**DOC, "tailoring": {"create": create}}], phases(("総合テスト", "承認済"))) == []


def test_語は前から順に当て_最初に当たったフェーズを見る():
    ph = phases(("単体テスト", "承認済"), ("総合テスト", "未着手"))
    assert levels([DOC], ph) == []
    assert levels([DOC], phases(("テスト", "実施中"))) == [("warn", "DOC-O01")]


def test_同じ語のフェーズが複数あれば_進んでいる方で見る():
    assert levels([DOC], phases(("総合テスト（1 次）", "承認待ち"), ("総合テスト（2 次）", "未着手"))) == [("error", "DOC-O01")]


def test_当たるフェーズが無ければ_情報を出す():
    assert levels([DOC], phases(("要件定義", "承認済"))) == [("info", "DOC-O01")]


def test_台帳が無ければ_文書の数によらず情報を1行だけ出す():
    got = D.assess({"documents": [DOC, {**DOC, "id": "DOC-O02"}]}, None, set(), [], set())
    assert [g[0] for g in got] == ["info"] and "フェーズ完了台帳" in got[0][3]
    assert D.assess({"documents": [{"id": "DOC-R01"}]}, None, set(), [], set()) == []


def test_テスト結果報告書は_段ごとにその段のフェーズを見る():
    ph = phases(("結合テスト", "承認待ち"), ("総合テスト", "未着手"))
    got = D.assess({"documents": [T21]}, ph, set(), ["結合テスト", "総合テスト"], set())
    assert [(g[0], g[2]) for g in got] == [("error", "DOC-T21")] and "結合テスト" in got[0][3]
    assert D.assess({"documents": [T21]}, ph, set(), ["結合テスト", "総合テスト"], {"結合テスト"}) == []


def test_原本の無い文書は書いていないと読む(tmp_path):
    p = tmp_path / D.SOURCES["DOC-O01"]
    assert D.written(tmp_path) == set()
    p.parent.mkdir(parents=True)
    p.write_text("meta: {title: x}\n", encoding="utf-8")
    assert D.written(tmp_path) == set(), "見出しだけの原本は書いたと読まない"
    p.write_text("meta: {title: x}\ntasks: [{id: OW-01}]\n", encoding="utf-8")
    assert D.written(tmp_path) == {"DOC-O01"}
