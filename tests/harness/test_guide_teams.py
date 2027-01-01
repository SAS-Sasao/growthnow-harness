"""チームの頁 7 つの形。先頭の表から場面を選び、書いてある物をそのまま打てて、場面の終わりから表へ戻れる。"""
import pathlib
import re

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
DOCS = ROOT / "docs"
SKILLS = {p.parent.name: p for d in ("payload", "payload-infra", ".") for p in sorted((ROOT / d / ".claude/skills").glob("*/SKILL.md"))}
APPROVER = r"承認(?:する人|者)"   # どちらの書き方でもよい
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
        assert not made or (merged and merged[-1] > made[-1]), f"{title}: PR を作る物を打つ手の後に、題に「マージ」と書いた手を置く"


@pytest.mark.parametrize("page", PAGES)
def test_人がファイルを直す手には_main_に入れる手順へのリンクがある(page):
    """直しただけでは、次に打つチームが作業中の変更で止まる。権限やデプロイ先は、main に入るまで効かない。"""
    for title, body in scenes(page):
        hands = steps(body)
        for i, (head, text) in enumerate(hands):
            by_hand = re.search(r"`[\w./-]+\.yaml`|`run\.deploy`", head) or WRITES.search(text)
            assert not by_hand or any(INTO_MAIN in later or re.search("文書を作り直して.*この PR に足して", later) for _, later in hands[i:]), f"{title}: {head}"   # その手か、後の手


@pytest.mark.parametrize("page", PAGES)
def test_外へ出す設定に切り替える前に_承認する人と足りない物を確かめる(page):
    """承認する人の設定より先に run.deploy を変えると、PoC は承認を待たずに出せて、AWS は止まる。並びを持つのは実行手順書で、頁はその場面へリンクする。"""
    for title, body in scenes(page):
        if "run.deploy" in body:
            at = body.index("run.deploy")
            assert "publish_keys.py" in body[:at] and re.search(APPROVER, body[:at]), title
            assert "(./runbook.md#s-特定の機能を実装して-テストする)" in body[:at], title


def test_設計の頁の場面は_承認の検査と記録の前にマージさせない():
    for title, body in scenes("guide-design"):
        heads = [h for h, _ in steps(body)]
        if any("マージ" in h for h in heads):
            assert "まだマージしない" in body, title
            assert body.index("まだマージしない") < body.index("(./runbook.md#s-設計を承認して-仕様書を凍結する)"), title
            assert next(h for h in heads if "マージ" in h).startswith("承認の検査と記録をしてから"), title


def test_インフラの場面は_承認する人_変数_チームの順に書く():
    """変数が無い環境の job は、エラーを出さずに飛ばされる。AWS は、承認する人の設定が無いと反映が止まるので、設定を先にする。"""
    flow = (ROOT / "payload-infra/.github/workflows/infra-apply.yml").read_text(encoding="utf-8")
    names = {n for cond in re.findall(r"(?m)^    if: (.+)$", flow) for n in re.findall(r"vars\.(\w+)", cond)}
    hands = steps(dict(scenes("guide-infra"))["インフラ（インフラのリポジトリ）"])

    def at(what, ok) -> int:
        found = [i for i, (head, text) in enumerate(hands) if ok(head, text)]
        assert len(found) == 1, (what, found)
        return found[0]

    approver = at("承認する人", lambda head, _: re.search(APPROVER + "を設定", head) and "`production`" in head)
    register = at("変数", lambda head, _: "secret と変数を登録" in head)
    team = at("チーム", lambda _, text: any(x.startswith("/infra-team") for x in typed(text)))
    apply = at("反映", lambda head, _: head.startswith("反映する"))
    told = at("伝える", lambda head, _: "反映が終わった" in head)
    record = at("記録", lambda head, _: "環境の記録" in head)
    assert approver < register < team < apply < told < record
    assert "AWS" not in hands[register][0]   # PoC でも要る
    assert names and [n for n in sorted(names) if n not in hands[register][1]] == []


@pytest.mark.parametrize("page", ["guide-build", "guide-infra"])
def test_本番へ出す決めには_承認する人の設定が条件だと書く(page):
    lines = [ln for ln in section((DOCS / f"{page}.md").read_text(encoding="utf-8"), "人が決めること").splitlines() if "本番" in ln]
    assert lines and all(re.search(APPROVER + "を設定", ln) for ln in lines)


