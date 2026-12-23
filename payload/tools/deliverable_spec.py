"""deliverable_spec — 成果物定義書（DOC-X04。PowerPoint）の中身を目録から組み立てる（スライドは tools/render_slides.py の
deliverable_overview・deliverable_parts の枚）。

- 対象は成果物一覧（DOC-X01）で「作成する」成果物だけ（テーラリングで作成しない・ほかで代える、目録で廃止、社内向け、補足資料は載せない）。
  成果物一覧との食い違いは spec_check の N3 が生成物どうしを比べて止める
- 「何を書くか」は目録の章の lead、「どのように書くか」は章の図（figures の kind・purpose・detail。図が無ければ no_figure）、
  表の列（目録の key_cols・form、生成器の表の見出し、雛形集の空の原本の形）、粒度（key_notes・levels・rows_with・grain）から作る。
  手で書き写さない
- 目録の任意のキー（このほかに書き方は足さない）:
    documents[].approver  成果物を承認する人（文）。無ければ、顧客提示の文書はフェーズ完了台帳の承認する会議体、それも無ければ「未定」
    documents[].grain     記載の粒度（文）。無ければ 1 件 1 ファイル（each）なら自動、ほかは「未定」
    documents[].parts[].grain  章の記載の粒度（文）
"""
from __future__ import annotations

import pathlib
import re

import yaml

import line_breaks as LB
import pj_manage as PM
import plan_docs as PD
import tailor

HERE = pathlib.Path(__file__).resolve().parent.parent
BLANK = HERE / "templates/blank/原本"   # 雛形集の空の原本（列の見出しの形。tools/blank_templates.py が作る）
DOC_ID = "DOC-X04"
OVERVIEW_TABLE = "成果物定義の一覧表"   # 全体の一覧表の図形の名前（spec_check の N3 が ID を読む）
UNDECIDED = "未定"
STAGE_ORDER = "XPRDTBI"   # 成果物一覧の並び（tools/render.py の STAGE_ORDER と同じ。test で確かめる）
FORMAT_JA = {"html": "HTML", "pptx": "PowerPoint", "xlsx": "Excel", "docx": "Word"}
MAX_COLS = 8      # 列の見出しを並べる数。超える分は「ほか N 列」
KIND_OF_STAGE = {"要件定義": "要件定義", "設計": "基本設計", "テスト": "基本設計"}   # tools/wbs_catalog.py と同じ（目録の wbs_phase が勝つ）
# 目録の expects の原本のうち、render.py の TITLES に無いものの名前（人が読む面に原本のファイル名を出さない）
EXTRA_TITLES = {
    "legacy-assets.yaml": "現行資産一覧", "legacy-spec.yaml": "現行仕様書", "legacy-coverage.yaml": "現行の網羅の記録",
    "legacy-changes.yaml": "現行の変更の記録", "migration-results.yaml": "移行と現新比較の結果", "compare-policy.yaml": "現新比較の方針",
    "fit-gap.yaml": "Fit&Gap", "traceability.yaml": "追跡の記録", "continuity-policy.yaml": "現行踏襲の方針",
    "data-model.yaml": "データモデル（概念）", "test-plan.yaml": "全体テスト計画", "migration-plan.yaml": "移行計画",
    "infra-policy.yaml": "インフラ方針", "infra-design.yaml": "インフラ設計", "migration-design.yaml": "移行設計",
    "migration-mapping.yaml": "データ移行の対応", "migration-tools.yaml": "移行ツール", "integration-tests.yaml": "結合テストの原本",
    "incompatibilities.yaml": "非互換の一覧", "conversion.yaml": "変換仕様", "function-specs.yaml": "機能仕様",
}
SKIP_KEYS = ("meta", "diagram", "master_schedule")


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _dicts(v) -> list[dict]:
    return [x for x in v if isinstance(x, dict)] if isinstance(v, list) else []


def documents(catalog: dict) -> list[dict]:
    """目録の文書（辞書だけ）。"""
    return _dicts(catalog.get("documents"))


