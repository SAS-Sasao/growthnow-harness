"""一覧への載せ忘れを見るテストに、印 listing が付いているかを見る。

push の前の検査（harness-dev の check-before-push.sh）は、印 `@pytest.mark.listing` の付いたテストだけを回す。印を付け忘れた
テストの載せ忘れは CI まで分からず、push の前の検査は「載せ忘れは無い」と出す。そこで、名前が「全部・どれも・登録・表にある」
などを言い、リポジトリの実物（目録・担当の定義・雛形・道具）を読むテストを「一覧の検査らしい」と拾い、印か除いた理由を求める。
拾い方は名前の語に頼るので、そうした語を使わない名前の一覧の検査は拾えない（下の LISTS のように名指しする）。
"""
import ast
import functools
import pathlib
import re

import pytest

pytestmark = pytest.mark.listing   # この見張りも push の前に回す

ROOT = pathlib.Path(__file__).resolve().parents[2]
DIRS = ("payload/tests/tools", "tests/harness")
NAME = re.compile(r"全部|全成果物|全章|どれも|すべて|全ての|漏れ|載せ|登録|台帳に|表にある|表が受け持|持たない理由|区分に入る|原本の.*順|missing|every|_in_the_")
SOURCE = re.compile(r"\bCATALOG\b|\bROOT\b|\bREPO\b|\.ROOT\b|__file__|load_phases\(\)|id_shapes\.")
# 名指しで印を求める一覧（始めの 5 つと、名前の語で拾えないもの）
LISTS = {
    "見出しの表": ("payload/tests/tools/test_render_labels.py", "test_原本の形の全部の項目名に日本語の見出しがある"),
    "成果物の置き場所の表": ("payload/tests/tools/test_deliverable_paths.py", "test_表は目録の全部の文書を持ち_目録に無い_ID_は無い"),
    "ID の形": ("payload/tests/tools/test_id_shapes.py", "test_ID_の形は_id_shapes_だけに書く"),
    "成果物定義書の要点の欄": ("payload/tests/tools/test_deliverable_spec.py", "test_一覧の要点は全成果物にあり_どの列も1行に収まる"),
    "方法の ID": ("payload/tests/tools/test_id_shapes_methods.py", "test_方法の_ID_の一部をほかの形が読まない"),
    "撮影の起動条件": ("payload/tests/tools/test_visual_check_triggers.py", "test_全部を撮る条件は_どれも_workflow_が起動する"),
    "撮影が読み込む道具": ("payload/tests/tools/test_visual_check_triggers.py", "test_見る道具が読み込む道具は_全部を撮る条件にある"),
    "担当のモデルの表": ("tests/harness/test_agent_models.py", "test_no_agent_is_missing_from_table"),
    "手順書の頁の表": ("tests/harness/test_build_docs.py", "test_every_md_is_in_the_page_table"),
    "方法の頁": ("tests/harness/test_methods_pages.py", "test_方法の台帳と出典の一覧の頁は台帳から作ったものと同じ"),
    "成果物の関連の図の線": ("payload/tests/tools/test_doc_map_fit.py", "test_同梱の目録のどの箱にも線があるか_下の帯にある"),
    "この見張り": ("tests/harness/test_listing_marks.py", "test_一覧の検査らしいテストには_印か_除いた理由がある"),
    "YAML を直に読む所": ("tests/harness/test_source_yaml_entry.py", "test_PyYAML_を直に読み込むのは_入口と_理由を書いた所だけ"),
}
# 拾うが印を付けないもの: (ファイル, テスト): 理由
EXCLUDE = {
    ("payload/tests/tools/test_build_pages.py", "test_仕様のidが全部試験にある"): "試験の仕様書の項目と試験の名前の対応で、成果物や番号の一覧ではない",
    ("payload/tests/tools/test_ci_scope.py", "test_同期の_PR_と道具の側を変えたときは全部を回す"): "CI の範囲の判定の動き",
    ("payload/tests/tools/test_ci_scope.py", "test_重いテストの一覧のファイルは全部ある"): "一覧に書いた名前が実在するかの確かめで、載せ忘れではない",
    ("payload/tests/tools/test_ci_shard.py", "test_道具のテストのファイルは全部_ちょうど_1_つの組に入る"): "組は道具が自動で分ける",
    ("payload/tests/tools/test_ci_shard.py", "test_目安の表のファイルは全部ある"): "一覧に書いた名前が実在するかの確かめで、載せ忘れではない",
    ("payload/tests/tools/test_ci_shard.py", "test_全部を回すときは決まった数の組に分け_ふだんの_PR_は絞って_量に合う組に分ける"): "組分けの動き",
    ("payload/tests/tools/test_internal_pages.py", "test_公開に出す版の案件概要は_公開に載らない社内向けの文書の行と社内の頁の案内を載せず_社内の版は全部載せる"): "出力の動き",
    ("payload/tests/tools/test_internal_pages.py", "test_N7_は_spec_check_のエラーで_検査の重さの表と方法の台帳にある"): "決まった 1 つの番号の検査の動き",
    ("payload/tests/tools/test_kickoff.py", "test_KO_UT_54_検査を呼ぶworkflowの段は全部GH_TOKENを渡す"): "workflow の書き方の決まりで、一覧ではない",
    ("payload/tests/tools/test_lead_hooks.py", "test_hooks_の登録"): "決まった 1 件の hook の登録",
    ("payload/tests/tools/test_level_cover.py", "test_段のタグを_pytest_の目印に登録する"): "決まった 3 語の目印",
    ("payload/tests/tools/test_onboarding.py", "test_この頁に出る文書の中の_ID_は_種類が全部_ID_の読み方の表にある"):
        "表は id_shapes の種類の名前から作るので載せ忘れが起きない。名前の抜けは test_id_shapes.py の印の付いたテストが見る",
    ("payload/tests/tools/test_stack_guards.py", "test_確定は定義の契約の試験と走り方を取り_部品とUTを載せる"): "確定の一覧の中身の試験で、汎用版の一覧への載せ忘れではない",
    ("payload/tests/tools/test_ops_catalog.py", "test_フォルダ構成の説明は_テスト結果報告書を各段のフォルダに載せ_テストの直下の行を作らない"): "出力の動き",
    ("payload/tests/tools/test_pj_dev.py", "test_開発計画に出る役割の名前は体制の表にあるものだけ"): "成果物を作って出力を見る",
    ("payload/tests/tools/test_review_sheet.py", "test_規模と_規模で割った値を_台帳にも集計にも取込の案にも出さない"): "出力の動き",
    ("payload/tests/tools/test_wbs_phases.py", "test_W12_は確かめの段の表にある"): "決まった 1 つの番号",
    ("payload/tests/tools/test_agent_models.py", "test_every_agent_uses_alias"): "担当の定義の書き方の決まりで、一覧ではない",
    ("tests/harness/test_dev_skills.py", "test_一覧の検査は_本物の載せ忘れで止まり_載せ忘れが無ければ通る"): "この検査そのものを写しで回す（印を付けると入れ子になる）",
    ("tests/harness/test_new_and_sync.py", "test_作り直しで消した古い生成物は_全部の名前を_PR_の本文に出す"): "同期の出力の動き",
    ("tests/harness/test_new_and_sync.py", "test_作り直しで残った人のファイルは_全部の名前を_PR_の本文に出す"): "同期の出力の動き",
    ("tests/harness/test_project_ci.py", "test_案件の_CI_が全部を回す同期の枝の名前は_sync_projects_の切る枝と同じ"): "2 か所の名前が同じかの確かめで、一覧ではない",
    ("tests/harness/test_release.py", "test_いまある断片は全部決まりに合う"): "置いた物の形の確かめで、載せ忘れではない",
}


