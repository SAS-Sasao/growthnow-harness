#!/usr/bin/env python3
"""blank_templates — 文書ごとの空の見本（雛形集）を作る。

  uv run python tools/blank_templates.py           # 作り直す（字か体裁が変わったファイルだけを書き換える）
  uv run python tools/blank_templates.py --check   # 汎用版: 書かずに、置いてある雛形が今の目録・原本の形・生成器と合うかを見る

出力先は、回す場所で決まる。
  - 汎用版: 雛形（pptx・xlsx・docx・html）は docs/templates/blank/（GitHub Pages に出る）、一覧は docs/templates.md、
    空の原本（YAML）は payload/templates/blank/原本/。payload には生成した雛形を置かない（同期で案件に配らないため）
  - 案件: 全部を tmp/blank/（Git に入れない所）に作る。deliverables/ と templates/ は書き換えない

雛形は手で直さない。元は次の 3 つで、目録に文書が増えれば、道具を回し直すだけで雛形が増える。
  - 目録（docs/documents.yaml）: 文書の一覧・形式・章・原本の置き場所（layout）
  - 原本の形（各 Skill の references/schemas.md の YAML の例）: 値を「ここに○○を書く」に置き換え、項目の説明を注記に写す
  - render.py: 空の原本を一時の案件に置いて、そのまま流し込む（Office は使わない）。図は「ここに図（元の項目: …）」の枠にする

作れない文書（原本の形がまだ schemas.md に無い等）は、章立てだけの見本を置き、一覧に「原本の形が未定義」と出す。
"""
from __future__ import annotations

import argparse
import contextlib
import filecmp
import html
import json
import os
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile
import zipfile

import source_yaml as yaml

import deliverable_paths as DP
import doc_map
import doc_style as ST
import id_shapes
import render as R
import tailor

ROOT = pathlib.Path(__file__).resolve().parent.parent
DEST = "templates/blank"      # payload の中。空の原本（YAML）と説明だけを置く
PAGES = "templates/blank"     # 汎用版の docs/ の下。生成した雛形を置く（Pages に出る）
LOCAL = "tmp/blank"           # 案件で回したときの出力先（Git に入れない）
SITE = "https://sas-sasao.github.io/growthnow-harness/templates.html"
SOURCES = "原本"              # 空の原本のフォルダの名前（下は案件のリポジトリと同じパス）
TODAY = "YYYY-MM-DD"      # 雛形の日付の欄
BIZ = "main"
SCHEMAS = (("req", ".claude/skills/req-docs/references/schemas.md"),
           ("req", ".claude/skills/mig-team/references/schemas.md"),
           ("design", ".claude/skills/design-docs/references/schemas.md"))

def active(catalog: dict) -> list[dict]:
    return [d for d in catalog.get("documents") or [] if d.get("status") != "廃止"]


# ---------------------------------------------------------------- 原本の形（schemas.md の YAML の例）
# 見出しにファイル名が無い例の行き先（見出しの一部 → 名前）
HEADINGS = (("機能仕様とバックエンドの処理", "function-specs"), ("状態の遷移", "business-requirements"),
            ("業務フローの `flow`", "business-requirements"), ("業務の区分", "business-requirements"),
            ("移行の設計", "migration-design"))
PATTERNS = (("entities/", "entities"), ("screens/*", "screen-detail"), ("rules/*", "rules"), ("specs/unit", "units"))
SKIP_HEADINGS = ("meta（", "問合せの候補", "目録の文書の項目", "変更の中身（")   # 変更の中身の雛形は change_log.py draft --cr が、前の文を写して作る
SKIP_KEYS = {"subsystems", "subsystems_common"}   # 空の定義でサブシステム別の版に割れないように


def blocks(text: str):
    """(見出しの並び [H2, H3, H4], 例の中身) を順に返す。"""
    heads: dict[int, str] = {}
    buf: list[str] | None = None
    for line in text.splitlines():
        if buf is not None:
            if line.startswith("```"):
                yield [heads[k] for k in sorted(heads)], "\n".join(buf)
                buf = None
            else:
                buf.append(line)
        elif line.startswith("```yaml"):
            buf = []
        else:
            m = re.match(r"(#{2,4}) (.*)", line)
            if m:
                n = len(m.group(1))
                heads = {k: v for k, v in heads.items() if k < n}
                heads[n] = m.group(2)


def heading_target(heads: list[str]) -> str | None:
    for h in reversed(heads):
        if any(x in h for x in SKIP_HEADINGS):
            return None
        for key, name in PATTERNS:
            if key in h:
                return name
        for key, name in HEADINGS:
            if key in h:
                return name
        m = re.search(r"([a-z][a-z-]+)\.yaml", h)
        if m:
            return m.group(1)
    return None


def segments(heads: list[str], src: str):
    """1 つの例を、行頭の「# 名前.yaml」で分ける。返すのは (名前, 中身)。"""
    name, buf = heading_target(heads), []
    for line in src.splitlines():
        m = re.match(r"#\s*([a-z][a-z-]+)\.yaml", line)
        if m:
            if any(x.strip() and not x.lstrip().startswith("#") for x in buf):
                yield name, "\n".join(buf)
            name, buf = m.group(1), []
        buf.append(line)
    yield name, "\n".join(buf)


def merge(a, b):
    """先の例を正にして、後の例の項目を足す。"""
    if isinstance(a, dict) and isinstance(b, dict):
        out = dict(a)
        for k, v in b.items():
            out[k] = merge(out[k], v) if k in out else v
        return out
    if isinstance(a, list) and isinstance(b, list):
        return a + b
    return a


def clean_comment(text: str) -> str:
    """項目の説明から、作った経緯（指摘の日付など）の括弧を落とす。"""
    text = re.sub(r"（[^（）]*(?:オーナー|20\d\d-\d\d-\d\d)[^（）]*）", "", text)
    return text.strip()


