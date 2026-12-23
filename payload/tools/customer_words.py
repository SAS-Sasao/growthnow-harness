"""客先が読む文書に出てはいけない、道具の操作の語を探す（spec_check の N5）。

- 止めるもの: 客先向けの文書に、うっかり道具の操作の語が載ること（道具が書く固定の文と、担当が原本に書いた文の両方）
- 壁: 生成した文書の文字の照合だけ。言い換えて抜けようとする書き方は対象にしない
- 見ないもの: 名前が _ で始まるファイルとフォルダ（作る側の頁・社内向け・取込）と、内部管理の成果物
"""
import html
import pathlib
import re
import zipfile
from xml.etree import ElementTree

# 設計の文書に正しく出る語（openapi.yaml などのファイル名・リリースのタグ）には当たらない形にする
PATTERN = re.compile(r"タグを打(?:つ|って|った)|render\.py|tools/render|spec_check|sync-projects"
                     r"|(?<![\w.])YAML(?!\w)|\w+\.py (?:pull|push|init|import)\b")
PARTS = {".docx": ("word/document.xml",), ".pptx": ("ppt/slides/slide",),
         ".xlsx": ("xl/sharedStrings.xml", "xl/worksheets/sheet")}
BLOCKS = ("p", "si", "is")   # 1 つながりの文字の単位（段落・共有の文字列・升の中の文字列）


def find(text: str) -> list[str]:
    return sorted(set(PATTERN.findall(text)))


def text_of(path: pathlib.Path) -> str:
    """画面に出る文字。書式で分かれた語はつなげる。"""
    if path.suffix == ".html":
        raw = path.read_text(encoding="utf-8", errors="replace")
        raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        return html.unescape(re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|li|td|th|h\d|div)>", "\n", raw)))
    out = []
    with zipfile.ZipFile(path) as z:
        for name in z.namelist():
            if name.endswith(".xml") and name.startswith(PARTS[path.suffix]):
                for block in ElementTree.fromstring(z.read(name)).iter():
                    if block.tag.rsplit("}", 1)[-1] in BLOCKS:
                        out.append("".join(t.text or "" for t in block.iter() if t.tag.rsplit("}", 1)[-1] == "t"))
    return "\n".join(out)


def scan(out: pathlib.Path, internal: set[str] = frozenset()) -> dict[str, list[str]]:
    """deliverables/ の客先向けの文書で見つかった語（相対パス → 語）。internal は内部管理の成果物の ID。"""
    hits = {}
    for path in sorted(out.rglob("*")):
        rel = path.relative_to(out)
        if path.suffix not in (".html", *PARTS) or any(x.startswith("_") for x in rel.parts) \
                or path.name.split("_")[0] in internal:
            continue
        words = find(text_of(path))
        if words:
            hits[rel.as_posix()] = words
    return hits
