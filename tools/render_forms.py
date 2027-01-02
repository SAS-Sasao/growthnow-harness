"""render_forms — 様式（Word・Excel のファイル）に原本の YAML を流し込む。tools/render.py と tools/spec_check.py から使う。

様式は 2 か所から来る。どちらも同じ書き方（文書の `form` と `parts`）で、同じ処理で流し込む。

- 公的な様式: `templates/public/`（汎用版が配る）。対応表は `docs/documents.yaml`
- 案件の様式: `docs/templates/`（発注元・社内の様式を置く）。対応表は `docs/templates/templates.yaml`
  同じ文書の id があれば案件の様式が勝つ。新しい id を書けば文書が増える（load_catalog）

Word（form.kind: docx）
  - 様式の見出しを残し、見出しの下の例文・例の表・コメントを消して、章（parts）の原本を入れる
  - 章は `heading`（見出しの文字列。同じ文字列が 2 つあるときは「親/子」か番号）で見出しを探す。省略すると `name`
  - 原本の無い節は「未記入（…）」と書く。表紙とヘッダは `replace` で差し替える。末尾に出典と加工した旨を書く
Excel（form.kind: xlsx）
  - `sheets`: シート・見出しの行・列（見出しの文字列か列の記号）→ 項目。行を足していく
  - `writer`: 決まった書き方（wbs・nfr_grade。公的な様式の WBS 例と非機能要求グレードの活用シート用）
見つからない見出し・シート・列は飛ばさず、warnings に入れる（render の出力と spec_check の X1 に出る）。
体裁（列幅・折り返し・行の高さ・印刷・表の列幅）は tools/doc_layout.py の既定で整え、文書の layout で上書きできる。
選択肢の列には、docs/lists.yaml の一覧からプルダウン（入力規則）を付ける（文書・シートの lists）。
生成物は毎回同じ中身にする（日付は原本の最終コミット日。zip の時刻も固定する）。
"""
from __future__ import annotations

import copy
import datetime as dt
import functools
import io
import pathlib
import re
import zipfile

import source_yaml as yaml


import doc_layout as DL
import doc_style as ST
import origins
import estimate
import people
import revisions as REV

FIXED_ZIP_TIME = (1980, 1, 1, 0, 0, 0)
LIST_SPARE = 200    # プルダウンを付ける行: 表の最終行 + この行数（後から行を足しても選べるように）
GENERATOR = ""   # 作成者・更新者の属性は空にする（発注元が読むファイルに道具の名前を残さない。人が直せば名前が入る: tools/doc_import.py）
CATALOG = "docs/documents.yaml"
LOCAL_CATALOG = "docs/templates/templates.yaml"
NUM_RE = re.compile(r"\d+(\.\d+)*")
VERSION_RE = re.compile(r"v\d+案?（承認(?:済|前)）|(?:req|spec)/v[\w.]+（承認済み?）|作業中（[^）]*）")
DATE_RES = (re.compile(r"((?:原本の日付|更新日)(?:</dt><dd>|: |：)?)(?:\d{4}-\d{2}-\d{2}|未コミット)"),
            re.compile(r"(?:\d{4}年\d{1,2}月\d{1,2}日|未コミット)(?=（\{版\}）)"))


# ---------------------------------------------------------------- 目録
def _load(path: pathlib.Path):
    try:
        return yaml.safe_load(path.read_text(encoding="utf-8")) or {}
    except (OSError, yaml.YAMLError):
        return {}


def load_catalog(root: pathlib.Path) -> tuple[dict, list[str]]:
    """documents.yaml に docs/templates/templates.yaml を重ねた目録。同じ id は案件の様式の値で上書きする。"""
    base = _load(root / CATALOG) if (root / CATALOG).exists() else {}
    base = base if isinstance(base, dict) else {}
    docs = [dict(d) for d in base.get("documents") or [] if isinstance(d, dict)]
    notes = []
    local = root / LOCAL_CATALOG
    if local.exists():
        extra = _load(local)
        if not isinstance(extra, dict):
            notes.append(f"{LOCAL_CATALOG}: 読めない")
            extra = {}
        idx = {d.get("id"): i for i, d in enumerate(docs)}
        for d in extra.get("documents") or []:
            if not isinstance(d, dict) or not d.get("id"):
                notes.append(f"{LOCAL_CATALOG}: id の無い文書がある")
                continue
            d = dict(d, origin=LOCAL_CATALOG)
            if d["id"] in idx:
                docs[idx[d["id"]]] = {**docs[idx[d["id"]]], **d}
            else:
                docs.append({"stage": "共通", "formats": [d.get("form", {}).get("kind", "docx")], **d})
    import tailor   # 案件ごとのテーラリング（作らない文書・顧客提示・Pages）を各文書に付ける
    return tailor.annotate(root, {**base, "documents": docs}), notes


def form_path(root: pathlib.Path, tool_root: pathlib.Path, rel: str) -> pathlib.Path | None:
    """様式のファイル。案件のリポジトリに無ければ、ツールのあるリポジトリのものを使う（テスト用）。"""
    for base in (root, tool_root):
        p = base / rel
        if p.exists():
            return p
    return None


# ---------------------------------------------------------------- 共通
def stamp(date: str) -> dt.datetime:
    try:
        return dt.datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return dt.datetime(2000, 1, 1)


def fix_zip(path: pathlib.Path, when: dt.datetime | None = None) -> None:
    """zip の中の時刻と、文書のプロパティの作成・更新の日時を固定し、同じ中身なら同じバイト列にする（Git の差分を出さない）。"""
    with zipfile.ZipFile(path) as z:
        items = [(i.filename, z.read(i.filename)) for i in z.infolist()]
    if when is not None:
        iso = when.strftime("%Y-%m-%dT%H:%M:%SZ").encode()
        items = [(n, re.sub(rb"(<dcterms:(?:created|modified)[^>]*>)[^<]*(</dcterms:)", rb"\g<1>" + iso + rb"\g<2>", b)
                  if n == "docProps/core.xml" else b) for n, b in items]
    with zipfile.ZipFile(path, "w", zipfile.ZIP_DEFLATED) as z:
        for name, data in items:
            info = zipfile.ZipInfo(name, date_time=FIXED_ZIP_TIME)
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o644 << 16
            z.writestr(info, data)


# 公的な様式に埋まった、元の機関の機密ラベルの印（様式を配る機関の組織のもので、案件の成果物の区分ではない）
LABELS_IN_FILE = ((rb'<Relationship [^>]*Target="/?docMetadata/LabelInfo\.xml"[^>]*/>', "_rels/.rels"),
                  (rb'<Override PartName="/docMetadata/LabelInfo\.xml"[^>]*/>', "[Content_Types].xml"),
                  (rb'<property [^>]*name="MSIP_[^>]*>.*?</property>', "docProps/custom.xml"))


def strip_parts(path: pathlib.Path, marks: tuple = LABELS_IN_FILE) -> None:
    """Office のファイルから、機密ラベルの部品と marks（消す形, どの部品か）の物を落とす。ほかの中身と zip の中の時刻は変えない。"""
    with zipfile.ZipFile(path) as z:
        items = [(i, z.read(i.filename)) for i in z.infolist()]
    kept = []
    for info, data in items:
        if info.filename == "docMetadata/LabelInfo.xml":
            continue
        for pattern, where in marks:
            if info.filename.startswith(where):
                data = re.sub(pattern, b"", data, flags=re.S)
        kept.append((info, data))
    if [d for _, d in kept] == [d for _, d in items]:
        return
    with zipfile.ZipFile(path, "w") as z:
        for info, data in kept:
            z.writestr(info, data)


def fill_text(text: str, ctx: dict) -> str:
    for k, v in ctx.items():
        text = text.replace("{" + k + "}", str(v))
    return text


def field(row: dict, path: str):
    v = row
    for k in str(path).split("."):
        v = v.get(k) if isinstance(v, dict) else None
    return v


# ---------------------------------------------------------------- 人が読む面の言葉（オーナー指示 2026-12-19）
# 1. YAML を参照・出典として書かない（社内の原本の場所は読み手に要らない）。ファイル名は文書の名前に置き換え、場所の注記は消す
# 2. 人は ID で見せない（「SH-16」ではなく「開発側の PM」。tools/people.py）

