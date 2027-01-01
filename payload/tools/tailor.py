#!/usr/bin/env python3
"""tailor — 案件ごとのテーラリング（文書の作成の要否・顧客提示・Pages に出すか。backlog 140・PJ 管理）。

  python tools/tailor.py init                                  # 案件種別とデータ移行の印から初期値を書く（あれば、行の無い文書だけ足す）
  python tools/tailor.py show                                  # いま効いている値
  python tools/tailor.py set DOC-P03 作成=作成しない 理由=…    # 作成・顧客提示・pages・理由・決めた日

- 原本は docs/00-project/tailoring.yaml。items: [{doc, auto, create, show, pages, reason, decided_on, only}]・activities: [{activity, auto, create, reason, decided_on, rows（作業に当たる WBS の行の key を足すとき）}]
  - auto: true の行は init が書いた初期値の写しで、読むたびに今の案件種別・データ移行の初期値で評価する（書いてある値は使わない）。
    set で値を変えると auto を外し、変えた列だけを持つ（書いていない列は今の初期値のまま）。手で直すときは auto を消す
  - create: 作成する / 作成しない / ほかで代える。show: 顧客提示 / 内部管理。pages: 出す / 出さない（書かなければ目録の pages、無ければ出す）
  - only: その文書で作る節（目録の章の sections）。空なら全部
- words: {add: [足す語], allow: [出してよい語]} は、客先向けの文書の語の検査（tools/customer_words.py）に案件が足す語と許す語（正規表現。無くてよい）
- 初期値の表は templates/standards/tailoring-defaults.yaml。行の無い文書は初期値で扱う（tailoring.yaml が無い案件も同じ）
- 目録の audience: 社内 の文書は、既定で Pages に「出さない」。テーラリングの行に pages: 出す と理由（reason）・決めた日（decided_on）の
  両方があるときだけ出す（統括 2026-12-25。途中から参画する人向けの案件概要など）。どちらかが欠けた行は効かせず、check がエラーにする。
  出しても社内向けのまま（成果物一覧の Excel・成果物定義書・客先向けの検査では社内として扱う）
- 公開の範囲で条件を分ける（統括 2026-12-25。backlog 121 のオーナーの決め）。Pages はリポジトリが公開なら誰でも読める。
  単金・見積・個人の名前を持つ文書（目録の holds_private）は、行があってもリポジトリと Pages のサイトが非公開と確かめられた
  ときだけ載る（private_only = 行。公開のとき・確かめられないときは tools/build_pages.py が止める）。目録で既定で載せる
  社内向けの文書（pages: 出す。PJ 運営ガイドライン）は、行が無くても非公開のサイトでだけ載る（private_only = 既定）
  個人の名前は、参画者の表（docs/01-requirements/02-business/stakeholders.yaml）に架空の印（meta.names: fictional）がある
  案件では公開でも載せてよい。印が無い・読めない・表が無いときは載せない側に倒す。単金・見積は印があっても外さない
- 読み手: tools/render_forms.load_catalog が、目録の各文書に tailoring（効いている値）を付ける。render・spec_check・成果物の関連の図が読む
"""
from __future__ import annotations

import argparse
import datetime as dt
import pathlib
import re
import sys

import source_yaml as yaml

import case_type
import lead_authority as LA

ROOT = pathlib.Path(__file__).resolve().parent.parent
FILE = "docs/00-project/tailoring.yaml"
DEFAULTS = "templates/standards/tailoring-defaults.yaml"
CREATE = ("作成する", "作成しない", "ほかで代える")
SHOW = ("顧客提示", "内部管理")
PAGES = ("出す", "出さない")
LISTS = {"tailoring_create": {"label": "作成の要否", "values": list(CREATE)},
         "tailoring_show": {"label": "顧客提示", "values": list(SHOW)},
         "tailoring_pages": {"label": "Pages に出す", "values": list(PAGES)}}
CHOICES = {"create": CREATE, "show": SHOW, "pages": PAGES}
ALIASES = {"作成": "create", "作成の要否": "create", "顧客提示": "show", "Pages": "pages", "理由": "reason", "決めた日": "decided_on",
           "節": "only", "create": "create", "show": "show", "pages": "pages", "reason": "reason", "decided_on": "decided_on", "only": "only"}
HEAD = """# テーラリング（文書の作成の要否・顧客提示・Pages に出すか。tools/tailor.py が書く。人が確定する）
# - auto: true の行は初期値の写し（印を変えると値も変わる。書いてある値は使わない）。手で直すときは auto を消す（tailor.py set は自分で消す）
# - create: 作成する / 作成しない / ほかで代える。show: 顧客提示 / 内部管理。pages: 出す / 出さない（書かなければ目録の既定）
# - reason: 理由（作成しない・ほかで代える・初期値から変えたときは書く）。decided_on: 決めた日。only: その文書で作る節
# - 社内向けの文書の pages: 出す は理由と決めた日が要る。リポジトリが公開なら Pages は誰でも読める。単金・見積・個人の名前を
#   持つ文書は、リポジトリも Pages のサイトも非公開と確かめられたときだけ載る（公開なら Pages の組み立てが止まる）
"""


