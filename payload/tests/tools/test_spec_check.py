"""spec_check の検査が、決めたとおりに落ちる・通ることを確かめる。"""
import pathlib
import textwrap

import spec_check
import yaml

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"
LAYOUT = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))["layout"]

PROJECT = """
project: {business: main}
checks: {glossary: warn, ambiguous_words: [適切に]}
"""


def R(name: str, base: str = "docs/01-requirements") -> str:
    """目録の置き場所に置いたときの相対パス。"""
    for sub, names in LAYOUT[base].items():
        if name in names:
            return f"{base}/{name}" if sub == "." else f"{base}/{sub}/{name}"
    raise KeyError(name)


def make(tmp: pathlib.Path, files: dict[str, str], catalog: bool = True) -> pathlib.Path:
    (tmp / "project.yaml").write_text(PROJECT, encoding="utf-8")
    if catalog:
        (tmp / "docs").mkdir(parents=True, exist_ok=True)
        (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


def codes(root, release=None, build=False, level="error"):
    rep = spec_check.run(root, release, build)
    return sorted({i["code"] for i in rep.items if i["level"] == level})


OK_REQ = {
    R("rfp-items.yaml"): """
        items:
          - {id: RFP-001, text: 受注を登録できること, kind: 要求, route: {to: [RQ-001]}}
          - {id: RFP-002, text: 仕入は対象外, kind: 前提, route: {out_of_scope: 別の案件}}
    """,
    R("requests.yaml"): """
        items:
          - {id: RQ-001, text: 受注を登録したい, source: [RFP-001], handling: 要件にした}
    """,
    R("stakeholders.yaml"): "items:\n  - {id: SH-01, role: 営業事務}\n",
    R("business-requirements.yaml"): """
        processes:
          - {id: BP-01, name: 受注}
        items:
          - id: BR-001
            target_roles: [SH-01]
            process: BP-01
            requests: [RQ-001]
            system_scope: [{step: 登録, by: システム}]
    """,
    R("functional-requirements.yaml"): """
        items:
          - {id: FN-001, name: 受注の登録, kind: 機能, br: [BR-001], inputs: [医療機関], outputs: [受注番号],
             rules: [許可を確かめる], volume: 1 日 2500 明細, roles: [営業事務], exceptions: [許可の期限切れ]}
    """,
    R("nonfunctional-requirements.yaml"): """
        items:
          - {id: NF-01, category: セキュリティ, requirement: 操作の記録, target: 全操作, measure: 監査ログ, br: [BR-000]}
    """,
}


def test_通る(tmp_path):
    root = make(tmp_path, OK_REQ)
    assert codes(root) == []


def test_RFP_の行き先が無いと_R1(tmp_path):
    files = dict(OK_REQ)
    files[R("rfp-items.yaml")] = "items:\n  - {id: RFP-001, text: x, kind: 要求}\n"
    assert "R1" in codes(make(tmp_path, files))


def test_要件にした要望が業務要件につながらないと_R2(tmp_path):
    files = dict(OK_REQ)
    files[R("requests.yaml")] = "items:\n  - {id: RQ-001, handling: 要件にした}\n  - {id: RQ-002, handling: 要件にした}\n"
    assert "R2" in codes(make(tmp_path, files))


def test_改善の対象がステークホルダーに無いと_R3(tmp_path):
    files = dict(OK_REQ)
    files[R("stakeholders.yaml")] = "items:\n  - {id: SH-02, role: 物流}\n"
    assert "R3" in codes(make(tmp_path, files))


def test_根拠の業務要件が無い機能は_R5_と存在しない_ID_は_Y3(tmp_path):
    files = dict(OK_REQ)
    files[R("functional-requirements.yaml")] = "items:\n  - {id: FN-001, br: []}\n  - {id: FN-002, br: [BR-009]}\n"
    c = codes(make(tmp_path, files))
    assert "R5" in c and "Y3" in c


def test_曖昧な言葉は警告(tmp_path):
    files = dict(OK_REQ)
    files[R("business-requirements.yaml")] = OK_REQ[R("business-requirements.yaml")].replace("process: BP-01", "process: BP-01\n            change: 与信は適切に扱う")
    assert "A2" in codes(make(tmp_path, files), level="warn")


def test_要件に止まる問合せは要件のタグを_設計に止まる問合せは設計のタグを止める(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 要件, status: 送付済み, blocks: [FN-001]}\n"
    root = make(tmp_path, files)
    assert "R6" not in codes(root)
    assert "R6" in codes(root, release="req")
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 設計, status: 送付済み, blocks: [FN-001]}\n"
    (tmp_path / "b").mkdir()
    root = make(tmp_path / "b", files)
    assert "R6" not in codes(root, release="req")
    assert "R6" in codes(root, release="spec")


def test_問合せと行の対応が片方向なら警告(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 要件, status: 下書き, blocks: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="warn")


def test_候補の用語はふだん1行にまとめる(tmp_path):
    files = dict(OK_REQ)
    files[R("glossary.yaml")] = "items:\n  - {id: TM-001, term: 受注, status: 候補}\n  - {id: TM-002, term: 出荷, status: 候補}\n"
    files[R("business-requirements.yaml")] = OK_REQ[R("business-requirements.yaml")].replace("process: BP-01", "process: BP-01\n            terms: [TM-001, TM-002]")
    root = make(tmp_path, files)
    rep = spec_check.run(root, None, False)
    assert len([i for i in rep.items if i["code"] == "T2"]) == 1
    rep = spec_check.run(root, "req", False)
    assert len([i for i in rep.errors if i["code"] == "T2"]) == 2