PEOPLE = people.People()          # fill / render が原本の stakeholders.yaml から読み込む
NAMES = people.Names()            # 文の列の ID を日本語に（render が people.load_names で入れる）
REVISIONS: list[list[str]] | None = None   # いま作っている文書の改版履歴の行（revisions.COLUMNS の順）。render が文書ごとに入れる
BYLINE: list[tuple[str, str]] = []   # 同じ文書の表紙の人（revisions.byline）。表紙の無い Excel の改版履歴のシートに出す
REF = None                        # 根拠の ID → 文書の名前と節（refs.Refs。render が入れる）
REV_HEAD = REV.HEAD
WORD_WIDTHS = [0.9, 2.35, 2.3, 3.6, 2.2, 2.2, 2.2]   # Word の末尾に足す改版履歴の表の列の幅の比（revisions.COLUMNS の順）
SAY_FIELDS = {"description", "purpose", "problem", "change", "as_is", "to_be", "detail", "summary", "text", "task",
              "requirement", "proposal", "answer", "reason", "effect", "action", "mitigation", "note", "notes",
              "rules", "rule", "exceptions", "exception", "conditions", "risk", "issue", "title", "what"}


def say(v) -> str | None:
    """文の列の値: 人は呼び名、YAML は出さず、名前の ID は名前に・参照だけの ID は消す（people.Names.prose）。"""
    t = flat(v)
    return NAMES.prose(t) if t else t
YAML_TITLES: dict[str, str] = {}  # ファイル名 → 文書の中の名前（render.TITLES を render が入れる）
YAML_PATH = re.compile(r"(?:[\w.\-]+/)*([\w.\-]+\.ya?ml)\b(\s*(?:を参照|を見る|参照))?")
YAML_PHRASES = (("本案件の原本の YAML を流し込んだ", "本案件の内容を入れた"), ("原本の YAML", "本案件の内容"))


def human(text) -> str:
    """人が読む面に出す文字: 人の ID を呼び名に、YAML のファイル名を文書の中の名前に（知らないファイルは消す）。"""
    if text is None:
        return ""
    s = REV.gate_words(PEOPLE.humanize(str(text)))
    for a, b in YAML_PHRASES:
        s = s.replace(a, b)
    hit = ".yaml" in s or ".yml" in s or "templates/" in s
    if ".yaml" in s or ".yml" in s:
        s = YAML_PATH.sub(lambda m: f"「{YAML_TITLES[m.group(1)]}」{m.group(2) or ''}" if m.group(1) in YAML_TITLES else "", s)
        s = re.sub(r"\s{2,}", " ", s)
    if hit:
        s = re.sub(r"(?<![:/\w.])[\w\-]+(?:/[\w\-]+)*/(?=[（(）)\s]|$)", "", s)   # 原本の置き場所（templates/slides/ 等）
        s = re.sub(r"([（(])\s*[。、・]\s*", r"\1", s)
        s = re.sub(r"[（(]\s*[）)]|参照:\s*(?=$|[、。・\s])", "", s).strip()
        s = re.sub(r"\s+（", "（", s)
        s = re.sub(r"」\s+(?=[ぁ-んァ-ヶ一-龠（(])", "」", s)
        s = re.sub(r"(?<=[ぁ-んァ-ヶ一-龠])\s+「", "「", s)
    return s


def source_text(v) -> str:
    """出典の dict（file・at）: RFP などの文書の場所だけを出す（原本の YAML の場所は出さない）。"""
    f = str(v.get("file") or "")
    at = flat(v.get("at") or v.get("where") or v.get("section") or v.get("loc"))   # 原本の多くは loc（§1.3 第 1 項）
    if f.endswith((".yaml", ".yml")):   # 原本の中の場所は読み手に意味が無い
        return ""
    # 案件の入力の文書（project.yaml の inputs）なら、その短い名前（RFP など）
    inp = next((x for x in (REF.inputs.values() if REF is not None else []) if x.get("file") and x["file"] == f), None)
    name = inp["label"] if inp else "RFP" if "rfp" in f.lower() else (f.rsplit("/", 1)[-1] if f else "")
    return " ".join(x for x in (name, at) if x)


def flat_short(v) -> str | None:
    """人の ID（とその並び）を短い呼び名（label）に。人の ID でなければ flat と同じ。表の狭い列に使う。"""
    vals = v if isinstance(v, list) else [v]
    if v not in (None, "", []) and all(isinstance(x, str) and people.SH_ID.fullmatch(x.strip()) for x in vals):
        return "・".join(PEOPLE.names(vals, short=True))
    return flat(v)


def flat_abbr(v) -> str | None:
    """人の ID（とその並び）を表の狭い列の呼び名（abbr → label）に。人の ID でなければ flat と同じ。WBS のチーム・担当者に使う。"""
    vals = v if isinstance(v, list) else [v]
    if v not in (None, "", []) and all(isinstance(x, str) and people.SH_ID.fullmatch(x.strip()) for x in vals):
        return "・".join(PEOPLE.abbr(x) for x in vals)
    return flat(v)


def flat(v) -> str | None:
    if v in (None, "", [], {}):
        return None
    if isinstance(v, list):
        if all(isinstance(x, str) and people.SH_ID.fullmatch(x.strip()) for x in v):
            return "・".join(PEOPLE.names(v))
        return ", ".join(flat(x) or "" for x in v)
    if isinstance(v, dict):
        if "text" in v:
            return human(v["text"])
        if "file" in v:
            return source_text(v) or None
        return "; ".join(f"{k}: {flat(x)}" for k, x in v.items())
    return human(v)


def match_where(row: dict, where: dict) -> bool:
    for k, want in (where or {}).items():
        got = field(row, k)
        if isinstance(want, list):
            if got not in want:
                return False
        elif got != want:
            return False
    return True


def pick(src: dict, part: dict) -> list[tuple[str, object]]:
    """章の定義（key・where・cols）で、原本の YAML から入れる値を選ぶ。[(key, 値)]"""
    keys = part.get("key")
    keys = [keys] if isinstance(keys, str) else (keys or [k for k in src if k not in ("meta", "diagram")])
    where, cols = part.get("where") or {}, part.get("cols")
    out = []
    for k in keys:
        v = src.get(k)
        if v in (None, "", [], {}):
            continue
        if isinstance(v, list) and v and all(isinstance(x, dict) for x in v):
            rows = [r for r in v if match_where(r, where)]
            if cols:
                rows = [{c: r.get(c) for c in cols if c in r} for r in rows]
            if rows:
                out.append((k, rows))
        elif not where:
            out.append((k, v))
    return out


def sources_of(srcs: dict, parts: dict, d: dict, num: str) -> list[tuple[str, dict]]:
    return [(r, srcs[r]) for r in parts.get((d["id"], str(num)), [])
            if isinstance(srcs.get(r), dict) and not srcs[r].get("_broken")]


# ---------------------------------------------------------------- Word: 見出し
def headings(doc, form: dict) -> list[dict]:
    """様式の見出し（top から depth 段まで）。番号は様式の自動番号と同じ数え方。"""
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    top, depth = int(form.get("top", 1)), int(form.get("depth", 3))
    pat = re.compile(form.get("heading_style") or r"^Heading (\d+)$")
    heads, cnt, stack = [], [0] * 12, []
    names: dict[str | None, str] = {}   # 段落の体裁の ID → 名前（python-docx は段落ごとに、文書の体裁の一覧を初めから探す）
    for el in doc.element.body.iterchildren():
        if el.tag != qn("w:p"):
            continue
        p = Paragraph(el, doc._body)
        sid = el.style
        if sid not in names:
            names[sid] = p.style.name if p.style is not None else ""
        m = pat.match(names[sid])
        if not m or not p.text.strip():
            continue
        lv = int(m.group(1)) - top + 1
        h = {"lv": lv, "text": p.text.strip(), "el": el, "keep": 1 <= lv <= depth}
        if h["keep"]:
            cnt[lv - 1] += 1
            cnt[lv:] = [0] * (12 - lv)
            h["num"] = ".".join(map(str, cnt[:lv]))
            stack = [a for a in stack if a["lv"] < lv]
            h["anc"] = list(stack)
            stack.append(h)
        heads.append(h)
    return heads


