"""道具が客先向けの文書に出す文に、社内の語が入らないことのテスト（オーナー指示 2026-12-24）。

案件の原本を入れずに道具が出す物と、出し元の文を見る。
- 雛形の見本（docs/templates/blank/。全部の文書を道具が作ったもの。道具の出力と合うことは blank_templates --check が見る）の本文と、
  ファイルのプロパティ（作成者など。開けば読める）
- 目録（documents.yaml）とスライドの様式の値（コメントは数えない）
- payload/tools の文字列（docstring とコメントは数えない）。見本に出ない分かれ道の注も、ここで見つかる
案件が原本に書いた文は見ない。
"""
from __future__ import annotations

import ast
import html
import pathlib
import re
import zipfile

import pytest
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAYLOAD = ROOT / "payload"
BLANK = ROOT / "docs/templates/blank"

# 社内の語（客先に見せる文に書かない）。足すときはここだけを直す
INTERNAL_WORDS = re.compile(r"(?<![A-Za-z0-9_])(?:AI|Claude|Skill)(?![A-Za-z0-9_])|汎用版|ハーネス")

# 客先向けの文書を作らない道具（画面・端末・社内向けのファイルに出す文だけ）。理由の無いものは足さない
INTERNAL_TOOLS = {
    "blank_templates.py",   # 雛形を作るときの端末の表示
    "ci_scope.py",          # CI の記録
    "deploy_gate.py",       # デプロイの前の端末の表示
    "doc_import.py",        # 取り込みの置き場所の説明（_ で始まるフォルダ）と端末の表示
    "gh_rest.py",           # GitHub の PR と Issue を REST で扱う端末の道具（案件の文書には出ない）
    "feedback_ledger.py",   # 人の指摘の台帳の検査の端末の表示（案件の文書には出ない。案件から汎用版への要望を扱う）
    "lead_brief.py",        # 開いたときの表示
    "person_name.py",       # 承認した人の欄に書けない名前の表。検査の表示だけに出る（案件の文書には出ない）
    "lock_release.py",      # 確定した試験を外す申し出と承認の照らしの、端末と CI の表示（案件の文書には出ない）
    "methods.py",           # 方法の台帳（汎用版の頁と担当の定義に出す。案件の文書には出ない）
    "publish_keys.py",      # 鍵の確かめの表示
    "usage_report.py",      # 利用量の社内向けの頁
}
ALLOWED_LITERALS = {("diagrams.py", "AI"),   # 図で折らない英字の語の一覧
                    # 規約の検査の端末と CI の記録の表示。本と短い決まりには出さない（本の字は test_coding_std.py の CD-UT-017 が見る）
                    ("coding_std.py", "汎用版の決まりが新しくなった。作り直すと入る（止めない）: "),
                    ("phase_close.py", "PR"),   # 条件の check の値（識別子。台帳の表には出さない）
                    # 0.7 の途中までの生成物に入っている作成者の名前。古い生成物を見分ける比較だけに使い、どこにも書き出さない
                    # （test_keep_human_files.py の「昔の版の作成者の名前は_知らせにも成果物にも出ない」で確かめる）
                    ("made_files.py", "GrowthNow ハーネス")}

# 客先向けの文では「変更の確認依頼」と書く（番号は「変更の確認依頼 No.12」。オーナー決定 2026-12-24）
REQUEST_WORDS = re.compile(r"プル・?リクエスト|(?<![A-Za-z0-9_])PR(?![A-Za-z0-9_])")
REQUEST_MAPPING = "変更の確認依頼（GitHub のプルリクエスト）"   # PJ 計画書の開発環境の節に 1 回だけ書く対応
# 文字列が開発する側だけに届く道具（端末・実行の記録・案件リードの受け箱・PR の本文の材料）
REQUEST_INTERNAL_TOOLS = {"gh_rest.py", "intake.py", "lead_authority.py", "lead_merge.py", "lead_run.py",
                          "loop_check.py",    # 二重の輪の検査（案件の CI の PR の段と端末の表示。客先の文書に出ない）
                          "work_overlap.py"}  # ほかの作業との重なりの知らせ（端末と、案件の CI が PR に出す紙だけ。客先の文書に出ない）


def found(text: str, request_words: bool = True) -> list[str]:
    text = text.replace(REQUEST_MAPPING, "")
    patterns = [INTERNAL_WORDS, *([REQUEST_WORDS] if request_words else [])]
    return [re.sub(r"\s+", " ", text[max(0, m.start() - 30):m.end() + 30]) for p in patterns for m in p.finditer(text)]


def output_text(path: pathlib.Path) -> str:
    """生成した文書の、人が読める文字（本文とプロパティ）。"""
    if path.suffix == ".html":
        s = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>|<!--.*?-->", " ", path.read_text(encoding="utf-8"))
        return html.unescape(re.sub(r"<[^>]+>", " ", s))
    with zipfile.ZipFile(path) as z:
        parts = [z.read(n).decode("utf-8", "ignore") for n in z.namelist()
                 if n.endswith(".xml") and re.match(r"(docProps|xl|ppt/(slides|notesSlides)|word)/", n)
                 and not n.startswith(("xl/theme/", "word/theme/"))]
    return html.unescape(" ".join(re.sub(r"<[^>]+>", "", re.sub(r"</(a:p|si|is|w:p|c)>", " ", p)) for p in parts))


def test_雛形の見本の本文とプロパティに_社内の語が無い():
    files = [p for p in sorted(BLANK.rglob("*")) if p.suffix in (".html", ".xlsx", ".pptx", ".docx")]
    assert len(files) > 50   # 見本が無ければ、下の 0 件は何も確かめていない
    bad = [f"{p.relative_to(BLANK)}: {hit}" for p in files for hit in found(output_text(p))]
    assert not bad, "\n".join(bad)


def strings(value):
    if isinstance(value, dict):
        for v in value.values():
            yield from strings(v)
    elif isinstance(value, list):
        for v in value:
            yield from strings(v)
    elif isinstance(value, str):
        yield value


@pytest.mark.parametrize("path", [PAYLOAD / "docs/documents.yaml", *sorted((PAYLOAD / "templates/slides").glob("*.yaml"))],
                         ids=lambda p: p.name)
def test_目録とスライドの様式の値に_社内の語が無い(path):
    bad = [hit for doc in yaml.safe_load_all(path.read_text(encoding="utf-8")) for s in strings(doc) for hit in found(s)]
    assert not bad, "\n".join(bad)


def test_客先向けの文書を作る道具の文字列に_社内の語が無い():
    bad = []
    for p in sorted((PAYLOAD / "tools").glob("*.py")):
        if p.name in INTERNAL_TOOLS:
            continue
        tree = ast.parse(p.read_text(encoding="utf-8"))
        docstrings = {id(n.body[0].value) for n in ast.walk(tree)
                      if isinstance(n, (ast.Module, ast.ClassDef, ast.FunctionDef, ast.AsyncFunctionDef))
                      and n.body and isinstance(n.body[0], ast.Expr) and isinstance(n.body[0].value, ast.Constant)}
        for n in ast.walk(tree):
            if (isinstance(n, ast.Constant) and isinstance(n.value, str) and id(n) not in docstrings
                    and (p.name, n.value) not in ALLOWED_LITERALS):
                bad += [f"{p.name}:{n.lineno}: {hit}" for hit in found(n.value, p.name not in REQUEST_INTERNAL_TOOLS)]
    assert not bad, "\n".join(bad)
