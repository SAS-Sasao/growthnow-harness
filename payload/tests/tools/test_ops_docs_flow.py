"""運用保守の成果物（運用・保守設計書・運用手順書・引継ぎ一覧）と「まだ書く時期でない」の決まりのシナリオ（外の輪。
backlog 208・225）。1 本ずつの振る舞いは test_ops_docs.py・test_doc_due.py。"""
import pathlib
import textwrap

import doc_due
import ops_docs as OP
import pytest
import yaml

CATALOG = """
    documents:
      - {id: DOC-R01, name: 業務要件定義書}
      - {id: DOC-P90, name: 見積内訳, audience: 社内}
      - {id: DOC-R05, name: 現行仕様書, tailoring: {create: 作成しない}}
      - {id: DOC-O01, name: 運用・保守設計書, due: [総合テスト, テスト]}
      - {id: DOC-O02, name: 運用手順書, due: [総合テスト, テスト]}
      - {id: DOC-O11, name: 引継ぎ一覧, due: [移行, リリース]}
"""
PHASES = """
    phases:
      - {id: PH-1, name: 要件定義, status: 承認済}
      - {id: PH-2, name: 基本設計, status: 実施中}
      - {id: PH-3, name: 結合テストと総合テスト, status: 未着手}
      - {id: PH-4, name: 移行とリリース, status: 未着手}
"""
OPERATIONS = """
    tasks:
      - {id: OW-01, name: 夜間の取り込みの確認, area: 運用, kind: 定常, when: 毎日 8 時, who: 運用の担当, procedure: 要}
      - {id: OW-02, name: 停止したときの再起動, area: 運用, kind: 非定常, when: 監視の通知, who: 運用の担当, procedure: 要}
"""
PROCEDURES = """
    items:
      - id: OP-01
        task: OW-01
        name: 夜間の取り込みの確認の手順
        before: [運用の利用者で入れる]
        done: [取り込みの件数の差が 0]
        steps:
          - {do: 取り込みの結果の画面を開く, expect: 状態が「完了」, on_fail: OP-02}
      - id: OP-02
        task: OW-02
        name: 再起動の手順
        before: [責任者の許可がある]
        done: [画面に入れる]
        steps:
          - {do: 止まった処理を再起動する, expect: 状態が「実行中」, on_fail: 保守の窓口へ連絡する}
"""
HANDOVER = """
    plan: {from: 開発側, to: 運用の担当, period: 2028-04-01〜2028-04-30, how: 手順書を使って一緒に作業する, done: [受け取る側だけで定常の作業を 1 週行えた]}
    items:
      - {id: HO-01, kind: 鍵とアカウント, name: 本番の管理者の鍵, place: 鍵の保管庫の「本番」の棚}
"""
RISKS = """
    items:
      - {id: IS-01, kind: 課題, text: 帳票の余白が決まっていない, status: 対応中}
      - {id: IS-02, kind: 課題, text: 終わった課題, status: 完了}
      - {id: RK-01, kind: リスク, text: 移行の遅れ, status: 対応中}
"""


def put(root: pathlib.Path, rel: str, text: str) -> None:
    p = root / rel
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(textwrap.dedent(text).lstrip(), encoding="utf-8")


@pytest.fixture
def case(tmp_path):
    for rel, text in ((doc_due.CATALOG, CATALOG), (doc_due.PHASES, PHASES), (OP.OPERATIONS, OPERATIONS), (OP.PROCEDURES, PROCEDURES),
                      (OP.HANDOVER, HANDOVER), (OP.RISKS, RISKS)):
        put(tmp_path, rel, text)
    return tmp_path


def phase(root, name, status):
    p = root / doc_due.PHASES
    d = yaml.safe_load(p.read_text(encoding="utf-8"))
    next(x for x in d["phases"] if name in x["name"])["status"] = status
    p.write_text(yaml.safe_dump(d, allow_unicode=True), encoding="utf-8")


def test_シナリオ_基本設計の途中の案件で_運用手順書が無くてもエラーにならない(tmp_path):
    put(tmp_path, doc_due.CATALOG, CATALOG)
    put(tmp_path, doc_due.PHASES, PHASES)
    assert doc_due.check(tmp_path) == []