def find_heading(heads: list[dict], ref, hint: str | None = None) -> tuple[dict | None, str | None]:
    """見出しを探す。ref は番号（1.2.3）・文字列・「親/子」。見つからない・2 つあるときは理由を返す。"""
    ref = str(ref).strip()
    kept = [h for h in heads if h["keep"]]
    if NUM_RE.fullmatch(ref):
        c = [h for h in kept if h["num"] == ref]
    else:
        path = [s.strip() for s in ref.split("/")]

        def ok(h: dict) -> bool:
            if h["text"] != path[-1]:
                return False
            return len(path) == 1 or [a["text"] for a in h["anc"]][-(len(path) - 1):] == path[:-1]
        c = [h for h in kept if ok(h)]
        if len(c) > 1 and hint:
            c = [h for h in c if h["num"] == str(hint)] or c
    if not c:
        return None, f"見出し「{ref}」が様式に無い"
    if len(c) > 1:
        return None, f"見出し「{ref}」が {len(c)} つある（heading に「親/子」か番号を書く）"
    return c[0], None


# ---------------------------------------------------------------- Word: 流し込み
def _drop_comments(doc) -> None:
    from docx.oxml.ns import qn
    body = doc.element.body
    for tag in ("w:commentRangeStart", "w:commentRangeEnd"):
        for el in list(body.iter(qn(tag))):
            el.getparent().remove(el)
    for el in list(body.iter(qn("w:commentReference"))):
        run = el.getparent()
        run.remove(el)
        if run.tag == qn("w:r") and not [c for c in run if c.tag != qn("w:rPr")]:
            run.getparent().remove(run)
    for rid, rel in list(doc.part.rels.items()):
        if "comments" in rel.reltype.rsplit("/", 1)[-1].lower():
            del doc.part.rels[rid]


MC = "{http://schemas.openxmlformats.org/markup-compatibility/2006}AlternateContent"
WP_ANCHOR = "{http://schemas.openxmlformats.org/drawingml/2006/wordprocessingDrawing}anchor"


def _strip_drawings(el, anchored_only: bool) -> int:
    """段落から図を消す。anchored_only なら、浮いている図（注記の吹き出し・説明の枠）だけを消し、行内の図（ロゴなど）は残す。"""
    from docx.oxml.ns import qn
    n = 0
    for alt in list(el.iter(MC)):
        if not anchored_only or alt.find(".//" + WP_ANCHOR) is not None:
            alt.getparent().remove(alt)
            n += 1
    for tag in ("w:drawing", "w:pict"):
        for x in list(el.iter(qn(tag))):
            if tag == "w:pict" or not anchored_only or x.find(WP_ANCHOR) is not None:
                x.getparent().remove(x)
                n += 1
    return n


def _clear_table(tbl) -> None:
    """様式の表の見本の行を消す（見出しの行と、空にした 1 行を残す）。"""
    from docx.oxml.ns import qn
    rows = tbl.findall(qn("w:tr"))
    for tr in rows[2:]:
        tbl.remove(tr)
    if len(rows) > 1:
        for t in rows[1].iter(qn("w:t")):
            t.text = ""


def _drop_unused_media(doc) -> None:
    from docx.opc.constants import RELATIONSHIP_TYPE as RT
    xml = doc.element.xml
    for rid, rel in list(doc.part.rels.items()):
        if rel.reltype == RT.IMAGE and f'"{rid}"' not in xml:
            del doc.part.rels[rid]


def _toc_field(doc, levels: str) -> None:
    """様式の目次（古いページ番号の入った欄）を、Word が開いたときに作り直す目次の欄に置き換える。"""
    from docx.oxml import parse_xml
    from docx.oxml.ns import nsdecls, qn
    body = doc.element.body
    kids = list(body.iterchildren())
    start = next((i for i, el in enumerate(kids)
                  if "TOC" in "".join(t.text or "" for t in el.iter(qn("w:instrText")))), None)
    if start is None:
        return
    depth, end = 0, start
    for i in range(start, len(kids)):
        for fc in kids[i].iter(qn("w:fldChar")):
            t = fc.get(qn("w:fldCharType"))
            depth += 1 if t == "begin" else -1 if t == "end" else 0
        if depth <= 0:
            end = i
            break
    p = parse_xml(
        f'<w:p {nsdecls("w")}><w:r><w:fldChar w:fldCharType="begin" w:dirty="true"/></w:r>'
        f'<w:r><w:instrText xml:space="preserve"> TOC \\o "{levels}" \\h \\z \\u </w:instrText></w:r>'
        '<w:r><w:fldChar w:fldCharType="separate"/></w:r>'
        '<w:r><w:t>（目次は Word で開いたときに作り直す。作り直されないときは、ここを右クリックして「フィールド更新」）</w:t></w:r>'
        '<w:r><w:fldChar w:fldCharType="end"/></w:r></w:p>')
    kids[start].addprevious(p)
    for el in kids[start:end + 1]:
        body.remove(el)
    settings = doc.settings.element
    if settings.find(qn("w:updateFields")) is None:
        settings.append(parse_xml(f'<w:updateFields {nsdecls("w")} w:val="true"/>'))


def _set_text(p, text: str) -> None:
    from docx.oxml.ns import qn
    for br in list(p._p.iter(qn("w:br"))):
        br.getparent().remove(br)
    runs = p.runs
    if not runs:
        p.add_run(text)
        return
    runs[0].text = text
    for r in runs[1:]:
        r.text = ""


def _replace_in_runs(p, find: str, repl: str) -> bool:
    """段落の中の find を repl にする。文字の書式は、find の始まる run のものを使う。"""
    runs, hit, start = p.runs, False, 0
    while True:
        texts = [r.text for r in runs]
        full = "".join(texts)
        at = full.find(find, start)
        if at < 0 or not find:
            return hit
        pos, first = 0, None
        for k, t in enumerate(texts):
            a, b = pos, pos + len(t)
            if first is None and a <= at < b:
                first = k
                runs[k].text = t[:at - a] + repl + (t[at - a + len(find):] if at + len(find) <= b else "")
            elif first is not None and a < at + len(find):
                runs[k].text = t[max(0, at + len(find) - a):]
            pos = b
        hit, start = True, at + len(repl)   # 置き換えた文字の中は探さない（repl に find が入っていても止まる）


def _replace(doc, rules: list[dict], ctx: dict, before: set) -> list[str]:
    from docx.oxml.ns import qn
    from docx.text.paragraph import Paragraph
    paras = [p for p in doc.paragraphs if p._p in before]
    for rel in doc.part.rels.values():   # ヘッダ・フッタ（文字の枠の中の段落も含む）
        if rel.reltype.rsplit("/", 1)[-1] in ("header", "footer") and not rel.is_external:
            part = rel.target_part
            paras += [Paragraph(el, part) for el in part.element.iter(qn("w:p"))]
    used = set()
    for p in paras:
        t = p.text.strip()
        for i, rule in enumerate(rules):
            if "find" in rule:   # 段落の一部を置き換える（run をまたいでいてもよい）
                if _replace_in_runs(p, str(rule["find"]), fill_text(str(rule.get("text", "")), ctx)):
                    used.add(i)
            elif t and t.startswith(str(rule["match"])):
                _set_text(p, fill_text(str(rule.get("text", "")), ctx))
                used.add(i)
                break
    return [f"表紙・ヘッダに「{r.get('match', r.get('find'))}」の段落が無い" for i, r in enumerate(rules) if i not in used]


def _detach(el):
    el.getparent().remove(el)
    return el


def _left(t) -> None:
    """様式の本文が両端揃えだと、表の中の短い文字の字間が開いて読みにくいので、表の中は左揃えにする。"""
    from docx.enum.text import WD_ALIGN_PARAGRAPH
    for row in t.rows:
        for cell in row.cells:
            for p in cell.paragraphs:
                p.alignment = WD_ALIGN_PARAGRAPH.LEFT


