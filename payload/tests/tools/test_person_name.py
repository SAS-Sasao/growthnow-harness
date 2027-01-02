"""承認した人・答えた人の欄に書けない名前の表（tools/person_name.py）の試験。表は 1 つで、使う所の全部が同じ表を読む。"""
import ast
import pathlib

import pytest

import person_name

ROOT = pathlib.Path(__file__).resolve().parents[2]
EMPTY = ["", "  ", "-", "?", "？", "・・・", "…", "1", "123", None, ["佐藤 花子"], True]
SAMPLE = ["（あなたの名前か、GitHub のアカウント名）", "(your name)", "<名前>", "{承認者}", "「名前」", "名前", "氏名", "承認した人の名前", "あなたの名前", "アカウント名", "xxx", "テスト", "example", "sample"]
OPEN = ["未定", "TBD", "todo", "未記入", "未確認", "なし", "無し", "N/A", "none", "null", "承認済み", "承認済", "承認", "OK", "ok", "はい", "自動", "自動承認", "auto", "system", "だれか", "自分"]
AI = ["Claude", "Claude Opus 5.6", "claude-opus", "AI", "ＡＩ", "生成AI", "AI 担当", "Opus", "Sonnet 5", "Haiku", "Fable", "Anthropic", "OpenAI", "ChatGPT", "GPT-5", "Codex", "Gemini", "Copilot", "Cursor", "Devin",
      "github-actions", "github-actions[bot]", "GitHub Actions", "dependabot", "renovate", "my-bot", "エージェント", "人工知能", "案件リード", "案件リード（無人）", "リード", "lead", "loop-main", "統括", "オーケストレーター",
      "担当", "assistant", "test-writer", "implementer"]
ROLE = ["PM", "ＰＬ", "PMO", "業務の担当", "実装担当", "担当者", "承認者", "実装者", "発注者", "受注者", "決裁者", "責任者", "管理者", "発注元の承認者", "レビュアー", "レビューアー", "レビュー担当", "リーダー", "プロジェクトマネージャー",
        "プロジェクトマネジャー", "マネージャ", "エンジニア", "オーナー", "プロダクトオーナー", "発注元", "開発側", "お客様", "顧客", "客先", "部長", "業務の部長", "人", "本人", "人間", "human", "user", "owner", "admin", "reviewer", "承認した人", "チーム", "開発チーム", "team"]
PEOPLE = ["佐藤 花子", "山田太郎", "SAS-Sasao", "John Smith", "相田 愛", "Aiko", "Mai", "林", "服部 浩", "阿部", "小室 圭一", "PM 佐藤", "佐藤部長", "佐藤 花子（PM）", "武者 実", "Claudia Rossi", "Abbott", "Leader-Yamada", "octo-cat1"]


@pytest.mark.parametrize("name", [*EMPTY, *SAMPLE, *OPEN, *AI, *ROLE], ids=str)
def test_人の名前でない物は受けない(name):
    assert person_name.problem(name, ROOT)


@pytest.mark.parametrize("name", PEOPLE)
def test_人の名前とアカウントの名前は受ける(name):
    assert person_name.problem(name, ROOT) == ""


@pytest.mark.parametrize("name", ROLE)
def test_役割でよい欄は_役割の名前を受ける(name):
    assert person_name.problem(name, ROOT, roles=True) == ""


@pytest.mark.parametrize("name", [*EMPTY, *SAMPLE, *OPEN, *AI], ids=str)
def test_役割でよい欄でも_見本と未定と道具の名前は受けない(name):
    assert person_name.problem(name, ROOT, roles=True)


def test_前に残した理由の承認した人は_今までどおり通る():
    for name in ("オーナー", "開発側の責任者", "業務の担当", "設計の担当", "発注元の責任者"):
        assert person_name.problem(name, ROOT, roles=True) == "", name


def test_残す理由の検査は_同じ表で承認した人を見る(tmp_path):
    import datetime

    import check_levels
    row = "  - {{code: D2, where: a.yaml, reason: 直さない理由, approved_by: {}, until: 2099-12-31}}\n"
    p = tmp_path / check_levels.WAIVERS
    p.parent.mkdir(parents=True)
    for name, ok in (("業務の担当", True), ("佐藤 花子", True), ("Claude", False), ("承認した人の名前", False), ("未定", False), ("github-actions", False)):
        p.write_text("waivers:\n" + row.format(name), encoding="utf-8")
        good, bad = check_levels.load_waivers(tmp_path, check_levels.load_table(ROOT), datetime.date(2027, 1, 3))
        assert (len(good), len(bad)) == ((1, 0) if ok else (0, 1)), name
        assert ok or bad[0][0] == "C3" and "approved_by" in bad[0][1]


def test_照らしを外す承認も_同じ表で見る():
    import tech_fit
    for name, ok in (("佐藤 花子", True), ("開発側の責任者", True), ("Claude", False), ("（承認した人の名前）", False), ("未定", False)):
        rep = tech_fit.Report(None)
        tech_fit._marks(rep, [{"fit_required": False, "fit_off": {"reason": "試しに作るだけのため", "approved_by": name}}])
        assert bool(rep.notices) is ok and bool(rep.problems) is not ok, name
        assert ok or "approved_by" in rep.problems[0]


def test_名前の表は_1_か所だけに置く():
    """同じ役の表を別の道具に作ると、片方だけが直る。表を使う道具は person_name を読む。"""
    for tool in ("lock_release.py", "check_levels.py", "tech_fit.py", "build_scope.py"):
        tree = ast.parse((ROOT / "tools" / tool).read_text(encoding="utf-8"))
        assert any(isinstance(n, ast.Import) and any(a.name == "person_name" for a in n.names) or isinstance(n, ast.ImportFrom) and n.module == "person_name" for n in ast.walk(tree)), tool
        assert not any(isinstance(n, ast.Name) and n.id in ("NOT_PERSON", "AI_NAME", "ROLE") and isinstance(n.ctx, ast.Store) for n in ast.walk(tree)), tool