def test_かぎかっこの写しは曖昧な言葉の対象外(tmp_path):
    files = dict(OK_REQ)
    files[R("business-requirements.yaml")] = OK_REQ[R("business-requirements.yaml")].replace("process: BP-01", "process: BP-01\n            change: RFP の「適切に管理する」を具体にする")
    assert "A2" not in codes(make(tmp_path, files), level="warn")


def test_シナリオのタグと要件のシナリオ(tmp_path):
    files = dict(OK_REQ)
    files["specs/features/main/a.feature"] = """\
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
    files["specs/design/main/rules/rl-01.yaml"] = """
        id: RL-01
        rules:
          - {id: R1, when: a, then: b}
          - {id: R2, when: c, then: d}
    """
    files["specs/unit/main/rl-01.yaml"] = "items:\n  - {id: UT-001, from: 'RL-01#R1', expected: b}\n"
    root = make(tmp_path, files)
    assert "U1" in codes(root)                      # R2 のパターンが無い


def test_単体テストと仕様の対応(tmp_path):
    files = dict(OK_REQ)
    files["specs/design/main/rules/rl-01.yaml"] = "id: RL-01\nrules:\n  - {id: R1, when: a, then: b}\n"
    files["specs/unit/main/rl-01.yaml"] = "items:\n  - {id: UT-001, from: 'RL-01#R1', expected: b}\n  - {id: UT-002, from: 'RL-01#R1', expected: b}\n"
    files["tests/unit/test_x.py"] = "def test_UT_001_ok():\n    pass\n\ndef test_名前に番号が無い():\n    pass\n"
    c = codes(make(tmp_path, files), build=True)
    assert "U3" in c                                # UT-002 のテストが無い・番号の無いテスト


META = "meta:\n  title: x\n  renders_to:\n    - {doc: DOC-REQ-BIZ, part: '2'}\n"


def test_meta_が無いと警告_承認のときはエラー_M1(tmp_path):
    root = make(tmp_path, OK_REQ)
    assert "M1" in codes(root, level="warn")
    assert "M1" in codes(root, release="req")


def test_meta_の文書と章が目録に無いと_M2(tmp_path):
    files = dict(OK_REQ)
    files[R("stakeholders.yaml")] = META.replace("part: '2'", "part: '99'") + "items:\n  - {id: SH-01, role: 営業事務}\n"
    files[R("requests.yaml")] = "meta: {title: x, renders_to: [{doc: DOC-NOPE, part: '1'}]}\n" + textwrap.dedent(OK_REQ[R("requests.yaml")])
    root = make(tmp_path, files)
    warns = [i for i in spec_check.run(root, None, False).items if i["code"] == "M2"]
    assert len(warns) == 2
    files[R("stakeholders.yaml")] = META + "items:\n  - {id: SH-01, role: 営業事務}\n"
    root = make(tmp_path, files)
    assert not [i for i in spec_check.run(root, None, False).items if i["code"] == "M2" and "stakeholders" in i["where"]]


def test_置き場所が目録と違うと_M3_で場所は実際のパス(tmp_path):
    files = dict(OK_REQ)
    files["docs/01-requirements/stakeholders.yaml"] = files.pop(R("stakeholders.yaml"))
    rep = spec_check.run(make(tmp_path, files), None, False)
    m3 = [i for i in rep.items if i["code"] == "M3"]
    assert m3 and m3[0]["where"] == "docs/01-requirements/stakeholders.yaml"
    assert "02-business" in m3[0]["msg"]


def test_回答済みの問合せに決定が無いと_C1_決定の必須項目が無いと_C2(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 設計, status: 回答済み, reflected_to: [FN-001]}\n  - {id: INQ-002, stage: 設計, status: 回答済み, reflected_to: [DC-001]}\n"
    files["docs/00-project/decisions.yaml"] = """
        items:
          - {id: DC-001, decision: 与信を超えたら保留, decided_on: 2026-12-19, decided_by: PM, basis: [INQ-002], affects: [FN-001]}
          - {id: DC-002, decision: x, affects: [FN-999]}
    """
    rep = spec_check.run(make(tmp_path, files), None, False)
    got = {(i["code"], i["level"]) for i in rep.items}
    assert ("C1", "warn") in got and ("C2", "error") in got and ("Y3", "error") in got
    c1 = [i for i in rep.items if i["code"] == "C1"]
    assert len(c1) == 1 and "INQ-001" in c1[0]["msg"]


def test_技術スタックの案を設計で確定しても_ID_は二重にならない(tmp_path):
    files = dict(OK_REQ)
    files[R("tech-stack.yaml")] = "items:\n  - {id: TS-01, layer: RDB, choice: PostgreSQL, status: 案}\n"
    files[R("tech-stack.yaml", "docs/02-design")] = "items:\n  - {id: TS-01, layer: RDB, choice: PostgreSQL, status: 確定, decided_by: [DC-001]}\n  - {id: TS-02, layer: 画面, choice: x, status: 確定}\n"
    files["docs/00-project/decisions.yaml"] = "items:\n  - {id: DC-001, decision: d, decided_on: 2026-12-19, decided_by: PM, affects: [TS-01]}\n"
    assert codes(make(tmp_path, files)) == []


def test_実行の記録は_meta_と置き場所の検査の対象外(tmp_path):
    files = dict(OK_REQ)
    files["docs/00-project/runs/20261219-1800-req.yaml"] = "team: req\nentry: 初回\n"
    rep = spec_check.run(make(tmp_path, files), "req", False)
    assert not [i for i in rep.items if "runs/" in i["where"]]


def test_業務の名前の既定は_main(tmp_path):
    (tmp_path / "project.yaml").write_text("project: {}\n", encoding="utf-8")
    assert spec_check.Repo(tmp_path, spec_check.Report()).biz == "main"