def _rows_table(doc, rows: list[dict], h) -> list:
    cols = h["columns"](rows)
    lay = h.get("layout") or {}
    els = []
    if len(cols) <= int(lay.get("max_table_cols", 6)):
        t = doc.add_table(rows=1, cols=len(cols))
        labels = [h["labels"].get(c, c) for c in cols]
        for j, c in enumerate(cols):
            t.rows[0].cells[j].text = labels[j]
            for r in t.rows[0].cells[j].paragraphs[0].runs:
                r.bold = True
        for r in rows:
            cells = t.add_row().cells
            for j, c in enumerate(cols):
                cells[j].text = h["text_of"](r.get(c))
        DL.fit_table(doc, t, layout=lay, labels=labels, total=h.get("width"))
        _left(t)
        els.append(_detach(t._tbl))
    else:   # 列が多いと読めないので、1 件ずつ「項目 | 値」の表にする
        for r in rows:
            p = doc.add_paragraph()
            p.add_run(str(r.get("id", ""))).bold = True
            els.append(_detach(p._p))
            t = doc.add_table(rows=0, cols=2)
            for c in cols:
                if c != "id" and r.get(c) not in (None, "", []):
                    cells = t.add_row().cells
                    cells[0].text, cells[1].text = h["labels"].get(c, c), h["text_of"](r.get(c))
            if t.rows:
                DL.fit_table(doc, t, layout=lay, total=h.get("width"), header=False)
                _left(t)
            els.append(_detach(t._tbl))
    return els


def _note(doc, text: str, italic: bool = False):
    p = doc.add_paragraph()
    p.add_run(text).italic = italic
    return _detach(p._p)


def _estimate_content(doc, key: str, val, src: dict, h) -> list | None:
    """客先向けの見積の節（金額のサマリと前提。単金・作業日数・人日は出さない）。ほかの組み立てに任せる節は None。"""
    parts = estimate.customer_parts(key, val, src, h.get("plan"))
    if parts is None:
        return None
    els = []
    for part in parts:
        if part[0] == "h":
            els.append(_note(doc, part[1], True))
        elif part[0] in ("p", "note"):
            els.append(_note(doc, part[1]))
        elif part[2]:
            els += _rows_table(doc, [dict(zip(part[1], r)) for r in part[2]], h)
    return els


def _section_content(doc, part: dict, plan: dict, h) -> list:
    """開発計画の節（tools/pj_manage.py。書いていない項目は既定）を様式の見出しの下に入れる。PJ 計画書の章と同じ中身。"""
    import pj_manage
    els = []
    for skey in part.get("dev_sections") or []:
        for p in pj_manage.section_parts(skey, plan, name=flat):
            if p[0] in ("p", "note", "empty", "lead"):
                if p[0] != "lead" and p[1]:
                    els.append(_note(doc, str(p[1])))
            elif p[0] == "h":
                els.append(_note(doc, str(p[1]), True))
            elif p[0] == "list":
                els += [_note(doc, str(x)) for x in p[1] if x]
            elif p[0] == "table" and p[2]:
                els += _rows_table(doc, [dict(zip(p[1], r)) for r in p[2]], h)
    return els


def _content(doc, part: dict, rels: list[tuple[str, dict]], no_meta: set, h) -> list:
    if part.get("dev_sections"):
        return _section_content(doc, part, next((s for r, s in rels if pathlib.PurePosixPath(r).name == "plan.yaml"), {}), h) if rels else []
    els = []
    for rel, src in rels:
        if pathlib.PurePosixPath(rel).name == "inquiries.yaml":
            src = origins.without_summary(src)
        for key, val in pick(src, part):
            if pathlib.PurePosixPath(rel).name == "estimate.yaml":   # 客先向けの見積（tools/estimate.py）
                got = _estimate_content(doc, key, val, src, h)
                if got is not None:
                    els += got
                    continue
                if key == "costs":
                    val = estimate.mask_costs(val)   # 人の作業の費用は単価と数量を出さない
                if key == "assumptions":
                    val = estimate.assumptions_shown(val)
            note = None
            if key == "costs" and isinstance(val, list):
                note = estimate.monthly_note(val)
                val = estimate.costs_shown(val)   # 費用の金額は千円
            with h["file_labels"](rel):   # no・yes などの見出しは原本の種類ごとに違う（render.FILE_LABELS）
                els.append(_note(doc, str(h['labels'].get(key, key)), True))   # 原本の YAML の場所は書かない
                if isinstance(val, list) and val and all(isinstance(x, dict) for x in val):
                    els += _rows_table(doc, val, h)
                else:
                    els.append(_note(doc, h["text_of"](val)))
            if note:
                els.append(_note(doc, note))
    return els


def fill_docx(form: dict, tpl: pathlib.Path, d: dict, parts: dict, srcs: dict, no_meta: set,
              ctx: dict, path: pathlib.Path, h: dict) -> dict:
    from docx import Document
    from docx.oxml.ns import qn
    doc = Document(str(tpl))
    lay = d.get("layout") or {}
    if lay.get("orientation") == "landscape":
        DL.set_landscape(doc)
    h = {**h, "layout": lay, "width": min(DL.text_width_twips(s) for s in doc.sections),
         "plan": next((v for r, v in srcs.items() if pathlib.PurePosixPath(r).name == "plan.yaml" and isinstance(v, dict)), None)}
    body = doc.element.body
    top, depth = int(form.get("top", 1)), int(form.get("depth", 3))
    warnings: list[str] = []
    _drop_comments(doc)
    if form.get("cut_before"):   # 表紙より前にある様式の説明のページ（「本資料の見方」等）を、節の区切りごと消す
        want = _norm(form["cut_before"])
        kids = list(body.iterchildren())
        hit = next((i for i, el in enumerate(kids) if el.tag == qn("w:p") and
                    _norm("".join(t.text or "" for t in el.iter(qn("w:t")))) == want), None)
        if hit is None:
            warnings.append(f"cut_before: 「{form['cut_before']}」の段落が無い（表紙より前を消さなかった）")
        else:
            for el in kids[:hit]:
                if el.tag != qn("w:sectPr"):
                    body.remove(el)
    _toc_field(doc, f"{top}-{top + depth - 1}")
    heads = headings(doc, form)
    if not heads:
        return {"warnings": [f"{tpl.name}: 見出しが無い（form.heading_style を確かめる）"], "skipped": True}
    first = heads[0]["el"]

    before = set()
    for el in body.iterchildren():
        if el is first:
            break
        before.add(el)
    warnings += _replace(doc, form.get("replace") or [], ctx, before)
    for el in before:   # 表紙の前にある様式の説明（浮いている図）と、見本の行の入った表
        _strip_drawings(el, anchored_only=True)
        if el.tag == qn("w:tbl") and form.get("clear_cover_tables"):
            _clear_table(el)

    def resolve_all(refs, what):
        out = []
        for ref in refs or []:
            x, why = find_heading(heads, ref)
            if x:
                out.append(x)
            else:
                warnings.append(f"{what}: {why}")
        return out

    dropped = resolve_all(form.get("drop"), "drop")
    drop_ids = {id(x) for x in dropped}
    keep = [x for x in heads if x["keep"] and id(x) not in drop_ids and not any(id(a) in drop_ids for a in x["anc"])]
    keep_els = {x["el"] for x in keep}
    started = False
    for el in list(body.iterchildren()):
        started = started or el is first
        if not started or el.tag == qn("w:sectPr") or el in keep_els:
            continue
        if el.find(qn("w:pPr") + "/" + qn("w:sectPr")) is not None:   # 節の区切りは残す（中身だけ消す）
            for c in [c for c in el if c.tag != qn("w:pPr")]:
                el.remove(c)
            continue
        body.remove(el)
    for el in keep_els:   # 見出しに付いた説明の枠（記載例・解説書の参照）
        _strip_drawings(el, anchored_only=False)
    _drop_unused_media(doc)

    filled, mapped = set(), set()
    for part in d.get("parts") or []:
        num = str(part["part"])
        x, why = find_heading(keep, part.get("heading") or part["name"], hint=num)
        if x is None:
            warnings.append(f"章 {num}（{part['name']}）: {why}")
            continue
        mapped.add(id(x))
        rels = sources_of(srcs, parts, d, num)
        els = _content(doc, part, rels, no_meta, h)
        if els:
            filled.add(id(x))
        else:
            names = [r for r, _ in rels]
            els = [_note(doc, "未記入（本案件に該当する項目が無い）" if names else "未記入（本案件の内容がまだ無い）")]
        cur = x["el"]
        for el in els:
            cur.addnext(el)
            cur = el

    public = {id(x) for x in resolve_all(form.get("public_sector"), "public_sector")}
    counts = {"headings": len(keep), "filled": len(filled), "empty": 0, "public": 0, "covered": 0}
    for i, x in enumerate(keep):
        has_child = i + 1 < len(keep) and keep[i + 1]["lv"] > x["lv"]
        if id(x) in mapped or has_child:
            continue
        anc = next((a for a in reversed(x["anc"]) if id(a) in filled), None)
        if id(x) in public or any(id(a) in public for a in x["anc"]):
            text, k = "未記入（行政機関向けの節。民間の案件のため対象外の見込み・未確認）", "public"
        elif anc:
            text, k = f"未記入（上位の節 {anc['num']} {anc['text']} にまとめて記載）", "covered"
        else:
            text, k = "未記入（本案件に対応する項目が無い）", "empty"
        counts[k] += 1
        x["el"].addnext(_note(doc, text))

    revs = ctx.get("revisions", REVISIONS)
    if revs is not None:   # 改版履歴: 様式に欄（版数・改訂の表）があればそこ、無ければ末尾（オーナー 2026-12-20）
        if not _fill_revision_table(doc, revs):
            _append_revisions(doc, revs, h)
    note = human(fill_text(form.get("source_note", ""), ctx))
    p = doc.add_paragraph()
    p.add_run("出典").bold = True
    if note:
        doc.add_paragraph(note)
    doc.add_paragraph(f"更新日: {ctx['date']}。")

    cp = doc.core_properties
    when = stamp(ctx["date"])
    cp.title, cp.author, cp.last_modified_by = d["name"], GENERATOR, GENERATOR
    cp.created = cp.modified = cp.last_printed = when
    cp.revision = 1
    cp.comments = note
    cp.subject = cp.keywords = cp.category = ""
    doc.save(str(path))
    fix_zip(path, when)
    return {**counts, "warnings": warnings}


