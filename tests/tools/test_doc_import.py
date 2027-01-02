"""doc_import が、人が手で直した文書（PowerPoint・Excel・HTML）の直しを原本の YAML の項目に対応づけ、
--apply で原本に書き戻して全文書を作り直し、対応づけられない差を一覧に出すこと。"""
import json
import pathlib
import re
import shutil
import textwrap

import pytest
import yaml

import doc_import as di
import render

CATALOG = pathlib.Path(__file__).resolve().parents[2] / "docs/documents.yaml"
LISTS = pathlib.Path(__file__).with_name("fixtures") / "lists.yaml"   # 配る既定の一覧の写し。案件の docs/lists.yaml は読まない

FR = """\
# 機能要件（コメントは書き戻しで消えない）
meta: {title: 機能要件, renders_to: [{doc: DOC-R02, part: "2"}]}
items:
- id: FN-001
  name: 営業事務による受注登録
  label: 受注登録
  kind: 機能
  description: 営業事務が電話で受けた注文を登録する。単価は契約の単価を当てる
  roles: [営業事務]
- id: FN-002
  name: 契約の単価の当てはめ
  label: 単価の当てはめ
  kind: 機能
  description: "受注の日に合う契約の単価を当てる"   # 引用符の書き方も残す
  roles: [営業事務]
"""

INQ = """\
meta:
  title: 問合せ一覧
  renders_to: [{doc: DOC-P11, part: "1"}, {doc: DOC-R02, part: "7"}]
items:
  - {id: INQ-001, question: 締めは月末ですか？, status: 下書き, blocks: [FN-001]}
  - {id: INQ-002, question: 返品は受けますか？, status: 下書き, blocks: [FN-002]}
"""


def make(tmp: pathlib.Path) -> pathlib.Path:
    root = tmp / "case"
    (root / "docs").mkdir(parents=True)
    (root / "project.yaml").write_text("project: {name: 試しの案件, business: main}\n", encoding="utf-8")
    shutil.copy(CATALOG, root / "docs/documents.yaml")
    shutil.copy(LISTS, root / "docs/lists.yaml")
    for rel, body in {"docs/01-requirements/03-system/functional-requirements.yaml": FR,
                      "docs/01-requirements/shared/inquiries.yaml": INQ}.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return root


def one(out: pathlib.Path, doc_id: str, ext: str) -> pathlib.Path:
    hits = sorted(p for p in out.rglob(f"{doc_id}_*.{ext}") if "_incoming" not in p.parts)
    assert len(hits) == 1, hits
    return hits[0]


def _shapes(shapes):
    for sh in shapes:
        if sh.shape_type == 6:
            yield from _shapes(sh.shapes)
        else:
            yield sh


def edit_pptx(src: pathlib.Path, dst: pathlib.Path, old: str, new: str, who: str = "") -> int:
    """スライドの表のセル・図形の文字の old を new に書き換える（人が PowerPoint で直したのと同じ）。書き換えた数。"""
    from pptx import Presentation
    prs = Presentation(str(src))
    n = 0
    for slide in prs.slides:
        for sh in _shapes(slide.shapes):
            frames = []
            if getattr(sh, "has_table", False) and sh.has_table:
                frames = [c.text_frame for r in sh.table.rows for c in r.cells]
            elif sh.has_text_frame:
                frames = [sh.text_frame]
            for tf in frames:
                for p in tf.paragraphs:
                    for r in p.runs:
                        if old in r.text:
                            r.text = r.text.replace(old, new)
                            n += 1
    if who:
        prs.core_properties.last_modified_by = who
    dst.parent.mkdir(parents=True, exist_ok=True)
    prs.save(str(dst))
    return n


@pytest.fixture(scope="module")
def built(tmp_path_factory):
    """原本から 1 度だけ作った文書（pptx の生成が重いので、テストの間で使い回す）。"""
    root = make(tmp_path_factory.mktemp("built"))
    out = root / "deliverables"
    res = render.render(root, out, office_fit="off")
    assert res["errors"] == [], res["errors"]
    return root


def fresh_copy(built: pathlib.Path, tmp: pathlib.Path) -> pathlib.Path:
    root = tmp / "case"
    shutil.copytree(built, root)
    return root


