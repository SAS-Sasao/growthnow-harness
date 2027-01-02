"""spec_check の検査が、決めたとおりに落ちる・通ることを確かめる。"""
import pathlib
import textwrap

import pytest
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
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001], inputs: [医療機関], outputs: [受注番号],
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
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 要件, status: 送付済, blocks: [FN-001]}\n"
    root = make(tmp_path, files)
    assert "R6" not in codes(root)
    assert "R6" in codes(root, release="req")
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 設計, status: 送付済, blocks: [FN-001]}\n"
    (tmp_path / "b").mkdir()
    root = make(tmp_path / "b", files)
    assert "R6" not in codes(root, release="req")
    assert "R6" in codes(root, release="spec")


def test_問合せと行の対応が片方向なら警告(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 要件, status: 下書き, blocks: [FN-001]}\n"
    assert "B1" in codes(make(tmp_path, files), level="info")   # 重さは低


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
        機能: 受注登録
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


META = "meta:\n  title: x\n  renders_to:\n    - {doc: DOC-R01, part: '2'}\n"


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


def test_回答済の問合せに決定が無いと_C1_決定の必須項目が無いと_C2(tmp_path):
    files = dict(OK_REQ)
    files[R("inquiries.yaml")] = "items:\n  - {id: INQ-001, stage: 設計, status: 回答済, reflected_to: [FN-001]}\n  - {id: INQ-002, stage: 設計, status: 回答済, reflected_to: [DC-001]}\n"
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


def test_HTML_の章に図も図が要らない理由も無いと_F1_知らない図は_F2(tmp_path):
    import diagrams
    assert set(spec_check.FIG_KINDS) == set(diagrams.KINDS)            # 図の種類の一覧は diagrams と同じ
    root = make(tmp_path, OK_REQ)
    assert "F1" not in codes(root, level="warn") and "F2" not in codes(root, level="warn")
    cat = (root / "docs/documents.yaml").read_text(encoding="utf-8")
    cat = cat.replace('no_figure: "用語の定義の一覧"', "x_note: 消した", 1).replace("{kind: issue_flow,", "{kind: radar,", 1)
    (root / "docs/documents.yaml").write_text(cat, encoding="utf-8")
    rep = spec_check.run(root, None, False)
    f = [(i["code"], i["where"]) for i in rep.items if i["code"] in ("F1", "F2")]
    assert ("F1", "docs/documents.yaml DOC-X02 の章 1") in f
    assert any(c == "F2" and "DOC-P01" in w for c, w in f)



def test_目録の文書に目的_読む人_章の冒頭の文が無いと_E1_E2_関連の行き先が無いと_E3(tmp_path):
    root = make(tmp_path, OK_REQ)
    assert not {"E1", "E2", "E3"} & set(codes(root, level="warn"))     # 雛形の目録はそろっている
    cat = yaml.safe_load((root / "docs/documents.yaml").read_text(encoding="utf-8"))
    x02 = next(d for d in cat["documents"] if d["id"] == "DOC-X02")
    x02.pop("readers")
    x02["parts"][0].pop("lead")
    x02["feeds"] = ["DOC-Z99"]
    (root / "docs/documents.yaml").write_text(yaml.safe_dump(cat, allow_unicode=True, sort_keys=False), encoding="utf-8")
    rep = spec_check.run(root, None, False)
    got = {(i["code"], i["where"]) for i in rep.items if i["code"].startswith("E")}
    assert got == {("E1", "docs/documents.yaml DOC-X02"), ("E2", "docs/documents.yaml DOC-X02 の章 1"), ("E3", "docs/documents.yaml DOC-X02")}
    assert {i["code"]: i["level"] for i in rep.items if i["code"].startswith("E")} == {"E1": "warn", "E2": "warn", "E3": "info"}

