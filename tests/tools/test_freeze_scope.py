"""部分の凍結（spec-release の features）は、凍結する feature に関わる指摘だけで止める（backlog 153）。"""
import pathlib
import re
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


# 共通の画面・表に掛かる問合せは、止める機能が書いてあっても、その画面・表を使う機能にも掛ける（backlog 153）
SHARED = {
    "docs/02-design/02-screens/screens.yaml":
        "items:\n  - {id: SC-01, name: 受注, fn: [FN-001]}\n  - {id: SC-02, name: 請求, fn: [FN-002]}\n",
    "specs/design/sales/entities/EN-001.yaml": "id: EN-001\nname: 受注\nattributes: []\n",
    "docs/02-design/04-data/crud.yaml": "items:\n  - {fn: FN-001, entity: 受注, ops: C}\n",
}


@pytest.mark.parametrize("blocks", ["SC-01, FN-002", "FN-002, EN-001"])
def test_止める機能が書いてあっても_凍結する機能の使う画面と表に掛かる問合せは止める(tmp_path, blocks):
    inq = f"items:\n  - {{id: INQ-001, question: 扱いは？, stage: 設計, status: 下書き, blocks: [{blocks}]}}\n"
    root = repo(tmp_path, funcs(), inq, SHARED)
    assert spec_check.Repo(root, spec_check.Report()).entities   # 前提: 表の原本が読めている
    assert hits(run(root, ["sales/order"]), "INQ-001（")


def test_凍結しない機能だけの画面に掛かる問合せは_止めない(tmp_path):
    inq = "items:\n  - {id: INQ-001, question: 扱いは？, stage: 設計, status: 下書き, blocks: [SC-02, FN-002]}\n"
    rep = run(repo(tmp_path, funcs(), inq, SHARED), ["sales/order"])
    assert not hits(rep, "INQ-001（") and hits(rep, "INQ-001（", "warn")


def scope_of(tmp_path):
    import freeze_scope
    root = repo(tmp_path, funcs(), extra=SHARED)
    return freeze_scope.Scope(spec_check.Repo(root, spec_check.Report()), ["sales/order"])


def item(code: str) -> dict:
    """凍結しない機能の画面を指す、残す理由の要る警告。"""
    return {"level": "error", "code": code, "where": "docs/documents.yaml", "msg": "SC-02 の扱いが無い", "raw": "SC-02 の扱いが無い",
            "priority": "中"}


@pytest.mark.parametrize("code", ["V3", "V4"])
def test_共通の画面とアプリの機能の抜けは_部分の凍結でも止める(tmp_path, code):
    assert not scope_of(tmp_path).outside(item(code))


@pytest.mark.parametrize("code", ["F1", "F2", "X1", "L1", "S1"])
def test_文書の検査の警告は_相手が分からなければ対象外(tmp_path, code):
    unknown = {**item(code), "msg": "章に図が無い", "raw": "章に図が無い"}
    assert scope_of(tmp_path).outside(unknown)


@pytest.mark.listing
def test_文書の検査の番号の指定は_番号の表にある番号に当たる():
    import check_levels
    import freeze_scope
    codes = {k.split(".")[0] for k in check_levels.load_table(ROOT)["levels"]}
    parts = freeze_scope.DOC_CODES.pattern.removeprefix("^(").removesuffix(")$").split("|")
    assert [p for p in parts if not any(re.fullmatch(p, c) for c in codes)] == []


def test_2_桁の画面の_ID_の設計のファイルも_機能へたどる(tmp_path):
    scope = scope_of(tmp_path)
    of = lambda sid: {"level": "warn", "code": "F1", "where": f"specs/design/sales/screens/{sid}.yaml", "msg": "図が無い",
                      "raw": "図が無い", "priority": "中"}
    assert not scope.outside(of("SC-01"))   # 凍結する機能の画面
    assert scope.outside(of("SC-02"))


@pytest.mark.parametrize("other", ["RK-01", "全体の方式"])
def test_機能へたどれない先が混ざる問合せは_部分の凍結でも止める(tmp_path, other):
    inq = f"items:\n  - {{id: INQ-001, question: 扱いは？, stage: 設計, status: 下書き, blocks: [FN-002, '{other}']}}\n"
    assert hits(run(repo(tmp_path, funcs(), inq, SHARED), ["sales/order"]), "INQ-001（")


def test_凍結しない画面の原本が読み違えられる指摘は_部分の凍結でも止める(tmp_path):
    cut = "id: SC-02\nfields:\n  - {name: 区分, rule: 受注の後, 出荷の前}\n"
    root = repo(tmp_path, funcs(), extra={**SHARED, "specs/design/sales/screens/SC-02.yaml": cut})
    assert [i for i in run(root).errors if i["code"] == "Y5"]   # 前提: 全部の凍結で出る
    assert [i for i in run(root, ["sales/order"]).errors if i["code"] == "Y5"]


def test_凍結しない画面の_ID_の形でない参照の指摘は_部分の凍結でも止める(tmp_path):
    bad = "id: SC-01\nfn: [FN001]\n"
    root = repo(tmp_path, funcs(b=OK.replace("SC-01", "SC-02")), extra={**SHARED, "specs/design/sales/screens/SC-01.yaml": bad})
    assert [i for i in run(root).items if i["code"] == "Y6"]   # 前提: 全部の凍結で出る
    y6 = [i for i in run(root, ["sales/billing"]).items if i["code"] == "Y6"]   # SC-01 の画面も指摘の文の例（SC-01）も、凍結しない側
    assert y6 and not any(i.get("out_of_scope") for i in y6)


def test_Y_の番号は_いつも止めるか_指す先の検査かを決めてある():
    import freeze_scope
    emitted = {m for p in (ROOT / "tools").glob("*.py") for m in re.findall(r'rep\.(?:err|warn)\("(Y\d+)"', p.read_text(encoding="utf-8"))}
    by_reference = {"Y3", "Y4"}   # 指す先の検査。ID から機能へたどって仕分ける
    assert emitted - by_reference - freeze_scope.ALWAYS == set()


# 改版の記録は版の全体の物で、機能では分けられない（backlog 636）
REVISIONS = "docs/00-project/revisions.yaml"


def e4(rep, level: str = "error") -> list[str]:
    return [i["msg"] for i in rep.items if i["code"] == "E4" and i["level"] == level]


@pytest.mark.parametrize("row, want", [
    (None, "spec/v2 の改版の記録が無い"),
    ("{version: spec/v2, kind: 内容, approved_by: 顧客の部長}", "改訂の理由（reason）が無い"),
    ("{version: spec/v2, kind: 内容, reason: 画面を足した}", "承認者（approved_by）が無い"),
], ids=["記録が無い", "理由が無い", "承認者が無い"])
def test_部分の凍結でも_その版の改版の記録の欠けでは止まる(tmp_path, row, want):
    extra = dict(SCREENS)
    if row:
        extra[REVISIONS] = f"revisions:\n  - {row}\n"
    root = repo(tmp_path, funcs(), extra=extra)
    for features in (None, ["sales/order"]):
        rep = spec_check.run(root, "spec", False, gate_name="spec/v2", features=features)
        assert any(want in m for m in e4(rep)), (features, e4(rep), e4(rep, "warn"))