def test_スライドの短い名前と_Excel_のセルの直しが正しい項目を指し_apply_で原本と全文書に反映される(built, tmp_path):
    root = fresh_copy(built, tmp_path)
    out = root / "deliverables"
    inc = root / di.INCOMING
    pptx = one(out, "DOC-R02", "pptx")
    assert edit_pptx(pptx, inc / pptx.name, "営業事務による受注登録", "営業事務による電話の受注登録", who="山田 花子") >= 1
    import openpyxl
    xl = one(out, "DOC-P11", "xlsx")
    wb = openpyxl.load_workbook(xl)
    hit = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value == "返品は受けますか？"]
    assert hit
    hit[0].value = "返品と交換は受けますか？"
    wb.save(inc / xl.name)

    plan = di.plan_files(root, di.incoming_files(root), out)
    by = {pathlib.Path(e["file"]).suffix: e for e in plan["files"]}
    assert by[".pptx"]["by"] == "山田 花子" and by[".pptx"]["doc"] == "DOC-R02"
    ok = [c for e in plan["files"] for c in e["changes"] if c["status"] == "ok"]
    got = {(c["candidates"][0]["path_text"], c["candidates"][0]["new"]) for c in ok}
    assert ("items[FN-001].name", "営業事務による電話の受注登録") in got
    assert ("items[INQ-002].question", "返品と交換は受けますか？") in got
    assert all(c["status"] in ("ok", "duplicate") for e in plan["files"] for c in e["changes"]), di.plan_md(plan)
    md = di.plan_md(plan)
    assert "取り込める差" in md and "山田 花子" in md

    assert di.main(["--root", str(root), "--apply"]) == 0
    fr = (root / "docs/01-requirements/03-system/functional-requirements.yaml").read_text(encoding="utf-8")
    assert "name: 営業事務による電話の受注登録" in fr
    assert fr.startswith("# 機能要件（コメントは書き戻しで消えない）")              # コメント・並び・書き方は残る
    assert '"受注の日に合う契約の単価を当てる"   # 引用符の書き方も残す' in fr
    assert "返品と交換は受けますか？" in (root / "docs/01-requirements/shared/inquiries.yaml").read_text(encoding="utf-8")
    # 作り直した文書（HTML・Excel・スライド）の全部に出る
    import render_forms
    assert "営業事務による電話の受注登録" in one(out, "DOC-R02", "html").read_text(encoding="utf-8")
    assert "返品と交換は受けますか？" in render_forms.text_of_file(one(out, "DOC-P11", "xlsx"))
    assert "返品と交換は受けますか？" in one(out, "DOC-P11", "html").read_text(encoding="utf-8")
    assert any("営業事務による電話の受注登録" in u.text for u in di.pptx_units(one(out, "DOC-R02", "pptx")))
    # 置いた文書は done/{日時}/ に案と一緒に移り、生成物とは扱われない（--check も通る）
    done = list((inc / di.DONE).iterdir())
    assert len(done) == 1 and {p.name for p in done[0].iterdir()} >= {pptx.name, xl.name, "plan.md", "plan.json"}
    assert not di.incoming_files(root)
    assert render.check(root, out) == []


def test_対応づけられない差は一覧に出て_apply_しても原本を変えない(built, tmp_path):
    root = fresh_copy(built, tmp_path)
    out = root / "deliverables"
    pptx = one(out, "DOC-R02", "pptx")
    src = root / "docs/01-requirements/03-system/functional-requirements.yaml"
    before = src.read_text(encoding="utf-8")
    # 題の「機能 2 件」の数は生成器が数えたもの。原本の項目は無い
    assert edit_pptx(pptx, root / di.INCOMING / pptx.name, "機能 2 件", "機能 3 件") >= 1
    plan = di.plan_files(root, di.incoming_files(root), out)
    ch = [c for e in plan["files"] for c in e["changes"]]
    assert ch and all(c["status"] == "unmapped" for c in ch), di.plan_md(plan)
    assert "取り込めない差" in di.plan_md(plan)
    assert di.apply_plan(root, plan) == []
    assert src.read_text(encoding="utf-8") == before