# ── 図の元: 業務の流れ（P）・短い名前（S）・費用（K） ──
def _with_flow(flow: str, head: str = "trigger: 医療機関から注文が届く\n    outcomes: [{id: OC-1, result: 受注が確定する}, {id: OC-2, result: 受注を断る}]\n    phases: [{id: PH-01, name: 受注}]") -> dict:
    files = dict(OK_REQ)
    files[R("business-requirements.yaml")] = f"""
processes:
  - id: BP-01
    name: 受注
    {head}
    flow:
{textwrap.indent(textwrap.dedent(flow).strip(), '      ')}
items:
  - id: BR-001
    target_roles: [SH-01]
    process: BP-01
    requests: [RQ-001]
    system_scope: [{{step: 登録, by: システム}}]
"""
    return files


GOOD_FLOW = """
- {id: BP-01-S01, kind: start, actor: SH-01, phase: PH-01}
- {id: BP-01-S02, kind: task, actor: SH-01, means: screen, fn: FN-001, step: 注文を受注として登録する}
- id: BP-01-S03
  kind: decision
  actor: SH-01
  step: 受けられるか
  branch: [{when: 受けられる, to: OC-1}, {when: 受けられない, to: S04}, {when: 直す, to: S02}]
- {id: BP-01-S04, kind: end, outcome: OC-2}
"""


def test_業務の流れが正しければ_P_は出ない(tmp_path):
    root = make(tmp_path, _with_flow(GOOD_FLOW))
    assert not {"P1", "P2"} & set(codes(root) + codes(root, level="warn"))


def test_分かれ目の出口が1本だと_P1(tmp_path):
    flow = GOOD_FLOW.replace("branch: [{when: 受けられる, to: OC-1}, {when: 受けられない, to: S04}, {when: 直す, to: S02}]",
                             "branch: [{when: 受けられる, to: OC-1}]")
    assert "P1" in codes(make(tmp_path, _with_flow(flow)))


def test_行き先が無い_画面に機能が無い_終わりに着かないと_P1(tmp_path):
    rep = spec_check.run(make(tmp_path, _with_flow("""
        - {id: BP-01-S01, kind: start, actor: SH-01, next: S09}
        - {id: BP-01-S02, kind: task, actor: SH-01, means: screen, step: 登録}
        - {id: BP-01-S03, kind: task, actor: SH-01, step: 確かめる, next: S02}
    """)), None, False)
    msgs = " ".join(i["msg"] for i in rep.items if i["code"] == "P1")
    assert "S09" in msgs                     # 行き先が無い
    assert "fn" in msgs                      # 画面の手順に機能が無い
    assert "辿れない" in msgs                # S01 から S02・S03 へ行けない
    assert "終了へ辿り着けない" in msgs      # S02 ⇄ S03 の輪


def test_誰が_きっかけ_終わりが無いと_P2(tmp_path):
    root = make(tmp_path, _with_flow("""
        - {id: BP-01-S01, kind: task, step: 登録}
        - {id: BP-01-S02, kind: task, actor: 謎のシステム, step: 送る, next: OC-1}
    """, head="outcomes: []"))
    msgs = " ".join(i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "P2")
    assert "trigger" in msgs and "outcomes" in msgs and "actor" in msgs and "謎のシステム" in msgs


def test_短い名前が長い_長い文に短い名前が無いと_S1(tmp_path):
    files = dict(OK_REQ)
    files[R("stakeholders.yaml")] = ("items:\n  - {id: SH-01, role: 営業事務, label: とても長い短い名前とても長い短い名前とても長い}\n"
                                     "  - {id: SH-02, role: " + "あ" * 41 + "}\n")
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path, files), None, False).items if i["code"] == "S1"]
    assert any("SH-01" in m and "20 字まで" in m for m in msgs)
    assert any("SH-02" in m and "label" in m for m in msgs)