# ---------------------------------------------------------------- Excel
def _norm(s) -> str:
    return re.sub(r"\s+", "", str(s or ""))


def _put(ws, row: int, col: int, value) -> None:
    from openpyxl.styles import Alignment
    c = ws.cell(row=row, column=col, value=flat(value))
    al = c.alignment
    c.alignment = Alignment(horizontal=al.horizontal, vertical="top", wrap_text=True)


def _style_row(ws, src_row: int, dst_row: int, max_col: int) -> None:
    if src_row == dst_row:
        return
    for c in range(1, max_col + 1):
        s = ws.cell(row=src_row, column=c)
        if s.has_style:
            ws.cell(row=dst_row, column=c)._style = copy.copy(s._style)
    if ws.row_dimensions[src_row].height:
        ws.row_dimensions[dst_row].height = ws.row_dimensions[src_row].height


def _unmerge(ws, rows: tuple[int, int], cols: tuple[int, int]) -> None:
    for m in list(ws.merged_cells.ranges):
        if m.min_row <= rows[1] and m.max_row >= rows[0] and m.min_col <= cols[1] and m.max_col >= cols[0]:
            ws.unmerge_cells(str(m))


def find_column(ws, ref, header_rows: tuple[int, int]) -> int | None:
    """列の記号（E）か見出しの文字列（前方一致・空白を無視）で列を探す。"""
    from openpyxl.utils import column_index_from_string
    ref = str(ref)
    if re.fullmatch(r"[A-Z]{1,3}", ref):
        return column_index_from_string(ref)
    want = _norm(ref)
    cells = [(c, _norm(ws.cell(row=r, column=c).value)) for r in range(header_rows[0], header_rows[1] + 1)
             for c in range(1, ws.max_column + 1)]
    for exact in (True, False):   # 同じ文字列の見出しを先に、無ければ前方一致
        for c, v in cells:
            if v and (v == want if exact else v.startswith(want)):
                return c
    return None


def check_sheet(wb, spec: dict) -> list[str]:
    name = spec.get("sheet")
    if name not in wb.sheetnames:
        return [f"シート「{name}」が様式に無い（ある: {', '.join(wb.sheetnames)}）"]
    ws = wb[name]
    hr = int(spec.get("header_row", 1))
    sr = int(spec.get("start_row", hr + 1))
    return [f"シート「{name}」: 列「{ref}」が見出しの行 {hr}〜{sr - 1} に無い"
            for ref in (spec.get("columns") or {}) if find_column(ws, ref, (hr, max(hr, sr - 1))) is None]


def _sheet_rows(wb, spec: dict, d: dict, parts: dict, srcs: dict, ctx: dict) -> tuple[int, list[str]]:
    """sheets の 1 つ: 見出しの行の下に、原本の行を 1 件 1 行で入れる。"""
    warnings = check_sheet(wb, spec)
    if spec.get("sheet") not in wb.sheetnames:
        return 0, warnings
    ws = wb[spec["sheet"]]
    hr = int(spec.get("header_row", 1))
    sr = int(spec.get("start_row", hr + 1))
    cols = {}
    for ref, fld in (spec.get("columns") or {}).items():
        c = find_column(ws, ref, (hr, max(hr, sr - 1)))
        if c:
            cols[c] = fld
    maxc = max([ws.max_column, *cols]) if cols else ws.max_column
    if spec.get("clear", True) and ws.max_row >= sr:
        _unmerge(ws, (sr, ws.max_row), (1, maxc))
        for r in range(sr, ws.max_row + 1):
            for c in cols:
                ws.cell(row=r, column=c).value = None
    part = {"key": spec.get("key", "items"), "where": spec.get("where")}
    rows = [r for _, s in sources_of(srcs, parts, d, str(spec.get("part", "1")))
            for _, v in pick(s, part) if isinstance(v, list) for r in v]
    conv = spec.get("map") or {}
    for i, row in enumerate(rows):
        r = sr + i
        _style_row(ws, sr, r, maxc)
        for c, fld in cols.items():
            v = field(row, fld)
            if fld in conv and flat(v) in conv[fld]:
                v = conv[fld][flat(v)]
            elif isinstance(fld, str) and fld.rsplit(".", 1)[-1] in SAY_FIELDS:
                v = say(v)
            _put(ws, r, c, v)
    for ref, text in (spec.get("cells") or {}).items():
        ws[ref] = fill_text(str(text), ctx)
    last = sr + max(len(rows), 1) - 1
    lay = DL.merged_layout(d.get("layout"), spec.get("rename") or spec.get("sheet"))
    DL.fit_rows(ws, sr, last, sorted(cols), lay)   # 見本の行の高さを写したままだと文字が切れる
    warnings += DL.apply_col_widths(ws, lay, (hr, max(hr, sr - 1)))
    DL.print_setup(ws, (hr, max(hr, sr - 1)), lay, freeze=f"A{sr}")
    warnings += apply_lists(wb, ws, spec.get("lists"), (hr, max(hr, sr - 1)), sr, last, ctx)
    if spec.get("rename"):
        ws.title = str(spec["rename"])
    return len(rows), warnings


def apply_lists(wb, ws, mapping, header_rows: tuple[int, int], first: int, last: int, ctx: dict) -> list[str]:
    """lists（列の見出しか記号 → 一覧の名前）の列に、プルダウンを最終行 + 余裕の行まで付ける。"""
    out = []
    lists = ctx.get("lists") or {}
    for ref, name in (mapping or {}).items():
        c = find_column(ws, ref, header_rows)
        if c is None:
            out.append(f"lists: 列「{ref}」がシート「{ws.title}」の見出しの行 {header_rows[0]}〜{header_rows[1]} に無い")
            continue
        w = DL.add_dropdown(wb, ws, c, first, last + LIST_SPARE, str(name), lists)
        if w:
            out.append(w)
    return out


