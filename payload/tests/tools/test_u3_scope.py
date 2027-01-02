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
        test_lock.lock(root, name, test_lock.unlisted(root))           # 置いた試験は全部この一覧の物と名指しする（フォルダの名前が機能でないため）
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
    test_lock.lock(root, "sales/billing", test_lock.unlisted(root))                              # 周が進んで、全部の feature が確定した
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


# ---- 受け持ちは、作るモジュール（UT の target）の機能まで見て決める
# 移行の投入は受注の機能（FN-001）のデータを入れるが、作るのは移行の feature（FN-044）
MIGRATION = {
    "specs/features/sales/migration.feature": "# language: ja\n機能: 移行\n\n  @FN-044\n  シナリオ: m\n",
    "docs/02-design/05-modules/modules.yaml": """
        items:
          - {id: MD-01, name: order_app, layer: application, fn: [FN-001]}
          - {id: MD-02, name: billing_app, layer: application, fn: [FN-002]}
          - {id: MD-23, name: migration_app, layer: application, fn: [FN-044]}
          - {id: MD-30, name: common, layer: domain}
    """,
}


def owned(tmp_path, units, name, more=None, frozen=None):
    """units の UT だけの案件で、name の feature が凍結して確定したときに抜けと言う UT。"""
    files = MIGRATION | {"specs/unit/sales/FN-001.yaml": "items:\n" + "".join(f"  - {u}\n" for u in units),
                         "specs/unit/sales/FN-002.yaml": "items: []\n",
                         "tests/unit/internal/test_x.py": "def test_x():\n    pass\n", "tests/steps/test_s.py": "x = 1\n"} | (more or {})
    root = project(tmp_path / name.replace("/", "-"), tests=files, frozen=frozen or name, locks=[name])
    return missing(root), root


LOAD = "{id: UT-701, target: {module: MD-23, function: Import.load}, fn: [FN-001, FN-044], expected: a}"
TIE = {"specs/features/sales/billing.feature": "# language: ja\n機能: 請求\n\n  @FN-001\n  シナリオ: c\n\n  @FN-001 @FN-002\n  シナリオ: d\n"}


def test_ほかの_feature_のモジュールの_UT_は_作る側の_feature_に求める(tmp_path):
    assert owned(tmp_path, [LOAD], "sales/order")[0] == []
    assert owned(tmp_path, [LOAD], "sales/migration")[0] == ["UT-701"]


def test_先頭の機能がほかの_feature_でも_作るモジュールの_feature_の抜けは求める(tmp_path):
    ut = "{id: UT-096, target: {module: MD-01, function: Order.add_price}, fn: [FN-002, FN-001], expected: a}"
    assert owned(tmp_path, [ut], "sales/order")[0] == ["UT-096"]
    assert owned(tmp_path, [ut], "sales/billing")[0] == []


def test_作るモジュールの機能にタグを付けた_feature_が無ければ_先頭の機能で求める(tmp_path):
    gone = {"specs/features/sales/migration.feature": "# language: ja\n機能: 移行\n\n  @FN-002\n  シナリオ: m\n"}
    assert owned(tmp_path, [LOAD], "sales/order", gone)[0] == ["UT-701"]


def test_モジュールから決められない_UT_は_先頭の機能で求める(tmp_path):
    units = ["{id: UT-001, target: {module: MD-30, function: f}, fn: [FN-001, FN-044], expected: a}",   # 機能を書いていない共通の部品
             "{id: UT-002, target: {module: MD-02, function: f}, fn: [FN-001], expected: a}",           # モジュールの機能が fn に無い
             "{id: UT-003, target: {module: MD-99, function: f}, fn: [FN-001, FN-044], expected: a}",   # 無いモジュール
             "{id: UT-004, target: f, fn: [FN-001, FN-044], expected: a}",
             "{id: UT-005, fn: [FN-001, FN-044], expected: a}"]
    assert owned(tmp_path, units, "sales/order")[0] == ["UT-001", "UT-002", "UT-003", "UT-004", "UT-005"]


def test_同じ回数のときは_作るモジュールの機能を一番多く付けた_feature_に絞る(tmp_path):
    ut = "{id: UT-216, target: {module: MD-02, function: Bill.apply}, fn: [FN-001], expected: a}"
    assert owned(tmp_path, [ut], "sales/order", TIE)[0] == []
    assert owned(tmp_path, [ut], "sales/billing", TIE)[0] == ["UT-216"]


def test_同じ回数でモジュールからも絞れないときは_どちらの_feature_でも求める(tmp_path):
    units = ["{id: UT-001, fn: [FN-001], expected: a}",
             "{id: UT-002, target: {module: MD-23, function: f}, fn: [FN-001], expected: a}"]   # 同数の中に無い feature のモジュール
    for name in ("sales/order", "sales/billing"):
        assert owned(tmp_path, units, name, TIE)[0] == ["UT-001", "UT-002"]


def test_feature_が_1_つだけの案件では_全部の_UT_を求める(tmp_path):
    units = [LOAD, "{id: UT-005, expected: a}"]
    _, root = owned(tmp_path, units, "sales/order")
    for name in ("billing", "migration"):
        (root / f"specs/features/sales/{name}.feature").unlink()
    assert missing(root) == ["UT-005", "UT-701"]


