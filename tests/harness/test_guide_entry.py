"""手引きの入口（docs/index.html）が、1 分で読む頁を選べる形になっているか。"""
from __future__ import annotations

import re
import xml.etree.ElementTree as ET

import build_docs
import pytest

FIGS = ("guide-entry", "guide-entry-narrow")   # 横長の図と、狭い画面で切り替わる縦の図
NAMES = {stem: name for _, pages in (*build_docs.USERS, ("", build_docs.MAKERS)) for stem, name, _ in pages}
NOTES = {stem: note for _, pages in (*build_docs.USERS, ("", build_docs.MAKERS)) for stem, _, note in pages}


@pytest.fixture(scope="module")
def main() -> str:
    page = build_docs.build()[build_docs.DOCS / "index.html"]
    return page[page.index("<main") : page.index("</main>")]


def links(name: str) -> list[ET.Element]:
    root = ET.fromstring((build_docs.DOCS / "img" / f"{name}.svg").read_text(encoding="utf-8"))
    assert root.get("role") != "img", "role=img にすると、図の中のリンクが読み上げから消える"
    return [el for el in root.iter() if el.tag.endswith("}a")]


def test_入口は_何の手引きかの_1_文のすぐ後に図が来る(main):
    """読む頁を選ぶ所なので、開いた 1 画面目に図を見せる。図の前に置くのは、題・1 文・図の見出しだけ。"""
    marks = ["<h1>", 'class="lead"', 'class="pick"', 'class="maps"', 'class="guide-list"', "作る人・オーナー向け</h2>"]
    at = [main.index(m) for m in marks]
    assert at == sorted(at)
    before = main[: at[3]]
    assert len(re.findall(r"<(?:h[1-6]|p|ul|ol|table)\b", before)) == 4, before   # 題・1 文・図の見出し・押し方の 1 文
    assert "<ul" not in before


def test_実行手順書の場面は_終わりが分かり_場面の表へ戻れる():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    body = text[text.index("\n## PM 向け\n") : text.index("\n## 止まった・エラーが出た\n")]
    scenes = re.split(r"\n### ", body)[1:]
    assert len(scenes) == 10
    table = text[text.index("\n## 場面から探す\n") : text.index("\n## 自動でやることと人が確かめること\n")]
    assert table.count("](#s-") == len(scenes) + 1   # 場面ごとに 1 行と、ほかの頁にある手順
    for scene in scenes:
        tail = re.sub(r"\n## .*", "", scene, flags=re.S).rstrip()
        assert tail.endswith('<p class="scene-end">この場面はここまで。<a href="#s-場面から探す">場面から探すへ戻る</a></p>'), scene[:30]


def test_頁へのリンクは_図の外では_1_回だけ(main):
    """図の下に、同じ一覧を小見出しごとに繰り返さない。"""
    outside = re.sub(r"(?s)<svg.*?</svg>", "", main)
    rows = outside[outside.index('class="guide-list"') :]
    for stem in build_docs.ORDER:
        assert rows.count(f'href="./{stem}.html"') == 1, stem


@pytest.mark.parametrize("name", FIGS)
def test_図の箱は_ある頁へのリンクで_名前が左のメニューと同じ(name):
    for a in links(name):
        stem = a.get("href").removeprefix("./").removesuffix(".html")
        assert (build_docs.DOCS / f"{stem}.md").exists(), stem
        label = a.get("aria-label")
        shown = "".join(el.text or "" for el in a.iter() if el.tag.endswith("}text") and "b" in (el.get("class") or "").split())
        assert shown == NAMES[stem] and label.split("。")[0] == NAMES[stem]
        assert "。" in label, f"{label}: 読み上げで、どんなときに読む頁かが分からない"


def test_横長の図と縦の図は_同じ頁を選べる():
    wide, narrow = ({a.get("href") for a in links(n)} for n in FIGS)
    assert wide == narrow
    first = {f"./{stem}.html" for stem, _, _ in (*build_docs.START, *build_docs.TEAMS)}
    assert first <= wide


def test_縦の図の箱は_指で押せる大きさ():
    """縦の図は幅 350 で、幅 390 の画面にほぼ等倍で出る。押す所は 44 以上（WCAG 2.2 の 2.5.5）。"""
    for a in links(FIGS[1]):
        rect = next(el for el in a.iter() if el.tag.endswith("}rect"))
        assert float(rect.get("height")) >= 44 and float(rect.get("width")) >= 44, a.get("aria-label")