def test_同じ文字の項目が並べば候補が複数になり_choose_で選んで書き戻す_列の見出しがあれば見出しで決まる(built, tmp_path):
    root = fresh_copy(built, tmp_path)
    out = root / "deliverables"
    fr = root / "docs/01-requirements/03-system/functional-requirements.yaml"
    # 名前と短い名前が同じ文字（試しの案件にもある形）。見出しの無い所では、どちらを直したのかは文字だけでは決まらない
    fr.write_text(fr.read_text(encoding="utf-8").replace("label: 受注登録", "label: 営業事務による受注登録"), encoding="utf-8")
    mp = di.Mapper(root)
    u = di.Unit("g", ("x", 1), "営業事務による受注登録", "スライド 3 の図形", ctx=["機能:FN-001"], row="機能:FN-001")
    chs = mp.map_unit(u, "営業事務の受注登録", "DOC-R02")
    assert chs[0].status == "ambiguous"
    paths = [c["path_text"] for c in chs[0].candidates]
    assert set(paths) == {"items[FN-001].name", "items[FN-001].label"}
    ent = dataclasses_dict(chs[0])
    plan = {"made": "-", "files": [{"file": "x.pptx", "doc": "DOC-R02", "base": "", "by": "", "notes": [], "changes": [ent]}]}
    assert "候補 0:" in di.plan_md(plan)
    assert di.apply_plan(root, plan) == []          # 選ぶまでは書かない
    ent["choose"] = paths.index("items[FN-001].label")
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    # 手で組んだ案は元の文書も基準も持たないので、指定が要る（backlog 185）。ここで見るのは choose の書き戻し
    assert di.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render", "--keep", "--accept-changed-base"]) == 0
    d = yaml.safe_load(fr.read_text(encoding="utf-8"))["items"][0]
    assert d["label"] == "営業事務の受注登録" and d["name"] == "営業事務による受注登録"
    # HTML の表の「名前」の列を直したなら、列の見出しで name に決まる
    sub = tmp_path / "fresh"
    fr.write_text(fr.read_text(encoding="utf-8").replace("label: 営業事務の受注登録", "label: 営業事務による受注登録"), encoding="utf-8")
    render.render(root, sub, office_fit="off")
    html = one(sub, "DOC-R02", "html")
    inc = root / di.INCOMING
    inc.mkdir(parents=True, exist_ok=True)
    (inc / html.name).write_text(html.read_text(encoding="utf-8").replace(">営業事務による受注登録<", ">営業事務の受注登録<", 1),
                                 encoding="utf-8")
    plan = di.plan_files(root, [inc / html.name], sub)
    ok = [c for e in plan["files"] for c in e["changes"] if c["status"] == "ok"]
    assert [c["candidates"][0]["path_text"] for c in ok] == ["items[FN-001].name"], di.plan_md(plan)


def dataclasses_dict(ch):
    import dataclasses
    d = dataclasses.asdict(ch)
    d.pop("source", None)
    return d


def test_人の呼び名と文の中の名前は_ID_に戻せるときだけ候補にする(tmp_path):
    """呼び名（SH-NN → 役割）・名前（FN-NNN → 短い名前）で見せた値は、ID のままの原本に直しを戻せないので候補にしない。
    名前の元の項目（label）が候補になる。"""
    root = make(tmp_path)
    p = root / "docs/01-requirements/02-business/stakeholders.yaml"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("items:\n- {id: SH-01, role: 営業事務, dept: 業務課}\n", encoding="utf-8")
    mp = di.Mapper(root)
    u = di.Unit("g", ("x", 1), "受注登録\n単価の当てはめ", "図形", ctx=["機能:SC-01"], row="機能:SC-01")
    chs = mp.map_unit(u, "受注登録\n単価の適用", "DOC-R02")
    assert [c["path_text"] for c in chs[0].candidates] == ["items[FN-002].label"] and chs[0].status == "ok"
    u2 = di.Unit("g", ("t", 1, "FN-001", 2), "営業事務", "表", ctx=["FN-001", "営業事務"], header="使う人", row="FN-001")
    chs = mp.map_unit(u2, "営業事務・物流", "DOC-R02")
    assert chs[0].status == "ok" and chs[0].candidates[0]["path_text"] == "items[FN-001].roles[0]"


