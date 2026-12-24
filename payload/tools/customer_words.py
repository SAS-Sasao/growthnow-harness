"""客先が読む文書に出てはいけない社内の語を探す（spec_check の N4・N5）。語の原本は templates/standards/customer-words.yaml。

- 止めるもの: 客先向けの文書に、うっかり社内の語（AI・担当の呼び名・道具の名前と操作・版の管理の語）が載ること（道具が書く固定の文と、担当が原本に書いた文の両方）
- 壁: 生成した文書の文字の照合だけ。言い換えて抜けようとする書き方は対象にしない
- 見ないもの: 名前が _ で始まるファイルとフォルダ（作る側の頁・社内向け・取込）と、内部管理の成果物
"""
import functools
import html
import pathlib
import re
import zipfile
from xml.etree import ElementTree

import yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
FILE = "templates/standards/customer-words.yaml"   # 語の原本。案件に無ければ道具のある側のもの
DEFINITION_DOC = "DOC-X04"   # この文書（成果物定義書）には definition の語も当てる
PARTS = {".docx": ("word/document.xml",), ".pptx": ("ppt/slides/slide",),
         ".xlsx": ("xl/sharedStrings.xml", "xl/worksheets/sheet")}
BLOCKS = ("p", "si", "is")   # 1 つながりの文字の単位（段落・共有の文字列・升の中の文字列）


TEAMS = "担当のチームの呼び名"   # この組の語は、案件の体制にある役割の名前なら当てない
TEAM_SOURCES = (("docs/01-requirements/02-business/stakeholders.yaml", "items", ("role", "label", "abbr", "name")),
                ("docs/01-requirements/04-plan/plan.yaml", "team", ("role",)))


@functools.lru_cache(maxsize=None)
def _patterns(path: pathlib.Path) -> dict[str, re.Pattern]:
    groups = yaml.safe_load(path.read_text(encoding="utf-8"))
    words = {k: [w for name, ws in groups[k].items() if name != TEAMS for w in ws] for k in ("all", "definition")}
    words["team"] = list(groups["all"].get(TEAMS) or [])
    return {k: re.compile("|".join(f"(?:{w})" for w in ws) or r"(?!)") for k, ws in words.items()}


def role_names(root: pathlib.Path | None) -> list[str]:
    """案件の体制にある役割の名前。原本が無いか読めなければ空（そのときチームの呼び名はすべて当たる）。"""
    out: list[str] = []
    for rel, key, fields in TEAM_SOURCES if root else ():
        try:
            doc = yaml.safe_load((pathlib.Path(root) / rel).read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        rows = doc.get(key) if isinstance(doc, dict) else None
        out += [str(r[f]) for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) for f in fields if r.get(f)]
    return out


def find(text: str, root: pathlib.Path | None = None, definition: bool = False) -> list[str]:
    """text にある社内の語（重複なし・並び順）。definition: 成果物定義書の追加の語も当てる。root: 案件（語の表と体制を読む）。"""
    path = pathlib.Path(root) / FILE if root else HERE / FILE
    pats = _patterns(path if path.is_file() else HERE / FILE)
    hits = {m.group(0) for k in ("all",) + (("definition",) if definition else ()) for m in pats[k].finditer(str(text))}
    teams = {m.group(0) for m in pats["team"].finditer(str(text))}
    if teams:
        roles = role_names(root)
        hits |= {t for t in teams if not any(t in r for r in roles)}
    return sorted(hits)


# 版の略号（req/v1・spec/vN）は作る側の版の付け方。人が読む面では工程の名前にする（原本の値と照合の鍵は変えない）
GATE_CODE = re.compile(r"(?<![A-Za-z0-9_./-])(req|spec)/v(\d+(?:\.\d+)*|N)(?![A-Za-z0-9_/])")
STAGE_OF = {"req": "要件定義", "spec": "設計"}


def public_versions(text: str) -> str:
    return GATE_CODE.sub(lambda m: f"{STAGE_OF[m[1]]} v{m[2]}", str(text))


def gate_label(gate, name: str = "") -> str:
    """フェーズゲートの表示。名前があれば「要件の承認（v1）」、無ければ「要件定義 v1」。略号でないゲート（受入 等）はそのまま。"""
    gate = str(gate or "").strip()
    code, _, rest = gate.partition(" ")
    name = str(name or rest).strip()
    m = GATE_CODE.fullmatch(code)
    if m and name and name != gate:
        return f"{public_versions(name)}（v{m[2]}）"
    return public_versions(gate if not name or name == gate or rest else f"{gate} {name}".strip())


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


def scan(out: pathlib.Path, internal: set[str] = frozenset(), root: pathlib.Path | None = None) -> dict[str, list[str]]:
    """deliverables/ の客先向けの文書で見つかった語（相対パス → 語）。internal は内部管理の成果物の ID。"""
    hits = {}
    for path in sorted(out.rglob("*")):
        rel = path.relative_to(out)
        if path.suffix not in (".html", *PARTS) or any(x.startswith("_") for x in rel.parts) \
                or path.name.split("_")[0] in internal:
            continue
        words = find(text_of(path), root, path.name.split("_")[0] == DEFINITION_DOC)
        if words:
            hits[rel.as_posix()] = words
    return hits
