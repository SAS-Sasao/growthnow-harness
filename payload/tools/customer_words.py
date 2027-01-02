"""客先が読む文書に出てはいけない社内の語を探す（spec_check の N4・N5）。語の原本は templates/standards/customer-words.yaml。

- 止めるもの: 客先向けの文書に、うっかり社内の語（AI・担当の呼び名・道具の名前と操作・版の管理の語・作る側の覚え書き）が載ること（道具が書く固定の文と、
  担当が原本に書いた文の両方）と、番号や名前を消した跡の壊れた文（「。。」・「の に」）
- 壁: 生成した文書の文字の照合だけ。言い換えて抜けようとする書き方は対象にしない
- 見る所: 画面に出る字・入力規則の文・コメント・ノート・リンクの説明の字と、一緒に配る css・js のコメント
- 見ないもの: 目録（docs/documents.yaml）の向き先が社内の文書と内部管理の成果物、社内用の別のファイル（is_internal）。名前の頭の _ だけでは除かない。
  ファイルの情報（docProps・meta の指紋）と画像の中の字も見ない
- 案件の語: docs/00-project/tailoring.yaml の words（add: 足す語、allow: 出してよい語。どちらも正規表現）
- 案件概要（DOC-X05）だけは、はじめて参画する人が最初に読む頁なので、どの版（社内向け・名前の頭が _ の版）にも overview の語（原本・YAML など）を当てる
"""
import functools
import collections
import html
import io
import pathlib
import re
import zipfile
from xml.etree import ElementTree

import source_yaml as yaml

HERE = pathlib.Path(__file__).resolve().parent.parent
FILE = "templates/standards/customer-words.yaml"   # 語の原本。案件に無ければ道具のある側のもの
DEFINITION_DOC = "DOC-X04"   # この文書（成果物定義書）には definition の語も当てる
OVERVIEW_DOC = "DOC-X05"     # この文書（案件概要）には overview の語を、公開に出さない版（名前が _ で始まる）にも当てる
PARTS = {".docx": ("word/document.xml", "word/comments", "word/header", "word/footer", "word/footnotes"),
         ".pptx": ("ppt/slides/slide", "ppt/notesSlides/", "ppt/comments"),
         ".xlsx": ("xl/sharedStrings.xml", "xl/worksheets/sheet", "xl/comments", "xl/threadedComments")}
BLOCKS = ("p", "si", "is", "text")   # 1 つながりの文字の単位（段落・共有の文字列・升の中の文字列・コメント）
RULE_TEXT = ("error", "errorTitle", "prompt", "promptTitle")   # Excel の入力規則の文
ASSETS = (".css", ".js")   # 文書と一緒に配るもの。コメントだけを見る
CATALOG = "docs/documents.yaml"
TAILORING = "docs/00-project/tailoring.yaml"


TEAMS = "担当のチームの呼び名"   # この組の語は、案件の体制にある役割の名前なら当てない
TEAM_SOURCES = (("docs/01-requirements/02-business/stakeholders.yaml", "items", ("role", "label", "abbr", "name")),
                ("docs/01-requirements/04-plan/plan.yaml", "team", ("role",)))


@functools.lru_cache(maxsize=None)
def _patterns(path: pathlib.Path) -> dict[str, re.Pattern]:
    groups = yaml.safe_load(path.read_text(encoding="utf-8"))
    words = {k: [w for name, ws in groups[k].items() if name != TEAMS for w in ws] for k in ("all", "definition", "decision", "overview", "changes", "programs") if k in groups}
    words["team"] = list(groups["all"].get(TEAMS) or [])
    words["broken"] = [w for ws in (groups.get("broken") or {}).values() for w in ws]
    return {k: re.compile("|".join(f"(?:{w})" for w in ws) or r"(?!)") for k, ws in words.items()}


