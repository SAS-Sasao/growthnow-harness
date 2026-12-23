"""deliverable_spec — 成果物定義書（DOC-X04。PowerPoint）の中身を組み立てる（スライドは tools/render_slides.py の
deliverable_overview・deliverable_parts の枚）。

- 対象は成果物一覧（DOC-X01）で「作成する」顧客提示の成果物だけ（作成しない・ほかで代える、内部管理、廃止、社内向け、補足資料は
  載せない。件数も出さない）。成果物一覧との食い違いは spec_check の N3 が生成物どうしを比べて止める
- 章に何を書くか（記載項目）と、どこまでをどの単位で書くか（範囲と粒度）は、記載の定義の原本で決める。
  汎用版の既定は templates/standards/deliverable-definitions.yaml、案件で変える分は docs/00-project/deliverable-definitions.yaml
  （同じ成果物の同じ章を差し替え、無い章は足す）。章の名前と並びは目録の parts。定義の無い章は spec_check の N4 が知らせる
- 発注元と合意する文書なので、道具や原本の名前・社内の事情は出さない
- 目録の任意のキー documents[].approver（成果物を承認する人）。無ければ、顧客提示の文書はフェーズ完了台帳の承認する会議体。
  分からなければ出さない（どの成果物にも無ければ列ごと出さない）
"""
from __future__ import annotations

import pathlib
import re

import yaml

import tailor

HERE = pathlib.Path(__file__).resolve().parent.parent
DOC_ID = "DOC-X04"
DEFAULT_FILE = "templates/standards/deliverable-definitions.yaml"
PROJECT_FILE = "docs/00-project/deliverable-definitions.yaml"
OVERVIEW_TABLE = "成果物定義の一覧表"   # 全体の一覧表の図形の名前（spec_check の N3 が ID を読む）
NONE = "—"
STAGE_ORDER = "XPRDTBI"   # 成果物一覧の並び（tools/render.py の STAGE_ORDER と同じ。test で確かめる）
FORMAT_JA = {"html": "HTML", "pptx": "PowerPoint", "xlsx": "Excel", "docx": "Word"}
# 発注元と合意する文書に出してはいけない道具や原本の言葉（案件の定義は N4 が警告する。汎用版の定義はテストで見る）
INTERNAL_WORDS = re.compile(r"tools/|templates/|\.ya?ml|YAML|原本|spec_check")
KIND_OF_STAGE = {"要件定義": "要件定義", "設計": "基本設計", "テスト": "基本設計"}   # tools/wbs_catalog.py と同じ（目録の wbs_phase が勝つ）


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
    """定義を書く成果物: 成果物一覧に載り、作成の要否が「作成する」で、顧客提示で、廃止でない文書。成果物一覧の並び。"""
    out = [d for d in documents(catalog) if _s(d.get("id")) and listed(d) and _s(d.get("status")) != "廃止"
           and not tailor.excluded(d) and tailor.info(d).get("show", "顧客提示") != "内部管理"]

    def order(d: dict):
        did = _s(d.get("id"))
        k = STAGE_ORDER.find(did[4:5])
        return (k if k >= 0 else 99, did)
    return sorted(out, key=order)


def stage_name(d: dict, catalog: dict) -> str:
    stages = (catalog.get("legend") or {}).get("stages") or {}
    return _s(stages.get(_s(d.get("id"))[4:5], d.get("stage"))).split("（")[0]


def formats(d: dict) -> str:
    return "・".join(FORMAT_JA.get(_s(f), _s(f)) for f in d.get("formats") or []) or NONE


def readers(d: dict) -> str:
    who = list(dict.fromkeys(_s(r.get("who")) for r in _dicts(d.get("readers")) if _s(r.get("who"))))
    return "\n".join(f"・{x}" for x in who) if len(who) > 1 else (who[0] if who else NONE)


def first_sentence(text) -> str:
    t = _s(text)
    i = t.find("。")
    return t[:i + 1] if i >= 0 else t


# ---------------------------------------------------------------- 記載の定義
def read_file(root: pathlib.Path, rel: str) -> dict:
    """定義の原本を読む（無ければ空。読めない・辞書でないものは spec_check の N4 が知らせる）。"""
    p = pathlib.Path(root) / rel
    try:
        v = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, yaml.YAMLError):
        return {}
    return v if isinstance(v, dict) else {}


def part_key(row: dict) -> str:
    """章を突き合わせる鍵: 番号。番号の無い章は名前。"""
    return _s(row.get("part")) or f"name:{_s(row.get('name'))}"