def _s(v) -> str:
    return "" if v is None else str(v).strip()


def _read(p: pathlib.Path):
    try:
        return yaml.safe_load(p.read_text(encoding="utf-8")) if p.exists() else None
    except (OSError, yaml.YAMLError):
        return None


def table(root: pathlib.Path) -> dict:
    """初期値の表（案件に無ければ道具のあるリポジトリのもの）。"""
    for base in (pathlib.Path(root), ROOT):
        d = _read(base / DEFAULTS)
        if isinstance(d, dict):
            return d
    return {}


def load(root: pathlib.Path) -> dict:
    d = _read(pathlib.Path(root) / FILE)
    return d if isinstance(d, dict) else {}


def rows(data: dict, key: str, field: str) -> dict[str, dict]:
    """名前 → 行。同じ名前の行が 2 つあれば後ろの行を読み、Pages に出すか（pages）だけは出さない側を採る（Q4 も知らせる）。"""
    out: dict[str, dict] = {}
    for r in data.get(key) if isinstance(data.get(key), list) else []:
        if not (isinstance(r, dict) and r.get(field)):
            continue
        name = _s(r.get(field))
        said = [_s(x.get("pages")) for x in (out.get(name), r) if x is not None]
        if len(said) == 2 and said[0] != said[1]:
            r = {k: x for k, x in r.items() if k != "pages"} | ({"pages": "出さない"} if "出さない" in said else {})
        out[name] = r
    return out


def _match(rule: dict, project: dict) -> bool:
    when = rule.get("when") or {}
    if "data_migration" in when and case_type.data_migration(project) != _s(when["data_migration"]):
        return False
    if "kind" in when:
        kinds = when["kind"] if isinstance(when["kind"], list) else [when["kind"]]
        if case_type.kind(project) not in [_s(k) for k in kinds]:
            return False
    return True


def initial(key: str, name: str, project: dict, tbl: dict, internal: bool = False) -> dict:
    """初期値。key は docs か activities。"""
    out = {"create": "作成する", "show": "顧客提示", "pages": "", "reason": "", "decided_on": "", "only": [], "parts": {}, "wait": False}
    out.update({k: v for k, v in (tbl.get("base") or {}).items() if k in out})
    if internal:
        out["show"] = "内部管理"
    for r in tbl.get("rules") or []:
        if isinstance(r, dict) and name in (r.get(key) or []) and _match(r, project):
            out.update({k: v for k, v in r.items() if k in out})
    return out


PRIVATE_WORDS = ("単金", "見積", "個人の名前")   # 目録の holds_private に書ける語
AUDIENCES = ("社内", "客先")   # 目録の audience に書ける値（書かなければ客先向け）
FIXED_PRIVATE = {"DOC-P90": ("単金", "見積")}    # 目録の印・audience に依らず道具の側でも持つとみなす（見積内訳。独立レビュー rev107 の指摘 1・4）


def internal(d: dict) -> bool:
    """社内向けの文書か（目録の audience: 社内）。audience が無い文書は客先向け。知らない値（社内用・内部など）は社内向けとみなして
    公開に載せず、Q4 が名前を出す。見積内訳と案件概要は、鍵が欠けても書き違えても社内向け（出すと決めた記録なしに公開に載せない）。"""
    a = _s(d.get("audience"))
    return a == "社内" or (bool(a) and a not in AUDIENCES) or _s(d.get("id")) in (*FIXED_PRIVATE, *PUBLIC_INTERNAL)


NO_MARK = "公開に出してよいと分かる印が無い中身"   # 印が無い・空・形が違う・知らない語のとき（載せない側に倒す）


def holds_private(d: dict) -> list[str]:
    """単金・見積・個人の名前など、公開のサイトに載せない中身（目録の holds_private）。社内向けの文書で、印が無い・空・形が違う・
    知らない語のときは NO_MARK を返す（公開に出してよいと分からないので載せない側に倒す）。見積内訳は印に依らず単金・見積を持つ。"""
    v = d.get("holds_private")
    words = [x.strip() for x in v if isinstance(x, str)] if isinstance(v, list) else None
    ok = bool(words) and len(words) == len(v) and all(x in PRIVATE_WORDS for x in words)
    got = list(words) if ok else ([NO_MARK] if internal(d) else [])
    got += [x for x in FIXED_PRIVATE.get(_s(d.get("id")), ()) if x not in got]
    return got


STAKEHOLDERS = "docs/01-requirements/02-business/stakeholders.yaml"
NAMES_MARK = "fictional"   # 参画者の表の meta.names。公開のリポジトリの試しの案件で、名前が架空であることの印（tools/kickoff.py と同じ語）
NAME_ITEM = "個人の名前"


def fictional_names(root: pathlib.Path) -> bool:
    """参画者の表に架空の印（meta.names: fictional）があるか。表が無い・読めない・印が無い・形が違うときは偽（載せない側に倒す）。"""
    p = root / STAKEHOLDERS
    try:
        doc = yaml.safe_load(p.read_text(encoding="utf-8")) if p.is_file() else None
    except (OSError, UnicodeDecodeError, yaml.YAMLError):
        return False
    meta = doc.get("meta") if isinstance(doc, dict) else None
    return isinstance(meta, dict) and isinstance(meta.get("names"), str) and meta["names"].strip() == NAMES_MARK