def test_YAML_の書き戻しはその値の範囲だけを変え_コメントと並びと書き方を残す():
    text = textwrap.dedent("""\
        # 頭のコメント
        items:
          - {id: A-01, name: 受注, note: "引用, あり"}   # 行のコメント
          - id: A-02
            name: 出荷
            text: |
              1 行目
              2 行目
            count: 1200
        """)
    out = di.set_values(text, [(["items", 0, "name"], "受注, 変更"), (["items", 1, "text"], "1 行目\n直した 2 行目\n"),
                               (["items", 1, "count"], 1500), (["items", 0, "note"], "引用")])
    assert out.startswith("# 頭のコメント") and "# 行のコメント" in out
    d = yaml.safe_load(out)
    assert d["items"][0] == {"id": "A-01", "name": "受注, 変更", "note": "引用"}
    assert d["items"][1]["text"] == "1 行目\n直した 2 行目\n" and d["items"][1]["count"] == 1500
    assert "text: |\n      1 行目\n      直した 2 行目\n" in out
    assert out.count("\n") == text.count("\n")      # 行は増えも減りもしない


def test_置き場所は生成物として消さず比べず_崩れの検査も見ない(built, tmp_path):
    root = fresh_copy(built, tmp_path)
    out = root / "deliverables"
    inc = root / di.INCOMING
    (inc / "done/20261220-000000").mkdir(parents=True)
    keep = [inc / "DOC-R02_システム要件定義書.pptx", inc / "done/20261220-000000/DOC-P11_問合せ一覧.xlsx"]
    for k in keep:
        k.write_bytes(b"x")
    assert render.check(root, out) == []
    render.render(root, out, office_fit="off")
    assert all(k.exists() for k in keep)
    import visual_check
    assert not [t for t in visual_check.targets(root, None) if "_incoming" in t.parts]


def test_init_は置き場所と説明を作り_置いた文書が無ければ何もしない(tmp_path):
    root = make(tmp_path)
    assert di.main(["--root", str(root), "--init"]) == 0
    assert (root / di.INCOMING / "README.md").exists()
    assert di.main(["--root", str(root)]) == 0
    assert not (root / di.PLAN_DIR).exists()


def test_Pages_に出さない文書の名前_先頭の下線_も読む(tmp_path):
    fresh = tmp_path / "fresh/20-要件定義"
    fresh.mkdir(parents=True)
    (fresh / "_DOC-R04_データモデル.xlsx").write_bytes(b"x")
    (fresh / "DOC-R01_業務要件定義書.xlsx").write_bytes(b"x")
    for name in ("_DOC-R04_データモデル.xlsx", "DOC-R04_データモデル.xlsx"):      # 出す・出さないを切り替えた後も
        assert di.find_base(tmp_path / "fresh", pathlib.Path(name)).name == "_DOC-R04_データモデル.xlsx"
    assert di.find_base(tmp_path / "fresh", pathlib.Path("_DOC-R01_x.xlsx")).name == "DOC-R01_業務要件定義書.xlsx"


# ---------------------------------------------------------------- 案（plan.json）の書き先と移すファイル（backlog 161）
def _planned(target: str, path: list, old, new, entry: str = "deliverables/_incoming/x.pptx") -> dict:
    ch = {"status": "ok", "where": "-", "old": str(old), "new": str(new), "why": "", "candidates": [{"file": target, "path": path, "path_text": "x", "old": old, "new": new}]}
    return {"made": "-", "files": [{"file": entry, "doc": "DOC-R02", "base": "", "by": "", "notes": [], "changes": [ch]}]}


@pytest.mark.parametrize("target", [".claude/settings.json", "../outside.yaml", "{abs}", "docs/../.claude/settings.json",
                                    "project.yaml", "docs/documents.yaml", "docs/00-project/runs/x.yaml"])