def listed(d: dict) -> bool:
    """成果物一覧に載る文書か（社内向けと補足資料は載せない。tools/render.py の deliverable_rows と同じ）。"""
    return not (_s(d.get("audience")) == "社内" or d.get("supplement"))


def targets(catalog: dict) -> list[dict]:
    """定義を書く成果物: 成果物一覧に載り、作成の要否が「作成する」で、状態が廃止でない文書。成果物一覧の並び。"""
    out = [d for d in documents(catalog) if _s(d.get("id")) and listed(d) and _s(d.get("status")) != "廃止" and not tailor.excluded(d)]

    def order(d: dict):
        did = _s(d.get("id"))
        k = STAGE_ORDER.find(did[4:5])
        return (k if k >= 0 else 99, did)
    return sorted(out, key=order)


def counts(root: pathlib.Path, catalog: dict) -> dict:
    """表紙に続く枚に一行で出す数: 対象外（作成しない・ほかで代える）と、作成の要否を人が確定していない（初期値のまま）対象。"""
    mine = tailor.rows(tailor.load(root), "items", "doc")
    excluded = [d for d in documents(catalog) if listed(d) and _s(d.get("status")) != "廃止" and tailor.excluded(d)]
    unconfirmed = [d for d in targets(catalog) if _s(d.get("id")) != DOC_ID and not d.get("builtin")
                   and tailor.decided(mine.get(_s(d.get("split_of")) or _s(d.get("id")))) is None]
    return {"targets": len(targets(catalog)), "excluded": len(excluded), "unconfirmed": len(unconfirmed)}


def stage_name(d: dict, catalog: dict) -> str:
    stages = (catalog.get("legend") or {}).get("stages") or {}
    return _s(stages.get(_s(d.get("id"))[4:5], d.get("stage"))).split("（")[0]


def formats(d: dict) -> str:
    return "・".join(FORMAT_JA.get(_s(f), _s(f)) for f in d.get("formats") or []) or UNDECIDED


def part_names(d: dict) -> list[str]:
    return [_s(p.get("name")) for p in _dicts(d.get("parts")) if _s(p.get("name"))]


def main_contents(d: dict) -> str:
    """主な中身: 章の名前を並べる。章の無い文書は記載概要。"""
    names = part_names(d)
    return "・".join(names) if names else (_s(d.get("summary")) or UNDECIDED)


def readers(d: dict) -> str:
    who = list(dict.fromkeys(_s(r.get("who")) for r in _dicts(d.get("readers")) if _s(r.get("who"))))
    return "\n".join(who) or UNDECIDED


def first_sentence(text) -> str:
    t = _s(text)
    i = t.find("。")
    return t[:i + 1] if i >= 0 else t


INTERNAL = re.compile(r"tools/|templates/|\.ya?ml|index\.html|オーナー")   # 作り手の控え（道具・対応表の場所、作り手への指示）


def clean(text: str) -> str:
    """文書を読む人に意味の無い控えを除く: 道具・対応表の場所や作り手への指示を含む括弧と、残った道具の場所。"""
    out: list[str] = []
    stack: list[list[str]] = []
    for ch in _s(text):
        if ch == "（":
            stack.append([ch])
        elif stack:
            stack[-1].append(ch)
            if ch == "）":
                inner = "".join(stack.pop())
                if not INTERNAL.search(inner):
                    (stack[-1] if stack else out).append(inner)
        else:
            out.append(ch)
    t = "".join(out) + "".join("".join(x) for x in stack)
    return re.sub(r"(?:tools|templates)/[\w./-]*", "", t).strip()


def template_name(d: dict) -> str:
    """様式の一言: 目録の template の最初の文（作り手の控えは除く）。"""
    t = clean(d.get("template"))
    return LB.sentence_parts(t, "。")[0].strip().rstrip("。") if t else UNDECIDED


# ---------------------------------------------------------------- 承認する人
# 工程 → フェーズの名前に含む言葉（先の語が当たらなければ次の語。大日程のフェーズの名前は案件ごとに違う）
PHASE_WORDS = {"要件定義": ("要件",), "基本設計": ("基本設計", "設計"), "詳細設計": ("詳細設計", "設計"), "移行": ("移行",),
               "PJ管理": ("PJ 管理", "PJ管理", "プロジェクト管理")}


