"""部分の凍結（spec-release の features）は、凍結する feature に関わる指摘だけで止める（backlog 153）。"""
import pathlib
import textwrap

import pytest
import spec_check
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]


def feature(fn: str, extra: str = "") -> str:
    return f"""# language: ja
機能: {fn} の振る舞い

  @{fn} {extra}
  シナリオ: {fn} を使う
    もし {fn} を使う
    ならば 結果が残る
"""


def repo(tmp: pathlib.Path, functions: str, inquiries: str = "items: []", extra: dict | None = None) -> pathlib.Path:
    """機能 A（FN-001。specs/features/sales/order.feature）と機能 B（FN-002。billing.feature）。"""
    files = {
        "project.yaml": "project: {business: sales}\n",
        "docs/01-requirements/03-system/functional-requirements.yaml":
            "items:\n  - {id: FN-001, title: 受注の登録, br: [BR-001]}\n  - {id: FN-002, title: 請求の締め, br: [BR-002]}\n",
        "docs/01-requirements/02-business/business-requirements.yaml":
            "items:\n  - {id: BR-001, title: 受注}\n  - {id: BR-002, title: 請求}\n",
        "docs/02-design/01-functions/functions.yaml": functions,
        "docs/01-requirements/shared/inquiries.yaml": inquiries,
        "specs/features/sales/order.feature": feature("FN-001"),
        "specs/features/sales/billing.feature": feature("FN-002"),
        **(extra or {}),
    }
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return tmp


OK = "{id: %s, name: x, screens: [SC-01], input: a, process: b, output: c}"
NG = "{id: %s, name: x, input: a, process: b, output: c}"   # 画面も API もバッチも無い → D1 のエラー
SCREENS = {"docs/02-design/02-screens/screens.yaml": "items:\n  - {id: SC-01, name: 受注, fn: [FN-001]}\n"}


def funcs(a: str = OK, b: str = OK) -> str:
    return "items:\n  - " + a % "FN-001" + "\n  - " + b % "FN-002" + "\n"


def run(root, features=None):
    return spec_check.run(root, "spec", False, features=features)


def hits(rep, word: str, level: str = "error"):
    return [i for i in rep.items if i["level"] == level and word in i["msg"]]


def test_全部の凍結では機能_B_の不備で止まる(tmp_path):
    rep = run(repo(tmp_path, funcs(b=NG), extra=SCREENS))
    assert hits(rep, "FN-002 に画面・API・バッチ")


def test_機能_A_だけの凍結では機能_B_の不備で止まらず_警告に下げる(tmp_path):
    rep = run(repo(tmp_path, funcs(b=NG), extra=SCREENS), ["sales/order"])
    assert not hits(rep, "FN-002 に画面・API・バッチ")
    low = hits(rep, "FN-002 に画面・API・バッチ", "warn")
    assert low and "対象外" in low[0]["msg"] and low[0]["out_of_scope"]


def test_機能_A_だけの凍結でも機能_A_の不備では止まる(tmp_path):
    rep = run(repo(tmp_path, funcs(a=NG), extra=SCREENS), ["sales/order.feature"])
    assert hits(rep, "FN-001 に画面・API・バッチ")


def test_機能_B_だけを止める問合せは_A_の凍結では止めず_どこにも結びつかない問合せは止める(tmp_path):
    inq = """
        items:
          - {id: INQ-001, question: 締め日は？, stage: 設計, status: 下書き, blocks: [FN-002]}
          - {id: INQ-002, question: 全体の方式は？, stage: 設計, status: 下書き}
        """
    rep = run(repo(tmp_path, funcs(), inq, SCREENS), ["sales/order"])
    assert not hits(rep, "INQ-001（") and hits(rep, "INQ-001（", "warn")
    assert hits(rep, "INQ-002（")


def test_WBS_などの_PJ_管理の指摘は_部分の凍結では止めない(tmp_path):
    plan = "items: []\nwbs:\n  - {phase: 9, tasks: []}\nschedule: []\n"
    root = repo(tmp_path, funcs(), extra={**SCREENS, "docs/01-requirements/04-plan/plan.yaml": plan})
    assert [i for i in run(root).items if i["code"].startswith("W") and i["level"] == "error"]
    part = run(root, ["sales/order"])
    assert not [i for i in part.items if i["code"].startswith("W") and i["level"] == "error"]
    assert [i for i in part.items if i["code"].startswith("W") and i.get("out_of_scope")]


def test_YAML_が読めない全体の不備は部分の凍結でも止まる(tmp_path):
    root = repo(tmp_path, funcs(), extra={**SCREENS, "docs/02-design/01-functions/batches.yaml": "items: [\n"})
    assert [i for i in run(root, ["sales/order"]).errors if i["code"] == "Y1"]


def test_凍結しない_feature_のファイルの不備では止まらない(tmp_path):
    bad = feature("FN-002", "@FN-999")
    root = repo(tmp_path, funcs(), extra={**SCREENS, "specs/features/sales/billing.feature": bad})
    assert [i for i in run(root).errors if i["code"] == "G2"]
    assert not [i for i in run(root, ["sales/order"]).errors if i["code"] == "G2"]
    assert [i for i in run(root, ["sales"]).errors if i["code"] == "G2"]          # フォルダの指定は中の全部


def test_無い_feature_はエラー(tmp_path):
    with pytest.raises(ValueError, match="sales/nothing"):
        run(repo(tmp_path, funcs()), ["sales/nothing"])


def test_FN_のタグが無い_feature_は範囲が決められないので全部を見る(tmp_path):
    plain = "# language: ja\n機能: 非機能\n\n  @NF-01\n  シナリオ: 速い\n    もし 使う\n    ならば 速い\n"
    root = repo(tmp_path, funcs(b=NG), extra={**SCREENS, "specs/features/sales/nf.feature": plain})
    rep = run(root, ["sales/nf"])
    assert hits(rep, "FN-002 に画面・API・バッチ")
    assert [i for i in rep.infos if i["code"] == "G6"]


def test_対象外の指摘はゲートの記録に残さない(tmp_path):
    import check_levels
    items = [{"level": "warn", "code": "A1", "where": "a", "msg": "外", "raw": "外", "priority": "中", "out_of_scope": True},
             {"level": "warn", "code": "A1", "where": "a", "msg": "内", "raw": "内", "priority": "中"}]
    check_levels.record_gate(tmp_path, "spec", "spec/v1", items)
    log = yaml.safe_load((tmp_path / check_levels.GATE_LOG).read_text(encoding="utf-8"))
    assert [r["msg"] for r in log["gates"][0]["open"]] == ["内"]


def test_spec_release_は凍結の一覧を検査に渡す():
    text = (ROOT / ".github/workflows/spec-release.yml").read_text(encoding="utf-8")
    assert "--features" in text
    assert text.index("--features") < text.index("git tag -a")   # 検査の後にタグ