def test_シナリオ_作るフェーズが承認待ちなのに文書が無いと_エラーになる(tmp_path):
    put(tmp_path, doc_due.CATALOG, CATALOG)
    put(tmp_path, doc_due.PHASES, PHASES)
    # When 総合テストが始まる Then 警告に留める
    phase(tmp_path, "総合テスト", "実施中")
    assert {(lv, w) for lv, _, w, _ in doc_due.check(tmp_path)} == {("warn", "DOC-O01"), ("warn", "DOC-O02")}
    # When 総合テストの完了の承認を待つ Then 無い文書はエラーになる
    phase(tmp_path, "総合テスト", "承認待ち")
    assert {(lv, w) for lv, _, w, _ in doc_due.check(tmp_path)} == {("error", "DOC-O01"), ("error", "DOC-O02")}
    # When 原本を書く Then 通る
    put(tmp_path, OP.OPERATIONS, OPERATIONS)
    put(tmp_path, OP.PROCEDURES, PROCEDURES)
    assert doc_due.check(tmp_path) == []


def test_シナリオ_運用手順書の作業は_すべて運用保守設計書の作業の一覧を指す(case):
    assert OP.check(case) == []
    text = (case / OP.PROCEDURES).read_text(encoding="utf-8")
    (case / OP.PROCEDURES).write_text(text.replace("task: OW-02", "task: OW-99"), encoding="utf-8")
    got = [m for lv, _, _, m in OP.check(case) if lv == "error"]
    assert len(got) == 1 and "OP-02" in got[0] and "OW-99" in got[0]


def test_シナリオ_引継ぎ一覧に_作る成果物の全件と残っている課題の全件が出る(case, tmp_path):
    openpyxl = pytest.importorskip("openpyxl")
    out = tmp_path / "o11.xlsx"
    assert OP.build_handover(case, {"id": "DOC-O11", "name": "引継ぎ一覧"}, out, "2028-04-01", "v1", "試し") == []
    ws = next(w for w in openpyxl.load_workbook(out) if w.title.endswith("引き渡す物"))
    ids = [r[0].value for r in ws.iter_rows(min_row=5) if r[0].value]
    # 社内の文書・作らない文書・この一覧そのもの・終わった課題・リスクは出ない
    assert ids == ["DOC-R01", "DOC-O01", "DOC-O02", "HO-01", "IS-01"]


def test_シナリオ_鍵やパスワードの値らしい文字が引継ぎ一覧にあると落ち_値は出さない(case, tmp_path, capsys):
    secret = "Zx9" + "kQ7mW2pL"
    text = (case / OP.HANDOVER).read_text(encoding="utf-8")
    (case / OP.HANDOVER).write_text(text.replace("鍵の保管庫の「本番」の棚", f"password={secret}"), encoding="utf-8")
    assert OP.main(["check", "--root", str(case)]) == 1
    shown = capsys.readouterr()
    assert "鍵" in shown.out and secret not in shown.out + shown.err
    out = tmp_path / "o11.xlsx"
    warns = OP.build_handover(case, {"id": "DOC-O11", "name": "引継ぎ一覧"}, out, "2028-04-01", "v1", "試し")
    assert warns and not out.exists() and secret not in "".join(warns)


def test_シナリオ_利用者の画面が操作マニュアルのどこにも出てこないと_画面の名前で知らせる(case):
    put(case, OP.SCREENS, "items: [{id: SC-01, name: 受注登録}, {id: SC-02, name: 受注照会}, {id: SC-03, name: 夜間処理の状況}]\n")
    put(case, OP.MANUAL, """
        items:
          - {id: UM-01, name: 受注を登録する, who: [営業の担当], screens: [SC-01], steps: [{do: 登録を押す, expect: 番号が出る}]}
        not_covered:
          - {screen: SC-03, why: 運用の担当だけが使う。運用手順書にある}
    """)
    got = [m for _, c, _, m in OP.check(case) if c == "OM8"]
    assert len(got) == 1 and "受注照会" in got[0] and "受注登録" not in got[0] and "夜間処理" not in got[0]