PUBLIC_INTERNAL = ("DOC-X05",)   # 公開のサイトに載せられる社内向けの文書（道具の中の一覧。目録の印は載せない側に倒すことだけができる）
INTERNAL_NOTE = "社内向けの文書（客先には出さない）"   # 社内向けの HTML の頁の上の 1 行（tools/render.py が入れる）
SAMPLE_NOTE = "架空の案件の見本"   # 公開に出す架空の案件の社内向けの頁の上の 1 行（「客先には出さない」と言えないため）
NOTE_MARK = 'class="internal-note"'   # 上の 1 行に付ける印。公開の関門は文でなくこの印で見る（文は頁の種類で変わる）


def public_gate(d: dict, fictional: bool = False, hits: list[str] | tuple = ()) -> str:
    """公開の関門（公開のサイト、または公開か非公開か分からないサイトに載せてよいか。統括 2026-12-25）。載せてよければ空、
    だめなら理由。テーラリング（成果物一覧の頁のリンク・ファイル名）と tools/render.py（載せる直前の本文の単金・見積）と
    tools/build_pages.py（公開の木に入るファイル。public_file_gate）が使う。
    1. 道具の一覧（PUBLIC_INTERNAL）に無い社内向けの文書は載せない（見積内訳は一覧に無いので、目録が欠けても書き違えても載らない）
    2. 目録の holds_private の中身のうち架空の名前の印で外れないものがあれば載せない（印が無い・空・形違い・知らない語も載せない）
    3. 本文に単金か、客先向けの文書に出ていない金額（estimate.public_hits。spec_check の K5 と同じ判定）があれば載せない"""
    if _s(d.get("id")) not in PUBLIC_INTERNAL:
        return "公開に載せられる社内向けの文書の一覧に無い"
    left = private_items(d, fictional)
    if left:
        return f"{'・'.join(left)}を持つ"
    if hits:
        return f"本文に単金・見積の数がある（{'・'.join(list(dict.fromkeys(hits))[:4])}）"
    return ""


def closed_row(root: pathlib.Path, did: str) -> str:
    """案件の原本で、この社内向けの文書を公開に出すと決めていない理由（決めてあれば空）。人が手直しした古い版は作り直しで消えない
    ので、Pages の組み立て（tools/build_pages.py）が公開の名前のファイルを外すのに使う。"""
    row = rows(load(root), "items", "doc").get(did)
    if not open_internal(row):
        return "テーラリングで Pages に出すと決めていない"
    return "作らないと決めた文書" if _s((row or {}).get("create")) in CREATE[1:] else ""


def public_file_gate(rel: str, text: str = "", root: pathlib.Path | None = None) -> str:
    """公開の木に入るファイル 1 つの関門（tools/build_pages.py）。名前の先頭の成果物 ID が見積内訳、または社内向けの頁の印があるのに
    道具の一覧に無いなら、理由を返す（目録やテーラリングが壊れても、公開の木に社内向けの文書を入れない）。root は案件の原本の場所。
    渡すと、案件概要の本文の金額も見る（render の後に人が書き足した物）。理由に金額は書かない（実行の記録も誰でも読めるため）。"""
    did = pathlib.PurePosixPath(rel).name.split("_")[0]
    if did in FIXED_PRIVATE:
        return "見積内訳は公開に載せない"
    if (NOTE_MARK in text or INTERNAL_NOTE in text) and did not in PUBLIC_INTERNAL:   # 文は、印の無い手直しの頁のためにも見る
        return "社内向けの頁で、公開に載せられる社内向けの文書の一覧に無い"
    if root is not None and did in PUBLIC_INTERNAL:
        import estimate
        if pathlib.PurePosixPath(rel).suffix != ".html":
            return "本文の金額を確かめられない形のファイル（案件概要は HTML だけを載せる）"
        if not (root / "docs").is_dir():
            return "案件の原本が無く、本文の金額を確かめられない"
        if not fictional_names(root):
            return "参画者の表に架空の印が無い（個人の名前を持つ）"
        n = len(set(estimate.public_hits(root, text)))
        if n:
            return f"本文に、単金・見積か、出してよいと決まっていない金額がある（{n} 種類。spec_check の K5 が場所を出す）"
    return ""


def private_items(d: dict, fictional: bool = False) -> list[str]:
    """公開のサイトに載せない中身のうち、この案件で効くもの。架空の印のある案件では個人の名前だけを外す（単金・見積は外さない）。"""
    return [x for x in holds_private(d) if not (fictional and x == NAME_ITEM)]


# 原本の決まりで「決まっていない」語。理由がこの語で始まる（未定です・確認中のため）か、記号と「なし」だけなら欠けと同じ
UNDECIDED = re.compile(r"(?:TBD|未定|未決|未確定|確認中|検討中|調整中|要確認|保留).*|(?:なし|無し|N/?A|[-ー―—?？.．…・])[。.\s]*|[-ー―—?？.．…・。\s]+", re.I | re.S)


