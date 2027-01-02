"""wbs_catalog — 目録の文書（テーラリングで作るもの）から WBS の L5 の行の案を作る（tools/wbs_plan.py from-catalog）。

行の分け方（オーナー決定 2026-12-23）:
- 1 成果物 1 行。要件定義の文書だけ、目録の wbs_rows（目次の自然な区切り）があれば章の範囲で分ける（上限 3 行）
- サブシステムで分かれる文書（目録の split）は、ファイルの単位で 1 行ずつ
- 案件ごとに分け方を変えるときは plan.yaml の wbs.doc_rows: {DOC-R01: ["1-3", "4-7"]}（[] で 1 行。上限 3 行）

移行のフェーズ: 目録の wbs_phase が「移行」の文書、目録にまだ無い移行の文書（tailoring-defaults.yaml の planned）、
移行の作業（同じ表の activity_rows）を置く。

行は key で突き合わせる。既存の行は消さない・書き換えない（目録にまだ無い文書の仮の key の行を、目録に入った後の key に直すのだけは別。
実績も状況も入っていない行に限る）。手で書いた行がある文書には足さない。
"""
from __future__ import annotations

import fnmatch
import pathlib

import case_type
import subsystems
import tailor
import wbs_plan as WP
import wbs_sheet
import wbs_uid

FROM = WP.FROM_CATALOG
REQ, MIG, PM = "要件定義", "移行", "PJ管理"
PREFIX = {**WP.PREFIX, REQ: "req", PM: "pm"}
PM_PHASE = ("プロジェクト管理", "PJ 管理", "PJ管理")   # 大日程の PJ 管理のフェーズの名前
PM_ROLE = ("PJ 管理", "PJ管理", "プロジェクト管理", "PM")   # 体制の役割の言葉（先に当たった行）
KIND_OF_STAGE = {"要件定義": REQ, "設計": "基本設計", "テスト": "基本設計", "運用保守": MIG}   # 目録の wbs_phase が勝つ。運用保守の文書は稼働の前に書く
MAX_ROWS = wbs_sheet.MAX_DOC_ROWS
ARCH = f"{subsystems.DEF_DIR}/{subsystems.DEF_FILE}"
s = WP.s


class Error(Exception):
    pass


def phases(plan: dict) -> dict[str, dict]:
    """工程 → {phase, start, end}。設計以降は wbs_plan と同じ。要件定義は大日程の「要件」を含むフェーズ、PJ 管理は PJ 管理のフェーズ。"""
    out = dict(WP.phase_kinds(plan))
    for no, name, start, end in wbs_sheet.phases_of(plan):
        if "要件" in name:
            out.setdefault(REQ, {"phase": no, "name": name, "start": start, "end": end})
        if any(w in name for w in PM_PHASE):
            out.setdefault(PM, {"phase": no, "name": name, "start": start, "end": end})
    return out


SPLIT_BY_CATALOG = "DOC-R"   # 目録の wbs_rows で分けてよいのは要件定義の文書だけ（ほかは案件の wbs.doc_rows で人が分ける）


def stray_rows(catalog: dict) -> list[str]:
    """要件定義でない文書に書いた wbs_rows の知らせ（使わない）。"""
    return [f"{s(d.get('id'))} の目録の wbs_rows は使わない（分けるのは要件定義の文書だけ。分けるなら plan.yaml の wbs.doc_rows に書く）"
            for d in catalog.get("documents") or []
            if isinstance(d, dict) and d.get("wbs_rows") and not s(d.get("id")).startswith(SPLIT_BY_CATALOG)]


def unplaced(catalog: dict) -> list[str]:
    """WBS の行にならない文書の知らせ。段（stage）が WBS の対象でも共通の台帳でもない文書。"""
    return [f"{s(d.get('id'))} {s(d.get('name'))} は WBS の行にならない（目録の stage「{s(d.get('stage'))}」が対象外。"
            f"{'・'.join(KIND_OF_STAGE)}のどれか、台帳なら 共通 にする）"
            for d in tailor.targets(catalog)
            if not d.get("supplement") and not d.get("builtin") and s(d.get("stage")) not in (*KIND_OF_STAGE, "共通")]