def comments_of(src: str, store: dict) -> None:
    for line in src.splitlines():
        m = re.match(r"^\s*(?:-\s+)?\{?\s*([A-Za-z_][\w-]*)\s*:.*?\s#\s*(\S.*)$", line)
        if m and clean_comment(m.group(2)):
            store.setdefault(m.group(1), clean_comment(m.group(2)))


def shapes(root: pathlib.Path) -> dict[tuple[str, str], dict]:
    """{(req | design, 名前): {"data": 例を合わせた形, "comments": {項目: 説明}}}。"""
    out: dict[tuple[str, str], dict] = {}
    for kind, rel in SCHEMAS:
        p = root / rel
        if not p.exists():
            continue
        for heads, src in blocks(p.read_text(encoding="utf-8")):
            for name, body in segments(heads, src):
                if not name:
                    continue
                try:
                    data = yaml.safe_load(body)
                except yaml.YAMLError:
                    continue
                if isinstance(data, list) and data and all(isinstance(x, dict) for x in data):
                    data = {"items": data}
                if not isinstance(data, dict):
                    continue
                if name == "function-specs" and "backend" in data:   # 機能の行の中の項目
                    name, data = "functions", {"items": [data]}
                s = out.setdefault((kind, name), {"data": {}, "comments": {}})
                s["data"] = merge(s["data"], data)
                comments_of(body, s["comments"])
    return out


# ---------------------------------------------------------------- 値を空にする
ID_VALUE = id_shapes.VALUE_RE
TYPE_VALUE = re.compile(r"^(?:string|decimal)\(\d+(?:,\d+)?\)$|^(?:string|integer|bigint|date|timestamp|boolean|text|int)$")
FIXED_KEYS = {"kind", "status", "means", "op", "io", "currency", "technique", "stage", "placeholder", "suru", "sc", "checked_by"}   # 決まった値の項目は例の値を残す
LIST_KEYS = {"type", "area", "category", "level", "impact", "likelihood", "handling"}   # docs/lists.yaml にある値なら残す項目
KEEP_NUMBERS = {"order", "level", "no", "seq", "priority", "years", "days_per_month", "phase", "step", "step_minutes"}
FILE_NUMBERS = {"plan-reviews.yaml": {"version", "delay_business_days", "progress_ratio", "progress_notice", "notice_weeks"}}   # その原本だけで例の数を残す項目（0 だと働きが変わる）
def label(key: str, file: str = "") -> str:
    if re.match(id_shapes.of("SC"), file):   # 画面の詳細は 1 画面 1 ファイル。呼び名の表は 1 つにまとめる
        file = "screen-detail.yaml"
    v = R.FILE_LABELS.get(file, {}).get(key) or R.LABELS.get(key)
    return v if v else str(key)


def options(comment: str) -> set[str]:
    """説明に「A / B / C」と書いてある値の一覧。"""
    head = re.split(r"[（(。]", comment)[0]
    return {x.strip() for x in head.split("/")} if "/" in head else set()


def blank(value, key: str, comments: dict, fixed: set[str], file: str = ""):
    if isinstance(value, dict):
        if value and not any(re.match(r"^[A-Za-z_][\w-]*$", str(k)) for k in value):   # 項目名が日本語の対応（入力の値の組など）
            k, v = next(iter(value.items()))
            return {"ここに項目の名前を書く": blank(v, key, comments, fixed, file)}
        out = {}
        for k, v in value.items():
            if k not in SKIP_KEYS:
                keep = k == "meta" or (file == "ui-parts.yaml" and k in ("tokens", "contrast"))   # 色と寸法と対比の組は例の値を残す
                out[k] = v if keep else blank(v, str(k), comments, fixed, file)
        return out
    if isinstance(value, list):
        if not value:
            return []
        if all(isinstance(x, dict) for x in value):   # 表は 1 行の書き方の例
            rep: dict = {}
            for x in value:
                rep = merge(rep, x)
            return [blank(rep, key, comments, fixed, file)]
        return [blank(value[0], key, comments, fixed, file)]
    if isinstance(value, bool) or value is None:
        return value
    if isinstance(value, (int, float)):
        return value if key in KEEP_NUMBERS or key in FILE_NUMBERS.get(file, ()) else 0
    if not isinstance(value, str):   # 日付
        return value
    t = value.strip()
    if key in ("id", "from", "to") and re.match(r"^[A-Za-z][\w-]{0,11}$", t):   # 図の要素の短い名前（線の両端が指す）
        return value
    if not t or t == "TBD" or ID_VALUE.match(t) or TYPE_VALUE.match(t) or re.match(r"^\d{4}-\d{2}(-\d{2})?$", t):
        return value
    if t.startswith("enum("):
        return "enum(区分1,区分2)"
    if key in FIXED_KEYS or (key in LIST_KEYS and t in fixed) or t in options(comments.get(key, "")):
        return value
    return f"ここに{label(key, file)}を書く"


PREFIXED = id_shapes.PREFIXED_RE


def defined_ids(value, out: dict[str, str]) -> None:
    """表に残した行の ID を、頭の文字ごとに 1 つ覚える。"""
    if isinstance(value, dict):
        m = PREFIXED.match(str(value.get("id") or ""))
        if m:
            out.setdefault(m.group(1), str(value["id"]))
        for v in value.values():
            defined_ids(v, out)
    elif isinstance(value, list):
        for v in value:
            defined_ids(v, out)


