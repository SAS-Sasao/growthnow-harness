"""slide_points — スライドの上部の文（冒頭の文）に、その 1 枚の要点を出す。

要点の文は、文書を作る人が原本 docs/00-project/slide-points/{文書 ID}.yaml に書く。道具は文を作らない。
1 つの文は「どの行・どの図について書いたか」（rows）を持つ。頁の番号では持たない（表の割り方で変わるため）。

  points:
    - section: 範囲              # 目次の項目の名前
      rows:                      # この文が言っている行と図（道具が書く。行の頭の文字: 中身の指紋）
        見出し 区分｜項目｜内容: 91b0c4de
        対象｜返品と預託在庫の引き上げ: 3f2a9c10
      text: 出荷した後の業務を対象とする。…
      count: {3: （案）}         # 任意。文の中の数が「（案）」のある行の数のとき、数え方を書く
      before: …                  # 道具が書く。行が変わる前の文（text を書けば、次の make で消える）

- 節の最初の枚は、対応表の lead（節の読み方の文）のまま。要点の文を書けば、そちらを出す
- 前の枚と同じ文は出さない。要点の文が無ければ空にし、枚の数を出す
- rows の行（表の見出しの行も入る）・行の順・図が今の枚と 1 つでも違えば、その文は出さず「書き直しが要る」と言う。作るときは止めず、render.py --check で止める

使い方（案件のフォルダで）:
  uv run python tools/slide_points.py make --doc DOC-R01      書く所を作る（text が空の行が足される。書いた文は消えない）
  uv run python tools/slide_points.py make --doc DOC-R01 --page 34   空でない枚にも書く所を作る
  uv run python tools/slide_points.py check --doc DOC-R01     文を確かめる（誤り・書き直しが要る文があれば終わりの値 1。--all で空の枚も誤りにする）
  uv run python tools/slide_points.py list --doc DOC-R01      空の枚と、その枚に載っている行の一覧（Markdown）
"""
from __future__ import annotations

import argparse
import difflib
import hashlib
import json
import pathlib
import re
import sys
import tempfile
import unicodedata
from collections import Counter
from dataclasses import dataclass, field

import office_speed  # noqa: F401  （読み込むと、図形の読み方が速くなる。中身は変わらない）
import id_shapes
import source_yaml as yaml

DIR = "docs/00-project/slide-points"
LEAD = "冒頭の文"
KEYS = {"section", "rows", "text", "count", "before"}
# 枚の中身に数えない図形（どの枚にもある物・飾り・道具の案内）
SKIP = {LEAD, "見出し", "フッタ", "ページ", "詳細と注記", "単位", "凡例", "凡例の枠", "凡例の線", "アイコン", "続く枚の案内", "会議体の詳細の置き場所", "章の番号", "この頁で言うこと"}
TIMED = ("矢羽根", "里程標", "棒")   # 横の位置と幅が月日を表す図形。字が同じでも、ずれたら文の書き直しが要る
EMPTY = ("", "—", "-")
LABEL_MAX = 40
HEAD_ROW = "見出し "   # 表の見出しの行の頭に付ける
BULLET = "箇条書き"
UNITS = "人名日時分秒月年週円台回歳社店本冊倍版章節点か%枚"   # 数の直後にあれば、枚の中の「数＋この字」とそろうかを見る
COUNTS = ("つ", "件", "行", "項目", "組", "種類", "個", "業務", "段")   # 行を数えた数に付く語
HOLLOW = re.compile(r"(?:前|上)の(?:頁|ページ|枚|スライド|表)の続き|続きを.*示す|(?:以下|次)の(?:とおり|通り)|(?:この|その)?(?:頁|ページ|枚|スライド|下)の(?:表|図|一覧)(?:を|に|で)?示す")

STOCK = re.compile(r"(?:を示す|の続き)。$")   # 道具の決まり文句（節の続きの枚に残っていたら、要点の文を書く枚に数える）


class PointsError(ValueError):
    """要点の文の原本が読めない・書き方が違う。"""