def test_業務フローの手順の長い文に短い名前が無いとエラー_flow_が無い業務は警告(tmp_path):
    root = make(tmp_path, _with_flow("""
        - {id: BP-01-S01, kind: task, actor: SH-01, phase: PH-01, step: 営業事務が電話とFAXで受けた注文を受注として画面から登録する}
        - {id: BP-01-S02, kind: end, outcome: OC-1, step: 終わり}
    """))
    errs = [i for i in spec_check.run(root, None, False).items if i["code"] == "S1" and i["level"] == "error"]
    assert errs and "BP-01-S01" in errs[0]["msg"] and "番号と ID" in errs[0]["msg"]
    files = dict(OK_REQ)
    files[R("business-requirements.yaml")] = "processes:\n  - {id: BP-01, name: 受注, to_be: [営業事務が注文を登録する]}\n"
    (tmp_path / "b").mkdir()
    p2 = " ".join(i["msg"] for i in spec_check.run(make(tmp_path / "b", files), None, False).items if i["code"] == "P2")
    assert "BP-01" in p2 and "flow" in p2


def test_費用の金額が合わない_根拠が無い_仮のままフェーズゲートは_K1(tmp_path):
    files = dict(OK_REQ)
    files[R("estimate.yaml")] = """
        items: []
        costs:
          - {id: CT-01, category: クラウド利用料, item: AWS RDS, env: 本番, kind: 月額, unit_price: 1000, quantity: 3, amount: 2000, status: 仮}
          - {id: CT-02, category: クラウド利用料, item: AWS S3, env: 本番, kind: 月額, unit_price: 10, quantity: 5, amount: 50,
             basis: "料金表 USD 0.025/GB（2026-12-19 取得）", status: 確定}
    """
    root = make(tmp_path, files)
    errs = [i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "K1" and i["level"] == "error"]
    warns = [i["msg"] for i in spec_check.run(root, "req", False).items if i["code"] == "K1" and i["priority"] == "中" and i["level"] == "error"]
    assert any("CT-01" in m and "合わない" in m for m in errs)
    assert not any("CT-02" in m for m in errs)
    assert any("CT-01" in m and "根拠" in m for m in warns)
    assert any("為替" in m for m in warns)
    assert any("仮のまま" in m for m in warns)


def test_業務の区分が無いと_P2_手順の区分が知らないと_P1(tmp_path):
    root = make(tmp_path, _with_flow(GOOD_FLOW.replace("means: screen, fn: FN-001,", "means: screen, fn: FN-001, phase: PH-09,")))
    assert any("PH-09" in i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "P1")
    (tmp_path / "b").mkdir()
    root = make(tmp_path / "b", _with_flow(GOOD_FLOW, head="trigger: 注文\n    outcomes: [{id: OC-1, result: 確定}, {id: OC-2, result: 断る}]"))
    assert any("phases" in i["msg"] for i in spec_check.run(root, None, False).items if i["code"] == "P2")


def test_大日程の期間が逆_WBS_に無いと_J1_TBD_に問合せが無いと_J2(tmp_path):
    files = dict(OK_REQ)
    files[R("plan.yaml")] = """
        schedule: [{wbs: "1", task: 要件定義, start: TBD, end: TBD}]
        master_schedule:
          from: "2027-03"
          to: "2027-12"
          phases:
            - {id: PH-1, name: 要件定義, start: "2027-05", end: "2027-03", wbs: ["1"]}
            - {id: PH-2, name: 設計, start: "2027-06", end: TBD, wbs: ["9"]}
    """
    rep = spec_check.run(make(tmp_path, files), None, False)
    j1 = " ".join(i["msg"] for i in rep.items if i["code"] == "J1")
    j2 = " ".join(i["msg"] for i in rep.items if i["code"] == "J2")
    assert "PH-1" in j1 and "「9」" in j1
    assert "PH-2" in j2 and "問合せ" in j2