def merge(*sources: dict) -> dict[str, dict]:
    """{成果物 ID: {"grain": 文, "parts": {鍵: 行}}}。後の原本が、同じ章の書いた項目（name・items・scope）と grain を差し替える。"""
    out: dict[str, dict] = {}
    for src in sources:
        for d in _dicts((src or {}).get("documents")):
            did = _s(d.get("id"))
            if not did:
                continue
            cur = out.setdefault(did, {"grain": "", "parts": {}})
            if _s(d.get("grain")):
                cur["grain"] = _s(d["grain"])
            for row in _dicts(d.get("parts")):
                key = part_key(row)
                cur["parts"][key] = {**cur["parts"].get(key, {}), **{k: v for k, v in row.items() if v not in (None, "", [])}}
    return out


def definitions(root: pathlib.Path) -> dict[str, dict]:
    """既定（案件の templates/ に無ければ道具のある側のもの。tools/tailor.py の初期値の表と同じ）に、案件の差分を重ねる。"""
    base = read_file(root, DEFAULT_FILE) or read_file(HERE, DEFAULT_FILE)
    return merge(base, read_file(root, PROJECT_FILE))


def items_text(row: dict) -> str:
    v = row.get("items")
    items = [_s(x) for x in v if _s(x)] if isinstance(v, list) else [_s(v)] if _s(v) else []
    return "\n".join(f"・{x}" for x in items)


def part_rows(defs: dict, d: dict) -> list[list[str]]:
    """[章, 記載項目, 範囲と粒度] の行。目録の章の順に並べ、定義にだけある章は後ろに足す。定義の無い章は目録の冒頭の文を使う。"""
    d = tailor.narrow(d)   # 作る節だけの成果物は、その章だけ
    mine = dict((defs.get(_s(d.get("id"))) or {}).get("parts") or {})
    narrowed = bool(tailor.only(d))
    rows = []
    for p in _dicts(d.get("parts")):
        row = mine.pop(_s(p.get("part")), {})
        name = f"{_s(p.get('part'))} {_s(row.get('name') if not narrowed else '') or _s(p.get('name'))}".strip()
        what = items_text(row) or first_sentence(p.get("lead")) or _s(d.get("summary")) or NONE
        rows.append([name, what, _s(row.get("scope")) or NONE])
    for key, row in mine.items():   # 章の番号の無い定義（1 件 1 ファイルの成果物の中身・案件で足した章）
        if key.startswith("name:"):
            rows.append([_s(row.get("name")), items_text(row) or NONE, _s(row.get("scope")) or NONE])
    return rows or [["全体", _s(d.get("summary")) or NONE, NONE]]


def header_text(defs: dict, d: dict) -> str:
    """定義の表の上の文: 目的・形式・作成の単位。"""
    grain = (defs.get(_s(d.get("id"))) or {}).get("grain")
    lines = [first_sentence(d.get("purpose"))] if _s(d.get("purpose")) else []
    lines.append(f"形式: {formats(d)}" + (f"　作成の単位: {grain}" if grain else ""))
    return "\n".join(lines)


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
    """目録の approver → 工程のフェーズを承認する会議体。分からなければ空。工程をまたぐ文書は空。"""
    if _s(d.get("approver")):
        return _s(d.get("approver"))
    if _s(d.get("phase")) == "横断" or _s(d.get("stage")) == "共通":
        return ""
    kind = _s(d.get("wbs_phase")) or KIND_OF_STAGE.get(_s(d.get("stage")), "")
    return approvers.get(kind) or ""


# ---------------------------------------------------------------- 一覧の表
def overview(catalog: dict, approvers: dict[str, str]) -> tuple[list[str], list[list[str]], list[float]]:
    """(見出し, 行, 列の幅の比)。承認する人は、1 件でも分かるときだけ列を出す。"""
    docs = targets(catalog)
    who = [approver(d, approvers) for d in docs]
    cols = ["ID", "名前", "工程", "形式", "目的", "読み手"]
    widths = [1.2, 1.6, 0.8, 1.3, 4.5, 2.5]
    rows = [[_s(d.get("id")), _s(d.get("name")), stage_name(d, catalog), formats(d), first_sentence(d.get("purpose")) or NONE,
             readers(d)] for d in docs]
    if any(who):
        cols.append("承認する人")
        widths.append(1.4)
        rows = [r + [w or NONE] for r, w in zip(rows, who)]
    return cols, rows, widths


PART_COLS = ["章", "記載項目", "範囲と粒度"]
PART_WIDTHS = [2.4, 5.6, 4.4]
