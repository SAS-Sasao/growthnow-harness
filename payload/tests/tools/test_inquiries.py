"""tools/inquiries.py の採番（merge）と両方向の対応（link）。"""
import pathlib
import textwrap

import inquiries
import pytest
import refs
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


def test_振り分けの初期値は_答えがまだで書いていない行にだけ書き_人の値は上書きしない(tmp_path, capsys):
    root = make(tmp_path, {
        R + "shared/inquiries.yaml": """
            # 頭のコメントは残る
            items:
              - {id: INQ-001, question: 締めは？, stage: 要件, status: 下書き}
              - id: INQ-002
                question: 端数は？
                kind: 不明確
                stage: 設計
                status: 送付済み
              - {id: INQ-003, question: 抜けは？, kind: 抜け, stage: 設計, status: 下書き, answer_by: 内部}
              - {id: INQ-004, question: 済みの問い, stage: 要件, status: 反映済み}
              - {id: INQ-005, question: 人が決めた, stage: 要件, status: 下書き, needed_by: 提案, answer_by: 顧客}
        """,
    })
    p = root / R / "shared/inquiries.yaml"
    before = p.read_text(encoding="utf-8")
    assert inquiries.triage(root, apply=False) == 0
    out = capsys.readouterr().out
    assert p.read_text(encoding="utf-8") == before and "INQ-001" in out and "INQ-004" not in out and "INQ-005" not in out
    assert inquiries.triage(root, apply=True) == 0
    rows = {r["id"]: r for r in yaml.safe_load(p.read_text(encoding="utf-8"))["items"]}
    assert (rows["INQ-001"]["needed_by"], rows["INQ-001"]["answer_by"]) == ("要件定義", "顧客")
    assert (rows["INQ-002"]["needed_by"], rows["INQ-002"]["answer_by"]) == ("設計", "顧客")
    assert (rows["INQ-003"]["needed_by"], rows["INQ-003"]["answer_by"]) == ("要件定義", "内部")   # 書いた answer_by は残る
    assert "needed_by" not in rows["INQ-004"] and rows["INQ-005"]["needed_by"] == "提案"
    assert "# 頭のコメントは残る" in p.read_text(encoding="utf-8")
    assert inquiries.triage(root, apply=True) == 0 and "0 件" in capsys.readouterr().out


def test_内部の問合せの_ID_は社内確認中にし_範囲の中のものも直す():
    hide = lambda t: inquiries.hide_ids(t, {5, 117})   # noqa: E731
    assert hide("扱いは INQ-005 で確かめる") == "扱いは 社内確認中 で確かめる"
    assert hide("INQ-004・INQ-005・INQ-006") == "INQ-004・社内確認中・INQ-006"
    assert hide("INQ-115〜119 を参照") == "INQ-115・INQ-116・INQ-118・INQ-119・社内確認中 を参照"
    assert hide("INQ-005、INQ-117") == "社内確認中"
    assert hide("INQ-0050 と INQ-050 と XINQ-005") == "INQ-0050 と INQ-050 と XINQ-005"
    assert inquiries.mentions('title="INQ-004・INQ-005" と INQ-116〜118', {5, 117}) == ["INQ-005", "INQ-117"]
    assert hide('<a class="ref" href="#id-INQ-005" title="x">No.5</a>・<a class="ref" href="#id-INQ-006">No.6</a>') == \
        '社内確認中・<a class="ref" href="#id-INQ-006">No.6</a>'


def test_内部の問合せの参照は番号もリンクも出さない(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "inquiries.yaml").write_text(
        "meta: {renders_to: [{doc: DOC-P11, part: '1'}]}\nitems:\n  - {id: INQ-001, answer_by: 顧客}\n  - {id: INQ-002, answer_by: 内部}\n",
        encoding="utf-8")
    ref = refs.Refs(tmp_path, {"documents": [{"id": "DOC-P11", "name": "問合せ一覧", "formats": ["html"], "parts": [1]}]})
    ids = ["INQ-001", "INQ-002"]
    assert ref.in_list("INQ-002") and ref.is_ref("INQ-002")
    assert ref.slide_text(ids) == "問合せ一覧 No.1・社内確認中"
    out = ref.html(ids)
    assert "INQ-002" not in out and "No.2" not in out and "社内確認中" in out and "No.1" in out


@pytest.mark.parametrize("pad", ["", "  "])
def test_link_は今ある並びの字下げにそろえて足す(tmp_path, pad):
    """merge が書く行は「- 」がキーと同じ字下げになる。深く足すと前の値につながって 1 つの文字列になる。"""
    p = tmp_path / "a.yaml"
    p.write_text(f"items:\n  - id: INQ-003\n    question: q\n    blocks:\n    {pad}- FN-001\n    {pad}- FN-002   # 後から\n    stage: 要件\n",
                 encoding="utf-8")
    assert inquiries.add_ref(p, "INQ-003", "blocks", "FN-003")
    assert yaml.safe_load(p.read_text(encoding="utf-8"))["items"][0]["blocks"] == ["FN-001", "FN-002", "FN-003"]
    assert f"\n    {pad}- FN-003\n    stage: 要件\n" in p.read_text(encoding="utf-8")
    assert not inquiries.add_ref(p, "INQ-003", "blocks", "FN-002")     # 注記が付いた値も、もうある


def test_link_は_merge_が書いた行の並びにも足せる(tmp_path):
    root = make(tmp_path, {
        R + "shared/inquiries.yaml": "items:\n",
        R + "shared/candidates/fr-analyst.yaml": "items:\n  - {id: C-FR-01, question: 締めは？, blocks: [FN-001], stage: 要件}\n",
        R + "03-system/functional-requirements.yaml": """
            items:
              - id: FN-001
                name: 請求を締める
                inquiry: [C-FR-01]
              - id: FN-002
                name: 端数を丸める
                inquiry: [C-FR-01]
        """,
    })
    assert inquiries.merge(root, dry=False) == 0 and inquiries.link(root, dry=False) == 0
    inq = yaml.safe_load((root / R / "shared/inquiries.yaml").read_text(encoding="utf-8"))["items"]
    assert inq[0]["blocks"] == ["FN-001", "FN-002"]


@pytest.mark.parametrize("empty", ["items: []\n", "items: []   \n\n", "# 注記\nitems: []\n"])
def test_merge_は原本の行が空の並びでも足せる(tmp_path, empty):
    """「items: []」の後の改行が消えると、足す行が items: の同じ行につながって落ちる。"""
    root = make(tmp_path, {
        R + "shared/candidates/fr-analyst.yaml": "items:\n  - {id: C-FR-01, question: 締めは？, blocks: [], stage: 要件}\n",
    })
    (root / R / "shared/inquiries.yaml").write_text(empty, encoding="utf-8")
    assert inquiries.merge(root, dry=False) == 0
    text = (root / R / "shared/inquiries.yaml").read_text(encoding="utf-8")
    assert [i["id"] for i in yaml.safe_load(text)["items"]] == ["INQ-001"]
    assert text.startswith("# 注記\n") == empty.startswith("# 注記")
