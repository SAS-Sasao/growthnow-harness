"""tools/blank_templates.py（雛形集）のテスト。道具と空の原本だけを見る（生成した見本は汎用版のルートのテストで見る）。"""
import pathlib

import pytest
import yaml

import blank_templates as B

ROOT = pathlib.Path(__file__).resolve().parents[2]
SOURCES = B.places(ROOT)["sources"]
# 案件のリポジトリでは目録の様式や選択肢を案件が変えるので、置いてある雛形との照合は汎用版でだけ行う
GENERIC = pytest.mark.skipif(not (ROOT.parent / "bin/sync_projects.py").exists(), reason="汎用版のリポジトリでだけ確認する")


def catalog() -> dict:
    return yaml.safe_load((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"))


def files_of(d: dict) -> list[pathlib.Path]:
    rel = B.doc_dir(d)
    if not rel:
        return [p for p in BLANK.iterdir() if p.name.startswith(d["id"] + "_")]
    return [p for p in (BLANK / rel).rglob("*") if p.is_file()]


def test_値は空にして_ID_と決まった値は残し_表は1行にする():
    data = {"items": [{"id": "FN-001", "name": "受注登録", "kind": "機能", "br": ["BR-001"], "count": 30},
                      {"id": "FN-002", "extra": "追加の項目"}]}
    out = B.blank(data, "", {}, set())
    assert out == {"items": [{"id": "FN-001", "name": "ここに名前を書く", "kind": "機能", "br": ["BR-001"], "count": 0,
                              "extra": "ここにextraを書く"}]}
    # 1 つの原本だけの見出しは、原本のファイル名を渡して引く（用語集の yes・no）
    assert B.blank({"examples": {"yes": "例", "no": "例"}}, "", {}, set(), "glossary.yaml") == \
        {"examples": {"yes": "ここに当てはまる例を書く", "no": "ここに当てはまらない例を書く"}}
    assert B.blank({"与信の残り": 300000}, "input", {}, set()) == {"ここに項目の名前を書く": 0}
    assert B.blank("enum(登録,確定)", "type", {}, set()) == "enum(区分1,区分2)"


def test_無い行を指す_ID_は残した行に向ける():
    ids: dict[str, str] = {}
    data = {"items": [{"id": "SH-01"}], "meetings": [{"id": "MT-01", "members": ["SH-01", "SH-16"], "owner": "SH-09"}]}
    B.defined_ids(data, ids)
    out = B.point_refs(data, ids)
    assert out["meetings"] == [{"id": "MT-01", "members": ["SH-01"], "owner": "SH-01"}]


def test_自分の行を指すことになる欄は空にする():
    ids = {"SH": "SH-01"}
    data = {"items": [{"id": "SH-01", "reports_to": "SH-02", "next": ["SH-03"]}]}
    assert B.point_refs(data, ids) == {"items": [{"id": "SH-01", "reports_to": "", "next": []}]}


def test_案件では_tmp_の下に作り_Git_に入れない(tmp_path):
    root = tmp_path / "project"
    assert B.places(root) == {"blank": root / "tmp/blank", "sources": root / "tmp/blank" / B.SOURCES}
    pages = B.pages(root, {"documents": []})
    assert sorted(p.relative_to(root).as_posix() for p in pages) == ["tmp/blank/.gitignore", "tmp/blank/README.md"]
    assert pages[root / "tmp/blank/.gitignore"] == "*\n"


@GENERIC
def test_ひな形の_gitignore_は_tmp_を入れない():
    assert "/tmp/" in (ROOT / ".gitignore").read_text(encoding="utf-8").splitlines()


@GENERIC
def test_payload_には生成した雛形を置かない():
    assert {p.suffix for p in (ROOT / B.DEST).rglob("*") if p.is_file()} == {".yaml", ".md"}


@GENERIC
def test_空の原本は読める_YAML_で_案件の原本の置き場所の外にある():
    files = sorted(SOURCES.rglob("*.yaml"))
    assert len(files) >= 30
    for p in files:
        assert isinstance(yaml.safe_load(p.read_text(encoding="utf-8")), dict), p
        assert p.relative_to(ROOT).parts[0] == "templates"   # render・spec_check が読む docs/・specs/ には入らない


@GENERIC
def test_現行の引き継ぎの原本の_function_は機能と書く(tmp_path):
    B.write_sources(ROOT, catalog(), tmp_path)
    for name in ("legacy-spec.yaml", "traceability.yaml"):
        body = next(p for n, p in B.files_under(tmp_path).items() if n.endswith("/" + name)).read_text(encoding="utf-8")
        assert "ここに機能を書く" in body and "関数" not in body, name


def test_結合テストの空の原本は_内部結合と外部結合の段ごとに1行の例を置く(tmp_path):
    """結合テスト仕様書は段（level）で内部結合と外部結合の 2 冊に分かれる。例が 1 行だと片方の見本が空になる（2026-12-25）。"""
    B.write_sources(ROOT, catalog(), tmp_path)
    body = next(p for n, p in B.files_under(tmp_path).items() if n.endswith("/integration-tests.yaml")).read_text(encoding="utf-8")
    items = yaml.safe_load(body)["items"]
    assert sorted(str(x.get("level")) for x in items) == ["内部結合", "外部結合"], items
    assert len({x["id"] for x in items}) == len(items)


@GENERIC
def test_置いてある空の原本が_目録と原本の形に合っている(tmp_path):
    B.write_sources(ROOT, catalog(), tmp_path)
    want = {n: p.read_text(encoding="utf-8") for n, p in B.files_under(tmp_path).items()}
    have = {n: p.read_text(encoding="utf-8") for n, p in B.files_under(SOURCES).items()}
    assert sorted(have) == sorted(want), "`uv run python tools/blank_templates.py` で作り直してコミットする"
    assert [n for n in want if want[n] != have[n]] == [], "`uv run python tools/blank_templates.py` で作り直してコミットする"


@GENERIC
def test_置いてある見本が_今の道具で作り直したものと合っている():
    """render などの道具を直して見本を作り直し忘れると、古い形の見本が置かれ続ける（`blank_templates.py --check` と同じ判定）。"""
    diffs, _ = B.run(ROOT, write=False)
    assert diffs == [], "`uv run python tools/blank_templates.py` で作り直してコミットする"
