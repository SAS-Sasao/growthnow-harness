"""強みを伝える頁（docs/showcase.html）が、1 枚で開けることと、引いた守りの文が本物と同じであること。"""
import html
import pathlib
import re
import shutil
import subprocess

import pytest

ROOT = pathlib.Path(__file__).resolve().parents[2]
PAGE = ROOT / "docs/showcase.html"
HOOKS = ROOT / "payload/.claude/hooks"
# 頁に引いた文のうち、守りの道具が持つ決まった部分 → 持っている道具
QUOTED = {
    "テストの期待値は確定している（": "guard_write.py",
    "を変えるには人の承認が要る（loop:blocked）": "guard_write.py",
    "フェーズゲートのタグ（req/vN・spec/vN）は workflow（req-release・spec-release）だけが打つ": "guard_bash.py",
    "直してから終える。テストと仕様は直さない（直したくなったら loop:blocked で人を呼ぶ）": "stop_check.py",
}


def page() -> str:
    return PAGE.read_text(encoding="utf-8")


def test_頁は外の物を読み込まず_1_5MB_までに収まる():
    text = re.sub(r"(?s)<!--.*?-->", "", page())
    loads = re.findall(r"""(?:src=|url\(|@import\s+|<link[^>]*href=)["']?([^"')\s>]+)""", text)
    assert [x[:60] for x in loads if not x.startswith("data:")] == []
    assert PAGE.stat().st_size < 1_500_000


def test_引いた守りの文は_道具が出す文と同じ():
    shown = html.unescape(re.sub(r"<[^>]+>", "", " ".join(re.findall(r"(?s)<blockquote>(.*?)</blockquote>", page()))))
    for text, tool in QUOTED.items():
        assert text in shown, f"頁に無い: {text}"
        assert text in (HOOKS / tool).read_text(encoding="utf-8"), f"{tool} の文が変わった。頁の文を取り直す: {text}"


def test_これからの物には_版が付いている():
    route = re.search(r'(?s)<ol class="route".*?</ol>', page())[0]
    items = re.findall(r"(?s)<li>.*?</li>", route)
    assert items and all(re.search(r'class="ver">これから \d+\.\d+\.\d+<', x) for x in items)


def test_頁の中の手順書への入口が_実在する():
    for name in re.findall(r'href="\./([\w.-]+\.html)"', page()):
        assert (ROOT / "docs" / name).is_file(), name


def test_引いた台帳の検査の文は_道具が出す文と同じ():
    shown = [html.unescape(re.sub(r"<[^>]+>", "", x)) for x in re.findall(r"(?s)<q>(.*?)</q>", page())]
    source = (ROOT / "payload/tools/feedback_ledger.py").read_text(encoding="utf-8")
    assert shown and all(x in source for x in shown), shown


def test_立体を描けない時と印刷の時の_止まった絵が場面ごとにある():
    scenes = re.findall(r'(?s)<section[^>]*data-scene="\d+".*?</section>', page())
    assert len(scenes) == 7
    for x in scenes:
        assert re.search(r'<img class="still" alt="[^"]{10,}" src="data:image/', x), x[:60]


def test_点線の環の数は_これからの物の数と同じ():
    route = re.search(r'(?s)<ol class="route".*?</ol>', page())[0]
    rings = re.search(r"PLAN = \[([\d., ]+)\]", page())[1].split(",")
    assert len(rings) == route.count("<li>")


def test_測っていない効き目と_言い切りを書かない():
    text = re.sub(r"(?s)<style.*?</style>|<script.*?</script>|<!--.*?-->|<[^>]+>", "", page())
    assert re.findall(r"必ず|完全に|ゼロ|[\d.]+ ?倍|[\d.]+ ?[%％]|世界初|業界", text) == []


@pytest.mark.skipif(not shutil.which("node"), reason="node が無い")
def test_頁の台本に_文法の誤りが無い(tmp_path):
    for n, code in enumerate(re.findall(r"(?s)<script>(.*?)</script>", page())):
        f = tmp_path / f"{n}.js"
        f.write_text(code, encoding="utf-8")
        r = subprocess.run(["node", "--check", str(f)], capture_output=True, text=True)
        assert r.returncode == 0, r.stderr[:400]