def test_想定の画面が原本に無い機能や人を指すと_V1_画面に載らない機能と画面が無いと_V2(tmp_path):
    files = dict(OK_REQ)
    files[R("functional-requirements.yaml")] = """
        items:
          - {id: FN-001, name: 受注登録, kind: 機能, br: [BR-001]}
          - {id: FN-002, name: 受注登録の画面, kind: 画面, br: [BR-001]}
        screens:
          - {id: SC-01, name: 受注登録, users: [SH-01, SH-99], type: 登録・更新, device: [PC], functions: [FN-001, FN-404], bp: [BP-77], status: 想定}
    """
    rep = spec_check.run(make(tmp_path, files), None, False)
    v1 = " ".join(i["msg"] for i in rep.items if i["code"] == "V1")
    v2 = " ".join(i["msg"] for i in rep.items if i["code"] == "V2")
    assert "FN-404" in v1 and "SH-99" in v1 and "BP-77" in v1
    assert "FN-002" in v2                                   # kind 画面の機能がどの画面にも載っていない
    (tmp_path / "b").mkdir()
    no = spec_check.run(make(tmp_path / "b", dict(OK_REQ)), "req", False)
    assert any(i["code"] == "V2" and i["level"] == "error" and "screens" in i["msg"] for i in no.items)
    assert any(i["code"] == "V2" and i["level"] == "warn" for i in spec_check.run(tmp_path / "b", None, False).items)


def test_状態の遷移の判断に条件が無い_出口が_1_つだと_P2(tmp_path):
    files = dict(OK_REQ)
    files[R("business-requirements.yaml")] = """
        processes:
          - id: BP-01
            name: 受注
            states:
              order: [登録, 保留, 確定]
              transitions:
                - {from: 登録, to: 確定, decision: 与信は通るか, when: 通る}
                - {from: 登録, to: 保留, decision: 与信は通るか}
                - {from: 保留, to: 確定, decision: 承認するか, when: 承認する}
    """
    msgs = [i["msg"] for i in spec_check.run(make(tmp_path, files), None, False).items
            if i["code"] == "P2" and "状態の遷移" in i["msg"]]
    assert any("登録 → 保留" in m and "when" in m for m in msgs)
    assert any("承認するか" in m and "1 つしか無い" in m for m in msgs)
    assert not any("与信は通るか" in m and "1 つしか無い" in m for m in msgs)


def test_生きている行が削除にした機能要件を指すと_Y4_の警告_履歴の項目と決定の記録は見ない(tmp_path):
    files = dict(OK_REQ)
    files[R("functional-requirements.yaml")] = OK_REQ[R("functional-requirements.yaml")].rstrip() + \
        "\n          - {id: FN-002, name: 受注の画面, kind: 画面, br: [BR-001], status: 削除, replaced_by: SC-01}\n"
    files[R("architecture.yaml")] = """
        items:
          - {id: AR-01, name: アプリ, choice: 案, fn: [FN-001, FN-002], reason: 1 つのアプリ}
          - {id: AR-02, name: 古い案, choice: 案, fn: [FN-002], status: 削除}
    """
    root = make(tmp_path, files)
    rep = spec_check.run(root, None, False)
    y4 = [i for i in rep.items if i["code"] == "Y4"]
    assert len(y4) == 1 and y4[0]["level"] == "warn" and "AR-01" in y4[0]["msg"] and "FN-002" in y4[0]["msg"] and "SC-01" in y4[0]["msg"]
    assert "Y4" not in codes(root)   # エラーにはしない


def test_改版の記録が読めない_形が違うと_E4_のエラー(tmp_path):
    root = make(tmp_path, {**OK_REQ, "docs/00-project/revisions.yaml": "revisions:\n  - {version: req/v1, summary: [壊れ\n"})
    rep = spec_check.run(root, None, False)
    e4 = [i for i in rep.items if i["code"] == "E4"]
    assert e4 and e4[0]["level"] == "error" and "読めない" in e4[0]["msg"]
    (root / "docs/00-project/revisions.yaml").write_text("revisions: {version: req/v1}\n", encoding="utf-8")
    assert "E4" in codes(root)
    (root / "docs/00-project/revisions.yaml").write_text("revisions:\n  - {summary: 版が無い}\n", encoding="utf-8")
    assert "E4" in codes(root)
    (root / "docs/00-project/revisions.yaml").write_text("revisions:\n  - {version: req/v1, summary: 初版}\n", encoding="utf-8")
    assert "E4" not in codes(root)