def point_refs(value, ids: dict[str, str]):
    """無い行を指す ID（人の SH-02 など）を、残した行の ID に向け直す。行の定義（id）は変えない。
    向け直した結果が自分の行になる欄（上長・次の業務・前の環境など）は、空にする。"""
    if isinstance(value, dict):
        out = {k: (v if k in ("id", "meta") else point_refs(v, ids)) for k, v in value.items()}
        own = value.get("id")
        if isinstance(own, str):
            for k, v in out.items():
                if k not in ("id", "meta") and v == own:
                    out[k] = ""
                elif isinstance(v, list) and own in v:
                    out[k] = [x for x in v if x != own]
        return out
    if isinstance(value, list):
        out = [point_refs(v, ids) for v in value]
        return list(dict.fromkeys(out)) if out and all(isinstance(x, str) for x in out) else out
    if isinstance(value, str):
        m = PREFIXED.match(value)
        return ids.get(m.group(1), value) if m else value
    return value


# 種類ごとに別の表・別の枚になる項目は、種類ごとに 1 行の例を置く（(原本, 並び, 項目, 足す値)）
ROWS_PER_KIND = (("functional-requirements", "items", "kind", ("帳票", "データ", "外部IF")),
                 ("nonfunctional-requirements", "items", "category", ("移行性",)),
                 ("operations", "tasks", "area", ("保守",)),
                 ("architecture", "containers", "name", ("ここに別の名前を書く",)),   # 構成要素が 2 つあると、モジュール設計書に列が出る形を見本にする
                 ("modules", "items", "container", ("ここに別の名前を書く",)))


def rows_per_kind(stem: str, data: dict) -> dict:
    if stem == "modules" and (data.get("items") or [{}])[0].get("container"):
        data["items"][0]["container"] = "ここに名前を書く"   # 方式の構成要素の名前と同じ字にする（方式に無い名前は列の数に入らない）
    for name, key, field, values in ROWS_PER_KIND:
        rows = data.get(key)
        if stem != name or not rows or not isinstance(rows[0], dict):
            continue
        first = str(rows[0].get("id") or "")
        head, _, no = first.rpartition("-")
        for k, v in enumerate(values, 1):
            if v != rows[0].get(field):
                more = {**rows[0], field: v}
                if no.isdigit():
                    more["id"] = f"{head}-{int(no) + k:0{len(no)}d}"
                rows.append(more)
    return data


def fixed_values(root: pathlib.Path) -> set[str]:
    p = root / "docs/lists.yaml"
    d = yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else {}
    return {str(v) for x in ((d or {}).get("lists") or {}).values() for v in x.get("values") or []}


def dump(data: dict, comments: dict) -> str:
    """YAML にして、項目の説明を最初に出た行の後ろに注記で付ける。"""
    body = yaml.safe_dump(json.loads(json.dumps(data, ensure_ascii=False, default=str)), allow_unicode=True, sort_keys=False, width=1000)
    seen: set[str] = set()
    out = ["# 空の見本。値を書き換えて使う。注記は項目の説明（tools/blank_templates.py が原本の形から作った。手で直さない）"]
    for line in body.splitlines():
        m = re.match(r"^\s*(?:- )*([A-Za-z_][\w-]*):", line)
        if m and m.group(1) in comments and m.group(1) not in seen:
            seen.add(m.group(1))
            line += f"   # {comments[m.group(1)]}"
        out.append(line)
    return "\n".join(out) + "\n"


def source_paths(catalog: dict) -> dict[str, tuple[str, str]]:
    """原本の相対パス → 形の鍵。置き場所は目録の layout（docs/）と、設計の詳細の決まった置き場所（specs/）。"""
    out: dict[str, tuple[str, str]] = {}
    for base, dirs in (catalog.get("layout") or {}).items():
        kind = "design" if base.startswith("docs/02") else "req"
        for sub, names in (dirs or {}).items():
            for n in names or []:
                rel = base + ("" if sub == "." else f"/{sub}") + f"/{n}"
                stem = n.removesuffix(".yaml")
                out[rel] = ("design" if stem == "environments" else kind, stem)
    sd = f"specs/design/{BIZ}"
    out.update({f"{sd}/entities/EN-001.yaml": ("design", "entities"), f"{sd}/screens/SC-01.yaml": ("design", "screen-detail"),
                f"{sd}/rules/RL-01.yaml": ("design", "rules"), f"specs/unit/{BIZ}/units.yaml": ("design", "units"),
                "docs/00-project/environments.yaml": ("design", "environments")})
    return out


OPENAPI = """# 空の見本。API の定義（OpenAPI 3）。一覧の表と API の定義の章の元
openapi: 3.0.3
info: {title: ここに API の名前を書く, version: "1"}
paths:
  /ここにパスを書く:
    get:
      x-id: API-001
      x-fn: [FN-001]
      summary: ここに API の目的を書く
      responses:
        "200": {description: ここに応答を書く}
"""


def real_tables(made: dict, raw: dict) -> list[str]:
    """エンティティの表の名前（物理名）は、原本の形の例の値（order_header）を残す。書き込みの場所の文（ここにテーブル名を書く）は
    表の名前の形でないので、結合テストの evidence の欄が指すと検査の誤りになり、雛形の成績書に誤りの文が出る（雛形は書き方の正しい見本にする）。"""
    out = []
    for rel, (data, _) in made.items():
        t = str((raw.get(rel) or {}).get("table") or "")
        if "/entities/" in rel and isinstance(data, dict) and re.match(r"^[a-z][a-z0-9_]*$", t):
            data["table"] = t
            out.append(t)
    return out


def fit_evidence(data: dict, tables: list[str]) -> dict:
    """結合テストの evidence の欄を、空の原本の中で書き方の正しい見本にする: 手順の番号は手順の数に収め、表はエンティティの表を指す。"""
    for it in data.get("items") or []:
        for p in (it.get("patterns") or []) if isinstance(it, dict) else []:
            if not isinstance(p, dict):
                continue
            n = max(1, len(p.get("steps") or []))
            for e in p.get("evidence") or []:
                if isinstance(e, dict) and isinstance(e.get("step"), int):
                    e["step"] = min(max(1, e["step"]), n)
                for d in (e.get("db") or []) if isinstance(e, dict) else []:
                    if isinstance(d, dict) and tables:
                        d["table"] = tables[0]
    return data