def test_図を頁に埋めても_色と矢印の名前がほかへ漏れない(main):
    figs = re.findall(r"(?s)<svg.*?</svg>", main)
    assert len(figs) == len(FIGS)
    ids = re.findall(r'\bid="([^"]+)"', "".join(figs))
    assert len(ids) == len(set(ids))
    for fig in figs:
        css = re.search(r"(?s)<style>(.*?)</style>", fig).group(1)
        for selectors in re.findall(r"([^{}]+)\{", css):
            for s in selectors.split(","):
                assert s.strip().startswith(("@media", ".map")), s
        for ref in re.findall(r"url\(#([^)]+)\)", fig):
            assert f'id="{ref}"' in fig


@pytest.mark.parametrize("stem", build_docs.ORDER)
def test_頁の一言は_分かることを書き_作りかけの状態や番号を書かない(stem):
    """状態は、その頁の「決まっていないこと」が持つ。入口に写すと、直したときに古いまま残る。"""
    assert not re.search(r"未実装|まだ無い|（\d+）|\d+\.\d+\.\d+", NOTES[stem]), NOTES[stem]


def scene_of(text: str, title: str) -> str:
    return text.split(f"\n### {title}\n")[1].split("\n### ")[0].split("\n## ")[0]


def test_手引きで打つ_push_は_送り先を書く():
    """送り先の無い `git push` は、上流の無いブランチで値 128 で止まる。気づかずにマージすると、記録が main に入らない。"""
    bare = [f"{p.name}:{n}" for p in sorted(build_docs.DOCS.glob("*.md"))
            for n, line in enumerate(p.read_text(encoding="utf-8").splitlines(), 1) if re.match(r"\s*git push\s*(#.*)?$", line)]
    assert not bare, bare


def test_承認の記録を足す手順は_記録が_PR_に入ったことを人が確かめる():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = text.split("\n### 設計を承認して、仕様書を凍結する\n")[1].split("\n### ")[0]
    record, merge = scene.index("--record-gate"), scene.index("**7. PR をマージする**")
    assert "gate-log.yaml" in scene[merge:].split("```")[0]            # マージの手順の中で見る
    check = scene.split('<div class="check" markdown="1">')[1].split("</div>")[0]
    assert "承認の記録" in check and "gate-log.yaml" in check and record < merge


def test_凍結は_検査の合格でなく_人の承認を受けてから動かす():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = text.split("\n### 設計を承認して、仕様書を凍結する\n")[1].split("\n### ")[0]
    assert "設計の担当、PM と業務の担当が承認したら" in scene.split("**8. 仕様書を凍結する**")[1].split("gh workflow run spec-release")[0]


def test_本番の承認を書く所には_承認する人の設定が条件だと書く():
    """environment `production` に承認する人の設定が無いと、反映は止まる（tools/approval_gate.py）。先頭の要点と、本番へ出す場面の両方で言う。"""
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    point = next(x for x in text.splitlines() if x.startswith("- **次の工程へ進む前に、人の承認を待つ所は 3 つ**"))
    deploy = scene_of(text, "特定の機能を実装して、テストする").split("\ngh workflow run deploy ")[0]
    for part in (point, deploy):
        assert "承認する人" in part and "設定が無いと" in part and "止まる" in part and "./guide-start.md#s-GitHub-の-secret-と変数" in part


def test_場面の表の行き先は_同じ場面から始まり_打つ物がその中にある():
    """行き先を取り違えても、リンクの本数は変わらない。場面の名前と、打つ物で突き合わせる。"""
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    table = text.split("\n## 場面から探す\n")[1].split("\n## ")[0]
    slug = {"s-" + re.sub(r"\W+", "-", t).strip("-"): t for t in re.findall(r"^### (.+)$", text, re.M)}
    rows = re.findall(r"^\| \[(.+?)\]\(#(s-[^)]+)\) \| (.+?) \|", table, re.M)
    assert len(rows) == 10 and len({to for _, to, _ in rows}) == 10
    for label, to, typed in rows:
        scene = scene_of(text, slug[to])
        assert f'<p class="scene" markdown="1">場面: {label}' in scene, (label, slug[to])
        assert (re.search(r"`([^`]+)`", typed) or re.search(r"「(.+?)」", typed))[1].split()[-1] in scene.split("</p>", 1)[1], (label, typed)


