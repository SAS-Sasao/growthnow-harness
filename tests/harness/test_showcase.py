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
    "を変えるには人の承認が要る": "guard_write.py",
    "フェーズゲートのタグ（req/vN・spec/vN）は workflow（req-release・spec-release）だけが打つ": "guard_bash.py",
    "直してから終える。テストと仕様は直さない": "stop_check.py",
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


def test_頁の中の手順書への入口が_実在する():
    for name in re.findall(r'href="\./([\w.-]+\.html)"', page()):
        assert (ROOT / "docs" / name).is_file(), name


def test_立体を描けない時と印刷の時の_止まった絵が場面ごとにある():
    scenes = re.findall(r'(?s)<section[^>]*data-scene="\d+".*?</section>', page())
    assert len(scenes) == 7
    for x in scenes:
        assert re.search(r'<img class="still" alt="[^"]{10,}" src="data:image/', x), x[:60]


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


def scripts() -> str:
    """頁の台本。説明（/* */ と //）は除く。"""
    code = "\n".join(re.findall(r"(?s)<script>(.*?)</script>", page()))
    return re.sub(r"(?m)/\*(?s:.*?)\*/|(?<![:\"'])//.*$", "", code)


def visible() -> str:
    """読む人の目に見える文。頁の文と、台本が出す札の文。守りが出した文の引用と、絵の代わりの文は除く。"""
    text = re.sub(r"(?s)<style.*?</style>|<script.*?</script>|<!--.*?-->|<blockquote>.*?</blockquote>|<[^>]+>", "\n", page().replace("<wbr>", ""))
    labels = [x for x in re.findall(r"'([^'\n]*)'|`([^`]*)`", scripts())]
    return text + "\n" + "\n".join(re.sub(r"<[^>]+>", "", a or b) for a, b in labels if re.search(r"[ぁ-んァ-ヶ一-龠]", a or b))


def test_見える文に_絵の見方と仕組みの中の言葉が無い():
    words = r"光|環(?!境)|輪|粒|核|刻み|点線|層|押すと|選ぶと|台帳|同期|確定の記録|stronger|loop:blocked"
    assert [x.strip() for x in visible().split("\n") if re.search(words, x)] == []


def test_この先の改善は_Coming_soon_とだけ書き_版と時期を書かない():
    section = re.search(r'(?s)<section id="next".*?</section>', page())[0]
    assert "Coming soon" in re.search(r"(?s)<h2>(.*?)</h2>", section)[1]
    items = re.findall(r"(?s)<li>(.*?)</li>", re.search(r'(?s)<ol class="route".*?</ol>', section)[0])
    assert 5 <= len(items) <= 6
    day = re.search(r"<!--T-->([^<]*)<!--/T-->", page())[1]          # 数えた日だけは書く
    assert re.findall(r"\d+\.\d+\.\d+|これから|20\d\d|\d ?月|四半期|予定", visible().replace(day, "", 1)) == []
    assert len(re.search(r"PLAN = \[([\d., ]+)\]", page())[1].split(",")) == len(items)


def test_設定は頁の始めの_1_か所にあり_どの行にも日本語の説明がある():
    first = re.search(r"(?s)<script>(.*?)</script>", page())[1]
    rows = re.findall(r"(?m)^  (\w+): (.+?),? +// (.+)$", re.search(r"(?s)window\.SHOWCASE = \{(.*?)\n\};", first)[1])
    assert [x[0] for x in rows] == ["motion", "speed", "dots", "quality", "frames", "button", "reduced", "tests"]
    assert all(re.search(r"[ぁ-ん]", x[2]) for x in rows)


def test_長い文には_語の切れ目で折る印がある():
    """切れ目で折る CSS は Chromium にしか無い。印が無いと Firefox・Safari で語の途中で折れる。"""
    body = re.sub(r"(?s)<blockquote>.*?</blockquote>|<!--.*?-->", "", page().split("<body")[1].split("<script>")[0])
    long = [x for x in re.findall(r"(?s)<(?:p|li)(?: [^>]*)?>(.*?)</(?:p|li)>", body) if re.search("[ぁ-ん]", x)]
    assert len(long) > 15 and "word-break:keep-all" in page()
    assert [x[:40] for x in long if any(len(y) > 16 for y in re.split(r"<[^>]+>|[、。]", x))] == []


def test_数え直す台本は_頁の数と日と粒の元の数を一度に直す():
    import importlib.util

    spec = importlib.util.spec_from_file_location("showcase_counts", ROOT / "bin/showcase_counts.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    made = tool.rewrite(page(), {"agents": 41, "documents": 82, "tests": 12345, "stages": [1, 2, 3, 4, 0, 5, 6], "day": "2031年2月3日"})
    text = re.sub(r"<[^>]+>", "", re.sub(r"<!--.*?-->", "", made))
    assert "35" not in re.search(r'(?s)<p class="big">.*?</p>', made)[0]
    for want in ("担当は 41", "文書は 82 種", "12,345 件", "2031年2月3日に数えた"):
        assert want in text, want
    assert "tests: 12345 " in made and "TEETH = [1, 2, 3, 4, 0, 5, 6]" in made
    assert tool.rewrite(made, {"agents": 41, "documents": 82, "tests": 12345, "stages": [1, 2, 3, 4, 0, 5, 6], "day": "2031年2月3日"}) == made


@pytest.mark.listing
def test_工程ごとの文書の数は_今ある文書を全部_どれか_1_か所に数える():
    import importlib.util

    spec = importlib.util.spec_from_file_location("showcase_counts", ROOT / "bin/showcase_counts.py")
    tool = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(tool)
    stages, outside, total = tool.documents()
    assert sum(stages) + len(outside) == total and len(stages) == 7 and stages[4] == 0


def test_入口の頁から_強みの頁へ行ける():
    for name, link in (("docs/guide-start.md", "./showcase.html"), ("README.md", "https://sas-sasao.github.io/growthnow-harness/showcase.html"), ("docs/index.html", "./showcase.html")):
        assert link in (ROOT / name).read_text(encoding="utf-8"), name