def phase_approvers(phases_doc: dict) -> dict[str, str]:
    """工程 → その工程のフェーズを承認する会議体（フェーズ完了台帳の approver）。名前が当たるフェーズの最初の行。"""
    rows = _dicts((phases_doc or {}).get("phases"))
    out = {}
    for kind, words in PHASE_WORDS.items():
        row = next((r for w in words for r in rows if w in _s(r.get("name"))), None)
        if row is not None and _s(row.get("approver")):
            out[kind] = _s(row.get("approver"))
    return out


def approver(d: dict, approvers: dict[str, str]) -> str:
    """目録の approver → 顧客提示の文書の、工程のフェーズを承認する会議体 → 未定。工程をまたぐ文書は未定。"""
    if _s(d.get("approver")):
        return _s(d.get("approver"))
    if tailor.info(d).get("show", "顧客提示") != "顧客提示" or _s(d.get("phase")) == "横断" or _s(d.get("stage")) == "共通":
        return UNDECIDED
    kind = _s(d.get("wbs_phase")) or KIND_OF_STAGE.get(_s(d.get("stage")), "")
    return approvers.get(kind) or UNDECIDED


# ---------------------------------------------------------------- 一覧の表
OVERVIEW_COLS = ["ID", "名前", "工程", "形式", "目的", "読み手", "主な中身", "承認する人"]
OVERVIEW_WIDTHS = [0.95, 1.45, 0.8, 1.1, 3.5, 1.8, 2.5, 0.85]


def overview_rows(catalog: dict, approvers: dict[str, str]) -> list[list[str]]:
    return [[_s(d.get("id")), _s(d.get("name")), stage_name(d, catalog), formats(d), first_sentence(d.get("purpose")) or UNDECIDED,
             readers(d), main_contents(d), approver(d, approvers)] for d in targets(catalog)]


# ---------------------------------------------------------------- 1 成果物の定義の表
PART_COLS = ["章", "何を書くか", "どのように書くか", "元にする原本"]
PART_WIDTHS = [1.3, 3.9, 5.8, 1.4]


class Source:
    """原本の形（雛形集の空の原本）と、原本の人が読む名前・項目の見出し。"""

    def __init__(self):
        import blank_templates
        import render as R
        self.R = R
        self.titles = {**R.TITLES, **EXTRA_TITLES}
        self.labels = {**blank_templates.JA, **blank_templates.MISSING_LABELS, **R.LABELS}
        self._cache: dict = {}

    def title(self, rel: str) -> str:
        return self.titles.get(pathlib.PurePosixPath(rel).name, "原本")

    def blank(self, rel: str) -> dict:
        if rel not in self._cache:
            p = BLANK / rel
            try:
                v = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
            except (OSError, yaml.YAMLError):
                v = None
            self._cache[rel] = v if isinstance(v, dict) else {}
        return self._cache[rel]

    def label(self, key: str, rel: str = "") -> str:
        """項目の見出し（日本語）。見出しが決まっていない項目は空（人が読む面に原本のキーを出さない）。"""
        over = self.R.FILE_LABELS.get(pathlib.PurePosixPath(rel).name, {})
        v = _s(over.get(key) or self.labels.get(key))
        return "" if not v or v == key and re.fullmatch(r"[a-z0-9_]+", key) else v


def _cols(names: list[str]) -> str:
    names = list(dict.fromkeys(n for n in names if n))
    more = len(names) - MAX_COLS
    return "・".join(names[:MAX_COLS]) + (f" ほか {more} 列" if more > 0 else "")


