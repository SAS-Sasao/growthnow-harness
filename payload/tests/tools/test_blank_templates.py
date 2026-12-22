"""tools/blank_templates.py（雛形集）のテスト。"""
import pathlib

import pytest
import yaml

import blank_templates as B

ROOT = pathlib.Path(__file__).resolve().parents[2]
BLANK = B.places(ROOT)["blank"]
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
                      {"id": "FN-002", "extra": "追加の項目", "yes": "例"}]}
    out = B.blank(data, "", {}, set())
    assert out == {"items": [{"id": "FN-001", "name": "ここに名前を書く", "kind": "機能", "br": ["BR-001"], "count": 0,
                              "extra": "ここにextraを書く", "yes": "ここに当てはまる例を書く"}]}
    assert B.blank({"与信の残り": 300000}, "input", {}, set()) == {"ここに項目の名前を書く": 0}
    assert B.blank("enum(登録,確定)", "type", {}, set()) == "enum(区分1,区分2)"


def test_無い行を指す_ID_は残した行に向ける():
    ids: dict[str, str] = {}
    data = {"items": [{"id": "SH-01", "meets": ["SH-01", "SH-16"]}]}
    B.defined_ids(data, ids)
    assert B.point_refs(data, ids) == {"items": [{"id": "SH-01", "meets": ["SH-01"]}]}


def test_案件では_out_の下に作り_deliverables_と_templates_を書き換えない(tmp_path):
    root = tmp_path / "project"
    assert B.places(root) == {"blank": root / "out/blank", "sources": root / "out/blank" / B.SOURCES}
    assert [p.relative_to(root).as_posix() for p in B.pages(root, {"documents": []})] == ["out/blank/README.md"]


@GENERIC
def test_payload_には生成した雛形を置かない():
    assert {p.suffix for p in (ROOT / B.DEST).rglob("*") if p.is_file()} == {".yaml", ".md"}


@GENERIC
def test_目録の全部の文書に_形式ごとの雛形がある():
    missing = []
    for d in B.active(catalog()):
        have = {p.suffix[1:] for p in files_of(d)}
        want = set(d.get("formats") or ["html"])
        if isinstance(d.get("form"), dict):
            want = {str(d["form"].get("kind") or "docx")}
        if want - have:
            missing.append(f'{d["id"]}: {"・".join(sorted(want - have))}')
    assert not missing, "雛形が無い。`uv run python tools/blank_templates.py` で作り直す: " + " / ".join(missing)


@GENERIC
def test_空の原本は読める_YAML_で_案件の原本の置き場所の外にある():
    files = sorted(SOURCES.rglob("*.yaml"))
    assert len(files) >= 30
    for p in files:
        assert isinstance(yaml.safe_load(p.read_text(encoding="utf-8")), dict), p
        assert p.relative_to(ROOT).parts[0] == "templates"   # render・spec_check が読む docs/・specs/ には入らない


@GENERIC
def test_置いてある雛形が目録と原本の形と生成器に合っている():
    diffs, result = B.run(ROOT, write=False)
    assert diffs == [], "`uv run python tools/blank_templates.py` で作り直してコミットする"
    assert all(ok for _, _, ok in result["documents"]), "原本の形が無い文書がある（schemas.md に YAML の例を足す）"
