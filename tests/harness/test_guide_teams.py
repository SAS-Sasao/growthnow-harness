"""チームの頁 7 つの形。先頭の表から場面を選び、書いてある物をそのまま打てて、場面の終わりから表へ戻れる。"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
SKILLS = {p.parent.name: p for d in ("payload", "payload-infra", ".") for p in sorted((ROOT / d / ".claude/skills").glob("*/SKILL.md"))}
INTO_MAIN = "(./guide-pj.md#s-手で直したファイルを-main-に入れる)"   # 人が直したファイルを main に入れる手順は、ここだけに書く
WRITES = re.compile(r"(?m)^uv run python tools/\S+ [^\n]*(--(write|apply|record|init)\b|\b(set|apply|propose|merge|approve|init)\b)")   # 原本や台帳に書くコマンド
PAGES = ["guide-pj", "guide-req", "guide-design", "guide-build", "guide-infra", "guide-migration", "guide-lead"]
BACK = '<a href="#s-場面から探す">場面から探すへ戻る</a></p>'


def section(text: str, title: str) -> str:
    assert f"\n## {title}\n" in text, title
    return text.split(f"\n## {title}\n", 1)[1].split("\n## ", 1)[0]


def scenes(page: str) -> list[tuple[str, str]]:
    """頁の中の場面（見出し, 畳んだ補足を除いた本文）。"""
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    parts = re.split(r"(?m)^#{2,3} (.+)$", text)[1:]
    return [(title, re.sub(r"(?s)<details.*?</details>", "", body)) for title, body in zip(parts[::2], parts[1::2]) if 'class="scene"' in body]


def steps(body: str) -> list[tuple[str, str]]:
    """番号つきの手順（題, 中身）。"""
    parts = re.split(r"(?m)^\*\*\d+\. (.+?)\*\*$", body)[1:]
    return list(zip(parts[::2], parts[1::2]))


def typed(body: str) -> list[str]:
    """Claude Code に打つ枠の中の行。"""
    return [ln.strip() for frame in re.findall(r"(?ms)^```claude[^\n]*\n(.*?)^```", body) for ln in frame.splitlines() if ln.strip()]


def makes_pr(line: str) -> bool:
    """打つと PR ができるか。Skill の手順に PR を作る行（pr-create）があるかで見る。「進めて」は案件リードがチームを呼ぶ。"""
    if line == "進めて":
        return True
    m = re.match(r"/([\w-]+)", line)
    return bool(m) and any("pr-create" in f.read_text(encoding="utf-8") for f in SKILLS[m[1]].parent.rglob("*.md"))


def rows(text: str) -> list[list[str]]:
    lines = [ln for ln in section(text, "場面から探す").splitlines() if ln.startswith("|")]
    assert lines[0] == "| 今の場面 | 打つ物 | 終わると |"
    return [[c.strip() for c in ln.strip("|").split("|")] for ln in lines[2:]]


@pytest.mark.parametrize("page", PAGES)
def test_場面の表は_先頭の要点の次にあり_場面ごとに飛び先がある(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    assert re.findall(r"(?m)^## (.+)$", text)[0] == "場面から探す"
    assert 1 <= len(re.findall(r"(?m)^- \*\*", text.split("\n## ", 1)[0])) <= 3   # 要点は 3 つまで
    assert len(rows(text)) >= 3
    assert [r[0] for r in rows(text) if not re.match(r"\[[^\]]+\]\((#s-|\./[\w-]+\.md#s-)[^)]+\)", r[0])] == []


@pytest.mark.parametrize("page", PAGES)
def test_打つ物は_そのまま打てる(page):
    """道具の名前だけ（tailor.py など）では打てない。/ で始まる Skill・ターミナルのコマンド・話す言葉・画面の操作のどれかで書く。"""
    for r in rows((DOCS / f"{page}.md").read_text(encoding="utf-8")):
        codes = re.findall(r"`([^`]+)`", r[1])
        assert codes or "「" in r[1] or "GitHub" in r[1] or "開く" in r[1], r
        assert [c for c in codes if re.match(r"(tools/)?\w+\.py\b", c)] == [], r


@pytest.mark.parametrize("page", PAGES)
def test_頁の中の場面は_終わりから表へ戻れる(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    found = re.split(r'<p class="scene" markdown="1">', text)[1:]
    assert found
    for scene in found:
        assert BACK in re.split(r"(?m)^#{2,3} ", scene)[0], scene[:40]


@pytest.mark.parametrize("page", PAGES)
def test_打つ_Skill_と引数は_実物にある(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    lines = typed(text) + [c for r in rows(text) for c in re.findall(r"`(/[^`]+)`", r[1])]
    for line in (x for x in lines if x.startswith("/")):
        name = re.match(r"/([\w-]+)", line)[1]
        assert name in SKILLS, line
        hint = re.search(r"(?m)^argument-hint: (.*)$", SKILLS[name].read_text(encoding="utf-8"))
        for option, value in re.findall(r"(--[\w-]+)(?: ([^\s-][^\s]*))?", line):
            assert hint and option in hint[1], line
            choices = re.search(re.escape(option) + r" ([^\]\s]*\|[^\]\s]*)", hint[1])
            assert not choices or value in choices[1].split("|"), line


@pytest.mark.parametrize("page", PAGES)
def test_PR_ができる物を打つ場面には_その後にマージする手がある(page):
    """Skill は最新の main から枝を切る。マージしないまま次の場面へ進むと、作った原本が無い所から始まる。"""
    for title, body in scenes(page):
        made = [i for i, (_, text) in enumerate(steps(body)) if any(makes_pr(x) for x in typed(text))]
        merged = [i for i, (head, _) in enumerate(steps(body)) if "マージ" in head]
        assert not made or (merged and merged[-1] > made[-1]), title


@pytest.mark.parametrize("page", PAGES)
def test_人がファイルを直す手には_main_に入れる手順へのリンクがある(page):
    """直しただけでは、次に打つチームが作業中の変更で止まる。権限やデプロイ先は、main に入るまで効かない。"""
    for title, body in scenes(page):
        hands = steps(body)
        for i, (head, text) in enumerate(hands):
            by_hand = re.search(r"`[\w./-]+\.yaml`|`run\.deploy`", head) or WRITES.search(text)
            assert not by_hand or any(INTO_MAIN in later for _, later in hands[i:]), f"{title}: {head}"   # その手か、後の手


@pytest.mark.parametrize("page", PAGES)
def test_外へ出す設定に切り替える前に_承認する人と足りない物を確かめる(page):
    """承認する人の設定より先に run.deploy を変えると、承認を待たずに反映できる。並びを持つのは実行手順書で、頁はその場面へリンクする。"""
    for title, body in scenes(page):
        if "run.deploy" in body:
            at = body.index("run.deploy")
            assert "publish_keys.py" in body[:at] and "承認する人" in body[:at], title
            assert "(./runbook.md#s-特定の機能を実装して-テストする)" in body[:at], title


def test_設計の頁の場面は_承認の検査と記録の前にマージさせない():
    for title, body in scenes("guide-design"):
        heads = [h for h, _ in steps(body)]
        if any("マージ" in h for h in heads):
            assert "まだマージしない" in body, title
            assert body.index("まだマージしない") < body.index("(./runbook.md#s-設計を承認して-仕様書を凍結する)"), title
            assert next(h for h in heads if "マージ" in h).startswith("承認の検査と記録をしてから"), title


def test_インフラの場面は_反映が動く条件の変数を_初めの手で登録させる():
    """変数が無い環境の job は、エラーを出さずに飛ばされる。PoC でも AWS でも同じ。"""
    flow = (ROOT / "payload-infra/.github/workflows/infra-apply.yml").read_text(encoding="utf-8")
    names = {n for cond in re.findall(r"(?m)^    if: (.+)$", flow) for n in re.findall(r"vars\.(\w+)", cond)}
    body = dict(scenes("guide-infra"))["インフラ（インフラのリポジトリ）"]
    head, text = steps(body)[0]
    assert "secret と変数" in head and "AWS" not in head
    assert names and [n for n in sorted(names) if n not in text] == []
    order = [h for h, _ in steps(body)]
    told = next(i for i, h in enumerate(order) if "反映が終わった" in h)
    assert next(i for i, h in enumerate(order) if h.startswith("反映する")) < told < next(i for i, h in enumerate(order) if "環境の記録" in h)


@pytest.mark.parametrize("page", ["guide-build", "guide-infra"])
def test_本番へ出す決めには_承認する人の設定が条件だと書く(page):
    lines = [ln for ln in section((DOCS / f"{page}.md").read_text(encoding="utf-8"), "人が決めること").splitlines() if "本番" in ln]
    assert lines and all("承認する人を設定" in ln for ln in lines)


@pytest.mark.parametrize("page", PAGES)
def test_原本に書くコマンドの補足と表には_main_に入れる手順へのリンクがある(page):
    """畳んだ補足のコマンドも、打つと作業中の変更になる。"""
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    notes = [b for b in re.findall(r"(?s)<details.*?</details>", text) if WRITES.search(b)]
    lines = [ln for ln in text.splitlines() if ln.startswith("|") and WRITES.search("\n".join(re.findall(r"`(uv run python [^`]+)`", ln)))]
    assert [re.search(r"<summary>(.*?)</summary>", b)[1] for b in notes if INTO_MAIN not in b] + [ln for ln in lines if INTO_MAIN not in ln] == []