@functools.lru_cache(maxsize=None)
def _team_names(path: pathlib.Path, key: str, fields: tuple[str, ...], mtime_ns: int, size: int) -> tuple[str, ...]:
    """1 つの原本にある役割の名前。文書ごとに呼ばれるので 1 回だけ読む。mtime_ns と size は、直した原本を読み直すための鍵。"""
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return ()
    rows = doc.get(key) if isinstance(doc, dict) else None
    return tuple(str(r[f]) for r in (rows if isinstance(rows, list) else []) if isinstance(r, dict) for f in fields if r.get(f))


def role_names(root: pathlib.Path | None) -> list[str]:
    """案件の体制にある役割の名前。原本が無いか読めなければ空（そのときチームの呼び名はすべて当たる）。"""
    out: list[str] = []
    for rel, key, fields in TEAM_SOURCES if root else ():
        path = pathlib.Path(root) / rel
        try:
            st = path.stat()
        except OSError:
            continue
        out += _team_names(path, key, fields, st.st_mtime_ns, st.st_size)
    return out


def _regex(words) -> tuple[list[str], list[str]]:
    """(使える正規表現, 読めない語)。"""
    good, bad = [], []
    for w in words if isinstance(words, list) else [words] if words else []:
        try:
            re.compile(str(w))
            good.append(str(w))
        except re.error:
            bad.append(str(w))
    return good, bad


def words_issues(words) -> list[str]:
    """案件の語（tailoring.yaml の words）の形の誤り。tailor.check が知らせる。"""
    if not isinstance(words, dict):
        return ["words が項目の形でない（add と allow を持つ）"]
    out = [f"words に {k} は無い（add か allow）" for k in words if k not in ("add", "allow")]
    for k in ("add", "allow"):
        if words.get(k) is not None and not isinstance(words[k], list):
            out.append(f"words の {k} が並びでない")
        else:
            out += [f"words の {k} の「{w}」を正規表現として読めない" for w in _regex(words.get(k))[1]]
    return out


@functools.lru_cache(maxsize=None)
def _project_words(path: pathlib.Path, mtime_ns: int, size: int) -> tuple[re.Pattern | None, re.Pattern | None]:
    """案件が（足す語, 許す語）。読めない語は飛ばす（tailor.check が知らせる）。mtime_ns と size は、直した表を読み直すための鍵。"""
    try:
        doc = yaml.safe_load(path.read_text(encoding="utf-8"))
    except (OSError, yaml.YAMLError):
        return None, None
    words = doc.get("words") if isinstance(doc, dict) else None
    if not isinstance(words, dict):
        return None, None
    pats = [_regex(words[k])[0] if isinstance(words.get(k), list) else [] for k in ("add", "allow")]
    return tuple(re.compile("|".join(f"(?:{w})" for w in p)) if p else None for p in pats)


def project_words(root: pathlib.Path | None) -> tuple[re.Pattern | None, re.Pattern | None]:
    path = pathlib.Path(root) / TAILORING if root else None
    try:
        st = path.stat() if path else None
    except OSError:
        st = None
    return _project_words(path, st.st_mtime_ns, st.st_size) if st else (None, None)


def decision_words(text: str, root: pathlib.Path | None = None) -> list[str]:
    """発注元が承認する 1 枚に出せない語: 客先に出せない語の全部と、社内の値（単金・利益率・工数など）・開発の手順の語。案件の許す語は除く。"""
    allow = project_words(root)[1]
    text = allow.sub("\0", str(text)) if allow else str(text)
    rx = _pats(root).get("decision") or _patterns(HERE / FILE)["decision"]
    return sorted({*find(text, root), *(m.group(0) for m in rx.finditer(text))})


def overview_words(text: str, root: pathlib.Path | None = None) -> list[str]:
    """案件概要の文にある、はじめて参画する人に通じない作り方の語。"""
    path = pathlib.Path(root) / FILE if root else HERE / FILE
    rx = _patterns(path if path.is_file() else HERE / FILE).get("overview") or _patterns(HERE / FILE)["overview"]
    return sorted({m.group(0) for m in rx.finditer(str(text))})