def table_lines(src: Source, rel: str, part: dict) -> list[str]:
    """原本の 1 ファイルを章に載せるときの表の形（render.py の body_html と同じ絞り込み）。"""
    name = pathlib.PurePosixPath(rel).name
    kind = PD.kind_of(rel)
    if kind and part.get("sections"):
        titles = [PD.TITLES[kind].get(_s(k), "") for k in part["sections"]]
        return [f"節: {'・'.join(t for t in titles if t)}（文と表）"]
    if name == "estimate.yaml":
        return ["表: 金額のサマリと見積の前提"]
    keys = set(part.get("keys") or [])
    skip = set(part.get("skip_keys") or []) | set(SKIP_KEYS)
    keep = part.get("key_cols") or {}
    data = src.blank(rel)
    want = list(keys) if keys else [k for k in data if k not in skip]
    for k in keep:
        if k not in want:
            want.append(k)
    out = []
    for key in [k for k in (data or {}) if k in want] + [k for k in want if k not in (data or {})]:
        if key in skip:
            continue
        if key == "management":
            group = part.get("sections") if isinstance(part.get("sections"), str) else None
            out.append(f"節: {'・'.join(PM.TITLES[k] for k in PM.GROUPS.get(group, []))}（方針の文と表）")
            continue
        if key == "project_goals":
            out.append("節: PJ の目標と達成基準（文と表）")
            continue
        val = data.get(key)
        head = "" if key == "items" else src.label(key, rel)
        cols = [src.label(c, rel) for c in (keep.get(key) or [])]
        if not cols and _dicts(val):
            cols = [src.label(c, rel) for r in _dicts(val)[:3] for c in r]
        if cols:
            out.append(f"表{f'「{head}」' if head else ''}の列: {_cols(cols)}")
        elif head:
            kind_ = "表" if isinstance(val, list) else "項目（文と表）" if isinstance(val, dict) else "文"
            out.append(f"{kind_}: {head}")
    return out


def view_lines(part: dict) -> list[str]:
    """生成器が組む表（設計の一覧・現行の台帳・データモデル）の列の見出し。空の原本で生成器に聞く。"""
    if part.get("view"):
        import design_books as DB
        cols, _, _ = DB.view_rows(DB.Model(), _s(part["view"]))
    elif part.get("dm_view"):
        import data_model as DMX
        cols, _, _ = DMX.view_rows(DMX.model({}), _s(part["dm_view"]))
    else:
        return []
    return [f"表の列: {_cols([c[0] for c in cols])}"] if cols else []


def form_lines(d: dict, part: dict) -> list[str]:
    """様式に流し込む文書の、章に当たる様式のシート・表と列。"""
    form = d.get("form") if isinstance(d.get("form"), dict) else {}
    out = [f"表: 様式のシート「{_s(sh.get('rename') or sh.get('sheet'))}」の列: {_cols([_s(c) for c in sh.get('columns') or {}])}"
           for sh in _dicts(form.get("sheets")) if _s(sh.get("part")) == _s(part.get("part"))]
    if not out and form:
        out.append("様式の該当の節・表に原本の項目を入れる")
    return out


def figure_lines(part: dict) -> list[str]:
    import diagrams
    out = []
    for f in _dicts(part.get("figures")):
        kind = diagrams.KINDS.get(_s(f.get("kind")))
        head = f"図「{kind[0]}」" if kind else "図"
        out.append(f"{head}: {_s(f.get('purpose')) or UNDECIDED}")
    return out


def grain_lines(src: Source, d: dict, part: dict, rels: list[str]) -> list[str]:
    out = []
    if _s(part.get("grain")):
        out.append(f"粒度: {_s(part['grain'])}")
    out += [f"粒度: {_s(v)}" for v in (part.get("key_notes") or {}).values() if _s(v)]
    out += [f"粒度: {src.label(k) or '行'}は上から {int(n)} 段目まで" for k, n in (part.get("levels") or {}).items()]
    out += [f"粒度: {src.label(k) or '行'}は{src.label(v) or '目印'}のある行だけ" for k, v in (part.get("rows_with") or {}).items()]
    return out


def how(src: Source, d: dict, part: dict) -> str:
    rels = [_s(e) for e in part.get("expects") or []]
    lines = figure_lines(part)
    if not lines and _s(part.get("no_figure")):
        lines.append(f"図は使わない（{_s(part['no_figure'])}）")
    tables = view_lines(part) or form_lines(d, part)
    if not tables:
        for rel in rels:
            tables += table_lines(src, rel, part)
    lines += list(dict.fromkeys(tables)) + grain_lines(src, d, part, rels)
    return "\n".join(dict.fromkeys(clean(x) for x in lines)) or UNDECIDED


