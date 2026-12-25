"""Y2 同じファイルの中の番号の重なり: 検査の文だけで直せるように、何行目に何回あるかと直し方を出す。"""
import pathlib
import textwrap

import pytest
import spec_check

FN = "docs/02-design/01-functions/functions.yaml"
REQ_FN = "docs/01-requirements/03-system/functional-requirements.yaml"
UT = "specs/unit/sales/a.yaml"


def y2(root, files):
    (root / "project.yaml").write_text("project: {name: x}\n", encoding="utf-8")
    for rel, body in files.items():
        p = root / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(textwrap.dedent(body), encoding="utf-8")
    rep = spec_check.Report()
    spec_check.Repo(root, rep)
    return [(i["where"], i["msg"]) for i in rep.errors if i["code"] == "Y2"]


def test_何行目に何回あるかと_直し方を出す(tmp_path):
    [(where, msg)] = y2(tmp_path, {UT: """\
        items:
          - id: UT-001
            expected: a
          - {id: UT-002, expected: a}
          # 書き足した行
          - expected: b
            id: UT-001
          - {id: UT-001, expected: c}
        """})
    assert where == UT
    assert "UT-001 が同じファイルの中に 3 回ある（2・7・8 行目）" in msg
    assert "使っていない番号に付け直す" in msg and "確定したテストの名前にある番号は変えない" in msg


def test_番号でない所にある同じ文字と_子の_id_の行は数えない(tmp_path):
    [(_, msg)] = y2(tmp_path, {UT: """\
        meta: {title: UT-001}
        items:
          - {id: UT-001, input: {id: UT-001}}
          - {id: UT-001, note: UT-001}
        """})
    assert "2 回ある（3・4 行目）" in msg


def test_items_と_processes_にまたがる重なりは_両方の行を出す(tmp_path):
    rel = "docs/01-requirements/02-business/business-requirements.yaml"
    [(where, msg)] = y2(tmp_path, {rel: "processes:\n  - {id: BR-001, name: a}\nitems:\n  - {id: BR-001, name: b}\n"})
    assert where == rel and "2 回ある（2・4 行目）" in msg


def test_API_はフォルダからのパスと_x_id_の行を出す(tmp_path):
    rel = "specs/design/main/openapi.yaml"
    [(where, msg)] = y2(tmp_path, {rel: """\
        openapi: 3.0.0
        paths:
          /a:
            get: {x-id: API-001}
            post:
              summary: b
              x-id: API-001
        """})
    assert where == rel and "API-001 が同じファイルの中に 2 回ある（4・7 行目）" in msg


@pytest.mark.parametrize("name", ["01-functions/functions.yaml", "00-architecture/tech-stack.yaml", "00-architecture/architecture.yaml"])
def test_要件の行を広げるファイルの中の重なりも言う(tmp_path, name):
    rel = f"docs/02-design/{name}"
    got = y2(tmp_path, {REQ_FN: "items:\n  - {id: FN-001, name: a}\n",
                        rel: "items:\n  - {id: FN-001}\n  - {id: FN-001}\n  - {id: FN-009}\n  - {id: FN-009}\n"})
    assert [w for w, _ in got] == [rel, rel]
    assert "FN-001 が同じファイルの中に 2 回ある（2・3 行目）" in got[0][1]
    assert "FN-009 が同じファイルの中に 2 回ある（4・5 行目）" in got[1][1]


def test_要件の行を_1_回ずつ広げるのは誤りでない(tmp_path):
    assert y2(tmp_path, {REQ_FN: "items:\n  - {id: FN-001, name: a}\n", FN: "items:\n  - {id: FN-001}\n  - {id: FN-002}\n"}) == []


def test_付け直した番号を指している所も直すと書く(tmp_path):
    [(_, msg)] = y2(tmp_path, {UT: "items:\n  - {id: UT-001}\n  - {id: UT-001}\n"})
    assert "指している所（ほかの原本・feature のタグ）も直す" in msg


def test_重なりが増えても_ファイルを読む回数は増えない(tmp_path, monkeypatch):
    reads = []
    read = pathlib.Path.read_text
    monkeypatch.setattr(pathlib.Path, "read_text", lambda p, *a, **k: reads.append(p.name) or read(p, *a, **k))
    counts = []
    for n in (1, 30):
        reads.clear()
        rows = "".join(f"  - {{id: UT-{i:03d}}}\n" for i in range(1, n + 1))
        root = tmp_path / str(n)
        root.mkdir()
        assert len(y2(root, {UT: "items:\n" + rows * 2})) == n
        counts.append(reads.count("a.yaml"))
    assert counts[0] == counts[1]