def reason_ok(v) -> bool:
    """理由が書いてあるか（文字で、空白だけでも「決まっていない」語で始まってもいない）。"""
    return isinstance(v, str) and bool(v.strip()) and not UNDECIDED.fullmatch(v.strip())


def today() -> dt.date:
    """日本の今日（CI の UTC で、日本の朝に書いた今日の日付を先の日と読まない。独立レビュー rev107 の (c)）。"""
    from zoneinfo import ZoneInfo
    return dt.datetime.now(ZoneInfo("Asia/Tokyo")).date()


def date_ok(v, today_: dt.date | None = None) -> bool:
    """決めた日が本当にある日付（YYYY-MM-DD）で、今日より後でないか。"""
    if isinstance(v, dt.datetime):
        v = v.date()
    if isinstance(v, str) and re.fullmatch(r"\d{4}-\d{2}-\d{2}", v.strip()):
        try:
            v = dt.date.fromisoformat(v.strip())
        except ValueError:
            return False
    return isinstance(v, dt.date) and not isinstance(v, bool) and v <= (today_ or today())


def open_internal(row: dict | None) -> bool:
    """社内向けの文書を Pages に出すと決めた行か（pages: 出す と、理由・決めた日の両方が決まっている。TBD・未定・先の日は欠けと同じ。
    独立レビュー rev107 の指摘 2）。"""
    row = decided(row)
    return row is not None and _s(row.get("pages")) == "出す" and reason_ok(row.get("reason")) and date_ok(row.get("decided_on"))


def decided(row: dict | None) -> dict | None:
    """人が決めた行。行が無いか auto（初期値の写し）なら None。"""
    return None if row is None or row.get("auto") is True else row


def effective(d: dict, project: dict, tbl: dict, mine: dict | None, fictional: bool = False) -> dict:
    """目録の 1 文書で効く値。mine は tailoring.yaml のその文書の行（無ければ None）。決まっていない語の値は初期値にする。"""
    base = initial("docs", _s(d.get("id")), project, tbl, internal(d))
    if _s(d.get("pages")):   # 目録の pages が既定（表より勝つ）
        base["pages"] = _s(d.get("pages"))
    out = dict(base)
    mine = decided(mine)
    sure = mine is not None and not (base["wait"] and _s(mine.get("create")) not in CREATE)   # 待つ成果物は、作成の要否を書くまで決めたことにしない（公開の有無だけの行で、知らせを消さない）
    out["decided"] = sure   # 人が作成の要否を決めた行があるか（成果物定義書の確定待ち）
    if mine is not None:   # 書いてある列だけが勝つ（書いていない列は今の初期値）
        for k in ("create", "show", "pages"):
            if _s(mine.get(k)) in CHOICES[k]:
                out[k] = _s(mine[k])
        out["wait"] = base["wait"] and not sure
        same = out["create"] == base["create"] and not base["wait"]   # 理由と節は初期値の「作成の要否」の説明なので、要否を変えたら引き継がない
        out["reason"] = _s(mine.get("reason")) or (base["reason"] if same or out["wait"] else "")
        out["decided_on"] = _s(mine.get("decided_on"))
        if "only" in mine:
            out["only"] = [_s(x) for x in mine["only"]] if isinstance(mine["only"], list) else []
        else:
            out["only"] = base["only"] if same else []
    out["private_only"] = ""
    if internal(d):
        # 公開の範囲で条件を分ける（統括 2026-12-25。backlog 121 のオーナーの決め）
        # - 理由と決めた日のある「出す」の行があり、単金・見積・個人の名前を持たない: 公開のサイトでも載る（名前の _ を外す）
        # - 行があり、単金・見積・個人の名前を持つ: 非公開のサイトでだけ載る（行）。公開のときは Pages の組み立てが止まる
        # - 行が無く、目録で既定で載せる（pages: 出す）: 非公開のサイトでだけ載る（既定）。「出さない」の行で止まる
        # - 個人の名前は、参画者の表に架空の印（meta.names: fictional）がある案件では公開でも載せてよい（印が無い・読めないときは載せない）
        closed = mine is not None and _s(mine.get("pages")) == "出さない"
        gate = public_gate(d, fictional)
        out["holds_private"], out["gate"] = private_items(d, fictional), gate
        if open_internal(mine):
            out["private_only"] = "行" if gate else ""
        elif _s(d.get("pages")) == "出す" and not closed:
            out["private_only"] = "既定"
        out["pages"] = "出す" if open_internal(mine) and not gate else "出さない"
    out["pages"] = out["pages"] if out["pages"] in PAGES else "出す"
    out["parts"] = base["parts"] if out["only"] == base["only"] else {}   # 章の名前の差し替えは、初期値と同じ節に絞るときだけ
    out["initial"] = base["create"]
    out["initial_reason"] = base["reason"]
    return out


