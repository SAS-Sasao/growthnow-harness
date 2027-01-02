"""方法の台帳の ID（MT-PM-01）を、ほかの ID の形がその中の一部（PM-01・RQ-04）だけ別の ID と読まないこと。

方法の ID は移行の MT-数字 と接頭が同じで、間に英字の分野を挟む。ID の形を見る道具がその中の RQ-04 を要件の ID と読むと、
無い要件を指したと Y3 が出るか、図や文で別の物へのリンクになる。台帳を入れた時点の実測（担当の定義 35 本・方法の頁・
試しの写し、方法の ID 676 か所）では、直す前は 10 の形が一部を拾っていた。
"""
import pathlib
import re

import id_shapes
import pytest

pytestmark = pytest.mark.listing   # 一覧への載せ忘れは push の前に見つける（目印の説明は tests/conftest.py）
PAYLOAD = pathlib.Path(__file__).resolve().parents[2]
def _shapes() -> dict[str, re.Pattern]:
    """id_shapes の全部の形。道具が組み立てて使う文字列の形も、正規表現として読めるものは入れる（新しく足した形も自動で入る）。"""
    out = {}
    for k, v in vars(id_shapes).items():
        if k.startswith("_") or k in ("METHOD_RE", "NOT_IN_METHOD"):
            continue
        if isinstance(v, re.Pattern):
            out[k] = v
        elif isinstance(v, str) and k.isupper():
            try:
                out[k] = re.compile(v)
            except re.error:
                pass
    return out


PATTERNS = _shapes()
AROUND = ("{}", "{} に従う", "（{}）", "@{}", "[{}]", "{}・MT-CI-07", "- {}\n", "`{}`", "方法 {} と")
METHOD_IDS = ("MT-PM-01", "MT-RQ-04", "MT-SC-08", "MT-KZ-05", "MT-ABC-12")


def overlaps(text: str, word: str) -> list[str]:
    """方法の ID の一部だけに当たる読み（丸ごと含む読み、たとえば「ID だけの文字」は一部ではない）。"""
    at = text.index(word)
    span = (at, at + len(word))
    return [f"{k}: {m.group(0)!r}" for k, rx in PATTERNS.items() for m in rx.finditer(text)
            if m.end() > m.start() and m.start() < span[1] and span[0] < m.end() and not (m.start() <= span[0] and m.end() >= span[1])]


@pytest.mark.parametrize("word", METHOD_IDS)
@pytest.mark.parametrize("around", AROUND)
def test_方法の_ID_の一部をほかの形が読まない(word, around):
    assert overlaps(around.format(word), word) == [], "tools/id_shapes.py に足した形は、頭に NOT_IN_METHOD を置く（方法の ID の一部を別の ID と読まない）"


@pytest.mark.parametrize("word", METHOD_IDS)
def test_方法の_ID_は_METHOD_RE_が丸ごと読む(word):
    assert [m.group(0) for m in id_shapes.METHOD_RE.finditer(f"（{word}）と {word} に従う")] == [word, word]


@pytest.mark.parametrize("text,kind", [("MT-001 の移行タスク", "MT-001"), ("移行の MT-12 を見る", "MT-12")])
def test_移行の_MT_数字は今までどおり読み_方法の_ID_と読まない(text, kind):
    assert kind in [m.group(0) for m in id_shapes.FIGURE_RE.finditer(text)]
    assert kind in [m.group(0) for m in id_shapes.BODY_RE.finditer(text)]
    assert id_shapes.METHOD_RE.search(text) is None


def test_方法の_ID_と並んだほかの_ID_は今までどおり読む():
    text = "MT-RQ-04 で RQ-04 と FN-001 を見る"
    assert [m.group(1) for m in id_shapes.REF_RE.finditer(text)] == ["RQ-04", "FN-001"]


def test_振る書式は決めた分野だけ():
    fmt = re.compile(id_shapes.METHOD_FORMAT + "$")
    assert fmt.match("MT-PM-01") and fmt.match("MT-CI-07")
    assert not fmt.match("MT-XX-01") and not fmt.match("MT-PM-1") and not fmt.match("MT-001")


def test_担当の定義と方法の頁で一部を拾わない():
    files = sorted((PAYLOAD / ".claude/agents").glob("*.md")) + [p for p in (PAYLOAD.parent / "docs/methods.md",) if p.exists()]
    found, seen = [], 0
    for f in files:
        text = f.read_text(encoding="utf-8")
        spans = [m.span() for m in id_shapes.METHOD_RE.finditer(text)]
        seen += len(spans)
        for k, rx in PATTERNS.items():
            for m in rx.finditer(text):
                if m.end() > m.start() and any(m.start() < y and x < m.end() and not (m.start() <= x and m.end() >= y) for x, y in spans):
                    found.append(f"{f.name}: {k} {m.group(0)!r}")
    assert found == []
    if (PAYLOAD / "templates/standards/methods.yaml").exists():   # 台帳を入れた後は、担当の定義に方法の ID が並ぶ
        assert seen > 100, "担当の定義の方法の節を読めていない"


def test_全部の形を見ている():
    assert {"REF_RE", "FIGURE_RE", "BODY_RE", "TAG_ID", "ACRONYM_NUMBER", "PREFIX_NUM"} <= set(PATTERNS)
    assert len(PATTERNS) >= 25