# ---------------------------------------------------------------- 案件種別・scopes・データ移行（Q1〜Q3）
R2 = "docs/00-project/decisions.yaml"


def case_check(tmp_path, body: str, files: dict | None = None, level="warn"):
    tmp_path.mkdir(exist_ok=True)
    root = make(tmp_path, {**OK_REQ, "project.yaml": "project:\n" + textwrap.indent(textwrap.dedent(body), "  "), **(files or {})})
    rep = spec_check.run(root, None, False)
    return [i for i in rep.items if i["code"] in ("Q1", "Q2", "Q3") and i["level"] == level]


def test_案件種別は_standard_か_migration(tmp_path):
    assert case_check(tmp_path / "a", "project_type: standard\nbusiness: main\n") == []
    assert case_check(tmp_path / "b", "project_type: \"{{PROJECT_TYPE}}\"\n") == []     # 雛形の置き換え前は言わない
    assert case_check(tmp_path / "c", "business: main\n") == []                          # 書かない案件は未定
    got = case_check(tmp_path / "d", "project_type: scratch\n")
    assert [i["code"] for i in got] == ["Q1"] and "scratch" in got[0]["msg"]


def test_混在の_scopes_は種別と根拠を持つ(tmp_path):
    ok = """
    project_type: migration
    scopes:
      - {area: 受注, type: マイグレ, method: rewrite, data_migration: 有, basis: [RFP-001]}
      - {area: 分析, type: スクラッチ, basis: [RFP-002]}
    """
    assert case_check(tmp_path / "a", ok) == []
    got = case_check(tmp_path / "b", """
    project_type: standard
    scopes:
      - {area: 受注, type: マイグレ, method: lift, data_migration: なし, basis: [RFP-999]}
      - {type: 新規}
    """)
    text = " / ".join(i["msg"] for i in got)
    for word in ("method が「lift」", "data_migration が「なし」", "RFP-999", "type が「新規」", "area（まとまりの名前）が無い",
                 "根拠の RFP の ID", "standard なのに"):
        assert word in text, word
    assert {i["code"] for i in got} == {"Q2"}
    got = case_check(tmp_path / "c", "project_type: migration\nscopes: [{area: 分析, type: スクラッチ, basis: [RFP-001]}]\n")
    assert ["マイグレのまとまりが無い" in i["msg"] for i in got] == [True]


def test_データ移行は有が既定_無は理由を決定の記録に残す(tmp_path):
    assert case_check(tmp_path / "a", "project_type: standard\n") == []          # 書かなければ有
    assert case_check(tmp_path / "b", "project_type: standard\ndata_migration: 有\n") == []
    got = case_check(tmp_path / "c", "project_type: standard\ndata_migration: no\n")
    assert [i["code"] for i in got] == ["Q3"]
    got = case_check(tmp_path / "d", "project_type: standard\ndata_migration: 無\n")
    assert [(i["code"], i["priority"]) for i in got] == [("Q3", "中")]
    dc = {R2: "items:\n  - {id: DC-001, decision: データ移行は無し。新規の業務で移すデータが無いため, decided_on: 2026-01-01, "
              "decided_by: PM, affects: [BR-001]}\n"}
    assert case_check(tmp_path / "e", "project_type: standard\ndata_migration: 無\n", dc) == []
    got = case_check(tmp_path / "f", "project_type: migration\ndata_migration: 無\n"
                     "scopes: [{area: 受注, type: マイグレ, data_migration: 有, basis: [RFP-001]}]\n", dc)
    assert [i["code"] for i in got] == ["Q3"] and "有のまとまり" in got[0]["msg"]