def test_all_の凍結の版でも_確定した_feature_の受け持ちだけを求める(tmp_path):
    assert owned(tmp_path, [LOAD], "sales/order", frozen="all")[0] == []
    assert owned(tmp_path, [LOAD], "sales/migration", frozen="all")[0] == ["UT-701"]


def test_抜けの文に_受け持ちの_feature_と理由を出す(tmp_path):
    _, root = owned(tmp_path, [LOAD], "sales/migration")
    [msg] = u3(root)
    assert "sales/migration の受け持ち" in msg and "MD-23" in msg and "FN-044" in msg
    _, root = owned(tmp_path, ["{id: UT-001, fn: [FN-001], expected: a}"], "sales/order", TIE)
    [msg] = u3(root)
    assert "sales/billing・sales/order の受け持ち" in msg and "同じ数" in msg


def test_情報の行の先頭に_feature_ごとの_UT_の数と抜けの数を出す(tmp_path):
    root = project(tmp_path, frozen="all", locks=["sales"])
    [msg] = u3(root, "info")
    assert msg.startswith("単体テストの抜け 3 件（sales/billing: UT 1 件・抜け 1 件 / sales/order: UT 3 件・抜け 1 件 / 受け持ちなし: UT 1 件・抜け 1 件）")


def test_どの_feature_の受け持ちにもならない_UT_は_求めていないことを情報の行に出す(tmp_path):
    [msg] = u3(project(tmp_path, frozen="sales/order", locks=["sales/order"]), "info")
    assert msg.startswith("単体テストの抜け 1 件（sales/order: UT 3 件・抜け 1 件）")
    assert "受け持ちなしの 1 件（UT-003）" in msg


# ---- 決め方の条件を 1 つずつ壊すと落ちる試験（受け持ちの理由の文も含む）
BOTH = {"docs/02-design/05-modules/modules.yaml": "items:\n  - {id: MD-01, fn: [FN-001, FN-002, FN-003]}\n"}


def test_先頭の機能も作るモジュールの機能なら_後ろに移さず先頭で決める(tmp_path):
    ut = "{id: UT-010, target: {module: MD-01, function: f}, fn: [FN-001, FN-002], expected: a}"
    assert owned(tmp_path, [ut], "sales/order", BOTH)[0] == ["UT-010"]
    assert owned(tmp_path, [ut], "sales/billing", BOTH)[0] == []


def test_後ろに作るモジュールの機能が_2_つあれば_先に書いた方だけで決める(tmp_path):
    ut = "{id: UT-011, target: {module: MD-01, function: f}, fn: [FN-044, FN-001, FN-002], expected: a}"
    assert owned(tmp_path, [ut], "sales/order", BOTH)[0] == ["UT-011"]
    assert owned(tmp_path, [ut], "sales/billing", BOTH)[0] == []


def test_同じ回数のときは_モジュールの機能の_タグの回数の合計で比べる(tmp_path):
    def feature(name, *tags):
        return f"# language: ja\n機能: {name}\n" + "".join(f"\n  @{t}\n  シナリオ: s{i}\n" for i, t in enumerate(tags))
    more = BOTH | {"specs/features/sales/order.feature": feature("受注", "FN-001", "FN-001", "FN-002", "FN-002"),
                   "specs/features/sales/billing.feature": feature("請求", "FN-001", "FN-001", "FN-003")}
    ut = "{id: UT-012, target: {module: MD-01, function: f}, fn: [FN-001], expected: a}"
    assert owned(tmp_path, [ut], "sales/order", more)[0] == ["UT-012"]
    assert owned(tmp_path, [ut], "sales/billing", more)[0] == []


def test_モジュールの機能でも同じ数なら_絞れないと理由に書く(tmp_path):
    ut = "{id: UT-013, target: {module: MD-01, function: f}, fn: [FN-001], expected: a}"
    _, root = owned(tmp_path, [ut], "sales/order", TIE)
    [msg] = u3(root)
    assert "sales/billing・sales/order の受け持ち" in msg and "1 つに絞れない" in msg


def test_同じ番号の_UT_が_2_行あれば_どちらの行の_feature_でも求める(tmp_path):
    units = ["{id: UT-014, target: {module: MD-01, function: f}, fn: [FN-001], expected: a}",
             "{id: UT-014, target: {module: MD-02, function: g}, fn: [FN-002], expected: b}"]
    for name in ("sales/order", "sales/billing"):
        assert owned(tmp_path, units, name)[0] == ["UT-014"]


def test_同じファイルの中の番号の重なりは誤り(tmp_path):
    def y2(root):
        rep = spec_check.Report()
        spec_check.Repo(root, rep)
        return [(i["level"], i["where"], i["msg"]) for i in rep.items if i["code"] == "Y2"]
    row = "{id: UT-014, fn: [FN-001], expected: a}"
    _, root = owned(tmp_path, [row, row, row], "sales/order")
    [(level, where, msg)] = y2(root)                                    # 3 行あっても、番号ごとに 1 件
    assert level == "error" and where == "specs/unit/sales/FN-001.yaml" and "UT-014" in msg and "同じファイル" in msg
    _, root = owned(tmp_path, [row], "sales/billing")
    assert y2(root) == []