def placements(plan: dict, d: dict) -> list[tuple[str, str]]:
    """工程ごとに分ける文書の (工程, 行の版や段の名前)。目録の wbs_at か、段ごとに 1 ファイルの文書（per_level）のテストの段。分けないなら []。"""
    if d.get("per_level"):
        import wbs_phases
        return [(s(p.get("wbs_group")) or p["name"], p["name"]) for p in wbs_phases.load_phases() if p.get("test")]
    return [(s(x.get("phase")), s(x.get("label"))) for x in d.get("wbs_at") or [] if isinstance(x, dict)]


def split_rows(plan: dict, d: dict) -> list[str]:
    """文書を章の範囲で分ける並び。分けないなら []。案件の wbs.doc_rows が目録の wbs_rows に勝つ。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    given = wbs.get("doc_rows") if isinstance(wbs.get("doc_rows"), dict) else {}
    did = s(d.get("id"))
    ranges = given[did] if did in given else d.get("wbs_rows") if did.startswith(SPLIT_BY_CATALOG) else None
    ranges = [s(x) for x in ranges] if isinstance(ranges, list) else ([s(ranges)] if ranges else [])
    if len(ranges) > MAX_ROWS:
        raise Error(f"{did} の章の分け方が {len(ranges)} 行（上限 {MAX_ROWS} 行）: {'・'.join(ranges)}")
    order = [s(p.get("part")) for p in d.get("parts") or [] if isinstance(p, dict)]
    for r in ranges:
        got = wbs_sheet.part_ranges(r)
        if not got or any(a not in order or b not in order or order.index(a) > order.index(b) for a, b in got):
            raise Error(f"{did} の章の範囲「{r}」が目録の章（{'・'.join(order) or '章を持たない'}）に合わない")
    return ranges if len(ranges) > 1 else []


def documents(root: pathlib.Path, catalog: dict) -> list[dict]:
    """WBS の行にする文書: テーラリングで作るもの（廃止・生成器が作る一覧・同じ原本の別の様式・共通の段の台帳は除く）。"""
    return [d for d in tailor.targets(catalog)
            if not tailor.excluded(d) and not d.get("supplement") and s(d.get("stage")) in KIND_OF_STAGE]


def planned(root: pathlib.Path, catalog: dict) -> list[dict]:
    """目録にまだ無い移行の文書（tailoring-defaults.yaml の planned）のうち、作るもの。目録にあれば返さない。"""
    root = pathlib.Path(root)
    tbl, project = tailor.table(root), case_type.load(root)
    have = {s(d.get("id")) for d in catalog.get("documents") or [] if isinstance(d, dict)}
    mine = tailor.rows(tailor.load(root), "items", "doc")
    out = []
    for did, conf in (tbl.get("planned") or {}).items():
        d = {"id": did, **conf}
        v = tailor.effective(d, project, tbl, mine.get(did))
        if did not in have and v["create"] == "作成する":
            out.append({**d, "tailoring": v})
    return out


def team_by_words(plan: dict, words) -> tuple[object, str]:
    """担当のチーム: plan.yaml の team の役割に words の言葉と「チーム」を含む行の who（言葉ごとに先の 1 行。重ならない並び）と、
    担当者（先に当たった行の person）。どれも当たらなければ ("", "")。"""
    rows = [r for r in plan.get("team") or [] if isinstance(r, dict)]
    ids: list[str] = []
    person = ""
    for w in words or []:
        r = next((r for r in rows if s(w) in s(r.get("role")) and "チーム" in s(r.get("role"))), None)
        if r is None:
            continue
        who = r.get("who")
        ids += [s(x) for x in (who if isinstance(who, list) else [who]) if s(x) and s(x) not in ids]
        person = person or s(r.get("person"))
    return (ids[0] if len(ids) == 1 else ids) if ids else "", person


def pm_team(plan: dict) -> tuple[object, str]:
    """PJ 管理の担当: 体制の役割に PJ 管理・PM を含む先の行の who と person（チームの行でなくてよい）。"""
    for r in plan.get("team") or []:
        if isinstance(r, dict) and any(w in s(r.get("role")) for w in PM_ROLE):
            who = r.get("who")
            ids = [s(x) for x in (who if isinstance(who, list) else [who]) if s(x)]
            return (ids[0] if len(ids) == 1 else ids) if ids else "", s(r.get("person"))
    return "", ""


def proposals(root: pathlib.Path, plan: dict, catalog: dict) -> tuple[list[dict], dict]:
    """行の案と、使う L6 の比。"""
    root = pathlib.Path(root)
    pk = phases(plan)
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    default_steps = [s(x) for x in wbs.get("steps") or WP.DEFAULT_STEPS]
    arch = WP.load(root / ARCH)
    units = subsystems.definitions({"architecture.yaml": arch}) if arch else []
    rows: list[dict] = []
    split_need: dict[str, float] = {}

    def add(kind, key, area, scope, task, deliverable, show="", steps=None, teams=None):
        ph = pk.get(kind) or {"phase": kind, "start": None, "end": None}
        by, person = team_by_words(plan, teams)
        if not by:
            by, person = pm_team(plan) if kind == PM else WP.team_of(plan, kind)
        if steps is None:
            if kind in (REQ, MIG, PM):
                steps = default_steps
            else:
                steps, split = WP.kind_steps(plan, kind)
                split_need.update({k: v for k, v in split.items() if k in steps})
        if show == "内部管理":
            steps = [x for x in steps if not x.startswith("客先")]
        r = {"key": f"{PREFIX[kind]}:{key}", "from": FROM, "phase": ph["phase"], "area": area, "scope": scope,
             "task": task, "deliverable": deliverable, "by": by, "person": person, "start": ph["start"], "end": ph["end"]}
        if steps != default_steps:
            r["steps"] = steps
        rows.append({k: v for k, v in r.items() if v not in (None, "")})

    for d in documents(root, catalog) + planned(root, catalog):
        did, name = s(d.get("id")), s(d.get("name"))
        kind = s(d.get("wbs_phase")) or KIND_OF_STAGE.get(s(d.get("stage")), REQ)
        area = "インフラ" if did.startswith("DOC-I") else "共通" if did.startswith("DOC-P") else "アプリ"
        scope = MIG if kind == MIG else "PJ 管理" if kind == PM else "共通"
        show = tailor.info(d).get("show", "")
        teams = d.get("wbs_team")
        if d.get("wbs_key"):   # 目録にまだ無い文書は名前だけの行
            add(kind, s(d["wbs_key"]), area, scope, f"{name}の作成", name, show, teams=teams)
            continue
        task = f"{name}の作成"
        at = placements(plan, d)
        for k, label in at:   # 版や段ごとの行。key の # の後ろは章の範囲なので付けず、工程の頭で分ける
            add(k, did, area, MIG if k == MIG else "共通", f"{name}（{label}）の作成", f"{did}（{label}）", show,
                steps=default_steps if d.get("per_level") else None, teams=teams)
        if at:
            continue
        if d.get("split") and units:   # ファイルの単位で 1 行ずつ（全体の版 + 単位ごと）
            add(kind, did, area, scope, task, did, show, teams=teams)
            for u in units:
                label = s(u.get("name")) or subsystems.label(u)
                add(kind, f"{did}#{s(u.get('id'))}", area, scope, f"{name}（{label}）の作成", f"{did}（{label}）", show, teams=teams)
            continue
        # テーラリングで節を絞る文書は、作る章の名前を行の名前に出す（データ移行が無い移行計画書の「切り替え・切り戻し」）
        cut = "・".join(s(p.get("name")) for p in tailor.narrow(d).get("parts") or []) if tailor.only(d) else ""
        ranges = [] if cut else split_rows(plan, d)
        for r in ranges or [""]:
            label = r.replace("-", "〜")
            tail = f"（{cut}）" if cut else ""
            add(kind, f"{did}#{r}" if r else did, area, scope, task + (f"（{label} 章）" if r else "") + tail,
                (f"{did} {label} 章" if r else did) + tail, show, teams=teams)
    for a in tailor.activity_rows(root):
        conf = (tailor.table(root).get("activity_rows") or {}).get(a["activity"]) or {}
        if a["create"] == "作成する" and conf.get("key"):
            steps, split = WP.kind_steps(plan, MIG)
            split_need.update({k: v for k, v in split.items() if k in steps})
            add(MIG, s(conf["key"]), "共通", MIG, a["activity"], a["activity"], steps=steps)
    return rows, split_need


def diff(root: pathlib.Path, plan: dict, catalog: dict, rows: list[dict]) -> dict:
    """{add, rename, differ, hand, gone, same}。add = 足す行・rename = 仮の key を直す行・hand = 同じ文書の行（手の行か設計の行）がある案（足さない）。"""
    wbs = plan.get("wbs") if isinstance(plan.get("wbs"), dict) else {}
    items = [x for x in wbs.get("items") or [] if isinstance(x, dict)]
    have = {s(x.get("key")): x for x in items if s(x.get("key"))}
    docs = wbs_sheet.catalog_docs(catalog)
    refs: dict[str, list[dict]] = {}   # 文書 ID → その文書を指す行
    for it in items:
        ref = wbs_sheet.deliverable_ref(it, docs)
        if ref["doc"]:
            refs.setdefault(ref["doc"], []).append(it)
    tbl = tailor.table(root)
    old_keys = {f"{PREFIX[MIG]}:{did}": f"{PREFIX[MIG]}:{conf['wbs_key']}" for did, conf in (tbl.get("planned") or {}).items()
                if conf.get("wbs_key")}
    acts = tailor.activity_rows(root)
    mine = tailor.rows(tailor.load(root), "activities", "activity")
    covers = {f"{PREFIX[MIG]}:{(tbl.get('activity_rows') or {}).get(a['activity'], {}).get('key')}":
              tailor.activity_keys(tbl, a["activity"], mine.get(a["activity"])) for a in acts}
    out = {"add": [], "rename": [], "differ": [], "hand": [], "gone": [], "same": 0}   # hand = 同じ文書の行があるので足さない
    for r in rows:
        key = r["key"]
        old = have.get(key)
        if old is not None:
            ch = [(k, s(old.get(k)), s(r.get(k))) for k in ("phase", "deliverable") if s(old.get(k)) != s(r.get(k))]
            if ch:
                out["differ"].append((old, r, ch))
            else:
                out["same"] += 1
            continue
        prev = have.get(old_keys.get(key, ""))
        if prev is not None:   # 目録にまだ無かった文書の行を引き継ぐ（重複を作らない）
            if s(prev.get("from")) == FROM and not wbs_sheet.has_actual(prev):
                out["rename"].append((prev, {**prev, "key": key, "deliverable": r["deliverable"]}, []))
            else:
                out["hand"].append((r, prev))
            continue
        if key in covers:
            hit = next((x for k, x in have.items() if any(fnmatch.fnmatchcase(k, p) for p in covers[key])), None)
            if hit is not None:
                out["hand"].append((r, hit))
                continue
        ref = wbs_sheet.deliverable_ref(r, docs)
        same_doc = refs.get(ref["doc"]) or [] if ref["doc"] else []
        d_ref = docs.get(ref["doc"]) or {}
        if d_ref.get("per_level") or d_ref.get("wbs_at"):   # 版や段ごとの行は、同じ版か段を指すか、何も指さない人の行があれば足さない
            same_doc = [x for x in same_doc if wbs_sheet.unit_of(x, docs) in (ref["target"], "")]
        if ref.get("unit"):   # 単位ごとの行は、その単位か、単位を書いていない人の行があれば足さない
            same_doc = [x for x in same_doc if wbs_sheet.unit_of(x, docs) in (ref["unit"], ref["target"])]
        elif ref["doc"] and docs.get(ref["doc"], {}).get("split"):
            same_doc = [x for x in same_doc if not wbs_sheet.unit_of(x, docs)]
        # 同じ文書の章の行（この案の別の範囲）は重なりではない
        same_doc = [x for x in same_doc if not (ref["parts"] and s(x.get("from")) == FROM and "#" in s(x.get("key")))]
        if same_doc:
            out["hand"].append((r, same_doc[0]))
            continue
        out["add"].append(r)
    wanted = {r["key"] for r in rows} | {o["key"] for o, _, _ in out["rename"]}
    out["gone"] = [x for k, x in have.items() if s(x.get("from")) == FROM and k not in wanted]
    return out


def run(root: pathlib.Path, do_write: bool) -> int:
    root = pathlib.Path(root)
    plan_path = root / WP.PLAN
    plan = WP.load(plan_path)
    if not isinstance(plan, dict):
        print(f"wbs_plan: PJ 計画の原本が無い（{WP.PLAN}）")
        return 1
    import render_forms
    catalog = render_forms.load_catalog(root if (root / WP.CATALOG).exists() else WP.ROOT)[0]
    try:
        rows, split_need = proposals(root, plan, catalog)
    except Error as e:
        print(f"wbs_plan: {e}")
        return 1
    d = diff(root, plan, catalog, rows)
    print("wbs_plan from-catalog: 元 = 目録の文書（テーラリングで作るもの）")
    for x in stray_rows(catalog) + unplaced(catalog):
        print(f"  警告: {x}")
    pk = phases(plan)
    missing = sorted({k for k, p in PREFIX.items() if any(r["key"].startswith(p + ":") for r in rows) and k not in pk})
    if missing:
        print(f"  大日程の一番上の段に {'・'.join(missing)} のフェーズが無い（行の phase には工程の名前を入れた。schedule に足す）")
    print(f"  行の案 {len(rows)}。足す {len(d['add'])}・仮の key を直す {len(d['rename'])}・同じ {d['same']}・中身が違う {len(d['differ'])}"
          f"・同じ文書の行があるので足さない {len(d['hand'])}・作らない文書の行 {len(d['gone'])}")
    for old, new, ch in d["differ"][:30]:
        print(f"  違う（直さない）: {old.get('key')}: " + "・".join(f"{k} 「{a}」→「{b}」" for k, a, b in ch))
    for r, it in d["hand"][:40]:
        print(f"  足さない: {r['deliverable']}（今の行: {s(it.get('task'))} / {s(it.get('deliverable'))}）")
    for it in d["gone"][:30]:
        print(f"  作らない文書の行（消すかは人が決める）: {it.get('key')} {s(it.get('deliverable'))}")
    for old, new, _ in d["rename"]:
        print(f"  仮の key を直す: {old.get('key')} → {new['key']}")
    if not do_write:
        print("\n".join(table(d["add"][:60])))
        if len(d["add"]) > 60:
            print(f"  ほか {len(d['add']) - 60} 行（--write で足す）")
        return 0
    change = {"add": d["add"], "replace": d["rename"], "drop": [], "differ": []}
    n_add, n_rep = WP.write(plan_path, change, {k: v for k, v in split_need.items()})
    wbs_uid.keep(root)
    for old, _, _ in change["differ"]:
        print(f"  置き換えなかった: {old.get('key')}（1 行の形でない）")
    print(f"  書いた: {WP.PLAN} に {n_add} 行を足し、{n_rep} 行の key を直した。日付はフェーズの期間を仮に入れた"
          "（担当と日付を割り振る。並べ替えは wbs_plan.py deps --write）")
    return 0


def table(rows: list[dict]) -> list[str]:
    rev = {v: k for k, v in PREFIX.items()}
    out = ["| 工程 | L4 タスク | L5 成果物 | チーム |", "|---|---|---|---|"]
    for r in rows:
        out.append(f"| {rev.get(r['key'].split(':')[0], '')} | {r.get('task', '')} | {r.get('deliverable', '')} | {r.get('by', '')} |")
    return out