def test_テーラリングで作らない文書の欠けは言わず_原本の誤りは_Q4(tmp_path):
    from test_plan_docs import MIG
    plan = {R("plan.yaml"): "schedule:\n  - {task: 要件定義, start: 2027-01-05, end: 2027-02-26}\n"}

    def run(name, project, files=None):
        (tmp_path / name).mkdir()
        root = make(tmp_path / name, {**OK_REQ, **plan, "project.yaml": project, **(files or {})})
        return spec_check.run(root, None, False).items
    std = "project: {business: main, project_type: standard}\n"
    got = {i["code"].split(".")[0] for i in run("a", std)}
    assert {"Z1", "Z3"} <= got
    tail = {"docs/00-project/tailoring.yaml": "items:\n  - {doc: DOC-P03, create: 作成しない, reason: 移行が無い}\n"
                                              "  - {doc: DOC-T01, create: ほかで代える}\n"}
    items = run("b", std, tail)
    got = {i["code"] for i in items}
    assert not {c for c in got if c.split(".")[0] in ("Z1", "Z3")}
    q4 = [i for i in items if i["code"] == "Q4"]
    assert ["DOC-T01" in i["msg"] for i in q4 if i["priority"] == "中"] == [True]           # 理由の欠けは T01 だけ
    assert [i["level"] for i in q4 if i["priority"] == "低"] == ["info", "info"]           # 人が初期値から変えた行は情報
    # データ移行が無の案件: 移行計画書は切り替えと切り戻しの記載事項だけを見る
    part = {R("migration-plan.yaml"): yaml.safe_dump({"cutover": MIG["cutover"], "fallback": MIG["fallback"]}, allow_unicode=True)}
    none = "project: {business: main, project_type: standard, data_migration: 無}\n"
    assert not [i for i in run("c", none, part) if i["code"].split(".")[0] == "Z3"]
    assert [i for i in run("d", std, part) if i["code"] == "Z3"]


def test_project_type_が未定のままは情報で知らせる(tmp_path):
    for n, body in enumerate(("project_type:\n", 'project_type: ""\n')):
        assert case_check(tmp_path / f"w{n}", body) == []
        got = case_check(tmp_path / f"i{n}", body, level="info")
        assert [(i["code"], i["priority"]) for i in got] == [("Q1", "低")] and "未定のまま" in got[0]["msg"]


def test_データ移行が無なのに移行計画にデータがある_理由は無いと書いた決定で見る(tmp_path):
    none = "project_type: standard\ndata_migration: 無\n"

    def dc(text):
        return {R2: f"items:\n  - {{id: DC-001, decision: {text}, decided_on: 2026-01-01, decided_by: PM, affects: [BR-001]}}\n"}
    for n, text in enumerate(("データ移行は無し", "データ移行はしない", "データの移行は行わない", "データ移行は無。新規の業務のため",
                              "データ移行の対象は無い", "データ移行は対象外", "移行するデータは無い", "データは移行しない", "旧のデータは移さない", "データ移行はしないと決めた")):
        assert case_check(tmp_path / f"ok{n}", none, dc(text)) == [], text
    for n, text in enumerate(("データ移行は無停止で行う", "データ移行は夜間に行う", "帳票の出力は無し", "データ移行に問題はない",
                              "データ移行の漏れが無いよう確認する", "移行するデータに漏れが無い", "データ移行は欠かせない", "データ移行しないと業務が止まる", "データ移行がないと困る")):
        got = case_check(tmp_path / f"ng{n}", none, dc(text))
        assert [(i["code"], i["priority"]) for i in got] == [("Q3", "中")], text
    files = {**dc("データ移行は無し"), R("migration-plan.yaml"): "data:\n  - {id: MP-01, name: 得意先}\n"}
    got = case_check(tmp_path / "plan", none, files)
    assert [(i["code"], i["priority"]) for i in got] == [("Q3", "高")] and "MP-01" in got[0]["msg"]
    assert case_check(tmp_path / "yes", "project_type: standard\n", files) == []