def _wbs(wb, form, d, parts, srcs, ctx) -> tuple[dict, list[str]]:
    """DS-120「WBS例」: WBS の番号の深さで、レベル 1〜4 の No.・名称の列に入れる。ステークホルダーの列は担当と日程にする。"""
    ws = wb.worksheets[0]
    ws.title = "WBS"
    first = 7
    if ws.max_row > first:
        ws.delete_rows(first + 1, ws.max_row - first)
    _unmerge(ws, (2, ws.max_row), (9, 25))
    _unmerge(ws, (first, first), (1, 28))
    for c in range(1, 29):
        ws.cell(row=first, column=c).value = None
    for r in range(2, 7):
        for c in range(9, 26):
            ws.cell(row=r, column=c).value = None
    ws["A1"] = "デジタル庁 DS-120「WBS例」の様式に本案件の計画を入れた。ステークホルダーの列は、担当と日程の列に置き換えた"
    ws["I3"] = "担当と日程（本案件）"
    from openpyxl.styles import Alignment
    from openpyxl.utils import get_column_letter
    for col, label, width in zip(range(9, 17), ("担当", "開始", "終了", "先に終える作業", "フェーズゲート", "問合せ", "確認事項", "状態"),
                                 (10, 11, 11, 12, 9, 11, 11, 9)):
        c = ws.cell(row=6, column=col, value=label)
        c.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        ws.column_dimensions[get_column_letter(col)].width = width
    for col in range(17, 26):   # 使わないステークホルダーの列は隠す（空の枠が残って崩れて見えるため）
        ws.column_dimensions[get_column_letter(col)].hidden = True
    ws.cell(row=6, column=16)._style = copy.copy(ws.cell(row=6, column=15)._style)
    ws["Z3"], ws["AA3"], ws["AB3"] = "主なアウトプット", "補足説明", "出典"
    rows = []
    for _, src in sources_of(srcs, parts, d, "1"):
        outs: dict[str, list[str]] = {}
        for x in src.get("deliverables") or []:
            if isinstance(x, dict) and x.get("wbs") is not None:
                outs.setdefault(str(x["wbs"]), []).append(str(x.get("what", "")))
        rows += [(x, outs.get(str(x.get("wbs")), [])) for x in src.get("schedule") or [] if isinstance(x, dict)]
    for i, (x, outs) in enumerate(rows):
        r = first + i
        _style_row(ws, first, r, 28)
        wid = str(x.get("wbs", ""))
        lv = min(max(wid.count(".") + 1, 1), 4)
        _put(ws, r, 2 * lv - 1, wid)
        _put(ws, r, 2 * lv, say(x.get("task")))
        for col, key in zip(range(9, 17), ("by", "start", "end", "after", "gate", "inquiry", "question", "status")):
            _put(ws, r, col, x.get(key))
        _put(ws, r, 26, say("\n".join(outs)))
        _put(ws, r, 27, say(x.get("note")))
        _put(ws, r, 28, x.get("source"))
    if not rows:
        _put(ws, first, 2, "未記入（本案件の計画がまだ無い）")
    last = first + max(len(rows), 1) - 1
    lay = DL.merged_layout(d.get("layout"), ws.title)
    DL.fit_rows(ws, 6, 6, list(range(9, 17)), lay, grow_only=True)
    DL.fit_rows(ws, first, last, list(range(1, 29)), lay)
    DL.print_setup(ws, (2, 6), lay, freeze="A7")
    warns = apply_lists(wb, ws, form.get("lists"), (2, 6), first, last, ctx)
    return {"rows": len(rows)}, warns


def _nfr_grade(wb, form, d, parts, srcs, ctx) -> tuple[dict, list[str]]:
    """IPA 非機能要求グレード 2018 活用シート: NF の grade.id（項番）の行に、本案件の選択レベルを入れる。"""
    name = "非機能要求グレード活用シート"
    if name not in wb.sheetnames:
        return {"rows": 0}, [f"シート「{name}」が様式に無い"]
    ws = wb[name]
    # 様式に無い列を右に足す。見出しだけ自前の様式の体裁（style.yaml）にし、様式の列とは見分けがつくようにする
    ws.cell(row=1, column=26, value="本案件")
    ws.merge_cells(start_row=1, end_row=1, start_column=26, end_column=28)
    ST.excel_header(ws.cell(row=1, column=26))
    for col, label, width in ((26, "選択レベル", 10), (27, "条件・根拠（本案件の非機能要件）", 48), (28, "非機能要件の ID", 14)):
        c = ws.cell(row=2, column=col, value=label)
        ST.excel_header(c)
        ws.column_dimensions[c.column_letter].width = width
    rows = {str(ws.cell(row=r, column=1).value).strip(): r for r in range(3, ws.max_row + 1) if ws.cell(row=r, column=1).value}
    nfs = [x for _, s in sources_of(srcs, parts, d, "1") for x in s.get("items") or [] if isinstance(x, dict)]
    hit: dict[int, list[dict]] = {}
    rest, unknown = [], []
    for x in nfs:
        g = x.get("grade") if isinstance(x.get("grade"), dict) else None
        if not g or not g.get("id"):
            rest.append(x)
        elif str(g["id"]) not in rows:
            unknown.append(x)
        else:
            hit.setdefault(rows[str(g["id"])], []).append(x)
    for r, xs in hit.items():
        _put(ws, r, 26, " / ".join(str(x["grade"].get("level", "")) for x in xs))
        _put(ws, r, 27, "\n".join(f'{x.get("id")}: {x.get("requirement", "")}（目標: {flat(x.get("target")) or ""}）' for x in xs))
        _put(ws, r, 28, [x.get("id") for x in xs])
        for col in (26, 27, 28):   # 足した列の線は自前の表と同じ
            ws.cell(row=r, column=col).border = ST.excel_grid()
    lay = DL.merged_layout(d.get("layout"), name)
    last = max(rows.values()) if rows else 3
    for r in hit:
        DL.fit_rows(ws, r, r, [26, 27, 28], lay, grow_only=True)
    DL.print_setup(ws, (1, 2), lay, freeze=ws.freeze_panes or "B3")
    warns0 = apply_lists(wb, ws, {k: v for k, v in (form.get("lists") or {}).items() if k == "選択レベル"}, (1, 2), 3, last, ctx)
    ws2 = wb.create_sheet("グレードに対応していない NF")
    cols = [("id", "ID", 10), ("category", "分類", 18), ("requirement", "要件", 50), ("target", "目標", 30),
            ("measure", "測り方", 30), ("grade.id", "grade の項番（活用シートに無い）", 18)]
    for j, (_, label, width) in enumerate(cols, 1):
        c = ws2.cell(row=1, column=j, value=label)
        ws2.column_dimensions[c.column_letter].width = width
    for i, x in enumerate(unknown + rest, 2):
        for j, (key, _, _) in enumerate(cols, 1):
            _put(ws2, i, j, field(x, key))
    lay2 = DL.merged_layout(d.get("layout"), ws2.title)
    last2 = len(unknown + rest) + 1
    ST.excel_table(ws2, 1, 1, last2, len(cols), id_col=1)   # 様式に無いので足したシート: 自前の様式の体裁
    DL.fit_rows(ws2, 1, max(last2, 2), None, lay2)
    DL.print_setup(ws2, (1, 1), lay2, freeze="B2")
    warns = warns0 + apply_lists(wb, ws2, {k: v for k, v in (form.get("lists") or {}).items() if k != "選択レベル"},
                                 (1, 1), 2, max(last2, 2), ctx)
    warns += [f"NF {x.get('id')}: grade の項番 {x['grade'].get('id')} が活用シートに無い" for x in unknown]
    return {"rows": sum(len(v) for v in hit.values()), "no_grade": len(rest), "unknown_grade": len(unknown)}, warns


WRITERS = {"wbs": _wbs, "nfr_grade": _nfr_grade}


