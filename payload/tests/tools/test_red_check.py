"""red_check が、赤になった理由を「未実装」「テストの誤り」「通る」に分けること。

小さな案件（src・tests・specs）を一時の場所に作り、pytest を本当に走らせて確かめる。
"""
import json
import pathlib
import subprocess
import sys
import textwrap

import pytest

TOOL = pathlib.Path(__file__).resolve().parents[2] / "tools" / "red_check.py"

PYPROJECT = """
    [tool.pytest.ini_options]
    testpaths = ["tests"]
    pythonpath = ["src"]
    bdd_features_base_dir = "specs/features"
"""
DESIGN = {
    "docs/02-design/05-modules/modules.yaml": """
        items:
          - {id: MD-01, name: credit, layer: domain, classes: [{name: CreditLimit}]}
          - {id: MD-02, name: order, layer: domain}
    """,
    "specs/unit/main/credit.yaml": """
        items:
          - {id: UT-001, target: {module: MD-01, function: check_credit}, expected: 確定}
          - {id: UT-002, target: {module: MD-02, function: register_order}, expected: 保留}
    """,
}


def make(root: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    for rel, body in {"pyproject.toml": PYPROJECT, **DESIGN, **files}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    return root


def run(root: pathlib.Path, *args: str) -> tuple[int, dict]:
    p = subprocess.run([sys.executable, str(TOOL), "--root", str(root), "--json", *args], capture_output=True, text=True)
    assert p.stdout.strip().startswith("{"), p.stdout + p.stderr
    return p.returncode, json.loads(p.stdout)


def kinds(res: dict) -> dict[str, str]:
    """{テスト（ファイル::名前。収集のエラーはファイル）: 分け}。"""
    return {r["test"]: r["kind"] for r in res["rows"]}


def reason(res: dict, test: str) -> str:
    return next(r["reason"] for r in res["rows"] if r["test"] == test)


# ---------------------------------------------------------------- E1: ファイルの頭の import
def test_E1_ファイルの頭の_import_は_ファイルごとに誤りで_ほかのテストは走る(tmp_path):
    root = make(tmp_path, {
        "tests/unit/test_top.py": """
            from app.credit import check_credit

            def test_UT_001_確定():
                assert check_credit(1, 1) == "確定"
        """,
        "tests/steps/test_top_steps.py": """
            from app.order import register_order

            def test_x():
                register_order()
        """,
        "tests/unit/test_inside.py": """
            def test_UT_002_保留():
                from app.order import register_order
                assert register_order() == "保留"
        """,
    })
    code, res = run(root)
    k = kinds(res)
    assert code == 1
    assert k["tests/unit/test_top.py"] == k["tests/steps/test_top_steps.py"] == "テストの誤り"
    assert k["tests/unit/test_inside.py::test_UT_002_保留"] == "未実装"
    assert "関数の中で import" in reason(res, "tests/unit/test_top.py")


# ---------------------------------------------------------------- E3・E4 と、そのほかの形
FILES = {
    "src/app/__init__.py": "",
    "src/app/order.py": """
        def register_order():
            raise NotImplementedError

        def wrong_value():
            return "確定"

        def boom():
            raise KeyError("x")
    """,
    "tests/unit/test_red.py": """
        import pytest

        def test_UT_001_無いモジュール():
            from app.credit import check_credit
            assert check_credit(1, 1) == "確定"

        def test_UT_001_無い関数():
            from app.order import check_credit
            check_credit()

        def test_UT_001_無い属性():
            from app import order
            order.check_credit()

        def test_UT_002_骨組み():
            from app.order import register_order
            register_order()

        def test_UT_002_値が違う():
            from app.order import wrong_value
            assert wrong_value() == "保留"

        def test_UT_002_例外が上がらない():
            from app.order import wrong_value
            with pytest.raises(ValueError):
                wrong_value()

        def test_UT_002_対象のコードが例外():
            from app.order import boom
            boom()
    """,
    "tests/unit/test_wrong.py": """
        import pytest

        def test_名前の打ち間違い_NameError():
            from app.order import wrong_value
            assert wrong_valeu() == "保留"

        def test_名前の打ち間違い_import():
            from app.credit import chekc_credit
            chekc_credit()

        def test_依存の入れ忘れ():
            import no_such_library_xyz

        def test_fixture_が無い(no_such_fixture):
            pass

        def test_中身の無い_assert():
            assert False

        def test_テストの側の例外():
            {}["x"]

        def test_中身を書いていない():
            raise NotImplementedError

        @pytest.mark.skip(reason="後で")
        def test_飛ばす():
            pass

        @pytest.fixture
        def broken():
            raise TypeError("壊れた fixture")

        def test_fixture_が壊れている(broken):
            pass
    """,
    "tests/unit/test_syntax.py": "def test_x(:\n",
    "tests/unit/test_green.py": """
        def test_UT_001_何も確かめない():
            pass

        def test_UT_001_通る():
            from app.order import wrong_value
            assert wrong_value() == "確定"
    """,
    "tests/unit/internal/test_inner.py": """
        def test_inner():
            pass
    """,
    "specs/features/order.feature": """
        # language: ja
        機能: 受注
          シナリオ: 無いモジュール
            もし 与信を確かめる
          シナリオ: 手順の定義が無い
            もし 定義の無い手順
          シナリオ: 骨組み
            もし 受注を登録する
          シナリオ: 通ってしまう
            もし 何もしない
          シナリオ: 書いていない手順
            もし 中身の無い手順
    """,
    "tests/steps/test_order.py": """
        from pytest_bdd import scenarios, when

        scenarios("order.feature")

        @when("与信を確かめる")
        def check():
            from app.credit import check_credit
            check_credit(1, 1)

        @when("受注を登録する")
        def register():
            from app.order import register_order
            register_order()

        @when("何もしない")
        def nothing():
            pass

        @when("中身の無い手順")
        def stub():
            raise NotImplementedError
    """,
}


@pytest.fixture(scope="module")
def big(tmp_path_factory):
    root = make(tmp_path_factory.mktemp("big"), FILES)
    return root, run(root)


RED = "tests/unit/test_red.py::test_UT_"
WRONG = "tests/unit/test_wrong.py::test_"
STEP = "tests/steps/test_order.py::test_"


@pytest.mark.parametrize("test", [
    RED + "001_無いモジュール", RED + "001_無い関数", RED + "001_無い属性", RED + "002_骨組み", RED + "002_値が違う",
    RED + "002_例外が上がらない", RED + "002_対象のコードが例外", STEP + "無いモジュール", STEP + "骨組み",
])
def test_未実装に分ける(big, test):
    _, (_, res) = big
    assert kinds(res)[test] == "未実装", reason(res, test)


@pytest.mark.parametrize("test, why", [
    (WRONG + "名前の打ち間違い_NameError", "NameError"),
    (WRONG + "名前の打ち間違い_import", "打ち間違い"),
    (WRONG + "依存の入れ忘れ", "照らせない"),
    (WRONG + "fixture_が無い", "fixture が無い: no_such_fixture"),
    (WRONG + "中身の無い_assert", "中身の無い"),
    (WRONG + "テストの側の例外", "KeyError"),
    (WRONG + "中身を書いていない", "NotImplementedError"),
    (WRONG + "飛ばす", "skip"),
    (WRONG + "fixture_が壊れている", "準備（setup）で TypeError"),
    ("tests/unit/test_syntax.py", "SyntaxError"),
    (STEP + "手順の定義が無い", "ステップ定義"),
    (STEP + "書いていない手順", "NotImplementedError"),
])
def test_テストの誤りに分ける(big, test, why):
    _, (_, res) = big
    assert kinds(res)[test] == "テストの誤り"
    assert why in reason(res, test)


def test_通ってしまうものは_通る_に分け_internal_は対象にしない(big):
    _, (code, res) = big
    k = kinds(res)
    assert code == 1 and res["ok"] is False
    for t in ("tests/unit/test_green.py::test_UT_001_何も確かめない", "tests/unit/test_green.py::test_UT_001_通る",
              STEP + "通ってしまう"):
        assert k[t] == "通る"
    assert not [t for t in k if "internal" in t]
    assert res["counts"] == {"未実装": 9, "テストの誤り": 12, "未確認": 0, "通る": 3, "許した": 0}


def test_表にも出る(big):
    root, _ = big
    p = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True)
    assert p.returncode == 1
    assert "| 分け | テスト | 理由 |" in p.stdout
    assert "未実装 9・テストの誤り 12・未確認 0・通る 3" in p.stdout


