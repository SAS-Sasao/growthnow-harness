"""deliverable_spec — 成果物定義書（DOC-X04。PowerPoint）の中身を組み立てる（スライドは tools/render_slides.py の
deliverable_overview・deliverable_parts の枚）。

- 「作成する」に数えるのは、人が作成の要否を決めた成果物だけ（tailor.decided。成果物一覧と定義書そのものはいつも作る）。
  決めていない顧客提示の成果物は、案が「作成する」のものだけを「作成の要否の確定待ち」の節に分けて載せる（発注元と一緒に決める）。
  案が「作成しない」のものは定義書に出さない（客先と合意する文書。オーナー 2026-12-23）。未決の全件は成果物一覧と spec_check の N6 が持つ。
  決めて作らない・ほかで代える成果物、内部管理、廃止、社内向け、補足資料は載せない。件数も出さない。
  成果物一覧との食い違いは spec_check の N3 が生成物どうしを比べて止める
- 納入物（検収の対象）と、発注元と共有して運用する管理文書を分ける。納入物は検収の基準、管理文書は確かめる会議・頻度・承認の要否を書く
  （IPA の情報システム・モデル取引・契約書の第 12 条と第 26〜28 条、デジタル社会推進標準ガイドライン DS-100 第 7 章の「成果物に関する事項」）
- 章に何を書くか（記載項目）と、どこまでをどの単位で書くか（範囲と粒度）は、記載の定義の原本で決める。
  汎用版の既定は templates/standards/deliverable-definitions.yaml、案件で変える分は docs/00-project/deliverable-definitions.yaml
  （同じ成果物の同じ章を差し替え、無い章は足す）。章の名前と並びは目録の parts。定義の無い章は spec_check の N4 が知らせる
- 発注元と合意する文書なので、道具や原本の名前・社内の事情は出さない
- 目録の任意のキー documents[].approver（成果物を承認する人）。無ければ、顧客提示の文書はフェーズ完了台帳の承認する会議体。
  分からなければ「未定」と書く（承認する人の列はいつも出す）
"""
from __future__ import annotations

import pathlib

import source_yaml as yaml

import tailor

HERE = pathlib.Path(__file__).resolve().parent.parent
DOC_ID = "DOC-X04"
DEFAULT_FILE = "templates/standards/deliverable-definitions.yaml"
PROJECT_FILE = "docs/00-project/deliverable-definitions.yaml"
OVERVIEW_TABLE = "成果物定義の一覧表"   # 全体の一覧表の図形の名前（spec_check の N3 が ID を読む）
PENDING_TABLE = "作成の要否の確定待ちの一覧"   # 確定待ちの一覧表の図形の名前（同じく N3 が ID を読む）
PARTS_TABLE = "成果物の記載の定義"   # 章の定義の表の図形の名前
NONE = "—"
UNKNOWN = "未定"
ADMIN = "管理文書"
DELIVERABLE = "納入物"
FIXED_BUILTINS = ("deliverables", "definitions")   # 成果物一覧と定義書はいつも作る（要否を決める対象にしない）
COMMON_NOTES = (
    "納入物の検収の基準は、次の各成果物の基準に加えて、定義した章と記載項目がそろい、レビューの指摘が完了し、承認する人が承認していること。",
    "担当と納期は PJ 計画書（DOC-P01）の体制と WBS で決める。納入の方法と部数、検査の手続きは、契約の納入と検査の条で決める。",
    "管理文書は検収の対象にしない。課題とリスクは、発注元と共有するものだけがこの定義の範囲である。",
)
STAGE_ORDER = "XPRDTBIO"   # 成果物一覧の並び（tools/render.py の STAGE_ORDER と同じ。test で確かめる）
FORMAT_JA = {"html": "HTML", "pptx": "PowerPoint", "xlsx": "Excel", "docx": "Word"}
KIND_OF_STAGE = {"要件定義": "要件定義", "設計": "基本設計", "テスト": "基本設計", "運用保守": "移行"}   # tools/wbs_catalog.py と同じ（目録の wbs_phase が勝つ）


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


def decided(d: dict) -> bool:
    """作成の要否を人が決めた（またはいつも作る）文書か。"""
    return d.get("builtin") in FIXED_BUILTINS or bool(tailor.info(d).get("decided", True))


def scope(catalog: dict) -> list[dict]:
    """定義書が扱う文書: 成果物一覧に載り、顧客提示で、廃止でない文書。成果物一覧の並び。"""
    out = [d for d in documents(catalog) if _s(d.get("id")) and listed(d) and _s(d.get("status")) != "廃止"
           and tailor.info(d).get("show", "顧客提示") != "内部管理"]

    def order(d: dict):
        did = _s(d.get("id"))
        k = STAGE_ORDER.find(did[4:5])
        return (k if k >= 0 else 99, did)
    return sorted(out, key=order)


def targets(catalog: dict) -> list[dict]:
    """章の定義を書く成果物: 作成の要否（確定したものと、確定待ちの案）が「作成する」の文書。"""
    return [d for d in scope(catalog) if not tailor.excluded(d)]