def test_案の書き先が原本でなければ何も書かない(tmp_path, target):
    root = make(tmp_path)
    for rel in (".claude/settings.json", "../outside.yaml", "docs/00-project/runs/x.yaml"):
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text('{"a": "b"}\n', encoding="utf-8")
    target = target.format(abs=tmp_path / "outside.yaml")
    watched = [root / ".claude/settings.json", tmp_path / "outside.yaml", root / "project.yaml", root / "docs/documents.yaml",
               root / "docs/00-project/runs/x.yaml", root / "docs/01-requirements/shared/inquiries.yaml"]
    before = [p.read_bytes() for p in watched]
    plan = _planned(target, ["a"], "b", "c")
    with pytest.raises(ValueError, match="原本でない"):
        di.apply_plan(root, plan)
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    assert di.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render"]) == 1
    assert [q.read_bytes() for q in watched] == before


def test_案の移すファイルが受け口の外へ出る形なら何もしない(tmp_path):
    root = make(tmp_path)
    keep = root / ".claude/state/lead/active"
    keep.parent.mkdir(parents=True)
    keep.touch()
    (root / di.INCOMING).mkdir(parents=True)
    src = "docs/01-requirements/shared/inquiries.yaml"
    before = (root / src).read_bytes()
    plan = _planned(src, ["items", 0, "question"], "締めは月末ですか？", "締めは何日ですか？",
                    f"{di.INCOMING}/../../.claude/state/lead/active")
    p = tmp_path / "plan.json"
    p.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    assert di.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render"]) == 1
    assert keep.exists() and (root / src).read_bytes() == before


def test_受け口の外の文書は比べても移さない(tmp_path):
    root = make(tmp_path)
    (root / di.INCOMING).mkdir(parents=True)
    other = root / "note.pptx"
    other.write_bytes(b"x")
    p = tmp_path / "plan.json"
    p.write_text(json.dumps({"made": "-", "files": [{"file": "note.pptx", "doc": "", "base": "", "by": "", "notes": [], "changes": []}]}),
                 encoding="utf-8")
    assert di.main(["--root", str(root), "--apply", "--plan", str(p), "--no-render"]) == 0
    assert other.exists()


# ---------------------------------------------------------------- 取り込みの前の基準の確かめ（backlog 185）
ACCEPT = "--accept-changed-base"
INQ_REL = "docs/01-requirements/shared/inquiries.yaml"
FR_REL = "docs/01-requirements/03-system/functional-requirements.yaml"


def _swap(root: pathlib.Path, rel: str, old: str, new: str) -> None:
    p = root / rel
    text = p.read_text(encoding="utf-8")
    assert old in text
    p.write_text(text.replace(old, new), encoding="utf-8")


def _edit_doc(root: pathlib.Path, ext: str) -> pathlib.Path:
    """作ってある文書を人が直して受け口に置く。直すのは 2 件目の問合せの問いか、1 件目の機能の名前。"""
    out, inc = root / "deliverables", root / di.INCOMING
    inc.mkdir(parents=True, exist_ok=True)
    if ext == "pptx":
        src = one(out, "DOC-R02", "pptx")
        assert edit_pptx(src, inc / src.name, "営業事務による受注登録", "営業事務による電話の受注登録") >= 1
        return inc / src.name
    src = one(out, "DOC-P11", ext)
    if ext == "html":
        text = src.read_text(encoding="utf-8")
        assert "返品は受けますか？" in text
        (inc / src.name).write_text(text.replace("返品は受けますか？", "返品と交換は受けますか？"), encoding="utf-8")
        return inc / src.name
    import openpyxl
    wb = openpyxl.load_workbook(src)
    hit = [c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value == "返品は受けますか？"]
    hit[0].value = "返品と交換は受けますか？"
    wb.save(inc / src.name)
    return inc / src.name


NEWER = {"pptx": (FR_REL, "name: 契約の単価の当てはめ\n  label: 単価の当てはめ", "name: 契約の単価の自動の当てはめ\n  label: 単価の自動の当てはめ"),
         "xlsx": (INQ_REL, "締めは月末ですか？", "締めは 25 日ですか？"),
         "html": (INQ_REL, "締めは月末ですか？", "締めは 25 日ですか？")}