# ---------------------------------------------------------------- Y5 流れの書き方でカンマに切られた値
SCREEN = "specs/design/main/screens/SC-01.yaml"


def y5(tmp_path, body: str, rel: str = SCREEN):
    root = make(tmp_path, {**OK_REQ, rel: body})
    return [i for i in spec_check.run(root, None, False).items if i["code"] == "Y5"]


@pytest.mark.parametrize("line,key,head,whole", [
    ("- {id: MSG-01, text: 1,000 件を超えました}", "text", "1", "1,000 件を超えました"),
    ("- {when: 数量の欄を離れた・1〜9,999 の外, id: MSG-02}", "when", "数量の欄を離れた・1〜9", "数量の欄を離れた・1〜9,999 の外"),
    ("- {type: decimal(12,0)}", "type", "decimal(12", "decimal(12,0)"),
    ("- {text: 在庫が足りません（引当, 取消）}", "text", "在庫が足りません（引当", "在庫が足りません（引当, 取消）"),
    ("- {text: 在庫（引当, 理由: 欠品）}", "text", "在庫（引当", "在庫（引当, 理由: 欠品）"),
    ("- {text: 保存しました, 続きは一覧で。例: 受注}", "text", "保存しました", "保存しました, 続きは一覧で。例: 受注"),
    ("- {text: 合計は 1,000,000 円まで}", "text", "合計は 1", "合計は 1,000,000 円まで"),
    ("- {text: Saved, please reload}", "text", "Saved", "Saved, please reload"),
])
def test_流れの書き方でカンマに切られた値は_Y5(tmp_path, line, key, head, whole):
    found = y5(tmp_path, f"messages:\n  {line}\n")
    assert [i["level"] for i in found] == ["error"]   # 1 つの値は 1 件（カンマが 2 つでも）
    assert found[0]["where"] == SCREEN
    msg = found[0]["msg"]
    assert msg.startswith("2 行:") and f"{key} の値が「{head}」で切れ" in msg and f"{key}: '{whole}'" in msg


@pytest.mark.parametrize("line", [
    "- [明細は 1,000 件まで]",
    "- [在庫（引当, 取消）, 出荷]",
])
def test_流れの並びで切れた値も_Y5(tmp_path, line):
    found = y5(tmp_path, f"notes:\n  {line}\n")
    assert len(found) == 1 and "'" in found[0]["msg"]


def test_流れの書き方の正しい書き方は_Y5_にしない(tmp_path):
    body = """
    a:
      - {text: "1,000 件を超えました", when: '在庫（引当, 取消）', id: MSG-01}
      - {inputs: [受注, 出荷], sizes: [1,200,300], range: [0,100], ratio: {min: 1, max: 1000}}
      - {empty: , other: null, k: x,}
      - {rates: [0.01,999.99], at: [35.681236,139.767125], steps: [1.5,100.0], codes: [001,002,003], n: [1,000]}
      - {time: 09:00, url: "https://example.invalid/?a=1,000"}
      - {rows: [{no: 1, qty: 100}, {no: 2, qty: 200}], name: {{PROJECT}}}
      - {id: MSG-02,   # 注, 1,000
         text: 条件を絞る}
    b:
      text: 条件に合う受注が 1,000 件を超えました, 条件を絞ってください
      note: |
        {text: 1,000 件}
    """.replace(", name: {{PROJECT}}", "")
    assert y5(tmp_path, body) == []


@pytest.mark.parametrize("rel", ["specs/unit/main/FN-001.yaml", "docs/02-design/03-interfaces/interfaces.yaml",
                                 "specs/design/main/openapi.yaml", "docs/00-project/lead-policy.yaml"])