# ---------------------------------------------------------------- 最初の失敗より後ろの誤り
def test_先の手順が未実装で落ちても_後ろの手順の定義の抜けは_テストの誤り(tmp_path):
    root = make(tmp_path, {
        "specs/features/a.feature": """
            # language: ja
            機能: 受注
              背景:
                前提 商品がある
              シナリオ: 後ろが抜けている
                もし 与信を確かめる
                ならば 定義の無い手順
              シナリオアウトライン: 例の値の手順
                もし 与信を確かめる
                ならば 結果は<結果>
                例:
                  | 結果 |
                  | 確定 |
                  | 保留 |
              シナリオ: そろっている
                もし 与信を確かめる
                ならば 結果は確定
        """,
        "tests/steps/test_a.py": """
            from pytest_bdd import given, scenarios, then, when

            scenarios("a.feature")

            @given("商品がある")
            def goods():
                pass

            @when("与信を確かめる")
            def check():
                from app.credit import check_credit
                check_credit(1, 1)

            @then("結果は確定")
            def ok():
                pass
        """,
    })
    code, res = run(root)
    k = kinds(res)
    assert code == 1
    assert k["tests/steps/test_a.py::test_後ろが抜けている"] == "テストの誤り"
    assert "定義の無い手順" in reason(res, "tests/steps/test_a.py::test_後ろが抜けている")
    assert k["tests/steps/test_a.py::test_そろっている"] == "未実装"
    outline = {t: v for t, v in k.items() if "例の値の手順" in t}
    assert sorted(outline.values()) == ["テストの誤り", "未実装"]     # 「結果は保留」の定義だけが無い
    code, res = run(root, "-k", "そろっている")
    assert code == 0 and len(res["rows"]) == 1


