"""手引きの「hooks の一覧」が、配る物の settings.json と 1 本ずつ同じ。図の外の表は、直した人が気づかないまま古くなるので、ここで止める。"""
import ast
import json
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/guide-ops.md"


def wired(payload: str) -> dict[str, set[str]]:
    """hook の名前 → 動く時の名前（settings.json に書いてある物だけ）。"""
    out: dict[str, set[str]] = {}
    for event, groups in json.loads((ROOT / payload / ".claude/settings.json").read_text())["hooks"].items():
        for group in groups:
            for hook in group["hooks"]:
                for name in re.findall(r"hooks/run\.sh (\w+)\.py", hook["command"]):
                    out.setdefault(name, set()).add(event)
    assert out, f"{payload} の settings.json から hooks を 1 本も読めない"
    return out


def table() -> dict[str, list[str]]:
    """hook の名前 → 表の行の欄。"""
    text = PAGE.read_text()
    assert "\n## hooks の一覧\n" in text, "guide-ops.md に「hooks の一覧」の節が無い"
    section = text.split("\n## hooks の一覧\n", 1)[1].split("\n## ", 1)[0]
    rows = [[c.strip() for c in line.strip("|").split("|")] for line in section.splitlines() if line.startswith("| `")]
    return {r[0].strip("`"): r for r in rows}


def test_表の_hooks_は_配る物と同じ():
    assert set(table()) == set(wired("payload")) | set(wired("payload-infra"))


@pytest.mark.parametrize(("payload", "column"), [("payload", 3), ("payload-infra", 4)])
def test_どちらのリポジトリに入るかの印が_配る物と同じ(payload, column):
    assert {n for n, r in table().items() if r[column] == "○"} == set(wired(payload))


def test_動く時の名前が_配る物と同じ():
    app, infra = wired("payload"), wired("payload-infra")
    for name, row in table().items():
        assert set(re.findall(r"`(\w+)`", row[1])) == app.get(name, set()) | infra.get(name, set()), name


def source(name: str) -> str:
    path = next(p for d in ("payload", "payload-infra") if (p := ROOT / d / ".claude/hooks" / f"{name}.py").exists())
    return path.read_text(encoding="utf-8")


def test_止める_hook_だけ_すること_が太字で始まる():
    """太字は「止める・終わらせない・完了にしない」。止めない物を止めると書くと、守りがあると取り違える。"""
    for name, row in table().items():
        stops = re.search(r"\bdeny\(|exit\(2\)|[\"']block[\"']", source(name)) is not None
        assert row[2].startswith("**") == stops, name


def test_すること_は_その_hook_の頭の説明にいちばん近い():
    """行の取り違えと、別の物の説明を止める。言い回しの違いは見ない。"""
    def pairs(text: str) -> set[str]:
        words = re.findall(r"[一-龥ァ-ヶー]{2,}|[A-Za-z]{3,}", text)
        return {w[i:i + 2].lower() for w in words for i in range(len(w) - 1)}

    heads = {n: pairs(ast.get_docstring(ast.parse(source(n))).split("—", 1)[1]) for n in table()}
    for name, row in table().items():
        does = pairs(row[2])
        score = {n: len(does & h) / len(does) for n, h in heads.items()}
        assert max(score, key=score.get) == name and score[name] >= 0.4, (name, score)