def test_Y5_は原本の置き場所のどこでも見る(tmp_path, rel):
    assert [i["where"] for i in y5(tmp_path, "x:\n  - {text: 1,000 件}\n", rel)] == [rel]


def fix_of(msg: str) -> str:
    """案内の「値の全体を引用符で包む（…）」の中の、写して使う部分。"""
    return msg.split("値の全体を引用符で包む（", 1)[1].rsplit("）。", 1)[0]


@pytest.mark.parametrize("line,whole", [
    (r"{p: C:\data\x,1}", r"C:\data\x,1"),
    ("""{t: 彼は"はい"と言い it's, ok}""", """彼は"はい"と言い it's, ok"""),
    ("{t: A|B, C}", "A|B, C"),
    ("{t: 在庫（引当, 返品, 訂正）}", "在庫（引当, 返品, 訂正）"),
])
def test_Y5_の直し方は写して読める_YAML(tmp_path, line, whole):
    found = y5(tmp_path, f"messages:\n  - {line}\n")
    assert len(found) == 1
    assert list(yaml.safe_load(fix_of(found[0]["msg"])).values()) == [whole]


def test_流れの並びの括弧は閉じる所まで_1_つの値(tmp_path):
    found = y5(tmp_path, "notes:\n  - [在庫（引当, 返品, 訂正）, 出荷]\n")
    assert len(found) == 1 and yaml.safe_load(fix_of(found[0]["msg"])) == "在庫（引当, 返品, 訂正）"


def test_表の中身の縦棒は表を壊さない(tmp_path, capsys, monkeypatch):
    root = make(tmp_path, {**OK_REQ, SCREEN: "messages:\n  - {t: A|B, C}\n"})
    monkeypatch.setattr("sys.argv", ["spec_check.py", "--root", str(root)])
    assert spec_check.main() == 1
    row = next(line for line in capsys.readouterr().out.splitlines() if "| Y5 |" in line)
    assert "A\\|B, C" in row and "｜" not in row


def test_単体テストのケースに題も出どころも無ければ知らせる(tmp_path):
    """単体テスト仕様書の「ケース」の欄は name か from から作る。どちらも無いと「—」になり、何を確かめるかを入力と期待から読み取ることになる。
    原本は機能ごとに分かれて数十本になるので、案件で 1 行にまとめる（1 本ずつ出すと、ほかの知らせが埋もれる）。"""
    files = dict(OK_REQ)
    files["specs/unit/main/a.yaml"] = "items:\n  - {id: UT-001, aspect: 排他の衝突, expected: b}\n  - {id: UT-002, name: 版が古い, expected: b}\n"
    files["specs/unit/main/b.yaml"] = ("items:\n  - {id: UT-003, aspect: 排他の衝突, expected: b}\n"
                                       "  - {id: UT-004, from: 'RL-01#R1', expected: b}\n")   # 出どころがあれば、欄はそこから作る
    found = [i for i in spec_check.run(make(tmp_path, files), None, False).items if i["code"] == "U7"]
    assert [i["level"] for i in found] == ["warn"] and found[0]["where"] == "specs/unit/"
    assert "2 件（2 本の原本）" in found[0]["msg"] and "UT-001" in found[0]["msg"] and "UT-002" not in found[0]["msg"] and "UT-004" not in found[0]["msg"]


def test_単体テストのケースの_name_の欄を_書き方と空の原本で案内する():
    root = pathlib.Path(__file__).resolve().parents[2]
    text = (root / ".claude/skills/design-docs/references/schemas.md").read_text(encoding="utf-8")
    section = text.split("## specs/unit/{業務}/*.yaml（単体テスト仕様）")[1].split("\n## ")[0]
    assert "\n    name: " in section
    assert "\n  name: " in (root / "templates/blank/原本/specs/unit/main/units.yaml").read_text(encoding="utf-8")
