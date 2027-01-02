"""強みを伝える頁（docs/showcase.html）が、1 枚で開けることと、引いた守りの文が本物と同じであること。"""
import html
import pathlib
import re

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
