"""設計チームの入口の確かめ（spec_check.py --ready design / tools/req_ready.py）が、要件定義が一通りできているかを決めたとおりに見ること。

要件のタグ（req/vN）は設計の前提にしない（2026-12-21 オーナー決定）。代わりに入口で、目録の要件定義の文書の原本がそろい、
中身が空でなく、spec_check のエラーが 0 件かを見る。答えの出ていない問合せは一覧に出すだけで止めない。
"""
import pathlib
import subprocess
import sys

import req_ready
import spec_check
import yaml

PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
CATALOG = PAYLOAD / "docs/documents.yaml"
LAYOUT = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))["layout"]["docs/01-requirements"]


def R(name: str) -> str:
    for sub, names in LAYOUT.items():
        if name in names:
            return f"docs/01-requirements/{name}" if sub == "." else f"docs/01-requirements/{sub}/{name}"
    raise KeyError(name)


def git(root, *a):
    subprocess.run(["git", "-C", str(root), "-c", "user.name=t", "-c", "user.email=t@example.invalid", *a], check=True, capture_output=True)


def required_names(has_input=False) -> set[str]:
    cat = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    return {pathlib.PurePosixPath(e).name for e in req_ready.required_sources(cat, has_input)}


def make(tmp: pathlib.Path, skip=(), empty=(), inquiries=None) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text(CATALOG.read_text(encoding="utf-8"), encoding="utf-8")
    for name in required_names() | {"inquiries.yaml"}:
        if name in skip:
            continue
        p = tmp / R(name)
        p.parent.mkdir(parents=True, exist_ok=True)
        body = "meta: {renders_to: []}\nitems: []\n" if name in empty else "items:\n  - {id: X-001, text: 何か}\n"
        if name == "inquiries.yaml":
            body = yaml.safe_dump({"items": inquiries or []}, allow_unicode=True)
        p.write_text(body, encoding="utf-8")
    git(tmp, "init", "-q")
    git(tmp, "add", "-A")
    git(tmp, "commit", "-q", "-m", "1")
    return tmp


def no_errors(monkeypatch):
    monkeypatch.setattr(spec_check, "run", lambda root, release, build: spec_check.Report())


def test_要件定義の原本は目録の要件定義の文書から決まり_廃止_補足_社内向け_決定の記録は見ない():
    names = required_names()
    assert {"requests.yaml", "business-requirements.yaml", "functional-requirements.yaml", "nonfunctional-requirements.yaml",
            "stakeholders.yaml", "data-model.yaml", "plan.yaml", "test-plan.yaml"} <= names
    assert "decisions.yaml" not in names and "inquiries.yaml" not in names   # 問合せが無い案件もある
    assert "rfp-items.yaml" not in names and "rfp-items.yaml" in required_names(has_input=True)   # RFP の行き先は入力の整理があるときだけ


def test_そろっていて_エラーが無ければ入れる_問合せは一覧に出すだけで止めない(tmp_path, monkeypatch):
    no_errors(monkeypatch)
    root = make(tmp_path, inquiries=[{"id": "INQ-001", "stage": "要件", "status": "下書き", "question": "締め日は？"},
                                      {"id": "INQ-002", "stage": "設計", "status": "回答済み", "question": "済み"}])
    res = req_ready.check(root)
    assert res["ready"] is True and res["missing"] == [] and res["empty"] == []
    assert [q["id"] for q in res["open_inquiries"]] == ["INQ-001"]
    assert res["version"]["sha"] and res["version"]["tag"] is None and res["version"]["dirty"] is False
    md = req_ready.to_markdown(res)
    assert "設計に入れる" in md and "INQ-001" in md and "read_versions" in md


def test_原本が無い_中身が空なら足りないものを出して止める(tmp_path, monkeypatch):
    no_errors(monkeypatch)
    root = make(tmp_path, skip={"tech-stack.yaml"}, empty={"risks.yaml"})
    res = req_ready.check(root)
    assert res["ready"] is False
    assert [m["source"].rsplit("/", 1)[1] for m in res["missing"]] == ["tech-stack.yaml"]
    assert any("DOC-R02" in d for d in res["missing"][0]["docs"])
    assert [m["source"].rsplit("/", 1)[1] for m in res["empty"]] == ["risks.yaml"]
    md = req_ready.to_markdown(res)
    assert "設計チームは止まる" in md and "足りないまま進めて" in md and "tech-stack.yaml" in md


def test_spec_check_のエラーがあれば止める_タグを打つときだけのエラーは参考に出して止めない(tmp_path, monkeypatch):
    def run(root, release, build):
        rep = spec_check.Report()
        rep.err("Y3", "x.yaml", "FN-009 が無い")
        if release == "req":
            rep.err("T2", "g.yaml", "TM-001 は候補のまま")
            rep.err("R6", "i.yaml", "INQ-001 が未回答")      # 問合せは 4 の一覧に出すので参考には重ねない
        return rep
    monkeypatch.setattr(spec_check, "run", run)
    res = req_ready.check(make(tmp_path))
    assert res["ready"] is False and [e["code"] for e in res["errors"]] == ["Y3"]
    assert [e["code"] for e in res["release_extra"]] == ["T2"]
    assert "TM-001" in req_ready.to_markdown(res)


def test_タグを打つときだけのエラーでは止めない(tmp_path, monkeypatch):
    def run(root, release, build):
        rep = spec_check.Report()
        if release == "req":
            rep.err("Z1", "test-plan.yaml", "記載事項の空き")
        return rep
    monkeypatch.setattr(spec_check, "run", run)
    res = req_ready.check(make(tmp_path))
    assert res["ready"] is True and [e["code"] for e in res["release_extra"]] == ["Z1"]


def test_読んだ版は_SHA_と_HEAD_の要件のタグ_コミットしていない変更も知らせる(tmp_path, monkeypatch):
    no_errors(monkeypatch)
    root = make(tmp_path)
    git(root, "tag", "-a", "req/v1", "-m", "v1")
    p = root / R("requests.yaml")
    p.write_text(p.read_text(encoding="utf-8") + "  - {id: X-002, text: 足した}\n", encoding="utf-8")
    v = req_ready.check(root)["version"]
    assert v["tag"] == "req/v1" and v["dirty"] is True
    assert "コミットしていない変更" in req_ready.to_markdown(req_ready.check(root))


def test_コマンドは足りなければ終了コード_1(tmp_path):
    root = make(tmp_path, skip={"plan.yaml"})
    r = subprocess.run([sys.executable, str(PAYLOAD / "tools/spec_check.py"), "--ready", "design", "--root", str(root)],
                       capture_output=True, text=True)
    assert r.returncode == 1 and "plan.yaml" in r.stdout
