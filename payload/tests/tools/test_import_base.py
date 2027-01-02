"""原本に書き戻す道具の、取り込みの前の共通の確かめ（tools/import_base.py。backlog 185）。"""
from __future__ import annotations

import json
import os
import pathlib
import re
import subprocess
import sys

import pytest

import import_base as IB

ROOT = pathlib.Path(__file__).resolve().parents[2]
ACCEPT = "--accept-changed-base"


def test_項目の指紋は_コメントや並びや別の項目の直しでは変わらない(tmp_path):
    p = tmp_path / "a.yaml"
    p.write_text("meta: {title: x}\nitems:\n- {id: A-1, name: あ}\n- {id: A-2, name: い}\n", encoding="utf-8")
    base = IB.item_base(tmp_path, ["a.yaml"])
    assert "A-1" not in json.dumps(base)                                                 # 番号は客先に渡る文書に書かない
    p.write_text("# 注記\nmeta: {title: y}\nitems:\n- id: A-2\n  name: い2\n- {name: あ, id: A-1}\n", encoding="utf-8")
    assert IB.differences(tmp_path, base, [("a.yaml", "items/A-1")]) == []
    assert "items/A-2" in IB.differences(tmp_path, base, [("a.yaml", "items/A-2")])[0]
    assert IB.changed_items(tmp_path, base) == ["a.yaml:items/A-2"]
    assert IB.differences(tmp_path, base, [("b.yaml", "items/A-1")])                    # 記録に無い書き先
    assert IB.differences(tmp_path, None, []) and IB.differences(tmp_path, {}, [])       # 記録が無い
    (tmp_path / "c.yaml").write_text("items:\n- {id: A-1, on: x, name: あ, 1: y}\n", encoding="utf-8")   # 文字のキーと番号のキーが混ざる
    assert IB.item_base(tmp_path, ["c.yaml"])["c.yaml"]
    deep = {"paths": {"/a": {"get": {"responses": {"200": {"x": 1}}, "parameters": [{"name": "q"}]}}}}
    (tmp_path / "d.yaml").write_text(json.dumps(deep), encoding="utf-8")   # 深い定義は 3 段で 1 項目
    assert len(IB.item_base(tmp_path, ["d.yaml"])["d.yaml"]) == 1
    assert IB.item_key(deep, ("paths", "/a", "get", "responses", "200", "x")) == "paths//a/get"
    data = {"items": [{"id": "A-1", "tags": ["x"]}], "system": {"name": "n"}}
    assert IB.item_key(data, ("items", 0, "tags", 0)) == "items/A-1" and IB.item_key(data, ("system", "name")) == "system/name"


# ---------------------------------------------------------------- 原本に書き戻す道具は、共通の確かめを通る
READS_RETURNED = re.compile(r"load_workbook\(|Presentation\(|Document\(|\bINCOMING\b|plan\.json")   # 人が持ち帰るもの・案を読む
WRITES = re.compile(r"\.write_text\(|\.write_bytes\(|\bswap\(|open\([^)]*[\"']w")
EXEMPT = {   # 持ち帰ったファイルを読んで書くが、共通の確かめを呼ばないもの。理由を書く
    "import_base.py": "共通の確かめそのもの",
    "blank_templates.py": "空の見本を作るだけで、原本に書き戻さない",
    "deliverable_paths.py": "持ち帰ったファイルは読まない（INCOMING は受け口の場所の定義だけ）。書くのは移し替えの記録と、案件の文書の中の前のパスの書き換え（refs --apply）",
    "visual_check.py": "生成物を読んで out/ に報告を書くだけで、原本に書かない",
    "wbs_sync.py": "Excel に持つ取込の基準と欄ごとに突き合わせ、衝突は人が選ぶ（自前の基準の確かめ）",
    "kickoff.py": "生成物（deliverables/ の Excel・PowerPoint）を読むのは社内の値の混入の検査だけ。書くのは init の空の見本（原本が無いときだけ）で、持ち帰ったファイルから原本に書き戻さない",
    "review_sheet.py": "未対応（backlog 300）。前の台帳を中身で比べずに入れ替える。別の作り直しとぶつかるので後で直す",
}


def test_計画の行に変わらない印を振っても_作った時の原本の記録は変わらない(tmp_path):
    rel = "docs/01-requirements/04-plan/plan.yaml"
    p = tmp_path / rel
    p.parent.mkdir(parents=True)
    body = "master_schedule:\n  phases:\n    - {id: PH-1, name: 設計%s}\nwbs:\n  items:\n    - {task: %s%s}\n"
    got = []
    for values in (("", "画面", ""), (", uid: p-0a1b2c3d", "画面", ", uid: w-0a1b2c3d"), ("", "帳票", "")):
        p.write_text(body % values, encoding="utf-8")
        IB._CACHE.clear()
        got.append(IB.item_base(tmp_path, [rel]))
    assert got[0] == got[1] != got[2]