def confirmed(catalog: dict) -> list[dict]:
    """作成することが決まった成果物。"""
    return [d for d in targets(catalog) if decided(d)]


def pending(catalog: dict) -> list[dict]:
    """作成の要否を人が決めていない成果物（案が作らないのものも含む）。"""
    return [d for d in scope(catalog) if not decided(d)]


def stage_name(d: dict, catalog: dict) -> str:
    stages = (catalog.get("legend") or {}).get("stages") or {}
    return _s(stages.get(_s(d.get("id"))[4:5], d.get("stage"))).split("（")[0]


def formats(d: dict) -> str:
    return "・".join(FORMAT_JA.get(_s(f), _s(f)) for f in d.get("formats") or []) or NONE


def readers(d: dict) -> str:
    who = list(dict.fromkeys(_s(r.get("who")) for r in _dicts(d.get("readers")) if _s(r.get("who"))))
    return "／".join(who) if who else NONE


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
            if _s(d.get("purpose")) and not _s(d.get("short_purpose")):
                cur.pop("short_purpose", None)   # 目的を差し替えて要点を書いていなければ、前の要点は使わない（全文を出す）
            for k in ("grain", "acceptance", "kind", "meeting", "frequency", "approval", "purpose", "short_purpose"):
                if _s(d.get(k)):
                    cur[k] = _s(d[k])
            for row in _dicts(d.get("parts")):
                key = part_key(row)
                cur["parts"][key] = {**cur["parts"].get(key, {}), **{k: v for k, v in row.items() if v not in (None, "", [])}}
    return out


def definitions(root: pathlib.Path) -> dict[str, dict]:
    """既定（案件の templates/ に無ければ道具のある側のもの。tools/tailor.py の初期値の表と同じ）に、案件の差分を重ねる。"""
    base = read_file(root, DEFAULT_FILE) or read_file(HERE, DEFAULT_FILE)
    return merge(base, read_file(root, PROJECT_FILE))


def items_text(row: dict) -> str:
    """記載項目を「／」でつなぐ（1 枚に複数の成果物を載せるため、項目ごとに行を分けない）。"""
    v = row.get("items")
    items = [_s(x) for x in v if _s(x)] if isinstance(v, list) else [_s(v)] if _s(v) else []
    return "／".join(items)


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
    numbered = [bool(r[0][:1].isdigit()) for r in rows]
    if any(numbered) and not all(numbered):   # 番号の章と名前だけの章が混ざるときは番号を付けない
        for r, has in zip(rows, numbered):
            if has:
                r[0] = r[0].split(" ", 1)[-1]
    return rows or [["全体", _s(d.get("summary")) or NONE, NONE]]


def entry(defs: dict, d: dict) -> dict:
    return defs.get(_s(d.get("id"))) or {}


def kind(defs: dict, d: dict) -> str:
    """納入物か、発注元と共有して運用する管理文書か。"""
    return ADMIN if _s(entry(defs, d).get("kind")) == ADMIN else DELIVERABLE


def purpose(defs: dict, d: dict) -> str:
    return _s(entry(defs, d).get("purpose")) or first_sentence(d.get("purpose")) or NONE


def short_purpose(defs: dict, d: dict) -> str:
    """一覧の表に出す目的の要点（1 行）。要点の無い成果物は目的の全文。全文は各成果物の冒頭の「目的」にも出る。"""
    return _s(entry(defs, d).get("short_purpose")) or purpose(defs, d)


def block_head(defs: dict, d: dict) -> list[str]:
    """章の定義の表で、成果物の章の前に置く見出しの行（章・記載項目・範囲と粒度の列に、ID と名前・形式と作成の単位と読み手・検収の基準か確かめ方）。"""
    e = entry(defs, d)
    what = f"形式: {formats(d)}" + (f"／作成の単位: {e['grain']}" if e.get("grain") else "")
    if kind(defs, d) == ADMIN:
        how = (f"{ADMIN}。確かめる会議: {_s(e.get('meeting')) or UNKNOWN}／頻度: {_s(e.get('frequency')) or UNKNOWN}"
               f"／発注元の承認: {_s(e.get('approval')) or UNKNOWN}")
    else:
        how = f"検収の基準: {_s(e.get('acceptance')) or '定義した章と記載項目がそろい、レビューの指摘が完了している'}"
    return [f"{_s(d.get('id'))} {_s(d.get('name'))}", f"{what}／読み手: {readers(d)}", how]


# ---------------------------------------------------------------- 承認する人
# 工程 → フェーズの名前に含む言葉。フェーズの原本に無い工程（PJ 管理）だけを持つ。原本の工程はフェーズの原本の名前・別名で引く
# （「設計」のフェーズは基本設計と詳細設計の両方に当たる。tools/wbs_phases.py の match）
PHASE_WORDS = {"PJ管理": ("PJ 管理", "PJ管理", "プロジェクト管理")}