def test_引数が合わない_TypeError_は_誤りのまま_確かめ方を示す(tmp_path):
    root = make(tmp_path, {
        "src/app/__init__.py": "",
        "src/app/order.py": """
            def register_order(a):
                return a
        """,
        "tests/unit/test_a.py": """
            def test_UT_002_引数が増えた():
                from app.order import register_order
                register_order(1, customer=2)
        """,
    })
    code, res = run(root)
    t = "tests/unit/test_a.py::test_UT_002_引数が増えた"
    assert code == 1 and kinds(res)[t] == "テストの誤り"
    assert "inspect.signature" in reason(res, t)


# ---------------------------------------------------------------- 設計の名前に合わないものは、未実装に入れない
APP = {"src/app/__init__.py": "", "src/app/order.py": """
    def register_order(a, b):
        raise NotImplementedError
"""}
UNSURE = [
    pytest.param(APP, "from app import order\n    order.order_register(1, 2)", "order_register", id="語順の入れ替えを属性で"),
    pytest.param(APP, "from app.order import order_register", "order_register", id="設計に無い関数名を_from_import"),
    pytest.param(APP, "from app.kredit_rules import check_credit", "kredit_rules", id="設計に無いモジュール名"),
    pytest.param({**APP, "src/app/credit.py": "class CreditLimit:\n    pass\n"},
                 "from app.credit import CreditLimit\n    CreditLimit().remain_amount()", "remain_amount", id="設計に無いメソッド名"),
    pytest.param({}, "from myapp.credit import check_credit", "myapp", id="src_が空で知らないパッケージ名"),
    pytest.param({}, "from app.credti import check_credit", "credti", id="src_が空でモジュール名の打ち間違い"),
    pytest.param(APP, "from types import SimpleNamespace\n    SimpleNamespace().check_credit(1, 1)", "check_credit",
                 id="テストの側の_SimpleNamespace_に設計の名前"),
    pytest.param(APP, "class FakeRepo:\n        pass\n    FakeRepo().register_order(1, 2)", "register_order",
                 id="テストの中の_Fake_に設計の名前"),
    pytest.param({**APP, "src/app/credit.py": "def check_credit(a, b):\n    return None\n"},
                 "from app.credit import check_credit\n    check_credit(1, 1).register_order", "register_order",
                 id="None_の返り値に設計の名前"),
]