def annotate(root: pathlib.Path, catalog: dict) -> dict:
    """目録の各文書に tailoring（効いている値）を付ける（render_forms.load_catalog が呼ぶ）。成果物一覧（builtin: deliverables）は対象外。"""
    project, tbl = case_type.load(root), table(root)
    mine, fictional = rows(load(root), "items", "doc"), fictional_names(root)
    for d in catalog.get("documents") or []:
        if isinstance(d, dict) and d.get("id") and d.get("builtin") != "deliverables":
            d["tailoring"] = effective(d, project, tbl, mine.get(str(d["id"])), fictional)
    gone = uncreated(catalog)
    for d in catalog.get("documents") or []:
        if gone and isinstance(d, dict) and d.get("id") in REFERRING:
            for holder, key in [(d, "purpose")] + [(p, "lead") for p in d.get("parts") or []]:
                if holder.get(key):
                    holder[key] = without_mentions(str(holder[key]), gone)
    return catalog


# 作らない文書を名指しする文を除く文書（テスト結果と運用保守の成果物）
REFERRING = ("DOC-O01", "DOC-O02", "DOC-O03", "DOC-O11", "DOC-T21")


def uncreated(catalog: dict) -> set[str]:
    """作らないと決めた文書の ID（tailoring を付けた後の目録から）。"""
    return {str(d.get("id")) for d in catalog.get("documents") or [] if isinstance(d, dict) and excluded(d)}


def without_mentions(text: str, gone: set[str]) -> str:
    """「（DOC-xx）にある」のように作らない文書を名指しする文を除く（読み手が無い文書を探さないように）。"""
    return "".join(s for s in re.findall(r"[^。]*。?", text) if not any(f"（{i}）" in s for i in gone))


def info(d: dict) -> dict:
    return d.get("tailoring") or {}


def excluded(d: dict) -> bool:
    """作らないと決めた（作成しない・ほかで代える）文書か。"""
    return info(d).get("create") in CREATE[1:]


def waiting(d: dict) -> bool:
    """新しい版で目録に増え、案件が作るかをまだ決めていない文書か（初期値の表の wait）。決めるまでは excluded と同じに扱い、知らせるだけにする。"""
    return bool(info(d).get("wait"))


def published(d: dict) -> bool:
    """Pages に出す文書か（pages: 出さない は出さない。社内向けは、理由と決めた日のある「出す」の行があるときだけ出す）。"""
    if internal(d):
        return info(d).get("pages") == "出す"
    return (info(d).get("pages") or _s(d.get("pages"))) != "出さない"


def private_only(d: dict) -> str:
    """リポジトリと Pages のサイトが非公開と確かめられたときだけ載る社内向けの文書か（行・既定・空）。
    載せるのは tools/build_pages.py（render が書く一覧 _pages-internal.txt を読む）。"""
    t = info(d)
    if "private_only" in t:
        return t["private_only"]
    return "既定" if internal(d) and _s(d.get("pages")) == "出す" else ""   # テーラリングを重ねていない目録の文書


def only(d: dict) -> list[str]:
    return list(info(d).get("only") or [])


def narrow(d: dict) -> dict:
    """only（作る節）のある文書は、その節を持つ章だけにした写しを返す（章の番号はそのまま）。無ければ d のまま。"""
    keep = set(only(d))
    if not keep:
        return d
    names = info(d).get("parts") or {}
    parts = []
    for p in d.get("parts") or []:
        have = [x for x in p.get("sections") or [] if x in keep]
        if have:
            parts.append({**p, "sections": have, **(names.get(str(p.get("part"))) or {})})
    return {**d, "parts": parts}


def slide_variant(d: dict) -> dict | None:
    """only のある文書のスライドの作り方（render_slides.build の variant）。narrow する前の d を渡す。無ければ None。
    節（対応表の part）が only に無い枚を除き、その枚が受け持つ記載事項は、理由つきの対象外にする。"""
    keep = only(d)
    if not keep:
        return None
    names = info(d).get("parts") or {}
    rename = {str(p.get("name")): str(names[str(p.get("part"))]["name"]) for p in d.get("parts") or []
              if (names.get(str(p.get("part"))) or {}).get("name")}
    return {"key": f"{d['id']}:only:{','.join(keep)}", "doc": {}, "view": None, "reads": [], "skip": [], "prepend": [], "append": [],
            "only": keep, "rename": rename, "reason": info(d).get("reason") or "テーラリングで作らない節", "doc_names": {}}


def activity_rows(root: pathlib.Path) -> list[dict]:
    """文書でない移行の作業（データの照合・移行リハーサル）の効く値。"""
    project, tbl = case_type.load(root), table(root)
    mine = rows(load(root), "activities", "activity")
    out = []
    for name in tbl.get("activities") or []:
        v = initial("activities", name, project, tbl)
        m = decided(mine.get(name))
        if m is not None:   # 文書の行と同じく、書いてある列だけが勝つ（理由だけの行も効く）
            create = _s(m.get("create")) if _s(m.get("create")) in CREATE else v["create"]
            same = create == v["create"]
            v.update(create=create, reason=_s(m.get("reason")) or (v["reason"] if same else ""), decided_on=_s(m.get("decided_on")))
        out.append({"activity": name, "create": v["create"], "reason": v["reason"], "decided_on": v["decided_on"]})
    return out


