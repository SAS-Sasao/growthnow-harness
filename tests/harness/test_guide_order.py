"""設計を回して凍結するまでに打つコマンドの順が、手順を書いた 2 つの頁で同じ。頁ごとに順が違うと、読む頁によって段が抜ける。
設計の頁は、手順を書かずに実行手順書の場面へリンクする。"""
import pathlib
import re
import sys

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
sys.path.insert(0, str(ROOT / "payload/tools"))
import source_yaml as yaml  # noqa: E402  YAML を読む入口はここだけ

DOCS = ROOT / "docs"
ORDER = (
    "```claude 案件のリポジトリ\n進めて\n```",             # 案件リードが、入口の確かめ・WBS の仮の行・設計チームの順に回す
    "tools/spec_check.py --release spec",
    "tools/spec_check.py --release spec --record-gate spec/v1",
    "\ngit add docs/00-project/gate-log.yaml\ngit commit -m ",
    "\ngit push origin HEAD\n",                             # 送り先が無いと、上流の無い枝では値 128 で止まる
    "「Files changed」に `docs/00-project/gate-log.yaml` があることを見る",   # 記録の無いままマージしない
    "「Ready for review」を押し、マージする",                  # 記録まで入れてから、設計の PR を 1 本でマージする
    "PM と業務の担当が承認したら",                            # 検査の合格は、承認ではない
    "gh workflow run spec-release -f version=1",
)


PAGES = [
    ("guide-start.md", "### 初めて回すとき（設計の承認まで）"),
    ("runbook.md", "### 設計を承認して、仕様書を凍結する"),
]


@pytest.mark.parametrize(("page", "start"), PAGES)
def test_設計から凍結までに打つ順が_どの頁でも同じ(page, start):
    text = (DOCS / page).read_text()
    assert f"\n{start}\n" in text
    at = text.index(f"\n{start}\n")
    for command in ORDER:
        found = text.find(command, at)
        assert found >= 0, f"{page}: 「{command}」が、前のコマンドの後に無い"
        at = found + len(command)


@pytest.mark.parametrize(("page", "start"), PAGES)
def test_承認の検査を回すまでは_設計の_PR_をマージしないと書く(page, start):
    before = (DOCS / page).read_text().split(f"\n{start}\n", 1)[1].split("\nuv run python tools/spec_check.py --release spec\n", 1)[0]
    assert "まだマージしない" in before


def test_設計の頁は_承認と凍結の手順を写さず_実行手順書の場面へリンクする():
    """同じ手順を 2 つの頁に書くと、片方だけが直る。飛び先は、その場面の見出しそのもの。"""
    title = "設計を承認して、仕様書を凍結する"
    assert f"\n### {title}\n" in (DOCS / "runbook.md").read_text()
    text = (DOCS / "guide-design.md").read_text()
    link = "(./runbook.md#s-" + re.sub(r"\W+", "-", title).strip("-") + ")"   # build_docs の飛び先の作り方と同じ
    section = text.split("\n## 仕様書の承認と凍結\n", 1)[1].split("\n## ", 1)[0]
    assert link in section and link in text.split("\n## 場面から探す\n", 1)[1].split("\n## ", 1)[0]
    frames = "\n".join(re.findall(r"(?ms)^```.*?^```", text))
    assert [c for c in ("--release spec", "--record-gate", "gate-log.yaml", "gh workflow run spec-release") if c in frames] == []


def test_済んだ要件定義から設計へ進むときに_pj_の設計までを案内しない():
    """`/pj --until design` は PJ 管理チームから呼ぶ。要件定義が済んだ案件で打つと、済んだチームから回り直す。"""
    for page in ("guide-start.md", "guide-design.md", "runbook.md"):
        lines = [ln for ln in (DOCS / page).read_text().splitlines()
                 if "/pj --until design" in ln and "--mode 改訂" not in ln]
        assert lines == [], page


def test_AWS_の反映が承認まで待つのは_承認する人を設定したときだけと書く():
    """infra-apply の aws は `environment: production` で待つ。承認する人の設定が無ければ、tools/approval_gate.py が反映を止める。"""
    points = (DOCS / "guide-infra.md").read_text().split("\n## ", 1)[0]
    aws = [ln for ln in points.splitlines() if ln.startswith("- ") and "AWS" in ln]
    assert len(aws) == 1 and re.search(r"承認(?:する人|者)を設定", aws[0]) and "設定が無いと、" in aws[0] and "止まる" in aws[0]
    assert "(./guide-start.md#s-GitHub-の-secret-と変数)" in aws[0]


def test_コマンドの例の_feature_と_workflow_の入力は_実物で通る形():
    """spec-release は、specs/features に無い名前を値 1 で止める。名前は「業務/機能」（specs/features からの形）で書く。"""
    names, bad = [], []
    for page in sorted(DOCS.glob("*.md")):
        if page.name == "changelog.md":   # 出した版の記録は直さない
            continue
        for n, line in enumerate(page.read_text(encoding="utf-8").splitlines(), 1):
            for quoted, plain in re.findall(r"""-f features=(?:["']([^"']*)["']|([^\s`]+))""", line):
                names += [(f"{page.name}:{n}", x) for x in (quoted or plain).split()]
            for args in re.findall(r"--features? ([^`#]+)", line):
                names += [(f"{page.name}:{n}", x) for x in args.split(" -")[0].split()]
            for flow, args in re.findall(r"gh workflow run ([\w-]+)([^`#]*)", line):
                files = [p for d in ("payload", "payload-infra") if (p := ROOT / d / ".github/workflows" / f"{flow}.yml").exists()]
                doc = yaml.safe_load(files[0].read_text(encoding="utf-8")) if files else {}
                on = doc.get("on", doc.get(True)) or {}   # YAML 1.1 は on を真偽値に読む
                inputs = (on.get("workflow_dispatch") or {}).get("inputs") or {} if isinstance(on, dict) else {}
                bad += [f"{page.name}:{n} {flow} に入力 {k} が無い" for k in re.findall(r"-f (\w+)=", args) if k not in inputs]
                bad += [] if files else [f"{page.name}:{n} workflow {flow} が無い"]
    assert len(names) >= 3, names   # 読み取れなくなったら気づく
    assert [f"{at} {x}" for at, x in names if not re.fullmatch(r"[^/\s]+/[^/\s]+", x)] + bad == []