def read_tests(source: str) -> dict[str, tuple[bool, str]]:
    """テストの関数名 → (印 listing が付いているか, 本文)。注やメモに書いた印は数えない（書き方を構文で読む）。"""
    tree, lines = ast.parse(source), source.splitlines()

    def is_listing(node) -> bool:
        return any(isinstance(n, ast.Attribute) and n.attr == "listing" and ast.unparse(n) == "pytest.mark.listing"
                   for n in ast.walk(node))

    whole = any(isinstance(n, ast.Assign) and any(getattr(t, "id", "") == "pytestmark" for t in n.targets) and is_listing(n.value)
                for n in tree.body)
    return {n.name: (whole or any(is_listing(d) for d in n.decorator_list), "\n".join(lines[n.lineno - 1:n.end_lineno]))
            for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")}


def suspects(source: str) -> dict[str, bool]:
    """一覧の検査らしいテストの名前 → 印が付いているか。"""
    return {name: marked for name, (marked, body) in read_tests(source).items() if NAME.search(name) and SOURCE.search(body)}


@functools.cache
def all_suspects() -> dict[tuple[str, str], bool]:
    return {(f.relative_to(ROOT).as_posix(), name): marked
            for d in DIRS for f in sorted((ROOT / d).glob("test_*.py")) for name, marked in suspects(f.read_text(encoding="utf-8")).items()}


def test_一覧の検査らしいテストには_印か_除いた理由がある():
    found = all_suspects()
    assert len(found) > 20, "テストを読めていない"
    missing = sorted(f"{f}::{t}" for (f, t), marked in found.items() if not marked and (f, t) not in EXCLUDE)
    assert not missing, ("一覧の検査なら @pytest.mark.listing を付ける（push の前の検査が回す）。違うなら tests/harness/test_listing_marks.py の"
                         f" EXCLUDE に理由を書く: {missing}")


def test_除いた理由の表に_古い行が無い():
    found = all_suspects()
    stale = sorted(f"{f}::{t}" for f, t in EXCLUDE if found.get((f, t)) is not False)
    assert not stale, f"テストが無くなったか、拾わなくなったか、印が付いた。EXCLUDE から消す: {stale}"


@pytest.mark.parametrize("what", LISTS)
def test_名指しの一覧のテストに印が付いている(what):
    rel, name = LISTS[what]
    assert read_tests((ROOT / rel).read_text(encoding="utf-8"))[name][0], f"{what}: {rel}::{name} に @pytest.mark.listing を付ける"


BODY = "def test_表は全部ある():\n    assert ROOT\n"


@pytest.mark.parametrize("head,marked", [
    ("pytestmark = pytest.mark.listing\n", True),
    ("pytestmark = [pytest.mark.other, pytest.mark.listing]\n", True),
    ("@pytest.mark.listing\n", True),
    ("pytestmark = []  # pytest.mark.listing\n", False),
    ('NOTE = "pytest.mark.listing"\n', False),
    ("", False),
])
def test_印は注や文字でなく_書き方で数える(head, marked):
    assert suspects(head + BODY) == {"test_表は全部ある": marked}


def test_名前が一覧を言わないか_実物を読まないテストは拾わない():
    assert suspects("def test_足し算():\n    assert ROOT\n") == {}
    assert suspects("def test_表は全部ある():\n    assert 1\n") == {}