def program_words(text: str, root: pathlib.Path | None = None) -> list[str]:
    """プログラム一覧の本に出せない語: 客先に出せない語の全部と、ソースの説明に混じる開発の手順の語（PR・GitHub）。案件の許す語は除く。"""
    allow = project_words(root)[1]
    left = allow.sub("\0", str(text)) if allow else str(text)
    rx = _pats(root).get("programs") or _patterns(HERE / FILE)["programs"]
    return sorted({*find(text, root), *(m.group(0) for m in rx.finditer(left))})


def _pats(root: pathlib.Path | None) -> dict[str, re.Pattern]:
    path = pathlib.Path(root) / FILE if root else HERE / FILE
    return _patterns(path if path.is_file() else HERE / FILE)


def find(text: str, root: pathlib.Path | None = None, definition: bool = False, changes: bool = False) -> list[str]:
    """text にある社内の語（重複なし・並び順）。definition: 成果物定義書の追加の語も当てる。changes: 追加開発の変更の欄の追加の語も当てる。root: 案件（語の表・案件の語・体制を読む）。"""
    pats, (add, allow) = _pats(root), project_words(root)
    text = allow.sub("\0", str(text)) if allow else str(text)
    hits = {m.group(0) for k in ("all",) + (("definition",) if definition else ()) for m in pats[k].finditer(text)}
    if changes:     # 案件の語の表がこの組を持つ前の物なら、道具のある側の物を使う
        hits |= {m.group(0) for m in (pats.get("changes") or _patterns(HERE / FILE)["changes"]).finditer(text)}
    hits |= {m.group(0) for m in add.finditer(text)} if add else set()
    teams = {m.group(0) for m in pats["team"].finditer(text)}
    if teams:
        roles = role_names(root)
        hits |= {t for t in teams if not any(t in r for r in roles)}
    return sorted(h for h in hits if h)


def values_of(data) -> str:
    """原本のデータの値だけを 1 行ずつ並べる（欄の名前は客先向けの文書に出ないので、find に渡さない）。"""
    if isinstance(data, dict):
        data = list(data.values())
    return "\n".join(values_of(x) for x in data) if isinstance(data, list) else "" if data is None else str(data)


def broken(text: str, root: pathlib.Path | None = None) -> list[str]:
    """番号や名前を消した跡の壊れた文（前後の字を付けて返す）。案件の許す語は除く。"""
    out, allow = [], project_words(root)[1]
    for ln in (allow.sub("…", str(text)) if allow else str(text)).split("\n"):
        out += [f"「{ln[max(0, m.start() - 8):m.end() + 8].strip()}」" for m in _pats(root)["broken"].finditer(ln)]
    return list(dict.fromkeys(out))


def comments_of(text: str) -> list[str]:
    """css・js のコメント（js は行の頭の // だけ）。"""
    return re.findall(r"(?s)/\*.*?\*/", text) + re.findall(r"(?m)^\s*//.*$", text)


def text_of(path: pathlib.Path, data: bytes | None = None) -> str:
    """画面に出る文字と、開けば読める文字（入力規則の文・コメント・ノート・説明の字）。書式で分かれた語はつなげる。
    data を渡すと、ファイルを開かずにその中身を読む（前の版の中身。path は名前と拡張子だけを使う）。"""
    def words_in() -> str:
        return path.read_text(encoding="utf-8", errors="replace") if data is None else data.decode("utf-8", "replace")
    if path.suffix in ASSETS:
        return "\n".join(comments_of(words_in()))
    if path.suffix == ".html":
        raw = words_in()
        raw = re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", raw)
        notes = re.findall(r"(?s)<!--(.*?)-->", raw) + re.findall(r'\s(?:title|alt|aria-label|placeholder)="([^"]*)"', raw)
        body = re.sub(r"(?s)<!--.*?-->", "", raw)
        body = re.sub(r"<[^>]+>", "", re.sub(r"</(?:p|li|td|th|dt|dd|h\d|div|text|title|desc|option|summary|figcaption|caption)>|<br\s*/?>", "\n", body))
        return html.unescape("\n".join([body, *notes]))
    out = []
    with zipfile.ZipFile(path if data is None else io.BytesIO(data)) as z:
        for name in z.namelist():
            if name.endswith(".xml") and name.startswith(PARTS[path.suffix]):
                for block in ElementTree.fromstring(z.read(name)).iter():
                    tag = block.tag.rsplit("}", 1)[-1]
                    if tag in BLOCKS:
                        out.append("".join(t.text or "" for t in block.iter() if t.tag.rsplit("}", 1)[-1] == "t") or (block.text or "" if tag == "text" else ""))
                    elif tag == "dataValidation":
                        out += [block.get(k) for k in RULE_TEXT if block.get(k)]
    return "\n".join(out)