@pytest.mark.parametrize("ext", ["pptx", "xlsx", "html"])
def test_文書を作った後に原本が変わっていれば_新しい値を古い値に戻さず止める(built, tmp_path, capsys, ext):
    root = fresh_copy(built, tmp_path)
    doc = _edit_doc(root, ext)
    rel, old, new = NEWER[ext]
    _swap(root, rel, old, new)   # 文書を渡した後に、ほかの人が原本を直した
    before = [(root / r).read_bytes() for r in (FR_REL, INQ_REL)]
    assert di.main(["--root", str(root), "--apply", "--no-render"]) == 1
    out = capsys.readouterr().out
    assert rel in out and ACCEPT in out and "何も書かなかった" in out
    assert [(root / r).read_bytes() for r in (FR_REL, INQ_REL)] == before and doc.exists()
    # 人が確かめて指定したときだけ書き、指定で通したことと変わった原本を記録に残す
    assert di.main(["--root", str(root), "--apply", "--no-render", ACCEPT]) == 0
    record = next((root / di.INCOMING / di.DONE).glob("*/plan.md")).read_text(encoding="utf-8")
    assert ACCEPT in record and rel in record


@pytest.mark.parametrize("ext", ["pptx", "xlsx", "html"])
def test_作った元の記録の無い文書は黙って通さず止める(built, tmp_path, capsys, ext):
    root = fresh_copy(built, tmp_path)
    doc = _edit_doc(root, ext)
    if ext == "html":
        text = doc.read_text(encoding="utf-8")
        doc.write_text(re.sub(r'<meta name="growthnow-base"[^>]*>', "", text), encoding="utf-8")
    elif ext == "xlsx":
        import openpyxl
        wb = openpyxl.load_workbook(doc)
        wb.properties.description = None
        wb.save(doc)
    else:
        from pptx import Presentation
        prs = Presentation(str(doc))
        prs.core_properties.comments = "壊れた値"
        prs.save(str(doc))
    before = [(root / r).read_bytes() for r in (FR_REL, INQ_REL)]
    assert di.main(["--root", str(root), "--apply", "--no-render"]) == 1
    out = capsys.readouterr().out
    assert "記録が無い" in out and "この版より前" in out and ACCEPT in out
    assert [(root / r).read_bytes() for r in (FR_REL, INQ_REL)] == before
    assert di.main(["--root", str(root), "--apply", "--no-render", ACCEPT]) == 0


def test_案を作った後に書く項目が変われば_指定が無ければ書かない(built, tmp_path, capsys):
    root = fresh_copy(built, tmp_path)
    _edit_doc(root, "xlsx")
    assert di.main(["--root", str(root)]) == 0
    plan = str(root / di.PLAN_DIR / "plan.json")
    _swap(root, INQ_REL, "status: 下書き, blocks: [FN-002]", "status: 送付済, blocks: [FN-002]")   # 直す INQ-002 の別の欄
    before = (root / INQ_REL).read_bytes()
    assert di.main(["--root", str(root), "--apply", "--plan", plan, "--no-render"]) == 1
    assert "INQ-002" in capsys.readouterr().out and (root / INQ_REL).read_bytes() == before
    assert di.main(["--root", str(root), "--apply", "--plan", plan, "--no-render", "--keep", ACCEPT]) == 0
    assert "返品と交換は受けますか？" in (root / INQ_REL).read_text(encoding="utf-8")
    assert ACCEPT in (root / di.PLAN_DIR / "plan.md").read_text(encoding="utf-8")


@pytest.mark.parametrize("ext", ["pptx", "xlsx", "html"])
def test_コメントや別の項目の直しだけでは止まらない(built, tmp_path, ext):
    """止めるのは、書く項目が変わったときだけ。原本のファイルのどこかが変わっただけでは止めない。"""
    root = fresh_copy(built, tmp_path)
    people_rel = "docs/01-requirements/02-business/stakeholders.yaml"   # 作る文書の全部が作った元に持つ
    (root / people_rel).parent.mkdir(parents=True, exist_ok=True)
    (root / people_rel).write_text("meta: {title: 関係者}\nitems:\n- {id: SH-01, role: 責任者}\n", encoding="utf-8")
    render.render(root, root / "deliverables", office_fit="off")
    _edit_doc(root, ext)
    for rel in (INQ_REL, FR_REL, people_rel):
        p = root / rel
        p.write_text(p.read_text(encoding="utf-8") + "# 後から足したコメント\n", encoding="utf-8")
    assert di.main(["--root", str(root), "--apply", "--no-render"]) == 0