@dataclass
class Page:
    no: int                 # 枚の番号（1 始まり）
    section: str            # 目次の項目の名前（番号は外す）
    title: str
    tables: list            # [[見出しの行, 行, …], …]
    figures: dict           # {図形の名前: [文字, …]}
    lead: str = ""          # いま出ている冒頭の文
    fits: object = None     # fits(文) → 枠に入るか
    room: tuple = ()        # 枠に入る (行の数, 幅, 字の大きさ)
    marks: dict = field(default_factory=dict)   # 字でない中身 {図形の名前: [横の位置と幅、線のつなぎ先]}
    at: object = field(default=None, repr=False)   # (枚, 冒頭の文の図形)


def _flat(t) -> str:
    """改行（文節の折り返し）を除く。本書の頁の番号は、前の枚が増えるだけで変わるので中身に数えない。"""
    return re.sub(r"本書 ?p\.\d+(?:・(?:本書 ?)?p\.\d+)*", "本書", re.sub(r"[\v\n]", "", "" if t is None else str(t))).strip()


def _tight(t) -> str:
    return re.sub(r"\s+", "", unicodedata.normalize("NFKC", _flat(t)))


def pages(prs, room=None, fits=None) -> list[Page]:
    """目次より後の、冒頭の文の枠を持つ枚。room(図形) → 枠に入る (行の数, 幅, 字の大きさ)。fits(文, 枠) → 入るか。"""
    out = []
    for no, s in enumerate(prs.slides, 1):
        by = {x.name: x for x in reversed(list(s.shapes))}
        if LEAD not in by or "見出し" not in by:
            continue
        title = s.shapes.title
        tables, figures, marks, wide = [], {}, {}, prs.slide_width
        for x in s.shapes:
            kind = x.name.split(":")[0]
            if kind in TIMED:
                marks.setdefault(kind, []).append(f"{x.left * 200 // wide}-{x.width * 200 // wide}")
            elif kind == "線" and "→" in x.name:
                marks.setdefault(kind, []).append(re.sub(r"（\d+/\d+）$", "", x.name))   # 折れ線は直線の数だけ名前が分かれる
            if getattr(x, "has_table", False) and x.has_table:
                tables.append([[_flat(c.text) for c in r.cells] for r in x.table.rows])
            elif x.has_text_frame and _flat(x.text_frame.text) and (title is None or x.shape_id != title.shape_id):
                name = re.sub(r"\s*\d+$", "", x.name.split(":")[0])
                if name not in SKIP:
                    figures.setdefault(name, []).append(_flat(x.text_frame.text))
        space = room(by[LEAD]) if room else ()
        out.append(Page(no, re.sub(r"^[\d.\-]+\s+", "", _flat(by["見出し"].text_frame.text)), _flat(title.text) if title is not None else "",
                        tables, figures, _flat(by[LEAD].text_frame.text), _fitter(fits, space), space, marks, (s, by[LEAD])))
    return out


def _fitter(fits, space):
    return (lambda t: fits(t, space)) if fits and space else None


def _sha(t: str) -> str:
    return hashlib.sha256(_tight(t).encode()).hexdigest()[:8]


def rows(page: Page) -> list[list[str]]:
    return [r for t in page.tables for r in t[1:]]


def items(page: Page) -> dict[str, str]:
    """枚に載っている行と図。{行の頭の文字: 中身の指紋}。表の見出しの行も 1 つに数える（会議の名前のように、見出しが原本の値の表がある）。
    図は図形の名前ごとに 1 つ。"""
    out: dict[str, str] = {}

    def put(label, text):
        key, k = label, 2
        while key in out:
            key, k = f"{label}（{k}）", k + 1
        out[key] = _sha(text)
    for t in page.tables:
        head = "｜".join(_flat(c) for c in t[0])
        put(f"{HEAD_ROW}{head}"[:LABEL_MAX], head)
    for r in rows(page):
        r = [_flat(c) for c in r]
        text = "｜".join(r)
        heads = [re.split(r"（|。", c)[0][:24] or c[:24] for c in r if c not in EMPTY][:3]   # 行を見分ける頭の 3 つの升（括弧書きと 2 文目からは外す）
        put("｜".join(heads)[:LABEL_MAX] or "（空の行）", text)
    for text in page.figures.get(BULLET, []):   # 箇条書きは 1 つずつ（どの文が変わったかを言えるように）
        put(text[:LABEL_MAX], text)
    for name in dict.fromkeys([*page.figures, *page.marks]):
        if name != BULLET:
            put(f"図の{name}", "｜".join(page.figures.get(name, []) + sorted(set(page.marks.get(name, [])))))
    return out