@pytest.mark.parametrize("src, body, name", UNSURE)
def test_設計の名前に合わないものは_未確認_で_終了コードは_0_でない(tmp_path, src, body, name):
    root = make(tmp_path, {**src, "tests/unit/test_a.py": f"def test_UT_001():\n    {body}\n"})
    code, res = run(root)
    t = "tests/unit/test_a.py::test_UT_001"
    assert (code, kinds(res)[t]) == (1, "未確認"), reason(res, t)
    assert name in reason(res, t)


def test_BDD_の文脈の_dict_を設計の名前の属性で読むのは_未確認(tmp_path):
    root = make(tmp_path, {
        **APP,
        "specs/features/a.feature": "# language: ja\n機能: 受注\n  シナリオ: 登録\n    前提 受注がある\n    もし 受注を登録する\n",
        "tests/steps/test_a.py": """
            from pytest_bdd import scenarios, given, when
            scenarios('a.feature')

            @given('受注がある', target_fixture='ctx')
            def ctx():
                return {'order': 1}

            @when('受注を登録する')
            def reg(ctx):
                from app.order import register_order
                register_order(ctx.order, 2)
        """,
    })
    code, res = run(root)
    assert code == 1 and res["counts"]["未確認"] == 1 and res["counts"]["未実装"] == 0, res


@pytest.mark.parametrize("read", ["_Repo().find(a)", "None.register_order(a)"])
def test_src_の中で無い属性を読んだ未確認は_テストでは直せないと言う(tmp_path, read):
    root = make(tmp_path, {
        **APP,
        "src/app/credit.py": f"class _Repo:\n    pass\n\ndef check_credit(a):\n    return {read}\n",
        "tests/unit/test_a.py": "def test_UT_001():\n    from app.credit import check_credit\n    check_credit(1)\n",
    })
    code, res = run(root)
    t = "tests/unit/test_a.py::test_UT_001"
    assert (code, kinds(res)[t]) == (1, "未確認"), res
    assert "テストでは直せない" in reason(res, t)


def test_未確認は_理由を書いた許しで通せて_表にも数える(tmp_path):
    root = make(tmp_path, {**APP, "tests/unit/test_a.py": "def test_UT_001():\n    from app.order import order_register\n"})
    p = subprocess.run([sys.executable, str(TOOL), "--root", str(root)], capture_output=True, text=True)
    assert p.returncode == 1 and "未確認 1" in p.stdout
    allow = root / "allow.yaml"
    allow.write_text("red_allow:\n  - {test: 'tests/unit/test_a.py::test_UT_001', reason: 仕様の外の補助の関数}\n", encoding="utf-8")
    code, res = run(root, "--allow", str(allow))
    assert code == 0 and res["counts"]["許した"] == 1