def test_止まった後に文書を置き直して_前の案で適用しても_古い値に戻らない(built, tmp_path, capsys):
    """レビューで見つかった穴: 案の後に作り直した文書を置くと、前の案の「戻す差」が指定なしで書けた。"""
    import openpyxl
    root = fresh_copy(built, tmp_path)
    out, inc = root / "deliverables", root / di.INCOMING
    inc.mkdir(parents=True, exist_ok=True)
    handed = tmp_path / "handed.xlsx"
    shutil.copy(one(out, "DOC-P11", "xlsx"), handed)                       # 人に渡した
    _swap(root, INQ_REL, "締めは月末ですか？", "締めは 25 日ですか？")     # 別の人が原本を直して作り直した
    render.render(root, out, office_fit="off")
    name = one(out, "DOC-P11", "xlsx").name

    def edit(src):
        wb = openpyxl.load_workbook(src)
        next(c for ws in wb.worksheets for row in ws.iter_rows() for c in row if c.value == "返品は受けますか？").value = "返品と交換は受けますか？"
        wb.save(inc / name)

    edit(handed)
    assert di.main(["--root", str(root), "--keep"]) == 0
    saved = tmp_path / "plan-old.json"
    shutil.copy(root / di.PLAN_DIR / "plan.json", saved)
    assert di.main(["--root", str(root), "--apply", "--no-render", "--keep"]) == 1
    edit(one(out, "DOC-P11", "xlsx"))                                      # 案内どおり作り直した文書に直しを移して置き直す
    capsys.readouterr()
    for extra in ([], [ACCEPT]):
        assert di.main(["--root", str(root), "--apply", "--plan", str(saved), "--no-render", "--keep", *extra]) == 1
        assert "置き直され" in capsys.readouterr().out
    text = (root / INQ_REL).read_text(encoding="utf-8")
    assert "締めは 25 日ですか？" in text and "返品と交換" not in text
    assert di.main(["--root", str(root), "--apply", "--no-render", "--keep"]) == 0   # 案を作り直せば指定なしで書ける
    text = (root / INQ_REL).read_text(encoding="utf-8")
    assert "締めは 25 日ですか？" in text and "返品と交換は受けますか？" in text


def test_古い文書は戻すおそれの差を示し_その差を外せば残りは指定なしで書ける(built, tmp_path, capsys):
    root = fresh_copy(built, tmp_path)
    _edit_doc(root, "xlsx")
    _swap(root, INQ_REL, "締めは月末ですか？", "締めは 25 日ですか？")
    assert di.main(["--root", str(root), "--apply", "--no-render"]) == 1
    out = capsys.readouterr().out
    assert "古い値に戻すおそれ" in out and "締めは月末ですか？" in out and "置き直すか、案を作り直す" not in out
    assert "戻すおそれ" in (root / di.PLAN_DIR / "plan.md").read_text(encoding="utf-8")
    path = root / di.PLAN_DIR / "plan.json"
    plan = json.loads(path.read_text(encoding="utf-8"))
    for ch in plan["files"][0]["changes"]:
        if ch["candidates"] and ch["candidates"][0].get("since"):
            ch["status"] = "skip"
    path.write_text(json.dumps(plan, ensure_ascii=False), encoding="utf-8")
    assert di.main(["--root", str(root), "--apply", "--plan", str(path), "--no-render"]) == 0
    text = (root / INQ_REL).read_text(encoding="utf-8")
    assert "締めは 25 日ですか？" in text and "返品と交換は受けますか？" in text