def test_部分の凍結の例は_検査と記録と凍結で_同じ_feature_を業務の名前から書く():
    """`spec-release` は `specs/features/{業務}/{名前}` を探す。業務の名前が無いと「無い」と言って止まる。"""
    for page in ("runbook.md", "guide-design.md"):
        text = (build_docs.DOCS / page).read_text(encoding="utf-8")
        for names in re.findall(r"^gh workflow run spec-release .*-f features=\"([^\"]+)\"", text, re.M):
            assert all("/" in n for n in names.split()), (page, names)
    scene = scene_of((build_docs.DOCS / "runbook.md").read_text(encoding="utf-8"), "設計を承認して、仕様書を凍結する")
    checks = [x for x in scene.splitlines() if x.startswith("uv run python tools/spec_check.py") and "--features" in x]
    names = re.search(r'-f features="([^"]+)"', scene)[1]
    assert len(checks) == 2 and all(f"--features {names}" in x for x in checks) and "--record-gate" in checks[1]


def test_実装の場面は_準備_Issue_の欄_マージ_承認の順に書く():
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = scene_of(text, "特定の機能を実装して、テストする")
    loop = (build_docs.DOCS.parent / "payload/.github/workflows/build-loop.yml").read_text(encoding="utf-8")
    assert loop.index("tools/deploy_gate.py check --issue-body") < loop.index("anthropics/claude-code-action")   # 環境が無いと、ループの前に止まる
    # 公開に切り替える（run.deploy）のは、承認する人と鍵を設定した後（payload/.claude/HARNESS.md「始め方」）
    order = ["`CLAUDE_CODE_OAUTH_TOKEN`", "GitHub App", "「反映済」", "`VERCEL_TOKEN`", "`run.deploy`", "\nuv run python tools/publish_keys.py --target poc\n",
             "ひな形「実装のループ」", "ラベル `loop:run` を付ける", "「Ready for review」を押し、マージする", "\ngh workflow run deploy -f target=poc\n"]
    at = [scene.index(x) for x in order]
    assert at == sorted(at), list(zip(order, at))
    form = (build_docs.DOCS.parent / "payload/.github/ISSUE_TEMPLATE/build-loop.md").read_text(encoding="utf-8")
    fields = [re.sub(r"（.*", "", f) for f in re.findall(r"^- ([^:：]+): ", form, re.M)]
    assert "入口" in fields and "上限" in fields
    for field in fields:                                   # 欄が足りないと loop:blocked で止まる
        assert f"| {field}" in scene, field
    before = scene[: at[6]]
    assert "`poc`" in before and "`production`" in before and "承認する人" in before


def test_実行手順書の_前からある飛び先を残す():
    page = build_docs.build()[build_docs.DOCS / "runbook.html"]
    for old in ("s-成果物を直す", "s-回答-議事録を反映する", "s-実装-テストする", "s-環境-汎用版-状況", "s-頁の一覧"):
        assert f'id="{old}"' in page, old


def test_PR_のマージの行は_承認者の合格が要ると書く():
    """`lead_merge.py` は、設定を変えても main へのマージに承認者の合格を求める。検査の合格だけで入ると読めてはいけない。"""
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    (line,) = [x for x in text.splitlines() if x.startswith("- PR のマージ。")]
    assert "承認者の合格と検査の合格がそろえば" in line and "いつも人を待つ" in line


def test_凍結の承認者は_どの頁でも_3_者():
    """design-team/SKILL.md 6 は「設計の担当・PM・業務の担当」。頁ごとに違うと、設計の担当の承認が抜ける。"""
    skill = (build_docs.DOCS.parent / "payload/.claude/skills/design-team/SKILL.md").read_text(encoding="utf-8")
    assert "人（設計の担当・PM・業務の担当）が承認したら、Actions の `spec-release`" in skill
    for stem in ("runbook", "guide-start", "guide-design"):
        text = (build_docs.DOCS / f"{stem}.md").read_text(encoding="utf-8")
        assert "設計の担当、PM と業務の担当が承認したら" in text, stem
        assert not re.search(r"(?<!設計の担当、)PM と業務の担当", text), stem


def test_出す準備は_道具が見ない物を_道具で確かめさせない():
    """`publish_keys.py` は、足りない secret と変数の名前を出す。出し先を付けないと、使わない環境の「未確認」が残る。"""
    text = (build_docs.DOCS / "runbook.md").read_text(encoding="utf-8")
    scene = text.split("### 特定の機能を実装して、テストする")[1].split("\n### ")[0].split("**3. Issue を")[0]
    (row,) = [x for x in scene.splitlines() if "`VERCEL_TOKEN`" in x]
    assert "下のコマンドで" in row and "同上" not in scene
    assert "--target aws" in scene
    assert scene.index("インフラのリポジトリの environment `production` にも") < scene.index("| 1 | [インフラのチーム]")