def test_設計の層_クラス_点つきの_target_と_パッケージ名の指定は_未実装(tmp_path):
    root = make(tmp_path, {
        "pyproject.toml": PYPROJECT + """
    [tool.red_check]
    package = "shop"
""",
        "specs/unit/main/order.yaml": "items:\n  - {id: UT-003, target: {module: MD-02, function: Order.confirm}}\n",
        "tests/unit/test_a.py": """
            def test_UT_003_層の下():
                from shop.domain.order import Order

            def test_UT_003_クラスの名前のファイル():
                from shop.credit.credit_limit import CreditLimit
        """,
    })
    code, res = run(root)
    assert code == 0 and res["counts"]["未実装"] == 2, res


def test_src_のモジュール_クラス_パッケージに_設計の名前が無いのは_未実装(tmp_path):
    root = make(tmp_path, {
        "specs/unit/main/order.yaml": "items:\n  - {id: UT-003, target: {module: MD-02, function: Order.confirm}}\n",
        "src/app/order.py": "class Order:\n    pass\n",      # src/app に __init__.py が無いパッケージ
        "tests/unit/test_a.py": """
            def test_UT_003_点つきの_target_のメソッド():
                from app.order import Order
                Order().confirm()

            def test_UT_001_モジュールの関数():
                from app import order
                order.check_credit(1, 1)

            def test_UT_001_パッケージの関数():
                import app
                app.check_credit(1, 1)
        """,
    })
    code, res = run(root)
    assert code == 0 and res["counts"]["未実装"] == 3, res


def test_src_の中の_NameError_と_assert_False_は_未実装(tmp_path):
    root = make(tmp_path, {
        "src/app/__init__.py": "",
        "src/app/credit.py": """
            def check_credit(a):
                return _calc(a)

            def apply_price():
                assert False
        """,
        "tests/unit/test_a.py": """
            def test_UT_001_NameError():
                from app.credit import check_credit
                check_credit(1)

            def test_UT_001_assert():
                from app.credit import apply_price
                apply_price()
        """,
    })
    code, res = run(root)
    assert code == 0 and res["counts"]["未実装"] == 2, res


def test_conftest_が外したテストは_消さずに_誤りにする(tmp_path):
    root = make(tmp_path, {
        "tests/unit/conftest.py": """
            def pytest_collection_modifyitems(config, items):
                gone = [i for i in items if "UT_002" in i.nodeid]
                config.hook.pytest_deselected(items=gone)
                items[:] = [i for i in items if i not in gone]
        """,
        "tests/unit/test_a.py": """
            def test_UT_001_red():
                from app.credit import check_credit

            def test_UT_002_green():
                pass
        """,
    })
    code, res = run(root)
    t = "tests/unit/test_a.py::test_UT_002_green"
    assert code == 1 and kinds(res)[t] == "テストの誤り"
    assert "外された" in reason(res, t)
    code, res = run(root, "-k", "UT_00")     # -k で絞っても、-k に当たるのに外されたものは残す
    assert code == 1 and kinds(res)[t] == "テストの誤り"
    code, res = run(root, "-k", "UT_001")    # -k に当たらないものは対象の外
    assert code == 0 and t not in kinds(res)


def test_時間切れは_止まっていたテストを出す(tmp_path):
    root = make(tmp_path, {
        "tests/unit/test_a.py": """
            import time

            def test_UT_001_止まる():
                time.sleep(60)
        """,
    })
    p = subprocess.run([sys.executable, str(TOOL), "--root", str(root), "--timeout", "8"], capture_output=True, text=True)
    assert p.returncode == 2
    assert "test_UT_001_止まる" in p.stderr


def test_収集のエラーの理由に_絶対パスを残さない(tmp_path):
    root = make(tmp_path, {
        "tests/steps/test_a.py": "from pytest_bdd import scenarios\nscenarios('nothing.feature')\n",
    })
    code, res = run(root)
    assert code == 1
    assert "nothing.feature" in reason(res, "tests/steps/test_a.py")
    assert str(tmp_path) not in json.dumps(res, ensure_ascii=False)