def _content(page: Page) -> list[str]:
    return [_tight(c) for t in page.tables for r in t for c in r] + [_tight(x) for v in page.figures.values() for x in v]


# ---------------------------------------------------------------- 原本
def path_of(root, doc: str) -> pathlib.Path:
    return pathlib.Path(root) / DIR / f"{doc}.yaml"


def load(root, doc: str) -> list[dict]:
    f = path_of(root, doc)
    if not f.exists():
        return []
    rel = f"{DIR}/{doc}.yaml"
    try:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        raise PointsError(f"{rel}: 読めない（{str(e).splitlines()[0]}）") from e
    pts = data.get("points") if isinstance(data, dict) else None
    if not isinstance(pts, list):
        raise PointsError(f"{rel}: points が並びでない")
    for i, p in enumerate(pts, 1):
        if not isinstance(p, dict) or not isinstance(p.get("rows"), dict) or not p["rows"] or set(p) - KEYS:
            raise PointsError(f"{rel}: {i} つ目の書き方が違う（section・rows・text が要る。使える欄は {'・'.join(sorted(KEYS))}）")
        p["rows"] = {str(k): str(v) for k, v in p["rows"].items()}
        p["text"] = str(p.get("text") or "").strip()
        p["section"] = str(p.get("section") or "")
    return pts


HEAD = """# スライドの上部に出す、その 1 枚の要点の文。text だけを人が書く（section・rows・before は道具が書く）。
# 書く所を作る: uv run python tools/slide_points.py make --doc {doc}　確かめる: uv run python tools/slide_points.py check --doc {doc}
"""


def save(root, doc: str, points: list[dict]) -> pathlib.Path:
    f = path_of(root, doc)
    f.parent.mkdir(parents=True, exist_ok=True)
    order = ("section", "text", "count", "before", "rows")
    data = {"points": [{k: p[k] for k in order if k in p and (p[k] or k == "text")} for p in points]}
    f.write_text(HEAD.format(doc=doc) + yaml.safe_dump(data, allow_unicode=True, sort_keys=False, width=10000), encoding="utf-8")
    return f


def digest(root, docs) -> str:
    """文の原本の指紋。ファイルが無ければ空（後から増えたことも分かる）。"""
    parts = [f.read_bytes() for f in (path_of(root, d) for d in dict.fromkeys(docs)) if f.exists()]
    return hashlib.sha256(b"\0".join(parts)).hexdigest()[:16] if parts else ""


# ---------------------------------------------------------------- 文と枚を結ぶ
def _same(p: dict, page: Page) -> bool:
    return list(p["rows"].values()) == list(items(page).values())   # 順も見る（「上から 2 つ」のような文が残らないように）


def match(points: list[dict], pgs: list[Page]) -> tuple[dict[int, dict], list[dict]]:
    """rows の行と図が全部同じ枚へ結ぶ。返す: ({枚の番号: 文}, 当たる枚の無い文)。"""
    placed, left = {}, []
    for p in points:
        hit = [g for g in pgs if g.no not in placed and _same(p, g)]
        hit.sort(key=lambda g: g.section != p["section"])
        if hit:
            placed[hit[0].no] = p
        else:
            left.append(p)
    return placed, left


def nearest(p: dict, pgs: list[Page]) -> Page | None:
    """行か図が一番多く重なる枚（中身が変わった行は、頭の文字が似ていれば重なると数える）。表の見出しの行は、別の枚でも同じことが多いので数えない。"""
    body = lambda rs: {k: v for k, v in rs.items() if not k.startswith(HEAD_ROW)}  # noqa: E731
    was = body(p["rows"])

    def score(g):
        it = body(items(g))
        same = sum((Counter(was.values()) & Counter(it.values())).values())
        like = sum(any(k == j or difflib.SequenceMatcher(None, k, j).ratio() >= 0.7 for j in it) for k in was)
        return same * 2 + like, g.section == p["section"]
    best = max(pgs, key=score, default=None)
    return best if best is not None and score(best)[0] else None