def write_sources(root: pathlib.Path, catalog: dict, dest: pathlib.Path) -> dict[str, str]:
    """空の原本を dest の下に書く。返すのは {相対パス: 本文}。"""
    shp, fixed = shapes(root), fixed_values(root)
    out: dict[str, str] = {}
    made, ids = {}, {}
    for rel, key in source_paths(catalog).items():
        s = shp.get(key) or shp.get(("design" if key[0] == "req" else "req", key[1]))   # 置き場と、形を書いた Skill が違う原本（テスト結果・運用保守）
        if s:
            made[rel] = (blank(s["data"], "", s["comments"], fixed, pathlib.PurePosixPath(rel).name), s["comments"])
            defined_ids(made[rel][0], ids)
    tables = real_tables(made, {rel: shp[key]["data"] for rel, key in source_paths(catalog).items() if shp.get(key)})
    for rel, (data, comments) in made.items():
        data = point_refs(data, ids)
        if rel.endswith("/integration-tests.yaml"):
            data = fit_evidence(data, tables)
        if rel.endswith("/functions.yaml"):   # process は業務要件では業務フロー、機能一覧では処理の手順
            data = json.loads(json.dumps(data, ensure_ascii=False).replace("ここに業務フローを書く", "ここに処理の手順を書く"))
        if rel.endswith(("/legacy-spec.yaml", "/traceability.yaml")):   # function は設計では関数、現行の引き継ぎの原本では機能
            data = json.loads(json.dumps(data, ensure_ascii=False).replace("ここに関数の名前を書く", "ここに機能を書く"))
        if rel.endswith("/test-results.yaml"):   # 段の名前は、全体テスト計画の段（levels の name）と同じ字にする
            data = json.loads(json.dumps(data, ensure_ascii=False, default=str).replace("ここに段を書く", "ここに名前を書く"))
        if rel.startswith(("docs/01", "docs/02-design/00-architecture", "docs/02-design/05-modules", "docs/02-design/06-tests", "docs/03")):
            data = rows_per_kind(pathlib.PurePosixPath(rel).stem, data)
        out[rel] = dump(data, comments)
    out[f"specs/design/{BIZ}/openapi.yaml"] = OPENAPI
    for rel, body in out.items():
        p = dest / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(body, encoding="utf-8")
    return out


# ---------------------------------------------------------------- 流し込み
def figure_text(kind: str) -> str:
    import diagrams
    k = diagrams.KINDS.get(kind)
    if not k:
        return "ここに図"
    needs = "・".join(diagrams.FILE_WORDS.get(n, n) for n in k[2])
    return f"ここに図: {k[0]}" + (f"（元の項目: {needs}）" if needs else "")


def _figure_html(kind, data, **_):
    return ('<figure class="fig"><p style="border:1px dashed currentColor;padding:2rem;text-align:center">'
            f'{html.escape(figure_text(kind))}</p></figure>')


SLIDE_FIGURES = ("org", "arch", "flow", "states", "screen_flow", "master_schedule", "cloud_overview", "system_flow")


def _figure_slide(deck, root, sec):
    import render_slides as S
    lab = S._sec_label(sec)
    s = deck.add("本文", lab, covers=sec.get("covers"), detail=sec.get("detail"))
    src = "・".join(dict.fromkeys(R.TITLES.get(pathlib.PurePosixPath(p).name, pathlib.PurePosixPath(p).stem) for p in S.sec_sources(sec)))
    top = getattr(deck, "lead", None)
    y = top[0] + top[1] + S.LEAD_GAP if top else S.BODY_TOP
    S.box(s, S.MARGIN, y, S.W - 2 * S.MARGIN, S.BODY_BOTTOM - y - S.Inches(0.1),
          f"ここに図: {S.TYPE_LABEL.get(sec['type'], sec['type'])}（元の項目: {src or '原本'}）", dash=True)


@contextlib.contextmanager
def patched():
    """render の中の置き場所と図を、雛形用に差し替える（render 側は直さない）。"""
    import diagrams
    import render_slides as S
    keep = (diagrams.render_figure, R.svg_diagram, dict(S.RENDERERS), dict(R.LABELS))
    diagrams.render_figure = _figure_html
    R.svg_diagram = lambda doc, title: _figure_html("architecture", {})
    for t in SLIDE_FIGURES:
        if t in S.RENDERERS:
            S.RENDERERS[t] = _figure_slide
    try:
        yield
    finally:
        diagrams.render_figure, R.svg_diagram = keep[:2]
        S.RENDERERS.clear()
        S.RENDERERS.update(keep[2])
        R.LABELS.clear()
        R.LABELS.update(keep[3])


