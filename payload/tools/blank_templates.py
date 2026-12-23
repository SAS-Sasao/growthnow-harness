#!/usr/bin/env python3
"""blank_templates — 文書ごとの空の見本（雛形集）を作る。

  uv run python tools/blank_templates.py           # 作り直す（中身の文字が変わったファイルだけを書き換える）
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
import sys
import tempfile

import yaml

import render as R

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

# TODO: 構成の実装（tools/deliverable_paths.py）が入ったら、STAGES・doc_dir をそちらの関数に置き換える
STAGES = {"X": "00-共通", "P": "10-PJ管理", "R": "20-要件定義", "D": "30-設計", "T": "40-テスト",
          "B": "50-実装", "I": "60-インフラ", "M": "70-移行"}
SUPPLEMENT_DIR = "99-補足資料"
OTHER_DIR = "90-その他"


def short_name(d: dict) -> str:
    each = d.get("each") if isinstance(d.get("each"), dict) else {}
    name = str(each.get("folder") or d.get("file_name") or d.get("name") or "")
    return re.sub(r'[\\/:*?"<>|\s]+', "", re.sub(r"（.*?）|\(.*?\)", "", name) if not d.get("file_name") else name) or "文書"


def stage_dir(d: dict) -> str:
    if d.get("supplement"):
        return SUPPLEMENT_DIR
    m = re.match(r"DOC-([A-Z])\d{2}", str(d.get("id", "")))
    return STAGES.get(m.group(1), OTHER_DIR) if m else OTHER_DIR


def doc_dir(d: dict) -> str:
    """雛形の置き場所からの、文書のディレクトリ。成果物一覧（builtin: deliverables）は直下。"""
    if d.get("builtin") == "deliverables":
        return ""
    return f'{stage_dir(d)}/{d["id"]}_{short_name(d)}'


def active(catalog: dict) -> list[dict]:
    return [d for d in catalog.get("documents") or [] if d.get("status") != "廃止"]


# ---------------------------------------------------------------- 原本の形（schemas.md の YAML の例）
# 見出しにファイル名が無い例の行き先（見出しの一部 → 名前）
HEADINGS = (("機能仕様とバックエンドの処理", "function-specs"), ("状態の遷移", "business-requirements"),
            ("業務フローの `flow`", "business-requirements"), ("業務の区分", "business-requirements"),
            ("移行の設計", "migration-design"))
PATTERNS = (("entities/", "entities"), ("screens/*", "screen-detail"), ("rules/*", "rules"), ("specs/unit", "units"))
SKIP_HEADINGS = ("meta（", "問合せの候補", "目録の文書の項目")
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
ID_VALUE = re.compile(r"^(?:[A-Z]{1,6}(?:-[A-Z0-9]{1,8})+(?:[.#][^\s、。]*)?|[A-F](?:\.\d+)+|\d+(?:\.\d+)*)$")
TYPE_VALUE = re.compile(r"^(?:string|decimal)\(\d+(?:,\d+)?\)$|^(?:string|integer|bigint|date|timestamp|boolean|text|int)$")
FIXED_KEYS = {"kind", "status", "means", "op", "io", "currency", "technique", "stage", "placeholder", "suru", "sc", "checked_by"}   # 決まった値の項目は例の値を残す
LIST_KEYS = {"type", "area", "category", "level", "impact", "likelihood", "handling"}   # docs/lists.yaml にある値なら残す項目
KEEP_NUMBERS = {"order", "level", "no", "seq", "priority", "years", "days_per_month", "phase", "step", "step_minutes"}
JA = {"abbr": "略称", "who": "誰", "column": "列の名前", "table": "テーブル名", "code": "コード", "message": "文言", "action": "処理",
      "what": "することの内容", "detail": "詳細", "when": "きっかけ", "then": "結果", "from": "元", "to": "行き先", "path": "パス",
      "check": "確認すること", "field": "項目", "function": "関数の名前", "input": "入力", "expected": "期待する結果",
      "answer": "回答", "by": "誰が", "result": "結果", "over": "超えたとき", "default": "既定の値", "entity": "エンティティ",
      "maps_to": "対応する項目", "location": "場所", "place": "場所", "tool": "道具", "environment": "環境", "criteria": "基準",
      "business": "業務の名前", "users": "使う人", "relations": "他の機能との関わり", "data": "扱うデータ", "flow": "処理の流れ"}

JA.update(dict(x.split("=", 1) for x in """
address=住所 addressed=対応したこと applies=当てはめる先 approach=進め方 approver=承認者 approve=承認する人 aspect=観点 attr=属性
at=日時 author=作成者 card=カードの見出し change_note=変更の内容 cleansing=データの整備 columns=列 conditions=条件 condition=条件 convert=変換の方法
data_policy=データの扱いの方針 deadline=期限 delay_days=遅れの日数 density=密度 done=完了の条件 downtime=停止の時間 entry=開始の条件 error=エラー
exit=終了の条件 fix_by=直す期限 floor=下限 folder=フォルダ format=形式 gate_rule=ゲートの条件 goal=目標 hours=時間 iac_version=インフラのコードの版
idempotency=二重登録の防止 infra_run=反映の記録 inquiries=問合せ internal_notes=社内向けの注記 interval=間隔 judge=判定の方法 levels=段 load=取り込みの方法
made_in=作る場所 materials=資料 meaning=意味 metric=指標 new=新しい値 no_impact=影響が無い理由 old_field=現行の項目 old_name=現行の名前
old_table=現行のテーブル old=現行の値 on_error=失敗したときの処理 ops=操作 pairs_with=対になる段 paper=紙の扱い parallel_run=並行稼働 partner=相手先
period=期間 person=担当者 phase_kinds=フェーズの種類 precondition=前提条件 privacy=個人の情報の扱い rate=単価 reasons=理由 record=記録 report=報告
requesting=依頼する側 responsibility=責任 reviewer=レビュー者 risk=リスク rule=決まり run=実行の方法 scenarios=シナリオ scope=範囲 setup=準備
standard=基準 state=状態 system=システム time=時間 tools=道具 topic=議題 transaction=トランザクションの範囲 transform=変換の内容 unmapped=対応しない項目
used_by=次に読む担当 vars=変数 version=版 versioning=版の管理 viewpoint=観点 when_over=超えたときの扱い within=期限 yes=当てはまる例 no=当てはまらない例
asked=聞いた相手 behavior=振る舞い called_by=呼ばれる元 calls=呼ぶ先 confidence=確かさ content=内容 encoding=文字コード layout=レイアウト
lines=行の範囲 reason_type=理由の区分 retention=保持の期間 statement=ルール
""".split()))

# 画面の型と共通部品の原本（ui-parts.yaml）と画面の詳細だけの呼び名（同じ英字の項目が別の原本では別の意味のため、ファイルごと）
UI_JA = dict(x.split("=", 1) for x in """
placeholder=差し込みの書き方 back=戻るの言い方 suru=語尾の決め common_codes=共通のエラーのコード areas=区画 slots=差し込む区画
use=使う場面 handles=扱うエラー match=項目の型 words=当たる言葉 parts=部品 header=見出しの区画 lines=明細の区画 sortable=並べ替えできる列
pattern=画面の型 ref=共通メッセージ rule=決め事 a11y=使いやすさの決まり rules=決め事 target=目標 basis=根拠 $description=使う所 checked_by=確認の方法 wraps=部品の元の道具 replaced_by=置き換え先
""".split())


def label(key: str, file: str = "") -> str:
    ui = UI_JA.get(key) if file == "ui-parts.yaml" or re.match(r"SC-\d", file) else None
    v = ui or R.FILE_LABELS.get(file, {}).get(key) or R.LABELS.get(key) or JA.get(key)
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
            if isinstance(k, bool):   # 例の「yes:」「no:」は YAML では真偽の鍵になる
                k = "yes" if k else "no"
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
        return value if key in KEEP_NUMBERS else 0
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


PREFIXED = re.compile(r"^([A-Z]{1,6}(?:-[A-Z]{1,4})?)-\d+$")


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
                 ("nonfunctional-requirements", "items", "category", ("移行性",)))


def rows_per_kind(stem: str, data: dict) -> dict:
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


def write_sources(root: pathlib.Path, catalog: dict, dest: pathlib.Path) -> dict[str, str]:
    """空の原本を dest の下に書く。返すのは {相対パス: 本文}。"""
    shp, fixed = shapes(root), fixed_values(root)
    out: dict[str, str] = {}
    made, ids = {}, {}
    for rel, key in source_paths(catalog).items():
        s = shp.get(key)
        if s:
            made[rel] = (blank(s["data"], "", s["comments"], fixed, pathlib.PurePosixPath(rel).name), s["comments"])
            defined_ids(made[rel][0], ids)
    for rel, (data, comments) in made.items():
        data = point_refs(data, ids)
        if rel.endswith("/functions.yaml"):   # process は業務要件では業務フロー、機能一覧では処理の手順
            data = json.loads(json.dumps(data, ensure_ascii=False).replace("ここに業務フローを書く", "ここに処理の手順を書く"))
        if rel.endswith(("/legacy-spec.yaml", "/traceability.yaml")):   # function は設計では関数、現行の引き継ぎの原本では機能
            data = json.loads(json.dumps(data, ensure_ascii=False).replace("ここに関数の名前を書く", "ここに機能を書く"))
        if rel.startswith("docs/01"):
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


MISSING_LABELS = {"functions_excluded": "要らないとした共通の機能", "common": "共通の画面との対応", "entity": "エンティティ",
                  "rule": "決まり", "system": "システム",
                  "inquiries": "問合せ", "usd_jpy": "為替（1 米ドル）", "as_of": "基準の日"}
SLIDE_FIGURES = ("org", "arch", "flow", "states", "screen_flow", "master_schedule", "cloud_overview")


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
    import design_books as DB
    import diagrams
    import render_slides as S
    keep = (R.place, DB.Model.item_file, diagrams.render_figure, R.svg_diagram, dict(S.RENDERERS), dict(R.LABELS))

    def item_file(self, kind, rid):
        p = keep[1](self, kind, rid)
        d = self.set_doc.get(kind)
        folder = str(((d or {}).get("each") or {}).get("folder") or "")
        return p.replace(f"/{folder}/", "/") if p and folder else p

    R.place = doc_dir
    for k, v in {**JA, **MISSING_LABELS}.items():   # 原本の形にあって render に見出しが無い項目
        R.LABELS.setdefault(k, v)
    DB.Model.item_file = item_file
    diagrams.render_figure = _figure_html
    R.svg_diagram = lambda doc, title: _figure_html("architecture", {})
    for t in SLIDE_FIGURES:
        if t in S.RENDERERS:
            S.RENDERERS[t] = _figure_slide
    try:
        yield
    finally:
        R.place, DB.Model.item_file, diagrams.render_figure, R.svg_diagram = keep[:4]
        S.RENDERERS.clear()
        S.RENDERERS.update(keep[4])
        R.LABELS.clear()
        R.LABELS.update(keep[5])


def project_dir(root: pathlib.Path, catalog: dict, tmp: pathlib.Path, sources: dict[str, str]) -> None:
    """空の原本だけを持つ一時の案件。meta は外し、目録の想定（expects）で章に入れる。"""
    (tmp / "project.yaml").write_text(f"project: {{name: （案件の名前）, customer: （発注元）, business: {BIZ}}}\n", encoding="utf-8")
    (tmp / "docs").mkdir(parents=True, exist_ok=True)
    for f in ("documents.yaml", "lists.yaml"):
        shutil.copy(root / "docs" / f, tmp / "docs" / f)
    skip = {"docs/00-project/environments.yaml", "docs/00-project/revisions.yaml"}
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
    name = f'{d["id"]}_{short_name(d)}.html'
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text(R.page(f'{d["id"]} {d["name"]}', "".join(body), at=f"{doc_dir(d)}/{name}".lstrip("/")), encoding="utf-8")
    return name


def review_blank(d: dict, folder: pathlib.Path, lists: dict) -> None:
    """レビュー指摘表（成果物ごとに作る台帳）は、対象を空にした 1 冊を置く。"""
    import review_sheet
    folder.mkdir(parents=True, exist_ok=True)
    target = {"id": "DOC-○○", "name": "（対象の成果物の名前）", "file_name": "対象"}
    review_sheet.build(folder / f'{d["id"]}_{short_name(d)}.xlsx', target, [], lists, TODAY)


def build(root: pathlib.Path, out: pathlib.Path) -> dict:
    """雛形の一式を out に作る。返すのは {"documents": [(目録の文書, [ファイル], 原本から作れたか)], "errors": [...]}。"""
    catalog = R.render_forms.load_catalog(root)[0]
    with tempfile.TemporaryDirectory() as t:
        tmp = pathlib.Path(t)
        sources = write_sources(root, catalog, out / SOURCES)
        project_dir(root, catalog, tmp, sources)
        with patched():
            res = R.render(tmp, out, today=TODAY, office_fit="off")
    (out / R.TRACE).unlink(missing_ok=True)
    made = dict(res["documents"])
    lists = R.DL.load_lists(root)[0]
    rows = []
    for d in active(catalog):
        rel = doc_dir(d)
        folder = out / rel if rel else out
        ok = True
        if d.get("builtin") == "review":
            shutil.rmtree(folder, ignore_errors=True)   # 成果物ごとの雛形（_review/）は置かない
            review_blank(d, folder, lists)
        elif d.get("builtin") == "deliverables":
            files = list(made.get(d["id"]) or [])
        elif not made.get(d["id"]):
            outline(d, folder)
            ok = False
        if rel:
            files = sorted(p.relative_to(out).as_posix() for p in folder.rglob("*") if p.is_file()) if folder.is_dir() else []
        rows.append((d, files, ok))
    return {"documents": rows, "errors": res["errors"]}


# ---------------------------------------------------------------- 一覧の頁
FORMATS = {".html": "HTML", ".pptx": "PowerPoint", ".xlsx": "Excel", ".docx": "Word"}
INTRO = ("文書ごとの空の見本である。値の所は「ここに○○を書く」、表は見出しと 1 行の書き方の例、図は「ここに図」の枠にしてある。"
         "tools/blank_templates.py が目録・原本の形・render の仕組みから作る（手で直さない）。")


def generic(root: pathlib.Path) -> bool:
    """汎用版のリポジトリの payload/ で回しているか（案件のリポジトリには bin/ が無い）。"""
    return root.name == "payload" and (root.parent / "bin/sync_projects.py").exists()


def places(root: pathlib.Path) -> dict[str, pathlib.Path]:
    """出力先。blank は雛形、sources は空の原本。"""
    if generic(root):
        return {"blank": root.parent / "docs" / PAGES, "sources": root / DEST / SOURCES}
    return {"blank": root / LOCAL, "sources": root / LOCAL / SOURCES}


def listing(result: dict, link) -> str:
    """一覧の表（Markdown）。link(DEST からの相対パス) → リンク先。見本のリンク（形式の名前）は、横に送らずに見える位置に置く。"""
    out = ["| 文書 ID | 名前 | 工程 | 見本（形式） | 使う場面 |", "|---|---|---|---|---|"]
    for d, files, ok in result["documents"]:
        shown = []
        for suf, name in FORMATS.items():
            hit = [f for f in files if f.endswith(suf)]
            if hit:
                shown.append(f'[{name}{f"（{len(hit)} 件）" if len(hit) > 1 else ""}]({link(hit[0])})')
        use = str(d.get("summary") or "").replace("|", "／").replace("\n", " ")
        note = ("（1 件 1 ファイル）" if d.get("each") else "") + ("" if ok else "（章立てだけ。原本の形が未定義）")
        stage = "補足資料" if d.get("supplement") else stage_dir(d).split("-", 1)[1]
        out.append(f'| {d["id"]} | {d["name"]} | {stage} | {"・".join(shown) or "—"} | {use}{note} |')
    return "\n".join(out)


def pages(root: pathlib.Path, result: dict) -> dict[pathlib.Path, str]:
    """一覧の頁。汎用版: docs/templates.md（build_docs が HTML にする）と payload/templates/blank/README.md。案件: tmp/blank/README.md と .gitignore。"""
    from urllib.parse import quote
    head = f"# 雛形集\n\n{INTRO}\n\n"
    if not generic(root):
        return {root / LOCAL / "README.md":
                head + f"- 原本の YAML の空の形: [{SOURCES}/]({quote(SOURCES)}/)（項目の説明は注記）\n\n"
                + listing(result, lambda f: quote(f)) + "\n",
                # .gitignore を足す前に作った案件でも、出力が Git に入らないようにする
                root / LOCAL / ".gitignore": "*\n"}
    source = "https://github.com/SAS-Sasao/growthnow-harness/tree/main/payload/" + DEST + "/" + quote(SOURCES)
    return {
        root.parent / "docs/templates.md":
            head + f"リンクを押すと、HTML は開き、PowerPoint・Excel・Word は手元に落ちる。原本の YAML の空の形は [{SOURCES}/]({source}) に"
            "ある（項目の説明は注記）。案件のリポジトリでは `uv run python tools/blank_templates.py` を回すと、"
            f"同じ雛形が `{LOCAL}/` にできる。\n\n" + listing(result, lambda f: f"./{PAGES}/{quote(f)}") + "\n",
        root / DEST / "README.md":
            f"# 雛形集（空の原本）\n\n`{SOURCES}/` は、原本の YAML の空の形である（案件のリポジトリと同じパス。項目の説明は注記。手で直さない）。\n\n"
            "文書ごとの空の見本（HTML・PowerPoint・Excel・Word）は、ここには置かない。\n"
            f"雛形の見本は [Pages の雛形集の頁]({SITE})、手元で作るなら `uv run python tools/blank_templates.py`（出力は `{LOCAL}/`）。\n",
    }


# ---------------------------------------------------------------- 照合と書き込み
def text_of(p: pathlib.Path) -> str:
    """比べるための文字列（Office のファイルは作るたびにバイトが変わるため、中の文字で比べる）。"""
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


def same(a: pathlib.Path, b: pathlib.Path) -> bool:
    if filecmp.cmp(a, b, shallow=False):
        return True
    return a.suffix in (".html", ".xlsx", ".pptx", ".docx") and text_of(a) == text_of(b)


def files_under(base: pathlib.Path) -> dict[str, pathlib.Path]:
    return {p.relative_to(base).as_posix(): p for p in sorted(base.rglob("*"))
            if p.is_file() and not p.name.startswith("~$") and p.name != ".DS_Store"} if base.is_dir() else {}


def sync_dir(fresh: pathlib.Path, dest: pathlib.Path, root: pathlib.Path, write: bool) -> list[str]:
    """fresh と dest を突き合わせる。write なら dest を fresh にそろえる（文字の中身が同じファイルは書き換えない）。"""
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
        diffs.append(f"{'中身が違う' if n in have else '無い'}: {shown}")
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
        to = places(root)
        if generic(root):   # 空の原本は payload に、雛形は Pages に分ける
            src = pathlib.Path(t) / "sources"
            shutil.move(fresh / SOURCES, src)
            diffs = sync_dir(src, to["sources"], root, write) + sync_dir(fresh, to["blank"], root, write)
        else:
            for p, text in pages(root, result).items():
                (fresh / p.name).write_text(text, encoding="utf-8")
            return sync_dir(fresh, to["blank"], root, write), result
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
    if a.check:
        if diffs:
            print(f"blank_templates --check: {where}/ が合わない（{len(diffs)} 件）。`uv run python tools/blank_templates.py` で作り直す")
            for x in diffs:
                print(f"  - {x}")
            return 1
        print(f"blank_templates --check: {n} 文書の雛形が合っている")
        return 0
    print(f"blank_templates: {n} 文書の雛形を {where}/ に作った（書き換え {len(diffs)} 件）")
    if outline_only:
        print("  章立てだけ（原本の形が未定義）: " + "・".join(outline_only))
    for e in result["errors"]:
        print(f"  空の値のため検査に残ったもの: {e}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