def test_作る文書はどれも作った元の記録を持ち_人が保存し直しても残る(built, tmp_path):
    import openpyxl
    import import_base as IB
    out = built / "deliverables"
    for p in (one(out, "DOC-P11", "xlsx"), one(out, "DOC-P11", "html"), one(out, "DOC-R02", "html"), one(out, "DOC-R02", "pptx")):
        got = IB.read_stamp(p)
        assert got and (INQ_REL in got or FR_REL in got), p.name
        assert IB.item_base(built, got) == got, p.name
    saved = tmp_path / "saved.xlsx"
    openpyxl.load_workbook(one(out, "DOC-P11", "xlsx")).save(saved)
    assert IB.read_stamp(saved) == IB.read_stamp(one(out, "DOC-P11", "xlsx"))


@pytest.mark.parametrize("flag", ["--accept-changed", "--accept", "--appl"])
def test_指定の省略形は受けない(tmp_path, flag):
    with pytest.raises(SystemExit):
        di.main(["--root", str(make(tmp_path)), flag])


@pytest.mark.parametrize("ext", ["xlsx", "docx"])
def test_刻印は文書の説明の注記を消さずに後ろに足す(tmp_path, ext):
    """客先の様式を埋める出力は、説明の欄に出典の注記を書く。刻印で上書きしない。"""
    import import_base as IB
    p, note = tmp_path / f"a.{ext}", "出典: 機能要件\n（{波かっこ} を含む注記）"
    if ext == "xlsx":
        import openpyxl
        wb = openpyxl.Workbook()
        wb.properties.description = note
        wb.save(p)
        read = lambda: openpyxl.load_workbook(p).properties.description   # noqa: E731
    else:
        from docx import Document
        doc = Document()
        doc.core_properties.comments = note
        doc.save(p)
        read = lambda: Document(str(p)).core_properties.comments   # noqa: E731
    base = {"docs/a.yaml": "0123456789abcdef"}
    IB.write_stamp(p, {"docs/old.yaml": "0"})
    IB.write_stamp(p, base)   # 書き直しても注記も刻印も 1 つ
    assert read().startswith(note) and read().count("growthnow-base") == 1 and IB.read_stamp(p) == base


def test_比べてから書くまでの間に保存が入れば_消さずに止める(built, tmp_path, capsys, monkeypatch):
    """比較と書き込みが別の操作だと、間に入った保存が消える。書く直前にもう一度比べる（compare-and-swap）。"""
    import import_base as IB
    root = fresh_copy(built, tmp_path)
    _edit_doc(root, "xlsx")
    require, calls = IB.require, []

    def late(*a):   # 基準の確かめが通った直後に、ほかの人が保存する
        got = require(*a)
        calls.append(1)
        if len(calls) == 1:
            _swap(root, INQ_REL, "締めは月末ですか？", "締めは 25 日ですか？")
        return got

    monkeypatch.setattr(IB, "require", late)
    assert di.main(["--root", str(root), "--apply", "--no-render"]) == 1
    text = (root / INQ_REL).read_text(encoding="utf-8")
    assert "締めは 25 日ですか？" in text and "返品と交換" not in text
    assert "書く直前に変わった" in capsys.readouterr().out


def test_段で分ける前の名前の結合テスト仕様書は_今の内部結合テスト仕様書とそのまま比べる(tmp_path):
    """前の「結合テスト仕様書」（integration-tests.yaml の 1 冊）の名前を見分ける。今の内部結合テスト仕様書も同じ原本の全部のシナリオを
    載せるので、行はずれない（外部 IF で段を振っていた間は、外部結合の行がずれて取り込める差 76 件が出た。2026-12-25 の試し）。"""
    import design_books as B
    catalog = yaml.safe_load(CATALOG.read_text(encoding="utf-8"))
    old = tmp_path / "DOC-T03_結合テスト仕様書.xlsx"
    now = tmp_path / "DOC-T03_内部結合テスト仕様書.xlsx"
    assert [d["id"] for d in di.former_named(catalog, [old, now])] == ["DOC-T03"]
    # 段は原本で決まる（外部結合は external-tests.yaml。2026-12-25 の決め）ので、前の 1 冊と今の内部結合テスト仕様書は同じ
    # integration-tests.yaml の全部のシナリオを載せる。分ける前の形で作り直す道は要らない
    assert not hasattr(di, "before_split") and not hasattr(B, "view_level")