def internal_ids(root: pathlib.Path | None = None) -> set[str]:
    """目録で向き先が社内の文書の ID。案件に目録が無ければ、道具のある側の目録を読む。"""
    for base in ([pathlib.Path(root)] if root else []) + [HERE]:
        try:
            doc = yaml.safe_load((base / CATALOG).read_text(encoding="utf-8"))
        except (OSError, yaml.YAMLError):
            continue
        rows = doc.get("documents") if isinstance(doc, dict) else None
        return {str(d.get("id")) for d in rows or [] if isinstance(d, dict) and str(d.get("audience") or "") == "社内"}
    return set()


def is_internal(rel: pathlib.PurePath, internal: set[str], inside: set[str]) -> bool:
    """社内向けのファイルか。internal は案件が内部管理と決めた文書、inside は目録の向き先が社内の文書（公開に出すと決めた版は名前の頭に _ が無く、客先も読める）。
    客先向けの文書に付く社内用の別のファイル（内部問合せ一覧・社内の指摘表）と、原本との対応の頁（_trace.html）は、道具が付ける名前で見分ける。"""
    name = rel.name
    doc = name.lstrip("_").split("_")[0].removesuffix(rel.suffix)
    if doc in internal:
        return True
    return name.startswith("_") and (name == "_trace.html" or doc in inside or "社内" in name or "内部" in name)


def doc_key(name: str) -> str:
    """同じ文書を指す名前（文書 ID。番号の無いファイルは名前そのもの）。改名や形の違い（HTML と Office）をまたいで比べる。"""
    return name.lstrip("_").split("_")[0].split(".")[0]


def tally(path: pathlib.Path, root: pathlib.Path | None = None, data: bytes | None = None) -> collections.Counter:
    """path にある社内の語と壊れた文の数（語 → 出る回数）。比べる前後で、増えた分を見分ける。"""
    text, got = text_of(path, data), collections.Counter()
    words = find(text, root, path.name.split("_")[0] == DEFINITION_DOC)
    if path.suffix == ".html" and doc_key(path.name) == OVERVIEW_DOC:
        words = [*words, *overview_words(text, root)]
    for w in set(words):
        got[w] = text.count(w)
    allow = project_words(root)[1]
    for ln in (allow.sub("…", text) if allow else text).split("\n"):
        got.update(m.group(0) for m in _pats(root)["broken"].finditer(ln))
    return got


def scan(out: pathlib.Path, internal: set[str] = frozenset(), root: pathlib.Path | None = None) -> dict[str, list[str]]:
    """deliverables/ の客先向けの文書で見つかった語と壊れた文（相対パス → 語）。internal は内部管理の成果物の ID（目録で社内の文書に足す）。"""
    hits = {}
    inside = internal_ids(root)
    for path in sorted(out.rglob("*")):
        rel = path.relative_to(out)
        over = overview_words(text_of(path), root) if path.suffix == ".html" and path.name.lstrip("_").split("_")[0] == OVERVIEW_DOC else []
        if over:
            hits[rel.as_posix()] = over
        if path.suffix not in (".html", *PARTS, *ASSETS) or path.name.startswith("~$") or is_internal(rel, internal, inside):
            continue
        text = text_of(path)
        words = find(text, root, path.name.split("_")[0] == DEFINITION_DOC) + broken(text, root)
        if words:
            hits[rel.as_posix()] = sorted({*words, *over})
    return hits