def fill_xlsx(form: dict, tpl: pathlib.Path, d: dict, parts: dict, srcs: dict, ctx: dict, path: pathlib.Path) -> dict:
    from openpyxl import load_workbook
    from openpyxl.styles import Alignment, Font
    wb = load_workbook(str(tpl))
    ST.quick_styles(wb)
    counts, warnings = {"rows": 0}, []
    if form.get("writer"):
        if form["writer"] not in WRITERS:
            warnings.append(f"writer「{form['writer']}」は無い（ある: {', '.join(WRITERS)}）")
        else:
            c, w = WRITERS[form["writer"]](wb, form, d, parts, srcs, ctx)
            counts.update(c)
            warnings += w
    for spec in form.get("sheets") or []:
        n, w = _sheet_rows(wb, spec, d, parts, srcs, ctx)
        counts[spec.get("rename") or spec.get("sheet")] = n
        counts["rows"] += n
        warnings += w
    note = fill_text(form.get("source_note", ""), ctx)
    source_sheet(wb, note, ctx)
    finish_book(wb, d.get("layout") or {})
    when = stamp(ctx["date"])
    pr = wb.properties
    pr.title, pr.creator, pr.lastModifiedBy, pr.description = d["name"], GENERATOR, GENERATOR, note
    pr.created = pr.modified = when
    pr.lastPrinted = None
    wb.save(str(path))
    fix_zip(path, when)
    return {**counts, "warnings": warnings}


def _word_lines(text: str, width: float) -> int:
    """幅 width（Excel の列の幅の単位）で、空白とハイフンの後ろでだけ折れる英字の語を数えに入れた行の数。"""
    lines, w = 1, 0.0
    for tok in re.findall(r"[!-,.-~]+-?|-|\s|[^!-~\s]", text):
        k = DL.dwidth(tok)
        if w and w + k > width - 1:
            lines, w = lines + 1, 0.0
        w += k
    return lines


def revision_sheet(wb, rows: list[list[str]], by: list[tuple[str, str]] | None = None):
    """「改版履歴」のシート（列は revisions.COLUMNS）。A4 の横。表紙のシートが無ければ、題と表の間の行に
    作成者・レビュー者・承認者を出す（by。省くと BYLINE。もとから空いている行なので、見出しの行は動かない）。全部の Excel の成果物に付ける（オーナー 2026-12-20）。"""
    from openpyxl.styles import Alignment
    ws = wb.create_sheet("改版履歴")
    n = len(REV.COLUMNS)
    for j, (_, _, w) in enumerate(REV.COLUMNS, 1):
        ws.column_dimensions[chr(64 + j)].width = w
    ST.excel_title(ws.cell(row=1, column=1, value="改版履歴"))
    by = BYLINE if by is None else by
    if by and "表紙" not in wb.sheetnames:
        ws.cell(row=2, column=1, value="　".join(f"{h}: {t}" for h, t in by))
    for j, h in enumerate(REV_HEAD, 1):
        ws.cell(row=3, column=j, value=h)
    body = rows or REV.EMPTY
    for i, r in enumerate(body, 4):
        for j, v in enumerate(r, 1):
            ws.cell(row=i, column=j, value=v).alignment = Alignment(vertical="top", wrap_text=True)
    ST.excel_table(ws, 3, 1, 3 + len(body), n, id_col=1)
    DL.fit_rows(ws, 4, 3 + len(body), list(range(1, n + 1)))
    for i, r in enumerate(body, 4):   # 英字の名前は語の途中で折れないので、字の数で見た高さでは足りないことがある
        need = max([1, *(_word_lines(str(v), c[2]) for v, c in zip(r, REV.COLUMNS) if c[0] in ("author", "reviewer", "approver"))])
        ws.row_dimensions[i].height = max(ws.row_dimensions[i].height or 0, DL.row_height_pt(need, DL.font_size(ws.cell(row=i, column=5))))
    DL.print_setup(ws, (3, 3), {"orientation": "landscape"})
    return ws


def source_sheet(wb, note: str, ctx: dict, items: list | None = None, width: float = 88):
    """末尾の「出典と生成」のシート（A4 縦の幅に収める）。様式に無いので足すシートなので、自前の様式の体裁（style.yaml）。
    その前に「改版履歴」のシートを足す（ctx の revisions か、render が入れた REVISIONS）。
    items があれば、その下に「どこで決まったか」の表を足す（tools/origins.py。列が 6 つになるので紙は横）。"""
    revs = ctx.get("revisions", REVISIONS) if isinstance(ctx, dict) else REVISIONS
    if revs is not None and "改版履歴" not in wb.sheetnames:
        revision_sheet(wb, revs)
    ws = wb.create_sheet("出典と生成")
    width = sum(origins.WIDTHS) if items else width
    ws.column_dimensions["A"].width = width
    for i, t in enumerate(["出典", human(note), f"更新日: {ctx['date']}。"], 1):
        # 行は先に切っておく（字体の無い環境の LibreOffice で折り返しが紙の外へ出るため）。字の幅の違いに 2 割の余裕を見る
        c = ws.cell(row=i, column=1, value=DL.hard_wrap(t, width * 0.8) if t and i > 1 else (t or None))
        if i == 1:
            ST.excel_title(c)
        else:
            ST.excel_note(c)
    if not items:
        DL.fit_rows(ws, 1, 3, [1])
        DL.print_setup(ws, None, {"orientation": "portrait"})
        return ws
    for i in (1, 2, 3):   # 上の 3 行は、表の幅いっぱいに置く
        cell = ws.cell(row=i, column=1)
        ws.row_dimensions[i].height = DL.row_height_pt(str(cell.value or "").count("\n") + 1, DL.font_size(cell))
        ws.merge_cells(start_row=i, end_row=i, start_column=1, end_column=len(origins.HEADS))
    head = 7   # 上の 3 行・空き・題・説明の次の行が、表の見出し
    origins.excel(ws, head - 2, items)
    DL.print_setup(ws, (head, head), {"orientation": "landscape", "fit_width": True, "paper": "A4"})
    return ws


def finish_book(wb, lay: dict) -> None:
    """流し込まなかった様式のシートも印刷が横に割れないようにし、選択肢のシートを最後に隠して置く。
    どの本も保存の直前にここを通る（test_page_break_order）。改頁もここで番号順にする。"""
    for other in wb.worksheets:
        DL.sort_breaks(other)
        pr = other.sheet_properties.pageSetUpPr
        if other.sheet_state != "visible" or other.title == DL.LIST_SHEET:
            continue
        DL.settle_rows(other)
        if not (pr and pr.fitToPage):
            DL.print_setup(other, None, DL.merged_layout(lay, other.title))
    if DL.LIST_SHEET in wb.sheetnames:
        ls = wb[DL.LIST_SHEET]
        wb.move_sheet(ls, offset=len(wb.sheetnames) - 1 - wb.sheetnames.index(DL.LIST_SHEET))
        ls.sheet_state = "hidden"
    wb.active = next(i for i, w in enumerate(wb.worksheets) if w.sheet_state == "visible")


def _form_column(head: str) -> str:
    """様式の改訂の表の見出し → 改版履歴の列（revisions.COLUMNS の名前）。"""
    for key, words in (("approver", ("承認",)), ("reviewer", ("レビュー", "確認", "照査")), ("author", ("者", "担当")),
                       ("place", ("箇所", "した所")), ("version", ("版",)), ("date", ("日",))):
        if any(w in head for w in words):
            return key
    return "summary"


def _rows_across_pages(tb) -> None:
    """Word の表: 見出しの行を次の頁でも繰り返し、1 行を頁の間で切らない。"""
    from docx.oxml import OxmlElement
    from docx.oxml.ns import qn
    for i, row in enumerate(tb.rows):
        pr = row._tr.get_or_add_trPr()
        for tag in ("w:cantSplit", *(["w:tblHeader"] if i == 0 else [])):
            if pr.find(qn(tag)) is None:
                pr.append(OxmlElement(tag))


