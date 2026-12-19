"""tools/inquiries.py の採番（merge）と両方向の対応（link）。"""
import pathlib
import textwrap

import inquiries
import spec_check
import yaml

ROOT = pathlib.Path(__file__).resolve().parents[2]
R = "docs/01-requirements/"


def make(tmp: pathlib.Path, files: dict[str, str]) -> pathlib.Path:
    (tmp / "project.yaml").write_text("project: {name: t, business: main}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    (tmp / "docs/documents.yaml").write_text((ROOT / "docs/documents.yaml").read_text(encoding="utf-8"), encoding="utf-8")
    for rel, body in files.items():
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body).lstrip(), encoding="utf-8")
    return tmp


def test_候補に番号を振り参照を置き換えて候補を消す(tmp_path):
    root = make(tmp_path, {
        R + "shared/inquiries.yaml": "items:\n  - {id: INQ-004, question: 既存の問い？, blocks: [], stage: 要件, status: 下書き}\n",
        R + "shared/candidates/fr-analyst.yaml": """
            items:
              - {id: C-FR-01, question: 締めは何日か？, blocks: [FN-001], stage: 要件}
              - {id: C-FR-02, question: 端数はどうするか？, blocks: [FN-001], stage: 設計}
        """,
        R + "03-system/functional-requirements.yaml": """
            items:
              - id: FN-001
                name: 請求を締める
                inquiry: [C-FR-01, C-FR-02]
        """,
    })
    assert inquiries.merge(root, dry=False) == 0
    inq = yaml.safe_load((root / R / "shared/inquiries.yaml").read_text(encoding="utf-8"))["items"]
    assert [i["id"] for i in inq] == ["INQ-004", "INQ-005", "INQ-006"]
    assert inq[1]["from_candidate"] == "C-FR-01" and inq[1]["status"] == "下書き"
    fn = (root / R / "03-system/functional-requirements.yaml").read_text(encoding="utf-8")
    assert "INQ-005, INQ-006" in fn and "C-FR" not in fn
    assert not list((root / R / "shared/candidates").glob("*.yaml"))


def test_両方向にそろえる_1行と複数行のどちらにも足す(tmp_path):
    root = make(tmp_path, {
        R + "shared/inquiries.yaml": """
            items:
              - {id: INQ-001, question: 締めは何日か？, blocks: [FN-001], stage: 要件, status: 下書き}
              - id: INQ-002
                question: 端数は？
                blocks: []
                stage: 設計
                status: 下書き
        """,
        R + "03-system/functional-requirements.yaml": """
            items:
              - id: FN-001
                name: 請求を締める
              - {id: FN-002, name: 端数を丸める, inquiry: INQ-002}
        """,
    })
    rep = spec_check.run(root, None, False)
    assert any(i["code"] == "B1" for i in rep.items)
    assert inquiries.link(root, dry=False) == 0
    rep = spec_check.run(root, None, False)
    assert not any(i["code"] == "B1" for i in rep.items)
    fn = yaml.safe_load((root / R / "03-system/functional-requirements.yaml").read_text(encoding="utf-8"))["items"]
    assert fn[0]["inquiry"] == ["INQ-001"]
    inq = yaml.safe_load((root / R / "shared/inquiries.yaml").read_text(encoding="utf-8"))["items"]
    assert inq[1]["blocks"] == ["FN-002"]
    assert inquiries.link(root, dry=False) == 0   # 2 回目は何も足さない