def _changed(p: dict, page: Page | None) -> str:
    if page is None:
        return f"載っていた行がどの枚にも無い（{'・'.join([k for k in p['rows'] if not k.startswith(HEAD_ROW)][:2])}）。文を消すか、make で書く所を作り直す"
    now = items(page)
    gone = [k for k, v in p["rows"].items() if v not in now.values()]
    new = [k for k, v in now.items() if v not in p["rows"].values()]
    both = [k for k in gone if k in new]
    out = [f"{w} {'・'.join('「' + k + '」' for k in ks[:3])}{' ほか' if len(ks) > 3 else ''}" for w, ks in
           (("中身が変わった:", both), ("この枚から無くなった:", [k for k in gone if k not in both]), ("この枚に増えた:", [k for k in new if k not in both])) if ks]
    return f"いまの {page.no} 枚目。" + "。".join(out or ["行の順が変わった"])


# ---------------------------------------------------------------- 文の検査
def _count_ok(n: int, page: Page, count: dict) -> bool:
    """行の数・同じ値を持つ行の数・図の箱の数か、数え方（count）のとおりの数。"""
    rs = rows(page)
    if n in {len(t) - 1 for t in page.tables} | {len(rs)} | {len(v) for v in page.figures.values()}:
        return True
    for t in page.tables:
        for col in zip(*t[1:]):
            if n in [k for v, k in Counter(col).items() if v not in EMPTY and k > 1]:
                return True
    word = next((str(v) for k, v in (count or {}).items() if str(k) == str(n)), None)
    if word is None:
        return False
    texts = ["".join(r) for r in rs] + [x for v in page.figures.values() for x in v]
    return sum(_tight(word) in _tight(x) for x in texts) == n


def _numbers(text: str, page: Page, count: dict) -> list[str]:
    body = _content(page)
    has = lambda pat: any(re.search(pat, c) for c in body)  # noqa: E731
    out, t = [], _tight(text)

    def date(m):
        y, mo, d = m[1], int(m[2]), m[3]
        iso = f"{y}-{mo:02d}" + (f"-{int(d):02d}" if d else "")
        if not has(rf"(?<!\d){iso}(?!\d)") and not has(rf"{y}年{mo}月" + (rf"{int(d)}日" if d else "(?!\\d)")) \
                and (d or not (has(rf"(?<!\d){y}年") and has(rf"(?<!\d){mo}月"))):
            out.append(f"日付「{m[0]}」がこの枚の表・図に無い")
        return "　"
    t = re.sub(r"(\d{4})-(\d{1,2})(?:-(\d{1,2}))?(?!\d)", date, t)
    t = re.sub(r"(\d{4})年(\d{1,2})月(?:(\d{1,2})日)?", date, t)
    for m in re.finditer(r"(?<![\d.])(\d[\d,]*(?:\.\d+)?)([千万億]*)(\D{0,2})", t):
        num, scale, tail = m[1].rstrip(","), m[2], m[3]
        edge = rf"(?<![\d.,]){re.escape(num)}(?![\d]|[.,]\d){scale or '(?![千万億])'}"
        counter = next((c for c in COUNTS if tail.startswith(c)), "")
        if counter:
            ok = has(edge + re.escape(counter)) or (num.isdigit() and not scale and _count_ok(int(num), page, count))
        elif tail[:1] and tail[:1] in UNITS:
            ok = has(edge + re.escape(tail[:1]))
        else:
            ok = has(edge)
        if not ok:
            shown = f"{num} {scale}{counter or (tail[:1] if tail[:1] in UNITS else '')}".strip()
            out.append(f"数「{shown}」がこの枚の表・図に無い" + ("（行を数えた数なら count に数え方を書く）" if counter else ""))
    return out