def _fill_revision_table(doc, rows: list[list[str]]) -> bool:
    """様式の改版履歴の表（見出しの行に「版」と「改訂」か「変更」を含む最初の表）に行を入れる。見つからなければ False。"""
    import copy
    for tb in doc.tables:
        if not tb.rows:
            continue
        head = [c.text.strip() for c in tb.rows[0].cells]
        if not (any("版" in x for x in head) and any(("改訂" in x or "変更" in x or "改版" in x) for x in head)):
            continue
        cols = len(head)
        keys = [_form_column(x) for x in head]
        tr0 = tb.rows[1]._tr if len(tb.rows) > 1 else None
        for r_ in list(tb.rows)[1:]:
            r_._tr.getparent().remove(r_._tr)
        for vals in rows or REV.EMPTY:
            v = dict(zip([k for k, *_ in REV.COLUMNS], vals))
            if "place" not in keys and rows:   # 様式に改版した所の欄が無ければ、改訂内容の頭に添える
                v["summary"] = f"［{v['place']}］{v['summary']}"
            more = [f"{w} {v[k]}" for k, w in (("reviewer", "レビュー"), ("approver", "承認")) if k not in keys]
            if more and rows:
                v["summary"] += f"（{'、'.join(more)}）"
            if tr0 is not None:
                tr = copy.deepcopy(tr0)
                tb._tbl.append(tr)
                row = tb.rows[-1]
            else:
                row = tb.add_row()
            for j in range(cols):
                cell_ = row.cells[j]
                for p_ in cell_.paragraphs[1:]:
                    p_._p.getparent().remove(p_._p)
                para = cell_.paragraphs[0]
                for r in para.runs[1:]:
                    r._r.getparent().remove(r._r)
                if para.runs:
                    para.runs[0].text = str(v[keys[j]])
                else:
                    para.add_run(str(v[keys[j]]))
        _rows_across_pages(tb)
        return True
    return False


def _append_revisions(doc, rows: list[list[str]], h: dict) -> None:
    """様式に改版履歴の欄が無いときは、末尾（出典と生成の前）に見出しと表を足す。"""
    p = doc.add_paragraph()
    p.add_run("改版履歴").bold = True
    body = rows or REV.EMPTY
    tb = doc.add_table(rows=1 + len(body), cols=len(REV.COLUMNS))
    try:
        tb.style = "Table Grid"
    except MemoryError:
        raise
    except Exception:   # 様式に「表 (格子)」が無い
        pass
    for j, x in enumerate(REV_HEAD):
        tb.rows[0].cells[j].text = x
    for i, vals in enumerate(body, 1):
        for j, x in enumerate(vals):
            tb.rows[i].cells[j].text = str(x)
    s = doc.sections[-1]
    room = s.page_width - s.left_margin - s.right_margin
    tb.autofit = True   # 長い 1 語の名前は Word が列を広げて受ける
    for j, k in enumerate(WORD_WIDTHS):
        w = int(room * k / sum(WORD_WIDTHS)) // 635 * 635   # Word は 1/20 pt（635 EMU）に丸める。切り捨てて計が本文の幅を超えないようにする
        tb.columns[j].width = w
        for row in tb.rows:
            row.cells[j].width = w
    _rows_across_pages(tb)


def fill(form: dict, tpl: pathlib.Path, d: dict, parts: dict, srcs: dict, no_meta: set,
         ctx: dict, path: pathlib.Path, h: dict) -> dict:
    global PEOPLE
    PEOPLE = people.People(next((x.get("items") for r, x in srcs.items()
                                 if str(r).endswith("stakeholders.yaml") and isinstance(x, dict)), None))
    if form.get("kind") == "docx":
        res = fill_docx(form, tpl, d, parts, srcs, no_meta, ctx, path, h)
    elif form.get("kind") == "xlsx":
        res = fill_xlsx(form, tpl, d, parts, srcs, ctx, path)
    else:
        return {"warnings": [f"form.kind「{form.get('kind')}」は無い（docx・xlsx）"], "skipped": True}
    if tpl.parent.parts[-2:] == ("templates", "public") and path.is_file():   # 自前の様式（docs/templates/）の印は変えない
        strip_parts(path)
    return res


# ---------------------------------------------------------------- 様式と対応表の照合（spec_check の X1）
def _read_heads(data: bytes, top: int, depth: int, style: str | None) -> list[dict]:
    """様式の見出し。鍵は様式の中身なので、書き換えた様式には前の答えを返さない。呼ぶ側は書き換えない。"""
    from docx import Document
    return headings(Document(io.BytesIO(data)), {"top": top, "depth": depth, "heading_style": style})


def _read_book(data: bytes):
    """様式のブック（読むだけ。呼ぶ側は書き換えない）。"""
    from openpyxl import load_workbook
    return load_workbook(io.BytesIO(data), read_only=False)


# 飾り（@）で書くと、スライドの指紋（tools/gen_fingerprint.py）がこのファイルの飾りの付いた定義を全部含め、案件の PowerPoint が古い扱いになる
_form_heads = functools.lru_cache(maxsize=32)(_read_heads)
_form_book = functools.lru_cache(maxsize=32)(_read_book)


def validate(root: pathlib.Path, tool_root: pathlib.Path) -> list[tuple[str, str]]:
    """目録の form ごとに、様式のファイル・見出し・シート・列が対応表と合うかを確かめる。[(対応表のファイル, 何が合わないか)]"""
    catalog, notes = load_catalog(root)
    out = [(LOCAL_CATALOG, n) for n in notes]
    for d in catalog.get("documents") or []:
        form = d.get("form")
        if not isinstance(form, dict):
            continue
        where = d.get("origin", CATALOG)
        start = len(out)
        tpl = form_path(root, tool_root, str(form.get("file", "")))
        if tpl is None:
            out.append((d["id"], f"様式のファイル {form.get('file')} が無い"))
            continue
        try:
            if form.get("kind") == "docx":
                heads = _form_heads(tpl.read_bytes(), int(form.get("top", 1)), int(form.get("depth", 3)), form.get("heading_style"))
                if not heads:
                    out.append((d["id"], f"{tpl.name}: 見出しが無い（form.heading_style を確かめる）"))
                    continue
                for part in d.get("parts") or []:
                    _, why = find_heading(heads, part.get("heading") or part["name"], hint=str(part["part"]))
                    if why:
                        out.append((d["id"], f"章 {part['part']}（{part['name']}）: {why}"))
                for key in ("drop", "public_sector"):
                    for ref in form.get(key) or []:
                        _, why = find_heading(heads, ref)
                        if why:
                            out.append((d["id"], f"{key}: {why}"))
            elif form.get("kind") == "xlsx":
                wb = _form_book(tpl.read_bytes())
                for spec in form.get("sheets") or []:
                    out += [(d["id"], w) for w in check_sheet(wb, spec)]
                if form.get("writer") and form["writer"] not in WRITERS:
                    out.append((d["id"], f"writer「{form['writer']}」は無い"))
            else:
                out.append((d["id"], f"form.kind「{form.get('kind')}」は無い（docx・xlsx）"))
        except Exception as e:   # 壊れた様式でも検査は止めない
            out.append((d["id"], f"{tpl.name} が読めない: {e.__class__.__name__}: {e}"))
        out[start:] = [(where, f"{i}: {m}") for i, m in out[start:]]
    return out


# ---------------------------------------------------------------- 比べる（render --check）
def text_of_file(path: pathlib.Path) -> str:
    """生成物を比べるための文字列。版（タグで変わる）と原本の日付（コミットの前後で変わる）は除く。"""
    suf = path.suffix
    if suf == ".docx":
        from docx import Document
        doc = Document(str(path))
        out = [p.text for p in doc.paragraphs]
        for tb in doc.tables:
            out += [" | ".join(c.text for c in row.cells) for row in tb.rows]
        t = "\n".join(out)
    elif suf == ".xlsx":
        from openpyxl import load_workbook
        wb = load_workbook(str(path), read_only=True)
        out = []
        for ws in wb.worksheets:
            out.append("## " + ws.title)
            out += [" | ".join("" if v is None else str(v) for v in row)
                    for row in ws.iter_rows(values_only=True) if any(v is not None for v in row)]
        t = "\n".join(out)
    else:
        t = path.read_bytes().decode("utf-8", errors="replace")
    t = VERSION_RE.sub("{版}", t)
    t = DATE_RES[0].sub(r"\g<1>{日付}", t)
    return DATE_RES[1].sub("{日付}", t)