def origins(src: Source, rels: list[str]) -> str:
    return "・".join(dict.fromkeys(src.title(r) for r in rels))


def part_rows(src: Source, catalog: dict, d: dict) -> list[list[str]]:
    """[章, 何を書くか, どのように書くか, 元にする原本] の行。章の無い文書は全体で 1 行。"""
    parts = _dicts(d.get("parts"))
    if not parts:
        rels = list_sources(catalog, d)
        what = clean(_s(d.get("summary"))) or UNDECIDED
        if d.get("each"):
            way = "1 件 1 ファイルの Excel。一覧の 1 行ごとに、記載概要の項目を分けて書く"
        elif d.get("builtin"):
            way = "目録と案件の記録から組み立てた表"
        else:
            way = f"{formats(d)}。様式に従って書く"
        ea = d.get("each") if isinstance(d.get("each"), dict) else {}
        listing = next((_s(x.get("name")) for x in documents(catalog) if _s(x.get("id")) == _s(ea.get("list"))), "")
        return [["全体", what, way, origins(src, rels) or listing or ("目録と案件の記録" if d.get("builtin") else UNDECIDED)]]
    rows = []
    for p in parts:
        rels = [_s(e) for e in p.get("expects") or []] or (list_sources(catalog, d) if p.get("view") else [])
        what = _s(p.get("lead")) or (_s(d.get("summary")) if len(parts) == 1 else "")   # 章が 1 つの文書は記載概要がそのまま章の中身
        way = how(src, d, p)
        for f in documents(catalog):   # 「名前 ID」と書いた所は、ID を名前に言い換えると名前が 2 回になるので ID を除く
            way = way.replace(f"{_s(f.get('name'))} {_s(f.get('id'))}", _s(f.get("name")))
        rows.append([f"{_s(p.get('part'))} {_s(p.get('name'))}".strip(), clean(what) or UNDECIDED,
                     way, origins(src, rels) or ("設計の各一覧" if p.get("view") else UNDECIDED)])
    return rows


def list_sources(catalog: dict, d: dict) -> list[str]:
    """1 件 1 ファイルの文書（each）の元は、行を持つ一覧の文書の原本。章が生成器の表だけの文書も同じ。"""
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    ref = _s(ea.get("list"))
    other = next((x for x in documents(catalog) if _s(x.get("id")) == ref), None)
    return [_s(e) for p in _dicts((other or {}).get("parts")) for e in p.get("expects") or []] if other is not None and other is not d else []


def grain(d: dict, catalog: dict) -> str:
    if _s(d.get("grain")):
        return _s(d["grain"])
    ea = d.get("each") if isinstance(d.get("each"), dict) else {}
    if ea:
        other = next((x for x in documents(catalog) if _s(x.get("id")) == _s(ea.get("list"))), None)
        name = _s((other or {}).get("name"))
        return f"{name}の 1 行ごとに 1 ファイル" if name else "1 件 1 ファイル"
    return UNDECIDED


def header_text(d: dict, catalog: dict) -> str:
    """定義の表の上の文: 形式・様式・記載の粒度・次に渡す先。"""
    names = {_s(x.get("id")): _s(x.get("name")) for x in documents(catalog)}
    wanted = {_s(x.get("id")) for x in targets(catalog)}
    to = []
    for f in d.get("feeds") or []:
        ref, what = (f.get("to"), f.get("what")) if isinstance(f, dict) else (f, "")
        ref = _s(ref)
        note = "" if ref in wanted else "・作成しない"
        to.append(f"{ref} {names.get(ref, '')}{note}" + (f"（{_s(what)}）" if _s(what) else ""))
    lines = [f"形式: {formats(d)}　記載の粒度: {grain(d, catalog)}",
             f"様式: {template_name(d)}",
             f"次に渡す先: {'、'.join(to) if to else 'なし'}"]
    return "\n".join(lines)
