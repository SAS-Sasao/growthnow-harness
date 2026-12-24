"""U3（単体テストと単体テスト仕様の対応）の「テストが無い」は、凍結の版の本文の features に入っていて、
確定の一覧（docs/00-project/test-locks）がある feature の UT だけに言う（build の周の PR が、まだ作らない分で赤にならない）。
テストの名前の UT 番号は桁を決めずに読む（4 桁の UT を 3 桁に切らない）。"""
import subprocess

import spec_check
import test_lock
from test_spec_check import make

FILES = {
    "specs/features/sales/order.feature": "# language: ja\n機能: 受注\n\n  @FN-001\n  シナリオ: a\n\n  @FN-001\n  シナリオ: b\n",
    # 請求の筋書きは受注の機能（FN-001）にも 1 回触れる。受け持ちは付けた回数の多い受注
    "specs/features/sales/billing.feature": "# language: ja\n機能: 請求\n\n  @FN-002 @FN-001\n  シナリオ: c\n",
    "specs/unit/sales/FN-001.yaml": """
        items:
          - {id: UT-001, fn: [FN-001], expected: a}
          - {id: UT-133, fn: [FN-001], expected: a}
          - {id: UT-1337, from: FN-001, expected: a}
    """,
    "specs/unit/sales/FN-002.yaml": """
        items:
          - {id: UT-002, fn: [FN-002], expected: a}
          - {id: UT-003, expected: a}
    """,
}
TWO = {"tests/unit/test_order.py": "def test_UT_001_受注():\n    pass\n\ndef test_UT_1337_受注_input_1件():\n    pass\n"}


def git(root, *args):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
                   check=True, capture_output=True)


def project(tmp_path, tests=TWO, frozen=None, locks=()):
    """frozen: タグ spec/v1 の本文の features の行（None はタグ無し。"" は features の行の無いタグ）。"""
    tmp_path.mkdir(exist_ok=True)
    root = make(tmp_path, FILES | tests)
    git(root, "init", "-q")
    git(root, "add", "-A")
    git(root, "commit", "-qm", "x")
    if frozen is not None:
        git(root, "tag", "-a", "spec/v1", "-m", "設計の承認 spec/v1", *(["-m", f"features: {frozen}"] if frozen else []))
    for name in locks:
        test_lock.lock(root, name)
    return root


def u3(root, level="error"):
    rep = spec_check.Report()
    spec_check.check_unit_tests(spec_check.Repo(root, rep), rep)
    return [i["msg"] for i in rep.items if i["code"] == "U3" and i["level"] == level]


def missing(root):
    return sorted(m.split()[0] for m in u3(root) if m.endswith("のテストが無い"))


def test_テストを_2_件置いただけの案件では_U3_は_0_件(tmp_path):
    assert u3(project(tmp_path)) == []


def test_凍結して確定した_feature_の_UT_だけを求める(tmp_path):
    root = project(tmp_path, frozen="sales/order", locks=["sales/order"])
    assert missing(root) == ["UT-133"]                                  # UT-1337 は UT-133 と読まない


def test_凍結だけ_確定だけでは求めない(tmp_path):
    assert missing(project(tmp_path / "a", frozen="sales/order")) == []
    assert missing(project(tmp_path / "b", locks=["sales/order"])) == []
    assert missing(project(tmp_path / "c", frozen="sales/billing", locks=["sales/order"])) == []


def test_タグが無いのに確定の一覧があると_抜けを見ていないと警告する(tmp_path):
    assert any("spec/v" in m for m in u3(project(tmp_path, locks=["sales/order"]), "warn"))


def test_全部の_feature_が対象なら_機能へたどれない_UT_も求める(tmp_path):
    root = project(tmp_path, frozen="all", locks=["sales/order"])
    assert missing(root) == ["UT-133"]
    (root / "tests/unit/test_billing.py").write_text("def test_UT_002_請求():\n    pass\n", encoding="utf-8")
    test_lock.lock(root, "sales/billing")                              # 周が進んで、全部の feature が確定した
    assert missing(root) == ["UT-003", "UT-133"]


def test_features_の行の無い前の形の凍結の版は_全部とみなす(tmp_path):
    assert missing(project(tmp_path, frozen="", locks=["sales/order"])) == ["UT-133"]


def test_フォルダの名前の一覧は_中の_feature_の全部(tmp_path):
    assert missing(project(tmp_path, frozen="all", locks=["sales"])) == ["UT-002", "UT-003", "UT-133"]


def test_どの_feature_にも当たらない一覧は警告する(tmp_path):
    root = project(tmp_path, frozen="all", locks=["ordr"])
    assert any("ordr" in m for m in u3(root, "warn"))


def test_確定した_feature_に単体テストが_1_本も無ければ求める(tmp_path):
    root = project(tmp_path, tests={"tests/steps/test_order_steps.py": "x = 1\n"}, frozen="sales/order",
                   locks=["sales/order"])
    assert missing(root) == ["UT-001", "UT-133", "UT-1337"]


def test_仕様に無い番号は_絞りに関わらずエラー(tmp_path):
    root = project(tmp_path, tests={"tests/unit/test_x.py": "def test_UT_9999_x():\n    pass\n"})
    assert any("UT-9999" in m for m in u3(root))


def test_ほかの_feature_が_1_回触れただけの機能の分は求めない(tmp_path):
    root = project(tmp_path, tests={"tests/unit/test_billing.py": "def test_UT_002_請求():\n    pass\n"},
                   frozen="sales/billing", locks=["sales/billing"])
    assert missing(root) == []


def test_同じ回数で付けた機能の分は_どれか_1_つの_feature_が対象なら求める(tmp_path):
    tie = {"specs/features/sales/billing.feature": "# language: ja\n機能: 請求\n\n  @FN-001\n  シナリオ: c\n\n  @FN-001\n  シナリオ: d\n",
           "tests/unit/test_x.py": "def test_UT_002_x():\n    pass\n"}
    for name in ("sales/order", "sales/billing"):     # 名前の順などで 1 つに決めると、片方の周で抜ける
        root = project(tmp_path / name.replace("/", "-"), tests=tie, frozen=name, locks=[name])
        assert missing(root) == ["UT-001", "UT-133", "UT-1337"]