def _only_names(text: str, page: Page) -> bool:
    """表の項目の名前を並べただけの文か（名前を外すと、ほとんど何も残らない）。"""
    for t in page.tables:
        if len(t) < 3:
            continue
        for col in zip(*t[1:]):
            names = [_tight(re.split(r"（|。", c)[0]) for c in col]
            if len(set(names)) < len(names) or not all(names) or not all(n in _tight(text) for n in names):
                continue
            rest = _tight(text)
            for n in sorted(names, key=len, reverse=True):
                rest = rest.replace(n, "")
            if len(re.sub(r"[「」・、。と\d]", "", rest)) <= 14:
                return True
    return False


def check_text(p: dict, page: Page) -> list[str]:
    """文 1 つの誤り。"""
    t, out = p["text"], []
    if not t.endswith("。"):
        out.append("「。」で終わらない")
    if re.search(r"(?:です|ます|でした|ました|ません)(?:。|$)", t):
        out.append("「です・ます」で書いている（である調で書く）")
    if HOLLOW.search(t):
        out.append("どの枚にも書ける文である（この枚で分かることを書く）")
    if _only_names(t, page):
        out.append("表の項目の名前を並べただけである（この枚で分かることを書く）")
    ids = id_shapes.PROSE_RE.findall(t)
    if ids:
        out.append(f"番号で書いている（{'・'.join(ids[:3])}）。名前で書く")
    body = "".join(_content(page))
    out += [f"「{q}」がこの枚の表・図に無い" for q in re.findall(r"「([^「」]+)」", t) if _tight(q) not in body]
    out += _numbers(id_shapes.PROSE_RE.sub("", t), page, p.get("count") or {})
    if page.fits and not page.fits(t):
        out.append(f"長すぎて枠（{page.room[0]} 行）に入らない")
    return out


# ---------------------------------------------------------------- スライドへ入れる
def judge(pgs: list[Page], points: list[dict], borrowed: list[dict] = ()) -> dict:
    """どの枚に何を出すかを決める。borrowed: もとの文書の文（サブシステムごとに分けた版で、同じ行の載る枚に使う。当たらなくても誤りにしない）。
    返す: {put: [(枚, 文。空なら消す)], placed: 入れる数, bad: [書き直し・誤り], empty: [(枚の番号, 目次の項目)],
    stock: 道具の決まり文句が残る続きの枚（文は消さない。書く枚には数える）}"""
    placed, left = match([p for p in points if p["text"]], pgs)
    placed.update(match([p for p in borrowed if p["text"]], [g for g in pgs if g.no not in placed])[0])
    bad = [f"{p['section']}: 書き直しが要る（{_changed(p, nearest(p, pgs))}）「{p['text'][:30]}…」" for p in left]
    seen: dict[str, int] = {}
    put, empty, stock, n, before = [], [], [], 0, set()
    for g in pgs:
        p = placed.get(g.no)
        more = g.section in before   # 節の続きの枚
        before.add(g.section)
        if p is not None:
            first = seen.get(_tight(p["text"]))
            bad += [f"{g.section}（{g.no} 枚目）: {e}" for e in check_text(p, g) + ([f"{first} 枚目と同じ文である"] if first else [])]
            if not first:
                put.append((g, p["text"]))
                seen[_tight(p["text"])] = g.no
                n += 1
                continue
        if p is not None or _tight(g.lead) in seen:   # 前の枚と同じ文は繰り返さない
            put.append((g, ""))
            empty.append((g.no, g.section))
        else:
            seen[_tight(g.lead)] = g.no
            if more and STOCK.search(g.lead):
                stock.append((g.no, g.section))
    return {"put": put, "placed": n, "bad": bad, "empty": empty, "stock": stock}


def apply(prs, points: list[dict], put, room, fits, borrowed: list[dict] = ()) -> dict:
    """要点の文を枚に入れ、前の枚と同じ文を消す。put(枚, 図形, 文): 同じ枠・同じ字で差し替える（文が空なら消す）。"""
    pgs = pages(prs, room, fits)
    res = judge(pgs, points, borrowed)
    for g, text in res.pop("put"):
        put(*g.at, text)
    return {**res, "pages": pgs}


