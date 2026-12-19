"""spec_check の検査が、決めたとおりに落ちる・通ることを確かめる。"""
import pathlib
import textwrap

import spec_check

PROJECT = """
project: {business: sales}
checks: {glossary: warn, ambiguous_words: [適切に]}
"""


def make(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    (tmp / "project.yaml").write_text(PROJECT, encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


def codes(root, release=None, build=False, level="error"):
    rep = spec_check.run(root, release, build)
    return sorted({i["code"] for i in rep.items if i["level"] == level})


R = "docs/01-requirements/"
OK_REQ = {
    R + "rfp-items.yaml": """
        items:
          - {id: RFP-001, text: 受注を登録できること, kind: 要求, route: {to: [RQ-001]}}
          - {id: RFP-002, text: 仕入は対象外, kind: 前提, route: {out_of_scope: 別の案件}}
    """,
    R + "requests.yaml": """
        items:
          - {id: RQ-001, text: 受注を登録したい, source: [RFP-001], handling: 要件にした}
    """,
    R + "stakeholders.yaml": "items:\n  - {id: SH-01, role: 営業事務}\n",
    R + "business-requirements.yaml": """
        processes:
          - {id: BP-01, name: 受注}
        items:
          - id: BR-001
            target_roles: [SH-01]
            process: BP-01
            requests: [RQ-001]
            system_scope: [{step: 登録, by: システム}]
    """,
    R + "functional-requirements.yaml": """
        items:
          - {id: FN-001, name: 受注の登録, kind: 機能, br: [BR-001], inputs: [医療機関], outputs: [受注番号],
             rules: [許可を確かめる], volume: 1 日 2500 明細, roles: [営業事務], exceptions: [許可の期限切れ]}
    """,
    R + "nonfunctional-requirements.yaml": """
        items:
          - {id: NF-01, category: セキュリティ, requirement: 操作の記録, target: 全操作, measure: 監査ログ, br: [BR-000]}
    """,
}


def test_通る(tmp_path):
    root = make(tmp_path, OK_REQ)
    assert codes(root) == []


def test_RFP_の行き先が無いと_R1(tmp_path):
    files = dict(OK_REQ)
    files[R + "rfp-items.yaml"] = "items:\n  - {id: RFP-001, text: x, kind: 要求}\n"
    assert "R1" in codes(make(tmp_path, files))


def test_要件にした要望が業務要件につながらないと_R2(tmp_path):
    files = dict(OK_REQ)
    files[R + "requests.yaml"] = "items:\n  - {id: RQ-001, handling: 要件にした}\n  - {id: RQ-002, handling: 要件にした}\n"
    assert "R2" in codes(make(tmp_path, files))


def test_改善の対象がステークホルダーに無いと_R3(tmp_path):
    files = dict(OK_REQ)
    files[R + "stakeholders.yaml"] = "items:\n  - {id: SH-02, role: 物流}\n"
    assert "R3" in codes(make(tmp_path, files))


def test_根拠の業務要件が無い機能は_R5_と存在しない_ID_は_Y3(tmp_path):
    files = dict(OK_REQ)
    files[R + "functional-requirements.yaml"] = "items:\n  - {id: FN-001, br: []}\n  - {id: FN-002, br: [BR-009]}\n"
    c = codes(make(tmp_path, files))
    assert "R5" in c and "Y3" in c


def test_曖昧な言葉は警告(tmp_path):
    files = dict(OK_REQ)
    files[R + "business-requirements.yaml"] = OK_REQ[R + "business-requirements.yaml"].replace("process: BP-01", "process: BP-01\n            change: 与信は適切に扱う")
    assert "A2" in codes(make(tmp_path, files), level="warn")


def test_設計に止まる問合せが未回答なら要件のタグを打たない(tmp_path):
    files = dict(OK_REQ)
    files[R + "inquiries.yaml"] = "items:\n  - {id: INQ-001, stage: 設計, status: 送付済み, blocks: [FN-001]}\n"
    root = make(tmp_path, files)
    assert "R6" not in codes(root)
    assert "R6" in codes(root, release="req")


def test_シナリオのタグと要件のシナリオ(tmp_path):
    files = dict(OK_REQ)
    files["specs/features/sales/a.feature"] = """\
        # language: ja
        @FN-001
        機能: 受注の登録
          シナリオ: 登録できる
            もし 営業事務が受注を登録する
            ならば 受注は登録される
          @FN-404
          シナリオ: 無い要件のタグ
            もし 営業事務が受注を登録する
            ならば 受注は登録される
    """
    root = make(tmp_path, files)
    assert "G2" in codes(root)                      # @FN-404 が無い
    assert "G3" in codes(root, level="warn")        # NF-01 にシナリオが無い
    assert "G3" in codes(root, release="spec")


def test_単体テスト仕様の網羅(tmp_path):
    files = dict(OK_REQ)
    files["specs/design/sales/rules/rl-01.yaml"] = """
        id: RL-01
        rules:
          - {id: R1, when: a, then: b}
          - {id: R2, when: c, then: d}
    """
    files["specs/unit/sales/rl-01.yaml"] = "items:\n  - {id: UT-001, from: 'RL-01#R1', expected: b}\n"
    root = make(tmp_path, files)
    assert "U1" in codes(root)                      # R2 のパターンが無い


def test_単体テストと仕様の対応(tmp_path):
    files = dict(OK_REQ)
    files["specs/design/sales/rules/rl-01.yaml"] = "id: RL-01\nrules:\n  - {id: R1, when: a, then: b}\n"
    files["specs/unit/sales/rl-01.yaml"] = "items:\n  - {id: UT-001, from: 'RL-01#R1', expected: b}\n  - {id: UT-002, from: 'RL-01#R1', expected: b}\n"
    files["tests/unit/test_x.py"] = "def test_UT_001_ok():\n    pass\n\ndef test_名前に番号が無い():\n    pass\n"
    c = codes(make(tmp_path, files), build=True)
    assert "U3" in c                                # UT-002 のテストが無い・番号の無いテスト