@pytest.mark.parametrize("page", PAGES)
def test_原本に書くコマンドの補足と表には_main_に入れる手順へのリンクがある(page):
    """畳んだ補足のコマンドも、打つと作業中の変更になる。"""
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    notes = [b for b in re.findall(r"(?s)<details.*?</details>", text) if WRITES.search(b)]
    lines = [ln for ln in text.splitlines() if ln.startswith("|") and WRITES.search("\n".join(re.findall(r"`(uv run python [^`]+)`", ln)))]
    assert [re.search(r"<summary>(.*?)</summary>", b)[1] for b in notes if INTO_MAIN not in b] + [ln for ln in lines if INTO_MAIN not in ln] == []


def test_改訂の場面は_承認の前に_影響の確かめの残りを見る():
    """残ったままだと、凍結の検査（OB5）で止まる。段の名前は impact.py が持つ。"""
    names = re.search(r"(?m)^STAGE_NAMES = \((.+)\)$", (ROOT / "payload/tools/impact.py").read_text(encoding="utf-8"))[1]
    heads = steps(dict(scenes("guide-design"))["2 回目以降（改訂）"])
    look = next((i for i, (_, text) in enumerate(heads) if "impact.py --stage 単体テスト仕様 --record" in text), None)
    assert look is not None and "OB5" in heads[look][1]
    # 変え忘れたシナリオの組は、受け入れの段でしか出ない。条件を付けず、枠の中で 2 つとも打つ
    frame = re.search(r"(?ms)^```bash[^\n]*\n(.*?)^```", heads[look][1])[1]
    assert "--stage 受け入れ --record" in frame and "--stage 単体テスト仕様 --record" in frame
    assert all(f'"{x}"' in names for x in re.findall(r"--stage (\S+) --record", heads[look][1]))
    assert look < next(i for i, (head, _) in enumerate(heads) if head.startswith("承認の検査と記録をしてから"))


@pytest.mark.parametrize("page", [p for p in PAGES if p != "guide-lead"])
def test_頁に_困ったときの表があり_かぎ括弧の文は_道具が出す文と同じ(page):
    text = (DOCS / f"{page}.md").read_text(encoding="utf-8")
    tables = re.findall(r"(?m)^\| 困ったとき \| すること \|\n\|---\|---\|\n((?:\|.*\n)+)", text)
    assert tables, "「| 困ったとき | すること |」の表が無い"
    assert max(len(t.splitlines()) for t in tables) <= 8, "1 つの表は 8 行まで。場面を分ける"
    said = "".join(f.read_text(encoding="utf-8") for d in ("payload", "payload-infra") for pat in ("tools/*.py", ".github/workflows/*.yml", ".claude/skills/**/*.md")
                   for f in sorted((ROOT / d).glob(pat)))
    for row in "".join(tables).splitlines():
        cell = row.split("|")[1]
        for quote in re.findall(r"「([^」]+)」", cell) if re.search(r"と出(?:る|た|て)", cell) else []:
            for part in re.split(r" ?(?:…|[A-Z]{1,3}-\d+|\d+) ?", quote):   # 変わる所は「…」か、例の値で書く
                assert part.strip(" 件") in said, f"{page}: 「{quote}」は道具が出す文に無い。変わる所は … と書く"


def test_手で直したファイルを入れる手順は_文書の作り直しを飛ばさせない():
    """CI は `render.py --check` を回す。project.yaml の 1 行を変えただけでも、作り直さないと落ちる。"""
    hands = steps(dict(scenes("guide-pj"))["手で直したファイルを `main` に入れる"])
    render = next(i for i, (_, text) in enumerate(hands) if "tools/render.py" in text)
    assert hands[render][0] == "文書を作り直す"   # 条件を題に書くと、「設定を直しただけ」と読んで飛ばす
    assert "`project.yaml`" in hands[render][1] and render < next(i for i, (head, _) in enumerate(hands) if head == "PR を作る")
    assert "「原本と合わない」" in hands[-1][1]
    row = next(ln for ln in (DOCS / "runbook.md").read_text(encoding="utf-8").splitlines() if ln.startswith("| 4 |") and "`run.deploy`" in ln)
    assert INTO_MAIN in row