# ---------------------------------------------------------------- 書く所を作る・確かめる
def _plan(root: pathlib.Path, doc: str | None) -> list[tuple]:
    """[(文書 ID, 対応表, 版の絞り方)]。render.py が作るときと同じ絞り方にする（違うと枚の割り方が変わり、文が当たらない）。"""
    import render
    import render_forms
    import render_slides as RS
    import subsystems
    import tailor
    maps = RS.mappings()
    catalog, _ = render_forms.load_catalog(root)
    srcs = render.sources(root)
    parts, _ = render.assign(catalog, srcs)
    catalog, _, views = subsystems.expand(catalog, parts, srcs)   # サブシステムごとに分けた版（定義が無ければ 1 冊のまま）
    plan = []
    for d in catalog.get("documents") or []:
        mp = maps.get(d["id"]) or maps.get(d.get("split_of"))
        if mp is None or "pptx" not in (d.get("formats") or []) or d.get("status") == "廃止" or tailor.excluded(d):
            continue
        rels = RS.mapping_sources(mp)
        if rels and not any((root / r).exists() for r in rels):   # 原本がまだ 1 つも無い文書
            continue
        plan.append((d["id"], mp, subsystems.slide_variant(d, srcs, catalog) if d["id"] in views else tailor.slide_variant(d)))
    if doc and doc not in {x[0] for x in plan}:
        raise PointsError(f"{doc}: この案件で作るスライドに無い（あるのは {'・'.join(x[0] for x in plan)}）")
    return [x for x in plan if doc in (None, x[0])]


CACHE = ".claude/state/tmp/slide-points"   # 枚の中身の控え（Git に入らない）


def _key(root: pathlib.Path, mapping, variant) -> str:
    """控えの鍵: 生成器と、要点の文のほかの原本の全部。どれかが変われば描き直す。"""
    import render_slides as RS
    h = hashlib.sha256(f"{RS.generator_digest(mapping, variant=variant)}{sorted((variant or {}).items(), key=str)}".encode())
    for f in [root / "project.yaml", *sorted((root / "docs").rglob("*.yaml")), *sorted((root / "specs").rglob("*.yaml"))]:
        rel = f.relative_to(root).as_posix()
        if f.is_file() and not rel.startswith(DIR + "/"):
            h.update(rel.encode() + b"\0" + f.read_bytes())
    return h.hexdigest()


def survey(root, mapping, variant=None) -> dict:
    """枚の中身を読み、要点の文を当てる。{doc, slides, pages, placed, bad, empty}。
    原本と生成器が前と同じなら、枚の中身は控えから読む（文だけを直して確かめるたびに描き直さない）。"""
    import render_slides as RS
    root = pathlib.Path(root)
    doc, *base = RS.points_docs(mapping, variant)
    f, key = root / CACHE / f"{doc}.json", _key(root, mapping, variant)
    old = json.loads(f.read_text(encoding="utf-8")) if f.exists() else {}
    if old.get("key") != key:
        with tempfile.TemporaryDirectory() as d:
            res = RS.render(root, pathlib.Path(d), pathlib.Path(mapping), file_name="x.pptx", variant=variant)
        names = ("no", "section", "title", "tables", "figures", "lead", "room", "marks")
        old = {"key": key, "slides": res["slides"], "pages": [{k: getattr(g, k) for k in names} for g in res["points"]["pages"]]}
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(json.dumps(old, ensure_ascii=False), encoding="utf-8")
    pgs = [Page(**x, fits=_fitter(RS.lead_fits, x["room"])) for x in old["pages"]]
    got = judge(pgs, load(root, doc), [p for d in base for p in load(root, d)])
    return {"doc": doc, "slides": old["slides"], "pages": pgs, **{k: got[k] for k in ("placed", "bad", "empty", "stock")}}