def test_持ち帰ったファイルから書く道具は_共通の確かめを呼ぶか_除く理由がある():
    hits, without = set(), []
    for p in sorted((ROOT / "tools").glob("*.py")):
        text = p.read_text(encoding="utf-8")
        if READS_RETURNED.search(text) and WRITES.search(text):
            hits.add(p.name)
            if p.name not in EXEMPT and not re.search(r"^\s*import import_base\b", text, re.M):
                without.append(p.name)
    assert without == [], "原本に書き戻すなら tools/import_base.py を使う。書き戻さないなら EXEMPT に理由を書く"
    assert set(EXEMPT) <= hits, "当たらなくなった除外は消す"


# ---------------------------------------------------------------- 案件リードに任せている間は、上書きの指定を道具が断る
PY = sys.executable
# 守りの文字の照合を通った 8 つの形（引用符・変数・展開）。道具が受け取る引数はどれも ACCEPT になる
FORMS = [
    '{t} "--accept-changed-base"',
    "{t} '--accept-changed-base'",
    "A=--accept-changed-base; {t} $A",
    "{t} --accept-changed-ba{{se,se}}",
    "{t} --accept-changed-bas\\e",
    "echo --accept-changed-base | xargs {t}",
    "{t} --accept-changed${{IFS:0:0}}-base",
    "{t} $(printf -- '--accept-changed-base')",
]
REFUSED = "案件リードに任せている間は打てない"


def sh(command: str, lead: bool):
    env = {k: v for k, v in os.environ.items() if not k.startswith("GROWTHNOW_")}
    if lead:
        env["GROWTHNOW_LEAD"] = "1"
    return subprocess.run(["bash", "-c", command + "; exit $?"], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)


def under_lead() -> bool:
    r = sh(f"{PY} -c 'import sys; sys.path.insert(0, \"tools\"); import lead_authority as L, pathlib; print(L.unattended(pathlib.Path(\".\")))'", False)
    return "True" in r.stdout


@pytest.mark.parametrize("form", FORMS)
@pytest.mark.parametrize("tool", ["intake.py", "doc_import.py"])
def test_引用符や変数で包んでも_任せている間は指定を受けない(tmp_path, form, tool):
    r = sh(form.format(t=f"{PY} tools/{tool} --root {tmp_path} --apply"), lead=True)
    assert r.returncode != 0 and REFUSED in r.stdout + r.stderr, (r.stdout, r.stderr)


@pytest.mark.parametrize("command", [
    "tools/doc_import.py --apply --accept-changed-base",
    "tools/intake.py --apply --accept-changed-base",
    "tools/runbook_sheet.py pull --from x.xlsx --accept-changed-base",
    "tools/phase_close.py approve PH-1 --by x",
    "tools/tailor.py set DOC-P01 make=true",
    "tools/tailor.py init --force",
    "tools/estimate.py rates set PM 100",
    "tools/wbs_sync.py --apply --accept-unverified-base",
    "tools/wbs_sync.py --apply --apply-deletes",
    "tools/wbs_sync.py --apply --prefer excel",
    "tools/wbs_sync.py --apply --choose 1=excel",
])
def test_人が決める指定は_環境変数を外しても_印のファイルでも断る(tmp_path, command):
    name, rest = command.split(" ", 1)
    run = f"{PY} {name} --root {tmp_path} {rest}"
    for line, lead in ((run, True), (f"env -u GROWTHNOW_LEAD {run}", True)):
        r = sh(line, lead)
        assert r.returncode != 0 and REFUSED in r.stdout + r.stderr, (line, r.stdout, r.stderr)
    if under_lead():
        pytest.skip("このテスト自体を案件リードが回している")
    assert REFUSED not in (lambda r: r.stdout + r.stderr)(sh(run, lead=False))   # 人がいるときは指定を理由に断らない
    mark = tmp_path / ".claude/state/lead/active"
    mark.parent.mkdir(parents=True)
    mark.write_text("", encoding="utf-8")
    assert REFUSED in (lambda r: r.stdout + r.stderr)(sh(run, lead=False))


def test_刻印を書いた本は_openpyxl_で保存し直しても_Excel_が読めない属性が付かない(tmp_path):
    """説明の欄が改行で始まると、openpyxl が xml:space を付け、本物の Excel がその本を開けなくなる（backlog 641）。"""
    import zipfile

    import openpyxl
    p = tmp_path / "a.xlsx"
    openpyxl.Workbook().save(p)
    base = {"docs/a.yaml#X-1": "0123456789abcdef"}
    IB.write_stamp(p, base)
    IB.write_stamp(p, base)   # 書き直しても注記の行は増えない
    text = openpyxl.load_workbook(p).properties.description
    assert text == text.strip() and text.count(IB.KEY) == 1 and IB.read_stamp(p) == base
    again = tmp_path / "b.xlsx"
    openpyxl.load_workbook(p).save(again)
    assert "xml:space" not in zipfile.ZipFile(again).read("docProps/core.xml").decode("utf-8") and IB.read_stamp(again) == base
    assert len(text.split("\n")) == 2