# ---------------------------------------------------------------- 許す一覧・対象の指定・終了コード
def test_理由を書いた許しだけが_通る_を許し_誤りは許せない(tmp_path):
    root = make(tmp_path, {
        "tests/unit/test_a.py": """
            def test_UT_001_red():
                from app.credit import check_credit

            def test_UT_002_green():
                pass
        """,
    })
    allow = root / "docs/00-project/runs/20260101-0000-build.yaml"
    allow.parent.mkdir(parents=True)
    green = "tests/unit/test_a.py::test_UT_002_green"
    allow.write_text(f"red_allow:\n  - {{test: '{green}', reason: ''}}\n", encoding="utf-8")
    code, res = run(root, "--allow", str(allow))
    assert code == 1 and kinds(res)[green] == "通る"
    allow.write_text(f"issue: 1\nred_allow:\n  - {{test: '{green}', reason: 前の feature で実装済みの振る舞いの確認}}\n"
                     "  - {test: 'tests/unit/test_a.py::test_none', reason: 古い行}\n", encoding="utf-8")
    code, res = run(root, "--allow", str(allow))
    assert code == 0 and res["ok"] is True, res
    assert kinds(res)[green] == "許した" and "前の feature" in reason(res, green)
    assert res["unused_allow"] == ["tests/unit/test_a.py::test_none"]


def test_全部が未実装なら_0_で_parametrize_は許しを名前でまとめられる(tmp_path):
    root = make(tmp_path, {
        "tests/unit/test_a.py": """
            import pytest

            def test_UT_001_red():
                from app.credit import check_credit

            @pytest.mark.parametrize("v", [1, 2])
            def test_UT_002_green(v):
                pass
        """,
    })
    code, res = run(root, "-k", "UT_001")
    assert code == 0 and res["counts"]["未実装"] == 1 and len(res["rows"]) == 1
    allow = root / "allow.yaml"
    allow.write_text("red_allow:\n  - {test: 'tests/unit/test_a.py::test_UT_002_green', reason: 値を問わない}\n", encoding="utf-8")
    code, res = run(root, "tests/unit/test_a.py", "--allow", str(allow))
    assert code == 0 and res["counts"]["許した"] == 2


def test_テストが_1_本も無ければ通さない(tmp_path):
    root = make(tmp_path, {"tests/unit/__init__.py": "", "tests/steps/test_nothing.py": "from pytest_bdd import when\n"})
    code, res = run(root)
    assert code == 1
    assert kinds(res) == {"tests/steps/test_nothing.py": "テストの誤り"}
    code, res = run(make(tmp_path / "empty", {"tests/unit/__init__.py": "", "tests/steps/__init__.py": ""}))
    assert code == 1 and res["rows"] == []


def test_conftest_が読めなければ_誤りにする(tmp_path):
    root = make(tmp_path, {
        "tests/steps/conftest.py": "from app.credit import check_credit\n",
        "tests/steps/test_a.py": "def test_a():\n    pass\n",
    })
    code, res = run(root)
    assert code == 1
    assert [r["kind"] for r in res["rows"]] == ["テストの誤り"]
    assert "conftest" in res["rows"][0]["test"] + res["rows"][0]["reason"]


def test_対象が無いパスは_2(tmp_path):
    root = make(tmp_path, {})
    p = subprocess.run([sys.executable, str(TOOL), "--root", str(root), "tests/unit/test_none.py"], capture_output=True, text=True)
    assert p.returncode == 2 and "test_none.py" in p.stderr


def test_単数と複数や頭の字が違う名前は打ち間違いにしない():
    import red_check
    known = {"order", "check_credit", "get_credit"}
    assert red_check.typo_of({"orders"}, known) is None          # 単数と複数
    assert red_check.typo_of({"set_credit"}, known) is None      # 頭の字が違う
    assert red_check.typo_of({"chekc_credit"}, known) == ("chekc_credit", "check_credit")