def refresh(root, mapping, variant=None, extra=()) -> dict:
    """書く所を作り直す: 当たる文は残し、行が変わった文は before に移して空にし、空の枚の書く所を足す。
    extra: 空でなくても書く所を作る枚の番号。返す: {file, todo: 文が空の数, moved: before に移した数, orphan: 当たる枚の無い文の数}。"""
    res = survey(root, mapping, variant)
    doc, pgs = res["doc"], res["pages"]
    placed, left = match(load(root, doc), pgs)
    out = {no: {k: v for k, v in p.items() if k != "before" or not p["text"]} for no, p in placed.items()}
    moved, orphans = 0, []
    for p in left:
        was = p["text"] or p.get("before")
        g = nearest(p, [g for g in pgs if g.no not in out]) if was else None
        if g is not None:
            out[g.no] = {"section": g.section, "text": "", "before": was, "rows": items(g)}
            moved += 1
        elif was:   # 人が書いた文は黙って消さない
            orphans.append(p)
    want = {no for no, _ in res["empty"] + res["stock"]} | set(extra)
    for g in pgs:
        if g.no in want and g.no not in out:
            out[g.no] = {"section": g.section, "text": "", "rows": items(g)}
    points = [out[no] for no in sorted(out)] + orphans
    f = save(root, doc, points) if points else path_of(root, doc)
    return {"file": f, "todo": sum(not p["text"] for p in points), "moved": moved, "orphan": len(orphans)}


def listing(doc: str, res: dict) -> str:
    """空の枚と、その枚に載っている行の一覧（Markdown）。"""
    pgs = {g.no: g for g in res["pages"]}
    empty = sorted(res["empty"] + res["stock"])
    out = [f"# {doc}: 要点の文を書く枚 {len(empty)} 枚（全 {res['slides']} 枚）", "", "| 枚 | 目次の項目 | 題 | 入る行の数 | 載っている行・図 |", "|---|---|---|---|---|"]
    for no, sec in empty:
        g = pgs[no]
        says = {f"図の{k}": "・".join(v) for k, v in g.figures.items()}
        on = "<br>".join((f"{x}: {says[x][:120]}" if x in says else x).replace("|", "／") for x in items(g))
        out.append(f"| {no} | {sec} | {g.title} | {g.room[0]} | {on} |")
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="スライドの上部に出す、その 1 枚の要点の文")
    ap.add_argument("cmd", choices=["make", "check", "list"])
    ap.add_argument("--root", default=".")
    ap.add_argument("--doc", help="成果物 ID。省くとスライドのある文書の全部")
    ap.add_argument("--page", type=int, action="append", default=[], help="make: 空でない枚にも書く所を作る（何回でも）")
    ap.add_argument("--all", action="store_true", help="check: 文の無い枚も誤りにする")
    a = ap.parse_args(argv)
    if a.page and not a.doc:
        ap.error("--page は --doc と一緒に使う")
    root = pathlib.Path(a.root).resolve()
    ng = 0
    try:
        for doc, mp, variant in _plan(root, a.doc):
            if a.cmd == "make":
                r = refresh(root, mp, variant, a.page)
                print(f"{doc}: 文を書く所 {r['todo']} か所（うち行が変わって書き直す文 {r['moved']}）・当たる枚の無い文 {r['orphan']} つ → {r['file'].relative_to(root)}")
                continue
            res = survey(root, mp, variant)
            if a.cmd == "list":
                print(listing(doc, res))
                continue
            for b in res["bad"]:
                print(f"  誤り: {doc} {b}")
            if a.all:
                print("".join(f"  {why}: {doc} {sec}（{no} 枚目）\n" for why, k in (("文が無い", "empty"), ("決まり文句のまま", "stock")) for no, sec in res[k]), end="")
            print(f"{doc}: 要点の文 {res['placed']}・誤り {len(res['bad'])}・文の無い枚 {len(res['empty'])}・決まり文句のままの枚 {len(res['stock'])}（全 {res['slides']} 枚）")
            ng += len(res["bad"]) + (len(res["empty"]) + len(res["stock"]) if a.all else 0)
    except PointsError as e:
        print(f"誤り: {e}")
        return 1
    return 1 if ng else 0


if __name__ == "__main__":
    sys.exit(main())