def phase_approvers(phases_doc: dict) -> dict[str, str]:
    """工程 → その工程のフェーズを承認する会議体（フェーズ完了台帳の approver）。名前が当たるフェーズの最初の行
    （その工程だけの名前のフェーズが先。無ければ束ねた名前のフェーズ）。"""
    import wbs_phases
    rows = _dicts((phases_doc or {}).get("phases"))
    phs = wbs_phases.load_phases()
    hit = [(r, wbs_phases.match(_s(r.get("name")), phs)) for r in rows]
    out = {}
    for kind in wbs_phases.targets(phs):
        row = next((r for r, ks in hit if ks == [kind]), None) or next((r for r, ks in hit if kind in ks), None)
        if row is not None and _s(row.get("approver")):
            out[kind] = _s(row.get("approver"))
    for kind, words in PHASE_WORDS.items():
        row = next((r for w in words for r in rows if w in _s(r.get("name"))), None)
        if row is not None and _s(row.get("approver")):
            out[kind] = _s(row.get("approver"))
    return out


def approver(d: dict, approvers: dict[str, str]) -> str:
    """目録の approver → 工程のフェーズを承認する会議体。分からなければ空。工程をまたぐ文書は空。"""
    if _s(d.get("approver")):
        return _s(d.get("approver"))
    if crossing(d):
        return ""
    k = _s(d.get("wbs_phase")) or KIND_OF_STAGE.get(_s(d.get("stage")), "")
    return approvers.get(k) or ""


def crossing(d: dict) -> bool:
    """工程をまたいで使う文書か。"""
    return _s(d.get("phase")) == "横断" or _s(d.get("stage")) == "共通"


# ---------------------------------------------------------------- 作成の時期
def phase_dates(phases_doc: dict) -> dict[str, str]:
    """工程 → フェーズの開始と終了の月（台帳に start と end があるときだけ）。"""
    rows = _dicts((phases_doc or {}).get("phases"))
    out = {}
    for k, words in PHASE_WORDS.items():
        row = next((r for w in words for r in rows if w in _s(r.get("name"))), None)
        if row is not None and _s(row.get("start")) and _s(row.get("end")):
            out[k] = f"{_s(row['start'])[:7]}〜{_s(row['end'])[:7]}"
    return out


def when(defs: dict, d: dict, catalog: dict, dates: dict[str, str]) -> str:
    """いつ作るか。管理文書と工程をまたぐ文書は全期間。"""
    if kind(defs, d) == ADMIN or crossing(d):
        return "案件の全期間"
    k = _s(d.get("wbs_phase")) or KIND_OF_STAGE.get(_s(d.get("stage")), "")
    phase = {"PJ管理": "PJ 管理"}.get(k, k) or stage_name(d, catalog)   # WBS・開発計画の工程の名前（基本設計・詳細設計を分ける）
    return f"{phase}の工程（{dates[k]}）" if dates.get(k) else f"{phase}の工程"


# ---------------------------------------------------------------- 一覧の表
def overview(catalog: dict, approvers: dict[str, str], defs: dict, dates: dict[str, str]) -> tuple[list[str], list[list[str]], list[float]]:
    """作成することが決まった成果物の (見出し, 行, 列の幅の比)。"""
    cols = ["ID", "名前", "区分", "作成の時期", "形式", "目的の要点", "承認する人"]
    widths = [1.3, 2.2, 0.8, 1.2, 2.2, 3.2, 1.43]   # インチの比。どの列も 1 行に収まる幅にする（行が高いと 1 枚に載る数が減る）
    rows = [[_s(d.get("id")), _s(d.get("name")), kind(defs, d), when(defs, d, catalog, dates), formats(d), short_purpose(defs, d),
             approver(d, approvers) or UNKNOWN] for d in confirmed(catalog)]
    return cols, rows, widths


def waiting(catalog: dict) -> list[dict]:
    """定義書の確定待ちの節に載せる成果物: 要否を人が決めておらず、案が「作成する」のもの。"""
    return [d for d in targets(catalog) if not decided(d)]


def pending_rows(catalog: dict, approvers: dict[str, str], defs: dict, dates: dict[str, str]) -> tuple[list[str], list[list[str]], list[float]]:
    """確定待ちの成果物（waiting）の (見出し, 行, 列の幅の比)。"""
    cols = ["ID", "名前", "区分", "作成の時期", "目的の要点", "承認する人"]
    widths = [1.3, 2.6, 0.85, 1.2, 5.0, 1.38]
    rows = [[_s(d.get("id")), _s(d.get("name")), kind(defs, d),
             when(defs, d, catalog, dates), short_purpose(defs, d), approver(d, approvers) or UNKNOWN] for d in waiting(catalog)]
    return cols, rows, widths


PART_COLS = ["成果物／章", "形式と作成の単位／記載項目", "検収と確認の方法／範囲と粒度"]   # 見出しの行の中身も名前に含める
PART_WIDTHS = [1.9, 6.9, 3.6]