def activity_keys(tbl: dict, name: str, mine: dict | None = None) -> list[str]:
    """作業に当たる WBS の行の key の形（tailoring-defaults.yaml の activity_rows。案件の作業の行の rows で足せる）。"""
    conf = (tbl.get("activity_rows") or {}).get(name) or {}
    add = mine.get("rows") if isinstance(mine, dict) else None
    return [_s(x) for x in (conf.get("covers") or []) + (add if isinstance(add, list) else []) if _s(x)]


def check(root: pathlib.Path, catalog: dict) -> list[tuple[str, str, str]]:
    """_check に、目録の audience の知らない値の知らせを足す（落とさず名前を出す。見積内訳だけは決め打ちで社内向け）。"""
    odd = [("warn", "Q4", f"{d['id']} の audience が「{_s(d.get('audience'))}」（書けるのは {'・'.join(AUDIENCES)}。書かなければ客先向け）。"
                          + "社内向けとみなし、公開のサイトに載せない")
           for d in (catalog or {}).get("documents") or [] if isinstance(d, dict) and d.get("id")
           and _s(d.get("audience")) and _s(d.get("audience")) not in AUDIENCES]
    return odd + _check(root, catalog)


def _check(root: pathlib.Path, catalog: dict) -> list[tuple[str, str, str]]:
    """[(level, code, msg)]。Q4 原本の形の誤り / Q4.理由 作らない・初期値から変えた文書に理由が無い /
    Q4.初期値 人が決めた値が今の初期値と違う / Q4.写し auto: true の行に書いてある値が今の初期値と違う。"""
    p = pathlib.Path(root) / FILE
    if not p.exists():
        return []
    try:
        data = yaml.safe_load(p.read_text(encoding="utf-8")) or {}
    except yaml.YAMLError as e:
        return [("error", "Q4", f"テーラリングを読めない: {str(e).splitlines()[0]}")]
    if not isinstance(data, dict):
        return [("warn", "Q4", "テーラリングが項目の形でない（items と activities を持つ）")]
    import customer_words
    project, tbl = case_type.load(root), table(root)
    docs = {str(d.get("id")): d for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")}
    planned = {n for r in tbl.get("rules") or [] if isinstance(r, dict) for n in r.get("docs") or []}   # まだ目録に無い文書（P04 など）
    out: list[tuple[str, str, str]] = []
    copies: list[str] = []
    if data.get("words") is not None:
        out += [("warn", "Q4", m) for m in customer_words.words_issues(data["words"])]
    for key, field in (("items", "doc"), ("activities", "activity")):
        v = data.get(key)
        if v in (None, []):
            continue
        if not isinstance(v, list):
            out.append(("warn", "Q4", f"{key} が並びでない"))
            continue
        seen: set[str] = set()
        for i, r in enumerate(v, 1):
            name = _s(r.get(field)) if isinstance(r, dict) else ""
            if not name:
                out.append(("warn", "Q4", f"{key} の {i} 件目に {field} が無い"))
                continue
            if name in seen:
                out.append(("warn", "Q4", f"{name} の行が 2 つある"))
            seen.add(name)
            known = name in docs or name in planned if key == "items" else name in (tbl.get("activities") or [])
            if not known:
                out.append(("warn", "Q4", f"{name} は{'目録' if key == 'items' else '作業の一覧'}に無い"))
                continue
            for k, vals in CHOICES.items():
                if r.get(k) is not None and _s(r.get(k)) not in vals:
                    out.append(("warn", "Q4", f"{name} の {k} が「{_s(r.get(k))}」（{'・'.join(vals)}）"))
            d = docs.get(name, {})
            if internal(d) and _s(r.get("pages")) == "出す" and not open_internal(r):
                out.append(("error", "Q4", f"{name} は社内向けの文書なので、Pages に出すには理由（reason）と決めた日（decided_on。YYYY-MM-DD で今日まで）の"
                                           "両方が要る（無いうち・TBD や未定のうちは出さない）"))
            elif internal(d) and open_internal(r) and info(d).get("gate", public_gate(d)):
                out.append(("warn", "Q4", f"{name} は公開に載せられない（{info(d).get('gate', public_gate(d))}）。リポジトリと Pages のサイトが非公開と"
                                          "確かめられたときだけ載る（公開のとき・確かめられないときは Pages の組み立てが止まる）"))
            if r.get("only") is not None:
                have = {s for part in d.get("parts") or [] for s in part.get("sections") or []}
                bad = [_s(x) for x in r["only"] if _s(x) not in have] if isinstance(r["only"], list) else [_s(r["only"])]
                if bad:
                    out.append(("warn", "Q4", f"{name} の only の {'・'.join(bad)} は、この文書の節に無い"))
            if r.get("auto") is True:   # 初期値の写し。書いてある値は使わないので、今の初期値と違えば知らせる
                diff = _copy_diff(key, name, d, r, project, tbl)
                if diff:
                    copies.append(f"{name}（{'・'.join(diff)}）")
                continue
            base = initial("docs" if key == "items" else "activities", name, project, tbl, internal(d))
            if base["wait"]:   # 決めるまで待つ成果物の初期値は案でないので、比べない。作らないと決めた理由だけを求める
                base = {**base, "create": "作成する", "reason": ""}
            want = base["create"]
            got = _s(r.get("create")) or want
            reason = _s(r.get("reason")) or (base["reason"] if got == want else "")
            if got in CREATE and (got != "作成する" or got != want) and not reason:
                why = f"{got}" + (f"（初期値は{want}）" if got != want else "")
                out.append(("warn", "Q4.理由", f"{name} は{why}なのに理由（reason）が無い"))
            stale = []
            if got in CREATE and got != want and not base["wait"]:
                stale.append(f"作成の要否は{got}（初期値は{want}）")
            if isinstance(r.get("only"), list) and [_s(x) for x in r["only"]] != base["only"]:
                stale.append(f"節は{'・'.join(map(_s, r['only'])) or '全部'}（初期値は{'・'.join(base['only']) or '全部'}）")
            if stale:
                out.append(("warn", "Q4.初期値", f"{name} の{'、'.join(stale)}。いまの案件種別・データ移行の初期値と違う"
                                             "（印を変える前の値が残っていないかを確かめる。初期値に戻すには auto: true にする）"))
    if copies:
        out.append(("warn", "Q4.写し", f"auto: true の行に書いてある値が今の初期値と違う（効くのは初期値）: {'、'.join(copies)}。"
                                    "人が決めたなら auto を消す。印を変えたなら tailor.py init で写し直す"))
    return out


def _copy_diff(key: str, name: str, d: dict, r: dict, project: dict, tbl: dict) -> list[str]:
    """auto の行に書いてある値のうち、今の初期値と違う列の名前。"""
    if key == "items":
        now = effective(d or {"id": name}, project, tbl, None)
    else:
        now = initial("activities", name, project, tbl)
    diff = [label for k, label in (("create", "作成の要否"), ("show", "顧客提示"), ("pages", "Pages"), ("reason", "理由"))
            if _s(r.get(k)) and _s(r.get(k)) != _s(now.get(k))]
    if key == "items":
        only = r.get("only") or []
        if [_s(x) for x in (only if isinstance(only, list) else [only])] != now["only"]:
            diff.append("節")
    return diff


# ---------------------------------------------------------------- 書く
def dump(data: dict, names: dict[str, str]) -> str:
    out = [HEAD.rstrip("\n")]
    for key in ("items", "activities"):
        v = data.get(key) or []
        out.append(f"{key}:" if v else f"{key}: []")
        for r in v:
            flow = yaml.safe_dump(r, allow_unicode=True, sort_keys=False, default_flow_style=True, width=1 << 30).strip()
            label = names.get(_s(r.get("doc")), "")
            out.append(f"  - {flow}" + (f"  # {label}" if label else ""))
    if data.get("words"):   # 案件の語はそのまま残す
        out.append(yaml.safe_dump({"words": data["words"]}, allow_unicode=True, sort_keys=False, width=1 << 30).rstrip("\n"))
    return "\n".join(out) + "\n"


def _catalog(root: pathlib.Path) -> dict:
    import render_forms
    return render_forms.load_catalog(root)[0]


def targets(catalog: dict) -> list[dict]:
    """行を持つ文書（目録の順）。成果物一覧と廃止の文書は除く。"""
    return [d for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")
            and d.get("builtin") != "deliverables" and d.get("status") != "廃止"]


def init(root: pathlib.Path, force: bool = False) -> list[str]:
    """テーラリングを作る（あれば、行の無い文書と作業を足し、auto の行の写しを今の初期値にする）。返すのは足した名前。"""
    root = pathlib.Path(root)
    catalog, project, tbl = _catalog(root), case_type.load(root), table(root)
    data = {} if force else load(root)
    if not force and (root / FILE).exists() and not data:
        raise SystemExit(f"tailor: {FILE} が読めない形。直すか --force で作り直す")
    items, acts = list(data.get("items") or []), list(data.get("activities") or [])

    def doc_row(d: dict) -> dict:
        v = initial("docs", str(d["id"]), project, tbl, internal(d))
        r = {"doc": str(d["id"]), "auto": True, "create": v["create"], "show": v["show"], "reason": v["reason"], "decided_on": ""}
        if v["only"]:
            r["only"] = v["only"]
        return r

    def act_row(name: str) -> dict:
        v = initial("activities", name, project, tbl)
        return {"activity": name, "auto": True, "create": v["create"], "reason": v["reason"], "decided_on": ""}

    added = []
    for lst, field, names, make in ((items, "doc", {str(d["id"]): d for d in targets(catalog)}, doc_row),
                                    (acts, "activity", {n: n for n in tbl.get("activities") or []}, act_row)):
        have = set()
        for i, r in enumerate(lst):
            name = _s(r.get(field)) if isinstance(r, dict) else ""
            have.add(name)
            if name in names and r.get("auto") is True:
                lst[i] = make(names[name])
        for name, x in names.items():
            if name not in have:
                lst.append(make(x))
                added.append(name)
    (root / FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / FILE).write_text(dump({"items": items, "activities": acts, "words": load(root).get("words")}, _names(catalog)), encoding="utf-8")
    return added


def _names(catalog: dict) -> dict[str, str]:
    return {str(d["id"]): str(d.get("name", "")) for d in catalog.get("documents") or [] if isinstance(d, dict) and d.get("id")}


def set_values(root: pathlib.Path, name: str, values: dict[str, str], today: str = "") -> dict:
    """文書（DOC-…）か作業の 1 行を直す。無ければ足す。作成・顧客提示を変えたら決めた日を今日にする（指定があればそれ）。"""
    root = pathlib.Path(root)
    catalog, tbl = _catalog(root), table(root)
    data = load(root)
    if (root / FILE).exists() and not data:
        raise ValueError(f"{FILE} が読めない形")
    is_doc = name.startswith("DOC-")
    key, field = ("items", "doc") if is_doc else ("activities", "activity")
    docs = {str(d["id"]): d for d in targets(catalog)}
    planned = {n for r in tbl.get("rules") or [] if isinstance(r, dict) for n in r.get("docs") or []}
    if is_doc and name not in docs and name not in planned:
        raise ValueError(f"{name} は目録に無い")
    if not is_doc and name not in (tbl.get("activities") or []):
        raise ValueError(f"作業「{name}」は無い（{'・'.join(tbl.get('activities') or [])}）")
    new: dict = {}
    for k, v in values.items():
        k = ALIASES.get(k)
        if k is None:
            raise ValueError(f"知らない項目（使える項目: 作成・顧客提示・pages・理由・決めた日・節）")
        if k in CHOICES and v not in CHOICES[k]:
            raise ValueError(f"{k} は {'・'.join(CHOICES[k])} のどれか（{v}）")
        new[k] = [x for x in v.split(",") if x] if k == "only" else v
    if ("create" in new or "show" in new) and "decided_on" not in new:
        new["decided_on"] = today or dt.date.today().isoformat()
    lst = list(data.get(key) or [])
    row = next((r for r in lst if isinstance(r, dict) and _s(r.get(field)) == name), None)
    if is_doc and internal(docs.get(name, {})) and new.get("pages") == "出す" and not open_internal({**(decided(row) or {}), **new}):
        raise ValueError(f"{name} は社内向けの文書なので、Pages に出すには 理由= と 決めた日=（YYYY-MM-DD で今日まで）の両方が要る（TBD・未定は欠けと同じ）")
    if row is None:
        row = {field: name}
        lst.append(row)
    elif row.get("auto") is True:   # 初期値の写しの値は捨て、人が変えた列だけを持つ
        lst[lst.index(row)] = row = {field: name}
    row.update(new)
    data[key] = lst
    (root / FILE).parent.mkdir(parents=True, exist_ok=True)
    (root / FILE).write_text(dump(data, _names(catalog)), encoding="utf-8")
    return row


def show_table(root: pathlib.Path) -> str:
    catalog = _catalog(root)
    mine = rows(load(root), "items", "doc")
    out = ["| 文書 | 名前 | 作成の要否 | 顧客提示 | Pages | 理由 | 決めた日 | 値の元 |", "|---|---|---|---|---|---|---|---|"]
    for d in targets(catalog):
        v = info(d)
        reason = v.get("reason") or ""
        if v.get("only"):
            reason += f"（節: {'・'.join(v['only'])}）"
        out.append(f"| {d['id']} | {d.get('name', '')} | {v.get('create', '')} | {v.get('show', '')} | {v.get('pages', '')} | {reason} | "
                   f"{v.get('decided_on', '')} | {'テーラリング' if decided(mine.get(str(d['id']))) else '初期値'} |")
    out += ["", "| 作業 | 作成の要否 | 理由 | 決めた日 |", "|---|---|---|---|"]
    out += [f"| {a['activity']} | {a['create']} | {a['reason']} | {a['decided_on']} |" for a in activity_rows(root)]
    return "\n".join(out)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--root", default=str(ROOT))
    sub = ap.add_subparsers(dest="cmd", required=True)
    p = sub.add_parser("init")
    p.add_argument("--force", action="store_true", help="行を全部、初期値で作り直す（人が決めた値は消える）")
    sub.add_parser("show")
    p = sub.add_parser("set")
    p.add_argument("target", help="文書 ID（DOC-…）か作業の名前")
    p.add_argument("values", nargs="+", metavar="項目=値")
    a = ap.parse_args(argv)
    root = pathlib.Path(a.root)
    if (a.cmd == "set" or (a.cmd == "init" and a.force)) and LA.refuse(root, "tailor.py の set と init --force"):
        return 1
    case = case_type.load(root)
    if a.cmd == "init":
        added = init(root, a.force)
        print(f"tailor: 種別 {case_type.kind(case)}・データ移行 {case_type.data_migration(case)}。{FILE} に {len(added)} 行を足した")
    elif a.cmd == "set":
        bad = [v for v in a.values if "=" not in v]
        if bad:
            ap.error(f"項目=値 の形にする（{bad[0]}）")
        try:
            row = set_values(root, a.target, dict(v.split("=", 1) for v in a.values))
        except ValueError as e:
            print(f"tailor: {e}", file=sys.stderr)
            return 1
        print(f"tailor: {a.target} を直した: {row}")
    else:
        print(show_table(root))
    return 0


if __name__ == "__main__":
    sys.exit(main())