def project_dir(root: pathlib.Path, catalog: dict, tmp: pathlib.Path, sources: dict[str, str]) -> None:
    """空の原本だけを持つ一時の案件。meta は外し、目録の想定（expects）で章に入れる。"""
    (tmp / "project.yaml").write_text(f"project: {{name: （案件の名前）, customer: （発注元）, business: {BIZ}}}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    for f in ("documents.yaml", "lists.yaml"):
        shutil.copy(root / "docs" / f, tmp / "docs" / f)
    # 案件が決めるまで待つ成果物も、ほかの成果物と同じく作る案として空の見本を置く（tools/tailor.py の waiting）
    tbl = tailor.table(root)
    (tmp / tailor.DEFAULTS).parent.mkdir(parents=True, exist_ok=True)
    (tmp / tailor.DEFAULTS).write_text(yaml.safe_dump({**tbl, "rules": [r for r in tbl.get("rules") or [] if not r.get("wait")]}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    # 成果物定義書の案件の定義は、空の見本の値が汎用版の既定の定義を差し替えてしまうので流し込まない（空の原本としては配る）
    skip = {"docs/00-project/environments.yaml", "docs/00-project/revisions.yaml", "docs/00-project/deliverable-definitions.yaml"}
    for rel, body in sources.items():
        if rel in skip:
            continue
        p = tmp / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        data = yaml.safe_load(body)
        if rel.startswith("docs/") and isinstance(data, dict):
            data.pop("meta", None)
        p.write_text(yaml.safe_dump(data, allow_unicode=True, sort_keys=False), encoding="utf-8")


def outline(d: dict, folder: pathlib.Path) -> str:
    """流し込みで作れなかった文書の、章立てだけの見本。"""
    body = [f'<h1>{html.escape(d["name"])}</h1>', f'<p class="lead">成果物 ID: {d["id"]}</p>',
            f'<p>{html.escape(str(d.get("summary") or "ここに記載の概要を書く"))}</p>']
    for p in d.get("parts") or [{"part": 1, "name": d["name"]}]:
        body.append(f'<h2>{html.escape(str(p["part"]))}. {html.escape(str(p["name"]))}</h2><p>ここに{html.escape(str(p["name"]))}を書く</p>')
    name = f'{d["id"]}_{DP.short_name(d)}.html'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(R.page(f'{d["id"]} {d["name"]}', "".join(body), at=f"{DP.doc_dir(d)}/{name}".lstrip("/")), encoding="utf-8")
    return name


def review_blank(d: dict, root: pathlib.Path, tmp: pathlib.Path, out: pathlib.Path) -> list[pathlib.Path]:
    """レビュー指摘表（成果物ごとに作る台帳）は、対象を空にした 1 冊を置く。"""
    import review_sheet
    folder = out / DP.doc_dir(d)
    folder.mkdir(parents=True, exist_ok=True)
    target = {"id": "DOC-○○", "name": "（対象の成果物の名前）", "file_name": "対象"}
    book = folder / f'{d["id"]}_{DP.short_name(d)}.xlsx'
    review_sheet.build(book, target, [], R.DL.load_lists(root)[0], TODAY)
    return [book]


def evidence_blank(d: dict, root: pathlib.Path, tmp: pathlib.Path, out: pathlib.Path) -> list[pathlib.Path]:
    """テストの成績書（backlog 350）は、空の原本から記録の無い（全部が未実施の）1 冊を作る。"""
    import evidence_book as EB
    none = tmp / "_no_evidence"   # 記録の置き場を空にする（未実施だけの見本）
    if d["id"] == "DOC-T07":
        return EB.build_unit(tmp, out / DP.doc_dir(d), today=TODAY, junit=none / "junit.xml")
    files = []
    for lv in EB.IT_LEVELS:   # シナリオの段ごとに、その段のフォルダへ（内部結合と外部結合を混ぜない。同じ DOC-T06 のまま）
        if EB.load_spec(tmp, lv):
            where = out / DP.STAGES["T"] / (EB.level_folder(lv) or lv) / DP.dir_name(d)
            shutil.rmtree(where, ignore_errors=True)
            files += EB.build_it(tmp, where, today=TODAY, evdir=none, level=lv, form=True)
    return files


SAID = "ここに処理の概要を書く（ソースの先頭の説明が入る）"
PROGRAMS = {"src/app/adapter/web_api/order_api.py": f'"""{SAID}"""\nfrom app.application import order_entry\n\nadd = order_entry.add\n',
            "src/app/application/order_entry.py": f'"""{SAID}"""\nfrom app.adapter.persistence import order_store\nfrom app.domain import order\n\n\ndef add(x):\n    order.check(x)\n    order_store.save(x)\n',
            "src/app/adapter/persistence/order_store.py": f'"""{SAID}"""\n\n\ndef save(x):\n    return x\n',
            "src/app/domain/order.py": f'"""{SAID}"""\n\n\ndef check(x):\n    return x\n',
            "src/app/domain/clock.py": f'"""{SAID}"""\n\n\ndef now():\n    return None\n',
            "src/web/internal/OrderEntry.tsx": f"// {SAID}\nexport const OrderEntry = () => null;\n",
            "tests/unit/test_order.py": "def test_add():\n    pass\n"}


def program_blank(d: dict, root: pathlib.Path, tmp: pathlib.Path, out: pathlib.Path) -> list[pathlib.Path]:
    """プログラム一覧は、分け方のひな形と小さいソース（PROGRAMS）から 1 冊を作る。図の字の幅を測るので、和文の字体が無い機械では作れない。"""
    import program_book
    import program_scan
    if no_font():
        return []
    work, book = tmp / "_programs", out / DP.doc_file(d, "xlsx")
    for rel, text in {**PROGRAMS, program_scan.MAP: (root / "templates/program-map.yaml").read_text(encoding="utf-8")}.items():
        (work / rel).parent.mkdir(parents=True, exist_ok=True)
        (work / rel).write_text(text, encoding="utf-8")
    subprocess.run(["git", "init", "-q", str(work)], check=True)   # 道具は、Git が見ているファイルを数える
    program_book.build({**program_scan.measure(work), "date": TODAY}, book, "")
    return [book]


# render.py でない道具が本を作る文書 → 空の見本を作る関数。同じ形の文書を目録に足したら、ここに足す
# （書き忘れると章立てだけの HTML になり、雛形集の試験「目録の全部の文書に、形式ごとの見本がある」が赤になる）
OWN_TOOL = {"DOC-P15": review_blank, "DOC-T06": evidence_blank, "DOC-T07": evidence_blank, "DOC-B10": program_blank}


def own_blanks(catalog: dict, root: pathlib.Path, tmp: pathlib.Path, out: pathlib.Path, kept: list[str]) -> dict[str, list[pathlib.Path]]:
    """OWN_TOOL の文書の見本。字体が無くて作れない物は、置いてある見本をそのまま使い、名前を kept に足す（無ければ章立てだけになる）。"""
    made = {}
    for d in active(catalog):
        if d["id"] in OWN_TOOL:
            shutil.rmtree(out / DP.doc_dir(d), ignore_errors=True)   # 集計の README などは置かない
            made[d["id"]] = OWN_TOOL[d["id"]](d, root, tmp, out)
            placed = places(root)["blank"] / DP.doc_file(d, "xlsx")
            if not made[d["id"]] and no_font() and placed.is_file():
                book = out / DP.doc_file(d, "xlsx")
                book.parent.mkdir(parents=True, exist_ok=True)
                made[d["id"]] = [pathlib.Path(shutil.copy(placed, book))]
                kept.append(book.name)
    return made


def strip_marks(path: pathlib.Path) -> None:
    """空の見本は公開する物なので、公的な様式が持つ元の機関の機密ラベルの印と、印刷の足の「Confidential」を持ち込まない。"""
    R.render_forms.strip_parts(path, (*R.render_forms.LABELS_IN_FILE, (rb"&amp;LConfidential(?=&amp;|<)", "xl/worksheets/")))


def build(root: pathlib.Path, out: pathlib.Path) -> dict:
    """雛形の一式を out に作る。返すのは {"documents": [(目録の文書, [ファイル], 原本から作れたか)], "errors": [...]}。"""
    catalog, kept = R.render_forms.load_catalog(root)[0], []
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        sources = write_sources(root, catalog, out / SOURCES)
        project_dir(root, catalog, tmp, sources)
        with patched():
            res = R.render(tmp, out, today=TODAY, office_fit="off", base_stamp=False)   # 空の見本は取り込まないので刻印を持たない
        own = own_blanks(catalog, root, tmp, out, kept)
    for x in [p for p in out.rglob("*") if p.suffix in (".docx", ".xlsx")]:
        strip_marks(x)
    for x in out.rglob(DP.REVIEW):   # 成果物ごとのレビュー指摘表の雛形は置かない（DOC-P15 の 1 冊だけを置く）
        shutil.rmtree(x)
    (out / R.TRACE).unlink(missing_ok=True)
    made = dict(res["documents"])
    rows = []
    for d in active(catalog):
        rel = DP.doc_dir(d)
        folder = out / rel if rel else out
        ok = True
        if own.get(d["id"]):
            pass   # 別の道具の本（OWN_TOOL）
        elif d.get("builtin") == "deliverables":
            files = list(made.get(d["id"]) or [])
        elif not made.get(d["id"]):
            outline(d, folder)
            ok = False
        if rel:
            for x in list(folder.rglob("_*.xlsx")) if folder.is_dir() else []:   # 社内用のファイル（名前が _ で始まる）は見本に置かない
                x.unlink()
            files = sorted(p.relative_to(out).as_posix() for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
        rows.append((d, files, ok))
    return {"documents": rows, "errors": res["errors"], "kept": kept}


# ---------------------------------------------------------------- 一覧の頁
FORMATS = {".html": "HTML", ".pptx": "PowerPoint", ".xlsx": "Excel", ".docx": "Word"}
INTRO = """この頁で分かること: 案件で作る文書の一覧と、文書ごとの空の見本。

- 形式の名前（HTML・Excel など）を押すと、見本が開く。Office のファイルは手元に落ちる
- 見本では、値の所に「ここに○○を書く」とある。表は書き方の例が 1 行、図は「ここに図」の枠である
- 並びは工程の順である。移行・インフラの文書は、作る工程（設計・テストなど）の表にもある。「使う場面」に、文書の中身がある

| 項目 | 内容 |
|---|---|
| 対象 | 文書の目録にある、廃止していない文書の全部 |
| 読む人 | 文書を作る担当者・何を作るかを決める PM |
"""
MADE = "この頁は `tools/blank_templates.py` が、文書の目録と原本の形から作る（手で直さない）。"


def generic(root: pathlib.Path) -> bool:
    """汎用版のリポジトリの payload/ で回しているか（案件のリポジトリには bin/ が無い）。"""
    return root.name == "payload" and (root.parent / "bin/sync_projects.py").exists()


def places(root: pathlib.Path) -> dict[str, pathlib.Path]:
    """出力先。blank は雛形、sources は空の原本。"""
    if generic(root):
        return {"blank": root.parent / "docs" / PAGES, "sources": root / DEST / SOURCES}
    return {"blank": root / LOCAL, "sources": root / LOCAL / SOURCES}


def stages_of(result: dict) -> dict[str, list]:
    """工程の名前 → 文書の行。並びは成果物のフォルダと同じ（番号の順）。成果物一覧は直下に置くが、工程は共通。"""
    found: dict[str, list] = {}
    for row in result["documents"]:
        found.setdefault((DP.stage_dir(row[0]) or DP.STAGES["X"]).split("/")[0], []).append(row)
    return {k.split("-", 1)[1]: found[k] for k in sorted(found)}


def listing(result: dict, link) -> str:
    """工程ごとの表（Markdown）。link(DEST からの相対パス) → リンク先。見本のリンク（形式の名前）は、横に送らずに見える位置に置く。"""
    out = []
    for stage, rows in stages_of(result).items():
        out += [f"## {stage}", "", "| 文書 ID | 名前 | 見本（形式） | 使う場面 |", "|---|---|---|---|"]
        for d, files, ok in rows:
            shown = []
            for suf, name in FORMATS.items():
                hit = [f for f in files if f.endswith(suf)]
                if hit:
                    shown.append(f'[{name}{f"（{len(hit)} 件）" if len(hit) > 1 else ""}]({link(hit[0])})')
            use = str(d.get("summary") or "").replace("|", "／").replace("\n", " ")
            note = ("（1 件 1 ファイル）" if d.get("each") else "") + ("" if ok else "（章立てだけ。原本の形が未定義）")
            note += "（補足資料。顧客が様式を指定した案件だけ）" if d.get("supplement") else ""
            out.append(f'| {d["id"]} | {d["name"]} | {"・".join(shown) or "—"} | {use}{note} |')
        out.append("")
    return "\n".join(out).rstrip()


def pages(root: pathlib.Path, result: dict) -> dict[pathlib.Path, str]:
    """一覧の頁。汎用版: docs/templates.md（build_docs が HTML にする）と payload/templates/blank/README.md。案件: tmp/blank/README.md と .gitignore。"""
    from urllib.parse import quote
    head = f"# 雛形集\n\n{INTRO}\n"
    if not generic(root):
        return {root / LOCAL / "README.md":
                head + f"原本の YAML の空の形は [{SOURCES}/]({quote(SOURCES)}/) にある（項目の説明は注記）。{MADE}\n\n"
                + listing(result, lambda f: quote(f)) + "\n",
                # .gitignore を足す前に作った案件でも、出力が Git に入らないようにする
                root / LOCAL / ".gitignore": "*\n"}
    source = "https://github.com/SAS-Sasao/growthnow-harness/tree/main/payload/" + DEST + "/" + quote(SOURCES)
    return {
        root.parent / "docs/templates.md":
            head.rstrip("\n") + "\n| 関連 | 置き場所と列は[成果物の形](./deliverable-specs.md)、作る手順は[要件定義](./guide-req.md)・[設計](./guide-design.md)チームの頁。作る文書を決める手順は[テーラリング](./guide-pj.md#s-テーラリング-作る文書-顧客提示-Pages) |\n\n"
            "工程から探す: " + "・".join(f"[{n}](#s-{n})" for n in stages_of(result)) + "\n\n"
            f"案件のリポジトリで `uv run python tools/blank_templates.py` を回すと、同じ見本が `{LOCAL}/` にできる。"
            f"原本の YAML の空の形は [{SOURCES}/]({source}) にある（項目の説明は注記）。{MADE}\n\n"
            + listing(result, lambda f: f"./{PAGES}/{quote(f)}") + "\n",
        root / DEST / "README.md":
            f"# 雛形集（空の原本）\n\n`{SOURCES}/` は、原本の YAML の空の形である（案件のリポジトリと同じパス。項目の説明は注記。手で直さない）。\n\n"
            "文書ごとの空の見本（HTML・PowerPoint・Excel・Word）は、ここには置かない。\n"
            f"雛形の見本は [Pages の雛形集の頁]({SITE})、手元で作るなら `uv run python tools/blank_templates.py`（出力は `{LOCAL}/`）。\n",
    }


# ---------------------------------------------------------------- 照合と書き込み
def text_of(p: pathlib.Path) -> str:
    """ファイルの字だけを取り出した文字列（Office のファイルの体裁は same_office で比べる）。"""
    if p.suffix == ".pptx":
        from pptx import Presentation
        out = []
        for i, s in enumerate(Presentation(str(p)).slides, 1):
            out.append(f"## {i}")
            for sh in s.shapes:
                if sh.has_text_frame:
                    out.append(sh.text_frame.text)
                elif getattr(sh, "has_table", False) and sh.has_table:
                    out += [" | ".join(c.text for c in r.cells) for r in sh.table.rows]
        return R.norm("\n".join(out))
    return R.norm(R.render_forms.text_of_file(p))


OFFICE = (".xlsx", ".pptx", ".docx")


def _plain(data: bytes) -> str:
    """部品の中身から、版と日付（タグとコミットで変わる）を外した文字列。openpyxl は日本語を文字参照で書くので、先に戻す。"""
    t = html.unescape(data.decode("utf-8", errors="replace"))
    for rx, to in ((R.render_forms.VERSION_RE, "{版}"), (R.render_forms.DATE_RES[0], r"\g<1>{日付}"), (R.render_forms.DATE_RES[1], "{日付}")):
        t = rx.sub(to, t)
    return R.norm(t)


def _png_size(data: bytes) -> bytes:
    """PNG の縦横の大きさ（IHDR の幅と高さ）。PNG でなければ中身の全部。"""
    return data[16:24] if data[:8] == b"\x89PNG\r\n\x1a\n" else data


def has_media(p: pathlib.Path) -> bool:
    with zipfile.ZipFile(p) as z:
        return any("/media/" in n for n in z.namelist())


def no_font() -> bool:
    """この PC に日本語の字体が無いか。"""
    return doc_map._font_file(str((ST.load().get("font") or {}).get("family_en") or "BIZ UDPGothic")) is None


def no_font_for(fresh: pathlib.Path, placed: pathlib.Path) -> bool:
    """この PC に日本語の字体が無く、図を作れなかったファイルか（字体が無い かつ 置いてある見本の側にだけ画像がある）。
    字体があるのに画像が消えたファイルは含めない（道具の間違いなので「違う」と知らせる）。"""
    return placed.suffix in OFFICE and has_media(placed) and not has_media(fresh) and no_font()


def unseen_note(names: list[str]) -> str:
    return f"字体が無いので体裁は見ていない: {len(names)} 冊（{'・'.join(names)}）"


def same_office(a: pathlib.Path, b: pathlib.Path) -> bool:
    """Office のファイルの中の部品（XML）を全部比べる。字だけでなく、行の高さ・列の幅・字の大きさ・結合・罫線・塗り・図形の位置も違えば「違う」。
    見る属性を並べないのは、並べ忘れた体裁が古いまま残るため。圧縮の時刻と文書情報（docProps/。画面に出ない）は比べない。
    貼った画像（PNG）は縦横の大きさで比べる。画素は、図を描く字体が PC ごとに違うと変わるため。"""
    with zipfile.ZipFile(a) as x, zipfile.ZipFile(b) as y:
        names = [{n for n in z.namelist() if not n.startswith("docProps/")} for z in (x, y)]
        if names[0] != names[1]:
            return False
        pairs = ((n, x.read(n), y.read(n)) for n in sorted(names[0]))
        return all(u == v or (_png_size(u) == _png_size(v) if "/media/" in n else _plain(u) == _plain(v)) for n, u, v in pairs)


def same(a: pathlib.Path, b: pathlib.Path) -> bool:
    if filecmp.cmp(a, b, shallow=False):
        return True
    if a.suffix in OFFICE:
        return same_office(a, b)
    return a.suffix == ".html" and text_of(a) == text_of(b)   # HTML は体裁も字として書いてあるので、これで両方を見ている


def files_under(base: pathlib.Path) -> dict[str, pathlib.Path]:
    return {p.relative_to(base).as_posix(): p for p in sorted(base.rglob("*"))
            if p.is_file() and not p.name.startswith("~$") and p.name != ".DS_Store"} if base.is_dir() else {}


def sync_dir(fresh: pathlib.Path, dest: pathlib.Path, root: pathlib.Path, write: bool,
             unseen: list[str] | None = None) -> list[str]:
    """fresh と dest を突き合わせる。write なら dest を fresh にそろえる（字も体裁も同じファイルは書き換えない）。
    字体が無くて図を作れなかったファイルは字だけを比べ、名前を unseen に足す。図の入った見本を、図の無い物で上書きしない。"""
    want, have = files_under(fresh), files_under(dest)
    base = root.parent if generic(root) else root
    diffs = []
    for n in sorted(set(want) | set(have)):
        shown = os.path.relpath(dest / n, base)
        if n not in want:
            diffs.append(f"余分（古い）: {shown}")
            if write:
                have[n].unlink()
            continue
        if n in have and same(want[n], have[n]):
            continue
        if n in have and no_font_for(want[n], have[n]):
            if unseen is not None:
                unseen.append(want[n].name)
            if text_of(want[n]) != text_of(have[n]):
                diffs.append(f"{'字体が無いので作り直せない' if write else '中身が違う'}: {shown}")
            continue
        what = "無い" if n not in have else "体裁が違う" if want[n].suffix in OFFICE and text_of(want[n]) == text_of(have[n]) else "中身が違う"
        diffs.append(f"{what}: {shown}")
        if write:
            (dest / n).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy(want[n], dest / n)
    if write and dest.is_dir():
        for sub in sorted((x for x in dest.rglob("*") if x.is_dir()), key=lambda x: len(x.parts), reverse=True):
            if not any(sub.iterdir()):
                sub.rmdir()
    return diffs


def run(root: pathlib.Path, write: bool) -> tuple[list[str], dict]:
    """作り直して、置いてある雛形と突き合わせる。write なら違うものを書き換える。返すのは (違いの一覧, build の結果)。"""
    with tempfile.TemporaryDirectory() as t:
        fresh = pathlib.Path(t) / "blank"
        fresh.mkdir()
        result = build(root, fresh)
        unseen = result["unseen"] = list(result["kept"])   # 字体が無いので体裁を見ていないファイル
        to = places(root)
        if generic(root):   # 空の原本は payload に、雛形は Pages に分ける
            src = pathlib.Path(t) / "sources"
            shutil.move(fresh / SOURCES, src)
            diffs = sync_dir(src, to["sources"], root, write) + sync_dir(fresh, to["blank"], root, write, unseen)
        else:
            for p, text in pages(root, result).items():
                (fresh / p.name).write_text(text, encoding="utf-8")
            return sync_dir(fresh, to["blank"], root, write, unseen), result
        for p, text in pages(root, result).items():
            if not p.exists() or p.read_text(encoding="utf-8") != text:
                diffs.append(f"中身が違う: {os.path.relpath(p, root.parent)}")
                if write:
                    p.parent.mkdir(parents=True, exist_ok=True)
                    p.write_text(text, encoding="utf-8")
    return diffs, result


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    ap.add_argument("--check", action="store_true", help="汎用版: 書かずに、置いてある雛形が合っているかだけ見る")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    if a.check and not generic(root):
        print(f"blank_templates --check: 照合は汎用版でだけ行う（案件では {LOCAL}/ に作り直すだけでよい）")
        return 0
    diffs, result = run(root, write=not a.check)
    n = len(result["documents"])
    outline_only = [d["id"] for d, _, ok in result["documents"] if not ok]
    where = os.path.relpath(places(root)["blank"], root.parent if generic(root) else root)
    if result["unseen"]:
        print(f"blank_templates: {unseen_note(result['unseen'])}")
    if a.check:
        if diffs:
            print(f"blank_templates --check: {where}/ が合わない（{len(diffs)} 件）。`uv run python tools/blank_templates.py` で作り直す")
            for x in diffs:
                print(f"  - {x}")
            return 1
        print(f"blank_templates --check: {n} 文書の雛形が合っている")
        return 0
    stuck = [x for x in diffs if x.startswith("字体が無いので作り直せない")]
    print(f"blank_templates: {n} 文書の雛形を {where}/ に作った（書き換え {len(diffs) - len(stuck)} 件）")
    for x in stuck:
        print(f"  - {x}")
    if outline_only:
        print("  章立てだけ（原本の形が未定義）: " + "・".join(outline_only))
    for e in result["errors"]:
        print(f"  空の値のため検査に残ったもの: {e}")
    return 1 if stuck else 0


if __name__ == "__main__":
    sys.exit(main())
